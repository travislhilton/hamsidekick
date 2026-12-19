"""VARA on the station (station/varalink.py, owner 2026-11-15 "build both"; 2026-11-16 one modem per data radio,
"taking turns" with Winlink Express or separate): only on data (Winlink) radios, transmitting only with its Transmit
switch on, the operator present and data privileges at its frequency; listening stops when any of that fails;
Winlink Express handoff; received files offered as downloads only."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from station import varalink
from station.server import serve
from tests.test_agent import _station
from tests.test_history import _post


class FakeVara:
    made = []

    def __init__(self, **kw):
        self.kw, self.calls, self.started, self.stopped = kw, [], False, False
        self.st = {"link": "up", "session": "idle", "listening": False, "peer": None}
        FakeVara.made.append(self)

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def state(self):
        return dict(self.st)

    def _tx(self):
        ok, why = self.kw["tx_allowed"]()
        if not ok:
            from station.vara import VaraRefused
            raise VaraRefused(why)

    def listen(self, on):
        if on:
            self._tx()
        self.calls.append(("listen", on))
        self.st["listening"] = on

    def connect(self, call, via=()):
        self._tx()
        self.calls.append(("connect", call, list(via)))

    def send_chat(self, text, re=None):
        self._tx()
        self.calls.append(("chat", text))
        self.res = getattr(self, "res", []) + [re]

    def send_file(self, name, data):
        self._tx()
        self.calls.append(("file", name, data))

    def cq(self, via=()):
        self._tx()
        self.calls.append(("cq",))

    def disconnect(self):
        self.calls.append(("disconnect",))

    def abort(self, why):
        self.calls.append(("abort", why))


class Ptt:
    def __init__(self):
        self.on = True

    def allowed(self, rid):
        return (True, "") if self.on else (False, "transmit is switched off for this radio (Radios… → Transmit)")


class Sender:
    here = True

    def present(self):
        return self.here


def _st(tmp_path, freq=7.103, cls="general", role="winlink"):
    st = _station(tmp_path)
    rid = next(iter(st.radios))
    st.radios[rid].update(role=role, freq_mhz=freq)
    st.ptt = Ptt()
    st.agent.sender = Sender()
    st.agent.cfg["license_class"] = cls
    st.me = "W9XYZ"
    st._vara = varalink.Link(st, factory=FakeVara)
    return st, rid


def test_vara_runs_only_on_the_winlink_radio(tmp_path):
    st, rid = _st(tmp_path, role="nets")
    with pytest.raises(ValueError, match="Winlink"):
        st.vara.settings({"enabled": True, "radio": rid})
    st.radios[rid]["role"] = "winlink"
    v = st.vara.settings({"enabled": True, "kind": "hf", "bw": 500})
    assert v["modems"][0]["cfg"]["radio"] == rid and FakeVara.made[-1].started
    assert FakeVara.made[-1].kw["mycall"] == "W9XYZ" and FakeVara.made[-1].kw["bw"] == 500
    with pytest.raises(ValueError, match="bandwidth"):
        st.vara.settings({"bw": 1000})


@pytest.mark.parametrize("change, why", [
    (lambda st, rid: setattr(st.ptt, "on", False), "switched off"),
    (lambda st, rid: setattr(st.agent.sender, "here", False), "not at the dashboard"),
    (lambda st, rid: st.agent.cfg.update(license_class=""), "license class"),
    (lambda st, rid: st.agent.cfg.update(license_class="technician"), ""),          # 40 m data: not a Technician's
    (lambda st, rid: st.radios[rid].update(freq_mhz=None), "frequency"),
])
def test_every_transmission_needs_switch_presence_and_privileges(tmp_path, change, why):
    st, rid = _st(tmp_path)
    st.vara.settings({"enabled": True})
    assert st.vara.modem(rid).tx_allowed() == (True, "")
    st.vara.act("connect", {"call": "k7abc"})
    change(st, rid)
    ok, said = st.vara.modem(rid).tx_allowed()
    assert not ok and why in said
    with pytest.raises(ValueError):
        st.vara.act("chat", {"text": "hello"})
    assert FakeVara.made[-1].calls == [("connect", "K7ABC", [])]


def test_listening_stops_when_the_operator_leaves(tmp_path):
    st, rid = _st(tmp_path)
    st.vara.settings({"enabled": True})
    st.vara.act("listen", {"on": True})
    assert st.vara.check() == {rid: None}
    st.agent.sender.here = False
    assert "not at the dashboard" in st.vara.check()[rid]
    assert FakeVara.made[-1].calls[-1] == ("listen", False) and st.vara.modem(rid).last_event["name"] == "listen_off"


def test_handoff_to_winlink_express_and_back(tmp_path, monkeypatch):
    st, rid = _st(tmp_path)
    st.vara.settings({"enabled": True})
    first = FakeVara.made[-1]
    v = st.vara.act("handoff", {})["modems"][0]
    assert first.stopped and v["state"] is None and v["cfg"]["handed_off"] and v["status"]["key"] == "express"
    with pytest.raises(ValueError, match="Winlink Express"):
        st.vara.act("chat", {"text": "x"})
    monkeypatch.setattr(st.vara, "_express", lambda: True)
    with pytest.raises(ValueError, match="still open"):
        st.vara.act("takeback", {})
    monkeypatch.setattr(st.vara, "_express", lambda: False)
    v = st.vara.act("takeback", {})["modems"][0]
    assert not v["cfg"]["handed_off"] and FakeVara.made[-1] is not first and FakeVara.made[-1].started


def test_vara_over_http_and_received_files_are_downloads(tmp_path):
    st, rid = _st(tmp_path)
    inbox = st.data / "vara" / "radios" / rid / "inbox"
    inbox.mkdir(parents=True)
    (inbox / "20261115-1200-K7ABC-map.html").write_bytes(b"<script>alert(1)</script>")
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        v = _post(base, "/api/vara/settings", {"enabled": True, "radio": rid})
        assert v["modems"][0]["tx_ok"] and v["modems"][0]["inbox"][0]["name"].endswith("map.html")
        _post(base, "/api/vara/connect", {"call": "K7ABC"})
        import base64
        _post(base, "/api/vara/file", {"name": "plan.pdf", "data": base64.b64encode(b"%PDF").decode()})
        _post(base, "/api/vara/chat", {"text": "73"})
        assert [c[0] for c in FakeVara.made[-1].calls] == ["connect", "file", "chat"]
        with urllib.request.urlopen(base + "/api/vara/inbox/20261115-1200-K7ABC-map.html") as r:
            assert r.headers["Content-Type"] == "application/octet-stream"
            assert r.headers["Content-Disposition"].startswith("attachment")
            assert r.headers["X-Content-Type-Options"] == "nosniff"
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/api/vara/inbox/..%2Fvara.json")
        with urllib.request.urlopen(base + "/api/vara") as r:
            assert json.loads(r.read())["modems"][0]["cfg"]["enabled"]
    finally:
        srv.shutdown()


def _two(tmp_path):
    """A station with two data radios: FTM (VARA FM) and IC (VARA HF)."""
    st, a = _st(tmp_path, freq=145.07)
    b = "ic2"
    st.radios[a]["name"] = "FTM-150R"
    st.radios[b] = dict(st.radios[a], id=b, name="IC-705", role="winlink", freq_mhz=14.13)
    return st, a, b


def test_two_modems_on_two_radios_run_at_once_each_with_its_own_ports_log_and_turn(tmp_path, monkeypatch):
    """Owner 2026-11-16: one VARA FM for Winlink Express and a separate radio / VARA for chat and files; several VARA
    sessions at once; a modem shared with Winlink Express takes turns."""
    FakeVara.made.clear()
    st, a, b = _two(tmp_path)
    v = st.vara.settings({"radio": a, "kind": "fm", "use": "shared", "enabled": True})
    assert v["modems"][0]["cfg"]["cmd_port"] == 8300
    v = st.vara.settings({"radio": b, "kind": "hf", "use": "chat", "enabled": True})
    m = {x["radio"]: x for x in v["modems"]}
    assert (m[b]["cfg"]["cmd_port"], m[b]["cfg"]["data_port"]) == (8310, 8311)      # the next free pair, suggested
    fa, fb = FakeVara.made[-2], FakeVara.made[-1]
    assert (fa.kw["cmd_port"], fb.kw["cmd_port"]) == (8300, 8310) and fa.kw["kind"] == "fm"
    monkeypatch.setattr(st.vara, "_express", lambda: True)
    assert fa.kw["winlink_open"]() is True                    # shared: steps aside while Winlink Express is open
    assert fb.kw["winlink_open"]() is False                   # chat only: Express uses another modem
    assert fa.kw["log_dir"] != fb.kw["log_dir"]
    st.vara.act("connect", {"radio": a, "call": "K7ABC"})
    st.vara.act("connect", {"radio": b, "call": "N0CALL"})     # two sessions at once
    assert fa.calls == [("connect", "K7ABC", [])] and fb.calls == [("connect", "N0CALL", [])]
    with pytest.raises(ValueError, match="already FTM"):
        st.vara.settings({"radio": b, "cmd_port": 8300})       # each copy of VARA needs its own ports
    with pytest.raises(ValueError, match="which radio"):
        st.vara.act("chat", {"text": "x"})                      # two modems: the radio is named
    with pytest.raises(ValueError, match="only a modem shared"):
        st.vara.act("handoff", {"radio": b})
    st.radios[b]["freq_mhz"] = 14.20                           # phone segment: no data for a General
    assert not st.vara.modem(b).tx_allowed()[0] and st.vara.modem(a).tx_allowed()[0]


def test_a_winlink_express_only_modem_is_never_opened(tmp_path):
    FakeVara.made.clear()
    st, a, b = _two(tmp_path)
    v = st.vara.settings({"radio": a, "kind": "fm", "use": "winlink", "enabled": True})
    assert FakeVara.made == [] and v["modems"][0]["status"]["key"] == "winlink"
    with pytest.raises(ValueError, match="Winlink Express only"):
        st.vara.act("connect", {"radio": a, "call": "K7ABC"})
    v = st.vara.settings({"radio": a, "remove": True})
    assert v["modems"] == [] and [r["modem"] for r in v["radios"]] == [False, False]


def test_the_one_modem_from_before_becomes_a_shared_modem(tmp_path):
    st, rid = _st(tmp_path)
    (st.data / "vara.json").write_text(json.dumps({"enabled": True, "radio": rid, "kind": "fm", "cmd_port": 8400,
                                                   "data_port": 8401, "handed_off": False}))
    m = st.vara.view()["modems"][0]
    assert m["cfg"]["use"] == "shared" and m["cfg"]["cmd_port"] == 8400 and m["cfg"]["enabled"]
    assert st.vara.modem(rid).dir() == st.data / "vara"        # its log and received files stay where they were


def test_a_vara_fm_modem_says_narrow_or_wide(tmp_path):
    st, rid = _st(tmp_path, freq=145.07)
    v = st.vara.settings({"radio": rid, "kind": "fm", "fm_width": "wide", "enabled": True})
    assert v["modems"][0]["cfg"]["fm_width"] == "wide"
    with pytest.raises(ValueError, match="narrow or wide"):
        st.vara.settings({"radio": rid, "fm_width": "medium"})


def test_ad_hoc_channels_go_over_vara_and_install_with_one_click(tmp_path):
    """Owner 2026-11-16: "a shortcut to send my reserved ad-hoc data over a VARA connection if one is already set up
    and when it arrives on the other side to have a click and install for a special kind of file like that"."""
    import json
    st, rid = _st(tmp_path, freq=445.525, cls="technician")
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        _post(base, "/api/vara/settings", {"enabled": True, "radio": rid})
        _post(base, "/api/vara/connect", {"call": "K7ABC"})
        with pytest.raises(urllib.error.HTTPError):                     # nothing reserved yet
            _post(base, "/api/vara/adhoc", {})
        _post(base, "/api/adhoc", {"add": {"freq_mhz": 445.525, "kind": "data", "width": "wide", "name": "VARA 1"}})
        _post(base, "/api/adhoc", {"add": {"freq_mhz": 446.525, "kind": "voice", "name": "tac 1"}})
        _post(base, "/api/vara/adhoc", {})
        what, name, data = FakeVara.made[-1].calls[-1]
        assert what == "file" and name.endswith(varalink.ADHOC_SUFFIX)
        assert json.loads(data)["format"] == "hamsidekick-adhoc-channels"
        # the other side: the file lands in its inbox and is offered to Install (read as data, never run)
        _post(base, "/api/adhoc", {"clear": "data"})
        _post(base, "/api/adhoc", {"clear": "voice"})
        inbox = st.data / "vara" / "radios" / rid / "inbox"
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / ("20261116-1200-K7ABC-" + name)).write_bytes(data)
        (inbox / "20261116-1201-K7ABC-bad.hsadhoc").write_bytes(b"<script>")
        with urllib.request.urlopen(base + "/api/vara") as r:
            got = {f["name"]: f.get("adhoc") for f in json.loads(r.read())["modems"][0]["inbox"]}
        good = "20261116-1200-K7ABC-" + name
        assert got[good]["channels"] == 2 and got[good]["voice"] == 1 and got["20261116-1201-K7ABC-bad.hsadhoc"] is None
        r = _post(base, "/api/adhoc/install", {"name": good})
        assert r["report"]["added"] == 2
        with urllib.request.urlopen(base + "/api/adhoc") as h:
            assert {(a["freq_mhz"], a["alias"]) for a in json.loads(h.read())["adhoc"]} == {(445.525, "VARA 1"),
                                                                                       (446.525, "TAC 1")}
        with pytest.raises(urllib.error.HTTPError):
            _post(base, "/api/adhoc/install", {"name": "20261116-1201-K7ABC-bad.hsadhoc"})
        with pytest.raises(urllib.error.HTTPError):
            _post(base, "/api/adhoc/install", {"name": "../vara.json"})
    finally:
        srv.shutdown()


