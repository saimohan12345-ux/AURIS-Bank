# AURIS Bank — Gmail OTP Implementation Guide

This document consolidates all code and configuration used to send OTP verification codes to **Gmail (SMTP)** instead of Telegram across every OTP flow in **AURIS Bank**:

- Customer login OTP
- Fund transfer OTP
- High-value two-step transfer OTPs (OTP 1 & OTP 2)
- Transaction dispute confirmation OTP
- Password change OTP
- Password reset OTP

---

## 1. Architecture / Flow

```mermaid
flowchart TD
    A["OTP Action (Login / Transfer / Dispute / Password)"] --> B["security.otp_service.create_challenge()"]
    B --> C["telegram_notifications.services._send_otp()"]
    C --> D{"Check settings.OTP_CHANNELS (default: ['email'])"}
    D -->|"'email' enabled"| E["security.email_service.send_otp_email()"]
    E --> F["Gmail SMTP (smtp.gmail.com:587 TLS)"]
    D -->|"'telegram' enabled"| G["Telegram Bot Outbox"]
    D -->|"'sms' enabled"| H["security.sms_service.send_otp_sms()"]
    F --> I["User's Gmail Inbox (Plain Text + HTML)"]
```

Non-OTP Telegram notifications (login alerts, transfer receipts, deposit approvals, loan decisions) remain available independently.

---

## 2. Environment Variables (`.env` / Vercel Production)

1. Enable **2-Step Verification** on the sender Gmail account.
2. Create a 16-character **App Password** under **Google Account → Security → App Passwords**.
3. Configure these variables (remove spaces from the App Password):

```env
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=your.email@gmail.com
EMAIL_HOST_PASSWORD=<16-char-gmail-app-password>
DEFAULT_FROM_EMAIL=your.email@gmail.com

# OTP channel control (comma-separated: email, telegram, sms)
OTP_CHANNELS=email

# Keep false in production/shared demos so OTPs are never shown on screen
OTP_DEBUG_DISPLAY_ON_FAILURE=false
```

To re-enable Telegram or SMS for OTPs later without code changes, set:

```env
OTP_CHANNELS=email,telegram
# or
OTP_CHANNELS=email,telegram,sms
```

---

## 3. Django Settings — `sai/settings.py`

```python
# --------------------------------------------------------------------------
# Email (password reset fallback).  DEV uses the console backend.
# --------------------------------------------------------------------------
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = env_int('EMAIL_PORT', 587)
EMAIL_USE_TLS = env_bool('EMAIL_USE_TLS', True)
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '').strip()
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '').strip()
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', EMAIL_HOST_USER or 'no-reply@auris.local')

if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# --------------------------------------------------------------------------
# OTP / authentication security
# --------------------------------------------------------------------------
OTP_VALIDITY_SECONDS = env_int('OTP_VALIDITY_SECONDS', 300)
OTP_MAX_ATTEMPTS = env_int('OTP_MAX_ATTEMPTS', 5)
OTP_RESEND_COOLDOWN_SECONDS = env_int('OTP_RESEND_COOLDOWN_SECONDS', 45)
OTP_MAX_RESENDS = env_int('OTP_MAX_RESENDS', 5)
OTP_HASH_ITERATIONS = env_int('OTP_HASH_ITERATIONS', 120000)

# Demo: show the OTP in the UI when delivery fails and DEBUG is on.
OTP_DEBUG_DISPLAY_ON_FAILURE = env_bool('OTP_DEBUG_DISPLAY_ON_FAILURE', True)

# Delivery channels used for OTP codes (comma-separated: email, telegram, sms).
# Defaults to email-only (Gmail SMTP) so OTPs never depend on Telegram.
OTP_CHANNELS = [c.strip().lower() for c in env_list('OTP_CHANNELS', 'email') if c.strip()]
```

---

## 4. Email OTP Service — `security/email_service.py`

