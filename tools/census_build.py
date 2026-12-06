"""Rebuild Doorstep's neighborhood data from the newest US Census ACS 5-year release. No API key needed.

Writes (next to this script's repo root):
  bg/<state FIPS>.json  one row per block group with 50+ occupied homes:
                        [lat, lng, occupied homes, owner-occupied homes, median year built|null, median home value|null]
  bg-jax.json           the rows within 200 miles of JTB & Philips Hwy (the app's JAX center)
  bg/meta.json          {"year": 2024, "label": "2020–2024", "built": "<UTC date>", "rows": N, "jaxRows": N}
bg/index.json (state bounding boxes) is kept as it is.

Usage:  python tools/census_build.py [year]          (no year = the newest ACS 5-year release published; replaces the files above)
        python tools/census_build.py --stage [year]  (builds into census/<year>/ and lists it in census.json as "available":
                                                      the app then asks the user once whether to switch to it; nothing changes until they say yes)
        python tools/census_build.py --check         (print the newest published year and the years the app has, change nothing)

Sources (free, keyless):
  www2.census.gov  ACS 5-year table-based summary files: B25003 (tenure), B25035 (median year built), B25077 (median value)
  tigerweb.geo.census.gov  block group interior points
Nothing is replaced unless every state's row count stays within 20% of before (and the JAX file within 15%/20%).
"""
import json, math, os, sys, time, datetime, urllib.request, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JAX = (30.2442, -81.6002)
UA = {"User-Agent": "doorstep-census-build/2.0"}
SF = "https://www2.census.gov/programs-surveys/acs/summary_file/{y}/table-based-SF/data/5YRData/acsdt5y{y}-{t}.dat"

def get(url, tries=4, method="GET"):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA, method=method), timeout=180) as r:
                return r.read().decode("utf-8") if method == "GET" else r.status
        except Exception:
            if i == tries - 1: raise
            time.sleep(3 * (i + 1))

def published(y):
    try: return get(SF.format(y=y, t="b25003"), tries=1, method="HEAD") == 200
    except Exception: return False

def newest_year():
    this = datetime.date.today().year
    for y in range(this, this - 6, -1):
        if published(y): return y
    raise SystemExit("No ACS 5-year release found")

def num(v):
    try:
        x = int(float(v))
    except (TypeError, ValueError):
        return None
    return None if x < 0 else x          # negative codes = not available

def table(year, t, cols):
    """block group GEOID (12 digits) -> [values of the given estimate columns]"""
    lines = get(SF.format(y=year, t=t)).splitlines()
    head = lines[0].split("|"); ix = [head.index(c) for c in cols]
    out = {}
    for l in lines[1:]:
        if not l.startswith("1500000US"): continue          # summary level 150 = block group
        f = l.split("|"); out[f[0][9:]] = [num(f[i]) for i in ix]
    return out

_layer = {}
def bg_layer(year):
    if year in _layer: return _layer[year]
    for svc in (f"tigerWMS_ACS{year}", f"tigerWMS_ACS{year-1}", "tigerWMS_Current"):
        try:
            j = json.loads(get(f"https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/{svc}/MapServer?f=json", tries=2))
        except Exception:
            continue
        for l in j.get("layers", []):
            if l.get("name", "").strip().lower() == "census block groups":
                _layer[year] = (svc, l["id"]); return _layer[year]
    raise SystemExit("TIGERweb block group layer not found")

def points_state(year, st):
    svc, lid = bg_layer(year)
    pts, off = {}, 0
    while True:
        q = urllib.parse.urlencode({"where": f"STATE='{st}'", "outFields": "GEOID,INTPTLAT,INTPTLON", "returnGeometry": "false",
                                    "f": "json", "resultOffset": off, "resultRecordCount": 5000, "orderByFields": "GEOID"})
        j = json.loads(get(f"https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/{svc}/MapServer/{lid}/query?{q}"))
        feats = j.get("features", [])
        for f in feats:
            a = f["attributes"]; pts[a["GEOID"]] = (float(a["INTPTLAT"]), float(a["INTPTLON"]))
        if not feats or not j.get("exceededTransferLimit") and len(feats) < 5000: break
        off += len(feats)
    return pts

