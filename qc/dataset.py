"""Labelling data: import, review workflow, non-destructive crop, fixed splits and immutable versions.
Workflow: unlabeled -> labeled (awaiting review) -> approved | changes.  Only approved images are trained on."""
import hashlib, json, os, shutil, zipfile
import cv2
import numpy as np
import yaml
from . import db
from .config import cfg, DATA, CLASSES

IMG = DATA / "dataset" / "images"
VER = DATA / "versions"
SPLITS = ("train", "val", "test")
EDITABLE = ("unlabeled", "labeled", "skipped")


def split_for(sha):
    """Deterministic from content, so an image never drifts between splits."""
    s = cfg["dataset"]["split"]
    n = int(sha[:8], 16) % 100
    return "train" if n < s["train"] else "val" if n < s["train"] + s["val"] else "test"


def clean(boxes, w, h):
    out = []
    for b in boxes:
        if b.get("cls") not in CLASSES:
            continue
        x1, y1, x2, y2 = map(float, b["box"])
        x1, x2 = sorted((min(max(x1, 0), w), min(max(x2, 0), w)))
        y1, y2 = sorted((min(max(y1, 0), h), min(max(y2, 0), h)))
        if x2 - x1 >= 2 and y2 - y1 >= 2:
            out.append({"cls": b["cls"], "box": [round(v, 1) for v in (x1, y1, x2, y2)]})
    return out


