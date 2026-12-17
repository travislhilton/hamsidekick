"""Taking turns on a shared frequency (station/contend.py; owner 2026-12-17: stations that all waited for the same
transmission "will all want to transmit at the same time resulting in collisions")."""
import random

import pytest

from station import awake, contend
from station.contend import BASE_S, SLOT_S, Contention, long_s
from tests.test_varachan import _chan


class Rng:
    """Draws what the test says."""

    def __init__(self, slots=0, frac=0.0):
        self.slots, self.frac = slots, frac

    def randint(self, lo, hi):
        return max(lo, min(hi, self.slots))

    def randrange(self, n):
        return self.slots % n

    def uniform(self, a, b):
        return a + (b - a) * self.frac


@pytest.fixture
def turns(monkeypatch):
    monkeypatch.setattr(Contention, "enabled", True)


def test_a_quiet_frequency_is_taken_at_once(turns):
    c = Contention(rng=Rng(slots=3))
    c.air(False, 100.0)                                  # the first look: taken as clear for long
    assert c.go("message", 100.0) and not c.pend
    c.air(True, 200.0)
    c.air(False, 210.0)
    assert c.go("message", 210.0 + long_s("fm"))         # clear for long again: no draw, no wait


def test_after_it_clears_each_station_waits_its_own_slots(turns):
    a, b = Contention(rng=Rng(slots=1)), Contention(rng=Rng(slots=3))
    for c in (a, b):
        c.air(False, 0.0)
        c.air(True, 100.0)                               # someone is sending: both have a message waiting
        assert not c.go("message", 105.0)
        c.air(False, 110.0)
    t_a = 110.0 + BASE_S["fm"] + 1 * SLOT_S["fm"]
    t_b = 110.0 + BASE_S["fm"] + 3 * SLOT_S["fm"]
    assert not a.go("message", t_a - 0.1) and a.go("message", t_a)
    assert a.due(t_a) is None and b.due(t_a) == pytest.approx(t_b)
    b.air(True, t_a + 0.5)                               # b hears a key up, half a second later
    assert not b.go("message", t_b)                      # ... and holds


def test_the_count_pauses_and_goes_on_from_where_it_was(turns):
    c = Contention(rng=Rng(slots=3))
    c.air(False, 0.0)
    c.air(True, 100.0)
    assert not c.go("message", 100.0)
    c.air(False, 110.0)
    c.air(True, 110.0 + BASE_S["fm"] + 2 * SLOT_S["fm"])     # two of its three slots counted, then another station
    left = c.pend["message"]["left"]
    assert left == pytest.approx(SLOT_S["fm"])
    c.air(False, 140.0)
    t = 140.0 + BASE_S["fm"] + SLOT_S["fm"]
    assert not c.go("message", t - 0.1) and c.go("message", t)
    assert c.log[-1]["slots"] == 3


def test_a_paused_count_keeps_whole_slots_so_stations_stay_a_slot_apart(turns):
    """On the air 2026-12-17: a keep-alive whose count had been paused three times had a fraction of a slot left
    and keyed up 0.36 s after another station's call."""
    c = Contention(kind=lambda: "ardop-fm", rng=Rng(slots=10))
    s, b = SLOT_S["ardop-fm"], BASE_S["ardop-fm"]
    c.air(False, 0.0)
    c.air(True, 100.0)
    assert not c.go("announce", 100.0)
    c.air(False, 110.0)
    c.air(True, 110.0 + b + 3 * s + 0.7)                 # another station took the fourth slot; we noticed 0.7 s in
    assert c.pend["announce"]["left"] == pytest.approx(7 * s)    # three whole slots counted, not 3.4
    c.air(False, 150.0)
    c.air(True, 150.0 + b + 2 * s + 1.7)
    assert c.pend["announce"]["left"] == pytest.approx(5 * s)
    c.air(False, 200.0)
    assert c.due(200.0) == pytest.approx(200.0 + b + 5 * s)      # on a slot boundary from this clear moment


def test_the_pause_inside_a_link_is_not_a_clear_frequency(turns):
    c = Contention(rng=Rng(slots=0))
    c.air(False, 0.0)
    c.air(True, 100.0)
    c.air(False, 103.0)                                  # between two bursts of someone's link
    assert not c.go("message", 103.0 + BASE_S["fm"] - 0.2)   # zero slots drawn, and still it waits BASE
    c.air(True, 103.0 + BASE_S["fm"] - 0.1)
    assert not c.go("message", 110.0)


