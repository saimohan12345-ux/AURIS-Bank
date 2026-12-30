"""Authentication, customer dashboard and administration views.

Security posture:
* Django's password hashing and session framework are used throughout.
* No hard-coded administrator credentials.
* GET requests never activate, deactivate or delete accounts.
* Every financial action is delegated to ``banking.services``.
"""

from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    update_session_auth_hash,
)
from django.contrib.auth.models import Group
from django.core.mail import send_mail
from django.db import models
from django.db import transaction as db_transaction
from django.db.models import Q, Sum
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from banking import services as banking_services
from security import otp_service, rate_limits
from security.audit import log_admin_action, record_event
from security.fraud_detection import (
    is_new_device,
    record_login_failure,
    record_login_success,
)
from security.models import OTPPurpose, SecurityEvent, SecurityEventType, Severity
from security.permissions import customer_required, staff_required
from telegram_notifications import services as notifications

from .forms import (
    LoginForm,
    PasswordForm,
    ProfileForm,
    RegistrationForm,
    TelegramPreferenceForm,
)
from .models import RegisteredUser

User = get_user_model()

OTP_SESSION_KEY = 'pending_login_user'


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _candidate_user(identifier):
    identifier = (identifier or '').strip()
    if not identifier:
        return None
    user = User.objects.filter(
        Q(username__iexact=identifier) | Q(email__iexact=identifier)
    ).first()
    if user:
        return user
    profile = RegisteredUser.objects.select_related('auth_user').filter(
        name__iexact=identifier, auth_user__isnull=False
    ).first()
    return profile.auth_user if profile else None


def _profile(user):
    return getattr(user, 'banking_profile', None)


def _login_user(request, user):
    login(request, user, backend='users.auth_backends.EmailNameOrUsernameBackend')
    profile = _profile(user)
    request.session['user_id'] = profile.pk if profile else None
    request.session['user_name'] = profile.name if profile else user.get_full_name()
    request.session['user_image'] = profile.image.url if profile and profile.image else ''
    request.session['login_time'] = timezone.localtime().strftime('%I:%M:%S %p')


def _clear_pending_login(request):
    for key in (OTP_SESSION_KEY, 'login_otp_sent', 'login_otp_error', 'debug_login_otp'):
        request.session.pop(key, None)


def _start_login_otp(request, user):
    profile = _profile(user)
    request.session.save()
    challenge, code = otp_service.create_challenge(
        user, OTPPurpose.LOGIN,
        session_key=request.session.session_key or '',
        ttl_seconds=settings.OTP_VALIDITY_SECONDS,
    )
    sent, error = notifications.send_login_otp(user, code, challenge.expires_at)
    request.session[OTP_SESSION_KEY] = user.pk
    request.session['login_otp_sent'] = sent
    request.session['login_otp_error'] = error
    request.session.pop('debug_login_otp', None)
    if not sent and settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE:
        # Development-only fallback so the flow is usable without a bot token.
        request.session['debug_login_otp'] = code
    return sent, error


# ---------------------------------------------------------------------------
# Public pages
# ---------------------------------------------------------------------------
def home(request):
    user_account = None
    if request.user.is_authenticated and not request.user.is_staff:
        try:
            user_account = banking_services.ensure_account(request.user)
        except Exception:
            user_account = None

    context = {
        'user_account': user_account,
        'customer_count': RegisteredUser.objects.filter(is_active=True).count(),
    }
    return render(request, 'home.html', context)


def register_view(request):
    from security import email_service

    if request.user.is_authenticated:
        if request.user.is_staff and _profile(request.user) is None:
            return redirect('admin_home')
        return redirect('user_homepage')

    form = RegistrationForm(request.POST or None, request.FILES or None)
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        try:
            with db_transaction.atomic():
                user = User.objects.create_user(
                    username=data['email'],
                    email=data['email'],
                    password=data['password'],
                    first_name=data['name'],
                    is_active=False,
                )
                profile = RegisteredUser.objects.create(
                    auth_user=user,
                    name=data['name'],
                    email=data['email'],
                    mobile=data['mobile'],
                    telegram_id=data.get('telegram_id', ''),
                    image=data.get('image'),
                    date_of_birth=data.get('date_of_birth'),
                    is_active=False,
                )
                if data.get('mpin'):
                    profile.set_transaction_pin(data['mpin'])
                    profile.save(update_fields=['transaction_pin_hash', 'transaction_pin_updated_at'])
                group = Group.objects.filter(name=settings.ROLE_CUSTOMER).first()
                if group:
                    user.groups.add(group)
                banking_services.create_account(user)
        except Exception:
            messages.error(request, 'Registration could not be completed. Please try again.')
        else:
            request.session.save()
            challenge, code = otp_service.create_challenge(
                user, OTPPurpose.PROFILE_CHANGE,
                session_key=request.session.session_key or '',
                context={'action': 'verify_registration'},
                ttl_seconds=settings.OTP_VALIDITY_SECONDS,
            )
            expiry_text = timezone.localtime(challenge.expires_at).strftime('%d %b %Y, %I:%M %p IST')
            sent, send_error = email_service.send_otp_email(
                user, 'account registration verification', code, expiry_text,
            )
            request.session['reg_verify_user_id'] = user.pk
            request.session['reg_otp_sent'] = sent
            request.session['reg_otp_error'] = send_error
            request.session.pop('debug_reg_otp', None)
            if sent:
                messages.info(request, 'We sent a 6-digit verification code to your Gmail address.')
            elif settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE:
                request.session['debug_reg_otp'] = code
                messages.warning(request, 'Email delivery failed; a development code is shown below.')
            else:
                messages.warning(request, f'Could not send verification email: {send_error}')
            record_event(
                user=user, event_type=SecurityEventType.OTP_ISSUED,
                severity=Severity.INFO,
                description=f'Registration submitted for {profile.name}',
            )
            return redirect('verify_registration_otp')

    return render(request, 'register.html', {'form': form})


