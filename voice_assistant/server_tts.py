"""Server-side text-to-speech.

The browser speaks with ``window.speechSynthesis`` whenever the device has a
voice for the language.  Most Windows machines have no Telugu system voice, so
the server renders the reply with a neural voice instead:

* ``edge-tts``  - Microsoft neural voices (te-IN-SwaraNeural, hi-IN-SwaraNeural,
  en-IN-NeerjaNeural).  Needs an internet connection.
* ``gTTS``      - Google Translate voice as a fallback.

Nothing here ever touches account data: the endpoint only turns a short
string into audio.
"""

import asyncio
import io
import os
import tempfile

from django.conf import settings

from .languages import normalize_lang

VOICES = {
    'en': 'en-IN-NeerjaNeural',
    'hi': 'hi-IN-SwaraNeural',
    'te': 'te-IN-SwaraNeural',
}

GTTS_LANGUAGES = {'en': 'en', 'hi': 'hi', 'te': 'te'}


def engine():
    """Return the configured backend that is actually usable."""
    configured = (settings.TTS_ENGINE or 'edge').strip().lower()
    if configured in ('', 'none', 'off'):
        return ''
    if configured in ('pyttsx', 'pyttsx3'):
        try:
            import pyttsx3  # noqa: F401
            return 'pyttsx3'
        except Exception:
            pass
    try:
        import edge_tts  # noqa: F401

        if configured in ('edge', 'auto'):
            return 'edge'
    except Exception:
        pass
    try:
        import gtts  # noqa: F401

        if configured in ('edge', 'gtts', 'auto'):
            return 'gtts'
    except Exception:
        pass
    try:
        import pyttsx3  # noqa: F401
        return 'pyttsx3'
    except Exception:
        pass
    return ''


def backends(lang='en'):
    """Ordered list of engines to try: the configured one first, then the others."""
    primary = engine()
    if not primary:
        return []
    # Windows SAPI5 / pyttsx3 has no Telugu voice; prioritize neural edge / gtts for Telugu
    if normalize_lang(lang) == 'te':
        order = ['edge', 'gtts', 'pyttsx3']
    elif primary in ['edge', 'gtts', 'pyttsx3']:
        order = [primary] + [e for e in ['edge', 'gtts', 'pyttsx3'] if e != primary]
    else:
        order = ['edge', 'gtts', 'pyttsx3']
    available = []
    for name in order:
        try:
            if name == 'edge':
                import edge_tts  # noqa: F401
            elif name == 'gtts':
                import gtts  # noqa: F401
            elif name == 'pyttsx3':
                import pyttsx3  # noqa: F401
        except Exception:
            continue
        available.append(name)
    return available


def available():
    return bool(backends())


def voice_for(lang='en'):
    return VOICES.get(normalize_lang(lang), VOICES['en'])


def _edge_audio(text, voice):
    import edge_tts

    async def _run():
        communicator = edge_tts.Communicate(text, voice)
        buffer = io.BytesIO()
        async for chunk in communicator.stream():
            if chunk.get('type') == 'audio' and chunk.get('data'):
                buffer.write(chunk['data'])
        return buffer.getvalue()

    return asyncio.run(_run())


def _gtts_audio(text, lang):
    from gtts import gTTS

    handle, path = tempfile.mkstemp(suffix='.mp3')
    os.close(handle)
    try:
        speech = gTTS(text=text, lang=GTTS_LANGUAGES.get(normalize_lang(lang), 'en'))
        with open(path, 'wb') as destination:
            if hasattr(speech, 'write_to_fp'):
                speech.write_to_fp(destination)
            else:                       # older gTTS releases
                speech.save_to_file(path)
        with open(path, 'rb') as source:
            return source.read()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _pyttsx_audio(text, lang='en'):
    import pyttsx3

    handle, path = tempfile.mkstemp(suffix='.wav')
    os.close(handle)
    try:
        py_engine = pyttsx3.init()
        py_engine.save_to_file(text, path)
        py_engine.runAndWait()
        with open(path, 'rb') as source:
            return source.read()
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def synthesize(text, lang='en'):
    """Return ``(audio_bytes, error)``.  Never raises for a normal gap."""
    text = (text or '').strip()
    if not text:
        return b'', 'Nothing to speak.'
    engines = backends(lang=lang)
    if not engines:
        return b'', ('Server-side speech is not configured '
                     '(set TTS_ENGINE=edge, gtts, or pyttsx).')
    if len(text) > 2000:
        text = text[:2000]
    errors = []
    for name in engines:
        try:
            if name == 'edge':
                audio = _edge_audio(text, voice_for(lang))
            elif name == 'gtts':
                audio = _gtts_audio(text, lang)
            elif name == 'pyttsx3':
                audio = _pyttsx_audio(text, lang)
        except Exception as exc:
            errors.append(f'{name}: {exc}')
            continue
        if audio:
            return audio, ''
        errors.append(f'{name}: no audio')
    return b'', ('Speech synthesis failed. ' + ' | '.join(errors))


def describe():
    """Human readable status used by the UI."""
    engines = backends('en')
    if not engines:
        return ('Server voice is off. The browser voice is used when the device has one.')
    return 'Server voice: ' + ', '.join(engines) + '.'
