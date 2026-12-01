"""Evaluate the live model on a frozen dataset version and save per-class accuracy for the report.
Usage: python scripts/evaluate.py [--version N] [--source "NEU-DET"] [--machine "Colab T4"]"""
import argparse, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from qc import dataset
from qc.config import CLASSES, cfg

a = argparse.ArgumentParser()
a.add_argument("--version", type=int)
a.add_argument("--source", default="NEU-DET", help="describe the data honestly; shown in the report")
a.add_argument("--machine", default="", help="where the model was trained")
a.add_argument("--weights", default="models/active.pt")
a.add_argument("--imgsz", type=int, default=cfg["detector"]["imgsz"])
a.add_argument("--out", default="docs/results/accuracy.json")
a = a.parse_args()

from ultralytics import YOLO
v = a.version or (dataset.versions() or [{"id": None}])[0]["id"]
if not v:
    sys.exit("No dataset version. Create one in Labelling > Versions and export.")
root = dataset.VER / f"v{v}"
out = {"source": a.source, "machine": a.machine, "version": v, "imgsz": a.imgsz, "date": time.strftime("%Y-%m-%d"),
       "counts": {s: len(list((root / "images" / s).glob("*.[jp][pn]g"))) for s in ("train", "val", "test")}, "splits": {}}
for split in ("val", "test"):
    if not out["counts"][split]:
        continue
    m = YOLO(str(ROOT / a.weights)).val(data=str(root / "data.yaml"), split=split, imgsz=a.imgsz, batch=1,
                                        device="cpu", workers=0, plots=False, project=str(ROOT / "data/runs"),
                                        name=f"eval_{split}", exist_ok=True)
    b = m.box
    out["splits"][split] = {
        "map50": float(b.map50), "map5095": float(b.map), "precision": float(b.mp), "recall": float(b.mr),
        "per_class": {CLASSES[int(c)]: {"precision": float(b.p[i]), "recall": float(b.r[i]), "ap50": float(b.ap50[i])}
                      for i, c in enumerate(b.ap_class_index)}}
(ROOT / a.out).write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
