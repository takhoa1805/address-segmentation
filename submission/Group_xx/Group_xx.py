#!/usr/bin/env python
# coding: utf-8

# In[ ]:


# Change your team name to Group_xx
TEAM_NAME = 'Group_xx'


# In[ ]:


# NOTE: you CAN change this cell
# If you want to use your own database, download it here
# (not used: the solution needs only the three lists given to Solution)


# In[ ]:


# NOTE: you CAN change this cell
# Add more to your needs
# you must place ALL pip install here
get_ipython().system('pip install editdistance')


# In[ ]:


# NOTE: you CAN change this cell
# import your library here
import gc
import re
import time
import unicodedata
from collections import defaultdict

try:
    import editdistance
except ImportError:  # the class falls back to a pure-Python Levenshtein
    editdistance = None


# In[ ]:


# NOTE: you MUST change this cell
# New methods / functions must be written under class Solution.
class Solution:
    """Vietnamese address segmentation (street, ward, province) by hashing, abbreviation matching,
    time-boxed fuzzy search and a joint decoder. No machine learning.
    """

    # ------------------------------------------------------------------ configuration
    TIME_BUDGET = 0.040          # internal deadline per process() call (Colab limit is 0.1 s)
    MAX_CHARS = 250              # input is truncated to bound the worst case
    MAX_TOKENS = 40
    MAX_SPAN_CAP = 8             # longest span (in tokens) tried for exact keys
    TOPK = 10                    # candidates kept per level for the decoder
    FUZZY_TOPK = 25              # n-gram candidates verified by edit distance
    POSTING_CAP = 2500           # bigram postings longer than this are skipped

    S, W, P = 0, 1, 2            # level ids: street, ward, province
    OUT_KEYS = ('street', 'ward', 'province')

    Q_ACCENT = 1.00              # candidate quality per source
    Q_STRONG = 0.95              # below this a candidate is 'weak': its region must be fully explained
    Q_PLAIN = 0.96
    Q_PLAIN_CONFLICT = 0.80      # plain match although the written accents disagree
    Q_GLUED = 0.92
    Q_ALIAS = 0.95
    Q_ABBR = 0.85
    Q_ABBR_PFX = 0.70            # abbreviation whose first letter is also a prefix word (P, T, X, Đ)
    Q_SPLIT = 0.93               # glued prefix split ("phườnghòa cường")

    HINT_BONUS = 0.60            # span right after a matching prefix word
    HINT_PENALTY = 0.90          # span right after a prefix word of another level
    NUM_HINT = 0.25              # span right after a house number -> street
    POS_WEIGHT = 0.10            # weak position prior
    ORDER_BONUS = 0.08           # street < ward < province

    FZ_STRONG = 0.82             # fuzzy acceptance tier 1: strong similarity, small margin, no context needed
    FZ_STRONG_MARGIN = 0.03
    FZ_MID = 0.70                # tier 2: context (matching prefix or empty slot) + some margin
    FZ_MID_MARGIN = 0.04
    FZ_MIN = 0.62                # tier 3: context + clear margin over the runner-up
    FZ_MARGIN = 0.10             # (thresholds chosen by grid search on the generated categories)
    FZ_Q_BASE = 0.40             # fuzzy candidate quality = base + scale * similarity (always below a verified abbreviation)
    FZ_Q_SCALE = 0.45

    _TONES = {'̀': 'f', '́': 's', '̉': 'r', '̃': 'x', '̣': 'j'}
    _VOWELS = set('aeiouy')
    _CLUSTERS = {'ng', 'th', 'tr', 'nh', 'ch', 'gi', 'ph', 'kh', 'qu'}
    _TOKEN_RE = re.compile(r'\d+[^\W\d_]*(?:/\d+[^\W\d_]*)+|[^\W_]+|[,;|()\[\]{}¦]')
    _SOFT_SEP_RE = re.compile(r'\s+[-–—]+\s+')
    _NUM_RE = re.compile(r'\d+[a-z]*(?:/\d+[a-z]*)*|k\d+[a-z]*')
    _HARD = set(',;|()[]{}')
    _SOFT = '¦'

    # prefix words: plain form -> (level, accented forms that count when the token carries accents)
    _PFX1 = {
        'tinh': (2, ('tinhr',)), 'tp': (2, ('tp',)), 't': (2, ('t',)),
        'phuong': (1, ('phươngf',)), 'p': (1, ('p',)), 'xa': (1, ('xax',)), 'x': (1, ('x',)),
        'duong': (0, ('đươngf',)), 'd': (0, ('đ',)), 'pho': (0, ('phôs',)), 'ngo': (0, ('ngox',)),
        'ngach': (0, ('ngachs',)), 'hem': (0, ('hemr',)), 'kiet': (0, ('kiêtj',)),
    }
    _PFX2 = {('thanh', 'pho'): 2, ('thu', 'do'): 2, ('dac', 'khu'): 1}
    _ALLEY = {'ngo', 'ngach', 'hem', 'kiet', 'k', 'so'}
    _GLUE_PFX = (('thanhpho', 2), ('phuong', 1), ('dackhu', 1), ('tinh', 2), ('duong', 0), ('tp', 2), ('xa', 1),
                 ('p', 1), ('t', 2), ('x', 1), ('d', 0))
    _ALIASES = {'ho chi minh': ('hcm', 'tphcm', 'hcmc', 'tphcmc', 'sai gon', 'saigon', 'tp hcm'),
                'ha noi': ('hn', 'tphn', 'tp hn')}

    # ------------------------------------------------------------------ construction
    def __init__(self, list_province, list_ward, list_street):
        self.list_province = list_province
        self.list_ward = list_ward
        self.list_street = list_street
        self._tok_cache = {}
        self._ed = editdistance.eval if editdistance is not None else self._levenshtein
        self.ents = []                       # (level, canonical, acc_tokens, plain_tokens)
        self.dashed = []                     # entry name contains a dash (may span a " - " separator)
        self.keys = {'acc': {}, 'plain': {}, 'glued': {}, 'alias': {}}
        self.initials = defaultdict(list)    # signature -> [eid]
        self.vocab = set()                   # plain tokens of all entries
        self.max_span = 1
        for level, lst in ((self.S, list_street), (self.W, list_ward), (self.P, list_province)):
            seen = set()
            for raw in (lst or []):
                if not isinstance(raw, str):
                    continue
                name = unicodedata.normalize('NFC', raw).strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                self._add_entity(level, name)
        self._build_aliases()
        self._build_fuzzy()
        try:                                 # warm-up (regex, caches), then keep GC pauses out of timed calls
            self.process('Số 1 Đường Lê Lợi, Phường Bến Thành, Thành phố Hồ Chí Minh')
        except Exception:
            pass
        try:
            gc.collect()
            gc.freeze()
        except Exception:
            pass

    def _add_entity(self, level, name):
        toks = self._tokenize(name)
        words = [t for t in toks if t[0] == 'w']
        if not words:
            return
        acc = [t[2] for t in words]
        pln = [t[3] for t in words]
        eid = len(self.ents)
        self.ents.append((level, name, acc, pln))
        self.dashed.append('-' in name or '\u2013' in name)
        self.max_span = min(self.MAX_SPAN_CAP, max(self.max_span, len(pln)))
        self._put('acc', ' '.join(acc), eid)
        self._put('plain', ' '.join(pln), eid)
        self._put('glued', ''.join(pln), eid)
        for t in pln:
            self.vocab.add(t)
        if len(pln) >= 2:
            self.initials[self._signature(pln)].append(eid)
        # "Quốc Lộ 4D" also as "QL 4D" / "QL4D"
        if len(pln) >= 3 and pln[0] == 'quoc' and pln[1] == 'lo':
            self._put('alias', 'ql ' + ' '.join(pln[2:]), eid)
            self._put('alias', 'ql' + ''.join(pln[2:]), eid)
        # "3 Tháng 2" also as "3/2"
        if len(pln) == 3 and pln[1] == 'thang' and pln[0].isdigit() and pln[2].isdigit():
            self._put('alias', pln[0] + '/' + pln[2], eid)

    def _put(self, kind, key, eid):
        lst = self.keys[kind].setdefault(key, [])
        if eid not in lst:
            lst.append(eid)

    def _build_aliases(self):
        for target, aliases in self._ALIASES.items():
            for eid in self.keys['plain'].get(target, []):
                if self.ents[eid][0] != self.P:
                    continue
                for a in aliases:
                    self._put('alias', a, eid)

    def _build_fuzzy(self):
        self.glued_of = [''.join(e[3]) for e in self.ents]
        self.by_level = {lv: [i for i, e in enumerate(self.ents) if e[0] == lv] for lv in (self.S, self.W, self.P)}
        self.postings = {lv: defaultdict(list) for lv in (self.S, self.W, self.P)}
        self.ngram_n = [0] * len(self.ents)
        for eid, g in enumerate(self.glued_of):
            grams = self._bigrams(g)
            self.ngram_n[eid] = len(grams)
            post = self.postings[self.ents[eid][0]]
            for gr in grams:
                post[gr].append(eid)

    # ------------------------------------------------------------------ text utilities
    @staticmethod
    def _bigrams(g):
        s = '^' + g + '$'
        return {s[i:i + 2] for i in range(len(s) - 1)}

    def _norm_token(self, low):
        """lowercase NFC token -> (accent key with tone letter, plain form)."""
        r = self._tok_cache.get(low)
        if r is not None:
            return r
        d = unicodedata.normalize('NFD', low)
        tone = ''
        base = []
        plain = []
        for ch in d:
            if ch in self._TONES:
                tone = self._TONES[ch]
                continue
            base.append(ch)
            if not unicodedata.combining(ch):
                plain.append(ch)
        acc = unicodedata.normalize('NFC', ''.join(base)) + tone
        pln = ''.join(plain).replace('đ', 'd')
        r = (acc, pln)
        if len(self._tok_cache) > 300000:
            self._tok_cache.clear()
        self._tok_cache[low] = r
        return r

    @staticmethod
    def _camel_split(s):
        out = []
        n = len(s)
        for k, ch in enumerate(s):
            if k and ch.isupper():
                prev = s[k - 1]
                if prev.islower() or (prev.isupper() and prev != ch and k + 1 < n and s[k + 1].islower()):
                    out.append(' ')
            out.append(ch)
        return ''.join(out)

    def _tokenize(self, s):
        """-> list of ('w', original_lower, acc, plain) word tokens and ('h',)/('s',) separators."""
        s = unicodedata.normalize('NFC', s)
        s = self._SOFT_SEP_RE.sub(' ¦ ', s)
        s = self._camel_split(s)
        out = []
        for m in self._TOKEN_RE.finditer(s):
            t = m.group(0)
            if t in self._HARD:
                out.append(('h',))
            elif t == self._SOFT:
                out.append(('s',))
            else:
                low = t.lower()
                acc, pln = self._norm_token(low)
                out.append(('w', low, acc, pln))
        return out

    @staticmethod
    def _levenshtein(a, b):
        if a == b:
            return 0
        if len(a) < len(b):
            a, b = b, a
        prev = list(range(len(b) + 1))
        for i, ca in enumerate(a, 1):
            cur = [i]
            for j, cb in enumerate(b, 1):
                cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
            prev = cur
        return prev[-1]

    def _signature(self, pieces):
        return ''.join(p if p.isdigit() else p[0] for p in pieces)

    # ------------------------------------------------------------------ preprocessing of one address
    def _prepare(self, s):
        s = s[:self.MAX_CHARS]
        raw = self._tokenize(s)
        acc, pln, seg, soft, low = [], [], [], [], []
        hseg = sseg = 0
        for t in raw:
            if t[0] == 'h':
                hseg += 1; sseg += 1
                continue
            if t[0] == 's':
                sseg += 1
                continue
            if len(acc) >= self.MAX_TOKENS:
                break
            acc.append(t[2]); pln.append(t[3]); seg.append(hseg); soft.append(sseg); low.append(t[1])
        n = len(pln)
        kind = ['name'] * n                  # 'name' | 'pfx' | 'num'
        hint = [None] * n                    # level of a prefix token
        # multi-word prefixes
        for i in range(n - 1):
            lv = self._PFX2.get((pln[i], pln[i + 1]))
            if lv is not None and seg[i] == seg[i + 1]:
                kind[i] = kind[i + 1] = 'pfx'; hint[i] = hint[i + 1] = lv
        for i in range(n):
            if kind[i] != 'name':
                continue
            info = self._PFX1.get(pln[i])
            if info is not None and (acc[i] == pln[i] or acc[i] in info[1]):
                if i + 1 < n and seg[i + 1] == seg[i] and soft[i + 1] == soft[i]:   # a prefix must precede something
                    kind[i] = 'pfx'; hint[i] = info[0]
        for i in range(1, n):
            if kind[i] == 'pfx' and kind[i - 1] == 'pfx' and hint[i - 1] is not None and hint[i] != hint[i - 1] \
                    and seg[i - 1] == seg[i] and soft[i - 1] == soft[i] and (pln[i - 1], pln[i]) not in self._PFX2:
                kind[i] = 'name'; hint[i] = None
        # house numbers
        for i in range(n):
            p = pln[i]
            if kind[i] != 'name':
                continue
            nxt_same = i + 1 < n and seg[i + 1] == seg[i]
            if p == 'so' and nxt_same and self._NUM_RE.fullmatch(pln[i + 1]) and i + 2 < n and seg[i + 2] == seg[i] \
                    and not self._NUM_RE.fullmatch(pln[i + 2]):
                kind[i] = 'num'
                continue
            if self._NUM_RE.fullmatch(p) and nxt_same:
                first = i == 0 or seg[i - 1] != seg[i]
                after_alley = i > 0 and seg[i - 1] == seg[i] and (pln[i - 1] in self._ALLEY or kind[i - 1] == 'num')
                if first or after_alley or '/' in p:
                    kind[i] = 'num'
        for i in range(n):                   # alley words before a number are prefixes of a house number
            if kind[i] == 'pfx' and hint[i] == self.S and pln[i] in ('ngo', 'ngach', 'hem', 'kiet') \
                    and i + 1 < n and kind[i + 1] == 'num':
                kind[i] = 'num'; hint[i] = None
        # glued prefixes in lowercase / uppercase text: "phườnghòa", "tpđà"
        alt = [None] * n
        for i in range(n):
            p = pln[i]
            if len(p) < 2 or kind[i] != 'name':
                continue
            pre = lv = None
            if i > 0 and pln[i - 1] == 'thanh' and p.startswith('pho') and len(p) >= 5 and seg[i - 1] == seg[i]:
                pre, lv = 'pho', self.P                   # "thành phốđà nẵng"
            else:
                for pr, l in self._GLUE_PFX:
                    if p.startswith(pr) and (len(p) - len(pr) >= 2 or p[len(pr):].isdigit()):
                        pre, lv = pr, l
                        break
            if pre is None:
                continue
            w = low[i]
            if len(w) != len(p) or self._norm_token(w[:len(pre)])[1] != pre:
                continue                                   # surface and plain forms are not aligned
            ra, rp = self._norm_token(w[len(pre):])
            alt[i] = (lv, ra, rp)
            if pre == 'pho' and lv == self.P and kind[i - 1] == 'name':
                kind[i - 1] = 'pfx'; hint[i - 1] = self.P
        T = {'acc': acc, 'pln': pln, 'seg': seg, 'soft': soft, 'kind': kind, 'hint': hint, 'alt': alt, 'n': n, 'low': low}
        T['regions'] = self._regions(T)
        rid = [None] * n
        for r, (a, b) in enumerate(T['regions']):
            for k in range(a, b):
                rid[k] = r
        T['rid'] = rid
        return T

    def _hint_before(self, T, i):
        """(level, strength) suggested by the token right before position i."""
        if i == 0:
            return None
        k = i - 1
        if T['seg'][k] != T['seg'][i]:
            return None
        if T['kind'][k] == 'pfx' and T['hint'][k] is not None:
            return (T['hint'][k], 1.0)
        if T['kind'][k] == 'num':
            return (self.S, 0.0)
        return None

    # ------------------------------------------------------------------ candidate generation
    def _exact_candidates(self, T):
        acc, pln, seg, n, kind = T['acc'], T['pln'], T['seg'], T['n'], T['kind']
        K = self.keys
        vocab = self.vocab
        cands = {}
        in_vocab = [p in vocab for p in pln]

        def add(i, j, eid, q, src, hint_override=None):
            key = (i, j, eid)
            old = cands.get(key)
            if old is None or old[0] < q:
                cands[key] = (q, src, hint_override)

        for i in range(n):
            for j in range(i + 1, min(n, i + self.max_span) + 1):
                if seg[j - 1] != seg[i]:
                    break
                ka = ' '.join(acc[i:j])
                kp = ' '.join(pln[i:j])
                kg = ''.join(pln[i:j])
                cross = T['soft'][j - 1] != T['soft'][i]          # span crosses a " - " separator
                for eid in K['acc'].get(ka, ()):
                    if not cross or self.dashed[eid]:
                        add(i, j, eid, self.Q_ACCENT, 'acc')
                hits = K['plain'].get(kp)
                if hits:
                    for eid in hits:
                        if not cross or self.dashed[eid]:
                            add(i, j, eid, self._plain_quality(acc[i:j], pln[i:j], kind[i:j], self.ents[eid][2]), 'plain')
                if cross:
                    continue
                # glued text: only when some word is not a known word and no prefix word is inside
                if any(not in_vocab[k] and kind[k] != 'pfx' for k in range(i, j)) or \
                        any(kind[k] == 'pfx' and len(pln[k]) == 1 for k in range(i + 1, j)):
                    for eid in K['glued'].get(kg, ()):
                        add(i, j, eid, self.Q_GLUED, 'glued')
                for eid in K['alias'].get(kp, ()):
                    add(i, j, eid, self.Q_ALIAS, 'alias')
                if j - i == 1:
                    for eid in K['alias'].get(kg, ()):
                        add(i, j, eid, self.Q_ALIAS, 'alias')
        # glued prefix split ("phườnghòa", "tpđà", "pan hải"): only where the token is not already well explained
        strong_cov = set()
        for (i, j, eid), (q, src, ho) in cands.items():
            if q >= self.Q_GLUED:
                strong_cov.update(range(i, j))
        for i in range(n):
            a = T['alt'][i]
            if a is None or (in_vocab[i] and i in strong_cov):
                continue
            lv, ra, rp = a
            for j in range(i + 1, min(n, i + self.max_span) + 1):
                if seg[j - 1] != seg[i]:
                    break
                ka = ' '.join([ra] + acc[i + 1:j])
                kp = ' '.join([rp] + pln[i + 1:j])
                kg = rp + ''.join(pln[i + 1:j])
                for eid in K['acc'].get(ka, ()):
                    add(i, j, eid, self.Q_SPLIT, 'split', lv)
                for eid in K['plain'].get(kp, ()):
                    q = self._plain_quality([ra] + acc[i + 1:j], [rp] + pln[i + 1:j], ['name'] + kind[i + 1:j], self.ents[eid][2])
                    add(i, j, eid, self.Q_SPLIT - (self.Q_PLAIN - q) - 0.02, 'split', lv)
                for eid in list(K['glued'].get(kg, ())) + list(K['alias'].get(kg, ())):
                    add(i, j, eid, self.Q_SPLIT - 0.05, 'split', lv)
        self._abbr_candidates(T, add)
        return [(i, j, self.ents[eid][0], eid, q, src, ho) for (i, j, eid), (q, src, ho) in cands.items()]

    def _plain_quality(self, in_acc, in_pln, kinds, ent_acc):
        """Plain (accent-free) match: full quality when the written words carry no accents,
        lower when written accents disagree with the entry (a wrong tone is a typo, not proof)."""
        conflict = 0
        for a, p, k, e in zip(in_acc, in_pln, kinds, ent_acc):
            if a != e and a != p:
                if k == 'pfx':
                    return 0.6                         # "Đường X" read as the entry "Dường X"
                conflict += 1
        if not conflict:
            return self.Q_PLAIN
        if len(in_acc) == 1:
            return self.Q_PLAIN_CONFLICT - 0.1
        return self.Q_PLAIN_CONFLICT

    def _abbr_candidates(self, T, add):
        """Initials and partial abbreviations: NTMK, N.T.M.Khai, Ng. Văn Linh, Nguyễn T. M. Khai, CMT8."""
        pln, seg, n = T['pln'], T['seg'], T['n']
        pieces_of = []
        for p in pln:
            if p in self._CLUSTERS:
                pieces_of.append(([p], True))                       # "Ng." / "Th." abbreviate one word
            elif p.isalpha() and 2 <= len(p) <= 6 and (not (set(p) & self._VOWELS) or (len(p) <= 5 and p not in self.vocab)):
                pieces_of.append(([c for c in p], True))           # "ntmk" -> n t m k
            elif len(p) >= 3 and p[-1].isdigit() and p[0].isalpha() and not (set(p) & self._VOWELS):
                k = len(p.rstrip('0123456789'))
                pieces_of.append(([c for c in p[:k]] + [p[k:]], True))   # "cmt8" -> c m t 8
            else:
                pieces_of.append(([p], len(p) == 1 or (p.isalpha() and not (set(p) & self._VOWELS))))
        kind, soft = T['kind'], T['soft']
        for i in range(n):
            pieces = []
            from_pfx = []
            has_abbr = False
            for j in range(i + 1, min(n, i + 6) + 1):
                if seg[j - 1] != seg[i] or soft[j - 1] != soft[i]:
                    break
                pc, ab = pieces_of[j - 1]
                pieces = pieces + pc
                from_pfx = from_pfx + [kind[j - 1] == 'pfx'] * len(pc)
                has_abbr = has_abbr or ab
                if not has_abbr or len(pieces) < 2:
                    continue
                sig = self._signature(pieces)
                cand = self.initials.get(sig)
                if not cand:
                    continue
                found = defaultdict(list)
                all_abbr = True
                for eid in cand:
                    ep = self.ents[eid][3]
                    if len(ep) != len(pieces):
                        continue
                    ok = True
                    n_abbr = n_real = 0
                    last = len(pieces) - 1
                    for idx, (a, e, fp) in enumerate(zip(pieces, ep, from_pfx)):
                        if a == e:
                            continue
                        if not e.isdigit() and e.startswith(a) and ((len(a) <= 2 and not (set(a) & self._VOWELS)) or len(a) == 1):
                            if fp and (idx == 0 or idx == last):
                                nb = pieces[1] if idx == 0 else pieces[idx - 1]
                                if not (len(nb) == 1 or (nb.isalpha() and not (set(nb) & self._VOWELS))):
                                    ok = False         # "T Kim", "Quy Nhơn T": a prefix letter next to a full word is a prefix
                                    break
                            n_abbr += 1
                            n_real += 1
                            continue
                        ok = False
                        break
                    if ok and n_real:
                        found[self.ents[eid][0]].append((eid, n_abbr))
                for lv, lst in found.items():
                    if len(lst) != 1:
                        continue
                    eid, n_abbr = lst[0]
                    if n_abbr == len(pieces) and len(pieces) < 3:
                        continue                         # two bare letters: too ambiguous
                    q = self.Q_ABBR_PFX if T['kind'][i] == 'pfx' else self.Q_ABBR
                    add(i, j, eid, q, 'abbr')

    def _fuzzy_query(self, glued, level, deadline):
        """Top fuzzy matches [(sim, eid)] of a glued plain string within one level."""
        if level == self.P:
            pool = self.by_level[self.P]
        else:
            grams = self._bigrams(glued)
            post = self.postings[level]
            counts = {}
            for gr in grams:
                lst = post.get(gr)
                if not lst or len(lst) > self.POSTING_CAP:
                    continue
                for eid in lst:
                    counts[eid] = counts.get(eid, 0) + 1
            if not counts:
                return []
            ng = len(grams)
            nn = self.ngram_n
            scored = sorted(counts.items(), key=lambda kv: -kv[1] / (ng + nn[kv[0]] - kv[1]))[:self.FUZZY_TOPK]
            pool = [eid for eid, _ in scored]
        out = []
        L = len(glued)
        ed = self._ed
        for k, eid in enumerate(pool):
            if (k & 15) == 15 and time.perf_counter() > deadline:
                break
            g = self.glued_of[eid]
            m = max(L, len(g))
            if abs(L - len(g)) > 0.6 * m:
                continue
            out.append((1.0 - ed(glued, g) / m, eid))
        out.sort(key=lambda x: -x[0])
        return out

    # ------------------------------------------------------------------ decoding
    def _score(self, T, c):
        i, j, lv, eid, q, src, ho = c
        s = q * (j - i)
        h = (ho, 1.0) if ho is not None else self._hint_before(T, i)
        if h is not None:
            hl, strong = h
            if strong:
                s += self.HINT_BONUS if hl == lv else -self.HINT_PENALTY
            elif hl == lv:
                s += self.NUM_HINT
        n = max(1, T['n'])
        mid = (i + j) / 2.0 / n
        if lv == self.S:
            s += self.POS_WEIGHT * (1 - mid)
        elif lv == self.P:
            s += self.POS_WEIGHT * mid
        return s

    def _decode(self, T, cands):
        by = {self.S: [], self.W: [], self.P: []}
        for c in cands:
            sc = self._score(T, c)
            if sc > 0:
                by[c[2]].append((sc, c))
        for lv in by:
            by[lv].sort(key=lambda x: (-x[0], x[1][0], x[1][3]))
            by[lv] = by[lv][:self.TOPK]
        best, best_sc = (None, None, None), 0.0
        S_, W_, P_ = [None] + by[self.S], [None] + by[self.W], [None] + by[self.P]
        regions, rid = T['regions'], T['rid']
        weak_regs = {}
        for lst in (by[self.S], by[self.W], by[self.P]):
            for _, c in lst:
                h = (c[6], 1.0) if c[6] is not None else self._hint_before(T, c[0])
                if c[4] < self.Q_STRONG or (h is not None and h[1] and h[0] != c[2]):
                    weak_regs[id(c)] = {rid[k] for k in range(c[0], c[1]) if rid[k] is not None}

        def explained(combo):
            need = set()
            for x in combo:
                if x and id(x[1]) in weak_regs:
                    need |= weak_regs[id(x[1])]
            if not need:
                return True
            cov = set()
            for x in combo:
                if x:
                    cov.update(range(x[1][0], x[1][1]))
            for r in need:
                a, b = regions[r]
                for k in range(a, b):
                    if k not in cov:
                        return False
            return True
        for s in S_:
            for w in W_:
                if s and w and s[1][0] < w[1][1] and w[1][0] < s[1][1]:
                    continue
                for p in P_:
                    if p and ((s and s[1][0] < p[1][1] and p[1][0] < s[1][1]) or (w and w[1][0] < p[1][1] and p[1][0] < w[1][1])):
                        continue
                    tot = (s[0] if s else 0) + (w[0] if w else 0) + (p[0] if p else 0)
                    pos = [x[1][0] for x in (s, w, p) if x]
                    if len(pos) >= 2 and pos == sorted(pos):
                        tot += self.ORDER_BONUS
                    if tot > best_sc + 1e-9 and explained((s, w, p)):
                        best_sc, best = tot, (s, w, p)
        return [x[1] if x else None for x in best]

    def _regions(self, T):
        """Maximal runs of name tokens (no prefix word, no house number), split at separators."""
        out, n = [], T['n']
        i = 0
        while i < n:
            if T['kind'][i] != 'name':
                i += 1
                continue
            j = i + 1
            while j < n and T['kind'][j] == 'name' and T['seg'][j] == T['seg'][i] and T['soft'][j] == T['soft'][i]:
                j += 1
            out.append((i, j))
            i = j
        return out

    def _fuzzy_candidates(self, T, chosen, deadline):
        covered = [None] * T['n']
        for c in chosen:
            if c:
                for k in range(c[0], c[1]):
                    covered[k] = c
        empty = {lv for lv, c in zip((self.S, self.W, self.P), chosen) if c is None}
        out = []
        for a, b in T['regions']:
            if all(covered[k] is not None and covered[k][4] >= self.Q_STRONG for k in range(a, b)):
                continue
            queries = []
            if b - a <= 10:
                queries.append((a, b))
            strong_inside = any(covered[k] is not None and covered[k][4] >= self.Q_STRONG for k in range(a, b))
            k = a
            while strong_inside and k < b:    # uncovered runs next to strong matches inside the region
                if covered[k] is None:
                    m = k
                    while m < b and covered[m] is None:
                        m += 1
                    if (k, m) != (a, b):
                        queries.append((k, m))
                    k = m
                else:
                    k += 1
            for qa, qb in queries:
                if time.perf_counter() > deadline:
                    return out
                h = self._hint_before(T, qa)
                if h is not None and h[1]:
                    levels = [h[0]]
                else:
                    levels = [self.S, self.W, self.P]
                glued = ''.join(T['pln'][qa:qb])
                if len(glued) < 4:
                    continue
                for lv in levels:
                    res = self._fuzzy_query(glued, lv, deadline)
                    if not res:
                        continue
                    s1, e1 = res[0]
                    s2 = 0.0
                    for s_, e_ in res[1:]:
                        if self.glued_of[e_] != self.glued_of[e1]:
                            s2 = s_
                            break
                    context = (h is not None and h[0] == lv) or lv in empty
                    m = s1 - s2
                    ok = (s1 >= self.FZ_STRONG and m >= self.FZ_STRONG_MARGIN) or \
                         (context and s1 >= self.FZ_MID and m >= self.FZ_MID_MARGIN) or \
                         (context and s1 >= self.FZ_MIN and m >= self.FZ_MARGIN)
                    if ok:
                        out.append((qa, qb, lv, e1, self.FZ_Q_BASE + self.FZ_Q_SCALE * s1, 'fuzzy', None))
        return out

    # ------------------------------------------------------------------ public API
    def process(self, s: str):
        try:
            deadline = time.perf_counter() + self.TIME_BUDGET
            if not isinstance(s, str) or not s.strip():
                return {'province': '', 'ward': '', 'street': ''}
            T = self._prepare(s)
            cands = self._exact_candidates(T)
            chosen = self._decode(T, cands)
            if time.perf_counter() < deadline:
                fz = self._fuzzy_candidates(T, chosen, deadline)
                if fz:
                    chosen = self._decode(T, cands + fz)
            out = {'province': '', 'ward': '', 'street': ''}
            for c in chosen:
                if c:
                    out[self.OUT_KEYS[c[2]]] = self.ents[c[3]][1]
            return out
        except Exception:
            return {'province': '', 'ward': '', 'street': ''}

    def debug(self, s):
        """Candidates and decisions for one address (used by tools/evaluate.py failure dumps)."""
        T = self._prepare(s)
        cands = self._exact_candidates(T)
        chosen = self._decode(T, cands)
        fz = self._fuzzy_candidates(T, chosen, time.perf_counter() + 1.0)
        fmt = lambda c: {'span': ' '.join(T['acc'][c[0]:c[1]]), 'level': self.OUT_KEYS[c[2]], 'entity': self.ents[c[3]][1],
                         'q': round(c[4], 3), 'src': c[5], 'score': round(self._score(T, c), 3)}
        return {'tokens': list(zip(T['pln'], T['kind'], T['hint'])),
                'exact': sorted((fmt(c) for c in cands), key=lambda d: -d['score'])[:15],
                'chosen_exact': [fmt(c) if c else None for c in chosen],
                'fuzzy': [fmt(c) for c in fz]}


