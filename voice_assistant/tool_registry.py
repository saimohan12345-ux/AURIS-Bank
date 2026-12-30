"""Whitelisted backend tools an AI/voice layer may call.

There is deliberately no generic SQL, shell, file or model execution tool.
Every handler re-scopes data to the authenticated user and read-only tools are
separated from the one mutating tool (``prepare_transfer``), which can only
*prepare* a transfer - execution still requires an OTP through
``banking.services.confirm_transfer``.
"""

from dataclasses import dataclass

from banking import services as banking_services
from banking.exceptions import BankingError


class ToolNotAllowed(Exception):
    pass


@dataclass
class Tool:
    name: str
    description: str
    handler: callable
    mutating: bool = False


TOOLS = {}


def tool(name, description, mutating=False):
    def decorator(handler):
        TOOLS[name] = Tool(name=name, description=description, handler=handler,
                           mutating=mutating)
        return handler
    return decorator


def invoke(name, user, **kwargs):
    if not getattr(user, 'is_authenticated', False):
        raise ToolNotAllowed('Authentication is required.')
    if name not in TOOLS:
        raise ToolNotAllowed(f'Unknown tool: {name}')
    return TOOLS[name].handler(user, **kwargs)


def describe_tools():
    return [
        {'name': t.name, 'description': t.description, 'mutating': t.mutating}
        for t in TOOLS.values()
    ]


@tool('get_balance', 'Read the customer\'s own available and ledger balance.')
def get_balance(user):
    from banking.utils import money

    account = banking_services.ensure_account(user)
    available = banking_services.get_available_balance(user, account)
    return {
        'masked_account': account.masked_number,
        'available_balance': str(available),
        'available_balance_display': money(available),
        'ledger_balance': str(account.balance),
        'ledger_balance_display': money(account.balance),
    }


@tool('get_transaction_history', 'Read the customer\'s own transaction history for spending pattern analysis.')
def get_transaction_history(user, limit=100):
    from django.db.models import Q
    from banking.models import BankTransaction, TransactionStatus
    from banking.utils import money

    limit = min(max(int(limit or 100), 1), 200)
    account = banking_services.ensure_account(user)
    transactions = BankTransaction.objects.filter(
        Q(source_account=account) | Q(destination_account=account)
    ).exclude(status__in=(TransactionStatus.DRAFT, TransactionStatus.AWAITING_CONFIRMATION)) \
     .select_related('source_account', 'destination_account', 'beneficiary')[:limit]
    return {
        'count': len(transactions),
        'transactions': [
            {
                'reference': txn.reference,
                'status': txn.status,
                'status_display': txn.get_status_display(),
                'amount': str(txn.amount),
                'amount_display': money(txn.amount),
                'beneficiary': txn.beneficiary_name,
                'direction': 'DEBIT' if txn.source_account and txn.source_account.user_id == user.pk else 'CREDIT',
                'risk_level': txn.risk_level,
                'risk_score': txn.risk_score,
                'created_at': txn.created_at.isoformat(),
                'failed': txn.status == TransactionStatus.FAILED,
            }
            for txn in transactions
        ],
    }


@tool('get_recent_transactions', 'Read the customer\'s own recent transactions.')
def get_recent_transactions(user, limit=5):
    limit = min(max(int(limit or 5), 1), 20)
    transactions = banking_services.recent_transactions(user, limit=limit)
    return {
        'count': len(transactions),
        'transactions': [
            {
                'reference': txn.reference,
                'status': txn.status,
                'amount': str(txn.amount),
                'beneficiary': txn.beneficiary_name,
                'direction': 'DEBIT' if txn.source_account and txn.source_account.user_id == user.pk
                else 'CREDIT',
                'created_at': txn.created_at.isoformat(),
            }
            for txn in transactions
        ],
    }


@tool('search_banking_knowledge', 'Search the approved banking knowledge base (RAG).')
def search_banking_knowledge(user, question):
    from rag.answer_service import answer_question

    return answer_question(user, question)


@tool('get_loan_products', 'List the available loan products.')
def get_loan_products(user):
    from loans.models import LoanProduct

    return {
        'products': [
            {
                'code': product.code,
                'name': product.name,
                'min_amount': str(product.min_amount),
                'max_amount': str(product.max_amount),
                'tenure_months': [product.min_tenure_months, product.max_tenure_months],
                'annual_interest_rate': str(product.annual_interest_rate),
            }
            for product in LoanProduct.objects.filter(is_active=True)
        ]
    }


@tool('get_loan_application_status', 'Read the customer\'s own loan applications.')
def get_loan_application_status(user):
    from loans.models import LoanApplication

    application = LoanApplication.objects.filter(applicant=user).select_related('product').first()
    if not application:
        return {'applications': []}
    return {
        'applications': [
            {
                'reference': a.reference,
                'product': a.product.name,
                'status': a.status,
                'status_display': a.get_status_display(),
                'requested_amount': str(a.requested_amount),
                'decision_reason': a.decision_reason,
            }
            for a in LoanApplication.objects.filter(applicant=user).select_related('product')[:5]
        ]
    }


