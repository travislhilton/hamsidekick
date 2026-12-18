"""Radio chat over ARDOP (station/ardop.py) against fake ARDOP_Win TNCs: real localhost sockets, two of them bridged.
The host interface is the one in docs/ARDOP.md; what goes over the link is HSK1 (docs/VARA.md), unchanged."""
import socket
import threading
from pathlib import Path
import time

import pytest

from station import ardop as A
from station import vara as V


class FakeTnc:
    """ARDOP_Win's host interface: commands (CR lines) on one port, framed data on the next."""

    def __init__(self):
        self.cmds, self.partner, self.listening, self.linked = [], None, False, False
        self.mycall, self.aux, self.answer = None, [], True
        self.cmd_conn = self.data_conn = None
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
        try:
            self.cmd_conn.sendall((line + "\r").encode())
        except OSError:                                   # the station closed first (a test's teardown)
            pass

    def data(self, tag: bytes, body: bytes):
        for _ in range(100):
            if self.data_conn:
                break
            time.sleep(0.01)
        try:
            self.data_conn.sendall((len(body) + 3).to_bytes(2, "big") + tag + body)
        except OSError:
            pass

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
        k = w[0]
        if k == "LISTEN":
            self.listening = w[1] == "TRUE"
            self.push(f"LISTEN NOW {w[1]}")
        elif k == "MYCALL":
            self.mycall = w[1]
        elif k == "MYAUX":
            self.aux = w[1].split(",")
        elif k in ("ARQCALL", "BURSTCALL") and getattr(self, "not_idle", False):
            self.push(f"FAULT {k} MODEM IS NOT IDLE")
        elif k in ("ARQCALL", "BURSTCALL"):
            dest = w[1]
            via = w[w.index("VIA") + 1:-1] if "VIA" in w else []
            self.push("NEWSTATE ISS")
            p = self.partner
            if p and p.listening and self.answer and dest in [p.mycall] + p.aux:
                self.linked = p.linked = True
                tail = (" VIA " + " ".join(via)) if via else ""
                p.push(f"TARGET {dest}")
                p.push(f"CONNECTED {self.mycall} 2400{tail}")
                self.push(f"CONNECTED {dest} 2400{tail}")
            else:
                self.push(f"STATUS CONNECT TO {dest} FAILED!")
                self.push("NEWSTATE DISC")
        elif k in ("DISCONNECT", "ABORT") and self.linked:
            self.linked = self.partner.linked = False
            self.push("DISCONNECTED")
            self.partner.push("DISCONNECTED")
        elif k == "SENDID":
            self.data(b"IDF", f" {self.mycall}:[] ".encode())            # the TNC's echo of what it sent
            if self.partner:
                self.partner.data(b"IDF", f"ID:{self.mycall} []:".encode())
        elif k == "VERSION":
            self.push("VERSION ARDOP_WIN_1.9.2.608 BURSTCALL=1 DIGI=1")
        elif k == "DRIVELEVEL":
            if len(w) > 1:
                self.drive = int(w[1])
                self.push(f"DRIVELEVEL NOW {w[1]}")
            else:
                self.push(f"DRIVELEVEL {getattr(self, 'drive', 54)}")
        elif k == "FMLEVELTEST":
            self.push("FMLEVELTEST Test 1 of 4")
            self.push("DRIVELEVEL AUTO 43")
            self.push("FMLEVELTEST Your transmit level is good.")

    def _read_data(self, c):
        buf = b""
        while True:
            try:
                b = c.recv(65536)
            except OSError:
                return
            if not b:
                return
            buf += b
            while len(buf) >= 2 and len(buf) >= 2 + int.from_bytes(buf[:2], "big"):
                n = int.from_bytes(buf[:2], "big")
                body, buf = buf[2:2 + n], buf[2 + n:]
                if self.linked and self.partner:
                    self.push(f"BUFFER {len(body)}")
                    self.partner.data(b"ARQ", body)
                    self.push("BUFFER 0")

    def close(self):
        self.stop.set()
        for s in [*self.ls, self.cmd_conn, self.data_conn]:
            if s:
                try:
                    s.close()
                except OSError:
                    pass


