"""Maps (station/maps.py): the offline area map on the dashboard, received maps, Einstein's place finder and map files.
Owner 2026-12-06: "integrate a mapping capability into sidekick. Let the display be clean and easy to use ... auto
installation of GPS coord identified features ... received from an Einstein station" (QGIS removed); receiving rule:
a map that answers the station's own question goes on the map by itself, any other is accepted first.
Example area only (Springfield, IL); road names are made up."""
import json
import threading
from pathlib import Path

import pytest

from station import maps as M

ROOT = Path(__file__).resolve().parents[1]


# ----- the area
def test_counties_are_read_as_people_write_them():
    assert M.parse_counties("Sangamon, IL\nMenard County, Illinois; christian il") == \
        [("Sangamon", "IL"), ("Menard", "IL"), ("Christian", "IL")]
    assert M.parse_counties(["Dona Ana, New Mexico", "Wake County, North Carolina"]) == [("Dona Ana", "NM"), ("Wake", "NC")]
    assert M.parse_counties("Sangamon, IL\nSangamon IL") == [("Sangamon", "IL")]           # once
    with pytest.raises(ValueError, match="Sangamon"):
        M.parse_counties("Sangamon")                                                        # which state?
    with pytest.raises(ValueError):
        M.parse_counties("Sangamon, Narnia")
    assert M.county_where([("Prince George's", "MD")]) == "(NAME='Prince George''s' AND STUSPS='MD')"


def test_the_openstreetmap_extract_for_each_state():
    idx = {"features": [{"properties": {"id": "us/illinois", "parent": "us", "name": "Illinois",
                                        "urls": {"pbf": "https://example.invalid/illinois-latest.osm.pbf"}}},
                        {"properties": {"id": "illinois-x", "parent": "europe", "name": "Illinois",
                                        "urls": {"pbf": "https://example.invalid/wrong.osm.pbf"}}}]}
    assert M.geofabrik_urls(idx, ["IL"]) == {"IL": "https://example.invalid/illinois-latest.osm.pbf"}
    with pytest.raises(ValueError, match="Indiana"):
        M.geofabrik_urls(idx, ["IN"])


# ----- GDAL (the Windows wheel in the station's Python: osgeo\ holds the tools and their data)
def test_gdal_is_found_in_the_station_python_with_its_data(tmp_path, monkeypatch):
    osg = tmp_path / "site" / "osgeo"
    (osg / "data" / "gdal").mkdir(parents=True)
    (osg / "data" / "proj").mkdir(parents=True)
    (osg / "ogr2ogr.exe").write_text("")                                                 # Windows
    (osg / "ogr2ogr").write_text("")                                                     # (where the test runs)
    (tmp_path / "site" / "gdal-3.13.3.dist-info").mkdir()
    import importlib.util
    spec = type("S", (), {"submodule_search_locations": [str(osg)]})()
    monkeypatch.setattr(importlib.util, "find_spec", lambda n: spec if n == "osgeo" else None)
    q = M.find_gdal()
    assert q["bin"] == str(osg) and q["version"] == "3.13.3"
    env = M.gdal_env(q)
    assert env["PATH"].startswith(str(osg)) and env["GDAL_DATA"].endswith("gdal") and env["PROJ_DATA"].endswith("proj")


def test_no_qgis_left_and_the_installer_pins_gdal():
    assert not (ROOT / "station" / "qgis_plugin").exists()
    inst = (ROOT / "install" / "windows" / "install.ps1").read_text(encoding="utf-8")
    assert "qgis" not in inst.lower()
    assert "gdal-3.13.3-cp312-cp312-win_amd64.whl#sha256=ccb27ca0dfb2a7b108299ec9eaba6768e6d86d13b4cb4eef5e7aeb76a2aefec8" in inst
    for f in ("maplibre-gl.mjs", "maplibre-gl-worker.mjs", "maplibre-gl.css", "LICENSE.txt"):
        assert (ROOT / "station" / "static" / "vendor" / "maplibre" / f).stat().st_size > 1000
    for st in ("Regular", "Bold", "Italic"):
        assert (ROOT / "station" / "static" / "vendor" / "fonts" / f"Noto Sans {st}" / "0-255.pbf").exists()


def _fake_station(tmp_path, counties=()):
    class Bus:
        def __init__(self):
            self.sent = []

        def publish(self, k, d):
            self.sent.append((k, d))

    class St:
        def __init__(self):
            self.data = tmp_path / "data"
            self.bus = Bus()
            self.lock = threading.RLock()
            self.cfg = {"port": 8091}
            self.me = "W9XYZ"
            self.saved = {"maps": {"counties": [list(c) for c in counties]}}

        def _saved(self):
            return self.saved

        def _save(self, s):
            self.saved = s
    return St()


# ----- received maps
def _gj(tmp_path, name="closures.geojson", feats=None, **top):
    feats = feats if feats is not None else [
        {"type": "Feature", "properties": {"name": "Old Mill Road", "source": "map"},
         "geometry": {"type": "LineString", "coordinates": [[-89.65, 39.80], [-89.64, 39.81]]}},
        {"type": "Feature", "properties": {"name": "Gate", "source": "approximate"},
         "geometry": {"type": "Point", "coordinates": [-89.63, 39.79]}}]
    p = tmp_path / name
    p.write_text(json.dumps(dict({"type": "FeatureCollection", "features": feats}, **top)))
    return p


def test_a_received_map_is_read_and_checked(tmp_path):
    info = M.read_map(_gj(tmp_path, hamsidekick={"title": "Closed roads"}))
    assert info["title"] == "Closed roads" and info["count"] == 2 and info["approximate"] == 1
    assert info["kinds"] == ["LineString", "Point"] and info["bbox"] == [-89.65, 39.79, -89.63, 39.81]
    with pytest.raises(ValueError, match="earth"):                                          # lat, lon swapped
        M.read_map(_gj(tmp_path, "bad.geojson", [{"type": "Feature", "properties": {},
                                                 "geometry": {"type": "Point", "coordinates": [39.8, -189.6]}}]))
    gpx = tmp_path / "t.gpx"
    gpx.write_text('<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><wpt lat="39.8" lon="-89.6">'
                   '<name>Staging</name></wpt><trk><name>Route</name><trkseg><trkpt lat="39.81" lon="-89.61"/>'
                   '<trkpt lat="39.82" lon="-89.62"/></trkseg></trk></gpx>')
    g = M.read_map(gpx)
    assert g["count"] == 2 and g["kinds"] == ["Point", "LineString"] and g["format"] == "GPX"
    kml = tmp_path / "t.kml"
    kml.write_text('<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>Shelters</name><Placemark><name>A</name>'
                   '<Point><coordinates>-89.6,39.8,0</coordinates></Point></Placemark></Document></kml>')
    assert M.read_map(kml)["title"] == "Shelters"
    evil = tmp_path / "e.kml"
    evil.write_text('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><kml>&a;</kml>')
    with pytest.raises(ValueError, match="DOCTYPE"):
        M.read_map(evil)
    big = tmp_path / "big.geojson"
    big.write_bytes(b" " * (M.MAX_MAP_BYTES + 1))
    with pytest.raises(ValueError, match="KB"):
        M.read_map(big)
    with pytest.raises(ValueError, match="not a map"):
        M.read_map(tmp_path / "x.txt")


