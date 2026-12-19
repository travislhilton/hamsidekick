"""What the station is busy with (station/busy.py, GET /api/pc/threads): on 2026-12-18 one thread used a whole core
on four stations and nothing on the station could say which."""
import json
import threading
import urllib.request

from station import busy
from station.server import serve
from tests.test_agent import _station


def _spin(stop):
    n = 0
    while not stop.is_set():
        n += 1


def test_a_thread_that_never_pauses_is_named_first_with_where_it_is():
    stop, idle = threading.Event(), threading.Event()
    threading.Thread(target=_spin, args=(stop,), daemon=True, name="runaway").start()
    threading.Thread(target=idle.wait, daemon=True, name="sleeper").start()
    try:
        r = busy.watch(1.5)
    finally:
        stop.set(); idle.set()
    rows = {x["name"]: x for x in r["busy"]}
    top = rows["runaway"]                                           # (threads other tests left behind may be listed too)
    assert top["working_pct"] > 50
    assert top["at"][0]["place"].startswith("test_busy.py:_spin:")
    assert top["cpu_pct"] is None or top["cpu_pct"] > 30
    assert "sleeper" not in rows                                    # waiting is not being busy
    assert r["looks"] >= 3 and r["threads"] >= 2


def test_the_watch_is_bounded_and_names_only_places():
    r = busy.watch(0.01)
    assert 0.5 <= r["seconds"] < 2                                  # never shorter than half a second
    t = []
    busy.watch(99, sleep=lambda s: None, clock=lambda: (t.append(0), len(t) * 1.0)[1])
    assert len(t) <= 13                                             # never longer than ten
    for row in r["busy"]:
        assert set(row) == {"name", "cpu_pct", "working_pct", "at"}


def test_the_dashboard_serves_it_read_only(tmp_path):
    st = _station(tmp_path)
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/pc/threads?s=0.5", timeout=10) as f:
            d = json.loads(f.read())
    finally:
        srv.shutdown()
    assert {"seconds", "looks", "threads", "busy"} <= set(d)


def test_the_voice_gate_runs_on_one_thread(monkeypatch):
    """2026-12-18: with two, the second thread used a whole core for as long as the station ran."""
    import sys
    import types
    asked = []
    torch = types.SimpleNamespace(set_num_threads=asked.append)
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "silero_vad", types.SimpleNamespace(load_silero_vad=lambda: object()))
    from capture.gates import SileroGate
    SileroGate({})
    assert asked == [1]


def test_a_views_cost_names_where_the_time_went_and_how_much_was_waiting():
    import time

    def slow_part():
        time.sleep(0.2)

    def view():
        slow_part()
        return {"secret": "never in the answer"}
    r = busy.view_cost(view)
    assert 0.2 <= r["seconds"] < 2 and r["waiting_s"] >= 0.15 and r["thread_cpu_s"] < 0.1
    places = [x["place"] for x in r["by_total"]]
    assert any(p.startswith("test_busy.py:slow_part:") for p in places)
    assert "secret" not in json.dumps(r) and "never in the answer" not in json.dumps(r)
    for row in r["by_total"] + r["by_own"]:
        assert set(row) == {"place", "calls", "own_s", "with_called_s"}


def test_the_dashboard_serves_a_views_cost_read_only(tmp_path):
    st = _station(tmp_path)
    srv = serve(st, "127.0.0.1", 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/api/pc/view-cost", timeout=10) as f:
            d = json.loads(f.read())
    finally:
        srv.shutdown()
    assert {"seconds", "thread_cpu_s", "waiting_s", "by_total", "by_own"} <= set(d)
