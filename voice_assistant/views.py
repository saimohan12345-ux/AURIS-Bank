"""Voice banking page and JSON endpoints."""

import json

from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from banking import services as banking_services
from security import rate_limits
from security.permissions import api_customer_required, customer_required

from . import conversation_service, memory, server_tts, speech_to_text
from .languages import (
    DEFAULT_LANG,
    GREETING,
    LANG_SESSION_KEY,
    STATUS_LABELS,
    SUGGESTIONS,
    bcp47,
    browser_stt_supported,
    language_choices,
    normalize_lang,
    ui_bundle,
)
from .text_to_speech import browser_tts_available_documentation, prepare_speech

VOICE_LANG_KEY = LANG_SESSION_KEY


def _body(request):
    if request.content_type == 'application/json' and request.body:
        try:
            return json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST


def _too_many_requests(message='Too many assistant requests. Please wait a moment.'):
    return JsonResponse({'ok': False, 'error': 'rate_limited', 'message': message}, status=429)


def _current_lang(request):
    return normalize_lang(request.session.get(VOICE_LANG_KEY, DEFAULT_LANG))


def _ui_strings(lang):
    return ui_bundle(lang)


def _safe_next(value, fallback='voice_banking'):
    """Only allow a relative path so the language switch cannot be abused."""
    value = (value or '').strip()
    if value.startswith('/') and not value.startswith('//'):
        return value
    return fallback


def _group_conversations(conversations):
    """Group conversations by local day so each day/topic shows as a collapsible dropdown."""
    from collections import OrderedDict
    from django.utils import timezone

    today = timezone.localdate()
    groups = OrderedDict()
    for conv in conversations:
        day = timezone.localtime(conv.created_at).date()
        if day not in groups:
            if day == today:
                label = f'Today · {day.strftime("%d %b %Y")}'
            elif (today - day).days == 1:
                label = f'Yesterday · {day.strftime("%d %b %Y")}'
            else:
                label = day.strftime('%d %b %Y')
            preview = (conv.question or conv.intent or 'Conversation').strip()
            if len(preview) > 58:
                preview = preview[:55].rstrip() + '…'
            groups[day] = {
                'date': day,
                'label': label,
                'is_today': day == today,
                'preview': preview,
                'intent_label': (conv.intent or 'Chat').replace('_', ' ').title(),
                'items': [],
            }
        groups[day]['items'].append(conv)
    result = []
    for g in groups.values():
        g['count'] = len(g['items'])
        result.append(g)
    return result


@customer_required
def voice_banking(request):
    account = banking_services.ensure_account(request.user)
    lang = _current_lang(request)
    conversations = memory.page_history(request.user, limit=40)
    return render(request, 'users/voice_banking.html', {
        'account': account,
        'available_balance': banking_services.get_available_balance(request.user, account),
        'beneficiaries': request.user.beneficiaries.filter(is_active=True),
        'tts_note': browser_tts_available_documentation(),
        'server_stt_available': speech_to_text.engine_available(),
        'server_tts_available': server_tts.available(),
        'suggestions': SUGGESTIONS[lang],
        'greeting': GREETING[lang],
        'status_labels': STATUS_LABELS[lang],
        'languages': language_choices(),
        'current_lang': lang,
        'current_bcp47': bcp47(lang),
        'browser_stt_supported': browser_stt_supported(lang),
        'ui_strings': _ui_strings(lang),
        'conversations': conversations,
        'conversation_groups': _group_conversations(conversations),
    })


@customer_required
def voice_language(request):
    """Remember the assistant language for this session and return to the page or JSON."""
    if request.method == 'POST':
        data = _body(request)
        lang = normalize_lang(data.get('lang') or request.POST.get('lang'))
    else:
        lang = normalize_lang(request.GET.get('lang'))
    request.session[VOICE_LANG_KEY] = lang

    is_ajax = (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or request.content_type == 'application/json'
        or request.GET.get('format') == 'json'
    )
    if is_ajax:
        return JsonResponse({
            'ok': True,
            'lang': lang,
            'bcp47': bcp47(lang),
            'browser_stt_supported': browser_stt_supported(lang),
            'status_labels': STATUS_LABELS[lang],
            'suggestions': SUGGESTIONS[lang],
            'greeting': GREETING[lang],
            'ui_strings': _ui_strings(lang),
        })
    return redirect(_safe_next(request.GET.get('next'), 'voice_banking'))


