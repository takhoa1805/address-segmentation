"""Generate noisy address test cases whose expected answer is unique.

Every case is built from a real (street, ward, province) triple, so the expected answer is known by construction.
Noise is then applied, and each case must pass the ambiguity checker:
  * every noised component (typo, abbreviation, glued, dropped letter) must still be strictly closer to its
    true entry than to ANY other entry of ANY list (edit-distance margin >= 2 on accent-free text);
  * the whole string is parsed against all three lists: every way to read the string must give the same output
    as the expected answer. Cases that only resolve with an order prior or with real-world hierarchy are kept
    apart in hard.json; anything still ambiguous is discarded.
"""
import sys, os, re, json, random, collections, itertools, unicodedata
sys.path.insert(0, os.path.dirname(__file__))
from textutil import nfc, toks, key, fold, acc_tok, fold_tok, strip_accents_keep_case, TONES
from rapidfuzz.distance import Levenshtein
from rapidfuzz import process

HERE = os.path.dirname(__file__)
db = json.load(open(os.path.join(HERE, '..', 'build', 'db.json'), encoding='utf-8'))
E = sys.argv[1]
OUT = sys.argv[2]
rng = random.Random(2611)

L = db['lists']['full']
LISTS = {'province': L['province'], 'ward': L['ward'], 'street': L['street']}
SET = {k: set(v) for k, v in LISTS.items()}
PUBSET = {k: set(v) for k, v in db['lists']['public'].items()}
EXTSET = {k: set(v) for k, v in db['lists']['extended'].items()}
UNITS = db['units']
PROV_TYPE = {u['province']: u['province_type'] for u in UNITS}
WARD_TYPE = {(u['province'], u['ward']): u['ward_type'] for u in UNITS}
PAIRS = set(WARD_TYPE)
TRIPLES = db['triples']
TRIPLE_SET = {(t['street'], t['ward'], t['province']) for t in TRIPLES}
STREET_PROV = {(t['street'], t['province']) for t in TRIPLES}
HELDOUT = set(db['heldout'])

NORTH = {'Hà Nội', 'Hải Phòng', 'Quảng Ninh', 'Bắc Ninh', 'Hưng Yên', 'Ninh Bình', 'Thái Nguyên', 'Phú Thọ', 'Lào Cai',
         'Lạng Sơn', 'Cao Bằng', 'Tuyên Quang', 'Điện Biên', 'Lai Châu', 'Sơn La', 'Thanh Hóa', 'Nghệ An', 'Hà Tĩnh'}
KIET = {'Đà Nẵng', 'Huế'}

# ---------------------------------------------------------------- indexes
INDEX = {m: collections.defaultdict(set) for m in ('acc', 'fold', 'nospace')}
ALL_ENTRIES = []
for slot, lst in LISTS.items():
    for e in lst:
        ALL_ENTRIES.append((slot, e))
        for m in INDEX:
            INDEX[m][key(e, m)].add((slot, e))
MAXLEN = max(len(toks(e)) for _, e in ALL_ENTRIES)
FOLD_CHOICES = [fold(e) for _, e in ALL_ENTRIES]

def nearest_others(q, truth_fold, cutoff):
    """Entries (other than those whose fold == truth_fold) within edit distance <= cutoff of q."""
    res = process.extract(q, FOLD_CHOICES, scorer=Levenshtein.distance, score_cutoff=cutoff, limit=None)
    return [(ALL_ENTRIES[i], d) for _, d, i in res if FOLD_CHOICES[i] != truth_fold]

def unique_fold(entry):
    """True if no other entry in any list shares this entry's accent-free key with a different string."""
    return all(e == entry for _, e in INDEX['fold'][key(entry, 'fold')])

def recoverable(noised, truth, extra_margin=2):
    """noised text must be strictly closer to truth than to anything else (accent-free Levenshtein)."""
    q, t = fold(noised), fold(truth)
    if not q or q == t:
        return False, None
    if INDEX['acc'].get(key(noised, 'acc')) or INDEX['fold'].get(key(noised, 'fold')):
        return False, None                          # noised text is itself another real entry
    d = Levenshtein.distance(q, t)
    if not unique_fold(truth):
        return False, None
    if nearest_others(q, t, d + extra_margin - 1):
        return False, None
    return True, d

# ---------------------------------------------------------------- pieces
class Comp:
    """One address component: slot, truth entry (or None when not in list), surface text, prefix, house number."""
    def __init__(self, slot, truth, text, known=False):
        self.slot, self.truth, self.text, self.known = slot, truth, text, known
        self.prefix = ''          # e.g. 'P.' ; glue decides if a space follows
        self.glue = False
        self.lead = []            # house number / alley pieces before a street

def build_pieces(comps, seps):
    pieces = []
    for i, c in enumerate(comps):
        if i:
            pieces.append(('sep', seps[i - 1], None))
        for t in c.lead:
            pieces.append(('num', t, None)); pieces.append(('sp', ' ', None))
        if c.prefix:
            pieces.append(('pfx', c.prefix, c.slot))
            if not c.glue:
                pieces.append(('sp', ' ', None))
        pieces.append(('name', c.text, c))
    return pieces

def render(pieces, case=None, accents=True, nfd=False):
    out = []
    for kind, txt, _ in pieces:
        t = txt
        if not accents and kind != 'sep':
            t = strip_accents_keep_case(t)
        if case == 'lower': t = t.lower()
        elif case == 'upper': t = t.upper()
        out.append(t)
    s = ''.join(out)
    s = re.sub(r'(?<! ) {3,}', '  ', s)
    s = s.strip()
    return unicodedata.normalize('NFD', s) if nfd else s

