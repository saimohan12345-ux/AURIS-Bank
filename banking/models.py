"""Simulated bank accounts, beneficiaries, transactions and the double-entry ledger."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from .utils import mask_account_number


class AccountType(models.TextChoices):
    SAVINGS = 'SAVINGS', 'Savings'
    CURRENT = 'CURRENT', 'Current'


class AccountStatus(models.TextChoices):
    ACTIVE = 'ACTIVE', 'Active'
    FROZEN = 'FROZEN', 'Frozen'
    CLOSED = 'CLOSED', 'Closed'


class BankAccount(models.Model):
    """A simulated account.  ``balance`` is a projection of the ledger and is
    only ever written by ``banking.ledger`` inside a database transaction."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='accounts'
    )
    account_number = models.CharField(max_length=20, unique=True)
    account_type = models.CharField(max_length=10, choices=AccountType.choices,
                                    default=AccountType.SAVINGS)
    currency = models.CharField(max_length=3, default='INR')
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    status = models.CharField(max_length=10, choices=AccountStatus.choices,
                              default=AccountStatus.ACTIVE)
    per_transaction_limit = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal(str(settings.DEFAULT_PER_TRANSACTION_LIMIT)),
    )
    daily_transfer_limit = models.DecimalField(
        max_digits=14, decimal_places=2,
        default=Decimal(str(settings.DEFAULT_DAILY_TRANSFER_LIMIT)),
    )
    opened_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        indexes = [models.Index(fields=['user', 'status'])]

    def __str__(self):
        return f'{self.masked_number} ({self.get_account_type_display()})'

    @property
    def masked_number(self):
        return mask_account_number(self.account_number)

    def computed_ledger_balance(self):
        credits = self.ledger_entries.filter(direction=LedgerDirection.CREDIT).aggregate(
            total=models.Sum('amount'))['total'] or Decimal('0.00')
        debits = self.ledger_entries.filter(direction=LedgerDirection.DEBIT).aggregate(
            total=models.Sum('amount'))['total'] or Decimal('0.00')
        return (credits - debits).quantize(Decimal('0.01'))


