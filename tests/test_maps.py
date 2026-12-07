"""Maps (station/maps.py): the offline area map, received maps shown in QGIS, Einstein's place finder and map files.
Owner 2026-12-06: "when one computer asks for information with GPS coordinates I would [like] that information to be
sent in a way that it can be installed (automatically if possible) and presented in QGIS on the asking computer".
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


# ----- QGIS
def test_the_plugin_is_switched_on_in_the_profile_ini():
    assert M.enable_in_ini("") == "[PythonPlugins]\nhamsidekick=true\n"
    t = "[Cad]\na=1\n\n[PythonPlugins]\nprocessing=true\nhamsidekick=false\n[qgis]\nb=2\n"
    out = M.enable_in_ini(t)
    assert "hamsidekick=true" in out and "hamsidekick=false" not in out and out.count("hamsidekick") == 1
    assert out.index("hamsidekick=true") < out.index("[qgis]") and "processing=true" in out
    t2 = "[PythonPlugins]\nprocessing=true\n[qgis]\nb=2\n"
    out2 = M.enable_in_ini(t2)
    assert out2.index("hamsidekick=true") < out2.index("[qgis]")
    assert M.enable_in_ini(out2) == out2                                                    # idempotent


def test_qgis_is_found_newest_first(tmp_path):
    for d in ("QGIS 3.44.2", "QGIS 4.4.0", "QGIS 4.2.3"):
        (tmp_path / d / "bin").mkdir(parents=True)
        (tmp_path / d / "bin" / "qgis-bin.exe").write_text("")
    q = M.find_qgis([str(tmp_path)])
    assert q["version"] == "4.4.0" and q["exe"].endswith("qgis-bin.exe")
    assert M.profile_dir(q, appdata=str(tmp_path)).parts[-4:] == ("QGIS", "QGIS4", "profiles", "default")
    assert M.find_qgis([str(tmp_path / "none")]) is None


def test_the_plugin_ships_and_says_it_runs_on_qgis_4():
    meta = (ROOT / "station" / "qgis_plugin" / "hamsidekick" / "metadata.txt").read_text(encoding="utf-8")
    assert "qgisMaximumVersion=4.99" in meta and "supportsQt6=True" in meta
    for f in ("__init__.py", "plugin.py", "styles.py", "icon.svg", "fade.svg"):
        assert (ROOT / "station" / "qgis_plugin" / "hamsidekick" / f).exists()
    src = (ROOT / "station" / "qgis_plugin" / "hamsidekick" / "plugin.py").read_text(encoding="utf-8")
    compile(src, "plugin.py", "exec")
    assert "from qgis.PyQt" in src and "PyQt5" not in src and "PyQt6" not in src         # one source for Qt 5 and 6
    inst = (ROOT / "install" / "windows" / "install.ps1").read_text(encoding="utf-8")
    assert "'station'" in inst                                                              # the installer copies it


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


def test_ensure_plugin_copies_it_and_waits_for_qgis_to_close(tmp_path, monkeypatch):
    st = _fake_station(tmp_path)
    m = M.Maps(st)
    q = {"exe": "x", "bin": "x", "root": "x", "version": "4.4.0"}
    monkeypatch.setattr(M, "profile_dir", lambda q_, appdata=None: tmp_path / "QGIS4" / "profiles" / "default")
    monkeypatch.setattr(M, "qgis_running", lambda: True)
    r = m.ensure_plugin(q)
    dest = tmp_path / "QGIS4" / "profiles" / "default" / "python" / "plugins" / "hamsidekick"
    assert r["state"] == "on the next time QGIS starts" and (dest / "plugin.py").exists()
    cfg = json.loads((dest / "station.json").read_text())
    assert cfg["maps"] == str(st.data / "maps") and cfg["dashboard"] == "http://127.0.0.1:8091/"
    ini = tmp_path / "QGIS4" / "profiles" / "default" / "QGIS" / "QGIS4.ini"
    assert "hamsidekick=true" in ini.read_text()    # written with QGIS open: Qt merges it when QGIS saves
    monkeypatch.setattr(M, "qgis_running", lambda: False)
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: q)
    monkeypatch.setattr(M, "WINDOWS", True)
    monkeypatch.setattr(m, "auto_build", lambda: False)
    m.tick()
    assert "hamsidekick=true" in ini.read_text() and m.ensure_plugin(q)["state"] == "on"
    fresh = M.Maps(_fake_station(tmp_path / "f"))               # QGIS installed after the station started
    monkeypatch.setattr(fresh, "auto_build", lambda: False)
    fresh.tick()
    assert fresh._plugin_said == "on"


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


def test_intake_keeps_the_map_tells_the_dashboards_and_asks_qgis(tmp_path, monkeypatch):
    st = _fake_station(tmp_path)
    m = M.Maps(st, clock=lambda: 1_800_000_000.0)
    shown = []
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
    monkeypatch.setattr(m, "show", lambda name, launch=True: shown.append((name, launch)) or {"opened": launch})
    src = _gj(tmp_path, "20261206-120000-K7ABC-closures.geojson", hamsidekick={"title": "Closed roads"})
    meta = m.intake(src, "K7ABC")
    assert meta["peer"] == "K7ABC" and meta["title"] == "Closed roads"
    assert (st.data / "maps" / "received" / src.name).exists()
    side = json.loads((st.data / "maps" / "received" / (src.name + ".json")).read_text())
    assert side["count"] == 2 and side["inbox"] == src.name
    assert st.bus.sent[-1][0] == "map" and shown == [(src.name, True)]
    st.saved["maps"]["auto_open"] = False                     # an open QGIS still shows it; a closed one stays closed
    m.intake(_gj(tmp_path, "second.geojson"), "K7ABC")
    assert shown[-1] == ("second.geojson", False)
    assert m.intake(tmp_path / "notes.txt", "K7ABC") is None
    bad = tmp_path / "bad.geojson"
    bad.write_text("{not json")
    assert "error" in m.intake(bad, "K7ABC")
    assert [r["name"] for r in m.received()][:2] == ["second.geojson", src.name]


def test_show_asks_the_plugin_through_a_request_file(tmp_path, monkeypatch):
    st = _fake_station(tmp_path)
    m = M.Maps(st, clock=lambda: 1_800_000_000.0)
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
    monkeypatch.setattr(m, "ensure_plugin", lambda q=None: {"state": "on"})
    monkeypatch.setattr(M, "qgis_running", lambda: True)                 # open: nothing is started
    m.received_dir().mkdir(parents=True)
    (m.received_dir() / "a.geojson").write_text("{}")
    r = m.show("a.geojson")
    req = json.loads((st.data / "maps" / "request.json").read_text())
    assert r == {"ok": True, "opened": False, "name": "a.geojson"} and req["action"] == "show" and req["name"] == "a.geojson"
    m.show("")
    assert json.loads((st.data / "maps" / "request.json").read_text())["action"] == "area"
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: None)
    with pytest.raises(ValueError, match="not installed"):
        m.show("a.geojson")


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
    assert "not something find_on_map found" in t.t_make_map("x", [{"ref": "m77", "name": "", "lat": 0, "lon": 0,
                                                                     "note": "", "status": ""}])
    assert "not a place" in t.t_make_map("x", [{"ref": "", "name": "Null Island", "lat": 0, "lon": 0, "note": "",
                                                "status": ""}])
    assert ".geojson" in E.SAFE_EXT
    assert "Sangamon County, IL" in spec["function"]["description"] or "Sangamon" in t._coverage()
    assert "never estimate" in E.SYSTEM


def test_a_map_arriving_over_vara_goes_to_maps(tmp_path, monkeypatch):
    from tests.test_varachan import _chan, _link
    st, m, v, clk = _chan(tmp_path)
    got = []
    monkeypatch.setattr(st.maps, "intake", lambda path, peer: got.append((Path(path).name, peer)))
    _link(m, v, "K7ABC")
    p = m.dir() / "inbox" / "20261206-120000-K7ABC-roads.geojson"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("{}")
    m._event("file_received", {"peer": "K7ABC", "name": "roads.geojson", "path": str(p), "size": 2})
    for _ in range(50):
        if got:
            break
        threading.Event().wait(0.02)
    assert got == [(p.name, "K7ABC")]
    th = m.chan.load()["threads"]["K7ABC"]
    assert th[-1]["map"] is True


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
        return 0

    def fetch(url, dest):
        dest.write_text(json.dumps({"features": [{"properties": {"parent": "us", "name": "Illinois", "urls": {
            "pbf": "https://example.invalid/illinois-latest.osm.pbf"}}}]}) if "index" in url else "pbf")
    m = M.Maps(st, runner=runner, fetch=fetch)
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
    monkeypatch.setattr(M, "gdal_env", lambda q: {})
    monkeypatch.setattr(m, "_terrain", lambda *a: (_ for _ in ()).throw(ValueError("no USGS elevation for this area")))
    m._build_steps([("Sangamon", "IL")], {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
    writes = [a for a in calls if "-nln" in a and "-sql" in a]
    assert writes and all("-update" in a for a in writes)        # never a fresh file over the earlier layers
    first_roads = next(a for a in writes if a[a.index("-nln") + 1] == "roads")
    assert "LINESTRING" in first_roads
    later_poi = [a for a in writes if a[a.index("-nln") + 1] == "poi"]
    assert "-append" in later_poi[-1]                             # poi_areas join the poi layer
    area = m.area()
    assert area["counties"] == [["Sangamon", "IL"]] and area["gpkg"].startswith("area-")
    assert area["terrain"] is None and "no USGS elevation" in area["terrain_error"]   # the street map still built
    assert (st.data / "maps" / "names.json").exists()
    assert json.loads((st.data / "maps" / "request.json").read_text())["action"] == "area"
    bad = _fake_station(tmp_path / "b", counties=[("Nowhere", "IL")])
    m2 = M.Maps(bad, runner=runner, fetch=fetch)
    with pytest.raises(ValueError, match="Nowhere, IL"):
        m2._build_steps([("Nowhere", "IL")], {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})


def test_settings_and_routes(tmp_path):
    st = _fake_station(tmp_path)
    m = M.Maps(st)
    v = m.settings({"extra": "Sangamon, IL\nMenard, IL", "auto_open": False})
    assert v["extra"] == "Sangamon, IL\nMenard, IL" and v["counties"] == v["extra"] and v["auto_open"] is False
    with pytest.raises(ValueError):
        m.settings({"extra": "Sangamon"})
    e = M.Maps(_fake_station(tmp_path / "e"))                  # automatic, but no grid square and nothing typed
    with pytest.raises(ValueError, match="grid square"):
        e.build()
    e.settings({"auto": False})
    with pytest.raises(ValueError, match="counties first"):
        e.build()
    srv = (ROOT / "station" / "server.py").read_text(encoding="utf-8")
    for r in ("/api/maps\"", "/api/maps/settings", "/api/maps/build", "/api/maps/show"):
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
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: {"exe": "q", "bin": "b", "root": "r", "version": "4.4.0"})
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
    assert m.needs_build() == "" and not m.auto_build()
    st.saved["operator"]["grid"] = "EM58"
    assert "moved" in m.needs_build() and m.auto_build()
    st.saved["maps"].update(auto=False)
    assert m.needs_build() == ""
    monkeypatch.setattr(M, "find_qgis", lambda roots=None: None)
    st.saved["maps"].update(auto=True)
    now[0] += M.AUTO_RETRY_S + 1
    assert not m.auto_build()                                    # no QGIS: nothing to build with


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
