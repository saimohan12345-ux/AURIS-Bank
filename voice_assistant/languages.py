"""Language registry and localized reply templates for the voice assistant.

Supported: English (en), Hindi (hi), Telugu (te).  The browser uses the
matching BCP-47 tag for speech recognition and speech synthesis; the classifier
understands intents, amounts and names written in any of the three scripts.
Reply templates use ``str.format`` placeholders.

``browser_stt`` marks the languages the Chrome/Edge Web Speech recogniser
actually supports.  Telugu is not one of them, so Telugu speech is captured
with MediaRecorder and transcribed on the server (Whisper) instead.
"""

import re

LANGUAGES = {
    'en': {
        'label': 'English',
        'bcp47': 'en-IN',
        'browser_stt': True,
        'tts_voice': 'en-IN-NeerjaNeural',
        'currency_word': 'rupees',
    },
    'hi': {
        'label': 'हिन्दी',
        'bcp47': 'hi-IN',
        'browser_stt': True,
        'tts_voice': 'hi-IN-SwaraNeural',
        'currency_word': 'रुपये',
    },
    'te': {
        'label': 'తెలుగు',
        'bcp47': 'te-IN',
        'browser_stt': False,
        'tts_voice': 'te-IN-SwaraNeural',
        'currency_word': 'రూపాయలు',
    },
}
DEFAULT_LANG = 'en'

# Session key holding the language the customer selected in the UI.
LANG_SESSION_KEY = 'voice_lang'

_TELUGU_RE = re.compile(r'[\u0C00-\u0C7F]')
_DEVANAGARI_RE = re.compile(r'[\u0900-\u097F]')
_TELUGU_LATIN_RE = re.compile(
    r'\b(?:pampinchu|pampu|pampandi|pampali|dabbulu|dabulu|entha|chellimpu|'
    r'badili|rupayalu|rupeelu|gariki|kosam|cheyyi|cheyandi)\b',
    re.IGNORECASE
)
_HINDI_LATIN_RE = re.compile(
    r'\b(?:bhejo|bhejiye|paise|kitna|karo|kijiye|rupaye|khata|ke\s*liye)\b',
    re.IGNORECASE
)


def normalize_lang(value):
    value = (value or '').strip().lower()[:5]
    if value in LANGUAGES:
        return value
    base = value.split('-')[0].split('_')[0]
    return base if base in LANGUAGES else DEFAULT_LANG


def bcp47(lang):
    return LANGUAGES[normalize_lang(lang)]['bcp47']


def tts_voice(lang):
    return LANGUAGES[normalize_lang(lang)]['tts_voice']


def browser_stt_supported(lang):
    """True when the browser's own recogniser can handle the language."""
    return bool(LANGUAGES[normalize_lang(lang)]['browser_stt'])


def detect_language(text):
    """Return ``'te'``, ``'hi'`` or ``''`` based on the script or vocabulary of ``text``."""
    text = text or ''
    if _TELUGU_RE.search(text) or _TELUGU_LATIN_RE.search(text):
        return 'te'
    if _DEVANAGARI_RE.search(text) or _HINDI_LATIN_RE.search(text):
        return 'hi'
    return ''


def resolve_language(preferred, text):
    """Language of the reply: the script the customer used wins.

    Typing or speaking Telugu always produces a Telugu reply even when the
    page language is English; otherwise the language chosen in the UI is used.
    """
    detected = detect_language(text)
    if detected:
        return detected
    return normalize_lang(preferred)


SUGGESTIONS = {
    'en': [
        'What is my current bank balance?',
        '₹500 is my limit',
        'Send 500 to Ravi',
        'Show my recent transactions',
        'Am I eligible for a bike loan?',
        'What documents are required for a car loan?',
        'Cancel the transfer',
        'I want to report a transaction',
    ],
    'hi': [
        'मेरा बैलेंस कितना है?',
        'मेरी सीमा ₹500 है',
        'रवि को पांच सौ भेजो',
        'मेरे हाल के लेनदेन दिखाओ',
        'क्या मैं बाइक लोन के लिए पात्र हूँ?',
        'कार लोन के लिए कौन से दस्तावेज़ चाहिए?',
        'लेनदेन रद्द करो',
        'मैं एक लेनदेन की शिकायत करना चाहता हूँ',
    ],
    'te': [
        'నా బ్యాలెన్స్ ఎంత?',
        '₹500 నా లిమిట్',
        'రవికి ఐదు వందలు పంపు',
        'నా ఇటీవలి లావాదేవీలు చూపించు',
        'నేను బైక్ లోన్‌కు అర్హుడా?',
        'కారు లోన్‌కు ఏ పత్రాలు కావాలి?',
        'లావాదేవీని రద్దు చేయి',
        'నేను ఒక లావాదేవీ గురించి ఫిర్యాదు చేయాలనుకుంటున్నాను',
    ],
}

GREETING = {
    'en': (
        'Hello. I can check your balance, prepare a transfer, show transactions, '
        'explain loan policies or answer banking questions. I will never ask for '
        'your password.'
    ),
    'hi': (
        'नमस्ते। मैं आपका बैलेंस देख सकता हूँ, ट्रांसफर तैयार कर सकता हूँ, लेनदेन '
        'दिखा सकता हूँ, लोन नीतियाँ समझा सकता हूँ या बैंकिंग सवालों के जवाब दे सकता '
        'हूँ। मैं कभी आपका पासवर्ड नहीं पूछूँगा।'
    ),
    'te': (
        'నమస్కారం. నేను మీ బ్యాలెన్స్ చూడగలను, బదిలీ సిద్ధం చేయగలను, '
        'లావాదేవీలు చూపించగలను, రుణ విధానాలు వివరించగలను లేదా బ్యాంకింగ్ '
        'ప్రశ్నలకు సమాధానం ఇవ్వగలను. నేను ఎప్పుడూ మీ పాస్‌వర్డ్ అడగను.'
    ),
}

STATUS_LABELS = {
    'en': {
        'idle': 'Tap the orb and speak',
        'listening': 'Listening… speak now',
        'thinking': 'Understanding your request…',
        'speaking': 'Speaking…',
        'listening_short': 'Listening…',
    },
    'hi': {
        'idle': 'ऑर्ब दबाएँ और बोलें',
        'listening': 'सुन रहा हूँ… अब बोलें',
        'thinking': 'आपका अनुरोध समझ रहा हूँ…',
        'speaking': 'बोल रहा हूँ…',
        'listening_short': 'सुन रहा हूँ…',
    },
    'te': {
        'idle': 'మైక్ నొక్కి మాట్లాడండి',
        'listening': 'వింటున్నాను… ఇప్పుడు మాట్లాడండి',
        'thinking': 'మీ అభ్యర్థనను అర్థం చేసుకుంటున్నాను…',
        'speaking': 'మాట్లాడుతున్నాను…',
        'listening_short': 'వింటున్నాను…',
    },
}

