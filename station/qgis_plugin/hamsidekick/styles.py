"""How the area map and received maps look in QGIS. Made for reading at a glance in an EOC or a vehicle: received
maps stand out (thick magenta, red points, bold labels); the area map stays quiet underneath. Something found on the
station's map is drawn solid; something only "approximate" (coordinates given, not found) is dashed or hollow."""
from qgis.core import (Qgis, QgsFillSymbol, QgsLineSymbol, QgsMarkerSymbol, QgsPalLayerSettings,
                       QgsRuleBasedRenderer, QgsSimpleLineSymbolLayer, QgsSimpleMarkerSymbolLayer, QgsSymbol,
                       QgsTextBufferSettings, QgsTextFormat, QgsVectorLayerSimpleLabeling)
from qgis.PyQt.QtGui import QColor, QFont, QPainter

RECEIVED = "#d6007e"          # magenta: never used by the area map, visible on light and dark
APPROX = "#d6007e"


def _rules(layer, rules, symbol_type):
    """rules: [(label, filter or None, symbol props, max scale denominator or 0)]"""
    root = QgsRuleBasedRenderer.Rule(None)
    for label, flt, props, max_den in rules:
        sym = props if isinstance(props, QgsSymbol) else symbol_type.createSimple(props)
        r = QgsRuleBasedRenderer.Rule(sym)
        r.setLabel(label)
        if flt:
            r.setFilterExpression(flt)
        if max_den:
            r.setMaximumScale(0)
            r.setMinimumScale(max_den)          # shown only when zoomed in further than 1:max_den
        root.appendChild(r)
    layer.setRenderer(QgsRuleBasedRenderer(root))


def _labels(layer, field, size=8.0, bold=False, color="#222222", line=False, max_den=0, buffer=True, halo=0.8):
    s = QgsPalLayerSettings()
    s.fieldName = field
    s.isExpression = not field.isidentifier()
    s.enabled = True
    f = QgsTextFormat()
    font = QFont("Segoe UI")
    font.setBold(bold)
    f.setFont(font)
    f.setSize(size)
    f.setColor(QColor(color))
    if buffer:
        b = QgsTextBufferSettings()
        b.setEnabled(True)
        b.setSize(halo)
        b.setColor(QColor("white"))
        f.setBuffer(b)
    s.setFormat(f)
    if line:
        s.placement = Qgis.LabelPlacement.Curved
    if max_den:
        s.scaleVisibility = True
        s.minimumScale = max_den
        s.maximumScale = 0
    layer.setLabeling(QgsVectorLayerSimpleLabeling(s))
    layer.setLabelsEnabled(True)


ROADS = [
    ("Motorway, trunk", "highway IN ('motorway','motorway_link','trunk','trunk_link')",
     {"line_color": "#e8583a", "line_width": "1.4", "capstyle": "round"}, 0),
    ("Primary", "highway IN ('primary','primary_link')", {"line_color": "#f29d38", "line_width": "1.1"}, 0),
    ("Secondary", "highway IN ('secondary','secondary_link')", {"line_color": "#e8c33a", "line_width": "0.9"}, 0),
    ("Tertiary, rural", "highway IN ('tertiary','tertiary_link','unclassified')",
     {"line_color": "#7a7a7a", "line_width": "0.6"}, 0),
    ("Town streets", "highway IN ('residential','living_street','road')",
     {"line_color": "#9a9a9a", "line_width": "0.4"}, 150000),
    ("Service", "highway = 'service'", {"line_color": "#b5b5b5", "line_width": "0.3"}, 40000),
    ("Track (dirt / forest road)", "highway = 'track'",
     {"line_color": "#8a6d3b", "line_width": "0.5", "line_style": "dash"}, 250000),
    ("Trail", "highway IN ('path','bridleway')",
     {"line_color": "#3f7f3a", "line_width": "0.4", "line_style": "dot"}, 100000),
]
POI = [
    ("Hospital, clinic", "kind = 'medical'", {"name": "cross_fill", "color": "#d62828", "size": "3.6",
                                              "outline_color": "white"}, 0),
    ("Fire station", "kind = 'fire'", {"name": "square", "color": "#e85d04", "size": "2.8", "outline_color": "white"}, 0),
    ("Police, ranger, court", "kind = 'police'", {"name": "square", "color": "#1d4ed8", "size": "2.8",
                                                  "outline_color": "white"}, 0),
    ("School (shelter?)", "kind = 'school'", {"name": "circle", "color": "#7c3aed", "size": "2.4",
                                              "outline_color": "white"}, 60000),
    ("Church, meetinghouse", "kind = 'worship'", {"name": "circle", "color": "#15803d", "size": "2.0",
                                                  "outline_color": "white"}, 25000),
    ("Town hall, library, community", "kind = 'civic'", {"name": "diamond", "color": "#475569", "size": "2.4",
                                                         "outline_color": "white"}, 60000),
    ("Fuel", "kind = 'fuel'", {"name": "triangle", "color": "#92400e", "size": "2.2", "outline_color": "white"}, 40000),
    ("Shelter", "kind = 'shelter'", {"name": "pentagon", "color": "#0f766e", "size": "2.4",
                                     "outline_color": "white"}, 60000),
    ("Other", None, {"name": "circle", "color": "#64748b", "size": "1.6"}, 20000),
]


