"""Tests for the bandwidth report. Sizes are measured, so only relationships are checked."""

import pytest

from talaria_sar.pipeline.bandwidth import (
    CANDIDATES_PER_FRAME,
    FRAME_RATES_FPS,
    frame_rate_table,
    measure_message_sizes,
    radio_table,
    report,
    required_kB_per_s,
    run_link_trial,
)
from talaria_sar.pipeline.onboard_agent import OnboardConfig


def test_message_sizes_make_sense(fx):
    sizes = measure_message_sizes(fx)
    assert sizes.samples == len(fx.candidates)
    assert 0 < sizes.thumbnail < sizes.crop < sizes.candidate_compact < sizes.candidate_json
    assert sizes.crop + sizes.thumbnail < sizes.candidate_compact
    assert 0 < sizes.verdict < sizes.candidate_compact
    # The reason candidates exist: a whole frame is many times bigger.
    assert sizes.full_frame > 5 * sizes.candidate_compact


def test_bigger_crops_make_bigger_messages(fx):
    small = measure_message_sizes(fx, OnboardConfig(crop_min_px=64, crop_max_px=64))
    large = measure_message_sizes(fx, OnboardConfig(crop_min_px=256, crop_max_px=256))
    assert large.crop > small.crop
    assert large.candidate_compact > small.candidate_compact


def test_link_load_formula():
    # 2 frames/s x 0.5 candidates per frame x 4000 bytes = 4000 bytes/s = 4 kB/s.
    assert required_kB_per_s(2.0, 0.5, 4000.0) == pytest.approx(4.0)
    assert required_kB_per_s(30.0, 0.0, 4000.0) == 0.0
    # Doubling the frame rate doubles the load.
    assert required_kB_per_s(10.0, 1.0, 3000.0) == 2 * required_kB_per_s(5.0, 1.0, 3000.0)


def test_tables_have_a_row_per_frame_rate_and_a_column_per_candidate_rate(fx):
    sizes = measure_message_sizes(fx)
    lines = frame_rate_table(sizes).splitlines()
    assert len(lines) == 2 + len(FRAME_RATES_FPS)  # header, divider, one row per rate
    assert lines[0].count("cand/frame") == len(CANDIDATES_PER_FRAME)
    assert "full video" in lines[0]
    for fps, line in zip(FRAME_RATES_FPS, lines[2:], strict=True):
        assert line.startswith(f"| {fps} fps |")
    assert "candidates per second" in radio_table(sizes)


def test_fast_link_delivers_everything(fx):
    result = run_link_trial(1000.0, fps=2.0, duration_s=5.0, fixtures=fx)
    assert result.candidates == 10
    assert result.answered == 10
    assert result.dropped_queue_full == 0 and result.gave_up == 0
    assert result.offered_kB_per_s > 0


def test_overloaded_link_drops_candidates_and_takes_longer(fx):
    fast = run_link_trial(1000.0, fps=2.0, duration_s=15.0, fixtures=fx)
    slow = run_link_trial(2.0, fps=2.0, duration_s=15.0, fixtures=fx)  # 0.25 kB/s
    assert slow.candidates == fast.candidates == 30
    assert slow.dropped_queue_full > 0
    assert slow.answered < fast.answered
    assert slow.mean_delay_s > fast.mean_delay_s
    assert slow.offered_kB_per_s > 2.0 / 8.0  # more was offered than the link carries


def test_report_has_all_sections(fx):
    text = report(fx, with_simulation=False)
    for heading in ("# Phase 2 link bandwidth report", "## Message sizes", "## 1.", "## 2."):
        assert heading in text
    assert "## 3." not in text
    assert "ASSUMPTION" in text
