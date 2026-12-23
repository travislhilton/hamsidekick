"""Dashboard server (standard library only): the page, a Server-Sent Events stream, state, lookups, audio.
Reach it from the station PC (http://localhost:8091/) or any PC on the LAN / Tailscale (the installer's
firewall rule allows only those)."""
import json
import queue
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from datetime import datetime
from urllib.parse import unquote, parse_qs, urlparse

from .schedule import NoSuchNet
from . import speaker

STATIC = Path(__file__).parent / "static"
HELP_CARDS = {"/help": "card.html", "/card": "card.html", "/help/sidekick": "sidekick_card.html",   # Help: the three
              "/help/conversation": "conversation_card.html", "/help/vara": "vara_card.html",
              "/help/bandplan": "bandplan_card.html", "/help/adhoc": "adhoc_card.html", "/help/digital": "digitalvoice_card.html", "/help/scan": "scan_card.html"}                                    # reference cards


def _plans(station):
    """The one Local plans helper per station (station/localplans.py)."""
    p = getattr(station, "_localplans", None)
    if p is None:
        from .localplans import Plans
        p = station._localplans = Plans(station)
    return p


def _finder(station):
    """The one Find nets helper per station (station/netfind.py)."""
    f = getattr(station, "_netfind", None)
    if f is None:
        from .netfind import Finder
        f = station._netfind = Finder(station)
    return f


def with_who(kind: str, data, voice=None):
    """Each transmission leaves with `who` = {call, how}: the best speaker (station/speaker.py best), so the page
    shows exactly what the ICS-309 will say; and with `voice` (station/voices.py: which voice of its net or
    conversation it is, and the call that voice gave). The voice names a transmission ONLY on the page, never in
    the log file or the forms: where nobody stated a call, and where a weak statement named two ("K7ABC, W9XYZ")
    and the voice is the other one."""
    from . import voices

    def add(t):
        v = voice(t) if voice and t.get("status") == "final" else None
        return {**t, "who": voices.who(t, v), "voice": v}
    if kind == "tx" and isinstance(data, dict):
        return add(data)
    if kind == "snapshot" and isinstance(data, dict) and isinstance(data.get("tx"), list):
        return {**data, "tx": [add(t) for t in data["tx"]]}
    return data


def _page_build() -> str:
    """The dashboard page's build: the first 16 hex of its SHA-256."""
    import hashlib
    return hashlib.sha256((STATIC / "index.html").read_bytes()).hexdigest()[:16]


