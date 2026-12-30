"""Explainable, rules-based fraud detection for the academic implementation.

Every decision is a transparent signal with a weight.  Nothing here blocks a
transaction on its own; the banking service uses the returned level to decide
whether to require re-confirmation and OTP.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone

from . import rate_limits
from .audit import record_event
from .models import SecurityEvent, SecurityEventType, Severity


def _alert(user, message, dedupe_key):
    try:
        from telegram_notifications.services import send_security_alert
        send_security_alert(user, message, dedupe_key=dedupe_key)
    except Exception:  # notifications must never break authentication
        pass


def record_login_failure(identifier, request, user=None):
    """Record a failed login, apply progressive throttling and alert once."""
    key = (identifier or 'unknown').lower()[:120]
    result = rate_limits.hit(
        'login-failure', key,
        settings.LOGIN_FAILURE_LIMIT, settings.LOGIN_FAILURE_WINDOW_SECONDS,
    )

    record_event(
        user=user,
        event_type=SecurityEventType.LOGIN_FAILED,
        severity=Severity.WARNING,
        description='Unsuccessful login attempt',
        request=request,
        metadata={'identifier': key, 'count': result.count},
    )

    if result.count >= result.limit:
        rate_limits.lock('login', key, settings.LOGIN_LOCKOUT_SECONDS)
        record_event(
            user=user,
            event_type=SecurityEventType.LOGIN_LOCKED,
            severity=Severity.CRITICAL,
            description='Login temporarily locked after repeated failures',
            request=request,
            metadata={'identifier': key},
        )
        if user:
            _alert(
                user,
                'Security Alert: repeated unsuccessful login attempts were detected '
                'on your account. Access has been temporarily throttled. '
                'If this was not you, change your password immediately.',
                dedupe_key=f'login-locked-{user.pk}-{timezone.now():%Y%m%d%H}',
            )
    elif user and result.count >= max(settings.LOGIN_FAILURE_LIMIT - 2, 1):
        _alert(
            user,
            'Security Alert: an unsuccessful login attempt was detected on your '
            'account. If this was not you, please review your account security.',
            dedupe_key=f'login-failed-{user.pk}-{timezone.now():%Y%m%d%H}',
        )
    return result


def record_login_success(user, request, new_device=False):
    key = (getattr(user, 'username', '') or str(user.pk)).lower()
    rate_limits.clear('login-failure', key)
    rate_limits.clear('login', key)
    record_event(
        user=user,
        event_type=SecurityEventType.LOGIN_SUCCESS,
        severity=Severity.INFO,
        description='Successful login',
        request=request,
        metadata={'new_device': new_device},
    )


def is_new_device(user, request):
    """Best-effort: compare the current user agent with recent login events."""
    ua = (request.META.get('HTTP_USER_AGENT', '') if request else '')[:255]
    if not ua:
        return False
    since = timezone.now() - timedelta(days=30)
    previous = SecurityEvent.objects.filter(
        user=user,
        event_type=SecurityEventType.LOGIN_SUCCESS,
        created_at__gte=since,
        user_agent=ua,
    ).exists()
    return not previous


def assess_transfer_risk(user, account, amount, beneficiary, is_new_beneficiary):
    """Return {'score', 'level', 'signals'} for a proposed transfer."""
    amount = Decimal(str(amount))
    signals = []
    score = 0

    if amount >= Decimal(str(settings.HIGH_VALUE_TRANSFER_THRESHOLD)):
        score += 25
        signals.append({'code': 'HIGH_VALUE', 'weight': 25,
                        'message': 'Transfer is above the high-value threshold.'})

    if account and account.balance > 0 and amount >= account.balance * Decimal('0.8'):
        score += 20
        signals.append({'code': 'NEAR_FULL_BALANCE', 'weight': 20,
                        'message': 'Transfer uses 80% or more of the available balance.'})

    if is_new_beneficiary:
        score += 20
        signals.append({'code': 'NEW_BENEFICIARY', 'weight': 20,
                        'message': 'Beneficiary was added recently.'})

    since = timezone.now() - timedelta(hours=1)
    failed = SecurityEvent.objects.filter(
        user=user, event_type=SecurityEventType.TRANSFER_FAILED, created_at__gte=since
    ).count()
    if failed >= 2:
        score += 20
        signals.append({'code': 'RECENT_FAILURES', 'weight': 20,
                        'message': f'{failed} failed transfers in the last hour.'})

    otp_failures = SecurityEvent.objects.filter(
        user=user, event_type=SecurityEventType.OTP_FAILED, created_at__gte=since
    ).count()
    if otp_failures >= 2:
        score += 15
        signals.append({'code': 'RECENT_OTP_FAILURES', 'weight': 15,
                        'message': 'Repeated incorrect codes recently.'})

    hour = timezone.localtime().hour
    if hour < 6 or hour >= 23:
        score += 5
        signals.append({'code': 'UNUSUAL_HOUR', 'weight': 5,
                        'message': 'Transfer initiated outside normal banking hours.'})

    if score >= 60:
        level = 'HIGH'
    elif score >= 30:
        level = 'MEDIUM'
    else:
        level = 'LOW'

    return {'score': score, 'level': level, 'signals': signals}
