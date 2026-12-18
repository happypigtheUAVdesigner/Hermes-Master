"""The live probability map: particle weights after a search (hand-calculated cases)."""

import math
from datetime import timedelta

import numpy as np
import pytest
from integration_helpers import HOME, LAST_KNOWN_UTC, tiny_drift

from talaria_sar.drift.inputs import ConstantCurrent, ConstantWind, DriftInputs, PointDatum
from talaria_sar.drift.model import DriftResult
from talaria_sar.geo import LocalFrame
from talaria_sar.integration.searchmap import SearchMap, TrackPoint
from talaria_sar.planner import GridGeometry, PlannerConfig, swath_width_m, sweep_width_m

CONFIG = PlannerConfig()
FRAME = LocalFrame(*HOME)


def still_particles(points_en: list[tuple[float, float]]) -> DriftResult:
    """A cloud of particles that do not move, at the given (east, north) metres from HOME."""
    inputs = DriftInputs(
        datum=PointDatum(lat_deg=HOME[0], lon_deg=HOME[1], radius_m=1.0),
        last_known_time_utc=LAST_KNOWN_UTC,
        map_time_utc=LAST_KNOWN_UTC + timedelta(hours=1),
        wind=ConstantWind(speed_mps=0.0, from_deg=0.0),
        current=ConstantCurrent(speed_mps=0.0, to_deg=0.0),
        n_particles=max(10, len(points_en)),
        cell_size_m=25.0,
    )
    latlon = np.array([FRAME.to_latlon(e, n) for e, n in points_en])
    n = len(points_en)
    return DriftResult(
        inputs=inputs,
        times_utc=[inputs.last_known_time_utc, inputs.map_time_utc],
        lat_deg=np.repeat(latlon[:, :1], 2, axis=1),
        lon_deg=np.repeat(latlon[:, 1:], 2, axis=1),
        stranded=np.zeros((n, 2), dtype=bool),
        weights=np.full(n, 1.0 / n),
        object_key="TEST",
        object_description="test particles",
    )


def track(points_en, start_s=0.0, speed_mps=10.0, alt_m=40.0) -> list[TrackPoint]:
    """A flown track through (east, north) points at constant speed."""
    out, t = [], start_s
    for i, (east, north) in enumerate(points_en):
        if i:
            t += math.dist(points_en[i - 1], (east, north)) / speed_mps
        lat, lon = FRAME.to_latlon(east, north)
        out.append(TrackPoint(LAST_KNOWN_UTC + timedelta(seconds=t), lat, lon, alt_m))
    return out


def test_one_pass_scales_a_particle_in_the_strip_by_exp_minus_coverage():
    # Camera strip at 40 m with a 73 degree lens: 2 x 40 x tan(36.5 deg) = 59.2 m wide.
    strip = swath_width_m(40.0, CONFIG.hfov_deg)
    assert strip == pytest.approx(59.2, abs=0.05)
    coverage = sweep_width_m(CONFIG, 40.0) / strip  # Phase 4's numbers: about 0.63
    # Particle 0 is 10 m off the track (inside the strip). Particle 1 is 40 m off (outside).
    search_map = SearchMap(still_particles([(50.0, 10.0), (50.0, 40.0)]), CONFIG)
    update = search_map.apply_search(track([(0.0, 0.0), (100.0, 0.0)]))

    # Before: 0.5 each. After: 0.5 x exp(-coverage) and 0.5, rescaled to add up to 1.
    survived = 0.5 * math.exp(-coverage)
    assert search_map.weights[0] == pytest.approx(survived / (survived + 0.5))
    assert search_map.weights[1] == pytest.approx(0.5 / (survived + 0.5))
    assert update.probability_covered == pytest.approx(0.5 * (1 - math.exp(-coverage)))
    assert update.track_length_m == pytest.approx(100.0, abs=0.01)
    assert update.particles_touched == 1


def test_two_passes_count_twice():
    coverage = sweep_width_m(CONFIG, 40.0) / swath_width_m(40.0, CONFIG.hfov_deg)
    search_map = SearchMap(still_particles([(50.0, 0.0), (5000.0, 5000.0)]), CONFIG)
    search_map.apply_search(track([(0.0, 0.0), (100.0, 0.0), (0.0, 0.0)]))  # out and back
    survived = 0.5 * math.exp(-2 * coverage)
    assert search_map.weights[0] == pytest.approx(survived / (survived + 0.5))


def test_a_particle_beyond_the_end_of_the_track_is_untouched():
    search_map = SearchMap(still_particles([(150.0, 0.0), (-20.0, 0.0)]), CONFIG)
    update = search_map.apply_search(track([(0.0, 0.0), (100.0, 0.0)]))
    assert update.particles_touched == 0
    assert search_map.weights == pytest.approx([0.5, 0.5])


