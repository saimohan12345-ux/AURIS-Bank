"""Append-only security event and administrator audit logging."""

from .models import AdminAuditLog, SecurityEvent


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if forwarded:
        return forwarded.split(',')[0].strip()[:45]
    return request.META.get('REMOTE_ADDR')


def record_event(*, user=None, event_type, severity='INFO', description='',
                 request=None, metadata=None):
    """Record a security event.  Never pass passwords, OTPs or tokens here."""
    return SecurityEvent.objects.create(
        user=user if getattr(user, 'pk', None) else None,
        event_type=event_type,
        severity=severity,
        description=description[:255],
        ip_address=client_ip(request),
        user_agent=(request.META.get('HTTP_USER_AGENT', '') if request else '')[:255],
        metadata=metadata or {},
    )


def log_admin_action(*, actor, action, target=None, details=None, request=None):
    target_type = ''
    target_id = ''
    if target is not None:
        target_type = target.__class__.__name__
        target_id = str(getattr(target, 'pk', '') or '')
    return AdminAuditLog.objects.create(
        actor=actor if getattr(actor, 'pk', None) else None,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
        ip_address=client_ip(request),
    )
