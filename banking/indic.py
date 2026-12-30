"""Indic script transliteration and phonetic matching utilities for AURIS Bank.

Provides bidirectional transliteration between Telugu, Devanagari (Hindi),
and Latin/English scripts, allowing customers to speak or type beneficiary
names in any script while matching registered bank accounts seamlessly.
"""

import re

TELUGU_VOWELS = {
    'అ': 'a', 'ఆ': 'aa', 'ఇ': 'i', 'ఈ': 'ee', 'ఉ': 'u', 'ఊ': 'oo',
    'ఋ': 'ri', 'ౠ': 'ri', 'ఎ': 'e', 'ఏ': 'e', 'ఐ': 'ai',
    'ఒ': 'o', 'ఓ': 'o', 'ఔ': 'au',
}

TELUGU_CONSONANTS = {
    'క': 'k', 'ఖ': 'kh', 'గ': 'g', 'ఘ': 'gh', 'ఙ': 'ng',
    'చ': 'ch', 'ఛ': 'chh', 'జ': 'j', 'ఝ': 'jh', 'ఞ': 'ny',
    'ట': 't', 'ఠ': 'th', 'డ': 'd', 'ఢ': 'dh', 'ణ': 'n',
    'త': 't', 'థ': 'th', 'ద': 'd', 'ధ': 'dh', 'న': 'n',
    'ప': 'p', 'ఫ': 'ph', 'బ': 'b', 'భ': 'bh', 'మ': 'm',
    'య': 'y', 'ర': 'r', 'ల': 'l', 'వ': 'v', 'శ': 'sh',
    'ష': 'sh', 'స': 's', 'హ': 'h', 'ళ': 'l', 'క్ష': 'ksh', 'ఱ': 'r',
}

TELUGU_MATRAS = {
    'ా': 'a', 'ి': 'i', 'ీ': 'ee', 'ు': 'u', 'ూ': 'oo',
    'ృ': 'ri', 'ౄ': 'ri', 'ె': 'e', 'ే': 'e', 'ై': 'ai',
    'ొ': 'o', 'ో': 'o', 'ౌ': 'au',
}

DEVANAGARI_VOWELS = {
    'अ': 'a', 'आ': 'aa', 'इ': 'i', 'ई': 'ee', 'उ': 'u', 'ऊ': 'oo',
    'ऋ': 'ri', 'ए': 'e', 'ऐ': 'ai', 'ओ': 'o', 'औ': 'au',
}

DEVANAGARI_CONSONANTS = {
    'क': 'k', 'ख': 'kh', 'ग': 'g', 'घ': 'gh', 'ङ': 'ng',
    'च': 'ch', 'छ': 'chh', 'ज': 'j', 'झ': 'jh', 'ञ': 'ny',
    'ट': 't', 'ठ': 'th', 'ड': 'd', 'ढ': 'dh', 'ण': 'n',
    'त': 't', 'थ': 'th', 'द': 'd', 'ध': 'dh', 'न': 'n',
    'प': 'p', 'फ': 'ph', 'ब': 'b', 'भ': 'bh', 'म': 'm',
    'य': 'y', 'र': 'r', 'ल': 'l', 'व': 'v', 'श': 'sh',
    'ष': 'sh', 'स': 's', 'ह': 'h', 'क्ष': 'ksh', 'ज्ञ': 'gy',
}

DEVANAGARI_MATRAS = {
    'ा': 'a', 'ि': 'i', 'ी': 'ee', 'ु': 'u', 'ू': 'oo',
    'ृ': 'ri', 'े': 'e', 'ै': 'ai', 'ो': 'o', 'ौ': 'au',
}


def is_indic(text):
    """Return True if text contains Telugu or Devanagari characters."""
    return bool(re.search(r'[\u0C00-\u0C7F\u0900-\u097F]', str(text or '')))


def indic_to_latin(text):
    """Convert Telugu or Devanagari text into natural Latin/English representation."""
    text = str(text or '').strip()
    out = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in TELUGU_VOWELS:
            out.append(TELUGU_VOWELS[c])
            i += 1
        elif c in TELUGU_CONSONANTS:
            cons = TELUGU_CONSONANTS[c]
            if i + 1 < n:
                nxt = text[i + 1]
                if nxt == '్':  # virama
                    out.append(cons)
                    i += 2
                    continue
                elif nxt in TELUGU_MATRAS:
                    out.append(cons + TELUGU_MATRAS[nxt])
                    i += 2
                    continue
                elif nxt == 'ం':  # anusvara
                    out.append(cons + 'am')
                    i += 2
                    continue
            out.append(cons + 'a')
            i += 1
        elif c in DEVANAGARI_VOWELS:
            out.append(DEVANAGARI_VOWELS[c])
            i += 1
        elif c in DEVANAGARI_CONSONANTS:
            cons = DEVANAGARI_CONSONANTS[c]
            if i + 1 < n:
                nxt = text[i + 1]
                if nxt == '्':  # virama
                    out.append(cons)
                    i += 2
                    continue
                elif nxt in DEVANAGARI_MATRAS:
                    out.append(cons + DEVANAGARI_MATRAS[nxt])
                    i += 2
                    continue
                elif nxt in ('ं', 'ँ'):  # anusvara
                    out.append(cons + 'am')
                    i += 2
                    continue
            out.append(cons + 'a')
            i += 1
        elif c in ('ం', 'ं', 'ँ'):
            out.append('m')
            i += 1
        elif c in ('ః', 'ः'):
            out.append('h')
            i += 1
        elif c in ('్', '्'):
            i += 1
        else:
            out.append(c)
            i += 1

    res = ''.join(out).lower()
    words = res.split()
    cleaned = []
    for w in words:
        if len(w) > 3 and w.endswith('a') and not w.endswith(('aa', 'ya', 'ia', 'shma')):
            w = w[:-1]
        cleaned.append(w)
    return ' '.join(cleaned)