def wait(cond, t=20.0):        # long only when the machine is loaded: it returns as soon as cond holds
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class Station:
    def __init__(self, tmp, call, fake, kind="fm", **kw):
        self.events, self.tx, self.fake = [], [True], fake
        self.v = A.Ardop(tmp / call, call, kind=kind, host="127.0.0.1", cmd_port=fake.ports[0],
                         data_port=fake.ports[1], tx_allowed=lambda *a: (self.tx[0], "the operator is away"),
                         on_event=lambda n, d: self.events.append((n, d)), reconnect_s=0.1, tick_s=0.05, **kw)

    def got(self, name):
        return [d for n, d in self.events if n == name]


@pytest.fixture
def pair(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "OFFER_WAIT_S", 0.1)
    a, b = FakeTnc(), FakeTnc()
    a.partner, b.partner = b, a
    A_, B_ = Station(tmp_path, "W9XYZ-7", a), Station(tmp_path, "K7ABC", b)
    A_.v.start()
    B_.v.start()
    assert wait(lambda: A_.v.state()["link"] == "up" and B_.v.state()["link"] == "up")
    yield A_, B_
    for s in (A_, B_):
        s.v.stop()
    a.close()
    b.close()


def _link(A_, B_, via=()):
    B_.v.listen(True)
    assert wait(lambda: B_.fake.listening)
    A_.v.connect(B_.v.mycall, via)
    assert wait(lambda: A_.v.state()["session"] == "connected" and B_.v.state()["session"] == "connected")
    assert wait(lambda: A_.v.state()["peer_proto"] == "HSK1" and B_.v.state()["peer_proto"] == "HSK1")


def test_setup_is_ardops_own_and_never_listens_or_relays_by_itself(pair):
    A_, _ = pair
    assert wait(lambda: "VERSION" in A_.fake.cmds)
    c = A_.fake.cmds
    assert c[:4] == ["INITIALIZE", "LISTEN FALSE", "PROTOCOLMODE ARQ", "MYCALL W9XYZ-7"]
    assert "ARQBW 2400MAX" in c and "FMBANDWIDTH NARROW" in c and "DIGIPEATER NONE" in c and "CWID TRUE" in c
    assert not any(x.startswith(("GRIDSQUARE", "ENCRYPT", "COMPRESSION", "CHAT")) for x in c)   # no grid on the air
    assert wait(lambda: A_.v.state()["version"] == "ARDOP_WIN_1.9.2.608")
    assert A_.v.state()["modem"] == "ardop" and not A_.v.state()["listening"]


def test_chat_and_a_file_cross_an_ardop_fm_link(pair, tmp_path):
    A_, B_ = pair
    _link(A_, B_)
    assert any(x == "BURSTCALL K7ABC 5" for x in A_.fake.cmds)          # ARDOP FM calls in Burst Mode
    assert A_.v.state()["peer"] == "K7ABC" and A_.v.state()["bw"] == 2400 and A_.v.state()["local"] == "W9XYZ-7"
    assert B_.v.state()["peer"] == "W9XYZ-7" and B_.v.state()["local"] == "K7ABC"
    A_.v.send_chat("hello over ARDOP")
    assert wait(lambda: B_.got("chat") and B_.got("chat")[-1]["text"] == "hello over ARDOP")
    B_.v.send_chat("copy")
    assert wait(lambda: A_.got("chat"))
    body = bytes(range(256)) * 40                                        # more than one frame to the TNC
    A_.v.send_file(name="plan.bin", data=body)
    assert wait(lambda: B_.got("file_received"), 5) and wait(lambda: A_.got("file_sent"), 5)
    assert open(B_.got("file_received")[-1]["path"], "rb").read() == body
    A_.v.disconnect()
    assert wait(lambda: A_.v.state()["session"] == "idle" and B_.v.state()["session"] == "idle")
    assert wait(lambda: "LISTEN FALSE" in A_.fake.cmds[-3:])             # the caller was not listening: it is not now