@api_customer_required
@require_POST
def voice_command(request):
    limit = rate_limits.hit('voice-command', request.user.pk, 60, 60)
    if not limit.allowed:
        return _too_many_requests()

    data = _body(request)
    text = (data.get('text') or '').strip()
    if not text:
        return JsonResponse({
            'ok': False, 'error': 'empty_text',
            'message': 'No speech was recognised. Please try again.',
        }, status=400)
    if len(text) > 500:
        text = text[:500]

    requested_lang = data.get('lang')
    if requested_lang:
        request.session[VOICE_LANG_KEY] = normalize_lang(requested_lang)

    result = conversation_service.handle_command(request, text)
    return JsonResponse(result)


@api_customer_required
@require_POST
def voice_confirm(request):
    limit = rate_limits.hit('voice-otp', request.user.pk, 10, 300)
    if not limit.allowed:
        return _too_many_requests('Too many verification attempts. Please wait before trying again.')

    data = _body(request)
    otp = (data.get('otp') or '').strip()
    otp2 = (data.get('otp2') or '').strip()
    if not otp:
        return JsonResponse({
            'ok': False, 'error': 'otp_required',
            'message': 'Please provide the six digit verification code.',
        }, status=400)

    result = conversation_service.confirm_otp(request, otp, otp2=otp2 or None)
    return JsonResponse(result, status=200 if result['ok'] else 409)


@api_customer_required
@require_POST
def voice_clarify(request):
    data = _body(request)
    beneficiary_id = data.get('beneficiary_id')
    if not beneficiary_id:
        return JsonResponse({
            'ok': False, 'error': 'beneficiary_required',
            'message': 'Choose one of the listed beneficiaries.',
        }, status=400)
    result = conversation_service.clarify_beneficiary(request, beneficiary_id)
    return JsonResponse(result, status=200 if result['ok'] else 409)


@api_customer_required
@require_POST
def voice_dispute_confirm(request):
    """Confirm a transaction dispute with the code sent to Telegram."""
    limit = rate_limits.hit('voice-dispute-otp', request.user.pk, 10, 300)
    if not limit.allowed:
        return _too_many_requests('Too many verification attempts. Please wait before trying again.')

    data = _body(request)
    otp = (data.get('otp') or '').strip()
    if not otp:
        return JsonResponse({
            'ok': False, 'error': 'otp_required',
            'message': 'Please provide the six digit verification code.',
        }, status=400)

    result = conversation_service.confirm_dispute_code(request, otp)
    return JsonResponse(result, status=200 if result.get('ok') else 409)


@api_customer_required
@require_POST
def voice_transcribe(request):
    upload = request.FILES.get('audio')
    if not upload:
        return JsonResponse({
            'ok': False, 'error': 'audio_required',
            'message': 'No audio file was uploaded.',
        }, status=400)
    if upload.size > 15 * 1024 * 1024:
        return JsonResponse({
            'ok': False, 'error': 'audio_too_large',
            'message': 'Audio must be smaller than 15 MB.',
        }, status=400)

    lang = normalize_lang(request.POST.get('lang') or _current_lang(request))
    text, error = speech_to_text.transcribe(upload, lang=lang)
    if error and not text:
        return JsonResponse({
            'ok': False, 'error': 'stt_unavailable',
            'message': error,
            'browser_fallback': True,
        }, status=503)
    return JsonResponse({
        'ok': True, 'text': text, 'lang': lang,
        'speech_ready': prepare_speech(text, lang),
    })


@api_customer_required
@require_POST
def voice_speak(request):
    """Render the reply as audio (used when the device has no system voice)."""
    limit = rate_limits.hit('voice-speak', request.user.pk, 60, 60)
    if not limit.allowed:
        return _too_many_requests('Too many spoken replies. Please wait a moment.')

    data = _body(request)
    text = (data.get('text') or '').strip()
    if not text:
        return JsonResponse({'ok': False, 'error': 'text_required',
                             'message': 'Nothing to speak.'}, status=400)
    lang = normalize_lang(data.get('lang') or _current_lang(request))
    audio, error = server_tts.synthesize(text, lang=lang)
    if error:
        return JsonResponse({
            'ok': False, 'error': 'tts_unavailable',
            'message': error,
            'browser_fallback': True,
        }, status=503)
    content_type = 'audio/wav' if audio.startswith(b'RIFF') else 'audio/mpeg'
    response = HttpResponse(audio, content_type=content_type)
    response['Content-Length'] = len(audio)
    response['X-Speech-Language'] = lang
    return response


@api_customer_required
@require_GET
def voice_status(request):
    state = request.session.get(conversation_service.STATE_KEY) or {}
    return JsonResponse({
        'ok': True,
        'awaiting': state.get('awaiting', ''),
        'reference': state.get('reference', ''),
        'server_stt_available': speech_to_text.engine_available(),
        'server_tts_available': server_tts.available(),
        'lang': _current_lang(request),
    })