def _vara_folder(root, name, port, ini="VARAFM.ini"):
    d = root / name
    d.mkdir(parents=True)
    (d / ini).write_text(f"[Setup]\r\nPTTPort=COM1\r\nTCP Command Port={port}\r\nKISS Port=8100\r\n", encoding="latin-1")
    return d


def test_the_vara_copies_on_this_pc_are_never_suggested_and_name_the_one_not_answering(tmp_path):
    """Owner 2026-11-17: Winlink Express on a VARA FM at 8300, a second VARA FM (C:\\VARA FM 2) on 8310 for chat. The
    suggestion offered 8300/8301 again, and "not answering on 127.0.0.1:8310" could not say which copy was meant."""
    pc = tmp_path / "C"
    _vara_folder(pc, "VARA", 8400, "VARA.ini")
    _vara_folder(pc, "VARA FM", 8300)
    two = _vara_folder(pc, "VARA FM 2", 8310)
    (pc / "Other").mkdir()
    assert varalink.vara_copies([pc, tmp_path / "missing"]) == {8400: str(pc / "VARA"), 8300: str(pc / "VARA FM"),
                                                                  8310: str(two)}
    st, a, b = _two(tmp_path / "st")
    st.vara.scan_copies = lambda: varalink.vara_copies([pc])
    assert st.vara.suggest_ports() == (8320, 8321)              # Express's 8300 and the second copy's 8310 are taken
    v = st.vara.settings({"radio": a, "kind": "fm", "use": "chat", "enabled": True})
    assert v["modems"][0]["cfg"]["cmd_port"] == 8320
    c = dict(st.vara.modem_cfg(a), cmd_port=8310)
    t = st.vara.down_text(c)
    assert "is " + str(two) + " open?" in t and "close VARA and open it again" in t
    t = st.vara.down_text(dict(c, cmd_port=8330))
    assert "no copy of VARA on this PC is set to 8330" in t and "VARA FM 2 8310" in t and "TCP port 8330" in t
    assert "that PC" in st.vara.down_text(dict(c, host="192.168.1.20"))
    st.vara.scan_copies, st.vara._copies_at = (lambda: {}), -1e9  # none found (not Windows): the old plain sentence
    assert "is that copy of VARA open?" in st.vara.down_text(c)