def test_a_call_goes_through_up_to_two_digipeaters_on_fm_only(pair, tmp_path):
    A_, B_ = pair
    _link(A_, B_, via=["W9DIG-1", "W9DIG-2"])
    assert "BURSTCALL K7ABC VIA W9DIG-1 W9DIG-2 5" in A_.fake.cmds
    assert A_.v.state()["via"] == ["W9DIG-1", "W9DIG-2"] and B_.v.state()["via"] == ["W9DIG-1", "W9DIG-2"]
    with pytest.raises(V.VaraRefused, match="two digipeaters"):
        A_.v.connect("K7ABC", ["A1AAA", "A1AAB", "A1AAC"])
    f = FakeTnc()
    H = Station(tmp_path, "W9XYZ", f, kind="hf", bw=500)
    H.v.start()
    try:
        assert wait(lambda: H.v.state()["link"] == "up") and wait(lambda: "ARQBW 500MAX" in f.cmds)
        assert not any(x.startswith(("FMBANDWIDTH", "DIGIPEATER")) for x in f.cmds)
        with pytest.raises(V.VaraRefused, match="ARDOP FM only"):
            H.v.connect("K7ABC", ["W9DIG-1"])
        H.v.connect("K7ABC")
        assert wait(lambda: "ARQCALL K7ABC 5" in f.cmds)                 # HF: the call every ARDOP station answers
    finally:
        H.v.stop()
        f.close()


def test_a_call_nobody_answers_ends_as_a_failed_call(pair):
    A_, B_ = pair                                                        # K7ABC is not listening
    A_.v.connect("K7ABC")
    assert wait(lambda: A_.got("disconnected"))
    assert A_.got("disconnected")[-1]["why"] == "no answer" and A_.v.state()["session"] == "idle"


def test_a_call_the_tnc_refuses_or_would_refuse_is_freed_to_be_tried_again(pair):
    """On the air 2026-12-16: a call 5 s after an abort, with the TNC still keyed, came back "FAULT BURSTCALL MODEM IS
    NOT IDLE"; nothing went out, yet the station waited for that link and the message stayed where it was."""
    A_, B_ = pair
    A_.fake.push("PTT TRUE")
    assert wait(lambda: A_.v.state()["ptt"])
    with pytest.raises(V.VaraRefused, match="still sending"):
        A_.v.connect("K7ABC")
    assert not [c for c in A_.fake.cmds if c.startswith("BURSTCALL")] and A_.v.state()["session"] == "idle"
    A_.fake.push("PTT FALSE")
    assert wait(lambda: not A_.v.state()["ptt"])
    A_.fake.not_idle = True
    A_.v.connect("K7ABC")
    assert wait(lambda: A_.got("disconnected"))
    assert "refused the call" in A_.got("disconnected")[-1]["why"] and A_.v.state()["session"] == "idle"
    with A_.v.lock:                                                      # a call the TNC never made, then our abort:
        A_.v.st.update(session="connecting", peer="K7ABC", tnc_state="DISC")      # only the echo comes back
    A_.fake.push("ABORT")
    assert wait(lambda: A_.v.state()["session"] == "idle")


def test_an_announcement_is_an_id_frame_and_the_other_station_hears_it(pair):
    A_, B_ = pair
    A_.v.cq()
    assert wait(lambda: "SENDID" in A_.fake.cmds)                        # the fake TNC reads its commands on a thread
    assert wait(lambda: B_.got("cq_heard")) and B_.got("cq_heard")[-1]["call"] == "W9XYZ-7"
    time.sleep(0.1)
    assert not A_.got("cq_heard")                                        # its own frame, echoed, is not a station heard
    with pytest.raises(V.VaraRefused, match="ARDOP announces W9XYZ-7"):
        A_.v.cq(call="W9XYZ-14")


