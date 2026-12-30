"""Deterministic validation for amounts and free-text fields.

Nothing here trusts a browser or an AI assistant: every value is parsed,
bounded and normalised server-side.
"""

import re
from decimal import Decimal, InvalidOperation

from django.conf import settings

from .exceptions import ValidationError

MAX_AMOUNT = Decimal('9999999999.99')
_AMOUNT_RE = re.compile(r'^[0-9][0-9,]*(\.[0-9]{1,2})?$')


def parse_amount(raw):
    """Parse ``'₹1,500.50'`` / ``'1500'`` / ``Decimal`` into a quantised Decimal."""
    if isinstance(raw, Decimal):
        amount = raw
    else:
        text = str(raw if raw is not None else '').strip()
        text = (text.replace('₹', '').replace('Rs.', '').replace('Rs', '')
                .replace('INR', '').replace(' ', ''))
        if not text or not _AMOUNT_RE.match(text):
            raise ValidationError('Please enter a valid amount, for example 500 or 500.00.')
        try:
            amount = Decimal(text.replace(',', ''))
        except InvalidOperation as exc:
            raise ValidationError('Please enter a valid amount.') from exc

    if amount != amount.quantize(Decimal('0.01')):
        raise ValidationError('Amount cannot have more than two decimal places.')

    amount = amount.quantize(Decimal('0.01'))
    if amount <= 0:
        raise ValidationError('Amount must be greater than zero.')
    if amount > MAX_AMOUNT:
        raise ValidationError('Amount is too large.')
    return amount


def validate_transfer_amount(amount, account=None):
    amount = parse_amount(amount)
    if amount < Decimal('1.00'):
        raise ValidationError('The minimum transfer amount is ₹1.00.')
    return amount


def clean_remarks(remarks, max_length=200):
    text = ' '.join(str(remarks or '').split())
    return text[:max_length]


def validate_beneficiary_name(name):
    text = ' '.join(str(name or '').split())
    if len(text) < 2:
        raise ValidationError('Please provide the beneficiary name.')
    if len(text) > 100:
        raise ValidationError('Beneficiary name is too long.')
    return text


def validate_account_number(number):
    digits = re.sub(r'\D', '', str(number or ''))
    if not 6 <= len(digits) <= 20:
        raise ValidationError('Enter a valid account number (6-20 digits).')
    return digits


def available_after_limit_check(account, amount, daily_total):
    limit = Decimal(str(settings.DEFAULT_DAILY_TRANSFER_LIMIT))
    if daily_total + amount > limit:
        raise ValidationError(
            f'This transfer would exceed your daily transfer limit of ₹{limit:,.2f}. '
            f'Already transferred today: ₹{daily_total:,.2f}.'
        )
