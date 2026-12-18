"""Radio chat over ARDOP (owner 2026-12-16: "implement ARDOP TNC support for our chat capability in addition to VARA
Chat ... chat over radio can use VARA or ARDOP", "ARDOP has both FM and HF versions", "does have a digipeater
capability", "allow VARA and ARDOP to listen together on one radio from the start").

The TNC is ARDOP_Win (Amateur Radio Digital Open Protocol; the program Winlink Express brings and updates): legacy
ARDOP and Burst Mode on HF, ARDOP FM (Burst Mode, Narrow / Wide, up to two digipeaters) on VHF / UHF. The station runs
ITS OWN COPY, in its own folder with its own ports, settings and logs (`Tnc` below): Winlink Express keeps the copy it
starts itself, so both can be open at once (owner: "the same ARDOP, but different copies").

What goes over the link is the same HSK1 framing as over VARA (docs/VARA.md; station/vara.py does all of it): `Ardop`
is that class with ARDOP's host interface under it.

  command port (N)   ASCII lines ending in CR, both ways. We send INITIALIZE, MYCALL, MYAUX, LISTEN TRUE|FALSE,
                     ARQBW, FMBANDWIDTH, ARQCALL / BURSTCALL <call> [VIA d1 [d2]] <repeats>, DISCONNECT, ABORT, SENDID,
                     DIGIPEATER <call>|NONE; the TNC reports CONNECTED <call> <bw> [VIA ...], DISCONNECTED, TARGET,
                     BUFFER <n>, PTT TRUE|FALSE, BUSY TRUE|FALSE, NEWSTATE, PENDING, STATUS ..., FAULT ...
  data port (N + 1)  to the TNC: <2-byte length><bytes>; from it: <2-byte length><3-letter tag><bytes>, the tag ARQ (the
                     link's data), IDF (an ID frame heard: "ID:<call> [<grid>]:"), FEC or ERR.

Differences from VARA that the operator meets (docs/ARDOP.md):
  * An announcement is ARDOP's ID frame (SENDID): the call the TNC has as MYCALL, nothing else. No grid square is ever
    given to the TNC, so none goes on the air (the station's coordinates are never transmitted).
  * The TNC does not compress: there is no COMPRESSION command.
  * Being a digipeater (relaying other stations' links) is off unless the operator ticks it, and then only while this
    modem may answer calls at all (the operator present): DIGIPEATER NONE goes with every LISTEN FALSE.
  * Never encrypted: no ENCRYPTION command is sent (`_cmd` refuses one), and ARDOP_Win itself never encrypts under an
    amateur callsign.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path

from .vara import CALL_RE, Vara, VaraRefused

EXE = "ARDOP_Win.exe"
INI = "ARDOP_Win TNC.ini"
# beside the program in Winlink Express's folder: its help, and the libraries a copy elsewhere may need
BESIDE = ("ARDOP_Win TNC.chm", "nsoftware.IPWorks.dll", "nsoftware.IPWorks.System.dll",
          "Microsoft.DirectX.dll", "Microsoft.DirectX.DirectSound.dll")
PORTS = (8525, 8535, 8545, 8555, 8565, 8575)      # suggested command ports (data = + 1): clear of Express's 8515-8518
HF_BW = (500, 1000, 2000, 2400)
DRIVE = 50                         # the drive level of a copy that had no configured ARDOP to copy (owner 2026-12-16):
                                   # ARDOP's own default of 90 overdrives most FM radios; the FM Level Test sets it
REPEATS = 5                                        # connect requests before a call gives up (ARDOP's own default)
ARQ_TIMEOUT_S = 120
# A busy detector that never lets go. ARDOP_Win's FM detector compares the receiver's audio with the static it has
# learned ("Busy Profile" in its settings). On the air 2026-12-17 a station's TNC was restarted with a profile that
# no longer matched the radio (a different radio and volume, and a transmission in progress at the restart): it
# took the radio's own static for a signal, said BUSY for 19 minutes without a break, and the station, which waits
# for a clear frequency, sent nothing. Started without the saved profile the TNC learned the static again in
# seconds. So: BUSY without a break for this long, with no link of ours up, and our own copy of the TNC is restarted
# without its profile; not again for BUSY_RELEARN_EVERY_S (a frequency really in use that long is left alone).
BUSY_STUCK_S = 300
BUSY_WARN_S = 120
BUSY_RELEARN_EVERY_S = 1800
CHUNK = 4000                                       # bytes per frame to the TNC's data port
TAGS = (b"ARQ", b"FEC", b"ERR", b"IDF")
ID_RE = re.compile(r"\b([A-Z0-9]{3,7}(?:-(?:1[0-5]|[0-9A-Z]))?)\b")
SECTIONS = {"fm": ("FM ARDOP_Win TNC", "FM Radio", "FM"), "hf": ("ARDOP_Win TNC", "Radio")}


# ---------------------------------------------------------------------- ARDOP_Win's settings file -----------------
def ini_read(text: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    sec = None
    for line in str(text or "").splitlines():
        m = re.fullmatch(r"\s*\[(.+?)\]\s*", line)
        if m:
            sec = out.setdefault(m.group(1), {})
        elif sec is not None and "=" in line:
            k, _, v = line.partition("=")
            sec[k.strip()] = v.strip()
    return out


def ini_write(d: dict[str, dict[str, str]]) -> str:
    return "".join(f"[{s}]\r\n" + "".join(f"{k}={v}\r\n" for k, v in kv.items()) + "\r\n" for s, kv in d.items())


def express_folders() -> list[Path]:
    """Folders that may hold ARDOP_Win.exe: every Winlink Express on this PC (it installs and updates ARDOP_Win)."""
    try:
        from .winlink import find_installs
        return [Path(p) for p in find_installs()]
    except Exception:  # noqa: BLE001
        return []


def setup_folders(kind: str, roots=None) -> list[dict]:
    """Folders on this PC that hold an ARDOP_Win with settings for this kind (a sound card chosen): Winlink Express's,
    and those of gateway programs that bring their own copy (RMS Packet, RMS Trimode under C:\\RMS). The operator
    picks which one a modem's copy takes its sound card, PTT and levels from."""
    main = SECTIONS[kind][0]
    seen, out = set(), []
    dirs = list(express_folders())
    for root in (roots if roots is not None else [Path("C:/RMS")]):
        try:
            dirs += sorted(d for d in Path(root).iterdir() if d.is_dir())
        except OSError:
            pass
    for d in dirs:
        d = Path(d)
        if str(d).lower() in seen or not (d / EXE).is_file():
            continue
        seen.add(str(d).lower())
        try:
            sec = ini_read((d / INI).read_text(encoding="latin-1")).get(main) or {}
        except OSError:
            sec = {}
        if sec.get("CaptureDevice"):
            out.append({"path": str(d), "name": d.name, "device": sec.get("CaptureDevice"),
                        "port": sec.get("TCPIP Port")})
    return out


