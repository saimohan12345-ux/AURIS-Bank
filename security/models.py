"""Security models: OTP challenges, security events, risk and audit trail."""

from django.conf import settings
from django.db import models
from django.utils import timezone


class OTPPurpose(models.TextChoices):
    LOGIN = 'LOGIN', 'Login verification'
    TRANSACTION = 'TRANSACTION', 'Fund transfer confirmation'
    TRANSACTION_STEP2 = 'TRANSACTION_STEP2', 'Second-step transfer confirmation'
    PASSWORD_CHANGE = 'PASSWORD_CHANGE', 'Password change'
    PASSWORD_RESET = 'PASSWORD_RESET', 'Password reset'
    BENEFICIARY = 'BENEFICIARY', 'New beneficiary registration'
    PROFILE_CHANGE = 'PROFILE_CHANGE', 'Profile change'
    DISPUTE = 'DISPUTE', 'Transaction dispute confirmation'


class OTPChallenge(models.Model):
    """A one-time code bound to a user, purpose, session and pending action.

    Only a salted PBKDF2 digest of the code is stored.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='otp_challenges'
    )
    purpose = models.CharField(max_length=24, choices=OTPPurpose.choices)
    code_hash = models.CharField(max_length=255)
    salt = models.CharField(max_length=64)
    session_key = models.CharField(max_length=64, blank=True, default='')
    transaction = models.ForeignKey(
        'banking.BankTransaction',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='otp_challenges',
    )
    context = models.JSONField(default=dict, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    resend_count = models.PositiveSmallIntegerField(default=0)
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', 'purpose', 'consumed_at']),
            models.Index(fields=['expires_at']),
        ]

    def __str__(self):
        return f'{self.purpose} challenge for user {self.user_id}'

    @property
    def is_expired(self):
        return timezone.now() >= self.expires_at

    @property
    def is_active(self):
        return self.consumed_at is None and not self.is_expired


class SecurityEventType(models.TextChoices):
    LOGIN_SUCCESS = 'LOGIN_SUCCESS', 'Successful login'
    LOGIN_FAILED = 'LOGIN_FAILED', 'Failed login'
    LOGIN_LOCKED = 'LOGIN_LOCKED', 'Login temporarily locked'
    OTP_ISSUED = 'OTP_ISSUED', 'OTP issued'
    OTP_FAILED = 'OTP_FAILED', 'OTP verification failed'
    OTP_EXPIRED = 'OTP_EXPIRED', 'OTP expired'
    PASSWORD_CHANGED = 'PASSWORD_CHANGED', 'Password changed'
    PASSWORD_RESET = 'PASSWORD_RESET', 'Password reset'
    TRANSFER_INITIATED = 'TRANSFER_INITIATED', 'Transfer initiated'
    TRANSFER_SUCCESS = 'TRANSFER_SUCCESS', 'Transfer successful'
    TRANSFER_FAILED = 'TRANSFER_FAILED', 'Transfer failed'
    TRANSFER_CANCELLED = 'TRANSFER_CANCELLED', 'Transfer cancelled'
    HIGH_VALUE_ATTEMPT = 'HIGH_VALUE_ATTEMPT', 'High-value transfer attempt'
    RATE_LIMITED = 'RATE_LIMITED', 'Rate limited request'
    UNAUTHORIZED_ACCESS = 'UNAUTHORIZED_ACCESS', 'Unauthorized access attempt'
    LOAN_SUBMITTED = 'LOAN_SUBMITTED', 'Loan application submitted'
    LOAN_DECIDED = 'LOAN_DECIDED', 'Loan decision recorded'
    ADMIN_ACTION = 'ADMIN_ACTION', 'Administrator action'
    NOTIFICATION_FAILED = 'NOTIFICATION_FAILED', 'Notification delivery failed'
    SUSPICIOUS_ACTIVITY = 'SUSPICIOUS_ACTIVITY', 'Suspicious activity'
    DISPUTE_OPENED = 'DISPUTE_OPENED', 'Transaction dispute opened'
    DISPUTE_CONFIRMED = 'DISPUTE_CONFIRMED', 'Transaction dispute confirmed'
    DISPUTE_UNDER_REVIEW = 'DISPUTE_UNDER_REVIEW', 'Transaction dispute under review'
    DISPUTE_REVERSED = 'DISPUTE_REVERSED', 'Transaction dispute reversed'
    DISPUTE_REJECTED = 'DISPUTE_REJECTED', 'Transaction dispute rejected'


class Severity(models.TextChoices):
    INFO = 'INFO', 'Info'
    WARNING = 'WARNING', 'Warning'
    CRITICAL = 'CRITICAL', 'Critical'


class SecurityEvent(models.Model):
    """Append-only record of security-relevant activity (never contains secrets)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='security_events',
    )
    event_type = models.CharField(max_length=32, choices=SecurityEventType.choices)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.INFO)
    description = models.CharField(max_length=255, blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['event_type', 'created_at']),
            models.Index(fields=['user', 'created_at']),
        ]

    def __str__(self):
        return f'{self.event_type} @ {self.created_at:%Y-%m-%d %H:%M}'


class RiskLevel(models.TextChoices):
    LOW = 'LOW', 'Low'
    MEDIUM = 'MEDIUM', 'Medium'
    HIGH = 'HIGH', 'High'


class RiskAssessment(models.Model):
    """Explainable risk score attached to a transaction or security decision."""

    transaction = models.ForeignKey(
        'banking.BankTransaction',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='risk_assessments',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='risk_assessments'
    )
    score = models.PositiveSmallIntegerField(default=0)
    level = models.CharField(max_length=10, choices=RiskLevel.choices, default=RiskLevel.LOW)
    signals = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.level} risk ({self.score}) for user {self.user_id}'


class AdminAuditLog(models.Model):
    """Who did what to which privileged object, and when."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='admin_actions',
    )
    action = models.CharField(max_length=64)
    target_type = models.CharField(max_length=64, blank=True, default='')
    target_id = models.CharField(max_length=64, blank=True, default='')
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['action', 'created_at'])]

    def __str__(self):
        return f'{self.action} by {self.actor_id}'
