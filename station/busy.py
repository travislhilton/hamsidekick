"""What the station itself is busy with: each of its threads, the processor time it used, and where it was.

Why: on 2026-12-18 a station's dashboard took 4 to 30 s to answer while its PC was nearly idle (15% processor, no
disk or memory pressure). One thread inside the station was using a whole processor core without a pause, and
nothing on the station could say which one. `GET /api/pc/threads` (read only; `?s=` seconds, 0.5 to 10) answers
that: it watches the station's own threads for a few seconds and lists them, busiest first.

For each thread: its name, the share of one core it used while watched (Windows, Linux; None where the system does
not say), the share of looks at which it was running the station's code and not waiting, and the places it was seen
most (file:function:line; names only, never values).

`GET /api/pc/view-cost` (read only) answers the next question, "a view is slow: where does its time go?". It builds
the radio chat view once more, timing it, and lists the functions the time went to (names and counts only, never
what they returned), with the time by the clock beside the processor time the thread itself used: a view that took
1.3 s of which the thread worked 0.2 s was waiting (for a file, for Windows, or for its turn among the threads).
"""
from __future__ import annotations

import collections
import linecache
import sys
import threading
import time
from pathlib import Path

# innermost functions that mean "waiting", not working
WAITING = {"wait", "select", "accept", "get", "sleep", "recv", "recv_into", "readinto", "poll", "serve_forever",
           "_wait_for_tstate_lock", "acquire", "readline", "read", "join", "_recv_bytes", "result"}
WAIT_CALLS = ("sleep(", ".wait(", ".get(", ".recv(", ".accept(", ".acquire(", ".join(", ".select(", ".read(",
              ".readline(", "with self.lock", "with self.wlock")
LOOK_S = 0.02


def _cpu_times() -> dict[int, float] | None:
    """Processor seconds used so far by each thread of this process, by thread ident. None: this system does not say."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenThread.restype = wintypes.HANDLE
        k.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k.GetThreadTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        out = {}
        for t in threading.enumerate():
            if not t.native_id:
                continue
            h = k.OpenThread(0x0800, False, t.native_id)             # THREAD_QUERY_LIMITED_INFORMATION
            if not h:
                continue
            try:
                c, e, kt, ut = (wintypes.FILETIME() for _ in range(4))
                if k.GetThreadTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(kt), ctypes.byref(ut)):
                    out[t.ident] = sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in (kt, ut)) / 1e7
            finally:
                k.CloseHandle(h)
        return out
    if hasattr(time, "pthread_getcpuclockid"):
        out = {}
        for t in threading.enumerate():
            try:
                out[t.ident] = time.clock_gettime(time.pthread_getcpuclockid(t.ident))
            except (OSError, ValueError, TypeError):
                pass
        return out
    return None


ROOT = str(Path(__file__).resolve().parent.parent)


def _ours(filename: str) -> bool:
    """The station's own code (not Python's library, not an installed package)."""
    return filename.startswith(ROOT) and "site-packages" not in filename and ".venv" not in filename


def _where(frame) -> tuple[str, bool]:
    """The innermost frame of a thread that is the station's own code ("varachan.py:tick:1258"; the innermost of
    all when none is), and whether the thread was waiting."""
    if frame is None:
        return "?", True
    f, own = frame, None
    while f is not None:                           # innermost first
        if _ours(f.f_code.co_filename):
            own = f
            break
        f = f.f_back
    line = linecache.getline(frame.f_code.co_filename, frame.f_lineno)   # a wait inside C (time.sleep, a lock) has no
    waiting = frame.f_code.co_name in WAITING or any(w in line for w in WAIT_CALLS)   # frame: its calling line says so
    f = own or frame
    return f"{Path(f.f_code.co_filename).name}:{f.f_code.co_name}:{f.f_lineno}", waiting


def watch(seconds: float = 2.0, sleep=time.sleep, clock=time.monotonic) -> dict:
    seconds = max(0.5, min(10.0, float(seconds)))
    me = threading.get_ident()
    seen: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    working: collections.Counter = collections.Counter()
    c0, t0, looks = _cpu_times(), clock(), 0
    while clock() - t0 < seconds:
        sleep(LOOK_S)
        looks += 1
        for ident, frame in sys._current_frames().items():
            if ident == me:
                continue
            place, waiting = _where(frame)
            if not waiting:
                working[ident] += 1
                seen[ident][place] += 1
    took = max(clock() - t0, 1e-6)
    c1 = _cpu_times()
    rows = []
    for t in threading.enumerate():
        if t.ident == me:
            continue
        cpu = None
        if c0 is not None and c1 is not None and t.ident in c0 and t.ident in c1:
            cpu = round(100 * (c1[t.ident] - c0[t.ident]) / took, 1)
        rows.append({"name": t.name, "cpu_pct": cpu,
                     "working_pct": round(100 * working[t.ident] / max(looks, 1), 1),
                     "at": [{"place": p, "pct": round(100 * n / max(looks, 1), 1)}
                            for p, n in seen[t.ident].most_common(5)]})
    rows.sort(key=lambda r: (-(r["cpu_pct"] or 0), -r["working_pct"], r["name"]))
    return {"seconds": round(took, 2), "looks": looks, "threads": len(rows),
            "busy": [r for r in rows if r["cpu_pct"] or r["working_pct"]][:20]}


def view_cost(build, top: int = 30, clock=time.perf_counter) -> dict:
    """Run build() (a view; its result is dropped) and say what it cost: seconds by the clock, processor seconds this
    thread used, and the functions the time went to, by time including what they called. Names and counts only."""
    import cProfile
    import pstats
    pr = cProfile.Profile()
    c0, t0 = time.thread_time(), clock()
    pr.enable()
    try:
        build()
    finally:
        pr.disable()
    took, cpu = clock() - t0, time.thread_time() - c0
    st = pstats.Stats(pr)
    rows = []
    for (filename, line, name), (cc, nc, tt, ct, _callers) in st.stats.items():
        rows.append({"place": f"{Path(filename).name}:{name}:{line}" if filename and filename[0] != "~" else name,
                     "calls": nc, "own_s": round(tt, 4), "with_called_s": round(ct, 4)})
    rows.sort(key=lambda r: -r["with_called_s"])
    own = sorted(rows, key=lambda r: -r["own_s"])
    return {"seconds": round(took, 3), "thread_cpu_s": round(cpu, 3), "waiting_s": round(max(0.0, took - cpu), 3),
            "by_total": rows[:top], "by_own": own[:top]}
