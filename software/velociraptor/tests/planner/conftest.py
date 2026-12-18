"""Pytest fixtures for the planner tests."""

from __future__ import annotations

import pytest

from talaria_sar.testing import load_fixtures


@pytest.fixture(scope="session")
def fixtures():
    """Phase 0's sample data (loaded once for the whole test run)."""
    return load_fixtures()