def test_hovering_is_not_searching():
    search_map = SearchMap(still_particles([(0.0, 0.0), (500.0, 0.0)]), CONFIG)
    hover = track([(0.0, 0.0), (0.1, 0.0), (0.0, 0.1)], speed_mps=0.1)
    assert search_map.apply_search(hover).track_length_m == 0.0
    assert search_map.weights == pytest.approx([0.5, 0.5])


def test_particles_are_checked_where_they_were_when_the_drone_passed():
    # The cloud drifts west at 0.2 m/s. A strip over where it WAS at the start
    # misses it later on; a strip over where it has drifted to does not.
    drift = tiny_drift()
    late = 50 * 60.0  # 50 minutes after the last known time: 600 m further west
    over_the_start = track([(-100.0, 0.0), (100.0, 0.0)], start_s=late)
    over_the_cloud = track([(-700.0, 0.0), (-500.0, 0.0)], start_s=late)
    assert SearchMap(drift, CONFIG).apply_search(over_the_start).probability_covered < 0.01
    # (About 0.09: a quarter of the cloud is in the strip, and one pass sees 47 % of it.)
    assert SearchMap(drift, CONFIG).apply_search(over_the_cloud).probability_covered > 0.05


def test_the_grid_reflects_the_search_and_stays_a_valid_map():
    search_map = SearchMap(tiny_drift(), CONFIG)
    when = LAST_KNOWN_UTC + timedelta(minutes=5)
    before = search_map.grid_at(when)
    # Sweep straight through the middle of the cloud (it is 60 m west of HOME by then).
    update = search_map.apply_search(track([(-260.0, 0.0), (140.0, 0.0)], start_s=300.0))
    after = search_map.grid_at(when)

    assert after.bounds == before.bounds and after.shape == before.shape  # maps line up
    assert sum(map(sum, after.probabilities)) + after.prob_outside == pytest.approx(1.0)
    # Probability moved out of the searched strip: the grid rows whose centres
    # are within 20 m of the track, which ran along north = 0 measured from HOME.
    # (The grid is centred on the cloud, not on HOME, so shift the row positions.)
    geom = GridGeometry.from_grid(before)
    _east, north_from_grid_centre = geom.cell_centres()
    _offset_east, offset_north = FRAME.to_local(
        geom.frame.origin_lat_deg, geom.frame.origin_lon_deg
    )
    in_strip = np.abs(north_from_grid_centre + offset_north) < 20.0
    assert after.to_numpy()[in_strip].sum() < 0.8 * before.to_numpy()[in_strip].sum()
    # ...and the bookkeeping agrees with itself.
    assert 0.0 < update.probability_covered < 1.0
    assert search_map.cumulative_pos == pytest.approx(update.probability_covered)


def test_cumulative_chance_combines_searches():
    search_map = SearchMap(tiny_drift(), CONFIG)
    first = search_map.apply_search(track([(-260.0, 0.0), (140.0, 0.0)], start_s=300.0))
    second = search_map.apply_search(track([(-260.0, 40.0), (140.0, 40.0)], start_s=400.0))
    expected = 1 - (1 - first.probability_covered) * (1 - second.probability_covered)
    assert search_map.cumulative_pos == pytest.approx(expected)


def test_positions_between_drift_steps_are_joined_by_straight_lines():
    search_map = SearchMap(tiny_drift(), CONFIG)
    lat_0, lon_0 = search_map.particles_at(LAST_KNOWN_UTC)
    lat_1, lon_1 = search_map.particles_at(LAST_KNOWN_UTC + timedelta(minutes=2))
    lat_half, lon_half = search_map.particles_at(LAST_KNOWN_UTC + timedelta(minutes=1))
    assert lon_half == pytest.approx((lon_0 + lon_1) / 2)
    assert lat_half == pytest.approx((lat_0 + lat_1) / 2)
    # Outside the run the nearest stored step is used.
    lat_before, _ = search_map.particles_at(LAST_KNOWN_UTC - timedelta(hours=1))
    assert lat_before == pytest.approx(lat_0)


def test_a_short_track_changes_nothing():
    search_map = SearchMap(tiny_drift(), CONFIG)
    assert search_map.apply_search(track([(0.0, 0.0)])).track_length_m == 0.0
    assert search_map.cumulative_pos == 0.0


def test_mean_drift_follows_the_current():
    search_map = SearchMap(tiny_drift(), CONFIG)  # drifts west at 0.2 m/s
    east, north = search_map.mean_drift_m(LAST_KNOWN_UTC, LAST_KNOWN_UTC + timedelta(minutes=10))
    assert east == pytest.approx(-120.0, abs=3.0)
    assert north == pytest.approx(0.0, abs=3.0)
