"""Conversation orchestration for the voice banking assistant.

The assistant interprets language and speaks, but it never moves money: it
calls the same ``banking.services`` layer as the manual forms, and executes
only after the customer supplies the OTP that the service bound to the
pending transaction.

Replies are localized: the script the customer used decides the language of
the answer (Telugu in, Telugu out), and every turn is stored so the next
question can be answered in the context of the conversation.
"""

import logging
import re
import uuid
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from banking import services as banking_services
from banking import disputes as dispute_service
from banking.exceptions import (
    AmbiguousBeneficiary,
    BankingError,
    InsufficientFunds,
    UnknownBeneficiary,
)
from banking.models import DisputeStatus
from banking.utils import money
from security.models import SecurityEvent
from telegram_notifications import services as notifications

from . import intent_classifier, memory, tool_registry
from .languages import (
    DEFAULT_LANG,
    LANG_SESSION_KEY,
    bcp47,
    localize,
    resolve_language,
)
from .text_to_speech import prepare_speech

from rag import llm as rag_llm

STATE_KEY = 'voice_state'
logger = logging.getLogger(__name__)

# The reasons a customer can pick from when reporting a transaction.
DISPUTE_REASON_KEYS = [
    ('FRAUD', 'dispute_reason_fraud'),
    ('MISTAKE', 'dispute_reason_mistake'),
    ('DUPLICATE', 'dispute_reason_duplicate'),
    ('UNRECOGNISED', 'dispute_reason_unrecognised'),
    ('OTHER', 'dispute_reason_other'),
]
DISPUTE_REASON_IDS = [code for code, _key in DISPUTE_REASON_KEYS]


def _lang(request):
    """Reply language for the current turn (Telugu in, Telugu out)."""
    return getattr(request, 'reply_lang', None) or resolve_language(
        request.session.get(LANG_SESSION_KEY, DEFAULT_LANG), ''
    )


def _msg(request, key, **kwargs):
    return localize(key, _lang(request), **kwargs)


def _response(intent, message, *, requires_otp=False, data=None, options=None,
              sources=None, action_url='', ok=True, lang=DEFAULT_LANG):
    lang = lang or DEFAULT_LANG
    return {
        'ok': ok,
        'intent': intent,
        'message': message,
        'speech': prepare_speech(message, lang),
        'requires_otp': requires_otp,
        'data': data or {},
        'options': options or [],
        'sources': sources or [],
        'action_url': action_url,
        'lang': lang,
    }


def _state(request):
    return request.session.get(STATE_KEY) or {}


def _remember(request, **values):
    request.session[STATE_KEY] = values


def _clear(request):
    request.session.pop(STATE_KEY, None)


def _latest_transaction(request):
    transactions = banking_services.recent_transactions(request.user, limit=1)
    return transactions[0] if transactions else None


def _listing(options):
    return '; '.join(
        f"{index + 1}. {option['name']} ({option['masked_account']})"
        for index, option in enumerate(options)
    )


# ---------------------------------------------------------------------------
# Public entrypoints
# ---------------------------------------------------------------------------
def handle_command(request, text):
    text = (text or '').strip()
    if not text:
        return _response('UNKNOWN_INTENT', localize('empty_command', DEFAULT_LANG), ok=False)

    lang = resolve_language(request.session.get(LANG_SESSION_KEY, DEFAULT_LANG), text)
    request.reply_lang = lang
    if lang != request.session.get(LANG_SESSION_KEY):
        # Follow the customer: a Telugu question keeps the assistant in Telugu.
        request.session[LANG_SESSION_KEY] = lang

    state = _state(request)
    parsed = intent_classifier.classify(text)

    # Short follow-up answers to the assistant's own questions.
    if state.get('awaiting') == 'otp':
        codes = intent_classifier.extract_otp_codes(text)
        if codes:
            if len(codes) >= 2:
                return confirm_otp(request, codes[0], otp2=codes[1])
            return confirm_otp(request, codes[0])

    if state.get('awaiting') == 'dispute_otp':
        codes = intent_classifier.extract_otp_codes(text)
        if codes:
            return confirm_dispute_code(request, codes[0])

    if state.get('awaiting') == 'dispute_reference':
        picked = _picked_dispute_reference(state, text)
        if picked:
            return _handle_report_dispute(request, _with_reference(parsed, picked), text)

    if state.get('awaiting') == 'dispute_reason':
        reason = _picked_dispute_reason(text)
        if reason:
            transaction = dispute_service.find_transaction(
                request.user, state.get('dispute_reference', '')
            )
            if transaction is None:
                return _response('REPORT_DISPUTE', _msg(request, 'dispute_not_found'),
                                  ok=False)
            return _open_dispute(request, transaction, reason, details=text)

    if state.get('awaiting') == 'amount' and parsed.intent in ('UNKNOWN_INTENT', 'TRANSFER_MONEY'):
        amount = intent_classifier.extract_amount(text)
        if amount:
            draft = state.get('draft', {})
            return _submit_transfer(
                request, amount,
                beneficiary_id=draft.get('beneficiary_id'),
                beneficiary_name=draft.get('beneficiary_name', ''),
            )

    if state.get('awaiting') == 'beneficiary' and parsed.intent in ('UNKNOWN_INTENT', 'TRANSFER_MONEY'):
        draft = state.get('draft', {})
        b_name = parsed.beneficiary_name or text
        return _submit_transfer(
            request, Decimal(draft['amount']) if draft.get('amount') else None,
            beneficiary_name=b_name,
        )

    if state.get('awaiting') == 'clarify' and parsed.intent == 'UNKNOWN_INTENT':
        return _resolve_clarification(request, text)

    handler = {
        'CHECK_BALANCE': _handle_balance,
        'TRANSFER_MONEY': _handle_transfer,
        'SET_TRANSFER_LIMIT': _handle_set_limit,
        'CHECK_TRANSFER_LIMIT': _handle_check_limit,
        'GET_RECENT_TRANSACTIONS': _handle_recent_transactions,
        'GET_ACCOUNT_STATEMENT': _handle_statement,
        'GET_TRANSACTION_ADVICE': _handle_transaction_advice,
        'CHECK_LOAN_ELIGIBILITY': _handle_loan_products,
        'APPLY_FOR_LOAN': _handle_apply_loan,
        'CHECK_LOAN_STATUS': _handle_loan_status,
        'CHANGE_PASSWORD': _handle_change_password,
        'RESET_PASSWORD': _handle_reset_password,
        'UPDATE_PROFILE': _handle_update_profile,
        'GET_BANKING_INFORMATION': _handle_banking_question,
        'GET_TRANSACTION_STATUS': _handle_transaction_status,
        'CANCEL_PENDING_TRANSACTION': _handle_cancel,
        'GET_SECURITY_ALERTS': _handle_security_alerts,
        'REPORT_DISPUTE': _handle_report_dispute,
        'CHECK_DISPUTES': _handle_check_disputes,
        'HELP': _handle_help,
        'UNKNOWN_INTENT': _handle_unknown,
    }.get(parsed.intent, _handle_unknown)

    try:
        result = handler(request, parsed, text)
    except BankingError as exc:
        result = _response(parsed.intent, _banking_error_message(request, exc), ok=False)
    except Exception:
        logger.exception('Voice command failed for user %s', request.user.pk)
        result = _response(
            parsed.intent,
            _msg(request, 'generic_error'),
            ok=False,
        )

    result['lang'] = lang
    result['speech'] = prepare_speech(result['message'], lang)
    _remember_turn(request, text, result)
    return result


