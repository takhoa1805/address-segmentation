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
from collections import defaultdict, namedtuple

try:
    import editdistance
except ImportError:
    editdistance = None


# In[ ]:


# NOTE: you MUST change this cell
# New methods / functions must be written under class Solution.
class Solution:
    """Split a noisy Vietnamese address into street, ward and province names taken from the given lists."""

    STREET, WARD, PROVINCE = 0, 1, 2
    LEVELS = (STREET, WARD, PROVINCE)
    LEVEL_NAMES = ('street', 'ward', 'province')
    NAME, PREFIX, NUMBER = 'name', 'prefix', 'number'

    TIME_BUDGET_SECONDS = 0.040
    MAX_INPUT_CHARS = 250
    MAX_INPUT_WORDS = 40
    MAX_NAME_WORDS = 8
    MAX_ABBREVIATION_WORDS = 6
    MAX_FUZZY_REGION_WORDS = 10
    MIN_FUZZY_CHARS = 4
    CANDIDATES_PER_LEVEL = 10
    FUZZY_CANDIDATES = 25
    MAX_POSTING_LENGTH = 2500
    MAX_LENGTH_DIFFERENCE = 0.6
    WORD_CACHE_LIMIT = 300000

    QUALITY_ACCENTED = 1.00
    QUALITY_PLAIN = 0.96
    QUALITY_ALIAS = 0.95
    QUALITY_STRONG = 0.95
    QUALITY_SPLIT_PREFIX = 0.93
    QUALITY_SPLIT_PLAIN_PENALTY = 0.02
    QUALITY_SPLIT_GLUED = QUALITY_SPLIT_PREFIX - 0.05
    QUALITY_GLUED = 0.92
    QUALITY_ABBREVIATION = 0.85
    QUALITY_ACCENT_CONFLICT = 0.80
    QUALITY_SINGLE_WORD_ACCENT_CONFLICT = QUALITY_ACCENT_CONFLICT - 0.1
    QUALITY_ABBREVIATION_STARTING_WITH_PREFIX = 0.70
    QUALITY_PREFIX_ACCENT_CONFLICT = 0.6
    FUZZY_QUALITY_BASE = 0.40
    FUZZY_QUALITY_PER_SIMILARITY = 0.45

    PREFIX_MATCH_BONUS = 0.60
    PREFIX_MISMATCH_PENALTY = 0.90
    AFTER_HOUSE_NUMBER_BONUS = 0.25
    POSITION_WEIGHT = 0.10
    ORDER_BONUS = 0.08
    SCORE_EPSILON = 1e-9

    FUZZY_ACCEPTANCE_TIERS = (
        (0.82, 0.03, False),
        (0.70, 0.04, True),
        (0.62, 0.10, True),
    )

    WORD_PATTERN = re.compile(r'\d+[^\W\d_]*(?:/\d+[^\W\d_]*)+|[^\W_]+|[,;|()\[\]{}¦]')
    DASH_SEPARATOR = re.compile(r'\s+[-–—]+\s+')
    HOUSE_NUMBER = re.compile(r'\d+[a-z]*(?:/\d+[a-z]*)*|k\d+[a-z]*')
    HARD_SEPARATORS = set(',;|()[]{}')
    SOFT_SEPARATOR = '¦'
    TONE_LETTERS = {'̀': 'f', '́': 's', '̉': 'r', '̃': 'x', '̣': 'j'}
    VOWELS = set('aeiouy')
    CONSONANT_CLUSTERS = {'ng', 'th', 'tr', 'nh', 'ch', 'gi', 'ph', 'kh', 'qu'}

    PREFIX_WORDS = {
        'tỉnh': PROVINCE, 'tp': PROVINCE, 't': PROVINCE,
        'phường': WARD, 'p': WARD, 'xã': WARD, 'x': WARD,
        'đường': STREET, 'đ': STREET, 'phố': STREET, 'ngõ': STREET, 'ngách': STREET, 'hẻm': STREET, 'kiệt': STREET,
    }
    TWO_WORD_PREFIXES = {('thanh', 'pho'): PROVINCE, ('thu', 'do'): PROVINCE, ('dac', 'khu'): WARD}
    GLUED_PREFIXES = (
        ('thanhpho', PROVINCE), ('phuong', WARD), ('dackhu', WARD), ('tinh', PROVINCE), ('duong', STREET),
        ('tp', PROVINCE), ('xa', WARD), ('p', WARD), ('t', PROVINCE), ('x', WARD), ('d', STREET),
    )
    WORDS_BEFORE_HOUSE_NUMBER = {'ngo', 'ngach', 'hem', 'kiet', 'k', 'so'}
    ALLEY_WORDS = ('ngo', 'ngach', 'hem', 'kiet')
    CITY_ALIASES = {
        'ho chi minh': ('hcm', 'tphcm', 'hcmc', 'tphcmc', 'sai gon', 'saigon', 'tp hcm'),
        'ha noi': ('hn', 'tphn', 'tp hn'),
        'da nang': ('tpdn', 'tp dn'),
        'can tho': ('tpct', 'tp ct'),
        'hai phong': ('tphp', 'tp hp'),
    }

    Entry = namedtuple('Entry', 'level name accented plain glued has_dash')
    Candidate = namedtuple('Candidate', 'start end level entry quality source forced_hint')

    class Address:
        __slots__ = ('lower', 'accented', 'plain', 'segment', 'part', 'role', 'prefix_level',
                     'glued_prefix', 'regions', 'region_of')

        def __init__(self):
            self.lower, self.accented, self.plain, self.segment, self.part = [], [], [], [], []

        def __len__(self):
            return len(self.plain)

        def same_segment(self, i, j):
            return self.segment[i] == self.segment[j]

        def same_part(self, i, j):
            return self.segment[i] == self.segment[j] and self.part[i] == self.part[j]

    def __init__(self, list_province, list_ward, list_street):
        self.list_province = list_province
        self.list_ward = list_ward
        self.list_street = list_street
        self._word_cache = {}
        self._edit_distance = editdistance.eval if editdistance is not None else self._levenshtein
        self._prefix_words = self._build_prefix_lookup()
        self.entries = []
        self.keys = {'accented': {}, 'plain': {}, 'glued': {}, 'alias': {}}
        self.entries_by_initials = defaultdict(list)
        self.vocabulary = set()
        self.longest_name = 1
        for level, names in ((self.STREET, list_street), (self.WARD, list_ward), (self.PROVINCE, list_province)):
            for name in self._clean_names(names):
                self._index_entry(level, name)
        self._index_city_aliases()
        self._index_bigrams()
        self._warm_up()

    def process(self, s: str):
        try:
            return self._segment(s)
        except Exception:
            return self._empty_result()

    def debug(self, s):
        address = self._parse(s)
        exact = self._exact_candidates(address)
        chosen = self._decode(address, exact)
        fuzzy = self._fuzzy_candidates(address, chosen, time.perf_counter() + 1.0)

        def describe(c):
            return {'span': ' '.join(address.accented[c.start:c.end]), 'level': self.LEVEL_NAMES[c.level],
                    'entity': self.entries[c.entry].name, 'q': round(c.quality, 3), 'src': c.source,
                    'score': round(self._score(address, c), 3)}
        return {'tokens': list(zip(address.plain, address.role, address.prefix_level)),
                'exact': sorted((describe(c) for c in exact), key=lambda d: -d['score'])[:15],
                'chosen_exact': [describe(c) if c else None for c in chosen],
                'fuzzy': [describe(c) for c in fuzzy]}

    def _segment(self, text):
        deadline = time.perf_counter() + self.TIME_BUDGET_SECONDS
        if not isinstance(text, str) or not text.strip():
            return self._empty_result()
        address = self._parse(text)
        exact = self._exact_candidates(address)
        chosen = self._decode(address, exact)
        if time.perf_counter() < deadline:
            fuzzy = self._fuzzy_candidates(address, chosen, deadline)
            if fuzzy:
                chosen = self._decode(address, exact + fuzzy)
        result = self._empty_result()
        for candidate in chosen:
            if candidate:
                result[self.LEVEL_NAMES[candidate.level]] = self.entries[candidate.entry].name
        return result

    @staticmethod
    def _empty_result():
        return {'province': '', 'ward': '', 'street': ''}

    def _build_prefix_lookup(self):
        lookup = {}
        for word, level in self.PREFIX_WORDS.items():
            accented, plain = self._normalize_word(word)
            lookup[plain] = (level, accented)
        return lookup

    @staticmethod
    def _clean_names(names):
        seen = set()
        for raw in names or []:
            if not isinstance(raw, str):
                continue
            name = unicodedata.normalize('NFC', raw).strip()
            if name and name not in seen:
                seen.add(name)
                yield name

    def _index_entry(self, level, name):
        words = [token for token in self._tokenize(name) if token[0] == 'word']
        if not words:
            return
        accented = [token[2] for token in words]
        plain = [token[3] for token in words]
        entry = len(self.entries)
        self.entries.append(self.Entry(level, name, accented, plain, ''.join(plain), '-' in name or '–' in name))
        self.longest_name = min(self.MAX_NAME_WORDS, max(self.longest_name, len(plain)))
        self._add_key('accented', ' '.join(accented), entry)
        self._add_key('plain', ' '.join(plain), entry)
        self._add_key('glued', ''.join(plain), entry)
        self.vocabulary.update(plain)
        if len(plain) >= 2:
            self.entries_by_initials[self._initials(plain)].append(entry)
        if len(plain) >= 3 and plain[0] == 'quoc' and plain[1] == 'lo':
            self._add_key('alias', 'ql ' + ' '.join(plain[2:]), entry)
            self._add_key('alias', 'ql' + ''.join(plain[2:]), entry)
        if len(plain) == 3 and plain[1] == 'thang' and plain[0].isdigit() and plain[2].isdigit():
            self._add_key('alias', plain[0] + '/' + plain[2], entry)

    def _add_key(self, kind, key, entry):
        entries = self.keys[kind].setdefault(key, [])
        if entry not in entries:
            entries.append(entry)

    def _index_city_aliases(self):
        for city, aliases in self.CITY_ALIASES.items():
            for entry in self.keys['plain'].get(city, []):
                if self.entries[entry].level == self.PROVINCE:
                    for alias in aliases:
                        self._add_key('alias', alias, entry)

    def _index_bigrams(self):
        self.entries_by_level = {level: [i for i, e in enumerate(self.entries) if e.level == level] for level in self.LEVELS}
        self.bigram_postings = {level: defaultdict(list) for level in self.LEVELS}
        self.bigram_counts = []
        for entry, e in enumerate(self.entries):
            bigrams = self._bigrams(e.glued)
            self.bigram_counts.append(len(bigrams))
            postings = self.bigram_postings[e.level]
            for bigram in bigrams:
                postings[bigram].append(entry)

    def _warm_up(self):
        try:
            self.process('Số 1 Đường Lê Lợi, Phường Bến Thành, Thành phố Hồ Chí Minh')
        except Exception:
            pass
        try:
            gc.collect()
            gc.freeze()
        except Exception:
            pass

    @staticmethod
    def _bigrams(text):
        padded = '^' + text + '$'
        return {padded[i:i + 2] for i in range(len(padded) - 1)}

    @staticmethod
    def _initials(pieces):
        return ''.join(piece if piece.isdigit() else piece[0] for piece in pieces)

    def _has_vowel(self, text):
        return bool(set(text) & self.VOWELS)

    def _normalize_word(self, lower_word):
        cached = self._word_cache.get(lower_word)
        if cached is not None:
            return cached
        tone = ''
        base, plain = [], []
        for char in unicodedata.normalize('NFD', lower_word):
            if char in self.TONE_LETTERS:
                tone = self.TONE_LETTERS[char]
                continue
            base.append(char)
            if not unicodedata.combining(char):
                plain.append(char)
        normalized = (unicodedata.normalize('NFC', ''.join(base)) + tone, ''.join(plain).replace('đ', 'd'))
        if len(self._word_cache) > self.WORD_CACHE_LIMIT:
            self._word_cache.clear()
        self._word_cache[lower_word] = normalized
        return normalized

    @staticmethod
    def _split_camel_case(text):
        chars = []
        for k, char in enumerate(text):
            if k and char.isupper():
                previous = text[k - 1]
                starts_word_after_lower = previous.islower()
                starts_word_after_acronym = (previous.isupper() and previous != char
                                             and k + 1 < len(text) and text[k + 1].islower())
                if starts_word_after_lower or starts_word_after_acronym:
                    chars.append(' ')
            chars.append(char)
        return ''.join(chars)

    def _tokenize(self, text):
        text = unicodedata.normalize('NFC', text)
        text = self.DASH_SEPARATOR.sub(' ' + self.SOFT_SEPARATOR + ' ', text)
        text = self._split_camel_case(text)
        tokens = []
        for match in self.WORD_PATTERN.finditer(text):
            token = match.group(0)
            if token in self.HARD_SEPARATORS:
                tokens.append(('hard',))
            elif token == self.SOFT_SEPARATOR:
                tokens.append(('soft',))
            else:
                lower = token.lower()
                accented, plain = self._normalize_word(lower)
                tokens.append(('word', lower, accented, plain))
        return tokens

    @staticmethod
    def _levenshtein(a, b):
        if a == b:
            return 0
        if len(a) < len(b):
            a, b = b, a
        previous = list(range(len(b) + 1))
        for i, char_a in enumerate(a, 1):
            current = [i]
            for j, char_b in enumerate(b, 1):
                current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b)))
            previous = current
        return previous[-1]

    def _parse(self, text):
        address = self._read_words(text[:self.MAX_INPUT_CHARS])
        n = len(address)
        address.role = [self.NAME] * n
        address.prefix_level = [None] * n
        address.glued_prefix = [None] * n
        self._tag_prefixes(address)
        self._tag_house_numbers(address)
        self._find_glued_prefixes(address)
        address.regions = self._find_regions(address)
        address.region_of = [None] * n
        for region, (start, end) in enumerate(address.regions):
            for k in range(start, end):
                address.region_of[k] = region
        return address

    def _read_words(self, text):
        address = self.Address()
        segment = part = 0
        for token in self._tokenize(text):
            if token[0] == 'hard':
                segment += 1
                part += 1
            elif token[0] == 'soft':
                part += 1
            elif len(address) >= self.MAX_INPUT_WORDS:
                break
            else:
                address.lower.append(token[1])
                address.accented.append(token[2])
                address.plain.append(token[3])
                address.segment.append(segment)
                address.part.append(part)
        return address

    def _tag_prefixes(self, a):
        n = len(a)
        for i in range(n - 1):
            level = self.TWO_WORD_PREFIXES.get((a.plain[i], a.plain[i + 1]))
            if level is not None and a.same_segment(i, i + 1):
                self._mark_prefix(a, i, level)
                self._mark_prefix(a, i + 1, level)
        for i in range(n):
            if a.role[i] == self.NAME and self._is_written_as_prefix(a, i) and i + 1 < n and a.same_part(i, i + 1):
                self._mark_prefix(a, i, self._prefix_words[a.plain[i]][0])
        for i in range(1, n):
            if self._is_second_prefix_of_other_level(a, i):
                a.role[i] = self.NAME
                a.prefix_level[i] = None

    def _mark_prefix(self, a, i, level):
        a.role[i] = self.PREFIX
        a.prefix_level[i] = level

    def _is_written_as_prefix(self, a, i):
        known = self._prefix_words.get(a.plain[i])
        return known is not None and (a.accented[i] == a.plain[i] or a.accented[i] == known[1])

    def _is_second_prefix_of_other_level(self, a, i):
        return (a.role[i] == self.PREFIX and a.role[i - 1] == self.PREFIX
                and a.prefix_level[i] != a.prefix_level[i - 1] and a.same_part(i - 1, i)
                and (a.plain[i - 1], a.plain[i]) not in self.TWO_WORD_PREFIXES)

    def _tag_house_numbers(self, a):
        for i in range(len(a)):
            if a.role[i] != self.NAME:
                continue
            if self._is_number_marker(a, i) or self._is_house_number(a, i):
                a.role[i] = self.NUMBER
        for i in range(len(a)):
            is_alley_before_number = (a.role[i] == self.PREFIX and a.prefix_level[i] == self.STREET
                                      and a.plain[i] in self.ALLEY_WORDS and i + 1 < len(a) and a.role[i + 1] == self.NUMBER)
            if is_alley_before_number:
                a.role[i] = self.NUMBER
                a.prefix_level[i] = None

    def _is_number_marker(self, a, i):
        return (a.plain[i] == 'so' and i + 2 < len(a) and a.same_segment(i, i + 1) and a.same_segment(i, i + 2)
                and self.HOUSE_NUMBER.fullmatch(a.plain[i + 1]) and not self.HOUSE_NUMBER.fullmatch(a.plain[i + 2]))

    def _is_house_number(self, a, i):
        word = a.plain[i]
        if not self.HOUSE_NUMBER.fullmatch(word) or not (i + 1 < len(a) and a.same_segment(i, i + 1)):
            return False
        starts_segment = i == 0 or not a.same_segment(i - 1, i)
        follows_alley = i > 0 and a.same_segment(i - 1, i) and (
            a.plain[i - 1] in self.WORDS_BEFORE_HOUSE_NUMBER or a.role[i - 1] == self.NUMBER)
        return starts_segment or follows_alley or '/' in word

    def _find_glued_prefixes(self, a):
        for i in range(len(a)):
            word = a.plain[i]
            if len(word) < 2 or a.role[i] != self.NAME:
                continue
            prefix, level = self._glued_prefix_of(a, i)
            if prefix is None:
                continue
            surface = a.lower[i]
            if len(surface) != len(word) or self._normalize_word(surface[:len(prefix)])[1] != prefix:
                continue
            rest_accented, rest_plain = self._normalize_word(surface[len(prefix):])
            a.glued_prefix[i] = (level, rest_accented, rest_plain)
            if prefix == 'pho' and a.role[i - 1] == self.NAME:
                self._mark_prefix(a, i - 1, self.PROVINCE)

    def _glued_prefix_of(self, a, i):
        word = a.plain[i]
        if i > 0 and a.plain[i - 1] == 'thanh' and word.startswith('pho') and len(word) >= 5 and a.same_segment(i - 1, i):
            return 'pho', self.PROVINCE
        for prefix, level in self.GLUED_PREFIXES:
            rest = word[len(prefix):]
            if word.startswith(prefix) and (len(rest) >= 2 or rest.isdigit()):
                return prefix, level
        return None, None

    def _find_regions(self, a):
        regions = []
        i = 0
        while i < len(a):
            if a.role[i] != self.NAME:
                i += 1
                continue
            j = i + 1
            while j < len(a) and a.role[j] == self.NAME and a.same_part(i, j):
                j += 1
            regions.append((i, j))
            i = j
        return regions

    def _hint_before(self, a, i):
        if i == 0 or not a.same_segment(i - 1, i):
            return None
        if a.role[i - 1] == self.PREFIX:
            return a.prefix_level[i - 1], True
        if a.role[i - 1] == self.NUMBER:
            return self.STREET, False
        return None

    def _hint_for(self, a, candidate):
        if candidate.forced_hint is not None:
            return candidate.forced_hint, True
        return self._hint_before(a, candidate.start)

    def _exact_candidates(self, a):
        found = {}

        def offer(start, end, entry, quality, source, forced_hint=None):
            key = (start, end, entry)
            if key not in found or found[key][0] < quality:
                found[key] = (quality, source, forced_hint)

        known = [word in self.vocabulary for word in a.plain]
        self._offer_word_spans(a, known, offer)
        self._offer_glued_prefix_splits(a, known, found, offer)
        self._offer_abbreviations(a, offer)
        return [self.Candidate(start, end, self.entries[entry].level, entry, quality, source, hint)
                for (start, end, entry), (quality, source, hint) in found.items()]

    def _spans_from(self, a, start):
        for end in range(start + 1, min(len(a), start + self.longest_name) + 1):
            if not a.same_segment(start, end - 1):
                return
            yield end

    def _offer_word_spans(self, a, known, offer):
        keys = self.keys
        for i in range(len(a)):
            for j in self._spans_from(a, i):
                plain_key = ' '.join(a.plain[i:j])
                glued_key = ''.join(a.plain[i:j])
                crosses_dash = a.part[j - 1] != a.part[i]
                for entry in keys['accented'].get(' '.join(a.accented[i:j]), ()):
                    if not crosses_dash or self.entries[entry].has_dash:
                        offer(i, j, entry, self.QUALITY_ACCENTED, 'acc')
                for entry in keys['plain'].get(plain_key, ()):
                    if not crosses_dash or self.entries[entry].has_dash:
                        quality = self._plain_quality(a.accented[i:j], a.plain[i:j], a.role[i:j], self.entries[entry].accented)
                        offer(i, j, entry, quality, 'plain')
                if crosses_dash:
                    continue
                if self._may_be_glued(a, known, i, j):
                    for entry in keys['glued'].get(glued_key, ()):
                        offer(i, j, entry, self.QUALITY_GLUED, 'glued')
                for entry in keys['alias'].get(plain_key, ()):
                    offer(i, j, entry, self.QUALITY_ALIAS, 'alias')
                if j - i == 1:
                    for entry in keys['alias'].get(glued_key, ()):
                        offer(i, j, entry, self.QUALITY_ALIAS, 'alias')

    def _may_be_glued(self, a, known, start, end):
        has_unknown_word = any(not known[k] and a.role[k] != self.PREFIX for k in range(start, end))
        has_split_letter = any(a.role[k] == self.PREFIX and len(a.plain[k]) == 1 for k in range(start + 1, end))
        return has_unknown_word or has_split_letter

    def _plain_quality(self, written_accented, written_plain, roles, entry_accented):
        conflicts = 0
        for accented, plain, role, expected in zip(written_accented, written_plain, roles, entry_accented):
            if accented != expected and accented != plain:
                if role == self.PREFIX:
                    return self.QUALITY_PREFIX_ACCENT_CONFLICT
                conflicts += 1
        if not conflicts:
            return self.QUALITY_PLAIN
        if len(written_accented) == 1:
            return self.QUALITY_SINGLE_WORD_ACCENT_CONFLICT
        return self.QUALITY_ACCENT_CONFLICT

    def _offer_glued_prefix_splits(self, a, known, found, offer):
        well_explained = set()
        for (start, end, _), (quality, _, _) in found.items():
            if quality >= self.QUALITY_GLUED:
                well_explained.update(range(start, end))
        keys = self.keys
        for i in range(len(a)):
            split = a.glued_prefix[i]
            if split is None or (known[i] and i in well_explained):
                continue
            level, rest_accented, rest_plain = split
            for j in self._spans_from(a, i):
                accented_words = [rest_accented] + a.accented[i + 1:j]
                plain_words = [rest_plain] + a.plain[i + 1:j]
                for entry in keys['accented'].get(' '.join(accented_words), ()):
                    offer(i, j, entry, self.QUALITY_SPLIT_PREFIX, 'split', level)
                for entry in keys['plain'].get(' '.join(plain_words), ()):
                    plain_quality = self._plain_quality(accented_words, plain_words, [self.NAME] + a.role[i + 1:j],
                                                        self.entries[entry].accented)
                    quality = self.QUALITY_SPLIT_PREFIX - (self.QUALITY_PLAIN - plain_quality) - self.QUALITY_SPLIT_PLAIN_PENALTY
                    offer(i, j, entry, quality, 'split', level)
                glued_key = ''.join(plain_words)
                for entry in list(keys['glued'].get(glued_key, ())) + list(keys['alias'].get(glued_key, ())):
                    offer(i, j, entry, self.QUALITY_SPLIT_GLUED, 'split', level)

    def _offer_abbreviations(self, a, offer):
        word_pieces = [self._abbreviation_pieces(word) for word in a.plain]
        for i in range(len(a)):
            pieces, from_prefix, has_abbreviation = [], [], False
            for j in range(i + 1, min(len(a), i + self.MAX_ABBREVIATION_WORDS) + 1):
                if not a.same_part(i, j - 1):
                    break
                new_pieces, abbreviated = word_pieces[j - 1]
                pieces = pieces + new_pieces
                from_prefix = from_prefix + [a.role[j - 1] == self.PREFIX] * len(new_pieces)
                has_abbreviation = has_abbreviation or abbreviated
                if has_abbreviation and len(pieces) >= 2:
                    self._offer_abbreviation_span(a, i, j, pieces, from_prefix, offer)

    def _offer_abbreviation_span(self, a, start, end, pieces, from_prefix, offer):
        matches_by_level = {}
        for entry in self.entries_by_initials.get(self._initials(pieces), ()):
            abbreviated = self._count_abbreviated(pieces, from_prefix, self.entries[entry].plain)
            if abbreviated:
                matches_by_level.setdefault(self.entries[entry].level, []).append((entry, abbreviated))
        for level, matches in matches_by_level.items():
            if len(matches) != 1:
                continue
            entry, abbreviated = matches[0]
            if abbreviated == len(pieces) and len(pieces) < 3 and not self._is_announced(a, start, level):
                continue
            starts_with_prefix = a.role[start] == self.PREFIX
            quality = self.QUALITY_ABBREVIATION_STARTING_WITH_PREFIX if starts_with_prefix else self.QUALITY_ABBREVIATION
            offer(start, end, entry, quality, 'abbr')

    def _is_announced(self, a, i, level):
        hint = self._hint_before(a, i)
        return hint is not None and hint[1] and hint[0] == level

    def _abbreviation_pieces(self, word):
        if word in self.CONSONANT_CLUSTERS:
            return [word], True
        if word.isalpha() and 2 <= len(word) <= 6 and (
                not self._has_vowel(word) or (len(word) <= 5 and word not in self.vocabulary)):
            return list(word), True
        if len(word) >= 3 and word[-1].isdigit() and word[0].isalpha() and not self._has_vowel(word):
            letters = len(word.rstrip('0123456789'))
            return list(word[:letters]) + [word[letters:]], True
        return [word], self._is_initial(word)

    def _is_initial(self, piece):
        return len(piece) == 1 or (piece.isalpha() and not self._has_vowel(piece))

    def _abbreviates(self, piece, word):
        return (not word.isdigit() and word.startswith(piece)
                and (len(piece) == 1 or (len(piece) <= 2 and not self._has_vowel(piece))))

    def _count_abbreviated(self, pieces, from_prefix, words):
        if len(words) != len(pieces):
            return 0
        last = len(pieces) - 1
        abbreviated = 0
        for k, (piece, word, is_prefix_letter) in enumerate(zip(pieces, words, from_prefix)):
            if piece == word:
                continue
            if not self._abbreviates(piece, word):
                return 0
            if is_prefix_letter and k in (0, last):
                neighbour = pieces[1] if k == 0 else pieces[k - 1]
                if not self._is_initial(neighbour):
                    return 0
            abbreviated += 1
        return abbreviated

    def _fuzzy_candidates(self, a, chosen, deadline):
        covered = [None] * len(a)
        for candidate in chosen:
            if candidate:
                for k in range(candidate.start, candidate.end):
                    covered[k] = candidate
        empty_levels = {level for level, candidate in zip(self.LEVELS, chosen) if candidate is None}
        accepted = []
        for region in a.regions:
            for start, end in self._fuzzy_queries(region, covered):
                if time.perf_counter() > deadline:
                    return accepted
                hint = self._hint_before(a, start)
                levels = [hint[0]] if hint is not None and hint[1] else list(self.LEVELS)
                glued = ''.join(a.plain[start:end])
                if len(glued) < self.MIN_FUZZY_CHARS:
                    continue
                for level in levels:
                    best = self._best_fuzzy_match(glued, level, deadline)
                    if best is None:
                        continue
                    entry, similarity, margin = best
                    has_context = (hint is not None and hint[0] == level) or level in empty_levels
                    if self._accept_fuzzy(similarity, margin, has_context):
                        quality = self.FUZZY_QUALITY_BASE + self.FUZZY_QUALITY_PER_SIMILARITY * similarity
                        accepted.append(self.Candidate(start, end, level, entry, quality, 'fuzzy', None))
        return accepted

    def _fuzzy_queries(self, region, covered):
        start, end = region
        strongly_covered = [covered[k] is not None and covered[k].quality >= self.QUALITY_STRONG for k in range(start, end)]
        if all(strongly_covered):
            return []
        queries = [region] if end - start <= self.MAX_FUZZY_REGION_WORDS else []
        if any(strongly_covered):
            k = start
            while k < end:
                if covered[k] is None:
                    run_end = k
                    while run_end < end and covered[run_end] is None:
                        run_end += 1
                    if (k, run_end) != region:
                        queries.append((k, run_end))
                    k = run_end
                else:
                    k += 1
        return queries

    def _accept_fuzzy(self, similarity, margin, has_context):
        for min_similarity, min_margin, needs_context in self.FUZZY_ACCEPTANCE_TIERS:
            if (has_context or not needs_context) and similarity >= min_similarity and margin >= min_margin:
                return True
        return False

    def _best_fuzzy_match(self, glued, level, deadline):
        matches = self._fuzzy_matches(glued, level, deadline)
        if not matches:
            return None
        best_similarity, best_entry = matches[0]
        runner_up = 0.0
        for similarity, entry in matches[1:]:
            if self.entries[entry].glued != self.entries[best_entry].glued:
                runner_up = similarity
                break
        return best_entry, best_similarity, best_similarity - runner_up

    def _fuzzy_matches(self, glued, level, deadline):
        pool = self.entries_by_level[level] if level == self.PROVINCE else self._entries_sharing_bigrams(glued, level)
        matches = []
        for k, entry in enumerate(pool):
            if (k & 15) == 15 and time.perf_counter() > deadline:
                break
            other = self.entries[entry].glued
            longest = max(len(glued), len(other))
            if abs(len(glued) - len(other)) > self.MAX_LENGTH_DIFFERENCE * longest:
                continue
            matches.append((1.0 - self._edit_distance(glued, other) / longest, entry))
        matches.sort(key=lambda match: -match[0])
        return matches

    def _entries_sharing_bigrams(self, glued, level):
        bigrams = self._bigrams(glued)
        postings = self.bigram_postings[level]
        shared = {}
        for bigram in bigrams:
            entries = postings.get(bigram)
            if not entries or len(entries) > self.MAX_POSTING_LENGTH:
                continue
            for entry in entries:
                shared[entry] = shared.get(entry, 0) + 1
        counts = self.bigram_counts

        def jaccard(item):
            entry, common = item
            return common / (len(bigrams) + counts[entry] - common)
        ranked = sorted(shared.items(), key=lambda item: -jaccard(item))[:self.FUZZY_CANDIDATES]
        return [entry for entry, _ in ranked]

    def _score(self, a, candidate):
        score = candidate.quality * (candidate.end - candidate.start)
        hint = self._hint_for(a, candidate)
        if hint is not None:
            level, from_prefix_word = hint
            if from_prefix_word:
                score += self.PREFIX_MATCH_BONUS if level == candidate.level else -self.PREFIX_MISMATCH_PENALTY
            elif level == candidate.level:
                score += self.AFTER_HOUSE_NUMBER_BONUS
        middle = (candidate.start + candidate.end) / 2.0 / max(1, len(a))
        if candidate.level == self.STREET:
            score += self.POSITION_WEIGHT * (1 - middle)
        elif candidate.level == self.PROVINCE:
            score += self.POSITION_WEIGHT * middle
        return score

    def _decode(self, a, candidates):
        ranked = self._rank_by_level(a, candidates)
        weak_regions = self._weak_candidate_regions(a, ranked)
        best, best_score = (None, None, None), 0.0
        for combination in self._non_overlapping(ranked):
            score = sum(scored[0] for scored in combination if scored)
            starts = [scored[1].start for scored in combination if scored]
            if len(starts) >= 2 and starts == sorted(starts):
                score += self.ORDER_BONUS
            if score > best_score + self.SCORE_EPSILON and self._is_explained(a, combination, weak_regions):
                best, best_score = combination, score
        return [scored[1] if scored else None for scored in best]

    def _rank_by_level(self, a, candidates):
        ranked = {level: [] for level in self.LEVELS}
        for candidate in candidates:
            score = self._score(a, candidate)
            if score > 0:
                ranked[candidate.level].append((score, candidate))
        for level in self.LEVELS:
            ranked[level].sort(key=lambda scored: (-scored[0], scored[1].start, scored[1].entry))
            ranked[level] = ranked[level][:self.CANDIDATES_PER_LEVEL]
        return ranked

    def _weak_candidate_regions(self, a, ranked):
        weak = {}
        for level in self.LEVELS:
            for _, candidate in ranked[level]:
                hint = self._hint_for(a, candidate)
                after_other_prefix = hint is not None and hint[1] and hint[0] != candidate.level
                if candidate.quality < self.QUALITY_STRONG or after_other_prefix:
                    weak[id(candidate)] = {a.region_of[k] for k in range(candidate.start, candidate.end)
                                           if a.region_of[k] is not None}
        return weak

    def _non_overlapping(self, ranked):
        def overlap(x, y):
            return x and y and x[1].start < y[1].end and y[1].start < x[1].end
        for street in [None] + ranked[self.STREET]:
            for ward in [None] + ranked[self.WARD]:
                if overlap(street, ward):
                    continue
                for province in [None] + ranked[self.PROVINCE]:
                    if not overlap(province, street) and not overlap(province, ward):
                        yield street, ward, province

    def _is_explained(self, a, combination, weak_regions):
        regions_to_explain = set()
        for scored in combination:
            if scored and id(scored[1]) in weak_regions:
                regions_to_explain |= weak_regions[id(scored[1])]
        if not regions_to_explain:
            return True
        explained = set()
        for scored in combination:
            if scored:
                explained.update(range(scored[1].start, scored[1].end))
        return all(k in explained for region in regions_to_explain for k in range(*a.regions[region]))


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

