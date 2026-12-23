"""VARA chat and file transfer (station/vara.py) against fake VARA modems: real localhost sockets on ephemeral ports,
two of them bridged so two stations can talk. The framing is docs/VARA.md."""
import hashlib
import socket
import threading
import time

import pytest

from station import vara as V


class FakeVara:
    """VARA's TCP interface: a command port (CR lines) and a data port. CONNECT links to the partner when it listens;
    data written here comes out at the partner's data port (in `chunk`-byte pieces when set)."""

    def __init__(self):
        self.cmds, self.partner, self.listening, self.chunk = [], None, False, None
        self.cmd_conn = self.data_conn = None
        self.accepted = 0
        self.linked = False
        self.ls = [socket.socket(), socket.socket()]
        for s in self.ls:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind(("127.0.0.1", 0))
            s.listen(4)
            s.settimeout(0.2)
        self.ports = [s.getsockname()[1] for s in self.ls]
        self.stop = threading.Event()
        for i in (0, 1):
            threading.Thread(target=self._accept, args=(i,), daemon=True).start()

    def _accept(self, i):
        while not self.stop.is_set():
            try:
                c, _ = self.ls[i].accept()
            except OSError:
                continue
            self.accepted += 1
            if i == 0:
                self.cmd_conn = c
                threading.Thread(target=self._read_cmd, args=(c,), daemon=True).start()
            else:
                self.data_conn = c
                threading.Thread(target=self._read_data, args=(c,), daemon=True).start()

    def push(self, line):
        for _ in range(100):
            if self.cmd_conn:
                break
            time.sleep(0.01)
        self.cmd_conn.sendall((line + "\r").encode())

    def _read_cmd(self, c):
        buf = b""
        while True:
            try:
                b = c.recv(4096)
            except OSError:
                return
            if not b:
                return
            buf += b
            while b"\r" in buf:
                line, buf = buf.split(b"\r", 1)
                self._cmd(line.decode())

    def _cmd(self, line):
        self.cmds.append(line)
        w = line.split()
        self.push("OK")
        k = w[0]
        if line in ("CHAT ON", "LISTEN ON", "LISTEN CQ"):
            self.listening = True
        elif line == "LISTEN OFF":
            self.listening = False
        elif k == "CONNECT" and self.partner and self.partner.listening:
            self.linked = self.partner.linked = True
            msg = f"CONNECTED {w[1]} {w[2]} 2300"
            self.push(msg)
            self.partner.push(msg)
        elif k in ("DISCONNECT", "ABORT") and self.linked:
            self.linked = self.partner.linked = False
            self.push("DISCONNECTED")
            self.partner.push("DISCONNECTED")
        elif k == "CQFRAME" and self.partner:
            self.partner.push(" ".join(["CQFRAME"] + w[1:]))

    def _read_data(self, c):
        while True:
            try:
                b = c.recv(65536)
            except OSError:
                return
            if not b:
                return
            if self.linked and self.partner and self.partner.data_conn:
                try:
                    self.push(f"BUFFER {len(b)}")
                    n = self.chunk or len(b)
                    for i in range(0, len(b), n):
                        self.partner.data_conn.sendall(b[i:i + n])
                    self.push("BUFFER 0")
                except OSError:                    # the test ended and closed the other side
                    return

    def close(self):
        self.stop.set()
        for s in [*self.ls, self.cmd_conn, self.data_conn]:
            if s:
                try:
                    s.close()
                except OSError:
                    pass


def wait(cond, t=3.0):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class Station:
    def __init__(self, tmp, call, fake, **kw):
        self.events, self.tx = [], [True]
        self.fake = fake
        self.v = V.Vara(tmp / call, call, host="127.0.0.1", cmd_port=fake.ports[0], data_port=fake.ports[1],
                        tx_allowed=lambda: (self.tx[0], "the operator is away"), winlink_open=kw.pop("winlink_open",
                                                                                                    lambda: False),
                        on_event=lambda n, d: self.events.append((n, d)), reconnect_s=0.1, tick_s=0.05, **kw)

    def got(self, name):
        return [d for n, d in self.events if n == name]


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "OFFER_WAIT_S", 0.1)          # the fake modem says BUFFER 0 at once: do not wait 8 s for it
    a, b = FakeVara(), FakeVara()
    a.partner, b.partner = b, a
    A, B = Station(tmp_path, "W9XYZ", a), Station(tmp_path, "K7ABC", b)
    A.v.start()
    B.v.start()
    assert wait(lambda: A.v.state()["link"] == "up" and B.v.state()["link"] == "up")
    yield A, B
    A.v.stop()
    B.v.stop()
    a.close()
    b.close()
    assert not any("ENCRYPT" in c.upper() for c in a.cmds + b.cmds)       # Part 97.113: never