def _banking_error_message(request, exc):
    """Localized message for a banking rule violation."""
    if isinstance(exc, InsufficientFunds):
        amount = getattr(exc, 'details', {}).get('amount')
        return _msg(request, 'insufficient_funds', amount=money(amount) if amount else '')
    if isinstance(exc, UnknownBeneficiary):
        return _msg(request, 'unknown_beneficiary', name=exc.details.get('name', '')) \
            if exc.details.get('name') else exc.message
    return exc.message


def _remember_turn(request, text, result):
    """Store the turn so the assistant remembers the conversation."""
    data = result.get('data') or {}
    memory.record_turn(
        request.user,
        text,
        result.get('message', ''),
        intent=result.get('intent', ''),
        grounded=bool(data.get('grounded')),
    )


def confirm_otp(request, otp, otp2=None):
    lang = getattr(request, 'reply_lang', None) or resolve_language(
        request.session.get(LANG_SESSION_KEY, DEFAULT_LANG), ''
    )
    request.reply_lang = lang
    state = _state(request)
    transaction_id = state.get('pending_transaction_id')
    if not transaction_id:
        transaction = _latest_transaction(request)
        transaction_id = transaction.pk if transaction and transaction.is_pending else None
    if not transaction_id:
        return _response('TRANSFER_MONEY', localize('no_pending_otp', lang), ok=False)

    from banking.models import BankTransaction
    txn = BankTransaction.objects.filter(pk=transaction_id).first()

    if txn and txn.requires_two_step and not otp2:
        codes = intent_classifier.extract_otp_codes(str(otp))
        if len(codes) >= 2:
            otp = codes[0]
            otp2 = codes[1]
        elif len(codes) == 1:
            saved_otp1 = state.get('pending_otp1')
            if saved_otp1:
                otp = saved_otp1
                otp2 = codes[0]
            else:
                _remember(request, awaiting='otp',
                          pending_transaction_id=transaction_id,
                          pending_otp1=codes[0],
                          requires_two_step=True)
                msg = localize('first_otp_verified', lang)
                return _response(
                    'TRANSFER_MONEY', msg, requires_otp=True,
                    data={'requires_two_step': True, 'step': 2},
                    lang=lang,
                )
    else:
        if state.get('requires_pin'):
            pin_match = re.search(r'\b(\d{4,6})\b', str(otp))
            if pin_match:
                otp = pin_match.group(1)
        else:
            codes = intent_classifier.extract_otp_codes(str(otp))
            if codes:
                otp = codes[0]
        if otp2:
            codes2 = intent_classifier.extract_otp_codes(str(otp2))
            if codes2:
                otp2 = codes2[0]

    outcome = banking_services.confirm_transfer(
        request.user, transaction_id, otp,
        session_key=request.session.session_key or '',
        otp2=otp2,
    )

    if outcome.ok:
        _clear(request)
        account = banking_services.ensure_account(request.user)
        balance = banking_services.get_available_balance(request.user, account)
        message = localize(
            'transfer_completed', lang,
            amount=money(outcome.transaction.amount),
            name=outcome.transaction.beneficiary_name,
            balance=money(balance),
            reference=outcome.transaction.reference,
        )
        return _response('TRANSFER_MONEY', message, lang=lang, data={
            'reference': outcome.transaction.reference,
            'status': outcome.transaction.status,
            'available_balance': str(balance),
        }, action_url=f'/banking/transfers/{outcome.transaction.reference}/')

    if outcome.status in ('expired', 'locked', 'missing', 'failed'):
        _clear(request)
    message = outcome.message
    if outcome.status == 'invalid' and lang != 'en':
        message = localize('otp_failed', lang)
    return _response('TRANSFER_MONEY', message, requires_otp=outcome.status == 'invalid',
                     ok=False, lang=lang)