# In[ ]:


# Download public test
get_ipython().system('rm -rf test.json')
get_ipython().system('gdown --fuzzy https://drive.google.com/file/d/18qzaHmx9-fcKPi4gTq304G2JvXy_g6XW/view?usp=sharing -O test.json')
get_ipython().system('gdown --fuzzy https://drive.google.com/file/d/1PHRkRLRaO2vFivLbcPJsaxjvZ7K_I3lU/view?usp=drive_link -O list_province.txt')
get_ipython().system('gdown --fuzzy https://drive.google.com/file/d/1QrSouYn6IUEW7Impje1vOxzsksjlAJ-h/view?usp=drive_link -O list_ward.txt')
get_ipython().system('gdown --fuzzy https://drive.google.com/file/d/1yP2dBE8K9QtUiaLPewtQRr-hDH0gOgfa/view?usp=drive_link -O list_street.txt')


# In[ ]:


def _judge_normalize(s: str, context=None):
    return s

EXCEL_FILE = f'{TEAM_NAME}.xlsx'

import json
import time
with open('test.json') as f:
    data = json.load(f)

with open("list_province.txt") as f:
    list_province = f.read().strip().splitlines()

with open("list_ward.txt") as f:
    list_ward = f.read().strip().splitlines()

with open("list_street.txt") as f:
    list_street = f.read().strip().splitlines()