def _link(A, B):
    B.v.listen(True)
    assert wait(lambda: B.fake.listening)                                    # the fake modem applied CHAT ON
    A.v.connect("K7ABC")
    assert wait(lambda: A.v.state()["peer_proto"] == "HSK1" and B.v.state()["peer_proto"] == "HSK1")


def test_setup_commands_and_status_parsing(pair):
    A, _ = pair
    assert wait(lambda: "CWID ON" in A.fake.cmds)
    assert A.fake.cmds[:5] == ["MYCALL W9XYZ", "LISTEN OFF", "COMPRESSION TEXT", "P2P SESSION", "CWID ON"]
    for line in ("BUSY ON", "SN 12.5", "IAMALIVE", "REGISTERED W9XYZ", "PTT ON", "CQFRAME K7ABC 500", "PENDING"):
        A.fake.push(line)
    assert wait(lambda: A.got("cq_heard") and A.v.state()["session"] == "pending")
    s = A.v.state()
    assert s["busy"] and s["sn"] == 12.5 and s["alive_at"] and s["registered"] == "W9XYZ" and s["ptt"]
    assert s["busy_at"] and s["ptt_at"]        # when VARA last keyed / heard something: shown after an announcement
    assert s["cq_heard"][0]["call"] == "K7ABC" and s["cq_heard"][0]["bw"] == 500
    assert s["cq_heard"][0]["sn"] == 12.5          # the "SN" VARA gave just before the frame (owner 2026-12-06)
    A.fake.push("CANCELPENDING")
    A.fake.push("MISSING SOUNDCARD")
    assert wait(lambda: not A.v.state()["soundcard_ok"])
    assert A.v.state()["session"] == "idle" and "sound card" in A.v.state()["error"]


def test_chat_round_trip_and_the_transcript(pair, tmp_path):
    A, B = pair
    _link(A, B)
    assert A.v.state()["peer"] == "K7ABC" and B.v.state()["peer"] == "W9XYZ"
    A.v.send_chat("Good evening, ünïcode ok\nsecond line")
    assert wait(lambda: B.got("chat"))
    assert B.got("chat")[0]["text"] == "Good evening, ünïcode ok\nsecond line" and not B.got("chat")[0]["raw"]
    B.v.send_chat("73")
    assert wait(lambda: A.got("chat") and A.got("chat")[0]["text"] == "73")
    log = next((tmp_path / "K7ABC" / "vara").glob("*.jsonl")).read_text()
    assert '"dir": "in"' in log and "Good evening" in log
    A.v.disconnect()
    assert wait(lambda: A.got("disconnected") and B.got("disconnected"))
    assert wait(lambda: "LISTEN OFF" in A.fake.cmds[5:])                   # CONNECT had turned listening on


def test_a_file_arrives_checked_in_the_inbox(pair, tmp_path):
    A, B = pair
    _link(A, B)
    data = bytes(range(256)) * 400
    seq = A.v.send_file(name="ICS-213 report.pdf", data=data)
    assert wait(lambda: A.got("file_sent"))
    got = B.got("file_received")[0]
    assert got["sha256"] == hashlib.sha256(data).hexdigest() and got["name"] == "ICS-213_report.pdf"
    assert open(got["path"], "rb").read() == data and "/vara/inbox/" in got["path"].replace("\\", "/")
    assert A.got("file_sent")[0]["seq"] == seq
    i = A.fake.cmds.index("COMPRESSION FILES")
    assert wait(lambda: "COMPRESSION TEXT" in A.fake.cmds[i:])               # back to text once the receipt came


def test_a_corrupted_or_oversized_file_is_refused(pair, tmp_path):
    A, B = pair
    _link(A, B)
    A.v._data(b"FILE 9 x.txt 3 " + b"0" * 64 + b"\nabc")                    # the wrong checksum
    assert wait(lambda: B.got("file_rejected"))
    assert "checksum" in B.got("file_rejected")[0]["why"]
    assert not list((tmp_path / "K7ABC" / "vara" / "inbox").glob("*x.txt")) if (tmp_path / "K7ABC" / "vara" / "inbox").exists() else True
    B.v.max_file = 10
    A.v.max_file = 100
    A.v.send_file(name="big.bin", data=b"y" * 50)
    assert wait(lambda: A.got("file_failed"))
    assert "too large" in A.got("file_failed")[0]["why"]
    A.v.send_chat("still talking")                                          # the stream stays in step after it
    assert wait(lambda: any(c["text"] == "still talking" for c in B.got("chat")))


