from django.contrib import admin

from .models import NotificationDeliveryAttempt, NotificationOutbox, NotificationPreference


class DeliveryAttemptInline(admin.TabularInline):
    model = NotificationDeliveryAttempt
    extra = 0
    can_delete = False
    readonly_fields = ('ok', 'error', 'created_at')


@admin.register(NotificationOutbox)
class NotificationOutboxAdmin(admin.ModelAdmin):
    list_display = ('event_type', 'user', 'status', 'attempts', 'last_error', 'created_at')
    list_filter = ('event_type', 'status')
    search_fields = ('user__username', 'dedupe_key')
    readonly_fields = ('event_type', 'user', 'chat_id', 'message', 'dedupe_key',
                       'attempts', 'last_error', 'created_at', 'sent_at')
    inlines = [DeliveryAttemptInline]

    def has_add_permission(self, request):
        return False


@admin.register(NotificationPreference)
class NotificationPreferenceAdmin(admin.ModelAdmin):
    list_display = ('user', 'enabled', 'notify_login', 'notify_transactions',
                    'notify_security', 'disclose_balance')
