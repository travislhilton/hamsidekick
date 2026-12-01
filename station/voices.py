"""Who said what: the voices of one net or conversation, and the callsign each voice gave.

People on a repeater give their call when they start, every ten minutes and when they leave; in between they just
talk. So most transmissions of a conversation name nobody, and the log could not say who said what without the
operator listening again. This module pairs them:

  1. every transmission of 2 s or more already has a voiceprint (station/voiceprint.py, made in the background);
  2. the transmissions of ONE net or conversation (the same grouping as the log: one radio, one frequency, no quiet
     gap over 15 minutes) are grouped into VOICES by how alike they sound: first the long ones (5 s or more, the
     reliable ones), average linkage; then each shorter one joins the voice it clearly belongs to, or none;
  3. a voice takes the callsign its own transmissions STATED ("this is K7ABC" counts three times a weaker
     statement such as "…K7ABC, over"; the operator's Who? counts most), and two transmissions that each said
     "this is" with a different call are never put in one voice;
  4. a transmission is shown with its voice's call only when it is clearly that voice (GATE below); a voice that
     never said a call the station caught is "Voice A", "Voice B": the operator names it once (Who? on any of its
     transmissions) and every one of them follows.

Nothing is remembered from one conversation to the next: on another day a station sounds different (another radio,
another place, another repeater) and voiceprints matched no better than chance across days (2026-11-07).

Measured 2026-11-30 on three weeks of one station's FM log (5,435 voiceprints, 203 transmissions that say
"this is <call>", each hidden in turn and named back from the rest of its conversation):
  - conversations of up to 6 calls: 39 named, 36 right (92 %), and that is 92 % of those that could be named;
  - nets of more than 6 calls (GATE_NET): 28 named, 25 right (89 %), 37 % of those that could be named;
  - one afternoon and morning on a repeater (241 transmissions): the speaker was known for 30 by the words, for
    184 with the voices;
  - by length: two transmissions of 6 s or more are told apart with about 7 % error, of 2-3 s with 28 %: this is
    why short ones never found a voice and only join one that is clearly theirs;
  - several "wrong" ones were the words' mistake, not the voice's: "K7ABC, W9XYZ" said by W9XYZ was taken as
    K7ABC's own by the text rules, and the voice had it right. `prefer` below uses that.
Known limits: a recording with two people in it (a quick reply before the carrier dropped) belongs to neither
voice and is left alone; a station that changes repeater or radio mid-conversation may become a second voice.
HF single sideband is NOT usable (same-voice and different-voice clips overlap; station/voicehint.py): `assign`
is only called for FM (core.Station decides by the radio's mode).

Pure functions on plain data: no audio, no files, no clock.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta

import numpy as np

CORE_S = 5.0            # a voice is founded on transmissions at least this long
LINK = 0.55             # two groups of long transmissions are one voice at this average likeness (cosine)
JOIN, JOIN_GAP = 0.50, 0.12     # a shorter transmission joins the voice it is this like, and this far ahead of the next
GATE = (0.60, 0.20, 10.0)       # shown as that voice: likeness to the REST of the voice, lead over the next voice,
GATE_NET = (0.65, 0.25, 10.0)   # … and seconds of that voice besides this one; stricter in a net of more than BIG calls
BIG = 6
W_OP, W_STRONG, W_WEAK = 100, 3, 1
LONG_S = 20.0           # one long transmission does not outweigh the rest of a voice

_THIS_IS = re.compile(r"\b(?:this is|this be|here is|de|delta echo),?\s+([A-Z0-9]{1,3}\d[A-Z0-9/-]{1,8})", re.I)


def near(a: str, b: str) -> bool:
    """Two spellings of probably one callsign: the same but for one character (KD7QZ / KD7QQZ, K7ABC / K7ABD)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) <= 1
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def strong(text: str, call: str) -> bool:
    """The words say "this is <call>": the kind of statement that is hardly ever about somebody else."""
    return any(m.group(1).upper() == call for m in _THIS_IS.finditer(text or ""))