def test_bytes_arriving_one_at_a_time(pair):
    A, B = pair
    _link(A, B)
    A.fake.chunk = 1
    A.v.send_chat("slow link")
    A.v.send_file(name="n.txt", data=b"hello world" * 30)
    assert wait(lambda: B.got("chat") and B.got("file_received"), 5)
    assert B.got("chat")[0]["text"] == "slow link"


def test_nothing_transmits_without_permission(pair):
    A, B = pair
    A.tx[0] = False
    for act in (lambda: A.v.connect("K7ABC"), A.v.cq, lambda: A.v.listen(True)):
        with pytest.raises(V.VaraRefused, match="away"):
            act()
    assert not any(c.startswith(("CONNECT", "CQFRAME", "CHAT ON")) for c in A.fake.cmds)
    A.tx[0] = True
    _link(A, B)
    A.tx[0] = False                                                          # the operator left mid-session
    with pytest.raises(V.VaraRefused, match="away"):
        A.v.send_chat("hello")                                               # refused, nothing sent
    assert "ABORT" not in A.fake.cmds
    B.v.send_file(name="r.txt", data=b"report")                             # A's receipt would transmit: abort
    assert wait(lambda: "ABORT" in A.fake.cmds)
    assert wait(lambda: A.got("disconnected"))


def test_abort_drops_the_link(pair):
    A, B = pair
    _link(A, B)
    A.v.abort()
    assert wait(lambda: A.got("disconnected") and B.got("disconnected"))
    assert "ABORT" in A.fake.cmds and A.v.state()["session"] == "idle"


def test_station_keyed_ptt_follows_vara_with_a_watchdog(tmp_path):
    fake = FakeVara()
    keyed = []
    clock = [1000.0]
    S = Station(tmp_path, "W9XYZ", fake, ptt=keyed.append, ptt_mode="station", clock=lambda: clock[0])
    S.v.tick_s = 60
    S.v.start()
    try:
        assert wait(lambda: S.v.state()["link"] == "up")
        fake.push("PTT ON")
        assert wait(lambda: keyed == [True])
        fake.push("PTT OFF")
        assert wait(lambda: keyed == [True, False])
        fake.push("PTT ON")
        assert wait(lambda: keyed[-1] is True)
        assert S.v.watchdog(now=clock[0] + 601) and "600" in S.got("watchdog")[0]["why"]
        assert keyed[-1] is False and wait(lambda: "ABORT" in fake.cmds)
        S.tx[0] = False                                                      # VARA asks to key with no permission
        n = len(keyed)
        fake.push("PTT ON")
        assert wait(lambda: fake.cmds.count("ABORT") == 2)
        assert True not in keyed[n:]
    finally:
        S.v.stop()
        fake.close()


def test_never_encrypt_and_names_are_cleaned():
    v = V.Vara("/tmp/unused", "W9XYZ", winlink_open=lambda: False)
    with pytest.raises(V.VaraRefused, match="97.113"):
        v._cmd("ENCRYPT ON")
    assert V.clean_name("../../Windows/evil.exe") == "evil.exe.blocked"
    assert V.clean_name(".hidden") == "hidden" and V.clean_name("") == "file"
    assert V.clean_name("a b/c?.txt") == "c_.txt"
    with pytest.raises(ValueError):
        V.Vara("/tmp/unused", "not a call", winlink_open=lambda: False)


def test_winlink_express_open_keeps_us_off_vara(tmp_path):
    fake = FakeVara()
    S = Station(tmp_path, "W9XYZ", fake, winlink_open=lambda: True)
    S.v.start()
    try:
        time.sleep(0.3)
        assert fake.accepted == 0
        ok, why = S.v.available()
        assert not ok and "Winlink Express" in why
        with pytest.raises(V.VaraRefused, match="Winlink Express"):
            S.v.connect("K7ABC")
    finally:
        S.v.stop()
        fake.close()


def test_a_plain_vara_terminal_gets_text_and_no_files(pair):
    A, B = pair
    send = B.v._data                                                         # B plays a plain terminal: it never says
    B.v._data = lambda d, *why: None if d.startswith(b"HSK1 ") else send(d, *why)        # HSK1 (its own would race the text to A)
    B.v.listen(True)
    assert wait(lambda: B.fake.listening)
    A.v.connect("K7ABC")
    assert wait(lambda: B.v.state()["session"] == "connected")
    B.v._data(b"hello from a plain terminal\r\n")                            # no HSK1 first: a plain terminal
    assert wait(lambda: A.got("chat"))
    c = A.got("chat")[0]
    assert c["raw"] and c["text"] == "hello from a plain terminal" and A.v.state()["peer_proto"] == "raw"
    with pytest.raises(V.VaraRefused, match="handshake"):
        A.v.send_file(name="x.txt", data=b"x")


