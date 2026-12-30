"""Text-to-speech.

Spoken output is produced by the browser's SpeechSynthesis API (no API key and
no audio leaves the device) whenever a matching system voice exists.  For
languages the device does not voice - Telugu on most Windows machines - the
server renders the audio with a neural voice (see ``server_tts``).

``prepare_speech`` normalises text so currency symbols and abbreviations are
read naturally in the language of the reply.
"""

import re

from .languages import LANGUAGES, normalize_lang


def currency_word(lang='en'):
    return LANGUAGES[normalize_lang(lang)]['currency_word']


def prepare_speech(text, lang='en'):
    word = currency_word(lang)
    text = re.sub(r'₹([\d,]+(?:\.\d{1,2})?)', rf'\1 {word}', str(text or ''))
    text = text.replace('XXXX', 'ending with ')
    text = text.replace('OTP', 'O T P')
    text = re.sub(r'["“”\'‘’]', '', text)
    text = text.replace('[', '').replace(']', '')
    return re.sub(r'\s+', ' ', text).strip()


def browser_tts_available_documentation():
    return ('Speech output uses window.speechSynthesis in the browser and a '
            'server neural voice when the device has no matching system voice. '
            'No audio is uploaded to the server for the browser path.')