def _cluster(X: np.ndarray, th: float, fam: list) -> list[int]:
    """Average-linkage grouping on cosine likeness (Lance-Williams update); rows whose `fam` (a callsign family or
    None) differ are never put together, nor are groups that hold them."""
    n = len(X)
    A = (X @ X.T).astype(np.float64)
    np.fill_diagonal(A, -9.0)
    for a in range(n):
        if fam[a] is not None:
            for b in range(n):
                if fam[b] is not None and fam[b] != fam[a]:
                    A[a, b] = -9.0
    size = np.ones(n)
    memb = [[i] for i in range(n)]
    while n > 1:
        a, b = divmod(int(np.argmax(A)), n)
        if A[a, b] < th:
            break
        new = (A[a] * size[a] + A[b] * size[b]) / (size[a] + size[b])
        new[(A[a] <= -9.0) | (A[b] <= -9.0)] = -9.0             # a forbidden pair forbids the merged group too
        A[a, :] = new; A[:, a] = new; A[a, a] = -9.0
        A[b, :] = -9.0; A[:, b] = -9.0
        size[a] += size[b]; memb[a] += memb[b]; memb[b] = []
    out = [0] * n
    for k, m in enumerate(x for x in memb if x):
        for i in m:
            out[i] = k
    return out


def assign(items: list[dict]) -> dict[str, dict]:
    """items: the transmissions of ONE net or conversation, oldest first, each
         {"id", "start", "dur", "emb": unit vector or None, "call": the call it stated or None,
          "how": "operator" | "strong" | "weak" | None}
    -> {id: {"v": voice number (1 = the first voice heard), "n": transmissions in that voice,
             "call": the voice's callsign or None, "label": "Voice A" when it has none,
             "from": id of the transmission where the voice said it, "at": its start,
             "sim": likeness to the rest of the voice, "lead": ahead of the next voice}}
    Only transmissions that pass the gate are in the result; a voice of one transmission is not a voice."""
    n = len(items)
    E = [None if it.get("emb") is None else np.asarray(it["emb"], np.float32) for it in items]
    dur = [float(it.get("dur") or 0.0) for it in items]
    fams: list[str] = []

    def fam(c):
        if not c:
            return None
        for k in fams:
            if near(k, c):
                return k
        fams.append(c)
        return c
    call = [fam(it.get("call")) for it in items]
    hard = [call[i] if items[i].get("how") in ("operator", "strong") else None for i in range(n)]
    core = [i for i in range(n) if E[i] is not None and dur[i] >= CORE_S]
    if len(core) < 2:
        return {}
    c = _cluster(np.array([E[i] for i in core]), LINK, [hard[i] for i in core])
    k = max(c) + 1
    of = [-1] * n
    for j, i in enumerate(core):
        of[i] = c[j]

    def centre(m):
        v = np.sum([E[i] * min(dur[i], LONG_S) for i in m], axis=0)
        return v / (float(np.linalg.norm(v)) or 1.0)
    memb = [[i for i in core if of[i] == q] for q in range(k)]
    C = np.array([centre(m) for m in memb])
    held = [{hard[i] for i in m if hard[i]} for m in memb]
    for i in range(n):                                          # the shorter ones: only where they clearly belong
        if E[i] is None or of[i] >= 0:
            continue
        s = C @ E[i]
        o = np.argsort(-s)
        s1, s2 = float(s[o[0]]), (float(s[o[1]]) if k > 1 else -1.0)
        if s1 >= JOIN and s1 - s2 >= JOIN_GAP and not (hard[i] and held[o[0]] and hard[i] not in held[o[0]]):
            of[i] = int(o[0])
    memb = [[i for i in range(n) if of[i] == q] for q in range(k)]
    gate = GATE_NET if len({x for x in call if x}) > BIG else GATE
    name: dict[int, tuple[str, int]] = {}
    for q, m in enumerate(memb):
        w: Counter = Counter()
        for i in m:
            if call[i]:
                w[call[i]] += {"operator": W_OP, "strong": W_STRONG}.get(items[i].get("how"), W_WEAK)
        if not w:
            continue
        (c1, w1), *rest = w.most_common(2)
        if rest and w1 < 2 * rest[0][1]:
            continue                                            # two calls about as often: the voice names neither
        said = [i for i in m if call[i] == c1]
        best = max(said, key=lambda i: ({"operator": 3, "strong": 2}.get(items[i].get("how"), 1), dur[i]))
        spelt = Counter(items[i]["call"] for i in said).most_common(1)[0][0]    # the commonest spelling of the family
        name[q] = (spelt, best)
    out: dict[str, dict] = {}
    for q, m in enumerate(memb):
        if len(m) < 2:
            continue
        for i in m:
            rest = [j for j in m if j != i]
            own = float(centre(rest) @ E[i])
            lead = own - max((float(C[j] @ E[i]) for j in range(k) if j != q), default=-1.0)
            secs = sum(min(dur[j], LONG_S) for j in rest)
            if own >= gate[0] and lead >= gate[1] and secs >= gate[2]:
                out[items[i]["id"]] = {"q": q, "sim": round(own, 2), "lead": round(lead, 2)}
    # number the voices by when each was first heard; letter the ones without a call
    order = sorted({v["q"] for v in out.values()}, key=lambda q: min(i for i in memb[q] if items[i]["id"] in out))
    num = {q: j + 1 for j, q in enumerate(order)}
    letters = {q: j for j, q in enumerate(q for q in order if q not in name)}
    count = Counter(v["q"] for v in out.values())
    for v in out.values():
        q = v.pop("q")
        v["v"], v["n"] = num[q], count[q]
        if q in name:
            v["call"], b = name[q][0], name[q][1]
            v["from"], v["at"] = items[b]["id"], items[b].get("start")
        else:
            v["call"], v["label"] = None, "Voice " + _letter(letters[q])
    return {i: v for i, v in out.items() if v["n"] >= 2}


