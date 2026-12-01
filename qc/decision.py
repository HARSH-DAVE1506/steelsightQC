"""Deterministic pass / rework / reject rules. The LLM advises; it never decides disposition."""
from .config import cfg

RANK = {"PASS": 0, "REVIEW": 1, "REWORK": 2, "REJECT": 3}
ACTIONS = {
    "PASS": "Release part to the next station.",
    "REVIEW": "Hold part. Inspect visually, then confirm Pass, Rework or Reject.",
    "REWORK": "Move to the rework bay and tag with the defect type.",
    "REJECT": "Quarantine in the reject bin. Do not mix with good stock.",
}


def grade(det, w, h):
    rule = cfg["classes"].get(det["cls"], {"rework": 0.0, "reject": 5.0, "reworkable": False})
    x1, y1, x2, y2 = det["box"]
    area = 100.0 * (x2 - x1) * (y2 - y1) / (w * h)
    if area >= rule["reject"]:
        sev, disp = "Critical", "REJECT"
    elif area >= rule["rework"]:
        major = area >= (rule["rework"] + rule["reject"]) / 2
        sev = "Major" if major else "Minor"
        disp = "REWORK" if rule["reworkable"] else "REJECT"
    else:
        sev, disp = "Cosmetic", "PASS"
    if det["conf"] < cfg["quality"]["review_below_conf"]:
        disp = "REVIEW"                      # never auto-scrap or auto-rework on a weak detection
    d = dict(det, area_pct=round(area, 2), severity=sev, disposition=disp,
             cxn=round((x1 + x2) / 2 / w, 4), cyn=round((y1 + y2) / 2 / h, 4))
    ppm = cfg["calibration"]["px_per_mm"]
    if ppm:
        d["size_mm"] = [round((x2 - x1) / ppm, 1), round((y2 - y1) / ppm, 1)]
    return d


def judge(dets, w, h):
    graded = [grade(d, w, h) for d in dets]
    verdict = max((d["disposition"] for d in graded), key=RANK.get, default="PASS")
    order = ["None", "Cosmetic", "Minor", "Major", "Critical"]
    severity = max((d["severity"] for d in graded), key=order.index, default="None")
    return {"verdict": verdict, "severity": severity, "defects": graded, "action": ACTIONS[verdict]}
