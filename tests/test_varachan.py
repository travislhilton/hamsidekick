"""The VARA channel (station/varachan.py). Owner 2026-11-16: announce on joining, keep-alives, grey out a station
whose keep-alive stops, pick a station and chat / send a file, several stations "at once", quick messages."""
import base64

import pytest

from station import varalink
from tests.test_varalink import FakeVara, _st


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


class ChanVara(FakeVara):
    max_file = 5 * 1024 * 1024

    def __init__(self, **kw):
        super().__init__(**kw)
        self.seq = 0
        self.st.update(busy=False, buffer=0, sending=None, peer_proto=None, kind=kw.get("kind"))

    def connect(self, call, via=()):
        super().connect(call, via)
        self.st.update(session="connecting", peer=call)

    def send_chat(self, text, re=None):
        super().send_chat(text, re)
        self.seq += 1
        return self.seq

    def send_file(self, name, data):
        super().send_file(name, data)
        self.seq += 1
        return self.seq


def _chan(tmp_path):
    st, rid = _st(tmp_path, freq=445.525, cls="technician")
    clk = Clock()
    st._vara = varalink.Link(st, factory=ChanVara, clock=clk)
    st.vara.settings({"enabled": True, "radio": rid, "kind": "fm"})
    m = st.vara.modem(rid)
    return st, m, m.vara, clk


def _link(m, v, peer, proto="HSK1"):
    v.st.update(session="connected", peer=peer, peer_proto=proto)
    m._event("connected", {"peer": peer})


def _drop(m, v):
    peer = v.st["peer"]
    v.st.update(session="idle", peer=None, peer_proto=None)
    m._event("disconnected", {"peer": peer, "why": "done"})


def test_join_announces_and_keeps_alive(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    assert ("listen", True) in v.calls and v.calls[-1] == ("cq",)
    ch = m.chan.view()
    assert ch["on"] and ch["every_min"] == 10 and ch["next_announce_s"] == 600
    clk.t += 599
    m.chan.tick()
    assert v.calls[-1] == ("cq",) and len([c for c in v.calls if c == ("cq",)]) == 1
    clk.t += 2
    m.chan.tick()
    assert len([c for c in v.calls if c == ("cq",)]) == 2                 # the keep-alive
    st.agent.sender.here = False                                          # you left: nothing goes out
    clk.t += 700
    m.chan.tick()
    assert len([c for c in v.calls if c == ("cq",)]) == 2
    with pytest.raises(ValueError):
        m.chan.settings({"every_min": 2})                                  # at least 5 minutes apart
    m.act("leave", {})
    assert not m.chan.view()["on"]


def test_stations_heard_are_here_then_grey_then_gone(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "bw": None, "via": []})
    r = m.chan.view()["roster"][0]
    assert r["call"] == "K7ABC" and r["state"] == "here"
    clk.t += 10 * 60 + 170
    assert m.chan.view()["roster"][0]["state"] == "here"                  # a late keep-alive: grace
    clk.t += 20
    assert m.chan.view()["roster"][0]["state"] == "quiet"                 # missed: greyed out
    clk.t += 20 * 60
    assert m.chan.view()["roster"][0]["state"] == "gone"
    m._event("cq_heard", {"call": "K7ABC"})
    assert m.chan.view()["roster"][0]["state"] == "here"


def test_the_radio_card_names_who_is_on_the_channel(tmp_path):
    """Owner 2026-11-18: "I don't see anything on the dashboard VARA FM 2 radio column showing that a station has
    announced" - the modem's view (the radio card's) carries the stations here and quiet, and unread messages."""
    st, m, v, clk = _chan(tmp_path)
    assert m.view(transcript=False)["on_channel"] == {"on": False, "stations": [], "more": 0, "unread": 0}
    m.act("join", {})
    m._event("cq_heard", {"call": "K7ABC"})
    clk.t += 11 * 60 + 200
    m._event("cq_heard", {"call": "N0CALL"})
    _link(m, v, "N0CALL")
    v.st.update(peer="N0CALL")
    m._event("chat", {"text": "hello", "peer": "N0CALL"})
    oc = m.view(transcript=False)["on_channel"]
    assert oc["on"] and oc["unread"] == 1
    assert [(x["call"], x["state"]) for x in oc["stations"]] == [("N0CALL", "here"), ("K7ABC", "quiet")]
    clk.t += 60 * 60                                                      # gone: off the card (the window keeps it)
    assert m.view(transcript=False)["on_channel"]["stations"] == []