```python
"""Email OTP delivery (free Gmail SMTP or any SMTP server) alongside Telegram & SMS.

Activates automatically when ``EMAIL_HOST_USER`` and ``EMAIL_HOST_PASSWORD``
are set in the environment (``sai.settings`` switches from console backend to
SMTP).  Every helper returns ``(ok: bool, error: str)`` and never raises into
banking or authentication code paths.
"""

from html import escape

from django.conf import settings
from django.core.mail import EmailMultiAlternatives


def is_configured():
    return bool(
        (getattr(settings, 'EMAIL_HOST_USER', '') or '').strip()
        and (getattr(settings, 'EMAIL_HOST_PASSWORD', '') or '').strip()
    )


def user_email(user):
    email = (getattr(user, 'email', '') or '').strip()
    if email and '@' in email:
        return email
    profile = getattr(user, 'banking_profile', None)
    profile_email = (getattr(profile, 'email', '') or '').strip() if profile else ''
    return profile_email if '@' in profile_email else ''


def mask_email(email):
    email = (email or '').strip()
    if '@' not in email:
        return ''
    local, domain = email.split('@', 1)
    if len(local) <= 2:
        return f'{local[:1]}•••@{domain}'
    return f'{local[:2]}•••@{domain}'


def _customer_name(user):
    profile = getattr(user, 'banking_profile', None)
    if profile and getattr(profile, 'name', ''):
        return profile.name
    return getattr(user, 'first_name', '') or getattr(user, 'username', 'Customer')


def _send_email(to_email, mail_subject, text_body, html_body):
    if not is_configured():
        return False, 'Email SMTP is not configured.'
    if not to_email:
        return False, 'No email address registered on this account.'
    try:
        from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', '') or settings.EMAIL_HOST_USER
        msg = EmailMultiAlternatives(mail_subject, text_body, from_email, [to_email])
        msg.attach_alternative(html_body, 'text/html')
        sent_count = msg.send(fail_silently=False)
        if sent_count:
            return True, ''
        return False, 'Email server did not accept the message.'
    except Exception as exc:
        return False, f'Email delivery error: {exc}'


def send_otp_email(user, subject, code, expiry_text, extra_lines=None):
    """Send a single 6-digit OTP email (plain text + branded HTML)."""
    to_email = user_email(user)
    if not to_email:
        return False, 'No email address registered on this account.'

    name = _customer_name(user)
    mail_subject = f'AURIS Bank — Your {subject} code'
    extra_text = ('\n'.join(line for line in (extra_lines or []) if line) + '\n\n') if extra_lines else ''
    extra_html = ''
    if extra_lines:
        rows = ''.join(
            f'<p style="margin:4px 0;color:#334155;font-size:14px;">{escape(line)}</p>'
            for line in extra_lines if line
        )
        extra_html = f'<div style="background:#f8fafc;border-radius:10px;padding:12px 16px;margin:16px 0;">{rows}</div>'

    text_body = (
        f'Hello {name},\n\n'
        f'Your AURIS Bank {subject} verification code is: {code}\n\n'
        f'{extra_text}'
        f'Valid until: {expiry_text}\n\n'
        'Never share this code with anyone. AURIS Bank staff will never ask for it.\n'
    )
    html_body = (
        '<div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;'
        'padding:24px;border:1px solid #e2e8f0;border-radius:14px;background:#ffffff;">'
        '<div style="font-size:12px;font-weight:700;letter-spacing:0.08em;color:#0f766e;'
        'text-transform:uppercase;">AURIS Bank · Security Verification</div>'
        f'<h2 style="margin:8px 0 12px;color:#0f172a;font-size:20px;">{escape(subject.title())}</h2>'
        f'<p style="margin:0 0 16px;color:#334155;font-size:14px;">Hello {escape(name)}, use this one-time code to continue:</p>'
        f'<div style="text-align:center;background:#f0fdfa;border:1px solid #99f6e4;border-radius:10px;'
        f'padding:16px;font-size:30px;font-weight:800;letter-spacing:0.25em;color:#0f766e;'
        f'font-family:ui-monospace,Consolas,monospace;">{escape(str(code))}</div>'
        f'{extra_html}'
        f'<p style="margin:16px 0 6px;color:#475569;font-size:13px;">Valid until: <strong>{escape(expiry_text)}</strong></p>'
        '<p style="margin:0;color:#64748b;font-size:12px;">Never share this code. AURIS Bank staff will never ask for it.</p>'
        '</div>'
    )
    return _send_email(to_email, mail_subject, text_body, html_body)


def send_huge_transaction_otp_email(user, amount_text, beneficiary_text, reference, code1, code2, expiry_text):
    """Send both OTPs for a high-value two-step transfer via email."""
    to_email = user_email(user)
    if not to_email:
        return False, 'No email address registered on this account.'

    name = _customer_name(user)
    mail_subject = f'AURIS Bank — Two-step verification for {amount_text} transfer'
    text_body = (
        f'Hello {name},\n\n'
        f'A high-value transfer of {amount_text} to {beneficiary_text} (Ref: {reference}) requires two-step verification.\n\n'
        f'OTP 1 (Primary Code): {code1}\n'
        f'OTP 2 (Security Code): {code2}\n\n'
        f'Valid until: {expiry_text}\n\n'
        'Never share these codes with anyone. If you did not initiate this transfer, secure your account immediately.\n'
    )
    html_body = (
        '<div style="font-family:Inter,Arial,sans-serif;max-width:480px;margin:0 auto;'
        'padding:24px;border:1px solid #fecaca;border-radius:14px;background:#ffffff;">'
        '<div style="font-size:12px;font-weight:700;letter-spacing:0.08em;color:#b91c1c;'
        'text-transform:uppercase;">AURIS Bank · Two-Step Transfer Alert</div>'
        f'<h2 style="margin:8px 0 12px;color:#0f172a;font-size:20px;">Verify {escape(amount_text)} transfer</h2>'
        f'<p style="margin:0 0 12px;color:#334155;font-size:14px;">Hello {escape(name)}, enter both codes to confirm your transfer to <strong>{escape(beneficiary_text)}</strong> (Ref: {escape(reference)}).</p>'
        f'<div style="background:#fef2f2;border:1px solid #fecaca;border-radius:10px;padding:14px;margin:14px 0;font-family:ui-monospace,Consolas,monospace;font-size:18px;font-weight:700;color:#991b1b;">'
        f'OTP 1: {escape(str(code1))}<br>OTP 2: {escape(str(code2))}</div>'
        f'<p style="margin:12px 0 6px;color:#475569;font-size:13px;">Valid until: <strong>{escape(expiry_text)}</strong></p>'
        '<p style="margin:0;color:#64748b;font-size:12px;">Never share these codes. If you did not start this transfer, do not confirm it.</p>'
        '</div>'
    )
    return _send_email(to_email, mail_subject, text_body, html_body)
```

