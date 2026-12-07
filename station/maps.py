"""Maps: an offline map of the operator's area for QGIS, maps received over VARA shown in QGIS by themselves, and the
place finder Einstein uses to answer "where" with a map (owner 2026-12-06: "when one computer asks for information
with GPS coordinates I would [like] that information to be sent in a way that it can be installed (automatically if
possible) and presented in QGIS on the asking computer").

Why it is built this way (docs/MAPS.md has the whole design):

* WHAT WENT WRONG BEFORE. Asked where a county's closed roads are, the assistant had no way to find them: it guessed
  centres to two decimals (about a kilometre; one of them in the next valley), and could not send a file a map program
  reads. Guessed coordinates on an emergency frequency are worse than none. So coordinates now come only from a map:
  the station's own offline OpenStreetMap extract (named roads, tracks and trails, towns, facilities, peaks), or from
  the person who asked. Anything else is marked "approximate" in the file, and the map shows it differently.
* ONE FORMAT ON THE AIR: GeoJSON (RFC 7946). Plain text (Part 97: no encoding to obscure), small once simplified, and
  every GIS reads it, QGIS included; a station without HAM Sidekick can still open it. Received GPX and KML files (from
  a GPS, Google Earth, CalTopo, another operator) are treated as maps too. Coordinates are WGS 84, 5 decimals (~1 m).
* OFFLINE FIRST. The area map is built once while there is internet (Settings -> Maps -> Build), then never needs it:
  OpenStreetMap from Geofabrik's state extracts (ODbL: "(c) OpenStreetMap contributors" is shown on the map) and the US
  Census county boundaries (public domain), cut to the chosen counties with the GDAL that ships inside QGIS. No tile
  server is scraped (OpenStreetMap's tile policy forbids bulk downloads, and tiles would not work for finding a road).
* QGIS SHOWS IT BY ITSELF. A small QGIS plugin (station/qgis_plugin/hamsidekick, copied into the QGIS profile and
  switched on by the station) watches data/maps: a received map is added to the open map, styled, labelled and zoomed
  to, with a message bar line saying who sent it. When QGIS is not running and "Open QGIS by itself" is on, the station
  starts it (on this PC's screen only: the station runs in the desktop session). The station asks the plugin through
  a small request file (data/maps/request.json), so nothing listens on a port.
* NOTHING HERE TRANSMITS. Maps go out only as the files of a VARA link the operator, or the assistant under its own
  rules, already sends (docs/PART97.md).
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path

CENSUS_URL = "https://www2.census.gov/geo/tiger/GENZ2025/shp/cb_2025_us_county_500k.zip"
CENSUS_LAYER = "cb_2025_us_county_500k"
GEOFABRIK_INDEX = "https://download.geofabrik.de/index-v1-nogeom.json"
UA = "HAM-Sidekick-Station (offline area map)"
PBF_FRESH_DAYS = 30                  # an extract downloaded this recently is used again for a rebuild
MARGIN_DEG = 0.05                    # around the counties (~5 km), so a road crossing the line is whole near it
MAP_EXT = (".geojson", ".gpx", ".kml")
WINDOWS = os.name == "nt"     # QGIS's profile and add-on are set up on the station's Windows PC
MAX_COUNTIES = 40
# Terrain (owner 2026-12-06: "a higher quality map with some terrain relief"): USGS 3D Elevation Program, 1 arc-second
# (about 30 m), one GeoTIFF per 1 x 1 degree square named by its north-west corner; public domain.
DEM_URL = "https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/{t}/USGS_1_{t}.tif"
DEM_FRESH_DAYS = 365
DEM_RES_M = 40            # Web Mercator metres: about 30 m on the ground at 40-45 degrees north
CONTOUR_FT = 200          # every 200 ft; every 1000 ft is an index contour (drawn heavier, labelled)
CONTOUR_RES_M = 80        # contours come from a coarser DEM: smooth lines, a GeoPackage of tens of MB, not hundreds
# A quiet hypsometric tint (metres): valley floors pale green, benches tan, high ground brown, summits near white.
TINT = """nv 255 255 255 0
-100 214 232 200
1200 214 232 200
1500 224 232 196
1800 236 226 192
2200 224 206 172
2600 206 186 160
3000 222 216 208
4500 248 248 246
"""
AUTO_RETRY_S = 6 * 3600       # an automatic build that failed (no internet) is tried again after this
MAX_MAP_BYTES = 2 * 1024 * 1024      # a received map larger than this is not shown (VARA sends far less)
KEEP_RECEIVED = 200
PLUGIN = "hamsidekick"
SEND_BUDGET = 16 * 1024              # a map Einstein makes is simplified until it is no larger than this
ATTRIBUTION = "Map data (c) OpenStreetMap contributors (ODbL); county lines US Census Bureau; elevation USGS 3DEP"

STATES = {"AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
          "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
          "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
          "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts",
          "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
          "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico",
          "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
          "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
          "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
          "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "PR": "Puerto Rico"}
_BY_NAME = {v.lower(): k for k, v in STATES.items()}

# What the offline map keeps, as SQL over GDAL's OpenStreetMap layers (points / lines / multipolygons in a GeoPackage).
# Footways, steps and the like are left out (a town's sidewalks would double the file); tracks and trails stay: in the
# mountains they are the roads.
_NOT_ROADS = ("footway", "steps", "corridor", "elevator", "platform", "proposed", "construction", "crossing",
              "bus_stop", "services", "rest_area", "sidewalk", "pedestrian", "cycleway", "via_ferrata")
_POI_AMENITY = ("hospital", "clinic", "doctors", "fire_station", "police", "school", "college", "university",
                "townhall", "community_centre", "place_of_worship", "pharmacy", "fuel", "shelter", "ranger_station",
                "library", "post_office", "courthouse")
_POI_KIND = """CASE
  WHEN {a} IN ('hospital','clinic','doctors') THEN 'medical'
  WHEN {a} IN ('fire_station') THEN 'fire'
  WHEN {a} IN ('police','courthouse','ranger_station') THEN 'police'
  WHEN {a} IN ('school','college','university') THEN 'school'
  WHEN {a} IN ('place_of_worship') THEN 'worship'
  WHEN {a} IN ('townhall','community_centre','library','post_office') THEN 'civic'
  WHEN {a} IN ('pharmacy') THEN 'medical'
  WHEN {a} IN ('fuel') THEN 'fuel'
  WHEN {a} IN ('shelter') THEN 'shelter'
  ELSE 'other' END"""
_HS = "hstore_get_value(other_tags,'{k}')"
LAYERS = {
    "roads": ("lines", "SELECT osm_id, name, highway, " + _HS.format(k="ref") + " AS ref, "
              + _HS.format(k="surface") + " AS surface, " + _HS.format(k="access") + " AS access, geom FROM lines "
              "WHERE highway IS NOT NULL AND highway NOT IN (" + ",".join(f"'{h}'" for h in _NOT_ROADS) + ")"),
    "rail": ("lines", "SELECT osm_id, name, railway, geom FROM lines WHERE railway IN ('rail','light_rail','narrow_gauge')"),
    "waterways": ("lines", "SELECT osm_id, name, waterway, geom FROM lines "
                  "WHERE waterway IN ('river','stream','canal','drain','ditch')"),
    "water": ("multipolygons", "SELECT coalesce('r' || osm_id, 'w' || osm_way_id) AS osm_id, name, geom FROM multipolygons WHERE \"natural\"='water' "
              "OR landuse IN ('reservoir','basin') OR " + _HS.format(k="water") + " IS NOT NULL"),
    "places": ("points", "SELECT osm_id, name, place, " + _HS.format(k="population") + " AS population, geom FROM points "
               "WHERE name IS NOT NULL AND place IN ('city','town','village','hamlet','suburb','locality','neighbourhood')"),
    "poi": ("points", "SELECT osm_id, name, " + _POI_KIND.format(a=_HS.format(k="amenity")) + " AS kind, "
            + _HS.format(k="amenity") + " AS amenity, geom FROM points WHERE " + _HS.format(k="amenity") + " IN ("
            + ",".join(f"'{a}'" for a in _POI_AMENITY) + ")"),
    "poi_areas": ("multipolygons", "SELECT coalesce('r' || osm_id, 'w' || osm_way_id) AS osm_id, name, " + _POI_KIND.format(a="amenity") + " AS kind, "
                  "amenity, ST_PointOnSurface(geom) AS geom FROM multipolygons WHERE amenity IN ("
                  + ",".join(f"'{a}'" for a in _POI_AMENITY) + ")"),
    "aviation": ("points", "SELECT osm_id, name, " + _HS.format(k="aeroway") + " AS aeroway, geom FROM points WHERE "
                 + _HS.format(k="aeroway") + " IN ('aerodrome','helipad','heliport','airstrip')"),
    "aviation_areas": ("multipolygons", "SELECT coalesce('r' || osm_id, 'w' || osm_way_id) AS osm_id, name, aeroway, ST_PointOnSurface(geom) AS geom "
                       "FROM multipolygons WHERE aeroway IN ('aerodrome','helipad','heliport','airstrip')"),
    "towers": ("points", "SELECT osm_id, name, man_made, " + _HS.format(k="tower:type") + " AS tower_type, geom FROM "
               "points WHERE man_made IN ('mast','tower','communications_tower') AND (" + _HS.format(k="tower:type")
               + " IN ('communication','radio','telecommunication') OR man_made IN ('mast','communications_tower'))"),
    "peaks": ("points", "SELECT osm_id, name, " + _HS.format(k="ele") + " AS ele, geom FROM points WHERE "
              + _HS.format(k="natural") + " = 'peak' AND name IS NOT NULL"),
    "trailheads": ("points", "SELECT osm_id, name, highway, geom FROM points WHERE highway='trailhead'"),
    "gates": ("points", "SELECT osm_id, name, barrier, geom FROM points WHERE barrier IN ('gate','lift_gate','swing_gate')"),
}
# poi_areas / aviation_areas are merged into poi / aviation once built (a building and its node are one place)
MERGE = {"poi_areas": "poi", "aviation_areas": "aviation"}
GEOM = {"roads": "LINESTRING", "rail": "LINESTRING", "waterways": "LINESTRING", "water": "MULTIPOLYGON"}   # else POINT


# ----------------------------------------------------------------------------------------------- the area (counties)
def parse_counties(text) -> list[tuple[str, str]]:
    """"Sangamon, IL" / "Menard County, Illinois" / "Christian IL", one per line (or ';'), into (name, state code).
    Raises ValueError naming the line it cannot read."""
    lines = text if isinstance(text, (list, tuple)) else re.split(r"[\n;]+", str(text or ""))
    out = []
    for raw in lines:
        s = " ".join(str(raw).split()).strip(" ,")
        if not s:
            continue
        name = st = None
        if "," in s:                                       # "Menard County, Illinois"
            name, _, tail = s.rpartition(",")
            tail = tail.strip(" .")
            st = tail.upper() if tail.upper() in STATES else _BY_NAME.get(tail.lower())
        else:                                              # "menard il", "Dona Ana New Mexico"
            words = s.split()
            for n in (1, 2, 3):
                if len(words) > n:
                    tail = " ".join(words[-n:]).strip(" .")
                    code = tail.upper() if n == 1 and tail.upper() in STATES else _BY_NAME.get(tail.lower())
                    if code:
                        name, st = " ".join(words[:-n]), code
                        break
        if not name or not st:
            raise ValueError(f"{s!r}: write a county and its state, e.g. 'Sangamon, IL'")
        name = re.sub(r"\s+(county|parish|borough|census area|municipio)$", "", name.strip(" ,"), flags=re.I).strip()
        if not name:
            raise ValueError(f"{s!r}: which county?")
        key = (name.title() if name.islower() or name.isupper() else name, st)
        if key not in out:
            out.append(key)
    return out


def grid_bounds(grid: str) -> list[float] | None:
    """A Maidenhead square's [west, south, east, north]: 4 characters = 2 x 1 degrees, 6 = 5 x 2.5 minutes."""
    g = str(grid or "").strip()
    if not re.fullmatch(r"[A-Ra-r]{2}\d{2}([A-Xa-x]{2})?", g):
        return None
    g = g[:2].upper() + g[2:4] + g[4:].lower()
    w = (ord(g[0]) - 65) * 20 - 180 + int(g[2]) * 2
    s_ = (ord(g[1]) - 65) * 10 - 90 + int(g[3])
    if len(g) == 6:
        w += (ord(g[4]) - 97) * (2 / 24)
        s_ += (ord(g[5]) - 97) * (1 / 24)
        return [round(w, 6), round(s_, 6), round(w + 2 / 24, 6), round(s_ + 1 / 24, 6)]
    return [w, s_, w + 2, s_ + 1]