summary_only = True
df = []
solution = Solution(
    list_province=list_province,
    list_ward=list_ward,
    list_street=list_street,
)
timer = []
correct = 0
for test_idx, data_point in enumerate(data):
    address = data_point["address"]

    ok = 0
    try:
        answer = data_point["result"]
        answer["province_normalized"] = _judge_normalize(answer["province"])
        answer["ward_normalized"] = _judge_normalize(answer["ward"])
        answer["street_normalized"] = _judge_normalize(answer["street"])

        start = time.perf_counter_ns()
        result = solution.process(address)
        finish = time.perf_counter_ns()
        timer.append(finish - start)
        result["province_normalized"] = _judge_normalize(result["province"])
        result["ward_normalized"] = _judge_normalize(result["ward"])
        result["street_normalized"] = _judge_normalize(result["street"])

        province_correct = int(answer["province_normalized"] == result["province_normalized"])
        ward_correct = int(answer["ward_normalized"] == result["ward_normalized"])
        street_correct = int(answer["street_normalized"] == result["street_normalized"])
        ok = province_correct + street_correct + ward_correct

        df.append([
            test_idx,
            address,

            answer["province"],
            result["province"],
            answer["province_normalized"],
            result["province_normalized"],
            province_correct,

            answer["ward"],
            result["ward"],
            answer["ward_normalized"],
            result["ward_normalized"],
            ward_correct,

            answer["street"],
            result["street"],
            answer["street_normalized"],
            result["street_normalized"],
            street_correct,

            ok,
            timer[-1] / 1_000_000_000,
        ])
    except Exception as e:
        print(f"{answer = }")
        print(f"{result = }")
        df.append([
            test_idx,
            address,

            answer["province"],
            "EXCEPTION",
            answer["province_normalized"],
            "EXCEPTION",
            0,

            answer["ward"],
            "EXCEPTION",
            answer["ward_normalized"],
            "EXCEPTION",
            0,

            answer["street"],
            "EXCEPTION",
            answer["street_normalized"],
            "EXCEPTION",
            0,

            0,
            0,
        ])
        # any failure count as a zero correct
        pass
    correct += ok


    if not summary_only:
        # responsive stuff
        print(f"Test {test_idx:5d}/{len(data):5d}")
        print(f"Correct: {ok}/3")
        print(f"Time Executed: {timer[-1] / 1_000_000_000:.4f}")


