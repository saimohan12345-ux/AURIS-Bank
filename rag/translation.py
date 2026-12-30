"""Query translation for the multilingual knowledge base.

The approved documents are written in English, so a Telugu or Hindi question
has to be turned into English before retrieval.  Two layers are used:

1. the language model translates the question when a provider is configured;
2. a bilingual term bridge always runs and adds the English wording of the
   banking terms the customer used, so retrieval still works offline.

Only the question is translated - never the passages, and never any account
data.
"""

from . import llm

# Telugu / Hindi banking terms and their English wording.
TERM_MAP = {
    # Telugu (including transliterated English banking words & inflections)
    'కనీస నిల్వ': 'minimum balance',
    'సగటు నిల్వ': 'average balance',
    'బ్యాలెన్స్ నిల్వ': 'balance',
    'బ్యాలెన్స్': 'balance',
    'ఖాతా నిల్వ': 'account balance',
    'ఖాతా': 'account',
    'అకౌంట్': 'account',
    'బ్యాంక్': 'bank',
    'నిల్వ': 'balance',
    'కనీస': 'minimum',
    'సగటు': 'average',
    'కేవైసీ': 'KYC identity proof address proof PAN documents',
    'కేవైసి': 'KYC identity proof address proof PAN documents',
    'కెవైసి': 'KYC identity proof address proof PAN documents',
    'కే వై సీ': 'KYC identity proof address proof PAN documents',
    'డాక్యుమెంట్స్': 'required documents',
    'డాక్యుమెంట్లు': 'required documents',
    'డాక్యుమెంట్': 'document',
    'డ్యాక్యుమెంట్స్': 'required documents',
    'పత్రాలు': 'required documents',
    'పేపర్లు': 'documents',
    'పత్రం': 'document',
    'గోల్డ్ లోనికి': 'gold loan documents',
    'గోల్డ్ లోన్': 'gold loan',
    'గోల్డ్': 'gold loan',
    'బంగారం': 'gold loan',
    'బంగారు': 'gold loan',
    'కార్ లోన్': 'car loan',
    'కారు లోన్': 'car loan',
    'కారు రుణ': 'car loan',
    'కారు': 'car loan',
    'బైక్ లోన్': 'bike loan',
    'బైక్ రుణ': 'bike loan',
    'బైక్': 'bike loan',
    'హోమ్ లోన్': 'home loan',
    'ఇంటి రుణ': 'home loan',
    'ఇంటి': 'home loan',
    'ఎడ్యుకేషన్ లోన్': 'education loan',
    'విద్య రుణ': 'education loan',
    'విద్య': 'education loan',
    'పర్సనల్ లోన్': 'personal loan',
    'వ్యక్తిగత రుణ': 'personal loan',
    'వ్యక్తిగత': 'personal loan',
    'లోనికి': 'loan',
    'లోన్లు': 'loan products',
    'లోన్': 'loan',
    'రుణానికి': 'loan',
    'రుణాలు': 'loan products',
    'రుణం': 'loan',
    'రుణ': 'loan',
    'వడ్డీ రేటు': 'interest rate',
    'వడ్డీ': 'interest',
    'రేటు': 'rate',
    'అర్హత': 'eligibility',
    'ఫిర్యాదు': 'complaint',
    'భద్రత': 'security',
    'భద్రమైన': 'secure',
    'మోసం': 'fraud',
    'బదిలీ': 'transfer',
    'ట్రాన్స్‌ఫర్': 'transfer',
    'ట్రాన్స్ఫర్': 'transfer',
    'లావాదేవీ': 'transactions',
    'చెల్లింపు': 'payment',
    'పొదుపు ఖాతా': 'savings account',
    'సేవింగ్స్': 'savings account',
    'కరెంట్': 'current account',
    'చెక్కు': 'cheque',
    'జరిమానా': 'charges',
    'రుసుము': 'charges',
    'ఫీజు': 'fee',
    'నిబంధనలు': 'rules',
    'విధానం': 'policy',
    'నియమాలు': 'rules',
    'మొత్తం': 'amount',
    'లిమిట్': 'transfer limit',
    'ఓటీపీ': 'OTP verification code',
    'పిన్': 'MPIN transaction PIN',
    'ఎంపిన్': 'MPIN transaction PIN',
    'పంపు': 'send',
    'చూపించు': 'show',
    'రద్దు': 'cancel',
    'పాస్‌వర్డ్': 'password',
    'పాస్వర్డ్': 'password',
    'ఉద్యోగం': 'employment',
    'ఆదాయం': 'income',
    # Hindi (including transliterated English banking words)
    'न्यूनतम शेष': 'minimum balance',
    'मिनिमम बैलेंस': 'minimum balance',
    'औसत शेष': 'average balance',
    'बैलेंस': 'balance',
    'शेष': 'balance',
    'खाता': 'account',
    'अकाउंट': 'account',
    'बैंक': 'bank',
    'केवाईसी': 'KYC identity proof address proof PAN documents',
    'के वाई सी': 'KYC identity proof address proof PAN documents',
    'डॉक्यूमेंट्स': 'required documents',
    'डॉक्यूमेंट': 'required documents',
    'कागजात': 'required documents',
    'कागज': 'required documents',
    'दस्तावेज़': 'required documents',
    'दस्तावेज': 'documents',
    'पत्र': 'document',
    'गोल्ड लोन': 'gold loan',
    'गोल्ड': 'gold loan',
    'सोना': 'gold loan',
    'सोने': 'gold loan',
    'कार लोन': 'car loan',
    'कार': 'car loan',
    'बाइक लोन': 'bike loan',
    'बाइक': 'bike loan',
    'होम लोन': 'home loan',
    'घर': 'home loan',
    'एजुकेशन लोन': 'education loan',
    'शिक्षा': 'education loan',
    'पर्सनल लोन': 'personal loan',
    'व्यक्तिगत': 'personal loan',
    'लोन': 'loan',
    'ऋण': 'loan',
    'ब्याज दर': 'interest rate',
    'ब्याज': 'interest',
    'दर': 'rate',
    'पात्रता': 'eligibility',
    'शिकायत': 'complaint',
    'सुरक्षा': 'security',
    'सुरक्षित': 'secure',
    'धोखाधड़ी': 'fraud',
    'ट्रांसफर': 'transfer',
    'लेनदेन': 'transactions',
    'भुगतान': 'payment',
    'बचत खाता': 'savings account',
    'सेविंग्स': 'savings account',
    'करेंट': 'current account',
    'चेक': 'cheque',
    'शुल्क': 'charges',
    'फीस': 'fee',
    'नियम': 'rules',
    'नीति': 'policy',
    'राशि': 'amount',
    'लिमिट': 'transfer limit',
    'ओटीपी': 'OTP verification code',
    'पिन': 'MPIN transaction PIN',
    'एमपिन': 'MPIN transaction PIN',
    'भेजो': 'send',
    'दिखाओ': 'show',
    'रद्द': 'cancel',
    'पासवर्ड': 'password',
    'उपयोग': 'employment',
    'आय': 'income',
}

TRANSLATION_PROMPT = (
    'Translate the customer\'s banking question into English. Reply with the English '
    'translation only - no explanation, no quotes, no answer to the question. Keep '
    'amounts, percentages and document names exactly as they are.'
)


def expand_terms(text):
    """Append the English wording of every banking term found in ``text``."""
    text = text or ''
    words = []
    for term, english in TERM_MAP.items():
        if term in text and english not in words:
            words.append(english)
    return ' '.join(words)


def to_english(text, lang='en'):
    """English wording of a Telugu or Hindi question.

    Uses the language model when one is configured and always falls back to the
    bilingual term bridge, so retrieval keeps working offline.
    """
    text = (text or '').strip()
    if not text:
        return ''
    if lang == 'en':
        return text
    translated = ''
    if llm.is_configured():
        try:
            reply, _error = llm.chat(
                [
                    {'role': 'system', 'content': TRANSLATION_PROMPT},
                    {'role': 'user', 'content': text},
                ],
                max_tokens=160,
                temperature=0.0,
            )
            translated = (reply or '').strip().strip('"')
        except Exception:
            translated = ''
    bridge = expand_terms(text)
    parts = [part for part in (translated, bridge) if part]
    return ' '.join(dict.fromkeys(parts))
