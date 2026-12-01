import json, threading, time, uuid
import cv2
from . import db, dataset
from .camera import camera, SettleTrigger
from .config import cfg, DATA
from .detector import detector
from .decision import judge, ACTIONS


class Engine:
    def __init__(self):
        self.auto, self.batch = False, time.strftime("B-%Y%m%d")
        self.last, self.seq, self.error = None, 0, ""
        self.lock = threading.Lock()
        self.trigger = SettleTrigger()

    def set_auto(self, on):
        if on and not self.auto:
            self.trigger = SettleTrigger()
        self.auto = on

    def loop(self, stop):
        while not stop.wait(0.15):
            if not self.auto:
                continue
            f = camera.latest()
            if f is not None and self.trigger.update(f):
                try:
                    self.inspect(f)
                except Exception as e:
                    self.error, self.auto = str(e), False

    def inspect(self, frame):
        with self.lock:
            dets, ms = detector.detect(frame)
            h, w = frame.shape[:2]
            res = judge(dets, w, h)
            name = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}.jpg"
            cv2.imwrite(str(DATA / "inspections" / name), frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
            iid = db.run(
                "INSERT INTO inspections(ts,station,operator,batch,verdict,final,severity,latency_ms,model,image,defects)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                (db.now(), cfg["line"]["station"], cfg["line"]["operator"], self.batch, res["verdict"],
                 None if res["verdict"] == "REVIEW" else res["verdict"], res["severity"], ms,
                 detector.version, name, json.dumps(res["defects"])))
            if res["verdict"] == "REVIEW":    # active learning: uncertain parts go to the labelling queue
                self._queue(name, res["defects"], "uncertain", iid)
            self.last = dict(res, id=iid, image=name, latency_ms=round(ms, 1), width=w, height=h)
            self.seq += 1
            self.error = ""
            return self.last

    def _queue(self, name, defects, source, iid):
        f = DATA / "inspections" / name
        if f.exists():
            boxes = [{"cls": d["cls"], "box": d["box"]} for d in defects]
            dataset.add_image(f.read_bytes(), source, boxes, inspection=iid)

    def decide(self, iid, final, note):
        row = db.one("SELECT * FROM inspections WHERE id=?", (iid,))
        if not row or final not in ("PASS", "REWORK", "REJECT"):
            raise ValueError("Unknown inspection or decision")
        db.run("UPDATE inspections SET final=?, note=?, reviewed_at=? WHERE id=?", (final, note[:500], db.now(), iid))
        if row["verdict"] != "REVIEW" and final != row["verdict"]:      # operator disagreed
            self._queue(row["image"], row["defects"], "override", iid)
        if self.last and self.last["id"] == iid:
            self.last.update(final=final, action=ACTIONS[final])
            self.seq += 1

    def stats(self):
        start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
        c = {r["v"]: r["n"] for r in db.rows(
            "SELECT COALESCE(final,'REVIEW') v, COUNT(*) n FROM inspections WHERE ts>=? GROUP BY v", (start,))}
        total = sum(c.values())
        decided = total - c.get("REVIEW", 0)
        recent = [r["v"] for r in db.rows(
            "SELECT COALESCE(final,'REVIEW') v FROM inspections ORDER BY id DESC LIMIT 20")]
        q, alerts = cfg["quality"], []
        n = q["consecutive_reject_alert"]
        if len(recent) >= n and all(v == "REJECT" for v in recent[:n]):
            alerts.append(f"{n} rejects in a row. Stop and check the upstream process.")
        if len(recent) >= 20 and recent.count("REJECT") / 20 > q["reject_rate_alert"]:
            alerts.append(f"Reject rate {recent.count('REJECT') * 5}% over the last 20 parts.")
        return {"total": total, "counts": c, "yield": round(100 * c.get("PASS", 0) / decided, 1) if decided else None,
                "pending": db.one("SELECT COUNT(*) n FROM inspections WHERE final IS NULL")["n"], "alerts": alerts}


engine = Engine()
