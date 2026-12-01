"""Import NEU-DET (Pascal VOC XML) into the labelling database.
Usage: python scripts/import_neu.py /path/to/NEU-DET"""
import sys, xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from qc import dataset
from qc.config import CLASSES


def main(root):
    root = Path(root)
    images = {p.stem: p for p in root.rglob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".bmp")}
    added = skipped = 0
    for x in sorted(root.rglob("*.xml")):
        if x.stem not in images:
            skipped += 1
            continue
        boxes = []
        for o in ET.parse(x).getroot().iter("object"):
            b = o.find("bndbox")
            boxes.append({"cls": o.findtext("name").strip(),
                          "box": [float(b.findtext(k)) for k in ("xmin", "ymin", "xmax", "ymax")]})
        bad = {b["cls"] for b in boxes} - set(CLASSES)
        if bad or not boxes:
            skipped += 1
            continue
        added += dataset.add_image(images[x.stem].read_bytes(), "neu-det", boxes, "approved")[1]
    print(f"Imported {added} labelled images, skipped {skipped}. {dataset.stats()}")


if __name__ == "__main__":
    main(sys.argv[1])
