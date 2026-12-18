"""Tests that the sample data in tests/fixtures/ loads and hangs together."""

import math

import numpy as np

from talaria_sar.datatypes import SCHEMA_VERSION, VerdictStatus
from talaria_sar.geo import LocalFrame
from talaria_sar.imaging import decode_jpeg
from talaria_sar.testing import load_fixtures

FX = load_fixtures()


def test_counts():
    assert len(FX.frames_with_person) == 2
    assert len(FX.frames_without_person) == 2
    assert len(FX.frames) == 4
    assert len(FX.candidates) == len(FX.verdicts) == 3
    assert len(FX.probability_grids) == 3


def test_everything_is_on_the_frozen_schema_version():
    items = [*FX.frames, *FX.candidates, *FX.verdicts, *FX.probability_grids, FX.search_task]
    assert {i.schema_version for i in items} == {SCHEMA_VERSION}


def test_truth_agrees_with_the_frame_lists():
    assert all(FX.ground_truth[f.frame_id].person_in_view for f in FX.frames_with_person)
    assert not any(FX.ground_truth[f.frame_id].person_in_view for f in FX.frames_without_person)


def test_frame_images_decode_at_camera_size():
    for frame in FX.frames:
        image = decode_jpeg(frame.image_jpeg)
        assert image.shape == (frame.camera.height_px, frame.camera.width_px, 3)


def test_candidates_and_verdicts_link_up():
    frame_ids = {f.frame_id for f in FX.frames}
    assert all(c.frame_id in frame_ids for c in FX.candidates)
    assert [v.candidate_id for v in FX.verdicts] == [c.candidate_id for c in FX.candidates]
    assert [v.status for v in FX.verdicts] == [
        VerdictStatus.CONFIRMED,
        VerdictStatus.CONFIRMED,
        VerdictStatus.REJECTED,
    ]


def test_confirmed_candidates_are_near_the_true_person():
    for candidate, verdict in zip(FX.candidates, FX.verdicts, strict=True):
        truth = FX.ground_truth[candidate.frame_id]
        frame = LocalFrame(truth.person_lat_deg, truth.person_lon_deg)
        east, north = frame.to_local(candidate.est_lat_deg, candidate.est_lon_deg)
        error_m = math.hypot(east, north)
        if verdict.status == VerdictStatus.CONFIRMED:
            assert error_m < 2.0
        else:
            assert error_m > 20.0  # the false alarm is somewhere else entirely


def test_probability_blob_drifts_and_spreads():
    grids = [g.to_numpy() for g in FX.probability_grids]
    times = [g.timestamp_utc for g in FX.probability_grids]
    assert times == sorted(times) and len(set(times)) == 3
    peaks = [np.unravel_index(g.argmax(), g.shape) for g in grids]
    assert peaks[0] != peaks[2]  # the blob moved
    assert grids[0].max() > grids[1].max() > grids[2].max()  # and spread out


def test_search_task_has_waypoints_at_its_altitude():
    task = FX.search_task
    assert len(task.waypoints) >= 2
    assert all(w.alt_m == task.altitude_m for w in task.waypoints)