def test_nothing_transmits_without_permission_and_relaying_follows_listening(tmp_path):
    f = FakeTnc()
    S = Station(tmp_path, "W9XYZ-7", f, digi=True)
    S.v.start()
    try:
        assert wait(lambda: S.v.state()["link"] == "up")
        S.tx[0] = False
        for act in (lambda: S.v.listen(True), lambda: S.v.connect("K7ABC"), S.v.cq):
            with pytest.raises(V.VaraRefused, match="away"):
                act()
        assert not any(x.startswith(("LISTEN TRUE", "BURSTCALL", "SENDID")) for x in f.cmds)
        S.tx[0] = True
        S.v.listen(True)
        assert wait(lambda: f.cmds[-2:] == ["LISTEN TRUE", "DIGIPEATER W9XYZ-7"]) and S.v.state()["digi"]
        S.v.listen(False)
        assert wait(lambda: f.cmds[-2:] == ["LISTEN FALSE", "DIGIPEATER NONE"]) and not S.v.state()["digi"]
        with pytest.raises(V.VaraRefused, match="97.113"):
            S.v._cmd("ENCRYPTION RANDOM")
    finally:
        S.v.stop()
        f.close()


def test_einsteins_call_is_an_auxiliary_call_and_the_link_knows_which_was_called(tmp_path, monkeypatch):
    monkeypatch.setattr(V, "OFFER_WAIT_S", 0.1)
    a, b = FakeTnc(), FakeTnc()
    a.partner, b.partner = b, a
    A_, B_ = Station(tmp_path, "K7ABC", a), Station(tmp_path, "W9XYZ-7", b, aux_calls=["W9XYZ-14"])
    for s in (A_, B_):
        s.v.start()
    try:
        assert wait(lambda: A_.v.state()["link"] == "up" and B_.v.state()["link"] == "up")
        assert wait(lambda: "MYAUX W9XYZ-14" in b.cmds) and "MYCALL W9XYZ-7" in b.cmds
        B_.v.listen(True)
        A_.v.connect("W9XYZ-14")
        assert wait(lambda: B_.v.state()["session"] == "connected")
        assert wait(lambda: B_.got("connected")) and B_.got("connected")[-1]["dir"] == "in"
        assert B_.v.state()["local"] == "W9XYZ-14"
        A_.v.disconnect()
        assert wait(lambda: B_.v.state()["session"] == "idle")
        B_.v.set_calls(["W9XYZ-14"])                                     # the operator left: only Einstein answers
        assert wait(lambda: "MYCALL W9XYZ-14" in b.cmds) and B_.v.state()["calls"] == ["W9XYZ-14"]
    finally:
        for s in (A_, B_):
            s.v.stop()
        a.close()
        b.close()


def test_stopping_never_leaves_the_tnc_answering_calls(pair):
    A_, _ = pair
    A_.v.listen(True)
    A_.v.stop()
    assert wait(lambda: "LISTEN FALSE" in A_.fake.cmds[-2:])


# ----- the station's own copy of ARDOP_Win -----
def _express(root, port=8517):
    d = root / "RMS Express"
    d.mkdir()
    (d / A.EXE).write_bytes(b"MZ-1")
    (d / "nsoftware.IPWorks.dll").write_bytes(b"dll")
    (d / A.INI).write_text(
        "[FM ARDOP_Win TNC]\r\nTCPIP Port=%d\r\nCallsign=W9XYZ\r\nStartMinimized=False\r\n"
        "CaptureDevice=USB Audio (Interface)\r\nPlaybackDevice=USB Audio (Interface)\r\nDriveLevel=54\r\n"
        "[FM Radio]\r\nPTT Control Port=CMedia\r\n[FM]\r\nPTT=EXAMPLE-PTT\r\nTX Delay=500\r\nDigipeating=True\r\n"
        "[ARDOP_Win TNC]\r\nCaptureDevice=HF Codec\r\n" % port, encoding="latin-1")
    return d


