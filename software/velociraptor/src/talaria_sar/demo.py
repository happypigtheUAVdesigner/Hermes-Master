"""Phase 0 demo: fly one lawnmower search over a drifting person and save what happened.

Run it with:

    uv run sar-demo

Then open ``out.nosync/map.html`` in a browser.

There is no detector yet, so nothing here "finds" the person. The demo shows that
the world, the camera and the shared data types work together.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import folium
from PIL import Image, ImageDraw

from talaria_sar.datatypes import FramePacket
from talaria_sar.geo import packet_footprint_latlon
from talaria_sar.imaging import decode_jpeg
from talaria_sar.sim import GroundTruth, SimConfig, SimWorld

DEFAULT_OUT = Path(__file__).resolve().parents[2] / "out.nosync"


def save_annotated(packet: FramePacket, truth: GroundTruth, path: Path) -> None:
    """Save a frame with a red box drawn around the (true) person position."""
    image = Image.fromarray(decode_jpeg(packet.image_jpeg))
    box = truth.person_pixel_box
    if box is not None:
        pad = 12  # draw the box a little larger than the person so it is easy to spot
        ImageDraw.Draw(image).rectangle(
            (box.x_min - pad, box.y_min - pad, box.x_max + pad, box.y_max + pad),
            outline=(255, 40, 40),
            width=3,
        )
    image.save(path, quality=90)


def build_map(
    world: SimWorld, packets: list[FramePacket], truths: list[GroundTruth], path: Path
) -> None:
    """Write an interactive Leaflet map (needs internet to load the map tiles)."""
    lkp = world.last_known_latlon
    sea_map = folium.Map(location=lkp, zoom_start=17, control_scale=True)

    # Camera footprints: the strip of sea each frame saw. Green = person was in it.
    for packet, truth in zip(packets, truths, strict=True):
        seen = truth.person_in_view
        folium.Polygon(
            packet_footprint_latlon(packet),
            color="#1a9850" if seen else "#4575b4",
            weight=2 if seen else 0,
            fill=True,
            fill_opacity=0.5 if seen else 0.06,
            tooltip=f"{packet.frame_id}{' (person in view)' if seen else ''}",
        ).add_to(sea_map)

    folium.PolyLine(
        [(p.lat_deg, p.lon_deg) for p in packets], color="#222222", weight=2, tooltip="Drone track"
    ).add_to(sea_map)
    folium.PolyLine(
        [(t.person_lat_deg, t.person_lon_deg) for t in truths],
        color="#d73027",
        weight=4,
        tooltip="Person's true drift (hidden from the pipeline)",
    ).add_to(sea_map)

    folium.Marker(lkp, tooltip="Last known position", icon=folium.Icon(color="orange")).add_to(
        sea_map
    )
    folium.CircleMarker(
        (truths[0].person_lat_deg, truths[0].person_lon_deg),
        radius=5,
        color="#d73027",
        fill=True,
        tooltip="Person at start",
    ).add_to(sea_map)
    folium.CircleMarker(
        (truths[-1].person_lat_deg, truths[-1].person_lon_deg),
        radius=5,
        color="#7f0000",
        fill=True,
        tooltip="Person at end",
    ).add_to(sea_map)
    folium.Marker(
        (packets[0].lat_deg, packets[0].lon_deg),
        tooltip="Drone start",
        icon=folium.Icon(color="green"),
    ).add_to(sea_map)
    sea_map.save(str(path))


def run_demo(
    out_dir: Path, seed: int, max_frames: int | None, config: SimConfig | None = None
) -> dict:
    """Run the demo and return a summary dictionary (also saved as summary.json)."""
    started = time.time()
    frames_dir = out_dir / "frames"
    visible_dir = out_dir / "person_in_view"
    frames_dir.mkdir(parents=True, exist_ok=True)
    visible_dir.mkdir(parents=True, exist_ok=True)
    # Clear frames from an earlier run so old and new pictures do not mix.
    for old in [*frames_dir.glob("*.jpg"), *visible_dir.glob("*.jpg")]:
        old.unlink()

    world = SimWorld(config, seed=seed)
    task = world.make_demo_task()
    (out_dir / "search_task.json").write_text(task.to_json(indent=2))

    packets: list[FramePacket] = []
    truths: list[GroundTruth] = []
    with (out_dir / "frames.jsonl").open("w") as index_file:
        for packet, truth in world.fly(task, max_frames=max_frames):
            image_name = f"{packet.frame_id}.jpg"
            (frames_dir / image_name).write_bytes(packet.image_jpeg)
            if truth.person_in_view:
                save_annotated(packet, truth, visible_dir / image_name)
            # One line per frame: everything in the FramePacket except the big
            # image (which is saved as a .jpg next to it), plus the hidden truth.
            line = packet.model_dump(mode="json", exclude={"image_jpeg"})
            line["image_file"] = f"frames/{image_name}"
            line["truth"] = truth.model_dump(mode="json")
            index_file.write(json.dumps(line) + "\n")
            if not packets:
                # Save one complete FramePacket, image included, as a reference.
                (out_dir / "example_frame_packet.json").write_text(packet.to_json())
            packets.append(packet)
            truths.append(truth)

    build_map(world, packets, truths, out_dir / "map.html")

    seen_frames = [t.frame_id for t in truths if t.person_in_view]
    summary = {
        "seed": seed,
        "frames": len(packets),
        "flight_time_s": (packets[-1].timestamp_utc - packets[0].timestamp_utc).total_seconds(),
        "person_in_view_frames": seen_frames,
        "real_sea_photos": world.using_real_sea,
        "real_person_cutouts": world.using_real_person,
        "output_folder": str(out_dir),
        "compute_time_s": round(time.time() - started, 1),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="talaria-sar Phase 0 demo")
    parser.add_argument("--seed", type=int, default=1, help="random seed (same seed = same run)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder")
    parser.add_argument("--max-frames", type=int, default=None, help="stop early after N frames")
    args = parser.parse_args()

    print("Flying a lawnmower search over the simulated sea...")
    summary = run_demo(args.out, args.seed, args.max_frames)

    print(f"\nDone in {summary['compute_time_s']} s.")
    print(f"  Frames captured : {summary['frames']} ({summary['flight_time_s']:.0f} s of flight)")
    print(f"  Person in view  : {len(summary['person_in_view_frames'])} frames")
    if not summary["real_sea_photos"]:
        print("  NOTE: no photos in assets/sea, so a drawn placeholder sea was used.")
    if not summary["real_person_cutouts"]:
        print("  NOTE: no cut-outs in assets/person, so a drawn placeholder person was used.")
    print(f"\nOutput folder: {summary['output_folder']}")
    print("  map.html            interactive map (open in a browser)")
    print("  person_in_view/     frames containing the person, boxed in red")
    print("  frames/             every frame")
    print("  frames.jsonl        position, attitude and truth for every frame")


if __name__ == "__main__":
    main()
