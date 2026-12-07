"""The pre-net alert (station/alerts.py) and the repeating schedule honoured by the station (listen windows,
current/next net, net names on transmissions), plus the schedule's skip / move / restore / preview API."""
import copy
import json
import threading
import urllib.error
import urllib.request
from datetime import datetime

import pytest

from station import engine
from station.core import Station
from station.server import serve

CFG = {"callsign": "W9XYZ",
       "radios": [{"id": "ftm", "name": "FTM-150R", "device": "NET-REC", "gate": "carrier", "freq_mhz": 145.9},
                  {"id": "ic705", "name": "IC-705", "device": "IC-705", "gate": "voice", "freq_mhz": 7.185, "mode": "LSB"}],
       "schedule": [{"id": "sun", "name": "Sunday Net", "radio": "ftm", "freq_mhz": 146.94, "mode": "FM",
                     "start": "19:00", "duration_min": 60, "ncs": "K7NET",
                     "repeat": {"freq": "monthly", "nth": [1, 3], "weekdays": ["Sun"]}}],
       "port": 0, "bind": "127.0.0.1", "qrz_online": False}
SUN = datetime(2026, 11, 15)          # the 3rd Sunday of November 2026


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def make(tmp_path, t, cfg=CFG):
    clock = Clock(t)
    return Station(copy.deepcopy(cfg), lambda: engine.FakeEngine(), data_dir=tmp_path, clock=clock), clock


def drain(q, kind):
    out = []
    while not q.empty():
        k, d = q.get_nowait()
        if k == kind:
            out.append(d)
    return out


def test_alert_five_minutes_before_with_actions(tmp_path):
    st, clock = make(tmp_path, SUN.replace(hour=18, minute=54))
    q = st.bus.subscribe()
    st.nets.tick()
    assert st.nets.alerts.last == []                                             # 6 minutes before: nothing yet
    clock.t = SUN.replace(hour=18, minute=55)
    st.nets.tick()
    (a,) = drain(q, "alerts")[-1]["alerts"]
    assert a["key"] == "sun@2026-11-15" and a["state"] == "due" and a["phase"] == "soon" and a["minutes"] == 5
    assert a["text"] == "Sunday Net starts at 19:00 on FTM-150R: set it to 146.940 MHz FM"
    assert st.snapshot()["alerts"][0]["key"] == a["key"]                         # a page opened now shows it too
    clock.t = SUN.replace(hour=18, minute=56)
    st.nets.tick()
    assert drain(q, "alerts")[-1]["alerts"][0]["minutes"] == 4                   # the countdown reaches every screen
    # "Remind me in 1 min": gone, then back
    st.nets.alerts.act(a["key"], "snooze")
    assert st.nets.alerts.last == []
    clock.t = SUN.replace(hour=18, minute=57, second=1)
    st.nets.tick()
    assert st.nets.alerts.last[0]["state"] == "due"
    # "Radio is set": logs the radio at the net's frequency and mode, like Change
    st.nets.alerts.act(a["key"], "ready")
    r = st.radios["ftm"]
    assert r["freq_mhz"] == 146.94 and r["mode"] == "FM" and st.nets.alerts.last[0]["state"] == "ready"
    assert json.loads((tmp_path / "operator.json").read_text())["radios"]["ftm"]["freq_mhz"] == 146.94
    clock.t = SUN.replace(hour=19, minute=2)
    st.nets.tick()
    assert st.nets.alerts.last[0]["phase"] == "started"                          # stays up as the net opens
    clock.t = SUN.replace(hour=19, minute=10)
    st.nets.tick()
    assert st.nets.alerts.last == []                                             # gone 10 minutes after the start
    with pytest.raises(LookupError):
        st.nets.alerts.act("sun@2026-11-15", "ready")
    with pytest.raises(ValueError):
        st.nets.alerts.act("sun@2026-11-15", "explode")


