"""Night-time fine-tuning. Runs as a separate low-priority process: python -m qc.trainer <run_id>
A candidate model replaces the live one only if it is at least as good on the same validation set."""
import json, os, shutil, sys, time, traceback
from . import db, dataset
from .config import cfg, DATA, CLASSES, path
from .system import temp_c


def gate(new, old, max_drop, first_min=0.3):
    """Return (promote, reason)."""
    if old is None:
        ok = new["map50"] >= first_min
        return ok, f"First model, mAP50 {new['map50']:.3f} (minimum {first_min})."
    if new["map50"] < old["map50"]:
        return False, f"mAP50 fell from {old['map50']:.3f} to {new['map50']:.3f}."
    for c, r in old["recall"].items():
        if r - new["recall"].get(c, 0) > max_drop:
            return False, f"Recall for {c} fell from {r:.2f} to {new['recall'].get(c, 0):.2f}."
    return True, f"mAP50 {old['map50']:.3f} -> {new['map50']:.3f}, no class lost recall beyond limit."


def evaluate(YOLO, weights, data, imgsz, project, name):
    m = YOLO(str(weights)).val(data=str(data), imgsz=imgsz, batch=1, device="cpu", workers=0,
                               plots=False, project=str(project), name=name, exist_ok=True)
    recall = {CLASSES[int(c)]: float(m.box.r[i]) for i, c in enumerate(m.box.ap_class_index)}
    return {"map50": float(m.box.map50), "map5095": float(m.box.map), "recall": recall}


def end(run_id, status, msg, **kw):
    cols = {"ended": db.now(), "status": status, "message": msg, **kw}
    db.run(f"UPDATE runs SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), run_id))


def main(run_id):
    t = cfg["training"]
    work = DATA / "runs" / f"run{run_id}"
    try:
        os.environ.setdefault("YOLO_OFFLINE", "True")
        os.nice(10)
        import torch
        from ultralytics import YOLO
        torch.set_num_threads(max(1, (os.cpu_count() or 4) - 1))
        base = path(t["base_weights"])
        current = path("models/active.pt")
        if path("models/active.onnx").exists() and not current.exists():
            return end(run_id, "failed", "models/active.pt is missing, so the live model cannot be compared. Copy it in.")
        start = current if current.exists() else base
        if not start.exists():
            return end(run_id, "failed", f"No starting weights at {base}")
        st_ = dataset.stats()
        n, nval = st_["approved"], st_["val"]
        if nval < 5 or st_["train"] < 10:
            return end(run_id, "failed", f"Need at least 10 approved train and 5 approved val images (have {st_['train']}/{nval}).")
        vid, _ = dataset.create_version(f"Training run {run_id}")
        data = dataset.VER / f"v{vid}" / "data.yaml"
        db.run("UPDATE runs SET images=?, version=? WHERE id=?", (n, vid, run_id))

        def cool(trainer):                      # thermal guard between batches
            while (temp_c() or 0) >= t["max_temp_c"]:
                time.sleep(20)

        model = YOLO(str(start))
        model.add_callback("on_train_batch_start", cool)
        args = dict(data=str(data), epochs=t["epochs"], imgsz=t["imgsz"], batch=t["batch"], device="cpu",
                    workers=0, freeze=t["freeze"], patience=10, cache=False, plots=False,
                    optimizer="AdamW", lr0=0.0005, warmup_epochs=1, project=str(work), name="train", exist_ok=True)
        hours, t0 = float(os.environ.get("STEELSIGHT_HOURS", "0")), time.time()
        if hours > 0:                           # stop early enough to validate and export before the shift
            def budget(trainer):
                if time.time() - t0 >= hours * 3600:
                    trainer.stop = True
            model.add_callback("on_fit_epoch_end", budget)
        model.train(**args)
        best = work / "train" / "weights" / "best.pt"
        new = evaluate(YOLO, best, data, t["imgsz"], work, "val_new")
        old = evaluate(YOLO, current, data, t["imgsz"], work, "val_old") if current.exists() else None
        ok, reason = gate(new, old, t["max_recall_drop"], t["first_model_min_map50"])
        if st_["test"]:                          # report only: the test split never drives a decision
            held = YOLO(str(best)).val(data=str(data), split="test", imgsz=t["imgsz"], batch=1, device="cpu",
                                       workers=0, plots=False, project=str(work), name="test", exist_ok=True)
            reason += f" Held-out test mAP50: {held.box.map50:.3f} ({st_['test']} images)."
        onnx = YOLO(str(best)).export(format="onnx", imgsz=t["imgsz"], opset=12, simplify=False, dynamic=False)
        models = path("models")
        archive = models / "archive"
        archive.mkdir(parents=True, exist_ok=True)
        shutil.copy(onnx, archive / f"run{run_id}.onnx")
        shutil.copy(best, archive / f"run{run_id}.pt")
        if ok:
            install(onnx, best)
        end(run_id, "promoted" if ok else "rejected", reason, metrics=json.dumps(new),
            baseline=json.dumps(old) if old else None, model=f"run{run_id}")
    except Exception as e:
        traceback.print_exc()
        end(run_id, "failed", str(e)[:400])


def install(onnx, pt):
    """Atomic swap, keeping the previous model for one-click rollback."""
    for src, name in ((onnx, "active.onnx"), (pt, "active.pt")):
        dst = path("models") / name
        if dst.exists():
            shutil.copy(dst, dst.with_name("previous" + dst.suffix))
        tmp = dst.with_suffix(".new")
        shutil.copy(src, tmp)
        tmp.replace(dst)
        os.utime(dst)


def rollback():
    m = path("models")
    if not (m / "previous.onnx").exists():
        raise ValueError("No previous model to roll back to")
    for ext in (".onnx", ".pt"):
        prev = m / f"previous{ext}"
        if prev.exists():
            shutil.copy(prev, m / f"active{ext}")
            os.utime(m / f"active{ext}")


if __name__ == "__main__":
    main(int(sys.argv[1]))
