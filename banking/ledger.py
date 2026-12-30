"""Double-entry ledger posting.

All balance mutations happen here, inside a database transaction, with row
locks (``select_for_update``) on every affected account.  Callers never write
``BankAccount.balance`` or ``LedgerEntry`` themselves.

SQLite does not implement row-level locking; the surrounding atomic block and
the unique constraints still guarantee no partial or duplicate postings.  Use
PostgreSQL (``DATABASE_URL``) for genuine concurrent locking.
"""

from decimal import Decimal

from django.db import transaction as db_transaction
from django.utils import timezone

from .exceptions import (
    AccountNotAvailable,
    InsufficientFunds,
    InvalidTransactionState,
)
from .models import (
    AccountStatus,
    BankAccount,
    BankTransaction,
    LedgerDirection,
    LedgerEntry,
    TransactionAuditLog,
    TransactionStatus,
    TransactionType,
)
from .utils import new_reference


def audit(transaction, action, actor=None, details=None):
    return TransactionAuditLog.objects.create(
        transaction=transaction,
        actor=actor if getattr(actor, 'pk', None) else None,
        action=action,
        details=details or {},
    )


@db_transaction.atomic
def post_transfer(transaction_id, actor=None):
    """Atomically debit the source and credit the destination.

    Idempotent: a transaction that is already successful is returned unchanged
    and no second ledger posting is made.
    """
    txn = BankTransaction.objects.select_for_update().get(pk=transaction_id)

    if txn.status == TransactionStatus.SUCCESSFUL:
        return txn
    if txn.status not in (TransactionStatus.AWAITING_OTP,
                          TransactionStatus.AWAITING_CONFIRMATION,
                          TransactionStatus.PROCESSING):
        raise InvalidTransactionState(
            f'Transaction {txn.reference} cannot be posted from status {txn.status}.'
        )
    if txn.source_account_id is None or txn.destination_account_id is None:
        raise InvalidTransactionState('A transfer requires both a source and destination account.')

    # Lock accounts in a stable order to avoid deadlocks under PostgreSQL.
    account_ids = sorted({txn.source_account_id, txn.destination_account_id})
    locked = {
        account.pk: account
        for account in BankAccount.objects.select_for_update().filter(pk__in=account_ids)
    }
    source = locked.get(txn.source_account_id)
    destination = locked.get(txn.destination_account_id)

    if source is None or destination is None:
        raise AccountNotAvailable('The source or destination account no longer exists.')
    if source.status != AccountStatus.ACTIVE or destination.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable('One of the accounts is not active.')
    if source.pk == destination.pk:
        raise InvalidTransactionState('A transfer cannot use the same account twice.')
    if source.balance < txn.amount:
        raise InsufficientFunds(
            f'Insufficient available balance. Available: ₹{source.balance:,.2f}.'
        )

    txn.status = TransactionStatus.PROCESSING
    txn.save(update_fields=['status', 'updated_at'])

    source_balance = (source.balance - txn.amount).quantize(Decimal('0.01'))
    destination_balance = (destination.balance + txn.amount).quantize(Decimal('0.01'))

    LedgerEntry.objects.create(
        transaction=txn, account=source, direction=LedgerDirection.DEBIT,
        amount=txn.amount, balance_after=source_balance,
    )
    LedgerEntry.objects.create(
        transaction=txn, account=destination, direction=LedgerDirection.CREDIT,
        amount=txn.amount, balance_after=destination_balance,
    )

    source.balance = source_balance
    source.save(update_fields=['balance'])
    destination.balance = destination_balance
    destination.save(update_fields=['balance'])

    txn.status = TransactionStatus.SUCCESSFUL
    txn.completed_at = timezone.now()
    txn.failure_reason = ''
    txn.save(update_fields=['status', 'completed_at', 'failure_reason', 'updated_at'])

    audit(txn, 'LEDGER_POSTED', actor=actor, details={
        'debit_account': source.masked_number,
        'credit_account': destination.masked_number,
        'amount': str(txn.amount),
    })
    return txn


