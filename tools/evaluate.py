"""Local scorer. Mirrors the notebook scoring cell (correct / (3N) * 10) and adds per-category, per-field and timing reports.

Examples:
  .venv/bin/python tools/evaluate.py                       # generated_test_data/ (all generated cases, full lists)
  .venv/bin/python tools/evaluate.py --public              # original_test_data/ (the 200 official public cases)
  .venv/bin/python tools/evaluate.py --profile extended
  .venv/bin/python tools/evaluate.py --by-category          # every data/tests/by_category file with the root lists
  .venv/bin/python tools/evaluate.py --category typo_light --fail-dump /tmp/f.jsonl
"""
import argparse, json, os, sys, time, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'solution'))
from solution import Solution  # noqa: E402


def load_lists(d):
    """Read list_<k>.txt, or <prefix>_list_<k>.txt (public_list_*, generated_list_*) from folder d."""
    out = {}
    for k in ('province', 'ward', 'street'):
        names = [f for f in os.listdir(d) if f == f'list_{k}.txt' or f.endswith(f'_list_{k}.txt')]
        if len(names) != 1:
            raise SystemExit(f'{d}: expected exactly one list_{k}.txt file, found {names}')
        with open(os.path.join(d, names[0]), encoding='utf-8') as f:
            out[k] = f.read().strip().splitlines()
    return out


def run(tests, lists, category=None, limit=None, fail_dump=None, quiet=False, solution=None):
    if category:
        tests = [t for t in tests if t.get('meta', {}).get('category') == category]
    if limit:
        tests = tests[:limit]
    t0 = time.perf_counter()
    sol = solution or Solution(list_province=lists['province'], list_ward=lists['ward'], list_street=lists['street'])
    init_s = time.perf_counter() - t0
    timer, correct = [], 0
    per_cat = collections.defaultdict(lambda: [0, 0, 0, 0, 0])   # n, street, ward, province, all3
    fails, exceptions = [], 0
    for t in tests:
        ans = t['result']
        try:
            st = time.perf_counter_ns()
            res = sol.process(t['address'])
            fi = time.perf_counter_ns()
        except Exception as e:  # the notebook would count 0 for this case
            exceptions += 1
            res, fi, st = {'province': 'EXC', 'ward': 'EXC', 'street': 'EXC'}, 0, 0
        timer.append(fi - st)
        ok = [int(ans[k] == res.get(k)) for k in ('street', 'ward', 'province')]
        correct += sum(ok)
        c = per_cat[t.get('meta', {}).get('category', 'uncategorized')]
        c[0] += 1; c[1] += ok[0]; c[2] += ok[1]; c[3] += ok[2]; c[4] += int(all(ok))
        if not all(ok):
            fails.append((t, res, timer[-1]))
    n = len(tests)
    score = round(correct / (3 * n) * 10, 2) if n else 0
    mx = max(timer) / 1e9 if timer else 0
    avg = sum(timer) / len(timer) / 1e9 if timer else 0
    p99 = sorted(timer)[int(0.99 * (len(timer) - 1))] / 1e9 if timer else 0
    if not quiet:
        print(f'cases={n} correct={correct}/{3 * n} score/10={score}  init={init_s:.2f}s  '
              f'max={mx * 1000:.2f}ms avg={avg * 1000:.3f}ms p99={p99 * 1000:.2f}ms  exceptions={exceptions}')
        print(f"{'category':26s} {'n':>6s} {'street':>7s} {'ward':>7s} {'prov':>7s} {'all3':>7s}")
        for cat, (k, a, b, c_, d) in sorted(per_cat.items()):
            print(f'{cat:26s} {k:6d} {a / k * 100:7.2f} {b / k * 100:7.2f} {c_ / k * 100:7.2f} {d / k * 100:7.2f}')
    if fail_dump:
        with open(fail_dump, 'w', encoding='utf-8') as f:
            for t, res, ns in fails:
                rec = {'address': t['address'], 'expected': t['result'], 'got': res, 'ms': round(ns / 1e6, 3), 'meta': t.get('meta')}
                if hasattr(sol, 'debug'):
                    try:
                        rec['debug'] = sol.debug(t['address'])
                    except Exception as e:
                        rec['debug'] = repr(e)
                f.write(json.dumps(rec, ensure_ascii=False) + '\n')
    return {'n': n, 'score': score, 'max_ms': mx * 1000, 'avg_ms': avg * 1000, 'p99_ms': p99 * 1000, 'exceptions': exceptions,
            'per_cat': {k: v[:] for k, v in per_cat.items()}, 'fails': fails, 'solution': sol}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tests'); ap.add_argument('--lists')
    ap.add_argument('--profile', choices=['public', 'extended', 'full'])
    ap.add_argument('--category'); ap.add_argument('--limit', type=int); ap.add_argument('--fail-dump')
    ap.add_argument('--by-category', action='store_true')
    ap.add_argument('--hard', action='store_true', help='run generated_test_data/generated_hard.json')
    ap.add_argument('--public', action='store_true', help='run original_test_data/public.json with its lists')
    a = ap.parse_args()
    if a.profile:
        tests_p = os.path.join(ROOT, 'data', 'tests', a.profile, 'test.json')
        lists_d = os.path.join(ROOT, 'data', 'lists', a.profile)
    else:
        lists_d = os.path.join(ROOT, 'generated_test_data')
        tests_p = os.path.join(lists_d, 'generated.json')
    if a.hard:
        lists_d = os.path.join(ROOT, 'generated_test_data')
        tests_p = os.path.join(lists_d, 'generated_hard.json')
    if a.public:
        lists_d = os.path.join(ROOT, 'original_test_data')
        tests_p = os.path.join(lists_d, 'public.json')
    tests_p = a.tests or tests_p
    lists_d = a.lists or lists_d
    lists = load_lists(lists_d)
    if a.by_category:
        d = os.path.join(ROOT, 'data', 'tests', 'by_category')
        tests = []
        for f in sorted(os.listdir(d)):
            with open(os.path.join(d, f), encoding='utf-8') as fh:
                tests += json.load(fh)
    else:
        with open(tests_p, encoding='utf-8') as fh:
            tests = json.load(fh)
    run(tests, lists, a.category, a.limit, a.fail_dump)


if __name__ == '__main__':
    main()
