"""HAM Sidekick Station in QGIS.

The station (station/maps.py) copies this plugin into the QGIS profile, writes station.json beside it (where its maps
folder is) and switches it on. Then:

* A map received over VARA (GeoJSON, GPX, KML) appears by itself: the station writes data/maps/request.json
  {"action": "show", "name": ...}; this plugin reads it every 2 s (and once QGIS has finished starting, when the
  station started QGIS for it), adds the map to the group "Received maps", styles and labels it, zooms to it, raises
  the window and says who sent it in the message bar.
* The toolbar button "HAM Sidekick map" (and request "area") adds the offline area map the station built
  (data/maps/area.json names its GeoPackage) under "Area map", and zooms to the area.
* An empty project gets the area map under a received map, so the map makes sense on its own.

Nothing here transmits or reaches the internet. A request is done once (its id is remembered) and one older than
15 minutes is ignored (QGIS opened by hand a day later does not jump to an old map).
"""
import json
import os
import time
from pathlib import Path

from qgis.core import (Qgis, QgsCoordinateReferenceSystem, QgsCoordinateTransform, QgsLayerTreeGroup, QgsProject,
                       QgsProviderRegistry, QgsRasterLayer, QgsRectangle, QgsSettings, QgsVectorLayer)
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction, QPushButton

from . import styles

HERE = Path(__file__).resolve().parent
AREA_GROUP = "Area map (OpenStreetMap)"
RECEIVED_GROUP = "Received maps"
ORDER = ["tint", "hillshade", "contours", "water", "waterways", "counties", "rail", "roads", "gates", "trailheads", "peaks",
         "towers", "aviation", "poi", "places"]                # bottom to top
RASTERS = ("tint", "hillshade")
ONLINE_GROUP = "Online maps (need internet)"
# USGS The National Map basemaps (public domain): used only when ticked, and only with internet
ONLINE = [("USGS aerial photos (online)", "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"),
          ("USGS Topo (online)", "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}")]
FADE = 0.35            # the area map while a received map is looked at (owner 2026-12-06: "can't make out what you added")
TITLES = {"counties": "Counties", "water": "Lakes and reservoirs", "waterways": "Rivers and streams", "rail": "Railways",
          "roads": "Roads, tracks and trails", "gates": "Gates", "trailheads": "Trailheads", "peaks": "Peaks",
          "towers": "Radio towers", "aviation": "Airports and helipads", "poi": "Hospitals, fire, police, schools…",
          "places": "Towns", "tint": "Elevation (tint)", "hillshade": "Terrain (shaded relief)",
          "contours": "Contours (200 ft; 1000 ft heavier)"}
MAX_AGE_S = 15 * 60
KIND = {Qgis.GeometryType.Point: "places", Qgis.GeometryType.Line: "roads and routes", Qgis.GeometryType.Polygon: "areas"}