def test_receiving_rule_asked_goes_on_the_map_unasked_waits(tmp_path):
    st = _fake_station(tmp_path)
    m = M.Maps(st, clock=lambda: 1_800_000_000.0)
    src = _gj(tmp_path, "20261206-120000-K7ABC-closures.geojson", hamsidekick={"title": "Closed roads"})
    meta = m.intake(src, "K7ABC", asked=True)
    assert meta["peer"] == "K7ABC" and meta["title"] == "Closed roads" and meta["state"] == "shown"
    assert (st.data / "maps" / "received" / src.name).exists()
    side = json.loads((st.data / "maps" / "received" / (src.name + ".json")).read_text())
    assert side["count"] == 2 and side["inbox"] == src.name
    assert ("map", {"map": meta}) in st.bus.sent
    un = m.intake(_gj(tmp_path, "second.geojson"), "N0CALL")                 # not asked: waits for the operator
    assert un["state"] == "pending" and m.view()["pending"] == 1
    fc = m.features()                                                        # the map shows only the accepted one
    assert {f["properties"]["_map"] for f in fc["features"]} == {src.name}
    assert fc["features"][0]["properties"]["_peer"] == "K7ABC"
    assert len(m.features("second.geojson")["features"]) == 2               # a preview reads any
    m.act("second.geojson", "accept")
    assert m.view()["pending"] == 0 and len(m.features()["features"]) == 4
    m.act(src.name, "hide")
    assert {f["properties"]["_map"] for f in m.features()["features"]} == {"second.geojson"}
    m.act("second.geojson", "decline")
    assert not (m.received_dir() / "second.geojson").exists() and [r["name"] for r in m.received()] == [src.name]
    # the chat's "Show on map" after a decline: the inbox file comes back waiting for a decision, without the toast
    inbox = _gj(tmp_path, "20261210-101500-W9XYZ-3-Marks-test.geojson")
    m.intake(inbox, "W9XYZ-3")
    m.act(inbox.name, "decline")
    told = len(st.bus.sent)
    back = m.reopen(inbox)
    assert back["state"] == "pending" and back["peer"] == "W9XYZ-3" and not back["asked"] and m.view()["pending"] == 1
    assert not [k for k, _ in st.bus.sent[told:] if k == "map"]
    assert m.reopen(inbox)["state"] == "pending"                            # still there: left as it is
    m.act(inbox.name, "accept")
    assert m.reopen(inbox)["state"] == "shown"
    with pytest.raises(ValueError):
        m.reopen(tmp_path / "notes.txt")
    with pytest.raises(ValueError):
        m.act("../../operator.json", "accept")
    with pytest.raises(ValueError):
        m.act(src.name, "explode")
    assert m.intake(tmp_path / "notes.txt", "K7ABC") is None
    bad = tmp_path / "bad.geojson"
    bad.write_text("{not json")
    assert "error" in m.intake(bad, "K7ABC")


def test_received_files_become_geojson_for_the_map(tmp_path):
    gpx = tmp_path / "t.gpx"
    gpx.write_text('<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><wpt lat="39.8" lon="-89.6">'
                   '<name>Staging</name></wpt><trk><name>Route</name><trkseg><trkpt lat="39.81" lon="-89.61"/>'
                   '<trkpt lat="39.82" lon="-89.62"/></trkseg></trk></gpx>')
    fc = M.to_geojson(gpx)
    assert [f["geometry"]["type"] for f in fc["features"]] == ["Point", "MultiLineString"]
    assert fc["features"][0]["properties"]["name"] == "Staging"
    kml = tmp_path / "t.kml"
    kml.write_text('<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>A</name>'
                   '<Point><coordinates>-89.6,39.8,0</coordinates></Point></Placemark></Document></kml>')
    assert M.to_geojson(kml)["features"][0]["geometry"] == {"type": "Point", "coordinates": [-89.6, 39.8]}


def test_tiles_are_served_from_the_mbtiles_rows_counted_from_the_south(tmp_path):
    import sqlite3
    st = _fake_station(tmp_path)
    m = M.Maps(st)
    m.dir().mkdir(parents=True)
    db = sqlite3.connect(m.dir() / "streets-1.mbtiles")
    db.execute("CREATE TABLE tiles (zoom_level, tile_column, tile_row, tile_data)")
    db.execute("CREATE TABLE metadata (name, value)")
    db.executemany("INSERT INTO metadata VALUES (?,?)", [("minzoom", "5"), ("maxzoom", "14")])
    db.execute("INSERT INTO tiles VALUES (10, 250, 1023 - 380, ?)", (b"\x1f\x8bTILE",))
    db.commit()
    db.close()
    (m.dir() / "area.json").write_text(json.dumps({"counties": [], "tiles": {"streets": "streets-1.mbtiles"}}))
    assert m.tile("streets", 10, 250, 380) == b"\x1f\x8bTILE"
    assert m.tile("streets", 10, 250, 381) is None and m.tile("terrain", 1, 0, 0) is None
    assert m.tile_zoom("streets") == [5, 14]
    v = m.view()
    assert v["map"] is True and v["terrain"] is False and v["zoom"]["streets"] == [5, 14]