def merge_counties(*lists) -> list[tuple[str, str]]:
    out = []
    for cs in lists:
        for c in cs or []:
            c = tuple(c)
            if c not in out:
                out.append(c)
    return out


def dem_tiles(bb) -> list[str]:
    """The 3DEP 1 arc-second squares covering bbox [w, s, e, n], named by their north-west corner (n42w112 covers
    41-42 N, 112-111 W). US only: east of 0 / south of 0 gets none."""
    import math
    w, s_, e, n = bb
    out = []
    for top in range(math.floor(s_) + 1, math.ceil(n) + 1):
        for left in range(math.floor(w), math.ceil(e)):
            if top > 0 and left < 0:
                out.append(f"n{top:02d}w{-left:03d}")
    return out


def county_text(cs) -> str:
    return "\n".join(f"{n}, {s}" for n, s in cs)


def county_where(cs) -> str:
    """The SQL filter for the Census file (NAME / STUSPS), quotes doubled."""
    q = lambda x: "'" + str(x).replace("'", "''") + "'"
    return " OR ".join(f"(NAME={q(n)} AND STUSPS={q(s)})" for n, s in cs)


def bbox_of(geojson: dict) -> list[float] | None:
    xs, ys = [], []

    def walk(c):
        if isinstance(c, (list, tuple)) and c and isinstance(c[0], (int, float)):
            xs.append(float(c[0]))
            ys.append(float(c[1]))
        elif isinstance(c, (list, tuple)):
            for x in c:
                walk(x)
    for f in geojson.get("features") or []:
        walk((f.get("geometry") or {}).get("coordinates"))
    return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def geofabrik_urls(index: dict, states: list[str]) -> dict[str, str]:
    """Geofabrik's .osm.pbf for each US state code (their index: id "us/illinois", name "Illinois", urls.pbf)."""
    by = {}
    for f in index.get("features") or []:
        p = f.get("properties") or f
        if p.get("parent") == "us" and (p.get("urls") or {}).get("pbf"):
            by[str(p.get("name") or "").lower()] = p["urls"]["pbf"]
    out = {}
    for s in states:
        u = by.get(STATES.get(s, s).lower())
        if not u:
            raise ValueError(f"no OpenStreetMap extract found for {STATES.get(s, s)}")
        out[s] = u
    return out


# ------------------------------------------------------------------------------------------------------------- QGIS
def find_qgis(roots=None) -> dict | None:
    """The newest QGIS on this PC: {exe, bin, root, version}. Looks in Program Files (the QGIS installers' place)."""
    if roots is None:
        roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")]
        roots = [r for r in dict.fromkeys(roots) if r]
    best = None
    for r in roots:
        try:
            kids = list(Path(r).glob("QGIS*"))
        except OSError:
            continue
        for d in kids:
            for exe in ("qgis-bin.exe", "qgis-ltr-bin.exe"):
                p = d / "bin" / exe
                if p.exists():
                    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", d.name)
                    ver = tuple(int(x or 0) for x in m.groups()) if m else (0, 0, 0)
                    if best is None or ver > best["v"]:
                        best = {"exe": str(p), "bin": str(d / "bin"), "root": str(d), "v": ver,
                                "version": ".".join(map(str, ver)) if m else d.name}
    if best:
        best.pop("v")
    return best