def test_two_ssids_of_one_callsign_are_two_stations(tmp_path):
    """Owner 2026-11-17: W9XYZ-8 on one station, W9XYZ-7 on the other. A call from W9XYZ-7 to W9XYZ-8 is from the
    other station: the peer is W9XYZ-7 and it came in (it was once taken for our own outgoing call: same base call)."""
    assert V._same_call("W9XYZ", "W9XYZ-0") and not V._same_call("W9XYZ-7", "W9XYZ-8")
    v = V.Vara(tmp_path, "W9XYZ-8", winlink_open=lambda: False)
    got = []
    v.on_event = lambda name, data: got.append((name, data))
    v._on_status("CONNECTED W9XYZ-7 W9XYZ-8 2300")
    assert v.state()["peer"] == "W9XYZ-7" and any(n == "connected" and d["peer"] == "W9XYZ-7" and d["local"] == "W9XYZ-8"
                                              for n, d in got)
    v._on_status("DISCONNECTED")
    v._on_status("CONNECTED W9XYZ-8 W9XYZ-7 2300")             # our own call out
    assert v.state()["peer"] == "W9XYZ-7"
    import json
    log = next((tmp_path / "vara").glob("*.jsonl")).read_text().splitlines()
    assert [json.loads(x)["dir"] for x in log if json.loads(x)["kind"] == "connected"] == ["in", "out"]


def test_listening_also_asks_vara_for_the_cq_frames_it_hears(pair):
    """2026-11-18 on the air: two stations announced on one frequency and neither saw the other, because VARA
    reports the CQ frames it hears only after LISTEN CQ."""
    A, _ = pair
    assert wait(lambda: "CWID ON" in A.fake.cmds)
    A.v.listen(True)
    assert wait(lambda: "LISTEN CQ" in A.fake.cmds)
    assert A.fake.cmds.index("CHAT ON") < A.fake.cmds.index("LISTEN CQ")


def test_a_link_test_times_random_bytes_and_the_receiver_throws_them_away(pair, tmp_path, monkeypatch):
    """Owner 2026-11-18: "we need a way to determine the bps throughput for the connection to another operator ...
    on demand by the user". VARA starts slow and steps up, so the test feeds data for a set time and records the
    bytes the other modem took, over time."""
    monkeypatch.setattr(V, "TEST_MIN_S", 0.5)
    monkeypatch.setattr(V, "TEST_STALE_S", 0.2)                        # the fake modem says BUFFER at once, then nothing
    A, B = pair
    _link(A, B)
    assert A.v.state()["peer_caps"] == ["+TEST", "+ID", "+RPT", "+RE", "+HERE"]       # said in the handshake: HSK1 <call> +TEST +ID
    A.fake.push("BITRATE (1)  566 bps TX")
    assert wait(lambda: A.v.state()["bitrate"].get("tx") == 566)
    seq = A.v.link_test(0.5)
    with pytest.raises(V.VaraRefused, match="already"):
        A.v.link_test(0.5)
    A.fake.push("BITRATE (7)  4020 bps TX")
    assert wait(lambda: A.got("test_done"), 6)
    r = A.got("test_done")[0]["result"]
    assert A.got("test_done")[0]["seq"] == seq and not r["partial"]
    assert r["bytes"] >= 1024 and r["bps"] > 0 and r["curve"][0] == [0.0, 0] and r["curve"][-1][1] == r["bytes"]
    assert r["level"] == 7 and r["modem_bps"] == 4020 and A.v.state()["testing"] is None
    got = B.got("test_received")[0]
    assert got["bytes"] == r["bytes"] and got["peer"] == "W9XYZ"
    assert not B.got("chat") and not B.got("file_received") and not list((tmp_path / "K7ABC").rglob("inbox/*"))
    assert A.fake.cmds.count("COMPRESSION FILES") == 1 and A.fake.cmds[-1] == "COMPRESSION TEXT"
    A.v.send_chat("after the test")                                    # the link is as before
    assert wait(lambda: B.got("chat"))


