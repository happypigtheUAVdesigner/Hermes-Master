"""Pictures of a search round, drawn with matplotlib and saved as PNG files.

``plot_round``   three maps side by side: the probability map before the search
                 with the planned track, the probability of detection the track
                 gives, and the probability map after (if nothing is found).
``plot_summary`` one line chart: chance of having found the person so far,
                 against minutes flown.

These are developer figures. The live operator dashboard belongs to Phase 5a.

Drawing choices: each map uses ONE colour running from pale (low) to dark
(high), blue for "where the person might be" and orange for "how well we
looked", so the two are never confused. The before and after maps share one
colour scale, so a cell that got paler really did lose probability.
North is up, east is right, axes are metres from the centre of the grid.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from matplotlib import patheffects
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.figure import Figure

from talaria_sar.planner.chooser import PlanResult
from talaria_sar.planner.gridmath import GridGeometry

# Colours: page, text, and two single-hue ramps (pale -> dark).
_SURFACE = "#fcfcfb"
_INK = "#0b0b0b"
_INK_SOFT = "#52514e"
_BLUE = LinearSegmentedColormap.from_list(
    "sar_blue", [_SURFACE, "#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
)
_ORANGE = LinearSegmentedColormap.from_list(
    "sar_orange", [_SURFACE, "#fbd9c9", "#f3a17d", "#eb6834", "#a8431b", "#6e2a0e"]
)
# A white outline behind lines and markers keeps them readable on dark cells.
_HALO = [patheffects.withStroke(linewidth=3.0, foreground="white")]


def _new_figure(width_in: float, height_in: float) -> Figure:
    """A figure that draws straight to a file (no window, works on any machine)."""
    fig = Figure(figsize=(width_in, height_in), facecolor=_SURFACE, layout="constrained")
    FigureCanvasAgg(fig)
    return fig


def _style_axes(ax, title: str) -> None:
    ax.set_title(title, fontsize=11, color=_INK, loc="left")
    ax.set_facecolor(_SURFACE)
    ax.tick_params(colors=_INK_SOFT, labelsize=8, length=3)
    for spine in ax.spines.values():
        spine.set_color("#c9c8c2")
        spine.set_linewidth(0.8)


def _draw_map(ax, fig: Figure, values, geom: GridGeometry, cmap, vmax: float, bar_label: str):
    """One coloured grid with its colour bar underneath."""
    image = ax.imshow(
        values,
        origin="lower",  # row 0 of the grid is the SOUTH edge, so it goes at the bottom
        extent=(geom.west_m, geom.east_m, geom.south_m, geom.north_m),
        cmap=cmap,
        vmin=0.0,
        vmax=vmax,
        interpolation="nearest",
    )
    ax.set_aspect("equal")
    ax.set_xlabel("metres east", fontsize=8, color=_INK_SOFT)
    bar = fig.colorbar(image, ax=ax, orientation="horizontal", shrink=0.85, pad=0.03, aspect=35)
    bar.set_label(bar_label, fontsize=8, color=_INK_SOFT)
    bar.ax.tick_params(colors=_INK_SOFT, labelsize=8, length=3)
    bar.outline.set_visible(False)
    return image


def _draw_track(ax, drone_en: np.ndarray, points_en: np.ndarray, with_legend: bool) -> None:
    """The transit leg (dashed), the search pattern (solid), start and end markers."""
    ax.plot(
        [drone_en[0], points_en[0, 0]],
        [drone_en[1], points_en[0, 1]],
        color=_INK,
        linewidth=1.2,
        linestyle=(0, (4, 3)),
        path_effects=_HALO,
        label="transit",
    )
    ax.plot(
        points_en[:, 0],
        points_en[:, 1],
        color=_INK,
        linewidth=1.4,
        path_effects=_HALO,
        label="search track",
    )
    marker = {"color": _INK, "markersize": 8, "markeredgecolor": "white", "linestyle": "none"}
    ax.plot(*drone_en, marker="^", label="drone at start", **marker)
    ax.plot(*points_en[-1], marker="s", label="end of task", **marker)
    if with_legend:
        legend = ax.legend(loc="upper left", fontsize=8, frameon=True, framealpha=0.9)
        legend.get_frame().set_edgecolor("#c9c8c2")
        for text in legend.get_texts():
            text.set_color(_INK)


def plot_round(result: PlanResult, path: str | Path, round_number: int | None = None) -> Path:
    """Save the before / POD / after figure for one planning result."""
    geom = GridGeometry.from_grid(result.grid_before)
    before = result.grid_before.to_numpy() * 100.0  # show percentages, not fractions
    after = result.grid_after.to_numpy() * 100.0
    drone_en = np.array(geom.to_local(result.drone.lat_deg, result.drone.lon_deg))
    points_en = result.chosen.points_en
    # One shared scale for both probability maps (never zero, or imshow complains).
    prob_max = max(float(before.max()), float(after.max()), 1e-9)

    fig = _new_figure(15.0, 6.0)
    ax_before, ax_pod, ax_after = fig.subplots(1, 3, sharex=True, sharey=True)
    prob_label = "chance the person is in the cell (%)"

    _style_axes(ax_before, "Before: where the person might be")
    _draw_map(ax_before, fig, before, geom, _BLUE, prob_max, prob_label)
    _draw_track(ax_before, drone_en, points_en, with_legend=True)
    ax_before.set_ylabel("metres north", fontsize=8, color=_INK_SOFT)

    _style_axes(ax_pod, "This search: chance of spotting them if they are there")
    _draw_map(ax_pod, fig, result.chosen.pod * 100.0, geom, _ORANGE, 100.0, "detection chance (%)")
    _draw_track(ax_pod, drone_en, points_en, with_legend=False)

    _style_axes(ax_after, "After: if nothing was found")
    _draw_map(ax_after, fig, after, geom, _BLUE, prob_max, prob_label)

    c = result.chosen
    prefix = f"Round {round_number}: " if round_number is not None else ""
    fig.suptitle(
        f"{prefix}{c.label}   |   probability of success {c.pos:.1%} "
        f"in {c.task_s / 60:.1f} min ({c.pos_per_min:.1%} per minute)",
        fontsize=12,
        color=_INK,
        y=0.985,
    )
    # Keep the three maps (and their own titles) out of the top strip used by the heading.
    fig.get_layout_engine().set(rect=(0.0, 0.0, 1.0, 0.93))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=_SURFACE)
    return path


def plot_summary(minutes_flown: list[float], cumulative_pos: list[float], path: str | Path) -> Path:
    """Save a chart of "chance the person has been found by now" against minutes flown.

    Both lists have one entry per finished round. The line starts at (0, 0).
    """
    if len(minutes_flown) != len(cumulative_pos):
        raise ValueError("minutes_flown and cumulative_pos must be the same length")
    x = [0.0, *minutes_flown]
    y = [0.0, *(p * 100.0 for p in cumulative_pos)]

    fig = _new_figure(7.0, 4.2)
    ax = fig.subplots()
    _style_axes(ax, "Chance the person has been found, by minutes flown")
    ax.plot(
        x,
        y,
        color="#2a78d6",
        linewidth=2.0,
        marker="o",
        markersize=7,
        markeredgecolor=_SURFACE,
        markeredgewidth=1.5,
    )
    for i, (xi, yi) in enumerate(zip(x[1:], y[1:], strict=True), start=1):
        ax.annotate(
            f"round {i}: {yi:.0f}%",
            (xi, yi),
            textcoords="offset points",
            xytext=(0, 9),
            ha="center",
            fontsize=8,
            color=_INK,
        )
    ax.set_xlim(0.0, max(x) * 1.08 if max(x) > 0 else 1.0)
    ax.set_ylim(0.0, 100.0)
    ax.set_xlabel("minutes flown (transit + search)", fontsize=9, color=_INK_SOFT)
    ax.set_ylabel("cumulative probability of success (%)", fontsize=9, color=_INK_SOFT)
    ax.grid(axis="y", color="#e4e3de", linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130, facecolor=_SURFACE)
    return path