def miles(a, b, c, d):
    p1, p2 = math.radians(a), math.radians(c); dp, dl = p2 - p1, math.radians(d - b)
    h = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2 * 3958.8 * math.asin(math.sqrt(h))

def census_index():
    p = os.path.join(ROOT, "census.json")
    return json.load(open(p)) if os.path.exists(p) else {"default": None, "available": []}

def main():
    meta_path = os.path.join(ROOT, "bg", "meta.json")
    have = json.load(open(meta_path)) if os.path.exists(meta_path) else {"year": None}
    idx = census_index()
    known = [have.get("year")] + [a["year"] for a in idx.get("available", [])]
    if "--check" in sys.argv:
        n = newest_year(); print(json.dumps({"newest": n, "have": known, "new": n > max([k for k in known if k] or [0])})); return
    year = int(next((a for a in sys.argv[1:] if a.isdigit()), 0)) or newest_year()
    stage = "--stage" in sys.argv
    out_dir = os.path.join(ROOT, "census", str(year)) if stage else ROOT
    os.makedirs(os.path.join(out_dir, "bg"), exist_ok=True)
    print("ACS 5-year", year, "(staged)" if stage else "", flush=True)
    own, built, value = table(year, "b25003", ["B25003_E001", "B25003_E002"]), table(year, "b25035", ["B25035_E001"]), table(year, "b25077", ["B25077_E001"])
    states = sorted(json.load(open(os.path.join(ROOT, "bg", "index.json"))).keys())
    jax, total = [], 0
    for st in states:
        pts = points_state(year, st)
        rows = []
        for g, (occ, ow) in own.items():
            if not g.startswith(st) or occ is None or occ < 50 or ow is None or g not in pts: continue
            lat, lng = pts[g]
            rows.append([round(lat, 4), round(lng, 4), occ, ow, (built.get(g) or [None])[0], (value.get(g) or [None])[0]])
        rows.sort()
        old = os.path.join(ROOT, "bg", f"{st}.json")
        before = len(json.load(open(old))) if os.path.exists(old) else 0
        new = os.path.join(out_dir, "bg", f"{st}.json")
        if before and not (0.8 * before <= len(rows) <= 1.25 * before):
            raise SystemExit(f"state {st}: {len(rows)} rows vs {before} before. Stopping, nothing replaced.")
        total += len(rows)
        json.dump(rows, open(new + ".new", "w"), separators=(",", ":"))
        jax += [r for r in rows if miles(JAX[0], JAX[1], r[0], r[1]) <= 200]
        print(st, before, "->", len(rows), flush=True)
    jax.sort()
    old_jax = len(json.load(open(os.path.join(ROOT, "bg-jax.json"))))
    if not (0.85 * old_jax <= len(jax) <= 1.2 * old_jax):
        raise SystemExit(f"bg-jax: {len(jax)} rows vs {old_jax} before. Stopping, nothing replaced.")
    for st in states:                                   # all good: swap the new files in
        p = os.path.join(out_dir, "bg", f"{st}.json"); os.replace(p + ".new", p)
    json.dump(jax, open(os.path.join(out_dir, "bg-jax.json"), "w"), separators=(",", ":"))
    meta = {"year": year, "label": f"{year-4}–{year}", "built": datetime.date.today().isoformat(), "rows": total, "jaxRows": len(jax)}
    json.dump(meta, open(os.path.join(out_dir, "bg", "meta.json"), "w"), ensure_ascii=False)
    if stage:
        idx["available"] = [a for a in idx.get("available", []) if a["year"] != year] + [dict(meta, path=f"census/{year}/")]
    else:
        idx["default"] = meta
    json.dump(idx, open(os.path.join(ROOT, "census.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({"year": year, "states": len(states), "rows": total, "jaxRows": len(jax), "jaxBefore": old_jax}))

if __name__ == "__main__":
    main()