# ----- making a map for the air
def test_a_map_file_is_geojson_simplified_to_fit():
    wiggle = [[-89.6 + i * 0.0005, 39.8 + (0.0002 if i % 2 else 0)] for i in range(600)]
    items = [{"name": "Old Mill Road", "kind": "road", "source": "map", "status": "closed", "lines": [wiggle]},
             {"name": "Staging", "kind": "place", "source": "approximate", "point": [-89.61234567, 39.81234567]}]
    data, info = M.feature_collection(items, "Closed roads 12-06", "W9XYZ-15", area="Springfield, IL", now=1_800_000_000,
                                      budget=3000)
    d = json.loads(data)
    assert len(data) <= 3000 and info["tolerance_m"] > 0 and info["features"] == 2
    assert d["hamsidekick"]["from"] == "W9XYZ-15" and "OpenStreetMap" in d["hamsidekick"]["attribution"]
    assert d["features"][1]["geometry"]["coordinates"] == [-89.61235, 39.81235]             # 5 decimals
    assert d["features"][0]["properties"] == {"name": "Old Mill Road", "kind": "road", "source": "map", "status": "closed"}
    small, info2 = M.feature_collection(items[1:], "x", "W9XYZ-15")
    assert info2["tolerance_m"] == 0
    assert M.slug("Closed roads: 12/06!") == "Closed-roads-12-06"


def _names(tmp_path):
    counties = {"features": [{"properties": {"NAME": "Sangamon", "STUSPS": "IL"}, "geometry": {
        "type": "Polygon", "coordinates": [[[-89.9, 39.6], [-89.3, 39.6], [-89.3, 40.0], [-89.9, 40.0], [-89.9, 39.6]]]}}]}
    road = lambda name, coords, hw="unclassified": {"properties": {"name": name, "highway": hw}, "geometry": {
        "type": "LineString", "coordinates": coords}}
    parts = {"roads": [road("Old Mill Road", [[-89.70, 39.80], [-89.69, 39.80]]),
                       road("Old Mill Road", [[-89.69, 39.80], [-89.68, 39.81]]),         # the same stretch, joined
                       road("Old Mill Road", [[-89.40, 39.70], [-89.39, 39.70]]),         # another one far away
                       road("Ridgeline Road", [[-89.50, 39.90], [-89.49, 39.91]], "track"),
                       road("North Ridge Line Lane", [[-89.55, 39.92], [-89.54, 39.92]]),
                       road("Faraway Road", [[-90.5, 39.1], [-90.4, 39.1]])],
             "places": [{"properties": {"name": "Springfield", "place": "city"},
                         "geometry": {"type": "Point", "coordinates": [-89.65, 39.80]}},
                        {"properties": {"name": "Rochester", "place": "village"},
                         "geometry": {"type": "Point", "coordinates": [-89.53, 39.75]}}],
             "poi": [{"properties": {"name": "Memorial Hospital", "kind": "medical"},
                      "geometry": {"type": "Point", "coordinates": [-89.66, 39.81]}}]}
    d = M.build_names(parts, counties)
    p = tmp_path / "names.json"
    p.write_text(json.dumps(d))
    return M.Gazetteer(p), d


def test_names_join_a_roads_pieces_and_know_county_and_town(tmp_path):
    g, d = _names(tmp_path)
    mills = [e for e in d["entries"] if e["name"] == "Old Mill Road"]
    assert len(mills) == 2                                     # two separate stretches of the same name
    a = next(e for e in mills if e["center"][0] < -89.6)
    assert len(a["lines"]) == 2 and a["county"] == "Sangamon, IL" and a["near"] == "Springfield" and a["len_km"] > 1.5
    far = next(e for e in d["entries"] if e["name"] == "Faraway Road")
    assert far["county"] == ""


def test_the_finder_matches_names_as_people_say_them(tmp_path):
    g, _ = _names(tmp_path)
    assert g.find("Old Mill Rd", kind="road", near="Springfield")[0]["near"] == "Springfield"   # nearer first
    assert g.find("old mill", near="Rochester")[0]["center"][0] > -89.5
    assert g.find("Ridge Line Road", kind="road")[0]["name"] == "Ridgeline Road"   # run together, exact before partial
    assert g.find("Ridgeline")[0]["name"] == "Ridgeline Road"
    assert g.find("Memorial Hospital", kind="facility")[0]["kind"] == "facility"
    assert g.find("Gnome Road") == [] and g.find("") == []
    assert g.find("Faraway Road")[0]["county"] == ""                              # found, but outside the area


def _setup_einstein(tmp_path):
    from tests.test_einstein import _setup
    return _setup(tmp_path)


def test_einstein_finds_on_the_map_and_sends_a_map_file(tmp_path):
    from station import einstein as E
    st, rid, m, clk, e = _setup_einstein(tmp_path)
    t = E.Tools(e, rid, "K7ABC", {"log": [], "asker_class": "general", "owner": False})
    assert "no offline area map" in t.t_find_on_map(["Old Mill Road"])           # never a guess
    g, _ = _names(tmp_path)
    st.maps.gaz = g
    (st.maps.dir()).mkdir(parents=True, exist_ok=True)
    (st.maps.dir() / "area.json").write_text(json.dumps({"counties": [["Sangamon", "IL"]]}))
    names = [s["function"]["name"] for s in E.Tools(e, rid, "K7ABC", {"log": [], "asker_class": "general",
                                                                      "owner": False}).specs]
    assert "find_on_map" in names and "make_map" in names
    spec = next(s for s in t.specs if s["function"]["name"] == "find_on_map")
    out = t.t_find_on_map(["Old Mill Rd", "Gnome Road"], kind="road", near="Springfield")
    assert "m1: Old Mill Road at 39.81000, -89.68000" in out and "Gnome Road: not on this station's map" in out
    assert "Sangamon, IL" in out and "near Springfield" in out
    assert "m9" not in out
    r = t.t_make_map("Closed roads 12-06", [{"ref": "m1", "note": "gate at the north end", "status": "closed"},
                                           {"ref": "", "name": "Staging", "lat": 39.79, "lon": -89.62, "note": "",
                                            "status": ""}])
    assert "made file f1: Closed-roads-12-06.geojson" in r and "1 approximate" in r
    d = json.loads(t.files["f1"]["data"])
    assert [f["properties"]["source"] for f in d["features"]] == ["map", "approximate"]
    assert d["features"][0]["properties"]["status"] == "closed" and d["hamsidekick"]["from"] == e.call(rid)
    bad = t.run("make_map", json.dumps({"title": "x", "items": [{"ref": "m77", "name": "", "lat": 0, "lon": 0,
                                                                  "note": "", "status": ""}]}))
    assert "nothing to put on the map" in bad and "m77 is not a find_on_map id" in bad
    assert "no lat, lon" in t.t_make_map("x", [{"ref": "", "name": "Null Island", "lat": 0, "lon": 0, "note": "",
                                                "status": ""}])
    # owner 2026-12-07: "failed to produce the file on the last two inquiries": the model put call signs in ref for
    # repeaters (not on the area map) with coordinates from a named source; one such item refused the whole map
    r = t.t_make_map("Repeaters 12-07", [
        {"ref": "K7ABC", "name": "Hilltop repeater", "lat": 39.85, "lon": -89.70,
         "note": "146.940 MHz, -0.600 offset, tone 103.5 Hz (RepeaterBook)", "status": ""},
        {"ref": "m1", "name": "", "lat": 0, "lon": 0, "note": "", "status": "closed"},
        {"ref": "W9XYZ", "name": "Lost repeater", "lat": 0, "lon": 0, "note": "", "status": ""}])
    assert "made file f2" in r and "Left out (no usable place): Lost repeater (W9XYZ is not a find_on_map id)" in r
    d = json.loads(t.files["f2"]["data"])
    hill = next(f for f in d["features"] if f["properties"]["name"] == "Hilltop repeater")
    assert hill["properties"]["source"] == "approximate" and hill["geometry"]["coordinates"] == [-89.7, 39.85]
    assert "-0.600 offset" in hill["properties"]["note"] and len(d["features"]) == 2
    assert "offset and tone" in next(s_ for s_ in t.specs if s_["function"]["name"] == "make_map")["function"]["description"]
    assert t.problems and t.problems[0].startswith("make_map: nothing to put on the map")
    assert ".geojson" in E.SAFE_EXT
    assert "Sangamon County, IL" in spec["function"]["description"] or "Sangamon" in t._coverage()
    assert "never estimate" in E.SYSTEM