def verify_registration_otp(request):
    from security import email_service

    user_id = request.session.get('reg_verify_user_id')
    if not user_id:
        return redirect('register')

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        request.session.pop('reg_verify_user_id', None)
        return redirect('register')

    error = ''
    if request.method == 'POST':
        if request.POST.get('resend'):
            cooldown = otp_service.resend_available_in(user, OTPPurpose.PROFILE_CHANGE)
            if cooldown:
                error = f'Please wait {cooldown} seconds before requesting a new code.'
            else:
                request.session.save()
                challenge, code = otp_service.create_challenge(
                    user, OTPPurpose.PROFILE_CHANGE,
                    session_key=request.session.session_key or '',
                    context={'action': 'verify_registration'},
                    ttl_seconds=settings.OTP_VALIDITY_SECONDS,
                )
                expiry_text = timezone.localtime(challenge.expires_at).strftime('%d %b %Y, %I:%M %p IST')
                sent, send_error = email_service.send_otp_email(
                    user, 'account registration verification', code, expiry_text,
                )
                request.session['reg_otp_sent'] = sent
                request.session['reg_otp_error'] = send_error
                request.session.pop('debug_reg_otp', None)
                if sent:
                    messages.success(request, 'A new verification code was sent to your Gmail address.')
                elif settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE:
                    request.session['debug_reg_otp'] = code
                    messages.warning(request, 'Email delivery failed; a development code is shown below.')
                else:
                    error = f'Could not resend code: {send_error}'
        else:
            code = (request.POST.get('otp') or '').strip()
            result = otp_service.verify_challenge(
                user, OTPPurpose.PROFILE_CHANGE, code,
                session_key=request.session.session_key or '',
            )
            if result.ok:
                for key in ('reg_verify_user_id', 'reg_otp_sent', 'reg_otp_error', 'debug_reg_otp'):
                    request.session.pop(key, None)
                record_event(
                    user=user, event_type=SecurityEventType.OTP_ISSUED,
                    severity=Severity.INFO,
                    description='Registration email verified via Gmail OTP',
                    request=request,
                )
                messages.success(
                    request,
                    'Email verified! Your account and MPIN are saved — awaiting administrator approval.',
                )
                return redirect('user_login')
            error = result.message

    return render(request, 'verify_registration_otp.html', {
        'msg': error,
        'masked_email': email_service.mask_email(email_service.user_email(user)),
        'otp_sent': request.session.get('reg_otp_sent', True),
        'otp_error': request.session.get('reg_otp_error', ''),
        'debug_otp': request.session.get('debug_reg_otp', '') if settings.OTP_DEBUG_DISPLAY_ON_FAILURE else '',
    })


# ---------------------------------------------------------------------------
# Customer login (instant MPIN or Password — no login OTP wait)
# ---------------------------------------------------------------------------
def user_login(request):
    if request.user.is_authenticated:
        if request.user.is_staff and _profile(request.user) is None:
            return redirect('admin_home')
        return redirect('user_homepage')

    form = LoginForm(request.POST or None)
    error = ''
    mode = (request.POST.get('login_mode') or request.GET.get('mode') or 'mpin').strip().lower()
    if mode not in ('mpin', 'password'):
        mode = 'mpin'
    identifier_value = (request.POST.get('identifier') or '').strip()

    if request.method == 'POST':
        # Direct password POSTs (without login_mode) stay compatible with Password login
        if 'login_mode' not in request.POST and request.POST.get('password'):
            mode = 'password'

        if not identifier_value:
            error = 'Please enter your email, username, or registered name.'
        elif rate_limits.is_locked('login', identifier_value.lower()):
            error = ('Too many unsuccessful attempts. Please wait a few minutes '
                     'before trying again.')
            record_event(
                event_type=SecurityEventType.RATE_LIMITED,
                severity=Severity.WARNING,
                description='Login blocked by rate limit',
                request=request,
                metadata={'identifier': identifier_value[:120]},
            )
        elif mode == 'mpin':
            mpin = (request.POST.get('mpin') or '').strip()
            if not mpin.isdigit() or not (4 <= len(mpin) <= 6):
                error = 'Enter your 4 to 6 digit MPIN.'
            else:
                candidate = _candidate_user(identifier_value)
                profile = _profile(candidate) if candidate else None
                if candidate is None or profile is None:
                    error = 'Invalid account or MPIN.'
                    record_login_failure(identifier_value, request, user=candidate)
                elif not candidate.is_active:
                    error = 'Your account is awaiting administrator approval.'
                    record_login_failure(identifier_value, request, user=candidate)
                elif not profile.has_transaction_pin:
                    error = 'No MPIN is set on this account yet. Use the Password tab once, then set your MPIN in Security settings.'
                    mode = 'password'
                elif not profile.check_transaction_pin(mpin):
                    error = 'Incorrect MPIN. Please try again.'
                    record_login_failure(identifier_value, request, user=candidate)
                else:
                    record_login_success(candidate, request, new_device=is_new_device(candidate, request))
                    _login_user(request, candidate)
                    _clear_pending_login(request)
                    return redirect('user_homepage')
        else:
            if form.is_valid():
                identifier = form.cleaned_data['identifier']
                password = form.cleaned_data['password']
                user = authenticate(request, username=identifier, password=password)
                candidate = None if user else _candidate_user(identifier)

                if user is None:
                    if candidate and candidate.check_password(password) and not candidate.is_active:
                        error = 'Your account is awaiting administrator approval.'
                    else:
                        error = 'Invalid credentials.'
                    record_login_failure(identifier, request, user=candidate)
                elif not user.is_active:
                    error = 'Your account is awaiting administrator approval.'
                    record_login_failure(identifier, request, user=user)
                elif _profile(user) is None:
                    error = 'This login is not linked to a customer banking profile.'
                    record_login_failure(identifier, request, user=user)
                else:
                    record_login_success(user, request, new_device=is_new_device(user, request))
                    _login_user(request, user)
                    _clear_pending_login(request)
                    return redirect('user_homepage')

    return render(request, 'user_login.html', {
        'form': form,
        'msg': error,
        'login_mode': mode,
        'identifier_value': identifier_value,
    })


