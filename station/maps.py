"""Maps: an offline map of the operator's area shown on the dashboard, maps received over VARA put on it (by themselves
when they answer a question this station asked, after the operator accepts them otherwise), and the place finder
Einstein uses to answer "where" with a map (owner 2026-12-06: "when one computer asks for information with GPS
coordinates I would [like] that information to be sent in a way that it can be installed (automatically if possible)";
then: "integrate a mapping capability into sidekick ... clean and easy to use", QGIS removed).

Why it is built this way (docs/MAPS.md has the whole design):

* WHAT WENT WRONG BEFORE. Asked where a county's closed roads are, the assistant had no way to find them: it guessed
  centres to two decimals (about a kilometre; one of them in the next valley), and could not send a file a map program
  reads. Guessed coordinates on an emergency frequency are worse than none. So coordinates now come only from a map:
  the station's own offline OpenStreetMap extract (named roads, tracks and trails, towns, facilities, peaks), or from
  the person who asked. Anything else is marked "approximate" in the file, and the map shows it differently.
* ONE FORMAT ON THE AIR: GeoJSON (RFC 7946). Plain text (Part 97: no encoding to obscure), small once simplified, and
  every GIS reads it; a station without HAM Sidekick can still open it. Received GPX and KML files (from a GPS, Google
  Earth, CalTopo, another operator) are maps too. Coordinates are WGS 84, 5 decimals (~1 m).
* OFFLINE FIRST. The area map is built once while there is internet, then never needs it: OpenStreetMap from
  Geofabrik's state extracts (ODbL: "(c) OpenStreetMap contributors" is shown on the map), the US Census county
  boundaries (public domain) and USGS elevation (public domain), cut to the counties around the station with GDAL
  (the gdal package in the station's own Python: its programs ship inside it). It becomes two MBTiles files the
  station serves to its own dashboard map (MapLibre, in the page): streets and places as vector tiles, terrain as
  image tiles. No tile server is scraped (OpenStreetMap's tile policy forbids bulk downloads).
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
ASK_WINDOW_S = 3600           # a map from a station this one wrote to within the hour answers its question: shown
MIN_FREE_GB = 6               # a build needs room for its downloads (~1 GB) and work files; less: it does not start
KEEP_CACHE_FREE_GB = 25       # downloads are kept for the next rebuild only with this much room to spare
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
# The dashboard map's vector tiles: (tile layer, SQL on the area GeoPackage, first zoom, last zoom). Small things start
# at closer zooms so each tile stays small and the map stays readable (owner 2026-12-06: "clean and easy to use").
_HW = lambda *h: "highway IN (" + ",".join(f"'{x}'" for x in h) + ")"
TILE_LAYERS = [
    ("water", "SELECT name, geom FROM water", 7, 14),
    ("rivers", "SELECT name, waterway, geom FROM waterways WHERE waterway IN ('river','canal')", 8, 14),
    ("streams", "SELECT name, waterway, geom FROM waterways WHERE waterway NOT IN ('river','canal')", 12, 14),
    ("contours_index", "SELECT elev_ft, geom FROM contours WHERE idx = 1", 10, 14),
    ("contours", "SELECT elev_ft, geom FROM contours WHERE idx = 0", 12, 14),
    ("counties", "SELECT NAME AS name, STUSPS AS state, geom FROM counties", 5, 14),
    ("county_labels", "SELECT NAME AS name, STUSPS AS state, ST_PointOnSurface(geom) AS geom FROM counties", 5, 10),
    ("rail", "SELECT railway, geom FROM rail", 10, 14),
    ("roads_main", "SELECT name, ref, highway, geom FROM roads WHERE " + _HW("motorway", "motorway_link", "trunk",
                                                                             "trunk_link", "primary", "primary_link",
                                                                             "secondary", "secondary_link"), 6, 14),
    ("roads_local", "SELECT name, ref, highway, geom FROM roads WHERE " + _HW("tertiary", "tertiary_link", "unclassified"), 9, 14),
    ("roads_minor", "SELECT name, highway, geom FROM roads WHERE " + _HW("residential", "living_street", "road", "service"), 12, 14),
    ("tracks", "SELECT name, highway, surface, geom FROM roads WHERE highway = 'track'", 11, 14),
    ("trails", "SELECT name, highway, geom FROM roads WHERE " + _HW("path", "bridleway", "footway", "cycleway", "steps"), 12, 14),
    ("places", "SELECT name, place, geom FROM places", 6, 14),
    ("aviation", "SELECT name, aeroway, geom FROM aviation", 9, 14),
    ("poi", "SELECT name, kind, geom FROM poi", 12, 14),
    ("towers", "SELECT name, geom FROM towers", 11, 14),
    ("peaks", "SELECT name, ele, geom FROM peaks", 11, 14),
    ("trailheads", "SELECT name, geom FROM trailheads", 12, 14),
    ("gates", "SELECT barrier, geom FROM gates", 13, 14),
]
TERRAIN_SHADE = 0.42      # how strongly the shaded relief darkens the elevation tint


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


# ------------------------------------------------------------------------------------------------------------- GDAL
def find_gdal() -> dict | None:
    """The GDAL programs the station builds its maps with: the gdal package in the station's own Python (the installer
    puts it there; ogr2ogr.exe, gdaldem.exe ... and their data ship inside osgeo/), else GDAL on PATH (a developer's
    PC). {bin, version, data} or None."""
    import importlib.util
    try:
        spec = importlib.util.find_spec("osgeo")
    except (ImportError, ValueError):
        spec = None
    exe = "ogr2ogr.exe" if os.name == "nt" else "ogr2ogr"
    if spec and spec.submodule_search_locations:
        d = Path(list(spec.submodule_search_locations)[0])
        if (d / exe).exists():
            ver = next((f.name[5:-10] for f in d.parent.glob("gdal-*.dist-info")), "?")
            return {"bin": str(d), "version": ver, "data": str(d / "data")}
    w = shutil.which("ogr2ogr")
    if w:
        return {"bin": str(Path(w).parent), "version": "on PATH", "data": ""}
    return None


def gdal_env(q: dict) -> dict:
    """The environment GDAL's programs need: their own GDAL and PROJ data."""
    env = dict(os.environ)
    env["PATH"] = q["bin"] + os.pathsep + env.get("PATH", "")
    data = Path(q.get("data") or "")
    if q.get("data"):
        for var, rel in (("GDAL_DATA", "gdal"), ("PROJ_DATA", "proj"), ("PROJ_LIB", "proj")):
            if (data / rel).exists():
                env[var] = str(data / rel)
    env["OSM_MAX_TMPFILE_SIZE"] = "1024"            # MB of RAM for the OSM reader's index before it uses a temp file
    return env


