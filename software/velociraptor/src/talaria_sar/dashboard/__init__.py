"""Operator dashboard: a web page showing the live search, and the human's decision buttons.

    from talaria_sar.dashboard import DashboardState, create_app

``DashboardState`` collects what the search loop reports (it is an
``integration.controller.Observer``). ``create_app`` builds the FastAPI web
server that serves the page and receives the operator's decisions.
See README.md in this folder.
"""

from talaria_sar.dashboard.state import DashboardState

__all__ = ["DashboardState", "create_app"]


def __getattr__(name: str):
    # FastAPI is only imported when the web server is actually built.
    if name == "create_app":
        from talaria_sar.dashboard.app import create_app

        return create_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