def test_a_link_test_needs_a_station_that_understands_it_and_reports_a_cut_link(pair, monkeypatch):
    monkeypatch.setattr(V, "TEST_MIN_S", 30)
    monkeypatch.setattr(V, "TEST_STALE_S", 0.2)
    A, B = pair
    _link(A, B)
    with A.v.lock:
        A.v.st["peer_caps"] = []                                       # an older build: no +TEST in its handshake
    with pytest.raises(V.VaraRefused, match="older"):
        A.v.link_test()
    with A.v.lock:
        A.v.st["peer_caps"] = ["+TEST"]
    A.v.link_test(30)
    assert wait(lambda: (A.v.state()["testing"] or {}).get("bytes", 0) >= 2000, 6)
    A.v.disconnect()
    assert wait(lambda: A.got("test_done"))
    assert A.got("test_done")[0]["result"]["partial"] and A.v.state()["testing"] is None


def test_the_handshake_is_written_before_the_link_shows_as_connected(tmp_path):
    """On the air 2026-12-18: the queue (another thread) wrote a waiting message between "connected" and the
    handshake, so "MSG 1 15" went out ahead of "HSK1" and the other station showed both as chat text."""
    seen, wrote = [], []
    v = V.Vara(tmp_path, "W9XYZ", winlink_open=lambda: False,
               on_event=lambda name, data: seen.append((name, list(wrote))) if name == "connected" else None)
    v._data = lambda b, *why: wrote.append((b, v.st["session"]))
    v._status("CONNECTED W9XYZ K7ABC")
    assert wrote and wrote[0][0].startswith(b"HSK1 W9XYZ ") and wrote[0][1] != "connected"
    assert seen and seen[0][1] and v.state()["session"] == "connected"      # the handshake was out when it was told


def test_the_handshake_counts_only_when_its_whole_line_has_arrived(tmp_path):
    """On the air 2026-11-18: at 566 bps the handshake came in pieces, "HSK1" was believed after its first 5 bytes,
    and a link test was refused ("no link test") before "+TEST" had arrived."""
    v = V.Vara(tmp_path, "W9XYZ", winlink_open=lambda: False)
    v._on_data(b"HSK1 K7A")
    assert v.state()["peer_proto"] is None and v.state()["peer_caps"] == []
    v._on_data(b"BC +TEST\n")
    assert v.state()["peer_proto"] == "HSK1" and v.state()["peer_caps"] == ["+TEST"]


def test_a_file_on_its_way_shows_progress_speed_and_time_left(tmp_path):
    """Owner 2026-11-18: "progress percentage, size of file being sent, transfer rate, expected time that it will
    complete"."""
    t = [1000.0]
    v = V.Vara(tmp_path, "W9XYZ", winlink_open=lambda: False, clock=lambda: t[0])
    with v.lock:
        v.st.update(session="connected", peer="K7ABC")
        v.st["sending"] = {"seq": 1, "name": "a.pdf", "size": 10_000, "left": 10_000, "at": 1000.0, "done": 0,
                           "bps": None, "eta_s": None, "elapsed_s": 0}
    for dt, left in ((2, 9_000), (4, 8_000), (10, 5_000)):
        t[0] = 1000.0 + dt
        v._on_status(f"BUFFER {left}")
    x = v.state()["sending"]
    assert x["done"] == 5_000 and x["bps"] == 4_000 and x["eta_s"] == 10 and x["elapsed_s"] == 10
    # receiving: the same numbers from the bytes that arrive
    v._on_data(b"HSK1 K7ABC +TEST\nFILE 1 b.bin 4000 " + b"0" * 64 + b"\n")
    assert v.state()["receiving"]["size"] == 4000 and v.state()["receiving"]["done"] == 0
    t[0] += 4
    v._on_data(b"x" * 1000)
    r = v.state()["receiving"]
    assert r["done"] == 1000 and r["bps"] == 2000 and r["eta_s"] == 12
    t[0] += 4
    v._on_data(b"x" * 3000)                                             # whole (the checksum is wrong: refused)
    assert v.state()["receiving"] is None