# ---------------------------------------------------------------- checker
BOUNDARY = re.compile(r'[,;|]|\s-\s')
def parse_check(pieces, expected, mode, canonical_order):
    """Return 'unambiguous' | 'order_prior' | 'hierarchy' | None (reject)."""
    tokens, tag = [], []            # tag: (kind, slot_of_prefix, comp, segment)
    seg = 0
    for kind, txt, ref in pieces:
        if kind == 'sep':
            if BOUNDARY.search(txt): seg += 1
            continue
        if kind == 'sp': continue
        for t in toks(txt):
            tokens.append(t); tag.append((kind, ref if kind == 'pfx' else None, ref if kind == 'name' else None, seg))
    kf = acc_tok if mode == 'acc' else fold_tok
    keys = [kf(t) for t in tokens]
    n = len(tokens)
    matches = []                    # (i, j, slot, entry)
    for i in range(n):
        for j in range(i + 1, min(n, i + MAXLEN) + 1):
            if tag[j - 1][3] != tag[i][3]: break
            for slot, e in INDEX[mode].get(' '.join(keys[i:j]), ()):
                matches.append((i, j, slot, e))
    # known spans (noised components that were validated as recoverable)
    comp_span = {}
    for idx, (kind, _, comp, _) in enumerate(tag):
        if comp is not None:
            a, b = comp_span.get(id(comp), (idx, idx))
            comp_span[id(comp)] = (min(a, idx), max(b, idx) + 1)
    comps = {id(r): r for k, _, r in pieces if k == 'name'}
    for cid, (a, b) in comp_span.items():
        c = comps[cid]
        if c.known and c.truth is not None:
            matches.append((a, b, c.slot, c.truth))
    # prefix constraint: a span right after a prefix token must take that prefix's slot
    def allowed(m):
        i, j, slot, e = m
        if i > 0 and tag[i - 1][0] == 'pfx' and tag[i - 1][3] == tag[i][3]:
            return tag[i - 1][1] == slot
        return True
    matches = [m for m in set(matches) if allowed(m)]
    by = {s: [None] + [m for m in matches if m[2] == s] for s in ('street', 'ward', 'province')}
    best, parses = None, []
    for ms in itertools.product(by['street'], by['ward'], by['province']):
        used = [m for m in ms if m]
        cover = set()
        ok = True
        for m in used:
            r = set(range(m[0], m[1]))
            if cover & r: ok = False; break
            cover |= r
        if not ok: continue
        score = (len(used), len(cover))
        out = {'street': ms[0][3] if ms[0] else '', 'ward': ms[1][3] if ms[1] else '', 'province': ms[2][3] if ms[2] else ''}
        if best is None or score > best:
            best, parses = score, [(ms, out)]
        elif score == best:
            parses.append((ms, out))
    outs = {tuple(o.values()) for _, o in parses}
    exp = tuple(expected[k] for k in ('street', 'ward', 'province'))
    if exp not in outs:
        return None
    if outs == {exp}:
        return 'unambiguous'
    if canonical_order:
        def asc(ms):
            pos = [m[0] for m in ms if m]
            return pos == sorted(pos)
        o2 = {tuple(o.values()) for ms, o in parses if asc(ms)}
        if o2 == {exp}:
            return 'order_prior'
    def consistent(o):
        s, w, p = o['street'], o['ward'], o['province']
        if w and p and (p, w) not in PAIRS: return False
        if s and w and p and (s, w, p) not in TRIPLE_SET: return False
        if s and p and not w and (s, p) not in STREET_PROV: return False
        return True
    o3 = {tuple(o.values()) for _, o in parses if consistent(o)}
    if o3 == {exp}:
        return 'hierarchy'
    return None

# ---------------------------------------------------------------- prefix and number styles
WARD_PFX = {'phường': ['Phường', 'P.', 'P', 'phường', 'p.'], 'xã': ['Xã', 'X.', 'X', 'xã'], 'đặc khu': ['Đặc khu', 'đặc khu'], 'unknown': []}
PROV_PFX = {'city': ['Thành phố', 'TP.', 'TP', 'Tp.', 'Tp', 'tp', 'thành phố'], 'province': ['Tỉnh', 'T.', 'T', 'tỉnh']}
FULL_WARD = {'phường': 'Phường', 'xã': 'Xã', 'đặc khu': 'Đặc khu', 'unknown': ''}
FULL_PROV = {'city': 'Thành phố', 'province': 'Tỉnh'}
NO_STREET_PFX = re.compile(r'^(đại lộ|quốc lộ|tỉnh lộ|hương lộ|ql|đt|tl|xóm|khu|thôn|ấp|tổ|ngõ|hẻm|kiệt|ngách)\b', re.I)

def street_prefixes(street, province):
    if NO_STREET_PFX.match(street): return ['']
    opts = ['Đường', 'đường']
    if province in NORTH: opts += ['Phố', 'phố']
    return opts

def house_number(province):
    r = rng.random()
    a, b, c = rng.randint(1, 499), rng.randint(1, 150), rng.randint(1, 99)
    suf = rng.choice(['', '', '', 'A', 'B', 'C'])
    if province in NORTH and r < 0.35:
        return rng.choice([[f'Ngõ {a}'], [f'Ngách {a}/{b}'], [f'Ngõ {a}', f'Ngách {b}'], [f'Số {a}'], [f'{a}{suf}']])
    if province in KIET and r < 0.35:
        return rng.choice([[f'Kiệt {a}'], [f'K{a}'], [f'{a}/{b}']])
    if province not in NORTH and r < 0.35:
        return rng.choice([[f'Hẻm {a}'], [f'Hẻm {a}/{b}'], [f'{a}/{b}/{c}']])
    return rng.choice([[f'{a}'], [f'{a}{suf}'], [f'{a}/{b}'], [f'{a}/{b}/{c}'], [f'Số {a}']])

def needs_street_prefix(street):
    return street[0].isdigit()          # "107 Đường 3 Tháng 2" : never write "107 3 Tháng 2"

# ---------------------------------------------------------------- typo operators (Vietnamese-typical)
TONE_SWAP = {'̉': '̃', '̃': '̉', '́': '̣', '̣': '́', '̀': '̉'}
VOWEL_MARK = {'ă': 'a', 'â': 'a', 'ê': 'e', 'ô': 'o', 'ơ': 'o', 'ư': 'u', 'đ': 'd', 'Đ': 'D'}
CONS = [('ch', 'tr'), ('tr', 'ch'), ('s', 'x'), ('x', 's'), ('r', 'd'), ('d', 'r'), ('gi', 'd'), ('l', 'n'), ('n', 'l')]
FINAL = [('ng', 'n'), ('n', 'ng'), ('c', 't'), ('t', 'c')]
KB = dict(zip('qwertyuiopasdfghjklzxcvbnm', ['wa', 'qes', 'wrd', 'etf', 'ryg', 'tuh', 'yij', 'uok', 'ipl', 'ol', 'qsz', 'awdx',
              'sefc', 'drgv', 'fthb', 'gyjn', 'hukm', 'jilm', 'kop', 'asx', 'zsdc', 'xdfv', 'cfgb', 'vghn', 'bhjm', 'njk']))