print(f"-"*30)
total = len(data) * 3
score_scale_10 = round(correct / total * 10, 2)
if len(timer) == 0:
    timer = [0]
max_time_sec = round(max(timer) / 1_000_000_000, 4)
avg_time_sec = round((sum(timer) / len(timer)) / 1_000_000_000, 4)

import pandas as pd

df2 = pd.DataFrame(
    [[correct, total, score_scale_10, max_time_sec, avg_time_sec]],
    columns=['correct', 'total', 'score / 10', 'max_time_sec', 'avg_time_sec',],
)

columns = [
    'ID',
    'text',

    'province',
    'province_student',
    'province_normalized',
    'province_student_normalized',
    'province_correct',

    'ward',
    'ward_student',
    'ward_normalized',
    'ward_student_normalized',
    'ward_correct',

    'street',
    'street_student',
    'street_normalized',
    'street_student_normalized',
    'street_correct',

    'total_correct',
    'time_sec',
]

df = pd.DataFrame(df)
df.columns = columns

print(f'{TEAM_NAME = }')
print(f'{EXCEL_FILE = }')
print(df2)

get_ipython().system('pip install xlsxwriter')
writer = pd.ExcelWriter(EXCEL_FILE, engine='xlsxwriter')
df2.to_excel(writer, index=False, sheet_name='summary')
df.to_excel(writer, index=False, sheet_name='details')
writer.close()

