"""Optional OpenAI-compatible LLM client.

Used only to phrase a grounded answer from retrieved passages.  When no
provider is configured the answer service falls back to an extractive answer,
so the assistant is fully functional offline.
"""

import requests
from django.conf import settings

PROVIDER_URLS = {
    'openai': 'https://api.openai.com/v1',
    'nvidia': 'https://integrate.api.nvidia.com/v1',
    'groq': 'https://api.groq.com/openai/v1',
    'openrouter': 'https://openrouter.ai/api/v1',
}


def _db_key():
    try:
        from users.models import AIConfig

        config = AIConfig.objects.first()
        return (config.nvidia_api_key or '').strip() if config else ''
    except Exception:
        return ''


def _api_key():
    if settings.LLM_API_KEY:
        return settings.LLM_API_KEY
    if settings.LLM_PROVIDER in ('nvidia', ''):
        return _db_key()
    return ''


def _provider():
    if settings.LLM_PROVIDER:
        return settings.LLM_PROVIDER
    return 'nvidia' if _db_key() else ''


def is_configured():
    provider = _provider()
    return bool(provider and _api_key() and
                (settings.LLM_BASE_URL or provider in PROVIDER_URLS))


def chat(messages, max_tokens=None, temperature=0.2):
    """Return ``(text, error)``.  Provider failures never raise."""
    if not is_configured():
        return '', 'LLM provider is not configured.'
    base = (settings.LLM_BASE_URL or PROVIDER_URLS.get(_provider(), '')).rstrip('/')
    if not base:
        return '', 'No LLM base URL configured for this provider.'
    model = settings.LLM_MODEL or 'nvidia/nemotron-3-super-120b-a12b'
    requested_tokens = max_tokens or settings.LLM_MAX_TOKENS

    def _post(tokens):
        return requests.post(
            f'{base}/chat/completions',
            headers={
                'Authorization': f'Bearer {_api_key()}',
                'Content-Type': 'application/json',
            },
            json={
                'model': model,
                'messages': messages,
                'temperature': temperature,
                'max_tokens': tokens,
            },
            timeout=settings.LLM_TIMEOUT,
        )

    import time as _time

    response = None
    data = None
    for attempt in range(3):
        try:
            response = _post(requested_tokens)
            data = response.json()
        except requests.RequestException as exc:
            return '', f'LLM request failed: {exc}'
        except ValueError:
            return '', 'LLM returned an unreadable response.'
        if response.status_code != 503:
            break
        if attempt < 2:
            _time.sleep(2 * (attempt + 1))

    if response.status_code >= 400:
        detail = data.get('error', {}) if isinstance(data, dict) else {}
        if isinstance(detail, dict):
            message = detail.get('message') or detail.get('detail') or ''
        else:
            message = str(detail)
        if not message and isinstance(data, dict):
            message = data.get('detail') or data.get('title') or ''
        return '', f'LLM error (HTTP {response.status_code}): {message or "unknown"}'

    try:
        choice = data['choices'][0]
        message = choice['message']
        content = (message.get('content') or '').strip()
    except (KeyError, IndexError, TypeError):
        return '', 'LLM response did not contain an answer.'

    # Reasoning models can spend the whole token budget on their hidden
    # reasoning and return an empty answer — retry with a larger budget.
    if not content and message.get('reasoning_content') and choice.get('finish_reason') == 'length':
        try:
            response = _post(max(requested_tokens * 4, 512))
            data = response.json()
            content = ((data['choices'][0]['message'].get('content') or '').strip())
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            pass

    if not content:
        return '', 'LLM response did not contain an answer.'
    return content, ''