---

## 5. OTP Channel Router — `telegram_notifications/services.py`

```python
def _send_email_otp(user, subject, code, expiry, extra_lines=None):
    """Best-effort Email OTP alongside Telegram & SMS. Never raises."""
    try:
        from security import email_service
        if not email_service.is_configured():
            return False, ''
        return email_service.send_otp_email(user, subject, code, _ist(expiry), extra_lines=extra_lines)
    except Exception as exc:
        return False, f'Email error: {exc}'


def _send_email_huge_otp(user, amount_text, beneficiary_text, reference, code1, code2, expiry):
    """Best-effort 2-step Email OTP alongside Telegram & SMS. Never raises."""
    try:
        from security import email_service
        if not email_service.is_configured():
            return False, ''
        return email_service.send_huge_transaction_otp_email(
            user, amount_text, beneficiary_text, reference, code1, code2, _ist(expiry)
        )
    except Exception as exc:
        return False, f'Email error: {exc}'


def _combine_delivery(*results):
    """Return ``(True, '')`` if any channel delivered the OTP."""
    if any(ok for ok, _ in results):
        return True, ''
    errors = [err for _, err in results if err]
    return False, ' | '.join(errors)


def _otp_channels():
    configured = getattr(settings, 'OTP_CHANNELS', None)
    if not configured:
        return {'email'}
    return {str(c).strip().lower() for c in configured if str(c).strip()}


def _send_otp(user, event_type, subject, code, expiry, dedupe, extra_lines=None):
    channels = _otp_channels()
    results = []
    if 'telegram' in channels:
        lines = [
            f'AURIS Bank - {subject}',
            '',
            f'Your verification code is: {code}',
            f'Valid until: {_ist(expiry)}',
            '',
            'Never share this code. Bank staff will never ask for it.',
        ]
        if extra_lines:
            lines[3:3] = extra_lines
        outbox = enqueue(user, event_type, '\n'.join(lines),
                         dedupe_key=f'{dedupe}-{_otp_digest(code)}')
        results.append((outbox.status == OutboxStatus.SENT, outbox.last_error or ''))
    if 'email' in channels:
        results.append(_send_email_otp(user, subject, code, expiry, extra_lines=extra_lines))
    if 'sms' in channels:
        results.append(_send_sms_otp(user, subject, code, expiry))
    if not results:
        return False, 'No OTP delivery channel is enabled.'
    return _combine_delivery(*results)
```

`send_huge_transaction_otp(...)` uses the same `channels = _otp_channels()` check:

```python
    channels = _otp_channels()
    results = []
    if 'telegram' in channels:
        outbox = enqueue(user, NotificationEvent.SECURITY_ALERT, '\n'.join(lines),
                         dedupe_key=f'huge-txn-{transaction.reference}-{_otp_digest(code1)}')
        results.append((outbox.status == OutboxStatus.SENT, outbox.last_error or ''))
    if 'email' in channels:
        results.append(_send_email_huge_otp(
            user,
            money(transaction.amount),
            f'{transaction.beneficiary_name} ({mask_account_number(transaction.beneficiary_account_number)})',
            transaction.reference,
            code1,
            code2,
            expires_at,
        ))
    if 'sms' in channels:
        results.append(_send_sms_huge_otp(user, money(transaction.amount), code1, code2, expires_at))
    if not results:
        return False, 'No OTP delivery channel is enabled.'
    return _combine_delivery(*results)
```

