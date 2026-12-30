"""Role-based access control helpers used by every privileged view."""

from functools import wraps

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse


def _login_redirect(request):
    from django.contrib.auth.views import redirect_to_login
    return redirect_to_login(request.get_full_path(), reverse('user_login'))


def customer_required(view):
    """Authenticated, approved customer with a banking profile."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return _login_redirect(request)
        profile = getattr(request.user, 'banking_profile', None)
        if profile is None:
            if request.user.is_staff:
                messages.info(request, 'This administrator login is not linked to a customer banking profile.')
                return redirect('admin_home')
            messages.error(request, 'Your account is not active. Please contact the bank.')
            return redirect('user_login')
        if not request.user.is_active:
            messages.error(request, 'Your account is not active. Please contact the bank.')
            return redirect('user_login')
        return view(request, *args, **kwargs)

    return wrapper


def staff_required(view):
    """Authenticated staff member (any administrative role)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return _login_redirect(request)
        if not request.user.is_staff:
            messages.error(request, 'You do not have access to the administration area.')
            return redirect('user_homepage')
        return view(request, *args, **kwargs)

    return wrapper


def permission_required_any(*perms):
    """Staff member holding at least one of the named permissions."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return _login_redirect(request)
            if not request.user.is_staff:
                messages.error(request, 'You do not have access to the administration area.')
                return redirect('user_homepage')
            if not any(request.user.has_perm(p) for p in perms) and not request.user.is_superuser:
                messages.error(request, 'Your role does not permit this action.')
                return redirect('admin_dashboard')
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def api_customer_required(view):
    """JSON-safe variant used by the voice/assistant endpoints."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return JsonResponse(
                {'ok': False, 'error': 'authentication_required',
                 'message': 'Please log in to use the assistant.'}, status=401,
            )
        profile = getattr(request.user, 'banking_profile', None)
        if profile is None or not request.user.is_active:
            return JsonResponse(
                {'ok': False, 'error': 'account_inactive',
                 'message': 'Your account is not active.'}, status=403,
            )
        return view(request, *args, **kwargs)

    return wrapper
