"""Secure banking service layer.

This module is the only place that prepares, confirms and cancels transfers.
Views, the voice assistant and any AI tool call must go through it.  Every
public function re-validates identity, ownership, limits and state; nothing is
trusted from the browser or from generated text.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal

from django.conf import settings
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.utils import timezone

from security import otp_service, rate_limits
from security.audit import record_event
from security.fraud_detection import assess_transfer_risk
from security.models import OTPPurpose, RiskAssessment, SecurityEventType, Severity

from . import ledger, validators
from .exceptions import (
    AccountNotAvailable,
    AmbiguousBeneficiary,
    BankingError,
    InsufficientFunds,
    InvalidTransactionState,
    UnknownBeneficiary,
    ValidationError,
)
from .models import (
    AccountStatus,
    BankAccount,
    BankTransaction,
    Beneficiary,
    LedgerEntry,
    PENDING_STATUSES,
    TransactionStatus,
    TransactionType,
)
from .utils import new_reference


@dataclass
class PreparedTransfer:
    transaction: BankTransaction
    otp_sent: bool
    otp_error: str = ''
    debug_otp: str = ''
    debug_otp1: str = ''
    debug_otp2: str = ''
    requires_two_step: bool = False
    requires_pin: bool = False
    duplicate: bool = False
    risk: dict = field(default_factory=dict)


@dataclass
class TransferOutcome:
    ok: bool
    status: str
    message: str
    transaction: BankTransaction = None
    duplicate: bool = False


def _notify(function_name, *args, **kwargs):
    """Notifications must never break a committed financial operation."""
    try:
        from telegram_notifications import services as notifier
        getattr(notifier, function_name)(*args, **kwargs)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Accounts
# ---------------------------------------------------------------------------
def _generate_unique_account_number():
    from .utils import new_account_number

    for _ in range(20):
        number = new_account_number()
        if not BankAccount.objects.filter(account_number=number).exists():
            return number
    raise AccountNotAvailable('Could not allocate an account number. Please try again.')


def create_account(user, *, account_type='SAVINGS', opening_balance=None):
    opening_balance = (Decimal(str(opening_balance))
                       if opening_balance is not None
                       else Decimal(str(settings.DEMO_OPENING_BALANCE)))
    account = BankAccount.objects.create(
        user=user,
        account_number=_generate_unique_account_number(),
        account_type=account_type,
        balance=Decimal('0.00'),
    )
    if opening_balance > 0:
        ledger.credit_account(
            account, opening_balance, actor=user, transaction_type=TransactionType.OPENING,
            remarks='Simulated opening balance', reference_prefix='OPEN',
        )
        account.refresh_from_db()
    return account


def ensure_account(user):
    """Return the customer's active account, creating a simulated one if needed."""
    account = BankAccount.objects.filter(user=user, status=AccountStatus.ACTIVE).order_by('id').first()
    if account:
        return account
    with db_transaction.atomic():
        account = BankAccount.objects.filter(user=user).order_by('id').first()
        if account:
            return account
        return create_account(user)