class Tnc:
    """The station's own copy of ARDOP_Win for one modem: installed from Winlink Express's folder, given its own
    settings, started on the desktop (it does not open its ports from a background session: W9XYZ-3, 2026-12-16) and
    ended with the station (a TNC with no host must not stay listening on the air)."""

    def __init__(self, folder, kind: str, port: int, sources=None, popen=None, call_ok=None):
        self.folder, self.kind, self.port = Path(folder), kind, int(port)
        self.sources = sources if sources is not None else express_folders
        self.popen = popen or _spawn
        self.proc = None
        self.error = None
        self.lock = threading.Lock()
        self.started_at = 0.0

    def source(self) -> Path | None:
        """Where ARDOP_Win comes from: Winlink Express's folder (it keeps ARDOP up to date), else the copy the
        installer put in data/ardop/_source (install.ps1 -ArdopFrom: a PC without Winlink Express)."""
        for d in list(self.sources() or []) + [self.folder.parent / "_source"]:
            if (Path(d) / EXE).is_file():
                return Path(d)
        return None

    def installed(self) -> bool:
        return (self.folder / EXE).is_file()

    def install(self) -> bool:
        """Copy ARDOP_Win (and what stands beside it) from Winlink Express when ours is missing or older. True when a
        copy is in place."""
        src = self.source()
        if src is None:
            if not self.installed():
                self.error = ("ARDOP is not on this PC yet: install Winlink Express (it brings ARDOP_Win) and open "
                              "an ARDOP session in it once to set up its sound card, or run the station's installer "
                              "with -ArdopFrom <a folder that holds ARDOP_Win.exe>; then switch this modem on again")
            return self.installed()
        self.folder.mkdir(parents=True, exist_ok=True)
        for name in (EXE,) + BESIDE:
            s, d = src / name, self.folder / name
            try:
                if s.is_file() and (not d.is_file() or s.stat().st_size != d.stat().st_size
                                    or s.stat().st_mtime > d.stat().st_mtime + 1):
                    shutil.copy2(s, d)
            except OSError as e:                      # ours is running: the newer one is taken at the next start
                if name == EXE and not d.is_file():
                    self.error = f"could not copy ARDOP_Win from {src}: {e}"
                    return False
        return True

    def write_ini(self) -> None:
        """Our copy's settings. The first time, the sound card, PTT and levels are taken from Winlink Express's own
        ARDOP settings for the same kind (HF or FM): the operator set those up and tested them there. Every time: our
        port, no callsign of its own (the station gives it), minimized, and no digipeating until the station says."""
        path = self.folder / INI
        try:
            mine = ini_read(path.read_text(encoding="latin-1"))
        except OSError:
            mine = {}
        main, *rest = SECTIONS[self.kind]
        if not (mine.get(main) or {}).get("CaptureDevice"):
            src = self.source()
            try:
                theirs = ini_read((src / INI).read_text(encoding="latin-1")) if src else {}
            except OSError:
                theirs = {}
            for sec in (main, *rest):
                if theirs.get(sec):
                    mine[sec] = dict(theirs[sec]) | (mine.get(sec) or {})
        m = mine.setdefault(main, {})
        m.update({"TCPIP Port": str(self.port), "TCPIP Address": "127.0.0.1", "HostTCPIP": "True",
                  "HostSerial": "False", "HostBlueTooth": "False", "Callsign": "", "StartMinimized": "True"})
        m.setdefault("ARQBandwidth", "2400MAX")
        m.setdefault("DriveLevel", str(DRIVE))              # a copy with no configured ARDOP to take it from
        m.setdefault("2400 Bandwidth Migration Complete", "True")
        if self.kind == "fm":
            mine.setdefault("FM", {})["Digipeating"] = "False"
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(ini_write(mine), encoding="latin-1", newline="")
        tmp.replace(path)

    def forget_settings(self) -> None:
        """Drop our copy's settings so the next start takes them again from the source folder."""
        try:
            (self.folder / INI).unlink()
        except OSError:
            pass

    def forget_busy_profile(self) -> bool:
        """Drop the static the TNC's busy detector learned, so the next start learns it again."""
        path = self.folder / INI
        try:
            d = ini_read(path.read_text(encoding="latin-1"))
        except OSError:
            return False
        had = False
        for kv in d.values():
            had = kv.pop("Busy Profile", None) is not None or had
        if had:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(ini_write(d), encoding="latin-1", newline="")
            tmp.replace(path)
        return had

    def listening(self) -> bool:
        """Has the TNC opened its two ports? Asked WITHOUT connecting: ARDOP_Win started by a host ends itself when
        that host's connection closes, so a connect-and-hang-up probe killed it at every start (seen on a station
        2026-12-16: "Closing" 10 ms after the probe, again and again). A port is taken when we cannot bind it."""
        for port in (self.port, self.port + 1):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                if os.name == "nt":
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                s.bind(("127.0.0.1", port))
                return False                              # free: nothing listens there yet
            except OSError:
                pass
            finally:
                s.close()
        return True

    def running(self) -> bool:
        p = self.proc
        return bool(p is not None and p.poll() is None)

    def ensure(self) -> bool:
        """Start our copy when it is not running. True when it was started now (its ports open a few seconds later)."""
        with self.lock:
            if self.running() or time.monotonic() - self.started_at < 15:
                return False
            if os.name != "nt" and self.popen is _spawn:
                self.error = "ARDOP_Win runs on Windows"
                return False
            self.error = None
            if not self.install():
                return False
            try:
                self.write_ini()
                args = [str(self.folder / EXE), "TCPIP", str(self.port), "127.0.0.1"] + (["FM"] if self.kind == "fm" else [])
                self.proc = self.popen(args, str(self.folder))
                self.started_at = time.monotonic()
                return True
            except OSError as e:
                self.error = f"could not start ARDOP_Win: {e}"
                return False

    def stop(self) -> None:
        with self.lock:
            p, self.proc = self.proc, None
        if p is not None:
            try:
                p.terminate()
            except Exception:  # noqa: BLE001
                pass