def test_two_copies_of_vara_keying_one_radio_are_named(tmp_path):
    """Owner 2026-11-18: VARA FM 2 (its own Digirig) kept VARA FM's RA-Board PTT device after the folder was copied:
    its announcements keyed the Winlink radio and never went out on the chat frequency."""
    pc = tmp_path / "C"
    ra = "RA-Board Device Path=\\\\?\\hid#vid_0d8c&pid_0012&mi_03#8&abc&0&0000#{x}\r\n"
    for name, port, card, dev in (("VARA FM", 8300, "Digirig Lite (USB Audio Device)", "abc"),
                                  ("VARA FM 2", 8310, "Digirig Lite 2 (USB Aud", "abc"),
                                  ("VARA HF", 8400, "Digirig Lite (USB Audio Device)", "abc"),   # same card: fine
                                  ("VARA FM 3", 8320, "Third (USB Aud", "def")):
        d = pc / name
        d.mkdir(parents=True)
        (d / "VARAFM.ini").write_text(f"[Soundcard]\r\nInput Device Name={card}\r\nOutput Device Name={card}\r\n"
                                      + ra.replace("abc", dev) + f"[PTT]\r\nTCP Command Port={port}\r\n",
                                      encoding="latin-1")
    w = varalink.vara_ptt_clashes([pc])
    assert set(w) == {8310}                       # two copies on VARA FM's card: VARA FM 2 is the odd one out
    assert w[8310].startswith("VARA FM 2 keys the radio of VARA FM:") and "Digirig Lite 2" in w[8310]
    (pc / "VARA HF" / "VARAFM.ini").unlink()
    w = varalink.vara_ptt_clashes([pc], born=lambda d: {"VARA FM": 2.0, "VARA FM 2": 1.0}.get(d.name, 0.0))
    assert set(w) == {8300} and w[8300].startswith("VARA FM keys the radio of VARA FM 2")   # a tie: the newer folder is the copy
    st, a, b = _two(tmp_path / "st")
    st.vara.scan_clashes = lambda: varalink.vara_ptt_clashes([pc])
    st.vara.settings({"radio": a, "kind": "fm", "use": "chat", "enabled": True, "cmd_port": 8310})
    assert "keys the radio of VARA FM" in st.vara.view()["modems"][0]["warn"]
    st.vara.settings({"radio": a, "cmd_port": 8320})
    st.vara._clashes_at = -1e9
    assert st.vara.view()["modems"][0]["warn"] is None