def _smooth(layer):
    try:
        from qgis.core import QgsBilinearRasterResampler, QgsCubicRasterResampler
        layer.resampleFilter().setZoomedInResampler(QgsCubicRasterResampler())
        layer.resampleFilter().setZoomedOutResampler(QgsBilinearRasterResampler())
        layer.resampleFilter().setMaxOversampling(2.0)
    except Exception:  # noqa: BLE001 - a plain raster still draws
        pass


def style_area(layer, name: str):
    """One layer of the offline area map (its GeoPackage layer name, or tint / hillshade)."""
    if name in ("tint", "hillshade"):
        _smooth(layer)                                   # zoomed in: smooth slopes, not 30 m squares
    if name == "tint":                                   # elevation colours under everything
        layer.setOpacity(0.9)
        return
    if name == "hillshade":                              # shaded relief, multiplied over the tint: darker on shadowed slopes
        layer.setBlendMode(QPainter.CompositionMode.CompositionMode_Multiply)
        layer.setOpacity(0.42)
        return
    if name == "contours":
        _rules(layer, [("Index (every 1000 ft)", "idx = 1", {"line_color": "#9c7553", "line_width": "0.32"}, 300000),
                       ("Every 200 ft", "idx = 0", {"line_color": "#b89878", "line_width": "0.16"}, 100000)],
               QgsLineSymbol)
        _labels(layer, "CASE WHEN idx = 1 THEN elev_ft || ' ft' END", size=6.5, color="#7c5a3c", line=True, max_den=60000)
        return
    if name == "counties":
        layer.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "0,0,0,0", "outline_color": "#555555",
                                                               "outline_width": "0.7", "outline_style": "dash"}))
        _labels(layer, "NAME || ' Co.'", size=10, bold=True, color="#555555")
    elif name == "water":
        layer.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "#a8d4f0", "outline_style": "no"}))
    elif name == "waterways":
        _rules(layer, [("River, canal", "waterway IN ('river','canal')", {"line_color": "#5aa7dc", "line_width": "0.7"}, 0),
                       ("Stream", None, {"line_color": "#8cc4ea", "line_width": "0.3"}, 150000)], QgsLineSymbol)
        _labels(layer, "name", size=7, color="#2b6ea3", line=True, max_den=60000)
    elif name == "rail":
        layer.renderer().setSymbol(QgsLineSymbol.createSimple({"line_color": "#555555", "line_width": "0.5",
                                                               "line_style": "dash"}))
    elif name == "roads":
        _rules(layer, ROADS, QgsLineSymbol)
        _labels(layer, "coalesce(name, ref)", size=7.5, color="#333333", line=True, max_den=80000)
    elif name == "places":
        _rules(layer, [("City, town", "place IN ('city','town')", {"name": "circle", "color": "#111111", "size": "2.2",
                                                                    "outline_color": "white"}, 0),
                       ("Village, hamlet", None, {"name": "circle", "color": "#444444", "size": "1.4"}, 250000)],
               QgsMarkerSymbol)
        _labels(layer, "name", size=9, bold=True, color="#111111")
    elif name == "poi":
        _rules(layer, POI, QgsMarkerSymbol)
        _labels(layer, "name", size=7, color="#333333", max_den=40000)
    elif name == "aviation":
        layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "triangle", "color": "#0369a1", "size": "3",
                                                                 "outline_color": "white"}))
        _labels(layer, "name", size=7, color="#0369a1", max_den=150000)
    elif name == "towers":
        layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "cross2", "color": "#000000", "size": "2.6",
                                                                 "outline_color": "#000000", "outline_width": "0.5"}))
        layer.setScaleBasedVisibility(True)
        layer.setMinimumScale(150000)
        layer.setMaximumScale(0)
    elif name == "peaks":
        layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "triangle", "color": "#7c4a1e", "size": "2.2"}))
        _labels(layer, "name || coalesce('  ' || ele || ' m', '')", size=7, color="#7c4a1e", max_den=150000)
    elif name == "trailheads":
        layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "star", "color": "#3f7f3a", "size": "2.6"}))
        layer.setScaleBasedVisibility(True)
        layer.setMinimumScale(100000)
        layer.setMaximumScale(0)
    elif name == "gates":
        layer.renderer().setSymbol(QgsMarkerSymbol.createSimple({"name": "square", "color": "#000000", "size": "1.2"}))
        layer.setScaleBasedVisibility(True)
        layer.setMinimumScale(15000)
        layer.setMaximumScale(0)


