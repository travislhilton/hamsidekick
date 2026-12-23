"""What the 2026-12-23 audit of the station's communications found, each kept from coming back."""
import hashlib
import json
import time

from station import vara as V
from station import varalink, winlink
from station.ardop import Ardop
from station.winlink_helpers import JOB_TIMEOUT_S
from tests.test_einstein import _setup
from tests.test_vara import FakeVara
from tests.test_varachan import _chan, _drop, _link


class Sock:
    def __init__(self):
        self.out = []

    def sendall(self, b):
        self.out.append(b)

    def close(self):
        pass


def _bare(tmp_path, cls=V.Vara, tx=None, **kw):
    ev = []
    v = cls(tmp_path, "W9XYZ-7", kind="fm", winlink_open=lambda: False,
            tx_allowed=tx or (lambda p=None: (True, "")), on_event=lambda n, d: ev.append((n, d)), **kw)
    v.cmd_sock, v.data_sock = Sock(), Sock()
    v.st["link"] = "up"
    return v, ev


def wait(f, s=5.0):
    end = time.time() + s
    while time.time() < end:
        if f():
            return True
        time.sleep(0.02)
    return False


def test_a_link_to_einsteins_call_gets_its_handshake_with_the_operator_away(tmp_path):
    for cls, lines in ((V.Vara, ["CONNECTED K7ABC W9XYZ-14"]), (Ardop, ["TARGET W9XYZ-14", "CONNECTED K7ABC 2400"])):
        asked = []

        def tx(purpose=None):                 # the operator is away; Einstein answers at its own call
            asked.append(purpose)
            return purpose in ("listen", "ptt", "data:W9XYZ-14"), "you are not at the dashboard"
        v, _ = _bare(tmp_path / cls.__name__, cls, tx, aux_calls=["W9XYZ-14"])
        told = []
        v.on_link = lambda local, peer, inbound: told.append((local, peer, inbound))
        for ln in lines:
            v._status(ln)
        assert asked == ["data:W9XYZ-14"] and told == [("W9XYZ-14", "K7ABC", True)]
        assert v.cmd_sock.out == [] and v.data_sock.out[0].startswith(b"HSK1 W9XYZ-14 ")       # no ABORT


