"""Transaction dispute and reversal service layer.

A dispute is the customer's report that one of their own transactions is
fraudulent or was a mistake.  The rules enforced here (the AI assistant cannot
skip any of them):

* the transaction must belong to the customer and must be successful;
* it must still be inside the dispute window (``DISPUTE_WINDOW_DAYS``);
* only one open dispute per transaction;
* the customer confirms the report with a Telegram OTP that is bound to the
  transaction;
* money is only ever moved by ``banking.ledger`` - never by the assistant;
* a reversal that would debit a third party's account is reviewed by support
  before the money moves.

Two directions are possible:

``CREDIT``  the customer was credited (money in).  The OTP confirms the
             report and the amount is revoked from the credited account and
             returned to the sender - the customer is giving the money back.
``DEBIT``   the customer was debited (money out).  The OTP confirms the
             report, but the money can only be taken back from the
             beneficiary after a support officer has reviewed the case.
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction as db_transaction
from django.utils import timezone

from security import otp_service, rate_limits
from security.audit import record_event
from security.models import OTPPurpose, SecurityEventType, Severity

from . import ledger
from .exceptions import (
    AccountNotAvailable,
    BankingError,
    InsufficientFunds,
    InvalidTransactionState,
    ValidationError,
)
from .models import (
    AccountStatus,
    BankAccount,
    BankTransaction,
    DisputeReason,
    DisputeStatus,
    TransactionDispute,
    TransactionStatus,
    TransactionType,
)
from .utils import new_reference

# Reason labels the customer can pick from in the chat.
REASON_CHOICES = [
    {'id': DisputeReason.FRAUD, 'label': 'Fraud - I did not authorise it'},
    {'id': DisputeReason.MISTAKE, 'label': 'Sent or received by mistake'},
    {'id': DisputeReason.DUPLICATE, 'label': 'Duplicate credit'},
    {'id': DisputeReason.UNRECOGNISED, 'label': 'Credit I do not recognise'},
    {'id': DisputeReason.OTHER, 'label': 'Other'},
]


@dataclass
class PreparedDispute:
    dispute: TransactionDispute
    otp_sent: bool
    otp_error: str = ''
    debug_otp: str = ''
    needs_support_review: bool = False
    duplicate: bool = False


@dataclass
class DisputeOutcome:
    ok: bool
    status: str
    message: str
    dispute: TransactionDispute = None
    reversed_amount: Decimal = Decimal('0.00')


def _notify(function_name, *args, **kwargs):
    """Notifications must never break a committed financial operation."""
    try:
        from telegram_notifications import services as notifier

        getattr(notifier, function_name)(*args, **kwargs)
    except Exception:
        pass


def _customer_account_ids(user):
    return set(BankAccount.objects.filter(user=user).values_list('id', flat=True))


def customer_transaction(user, transaction):
    """Return the transaction when it touches one of the customer's accounts."""
    if transaction is None:
        return None
    account_ids = _customer_account_ids(user)
    if transaction.source_account_id in account_ids or transaction.destination_account_id in account_ids:
        return transaction
    return None


def direction_for(user, transaction):
    """``CREDIT`` when the customer received the money, ``DEBIT`` otherwise."""
    account_ids = _customer_account_ids(user)
    if transaction.destination_account_id in account_ids:
        return 'CREDIT'
    if transaction.source_account_id in account_ids:
        return 'DEBIT'
    return ''


def dispute_window_days():
    return int(getattr(settings, 'DISPUTE_WINDOW_DAYS', 30))


def dispute_window_end(transaction):
    return transaction.created_at + timedelta(days=dispute_window_days())


def list_disputes(user, limit=20):
    return TransactionDispute.objects.filter(
        user=user
    ).select_related('transaction').order_by('-created_at')[:limit]


def get_dispute(user, reference):
    return TransactionDispute.objects.filter(
        user=user, reference=reference
    ).select_related('transaction').first()


def find_transaction(user, reference):
    """Find one of the customer's own transactions by its reference."""
    reference = (reference or '').strip().upper()
    if not reference:
        return None
    transaction = BankTransaction.objects.filter(reference=reference).first()
    if transaction is None:
        return None
    return customer_transaction(user, transaction)


def _rate_limit(user):
    limit = rate_limits.hit(
        'dispute', user.pk, int(getattr(settings, 'DISPUTE_MAX_PER_DAY', 5)), 86400
    )
    if not limit.allowed:
        record_event(
            user=user, event_type=SecurityEventType.RATE_LIMITED, severity=Severity.WARNING,
            description='Too many transaction disputes in a short period.',
        )
    return limit


