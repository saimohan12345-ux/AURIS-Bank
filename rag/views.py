"""Banking doubt clarification center (text + voice)."""

import json

from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from security import rate_limits
from security.permissions import api_customer_required, customer_required
from voice_assistant import server_tts, speech_to_text
from voice_assistant.languages import (
    DEFAULT_LANG,
    GREETING,
    LANG_SESSION_KEY,
    bcp47,
    browser_stt_supported,
    language_choices,
    normalize_lang,
    ui_bundle,
)
from voice_assistant.memory import page_history

from .answer_service import SUGGESTED_QUESTIONS, answer_question
from .models import BankingConversation, KnowledgeDocument, KnowledgeIngestionJob
from .retrieval import knowledge_summary


def _body(request):
    if request.content_type == 'application/json' and request.body:
        try:
            return json.loads(request.body.decode('utf-8'))
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST


def _current_lang(request):
    return normalize_lang(request.session.get(LANG_SESSION_KEY, DEFAULT_LANG))


@customer_required
def doubt_center(request):
    lang = _current_lang(request)
    conversations = page_history(request.user)
    return render(request, 'users/doubt_center.html', {
        'conversations': conversations,
        'suggested_questions': SUGGESTED_QUESTIONS,
        'knowledge': knowledge_summary(),
        'documents': KnowledgeDocument.objects.filter(is_active=True).order_by('title'),
        'languages': language_choices(),
        'current_lang': lang,
        'current_bcp47': bcp47(lang),
        'browser_stt_supported': browser_stt_supported(lang),
        'server_stt_available': speech_to_text.engine_available(),
        'server_tts_available': server_tts.available(),
        'ui_strings': ui_bundle(lang),
        'greeting': GREETING[lang],
    })


@api_customer_required
@require_POST
def assistant_ask(request):
    limit = rate_limits.hit('assistant-ask', request.user.pk, 30, 60)
    if not limit.allowed:
        return JsonResponse({
            'ok': False, 'error': 'rate_limited',
            'message': 'Too many questions in a short time. Please wait a moment.',
        }, status=429)

    data = _body(request)
    question = (data.get('question') or '').strip()
    if not question:
        return JsonResponse({
            'ok': False, 'error': 'question_required',
            'message': 'Please ask a banking question.',
        }, status=400)
    if len(question) > 500:
        question = question[:500]

    lang = normalize_lang(data.get('lang') or _current_lang(request))
    if data.get('lang'):
        request.session[LANG_SESSION_KEY] = lang

    # A request about one of the customer's own transactions is an action, not
    # a knowledge question: the assistant handles it in the chat (dispute
    # reports, transaction look-ups) and never invents an answer.
    action = _maybe_handle_action(request, question, lang)
    if action is not None:
        return JsonResponse(action)

    result = answer_question(request.user, question, lang=lang)
    return JsonResponse({
        'ok': True,
        'answer': result['answer'],
        'speech': result['speech'],
        'sources': result['sources'],
        'grounded': result['grounded'],
        'question': result['question'],
        'lang': result.get('lang', lang),
    })


ACTION_INTENTS = ('REPORT_DISPUTE', 'CHECK_DISPUTES', 'GET_TRANSACTION_STATUS')


def _maybe_handle_action(request, question, lang):
    """Route a transaction request to the assistant, or return ``None``."""
    from voice_assistant import conversation_service, intent_classifier

    parsed = intent_classifier.classify(question)
    if parsed.intent not in ACTION_INTENTS:
        return None
    result = conversation_service.handle_command(request, question)
    return {
        'ok': result.get('ok', True),
        'answer': result.get('message', ''),
        'speech': result.get('speech', ''),
        'sources': result.get('sources', []),
        'grounded': False,
        'question': question,
        'lang': result.get('lang', lang),
        'intent': result.get('intent', ''),
        'requires_otp': result.get('requires_otp', False),
        'options': result.get('options', []),
        'action_url': result.get('action_url', ''),
        'data': result.get('data', {}),
        'is_action': True,
    }


@api_customer_required
@require_GET
def assistant_sources(request):
    documents = KnowledgeDocument.objects.filter(is_active=True).order_by('title')
    payload = []
    for document in documents:
        current = document.versions.filter(is_current=True).first()
        payload.append({
            'title': document.title,
            'type': document.get_doc_type_display(),
            'source': document.source,
            'version': current.version if current else '',
            'effective_date': (current.effective_date.isoformat()
                               if current and current.effective_date else None),
            'chunks': current.chunks.count() if current else 0,
        })
    return JsonResponse({'ok': True, 'documents': payload})


@api_customer_required
@require_GET
def assistant_history(request):
    conversations = BankingConversation.objects.filter(
        user=request.user
    ).prefetch_related('sources').order_by('-created_at')[:20]
    return JsonResponse({'ok': True, 'conversations': [
        {
            'question': conversation.question,
            'answer': conversation.answer,
            'grounded': conversation.answered_from_knowledge,
            'created_at': conversation.created_at.isoformat(),
            'sources': [
                {'title': source.document_title, 'version': source.document_version,
                 'passage': source.passage, 'score': source.score}
                for source in conversation.sources.all()
            ],
        }
        for conversation in conversations
    ]})
