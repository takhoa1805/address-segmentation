import json, re, unicodedata, os
DL = '/private/tmp/claude-501/-Users-takhoa--claude-spares-spare-9lSnRq/83e0edd0-d536-4b6f-89ce-f1e07d5839e4/scratchpad/dl'
GEO = DL + '/geo/geojson_11Mar2026'
def nfc(s): return unicodedata.normalize('NFC', s)
def slug(s):
    s = nfc(s).lower().replace('’', '').replace("'", '')
    s = ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn' or c == '̃' and False)
    s = unicodedata.normalize('NFC', s)
    return re.sub(r'[^0-9a-zđ]+', '_', s).strip('_')
def load_official():
    """GSO (sunshine) names are canonical; returns list of dicts."""
    out = []
    for p in json.load(open(DL + '/sunshine_nested.json', encoding='utf-8')):
        pn = re.sub(r'^(thành phố|tỉnh)\s+', '', nfc(p['name']), flags=re.I)
        for w in p['wards']:
            n = nfc(w['name'])
            for t in ('Đặc khu', 'Phường', 'Xã'):
                if n.lower().startswith(t.lower() + ' '):
                    out.append({'province': pn, 'province_type': p['division_type'], 'ward': n[len(t)+1:], 'ward_type': t.lower(), 'gso_code': w['code']})
                    break
            else:
                raise ValueError(n)
    return out
def ward_geo_index():
    """(province_slug_dir, ward_slug_with_type) -> path"""
    idx = {}
    for d in os.listdir(GEO):
        wd = os.path.join(GEO, d, 'wards')
        if not os.path.isdir(wd): continue
        for f in os.listdir(wd):
            m = re.match(r'\d+_(.+)\.geojson$', f)
            idx.setdefault((d, nfc(m.group(1))), []).append(os.path.join(wd, f))
    return idx
