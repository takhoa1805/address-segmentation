"""Add the `no_separators` category to an existing generated.json, without touching the other categories.

  python gen_no_separators.py <exercise dir> <gen dir>

Every comma, semicolon, dash and prefix dot is removed, so the parts run together with single spaces
("Số 12 Đường Lê Lợi Phường Bến Thành TP Hồ Chí Minh"). Prefix styles, house numbers, part order, missing parts,
case and accents vary on top. Each case passes the same ambiguity checker as every other category, here with the
whole address as one segment, so no reading may cross a boundary that the text no longer shows.
"""
import sys, os, json, random, itertools

E, GEN = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], E, GEN]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_tests as G

G.rng = random.Random(29112026)          # own seed: the existing categories are not regenerated
rng = G.rng
TARGET = 1500


def strip_dots(comps):
    for c in comps:
        c.prefix = c.prefix.replace('.', '').strip()
        c.lead = [x.replace('.', '') for x in c.lead]


def gen_no_separators(t):
    drop = ()
    if rng.random() < 0.2:
        drop = rng.choice([('street',), ('ward',), ('province',)])
    comps = [c for c in G.make_comps(t) if c.slot not in drop]
    style = rng.choices(['full', 'random', 'none'], weights=[35, 40, 25])[0]
    if style == 'full':
        G.set_full_prefixes(comps, t)
    elif style == 'random':
        G.set_random_prefixes(comps, t, p_glue=0.15)
    else:
        for c in comps:
            c.prefix = ''
    G.fix_street(comps, t, rng.random() < 0.5)
    ops = ['no_separators', f'prefixes_{style}'] + ([f'drop_{drop[0]}'] if drop else [])
    if rng.random() < 0.5:
        strip_dots(comps)
        ops.append('no_dots')
    if rng.random() < 0.3:
        perms = [p for p in itertools.permutations(range(len(comps))) if list(p) != sorted(p)]
        p = rng.choice(perms)
        comps = [comps[i] for i in p]
        ops.append('reorder')
    case = rng.choices([None, 'lower', 'upper'], weights=[70, 20, 10])[0]
    accents = rng.random() >= 0.15
    if case:
        ops.append(f'case_{case}')
    if not accents:
        ops.append('strip_all_accents')
    seps = [' '] * (len(comps) - 1)
    return G.finalize('no_separators', t, comps, seps, ops, case=case, accents=accents)


def main():
    path = os.path.join(GEN, 'generated.json')
    gen = json.load(open(path, encoding='utf-8'))
    base_pub = [t for t in G.TRIPLES if t['source'] != 'osm']
    base_osm = [t for t in G.TRIPLES if t['source'] == 'osm' and t['in_list'] and not t['street_numeric']]
    order = base_pub + base_osm
    rng.shuffle(order)
    order = [t for t in order if t['source'] != 'osm'] + [t for t in order if t['source'] == 'osm']
    existing = {x['address'] for cases in gen.values() for x in cases}
    out, seen, tries, rejected = [], set(), 0, 0
    while len(out) < TARGET and tries < TARGET * 12:
        t = order[tries % len(order)]
        tries += 1
        r = gen_no_separators(t)
        if r is None or r['address'] in seen or r['address'] in existing or any(ch in r['address'] for ch in ',;|'):
            rejected += 1
            continue
        seen.add(r['address'])
        out.append(r)
    gen['no_separators'] = out
    json.dump(gen, open(path, 'w', encoding='utf-8'), ensure_ascii=False)
    stats_path = os.path.join(GEN, 'gen_stats.json')
    stats = json.load(open(stats_path, encoding='utf-8'))
    stats['no_separators'] = {'kept': len(out), 'tries': tries, 'rejected': rejected}
    json.dump(stats, open(stats_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('no_separators', stats['no_separators'])


if __name__ == '__main__':
    main()
