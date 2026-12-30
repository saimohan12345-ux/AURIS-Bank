"""Customer profile models.

Passwords are stored by ``django.contrib.auth`` on the linked ``auth.User``
row.  ``RegisteredUser`` remains the banking profile (name, contact details,
Telegram chat id, KYC image and approval flag) so the existing data and
templates keep working.
"""

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models
from django.utils import timezone


class RegisteredUser(models.Model):
    auth_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='banking_profile',
        null=True,
        blank=True,
    )
    name = models.CharField(max_length=100)
    email = models.EmailField()
    mobile = models.CharField(max_length=15)
    telegram_id = models.CharField(max_length=30, blank=True, default='')
    image = models.ImageField(upload_to='user_images/', blank=True, null=True)
    date_of_birth = models.DateField(null=True, blank=True)
    transaction_pin_hash = models.CharField(max_length=128, blank=True, default='')
    transaction_pin_updated_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    class Meta:
        ordering = ['name']
        indexes = [
            models.Index(fields=['email']),
            models.Index(fields=['telegram_id']),
        ]

    def __str__(self):
        return self.name

    @property
    def username(self):
        return self.auth_user.username if self.auth_user else ''

    def primary_account(self):
        """First active bank account, if any (banking app)."""
        if not self.auth_user:
            return None
        return self.auth_user.accounts.filter(status='ACTIVE').order_by('id').first()

    @property
    def has_transaction_pin(self):
        return bool(self.transaction_pin_hash)

    def set_transaction_pin(self, raw_pin):
        self.transaction_pin_hash = make_password(str(raw_pin).strip())
        self.transaction_pin_updated_at = timezone.now()

    def check_transaction_pin(self, raw_pin):
        if not self.transaction_pin_hash:
            return False
        return check_password(str(raw_pin or '').strip(), self.transaction_pin_hash)

    def masked_account_number(self):
        account = self.primary_account()
        if not account:
            return '----'
        return f'XXXX{account.account_number[-4:]}'


class TelegramConfig(models.Model):
    """Bot token configured by a System Administrator (env var wins)."""

    api_key = models.CharField(max_length=200)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Telegram configuration'
        verbose_name_plural = 'Telegram configuration'

    def __str__(self):
        return 'Telegram bot token (configured)' if self.api_key else 'Telegram bot token (empty)'


class AIConfig(models.Model):
    """LLM API key configured by a System Administrator (env var wins)."""

    nvidia_api_key = models.CharField(max_length=200, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'AI configuration'
        verbose_name_plural = 'AI configuration'

    def __str__(self):
        return 'AI key (configured)' if self.nvidia_api_key else 'AI key (empty)'


def profile_for(user):
    """Return the banking profile for an auth user (or ``None``)."""
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    return getattr(user, 'banking_profile', None)