def phonetic_key(text):
    """Normalize spelling variants across Telugu, Hindi, and English transliterations."""
    s = indic_to_latin(text).lower()
    s = re.sub(r'[^a-z0-9]', '', s)
    s = s.replace('ee', 'i').replace('oo', 'u').replace('aa', 'a')
    s = s.replace('w', 'v').replace('y', 'i')
    s = s.replace('bh', 'b').replace('dh', 'd').replace('th', 't')
    s = s.replace('ph', 'f').replace('kh', 'k').replace('gh', 'g')
    s = s.replace('jh', 'j').replace('sh', 's').replace('ch', 'c')
    s = s.replace('c', 'k').replace('q', 'k').replace('x', 'ks')
    # Collapse duplicate vowels
    s = re.sub(r'([aeiou])\1+', r'\1', s)
    return s


def find_beneficiary_matches(query_name, beneficiaries):
    """Match a spoken/typed beneficiary name (in Telugu, Hindi, or English) against a list of Beneficiary objects."""
    if not query_name:
        return []

    q_raw = query_name.strip()
    # Strip common Telugu/Hindi honorifics and postpositions (both script and transliterated)
    q_clean = re.sub(
        r'(?:\s+)?(?:గారికి|గారు|గారి|కి|కు|కో|లో|కోసం|ఖాతా|అకౌంట్|को|के लिए|केलिए|जी|साहब|'
        r'\bgariki\b|\bgari\b|\bki\b|\bku\b|\bko\b|\bkosam\b|\baccount\b|\bacc\b|gariki|ki|ku|ko)$',
        '', q_raw, flags=re.IGNORECASE
    ).strip()

    if not q_clean:
        q_clean = q_raw

    # 1. Direct match on English or verbatim text
    direct = [
        b for b in beneficiaries
        if b.name.strip().lower() == q_clean.lower()
        or (b.nickname and b.nickname.strip().lower() == q_clean.lower())
    ]
    if direct:
        return direct

    # Direct substring match
    direct_sub = [
        b for b in beneficiaries
        if q_clean.lower() in b.name.strip().lower()
        or (b.nickname and q_clean.lower() in b.nickname.strip().lower())
    ]
    if direct_sub:
        return direct_sub

    # 2. Transliteration to Latin
    q_lat = indic_to_latin(q_clean).lower()
    q_tokens = [t for t in q_lat.split() if len(t) >= 2]
    if not q_tokens:
        q_tokens = [q_lat]

    # Exact match on full transliterated name
    exact_lat = [
        b for b in beneficiaries
        if b.name.strip().lower() == q_lat
        or (b.nickname and b.nickname.strip().lower() == q_lat)
    ]
    if exact_lat:
        return exact_lat

    # Match on first token (e.g. 'ravi' matches 'Ravi Kumar')
    first_token_matches = [
        b for b in beneficiaries
        if b.name.strip().lower().split()[0] == q_tokens[0]
        or (b.nickname and b.nickname.strip().lower() == q_tokens[0])
    ]
    if len(first_token_matches) == 1:
        return first_token_matches
    if len(first_token_matches) > 1 and len(q_tokens) > 1:
        second_token_matches = [
            b for b in first_token_matches
            if len(b.name.strip().lower().split()) > 1
            and b.name.strip().lower().split()[1] == q_tokens[1]
        ]
        if second_token_matches:
            return second_token_matches
        return first_token_matches

    # 3. Phonetic matching
    q_phone_first = phonetic_key(q_tokens[0])
    phone_first_matches = [
        b for b in beneficiaries
        if phonetic_key(b.name.split()[0]) == q_phone_first
        or (b.nickname and phonetic_key(b.nickname) == q_phone_first)
    ]
    if len(phone_first_matches) == 1:
        return phone_first_matches
    if len(phone_first_matches) > 1 and len(q_tokens) > 1:
        q_phone_second = phonetic_key(q_tokens[1])
        second_matches = [
            b for b in phone_first_matches
            if len(b.name.split()) > 1
            and phonetic_key(b.name.split()[1]) == q_phone_second
        ]
        if second_matches:
            return second_matches
        return phone_first_matches

    # 4. Broad phonetic substring match
    q_phone = phonetic_key(q_lat)
    broad = []
    for b in beneficiaries:
        b_name_phone = phonetic_key(b.name)
        b_nick_phone = phonetic_key(b.nickname or '')
        if (q_phone and q_phone in b_name_phone) or (b_name_phone and b_name_phone in q_phone):
            broad.append(b)
        elif b_nick_phone and (q_phone in b_nick_phone or b_nick_phone in q_phone):
            broad.append(b)
        elif any(q_phone == phonetic_key(part) for part in b.name.split()):
            broad.append(b)

    return broad