class Beneficiary(models.Model):
    """A payee registered by one customer.  Scoped strictly to its owner."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='beneficiaries'
    )
    name = models.CharField(max_length=100)
    account_number = models.CharField(max_length=20)
    bank_name = models.CharField(max_length=100, blank=True, default='')
    nickname = models.CharField(max_length=60, blank=True, default='')
    linked_account = models.ForeignKey(
        BankAccount, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='beneficiary_links',
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['owner', 'account_number'],
                                    name='uniq_beneficiary_owner_account'),
        ]
        indexes = [models.Index(fields=['owner', 'is_active'])]

    def __str__(self):
        return f'{self.name} • {mask_account_number(self.account_number)}'

    @property
    def masked_number(self):
        return mask_account_number(self.account_number)

    def is_recent(self):
        from datetime import timedelta

        from django.utils import timezone

        return self.created_at >= timezone.now() - timedelta(
            hours=settings.NEW_BENEFICIARY_COOLING_HOURS
        )


class TransactionType(models.TextChoices):
    TRANSFER = 'TRANSFER', 'Fund transfer'
    OPENING = 'OPENING', 'Opening balance'
    DEPOSIT = 'DEPOSIT', 'Deposit'
    LOAN_DISBURSEMENT = 'LOAN_DISBURSEMENT', 'Loan disbursement'
    REVERSAL = 'REVERSAL', 'Reversal'


class TransactionStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Draft'
    AWAITING_CONFIRMATION = 'AWAITING_CONFIRMATION', 'Awaiting confirmation'
    AWAITING_OTP = 'AWAITING_OTP', 'Awaiting OTP'
    PROCESSING = 'PROCESSING', 'Processing'
    SUCCESSFUL = 'SUCCESSFUL', 'Successful'
    FAILED = 'FAILED', 'Failed'
    CANCELLED = 'CANCELLED', 'Cancelled'
    EXPIRED = 'EXPIRED', 'Expired'
    REVERSED = 'REVERSED', 'Reversed'


PENDING_STATUSES = (
    TransactionStatus.DRAFT,
    TransactionStatus.AWAITING_CONFIRMATION,
    TransactionStatus.AWAITING_OTP,
    TransactionStatus.PROCESSING,
)


class BankTransaction(models.Model):
    reference = models.CharField(max_length=24, unique=True)
    transaction_type = models.CharField(max_length=24, choices=TransactionType.choices,
                                        default=TransactionType.TRANSFER)
    status = models.CharField(max_length=24, choices=TransactionStatus.choices,
                              default=TransactionStatus.DRAFT)
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='initiated_transactions'
    )
    source_account = models.ForeignKey(
        BankAccount, on_delete=models.PROTECT, null=True, blank=True,
        related_name='outgoing_transactions',
    )
    destination_account = models.ForeignKey(
        BankAccount, on_delete=models.PROTECT, null=True, blank=True,
        related_name='incoming_transactions',
    )
    beneficiary = models.ForeignKey(
        Beneficiary, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='transactions',
    )
    beneficiary_name = models.CharField(max_length=100, blank=True, default='')
    beneficiary_account_number = models.CharField(max_length=20, blank=True, default='')
    amount = models.DecimalField(max_digits=14, decimal_places=2,
                                 validators=[MinValueValidator(Decimal('0.01'))])
    currency = models.CharField(max_length=3, default='INR')
    remarks = models.CharField(max_length=200, blank=True, default='')
    idempotency_key = models.CharField(max_length=80, unique=True)
    risk_level = models.CharField(max_length=10, default='LOW')
    risk_score = models.PositiveSmallIntegerField(default=0)
    failure_reason = models.CharField(max_length=255, blank=True, default='')
    requires_two_step = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['initiated_by', '-created_at']),
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['reference']),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gt=0),
                                   name='txn_amount_positive'),
        ]

    def __str__(self):
        return f'{self.reference} {self.amount} {self.status}'

    @property
    def is_pending(self):
        return self.status in PENDING_STATUSES


class LedgerDirection(models.TextChoices):
    DEBIT = 'DEBIT', 'Debit'
    CREDIT = 'CREDIT', 'Credit'


class LedgerEntry(models.Model):
    """Immutable double-entry line.  Written only by ``banking.ledger``."""

    transaction = models.ForeignKey(
        BankTransaction, on_delete=models.PROTECT, related_name='entries'
    )
    account = models.ForeignKey(
        BankAccount, on_delete=models.PROTECT, related_name='ledger_entries'
    )
    direction = models.CharField(max_length=6, choices=LedgerDirection.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    balance_after = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['transaction', 'account', 'direction'],
                                    name='uniq_ledger_entry_per_txn_account_direction'),
            models.CheckConstraint(condition=models.Q(amount__gt=0),
                                   name='ledger_amount_positive'),
        ]
        indexes = [models.Index(fields=['account', '-created_at'])]

    def __str__(self):
        return f'{self.direction} {self.amount} on {self.account_id}'


class TransactionAuditLog(models.Model):
    transaction = models.ForeignKey(
        BankTransaction, on_delete=models.CASCADE, related_name='audit_logs'
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True
    )
    action = models.CharField(max_length=64)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.transaction.reference}: {self.action}'


class DisputeReason(models.TextChoices):
    FRAUD = 'FRAUD', 'Fraud - I did not authorise it'
    MISTAKE = 'MISTAKE', 'Sent or received by mistake'
    DUPLICATE = 'DUPLICATE', 'Duplicate credit'
    UNRECOGNISED = 'UNRECOGNISED', 'Credit I do not recognise'
    OTHER = 'OTHER', 'Other'


class DisputeStatus(models.TextChoices):
    OPEN = 'OPEN', 'Open'
    AWAITING_OTP = 'AWAITING_OTP', 'Awaiting verification code'
    CONFIRMED = 'CONFIRMED', 'Confirmed by the customer'
    UNDER_REVIEW = 'UNDER_REVIEW', 'Under review by support'
    REVERSED = 'REVERSED', 'Amount reversed'
    REJECTED = 'REJECTED', 'Rejected'
    WITHDRAWN = 'WITHDRAWN', 'Withdrawn by the customer'


OPEN_DISPUTE_STATUSES = (
    DisputeStatus.OPEN,
    DisputeStatus.AWAITING_OTP,
    DisputeStatus.CONFIRMED,
    DisputeStatus.UNDER_REVIEW,
)


class TransactionDispute(models.Model):
    """A customer report about one of their own transactions.

    The assistant may only *prepare* a dispute (it never moves money by
    itself): the customer has to confirm with a Telegram OTP, and a reversal
    that touches a third-party account is additionally reviewed by support.
    """

    reference = models.CharField(max_length=24, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='disputes'
    )
    transaction = models.ForeignKey(
        BankTransaction, on_delete=models.PROTECT, related_name='disputes'
    )
    reason = models.CharField(max_length=16, choices=DisputeReason.choices,
                              default=DisputeReason.FRAUD)
    details = models.TextField(blank=True, default='')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=16, choices=DisputeStatus.choices,
                              default=DisputeStatus.OPEN)
    amount_reversed = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    reversal_transaction = models.ForeignKey(
        BankTransaction, on_delete=models.PROTECT, null=True, blank=True,
        related_name='reversal_of_dispute',
    )
    otp_sent = models.BooleanField(default=False)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='reviewed_disputes',
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    resolution_notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['user', '-created_at']),
            models.Index(fields=['status', '-created_at']),
        ]
        permissions = [
            ('review_dispute', 'Can review and decide transaction disputes'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['transaction', 'user'],
                condition=~models.Q(status__in=[DisputeStatus.REJECTED,
                                                 DisputeStatus.WITHDRAWN]),
                name='uniq_active_dispute_per_transaction',
            ),
        ]

    def __str__(self):
        return f'{self.reference} {self.reason} {self.amount} {self.status}'

    @property
    def is_open(self):
        return self.status in OPEN_DISPUTE_STATUSES


class DepositRequestStatus(models.TextChoices):
    PENDING = 'PENDING', 'Pending'
    APPROVED = 'APPROVED', 'Approved'
    REJECTED = 'REJECTED', 'Rejected'


class DepositRequest(models.Model):
    """Customer request to add/deposit money via Bank Admin."""

    reference = models.CharField(max_length=24, unique=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='deposit_requests'
    )
    account = models.ForeignKey(
        BankAccount, on_delete=models.CASCADE, related_name='deposit_requests'
    )
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    remarks = models.CharField(max_length=255, blank=True, default='')
    status = models.CharField(
        max_length=16, choices=DepositRequestStatus.choices, default=DepositRequestStatus.PENDING
    )
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='processed_deposits'
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    transaction = models.ForeignKey(
        BankTransaction, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='deposit_request'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.reference} ₹{self.amount} ({self.status})'