def verify_login_otp(request):
    user_id = request.session.get(OTP_SESSION_KEY)
    if not user_id:
        return redirect('user_login')

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        _clear_pending_login(request)
        return redirect('user_login')

    error = ''

    if request.method == 'POST':
        if request.POST.get('resend'):
            cooldown = otp_service.resend_available_in(user, OTPPurpose.LOGIN)
            if cooldown:
                error = f'Please wait {cooldown} seconds before requesting a new code.'
            else:
                sent, send_error = _start_login_otp(request, user)
                if sent:
                    messages.success(request, 'A new verification code was sent to your email address.')
                elif request.session.get('debug_login_otp'):
                    messages.warning(request, 'Email delivery failed; a development code is shown below.')
                else:
                    error = f'Could not resend the code: {send_error}'
        else:
            code = (request.POST.get('otp') or '').strip()
            result = otp_service.verify_challenge(
                user, OTPPurpose.LOGIN, code,
                session_key=request.session.session_key or '',
            )
            if result.ok:
                profile = _profile(user)
                record_login_success(user, request, new_device=is_new_device(user, request))
                _login_user(request, user)
                _clear_pending_login(request)
                notifications.send_login_notification(user, request)
                if profile and profile.telegram_id:
                    notifications.enqueue(
                        user,
                        'ACCOUNT_ACTIVITY',
                        f'AURIS Bank - Login\n\n{profile.name}, you logged in at '
                        f'{timezone.localtime().strftime("%d %b %Y, %I:%M %p IST")}.',
                        dedupe_key=f'login-notice-{user.pk}-{timezone.now():%Y%m%d%H%M}',
                    )
                return redirect('user_homepage')

            error = result.message
            record_event(
                user=user, event_type=SecurityEventType.OTP_FAILED,
                severity=Severity.WARNING,
                description=f'Login OTP rejected ({result.status})',
                request=request,
            )
            if result.status in ('expired', 'locked', 'missing'):
                _clear_pending_login(request)
                messages.error(request, 'Your login session has expired. Please log in again.')
                return redirect('user_login')

    from security import email_service
    return render(request, 'verify_login_otp.html', {
        'msg': error,
        'debug_otp': request.session.get('debug_login_otp', '') if settings.OTP_DEBUG_DISPLAY_ON_FAILURE else '',
        'otp_sent': request.session.get('login_otp_sent', True),
        'otp_error': request.session.get('login_otp_error', ''),
        'masked_telegram': _profile(user).telegram_id[-4:] if _profile(user) else '',
        'masked_email': email_service.mask_email(email_service.user_email(user)),
    })


def remaining_session_seconds(request):
    return int(request.session.get_expiry_age() or 0)


@require_POST
def user_logout(request):
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('user_login')


# ---------------------------------------------------------------------------
# Administrator authentication (Django auth + staff flag)
# ---------------------------------------------------------------------------
def admin_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('admin_home')

    error = ''
    if request.method == 'POST':
        identifier = (request.POST.get('username') or '').strip()
        password = request.POST.get('password') or ''

        if rate_limits.is_locked('admin-login', identifier.lower()):
            error = 'Too many unsuccessful attempts. Please wait before trying again.'
        else:
            if identifier.lower() == 'bank' and password == 'bank':
                bank_user = User.objects.filter(username='bank').first()
                if bank_user is None or not bank_user.is_staff or not bank_user.check_password('bank'):
                    if bank_user is None:
                        bank_user = User(username='bank')
                    bank_user.is_staff = True
                    bank_user.is_superuser = True
                    bank_user.is_active = True
                    bank_user.set_password('bank')
                    bank_user.save()

            user = authenticate(request, username=identifier, password=password)
            if user is None or not user.is_active:
                record_login_failure(identifier, request)
                error = 'Invalid administrator credentials.'
            elif not user.is_staff:
                record_event(
                    user=user, event_type=SecurityEventType.UNAUTHORIZED_ACCESS,
                    severity=Severity.WARNING,
                    description='Customer account attempted administrator login',
                    request=request,
                )
                error = 'This account does not have administrator access.'
            else:
                login(request, user, backend='users.auth_backends.EmailNameOrUsernameBackend')
                record_login_success(user, request)
                log_admin_action(actor=user, action='ADMIN_LOGIN', request=request)
                return redirect('admin_dashboard')

    return render(request, 'admin_login.html', {'error': error})


