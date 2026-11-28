"""Unit tests: normalization, prefixes, keys, decoder behaviour, time guard and never-raise."""
import os, sys, random, time, unicodedata
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'solution'))
from solution import Solution  # noqa: E402

P = ['Hồ Chí Minh', 'Hà Nội', 'Đà Nẵng', 'Lào Cai', 'Khánh Hòa', 'Cần Thơ', 'Ninh Bình', 'Gia Lai', 'Tây Ninh']
W = ['Bến Thành', 'Bồ Đề', 'Hồng Hà', 'Lào Cai', 'Hòa Cường', 'Phủ Lý', 'Phú Lý', 'Ninh Kiều', 'Nam Nha Trang',
     'Phố Hiến', 'Phú Thượng', 'Quy Nhơn', 'Quy Nhơn Tây', 'Tân Ninh', 'An Hải']
S = ['Lê Lợi', 'Hồng Hà', 'Nguyễn Thị Minh Khai', 'Trần Hưng Đạo', 'Trấn Hưng Đạo', 'Đại lộ Bình Dương', 'Số 8',
     '3 Tháng 2', 'Cách Mạng Tháng 8', 'Ngõ Hợp Nhất', 'Bạch Thái Bưởi', 'Ba Mươi Tháng Tư', 'Đoàn Hoàng Minh',
     'Quốc Lộ 4D', 'D3-5E', 'Lý Thái Tổ', 'Lê Thánh Tông']


@pytest.fixture(scope='module')
def sol():
    return Solution(P, W, S)


def r(sol, s):
    out = sol.process(s)
    return out['street'], out['ward'], out['province']


# ---------------------------------------------------------------- normalization
def test_tone_placement_and_nfd(sol):
    assert r(sol, 'Lê Lợi, Phường Hoà Cường, Đà Nẵng') == ('Lê Lợi', 'Hòa Cường', 'Đà Nẵng')
    nfd = unicodedata.normalize('NFD', 'Lê Lợi, Phường Hòa Cường, Đà Nẵng')
    assert r(sol, nfd) == ('Lê Lợi', 'Hòa Cường', 'Đà Nẵng')


def test_glued_prefixes(sol):
    assert r(sol, '12 Lê Lợi, PhườngHòa Cường, TPĐà Nẵng') == ('Lê Lợi', 'Hòa Cường', 'Đà Nẵng')
    assert r(sol, 'lê lợi, phườnghòa cường, thành phốđà nẵng') == ('Lê Lợi', 'Hòa Cường', 'Đà Nẵng')
    assert r(sol, 'PBồ Đề, TPHà Nội') == ('', 'Bồ Đề', 'Hà Nội')


def test_no_accent_upper_lower(sol):
    assert r(sol, 'LE LOI, P. BEN THANH, TP HO CHI MINH') == ('Lê Lợi', 'Bến Thành', 'Hồ Chí Minh')
    assert r(sol, 'le loi ben thanh ho chi minh') == ('Lê Lợi', 'Bến Thành', 'Hồ Chí Minh')


def test_dash_inside_and_as_separator(sol):
    assert r(sol, 'Đường D3-5E - Phường Bến Thành - TP Hồ Chí Minh') == ('D3-5E', 'Bến Thành', 'Hồ Chí Minh')


# ---------------------------------------------------------------- exact strings and shared names
def test_accent_exact_wins(sol):
    assert r(sol, '496 Trấn Hưng Đạo, P Ninh Kiều, Thành phố Cần Thơ')[0] == 'Trấn Hưng Đạo'
    assert r(sol, '496 Trần Hưng Đạo, P Ninh Kiều, Thành phố Cần Thơ')[0] == 'Trần Hưng Đạo'
    assert r(sol, 'Phường Phủ Lý, Tỉnh Ninh Bình')[1] == 'Phủ Lý'


def test_shared_names(sol):
    assert r(sol, 'Ngõ 573 Đường Hồng Hà, Phường Hồng Hà, Thành phố Hà Nội') == ('Hồng Hà', 'Hồng Hà', 'Hà Nội')
    assert r(sol, '6 Bạch Thái Bưởi, PLào Cai, T. Lào Cai') == ('Bạch Thái Bưởi', 'Lào Cai', 'Lào Cai')


def test_prefix_words_inside_names(sol):
    assert r(sol, 'Ngách 3 Ngõ Hợp Nhất, Phường Bến Thành, TP Hồ Chí Minh')[0] == 'Ngõ Hợp Nhất'
    assert r(sol, '461 Đại lộ Bình Dương, Bến Thành, TP Hồ Chí Minh')[0] == 'Đại lộ Bình Dương'
    assert r(sol, 'Đường số 8, Phường Bến Thành, TP Hồ Chí Minh')[0] == 'Số 8'
    assert r(sol, '107 Đường 3 Tháng 2, Phường Hòa Cường, Đà Nẵng')[0] == '3 Tháng 2'
    assert r(sol, 'P.Phố Hiến, Hà Nội')[1] == 'Phố Hiến'


def test_trailing_prefix_letter_not_abbreviation(sol):
    assert r(sol, 'Lê Lợi Phường Quy Nhơn T Gia Lai') == ('Lê Lợi', 'Quy Nhơn', 'Gia Lai')


