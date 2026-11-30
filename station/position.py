"""The station's exact position (owner 2026-11-30): optional coordinates beside the grid square, in Settings. Typed by
hand, read from this PC's location service, or read from Winlink Express's own settings on this PC: each is optional.

When they are set they are the station's position for everything worked out on this PC: distances to stations, nets,
repeaters and Winlink gateways, HF reach, alerts, the weather for "here" (Station.where(), netfind.location(),
einstein.here()). A 6-character grid square is a box of about 5 x 9 km; coordinates are a point.

Where they go:
  * They are kept in data/operator.json on this PC, never in the repository.
  * They are NEVER transmitted. Other stations get the grid square (VARA's LOC note, Winlink's header), as before.
  * An outside service that needs a place (the weather forecast, a search for nets nearby) gets them ROUNDED to two
    decimals, about 1 km (ROUND_OUT): closer than a grid square, never the address.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROUND_OUT = 2                 # decimals of a degree given to an outside service (about 1.1 km)
GRID_RE = re.compile(r"[A-Ra-r]{2}\d{2}([A-Xa-x]{2})?")


def parse_coord(text, lat: bool) -> float | None:
    """One coordinate as people write it -> decimal degrees (north and east positive). None for an empty box.
    39.8017   -89.6437   39.8017 N   89.6437W   39 48.10 N   39-48.10N (Winlink)   39° 48' 6" N   N 39 48.10"""
    s = str(text if text is not None else "").strip()
    if not s:
        return None
    what = "latitude" if lat else "longitude"
    t = s.upper().replace(",", ".") if s.count(",") == 1 and "." not in s else s.upper()
    hemi = re.findall(r"[NSEW]", t)
    if len(hemi) > 1 or (hemi and hemi[0] not in ("NS" if lat else "EW")):
        raise ValueError(f"{what}: {s!r} has the wrong letter ({'N or S' if lat else 'E or W'})")
    body = re.sub(r"[NSEW]", " ", t)
    neg = body.strip().startswith(("-", "−"))
    nums = re.findall(r"\d+(?:\.\d+)?", body)
    if not nums or len(nums) > 3 or re.search(r"[A-Z]", body):
        raise ValueError(f"{what}: {s!r} is not a coordinate (try 39.8017 or 39 48.10 N)")
    d, m, sec = (float(x) for x in (nums + ["0", "0"])[:3])
    if m >= 60 or sec >= 60 or (len(nums) > 1 and "." in nums[0]):
        raise ValueError(f"{what}: {s!r} is not a coordinate (minutes and seconds are below 60)")
    v = d + m / 60 + sec / 3600
    if neg or (hemi and hemi[0] in "SW"):
        v = -v
    if abs(v) > (90 if lat else 180):
        raise ValueError(f"{what} is between {'-90 and 90' if lat else '-180 and 180'}")
    return round(v, 6)