def test_our_copy_is_installed_from_winlink_express_with_its_own_settings(tmp_path):
    src = _express(tmp_path)
    started = []

    class P:
        def poll(self):
            return None

        def terminate(self):
            started.append("terminated")

    def popen(args, cwd):
        started.append((args, cwd))
        return P()

    t = A.Tnc(tmp_path / "ours", "fm", 8525, sources=lambda: [src], popen=popen)
    assert t.ensure() and (tmp_path / "ours" / A.EXE).read_bytes() == b"MZ-1"
    assert (tmp_path / "ours" / "nsoftware.IPWorks.dll").is_file()
    args, cwd = started[0]
    assert args[1:] == ["TCPIP", "8525", "127.0.0.1", "FM"] and cwd == str(tmp_path / "ours")
    ini = A.ini_read((tmp_path / "ours" / A.INI).read_text(encoding="latin-1"))
    main = ini["FM ARDOP_Win TNC"]
    assert main["TCPIP Port"] == "8525" and main["Callsign"] == "" and main["StartMinimized"] == "True"
    assert main["CaptureDevice"] == "USB Audio (Interface)" and main["DriveLevel"] == "54"   # the operator's tested setup
    assert ini["FM"]["PTT"] == "EXAMPLE-PTT" and ini["FM"]["Digipeating"] == "False"            # never relays by itself
    assert "ARDOP_Win TNC" not in ini or "CaptureDevice" not in ini.get("ARDOP_Win TNC", {})  # FM copy: FM settings only
    assert A.ini_read((src / A.INI).read_text(encoding="latin-1"))["FM"]["Digipeating"] == "True"   # Express's untouched
    assert not t.ensure()                                                # already running: not started twice
    (src / A.EXE).write_bytes(b"MZ-22")                                  # Winlink Express updated ARDOP
    t.proc = None
    t.started_at = 0
    assert t.ensure() and (tmp_path / "ours" / A.EXE).read_bytes() == b"MZ-22"
    t.stop()
    assert started[-1] == "terminated"


def test_no_winlink_express_says_what_to_install(tmp_path):
    t = A.Tnc(tmp_path / "ours", "hf", 8535, sources=lambda: [], popen=lambda a, c: None)
    assert not t.ensure() and "install Winlink Express" in t.error


def test_winlink_expresss_own_ardop_window_is_told_from_ours():
    lines = ('"C:\\RMS Express\\ARDOP_Win.exe" TCPIP 8517 127.0.0.1 FM\n'
             '"C:\\HAM-Sidekick-Station\\data\\ardop\\r1-fm\\ARDOP_Win.exe" TCPIP 8525 127.0.0.1 FM\n')
    ours = ["C:\\HAM-Sidekick-Station\\data\\ardop\\r1-fm"]
    assert A.express_tnc_open("fm", ours, run=lambda s: lines)
    assert not A.express_tnc_open("hf", ours, run=lambda s: lines)
    assert not A.express_tnc_open("fm", ours, run=lambda s: lines.splitlines()[1])


def test_the_installer_and_the_page_offer_both_modems():
    """Owner 2026-12-16: "our setup and installation include both VARA and ARDOP install options"."""
    root = Path(__file__).resolve().parent.parent
    ps = (root / "install" / "windows" / "install.ps1").read_text(encoding="utf-8")
    assert "[ValidateSet('', 'vara', 'ardop', 'both', 'none')][string]$Modems" in ps and "$ArdopFrom" in ps
    assert "modems-asked.txt" in ps                                  # asked once: a second run stays silent
    assert "IsInputRedirected" in ps.split('Step "Radio chat modems')[1].split('Step "What the station changes')[0]
    page = (root / "station" / "static" / "index.html").read_text(encoding="utf-8")
    assert 'const ASEP="__ardop"' in page and "Set up the ARDOP modem" in page and "Set up the VARA modem" in page
    assert "data-vpm" in page and "suggest_ardop_ports" in page
    assert "GRIDSQUARE" not in (root / "station" / "ardop.py").read_text().replace("never sends GRIDSQUARE", "")


def test_a_data_only_station_needs_no_speech_engine_and_an_update_keeps_it():
    """Owner 2026-12-16: Einstein beside a Winlink gateway, on its PC: "We won't be running any net recordings". The
    station had refused to start with no speech engine."""
    from station import engine
    assert engine.NoEngine().transcribe(None)["text"] == ""
    main = (Path(__file__).parent.parent / "station" / "__main__.py").read_text(encoding="utf-8")
    assert '"--data-only"' in main and "a.no_listen = True" in main and "engine.NoEngine()" in main
    ps = (Path(__file__).parent.parent / "install" / "windows" / "install.ps1").read_text(encoding="utf-8")
    assert "[switch]$DataOnly" in ps and "data-only.txt" in ps and "' --data-only'" in ps
    assert ps.index("$dataOnly = Test-Path") < ps.index("if (-not $SkipModels) {")       # before the models are fetched


