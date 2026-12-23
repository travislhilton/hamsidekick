"""VARA on the station: keyboard chat and file transfer over VARA HF / FM, through the VARA modems on this PC
(station/vara.py speaks to each one).

Owner 2026-11-15: "How can we add chat and file transfer over VARA FM and VARA HF to this tool?", then "build both".
Owner 2026-11-16: "the operator may want to run multiple VARA HF or VARA FM servers depending on their radio
configuration ... one VARA FM for Winlink and a separate radio/VARA FM server for VARA chat and file transfer", and
"we need to support taking turns on the same VARA FM (or VARA HF) service/radio or also support them running as
separate radios/services. We may have multiple VARA sessions".

* ONE MODEM PER DATA RADIO: each radio whose card role is "winlink" (capture never shares its sound card) can have one
  VARA modem: VARA HF or VARA FM at its own TCP ports (a second copy of VARA in its own folder, its own sound card).
  Each modem is used for one of:
    chat     chat & files, this station only: it never steps aside for Winlink Express (Express uses another modem)
    shared   chat & files and Winlink Express TAKE TURNS: while Express is open and no chat is under way, this station
             lets go (station/vara.py); it reconnects when Express closes. "Hand to Winlink Express" lets go at once.
    winlink  Winlink Express only: this station never connects to it (listed so the plan is complete)
  Every modem runs on its own: several chat sessions at once, each with its own log and received files.
* TRANSMITTING (Part 97): every transmission a modem can make for us passes its tx_allowed():
    - its radio's own Transmit switch (Radios... -> Transmit, station/ptt.py),
    - the operator at the dashboard (keyboard or mouse in the last few minutes, as Einstein's Send mode),
    - the license class's data privileges and the band plan at that radio's frequency (station/bandplan.py).
  Listening (VARA answers calls by itself) is switched off the moment any of those fails. No beacon, no automatic
  relay, no auto-reply: a CQ or a connect is the operator's click. Never encrypted (97.113).
* RECEIVED FILES go to the modem's inbox and are only ever offered as downloads (never opened or run here).
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from . import bandplan

USES = ("chat", "shared", "winlink")
MODEM = {"radio": None, "kind": "hf", "host": "127.0.0.1", "cmd_port": 8300, "data_port": 8301, "bw": None,
         "use": "shared", "enabled": False, "handed_off": False, "fm_width": "narrow", "ssid": None, "call": None, "drive": None, "gateway": False, "tnc_from": None,
         "modem": "vara", "digi": False, "digi_call": None}
# A radio can have TWO modems that listen together (owner 2026-12-16: "allow VARA and ARDOP to listen together on one
# radio from the start"): its VARA modem is kept under the radio's own id, as before; its ARDOP modem (station/ardop.py)
# under the radio's id + ARDOP_SEP. Everything keyed "by radio" in the modem list (settings, the dashboard's panels,
# the folders) is keyed by that modem id; Modem.rid stays the radio (its Transmit switch, frequency, Einstein).
ARDOP_SEP = "__ardop"
LEFT_GRACE_S = 20      # a link is dropped this long after transmitting stopped being allowed on it
GATEWAY_CLEAR_S = 15               # a gateway-frequency modem announces only after this long with nothing on the air


def radio_of(mid: str) -> str:
    mid = str(mid or "")
    return mid[:-len(ARDOP_SEP)] if mid.endswith(ARDOP_SEP) else mid


def is_ardop(mid: str) -> bool:
    return str(mid or "").endswith(ARDOP_SEP)


PORTS = (8300, 8310, 8320, 8330, 8340, 8350)       # suggested pairs: cmd, cmd + 1
CHECK_S = 5
FAST_S = 0.1                       # the turn timer (contend.py)


VARA_SCAN_S = 60.0            # how long the scan of VARA copies on this PC (vara_copies) is kept
ADHOC_SUFFIX = ".hsadhoc"     # a HAM Sidekick ad hoc channels file (adhoc.export), sent over VARA (owner 2026-11-16)


def _adhoc_summary(p: Path) -> dict | None:
    """What a received ad hoc channels file holds, for its Install button: {from, channels, voice, data} or None."""
    from . import adhoc
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
        rows, rep = adhoc.import_([], obj)
    except (OSError, ValueError):
        return None
    return {"from": str(obj.get("from") or "")[:12] or None, "channels": len(rows),
            "voice": sum(r["kind"] == "voice" for r in rows), "data": sum(r["kind"] == "data" for r in rows),
            "skipped": len(rep["skipped"])}


def _vara_inis(roots=None):
    """(folder, .ini text) for every copy of VARA installed on this PC: folders named VARA* under C:\\ and Program Files."""
    if roots is None:
        import os
        if os.name != "nt":
            return
        roots = [Path("C:/")] + [Path(os.environ[k]) for k in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(k)]
    for root in roots:
        try:
            dirs = [d for d in Path(root).iterdir() if d.is_dir() and d.name.upper().startswith("VARA")]
        except OSError:
            continue
        for d in sorted(dirs):
            for ini in sorted(d.glob("*.ini")):
                try:
                    yield d, ini.read_text(encoding="latin-1")
                except OSError:
                    continue


def _ini(text: str, key: str) -> str:
    m = re.search(rf"^\s*{re.escape(key)}\s*=\s*(.*?)\s*$", text, re.M | re.I)
    return m.group(1) if m else ""


def vara_copies(roots=None) -> dict[int, str]:
    """Every copy of VARA installed on this PC and the command port it is set to: {cmd_port: folder}. A copy is a folder
    named VARA* (C:\\VARA, C:\\VARA FM, C:\\VARA FM 2 ...) holding VARA's .ini with "TCP Command Port=" (VARA Setup ->
    TCP port; the data port is that + 1). Owner 2026-11-17: a second VARA FM on 8310 beside Winlink Express's VARA FM on
    8300 - the suggestion offered 8300 again, and "not answering" could not say which copy was meant."""
    out: dict[int, str] = {}
    for d, text in _vara_inis(roots):
        port = _ini(text, "TCP Command Port")
        if port.isdigit():
            out.setdefault(int(port), str(d))
    return out


def vara_ptt_clashes(roots=None, born=None) -> dict[int, str]:
    """{cmd_port: warning} for copies of VARA that key the radio through ANOTHER copy's PTT device: two copies with the
    same RA-Board device (VARA's PTT through a Digirig Lite / AIOC / CM108 sound card's own pin) but different sound
    cards. The copy then sends its tones into its own radio and keys the other one: nothing goes out on its frequency,
    and the other radio puts a silent carrier on ITS frequency. Owner 2026-11-18: VARA FM 2 on a second Digirig kept
    the first Digirig's RA-Board after the folder was copied; announcements were never heard."""
    seen = []
    for d, text in _vara_inis(roots):
        port, ra = _ini(text, "TCP Command Port"), _ini(text, "RA-Board Device Path").lower()
        if port.isdigit() and ra:
            try:                                  # Windows: when the folder was made (a copy is the newer one)
                made = born(d) if born else d.stat().st_ctime
            except OSError:
                made = 0.0
            seen.append({"port": int(port), "name": d.name, "ra": ra, "born": made,
                         "card": (_ini(text, "Input Device Name"), _ini(text, "Output Device Name"))})
    out: dict[int, str] = {}
    for ra in {x["ra"] for x in seen}:
        same = [x for x in seen if x["ra"] == ra]
        count: dict[tuple, int] = {}
        for x in same:
            count[x["card"]] = count.get(x["card"], 0) + 1
        if len(count) < 2:
            continue
        top = max(count.values())                 # the card most of them use; on a tie, the oldest folder's
        right = next(c for c in count if count[c] == top) if list(count.values()).count(top) == 1 else \
            min(same, key=lambda x: x["born"])["card"]
        owner = next(x["name"] for x in sorted(same, key=lambda x: x["born"]) if x["card"] == right)
        for x in same:
            if x["card"] != right:
                out[x["port"]] = (
                    f"{x['name']} keys the radio of {owner}: both copies of VARA have the same RA-Board (PTT) device "
                    f"but different sound cards. If {x['name']} keys by RA-Board: in {x['name']}, Settings → PTT → "
                    f"RA-Board, choose the device of its own sound card ({x['card'][1] or x['card'][0]}), then close "
                    f"and reopen {x['name']}")
    return out