TELEX = {'̀': 'f', '́': 's', '̉': 'r', '̃': 'x', '̣': 'j'}

def _syllables(name):
    return [(m.start(), m.end()) for m in re.finditer(r'\w+', name)]

def typo(name, kind):
    """Apply one typo of the given kind; returns new string or None if not applicable."""
    sy = _syllables(name)
    if not sy: return None
    a, b = rng.choice(sy)
    w = name[a:b]
    d = unicodedata.normalize('NFD', w)
    new = None
    if kind == 'tone_swap':
        idx = [i for i, ch in enumerate(d) if ch in TONE_SWAP]
        if idx: i = rng.choice(idx); new = d[:i] + TONE_SWAP[d[i]] + d[i + 1:]
    elif kind == 'tone_drop':
        idx = [i for i, ch in enumerate(d) if ch in TONES]
        if idx: i = rng.choice(idx); new = d[:i] + d[i + 1:]
    elif kind == 'vowel_mark':
        ww = nfc(w)
        def base_of(ch):
            return unicodedata.normalize('NFC', ''.join(c for c in unicodedata.normalize('NFD', ch) if c not in TONES))
        idx = [i for i, ch in enumerate(ww) if base_of(ch) in VOWEL_MARK]
        if idx:
            i = rng.choice(idx)
            tone = ''.join(c for c in unicodedata.normalize('NFD', ww[i]) if c in TONES)
            new = ww[:i] + unicodedata.normalize('NFC', VOWEL_MARK[base_of(ww[i])] + tone) + ww[i + 1:]
    elif kind == 'i_y':
        ww = nfc(w)
        m = re.search(r'([^aeiouyăâêôơưáàảãạíìỉĩịýỳỷỹỵ])([iy]|[íìỉĩịýỳỷỹỵ])$', ww, re.I)
        if m:
            ch = m.group(2); base = fold_tok(ch).lower()
            tone = ''.join(c for c in unicodedata.normalize('NFD', ch) if c in TONES)
            rep = unicodedata.normalize('NFC', ('y' if base == 'i' else 'i') + tone)
            if ch.isupper(): rep = rep.upper()
            new = ww[:-1] + rep
    elif kind == 'consonant':
        ww = nfc(w); lw = ww.lower()
        opts = [(x, y) for x, y in CONS if lw.startswith(x)] + [(x, y) for x, y in FINAL if lw.endswith(x) and len(lw) > len(x) + 1]
        if opts:
            x, y = rng.choice(opts)
            if lw.startswith(x) and (x, y) in CONS:
                rep = y.capitalize() if ww[0].isupper() else y
                new = rep + ww[len(x):]
            else:
                new = ww[:-len(x)] + y
    elif kind == 'keyboard':
        ww = nfc(w); idx = [i for i, ch in enumerate(ww) if fold_tok(ch).lower() in KB]
        if idx:
            i = rng.choice(idx); c = fold_tok(ww[i]).lower(); r = rng.choice(KB[c])
            new = ww[:i] + (r.upper() if ww[i].isupper() else r) + ww[i + 1:]
    elif kind == 'delete':
        ww = nfc(w)
        if len(ww) > 2: i = rng.randrange(len(ww)); new = ww[:i] + ww[i + 1:]
    elif kind == 'insert':
        ww = nfc(w); i = rng.randrange(len(ww)); new = ww[:i + 1] + ww[i] + ww[i + 1:]
    elif kind == 'transpose':
        ww = nfc(w)
        if len(ww) > 2: i = rng.randrange(len(ww) - 1); new = ww[:i] + ww[i + 1] + ww[i] + ww[i + 2:]
    elif kind == 'telex':
        idx = [i for i, ch in enumerate(d) if ch in TELEX]
        if idx: i = idx[0]; new = d[:i] + d[i + 1:] + TELEX[d[i]]
    elif kind == 'ocr':
        ww = nfc(w)
        for x, y in rng.sample([('m', 'rn'), ('rn', 'm'), ('n', 'ri'), ('l', 'I'), ('o', '0'), ('cl', 'd'), ('u', 'ii')], 7):
            if x in ww: new = ww.replace(x, y, 1); break
    elif kind == 'space_split':
        ww = nfc(w)
        if len(ww) >= 4: i = rng.randint(1, len(ww) - 2); new = ww[:i] + ' ' + ww[i:]
    if new is None: return None
    out = name[:a] + nfc(new) + name[b:]
    return out if out != name else None

TYPO_KINDS = ['tone_swap', 'tone_drop', 'vowel_mark', 'i_y', 'consonant', 'keyboard', 'delete', 'insert', 'transpose', 'telex', 'ocr', 'space_split']

def heavy_noise(name, ratio):
    """Random char edits on ~ratio of the letters (accent-insensitive length)."""
    s = list(nfc(name)); letters = [i for i, c in enumerate(s) if c.isalnum()]
    k = max(1, round(ratio * len(letters)))
    for _ in range(k):
        if not s: break
        op = rng.choice(['sub', 'del', 'ins', 'acc'])
        i = rng.randrange(len(s))
        if op == 'sub': s[i] = rng.choice('abcdeghiklmnopqrstuvxy')
        elif op == 'del' and len(s) > 3: del s[i]
        elif op == 'ins': s.insert(i, rng.choice('abcdeghiklmnopqrstuvxy'))
        else: s[i] = strip_accents_keep_case(s[i])
    out = re.sub(r'\s+', ' ', ''.join(s)).strip()
    return out if out and out != name else None

# ---------------------------------------------------------------- abbreviations
PROV_ALIAS = {'Hồ Chí Minh': ['HCM', 'Hcm', 'hcm', 'HCMC', 'Hồ Chí Minh'], 'Hà Nội': ['HN', 'Hn']}
PROV_ALIAS_PFX = {'Hồ Chí Minh': ['TP.', 'TP', 'TP. ', 'Tp.', 'Tp ', '', 'Thành phố '], 'Hà Nội': ['TP.', 'TP. ', 'Tp.', '', 'Thành phố ']}

def initials(name):
    ts = toks(name)
    return ''.join(t if t.isdigit() else fold_tok(t)[0] for t in ts)

