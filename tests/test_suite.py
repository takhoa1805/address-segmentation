"""Suite tests: run the generated test files on every list profile and assert the acceptance targets
from IMPLEMENTATION_PLAN.md section 6 (per field, per category) plus the timing and robustness targets."""
import json, os, sys
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from evaluate import load_lists, run  # noqa: E402

TARGETS = {
    'public_original': 100.0,
    **{c: 99.0 for c in ('clean', 'house_number', 'prefix_variants', 'no_prefix', 'separators', 'case', 'no_accent',
                         'encoding_tone', 'reorder', 'missing_parts', 'glued_words', 'ward_province_all_units',
                         'made_up_combo', 'no_separators')},
    **{c: 95.0 for c in ('typo_light', 'drop_first_letter', 'abbreviation', 'not_in_list', 'made_up_names')},
    **{c: 85.0 for c in ('typo_heavy', 'combo')},
}
FIELDS = ('street', 'ward', 'province')


@pytest.fixture(scope='module', params=['public', 'extended', 'full'])
def profile_result(request):
    p = request.param
    with open(os.path.join(ROOT, 'data', 'tests', p, 'test.json'), encoding='utf-8') as f:
        tests = json.load(f)
    return p, run(tests, load_lists(os.path.join(ROOT, 'data', 'lists', p)), quiet=True)


def test_targets_per_category(profile_result):
    p, res = profile_result
    bad = []
    for cat, (n, a, b, c, _) in res['per_cat'].items():
        tgt = TARGETS.get(cat)
        if tgt is None or n == 0:
            continue
        for name, v in zip(FIELDS, (a, b, c)):
            pct = v / n * 100
            if pct + 1e-9 < tgt:
                bad.append(f'{p}/{cat}/{name}: {pct:.2f}% < {tgt}%')
    assert not bad, bad


def test_timing_and_robustness(profile_result):
    p, res = profile_result
    assert res['exceptions'] == 0
    assert res['max_ms'] <= 30, f"{p}: max {res['max_ms']:.2f} ms"
    assert res['avg_ms'] <= 3, f"{p}: avg {res['avg_ms']:.3f} ms"


def test_simple_folders():
    """generated_test_data/ (all generated cases) and original_test_data/ (official public test)."""
    d = os.path.join(ROOT, 'generated_test_data')
    with open(os.path.join(d, 'generated.json'), encoding='utf-8') as f:
        res = run(json.load(f), load_lists(d), quiet=True)
    assert res['exceptions'] == 0 and res['score'] >= 9.9
    d = os.path.join(ROOT, 'original_test_data')
    with open(os.path.join(d, 'public.json'), encoding='utf-8') as f:
        res = run(json.load(f), load_lists(d), quiet=True)
    assert res['exceptions'] == 0 and res['score'] == 10.0
