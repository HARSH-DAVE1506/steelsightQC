"""YOLOv8n inference on the Arm CPU with ONNX Runtime. No PyTorch is loaded at inspection time."""
import ast, os, threading, time
import cv2
import numpy as np
from .config import cfg, path, CLASSES


def letterbox(img, size):
    h, w = img.shape[:2]
    r = min(size / h, size / w)
    nw, nh = round(w * r), round(h * r)
    dx, dy = (size - nw) // 2, (size - nh) // 2
    canvas = np.full((size, size, 3), 114, np.uint8)
    canvas[dy:dy + nh, dx:dx + nw] = cv2.resize(img, (nw, nh))
    return canvas, r, dx, dy


def decode(out, names, r, dx, dy, w, h, conf, iou):
    """out: (1, 4+nc, N) raw YOLOv8 detect head -> list of boxes in original pixels."""
    p = out[0].T
    scores = p[:, 4:]
    cls = scores.argmax(1)
    score = scores[np.arange(len(cls)), cls]
    keep = score >= conf
    if not keep.any():
        return []
    b, cls, score = p[keep, :4], cls[keep], score[keep]
    x1 = np.clip((b[:, 0] - b[:, 2] / 2 - dx) / r, 0, w)
    y1 = np.clip((b[:, 1] - b[:, 3] / 2 - dy) / r, 0, h)
    x2 = np.clip((b[:, 0] + b[:, 2] / 2 - dx) / r, 0, w)
    y2 = np.clip((b[:, 1] + b[:, 3] / 2 - dy) / r, 0, h)
    xywh = np.stack([x1, y1, x2 - x1, y2 - y1], 1)
    out_boxes = []
    for c in np.unique(cls):                       # class-wise NMS
        idx = np.where(cls == c)[0]
        sel = cv2.dnn.NMSBoxes(xywh[idx].tolist(), score[idx].tolist(), conf, iou)
        for i in np.array(sel).reshape(-1):
            j = idx[i]
            if xywh[j, 2] >= 1 and xywh[j, 3] >= 1:
                out_boxes.append({"cls": names[int(c)], "conf": round(float(score[j]), 3),
                                  "box": [round(float(v), 1) for v in (x1[j], y1[j], x2[j], y2[j])]})
    return sorted(out_boxes, key=lambda d: -d["conf"])


class Detector:
    def __init__(self):
        self.lock = threading.Lock()
        self.session = None
        self.mtime = None
        self.error = "No model installed. Copy a trained model to models/active.onnx"
        self.names = CLASSES
        self.size = cfg["detector"]["imgsz"]
        self.version = "none"

    def refresh(self):
        """Load, or hot-reload after night training promotes a new model."""
        f = path(cfg["detector"]["model"])
        if not f.exists():
            self.session, self.mtime = None, None
            return False
        m = f.stat().st_mtime
        if m == self.mtime:
            return self.session is not None
        self.mtime = m
        try:
            import onnxruntime as ort
            so = ort.SessionOptions()
            so.intra_op_num_threads = max(1, min(cfg["detector"]["threads"], os.cpu_count() or 1))   # oversubscribing is slower
            so.inter_op_num_threads = 1
            s = ort.InferenceSession(str(f), so, providers=["CPUExecutionProvider"])
            meta = s.get_modelmeta().custom_metadata_map
            names = ast.literal_eval(meta["names"]) if "names" in meta else dict(enumerate(CLASSES))
            shape = s.get_inputs()[0].shape
            self.size = shape[2] if isinstance(shape[2], int) else cfg["detector"]["imgsz"]
            nout = s.get_outputs()[0].shape
            if isinstance(nout[1], int) and nout[1] != 4 + len(names):
                raise ValueError(f"Model output {nout} is not a YOLOv8 head for {len(names)} classes")
            self.names, self.session, self.error = names, s, ""
            self.version = time.strftime("%Y%m%d-%H%M", time.localtime(m))
        except Exception as e:
            self.session, self.error = None, f"Model failed to load: {e}"
        return self.session is not None

    def detect(self, bgr):
        with self.lock:
            if not self.refresh():
                raise RuntimeError(self.error)
            t = time.perf_counter()
            img, r, dx, dy = letterbox(bgr, self.size)
            x = img[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0
            out = self.session.run(None, {self.session.get_inputs()[0].name: np.ascontiguousarray(x)})[0]
            h, w = bgr.shape[:2]
            c = cfg["detector"]
            dets = decode(out, self.names, r, dx, dy, w, h, c["conf"], c["iou"])
            return dets, (time.perf_counter() - t) * 1000


detector = Detector()
