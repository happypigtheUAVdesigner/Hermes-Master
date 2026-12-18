"""Everything the dashboard shows, collected from the search loop.

``DashboardState`` is an ``Observer``: the mission controller calls its
``on_...`` methods from the mission thread, and the web server reads
``snapshot()`` from its own threads. A lock keeps the two apart.

Images go to the browser as data URLs (the bytes written inline as text), so
the page needs no extra file requests: the probability map as a tiny PNG with
one pixel per grid cell, detection thumbnails as the JPEGs the drone sent.
"""

from __future__ import annotations

import base64
import io
import threading
from collections import deque
from collections.abc import Callable
from datetime import datetime

import numpy as np
from PIL import Image

from talaria_sar.datatypes import Candidate, DroneStatus, ProbabilityGrid, SearchTask, Verdict
from talaria_sar.drift.map import BANDS, containment_levels
from talaria_sar.integration.controller import Alert, Observer

#: How much history the page keeps.
MAX_EVENTS = 80
MAX_DETECTIONS = 40
MAX_TRACK_POINTS = 4000


def grid_to_png_url(grid: ProbabilityGrid) -> str:
    """The map as a PNG data URL: one pixel per cell, coloured by containment band.

    Same colours as the Phase 3 drift map (darkest = the most likely 25 %).
    """
    levels = containment_levels(grid.to_numpy())
    limits = [limit for limit, _colour, _label in BANDS]
    bands = np.searchsorted(limits, levels, side="right")
    rgba = np.zeros((*bands.shape, 4), dtype=np.uint8)  # transparent outside the 99 % area
    for index, (_limit, colour, _label) in enumerate(BANDS):
        rgba[bands == index] = (*(int(colour[i : i + 2], 16) for i in (1, 3, 5)), 255)
    buffer = io.BytesIO()
    # Row 0 of the grid is the SOUTH edge; the first row of a picture is the top.
    Image.fromarray(rgba[::-1], mode="RGBA").save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def jpeg_url(data: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


class DashboardState(Observer):
    """Thread-safe store of the mission's latest state. See the module docstring.

    ``truth`` (optional) returns the SIMULATED person's true position. It is
    shown only as a clearly labelled marker in simulation, to judge the
    search by eye; the search loop itself never sees it.
    """

    def __init__(
        self, title: str = "Talaria SAR", truth: Callable[[], tuple[float, float]] | None = None
    ) -> None:
        self.title = title
        self._truth = truth
        self._lock = threading.Lock()
        self._status: DroneStatus | None = None
        self._track: deque[tuple[float, float]] = deque(maxlen=MAX_TRACK_POINTS)
        self._grid: dict | None = None
        self._grid_version = 0
        self._task: dict | None = None
        self._alerts: dict[str, dict] = {}
        self._detections: deque[dict] = deque(maxlen=MAX_DETECTIONS)
        self._events: deque[dict] = deque(maxlen=MAX_EVENTS)
        self._version = 0  # goes up on every change, so the page can tell
        self.legend = [{"colour": colour, "label": label} for _limit, colour, label in BANDS]

    # -- Observer ---------------------------------------------------------------

    def on_status(self, status: DroneStatus) -> None:
        with self._lock:
            self._status = status
            if status.armed:
                self._track.append((round(status.lat_deg, 7), round(status.lon_deg, 7)))
            self._version += 1

    def on_grid(self, grid: ProbabilityGrid) -> None:
        image = grid_to_png_url(grid)  # outside the lock: the slow part
        b = grid.bounds
        with self._lock:
            self._grid_version += 1
            self._grid = {
                "version": self._grid_version,
                "image": image,
                "bounds": [[b.south_deg, b.west_deg], [b.north_deg, b.east_deg]],
                "timestamp_utc": _iso(grid.timestamp_utc),
                "prob_inside": round(1.0 - grid.prob_outside, 4),
                "cell_size_m": grid.cell_size_m,
            }
            self._version += 1

    def on_task(self, task: SearchTask | None) -> None:
        with self._lock:
            self._task = None
            if task is not None:
                self._task = {
                    "task_id": task.task_id,
                    "pattern": task.pattern.value,
                    "waypoints": [[w.lat_deg, w.lon_deg] for w in task.waypoints],
                    "expected_duration_s": task.expected_duration_s,
                    "probability_of_success": task.probability_of_success,
                    "orbit_radius_m": task.orbit_radius_m,
                }
            self._version += 1

    def on_detection(self, candidate: Candidate, verdict: Verdict) -> None:
        with self._lock:
            self._detections.appendleft(
                {
                    "candidate_id": candidate.candidate_id,
                    "status": verdict.status.value,
                    "onboard_score": round(candidate.onboard_score, 3),
                    "ground_score": round(verdict.ground_score, 3),
                    "lat_deg": candidate.est_lat_deg,
                    "lon_deg": candidate.est_lon_deg,
                    "thumbnail": jpeg_url(candidate.thumbnail_jpeg),
                    "crop": jpeg_url(candidate.crop_jpeg),
                    "timestamp_utc": _iso(candidate.timestamp_utc),
                }
            )
            self._version += 1

    def on_alert(self, alert: Alert) -> None:
        with self._lock:
            crop = next(
                (d["crop"] for d in self._detections if d["candidate_id"] == alert.candidate_id),
                None,
            )
            previous = self._alerts.get(alert.candidate_id, {})
            self._alerts[alert.candidate_id] = {
                "candidate_id": alert.candidate_id,
                "state": alert.state,
                "lat_deg": alert.lat_deg,
                "lon_deg": alert.lon_deg,
                "position_error_m": alert.position_error_m,
                "ground_score": round(alert.ground_score, 3),
                "raised_utc": _iso(alert.raised_utc),
                "fixes": alert.fixes,
                "crop": crop or previous.get("crop"),
            }
            self._version += 1

    def on_event(self, text: str, level: str = "info") -> None:
        with self._lock:
            when = self._status.timestamp_utc if self._status else None
            self._events.appendleft({"text": text, "level": level, "utc": _iso(when)})
            self._version += 1

    # -- for the web server -----------------------------------------------------

    def snapshot(self, grid_version: int = -1) -> dict:
        """Everything the page needs, as plain JSON-ready data.

        The map image is left out if the page already has ``grid_version``
        (it is the largest item and changes only once per task).
        """
        truth = self._truth() if self._truth is not None else None
        with self._lock:
            status = self._status.model_dump(mode="json") if self._status else None
            grid = self._grid
            if grid is not None and grid["version"] == grid_version:
                grid = {k: v for k, v in grid.items() if k != "image"}
            return {
                "title": self.title,
                "version": self._version,
                "status": status,
                "track": list(self._track),
                "grid": grid,
                "task": self._task,
                "alerts": list(self._alerts.values()),
                "detections": list(self._detections),
                "events": list(self._events),
                "legend": self.legend,
                "sim_truth": None if truth is None else {"lat_deg": truth[0], "lon_deg": truth[1]},
            }