def test_already_on_frequency_and_per_net_minutes(tmp_path):
    cfg = copy.deepcopy(CFG)
    cfg["schedule"][0]["alert_min"] = 15
    cfg["schedule"].append({"id": "hf", "name": "HF Net", "radio": "ic705", "start": "19:00", "duration_min": 30,
                            "alert_min": 0, "repeat": {"freq": "daily"}})
    st, clock = make(tmp_path, SUN.replace(hour=18, minute=46), cfg)
    st.set_radio("ftm", 146.94, "FM")
    st.nets.tick()
    (a,) = st.nets.alerts.last                                                   # the HF net has its alert off
    assert a["state"] == "already" and a["minutes"] == 14 and "ready" in a["text"]
    st.nets.alerts.act(a["key"], "dismiss")
    assert st.nets.alerts.last == []


def test_skip_this_net_keeps_the_radio_paused_and_survives_a_restart(tmp_path):
    st, clock = make(tmp_path, SUN.replace(hour=12))
    st.nets.set_listen("ftm", {"scheduled": True})
    assert st.radios["ftm"]["paused"]
    clock.t = SUN.replace(hour=18, minute=56)
    st.nets.tick()
    st.nets.alerts.act("sun@2026-11-15", "skip")
    assert st.nets.alerts.last == []
    again, c2 = make(tmp_path, SUN.replace(hour=18, minute=59, second=30))
    again.nets.tick()
    assert again.radios["ftm"]["paused"] and again.nets.alerts.last == []         # not resumed for a skipped net
    assert again.radios["ftm"]["listen"]["next"]["start"] == "2026-12-06T19:00"
    c2.t = datetime(2026, 12, 6, 18, 59)                                          # the next one is not skipped
    again.nets.tick()
    assert not again.radios["ftm"]["paused"]


def test_the_rule_is_honoured_everywhere(tmp_path):
    st, clock = make(tmp_path, datetime(2026, 11, 8, 19, 30))                    # 2nd Sunday: no net
    n = st.schedule_now()
    assert n["current"] is None and n["next"]["start"] == "2026-11-15T19:00" and n["next"]["retune"]
    clock.t = SUN.replace(hour=19, minute=30)
    n = st.schedule_now()
    assert n["current"]["name"] == "Sunday Net" and n["by_radio"]["ftm"]["ncs"] == "K7NET"
    # the radio is on another frequency (retune): what it hears is not the net's (owner 2026-11-11)
    st._tx_start("ftm", SUN.replace(hour=19, minute=20).timestamp())
    assert "net" not in st.tx[-1]
    # on the net's frequency, a transmission heard in the net is named after it (its history instance)
    st.set_radio("ftm", 146.94, "FM")
    st._tx_start("ftm", SUN.replace(hour=19, minute=20).timestamp())
    assert st.tx[-1]["net"] == {"key": "sun@2026-11-15", "id": "sun", "date": "2026-11-15", "name": "Sunday Net"}
    st._tx_start("ftm", SUN.replace(hour=21, minute=0).timestamp())               # long after it: a conversation
    assert "net" not in st.tx[-1]
    dec = st.nets.decorated()[0]
    assert dec["summary"] == "Every 1st and 3rd Sunday at 19:00, 146.940 MHz FM, 60 min"
    assert dec["next"]["date"] == "2026-12-06"


def _post(base, path, body):
    req = urllib.request.Request(base + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req).read())