_JOB = None


def _spawn(args, cwd):
    """Start ARDOP_Win as a child that Windows ends when the station ends (a job object): the station is the TNC's
    only host, and a TNC left alone would keep its last LISTEN state on the air."""
    p = subprocess.Popen(args, cwd=cwd)  # noqa: S603 - our own copy of ARDOP_Win, fixed arguments
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            global _JOB
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            if _JOB is None:
                class Basic(ctypes.Structure):
                    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                                ("SchedulingClass", wintypes.DWORD)]

                class IoCounters(ctypes.Structure):
                    _fields_ = [(n, ctypes.c_uint64) for n in ("r", "w", "o", "rb", "wb", "ob")]

                class Extended(ctypes.Structure):
                    _fields_ = [("Basic", Basic), ("Io", IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                                ("PeakJobMemoryUsed", ctypes.c_size_t)]
                job = k32.CreateJobObjectW(None, None)
                info = Extended()
                info.Basic.LimitFlags = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                if job and k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                    _JOB = job
            if _JOB:
                k32.AssignProcessToJobObject(_JOB, wintypes.HANDLE(int(p._handle)))  # noqa: SLF001
        except Exception:  # noqa: BLE001 - without the job the TNC still stops with Tnc.stop()
            pass
    return p


def express_tnc_open(kind: str, ours=(), run=None) -> bool:
    """Is a copy of ARDOP_Win that is NOT ours running for this kind (Winlink Express's ARDOP session window is open)?
    Asked only for a modem that takes turns with Winlink Express."""
    if os.name != "nt" and run is None:
        return False
    try:
        out = (run or _ps)("Get-CimInstance Win32_Process -Filter \"Name='ARDOP_Win.exe'\" | "
                           "ForEach-Object { $_.CommandLine }")
    except Exception:  # noqa: BLE001
        return False
    mine = [str(o).lower().rstrip("\\/") for o in ours]
    for line in str(out or "").splitlines():
        low = line.strip().lower()
        if not low or any(m and m in low for m in mine):
            continue
        fm = low.split()[-1:] == ["fm"]
        if fm == (kind == "fm"):
            return True
    return False


def _ps(script: str) -> str:
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                          text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout


# ---------------------------------------------------------------------- the driver --------------------------------
class _Framed:
    """The TNC's data port as vara.py writes to it: every write goes out as <2-byte length><bytes> frames."""

    def __init__(self, sock):
        self.sock = sock

    def sendall(self, b: bytes):
        for i in range(0, len(b), CHUNK):
            part = b[i:i + CHUNK]
            self.sock.sendall(len(part).to_bytes(2, "big") + part)

    def recv(self, n):
        return self.sock.recv(n)

    def fileno(self):
        return self.sock.fileno()

    def close(self):
        self.sock.close()

    def settimeout(self, t):
        self.sock.settimeout(t)


class Ardop(Vara):
    NAME = "ARDOP"
    EXPRESS_WHY = "Winlink Express has its own ARDOP session open on this radio"

    def __init__(self, *a, bw=None, fm_width: str = "narrow", digi: bool = False, tnc: Tnc | None = None,
                 drive: int | None = None, **kw):
        if bw not in (None, "") and bw not in HF_BW:
            raise ValueError("ARDOP bandwidth is 500, 1000, 2000 or 2400 Hz")
        kw.setdefault("winlink_open", lambda: False)      # our own copy: Express's being open does not take it away
        super().__init__(*a, bw=None, **kw)
        self.abw = int(bw) if bw else 2400
        self.fm_width = "wide" if fm_width == "wide" else "narrow"
        self.drive = None if drive is None else max(0, min(100, int(drive)))
        self.digi, self.tnc = bool(digi), tnc
        self._rx = bytearray()
        self._target = None
        self._call_iss = False
        self._aux_set = False
        self.st.update(modem="ardop", version=None, tnc_state=None, fm_session=None, digi=False)

    # ----- the operator's actions -----
    def listen(self, on: bool):
        self._need_link()
        if on:
            self._need_tx("listen")
            self._cmd("LISTEN TRUE")
        else:
            self._cmd("LISTEN FALSE")
        self._digi(bool(on))
        with self.lock:
            self.listening = self.st["listening"] = bool(on)
        self._emit("status", self.state())

    def _operator_here(self) -> bool:
        r = self._allowed("operator")
        return bool(r if isinstance(r, bool) else r[0])

    def watchdog(self):
        """... and relaying follows the operator: off within seconds of the operator leaving (with Einstein answering
        under automatic control the modem still listens, but it never digipeats then), back on when they return."""
        super().watchdog()
        now = time.monotonic()
        self._busy_watch(now)
        if self.kind != "fm" or not self.digi or now - getattr(self, "_digi_at", 0) < 3:
            return
        self._digi_at = now
        with self.lock:
            up, listening, have = self.st.get("link") == "up", self.listening, bool(self.st.get("digi"))
        if up and have != bool(listening and self._operator_here()):
            self._digi(listening)

    def _busy_watch(self, now: float):
        """BUSY without a break (BUSY_STUCK_S above): say so on the card, then relearn the detector."""
        since = getattr(self, "_busy_since", None)
        with self.lock:
            idle = self.st.get("link") == "up" and self.st.get("session") == "idle" and not self.st.get("ptt")
            if not idle or since is None:
                if since is not None and not idle:
                    self._busy_since = now               # a link of ours: the count starts after it
                self.st["busy_for"] = None
                return
            self.st["busy_for"] = int(now - since) if now - since >= BUSY_WARN_S else None
        if now - since < BUSY_STUCK_S or self.tnc is None or not self.tnc.running():
            return                                       # not ours to restart (Winlink Express's copy): the card says so
        if now - getattr(self, "_busy_relearn_at", -BUSY_RELEARN_EVERY_S) < BUSY_RELEARN_EVERY_S:
            return
        self._busy_relearn_at, self._busy_since = now, None
        self._raw("#", f"BUSY for {int(now - since)} s without a break: restarting the TNC to learn the receiver's "
                       f"static again")
        self.tnc.stop()                                  # the link drops; _open starts it again
        self.tnc.forget_busy_profile()

    def _digi(self, on: bool):
        """Relaying for other stations (ARDOP FM): only when ticked, only while this modem answers calls, and only
        with the operator present (never under automatic control: docs/PART97.md)."""
        if self.kind != "fm":
            return
        want = bool(on and self.digi and self._operator_here())
        try:
            self._cmd(f"DIGIPEATER {self.calls[0]}" if want else "DIGIPEATER NONE")
        except (OSError, VaraRefused):
            return
        with self.lock:
            self.st["digi"] = want

    def connect(self, dest: str, via=()):
        dest = str(dest or "").strip().upper()
        via = [str(v).strip().upper() for v in via or () if str(v).strip()]
        if not CALL_RE.match(dest) or any(not CALL_RE.match(v) for v in via):
            raise VaraRefused("that is not a callsign")
        if via and self.kind != "fm":
            raise VaraRefused("digipeaters are ARDOP FM only")
        if len(via) > 2:
            raise VaraRefused("ARDOP FM relays through at most two digipeaters")
        self._need_link()
        if self.st["session"] != "idle":
            raise VaraRefused("already in a session: disconnect first")
        if self.st.get("ptt"):                              # on the air 2026-12-16: a call 5 s after an abort, with the
            raise VaraRefused("the modem is still sending: the call goes when it stops")   # TNC still keyed, was refused
        self._need_tx("operator")
        with self.lock:
            self.st["session"], self.st["peer"], self.st["via"] = "connecting", dest, via
            self._call_iss = False
        if self.kind == "fm":                               # ARDOP FM is Burst Mode; VIA names the digipeaters
            self._cmd(f"BURSTCALL {dest}" + (" VIA " + " ".join(via) if via else "") + f" {REPEATS}")
        else:                                               # every ARDOP station answers it; Burst Mode is offered
            self._cmd(f"ARQCALL {dest} {REPEATS}")          # once connected
        self._log({"kind": "call", "dir": "out", "peer": dest, "via": via})
        self._emit("status", self.state())

    def level_test(self, dest: str):
        """ARDOP FM's own level test with one other ARDOP FM station (idle, on the frequency; it answers by itself):
        test tones both ways, about 25 s, and the TNC sets this station's drive level (AUTO). It transmits."""
        dest = str(dest or "").strip().upper()
        if not CALL_RE.match(dest):
            raise VaraRefused("that is not a callsign")
        if self.kind != "fm":
            raise VaraRefused("the level test is for ARDOP FM (on HF set the drive level by the radio's ALC)")
        self._need_link()
        if self.st["session"] != "idle":
            raise VaraRefused("a level test needs the modem idle: close the link first")
        self._need_tx("operator")
        with self.lock:
            self.st["leveltest"] = [{"at": time.time(), "text": f"Level test with {dest} started"}]
        self._cmd(f"FMLEVELTEST {dest} AUTO")
        self._log({"kind": "leveltest", "dir": "out", "peer": dest})
        self._emit("leveltest", {"peer": dest})

    def cq(self, via=(), call: str | None = None):
        """An announcement: ARDOP's ID frame, which carries the call the TNC has as MYCALL (the first of ours)."""
        call = str(call or self.calls[0]).upper()
        self._need_link()
        if call != self.calls[0].upper():
            raise VaraRefused(f"ARDOP announces {self.calls[0]} here: an ID frame carries the modem's own call")
        self._need_tx("operator" if call == self.mycall.upper() else f"cq:{call}")
        if self.st["session"] != "idle":
            raise VaraRefused("a link is up: the announcement waits")
        self._cmd("SENDID")
        with self.lock:
            self.st["cq_at"] = self.clock()
        self._log({"kind": "cq", "dir": "out", "call": call})

    # ----- the sockets -----
    def _cmd(self, line: str):
        w = line.upper().split()
        if not w or w[0] in ("COMPRESSION", "CHAT", "P2P"):      # VARA's own; ARDOP has no such setting
            return
        if w[0] == "LISTEN" and len(w) > 1 and w[1] in ("ON", "OFF", "CQ"):
            line = "LISTEN TRUE" if w[1] != "OFF" else "LISTEN FALSE"
        if w[0] == "MYCALL" and len(w) > 2:
            return self._send_calls(w[1:])
        super()._cmd(line)

    def _send_calls(self, calls):
        """MYCALL is the first call; the rest (Einstein's own) are MYAUX: the TNC answers those too."""
        super()._cmd(f"MYCALL {calls[0]}")
        aux = [c for c in calls[1:] if c != calls[0]]
        super()._cmd("MYAUX " + (",".join(aux) or "NONE"))   # always said: NONE clears one a past session left (real TNC, 12-16)
        self._aux_set = bool(aux)

    def _apply_calls(self):
        with self.lock:
            want, self._want_calls = self._want_calls, None
        if not want or want == self.calls:
            return
        try:
            self._send_calls(want)
        except VaraRefused:
            with self.lock:
                self._want_calls = want
            return
        with self.lock:
            self.calls = want
            self.st["calls"] = list(want)
        if self.st.get("digi"):
            self._digi(True)
        self._emit("status", self.state())

    def _open(self) -> bool:
        if self.tnc is not None and not self.tnc.listening():
            self.tnc.ensure()
            with self.lock:
                self.st["error"] = self.tnc.error or "ARDOP is starting…"
            return False
        try:
            c = socket.create_connection((self.host, self.ports[0]), timeout=3)
            d = socket.create_connection((self.host, self.ports[1]), timeout=3)
        except OSError as e:
            with self.lock:
                self.st["error"] = f"ARDOP is not running ({type(e).__name__})"
            return False
        c.settimeout(None)
        d.settimeout(None)
        self.cmd_sock, self.data_sock = c, _Framed(d)
        self._cmd_buf = b""
        self._rx = bytearray()
        self._aux_set = False
        with self.lock:
            self.st.update(link="up", error=None, soundcard_ok=True)
        for line in ("INITIALIZE", "LISTEN FALSE", "PROTOCOLMODE ARQ"):
            self._cmd(line)
        self._send_calls(self.calls)
        self._cmd(f"ARQBW {self.abw if self.kind == 'hf' else 2400}MAX")
        if self.kind == "fm":
            self._cmd(f"FMBANDWIDTH {self.fm_width.upper()}")
            self._cmd("DIGIPEATER NONE")
        # The drive level: the one saved in Modem setup or set by a level test; else the TNC's own (copied from the
        # ARDOP setup in Winlink Express the first time, or DRIVE), which it reports back.
        self._cmd(f"DRIVELEVEL {self.drive}" if self.drive is not None else "DRIVELEVEL")
        with self.lock:
            self.st["drive"] = self.drive
            self.st.setdefault("leveltest", [])
        for line in (f"ARQTIMEOUT {ARQ_TIMEOUT_S}", "CWID TRUE", "MONITOR TRUE", "SNREPORT TRUE", "SPEEDREPORT TRUE",
                     "CODEC TRUE", "VERSION"):
            self._cmd(line)
        if self.listening:
            r = self._allowed("listen")
            if r if isinstance(r, bool) else bool(r[0]):
                self._cmd("LISTEN TRUE")
                self._digi(True)
            else:
                with self.lock:
                    self.listening = self.st["listening"] = False
        self._emit("status", self.state())
        return True

    def stop(self):
        try:                                         # never leave the TNC answering calls behind us
            if self.cmd_sock is not None:
                self._cmd("LISTEN FALSE")
                if self.kind == "fm":
                    self._cmd("DIGIPEATER NONE")
        except Exception:  # noqa: BLE001
            pass
        super().stop()
        if self.tnc is not None:
            self.tnc.stop()

    # ----- the TNC -> us -----
    def _on_data(self, chunk: bytes):
        self._rx += chunk
        while len(self._rx) >= 2:
            n = int.from_bytes(self._rx[:2], "big")
            if len(self._rx) < 2 + n:
                return
            frame = bytes(self._rx[2:2 + n])
            del self._rx[:2 + n]
            tag, body = frame[:3], frame[3:]
            if tag == b"ARQ":
                super()._on_data(body)
            elif tag == b"IDF":
                self._id_heard(body.decode("ascii", "replace"))
            elif tag not in TAGS and frame:          # a TNC that sends no tag: the link's data as it is
                super()._on_data(frame)

    def _id_heard(self, text: str):
        """An ID frame heard ("ID:W9XYZ-7 [grid]:"): another station's announcement. Our own (the TNC echoes what it
        sent) is not a station heard."""
        t = text.upper()
        m = ID_RE.search(t.split("ID:", 1)[1] if "ID:" in t else t)
        if not m or any(m.group(1) == c.upper() for c in [self.mycall] + list(self.calls)):
            return
        Vara._status(self, f"CQFRAME {m.group(1)}")

    def _status(self, line: str):
        w = line.split()
        k = w[0].upper()
        up = [x.upper() for x in w]
        if len(w) > 2 and up[1] == "NOW":            # "LISTEN NOW TRUE": the answer to a setting
            with self.lock:
                self.st["last_reply"] = "OK"
            return
        if k == "DRIVELEVEL" and len(w) >= 3 and up[1] == "AUTO" and w[2].isdigit():   # the level test set it
            with self.lock:
                self.drive = self.st["drive"] = max(0, min(100, int(w[2])))
                self.st["leveltest"] = (self.st.get("leveltest") or [])[-19:] + [
                    {"at": time.time(), "text": f"Drive level set to {self.drive} by the test"}]
            self._emit("drive", {"level": self.drive})
            return
        if k == "DRIVELEVEL" and len(w) == 2 and w[1].isdigit():   # the answer to our question at the start
            with self.lock:
                self.st["drive"] = int(w[1])
            self._emit("status", self.state())
            return
        if k == "FMLEVELTEST":                               # progress and results, in the TNC's own words
            with self.lock:
                self.st["leveltest"] = (self.st.get("leveltest") or [])[-19:] + [
                    {"at": time.time(), "text": line[len(w[0]):].strip()}]
            self._emit("leveltest", {})
            return
        if k == "CONNECTED" and len(w) >= 2:
            peer = up[1]
            via = [x for x in up[up.index("VIA") + 1:] if not x.isdigit()] if "VIA" in up else []
            bw = next((x for x in up[2:] if x.isdigit()), "")
            with self.lock:
                out = self.st["session"] == "connecting"
                local = self.calls[0] if out else (self._target or self.calls[0])
            src, dst = (local, peer) if out else (peer, local)
            super()._status(f"CONNECTED {src} {dst}" + (" via " + " ".join(via) if via else "") + (" " + bw if bw else ""))
        elif k == "TARGET" and len(w) > 1:
            self._target = next((c for c in self.calls if c.upper() == up[1]), up[1])
        elif k == "DISCONNECTED":
            self._target = None
            if self.st["session"] != "idle":
                super()._status("DISCONNECTED")
        elif k in ("PTT", "BUSY") and len(w) > 1:
            if k == "BUSY":
                on = up[1] == "TRUE"
                if not on:
                    self._busy_since = None
                elif getattr(self, "_busy_since", None) is None:
                    self._busy_since = time.monotonic()
            super()._status(f"{k} {'ON' if up[1] == 'TRUE' else 'OFF'}")
        elif k in ("BUFFER", "PENDING", "CANCELPENDING"):
            super()._status(line)
        elif k == "SN" and len(w) > 1:
            super()._status(f"SN {w[1].rstrip('dDbB')}")
        elif k == "SPEED":                           # a bit/s figure after TX / RX, if a TNC ever gives one. ARDOP_Win
            # 1.9.2 does not (seen on the air 2026-12-17): "SPEED 4/N/2400 TX BURST 16QAM OFDM | 74 B PAYLOAD | RATE
            # 648/1620 | LDPC 2/2", where RATE is the LDPC block's information bits / coded bits, not a speed. So an
            # ARDOP link has no modem bit rate; a file's speed is the one the station measures.
            nums = {up[i - 1]: int(x) for i, x in enumerate(up) if x.isdigit() and i and up[i - 1] in ("TX", "RX")}
            if nums:
                with self.lock:
                    self.st["bitrate"] = dict(self.st["bitrate"], at=self.clock(),
                                              **{d.lower(): v for d, v in nums.items()})
        elif k == "BW" and len(w) > 1 and w[1].isdigit():
            with self.lock:
                self.st["bw"] = int(w[1])
        elif k == "NEWSTATE" and len(w) > 1:
            with self.lock:
                self.st["tnc_state"] = up[1]
                calling = self.st["session"] == "connecting"
                if calling and up[1] != "DISC":
                    self._call_iss = True
                gone = calling and up[1] == "DISC" and self._call_iss
            if gone:                                 # the call went out and nobody answered
                self._ended("no answer")
        elif k in ("REJECTEDBW", "REJECTEDBUSY"):
            if self.st["session"] == "connecting":
                self._ended("the other station refused the call: " + ("it is busy" if k.endswith("BUSY") else "bandwidth"))
        elif k == "STATUS":
            text = " ".join(up[1:])
            if "CONNECT TO" in text and "FAIL" in text:
                if self.st["session"] == "connecting":
                    self._ended("no answer")
            elif text.startswith("FM SESSION"):
                with self.lock:
                    self.st["fm_session"] = "wide" if "WIDE" in text else "narrow"
        elif k == "ABORT" and len(w) == 1:               # the echo of our ABORT. After a real call DISCONNECTED came
            if self.st["session"] == "connecting" and self.st.get("tnc_state") in (None, "DISC"):   # first; with the
                self._ended("no answer")             # TNC already idle (the call never went out) the echo is all there is
        elif k == "FAULT":
            text = " ".join(w[1:])
            low = text.lower()
            with self.lock:
                self.st["last_reply"] = "WRONG"
                if "sound card" in low or "codec" in low:
                    self.st["soundcard_ok"] = False
                    self.st["error"] = ("ARDOP has no sound card: open the ARDOP window on the station PC → Settings → "
                                        "Virtual TNC Setup, and choose this radio's sound card")
            self._emit("wrong", {"command": self.st["last_cmd"], "fault": text[:160]})
            if self.st["session"] == "connecting" and ("CALL" in text.upper() or "NOT IDLE" in text.upper()):
                self._ended("the modem refused the call: " + text[:80].lower())   # "FAULT BURSTCALL MODEM IS NOT IDLE":
                #                                    nothing went out, so no link will come: free the call to be tried again
        elif k == "CODEC" and len(w) > 1:
            with self.lock:
                self.st["soundcard_ok"] = up[1] == "TRUE"
                if up[1] != "TRUE":
                    self.st["error"] = ("ARDOP has no sound card: open the ARDOP window on the station PC → Settings → "
                                        "Virtual TNC Setup, and choose this radio's sound card")
        elif k == "VERSION" and len(w) > 1:
            with self.lock:
                self.st["version"] = w[1][:40]
                self.st["tnc_caps"] = [x.split("=")[0] for x in up[2:] if x.endswith("=1")]
        elif k == "PINGACK" and len(w) >= 3:
            self._emit("pingack", {"sn": w[1], "quality": w[2]})
        # anything else (the TNC's own answers and diagnostics) is in raw.log