def test_a_few_milliseconds_of_busy_is_noise_and_does_not_start_the_gap_again(turns):
    c = Contention(rng=Rng(slots=1))
    c.air(False, 0.0)
    c.air(True, 100.0)
    assert not c.go("message", 100.0)
    c.air(False, 110.0)
    c.air(True, 111.0)                                   # VARA on noise: BUSY ON and OFF 5 ms apart
    c.air(False, 111.005)
    t = 110.0 + BASE_S["fm"] + SLOT_S["fm"]
    assert c.clear_at == 110.0 and c.go("message", t + 0.01)


def test_ardop_fm_uses_its_measured_slot_and_short_gap(turns):
    c = Contention(kind=lambda: "ardop-fm", rng=Rng(slots=2))
    c.air(False, 0.0)
    c.air(True, 100.0)
    assert not c.go("message", 100.0)
    c.air(False, 110.0)
    assert SLOT_S["ardop-fm"] == SLOT_S["fm"] == 1.8 and BASE_S["ardop-fm"] == 6.0 and BASE_S["fm"] == 10.0
    assert not c.go("message", 119.5) and c.go("message", 119.6)


def test_every_station_on_the_frequency_counts_the_same_slots(tmp_path, turns):
    """On the air 2026-12-17: a VARA modem (10 s + 1.5 s slots) and an ARDOP modem (6 s + 1.3 s slots) keyed up
    0.5 s apart. The slot is one size for a band, and each gap ends 11 s after the last signal."""
    assert SLOT_S["fm"] == SLOT_S["ardop-fm"] and SLOT_S["hf"] == SLOT_S["ardop-hf"]
    end = 100.0                                          # the last signal ends
    ardop = Contention(kind=lambda: "ardop-fm", rng=Rng(slots=1))
    vara = Contention(kind=lambda: "fm", rng=Rng(slots=2))
    for c, hold in ((ardop, 5.2), (vara, 1.4)):          # each detector lets go in its own time
        c.air(False, 0.0); c.air(True, 90.0); c.go("message", 95.0); c.air(False, end + hold)
    ta, tv = ardop.due(end + 6), vara.due(end + 6)
    assert tv - ta == pytest.approx(SLOT_S["fm"], abs=0.5)       # one slot apart, as drawn
    st, m, v, clk = _chan(tmp_path)
    assert m.chan.cont.kind() == "fm"                    # VARA alone: its own detector's timing
    m.chan._noisy = lambda: False                        # an ARDOP modem up beside it: that detector's timing
    assert m.chan.cont.kind() == "ardop-fm"


def test_a_station_whose_detector_keeps_saying_busy_is_not_starved(turns):
    """Seen on the air: an open-squelch radio whose modem said BUSY half the time waited 178 s for nine slots."""
    c = Contention(rng=Rng(slots=11))
    c.noisy = lambda: True                               # VARA's detector alone
    c.air(False, 0.0)
    c.air(True, 100.0)
    assert not c.go("announce", 100.0)
    t = 100.0
    while t + 2.7 < 100.0 + contend.MAX_WAIT_S["announce"]:    # clear for 1.2 s, busy for 1.5 s, over and over
        c.air(False, t); assert not c.go("announce", t + 1.2)
        c.air(True, t + 1.2); t += 2.7
    c.air(False, t); c.air(True, t + 0.5); t += 3.0      # (past the limit now)
    c.air(False, t)
    assert not c.go("announce", t + contend.LATE_GAP_S - 0.1)
    assert c.due(t) == pytest.approx(t + contend.LATE_GAP_S)
    assert c.go("announce", t + contend.LATE_GAP_S)      # clear for a second is enough by now


def test_nothing_starts_inside_the_silence_of_an_idle_link(turns):
    """On the air 2026-12-17: a VARA FM link with nothing to send is silent for 10.0 s at a time. A keep-alive, and
    later a call, went out in such a silence; the second time two links ran on top of each other for 20 s."""
    for kind, hold in (("fm", 1.5), ("ardop-fm", 5.3)):  # each detector lets go this long after the last burst
        c = Contention(kind=lambda k=kind: k, rng=Rng(slots=0))
        c.air(False, 0.0)
        c.air(True, 100.0)
        assert not c.go("message", 100.0) and not c.go("announce", 100.0)
        c.air(False, 110.0 + hold)                       # the link's last burst ended at 110; it stays up, silent
        assert not c.go("message", 110.0 + 10.0)         # its next burst comes 10 s after the last
        c.air(True, 120.2)
        c.air(False, 121.0 + hold)
        assert not c.go("message", 131.0)
        assert c.go("message", 121.0 + hold + BASE_S[kind])      # it really ended: a message goes after the gap