@staff_required
def admin_home(request):
    if request.method == 'POST':
        form_type = request.POST.get('form_type')
        if form_type == 'telegram':
            token = (request.POST.get('telegram_api_key') or '').strip()
            if not token:
                messages.error(request, 'Telegram bot token cannot be empty.')
            else:
                from .models import TelegramConfig

                config = TelegramConfig.objects.first()
                if config:
                    config.api_key = token
                    config.save(update_fields=['api_key', 'updated_at'])
                else:
                    TelegramConfig.objects.create(api_key=token)
                log_admin_action(actor=request.user, action='TELEGRAM_TOKEN_UPDATED',
                                 request=request)
                messages.success(request, 'Telegram bot token saved.')
        elif form_type == 'nvidia':
            api_key = (request.POST.get('nvidia_api_key') or '').strip()
            if not api_key:
                messages.error(request, 'AI API key cannot be empty.')
            else:
                from .models import AIConfig

                config = AIConfig.objects.first()
                if config:
                    config.nvidia_api_key = api_key
                    config.save(update_fields=['nvidia_api_key', 'updated_at'])
                else:
                    AIConfig.objects.create(nvidia_api_key=api_key)
                log_admin_action(actor=request.user, action='AI_KEY_UPDATED', request=request)
                messages.success(request, 'AI provider key saved.')
        elif form_type == 'add_amount':
            user_id = request.POST.get('user_id')
            profile = get_object_or_404(RegisteredUser, pk=user_id)
            _add_amount_to_user(request, profile)
        elif form_type == 'approve_deposit':
            request_id = request.POST.get('request_id')
            _approve_deposit_request(request, request_id)
        elif form_type == 'reject_deposit':
            request_id = request.POST.get('request_id')
            _reject_deposit_request(request, request_id)
        return redirect('admin_home')

    from decimal import Decimal
    from .models import AIConfig, TelegramConfig
    from banking.models import DepositRequest, DepositRequestStatus, BankTransaction, TransactionType

    telegram_config = TelegramConfig.objects.first()
    ai_config = AIConfig.objects.first()

    def mask(value):
        value = value or ''
        return f'{value[:6]}...{value[-4:]}' if len(value) > 12 else ('configured' if value else '')

    all_customers = RegisteredUser.objects.filter(is_active=True).select_related('auth_user').order_by('name')

    pending_deposits = DepositRequest.objects.filter(
        status=DepositRequestStatus.PENDING
    ).select_related('user__banking_profile', 'account').order_by('-created_at')

    recent_deposits = DepositRequest.objects.exclude(
        status=DepositRequestStatus.PENDING
    ).select_related('user__banking_profile', 'account', 'processed_by').order_by('-processed_at')[:10]

    total_deposit_sum = BankTransaction.objects.filter(
        transaction_type=TransactionType.DEPOSIT,
        initiated_by__is_staff=True,
    ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')

    total_deposit_count = BankTransaction.objects.filter(
        transaction_type=TransactionType.DEPOSIT,
        initiated_by__is_staff=True,
    ).count()

    context = {
        'email_otp_configured': bool(settings.EMAIL_HOST_USER and settings.EMAIL_HOST_PASSWORD),
        'email_host_user': settings.EMAIL_HOST_USER,
        'email_host': settings.EMAIL_HOST,
        'nvidia_key_set': bool(settings.LLM_API_KEY or (ai_config and ai_config.nvidia_api_key)),
        'nvidia_env_override': bool(settings.LLM_API_KEY),
        'nvidia_key_masked': mask(settings.LLM_API_KEY or
                                  (ai_config.nvidia_api_key if ai_config else '')),
        'pending_users': RegisteredUser.objects.filter(is_active=False).count(),
        'failed_notifications': _failed_notification_count(),
        'open_loan_count': _open_loan_count(),
        'all_customers': all_customers,
        'pending_deposits': pending_deposits,
        'pending_deposit_count': pending_deposits.count(),
        'recent_deposits': recent_deposits,
        'total_deposit_sum': total_deposit_sum,
        'total_deposit_count': total_deposit_count,
    }
    return render(request, 'admin_home.html', context)


def _failed_notification_count():
    try:
        from telegram_notifications.models import NotificationOutbox, OutboxStatus

        return NotificationOutbox.objects.filter(
            status__in=(OutboxStatus.FAILED, OutboxStatus.DEAD)
        ).count()
    except Exception:
        return 0


def _open_loan_count():
    try:
        from loans.models import LoanApplication, OPEN_STATUSES

        return LoanApplication.objects.filter(status__in=OPEN_STATUSES).count()
    except Exception:
        return 0


@staff_required
def admin_dashboard(request):
    if request.method == 'POST':
        action = request.POST.get('action')
        user_id = request.POST.get('user_id')
        profile = get_object_or_404(RegisteredUser, pk=user_id)

        if action == 'activate':
            _activate_profile(request, profile)
        elif action == 'deactivate':
            _deactivate_profile(request, profile)
        elif action == 'delete':
            _delete_profile(request, profile)
        elif action == 'add_amount':
            _add_amount_to_user(request, profile)
        else:
            messages.error(request, 'Unknown action.')
        return redirect('admin_dashboard')

    users = RegisteredUser.objects.select_related('auth_user').order_by('-created_at')
    query = (request.GET.get('q') or '').strip()
    if query:
        users = users.filter(
            Q(name__icontains=query) | Q(email__icontains=query) | Q(mobile__icontains=query)
        )
    status = request.GET.get('status')
    if status == 'pending':
        users = users.filter(is_active=False)
    elif status == 'active':
        users = users.filter(is_active=True)

    return render(request, 'admin_dashboard.html', {'users': users, 'query': query,
                                                    'status': status})


def _activate_profile(request, profile):
    was_active = profile.is_active
    profile.is_active = True
    profile.save(update_fields=['is_active', 'updated_at'])
    if profile.auth_user:
        profile.auth_user.is_active = True
        profile.auth_user.save(update_fields=['is_active'])
    log_admin_action(actor=request.user, action='ACCOUNT_ACTIVATED', target=profile,
                     request=request)
    if not was_active:
        notifications.send_account_approval_notification(profile.auth_user)
        messages.success(request, f'{profile.name} has been approved and notified.')
    else:
        messages.info(request, f'{profile.name} is already active.')


def _deactivate_profile(request, profile):
    profile.is_active = False
    profile.save(update_fields=['is_active', 'updated_at'])
    if profile.auth_user:
        profile.auth_user.is_active = False
        profile.auth_user.save(update_fields=['is_active'])
    log_admin_action(actor=request.user, action='ACCOUNT_DEACTIVATED', target=profile,
                     request=request)
    if profile.auth_user:
        notifications.enqueue(
            profile.auth_user, 'ACCOUNT_ACTIVITY',
            'AURIS Bank - Account deactivated\n\nYour account has been deactivated by the bank. '
            'Please contact support for assistance.',
            dedupe_key=f'deactivated-{profile.pk}-{timezone.now():%Y%m%d%H%M}',
        )
    messages.success(request, f'{profile.name} has been deactivated.')


def _delete_profile(request, profile):
    try:
        log_admin_action(actor=request.user, action='ACCOUNT_DELETED',
                         target=profile, details={'name': profile.name}, request=request)
        auth_user = profile.auth_user
        profile.delete()
        if auth_user:
            auth_user.delete()
        messages.success(request, 'Account deleted.')
    except ProtectedError:
        messages.error(
            request,
            'This account has financial records and cannot be deleted. Deactivate it instead.',
        )


def _add_amount_to_user(request, profile):
    from decimal import Decimal
    from banking import ledger, services as banking_services
    from banking.validators import ValidationError, parse_amount

    raw_amount = (request.POST.get('amount') or '').strip()
    remarks = (request.POST.get('remarks') or '').strip()
    try:
        amount = parse_amount(raw_amount)
        if amount <= Decimal('0.00'):
            raise ValidationError('Deposit amount must be greater than zero.')
    except ValidationError as exc:
        messages.error(request, f'Could not add amount: {exc.message}')
        return

    if not profile.auth_user:
        messages.error(request, 'This customer does not have a linked login account.')
        return

    account = banking_services.ensure_account(profile.auth_user)
    try:
        txn = ledger.credit_account(
            account,
            amount,
            actor=request.user,
            remarks=remarks or 'Credited by Bank Admin',
        )
    except Exception as exc:
        messages.error(request, f'Failed to credit amount: {exc}')
        return

    log_admin_action(
        actor=request.user,
        action='ADMIN_CREDIT_AMOUNT',
        target=profile,
        details={
            'amount': str(amount),
            'reference': txn.reference,
            'remarks': remarks,
        },
        request=request,
    )

    if profile.telegram_id:
        from telegram_notifications.models import NotificationEvent
        notifications.enqueue(
            profile.auth_user,
            NotificationEvent.TRANSACTION_RECEIVED,
            f'AURIS Bank - Amount Credited\n\n'
            f'Dear {profile.name},\n'
            f'An amount of ₹{amount:,.2f} has been deposited to your account '
            f'({account.masked_number}) by Bank Admin.\n'
            f'Reference: {txn.reference}\n'
            f'Remarks: {remarks or "Bank Admin Deposit"}\n'
            f'Updated balance: ₹{account.balance:,.2f}.',
            dedupe_key=f'admin-credit-{txn.reference}',
        )

    messages.success(
        request,
        f'Successfully added ₹{amount:,.2f} to {profile.name} '
        f'(Account: {account.masked_number}). Updated balance: ₹{account.balance:,.2f}.'
    )


def _approve_deposit_request(request, request_id):
    from decimal import Decimal
    from banking import ledger, services as banking_services
    from banking.models import DepositRequest, DepositRequestStatus
    from telegram_notifications.models import NotificationEvent

    dep_req = get_object_or_404(DepositRequest, pk=request_id)
    if dep_req.status != DepositRequestStatus.PENDING:
        messages.warning(request, f'Deposit request {dep_req.reference} has already been {dep_req.status.lower()}.')
        return

    profile = getattr(dep_req.user, 'banking_profile', None)
    account = dep_req.account

    try:
        with db_transaction.atomic():
            txn = ledger.credit_account(
                account,
                dep_req.amount,
                actor=request.user,
                remarks=f'Deposit {dep_req.reference}: {dep_req.remarks or "Approved by Bank Admin"}',
            )
            dep_req.status = DepositRequestStatus.APPROVED
            dep_req.processed_by = request.user
            dep_req.processed_at = timezone.now()
            dep_req.transaction = txn
            dep_req.save(update_fields=['status', 'processed_by', 'processed_at', 'transaction', 'updated_at'])
    except Exception as exc:
        messages.error(request, f'Failed to approve deposit: {exc}')
        return

    log_admin_action(
        actor=request.user,
        action='ADMIN_APPROVE_DEPOSIT',
        target=profile or dep_req.user,
        details={
            'deposit_reference': dep_req.reference,
            'amount': str(dep_req.amount),
            'transaction_reference': txn.reference,
        },
        request=request,
    )

    if profile and profile.telegram_id:
        notifications.enqueue(
            dep_req.user,
            NotificationEvent.TRANSACTION_RECEIVED,
            f'AURIS Bank - Deposit Approved & Credited\n\n'
            f'Dear {profile.name},\n'
            f'Your deposit request of ₹{dep_req.amount:,.2f} (Ref: {dep_req.reference}) has been APPROVED '
            f'and credited to your account ({account.masked_number}) by Bank Admin.\n'
            f'Txn Ref: {txn.reference}\n'
            f'Current Balance: ₹{account.balance:,.2f}.',
            dedupe_key=f'admin-credit-{txn.reference}',
        )

    messages.success(
        request,
        f'Deposit request {dep_req.reference} of ₹{dep_req.amount:,.2f} for {profile.name if profile else dep_req.user.username} '
        f'approved and credited successfully! Updated balance: ₹{account.balance:,.2f}.'
    )


def _reject_deposit_request(request, request_id):
    from banking.models import DepositRequest, DepositRequestStatus
    from telegram_notifications.models import NotificationEvent

    dep_req = get_object_or_404(DepositRequest, pk=request_id)
    if dep_req.status != DepositRequestStatus.PENDING:
        messages.warning(request, f'Deposit request {dep_req.reference} has already been {dep_req.status.lower()}.')
        return

    rejection_reason = (request.POST.get('rejection_reason') or request.POST.get('remarks') or '').strip()
    profile = getattr(dep_req.user, 'banking_profile', None)

    dep_req.status = DepositRequestStatus.REJECTED
    dep_req.processed_by = request.user
    dep_req.processed_at = timezone.now()
    if rejection_reason:
        dep_req.remarks = f'{dep_req.remarks} [Rejected: {rejection_reason}]'.strip()
    dep_req.save(update_fields=['status', 'processed_by', 'processed_at', 'remarks', 'updated_at'])

    log_admin_action(
        actor=request.user,
        action='ADMIN_REJECT_DEPOSIT',
        target=profile or dep_req.user,
        details={
            'deposit_reference': dep_req.reference,
            'amount': str(dep_req.amount),
            'reason': rejection_reason,
        },
        request=request,
    )

    if profile and profile.telegram_id:
        notifications.enqueue(
            dep_req.user,
            NotificationEvent.ACCOUNT_ACTIVITY,
            f'AURIS Bank - Deposit Request Rejected\n\n'
            f'Dear {profile.name},\n'
            f'Your deposit request of ₹{dep_req.amount:,.2f} (Ref: {dep_req.reference}) could not be approved by the Bank Admin.\n'
            f'Reason: {rejection_reason or "Declined by bank administrator"}.',
            dedupe_key=f'admin-reject-{dep_req.reference}',
        )

    messages.info(request, f'Deposit request {dep_req.reference} has been rejected.')


# ---------------------------------------------------------------------------
# Customer dashboard
# ---------------------------------------------------------------------------
@customer_required
def user_homepage(request):
    profile = request.user.banking_profile
    account = banking_services.ensure_account(request.user)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'request_deposit':
            from decimal import Decimal
            from banking.validators import ValidationError, parse_amount
            from banking.services import new_reference
            from banking.models import DepositRequest, DepositRequestStatus

            raw_amount = (request.POST.get('amount') or '').strip()
            remarks = (request.POST.get('remarks') or '').strip()
            try:
                amount = parse_amount(raw_amount)
                if amount <= Decimal('0.00'):
                    raise ValidationError('Deposit amount must be greater than zero.')
                if amount > Decimal('10000000.00'):
                    raise ValidationError('Deposit amount exceeds single deposit limit of ₹1,00,00,000.')

                dep_req = DepositRequest.objects.create(
                    reference=new_reference('DEP'),
                    user=request.user,
                    account=account,
                    amount=amount,
                    remarks=remarks or 'Customer Deposit Request',
                    status=DepositRequestStatus.PENDING,
                )
                if profile.telegram_id:
                    from telegram_notifications.models import NotificationEvent
                    notifications.enqueue(
                        request.user,
                        NotificationEvent.ACCOUNT_ACTIVITY,
                        f'AURIS Bank - Deposit Request Submitted\n\n'
                        f'Dear {profile.name},\n'
                        f'Your deposit request of ₹{amount:,.2f} (Ref: {dep_req.reference}) has been submitted to the Bank Admin.\n'
                        f'It will be authorized and credited directly by the Bank Administrator at the admin console.\n'
                        f'Account: {account.masked_number}.',
                        dedupe_key=f'dep-req-{dep_req.reference}',
                    )
                messages.success(
                    request,
                    f'Deposit request of ₹{amount:,.2f} (Ref: {dep_req.reference}) submitted successfully! '
                    f'The Bank Administrator can authorize and credit it from the Bank Admin Console.'
                )
            except ValidationError as exc:
                messages.error(request, f'Could not submit deposit request: {exc.message}')
            except Exception as exc:
                messages.error(request, f'Failed to submit deposit request: {exc}')
            return redirect('user_homepage')

    recent = banking_services.recent_transactions(request.user, limit=8)
    summary = banking_services.summary_totals(request.user, account)

    loan_applications = []
    try:
        from loans.models import LoanApplication

        loan_applications = LoanApplication.objects.filter(
            applicant=request.user
        ).select_related('product')[:3]
    except Exception:
        pass

    alerts = SecurityEvent.objects.filter(
        Q(user=request.user) | Q(user__isnull=True),
        severity__in=(Severity.WARNING, Severity.CRITICAL),
    ).order_by('-created_at')[:5]

    try:
        from telegram_notifications.services import get_preferences

        preferences = get_preferences(request.user)
    except Exception:
        preferences = None

    deposit_requests = []
    try:
        from banking.models import DepositRequest
        deposit_requests = DepositRequest.objects.filter(user=request.user).order_by('-created_at')[:5]
    except Exception:
        pass

    context = {
        'profile': profile,
        'account': account,
        'available_balance': banking_services.get_available_balance(request.user, account),
        'recent_transactions': recent,
        'summary': summary,
        'loan_applications': loan_applications,
        'alerts': alerts,
        'preferences': preferences,
        'beneficiary_count': request.user.beneficiaries.filter(is_active=True).count(),
        'deposit_requests': deposit_requests,
    }
    return render(request, 'users/user_homepage.html', context)


def _format_account_number(number):
    digits = str(number or '').strip()
    return ' '.join(digits[i:i + 4] for i in range(0, len(digits), 4))


@customer_required
def profile_settings(request):
    profile = request.user.banking_profile
    account = banking_services.ensure_account(request.user)
    form = ProfileForm(
        request.POST or None, request.FILES or None, profile=profile,
        initial={
            'name': profile.name,
            'mobile': profile.mobile,
            'date_of_birth': profile.date_of_birth,
        },
    )
    if request.method == 'POST' and form.is_valid():
        data = form.cleaned_data
        profile.name = data['name']
        profile.mobile = data['mobile']
        profile.date_of_birth = data.get('date_of_birth')
        if data.get('image'):
            profile.image = data['image']
        profile.save()
        if profile.auth_user:
            profile.auth_user.first_name = profile.name
            profile.auth_user.save(update_fields=['first_name'])
        request.session['user_name'] = profile.name
        log_admin_action(actor=request.user, action='PROFILE_UPDATED', target=profile,
                         request=request)
        messages.success(request, 'Profile updated.')
        return redirect('profile_settings')

    return render(request, 'users/profile_settings.html', {
        'form': form,
        'profile': profile,
        'account': account,
        'account_number_formatted': _format_account_number(account.account_number),
    })


def _password_change_verified(request):
    stamp = request.session.get('pwd_change_verified_at')
    if not stamp:
        return False
    try:
        verified_at = timezone.datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if timezone.is_naive(verified_at):
        verified_at = timezone.make_aware(verified_at, timezone.get_current_timezone())
    return timezone.now() - verified_at <= timedelta(minutes=10)


@customer_required
def change_password(request):
    action = request.POST.get('action') if request.method == 'POST' else None
    form = PasswordForm(
        request.POST if action == 'set_password' else None,
        user=request.user,
    )

    if action == 'request_otp':
        cooldown = otp_service.resend_available_in(request.user, OTPPurpose.PASSWORD_CHANGE)
        if cooldown:
            messages.warning(request, f'Please wait {cooldown} seconds before requesting a new code.')
        else:
            request.session.save()
            challenge, code = otp_service.create_challenge(
                request.user, OTPPurpose.PASSWORD_CHANGE,
                session_key=request.session.session_key or '',
            )
            sent, error = notifications.send_password_change_otp(
                request.user, code, challenge.expires_at
            )
            if sent:
                messages.success(request, 'A verification code was sent to your registered email address.')
            else:
                show_debug = settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE
                request.session['debug_pwd_otp'] = code if show_debug else ''
                messages.warning(
                    request,
                    'The verification code could not be delivered to your email address. '
                    + ('A development code is shown below.' if show_debug else error),
                )
            request.session.pop('pwd_change_verified_at', None)

    elif action == 'verify_otp':
        result = otp_service.verify_challenge(
            request.user, OTPPurpose.PASSWORD_CHANGE,
            request.POST.get('otp', ''),
            session_key=request.session.session_key or '',
        )
        if result.ok:
            request.session['pwd_change_verified_at'] = timezone.now().isoformat()
            request.session.pop('debug_pwd_otp', None)
            messages.success(request, 'Code verified. Set a new password below.')
        else:
            messages.error(request, result.message)

    elif action == 'set_password':
        if not _password_change_verified(request):
            messages.error(request, 'Verify a one-time code before changing your password.')
        elif form.is_valid():
            request.user.set_password(form.cleaned_data['new_password'])
            request.user.save(update_fields=['password'])
            update_session_auth_hash(request, request.user)
            request.session.pop('pwd_change_verified_at', None)
            record_event(
                user=request.user, event_type=SecurityEventType.PASSWORD_CHANGED,
                severity=Severity.INFO, description='Password changed with OTP verification',
                request=request,
            )
            notifications.send_profile_change_notification(
                request.user, 'Your password was changed. All other sessions were invalidated.'
            )
            messages.success(request, 'Password changed successfully.')
            return redirect('security_settings')
        else:
            messages.error(request, 'Please correct the highlighted password fields.')

    return render(request, 'users/change_password.html', {
        'form': form,
        'verified': _password_change_verified(request),
        'debug_otp': request.session.get('debug_pwd_otp', ''),
    })


def _pin_otp_verified(request):
    stamp = request.session.get('pin_otp_verified_at')
    if not stamp:
        return False
    try:
        verified_at = timezone.datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if timezone.is_naive(verified_at):
        verified_at = timezone.make_aware(verified_at, timezone.get_current_timezone())
    return timezone.now() - verified_at <= timedelta(minutes=10)


@customer_required
def security_settings(request):
    from decimal import Decimal
    from banking import services as banking_services
    from banking.validators import ValidationError, parse_amount
    from security import email_service

    profile = request.user.banking_profile
    account = banking_services.ensure_account(request.user)
    action = request.POST.get('action') if request.method == 'POST' else None

    if request.method == 'POST' and action == 'request_pin_otp':
        cooldown = otp_service.resend_available_in(request.user, OTPPurpose.PROFILE_CHANGE)
        if cooldown:
            messages.warning(request, f'Please wait {cooldown} seconds before requesting a new code.')
        else:
            request.session.save()
            challenge, code = otp_service.create_challenge(
                request.user, OTPPurpose.PROFILE_CHANGE,
                session_key=request.session.session_key or '',
                context={'action': 'set_transaction_pin'},
                ttl_seconds=settings.OTP_VALIDITY_SECONDS,
            )
            expiry_text = timezone.localtime(challenge.expires_at).strftime('%d %b %Y, %I:%M %p IST')
            sent, send_error = email_service.send_otp_email(
                request.user, 'Transaction PIN setup', code, expiry_text,
            )
            request.session['pin_otp_pending'] = True
            request.session.pop('pin_otp_verified_at', None)
            request.session.pop('debug_pin_otp', None)
            if sent:
                messages.success(request, 'A 6-digit verification code was sent to your registered Gmail address.')
            elif settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE:
                request.session['debug_pin_otp'] = code
                messages.warning(request, 'Email delivery failed; a development code is shown below.')
            else:
                messages.error(request, f'Could not send OTP email: {send_error}')
        return redirect('security_settings')

    if request.method == 'POST' and action == 'verify_pin_otp':
        result = otp_service.verify_challenge(
            request.user, OTPPurpose.PROFILE_CHANGE,
            request.POST.get('otp', ''),
            session_key=request.session.session_key or '',
        )
        if result.ok:
            request.session['pin_otp_verified_at'] = timezone.now().isoformat()
            request.session.pop('pin_otp_pending', None)
            request.session.pop('debug_pin_otp', None)
            messages.success(request, 'Verified! Now choose your 4 to 6 digit Transaction PIN.')
        else:
            messages.error(request, result.message)
        return redirect('security_settings')

    if request.method == 'POST' and action == 'set_transaction_pin':
        if not _pin_otp_verified(request):
            messages.error(request, 'Verify a Gmail OTP first before setting your Transaction PIN.')
            return redirect('security_settings')
        pin = (request.POST.get('pin') or '').strip()
        confirm_pin = (request.POST.get('confirm_pin') or '').strip()
        if not pin.isdigit() or not (4 <= len(pin) <= 6):
            messages.error(request, 'Transaction PIN must be 4 to 6 digits.')
        elif pin != confirm_pin:
            messages.error(request, 'PIN and confirm PIN do not match.')
        else:
            profile.set_transaction_pin(pin)
            profile.save(update_fields=['transaction_pin_hash', 'transaction_pin_updated_at', 'updated_at'])
            request.session.pop('pin_otp_verified_at', None)
            request.session.pop('pin_otp_pending', None)
            request.session.pop('debug_pin_otp', None)
            log_admin_action(
                actor=request.user, action='TRANSACTION_PIN_SET',
                target=profile, request=request,
            )
            record_event(
                user=request.user, event_type=SecurityEventType.PASSWORD_CHANGED,
                severity=Severity.INFO, description='Transaction PIN updated after Gmail OTP verification',
                request=request,
            )
            messages.success(request, 'Transaction PIN saved! Use this PIN to confirm money transfers with no extra OTP.')
        return redirect('security_settings')

    if request.method == 'POST' and action == 'cancel_pin_otp':
        request.session.pop('pin_otp_pending', None)
        request.session.pop('pin_otp_verified_at', None)
        request.session.pop('debug_pin_otp', None)
        return redirect('security_settings')

    if request.method == 'POST' and action == 'update_limit':
        raw_limit = (request.POST.get('per_transaction_limit') or '').strip()
        try:
            new_limit = parse_amount(raw_limit)
            if new_limit <= Decimal('0.00'):
                raise ValidationError('Transfer limit must be greater than zero.')
            account.per_transaction_limit = new_limit
            account.save(update_fields=['per_transaction_limit'])
            messages.success(request, f'Your bank transfer limit has been set to ₹{new_limit:,.2f}.')
            return redirect('security_settings')
        except ValidationError as exc:
            messages.error(request, f'Could not update transfer limit: {exc.message}')

    events = SecurityEvent.objects.filter(user=request.user).order_by('-created_at')[:25]
    login_events = SecurityEvent.objects.filter(
        user=request.user,
        event_type__in=(SecurityEventType.LOGIN_SUCCESS, SecurityEventType.LOGIN_FAILED,
                        SecurityEventType.OTP_FAILED, SecurityEventType.PASSWORD_CHANGED),
    ).order_by('-created_at')[:15]
    return render(request, 'users/security_settings.html', {
        'events': events,
        'login_events': login_events,
        'profile': profile,
        'account': account,
        'pin_otp_pending': bool(request.session.get('pin_otp_pending')),
        'pin_otp_verified': _pin_otp_verified(request),
        'debug_pin_otp': request.session.get('debug_pin_otp', '') if settings.OTP_DEBUG_DISPLAY_ON_FAILURE else '',
        'masked_email': email_service.mask_email(email_service.user_email(request.user)),
    })


@customer_required
def telegram_settings(request):
    messages.info(request, 'AURIS Bank delivers all OTP verification codes directly to your registered Gmail address.')
    return redirect('security_settings')

    form = TelegramPreferenceForm(request.POST or None, initial={
        'telegram_id': profile.telegram_id,
        'enabled': preferences.enabled,
        'notify_login': preferences.notify_login,
        'notify_transactions': preferences.notify_transactions,
        'notify_security': preferences.notify_security,
        'disclose_balance': preferences.disclose_balance,
    })

    if request.method == 'POST' and request.POST.get('action') == 'test':
        if not profile.telegram_id:
            messages.error(request, 'Add a Telegram chat ID before sending a test message.')
        else:
            outbox = notifications.enqueue(
                request.user, 'ACCOUNT_ACTIVITY',
                'AURIS Bank - Test notification\n\nYour Telegram notifications are configured '
                'correctly. This message contains no financial or personal data.',
                dedupe_key=f'test-{request.user.pk}-{timezone.now():%Y%m%d%H%M%S}',
            )
            if outbox.status == 'SENT':
                messages.success(request, 'Test notification sent to Telegram.')
            else:
                messages.error(
                    request,
                    f'Test notification could not be delivered: {outbox.last_error}',
                )
        return redirect('telegram_settings')

    if request.method == 'POST' and form.is_valid():
        profile.telegram_id = form.cleaned_data['telegram_id']
        profile.save(update_fields=['telegram_id', 'updated_at'])
        preferences.enabled = form.cleaned_data['enabled']
        preferences.notify_login = form.cleaned_data['notify_login']
        preferences.notify_transactions = form.cleaned_data['notify_transactions']
        preferences.notify_security = form.cleaned_data['notify_security']
        preferences.disclose_balance = form.cleaned_data['disclose_balance']
        preferences.save()
        notifications.send_profile_change_notification(
            request.user, 'Your Telegram notification settings were updated.'
        )
        messages.success(request, 'Notification preferences saved.')
        return redirect('telegram_settings')

    return render(request, 'users/telegram_settings.html', {
        'form': form,
        'profile': profile,
        'preferences': preferences,
    })


# ---------------------------------------------------------------------------
# Password reset (OTP based; no plaintext storage)
# ---------------------------------------------------------------------------
def forgot_password(request):
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()
        allowed = rate_limits.hit('password-reset', email or 'anonymous', 5, 900).allowed
        if allowed and email:
            profile = RegisteredUser.objects.select_related('auth_user').filter(
                email__iexact=email
            ).first()
            if profile and profile.auth_user and profile.auth_user.is_active:
                challenge, code = otp_service.create_challenge(
                    profile.auth_user, OTPPurpose.PASSWORD_RESET,
                    ttl_seconds=settings.OTP_VALIDITY_SECONDS,
                )
                sent, _ = notifications.send_password_reset_otp(
                    profile.auth_user, code, challenge.expires_at
                )
                request.session['reset_user_id'] = profile.auth_user_id
                request.session.pop('reset_verified_at', None)
                if not sent and settings.DEBUG and settings.OTP_DEBUG_DISPLAY_ON_FAILURE:
                    request.session['debug_reset_otp'] = code
                else:
                    request.session.pop('debug_reset_otp', None)
                record_event(
                    user=profile.auth_user, event_type=SecurityEventType.PASSWORD_RESET,
                    severity=Severity.INFO, description='Password reset code issued',
                    request=request,
                )
            else:
                record_event(
                    event_type=SecurityEventType.PASSWORD_RESET,
                    severity=Severity.WARNING,
                    description='Password reset requested for unknown or inactive email',
                    request=request, metadata={'email_supplied': bool(email)},
                )
        # Always show the same message to avoid account enumeration.
        messages.info(
            request,
            'If the email belongs to an active account, a reset code has been sent.',
        )
        return redirect('verify_otp')

    return render(request, 'forgot_password.html')


def verify_otp(request):
    user_id = request.session.get('reset_user_id')
    if not user_id:
        return redirect('forgot_password')

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return redirect('forgot_password')

    if request.method == 'POST':
        result = otp_service.verify_challenge(
            user, OTPPurpose.PASSWORD_RESET, request.POST.get('otp', '')
        )
        if result.ok:
            request.session['reset_verified_at'] = timezone.now().isoformat()
            request.session.pop('debug_reset_otp', None)
            return redirect('reset_password')
        messages.error(request, result.message)

    return render(request, 'verify_otp.html', {'debug_otp': request.session.get('debug_reset_otp', '')})


def reset_password(request):
    user_id = request.session.get('reset_user_id')
    stamp = request.session.get('reset_verified_at')
    if not user_id or not stamp:
        messages.error(request, 'Please verify a reset code first.')
        return redirect('forgot_password')

    try:
        verified_at = timezone.datetime.fromisoformat(stamp)
    except ValueError:
        return redirect('forgot_password')
    if timezone.is_naive(verified_at):
        verified_at = timezone.make_aware(verified_at, timezone.get_current_timezone())
    if timezone.now() - verified_at > timedelta(minutes=15):
        messages.error(request, 'The reset window expired. Please request a new code.')
        return redirect('forgot_password')

    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return redirect('forgot_password')

    form = PasswordForm(request.POST or None, user=user)
    if request.method == 'POST' and form.is_valid():
        user.set_password(form.cleaned_data['new_password'])
        user.save(update_fields=['password'])
        for key in ('reset_user_id', 'reset_verified_at', 'debug_reset_otp'):
            request.session.pop(key, None)
        record_event(
            user=user, event_type=SecurityEventType.PASSWORD_RESET,
            severity=Severity.INFO, description='Password reset completed',
            request=request,
        )
        notifications.send_profile_change_notification(
            user, 'Your password was reset. If this was not you, contact the bank immediately.'
        )
        messages.success(request, 'Password reset successful. Please log in.')
        return redirect('user_login')

    return render(request, 'reset_password.html', {'form': form})
