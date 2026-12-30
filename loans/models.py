"""Loan products, configurable policies, applications and decisions."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class LoanProduct(models.Model):
    code = models.CharField(max_length=24, unique=True)
    name = models.CharField(max_length=80)
    description = models.TextField(blank=True, default='')
    min_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                     validators=[MinValueValidator(Decimal('1'))])
    max_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                     validators=[MinValueValidator(Decimal('1'))])
    min_tenure_months = models.PositiveSmallIntegerField(default=12)
    max_tenure_months = models.PositiveSmallIntegerField(default=60)
    annual_interest_rate = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('11.00'),
        help_text='Indicative annual interest rate in percent.',
    )
    processing_fee_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('1.00')
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class EmploymentType(models.TextChoices):
    SALARIED = 'SALARIED', 'Salaried'
    SELF_EMPLOYED = 'SELF_EMPLOYED', 'Self-employed'
    BUSINESS = 'BUSINESS', 'Business owner'
    STUDENT = 'STUDENT', 'Student'
    OTHER = 'OTHER', 'Other'


class LoanPolicy(models.Model):
    """Administrator-maintained eligibility policy for one product."""

    product = models.OneToOneField(LoanProduct, on_delete=models.CASCADE, related_name='policy')
    min_monthly_income = models.DecimalField(max_digits=12, decimal_places=2,
                                             default=Decimal('15000'))
    min_employment_months = models.PositiveSmallIntegerField(default=6)
    max_dti_ratio = models.DecimalField(
        max_digits=4, decimal_places=2, default=Decimal('0.50'),
        help_text='Maximum share of monthly income available for the new EMI (0-1).',
    )
    min_age = models.PositiveSmallIntegerField(default=21)
    max_age = models.PositiveSmallIntegerField(default=60)
    max_loan_multiple = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('30.00'),
        help_text='Maximum loan amount as a multiple of monthly income.',
    )
    allowed_employment_types = models.JSONField(
        default=list, blank=True,
        help_text='List of EmploymentType values. Empty means all types.',
    )
    required_documents = models.JSONField(
        default=list, blank=True,
        help_text='List of document type labels required for this product.',
    )
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='loan_policy_updates',
    )

    class Meta:
        verbose_name_plural = 'loan policies'

    def __str__(self):
        return f'Policy for {self.product.name}'

    def allows_employment_type(self, value):
        return not self.allowed_employment_types or value in self.allowed_employment_types


class LoanStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Draft'
    SUBMITTED = 'SUBMITTED', 'Application submitted'
    DOCUMENTS_PENDING = 'DOCUMENTS_PENDING', 'Documents pending'
    UNDER_REVIEW = 'UNDER_REVIEW', 'Under review'
    CORRECTION_REQUESTED = 'CORRECTION_REQUESTED', 'Correction requested'
    APPROVED = 'APPROVED', 'Approved'
    REJECTED = 'REJECTED', 'Rejected'
    DISBURSED = 'DISBURSED', 'Disbursed'
    CLOSED = 'CLOSED', 'Closed'


OPEN_STATUSES = (
    LoanStatus.SUBMITTED,
    LoanStatus.DOCUMENTS_PENDING,
    LoanStatus.UNDER_REVIEW,
    LoanStatus.CORRECTION_REQUESTED,
)


class LoanApplication(models.Model):
    reference = models.CharField(max_length=24, unique=True)
    applicant = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='loan_applications'
    )
    product = models.ForeignKey(LoanProduct, on_delete=models.PROTECT, related_name='applications')
    requested_amount = models.DecimalField(max_digits=12, decimal_places=2,
                                           validators=[MinValueValidator(Decimal('1'))])
    tenure_months = models.PositiveSmallIntegerField()
    monthly_income = models.DecimalField(max_digits=12, decimal_places=2,
                                         validators=[MinValueValidator(Decimal('0'))])
    employment_type = models.CharField(max_length=20, choices=EmploymentType.choices,
                                       default=EmploymentType.SALARIED)
    employment_months = models.PositiveSmallIntegerField(default=0)
    existing_monthly_obligations = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00')
    )
    purpose = models.CharField(max_length=200, blank=True, default='')
    status = models.CharField(max_length=24, choices=LoanStatus.choices,
                              default=LoanStatus.SUBMITTED)
    indicative_eligible = models.BooleanField(default=False)
    indicative_emi = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    eligibility_reasons = models.JSONField(default=list, blank=True)
    approved_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    decision_reason = models.CharField(max_length=500, blank=True, default='')
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='loan_decisions',
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    declarations_accepted = models.BooleanField(default=False)
    submitted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['applicant', '-created_at']),
        ]
        permissions = [
            ('approve_loan', 'Can approve or reject loan applications'),
            ('disburse_loan', 'Can record a simulated loan disbursement'),
            ('manage_loan_policy', 'Can configure loan products and policies'),
            ('review_loan', 'Can review loan applications'),
        ]

    def __str__(self):
        return f'{self.reference} • {self.product.name} • {self.status}'

    @property
    def is_open(self):
        return self.status in OPEN_STATUSES


class DocumentStatus(models.TextChoices):
    UPLOADED = 'UPLOADED', 'Uploaded'
    ACCEPTED = 'ACCEPTED', 'Accepted'
    REJECTED = 'REJECTED', 'Rejected'
    ADDITIONAL_REQUIRED = 'ADDITIONAL_REQUIRED', 'Additional document required'


class LoanDocument(models.Model):
    application = models.ForeignKey(
        LoanApplication, on_delete=models.CASCADE, related_name='documents'
    )
    document_type = models.CharField(max_length=60)
    file = models.FileField(upload_to='loan_documents/%Y/%m/')
    original_name = models.CharField(max_length=255, blank=True, default='')
    status = models.CharField(max_length=24, choices=DocumentStatus.choices,
                              default=DocumentStatus.UPLOADED)
    notes = models.CharField(max_length=255, blank=True, default='')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at']

    def __str__(self):
        return f'{self.document_type} for {self.application.reference}'


class LoanReview(models.Model):
    application = models.ForeignKey(
        LoanApplication, on_delete=models.CASCADE, related_name='reviews'
    )
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
                                 null=True, related_name='loan_reviews')
    action = models.CharField(max_length=40)
    notes = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.action} on {self.application.reference}'


class LoanDisbursement(models.Model):
    application = models.OneToOneField(
        LoanApplication, on_delete=models.PROTECT, related_name='disbursement'
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reference = models.CharField(max_length=24, unique=True)
    disbursed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                     related_name='loan_disbursements')
    disbursed_at = models.DateTimeField(auto_now_add=True)
    bank_transaction = models.ForeignKey(
        'banking.BankTransaction', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='loan_disbursements',
    )
    note = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        ordering = ['-disbursed_at']

    def __str__(self):
        return f'{self.reference} ₹{self.amount}'


class LoanRepaymentSchedule(models.Model):
    class Status(models.TextChoices):
        DUE = 'DUE', 'Due'
        PAID = 'PAID', 'Paid'
        OVERDUE = 'OVERDUE', 'Overdue'

    application = models.ForeignKey(
        LoanApplication, on_delete=models.CASCADE, related_name='repayment_schedule'
    )
    installment_number = models.PositiveSmallIntegerField()
    due_date = models.DateField()
    principal = models.DecimalField(max_digits=12, decimal_places=2)
    interest = models.DecimalField(max_digits=12, decimal_places=2)
    total = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DUE)

    class Meta:
        ordering = ['installment_number']
        constraints = [
            models.UniqueConstraint(fields=['application', 'installment_number'],
                                    name='uniq_loan_installment'),
        ]

    def __str__(self):
        return f'EMI {self.installment_number} for {self.application.reference}'