INITIALS = collections.defaultdict(set)
for slot, e in ALL_ENTRIES:
    if len(toks(e)) >= 2:
        INITIALS[initials(e)].add((slot, e))

DATE_WORDS = {'tháng', 'mươi', 'hai', 'ba', 'tư', 'năm', 'sáu', 'bảy', 'tám', 'chín', 'mười', 'một'}
def street_abbrevs(street):
    """Candidate abbreviated forms of a street name, each validated as uniquely pointing to `street`."""
    out = []
    ts = street.split()
    tl = toks(street)
    person_like = (3 <= len(tl) <= 4 and not (set(tl) & DATE_WORDS) and all(t.isalpha() for t in tl)
                   and tl[0] not in ('đại', 'quốc', 'tỉnh', 'hương', 'khu', 'xóm') and all(t[0].isupper() for t in ts))
    if person_like:
        ini = initials(street)
        if INITIALS[ini] == {('street', street)} and not INDEX['fold'].get(ini) and not INDEX['nospace'].get(ini):
            out += [ini.upper(), '.'.join(ini.upper()) , '.'.join(x[0].upper() for x in ts[:-1]) + '.' + ts[-1]]
    m = re.match(r'^(\d{1,2}) Tháng (\d{1,2})$', street)
    if m:
        same = [e for _, e in ALL_ENTRIES if re.match(rf'^0?{m.group(1)} Tháng 0?{m.group(2)}$', e)]
        if same == [street]:
            out.append(f'{m.group(1)}/{m.group(2)}')
    if tl and tl[0] == 'nguyễn' and len(ts) >= 2:
        for form in ('Ng. ' + ' '.join(ts[1:]), 'Ng.' + ' '.join(ts[1:]), 'Ng ' + ' '.join(ts[1:])):
            rest = fold(' '.join(ts[1:]))
            hits = [e for _, e in ALL_ENTRIES if fold(e).startswith('ng') and fold(e).split(' ', 1)[-1] == rest and len(fold(e).split()) == len(ts) and fold(e).split()[0].startswith('ng')]
            if hits == [street]:
                out.append(form)
    if person_like:
        # middle words to initials: "Nguyễn T. M. Khai"
        form = ts[0] + ' ' + ' '.join(t[0] + '.' for t in ts[1:-1]) + ' ' + ts[-1]
        pat = re.compile('^' + re.escape(fold(ts[0])) + ' ' + ' '.join(re.escape(fold_tok(t[0].lower())) + r'\w*' for t in ts[1:-1]) + ' ' + re.escape(fold(ts[-1])) + '$')
        hits = [e for _, e in ALL_ENTRIES if pat.match(fold(e))]
        if hits == [street]:
            out.append(form)
    return out

# ---------------------------------------------------------------- case builder
def make_comps(t, street_present=True, ward_present=True, prov_present=True):
    comps = []
    if street_present: comps.append(Comp('street', t['street'] if t['in_list'] else None, t['street']))
    if ward_present: comps.append(Comp('ward', t['ward'], t['ward']))
    if prov_present: comps.append(Comp('province', t['province'], t['province']))
    return comps

def set_full_prefixes(comps, t):
    for c in comps:
        if c.slot == 'ward': c.prefix = FULL_WARD[WARD_TYPE[(t['province'], t['ward'])]]
        elif c.slot == 'province': c.prefix = FULL_PROV[PROV_TYPE[t['province']]]
        elif c.slot == 'street':
            sp = street_prefixes(t['street'], t['province'])
            c.prefix = sp[0] if sp != [''] else ''

def set_random_prefixes(comps, t, p_none=0.15, p_glue=0.25):
    for c in comps:
        if c.slot == 'ward':
            opts = WARD_PFX[WARD_TYPE[(t['province'], t['ward'])]]
            c.prefix = '' if (not opts or rng.random() < p_none) else rng.choice(opts)
        elif c.slot == 'province':
            c.prefix = '' if rng.random() < p_none else rng.choice(PROV_PFX[PROV_TYPE[t['province']]])
        elif c.slot == 'street':
            c.prefix = '' if rng.random() < 0.4 else rng.choice(street_prefixes(t['street'], t['province']))
        c.glue = bool(c.prefix) and c.slot != 'street' and rng.random() < p_glue

def fix_street(comps, t, with_number):
    for c in comps:
        if c.slot != 'street': continue
        if with_number and not t['street_numeric']:
            c.lead = house_number(t['province'])
            if needs_street_prefix(t['street']) and not c.prefix:
                c.prefix = 'Đường'
        if t['street_numeric'] and not c.prefix:
            c.prefix = 'Đường'

def seps_for(n, style='comma'):
    if style == 'comma': return [', '] * n
    pool = {'mixed': [', ', ',', ' , ', ',  ', '; ', ' - '], 'space': [' ', '  ']}[style]
    return [rng.choice(pool) for _ in range(n)]

def expected_of(t, comps):
    out = {'street': '', 'ward': '', 'province': ''}
    for c in comps:
        if c.truth is not None:
            out[c.slot] = c.truth
    return out

def min_profile(exp):
    if all(not v or v in PUBSET[k] for k, v in exp.items()): return 'public'
    if all(not v or v in EXTSET[k] for k, v in exp.items()): return 'extended'
    return 'full'

def is_canonical(comps):
    order = {'street': 0, 'ward': 1, 'province': 2}
    pos = [order[c.slot] for c in comps]
    return pos == sorted(pos)

# ---------------------------------------------------------------- categories
def finalize(cat, t, comps, seps, ops, case=None, accents=True, nfd=False, mode=None):
    pieces = build_pieces(comps, seps)
    addr = render(pieces, case=case, accents=accents, nfd=nfd)
    exp = expected_of(t, comps)
    if not any(exp.values()) and cat != 'not_in_list': return None
    m = mode or ('acc' if accents else 'fold')
    level = parse_check(pieces, exp, m, is_canonical(comps))
    if level is None: return None
    return {'address': addr, 'result': exp,
            'meta': {'category': cat, 'ops': ops, 'source': t.get('source', 'official'), 'level': level, 'profile_min': min_profile(exp)}}

def gen_clean(t):
    comps = make_comps(t); set_full_prefixes(comps, t); fix_street(comps, t, False)
    return finalize('clean', t, comps, seps_for(2), ['full_prefixes'])

