from ultralytics import YOLO

class Detector:
    def __init__(self, model_path="waldo.pt", conf=0.4):
        self.model = YOLO(model_path)
        self.conf = conf

    def detect(self, frame):
        results = self.model(frame, conf=self.conf, verbose=False)[0]
        detections = []
        for box in results.boxes:
            detections.append({
                "label": results.names[int(box.cls)],
                "confidence": round(float(box.conf), 2),
                "bbox": [int(v) for v in box.xyxy[0]],
            })
        return detections


if __name__ == "__main__":
    import cv2
    from video_input import VideoInput

    video = VideoInput("video.mp4")
    detector = Detector()

    for frame_num, timestamp, frame in video.frames():
        detections = detector.detect(frame)
        print(f"frame {frame_num}: {detections}")

        for d in detections:
            x1, y1, x2, y2 = d["bbox"]
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(frame, f'{d["label"]} {d["confidence"]}',
                        (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX,
                        0.5, (0, 255, 0), 1)

        cv2.imshow("Detector test", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cv2.destroyAllWindows()