# ---------------------------------------------------------------- abbreviations, typos, unknown names
def test_abbreviations(sol):
    assert r(sol, 'NTMK, P. Bến Thành, TP.HCM') == ('Nguyễn Thị Minh Khai', 'Bến Thành', 'Hồ Chí Minh')
    assert r(sol, 'N.T.M.Khai, Bến Thành, HCM')[0] == 'Nguyễn Thị Minh Khai'
    assert r(sol, 'Ng. Thị Minh Khai, Bến Thành, Tp HCM')[0] == 'Nguyễn Thị Minh Khai'
    assert r(sol, '12 CMT8, Bến Thành, TPHCM')[0] == 'Cách Mạng Tháng 8'
    assert r(sol, '107 Đường 3/2, Hòa Cường, Đà Nẵng')[0] == '3 Tháng 2'
    assert r(sol, 'QL4D, Phường Lào Cai, Lào Cai')[0] == 'Quốc Lộ 4D'


def test_typos(sol):
    assert r(sol, '259 oàn Hoàng Minh, Phường Bến Thành, TP Hồ Chí Minh')[0] == 'Đoàn Hoàng Minh'
    assert r(sol, 'Nguyễn Thị Minh Khia, Phường Bến Thành, TP Hồ Chí Minh')[0] == 'Nguyễn Thị Minh Khai'
    assert r(sol, 'Lê Lợi, Phường Ben Thahn, TP Hồ Chí Minh')[1] == 'Bến Thành'


def test_not_in_list_is_empty(sol):
    assert r(sol, '12 Đường Kiều Tạo Nghĩa, Phường Bến Thành, TP Hồ Chí Minh') == ('', 'Bến Thành', 'Hồ Chí Minh')
    assert r(sol, 'Phường Lăng Liêm Nguyệt, Tỉnh Thịnh Châu Kim') == ('', '', '')


def test_missing_parts_and_made_up_combo(sol):
    assert r(sol, 'Đường Lê Lợi, Hà Nội') == ('Lê Lợi', '', 'Hà Nội')
    assert r(sol, 'Phường Bến Thành, Tỉnh Gia Lai') == ('', 'Bến Thành', 'Gia Lai')     # made up: follow the text


def test_reorder(sol):
    assert r(sol, 'TP Hồ Chí Minh, P. Bến Thành, 12 Lê Lợi') == ('Lê Lợi', 'Bến Thành', 'Hồ Chí Minh')


# ---------------------------------------------------------------- robustness and time
def test_never_raises(sol):
    rnd = random.Random(1)
    alphabet = 'aăâbcdđeêghiklmnoôơpqrstuưvxyÀÁẢÃẠàáảãạđĐ0123456789 ,.;/-|()\n\t' + ''.join(chr(c) for c in range(0x2000, 0x2050))
    samples = ['', ' ', ',,,', '\x00', '-' * 500, 'P.' * 300, 'a' * 10000, '🙂 Phường 🙂', None, 123, b'bytes']
    samples += [''.join(rnd.choice(alphabet) for _ in range(rnd.randint(1, 400))) for _ in range(300)]
    for s in samples:
        out = sol.process(s)
        assert set(out) == {'province', 'ward', 'street'}
        assert all(isinstance(v, str) for v in out.values())
        assert all(v == '' or v in P + W + S for v in out.values())


def test_odd_lists():
    s = Solution(['', '  Hà Nội  ', 'Hà Nội', unicodedata.normalize('NFD', 'Đà Nẵng'), None],
                 ['Bồ Đề', 'Bồ Đề', '\n'], [])
    out = s.process('Phường Bồ Đề, TP Hà Nội')
    assert out == {'province': 'Hà Nội', 'ward': 'Bồ Đề', 'street': ''}
    assert Solution([], [], []).process('Lê Lợi') == {'province': '', 'ward': '', 'street': ''}


def test_returns_new_dict(sol):
    a = sol.process('Lê Lợi, Bến Thành, Hồ Chí Minh')
    a['x'] = 1
    assert 'x' not in sol.process('Lê Lợi, Bến Thành, Hồ Chí Minh')


def test_deadline_with_huge_list():
    rnd = random.Random(7)
    syl = ['an', 'bình', 'cường', 'đông', 'giang', 'hòa', 'khánh', 'lâm', 'minh', 'nam', 'phú', 'quang', 'sơn', 'tân',
           'thành', 'trung', 'văn', 'vĩnh', 'xuân', 'yên', 'nguyễn', 'trần', 'lê', 'phạm', 'hoàng']
    streets = list({' '.join(rnd.choice(syl).capitalize() for _ in range(rnd.randint(2, 4))) for _ in range(60000)})[:50000]
    s = Solution(P, W, streets)
    worst = 0.0
    for k in range(300):
        q = ' '.join(rnd.choice(syl) for _ in range(rnd.randint(3, 12))) + ', P. Bến Thành, TP HCM'
        t0 = time.perf_counter()
        s.process(q)
        worst = max(worst, time.perf_counter() - t0)
    assert worst < 0.1, worst
