from django.contrib import admin

from .models import (
    LoanApplication,
    LoanDisbursement,
    LoanDocument,
    LoanPolicy,
    LoanProduct,
    LoanRepaymentSchedule,
    LoanReview,
)


class LoanReviewInline(admin.TabularInline):
    model = LoanReview
    extra = 0
    readonly_fields = ('created_at',)


@admin.register(LoanProduct)
class LoanProductAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'min_amount', 'max_amount', 'annual_interest_rate',
                    'is_active')
    list_filter = ('is_active',)
    search_fields = ('name', 'code')


@admin.register(LoanPolicy)
class LoanPolicyAdmin(admin.ModelAdmin):
    list_display = ('product', 'min_monthly_income', 'max_dti_ratio', 'min_age',
                    'max_age', 'max_loan_multiple', 'updated_at')


@admin.register(LoanApplication)
class LoanApplicationAdmin(admin.ModelAdmin):
    list_display = ('reference', 'applicant', 'product', 'requested_amount', 'status',
                    'submitted_at')
    list_filter = ('status', 'product')
    search_fields = ('reference', 'applicant__username', 'applicant__email')
    readonly_fields = ('reference', 'created_at', 'updated_at', 'submitted_at',
                       'decided_at', 'decided_by')
    inlines = [LoanReviewInline]


@admin.register(LoanDocument)
class LoanDocumentAdmin(admin.ModelAdmin):
    list_display = ('application', 'document_type', 'status', 'uploaded_at')
    list_filter = ('status',)


@admin.register(LoanDisbursement)
class LoanDisbursementAdmin(admin.ModelAdmin):
    list_display = ('reference', 'application', 'amount', 'disbursed_by', 'disbursed_at')
    readonly_fields = [field.name for field in LoanDisbursement._meta.fields]


@admin.register(LoanRepaymentSchedule)
class LoanRepaymentScheduleAdmin(admin.ModelAdmin):
    list_display = ('application', 'installment_number', 'due_date', 'total', 'status')
    list_filter = ('status',)
