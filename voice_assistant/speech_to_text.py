"""Optional server-side speech-to-text.

The browser Web Speech API is the default engine and needs no server work for
English and Hindi.  Chrome does not ship a Telugu recogniser, so Telugu speech
is captured with MediaRecorder and transcribed here instead.

When ``STT_ENGINE=whisper`` and a Whisper runtime is installed, an uploaded
audio clip can be transcribed here.  The capability is reported honestly: if
it is not installed, callers get a clear error rather than a fabricated
transcript.

Backends, in order of preference:
* ``faster-whisper`` - CPU friendly, decodes webm/opus without ffmpeg;
* ``openai-whisper`` - needs ffmpeg on the PATH.
"""

import os
import tempfile

from django.conf import settings

from .languages import normalize_lang

_MODEL = None
_BACKEND = None

# Whisper language hints (ISO-639-1).
WHISPER_LANGUAGES = {'en': 'en', 'hi': 'hi', 'te': 'te'}


class SpeechToTextUnavailable(Exception):
    pass


def _detect_backend():
    """Return 'faster', 'openai' or None."""
    global _BACKEND
    if _BACKEND is not None:
        return _BACKEND or None
    try:
        import faster_whisper  # noqa: F401

        _BACKEND = 'faster'
    except Exception:
        try:
            import whisper  # noqa: F401

            _BACKEND = 'openai'
        except Exception:
            _BACKEND = ''
    return _BACKEND or None


def engine_available():
    if settings.STT_ENGINE != 'whisper':
        return False
    return _detect_backend() is not None


def _get_model():
    global _MODEL
    if _MODEL is None:
        backend = _detect_backend()
        model_name = settings.WHISPER_MODEL or 'base'
        if backend == 'faster':
            from faster_whisper import WhisperModel

            _MODEL = WhisperModel(model_name, device='cpu', compute_type='int8')
        elif backend == 'openai':
            import whisper

            _MODEL = whisper.load_model(model_name)
        else:
            raise SpeechToTextUnavailable('No Whisper runtime is installed.')
    return _MODEL


def _transcribe_faster(path, language):
    model = _get_model()
    initial_prompt = (
        'AURIS Bank. రవికి 500 రూపాయలు పంపు. బ్యాలెన్స్, బదిలీ, చెల్లింపు, పేమెంట్, ఖాతా.'
        if language == 'te' else (
            'AURIS Bank. रवि को 500 रुपये भेजो. बैलेंस, ट्रांसफर, भुगतान, खाता.'
            if language == 'hi' else None
        )
    )
    segments, _info = model.transcribe(
        path,
        language=language,
        initial_prompt=initial_prompt,
        beam_size=5,
        vad_filter=False,
    )
    return ' '.join(segment.text for segment in segments).strip()


def _transcribe_openai(path, language):
    model = _get_model()
    initial_prompt = (
        'AURIS Bank. రవికి 500 రూపాయలు పంపు. బ్యాలెన్స్, బదిలీ, చెల్లింపు, పేమెంట్, ఖాతా.'
        if language == 'te' else (
            'AURIS Bank. रवि को 500 रुपये भेजो. बैलेंस, ट्रांसफर, भुगतान, खाता.'
            if language == 'hi' else None
        )
    )
    result = model.transcribe(path, language=language, initial_prompt=initial_prompt, fp16=False)
    return (result.get('text') or '').strip()


def transcribe(uploaded_file, lang='en'):
    """Return ``(text, error)``.  Never raises for a normal configuration gap."""
    if settings.STT_ENGINE != 'whisper':
        return '', ('Server-side speech recognition is not configured '
                    '(set STT_ENGINE=whisper). The browser microphone is the default.')
    backend = _detect_backend()
    if backend is None:
        return '', ('The whisper package is not installed on the server. '
                    'Install faster-whisper or openai-whisper to enable Telugu speech.')

    language = WHISPER_LANGUAGES.get(normalize_lang(lang), None)

    suffix = os.path.splitext(getattr(uploaded_file, 'name', 'audio.webm'))[1] or '.webm'
    handle, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(handle, 'wb') as destination:
            for chunk in uploaded_file.chunks():
                destination.write(chunk)
        if backend == 'faster':
            text = _transcribe_faster(path, language)
        else:
            text = _transcribe_openai(path, language)
        return text, ('' if text else 'No speech was detected in the recording.')
    except Exception as exc:
        return '', f'Speech recognition failed: {exc}'
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass
