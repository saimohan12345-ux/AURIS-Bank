"""Deterministic intent + entity extraction for banking voice commands.

This is intentionally rule based: it always produces the same structured
result for the same sentence and cannot be talked into executing anything.
The parsed intent is *never* authorization - the banking service re-validates
every field before preparing or executing a transfer.

Vocabularies cover English, Hindi (Devanagari) and Telugu so the browser can
recognise speech in any of the three languages without changing routing.
"""

import re
from dataclasses import dataclass, field
from decimal import Decimal

INTENTS = [
    'CHECK_BALANCE',
    'TRANSFER_MONEY',
    'SET_TRANSFER_LIMIT',
    'CHECK_TRANSFER_LIMIT',
    'GET_RECENT_TRANSACTIONS',
    'GET_ACCOUNT_STATEMENT',
    'CHECK_LOAN_ELIGIBILITY',
    'APPLY_FOR_LOAN',
    'CHECK_LOAN_STATUS',
    'CHANGE_PASSWORD',
    'RESET_PASSWORD',
    'UPDATE_PROFILE',
    'GET_BANKING_INFORMATION',
    'GET_TRANSACTION_STATUS',
    'CANCEL_PENDING_TRANSACTION',
    'GET_SECURITY_ALERTS',
    'REPORT_DISPUTE',
    'CHECK_DISPUTES',
    'GET_TRANSACTION_ADVICE',
    'HELP',
    'UNKNOWN_INTENT',
]

UNITS = {
    'zero': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6,
    'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12,
    'thirteen': 13, 'fourteen': 14, 'fifteen': 15, 'sixteen': 16, 'seventeen': 17,
    'eighteen': 18, 'nineteen': 19,
    # Hindi units
    'एक': 1, 'दो': 2, 'तीन': 3, 'चार': 4, 'पाँच': 5, 'पांच': 5, 'छह': 6, 'छः': 6,
    'सात': 7, 'आठ': 8, 'नौ': 9, 'दस': 10, 'ग्यारह': 11, 'बारह': 12, 'तेरह': 13,
    'चौदह': 14, 'पंद्रह': 15, 'सोलह': 16, 'सत्रह': 17, 'अठारह': 18, 'उन्नीस': 19,
    # Telugu units
    'ఒకటి': 1, 'ఒక': 1, 'రెండు': 2, 'మూడు': 3, 'నాలుగు': 4, 'ఐదు': 5,
    'ఆరు': 6, 'ఏడు': 7, 'ఎనిమిది': 8, 'తొమ్మిది': 9, 'పది': 10,
    'పదకొండు': 11, 'పన్నెండు': 12, 'పదమూడు': 13, 'పద్నాలుగు': 14,
    'పదిహేను': 15, 'పదహారు': 16, 'పదిహేడు': 17, 'పద్దెనిమిది': 18,
    'పంతొమ్మిది': 19,
}
TENS = {
    'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60,
    'seventy': 70, 'eighty': 80, 'ninety': 90,
    # Hindi tens
    'बीस': 20, 'तीस': 30, 'चालीस': 40, 'पचास': 50, 'साठ': 60, 'सत्तर': 70,
    'अस्सी': 80, 'नब्बे': 90,
    # Telugu tens
    'ఇరవై': 20, 'ముప్పై': 30, 'నలభై': 40, 'యాభై': 50, 'అరవై': 60,
    'డెబ్భై': 70, 'ఎనభై': 80, 'తొంభై': 90,
}
SCALES = {
    'hundred': 100, 'thousand': 1000, 'lakh': 100000, 'lakhs': 100000,
    'crore': 10000000, 'crores': 10000000,
    # Hindi scales
    'सौ': 100, 'हज़ार': 1000, 'हजार': 1000, 'लाख': 100000, 'करोड़': 10000000,
    'करोड़ों': 10000000,
    # Telugu scales (including common plural forms produced by speech)
    'వంద': 100, 'వందలు': 100, 'వందల': 100, 'వేయి': 1000, 'వెయ్యి': 1000, 'సావిరం': 1000, 'వేల': 1000,
    'వేలు': 1000, 'లక్ష': 100000, 'లక్షల': 100000, 'లక్షలు': 100000,
    'కోటి': 10000000, 'కోట్ల': 10000000, 'కోట్లు': 10000000,
}
NUMBER_WORDS = set(UNITS) | set(TENS) | set(SCALES) | {'and', 'और', 'మరియు'}

# Digits or spoken number words, used to spot "name + amount" patterns.
_NUM_ALT = '|'.join(sorted((re.escape(word) for word in NUMBER_WORDS), key=len, reverse=True))

LOAN_KEYWORDS = {
    'bike': 'BIKE', 'two wheeler': 'BIKE', 'motorcycle': 'BIKE',
    'car': 'CAR', 'four wheeler': 'CAR',
    'home': 'HOME', 'house': 'HOME',
    'education': 'EDUCATION', 'student': 'EDUCATION',
    'personal': 'PERSONAL',
    # Hindi
    'बाइक': 'BIKE', 'दोपहिया': 'BIKE', 'मोटरसाइकिल': 'BIKE',
    'कार': 'CAR', 'चारपहिया': 'CAR',
    'घर': 'HOME', 'मकान': 'HOME', 'गृह': 'HOME',
    'शिक्षा': 'EDUCATION', 'विद्यार्थी': 'EDUCATION',
    'व्यक्तिगत': 'PERSONAL',
    # Telugu
    'బైక్': 'BIKE', 'బైక్ రుణం': 'BIKE',
    'కారు': 'CAR', 'కారు రుణం': 'CAR',
    'ఇంటి': 'HOME', 'ఇంటి రుణం': 'HOME', 'గృహ': 'HOME',
    'విద్య': 'EDUCATION', 'విద్యా': 'EDUCATION',
    'వ్యక్తిగత': 'PERSONAL',
}

POLICY_KEYWORDS = (
    'minimum balance', 'documents', 'document', 'interest rate', 'interest',
    'charges', 'charge', 'fee', 'kyc', 'policy', 'rules', 'limit', 'limits',
    'difference between', 'what is', 'how do i', 'how can i', 'why did',
    'why was', 'penalty', 'emi', 'tenure', 'eligible', 'eligibility',
    'complaint', 'dispute', 'fraud', 'safe', 'safety', 'savings account',
    'current account', 'nominee', 'cheque', 'ifsc', 'upi',
    # Hindi
    'न्यूनतम शेष', 'मिनिमम बैलेंस', 'दस्तावेज़', 'दस्तावेज', 'ब्याज दर', 'ब्याज',
    'शुल्क', 'फीस', 'नीति', 'नियम', 'सीमा', 'पेनल्टी', 'पात्रता', 'शिकायत',
    'धोखाधड़ी', 'सुरक्षित', 'सुरक्षा', 'बचत खाता', 'चेक', 'उपनाम',
    # Telugu
    'కనీస నిల్వ', 'బ్యాలెన్స్ నిల్వ', 'పత్రాలు', 'పేపర్లు', 'వడ్డీ రేటు',
    'వడ్డీ', 'రుసుము', 'ఫీజు', 'విధానం', 'నిబంధనలు', 'పరిమితి', 'జరిమానా',
    'అర్హత', 'ఫిర్యాదు', 'మోసం', 'భద్రమైన', 'భద్రత', 'పొదుపు ఖాతా', 'చెక్కు',
)

REFERENCE_RE = re.compile(r'\b([a-z]{2,6}-[a-z0-9]{8})\b', re.IGNORECASE)
# Spoken form of a reference: "TXN 3BA9 E0CF" (the browser drops the dash).
SPOKEN_REFERENCE_RE = re.compile(r'\btxn[\s\-]?([a-z0-9]{4})[\s\-]?([a-z0-9]{4})\b',
                                 re.IGNORECASE)

# Fraud / mistake reports about a transaction.
_FRAUD_RE = re.compile(
    r"(?:fraud(?:ulent)?|unauthori[sz]ed|not authori[sz]ed|did ?n[o']?t make|"
    r"i didn'?t make|not my transaction|unknown transaction|unrecogni[sz]ed|"
    r'scam|stolen|hack(?:ed)?|someone else|'
    r'धोखाधड़ी|अनधिकृत|मेरा नहीं|नहीं किया|ठगी|'
    r'మోసం|అనర్ధీకరించిన|అనర్ధకరించిన|అనర్ధకृत|నేను చేయని|నేను చేయలేదు|నా కాదు|'
    r'ధోకా|ధోకాదారి|దొంగ|హ్యాక్|తెలియని|తెలియని డబ్బు)'
)
_MISTAKE_RE = re.compile(
    r'(?:by mistake|mistaken|wrong (?:transaction|transfer|beneficiary|account)|'
    r'sent to the wrong|wrong person|reverse|undo|undo the|refund|take it back|'
    r'गलती|ग़लती|गलत|वापस|रिवर्स|उलट|'
    r'పొరపాటు|రివర్స్|వెనక్కి తీసుకో|తప్పు)'
)
_DUPLICATE_RE = re.compile(
    r'(?:duplicate|twice|double credited|credited twice|'
    r'दोबारा|डुप्लिकेट|दोहरा|'
    r'రెండుసార్లు|డुप్లికేట్)'
)
_DISPUTE_STATUS_RE = re.compile(
    r'(?:dispute status|my dispute|raised a dispute|'
    r'शिकायत की स्थिति|मेरी शिकायत|विवाद|'
    r'ఫిర్యాదు స్థితి|నా ఫిర్యాదు|వివాదం)'
)
_REPORT_DISPUTE_RE = re.compile(
    r'(?:(?:report|raise|file|open|lodge)\s+(?:a\s+|an\s+)?'
    r'(?:dispute|fraud|complaint|transaction)|chargeback|'
    r'शिकायत\s*कर|विवाद\s*(?:दर्ज|कर)|'
    r'ఫిర్యాదు\s*చే|ఫిర్యాదు\s*దాఖ)'
)

# Unicode helpers: Devanagari (Hindi) and Telugu letters/digits.
# Python's \w does not match combining vowel signs, so the script ranges
# must be added explicitly for name extraction.
_SCRIPT_RANGE = r'\u0900-\u097F\u0C00-\u0C7F'
_LETTER = rf'[\w{_SCRIPT_RANGE}]'
_NAME_CHARS = rf'[\w{_SCRIPT_RANGE} \'-]'
_DEVANAGARI_DIGITS = str.maketrans('०१२३४५६७८९', '0123456789')
_TELUGU_DIGITS = str.maketrans('౦౧౨౩౪౫౬౭౮౯', '0123456789')

_BALANCE_RE = re.compile(
    r'(?:balance|बैलेंस|बैलेंसराशि|शेष राशि|खाता शेष|संतुलन|बैलेन्स|'
    r'బ్యాలెన్స్|బ్యాలెన్స్ నిల్వ|ఖాతా నిల్వ|శేషం)'
)
_RECENT_RE = re.compile(
    r'(?:recent|last|latest|हाल|पिछले|हाल के|इటీవల|ఇటీవల|ఇటీవలి|గత)'
)
_TXN_WORD_RE = re.compile(
    r'(?:transaction|transactions|payment|payments|लेनदेन|लेन-देन|भुगतान|'
    r'లావాదేవీ|లావాదేవీలు|చెల్లింపు)'
)
_SHOW_RE = re.compile(r'(?:दिखाओ|दिखाइए|चूపించు|చూపించు|చూపించండి)')
_CANCEL_VERB_RE = re.compile(
    r'(?:cancel|abort|stop|रद्द|रोको|रोकें|स्थगित|రద్దు|ఆపు|ఆపండి)'
)
_CANCEL_OBJECT_RE = re.compile(
    r'(?:transfer|payment|transaction|it|that|लेनदेन|लेन-देन|भुगतान|ट्रांसफर|'
    r'ట్రాన్స్‌ఫర్|లావాదేవీ|చెల్లింపు)'
)
_PASSWORD_RE = re.compile(r'(?:password|passcode|पासवर्ड|पासकोड|पासवर्ड|పాస్‌వర్డ్|పాస్వర్డ్)')
_RESET_RE = re.compile(r'(?:reset|forgot|forget|lost|रीसेट|भूल गए|रिसेट|రీసెట్|మర్చిపోయా)')
_PROFILE_RE = re.compile(
    r'(?:profile|mobile number|phone number|address|प्रोफ़ाइल|प्रोफाइल|मोबाइल|पता|'
    r'ప్రొఫైల్|మొబైల్|చిరునామా)'
)
_UPDATE_RE = re.compile(
    r'(?:update|change|edit|modify|बदलें|बदलो|अपडेट|संपादित|मार्ज|మార్చు|మార్చండి|సవరించు|అప్‌డేట్)'
)
_SECURITY_RE = re.compile(
    r'(?:security alert|security alerts|login history|suspicious|login attempts|'
    r'सुरक्षा अलर्ट|सुरक्षा चेतावनी|लॉगिन इतिहास|భద్రతా హెచ్చరిక|లాగిన్ చరిత్ర)'
)
_LOAN_STATUS_RE = re.compile(
    r'(?:loan application|application status|loan status|status of my loan|'
    r'लोन आवेदन|ऋण आवेदन|लोन स्टेटस|ऋण स्थिति|'
    r'లోన్ దరఖాస్తు|రుణ దరఖాస్తు|లోన్ స్థితి|రుణ స్థితి)'
)
_LOAN_STATUS_WORD_RE = re.compile(r'(?:status|track|स्थिति|स्टेटस్|స్థితి|స్టేటస్)')
_LOAN_WORD_RE = re.compile(r'(?:loan|loans|लोन|ऋण|రుణం|రుణ|లోన్)')
_LOAN_APPLY_RE = re.compile(
    r'(?:apply|application|take|need|want|लेना|लें|चाहिए|आवेदन|माँग|'
    r'తీసుకో|కావాలి|దరఖాస్తు|కోరు)'
)
_LOAN_ELIG_Q_RE = re.compile(
    r'(?:can i get|am i|do i qualify|qualify|क्या मैं|पा सकता|पात्र हूँ|'
    r'నేను.*పొందగలనా|నేను.*అర్హ)'
)
_ELIGIBLE_RE = re.compile(r'(?:eligible|eligibility|पात्रता|पात्र|అర్హత|అర్హ)')
_STATEMENT_RE = re.compile(r'(?:statement|विवरणी|स्टेटमेंट|खाता विवरण|స్టేట్‌మెంట్|వివరణ)')
_TXN_TRACK_RE = re.compile(r'(?:status|track|स्थिति|ट्रैक్|స్థితి|ట్రాక్)')
_MIN_BALANCE_RE = re.compile(
    r'(?:minimum balance|average balance|balance requirement|maintain\w* balance|'
    r'non maintenance|monthly balance|न्यूनतम शेष|मिनिमम बैलेंस|औसत शेष|'
    r'కనీస నిల్వ|సగటు నిల్వ|బ్యాలెన్స్ నిల్వ)'
)

