"""The VARA channel: who is on the frequency, and chat / files with any of them (owner 2026-11-16: "when a station
connects it should announce itself ... keep alive ... greyed out if the keep alive isn't received ... select a
connected session and do the chat or file send with that station ... connect to multiple stations at once on the same
VARA session ... preset buttons with short messages").

What VARA can and cannot do decides the design:

* VARA (HF and FM) is a point-to-point ARQ modem: ONE link at a time per copy of VARA. Being linked to several
  stations at once is impossible on one modem (VarAC has the same limit). So the channel works like a group chat on
  top of short links: a message to K7ABC is queued, the station links to K7ABC when the frequency is clear, sends what
  is waiting (both ways: the other side sends what it has for us on the same link), and lets the link go after a
  short quiet spell. Messages to several stations go out one link after another. "Keep the link open" holds one link
  for a back-and-forth.
* The only frame VARA sends without a link is the CQ frame (CQFRAME: the callsign, nothing else). Joining the channel
  sends one ("announce"), and one more every `every_min` minutes while you stay (the keep-alive). Every CQ frame heard,
  and every link with a station, marks it "here"; a station not heard for one interval and a grace is "quiet" (grey),
  after three intervals "gone" (moved under Earlier). Leaving cannot be announced (no frame says it): it shows as quiet.
* Part 97: nothing here transmits without the operator at the station and the radio's transmit switch on
  (Modem.tx_allowed, checked again by Vara before every frame): announcements, keep-alives, listening and queued
  messages pause the moment you leave and resume when you are back. Queued messages go only because you pressed
  Send. Keep-alives are at least 5 minutes apart.

* Who is here? (owner 2026-12-06: "we need the ability for a station that connects to ask who else is on the
  frequency"). A newcomer would otherwise learn of the others only from their next keep-alive, up to 15 minutes
  later. Nothing can carry a question without a link (a CQ frame is a call and nothing else), so the question is in
  the timing: an announcement from a station that was not "here" (new, or back after going quiet), or one that comes
  less than ASK_GAP_S after that station's previous announcement (keep-alives are at least 5 minutes apart, so a
  quicker one is a question), is answered by every station on the channel with its own announcement. Each answers in
  its own slot (by its call) after ANSWER_FIRST_S, waits while the frequency is busy, gives up after ANSWER_GIVEUP_S,
  and does not answer when it announced after the question anyway; several questions at once get one answer. The
  asker's "Who's here?" (and joining) sends its announcement, and a second one ASK_SECOND_S later when the first alone
  would not read as a question. Answers follow the transmit rules of every announcement: the operator's call only
  with the operator at a dashboard, the assistant's own call only where its announcements are allowed (97.221).

State (roster, threads, settings) is kept in the modem's folder as channel.json.
"""
from __future__ import annotations

import json
import re
import threading
import time
import uuid
from pathlib import Path

from . import contend, routes

EVERY = {"fm": 10, "hf": 15}       # minutes between keep-alives
MIN_EVERY, MAX_EVERY = 5, 60
GATEWAY_EVERY = 15                 # the keep-alive a modem starts with on a frequency shared with a gateway
GRACE_S = 180                      # a keep-alive may be late by this much before the station greys out
LINGER_S = {"fm": 20, "hf": 40}    # a link we opened closes after this long with nothing to send
# A close the modem does not finish: on the air 2026-12-17 an ARDOP FM link through a digipeater closed at the far end
# 12 s after DISCONNECT, but the confirmation never came back through the relay, and our TNC held the link (and the
# frequency, for every waiting message) until its own 120 s timeout. After this long, per station in the path, the
# link is dropped with ABORT.
CLOSE_S = 20
# A link that came up at our end only: on the air 2026-12-17 a call through a digipeater was reported CONNECTED here,
# the far TNC never got its confirmation and gave up after 113 s, and ours held the dead link (and the frequency)
# for 300 s. A link we opened on which nothing at all has come from the other station, with our own first bytes
# still unsent, is dropped after this long per station in the path. (A working link passes the handshake in 5 to
# 20 s; a station with no handshake still takes our bytes, so its buffer empties.)
DEAD_S = 45
# A link that is up at both ends and still passes nothing: on the air 2026-12-17 a link through a digipeater shook
# hands, then every data burst from our end reached the digipeater undecodable (64QAM at 10 dB); it repeated
# stand-ins, the far station got nothing, and neither TNC gave up: 187 bytes sat in our buffer for six minutes with
# the frequency held. A link we opened whose buffer has not gone down for this long, per station in the path, with
# nothing arriving either, is dropped with ABORT and the messages count a try.
STUCK_S = {"fm": 60, "hf": 180}
ORPHAN_S = 90                      # a link found already up when the station started (it restarted under the link, so
                                   # neither end remembers opening it): let go after this long with nothing moving
MIN_QUIET_S = 5                    # with others waiting, a link is let go after this long with nothing moving
CONNECT_TIMEOUT_S = 150
TRIES = 3
BACKOFF_S = 30
ASK_GAP_S = 4 * 60                 # an announcement this soon after the same station's last one is "who is here?"
ASK_SECOND_S = {"fm": 6, "hf": 10}  # the asker's second frame, when its first alone would not be a question
ANSWER_FIRST_S = {"fm": 15, "hf": 25}   # answers start after the asker's second frame
ANSWER_SLOT_S = {"fm": 6, "hf": 10}     # one CQ frame and a gap
ANSWER_SLOTS = 8
ANSWER_GIVEUP_S = 180              # a frequency busy this long: the question has been overtaken
ANSWER_AGAIN_S = 120               # the same station asking again this soon is not answered twice
KEEP = 300                         # messages kept per station
# Owner 2026-11-30: "we don't need Quick message for how copy or S/N. They are automated now" (each station tells the
# other how it receives it on every link, and the list shows it). The defaults that asked and answered are taken out
# of a saved list once; a line the operator wrote stays, and {report} / {sn} still fill in for one who wants them.
RETIRED = {"{them} de {me}: hello, how copy?": "{them} de {me}: hello.", "Copy you fine: {report}.": None,
           "Copy you fine. S/N {sn} dB here.": None}
PRESETS = ["{them} de {me}: hello.", "Roger, QSL.",
           "Stand by, back in a few minutes.", "Please say again.", "Name {name}, grid {grid}.",
           "Any traffic for me?", "Thanks for the contact. 73 de {me}."]


ANN_GAP_S = {"fm": 6, "hf": 10}  # between one announcement frame and the next on another route (a relayed one
                                   # is sent again by each digipeater: one gap more per hop)
ANN_QUEUE_S = 180                  # a route's frame that could not go for this long is dropped (the next keep-alive has it)
REROUTE_S = 8                      # after a call that got no answer, before the one try by another route
MAX_DIGIS = 2                      # VARA FM relays a link, or an announcement, through at most two digipeaters


def clean_via(v, kind: str = "fm", me: str = "", to: str = "") -> list[str]:
    """A digipeater path as the operator typed it ("K7ABC-4, N0CALL-8"): callsigns, at most two, VARA FM only."""
    from .vara import CALL_RE
    words = [w for w in re.split(r"[\s,>]+", " ".join(v) if isinstance(v, (list, tuple)) else str(v or "")) if w]
    words = [w.upper() for w in words if w.lower() != "via"]
    if not words:
        return []
    if kind != "fm":
        raise ValueError("digipeaters are for FM modems only (VARA FM, ARDOP FM)")
    if len(words) > MAX_DIGIS:
        raise ValueError(f"a link goes through at most {MAX_DIGIS} digipeaters")
    for w in words:
        if not CALL_RE.match(w):
            raise ValueError(f"{w} is not a callsign")
        if w in (me.upper(), to.upper()):
            raise ValueError(f"{w} is one end of the link, not a digipeater on the way")
    if len(set(words)) != len(words):
        raise ValueError("the same digipeater twice")
    return words


EST_SIZES = (1_000, 10_000, 50_000, 100_000, 500_000, 1_000_000)
SETUP_S = 8.0                      # calling a station and the handshake, before the first byte, when never measured


def estimate_s(speed: dict | None, size: int) -> float | None:
    """Seconds to send `size` bytes to a station, from its last link test (owner 2026-11-18: "the user needs to know
    how long it will take to send various sizes of files"). VARA starts slow and steps up, so a small file gets the
    slow start: up to the size the test reached, the time is read off the test's own curve; beyond it, the rest goes
    at the speed the test had reached. Compression is not counted: text usually goes faster than this."""
    if not speed or not speed.get("curve") or speed.get("bytes", 0) <= 0:
        return None
    setup = float(speed.get("setup_s") or SETUP_S)
    curve = speed["curve"]
    if size <= curve[-1][1]:
        for (t0, b0), (t1, b1) in zip(curve, curve[1:]):
            if size <= b1:
                return setup + t0 + (t1 - t0) * (size - b0) / max(1, b1 - b0)
    late = max(speed.get("late_bps") or 0, speed.get("bps") or 0, 1) / 8
    return setup + curve[-1][0] + (size - curve[-1][1]) / late


EINSTEIN_IDLE_S = 120          # Einstein lets a link go after this long with nothing said (the asker opened it): others
#                                may be waiting for it (it serves one station at a time); what was said is kept an hour
REFUSED_PER_TRY = 10           # ... but every 10 such drops count as one try
REFUSED_S = 3                  # a call VARA drops within this long never went on the air: not a try
SHARE_S = 30 * 60              # a HERE line lists stations heard in the last 30 min
AI_WAIT_S = 150                # the asker keeps its link open this long for an AI station's answer


ASKS_MAX = 12


def clean_asks(raw) -> list[dict]:
    """The operator's own quick requests for AI stations (owner 2026-11-25: "let the user add requests to the Quick
    requests"): [{"label": the button's words (may be empty: the text is shown), "text": what is sent, "now": sent
    by one tap (False = put in the message box to finish, e.g. "MSG ")}], each text once, at most ASKS_MAX."""
    out, seen = [], set()
    for a in raw if isinstance(raw, list) else []:
        if not isinstance(a, dict):
            continue
        now = a.get("now", True) is not False
        text = " ".join(str(a.get("text") or "").split())[:300]
        if not text:
            continue
        if not now:
            text += " "                                   # a request to finish typing keeps its space ("MSG ")
        k = text.strip().lower()
        if k in seen:
            continue
        seen.add(k)
        out.append({"label": " ".join(str(a.get("label") or "").split())[:40], "text": text, "now": now})
    return out[:ASKS_MAX]


def _file_bps(it: dict):
    """A finished file's average speed over its whole time (bits a second), for its line in the thread."""
    if it.get("size") and it.get("took_s"):
        it["bps"] = round(int(it["size"]) * 8 / max(0.1, float(it["took_s"])))


LINK_ONLY = ("sn", "bitrate", "buffer", "report", "handshake", "chat")    # events that mean nothing without a link
HELD_KEEP_S = 6 * 3600        # an Einstein answer kept for a station's next link is dropped when older than this
ABORT_SETTLE_S = 15           # a call dropped by us that VARA never reports as ended is ended here after this


