"""Assign named OSM highways to the selected wards by point-in-polygon on way nodes."""
import sys, os, json, collections, time
sys.path.insert(0, os.path.dirname(__file__))
import osmium
from common import DL
from geo import load_poly
SKIP = {'proposed', 'construction', 'abandoned', 'razed', 'platform', 'bus_stop', 'elevator', 'disused', 'corridor', 'steps'}
sel = json.load(open(DL + '/selected_wards.json'))
polys = []
for x in sel:
    polys.append((x, load_poly(x['geo'])))
CELL = 0.05
grid = collections.defaultdict(list)
for i, (x, p) in enumerate(polys):
    s, w, n, e = p.bbox()
    for gx in range(int(w // CELL), int(e // CELL) + 1):
        for gy in range(int(s // CELL), int(n // CELL) + 1):
            grid[(gx, gy)].append(i)
out = []
class H(osmium.SimpleHandler):
    def way(self, wy):
        t = wy.tags
        hw = t.get('highway'); nm = t.get('name')
        if not hw or not nm or hw in SKIP: return
        pts = []
        for nd in wy.nodes:
            if nd.location.valid(): pts.append((nd.location.lon, nd.location.lat))
        if not pts: return
        cand = set()
        for (x, y) in pts:
            cand.update(grid.get((int(x // CELL), int(y // CELL)), ()))
        for i in cand:
            p = polys[i][1]
            k = sum(1 for (x, y) in pts if p.contains(x, y))
            if k:
                w = polys[i][0]
                out.append({'way': wy.id, 'name': nm, 'name_vi': t.get('name:vi'), 'highway': hw, 'province': w['province'], 'ward': w['ward'], 'n_in': k, 'n': len(pts)})
t0 = time.time()
H().apply_file(DL + '/pbf/vietnam.osm.pbf', locations=True, idx='flex_mem')
print('records', len(out), 'time', round(time.time() - t0))
json.dump(out, open(DL + '/osm_ways_in_selected_wards.json', 'w'), ensure_ascii=False)
