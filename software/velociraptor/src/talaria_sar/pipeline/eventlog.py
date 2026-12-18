"""Event log: one line of JSON per thing that happened.

The format is JSON Lines (``.jsonl``): each line is a complete JSON object, so
the file can be read while it is still being written, and a crash loses at
most the last line. Read it back with:

    import json
    events = [json.loads(line) for line in open("out.nosync/phase2/events.jsonl")]

Every event has ``t_s`` (seconds on the pipeline clock), ``utc``, ``source``
("onboard" or "ground") and ``event`` (what happened), plus details.
Image bytes are never written here: the ground server saves crops as .jpg files.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from talaria_sar.pipeline.clock import Clock

# Where Phase 2 writes logs, crops and reports: <repo>/out.nosync/phase2/.
# ".nosync" keeps it out of iCloud, and the folder is ignored by git.
OUTPUT_DIR = Path(__file__).resolve().parents[3] / "out.nosync" / "phase2"


class EventLog:
    """Collects events in memory and, if given a path, appends them to a file."""

    def __init__(self, clock: Clock, path: Path | None = None) -> None:
        self.clock = clock
        self.path = path
        self.events: list[dict[str, Any]] = []
        self._file = None
        # The demo's ZeroMQ mode writes from two threads (drone and ground).
        # The lock makes sure two lines never get mixed together.
        self._lock = threading.Lock()
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._file = path.open("a", encoding="utf-8")  # "a" = add to the end

    def write(self, source: str, event: str, **details: Any) -> dict[str, Any]:
        """Record one event. Returns the stored record."""
        record = {
            "t_s": round(self.clock.now_s(), 4),
            "utc": self.clock.utc_now().isoformat(),
            "source": source,
            "event": event,
            **details,
        }
        with self._lock:
            self.events.append(record)
            if self._file is not None:
                self._file.write(json.dumps(record) + "\n")
                self._file.flush()  # push it to disk now, so a crash loses nothing
        return record

    def of_kind(self, event: str) -> list[dict[str, Any]]:
        """All recorded events with this name (handy in tests and summaries)."""
        return [e for e in self.events if e["event"] == event]

    def close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