# Transaction-history advice: fewer / more / safer transactions.
_TXN_RE = re.compile(
    r'(?:transaction|transactions|transfer|transfers|payment|payments|'
    r'spending|money|लेनदेन|लेन-देन|लावादेवी|लावादेवीलू|'
    r'లావాదేవీ|లావాదేవీలు|'
    r'खर्च|ఖర్చు|दब्बू|దబ్బు|रुपये|रूपये|रुपया|రూపాయలు|రూపాయి)'
)
_FEWER_RE = re.compile(
    r'(?:fewer|reduce|reduction|cut down|less|minimize|consolidate|batch|'
    r'कम|घटाएँ|कमी|तग్గులను|తగ్గించు|తగ్గి|ఓపిక|కுறை|తగ్గ)'
)
_MORE_RE = re.compile(
    r'(?:more|increase|increased|additional|frequent|regular|'
    r'अधिक|बढ़ाएं|పెంచు|వెళ్లి|అధికంగా|నేਮం)'
)
_SAFER_RE = re.compile(
    r'(?:safer|secure|safety|protect|safe from|'
    r'सुरक्षित|सुरक्षा|భద్రమైన|భద్రత|సുരక్షిత)'
)
_ADVICE_RE = re.compile(
    r'(?:advice|tips|suggestions|recommend|guidance|pattern|habit|'
    r'spending pattern|transaction habit|how to|should i|how can i|'
    r'सलाह|सुझाव|సూచības|మార్గదర్శకం|పట్టణం)'
)
_HOW_MUCH_HAVE_RE = re.compile(
    r'how much (money|amount) (do i have|is in my account)'
)
_TRANSFER_VERB_RE = re.compile(
    r'(?:'
    r'send|transfer|pay|remit|give|payment|payments|make\s+payment|make\s+a\s+payment|'
    r'भेजो|भेजें|भेजना|स्थानांतरित|ट्रांसफर|पैसे भेजो|पैसे भेजें|पैसे भेजना|भुगतान|पेमेंट|'
    r'పంపు|పంపండి|పంపించు|పంపాలి|పంపుతాను|పంపాలనుకుంటున్నాను|పంపగలరా|'
    r'బదిలీ|బదిలీ\s*చేయి|బదిలీ\s*చెయ్యి|బదిలీ\s*చేయండి|బదిలీ\s*చేయాలి|'
    r'ట్రాన్స్ఫర్|ట్రాన్స్‌ఫర్|ట్రాన్స్\s*ఫర్|ట్రాన్స్ఫర్\s*చేయి|ట్రాన్స్‌ఫర్\s*చేయి|ట్రాన్స్ఫర్\s*చెయ్యి|ట్రాన్స్ఫర్\s*చేయండి|ట్రాన్స్ఫర్\s*చేయాలి|'
    r'మనీ\s*ట్రాన్స్ఫర్|మనీ\s*ట్రాన్స్‌ఫర్|'
    r'డబ్బులు\s*పంపు|డబ్బులు\s*పంపించు|డబ్బులు\s*పంపండి|డబ్బులు\s*పంపాలి|డబ్బులు\s*బదిలీ|డబ్బులు\s*ట్రాన్స్ఫర్|డబ్బులు\s*వేయి|'
    r'డబ్బు\s*పంపు|డబ్బు\s*పంపించు|డబ్బు\s*పంపాలి|డబ్బు\s*బదిలీ|'
    r'చెల్లింపు|చెల్లింపులు|చెల్లింపు\s*చేయి|చెల్లింపు\s*చేయండి|చెల్లించు|చెల్లించండి|చెల్లించాలి|'
    r'పేమెంట్|పేమెంట్స్|పేమెంట్\s*చేయి|పేమెంట్\s*చెయ్యి|పేమెంట్\s*చేయండి|పేమెంట్\s*చేయాలి|పే\s*చేయి|పే\s*చెయ్యండి|'
    r'వేయి|వెయ్యి|వేయండి|'
    r'dabulu\s*pampu|dabbulu\s*pampu|dabulu\s*transfer|dabbulu\s*transfer|'
    r'payment\s*cheyi|payment\s*chey|payment\s*cheyyi|payment\s*cheyandi|transfer\s*cheyi|transfer\s*chey|transfer\s*cheyyi|transfer\s*cheyandi|'
    r'pay\s*cheyi|pay\s*chey|pay\s*cheyyi|pay\s*cheyandi|'
    r'\bpampu\b|\bpampandi\b|\bpampinchu\b|\bpampali\b|\bpampalani\b|\bchellimpu\b|\bchellinchu\b|\bbadili\b|\bveyi\b|\bveye\b'
    r')',
    re.IGNORECASE
)
_NOT_TRANSFER_RE = re.compile(
    r'(?:'
    r'what\s+is\s+my\s+balance|check\s+balance|balance\s+enquiry|how\s+much\s+balance|'
    r'बैलेंस\s+(?:कितना|दिखाओ|बताओ|जांच)|'
    r'బ్యాలెన్స్\s+(?:ఎంత|చూపించు|తెలుసుకో)|'
    r'loan\s+policy|loan\s+document|interest\s+rate|'
    r'ऋण\s+नीति|लोन\s+दस्तावेज|'
    r'రుణ\s+విధానం|లోన్\s+పత్రాలు|'
    r'change\s+password|reset\s+password|'
    r'पासवर्ड\s+बदल|పాస్‌వర్డ్\s+మార్చు'
    r')',
    re.IGNORECASE
)
_SET_LIMIT_RE = re.compile(
    r'(?:'
    r'is\s+my\s+limit|'
    r'my\s+limit\s+is|'
    r'my\s+transfer\s+limit\s+is|'
    r'set\s+(?:my\s+)?(?:bank\s+)?(?:transfer\s+)?limit|'
    r'change\s+(?:my\s+)?(?:bank\s+)?(?:transfer\s+)?limit|'
    r'update\s+(?:my\s+)?(?:bank\s+)?(?:transfer\s+)?limit|'
    r'transfer\s+limit\s+(?:to|is)|'
    r'limit\s+(?:to|is|set)|'
    r'मेरी\s+(?:सीमा|लिमिट)|'
    r'(?:सीमा|लिमिट)\s+(?:है|निर्धारित|सेट)|'
    r'నా\s+(?:బ్యాంక్\s+|ట్రాన్స్‌ఫర్\s+|బదిలీ\s+)?(?:లిమిట్|పరిమితి)|'
    r'(?:బ్యాంక్\s+|ట్రాన్స్‌ఫర్\s+|బదిలీ\s+)?(?:లిమిట్|పరిమితి)\s*(?:సెట్|మార్చు|చేయి|చెయ్యి|ఉండాలి|గా\s*ఉంచు|పెట్టు)?|'
    r'\b(?:na|naa)\s+(?:bank\s+|transfer\s+)?limit\b|'
    r'\blimit\s*(?:is|to|set|cheyyi|pettandi|pettu)\b|'
    r'\b(?:is\s+my|na|naa)\s+limit\b'
    r')',
    re.IGNORECASE
)
_CHECK_LIMIT_RE = re.compile(
    r'(?:'
    r'what\s+is\s+my\s+(?:transfer\s+)?limit|'
    r'check\s+my\s+(?:transfer\s+)?limit|'
    r'show\s+my\s+(?:transfer\s+)?limit|'
    r'my\s+transfer\s+limit\??$|'
    r'what\s+is\s+the\s+limit|'
    r'what\s+was\s+the\s+basic\s+amount|'
    r'मेरी\s+(?:ट्रांसफर\s+)?(?:सीमा|लिमिट)\s+(?:क्या|कितनी)\s+है|'
    r'(?:ट्रांसफर\s+)?(?:सीमा|लिमिट)\s+(?:क्या|कितनी)\s+है|'
    r'నా\s+(?:బ్యాంక్\s+|ట్రాన్స్‌ఫర్\s+|బదిలీ\s+)?(?:లిమిట్|పరిమితి)\s+(?:ఎంత|ఏమిటి|ఏంటి|చెప్పు)|'
    r'(?:బ్యాంక్\s+|ట్రాన్స్‌ఫర్\s+|బదిలీ\s+)?(?:లిమిట్|పరిమితి)\s+(?:ఎంత|ఏమిటి|ఏంటి|చెప్పు)|'
    r'\b(?:what\s+is|check|show)\s+(?:my\s+)?limit\b|'
    r'\b(?:na|naa)\s+(?:transfer\s+|bank\s+)?limit\s+entha\b|'
    r'\blimit\s+entha\b'
    r')',
    re.IGNORECASE
)
_HELP_RE = re.compile(
    r'(?:help|what can you do|how do you work|commands|मदद|हेल्प|सहायता|'
    r'సహాయం|హెల్ప్)'
)
_INFO_Q_RE = re.compile(
    r'(?:what|which|how|why|where|tell|explain|documents|rate|क्या|कौन|कैसे|क्यों|कहाँ|बताओ|समझाओ|दस्तावेज़|'
    r'ఏమిటి|ఏ|ఎలా|ఎందుకు|ఎక్కడ|చెప్పు|వివరించు|పత్రాలు)'
)