def test_skip_move_restore_preview_and_alert_api(tmp_path):
    st, clock = make(tmp_path, datetime(2026, 11, 3, 12))
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        pv = _post(base, "/api/schedule/preview", {"name": "x", "radio": "ftm", "start": "19:00", "freq_mhz": "146.94",
                                                   "mode": "FM", "repeat": {"freq": "monthly", "nth": [1, 3],
                                                                            "weekdays": ["Sun"]}})
        assert pv["summary"].startswith("Every 1st and 3rd Sunday at 19:00") and len(pv["next"]) == 5
        assert pv["next"][0]["date"] == "2026-11-15"
        res = _post(base, "/api/schedule/sun/skip", {"date": "2026-11-15", "note": "Hamfest"})
        assert res["schedule"][0]["next"]["date"] == "2026-12-06"
        assert _post(base, "/api/schedule/preview", res["schedule"][0])["next"][0]["cancelled"]
        res = _post(base, "/api/schedule/sun/move", {"date": "2026-12-06", "start": "18:30", "freq_mhz": 147.0})
        assert res["schedule"][0]["next"]["start"] == "2026-12-06T18:30" and res["schedule"][0]["next"]["moved"]
        res = _post(base, "/api/schedule/sun/move", {"date": "2026-12-06", "to_date": "2026-12-05", "start": "18:30"})
        assert res["schedule"][0]["next"]["start"] == "2026-12-05T18:30"
        assert st.cfg["schedule"][0]["exceptions"]["2026-12-06"] == {"date": "2026-12-05", "start": "18:30"}
        # an edit from the editor (which does not send the exceptions) keeps them
        _post(base, "/api/schedule/sun", {k: v for k, v in res["schedule"][0].items()
                                          if k not in ("exceptions", "summary", "next")} | {"name": "Sunday ARES Net"})
        assert set(st.cfg["schedule"][0]["exceptions"]) == {"2026-11-15", "2026-12-06"}
        res = _post(base, "/api/schedule/sun/restore", {"date": "2026-11-15"})
        assert res["schedule"][0]["next"]["date"] == "2026-11-15"
        for path, body in (("/api/schedule/sun/skip", {"date": "2026-11-16"}),          # not a day it meets
                           ("/api/schedule/sun/skip", {})):
            with pytest.raises(urllib.error.HTTPError) as e:
                _post(base, path, body)
            assert e.value.code == 400, path
        bad = _post(base, "/api/schedule/preview", {"name": "x", "radio": "ftm", "start": "19:00",
                                                    "repeat": {"freq": "monthly"}})
        assert bad["error"] and "next" not in bad                 # a rule half typed: said in place, not a 400
        clock.t = SUN.replace(hour=18, minute=57)
        st.nets.tick()
        got = json.loads(urllib.request.urlopen(base + "/api/alerts").read())["alerts"]
        assert got[0]["key"] == "sun@2026-11-15"
        r = _post(base, "/api/alerts/sun%402026-11-15/ready", {})          # encoded as the page sends it
        assert r["alerts"][0]["state"] == "ready"
        with pytest.raises(urllib.error.HTTPError) as e:
            _post(base, "/api/alerts/nope@2026-11-15/ready", {})
        assert e.value.code == 404
    finally:
        srv.shutdown()


def test_the_winlink_summary_is_titled_by_the_net_on_the_radios_frequency(tmp_path):
    """2026-11-11: a 20:30 net (its own frequency) was filed right but its Winlink summary said '<20:00 club net>
    summary' — the title came from the first net scheduled on the radio, not the one on its frequency."""
    cfg = copy.deepcopy(CFG)
    cfg["schedule"] = [{"id": "club", "name": "Club Net", "radio": "ftm", "freq_mhz": 147.52, "mode": "FM",
                        "start": "20:00", "duration_min": 60, "repeat": {"freq": "weekly", "weekdays": ["Sun"]}},
                       {"id": "erc", "name": "ERC Net", "radio": "ftm", "freq_mhz": 146.94, "mode": "FM",
                        "start": "20:30", "duration_min": 30, "repeat": {"freq": "weekly", "weekdays": ["Sun"]}}]
    st, clock = make(tmp_path, SUN.replace(hour=20, minute=45), cfg)
    st.set_radio("ftm", 146.94, "FM")
    assert st._current_by_radio(SUN.replace(hour=20, minute=35))["ftm"]["name"] == "ERC Net"
    st.set_radio("ftm", 147.52, "FM")
    assert st._current_by_radio(SUN.replace(hour=20, minute=35))["ftm"]["name"] == "Club Net"
    st.set_radio("ftm", 146.94, "FM")
    for i, m in enumerate((31, 33, 38)):
        start = SUN.replace(hour=20, minute=m)
        st.tx.append({"id": str(100 + i), "radio": "ftm", "status": "final", "start": start.isoformat(),
                      "duration_s": 3, "freq_mhz": 146.94, "text": "W9XYZ checking in", "callsigns": ["W9XYZ"],
                      "speaker": "W9XYZ", "net": st.net_of("ftm", start, 146.94)})
    assert st.tx[-1]["net"]["name"] == "ERC Net"
    p = st.winlink_preview("ftm", st.tx[0]["start"], st.tx[-1]["start"])
    sub = next(d for d in p["drafts"] if d["form"] == "ics213")["values"]["Subjectline"]
    assert sub == "ERC Net summary"