MESSAGES = {
    'empty_command': {
        'en': 'I did not hear anything. Please try again.',
        'hi': 'मैंने कुछ नहीं सुना। कृपया फिर से प्रयास करें।',
        'te': 'నేను ఏమీ వినలేదు. దయచేసి మళ్లీ ప్రయత్నించండి.',
    },
    'no_pending_otp': {
        'en': 'There is no transfer waiting for a verification code. Please start a new transfer.',
        'hi': 'कोई ट्रांसफर सत्यापन कोड की प्रतीक्षा में नहीं है। कृपया नया ट्रांसफर शुरू करें।',
        'te': 'ధృవీకరణ కోడ్ కోసం ఏ బదిలీ వేచి ఉండదు. దయచేసి కొత్త బదిలీ ప్రారంభించండి.',
    },
    'transfer_completed': {
        'en': (
            'Your transfer of {amount} to {name} has been completed successfully. '
            'Your available balance is {balance}. Your transaction reference is {reference}.'
        ),
        'hi': (
            '{name} को {amount} का ट्रांसफर सफलतापूर्वक पूरा हो गया है। '
            'आपका उपलब्ध बैलेंस {balance} है। आपका संदर्भ नंबर {reference} है।'
        ),
        'te': (
            '{name}కు {amount} బదిలీ విజయవంతంగా పూర్తయింది. '
            'మీ అందుబాటులో ఉన్న బ్యాలెన్స్ {balance}. మీ సూచిక సంఖ్య {reference}.'
        ),
    },
    'no_transfer_waiting': {
        'en': 'There is no transfer waiting for a beneficiary choice. Please start again.',
        'hi': 'कोई ट्रांसफर लाभार्थी के चुनाव की प्रतीक्षा में नहीं है। कृपया फिर से शुरू करें।',
        'te': 'లబ్ధిదారుని ఎంపిక కోసం ఏ బదిలీ వేచి ఉండదు. దయచేసి మళ్లీ ప్రారంభించండి.',
    },
    'choose_listed': {
        'en': 'Please choose one of the listed beneficiaries.',
        'hi': 'कृपया सूची में से एक लाभार्थी चुनें।',
        'te': 'దయచేసి జాబితాలోని ఒక లబ్ధిదారుని ఎంచుకోండి.',
    },
    'not_an_option': {
        'en': 'That beneficiary was not one of the options.',
        'hi': 'वह लाभार्थी विकल्पों में नहीं था।',
        'te': 'ఆ లబ్ధిదారు ఎంపికలలో లేడు.',
    },
    'choose_one': {
        'en': 'Please choose one beneficiary. {listing}',
        'hi': 'कृपया एक लाभार्थी चुनें। {listing}',
        'te': 'దయచేసి ఒక లబ్ధిదారుని ఎంచుకోండి. {listing}',
    },
    'how_much_to': {
        'en': 'How much would you like to send to {name}?',
        'hi': 'आप {name} को कितने पैसे भेजना चाहेंगे?',
        'te': 'మీరు {name}కు ఎంత డబ్బులు పంపాలనుకుంటున్నారు?',
    },
    'how_much': {
        'en': 'How much would you like to send, sir?',
        'hi': 'सर, आप कितने पैसे भेजना चाहेंगे?',
        'te': 'సర్, మీరు ఎంత డబ్బులు పంపాలనుకుంటున్నారు?',
    },
    'who_pay_amount': {
        'en': 'Who would you like to pay {amount} to, sir?',
        'hi': 'सर, आप {amount} किसको भेजना चाहेंगे?',
        'te': 'సర్, మీరు {amount} ఎవరికి పంపాలనుకుంటున్నారు?',
    },
    'who_pay': {
        'en': 'Who would you like to pay, sir?',
        'hi': 'सर, आप किसको पैसे भेजना चाहेंगे?',
        'te': 'సర్, మీరు ఎవరికి డబ్బులు పంపాలనుకుంటున్నారు?',
    },
    'rate_limited': {
        'en': 'Too many transfer attempts in a short time. Please wait a few minutes and try again.',
        'hi': 'कम समय में बहुत अधिक ट्रांसफर प्रयास हुए हैं। कृपया कुछ मिनट प्रतीक्षा करें और फिर प्रयास करें।',
        'te': 'తక్కువ సమయంలో చాలా బదిలీ ప్రయత్నాలు జరిగాయి. దయచేసి కొన్ని నిమిషాలు వేచి ఉండి మళ్లీ ప్రయత్నించండి.',
    },
    'ambiguous': {
        'en': (
            'I found more than one beneficiary matching that name. '
            'Please choose the correct one. {listing}'
        ),
        'hi': (
            'उस नाम से मिलते-जुलते एक से अधिक लाभार्थी मिले। '
            'कृपया सही लाभार्थी चुनें। {listing}'
        ),
        'te': (
            'ఆ పేరుతో ఒకటి కంటే ఎక్కువ లబ్ధిదారులు దొరికారు. '
            'దయచేసి సరైనవారిని ఎంచుకోండి. {listing}'
        ),
    },
    'otp_sent': {
        'en': 'A transaction verification code has been sent to your registered Gmail address.',
        'hi': 'आपके पंजीकृत ईमेल पते पर एक सत्यापन कोड भेज दिया गया है।',
        'te': 'మీ నమోదిత ఈమెయిల్ చిరునామాకు ధృవీకరణ కోడ్ పంపబడింది.',
    },
    'otp_failed': {
        'en': 'The verification code could not be delivered to your email.',
        'hi': 'सत्यापन कोड आपके ईमेल पर नहीं भेजा जा सका।',
        'te': 'ధృవీకరణ కోడ్ మీ ఈమెయిల్‌కు పంపలేకపోయాము.',
    },
    'transfer_prepared': {
        'en': (
            'Okay, sir. You want to send {amount} to {name} ({account}). '
            '{delivery} Please say or enter the six digit code to confirm.'
        ),
        'hi': (
            'ठीक है सर। आप {name} ({account}) को {amount} भेजना चाहते हैं। '
            '{delivery} पुष्टि के लिए छह अंकों का कोड बोलें या दर्ज करें।'
        ),
        'te': (
            'సరే సర్. మీరు {name} ({account})కు {amount} పంపాలనుకుంటున్నారు. '
            '{delivery} ధృవీకరించడానికి ఆరు అంకెల కోడ్ చెప్పండి లేదా నమోదు చేయండి.'
        ),
    },
    'transfer_prepared_two_step': {
        'en': (
            'Sir, this transfer of {amount} to {name} ({account}) exceeds your bank limit of {limit}. '
            'As this is a huge transaction, two-step verification is required. '
            '{delivery} Please say or enter both six digit verification codes (OTP 1 and OTP 2) to confirm.'
        ),
        'hi': (
            'सर, {name} ({account}) को {amount} का यह ट्रांसफर आपकी बैंक सीमा {limit} से अधिक है। '
            'यह एक बड़ा लेनदेन है, इसलिए दो-चरणीय सत्यापन आवश्यक है। '
            '{delivery} कृपया पुष्टि के लिए दोनों छह अंकों के कोड (ओटीपी 1 और ओटीपी 2) बोलें या दर्ज करें।'
        ),
        'te': (
            'సర్, {name} ({account})కు {amount} బదిలీ మీ బ్యాంక్ పరిమితి {limit} కంటే ఎక్కువ. '
            'ఇది పెద్ద లావాదేవీ అయినందున, రెండు దశల ధృవీకరణ అవసరం. '
            '{delivery} దయచేసి ధృవీకరించడానికి రెండు ఆరు అంకెల కోడ్‌లను (OTP 1 మరియు OTP 2) చెప్పండి లేదా నమోదు చేయండి.'
        ),
    },
    'limit_updated': {
        'en': (
            'Sir, your bank transfer limit has been set to {limit}. '
            'Transfers up to {limit} require a single OTP, and transfers exceeding {limit} will require two-step verification (two OTPs).'
        ),
        'hi': (
            'सर, आपकी बैंक ट्रांसफर सीमा {limit} निर्धारित कर दी गई है। '
            '{limit} तक के ट्रांसफर के लिए एक ओटीपी और {limit} से अधिक के बड़े लेनदेन के लिए दो ओटीपी (दो-चरणीय सत्यापन) आवश्यक होंगे।'
        ),
        'te': (
            'సర్, మీ బ్యాంక్ బదిలీ పరిమితి {limit}కి సెట్ చేయబడింది. '
            '{limit} వరకు బదిలీలకు ఒక OTP, మరియు {limit} కంటే ఎక్కువ బదిలీలకు రెండు OTPలు (రెండు దశల ధృవీకరణ) అవసరం.'
        ),
    },
    'limit_current': {
        'en': (
            'Sir, your current bank transfer limit is {limit}. '
            'Basic transfers up to {limit} require one OTP. Any huge transaction exceeding {limit} requires two-step verification with two OTPs sent to your registered Gmail address.'
        ),
        'hi': (
            'सर, आपकी वर्तमान बैंक ट्रांसफर सीमा {limit} है। '
            '{limit} तक के सामान्य ट्रांसफर के लिए एक ओटीपी और {limit} से अधिक के बड़े लेनदेन के लिए दो ओटीपी (दो-चरणीय सत्यापन) आवश्यक हैं।'
        ),
        'te': (
            'సర్, మీ ప్రస్తుత బ్యాంక్ బదిలీ పరిమితి {limit}. '
            '{limit} వరకు సాధారణ బదిలీలకు ఒక OTP; {limit} కంటే ఎక్కువ పెద్ద లావాదేవీలకు రెండు OTPలు (రెండు దశల ధృవీకరణ) అవసరం.'
        ),
    },
    'limit_amount_needed': {
        'en': 'Please mention the transfer limit amount, for example: "₹500 is my limit".',
        'hi': 'कृपया ट्रांसफर सीमा की राशि बताएं, उदाहरण के लिए: "मेरी सीमा ₹500 है"।',
        'te': 'దయచేసి బదిలీ పరిమితి మొత్తాన్ని చెప్పండి, ఉదాహరణకు: "₹500 నా లిమిట్".',
    },
    'first_otp_verified': {
        'en': 'First OTP verified. Please provide the second verification code (OTP 2) to authorize this huge transaction.',
        'hi': 'पहला ओटीपी सत्यापित हो गया। इस बड़े लेनदेन को अधिकृत करने के लिए कृपया दूसरा सत्यापन कोड (ओटीपी 2) दर्ज करें।',
        'te': 'మొదటి OTP ధృవీకరించబడింది. ఈ పెద్ద లావాదేవీని ఆమోదించడానికి దయచేసి రెండవ ధృవీకరణ కోడ్ (OTP 2) నమోదు చేయండి.',
    },
    'balance': {
        'en': (
            'Sir, your available account balance is {available}. '
            'Your ledger balance is {ledger}.'
        ),
        'hi': (
            'सर, आपका उपलब्ध खाता बैलेंस {available} है। '
            'आपका लेजर बैलेंस {ledger} है।'
        ),
        'te': (
            'సర్, మీ అందుబాటులో ఉన్న ఖాతా బ్యాలెన్స్ {available}. '
            'మీ లెడ్జర్ బ్యాలెన్స్ {ledger}.'
        ),
    },
    'no_transactions': {
        'en': 'You have no transactions yet, sir.',
        'hi': 'सर, आपके अभी तक कोई लेनदेन नहीं हुए हैं।',
        'te': 'సర్, మీకు ఇంకా ఏ లావాదేవీలు లేవు.',
    },
    'advice_no_transactions': {
        'en': (
            'You have no transactions yet, so there is no spending pattern to advise on. '
            'Make a transfer or receive a credit first.'
        ),
        'hi': (
            'आपके अभी तक कोई लेनदेन नहीं हैं, इसलिए सलाह देने के लिए कोई खर्च पैटर्न नहीं है। '
            'पहले कोई ट्रांसफर करें या क्रेडिट प्राप्त करें।'
        ),
        'te': (
            'మీకు ఇంకా ఎవరు లావాదేవీలు లేవు, సలహా ఇవ్వడానికి ఎలై ఖర్చు ప్యాటర్న్ లేదు. '
            'మొదట ఒక బదిలీ చేయండి లేదా క్రెడిట్ పొందండి.'
        ),
    },
    'recent_header': {
        'en': 'Your recent transactions are:',
        'hi': 'आपके हाल के लेनदेन ये हैं:',
        'te': 'మీ ఇటీవలి లావాదేవీలు ఇవి:',
    },
    'txn_line': {
        'en': '{index}. {amount} {direction}{counterparty}, {status}, reference {reference}.',
        'hi': '{index}. {amount} {direction}{counterparty}, {status}, संदर्भ {reference}।',
        'te': '{index}. {amount} {direction}{counterparty}, {status}, సూచిక {reference}.',
    },
    'debited': {
        'en': 'debited', 'hi': 'निकासी', 'te': 'డెబిట్',
    },
    'credited': {
        'en': 'credited', 'hi': 'जमा', 'te': 'క్రెడిట్',
    },
    'statement': {
        'en': (
            'Your account statement for {account} is ready to view and download. '
            'I have opened the statement page for you.'
        ),
        'hi': (
            '{account} का आपका खाता विवरण देखने और डाउनलोड करने के लिए तैयार है। '
            'मैंने आपके लिए विवरण पृष्ठ खोल दिया है।'
        ),
        'te': (
            '{account} యొక్క మీ ఖాతా వివరణ చూడటానికి మరియు డౌన్‌లోడ్ చేయడానికి సిద్ధంగా ఉంది. '
            'నేను మీ కోసం వివరణ పేజీ తెరిచాను.'
        ),
    },
    'txn_not_found': {
        'en': 'I could not find a transaction for your account.',
        'hi': 'आपके खाते का कोई लेनदेन नहीं मिला।',
        'te': 'మీ ఖాతాకు సంబంధించి ఏ లావాదేవీ దొరకలేదు.',
    },
    'txn_status': {
        'en': 'Transaction {reference} is {status}. Amount {amount}{to_part}',
        'hi': 'लेनदेन {reference} {status} है। राशि {amount}{to_part}',
        'te': 'లావాదేవీ {reference} {status}. మొత్తం {amount}{to_part}',
    },
    'txn_to_name': {
        'en': ' to {name}.', 'hi': ', {name} को।', 'te': ', {name}కు.',
    },
    'txn_counterparty': {
        'en': ' to {name}', 'hi': ' को {name}', 'te': ' కు {name}',
    },
    'txn_dot': {
        'en': '.', 'hi': '।', 'te': '.',
    },
    'no_pending_cancel': {
        'en': 'There is no pending transfer to cancel.',
        'hi': 'रद्द करने के लिए कोई लंबित ट्रांसफर नहीं है।',
        'te': 'రద్దు చేయడానికి ఏ పెండింగ్ బదిలీ లేదు.',
    },
    'already_final': {
        'en': (
            'Transaction {reference} is already {status} and cannot be cancelled. '
            'If you need a reversal, please contact the bank using the help centre.'
        ),
        'hi': (
            'लेनदेन {reference} पहले से {status} है और रद्द नहीं किया जा सकता। '
            'यदि आपको उलटाव चाहिए, तो कृपया हेल्प सेंटर से बैंक से संपर्क करें।'
        ),
        'te': (
            'లావాదేవీ {reference} ఇప్పటికే {status} మరియు రద్దు చేయలేము. '
            'మీకు రివర్సల్ అవసరమైతే, దయచేసి హెల్ప్ సెంటర్ ద్వారా బ్యాంకును సంప్రదించండి.'
        ),
    },
    'cancelled': {
        'en': 'Transfer {reference} has been cancelled. No money was debited.',
        'hi': 'ट्रांसफर {reference} रद्द कर दिया गया है। कोई राशि नहीं काटी गई।',
        'te': 'బదిలీ {reference} రద్దు చేయబడింది. ఏ డబ్బు డెబిట్ కాలేదు.',
    },
    'no_loans': {
        'en': 'No loan products are configured at the moment.',
        'hi': 'इस समय कोई लोन उत्पाद कॉन्फ़िगर नहीं है।',
        'te': 'ప్రస్తుతం ఏ రుణ ఉత్పత్తులు కాన్ఫిగర్ చేయబడలేదు.',
    },
    'loan_product_detail': {
        'en': (
            '{name}: amounts from {min_amount} to {max_amount}, tenure {min_tenure} to '
            '{max_tenure} months, indicative annual interest {rate} percent. Documents '
            'required: {documents}. Eligibility also depends on your income, employment '
            'and existing obligations. I have opened the loan portal where you can get '
            'an indicative check. Final approval is made only by an authorised bank officer.'
        ),
        'hi': (
            '{name}: {min_amount} से {max_amount} तक की राशि, {min_tenure} से {max_tenure} '
            'महीने की अवधि, सांकेतिक वार्षिक ब्याज {rate} प्रतिशत। आवश्यक दस्तावेज़: {documents}। '
            'पात्रता आपकी आय, रोजगार और मौजूदा देनदारियों पर भी निर्भर करती है। मैंने लोन पोर्टल '
            'खोल दिया है जहाँ आप सांकेतिक जाँच पा सकते हैं। अंतिम स्वीकृति केवल अधिकृत बैंक '
            'अधिकारी द्वारा की जाती है।'
        ),
        'te': (
            '{name}: {min_amount} నుండి {max_amount} వరకు మొత్తాలు, {min_tenure} నుండి '
            '{max_tenure} నెలల కాలం, సూచిక వార్షిక వడ్డీ {rate} శాతం. అవసరమైన పత్రాలు: '
            '{documents}. అర్హత మీ ఆదాయం, ఉపాధి మరియు ప్రస్తుత బాధ్యతలపై కూడా ఆధారపడి ఉంటుంది. '
            'నేను రుణ పోర్టల్ తెరిచాను, అక్కడ మీరు సూచిక తనిఖీ పొందవచ్చు. తుది ఆమోదం కేవలం '
            'అధీకృత బ్యాంకు అధికారి చేత మాత్రమే ఇవ్వబడుతుంది.'
        ),
    },
    'loan_list': {
        'en': (
            'We offer these loan products: {names}. Open the loan portal to compare '
            'eligibility requirements and get an indicative assessment. Final approval '
            'rests with an authorised officer.'
        ),
        'hi': (
            'हम ये लोन उत्पाद देते हैं: {names}। पात्रता आवश्यकताओं की तुलना करने और सांकेतिक '
            'मूल्यांकन पाने के लिए लोन पोर्टल खोलें। अंतिम स्वीकृति अधिकृत अधिकारी के पास है।'
        ),
        'te': (
            'మేము ఈ రుణ ఉత్పత్తులను అందిస్తాము: {names}. అర్హత అవసరాలను పోల్చడానికి మరియు '
            'సూచిక అంచనా పొందడానికి రుణ పోర్టల్ తెరవండి. తుది ఆమోదం అధీకృత అధికారి వద్ద ఉంది.'
        ),
    },
    'loan_apply': {
        'en': (
            'I have opened the loan application form. You will need your income, employment '
            'and document details. You can review everything before submitting; an authorised '
            'officer makes the final decision.'
        ),
        'hi': (
            'मैंने लोन आवेदन फ़ॉर्म खोल दिया है। आपको अपनी आय, रोजगार और दस्तावेज़ विवरण '
            'चाहिए होंगे। जमा करने से पहले आप सब कुछ देख सकते हैं; अंतिम निर्णय अधिकृत अधिकारी '
            'लेता है।'
        ),
        'te': (
            'నేను రుణ దరఖాస్తు ఫారమ్ తెరిచాను. మీకు మీ ఆదాయం, ఉపాధి మరియు పత్రాల '
            'వివరాలు అవసరం. సమర్పించే ముందు మీరు అన్నీ సమీక్షించవచ్చు; తుది నిర్ణయం '
            'అధీకృత అధికారి తీసుకుంటారు.'
        ),
    },
    'no_loan_apps': {
        'en': 'You have not submitted a loan application yet.',
        'hi': 'आपने अभी तक कोई लोन आवेदन जमा नहीं किया है।',
        'te': 'మీరు ఇంకా ఏ రుణ దరఖాస్తు సమర్పించలేదు.',
    },
    'loan_status': {
        'en': 'Your latest {product} application {reference} is {status}.',
        'hi': 'आपका नवीनतम {product} आवेदन {reference} {status} है।',
        'te': 'మీ తాజా {product} దరఖాస్తు {reference} {status}.',
    },
    'loan_reason': {
        'en': ' Recorded reason: {reason}.',
        'hi': ' दर्ज कारण: {reason}।',
        'te': ' నమోదిత కారణం: {reason}.',
    },
    'change_password': {
        'en': (
            'I can help you change your password, but for your security I will never ask you '
            'to speak a password. I have opened the secure password page. I will send a '
            'one-time code to your registered Gmail address and you can type the new '
            'password there.'
        ),
        'hi': (
            'मैं आपका पासवर्ड बदलने में मदद कर सकता हूँ, लेकिन आपकी सुरक्षा के लिए मैं कभी '
            'पासवर्ड बोलने नहीं कहूँगा। मैंने सुरक्षित पासवर्ड पृष्ठ खोल दिया है। मैं आपके '
            'पंजीकृत ईमेल पते पर एक बार का कोड भेजूँगा और आप वहाँ नया पासवर्ड टाइप कर '
            'सकते हैं।'
        ),
        'te': (
            'నేను మీ పాస్‌వర్డ్ మార్చడంలో సహాయం చేయగలను, కానీ మీ భద్రత కోసం నేను ఎప్పుడూ '
            'పాస్‌వర్డ్ చెప్పమని అడగను. నేను సురక్షిత పాస్‌వర్డ్ పేజీ తెరిచాను. నేను మీ '
            'నమోదిత ఈమెయిల్ చిరునామాకు ఒకసారి కోడ్ పంపుతాను, మీరు అక్కడ కొత్త పాస్‌వర్డ్ '
            'టైప్ చేయవచ్చు.'
        ),
    },
    'reset_password': {
        'en': (
            'I have opened the password reset page. A one-time code will be sent to your '
            'registered contact. Passwords are always typed, never spoken.'
        ),
        'hi': (
            'मैंने पासवर्ड रीसेट पृष्ठ खोल दिया है। आपके पंजीकृत संपर्क पर एक बार का कोड '
            'भेजा जाएगा। पासवर्ड हमेशा टाइप किए जाते हैं, बोले नहीं जाते।'
        ),
        'te': (
            'నేను పాస్‌వర్డ్ రీసెట్ పేజీ తెరిచాను. మీ నమోదిత పరిచయానికి ఒకసారి కోడ్ '
            'పంపబడుతుంది. పాస్‌వర్డ్‌లు ఎల్లప్పుడూ టైప్ చేయబడతాయి, మాట్లాడవు.'
        ),
    },
    'update_profile': {
        'en': 'I have opened your profile settings. Sensitive changes are confirmed in the app.',
        'hi': 'मैंने आपकी प्रोफ़ाइल सेटिंग्स खोल दी हैं। संवेदनशील परिवर्तन ऐप में पुष्टि किए जाते हैं।',
        'te': 'నేను మీ ప్రొఫైల్ సెట్టింగ్‌లు తెరిచాను. సున్నితమైన మార్పులు యాప్‌లో ధృవీకరించబడతాయి.',
    },
    'kb_unavailable': {
        'en': 'The banking knowledge base is temporarily unavailable. Please try again later.',
        'hi': 'बैंकिंग नॉलेज बेस अस्थायी रूप से अनुपलब्ध है। कृपया बाद में पुनः प्रयास करें।',
        'te': 'బ్యాంకింగ్ నాలెడ్జ్ బేస్ తాత్కాలికంగా అందుబాటులో లేదు. దయచేసి తర్వాత మళ్లీ ప్రయత్నించండి.',
    },
    'no_security_alerts': {
        'en': 'There are no security alerts on your account.',
        'hi': 'आपके खाते पर कोई सुरक्षा अलर्ट नहीं हैं।',
        'te': 'మీ ఖాతాపై ఏ భద్రతా హెచ్చరికలు లేవు.',
    },
    'security_alerts': {
        'en': 'You have {count} recent security alert(s): {descriptions}.',
        'hi': 'आपके पास {count} हाल की सुरक्षा अलर्ट हैं: {descriptions}।',
        'te': 'మీ వద్ద {count} ఇటీవలి భద్రతా హెచ్చరికలు ఉన్నాయి: {descriptions}.',
    },
    'help': {
        'en': (
            'I can check your balance, transfer money to a registered beneficiary, show recent '
            'transactions and statements, check loan products and application status, answer '
            'banking policy questions, and help you reach secure password settings. '
            'For any transfer I will prepare it, then ask for the verification code before any '
            'money moves. You can also ask me a banking question like: what documents are '
            'needed for a car loan?'
        ),
        'hi': (
            'मैं आपका बैलेंस देख सकता हूँ, पंजीकृत लाभार्थी को पैसे भेज सकता हूँ, हाल के लेनदेन '
            'और विवरण दिखा सकता हूँ, लोन उत्पाद और आवेदन की स्थिति जाँच सकता हूँ, बैंकिंग नीति '
            'के सवालों के जवाब दे सकता हूँ, और सुरक्षित पासवर्ड सेटिंग्स तक पहुँचने में मदद कर '
            'सकता हूँ। किसी भी ट्रांसफर के लिए मैं उसे तैयार करूँगा, फिर पैसे लेन-देन से पहले '
            'सत्यापन कोड माँगूँगा। आप मुझसे यूँ भी पूछ सकते हैं: कार लोन के लिए कौन से दस्तावेज़ '
            'चाहिए?'
        ),
        'te': (
            'నేను మీ బ్యాలెన్స్ చూడగలను, నమోదిత లబ్ధిదారునికి డబ్బులు పంపగలను, ఇటీవలి '
            'లావాదేవీలు మరియు వివరణలు చూపించగలను, రుణ ఉత్పత్తులు మరియు దరఖాస్తు స్థితి '
            'తనిఖీ చేయగలను, బ్యాంకింగ్ విధాన ప్రశ్నలకు సమాధానం ఇవ్వగలను, మరియు సురక్షిత '
            'పాస్‌వర్డ్ సెట్టింగ్‌లకు చేరుకోవడంలో సహాయం చేయగలను. ఏ బదిలీ అయినా నేను సిద్ధం '
            'చేస్తాను, తర్వాత డబ్బు బదిలీ కావడానికి ముందు ధృవీకరణ కోడ్ అడుగుతాను. మీరు '
            'ఇలా కూడా అడగవచ్చు: కారు రుణానికి ఏ పత్రాలు కావాలి?'
        ),
    },
    'unknown': {
        'en': (
            'I could not understand that as a banking command. You can say things like: '
            '"what is my balance", "send 500 to Ravi", "show my recent transactions", '
            '"am I eligible for a bike loan", or ask a banking question. No financial action '
            'was taken.'
        ),
        'hi': (
            'मैं इसे बैंकिंग कमांड के रूप में नहीं समझ सका। आप यूँ कह सकते हैं: "मेरा बैलेंस '
            'कितना है", "रवि को 500 भेजो", "मेरे हाल के लेनदेन दिखाओ", "क्या मैं बाइक लोन के '
            'लिए पात्र हूँ", या कोई बैंकिंग सवाल पूछें। कोई वित्तीय कार्रवाई नहीं हुई।'
        ),
        'te': (
            'దీనిని బ్యాంకింగ్ ఆదేశంగా నేను అర్థం చేసుకోలేకపోయాను. మీరు ఇలా చెప్పవచ్చు: '
            '"నా బ్యాలెన్స్ ఎంత", "రవికి 500 పంపు", "నా ఇటీవలి లావాదేవీలు చూపించు", '
            '"నేను బైక్ రుణానికి అర్హుడా", లేదా బ్యాంకింగ్ ప్రశ్న అడగండి. ఏ ఆర్థిక '
            'చర్య జరగలేదు.'
        ),
    },
    'generic_error': {
        'en': 'Something went wrong while processing that request. No financial action was taken.',
        'hi': 'उस अनुरोध को संसाधित करते समय कुछ गलत हो गया। कोई वित्तीय कार्रवाई नहीं हुई।',
        'te': 'ఆ అభ్యర్థనను ప్రాసెస్ చేసేటప్పుడు ఏదో తప్పు జరిగింది. ఏ ఆర్థిక చర్య జరగలేదు.',
    },
    'insufficient_funds': {
        'en': (
            'The transfer of {amount} could not be completed because your available balance '
            'is insufficient. No money was debited.'
        ),
        'hi': (
            'आपके उपलब्ध बैलेंस अपर्याप्त होने के कारण {amount} का ट्रांसफर पूरा नहीं हो सका। '
            'कोई राशि काटी नहीं गई।'
        ),
        'te': (
            'మీ అందుబాటులో ఉన్న బ్యాలెన్స్ తగ్గినందున {amount} బదిలీ పూర్తయలేకపోయింది. '
            'ఏ డబ్బు డెబిట్ కాలేదు.'
        ),
    },
    'unknown_beneficiary': {
        'en': 'I could not find a registered beneficiary named {name}.',
        'hi': 'मैं आपके पंजीकृत लाभार्थियों में {name} नाम से कोई नहीं ढूँढ सका।',
        'te': 'మీ నమోదిత లబ్ధిదారులలో {name} అనే పేరు ఎవరినీ దొరకలేదు.',
    },
    'beneficiary_list': {
        'en': ' Your registered beneficiaries are: {names}.',
        'hi': ' आपके पंजीकृत लाभार्थी हैं: {names}।',
        'te': ' మీ నమోదిత లబ్ధిదారులు: {names}.',
    },
    'as_per_policy': {
        'en': 'As per our {title} policy (version {version}): ',
        'hi': 'हमारी {title} नीति (संस्करण {version}) के अनुसार: ',
        'te': 'మా {title} విధానం (సంస్కరణ {version}) ప్రకారం: ',
    },
    'kb_limitation': {
        'en': (
            'I want to give you the right answer rather than guess, and this one is not covered '
            'in our approved banking knowledge base. I can help with account rules, fund '
            'transfers, loan policies, KYC, security tips and complaint procedures — for example, '
            'you can ask "what documents are needed for a car loan?". For a binding answer about '
            'your own account, please reach out to the bank or raise a support request.'
        ),
        'hi': (
            'मैं अनुमान लगाने के बजाय सही उत्तर देना चाहता हूँ, और यह प्रश्न हमारे स्वीकृत '
            'बैंकिंग नॉलेज बेस में शामिल नहीं है। मैं खाता नियम, धन प्रेषण, लोन नीतियाँ, KYC, '
            'सुरक्षा सुझाव और शिकायत प्रक्रिया में मदद कर सकता हूँ — उदाहरण के लिए आप पूछ सकते हैं '
            '"कार लोन के लिए कौन से दस्तावेज़ चाहिए?"। अपने खाते के बारे में निश्चित उत्तर के लिए '
            'कृपया बैंक से संपर्क करें या सहायता अनुरोध दर्ज करें।'
        ),
        'te': (
            'ఊహించడం కంటే సరైన సమాధానం ఇవ్వాలని నేను కోరుకుంటున్నాను, కానీ ఈ ప్రశ్న మా '
            'ఆమోదిత బ్యాంకింగ్ నాలెడ్జ్ బేస్‌లో లేదు. ఖాతా నియమాలు, నిధుల బదిలీ, రుణ విధానాలు, '
            'KYC, భద్రతా సూచనలు మరియు ఫిర్యాదు విధానం విషయంలో నేను సహాయం చేయగలను — ఉదాహరణకు '
            '"కారు రుణానికి ఏ పత్రాలు కావాలి?" అని అడగవచ్చు. మీ ఖాతాకు సంబంధించిన నిర్ణయాత్మక '
            'సమాధానం కోసం దయచేసి బ్యాంకును సంప్రదించండి లేదా సహాయ అభ్యర్థన చేయండి.'
        ),
    },
    'memory_hint': {
        'en': ' (Continuing our previous question.)',
        'hi': ' (हमारे पिछले प्रश्न से आगे बढ़ते हुए।)',
        'te': ' (మా మునుపటి ప్రశ్నను కొనసాగిస్తూ.)',
    },
    # -- disputes / fraud reports -----------------------------------------
    'dispute_heading': {
        'en': 'Report a transaction',
        'hi': 'लेनदेन की शिकायत',
        'te': 'లావాదేవీ ఫిర్యాదు',
    },
    'dispute_intro': {
        'en': (
            'I can raise a dispute for one of your transactions and verify it with you on '
            'your Gmail. Which transaction is it about? Please share the reference, for '
            'example TXN-3BA9E0CF.'
        ),
        'hi': (
            'मैं आपके किसी लेनदेन पर विवाद दर्ज कर सकता हूँ और ईमेल पर उसकी पुष्टि कर '
            'सकता हूँ। यह किस लेनदेन के बारे में है? कृपया संदर्भ भेजें, जैसे TXN-3BA9E0CF।'
        ),
        'te': (
            'మీ లావాదేవీలో ఒకదానిపై ఫిర్యాదు నమోదు చేసి, టెలీగ్రామ్ ద్వారా దానిని నిర్ధారించగలను. '
            'ఇది ఏ లావాదేవీ గురించి? దయచేసి సూచిక ఇవ్వండి, ఉదా TXN-3BA9E0CF.'
        ),
    },
    'dispute_recent': {
        'en': 'Which transaction do you want to report? Your recent transactions are: {listing}',
        'hi': 'आप किस लेनदेन की शिकायत करना चाहते हैं? आपके हाल के लेनदेन हैं: {listing}',
        'te': 'మీరు ఏ లావాదేవీ గురించి ఫిర్యాదు చేయాలనుకుంటున్నారు? మీ ఇటీవలి లావాదేవీలు: {listing}',
    },
    'dispute_choose': {
        'en': 'Please choose the reason: {listing}',
        'hi': 'कृपया कारण चुनें: {listing}',
        'te': 'కారణాన్ని ఎంచుకోండి: {listing}',
    },
    'dispute_opened': {
        'en': (
            'I have raised dispute {reference} for transaction {transaction} of {amount}. '
            'I have sent a six digit verification code to your Gmail - please enter it '
            'here so I can confirm the report with you.'
        ),
        'hi': (
            'मैंने {transaction} लेनदेन ({amount}) के लिए विवाद {reference} दर्ज कर दिया है। '
            'मैंने आपके ईमेल पर छह अंकों का सत्यापन कोड भेजा है - कृपया वह यहाँ दर्ज करें।'
        ),
        'te': (
            '{transaction} లావాదేవీ ({amount}) కోసం ఫిర్యాదు {reference} నమోదు చేశాను. '
            'మీ టెలీగ్రామ్‌కు ఆరు అంకెల ధృవీకరణ కోడ్ పంపాను - దయచేసి దానిని ఇక్కడ నమోదు చేయండి.'
        ),
    },
    'dispute_reversed': {
        'en': (
            'The amount of {amount} has been revoked from the credited account and '
            'returned to the sender. The dispute reference is {reference}.'
        ),
        'hi': (
            '{amount} की राशि क्रेडिट खाते से वापस ले ली गई है और प्रेषक को लौटा दी गई है। '
            'विवाद संदर्भ {reference} है।'
        ),
        'te': (
            '{amount} రివర్స్ చేయబడి, క్రెడిట్ చేసిన ఖాతా నుండి తీసి పంపేవారికి తిరిగి '
            'ఇవ్వబడింది. ఫిర్యాదు సూచిక {reference}.'
        ),
    },
    'dispute_under_review': {
        'en': (
            'Your report is confirmed and a support officer will review it. The amount is '
            'recovered only if the review approves it. The dispute reference is {reference}.'
        ),
        'hi': (
            'आपकी शिकायत दर्ज हो गई है और सहायता अधिकारी इसे समीक्षा करेंगे। राशि केवल स्वीकृति '
            'मिलने पर ही वापस ली जाएगी। विवाद संदर्भ {reference} है।'
        ),
        'te': (
            'మీ ఫిర్యాదు నిర్ధారించబడింది, సపోర్ట్ అధికారి దీన్ని సమీక్షిస్తారు. ఆమోదన '
            'మాత్రమే రाशి తిరిగి తీసుకోబడుతుంది. ఫిర్యాదు సూచిక {reference}.'
        ),
    },
    'dispute_invalid_code': {
        'en': 'That code is not correct. Please check your Gmail inbox and try again.',
        'hi': 'यह कोड सही नहीं है। कृपया ईमेल इनबॉक्स देखकर फिर से प्रयास करें।',
        'te': 'ఆ కోడ్ సరైనది కాదు. దయచేసి టెలీగ్రామ్ సందేశాన్ని చూసి మళ్లీ ప్రయత్నించండి.',
    },
    'dispute_not_found': {
        'en': 'I could not find that transaction on your account.',
        'hi': 'मैं आपके खाते पर वह लेनदेन नहीं ढूँढ सका।',
        'te': 'మీ ఖాతాలో ఆ లావాదేవీని దొరకలేదు.',
    },
    'dispute_window_closed': {
        'en': 'That transaction is older than the dispute window, so a support officer has to handle it.',
        'hi': 'वह लेनदेन विवाद की समय-सीमा से पुराना है, इसलिए सहायता अधिकारी को देखना होगा।',
        'te': 'ఆ లావాదేవీ ఫిర్యాదు సమయపరిమితి కంటే పుతన్నది, కాబట్టి సపోర్ట్ అధికారి చూడాలి.',
    },
    'dispute_already_open': {
        'en': 'There is already an open dispute {reference} for transaction {transaction}.',
        'hi': '{transaction} लेनदेन के लिए विवाद {reference} पहले से खुला है।',
        'te': '{transaction} లావాదేవీ కోసం ఫిర్యాదు {reference} ఇప్పటికే తెరిచి ఉంది.',
    },
    'dispute_status_line': {        'en': 'Dispute {reference} for transaction {transaction} of {amount} is {status}.',
        'hi': '{transaction} लेनदेन ({amount}) के लिए विवाद {reference} की स्थिति {status} है।',
        'te': '{transaction} లావాదేవీ ({amount}) కోసం ఫిర్యాదు {reference} స్థితి {status}.',
    },
    'dispute_none': {
        'en': 'You have no dispute requests yet.',
        'hi': 'आपके पास अभी कोई विवाद नहीं है।',
        'te': 'మీకు ఇంకి ఏ ఫిర్యాదులు లేవు.',
    },
    'dispute_list': {
        'en': 'My dispute requests',
        'hi': 'मेरी विवाद अनुरोध',
        'te': 'నా ఫిర్యాదు అభ్యర్థనలు',
    },
    'dispute_list': {
        'en': 'Your dispute requests: {listing}',
        'hi': 'आपके विवाद: {listing}',
        'te': 'మీ ఫిర్యాదులు: {listing}',
    },
    'dispute_reason_fraud': {
        'en': 'Fraud - I did not authorise it',
        'hi': 'धोखाधड़ी - मैंने इसे प्राधिकृत नहीं किया',
        'te': 'మోసం - నేను ఇదానికి అనుమతి ఇవ్వలేదు',
    },
    'dispute_reason_mistake': {
        'en': 'Sent or received by mistake',
        'hi': 'गलती से भेजा या प्राप्त हुआ',
        'te': 'పొరపాటు వల్ల పంపబడింది లేదా అందుకోబడింది',
    },
    'dispute_reason_duplicate': {
        'en': 'Duplicate credit',
        'hi': 'डुप्लिकेट क्रेडिट',
        'te': 'రెండుసార్లు క్రెడిట్ అయింది',
    },
    'dispute_reason_unrecognised': {
        'en': 'Credit I do not recognise',
        'hi': 'अज्ञात क्रेडिट',
        'te': 'నేను గుర్తించని క్రెడిట్',
    },
    'dispute_reason_other': {
        'en': 'Other',
        'hi': 'अन्य',
        'te': 'ఇతర',
    },
}

