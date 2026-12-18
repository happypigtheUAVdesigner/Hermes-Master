from video_input import VideoInput
from detector import Detector
from tracker import Tracker
from output import Output
from telemetry import SimulatedTelemetry

# ---- settings: change things here ----
VIDEO = "video.mp4"
MODEL = "waldo.pt"
CONFIDENCE = 0.45
# ---------------------------------------

def main():
    video = VideoInput(VIDEO)
    detector = Detector(MODEL, conf=CONFIDENCE)
    tracker = Tracker()
    telemetry = SimulatedTelemetry()
    output = Output()

    try:
        for frame_num, timestamp, frame in video.frames():
            detections = detector.detect(frame)
            detections = tracker.update(detections)

            telem = telemetry.at(timestamp)
            h, w = frame.shape[:2]
            for d in detections:
                d.update(telem)
                d["object_lat"], d["object_lon"] = telemetry.object_position(
                    telem, d["bbox"], w, h)

            if not output.handle(frame, detections, frame_num, timestamp):
                break
    finally:
        output.close()

if __name__ == "__main__":
    main()