def test_each_modem_can_add_an_ssid_to_the_stations_callsign(tmp_path):
    """Owner 2026-11-17: "My call sign is <call>, but I want to use <call>-8 on the -8 station" - per modem, the
    station's own callsign (net logs, Einstein, IDs) unchanged."""
    FakeVara.made.clear()
    st, a, b = _two(tmp_path)
    st.me = "W9XYZ"
    v = st.vara.settings({"radio": a, "kind": "fm", "use": "chat", "enabled": True})
    assert v["modems"][0]["call"] == "W9XYZ" and v["mycall"] == "W9XYZ" and FakeVara.made[-1].kw["mycall"] == "W9XYZ"
    v = st.vara.settings({"radio": a, "ssid": "8"})
    assert v["modems"][0]["cfg"]["ssid"] == 8 and v["modems"][0]["call"] == "W9XYZ-8"
    assert FakeVara.made[-1].kw["mycall"] == "W9XYZ-8"                 # VARA restarted with the new MYCALL
    assert st.vara.modem(a).chan.view()["me"]["call"] == "W9XYZ-8" and st.me == "W9XYZ"
    for bad in ("16", "x", -1):
        with pytest.raises(ValueError, match="SSID"):
            st.vara.settings({"radio": a, "ssid": bad})
    assert st.vara.settings({"radio": a, "ssid": ""})["modems"][0]["call"] == "W9XYZ"


def test_the_vara_call_is_typed_whole_and_kept_apart_from_winlink(tmp_path):
    """Owner 2026-11-17: "I want to be able to specify it like I do for Winlink" (the whole call, W9XYZ-8), and "keep
    the SSID configuration separate for Winlink and VARA chat"."""
    FakeVara.made.clear()
    st, a, b = _two(tmp_path)
    st.me = "W9XYZ"
    st.vara.settings({"radio": a, "kind": "fm", "use": "chat", "enabled": True, "ssid": 7})
    assert st.vara.modem(a).call() == "W9XYZ-7"                       # the first form (an SSID alone) still counts
    v = st.vara.settings({"radio": a, "call": " w9xyz-8 "})
    m = v["modems"][0]
    assert m["call"] == "W9XYZ-8" and m["cfg"]["call"] == "W9XYZ-8" and m["cfg"]["ssid"] is None
    assert FakeVara.made[-1].kw["mycall"] == "W9XYZ-8" and st.me == "W9XYZ" and "calls" not in v
    for bad in ("W9XYZ-16", "W9 XYZ!", "X"):
        with pytest.raises(ValueError, match="not a callsign VARA takes"):
            st.vara.settings({"radio": a, "call": bad})
    assert st.vara.settings({"radio": a, "call": ""})["modems"][0]["call"] == "W9XYZ"     # empty = the station's
    assert st.vara.settings({"radio": a, "call": "w9xyz"})["modems"][0]["cfg"]["call"] is None