def test_not_heard_move_back_and_forget_over_http(tmp_path):
    """Nets -> Not heard: the dashboard's three buttons reach the station (the route list once left them out)."""
    st, clock = make(tmp_path, datetime(2026, 11, 3, 12))
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        res = _post(base, "/api/schedule/sun/unheard", {})
        assert not any(n["id"] == "sun" for n in res["schedule"]) and [x["id"] for x in res["unheard"]] == ["sun"]
        res = _post(base, "/api/schedule/sun/back", {})
        assert any(n["id"] == "sun" for n in res["schedule"]) and not res["unheard"]
        _post(base, "/api/schedule/sun/unheard", {})
        assert not _post(base, "/api/schedule/sun/forget", {})["unheard"]
    finally:
        srv.shutdown()


def test_a_net_on_the_air_is_skipped_from_its_radio_list_and_taken_back(tmp_path):
    """Owner 2026-11-15: skip today's net from the radio's Nets list (also while it is on), and undo it."""
    st, clock = make(tmp_path, SUN.replace(hour=19, minute=10))
    st.nets.tick()
    assert st.radios["ftm"]["listen"]["now"] == "Sunday Net"
    st.nets.alerts.act("sun@2026-11-15", "skip")
    assert st.radios["ftm"]["listen"]["now"] is None
    wk = next(w for w in st.nets.decorated()[0]["week"] if w["date"] == "2026-11-15")
    assert wk["skipped"] and wk["key"] == "sun@2026-11-15"
    st.nets.alerts.act("sun@2026-11-15", "unskip")
    assert st.radios["ftm"]["listen"]["now"] == "Sunday Net"
    assert not next(w for w in st.nets.decorated()[0]["week"] if w["date"] == "2026-11-15")["skipped"]


def test_a_stopped_radio_is_not_woken_by_its_net_and_stays_stopped_over_a_restart(tmp_path):
    """Owner 2026-11-28: "I need to be able to stop and not just pause a radio and its nets, communications and VARA
    chats. If a net was scheduled for that radio then on stop it should not wake up." """
    st, clock = make(tmp_path, SUN.replace(hour=12))
    st.nets.tick()
    r = st.set_stopped("ftm", True)
    assert r["stopped"] and r["paused"] and st.ptt.allowed("ftm")[0] is False
    assert "stopped" in st.ptt.allowed("ftm")[1]
    clock.t = SUN.replace(hour=18, minute=56)                   # the alert's time: a stopped radio asks for nothing
    st.nets.tick()
    assert st.nets.alerts.last == []
    clock.t = SUN.replace(hour=19, minute=1)                    # the net is on: a paused radio would be resumed
    st.nets.tick()
    assert st.radios["ftm"]["paused"] and st.radios["ftm"]["stopped"]
    assert not st.radios["ic705"].get("paused")                   # the other radio is untouched
    st.set_paused("ftm", False, by="schedule")                  # nothing but the operator starts it
    st.set_paused("ftm", False, by="scan")
    assert st.radios["ftm"]["paused"]
    again, c2 = make(tmp_path, SUN.replace(hour=19, minute=5))  # a restart inside the net
    again.nets.tick()
    assert again.radios["ftm"]["stopped"] and again.radios["ftm"]["paused"]
    c2.t = SUN.replace(hour=20, minute=10)                      # the net ended unheard: not counted against it
    again.nets.tick()
    assert again.nets.heard_of("sun")["run"] == 0
    c2.t = datetime(2026, 12, 6, 19, 1)                         # the next one: still stopped
    again.nets.tick()
    assert again.radios["ftm"]["paused"]
    r = again.set_paused("ftm", False)                          # Start (the card's button)
    assert not r["stopped"] and not r["paused"] and again.radios["ftm"]["listen"]["now"] == "Sunday Net"
    third, _ = make(tmp_path, datetime(2026, 12, 6, 19, 3))
    assert not third.radios["ftm"]["stopped"]