def to_grid(lat: float, lon: float) -> str:
    """The 6-character Maidenhead locator that contains a point (EM59et)."""
    lo, la = min(lon + 180, 359.999999), min(lat + 90, 179.999999)
    return (chr(65 + int(lo // 20)) + chr(65 + int(la // 10)) + str(int(lo % 20 // 2)) + str(int(la % 10))
            + chr(97 + int(lo % 2 * 12)) + chr(97 + int(la % 1 * 24)))


def grid_holds(grid: str, lat: float, lon: float) -> bool:
    g = str(grid or "").strip()
    return bool(GRID_RE.fullmatch(g)) and to_grid(lat, lon)[:len(g)].lower() == g.lower()


def fix(st) -> tuple[float, float] | None:
    """The coordinates set in Settings, or None."""
    try:
        op = (st._saved() or {}).get("operator") or {}
        if op.get("lat") is None or op.get("lon") is None:
            return None
        return (float(op["lat"]), float(op["lon"]))
    except Exception:  # noqa: BLE001
        return None


def for_outside(p: tuple[float, float] | None) -> tuple[float, float] | None:
    """What an outside service is given: the same place, to about a kilometre."""
    return (round(p[0], ROUND_OUT), round(p[1], ROUND_OUT)) if p else None


# ---------- from Winlink Express ----------
def from_winlink(install: str, account: str | None = None) -> dict:
    """Winlink Express keeps the position it reports under [Position Report] (Latitude=39-48.10N) and each call's
    grid square under [<call>] (Grid Square=EM59et), in RMS Express.ini. Coordinates when it has them, else the grid."""
    ini = Path(install or "") / "RMS Express.ini"
    try:
        text = ini.read_text(encoding="utf-8", errors="replace")
    except OSError:
        raise ValueError("Winlink Express's settings file was not found on this PC (Settings → Winlink)") from None
    sec, data = "", {}
    for line in text.splitlines():
        m = re.fullmatch(r"\[(.+)\]\s*", line)
        if m:
            sec = m.group(1).strip().upper()
            continue
        k, eq, v = line.partition("=")
        if eq:
            data[(sec, k.strip().lower())] = v.strip()
    out: dict = {"source": "Winlink Express"}
    try:
        la = parse_coord(data.get(("POSITION REPORT", "latitude")), True)
        lo = parse_coord(data.get(("POSITION REPORT", "longitude")), False)
    except ValueError:
        la = lo = None
    if la is not None and lo is not None and (abs(la) > 1e-6 or abs(lo) > 1e-6):
        out.update(lat=la, lon=lo, grid=to_grid(la, lo), what="the position Winlink Express reports (Position Report)")
        return out
    calls = [c for c in (str(account or "").upper(), str(account or "").upper().split("-")[0]) if c]
    grids = [data[(c, "grid square")] for c in calls if GRID_RE.fullmatch(data.get((c, "grid square"), ""))]
    grids += [v for (s, k), v in data.items() if k == "grid square" and GRID_RE.fullmatch(v)]
    if grids:
        out.update(grid=grids[0][:2].upper() + grids[0][2:4] + grids[0][4:].lower(),
                   what="Winlink Express has a grid square but no coordinates (it has them once a Position Report "
                        "is set up, or a GPS is connected)")
        return out
    raise ValueError("Winlink Express has no position or grid square set on this PC")


# ---------- from this PC ----------
_PS = (r"Add-Type -AssemblyName System.Device; "
       r"$w = New-Object System.Device.Location.GeoCoordinateWatcher([System.Device.Location.GeoPositionAccuracy]::High); "
       r"[void]$w.TryStart($false, [TimeSpan]::FromSeconds(12)); "
       r"$n = 0; while ($w.Position.Location.IsUnknown -and $n -lt 60 -and $w.Permission -ne 'Denied') { Start-Sleep -Milliseconds 250; $n++ }; "
       r"$l = $w.Position.Location; "
       r"if ($w.Permission -eq 'Denied') { 'DENIED' } elseif ($l.IsUnknown) { 'UNKNOWN' } "
       r"else { 'FIX {0} {1} {2}' -f $l.Latitude.ToString([Globalization.CultureInfo]::InvariantCulture), "
       r"$l.Longitude.ToString([Globalization.CultureInfo]::InvariantCulture), "
       r"$l.HorizontalAccuracy.ToString([Globalization.CultureInfo]::InvariantCulture) }")


def from_system(run=None) -> dict:
    """This PC's own location (Windows location service: a GPS receiver if one is attached, otherwise Wi-Fi / network
    positioning, which can be off by a street or by a town). `run(cmd) -> text` is injected by the tests."""
    if run is None:
        if not sys.platform.startswith("win"):
            raise ValueError("this PC's location can be read on Windows only: type the coordinates")

        def run(cmd):
            return subprocess.run(cmd, capture_output=True, text=True, timeout=40,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    try:
        out = str(run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS]) or "").strip()
    except (OSError, subprocess.SubprocessError):
        raise ValueError("this PC's location service did not answer") from None
    last = out.splitlines()[-1].strip() if out else ""
    if last == "DENIED":
        raise ValueError("Windows is not sharing this PC's location: Windows Settings → Privacy & security → "
                         "Location → on, and let desktop apps use it")
    m = re.fullmatch(r"FIX (-?[\d.]+) (-?[\d.]+) (-?[\d.]+|NaN)", last)
    if not m:
        raise ValueError("this PC has no location yet (no GPS, and Windows could not place it from the network): "
                         "type the coordinates")
    la, lo = round(float(m.group(1)), 6), round(float(m.group(2)), 6)
    if abs(la) > 90 or abs(lo) > 180:
        raise ValueError("this PC's location service gave a position that is not on the Earth")
    acc = None if m.group(3) == "NaN" else round(float(m.group(3)))
    return {"lat": la, "lon": lo, "grid": to_grid(la, lo), "acc_m": acc, "source": "this PC",
            "what": "this PC's location" + (f", good to about {acc} m" if acc else "")
                    + (": that is coarse (network positioning, not GPS); check it on a map" if acc and acc > 500 else "")}