def test_a_link_test_waits_for_varas_buffer_count_before_feeding_more(tmp_path):
    """On the air 2026-11-18: VARA's BUFFER line came over a second after the data; the old "0" made every byte look
    delivered and 106 KB went in at once (a 120 s test took 5 minutes to drain)."""
    t = [1000.0]
    wrote = []
    v = V.Vara(tmp_path, "W9XYZ", winlink_open=lambda: False, clock=lambda: t[0], tx_allowed=lambda: True)
    v._data = lambda b, *why: wrote.append(len(b)) if not b.startswith(b"TESTING ") else None
    v._cmd = lambda line: None
    with v.lock:
        v.st.update(link="up", session="connected", peer="K7ABC", peer_proto="HSK1", peer_caps=["+TEST"])
    v.available = lambda: (True, "")
    v.link_test(60)
    assert len(wrote) == 1
    for dt in (0.5, 1.0, 2.0, 4.0):                                     # ticks, and VARA has not said BUFFER yet
        t[0] = 1000.0 + dt
        v._test_feed()
    assert len(wrote) == 1 and v.state()["testing"]["bytes"] == 0
    t[0] = 1005.0
    v._on_status(f"BUFFER {wrote[0]}")                                  # it has it all, none sent yet
    assert len(wrote) == 1
    t[0] = 1010.0
    v._on_status("BUFFER 300")                                          # most of it is over: now more goes in
    assert len(wrote) == 2 and v.state()["testing"]["bytes"] == wrote[0] - 300
    assert sum(wrote) < 4 * 1024


def test_a_file_is_announced_before_it_is_sent_so_the_receiver_sees_it_at_once(tmp_path):
    """On the air 2026-11-18: the receiver's progress bar "just popped" over a minute into a 137 KB file: VARA hands
    data over a block at a time. A short notice goes first; the file follows when the modem has sent it."""
    t = [1000.0]
    wrote = []
    v = V.Vara(tmp_path, "W9XYZ", winlink_open=lambda: False, clock=lambda: t[0], tx_allowed=lambda: True)
    v._data = wrote.append
    cmds = []
    v._cmd = cmds.append
    v.available = lambda: (True, "")
    with v.lock:
        v.st.update(link="up", session="connected", peer="K7ABC", peer_proto="HSK1")
    v.send_file(name="list.xlsx", data=b"x" * 5000)
    assert wrote == [b"OFFER 1 list.xlsx 5000\n"] and cmds == []          # the notice alone, still as text
    t[0] += 2
    v._on_status("BUFFER 0")                                              # the modem has sent it: now the file
    assert cmds == ["COMPRESSION FILES"] and wrote[1].startswith(b"FILE 1 list.xlsx 5000 ") and len(wrote) == 2
    # the other end: the notice opens the progress display, the FILE header keeps it
    r = V.Vara(tmp_path / "r", "K7ABC", winlink_open=lambda: False, clock=lambda: t[0], tx_allowed=lambda: True)
    r._data = lambda b, *why: None
    r._on_data(b"HSK1 W9XYZ +TEST\n" + wrote[0])
    rx = r.state()["receiving"]
    assert rx["name"] == "list.xlsx" and rx["size"] == 5000 and rx["done"] == 0 and rx["at"] == t[0]
    t[0] += 60
    r._on_data(wrote[1][:1000])
    assert r.state()["receiving"]["at"] == t[0] - 60 and r.state()["receiving"]["done"] > 0


def test_cancelling_a_receive_drops_the_link_and_is_logged_once(tmp_path):
    """Owner 2026-11-18: "I cancelled on [the receiver]. The cancellation took, but there is no message on either
    side saying that it was cancelled. That should be in the message log." Nothing can be sent to the sender while
    its file is flowing (a NAK written here never left on the air): the link is dropped, the channel tells it after."""
    t = [1000.0]
    rx_out, rx_ev, cmds = [], [], []
    r = V.Vara(tmp_path / "r", "K7ABC", winlink_open=lambda: False, clock=lambda: t[0], tx_allowed=lambda: True,
               on_event=lambda n, d: rx_ev.append((n, d)))
    r._data = rx_out.append
    r._cmd = cmds.append
    with r.lock:
        r.st.update(session="connected", peer="W9XYZ")
    r._on_data(b"HSK1 W9XYZ +TEST\nOFFER 1 big.xlsx 5000\nFILE 1 big.xlsx 5000 " + b"0" * 64 + b"\n" + b"x" * 2000)
    r.cancel_receive()
    assert cmds[-1] == "ABORT" and not any(b.startswith(b"NAK") for b in rx_out) and r.state()["receiving"] is None
    ev = [d for n, d in rx_ev if n == "file_rejected"]
    assert len(ev) == 1 and ev[0]["why"] == "you cancelled it" and ev[0]["done"] == 2000 and ev[0]["size"] == 5000
    r._on_status("DISCONNECTED")                                          # no second entry when the link goes
    assert len([1 for n, d in rx_ev if n == "file_rejected"]) == 1 and not list((tmp_path / "r").rglob("inbox/*"))
    # the note that follows over a new link, at the sender
    tx_ev = []
    v = V.Vara(tmp_path / "s", "W9XYZ", winlink_open=lambda: False, clock=lambda: t[0], tx_allowed=lambda: True,
               on_event=lambda n, d: tx_ev.append((n, d)))
    with v.lock:
        v.st.update(session="connected", peer="K7ABC")
    v._on_data(b"HSK1 K7ABC +TEST\nRXCANCEL big.xlsx 2000 5000\n")
    assert ("rx_cancelled", {"name": "big.xlsx", "done": 2000, "size": 5000, "peer": "K7ABC"}) in tx_ev


