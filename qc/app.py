import threading, time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit
import cv2
from fastapi import FastAPI, HTTPException, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from . import advisor, config, dataset, db, reports, system, trainer
from .camera import camera
from .config import cfg, DATA, ROOT
from .detector import detector
from .engine import engine
from .scheduler import scheduler, DAYS

stop = threading.Event()


@asynccontextmanager
async def lifespan(_):
    stop.clear()
    detector.refresh()
    camera.start()
    for fn in (engine.loop, scheduler.loop):
        threading.Thread(target=fn, args=(stop,), daemon=True).start()
    yield
    stop.set()
    scheduler.cancel("Application shut down")
    camera.close()


app = FastAPI(title="SteelSight QC", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def same_origin(req, call_next):
    origin = req.headers.get("origin")
    if req.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc != req.headers.get("host"):
        return JSONResponse({"detail": "Cross-origin request blocked"}, 403)
    return await call_next(req)


@app.exception_handler(ValueError)
@app.exception_handler(RuntimeError)
async def bad(_, e):
    return JSONResponse({"detail": str(e)}, 400)


class Decision(BaseModel):
    final: str
    note: str = ""


class Labels(BaseModel):
    boxes: list = []
    status: str = "labeled"


class Mode(BaseModel):
    auto: bool | None = None
    batch: str | None = None
    operator: str | None = None


class Ask(BaseModel):
    question: str


class Schedule(BaseModel):
    enabled: bool
    days: list[str]
    start: str
    end: str
    epochs: int
    min_new_images: int


@app.get("/api/state")
def state():
    detector.refresh()
    return {"station": cfg["line"]["station"], "operator": cfg["line"]["operator"], "batch": engine.batch,
            "auto": engine.auto, "seq": engine.seq, "last": engine.last, "error": engine.error,
            "camera": camera.kind if camera.latest() is not None else "none",
            "model": {"ready": detector.session is not None, "version": detector.version, "error": detector.error,
                      "size": detector.size},
            "classes": {k: v["color"] for k, v in cfg["classes"].items()},
            "stats": engine.stats(), "training": scheduler.running()}


@app.post("/api/mode")
def mode(m: Mode):
    if m.batch is not None:
        engine.batch = m.batch.strip()[:60] or engine.batch
    if m.operator:
        config.update("line", {"operator": m.operator.strip()[:60]})
    if m.auto is not None:
        if m.auto and scheduler.running():
            raise ValueError("Training is running. Cancel it before starting inspection.")
        if m.auto and not detector.refresh():
            raise ValueError(detector.error)
        engine.set_auto(m.auto)
    return {"ok": True}


@app.get("/api/stream")
def stream():
    def gen():
        while not stop.is_set():
            f = camera.latest()
            if f is None:
                time.sleep(0.5)
                continue
            if f.shape[1] > 960:
                f = cv2.resize(f, (960, int(f.shape[0] * 960 / f.shape[1])))
            jpg = cv2.imencode(".jpg", f, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
            yield b"--f\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n"
            time.sleep(0.1)                            # 10 fps preview keeps CPU for inference
    return StreamingResponse(gen(), media_type="multipart/x-mixed-replace; boundary=f")


def frame_or_fail():
    f = camera.latest()
    if f is None:
        raise ValueError("No camera frame. Check the camera, or upload an image.")
    return f


@app.post("/api/inspect")
def inspect():
    if scheduler.running():
        raise ValueError("Training is running. Cancel it before inspecting.")
    return engine.inspect(frame_or_fail())


@app.post("/api/inspect/upload")
async def inspect_upload(file: UploadFile = File(...)):
    import numpy as np
    from starlette.concurrency import run_in_threadpool
    if scheduler.running():
        raise ValueError("Training is running. Cancel it before inspecting.")
    img = cv2.imdecode(np.frombuffer(await file.read(20_000_000), np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Not a readable image")
    return await run_in_threadpool(engine.inspect, img)


@app.post("/api/inspections/{iid}/decision")
def decide(iid: int, d: Decision):
    engine.decide(iid, d.final, d.note)
    return {"ok": True}


@app.get("/api/inspections")
def history(limit: int = 12, pending: bool = False):
    where = "WHERE final IS NULL" if pending else ""
    return db.rows(f"SELECT * FROM inspections {where} ORDER BY id DESC LIMIT ?", (min(limit, 200),))


@app.get("/api/inspections/{iid}")
def inspection(iid: int):
    r = db.one("SELECT * FROM inspections WHERE id=?", (iid,))
    if not r:
        raise HTTPException(404)
    img = cv2.imread(str(DATA / "inspections" / r["image"]))
    if img is not None:
        r["height"], r["width"] = img.shape[:2]
    return r


@app.post("/api/inspections/{iid}/advise")
def advise_part(iid: int):
    r = inspection(iid)
    if not r["defects"]:
        raise ValueError("No defects on this part")
    names = sorted({d["cls"] for d in r["defects"]})
    fx = f"System decision: {r['verdict']}. " + "; ".join(
        f"{d['cls']} severity {d['severity']} area {d['area_pct']}% confidence {d['conf']}" for d in r["defects"][:5])
    return advisor.ask("In under 120 words give: probable cause, immediate operator action, and machine check.", fx,
                       " ".join(names) + " cause action rejection maintenance")


# ---- dataset ----
@app.get("/api/dataset")
def ds():
    items = db.rows("SELECT id,file,status,split,source,blur,width,height,boxes,added,reviewer,review_note,parent_id,"
                    "inspection_id FROM images ORDER BY id DESC LIMIT 5000")
    return {"items": items, "stats": dataset.stats(), "split_ratio": cfg["dataset"]["split"]}


@app.post("/api/dataset/upload")
async def ds_upload(files: list[UploadFile] = File(...)):
    added = dup = bad_ = 0
    for f in files:
        try:
            _, new = dataset.add_image(await f.read(20_000_000))
            added, dup = added + new, dup + (not new)
        except ValueError:
            bad_ += 1
    return {"added": added, "duplicates": dup, "unreadable": bad_}


@app.post("/api/dataset/capture")
def ds_capture():
    iid, new = dataset.add_image(cv2.imencode(".png", frame_or_fail())[1].tobytes(), "camera")
    return {"id": iid, "new": new}


class History(BaseModel):
    ids: list[int]
    with_predictions: bool = True


@app.post("/api/dataset/from-history")
def ds_history(h: History):
    added, skipped = dataset.from_history(h.ids[:500], h.with_predictions)
    return {"added": added, "skipped": skipped}


class Review(BaseModel):
    ids: list[int]
    approve: bool
    note: str = ""


@app.post("/api/dataset/review")
def ds_review(r: Review):
    return {"done": dataset.review(r.ids[:2000], r.approve, cfg["line"]["operator"], r.note)}


class Rect(BaseModel):
    rect: list[float]


@app.post("/api/dataset/{iid}/crop")
def ds_crop(iid: int, r: Rect):
    if len(r.rect) != 4:
        raise ValueError("Crop needs four coordinates")
    new, created = dataset.crop(iid, r.rect)
    return {"id": new, "new": created}


class Split(BaseModel):
    split: str


@app.post("/api/dataset/{iid}/split")
def ds_split(iid: int, s: Split):
    dataset.set_split(iid, s.split)
    return {"ok": True}


class Version(BaseModel):
    note: str = ""


@app.get("/api/versions")
def ver_list():
    return dataset.versions()


@app.post("/api/versions")
def ver_create(v: Version):
    vid, counts = dataset.create_version(v.note)
    return {"id": vid, "counts": counts}


@app.get("/api/versions/{vid}/export.zip")
def ver_export(vid: int):
    f = dataset.export_zip(vid)
    return FileResponse(f, filename=f.name)


@app.put("/api/dataset/{iid}")
def ds_save(iid: int, body: Labels):
    dataset.save(iid, body.boxes, body.status)
    return {"ok": True}


@app.delete("/api/dataset/{iid}")
def ds_delete(iid: int):
    dataset.delete(iid)
    return {"ok": True}


@app.post("/api/dataset/{iid}/prelabel")
def prelabel(iid: int):
    r = dataset.get(iid)
    dets, _ = detector.detect(cv2.imread(str(dataset.IMG / r["file"])))
    return {"boxes": [{"cls": d["cls"], "box": d["box"], "conf": d["conf"]} for d in dets]}


# ---- training ----
@app.get("/api/training")
def training():
    log = ""
    if scheduler.run_id:
        f = DATA / "runs" / f"run{scheduler.run_id}.log"
        if f.exists():
            log = f.read_bytes()[-4000:].decode(errors="replace")
    return {"config": cfg["training"], "running": scheduler.running(), "log": log, "dataset": dataset.stats(),
            "runs": db.rows("SELECT * FROM runs ORDER BY id DESC LIMIT 20")}


@app.post("/api/training/start")
def train_start():
    return {"run": scheduler.start()}


@app.post("/api/training/cancel")
def train_cancel():
    scheduler.cancel()
    return {"ok": True}


@app.post("/api/training/rollback")
def rollback():
    trainer.rollback()
    return {"ok": True}


@app.post("/api/training/schedule")
def schedule(s: Schedule):
    import re
    if not all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) for t in (s.start, s.end)) or not set(s.days) <= set(DAYS):
        raise ValueError("Invalid day or time")
    if not (1 <= s.epochs <= 500 and 1 <= s.min_new_images <= 10000):
        raise ValueError("Epochs or image count out of range")
    config.update("training", s.model_dump())
    return {"ok": True}


# ---- reports and advisor ----
@app.get("/api/reports")
def report(days: int = 7):
    return reports.summary(max(1, min(days, 365)))


@app.post("/api/reports/explain")
def explain(days: int = 7):
    s = reports.summary(days)
    if not s["pareto"]:
        raise ValueError("No defects in this period")
    q = " ".join(c for c, _ in s["pareto"][:2]) + " probable cause maintenance action"
    return advisor.ask("Write a shift quality summary in under 150 words: the pattern, probable causes, next checks.",
                       reports.facts(s), q)


@app.get("/api/reports.csv")
def report_csv(days: int = 7):
    return PlainTextResponse(reports.to_csv(days), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=inspections.csv"})


@app.get("/api/advisor")
def advisor_status():
    docs = [{"file": f.name, "title": f.read_text(errors="ignore").split("\n")[0].lstrip("# "), "text": f.read_text(errors="ignore")}
            for f in sorted(advisor.KB.glob("*.md"))]
    return {**advisor.status(), "docs": docs}


@app.post("/api/advisor/ask")
def advisor_ask(a: Ask):
    if not a.question.strip():
        raise ValueError("Type a question")
    return advisor.ask(a.question[:600])


@app.post("/api/advisor/upload")
async def kb_upload(file: UploadFile = File(...)):
    import re
    stem, _, ext = (file.filename or "").rpartition(".")
    if ext.lower() not in ("md", "txt"):
        raise ValueError("Upload .md or .txt documents")
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", stem)[:60] or "document"
    (advisor.KB / f"{name}.md").write_bytes(await file.read(1_000_000))
    return {"ok": True}


@app.get("/api/system")
def sysinfo():
    return {**system.health(), "camera": camera.kind, "model": detector.version, "llama": advisor.status(),
            "detector_threads": cfg["detector"]["threads"], "px_per_mm": cfg["calibration"]["px_per_mm"]}


app.mount("/media/inspections", StaticFiles(directory=DATA / "inspections"))
app.mount("/media/dataset", StaticFiles(directory=dataset.IMG))
app.mount("/", StaticFiles(directory=ROOT / "web", html=True))
