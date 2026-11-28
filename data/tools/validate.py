"""Independent re-check of the exported files. Uses only the exported data/ folder (not generator internals)."""
import sys, os, json, re, unicodedata, collections
E = sys.argv[1]
D = os.path.join(E, 'data')
errors = collections.Counter(); examples = collections.defaultdict(list)
def err(kind, x):
    errors[kind] += 1
    if len(examples[kind]) < 5: examples[kind].append(x)

def fold_ns(s):
    s = unicodedata.normalize('NFC', s).replace('đ', 'd').replace('Đ', 'D')
    s = ''.join(c for c in unicodedata.normalize('NFD', s) if not unicodedata.combining(c)).lower()
    return re.sub(r'[^0-9a-z]', '', s)

units = json.load(open(os.path.join(D, 'db', 'admin_units_2025.json'), encoding='utf-8'))
PAIRS = {(p['province'], w['ward']) for p in units for w in p['wards']}
assert len(units) == 34 and len(PAIRS) == 3321, (len(units), len(PAIRS))
sbw = json.load(open(os.path.join(D, 'db', 'streets_by_ward.json'), encoding='utf-8'))
TRI = {(s, w, p) for p, ws in sbw.items() for w, ss in ws.items() for s in ss}
SP = {(s, p) for s, w, p in TRI}; SW = {(s, w) for s, w, p in TRI}
pub = json.load(open(os.path.join(E, 'public.json'), encoding='utf-8'))
PUBTRI = {(x['result']['street'], x['result']['ward'], x['result']['province']) for x in pub}
TRI |= PUBTRI; SP |= {(s, p) for s, w, p in PUBTRI}; SW |= {(s, w) for s, w, p in PUBTRI}
heldout = set(json.load(open(os.path.join(D, 'db', 'heldout_streets_not_in_list.json'), encoding='utf-8')))

def load_lists(folder):
    return {s: set(open(os.path.join(folder, f'list_{s}.txt'), encoding='utf-8').read().strip().splitlines()) for s in ('province', 'ward', 'street')}

NAME_NOISE = {'typo_light', 'typo_heavy', 'abbreviation', 'glued_words', 'drop_first_letter', 'combo'}
def check_file(path, lists, label, simple=False):
    """simple=True: files without meta (generated_test_data/); category-dependent checks are done on the data/ copies."""
    data = json.load(open(path, encoding='utf-8'))
    seen = {}
    for x in data:
        a, r, m = x.get('address'), x.get('result'), x.get('meta', {})
        if not isinstance(a, str) or not a.strip() or a != a.strip(): err('bad_address', (label, a)); continue
        if set(r) != {'street', 'ward', 'province'} or not all(isinstance(v, str) for v in r.values()): err('bad_result', (label, x)); continue
        s, w, p = r['street'], r['ward'], r['province']
        for slot, v in r.items():
            if v and v not in lists[slot]: err('expected_not_in_list', (label, slot, v, a))
        if s and s in heldout: err('expected_heldout_street', (label, a))
        if simple:
            pass
        elif m.get('category') == 'made_up_combo':
            # must be certifiably fake: this ward name does not exist in this province
            if not (w and p) or (p, w) in PAIRS: err('made_up_combo_is_real', (label, w, p, a))
        else:
            if w and p and (p, w) not in PAIRS: err('ward_not_in_province', (label, w, p, a))
            if s and w and p and (s, w, p) not in TRI: err('street_not_in_ward', (label, s, w, p, a))
            if s and p and not w and (s, p) not in SP: err('street_not_in_province', (label, s, p, a))
            if s and w and not p and (s, w) not in SW: err('street_not_in_ward_name', (label, s, w, a))
        if m.get('category') == 'made_up_names':
            for slot, name in m.get('made_up', {}).items():
                if r[slot] or name in lists['province'] | lists['ward'] | lists['street']: err('made_up_name_in_list', (label, slot, name, a))
                if fold_ns(name) not in fold_ns(a): err('made_up_name_not_in_address', (label, name, a))
        if not simple and not (s or w or p) and m.get('category') not in ('not_in_list', 'made_up_names'): err('all_empty', (label, a))
        if m.get('category') == 'not_in_list':
            rs = m.get('real_street')
            if not rs or rs in lists['street'] or s: err('not_in_list_bad', (label, a, rs))
        # every expected value must be visibly present when names were not noised
        cat = m.get('category')
        if not simple and cat not in NAME_NOISE and cat != 'public_original':
            fa = fold_ns(a)
            for slot, v in r.items():
                if v and fold_ns(v) not in fa: err('value_not_visible_in_address', (label, slot, v, a))
        key = unicodedata.normalize('NFC', a)
        if key in seen and seen[key] != (s, w, p): err('same_address_different_answer', (label, a, seen[key], (s, w, p)))
        seen[key] = (s, w, p)
    return len(data)

G = os.path.join(E, 'generated_test_data')
def load_lists(folder):
    pick = lambda s: next(f for f in os.listdir(folder) if f == f'list_{s}.txt' or f.endswith(f'_list_{s}.txt'))
    return {s: set(open(os.path.join(folder, pick(s)), encoding='utf-8').read().strip().splitlines()) for s in ('province', 'ward', 'street')}
n_root = check_file(os.path.join(G, 'generated.json'), load_lists(G), 'generated', simple=True)
check_file(os.path.join(G, 'generated_hard.json'), load_lists(G), 'generated_hard', simple=True)
# the simple copy must be exactly the data/ copy without meta and without the 200 public cases
_strip = lambda x: {'address': x['address'], 'result': x['result']}
if json.load(open(os.path.join(G, 'generated.json'), encoding='utf-8')) != [_strip(x) for x in json.load(open(os.path.join(D, 'tests', 'full', 'test.json'), encoding='utf-8')) if x['meta']['category'] != 'public_original']:
    err('simple_copy_differs', 'generated.json')
if json.load(open(os.path.join(G, 'generated_hard.json'), encoding='utf-8')) != [_strip(x) for x in json.load(open(os.path.join(D, 'tests', 'hard', 'hard.json'), encoding='utf-8'))]:
    err('simple_copy_differs', 'generated_hard.json')
counts = {'root': n_root}
for prof in ('public', 'extended', 'full'):
    counts[prof] = check_file(os.path.join(D, 'tests', prof, 'test.json'), load_lists(os.path.join(D, 'lists', prof)), prof)
for f in sorted(os.listdir(os.path.join(D, 'tests', 'by_category'))):
    counts[f] = check_file(os.path.join(D, 'tests', 'by_category', f), load_lists(G), f)
counts['hard'] = check_file(os.path.join(D, 'tests', 'hard', 'hard.json'), load_lists(G), 'hard')
# public lists must be untouched subsets
pl, fl = load_lists(os.path.join(D, 'lists', 'public')), load_lists(G)
for s in pl:
    orig = set(open(os.path.join(E, f'public_list_{s}.txt'), encoding='utf-8').read().strip().splitlines())
    if pl[s] != orig: err('public_list_changed', s)
    if not orig <= fl[s]: err('public_list_not_subset_of_full', s)
print('cases checked:', counts)
print('ERRORS:', dict(errors) if errors else 'none')
for k, v in examples.items():
    print(' ', k); [print('    ', e) for e in v]