def gen_house(t):
    comps = make_comps(t); set_full_prefixes(comps, t); fix_street(comps, t, True)
    return finalize('house_number', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ['house_number', 'full_prefixes'])

def gen_prefix(t):
    comps = make_comps(t); set_random_prefixes(comps, t); fix_street(comps, t, rng.random() < 0.7)
    return finalize('prefix_variants', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ['random_prefixes', 'glued_prefix_maybe'])

def gen_noprefix(t):
    comps = make_comps(t)
    for c in comps: c.prefix = ''
    fix_street(comps, t, rng.random() < 0.5)
    return finalize('no_prefix', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ['no_admin_prefixes'])

def gen_separators(t):
    comps = make_comps(t)
    if rng.random() < 0.6: set_full_prefixes(comps, t)
    else: set_random_prefixes(comps, t, p_glue=0)
    fix_street(comps, t, rng.random() < 0.6)
    style = rng.choice(['space', 'space', 'mixed'])
    return finalize('separators', t, comps, seps_for(2, style), [f'separators_{style}'])

def gen_case(t):
    comps = make_comps(t); set_random_prefixes(comps, t, p_glue=0.1); fix_street(comps, t, rng.random() < 0.6)
    c = rng.choice(['lower', 'upper'])
    return finalize('case', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), [f'case_{c}'], case=c)

def gen_noaccent(t):
    comps = make_comps(t); set_random_prefixes(comps, t); fix_street(comps, t, rng.random() < 0.6)
    c = rng.choice([None, None, 'lower', 'upper'])
    return finalize('no_accent', t, comps, seps_for(2, rng.choice(['comma', 'mixed', 'space'])), ['strip_all_accents'] + ([f'case_{c}'] if c else []), case=c, accents=False)

def tone_placement_swap(s):
    """Move tone mark between old/new style in oa/oe/uy syllables (hòa <-> hoà)."""
    def sw(m):
        w = m.group(0); d = unicodedata.normalize('NFD', w)
        tone = [c for c in d if c in TONES]
        if not tone: return w
        base = unicodedata.normalize('NFC', ''.join(c for c in d if c not in TONES))
        lb = base.lower()
        for pair in ('oa', 'oe', 'uy'):
            i = lb.find(pair)
            if i >= 0 and lb.endswith(pair):
                # two spellings: tone on the first or on the second vowel; return the one that differs
                v1 = unicodedata.normalize('NFC', base[:i + 1] + tone[0] + base[i + 1:])
                v2 = unicodedata.normalize('NFC', base[:i + 2] + tone[0] + base[i + 2:])
                cur = nfc(w)
                return v2 if cur == v1 else v1 if cur == v2 else w
        return w
    return re.sub(r'\w+', sw, nfc(s))

def gen_encoding(t):
    comps = make_comps(t); set_random_prefixes(comps, t, p_glue=0.1); fix_street(comps, t, rng.random() < 0.6)
    op = rng.choice(['nfd', 'tone_placement', 'partial_accents'])
    if op == 'tone_placement':
        changed = False
        for c in comps:
            new = tone_placement_swap(c.text)
            if new != c.text: c.text = new; changed = True
        if not changed: return None
        return finalize('encoding_tone', t, comps, seps_for(2), ['tone_mark_placement'], mode='acc')
    if op == 'partial_accents':
        c = rng.choice(comps); c.text = strip_accents_keep_case(c.text)
        if c.text == c.truth: return None
        return finalize('encoding_tone', t, comps, seps_for(2), [f'strip_accents_{c.slot}'], mode='fold')
    return finalize('encoding_tone', t, comps, seps_for(2), ['unicode_nfd'], nfd=True)

def gen_reorder(t):
    comps = make_comps(t)
    if rng.random() < 0.7: set_random_prefixes(comps, t, p_none=0.1)
    else:
        for c in comps: c.prefix = ''
    fix_street(comps, t, rng.random() < 0.5)
    perms = [p for p in itertools.permutations(range(3)) if p != (0, 1, 2)]
    p = rng.choice(perms); comps = [comps[i] for i in p]
    return finalize('reorder', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ['order_' + ''.join('SWP'[i] for i in p)])

def gen_missing(t):
    drop = rng.choice([('street',), ('ward',), ('province',), ('ward', 'province'), ('street', 'province'), ('street', 'ward')])
    comps = [c for c in make_comps(t) if c.slot not in drop]
    if rng.random() < 0.7: set_random_prefixes(comps, t, p_none=0.2)
    else: set_full_prefixes(comps, t)
    fix_street(comps, t, rng.random() < 0.5)
    if rng.random() < 0.2 and len(comps) == 2: comps.reverse()
    return finalize('missing_parts', t, comps, seps_for(len(comps) - 1, rng.choice(['comma', 'mixed'])), ['drop_' + '_'.join(drop)])

def _typo_case(cat, t, heavy):
    comps = make_comps(t)
    set_random_prefixes(comps, t, p_none=0.1, p_glue=0.15) if rng.random() < 0.6 else set_full_prefixes(comps, t)
    fix_street(comps, t, rng.random() < 0.6)
    c = rng.choice([x for x in comps if x.truth])
    if heavy:
        ratio = rng.choice([0.2, 0.3, 0.4, 0.5, 0.6])
        new = heavy_noise(c.text, ratio); op = f'heavy_noise_{int(ratio * 100)}pct_{c.slot}'
    else:
        kinds = TYPO_KINDS[:]; rng.shuffle(kinds); new = None
        for k in kinds:
            new = typo(c.text, k)
            if new: op = f'typo_{k}_{c.slot}'; break
    if not new: return None
    if fold(new) == fold(c.truth):             # tone-only change: must be unique among same-fold entries and not itself an entry
        if INDEX['acc'].get(key(new, 'acc')) or not unique_fold(c.truth): return None
        c.text = new; c.known = True
        return finalize(cat, t, comps, seps_for(2), [op], mode='acc')
    ok, d = recoverable(new, c.truth)
    if not ok: return None
    c.text = new; c.known = True
    r = finalize(cat, t, comps, seps_for(2), [op], mode='acc')
    if r: r['meta']['edit_distance'] = d; r['meta']['noise_ratio'] = round(d / max(1, len(fold(c.truth))), 2)
    return r

def gen_typo_light(t): return _typo_case('typo_light', t, False)
def gen_typo_heavy(t): return _typo_case('typo_heavy', t, True)

