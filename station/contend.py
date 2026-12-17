"""Taking turns on a shared frequency: a random short wait after it clears.

Stations that all waited for the same transmission to end would otherwise all key up together when it does (owner
2026-12-17: "they will all want to transmit at the same time resulting in collisions"). The method is the one packet
radio and wireless networks use (carrier sense with a random back-off):

- A frequency that has been clear for LONG (the longest wait anyone could have drawn) is taken at once: nothing waits
  on a quiet channel.
- Otherwise the station draws a random number of slots for what it wants to send and counts them down while the
  frequency stays clear, starting BASE after it cleared (the pause between the bursts of a link in progress is
  shorter than BASE, so a third station does not start in the middle of one).
- The count pauses when someone else transmits and goes on from where it was at the next clear moment: the station
  that has waited longest tends to go next, and nobody is starved.
- More urgent traffic draws from fewer slots (WINDOWS). A call that got no answer draws from twice as many the next
  time (a collision is the likely cause), up to MAX_SLOTS.

A slot is longer than the time it takes the other stations to notice that one has keyed up (its transmitter's
delay, the modem's leader and the listeners' busy detectors), so the station with the next number hears the first
and holds. Two stations that cannot hear each other gain nothing from this; only the random retry helps them.

The figures are by modem; those for ARDOP FM were measured on the air (below, and docs/VARA.md "Taking turns").
Pure: no modem, no clock of its own. varachan.py feeds it what the modem says and asks it when to send.
"""
from __future__ import annotations

import random
import threading

# By modem and band ("fm", "hf": VARA; "ardop-fm", "ardop-hf"). Measured 2026-12-17 on five stations on one 70 cm FM
# frequency, ARDOP FM (ARDOP_Win), from the modems' own PTT and BUSY lines, the PCs' clocks corrected against one
# time server: command to transmitter keyed 0.04 to 0.26 s on three PCs and up to 0.63 s on a small gateway PC running
# six modems; keyed to BUSY at the other stations 0.23 to 0.44 s; and the TNC holds BUSY for 5.0 to 5.4 s after a
# signal ends, the same at every station. So an ARDOP FM slot is 1.3 s (the worst case seen, 1.07 s, plus this
# program's 0.1 s timer and a margin).
# VARA FM, the same day, two stations: command to keyed 0.07 to 0.37 s (twice over 1.1 s: VARA holds a frame while its
# own detector says BUSY); another station's frame flagged BUSY in 0.13 to 0.62 s (an ARDOP frame at the slow end;
# ARDOP's detector flags a VARA frame in 0.3 s); BUSY held 1.0 to 1.8 s after a signal. Its detector also says BUSY
# for about 1.45 s every few seconds on an open squelch with nobody sending. So the VARA FM slot is 1.5 s (worst
# ordinary case 1.0 s plus the timer and a margin). A decoded announcement counts as a transmission in any case
# (heard()). HF figures are estimates (not measured).
# A station whose only detector is VARA FM's (no ARDOP modem beside it) never sees a long silence on an open squelch:
# there (Contention.noisy), past MAX_WAIT_S a waiting transmission goes at the next moment the frequency has been
# clear for LATE_GAP_S. That station gives up the protection of the gap; one with ARDOP's detector never does.
# One slot size for every station on a band, whatever its modem: stations count the same slots from the same moment
# (the end of the last signal plus 11 s), or the slots separate nothing. On the air 2026-12-17 a VARA modem counting
# 10 s + 1.5 s slots and an ARDOP modem counting 6 s + 1.3 s slots keyed up 0.5 s apart. 1.8 s = the worst chain
# measured (command to keyed 0.63 s, keyed to BUSY elsewhere 0.44 s, the 0.1 s timer) plus the 0.4 s by which two
# stations' detectors differ in letting go, and a margin.
SLOT_S = {"fm": 1.8, "hf": 2.5, "ardop-fm": 1.8, "ardop-hf": 2.5}   # longer than key-up to "busy" at the others
# The gap after the frequency clears, before a slot counts: longer than the longest silence inside a link, or a
# third station starts in the middle of one. Measured 2026-12-17 from both ends' PTT lines: an ARDOP FM link is
# never silent for more than 3.3 s (the TNC's own 5 s BUSY hold covers that), but a VARA FM link with nothing to
# send is silent for 10.0 s at a time, between its own keep-alive bursts. On the air a call went out in such a
# silence and two links ran on top of each other for 20 s. A station cannot tell which modem the others use, so
# every FM station waits out a VARA FM link's silence: 10 s after VARA's detector lets go (1 to 2 s after a
# signal), 6 s after ARDOP's (5 s after a signal).
BASE_S = {"fm": 10.0, "hf": 10.0, "ardop-fm": 6.0, "ardop-hf": 6.0}
BLIP_S = 0.25                          # a "busy" shorter than this is noise: the frequency counts as having stayed clear
LATE_GAP_S = 1.0                       # past MAX_WAIT_S: the frequency clear for this long is enough
QUIET_S: dict = {}                     # a longer gap for one kind of traffic (none now: the gap covers an idle link)
WINDOWS = {                            # slots drawn from lo..hi, by what is to be sent
    "message": (0, 3),                 # an operator's message: a call to a station
    "einstein": (2, 5),                # the assistant's own call back with an answer
    "answer": (0, 5),                  # our answer to "Who's here?"
    "announce": (4, 11),               # a keep-alive: the least urgent
}
MAX_WAIT_S = {"message": 30.0, "einstein": 40.0, "answer": 40.0, "announce": 90.0}
MAX_SLOTS = 16
RETRY_S = (20.0, 45.0)                 # a call that got no answer is tried again after a random time in this range
EARLY = 0.10                           # a keep-alive goes up to this fraction of its interval early (never late)


