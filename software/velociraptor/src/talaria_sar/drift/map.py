"""Draw probability grids on an interactive map with a time slider.

The output is one self-contained HTML file (open it in any browser). It uses
Folium, which writes Leaflet maps from Python. The background map tiles and the
Leaflet script are fetched from the internet when the page is opened.

HOW THE COLOURS WORK. Colouring cells by their raw probability does not work
well over time: the cloud spreads out, every cell's probability falls, and the
later maps fade to nothing. Instead each cell is coloured by its CONTAINMENT
band, which is how search planners usually read these maps:

* Sort the cells from most to least likely and walk down the list, adding up
  probability as you go.
* The darkest band is the cells you pass before reaching 25 %: the smallest
  patch of sea that holds a quarter of the total chance.
* Then 25-50 %, 50-75 %, 75-90 % and 90-99 %, each lighter. The last 1 % is
  not drawn.

So "search the dark cells first" is always the right reading, at every time
step, and the growing size of the coloured patch shows the uncertainty growing.
"""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Sequence
from pathlib import Path

import folium
import numpy as np
from branca.element import MacroElement
from jinja2 import Template
from PIL import Image

from talaria_sar.datatypes import ProbabilityGrid
from talaria_sar.drift.grid import cell_centres, containment_area_km2
from talaria_sar.drift.inputs import AreaDatum, LineDatum, PointDatum

# Containment bands: (upper limit, colour, legend text). One hue, dark = most
# likely, so the order can be read from the colour alone (also in greyscale
# and with colour-blindness).
BANDS: list[tuple[float, str, str]] = [
    (0.25, "#6e2603", "Most likely 25 %"),
    (0.50, "#a84008", "25 - 50 %"),
    (0.75, "#d9651a", "50 - 75 %"),
    (0.90, "#f0934e", "75 - 90 %"),
    (0.99, "#f7bd8c", "90 - 99 %"),
]
OVERLAY_OPACITY = 0.85
INK = "#1f2933"  # neutral dark for markers, lines and text


def containment_levels(probabilities: np.ndarray) -> np.ndarray:
    """For every cell: how much probability sits in cells MORE likely than it.

    0.0 for the single most likely cell, approaching 1.0 for the least likely.
    Cells with zero probability get 1.0.
    """
    flat = probabilities.ravel()
    order = np.argsort(flat)[::-1]  # most likely first
    more_likely = np.cumsum(flat[order]) - flat[order]
    levels = np.ones_like(flat)
    levels[order] = more_likely
    levels[flat <= 0] = 1.0
    return levels.reshape(probabilities.shape)


def _band_index(levels: np.ndarray) -> np.ndarray:
    """Which band each cell is in (0 = darkest). len(BANDS) means 'not drawn'."""
    limits = [limit for limit, _colour, _label in BANDS]
    return np.searchsorted(limits, levels, side="right")


def _grid_to_png_url(grid: ProbabilityGrid) -> str:
    """Render one grid as a tiny PNG (one pixel per cell) packed into a data: URL."""
    bands = _band_index(containment_levels(grid.to_numpy()))
    rgba = np.zeros((*bands.shape, 4), dtype=np.uint8)  # all transparent
    for index, (_limit, colour, _label) in enumerate(BANDS):
        red, green, blue = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
        rgba[bands == index] = (red, green, blue, 255)
    # Grid row 0 is the SOUTH edge, but the first row of a picture is the top
    # (north), so flip it upside down.
    buffer = io.BytesIO()
    Image.fromarray(rgba[::-1], mode="RGBA").save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def _step_payload(grid: ProbabilityGrid, first: ProbabilityGrid) -> dict:
    """Everything the page's script needs to know about one time step."""
    probs = grid.to_numpy()
    levels = containment_levels(probs)
    shown = np.flatnonzero(_band_index(levels).ravel() < len(BANDS))
    lats, lons = cell_centres(grid)
    row, col = np.unravel_index(int(np.argmax(probs)), probs.shape)
    elapsed_min = round((grid.timestamp_utc - first.timestamp_utc).total_seconds() / 60.0)
    return {
        "time": grid.timestamp_utc.strftime("%Y-%m-%d %H:%M UTC"),
        "elapsed_min": elapsed_min,
        "area50_km2": round(containment_area_km2(grid, 0.5), 3),
        "area90_km2": round(containment_area_km2(grid, 0.9), 3),
        "best": [round(float(lats[row]), 5), round(float(lons[col]), 5)],
        "outside": round(grid.prob_outside, 4),
        # Sparse lists for the hover read-out: cell number, probability, band.
        "cells": shown.tolist(),
        "probs": [float(f"{p:.3g}") for p in probs.ravel()[shown]],
        "bands": _band_index(levels).ravel()[shown].tolist(),
    }