@db_transaction.atomic
def open_dispute(user, transaction, reason=DisputeReason.FRAUD, details='', *,
                  session_key=''):
    """Open a dispute and send the customer a Telegram verification code.

    Nothing is reversed here: the dispute waits for the customer to confirm it
    with the code.  Every check is repeated here, whatever the assistant said.
    """
    limit = _rate_limit(user)
    if not limit.allowed:
        raise ValidationError(
            'You have opened too many dispute requests today. Please contact support.'
        )

    transaction = customer_transaction(user, transaction)
    if transaction is None:
        raise ValidationError('That transaction is not on your account.')
    if transaction.status != TransactionStatus.SUCCESSFUL:
        raise InvalidTransactionState(
            f'Transaction {transaction.reference} is not a completed transaction.'
        )
    if timezone.now() > dispute_window_end(transaction):
        raise ValidationError(
            f'Transaction {transaction.reference} is older than the {dispute_window_days()} '
            'day dispute window. Please contact support.'
        )
    if reason not in DisputeReason.values:
        raise ValidationError('Please choose a valid reason for the dispute.')

    existing = TransactionDispute.objects.filter(
        transaction=transaction, user=user
    ).exclude(status__in=[DisputeStatus.REJECTED, DisputeStatus.WITHDRAWN]).first()
    if existing:
        return PreparedDispute(
            dispute=existing, otp_sent=existing.otp_sent, duplicate=True,
            needs_support_review=existing.status == DisputeStatus.UNDER_REVIEW,
        )

    direction = direction_for(user, transaction)
    dispute = TransactionDispute.objects.create(
        reference=new_reference('DSP'),
        user=user,
        transaction=transaction,
        reason=reason,
        details=(details or '')[:2000],
        amount=transaction.amount,
        status=DisputeStatus.AWAITING_OTP,
    )

    challenge, code = otp_service.create_challenge(
        user, OTPPurpose.DISPUTE,
        session_key=session_key,
        transaction=transaction,
        context={
            'dispute': dispute.reference,
            'amount': str(transaction.amount),
            'reason': reason,
        },
        ttl_seconds=int(getattr(settings, 'DISPUTE_OTP_VALIDITY_SECONDS',
                                settings.TRANSACTION_OTP_VALIDITY_SECONDS)),
    )

    sent, error = True, ''
    try:
        from telegram_notifications import services as notifier

        sent, error = notifier.send_dispute_otp(user, dispute, transaction, code,
                                                 challenge.expires_at)
    except Exception as exc:  # pragma: no cover - delivery problems never break the flow
        sent, error = False, str(exc)

    dispute.otp_sent = bool(sent)
    dispute.save(update_fields=['otp_sent', 'updated_at'])

    debug_otp = ''
    if not sent and settings.DEBUG and getattr(settings, 'OTP_DEBUG_DISPLAY_ON_FAILURE', False):
        debug_otp = code

    record_event(
        user=user,
        event_type=SecurityEventType.DISPUTE_OPENED,
        severity=Severity.WARNING if reason == DisputeReason.FRAUD else Severity.INFO,
        description=f'Dispute {dispute.reference} opened for {transaction.reference}.',
        metadata={'dispute': dispute.reference, 'transaction': transaction.reference,
                  'reason': reason, 'direction': direction},
    )
    ledger.audit(transaction, 'DISPUTE_OPENED', actor=user, details={
        'dispute': dispute.reference,
        'reason': reason,
        'amount': str(transaction.amount),
    })

    return PreparedDispute(
        dispute=dispute,
        otp_sent=bool(sent),
        otp_error=error,
        debug_otp=debug_otp,
        needs_support_review=direction == 'DEBIT',
    )


