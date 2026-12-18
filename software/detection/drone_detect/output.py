import cv2
import csv
import json
import os

FIELDS = ["track_id", "label", "confidence", "frame", "timestamp",
          "x1", "y1", "x2", "y2",
          "drone_lat", "drone_lon", "altitude", "heading",
          "object_lat", "object_lon", "image_path"]

class Output:
    def __init__(self, folder="results", show=True):
        self.folder = folder
        self.show_window = show
        self.evidence_dir = os.path.join(folder, "evidence")
        os.makedirs(self.evidence_dir, exist_ok=True)

        self.json_path = os.path.join(folder, "sightings.json")
        self.sightings = []

        self.csv_file = open(os.path.join(folder, "sightings.csv"), "w", newline="")
        self.writer = csv.DictWriter(self.csv_file, fieldnames=FIELDS)
        self.writer.writeheader()

    def handle(self, frame, detections, frame_num, timestamp):
        clean = frame.copy()
        for d in detections:
            if d.get("new"):
                self.save_sighting(clean, d, frame_num, timestamp)
        if self.show_window:
            return self.draw(frame, detections)
        return True

    def save_sighting(self, frame, d, frame_num, timestamp):
        x1, y1, x2, y2 = d["bbox"]
        image_path = os.path.join(self.evidence_dir,
                                  f'track{d["track_id"]}_frame{frame_num}.jpg')
        evidence = frame.copy()
        cv2.rectangle(evidence, (x1, y1), (x2, y2), (0, 0, 255), 2)
        cv2.imwrite(image_path, evidence)

        record = {
            "track_id": d["track_id"], "label": d["label"],
            "confidence": d["confidence"], "frame": frame_num,
            "timestamp": round(timestamp, 2),
            "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            "drone_lat": d.get("drone_lat"), "drone_lon": d.get("drone_lon"),
            "altitude": d.get("altitude"), "heading": d.get("heading"),
            "object_lat": d.get("object_lat"), "object_lon": d.get("object_lon"),
            "image_path": image_path,
        }
        self.sightings.append(record)
        self.writer.writerow(record)
        print(f'Sighting: #{d["track_id"]} {d["label"]} ({d["confidence"]}) '
              f'at {timestamp:.2f}s -> {record["object_lat"]}, {record["object_lon"]}')

    def draw(self, frame, detections):
        for d in detections:
            x1, y1, x2, y2 = d["bbox"]
            color = (0, 0, 255) if d.get("new") else (0, 255, 0)
            cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
            cv2.putText(frame, f'#{d["track_id"]} {d["label"]} {d["confidence"]}',
                        (x1, y1 - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
        cv2.imshow("Drone Detection", frame)
        return cv2.waitKey(1) & 0xFF != ord("q")

    def close(self):
        self.csv_file.close()
        with open(self.json_path, "w") as f:
            json.dump(self.sightings, f, indent=2)
        cv2.destroyAllWindows()
        print(f"Saved {len(self.sightings)} sightings to {self.folder}/")