def test_urgent_traffic_draws_from_fewer_slots_and_a_failed_call_from_more(turns):
    c = Contention(rng=random.Random(7))
    assert c.window("message", "call:K7ABC") == (0, 3) and c.window("announce", "announce") == (4, 11)
    assert c.window("einstein", "x")[0] >= 2
    w = c.failed("call:K7ABC")
    assert contend.RETRY_S[0] <= w <= contend.RETRY_S[1]
    assert c.window("message", "call:K7ABC") == (0, 7)
    c.failed("call:K7ABC"); c.failed("call:K7ABC"); c.failed("call:K7ABC"); c.failed("call:K7ABC")
    assert c.window("message", "call:K7ABC") == (0, contend.MAX_SLOTS)
    c.worked("call:K7ABC")
    assert c.window("message", "call:K7ABC") == (0, 3)
    assert {c.failed("call:N0CALL") for _ in range(8)} != {30.0}     # the retry time is random


def test_a_keep_alive_is_a_little_early_never_late(turns):
    c = Contention(rng=random.Random(3))
    xs = [c.early(600) for _ in range(50)]
    assert max(xs) <= 600 and min(xs) >= 600 * (1 - contend.EARLY) and len(set(xs)) > 10


def test_a_message_waits_its_turn_after_the_frequency_clears(tmp_path, turns):
    st, m, v, clk = _chan(tmp_path)
    m.chan.cont.rng = Rng(slots=2)
    m.act("join", {})                                    # our announcement went: the frequency was just in use
    v.st.update(busy=True)
    m._event("busy", {"on": True})
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    clk.t += 5
    m.chan.tick()
    assert not any(c[0] == "connect" for c in v.calls)
    v.st.update(busy=False)
    m._event("busy", {"on": False})
    assert m.chan.fast_due()                             # the frequency just cleared: looked at at once
    m.chan.tick()
    assert not any(c[0] == "connect" for c in v.calls)   # ... and its slots are drawn, not sent yet
    due = m.chan.cont.due(clk())
    assert due == pytest.approx(clk() + BASE_S["fm"] + 2 * SLOT_S["fm"])
    clk.t = due - 0.3
    assert not m.chan.fast_due()
    clk.t = due + 0.01
    assert m.chan.fast_due()
    m.chan.tick()
    assert [c for c in v.calls if c[0] == "connect"][-1][1] == "K7ABC"


def test_a_message_on_a_quiet_frequency_goes_on_the_next_look(tmp_path, turns):
    st, m, v, clk = _chan(tmp_path)
    m.chan.cont.rng = Rng(slots=3)
    m.act("join", {})
    clk.t += long_s("fm") + 1
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    m.chan.tick()
    assert [c for c in v.calls if c[0] == "connect"][-1][1] == "K7ABC"


def test_the_radios_other_modem_hearing_a_signal_holds_this_one(tmp_path, turns):
    st, m, v, clk = _chan(tmp_path)
    m.chan.cont.rng = Rng(slots=0)
    m.act("join", {})
    clk.t += long_s("fm") + 1
    m.chan.tick()

    class Sib:
        rid, vara = m.rid, type("V", (), {"state": lambda self: {"link": "up", "busy": True, "session": "idle"}})()
        chan, ardop = m.chan, True
    st.vara.modems["other"] = Sib()
    try:
        assert m.air_busy()                              # an ARDOP modem beside this VARA one hears a signal
        Sib.ardop = False                                # a VARA modem's BUSY is noise half the time (measured):
        assert not m.air_busy()                          # it does not hold the radio's other modem
        Sib.vara = type("V", (), {"state": lambda self: {"link": "up", "ptt": True, "session": "idle"}})()
        assert m.air_busy()                              # ... but its transmitter and its links do
    finally:
        st.vara.modems.pop("other")
    assert not m.air_busy()


def test_a_decoded_announcement_counts_as_a_transmission_that_just_ended(turns):
    c = Contention(rng=Rng(slots=1))
    c.air(False, 0.0)
    assert c.go("message", 500.0)                        # quiet for long
    c.heard(600.0)                                       # VARA never said BUSY for the frame; it was decoded
    assert not c.go("message", 600.1)
    assert c.go("message", 600.0 + BASE_S["fm"] + SLOT_S["fm"])