def test_a_received_file_opens_or_shows_in_its_folder_only_on_the_station_pc(tmp_path):
    """Owner 2026-11-18: "the user needs to be able to open the file using the link provided and also the folder
    where the file was stored"."""
    import pytest
    st, rid = _st(tmp_path, freq=445.525, cls="technician")
    st._vara = varalink.Link(st, factory=FakeVara)
    st.vara.settings({"enabled": True, "radio": rid, "kind": "fm"})
    box = st.vara.modem(rid).dir() / "inbox"
    box.mkdir(parents=True, exist_ok=True)
    (box / "20261118-K7ABC-list.pdf").write_bytes(b"%PDF")
    (box / "20261118-K7ABC-setup.exe.blocked").write_bytes(b"MZ")
    ran = []
    r = st.vara.open_received("20261118-K7ABC-list.pdf", "folder", local=True, run=ran.append)
    assert r["folder"] == str(box) and str(box / "20261118-K7ABC-list.pdf") in ran[-1]
    st.vara.open_received("20261118-K7ABC-list.pdf", "file", local=True, run=ran.append)
    assert len(ran) == 2 and ran[-1][-1].endswith("list.pdf")
    with pytest.raises(ValueError, match="program file"):
        st.vara.open_received("20261118-K7ABC-setup.exe.blocked", "file", local=True, run=ran.append)
    st.vara.open_received("20261118-K7ABC-setup.exe.blocked", "folder", local=True, run=ran.append)   # the folder: fine
    with pytest.raises(ValueError, match="station PC"):
        st.vara.open_received("20261118-K7ABC-list.pdf", "file", local=False, run=ran.append)        # a phone: no
    with pytest.raises(ValueError, match="no longer"):
        st.vara.open_received("../../secrets.env", "file", local=True, run=ran.append)
    assert len(ran) == 3


def test_vara_events_reach_the_dashboards(tmp_path):
    """Found 2026-12-16: Link._publish called st.publish, which the station does not have, and swallowed the error,
    so no live VARA event (a chat, a file, a link) ever reached an open dashboard. They go on the station's bus."""
    st, rid = _st(tmp_path)
    assert not hasattr(st, "publish")                          # the station's events go through st.bus only
    q = st.bus.subscribe()
    st.vara.settings({"enabled": True})
    st.vara._publish("chat", rid)
    got = []
    while not q.empty():
        got.append(q.get_nowait())
    vara = [d for k, d in got if k == "vara"]
    assert vara and vara[-1]["event"] == "chat" and vara[-1]["radio"] == rid and vara[-1]["modem"]["radio"] == rid


def test_no_module_calls_a_publish_the_station_does_not_have():
    """Two modules called st.publish for weeks (VARA events, a new Winlink channel list), each error swallowed."""
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent / "station"
    bad = [f"{p.name}:{i}" for p in root.glob("*.py") for i, ln in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
           if re.search(r"\b(self\.)?st\.publish\(|\bstation\.publish\(", ln)]
    assert bad == []


# ----- ARDOP beside VARA on one radio (owner 2026-12-16) -----
def test_a_radio_can_have_a_vara_modem_and_an_ardop_modem_listening_together(tmp_path):
    st, rid = _st(tmp_path, freq=145.05)
    FakeVara.made.clear()
    st.vara.settings({"radio": rid, "kind": "fm", "use": "chat", "enabled": True})
    v = st.vara.settings({"radio": rid, "modem": "ardop", "kind": "fm", "enabled": True, "call": "W9XYZ-7"})
    aid = rid + varalink.ARDOP_SEP
    assert [m["radio"] for m in v["modems"]] == [rid, aid] and [m["modem"] for m in v["modems"]] == ["vara", "ardop"]
    assert v["modems"][1]["radio_id"] == rid and v["radios"][0]["modem"] and v["radios"][0]["ardop"]
    fv, fa = FakeVara.made[-2], FakeVara.made[-1]
    assert fv.started and fa.started and fa.kw["mycall"] == "W9XYZ-7" and fa.kw["fm_width"] == "narrow"
    assert fa.kw["digi"] is False and fa.kw["tnc"] is None            # a test's fake: no copy of ARDOP_Win is started
    ca, cv = v["modems"][1]["cfg"], v["modems"][0]["cfg"]
    assert (ca["cmd_port"], ca["data_port"]) == (8525, 8526) and ca["use"] == "chat"   # clear of Express's 8515-8518
    assert {ca["cmd_port"], ca["data_port"]}.isdisjoint({cv["cmd_port"], cv["data_port"]})
    assert st.vara.modem(aid).dir() == st.vara.modem(rid).dir() / "ardop"              # its own log and inbox
    st.vara.act("listen", {"radio": rid, "on": True})
    st.vara.act("listen", {"radio": aid, "on": True})
    assert fv.st["listening"] and fa.st["listening"]                   # both answer calls at once


def test_one_radio_one_transmission_the_other_modem_waits(tmp_path):
    st, rid = _st(tmp_path, freq=145.05)
    FakeVara.made.clear()
    st.vara.settings({"radio": rid, "kind": "fm", "use": "chat", "enabled": True})
    st.vara.settings({"radio": rid, "modem": "ardop", "kind": "fm", "enabled": True})
    aid = rid + varalink.ARDOP_SEP
    fv, fa = FakeVara.made[-2], FakeVara.made[-1]
    fv.st.update(session="connected", peer="K7ABC")                    # VARA has a link up
    with pytest.raises(ValueError, match="VARA modem has the frequency with K7ABC: ARDOP waits"):
        st.vara.act("connect", {"radio": aid, "call": "N0CALL"})
    with pytest.raises(ValueError, match="ARDOP waits"):
        st.vara.act("cq", {"radio": aid})
    assert fa.calls == []
    assert st.vara.modem(rid).tx_allowed() == (True, "")              # the modem that has the link carries on
    fv.st.update(session="idle", peer=None)
    st.vara.act("connect", {"radio": aid, "call": "N0CALL"})
    assert fa.calls == [("connect", "N0CALL", [])]
    fa.st.update(session="connecting", peer="N0CALL")                  # ... and now VARA waits for ARDOP
    with pytest.raises(ValueError, match="ARDOP modem has the frequency with N0CALL: VARA waits"):
        st.vara.act("connect", {"radio": rid, "call": "K7ABC"})