@dataclass
class ParsedCommand:
    intent: str
    raw: str
    normalized: str = ''
    confidence: float = 0.6
    amount: Decimal = None
    currency: str = 'INR'
    beneficiary_name: str = ''
    loan_product: str = ''
    reference: str = ''
    dispute_reason: str = ''
    filters: dict = field(default_factory=dict)

    @property
    def requires_confirmation(self):
        return self.intent in ('TRANSFER_MONEY', 'APPLY_FOR_LOAN')

    def to_dict(self):
        return {
            'intent': self.intent,
            'confidence': self.confidence,
            'amount': str(self.amount) if self.amount is not None else None,
            'currency': self.currency,
            'beneficiary_name': self.beneficiary_name,
            'loan_product': self.loan_product,
            'reference': self.reference,
            'dispute_reason': self.dispute_reason,
            'requires_confirmation': self.requires_confirmation,
        }


def normalize(text):
    text = (text or '').lower().strip()
    text = text.translate(_DEVANAGARI_DIGITS).translate(_TELUGU_DIGITS)
    text = text.replace('\u200c', '').replace('\u200d', '')
    text = text.replace('₹', ' ₹ ')
    text = re.sub(r"[^a-z0-9₹.,\-\s'\u0900-\u097F\u0C00-\u0C7F]", ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


def _words_to_number(text):
    tokens = [t for t in re.split(r'[\s-]+', text) if t and t not in ('and', 'और', 'మరియు')]
    if not tokens or not all(t in NUMBER_WORDS or t.isdigit() for t in tokens):
        return None
    total = 0
    current = 0
    seen = False
    for token in tokens:
        if token.isdigit():
            current += int(token)
            seen = True
        elif token in UNITS:
            current += UNITS[token]
            seen = True
        elif token in TENS:
            current += TENS[token]
            seen = True
        elif token in SCALES:
            scale = SCALES[token]
            if scale == 100:
                current = (current or 1) * 100
            else:
                if token in ('వేయి', 'వెయ్యి') and current >= 100:
                    continue
                total += (current or 1) * scale
                current = 0
            seen = True
    if not seen:
        return None
    return Decimal(total + current)


DIGIT_WORDS = {
    'zero': '0', 'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5',
    'six': '6', 'seven': '7', 'eight': '8', 'nine': '9',
    'शून्य': '0', 'एक': '1', 'दो': '2', 'तीन': '3', 'चार': '4', 'पाँच': '5', 'पांच': '5',
    'छह': '6', 'छः': '6', 'सात': '7', 'आठ': '8', 'नौ': '9',
    'సున్నా': '0', 'ఒకటి': '1', 'ఒక': '1', 'రెండు': '2', 'మూడు': '3', 'నాలుగు': '4',
    'ఐదు': '5', 'ఆరు': '6', 'ఏడు': '7', 'ఎనిమిది': '8', 'తొమ్మిది': '9',
}


def extract_otp_codes(text):
    text = normalize(text)
    codes = re.findall(r'\b\d{6}\b', text)
    if codes:
        return codes
    tokens = re.split(r'[\s,]+', text)
    stream = []
    for token in tokens:
        if token in DIGIT_WORDS:
            stream.append(DIGIT_WORDS[token])
        elif token.isdigit():
            stream.append(token)
    full_digits = ''.join(stream)
    return re.findall(r'\d{6}', full_digits)


def _extract_amount(text):
    patterns = [
        r'(?:₹|rs\.?|inr)\s*([\d][\d,]*(?:\.\d{1,2})?)',
        r'\b(?:loan|amount|राशि|मोत|मात्रा|మొత్తం|డబ్బులు|డబ్బు)\s+(?:of\s+)?(?:₹|rs\.?|inr)?\s*([\d][\d,]*(?:\.\d{1,2})?)',
        r'([\d][\d,]*(?:\.\d{1,2})?)\s*(?:rupees|rupee|rs|inr|₹|रुपये|रुपया|रूपये|రూపాయలు|రూపాయి)',
        r'\b(?:send|transfer|pay|deposit|भेजो|भेजें|पैसे|పంపు|పంపించు|పంపండి|బదిలీ|పేమెంట్|చెల్లింపు)\s+(?:₹|rs\.?|inr)?\s*([\d][\d,]*(?:\.\d{1,2})?)',
        r'\b([\d][\d,]*(?:\.\d{1,2})?)\s*(?:to|for|को|केलिए|కి|కు|పంపు|పంపించు|బదిలీ|ట్రాన్స్ఫర్|ట్రాన్స్‌ఫర్|చేయి|చెయ్యి)\b',
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            try:
                value = Decimal(match.group(1).replace(',', ''))
            except Exception:
                continue
            if value > 0:
                return value.quantize(Decimal('0.01'))

    # Spoken number sequences in any supported language
    tokens = re.split(r'[\s-]+', text)
    candidates = []
    window = []
    for token in tokens + [None]:
        if token and (token in NUMBER_WORDS or token.isdigit()):
            window.append(token)
            continue
        if len(window) >= 1:
            value = _words_to_number(' '.join(window))
            if value and value > 0:
                candidates.append(value)
        window = []
    return candidates[-1] if candidates else None


_IGNORE_BENEF_WORDS = {
    'payment', 'payments', 'transfer', 'transfers', 'money', 'send', 'pay',
    'balance', 'account', 'limit', 'statement', 'loan', 'amount', 'rupees', 'rs', 'inr',
    'please', 'today', 'now', 'my account', 'me', 'myself', 'my', 'the bank',
    'पैसे', 'पैसा', 'भुगतान', 'ट्रांसफर', 'रुपये', 'रुपया', 'खाता', 'बैलेंस',
    'भेजो', 'भेजें', 'करना', 'चाहिए', 'सीमा', 'लिमिट', 'ऋण', 'लोन', 'मेरा खाता', 'मैं', 'मुझे',
    'పేమెంట్', 'పేమెంట్స్', 'పేమెంట్ చేయి', 'పేమెంట్ చేయాలి', 'చెల్లింపు', 'చెల్లింపులు',
    'చెల్లింపు చేయి', 'చెల్లింపు చేయాలి', 'చెల్లించు', 'చెల్లించండి', 'చెల్లించాలి',
    'డబ్బులు', 'డబ్బు', 'మనీ', 'రూపాయలు', 'రూపాయి', 'బదిలీ', 'బదిలీ చేయి', 'బదిలీ చేయాలి',
    'ట్రాన్స్ఫర్', 'ట్రాన్స్‌ఫర్', 'ట్రాన్స్ ఫర్', 'ట్రాన్స్ఫర్ చేయి', 'ట్రాన్స్ఫర్ చేయాలి',
    'ఖాతా', 'బ్యాలెన్స్', 'నిల్వ', 'పరిమితి', 'లిమిట్', 'స్టేట్‌మెంట్', 'రుణం', 'లోన్',
    'పంపు', 'పంపించు', 'పంపండి', 'పంపాలి', 'చేయి', 'చెయ్యి', 'చేయండి', 'చేయాలి',
    'కావాలి', 'నేను', 'నాకు', 'నా', 'నుండి', 'నుంచి', 'దయచేసి', 'నా ఖాతా',
    'cheyyi', 'chey', 'cheyandi', 'pampu', 'pampandi', 'pampinchu', 'pampali',
    'badili', 'veyi', 'veye', 'chesi', 'వేయి', 'వెయ్యి', 'dabbulu', 'dabulu',
    'rupeelu', 'rupayalu', 'transfer cheyyi', 'transfer chey',
}


def _clean_source_and_amount(t):
    t = re.sub(r'^(?:నుండి|నుంచి|నుంచీ|from|से)\s+', '', t, flags=re.IGNORECASE)
    t = re.sub(r'^(?:నా\s+)?(?:ఖాతా|అకౌంట్|బ్యాలెన్స్|account|balance)\s+(?:నుండి|నుంచి|నుంచీ|from)?\s*', '', t, flags=re.IGNORECASE)
    t = re.sub(r'^(?:मेरे\s+)?(?:खाते|अकाउंट|बैलेंस)\s+(?:से)?\s*', '', t, flags=re.IGNORECASE)
    t = re.sub(r'^(?:from\s+)?(?:my\s+)?(?:account|balance)\s*', '', t, flags=re.IGNORECASE)
    t = re.sub(r'^(?:నేను|దయచేసి|నాకు|मैं|कृपया|मुझे|i\s+want\s+to|please)\s+', '', t, flags=re.IGNORECASE)
    t = re.sub(r'^(?:₹|rs\.?|inr)?\s*[\d]+(?:\.\d{1,2})?\s*(?:రూపాయలు|రూపాయి|रुपये|रुपया|rupees|rupee|rs|inr|₹|rupayalu|rupeelu)?\s*', '', t, flags=re.IGNORECASE)
    t = re.sub(rf'^(?:{_NUM_ALT})\s*(?:రూపాయలు|రూపాయి|रुपये|रुपया|rupees|rupee|rs|inr|₹|rupayalu|rupeelu)?\s*', '', t, flags=re.IGNORECASE)
    return t.strip()


def _extract_beneficiary(text):
    cleaned = _clean_source_and_amount(text)
    name = ''

    # 1. English to/for: 'send 500 to Ravi Kumar'
    m = re.search(rf'\b(?:to|for)\s+({_LETTER}{_NAME_CHARS}{{1,50}})', cleaned)
    if m:
        name = m.group(1).strip()

    # 2. Account-linked dative: 'రవి ఖాతాకి', 'రవి అకౌంట్ కి', 'Ravi account ki', 'Ravi acc ki'
    if not name:
        m = re.search(
            rf'({_LETTER}{_NAME_CHARS}{{0,40}}?)\s+(?:ఖాతాకి|ఖాతా\s*కు|ఖాతా\s*కి|అకౌంట్‌కి|అకౌంట్\s*కి|అకౌంట్\s*కు|account\s*ki|acc\s*ki|account\s*ku)',
            cleaned, re.IGNORECASE
        )
        if m:
            name = m.group(1).strip()

    # 3. Standalone dative particle in Telugu/Hindi/Latin: 'రవి కుమార్ కి', 'రవి గారికి', 'Ravi ki', 'Ravi gariki', 'రవి కో'
    if not name:
        m = re.search(
            rf'((?:{_LETTER}(?:{_NAME_CHARS})+?))\s+(?:గారికి|గారి\s+కి|కి|కు|కోసం|కో|को|के\s*लिए|\bgariki\b|\bgari\s*ki\b|\bki\b|\bku\b|\bko\b|\bkosam\b|\bke\s*liye\b)(?:\s|$|[0-9₹.,])',
            cleaned, re.IGNORECASE
        )
        if m:
            name = m.group(1).strip()

    if not name:
        # 4. Hindi 'रवि को 500'
        m = re.search(rf'({_LETTER}{_NAME_CHARS}{{0,40}}?)\s+को(?:\s|$|[0-9₹.,])', cleaned)
        if m:
            name = m.group(1).strip()

    if not name:
        # 5. Attached dative suffix in Telugu and Latin: 'రవికి', 'ప్రియాకు', 'Raviki', 'Priyaki', 'రవిగారికి', 'సాయికి'
        m = re.search(rf'({_LETTER}[^\s0-9.,₹]*?)(?:గారికి|కి|కు)(?:\s|$|[0-9₹.,])', cleaned)
        if m:
            name = m.group(1).strip()
        else:
            m_lat = re.search(r'\b([A-Za-z]{2,30}?)(?:gariki|gari|ki|ku|ko)\b', cleaned, re.IGNORECASE)
            if m_lat:
                name = m_lat.group(1).strip()

    if not name:
        # 6. After verb: 'pay Ravi', 'send Ravi 500', 'పంపు రవి'
        m = re.search(
            rf'(?:pay|send|transfer|भेजो|भेजें|పంపు|పంపండి|పంపించు|చెల్లించు|బదిలీ\s*చేయి|వేయి|వెయ్యి)\s+({_LETTER}{_NAME_CHARS}{{1,40}})',
            cleaned
        )
        if m:
            cand = m.group(1).strip()
            if not re.search(r'^(?:money|amount|rupees|rs|inr|₹|पैसे|राशि|డబ్బులు|డబ్బు|మొత్తం|cheyyi|chey|cheyandi|pampu|pampandi|veyi|veye)', cand, re.IGNORECASE):
                name = cand

    if not name:
        # 6. Standalone name utterance when prompted "Who do you want to pay?"
        if len(cleaned.split()) <= 3 and not re.search(
            r'(?:send|pay|transfer|balance|account|limit|loan|status|'
            r'పంపు|చేయి|చెయ్యి|బదిలీ|పేమెంట్|చెల్లింపు|డబ్బు|ఖాతా|బ్యాలెన్స్|లిమిట్|పరిమితి|లోన్|రుణం|'
            r'भेजो|पैसे|खाता|बैलेंस|लिमिट|लोन)', cleaned
        ):
            name = cleaned

    if not name:
        return ''

    # Clean trailing amounts, currency words, and stopwords
    name = re.sub(rf'\s+(?:₹|rs\.?|inr)?\s*[\d]+.*$', '', name)
    name = re.sub(
        r'\s+(?:రూపాయలు|రూపాయి|रुपये|रुपया|rupees|rupee|rs|inr|₹|డబ్బులు|డబ్బు|మనీ|पैसे|rupayalu|rupeelu).*$',
        '', name, flags=re.IGNORECASE
    )
    name = re.sub(r'\s+(?:ఖాతా|అకౌంట్|account|acc)$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s+', ' ', name).strip(' .-')

    # Ignore check for false-positive banking terms
    if name.lower() in _IGNORE_BENEF_WORDS:
        return ''
    tokens = name.split()
    if all(tok.lower() in _IGNORE_BENEF_WORDS for tok in tokens):
        return ''
    return name[:100]


def _extract_loan_product(text):
    for keyword, code in LOAN_KEYWORDS.items():
        if re.search(rf'\b{re.escape(keyword)}\b', text):
            return code
    return ''


def _extract_reference(text):
    match = REFERENCE_RE.search(text)
    if match:
        return match.group(1).upper()
    spoken = SPOKEN_REFERENCE_RE.search(text)
    if spoken:
        return f'TXN-{spoken.group(1)}{spoken.group(2)}'.upper()
    return ''


def extract_amount(text):
    """Public helper for follow-up answers such as "500" alone."""
    normalized = normalize(text)
    value = _extract_amount(normalized)
    if value is None and re.fullmatch(r'[₹\s]*[\d][\d,]*(?:\.\d{1,2})?[₹\s]*', normalized):
        try:
            value = Decimal(normalized.replace('₹', '').replace(',', '').strip())
            if value > 0:
                return value.quantize(Decimal('0.01'))
        except Exception:
            pass
    return value


def extract_beneficiary(text):
    return _extract_beneficiary(normalize(text))


def classify(raw_text):
    raw = (raw_text or '').strip()
    text = normalize(raw)
    command = ParsedCommand(intent='UNKNOWN_INTENT', raw=raw, normalized=text)

    if not text:
        return command

    if _HELP_RE.search(text):
        command.intent = 'HELP'
        command.confidence = 0.95
        return command

    # Fraud / mistake reports about one of the customer's own transactions.
    # Checked before the status and cancel rules, because "reverse this
    # transfer" is a dispute, not a cancellation of a pending transfer.
    if (_FRAUD_RE.search(text) or _MISTAKE_RE.search(text) or _DUPLICATE_RE.search(text)
            or _REPORT_DISPUTE_RE.search(text)):
        command.intent = 'REPORT_DISPUTE'
        command.confidence = 0.92
        command.reference = _extract_reference(text)
        if _DUPLICATE_RE.search(text):
            command.dispute_reason = 'DUPLICATE'
        elif _FRAUD_RE.search(text):
            command.dispute_reason = 'FRAUD'
        elif _MISTAKE_RE.search(text):
            command.dispute_reason = 'MISTAKE'
        else:
            command.dispute_reason = ''
        return command

    if _DISPUTE_STATUS_RE.search(text):
        command.intent = 'CHECK_DISPUTES'
        command.confidence = 0.9
        return command

    if _CANCEL_VERB_RE.search(text) and _CANCEL_OBJECT_RE.search(text):
        command.intent = 'CANCEL_PENDING_TRANSACTION'
        command.confidence = 0.9
        return command

    if _PASSWORD_RE.search(text):
        if _RESET_RE.search(text):
            command.intent = 'RESET_PASSWORD'
        else:
            command.intent = 'CHANGE_PASSWORD'
        command.confidence = 0.95
        return command

    if _CHECK_LIMIT_RE.search(text):
        command.intent = 'CHECK_TRANSFER_LIMIT'
        command.confidence = 0.95
        return command

    if _SET_LIMIT_RE.search(text) or (re.search(r'(?:\blimit\b|सीमा|పరిమితి|లిమిట్)', text) and _extract_amount(text)):
        amt = _extract_amount(text)
        if amt:
            command.intent = 'SET_TRANSFER_LIMIT'
            command.amount = amt
            command.confidence = 0.95
            return command
        else:
            command.intent = 'CHECK_TRANSFER_LIMIT'
            command.confidence = 0.90
            return command

    if _PROFILE_RE.search(text) and _UPDATE_RE.search(text):
        command.intent = 'UPDATE_PROFILE'
        command.confidence = 0.9
        return command

    if _SECURITY_RE.search(text):
        command.intent = 'GET_SECURITY_ALERTS'
        command.confidence = 0.9
        return command

    command.loan_product = _extract_loan_product(text)

    if _LOAN_STATUS_RE.search(text) or (
        _LOAN_STATUS_WORD_RE.search(text) and _LOAN_WORD_RE.search(text)
    ):
        command.intent = 'CHECK_LOAN_STATUS'
        command.confidence = 0.92
        return command

    _LOAN_INFO_RE = re.compile(
        r'(?:documents|document|दस्तावेज़|दस्तावेज|कौन से|कौन सा|क्या चाहिए|'
        r'పత్రాలు|పేపర్లు|ఏ పత్రాలు|ఏమి కావాలి|ఏమికావాలి)'
    )
    if (_LOAN_APPLY_RE.search(text) and _LOAN_WORD_RE.search(text)
            and not _LOAN_INFO_RE.search(text)):
        command.intent = 'APPLY_FOR_LOAN'
        command.confidence = 0.9
        command.amount = _extract_amount(text)
        return command

    if _ELIGIBLE_RE.search(text) or (
        _LOAN_WORD_RE.search(text) and _LOAN_ELIG_Q_RE.search(text)
    ):
        command.intent = 'CHECK_LOAN_ELIGIBILITY'
        command.confidence = 0.9
        return command

    if _RECENT_RE.search(text) and _TXN_WORD_RE.search(text):
        command.intent = 'GET_RECENT_TRANSACTIONS'
        command.confidence = 0.92
        return command

    if _SHOW_RE.search(text) and _TXN_WORD_RE.search(text):
        command.intent = 'GET_RECENT_TRANSACTIONS'
        command.confidence = 0.9
        return command

    if _STATEMENT_RE.search(text):
        command.intent = 'GET_ACCOUNT_STATEMENT'
        command.confidence = 0.92
        return command

    if _TXN_TRACK_RE.search(text) and (
        _TRANSFER_VERB_RE.search(text) or _TXN_WORD_RE.search(text)
        or re.search(r'(?:transfer|transaction|payment|ट्रांसफर|लेनदेन|ట్రాన్స్‌ఫర్|లావాదేవీ|చెల్లింపు)', text)
    ):
        if re.search(r'(?:transfer|transaction|payment|ट्रांसफर|लेनदेन|भुगतान|ట్రాన్స్‌ఫర్|లావాదేవీ|చెల్లింపు)', text):
            command.intent = 'GET_TRANSACTION_STATUS'
            command.confidence = 0.9
            command.reference = _extract_reference(text)
            return command

    if _MIN_BALANCE_RE.search(text):
        command.intent = 'GET_BANKING_INFORMATION'
        command.confidence = 0.85
        return command

    transfer_verb = _TRANSFER_VERB_RE.search(text)
    amount_found = _extract_amount(text)
    beneficiary_found = _extract_beneficiary(text)

    # Transfer with amount or beneficiary always takes precedence over balance mentions
    if (transfer_verb and (amount_found or beneficiary_found)) or (amount_found and beneficiary_found):
        command.intent = 'TRANSFER_MONEY'
        command.confidence = 0.95
        command.amount = amount_found
        command.beneficiary_name = beneficiary_found
        return command

    if _BALANCE_RE.search(text) or _HOW_MUCH_HAVE_RE.search(text):
        command.intent = 'CHECK_BALANCE'
        command.confidence = 0.96
        return command

    if transfer_verb and not _NOT_TRANSFER_RE.search(text):
        command.intent = 'TRANSFER_MONEY'
        command.confidence = 0.88
        command.amount = amount_found
        command.beneficiary_name = beneficiary_found
        return command

    if _LOAN_WORD_RE.search(text) and _INFO_Q_RE.search(text):
        command.intent = 'GET_BANKING_INFORMATION'
        command.confidence = 0.8
        return command

    # Transaction-history advice: fewer / more / safer transactions.
    if _TXN_RE.search(text):
        fewer = bool(_FEWER_RE.search(text))
        more = bool(_MORE_RE.search(text))
        safer = bool(_SAFER_RE.search(text))
        general = bool(_ADVICE_RE.search(text))
        if fewer or more or safer or general:
            command.intent = 'GET_TRANSACTION_ADVICE'
            command.confidence = 0.85
            command.filters = {
                'want_fewer': fewer,
                'want_more': more,
                'want_safer': safer,
                'want_general': general or not (fewer or more or safer),
            }
            return command

    if any(keyword in text for keyword in POLICY_KEYWORDS) or text.endswith('?'):
        command.intent = 'GET_BANKING_INFORMATION'
        command.confidence = 0.7
        return command

    return command