class Modem:
    """One radio's VARA modem, or its ARDOP modem (`self.vara` is then station/ardop.py's Ardop)."""

    def __init__(self, link: "Link", mid: str):
        self.link, self.mid, self.rid = link, mid, radio_of(mid)
        self.ardop = is_ardop(mid)
        self.name = "ARDOP" if self.ardop else "VARA"
        self.tnc = None
        self.vara = None
        from .varachan import Channel
        self.chan = Channel(self, clock=link.clock)
        self.last_event = None
        self.lock = threading.Lock()
        self.left_at = None                       # since when the link up now may no longer transmit (_link_check)
        self.cover_peer = None                    # the station linked to the operator's call that Einstein answers (cover)
        self.air_at = link.clock()                # the last time this modem heard or sent anything (clear_ok)

    @property
    def st(self):
        return self.link.st

    def cfg(self) -> dict:
        return self.link.modem_cfg(self.mid)

    def siblings(self) -> list["Modem"]:
        """The other modem on this radio (VARA beside ARDOP), when it has been made."""
        return [m for k, m in list(self.link.modems.items()) if m is not self and m.rid == self.rid]

    def air_taken(self) -> str | None:
        """The radio's other modem has the frequency now (a link up, a call going out, its transmitter on): this one
        starts nothing until it is done. One radio, one transmission at a time."""
        for m in self.siblings():
            v = m.vara
            if not v:
                continue
            try:
                s = v.state()
            except Exception:  # noqa: BLE001
                continue
            if s.get("session") in ("connected", "connecting", "pending") or s.get("ptt"):
                who = f" with {s['peer']}" if s.get("peer") else ""
                return f"this radio's {m.name} modem has the frequency{who}: {self.name} waits until it is done"
        return None

    def air_busy(self) -> bool:
        """The frequency as this radio hears it now, for taking turns (contend.py): this modem hears a signal, or
        either of the radio's modems is transmitting or has a link up or a call going out. The other modem's BUSY
        counts only when that modem is ARDOP: measured 2026-12-17, VARA FM reports about 1.45 s of BUSY every few
        seconds on an open squelch with nobody sending (an ARDOP modem that paused for it waited 13 s, once 68 s,
        for a turn of a few slots), while ARDOP's detector flagged every ARDOP frame and VARA call burst within
        half a second."""
        ms, states = [self, *self.siblings()], {}
        for m in ms:
            try:
                s = m.vara.state() if m.vara else None
            except Exception:  # noqa: BLE001
                s = None
            if s and s.get("link") == "up":
                states[m] = s
        # with an ARDOP modem up on the radio, its detector is the one that counts for both modems: it flags VARA
        # and ARDOP signals alike within half a second and has no false alarms, and the gap contend.py waits for
        # (10 s of silence) would never come on VARA FM's own BUSY
        ardop_up = any(getattr(m, "ardop", False) for m in states)
        for m, s in states.items():
            if s.get("ptt") or s.get("session") != "idle":
                return True
            if s.get("busy") and (getattr(m, "ardop", False) or (m is self and not ardop_up)):
                return True
        return False

    def call(self) -> str:
        """The call this modem's VARA uses: the one typed for it (with its SSID, as in Winlink Express), else the
        station's callsign (owner 2026-11-17: W9XYZ-8 on one station, W9XYZ-7 on another, "specify it like I do for
        Winlink", and "keep the SSID configuration separate for Winlink and VARA chat": never taken from the Winlink
        account; the station's own callsign stays W9XYZ). An SSID saved alone (the first form) still counts."""
        me = str(getattr(self.st, "me", "") or "").upper().strip()
        c = self.cfg()
        if c.get("call"):
            return c["call"]
        return f"{me.split('-')[0]}-{c['ssid']}" if me and c.get("ssid") else me

    def dir(self) -> Path:
        c = self.cfg()
        base = Path(self.st.data) / "vara"
        if self.ardop:
            return base / "radios" / self.rid / "ardop"
        return base if c.get("legacy_dir") else base / "radios" / self.rid

    # ----- transmit permission -----
    def einstein(self):
        return getattr(self.st, "einstein", None)

    def tx_allowed(self, purpose: str | None = None) -> tuple[bool, str]:
        """Every transmission: the operator at a dashboard (local or remote: 97.213), or, for Einstein's own call
        only, automatic control as a data station (97.221; station/einstein.py). purpose: None / "operator", "listen",
        "ptt", "cq:<call>", "data:<our call on the link>"."""
        if purpose in (None, "operator") or str(purpose).startswith("cq:"):
            if self.gateway() and str(purpose).startswith("cq:") and not self.clear_ok():
                return False, (f"this frequency is shared with a gateway: an announcement waits until it has been "
                               f"clear for {GATEWAY_CLEAR_S} s")
            v = self.vara                                # starting something (a call, an announcement), not a link
            try:                                         # already ours: wait for the radio's other modem
                idle = not v or v.state().get("session") == "idle"
            except Exception:  # noqa: BLE001
                idle = True
            taken = self.air_taken() if idle else None
            if taken:
                return False, taken
        ok, why = self.operator_ok()
        if ok:
            return True, ""
        e = self.einstein()
        if purpose and purpose != "operator" and e is not None:
            try:
                ec = e.call(self.rid)
                if e.active(self.rid):
                    rules = e.rules(self.rid)
                    covered = bool(self.cover_peer) and purpose == f"data:{self.call().upper()}"
                    if (purpose in ("listen", "ptt") and self.cfg_calls_einstein_only() or purpose == f"data:{ec}"
                            or covered):
                        if rules["answer"][0]:
                            return True, ""
                        return False, rules["answer"][1]
                    if purpose == f"cq:{ec}":
                        return rules["announce"] if not rules["announce"][0] else (True, "")
            except Exception:  # noqa: BLE001 - Einstein never widens permission by failing
                pass
        return False, why

    def cfg_calls_einstein_only(self) -> bool:
        """VARA answers only Einstein's call now (the operator's is off the modem)."""
        v, e = self.vara, self.einstein()
        if not v or e is None:
            return False
        try:
            calls = v.state().get("calls") or []
        except Exception:  # noqa: BLE001
            return False
        mine = {e.call(self.rid).upper()} | ({self.call().upper()} if self.covers() else set())
        return bool(calls) and all(str(c).upper() in mine for c in calls)

    def covers(self) -> bool:
        """Off unless the operator ticks it (owner 2026-11-30: "Since W9XYZ-14 is doing the Einstein answering when
        away I don't think W9XYZ-7 should"): Einstein answers at its own call; the operator's call is the operator's.
        When ticked: Einstein answers the operator's own call too while the operator is away (owner 2026-11-28: a field
        station with no internet calls the EOC station by the call it knows and gets its Einstein). The same automatic
        control as its own call (97.221): data only, and only where the frequency allows it."""
        e = self.einstein()
        try:
            if self.gateway():                       # the operator's call is never on a gateway-frequency modem
                return False
            return bool(e is not None and e.rcfg(self.rid).get("cover", False) and e.answering(self.rid)
                        and e.rules(self.rid)["answer"][0])
        except Exception:  # noqa: BLE001 - Einstein never widens permission by failing
            return False

    def cover_begin(self, local, peer, inbound: bool) -> bool:
        """A link just came up: is it one Einstein covers? Decided once, here, and kept until the link closes, so a
        link never changes hands when the operator comes back or steps away in the middle of it."""
        self.cover_peer = None
        try:
            if (inbound and peer and local and str(local).upper() == self.call().upper() and self.covers()
                    and not self.operator_ok()[0]):
                self.cover_peer = str(peer).upper()
        except Exception:  # noqa: BLE001
            self.cover_peer = None
        return bool(self.cover_peer)

    def einstein_local(self, local) -> bool:
        """This link is Einstein's to answer: at its own call, or at the operator's call while it covers."""
        e = self.einstein()
        try:
            loc = str(local or "").upper()
            return bool(loc and e is not None and (loc == e.call(self.rid).upper()
                                                   or (self.cover_peer and loc == self.call().upper())))
        except Exception:  # noqa: BLE001
            return False

    def gateway(self) -> bool:
        """Gateway frequency (Modem setup; owner 2026-12-16): this radio's frequency is shared with a gateway (a Winlink
        RMS on the same radio, say). The modem is Einstein's alone: it answers only Einstein's call, never the
        operator's, starts no call, and its announcements (keep-alive, the answer to "Who's here?") wait for the
        frequency to have been clear for GATEWAY_CLEAR_S."""
        c = self.cfg()
        return bool(c.get("gateway") or c.get("answer_only"))        # answer_only: its first name, for a day

    def clear_ok(self) -> bool:
        """Nothing heard and nothing sent on this modem for GATEWAY_CLEAR_S: a gateway's session has pauses of a few
        seconds between bursts, and on the gateway's own radio we hear only the far station's half of it."""
        v = self.vara
        try:
            s = v.state() if v else {}
        except Exception:  # noqa: BLE001
            return False
        now = self.link.clock()
        if not v or s.get("link") != "up":
            self._heard_since_up = False
            return False
        if not getattr(self, "_heard_since_up", False):      # the modem just came up (on a gateway PC 2026-12-16 the
            self._heard_since_up = True                      # first announcement went 8 s after the start): it has
            self.air_at = now                                # listened for no time yet
        if s.get("busy") or s.get("ptt") or s.get("session") != "idle":
            return False
        return now - self.air_at >= GATEWAY_CLEAR_S

    def operator_ok(self) -> tuple[bool, str]:
        ok, why = self.base_ok()
        if not ok:
            return ok, why
        if self.gateway():
            return False, ("this modem shares its frequency with a gateway: only Einstein uses it, at its own call "
                           "(Modem setup → Gateway frequency)")
        return self.operator_here()

    def operator_here(self) -> tuple[bool, str]:
        """The operator is at a dashboard and the radio may transmit (gateway frequency or not)."""
        ok, why = self.base_ok()
        if not ok:
            return ok, why
        agent = getattr(self.st, "agent", None)
        sender = getattr(agent, "sender", None)
        if not (sender and sender.present()):
            return False, f"you are not at the dashboard ({self.name} transmits only with you here)"
        return True, ""

    def base_ok(self) -> tuple[bool, str]:
        """What every transmission needs, the operator present or not: a data radio, its Transmit switch, a license
        class with data privileges at its frequency."""
        r = (getattr(self.st, "radios", {}) or {}).get(self.rid)
        if not r or r.get("role") != "winlink":
            return False, f"the {self.name} radio is not a data (Winlink) radio"
        if r.get("stopped"):
            return False, "this radio is stopped (press Start on its card)"
        if self.cfg().get("use") == "winlink":
            return False, "this modem is for Winlink Express only"
        ok, why = self.st.ptt.allowed(self.rid)
        if not ok:
            return False, why
        agent = getattr(self.st, "agent", None)
        cls = ((getattr(agent, "cfg", None) or {}).get("license_class") or "").lower() or None
        if not cls:
            return False, "set your license class (Settings → Einstein & AI)"
        f = r.get("freq_mhz")
        if not f:
            return False, "set the radio's frequency so its privileges can be checked"
        chk = bandplan.check(f, "VARA", cls)
        if chk["ok"] is not True:
            return False, chk["why"] or "no data privileges there"
        return True, ""

    # ----- the modem client -----
    def stopped(self) -> bool:
        """The operator stopped this radio (Station.set_stopped): its VARA modem is let go until Start."""
        return bool(((getattr(self.st, "radios", {}) or {}).get(self.rid) or {}).get("stopped"))

    def runs(self) -> bool:
        c = self.cfg()
        return bool(c["enabled"] and not c["handed_off"] and c["use"] != "winlink" and not self.stopped())

    def halt(self):
        """The radio was stopped: drop any link at once, answer no more calls, and let go of VARA."""
        v = self.vara
        if v:
            try:
                s = v.state()
                if s.get("link") == "up":
                    if s.get("session") != "idle":
                        v.abort("radio stopped")
                    v.listen(False)
            except Exception:  # noqa: BLE001 - a stop always takes effect
                pass
        self.cover_peer = None
        self.restart()                            # not running now: closes the connection to VARA

    def restart(self):
        with self.lock:
            old, self.vara = self.vara, None
        if old:
            try:
                old.stop()
            except Exception:  # noqa: BLE001
                pass
        c = self.cfg()
        if not self.runs():
            if self.tnc is not None:                     # switched off, stopped or handed over: our ARDOP copy closes
                self.tnc.stop()
            self.link._publish("status", self.mid)
            return
        shared = c["use"] == "shared" and not self.gateway()   # beside a gateway its ARDOP always runs: no turns
        kw = dict(data_dir=self.st.data, log_dir=self.dir(), mycall=self.call(), kind=c["kind"],
                  host=c["host"], cmd_port=c["cmd_port"], data_port=c["data_port"], tx_allowed=self.tx_allowed,
                  bw=c["bw"] if c["kind"] == "hf" else None, on_event=self._event,
                  aux_calls=self._einstein_calls(), caps=self._caps, here=self.chan.here_list)
        if self.ardop:
            mk = self.link.ardop_factory
            if mk is None:
                from .ardop import Ardop as mk
            if c["host"] in ("127.0.0.1", "localhost") and self.link.own_tnc:
                from .ardop import Tnc              # the station's own copy of ARDOP_Win, in its own folder
                folder = Path(self.st.data) / "ardop" / f"{re.sub(r'[^A-Za-z0-9_-]', '_', self.rid)}-{c['kind']}"
                if self.tnc is None or (self.tnc.folder, self.tnc.kind, self.tnc.port) != (folder, c["kind"], c["cmd_port"]):
                    if self.tnc is not None:
                        self.tnc.stop()
                    frm = c.get("tnc_from")              # e.g. a gateway program's folder with a working setup
                    from .ardop import express_folders
                    self.tnc = Tnc(folder, c["kind"], c["cmd_port"],
                                   sources=(lambda frm=frm: ([Path(frm)] if frm else []) + express_folders()))
            kw.update(fm_width=c["fm_width"], digi=bool(c.get("digi")), tnc=self.tnc, drive=c.get("drive"),
                      winlink_open=(lambda: self.link._express_ardop(c["kind"])) if shared else (lambda: False))
        else:
            mk = self.link.factory
            if mk is None:
                from .vara import Vara as mk
            kw.update(winlink_open=(lambda: self.link._express()) if shared else (lambda: False))
        try:
            v = mk(**kw)
        except ValueError as e:
            self.last_event = {"name": "error", "error": str(e)}
            self.link._publish("error", self.mid)
            return
        try:                                  # told of a link before its handshake is written: whether Einstein
            v.on_link = self.cover_begin      # covers it is decided by the time the handshake asks to transmit
        except Exception:  # noqa: BLE001
            pass
        with self.lock:
            self.vara = v
        v.start()

    def _einstein_calls(self) -> list[str]:
        e = self.einstein()
        try:
            return [e.call(self.rid)] if e is not None and e.answering(self.rid) else []
        except Exception:  # noqa: BLE001
            return []

    def digi_call(self) -> str | None:
        """The call other stations name to be relayed through this modem, when it relays (docs/VARA.md +DIGI)."""
        c = self.cfg()
        if not c.get("digi") or c.get("kind") != "fm" or self.gateway():
            return None
        return (self.call() if c.get("modem") == "ardop" else c.get("digi_call")) or None

    def _caps(self, local: str) -> str:
        dg = self.digi_call()
        return self._caps0(local) + (f" +DIGI={dg.upper()}" if dg else "")

    def _caps0(self, local: str) -> str:
        from .vara import CAPS
        e = self.einstein()
        if e is None:
            return CAPS
        try:
            if self.einstein_local(local):
                cover = str(local).upper() != e.call(self.rid).upper()
                nonce = e.on_connected(self.rid, (self.vara.state().get("peer") or "") if self.vara else "", cover=cover)
                also = " +COVERS" if not cover and self.covers() else ""   # at its own call: "I answer my operator's too"
                return e.handshake_caps(self.rid) + (" +COVER" if cover else "") + also + f" +NONCE={nonce}"
            extra = e.parent_caps(self.rid)
            return CAPS + (" " + extra if extra else "")
        except Exception:  # noqa: BLE001
            return CAPS

    def einstein_sync(self):
        """The calls VARA answers, and listening, follow who may answer now: the operator's call while the operator
        is at a dashboard, Einstein's while it is on and online (and its frequency allows automatic control)."""
        v, e = self.vara, self.einstein()
        if not v or e is None:
            return
        try:
            s = v.state()
            if s.get("link") != "up":
                return
            me = self.call()
            op_ok, _ = self.operator_ok()
            ein = e.answering(self.rid)
            want = ([me] if op_ok or not ein or self.covers() else []) + ([e.call(self.rid)] if ein else [])
            if want != (s.get("calls") or []):
                v.set_calls(want)
            if ein and not s.get("listening") and s.get("session") == "idle":
                v.listen(True)
            elif not ein and not op_ok and s.get("listening") and s.get("session") == "idle":
                v.listen(False)
        except Exception as ex:  # noqa: BLE001
            self.last_event = {"name": "einstein", "error": str(ex)[:160]}

    def stop(self):
        with self.lock:
            v, self.vara = self.vara, None
        if v:
            try:
                v.stop()
            except Exception:  # noqa: BLE001
                pass
        if self.tnc is not None:
            self.tnc.stop()

    def check(self) -> str | None:
        """Listening stops the moment transmitting is no longer allowed (the operator left, the switch went off)."""
        v = self.vara
        if not v:
            return None
        try:
            s = v.state()
        except Exception:  # noqa: BLE001
            return None
        try:
            self.einstein_sync()
            s = v.state()
        except Exception:  # noqa: BLE001
            pass
        self._link_check(v, s)
        if not s.get("listening"):
            return None
        ok, why = self.tx_allowed("listen")
        if ok:
            return None
        try:
            v.listen(False)
        except Exception:  # noqa: BLE001
            pass
        self.last_event = {"name": "listen_off", "why": why}
        self.link._publish("listen_off", self.mid)
        return why

    def _link_check(self, v, s: dict) -> None:
        """A link that is up when transmitting stops being allowed (the control operator left, the Transmit switch
        went off, the radio was stopped) is dropped after LEFT_GRACE_S: the modem would otherwise go on sending
        what it holds, and answering the other station's bursts, for as long as that station kept the link.
        Einstein's own links and the ones it covers are allowed by their own rule and stay."""
        try:
            loc = str(s.get("local") or "").upper()
            if s.get("session") != "connected" or not loc:
                self.left_at = None
                return
            if self.tx_allowed(f"data:{loc}")[0]:
                self.left_at = None
                return
            now = self.link.clock()
            if self.left_at is None:
                self.left_at = now
            elif now - self.left_at >= LEFT_GRACE_S:
                self.left_at = None
                v.abort("transmitting is no longer allowed")
        except Exception:  # noqa: BLE001 - a check never breaks the modem
            pass

    def _event(self, name: str, data: dict):
        if name == "drive" and self.ardop:                   # the level test set the drive level: keep it (no restart)
            with self.link.lock:
                d = self.link._load()
                if self.mid in d["modems"]:
                    d["modems"][self.mid]["drive"] = int(data["level"])
                    self.link._save(d)
        if name in ("busy", "ptt", "connected", "disconnected", "cq_heard", "abort", "link"):
            self.air_at = self.link.clock()                  # something on the air, or the modem just came up
            for m in self.siblings():                        # the radio's other modem takes turns on the same air
                try:
                    m.chan._air()
                except Exception:  # noqa: BLE001
                    pass
        try:
            self.chan.on_event(name, data)                   # the channel's roster and threads (varachan.py)
        except Exception:  # noqa: BLE001 - the channel never breaks the link
            pass
        if name in ("chat", "chat_sent", "file_received", "file_sent", "file_failed", "file_rejected", "connected",
                    "disconnected", "abort", "watchdog", "cq_heard", "handshake"):
            self.last_event = {"name": name, **{k: v for k, v in (data or {}).items()
                                                if isinstance(v, (str, int, float, bool, type(None)))}}
        self.link._publish(name, self.mid)

    # ----- the view -----
    def view(self, transcript: bool = True) -> dict:
        c = self.cfg()
        v = self.vara
        r = (getattr(self.st, "radios", {}) or {}).get(self.rid) or {}
        ok, why = self.tx_allowed() if c["enabled"] and c["use"] != "winlink" else (False, "")
        s = None
        if v:
            try:
                s = v.state()
            except Exception:  # noqa: BLE001
                s = None
        out = {"radio": self.mid, "radio_id": self.rid, "modem": "ardop" if self.ardop else "vara",
               "name": r.get("name") or self.rid, "freq_mhz": r.get("freq_mhz"), "cfg": c,
               "call": self.call(), "tx_ok": ok, "tx_why": why, "state": s, "last": self.last_event, "status": self._status(c, s),
               "warn": self.link._for_view("clashes", self.link.ptt_clashes, self.link._clashes_at, VARA_SCAN_S,
                                            self.link._clashes).get(c["cmd_port"])
               if not self.ardop and c["host"] in ("127.0.0.1", "localhost") else None}
        if self.ardop:
            try:
                from .ardop import setup_folders
                out["tnc_sources"] = setup_folders(c["kind"])
            except Exception:  # noqa: BLE001
                out["tnc_sources"] = []
        if self.ardop and s and s.get("busy_for"):
            out["warn"] = (f"ARDOP has heard the frequency busy for {s['busy_for'] // 60} min without a break, and "
                           "nothing is sent while it is busy. If nobody is transmitting, check the radio's volume "
                           "and squelch; after 5 min this station restarts ARDOP to learn the receiver's static again")
        out["gateway"] = self.gateway()
        if self.ardop and c["enabled"] and c["use"] == "chat":   # two copies answering one call would both transmit
            try:
                wl = self.link._for_view("wl-call", self.link.winlink_call, self.link._wl_call[0], 60, self.link._wl_call[1])
                if wl and wl.upper() == self.call().upper():
                    out["warn"] = (f"Same call as Winlink Express ({wl}): when Express has its own ARDOP session open, "
                                   "both copies answer a call to it at once. Give this modem its own call (an SSID, "
                                   f"{wl.split('-')[0]}-7), or choose Shared with Winlink Express so they take turns")
            except Exception:  # noqa: BLE001
                pass
        try:                                  # the radio card names who is on the channel (owner 2026-11-18)
            out["on_channel"] = self.chan.summary() if self.runs() else None
        except Exception:  # noqa: BLE001
            out["on_channel"] = None
        if transcript:
            try:
                out["channel"] = self.chan.view() if self.runs() else None
            except Exception:  # noqa: BLE001
                out["channel"] = None
            out["transcript"] = self.transcript()
            out["inbox"] = self.inbox()
        return out

    def _status(self, c: dict, s: dict | None) -> dict:
        """One word and a sentence for the modem's state, the same on the radio card and in the window."""
        if c["use"] == "winlink":
            return {"key": "winlink", "text": "Winlink Express only: this station never connects to it"}
        if not c["enabled"]:
            return {"key": "off", "text": "Off"}
        if self.stopped():
            return {"key": "off", "text": "Stopped: this radio is stopped (press Start on its card)"}
        if c["handed_off"]:
            return {"key": "express", "text": "Handed to Winlink Express (Take back when you are done)"}
        if not s:
            return {"key": "off", "text": "Starting…"}
        if s.get("link") != "up":
            if self.ardop:
                if c["use"] == "shared" and self.link._express_ardop(c["kind"]):
                    return {"key": "express", "text": "Winlink Express's turn: its own ARDOP session is open (chat "
                                                      "carries on here when that window closes)"}
                why = (self.tnc.error if self.tnc is not None else None) or s.get("error") or "ARDOP is starting…"
                return {"key": "down", "text": why}
            if c["use"] == "shared" and self.link._for_view("express", self.link._express, self.link._express_at, 3,
                                                            self.link._express_val):
                return {"key": "express", "text": "Winlink Express's turn: it is open (this station takes VARA "
                                                  "back when it closes)"}
            return {"key": "down", "text": self.link.down_text(c)}
        if self.ardop and s.get("soundcard_ok") is False and s.get("error"):
            return {"key": "down", "text": s["error"]}
        if s.get("session") == "connected":
            return {"key": "connected", "text": f"Connected to {s.get('peer')}"}
        if s.get("session") == "connecting":
            return {"key": "connecting", "text": f"Calling {s.get('peer')}…"}
        ao = ""
        if self.gateway():
            e = self.einstein()
            try:
                on = bool(e is not None and e.answering(self.rid))
            except Exception:  # noqa: BLE001
                on = False
            ao = (" (gateway frequency: Einstein only)" if on else
                  " (gateway frequency: Einstein is off or may not answer here, so this modem sends nothing)")
        return {"key": "listening" if s.get("listening") else "ready",
                "text": ("Listening for calls" if s.get("listening") else "Ready (not listening)") + ao}

    def transcript(self, n: int = 200) -> list[dict]:
        """The last n lines of this modem's log (the two newest months). A month's file is read and taken apart
        again only when it changed: every view did both for some 300 KB (measured 2026-12-18 on a slowed station
        PC, where it was a large part of a 1.3 to 2.5 s view)."""
        kept = self.__dict__.setdefault("_log_cache", {})
        out, live = [], set()
        for p in sorted(self.dir().glob("*.jsonl"))[-2:]:
            try:
                st = p.stat()
                key = (str(p), st.st_mtime_ns, st.st_size)
                live.add(key[0])
                c = kept.get(key[0])
                if c is None or c[0] != key:
                    rows = []
                    for line in p.read_text(encoding="utf-8").splitlines():
                        try:
                            rows.append(json.loads(line))
                        except ValueError:
                            pass
                    c = kept[key[0]] = (key, rows[-n:])
                out += c[1]
            except OSError:
                pass
        for k in set(kept) - live:
            kept.pop(k, None)
        return [dict(r) if isinstance(r, dict) else r for r in out[-n:]]   # a caller's changes are its own

    def inbox(self) -> list[dict]:
        """The files received, newest first. The folder is listed once (the listing carries each file's size and
        time: before, every file was asked for them four times), and what a received pack / nets / ad hoc channels
        file holds is worked out once per file, not on every view (a pack can be 2 MB)."""
        import os
        d = self.dir() / "inbox"
        try:
            with os.scandir(d) as it:
                rows = []
                for e in it:
                    try:
                        if e.is_file():
                            st = e.stat()
                            rows.append((e.name, st.st_size, st.st_mtime, st.st_mtime_ns))
                    except OSError:
                        pass
        except OSError:
            return []
        rows.sort(key=lambda r: -r[2])
        kept = self.__dict__.setdefault("_inbox_cache", {})
        out, live = [], set()
        for name, size, at, at_ns in rows[:100]:
            f = {"name": name, "bytes": size, "at": at}
            low, key = name.lower(), (name, at_ns, size)
            what = None                               # another operator's reserved ad hoc channels: offered to Install
            if low.endswith(ADHOC_SUFFIX) and size < 200_000:
                what = "adhoc"
            if low.endswith(".hspack") and size < 2_000_000:              # another station's pack: Review
                what = "pack"
            if low.endswith(".hsnets") and size < 500_000:                # another station's nets: Add
                what = "nets"
            if what:
                live.add(key)
                if key not in kept:
                    if what == "adhoc":
                        kept[key] = _adhoc_summary(d / name)
                    elif what == "pack":
                        from . import stationpack
                        kept[key] = stationpack.summary(d / name)
                    else:
                        from . import netshare
                        kept[key] = netshare.summary(d / name)
                f[what] = json.loads(json.dumps(kept[key]))                # a caller's changes are its own
            out.append(f)
        for k in set(kept) - live:
            kept.pop(k, None)
        return out

    # ----- the operator's actions -----
    def _v(self):
        c = self.cfg()
        if c["use"] == "winlink":
            raise ValueError("this modem is for Winlink Express only: choose Chat & files or Shared to use it here")
        if not c["enabled"]:
            raise ValueError(f"switch this {self.name} modem on first")
        if self.stopped():
            raise ValueError("this radio is stopped: press Start on its card first")
        if c["handed_off"]:
            raise ValueError(f"this {self.name} modem is with Winlink Express: take it back first")
        if not self.vara:
            raise ValueError(f"{self.name} is not running")
        return self.vara

    def act(self, what: str, body: dict):
        from .vara import VaraRefused
        try:
            if what == "connect":
                self._v().connect(str(body.get("call") or "").upper().strip(), body.get("via") or ())
            elif what == "disconnect":
                self._v().disconnect()
            elif what == "abort":
                try:
                    self.chan.stopped()                      # before the link drops: its queue must not call again
                except Exception:  # noqa: BLE001 - the abort itself always goes ahead
                    pass
                self._v().abort("operator")
            elif what == "stoprx":                           # stop a file (or a link test) that is arriving
                self._v().cancel_receive()
            elif what == "listen":
                self._v().listen(bool(body.get("on")))
            elif what == "cq":
                self._v().cq(body.get("via") or ())
            elif what == "leveltest":                        # ARDOP FM's own level test with one station
                if not self.ardop:
                    raise ValueError("the level test is ARDOP FM's (VARA FM sets its level in VARA itself)")
                self._v().level_test(str(body.get("call") or ""))
            elif what == "chat":
                self._v().send_chat(str(body.get("text") or ""))
            elif what == "file":
                import base64
                try:
                    data = base64.b64decode(str(body.get("data") or ""), validate=True)
                except ValueError:
                    raise ValueError("the file did not arrive whole: try again") from None
                self._v().send_file(name=str(body.get("name") or "file"), data=data)
            elif what in ("join", "leave", "announce", "csend", "retry", "cancel", "closelink", "channel", "linktest"):
                c = self.chan                         # the channel (varachan.py)
                if what == "join":
                    c.join()
                elif what == "leave":
                    c.leave()
                elif what == "announce":                  # "Who's here?": the others answer with theirs
                    c.announce(ask=True)
                elif what == "csend":
                    data = None
                    if body.get("data") is not None:
                        import base64
                        try:
                            data = base64.b64decode(str(body["data"]), validate=True)
                        except ValueError:
                            raise ValueError("the file did not arrive whole: try again") from None
                    c.send(body.get("to"), text=body.get("text"), name=body.get("name"), data=data, re=body.get("re"))
                elif what == "linktest":
                    c.test(body.get("to"), body.get("seconds"))
                elif what == "retry":
                    c.retry(str(body.get("id") or ""))
                elif what == "cancel":
                    c.cancel(str(body.get("id") or ""))
                elif what == "closelink":
                    c.close_link()
                else:
                    c.settings(body)
                self.link._publish("channel", self.mid)
            elif what == "adhoc":                    # my reserved ad hoc channels to the station I am connected to
                from .server import _plans
                rows = _plans(self.link.st).adhoc()
                if not rows:
                    raise ValueError("no reserved ad hoc channels to send: reserve some in Band plan → Ad hoc first")
                data, _, _ = _plans(self.link.st).adhoc_export()
                call = re.sub(r"[^A-Z0-9-]", "", (json.loads(data).get("from") or "station").upper())[:12] or "STATION"
                self._v().send_file(name=f"{call}-ad-hoc-channels{ADHOC_SUFFIX}", data=data)
            elif what == "handoff":                  # a shared modem: Winlink Express's turn now
                if self.cfg()["use"] != "shared":
                    raise ValueError("only a modem shared with Winlink Express is handed over")
                self.link._update(self.mid, handed_off=True)
                self.restart()
            elif what == "takeback":
                if not self.ardop and self.link._express():
                    raise ValueError("Winlink Express is still open: close it first")
                self.link._update(self.mid, handed_off=False)
                self.restart()
            else:
                raise ValueError("unknown modem action")
        except VaraRefused as e:
            raise ValueError(str(e)) from None


