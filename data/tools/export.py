"""Write the final data set into the exercise folder (notebook-compatible files + data/ folder)."""
import sys, os, json, collections, shutil
HERE = os.path.dirname(os.path.abspath(__file__))
E = sys.argv[1]
GEN = sys.argv[2]
db = json.load(open(os.path.join(HERE, '..', 'build', 'db.json'), encoding='utf-8'))
gen = json.load(open(os.path.join(GEN, 'generated.json'), encoding='utf-8'))
pub = json.load(open(os.path.join(E, 'public.json'), encoding='utf-8'))
D = os.path.join(E, 'data')

def dump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)

def write_list(lst, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lst) + '\n')

ORDER = ['clean', 'house_number', 'prefix_variants', 'no_prefix', 'separators', 'case', 'no_accent', 'encoding_tone', 'reorder',
         'missing_parts', 'typo_light', 'typo_heavy', 'abbreviation', 'glued_words', 'drop_first_letter', 'not_in_list', 'combo',
         'ward_province_all_units', 'made_up_combo', 'made_up_names', 'no_separators']
main, hard = collections.defaultdict(list), []
for cat in ORDER:
    for i, x in enumerate(gen[cat]):
        x = {'address': x['address'], 'result': {k: x['result'][k] for k in ('street', 'ward', 'province')}, 'meta': x['meta']}
        x['meta'] = {'id': f'{cat}-{i:05d}', **x['meta']}
        (main[cat] if x['meta']['level'] == 'unambiguous' else hard).append(x)
public_cases = [{'address': x['address'], 'result': x['result'],
                 'meta': {'id': f'public_original-{i:05d}', 'category': 'public_original', 'source': f'public#{i}', 'level': 'instructor', 'profile_min': 'public'}}
                for i, x in enumerate(pub)]

all_main = public_cases + [x for c in ORDER for x in main[c]]
# --- notebook-root files (full lists + all main tests)
# --- simple copy, laid out like original_test_data/ (address + result only, no public cases)
G = os.path.join(E, 'generated_test_data')
simple = lambda x: {'address': x['address'], 'result': x['result']}
dump([simple(x) for x in all_main if x['meta']['category'] != 'public_original'], os.path.join(G, 'generated.json'))
dump([simple(x) for x in hard], os.path.join(G, 'generated_hard.json'))
for slot in ('province', 'ward', 'street'):
    write_list(db['lists']['full'][slot], os.path.join(G, f'generated_list_{slot}.txt'))
# --- lists per profile
for prof in ('public', 'extended', 'full'):
    for slot in ('province', 'ward', 'street'):
        write_list(db['lists'][prof][slot], os.path.join(D, 'lists', prof, f'list_{slot}.txt'))
# --- tests per profile
rank = {'public': 0, 'extended': 1, 'full': 2}
for prof in ('public', 'extended', 'full'):
    sub = [x for x in all_main if rank[x['meta']['profile_min']] <= rank[prof]]
    dump(sub, os.path.join(D, 'tests', prof, 'test.json'))
# --- tests per category (full profile)
dump(public_cases, os.path.join(D, 'tests', 'by_category', '00_public_original.json'))
for i, c in enumerate(ORDER, 1):
    dump(main[c], os.path.join(D, 'tests', 'by_category', f'{i:02d}_{c}.json'))
dump(hard, os.path.join(D, 'tests', 'hard', 'hard.json'))
# --- database
units = db['units']
prov = collections.OrderedDict()
for u in sorted(units, key=lambda u: (u['province'], u['ward'])):
    p = prov.setdefault(u['province'], {'province': u['province'], 'type': u['province_type'], 'wards': []})
    p['wards'].append({'ward': u['ward'], 'type': u['ward_type']})
dump(list(prov.values()), os.path.join(D, 'db', 'admin_units_2025.json'))
sbw = collections.defaultdict(lambda: collections.defaultdict(list))
for t in db['triples']:
    if t['in_list']:
        sbw[t['province']][t['ward']].append(t['street'])
dump({p: {w: sorted(set(s)) for w, s in sorted(ws.items())} for p, ws in sorted(sbw.items())}, os.path.join(D, 'db', 'streets_by_ward.json'))
dump(db['heldout'], os.path.join(D, 'db', 'heldout_streets_not_in_list.json'))
dump(db['selected_wards'], os.path.join(D, 'db', 'street_db_wards.json'))
# --- generator sources for reproducibility
td = os.path.join(D, 'tools'); os.makedirs(td, exist_ok=True)
for f in ('common.py', 'geo.py', 'textutil.py', 'map_wards.py', 'select_wards.py', 'extract_osm.py', 'build_db.py', 'gen_tests.py', 'gen_no_separators.py', 'export.py', 'validate.py'):
    if os.path.exists(os.path.join(HERE, f)):
        shutil.copy(os.path.join(HERE, f), os.path.join(td, f))
stats = {
    'root_test_json': len(all_main), 'hard': len(hard),
    'by_category': {'public_original': len(public_cases), **{c: len(main[c]) for c in ORDER}},
    'hard_by_level': dict(collections.Counter(x['meta']['level'] for x in hard)),
    'profile_tests': {p: sum(1 for x in all_main if rank[x['meta']['profile_min']] <= rank[p]) for p in rank},
    'lists': {p: {s: len(db['lists'][p][s]) for s in ('province', 'ward', 'street')} for p in rank},
}
dump(stats, os.path.join(D, 'stats.json'))
print(json.dumps(stats, ensure_ascii=False, indent=1))
