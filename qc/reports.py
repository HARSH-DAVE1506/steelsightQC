import csv, io, time
from collections import Counter
from . import db
from .config import CLASSES


def query(days):
    return db.rows("SELECT * FROM inspections WHERE ts>=? ORDER BY ts", (time.time() - days * 86400,))


def patterns(data):
    """Statistical findings computed from logs. These are facts for the operator and for Llama."""
    out = []
    bad = [r for r in data if r["defects"]]
    per = Counter(d["cls"] for r in bad for d in r["defects"])
    total = sum(per.values())
    if total >= 5:
        c, n = per.most_common(1)[0]
        if n / total >= 0.4:
            out.append({"type": "Dominant defect", "cls": c, "text": f"{c} is {round(100 * n / total)}% of all {total} detections."})
    for c in per:
        # position across strip width, counted once per part
        zones = Counter()
        for r in bad:
            seen = set()
            for d in r["defects"]:
                if d["cls"] == c and d.get("cxn") is not None:
                    seen.add(min(2, int(d["cxn"] * 3)))
            zones.update(seen)
        s = sum(zones.values())
        if s >= 5:
            z, n = zones.most_common(1)[0]
            if n / s >= 0.7:
                out.append({"type": "Recurring position", "cls": c,
                            "text": f"{n} of {s} {c} occurrences are in the {['left', 'centre', 'right'][z]} third of the image. "
                                    "A fixed position can point to a localised mechanical source."})
    if len(data) >= 40:
        old, new = data[:-20], data[-20:]
        for c in per:
            a = sum(any(d["cls"] == c for d in r["defects"] or []) for r in old) / len(old)
            b = sum(any(d["cls"] == c for d in r["defects"] or []) for r in new) / 20
            if b >= 0.2 and b > 2 * a:
                out.append({"type": "Rising trend", "cls": c,
                            "text": f"{c} appears on {b:.0%} of the last 20 parts, up from {a:.0%} before."})
    return out


def summary(days):
    data = query(days)
    final = Counter(r["final"] or "REVIEW" for r in data)
    decided = len(data) - final["REVIEW"]
    pareto = Counter(d["cls"] for r in data for d in r["defects"] or [])
    span = 3600 if days <= 1 else 86400
    buckets = {}
    for r in data:
        lt = time.localtime(r["ts"])
        key = time.strftime("%d %b %H:00" if span == 3600 else "%d %b", lt)
        b = buckets.setdefault(key, {"label": key, "PASS": 0, "REWORK": 0, "REJECT": 0, "REVIEW": 0})
        b[r["final"] or "REVIEW"] += 1
    heat = [[0] * 12 for _ in range(8)]
    for r in data:
        for d in r["defects"] or []:
            if d.get("cxn") is not None:
                heat[min(7, int(d["cyn"] * 8))][min(11, int(d["cxn"] * 12))] += 1
    lat = sorted(r["latency_ms"] for r in data)
    reviewed = [r for r in data if r["reviewed_at"] and r["verdict"] != "REVIEW"]
    return {"days": days, "total": len(data), "final": dict(final),
            "yield": round(100 * final["PASS"] / decided, 1) if decided else None,
            "pareto": pareto.most_common(), "trend": list(buckets.values()), "heatmap": heat,
            "patterns": patterns(data), "overrides": sum(r["verdict"] != r["final"] for r in reviewed),
            "latency_p50": round(lat[len(lat) // 2], 1) if lat else None,
            "latency_p95": round(lat[int(len(lat) * .95)], 1) if lat else None,
            "recent": [{k: r[k] for k in ("id", "ts", "batch", "verdict", "final", "severity", "image", "defects")}
                       for r in data[-100:][::-1]]}


def facts(s):
    lines = [f"Period: last {s['days']} day(s). Parts inspected: {s['total']}. Yield: {s['yield']}%.",
             "Outcomes: " + ", ".join(f"{k} {v}" for k, v in s["final"].items()),
             "Detections: " + (", ".join(f"{c} {n}" for c, n in s["pareto"]) or "none")]
    return "\n".join(lines + [p["text"] for p in s["patterns"][:4]])


def to_csv(days):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow("id time station operator batch system_verdict final severity defects latency_ms model note".split())
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" else v     # spreadsheet formula injection
    for r in query(days):
        w.writerow([safe(v) for v in (
            r["id"], time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"])), r["station"], r["operator"], r["batch"],
            r["verdict"], r["final"] or "PENDING", r["severity"],
            "; ".join(f"{d['cls']} {d['conf']:.2f} {d['area_pct']}%" for d in r["defects"] or []),
            round(r["latency_ms"], 1), r["model"], r["note"])])
    return buf.getvalue()
