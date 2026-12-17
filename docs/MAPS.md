# Maps: an offline map of your area on the dashboard, and maps sent over the radio

The dashboard's **🗺 Map** button opens a map of the station's area: roads, tracks and trails, towns, hospitals,
fire and police, airports, terrain. It runs on the station PC with no internet. When a station asks "which roads
are closed?", the answer can come back as a **map file**. The asker's map shows it by itself, over the area map.
Nobody copies coordinates off a chat screen.

```
  asking station (W9XYZ-8)                       answering station (Einstein, W9XYZ-14)
  "Which roads into the canyon are closed?       find_on_map: each road looked up on the station's own
   Send me a map."                ── VARA ──▶    offline map (never a guessed coordinate)
                                                 make_map: one small GeoJSON file (a few KB)
  🗺 Map from W9XYZ-14: Closed roads (4)  ◀── VARA ──  "Closed roads 12-06.geojson"
  on the Map: the closed roads in magenta over the area map, which fades so they stand out
```

(Until 2026-12-06 maps were shown in QGIS. The owner found QGIS too much for an operator who has not been trained
on it, so the map is now part of the dashboard and QGIS is no longer installed.)

## Setting it up (each station PC)

**Set the grid square** (or the station's coordinates) in **Settings → Station**. The installer puts GDAL, the
program that builds the map, in the station's own Python. The station does the rest by itself:

* **The area** is the county the grid square is in (every county a 4-character square touches), plus **every county
  that borders them**. If that would be more than 40 counties, only the touching ones are kept. **Settings → Maps**
  lists the counties. *Also these counties* adds any you type (`Sangamon, IL`, one per line). Untick *the counties
  around your grid square* to use only the typed ones.
* **The area map is built by itself**, and again when the grid square or the counties change. It is never built
  in the 40 minutes before a scheduled net or while a net is on. **Update the area map** rebuilds it now, with this
  week's roads.
  * It downloads about 1–2 GB once: the Census county file, each state's OpenStreetMap extract from Geofabrik,
    and the USGS elevation squares.
  * It is cut to the counties on this PC. It takes 5–15 minutes.
  * After that it needs no internet.
  * A build that fails (no internet) is tried again 6 hours later.
  * It needs 6 GB free on the disk. With less, it is not built (Settings → Maps says so). When less than 25 GB is
    free after a build, the downloads are deleted; the next update fetches them again.

Nothing about where the station is goes to anyone: whole state files are downloaded and the counties are worked out
here.

## The Map window

* **Find a road, town or place**: type part of a name the way people say it (*Mt Olive Rd* finds *Mount Olive
  Road*). Pick a match: the map goes there and draws the road in cyan.
* **Terrain**: shaded relief over an elevation tint (valleys green, benches tan, high ground brown, summits near
  white). Untick it for a plain street map.
* **Fade map**: dims the area map so the maps you received stand out.
* **The green dot** is this station (the coordinates in Settings, else the middle of the grid square).
* Click any place for what it is; a received place also says who sent it, when, and its notes.
* Zoom with the wheel, a pinch or the + and − buttons. Town streets, trails, contours and the smaller places
  appear as you zoom in. North stays up.

The map is drawn in the browser with MapLibre GL JS; the station serves it, its fonts and the map tiles itself, so
a dashboard opened on a phone over the station's Wi-Fi works with no internet too.

### What the area map holds

* County lines.
* **Roads by class**: highways, rural roads, town streets, dirt and forest tracks (brown dashes) and trails (green
  dots).
* Railways, rivers, streams, lakes.
* Towns.
* Hospitals and clinics (red), fire (orange), police (blue), schools (purple; possible shelters), shelters.
* Airports and helipads, radio towers, peaks, trailheads and gates.
* **Terrain**, from the USGS 3D Elevation Program (about 30 m, public domain): shaded relief lit from several
  directions, the elevation tint, and contours every 200 ft, with every 1000 ft heavier and labelled. The elevation
  squares (about 50 MB each, 1 x 1 degree) are kept for a year. If they cannot be downloaded, the street map is
  still built, without terrain.

Map data © OpenStreetMap contributors, under the ODbL. County lines: US Census Bureau (public domain).

## When a map arrives

A **.geojson**, **.gpx** or **.kml** file received over VARA:

1. **It is kept and checked**, in `data\maps\received`:
   * It must be well formed, at most 2 MB, with coordinates on the earth.
   * A KML or GPX file that declares a DOCTYPE or entities is refused.
2. **The receiving rule** (owner, 2026-12-06):
   * **You asked for it**: you wrote to that station in the last hour. The map goes on your map by itself. The
     dashboard says *🗺 Map from W9XYZ-14: Closed roads (4), on your map*, with **Show on map**.
   * **You did not ask**: it waits. The dashboard asks *W9XYZ-14 sent you a map. Accept it?* with **Accept and
     show**, **Preview** and **Decline**, and the 🗺 Map button shows how many wait. Preview draws it in blue
     without keeping it.
3. **On the map** a received map is drawn thick in magenta with a white edge (points red with a white ring), so it
   reads on relief or streets alike. Opening one fades the area map and zooms to it. Each place is labelled with its name and one identifier only, e.g. "Water Tower · W9XYZ" (owner 2026-12-07);
   everything else (frequency, offset, tone, status, source) shows when you click it. Einstein's map files carry the
   identifier as `ident` (never a status: an `ident` such as "Closed" or "Open" is dropped, the status shows when clicked); for an older file it is the call sign in the name or note. Places too close to label apart
   share one label, one line each (the same call sign at one spot once), at most 5 lines then "+N more: zoom in or
   click"; they part as you zoom in.

The Map window's side panel lists what is on your map (**Zoom to it**, **Hide**, **Remove**) and what waits for you
(**Accept and show**, **Preview**, **Decline**). The file's bubble in the radio chat has **🗺 Show on map** too: on a
map you declined or removed it brings the map back, waiting for your decision again (shown in blue as a preview; the
file stays in the VARA inbox). The last 200 received maps are kept.

### Solid or dashed: how far to trust a place

Each place in a map Einstein makes carries `source`:

* **`map`**: found by name on the sending station's offline map. Its coordinates are the map's own: the road's actual
  line, to about a metre.
* **`approximate`**: coordinates the sender typed, not found on the map. It is drawn **dashed** (a line) or **hollow**
  (a point). Confirm it before sending a team there.
* **`marked`**: placed by hand on the sender's map by its operator (their own marks, below). Drawn solid: as exact as
  the operator's click.

## Your own marks: mark, draw, send

**✏ Mark** above the map (owner 2026-12-07, Phase 2):

1. **📍 A place**: click (or tap) the map where it is. **〰 A line**: click each point along it. **⬠ An area**: click
   each corner around it. **Undo last point** takes the last click back; **Finish** ends a line (2 points or more) or
   an area (3 or more).
2. **Name it** (required: it is what the other operator reads), pick a **status** if it has one (closed, open,
   caution, staging, shelter, hazard) and write a **note**. **Save**.

Your marks are **orange** on the map, kept on this PC only (`data\maps\marks.json`, up to 300; a line or an area up
to 500 points). Click one for what it is, **Edit** (name, status, note), **Move / reshape** or **Delete**; the side
panel's **My marks** lists them with **Zoom to it** too.

**Move / reshape** (2026-12-08) draws the mark as handles:

* **A place**: drag it, or click (tap) the new spot.
* **A line or an area**, three buttons:
  * **Move points** (the default): drag a point to move it; drag a small point halfway between two to add one there;
    right-click (on a phone, long-press) a point to remove it.
  * **Remove points**: click (tap) a point to remove it. A line keeps at least 2 points, an area 3.
  * **Move all**: drag anywhere on the map and the whole shape moves with it.
* **Undo** steps back one change; **Cancel** or **Esc** puts the mark back as it was (Esc leaves the map open);
  **Save** keeps its name, note and status. A place stays a place, a line a line: to change what it is, delete it and
  mark it again.

**Send to a station…** (the side panel, or a mark's pop-up): the ticked marks, or all of them when none is ticked,
become one GeoJSON map file, the same format Einstein's make_map sends, with each place marked `source: marked` and
the title you give. Pick a station heard on your radio chat channel (or type its call) and **Queue to send**. It is
queued like any file you send in the radio chat: it goes out when a link to that station is free, and only while you
are at the dashboard. The other station did not ask for it, so it waits there for **Accept and show / Preview /
Decline**. A file is at most 16 KB (lines simplified to fit; too many marks: send fewer).

## Einstein: finding places and sending a map

Two tools, used only when the station has an area map:

* **find_on_map** looks names up on the station's map. It reads names the way people say them: *Mt Olive Rd* finds
  *Mount Olive Road*, *Oak Ridge Rd* finds *Oakridge Road*. It returns each match as `m1`, `m2`…, with:
  * its centre, five decimals;
  * the whole line of the road;
  * its length, county and nearest town.

  A road name used in two places is two matches; the one nearer the asker comes first. A name outside the chosen
  counties is marked as such.
* **make_map** sends those matches (and coordinates the asker or a named source gave, such as a repeater's site from
  a repeater directory, marked approximate) as one GeoJSON file. One place it cannot use (no find_on_map id and no
  coordinates) is left out and named; it never stops the rest of the map (2026-12-07: two repeater maps were promised
  and not sent because one item did that):
  * 5 decimals, simplified until it is at most 16 KB, about a minute on VARA FM;
  * the status (`closed`, `open`, …) and a note on each;
  * who made it and the OpenStreetMap credit.

Einstein's instructions forbid estimating coordinates: a place it cannot find is said to be not on the map.

Any other program's GeoJSON, GPX or KML sent as a file is shown the same way, for example a track from a GPS or a
shelter list from an EOC.

## Part 97

A map file is a plain-text GeoJSON file sent like any other file, with its SHA-256 in the clear. Einstein sends one
only as a reply to the station that asked, at its own call. Your own marks go only when you send them (**Queue to
send**), at your call, under local control: you are at the dashboard, as for any VARA message or file. It is not encoded to hide its meaning
(97.113(a)(4)). Building the area map, showing received maps and accepting or declining one never transmit. See
[PART97.md](PART97.md).

## Files

| Where | What |
|---|---|
| `data\maps\area.json` | what the area map holds (counties, when built, how many names, its tile files) |
| `data\maps\streets-*.mbtiles` | the map's roads, water, places and contours as vector tiles (zoom 5–14) |
| `data\maps\terrain-*.mbtiles` | the relief and elevation tint as image tiles |
| `data\maps\area-*.gpkg` | the same layers as a GeoPackage, for the place finder and any GIS |
| `data\maps\names.json` | the place finder's index (named roads, places, facilities) |
| `data\maps\cache\` | downloads: Census county file, OpenStreetMap state extracts (30 days), USGS elevation (1 year) |
| `data\maps\marks.json` | your own marks (places, lines, areas), kept on this PC until you send them |
| `data\maps\received\` | maps received over the air, each with a `.json` note (from whom, when, accepted or waiting) |
| `station\maps.py` | building, the tiles, the place finder, receiving |
| `station\mapblend.py` | the terrain: tint shaded by the relief |
| `station\static\vendor\` | MapLibre GL JS and the map's fonts (licences there) |

Building uses the GDAL wheel for Windows by Christoph Gohlke (`cgohlke/geospatial-wheels`), pinned by its SHA-256
in the installer.