def test_one_message_to_two_stations_goes_link_by_link(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("csend", {"to": ["K7ABC", "N0CALL"], "text": "Net at 1900, all welcome"})
    assert v.calls[-1] == ("connect", "K7ABC", [])                        # the oldest waiting station first
    _link(m, v, "K7ABC")
    m.chan.tick()
    assert v.calls[-1] == ("chat", "Net at 1900, all welcome")
    th = m.chan.view()["threads"]
    assert th["K7ABC"][0]["status"] == "sent" and th["N0CALL"][0]["status"] == "queued"
    m._event("buffer", {"bytes": 0})
    assert m.chan.view()["threads"]["K7ABC"][0]["status"] == "delivered"
    m._event("chat", {"seq": 1, "text": "QSL, see you there", "peer": "K7ABC"})
    m.chan.tick()
    assert v.calls[-1] != ("disconnect",)                                  # never mid-exchange
    clk.t += 6
    m.chan.tick()                                                          # another station waits: let go now
    assert v.calls[-1] == ("disconnect",)
    _drop(m, v)
    m.chan.tick()
    assert v.calls[-1] == ("connect", "N0CALL", [])
    clk.t += 30                                                            # VARA calls a while, then gives up
    v.st.update(session="idle", peer=None)
    m._event("disconnected", {"peer": "N0CALL", "why": "no answer"})       # never answered
    it = m.chan.view()["threads"]["N0CALL"][0]
    assert it["status"] == "queued" and it["tries"] == 1
    for _ in range(2):
        clk.t += 400
        m.chan.tick()
        clk.t += 30
        v.st.update(session="idle", peer=None)
        m._event("disconnected", {"peer": "N0CALL"})
    it = m.chan.view()["threads"]["N0CALL"][0]
    assert it["status"] == "failed" and "did not answer" in it["why"]
    roster = {r["call"]: r for r in m.chan.view()["roster"]}
    assert roster["K7ABC"]["unread"] == 1 and roster["N0CALL"]["failed"] == 1
    m.act("retry", {"id": it["id"]})
    assert v.calls[-1] == ("connect", "N0CALL", [])


def test_a_link_we_opened_closes_when_quiet_unless_kept_open(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    _link(m, v, "K7ABC")
    m.chan.tick()
    m._event("buffer", {"bytes": 0})
    m.act("channel", {"pin": "K7ABC"})                                     # Keep the link open
    clk.t += 120
    m.chan.tick()
    assert v.calls[-1] != ("disconnect",)
    m.act("channel", {"pin": None})
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)


def test_files_and_a_link_someone_else_opened(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    data = base64.b64encode(b"ICS-213 text").decode()
    m.act("csend", {"to": "K7ABC", "name": "msg.txt", "data": data})
    v.st.update(session="idle")
    v.calls.clear()
    clk.t += 5
    m.chan.opened = None                                                    # K7ABC calls us first
    v.st.update(session="connected", peer="K7ABC", peer_proto=None)
    m._event("connected", {"peer": "K7ABC"})
    m.chan.tick()
    assert not any(c[0] == "file" for c in v.calls)                       # waits for the handshake
    v.st["peer_proto"] = "HSK1"
    m.chan.tick()
    assert [c[:2] for c in v.calls if c[0] == "file"] == [("file", "msg.txt")]
    m._event("file_sent", {"seq": v.seq, "name": "msg.txt"})
    assert m.chan.view()["threads"]["K7ABC"][0]["status"] == "delivered"
    clk.t += 300
    m.chan.tick()
    assert ("disconnect",) not in v.calls                                  # their link: they close it
    m._event("file_received", {"seq": 1, "name": "map.png", "size": 10, "path": "/x/20261116-K7ABC-map.png",
                               "peer": "K7ABC"})
    assert m.chan.view()["threads"]["K7ABC"][-1]["name"] == "20261116-K7ABC-map.png"


def test_presets_and_http(tmp_path):
    import json
    import threading
    import urllib.request
    from station.server import serve
    from tests.test_history import _post
    st, m, v, clk = _chan(tmp_path)
    ch = m.chan.view()
    assert any("{them}" in p for p in ch["presets"]) and ch["me"]["call"] == "W9XYZ"
    m.chan.settings({"presets": ["QRV on 445.525", "  ", "73"]})
    assert m.chan.view()["presets"] == ["QRV on 445.525", "73"]
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        r = _post(base, "/api/vara/join", {"radio": m.rid})
        assert r["modems"][0]["channel"]["on"]
        r = _post(base, "/api/vara/csend", {"radio": m.rid, "to": ["K7ABC"], "text": "hi"})
        assert r["modems"][0]["channel"]["threads"]["K7ABC"][0]["text"] == "hi"
        with urllib.request.urlopen(base + "/api/vara") as h:
            assert json.loads(h.read())["modems"][0]["channel"]["roster"][0]["call"] == "K7ABC"
    finally:
        srv.shutdown()


def test_a_link_test_is_queued_saved_per_station_and_gives_file_times(tmp_path):
    """Owner 2026-11-18: the link's speed "on demand by the user"; "the user needs to know how long it will take to
    send various sizes of files". VARA FM starts slow and steps up, so a small file is slower per byte than a big one."""
    from station.varachan import estimate_s
    st, m, v, clk = _chan(tmp_path)
    tests = []
    v.link_test = lambda seconds=None: tests.append(seconds) or 7
    m.act("join", {})
    with pytest.raises(ValueError, match="15 to 180"):
        m.act("linktest", {"to": "K7ABC", "seconds": 5})
    m.act("linktest", {"to": "K7ABC", "seconds": 60})
    assert v.calls[-1][:2] == ("connect", "K7ABC")                       # it goes out like a message: over its own link
    with pytest.raises(ValueError, match="already"):
        m.act("linktest", {"to": "K7ABC"})
    clk.t += 5
    _link(m, v, "K7ABC")
    v.st["peer_caps"] = ["+TEST"]
    m.chan.tick()
    assert tests == [60]
    it = m.chan.view()["threads"]["K7ABC"][-1]
    assert it["kind"] == "test" and it["status"] == "sending"
    clk.t += 25
    m.chan.tick()
    assert ("disconnect",) not in v.calls                                # a test under way keeps the link
    # slow start, then faster: 1 kB in the first 10 s, 31 kB by 60 s
    res = {"bytes": 31_000, "s": 60.0, "bps": 4133, "late_bps": 6400, "level": 7, "modem_bps": 7000, "sn": 20.5,
           "partial": False, "curve": [[0.0, 0], [10.0, 1_000], [40.0, 15_000], [60.0, 31_000]]}
    m._event("test_done", {"seq": 7, "result": res})
    ch = m.chan.view()
    it = ch["threads"]["K7ABC"][-1]
    assert it["status"] == "delivered" and it["result"]["bps"] == 4133 and it["result"]["level"] == 7
    r = next(x for x in ch["roster"] if x["call"] == "K7ABC")
    assert r["speed"]["bps"] == 4133 and r["speed"]["setup_s"] == 8.0    # the call took 5 s (+3 for the handshake)
    est = dict(map(tuple, r["est"]))
    assert est[1_000] == 18 and est[10_000] == 8 + 29                    # read off the test's own curve
    assert est[100_000] == round(8 + 60 + 69_000 / 800)                  # beyond it: at the speed the test reached
    assert est[1_000_000] > est[500_000] > est[100_000] and it["est"] == r["est"]
    assert estimate_s(None, 1000) is None and estimate_s({"curve": [[0, 0]], "bytes": 0}, 1000) is None
    # the other side of a test: named in the thread, nothing kept
    m._event("test_received", {"seq": 3, "bytes": 20_000, "s": 40.0, "bps": 4000, "peer": "K7ABC"})
    ch = m.chan.view()
    assert ch["threads"]["K7ABC"][-1]["dir"] == "in" and ch["threads"]["K7ABC"][-1]["kind"] == "test"
    assert next(x for x in ch["roster"] if x["call"] == "K7ABC")["speed_rx"]["bps"] == 4000
    # a station whose program has no link test
    _drop(m, v)
    m.act("linktest", {"to": "N0CALL", "seconds": 30})
    _link(m, v, "N0CALL")
    v.st["peer_caps"] = []
    m.chan.tick()
    it = m.chan.view()["threads"]["N0CALL"][-1]
    assert it["status"] == "failed" and "update" in it["why"] and tests == [60]


def test_a_file_or_test_on_its_way_can_be_cancelled(tmp_path):
    """Owner 2026-11-18: "also need a way to cancel". VARA can only stop what it holds by dropping the link."""
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    m.act("csend", {"to": ["K7ABC"], "name": "big.bin", "data": base64.b64encode(b"x" * 5000).decode()})
    _link(m, v, "K7ABC")
    m.chan.tick()
    it = m.chan.view()["threads"]["K7ABC"][-1]
    assert it["status"] == "sending"
    m.act("cancel", {"id": it["id"]})
    assert v.calls[-1][0] == "abort"
    m._event("file_failed", {"seq": 1, "name": "big.bin", "why": "the link closed before the receipt"})
    _drop(m, v)
    it = m.chan.view()["threads"]["K7ABC"][-1]
    assert it["status"] == "cancelled" and it["why"] == "you cancelled it"      # not "failed", and not sent again
    clk.t += 120
    m.chan.tick()
    assert [c for c in v.calls if c[0] == "connect"] == [v.calls[[c[0] for c in v.calls].index("connect")]]


def test_a_station_is_reached_through_vara_fm_digipeaters(tmp_path):
    """Owner 2026-11-18: "we need to be able to support routing through VARA FM digipeaters ... with proper
    configuration". A path per station (at most two digipeaters), learnt from the way its announcement came, and one
    for your own announcements."""
    from station.varachan import clean_via
    assert clean_via("k7abc-4, n0call-8") == ["K7ABC-4", "N0CALL-8"] and clean_via("") == [] and clean_via("via K7ABC-4") == ["K7ABC-4"]
    for bad, why in (("K7ABC-4 N0CALL-8 W9XYZ-3", "at most 2"), ("NOT!", "not a callsign"), ("K7ABC-4 K7ABC-4", "twice")):
        with pytest.raises(ValueError, match=why):
            clean_via(bad)
    with pytest.raises(ValueError, match="one end"):
        clean_via("K7ABC", me="W9XYZ", to="K7ABC")
    with pytest.raises(ValueError, match="FM modems only"):
        clean_via("K7ABC-4", kind="hf")
    st, m, v, clk = _chan(tmp_path)
    cqs = []
    v.cq = lambda via=(): cqs.append(list(via))
    m.act("join", {})
    assert cqs == [[]]
    m.act("channel", {"announce_via": "n0call-4"})                       # your announcements go through it too:
    m.act("announce", {})                                                # direct now, then through the digipeater
    assert cqs[-1] == [] and m.chan.view()["announce_via"] == ["N0CALL-4"]
    clk.t += 7
    m.chan.tick()
    assert cqs[-2:] == [[], ["N0CALL-4"]]
    # set by hand: the link is called through it, and waits longer for the answer
    m.act("channel", {"via_for": "K7ABC", "via": "N0CALL-4 N0CALL-8"})
    m.act("csend", {"to": ["K7ABC"], "text": "through the hill"})
    assert v.calls[-1] == ("connect", "K7ABC", ["N0CALL-4", "N0CALL-8"])
    clk.t += 400                                                         # 150 s a hop: 3 x 150 = 450 s here
    m.chan.tick()
    assert not any(c[0] == "abort" for c in v.calls)
    clk.t += 60
    m.chan.tick()
    assert any(c[0] == "abort" for c in v.calls)
    r = next(x for x in m.chan.view()["roster"] if x["call"] == "K7ABC")
    assert r["via"] == ["N0CALL-4", "N0CALL-8"] and r["via_by"] == "you"
    # learnt: an announcement that came through digipeaters gives the way back (reversed); heard direct clears it
    m._event("cq_heard", {"call": "W9XYZ-3", "via": ["N0CALL-8", "N0CALL-4"]})
    r = next(x for x in m.chan.view()["roster"] if x["call"] == "W9XYZ-3")
    assert r["via"] == ["N0CALL-4", "N0CALL-8"] and r["via_by"] == "heard"
    m._event("cq_heard", {"call": "W9XYZ-3", "via": []})
    assert next(x for x in m.chan.view()["roster"] if x["call"] == "W9XYZ-3")["via"] == []
    m._event("cq_heard", {"call": "K7ABC", "via": []})                   # the one you set by hand stays
    assert next(x for x in m.chan.view()["roster"] if x["call"] == "K7ABC")["via"] == ["N0CALL-4", "N0CALL-8"]
    m.act("channel", {"via_for": "K7ABC", "via": ""})                    # empty: direct again
    assert next(x for x in m.chan.view()["roster"] if x["call"] == "K7ABC")["via"] == []


def test_a_file_that_did_not_arrive_is_in_the_message_log(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    _link(m, v, "K7ABC")
    m._event("file_rejected", {"seq": 1, "name": "big.xlsx", "size": 5000, "done": 2000, "why": "you cancelled it", "peer": "K7ABC"})
    m._event("file_rejected", {"seq": 2, "name": "b.pdf", "size": 900, "done": 100, "peer": "K7ABC",
                               "why": "the link closed before the file was whole (the sender may have cancelled it)"})
    th = [it for it in m.chan.view()["threads"]["K7ABC"] if it["kind"] == "file"]
    assert [(it["dir"], it["status"], it["name"], it["done"]) for it in th] == [("in", "cancelled", "big.xlsx", 2000), ("in", "failed", "b.pdf", 100)]


def test_a_file_arriving_has_its_own_line_in_the_chat_from_the_start(tmp_path):
    """Owner 2026-11-18: "Can we put the file transfer inline in the message log like we do with the sender?" """
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    _link(m, v, "K7ABC")
    m._event("file_receiving", {"seq": 1, "name": "big.xlsx", "size": 5000})
    m._event("file_receiving", {"seq": 1, "name": "big.xlsx", "size": 5000})        # the notice, then the header: one line
    th = m.chan.view()["threads"]["K7ABC"]
    assert [(it["dir"], it["status"], it["name"], it["size"]) for it in th] == [("in", "receiving", "big.xlsx", 5000)]
    clk.t += 40
    m._event("file_received", {"seq": 1, "name": "big.xlsx", "size": 5000, "path": "/x/inbox/20261118-K7ABC-big.xlsx", "peer": "K7ABC"})
    th = m.chan.view()["threads"]["K7ABC"]
    assert len(th) == 1 and th[0]["status"] == "received" and th[0]["name"] == "20261118-K7ABC-big.xlsx" and th[0]["took_s"] == 40
    assert th[0]["bps"] == 1000                                          # 5000 bytes in 40 s: its average speed
    m._event("file_receiving", {"seq": 2, "name": "b.pdf", "size": 900})
    m._event("file_rejected", {"seq": 2, "name": "b.pdf", "size": 900, "done": 300, "why": "you cancelled it", "peer": "K7ABC"})
    m._event("file_receiving", {"seq": 3, "name": "c.pdf", "size": 900})
    _drop(m, v)
    th = [it for it in m.chan.view()["threads"]["K7ABC"] if it["kind"] == "file"]
    assert [(it["name"], it["status"]) for it in th[1:]] == [("b.pdf", "cancelled"), ("c.pdf", "failed")]


def test_the_sender_is_told_the_receiver_cancelled_so_it_is_not_taken_for_a_link_failure(tmp_path):
    """Owner 2026-11-18: "the sender says that the link closed before the receipt. We should state that it was
    cancelled by the receiver (give receiver SSID) so that we know that it wasn't a VARA FM failure." """
    # the receiver: Cancel logs it and queues a note, which goes over a short link of its own
    st, m, v, clk = _chan(tmp_path)
    notes = []
    v.send_note = notes.append
    m.act("join", {})
    _link(m, v, "W9XYZ-8")
    m._event("file_receiving", {"seq": 1, "name": "big.xlsx", "size": 5000})
    m._event("file_rejected", {"seq": 1, "name": "big.xlsx", "size": 5000, "done": 3050, "why": "you cancelled it", "peer": "W9XYZ-8"})
    _drop(m, v)
    th = m.chan.view()["threads"]["W9XYZ-8"]
    assert [(it["kind"], it["status"]) for it in th] == [("file", "cancelled"), ("note", "queued")]
    clk.t += 5
    m.chan.tick()
    assert v.calls[-1][:2] == ("connect", "W9XYZ-8")
    _link(m, v, "W9XYZ-8")
    m.chan.tick()
    assert notes == ["RXCANCEL big.xlsx 3050 5000"]
    m._event("buffer", {"bytes": 0})
    assert m.chan.view()["threads"]["W9XYZ-8"][-1]["status"] == "delivered"
    # the sender: its file line says who cancelled, and that the link did not fail
    st2, m2, v2, clk2 = _chan(tmp_path / "s")
    m2.act("join", {})
    m2.act("csend", {"to": ["K7ABC-7"], "name": "big.xlsx", "data": base64.b64encode(b"x" * 5000).decode()})
    _link(m2, v2, "K7ABC-7")
    m2.chan.tick()
    m2._event("file_failed", {"seq": 1, "name": "big.xlsx", "why": "the link closed before the receipt"})
    _drop(m2, v2)
    _link(m2, v2, "K7ABC-7")
    m2._event("rx_cancelled", {"name": "big.xlsx", "done": 3050, "size": 5000, "peer": "K7ABC-7"})
    it = m2.chan.view()["threads"]["K7ABC-7"][-1]
    assert it["status"] == "failed" and it["cancelled_by"] == "K7ABC-7"
    assert it["why"] == "cancelled by the operator at K7ABC-7 after 61% had arrived: not a link failure"


def test_the_operator_adds_quick_requests_of_their_own(tmp_path):
    """Owner 2026-11-25: "We should let the user add requests to the Quick requests." Kept on the station with the
    quick messages: a label (optional), what is sent, and whether one tap sends it; each text once, at most 12; a
    request to finish typing keeps its trailing space."""
    from station import varachan as VC
    st, m, v, clk = _chan(tmp_path)
    assert m.chan.view()["asks"] == [] and m.chan.view()["asks_max"] == 12
    m.chan.settings({"asks": [{"label": "  Repeaters near me ", "text": " What repeaters are\n near {grid}? ", "now": True},
                              {"text": "chirp"}, {"text": "CHIRP", "label": "again"}, {"text": "MSG", "now": False},
                              {"text": "   "}, "junk", {"label": "no text"}]})
    assert m.chan.view()["asks"] == [
        {"label": "Repeaters near me", "text": "What repeaters are near {grid}?", "now": True},
        {"label": "", "text": "chirp", "now": True},
        {"label": "", "text": "MSG ", "now": False}]
    assert len(VC.clean_asks([{"text": f"q{i}"} for i in range(30)])) == 12 and VC.clean_asks("x") == []
    m.chan.settings({"asks": []})
    assert m.chan.view()["asks"] == []
    from station.server import STATIC
    idx = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'id="askDlg"' in idx and "data-vaskedit" in idx and "data-vaskadd=" in idx and "const AQ_SUG=[" in idx
    assert 'V_ASK.concat((ch.asks||[]).map(a=>[a.label||a.text.trim(),a.text,a.now?"mine":"minebox"' in idx
    assert 'post("/api/vara/channel",{radio:AQ.rid,asks})' in idx and "yours · sends now" in idx


def test_cancel_says_when_it_is_too_late(tmp_path):
    """Owner 2026-11-25: "when I click the cancel link nothing happens". A message that left the queue before the
    click (already on its way, or delivered) says so instead of doing nothing; and what an action did shows beside
    the message box, where the operator is looking, not at the top of the panel."""
    import pytest
    st, m, v, clk = _chan(tmp_path)
    d = m.chan.load()
    d["threads"]["K7ABC"] = [{"id": "a1", "dir": "out", "kind": "chat", "text": "hi", "status": "sent", "at": 1.0},
                             {"id": "a2", "dir": "out", "kind": "chat", "text": "hi", "status": "delivered", "at": 2.0},
                             {"id": "a3", "dir": "out", "kind": "chat", "text": "hi", "status": "queued", "at": 3.0}]
    m.chan.save(d)
    with pytest.raises(ValueError, match="already on its way"):
        m.chan.cancel("a1")
    with pytest.raises(ValueError, match="delivered"):
        m.chan.cancel("a2")
    with pytest.raises(ValueError, match="no longer here"):
        m.chan.cancel("zz")
    assert [x["status"] for x in m.chan.cancel("a3")["threads"]["K7ABC"]] == ["sent", "delivered", "cancelled"]
    from station.server import STATIC
    idx = (STATIC / "index.html").read_text(encoding="utf-8")
    assert 'class="vtoast ${VA.msg.bad?"bad":"ok"}" role="status"' in idx and "☆ add to quick requests" in idx
    assert 'ad.textContent="★ adding…"' in idx and "mm.bad?12000:7000" in idx


def test_the_asking_station_tells_an_ai_station_its_grid_square(tmp_path):
    """Linked to an AI station, this station sends LOC and its grid square (so "near me" means here), unless the
    operator switched that off; never to an ordinary station; a LOC that arrives is passed on as an event."""
    st, m, v, clk = _chan(tmp_path)
    st._save({"operator": {"grid": "en50wc"}})
    assert m.chan.view()["share_loc"] is True
    sent = []
    v.send_note = lambda line: sent.append(line)
    d = m.chan.load()
    d["roster"]["K7ABC-14"] = {"call": "K7ABC-14", "first_at": 0, "unread": 0, "heard_at": None}
    m.chan._learn_ai(d, "K7ABC-14", ["+AI", "+OF=K7ABC", "+NAME=EINSTEIN", "+NONCE=AB12"])
    assert sent == ["LOC EN50WC"]
    d["roster"]["N0CALL"] = {"call": "N0CALL", "first_at": 0, "unread": 0, "heard_at": None}
    m.chan._learn_ai(d, "N0CALL", ["+AI=N0CALL-14"])                 # an operator who HAS an AI station: not one itself
    assert sent == ["LOC EN50WC"]
    m.chan.settings({"share_loc": False})
    d = m.chan.load()
    m.chan._learn_ai(d, "K7ABC-14", ["+AI", "+OF=K7ABC"])
    assert sent == ["LOC EN50WC"] and m.chan.view()["share_loc"] is False


def test_a_link_found_up_after_a_restart_is_let_go_when_it_stays_quiet(tmp_path):
    """2026-11-27: both stations were reinstalled while linked. VARA kept the link through the restart, neither
    program remembered opening it, and it stayed up for good. A link nobody here saw start is let go after
    ORPHAN_S with nothing moving; a link that started while we watched is still the caller's to close."""
    st, m, v, clk = _chan(tmp_path)
    v.st.update(session="connected", peer="K7ABC", peer_proto="HSK1")      # already up: no "connected" event
    m.chan.tick()
    clk.t += 60
    m.chan.tick()
    assert ("disconnect",) not in v.calls                                  # not yet
    m._event("chat", {"seq": 1, "text": "still here", "peer": "K7ABC"})    # something moved: the quiet starts again
    clk.t += 60
    m.chan.tick()
    assert ("disconnect",) not in v.calls
    clk.t += 40
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)
    _drop(m, v)
    _link(m, v, "K7ABC")                                                   # they call us, and we see it start
    clk.t += 600
    m.chan.tick()
    assert v.calls.count(("disconnect",)) == 1                             # their link: they close it


def test_a_quick_message_carries_varas_own_figures_for_the_link(tmp_path):
    """Owner 2026-11-30: "for the how do you copy quick message is it possible to send the VARA FM metrics for the
    communication?" The fill-ins are put in as the message goes out, when VARA has measured the link."""
    st, m, v, clk = _chan(tmp_path)
    # Owner 2026-11-30, later: "we don't need Quick message for how copy or S/N. They are automated now": not a default
    assert not any("copy" in p.lower() or "{report}" in p or "{sn}" in p for p in m.chan.view()["presets"])
    m.act("csend", {"to": ["K7ABC"], "text": "Copy you fine: {report}."})
    v.st.update(sn=12.34, bitrate={"rx": 1415, "rx_level": 4, "tx": 2100, "tx_level": 5})
    _link(m, v, "K7ABC")
    m.chan.tick()
    sent = [c[1] for c in v.calls if c[0] == "chat"]
    assert sent == ["Copy you fine: VARA FM here: S/N +12.3 dB, receiving 1415 bit/s (VARA level 4), "
                    "sending 2100 bit/s (VARA level 5)."]
    assert m.chan.view()["threads"]["K7ABC"][-1]["text"] == sent[0]         # the log shows what was sent
    v.st.update(sn=-3.0, bitrate={})
    m.act("csend", {"to": ["K7ABC"], "text": "S/N {sn} dB, {rx}/{tx}. {report}"})
    m.chan.tick()
    assert [c[1] for c in v.calls if c[0] == "chat"][-1] == "S/N -3.0 dB, ?/?. VARA FM here: S/N -3.0 dB"
    v.st.update(sn=None)
    assert m.chan.link_fill("{report}", v.st, {}) == "no VARA FM figures yet"
    # a station that kept the old defaults loses the asking and the answering; its own messages are kept
    d = m.chan.load()
    d["presets"] = ["{them} de {me}: hello, how copy?", "Copy you fine. S/N {sn} dB here.", "Copy you fine: {report}.",
                    "My own line, S/N {sn}"]
    m.chan.save(d)
    assert m.chan.load()["presets"] == ["{them} de {me}: hello.", "My own line, S/N {sn}"]


def test_the_call_goes_out_after_what_the_channel_sends(tmp_path):
    """47 CFR 97.119(a): the call at the end of each communication. The channel's tick asks the link for it after
    sending (and on an open link every 9 minutes); the link decides (tests/test_vara.py)."""
    st, m, v, clk = _chan(tmp_path)
    due = [False]
    v.id_due = lambda: due[0]
    v.send_id = lambda: v.calls.append(("id",)) or due.__setitem__(0, False) or True
    m.act("join", {})
    m.act("csend", {"to": ["K7ABC"], "text": "hello"})
    _link(m, v, "K7ABC")
    due[0] = True                                                        # the link: something of ours went out
    m.chan.tick()
    assert v.calls.count(("id",)) == 1
    m.chan.tick()
    assert v.calls.count(("id",)) == 1                                   # once: not again until it is due
    clk.t += 60                                                          # quiet long enough to close the link,
    due[0] = True                                                        # but the call is due (9 minutes, a receipt)
    m.chan.tick()
    assert v.calls[-1] == ("id",)                                        # the call first: no close in the same breath
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)


def test_a_station_answered_by_its_assistant_stays_listed_while_the_assistant_is_heard(tmp_path):
    """Owner 2026-11-30, away from one station and at another: "The W9XYZ-7 stations aren't showing". With its
    operator away a station announces only its assistant's call, so its own row faded to gone although a message to
    it is answered. It stays as present as the assistant."""
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    m._event("cq_heard", {"call": "K7ABC-7"})
    m._event("cq_heard", {"call": "K7ABC-14"})
    with m.chan.lock:
        d = m.chan.load()
        d["roster"]["K7ABC-7"]["ai"] = {"of": None, "name": "Einstein", "cover": True}
        d["roster"]["K7ABC-14"]["ai"] = {"of": "K7ABC-7", "name": "Einstein"}
        m.chan.save(d)
    clk.t += 3600                                                        # an hour on: only the assistant announces
    m._event("cq_heard", {"call": "K7ABC-14"})
    by = {r["call"]: r for r in m.chan.view()["roster"]}
    assert by["K7ABC-7"]["state"] == "here" and by["K7ABC-7"]["via_ai"] == "K7ABC-14"
    assert [r["call"] for r in m.chan.summary()["stations"]] == ["K7ABC-14", "K7ABC-7"] or \
        {r["call"] for r in m.chan.summary()["stations"]} == {"K7ABC-14", "K7ABC-7"}
    with m.chan.lock:
        d = m.chan.load()
        d["roster"]["K7ABC-7"]["ai"] = None                              # its operator is back (a link said so)
        m.chan.save(d)
    assert {r["call"]: r for r in m.chan.view()["roster"]}["K7ABC-7"]["state"] == "gone"


def test_how_a_station_hears_us_is_kept_on_its_row(tmp_path):
    """Owner 2026-11-30: "the signal status should be associated with the station in the station list"."""
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    m._event("cq_heard", {"call": "K7ABC"})
    _link(m, v, "K7ABC")
    m._event("sn", {"sn": 17.4})                                         # what we measure of them
    m._event("report", {"peer": "K7ABC", "sn": 15.1, "rx": 1188.0, "tx": 566.0})   # what they measure of us
    _drop(m, v)
    r = {x["call"]: x for x in m.chan.view()["roster"]}["K7ABC"]
    assert r["sn"] == 17.4 and r["they_hear"]["sn"] == 15.1 and r["they_hear"]["rx"] == 1188.0


def test_a_reply_names_the_message_it_answers_at_both_stations(tmp_path):
    """Owner 2026-11-30: "reply to a message in VARA Chat and have the thread with its replies visually maintained
    similar to any chat application"; "The threading should be tracked on both sender and receiver"."""
    from station.vara import msg_ref
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    m._event("cq_heard", {"call": "K7ABC"})
    _link(m, v, "K7ABC")
    v.st["peer_caps"] = ["+TEST", "+ID", "+RE"]
    m._event("chat", {"peer": "K7ABC", "text": "Is the net on 146.52 or 146.55 tonight?", "seq": 1})
    asked = m.chan.view()["threads"]["K7ABC"][-1]
    m.act("csend", {"to": ["K7ABC"], "text": "146.55.", "re": asked["id"]})
    m.chan.tick()
    mine = m.chan.view()["threads"]["K7ABC"][-1]
    assert mine["re"] == {"id": asked["id"], "ref": msg_ref(asked["text"]), "dir": "in",
                          "text": "Is the net on 146.52 or 146.55 tonight?"}
    assert v.calls[-1] == ("chat", "146.55.") and v.res[-1] == msg_ref(asked["text"])   # RE <ref> goes with it
    # the other way: their reply to something we sent is found by its ref (the newest message with those words)
    m._event("chat", {"peer": "K7ABC", "text": "Thanks, see you there.", "seq": 2, "re": msg_ref("146.55.")})
    theirs = m.chan.view()["threads"]["K7ABC"][-1]
    assert theirs["re"]["id"] == mine["id"] and theirs["re"]["dir"] == "out" and theirs["re"]["text"] == "146.55."
    m._event("chat", {"peer": "K7ABC", "text": "?", "seq": 3, "re": "0000000000"})      # a message we do not have
    assert "re" not in m.chan.view()["threads"]["K7ABC"][-1]
    # on the air 2026-11-30 a reply went out before the other station's handshake had said +RE, so it was sent as a
    # quote in the words: a reply waits for the handshake
    v.st["peer_proto"] = None
    m.act("csend", {"to": ["K7ABC"], "text": "Wait for it.", "re": asked["id"]})
    m.chan.tick()
    assert v.calls[-1] == ("chat", "146.55.") and m.chan.view()["threads"]["K7ABC"][-1]["status"] == "queued"
    v.st["peer_proto"] = "HSK1"
    m.chan.tick()
    assert v.calls[-1] == ("chat", "Wait for it.") and v.res[-1] == msg_ref(asked["text"])
    # a station that cannot show a thread (a plain terminal, an older program) gets the quote in the words, once
    v.st["peer_caps"] = ["+TEST"]
    m.act("csend", {"to": ["K7ABC"], "text": "Bring the go-kit.", "re": asked["id"]})
    m.chan.tick()
    assert v.calls[-1] == ("chat", "> Is the net on 146.52 or 146.55 tonight?\nBring the go-kit.") and v.res[-1] is None
    long = "x" * 200
    m._event("chat", {"peer": "K7ABC", "text": long, "seq": 4})
    m.act("csend", {"to": ["K7ABC"], "text": "ok", "re": m.chan.view()["threads"]["K7ABC"][-1]["id"]})
    assert m.chan.view()["threads"]["K7ABC"][-1]["re"]["text"] == "x" * 70 + "…"


# ----- "Who's here?" (owner 2026-12-06: "we need the ability for a station that connects to ask who else is on the
# frequency") -----
from station import varachan as vc  # noqa: E402


def _cqs(v):
    return len([c for c in v.calls if c == ("cq",)])


def _joined(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    clk.t += 1000                                    # long past our own join: nothing of ours is pending
    m.chan.tick()
    m.chan.answer, m.chan.second_at = None, None
    return st, m, v, clk


def test_a_newcomer_is_answered_in_our_slot_once(tmp_path):
    st, m, v, clk = _joined(tmp_path)
    n = _cqs(v)
    m._event("cq_heard", {"call": "K7ABC"})          # new to us: that is "who is here?"
    slot = m.chan._slot_s()
    assert vc.ANSWER_FIRST_S["fm"] <= slot <= vc.ANSWER_FIRST_S["fm"] + (vc.ANSWER_SLOTS - 1) * vc.ANSWER_SLOT_S["fm"]
    m.chan.tick()
    assert _cqs(v) == n                              # not at once: in our slot
    clk.t += slot
    m.chan.tick()
    assert _cqs(v) == n + 1                          # our answer
    clk.t += 1
    m.chan.tick()
    assert _cqs(v) == n + 1                          # once
    clk.t += 600                                     # its keep-alive 10 min later is not a question
    m._event("cq_heard", {"call": "K7ABC"})
    clk.t += 200
    m.chan.tick()
    assert m.chan.answer is None


def test_a_quick_second_announcement_is_a_question(tmp_path):
    st, m, v, clk = _joined(tmp_path)
    m._event("cq_heard", {"call": "K7ABC"})
    m.chan.answer = None                             # (its first was answered long ago)
    m.chan.answered.clear()
    clk.t += 400                                     # here, keep-alive spacing: not a question
    m._event("cq_heard", {"call": "K7ABC"})
    assert m.chan.answer is None
    clk.t += 30                                      # 30 s after its last one: "who is here?"
    m._event("cq_heard", {"call": "K7ABC"})
    assert m.chan.answer and m.chan.answer["by"] == ["K7ABC"]


def test_no_answer_when_we_announced_since_the_question_or_were_asked_just_now(tmp_path):
    st, m, v, clk = _joined(tmp_path)
    m._event("cq_heard", {"call": "K7ABC"})
    clk.t += 2
    m.chan.announce()                                # our keep-alive went anyway: that is the answer
    n = _cqs(v)
    clk.t += 60
    m.chan.tick()
    assert _cqs(v) == n and m.chan.answer is None
    clk.t += 30                                      # asked again within ANSWER_AGAIN_S: not answered twice
    m._event("cq_heard", {"call": "K7ABC"})
    assert m.chan.answer is None


def test_several_questions_get_one_answer(tmp_path):
    st, m, v, clk = _joined(tmp_path)
    n = _cqs(v)
    m._event("cq_heard", {"call": "K7ABC"})
    m._event("cq_heard", {"call": "N0CALL"})
    assert m.chan.answer["by"] == ["K7ABC", "N0CALL"]
    clk.t += 100                                     # past every slot (at most 57 s on FM)
    m.chan.tick()
    assert _cqs(v) == n + 1


def test_a_busy_frequency_moves_the_answer_and_it_is_given_up_after_a_while(tmp_path):
    st, m, v, clk = _joined(tmp_path)
    n = _cqs(v)
    m._event("cq_heard", {"call": "K7ABC"})
    v.st["busy"] = True
    for _ in range(40):
        clk.t += 6
        m.chan.tick()
    assert _cqs(v) == n and m.chan.answer is None    # overtaken: given up after ANSWER_GIVEUP_S
    v.st["busy"] = False
    m._event("cq_heard", {"call": "N0CALL"})
    clk.t += m.chan._slot_s()
    v.st["busy"] = True
    m.chan.tick()
    v.st["busy"] = False
    clk.t += vc.ANSWER_SLOT_S["fm"]
    m.chan.tick()
    assert _cqs(v) == n + 1                          # the next slot once the frequency is clear


def test_away_nothing_answers_at_the_operators_call(tmp_path):
    st, m, v, clk = _joined(tmp_path)
    n = _cqs(v)
    st.agent.sender.here = False
    m._event("cq_heard", {"call": "K7ABC"})
    clk.t += 200
    m.chan.tick()
    assert _cqs(v) == n


def test_whos_here_asks_with_a_second_frame_only_when_one_would_read_as_a_keep_alive(tmp_path):
    st, m, v, clk = _joined(tmp_path)                # we announced 1000 s ago: past our keep-alive + grace
    m.chan.announce()                                # (a keep-alive now)
    n = _cqs(v)
    clk.t += 300                                     # 5 min later the others still count us as here
    m.act("announce", {})                            # Who's here?
    assert _cqs(v) == n + 1 and m.chan.second_at
    m.chan.tick()
    assert _cqs(v) == n + 1
    clk.t += vc.ASK_SECOND_S["fm"]
    m.chan.tick()
    assert _cqs(v) == n + 2 and m.chan.second_at is None    # the second frame makes it a question
    clk.t += 60
    m.act("announce", {})                            # a minute later: one frame is already quick enough
    assert m.chan.second_at is None
    asked = m.chan.view()["ask"]
    assert asked["at"] == clk.t and asked["answered"] == [] and asked["open_s"] > 0
    clk.t += 20
    m._event("cq_heard", {"call": "K7ABC"})          # an answer
    assert m.chan.view()["ask"]["answered"] == ["K7ABC"]


def test_joining_asks_and_a_long_absence_needs_one_frame(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    assert m.chan.view()["ask"]["at"] == clk.t and m.chan.second_at is None


def test_an_answer_to_whos_here_updates_how_we_hear_that_station(tmp_path):
    """Owner 2026-12-06: "When a station reports in on a 'Who's here?' request the S/N send/receive values should be
    added/updated accordingly for that station." VARA says "SN x" just before each CQFRAME it hears; the receive
    figure (▼) comes from it. How they hear us (▲) needs a link: a CQ frame carries a call sign only."""
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "via": [], "sn": 10.8})
    r = next(x for x in m.chan.view()["roster"] if x["call"] == "K7ABC")
    assert r["sn"] == 10.8 and r["sn_from"] == "announce" and r["sn_at"] == clk.t
    clk.t += 60
    m._event("cq_heard", {"call": "K7ABC", "via": [], "sn": 23.6})
    r = next(x for x in m.chan.view()["roster"] if x["call"] == "K7ABC")
    assert r["sn"] == 23.6 and r["sn_at"] == clk.t
    m._event("cq_heard", {"call": "K7ABC", "via": []})              # no S/N measured: the last one stays
    assert next(x for x in m.chan.view()["roster"] if x["call"] == "K7ABC")["sn"] == 23.6


def test_an_ai_link_stays_open_until_every_question_is_answered(tmp_path):
    """On the air 2026-12-07: two questions went to an AI station in one link; the first answer closed it, and the
    second answer and the map file promised with the first were lost in the other modem's buffer."""
    from station.vara import msg_ref
    st, m, v, clk = _chan(tmp_path)
    q1, q2 = "What repeaters are near me? Send a map file too.", "What mesh repeaters are near me?"
    m.act("csend", {"to": "K7ABC", "text": q1})
    m.act("csend", {"to": "K7ABC", "text": q2})
    _link(m, v, "K7ABC")
    m._event("handshake", {"peer": "K7ABC", "caps": ["+AI", "+OF=W9XYZ", "+NAME=Einstein", "+RE"]})
    m.chan.tick()
    m._event("buffer", {"bytes": 0})
    m._event("chat", {"peer": "K7ABC", "seq": 1, "text": "Four repeaters. Map file attached.", "re": msg_ref(q1)})
    for _ in range(4):
        clk.t += 10
        m.chan.tick()
    assert ("disconnect",) not in v.calls                                 # q2 is still owed
    v.st["receiving"] = {"seq": 2, "name": "repeaters.geojson", "size": 1700, "at": clk.t}
    m._event("chat", {"peer": "K7ABC", "seq": 3, "text": "Five mesh repeaters.", "re": msg_ref(q2)})
    clk.t += 60
    m.chan.tick()
    assert ("disconnect",) not in v.calls                                 # never under a file that is arriving
    v.st["receiving"] = None
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)                                 # all answered, nothing arriving: let it go


