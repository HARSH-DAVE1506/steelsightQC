"""Train the first model from the labelled database. Run on a GPU machine if you have one (much faster).
Usage: python scripts/train_baseline.py --epochs 100 --device 0"""
import argparse, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from qc import dataset, trainer
from qc.config import DATA, path

a = argparse.ArgumentParser()
a.add_argument("--weights", default="yolov8n.pt")
a.add_argument("--epochs", type=int, default=100)
a.add_argument("--imgsz", type=int, default=640)
a.add_argument("--batch", type=int, default=16)
a.add_argument("--device", default="cpu")
a = a.parse_args()

from ultralytics import YOLO
st = dataset.stats()
if not st["val"] or not st["train"]:
    sys.exit("Approve training and validation images first (scripts/import_neu.py imports approved data).")
vid, _ = dataset.create_version("Baseline")
data = dataset.VER / f"v{vid}" / "data.yaml"
m = YOLO(a.weights)
m.train(data=str(data), epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, device=a.device,
        project=str(DATA / "runs" / "baseline"), name="train", exist_ok=True)
best = Path(m.trainer.best)
metrics = YOLO(str(best)).val(data=str(data), imgsz=a.imgsz, device=a.device)
onnx = YOLO(str(best)).export(format="onnx", imgsz=a.imgsz, opset=12, simplify=False)
path("models").mkdir(exist_ok=True)
trainer.install(onnx, best)
shutil.copy(best, path("models/base.pt"))
print(f"Installed models/active.onnx and active.pt. mAP50={metrics.box.map50:.3f} mAP50-95={metrics.box.map:.3f} "
      f"on {st['val']} validation images (dataset v{vid}). Next: scripts/evaluate.py, then scripts/build_report.py")
