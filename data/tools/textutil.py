"""Text keys shared by the data builder and the ambiguity checker."""
import re, unicodedata

TONES = {'̀': '1', '́': '2', '̉': '3', '̃': '4', '̣': '5'}
TONE_CHARS = {v: k for k, v in TONES.items()}

def nfc(s):
    return unicodedata.normalize('NFC', s)

def toks(s):
    return re.findall(r'\w+', nfc(s).lower())

def acc_tok(t):
    """Syllable key that keeps vowel marks and tone, but ignores tone-mark placement (hoà == hòa)."""
    d = unicodedata.normalize('NFD', t)
    tone = ''.join(TONES[c] for c in d if c in TONES)
    base = unicodedata.normalize('NFC', ''.join(c for c in d if c not in TONES))
    return base + tone

def fold_tok(t):
    d = unicodedata.normalize('NFD', t.replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(c for c in d if not unicodedata.combining(c))

def key(s, mode):
    ts = toks(s)
    if mode == 'acc':
        return ' '.join(acc_tok(t) for t in ts)
    if mode == 'fold':
        return ' '.join(fold_tok(t) for t in ts)
    if mode == 'nospace':
        return ''.join(fold_tok(t) for t in ts)
    raise ValueError(mode)

def fold(s):
    """Accent-free, lowercase, single-spaced string (for edit distances)."""
    return key(s, 'fold')

def strip_accents_keep_case(s):
    s = nfc(s).replace('đ', 'd').replace('Đ', 'D')
    d = unicodedata.normalize('NFD', s)
    return unicodedata.normalize('NFC', ''.join(c for c in d if not unicodedata.combining(c)))