def clarify_beneficiary(request, beneficiary_id):
    lang = getattr(request, 'reply_lang', None) or resolve_language(
        request.session.get(LANG_SESSION_KEY, DEFAULT_LANG), ''
    )
    request.reply_lang = lang
    state = _state(request)
    if state.get('awaiting') != 'clarify' or not state.get('draft'):
        return _response(
            'TRANSFER_MONEY',
            localize('no_transfer_waiting', lang),
            ok=False,
            lang=lang,
        )
    try:
        beneficiary_id = int(beneficiary_id)
    except (TypeError, ValueError):
        return _response('TRANSFER_MONEY', localize('choose_listed', lang), ok=False, lang=lang)

    options = {int(option['id']) for option in state.get('options', [])}
    if options and beneficiary_id not in options:
        return _response('TRANSFER_MONEY', localize('not_an_option', lang), ok=False, lang=lang)

    draft = state['draft']
    return _submit_transfer(
        request,
        Decimal(draft['amount']) if draft.get('amount') else None,
        beneficiary_id=beneficiary_id,
    )


def _resolve_clarification(request, text):
    state = _state(request)
    options = state.get('options', [])
    chosen = None
    if text.strip().isdigit():
        index = int(text.strip())
        if 1 <= index <= len(options):
            chosen = options[index - 1]
    if chosen is None:
        lowered = text.lower()
        matches = [option for option in options if lowered in option['name'].lower()]
        if len(matches) == 1:
            chosen = matches[0]
    if chosen is None:
        return _response(
            'TRANSFER_MONEY',
            _msg(request, 'choose_one', listing=_listing(options)),
            options=options,
        )
    draft = state.get('draft', {})
    return _submit_transfer(
        request,
        Decimal(draft['amount']) if draft.get('amount') else None,
        beneficiary_id=chosen['id'],
    )


# ---------------------------------------------------------------------------
# Transfer handling
# ---------------------------------------------------------------------------
def _handle_transfer(request, parsed, text):
    if parsed.amount is None:
        draft = {'beneficiary_name': parsed.beneficiary_name}
        _remember(request, awaiting='amount', draft=draft)
        if parsed.beneficiary_name:
            return _response(
                'TRANSFER_MONEY',
                _msg(request, 'how_much_to', name=parsed.beneficiary_name),
            )
        return _response('TRANSFER_MONEY', _msg(request, 'how_much'))

    if not parsed.beneficiary_name:
        _remember(request, awaiting='beneficiary', draft={'amount': str(parsed.amount)})
        return _response(
            'TRANSFER_MONEY',
            _msg(request, 'who_pay_amount', amount=money(parsed.amount)),
        )

    return _submit_transfer(
        request, parsed.amount, beneficiary_name=parsed.beneficiary_name,
    )