def test_a_call_vara_drops_at_once_is_not_a_try(tmp_path):
    """On the air 2026-12-07: VARA had lost its sound card, then restarted; it dropped two calls the second they were
    made, and those two spent two of the message's three tries. A call never goes out without a sound card."""
    st, m, v, clk = _chan(tmp_path)
    v.st["soundcard_ok"] = False
    m.act("csend", {"to": "K7ABC", "text": "Which roads are closed?"})
    m.chan.tick()
    assert not any(c[0] == "connect" for c in v.calls)                   # no sound card: no call
    v.st["soundcard_ok"] = True
    for _ in range(2):                                                    # VARA drops it at once, twice
        clk.t += 60
        v.calls.clear()
        m.chan.tick()
        assert v.calls and v.calls[0][0] == "connect"
        v.st.update(session="idle", peer=None)
        m._event("disconnected", {"peer": "K7ABC", "why": "disconnected"})
    it = m.chan.view()["threads"]["K7ABC"][-1]
    assert it["status"] == "queued" and not it.get("tries")
    clk.t += 60
    m.chan.tick()
    clk.t += 30                                                           # a real call that nobody answers
    v.st.update(session="idle", peer=None)
    m._event("disconnected", {"peer": "K7ABC", "why": "disconnected"})
    assert m.chan.view()["threads"]["K7ABC"][-1]["tries"] == 1