def gen_abbrev(t):
    comps = make_comps(t); set_random_prefixes(comps, t, p_none=0.2, p_glue=0.1); fix_street(comps, t, rng.random() < 0.6)
    opts = []
    if t['province'] in PROV_ALIAS: opts.append('prov')
    sa = street_abbrevs(t['street']) if t['in_list'] else []
    if sa: opts.append('street')
    sp = [c for c in comps if c.slot == 'street'][0]
    if street_prefixes(t['street'], t['province']) != [''] and not t['street_numeric']: opts.append('street_pfx')
    if not opts: return None
    which = rng.choice(opts)
    if which == 'prov':
        c = [x for x in comps if x.slot == 'province'][0]
        al = rng.choice(PROV_ALIAS[t['province']]); pf = rng.choice(PROV_ALIAS_PFX[t['province']])
        if al == t['province']: return None
        c.text = al; c.prefix = pf.strip(); c.glue = pf != '' and not pf.endswith(' '); c.known = True
        if INDEX['fold'].get(key(al, 'fold')) or INDEX['nospace'].get(key(al, 'nospace')): return None
        ops = [f'province_alias_{al}']
    elif which == 'street':
        sp.text = rng.choice(sa); sp.known = True; ops = [f'street_abbrev']
        if '/' in sp.text: sp.prefix = 'Đường'; sp.lead = []
    else:
        sp.prefix = rng.choice(['Đ.', 'Đ', 'đ.']); sp.glue = rng.random() < 0.3; ops = ['street_prefix_abbrev_Đ']
    return finalize('abbreviation', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ops)

def gen_glued(t):
    comps = make_comps(t); set_random_prefixes(comps, t, p_none=0.1, p_glue=0.6); fix_street(comps, t, rng.random() < 0.5)
    cands = [c for c in comps if c.truth and len(c.text.split()) >= 2]
    if not cands: return None
    c = rng.choice(cands)
    words = c.text.split(); i = rng.randrange(len(words) - 1)
    new = ' '.join(words[:i]) + (' ' if i else '') + words[i] + words[i + 1] + (' ' if i + 2 < len(words) else '') + ' '.join(words[i + 2:])
    new = new.strip()
    # glued text must not collide with another entry when spaces are ignored
    if any(e != c.truth for _, e in INDEX['nospace'].get(key(new, 'nospace'), ())): return None
    if INDEX['acc'].get(key(new, 'acc')): return None
    c.text = new; c.known = True
    return finalize('glued_words', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), [f'glue_words_{c.slot}'])

def gen_drop_first(t):
    comps = make_comps(t); set_random_prefixes(comps, t, p_none=0.1, p_glue=0.2); fix_street(comps, t, True)
    c = [x for x in comps if x.slot == 'street' and x.truth][0] if t['in_list'] else None
    if not c or not c.text.startswith('Đ'): return None
    new = c.text[1:]
    ok, d = recoverable(new, c.truth)
    if not ok: return None
    c.text = new; c.known = True
    return finalize('drop_first_letter', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ['drop_leading_Đ_street'])

def gen_not_in_list(t):
    if t['in_list']: return None
    comps = make_comps(t); set_random_prefixes(comps, t, p_none=0.1); fix_street(comps, t, rng.random() < 0.6)
    q = fold(t['street'])
    near = process.extractOne(q, [fold(s) for s in LISTS['street']], scorer=Levenshtein.normalized_similarity)
    if near and near[1] >= 0.6: return None
    r = finalize('not_in_list', t, comps, seps_for(2, rng.choice(['comma', 'mixed'])), ['street_not_in_list'])
    if r: r['meta']['nearest_list_street_similarity'] = round(near[1], 2) if near else 0; r['meta']['real_street'] = t['street']
    return r

COMBO_OPS = ['house', 'prefix', 'noprefix1', 'sep', 'case', 'noaccent', 'nfd', 'reorder', 'missing1', 'typo', 'abbr_prov', 'glue']
def gen_combo(t):
    ops = rng.sample(COMBO_OPS, rng.randint(2, 4))
    comps = make_comps(t)
    set_random_prefixes(comps, t) if 'prefix' in ops else set_full_prefixes(comps, t)
    if 'noprefix1' in ops:
        c = rng.choice(comps); c.prefix = ''
    fix_street(comps, t, 'house' in ops)
    if 'missing1' in ops:
        drop = rng.choice(['street', 'ward', 'province']); comps = [c for c in comps if c.slot != drop]
    if 'typo' in ops:
        c = rng.choice([x for x in comps if x.truth] or [None])
        if c is None: return None
        new = None
        for k in rng.sample(TYPO_KINDS, len(TYPO_KINDS)):
            new = typo(c.text, k)
            if new and fold(new) != fold(c.truth): break
            new = None
        if not new: return None
        ok, _ = recoverable(new, c.truth)
        if not ok: return None
        c.text = new; c.known = True
    if 'abbr_prov' in ops:
        c = [x for x in comps if x.slot == 'province']
        if not c or t['province'] not in PROV_ALIAS: return None
        c = c[0]; c.text = PROV_ALIAS[t['province']][0]; c.prefix = 'TP.'; c.glue = True; c.known = True
    if 'glue' in ops:
        cands = [c for c in comps if c.truth and len(c.text.split()) >= 2 and not c.known]
        if not cands: return None
        c = rng.choice(cands); new = c.text.replace(' ', '', 1)
        if any(e != c.truth for _, e in INDEX['nospace'].get(key(new, 'nospace'), ())) or INDEX['acc'].get(key(new, 'acc')): return None
        c.text = new; c.known = True
    if 'reorder' in ops and len(comps) > 1:
        orig = comps[:]
        while comps == orig: rng.shuffle(comps)
    sep = 'space' if 'sep' in ops else 'comma'
    case = rng.choice(['lower', 'upper']) if 'case' in ops else None
    acc = 'noaccent' not in ops
    return finalize('combo', t, comps, seps_for(len(comps) - 1, sep), sorted(ops), case=case, accents=acc, nfd='nfd' in ops)

# ---------------------------------------------------------------- made-up data
WARD_TYPES_BY_NAME = collections.defaultdict(set)
PROVS_OF_WARD = collections.defaultdict(set)
for u in UNITS:
    WARD_TYPES_BY_NAME[u['ward']].add(u['ward_type']); PROVS_OF_WARD[u['ward']].add(u['province'])
