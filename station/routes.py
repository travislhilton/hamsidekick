"""Routes: how each station on the channel is reached, and which ways this station announces itself.

Owner 2026-12-16: "If another station needs to use a digipeater for my station to hear it ... my station would
probably need to use the same digipeater to communicate back ... A path to each station could be using a different
digipeater or no digipeater", then: at an EOC with a hill between it and half its operators, "I should announce through
the ... digipeater to reach them, but should announce without it for stations north of that hill", and: "if the signal
is good enough without the digipeater then it should always prefer the route without a digipeater".

So a path is not something the operator configures station by station. The station works each one out and the
operator only overrides:

* **A station's route** is Auto unless pinned (`route` on its roster row: {"via": [...]}, [] = direct). Auto prefers
  DIRECT whenever the station was heard directly within DIRECT_S, no direct call has failed since (nor within
  HEARD_RETRY_S, unless a direct link has come up after it: hearing is not being heard), and the signal
  measured on a direct link is not weak (both directions, when known; a margin keeps a marginal path from flipping).
  Otherwise it uses a relay it has evidence for, best first: the path the station last reached us by (reversed), then
  a station that reports hearing it (its HERE line) and says it relays (`+DIGI=<call>` in its handshake), then, only
  after a direct call has just failed, a relay the operator added by hand. With nothing known: direct.
* **One fallback per message**: a call that gets no answer marks that route failed; when Auto then picks another
  route, the waiting messages are tried once more that way without counting a try (varachan._connecting_failed).
* **Announce routes** (`routes` in channel.json): the direct one and up to MAX_ROUTES relayed ones, each on or off;
  a relayed one every keep-alive or every other. Each keep-alive goes out once per enabled route, one frame after
  another, each into a clear frequency. On ARDOP an ID frame cannot name digipeaters, so a relayed route there is a
  short check-in link through the relay to the stations named on it (`check`).

Nothing here transmits: these are the choices; varachan.py sends, under the same permission checks as before.
"""
from __future__ import annotations

DIRECT_S = 60 * 60                 # heard directly this recently: direct is worth using
RELAY_S = 24 * 3600                # a path a station reached us by is believed this long
RELAY_RETRY_S = 30 * 60            # a hand-added relay that failed is not tried again for this long
MIN_SN = 3.0                       # dB: a direct link measured below this, either way, is "weak" (Channel settings)
MARGIN = 3.0                       # ... and coming back from a relay to direct needs this much more
MAX_ROUTES = 3                     # relayed announce routes
MAX_CHECK = 4                      # stations a relayed ARDOP route checks in with
HEARD_RETRY_S = 30 * 60            # a way whose call got no answer is not believed again for this long on hearing alone
SHARE_S = 30 * 60                  # a HERE sighting is believed this long (varachan.SHARE_S)


def key(via) -> str:
    return " ".join(via or ()) or "direct"


def label(via) -> str:
    return ("via " + ", ".join(via)) if via else "direct"


def _failed(r: dict, via, since: float, now: float | None = None) -> bool:
    """A call this way got no answer at or after `since`; with `now`, also one within HEARD_RETRY_S, whatever was
    heard after it. Hearing a station is not being heard by it: on the air 2026-12-17 a station heard another well
    that could not hear it at all, and each frame heard would have sent the next call direct again, to fail again.
    Only a link that comes up that way forgets the failure at once (varachan._evidence)."""
    f = (r.get("fail") or {}).get(key(via)) or 0
    return bool(f) and (f >= since or (now is not None and now - f < HEARD_RETRY_S))


def direct_state(r: dict, now: float, on_relay: bool, min_sn: float = MIN_SN) -> tuple[bool, str]:
    """(good enough, why not). Heard directly lately, no failed direct call since, and not measured weak."""
    at = r.get("direct_at") or 0
    if not at or now - at > DIRECT_S:
        return False, "not heard directly"
    if _failed(r, (), at, now):
        return False, "a direct call got no answer"
    dsn = r.get("dsn") or {}
    sns = [dsn[k] for k in ("rx", "tx") if dsn.get(k) is not None and now - (dsn.get(k + "_at") or 0) <= DIRECT_S]
    if sns and min(sns) < min_sn + (MARGIN if on_relay else 0):
        return False, "direct is weak"
    return True, ""