def test_an_ai_answer_is_awaited_from_when_the_question_went_out(tmp_path):
    """On the air 2026-12-07: a question queued 40 minutes before its link (the asker's modem had no sound card) was
    counted as long overdue, and the link was let go 3 s before the answer and its map file went out."""
    st, m, v, clk = _chan(tmp_path)
    v.st["soundcard_ok"] = False
    m.act("csend", {"to": "K7ABC", "text": "Which roads are closed? Send a map file too."})
    clk.t += 2400                                                        # 40 minutes with no sound card
    m.chan.tick()
    assert not any(c[0] == "connect" for c in v.calls)
    v.st["soundcard_ok"] = True
    m.chan.tick()
    assert v.calls[-1] == ("connect", "K7ABC", [])
    _link(m, v, "K7ABC")
    m._event("handshake", {"peer": "K7ABC", "caps": ["+AI", "+OF=W9XYZ", "+NAME=Einstein"]})
    m.chan.tick()
    m._event("buffer", {"bytes": 0})
    for _ in range(5):                                                   # the AI station searches for 50 s
        clk.t += 10
        m.chan.tick()
    assert ("disconnect",) not in v.calls


def test_what_a_restart_cut_off_mid_send_goes_again(tmp_path):
    """On the air 2026-12-07: the station restarted while its Einstein's map file was going out; the file stayed
    "sending" for good and was never sent again."""
    st, m, v, clk = _chan(tmp_path)
    with m.chan.lock:
        d = m.chan.load()
        th = m.chan._thread(d, "K7ABC")
        th.append({"id": "f1", "dir": "out", "kind": "file", "name": "roads.geojson", "status": "sending", "at": clk.t,
                   "by": "einstein", "tries": 0})
        th.append({"id": "c1", "dir": "out", "kind": "chat", "text": "hello", "status": "sent", "at": clk.t, "tries": 0})
        m.chan.save(d)
    m.chan.swept = False                                                  # as after a restart
    v.st.update(session="idle")
    m.chan.tick()
    got = {it["id"]: it["status"] for it in m.chan.view()["threads"]["K7ABC"]}
    assert got["f1"] == "held" and got["c1"] == "queued"


