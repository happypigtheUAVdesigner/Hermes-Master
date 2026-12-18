"""The schema freeze.

Several phases are built in parallel against the message formats, so the
formats must not change by accident. These tests fail if they do.

IF A TEST HERE FAILS, you (or a library upgrade) changed a shared data type.
* Not on purpose? Undo the change in ``src/talaria_sar/datatypes/``.
* On purpose and agreed with everyone using the type? Bump ``SCHEMA_VERSION``
  in ``datatypes/common.py``, run ``uv run sar-schemas`` and commit the result.
"""

import json
import tomllib
from pathlib import Path

import jsonschema
import pytest

from talaria_sar.datatypes import MESSAGE_TYPES, SCHEMA_VERSION
from talaria_sar.datatypes.export import LOCK_FILE, SCHEMA_DIR, render_lock, render_schemas

REPO = Path(__file__).resolve().parents[1]
HOW_TO_FIX = (
    "The shared message schemas are frozen. If this change is intended and agreed, "
    "bump SCHEMA_VERSION and run `uv run sar-schemas`."
)


def test_lock_version_matches_code():
    lock = json.loads(LOCK_FILE.read_text())
    assert lock["schema_version"] == SCHEMA_VERSION, HOW_TO_FIX


def test_schemas_match_the_lock():
    """The schemas the code produces today have the same fingerprints as the lock."""
    lock = json.loads(LOCK_FILE.read_text())
    assert render_lock(render_schemas())["sha256"] == lock["sha256"], HOW_TO_FIX


def test_committed_schema_files_are_current():
    for name, text in render_schemas().items():
        assert (SCHEMA_DIR / name).read_text() == text, f"{name} is out of date. {HOW_TO_FIX}"


@pytest.mark.parametrize("message_type", MESSAGE_TYPES, ids=lambda t: t.__name__)
def test_committed_examples_obey_the_schemas(message_type):
    """Checked with an independent JSON Schema library, not with our own classes."""
    name = message_type.__name__
    schema = json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text())
    example = json.loads((SCHEMA_DIR / "examples" / f"{name}.json").read_text())
    jsonschema.validate(example, schema)
    message_type.model_validate(example)


def test_requirements_base_matches_pyproject():
    """requirements/base.txt and pyproject.toml must list the same dependencies."""
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    lines = (REPO / "requirements" / "base.txt").read_text().splitlines()
    base = [line.strip() for line in lines if line.strip() and not line.startswith("#")]
    assert sorted(base) == sorted(pyproject["project"]["dependencies"])