class Link:
    """Every VARA modem on this station (station.vara)."""

    def __init__(self, st, factory=None, clock=time.time):
        self.st = st
        self.factory = factory            # (**kwargs) -> a Vara-like object; None = station.vara.Vara
        self.ardop_factory = factory      # ... and for an ARDOP modem; None = station.ardop.Ardop
        self.own_tnc = factory is None    # start the station's own copy of ARDOP_Win (never under a test's fake)
        self._xardop: dict = {}           # kind -> (when asked, Winlink Express's own ARDOP of that kind is open)
        self._wl_call = (-1e9, None)
        self.clock = clock
        self.lock = threading.RLock()
        self.modems: dict[str, Modem] = {}
        self.stop_ev = threading.Event()
        self._checker = None
        self._express_at, self._express_val = 0.0, False
        self.scan_copies = vara_copies                   # tests swap in their own
        self._copies_at, self._copies = -1e9, {}
        self.scan_clashes = vara_ptt_clashes
        self._clashes_at, self._clashes = -1e9, {}

    # ----- settings (data/vara.json: {"modems": {radio id: modem}}) -----
    RECHECK_S = 0.5                       # how often vara.json's time and size are asked for (see _text)

    def _path(self) -> Path:
        return Path(self.st.data) / "vara.json"

    def _text(self) -> str:
        """vara.json as text, read again only when the file changed, and the file looked at no more than once in
        RECHECK_S. Measured 2026-12-18: one dashboard view read the file 87 times with one modem and nobody on the
        list, and on a PC where opening a file is slow (a virus scanner looks at each open) `/api/vara` took 4 to
        30 s. Asking the file's time and size opens nothing, but it is still a call into Windows, and Python lets
        another thread run during every such call: with the radio's thread working, each of a view's 220 looks cost
        the view a turn (220 looks: 13 ms alone, 3.7 s beside one busy thread, measured on a station PC), so a view
        took 1.3 to 2.5 s on a slowed PC and much longer while a transmission was transcribed. The station's own
        saves are seen at once (_save empties this); a file changed by hand is seen within RECHECK_S."""
        c = getattr(self, "_text_cache", None)
        now = time.monotonic()
        if c is not None and now - c[2] < self.RECHECK_S:
            return c[1]
        p = self._path()
        try:
            st = p.stat()
            key = (str(p), st.st_mtime_ns, st.st_size)
        except OSError:
            self._text_cache = (None, "", now)           # no file: that too is asked no more often
            return ""
        if c is None or c[0] != key:
            try:
                c = (key, p.read_text(encoding="utf-8"), now)
            except OSError:
                return ""
        self._text_cache = (c[0], c[1], now)
        return c[1]

    def _load(self) -> dict:
        try:
            d = json.loads(self._text())                 # parsed each time: callers change what they are given
        except ValueError:
            d = {}
        if "modems" not in d:                        # before 2026-11-16: one modem, handed over by hand (= shared)
            mods = {}
            if d.get("radio"):
                mods[d["radio"]] = MODEM | {k: d[k] for k in MODEM if k in d} | {"use": "shared", "legacy_dir": True}
            d = {"modems": mods}
        return d

    def _save(self, d: dict):
        self._path().parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path().with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(self._path())
        self._text_cache = None                          # two saves inside one clock tick: never the older text

    def modem_cfg(self, rid: str) -> dict:
        c = MODEM | (self._load()["modems"].get(rid) or {}) | {"radio": rid}
        if is_ardop(rid):
            c["modem"] = "ardop"
            if c["cmd_port"] == MODEM["cmd_port"]:          # never VARA's: an ARDOP modem not yet saved
                c["cmd_port"], c["data_port"] = 8525, 8526
            if (self._load()["modems"].get(rid) or {}).get("use") is None:
                c["use"] = "chat"
        return c

    def _express_ardop(self, kind: str) -> bool:
        """Winlink Express has its own ARDOP session window open for this kind (asked at most every 10 s)."""
        now = time.monotonic()
        at, val = self._xardop.get(kind, (-1e9, False))
        if now - at > 10:
            try:
                from .ardop import express_tnc_open
                ours = [str(m.tnc.folder) for m in list(self.modems.values()) if m.tnc is not None]
                val = bool(express_tnc_open(kind, ours))
            except Exception:  # noqa: BLE001
                val = False
            self._xardop[kind] = (now, val)
        return val

    def winlink_call(self) -> str | None:
        """The callsign Winlink Express is set to (its active account), kept a minute."""
        now = time.monotonic()
        if now - self._wl_call[0] > 60:
            call = None
            try:
                from .winlink import active_callsign, find_installs
                for inst in find_installs():
                    call = active_callsign(inst)
                    if call:
                        break
            except Exception:  # noqa: BLE001
                call = None
            self._wl_call = (now, call)
        return self._wl_call[1]

    def _update(self, rid: str, **kw):
        with self.lock:
            d = self._load()
            d["modems"][rid] = self.modem_cfg(rid) | kw
            self._save(d)

    def data_radios(self) -> list[dict]:
        return [{"id": rid, "name": r.get("name") or rid} for rid, r in (getattr(self.st, "radios", {}) or {}).items()
                if r.get("role") == "winlink"]

    winlink_radios = data_radios

    def modem(self, rid: str | None) -> Modem:
        mods = self._load()["modems"]
        if not rid:
            if len(mods) == 1:
                rid = next(iter(mods))
            else:
                raise ValueError("say which radio's VARA modem")
        if rid not in mods and radio_of(rid) not in {r["id"] for r in self.data_radios()}:
            raise ValueError("no modem on that radio")
        with self.lock:
            if rid not in self.modems:
                self.modems[rid] = Modem(self, rid)
            return self.modems[rid]

    def any_enabled(self) -> bool:
        return any(m.get("enabled") for m in self._load()["modems"].values())

    def copies(self) -> dict[int, str]:
        """vara_copies(), kept VARA_SCAN_S."""
        now = time.monotonic()
        if now - self._copies_at > VARA_SCAN_S:
            try:
                self._copies = dict(self.scan_copies() or {})
            except Exception:  # noqa: BLE001
                self._copies = {}
            self._copies_at = now
        return self._copies

    def ptt_clashes(self) -> dict[int, str]:
        """vara_ptt_clashes(), kept VARA_SCAN_S."""
        now = time.monotonic()
        if now - self._clashes_at > VARA_SCAN_S:
            try:
                self._clashes = dict(self.scan_clashes() or {})
            except Exception:  # noqa: BLE001
                self._clashes = {}
            self._clashes_at = now
        return self._clashes

    def down_text(self, c: dict) -> str:
        """Why a modem's VARA is not answering, naming the copy of VARA set to its port when there is one."""
        port = c["cmd_port"]
        head = f"VARA is not answering on {c['host']}:{port}"
        if c["host"] not in ("127.0.0.1", "localhost"):
            return f"{head}: is VARA open on that PC, set to TCP port {port}?"
        copies = self.copies()
        if not copies:
            return f"{head}: is that copy of VARA open? Another program (Winlink Express?) may be using it"
        if port in copies:
            return (f"{head}: is {copies[port]} open? After changing VARA's TCP port, close VARA and open it again. "
                    "Only one program at a time can use a copy of VARA")
        have = ", ".join(f"{Path(f).name} {p}" for p, f in sorted(copies.items()))
        return (f"{head}: no copy of VARA on this PC is set to {port} ({have}). In the copy for this radio: "
                f"VARA Setup → TCP port {port}, then close and reopen VARA")

    def suggest_ports(self, ardop: bool = False, quick: bool = False) -> tuple[int, int]:
        used = {m.get("cmd_port") for m in self._load()["modems"].values()} | \
               {m.get("data_port") for m in self._load()["modems"].values()}
        if ardop:                             # clear of Winlink Express's own ARDOP (8515-8518)
            from .ardop import PORTS as APORTS
            return next(((p, p + 1) for p in APORTS if p not in used and p + 1 not in used), (8595, 8596))
        cp = self._for_view("copies", self.copies, self._copies_at, VARA_SCAN_S, self._copies) if quick else self.copies()
        for p in cp:                          # another copy of VARA on this PC (Winlink Express's 8300) is not free
            used |= {p, p + 1}
        for p in PORTS:
            if p not in used and p + 1 not in used:
                return p, p + 1
        return 8400, 8401

    def settings(self, body: dict) -> dict:
        """One modem's settings: {radio, kind, host, cmd_port, data_port, bw, use, enabled} or {radio, remove}."""
        data = {r["id"] for r in self.data_radios()}
        rid = body.get("radio")
        if not rid:
            if len(data) != 1:
                raise ValueError("choose the data radio this modem is connected to")
            rid = next(iter(data))
        if body.get("modem") == "ardop" and not is_ardop(rid):     # {radio: the radio, modem: "ardop"}: its ARDOP modem
            rid = rid + ARDOP_SEP
        ardop = is_ardop(rid)
        mods = self._load()["modems"]
        if radio_of(rid) not in data and not (body.get("remove") and rid in mods):
            raise ValueError("A radio modem runs only on a data radio: Radios… → the radio → Role: Winlink / data")
        if body.get("remove"):
            self.modem(rid).stop()
            with self.lock:
                d = self._load()
                d["modems"].pop(rid, None)
                self._save(d)
                self.modems.pop(rid, None)
            self._publish("removed", rid)
            return self.view()
        new = rid not in mods
        c = self.modem_cfg(rid)
        gateway_set, reseed = None, False
        if new and "cmd_port" not in body:
            c["cmd_port"], c["data_port"] = self.suggest_ports(ardop)
        if new and ardop and "use" not in body:              # the same call as Winlink Express: take turns with it
            wl = self.winlink_call()
            typed = re.sub(r"\s+", "", str(body.get("call") or "")).upper()
            c["use"] = "shared" if wl and wl.upper() == (typed or self.modem(rid).call().upper()) else "chat"
        if "kind" in body:
            if body["kind"] not in ("hf", "fm"):
                raise ValueError("ARDOP HF or ARDOP FM" if ardop else "VARA HF or VARA FM")
            c["kind"] = body["kind"]
        if "drive" in body and ardop:                        # ARDOP's sound level to the radio, 0-100 (0.5 dB a step)
            try:
                v = int(body["drive"])
            except (TypeError, ValueError):
                raise ValueError("the drive level is a number from 0 to 100") from None
            if not 0 <= v <= 100:
                raise ValueError("the drive level is a number from 0 to 100")
            c["drive"] = v
        if "gateway" in body or "answer_only" in body:       # a frequency shared with a gateway: Einstein only
            c["gateway"] = bool(body.get("gateway", body.get("answer_only")))
            c.pop("answer_only", None)
            gateway_set = c["gateway"]
        if "tnc_from" in body and ardop:                     # the folder our ARDOP copy takes its settings from
            v = str(body["tnc_from"] or "").strip() or None
            if v and not (Path(v) / "ARDOP_Win.exe").is_file():
                raise ValueError(f"there is no ARDOP_Win.exe in {v}")
            if v != c.get("tnc_from"):
                c["tnc_from"] = v
                reseed = True
        if "digi_call" in body and not ardop:                # VARA FM: the Digipeater call set in VARA's own setup
            from .vara import CALL_RE
            v = re.sub(r"\s+", "", str(body["digi_call"] or "")).upper()
            if v and not CALL_RE.match(v):
                raise ValueError(f"{v} is not a callsign (the Digipeater call in VARA FM's setup, like W9XYZ-4)")
            c["digi_call"] = v or None
            if not v:
                c["digi"] = False
        if "digi" in body:
            # ARDOP FM: relay other stations' links while here (the station switches it on in its own TNC).
            # VARA FM relays by itself when a Digipeater call is set in VARA's setup: here the box only says so to
            # other stations (+DIGI in the handshake), so they can route through it (station/routes.py).
            if ardop:
                c["digi"] = bool(body["digi"])
            else:
                if body["digi"] and not c.get("digi_call"):
                    raise ValueError("type this VARA FM's Digipeater call first (VARA FM → Settings → VARA Setup → "
                                     "Digipeater): the station cannot switch VARA's digipeater on itself")
                c["digi"] = bool(body["digi"]) and c.get("kind") == "fm"
        if "use" in body:
            if body["use"] not in USES:
                raise ValueError("a modem is for chat & files, shared with Winlink Express, or Winlink Express")
            if ardop and body["use"] == "winlink":
                raise ValueError("this is the station's own copy of ARDOP: Winlink Express starts its own. Choose "
                                 "Chat & files, or Shared with Winlink Express (they take turns)")
            c["use"] = body["use"]
            if c["use"] != "shared":
                c["handed_off"] = False
        for k in ("cmd_port", "data_port"):
            if k in body:
                try:
                    v = int(body[k])
                except (TypeError, ValueError):
                    raise ValueError("a port is a number, 1024 to 65535") from None
                if not 1024 <= v <= 65535:
                    raise ValueError("a port is 1024 to 65535")
                c[k] = v
        if "cmd_port" in body and "data_port" not in body:
            c["data_port"] = c["cmd_port"] + 1               # VARA's data port is always the next one
        if c["cmd_port"] == c["data_port"]:
            raise ValueError("the command and data ports differ (VARA uses two: e.g. 8300 and 8301)")
        if "host" in body:
            h = str(body["host"] or "").strip()
            if not re.fullmatch(r"[\w.-]{1,100}", h):
                raise ValueError("the VARA host is a name or address")
            c["host"] = h
        if "bw" in body:
            if ardop:
                from .ardop import HF_BW
                if body["bw"] not in (None, "") + HF_BW:
                    raise ValueError("ARDOP bandwidth is 500, 1000, 2000 or 2400 Hz")
            elif body["bw"] not in (None, "", 500, 2300, 2750):
                raise ValueError("VARA HF bandwidth is 500, 2300 or 2750 Hz")
            c["bw"] = body["bw"] or None
        if ardop and c["kind"] == "hf" and c["bw"] not in (None, 500, 1000, 2000, 2400):
            c["bw"] = None                                   # a VARA bandwidth left from a copied form
        if "fm_width" in body:                               # VARA FM narrow / wide, as set in VARA FM itself
            if body["fm_width"] not in ("narrow", "wide"):
                raise ValueError("VARA FM is narrow or wide")
            c["fm_width"] = body["fm_width"]
        if "ssid" in body:                                   # the station's callsign + this SSID (the first form)
            v = body["ssid"]
            try:
                v = int(v) if v not in (None, "", 0, "0") else None
            except (TypeError, ValueError):
                raise ValueError("an SSID is 1 to 15") from None
            if v is not None and not 1 <= v <= 15:
                raise ValueError("an SSID is 1 to 15")
            c["ssid"], c["call"] = v, None
        if "call" in body:                                   # typed whole, as in Winlink Express: W9XYZ-8
            from .vara import CALL_RE
            v = re.sub(r"\s+", "", str(body["call"] or "")).upper()
            if v and not CALL_RE.match(v):
                raise ValueError(f"{v} is not a callsign VARA takes (3-7 letters and digits, then -1 to -15 if you "
                                 "use an SSID: W9XYZ-8)")
            me = str(getattr(self.st, "me", "") or "").upper().strip()
            c["call"], c["ssid"] = (v if v and v != me else None), None
        if "enabled" in body:
            c["enabled"] = bool(body["enabled"])
        for orid, o in mods.items():                         # two modems never share a port on one host
            if orid != rid and o.get("host", "127.0.0.1") == c["host"] and \
                    {o.get("cmd_port"), o.get("data_port")} & {c["cmd_port"], c["data_port"]}:
                name = next((r["name"] for r in self.data_radios() if r["id"] == radio_of(orid)), orid)
                sp = self.suggest_ports(ardop)
                raise ValueError(f"ports {c['cmd_port']}/{c['data_port']} are already {name}'s "
                                 f"{'ARDOP' if is_ardop(orid) else 'VARA'} modem: each modem needs its own "
                                 f"(try {sp[0]}/{sp[1]})")
        with self.lock:
            d = self._load()
            d["modems"][rid] = {k: c[k] for k in list(MODEM) + (["legacy_dir"] if c.get("legacy_dir") else [])
                                if k != "radio"} | {"radio": rid}
            self._save(d)
        m = self.modem(rid)
        if reseed and m.tnc is not None:                     # other settings to copy: our copy's own are dropped, and
            m.tnc.stop()                                     # the next start takes the new folder's
            m.tnc.forget_settings()
            m.tnc = None
        if gateway_set:                                      # beside a gateway: a slower keep-alive unless one was chosen
            try:
                from .varachan import EVERY, GATEWAY_EVERY
                if m.chan.load().get("every_min") == EVERY["fm" if c["kind"] != "hf" else "hf"]:
                    m.chan.settings({"every_min": GATEWAY_EVERY})
            except Exception:  # noqa: BLE001
                pass
        m.restart()
        self._ensure_checker()
        return self.view()

    # ----- running -----
    def restart(self):
        """Start every modem that is switched on (the station's start)."""
        for rid in list(self._load()["modems"]):
            if radio_of(rid) in {r["id"] for r in self.data_radios()}:
                self.modem(rid).restart()
        self._ensure_checker()

    def stop(self):
        self.stop_ev.set()
        for m in list(self.modems.values()):
            m.stop()

    def radio_stopped(self, rid: str, stopped: bool):
        """Station.set_stopped: the radio's modem drops its link and lets go of VARA; Start connects again."""
        for mid in [k for k in self._load()["modems"] if radio_of(k) == rid]:     # its VARA modem and its ARDOP modem
            m = self.modem(mid)
            if stopped:
                m.halt()
            else:
                m.restart()
                self._ensure_checker()
            self._publish("status", mid)

    def _ensure_checker(self):
        if self._checker and self._checker.is_alive():
            return
        self._checker = threading.Thread(target=self._check_loop, daemon=True, name="vara-check")
        self._checker.start()
        threading.Thread(target=self._fast_loop, daemon=True, name="vara-turns").start()

    def _check_loop(self):
        while not self.stop_ev.wait(CHECK_S):
            self.check()

    def _fast_loop(self):
        """Slots on a shared frequency are a second or two (contend.py): a channel whose count is up, or whose
        frequency just cleared, is looked at now and not at the next check."""
        while not self.stop_ev.wait(FAST_S):
            for rid, m in list(self.modems.items()):
                try:
                    if m.chan.fast_due():
                        m.chan.tick()
                        if m.chan.dirty:
                            m.chan.dirty = False
                            self._publish("channel", rid)
                except Exception:  # noqa: BLE001
                    pass

    def check(self) -> dict:
        out = {rid: m.check() for rid, m in list(self.modems.items())}
        for rid, m in list(self.modems.items()):         # the channel's keep-alives and queue (varachan.py)
            try:
                m.chan.dirty = False
                m.chan.tick()
                if m.chan.dirty:
                    self._publish("channel", rid)
            except Exception:  # noqa: BLE001
                pass
        return out

    def _later(self, name: str, look):
        """Run look() on a thread of its own, one at a time per name."""
        busy = self.__dict__.setdefault("_later_busy", set())
        with self.lock:
            if name in busy:
                return
            busy.add(name)

        def run():
            try:
                look()
            except Exception:  # noqa: BLE001
                pass
            finally:
                with self.lock:
                    busy.discard(name)
        threading.Thread(target=run, daemon=True, name=f"vara-look-{name}").start()

    def _for_view(self, name: str, look, looked_at: float, keep_s: float, last):
        """What a VIEW shows of something that costs a look outside the station (is Winlink Express open, which
        copies of VARA are on this PC, Express's callsign): each look starts a Windows program or searches the disk,
        and one of them took 0.75 s of a 1.05 s view on a slowed station PC (measured 2026-12-18 with
        /api/pc/view-cost). A view shows what was last found and asks for a fresh look behind it; it waits only
        the first time, when nothing has been found yet. What the station DOES (taking turns with Winlink Express)
        still looks for itself and waits, as before."""
        if looked_at <= 0 or time.monotonic() - looked_at <= keep_s:
            return look()                            # never looked, or still fresh (look() answers from what it kept)
        self._later(name, look)
        return last

    def _express(self) -> bool:
        now = time.monotonic()                       # asked by every modem every few seconds: once is enough
        if now - self._express_at > 3:
            try:
                from .winlink import express_running
                self._express_val = bool(express_running())
            except Exception:  # noqa: BLE001
                self._express_val = False
            self._express_at = now
        return self._express_val

    def _publish(self, name: str, rid: str | None = None):
        try:
            m = self.modems.get(rid) if rid else None
            # st.bus.publish: until 2026-12-16 this said st.publish (no such thing on the station), and the error was
            # swallowed below, so no live VARA event (a chat, a file, a link) ever reached an open dashboard
            self.st.bus.publish("vara", {"event": name, "radio": rid, "modem": m.view(transcript=False) if m else None})
        except Exception:  # noqa: BLE001
            pass

    # ----- the view -----
    def view(self, transcript: bool = True) -> dict:
        mods = self._load()["modems"]
        data = self.data_radios()
        out = [self.modem(rid).view(transcript) for rid in mods if radio_of(rid) in {r["id"] for r in data}]
        return {"modems": out, "radios": [r | {"modem": r["id"] in mods, "ardop": r["id"] + ARDOP_SEP in mods}
                                          for r in data],
                "express_running": self._for_view("express", self._express, self._express_at, 3, self._express_val),
                "suggest_ports": list(self.suggest_ports(quick=True)),
                "suggest_ardop_ports": list(self.suggest_ports(True)), "ardop_sep": ARDOP_SEP,
                "mycall": str(getattr(self.st, "me", "") or "").upper().split("-")[0]}

    def inbox_file(self, name: str) -> Path | None:
        if not re.fullmatch(r"[\w .@()+,=-]{1,200}", name or "") or name.startswith("."):
            return None
        for rid in self._load()["modems"]:
            p = self.modem(rid).dir() / "inbox" / name
            if p.is_file():
                return p
        p = Path(self.st.data) / "vara" / "inbox" / name
        return p if p.is_file() else None

    def open_received(self, name: str, how: str = "folder", local: bool = False, run=None) -> dict:
        """Open a received file, or show it in its folder, on the station PC's own screen (owner 2026-11-18: "the user
        needs to be able to open the file using the link provided and also the folder where the file was stored").
        Only for a browser on the station PC itself: from a phone or another PC the link downloads the file instead.
        A file came over the air from someone else: a program file (kept with a ".blocked" ending) is never opened."""
        import os
        import subprocess
        import sys
        from .vara import BLOCKED
        if not local:
            raise ValueError("this opens on the station PC's own screen: use it in the browser on the station PC "
                             "(from here, click the file's name to download it)")
        p = self.inbox_file(str(name or ""))
        if not p:
            raise ValueError("that file is no longer in the received-files folder")
        if how == "file":
            if p.suffix.lower() == ".blocked" or p.suffix.lower() in BLOCKED:
                raise ValueError("this is a program file: it is kept but never opened from here")
            cmd = ("startfile", str(p)) if os.name == "nt" else (("open" if sys.platform == "darwin" else "xdg-open"), str(p))
        else:
            cmd = ("explorer", "/select,", str(p)) if os.name == "nt" else \
                (("open", "-R", str(p)) if sys.platform == "darwin" else ("xdg-open", str(p.parent)))
        if run is None:
            def run(c):
                if c[0] == "startfile":
                    os.startfile(c[1])  # noqa: S606 - the operator pressed Open on a file that is not a program
                else:
                    subprocess.Popen(list(c))  # noqa: S603
        try:
            run(cmd)
        except OSError as e:
            raise ValueError(f"could not open it: {e}") from None
        return {"ok": True, "path": str(p), "folder": str(p.parent)}

    def act(self, what: str, body: dict) -> dict:
        self.modem(body.get("radio")).act(what, body)
        return self.view()