def test_ardop_settings_are_ardops_own(tmp_path, monkeypatch):
    st, rid = _st(tmp_path, freq=7.103)
    FakeVara.made.clear()
    monkeypatch.setattr(st.vara, "winlink_call", lambda: "W9XYZ")
    v = st.vara.settings({"radio": rid, "modem": "ardop", "kind": "hf", "enabled": True})
    m = v["modems"][0]
    assert m["modem"] == "ardop" and m["cfg"]["use"] == "shared"       # Winlink Express's own call: they take turns
    aid = m["radio"]
    with pytest.raises(ValueError, match="500, 1000, 2000 or 2400"):
        st.vara.settings({"radio": aid, "bw": 2300})
    assert st.vara.settings({"radio": aid, "bw": 500})["modems"][0]["cfg"]["bw"] == 500
    assert FakeVara.made[-1].kw["bw"] == 500
    with pytest.raises(ValueError, match="Winlink Express starts its own"):
        st.vara.settings({"radio": aid, "use": "winlink"})
    v = st.vara.settings({"radio": aid, "call": "W9XYZ-7", "use": "chat", "digi": True})
    assert v["modems"][0]["cfg"]["digi"] is True and FakeVara.made[-1].kw["digi"] is True and not v["modems"][0]["warn"]
    v = st.vara.settings({"radio": aid, "call": "W9XYZ"})              # chat-only under Express's call: both would answer
    assert "Same call as Winlink Express" in v["modems"][0]["warn"]
    monkeypatch.setattr(st.vara, "_express_ardop", lambda kind: True)  # Express opens its own ARDOP HF window
    st.vara.settings({"radio": aid, "use": "shared"})
    assert FakeVara.made[-1].kw["winlink_open"]() is True
    st.set_stopped(rid, True) if hasattr(st, "set_stopped") else st.vara.radio_stopped(rid, True)
    assert FakeVara.made[-1].stopped
    v = st.vara.settings({"radio": aid, "remove": True})
    assert v["modems"] == [] and not v["radios"][0]["ardop"]


def test_einstein_answers_on_the_modem_the_question_came_in_on(tmp_path):
    st, rid = _st(tmp_path, freq=145.05)
    FakeVara.made.clear()
    st.vara.settings({"radio": rid, "kind": "fm", "use": "chat", "enabled": True})
    st.vara.settings({"radio": rid, "modem": "ardop", "kind": "fm", "enabled": True})
    aid = rid + varalink.ARDOP_SEP
    e = st.einstein
    assert e._modem(rid) is st.vara.modem(rid)
    FakeVara.made[-1].st.update(session="connected", peer="K7ABC")
    assert e._modem(rid) is st.vara.modem(aid)


def test_ardop_drive_level_is_saved_and_a_level_test_keeps_what_it_set(tmp_path):
    st, rid = _st(tmp_path, freq=145.05)
    FakeVara.made.clear()
    v = st.vara.settings({"radio": rid, "modem": "ardop", "kind": "fm", "enabled": True, "call": "W9XYZ-7"})
    aid = v["modems"][0]["radio"]
    assert v["modems"][0]["cfg"]["drive"] is None and FakeVara.made[-1].kw["drive"] is None   # the copied setup's own
    with pytest.raises(ValueError, match="0 to 100"):
        st.vara.settings({"radio": aid, "drive": 140})
    assert st.vara.settings({"radio": aid, "drive": 50})["modems"][0]["cfg"]["drive"] == 50
    assert FakeVara.made[-1].kw["drive"] == 50
    n = len(FakeVara.made)
    st.vara.modem(aid)._event("drive", {"level": 43})                   # ARDOP's FM level test set it
    assert st.vara.modem_cfg(aid)["drive"] == 43 and len(FakeVara.made) == n   # saved, and the modem was not restarted
    with pytest.raises(ValueError, match="ARDOP FM"):
        st.vara.settings({"radio": rid, "kind": "fm", "enabled": True}) and st.vara.act("leveltest", {"radio": rid, "call": "K7ABC"})