class _SliderPanel(MacroElement):
    """The control panel (slider, legend, read-outs) and the script that drives it."""

    _template = Template(
        """
{% macro header(this, kwargs) %}
<style>
  .drift-panel {
    position: absolute; top: 12px; right: 12px; z-index: 1000; width: 280px;
    max-width: calc(100vw - 24px); box-sizing: border-box;
    background: #ffffff; color: #1f2933; border: 1px solid #d5d9de; border-radius: 8px;
    padding: 12px 14px; font: 13px/1.4 system-ui, -apple-system, "Segoe UI", sans-serif;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.18);
  }
  .drift-panel h1 { font-size: 14px; font-weight: 600; margin: 0 0 2px; }
  .drift-panel .sub { color: #5b6672; margin: 0 0 8px; overflow-wrap: anywhere; }
  .drift-panel .time { font-weight: 600; font-variant-numeric: tabular-nums; }
  .drift-panel .drift-row { display: flex; align-items: center; gap: 8px; margin: 6px 0 8px; }
  .drift-panel input[type=range] { flex: 1; min-width: 0; margin: 0; }
  .drift-panel button {
    font: inherit; color: inherit; background: #f3f4f6; border: 1px solid #c3c9d0;
    border-radius: 6px; padding: 2px 10px; cursor: pointer; min-width: 58px;
  }
  .drift-panel button:hover { background: #e7e9ec; }
  .drift-panel dl { display: grid; grid-template-columns: auto 1fr; gap: 2px 10px; margin: 0; }
  .drift-panel dt { color: #5b6672; }
  .drift-panel dd { margin: 0; text-align: right; font-variant-numeric: tabular-nums; }
  .drift-panel .legend { list-style: none; padding: 0; margin: 10px 0 0; }
  .drift-panel .legend li { display: flex; align-items: center; gap: 8px; margin: 2px 0; }
  .drift-panel .swatch { width: 18px; height: 12px; border-radius: 2px; flex: none; }
  .drift-panel .note { color: #5b6672; margin: 8px 0 0; font-size: 12px; }
  /* Narrow screens (phones): the panel becomes a strip along the bottom. */
  @media (max-width: 640px) {
    .drift-panel { top: auto; bottom: 28px; left: 12px; right: 12px; width: auto; }
    .drift-panel .note, .drift-panel .sub { display: none; }
    .drift-panel .legend { display: flex; flex-wrap: wrap; gap: 2px 12px; margin-top: 6px; }
  }
  .drift-hover {
    position: absolute; z-index: 1001; pointer-events: none; display: none;
    background: #1f2933; color: #ffffff; border-radius: 4px; padding: 3px 7px;
    font: 12px/1.35 system-ui, -apple-system, "Segoe UI", sans-serif; white-space: nowrap;
  }
</style>
{% endmacro %}

{% macro html(this, kwargs) %}
<div class="drift-panel" id="{{ this.get_name() }}_panel">
  <h1>{{ this.title | e }}</h1>
  <p class="sub">{{ this.subtitle | e }}</p>
  <div><span class="time" id="{{ this.get_name() }}_time"></span></div>
  <div class="drift-row">
    <button type="button" id="{{ this.get_name() }}_play" aria-label="Play or pause">Play</button>
    <input type="range" id="{{ this.get_name() }}_slider" min="0" max="{{ this.n_steps - 1 }}"
           step="1" value="0" aria-label="Time step">
  </div>
  <dl>
    <dt>Since last known</dt><dd id="{{ this.get_name() }}_elapsed"></dd>
    <dt>50 % area</dt><dd id="{{ this.get_name() }}_a50"></dd>
    <dt>90 % area</dt><dd id="{{ this.get_name() }}_a90"></dd>
    <dt>Most likely cell</dt><dd id="{{ this.get_name() }}_best"></dd>
    <dt>Left the grid</dt><dd id="{{ this.get_name() }}_outside"></dd>
  </dl>
  <ul class="legend" aria-label="Colour legend">
    {% for limit, colour, label in this.bands %}
    <li><span class="swatch" style="background: {{ colour }}"></span>{{ label | e }}</li>
    {% endfor %}
  </ul>
  <p class="note">Dark = search first. Each band is the smallest patch of sea that holds
    that share of the probability. Move the pointer over the map to read a cell.</p>
</div>
<div class="drift-hover" id="{{ this.get_name() }}_hover"></div>
{% endmacro %}

{% macro script(this, kwargs) %}
(function () {
  var map = {{ this._parent.get_name() }};
  var overlays = [{{ this.overlay_names | join(", ") }}];
  var data = {{ this.payload_json }};
  var id = "{{ this.get_name() }}";
  var el = function (suffix) { return document.getElementById(id + "_" + suffix); };

  // Turn each step's sparse cell list into a lookup: cell number -> [probability, band].
  var lookups = data.steps.map(function (step) {
    var lookup = new Map();
    step.cells.forEach(function (cell, i) { lookup.set(cell, [step.probs[i], step.bands[i]]); });
    return lookup;
  });

  var current = 0;
  function show(index) {
    current = index;
    overlays.forEach(function (overlay, i) {
      overlay.setOpacity(i === index ? data.opacity : 0);
    });
    var step = data.steps[index];
    var hours = Math.floor(step.elapsed_min / 60), minutes = step.elapsed_min % 60;
    el("time").textContent = step.time;
    el("elapsed").textContent = hours + " h " + (minutes < 10 ? "0" : "") + minutes + " min";
    el("a50").textContent = step.area50_km2.toFixed(2) + " km²";
    el("a90").textContent = step.area90_km2.toFixed(2) + " km²";
    el("best").textContent = step.best[0].toFixed(4) + ", " + step.best[1].toFixed(4);
    el("outside").textContent = (step.outside * 100).toFixed(1) + " %";
    el("slider").value = index;
    // The read-out under the pointer belongs to the previous step: clear it.
    el("hover").style.display = "none";
  }

  el("slider").addEventListener("input", function (event) { show(Number(event.target.value)); });

  var timer = null;
  function stop() { clearInterval(timer); timer = null; el("play").textContent = "Play"; }
  el("play").addEventListener("click", function () {
    if (timer) { stop(); return; }
    if (current >= overlays.length - 1) { show(0); }
    el("play").textContent = "Pause";
    timer = setInterval(function () {
      if (current >= overlays.length - 1) { stop(); } else { show(current + 1); }
    }, 700);
  });

  // Hover read-out: which cell is under the pointer, and what does it hold?
  var hover = el("hover");
  var b = data.bounds;
  map.on("mousemove", function (event) {
    var row = Math.floor((event.latlng.lat - b.south) / (b.north - b.south) * data.rows);
    var col = Math.floor((event.latlng.lng - b.west) / (b.east - b.west) * data.cols);
    var inside = row >= 0 && row < data.rows && col >= 0 && col < data.cols;
    var hit = inside ? lookups[current].get(row * data.cols + col) : undefined;
    if (!hit) { hover.style.display = "none"; return; }
    hover.textContent = "This cell: " + (hit[0] * 100).toPrecision(2) + " % · band: "
      + data.band_labels[hit[1]];
    hover.style.left = (event.containerPoint.x + 14) + "px";
    hover.style.top = (event.containerPoint.y + 14) + "px";
    hover.style.display = "block";
  });
  map.on("mouseout", function () { hover.style.display = "none"; });

  // Keep map drags and scrolls from starting on the panel.
  L.DomEvent.disableClickPropagation(el("panel"));
  L.DomEvent.disableScrollPropagation(el("panel"));

  // Zoom to the grid, leaving the part of the map under the panel out of it.
  function fitToGrid() {
    var panel = el("panel").getBoundingClientRect();
    var narrow = window.innerWidth <= 640;
    map.fitBounds([[b.south, b.west], [b.north, b.east]], {
      paddingTopLeft: [16, 16],
      paddingBottomRight: narrow ? [16, panel.height + 40] : [panel.width + 28, 16]
    });
  }
  show(0);
  fitToGrid();
  // If the page was loaded in a hidden tab the map had no size yet: fit again once it has.
  map.once("resize", fitToGrid);
})();
{% endmacro %}
"""
    )

    def __init__(self, title: str, subtitle: str, overlay_names: list[str], payload: dict) -> None:
        super().__init__()
        self._name = "DriftSlider"
        self.title = title
        self.subtitle = subtitle
        self.overlay_names = overlay_names
        self.n_steps = len(overlay_names)
        self.bands = BANDS
        # "</" inside a <script> block could end it early, so break it up.
        self.payload_json = json.dumps(payload).replace("</", "<\\/")


