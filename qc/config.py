import os, threading
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("STEELSIGHT_DATA", ROOT / "data"))
CFG_PATH = Path(os.environ.get("STEELSIGHT_CONFIG", ROOT / "config.yaml"))
_lock = threading.Lock()
cfg = yaml.safe_load(CFG_PATH.read_text())
CLASSES = list(cfg["classes"])


def path(p):
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def update(section, values):
    """Persist a few operator-editable settings."""
    with _lock:
        cfg[section].update(values)
        tmp = CFG_PATH.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(cfg, sort_keys=False))
        tmp.replace(CFG_PATH)


for d in ("inspections", "dataset/images", "versions", "replay", "runs"):
    (DATA / d).mkdir(parents=True, exist_ok=True)