class Channel:
    def __init__(self, modem, clock=time.time):
        self.m, self.clock = modem, clock
        self.lock = threading.RLock()
        self.opened = None             # the station we linked to (we close that link when it goes quiet)
        self.connect_at = None
        self.activity_at = 0.0
        self.refused = {}                                # calls VARA dropped at once, per station
        self.swept = False                               # items a restart left mid-send: put back once
        self.orphan_at = None          # when a link nobody here saw start was first noticed
        self.seq_map: dict[tuple, str] = {}      # (peer, "chat"|"file", seq) -> message id
        self.backoff: dict[str, float] = {}
        self.abort_at = None                      # when a call that got no answer was dropped (see ABORT_SETTLE_S)
        self.linked = False
        self.closing_at = None         # when we first asked the modem to close the link that is up
        self.up_at = None              # when the link that is up came up
        self.buf_last = None           # the modem's send buffer at the last look, and when it last went down
        self.buf_at = None
        self.last_peer = None
        self.dirty = False
        self.local = None              # our call on the link now (the operator's, or Einstein's: station/einstein.py)
        self.answer = None             # a "who is here?" heard and not yet answered: {due, until, asked_at, by}
        self.answered: dict[str, float] = {}     # asker -> when we last answered it
        self.second_at = None          # our own question's second frame is due
        self.opened_via = None         # the path of the call we made (routes.py)
        self.link_via = None           # the path of the link that is up: [] direct, None not known
        self.ann_q: list[dict] = []    # announcement frames still to go, one per route: {via, call, until}
        self.ann_at = 0.0
        # taking turns (contend.py): the timing goes by the detector in use, which is ARDOP's for a VARA modem with an
        # ARDOP modem up beside it (varalink.air_busy)
        self.cont = contend.Contention(lambda: ("" if self._noisy() else "ardop-") + self._kind())
        self.cont.noisy = self._noisy
        self.early = 1.0               # this keep-alive's interval, as a fraction (a little early, never late)
        self.poke = False              # the frequency just cleared: the fast timer looks at once
        self.fast_at = 0.0

    # ----- taking turns -----
    def _air(self, now: float | None = None):
        """Tell contend.py what the frequency is doing as this station hears it: someone sending (either of the
        radio's modems hears it), our own transmitter, or a link up here."""
        try:
            f = getattr(self.m, "air_busy", None)
            if f is not None:
                busy = bool(f())
            else:
                s = self.m.vara.state()
                busy = bool(s.get("busy") or s.get("ptt") or s.get("session") != "idle")
        except Exception:  # noqa: BLE001
            return
        was = self.cont.clear_at is None and self.cont.seen
        self.cont.air(busy, self.clock() if now is None else now)
        if was and not busy:
            self.poke = True

    def _go(self, cls: str, now: float, key: str, v) -> bool:
        """May `key` transmit now (contend.py)? A wait that ends is noted in the modem's raw.log."""
        if not self.cont.go(cls, now, key):
            return False
        self._turn_note(v)
        return True

    def _turn_note(self, v):
        """A wait that just ended, in the modem's raw.log (how the slots were measured on the air)."""
        try:
            e = self.cont.log[-1] if self.cont.log else None
            if e and e is not getattr(self, "_turn_seen", None):
                self._turn_seen = e
                v._raw("#", f"TURN {e['key']} slots={e['slots']} waited={e['waited']}")
        except Exception:  # noqa: BLE001
            pass

    def _noisy(self) -> bool:
        """Only VARA's own detector to go by (no ARDOP modem up on this radio): it gives false alarms."""
        if self._ardop():
            return False
        try:
            return not any(getattr(m, "ardop", False) and m.vara and m.vara.state().get("link") == "up"
                           for m in self.m.siblings())
        except Exception:  # noqa: BLE001
            return True

    def fast_due(self) -> bool:
        """The link's fast timer asks this several times a second: is a slot count up, or did the frequency just
        clear? (The ordinary tick is every few seconds: too coarse for slots.)"""
        now = self.clock()
        if self.poke:
            self.poke = False
            self.fast_at = now
            return True
        t = self.cont.due(now)
        if t is not None and now >= t and now - self.fast_at >= 1.0:
            self.fast_at = now
            return True
        return False

    # ----- storage -----
    RECHECK_S = 0.5                       # how often channel.json's time and size are asked for (see _text)

    def _path(self) -> Path:
        return self.m.dir() / "channel.json"

    def _text(self) -> str:
        """channel.json as text, read again only when the file changed, and the file looked at no more than once in
        RECHECK_S (as varalink.Link._text, which says why: every look lets another thread run). The channel's own
        saves are seen at once (save empties this)."""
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

    def load(self) -> dict:
        try:
            d = json.loads(self._text())                 # parsed each time: callers change what they are given
        except ValueError:
            d = {}
        d.setdefault("on", False)
        d.setdefault("every_min", EVERY[self.m.cfg().get("kind", "fm")])
        d.setdefault("presets", list(PRESETS))
        d["presets"] = [y for y in (RETIRED.get(x, x) for x in d["presets"]) if y]
        d.setdefault("roster", {})
        d.setdefault("threads", {})
        d.setdefault("last_announce", 0)
        d.setdefault("pinned", None)
        d.setdefault("e_last_announce", 0)
        if "routes" not in d:                            # before 2026-12-17: one "announce via", a path set per station
            av = d.pop("announce_via", None) or []
            d["routes"] = routes.default_routes() + ([{"via": list(av), "on": True, "every": 1, "check": []}] if av else [])
            for r in d["roster"].values():
                if r.get("via_by") == "you" and "route" not in r:
                    r["route"] = {"via": list(r.get("via") or [])}
                elif r.get("via_by") == "heard" and r.get("via"):
                    r["relay"] = {"via": list(r["via"]), "at": r.get("heard_at") or 0}
        d.setdefault("relays", [])
        return d

    def save(self, d: dict):
        p = self._path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        tmp.replace(p)
        self._text_cache = None
        self.dirty = True

    def _files(self) -> Path:
        return self.m.dir() / "outbox"

    # ----- presence -----
    def presence(self, r: dict, every_min: int, now: float) -> str:
        age = now - (r.get("heard_at") or 0)
        if r.get("heard_via"):                           # its relayed route may carry every other keep-alive (routes.py)
            every_min = every_min * 2
        if age <= every_min * 60 + GRACE_S:
            return "here"
        if age <= 3 * every_min * 60:
            return "quiet"
        return "gone"

    @staticmethod
    def _through_ai(rows: list, full: dict):
        """A station whose assistant answers its call while the operator is away announces only the assistant's call
        then (the operator's own keep-alives need the operator), so its own row would fade to "gone" while a message
        to it is still answered (owner 2026-11-30: "The W9XYZ-7 stations aren't showing"). Such a row stays as
        present as its assistant's."""
        rank = {"here": 0, "quiet": 1, "gone": 2, "unheard": 3}
        by = {r["call"]: r for r in rows}
        for kid in rows:
            of = ((full.get(kid["call"]) or {}).get("ai") or {}).get("of")
            p = by.get(of) if of else None
            if p is None or not ((full.get(of) or {}).get("ai") or {}).get("cover"):
                continue
            if rank.get(kid["state"], 3) < rank.get(p["state"], 3):
                p["state"], p["via_ai"] = kid["state"], kid["call"]

    def _asked(self, d: dict, peer: str) -> bool:
        """This station wrote to `peer` within the hour (a chat or a quick request): what it sends back answers that
        (owner 2026-12-06: a map that answers your own question goes on the map by itself; any other is accepted)."""
        from .maps import ASK_WINDOW_S
        now = self.clock()
        # Only what the OPERATOR wrote: Einstein's own answers to that station live in the same thread (by "einstein"),
        # and on the air 2026-12-09 an answer Einstein had sent the other station twenty minutes before made that station's unasked
        # map go on this operator's map by itself.
        return any(x.get("dir") == "out" and x.get("kind") in ("chat", None) and x.get("by") != "einstein"
                   and now - (x.get("at") or 0) <= ASK_WINDOW_S for x in self._thread(d, peer))

    def _heard(self, d: dict, call: str, how: str, **kw):
        if not call:
            return
        call = call.upper()
        r = d["roster"].setdefault(call, {"call": call, "first_at": self.clock(), "unread": 0})
        r.update(heard_at=self.clock(), how=how, **kw)

    # ----- routes (station/routes.py) -----
    def _mine(self) -> set:
        mine = {str(self.m.call() or "").upper()}
        try:
            e = self.m.einstein()
            if e is not None:
                mine.add(str(e.call(self.m.rid) or "").upper())
        except Exception:  # noqa: BLE001
            pass
        return mine

    def _ardop(self) -> bool:
        return self.m.cfg().get("modem") == "ardop"

    def _reroute(self, d: dict, call: str, note: bool = True) -> list:
        """Work out the route to `call` again and keep it on its row (`via`, the path the next call uses)."""
        r = d["roster"].get(call)
        if r is None:
            return []
        ch = routes.choose(d, r, self.clock(), self._mine())
        old = list(r.get("via") or [])
        if ch["via"] != old:
            sp = r.setdefault("speeds", {})                  # a link test is of one path: kept per path
            if r.get("speed"):
                sp[routes.key(old)] = r["speed"]
            r["speed"] = sp.get(routes.key(ch["via"]))
            if note and ch["auto"] and (old or r.get("routed")):
                d["route_note"] = {"call": call, "via": ch["via"], "why": ch["why"], "at": self.clock()}
        r.update(via=ch["via"], via_by="you" if not ch["auto"] else ("heard" if ch["via"] else None), routed=True,
                 route_why=ch["why"])
        return ch["via"]

    def _reroute_all(self, d: dict):
        for c in list(d["roster"]):
            self._reroute(d, c)

    def _evidence(self, r: dict, via, now: float, link: bool = False):
        """A frame or a link came this way (`via` = the path back): what Auto goes by. Only a link (`link`) shows
        the other station hears us that way, so only a link forgets a call that failed that way; a frame heard
        does after routes.HEARD_RETRY_S."""
        if via is None:
            return
        if via:
            r["relay"] = {"via": list(via), "at": now}
        else:
            r["direct_at"] = now
        if link:
            (r.get("fail") or {}).pop(routes.key(via), None)

    # ----- "Who's here?" through a link (HERE line, docs/VARA.md) -----
    def here_list(self, local: str, peer: str) -> list[dict]:
        """For the HERE line on a link with `peer`: the stations this station heard ITSELF (an announcement or a link,
        never one only shared with it) in the last SHARE_S, newest first, not the peer, not our own calls."""
        now = self.clock()
        mine = {str(local or "").upper(), str(self.m.call() or "").upper()}
        try:
            e = self.m.einstein()
            if e is not None:
                mine.add(str(e.call(self.m.rid) or "").upper())
        except Exception:  # noqa: BLE001
            pass
        peer = str(peer or "").upper()
        with self.lock:
            d = self.load()
            theirs = self._own_calls(d, peer)
            rows = [r for c, r in d["roster"].items() if c not in mine and c not in theirs
                    and r.get("how") in ("announce", "link") and r.get("heard_at") and now - r["heard_at"] <= SHARE_S]
        rows.sort(key=lambda r: -r["heard_at"])
        return [{"call": r["call"], "age_s": round(now - r["heard_at"]),
                 "sn": r.get("sn") if r.get("sn_at") and now - r["sn_at"] <= SHARE_S else None} for r in rows]

    @staticmethod
    def _own_calls(d: dict, peer: str) -> set:
        """The linked station's own calls: itself, its operator's Einstein (+AI=<call>) and, when it is an Einstein, its
        operator (+OF=<call>); a guess counts too. It drops them from a HERE line anyway (on the air 2026-12-09/10 every
        HERE line named only the other side's own Einstein or operator: bytes for nothing)."""
        ros = d.get("roster") or {}
        r = ros.get(peer) or {}
        out = {peer}
        if r.get("einstein"):
            out.add(str(r["einstein"]).upper())
        if (r.get("ai") or {}).get("of"):
            out.add(str(r["ai"]["of"]).upper())
        for c, x in ros.items():                       # an Einstein whose operator is the peer
            if str((x.get("ai") or {}).get("of") or "").upper() == peer:
                out.add(c)
        return out

    def _shared(self, d: dict, peer: str, stations: list):
        """A HERE line from `peer`: who it hears. A station we heard ourselves keeps its own row as it is (the shared
        sighting is kept beside it, `seen_by`); one we did not hear becomes a row "heard by <peer>" (how "shared"),
        aged like any other, and never more than that: nothing else is believed of it."""
        now, peer = self.clock(), (peer or "").upper()
        mine = {str(self.m.call() or "").upper(), str(self.local or "").upper()}
        try:
            e = self.m.einstein()
            if e is not None:
                mine.add(str(e.call(self.m.rid) or "").upper())
        except Exception:  # noqa: BLE001
            pass
        for x in stations or []:
            c, at = x["call"], now - x["age_s"]
            if c in mine or c == peer or not peer:
                continue
            seen = {"by": peer, "at": at, "sn": x.get("sn")}
            r = d["roster"].get(c)
            if r is not None and r.get("how") != "shared":
                if at > ((r.get("seen_by") or {}).get("at") or 0):
                    r["seen_by"] = seen                          # first-hand row untouched
                continue
            if r is not None and (r.get("heard_at") or 0) >= at:
                continue                                         # an older sighting than the one we have
            r = d["roster"].setdefault(c, {"call": c, "first_at": now, "unread": 0})
            r.update(heard_at=at, how="shared", seen_by=seen)

    def _guess_ai(self, d: dict):
        """A station heard only by its announcement says nothing about itself: a VARA CQ frame carries a call and no
        more, and what a station is ("+AI") comes with a link's handshake. Owner 2026-11-30: two stations on one
        frequency, and the other station's Einstein was on the list as a bare call, so nothing offered to ask it.
        HAM Sidekick gives an operator's AI assistant the operator's SSID + 7 (W9XYZ-7 -> W9XYZ-14; + 10 for -2 to -4),
        so a call heard at <base>-(n+7) beside <base>-n is shown as that station's AI assistant, marked as a guess, until the first
        link with it says what it is."""
        ros = d["roster"]
        for c, r in ros.items():
            if (r.get("ai") or {}).get("guess") and r["ai"].get("name") == "AI":
                r["ai"]["name"] = self._guess_name(c.partition("-")[0])       # guessed before it had a name
            if r.get("ai") or r.get("shook"):
                continue
            b, _, n = c.partition("-")
            if not (n.isdigit() and 9 <= int(n) <= 15):
                continue
            for back in (7, 10):                     # own + 7 (and, since 2026-12-16, own + 10 for -2..-4: einstein.ai_ssid)
                p = f"{b}-{int(n) - back}"
                if back == 10 and not (2 <= int(n) - back <= 4):
                    continue
                if p in ros and not (ros[p].get("ai") or {}).get("of"):
                    r["ai"] = {"of": p, "name": self._guess_name(b), "guess": True}
                    break
            else:
                # One of the operator's own stations whose operator call is not on the air (an Einstein beside a
                # gateway answers at its own call only; on the air 2026-12-16 it was a bare call on the list of a
                # station that had only heard it announce): our own callsign at -12 to -15 is where HAM Sidekick puts
                # an assistant, and it is not this station's own.
                try:
                    me = self.m.call().upper()
                    e = self.m.einstein()
                    mine = {me, str(e.call(self.m.rid) or "").upper() if e is not None else ""}
                except Exception:  # noqa: BLE001
                    continue
                if b == me.partition("-")[0] and 12 <= int(n) <= 15 and c not in mine:
                    r["ai"] = {"of": b, "name": self._guess_name(b), "guess": True}

    def _guess_name(self, b: str) -> str:
        """The name shown for a guessed AI station until a link gives its own: another of the operator's own stations
        (the same callsign) is called what this station calls its assistant; anyone else's, HAM Sidekick's default
        name (owner 2026-11-30: "W9XYZ-14 AI" should be "W9XYZ-14 Einstein")."""
        from .agent import DEFAULT_NAME
        try:
            if b == self.m.call().upper().partition("-")[0]:
                return self.m.einstein().name() or DEFAULT_NAME
        except Exception:  # noqa: BLE001
            pass
        return DEFAULT_NAME

    # ----- the operator's actions -----
    def _vara(self):
        return self.m._v()                   # on, not Winlink Express's turn, VARA running (else ValueError: why)

    def join(self) -> dict:
        v = self._vara()
        v.listen(True)                       # refused (with why) when transmitting is not allowed now
        with self.lock:
            d = self.load()
            d["on"] = True
            self.save(d)
        self.announce(ask=True)                  # joining asks who is here
        return self.view()

    def leave(self) -> dict:
        with self.lock:
            d = self.load()
            d["on"], d["pinned"] = False, None
            self.save(d)
        v = self.m.vara
        if v:
            try:
                if v.state().get("listening"):
                    v.listen(False)
            except Exception:  # noqa: BLE001
                pass
        return self.view()

    def announce(self, ask: bool = False, extra=()):
        """One announcement: a frame by each announce route whose turn it is (routes.py), the first now and the others
        from tick, one at a time into a clear frequency. ask=True ("Who's here?", and joining): the stations on the
        channel answer with theirs; when this frame alone would not read as a question (our last one was ASK_GAP_S or
        more ago, yet recent enough that the others still count us as here), a second follows ASK_SECOND_S later
        (tick). extra: paths a question came by, answered that way too."""
        v = self._vara()
        s = v.state()
        if s.get("session") != "idle":
            raise ValueError("in a link now: the keep-alive goes when it ends")
        with self.lock:
            d = self.load()
            prev = d.get("last_announce") or 0
            n = int(d.get("ann_n") or 0)
            paths = self._paths(d, n, ask, extra)
        v.cq(paths[0])
        now = self.clock()
        self.early = self.cont.early(1.0)
        self.cont.drop("announce")
        with self.lock:
            d = self.load()
            d["last_announce"], d["ann_n"] = now, n + 1
            self._queue_frames(paths[1:], None, paths[0], now)
            if not ask:
                self._checkins(d, n, now)
            if ask:
                d["asked_at"] = now
                # a second frame only when the others may still count us as here (then one frame alone reads as a
                # keep-alive); from a station new to them, or back after going quiet, the first is the question
                gap = now - prev
                self.second_at = (now + ASK_SECOND_S[self._kind()]
                                  if ASK_GAP_S <= gap <= d["every_min"] * 60 + GRACE_S else None)
            self.save(d)

    def _paths(self, d: dict, n: int, ask: bool, extra=()) -> list:
        """The paths one announcement goes out by. An ARDOP ID frame names no digipeaters: there only the direct
        frame goes, and a relayed route is its check-in links (_checkins)."""
        ps = routes.frames(d.get("routes"), n, ask, extra)
        if self._kind() == "hf" or self._ardop():
            ps = [x for x in ps if not x][:1] or [[]]
        return ps

    def _queue_frames(self, paths, call, sent, now: float):
        k = self._kind()
        self.ann_q = [{"via": list(x), "call": call, "until": now + ANN_QUEUE_S} for x in paths]
        self.ann_at = now + ANN_GAP_S[k] * (1 + len(sent or ()))

    def _send_queued(self, d: dict, v, s: dict, now: float, ok: bool) -> bool:
        """The next route's frame, when the last one is over and the frequency is clear. True when it went."""
        self.ann_q = [f for f in self.ann_q if now <= f["until"]]
        if not self.ann_q or now < self.ann_at:
            return False
        gw = getattr(self.m, "gateway", None)
        if s.get("session") != "idle" or s.get("busy") or s.get("ptt") or (gw and gw() and not self.m.clear_ok()):
            return False
        f = self.ann_q[0]
        if f["call"] is None and not (ok and d["on"]):
            self.ann_q = [x for x in self.ann_q if x["call"] is not None]   # you left: your own frames do not go
            return False
        self.ann_q.pop(0)
        try:
            if f["call"]:
                v.cq(f["via"], call=f["call"])
            else:
                v.cq(f["via"])
        except Exception:  # noqa: BLE001
            return False
        self.ann_at = now + ANN_GAP_S[self._kind()] * (1 + len(f["via"]))
        return True

    def _checkins(self, d: dict, n: int, now: float):
        """ARDOP: a relayed announce route cannot be an ID frame, so it is a short link through the relay to each
        station named on it. Nothing is said on it beyond the handshake (each side's call, and who each hears); it
        proves the path both ways and closes. Only with the operator here (this is called from their keep-alive)."""
        if not self._ardop() or self._kind() != "fm":
            return
        for rt in d.get("routes") or []:
            if not (rt.get("via") and rt.get("on", True) and n % int(rt.get("every") or 1) == 0):
                continue
            for c in rt.get("check") or []:
                th = self._thread(d, c)
                if any(x["dir"] == "out" and x["status"] in ("queued", "sending", "sent") for x in th):
                    continue                             # a link to it is coming anyway
                th[:] = [x for x in th if x.get("kind") != "checkin"]
                th.append({"id": uuid.uuid4().hex[:12], "dir": "out", "kind": "checkin", "at": now, "status": "queued",
                           "tries": 0, "via": list(rt["via"])})
                d["roster"].setdefault(c, {"call": c, "first_at": now, "unread": 0, "heard_at": None})

    def ask(self) -> dict:
        """The operator's "Who's here?"."""
        self.announce(ask=True)
        return self.view()

    def _kind(self) -> str:
        return "hf" if self.m.cfg().get("kind") == "hf" else "fm"

    def _slot_s(self) -> float:
        """When this station answers a question, after hearing it: a slot drawn at random each time, so that several
        answers do not all key up at once (it was a fixed pick by call until 2026-12-17: two calls that fell on
        the same slot then collided on every question)."""
        import zlib
        k = self._kind()
        n = self.cont.pick(ANSWER_SLOTS, zlib.crc32(str(self.m.call() or "").upper().encode()))
        return ANSWER_FIRST_S[k] + n * ANSWER_SLOT_S[k]

    def _question(self, d: dict, call: str, now: float, back=()):
        """An announcement from `call` was just heard (before the roster is updated): is it "who is here?"; if so,
        line up our answer."""
        call = (call or "").upper()
        mine = {str(self.m.call() or "").upper()}
        try:
            e = self.m.einstein()
            if e is not None:
                mine.add(str(e.call(self.m.rid) or "").upper())
        except Exception:  # noqa: BLE001
            pass
        if not call or call in mine:
            return
        r = d["roster"].get(call)
        new = r is None or not r.get("heard_at") or r.get("how") == "shared" or \
            self.presence(r, d["every_min"], now) != "here"                # only heard of through another: new to us
        quick = bool(r and r.get("ann_at") and now - r["ann_at"] < ASK_GAP_S)
        if not (new or quick):
            return                                       # a keep-alive
        if now - self.answered.get(call, -1e9) < ANSWER_AGAIN_S:
            return
        if self.answer:                                  # one answer covers every question waiting for it
            self.answer["by"].append(call)
            if back and list(back) not in self.answer["via"]:
                self.answer["via"].append(list(back))
            return
        self.answer = {"due": now + self._slot_s(), "until": now + ANSWER_GIVEUP_S, "asked_at": now, "by": [call],
                       "via": [list(back)] if back else []}  # a question that came through a relay is answered there too

    def _answer(self, d: dict, v, s: dict, now: float, ok: bool) -> bool:
        """Answer a "who is here?" with our announcement when its slot comes and the frequency is clear. True when a
        frame went out."""
        a = self.answer
        if not a or now < a["due"]:
            return False
        if now > a["until"]:
            self.answer = None                           # the frequency stayed busy: overtaken
            return False
        gw = getattr(self.m, "gateway", None)
        if s.get("session") != "idle" or s.get("busy") or (gw and gw() and not self.m.clear_ok()):
            self.cont.go("answer", now, "answer")            # someone is sending (beside a gateway: or sent in the
            return False                                     # last 15 s): its turn is drawn now, for when it clears
        # An answer goes by turns like everything else (contend.py), whether or not a look happened to fall while
        # the frequency was busy: on the air 2026-12-17 two answers each went out under 0.2 s after another
        # station's transmission cleared, where every station holding an answer would have sent together. (An ID
        # frame is longer than an answer slot, so answers meet each other's transmissions as a rule.)
        if not self._go("answer", now, "answer", v):
            return False
        sent = False
        if ok and d["on"]:
            if (d.get("last_announce") or 0) <= a["asked_at"]:  # not if we announced since the question anyway
                try:
                    self.announce(extra=a.get("via") or ())
                    sent = True
                except Exception:  # noqa: BLE001
                    pass
        else:                                            # you are away: the assistant answers at its own call, if it
            e = self.m.einstein()                        # may announce here (97.221)
            try:
                if (e is not None and e.answering(self.m.rid) and e.rules(self.m.rid)["announce"][0]
                        and (d.get("e_last_announce") or 0) <= a["asked_at"]):
                    self._einstein_frames(d, v, e, now, True, a.get("via") or ())
                    sent = True
            except Exception:  # noqa: BLE001
                pass
        for c in a["by"]:
            self.answered[c] = now
        self.answer = None
        return sent

    def settings(self, body: dict) -> dict:
        with self.lock:
            d = self.load()
            if "every_min" in body:
                try:
                    n = int(body["every_min"])
                except (TypeError, ValueError):
                    raise ValueError("minutes between keep-alives: a number") from None
                if not MIN_EVERY <= n <= MAX_EVERY:
                    raise ValueError(f"keep-alives are {MIN_EVERY} to {MAX_EVERY} minutes apart")
                d["every_min"] = n
            if "presets" in body:
                ps = [" ".join(str(p).split())[:120] for p in body["presets"] or [] if str(p).strip()][:12]
                d["presets"] = ps or list(PRESETS)
            if "share_loc" in body:                       # tell AI stations my grid square at link time
                d["share_loc"] = bool(body["share_loc"])
            if "asks" in body:                            # the operator's own quick requests for AI stations
                d["asks"] = clean_asks(body["asks"])
            if "forget" in body:
                c = str(body["forget"]).upper()
                d["roster"].pop(c, None)
                d["threads"].pop(c, None)
            if "read" in body:
                r = d["roster"].get(str(body["read"]).upper())
                if r:
                    r["unread"] = 0
            kind = self.m.cfg().get("kind", "fm")
            if "via_for" in body:                                # the digipeaters on the way to one station
                c = str(body["via_for"] or "").upper()
                from .vara import CALL_RE
                if not CALL_RE.match(c):
                    raise ValueError("choose a station first")
                r = d["roster"].setdefault(c, {"call": c, "first_at": self.clock(), "unread": 0, "heard_at": None})
                via = clean_via(body.get("via"), kind, self.m.call(), c)
                mode = body.get("route")                         # "auto" | "direct" | "via"; older pages: a path or none
                if mode is None:
                    mode = "via" if via else ("direct" if body.get("direct") else "auto")
                if mode == "auto":
                    r.pop("route", None)
                elif mode == "direct":
                    r["route"] = {"via": []}
                elif via:
                    r["route"] = {"via": via}
                else:
                    raise ValueError("which digipeater? Type its call, or choose Auto or Direct")
                (r.get("fail") or {}).clear()                    # your choice: tried afresh
                self._reroute(d, c, note=False)
            from .vara import CALL_RE as _CALL
            if "routes" in body:                                 # the ways your own announcements go
                d["routes"] = routes.clean_routes(body["routes"], kind, self.m.call(), clean_via, lambda x: bool(_CALL.match(x)))
            if "announce_via" in body:                           # older pages: one relayed route beside the direct one
                av = clean_via(body["announce_via"], kind, self.m.call())
                d["routes"] = routes.default_routes() + ([{"via": av, "on": True, "every": 1, "check": []}] if av else [])
            if "relay_add" in body:                              # a digipeater you know of (a gateway's, a hilltop's)
                for c in clean_via(body["relay_add"], kind, self.m.call()):
                    if c not in d["relays"]:
                        d["relays"].append(c)
                d["relays"] = d["relays"][:12]
            if "relay_remove" in body:
                d["relays"] = [c for c in d["relays"] if c != str(body["relay_remove"]).upper()]
            if "direct_min_sn" in body:
                try:
                    x = float(body["direct_min_sn"])
                except (TypeError, ValueError):
                    raise ValueError("the weakest signal for a direct link: a number in dB") from None
                if not -20 <= x <= 40:
                    raise ValueError("the weakest signal for a direct link is -20 to 40 dB")
                d["direct_min_sn"] = x
                self._reroute_all(d)                             # each row's route and its reason, by the new figure
            if "pin" in body:
                d["pinned"] = str(body["pin"]).upper() if body["pin"] else None
            self.save(d)
        return self.view()

    QUOTE = 70                                    # characters of the answered message kept with a reply

    @staticmethod
    def _re_of(th: list, item_id=None, ref=None) -> dict | None:
        """What a reply keeps of the message it answers: found by its id here, or by its ref from the other station
        (the newest one with those words). Kept on the reply itself, so the quote survives the thread being trimmed."""
        from .vara import msg_ref
        for x in reversed(th):
            if x.get("kind") != "chat" or not x.get("text"):
                continue
            if (item_id and x.get("id") == item_id) or (ref and msg_ref(x["text"]) == ref):
                t = " ".join(str(x["text"]).split())
                return {"id": x["id"], "ref": msg_ref(x["text"]), "dir": x["dir"],
                        **({"by": x["by"]} if x.get("by") else {}),
                        "text": t[:Channel.QUOTE] + ("…" if len(t) > Channel.QUOTE else "")}
        return None

    def send(self, to, text: str | None = None, name: str | None = None, data: bytes | None = None,
             re: str | None = None) -> dict:
        """Queue a message (or a file) for one or several stations: each goes out over its own link, in turn.
        re: the id of the message in that station's thread this one answers (a reply)."""
        from .vara import CALL_RE, MAX_CHAT, clean_name
        calls = []
        for c in ([to] if isinstance(to, str) else list(to or [])):
            c = str(c or "").strip().upper()
            if not CALL_RE.match(c):
                raise ValueError(f"{c or 'that'} is not a callsign")
            if c not in calls:
                calls.append(c)
        if not calls:
            raise ValueError("choose who to send it to")
        if data is None:
            text = str(text or "").replace("\r\n", "\n").strip()
            if not text:
                raise ValueError("nothing to send")
            if len(text) > MAX_CHAT:
                raise ValueError(f"a message is at most {MAX_CHAT} characters")
        else:
            if len(data) > self._vara().max_file:
                raise ValueError(f"a file is at most {self._vara().max_file // 1024} KB over VARA")
            name = clean_name(name or "file")
            self._files().mkdir(parents=True, exist_ok=True)
        with self.lock:
            d = self.load()
            for c in calls:
                mid = uuid.uuid4().hex[:12]
                item = {"id": mid, "dir": "out", "at": self.clock(), "status": "queued", "tries": 0}
                if data is None:
                    item.update(kind="chat", text=text)
                    q = self._re_of(d["threads"].get(c, []), item_id=re) if re else None
                    if q:
                        item["re"] = q
                else:
                    (self._files() / mid).write_bytes(data)
                    item.update(kind="file", name=name, size=len(data))
                self._thread(d, c).append(item)
                d["roster"].setdefault(c, {"call": c, "first_at": self.clock(), "unread": 0, "heard_at": None})
            self.save(d)
        self.tick()
        return self.view()

    def test(self, to, seconds=None) -> dict:
        """Queue a link speed test to one station: it goes out like a message, over its own link."""
        from .vara import CALL_RE, TEST_MAX_S, TEST_MIN_S, TEST_S
        c = str(to or "").strip().upper()
        if not CALL_RE.match(c):
            raise ValueError("choose one station to test the link to")
        try:
            secs = int(seconds or TEST_S)
        except (TypeError, ValueError):
            raise ValueError("how long: a number of seconds") from None
        if not TEST_MIN_S <= secs <= TEST_MAX_S:
            raise ValueError(f"a link test runs {TEST_MIN_S} to {TEST_MAX_S} seconds")
        with self.lock:
            d = self.load()
            th = self._thread(d, c)
            if any(it["dir"] == "out" and it.get("kind") == "test" and it["status"] in ("queued", "sending") for it in th):
                raise ValueError(f"a link test to {c} is already waiting")
            th.append({"id": uuid.uuid4().hex[:12], "dir": "out", "at": self.clock(), "status": "queued", "tries": 0,
                       "kind": "test", "seconds": secs})
            d["roster"].setdefault(c, {"call": c, "first_at": self.clock(), "unread": 0, "heard_at": None})
            self.save(d)
        self.tick()
        return self.view()

    def stopped(self) -> None:
        """The operator pressed Abort (here, or Stop sends from another of their stations). That means stop: what
        was waiting for the station on this link is not sent by itself a few seconds later. Retry sends it."""
        with self.lock:
            d = self.load()
            v = self.m.vara
            try:
                who = (v.state().get("peer") if v else None) or self.opened
            except Exception:  # noqa: BLE001
                who = self.opened
            hit = False
            for it in d["threads"].get((who or "").upper(), []):
                if it["dir"] == "out" and it["status"] in ("queued", "sending", "sent") and it["kind"] in ("chat", "note", "file"):
                    it.update(status="failed", why="stopped by Abort: press Retry to send it")
                    hit = True
            if hit:
                self.save(d)

    def retry(self, mid: str) -> dict:
        with self.lock:
            d = self.load()
            for c, th in d["threads"].items():
                for it in th:
                    if it["id"] == mid and it["dir"] == "out" and it["status"] in ("failed", "queued"):
                        it.update(status="queued", tries=0, why=None)
                        self.backoff.pop(c, None)
            self.save(d)
        self.tick()
        return self.view()

    def cancel(self, mid: str) -> dict:
        drop, found, done = False, None, False
        with self.lock:
            d = self.load()
            for th in d["threads"].values():
                for it in th:
                    if it["id"] != mid:
                        continue
                    found = it
                    if it["status"] in ("queued", "failed"):
                        it.update(status="cancelled")
                        done = True
                    elif it["status"] == "sending" and it["dir"] == "out":
                        it.update(status="cancelled", why="you cancelled it")     # a file or a link test on its way:
                        drop = done = True                                        # VARA can only stop it by dropping the link
            self.save(d)
        if not done:                                      # owner 2026-11-25: "when I click the cancel link nothing happens"
            st = (found or {}).get("status")
            raise ValueError("That message is no longer here to cancel." if not found else
                             "Too late to cancel: it was delivered." if st == "delivered" else
                             "It is cancelled already." if st == "cancelled" else
                             "Too late to cancel: it is already on its way. Abort (⚙ Station) drops the link at once.")
        if drop:
            try:
                self._vara().abort("the operator cancelled the transfer")
            except Exception:  # noqa: BLE001
                pass
        return self.view()

    def close_link(self) -> dict:
        v = self._vara()
        with self.lock:
            d = self.load()
            d["pinned"] = None
            self.save(d)
        v.disconnect()
        return self.view()

    # ----- VARA -> the channel -----
    def _thread(self, d: dict, call: str) -> list:
        th = d["threads"].setdefault(call, [])
        if len(th) > KEEP:
            del th[:len(th) - KEEP]
        return th

    def _rx_line(self, d: dict, peer: str, data: dict, status: str) -> dict:
        """The chat line of a file that is arriving from `peer`: the one still "receiving" with this name, or a new one."""
        th = self._thread(d, peer)
        it = next((x for x in reversed(th) if x["dir"] == "in" and x.get("kind") == "file"
                   and x["status"] == "receiving" and x.get("name") == data.get("name")), None)
        if it is None:
            it = {"id": uuid.uuid4().hex[:12], "dir": "in", "kind": "file", "name": data.get("name"),
                  "size": data.get("size"), "at": self.clock()}
            th.append(it)
        it.update(status=status, size=data.get("size") or it.get("size"))
        return it

    def _find(self, d: dict, peer: str, kind: str, seq) -> dict | None:
        mid = self.seq_map.get((peer, kind, seq))
        for it in d["threads"].get(peer, []):
            if it["id"] == mid:
                return it
        return None

    def on_event(self, name: str, data: dict):
        data = data or {}
        if name in ("busy", "ptt", "connected", "disconnected", "abort", "link", "cq_heard"):
            if name == "cq_heard":
                self.cont.heard(self.clock())            # a frame just ended, flagged busy or not
            self._air()
        with self.lock:
            d = self.load()
            v = self.m.vara
            # What a link says about itself (its S/N, its speed, a line on it) belongs to the station linked NOW:
            # with no link up, VARA's "SN" before an announcement was credited to the last station linked, which
            # then showed as here again for as long as anyone announced. Only what follows a link's end falls
            # back to the last station.
            last = None if name in LINK_ONLY else self.last_peer
            peer = (data.get("peer") or (v.state().get("peer") if v else None) or last or "").upper() or None
            changed = True
            if name == "cq_heard":
                back = [x for x in reversed(data.get("via") or []) if x][:MAX_DIGIS]
                self._question(d, data.get("call"), self.clock(), back)
                self._heard(d, data.get("call"), "announce", ann_at=self.clock(),
                            **({"sn": data["sn"], "sn_at": self.clock(), "sn_from": "announce"}
                               if data.get("sn") is not None else {}))
                r = d["roster"].get((data.get("call") or "").upper())
                if r is not None:                                # the way its announcement came is a way back to it
                    r["heard_via"] = back
                    self._evidence(r, back, self.clock())
                    if not back and data.get("sn") is not None:
                        r.setdefault("dsn", {}).update(rx=data["sn"], rx_at=self.clock())
                self._guess_ai(d)
                self._reroute_all(d)
            elif name == "here_list" and peer:                     # who the linked station hears (HERE line)
                self._shared(d, peer, data.get("stations") or [])
                self._guess_ai(d)
                self._reroute_all(d)
            elif name == "connected":
                self.linked = True
                self.up_at = self.clock()
                self.last_peer = peer
                self.local = (data.get("local") or "").upper() or None
                try:                                             # the operator is away: Einstein takes this call
                    self.m.cover_begin(self.local, peer, data.get("dir") == "in" or (data.get("dir") is None and self.opened != peer))
                except Exception:  # noqa: BLE001
                    pass
                if self._is_einstein(self.local):
                    for it in d["threads"].get(peer or "", []):  # answers kept since its last link
                        if it.get("by") == "einstein" and it["status"] == "held":
                            if self.clock() - (it.get("at") or 0) < HELD_KEEP_S:
                                it["status"] = "queued"
                            else:                                # an old answer is not sent unasked days later
                                it.update(status="failed", why="kept for 6 hours and not collected")
                self._heard(d, peer, "link")
                if self.opened == peer:                          # our call was answered: that path works
                    self.link_via = list(self.opened_via or [])
                elif data.get("via") is not None:                # it called us: its path, backwards, is ours
                    self.link_via = [x for x in reversed(data.get("via") or []) if x][:MAX_DIGIS]
                else:
                    self.link_via = None
                self._evidence(d["roster"][peer], self.link_via, self.clock(), link=True)
                self._reroute(d, peer)
                if self.opened == peer and self.connect_at:      # how long the call took: part of every file's time
                    d["roster"][peer]["setup_s"] = round(self.clock() - self.connect_at + 3, 1)
                self.activity_at = self.clock()
                self.backoff.pop(peer or "", None)
                self.refused.pop(peer or "", None)
                self.cont.worked("call:" + (peer or ""))
            elif name == "sn" and peer:
                self._heard(d, peer, "link", sn=data.get("sn"), sn_at=self.clock(), sn_from="link")
                if self.link_via == [] and data.get("sn") is not None:   # measured on a direct link: what "good enough" goes by
                    d["roster"][peer].setdefault("dsn", {}).update(rx=data["sn"], rx_at=self.clock())
            elif name == "report" and peer:                      # how that station receives us (vara.py RPT)
                r = d["roster"].get(peer)
                if r is not None:
                    r["they_hear"] = {"sn": data.get("sn"), "rx": data.get("rx"), "tx": data.get("tx"), "at": self.clock()}
                    if self.link_via == [] and data.get("sn") is not None:
                        r.setdefault("dsn", {}).update(tx=data["sn"], tx_at=self.clock())
            elif name == "bitrate" and peer:
                self._heard(d, peer, "link", **{"bps_" + data.get("way", "tx"): data.get("bps")})
            elif name in ("test_started", "file_progress") and peer:
                self.activity_at = self.clock()
            elif name in ("test_done", "test_failed") and peer:
                it = self._find(d, peer, "test", data.get("seq"))
                res = data.get("result")
                if res:
                    res = dict(res, at=self.clock(), setup_s=d["roster"].get(peer, {}).get("setup_s") or SETUP_S)
                    self._heard(d, peer, "link", speed=res)
                if it and it["status"] == "cancelled":
                    it = None
                if it:
                    it.update(status="delivered" if res else "failed", why=data.get("why") if not res or res.get("partial") else None)
                    if res:
                        it["result"] = {k: res.get(k) for k in ("bytes", "s", "bps", "late_bps", "level", "modem_bps",
                                                                "sn", "partial")}
                        it["est"] = [[n, round(estimate_s(res, n))] for n in EST_SIZES]
                self.activity_at = self.clock()
            elif name == "test_received" and peer:
                self._heard(d, peer, "link", speed_rx={"bps": data.get("bps"), "bytes": data.get("bytes"),
                                                       "s": data.get("s"), "at": self.clock()})
                self._thread(d, peer).append({"id": uuid.uuid4().hex[:12], "dir": "in", "kind": "test",
                                              "at": self.clock(), "status": "received",
                                              "result": {"bytes": data.get("bytes"), "s": data.get("s"),
                                                         "bps": data.get("bps")}})
                self.activity_at = self.clock()
            elif name == "chat" and peer:
                self._heard(d, peer, "link")
                to_e = self._is_einstein(self.local)
                if not to_e:
                    d["roster"][peer]["unread"] = d["roster"][peer].get("unread", 0) + 1
                q = self._re_of(d["threads"].get(peer, []), ref=data.get("re")) if data.get("re") else None
                if q and (d["roster"].get(peer) or {}).get("ai"):
                    q["auto"] = True                             # an AI station's answer to our question
                self._thread(d, peer).append(dict({"id": uuid.uuid4().hex[:12], "dir": "in", "kind": "chat",
                                                   "text": data.get("text"), "at": self.clock(), "status": "received"},
                                                  **({"to": "einstein"} if to_e else {}), **({"re": q} if q else {})))
                asked = d["threads"][peer][-1]["id"]            # what Einstein's answer is a reply to
                r = d["roster"][peer]
                r.pop("working_until", None)
                self.activity_at = self.clock()
                if to_e:
                    self.save(d)
                    e = self.m.einstein()
                    threading.Thread(target=e.on_chat, args=(self.m.rid, peer, data.get("text"), self._einstein_send(peer, asked)),
                                     daemon=True, name="einstein-in").start()
                    return
            elif name == "handshake" and peer:
                self._heard(d, peer, "link")
                self._learn_ai(d, peer, data.get("caps") or [])
            elif name == "auth" and peer:
                if self._is_einstein(self.local):
                    self.m.einstein().on_auth(self.m.rid, peer, data.get("token"))
                changed = False
            elif name == "loc" and peer:
                if self._is_einstein(self.local):
                    self.m.einstein().on_loc(self.m.rid, peer, data.get("grid"))
                changed = False
            elif name == "peer_working" and peer:
                self._heard(d, peer, "link", working_until=self.clock() + min(180, int(data.get("s") or 30)))
                self.activity_at = self.clock()
            elif name == "file_receiving" and peer:              # a file is arriving: its line in the chat, with progress
                self._heard(d, peer, "link")
                self._rx_line(d, peer, data, status="receiving")
                self.activity_at = self.clock()
            elif name == "file_received" and peer:
                self._heard(d, peer, "link")
                d["roster"][peer]["unread"] = d["roster"][peer].get("unread", 0) + 1
                it = self._rx_line(d, peer, data, status="received")
                it["name"] = Path(data["path"]).name if data.get("path") else data.get("name")
                if it.get("at"):
                    it["took_s"] = round(self.clock() - it["at"], 1)
                    _file_bps(it)
                self.activity_at = self.clock()
                mp = getattr(self.m.st, "maps", None)
                if data.get("path") and mp is not None and mp.is_map(it["name"]):   # a map: on the dashboard map (maps.py)
                    it["map"] = True
                    asked = self._asked(d, peer)                  # it answers what we wrote: on the map by itself
                    threading.Thread(target=mp.intake, args=(data["path"], peer, asked), daemon=True,
                                     name="map-in").start()
            elif name == "file_rejected" and peer:               # a file that was arriving and did not: say so in the log
                self._heard(d, peer, "link")
                it = self._rx_line(d, peer, data,
                                   status="cancelled" if data.get("why") == "you cancelled it" else "failed")
                it.update(done=data.get("done"), why=data.get("why"))
                if it["status"] == "cancelled":                  # tell the sender it was you, not the link: a note
                    self._thread(d, peer).append({               # that goes over a short link of its own
                        "id": uuid.uuid4().hex[:12], "dir": "out", "at": self.clock(), "status": "queued", "tries": 0,
                        "kind": "note", "note": "rxcancel", "name": data.get("name"),
                        "done": int(data.get("done") or 0), "size": int(data.get("size") or 0)})
                self.activity_at = self.clock()
            elif name == "rx_cancelled" and peer:                # ... and at the sender: that file's line says so
                size, done = int(data.get("size") or 0), int(data.get("done") or 0)
                why = (f"cancelled by the operator at {peer} after {100 * done // max(1, size)}% had arrived: "
                       f"not a link failure")
                it = next((x for x in reversed(d["threads"].get(peer, [])) if x["dir"] == "out" and x.get("kind") == "file"
                           and x.get("name") == data.get("name") and x["status"] in ("failed", "sending")), None)
                if it:
                    it.update(status="failed", why=why, cancelled_by=peer)
                else:
                    self._thread(d, peer).append({"id": uuid.uuid4().hex[:12], "dir": "in", "kind": "chat",
                                                  "at": self.clock(), "status": "received",
                                                  "text": f"{data.get('name')}: {why}"})
                self.activity_at = self.clock()
            elif name in ("file_sent", "file_failed") and peer:
                it = self._find(d, peer, "file", data.get("seq"))
                if it and it["status"] != "cancelled" and name == "file_failed" and it.get("by") == "einstein" \
                        and "link closed" in str(data.get("why") or ""):
                    it["status"] = "held"                        # Einstein's map file: kept for that station's next
                    #                                              link like its answers (2026-12-07: two were lost)
                elif it and it["status"] != "cancelled":
                    it.update(status="delivered" if name == "file_sent" else "failed", why=data.get("why"))
                    if name == "file_sent" and it.get("link_at"):
                        it["took_s"] = round(self.clock() - it["link_at"], 1)
                        _file_bps(it)
                self.activity_at = self.clock()
            elif name == "buffer" and peer and data.get("bytes") == 0:
                for it in d["threads"].get(peer, []):            # VARA's ARQ: the other modem has every byte
                    if it["dir"] == "out" and it["kind"] in ("chat", "note") and it["status"] == "sent":
                        it["status"] = "delivered"
                self.activity_at = self.clock()
            elif name == "disconnected":
                gone = (data.get("peer") or "").upper() or self.opened
                for it in d["threads"].get(gone or "", []):      # a line still "receiving": the link went
                    if it["dir"] == "in" and it["status"] == "receiving":
                        it.update(status="failed", why="the link closed before the file was whole")
                for it in d["threads"].get(gone or "", []):
                    if it["dir"] == "out" and it["status"] in ("sending", "sent") and it["kind"] in ("chat", "note"):
                        it["status"] = "queued"                  # the link went before VARA confirmed it
                    elif it["dir"] == "out" and it["status"] == "sending" and it["kind"] == "test":
                        it.update(status="failed", why="the link closed before the test finished")
                if gone and gone == self.opened and not self.linked:
                    if self.connect_at and self.clock() - self.connect_at < REFUSED_S:
                        # VARA dropped the call at once (no sound card yet, mid-restart): nothing went on the air, so
                        # it is not a try; on the air 2026-12-07 two such drops spent two of a message's three tries
                        self.refused[gone] = self.refused.get(gone, 0) + 1
                        if self.refused[gone] % REFUSED_PER_TRY:
                            self.backoff[gone] = self.clock() + BACKOFF_S
                        else:                                    # ... but VARA refusing for good still ends it
                            self._connecting_failed(d, gone)
                    else:
                        self._connecting_failed(d, gone)         # our call was never answered
                if self._is_einstein(self.local) and gone:
                    try:
                        self.m.einstein().on_disconnected(self.m.rid, gone)
                    except Exception:  # noqa: BLE001
                        pass
                    for it in d["threads"].get(gone, []):        # not sent: kept for its next link to Einstein
                        if it.get("by") == "einstein" and it["status"] in ("queued", "sending"):
                            it["status"] = "held"
                self.opened, self.connect_at, self.linked, self.local = None, None, False, None
                self.opened_via = self.link_via = None
                self.orphan_at = self.up_at = self.closing_at = None
                self.buf_last = self.buf_at = None
                self.m.cover_peer = None
                if d.get("pinned") == gone:
                    d["pinned"] = None
            else:
                changed = False
            if changed:
                self.save(d)

    def _link_failed(self, d: dict, call: str, now: float):
        """A link that came up and passed nothing (DEAD_S, STUCK_S): that way counts as failed, like a call with no
        answer, so Auto tries another way next. On the air 2026-12-18 a link through a relay that could not decode
        the caller was dropped at 124 s, and the next try went through the same relay (the link coming up had just
        made it the way that works)."""
        r = d["roster"].get(call)
        if r is not None and self.link_via is not None:
            r.setdefault("fail", {})[routes.key(self.link_via)] = now
            self._reroute(d, call)

    def _connecting_failed(self, d: dict, call: str) -> bool:
        """A link we asked for never came up: count a try on what waits for that station; give up after TRIES."""
        hit = False
        now, used = self.clock(), list(self.opened_via or [])
        r = d["roster"].get(call)
        waiting = [it for it in d["threads"].get(call, []) if it["dir"] == "out" and it["status"] == "queued"]
        if waiting and all(it.get("kind") == "checkin" for it in waiting):
            for it in waiting:                               # a check-in is one call: the next keep-alive tries again
                it.update(status="failed", why=f"{call} did not answer {routes.label(it.get('via'))}")
            return True
        if r is not None:
            r.setdefault("fail", {})[routes.key(used)] = now
            new = self._reroute(d, call, note=False)
            if waiting and new != used and not any(it.get("rerouted") for it in waiting):
                why = f"no answer {routes.label(used)}: trying {routes.label(new)}"
                for it in waiting:                           # once per message, and not counted as a try
                    it.update(rerouted=True, why=why)
                d["route_note"] = {"call": call, "via": new, "why": why, "at": now}
                self.backoff[call] = now + REROUTE_S
                return True
        for it in d["threads"].get(call, []):
            if it["dir"] == "out" and it["status"] == "queued":
                it["tries"] = it.get("tries", 0) + 1
                hit = True
                if it["tries"] >= TRIES:
                    it.update(status="failed", why=f"{call} did not answer ({TRIES} tries)")
        # tried again after a random time (two stations whose calls collided would collide again after a fixed
        # one), and its next turn is drawn from twice as many slots (contend.py)
        now = self.clock()
        for c in [c for c, t in self.backoff.items() if t <= now]:      # waits that are over no longer count
            del self.backoff[c]
        self.backoff[call] = now + self.cont.failed("call:" + call) * (1 + len([c for c in self.backoff if c != call]))
        return hit

    # ----- the clock: keep-alives, the queue, closing quiet links -----
    @staticmethod
    def _ident(v):
        """Our call after whatever we just sent, and every 9 minutes on an open link (47 CFR 97.119(a); vara.send_id)."""
        try:
            if getattr(v, "id_due", None) and v.id_due():
                return bool(v.send_id())
        except Exception:  # noqa: BLE001
            pass
        return False

    def tick(self):
        v = self.m.vara
        if not v:
            return
        try:
            s = v.state()
        except Exception:  # noqa: BLE001
            return
        if s.get("link") != "up":
            return
        ok, _ = self.m.tx_allowed()
        now = self.clock()
        self._air(now)
        with self.lock:
            d = self.load()
            if not self.swept and s.get("session") == "idle":
                self.swept = True                                # the first idle look after this program started:
                for th in d["threads"].values():                 # what a restart cut off mid-send goes again
                    for it in th:                                # (2026-12-07: a map file stayed "sending" for good)
                        if it["dir"] == "out" and it["status"] in ("sending", "sent") and it.get("kind") in ("chat", "note", "file"):
                            it["status"] = "held" if it.get("by") == "einstein" else "queued"
                self.save(d)
            if d["on"] and ok and not s.get("listening") and s.get("session") == "idle":
                try:
                    v.listen(True)                               # you are back: answer calls again
                except Exception:  # noqa: BLE001
                    pass
            session = s.get("session")
            if session == "connected":
                peer = (s.get("peer") or "").upper()
                local = (s.get("local") or "").upper()
                if self._is_einstein(local):                     # Einstein's link: its own answers only
                    eok = self.m.tx_allowed(f"data:{local}")[0]
                    self._flush(d, v, s, peer, eok, only="einstein")
                    said = self._ident(v)                        # the call just went in: it goes out before a close
                    quiet = now - self.activity_at
                    e = self.m.einstein()
                    if not said and quiet >= EINSTEIN_IDLE_S and not (e and e.busy.get((self.m.rid, peer))) \
                            and not s.get("sending") and not s.get("buffer") and not s.get("receiving"):
                        try:
                            v.disconnect()                       # a link left open with nothing said: let it go
                        except Exception:  # noqa: BLE001
                            pass
                    self.save(d)
                    return
                self._flush(d, v, s, peer, ok, only="operator")
                if (self.opened == peer and self.up_at and s.get("peer_proto") is None and s.get("buffer")
                        and not s.get("receiving")
                        and now - self.up_at > DEAD_S * (1 + len(self.link_via or []))):
                    self.up_at = None
                    self._link_failed(d, peer, now)
                    for it in d["threads"].get(peer, []):        # a try each; the disconnect queues them again
                        if it["dir"] == "out" and it["status"] in ("sending", "sent", "queued"):
                            it["tries"] = it.get("tries", 0) + 1
                            if it["tries"] >= TRIES:
                                it.update(status="failed", why=f"{peer} answered the call but nothing got through "
                                                               f"{routes.label(self.link_via)}")
                    try:
                        v.abort("the other station never answered on the link")
                    except Exception:  # noqa: BLE001
                        pass
                    self.save(d)
                    return
                buf = s.get("buffer") or 0
                if (not buf or self.buf_last is None or buf < self.buf_last or s.get("receiving")
                        or self.buf_at is None):
                    self.buf_at = now
                self.buf_at = max(self.buf_at, min(self.activity_at, now))
                self.buf_last = buf
                if (self.opened == peer and buf
                        and now - self.buf_at > STUCK_S.get(s.get("kind") or "fm", 60) * (1 + len(self.link_via or []))):
                    self.buf_last = self.buf_at = None
                    self._link_failed(d, peer, now)
                    for it in d["threads"].get(peer, []):        # a try each; the disconnect queues them again
                        if it["dir"] == "out" and it["status"] in ("sending", "sent", "queued"):
                            it["tries"] = it.get("tries", 0) + 1
                            if it["tries"] >= TRIES:
                                it.update(status="failed", why=f"the link to {peer} came up but nothing got through "
                                                               f"{routes.label(self.link_via)}")
                    try:
                        v.abort("the link stopped passing anything")
                    except Exception:  # noqa: BLE001
                        pass
                    self.save(d)
                    return
                said = self._ident(v)
                waiting = [it for it in d["threads"].get(peer, []) if it["dir"] == "out" and it["status"] == "queued"]
                others = any(it["dir"] == "out" and it["status"] == "queued"
                             for c, th in d["threads"].items() if c != peer for it in th)
                quiet = now - self.activity_at
                for it in d["threads"].get(peer, []):         # VARA said nothing more, and its buffer is empty
                    if it["status"] == "sent" and not s.get("buffer") and now - it.get("link_at", now) > 30:
                        it["status"] = "delivered"
                unconfirmed = any(it["status"] in ("sent", "sending") for it in d["threads"].get(peer, []))
                idle = quiet >= LINGER_S.get(s.get("kind") or "fm", 20) or (others and quiet >= MIN_QUIET_S)
                if self._ai_owes(d, peer, now):
                    idle = False                                 # an AI station is still working on our question
                # A link that was already up when this program started: VARA kept it through the restart, and the
                # opener forgot it was theirs, so it stayed up for good (2026-11-27, both ends reinstalled mid-link).
                self.orphan_at = (self.orphan_at or now) if not self.linked else None
                orphan = (self.orphan_at is not None and now - self.orphan_at >= ORPHAN_S and quiet >= ORPHAN_S
                          and not s.get("receiving"))
                if (not said and (self.opened == peer and idle or orphan) and d.get("pinned") != peer and not waiting
                        and not unconfirmed and not s.get("sending") and not s.get("buffer")
                        and not s.get("receiving")):             # never under a file that is arriving
                    self.closing_at = self.closing_at or now
                    try:
                        if now - self.closing_at > CLOSE_S * (1 + len(self.link_via or [])):
                            v.abort("the close was not confirmed")   # the far end has it; ours never heard so
                            self.closing_at = None
                        else:
                            v.disconnect()                       # quiet: let the frequency go
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    self.closing_at = None
                self.save(d)
                return
            self.closing_at = None
            if session == "connecting":
                if not self.connect_at and self.abort_at and now - self.abort_at > ABORT_SETTLE_S:
                    self.abort_at = None                 # the modem never said the dropped call ended: it sat
                    try:                                 # "calling" for good and nothing else was ever sent
                        v._ended("no answer")
                    except Exception:  # noqa: BLE001
                        pass
                    return
                hops = len(self.opened_via or [])
                if self.connect_at and now - self.connect_at > CONNECT_TIMEOUT_S * (1 + hops):
                    try:
                        v.abort("no answer")
                    except Exception:  # noqa: BLE001
                        pass
                    if self.opened:
                        self._connecting_failed(d, self.opened)
                    self.opened, self.connect_at = None, None
                    self.abort_at = now
                    self.save(d)
                return
            if self._send_queued(d, v, s, now, ok):             # the announcement's next route
                return
            if self.ann_q:
                return                                           # ... which goes before anything new
            if self._answer(d, v, s, now, ok):                  # "who is here?": our answer
                return
            if self.second_at and now >= self.second_at and not s.get("busy") and ok and d["on"]:
                self.second_at = None                            # our question's second frame
                try:
                    self.announce()
                except Exception:  # noqa: BLE001
                    pass
                return
            if not ok or s.get("busy"):
                if not s.get("busy"):
                    self._einstein_announce(d, v, s, now)        # you left: Einstein may still announce itself
                return                                           # you left, or someone is on the frequency
            nxt = self._next(d, now)
            if nxt and s.get("soundcard_ok") is False:
                return                                           # VARA has no sound card: a call could not go out
            if nxt and s.get("ptt"):
                return                                           # the modem is still keyed (an abort's last burst, an
                #                                                  announcement): the call goes when it stops
            if nxt:
                q = [it for it in d["threads"].get(nxt, []) if it["dir"] == "out" and it["status"] == "queued"]
                checkin = bool(q) and all(it.get("kind") == "checkin" for it in q)
                cls = ("announce" if checkin else
                       "einstein" if q and all(it.get("by") == "einstein" for it in q) else "message")
                if not self._go(cls, now, "call:" + nxt, v):
                    return                                       # its turn on the frequency has not come (contend.py)
                via = (list(q[0].get("via") or []) if checkin
                       else self._reroute(d, nxt))               # a check-in goes by its announce route
                try:
                    v.connect(nxt, via)
                    self.opened, self.connect_at, self.opened_via = nxt, now, via
                except Exception as e:  # noqa: BLE001
                    for it in d["threads"].get(nxt, []):
                        if it["dir"] == "out" and it["status"] == "queued":
                            it["why"] = str(e)
                    self.backoff[nxt] = now + BACKOFF_S
                self.save(d)
                return
            self.cont.keep({"announce", "e_announce", "answer"})     # no call waits: forget their counts
            if d["on"] and now - (d.get("last_announce") or 0) >= d["every_min"] * 60 * self.early:
                if not self._go("announce", now, "announce", v):
                    return
                try:
                    self.announce()
                except Exception:  # noqa: BLE001
                    pass
                return        # announce() saved its own copy of the channel: Einstein's goes on the next tick with
                              # a fresh one (saving this tick's stale copy sent the operator's keep-alive twice,
                              # which every station reads as "Who's here?")
            self._einstein_announce(d, v, s, now)

    def _next(self, d: dict, now: float) -> str | None:
        best = None
        for c, th in d["threads"].items():
            if self.backoff.get(c, 0) > now:
                continue
            q = [it["at"] for it in th if it["dir"] == "out" and it["status"] == "queued"]
            if q and (best is None or min(q) < best[0]):
                best = (min(q), c)
        return best[1] if best else None

    LINK_FILL = re.compile(r"\{(report|sn|rx|tx)\}")

    def link_fill(self, text: str, s: dict, r: dict | None = None) -> str:
        """A message's link fill-ins, put in as it goes out (owner 2026-11-30: the answer to "how copy?" carries
        VARA's own figures for the link): {sn} the signal-to-noise VARA measures on what we receive from them (dB),
        {rx} / {tx} the speed VARA is receiving / sending at now (bit/s), {report} all that is known, in words.
        They are this station's side of the link, as VARA reports them; "?" when VARA has not said yet."""
        if not self.LINK_FILL.search(text or ""):
            return text
        r, b = r or {}, s.get("bitrate") or {}
        sn = s.get("sn") if s.get("sn") is not None else r.get("sn")
        num = lambda x: f"{x:+.1f}".replace("+-", "-") if isinstance(x, (int, float)) else "?"
        nm = getattr(self.m, "name", "VARA")
        parts = ([f"S/N {num(sn)} dB"] if sn is not None else []) \
            + ([f"receiving {b['rx']} bit/s" + (f" ({nm} level {b['rx_level']})" if b.get("rx_level") else "")] if b.get("rx") else []) \
            + ([f"sending {b['tx']} bit/s" + (f" ({nm} level {b['tx_level']})" if b.get("tx_level") else "")] if b.get("tx") else [])
        kind = nm + (" HF" if self.m.cfg().get("kind") == "hf" else " FM")
        vals = {"sn": num(sn) if sn is not None else "?", "rx": str(b.get("rx") or "?"), "tx": str(b.get("tx") or "?"),
                "report": (kind + " here: " + ", ".join(parts)) if parts else f"no {kind} figures yet"}
        return self.LINK_FILL.sub(lambda m: vals[m.group(1)], text)

    def _flush(self, d: dict, v, s: dict, peer: str, ok: bool, only: str = "operator"):
        """Send what waits for the station we are linked to (whoever opened the link). On Einstein's link only
        Einstein's own answers go; on the operator's, only the operator's."""
        if not ok or not peer:
            return
        for it in d["threads"].get(peer, []):
            if it["dir"] != "out" or it["status"] != "queued":
                continue
            if (it.get("by") == "einstein") != (only == "einstein"):
                continue
            try:
                if it["kind"] == "chat":
                    if it.get("by") != "einstein":
                        it["text"] = self.link_fill(it["text"], s, d["roster"].get(peer))[:1000]
                    q = it.get("re")
                    if q and s.get("peer_proto") is None:
                        return                                   # after the handshake: it says whether they show threads
                    threads = s.get("peer_proto") != "raw" and "+RE" in (s.get("peer_caps") or [])
                    if q and not threads and it.get("by") != "einstein" and not it.get("quoted"):
                        # a plain terminal, or an older program: it cannot show a thread, so the words say it
                        it["text"], it["quoted"] = f"> {q['text']}\n{it['text']}"[:4000], True
                    seq = v.send_chat(it["text"], re=q["ref"]) if q and threads else v.send_chat(it["text"])
                    it.update(status="sent", link_at=self.clock())
                    self.seq_map[(peer, "chat", seq)] = it["id"]
                elif it["kind"] == "checkin":
                    if s.get("peer_proto") is None:
                        return                                   # the handshake is the check-in
                    it.update(status="delivered", link_at=self.clock())
                    continue
                elif it["kind"] == "note":
                    if s.get("peer_proto") is None:
                        return                                   # after the handshake
                    if s.get("peer_proto") == "raw":
                        it.update(status="cancelled", why="a plain VARA terminal: no note")
                        continue
                    import urllib.parse
                    v.send_note(f"RXCANCEL {urllib.parse.quote(it.get('name') or 'file', safe='')} "
                                f"{it.get('done', 0)} {it.get('size', 0)}")
                    it.update(status="sent", link_at=self.clock())
                elif it["kind"] == "test":
                    if s.get("sending") or s.get("testing") or s.get("peer_proto") is None:
                        return                                   # after the handshake, and nothing else under way
                    if s.get("peer_proto") == "raw" or "+TEST" not in (s.get("peer_caps") or []):
                        it.update(status="failed", why=f"{peer}'s program has no link test (a plain VARA terminal, "
                                                       f"or an older HAM Sidekick): it needs an update")
                        continue
                    seq = v.link_test(it.get("seconds"))
                    it.update(status="sending", link_at=self.clock())
                    self.seq_map[(peer, "test", seq)] = it["id"]
                    self.activity_at = self.clock()
                    return
                else:
                    if s.get("testing"):
                        return
                    if s.get("sending") or s.get("peer_proto") is None:
                        return                                   # one file at a time; after the handshake
                    if s.get("peer_proto") == "raw":
                        it.update(status="failed", why=f"{peer} runs a plain VARA terminal: files need this program")
                        continue
                    data = (self._files() / it["id"]).read_bytes()
                    seq = v.send_file(name=it["name"], data=data)
                    it.update(status="sending", link_at=self.clock())
                    self.seq_map[(peer, "file", seq)] = it["id"]
                    self.activity_at = self.clock()
                    return
                self.activity_at = self.clock()
            except Exception as e:  # noqa: BLE001
                it["why"] = str(e)
                return

    # ----- Einstein (station/einstein.py) -----
    def _is_einstein(self, local) -> bool:
        """Einstein's link: at its own call, or at the operator's call it covers while the operator is away."""
        try:
            return bool(self.m.einstein_local(local))
        except Exception:  # noqa: BLE001
            return False

    def _einstein_send(self, peer: str, asked: str | None = None):
        """What Einstein puts on the link: queued as its own lines in that station's thread, sent by _flush on this
        link (or kept, "held", for the station's next link if this one has closed)."""
        def send(text=None, name=None, data=None, note=None):
            v = self.m.vara
            s = v.state() if v else {}
            here = (s.get("session") == "connected" and (s.get("peer") or "").upper() == peer
                    and self._is_einstein(s.get("local")))
            if note:
                if here and s.get("peer_proto") == "HSK1":
                    try:
                        v.send_note(note)
                    except Exception:  # noqa: BLE001
                        pass
                return
            with self.lock:
                d = self.load()
                it = {"id": uuid.uuid4().hex[:12], "dir": "out", "at": self.clock(), "status": "queued" if here else "held",
                      "tries": 0, "by": "einstein"}
                if name is not None:
                    from .vara import clean_name
                    it.update(kind="file", name=clean_name(name), size=len(data or b""))
                    f = self._files() / it["id"]
                    f.parent.mkdir(parents=True, exist_ok=True)
                    f.write_bytes(data or b"")
                else:
                    it.update(kind="chat", text=str(text or ""))
                    q = self._re_of(d["threads"].get(peer, []), item_id=asked) if asked else None
                    if q:
                        it["re"] = dict(q, auto=True)             # an answer is a reply to its question (not one made on purpose)
                self._thread(d, peer).append(it)
                if here:
                    s = v.state()
                    self._flush(d, v, s, peer, self.m.tx_allowed(f"data:{s.get('local')}")[0], only="einstein")
                    self.activity_at = self.clock()
                self.save(d)
        return send

    def _learn_ai(self, d: dict, peer: str, caps: list):
        """What a station's handshake says about AI stations: "+AI +OF=<call> +NAME=<name>" (it is one) or
        "+AI=<call>" (its operator's Einstein answers at that call). Then, as the asker: prove we are its operator."""
        r = d["roster"].get(peer)
        if r is None:
            return
        kv = {}
        for c in caps:
            k, _, val = str(c).lstrip("+").partition("=")
            kv[k.upper()] = val
        r["shook"] = True                        # it has said what it is: no more guessing (_guess_ai)
        from .vara import CALL_RE as _CALL
        dg = str(kv.get("DIGI") or "").upper()   # "+DIGI=<call>": it relays links for others at that call (routes.py)
        if dg and _CALL.match(dg):
            r["digi"] = dg
        else:
            r.pop("digi", None)
        if (r.get("ai") or {}).get("guess"):
            r.pop("ai", None)
        if "AI" in kv and not kv["AI"]:
            r["ai"] = {"of": kv.get("OF") or None, "name": (kv.get("NAME") or "AI").replace("_", " ").title()}
            if "COVER" in kv:                    # an operator's own call, answered by its AI while the operator is away
                r["ai"].update(cover=True, of=None)
            elif "COVERS" not in kv:             # the assistant at its own call, not answering its operator's call:
                p = d["roster"].get(kv.get("OF") or "")           # what an earlier link said about that call is over
                if p is not None and (p.get("ai") or {}).get("cover"):
                    p.pop("ai", None)
        elif (r.get("ai") or {}).get("cover"):
            r.pop("ai", None)                    # the operator is back at that call
        if kv.get("AI"):
            from .vara import CALL_RE
            ac, _, an = kv["AI"].partition(":")      # "+AI=<call>:<its name>" (the name since 2026-11-30)
            ac, an = ac.upper(), an.replace("_", " ").strip().title()[:20]
            if CALL_RE.match(ac):
                r["einstein"] = ac
                a = d["roster"].setdefault(ac, {"call": ac, "first_at": self.clock(), "unread": 0, "heard_at": None})
                if not a.get("ai") or a["ai"].get("guess"):
                    a["ai"] = {"of": peer, "name": an or "AI"}
                elif an and a["ai"].get("of") == peer:
                    a["ai"]["name"] = an
        nonce = kv.get("NONCE")
        if "AI" in kv and nonce and not kv["AI"]:
            from .einstein import base, owner_token
            mine = self.m.call()
            e = self.m.einstein()
            key = e.owner_key() if e is not None else None
            if key and base(peer) == base(mine):
                try:
                    self.m.vara.send_note(f"AUTH {owner_token(key, nonce, mine)}")
                    r["owner"] = True
                except Exception:  # noqa: BLE001
                    pass
        if "AI" in kv and not kv["AI"] and d.get("share_loc", True):
            # An AI station answers "near me" for where the ASKER is (owner 2026-11-25: an operator with no internet
            # asks the other station's Einstein for what they cannot get): tell it this station's grid square.
            op = (getattr(self.m.st, "_saved", lambda: {})() or {}).get("operator") or {}
            g = str(op.get("grid") or "").strip()
            if re.fullmatch(r"[A-Ra-r]{2}\d{2}([A-Xa-x]{2})?", g):
                try:
                    self.m.vara.send_note(f"LOC {g.upper()}")
                except Exception:  # noqa: BLE001
                    pass

    def _ai_owes(self, d: dict, peer: str, now: float) -> bool:
        r = d["roster"].get(peer) or {}
        if not r.get("ai"):
            return False
        if (r.get("working_until") or 0) > now:
            return True
        # Every question still waiting for its own answer, not only the last one: on the air 2026-12-07 two questions
        # went in one link, the first answer closed it, and the second answer and its map file were lost in the
        # other modem's buffer. An answer names its question (RE); one without a name answers the oldest open one.
        th = d["threads"].get(peer, [])
        # timed from when a question went OUT (link_at), not when it was queued: on the air 2026-12-07 a question
        # queued 40 min before its link counted as long overdue, and the link closed 3 s before the answer and its map
        sent = lambda it: it.get("link_at") or it["at"]  # noqa: E731
        qs = [it for it in th if it["dir"] == "out" and it.get("kind") == "chat" and it["status"] in ("sent", "delivered")
              and now - sent(it) < AI_WAIT_S]
        if not qs:
            return False
        qs.sort(key=sent)
        open_ = [q["id"] for q in qs]
        for it in th:
            if it["dir"] != "in" or it.get("kind") != "chat" or it["at"] < sent(qs[0]):
                continue
            rid = (it.get("re") or {}).get("id")
            if rid in open_:
                open_.remove(rid)
            elif not rid and open_:
                open_.pop(0)
        return bool(open_)

    def _einstein_announce(self, d: dict, v, s: dict, now: float):
        e = self.m.einstein()
        if e is None or s.get("session") != "idle" or s.get("busy"):
            return
        try:
            if not e.answering(self.m.rid) or not e.rules(self.m.rid)["announce"][0]:
                return
            if now - (d.get("e_last_announce") or 0) < d["every_min"] * 60 * self.early:
                return
            if not self._go("announce", now, "e_announce", v):
                return
            self._einstein_frames(d, v, e, now, False)
            self.early = self.cont.early(1.0)
        except Exception:  # noqa: BLE001
            pass

    def _einstein_frames(self, d: dict, v, e, now: float, ask: bool, extra=()):
        """The assistant's announcement at its own call, by the same routes as the operator's."""
        n = int(d.get("e_ann_n") or 0)
        paths = self._paths(d, n, ask, extra)
        call = e.call(self.m.rid)
        v.cq(paths[0], call=call)
        d["e_last_announce"], d["e_ann_n"] = now, n + 1
        self._queue_frames(paths[1:], call, paths[0], now)
        self.save(d)

    # ----- the view -----
    def _einstein_view(self):
        e = self.m.einstein()
        try:
            return e.state(self.m.rid) if e is not None else None
        except Exception:  # noqa: BLE001
            return None

    def summary(self) -> dict:
        """For the radio card: on the channel or not, who is here or quiet, unread messages (owner 2026-11-18: "I don't
        see anything on the dashboard ... radio column showing that a station has announced")."""
        d = self.load()
        now = self.clock()
        ros = [{"call": c, "state": self.presence(r, d["every_min"], now), "heard_at": r.get("heard_at"),
                "unread": r.get("unread", 0)} for c, r in d["roster"].items() if r.get("heard_at")]
        self._through_ai(ros, d["roster"])
        ros = [r for r in ros if r["state"] != "gone"]
        ros.sort(key=lambda r: (r["state"] != "here", -(r["heard_at"] or 0)))
        return {"on": d["on"], "stations": ros[:8], "more": max(0, len(ros) - 8),
                "unread": sum(r.get("unread", 0) for r in d["roster"].values())}

    def view(self) -> dict:
        d = self.load()
        now = self.clock()
        v = self.m.vara
        s = v.state() if v else {}
        roster = []
        mine = self._mine()
        for c, r in d["roster"].items():
            th = d["threads"].get(c, [])
            sp = r.get("speed")
            ch = routes.choose(d, r, now, mine)
            r = dict(r, est=[[n, round(estimate_s(sp, n))] for n in EST_SIZES] if sp else None, via=ch["via"],
                     via_by="you" if not ch["auto"] else ("heard" if ch["via"] else None),
                     route_view={"via": ch["via"], "auto": ch["auto"], "why": ch["why"],
                                 "options": [{"via": x, "why": w} for x, w in routes.relays(d, r, now, mine)],
                                 "direct": routes.direct_state(r, now, bool(ch["via"]), float(d.get("direct_min_sn", routes.MIN_SN)))[0],
                                 "speeds": {k: (x or {}).get("bps") for k, x in
                                            dict(r.get("speeds") or {}, **({routes.key(r.get("via")): sp} if sp else {})).items() if x}})
            th = [it for it in th if it.get("kind") != "checkin"]
            roster.append(dict(r, state=self.presence(r, d["every_min"], now) if r.get("heard_at") else "unheard",
                               age_s=round(now - r["heard_at"]) if r.get("heard_at") else None,
                               linked=(s.get("session") == "connected" and (s.get("peer") or "").upper() == c),
                               waiting=sum(1 for it in th if it["dir"] == "out" and it["status"] in ("queued", "sent")),
                               failed=sum(1 for it in th if it["dir"] == "out" and it["status"] == "failed")))
        self._through_ai(roster, d["roster"])
        by = {r["call"]: r for r in roster}
        for r in roster:
            r["working_s"] = max(0, round((r.get("working_until") or 0) - now))
            par = by.get((r.get("ai") or {}).get("of") or "")
            if par and r["state"] in ("unheard", "gone") and par["state"] in ("here", "quiet"):
                r["state"] = par["state"]                         # an AI station is where its operator's station is
        order = {"here": 0, "quiet": 1, "unheard": 2, "gone": 3}
        roster.sort(key=lambda r: (not r["linked"], order[r["state"]], -(r.get("heard_at") or 0), r["call"]))
        nxt = None
        if d["on"]:
            nxt = max(0, round((d.get("last_announce") or 0) + d["every_min"] * 60 - now))
        op = (getattr(self.m.st, "_saved", lambda: {})() or {}).get("operator") or {}
        asked = d.get("asked_at")
        ask = None
        if asked and now - asked < 30 * 60:              # "Who's here?": who answered since (heard after the question)
            ask = {"at": asked, "open_s": max(0, round(asked + ANSWER_FIRST_S[self._kind()] + ANSWER_SLOTS
                                                       * ANSWER_SLOT_S[self._kind()] - now)),
                   "answered": sorted(c for c, r in d["roster"].items() if (r.get("ann_at") or 0) > asked)}
        return {"on": d["on"], "every_min": d["every_min"], "next_announce_s": nxt, "presets": d["presets"], "ask": ask,
                "turns": self.cont.view(now),
                "asks": d.get("asks") or [], "asks_max": ASKS_MAX, "share_loc": d.get("share_loc", True),
                "pinned": d.get("pinned"), "roster": roster,
                "announce_via": next((rt["via"] for rt in d["routes"] if rt.get("via") and rt.get("on", True)), []),
                "routes": d["routes"], "relays": routes.known_relays(d), "my_relays": d.get("relays") or [],
                "route_note": (d.get("route_note") if now - ((d.get("route_note") or {}).get("at") or 0) <= 600 else None),
                "direct_min_sn": float(d.get("direct_min_sn", routes.MIN_SN)), "max_routes": routes.MAX_ROUTES,
                "ardop": self._ardop(),
                "testing": s.get("testing"), "bitrate": s.get("bitrate"),
                "threads": {c: [it for it in th if it.get("kind") != "checkin"][-120:] for c, th in d["threads"].items()},
                "me": {"call": self.m.call(), "name": op.get("name") or "", "grid": op.get("grid") or ""},
                "local": s.get("local"),
                "einstein": self._einstein_view(),
                "linger_s": LINGER_S.get(s.get("kind") or self.m.cfg().get("kind", "fm"), 20)}
