"""Thin Telegram Bot API client.

The token is read from the environment first, then from the administrator
configured ``users.TelegramConfig`` row.  Tokens are never logged; error texts
are scrubbed before they are stored.
"""

from dataclasses import dataclass

import requests
from django.conf import settings


@dataclass
class DeliveryResult:
    ok: bool
    error: str = ''
    permanent: bool = False


def get_bot_token():
    token = (settings.TELEGRAM_BOT_TOKEN or '').strip()
    if token:
        return token
    try:
        from users.models import TelegramConfig

        config = TelegramConfig.objects.first()
        return (config.api_key or '').strip() if config else ''
    except Exception:
        return ''


def _scrub(text, token):
    text = str(text or '')
    if token:
        text = text.replace(token, '***')
    return text[:255]


def send_message(chat_id, text):
    """Send one plain-text message.  Never raises."""
    token = get_bot_token()
    if not token:
        return DeliveryResult(
            False, 'Telegram bot token is not configured (set TELEGRAM_BOT_TOKEN).'
        )
    if not str(chat_id or '').strip():
        return DeliveryResult(False, 'No Telegram chat id is linked to this account.', True)

    url = f'{settings.TELEGRAM_API_BASE}/bot{token}/sendMessage'
    try:
        response = requests.post(
            url,
            json={
                'chat_id': str(chat_id).strip(),
                'text': text[:4000],
                'disable_web_page_preview': True,
            },
            timeout=settings.TELEGRAM_TIMEOUT,
        )
    except requests.RequestException as exc:
        return DeliveryResult(False, _scrub(f'Network error: {exc}', token))

    try:
        data = response.json()
    except ValueError:
        return DeliveryResult(False, f'Telegram returned HTTP {response.status_code}.')

    if data.get('ok'):
        return DeliveryResult(True)

    description = data.get('description') or f'Telegram error (HTTP {response.status_code})'
    lowered = description.lower()
    permanent = any(
        marker in lowered
        for marker in ('chat not found', 'bot was blocked', 'user is deactivated',
                       'chat_id is empty', 'forbidden')
    )
    return DeliveryResult(False, _scrub(description, token), permanent)