def test_gateway_program_folders_are_offered_as_a_settings_source(tmp_path):
    rms = tmp_path / "RMS"
    for name, port, dev in (("RMS Packet 2m", 8517, "Radio A"), ("RMS Packet 70cm", 8527, "Radio B"), ("Empty", 1, "")):
        d = rms / name
        d.mkdir(parents=True)
        (d / A.EXE).write_bytes(b"x")
        (d / A.INI).write_text(f"[FM ARDOP_Win TNC]\nTCPIP Port={port}\nCaptureDevice={dev}\nDriveLevel=76\n", encoding="latin-1")
    got = A.setup_folders("fm", roots=[rms])
    assert [(g["name"], g["device"], g["port"]) for g in got if "RMS Packet" in g["name"]] == \
        [("RMS Packet 2m", "Radio A", "8517"), ("RMS Packet 70cm", "Radio B", "8527")]
    assert not [g for g in A.setup_folders("hf", roots=[rms]) if "RMS Packet" in g["name"]]
    t = A.Tnc(tmp_path / "ours" / "r-fm", "fm", 8535, sources=lambda: [rms / "RMS Packet 70cm"])
    assert t.install()
    t.write_ini()
    mine = A.ini_read((t.folder / A.INI).read_text(encoding="latin-1"))["FM ARDOP_Win TNC"]
    assert (mine["CaptureDevice"], mine["DriveLevel"], mine["TCPIP Port"], mine["Callsign"]) == ("Radio B", "76", "8535", "")
    t.forget_settings()
    assert not (t.folder / A.INI).exists()


def test_asking_whether_the_tnc_is_up_never_connects_to_it(tmp_path):
    """ARDOP_Win ends itself when its host's connection closes: a connect-and-hang-up probe killed it at every start
    (seen on a station 2026-12-16). The check binds; it never connects."""
    a, b = socket.socket(), socket.socket()
    a.bind(("127.0.0.1", 0))
    port = a.getsockname()[1]
    t = A.Tnc(tmp_path / "x", "fm", port)
    try:
        b.bind(("127.0.0.1", port + 1))
    except OSError:
        pytest.skip("the next port is taken on this machine")
    a.listen(1); b.listen(1)
    a.settimeout(0.3)
    assert t.listening()
    with pytest.raises(OSError):
        a.accept()                                         # nobody connected
    a.close(); b.close()
    assert not t.listening()


def test_drive_level_comes_from_the_copied_setup_and_the_level_test_sets_it(pair, tmp_path):
    """Owner 2026-12-16: a working ARDOP setup is copied (only the ports change); the FM Level Test with the other
    station then sets the drive level; a copy with nothing to copy starts at 50."""
    A_, _ = pair
    assert wait(lambda: "DRIVELEVEL" in A_.fake.cmds)                                  # none saved: asks the TNC for its own
    assert wait(lambda: A_.v.state().get("drive") == 54)
    A_.tx[0] = False
    with pytest.raises(V.VaraRefused):
        A_.v.level_test("K7ABC")                                         # it transmits: needs permission
    A_.tx[0] = True
    with pytest.raises(V.VaraRefused):
        A_.v.level_test("not a call")
    A_.v.level_test("k7abc")
    assert wait(lambda: "FMLEVELTEST K7ABC AUTO" in A_.fake.cmds)
    assert wait(lambda: A_.v.state().get("drive") == 43)
    assert wait(lambda: any(e[0] == "drive" and e[1]["level"] == 43 for e in A_.events))
    assert wait(lambda: "transmit level is good" in A_.v.state()["leveltest"][-1]["text"])
    t = A.Tnc(tmp_path / "none-fm", "fm", 8525, sources=lambda: [])      # nothing to copy from
    t.write_ini()
    assert A.ini_read((tmp_path / "none-fm" / A.INI).read_text())["FM ARDOP_Win TNC"]["DriveLevel"] == "50"