ALL_PROVS = sorted(PROV_TYPE)

def ward_type_any(w):
    ts = sorted(WARD_TYPES_BY_NAME.get(w, set()) - {'unknown'})
    return rng.choice(ts) if ts else 'unknown'

def set_prefixes_typed(comps, wtype, ptype, street_prov, style):
    for c in comps:
        if c.slot == 'ward':
            opts = WARD_PFX.get(wtype, [])
            if style == 'full': c.prefix = FULL_WARD.get(wtype, '')
            elif style == 'random': c.prefix = '' if (not opts or rng.random() < 0.15) else rng.choice(opts)
            else: c.prefix = ''
        elif c.slot == 'province':
            if style == 'full': c.prefix = FULL_PROV[ptype]
            elif style == 'random': c.prefix = '' if rng.random() < 0.15 else rng.choice(PROV_PFX[ptype])
            else: c.prefix = ''
        else:
            sp = street_prefixes(c.text, street_prov)
            if style == 'full': c.prefix = sp[0]
            elif style == 'random': c.prefix = '' if rng.random() < 0.4 else rng.choice(sp)
            else: c.prefix = ''
        c.glue = style == 'random' and bool(c.prefix) and c.slot != 'street' and rng.random() < 0.2
        if c.slot == 'street':
            if c.text[0].isdigit() and not c.prefix: c.prefix = 'Đường'
            if not c.text.isdigit() and rng.random() < 0.6: c.lead = house_number(street_prov)
            elif c.text.isdigit() and not c.prefix: c.prefix = 'Đường'

def _finish_made_up(cat, comps, ops, extra):
    accents = rng.random() < 0.85
    case = rng.choice([None, None, None, 'lower', 'upper'])
    if rng.random() < 0.15 and len(comps) > 1:
        orig = comps[:]
        while comps == orig: rng.shuffle(comps)
        ops = ops + ['reorder']
    pieces = build_pieces(comps, seps_for(len(comps) - 1, rng.choice(['comma', 'comma', 'mixed'])))
    addr = render(pieces, case=case, accents=accents)
    exp = {'street': '', 'ward': '', 'province': ''}
    for c in comps:
        if c.truth is not None: exp[c.slot] = c.truth
    level = parse_check(pieces, exp, 'acc' if accents else 'fold', is_canonical(comps))
    if level != 'unambiguous':          # made-up data: no order prior / hierarchy rescue allowed
        return None
    ops = ops + ([] if accents else ['strip_all_accents']) + ([f'case_{case}'] if case else [])
    return {'address': addr, 'result': exp,
            'meta': {'category': cat, 'ops': ops, 'source': 'made_up', 'level': level, 'profile_min': min_profile(exp), **extra}}

def gen_made_up_combo(t):
    """Real names from the lists, combined into a (ward, province) pair that does not exist (certified from official data)."""
    mode = rng.choice(['ward_in_wrong_province', 'ward_from_elsewhere', 'all_random', 'all_random'])
    s, w, p = t['street'], t['ward'], t['province']
    if mode == 'ward_in_wrong_province':
        p = rng.choice([x for x in ALL_PROVS if x not in PROVS_OF_WARD[w]] or [None])
    elif mode == 'ward_from_elsewhere':
        w = rng.choice(LISTS['ward'])
    else:
        s, w, p = rng.choice(LISTS['street']), rng.choice(LISTS['ward']), rng.choice(ALL_PROVS)
    if p is None or (p, w) in PAIRS: return None
    drop_street = rng.random() < 0.2
    comps = ([] if drop_street else [Comp('street', s, s)]) + [Comp('ward', w, w), Comp('province', p, p)]
    set_prefixes_typed(comps, ward_type_any(w), PROV_TYPE[p], p, rng.choice(['full', 'random', 'random', 'none']))
    return _finish_made_up('made_up_combo', comps, [mode] + (['no_street'] if drop_street else []),
                           {'ward_really_in': sorted(PROVS_OF_WARD[w])})

SURNAMES = ['Nguyễn', 'Trần', 'Lê', 'Phạm', 'Hoàng', 'Huỳnh', 'Phan', 'Vũ', 'Võ', 'Đặng', 'Bùi', 'Đỗ', 'Hồ', 'Ngô', 'Dương', 'Lý',
            'Trịnh', 'Đinh', 'Mai', 'Lương', 'Tạ', 'Châu', 'Lâm', 'Quách', 'Thái', 'Cao', 'Đoàn', 'Hà', 'Tô', 'La', 'Kiều', 'Mạc']
VI_SYLLABLE = re.compile(r'^(ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnpqrstvx])?[aeiouy]{1,3}(ng|nh|ch|[cmnpt])?$')
def _pool(lst):
    c = collections.Counter(t for e in lst for t in nfc(e).split()
                            if t.isalpha() and t[0].isupper() and t[1:].islower() and VI_SYLLABLE.match(fold_tok(t.lower())))
    return [t for t, n in c.items() if n >= 3]
POOL_STREET, POOL_WARD = _pool(LISTS['street']), _pool(LISTS['ward'])
POOL_PROV = ['Bắc', 'Nam', 'Đông', 'Tây', 'Thượng', 'Hạ', 'Hải', 'Sơn', 'Giang', 'Lâm', 'Thủy', 'Long', 'Phong', 'Vân', 'Bình', 'An',
             'Khánh', 'Quang', 'Minh', 'Hòa', 'Kim', 'Ngọc', 'Hưng', 'Thịnh', 'Châu', 'Lĩnh', 'Trà', 'Lạc', 'Phúc', 'Tiên', 'Hồng', 'Mỹ']
ADMIN_TOKENS = {'phường', 'xã', 'tỉnh', 'thành', 'phố', 'đường', 'quận', 'huyện', 'thị', 'ngõ', 'hẻm', 'kiệt', 'ngách', 'số', 'khu', 'đặc'}

