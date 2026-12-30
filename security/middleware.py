"""Audit privileged state-changing requests to the administration area."""

import re

from .audit import log_admin_action

AUDITED_PREFIXES = (
    '/admin',
    '/admin-home',
    '/admin-dashboard',
    '/loans/admin',
    '/activate/',
    '/deactivate/',
    '/delete/',
)
SAFE_METHODS = {'GET', 'HEAD', 'OPTIONS', 'TRACE'}


class AdminAuditMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        try:
            if (
                request.method not in SAFE_METHODS
                and request.path.startswith(AUDITED_PREFIXES)
                and getattr(request.user, 'is_authenticated', False)
                and getattr(request.user, 'is_staff', False)
            ):
                log_admin_action(
                    actor=request.user,
                    action=f'http_{request.method.lower()}',
                    target=None,
                    details={
                        'path': re.sub(r'\d+', '{id}', request.path)[:200],
                        'status': response.status_code,
                    },
                    request=request,
                )
        except Exception:
            pass  # auditing must never break the response
        return response