def test_the_modem_is_told_of_a_covered_link_before_its_handshake(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    assert v.on_link == m.cover_begin


def test_nothing_a_linked_station_sends_ends_the_reader(tmp_path):
    for payloads, gap in (([b"HSK1 K7ABC +TEST\nTESTING 1 inf\n"], 0.0),
                          ([f"HSK1 K7ABC\nFILE 1 a.txt {'9' * 400} {'0' * 64}\n".encode(), b"x" * 10], 0.0)):
        fake = FakeVara()
        v = V.Vara(tmp_path, "W9XYZ", cmd_port=fake.ports[0], data_port=fake.ports[1],
                   tx_allowed=lambda p=None: (True, ""), winlink_open=lambda: False, reconnect_s=0.2)
        v.start()
        try:
            assert wait(lambda: v.state()["link"] == "up" and fake.data_conn is not None)
            fake.push("CONNECTED K7ABC W9XYZ")
            assert wait(lambda: v.state()["session"] == "connected")
            for p in payloads:
                fake.data_conn.sendall(p)
                time.sleep(gap)
            time.sleep(0.5)
            assert v._threads[0].is_alive() and v.state()["link"] == "up"
        finally:
            v.stop()
    v, ev = _bare(tmp_path / "x")
    v._status("CONNECTED K7ABC W9XYZ-7")
    v._bad_input(OverflowError("x"))                          # whatever else: said, and the link dropped
    assert b"ABORT\r" in v.cmd_sock.out and [d["why"] for n, d in ev if n == "protocol"]
    x = {"size": 10 ** 400, "at": 0.0}
    V.Vara._progress(x, 10, 5.0)                               # an absurd size: no time left, and no error
    assert x["eta_s"] is None


def test_a_report_with_numbers_that_are_not_numbers_is_left_out(tmp_path):
    v, ev = _bare(tmp_path)
    v._status("CONNECTED K7ABC W9XYZ-7")
    v._on_data(b"HSK1 K7ABC +RPT\nRPT 5 nan inf\n")
    rep = [d for n, d in ev if n == "report"][0]
    assert (rep["sn"], rep["rx"], rep["tx"]) == (5.0, None, None)
    json.dumps(rep, allow_nan=False)


def test_a_file_that_cannot_be_saved_is_refused_to_its_sender_and_the_modem_stays(tmp_path):
    (tmp_path / "vara").mkdir()
    (tmp_path / "vara" / "inbox").write_text("not a folder")
    v, ev = _bare(tmp_path)
    v._status("CONNECTED K7ABC W9XYZ-7")
    v._on_data(b"HSK1 K7ABC +TEST\n")
    body = b"hello"
    v._on_data(f"FILE 1 a.txt 5 {hashlib.sha256(body).hexdigest()}\n".encode() + body)
    assert any(b.startswith(b"NAK 1 could not be saved") for b in v.data_sock.out)
    assert [d["why"] for n, d in ev if n == "file_rejected"] == ["could not be saved at the receiving station"]


def test_listening_is_set_up_again_as_listen_does_it_when_vara_comes_back(tmp_path):
    fake = FakeVara()
    allowed = [True]
    v = V.Vara(tmp_path, "W9XYZ", cmd_port=fake.ports[0], data_port=fake.ports[1],
               tx_allowed=lambda p=None: (allowed[0], "away"), winlink_open=lambda: False, reconnect_s=0.2)
    v.start()
    try:
        assert wait(lambda: v.state()["link"] == "up")
        v.listen(True)
        assert wait(lambda: "LISTEN CQ" in fake.cmds)
        n = len(fake.cmds)
        fake.cmd_conn.close(); fake.data_conn.close()                 # VARA closed and opened again
        assert wait(lambda: "LISTEN CQ" in fake.cmds[n:])
        assert "CHAT ON" in fake.cmds[n:] and "LISTEN ON" not in fake.cmds[n:] and v.state()["listening"]
        n = len(fake.cmds)
        allowed[0] = False                                            # ... and again, with the operator gone
        fake.cmd_conn.close(); fake.data_conn.close()
        assert wait(lambda: "LISTEN OFF" in fake.cmds[n:])
        time.sleep(0.3)
        assert "LISTEN CQ" not in fake.cmds[n:] and not v.state()["listening"]
    finally:
        v.stop()


def test_one_file_at_a_time(tmp_path):
    import pytest
    v, _ = _bare(tmp_path)
    v._status("CONNECTED K7ABC W9XYZ-7")
    v._on_data(b"HSK1 K7ABC +TEST\n")
    v.send_file(name="a.txt", data=b"one")
    with pytest.raises(V.VaraRefused, match="one file at a time"):
        v.send_file(name="b.txt", data=b"two")


def test_the_operators_keep_alive_goes_out_once_when_einsteins_is_due_too(tmp_path):
    st, rid, m, clk, e = _setup(tmp_path)
    e.settings({"radio": rid, "on": True})
    v = m.vara
    m.chan.cont.enabled = False
    m.act("join", {})
    for _ in range(3):
        clk.t += 5; m.check(); m.chan.tick()
    n0 = len(v.calls)
    v.st["busy"] = True
    clk.t += 610
    m.chan.tick()
    clk.t += 60
    v.st["busy"] = False
    for _ in range(4):
        m.chan.tick()
        clk.t += 5
    cqs = [c[1] for c in v.calls[n0:] if c[0] == "cq"]
    assert sorted(cqs) == sorted(set(cqs)) and len(cqs) == 2          # each call once


def test_a_signal_report_with_no_link_up_is_nobodys(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    _link(m, v, "K7ABC"); _drop(m, v)
    clk.t += 3 * 3600
    m._event("sn", {"sn": -4.0})                      # VARA says "SN" just before another station's announcement
    m._event("cq_heard", {"call": "N0CALL", "via": [], "sn": -4.0})
    rows = {r["call"]: r["state"] for r in m.chan.view()["roster"]}
    assert rows == {"K7ABC": "gone", "N0CALL": "here"}


def test_abort_stops_what_was_waiting_and_a_wait_that_is_over_no_longer_counts(tmp_path):
    from station import contend
    st, m, v, clk = _chan(tmp_path)
    m.chan.cont.enabled = False
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    _link(m, v, "K7ABC"); m.chan.tick()
    m.act("abort", {})
    _drop(m, v)
    clk.t += 5; m.chan.tick()
    assert [c[0] for c in v.calls].count("connect") == 1               # it does not call again by itself
    it = m.chan.load()["threads"]["K7ABC"][-1]
    assert it["status"] == "failed" and "Retry" in it["why"]
    waits = []
    for c in ("K7AAA", "K7AAB", "K7AAC"):
        m.chan.backoff[c] = clk.t - 1                                   # three waits long over
    with m.chan.lock:
        d = m.chan.load()
        m.chan._connecting_failed(d, "K7AAD")
    assert set(m.chan.backoff) == {"K7AAD"} and m.chan.backoff["K7AAD"] - clk.t <= 60


def test_a_link_is_dropped_when_transmitting_stops_being_allowed_on_it(tmp_path):
    st, m, v, clk = _chan(tmp_path)
    _link(m, v, "K7ABC")
    v.st["local"] = "W9XYZ"
    ok = [True]
    m.tx_allowed = lambda purpose=None: (ok[0], "the control operator left")
    m.check()
    assert not [c for c in v.calls if c[0] == "abort"]
    ok[0] = False
    m.check()                                                           # the grace starts
    clk.t += varalink.LEFT_GRACE_S - 1; m.check()
    assert not [c for c in v.calls if c[0] == "abort"]
    clk.t += 2; m.check()
    assert [c for c in v.calls if c[0] == "abort"]


def test_winlink_one_line_subject_and_an_unknown_express_state_writes_nothing(tmp_path):
    import pytest
    with pytest.raises(RuntimeError, match="Could not tell"):
        winlink.put_in_outbox(str(tmp_path), "W9XYZ", [], check_running=lambda: None)


def test_a_helper_job_is_not_offered_twice_and_times_out_unwatched(tmp_path, monkeypatch):
    from station import winlink_helpers as H

    class St:
        me = "W9XYZ"
        data = tmp_path
    hs = H.Helpers(St())
    now = [1000.0]
    monkeypatch.setattr(H.time, "time", lambda: now[0])
    hs.poll({"id": "ab" * 16, "name": "PC", "installs": [{"path": "C:\\RMS", "accounts": ["W9XYZ"], "active": "W9XYZ"}]}, "10.0.0.2")
    with hs.lock:
        hs.jobs["j1"] = {"helper": "ab" * 16, "state": "queued", "to": ["K7ABC"], "drafts": [], "grid": "", "install": None,
                         "account": None, "at": now[0], "taken_at": 0}
    assert [j["job"] for j in hs.poll({"id": "ab" * 16}, "10.0.0.2")["jobs"]] == ["j1"]
    now[0] += 60
    assert hs.poll({"id": "ab" * 16}, "10.0.0.2")["jobs"] == []            # taken: never offered again
    with hs.lock:
        hs.jobs["j2"] = dict(hs.jobs["j1"], state="queued", at=now[0])
    now[0] += JOB_TIMEOUT_S + 1                                         # the PC slept; nobody watched the window
    assert hs.poll({"id": "ab" * 16}, "10.0.0.2")["jobs"] == [] and hs.jobs["j2"]["state"] == "error"
