"""Build reference lists, the hierarchy database and base (street, ward, province) triples.

Inputs : official 2025 units (GSO copy, cross-checked against 2 sapnhap.bando copies),
         OSM named highways assigned to wards by point-in-polygon, the public test data.
Outputs: build/db.json used by gen_tests.py
"""
import sys, os, re, json, random, collections
sys.path.insert(0, os.path.dirname(__file__))
from common import DL, load_official
from textutil import nfc, key, fold

E = sys.argv[1]
OUT = os.path.join(os.path.dirname(__file__), '..', 'build'); os.makedirs(OUT, exist_ok=True)
rng = random.Random(261)

pub = json.load(open(E + '/public.json', encoding='utf-8'))
PUB_P = open(E + '/public_list_province.txt', encoding='utf-8').read().strip().splitlines()
PUB_W = open(E + '/public_list_ward.txt', encoding='utf-8').read().strip().splitlines()
PUB_S = open(E + '/public_list_street.txt', encoding='utf-8').read().strip().splitlines()

# ---------- official units ----------
off = load_official()
# Ward types where GSO and sapnhap.bando disagree: never write a Phường/Xã prefix for them.
DISPUTED_TYPE = {('Hải Phòng', 'Vĩnh Hòa'), ('Hải Phòng', 'Việt Hòa'), ('Cần Thơ', 'Phong Điền'), ('Cần Thơ', 'Tân Lộc')}
units = []
for o in off:
    units.append({'province': o['province'],
                  'province_type': 'city' if o['province_type'] == 'thành phố trung ương' else 'province',
                  'ward': o['ward'],
                  'ward_type': 'unknown' if (o['province'], o['ward']) in DISPUTED_TYPE else o['ward_type']})
PROV_TYPE = {u['province']: u['province_type'] for u in units}
assert len(PROV_TYPE) == 34 and sum(v == 'city' for v in PROV_TYPE.values()) == 6
WARD_TYPE = {(u['province'], u['ward']): u['ward_type'] for u in units}
assert set(PUB_P) <= set(PROV_TYPE) and set(PUB_W) <= {u['ward'] for u in units}

# ---------- street names from OSM ----------
recs = json.load(open(DL + '/osm_ways_in_selected_wards.json', encoding='utf-8'))
sel = json.load(open(DL + '/selected_wards.json', encoding='utf-8'))
pub_ak = {key(s, 'acc'): s for s in PUB_S}
ALLEY = re.compile(r'^(ngõ|ngo|ngách|hẻm|hẽm|kiệt|hxh|k|h)\s*\.?\s*(số\s*)?\d', re.I)
NOT_STREET = re.compile(r'^(cầu|hầm|vòng xoay|bùng binh|nút giao|cao tốc|đường dẫn|lối|path|bridge)\b', re.I)
ADMIN_WORD = re.compile(r'^(tỉnh|huyện|xã|phường|quận|thành phố|thị xã|thị trấn|tp|tx)\b', re.I)
VI_CHARS = re.compile(r"^[0-9A-Za-zÀ-ỹĐđ .'\-]+$")
def norm_street(n):
    n = re.sub(r'\s+', ' ', nfc(n)).strip()
    if not n or not VI_CHARS.match(n): return None            # punctuation, CJK, en-dash, slash ...
    if n[-1] in '.-' or ' - ' in n or '--' in n: return None
    m = re.match(r'^(đường|phố|đ\.)\s*(.+)$', n, re.I)
    if m: n = m.group(2).strip()
    if re.match(r'^số\s+\S', n, re.I): n = 'Số' + n[2:]
    if '.' in n: return None                                  # 'Ngõ .. X', 'P.' leftovers
    if re.match(r'^(hẻm|ngõ|kiệt|ngách|hxh)\b', n, re.I): return None  # alleys: generic or named after another street
    first = n.split()[0]
    if first[0] in 'Đđ' and fold(first) == 'duong': return None    # misspelled road word left at the start: "Đướng X"
    if re.match(r'^(phố|hướng|làn|tuyến|tránh|đi|cổng|chxd|ngã ba|ngã tư|ngã năm|lối|nhà|khu tập|tổ|bt\d+|ngox|ngô \d+)\b', n, re.I): return None
    if re.search(r'\b(thành phố|tỉnh|phường|xã|quận|huyện|thị xã|thị trấn)\b', n, re.I): return None   # admin words inside a street name
    if re.search(r'\b(?i:đường|phố|ngõ|ngách|hẻm|kiệt)\s+(\d|[A-ZĐ])', n): return None      # an embedded address: "... Ngõ 260 Phố Đội Cấn"
    if ALLEY.match(n) or NOT_STREET.match(n) or ADMIN_WORD.match(n): return None
    if re.match(r'^số\s*\d+\w*\s+\D{2,}', n, re.I): return None  # "Số 18 An Dương Vương" = a house address
    if not n[0].isupper() and not n[0].isdigit(): return None
    if n.isascii() and len(n.split()) > 3: return None          # English phrases
    if len(fold(n).replace(' ', '')) < 2: return None
    return pub_ak.get(key(n, 'acc'), n)