def test_who_is_here_through_a_link(tmp_path):
    """A station heard only through a digipeater hears none of the others' announcements; on a link the station at
    the other end says who it hears (HERE line, docs/VARA.md). Shown as "heard by <peer>", never more than that."""
    st, m, v, clk = _chan(tmp_path)
    me = m.call().upper()
    m._event("cq_heard", {"call": "K7ABC", "sn": 9.0})                    # heard here, first hand
    clk.t += 60
    m._event("cq_heard", {"call": "N0CALL-7"})
    got = m.chan.here_list(me, "N0CALL-7")                                # not the peer, not us
    assert [x["call"] for x in got] == ["K7ABC"] and got[0]["age_s"] == 60 and got[0]["sn"] == 9.0
    # the peer's own Einstein / operator are not told back to it (on the air 2026-12-09: every HERE line was only those)
    m._event("cq_heard", {"call": "N0CALL-14"})
    m._event("cq_heard", {"call": "N0CALL-3"})
    with m.chan.lock:
        d = m.chan.load()
        d["roster"]["N0CALL-7"]["einstein"] = "N0CALL-14"                  # its handshake said +AI=N0CALL-14
        m.chan.save(d)
    assert [x["call"] for x in m.chan.here_list(me, "N0CALL-7")] == ["N0CALL-3", "K7ABC"]
    with m.chan.lock:
        d = m.chan.load()
        d["roster"]["N0CALL-14"]["ai"] = {"of": "N0CALL-7", "name": "Einstein"}
        m.chan.save(d)
    assert "N0CALL-7" not in [x["call"] for x in m.chan.here_list(me, "N0CALL-14")]   # the Einstein's operator
    assert "N0CALL-14" in [x["call"] for x in m.chan.here_list(me, "K7ABC")]           # a third station still hears of it
    _link(m, v, "N0CALL-7")
    m._event("here_list", {"peer": "N0CALL-7", "stations": [
        {"call": "K7ABC", "age_s": 5, "sn": 20.0},                         # we hear it ourselves: row untouched
        {"call": "W9XYZ-9", "age_s": 90, "sn": None},                     # only heard by N0CALL-7
        {"call": me, "age_s": 1, "sn": None}]})                           # ourselves: ignored
    ros = {r["call"]: r for r in m.chan.view()["roster"]}
    k = ros["K7ABC"]
    assert k["how"] == "announce" and k["age_s"] == 60 and k["seen_by"]["by"] == "N0CALL-7"
    s = ros["W9XYZ-9"]
    assert s["how"] == "shared" and s["seen_by"]["by"] == "N0CALL-7" and s["age_s"] == 90 and s["state"] == "here"
    assert me not in ros
    assert "W9XYZ-9" not in [x["call"] for x in m.chan.here_list(me, "K7ABC")]   # never passed on second hand
    m._event("here_list", {"peer": "N0CALL-7", "stations": [{"call": "W9XYZ-9", "age_s": 600, "sn": None}]})
    assert {r["call"]: r for r in m.chan.view()["roster"]}["W9XYZ-9"]["age_s"] == 90   # an older sighting: ignored
    clk.t += 4 * 3600                                                      # ages out like any other row
    assert {r["call"]: r for r in m.chan.view()["roster"]}["W9XYZ-9"]["state"] == "gone"
    m.act("channel", {"via_for": "W9XYZ-9", "via": "N0CALL-7"})            # the page's "Try via N0CALL-7"
    assert {r["call"]: r for r in m.chan.view()["roster"]}["W9XYZ-9"]["via"] == ["N0CALL-7"]
    m._event("cq_heard", {"call": "W9XYZ-9"})                              # then heard here itself: first hand
    assert {r["call"]: r for r in m.chan.view()["roster"]}["W9XYZ-9"]["how"] == "announce"


