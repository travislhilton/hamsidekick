# Maps: an offline area map in QGIS, and maps sent over the radio

When a station asks "which roads are closed, with GPS coordinates?", it is answered with a **map file**. The asker's
station shows that file **in QGIS** by itself, over an offline map of the area. Nobody copies coordinates off a chat
screen.

```
  asking station (W9XYZ-8)                       answering station (Einstein, W9XYZ-14)
  "Which roads into the canyon are closed?       find_on_map: each road looked up on the station's own
   Send me a map."                ── VARA ──▶    offline map (never a guessed coordinate)
                                                 make_map: one small GeoJSON file (a few KB)
  🗺 Map from W9XYZ-14: Closed roads (4)  ◀── VARA ──  "Closed roads 12-06.geojson"
  QGIS opens (or comes to the front): the closed roads in magenta over the area map, zoomed to them
```

## Setting it up (each station PC)

1. **Install QGIS.** Run the installer with `-Qgis` (winget installs the current QGIS), or with
   `-QgisFrom D:\QGIS-OSGeo4W-x.y.z-1.msi` to put the same version on every station. Or install QGIS from qgis.org.
   QGIS 3.34 or newer works, including QGIS 4.
2. **Set the grid square** (or the station's coordinates) in **Settings → Station**.

The station does the rest by itself:

* **The area** is the county the grid square is in (every county a 4-character square touches), plus **every county
  that borders them**. If that would be more than 40 counties, only the touching ones are kept. **Settings → Maps**
  lists the counties. *Also these counties* adds any you type (`Sangamon, IL`, one per line). Untick *the counties
  around your grid square* to use only the typed ones.
* **The area map is built by itself** once QGIS is installed. It is built again when the grid square or the counties
  change. **Update the area map** rebuilds it now, with this week's roads.
  * It downloads a few hundred MB once: the Census county file and each state's OpenStreetMap extract from Geofabrik.
  * It is cut to the counties on this PC with QGIS's own GDAL. It takes 2–10 minutes.
  * After that it needs no internet.
  * A build that fails (no internet) is tried again 6 hours later.
* **The HAM Sidekick add-on for QGIS** is copied into the QGIS profile and switched on. A QGIS that was already open
  loads it the next time it starts.

Nothing about where the station is goes to anyone: whole state files are downloaded and the county is worked out
here.

## What the area map holds

One GeoPackage (`data\maps\area-*.gpkg`), in layers drawn for reading at a glance:

* County lines.
* **Roads by class**: highways, rural roads, town streets, dirt and forest tracks (brown dashes) and trails (green
  dots).
* Railways, rivers, lakes.
* Towns.
* Hospitals and clinics, fire, police, schools (possible shelters), churches, town halls, fuel, shelters.
* Airports and helipads.
* Radio towers, peaks, trailheads and gates.

* **Terrain** (2026-12-06), from the USGS 3D Elevation Program (about 30 m, public domain):
  * shaded relief, lit from several directions;
  * a quiet elevation tint: valleys green, benches tan, high ground brown, summits near white;
  * contours every 200 ft, with every 1000 ft heavier and labelled.

  The elevation squares (about 50 MB each, 1 x 1 degree) are downloaded once and kept for a year. If they cannot be
  downloaded, the street map is still built, without terrain.
* **Online maps (need internet)**: USGS Topo and USGS aerial photos, unticked at the bottom of the layer list. Tick
  one when the station has internet.

Town streets, trails, contours and the smaller points appear as you zoom in. The toolbar button **HAM Sidekick map** adds the
area map to any project and zooms to the area.

Map data © OpenStreetMap contributors, under the ODbL. County lines: US Census Bureau (public domain).

## When a map arrives

A **.geojson**, **.gpx** or **.kml** file received over VARA:

1. **It is kept and checked**, in `data\maps\received`:
   * It must be well formed, at most 2 MB, with coordinates on the earth.
   * A KML or GPX file that declares a DOCTYPE or entities is refused.
2. **The dashboard shows a notice**: *🗺 Map from W9XYZ-14: Closed roads (4)*, with **Show on map**. The file's
   bubble in the VARA chat has **🗺 Show on map** too.
3. **QGIS opens it.** If QGIS is closed it is started, unless you untick *start QGIS when a map arrives* in
   Settings → Maps; an open QGIS always shows it. The map goes into the group **Received maps** in magenta:
   * Each part gets its own layer: places, roads and routes, areas; or a GPX file's waypoints and tracks.
   * QGIS zooms to the map and comes to the front.
   * The message bar says who sent it.
   * Hover a feature for its notes (turn on Map Tips).
   * An empty project gets the area map underneath, so the map makes sense on its own.
4. **It stands out.** The area map fades to a third, and the received places flash. They are
   drawn thick in magenta with a white edge (points red with a white ring), so they read on relief, streets or
   aerial photos alike. **Fade the area map** on the toolbar (or **Full area map** in the message) brings the area map
   back.

Every received map is listed in **Settings → Maps → Maps received**. A request the add-on did not act on within
15 minutes is dropped, so QGIS opened the next day does not jump to an old map.

### Solid or dashed: how far to trust a place

Each place in a map Einstein makes carries `source`:

* **`map`**: found by name on the sending station's offline map. Its coordinates are the map's own: the road's actual
  line, to about a metre.
* **`approximate`**: coordinates the sender typed, not found on the map. It is drawn **dashed** (a line) or **hollow**
  (a point). Confirm it before sending a team there.

## Einstein: finding places and sending a map

Two tools, used only when the station has an area map:

* **find_on_map** looks names up on the station's map. It reads names the way people say them: *Mt Olive Rd* finds
  *Mount Olive Road*, *Oak Ridge Rd* finds *Oakridge Road*. It returns each match as `m1`, `m2`…, with:
  * its centre, five decimals;
  * the whole line of the road;
  * its length, county and nearest town.

  A road name used in two places is two matches; the one nearer the asker comes first. A name outside the chosen
  counties is marked as such.
* **make_map** sends those matches (and any coordinates the asker gave, marked approximate) as one GeoJSON file:
  * 5 decimals, simplified until it is at most 16 KB, about a minute on VARA FM;
  * the status (`closed`, `open`, …) and a note on each;
  * who made it and the OpenStreetMap credit.

Einstein's instructions forbid estimating coordinates: a place it cannot find is said to be not on the map. Before
this (12-2026), Einstein answered such a question with coordinates it guessed to two decimals (about a kilometre
off, one road in the wrong valley).

Any other program's GeoJSON, GPX or KML sent as a file is shown the same way, for example a track from a GPS or a
shelter list from an EOC.

## Part 97

A map file is a plain-text GeoJSON file sent like any other file. It goes out only as a reply to the station that
asked, at the replying station's call, with its SHA-256 in the clear. It is not encoded to hide its meaning
(97.113(a)(4)). Building the area map and showing received maps never transmit. See [PART97.md](PART97.md).

## Files

| Where | What |
|---|---|
| `data\maps\area.json`, `area-*.gpkg` | the area map and what it holds (counties, when built, how many names); contours are a layer in it |
| `data\maps\hillshade-*.tif`, `tint-*.tif` | the shaded relief and the elevation tint |
| `data\maps\names.json` | the place finder's index (named roads, places, facilities) |
| `data\maps\cache\` | downloads kept 30 days: Census county file, OpenStreetMap state extracts |
| `data\maps\received\` | maps received over the air, each with a `.json` note (from whom, when, what) |
| `data\maps\request.json` | what the station last asked QGIS to show (the add-on reads it every 2 s) |
| `station\qgis_plugin\hamsidekick\` | the QGIS add-on (copied into `%APPDATA%\QGIS\QGIS4\profiles\default\python\plugins`) |
| `station\maps.py` | building, the place finder, receiving, asking QGIS |