def _submit_transfer(request, amount, beneficiary_id=None, beneficiary_name='', remarks=''):
    lang = _lang(request)
    if amount is None:
        _remember(request, awaiting='amount',
                  draft={'beneficiary_name': beneficiary_name, 'beneficiary_id': beneficiary_id})
        return _response('TRANSFER_MONEY', _msg(request, 'how_much'))

    if not beneficiary_id and not beneficiary_name:
        _remember(request, awaiting='beneficiary', draft={'amount': str(amount)})
        return _response('TRANSFER_MONEY', _msg(request, 'who_pay'))

    limit = banking_services.rate_limit_voice_transfer(request.user)
    if not limit.allowed:
        return _response(
            'TRANSFER_MONEY',
            _msg(request, 'rate_limited'),
            ok=False,
        )

    request.session.save()
    try:
        data = tool_registry.invoke(
            'prepare_transfer', request.user,
            amount=amount,
            beneficiary_id=beneficiary_id,
            beneficiary_name=beneficiary_name,
            remarks=remarks,
            idempotency_key=f'voice-{uuid.uuid4().hex}',
            session_key=request.session.session_key or '',
        )
    except AmbiguousBeneficiary as exc:
        _remember(request, awaiting='clarify', draft={'amount': str(amount)},
                  options=exc.candidates)
        return _response(
            'TRANSFER_MONEY',
            _msg(request, 'ambiguous', listing=_listing(exc.candidates)),
            options=exc.candidates,
        )
    except UnknownBeneficiary as exc:
        _remember(request, awaiting='beneficiary', draft={'amount': str(amount)})
        available = exc.details.get('available', [])
        message = _msg(request, 'unknown_beneficiary', name=beneficiary_name)
        if available:
            message += _msg(request, 'beneficiary_list',
                            names=', '.join(b['name'] for b in available))
        return _response(
            'TRANSFER_MONEY', message,
            action_url='/banking/beneficiaries/add/',
        )
    except InsufficientFunds as exc:
        _clear(request)
        notifications.enqueue(
            request.user, 'TRANSACTION_FAILURE',
            'AURIS Bank - Transfer Failed\n\nA transfer attempt could not be completed '
            'because the available balance was insufficient. No money was debited.',
            dedupe_key=f'voice-insufficient-{request.user.pk}-{timezone.now():%Y%m%d%H%M%S}',
        )
        amount = exc.details.get('amount') if exc.details else None
        return _response(
            'TRANSFER_MONEY',
            _msg(request, 'insufficient_funds', amount=money(amount) if amount else ''),
            ok=False,
        )

    requires_pin = data.get('requires_pin', False)
    requires_two_step = data.get('requires_two_step', False)
    _remember(request, awaiting='otp',
              pending_transaction_id=data['transaction_id'],
              reference=data['reference'],
              requires_two_step=requires_two_step,
              requires_pin=requires_pin,
              draft={'amount': data['amount']})

    if requires_pin:
        message = (
            f"Prepared transfer of {money(data['amount'])} to {data['beneficiary_name']} "
            f"({data['beneficiary_account_masked']}). Please enter your Transaction PIN to confirm."
        )
    else:
        delivery = (
            localize('otp_sent', lang) if data['otp_sent']
            else localize('otp_failed', lang)
        )
        if requires_two_step:
            message = localize(
                'transfer_prepared_two_step', lang,
                amount=money(data['amount']),
                name=data['beneficiary_name'],
                account=data['beneficiary_account_masked'],
                limit=money(data.get('limit', '500.00')),
                delivery=delivery,
            )
        else:
            message = localize(
                'transfer_prepared', lang,
                amount=money(data['amount']),
                name=data['beneficiary_name'],
                account=data['beneficiary_account_masked'],
                delivery=delivery,
            )

    extra = {'requires_two_step': requires_two_step, 'requires_pin': requires_pin}
    if data.get('debug_otp'):
        extra['debug_otp'] = data['debug_otp']
    if data.get('debug_otp1'):
        extra['debug_otp1'] = data['debug_otp1']
    if data.get('debug_otp2'):
        extra['debug_otp2'] = data['debug_otp2']

    return _response(
        'TRANSFER_MONEY', message, requires_otp=True,
        data={'reference': data['reference'], 'risk_level': data['risk_level'], **extra},
        action_url=f'/banking/transfers/{data["reference"]}/otp/',
    )


# ---------------------------------------------------------------------------
# Read-only handlers
# ---------------------------------------------------------------------------
def _handle_set_limit(request, parsed, text):
    lang = _lang(request)
    amount = parsed.amount or intent_classifier.extract_amount(text)
    if not amount or amount <= 0:
        return _response(
            'SET_TRANSFER_LIMIT',
            _msg(request, 'limit_amount_needed'),
            lang=lang,
        )
    account = banking_services.ensure_account(request.user)
    account.per_transaction_limit = amount
    account.save(update_fields=['per_transaction_limit'])

    try:
        notifications.send_security_alert(
            request.user,
            f"Your bank transfer limit has been set to {money(amount)}. "
            f"Transfers exceeding this limit will require two-step verification (two OTPs)."
        )
    except Exception:
        pass

    msg = localize('limit_updated', lang, limit=money(amount))
    return _response(
        'SET_TRANSFER_LIMIT',
        msg,
        lang=lang,
        data={'transfer_limit': str(amount)},
    )


def _handle_check_limit(request, parsed, text):
    lang = _lang(request)
    account = banking_services.ensure_account(request.user)
    limit = account.per_transaction_limit
    msg = localize('limit_current', lang, limit=money(limit))
    return _response(
        'CHECK_TRANSFER_LIMIT',
        msg,
        lang=lang,
        data={'transfer_limit': str(limit)},
    )


def _handle_balance(request, parsed, text):
    data = tool_registry.invoke('get_balance', request.user)
    account = banking_services.ensure_account(request.user)
    notifications.send_balance_notification(request.user, account)
    message = _msg(
        request, 'balance',
        available=data['available_balance_display'],
        ledger=data['ledger_balance_display'],
    )
    return _response('CHECK_BALANCE', message, data=data)


def _handle_recent_transactions(request, parsed, text):
    data = tool_registry.invoke('get_recent_transactions', request.user, limit=5)
    if not data['transactions']:
        return _response('GET_RECENT_TRANSACTIONS',
                         _msg(request, 'no_transactions'), data=data)
    lines = []
    for index, txn in enumerate(data['transactions'], start=1):
        direction = localize('debited' if txn['direction'] == 'DEBIT' else 'credited',
                             _lang(request))
        counterparty = ''
        if txn['beneficiary']:
            counterparty = localize('txn_counterparty', _lang(request),
                                    name=txn['beneficiary'])
        lines.append(localize(
            'txn_line', _lang(request),
            index=index,
            amount=money(txn['amount']),
            direction=direction,
            counterparty=counterparty,
            status=txn['status'].lower(),
            reference=txn['reference'],
        ))
    message = localize('recent_header', _lang(request)) + ' ' + ' '.join(lines)
    return _response('GET_RECENT_TRANSACTIONS', message, data=data,
                     action_url='/banking/transactions/')


def _handle_statement(request, parsed, text):
    account = banking_services.ensure_account(request.user)
    return _response(
        'GET_ACCOUNT_STATEMENT',
        _msg(request, 'statement', account=account.masked_number),
        action_url='/banking/statement/',
        data={'masked_account': account.masked_number},
    )