def test_a_map_arriving_over_vara_goes_to_maps(tmp_path, monkeypatch):
    from tests.test_varachan import _chan, _link
    st, m, v, clk = _chan(tmp_path)
    got = []
    monkeypatch.setattr(st.maps, "intake", lambda path, peer, asked=False: got.append((Path(path).name, peer, asked)))
    _link(m, v, "K7ABC")
    p = m.dir() / "inbox" / "20261206-120000-K7ABC-roads.geojson"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}")
    m._event("file_received", {"peer": "K7ABC", "name": "roads.geojson", "path": str(p), "size": 2})
    for _ in range(50):
        if got:
            break
        threading.Event().wait(0.02)
    assert got == [(p.name, "K7ABC", False)]                     # nothing asked of K7ABC: it waits to be accepted
    th = m.chan.load()["threads"]["K7ABC"]
    assert th[-1]["map"] is True
    with m.chan.lock:                                            # Einstein answered K7ABC here: that is not OUR question
        d = m.chan.load()
        d["threads"]["K7ABC"].append({"id": "e1", "dir": "out", "kind": "chat", "text": "an answer", "at": clk.t,
                                      "status": "delivered", "by": "einstein"})
        m.chan.save(d)
    got.clear()
    e = p.with_name("20261206-120500-K7ABC-marks.geojson")
    e.write_text("{}")
    m._event("file_received", {"peer": "K7ABC", "name": "marks.geojson", "path": str(e), "size": 2})
    for _ in range(50):
        if got:
            break
        threading.Event().wait(0.02)
    assert got == [(e.name, "K7ABC", False)]                     # still waits for Accept
    m.chan.send("K7ABC", "Which roads are closed? Send me a map")    # we asked: its answer goes on the map by itself
    got.clear()
    q = p.with_name("20261206-121000-K7ABC-roads2.geojson")
    q.write_text("{}")
    m._event("file_received", {"peer": "K7ABC", "name": "roads2.geojson", "path": str(q), "size": 2})
    for _ in range(50):
        if got:
            break
        threading.Event().wait(0.02)
    assert got == [(q.name, "K7ABC", True)]


