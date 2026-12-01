"""Frequencies typed for a radio are remembered (newest first, no repeats, at most 12) for the Change box's quick picks,
and survive a restart (data/operator.json)."""
import copy

from station import core, engine
from station.core import Station
from tests.test_agent import _station
from tests.test_cat import CFG


def test_typed_frequencies_are_remembered_newest_first_without_repeats(tmp_path):
    st = _station(tmp_path)
    for f, m in ((146.94, "FM"), (3.915, "LSB"), (146.94, "FM"), (7.2, "LSB")):
        st.set_radio("ic", f, m, typed=True)
    assert [(x["f"], x["m"]) for x in st.radios["ic"]["recent_freqs"]] == [(7.2, "LSB"), (146.94, "FM"), (3.915, "LSB")]
    for i in range(20):
        st.set_radio("ic", 144.1 + i / 100, "FM", typed=True)
    assert len(st.radios["ic"]["recent_freqs"]) == core.RECENT_FREQS


def test_they_survive_a_restart(tmp_path):
    st = _station(tmp_path)
    st.set_radio("ic", 146.52, "FM", typed=True)
    st.set_radio("ic", 3.915, "LSB", typed=True)
    again = Station(copy.deepcopy(CFG), lambda: engine.FakeEngine(), data_dir=tmp_path)
    assert [x["f"] for x in again.radios["ic"]["recent_freqs"]] == [3.915, 146.52]


def test_only_what_the_operator_set_is_history(tmp_path):
    """Owner 2026-11-30: the drop-down beside the frequency is the history of what was set by hand. The scan, a net
    tune and the alert's "Radio is set" log the radio's frequency too, and none of them belongs in it."""
    st = _station(tmp_path)
    st.set_radio("ic", 146.52, "FM", typed=True)
    for f in (7.2, 7.262, 14.243):
        st.set_radio("ic", f, "LSB")                                       # the scan parking, a net tune
    assert st.radios["ic"]["freq_mhz"] == 14.243
    assert [(x["f"], x.get("by")) for x in st.radios["ic"]["recent_freqs"]] == [(146.52, "you")]
    from pathlib import Path
    page = (Path(core.__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    assert 'data-fqdrop aria-haspopup="listbox"' in page and "<datalist id=\"${dl}\">" not in page   # a list that always opens
    assert '.filter(x=>x.by==="you"||!r.cat)' in page and "No frequency set by hand yet." in page
    server = (Path(core.__file__).parent / "server.py").read_text(encoding="utf-8")
    assert server.count("typed=True") == 2                                 # the Change box, with CAT and without