def station() -> dict:
    try:
        return json.loads((HERE / "station.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def due(req: dict, last_id: str, now: float) -> bool:
    """Is this request still to be done? (pure: tests call it)"""
    return bool(req) and req.get("id") != last_id and now - float(req.get("at") or 0) <= MAX_AGE_S


class HamSidekickPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.timer = None
        self.action = None
        self.fade = None

    # ----- QGIS's plugin hooks
    def initGui(self):  # noqa: N802
        self.action = QAction(QIcon(str(HERE / "icon.svg")), "HAM Sidekick map", self.iface.mainWindow())
        self.action.setToolTip("HAM Sidekick map: the station's offline area map, and every map received over the air")
        self.action.triggered.connect(self.open_area)
        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToMenu("HAM Sidekick Station", self.action)
        self.fade = QAction(QIcon(str(HERE / "fade.svg")), "Fade the area map", self.iface.mainWindow())
        self.fade.setCheckable(True)
        self.fade.setToolTip("Fade the area map so the maps received over the air stand out (on by itself when one arrives)")
        self.fade.toggled.connect(self.set_fade)
        self.iface.addToolBarIcon(self.fade)
        self.iface.addPluginToMenu("HAM Sidekick Station", self.fade)
        self.timer = QTimer()
        self.timer.timeout.connect(self.poll)
        self.timer.start(2000)
        try:
            self.iface.initializationCompleted.connect(self.poll)
        except (AttributeError, TypeError):
            QTimer.singleShot(3000, self.poll)

    def unload(self):
        if self.timer:
            self.timer.stop()
        for a in (self.action, self.fade):
            if a:
                self.iface.removeToolBarIcon(a)
                self.iface.removePluginMenu("HAM Sidekick Station", a)

    # ----- where things are
    def maps_dir(self) -> Path | None:
        d = station().get("maps")
        return Path(d) if d else None

    def poll(self):
        d = self.maps_dir()
        if not d:
            return
        try:
            req = json.loads((d / "request.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        s = QgsSettings()
        if not due(req, s.value("hamsidekick/last_request", ""), time.time()):
            return
        s.setValue("hamsidekick/last_request", req.get("id"))
        try:
            if req.get("action") == "show" and req.get("name"):
                self.show_received(d / "received" / Path(req["name"]).name)
            elif req.get("action") == "area":
                self.refresh_area(d)
        except Exception as e:  # noqa: BLE001 - said in the message bar, never a Python error dialog
            self.iface.messageBar().pushMessage("HAM Sidekick", f"Could not show the map: {e}",
                                                level=Qgis.MessageLevel.Warning, duration=15)

    # ----- the area map
    def area(self, d: Path) -> dict | None:
        try:
            a = json.loads((d / "area.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return a if (d / a.get("gpkg", "")).exists() else None

    def _group(self, name: str, top: bool = False) -> QgsLayerTreeGroup:
        root = QgsProject.instance().layerTreeRoot()
        g = root.findGroup(name)
        if g is None:
            g = root.insertGroup(0, name) if top else root.addGroup(name)
        return g

    def add_area(self, d: Path) -> bool:
        """The offline area map under its group (again, when the station built a newer one). False when none."""
        a = self.area(d)
        if not a:
            return False
        proj = QgsProject.instance()
        gp = str(d / a["gpkg"])
        g = proj.layerTreeRoot().findGroup(AREA_GROUP)
        if g is not None:
            have = [n.layer() for n in g.findLayers() if n.layer()]
            if have and all(gp in lyr.source() for lyr in have):
                return True                                   # already the current map
            for lyr in have:
                proj.removeMapLayer(lyr.id())
        else:
            g = self._group(AREA_GROUP)
        if not proj.crs().isValid() or not proj.mapLayers():
            proj.setCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        terrain = a.get("terrain") or {}
        for name in reversed(ORDER):                          # top of the group = drawn last
            if name in RASTERS:
                f = terrain.get(name)
                if not f or not (d / f).exists():
                    continue
                lyr = QgsRasterLayer(str(d / f), TITLES[name])
            else:
                lyr = QgsVectorLayer(f"{gp}|layername={name}", TITLES.get(name, name), "ogr")
            if not lyr.isValid():
                continue
            styles.style_area(lyr, name)
            lyr.setAttribution("US Census Bureau" if name == "counties" else "USGS 3D Elevation Program"
                               if name in RASTERS or name == "contours" else "(c) OpenStreetMap contributors (ODbL)")
            proj.addMapLayer(lyr, False)
            g.addLayer(lyr)
        g.setExpanded(False)
        self.add_online()
        if self.fade is not None and self.fade.isChecked():
            self.set_fade(True)
        return True

    def add_online(self):
        """USGS Topo and aerial photos as tiles from the internet, at the bottom, unticked: offline the area map is
        all there is; with internet, tick one for detail the offline map does not have."""
        root = QgsProject.instance().layerTreeRoot()
        if root.findGroup(ONLINE_GROUP) is not None:
            return
        g = root.addGroup(ONLINE_GROUP)
        for title, url in ONLINE:
            uri = "type=xyz&zmin=0&zmax=16&url=" + url.replace("{", "%7B").replace("}", "%7D")
            lyr = QgsRasterLayer(uri, title, "wms")
            if not lyr.isValid():
                continue
            lyr.setAttribution("USGS The National Map")
            QgsProject.instance().addMapLayer(lyr, False)
            g.addLayer(lyr).setItemVisibilityChecked(False)
        g.setItemVisibilityChecked(False)
        g.setExpanded(False)

    def set_fade(self, on: bool):
        """The area map faded (or not), so a received map stands out."""
        g = QgsProject.instance().layerTreeRoot().findGroup(AREA_GROUP)
        if g is None:
            return
        for n in g.findLayers():
            lyr = n.layer()
            if lyr is None:
                continue
            base = lyr.customProperty("hamsidekick/opacity")
            if base is None:
                base = lyr.opacity()
                lyr.setCustomProperty("hamsidekick/opacity", base)
            lyr.setOpacity(float(base) * (FADE if on else 1.0))
            lyr.triggerRepaint()
        if self.fade is not None and self.fade.isChecked() != on:
            self.fade.blockSignals(True)
            self.fade.setChecked(on)
            self.fade.blockSignals(False)

    def refresh_area(self, d: Path):
        self.set_fade(False)
        if self.add_area(d):
            a = self.area(d)
            b = a.get("bbox")
            if b:
                self.zoom(QgsRectangle(b[0], b[1], b[2], b[3]), QgsCoordinateReferenceSystem("EPSG:4326"))
            self.iface.messageBar().pushMessage(
                "HAM Sidekick", f"Area map built {a.get('built', '')[:16].replace('T', ' ')}: "
                + ", ".join(f"{c[0]} {c[1]}" for c in a.get("counties", [])) + ". Map data (c) OpenStreetMap contributors.",
                level=Qgis.MessageLevel.Info, duration=8)

    def open_area(self):
        d = self.maps_dir()
        if not d or not self.area(d):
            self.iface.messageBar().pushMessage(
                "HAM Sidekick", "No area map yet: build it on the station's dashboard (Settings → Maps).",
                level=Qgis.MessageLevel.Warning, duration=12)
            return
        self.refresh_area(d)
        rd = d / "received"
        if rd.exists():                                       # every received map not on the map yet
            for f in sorted(rd.iterdir(), key=lambda p: p.stat().st_mtime):
                if f.suffix.lower() in (".geojson", ".gpx", ".kml") and not self._loaded(f):
                    self.add_received(f)

    # ----- received maps
    def _loaded(self, path: Path) -> bool:
        g = QgsProject.instance().layerTreeRoot().findGroup(RECEIVED_GROUP)
        return g is not None and any(n.layer() and str(path) in n.layer().source() for n in g.findLayers())

    def _meta(self, path: Path) -> dict:
        try:
            return json.loads(Path(str(path) + ".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def add_received(self, path: Path) -> list:
        """Each part of the file (points, lines, polygons; GPX waypoints / tracks) as its own layer."""
        meta = self._meta(path)
        when = time.strftime("%H:%M", time.localtime(meta.get("at") or path.stat().st_mtime))
        title = meta.get("title") or path.stem
        who = meta.get("peer") or ""
        g = self._group(RECEIVED_GROUP, top=True)
        proj = QgsProject.instance()
        out = []
        try:                                              # a GeoJSON with lines and points: one layer of each
            subs = QgsProviderRegistry.instance().querySublayers(str(path), Qgis.SublayerQueryFlag.ResolveGeometryType)
        except (AttributeError, TypeError):
            subs = QgsProviderRegistry.instance().querySublayers(str(path))
        for sd in subs:
            if sd.featureCount() == 0:
                continue
            lyr = QgsVectorLayer(sd.uri(), title, "ogr")
            if not lyr.isValid():
                continue
            part = ""
            if len(subs) > 1:                                 # GPX waypoints / tracks, or the points and the lines
                part = sd.name() if len({x.name() for x in subs}) > 1 else KIND.get(lyr.geometryType(), "")
            lyr.setName(f"{title}{' · ' + part if part and part != path.stem else ''} — {who + ' ' if who else ''}{when}")
            styles.style_received(lyr)
            proj.addMapLayer(lyr, False)
            g.insertLayer(0, lyr)
            out.append(lyr)
        g.setExpanded(True)
        return out

    def show_received(self, path: Path):
        if not path.exists():
            raise ValueError(f"{path.name} is not in the station's maps folder")
        empty = not QgsProject.instance().mapLayers()
        d = self.maps_dir()
        if empty and d:
            self.add_area(d)                                  # a map alone on white means little
        layers = [] if self._loaded(path) else self.add_received(path)
        if not layers:
            g = QgsProject.instance().layerTreeRoot().findGroup(RECEIVED_GROUP)
            layers = [n.layer() for n in g.findLayers() if n.layer() and str(path) in n.layer().source()] if g else []
        if not layers:
            raise ValueError(f"nothing to draw in {path.name}")
        ext = None
        for lyr in layers:
            e = QgsCoordinateTransform(lyr.crs(), QgsProject.instance().crs(), QgsProject.instance()) \
                .transformBoundingBox(lyr.extent())
            if ext is None:
                ext = QgsRectangle(e)
            else:
                ext.combineExtentWith(e)
        self.set_fade(True)                                   # the area map fades: what arrived stands out
        self.zoom(ext, None)
        for lyr in layers:                                    # and flashes, so the eye finds it
            try:
                self.iface.mapCanvas().flashFeatureIds(lyr, list(lyr.allFeatureIds()), flashes=4, duration=600)
            except Exception:  # noqa: BLE001
                pass
        meta = self._meta(path)
        self.raise_window()
        bar = self.iface.messageBar()
        msg = (f"{meta.get('title') or path.stem}: {meta.get('count', '?')} item(s)"
               + (f" from {meta['peer']}" if meta.get("peer") else "")
               + (f"; {meta['approximate']} approximate (dashed)" if meta.get("approximate") else "")
               + ". Hover a feature for its notes (Map Tips).")
        w = bar.createMessage("🗺 Map received", msg)
        btn = QPushButton("Zoom to it")
        btn.clicked.connect(lambda: self.zoom(ext, None))
        w.layout().addWidget(btn)
        full = QPushButton("Full area map")
        full.clicked.connect(lambda: self.set_fade(False))
        w.layout().addWidget(full)
        bar.pushWidget(w, Qgis.MessageLevel.Success, 30)

    # ----- the view
    def zoom(self, rect, crs):
        if rect is None:
            return
        rect = QgsRectangle(rect)
        proj = QgsProject.instance()
        if crs is not None:
            rect = QgsCoordinateTransform(crs, proj.crs(), proj).transformBoundingBox(rect)
        if rect.width() == 0 and rect.height() == 0:          # a single point: a sensible neighbourhood around it
            c = rect.center()
            rect = QgsRectangle(c.x() - 1500, c.y() - 1500, c.x() + 1500, c.y() + 1500) \
                if not proj.crs().isGeographic() else QgsRectangle(c.x() - 0.015, c.y() - 0.015, c.x() + 0.015, c.y() + 0.015)
        else:
            rect.scale(1.15)
        canvas = self.iface.mapCanvas()
        canvas.setExtent(rect)
        canvas.refresh()

    def raise_window(self):
        w = self.iface.mainWindow()
        try:
            w.setWindowState((w.windowState() & ~Qt.WindowState.WindowMinimized) | Qt.WindowState.WindowActive)
            w.show()
            w.raise_()
            w.activateWindow()
        except Exception:  # noqa: BLE001
            pass


if os.environ.get("HAMSIDEKICK_PLUGIN_SELFTEST"):          # python-qgis: import check only
    print("hamsidekick plugin imports ok")