def get_available_balance(user, account=None):
    account = account or ensure_account(user)
    if account.user_id != user.pk:
        raise AccountNotAvailable('You do not have access to this account.')
    pending = BankTransaction.objects.filter(
        source_account=account,
        status__in=(TransactionStatus.AWAITING_CONFIRMATION, TransactionStatus.AWAITING_OTP),
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    return max((account.balance - pending).quantize(Decimal('0.01')), Decimal('0.00'))


def _start_of_today():
    now = timezone.localtime()
    start = datetime.combine(now.date(), time.min)
    return timezone.make_aware(start, timezone.get_current_timezone())


def daily_transferred_today(account):
    total = BankTransaction.objects.filter(
        source_account=account,
        status=TransactionStatus.SUCCESSFUL,
        transaction_type=TransactionType.TRANSFER,
        completed_at__gte=_start_of_today(),
    ).aggregate(total=Sum('amount'))['total']
    return (total or Decimal('0.00')).quantize(Decimal('0.01'))


# ---------------------------------------------------------------------------
# Beneficiaries
# ---------------------------------------------------------------------------
def resolve_beneficiary(user, *, name=None, beneficiary_id=None):
    """Resolve a payee uniquely, or raise a clarification error."""
    if beneficiary_id:
        beneficiary = Beneficiary.objects.filter(
            pk=beneficiary_id, owner=user, is_active=True
        ).first()
        if not beneficiary:
            raise UnknownBeneficiary('That beneficiary was not found in your list.')
        return beneficiary

    text = validators.validate_beneficiary_name(name)
    exact = Beneficiary.objects.filter(owner=user, is_active=True).filter(
        Q(name__iexact=text) | Q(nickname__iexact=text)
    )
    matches = list(exact)
    if not matches:
        matches = list(
            Beneficiary.objects.filter(owner=user, is_active=True, name__icontains=text)
        )

    if not matches:
        from .indic import find_beneficiary_matches
        all_user_bens = list(Beneficiary.objects.filter(owner=user, is_active=True))
        matches = find_beneficiary_matches(text, all_user_bens)

    if not matches:
        raise UnknownBeneficiary(
            f'No registered beneficiary matches "{text}". Please add the beneficiary first.',
            details={'available': [
                {'id': b.pk, 'name': b.name, 'masked_account': b.masked_number}
                for b in Beneficiary.objects.filter(owner=user, is_active=True)[:10]
            ]},
        )

    # Remove duplicates by name but keep distinct accounts: the user must choose.
    if len(matches) > 1:
        candidates = [
            {'id': b.pk, 'name': b.name, 'masked_account': b.masked_number,
             'bank_name': b.bank_name}
            for b in matches
        ]
        raise AmbiguousBeneficiary(
            f'More than one beneficiary matches "{text}". Which one should I use?',
            candidates,
        )
    return matches[0]


def add_beneficiary(user, *, name, account_number, bank_name='', nickname=''):
    name = validators.validate_beneficiary_name(name)
    account_number = validators.validate_account_number(account_number)
    if Beneficiary.objects.filter(owner=user, account_number=account_number).exists():
        raise ValidationError('This account is already in your beneficiary list.')

    linked = BankAccount.objects.filter(account_number=account_number).first()
    if linked and linked.user_id == user.pk:
        raise ValidationError('You cannot add your own account as a beneficiary.')

    beneficiary = Beneficiary.objects.create(
        owner=user,
        name=name,
        account_number=account_number,
        bank_name=bank_name[:100],
        nickname=nickname[:60],
        linked_account=linked,
        is_active=True,
    )
    _notify('send_beneficiary_added_notification', user, beneficiary)
    record_event(user=user, event_type=SecurityEventType.ADMIN_ACTION,
                 description='Beneficiary added', metadata={'beneficiary_id': beneficiary.pk})
    return beneficiary


# ---------------------------------------------------------------------------
# Transfers
# ---------------------------------------------------------------------------
def _lock_transaction(transaction_id, user=None):
    qs = BankTransaction.objects.select_for_update().select_related(
        'source_account', 'destination_account', 'beneficiary'
    )
    txn = qs.filter(pk=transaction_id).first()
    if txn is None:
        raise InvalidTransactionState('Transaction not found.')
    if user is not None and txn.initiated_by_id != user.pk:
        raise AccountNotAvailable('You do not have access to this transaction.')
    return txn


@db_transaction.atomic
def prepare_transfer(user, *, amount, beneficiary=None, beneficiary_id=None,
                     beneficiary_name='', remarks='', idempotency_key=None,
                     account=None, session_key='', source='manual'):
    """Validate and prepare a transfer, issuing a bound transaction OTP.

    No money moves here.  The transaction is left in ``AWAITING_OTP``.
    """
    account = account or ensure_account(user)
    if account.user_id != user.pk:
        raise AccountNotAvailable('You do not have access to this account.')
    if account.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable('This account is not active.')

    amount = validators.validate_transfer_amount(amount, account)
    remarks = validators.clean_remarks(remarks)

    if beneficiary is None:
        beneficiary = resolve_beneficiary(
            user, name=beneficiary_name, beneficiary_id=beneficiary_id
        )
    if beneficiary.owner_id != user.pk or not beneficiary.is_active:
        raise UnknownBeneficiary('That beneficiary is not available on your account.')

    destination = beneficiary.linked_account
    if destination is None or destination.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable(
            'This beneficiary is outside the simulated bank. '
            'Transfers are only supported between simulated AURIS accounts.'
        )
    if destination.user_id == user.pk:
        raise ValidationError('You cannot transfer money to your own account.')

    daily_total = daily_transferred_today(account)
    if daily_total + amount > account.daily_transfer_limit:
        raise ValidationError(
            f'This transfer would exceed your daily limit of '
            f'₹{account.daily_transfer_limit:,.2f}. Already transferred today: '
            f'₹{daily_total:,.2f}.'
        )

    key = (idempotency_key or '').strip() or f'auto-{uuid.uuid4().hex}'
    existing = BankTransaction.objects.filter(idempotency_key=key).first()
    if existing:
        if existing.initiated_by_id != user.pk:
            raise ValidationError('Invalid request token.')
        return PreparedTransfer(
            transaction=existing, otp_sent=False, duplicate=True,
            otp_error='This transfer was already prepared.',
        )

    available = get_available_balance(user, account)
    if amount > available:
        record_event(
            user=user, event_type=SecurityEventType.TRANSFER_FAILED,
            severity=Severity.WARNING, description='Transfer rejected: insufficient funds',
            metadata={'amount': str(amount)},
        )
        raise InsufficientFunds(
            f'Insufficient available balance. Your available balance is '
            f'₹{available:,.2f}.'
        )

    risk = assess_transfer_risk(
        user, account, amount, beneficiary, beneficiary.is_recent()
    )

    profile = getattr(user, 'banking_profile', None)
    use_pin = bool(profile and profile.has_transaction_pin)

    is_high_value = (not use_pin) and (amount > account.per_transaction_limit)
    if amount > account.per_transaction_limit:
        risk['level'] = 'HIGH'
        risk['score'] = max(risk.get('score', 0), 75)
        signals = list(risk.get('signals', []))
        signals.append(f'Huge transaction: exceeds transfer limit of ₹{account.per_transaction_limit:,.2f}')
        risk['signals'] = signals

    txn = BankTransaction.objects.create(
        reference=new_reference('TXN'),
        transaction_type=TransactionType.TRANSFER,
        status=TransactionStatus.AWAITING_OTP,
        initiated_by=user,
        source_account=account,
        destination_account=destination,
        beneficiary=beneficiary,
        beneficiary_name=beneficiary.name,
        beneficiary_account_number=beneficiary.account_number,
        amount=amount,
        remarks=remarks,
        idempotency_key=key,
        risk_level=risk['level'],
        risk_score=risk['score'],
        requires_two_step=is_high_value,
    )
    RiskAssessment.objects.create(
        transaction=txn, user=user, score=risk['score'],
        level=risk['level'], signals=risk['signals'],
    )
    ledger.audit(txn, 'PREPARED', actor=user, details={
        'source': source, 'risk_level': risk['level'], 'signals': risk['signals'],
        'requires_two_step': is_high_value, 'requires_pin': use_pin,
    })

    if use_pin:
        otp_sent = False
        otp_error = ''
        debug_otp1 = ''
        debug_otp2 = ''
        debug_otp = ''
    elif is_high_value:
        challenge1, code1 = otp_service.create_challenge(
            user, OTPPurpose.TRANSACTION,
            session_key=session_key,
            transaction=txn,
            context={'amount': str(amount), 'beneficiary_id': beneficiary.pk,
                     'beneficiary_name': beneficiary.name,
                     'destination': destination.masked_number,
                     'step': 1},
            ttl_seconds=settings.TRANSACTION_OTP_VALIDITY_SECONDS,
        )
        challenge2, code2 = otp_service.create_challenge(
            user, OTPPurpose.TRANSACTION_STEP2,
            session_key=session_key,
            transaction=txn,
            context={'amount': str(amount), 'beneficiary_id': beneficiary.pk,
                     'beneficiary_name': beneficiary.name,
                     'destination': destination.masked_number,
                     'step': 2},
            ttl_seconds=settings.TRANSACTION_OTP_VALIDITY_SECONDS,
        )
        otp_sent, otp_error = _notify_send_huge_transaction_otp(
            user, txn, account.per_transaction_limit, code1, code2, challenge1.expires_at
        )
        show_debug = not otp_sent and settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE
        debug_otp1 = code1 if show_debug else ''
        debug_otp2 = code2 if show_debug else ''
        debug_otp = f'{code1} (OTP 1), {code2} (OTP 2)' if (debug_otp1 and debug_otp2) else ''
    else:
        challenge, code1 = otp_service.create_challenge(
            user, OTPPurpose.TRANSACTION,
            session_key=session_key,
            transaction=txn,
            context={'amount': str(amount), 'beneficiary_id': beneficiary.pk,
                     'beneficiary_name': beneficiary.name,
                     'destination': destination.masked_number},
            ttl_seconds=settings.TRANSACTION_OTP_VALIDITY_SECONDS,
        )
        otp_sent, otp_error = _notify_send_transaction_otp(
            user, txn, code1, challenge.expires_at
        )
        show_debug = not otp_sent and settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE
        debug_otp1 = code1 if show_debug else ''
        debug_otp2 = ''
        debug_otp = debug_otp1

    record_event(
        user=user, event_type=SecurityEventType.TRANSFER_INITIATED,
        severity=Severity.INFO, description='Transfer prepared',
        metadata={'reference': txn.reference, 'amount': str(amount),
                  'risk_level': risk['level'], 'requires_two_step': is_high_value},
    )
    if risk['level'] == 'HIGH':
        record_event(
            user=user, event_type=SecurityEventType.HIGH_VALUE_ATTEMPT,
            severity=Severity.WARNING,
            description='High-risk/huge transfer prepared',
            metadata={'reference': txn.reference, 'score': risk['score'],
                      'limit': str(account.per_transaction_limit)},
        )

    return PreparedTransfer(
        transaction=txn, otp_sent=otp_sent, otp_error=otp_error,
        debug_otp=debug_otp, debug_otp1=debug_otp1, debug_otp2=debug_otp2,
        requires_two_step=is_high_value, requires_pin=use_pin, risk=risk,
    )


def _notify_send_huge_transaction_otp(user, txn, limit, code1, code2, expires_at):
    try:
        from telegram_notifications.services import send_huge_transaction_otp
        return send_huge_transaction_otp(user, txn, limit, code1, code2, expires_at)
    except Exception as exc:  # pragma: no cover - defensive
        return False, f'Notification service error: {exc}'


def _notify_send_transaction_otp(user, txn, code, expires_at):
    try:
        from telegram_notifications.services import send_transaction_otp
        return send_transaction_otp(user, txn, code, expires_at)
    except Exception as exc:  # pragma: no cover - defensive
        return False, f'Notification service error: {exc}'


def confirm_transfer(user, transaction_id, otp, *, session_key='', otp2=None):
    """Verify the bound OTP (or two OTPs for huge transactions) and post the ledger entries."""
    import re

    txn = BankTransaction.objects.filter(pk=transaction_id).first()
    if txn is None or txn.initiated_by_id != user.pk:
        return TransferOutcome(False, 'not_found', 'Transaction not found.')

    if txn.status == TransactionStatus.SUCCESSFUL:
        return TransferOutcome(True, 'successful',
                               'This transfer has already been completed.', txn, duplicate=True)
    if txn.status != TransactionStatus.AWAITING_OTP:
        return TransferOutcome(False, txn.status.lower(),
                               f'This transaction is {txn.get_status_display().lower()} '
                               'and cannot be confirmed.', txn)

    from security.models import OTPChallenge
    profile = getattr(user, 'banking_profile', None)
    has_otp_challenge = OTPChallenge.objects.filter(
        user=user, transaction=txn,
        purpose__in=(OTPPurpose.TRANSACTION, OTPPurpose.TRANSACTION_STEP2),
    ).exists()

    if profile and profile.has_transaction_pin and not has_otp_challenge:
        pin_limit = rate_limits.hit('txn-pin', f'{user.pk}:{txn.pk}', 5, 300)
        if not pin_limit.allowed:
            BankTransaction.objects.filter(
                pk=txn.pk, status=TransactionStatus.AWAITING_OTP
            ).update(status=TransactionStatus.EXPIRED,
                     failure_reason='Too many incorrect Transaction PIN attempts.')
            return TransferOutcome(False, 'locked', 'Too many incorrect PIN attempts. Please start a new transfer.', txn)
        pin_code = str(otp or '').strip()
        if not profile.check_transaction_pin(pin_code):
            record_event(
                user=user, event_type=SecurityEventType.OTP_FAILED,
                severity=Severity.WARNING,
                description='Transaction PIN rejected',
                metadata={'reference': txn.reference},
            )
            return TransferOutcome(False, 'invalid', 'Incorrect Transaction PIN. Please try again.', txn)
        rate_limits.clear('txn-pin', f'{user.pk}:{txn.pk}')
    elif txn.requires_two_step:
        code1 = ''
        code2 = ''
        if otp2:
            code1 = str(otp).strip()
            code2 = str(otp2).strip()
        else:
            extracted = re.findall(r'\b\d{6}\b', str(otp))
            if len(extracted) >= 2:
                code1, code2 = extracted[0], extracted[1]
            elif len(extracted) == 1:
                return TransferOutcome(
                    False, 'otp_required',
                    'This huge transaction requires two-step verification. Please provide both OTP 1 and OTP 2.',
                    txn,
                )
            else:
                return TransferOutcome(
                    False, 'otp_required',
                    'Please enter the two verification codes sent to your Telegram.',
                    txn,
                )

        result1 = otp_service.verify_challenge(
            user, OTPPurpose.TRANSACTION, code1,
            session_key=session_key, transaction=txn,
        )
        if not result1.ok:
            record_event(
                user=user, event_type=SecurityEventType.OTP_FAILED,
                severity=Severity.WARNING,
                description=f'Transaction OTP 1 rejected ({result1.status})',
                metadata={'reference': txn.reference},
            )
            if result1.status in ('expired', 'locked', 'missing'):
                BankTransaction.objects.filter(
                    pk=txn.pk, status=TransactionStatus.AWAITING_OTP
                ).update(status=TransactionStatus.EXPIRED,
                         failure_reason='Transaction authorization expired.')
            return TransferOutcome(False, result1.status, f'OTP 1 failed: {result1.message}', txn)

        result2 = otp_service.verify_challenge(
            user, OTPPurpose.TRANSACTION_STEP2, code2,
            session_key=session_key, transaction=txn,
        )
        if not result2.ok:
            record_event(
                user=user, event_type=SecurityEventType.OTP_FAILED,
                severity=Severity.WARNING,
                description=f'Transaction OTP 2 rejected ({result2.status})',
                metadata={'reference': txn.reference},
            )
            if result2.status in ('expired', 'locked', 'missing'):
                BankTransaction.objects.filter(
                    pk=txn.pk, status=TransactionStatus.AWAITING_OTP
                ).update(status=TransactionStatus.EXPIRED,
                         failure_reason='Transaction authorization expired.')
            return TransferOutcome(False, result2.status, f'OTP 2 failed: {result2.message}', txn)
    else:
        result = otp_service.verify_challenge(
            user, OTPPurpose.TRANSACTION, otp,
            session_key=session_key, transaction=txn,
        )
        if not result.ok:
            record_event(
                user=user, event_type=SecurityEventType.OTP_FAILED,
                severity=Severity.WARNING, description=f'Transaction OTP rejected ({result.status})',
                metadata={'reference': txn.reference},
            )
            if result.status in ('expired', 'locked', 'missing'):
                BankTransaction.objects.filter(
                    pk=txn.pk, status=TransactionStatus.AWAITING_OTP
                ).update(status=TransactionStatus.EXPIRED,
                         failure_reason='Transaction authorization expired.')
            return TransferOutcome(False, result.status, result.message, txn)

    try:
        txn = ledger.post_transfer(txn.pk, actor=user)
    except BankingError as exc:
        BankTransaction.objects.filter(pk=txn.pk).update(
            status=TransactionStatus.FAILED, failure_reason=str(exc.message)[:255]
        )
        txn.refresh_from_db()
        record_event(
            user=user, event_type=SecurityEventType.TRANSFER_FAILED,
            severity=Severity.WARNING, description='Transfer failed during posting',
            metadata={'reference': txn.reference, 'reason': exc.code},
        )
        _notify('send_transaction_failure_notification', user, txn, exc.message)
        return TransferOutcome(False, 'failed', exc.message, txn)
    except Exception:
        BankTransaction.objects.filter(pk=txn.pk).update(
            status=TransactionStatus.FAILED,
            failure_reason='Unexpected processing error.',
        )
        txn.refresh_from_db()
        return TransferOutcome(False, 'failed',
                               'The transfer could not be completed. Please try again.', txn)

    record_event(
        user=user, event_type=SecurityEventType.TRANSFER_SUCCESS,
        severity=Severity.INFO, description='Transfer completed',
        metadata={'reference': txn.reference, 'amount': str(txn.amount)},
    )
    _notify('send_transaction_success_notification', user, txn)
    if txn.destination_account and txn.destination_account.user_id != user.pk:
        _notify('send_transaction_received_notification',
                txn.destination_account.user, txn)

    txn.refresh_from_db()
    return TransferOutcome(
        True, 'successful',
        f'Transfer of ₹{txn.amount:,.2f} to {txn.beneficiary_name} completed successfully.',
        txn,
    )


def cancel_pending_transfer(user, transaction_id):
    with db_transaction.atomic():
        txn = _lock_transaction(transaction_id, user=user)
        if txn.status not in (TransactionStatus.AWAITING_OTP,
                              TransactionStatus.AWAITING_CONFIRMATION,
                              TransactionStatus.DRAFT):
            raise InvalidTransactionState(
                f'This transaction is {txn.get_status_display().lower()} and cannot be cancelled.'
            )
        txn.status = TransactionStatus.CANCELLED
        txn.failure_reason = 'Cancelled by customer.'
        txn.save(update_fields=['status', 'failure_reason', 'updated_at'])
        otp_service.invalidate_challenges(user, OTPPurpose.TRANSACTION, transaction=txn)
        ledger.audit(txn, 'CANCELLED', actor=user)
    record_event(
        user=user, event_type=SecurityEventType.TRANSFER_CANCELLED,
        severity=Severity.INFO, description='Transfer cancelled',
        metadata={'reference': txn.reference},
    )
    _notify('send_transaction_cancelled_notification', user, txn)
    return txn


def get_transaction_status(user, reference):
    txn = BankTransaction.objects.filter(
        Q(reference=reference) | Q(pk=reference if str(reference).isdigit() else None),
        initiated_by=user,
    ).first()
    if not txn:
        return None
    return txn


def recent_transactions(user, limit=10):
    account = ensure_account(user)
    return BankTransaction.objects.filter(
        Q(source_account=account) | Q(destination_account=account)
    ).exclude(status__in=(TransactionStatus.DRAFT, TransactionStatus.AWAITING_CONFIRMATION)) \
     .select_related('source_account', 'destination_account')[:limit]


def get_account_statement(user, *, account=None, start=None, end=None, limit=200):
    account = account or ensure_account(user)
    if account.user_id != user.pk:
        raise AccountNotAvailable('You do not have access to this account.')
    entries = LedgerEntry.objects.filter(account=account).select_related('transaction')
    if start:
        entries = entries.filter(created_at__date__gte=start)
    if end:
        entries = entries.filter(created_at__date__lte=end)
    return entries.order_by('-created_at')[:limit]


def summary_totals(user, account=None):
    account = account or ensure_account(user)
    credits = LedgerEntry.objects.filter(
        account=account, direction='CREDIT',
        created_at__gte=_start_of_today(),
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    debits = LedgerEntry.objects.filter(
        account=account, direction='DEBIT',
        created_at__gte=_start_of_today(),
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
    return {'credits': credits, 'debits': debits}


def rate_limit_voice_transfer(user):
    """Throttle transfer attempts initiated from the voice channel."""
    result = rate_limits.hit(
        'voice-transfer', user.pk, 10, settings.RATE_LIMIT_WINDOW_SECONDS
    )
    if not result.allowed:
        record_event(
            user=user, event_type=SecurityEventType.RATE_LIMITED,
            severity=Severity.WARNING, description='Voice transfer rate limit hit',
        )
    return result
