"""Pluggable SMS OTP delivery (runs alongside Telegram notifications).

Supported providers (configured via environment variables):
  * ``twilio``   — Twilio Messages API (global + India)
  * ``fast2sms`` — Fast2SMS Quick/OTP API (India)
  * ``webhook``  — Generic HTTP POST JSON webhook (custom SMS gateway)
  * ```` / ``none`` — Disabled (default; returns ``(False, ...)`` gracefully)

Every provider uses ``requests`` (no extra SDK required) and never raises into
banking or authentication code paths.
"""

import re

import requests
from django.conf import settings


def is_configured():
    provider = (getattr(settings, 'SMS_PROVIDER', '') or '').strip().lower()
    if provider == 'twilio':
        return bool(
            getattr(settings, 'TWILIO_ACCOUNT_SID', '')
            and getattr(settings, 'TWILIO_AUTH_TOKEN', '')
            and getattr(settings, 'TWILIO_FROM_NUMBER', '')
        )
    if provider == 'fast2sms':
        return bool(getattr(settings, 'FAST2SMS_API_KEY', ''))
    if provider == 'webhook':
        return bool(getattr(settings, 'SMS_WEBHOOK_URL', ''))
    return False


def normalize_mobile(raw_mobile, *, e164=True):
    """Clean a stored phone number for SMS delivery."""
    raw = (raw_mobile or '').strip()
    digits = re.sub(r'\D', '', raw)
    if not digits:
        return ''
    cc = re.sub(r'\D', '', getattr(settings, 'SMS_DEFAULT_COUNTRY_CODE', '+91') or '91')
    if e164:
        if raw.startswith('+'):
            return f'+{digits}'
        if len(digits) == 10:
            return f'+{cc}{digits}'
        return f'+{digits}'
    # 10-digit local format (e.g. Fast2SMS for India)
    if len(digits) == 12 and digits.startswith('91'):
        return digits[2:]
    return digits[-10:] if len(digits) >= 10 else digits


def _user_mobile(user):
    profile = getattr(user, 'banking_profile', None)
    return (profile.mobile or '').strip() if profile else ''


def send_sms(mobile, message):
    """Send a plain-text SMS using the configured provider.

    Returns ``(ok: bool, error: str)``. Never raises.
    """
    provider = (getattr(settings, 'SMS_PROVIDER', '') or '').strip().lower()
    if not provider or provider == 'none':
        return False, 'SMS provider is not configured.'
    if not is_configured():
        return False, f'SMS provider "{provider}" is missing required credentials.'

    raw_mobile = (mobile or '').strip()
    if not raw_mobile:
        return False, 'No mobile number registered on this account.'

    timeout = getattr(settings, 'SMS_TIMEOUT', 10)
    try:
        if provider == 'twilio':
            to_number = normalize_mobile(raw_mobile, e164=True)
            sid = settings.TWILIO_ACCOUNT_SID
            resp = requests.post(
                f'https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json',
                auth=(sid, settings.TWILIO_AUTH_TOKEN),
                data={
                    'From': settings.TWILIO_FROM_NUMBER,
                    'To': to_number,
                    'Body': message[:1500],
                },
                timeout=timeout,
            )
            if 200 <= resp.status_code < 300:
                return True, ''
            try:
                err = resp.json().get('message') or resp.text
            except ValueError:
                err = resp.text
            return False, f'Twilio error ({resp.status_code}): {str(err)[:180]}'

        if provider == 'fast2sms':
            number = normalize_mobile(raw_mobile, e164=False)
            if len(number) != 10:
                return False, 'Fast2SMS requires a 10-digit Indian mobile number.'
            resp = requests.post(
                'https://www.fast2sms.com/dev/bulkV2',
                headers={
                    'authorization': settings.FAST2SMS_API_KEY,
                    'Content-Type': 'application/json',
                },
                json={
                    'route': 'q',
                    'message': message[:500],
                    'language': 'english',
                    'flash': 0,
                    'numbers': number,
                },
                timeout=timeout,
            )
            try:
                body = resp.json()
            except ValueError:
                body = {}
            if resp.ok and body.get('return') is True:
                return True, ''
            err = body.get('message') or resp.text
            return False, f'Fast2SMS error ({resp.status_code}): {str(err)[:180]}'

        if provider == 'webhook':
            to_number = normalize_mobile(raw_mobile, e164=True)
            headers = {'Content-Type': 'application/json'}
            api_key = getattr(settings, 'SMS_WEBHOOK_API_KEY', '')
            if api_key:
                headers['Authorization'] = f'Bearer {api_key}'
            resp = requests.post(
                settings.SMS_WEBHOOK_URL,
                headers=headers,
                json={'to': to_number, 'message': message[:1500]},
                timeout=timeout,
            )
            if 200 <= resp.status_code < 300:
                return True, ''
            return False, f'SMS webhook error ({resp.status_code}): {resp.text[:180]}'

        return False, f'Unknown SMS provider: {provider}'
    except Exception as exc:
        return False, f'SMS delivery error: {exc}'


def send_otp_sms(user, subject, code, expiry_text):
    """Send a concise OTP SMS to the user's registered mobile number."""
    mobile = _user_mobile(user)
    if not mobile:
        return False, 'No mobile number registered on this account.'
    text = (
        f'AURIS Bank: Your {subject} OTP is {code}. '
        f'Valid until {expiry_text}. Do not share this code with anyone.'
    )
    return send_sms(mobile, text)


def send_huge_transaction_otp_sms(user, amount_text, code1, code2, expiry_text):
    """Send both OTPs for a high-value two-step transfer via SMS."""
    mobile = _user_mobile(user)
    if not mobile:
        return False, 'No mobile number registered on this account.'
    text = (
        f'AURIS Bank Alert: Transfer {amount_text} requires 2-step OTP. '
        f'OTP1: {code1}, OTP2: {code2}. Valid until {expiry_text}. Do not share.'
    )
    return send_sms(mobile, text)