# ---------------------------------------------------------------------------
# Short interface strings (doubt centre, microphone and status messages).
# ---------------------------------------------------------------------------
UI_MESSAGES = {
    'retrieving': {
        'en': 'Retrieving approved documents…',
        'hi': 'आमोदित दस्तावेज़ खोजे जा रहे हैं…',
        'te': 'ఆమోదిత పత్రాలు వెతుకుతున్నాను…',
    },
    'answered': {
        'en': 'Answered from the approved knowledge base.',
        'hi': 'आमोदित नॉलेज बेस से उत्तर दिया गया।',
        'te': 'ఆమోదిత నాలెడ్జ్ బేస్ నుండి సమాధానం ఇవ్వబడింది.',
    },
    'limitation': {
        'en': 'No approved source covered this question — the limitation was disclosed.',
        'hi': 'इस प्रश्न के लिए कोई आमोदित स्रोत नहीं मिला — सीमा की जानकारी दी गई।',
        'te': 'ఈ ప్రశ్నకు ఆమోదిత మూలం దొరకలేదు — పరిమితి తెలియజేయబడింది.',
    },
    'listening_question': {
        'en': 'Listening… speak your question.',
        'hi': 'सुन रहा हूँ… अपना प्रश्न बोलें।',
        'te': 'వింటున్నాను… మీ ప్రశ్నను మాట్లాడండి.',
    },
    'transcribing': {
        'en': 'Transcribing…',
        'hi': 'लिप्यंतरण हो रहा है…',
        'te': 'లిప్యంతరం చేస్తున్నాను…',
    },
    'no_speech': {
        'en': 'No speech detected. You can type your question.',
        'hi': 'कोई आवाज़ नहीं मिली। आप अपना प्रश्न लिख सकते हैं।',
        'te': 'ఏ మాట కనిపించలేదు. మీరు మీ ప్రశ్నను టైప్ చేయవచ్చు.',
    },
    'you_can_type': {
        'en': 'You can type your question.',
        'hi': 'आप अपना प्रश्न लिख सकते हैं।',
        'te': 'మీరు మీ ప్రశ్నను టైప్ చేయవచ్చు.',
    },
    'mic_denied': {
        'en': 'Microphone permission was denied.',
        'hi': 'माइक्रोफ़ोन की अनुमति नहीं दी गई।',
        'te': 'మైక్రోఫోన్ అనుమతి ఇవ్వబడలేదు.',
    },
    'network_error': {
        'en': 'Network error. Please try again.',
        'hi': 'नेटवर्क त्रुटि। कृपया फिर से प्रयास करें।',
        'te': 'నెట్‌వర్క్ లోపం. దయచేసి మళ్లీ ప్రయత్నించండి.',
    },
    'unavailable': {
        'en': 'The assistant is unavailable right now.',
        'hi': 'सहायक अभी उपलब्ध नहीं है।',
        'te': 'సహాయకుడు ప్రస్తుతం అందుబాటులో లేడు.',
    },
    'recording': {
        'en': 'Recording… speak now',
        'hi': 'रिकॉर्ड हो रहा है… अब बोलें',
        'te': 'రికార్డ్ అవుతోంది… ఇప్పుడు మాట్లాడండి',
    },
    'processing_audio': {
        'en': 'Processing your audio…',
        'hi': 'आपका ऑडियो प्रोसेस किया जा रहा है…',
        'te': 'మీ ఆడియో ప్రాసెస్ చేస్తున్నాను…',
    },
    'server_speech': {
        'en': 'Server speech recognition is used for this language.',
        'hi': 'इस भाषा के लिए सर्वर स्पीच रिकॉग्निशन का उपयोग होता है।',
        'te': 'ఈ భాషకు సర్వర్ స్పీచ్ రికగ్నిషన్ ఉపయోగించబడుతుంది.',
    },
    'type_hint': {
        'en': 'You can always type your question.',
        'hi': 'आप अपना प्रश्न हमेशा लिख सकते हैं।',
        'te': 'మీరు మీ ప్రశ్నను ఎప్పుడూ టైప్ చేయవచ్చు.',
    },
    'no_voice': {
        'en': 'No system voice was found for this language, so the server voice is used.',
        'hi': 'इस भाषा के लिए कोई सिस्टम वॉइस नहीं मिली, इसलिए सर्वर वॉइस का उपयोग किया जा रहा है।',
        'te': 'ఈ భాషకు సిస్టమ్ వాయిస్ కనిపించలేదు, కాబట్టి సర్వర్ వాయిస్ ఉపయోగిస్తున్నాను.',
    },
    'speak_on': {
        'en': 'Voice replies on',
        'hi': 'आवाज़ उत्तर चालू',
        'te': 'వాయిస్ సమాధానాలు ఆన్',
    },
    'speak_off': {
        'en': 'Voice replies off',
        'hi': 'आवाज़ उत्तर बंद',
        'te': 'వాయిస్ సమాధానాలు ఆఫ్',
    },
    'language_changed': {
        'en': 'Language changed',
        'hi': 'भाषा बदल गई',
        'te': 'భాష మార్చబడింది',
    },
    # -- voice page ------------------------------------------------------
    'page_title': {
        'en': 'Voice assistant',
        'hi': 'वॉइस सहायक',
        'te': 'వాయిస్ సహాయకుడు',
    },
    'page_subtitle': {
        'en': 'Speak naturally — every transfer still needs your OTP',
        'hi': 'स्वाभाविक रूप से बोलें — हर ट्रांसफर के लिए OTP चाहिए',
        'te': 'సహజంగా మాట్లాడండి — ప్రతి బదిలీకి OTP అవసరం',
    },
    'talk_heading': {
        'en': 'Talk to AURIS',
        'hi': 'AURIS से बात करें',
        'te': 'AURIS తో మాట్లాడండి',
    },
    'type_label': {
        'en': 'Type a banking command',
        'hi': 'बैंकिंग कमांड टाइप करें',
        'te': 'బ్యాంకింగ్ ఆదేశం టైప్ చేయండి',
    },
    'type_placeholder': {
        'en': 'Or type a command…',
        'hi': 'या कमांड टाइप करें…',
        'te': 'లేదా ఆదేశం టైప్ చేయండి…',
    },
    'confirm_heading': {
        'en': 'Confirm the transfer',
        'hi': 'ट्रांसफर की पुष्टि करें',
        'te': 'బదిలీను నిర్ధారించండి',
    },
    'confirm_sub': {
        'en': 'Enter the six-digit code sent to your Gmail',
        'hi': 'ईमेल पर भेजा गया छह अंकों का कोड दर्ज करें',
        'te': 'టెలీగ్రామ్‌కు పంపబడిన ఆరు అంకెల కోడ్ నమోదు చేయండి',
    },
    'otp_label': {
        'en': 'Verification code',
        'hi': 'सत्यापन कोड',
        'te': 'ధృవీకరణ కోడ్',
    },
    'otp_confirm': {
        'en': 'Confirm',
        'hi': 'पुष्टि करें',
        'te': 'నిర్ధారించండి',
    },
    'otp_note': {
        'en': 'The assistant can prepare a transfer, but only this code can complete it.',
        'hi': 'सहायक ट्रांसफर तैयार कर सकता है, लेकिन केवल इसी कोड से वह पूरा होगा।',
        'te': 'సహాయకుడు బదిలీ సిద్ధం చేయగలను, కానీ ఈ కోడ్ మాత్రమే దానిని పూర్తి చేస్తుంది.',
    },
    'no_transfer_waiting': {
        'en': 'No transfer is waiting for verification. Ask the assistant to send money to begin.',
        'hi': 'सत्यापन के लिए कोई ट्रांसफर प्रतीक्षा में नहीं है। शुरू करने के लिए सहायक से पैसे भेजने को कहें।',
        'te': 'ధృవీకరణ కోసం ఏ బదిలీ వేచి ఉండదు. ప్రారంభించడానికి సహాయకుడిని డబ్బులు పంపమని అడగండి.',
    },
    'conversation_heading': {
        'en': 'Conversation',
        'hi': 'बातचीत',
        'te': 'సంభాషణ',
    },
    'conversation_sub': {
        'en': 'What you said and what the bank returned',
        'hi': 'आपने क्या कहा और बैंक ने क्या जवाब दिया',
        'te': 'మీరు ఏమి చెప్పారు, బ్యాంకు ఏమి సమాధానం ఇచ్చింది',
    },
    'type_question': {
        'en': 'Type a question',
        'hi': 'प्रश्न टाइप करें',
        'te': 'ప్రశ్న టైప్ చేయండి',
    },
    'manual_transfer': {
        'en': 'Manual transfer',
        'hi': 'मैन्युअल ट्रांसफर',
        'te': 'మాన్యువల్ బదిలీ',
    },
    # -- doubt centre ----------------------------------------------------
    'ask_heading': {
        'en': 'Ask a banking question',
        'hi': 'बैंकिंग प्रश्न पूछें',
        'te': 'బ్యాంకింగ్ ప్రశ్న అడగండి',
    },
    'ask_subtitle': {
        'en': 'Grounded answers from the approved knowledge base',
        'hi': 'आमोदित नॉलेज बेस से आधारित उत्तर',
        'te': 'ఆమోదిత నాలెడ్జ్ బేస్ నుండి ఆధారిత సమాధానాలు',
    },
    'ask_placeholder': {
        'en': 'e.g. What documents are required for a car loan?',
        'hi': 'जैसे: कार लोन के लिए कौन से दस्तावेज़ चाहिए?',
        'te': 'ఉదా: కారు రుణానికి ఏ పత్రాలు కావాలి?',
    },
    'ask_label': {
        'en': 'Your banking question',
        'hi': 'आपका बैंकिंग प्रश्न',
        'te': 'మీ బ్యాంకింగ్ ప్రశ్న',
    },
    'policy_assistant': {
        'en': 'Policy assistant',
        'hi': 'नीति सहायक',
        'te': 'విధాన సహాయకుడు',
    },
    'retrieval_first': {
        'en': 'Retrieval first, answer second',
        'hi': 'पहले खोजें, फिर उत्तर',
        'te': 'ముందుగా వెతుకుతోంది, తర్వాత సమాధానం',
    },
    'suggested_questions': {
        'en': 'Suggested questions',
        'hi': 'सुझाए गए प्रश्न',
        'te': 'సూచించిన ప్రశ్నలు',
    },
    'tap_to_ask': {
        'en': 'Tap to ask',
        'hi': 'पूछने के लिए टैप करें',
        'te': 'అడగడానికి ట్యాప్ చేయండి',
    },
    'knowledge_base': {
        'en': 'Knowledge base',
        'hi': 'नॉलेज बेस',
        'te': 'నాలెడ్జ్ బేస్',
    },
    'approved_sources': {
        'en': 'Approved sources only',
        'hi': 'केवल आमोदित स्रोत',
        'te': 'ఆమోదిత మూలాలు మాత్రమే',
    },
    'answers_disclaimer': {
        'en': 'Answers are informational and never execute a transaction.',
        'hi': 'उत्तर केवल सूचनात्मक हैं और कभी कोई लेनदेन नहीं करते।',
        'te': 'సమాధానాలు సమాచార ప్రధానమే మరియు ఏ లావాదేవీనీ నిర్వహించవు.',
    },
    'ask_by_voice': {
        'en': 'Ask by voice',
        'hi': 'आवाज़ से पूछें',
        'te': 'మాట్లాడి అడగండి',
    },
    'dispute_hint': {
        'en': 'Tell the assistant which transaction is wrong. The code to confirm it is sent to your Gmail.',
        'hi': 'सहायक को बताएं कि कौन सा लेनदेन गलत है। पुष्टि का कोड ईमेल पर आएगा।',
        'te': 'సహాయకుడికి ఏ లావాదేవీ తప్పు అని చెప్పండి. దృవీకరణ కోడ్ టెలీగ్రామ్‌కు వస్తుంది.',
    },
    'dispute_start': {
        'en': 'I want to report a transaction',
        'hi': 'मैं एक लेनदेन की शिकायत करना चाहता हूँ',
        'te': 'నేను ఒక లావాదేవీ గురించి ఫిర్యాదు చేయాలనుకుంటున్నాను',
    },
    'dispute_fraud_example': {
        'en': 'The transaction TXN-12345678 is fraudulent, I did not make it',
        'hi': 'लेनदेन TXN-12345678 धोखाधड़ी है, मैंने इसे नहीं किया',
        'te': 'లావాదేవీ TXN-12345678 ధోకాదారి, నేను దీన్ని చేయలేదు',
    },
    'dispute_mistake_example': {
        'en': 'I sent money by mistake, please reverse the transaction',
        'hi': 'मैंने गलती से पैसे भेजे, कृपया लेनदेन वापस करें',
        'te': 'నేను పొరపాటున పంపాను, దయచేసి లావాదేవీని వెనక్కి తీసుకోండి',
    },
    'dispute_duplicate_example': {
        'en': 'This credit was duplicated, please reverse one of them',
        'hi': 'यह क्रेडिट दोहरा हुआ, कृपया एक को वापस करें',
        'te': 'ఈ క్రెడిట్ రెండుసార్లు వచ్చింది, దయచేసి ఒకటి వెనక్కి తీసుకోండి',
    },
    'speak_instead': {
        'en': 'Speak instead',
        'hi': 'इसके बजाय बोलें',
        'te': 'మాట్లాడండి',
    },
    'question_label': {
        'en': 'Your question',
        'hi': 'आपका प्रश्न',
        'te': 'మీ ప్రశ్న',
    },
    'open_page': {
        'en': 'Open page',
        'hi': 'पेज खोलें',
        'te': 'పేజీ తెరవండి',
    },
    'confirm_dispute_heading': {
        'en': 'Confirm the dispute',
        'hi': 'विवाद की पुष्टि करें',
        'te': 'ఫిర్యాదును నిర్ధారించండి',
    },
    'confirm_dispute_sub': {
        'en': 'Enter the six-digit code sent to your Gmail',
        'hi': 'ईमेल पर भेजा गया छह अंकों का कोड दर्ज करें',
        'te': 'టెలీగ్రామ్‌కు పంపబడిన ఆరు అంకెల కోడ్ నమోదు చేయండి',
    },
    'speaking_language': {
        'en': 'Speaking Language',
        'hi': 'बोलने की भाषा',
        'te': 'మాట్లాడే భాష',
    },
    'hands_free_on': {
        'en': 'Hands-Free: ON',
        'hi': 'हैंड्स-फ्री: चालू',
        'te': 'హ్యాండ్స్-ఫ్రీ: ఆన్',
    },
    'hands_free_off': {
        'en': 'Hands-Free: OFF',
        'hi': 'हैंड्स-फ्री: बंद',
        'te': 'హ్యాండ్స్-ఫ్రీ: ఆఫ్',
    },
    'hands_free_banner': {
        'en': '100% Hands-Free Mode Active: Speak commands, amounts, and OTPs seamlessly without clicking.',
        'hi': '100% हैंड्स-फ्री मोड सक्रिय: बिना क्लिक किए कमांड, राशि और ओटीपी बोलें।',
        'te': '100% హ్యాండ్స్-ఫ్రీ మోడ్ సక్రియం: క్లిక్ చేయకుండానే కమాండ్లు, మొత్తం మరియు ఓటీపీలను మాట్లాడండి.',
    },
    'lang_changed': {
        'en': 'Language changed to English. How can I help you today?',
        'hi': 'भाषा बदलकर हिन्दी कर दी गई है। मैं आपकी क्या मदद कर सकता हूँ?',
        'te': 'భాష తెలుగుకు మార్చబడింది. నేను మీకు ఎలా సహాయపడగలను?',
    },
}


def localize(key, lang=DEFAULT_LANG, **kwargs):
    """Return the localized template for ``key`` filled with ``kwargs``.

    Falls back to English, then to the raw key, so a missing translation
    never breaks the conversation.
    """
    lang = normalize_lang(lang)
    entry = MESSAGES.get(key)
    if entry is None:
        return key
    template = entry.get(lang) or entry.get('en') or key
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        return template


def ui(key, lang=DEFAULT_LANG, **kwargs):
    """Return a localized short interface string."""
    lang = normalize_lang(lang)
    entry = UI_MESSAGES.get(key)
    if entry is None:
        return key
    template = entry.get(lang) or entry.get('en') or key
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError):
        return template


def ui_bundle(lang=DEFAULT_LANG):
    """Every interface string for one language, ready for a template."""
    lang = normalize_lang(lang)
    return {key: ui(key, lang) for key in UI_MESSAGES}


def language_choices():
    """Language list for the UI dropdowns."""
    return [
        {
            'code': code,
            'label': meta['label'],
            'bcp47': meta['bcp47'],
            'browser_stt': meta['browser_stt'],
        }
        for code, meta in LANGUAGES.items()
    ]
