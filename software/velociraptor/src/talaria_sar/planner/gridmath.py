"""Where the cells of a ``ProbabilityGrid`` are, in flat metres.

The planner does all its geometry in a flat "metres east / metres north" frame
centred on the middle of the grid, then converts the finished waypoints back to
latitude / longitude. A search area is a few kilometres across, so treating the
sea as flat is accurate to well under a metre.

Reminder of the grid layout (set in Phase 0): ``probabilities[row][col]``,
row 0 is the SOUTH edge, column 0 is the WEST edge.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from talaria_sar.datatypes import ProbabilityGrid
from talaria_sar.geo import LocalFrame


@dataclass(frozen=True)
class GridGeometry:
    """The position and size of a grid in local metres."""

    frame: LocalFrame  # origin = centre of the grid
    rows: int
    cols: int
    cell_size_m: float
    west_m: float  # east-coordinate of the grid's west edge
    south_m: float  # north-coordinate of the grid's south edge

    @classmethod
    def from_grid(cls, grid: ProbabilityGrid) -> GridGeometry:
        """Work out the geometry of a ``ProbabilityGrid`` from its bounds."""
        b = grid.bounds
        frame = LocalFrame((b.south_deg + b.north_deg) / 2.0, (b.west_deg + b.east_deg) / 2.0)
        west_m, south_m = frame.to_local(b.south_deg, b.west_deg)
        rows, cols = grid.shape
        return cls(
            frame=frame,
            rows=rows,
            cols=cols,
            cell_size_m=grid.cell_size_m,
            west_m=west_m,
            south_m=south_m,
        )

    @property
    def east_m(self) -> float:
        """East-coordinate of the grid's east edge."""
        return self.west_m + self.cols * self.cell_size_m

    @property
    def north_m(self) -> float:
        """North-coordinate of the grid's north edge."""
        return self.south_m + self.rows * self.cell_size_m

    @property
    def cell_area_m2(self) -> float:
        return self.cell_size_m**2

    def cell_centres(self) -> tuple[np.ndarray, np.ndarray]:
        """(east, north) of every cell centre, each an array of shape (rows, cols)."""
        east_1d = self.west_m + self.cell_size_m * (np.arange(self.cols) + 0.5)
        north_1d = self.south_m + self.cell_size_m * (np.arange(self.rows) + 0.5)
        return np.meshgrid(east_1d, north_1d)

    def cell_index(self, east_m: np.ndarray, north_m: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(row, col) of the cell containing each point. May be outside the grid."""
        col = np.floor((np.asarray(east_m) - self.west_m) / self.cell_size_m).astype(int)
        row = np.floor((np.asarray(north_m) - self.south_m) / self.cell_size_m).astype(int)
        return row, col

    def to_latlon(self, east_m: float, north_m: float) -> tuple[float, float]:
        """Local metres -> (lat, lon)."""
        return self.frame.to_latlon(east_m, north_m)

    def to_local(self, lat_deg: float, lon_deg: float) -> tuple[float, float]:
        """(lat, lon) -> local (east, north) metres."""
        return self.frame.to_local(lat_deg, lon_deg)

    def points_to_local(self, latlon_points: list[tuple[float, float]]) -> np.ndarray:
        """A list of (lat, lon) -> array of shape (N, 2) holding (east, north) metres."""
        return np.array([self.to_local(lat, lon) for lat, lon in latlon_points], dtype=float)