def make_handler(station):
    # owner 2026-12-07: "Can you force the browser refresh on each computer?": each open dashboard says which build
    # it runs when it connects (/events?page=), so /api/page lists them and POST /api/page/reload asks them to reload
    pages, pages_lock = {}, threading.Lock()

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _helper_file(self, name: str):
            """install.cmd (this station's address inside), install.ps1, and the helper's four files."""
            from . import phone
            root = Path(__file__).resolve().parent
            files = {"files/__init__.py": root / "__init__.py", "files/winlink.py": root / "winlink.py",
                     "files/lzhuf.py": root / "lzhuf.py", "files/winlink_helper.py": root / "winlink_helper.py",
                     "install.ps1": root.parent / "install" / "windows" / "install-winlink-helper.ps1"}
            if name in files and files[name].exists():
                return self._send(200, files[name].read_bytes(), "text/plain; charset=utf-8",
                                  {"X-Content-Type-Options": "nosniff"})
            if name == "install.cmd":
                urls = phone.addresses(self.headers.get("Host"), self.server.server_address[1])
                url = (urls[0]["url"] if urls else f"http://{self.headers.get('Host')}/").rstrip("/")
                cmd = ("@echo off\r\nrem HAM Sidekick Winlink helper: puts this station's Winlink messages in this PC's "
                       "Winlink Express Outbox.\r\nrem No administrator rights needed. Station: " + url + "\r\n"
                       "powershell -NoProfile -ExecutionPolicy Bypass -Command \"$f = Join-Path $env:TEMP "
                       "'install-winlink-helper.ps1'; Invoke-WebRequest -UseBasicParsing '" + url +
                       "/winlink-helper/install.ps1' -OutFile $f; & $f -Station '" + url + "'\"\r\npause\r\n")
                return self._send(200, cmd.encode("ascii", "replace"), "application/octet-stream",
                                  {"Content-Disposition": 'attachment; filename="install-winlink-helper.cmd"'})
            return self._json({"error": "not found"}, 404)

        def _send(self, code, body: bytes, ctype="application/json", extra=None, cache="no-store"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, default=str).encode())

        def do_GET(self):
            u = urlparse(self.path)
            if u.path in HELP_CARDS:                           # the printable two-sided reference cards
                from . import phone
                src = HELP_CARDS[u.path]
                page = '<!doctype html><html lang="en"><head><meta charset="utf-8">' \
                       '<meta name="viewport" content="width=device-width,initial-scale=1"></head><body>' + \
                       phone.card_with_download((STATIC / src).read_text(encoding="utf-8"),
                                                station.cfg.get("download_url")) + "</body></html>"
                page = page.encode("utf-8")
                return self._send(200, page, "text/html; charset=utf-8")
            if u.path == "/help/signal":                       # reading the signal badges, and fixing a weak one (offline)
                return self._send(200, (STATIC / "signal_help.html").read_bytes(), "text/html; charset=utf-8")
            if u.path in ("/", "/index.html"):                 # the page knows its own build (pageCheck, /events?page=)
                return self._send(200, (STATIC / "index.html").read_bytes().replace(
                    b'const PAGE_SELF="__PAGE__";', f'const PAGE_SELF="{_page_build()}";'.encode(), 1),
                    "text/html; charset=utf-8")
            if u.path == "/api/page":                            # the page's build: an open dashboard reloads on a new one
                with pages_lock:                                 # ... and the builds the open dashboards run
                    return self._json({"page": _page_build(), "open": {k: v for k, v in pages.items() if v > 0}})
            if u.path.startswith("/winlink-helper/"):           # the Winlink helper for another PC, served from here
                return self._helper_file(u.path[len("/winlink-helper/"):])
            if u.path == "/api/phone":                         # "Open on a phone": addresses + QR codes
                from . import phone
                port = self.server.server_address[1]
                out = []
                for x in phone.addresses(self.headers.get("Host"), port):
                    try:
                        x["svg"] = phone.qr_svg(x["url"])
                    except ImportError:                    # segno missing (old install): the URL alone still helps
                        x["svg"] = ""
                    out.append(x)
                return self._json({"addresses": out})
            if u.path == "/api/state":
                return self._json(with_who("snapshot", station.snapshot(), station.voice_of))
            if u.path == "/api/maps":                              # Settings → Maps (station/maps.py)
                return self._json(station.maps.view())
            vm = re.fullmatch(r"/vendor/maplibre/(maplibre-gl(?:-worker)?\.mjs|maplibre-gl\.css)", u.path)
            if vm:                                                 # the dashboard map's library, from this station
                f = STATIC / "vendor" / "maplibre" / vm.group(1)
                return self._send(200, f.read_bytes(), "text/css" if f.suffix == ".css" else "text/javascript",
                                  cache="max-age=86400")
            fm = re.fullmatch(r"/maps/fonts/([\w %]+)/(\d+-\d+)\.pbf", u.path)
            if fm:                                                 # map label glyphs (Latin ranges; others empty)
                from urllib.parse import unquote
                stack = unquote(fm.group(1)).split(",")[0].strip()
                f = STATIC / "vendor" / "fonts" / stack / f"{fm.group(2)}.pbf"
                body = f.read_bytes() if re.fullmatch(r"Noto Sans (Regular|Bold|Italic)", stack) and f.exists() else b""
                return self._send(200, body, "application/x-protobuf", cache="max-age=86400")
            tm = re.fullmatch(r"/api/maps/tiles/(streets|terrain)/(\d{1,2})/(\d+)/(\d+)\.(pbf|jpg)", u.path)
            if tm:                                                 # the area map's tiles (MBTiles on this station)
                t = station.maps.tile(tm.group(1), int(tm.group(2)), int(tm.group(3)), int(tm.group(4)))
                if t is None:
                    return self._send(204, b"", "text/plain", cache="max-age=3600")
                if tm.group(1) == "streets":
                    return self._send(200, t, "application/x-protobuf", cache="max-age=3600",
                                      extra={"Content-Encoding": "gzip"} if t[:2] == b"\x1f\x8b" else None)
                return self._send(200, t, "image/jpeg", cache="max-age=3600")
            if u.path == "/api/maps/marks":                        # the operator's own marks ("My marks")
                return self._json(station.maps.marks_geojson())
            if u.path == "/api/maps/features":                     # received maps on the map (one: ?name= preview)
                return self._json(station.maps.features(parse_qs(u.query).get("name", [""])[0]))
            if u.path == "/api/maps/find":                         # the map's search box
                qs = parse_qs(u.query)
                return self._json({"found": station.maps.find(qs.get("q", [""])[0][:80], qs.get("near", [""])[0][:80])})
            if u.path == "/api/pc":                                # Settings → This PC (station/pccheck.py)
                return self._json(station.pc_view())
            if u.path == "/api/pc/threads":                        # what the station itself is busy with (station/busy.py)
                from . import busy
                try:
                    secs = float(parse_qs(u.query).get("s", ["2"])[0])
                except ValueError:
                    secs = 2.0
                return self._json(busy.watch(secs))
            if u.path == "/api/pc/view-cost":                      # where a radio chat view's time goes (station/busy.py)
                from . import busy
                return self._json(busy.view_cost(station.vara.view))
            if u.path == "/api/radio-list":                        # Radios…: the list + the sound inputs plugged in
                return self._json(station.radio_list())
            lv = re.fullmatch(r"/api/radios/([\w-]+)/level", u.path)          # Set level…: meter vs target
            if lv:
                try:
                    return self._json(station.level(lv.group(1), (parse_qs(u.query).get("step") or ["noise"])[0]))
                except KeyError:
                    return self._json({"error": "no such radio"}, 404)
            vs = re.fullmatch(r"/api/tx/(\w+)/voice", u.path)
            if vs:                                              # Who?'s "sounds like …" (station/voicehint.py)
                try:
                    return self._json(station.voice_suggest(vs.group(1)))
                except LookupError:
                    return self._json({"error": "no such transmission"}, 404)
            if u.path == "/api/lookup":
                call = (parse_qs(u.query).get("call") or [""])[0].upper()
                if not re.fullmatch(r"[A-Z0-9/]{3,12}", call) or not station.callbook:
                    return self._json({"error": "bad callsign"}, 400)
                return self._json(station.callbook.card(call, qrz_network=station.cfg.get("qrz_online", True)))
            if u.path == "/api/test":
                from .wer import test_text
                return self._json({"text": test_text(station.cfg.get("callsign")), "history": station.test_history()})
            if u.path == "/api/settings":
                return self._json(station.operator())
            if u.path == "/api/winlink/helpers":                # Winlink helpers on other PCs (winlink_helpers.py)
                return self._json({"helpers": station.wlhelpers.list(self.client_address[0])})
            wj = re.fullmatch(r"/api/winlink/job/([0-9a-f]{32})", u.path)
            if wj:
                try:
                    return self._json(station.wlhelpers.job(wj.group(1)))
                except LookupError:
                    return self._json({"error": "no such job"}, 404)
            if u.path == "/api/winlink/express":                # the Winlink dialog: is Winlink Express open?
                from . import winlink
                return self._json({"running": winlink.express_running()})
            if u.path in ("/readout", "/readout.html"):         # the read-out: approve, then the large-type card
                return self._send(200, (STATIC / "readout.html").read_bytes(), "text/html; charset=utf-8")
            if u.path == "/api/readout":
                return self._json(station.readout.view())
            if u.path == "/api/scan":                            # HF scan: each radio's mode + antenna, remembered spots
                return self._json(station.scan.view())
            if u.path == "/api/tts":                             # Einstein's voice: the list, the choice, auditions
                return self._json(station.tts.view())
            if u.path == "/api/tts/say.mp3":                     # any saved words, heard here before they are sent
                try:
                    words = (parse_qs(u.query).get("text") or [""])[0][:3000]
                    return self._send(200, station.tts.clip(words), "audio/mpeg")
                except (LookupError, ValueError) as e:
                    return self._json({"error": str(e)}, 503 if isinstance(e, LookupError) else 400)
            tt = re.fullmatch(r"/api/tts/(audition|draft)/([\w-]+)\.mp3", u.path)   # played in the browser only
            if tt:
                try:
                    audio = (station.tts.audition if tt.group(1) == "audition" else station.tts.draft)(tt.group(2))
                except LookupError as e:                         # offline / no key: nothing waits
                    return self._json({"error": str(e)}, 503)
                except ValueError as e:
                    return self._json({"error": str(e)}, 400)
                return self._send(200, audio, "audio/mpeg")
            if u.path == "/api/grokstt":                         # Grok speech-to-text (compared): settings + today
                return self._json(station.grokstt.view())
            if u.path == "/api/grokstt/compare":                 # Grok vs the station's own text, one day
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                day = q.get("day") or None
                if day and not re.fullmatch(r"\d{8}", day):
                    return self._json({"error": "day: YYYYMMDD"}, 400)
                return self._json(station.grokstt.compare(day, radio=q.get("radio") or None))
            if u.path == "/api/agent":                           # the station agent: settings + drafts
                return self._json(station.agent.view())
            if u.path == "/api/aicost":                          # Settings -> AI costs (station/aicost.py)
                return self._json(station.costs.view())
            if u.path == "/api/secrets":                         # Settings: which keys are set (never the keys)
                from . import secrets
                return self._json({"keys": [secrets.status(station.root, k) for k in secrets.KEYS]})
            if u.path == "/api/learned":                         # Learned fixes (station/corrections.py)
                return self._json(station.learned())
            if u.path == "/api/local-names":                     # Settings → Nets → Local names (station/localnames.py)
                return self._json(station.local_names())
            if u.path == "/api/netfind":                         # Nets -> Find nets (netfind.py)
                return self._json(_finder(station).state())
            if u.path == "/api/vara":                            # VARA keyboard chat / files (varalink.py)
                return self._json(station.vara.view())
            vin = re.fullmatch(r"/api/vara/inbox/([^/]+)", u.path)
            if vin:                                              # a received file: a download, never opened here
                from urllib.parse import unquote
                p = station.vara.inbox_file(unquote(vin.group(1)))
                if not p:
                    return self._json({"error": "not found"}, 404)
                data = p.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f'attachment; filename="{p.name}"')
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "sandbox")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if u.path == "/api/station/brief":                   # for the operator's other stations (remote.py)
                from .remote import brief
                return self._json(brief(station))
            if u.path == "/api/remote":                          # Control my other stations from here (remote.py)
                from .remote import Remote
                r = Remote(station)
                return self._json({"peers": r.peers(), "status": r.status()})
            if u.path == "/api/einstein":                        # Einstein on the air (einstein.py)
                return self._json(station.einstein.view())
            if u.path == "/api/einstein/notes":
                rid = (parse_qs(u.query).get("radio") or [""])[0]
                return self._json({"notes": station.einstein.mail(rid)[-100:]})
            vv = re.fullmatch(r"/api/vara/view/([^/]+)", u.path)
            if vv:                                               # a received file shown in the browser, never run
                from urllib.parse import unquote
                p = station.vara.inbox_file(unquote(vv.group(1)))
                if not p:
                    return self._json({"error": "not found"}, 404)
                from . import forms
                data = p.read_bytes()[:2 * 1024 * 1024]
                ext = p.suffix.lower()
                title = p.name
                if ext in (".html", ".htm"):
                    page = data.decode("utf-8", "replace")
                elif ext == ".xml" and forms.read_winlink_xml(data):
                    page = forms.html_for(forms.read_winlink_xml(data))
                elif ext == ".csv":
                    page = forms.csv_table(data.decode("utf-8", "replace"), title)
                elif ext == ".hspack":
                    from . import stationpack as SP
                    try:
                        page = forms.text_page(SP.text(SP.read(p)), title)
                    except ValueError as e:
                        page = forms.text_page(str(e), title)
                elif ext == ".hsnets":
                    from . import netshare
                    try:
                        page = forms.text_page(netshare.text(p), title)
                    except ValueError:
                        page = forms.text_page(data.decode("utf-8", "replace"), title)
                elif ext in (".txt", ".md", ".json", ".xml", ".hsadhoc", ".log", ".ics"):
                    page = forms.text_page(data.decode("utf-8", "replace"), title)
                else:
                    return self._json({"error": "this kind of file is downloaded, not viewed"}, 415)
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("X-Content-Type-Options", "nosniff")
                # the page came over the air: no script, no outside request, no form, no navigation, ever
                self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; style-src 'unsafe-inline'; "
                                                            "img-src data:; form-action 'none'; base-uri 'none'")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if u.path == "/api/localplans":                      # Nets -> Plans (localplans.py)
                return self._json(_plans(station).state())
            if u.path == "/api/radio/export.csv":          # radio channels for CHIRP (radiochan.py)
                q = parse_qs(u.query)
                try:
                    start = int((q.get("start") or [""])[0])
                except ValueError:
                    start = None
                data, ctype, name = _plans(station).radio_export((q.get("radio") or [None])[0], start)
                return self._send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
            if u.path == "/api/pack/available":                  # what 📦 Share… can send (stationpack.py)
                from . import stationpack as SP
                return self._json(SP.available(station))
            if u.path in ("/api/nets/share/export", "/api/nets/share/export.ics"):   # the net schedule to send (netshare.py)
                import json as _j
                from . import netshare
                call = str(((station._saved() or {}).get("operator") or {}).get("callsign") or station.me or "").upper()
                if u.path.endswith(".ics"):
                    return self._send(200, netshare.ics(station, call).encode(), "text/calendar; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="{call or "station"}-nets.ics"'})
                return self._send(200, _j.dumps(netshare.export(station, call), indent=1).encode(), "application/json",
                                  {"Content-Disposition": f'attachment; filename="{call or "station"}-nets{netshare.SUFFIX}"'})
            if u.path in ("/api/adhoc/export", "/api/adhoc/export.csv"):     # reserved ad hoc channels (adhoc.py)
                data, ctype, name = _plans(station).adhoc_export("csv" if u.path.endswith(".csv") else "json",
                                                                 radio=parse_qs(u.query).get("radio") == ["1"])
                return self._send(200, data, ctype, {"Content-Disposition": f'attachment; filename="{name}"'})
            if u.path == "/api/adhoc":
                return self._json({"adhoc": _plans(station).adhoc(), "suggest": _plans(station).adhoc_suggest()})
            if u.path == "/api/bandplan/area":                   # the consolidated band plan (consolidate.py)
                return self._json(_plans(station).consolidated())
            if u.path == "/api/bandplan":                        # the built-in band plan (bandplan.py)
                from . import bandplan
                return self._json({"bands": bandplan.table(_plans(station)._class()),
                                   "license_class": _plans(station)._class()})
            lpd = re.fullmatch(r"/api/localplans/doc/([0-9a-f]{12})", u.path)
            if lpd:                                              # a saved plan: always a download, never run here
                got = _plans(station).doc_file(lpd.group(1))
                if not got:
                    return self._json({"error": "not found"}, 404)
                path, ctype, nice = got
                data = path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") else ""))
                self.send_header("Content-Disposition", f'attachment; filename="{nice}"')
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Security-Policy", "sandbox")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if u.path == "/api/netfind/reach":                   # what this HF setup hears around the world today
                f = _finder(station)
                return self._json({"table": f.reach_table(wait=True) or []})
            if u.path == "/api/nets/unassigned":                 # Nets: nets with no radio here, in groups (netassign.py)
                from . import netassign
                return self._json(netassign.groups(station))
            if u.path == "/api/settings-pack":                   # Settings -> Share settings: the export, as a download
                from . import portable
                ident = (parse_qs(u.query).get("identity") or ["0"])[0] == "1"
                body = json.dumps(portable.export(station, ident), indent=1, ensure_ascii=False).encode("utf-8")
                return self._send(200, body, "application/json; charset=utf-8",
                                  {"Content-Disposition": f'attachment; filename="hamsidekick-settings-{datetime.now():%Y%m%d}.json"'})
            if u.path == "/api/local-names/pack":                # the area pack, as a download
                from . import localnames
                d = station.local_names()
                body = json.dumps(localnames.pack(d["names"], d["area"]), indent=1, ensure_ascii=False).encode("utf-8")
                return self._send(200, body, "application/json; charset=utf-8",
                                  {"Content-Disposition": 'attachment; filename="area-pack.json"'})
            if u.path == "/api/accuracy":                        # accuracy from the operator's corrections
                return self._json(station.accuracy())
            if u.path == "/api/schedule":                        # schedule: the nets, for the editor
                return self._json(station.nets.list())
            if u.path.startswith(("/api/search", "/api/history", "/api/nets/", "/api/station/", "/api/alerts", "/api/netboard")):
                return self._history_get(u)
            if u.path.startswith("/audio/"):
                tid = u.path.rsplit("/", 1)[-1]
                tx = station._find(tid)
                wav = tx.get("wav") if tx else (station.history.tx_wav(tid) if re.fullmatch(r"\w+", tid) else None)
                p = (station.data / wav).resolve() if wav else None
                if not p or not p.is_file() or station.data.resolve() not in p.parents:
                    return self._json({"error": "no audio"}, 404)
                return self._send(200, p.read_bytes(), "audio/wav")
            if u.path == "/events":
                return self._events()
            self._json({"error": "not found"}, 404)

        def _history_get(self, u):
            """History, search, analysis, still open, alerts (all read-only)."""
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            h = station.history
            try:
                if u.path == "/api/search":
                    return self._json(h.search(q.get("q", ""), q.get("net"), q.get("radio"), q.get("from"), q.get("to"),
                                               q.get("call"), min(int(q.get("limit") or 50), 500), q.get("kind")))
                if u.path == "/api/history":
                    return self._json({"instances": h.instances(q.get("net"), q.get("radio"), q.get("kind"),
                                                                int(q.get("limit") or 200), q.get("before")),
                                       "status": h.status})
                if u.path == "/api/history/instance":
                    from .netsummary import enabled as ai_on
                    return self._json(h.instance(q.get("key", "")) | {"summary_ai_on": ai_on(station)})
                if u.path == "/api/netboard":                   # the net on the air on a radio (station/history.py board)
                    return self._json({"board": h.board(q.get("radio", ""), station.clock())})
                if u.path == "/api/history/minutes":            # export: Markdown or plain text, as a download
                    md = q.get("format", "md") != "txt"
                    body = h.minutes_text(q.get("key", ""), md).encode("utf-8")
                    name = re.sub(r"[^\w.-]+", "_", q.get("key", "minutes")) + (".md" if md else ".txt")
                    return self._send(200, body, "text/markdown; charset=utf-8" if md else "text/plain; charset=utf-8",
                                      {"Content-Disposition": f'attachment; filename="minutes-{name}"'})
                if u.path == "/api/nets/analysis":
                    return self._json(h.analysis(q.get("net", "")))
                if u.path == "/api/nets/open":
                    return self._json(h.still_open(q.get("net") or None))
                if u.path == "/api/station/nets":
                    return self._json({"call": q.get("call", "").upper(), "nets": h.station_nets(q.get("call", ""))})
                if u.path == "/api/alerts":
                    return self._json({"alerts": station.nets.alerts.active()})
            except LookupError:
                return self._json({"error": "not found"}, 404)
            except ValueError as e:
                return self._json({"error": str(e) or "bad request"}, 400)
            return self._json({"error": "not found"}, 404)

        def do_POST(self):
            u = urlparse(self.path)
            m = re.fullmatch(r"/api/radios/([\w-]+)(?:/(pause|stop|clear|listen|level|setup))?", u.path)
            who = re.fullmatch(r"/api/tx/(\w+)/speaker", u.path)
            fix = re.fullmatch(r"/api/tx/(\w+)/correct", u.path)                                        # ✎ Fix
            routes = {"/api/radio-list", "/api/settings", "/api/position/lookup", "/api/winlink/preview", "/api/winlink/send",
                      "/api/winlink/helper/poll", "/api/winlink/helper/done", "/api/accurate", "/api/test",
                      "/api/history/minutes", "/api/history/summary", "/api/learned", "/api/local-names", "/api/local-names/import",
                      "/api/pc/measure", "/api/page/reload", "/api/pc/seen", "/api/pc/saver", "/api/maps/settings", "/api/maps/build", "/api/maps/received", "/api/maps/reopen", "/api/maps/area", "/api/maps/marks", "/api/maps/marks/delete", "/api/maps/marks/file", "/api/settings-pack/preview", "/api/settings-pack/apply",
                      "/api/nets/assign", "/api/netfind/settings", "/api/netfind/search", "/api/netfind/add",
                      "/api/aicost", "/api/aicost/refresh", "/api/localplans/settings", "/api/localplans/search",
                      "/api/localplans/keep", "/api/localplans/drop", "/api/localplans/file", "/api/localplans/net",
                      "/api/localplans/copies", "/api/localplans/ingest", "/api/localplans/source",
                      "/api/localplans/choose", "/api/adhoc", "/api/adhoc/import", "/api/adhoc/install", "/api/radio", "/api/nets/share/preview", "/api/nets/share/install", "/api/pack/build", "/api/pack/review", "/api/pack/install",
                      "/api/einstein/settings", "/api/einstein/notes", "/api/einstein/ownerkey",
                      "/api/remote/peers", "/api/remote/presence", "/api/remote/stop", "/api/agent/attend"} | {f"/api/vara/{w}" for w in ("settings", "connect", "disconnect", "abort",
                      "listen", "cq", "leveltest", "chat", "file", "adhoc", "handoff", "takeback", "join", "leave",
                      "announce", "csend", "retry", "cancel", "closelink", "channel", "linktest", "open", "stoprx")}
            sched = re.fullmatch(r"/api/schedule(/[\w-]+(/(delete|skip|move|restore|radio|settle|keep|unheard|back|forget))?)?", u.path)   # schedule
            alert = re.fullmatch(r"/api/alerts/([\w@.%-]+)/(ready|snooze|skip|dismiss|unskip)", u.path)        # pre-net alert
            item = re.fullmatch(r"/api/items(?:/(\d+)(/delete)?)?", u.path)                             # minutes items
            close = re.fullmatch(r"/api/netclose/([\w-]+)/(end|undo|save_ncs)", u.path)                  # end of a net
            sec = re.fullmatch(r"/api/secrets/([A-Z_]+)(/test)?", u.path)                               # Settings: a key
            agent = re.fullmatch(r"/api/agent/(settings|radio|ask|rate|mark|stop|presence|txtest|topics|library|chat)(/[\w-]+)?", u.path)               # station agent
            scan = re.fullmatch(r"/api/scan/[\w-]+(/(antenna|next))?", u.path)                                   # HF scan
            rdo = re.fullmatch(r"/api/readout/(fetch|load|approve|read|url)", u.path)                      # read-out
            grk = re.fullmatch(r"/api/grokstt/(settings|run)", u.path)                                     # Grok STT
            # JSON only: a plain cross-site form cannot send it, so another web page cannot act for us
            if not (m or sched or who or fix or alert or item or close or sec or agent or scan or rdo or grk or u.path in routes) or not self.headers.get("Content-Type", "").startswith("application/json"):
                self.close_connection = True                   # its body is unread: never reuse the connection
                return self._json({"error": "not found"}, 404)
            try:
                cap = 28 * 1024 ** 2 if u.path in ("/api/agent/library", "/api/localplans/file", "/api/vara/file") else 512 * 1024   # a file (base64)
                n = int(self.headers.get("Content-Length") or 0)
                if n > cap:
                    self.close_connection = True
                    return self._json({"error": f"too large (at most {cap // 1024 ** 2 or 0.5} MB)"}, 413)
                body = json.loads(self.rfile.read(n) or b"{}")
                if u.path == "/api/agent/attend":                # an attended test (sender.attend): started only on
                    local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")   # the station PC
                    if not local and float(body.get("minutes") or 0) > 0:
                        return self._json({"error": "an attended test is started on the station PC itself"}, 403)
                    return self._json({"send": station.agent.sender.attend(body.get("minutes") or 0)})
                if agent:
                    if body.get("from") and agent.group(1) in ("presence", "stop"):   # another of the operator's stations
                        station.agent.sender.remote_from = (str(body["from"])[:12].upper(), time.monotonic())
                    return self._json(station.agent.post(u.path, body))
                if grk:
                    if grk.group(1) == "settings":
                        return self._json(station.grokstt.settings(body))
                    return self._json(station.grokstt.run_past(body.get("ids") or []))
                if scan:
                    return self._json(station.scan.post(u.path, body))
                if rdo:
                    return self._json(station.readout.post(u.path, body))
                if sched:
                    return self._json(station.nets.post(u.path, body))
                if sec:                                          # {"value": key | null}; /test asks the provider
                    from . import secrets
                    if sec.group(1) not in secrets.KEYS:
                        return self._json({"error": "unknown key"}, 404)
                    if sec.group(2):
                        return self._json(secrets.test(station.root, sec.group(1)))
                    out = secrets.write(station.root, sec.group(1), body.get("value"))
                    if sec.group(1) == "XAI_MANAGEMENT_KEY":     # read the account at once (station/aicost.py)
                        threading.Thread(target=station.costs.refresh, daemon=True).start()
                    return self._json(out)
                if close:                                       # End net / Not closed / Save net control
                    rid, act, key = close.group(1), close.group(2), str(body.get("key") or "") or None
                    if act == "end":
                        station.closer.end_now(rid, key)
                    elif act == "undo":
                        station.closer.undo(rid, key or "")
                    else:
                        station.closer.save_ncs(rid, key or "", body.get("call"))
                    return self._json(station.closer.state())
                if alert:
                    return self._json(station.nets.alerts.act(unquote(alert.group(1)), alert.group(2)))
                if item:
                    if not item.group(1):
                        return self._json(station.history.add_item(body))
                    if item.group(2):
                        return self._json(station.history.delete_item(int(item.group(1))))
                    return self._json(station.history.update_item(int(item.group(1)), body))
                if u.path == "/api/history/minutes":            # notes, net control, attendance corrections
                    return self._json(station.history.set_minutes(str(body.get("key") or ""), body))
                if u.path == "/api/aicost":                     # {budget_usd, low_credit_usd}
                    return self._json(station.costs.settings(body))
                if u.path == "/api/aicost/refresh":             # read the xAI account now (management key)
                    station.costs.refresh()
                    return self._json(station.costs.view())
                if u.path == "/api/history/summary":            # {key, action: rewrite | edit | clear, text}
                    return self._json(station.summary_post(body))
                if who:                                         # the operator's "Who?" ({"call": ""} = automatic)
                    try:
                        return self._json(with_who("tx", station.set_speaker(who.group(1), body.get("call"),
                                                                                  body.get("suggested")), station.voice_of))
                    except LookupError:
                        return self._json({"error": "no such transmission"}, 404)
                if fix:                                         # {"text": ...}, {"undo": true} or {"noise": true}
                    try:
                        return self._json(with_who("tx", station.correct(fix.group(1), body.get("text"),
                                                                         undo=bool(body.get("undo")),
                                                                         noise=bool(body.get("noise"))), station.voice_of))
                    except LookupError:
                        return self._json({"error": "no such transmission"}, 404)
                if u.path.startswith("/api/remote/"):            # Control my other stations from here (remote.py)
                    from .remote import Remote
                    r = Remote(station)
                    what = u.path.rsplit("/", 1)[1]
                    if what == "peers":
                        return self._json({"peers": r.set_peers(body.get("urls"))})
                    if what == "presence":
                        return self._json(r.presence_all(body.get("idx")))
                    return self._json(r.act(int(body.get("i", -1)), "stop"))
                if u.path.startswith("/api/einstein/") and body.get("radio"):   # Einstein is per radio: a radio's
                    from .varalink import radio_of                              # ARDOP modem id names the same radio
                    body["radio"] = radio_of(str(body["radio"]))
                if u.path == "/api/einstein/settings":           # {"radio", "on", "call"} / {"share_library"}
                    return self._json(station.einstein.settings(body))
                if u.path == "/api/einstein/notes":              # {"radio", "read": [ids] | null = all}
                    station.einstein.mail_read(str(body.get("radio") or ""), set(body["read"]) if body.get("read") else None)
                    return self._json({"notes": station.einstein.mail(str(body.get("radio") or ""))[-100:]})
                if u.path == "/api/einstein/ownerkey":           # {"key": ...} | {"new": true} | {"key": ""} = remove
                    from .einstein import Einstein
                    k = Einstein.new_owner_key() if body.get("new") else body.get("key")
                    r = station.einstein.set_owner_key(k)
                    return self._json(dict(r, key=k if body.get("new") else None))
                if u.path.startswith("/api/vara/"):              # VARA (varalink.py)
                    what = u.path.rsplit("/", 1)[1]
                    if what == "settings":
                        return self._json(station.vara.settings(body))
                    if what == "open":                           # a received file / its folder, on the station PC's screen
                        local = self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")
                        return self._json(station.vara.open_received(body.get("name"), str(body.get("how") or "folder"), local))
                    return self._json(station.vara.act(what, body))
                if u.path == "/api/radio":                       # 💾 marks, memory order, the radio (radiochan.py)
                    return self._json(_plans(station).radio_set(body))
                if u.path == "/api/adhoc":                       # reserve / unreserve / rename (adhoc.py)
                    return self._json(_plans(station).adhoc_set(body))
                if u.path.startswith("/api/pack/"):            # station packs (stationpack.py)
                    import base64 as _b64
                    from . import stationpack as SP
                    if u.path == "/api/pack/build":            # {parts: [...], own_files: bool} -> the file to send
                        doc = SP.build(station, body.get("parts") or SP.PARTS, bool(body.get("own_files")))
                        data = SP.dumps(doc)
                        return self._json({"name": SP.name_for(doc), "bytes": len(data), "counts": SP.counts(doc),
                                           "data": _b64.b64encode(data).decode()})
                    p = station.vara.inbox_file(str(body.get("name") or ""))
                    if not p:
                        raise ValueError("that file is no longer in the VARA inbox")
                    doc = SP.read(p)
                    if u.path == "/api/pack/review":
                        return self._json(SP.review(station, doc))
                    return self._json(SP.install(station, doc, body.get("choice") or {}))
                if u.path in ("/api/nets/share/preview", "/api/nets/share/install"):   # {"name": a .hsnets file in a VARA inbox}
                    from . import netshare
                    p = station.vara.inbox_file(str(body.get("name") or ""))
                    if not p:
                        raise ValueError("that file is no longer in the VARA inbox")
                    return self._json((netshare.preview if u.path.endswith("preview") else netshare.install)(station, p))
                if u.path == "/api/adhoc/install":               # {"name": a .hsadhoc file in a VARA inbox}
                    return self._json(_plans(station).adhoc_install(station.vara.inbox_file(str(body.get("name") or ""))))
                if u.path == "/api/adhoc/import":                # {"data": an export, "replace": bool}
                    return self._json(_plans(station).adhoc_import(body.get("data"), bool(body.get("replace"))))
                if u.path.startswith("/api/localplans/"):        # Nets -> Plans (localplans.py)
                    lp, what = _plans(station), u.path.rsplit("/", 1)[1]
                    if what == "settings":
                        return self._json(lp.settings(body))
                    if what == "search":
                        return self._json(lp.search(body))
                    if what == "keep":
                        return self._json(lp.keep(body.get("ids")))
                    if what == "drop":
                        return self._json(lp.drop(body.get("ids")))
                    if what == "net":
                        return self._json(lp.add_net(str(body.get("id") or ""), body.get("radio")))
                    if what == "ingest":                     # read the saved plans again
                        return self._json(lp.ingest(force=bool(body.get("force")), keys=body.get("keys")))
                    if what == "choose":                     # {key, on, again}: into the band plan or out
                        return self._json(lp.choose(str(body.get("key") or ""), bool(body.get("on")),
                                                    bool(body.get("again"))))
                    if what == "source":                     # {key, excluded, authority}
                        return self._json(lp.set_source(str(body.get("key") or ""), body.get("excluded"),
                                                        body.get("authority")))
                    if what == "copies":
                        lp.save_copies(background=True, urls=[str(u_) for u_ in body.get("urls") or []] or None)
                        return self._json(lp.state())
                    import base64
                    try:
                        data = base64.b64decode(str(body.get("data") or ""), validate=True)
                    except ValueError:
                        raise ValueError("the file did not arrive whole: try again") from None
                    return self._json(lp.add_file(str(body.get("name") or ""), data))
                if u.path == "/api/netfind/settings":            # {km, hf_km, address, gps: {lat, lon, acc_m} | null, hf}
                    return self._json(_finder(station).settings(body))
                if u.path == "/api/netfind/search":              # {"bands": "HF"|"VU"|null, km, hf_km, hf, interests}
                    return self._json(_finder(station).search(body.get("bands"), body))
                if u.path == "/api/netfind/add":                 # {"ids", "radios": {found id: radio id}, "anyway": [ids]}
                    return self._json(_finder(station).add(body.get("ids"), body.get("radios"), body.get("anyway")))
                if u.path == "/api/nets/assign":                # {"choices": {group key: radio id}}
                    from . import netassign
                    return self._json(netassign.assign(station, body.get("choices") or {}))
                if u.path in ("/api/settings-pack/preview", "/api/settings-pack/apply"):    # {"doc", "radio_map"}
                    from . import portable
                    fn = portable.preview if u.path.endswith("preview") else portable.apply
                    return self._json(fn(station, body.get("doc"), body.get("radio_map")))
                if u.path in ("/api/local-names", "/api/local-names/import"):    # {"names", "area"} | {"pack"} | {"url"}
                    return self._json(station.local_names("import" if u.path.endswith("import") else "save", body))
                if u.path == "/api/learned":                    # {"action": accept|ignore|unignore|remove, heard, say}
                    return self._json(station.learned(str(body.get("action") or ""), str(body.get("heard") or ""),
                                                      str(body.get("say") or "")) if body.get("action")
                                      else station.learned())
                if u.path == "/api/settings":
                    return self._json(station.set_operator(body))
                if u.path == "/api/position/lookup":           # coordinates from this PC or Winlink Express (not saved)
                    return self._json(station.position_lookup(body))
                if u.path == "/api/page/reload":                  # every open dashboard on another build reloads
                    station.bus.publish("reload", {"page": _page_build()})
                    with pages_lock:
                        return self._json({"page": _page_build(), "open": {k: v for k, v in pages.items() if v > 0}})
                if u.path == "/api/pc/measure":                   # Settings → This PC → Measure this PC again
                    return self._json(station.pc_measure())
                if u.path == "/api/maps/settings":                # {extra: "Sangamon, IL\n...", auto: bool}
                    return self._json(station.maps.settings(body))
                if u.path == "/api/maps/area":                    # the counties around the grid square, now
                    return self._json(station.maps.area_preview())
                if u.path == "/api/maps/build":                   # build / update the offline area map (minutes)
                    return self._json(station.maps.build())
                if u.path == "/api/maps/marks":                   # add / change a mark {id?, name, note, status, geometry}
                    return self._json(station.maps.save_mark(body))
                if u.path == "/api/maps/marks/delete":            # {id}
                    return self._json(station.maps.delete_mark(str(body.get("id") or "")))
                if u.path == "/api/maps/marks/file":              # {ids, title}: the file "Send to a station" queues
                    import base64
                    name, data, info = station.maps.marks_file(body.get("ids") or [], str(body.get("title") or ""))
                    return self._json(dict(info, name=name, data=base64.b64encode(data).decode("ascii")))
                if u.path == "/api/maps/reopen":                  # {name}: a declined / removed map, back for a decision
                    f = station.vara.inbox_file(str(body.get("name") or ""))
                    if f is None:
                        raise ValueError("that file is no longer on this station")
                    station.maps.reopen(f)
                    return self._json(station.maps.view())
                if u.path == "/api/maps/received":                # {name, action}: accept / decline / show / hide / remove
                    return self._json(station.maps.act(str(body.get("name") or ""), str(body.get("action") or "")))
                if u.path == "/api/pc/saver":                     # header: Performance mode off to save the battery
                    return self._json({"awake": station.set_awake_saver(bool(body.get("on")))})
                if u.path == "/api/pc/seen":                      # the one-time notice: what the station changes
                    return self._json(station.pc_seen())
                if u.path == "/api/radio-list":                   # Radios…: save the list (the station restarts)
                    return self._json(station.save_radios(body))
                if u.path == "/api/winlink/preview":
                    return self._json(station.winlink_preview(body.get("radio"), body.get("start"), body.get("end"),
                                                              body.get("title")))
                if u.path == "/api/winlink/send":
                    return self._json(station.winlink_send(body))
                if u.path == "/api/winlink/helper/poll":         # a Winlink helper on another PC asks for its jobs
                    return self._json(station.wlhelpers.poll(body, self.client_address[0]))
                if u.path == "/api/winlink/helper/done":
                    return self._json(station.wlhelpers.done(body))
                if u.path == "/api/test":
                    return self._json(station.score_test(body.get("radio"), body.get("tx")))
                if u.path == "/api/accurate" and body.get("ids"):          # older transmissions, by id
                    return self._json({"jobs": station.accurate_past(body["ids"])})
                if u.path == "/api/accurate":
                    return self._json(station.accurate_now(body.get("radio"), body.get("start"), body.get("end"),
                                                           bool(body.get("force"))))
                if m.group(2) == "stop":
                    return self._json(station.set_stopped(m.group(1), bool(body.get("stopped", True))))
                if m.group(2) == "pause":
                    return self._json(station.set_paused(m.group(1), bool(body.get("paused", True))))
                if m.group(2) == "listen":                       # schedule: listen only during nets
                    return self._json(station.nets.set_listen(m.group(1), body))
                if m.group(2) == "clear":
                    return self._json(station.clear_radio(m.group(1)))
                if m.group(2) == "setup":                        # the card: antenna (HF | VHF/UHF), nets | Winlink only
                    return self._json(station.set_radio_setup(m.group(1), body))
                if m.group(2) == "level":                        # Set level…: {"action": "auto"} | {"db"} | {"step"}
                    return self._json(station.set_level(m.group(1), body))
                cat = getattr(station, "cat", None)
                if cat is not None and cat.has(m.group(1)):        # a CAT radio: Change tunes the radio itself
                    return self._json(cat.tune_now(m.group(1), body.get("freq_mhz"), body.get("mode"), typed=True))
                return self._json(station.set_radio(m.group(1), body.get("freq_mhz"), body.get("mode"), typed=True))
            except (RuntimeError, FileNotFoundError) as e:
                return self._json({"error": str(e)}, 409)
            except NoSuchNet:
                return self._json({"error": "no such net"}, 404)
            except KeyError:
                return self._json({"error": "no such radio"}, 404)
            except LookupError:
                return self._json({"error": "not found"}, 404)
            except (ValueError, TypeError) as e:
                return self._json({"error": str(e) or "bad request"}, 400)

        def _events(self):
            build = (parse_qs(urlparse(self.path).query).get("page") or ["unknown"])[0][:16] or "unknown"
            if not re.fullmatch(r"[0-9a-f]{16}|unknown", build):
                build = "unknown"
            with pages_lock:
                pages[build] = pages.get(build, 0) + 1
            q = station.bus.subscribe()
            station.viewer(True)                               # a dashboard is open (keep awake + engine check)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            try:
                self._emit("snapshot", with_who("snapshot", station.snapshot(), station.voice_of))
                while True:
                    try:
                        kind, data = q.get(timeout=15)
                        self._emit(kind, with_who(kind, data, station.voice_of))
                    except queue.Empty:
                        self.wfile.write(b": keepalive\n\n"); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                with pages_lock:
                    pages[build] = pages.get(build, 1) - 1
                station.bus.unsubscribe(q)
                station.viewer(False)
                self.close_connection = True

        def _emit(self, kind, data):
            self.wfile.write(f"event: {kind}\ndata: {json.dumps(data, default=str)}\n\n".encode())
            self.wfile.flush()

    return H


def serve(station, host="0.0.0.0", port=8091) -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer((host, port), make_handler(station))
    srv.daemon_threads = True
    return srv
