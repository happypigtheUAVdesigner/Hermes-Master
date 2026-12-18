"""Tests that our friendly category names point at real rows of OpenDrift's table."""

import pytest

from talaria_sar.drift.categories import (
    CATEGORIES,
    LeewayCategory,
    category_title,
    downwind_speed_mps,
    opendrift_key,
)


def test_every_friendly_category_has_an_entry_and_an_explanation():
    assert set(CATEGORIES) == set(LeewayCategory)
    for info in CATEGORIES.values():
        assert info.title
        assert len(info.plain_english) > 40


def test_friendly_names_and_raw_keys_both_resolve():
    assert opendrift_key(LeewayCategory.PERSON_UNKNOWN) == "PIW-1"
    assert opendrift_key("person_unknown") == "PIW-1"
    assert opendrift_key("LIFE-RAFT-DB-14") == "LIFE-RAFT-DB-14"  # passed straight through
    assert category_title("person_unknown") == CATEGORIES[LeewayCategory.PERSON_UNKNOWN].title
    assert category_title("LIFE-RAFT-DB-14") == "LIFE-RAFT-DB-14"


# Everything below reads OpenDrift's own table, so it needs OpenDrift installed.


@pytest.fixture(scope="module")
def table():
    pytest.importorskip("opendrift", reason="uv pip install -r requirements/phase-3.txt")
    from talaria_sar.drift.categories import load_opendrift_table

    return load_opendrift_table()


def test_every_friendly_category_exists_in_the_installed_opendrift(table):
    for info in CATEGORIES.values():
        assert info.opendrift_key in table, f"{info.category} -> {info.opendrift_key} not found"


def test_person_categories_map_to_person_in_water_rows(table):
    for category in LeewayCategory:
        if category.value.startswith("person_"):
            description = table[opendrift_key(category)]["Description"]
            assert "PIW" in description or "Person" in description


def test_wind_pushes_a_raft_harder_than_a_person(table):
    wind = 8.0
    person = downwind_speed_mps(table[opendrift_key(LeewayCategory.PERSON_UNKNOWN)], wind)
    raft = downwind_speed_mps(table[opendrift_key(LeewayCategory.LIFE_RAFT_NO_BALLAST)], wind)
    buoy = downwind_speed_mps(table[opendrift_key(LeewayCategory.DRIFT_BUOY)], wind)
    assert raft > 2 * person > 0
    assert buoy == 0
