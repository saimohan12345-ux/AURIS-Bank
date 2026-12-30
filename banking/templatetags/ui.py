"""Small presentation helpers shared by every template."""

from django import template
from django.utils.html import escape

from banking.utils import money

register = template.Library()

SUCCESS_STATUSES = {
    'SUCCESSFUL', 'APPROVED', 'SENT', 'DISBURSED', 'ACTIVE', 'PAID', 'EMAIL_SENT',
    'REVERSED',
}
WARNING_STATUSES = {
    'AWAITING_CONFIRMATION', 'AWAITING_OTP', 'PENDING', 'UNDER_REVIEW', 'SUBMITTED',
    'DOCUMENTS_PENDING', 'CORRECTION_REQUESTED', 'FAILED', 'PROCESSING', 'UPLOADED',
    'DUE', 'SKIPPED', 'OPEN', 'CONFIRMED',
}
DANGER_STATUSES = {
    'REJECTED', 'CANCELLED', 'EXPIRED', 'DEAD', 'OVERDUE', 'FROZEN', 'CLOSED',
}


@register.filter
def inr(value):
    try:
        return money(value)
    except Exception:
        return value


@register.filter
def compact_inr(value):
    try:
        number = float(value)
    except Exception:
        return value
    if abs(number) >= 10000000:
        return f'₹{number / 10000000:,.2f} Cr'
    if abs(number) >= 100000:
        return f'₹{number / 100000:,.2f} L'
    return f'₹{number:,.0f}'


@register.filter
def status_class(status):
    status = str(status or '').upper()
    if status in SUCCESS_STATUSES:
        return 'success'
    if status in DANGER_STATUSES:
        return 'danger'
    if status in WARNING_STATUSES:
        return 'warning'
    return 'neutral'


@register.filter
def initials(value):
    parts = [part for part in str(value or '').split() if part]
    if not parts:
        return 'S'
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


@register.filter
def image_available(field):
    """True only when an uploaded image exists in storage (not just in the DB)."""
    try:
        return bool(field and field.name and field.storage.exists(field.name))
    except Exception:
        return False


@register.filter
def direction_label(direction):
    return 'Credit' if str(direction).upper() == 'CREDIT' else 'Debit'


@register.simple_tag
def progress(current, total):
    try:
        current = float(current)
        total = float(total)
    except (TypeError, ValueError):
        return 0
    if total <= 0:
        return 0
    return min(max(int((current / total) * 100), 0), 100)


@register.filter
def safe_json(value):
    return escape(value)