def test_a_station_known_only_second_hand_is_new_when_it_announces(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m.act("join", {})
    clk.t += 1000
    m.chan.tick()
    m.chan.answer, m.chan.second_at = None, None
    with m.chan.lock:
        d = m.chan.load()
        m.chan._shared(d, "N0CALL-7", [{"call": "K7ABC", "age_s": 10, "sn": None}])
        m.chan.save(d)
    m._event("cq_heard", {"call": "K7ABC"})                                # its first announcement we hear: answered
    assert m.chan.answer and m.chan.answer["by"] == ["K7ABC"]


# ----- routes (station/routes.py): owner 2026-12-16 -----
def _row(m, call):
    return next(x for x in m.chan.view()["roster"] if x["call"] == call)


def test_a_station_is_answered_by_the_way_it_reached_us_and_direct_is_preferred(tmp_path):
    """Owner 2026-12-16: "if another station needs to use a digipeater for my station to hear it ... my station would
    probably need to use the same digipeater to communicate back", and "if the signal is good enough without the
    digipeater then it should always prefer the route without a digipeater"."""
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "via": ["N0CALL-4"]})         # only ever heard through the digipeater
    r = _row(m, "K7ABC")
    assert r["via"] == ["N0CALL-4"] and r["route_view"]["auto"] and "reached you this way" in r["route_view"]["why"]
    assert _row(m, "K7ABC")["state"] == "here"
    m.act("csend", {"to": ["K7ABC"], "text": "over the hill"})
    assert v.calls[-1] == ("connect", "K7ABC", ["N0CALL-4"])
    _link(m, v, "K7ABC")
    _drop(m, v)
    # heard directly as well: direct, though the relayed path is still known
    clk.t += 60
    m._event("cq_heard", {"call": "K7ABC", "via": []})
    r = _row(m, "K7ABC")
    assert r["via"] == [] and r["route_view"]["why"] == "heard directly"
    assert r["route_view"]["options"] == [{"via": ["N0CALL-4"], "why": "it reached you this way"}]
    assert m.chan.view()["route_note"]["call"] == "K7ABC" and m.chan.view()["route_note"]["via"] == []
    # ... unless the direct link was measured weak, in either direction (a margin keeps it from flipping back)
    v.st.update(session="connected", peer="K7ABC", peer_proto="HSK1")
    m._event("connected", {"peer": "K7ABC", "via": []})                  # it called us direct
    m._event("report", {"peer": "K7ABC", "sn": 1.0, "rx": None, "tx": None})   # it hears us at 1 dB
    _drop(m, v)
    assert _row(m, "K7ABC")["via"] == ["N0CALL-4"] and "direct is weak" in _row(m, "K7ABC")["route_view"]["why"]
    v.st.update(session="connected", peer="K7ABC", peer_proto="HSK1")
    m._event("connected", {"peer": "K7ABC", "via": []})
    m._event("report", {"peer": "K7ABC", "sn": 4.0, "rx": None, "tx": None})   # above 3 dB, not by the margin
    _drop(m, v)
    assert _row(m, "K7ABC")["via"] == ["N0CALL-4"]
    v.st.update(session="connected", peer="K7ABC", peer_proto="HSK1")
    m._event("connected", {"peer": "K7ABC", "via": []})
    m._event("report", {"peer": "K7ABC", "sn": 9.0, "rx": None, "tx": None})
    _drop(m, v)
    assert _row(m, "K7ABC")["via"] == []
    # pinned by the operator: never changed by what is heard
    m.act("channel", {"via_for": "K7ABC", "route": "via", "via": "N0CALL-8"})
    m._event("cq_heard", {"call": "K7ABC", "via": []})
    r = _row(m, "K7ABC")
    assert r["via"] == ["N0CALL-8"] and not r["route_view"]["auto"] and r["via_by"] == "you"
    m.act("channel", {"via_for": "K7ABC", "route": "direct"})
    m._event("cq_heard", {"call": "K7ABC", "via": ["N0CALL-4"]})
    assert _row(m, "K7ABC")["via"] == [] and not _row(m, "K7ABC")["route_view"]["auto"]
    m.act("channel", {"via_for": "K7ABC", "route": "auto"})
    assert _row(m, "K7ABC")["route_view"]["auto"]
    with pytest.raises(ValueError, match="which digipeater"):
        m.act("channel", {"via_for": "K7ABC", "route": "via", "via": ""})


