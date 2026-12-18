"""Tests for the interactive map. No OpenDrift needed: grids are made by hand.

Nothing here looks at pixel values or image bytes, only at structure.
"""

import json
import re
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from talaria_sar.datatypes import GeoBounds
from talaria_sar.drift.grid import bin_particles
from talaria_sar.drift.inputs import AreaDatum, LineDatum, PointDatum
from talaria_sar.drift.map import BANDS, containment_levels, render_probability_map
from talaria_sar.geo import LocalFrame
from talaria_sar.testing import load_fixtures

T0 = datetime(2026, 1, 1, 2, 0, tzinfo=UTC)
FRAME = LocalFrame(1.26, 104.12)


def make_grids(n_steps: int = 4):
    """A blob of random particles that slides east, on one shared grid."""
    south, west = FRAME.to_latlon(-1000.0, -1000.0)
    north, east = FRAME.to_latlon(1000.0, 1000.0)
    bounds = GeoBounds(south_deg=south, west_deg=west, north_deg=north, east_deg=east)
    rng = np.random.default_rng(0)
    grids = []
    for step in range(n_steps):
        points = [
            FRAME.to_latlon(e + 150.0 * step, n)
            for e, n in rng.normal(0.0, 120.0 + 40.0 * step, size=(400, 2))
        ]
        lat, lon = zip(*points, strict=True)
        when = T0 + timedelta(minutes=30 * step)
        grids.append(bin_particles(lat, lon, bounds, 50.0, when))
    return grids


def read_payload(html: str) -> dict:
    """Pull the data block that the page's script uses back out of the HTML."""
    match = re.search(r"var data = (\{.*?\});\n", html, flags=re.DOTALL)
    assert match, "data block not found in the page"
    return json.loads(match.group(1))


# --- containment colouring ---------------------------------------------------


def test_containment_levels_rank_cells_from_most_to_least_likely():
    probs = np.array([[0.5, 0.3], [0.2, 0.0]])
    levels = containment_levels(probs)
    assert levels.shape == probs.shape
    assert levels[0, 0] == pytest.approx(0.0)  # nothing is more likely than the top cell
    assert levels[0, 1] == pytest.approx(0.5)
    assert levels[1, 0] == pytest.approx(0.8)
    assert levels[1, 1] == 1.0  # an empty cell is never coloured


def test_bands_are_in_order_and_cover_up_to_99_percent():
    limits = [limit for limit, _colour, _label in BANDS]
    assert limits == sorted(limits)
    assert limits[-1] == pytest.approx(0.99)
    assert len({colour for _limit, colour, _label in BANDS}) == len(BANDS)


# --- the HTML file -----------------------------------------------------------


def test_map_is_written_with_one_layer_and_one_slider_step_per_grid(tmp_path):
    grids = make_grids(4)
    path = render_probability_map(grids, tmp_path / "sub" / "map.html", title="Test run")
    assert path.exists()
    html = path.read_text()
    assert "Test run" in html
    assert html.count("L.imageOverlay(") == 4
    assert 'max="3"' in html  # slider goes 0..3

    payload = read_payload(html)
    assert (payload["rows"], payload["cols"]) == grids[0].shape
    assert len(payload["steps"]) == 4
    assert [step["elapsed_min"] for step in payload["steps"]] == [0, 30, 60, 90]
    assert len(payload["band_labels"]) == len(BANDS)


def test_hover_data_matches_the_grid(tmp_path):
    grids = make_grids(2)
    payload = read_payload(render_probability_map(grids, tmp_path / "map.html").read_text())
    n_rows, n_cols = grids[0].shape
    for grid, step in zip(grids, payload["steps"], strict=True):
        probs = grid.to_numpy().ravel()
        assert len(step["cells"]) == len(step["probs"]) == len(step["bands"])
        assert all(0 <= cell < n_rows * n_cols for cell in step["cells"])
        assert all(0 <= band < len(BANDS) for band in step["bands"])
        # Probabilities are rounded to 3 significant figures for the page.
        assert np.allclose(step["probs"], probs[step["cells"]], rtol=0.01)
        # The coloured cells hold 99 % of what is on the grid (give or take one cell).
        assert sum(step["probs"]) == pytest.approx(0.99, abs=0.02)
        assert step["area50_km2"] <= step["area90_km2"]


def test_areas_grow_as_the_blob_spreads(tmp_path):
    payload = read_payload(render_probability_map(make_grids(4), tmp_path / "m.html").read_text())
    areas = [step["area90_km2"] for step in payload["steps"]]
    assert areas[-1] > areas[0]


@pytest.mark.parametrize(
    "datum",
    [
        PointDatum(lat_deg=1.26, lon_deg=104.12, radius_m=60.0),
        LineDatum(
            start_lat_deg=1.259, start_lon_deg=104.118, end_lat_deg=1.261, end_lon_deg=104.122
        ),
        AreaDatum(corners=[(1.259, 104.118), (1.261, 104.118), (1.261, 104.122)]),
    ],
)
def test_extras_can_be_drawn_on_top(tmp_path, datum):
    grids = make_grids(3)
    track = [(1.26, 104.12), (1.26, 104.121), (1.26, 104.122)]
    path = render_probability_map(
        grids, tmp_path / "map.html", subtitle="extras", datum=datum, mean_track=track
    )
    html = path.read_text()
    assert "extras" in html
    assert "L.polyline(" in html  # the mean track


def test_a_single_grid_still_makes_a_map(tmp_path):
    path = render_probability_map(make_grids(1), tmp_path / "map.html")
    assert path.read_text().count("L.imageOverlay(") == 1


def test_phase_0_fixture_grids_can_be_drawn(tmp_path):
    grids = load_fixtures().probability_grids
    path = render_probability_map(grids, tmp_path / "fixture_map.html")
    assert path.read_text().count("L.imageOverlay(") == len(grids)


def test_a_title_cannot_break_out_of_the_page_script(tmp_path):
    html = render_probability_map(
        make_grids(1), tmp_path / "map.html", title="</script><b>x"
    ).read_text()
    assert "</script><b>x" not in html


def test_grids_that_do_not_line_up_are_refused(tmp_path):
    grids = make_grids(2)
    b = grids[1].bounds
    shifted = grids[1].model_copy(
        update={"bounds": b.model_copy(update={"north_deg": b.north_deg + 0.001})}
    )
    with pytest.raises(ValueError, match="same bounds"):
        render_probability_map([grids[0], shifted], tmp_path / "map.html")
    with pytest.raises(ValueError, match="at least one"):
        render_probability_map([], tmp_path / "map.html")