def add_image(raw, source="upload", boxes=None, status="unlabeled", split=None, parent=None, inspection=None):
    sha = hashlib.sha256(raw).hexdigest()
    old = db.one("SELECT id FROM images WHERE sha=?", (sha,))
    if old:
        return old["id"], False
    img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Not a readable image")
    name = sha[:20] + ".png" if raw[:4] == b"\x89PNG" else sha[:20] + ".jpg"
    (IMG / name).write_bytes(raw) if raw[:4] == b"\x89PNG" or raw[:2] == b"\xff\xd8" else \
        cv2.imwrite(str(IMG / name), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    h, w = img.shape[:2]
    blur = float(cv2.Laplacian(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
    now = db.now()
    iid = db.run(
        "INSERT INTO images(file,sha,width,height,split,source,boxes,blur,added,status,labeled,reviewed,reviewer,parent_id,inspection_id)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (name, sha, w, h, split or split_for(sha), source, json.dumps(clean(boxes or [], w, h)), round(blur, 1), now,
         status, now if status in ("labeled", "approved") else None, now if status == "approved" else None,
         "dataset import" if status == "approved" else None, parent, inspection))
    return iid, True


def get(iid):
    r = db.one("SELECT * FROM images WHERE id=?", (iid,))
    if not r:
        raise ValueError("Unknown image")
    return r


def save(iid, boxes, status):
    """Saving edits always removes an earlier approval."""
    r = get(iid)
    if status not in EDITABLE:
        raise ValueError("Unknown status")
    db.run("UPDATE images SET boxes=?, status=?, labeled=?, reviewed=NULL, reviewer=NULL, review_note='' WHERE id=?",
           (json.dumps(clean(boxes, r["width"], r["height"])), status, db.now() if status == "labeled" else None, iid))


def review(iids, approve, reviewer, note=""):
    done = 0
    for iid in iids:
        r = get(iid)
        if r["status"] not in ("labeled", "approved", "changes"):
            continue                       # nothing to review until labels are saved
        db.run("UPDATE images SET status=?, reviewed=?, reviewer=?, review_note=? WHERE id=?",
               ("approved" if approve else "changes", db.now(), reviewer[:60], note[:300], iid))
        done += 1
    return done


def set_split(iid, split):
    if split not in SPLITS:
        raise ValueError("Split must be train, val or test")
    r = get(iid)
    family = r["parent_id"] or r["id"]   # crops stay with their source to prevent leakage
    db.run("UPDATE images SET split=? WHERE id=? OR parent_id=?", (split, family, family))


def crop(iid, rect):
    """Create a new image from a region. The original is untouched. Boxes under 30% visible are dropped."""
    r = get(iid)
    img = cv2.imread(str(IMG / r["file"]))
    x1, y1, x2, y2 = (int(round(v)) for v in rect)
    x1, y1 = max(x1, 0), max(y1, 0)
    x2, y2 = min(x2, r["width"]), min(y2, r["height"])
    if x2 - x1 < 32 or y2 - y1 < 32:
        raise ValueError("Crop must be at least 32 × 32 pixels")
    boxes = []
    for b in r["boxes"] or []:
        a, c, d, e = b["box"]
        ia, ic, idd, ie = max(a, x1), max(c, y1), min(d, x2), min(e, y2)
        if idd > ia and ie > ic and (idd - ia) * (ie - ic) >= 0.3 * (d - a) * (e - c):
            boxes.append({"cls": b["cls"], "box": [ia - x1, ic - y1, idd - x1, ie - y1]})
    raw = cv2.imencode(".png", img[y1:y2, x1:x2])[1].tobytes()
    new, created = add_image(raw, "crop", boxes, "unlabeled", split=r["split"], parent=r["parent_id"] or r["id"])
    return new, created


def from_history(ids, with_predictions=True):
    added = skipped = 0
    for i in ids:
        r = db.one("SELECT image,defects FROM inspections WHERE id=?", (i,))
        f = DATA / "inspections" / r["image"] if r else None
        if not f or not f.exists():
            skipped += 1
            continue
        boxes = r["defects"] if with_predictions else []
        _, new = add_image(f.read_bytes(), "history", boxes, inspection=i)   # predictions are unverified
        added, skipped = added + new, skipped + (not new)
    return added, skipped


def delete(iid):
    r = db.one("SELECT file FROM images WHERE id=?", (iid,))
    if r:
        (IMG / r["file"]).unlink(missing_ok=True)       # version snapshots keep their own link
        db.run("DELETE FROM images WHERE id=?", (iid,))


def stats():
    all_ = db.rows("SELECT status,split,boxes,reviewed FROM images")
    ok = [r for r in all_ if r["status"] == "approved"]
    per = {c: {s: 0 for s in SPLITS} for c in CLASSES}
    for r in ok:
        for b in r["boxes"] or []:
            if b["cls"] in per:
                per[b["cls"]][r["split"]] += 1
    last = db.one("SELECT MAX(started) t FROM runs WHERE status IN ('promoted','rejected')")["t"] or 0
    count = lambda s: sum(r["status"] == s for r in all_)
    return {"total": len(all_), "unlabeled": count("unlabeled"), "labeled": count("labeled"), "approved": len(ok),
            "changes": count("changes"), "skipped": count("skipped"),
            **{s: sum(r["split"] == s for r in ok) for s in SPLITS},
            "good_parts": sum(not r["boxes"] for r in ok),
            "new_since_training": sum((r["reviewed"] or 0) > last for r in ok), "per_class": per}


def yolo_lines(r):
    w, h = r["width"], r["height"]
    return "".join(
        f"{CLASSES.index(b['cls'])} {(b['box'][0] + b['box'][2]) / 2 / w:.6f} {(b['box'][1] + b['box'][3]) / 2 / h:.6f} "
        f"{(b['box'][2] - b['box'][0]) / w:.6f} {(b['box'][3] - b['box'][1]) / h:.6f}\n" for b in r["boxes"] or [])


def create_version(note=""):
    """Freeze all approved images and labels. Later edits or deletions do not change a version."""
    data = db.rows("SELECT * FROM images WHERE status='approved' ORDER BY id")
    if not data:
        raise ValueError("Approve at least one image before creating a version")
    counts = {s: sum(r["split"] == s for r in data) for s in SPLITS}
    vid = db.run("INSERT INTO versions(created,note,counts) VALUES(?,?,?)", (db.now(), note[:200], json.dumps(counts)))
    root = VER / f"v{vid}"
    shutil.rmtree(root, ignore_errors=True)
    for s in SPLITS:
        (root / "images" / s).mkdir(parents=True)
        (root / "labels" / s).mkdir(parents=True)
    manifest = []
    for r in data:
        src, dst = IMG / r["file"], root / "images" / r["split"] / r["file"]
        try:
            os.link(src, dst)                           # no extra disk use
        except OSError:
            shutil.copy(src, dst)
        (root / "labels" / r["split"] / (os.path.splitext(r["file"])[0] + ".txt")).write_text(yolo_lines(r))
        manifest.append({k: r[k] for k in ("file", "sha", "split", "source", "reviewer", "boxes")})
    (root / "manifest.json").write_text(json.dumps({"version": vid, "classes": CLASSES, "images": manifest}, indent=1))
    write_yaml(root, root / "data.yaml", absolute=True)
    return vid, counts


def write_yaml(root, out, absolute):
    d = {"train": "images/train", "val": "images/val", "names": dict(enumerate(CLASSES))}
    if any((root / "images" / "test").iterdir()):
        d["test"] = "images/test"
    if absolute:
        d = {"path": str(root.resolve()), **d}
    out.write_text(yaml.safe_dump(d, sort_keys=False))


def versions():
    return db.rows("SELECT * FROM versions ORDER BY id DESC")


def export_zip(vid):
    root = VER / f"v{int(vid)}"
    if not (root / "manifest.json").exists():
        raise ValueError("Unknown version")
    out = DATA / "runs" / f"steelsight-dataset-v{int(vid)}.zip"
    portable = DATA / "runs" / "portable.yaml"
    write_yaml(root, portable, absolute=False)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(root.rglob("*")):
            if f.is_file() and f.name not in ("data.yaml",) and f.suffix != ".cache":
                z.write(f, f.relative_to(root))
        z.write(portable, "data.yaml")
    return out