def test_a_call_with_no_answer_is_tried_again_after_a_random_time(tmp_path, turns):
    st, m, v, clk = _chan(tmp_path)
    m.chan.cont.rng = Rng(slots=0, frac=0.5)
    m.act("join", {})
    clk.t += long_s("fm") + 1
    m.act("csend", {"to": "K7ABC", "text": "hello"})
    m.chan.tick()
    v.st.update(session="idle", peer=None)
    clk.t += 60
    m._event("disconnected", {"peer": "K7ABC", "why": "no answer"})
    wait = m.chan.backoff["K7ABC"] - clk()
    assert wait == pytest.approx(sum(contend.RETRY_S) / 2)
    assert m.chan.cont.window("message", "call:K7ABC")[1] == 7


def test_a_data_only_station_keeps_the_pc_awake_and_nothing_more():
    calls = []

    class K:
        def PowerSetRequest(self, h, kind): calls.append(("set", kind))
        def PowerClearRequest(self, h, kind): calls.append(("clear", kind))
        def SetThreadExecutionState(self, x): calls.append(("state", x))

    a = awake.KeepAwake()
    a.ok, a.handle, a.k = True, 1, K()
    assert a.hold_system(True) and not a.hold_system(True)
    assert calls == [("set", 1)]                         # the system request alone: never the display (kind 0)
    assert not a.held and a.sys_held
    a.set(True)                                          # (a station that transcribes holds both)
    a.set(False)
    assert ("clear", 1) not in calls and ("clear", 0) in calls     # letting go of the screen keeps the PC awake
    import inspect
    from station import core, __main__ as main
    src = inspect.getsource(core.Station._keep_awake_once)
    assert "data_only" in src and "hold_system(True)" in src and src.index("data_only") < src.index("wanted(")
    assert "st.data_only = True" in inspect.getsource(main)


def test_an_answer_held_by_a_busy_frequency_takes_its_turn(tmp_path, turns):
    """On the air 2026-12-17: an answer to "Who's here?" whose slot fell under another station's transmission went
    out 0.18 s after the frequency cleared. Every station holding an answer would have sent at that moment."""
    st, m, v, clk = _chan(tmp_path)
    m.chan.cont.rng = Rng(slots=2)
    m.act("join", {})
    clk.t += 100
    m._event("cq_heard", {"call": "K7ABC"})              # new to us: a question
    assert m.chan.answer
    n = len([c for c in v.calls if c == ("cq",)])
    v.st.update(busy=True)
    m._event("busy", {"on": True})
    clk.t = m.chan.answer["due"] + 1
    clk.t += 8                                           # (no look fell while it was busy: the second case seen)
    v.st.update(busy=False)
    m._event("busy", {"on": False})
    assert m.chan.fast_due()
    m.chan.tick()
    assert len([c for c in v.calls if c == ("cq",)]) == n          # cleared: not at once
    clk.t = m.chan.cont.due(clk()) + 0.01
    m.chan.tick()
    assert len([c for c in v.calls if c == ("cq",)]) == n + 1


def test_an_attended_test_counts_the_operator_present_for_a_limited_time_and_only_from_the_station_pc(tmp_path):
    """Owner 2026-12-17: "a testing override so that I don't have to be exactly in front of the stations ... I am
    just a few feet away and am listening on a radio"."""
    import inspect
    from station import sender, server
    t = [1000.0]
    s = sender.Sender(type("St", (), {"data": tmp_path})(), None, clock=lambda: t[0])
    assert not s.present()
    assert s.attend(10)["attended_s"] == 600 and s.present()
    t[0] += 601
    assert not s.present() and s.view()["attended_s"] == 0          # it ends by itself
    assert s.attend(999)["attended_s"] == sender.ATTEND_MAX_MIN * 60    # never longer than the limit
    assert s.attend(0)["attended_s"] == 0 and not s.present()       # ended by hand
    src = inspect.getsource(server)
    i = src.index('u.path == "/api/agent/attend"')
    assert "127.0.0.1" in src[i:i + 400] and "403" in src[i:i + 600]     # started only on the station PC
    page = open("station/static/index.html", encoding="utf-8").read()
    assert 'id="attendBar"' in page and "attendEnd" in page         # shown on the dashboard, with a way to end it