name_forms = collections.defaultdict(collections.Counter)   # acc key -> Counter(original forms)
ward_streets = collections.defaultdict(set)                  # (prov, ward) -> acc keys (strict: >=2 nodes inside)
for r in recs:
    s = norm_street(r['name'])
    if not s: continue
    k = key(s, 'acc')
    name_forms[k][s] += 1
    if r['n_in'] >= 2:
        ward_streets[(r['province'], r['ward'])].add(k)
canon = {}
for k, c in name_forms.items():
    canon[k] = pub_ak.get(k) or c.most_common(1)[0][0]
osm_names = set(canon.values())

# ---------- held-out streets (real, but deliberately NOT in the street list) ----------
cands = sorted(n for n in osm_names if n not in set(PUB_S) and not n.isdigit())
rng.shuffle(cands)
heldout = set(cands[: int(0.06 * len(cands))])
S_FULL = sorted((set(PUB_S) | osm_names) - heldout)
assert set(PUB_S) <= set(S_FULL)
_ak = collections.Counter(key(s, 'acc') for s in S_FULL)
assert all(c == 1 for k, c in _ak.items() if k not in {key(x, 'acc') for x in PUB_S}), 'duplicate acc keys'

P_FULL = sorted(PROV_TYPE)
W_ALL = sorted({u['ward'] for u in units})
W_EXT = sorted(set(PUB_W) | {x['ward'] for x in sel})

# ---------- base triples ----------
triples = {}
for i, x in enumerate(pub):
    r = x['result']
    triples.setdefault((r['street'], r['ward'], r['province']), {'source': f'public#{i}'})
for (p, w), cfs in ward_streets.items():
    for k in cfs:
        s = canon[k]
        triples.setdefault((s, w, p), {'source': 'osm'})
for (s, w, p), meta in triples.items():
    assert (p, w) in WARD_TYPE, (s, w, p)
    meta['in_list'] = s in set(S_FULL)
    meta['street_numeric'] = s.isdigit()

# hierarchy: street -> set of (ward, province) where it is known to exist
street_loc = collections.defaultdict(set)
for (s, w, p), m in triples.items():
    street_loc[s].add((w, p))

db = {
    'lists': {'full': {'province': P_FULL, 'ward': W_ALL, 'street': S_FULL},
              'extended': {'province': P_FULL, 'ward': W_EXT, 'street': S_FULL},
              'public': {'province': PUB_P, 'ward': PUB_W, 'street': PUB_S}},
    'units': units,
    'triples': [{'street': s, 'ward': w, 'province': p, **m} for (s, w, p), m in sorted(triples.items())],
    'heldout': sorted(heldout),
    'selected_wards': [{'province': x['province'], 'ward': x['ward'], 'selected_by': x['selected_by']} for x in sel],
}
json.dump(db, open(OUT + '/db.json', 'w', encoding='utf-8'), ensure_ascii=False)
tr = db['triples']
print('provinces', len(P_FULL), 'wards all', len(W_ALL), 'wards ext', len(W_EXT), 'streets', len(S_FULL), 'heldout', len(heldout))
print('triples', len(tr), collections.Counter(t['source'] if t['source'] == 'osm' else 'public' for t in tr),
      'in_list', sum(t['in_list'] for t in tr), 'heldout-street triples', sum(not t['in_list'] for t in tr))
pubtr = [t for t in tr if t['source'] != 'osm']
osm_has = sum(1 for t in pubtr if key(t['street'], 'acc') in ward_streets.get((t['province'], t['ward']), set()))
print('public triples confirmed by OSM (>=2 nodes in ward):', osm_has, '/', len(pubtr))
print('streets per selected ward: median', sorted(len(v) for v in ward_streets.values())[len(ward_streets) // 2])
