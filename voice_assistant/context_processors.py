"""Template context for the assistant language (page ``lang`` attribute)."""

from .languages import DEFAULT_LANG, LANG_SESSION_KEY, bcp47, normalize_lang


def assistant_language(request):
    session = getattr(request, 'session', None)
    lang = normalize_lang(session.get(LANG_SESSION_KEY, DEFAULT_LANG) if session else DEFAULT_LANG)
    return {
        'assistant_lang': lang,
        'assistant_bcp47': bcp47(lang),
    }