def _parse_dt(iso):
    """Parse an ISO timestamp into an aware datetime, or None."""
    try:
        dt = timezone.datetime.fromisoformat(iso)
    except (ValueError, TypeError):
        return None
    if dt is not None and not timezone.is_aware(dt):
        dt = timezone.make_aware(dt, timezone.get_default_timezone())
    return dt


def _analyze_transactions(transactions):
    """Derive read-only spending-pattern facts from the customer's history."""
    debits = [t for t in transactions if t['direction'] == 'DEBIT']
    credits = [t for t in transactions if t['direction'] == 'CREDIT']
    total_debit = sum((Decimal(t['amount']) for t in debits), Decimal('0'))
    total_credit = sum((Decimal(t['amount']) for t in credits), Decimal('0'))
    avg_debit = (total_debit / len(debits)) if debits else Decimal('0')
    largest = max(debits, key=lambda t: Decimal(t['amount'])) if debits else None
    now = timezone.now()
    recent_30 = [
        t for t in transactions
        if _parse_dt(t['created_at']) and now - _parse_dt(t['created_at']) <= timedelta(days=30)
    ]
    from collections import Counter
    beneficiaries = Counter(t['beneficiary'] for t in debits if t['beneficiary'])
    top_beneficiary, top_count = beneficiaries.most_common(1)[0] if beneficiaries else (None, 0)
    high_risk = [t for t in transactions if t['risk_level'] == 'HIGH']
    failed = [t for t in transactions if t['failed']]
    return {
        'count': len(transactions),
        'n_debits': len(debits),
        'n_credits': len(credits),
        'total_debit': total_debit,
        'total_credit': total_credit,
        'avg_debit': avg_debit,
        'largest': largest,
        'recent_30': len(recent_30),
        'top_beneficiary': top_beneficiary,
        'top_count': top_count,
        'high_risk': high_risk,
        'failed': failed,
    }


def _money(value, lang):
    return money(value)


def _build_advice_message(analysis, want_fewer, want_more, want_safer, lang):
    n = analysis['count']
    nd = analysis['n_debits']
    nc = analysis['n_credits']
    td = analysis['total_debit']
    tc = analysis['total_credit']
    ad = analysis['avg_debit']
    parts = []

    parts.append(
        f'Based on your last {n} transactions, you made {nd} outgoing payment(s) '
        f'totaling ₹{td:,.2f} and {nc} incoming credit(s) totaling ₹{tc:,.2f}. '
        f'Your average outgoing payment is ₹{ad:,.2f}.'
    )

    if analysis['largest']:
        largest = analysis['largest']
        parts.append(
            f'Your largest outgoing payment was ₹{Decimal(largest["amount"]):,.2f} '
            f'to {largest["beneficiary"] or "an account"} on '
            f'{_parse_dt(largest["created_at"]).strftime("%d %b %Y") if _parse_dt(largest["created_at"]) else "recently"} '
            f'(reference {largest["reference"]}).'
        )

    if analysis['top_beneficiary']:
        parts.append(
            f'You most often send to {analysis["top_beneficiary"]} '
            f'({analysis["top_count"]} time(s)).'
        )

    if analysis['recent_30']:
        parts.append(
            f'In the last 30 days you have {analysis["recent_30"]} transaction(s).'
        )

    if analysis['failed']:
        parts.append(
            f'You have {len(analysis["failed"])} failed transaction(s) — check the reason in your transaction history.'
        )
    if analysis['high_risk']:
        parts.append(
            f'You have {len(analysis["high_risk"])} high-risk transaction(s) flagged — review these carefully.'
        )

    if want_fewer and nd >= 3:
        parts.append(
            'To make fewer transactions: consolidate several small payments into one larger transfer, '
            'schedule regular bills on a single day, and avoid splitting one expense into multiple transfers.'
        )
    elif want_fewer:
        parts.append(
            'Your outgoing frequency is already low, so there is little to consolidate.'
        )

    if want_more and nd <= 2:
        parts.append(
            'Your transaction frequency is low. If you need steadier cash flow, consider smaller, '
            'regular transfers instead of occasional large ones — only within your per-transfer and daily limits.'
        )
    elif want_more:
        parts.append(
            'You already transact regularly; avoid adding transfers just to increase the count.'
        )

    if want_safer:
        parts.append(
            'To make safer transactions: always double-check the beneficiary name and account before confirming, '
            'never share your OTP with anyone, review your statement weekly, avoid sending to unfamiliar '
            'beneficiaries, and treat any high-risk transfer alert seriously.'
        )

    parts.append(
        'This is simulated data for an academic project; no real funds are represented.'
    )
    return ' '.join(parts)


def _translate_if_needed(message, lang):
    if lang == 'en':
        return message
    if not rag_llm.is_configured():
        return message
    prompt = [
        {
            'role': 'system',
            'content': (
                'Translate the following banking advice into the customer language. '
                'Keep all numbers, currency symbols (₹), references, dates and proper nouns exactly as they are. '
                'Do not add, remove or invent any financial facts. Reply only with the translated text, no quotes.'
            ),
        },
        {
            'role': 'user',
            'content': f'Target language: {lang}\n\n{message}',
        },
    ]
    text, _err = rag_llm.chat(prompt, max_tokens=900, temperature=0.3)
    return text or message


