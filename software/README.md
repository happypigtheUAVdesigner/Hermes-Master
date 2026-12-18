# Software

| Folder | What it is |
|---|---|
| [`hermes_designer/`](hermes_designer/) | **Hermes Designer.** macOS/web app for conceptual design. One solver (≈280 equations, ≈300 variables) feeds requirements, geometry, aero, constraint diagram, propulsion, mass and CG, stability and trim, structures, mission and trade studies. Architecture in [`docs/ARCHITECTURE.md`](hermes_designer/docs/ARCHITECTURE.md). |
| [`velociraptor/`](velociraptor/) | **talaria-sar.** Maritime search-and-rescue software: drift map, search planner, two-tier detection, geolocation and an operator dashboard, all running in simulation with ArduPilot SITL. A confirmed detection makes the drone orbit and wait for a human decision. |
| [`detection/`](detection/) | First drone-camera detection prototype (Oct 2026): YOLO detector, tracker, simulated telemetry and GPS-tagged sightings. `weights/best.pt` is my trained model. |
| [`website/`](website/) | Source for https://talaria-uav.vercel.app/: static site + Vercel functions and an admin page for posting updates. |
| [`reveal-renderer/`](reveal-renderer/) | Python pipeline that rendered the Spearhead 3 reveal video and Instagram stills |
| [`tools/`](tools/) | Small aero utilities (unit conversions) with tests |

## Left out on purpose
- Virtual environments, `node_modules`, caches and build outputs: reinstall them from `pyproject.toml` / `package.json`.
- Secrets (`.env.local`), the website's subscriber list and saved content, and private funding details.
- Test videos and third-party model weights (`waldo.pt`, `yolov8n.pt`) in `detection/`: point `MODEL` and `VIDEO` in `main.py` at your own.