def _letter(j: int) -> str:
    return chr(65 + j) if j < 26 else chr(65 + j // 26 - 1) + chr(65 + j % 26)


def prefer(stated_call: str | None, stated_how: str | None, calls: list[str], voice: dict | None) -> bool:
    """The voice's call is shown instead of the call the words seemed to state, when the statement was a weak one
    ("K7ABC, W9XYZ": which of the two is talking?), the voice is another call, and that call is ALSO in the words:
    both were said, and the voice tells which one is the speaker. Never over "this is …" or the operator."""
    if not voice or not voice.get("call") or not stated_call or stated_how != "weak":
        return False
    vc = voice["call"]
    return not near(vc, stated_call) and any(near(vc, c) for c in calls or [])


def who(tx: dict, voice: dict | None) -> dict | None:
    """What the page shows as the speaker: {call, how}. The best speaker by the words or the operator
    (station/speaker.py best), else the voice's call; the voice also wins over a weak statement (see `prefer`).
    For the page only: the log file and the forms keep speaker.best."""
    from . import speaker
    call, how = speaker.best(tx)
    out = {"call": call, "how": how} if call else None
    if voice and voice.get("call") and how != "operator":
        src = tx.get("corrected") or tx.get("accurate") or tx
        kind = "weak" if how == "ncs" or (how == "stated" and not strong(src.get("text") or "", call)) else how
        if not out or prefer(call, kind, src.get("callsigns") or [], voice):
            out = {"call": voice["call"], "how": "voice"}
    return out


def groups(tx: list[dict], rid: str, gap_min: int = 15) -> list[list[dict]]:
    """The radio's finished transmissions as nets and conversations, oldest first: the grouping of ics.sessions and
    of the dashboard's log (one frequency, no quiet gap over `gap_min`, a scheduled net or the first transmission
    after a closed net starts a new one)."""
    rows = sorted((t for t in tx if t.get("radio") == rid and t.get("status") == "final"), key=lambda t: t["start"])
    out: list[list[dict]] = []
    cur = None
    for t in rows:
        try:
            at = datetime.fromisoformat(t["start"])
        except (TypeError, ValueError):
            continue
        net = (t.get("net") or {}).get("key")
        closed = bool(cur and t.get("after") and t["after"] in (cur["net"], f"{rid}@{cur['start']}"))
        if (cur and not closed and at - cur["end"] <= timedelta(minutes=gap_min)
                and t.get("freq_mhz") == cur["freq"] and (net == cur["net"] or not net)):
            cur["end"] = at
            out[-1].append(t)
        else:
            cur = {"start": t["start"], "end": at, "freq": t.get("freq_mhz"), "net": net}
            out.append([t])
    return out