def _handle_transaction_advice(request, parsed, text):
    lang = _lang(request)
    data = tool_registry.invoke('get_transaction_history', request.user, limit=100)
    transactions = data.get('transactions', [])
    if not transactions:
        return _response(
            'GET_TRANSACTION_ADVICE',
            _msg(request, 'advice_no_transactions'),
            data=data,
            action_url='/banking/transactions/',
        )

    filters = parsed.filters or {}
    analysis = _analyze_transactions(transactions)
    message = _build_advice_message(
        analysis,
        filters.get('want_fewer', False),
        filters.get('want_more', False),
        filters.get('want_safer', False),
        lang,
    )
    message = _translate_if_needed(message, lang)
    return _response(
        'GET_TRANSACTION_ADVICE',
        message,
        data={
            'count': analysis['count'],
            'n_debits': analysis['n_debits'],
            'n_credits': analysis['n_credits'],
            'total_debit': str(analysis['total_debit']),
            'total_credit': str(analysis['total_credit']),
            'avg_debit': str(analysis['avg_debit']),
            'recent_30': analysis['recent_30'],
            'high_risk': len(analysis['high_risk']),
            'failed': len(analysis['failed']),
        },
        action_url='/banking/transactions/',
    )


def _handle_transaction_status(request, parsed, text):
    transaction = None
    if parsed.reference:
        transaction = banking_services.get_transaction_status(request.user, parsed.reference)
    state_reference = _state(request).get('reference')
    if transaction is None and state_reference:
        transaction = banking_services.get_transaction_status(request.user, state_reference)
    if transaction is None:
        transaction = _latest_transaction(request)
    if transaction is None:
        return _response('GET_TRANSACTION_STATUS',
                         _msg(request, 'txn_not_found'), ok=False)
    to_part = ''
    if transaction.beneficiary_name:
        to_part = localize('txn_to_name', _lang(request),
                           name=transaction.beneficiary_name)
    message = localize(
        'txn_status', _lang(request),
        reference=transaction.reference,
        status=transaction.get_status_display().lower(),
        amount=money(transaction.amount),
        to_part=to_part,
    )
    return _response('GET_TRANSACTION_STATUS', message, data={
        'reference': transaction.reference, 'status': transaction.status,
    }, action_url=f'/banking/transfers/{transaction.reference}/')


def _handle_cancel(request, parsed, text):
    state = _state(request)
    transaction = None
    if parsed.reference:
        transaction = banking_services.get_transaction_status(request.user, parsed.reference)
    if transaction is None and state.get('pending_transaction_id'):
        from banking.models import BankTransaction

        transaction = BankTransaction.objects.filter(
            pk=state['pending_transaction_id'], initiated_by=request.user
        ).first()
    if transaction is None:
        transaction = _latest_transaction(request)

    if transaction is None:
        return _response('CANCEL_PENDING_TRANSACTION',
                         _msg(request, 'no_pending_cancel'), ok=False)

    if not transaction.is_pending:
        return _response(
            'CANCEL_PENDING_TRANSACTION',
            _msg(request, 'already_final',
                 reference=transaction.reference,
                 status=transaction.get_status_display().lower()),
            ok=False, action_url=f'/banking/transfers/{transaction.reference}/',
        )

    try:
        banking_services.cancel_pending_transfer(request.user, transaction.pk)
    except BankingError as exc:
        return _response('CANCEL_PENDING_TRANSACTION', exc.message, ok=False)

    _clear(request)
    return _response(
        'CANCEL_PENDING_TRANSACTION',
        _msg(request, 'cancelled', reference=transaction.reference),
        action_url='/banking/transactions/',
    )


def _handle_loan_products(request, parsed, text):
    from loans.models import LoanProduct

    products = list(LoanProduct.objects.filter(is_active=True).select_related('policy'))
    if not products:
        return _response('CHECK_LOAN_ELIGIBILITY',
                         _msg(request, 'no_loans'), ok=False)

    if parsed.loan_product:
        product = next((p for p in products if p.code == parsed.loan_product), None)
        if product:
            policy = getattr(product, 'policy', None)
            documents = ', '.join(policy.required_documents) if policy and policy.required_documents else 'standard KYC documents'
            message = _msg(
                request, 'loan_product_detail',
                name=product.name,
                min_amount=money(product.min_amount),
                max_amount=money(product.max_amount),
                min_tenure=product.min_tenure_months,
                max_tenure=product.max_tenure_months,
                rate=product.annual_interest_rate,
                documents=documents,
            )
            return _response('CHECK_LOAN_ELIGIBILITY', message, data={
                'product': product.code,
                'min_amount': str(product.min_amount),
                'max_amount': str(product.max_amount),
                'min_tenure_months': product.min_tenure_months,
                'max_tenure_months': product.max_tenure_months,
                'annual_interest_rate': str(product.annual_interest_rate),
            }, action_url=f'/loans/apply/?product={product.code}')

    names = ', '.join(product.name for product in products)
    return _response(
        'CHECK_LOAN_ELIGIBILITY',
        _msg(request, 'loan_list', names=names),
        action_url='/loans/',
    )


def _handle_apply_loan(request, parsed, text):
    url = '/loans/apply/'
    if parsed.loan_product:
        url += f'?product={parsed.loan_product}'
        if parsed.amount:
            url += f'&amount={parsed.amount}'
    return _response(
        'APPLY_FOR_LOAN',
        _msg(request, 'loan_apply'),
        action_url=url,
    )