def gdal_env(q: dict) -> dict:
    """The environment QGIS's own GDAL tools need (its PROJ and GDAL data), for ogr2ogr / ogrinfo run from here."""
    env = dict(os.environ)
    root = Path(q["root"])
    env["PATH"] = q["bin"] + os.pathsep + env.get("PATH", "")
    for var, rel in (("PROJ_DATA", "share/proj"), ("PROJ_LIB", "share/proj"), ("GDAL_DATA", "apps/gdal/share/gdal")):
        if (root / rel).exists():
            env[var] = str(root / rel)
    env["OSM_MAX_TMPFILE_SIZE"] = "1024"            # MB of RAM for the OSM reader's index before it uses a temp file
    return env


def qgis_running() -> bool:
    if os.name != "nt":
        return False
    try:
        out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq qgis-bin.exe", "/NH"], capture_output=True, text=True,
                             timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        out2 = subprocess.run(["tasklist", "/FI", "IMAGENAME eq qgis-ltr-bin.exe", "/NH"], capture_output=True,
                              text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return "qgis" in (out + out2).lower()
    except (OSError, subprocess.SubprocessError):
        return False


def profile_dir(q: dict | None, appdata: str | None = None) -> Path | None:
    """The default QGIS profile for this QGIS (QGIS 4 keeps its own folder beside QGIS 3's)."""
    appdata = appdata or os.environ.get("APPDATA")
    if not appdata:
        return None
    major = (q or {}).get("version", "4").split(".")[0]
    return Path(appdata) / "QGIS" / f"QGIS{major if major in ('3', '4') else '4'}" / "profiles" / "default"


def enable_in_ini(text: str, name: str = PLUGIN) -> str:
    """The profile's QGIS4.ini / QGIS3.ini text with the plugin switched on ([PythonPlugins] name=true)."""
    lines = text.splitlines()
    out, in_sec, done, have_sec = [], False, False, False
    for ln in lines:
        if ln.startswith("["):
            if in_sec and not done:
                out.append(f"{name}=true")
                done = True
            in_sec = ln.strip() == "[PythonPlugins]"
            have_sec = have_sec or in_sec
        elif in_sec and ln.split("=", 1)[0].strip() == name:
            out.append(f"{name}=true")
            done = True
            continue
        out.append(ln)
    if in_sec and not done:
        out.append(f"{name}=true")
        done = True
    if not have_sec:
        if out and out[-1].strip():
            out.append("")
        out += ["[PythonPlugins]", f"{name}=true"]
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------------------------------------ received map files
def read_map(path: Path) -> dict:
    """What a map file holds: {title, count, kinds, bbox, format}. Raises ValueError when it is not a map we show."""
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in MAP_EXT:
        raise ValueError("not a map file")
    size = p.stat().st_size
    if size > MAX_MAP_BYTES:
        raise ValueError(f"{size // 1024} KB is more than a map shown here ({MAX_MAP_BYTES // 1024} KB)")
    raw = p.read_bytes()
    if ext == ".geojson":
        try:
            d = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as e:
            raise ValueError(f"not readable GeoJSON ({type(e).__name__})") from None
        if d.get("type") == "Feature":
            d = {"type": "FeatureCollection", "features": [d]}
        if d.get("type") != "FeatureCollection" or not isinstance(d.get("features"), list):
            raise ValueError("GeoJSON without features")
        kinds = sorted({str((f.get("geometry") or {}).get("type") or "") for f in d["features"]} - {""})
        meta = d.get("hamsidekick") if isinstance(d.get("hamsidekick"), dict) else {}
        bb = bbox_of(d)
        if bb and not (-180 <= bb[0] <= 180 and -90 <= bb[1] <= 90 and -180 <= bb[2] <= 180 and -90 <= bb[3] <= 90):
            raise ValueError("coordinates outside the earth: not longitude, latitude")
        return {"format": "GeoJSON", "title": str(meta.get("title") or d.get("name") or p.stem)[:120],
                "count": len(d["features"]), "kinds": kinds, "bbox": bb,
                "approximate": sum(1 for f in d["features"] if (f.get("properties") or {}).get("source") == "approximate")}
    if b"<!DOCTYPE" in raw[:2000].upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("an XML file with a DOCTYPE is not opened")      # no entity expansion, ever
    import xml.etree.ElementTree as ET
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as e:
        raise ValueError(f"not readable XML ({e})") from None
    tag = lambda el: el.tag.rsplit("}", 1)[-1]
    if ext == ".gpx":
        wpt = [e for e in root.iter() if tag(e) == "wpt"]
        trk = [e for e in root.iter() if tag(e) in ("trk", "rte")]
        pts = [(float(e.get("lon")), float(e.get("lat"))) for e in root.iter() if tag(e) in ("wpt", "trkpt", "rtept")
               and e.get("lat") and e.get("lon")]
        name = next((e.text for e in root.iter() if tag(e) == "name" and e.text), None)
        kinds = (["Point"] if wpt else []) + (["LineString"] if trk else [])
        count = len(wpt) + len(trk)
    else:
        pms = [e for e in root.iter() if tag(e) == "Placemark"]
        pts = []
        for e in root.iter():
            if tag(e) == "coordinates" and e.text:
                for c in e.text.split():
                    a = c.split(",")
                    if len(a) >= 2:
                        try:
                            pts.append((float(a[0]), float(a[1])))
                        except ValueError:
                            pass
        name = next((e.text for e in root.iter() if tag(e) == "name" and e.text), None)
        kinds = sorted({tag(g) for pm in pms for g in pm.iter() if tag(g) in ("Point", "LineString", "Polygon")})
        count = len(pms)
    if not count:
        raise ValueError("no places in it")
    bb = [min(x for x, _ in pts), min(y for _, y in pts), max(x for x, _ in pts), max(y for _, y in pts)] if pts else None
    return {"format": ext[1:].upper(), "title": str(name or p.stem)[:120], "count": count, "kinds": kinds, "bbox": bb,
            "approximate": 0}


# --------------------------------------------------------------------------------------- making a map to send (GeoJSON)
def _dp(pts: list, tol: float) -> list:
    """Douglas-Peucker on [lon, lat] points (tolerance in degrees of latitude, longitude scaled by cos(lat))."""
    if len(pts) < 3 or tol <= 0:
        return pts
    k = math.cos(math.radians(pts[0][1]))
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay, bx, by = pts[a][0] * k, pts[a][1], pts[b][0] * k, pts[b][1]
        dx, dy = bx - ax, by - ay
        n = math.hypot(dx, dy)
        best, bi = -1.0, None
        for i in range(a + 1, b):
            px, py = pts[i][0] * k, pts[i][1]
            d = abs(dy * px - dx * py + bx * ay - by * ax) / n if n else math.hypot(px - ax, py - ay)
            if d > best:
                best, bi = d, i
        if bi is not None and best > tol:
            keep[bi] = True
            stack += [(a, bi), (bi, b)]
    return [p for p, k_ in zip(pts, keep) if k_]


def _round(pts):
    return [[round(x, 5), round(y, 5)] for x, y in pts]


def feature_collection(items: list[dict], title: str, made_by: str, area: str = "", now: float | None = None,
                       budget: int = SEND_BUDGET) -> tuple[bytes, dict]:
    """A GeoJSON FeatureCollection for the air. items: {name, kind ("road", "place", ...), note, source ("map" =
    found on the offline OpenStreetMap map, "approximate" = coordinates given, not found), status, county, near,
    lines: [[[lon, lat], ...], ...] or point: [lon, lat]}. Lines are simplified until the file fits `budget` bytes.
    Returns (bytes, {"features": n, "tolerance_m": m, "bytes": b})."""
    now = now or time.time()
    head = {"type": "FeatureCollection", "name": title[:80],
            "hamsidekick": {"title": title[:120], "from": made_by, "made": datetime.fromtimestamp(now).isoformat(
                timespec="minutes"), "area": area, "attribution": ATTRIBUTION,
                "how": "source=map: from the station's offline OpenStreetMap map; source=approximate: not found on "
                       "the map, coordinates as given"}}
    for tol_m in (0, 5, 10, 20, 40, 80, 160, 320, 640):
        feats = []
        for it in items:
            props = {k: it[k] for k in ("name", "kind", "note", "source", "status", "county", "near") if it.get(k)}
            if it.get("lines"):
                ls = [_round(_dp([tuple(p) for p in ln], tol_m / 111_000)) for ln in it["lines"] if len(ln) >= 2]
                ls = [ln for ln in ls if len(ln) >= 2]
                geom = {"type": "LineString", "coordinates": ls[0]} if len(ls) == 1 else \
                    {"type": "MultiLineString", "coordinates": ls}
            else:
                geom = {"type": "Point", "coordinates": _round([it["point"]])[0]}
            feats.append({"type": "Feature", "properties": props, "geometry": geom})
        data = json.dumps(dict(head, features=feats), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(data) <= budget:
            break
    return data, {"features": len(feats), "tolerance_m": tol_m, "bytes": len(data)}


def slug(title: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", str(title or "map")).strip("-")[:48]
    return s or "map"


# --------------------------------------------------------------------------------------------- the place finder
_ABBR = {"rd": "road", "st": "street", "ave": "avenue", "av": "avenue", "blvd": "boulevard", "dr": "drive",
         "ln": "lane", "hwy": "highway", "mt": "mount", "mtn": "mountain", "cyn": "canyon", "n": "north",
         "s": "south", "e": "east", "w": "west", "ne": "northeast", "nw": "northwest", "se": "southeast",
         "sw": "southwest", "ft": "fort", "pk": "peak", "cr": "creek", "crk": "creek", "us": "us", "sr": "sr",
         "ut": "sr", "fs": "forest", "fr": "forest", "nfsr": "forest", "pkwy": "parkway", "cir": "circle",
         "ct": "court", "pl": "place", "tr": "trail", "trl": "trail", "hosp": "hospital"}
_GENERIC = {"road", "street", "avenue", "boulevard", "drive", "lane", "way", "highway", "trail", "the", "of", "and",
            "loop", "route"}


def norm_tokens(s: str) -> list[str]:
    s = str(s or "").lower().replace("’", "'").replace("'", "")
    toks = re.findall(r"[a-z]+|\d+", s)
    return [_ABBR.get(t, t) for t in toks]


def _score(q: list[str], name: list[str]) -> float:
    """How well a name matches the question's words: the significant words must all be there (or run together:
    "Oak Ridge" is OpenStreetMap's "Oakridge"); the same significant words exactly rank first."""
    qs = [t for t in q if t not in _GENERIC] or q
    ns = set(name)
    if not qs:
        return 0.0
    sig = [n for n in name if n not in _GENERIC]
    hit = sum(1 for t in qs if t in ns or (len(t) > 3 and any(n.startswith(t) or t.startswith(n) for n in ns if len(n) > 3)))
    if hit < len(qs):
        if len(qs) > 1 and "".join(qs) in "".join(sig):          # words run together
            return 0.9 - 0.15 * max(0, len(sig) - 1)
        return 0.0
    extra = len([n for n in sig if n not in qs])
    gen = 0.1 * len({t for t in q if t in _GENERIC} & ns)
    exact = 0.3 if sorted(sig) == sorted(qs) else 0.0
    return 1.0 + gen + exact - 0.15 * extra


def _dist_km(a, b) -> float:
    k = math.cos(math.radians((a[1] + b[1]) / 2))
    return 111.2 * math.hypot((a[0] - b[0]) * k, a[1] - b[1])


def _inside(pt, ring) -> bool:
    x, y = pt
    c = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi, xj, yj = ring[i][0], ring[i][1], ring[j][0], ring[j][1]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi:
            c = not c
        j = i
    return c


class Gazetteer:
    """Named things on the offline map (data/maps/names.json, made by the build): roads (each name's pieces joined,
    separate stretches of the same name kept apart), towns, facilities, peaks, trailheads. Found things get an id the
    assistant passes to make_map, so a map's lines are the map's, never invented."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self._d = None
        self._mtime = None

    def ok(self) -> bool:
        return self.path.exists()

    def data(self) -> dict:
        m = self.path.stat().st_mtime if self.path.exists() else None
        if self._d is None or m != self._mtime:
            self._d = json.loads(self.path.read_text(encoding="utf-8")) if m else {"entries": []}
            self._mtime = m
        return self._d

    def place(self, name: str) -> tuple[float, float] | None:
        q = norm_tokens(name)
        best = None
        for e in self.data()["entries"]:
            if e["kind"] == "place":
                s = _score(q, norm_tokens(e["name"]))
                if s > 0 and (best is None or s > best[0]):
                    best = (s, e["center"])
        return tuple(best[1]) if best else None

    def find(self, query: str, kind: str = "any", near: str = "", limit: int = 5) -> list[dict]:
        q = norm_tokens(query)
        if not q:
            return []
        at = self.place(near) if near else None
        out = []
        for e in self.data()["entries"]:
            if kind != "any" and e["kind"] != kind:
                continue
            s = _score(q, norm_tokens(e["name"]) + norm_tokens(e.get("ref") or ""))
            if s <= 0:
                continue
            if at:
                s -= min(0.5, _dist_km(at, e["center"]) / 200)
            if not e.get("county"):                      # in the margin, outside the chosen counties
                s -= 0.3
            out.append((s, e))
        out.sort(key=lambda x: (-x[0], x[1]["name"]))
        return [e for _, e in out[:limit]]


def build_names(parts: dict[str, list[dict]], counties: dict, near_km: float = 25.0) -> dict:
    """names.json from the map's named features (GeoJSON features per layer, already simplified). Road pieces of one
    name are joined into stretches (pieces within 1 km of each other); each entry knows its county and nearest town."""
    rings = []
    for f in counties.get("features") or []:
        g = f.get("geometry") or {}
        polys = g.get("coordinates") or []
        if g.get("type") == "Polygon":
            polys = [polys]
        for poly in polys:
            if poly:
                rings.append((f["properties"].get("NAME"), f["properties"].get("STUSPS"), poly[0]))

    def county_of(pt):
        for n, s, r in rings:
            if _inside(pt, r):
                return f"{n}, {s}"
        return ""
    places = [(f["properties"].get("name"), f["geometry"]["coordinates"]) for f in parts.get("places", [])
              if f.get("geometry") and f["properties"].get("name")]

    def near_of(pt):
        best = min(((_dist_km(pt, c), n) for n, c in places), default=None)
        return best[1] if best and best[0] <= near_km else ""
    entries = []
    groups: dict[str, list] = {}
    for f in parts.get("roads", []):
        p = f.get("properties") or {}
        nm = p.get("name") or p.get("ref")
        g = f.get("geometry") or {}
        if not nm or not g:
            continue
        ls = [g["coordinates"]] if g.get("type") == "LineString" else g.get("coordinates") or []
        for ln in ls:
            if len(ln) >= 2:
                groups.setdefault(nm.lower(), []).append((nm, p, ln))
    for key, pieces in groups.items():
        clusters: list[list] = []                       # stretches: pieces that touch or nearly touch
        for nm, p, ln in pieces:
            hit = [c for c in clusters if any(min(_dist_km(ln[0], q[0]), _dist_km(ln[0], q[-1]), _dist_km(ln[-1], q[0]),
                                                  _dist_km(ln[-1], q[-1])) <= 1.0 for _, _, q in c)]
            if not hit:
                clusters.append([(nm, p, ln)])
            else:
                base = hit[0]
                base.append((nm, p, ln))
                for c in hit[1:]:
                    base.extend(c)
                    clusters.remove(c)
        for c in clusters:
            lines = [ln for _, _, ln in c]
            pts = [pt for ln in lines for pt in ln]
            xs, ys = [x for x, _ in pts], [y for _, y in pts]
            mid = lines[len(lines) // 2][len(lines[len(lines) // 2]) // 2]
            length = sum(_dist_km(a, b) for ln in lines for a, b in zip(ln, ln[1:]))
            cls = sorted({p.get("highway") for _, p, _ in c if p.get("highway")})
            refs = sorted({p.get("ref") for _, p, _ in c if p.get("ref")})
            entries.append({"kind": "road", "name": c[0][0], "ref": ", ".join(refs), "class": ", ".join(cls),
                            "surface": ", ".join(sorted({p.get("surface") for _, p, _ in c if p.get("surface")})),
                            "center": [round(mid[0], 5), round(mid[1], 5)],
                            "bbox": [round(min(xs), 5), round(min(ys), 5), round(max(xs), 5), round(max(ys), 5)],
                            "len_km": round(length, 2), "county": county_of(mid), "near": near_of(mid),
                            "lines": [_round(ln) for ln in lines]})
    for layer, kind in (("places", "place"), ("poi", "facility"), ("peaks", "peak"), ("trailheads", "trailhead"),
                        ("aviation", "aviation"), ("towers", "tower")):
        for f in parts.get(layer, []):
            p, g = f.get("properties") or {}, f.get("geometry") or {}
            if not p.get("name") or g.get("type") != "Point":
                continue
            c = g["coordinates"]
            sub = p.get("place") or p.get("kind") or p.get("aeroway") or p.get("ele") or ""
            entries.append({"kind": kind, "name": p["name"], "type": str(sub), "center": _round([c])[0],
                            "county": county_of(c), "near": "" if kind == "place" else near_of(c)})
    for i, e in enumerate(entries, 1):
        e["id"] = i
    return {"built": datetime.now().isoformat(timespec="seconds"), "entries": entries}


# ------------------------------------------------------------------------------------------------------ the subsystem
class Maps:
    """The station's maps: settings (operator.json "maps"), the area map build, received maps, QGIS."""

    def __init__(self, station, runner=None, fetch=None, clock=time.time):
        self.st = station
        self.clock = clock
        self.run = runner or self._run
        self.fetch = fetch or self._fetch
        self.lock = threading.RLock()
        self.job = None                   # the build: {state, step, steps, done_steps, say, started, ended}
        self.gaz = Gazetteer(self.dir() / "names.json")
        self._plugin_said = None
        self._auto_at = -AUTO_RETRY_S

    # ----- places
    def dir(self) -> Path:
        return Path(self.st.data) / "maps"

    def received_dir(self) -> Path:
        return self.dir() / "received"

    # ----- settings
    def cfg(self) -> dict:
        saved = (self.st._saved().get("maps") or {}) if hasattr(self.st, "_saved") else {}
        base = dict((getattr(self.st, "cfg", {}) or {}).get("maps") or {})
        base.update(saved)
        if "counties" in base and "extra" not in base:        # (the first build of this feature kept one list)
            base["extra"] = base.pop("counties")
        base.setdefault("extra", [])
        base.setdefault("auto", True)                         # the counties around the station's grid square
        base.setdefault("auto_counties", [])
        base.setdefault("auto_open", True)
        return base

    def where(self) -> dict | None:
        """Where the area is centred (owner 2026-12-06: "the counties surrounding the user's grid square"): the
        coordinates typed in Settings (the county they are in), else the grid square (every county it touches).
        Read here, on this PC; never sent anywhere (the whole Census county file is downloaded, not asked about)."""
        op = (self.st._saved().get("operator") or {}) if hasattr(self.st, "_saved") else {}
        try:
            if op.get("lat") is not None and op.get("lon") is not None:
                la, lo = float(op["lat"]), float(op["lon"])
                return {"key": f"{la:.3f},{lo:.3f}", "how": "your coordinates (Settings → Station)",
                        "bounds": [lo - 0.001, la - 0.001, lo + 0.001, la + 0.001]}
        except (TypeError, ValueError):
            pass
        g = str(op.get("grid") or "").strip()
        b = grid_bounds(g)
        if b:
            return {"key": g.upper()[:4] + g[4:].lower(), "how": f"grid square {g.upper()[:4] + g[4:].lower()}",
                    "bounds": b}
        return None

    def counties(self) -> list[tuple[str, str]]:
        """The area: the counties around the station's grid square (when automatic), and the extra ones."""
        c = self.cfg()
        auto = [tuple(x) for x in c["auto_counties"]] if c["auto"] else []
        return merge_counties(auto, [tuple(x) for x in c["extra"]])[:MAX_COUNTIES]

    def counties_around(self, q: dict) -> dict:
        """Every county the station's grid square (or point) touches, and every county bordering those, from the
        Census county file and QGIS's GDAL. More than MAX_COUNTIES: the touching ones only."""
        w = self.where()
        if not w:
            raise ValueError("set the grid square (or coordinates) in Settings → Station first, or type the counties")
        cache = self.dir() / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        cz = cache / Path(CENSUS_URL).name
        if not cz.exists():
            self.fetch(CENSUS_URL, cz)
        env = gdal_env(q)
        og = str(Path(q["bin"]) / "ogr2ogr.exe") if os.name == "nt" else "ogr2ogr"
        x0, y0, x1, y1 = w["bounds"]
        box = lambda g: f"SetSRID(BuildMbr({x0}, {y0}, {x1}, {y1}), ST_SRID({g}))"
        t = CENSUS_LAYER
        sql = (f"SELECT b.NAME AS NAME, b.STUSPS AS STUSPS, b.GEOID AS GEOID, "
               f"MAX(CASE WHEN ST_Intersects(b.geometry, {box('b.geometry')}) THEN 1 ELSE 0 END) AS core "
               f"FROM \"{t}\" a, \"{t}\" b WHERE MbrIntersects(a.geometry, {box('a.geometry')}) "
               f"AND ST_Intersects(a.geometry, {box('a.geometry')}) AND MbrIntersects(a.geometry, b.geometry) "
               f"AND ST_Intersects(a.geometry, b.geometry) GROUP BY b.GEOID ORDER BY core DESC, b.STUSPS, b.NAME")
        out = self.dir() / "around.csv"
        out.unlink(missing_ok=True)
        self.run([og, "-f", "CSV", str(out), f"/vsizip/{cz.as_posix()}/{t}.shp", "-dialect", "SQLite", "-sql", sql], env)
        rows = [ln.split(",") for ln in out.read_text(encoding="utf-8").splitlines()[1:] if ln.strip()]
        rows = [[x.strip('"') for x in r] for r in rows]
        core = [(r[0], r[1]) for r in rows if r[3] == "1"]
        allc = [(r[0], r[1]) for r in rows]
        if not core:
            raise ValueError(f"no US county at {w['how']}: type the counties instead")
        cs, note = (allc, "") if len(allc) <= MAX_COUNTIES else (core[:MAX_COUNTIES], "too many with their neighbours: "
                                                                 "only the counties the grid square touches")
        with self.st.lock:
            saved = self.st._saved()
            m = saved.get("maps") or {}
            m.update(auto_counties=[list(c) for c in cs], auto_key=w["key"], auto_from=w["how"], auto_note=note,
                     auto_core=[list(c) for c in core])
            saved["maps"] = m
            self.st._save(saved)
        return {"counties": cs, "core": core, "from": w["how"], "note": note}

    def settings(self, body: dict) -> dict:
        with self.st.lock:
            saved = self.st._saved()
            m = saved.get("maps") or {}
            if "extra" in body or "counties" in body:            # the counties typed, added to the automatic ones
                cs = parse_counties(body.get("extra", body.get("counties")))
                if len(cs) > MAX_COUNTIES:
                    raise ValueError(f"at most {MAX_COUNTIES} counties")
                m["extra"] = [list(c) for c in cs]
                m.pop("counties", None)
            if "auto" in body:
                m["auto"] = bool(body["auto"])
            if "auto_open" in body:
                m["auto_open"] = bool(body["auto_open"])
            saved["maps"] = m
            self.st._save(saved)
        return self.view()

    # ----- the build
    def area_preview(self) -> dict:
        """Settings → Maps → "Which counties?": work out the counties around the grid square now."""
        q = find_qgis()
        if not q:
            raise ValueError("QGIS is not installed on this PC: the counties are worked out with its tools")
        self.counties_around(q)
        return self.view()

    def build(self) -> dict:
        c = self.cfg()
        if not c["auto"] and not c["extra"]:
            raise ValueError("choose the counties first (one per line, e.g. 'Sangamon, IL'), or use the counties "
                             "around your grid square")
        if c["auto"] and not self.where() and not c["extra"]:
            raise ValueError("set the grid square (or coordinates) in Settings → Station first, or type the counties")
        q = find_qgis()
        if not q:
            raise ValueError("QGIS is not installed on this PC: the map is built with its tools (README: Maps)")
        with self.lock:
            if self.job and self.job.get("state") == "running":
                raise ValueError("the map is being built already")
            self.job = {"state": "running", "step": "starting", "say": "", "started": self.clock(), "ended": None,
                        "pct": 0}
        threading.Thread(target=self._build, args=(None, q), daemon=True, name="maps-build").start()
        return self.view()

    def _step(self, step: str, pct: int, say: str = ""):
        with self.lock:
            if self.job is None:
                self.job = {"state": "running", "started": self.clock(), "ended": None}
            self.job.update(step=step, pct=pct, say=say)
        self._publish()

    def _build(self, cs, q):
        try:
            if cs is None:
                c, w = self.cfg(), self.where()
                if c["auto"] and w and (not c["auto_counties"] or c.get("auto_key") != w["key"]):
                    self._step(f"the counties around {w['how']}", 2)
                    self.counties_around(q)
                cs = self.counties()
            self._build_steps(cs, q)
            with self.lock:
                self.job.update(state="done", step="done", pct=100, ended=self.clock())
        except Exception as e:  # noqa: BLE001 - said on the dashboard
            with self.lock:
                self.job.update(state="failed", say=f"{type(e).__name__}: {e}"[:400], ended=self.clock())
            print(f"maps: build failed: {e}", flush=True)
        self._publish()

    def _build_steps(self, cs, q):
        d = self.dir()
        work = d / "build"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        cache = d / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        env = gdal_env(q)
        og = str(Path(q["bin"]) / "ogr2ogr.exe") if os.name == "nt" else "ogr2ogr"

        self._step("county boundaries (US Census)", 3)
        cz = cache / Path(CENSUS_URL).name
        if not cz.exists():
            self.fetch(CENSUS_URL, cz)
        src = f"/vsizip/{cz.as_posix()}/{CENSUS_LAYER}.shp"
        cj = work / "counties.geojson"
        self.run([og, "-f", "GeoJSON", str(cj), src, "-t_srs", "EPSG:4326", "-where", county_where(cs),
                  "-select", "NAME,STUSPS,GEOID", "-lco", "COORDINATE_PRECISION=5"], env)
        counties = json.loads(cj.read_text(encoding="utf-8"))
        got = {(f["properties"]["NAME"], f["properties"]["STUSPS"]) for f in counties.get("features") or []}
        missing = [f"{n}, {s}" for n, s in cs if (n, s) not in got]
        if missing:
            raise ValueError("not found in the Census county list: " + "; ".join(missing))
        bb = bbox_of(counties)
        bb = [bb[0] - MARGIN_DEG, bb[1] - MARGIN_DEG, bb[2] + MARGIN_DEG, bb[3] + MARGIN_DEG]
        out = work / "area.gpkg"
        self.run([og, "-f", "GPKG", str(out), str(cj), "-nln", "counties", "-nlt", "MULTIPOLYGON"], env)

        self._step("finding the OpenStreetMap extracts", 6)
        states = sorted({s for _, s in cs})
        idx = cache / "geofabrik-index.json"
        if not idx.exists() or self.clock() - idx.stat().st_mtime > PBF_FRESH_DAYS * 86400:
            self.fetch(GEOFABRIK_INDEX, idx)
        urls = geofabrik_urls(json.loads(idx.read_text(encoding="utf-8")), states)
        n = len(urls)
        for i, (s, u) in enumerate(urls.items()):
            pbf = cache / Path(u).name
            if not pbf.exists() or self.clock() - pbf.stat().st_mtime > PBF_FRESH_DAYS * 86400:
                self._step(f"downloading OpenStreetMap for {STATES.get(s, s)}", 8 + 40 * i // n)
                self.fetch(u, pbf)
            self._step(f"cutting {STATES.get(s, s)} to the area (a few minutes)", 8 + 40 * i // n + 20 // n)
            raw = work / f"raw-{s}.gpkg"
            self.run([og, "-f", "GPKG", str(raw), str(pbf), "points", "lines", "multipolygons",
                      "-spat", *map(str, bb), "-gt", "65536"], env)
            for j, (layer, (_, sql)) in enumerate(LAYERS.items()):
                self._step(f"{STATES.get(s, s)}: {layer.replace('_', ' ')}", 50 + 35 * (i * len(LAYERS) + j) // (n * len(LAYERS)))
                target = MERGE.get(layer, layer)
                exists = self._has_layer(out, target, env, q)       # -update: add to the GeoPackage, never replace it
                self.run([og, "-update", "-f", "GPKG", str(out), str(raw), "-dialect", "SQLite", "-sql", sql,
                          "-nln", target, *(["-append"] if exists else ["-nlt", GEOM.get(target, "POINT")]),
                          "-spat", *map(str, bb)], env)
            raw.unlink(missing_ok=True)

        self._step("removing pieces twice in two extracts", 86)
        oi = str(Path(q["bin"]) / "ogrinfo.exe") if os.name == "nt" else "ogrinfo"
        for t in sorted(set(MERGE.get(k, k) for k in LAYERS)):
            if self._has_layer(out, t, env, q):
                self.run([oi, str(out), "-sql", f"DELETE FROM \"{t}\" WHERE osm_id IS NOT NULL AND fid NOT IN "
                          f"(SELECT MIN(fid) FROM \"{t}\" GROUP BY osm_id)"], env)

        self._step("the place finder (named roads and places)", 90)
        parts = {}
        for layer, sql in (("roads", "SELECT name, highway, ref, surface, geom FROM roads WHERE name IS NOT NULL OR ref IS NOT NULL"),
                           ("places", "SELECT name, place, geom FROM places"),
                           ("poi", "SELECT name, kind, geom FROM poi WHERE name IS NOT NULL"),
                           ("peaks", "SELECT name, ele, geom FROM peaks"),
                           ("trailheads", "SELECT name, geom FROM trailheads WHERE name IS NOT NULL"),
                           ("aviation", "SELECT name, aeroway, geom FROM aviation WHERE name IS NOT NULL"),
                           ("towers", "SELECT name, man_made, geom FROM towers WHERE name IS NOT NULL")):
            if not self._has_layer(out, layer, env, q):
                continue
            gj = work / f"n-{layer}.geojson"
            self.run([og, "-f", "GeoJSON", str(gj), str(out), "-dialect", "SQLite", "-sql", sql, "-explodecollections",
                      "-simplify", "0.00003", "-lco", "COORDINATE_PRECISION=5"], env)
            parts[layer] = json.loads(gj.read_text(encoding="utf-8")).get("features") or []
        names = build_names(parts, counties)

        terrain, terrain_err = {}, ""
        try:
            terrain = self._terrain(work, cache, bb, out, env, q)
        except Exception as e:  # noqa: BLE001 - the street map is still worth having
            terrain_err = f"{type(e).__name__}: {e}"[:300]
            print(f"maps: terrain: {terrain_err}", flush=True)

        self._step("putting the new map in place", 97)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        final = d / f"area-{stamp}.gpkg"
        shutil.move(str(out), final)
        for k, f in list(terrain.items()):
            if isinstance(f, Path):
                dest = d / f"{k}-{stamp}{f.suffix}"
                shutil.move(str(f), dest)
                terrain[k] = dest.name
        (d / "names.json").write_text(json.dumps(names, separators=(",", ":")), encoding="utf-8")
        counts = {k: len(v) for k, v in parts.items()}
        meta = {"gpkg": final.name, "built": datetime.now().isoformat(timespec="seconds"),
                "counties": [list(c) for c in cs], "bbox": [round(x, 5) for x in bb], "named": counts,
                "names": len(names["entries"]), "bytes": final.stat().st_size, "attribution": ATTRIBUTION,
                "sources": {"osm": list(urls.values()), "counties": CENSUS_URL,
                            **({"elevation": "USGS 3D Elevation Program, 1 arc-second"} if terrain else {})},
                "terrain": terrain or None, "terrain_error": terrain_err or None}
        (d / "area.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        keep = {final.name, *[v for v in terrain.values() if isinstance(v, str)]}
        for old in [*d.glob("area-*.gpkg"), *d.glob("hillshade-*.tif"), *d.glob("tint-*.tif")]:
            if old.name not in keep:                     # older maps; one QGIS still has open stays until next time
                try:
                    old.unlink()
                except OSError:
                    pass
        shutil.rmtree(work, ignore_errors=True)
        self.request("area")                             # QGIS, if open, swaps in the new map

    @staticmethod
    def _exe(q, name: str) -> str:
        return str(Path(q["bin"]) / f"{name}.exe") if os.name == "nt" else name

    def _terrain(self, work: Path, cache: Path, bb, gpkg: Path, env, q) -> dict:
        """Shaded relief, an elevation tint and contours from the USGS 3D Elevation Program: two GeoTIFFs beside the
        GeoPackage and a "contours" layer in it. Squares it cannot download (outside the US) are left out."""
        dc = cache / "dem"
        dc.mkdir(parents=True, exist_ok=True)
        tiles, missing = [], []
        names = dem_tiles(bb)
        for i, t in enumerate(names):
            f = dc / f"USGS_1_{t}.tif"
            if not f.exists() or self.clock() - f.stat().st_mtime > DEM_FRESH_DAYS * 86400:
                self._step(f"terrain: elevation {i + 1} of {len(names)} (USGS, about 50 MB each)", 90 + 4 * i // max(1, len(names)))
                try:
                    self.fetch(DEM_URL.format(t=t), f)
                except Exception:  # noqa: BLE001 - no such square (sea, outside the US)
                    missing.append(t)
                    continue
            tiles.append(f)
        if not tiles:
            raise ValueError("no USGS elevation for this area")
        self._step("terrain: shaded relief and contours", 94)
        vrt, dem, dem_c = work / "dem.vrt", work / "dem.tif", work / "dem-c.tif"
        self.run([self._exe(q, "gdalbuildvrt"), str(vrt), *map(str, tiles)], env)
        co = ["-co", "TILED=YES", "-co", "COMPRESS=DEFLATE", "-co", "BIGTIFF=IF_SAFER"]
        self.run([self._exe(q, "gdalwarp"), "-overwrite", "-t_srs", "EPSG:3857", "-te_srs", "EPSG:4326", "-te", *map(str, bb),
                  "-tr", str(DEM_RES_M), str(DEM_RES_M), "-r", "bilinear", "-ot", "Float32", *co, str(vrt), str(dem)], env)
        import math
        zf = round(1 / math.cos(math.radians((bb[1] + bb[3]) / 2)), 3)   # Mercator stretches distance, not height
        hs, tint, ramp = work / "hillshade.tif", work / "tint.tif", work / "tint.txt"
        self.run([self._exe(q, "gdaldem"), "hillshade", str(dem), str(hs), "-multidirectional", "-z", str(zf),
                  "-compute_edges", *co], env)
        ramp.write_text(TINT, encoding="utf-8")
        self.run([self._exe(q, "gdaldem"), "color-relief", str(dem), str(ramp), str(tint), "-co", "TILED=YES",
                  "-co", "COMPRESS=JPEG", "-co", "PHOTOMETRIC=YCBCR", "-co", "JPEG_QUALITY=85"], env)
        for f, r in ((hs, "average"), (tint, "average")):
            self.run([self._exe(q, "gdaladdo"), "-r", r, str(f), "2", "4", "8", "16", "32", "64"], env)
        self.run([self._exe(q, "gdalwarp"), "-overwrite", "-tr", str(CONTOUR_RES_M), str(CONTOUR_RES_M), "-r", "average",
                  *co, str(dem), str(dem_c)], env)
        cg = work / "contours.gpkg"
        self.run([self._exe(q, "gdal_contour"), "-f", "GPKG", "-a", "elev_m", "-i", str(round(CONTOUR_FT * 0.3048, 4)),
                  "-nln", "contours", str(dem_c), str(cg)], env)
        og = self._exe(q, "ogr2ogr")
        self.run([og, "-update", "-f", "GPKG", str(gpkg), str(cg), "-dialect", "SQLite", "-nln", "contours", "-nlt",
                  "LINESTRING", "-simplify", "8", "-sql",
                  f"SELECT CAST(ROUND(elev_m / 0.3048 / {CONTOUR_FT}) * {CONTOUR_FT} AS INTEGER) AS elev_ft, "
                  f"CASE WHEN CAST(ROUND(elev_m / 0.3048 / {CONTOUR_FT}) * {CONTOUR_FT} AS INTEGER) % 1000 = 0 THEN 1 "
                  "ELSE 0 END AS idx, geom FROM contours"], env)
        for f in (vrt, dem, dem_c, cg, ramp):
            f.unlink(missing_ok=True)
        return {"hillshade": hs, "tint": tint, "contour_ft": CONTOUR_FT, "missing": missing,
                "source": "USGS 3D Elevation Program (public domain)"}

    def _has_layer(self, gpkg: Path, layer: str, env, q) -> bool:
        if not gpkg.exists():
            return False
        oi = str(Path(q["bin"]) / "ogrinfo.exe") if os.name == "nt" else "ogrinfo"
        r = self.run([oi, "-so", "-q", str(gpkg), layer], env, check=False)
        return r == 0

    @staticmethod
    def _run(args, env, check=True):
        r = subprocess.run(args, env=env, capture_output=True, text=True, timeout=3600,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if check and r.returncode != 0:
            raise RuntimeError(f"{Path(args[0]).name}: {(r.stderr or r.stdout).strip()[-300:]}")
        return r.returncode

    @staticmethod
    def _fetch(url, dest: Path):
        tmp = Path(str(dest) + ".part")
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        tmp.replace(dest)

    def area(self) -> dict | None:
        try:
            return json.loads((self.dir() / "area.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    # ----- received maps
    def is_map(self, name: str) -> bool:
        return Path(str(name or "")).suffix.lower() in MAP_EXT

    def intake(self, path, peer: str = "", show: bool | None = None) -> dict | None:
        """A file that arrived over VARA: when it is a map, keep a copy for QGIS (data/maps/received) with what it
        holds, tell the dashboards, and have QGIS show it (opening QGIS when it is closed and auto_open is on)."""
        p = Path(path)
        if not self.is_map(p.name):
            return None
        try:
            info = read_map(p)
        except (OSError, ValueError) as e:
            print(f"maps: {p.name} from {peer}: not shown ({e})", flush=True)
            return {"name": p.name, "error": str(e)}
        rd = self.received_dir()
        rd.mkdir(parents=True, exist_ok=True)
        dest = rd / p.name
        if not dest.exists():
            shutil.copyfile(p, dest)
        meta = dict(info, name=dest.name, inbox=p.name, peer=peer, at=self.clock())
        dest.with_suffix(dest.suffix + ".json").write_text(json.dumps(meta), encoding="utf-8")
        self._trim()
        print(f"maps: received {dest.name} from {peer}: {info['title']} ({info['count']} places)", flush=True)
        self.st.bus.publish("map", {"map": meta})
        if show is not False and find_qgis():          # an open QGIS shows it; a closed one is started only when
            try:                                        # "Open QGIS by itself" is on
                r = self.show(dest.name, launch=self.cfg().get("auto_open", True) if show is None else True)
                meta["opened"] = r.get("opened")
            except Exception as e:  # noqa: BLE001 - a map arriving never fails over QGIS
                print(f"maps: could not show {dest.name}: {e}", flush=True)
        return meta

    def _trim(self):
        fs = sorted((f for f in self.received_dir().glob("*") if f.suffix.lower() in MAP_EXT), key=lambda f: f.stat().st_mtime)
        for f in fs[:-KEEP_RECEIVED]:
            for x in (f, f.with_suffix(f.suffix + ".json")):
                x.unlink(missing_ok=True)

    def received(self) -> list[dict]:
        out = []
        rd = self.received_dir()
        for j in sorted(rd.glob("*.json"), key=lambda f: f.stat().st_mtime, reverse=True)[:50] if rd.exists() else []:
            try:
                out.append(json.loads(j.read_text(encoding="utf-8")))
            except (OSError, ValueError):
                pass
        return out

    def request(self, action: str, name: str = ""):
        """Ask the QGIS plugin to do something (it reads data/maps/request.json every 2 s and when QGIS starts)."""
        d = self.dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "request.tmp"
        tmp.write_text(json.dumps({"id": uuid.uuid4().hex[:12], "action": action, "name": name, "at": self.clock()}),
                       encoding="utf-8")
        tmp.replace(d / "request.json")

    def show(self, name: str = "", launch: bool = True) -> dict:
        """Show a received map (or the area map) in QGIS on this PC: the plugin adds and zooms to it; QGIS is started
        when it is not running."""
        if name:
            src = self.received_dir() / Path(name).name
            if not src.exists():
                inbox = self.st.vara.inbox_file(name) if getattr(self.st, "vara", None) else None
                if inbox is None or not self.is_map(name):
                    raise ValueError("that map is not on this station")
                meta = self.intake(inbox, "", show=False)
                if not meta or meta.get("error"):
                    raise ValueError((meta or {}).get("error") or "not a map")
                name = meta["name"]
        q = find_qgis()
        if not q:
            raise ValueError("QGIS is not installed on this PC")
        self.ensure_plugin(q)
        self.request("show" if name else "area", Path(name).name if name else "")
        opened = False
        if launch and not qgis_running():
            if os.name != "nt":
                raise ValueError("QGIS opens only on the station's Windows PC")
            subprocess.Popen([q["exe"], "--nologo"], cwd=q["bin"], close_fds=True,
                             creationflags=getattr(subprocess, "DETACHED_PROCESS", 0) |
                             getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
            opened = True
        return {"ok": True, "opened": opened, "name": name}

    # ----- the QGIS plugin
    def plugin_src(self) -> Path:
        return Path(__file__).resolve().parent / "qgis_plugin" / PLUGIN

    def ensure_plugin(self, q: dict | None = None) -> dict:
        """Copy the HAM Sidekick plugin into this user's QGIS profile and switch it on. The switch is written only
        while QGIS is closed (QGIS writes its settings back when it exits, over anything changed meanwhile)."""
        q = q or find_qgis()
        if not q:
            return {"state": "no QGIS"}
        prof = profile_dir(q)
        if prof is None:
            return {"state": "no profile folder"}
        dest = prof / "python" / "plugins" / PLUGIN
        src = self.plugin_src()
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__"))
        port = int((getattr(self.st, "cfg", {}) or {}).get("port", 8091))
        (dest / "station.json").write_text(json.dumps({"maps": str(self.dir()), "dashboard": f"http://127.0.0.1:{port}/",
                                                       "call": getattr(self.st, "me", "")}), encoding="utf-8")
        major = q["version"].split(".")[0]
        ini = prof / "QGIS" / f"QGIS{major if major in ('3', '4') else '4'}.ini"
        on = ini.exists() and re.search(rf"(?m)^{PLUGIN}=true\s*$", ini.read_text(encoding="utf-8", errors="replace"))
        state = "on"
        if not on:
            # Written even with QGIS open (owner restarted QGIS in seconds on 12-06 and a once-a-minute wait for it to be
            # closed missed it): Qt's settings file merges what others wrote when QGIS saves its own changes.
            ini.parent.mkdir(parents=True, exist_ok=True)
            old = ini.read_text(encoding="utf-8", errors="replace") if ini.exists() else ""
            ini.write_text(enable_in_ini(old), encoding="utf-8")
            if qgis_running():
                state = "on the next time QGIS starts"
        if state != self._plugin_said:
            print(f"maps: QGIS {q['version']} plugin {state} ({dest})", flush=True)
            self._plugin_said = state
        return {"state": state, "path": str(dest)}

    def tick(self):
        """Every minute: the add-on put in QGIS's profile when QGIS first appears, and switched on once a QGIS that was
        open has closed; then the area map built if it is due."""
        if WINDOWS and self._plugin_said is None and find_qgis():
            try:
                self.ensure_plugin()
            except Exception as e:  # noqa: BLE001
                print(f"maps: plugin: {e}", flush=True)
        try:
            self.auto_build()
        except Exception as e:  # noqa: BLE001 - shown in Settings → Maps
            print(f"maps: automatic build: {e}", flush=True)

    def needs_build(self) -> str:
        """Why the area map should be (re)built by itself, or "" (owner 2026-12-06: "Ensure that system loads the
        maps for the counties surrounding the users' grid square")."""
        c, w = self.cfg(), self.where()
        if not c["auto"] or not w:
            return ""
        a = self.area()
        if not a:
            return f"no area map yet for {w['how']}"
        if c.get("auto_key") != w["key"]:
            return f"the station moved ({w['how']})"
        if sorted(map(tuple, a.get("counties") or [])) != sorted(self.counties()):
            return "the counties changed"
        return ""

    def auto_build(self) -> bool:
        """Build by itself when needed, QGIS is here and no build ran in the last AUTO_RETRY_S (a failed download is
        tried again later, not every minute)."""
        why = self.needs_build()
        if not why or not find_qgis() or self.clock() - self._auto_at < AUTO_RETRY_S:
            return False
        if hasattr(self.st, "busy_for_maps") and self.st.busy_for_maps():
            return False                                      # tried again after the net
        with self.lock:
            if self.job and self.job.get("state") == "running":
                return False
        self._auto_at = self.clock()
        print(f"maps: building the area map by itself: {why}", flush=True)
        self.build()
        return True

    # ----- the view
    def view(self) -> dict:
        q = find_qgis()
        with self.lock:
            job = dict(self.job) if self.job else None
        c = self.cfg()
        w = self.where()
        return {"qgis": q, "counties": county_text(self.counties()), "extra": county_text([tuple(x) for x in c["extra"]]),
                "auto": c["auto"], "auto_counties": county_text([tuple(x) for x in c["auto_counties"]]),
                "auto_core": len(c.get("auto_core") or []), "auto_from": c.get("auto_from"), "auto_note": c.get("auto_note"),
                "where": (w or {}).get("how"), "stale": bool(c["auto"] and w and c.get("auto_key") != w["key"]),
                "built_for": ((self.area() or {}).get("counties")), "auto_open": c["auto_open"],
                "area": self.area(), "job": job, "plugin": self._plugin_said,
                "received": self.received()[:20], "windows": os.name == "nt", "needs": self.needs_build(),
                "finder": len(self.gaz.data()["entries"]) if self.gaz.ok() else 0}

    def _publish(self):
        try:
            self.st.bus.publish("maps", {"maps": self.view()})
        except Exception:  # noqa: BLE001
            pass
