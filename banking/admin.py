from django.contrib import admin

from .models import (
    BankAccount,
    BankTransaction,
    Beneficiary,
    LedgerEntry,
    TransactionAuditLog,
    TransactionDispute,
)


@admin.register(BankAccount)
class BankAccountAdmin(admin.ModelAdmin):
    list_display = ('masked_number', 'user', 'account_type', 'balance', 'status', 'opened_at')
    list_filter = ('account_type', 'status')
    search_fields = ('account_number', 'user__username', 'user__email')
    readonly_fields = ('account_number', 'balance', 'opened_at')

    @admin.display(description='Account')
    def masked_number(self, obj):
        return obj.masked_number


@admin.register(Beneficiary)
class BeneficiaryAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'masked_number', 'bank_name', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'account_number', 'owner__username')

    @admin.display(description='Account')
    def masked_number(self, obj):
        return obj.masked_number


class LedgerEntryInline(admin.TabularInline):
    model = LedgerEntry
    extra = 0
    can_delete = False
    readonly_fields = ('account', 'direction', 'amount', 'balance_after', 'created_at')


@admin.register(BankTransaction)
class BankTransactionAdmin(admin.ModelAdmin):
    list_display = ('reference', 'transaction_type', 'status', 'amount',
                    'initiated_by', 'risk_level', 'created_at')
    list_filter = ('status', 'transaction_type', 'risk_level')
    search_fields = ('reference', 'beneficiary_name', 'initiated_by__username')
    readonly_fields = [field.name for field in BankTransaction._meta.fields]
    inlines = [LedgerEntryInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TransactionAuditLog)
class TransactionAuditLogAdmin(admin.ModelAdmin):
    list_display = ('transaction', 'action', 'actor', 'created_at')
    readonly_fields = [field.name for field in TransactionAuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(TransactionDispute)
class TransactionDisputeAdmin(admin.ModelAdmin):
    list_display = ('reference', 'transaction', 'user', 'reason', 'status',
                    'amount', 'amount_reversed', 'created_at')
    list_filter = ('status', 'reason')
    search_fields = ('reference', 'transaction__reference', 'user__username',
                      'user__email')
    readonly_fields = [field.name for field in TransactionDispute._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
