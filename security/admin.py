from django.contrib import admin

from .models import AdminAuditLog, OTPChallenge, RiskAssessment, SecurityEvent


@admin.register(SecurityEvent)
class SecurityEventAdmin(admin.ModelAdmin):
    list_display = ('event_type', 'severity', 'user', 'ip_address', 'created_at')
    list_filter = ('event_type', 'severity')
    search_fields = ('description', 'user__username')
    readonly_fields = [field.name for field in SecurityEvent._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AdminAuditLog)
class AdminAuditLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'actor', 'target_type', 'target_id', 'created_at')
    list_filter = ('action',)
    search_fields = ('action', 'actor__username', 'target_id')
    readonly_fields = [field.name for field in AdminAuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(OTPChallenge)
class OTPChallengeAdmin(admin.ModelAdmin):
    """OTP digests are shown for support diagnostics; plaintext codes never exist."""

    list_display = ('purpose', 'user', 'attempts', 'expires_at', 'consumed_at', 'created_at')
    list_filter = ('purpose',)
    readonly_fields = [field.name for field in OTPChallenge._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(RiskAssessment)
class RiskAssessmentAdmin(admin.ModelAdmin):
    list_display = ('user', 'score', 'level', 'transaction', 'created_at')
    list_filter = ('level',)
    readonly_fields = [field.name for field in RiskAssessment._meta.fields]