def test_a_call_with_no_answer_is_tried_once_by_another_route(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "via": ["N0CALL-4"]})
    clk.t += 30
    m._event("cq_heard", {"call": "K7ABC", "via": []})                   # an announcement heard direct: one direction
    m.act("csend", {"to": ["K7ABC"], "text": "hello"})
    assert v.calls[-1] == ("connect", "K7ABC", [])                       # direct first
    v.st.update(session="idle", peer=None)
    clk.t += 20
    m._event("disconnected", {"peer": "K7ABC", "why": "no answer"})
    it = m.chan.view()["threads"]["K7ABC"][-1]
    assert it["status"] == "queued" and it["tries"] == 0 and it["why"] == "no answer direct: trying via N0CALL-4"
    assert _row(m, "K7ABC")["via"] == ["N0CALL-4"] and "no answer" in _row(m, "K7ABC")["route_view"]["why"]
    clk.t += 9
    m.chan.tick()
    assert v.calls[-1] == ("connect", "K7ABC", ["N0CALL-4"])             # once, through the relay
    v.st.update(session="idle", peer=None)
    clk.t += 20
    m._event("disconnected", {"peer": "K7ABC", "why": "no answer"})
    it = m.chan.view()["threads"]["K7ABC"][-1]
    assert it["tries"] == 1                                              # no second free try: this one counted
    # half an hour after the failed calls, a frame heard directly is believed again
    clk.t += vc.routes.HEARD_RETRY_S
    m._event("cq_heard", {"call": "K7ABC", "via": []})
    assert _row(m, "K7ABC")["via"] == [] and _row(m, "K7ABC")["route_view"]["why"] == "heard directly"


def test_a_direct_link_that_comes_up_forgets_the_failed_direct_call_at_once(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "via": ["N0CALL-4"]})
    m._event("cq_heard", {"call": "K7ABC", "via": []})
    m.act("csend", {"to": ["K7ABC"], "text": "hello"})
    v.st.update(session="idle", peer=None)
    clk.t += 20
    m._event("disconnected", {"peer": "K7ABC", "why": "no answer"})
    assert _row(m, "K7ABC")["via"] == ["N0CALL-4"]
    clk.t += 60
    m._event("cq_heard", {"call": "K7ABC", "via": []})                   # heard directly again: hearing it is not
    assert _row(m, "K7ABC")["via"] == ["N0CALL-4"]                       # being heard by it (on the air 2026-12-17)
    clk.t += 60
    m._event("connected", {"peer": "K7ABC", "dir": "in", "via": []})     # it called us direct: it hears us
    assert _row(m, "K7ABC")["via"] == []


def test_a_station_only_heard_by_a_relaying_station_is_reached_through_it(tmp_path):
    """Auto uses a station that reports hearing it only when that station says it relays (+DIGI=<call>)."""
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "N0CALL-7", "via": []})
    _link(m, v, "N0CALL-7")
    m._event("handshake", {"peer": "N0CALL-7", "caps": ["+TEST", "+ID"]})
    m._event("here_list", {"peer": "N0CALL-7", "stations": [{"call": "W9XYZ-9", "age_s": 30, "sn": None}]})
    assert _row(m, "W9XYZ-9")["via"] == []                                # it does not say it relays
    m._event("handshake", {"peer": "N0CALL-7", "caps": ["+TEST", "+ID", "+DIGI=N0CALL-4"]})
    m._event("here_list", {"peer": "N0CALL-7", "stations": [{"call": "W9XYZ-9", "age_s": 30, "sn": None}]})
    r = _row(m, "W9XYZ-9")
    assert r["via"] == ["N0CALL-4"] and "heard by N0CALL-7" in r["route_view"]["why"]
    assert _row(m, "N0CALL-7")["digi"] == "N0CALL-4" and "N0CALL-4" in m.chan.view()["relays"]
    # a relay added by hand is only a last resort, after a direct call has failed
    m.act("channel", {"relay_add": "K7ABC-10"})
    m._event("cq_heard", {"call": "W9XYZ-3", "via": []})
    assert m.chan.view()["my_relays"] == ["K7ABC-10"] and _row(m, "W9XYZ-3")["via"] == []
    m.act("channel", {"relay_remove": "K7ABC-10"})
    assert m.chan.view()["my_relays"] == []


def test_an_announcement_goes_out_by_each_route_and_a_question_is_answered_the_way_it_came(tmp_path):
    """Owner 2026-12-16: an EOC with a hill between it and half its operators announces through the digipeater for
    them and without it for the others."""
    st, m, v, clk = _chan(tmp_path)
    cqs = []
    v.cq = lambda via=(): cqs.append(list(via))
    m.act("channel", {"routes": [{"via": "", "on": True}, {"via": "n0call-4", "on": True, "every": 2},
                                 {"via": "N0CALL-8", "on": False}]})
    assert [(r["via"], r["on"]) for r in m.chan.view()["routes"]] == [([], True), (["N0CALL-4"], True), (["N0CALL-8"], False)]
    m.act("join", {})                                                    # a question: every enabled route
    assert cqs == [[]]
    v.st["busy"] = True
    clk.t += 10
    m.chan.tick()
    assert cqs == [[]]                                                   # the next frame waits for a clear frequency
    v.st["busy"] = False
    m.chan.tick()
    assert cqs == [[], ["N0CALL-4"]]
    clk.t += 601                                                         # keep-alive 1 (n = 1): direct only
    m.chan.tick()
    clk.t += 30
    m.chan.tick()
    assert cqs[2:] == [[]]
    clk.t += 601                                                         # keep-alive 2: the relayed route's turn
    m.chan.tick()
    clk.t += 13
    m.chan.tick()
    assert cqs[3:] == [[], ["N0CALL-4"]]
    # a question that came through another digipeater is answered through it too
    clk.t += 100
    m._event("cq_heard", {"call": "K7ABC", "via": ["W9XYZ-9"]})          # new to us: "who is here?"
    clk.t += 120
    m.chan.tick()
    clk.t += 7
    m.chan.tick()
    assert cqs[5:] == [[], ["W9XYZ-9"]]                                  # (not the every-other route's turn)
    with pytest.raises(ValueError, match="at most 3"):
        m.act("channel", {"routes": [{"via": c} for c in ("N0CALL-1", "N0CALL-2", "N0CALL-3", "N0CALL-4")]})
    m.act("channel", {"routes": [{"via": "", "on": False}]})             # something must announce
    assert m.chan.view()["routes"] == [{"via": [], "on": True}]


