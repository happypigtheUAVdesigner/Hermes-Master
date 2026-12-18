import cv2

class VideoInput:
    def __init__(self, source=0):
        self.cap = cv2.VideoCapture(source)
        if not self.cap.isOpened():
            raise RuntimeError(f"Could not open video source: {source}")
        self.fps = self.cap.get(cv2.CAP_PROP_FPS) or 30
        self.frame_num = 0

    def frames(self):
        while True:
            ok, frame = self.cap.read()
            if not ok:
                break
            timestamp = self.frame_num / self.fps
            yield self.frame_num, timestamp, frame
            self.frame_num += 1
        self.cap.release()


if __name__ == "__main__":
    video = VideoInput("video.mp4")   # use VideoInput(0) for webcam
    for frame_num, timestamp, frame in video.frames():
        cv2.imshow("Test", frame)
        print(f"frame {frame_num}  t={timestamp:.2f}s")
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cv2.destroyAllWindows()