@tool('prepare_transfer', 'Prepare (never execute) a transfer and issue a bound OTP.',
      mutating=True)
def prepare_transfer(user, amount, beneficiary_id=None, beneficiary_name='',
                     remarks='', idempotency_key=None, session_key=''):
    try:
        prepared = banking_services.prepare_transfer(
            user,
            amount=amount,
            beneficiary_id=beneficiary_id,
            beneficiary_name=beneficiary_name,
            remarks=remarks,
            idempotency_key=idempotency_key,
            session_key=session_key,
            source='voice',
        )
    except BankingError:
        raise
    return {
        'reference': prepared.transaction.reference,
        'transaction_id': prepared.transaction.pk,
        'amount': str(prepared.transaction.amount),
        'beneficiary_name': prepared.transaction.beneficiary_name,
        'beneficiary_account_masked': 'XXXX' + prepared.transaction.beneficiary_account_number[-4:],
        'risk_level': prepared.risk.get('level', 'LOW'),
        'risk_signals': prepared.risk.get('signals', []),
        'otp_sent': prepared.otp_sent,
        'otp_error': prepared.otp_error,
        'requires_two_step': prepared.requires_two_step,
        'requires_pin': prepared.requires_pin,
        'debug_otp': prepared.debug_otp,
        'debug_otp1': prepared.debug_otp1,
        'debug_otp2': prepared.debug_otp2,
        'limit': str(prepared.transaction.source_account.per_transaction_limit),
        'duplicate': prepared.duplicate,
    }


@tool('set_transfer_limit', 'Set the customer\'s bank transfer limit.', mutating=True)
def set_transfer_limit(user, amount):
    from banking.validators import parse_amount
    from banking.utils import money
    account = banking_services.ensure_account(user)
    parsed_amount = parse_amount(amount)
    account.per_transaction_limit = parsed_amount
    account.save(update_fields=['per_transaction_limit'])
    return {
        'account_number': account.masked_number,
        'limit': str(account.per_transaction_limit),
        'limit_display': money(account.per_transaction_limit),
    }


@tool('get_transfer_limit', 'Get the customer\'s current bank transfer limit.')
def get_transfer_limit(user):
    from banking.utils import money
    account = banking_services.ensure_account(user)
    return {
        'account_number': account.masked_number,
        'limit': str(account.per_transaction_limit),
        'limit_display': money(account.per_transaction_limit),
    }


@tool('get_transfer_status', 'Read the status of one of the customer\'s own transfers.')
def get_transfer_status(user, reference):
    transaction = banking_services.get_transaction_status(user, reference)
    if transaction is None:
        raise ValueError('Transaction not found.')
    return {
        'reference': transaction.reference,
        'status': transaction.status,
        'status_display': transaction.get_status_display(),
        'amount': str(transaction.amount),
        'beneficiary': transaction.beneficiary_name,
    }


@tool('open_dispute', 'Raise a dispute (fraud or mistake) for one of the customer\'s own '
                      'transactions. The customer still has to confirm with a Telegram code.')
def open_dispute(user, reference=None, transaction_id=None, reason='FRAUD', details=''):
    from banking import disputes as dispute_service

    transaction = dispute_service.find_transaction(user, reference or transaction_id)
    if transaction is None:
        raise ValueError('Transaction not found on this account.')
    prepared = dispute_service.open_dispute(
        user, transaction, reason=reason or 'FRAUD', details=details or '',
    )
    return {
        'dispute': prepared.dispute.reference,
        'transaction': transaction.reference,
        'amount': str(prepared.dispute.amount),
        'status': prepared.dispute.status,
        'otp_sent': prepared.otp_sent,
        'debug_otp': prepared.debug_otp,
        'needs_support_review': prepared.needs_support_review,
    }


@tool('confirm_dispute', 'Confirm a dispute with the verification code that was sent '
                          'to the customer on Telegram.')
def confirm_dispute(user, dispute_reference, otp):
    from banking import disputes as dispute_service

    outcome = dispute_service.confirm_dispute(user, dispute_reference, otp)
    return {
        'ok': outcome.ok,
        'status': outcome.status,
        'message': outcome.message,
        'dispute': outcome.dispute.reference if outcome.dispute else '',
        'reversed_amount': str(outcome.reversed_amount),
    }


@tool('list_disputes', 'List the dispute requests the customer has raised.')
def list_disputes(user, limit=5):
    from banking import disputes as dispute_service

    limit = min(max(int(limit or 5), 1), 20)
    return {
        'disputes': [
            {
                'reference': dispute.reference,
                'transaction': dispute.transaction.reference,
                'amount': str(dispute.amount),
                'reason': dispute.reason,
                'status': dispute.status,
                'created_at': dispute.created_at.isoformat(),
            }
            for dispute in dispute_service.list_disputes(user, limit=limit)
        ]
    }


@tool('request_password_change', 'Explain how the customer can change their password securely.')
def request_password_change(user):
    return {
        'action': 'redirect',
        'url': '/account/password/',
        'message': 'Password changes require a one-time code and a typed new password. '
                   'Never speak your password aloud.',
    }