def test_a_gateway_frequency_modem_never_transmits_for_the_operator(tmp_path):
    """Owner 2026-12-16: radio chat with Einstein on a frequency a Winlink gateway uses on the same radio. The modem is
    Einstein's alone (tests/test_einstein.py has what Einstein does there): the operator's call never goes out, the
    modem takes no turns with the gateway's own ARDOP, and it can copy that program's sound card and PTT settings."""
    st, rid = _st(tmp_path, freq=145.05)
    v = st.vara.settings({"radio": rid, "modem": "ardop", "kind": "fm", "enabled": True, "call": "W9XYZ-7", "use": "shared"})
    aid = v["modems"][0]["radio"]
    assert st.vara.modem(aid).tx_allowed("operator")[0] and st.vara.modem(aid).tx_allowed("cq:W9XYZ-7")[0]
    v = st.vara.settings({"radio": aid, "gateway": True})
    m = st.vara.modem(aid)
    assert v["modems"][0]["cfg"]["gateway"] is True and v["modems"][0]["gateway"] is True
    assert "gateway frequency" in v["modems"][0]["status"]["text"]
    for purpose in (None, "operator", "cq:W9XYZ-7", "data:W9XYZ-7", "listen"):
        assert m.tx_allowed(purpose)[0] is False
    assert "only Einstein" in m.tx_allowed("operator")[1] and m.operator_here()[0]
    assert FakeVara.made[-1].kw["winlink_open"]() is False              # no turns with the gateway's own ARDOP
    assert m.chan.load()["every_min"] == 15                             # a slower keep-alive beside a gateway
    st.vara.settings({"radio": aid, "answer_only": False})              # its first name still switches it
    assert st.vara.modem(aid).tx_allowed("operator")[0]
    with pytest.raises(ValueError, match="no ARDOP_Win.exe"):
        st.vara.settings({"radio": aid, "tnc_from": str(tmp_path / "nowhere")})
    src = tmp_path / "RMS Packet 2m"
    src.mkdir()
    (src / "ARDOP_Win.exe").write_bytes(b"x")
    assert st.vara.settings({"radio": aid, "tnc_from": str(src)})["modems"][0]["cfg"]["tnc_from"] == str(src)



def test_a_modem_that_relays_says_so_in_its_handshake(tmp_path):
    """Owner 2026-12-16 (routes): other stations route through a digipeater only when it says it is one. ARDOP FM:
    the modem's own call while "Relay for other stations" is ticked. VARA FM: the Digipeater call typed from VARA's
    own setup (the station cannot switch VARA's digipeater on)."""
    st, rid = _st(tmp_path, freq=445.525, cls="technician")
    st._vara = varalink.Link(st, factory=FakeVara)
    st.vara.settings({"enabled": True, "radio": rid, "kind": "fm"})
    m = st.vara.modem(rid)
    assert "+DIGI" not in m._caps(m.call()) and m.digi_call() is None
    with pytest.raises(ValueError, match="Digipeater call first"):
        st.vara.settings({"radio": rid, "digi": True})
    with pytest.raises(ValueError, match="not a callsign"):
        st.vara.settings({"radio": rid, "digi_call": "NOT!"})
    st.vara.settings({"radio": rid, "digi_call": "w9xyz-4", "digi": True})
    assert m.digi_call() == "W9XYZ-4" and m._caps(m.call()).endswith(" +DIGI=W9XYZ-4")
    st.vara.settings({"radio": rid, "gateway": True})                     # a gateway-frequency modem offers nothing
    assert m.digi_call() is None
    st.vara.settings({"radio": rid, "gateway": False, "digi_call": ""})
    assert m.digi_call() is None and not m.cfg()["digi"]


def _later(holder):
    """The settings text was last looked at longer ago than RECHECK_S."""
    k, text, at = holder._text_cache
    holder._text_cache = (k, text, at - holder.RECHECK_S - 0.01)


def test_a_dashboard_view_opens_the_modem_settings_file_once_not_once_per_question(tmp_path, monkeypatch):
    """2026-12-18: one view read vara.json 87 times, and on a PC where each open is slow the dashboard took 4 to
    30 s to answer. The file is read again only when it changed. Later the same day: its time and size are asked for
    no more than once in RECHECK_S either, because Python lets another thread run during every such call (220 of them
    in one view took 13 ms alone and 3.7 s beside one busy thread, on a station PC)."""
    import os
    from pathlib import Path
    st, rid = _st(tmp_path)
    st.vara.settings({"enabled": True})
    path, reads, looks, real, real_stat = st.vara._path(), [], [], Path.read_text, Path.stat

    def counting(self, *a, **kw):
        if self == path:
            reads.append(1)
        return real(self, *a, **kw)

    def looking(self, *a, **kw):
        if self == path:
            looks.append(1)
        return real_stat(self, *a, **kw)
    monkeypatch.setattr(Path, "read_text", counting)
    monkeypatch.setattr(Path, "stat", looking)
    st.vara.view(); st.vara.view(); st.vara.check()
    assert len(reads) <= 1 and len(looks) <= 1
    st.vara.settings({"kind": "hf", "bw": 500})                    # a save is seen at once
    assert st.vara.modem_cfg(rid)["bw"] == 500
    d = json.loads(real(path, encoding="utf-8"))                    # a file changed from outside: within RECHECK_S
    d["modems"][rid]["bw"] = 2300
    path.write_text(json.dumps(d), encoding="utf-8")
    os.utime(path, ns=(real_stat(path).st_atime_ns, real_stat(path).st_mtime_ns + 1_000_000_000))
    assert st.vara.modem_cfg(rid)["bw"] == 500
    _later(st.vara)
    assert st.vara.modem_cfg(rid)["bw"] == 2300
    got = st.vara._load()
    got["modems"].clear()                                           # what a caller changes is its own copy
    assert rid in st.vara._load()["modems"]
    path.unlink()
    _later(st.vara)
    n = len(looks)
    assert st.vara._load() == {"modems": {}} and st.vara._load() == {"modems": {}}
    assert len(looks) == n + 1                                      # a missing file is not asked for each time either
    st.vara.settings({"enabled": True, "radio": rid})               # and the station's own save brings it back at once
    assert rid in st.vara._load()["modems"]


