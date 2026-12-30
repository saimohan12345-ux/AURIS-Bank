"""Centralized Telegram notification service.

Every workflow calls these helpers.  Each message is committed to a
transactional outbox first and delivered afterwards, so a Telegram outage can
never roll back or block a completed banking operation.
"""

import hashlib
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from banking.utils import mask_account_number, money
from security.audit import record_event
from security.models import SecurityEventType, Severity

from .client import send_message
from .models import (
    NotificationDeliveryAttempt,
    NotificationEvent,
    NotificationOutbox,
    NotificationPreference,
    OutboxStatus,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_preferences(user):
    preference, _ = NotificationPreference.objects.get_or_create(user=user)
    return preference


def _chat_id(user):
    profile = getattr(user, 'banking_profile', None)
    return (profile.telegram_id or '').strip() if profile else ''


def _ist(value):
    return timezone.localtime(value).strftime('%d %b %Y, %I:%M %p IST')


def _balance_line(user, account, label='Available balance'):
    preference = get_preferences(user)
    if preference.disclose_balance and account is not None:
        return f'{label}: {money(account.balance)}'
    return f'{label}: hidden in Telegram (open the AURIS app to view)'


def _account_line(account):
    if account is None:
        return 'Account: not available'
    return f'Account: {mask_account_number(account.account_number)} ({account.get_account_type_display()})'


def enqueue(user, event_type, message, *, dedupe_key=None, metadata=None, immediate=True):
    """Persist a notification in the outbox, then try to deliver it once."""
    preference = get_preferences(user)
    chat_id = _chat_id(user)

    if dedupe_key:
        existing = NotificationOutbox.objects.filter(dedupe_key=dedupe_key).first()
        if existing:
            return existing

    if not preference.allows(event_type):
        return NotificationOutbox.objects.create(
            event_type=event_type, user=user, chat_id=chat_id, message=message,
            dedupe_key=dedupe_key, status=OutboxStatus.SKIPPED,
            last_error='Muted by customer notification preference.',
            metadata=metadata or {},
        )

    if not chat_id:
        return NotificationOutbox.objects.create(
            event_type=event_type, user=user, chat_id='', message=message,
            dedupe_key=dedupe_key, status=OutboxStatus.SKIPPED,
            last_error='No Telegram chat id linked to this account.',
            metadata=metadata or {},
        )

    outbox = NotificationOutbox.objects.create(
        event_type=event_type,
        user=user,
        chat_id=chat_id,
        message=message[:4000],
        dedupe_key=dedupe_key,
        metadata=metadata or {},
        max_attempts=settings.TELEGRAM_MAX_ATTEMPTS,
    )
    if immediate:
        deliver(outbox)
    return outbox


def deliver(outbox):
    """Attempt delivery once and record the result.  Never raises."""
    if outbox.status in (OutboxStatus.SENT, OutboxStatus.SKIPPED):
        return outbox

    outbox.attempts += 1
    result = send_message(outbox.chat_id, outbox.message)

    NotificationDeliveryAttempt.objects.create(
        outbox=outbox, ok=result.ok, error=result.error,
    )

    if result.ok:
        outbox.status = OutboxStatus.SENT
        outbox.sent_at = timezone.now()
        outbox.last_error = ''
    elif result.permanent:
        outbox.status = OutboxStatus.DEAD
        outbox.last_error = result.error
    elif outbox.attempts >= outbox.max_attempts:
        outbox.status = OutboxStatus.DEAD
        outbox.last_error = result.error
        try:
            record_event(
                user=outbox.user,
                event_type=SecurityEventType.NOTIFICATION_FAILED,
                severity=Severity.WARNING,
                description='Telegram delivery failed repeatedly',
                metadata={'event_type': outbox.event_type, 'outbox_id': outbox.pk,
                          'attempts': outbox.attempts},
            )
        except Exception:
            pass
    else:
        backoff = settings.TELEGRAM_RETRY_BASE_SECONDS * (2 ** (outbox.attempts - 1))
        outbox.status = OutboxStatus.FAILED
        outbox.last_error = result.error
        outbox.next_attempt_at = timezone.now() + timedelta(seconds=min(backoff, 3600))

    outbox.save(update_fields=[
        'attempts', 'status', 'last_error', 'next_attempt_at', 'sent_at',
    ])
    return outbox


def process_pending(limit=50):
    """Drain retryable notifications (management command / worker entrypoint)."""
    due = NotificationOutbox.objects.filter(
        Q(status=OutboxStatus.PENDING) | Q(status=OutboxStatus.FAILED),
        next_attempt_at__lte=timezone.now(),
        attempts__lt=settings.TELEGRAM_MAX_ATTEMPTS,
    ).order_by('next_attempt_at')[:limit]

    counts = {'sent': 0, 'failed': 0, 'dead': 0}
    for outbox in due:
        deliver(outbox)
        if outbox.status == OutboxStatus.SENT:
            counts['sent'] += 1
        elif outbox.status == OutboxStatus.DEAD:
            counts['dead'] += 1
        else:
            counts['failed'] += 1
    return counts


def pending_count(user):
    return NotificationOutbox.objects.filter(user=user, status=OutboxStatus.PENDING).count()


def _otp_digest(code):
    return hashlib.sha256(str(code).encode('utf-8')).hexdigest()[:12]


# ---------------------------------------------------------------------------
# OTP messages
# ---------------------------------------------------------------------------
def _send_sms_otp(user, subject, code, expiry):
    """Best-effort SMS OTP alongside Telegram. Never raises."""
    try:
        from security import sms_service
        if not sms_service.is_configured():
            return False, ''
        return sms_service.send_otp_sms(user, subject, code, _ist(expiry))
    except Exception as exc:
        return False, f'SMS error: {exc}'


def _send_sms_huge_otp(user, amount_text, code1, code2, expiry):
    """Best-effort 2-step SMS OTP alongside Telegram. Never raises."""
    try:
        from security import sms_service
        if not sms_service.is_configured():
            return False, ''
        return sms_service.send_huge_transaction_otp_sms(user, amount_text, code1, code2, _ist(expiry))
    except Exception as exc:
        return False, f'SMS error: {exc}'


def _send_email_otp(user, subject, code, expiry, extra_lines=None):
    """Best-effort Email OTP alongside Telegram & SMS. Never raises."""
    try:
        from security import email_service
        if not email_service.is_configured():
            return False, ''
        return email_service.send_otp_email(user, subject, code, _ist(expiry), extra_lines=extra_lines)
    except Exception as exc:
        return False, f'Email error: {exc}'


def _send_email_huge_otp(user, amount_text, beneficiary_text, reference, code1, code2, expiry):
    """Best-effort 2-step Email OTP alongside Telegram & SMS. Never raises."""
    try:
        from security import email_service
        if not email_service.is_configured():
            return False, ''
        return email_service.send_huge_transaction_otp_email(
            user, amount_text, beneficiary_text, reference, code1, code2, _ist(expiry)
        )
    except Exception as exc:
        return False, f'Email error: {exc}'


def _combine_delivery(*results):
    """Return ``(True, '')`` if any channel delivered the OTP."""
    if any(ok for ok, _ in results):
        return True, ''
    errors = [err for _, err in results if err]
    return False, ' | '.join(errors)


def _otp_channels():
    configured = getattr(settings, 'OTP_CHANNELS', None)
    if not configured:
        return {'email'}
    return {str(c).strip().lower() for c in configured if str(c).strip()}


def _send_otp(user, event_type, subject, code, expiry, dedupe, extra_lines=None):
    channels = _otp_channels()
    results = []
    if 'telegram' in channels:
        lines = [
            f'AURIS Bank - {subject}',
            '',
            f'Your verification code is: {code}',
            f'Valid until: {_ist(expiry)}',
            '',
            'Never share this code. Bank staff will never ask for it.',
        ]
        if extra_lines:
            lines[3:3] = extra_lines
        outbox = enqueue(user, event_type, '\n'.join(lines),
                         dedupe_key=f'{dedupe}-{_otp_digest(code)}')
        results.append((outbox.status == OutboxStatus.SENT, outbox.last_error or ''))
    if 'email' in channels:
        results.append(_send_email_otp(user, subject, code, expiry, extra_lines=extra_lines))
    if 'sms' in channels:
        results.append(_send_sms_otp(user, subject, code, expiry))
    if not results:
        return False, 'No OTP delivery channel is enabled.'
    return _combine_delivery(*results)


def send_login_otp(user, code, expires_at):
    return _send_otp(user, NotificationEvent.LOGIN_OTP, 'login verification',
                     code, expires_at, f'login-otp-{user.pk}')


def send_transaction_otp(user, transaction, code, expires_at):
    details = [
        f'Transaction: transfer of {money(transaction.amount)}',
        f'To: {transaction.beneficiary_name} '
        f'({mask_account_number(transaction.beneficiary_account_number)})',
        f'Reference: {transaction.reference}',
        '',
    ]
    return _send_otp(user, NotificationEvent.TRANSACTION_OTP, 'transfer confirmation',
                     code, expires_at, f'txn-otp-{transaction.reference}',
                     extra_lines=details)


def send_huge_transaction_otp(user, transaction, limit, code1, code2, expires_at):
    profile = getattr(user, 'banking_profile', None)
    customer_name = profile.name if profile else user.username
    lines = [
        'AURIS Bank - 🚨 HUGE TRANSACTION ALERT / TWO-STEP VERIFICATION',
        '',
        f'Hello {customer_name},',
        'A huge transaction has been initiated on your account:',
        f'• Amount: {money(transaction.amount)}',
        f'• To: {transaction.beneficiary_name} ({mask_account_number(transaction.beneficiary_account_number)})',
        f'• Reference: {transaction.reference}',
        '',
        f'⚠️ This transfer exceeds your bank limit of {money(limit)}.',
        'Two-step verification (two OTPs) is required to authorize this huge transaction:',
        '',
        f'1️⃣ OTP 1 (Primary Code): {code1}',
        f'2️⃣ OTP 2 (Security Code): {code2}',
        '',
        f'Valid until: {_ist(expires_at)}',
        '',
        'Never share these codes with anyone. Bank staff will never ask for them.',
        'If you did NOT initiate this transfer, freeze your account immediately.',
    ]
    channels = _otp_channels()
    results = []
    if 'telegram' in channels:
        outbox = enqueue(user, NotificationEvent.SECURITY_ALERT, '\n'.join(lines),
                         dedupe_key=f'huge-txn-{transaction.reference}-{_otp_digest(code1)}')
        results.append((outbox.status == OutboxStatus.SENT, outbox.last_error or ''))
    if 'email' in channels:
        results.append(_send_email_huge_otp(
            user,
            money(transaction.amount),
            f'{transaction.beneficiary_name} ({mask_account_number(transaction.beneficiary_account_number)})',
            transaction.reference,
            code1,
            code2,
            expires_at,
        ))
    if 'sms' in channels:
        results.append(_send_sms_huge_otp(user, money(transaction.amount), code1, code2, expires_at))
    if not results:
        return False, 'No OTP delivery channel is enabled.'
    return _combine_delivery(*results)


def send_password_change_otp(user, code, expires_at):
    return _send_otp(user, NotificationEvent.PASSWORD_CHANGE_OTP, 'password change',
                     code, expires_at, f'pwd-change-{user.pk}')


def send_password_reset_otp(user, code, expires_at):
    return _send_otp(user, NotificationEvent.PASSWORD_RESET_OTP, 'password reset',
                     code, expires_at, f'pwd-reset-{user.pk}')


# ---------------------------------------------------------------------------
# Account / security events
# ---------------------------------------------------------------------------
def send_account_approval_notification(user):
    return enqueue(
        user, NotificationEvent.ACCOUNT_APPROVED,
        'AURIS Bank - Account approved\n\n'
        'Your account has been approved. You can now log in and use the banking '
        'services, including the voice assistant. Keep your login credentials safe.',
        dedupe_key=f'approved-{user.pk}',
    )


def send_login_notification(user, request=None):
    when = _ist(timezone.now())
    ua = (request.META.get('HTTP_USER_AGENT', '')[:80] if request else '')
    return enqueue(
        user, NotificationEvent.LOGIN_ALERT,
        f'AURIS Bank - Successful login\n\nA login to your account was completed at '
        f'{when}.\nDevice: {ua or "unknown"}\n\nIf this was not you, change your '
        f'password immediately.',
        dedupe_key=f'login-ok-{user.pk}-{timezone.now():%Y%m%d%H%M}',
    )


def send_security_alert(user, message, dedupe_key=None):
    return enqueue(
        user, NotificationEvent.SECURITY_ALERT,
        f'AURIS Bank - Security Alert\n\n{message}\n\n'
        'If this was not you, review your account security immediately.',
        dedupe_key=dedupe_key or f'security-{user.pk}-{timezone.now():%Y%m%d%H%M}',
    )


def send_beneficiary_added_notification(user, beneficiary):
    return enqueue(
        user, NotificationEvent.BENEFICIARY_ADDED,
        'AURIS Bank - Beneficiary added\n\n'
        f'A new beneficiary was added.\nName: {beneficiary.name}\n'
        f'Account: {beneficiary.masked_number}\n\n'
        'If you did not add this beneficiary, contact the bank immediately.',
        dedupe_key=f'beneficiary-{beneficiary.pk}',
    )


# ---------------------------------------------------------------------------
# Transaction events
# ---------------------------------------------------------------------------
def send_transaction_success_notification(user, transaction):
    balance = transaction.source_account.balance if transaction.source_account else None
    lines = [
        'AURIS Bank - Transaction Successful',
        '',
        _account_line(transaction.source_account),
        'Transaction: Debit',
        f'Amount: {money(transaction.amount)}',
        f'Beneficiary: {transaction.beneficiary_name} '
        f'({mask_account_number(transaction.beneficiary_account_number)})',
        f'Reference: {transaction.reference}',
        'Status: Successful',
        _balance_line(user, transaction.source_account),
        f'Date: {_ist(transaction.completed_at or timezone.now())}',
    ]
    return enqueue(user, NotificationEvent.TRANSACTION_SUCCESS, '\n'.join(lines),
                   dedupe_key=f'txn-success-{transaction.reference}')


def send_transaction_received_notification(user, transaction):
    lines = [
        'AURIS Bank - Amount Credited',
        '',
        _account_line(transaction.destination_account),
        'Transaction: Credit',
        f'Amount: {money(transaction.amount)}',
        f'From: {transaction.initiated_by.get_full_name() or "AURIS customer"}',
        f'Reference: {transaction.reference}',
        'Status: Successful',
        _balance_line(user, transaction.destination_account),
        f'Date: {_ist(transaction.completed_at or timezone.now())}',
    ]
    return enqueue(user, NotificationEvent.TRANSACTION_RECEIVED, '\n'.join(lines),
                   dedupe_key=f'txn-received-{transaction.reference}-{user.pk}')


def send_transaction_failure_notification(user, transaction, reason=''):
    lines = [
        'AURIS Bank - Transaction Failed',
        '',
        f'Reference: {transaction.reference}',
        f'Amount: {money(transaction.amount)}',
        f'Beneficiary: {transaction.beneficiary_name or "N/A"}',
        f'Status: Failed',
        f'Reason: {reason or transaction.failure_reason or "The transaction could not be completed."}',
        f'Date: {_ist(timezone.now())}',
        '',
        'No money has been debited for a failed transfer.',
    ]
    return enqueue(user, NotificationEvent.TRANSACTION_FAILURE, '\n'.join(lines),
                   dedupe_key=f'txn-failed-{transaction.reference}')


def send_transaction_cancelled_notification(user, transaction):
    return enqueue(
        user, NotificationEvent.TRANSACTION_CANCELLED,
        'AURIS Bank - Transaction Cancelled\n\n'
        f'Reference: {transaction.reference}\nAmount: {money(transaction.amount)}\n'
        f'Beneficiary: {transaction.beneficiary_name or "N/A"}\n'
        'The pending transfer was cancelled and no money was debited.',
        dedupe_key=f'txn-cancelled-{transaction.reference}',
    )


def send_balance_notification(user, account, context='Balance enquiry'):
    lines = [
        'AURIS Bank - Balance Enquiry',
        '',
        _account_line(account),
        _balance_line(user, account),
        f'Time: {_ist(timezone.now())}',
    ]
    return enqueue(user, NotificationEvent.BALANCE_ENQUIRY, '\n'.join(lines),
                   dedupe_key=f'balance-{user.pk}-{timezone.now():%Y%m%d%H%M%S}')


def _statement_line(entry):
    sign = '−' if entry.direction == 'DEBIT' else '+'
    party = (
        entry.transaction.beneficiary_name or 'account'
        if entry.direction == 'DEBIT'
        else (entry.transaction.initiated_by.get_full_name() or 'AURIS customer')
    )
    return f'{entry.created_at:%d %b} {sign}{money(entry.amount)} {party} ({entry.transaction.reference[:8]})'


def send_account_statement_notification(user, account, entries, start=None, end=None):
    """Send a condensed ledger statement to Telegram."""
    if not entries:
        body = (
            'AURIS Bank - Account Statement\n\n'
            f'Account: {mask_account_number(account.account_number)} '
            f'({account.get_account_type_display()})\n'
            f'Available balance: {money(account.balance)}\n'
            'No ledger entries for the selected period.'
        )
    else:
        period = ''
        if start and end:
            period = f' ({start:%d %b %Y} to {end:%d %b %Y})'
        elif start:
            period = f' from {start:%d %b %Y}'
        elif end:
            period = f' to {end:%d %b %Y}'
        total_debit = sum((e.amount for e in entries if e.direction == 'DEBIT'), Decimal('0'))
        total_credit = sum((e.amount for e in entries if e.direction == 'CREDIT'), Decimal('0'))
        lines = [
            'AURIS Bank - Account Statement',
            '',
            f'Account: {mask_account_number(account.account_number)} ({account.get_account_type_display()}){period}',
            f'Available balance: {money(account.balance)}',
            '',
            'Recent entries:',
        ]
        lines.extend(_statement_line(e) for e in entries[:15])
        lines += [
            '',
            f'Debits: {money(total_debit)}  Credits: {money(total_credit)}',
            f'Showing {len(entries)} entries.',
        ]
        body = '\n'.join(lines)
    return enqueue(
        user, NotificationEvent.ACCOUNT_STATEMENT, body,
        dedupe_key=f'statement-{user.pk}-{timezone.now():%Y%m%d%H%M%S}',
    )


# ---------------------------------------------------------------------------
# Disputes
# ---------------------------------------------------------------------------
def send_dispute_otp(user, dispute, transaction, code, expires_at):
    details = [
        f'Dispute: {dispute.reference}',
        f'Transaction: {transaction.reference} of {money(transaction.amount)}',
        f'Reason: {dispute.get_reason_display()}',
        '',
    ]
    return _send_otp(user, NotificationEvent.DISPUTE_OTP, 'dispute confirmation',
                     code, expires_at, f'dispute-otp-{dispute.reference}',
                     extra_lines=details)


def send_dispute_status_notification(user, dispute, transaction, headline, detail):
    lines = [
        f'AURIS Bank - Dispute {headline}',
        '',
        f'Dispute: {dispute.reference}',
        f'Transaction: {transaction.reference} of {money(transaction.amount)}',
        f'Reason: {dispute.get_reason_display()}',
        f'Status: {dispute.get_status_display()}',
        '',
        detail,
        '',
        'Reply in the AURIS app or chat if you need help with this case.',
    ]
    return enqueue(user, NotificationEvent.DISPUTE_STATUS, '\n'.join(lines),
                   dedupe_key=f'dispute-status-{dispute.reference}-{dispute.status}')


# ---------------------------------------------------------------------------
# Loan events
# ---------------------------------------------------------------------------
def send_loan_application_notification(user, application):
    return enqueue(
        user, NotificationEvent.LOAN_SUBMITTED,
        'AURIS Bank - Loan Application Received\n\n'
        f'Product: {application.product.name}\n'
        f'Application reference: {application.reference}\n'
        f'Requested amount: {money(application.requested_amount)}\n'
        f'Status: {application.get_status_display()}\n\n'
        'Your documents will be reviewed by an authorised officer.',
        dedupe_key=f'loan-submitted-{application.reference}',
    )


def send_loan_decision_notification(user, application):
    approved = application.status == 'APPROVED'
    if approved:
        body = (
            'AURIS Bank - Loan Application Approved\n\n'
            f'Product: {application.product.name}\n'
            f'Application reference: {application.reference}\n'
            f'Approved amount: {money(application.approved_amount or application.requested_amount)}\n'
            f'Tenure: {application.tenure_months} months\n'
            f'Indicative EMI: {money(application.indicative_emi or 0)}\n\n'
            'Please log in to review the recorded terms and conditions.'
        )
    else:
        body = (
            'AURIS Bank - Loan Application Decision\n\n'
            f'Product: {application.product.name}\n'
            f'Application reference: {application.reference}\n'
            f'Status: {application.get_status_display()}\n'
            f'Recorded reason: {application.decision_reason or "Not provided"}\n\n'
            'Please log in to review the recorded decision and any next steps.'
        )
    return enqueue(user, NotificationEvent.LOAN_DECISION, body,
                   dedupe_key=f'loan-decision-{application.reference}-{application.status}')


def send_loan_disbursement_notification(user, application, disbursement):
    return enqueue(
        user, NotificationEvent.LOAN_DISBURSED,
        'AURIS Bank - Loan Disbursed (Simulated)\n\n'
        f'Application reference: {application.reference}\n'
        f'Disbursed amount: {money(disbursement.amount)}\n'
        f'Reference: {disbursement.reference}\n\n'
        'This is a simulated disbursement for the academic project; no real funds '
        'were transferred.',
        dedupe_key=f'loan-disbursed-{disbursement.reference}',
    )


def send_profile_change_notification(user, change_description):
    return enqueue(
        user, NotificationEvent.PROFILE_CHANGE,
        'AURIS Bank - Profile Updated\n\n'
        f'{change_description}\n'
        f'Time: {_ist(timezone.now())}\n\n'
        'If you did not make this change, contact the bank immediately.',
        dedupe_key=f'profile-{user.pk}-{timezone.now():%Y%m%d%H%M%S}',
    )