def free_gb(path: Path) -> float:
    try:
        return shutil.disk_usage(path).free / 1e9
    except OSError:
        return 1e9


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


def to_geojson(path: Path) -> dict:
    """A received map as a GeoJSON FeatureCollection, for the dashboard map (GPX waypoints / tracks / routes and KML
    placemarks become features; their name and description are kept). read_map has checked it first."""
    p = Path(path)
    ext = p.suffix.lower()
    raw = p.read_bytes()
    if ext == ".geojson":
        d = json.loads(raw.decode("utf-8"))
        return d if d.get("type") == "FeatureCollection" else {"type": "FeatureCollection", "features": [d]}
    import xml.etree.ElementTree as ET
    root = ET.fromstring(raw)
    tag = lambda el: el.tag.rsplit("}", 1)[-1]
    kid = lambda el, n: next((c.text for c in el if tag(c) == n and c.text), None)
    feats = []
    if ext == ".gpx":
        for e in root.iter():
            t = tag(e)
            if t == "wpt" and e.get("lat") and e.get("lon"):
                feats.append({"type": "Feature", "properties": {"name": kid(e, "name"), "note": kid(e, "desc") or kid(e, "cmt")},
                              "geometry": {"type": "Point", "coordinates": [float(e.get("lon")), float(e.get("lat"))]}})
            elif t in ("trk", "rte"):
                segs = [[[float(x.get("lon")), float(x.get("lat"))] for x in s_ if tag(x) in ("trkpt", "rtept")]
                        for s_ in ([e] if t == "rte" else [c for c in e if tag(c) == "trkseg"])]
                segs = [g for g in segs if len(g) > 1]
                if segs:
                    feats.append({"type": "Feature", "properties": {"name": kid(e, "name"), "note": kid(e, "desc")},
                                  "geometry": {"type": "MultiLineString", "coordinates": segs}})
        return {"type": "FeatureCollection", "features": feats}

    def coords(el):
        txt = next((c.text for c in el.iter() if tag(c) == "coordinates" and c.text), "")
        out = []
        for c in txt.split():
            a = c.split(",")
            if len(a) >= 2:
                out.append([float(a[0]), float(a[1])])
        return out
    for pm in (e for e in root.iter() if tag(e) == "Placemark"):
        props = {"name": kid(pm, "name"), "note": kid(pm, "description")}
        for g in pm.iter():
            t = tag(g)
            if t == "Point" and coords(g):
                geom = {"type": "Point", "coordinates": coords(g)[0]}
            elif t == "LineString" and len(coords(g)) > 1:
                geom = {"type": "LineString", "coordinates": coords(g)}
            elif t == "Polygon":
                outer = next((b for b in g.iter() if tag(b) == "outerBoundaryIs"), g)
                if len(coords(outer)) > 3:
                    geom = {"type": "Polygon", "coordinates": [coords(outer)]}
                else:
                    continue
            else:
                continue
            feats.append({"type": "Feature", "properties": props, "geometry": geom})
    return {"type": "FeatureCollection", "features": feats}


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


