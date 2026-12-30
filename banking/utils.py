"""Formatting and masking helpers shared by views, notifications and voice."""

import secrets
from decimal import Decimal, ROUND_HALF_UP


def money(amount):
    """Format a decimal amount as Indian rupees without relying on locale."""
    amount = Decimal(str(amount or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return f'₹{amount:,.2f}'


def mask_account_number(number):
    number = str(number or '')
    if len(number) <= 4:
        return 'XXXX' + number
    return 'XXXX' + number[-4:]


def mask_telegram_id(telegram_id):
    telegram_id = str(telegram_id or '')
    if len(telegram_id) <= 4:
        return 'linked'
    return '•••' + telegram_id[-4:]


def mask_email(email):
    email = str(email or '')
    if '@' not in email:
        return '•••'
    local, domain = email.split('@', 1)
    return f'{local[:1]}•••@{domain}'


def new_reference(prefix='TXN'):
    return f'{prefix}-{secrets.token_hex(4).upper()}'


def new_account_number():
    """12-digit synthetic account number (not a real bank identifier)."""
    return ''.join(str(secrets.randbelow(10)) for _ in range(12))
