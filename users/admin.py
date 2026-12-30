from django.contrib import admin

from .models import AIConfig, RegisteredUser, TelegramConfig


@admin.register(RegisteredUser)
class RegisteredUserAdmin(admin.ModelAdmin):
    list_display = ('name', 'email', 'mobile', 'telegram_id', 'is_active', 'created_at')
    list_filter = ('is_active',)
    search_fields = ('name', 'email', 'mobile', 'telegram_id')
    readonly_fields = ('auth_user', 'created_at', 'updated_at')

    def has_add_permission(self, request):
        # Customers register through the public form so an auth user is created.
        return False


admin.site.register(TelegramConfig)
admin.site.register(AIConfig)