def _add_datum(fmap: folium.Map, datum: PointDatum | LineDatum | AreaDatum) -> None:
    """Draw the last known position / line / area."""
    label = "Last known position"
    if isinstance(datum, PointDatum):
        if datum.radius_m > 0:
            folium.Circle(
                [datum.lat_deg, datum.lon_deg],
                radius=datum.radius_m,
                color=INK,
                weight=1.5,
                fill=False,
                dash_array="4 4",
                tooltip=f"Position uncertainty (1 sigma): {datum.radius_m:g} m",
            ).add_to(fmap)
        folium.CircleMarker(
            [datum.lat_deg, datum.lon_deg],
            radius=5,
            color="#ffffff",
            weight=2,
            fill=True,
            fill_color=INK,
            fill_opacity=1.0,
            tooltip=f"{label}: {datum.lat_deg:.5f}, {datum.lon_deg:.5f}",
        ).add_to(fmap)
    elif isinstance(datum, LineDatum):
        folium.PolyLine(
            [[datum.start_lat_deg, datum.start_lon_deg], [datum.end_lat_deg, datum.end_lon_deg]],
            color=INK,
            weight=3,
            tooltip="Last known track",
        ).add_to(fmap)
    else:
        folium.Polygon(
            [[lat, lon] for lat, lon in datum.corners],
            color=INK,
            weight=2,
            fill=False,
            dash_array="4 4",
            tooltip="Last known area",
        ).add_to(fmap)