def confirm_dispute(user, dispute_reference, otp, *, session_key=''):
    """Verify the Telegram code and act on the dispute."""
    dispute = get_dispute(user, dispute_reference)
    if dispute is None:
        return DisputeOutcome(False, 'not_found', 'I could not find that dispute request.')
    if dispute.status == DisputeStatus.REVERSED:
        return DisputeOutcome(
            False, dispute.status,
            f'This dispute is already resolved and the amount was reversed.',
            dispute=dispute,
        )
    if dispute.status in (DisputeStatus.REJECTED, DisputeStatus.WITHDRAWN):
        return DisputeOutcome(False, dispute.status, 'This dispute request is closed.',
                              dispute=dispute)
    if dispute.status != DisputeStatus.AWAITING_OTP:
        return DisputeOutcome(
            False, dispute.status,
            'This dispute request is already confirmed and is being handled.',
            dispute=dispute,
        )

    result = otp_service.verify_challenge(
        user, OTPPurpose.DISPUTE, otp,
        session_key=session_key, transaction=dispute.transaction,
    )
    if not result.ok:
        record_event(
            user=user, event_type=SecurityEventType.OTP_FAILED, severity=Severity.WARNING,
            description='Dispute verification code was incorrect.',
            metadata={'dispute': dispute.reference},
        )
        return DisputeOutcome(False, result.status, result.message, dispute=dispute)

    dispute.status = DisputeStatus.CONFIRMED
    dispute.save(update_fields=['status', 'updated_at'])
    record_event(
        user=user, event_type=SecurityEventType.DISPUTE_CONFIRMED, severity=Severity.WARNING,
        description=f'Dispute {dispute.reference} confirmed by the customer.',
        metadata={'dispute': dispute.reference, 'transaction': dispute.transaction.reference},
    )

    transaction = dispute.transaction
    direction = direction_for(user, transaction)

    if direction == 'CREDIT':
        # The customer was credited: the amount is revoked from the credited
        # account and returned to the sender.
        try:
            reversal = _post_reversal(dispute, user)
        except InsufficientFunds as exc:
            dispute.status = DisputeStatus.UNDER_REVIEW
            dispute.save(update_fields=['status', 'updated_at'])
            _notify_status(dispute, transaction, 'Dispute received',
                           'We could not take the amount back from your account yet, so a '
                           'support officer will review your case.')
            record_event(
                user=user, event_type=SecurityEventType.DISPUTE_UNDER_REVIEW,
                severity=Severity.WARNING,
                description=f'Dispute {dispute.reference} needs support review.',
            )
            return DisputeOutcome(False, 'under_review', str(exc.message), dispute=dispute)
        return DisputeOutcome(
            True, DisputeStatus.REVERSED,
            f'The amount of {transaction.amount} has been reversed from your credited '
            'account and returned to the sender.',
            dispute=dispute, reversed_amount=transaction.amount,
        )

    # The customer was debited: the money can only be recovered from the
    # beneficiary after a support officer has reviewed the case.
    dispute.status = DisputeStatus.UNDER_REVIEW
    dispute.save(update_fields=['status', 'updated_at'])
    _notify_status(dispute, transaction, 'Dispute received',
                   'A support officer will review this case and recover the amount from '
                   'the beneficiary if it is approved.')
    record_event(
        user=user, event_type=SecurityEventType.DISPUTE_UNDER_REVIEW, severity=Severity.WARNING,
        description=f'Dispute {dispute.reference} routed to support for review.',
        metadata={'dispute': dispute.reference, 'transaction': transaction.reference},
    )
    return DisputeOutcome(
        True, DisputeStatus.UNDER_REVIEW,
        'Your report is confirmed. A support officer will review it and recover the '
        'amount if it is approved.',
        dispute=dispute,
    )


def _post_reversal(dispute, actor):
    """Post the reversal of a credited transaction (the customer gives it back)."""
    transaction = dispute.transaction
    customer_account = transaction.destination_account
    counterparty = transaction.source_account

    if customer_account is None:
        raise InvalidTransactionState('The credited account is no longer available.')
    if customer_account.status != AccountStatus.ACTIVE:
        raise AccountNotAvailable('The credited account is not active.')

    reversal = BankTransaction.objects.create(
        reference=new_reference('REV'),
        transaction_type=TransactionType.REVERSAL,
        status=TransactionStatus.PROCESSING,
        initiated_by=actor,
        source_account=customer_account,
        destination_account=counterparty,
        beneficiary_name=transaction.beneficiary_name or 'Reversal',
        amount=transaction.amount,
        idempotency_key=new_reference('IDEM'),
        remarks=f'Reversal of {transaction.reference} (dispute {dispute.reference}).',
    )
    posted = ledger.post_reversal(reversal.pk, actor=actor)

    transaction.status = TransactionStatus.REVERSED
    transaction.save(update_fields=['status', 'updated_at'])

    dispute.status = DisputeStatus.REVERSED
    dispute.amount_reversed = posted.amount
    dispute.reversal_transaction = posted
    dispute.save(update_fields=['status', 'amount_reversed', 'reversal_transaction',
                                'updated_at'])

    ledger.audit(transaction, 'REVERSED', actor=actor, details={
        'dispute': dispute.reference,
        'reversal': posted.reference,
        'amount': str(posted.amount),
    })
    record_event(
        user=actor, event_type=SecurityEventType.DISPUTE_REVERSED, severity=Severity.WARNING,
        description=f'Dispute {dispute.reference} reversed {posted.amount}.',
        metadata={'dispute': dispute.reference, 'reversal': posted.reference},
    )
    _notify_status(dispute, transaction, 'Amount reversed',
                   f'{posted.amount} has been reversed from your credited account and '
                   'returned to the sender.')
    return posted


