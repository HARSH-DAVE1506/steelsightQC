import threading, time
import cv2
import numpy as np
from .config import cfg, path


class Camera:
    """Background grabber. Always exposes the newest frame so latency never queues up."""
    def __init__(self):
        self.frame, self.stamp, self.kind = None, 0.0, "none"
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None

    def start(self):
        if not self.thread or not self.thread.is_alive():
            self.stop.clear()
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(3)

    def _open(self):
        c = cfg["camera"]
        src = c["source"]
        if src in ("auto", "picamera2"):
            try:
                from picamera2 import Picamera2
                cam = Picamera2()
                cam.configure(cam.create_video_configuration(
                    main={"size": (c["width"], c["height"]), "format": "RGB888"}))  # BGR order in numpy
                cam.start()
                return "picamera2", cam.capture_array, cam.close
            except Exception:
                pass
        if src in ("auto", "usb"):
            cap = cv2.VideoCapture(c["usb_index"])
            if cap.isOpened():
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, c["width"])
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, c["height"])
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                return "usb", lambda: (lambda ok, f: f if ok else None)(*cap.read()), cap.release
            cap.release()
        if src in ("auto", "folder"):
            files = sorted(p for p in path(c["folder"]).glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp"))
            if files:
                n = [0]

                def read():
                    f = cv2.imread(str(files[(n[0] // 40) % len(files)]))   # ~4 s per image
                    n[0] += 1
                    time.sleep(0.1)
                    return f
                return "folder replay", read, lambda: None
        return None

    def _loop(self):
        while not self.stop.is_set():
            dev = self._open()
            if not dev:
                self.kind, self.frame = "none", None
                self.stop.wait(3)
                continue
            self.kind, read, release = dev
            fails = 0
            while not self.stop.is_set() and fails < 20:
                try:
                    f = read()
                except Exception:
                    f = None
                if f is None:
                    fails += 1
                    time.sleep(0.1)
                    continue
                fails = 0
                with self.lock:
                    self.frame, self.stamp = f.copy(), time.time()
                time.sleep(0.03)
            release()
            self.frame = None

    def latest(self):
        with self.lock:
            if self.frame is None or time.time() - self.stamp > 2:
                return None
            return self.frame.copy()


class SettleTrigger:
    """Fires once when a new part has arrived and stopped moving."""
    def __init__(self):
        self.prev, self.ref, self.still = None, None, 0

    def update(self, bgr):
        g = cv2.GaussianBlur(cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), (160, 120)), (5, 5), 0).astype(np.int16)
        t = cfg["trigger"]
        moving = self.prev is not None and np.abs(g - self.prev).mean() > t["motion_threshold"]
        self.prev = g
        self.still = 0 if moving else self.still + 1
        if self.still != t["settle_frames"]:
            return False
        if self.ref is not None and np.abs(g - self.ref).mean() <= t["motion_threshold"]:
            return False                      # same scene as the part already judged
        self.ref = g
        return True


camera = Camera()