# A place's status is not its identifier: on the air 2026-12-09 every road on a closures map was labelled
# "<road> · Closed" (and the map merged all labels at one spot into one, since it lists one line per identifier).
STATUS_WORDS = {"closed", "open", "caution", "staging", "shelter", "hazard", "closure", "seasonal closure", "blocked",
                "restricted", "unknown", "none", "n/a"}


def clean_ident(ident, status="") -> str:
    """The identifier shown beside a place's name, or "" when it only repeats a status."""
    i = " ".join(str(ident or "").split())[:24]
    return "" if i.lower() in STATUS_WORDS or (status and i.lower() == str(status).strip().lower()) else i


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
                       "the map, coordinates as given; source=marked: marked by hand on the map by the operator"}}
    for tol_m in (0, 5, 10, 20, 40, 80, 160, 320, 640):
        feats = []
        for it in items:
            props = {k: it[k] for k in ("name", "ident", "kind", "note", "source", "status", "county", "near") if it.get(k)}
            if "ident" in props and not clean_ident(props["ident"], props.get("status")):
                del props["ident"]
            if it.get("polygon"):                    # an area the operator drew: one closed ring
                ring = _round(_dp([tuple(p) for p in it["polygon"]], tol_m / 111_000))
                if len(ring) < 4:
                    ring = _round(it["polygon"])
                geom = {"type": "Polygon", "coordinates": [ring]}
            elif it.get("lines"):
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


# ------------------------------------------------------------------- the operator's own marks (owner 2026-12-07: Phase 2)
MAX_MARKS = 300                  # marks kept on this PC
MAX_MARK_POINTS = 500            # points in one line or area
MARK_KINDS = {"Point": "point", "LineString": "line", "Polygon": "area"}


def _lonlat(c) -> list[float]:
    try:
        lo, la = float(c[0]), float(c[1])
    except (TypeError, ValueError, IndexError):
        raise ValueError("a point is [longitude, latitude]") from None
    if not (-180 <= lo <= 180 and -90 <= la <= 90) or (lo == 0 and la == 0):
        raise ValueError("coordinates outside the earth: not longitude, latitude")
    return [round(lo, 6), round(la, 6)]


def clean_mark(body: dict, now: float, mid: str = "") -> dict:
    """A mark the operator put on the map: {id, name, note, kind (point / line / area), geometry, at}. A line needs 2
    points, an area 3 (its ring is closed here); both at most MAX_MARK_POINTS. The name is required (it is what the
    other station reads)."""
    b = body if isinstance(body, dict) else {}
    name = " ".join(str(b.get("name") or "").split())[:80]
    if not name:
        raise ValueError("give the mark a name")
    note = str(b.get("note") or "").strip()[:300]
    g = b.get("geometry") if isinstance(b.get("geometry"), dict) else {}
    t = g.get("type")
    if t not in MARK_KINDS:
        raise ValueError("a mark is a point, a line or an area")
    c = g.get("coordinates")
    if t == "Point":
        coords = _lonlat(c)
    elif t == "LineString":
        coords = [_lonlat(x) for x in (c or [])]
        if len(coords) < 2:
            raise ValueError("a line needs at least 2 points")
    else:
        ring = [_lonlat(x) for x in ((c or [[]])[0] or [])]
        if ring and ring[0] == ring[-1]:
            ring = ring[:-1]
        if len(ring) < 3:
            raise ValueError("an area needs at least 3 points")
        coords = [ring + [ring[0]]]
    if t != "Point" and len(coords if t == "LineString" else coords[0]) > MAX_MARK_POINTS:
        raise ValueError(f"at most {MAX_MARK_POINTS} points in one mark")
    status = " ".join(str(b.get("status") or "").split())[:30]
    m = {"id": mid or re.sub(r"[^a-z0-9]", "", str(b.get("id") or "").lower())[:16], "name": name, "note": note,
         "kind": MARK_KINDS[t], "geometry": {"type": t, "coordinates": coords}, "at": now}
    if status:
        m["status"] = status
    return m