def test_build_writes_layers_into_one_geopackage_and_says_what_is_missing(tmp_path, monkeypatch):
    st = _fake_station(tmp_path, counties=[("Sangamon", "IL")])
    calls, made = [], set()
    county = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {
        "NAME": "Sangamon", "STUSPS": "IL", "GEOID": "17167"}, "geometry": {"type": "Polygon", "coordinates": [
            [[-89.9, 39.6], [-89.3, 39.6], [-89.3, 40.0], [-89.9, 40.0], [-89.9, 39.6]]]}}]}

    def runner(args, env, check=True):
        calls.append(args)
        if "-so" in args:                                       # ogrinfo: does the layer exist?
            return 0 if args[-1] in made else 1
        if "-f" in args and args[args.index("-f") + 1] == "GeoJSON":
            out = Path(args[args.index("-f") + 2])
            out.write_text(json.dumps(county if out.name == "counties.geojson" else {"features": []}))
        if "-nln" in args:
            made.add(args[args.index("-nln") + 1])
            Path(args[args.index("-f") + 2]).touch()
        if "-f" in args and args[args.index("-f") + 1] == "MBTiles":
            Path(args[args.index("-f") + 2]).touch()
            calls.append(["CONF", json.loads(Path(args[args.index("-dsco") + 1][5:]).read_text())])
        return 0

    def fetch(url, dest):
        dest.write_text(json.dumps({"features": [{"properties": {"parent": "us", "name": "Illinois", "urls": {
            "pbf": "https://example.invalid/illinois-latest.osm.pbf"}}}]}) if "index" in url else "pbf")
    m = M.Maps(st, runner=runner, fetch=fetch)
    monkeypatch.setattr(M, "find_gdal", lambda: {"bin": "b", "version": "3.13.3", "data": ""})
    monkeypatch.setattr(M, "gdal_env", lambda q: {})
    monkeypatch.setattr(m, "_terrain", lambda *a: (_ for _ in ()).throw(ValueError("no USGS elevation for this area")))
    m._build_steps([("Sangamon", "IL")], {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
    writes = [a for a in calls if "-nln" in a and "-sql" in a and not any(str(x).endswith("tiles.gpkg") for x in a)]
    assert writes and all("-update" in a for a in writes)        # never a fresh file over the earlier layers
    first_roads = next(a for a in writes if a[a.index("-nln") + 1] == "roads")
    assert "LINESTRING" in first_roads
    later_poi = [a for a in writes if a[a.index("-nln") + 1] == "poi"]
    assert "-append" in later_poi[-1]                             # poi_areas join the poi layer
    area = m.area()
    assert area["counties"] == [["Sangamon", "IL"]] and area["gpkg"].startswith("area-")
    assert area["terrain"] is None and "no USGS elevation" in area["terrain_error"]   # the street map still built
    assert (st.data / "maps" / "names.json").exists()
    assert area["tiles"]["streets"].startswith("streets-") and (st.data / "maps" / area["tiles"]["streets"]).exists()
    assert "terrain" not in area["tiles"]                         # no relief: no terrain tiles
    conf = next(c[1] for c in calls if c[0] == "CONF")
    assert conf["roads_main"]["minzoom"] < conf["roads_minor"]["minzoom"]   # small roads only when zoomed in
    assert not any("tiles.gpkg" in str(x) for x in (st.data / "maps").iterdir())
    bad = _fake_station(tmp_path / "b", counties=[("Nowhere", "IL")])
    m2 = M.Maps(bad, runner=runner, fetch=fetch)
    with pytest.raises(ValueError, match="Nowhere, IL"):
        m2._build_steps([("Nowhere", "IL")], {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})


def test_settings_and_routes(tmp_path):
    st = _fake_station(tmp_path)
    m = M.Maps(st)
    v = m.settings({"extra": "Sangamon, IL\nMenard, IL"})
    assert v["extra"] == "Sangamon, IL\nMenard, IL" and v["counties"] == v["extra"]
    with pytest.raises(ValueError):
        m.settings({"extra": "Sangamon"})
    e = M.Maps(_fake_station(tmp_path / "e"))                  # automatic, but no grid square and nothing typed
    with pytest.raises(ValueError, match="grid square"):
        e.build()
    e.settings({"auto": False})
    with pytest.raises(ValueError, match="counties first"):
        e.build()
    srv = (ROOT / "station" / "server.py").read_text(encoding="utf-8")
    for r in ("/api/maps\"", "/api/maps/settings", "/api/maps/build", "/api/maps/received", "/api/maps/tiles/",
              "/api/maps/features", "/api/maps/find", "/vendor/maplibre/", "/maps/fonts/"):
        assert r in srv


# ----- the counties around the station's grid square (owner 2026-12-06: "Ensure that system loads the maps for the
# counties surrounding the users' grid square")
def test_grid_square_bounds():
    assert M.grid_bounds("EM59") == [-90, 39, -88, 40]
    b = M.grid_bounds("EM59et")
    assert b[0] < -89.6437 < b[2] and b[1] < 39.8017 < b[3] and round(b[2] - b[0], 4) == round(2 / 24, 4)
    assert M.grid_bounds("em59ET") == b and M.grid_bounds("ZZ99") is None and M.grid_bounds("") is None


def _around_runner(rows):
    calls = []

    def runner(args, env, check=True):
        calls.append(args)
        out = Path(args[args.index("-f") + 2])
        out.write_text("NAME,STUSPS,GEOID,core\n" + "".join(f"{n},{s},{g},{c}\n" for n, s, g, c in rows))
        return 0
    return runner, calls


def test_the_area_is_the_counties_around_the_grid_square_plus_any_typed(tmp_path, monkeypatch):
    st = _fake_station(tmp_path)
    st.saved["operator"] = {"grid": "EM59et"}
    runner, calls = _around_runner([("Sangamon", "IL", "17167", 1), ("Menard", "IL", "17129", 0),
                                    ("Christian", "IL", "17021", 0)])
    m = M.Maps(st, runner=runner, fetch=lambda u, d: d.write_text("zip"))
    w = m.where()
    assert w["how"] == "grid square EM59et" and w["key"] == "EM59et"
    q = {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"}
    r = m.counties_around(q)
    assert r["core"] == [("Sangamon", "IL")] and r["counties"][1:] == [("Menard", "IL"), ("Christian", "IL")]
    sql = calls[-1][calls[-1].index("-sql") + 1]
    assert "BuildMbr(-89.666667, 39.791667, -89.583333, 39.833333" in sql and "ST_Intersects(a.geometry, b.geometry)" in sql
    m.settings({"extra": "Morgan, IL\nSangamon, IL"})
    assert m.counties() == [("Sangamon", "IL"), ("Menard", "IL"), ("Christian", "IL"), ("Morgan", "IL")]
    v = m.view()
    assert v["where"] == "grid square EM59et" and not v["stale"] and v["auto_from"] == "grid square EM59et"
    st.saved["operator"]["grid"] = "EM58"                      # moved: the automatic counties are out of date
    assert m.view()["stale"]
    st.saved["operator"].update(lat=39.80, lon=-89.64)         # typed coordinates win over the grid square
    assert m.where()["how"].startswith("your coordinates")
    m.settings({"auto": False})
    assert m.counties() == [("Morgan", "IL"), ("Sangamon", "IL")]


def test_too_many_neighbours_keeps_the_touching_counties(tmp_path):
    st = _fake_station(tmp_path)
    st.saved["operator"] = {"grid": "EM59"}
    rows = [(f"C{i}", "IL", str(i), 1 if i < 12 else 0) for i in range(50)]
    m = M.Maps(st, runner=_around_runner(rows)[0], fetch=lambda u, d: d.write_text("zip"))
    r = m.counties_around({"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
    assert len(r["counties"]) == 12 and r["note"]
    with pytest.raises(ValueError, match="no US county"):
        M.Maps(st, runner=_around_runner([("X", "IL", "1", 0)])[0], fetch=lambda u, d: None).counties_around(
            {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})


def test_the_area_map_builds_by_itself_for_the_grid_square(tmp_path, monkeypatch):
    now = [1_800_000_000.0]
    st = _fake_station(tmp_path)
    m = M.Maps(st, clock=lambda: now[0])
    built = []
    monkeypatch.setattr(m, "build", lambda: built.append(now[0]) or {})
    monkeypatch.setattr(M, "find_gdal", lambda: {"bin": "b", "version": "3.13.3", "data": ""})
    monkeypatch.setattr(M, "free_gb", lambda p: 100.0)
    assert m.needs_build() == "" and not m.auto_build()        # no grid square: nothing to centre on
    st.saved["operator"] = {"grid": "EM59et"}
    st.busy_for_maps = lambda: "a net starts soon"
    assert "no area map yet" in m.needs_build() and not m.auto_build() and not built   # never beside a net
    st.busy_for_maps = lambda: ""
    assert "no area map yet" in m.needs_build() and m.auto_build() and len(built) == 1
    assert not m.auto_build()                                    # failed or still running: not again every minute
    now[0] += M.AUTO_RETRY_S + 1
    m.dir().mkdir(parents=True, exist_ok=True)
    (m.dir() / "area-1.gpkg").write_text("")
    (m.dir() / "area.json").write_text(json.dumps({"gpkg": "area-1.gpkg", "counties": [["Sangamon", "IL"]]}))
    st.saved["maps"].update(auto_key="EM59et", auto_counties=[["Sangamon", "IL"]])
    assert "tiles are missing" in m.needs_build()                 # a map built for QGIS: rebuilt for the dashboard
    (m.dir() / "area.json").write_text(json.dumps({"gpkg": "area-1.gpkg", "counties": [["Sangamon", "IL"]],
                                                   "tiles": {"streets": "streets-1.mbtiles"}}))
    assert m.needs_build() == "" and not m.auto_build()
    st.saved["operator"]["grid"] = "EM58"
    assert "moved" in m.needs_build() and m.auto_build()
    st.saved["maps"].update(auto=False)
    assert m.needs_build() == ""
    monkeypatch.setattr(M, "free_gb", lambda p: M.MIN_FREE_GB - 1)
    st.saved["maps"].update(auto=True)
    now[0] += M.AUTO_RETRY_S + 1
    assert not m.auto_build()                                    # a nearly full disk: never filled by a map
    with pytest.raises(ValueError, match="GB free"):
        M.Maps.build(m)
    monkeypatch.setattr(M, "free_gb", lambda p: 100.0)
    monkeypatch.setattr(M, "find_gdal", lambda: None)
    assert not m.auto_build()                                    # no GDAL: nothing to build with


# ----- terrain (owner 2026-12-06: "a higher quality map with some terrain relief")
def test_the_usgs_elevation_squares_for_an_area():
    assert M.dem_tiles([-89.9, 39.6, -89.3, 40.0]) == ["n40w090"]
    assert M.dem_tiles([-90.2, 39.6, -88.5, 40.3]) == ["n40w091", "n40w090", "n40w089",
                                                       "n41w091", "n41w090", "n41w089"]
    assert M.dem_tiles([10.0, 45.0, 11.0, 46.0]) == []                  # not the US


def test_terrain_makes_relief_tint_and_contours(tmp_path):
    calls = []

    def runner(args, env, check=True):
        calls.append(args)
        name = Path(args[0]).stem
        out = args[1] if name == "gdalbuildvrt" else (args[4] if args[1] == "color-relief" else args[3]) if name == "gdaldem" else \
            args[-1] if name in ("gdalwarp", "gdal_contour") else None
        if out:
            Path(out).write_text("x")
        return 0
    got = []
    m = M.Maps(_fake_station(tmp_path), runner=runner,
               fetch=lambda u, d: (got.append(u), d.write_text("tif")) if "n40w090" in u else (_ for _ in ()).throw(OSError("404")))
    work = tmp_path / "w"
    work.mkdir()
    gp = work / "area.gpkg"
    q = {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"}
    t = m._terrain(work, tmp_path / "cache", [-90.2, 39.6, -89.3, 39.9], gp, {}, q)
    assert t["hillshade"].exists() and t["tint"].exists() and t["contour_ft"] == 200 and t["missing"] == ["n40w091"]
    assert got == ["https://prd-tnm.s3.amazonaws.com/StagedProducts/Elevation/1/TIFF/current/n40w090/USGS_1_n40w090.tif"]
    hs = next(c for c in calls if c[:2] == ["gdaldem", "hillshade"])
    assert "-multidirectional" in hs and float(hs[hs.index("-z") + 1]) > 1.2        # Mercator: heights scaled with it
    con = next(c for c in calls if c[0] == "gdal_contour")
    assert con[con.index("-i") + 1] == "60.96"                                        # 200 ft
    sql = next(c for c in calls if c[0] == "ogr2ogr")
    assert "elev_ft" in sql[sql.index("-sql") + 1] and str(gp) in sql
    calls.clear()
    m._terrain(work, tmp_path / "cache", [-90.2, 39.6, -89.3, 39.9], gp, {}, q)
    assert len(got) == 1                                                              # kept: not downloaded again
    with pytest.raises(ValueError, match="no USGS elevation"):
        M.Maps(_fake_station(tmp_path / "z"), runner=runner, fetch=lambda u, d: (_ for _ in ()).throw(OSError())) \
            ._terrain(work, tmp_path / "z" / "cache", [10, 45, 11, 46], gp, {}, q)


def test_every_received_place_keeps_its_label_on_the_map():
    # owner 2026-12-07: "All of the repeaters should have frequency, offsets and tones. Only some of them do": labels
    # that overlapped were dropped (two repeaters on one site; neighbours 1.4 km apart) and notes were cut at 48 chars
    page = (ROOT / "station" / "static" / "index.html").read_text(encoding="utf-8")
    assert "function mapSites(fc,zoom)" in page and 'map.on("zoomend",()=>{mapRegroup("received");mapRegroup("preview")});' in page
    assert '"text-variable-anchor":' in page and ',0,48]' not in page
    assert '.sort((a,b)=>d(a)-d(b))[0];' in page                     # a place joins the NEAREST label


# ----- the operator's own marks (Phase 2): mark a point, draw a line or an area, send them to a station
def _mk(m, name, t, c, **kw):
    return m.save_mark(dict({"name": name, "geometry": {"type": t, "coordinates": c}}, **kw))["mark"]


def test_marks_are_points_lines_and_areas_kept_on_this_pc(tmp_path):
    st = _fake_station(tmp_path)
    m = M.Maps(st, clock=lambda: 1_800_000_000.0)
    assert m.marks() == [] and m.view()["marks"] == 0
    pt = _mk(m, "  Staging   area ", "Point", [-89.6437, 39.8017], note="Bring water")
    ln = _mk(m, "Detour", "LineString", [[-89.65, 39.80], [-89.64, 39.81], [-89.63, 39.81]], status="open")
    ar = _mk(m, "Flooded", "Polygon", [[[-89.66, 39.78], [-89.65, 39.78], [-89.65, 39.79]]])
    assert pt["name"] == "Staging area" and pt["kind"] == "point" and pt["note"] == "Bring water"
    assert ln["kind"] == "line" and ln["status"] == "open"
    ring = ar["geometry"]["coordinates"][0]
    assert ar["kind"] == "area" and ring[0] == ring[-1] and len(ring) == 4             # the ring is closed here
    assert [x["id"] for x in M.Maps(st).marks()] == [pt["id"], ln["id"], ar["id"]]      # kept: a new Maps reads them
    fc = m.marks_geojson()
    assert [f["properties"]["kind"] for f in fc["features"]] == ["point", "line", "area"]
    assert fc["features"][0]["properties"]["id"] == pt["id"]
    # change the name and note without the shape; then move it
    m.save_mark({"id": pt["id"], "name": "Staging", "note": ""})
    assert m.marks()[0]["geometry"]["coordinates"] == [-89.6437, 39.8017] and m.marks()[0]["name"] == "Staging"
    m.save_mark({"id": pt["id"], "name": "Staging", "geometry": {"type": "Point", "coordinates": [-89.6, 39.7]}})
    assert m.marks()[0]["geometry"]["coordinates"] == [-89.6, 39.7]
    m.delete_mark(ln["id"])
    assert len(m.marks()) == 2
    with pytest.raises(ValueError, match="not on this station"):
        m.delete_mark(ln["id"])


def test_a_mark_is_moved_and_reshaped_and_keeps_what_it_is(tmp_path):
    """Move / reshape (2026-12-08): a new shape for the same id keeps its id, name, note and status; a line keeps 2
    points, an area 3; a place stays a place."""
    st = _fake_station(tmp_path)
    m = M.Maps(st, clock=lambda: 1_800_000_000.0)
    ln = _mk(m, "Detour", "LineString", [[-89.65, 39.80], [-89.64, 39.81]], status="open", note="One lane")
    ar = _mk(m, "Flooded", "Polygon", [[[-89.66, 39.78], [-89.65, 39.78], [-89.65, 39.79]]])
    new = [[-89.651, 39.801], [-89.645, 39.805], [-89.64, 39.81]]                  # a point added, one moved
    got = m.save_mark({"id": ln["id"], "name": "Detour", "note": "One lane", "status": "open",
                       "geometry": {"type": "LineString", "coordinates": new}})["mark"]
    assert got["id"] == ln["id"] and got["geometry"]["coordinates"] == new
    assert (got["name"], got["note"], got["status"], got["kind"]) == ("Detour", "One lane", "open", "line")
    ring = [[-89.67, 39.77], [-89.65, 39.77], [-89.65, 39.80], [-89.67, 39.80]]
    got = m.save_mark({"id": ar["id"], "name": "Flooded", "geometry": {"type": "Polygon", "coordinates": [ring]}})["mark"]
    assert got["geometry"]["coordinates"][0] == ring + [ring[0]] and [x["id"] for x in m.marks()] == [ln["id"], ar["id"]]
    with pytest.raises(ValueError, match="at least 2"):
        m.save_mark({"id": ln["id"], "name": "Detour", "geometry": {"type": "LineString", "coordinates": [new[0]]}})
    with pytest.raises(ValueError, match="at least 3"):
        m.save_mark({"id": ar["id"], "name": "Flooded", "geometry": {"type": "Polygon", "coordinates": [ring[:2]]}})
    with pytest.raises(ValueError, match="a line stays a line"):
        m.save_mark({"id": ln["id"], "name": "Detour", "geometry": {"type": "Point", "coordinates": [-89.6, 39.7]}})
    assert m.marks()[0]["geometry"]["coordinates"] == new                           # a refused change keeps the old


def test_a_mark_is_checked(tmp_path):
    m = M.Maps(_fake_station(tmp_path))
    for body, why in [({"name": "", "geometry": {"type": "Point", "coordinates": [-89.6, 39.8]}}, "name"),
                      ({"name": "x", "geometry": {"type": "Point", "coordinates": [39.8, -189.6]}}, "outside the earth"),
                      ({"name": "x", "geometry": {"type": "Point", "coordinates": [0, 0]}}, "outside the earth"),
                      ({"name": "x", "geometry": {"type": "LineString", "coordinates": [[-89.6, 39.8]]}}, "2 points"),
                      ({"name": "x", "geometry": {"type": "Polygon", "coordinates": [[[-89.6, 39.8], [-89.5, 39.8],
                                                                                      [-89.6, 39.8]]]}}, "3 points"),
                      ({"name": "x", "geometry": {"type": "MultiPoint", "coordinates": []}}, "point, a line or an area"),
                      ({"name": "x", "geometry": {"type": "LineString", "coordinates": [[-89.6 + i / 1e4, 39.8]
                                                                                         for i in range(501)]}}, "at most"),
                      ({"id": "nosuch", "name": "x"}, "not on this station")]:
        with pytest.raises(ValueError, match=why):
            m.save_mark(body)
    assert m.marks() == []


def test_marks_go_as_the_same_map_file_einstein_sends_and_the_other_station_takes_it(tmp_path):
    st = _fake_station(tmp_path / "a")
    m = M.Maps(st, clock=lambda: 1_800_000_000.0)
    with pytest.raises(ValueError, match="choose the marks"):
        m.marks_file([])
    pt = _mk(m, "Staging", "Point", [-89.6437, 39.8017], note="Bring water")
    ar = _mk(m, "Flooded", "Polygon", [[[-89.66, 39.78], [-89.65, 39.78], [-89.65, 39.79]]], status="closed")
    _mk(m, "Not this one", "Point", [-89.62, 39.79])
    name, data, info = m.marks_file([pt["id"], ar["id"]], "Staging and flooding")
    assert name == "Staging-and-flooding.geojson" and info["features"] == 2
    d = json.loads(data)
    assert d["hamsidekick"]["title"] == "Staging and flooding" and d["hamsidekick"]["from"] == "W9XYZ"
    assert "source=marked" in d["hamsidekick"]["how"]
    assert [f["geometry"]["type"] for f in d["features"]] == ["Point", "Polygon"]
    assert all(f["properties"]["source"] == "marked" for f in d["features"])
    assert d["features"][1]["properties"]["status"] == "closed"
    assert d["features"][1]["geometry"]["coordinates"][0][0] == d["features"][1]["geometry"]["coordinates"][0][-1]
    assert m.marks_file([pt["id"]])[0] == "Staging.geojson"                                 # one mark: its name
    # the other station: not asked for, so it waits for Accept; then it is on its map
    f = tmp_path / name
    f.write_bytes(data)
    other = M.Maps(_fake_station(tmp_path / "b"), clock=lambda: 1_800_000_100.0)
    got = other.intake(f, peer="W9XYZ-7", asked=False)
    assert got["state"] == "pending" and got["count"] == 2 and got["kinds"] == ["Point", "Polygon"]
    other.act(name, "accept")
    assert [x["properties"]["name"] for x in other.features()["features"]] == ["Staging", "Flooded"]


def test_marks_that_cannot_fit_one_file_are_refused(tmp_path):
    m = M.Maps(_fake_station(tmp_path))
    for i in range(40):
        _mk(m, f"Spot {i}", "Point", [-89.6 + i / 100, 39.8], note="x" * 290)
    with pytest.raises(ValueError, match="send fewer"):
        m.marks_file([], budget=4096)


def test_the_map_window_can_mark_draw_and_send():
    page = (ROOT / "station" / "static" / "index.html").read_text(encoding="utf-8")
    for needle in ('id="mapMark"', "/api/maps/marks", "/api/maps/marks/file", '"csend"', "My marks"):
        assert needle in page
    # Move / reshape (2026-12-08): handles, a point between two, remove, move all, undo; Esc stops marking, not the map
    for needle in ('data-mka="reshape"', "function mkEditStart(", 'data-mkd="mode-${m}"', 'md("remove","Remove points")', 'md("all","Move all")',
                   'data-mkd="eundo"', 'id:"draft-mid"', 'map.on("touchstart",mkDown)', 'map.on("contextmenu"',
                   '$("mapDlg").addEventListener("cancel"'):
        assert needle in page


def test_a_map_label_is_the_name_and_one_identifier():
    """Owner 2026-12-07: "just display the name and possibly a significant identifier on the map, let all of the
    additional detail be displayed when the object is clicked on ... the location name (e.g. Water Tower) and the call
    sign (e.g. W9XYZ)". Earlier the same day four repeater maps made one label a column of notes down the map.
    Runs the page's own mapSites in node."""
    import json
    import shutil
    import subprocess
    node = shutil.which("node") or "/opt/homebrew/bin/node"
    if not Path(node).exists():
        pytest.skip("node is not installed")
    page = (ROOT / "station" / "static" / "index.html").read_text(encoding="utf-8")
    i = page.index("function mapSites(fc,zoom)")
    src = page[i:page.index("function mapSet(", i)]

    def pt(props, dx=0.0):
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [-89.6437 + dx, 39.8017]},
                "properties": props}
    feats = [pt({"name": "Water Tower", "ident": "W9XYZ", "note": "146.940 MHz, -0.600 offset, tone 103.5 Hz"}),
             pt({"name": "Water Tower W9XYZ 146.940 MHz", "note": "146.940 MHz, -0.600 offset"}, 0.001),  # older files
             pt({"name": "Springfield tower (W9XYZ 146.940-)"}, 0.002),
             pt({"name": "Fire station (K7ABC repeater)", "note": "444.100 MHz +5 MHz 88.5 Hz"}, 0.001),
             pt({"name": "Mesh node 3", "note": "910.525 MHz"}, 0.001)]
    feats += [pt({"name": f"Node {n}", "note": "mesh node; 910.525 MHz"}, 0.001 * n) for n in range(6)]

    def run(fc, js):
        return json.loads(subprocess.run([node, "-e", src + f"\nconst fc={json.dumps(fc)};console.log(JSON.stringify({js}))"],
                                         capture_output=True, text=True, check=True).stdout)
    labels = run({"features": feats}, "fc.features.map(f=>mapLabel(f.properties))")
    assert labels[:4] == ["Water Tower · W9XYZ", "Water Tower · W9XYZ", "Springfield tower · W9XYZ",
                          "Fire station · K7ABC"]
    assert labels[4] == "Mesh node 3"                                    # no call sign: the name alone
    out = run({"type": "FeatureCollection", "features": feats}, "mapSites(fc,10).features.map(f=>f.properties.label)")
    assert len(out) == 1
    lab = out[0].split("\n")
    assert sum("W9XYZ" in x for x in lab) == 1                          # one call sign at a spot: one line
    assert not any("MHz" in x or "tone" in x for x in lab)              # details only in the click pop-up
    assert len(lab) == 6 and lab[-1] == "+4 more: zoom in or click"
    assert '["ID",p.ident]' in page
    # a status is not an identifier (on the air 2026-12-09: "<road> · Closed" on every road, merged into one line)
    roads = [pt({"name": n, "ident": "Closed", "status": "closed"}, 0.0001 * i) for i, n in enumerate(("Mill Road", "Gate Road"))]
    roads.append(pt({"name": "Canyon Road", "ident": "SR-30", "status": "closed"}, 0.0003))
    assert run({"features": roads}, "fc.features.map(f=>mapLabel(f.properties))") == ["Mill Road", "Gate Road", "Canyon Road · SR-30"]
    lab = run({"type": "FeatureCollection", "features": roads}, "mapSites(fc,10).features.map(f=>f.properties.label)")
    assert lab == ["Mill Road\nGate Road\nCanyon Road · SR-30"]


def test_a_map_file_keeps_each_places_identifier():
    import json
    data, _ = M.feature_collection([{"name": "Water Tower", "ident": "W9XYZ", "kind": "place", "note": "146.940 MHz",
                                     "source": "approximate", "point": [-89.6437, 39.8017]}], "Repeaters", "W9XYZ-15")
    p = json.loads(data)["features"][0]["properties"]
    assert p["name"] == "Water Tower" and p["ident"] == "W9XYZ" and p["note"] == "146.940 MHz"
    data, _ = M.feature_collection([{"name": "Mill Road", "ident": "Closed", "status": "closed", "kind": "road",
                                     "source": "approximate", "point": [-89.6437, 39.8017]}], "Closures", "W9XYZ-15")
    p = json.loads(data)["features"][0]["properties"]
    assert "ident" not in p and p["status"] == "closed"                    # its status is not an identifier
    assert M.clean_ident("SR-30", "closed") == "SR-30" and M.clean_ident(" closed ") == "" and M.clean_ident("Open", "") == ""
