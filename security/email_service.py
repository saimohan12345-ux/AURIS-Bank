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