def test_the_call_follows_whatever_is_sent_and_repeats_on_an_open_link(pair, tmp_path):
    """47 CFR 97.119(a): the call at the end of each communication and at least every 10 minutes during one. The
    handshake carries it at the start; neither end knows which message is the last, so the call follows each sending."""
    A, B = pair
    _link(A, B)
    assert not A.v.id_due()                                                  # the handshake just said it
    A.v.send_chat("hello")
    assert A.v.id_due() and A.v.send_id() and not A.v.id_due()
    assert wait(lambda: '"kind": "id", "dir": "in"' in next((tmp_path / "K7ABC" / "vara").glob("*.jsonl")).read_text())
    log = next((tmp_path / "K7ABC" / "vara").glob("*.jsonl")).read_text()
    assert '"call": "W9XYZ"' in log and not B.got("protocol")               # recorded, not shown, not "unknown line"
    assert len(B.got("chat")) == 1
    A.v.id_at -= V.ID_EVERY_S + 1                                            # nine minutes on, nothing said: again
    assert A.v.id_due() and A.v.send_id()
    A.v.send_chat("more")
    A.tx[0] = False                                                          # the operator left: nothing is sent,
    assert A.v.send_id() is False and "ABORT" not in A.fake.cmds            # and the link is not dropped for it
    A.tx[0] = True
    A.v.st["peer_caps"] = ["+TEST"]                                          # an older build: no line it would not know
    assert A.v.send_id() is False and not A.v.id_due()


def test_a_plain_terminal_reads_the_call_as_text(pair):
    A, B = pair
    send = B.v._data
    B.v._data = lambda d, *why: None if d.startswith(b"HSK1 ") else send(d, *why)
    B.v.listen(True)
    assert wait(lambda: B.fake.listening)
    A.v.connect("K7ABC")
    assert wait(lambda: B.v.state()["session"] == "connected")
    B.v._data(b"hello\r\n")
    assert wait(lambda: A.v.state()["peer_proto"] == "raw")
    wrote = []
    real = A.v.data_sock
    class Tap:
        def sendall(self, b):
            wrote.append(b); real.sendall(b)
    A.v.data_sock = Tap()
    A.v.send_chat("hi")
    assert A.v.id_due() and A.v.send_id()
    assert wrote[-1] == b"de W9XYZ\r\n"
    A.v.data_sock = real


def test_the_signal_report_goes_with_the_call_by_itself(pair, tmp_path):
    """Owner 2026-11-30: "That signal status should just be automatic under the hood. The user shouldn't have to ask
    for it." With its call, each station says what VARA measures of the other on this link."""
    A, B = pair
    A.fake.push("SN 9.5")                                                    # heard before the link: another station's
    assert wait(lambda: A.v.state()["sn"] == 9.5)
    _link(A, B)
    A.v.send_chat("hello")
    wrote = []
    real = A.v.data_sock
    class Tap:
        def sendall(self, b):
            wrote.append(b); real.sendall(b)
    A.v.data_sock = Tap()
    assert A.v.send_id() and wrote[-1] == b"ID W9XYZ\n"                      # nothing measured on this link yet
    A.fake.push("SN 12.5")
    assert wait(lambda: A.v.sn_link == 12.5)
    with A.v.lock:
        A.v.st["bitrate"] = {"rx": 1415, "tx": 2100}
    A.v.send_chat("more")
    assert A.v.send_id() and wrote[-1] == b"ID W9XYZ\nRPT 12.5 1415 2100\n"
    assert wait(lambda: B.got("report"))
    assert B.got("report")[-1] == {"sn": 12.5, "rx": 1415.0, "tx": 2100.0, "peer": "W9XYZ"} and not B.got("protocol")
    A.v.data_sock = real
    B.v._on_data(b"RPT - - 900\nRPT 500 x 1\n")                             # not known, and nonsense: no crash
    assert B.got("report")[-2]["sn"] is None and B.got("report")[-1]["sn"] is None