def _cased_line(color: str, width: float, dash: bool = False) -> QgsLineSymbol:
    """A line with a white edge under it: stands out on any map (roads, relief, aerial photos)."""
    sym = QgsLineSymbol.createSimple({"line_color": "255,255,255,235", "line_width": str(width + 1.8),
                                      "capstyle": "round", "joinstyle": "round"})
    top = QgsSimpleLineSymbolLayer.create({"line_color": color, "line_width": str(width), "capstyle": "round",
                                           "joinstyle": "round", **({"line_style": "dash"} if dash else {})})
    sym.appendSymbolLayer(top)
    return sym


def _ringed_point(fill: str, size: float, hollow: bool = False) -> QgsMarkerSymbol:
    sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": "255,255,255,235", "size": str(size + 2.0),
                                        "outline_style": "no"})
    sym.appendSymbolLayer(QgsSimpleMarkerSymbolLayer.create({
        "name": "circle", "size": str(size), "color": "255,255,255,0" if hollow else fill,
        "outline_color": fill if hollow else "white", "outline_width": "1.0" if hollow else "0.6"}))
    return sym


def style_received(layer):
    """A received map: magenta lines, red points; dashed / hollow where its source says 'approximate'."""
    g = layer.geometryType()
    approx = "\"source\" = 'approximate'" if layer.fields().indexOf("source") >= 0 else None
    if g == Qgis.GeometryType.Line:
        rules = [("Approximate", approx, _cased_line(APPROX, 1.8, dash=True), 0)] if approx else []
        rules.append(("From the map" if approx else "Received", f"NOT ({approx})" if approx else None,
                      _cased_line(RECEIVED, 2.6), 0))
        _rules(layer, rules, QgsLineSymbol)
        _labels(layer, _label_field(layer), size=10, bold=True, color=RECEIVED, line=True, halo=1.2)
    elif g == Qgis.GeometryType.Point:
        rules = [("Approximate", approx, _ringed_point(APPROX, 4.6, hollow=True), 0)] if approx else []
        rules.append(("From the map" if approx else "Received", f"NOT ({approx})" if approx else None,
                      _ringed_point("#e11d48", 4.2), 0))
        _rules(layer, rules, QgsMarkerSymbol)
        _labels(layer, _label_field(layer), size=10, bold=True, color="#9f1239", halo=1.2)
    elif g == Qgis.GeometryType.Polygon:
        layer.renderer().setSymbol(QgsFillSymbol.createSimple({"color": "214,0,126,50", "outline_color": RECEIVED,
                                                               "outline_width": "1.0"}))
        _labels(layer, _label_field(layer), size=9, bold=True, color=RECEIVED)
    names = [f.name() for f in layer.fields()]
    tip = "".join(f"[% if(\"{n}\" IS NULL, '', '<b>{n}:</b> ' || \"{n}\" || '<br>') %]" for n in names
                  if n in ("name", "kind", "status", "note", "near", "county", "source", "desc", "description", "cmt"))
    if tip:
        layer.setMapTipTemplate(tip)
    if "name" in names:
        layer.setDisplayExpression("\"name\"")


def _label_field(layer) -> str:
    names = [f.name().lower() for f in layer.fields()]
    for n in ("name", "title", "label"):
        if n in names:
            return layer.fields()[names.index(n)].name()
    return "$id"