def relays(d: dict, r: dict, now: float, mine=(), failed: bool = False) -> list[tuple[list, str]]:
    """The relayed paths there is evidence for, best first: [(via, why)]. `failed`: also those a call just failed on."""
    call, out, seen = r.get("call"), [], set()
    mine = {str(c or "").upper() for c in mine}
    bad = (lambda *a: False) if failed else (lambda r_, via, since: _failed(r_, via, since, now))

    def add(via, why):
        via = [str(x).upper() for x in via or () if x]
        if via and key(via) not in seen and call not in via and not (set(via) & mine):
            seen.add(key(via))
            out.append((via, why))
    rel = r.get("relay") or {}
    if rel.get("via") and now - (rel.get("at") or 0) <= RELAY_S and not bad(r, rel["via"], rel.get("at") or 0):
        add(rel["via"], "it reached you this way")
    sb = r.get("seen_by") or {}
    if sb.get("by") and now - (sb.get("at") or 0) <= SHARE_S:
        p = (d.get("roster") or {}).get(sb["by"]) or {}
        if p.get("digi") and now - (p.get("direct_at") or 0) <= DIRECT_S and not bad(r, [p["digi"]], sb["at"]):
            add([p["digi"]], f"heard by {sb['by']}")
    if _failed(r, (), now - RELAY_RETRY_S):                    # a direct call has just failed: try a relay you named
        for c in d.get("relays") or []:
            if not bad(r, [c], now - RELAY_RETRY_S):
                add([c], "a relay you added")
    return out


def choose(d: dict, r: dict, now: float, mine=()) -> dict:
    """The route to a station now: {"via", "auto", "why"}."""
    pin = r.get("route")
    if isinstance(pin, dict):
        return {"via": list(pin.get("via") or []), "auto": False, "why": "set by you"}
    ok, why = direct_state(r, now, bool(r.get("via")), float(d.get("direct_min_sn", MIN_SN)))
    if ok:
        return {"via": [], "auto": True, "why": "heard directly"}
    cands = relays(d, r, now, mine)
    if cands:
        return {"via": cands[0][0], "auto": True, "why": f"{cands[0][1]}; {why}"}
    # Every way has failed since it was last heard: go round them, the one that failed longest ago first. On the
    # air 2026-12-17 a direct call failed, the one relayed call after it was stopped by the TNC, and the last two
    # tries both went direct again: one failure had ruled the relay out for good.
    fail = r.get("fail") or {}
    ways = [(fail.get(key(via)) or 0, via, w) for via, w in relays(d, r, now, mine, failed=True)]
    if ways and fail.get("direct"):
        at, via, w = min(ways, key=lambda x: x[0])
        if at < fail["direct"]:
            return {"via": via, "auto": True, "why": f"{w}; {why}; taking turns between the ways that failed"}
    return {"via": [], "auto": True, "why": why if r.get("direct_at") else ""}


def known_relays(d: dict) -> list[str]:
    """Every call that could go in a path: stations that say they relay, calls seen in a path, those you added."""
    out = []

    def add(c):
        c = str(c or "").upper()
        if c and c not in out:
            out.append(c)
    for c in d.get("relays") or []:
        add(c)
    for rt in d.get("routes") or []:
        for c in rt.get("via") or []:
            add(c)
    for r in (d.get("roster") or {}).values():
        add(r.get("digi"))
        for c in ((r.get("relay") or {}).get("via") or []) + (r.get("via") or []) + ((r.get("route") or {}).get("via") or []):
            add(c)
    return out


def default_routes() -> list[dict]:
    return [{"via": [], "on": True}]


def clean_routes(v, kind: str, me: str, clean_via, call_ok) -> list[dict]:
    """The announce routes as the page sends them: the direct one (always kept, on or off) and the relayed ones."""
    direct, out = {"via": [], "on": True}, []
    for x in v or []:
        if not isinstance(x, dict):
            raise ValueError("an announce route is a path and its settings")
        via = clean_via(x.get("via"), kind, me)
        if not via:
            direct["on"] = bool(x.get("on", True))
            continue
        if any(o["via"] == via for o in out):
            raise ValueError(f"{label(via)} is on the list twice")
        try:
            every = int(x.get("every") or 1)
        except (TypeError, ValueError):
            every = 1
        check = []
        for c in x.get("check") or []:
            c = str(c or "").strip().upper()
            if not c:
                continue
            if not call_ok(c):
                raise ValueError(f"{c} is not a callsign")
            if c not in check and c not in via and c != me.upper():
                check.append(c)
        out.append({"via": via, "on": bool(x.get("on", True)), "every": 2 if every >= 2 else 1, "check": check[:MAX_CHECK]})
    if len(out) > MAX_ROUTES:
        raise ValueError(f"at most {MAX_ROUTES} relayed announce routes: each one is more time on the air")
    if not direct["on"] and not any(o["on"] for o in out):
        direct["on"] = True                                    # something must announce
    return [direct] + out


def frames(routes: list, n: int, ask: bool, extra=()) -> list[list]:
    """The paths this announcement goes out by: each enabled route whose turn it is (all of them for a question),
    then any path a question came by that is not among them."""
    out = []
    for rt in routes or default_routes():
        if rt.get("on", True) and (ask or not rt.get("via") or n % int(rt.get("every") or 1) == 0):
            out.append(list(rt.get("via") or []))
    for via in extra or ():
        if list(via) not in out:
            out.append(list(via))
    return out or [[]]