def _handle_loan_status(request, parsed, text):
    data = tool_registry.invoke('get_loan_application_status', request.user)
    if not data['applications']:
        return _response('CHECK_LOAN_STATUS',
                         _msg(request, 'no_loan_apps'),
                         action_url='/loans/')
    latest = data['applications'][0]
    message = _msg(request, 'loan_status',
                   product=latest['product'],
                   reference=latest['reference'],
                   status=latest['status_display'].lower())
    if latest.get('decision_reason'):
        message += _msg(request, 'loan_reason', reason=latest['decision_reason'])
    return _response('CHECK_LOAN_STATUS', message, data=latest,
                     action_url=f'/loans/applications/{latest["reference"]}/')


def _handle_change_password(request, parsed, text):
    return _response(
        'CHANGE_PASSWORD',
        _msg(request, 'change_password'),
        action_url='/account/password/',
    )


def _handle_reset_password(request, parsed, text):
    return _response(
        'RESET_PASSWORD',
        _msg(request, 'reset_password'),
        action_url='/forgot-password/',
    )


def _handle_update_profile(request, parsed, text):
    return _response(
        'UPDATE_PROFILE',
        _msg(request, 'update_profile'),
        action_url='/account/profile/',
    )


def _handle_banking_question(request, parsed, text):
    try:
        from rag.answer_service import answer_question

        result = answer_question(request.user, parsed.raw, lang=_lang(request),
                                  create_conversation=False)
    except Exception:
        return _response(
            'GET_BANKING_INFORMATION',
            _msg(request, 'kb_unavailable'),
            ok=False,
        )
    message = result['answer']
    return _response(
        'GET_BANKING_INFORMATION', message,
        sources=result.get('sources', []),
        data={'grounded': result.get('grounded', False)},
        action_url='/assistant/doubt-center/',
    )


def _handle_security_alerts(request, parsed, text):
    events = SecurityEvent.objects.filter(
        user=request.user, severity__in=('WARNING', 'CRITICAL')
    ).order_by('-created_at')[:5]
    if not events:
        return _response('GET_SECURITY_ALERTS',
                         _msg(request, 'no_security_alerts'))
    descriptions = '; '.join(
        f'{event.get_event_type_display()} on '
        f'{timezone.localtime(event.created_at).strftime("%d %b at %I:%M %p")}'
        for event in events
    )
    return _response(
        'GET_SECURITY_ALERTS',
        _msg(request, 'security_alerts', count=len(events), descriptions=descriptions),
        action_url='/account/security/',
    )


def _handle_help(request, parsed, text):
    return _response(
        'HELP',
        _msg(request, 'help'),
    )


# ---------------------------------------------------------------------------
# Transaction disputes (fraud / mistake reports) - chat only
# ---------------------------------------------------------------------------
def _dispute_reason_options(lang):
    return [
        {
            'id': code,
            'name': localize(key, lang),
            'masked_account': code.lower(),
            'kind': 'reason',
        }
        for code, key in DISPUTE_REASON_KEYS
    ]


def _with_reference(parsed, reference):
    return replace(parsed, reference=reference)


def _picked_dispute_reference(state, text):
    """The reference the customer chose (a chip, a number or the text itself)."""
    text = (text or '').strip()
    options = state.get('options') or []
    if text.isdigit():
        index = int(text)
        if 1 <= index <= len(options):
            return options[index - 1].get('id', '')
        return ''
    if re.fullmatch(r'[A-Za-z]{2,6}-[A-Za-z0-9]{8}', text):
        return text.upper()
    return ''


def _picked_dispute_reason(text):
    """Map the answer to one of the offered reasons."""
    text = (text or '').strip()
    if not text:
        return ''
    if text.isdigit():
        index = int(text)
        if 1 <= index <= len(DISPUTE_REASON_IDS):
            return DISPUTE_REASON_IDS[index - 1]
        return ''
    lowered = text.lower()
    for code in DISPUTE_REASON_IDS:
        if lowered == code.lower() or lowered.startswith(code.lower()):
            return code
    for code, key in DISPUTE_REASON_KEYS:
        if localize(key, 'en').lower() in lowered:
            return code
    return ''


def _handle_report_dispute(request, parsed, text):
    """Report a fraudulent or mistaken transaction - the chat does the rest."""
    lang = _lang(request)
    state = _state(request)
    reference = (parsed.reference or state.get('dispute_reference') or '').strip().upper()

    if not reference:
        transactions = banking_services.recent_transactions(request.user, limit=5)
        if not transactions:
            return _response('REPORT_DISPUTE', _msg(request, 'dispute_not_found'))
        options = []
        for transaction in transactions:
            counterparty = transaction.beneficiary_name or (
                'credit' if transaction.destination_account_id else 'debit'
            )
            options.append({
                'id': transaction.reference,
                'name': f'{transaction.reference} - {money(transaction.amount)} - {counterparty}',
                'masked_account': transaction.reference,
                'kind': 'dispute',
            })
        _remember(request, awaiting='dispute_reference', options=options)
        return _response(
            'REPORT_DISPUTE',
            _msg(request, 'dispute_recent', listing=_listing(options)),
            options=options,
        )

    transaction = dispute_service.find_transaction(request.user, reference)
    if transaction is None:
        return _response('REPORT_DISPUTE', _msg(request, 'dispute_not_found'), ok=False)

    reason = parsed.dispute_reason if parsed.dispute_reason in DISPUTE_REASON_IDS else ''
    if not reason:
        options = _dispute_reason_options(lang)
        _remember(request, awaiting='dispute_reason', dispute_reference=reference,
                  options=options)
        summary = _dispute_summary(request, transaction)
        return _response(
            'REPORT_DISPUTE',
            f'{summary} {_msg(request, "dispute_choose", listing=_listing(options))}',
            options=options,
        )

    return _open_dispute(request, transaction, reason, details=text)