def test_a_reply_reference_travels_in_front_of_its_message(pair):
    A, B = pair
    _link(A, B)
    ref = V.msg_ref("hello there")
    assert V.msg_ref("  hello there\r\n") == ref and len(ref) == 10
    A.v.send_chat("hello there")
    B.v.send_chat("and to you", re=ref)
    assert wait(lambda: A.got("chat"))
    assert A.got("chat")[0]["text"] == "and to you" and A.got("chat")[0]["re"] == ref
    B.v.send_chat("no reply mark")
    assert wait(lambda: len(A.got("chat")) == 2) and A.got("chat")[1]["re"] is None      # it does not stick
    B.v.st["peer_caps"] = ["+TEST"]                                           # an older program: the message alone
    B.v.send_chat("plain", re=ref)
    assert wait(lambda: len(A.got("chat")) == 3) and A.got("chat")[2]["re"] is None and not A.got("protocol")


def test_the_stations_we_hear_go_once_with_the_first_call_of_a_link(pair):
    """Who's here? through a link (docs/VARA.md): a station heard only through a digipeater never hears the others'
    announcements; the station it links to says who it hears, once, in a HERE line riding with its ID."""
    A, B = pair
    A.v.here = lambda local, peer: [{"call": "K7ABC", "age_s": 125, "sn": 12.4},
                                    {"call": "N0CALL-7", "age_s": 30, "sn": None},
                                    {"call": "not a call!", "age_s": 1, "sn": None}]
    _link(A, B)
    assert "+HERE" in A.v.state()["peer_caps"]
    wrote = []
    real = A.v.data_sock

    class Tap:
        def sendall(self, b):
            wrote.append(b)
            real.sendall(b)
    A.v.data_sock = Tap()
    A.v.send_chat("hello")
    assert A.v.send_id() and wrote[-1] == b"ID W9XYZ\nHERE K7ABC,125,12 N0CALL-7,30,-\n"
    assert wait(lambda: B.got("here_list"))
    assert B.got("here_list")[-1] == {"peer": "W9XYZ", "stations": [{"call": "K7ABC", "age_s": 125, "sn": 12.0},
                                                                      {"call": "N0CALL-7", "age_s": 30, "sn": None}]}
    assert not B.got("protocol")
    A.v.send_chat("more")
    assert A.v.send_id() and b"HERE" not in wrote[-1]                         # once a link
    A.v.data_sock = real
    B.v._on_data(b"HERE K7ABC,99999,1 X,1,1 W9XYZ-3,5,700 K7ABC,1\n")        # too old, not a call, bad S/N, short
    assert B.got("here_list")[-1]["stations"] == [{"call": "W9XYZ-3", "age_s": 5, "sn": None}]


def test_a_here_line_is_capped_and_empty_says_nothing():
    assert V.here_line([]) is None
    assert V.here_line([{"call": "K7ABC", "age_s": 1, "sn": None}] * 12).count("K7ABC") == V.HERE_MAX


def test_a_relayed_call_says_via_in_capitals_and_a_refused_call_ends(tmp_path):
    """On the air 2026-12-17: VARA FM answered WRONG to `CONNECT <me> <them> via <digi>` and no DISCONNECTED followed,
    so the modem sat on "calling" until the five-minute timeout."""
    f = FakeVara()
    S = Station(tmp_path, "W9XYZ", f, kind="fm")
    S.v.start()
    try:
        assert wait(lambda: S.v.state()["link"] == "up")
        S.v.connect("K7ABC", via=["n0call-4"])
        assert wait(lambda: any(c.startswith("CONNECT ") for c in f.cmds))
        assert [c for c in f.cmds if c.startswith("CONNECT ")] == ["CONNECT W9XYZ K7ABC VIA N0CALL-4"]
        assert S.v.state()["session"] == "connecting"
        f.push("WRONG")
        assert wait(lambda: S.v.state()["session"] == "idle")
        assert S.got("disconnected")[-1]["why"].endswith("refused the call")
        f.push("WRONG")                                      # a WRONG to some other command later ends nothing
        time.sleep(0.2)
        assert len(S.got("disconnected")) == 1
    finally:
        S.v.stop()
        f.close()


def test_vara_fms_width_word_is_never_taken_for_a_relay():
    """On the air 2026-12-17 a station called "CONNECT W9XYZ-3 K7ABC VIA NARROW N0CALL-10": the width word had been
    learned as part of a relayed link's path."""
    from station import vara as V
    assert V.via_of("via NARROW N0CALL-10".split()) == ["N0CALL-10"]
    assert V.via_of("NARROW via N0CALL-10 N0CALL-4".split()) == ["N0CALL-10", "N0CALL-4"]
    assert V.via_of("via N0CALL-10 2300".split()) == ["N0CALL-10"]
    assert V.via_of(["NARROW"]) == [] and V.via_of([]) == []