def base_s(kind: str, cls: str = "message") -> float:
    """The gap after the frequency clears, before a slot of this kind of traffic counts."""
    return max(BASE_S[kind], QUIET_S.get(cls, {}).get("hf" if kind.endswith("hf") else "fm", 0.0))


def long_s(kind: str, cls: str = "message") -> float:
    """Clear this long: nobody can still be counting slots, so a transmission goes at once."""
    return base_s(kind, cls) + MAX_SLOTS * SLOT_S[kind]


class Contention:
    enabled = True                     # False (the older tests, which step a made-up clock): nothing ever waits

    def __init__(self, kind=lambda: "fm", rng: random.Random | None = None):
        self.kind = kind
        self.noisy = lambda: False             # this station's detector gives false alarms (VARA FM alone): MAX_WAIT_S
        self.rng = rng or random.Random()
        self.lock = threading.Lock()
        self.clear_at: float | None = None     # when the frequency last became clear; None: busy, or not known yet
        self.busy_at = 0.0                     # when it last became busy, and what clear_at was then (a blip)
        self.was_clear_at: float | None = None
        self.seen = False                      # air() has been told something
        self.pend: dict[str, dict] = {}        # key -> {"left": seconds of clear time still to wait, "since": t}
        self.fails: dict[str, int] = {}        # key -> calls in a row with no answer (widens the draw)
        self.log: list[dict] = []              # the last draws, for the modem's Diagnostics and the tests on air

    # ----- what the modem says -----
    def air(self, busy: bool, now: float):
        """The frequency as this station hears it now: busy = someone is sending, we are, or a link is up here."""
        with self.lock:
            if not self.seen and not busy:                 # the first look: taken as clear for long (the modem
                self.clear_at = now - 2 * long_s(self.kind())  # has been starting for longer than that)
            self.seen = True
            if busy:
                if self.clear_at is not None:
                    slot = SLOT_S[self.kind()]
                    for p in self.pend.values():           # the count stops where it is, in WHOLE slots: a part
                        start = self.clear_at + base_s(self.kind(), p["cls"])      # of a slot left over would put
                        done = max(0.0, now - max(start, p["since"]))              # this station between the
                        p["left"] = max(0.0, p["left"] - slot * int((done + 1e-6) / slot))   # others' slots (on
                        p["since"] = now                   # the air: a keep-alive paused three times keyed up 0.36 s
                    #                                        after another station's call)
                    self.busy_at, self.was_clear_at = now, self.clear_at
                    self.clear_at = None
            elif self.clear_at is None:
                blip = self.was_clear_at is not None and now - self.busy_at < BLIP_S
                self.clear_at = self.was_clear_at if blip else now     # a few ms of "busy" (VARA on noise): not a
                for p in self.pend.values():                           # transmission, the gap does not start again
                    p["since"] = now

    def heard(self, now: float):
        """A frame was just decoded (an announcement): a transmission ended now, whether or not the modem's detector
        ever said BUSY for it (VARA FM often does not for another station's announcement frame)."""
        self.air(True, now)
        with self.lock:
            self.busy_at = now - 2 * BLIP_S              # not a blip
        self.air(False, now)

    # ----- may it go -----
    def window(self, cls: str, key: str) -> tuple[int, int]:
        lo, hi = WINDOWS[cls]
        n = self.fails.get(key, 0)
        return lo, min(MAX_SLOTS, (hi + 1) * 2 ** n - 1)

    def go(self, cls: str, now: float, key: str | None = None) -> bool:
        """True when `key` (default: the class) may transmit now. Draws its wait the first time it is asked on a
        frequency that has not been clear for long."""
        key = key or cls
        k = self.kind()
        if not self.enabled:
            return True
        with self.lock:
            if self.clear_at is None:
                if key not in self.pend:
                    self._draw(cls, key, now)
                return False
            p = self.pend.get(key)
            if p is None:
                if now - self.clear_at >= long_s(k, cls):
                    return True                            # a quiet frequency: no wait
                p = self._draw(cls, key, now)
            base = base_s(k, p["cls"])
            start = max(self.clear_at + base, p["since"])
            late = (self.noisy() and now - p["drawn"] >= MAX_WAIT_S[p["cls"]]
                    and now - self.clear_at >= min(base, LATE_GAP_S))
            if late or now - start >= p["left"] - 1e-6:
                self.pend.pop(key, None)
                self.log = (self.log + [{"at": now, "key": key, "cls": cls, "slots": p["slots"],
                                         "waited": round(now - p["drawn"], 2)}])[-40:]
                return True
            return False

    def _draw(self, cls: str, key: str, now: float) -> dict:
        lo, hi = self.window(cls, key)
        n = self.rng.randint(lo, hi)
        p = {"left": n * SLOT_S[self.kind()], "since": now, "slots": n, "drawn": now, "cls": cls}
        self.pend[key] = p
        return p

    def due(self, now: float) -> float | None:
        """When the earliest waiting transmission may go if the frequency stays clear (the fast timer looks then).
        None: nothing waits, or the frequency is busy."""
        with self.lock:
            if self.clear_at is None or not self.pend:
                return None
            def one(p):
                base = self.clear_at + base_s(self.kind(), p["cls"])
                due = max(base, p["since"]) + p["left"]
                if self.noisy():
                    due = min(due, max(self.clear_at + min(base_s(self.kind(), p["cls"]), LATE_GAP_S),
                                       p["drawn"] + MAX_WAIT_S[p["cls"]]))
                return due
            return min(one(p) for p in self.pend.values())

    def drop(self, key: str):
        with self.lock:
            self.pend.pop(key, None)

    def keep(self, keys):
        """Forget the waits of what is no longer to be sent."""
        with self.lock:
            for k in [k for k in self.pend if k not in keys]:
                self.pend.pop(k)

    # ----- calls that got no answer -----
    def failed(self, key: str) -> float:
        """A call got no answer: the next draw for it is from twice as many slots. Returns the random time to wait
        before trying again."""
        with self.lock:
            self.fails[key] = min(4, self.fails.get(key, 0) + 1)
            return self.rng.uniform(*RETRY_S) if self.enabled else 30.0

    def worked(self, key: str):
        with self.lock:
            self.fails.pop(key, None)

    def early(self, every_s: float) -> float:
        """A keep-alive interval, shortened by a random part so that stations started together drift apart."""
        return every_s * (1.0 - self.rng.uniform(0.0, EARLY)) if self.enabled else every_s

    def pick(self, n: int, fixed: int = 0) -> int:
        """One of n slots at random."""
        return self.rng.randrange(n) if self.enabled else fixed % n

    def view(self, now: float) -> dict:
        with self.lock:
            k = self.kind()
            return {"clear_for": None if self.clear_at is None else round(now - self.clear_at, 1),
                    "slot_s": SLOT_S[k], "base_s": BASE_S[k],
                    "waiting": [{"key": key, "slots": p["slots"], "left": round(p["left"], 1)}
                                for key, p in self.pend.items()],
                    "last": self.log[-5:]}