def test_relaying_is_never_on_under_automatic_control(tmp_path):
    """Seen on a station 2026-12-16: with the operator away and Einstein answering, the modem listened (allowed) and
    had turned the digipeater on too. Relaying needs the operator present; it follows them within seconds."""
    f = FakeTnc()
    here = [False]
    v = A.Ardop(tmp_path / "x", "W9XYZ-7", kind="fm", host="127.0.0.1", cmd_port=f.ports[0], data_port=f.ports[1],
                tx_allowed=lambda p=None: (True, "") if p == "listen" or here[0] else (False, "the operator is away"),
                on_event=lambda n, d: None, reconnect_s=0.1, tick_s=0.05, digi=True)
    v.start()
    try:
        assert wait(lambda: v.state()["link"] == "up")
        v.listen(True)                                              # automatic control: answering is allowed
        assert wait(lambda: f.cmds[-2:] == ["LISTEN TRUE", "DIGIPEATER NONE"]) and not v.state()["digi"]
        here[0] = True
        v._digi_at = 0
        assert wait(lambda: f.cmds[-1] == "DIGIPEATER W9XYZ-7" and v.state()["digi"], 5)
        here[0] = False
        v._digi_at = 0
        assert wait(lambda: f.cmds[-1] == "DIGIPEATER NONE" and not v.state()["digi"], 5)
    finally:
        v.stop()
        f.close()


def test_a_busy_detector_that_never_lets_go_is_relearned(tmp_path):
    """On the air 2026-12-17: a TNC restarted with a saved busy profile that no longer matched the radio said BUSY
    for 19 minutes without a break and the station sent nothing. Started without the profile it learned again."""
    f = FakeTnc()

    class OurTnc:
        error = None
        stopped = forgot = 0
        def listening(self): return True
        def running(self): return True
        def ensure(self): return False
        def stop(self): self.stopped += 1
        def forget_busy_profile(self): self.forgot += 1; return True

    t = OurTnc()
    v = A.Ardop(tmp_path / "x", "W9XYZ-7", kind="fm", host="127.0.0.1", cmd_port=f.ports[0], data_port=f.ports[1],
                tx_allowed=lambda p=None: (True, ""), on_event=lambda n, d: None, reconnect_s=0.1, tick_s=0.05, tnc=t)
    v.start()
    try:
        assert wait(lambda: v.state()["link"] == "up")
        f.push("BUSY TRUE")
        assert wait(lambda: getattr(v, "_busy_since", None) is not None)
        since = v._busy_since
        v._busy_watch(since + A.BUSY_WARN_S + 1)
        assert v.state()["busy_for"] >= A.BUSY_WARN_S and not t.stopped      # said on the card first
        f.push("BUSY FALSE")                                                 # it let go: nothing to do
        assert wait(lambda: v._busy_since is None)
        v._busy_watch(since + A.BUSY_STUCK_S + 1)
        assert not t.stopped and v.state()["busy_for"] is None
        f.push("BUSY TRUE")
        assert wait(lambda: v._busy_since is not None)
        since = v._busy_since
        v._busy_watch(since + A.BUSY_STUCK_S + 1)
        assert (t.stopped, t.forgot) == (1, 1)
        v._busy_since = since                                                # still busy after the restart: a
        v._busy_watch(since + 2 * A.BUSY_STUCK_S)                            # frequency really in use is left alone
        assert t.stopped == 1
    finally:
        v.stop()
        f.close()


def test_the_busy_profile_is_dropped_from_our_copys_settings(tmp_path):
    t = A.Tnc(tmp_path / "ours-fm", "fm", 8525, sources=lambda: [])
    t.write_ini()
    p = tmp_path / "ours-fm" / A.INI
    p.write_text(p.read_text(encoding="latin-1").replace("TCPIP Port=", "Busy Profile=48000:10.1,6.5\r\nTCPIP Port="),
                 encoding="latin-1", newline="")
    assert "Busy Profile" in p.read_text(encoding="latin-1")
    assert t.forget_busy_profile() is True
    text = p.read_text(encoding="latin-1")
    assert "Busy Profile" not in text and "TCPIP Port=8525" in text
    assert t.forget_busy_profile() is False