def review_dispute(staff_user, dispute, decision, notes=''):
    """Support decision on a dispute (``approve`` or ``reject``)."""
    if dispute is None:
        raise BankingError('That dispute could not be found.')
    if decision not in ('approve', 'reject'):
        raise ValidationError('Please choose approve or reject.')
    if dispute.status not in (DisputeStatus.UNDER_REVIEW, DisputeStatus.CONFIRMED):
        raise InvalidTransactionState(
            f'Dispute {dispute.reference} is not awaiting a review.'
        )

    dispute.reviewed_by = staff_user
    dispute.reviewed_at = timezone.now()
    dispute.resolution_notes = (notes or '')[:2000]

    if decision == 'reject':
        dispute.status = DisputeStatus.REJECTED
        dispute.save(update_fields=['status', 'reviewed_by', 'reviewed_at',
                                    'resolution_notes', 'updated_at'])
        record_event(
            user=dispute.user, event_type=SecurityEventType.DISPUTE_REJECTED,
            severity=Severity.WARNING,
            description=f'Dispute {dispute.reference} was rejected by support.',
            metadata={'dispute': dispute.reference, 'notes': dispute.resolution_notes},
        )
        _notify_status(dispute, dispute.transaction, 'Dispute rejected',
                       'A support officer reviewed your dispute and could not approve it. '
                       f'Reason: {dispute.resolution_notes or "not stated"}')
        return dispute

    # Approve: the money is recovered from the beneficiary and returned to the
    # customer.  The beneficiary account is debited, so it needs a balance.
    transaction = dispute.transaction
    customer_account = transaction.source_account
    beneficiary_account = transaction.destination_account
    if customer_account is None or beneficiary_account is None:
        raise InvalidTransactionState('The accounts of this transaction are not available.')
    if beneficiary_account.balance < transaction.amount:
        raise InsufficientFunds(
            'The credited account does not hold enough balance to recover the amount.'
        )

    reversal = BankTransaction.objects.create(
        reference=new_reference('REV'),
        transaction_type=TransactionType.REVERSAL,
        status=TransactionStatus.PROCESSING,
        initiated_by=staff_user,
        source_account=beneficiary_account,
        destination_account=customer_account,
        beneficiary_name=transaction.beneficiary_name or 'Reversal',
        amount=transaction.amount,
        idempotency_key=new_reference('IDEM'),
        remarks=f'Approved reversal of {transaction.reference} '
                f'(dispute {dispute.reference}).',
    )
    posted = ledger.post_reversal(reversal.pk, actor=staff_user)

    transaction.status = TransactionStatus.REVERSED
    transaction.save(update_fields=['status', 'updated_at'])

    dispute.status = DisputeStatus.REVERSED
    dispute.amount_reversed = posted.amount
    dispute.reversal_transaction = posted
    dispute.save(update_fields=['status', 'amount_reversed', 'reversal_transaction',
                                'reviewed_by', 'reviewed_at', 'resolution_notes',
                                'updated_at'])

    record_event(
        user=dispute.user, event_type=SecurityEventType.DISPUTE_REVERSED,
        severity=Severity.WARNING,
        description=f'Dispute {dispute.reference} approved and reversed {posted.amount}.',
        metadata={'dispute': dispute.reference, 'reversal': posted.reference,
                  'reviewer': staff_user.username if staff_user else ''},
    )
    _notify_status(dispute, transaction, 'Amount reversed',
                   f'A support officer approved your dispute and {posted.amount} has been '
                   'returned to your account.')
    return dispute


def _notify_status(dispute, transaction, headline, detail):
    try:
        from telegram_notifications import services as notifier

        notifier.send_dispute_status_notification(
            dispute.user, dispute, transaction, headline, detail
        )
    except Exception:
        pass
