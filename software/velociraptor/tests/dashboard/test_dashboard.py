"""The operator dashboard: state store and web server (no browser needed)."""

import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from talaria_sar.dashboard import DashboardState, create_app
from talaria_sar.dashboard.state import grid_to_png_url
from talaria_sar.datatypes import OperatorAction, OperatorDecision
from talaria_sar.testing import load_fixtures

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
from integration_helpers import FloatingObject, cloud_centre_at_launch, make_rig  # noqa: E402

NOW = datetime(2026, 1, 1, 2, 30, tzinfo=UTC)


@pytest.fixture(scope="module")
def fx():
    return load_fixtures()


def test_map_image_has_one_pixel_per_cell_and_north_at_the_top(fx):
    import base64
    import io

    grid = fx.probability_grids[0]
    url = grid_to_png_url(grid)
    assert url.startswith("data:image/png;base64,")
    image = np.asarray(Image.open(io.BytesIO(base64.b64decode(url.split(",", 1)[1]))))
    rows, cols = grid.shape
    assert image.shape == (rows, cols, 4)
    # The most likely cell is drawn (opaque) and lands upside down: row 0 = south = bottom.
    row, col = np.unravel_index(np.argmax(grid.to_numpy()), grid.shape)
    assert image[rows - 1 - row, col, 3] == 255


def test_state_collects_what_the_mission_reports(fx):
    state = DashboardState(title="test", truth=lambda: (1.25, 104.11))
    state.on_grid(fx.probability_grids[0])
    state.on_task(fx.search_task)
    for candidate, verdict in zip(fx.candidates, fx.verdicts, strict=True):
        state.on_detection(candidate, verdict)
    state.on_event("hello", "info")
    snap = state.snapshot()
    assert snap["title"] == "test"
    assert snap["grid"]["image"].startswith("data:image/png")
    assert snap["task"]["pattern"] == fx.search_task.pattern.value
    assert len(snap["detections"]) == len(fx.candidates)
    assert snap["detections"][0]["thumbnail"].startswith("data:image/jpeg")
    assert snap["events"][0]["text"] == "hello"
    assert snap["sim_truth"] == {"lat_deg": 1.25, "lon_deg": 104.11}


def test_the_map_image_is_not_resent_to_a_page_that_has_it(fx):
    state = DashboardState()
    state.on_grid(fx.probability_grids[0])
    version = state.snapshot()["grid"]["version"]
    assert "image" not in state.snapshot(grid_version=version)["grid"]
    assert "image" in state.snapshot(grid_version=version - 1)["grid"]


def test_page_and_state_are_served():
    client = TestClient(create_app(DashboardState(title="SAR test"), submit=None))
    page = client.get("/")
    assert page.status_code == 200 and "leaflet" in page.text.lower()
    assert page.headers["cache-control"] == "no-store"
    assert client.get("/api/state").json()["title"] == "SAR test"


def test_a_decision_is_validated_and_handed_to_the_mission():
    received = []
    client = TestClient(create_app(DashboardState(), submit=received.append))
    ok = client.post(
        "/api/decision",
        json={"timestamp_utc": NOW.isoformat(), "action": "reject", "candidate_id": "c-1"},
    )
    assert ok.status_code == 200
    assert received == [
        OperatorDecision(timestamp_utc=NOW, action=OperatorAction.REJECT, candidate_id="c-1")
    ]
    # Accept/reject without saying which detection: refused, nothing handed on.
    bad = client.post("/api/decision", json={"timestamp_utc": NOW.isoformat(), "action": "accept"})
    assert bad.status_code == 422
    assert len(received) == 1


def test_a_view_only_dashboard_refuses_decisions():
    client = TestClient(create_app(DashboardState(), submit=None))
    response = client.post(
        "/api/decision", json={"timestamp_utc": NOW.isoformat(), "action": "return_home"}
    )
    assert response.status_code == 403


def test_end_to_end_the_dashboard_drives_a_real_mission():
    """A whole mission on the fake vehicle, with the operator's clicks sent through HTTP."""
    east, north = cloud_centre_at_launch()
    state = DashboardState()
    rig = make_rig([FloatingObject(east + 20.0, north - 15.0)])
    rig.controller.observer = state
    client = TestClient(create_app(state, submit=rig.controller.submit_decision))

    rig.run_until(lambda c: c.phase.value == "orbit_wait")
    snap = client.get("/api/state").json()
    assert snap["status"]["phase"] == "orbit_wait"
    alert = next(a for a in snap["alerts"] if a["state"] == "awaiting")
    assert alert["crop"].startswith("data:image/jpeg")

    client.post(
        "/api/decision",
        json={
            "timestamp_utc": NOW.isoformat(),
            "action": "accept",
            "candidate_id": alert["candidate_id"],
        },
    )
    rig.run_for(3.0)
    assert client.get("/api/state").json()["status"]["phase"] == "orbit_hold"

    client.post("/api/decision", json={"timestamp_utc": NOW.isoformat(), "action": "return_home"})
    rig.run_until(lambda c: c.phase.value == "landed")
    final = client.get("/api/state").json()
    assert final["status"]["phase"] == "landed"
    assert any(e["level"] == "operator" for e in final["events"])