def _dispute_summary(request, transaction):
    direction = dispute_service.direction_for(request.user, transaction)
    counterparty = transaction.beneficiary_name or (
        'credit to your account' if direction == 'CREDIT' else 'debit from your account'
    )
    return (f'{transaction.reference}: {money(transaction.amount)} '
            f'({transaction.get_status_display().lower()}, {counterparty}).')


def _open_dispute(request, transaction, reason, details=''):
    """Raise the dispute and send the customer a Telegram verification code."""
    lang = _lang(request)
    request.session.save()
    try:
        prepared = dispute_service.open_dispute(
            request.user, transaction, reason=reason, details=details,
            session_key=request.session.session_key or '',
        )
    except BankingError as exc:
        return _response('REPORT_DISPUTE', exc.message, ok=False)
    except Exception:
        logger.exception('Could not open the dispute for user %s', request.user.pk)
        return _response('REPORT_DISPUTE', _msg(request, 'generic_error'), ok=False)

    dispute = prepared.dispute
    if prepared.duplicate:
        return _response(
            'REPORT_DISPUTE',
            _msg(request, 'dispute_already_open', reference=dispute.reference,
                 transaction=transaction.reference),
            data={'dispute': dispute.reference, 'otp_kind': 'dispute'},
        )

    message = _msg(request, 'dispute_opened', reference=dispute.reference,
                   transaction=transaction.reference, amount=money(dispute.amount))
    # OTP delivered securely (Telegram) and masked from UI/speech
    _remember(request, awaiting='dispute_otp', dispute_reference=dispute.reference)
    return _response(
        'REPORT_DISPUTE', message, requires_otp=True,
        data={'dispute': dispute.reference, 'otp_kind': 'dispute',
              'transaction': transaction.reference},
    )


def confirm_dispute_code(request, otp):
    """Confirm the dispute with the code that was sent to Telegram."""
    lang = _lang(request)
    state = _state(request)
    dispute_reference = state.get('dispute_reference', '')
    outcome = dispute_service.confirm_dispute(
        request.user, dispute_reference, otp,
        session_key=request.session.session_key or '',
    )

    if outcome.ok and outcome.status == DisputeStatus.REVERSED:
        _clear(request)
        message = _msg(request, 'dispute_reversed', amount=money(outcome.reversed_amount),
                       reference=outcome.dispute.reference)
    elif outcome.ok:
        _clear(request)
        message = _msg(request, 'dispute_under_review', reference=outcome.dispute.reference)
    elif outcome.status == 'invalid':
        message = _msg(request, 'dispute_invalid_code')
    else:
        message = outcome.message

    return _response(
        'REPORT_DISPUTE', message, ok=outcome.ok,
        data={
            'dispute': outcome.dispute.reference if outcome.dispute else '',
            'status': outcome.status,
            'reversed_amount': str(outcome.reversed_amount),
        },
        action_url='/banking/disputes/',
    )


def _handle_check_disputes(request, parsed, text):
    """Show the customer the status of their dispute requests."""
    lang = _lang(request)
    disputes = dispute_service.list_disputes(request.user, limit=5)
    if not disputes:
        return _response('CHECK_DISPUTES', _msg(request, 'dispute_none'),
                         action_url='/banking/disputes/')
    lines = []
    for dispute in disputes:
        lines.append(_msg(request, 'dispute_status_line', reference=dispute.reference,
                           transaction=dispute.transaction.reference,
                           amount=money(dispute.amount),
                           status=dispute.get_status_display()))
    return _response('CHECK_DISPUTES', _msg(request, 'dispute_list', listing='; '.join(lines)),
                     action_url='/banking/disputes/')


def _handle_unknown(request, parsed, text):
    """Fallback: greetings, small talk and general questions go to the
    conversational RAG service (retrieval first, then the LLM).  It can only
    ever reply with words - no banking action is taken."""
    try:
        from rag.answer_service import conversational_reply

        result = conversational_reply(request.user, text, lang=_lang(request),
                                       create_conversation=False)
    except Exception:
        logger.exception('Conversational fallback failed for user %s', request.user.pk)
        result = None

    if result:
        intent = 'GENERAL_CHAT' if result.get('kind') in (
            'greeting', 'how_are_you', 'thanks', 'farewell', 'general'
        ) else 'UNKNOWN_INTENT'
        grounded = result.get('grounded', False)
        return _response(
            intent, result['answer'],
            ok=result.get('kind') != 'limitation',
            sources=result.get('sources', []),
            data={'grounded': grounded, 'kind': result.get('kind', '')},
            action_url='/assistant/doubt-center/' if grounded else '',
        )

    return _response(
        'UNKNOWN_INTENT',
        _msg(request, 'unknown'),
        ok=False,
    )


def language_of(request):
    """Language the assistant will reply in (session preference)."""
    return resolve_language(request.session.get(LANG_SESSION_KEY, DEFAULT_LANG), '')


def reply_bcp47(request):
    return bcp47(language_of(request))
