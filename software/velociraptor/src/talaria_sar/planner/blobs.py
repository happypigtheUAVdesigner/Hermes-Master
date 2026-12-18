"""Find the "blobs" of probability in a grid and measure each one.

The chooser needs to know WHERE to put search patterns and HOW BIG and in WHICH
DIRECTION to make them. This file answers that by describing the map as a few
blobs, each with a centre, a peak, a long-axis direction and a spread.

Method (all standard tools from ``scipy.ndimage``):

1. Blur the grid slightly so single noisy cells do not become blobs.
2. Outline the smallest region that holds 90 % of the probability
   (``blob_mass_fraction``): sort the cells from most to least likely and keep
   adding cells until 90 % is inside.
3. Each separate island of that region is one blob (``scipy.ndimage.label``).
4. For each island, the probability-weighted mean gives the centre and the
   probability-weighted covariance gives the long axis and the spread along and
   across it (the same maths as fitting an ellipse).

If there are two or more blobs, one extra "blob" describing the WHOLE map is
added, so the chooser can also consider one big pattern over everything.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from talaria_sar.datatypes import ProbabilityGrid
from talaria_sar.planner.config import PlannerConfig
from talaria_sar.planner.gridmath import GridGeometry


@dataclass(frozen=True)
class Blob:
    """One island of probability, described as an ellipse."""

    name: str  # "blob-1" (the heaviest), "blob-2", ... or "all"
    mass: float  # probability inside this blob's outline
    center_en: tuple[float, float]  # probability-weighted centre, local metres
    peak_en: tuple[float, float]  # centre of its most likely cell
    axis_heading_deg: float  # compass direction of the long axis, 0 <= value < 180
    sigma_major_m: float  # spread along the long axis (1 standard deviation)
    sigma_minor_m: float  # spread across it


def _describe(
    name: str,
    weights: np.ndarray,
    smooth: np.ndarray,
    geom: GridGeometry,
) -> Blob:
    """Measure one blob. ``weights`` is the grid with everything outside the blob set to 0."""
    east, north = geom.cell_centres()
    mass = float(weights.sum())
    mean_e = float((weights * east).sum() / mass)
    mean_n = float((weights * north).sum() / mass)

    # Probability-weighted covariance of position. The cell^2 / 12 term is the
    # spread of probability inside one square cell, so a one-cell blob still has a size.
    d_east, d_north = east - mean_e, north - mean_n
    within_cell = geom.cell_size_m**2 / 12.0
    var_e = float((weights * d_east**2).sum() / mass) + within_cell
    var_n = float((weights * d_north**2).sum() / mass) + within_cell
    cov_en = float((weights * d_east * d_north).sum() / mass)

    # Eigenvectors of the covariance matrix are the ellipse's axes; eigenvalues
    # are the variances along them. eigh returns the smallest eigenvalue first.
    eigenvalues, eigenvectors = np.linalg.eigh(np.array([[var_e, cov_en], [cov_en, var_n]]))
    major_e, major_n = eigenvectors[:, 1]
    heading = math.degrees(math.atan2(major_e, major_n)) % 180.0

    # Most likely cell of the blob (using the blurred grid, which is less jumpy).
    peak_row, peak_col = np.unravel_index(
        np.argmax(np.where(weights > 0, smooth, -1.0)), weights.shape
    )
    return Blob(
        name=name,
        mass=mass,
        center_en=(mean_e, mean_n),
        peak_en=(float(east[peak_row, peak_col]), float(north[peak_row, peak_col])),
        axis_heading_deg=heading,
        sigma_major_m=math.sqrt(float(eigenvalues[1])),
        sigma_minor_m=math.sqrt(float(eigenvalues[0])),
    )


def find_blobs(grid: ProbabilityGrid, config: PlannerConfig | None = None) -> list[Blob]:
    """Describe the grid as a short list of blobs, heaviest first.

    Returns an empty list if the grid holds no probability at all.
    """
    config = config or PlannerConfig()
    geom = GridGeometry.from_grid(grid)
    probs = grid.to_numpy()
    in_grid = float(probs.sum())
    if in_grid <= 0.0:
        return []

    # Step 1: blur.
    if config.blob_smooth_cells > 0:
        smooth = ndimage.gaussian_filter(probs, sigma=config.blob_smooth_cells, mode="constant")
    else:
        smooth = probs

    # Step 2: the smallest set of cells holding blob_mass_fraction of the probability.
    ordered = np.sort(smooth, axis=None)[::-1]  # most likely cell first
    running_total = np.cumsum(ordered)
    cutoff_index = int(np.searchsorted(running_total, config.blob_mass_fraction * ordered.sum()))
    threshold = ordered[min(cutoff_index, len(ordered) - 1)]
    region = (smooth >= threshold) & (smooth > 0)

    # Step 3: separate islands. The 3x3 structure means diagonal neighbours count as joined.
    labels, n_islands = ndimage.label(region, structure=np.ones((3, 3)))

    # Step 4: measure each island that is heavy enough to matter.
    islands = []
    for island in range(1, n_islands + 1):
        weights = np.where(labels == island, probs, 0.0)
        if weights.sum() >= config.blob_min_mass * in_grid:
            islands.append(weights)
    islands.sort(key=lambda w: float(w.sum()), reverse=True)
    blobs = [
        _describe(f"blob-{i + 1}", weights, smooth, geom)
        for i, weights in enumerate(islands[: config.max_blobs])
    ]

    if len(blobs) != 1:
        # Several blobs (or, oddly, none heavy enough): also offer the whole map as one.
        blobs.append(_describe("all", probs, smooth, geom))
    return blobs
