"""Transactional outbox for Telegram notifications and customer preferences."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class NotificationEvent(models.TextChoices):
    LOGIN_OTP = 'LOGIN_OTP', 'Login OTP'
    TRANSACTION_OTP = 'TRANSACTION_OTP', 'Transaction OTP'
    PASSWORD_CHANGE_OTP = 'PASSWORD_CHANGE_OTP', 'Password change OTP'
    PASSWORD_RESET_OTP = 'PASSWORD_RESET_OTP', 'Password reset OTP'
    ACCOUNT_APPROVED = 'ACCOUNT_APPROVED', 'Account approved'
    LOGIN_ALERT = 'LOGIN_ALERT', 'Login alert'
    SECURITY_ALERT = 'SECURITY_ALERT', 'Security alert'
    TRANSACTION_SUCCESS = 'TRANSACTION_SUCCESS', 'Transaction successful'
    TRANSACTION_RECEIVED = 'TRANSACTION_RECEIVED', 'Amount credited'
    TRANSACTION_FAILURE = 'TRANSACTION_FAILURE', 'Transaction failed'
    TRANSACTION_CANCELLED = 'TRANSACTION_CANCELLED', 'Transaction cancelled'
    BALANCE_ENQUIRY = 'BALANCE_ENQUIRY', 'Balance enquiry'
    BENEFICIARY_ADDED = 'BENEFICIARY_ADDED', 'Beneficiary added'
    LOAN_SUBMITTED = 'LOAN_SUBMITTED', 'Loan application submitted'
    LOAN_DECISION = 'LOAN_DECISION', 'Loan decision'
    LOAN_DISBURSED = 'LOAN_DISBURSED', 'Loan disbursed'
    PROFILE_CHANGE = 'PROFILE_CHANGE', 'Profile change'
    ACCOUNT_ACTIVITY = 'ACCOUNT_ACTIVITY', 'Account activity'
    ACCOUNT_STATEMENT = 'ACCOUNT_STATEMENT', 'Account statement'
    DISPUTE_OTP = 'DISPUTE_OTP', 'Dispute confirmation OTP'
    DISPUTE_STATUS = 'DISPUTE_STATUS', 'Dispute status update'


SECURITY_CRITICAL_EVENTS = {
    NotificationEvent.LOGIN_OTP,
    NotificationEvent.TRANSACTION_OTP,
    NotificationEvent.PASSWORD_CHANGE_OTP,
    NotificationEvent.PASSWORD_RESET_OTP,
    NotificationEvent.SECURITY_ALERT,
    NotificationEvent.ACCOUNT_APPROVED,
    NotificationEvent.DISPUTE_OTP,
}


class NotificationPreference(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notification_preference'
    )
    enabled = models.BooleanField(default=True, help_text='Receive Telegram notifications at all.')
    notify_login = models.BooleanField(default=True)
    notify_transactions = models.BooleanField(default=True)
    notify_security = models.BooleanField(default=True)
    disclose_balance = models.BooleanField(
        default=False,
        help_text='Include actual balances in Telegram messages. Telegram is not end-to-end encrypted.',
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Preferences for {self.user_id}'

    def allows(self, event_type):
        if not self.enabled:
            return event_type in SECURITY_CRITICAL_EVENTS
        if event_type in (NotificationEvent.SECURITY_ALERT,
                          NotificationEvent.ACCOUNT_APPROVED):
            return self.notify_security
        if event_type == NotificationEvent.LOGIN_ALERT:
            return self.notify_login
        if event_type in (NotificationEvent.TRANSACTION_SUCCESS,
                          NotificationEvent.TRANSACTION_RECEIVED,
                          NotificationEvent.TRANSACTION_FAILURE,
                          NotificationEvent.TRANSACTION_CANCELLED,
                          NotificationEvent.BALANCE_ENQUIRY,
                          NotificationEvent.BENEFICIARY_ADDED):
            return self.notify_transactions
        return True


class OutboxStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending'
    SENT = 'SENT', 'Sent'
    FAILED = 'FAILED', 'Failed (retryable)'
    DEAD = 'DEAD', 'Failed permanently'
    SKIPPED = 'SKIPPED', 'Skipped'


class NotificationOutbox(models.Model):
    event_type = models.CharField(max_length=32, choices=NotificationEvent.choices)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True,
        related_name='notifications',
    )
    chat_id = models.CharField(max_length=64, blank=True, default='')
    message = models.TextField()
    dedupe_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    status = models.CharField(max_length=10, choices=OutboxStatus.choices,
                              default=OutboxStatus.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    next_attempt_at = models.DateTimeField(default=timezone.now)
    last_error = models.CharField(max_length=255, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'next_attempt_at']),
            models.Index(fields=['user', '-created_at']),
        ]

    def __str__(self):
        return f'{self.event_type} -> {self.user_id} ({self.status})'


class NotificationDeliveryAttempt(models.Model):
    outbox = models.ForeignKey(
        NotificationOutbox, on_delete=models.CASCADE, related_name='delivery_attempts'
    )
    ok = models.BooleanField(default=False)
    error = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{"OK" if self.ok else "FAIL"} {self.outbox_id}'