def render_probability_map(
    grids: Sequence[ProbabilityGrid],
    output_path: str | Path,
    title: str = "Drift probability map",
    subtitle: str = "",
    datum: PointDatum | LineDatum | AreaDatum | None = None,
    mean_track: Sequence[tuple[float, float]] | None = None,
) -> Path:
    """Write an interactive HTML map of one or more probability grids.

    ``grids`` must all share the same bounds and shape (the output of
    ``make_probability_grid_series`` does). Each grid becomes one slider step.
    ``datum`` and ``mean_track`` are optional extras drawn on top: the last
    known position, and the path of the cloud's centre.
    """
    if not grids:
        raise ValueError("need at least one grid to draw")
    first = grids[0]
    for grid in grids[1:]:
        if grid.bounds != first.bounds or grid.shape != first.shape:
            raise ValueError("all grids must share the same bounds and shape for the slider")

    b = first.bounds
    corners = [[b.south_deg, b.west_deg], [b.north_deg, b.east_deg]]
    # OpenStreetMap tiles: free, no account or API key needed.
    # (The page's own script zooms to the grid once it knows the window size.)
    centre = [(b.south_deg + b.north_deg) / 2.0, (b.west_deg + b.east_deg) / 2.0]
    fmap = folium.Map(location=centre, zoom_start=12, tiles="OpenStreetMap", control_scale=True)

    folium.Rectangle(
        corners, color="#7b8794", weight=1, fill=False, dash_array="2 6", tooltip="Grid edge"
    ).add_to(fmap)

    overlays = []
    for index, grid in enumerate(grids):
        overlay = folium.raster_layers.ImageOverlay(
            image=_grid_to_png_url(grid),
            bounds=corners,
            opacity=OVERLAY_OPACITY if index == 0 else 0.0,
            pixelated=True,  # keep cell edges sharp when the browser scales the picture up
            interactive=False,
            zindex=10,
        )
        overlay.add_to(fmap)
        overlays.append(overlay)

    if mean_track is not None and len(mean_track) > 1:
        folium.PolyLine(
            [[lat, lon] for lat, lon in mean_track],
            color=INK,
            weight=2,
            opacity=0.9,
            dash_array="6 6",
            tooltip="Path of the cloud's centre",
        ).add_to(fmap)
    if datum is not None:
        _add_datum(fmap, datum)

    n_rows, n_cols = first.shape
    payload = {
        "rows": n_rows,
        "cols": n_cols,
        "opacity": OVERLAY_OPACITY,
        "bounds": {
            "south": b.south_deg,
            "west": b.west_deg,
            "north": b.north_deg,
            "east": b.east_deg,
        },
        "band_labels": [label for _limit, _colour, label in BANDS],
        "steps": [_step_payload(grid, first) for grid in grids],
    }
    panel = _SliderPanel(title, subtitle, [overlay.get_name() for overlay in overlays], payload)
    fmap.add_child(panel)

    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fmap.save(str(path))
    return path