@db_transaction.atomic
def post_reversal(reversal_id, actor=None):
    """Post a reversal of an already successful transaction.

    The money leaves the account that was credited (``source_account``) and
    goes back to the account that sent it (``destination_account``).  When the
    original credit came from outside the simulated bank there is no
    destination account and only the debit side is posted.

    Idempotent: a reversal that is already successful is returned unchanged.
    """
    reversal = BankTransaction.objects.select_for_update().get(pk=reversal_id)

    if reversal.status == TransactionStatus.SUCCESSFUL:
        return reversal
    if reversal.status != TransactionStatus.PROCESSING:
        raise InvalidTransactionState(
            f'Reversal {reversal.reference} cannot be posted from status {reversal.status}.'
        )
    if reversal.source_account_id is None:
        raise InvalidTransactionState('A reversal requires the account to be debited.')

    account_ids = {reversal.source_account_id}
    if reversal.destination_account_id:
        account_ids.add(reversal.destination_account_id)
    locked = {
        account.pk: account
        for account in BankAccount.objects.select_for_update().filter(pk__in=sorted(account_ids))
    }
    source = locked.get(reversal.source_account_id)
    destination = locked.get(reversal.destination_account_id) if reversal.destination_account_id else None

    if source is None:
        raise AccountNotAvailable('The account to be debited no longer exists.')
    if source.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable('The account to be debited is not active.')
    if destination is not None and destination.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable('The account to be credited is not active.')
    if source.balance < reversal.amount:
        raise InsufficientFunds(
            f'Insufficient available balance. Available: ₹{source.balance:,.2f}.'
        )

    source_balance = (source.balance - reversal.amount).quantize(Decimal('0.01'))
    LedgerEntry.objects.create(
        transaction=reversal, account=source, direction=LedgerDirection.DEBIT,
        amount=reversal.amount, balance_after=source_balance,
    )
    source.balance = source_balance
    source.save(update_fields=['balance'])

    if destination is not None:
        destination_balance = (destination.balance + reversal.amount).quantize(Decimal('0.01'))
        LedgerEntry.objects.create(
            transaction=reversal, account=destination, direction=LedgerDirection.CREDIT,
            amount=reversal.amount, balance_after=destination_balance,
        )
        destination.balance = destination_balance
        destination.save(update_fields=['balance'])

    reversal.status = TransactionStatus.SUCCESSFUL
    reversal.completed_at = timezone.now()
    reversal.failure_reason = ''
    reversal.save(update_fields=['status', 'completed_at', 'failure_reason', 'updated_at'])

    audit(reversal, 'REVERSAL_POSTED', actor=actor, details={
        'debit_account': source.masked_number,
        'credit_account': destination.masked_number if destination else 'external',
        'amount': str(reversal.amount),
    })
    return reversal


@db_transaction.atomic
def credit_account(account, amount, *, actor, transaction_type=TransactionType.DEPOSIT,
                   remarks='', reference_prefix='CR'):
    """Post a single-sided credit (opening balance / loan disbursement).

    Used only for money entering the simulated system; every customer-to-
    customer movement uses :func:`post_transfer`.
    """
    amount = Decimal(str(amount)).quantize(Decimal('0.01'))
    if amount <= 0:
        raise InvalidTransactionState('Credit amount must be positive.')

    account = BankAccount.objects.select_for_update().get(pk=account.pk)
    if account.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable('The account is not active.')

    txn = BankTransaction.objects.create(
        reference=new_reference(reference_prefix),
        transaction_type=transaction_type,
        status=TransactionStatus.SUCCESSFUL,
        initiated_by=actor,
        destination_account=account,
        beneficiary_name=remarks or 'Simulated credit',
        amount=amount,
        idempotency_key=new_reference('IDEM'),
        completed_at=timezone.now(),
        remarks=remarks,
    )
    account.balance = (account.balance + amount).quantize(Decimal('0.01'))
    account.save(update_fields=['balance'])
    LedgerEntry.objects.create(
        transaction=txn, account=account, direction=LedgerDirection.CREDIT,
        amount=amount, balance_after=account.balance,
    )
    audit(txn, 'CREDITED', actor=actor, details={'amount': str(amount)})
    return txn
