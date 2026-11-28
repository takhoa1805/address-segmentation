import sys, os, json, random, collections
sys.path.insert(0, os.path.dirname(__file__))
from common import *
E = sys.argv[1]
m = json.load(open(DL + '/ward_geo_map.json'))
key = {(x['province'], x['ward']): x for x in m}
pub = json.load(open(E + '/public.json'))
W = open(E + '/public_list_ward.txt').read().strip().splitlines()
off = load_official()
byname = collections.defaultdict(set)
for o in off: byname[o['ward']].add(o['province'])
sel = {}
for x in pub:
    k = (x['result']['province'], x['result']['ward']); sel[k] = 'public_test'
for w in W:
    if len(byname[w]) == 1:
        k = (next(iter(byname[w])), w); sel.setdefault(k, 'public_list_unique')
print('from public:', collections.Counter(sel.values()), 'not geo-mapped:', [k for k in sel if k not in key])
rng = random.Random(261)
per = collections.Counter(p for p, _ in sel)
for p in sorted({x['province'] for x in m}):
    pool = [x for x in m if x['province'] == p and (p, x['ward']) not in sel]
    ph = [x for x in pool if x['ward_type'] == 'phường']; xa = [x for x in pool if x['ward_type'] != 'phường']
    rng.shuffle(ph); rng.shuffle(xa)
    for x in (ph + xa)[: max(0, 10 - per[p])]:
        sel[(p, x['ward'])] = 'random_fill'
out = [dict(key[k], selected_by=v) for k, v in sel.items() if k in key]
print('selected', len(out), collections.Counter(x['selected_by'] for x in out))
json.dump(out, open(DL + '/selected_wards.json', 'w'), ensure_ascii=False, indent=0)
