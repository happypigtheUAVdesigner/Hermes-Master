"""pytest set-up for the Phase 2 (pipeline) tests. Helper functions are in pipeline_helpers.py."""

import pytest

from talaria_sar.testing import load_fixtures


@pytest.fixture(scope="session")
def fx():
    """The Phase 0 sample data (loaded once for the whole test run)."""
    return load_fixtures()
