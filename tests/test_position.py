"""The station's exact position (station/position.py): optional coordinates beside the grid square.
Owner 2026-11-30: "set the QTH GPS coordinates in settings as optional along with the grid square ... manually enter
them, get them from the system or get them from the Winlink configuration ... The more accurate GPS coordinates (if
set) should be used for any location based inquiries, computations, etc throughout Sidekick." """
import pytest

from station import position as P
from tests.test_radios import station  # noqa: F401


@pytest.mark.parametrize("text, lat, want", [
    ("39.8017", True, 39.8017), ("-89.6437", False, -89.6437), ("39.8017 N", True, 39.8017), ("89.6437W", False, -89.6437),
    ("39 48.10 N", True, 39.801667), ("39-48.10N", True, 39.801667), ("089-38.62W", False, -89.643667),
    ("39° 48' 6\" N", True, 39.801667), ("N 39 48.10", True, 39.801667), ("39,8017", True, 39.8017), ("", True, None),
    ("  ", False, None), ("-33.5 ", True, -33.5), ("33 30 S", True, -33.5)])
def test_a_coordinate_is_read_the_way_people_write_it(text, lat, want):
    assert P.parse_coord(text, lat) == want


@pytest.mark.parametrize("text, lat", [("91", True), ("181", False), ("39.8 W", True), ("89.6 N", False), ("abc", True),
                                       ("39 75 N", True), ("39.5 30 N", True), ("1 2 3 4", True)])
def test_a_wrong_coordinate_says_what_is_wrong(text, lat):
    with pytest.raises(ValueError, match="latitude" if lat else "longitude"):
        P.parse_coord(text, lat)


def test_the_grid_square_of_a_point():
    from hamkit.zipgeo import grid_to_latlon
    assert P.to_grid(39.8017, -89.6437) == "EM59et"
    for g in ("EM59et", "FN31pr", "JO62qm", "RE78ir", "AA00aa", "RR99xx"):
        la, lo = grid_to_latlon(g)
        assert P.to_grid(la, lo) == g and P.grid_holds(g, la, lo) and P.grid_holds(g[:4], la, lo)
    assert not P.grid_holds("EM58", 39.8017, -89.6437) and P.to_grid(90, 180) == "RR99xx"
    assert P.for_outside((39.801712, -89.643655)) == (39.8, -89.64) and P.for_outside(None) is None


def test_from_winlink_express(tmp_path):
    ini = tmp_path / "RMS Express.ini"
    ini.write_text("[Properties]\nCallsign=W9XYZ\n[W9XYZ]\nGrid Square=EM59et\nTemplate seq num=3\n"
                   "[Position Report]\nLatitude=39-48.10N\nLongitude=089-38.62W\n", encoding="utf-8")
    r = P.from_winlink(str(tmp_path), "W9XYZ")
    assert (r["lat"], r["lon"], r["grid"]) == (39.801667, -89.643667, "EM59et") and "Position Report" in r["what"]
    ini.write_text("[W9XYZ]\nGrid Square=EM59et\n[W9XYZ-7]\nGrid Square=EM59eu\n[Position Report]\nLatitude=\nLongitude=\n", encoding="utf-8")
    r = P.from_winlink(str(tmp_path), "W9XYZ-7")
    assert "lat" not in r and r["grid"] == "EM59eu" and "no coordinates" in r["what"]      # this call's own grid
    assert P.from_winlink(str(tmp_path), "K7ABC")["grid"] == "EM59et"                       # any, when it has none
    ini.write_text("[Properties]\nCallsign=W9XYZ\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no position"):
        P.from_winlink(str(tmp_path), "W9XYZ")
    with pytest.raises(ValueError, match="not found"):
        P.from_winlink(str(tmp_path / "nowhere"), "W9XYZ")


def test_from_this_pc():
    r = P.from_system(run=lambda cmd: "FIX 39.801712 -89.643655 12.4\n")
    assert (r["lat"], r["lon"], r["grid"], r["acc_m"]) == (39.801712, -89.643655, "EM59et", 12) and "12 m" in r["what"]
    assert "coarse" in P.from_system(run=lambda cmd: "FIX 39.8 -89.6 4200\n")["what"]       # network positioning
    with pytest.raises(ValueError, match="not sharing"):
        P.from_system(run=lambda cmd: "DENIED\n")
    with pytest.raises(ValueError, match="no location yet"):
        P.from_system(run=lambda cmd: "UNKNOWN\n")
    with pytest.raises(ValueError, match="no location yet"):
        P.from_system(run=lambda cmd: "")


def test_coordinates_in_settings_are_the_stations_position(station):  # noqa: F811
    op = station.set_operator({"callsign": "W9XYZ", "grid": "EM59", "lat": "", "lon": ""})
    assert op["lat"] is None and op["lon"] is None
    coarse = station.where()
    op = station.set_operator({"callsign": "W9XYZ", "grid": "EM59", "lat": "39 48.10 N", "lon": "89 38.62 W"})
    assert (op["lat"], op["lon"], op["grid"]) == (39.801667, -89.643667, "EM59")
    assert station.where() == (39.801667, -89.643667) and station.where() != coarse   # distances are from the point
    from station import netfind
    loc = netfind.location(station)
    assert (loc["lat"], loc["source"]) == (39.801667, "fix") and "coordinates" in loc["label"]
    # an empty grid square is filled in from the point; a grid square somewhere else is refused
    assert station.set_operator({"callsign": "W9XYZ", "grid": "", "lat": "39.8017", "lon": "-89.6437"})["grid"] == "EM59et"
    with pytest.raises(ValueError, match="does not contain those coordinates.*EM59et"):
        station.set_operator({"callsign": "W9XYZ", "grid": "FN31pr", "lat": "39.8017", "lon": "-89.6437"})
    with pytest.raises(ValueError, match="both latitude and longitude"):
        station.set_operator({"callsign": "W9XYZ", "grid": "EM59et", "lat": "39.8017", "lon": ""})
    # a save that does not mention them (another page, an older dashboard) keeps them
    assert station.set_operator({"callsign": "W9XYZ", "grid": "EM59et", "name": "Pat"})["lat"] == 39.8017
    # cleared: back to the grid square
    assert station.set_operator({"callsign": "W9XYZ", "grid": "EM59et", "lat": "", "lon": ""})["lat"] is None
    assert station.where() != (39.8017, -89.6437)
    with pytest.raises(ValueError, match="system or winlink"):
        station.position_lookup({"from": "the moon"})


def test_the_page_offers_the_three_ways_and_says_where_they_go():
    from pathlib import Path
    page = (Path(__file__).parent.parent / "station" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'name="lat"' in page and 'name="lon"' in page and 'lat:["station","Latitude"]' in page
    assert 'data-posfrom="system"' in page and 'data-posfrom="winlink"' in page and 'data-posfrom="clear"' in page
    assert "<b>Never transmitted</b>" in page and "rounded to about 1 km" in page and "lat:f.lat.value,lon:f.lon.value" in page
