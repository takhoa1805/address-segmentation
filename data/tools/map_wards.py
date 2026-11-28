import sys, os, re, csv, json, collections, unicodedata
sys.path.insert(0, os.path.dirname(__file__))
from common import *
from geo import load_poly
off = load_official(); idx = ward_geo_index()
dirs = sorted({d for d, _ in idx})
pdir = {}
for p in {o['province'] for o in off}:
    s = slug(p); pdir[p] = [d for d in dirs if d.split('_', 1)[1] in (s, 'tinh_' + s, 'thu_đo_' + s)][0]
TYPEW = {'phuong', 'xa', 'quan', 'đac', 'khu', 'huyen'}
def cands(o):
    n = slug(o['ward']); t = slug(o['ward_type'])
    alts = {n, '_'.join(w for w in n.split('_') if w not in TYPEW)}
    types = {t, 'phuong', 'xa', 'đac_khu'}
    return [(pdir[o['province']], a + '_' + ty) for a in alts for ty in types]
# admin-center coordinates from bando CSV (names keyed tone-insensitively)
TONES = {'̀','́','̉','̃','̣'}
def tkey(s):
    d = unicodedata.normalize('NFD', nfc(s).replace('BÌ', 'Bì'))
    return unicodedata.normalize('NFC', ''.join(c for c in d if c not in TONES)).casefold() + '|' + ''.join(sorted(c for c in d if c in TONES))
center = {}
for r in csv.DictReader(open(DL + '/tnmh_bando_ward.csv', encoding='utf-8')):
    pv = re.sub(r'^(thủ đô|thành phố|tỉnh)\s+', '', nfc(r['tentinh']), flags=re.I)
    center[(tkey(pv), tkey(r['tenhc']))] = (float(r['kinhdo']), float(r['vido']), r['loai'])
used = collections.Counter(); result = []; problems = []
for o in off:
    paths = []
    for c in cands(o):
        paths += idx.get(c, [])
    paths = sorted(set(paths))
    cx, cy, btype = center[(tkey(o['province']), tkey(o['ward']))]
    ok = [p for p in paths if load_poly(p).contains(cx, cy)]
    if len(ok) != 1:
        problems.append((o['province'], o['ward'], o['ward_type'], [os.path.basename(p) for p in paths], len(ok)))
        continue
    used[ok[0]] += 1
    result.append(dict(o, geo=ok[0], center=[cx, cy], bando_type=btype))
print('mapped', len(result), 'problems', len(problems))
for p in problems: print('  ', p)
print('files used twice', [p for p, c in used.items() if c > 1])
json.dump(result, open(DL + '/ward_geo_map.json', 'w'), ensure_ascii=False)
