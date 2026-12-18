def iou(a, b):
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0


class Tracker:
    def __init__(self, iou_threshold=0.1, max_missing=30):
        self.iou_threshold = iou_threshold
        self.max_missing = max_missing
        self.tracks = {}      # track_id -> {"bbox", "label", "missing"}
        self.next_id = 0

    def update(self, detections):
        unmatched = set(self.tracks.keys())

        for d in detections:
            best_id, best_score = None, self.iou_threshold
            for tid in unmatched:
                t = self.tracks[tid]
                if t["label"] != d["label"]:
                    continue
                score = iou(t["bbox"], d["bbox"])
                if score > best_score:
                    best_id, best_score = tid, score

            if best_id is None:
                best_id = self.next_id
                self.next_id += 1
                d["new"] = True
            else:
                unmatched.discard(best_id)
                d["new"] = False

            self.tracks[best_id] = {"bbox": d["bbox"], "label": d["label"], "missing": 0}
            d["track_id"] = best_id

        for tid in unmatched:
            self.tracks[tid]["missing"] += 1
            if self.tracks[tid]["missing"] > self.max_missing:
                del self.tracks[tid]

        return detections


if __name__ == "__main__":
    import cv2
    from video_input import VideoInput
    from detector import Detector

    video = VideoInput("video.mp4")
    detector = Detector()
    tracker = Tracker()

    for frame_num, timestamp, frame in video.frames():
        detections = tracker.update(detector.detect(frame))

        for d in detections:
            x1, y1, x2, y2 = d["bbox"]
            color = (0, 0, 255) if d["new"] else (0, 255, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, f'#{d["track_id"]} {d["label"]}',
                        (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
            if d["new"]:
                print(f"NEW object #{d['track_id']} ({d['label']}) at {timestamp:.2f}s")

        cv2.imshow("Tracker test", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cv2.destroyAllWindows()