"""Phase 2: the two-tier drone-to-ground pipeline.

    camera frame -> onboard detector -> Candidate -> radio -> ground detector -> Verdict

Start with README.md in this folder. The names most code needs:

    from talaria_sar.pipeline import (
        Detector, Detection,              # the interface Phase 1 models implement
        OnboardAgent, OnboardConfig,      # runs on the drone
        GroundServer, GroundConfig,       # runs at the ground station
        LinkConfig, SimulatedEndpoint,    # weak-radio simulator
        geolocate_box,                    # pixel box -> lat/lon + error
    )

ZeroMQ and Ultralytics are only imported when a ``ZmqEndpoint`` or a
``YoloDetector`` is actually created, so importing this package never needs them.
"""

from importlib import import_module

# Which file each public name lives in.
#
# The names are loaded "lazily": a file is only imported the first time one of
# its names is asked for (Python calls ``__getattr__`` below when a name is not
# found the normal way). Importing everything here at the top would be simpler,
# but then running a file as a program, for example
# ``python -m talaria_sar.pipeline.ground_server``, would load that file twice
# and Python prints a warning about it.
_WHERE = {
    "Clock": "clock",
    "RealClock": "clock",
    "VirtualClock": "clock",
    "Detection": "detector",
    "Detector": "detector",
    "ScriptedDetector": "detector",
    "SimBlobDetector": "detector",
    "YoloDetector": "detector",
    "make_detector": "detector",
    "EventLog": "eventlog",
    "GeoErrorModel": "geolocation",
    "GeoFix": "geolocation",
    "geolocate_box": "geolocation",
    "geolocate_pixel": "geolocation",
    "GroundConfig": "ground_server",
    "GroundServer": "ground_server",
    "LinkConfig": "link_sim",
    "LinkModel": "link_sim",
    "SimulatedEndpoint": "link_sim",
    "Phase1Detector": "phase1",
    "load_phase1_detector": "phase1",
    "phase1_weights_available": "phase1",
    "OnboardAgent": "onboard_agent",
    "OnboardConfig": "onboard_agent",
    "build_candidate": "onboard_agent",
    "make_simulated_pair": "runner",
    "run_virtual": "runner",
    "Endpoint": "transport",
    "ZmqEndpoint": "transport",
    "make_queue_pair": "transport",
}

__all__ = sorted(_WHERE)


def __getattr__(name: str):
    """Load a public name from its file the first time it is used."""
    if name in _WHERE:
        return getattr(import_module(f"{__name__}.{_WHERE[name]}"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