All OTP helper functions automatically inherit this routing:
- `send_login_otp(user, code, expires_at)`
- `send_transaction_otp(user, transaction, code, expires_at)`
- `send_huge_transaction_otp(user, transaction, limit, code1, code2, expires_at)`
- `send_dispute_otp(user, dispute, transaction, code, expires_at)`
- `send_password_change_otp(user, code, expires_at)`
- `send_password_reset_otp(user, code, expires_at)`

---

## 6. View Updates

### `users/views.py`

In `user_login`, `verify_login_otp`, and `change_password`:
- Status messages updated from Telegram to **registered email address**.
- `debug_login_otp` / `debug_pwd_otp` / `debug_reset_otp` are hidden whenever `OTP_DEBUG_DISPLAY_ON_FAILURE=False` or delivery succeeded.
- `forgot_password` no longer performs a duplicate manual `send_mail(...)` call because `send_password_reset_otp` handles email delivery directly.
- `verify_login_otp` passes `masked_email` to the template:

```python
from security import email_service
return render(request, 'verify_login_otp.html', {
    'msg': error,
    'debug_otp': request.session.get('debug_login_otp', '') if settings.OTP_DEBUG_DISPLAY_ON_FAILURE else '',
    'otp_sent': request.session.get('login_otp_sent', True),
    'otp_error': request.session.get('login_otp_error', ''),
    'masked_telegram': _profile(user).telegram_id[-4:] if _profile(user) else '',
    'masked_email': email_service.mask_email(email_service.user_email(user)),
})
```

### `banking/views.py`

Transfer preparation flash messages updated to tell the user to check their **email address / inbox** for single and two-step transfer OTPs.

---

## 7. Login OTP Template — `templates/verify_login_otp.html`

```html
{% extends 'auth_base.html' %}
{% block title %}Verify your login · AURIS Bank{% endblock %}
{% block aside_title %}Two steps. One trusted session.{% endblock %}
{% block aside_text %}Your password is never enough on its own. Enter the six-digit code we sent to your registered Gmail / email address to complete the login.{% endblock %}

{% block auth_content %}
  <span class="eyebrow">Step 2 of 2</span>
  <h1>Verify your login</h1>
  <p class="auth-card__lead">
    Enter the six-digit code sent to your registered email
    {% if masked_email %}(<strong>{{ masked_email }}</strong>){% endif %}.
    It expires in five minutes.
  </p>

  {% if msg %}
    <div class="alert-sai is-error mb-3"><i class="bi bi-exclamation-octagon"></i><div>{{ msg }}</div></div>
  {% endif %}

  {% if not otp_sent and not debug_otp %}
    <div class="alert-sai is-warning mb-3">
      <i class="bi bi-envelope-exclamation"></i>
      <div>
        <strong>Email OTP delivery failed:</strong> {{ otp_error|default:"Could not send the code to your email address." }}
        <div class="tiny mt-1">Please check your spam folder or verify email SMTP settings, then click <strong>Resend code</strong>.</div>
      </div>
    </div>
  {% endif %}

  {% if debug_otp %}
    <div class="alert-sai is-warning mb-3">
      <i class="bi bi-bug"></i>
      <div>
        <strong>Development OTP (email delivery failed):</strong>
        <span class="mono fw-bold ms-1">{{ debug_otp }}</span>
      </div>
    </div>
  {% endif %}

  <form method="post" novalidate>
    {% csrf_token %}
    <label class="form-label" for="otp">Verification code</label>
    <input class="form-control otp-input mb-3" id="otp" name="otp" type="password" inputmode="numeric"
           autocomplete="one-time-code" maxlength="6" pattern="\d{6}" placeholder="******"
           aria-label="Six digit verification code" required>
    <button type="submit" class="btn btn-sai">Verify and continue <i class="bi bi-shield-check ms-1"></i></button>
  </form>

  <div class="d-flex justify-content-between align-items-center mt-3">
    <form method="post" class="m-0">
      {% csrf_token %}
      <input type="hidden" name="resend" value="1">
      <button type="submit" class="btn btn-link p-0 tiny fw-semibold text-decoration-none">Resend code</button>
    </form>
    <a href="{% url 'user_login' %}" class="tiny text-decoration-none muted">Use a different account</a>
  </div>

  <div class="note mt-4">
    <i class="bi bi-info-circle me-1"></i>
    Never share this code. AURIS Bank staff will never ask for it.
  </div>
{% endblock %}
```

The matching templates `templates/user_login.html`, `templates/verify_otp.html`, `templates/users/transfer_otp.html`, and `templates/users/change_password.html` were also updated from Telegram wording to email/Gmail wording (and `transfer_otp.html` switched its icon to `bi-envelope-check`).

---

## 8. Verification

Verified locally with:
- Unit check confirming `OTP_CHANNELS=['email']` sends via Django email backend and **never** calls Telegram's `enqueue`.
- Full automated test suite: **`Ran 167 tests — OK`** (`System check identified no issues (0 silenced).`).