def test_stop_and_start_over_the_api(tmp_path):
    st, clock = make(tmp_path, SUN.replace(hour=12))
    httpd = serve(st)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        return json.loads(urllib.request.urlopen(req).read())
    try:
        assert post("/api/radios/ftm/stop", {"stopped": True})["stopped"]
        assert st.radios["ftm"]["stopped"] and st.radios["ftm"]["paused"]
        r = post("/api/radios/ftm/stop", {"stopped": False})
        assert not r["stopped"] and not r["paused"]
    finally:
        httpd.shutdown()


def test_a_net_on_a_data_radio_asks_for_nothing_to_be_tuned(tmp_path):
    """Owner 2026-11-30: the alert asked to retune a VARA radio for a net put on it. A data radio stays where its
    modem needs it and its nets are not recorded: the alert says so, and "Radio is set" changes nothing."""
    st, clock = make(tmp_path, SUN.replace(hour=18, minute=56))
    st.radios["ftm"]["role"] = "winlink"
    st.nets.tick()
    (a,) = st.nets.alerts.last
    assert a["state"] == "data" and "data radio" in a["text"] and "set it to" not in a["text"]
    before = st.radios["ftm"]["freq_mhz"]
    st.nets.alerts.act(a["key"], "ready")
    assert st.radios["ftm"]["freq_mhz"] == before


def test_no_audio_from_the_radio_is_said_even_when_the_frequency_is_right(tmp_path):
    st, clock = make(tmp_path, SUN.replace(hour=18, minute=56))
    q = st.bus.subscribe()
    st.set_radio("ftm", 146.94, "FM")
    st.nets.tick()
    (a,) = st.nets.alerts.last
    assert a["state"] == "already" and a["audio"] is None
    st.radios["ftm"]["silent"] = {"kind": "off", "since": 0, "say": "The radio seems to be OFF or asleep."}
    st.nets.tick()                                                                # every screen hears of it at once
    (a,) = drain(q, "alerts")[-1]["alerts"]
    assert a["audio"]["kind"] == "off" and "no audio from the radio" in a["text"] and "OFF or asleep" in a["text"]
    st.radios["ftm"]["silent"] = {"kind": "quiet", "since": 0, "say": "nothing heard"}   # a quiet frequency is not "no audio"
    st.nets.tick()
    assert st.nets.alerts.last[0]["audio"] is None
    st.radios["ftm"]["error"] = "Its sound input 'NET-REC' is not there"
    st.nets.tick()
    assert st.nets.alerts.last[0]["audio"]["kind"] == "input"
    st.radios["ftm"]["paused"] = True                                              # paused: nothing is measured, nothing said
    st.nets.alerts._sig = None
    st.nets.tick()
    assert st.nets.alerts.last[0]["audio"] is None


def test_the_dashboard_shows_the_three_alert_cases():
    from pathlib import Path
    page = (Path(__file__).resolve().parent.parent / "station" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'if(a.state==="data")return' in page and "is a data radio (Winlink / VARA): it is not retuned" in page
    assert 'if(a.state==="already"&&!a.audio)return `<div class="ah slim">' in page      # one quiet line, no question
    assert '<b>No audio from ${esc(a.radio_name)}.</b> ${esc(a.audio.say)}' in page and 'data-level="${esc(a.radio)}">Set level…' in page
    assert 'const ask=a=>a.state==="due"||!!a.audio' in page                               # chimes for it once


def test_an_automatic_map_build_waits_for_the_net(tmp_path):
    """Owner 2026-12-06 (maps): the area map takes minutes of full CPU; it never runs beside a net or just before one."""
    st, clock = make(tmp_path, SUN.replace(hour=18, minute=0))
    assert st.busy_for_maps() == ""
    clock.t = SUN.replace(hour=18, minute=40)
    assert st.busy_for_maps() == "a net starts soon"
    clock.t = SUN.replace(hour=19, minute=30)
    assert st.busy_for_maps() == "a net is on the air"
