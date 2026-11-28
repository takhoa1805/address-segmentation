import json, math
class Poly:
    """Point-in-multipolygon with latitude-band edge buckets. coords: GeoJSON MultiPolygon/Polygon (lon,lat)."""
    NB = 256
    def __init__(self, geom):
        polys = geom['coordinates'] if geom['type'] == 'MultiPolygon' else [geom['coordinates']]
        edges = []
        xs, ys = [], []
        for poly in polys:
            for ring in poly:
                for i in range(len(ring) - 1):
                    (x1, y1), (x2, y2) = ring[i][:2], ring[i+1][:2]
                    if y1 != y2: edges.append((x1, y1, x2, y2))
                    xs.append(x1); ys.append(y1)
        self.minx, self.maxx, self.miny, self.maxy = min(xs), max(xs), min(ys), max(ys)
        self.h = (self.maxy - self.miny) / self.NB or 1e-9
        self.b = [[] for _ in range(self.NB)]
        for e in edges:
            lo, hi = min(e[1], e[3]), max(e[1], e[3])
            for k in range(self._band(lo), self._band(hi) + 1): self.b[k].append(e)
    def _band(self, y):
        return min(self.NB - 1, max(0, int((y - self.miny) / self.h)))
    def bbox(self): return (self.miny, self.minx, self.maxy, self.maxx)
    def contains(self, x, y):
        if not (self.minx <= x <= self.maxx and self.miny <= y <= self.maxy): return False
        inside = False
        for x1, y1, x2, y2 in self.b[self._band(y)]:
            if (y1 > y) != (y2 > y):
                if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1): inside = not inside
        return inside
def load_poly(path):
    return Poly(json.load(open(path))['features'][0]['geometry'])