def marks_items(marks: list[dict]) -> list[dict]:
    """Marks as feature_collection items (source "marked": placed by hand, as exact as the operator's click)."""
    out = []
    for m in marks:
        it = {"name": m["name"], "kind": m["kind"], "note": m.get("note", ""), "status": m.get("status", ""),
              "source": "marked"}
        g = m["geometry"]
        if g["type"] == "Point":
            it["point"] = g["coordinates"]
        elif g["type"] == "LineString":
            it["lines"] = [g["coordinates"]]
        else:
            it["polygon"] = g["coordinates"][0]
        out.append(it)
    return out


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
    """The station's maps: settings (operator.json "maps"), the area map build, received maps, the map's tiles."""

    def __init__(self, station, runner=None, fetch=None, clock=time.time):
        self.st = station
        self.clock = clock
        self.run = runner or self._run
        self.fetch = fetch or self._fetch
        self.lock = threading.RLock()
        self.job = None                   # the build: {state, step, steps, done_steps, say, started, ended}
        self.gaz = Gazetteer(self.dir() / "names.json")
        self._tile_db = {}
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
        Census county file and GDAL. More than MAX_COUNTIES: the touching ones only."""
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
            saved["maps"] = m
            self.st._save(saved)
        return self.view()

    # ----- the build
    def area_preview(self) -> dict:
        """Settings → Maps → "Which counties?": work out the counties around the grid square now."""
        q = find_gdal()
        if not q:
            raise ValueError("GDAL is not installed in the station's Python: run the installer again (README: Maps)")
        self.counties_around(q)
        return self.view()

    def build(self) -> dict:
        c = self.cfg()
        if not c["auto"] and not c["extra"]:
            raise ValueError("choose the counties first (one per line, e.g. 'Sangamon, IL'), or use the counties "
                             "around your grid square")
        if c["auto"] and not self.where() and not c["extra"]:
            raise ValueError("set the grid square (or coordinates) in Settings → Station first, or type the counties")
        q = find_gdal()
        if not q:
            raise ValueError("GDAL is not installed in the station's Python: run the installer again (README: Maps)")
        if free_gb(self.st.data) < MIN_FREE_GB:
            raise ValueError(f"only {free_gb(self.st.data):.1f} GB free on this PC: the map needs {MIN_FREE_GB} GB to build")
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
        tiles = self._tiles(work, out, terrain, env, q)

        self._step("putting the new map in place", 97)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        final = d / f"area-{stamp}.gpkg"
        shutil.move(str(out), final)
        for k, f in list(tiles.items()):
            dest = d / f"{k}-{stamp}.mbtiles"
            shutil.move(str(f), dest)
            tiles[k] = dest.name
        terrain = {k: v for k, v in terrain.items() if not isinstance(v, Path)}
        (d / "names.json").write_text(json.dumps(names, separators=(",", ":")), encoding="utf-8")
        counts = {k: len(v) for k, v in parts.items()}
        meta = {"gpkg": final.name, "built": datetime.now().isoformat(timespec="seconds"),
                "counties": [list(c) for c in cs], "bbox": [round(x, 5) for x in bb], "named": counts,
                "names": len(names["entries"]), "bytes": final.stat().st_size, "attribution": ATTRIBUTION,
                "sources": {"osm": list(urls.values()), "counties": CENSUS_URL,
                            **({"elevation": "USGS 3D Elevation Program, 1 arc-second"} if terrain else {})},
                "terrain": terrain or None, "terrain_error": terrain_err or None, "tiles": tiles,
                "zoom": [min(z for _, _, z, _ in TILE_LAYERS), max(z for _, _, _, z in TILE_LAYERS)]}
        (d / "area.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        keep = {final.name, *tiles.values()}
        with self.lock:                                  # tiles served from the old files: closed before they go
            for c in self._tile_db.values():
                c.close()
            self._tile_db.clear()
        for old in [*d.glob("area-*.gpkg"), *d.glob("hillshade-*.tif"), *d.glob("tint-*.tif"), *d.glob("*-*.mbtiles")]:
            if old.name not in keep:
                try:
                    old.unlink()
                except OSError:
                    pass
        shutil.rmtree(work, ignore_errors=True)
        if free_gb(d) < KEEP_CACHE_FREE_GB:              # a small disk: the downloads go (the next rebuild fetches them)
            for f in [*cache.glob("*.osm.pbf"), *(cache / "dem").glob("*.tif")]:
                f.unlink(missing_ok=True)
        self._publish()

    @staticmethod
    def _exe(q, name: str) -> str:
        return str(Path(q["bin"]) / f"{name}.exe") if os.name == "nt" else name

    def _tiles(self, work: Path, gpkg: Path, terrain: dict, env, q) -> dict:
        """The dashboard map's two MBTiles files: streets (vector tiles: roads by class, water, contours, places,
        facilities) and terrain (image tiles: the elevation tint shaded by the relief)."""
        og = self._exe(q, "ogr2ogr")
        self._step("map tiles: streets and places", 95)
        tg, conf = work / "tiles.gpkg", {}
        for name, sql, z0, z1 in TILE_LAYERS:
            src = re.search(r"FROM (\w+)", sql).group(1)
            if not self._has_layer(gpkg, src, env, q):
                continue
            self.run([og, "-update" if tg.exists() else "-overwrite", "-f", "GPKG", str(tg), str(gpkg), "-dialect",
                      "SQLite", "-sql", sql, "-nln", name, "-t_srs", "EPSG:3857"], env)
            conf[name] = {"target_name": name, "minzoom": z0, "maxzoom": z1}
        cf = work / "tiles.json"
        cf.write_text(json.dumps(conf), encoding="utf-8")
        out = {"streets": work / "streets.mbtiles"}
        self.run([og, "-f", "MBTiles", str(out["streets"]), str(tg), "-dsco", f"CONF={cf}",
                  "-dsco", f"MINZOOM={min(c['minzoom'] for c in conf.values())}", "-dsco", "MAXZOOM=14",
                  "-dsco", "NAME=HAM Sidekick area map", "-dsco", "MAX_SIZE=1500000", "-dsco", "MAX_FEATURES=600000"], env)
        tg.unlink(missing_ok=True)
        if isinstance(terrain.get("hillshade"), Path) and isinstance(terrain.get("tint"), Path):
            self._step("map tiles: terrain", 96)
            blend = work / "terrain.tif"
            self.run(["python-module", "station.mapblend", str(terrain["tint"]), str(terrain["hillshade"]), str(blend),
                      str(TERRAIN_SHADE)], env)
            out["terrain"] = work / "terrain.mbtiles"
            self.run([self._exe(q, "gdal_translate"), "-of", "MBTILES", "-co", "TILE_FORMAT=JPEG", "-co", "QUALITY=80",
                      "-co", "NAME=HAM Sidekick terrain", str(blend), str(out["terrain"])], env)
            self.run([self._exe(q, "gdaladdo"), "-r", "average", str(out["terrain"]), "2", "4", "8", "16", "32", "64", "128"], env)
            for f in (blend, terrain["tint"], terrain["hillshade"]):
                f.unlink(missing_ok=True)
        return out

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
        if args and args[0] == "python-module":          # a helper of ours run with the station's own Python
            args = [sys.executable.replace("pythonw.exe", "python.exe"), "-m", *args[1:]]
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

    # ----- received maps (owner 2026-12-06: "auto installation of GPS coord identified features and activities received
    # from an Einstein station ... for auto install on that station if the user accepts it")
    def is_map(self, name: str) -> bool:
        return Path(str(name or "")).suffix.lower() in MAP_EXT

    def reopen(self, path, peer: str = "") -> dict:
        """The chat's "Show on map" for a map that is no longer in the Map window (declined or removed): the file is
        still in the VARA inbox, so it comes back waiting for the operator's decision (owner 2026-12-10: "if a person
        clicks on the link in the message to open it on the map we should restore it for a decision on the map")."""
        p = Path(path)
        try:
            return self._load_meta(p.name)                       # still here: nothing to restore
        except ValueError:
            pass
        if not peer:                                             # inbox names are <date>-<time>-<call>-<name>
            m = re.match(r"\d{8}-\d{6}-([A-Z0-9]+(?:-\d{1,2})?)-", p.name)
            peer = m.group(1) if m else ""
        meta = self.intake(p, peer, asked=False, tell=False)
        if not meta or meta.get("error"):
            raise ValueError((meta or {}).get("error") or "that file is not a map")
        return meta

    def intake(self, path, peer: str = "", asked: bool = False, tell: bool = True) -> dict | None:
        """A file that arrived over VARA: when it is a map, keep a copy (data/maps/received) with what it holds and
        tell the dashboards. One that answers a question this station asked (`asked`: it wrote to that station within
        the hour) goes on the map by itself; any other waits for the operator to accept it."""
        p = Path(path)
        if not self.is_map(p.name):
            return None
        try:
            info = read_map(p)
            to_geojson(p)
        except (OSError, ValueError, SyntaxError) as e:
            print(f"maps: {p.name} from {peer}: not shown ({e})", flush=True)
            return {"name": p.name, "error": str(e), "peer": peer}
        rd = self.received_dir()
        rd.mkdir(parents=True, exist_ok=True)
        dest = rd / p.name
        if not dest.exists():
            shutil.copyfile(p, dest)
        meta = dict(info, name=dest.name, inbox=p.name, peer=peer, at=self.clock(),
                    state="shown" if asked else "pending", asked=bool(asked), hidden=False)
        self._save_meta(meta)
        self._trim()
        print(f"maps: received {dest.name} from {peer}: {info['title']} ({info['count']} places, {meta['state']})",
              flush=True)
        if tell:                                                 # the toast "… sent you a map: Accept it?"
            self.st.bus.publish("map", {"map": meta})
        self._publish()
        return meta

    def _meta_path(self, name: str) -> Path:
        n = Path(str(name or "")).name
        if not n or not self.is_map(n):
            raise ValueError("not a map on this station")
        return self.received_dir() / (n + ".json")

    def _load_meta(self, name: str) -> dict:
        try:
            return json.loads(self._meta_path(name).read_text(encoding="utf-8"))
        except OSError:
            raise ValueError("that map is not on this station") from None

    def _save_meta(self, meta: dict):
        mp = self._meta_path(meta["name"])
        tmp = mp.with_suffix(".tmp")
        tmp.write_text(json.dumps(meta), encoding="utf-8")
        tmp.replace(mp)

    def act(self, name: str, action: str) -> dict:
        """The operator on a received map: accept (put it on the map), decline (gone), hide / show (on the map or not),
        remove (gone)."""
        with self.lock:
            if action in ("decline", "remove"):
                mp = self._meta_path(name)
                for f in (mp, self.received_dir() / Path(name).name):
                    f.unlink(missing_ok=True)
            elif action in ("accept", "show", "hide"):
                m = self._load_meta(name)
                m.update(state="shown", hidden=action == "hide")
                self._save_meta(m)
            else:
                raise ValueError("action: accept, decline, show, hide or remove")
        self._publish()
        return self.view()

    def features(self, name: str = "") -> dict:
        """GeoJSON for the dashboard map: one received map (a preview, any state), or every one accepted and not
        hidden. Each feature says which map it came from, who sent it and when."""
        out = []
        metas = [self._load_meta(name)] if name else [m for m in self.received() if m.get("state", "shown") == "shown"
                                                      and not m.get("hidden")]
        for m in metas:
            try:
                fc = to_geojson(self.received_dir() / m["name"])
            except (OSError, ValueError, SyntaxError):
                continue
            for f in fc.get("features") or []:
                if not isinstance(f, dict) or not f.get("geometry"):
                    continue
                pr = dict(f.get("properties") or {})
                pr.update(_map=m["name"], _title=m.get("title"), _peer=m.get("peer"), _at=m.get("at"))
                out.append({"type": "Feature", "properties": pr, "geometry": f["geometry"]})
        return {"type": "FeatureCollection", "features": out}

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
                m = json.loads(j.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            m.setdefault("state", "shown")                   # maps kept before the dashboard map: they were shown
            out.append(m)
        return sorted(out, key=lambda m: -(m.get("at") or 0))

    # ----- the operator's own marks: points, lines and areas drawn on the map, kept on this PC, sent on purpose
    def _marks_path(self) -> Path:
        return self.dir() / "marks.json"

    def marks(self) -> list[dict]:
        try:
            d = json.loads(self._marks_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [m for m in (d.get("marks") or []) if isinstance(m, dict) and m.get("id")]

    def _save_marks(self, ms: list[dict]):
        p = self._marks_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"marks": ms}), encoding="utf-8")
        tmp.replace(p)

    def save_mark(self, body: dict) -> dict:
        """Add a mark, or change one (same id: its name, note, status, or its shape when a geometry is given)."""
        import uuid
        with self.lock:
            ms = self.marks()
            mid = str((body or {}).get("id") or "")
            old = next((m for m in ms if m["id"] == mid), None) if mid else None
            if mid and not old:
                raise ValueError("that mark is not on this station")
            if old and not (body or {}).get("geometry"):
                body = dict(body, geometry=old["geometry"])
            elif old and ((body.get("geometry") or {}).get("type") if isinstance(body.get("geometry"), dict) else None) \
                    != old["geometry"]["type"]:
                raise ValueError(f"a {MARK_KINDS[old['geometry']['type']]} stays a {MARK_KINDS[old['geometry']['type']]}: "
                                 f"to change what it is, delete it and mark it again")
            m = clean_mark(body, self.clock(), mid=old["id"] if old else uuid.uuid4().hex[:12])
            if old:
                ms[ms.index(old)] = m
            else:
                if len(ms) >= MAX_MARKS:
                    raise ValueError(f"at most {MAX_MARKS} marks: delete some first")
                ms.append(m)
            self._save_marks(ms)
        return {"marks": ms, "mark": m}

    def delete_mark(self, mid: str) -> dict:
        with self.lock:
            ms = self.marks()
            keep = [m for m in ms if m["id"] != str(mid or "")]
            if len(keep) == len(ms):
                raise ValueError("that mark is not on this station")
            self._save_marks(keep)
        return {"marks": keep}

    def marks_geojson(self) -> dict:
        """The "My marks" layer: each mark a feature with its id."""
        return {"type": "FeatureCollection", "features": [
            {"type": "Feature", "properties": {k: m[k] for k in ("id", "name", "note", "kind", "status") if m.get(k)},
             "geometry": m["geometry"]} for m in self.marks()]}

    def marks_file(self, ids, title: str = "", made_by: str = "", budget: int = SEND_BUDGET) -> tuple[str, bytes, dict]:
        """The chosen marks as one GeoJSON file to send over VARA (the same format Einstein's make_map sends, so the
        other station's map takes it by its receiving rule). Returns (file name, bytes, info)."""
        want = [str(i) for i in (ids or [])]
        ms = [m for m in self.marks() if m["id"] in want] if want else self.marks()
        if not ms:
            raise ValueError("choose the marks to send")
        t = " ".join(str(title or "").split())[:100] or (ms[0]["name"] if len(ms) == 1 else f"Marks ({len(ms)})")
        data, info = feature_collection(marks_items(ms), t, made_by or str(getattr(self.st, "me", "") or ""),
                                        budget=budget)
        if len(data) > budget:
            raise ValueError(f"{len(data) // 1024} KB is too large to send ({budget // 1024} KB): send fewer marks")
        return f"{slug(t)}.geojson", data, info

    # ----- the dashboard map's tiles, served by the station itself
    def tile(self, kind: str, z: int, x: int, y: int) -> bytes | None:
        """One tile of the area map (MBTiles rows count from the south), or None."""
        import sqlite3
        f = ((self.area() or {}).get("tiles") or {}).get(kind)
        if not f:
            return None
        path = self.dir() / f
        with self.lock:
            con = self._tile_db.get(f)
            if con is None:
                if not path.exists():
                    return None
                con = self._tile_db[f] = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True,
                                                         check_same_thread=False)
            row = con.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?",
                              (z, x, (1 << z) - 1 - y)).fetchone()
        return row[0] if row else None

    def tile_zoom(self, kind: str) -> list[int] | None:
        """[first, last] zoom level held in that MBTiles file (its metadata; else the tiles themselves)."""
        if not self.tile(kind, 0, 0, 0) and not ((self.area() or {}).get("tiles") or {}).get(kind):
            return None
        f = ((self.area() or {}).get("tiles") or {}).get(kind)
        with self.lock:
            con = self._tile_db.get(f)
            if con is None:
                return None
            meta = dict(con.execute("SELECT name, value FROM metadata").fetchall())
            try:
                return [int(meta["minzoom"]), int(meta["maxzoom"])]
            except (KeyError, ValueError):
                r = con.execute("SELECT MIN(zoom_level), MAX(zoom_level) FROM tiles").fetchone()
                return [int(r[0]), int(r[1])] if r and r[0] is not None else None

    def find(self, q: str, near: str = "") -> list[dict]:
        """The map's search box: names as people say them, nearest the station first."""
        if not self.gaz.ok():
            return []
        out = []
        for h in self.gaz.find(q, kind="any", near=near, limit=8):
            pts = [pt for ln in h.get("lines") or [] for pt in ln] or [h["center"]]
            out.append({"name": h["name"], "kind": h["kind"], "class": h.get("class"), "county": h.get("county"),
                        "near": h.get("near"), "center": h["center"],
                        "bbox": [min(p_[0] for p_ in pts), min(p_[1] for p_ in pts), max(p_[0] for p_ in pts),
                                 max(p_[1] for p_ in pts)], "lines": h.get("lines") or []})
        return out

    def tick(self):
        """Every minute: the area map built if it is due."""
        try:
            self.auto_build()
        except Exception as e:  # noqa: BLE001 - shown in Settings → Maps
            print(f"maps: automatic build: {e}", flush=True)

    def needs_build(self) -> str:
        """Why the area map should be (re)built by itself, or "" (owner 2026-12-06: "Ensure that system loads the
        maps for the counties surrounding the users' grid square")."""
        c, w, a = self.cfg(), self.where(), self.area()
        if a and not (a.get("tiles") or {}).get("streets"):
            return "the area map was built before the dashboard map: its tiles are missing"
        if not c["auto"] or not w:
            return ""
        if not a:
            return f"no area map yet for {w['how']}"
        if c.get("auto_key") != w["key"]:
            return f"the station moved ({w['how']})"
        if sorted(map(tuple, a.get("counties") or [])) != sorted(self.counties()):
            return "the counties changed"
        return ""

    def auto_build(self) -> bool:
        """Build by itself when needed, GDAL is here, there is room, and no build ran in the last AUTO_RETRY_S (a
        failed download is tried again later, not every minute)."""
        why = self.needs_build()
        if not why or not find_gdal() or self.clock() - self._auto_at < AUTO_RETRY_S:
            return False
        if free_gb(self.st.data) < MIN_FREE_GB:
            return False                                      # said in Settings → Maps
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
        q = find_gdal()
        with self.lock:
            job = dict(self.job) if self.job else None
        c = self.cfg()
        w = self.where()
        a = self.area() or {}
        rec = self.received()
        return {"gdal": q, "counties": county_text(self.counties()), "extra": county_text([tuple(x) for x in c["extra"]]),
                "auto": c["auto"], "auto_counties": county_text([tuple(x) for x in c["auto_counties"]]),
                "auto_core": len(c.get("auto_core") or []), "auto_from": c.get("auto_from"), "auto_note": c.get("auto_note"),
                "where": (w or {}).get("how"), "stale": bool(c["auto"] and w and c.get("auto_key") != w["key"]),
                "built_for": a.get("counties"), "area": a or None, "job": job,
                "map": bool((a.get("tiles") or {}).get("streets")), "terrain": bool((a.get("tiles") or {}).get("terrain")),
                "zoom": {k: self.tile_zoom(k) for k in (a.get("tiles") or {})},
                "marks": len(self.marks()), "received": rec[:30], "pending": sum(1 for m in rec if m.get("state") == "pending"),
                "free_gb": round(free_gb(self.st.data), 1) if hasattr(self.st, "data") else None, "min_free_gb": MIN_FREE_GB,
                "where_at": self._where_at(), "needs": self.needs_build(),
                "finder": len(self.gaz.data()["entries"]) if self.gaz.ok() else 0}

    def _where_at(self):
        """[lon, lat] of the station for the map's "you are here": the coordinates in Settings, else the grid
        square's centre (marked as such)."""
        w = self.where()
        if not w:
            return None
        b = w["bounds"]
        return {"lon": round((b[0] + b[2]) / 2, 5), "lat": round((b[1] + b[3]) / 2, 5), "how": w["how"],
                "exact": w["how"].startswith("your coordinates")}

    def _publish(self):
        try:
            self.st.bus.publish("maps", {"maps": self.view()})
        except Exception:  # noqa: BLE001
            pass