def test_the_channel_file_is_looked_at_once_for_many_questions(tmp_path, monkeypatch):
    """channel.json the same way: a view and the modem's own threads ask for it many times a second."""
    from pathlib import Path
    from tests.test_varachan import _chan
    st, m, v, clk = _chan(tmp_path)
    m.chan.save(m.chan.load())
    path, looks, real_stat = m.chan._path(), [], Path.stat

    def looking(self, *a, **kw):
        if self == path:
            looks.append(1)
        return real_stat(self, *a, **kw)
    monkeypatch.setattr(Path, "stat", looking)
    for _ in range(20):
        m.chan.load()
    m.chan.view(); m.chan.summary()
    assert len(looks) == 1
    d = m.chan.load()
    d["pinned"] = "K7ABC"
    m.chan.save(d)                                                  # its own save is seen at once
    assert m.chan.load()["pinned"] == "K7ABC"
    d["pinned"] = "N0CALL"
    path.write_text(json.dumps(d), encoding="utf-8")                # a file changed from outside: within RECHECK_S
    assert m.chan.load()["pinned"] == "K7ABC"
    _later(m.chan)
    assert m.chan.load()["pinned"] == "N0CALL"


def test_the_log_and_the_received_files_are_read_once_not_on_every_view(tmp_path, monkeypatch):
    """2026-12-18, a slowed station PC: every view read and took apart 300 KB of log, asked for each received file's
    size and time four times, and opened every received pack. Each is done again only for a file that changed."""
    import os
    from pathlib import Path
    from station import stationpack
    st, rid = _st(tmp_path)
    st.vara.settings({"enabled": True})
    m = st.vara.modem(rid)
    d = m.dir(); (d / "inbox").mkdir(parents=True, exist_ok=True)
    log = d / "2026-12.jsonl"
    log.write_text(json.dumps({"kind": "chat", "text": "one"}) + "\n", encoding="utf-8")
    (d / "inbox" / "a.txt").write_text("hello", encoding="utf-8")
    (d / "inbox" / "K7ABC.hspack").write_text("{}", encoding="utf-8")
    reads, packs, real, real_sum = [], [], Path.read_text, stationpack.summary

    def counting(self, *a, **kw):
        if self == log:
            reads.append(1)
        return real(self, *a, **kw)
    monkeypatch.setattr(Path, "read_text", counting)
    monkeypatch.setattr(stationpack, "summary", lambda p: (packs.append(1), real_sum(p))[1])
    for _ in range(3):
        t, box = m.transcript(), m.inbox()
    assert [x["text"] for x in t] == ["one"] and len(reads) == 1 and len(packs) == 1
    assert {f["name"] for f in box} == {"a.txt", "K7ABC.hspack"} and "pack" in box[0] | box[1]
    assert next(f for f in box if f["name"] == "a.txt")["bytes"] == 5
    t[0]["text"] = "changed by a caller"                             # what a caller changes is its own copy
    assert m.transcript()[0]["text"] == "one"
    with open(log, "a", encoding="utf-8") as fh:                     # a new line is seen on the next look
        fh.write(json.dumps({"kind": "chat", "text": "two"}) + "\n")
    assert [x["text"] for x in m.transcript()] == ["one", "two"] and len(reads) == 2
    (d / "inbox" / "b.bin").write_bytes(b"12345678")                 # and so is a new file, and one taken away
    os.utime(d / "inbox" / "b.bin", (2_000_000_000, 2_000_000_000))
    assert m.inbox()[0]["name"] == "b.bin"                           # newest first
    (d / "inbox" / "K7ABC.hspack").unlink()
    assert {f["name"] for f in m.inbox()} == {"a.txt", "b.bin"} and len(packs) == 1
    import shutil
    shutil.rmtree(d / "inbox")
    assert m.inbox() == []


def test_a_view_never_waits_for_a_look_outside_the_station(tmp_path, monkeypatch):
    """Measured 2026-12-18 (/api/pc/view-cost, a slowed station PC): 0.75 s of a 1.05 s view was `tasklist`, started to
    see whether Winlink Express is open. A view shows what was last found and asks for a fresh look behind it."""
    import time as _t
    from station import winlink
    st, rid = _st(tmp_path)
    st.vara.settings({"enabled": True})
    looks, go = [], threading.Event()

    def slow_look():
        looks.append(1)
        if len(looks) > 1:
            go.wait(5)                                              # a later look takes "for ever"
        return len(looks) > 1
    monkeypatch.setattr(winlink, "express_running", slow_look)
    monkeypatch.setattr(st.vara, "scan_copies", lambda: (looks.append("copies"), {})[1])
    st.vara._express_at, st.vara._copies_at = 0.0, -1e9             # as at the station's start: nothing looked at yet
    assert st.vara.view()["express_running"] is False and looks[0] == 1    # the first view waits: nothing known yet
    n_copies = looks.count("copies")
    st.vara._express_at -= 10                                       # what was found is now old
    st.vara._copies_at -= 1000
    t = _t.monotonic()
    v = st.vara.view()
    assert _t.monotonic() - t < 2 and v["express_running"] is False  # shown at once: the last answer
    st.vara.view()                                                  # and only ONE look runs behind, however many views
    go.set()
    for _ in range(100):
        if st.vara._express_val and looks.count("copies") > n_copies:
            break
        _t.sleep(0.02)
    assert st.vara.view()["express_running"] is True                # the fresh answer, once it is in
    assert looks.count(1) == 2 and looks.count("copies") == n_copies + 1
    assert st.vara._express() is True                               # what the station DOES still asks for itself