def invent(slot):
    for _ in range(60):
        if slot == 'street':
            if rng.random() < 0.6: name = rng.choice(SURNAMES) + ' ' + ' '.join(rng.sample(POOL_STREET, rng.choice([1, 2, 2])))
            else: name = ' '.join(rng.sample(POOL_STREET, 2)) + (f' {rng.randint(1, 40)}' if rng.random() < 0.4 else '')
        elif slot == 'ward':
            name = ' '.join(rng.sample(POOL_WARD, rng.choice([2, 2, 3])))
        else:
            name = ' '.join(rng.sample(POOL_PROV, rng.choice([2, 2, 3])))
        if set(toks(name)) & ADMIN_TOKENS: continue
        if any(INDEX[m].get(key(name, m)) for m in INDEX): continue
        best = process.extractOne(fold(name), FOLD_CHOICES, scorer=Levenshtein.normalized_similarity)
        if best and best[1] >= 0.6: continue          # too close to a real list entry: would look like a typo
        return name, round(best[1], 2) if best else 0.0
    return None, None

def gen_made_up_names(t):
    """Invented street / ward / province names that are in no list: expected ''."""
    k = rng.choice([1, 1, 1, 2, 2, 3])
    slots = rng.sample(['street', 'street', 'ward', 'province'], 4)
    fake = []
    for s_ in slots:
        if s_ not in fake: fake.append(s_)
        if len(fake) == k: break
    comps, made, sims = [], {}, {}
    drop = None if rng.random() < 0.7 else rng.choice([x for x in ('street', 'ward', 'province') if x not in fake] or [None])
    for slot in ('street', 'ward', 'province'):
        if slot == drop: continue
        if slot in fake:
            name, sim = invent(slot)
            if not name: return None
            comps.append(Comp(slot, None, name)); made[slot] = name; sims[slot] = sim
        else:
            comps.append(Comp(slot, t[slot], t[slot]))
    wtype = rng.choice(['phường', 'xã']) if 'ward' in fake else WARD_TYPE[(t['province'], t['ward'])]
    ptype = rng.choice(['province', 'city']) if 'province' in fake else PROV_TYPE[t['province']]
    set_prefixes_typed(comps, wtype, ptype, t['province'], rng.choice(['full', 'random', 'random']))
    return _finish_made_up('made_up_names', comps, ['invented_' + '_'.join(sorted(made))] + ([f'drop_{drop}'] if drop else []),
                           {'made_up': made, 'nearest_list_similarity': sims})

# ward + province only, for every official unit
def gen_unit(u):
    t = {'street': '', 'ward': u['ward'], 'province': u['province'], 'in_list': False, 'street_numeric': False, 'source': 'official_unit'}
    for attempt in range(12):
        comps = [Comp('ward', u['ward'], u['ward']), Comp('province', u['province'], u['province'])]
        if attempt < 8: set_random_prefixes(comps, t, p_none=0.25, p_glue=0.2)
        else: set_full_prefixes(comps, t)
        if attempt < 8 and rng.random() < 0.15: comps.reverse()
        accents = attempt >= 8 or rng.random() < 0.8
        r = finalize('ward_province_all_units', t, comps, seps_for(1, rng.choice(['comma', 'mixed'])),
                     ['ward_province_only'] + ([] if accents else ['strip_all_accents']), accents=accents)
        if r: return r
    return None

# ---------------------------------------------------------------- driver
def run():
    base_pub = [t for t in TRIPLES if t['source'] != 'osm']
    base_osm = [t for t in TRIPLES if t['source'] == 'osm' and t['in_list'] and not t['street_numeric']]
    base_all_in = base_pub + base_osm
    heldout_tr = [t for t in TRIPLES if not t['in_list']]
    plan = [  # name, fn, target, pool
        ('clean', gen_clean, 1000, base_all_in), ('house_number', gen_house, 1500, base_all_in),
        ('prefix_variants', gen_prefix, 2000, base_all_in), ('no_prefix', gen_noprefix, 1500, base_all_in),
        ('separators', gen_separators, 1500, base_all_in), ('case', gen_case, 1000, base_all_in),
        ('no_accent', gen_noaccent, 2000, base_all_in), ('encoding_tone', gen_encoding, 1000, base_all_in),
        ('reorder', gen_reorder, 2000, base_all_in), ('missing_parts', gen_missing, 2000, base_all_in),
        ('typo_light', gen_typo_light, 2500, base_all_in), ('typo_heavy', gen_typo_heavy, 1500, base_all_in),
        ('abbreviation', gen_abbrev, 1500, base_all_in), ('glued_words', gen_glued, 1000, base_all_in),
        ('drop_first_letter', gen_drop_first, 500, [t for t in base_all_in if t['street'].startswith('Đ')]),
        ('not_in_list', gen_not_in_list, 700, heldout_tr), ('combo', gen_combo, 3000, base_all_in),
    ]
    results, stats = collections.defaultdict(list), {}
    for name, fn, target, pool in plan:
        seen_addr = set(); tries = 0; rej = 0
        order = pool[:]; rng.shuffle(order)
        # public triples first so they are always represented
        order = [t for t in order if t['source'] != 'osm'] + [t for t in order if t['source'] == 'osm']
        i = 0
        while len(results[name]) < target and tries < target * 12:
            t = order[i % len(order)]; i += 1; tries += 1
            r = fn(t)
            if r is None or r['address'] in seen_addr:
                rej += 1; continue
            seen_addr.add(r['address']); results[name].append(r)
        stats[name] = {'kept': len(results[name]), 'tries': tries, 'rejected': rej}
        print(name, stats[name], flush=True)
    units_out = []
    for u in UNITS:
        r = gen_unit(u)
        if r: units_out.append(r)
    results['ward_province_all_units'] = units_out
    stats['ward_province_all_units'] = {'kept': len(units_out), 'of_units': len(UNITS)}
    print('ward_province_all_units', stats['ward_province_all_units'])
    for name, fn, target in (('made_up_combo', gen_made_up_combo, 2000), ('made_up_names', gen_made_up_names, 2000)):
        seen_addr = set(); tries = rej = 0
        order = base_all_in[:]; rng.shuffle(order)
        while len(results[name]) < target and tries < target * 15:
            t = order[tries % len(order)]; tries += 1
            r = fn(t)
            if r is None or r['address'] in seen_addr:
                rej += 1; continue
            seen_addr.add(r['address']); results[name].append(r)
        stats[name] = {'kept': len(results[name]), 'tries': tries, 'rejected': rej}
        print(name, stats[name], flush=True)
    json.dump({k: v for k, v in results.items()}, open(os.path.join(OUT, 'generated.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    json.dump(stats, open(os.path.join(OUT, 'gen_stats.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

if __name__ == '__main__':
    run()