def test_a_station_heard_through_a_relay_gets_twice_the_time_before_it_greys(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "via": ["N0CALL-4"]})
    clk.t += 15 * 60
    assert _row(m, "K7ABC")["state"] == "here"                            # its relayed route may be every other one
    clk.t += 10 * 60
    assert _row(m, "K7ABC")["state"] == "quiet"


def test_on_ardop_a_relayed_announce_route_is_a_check_in_link(tmp_path):
    """An ARDOP ID frame names no digipeaters, so a relayed route there is a short link through the relay to the
    stations named on it: the handshake and nothing more. It proves the path, which Auto then uses."""
    st, m, v, clk = _chan(tmp_path)
    m.chan._ardop = lambda: True
    cqs = []
    v.cq = lambda via=(): cqs.append(list(via))
    m.act("channel", {"routes": [{"via": ""}, {"via": "N0CALL-4", "check": ["k7abc", "N0CALL-4", "W9XYZ-3"]}]})
    assert m.chan.view()["routes"][1]["check"] == ["K7ABC", "W9XYZ-3"]    # the relay itself is not a station to check
    m.act("join", {})
    clk.t += 30
    m.chan.tick()
    assert cqs == [[]] and not any(c[0] == "connect" for c in v.calls)   # a question: ID frame only, no links
    clk.t += 601
    m.chan.tick()                                                         # the keep-alive: direct frame ...
    assert cqs == [[], []]
    m.chan.tick()                                                         # ... then the check-ins, one link at a time
    assert v.calls[-1] == ("connect", "K7ABC", ["N0CALL-4"])
    assert m.chan.view()["threads"].get("K7ABC", []) == []                # not a chat line
    _link(m, v, "K7ABC")
    m.chan.tick()
    assert not any(c[0] == "chat" for c in v.calls)                       # after the handshake only
    v.st["peer_proto"] = "HSK1"
    m._event("handshake", {"peer": "K7ABC", "caps": ["+TEST"]})
    m.chan.tick()
    assert not any(c[0] in ("chat", "file") for c in v.calls)             # nothing is said on it
    r = _row(m, "K7ABC")
    assert r["via"] == ["N0CALL-4"] and r["state"] == "here" and r["waiting"] == 0
    clk.t += 25
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)
    _drop(m, v)
    clk.t += 1
    m.chan.tick()
    assert v.calls[-1] == ("connect", "W9XYZ-3", ["N0CALL-4"])
    v.st.update(session="idle", peer=None)
    clk.t += 20
    m._event("disconnected", {"peer": "W9XYZ-3", "why": "no answer"})    # no answer: one call, no retries
    clk.t += 120
    m.chan.tick()
    assert [c for c in v.calls if c[0] == "connect"][-1] == ("connect", "W9XYZ-3", ["N0CALL-4"])
    assert len([c for c in v.calls if c[0] == "connect"]) == 2
    st.agent.sender.here = False                                          # you left: no check-ins go out
    clk.t += 1300
    m.chan.tick()
    assert len([c for c in v.calls if c[0] == "connect"]) == 2


def test_a_close_the_modem_never_confirms_is_dropped(tmp_path):
    """On the air 2026-12-17: an ARDOP FM link through a digipeater closed at the far end, the confirmation never
    came back, and the caller's TNC held the frequency for its 120 s timeout while DISCONNECT was repeated."""
    st, m, v, clk = _chan(tmp_path)
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    _link(m, v, "K7ABC")
    m.chan.tick()
    m._event("buffer", {"bytes": 0})
    clk.t += 120
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)
    clk.t += vc.CLOSE_S - 1
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)                # asked again; still the modem's to finish
    clk.t += 2
    m.chan.tick()
    assert v.calls[-1][0] == "abort"                     # the link is still up: dropped
    m.chan.link_via = ["N0CALL-4"]                       # through a relay it gets twice as long
    clk.t += 5
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)
    clk.t += vc.CLOSE_S + 1
    m.chan.tick()
    assert v.calls[-1] == ("disconnect",)
    clk.t += vc.CLOSE_S
    m.chan.tick()
    assert v.calls[-1][0] == "abort"


def test_a_link_that_came_up_at_our_end_only_is_dropped(tmp_path):
    """On the air 2026-12-17: a call through a digipeater was CONNECTED here, the far TNC never got its confirmation
    and gave up, and ours held the dead link and the frequency for 300 s."""
    for taken in (False, True):
        st, m, v, clk = _chan(tmp_path / str(taken))
        m.act("csend", {"to": "K7ABC", "text": "hello"})
        m.chan.tick()
        v.st.update(session="connected", peer="K7ABC", peer_proto=None, buffer=80)
        m._event("connected", {"peer": "K7ABC", "via": []})
        m.chan.tick()
        clk.t += vc.DEAD_S - 5
        m.chan.tick()
        assert not any(c[0] == "abort" for c in v.calls)
        if taken:
            v.st.update(buffer=0)                        # a station with no handshake that takes our bytes: a link
        clk.t += 10
        m.chan.tick()
        assert any(c[0] == "abort" for c in v.calls) is (not taken)
        if not taken:
            assert [it.get("tries") for it in m.chan.load()["threads"]["K7ABC"] if it["dir"] == "out"] == [1]


def test_a_link_that_stops_passing_anything_is_dropped(tmp_path):
    """On the air 2026-12-17: a link through a digipeater shook hands, then every data burst reached the digipeater
    undecodable; our buffer sat at 187 bytes for six minutes and neither TNC let the frequency go."""
    for moving in (False, True):
        st, m, v, clk = _chan(tmp_path / str(moving))
        m.act("csend", {"to": "K7ABC", "text": "hello"})
        m.chan.tick()
        v.st.update(session="connected", peer="K7ABC", peer_proto="hsk", buffer=187, kind="fm")
        m._event("connected", {"peer": "K7ABC", "via": []})
        m.chan.tick()
        for _ in range(5):
            clk.t += vc.STUCK_S["fm"] / 4 - 1
            if moving:
                v.st["buffer"] -= 20                     # a slow link that still moves is left alone
            m.chan.tick()
        assert any(c[0] == "abort" for c in v.calls) is (not moving)
        if not moving:
            assert [it.get("tries") for it in m.chan.load()["threads"]["K7ABC"] if it["dir"] == "out"] == [1]


def test_a_link_dropped_for_passing_nothing_counts_against_its_route(tmp_path):
    """On the air 2026-12-18: a link through a relay came up, passed nothing and was dropped; the next try went
    through the same relay again, because the link coming up had just made it the way that works."""
    st, m, v, clk = _chan(tmp_path)
    m._event("cq_heard", {"call": "K7ABC", "via": []})
    clk.t += 5
    m._event("cq_heard", {"call": "K7ABC", "via": ["N0CALL-4"]})
    d = m.chan.load()
    d["roster"]["K7ABC"]["fail"] = {"direct": clk.t}                 # so Auto is on the relay
    m.chan.save(d)
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    m.chan.tick()
    assert v.calls[-1] == ("connect", "K7ABC", ["N0CALL-4"])
    v.st.update(session="connected", peer="K7ABC", peer_proto="hsk", buffer=187, kind="fm")
    m._event("connected", {"peer": "K7ABC", "via": ["N0CALL-4"]})
    m.chan.tick()
    for _ in range(9):
        clk.t += vc.STUCK_S["fm"] / 4 - 1
        m.chan.tick()
    assert any(c[0] == "abort" for c in v.calls)
    r = m.chan.load()["roster"]["K7ABC"]
    assert r["fail"].get("N0CALL-4") and r["via"] == []              # both failed: direct, the older failure, is next


def test_ways_that_have_all_failed_take_turns():
    """On the air 2026-12-17: a direct call failed, the one relayed call after it was stopped by the TNC, and the
    last two tries both went direct again."""
    from station import routes
    now = 10_000.0
    r = {"call": "K7ABC", "direct_at": now - 600, "relay": {"via": ["N0CALL-10"], "at": now - 900}}
    d = {"roster": {"K7ABC": r}}
    assert routes.choose(d, r, now)["via"] == []                             # heard directly: direct
    r["fail"] = {"direct": now - 100}
    assert routes.choose(d, r, now)["via"] == ["N0CALL-10"]                  # direct failed: the relay
    r["fail"]["N0CALL-10"] = now - 50
    assert routes.choose(d, r, now)["via"] == []                             # both failed, direct longer ago
    r["fail"]["direct"] = now - 10
    ch = routes.choose(d, r, now)
    assert ch["via"] == ["N0CALL-10"] and "taking turns" in ch["why"]        # then the relay again
    r["direct_at"] = now                                                     # heard since: not being heard by it
    assert routes.choose(d, r, now)["via"] == ["N0CALL-10"]
    del r["fail"]["direct"]                                                  # a direct link came up: direct
    assert routes.choose(d, r, now)["via"] == []
