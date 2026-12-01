"""Measure accuracy-independent performance and hardware use, and save it for the technical report.
On the Pi:  .venv/bin/python scripts/measure.py --llm   then  .venv/bin/python scripts/build_report.py
Stop the SteelSight app first so it does not compete for the CPU."""
import argparse, json, os, platform, resource, subprocess, sys, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import cv2, numpy as np, onnxruntime as ort
from qc import advisor, system
from qc.config import cfg
from qc.detector import detector, letterbox, decode

a = argparse.ArgumentParser()
a.add_argument("--llm", action="store_true")
a.add_argument("--runs", type=int, default=100)
a.add_argument("--images", default="data/replay", help="folder of real images; random noise if empty")
a = a.parse_args()


def text(p):
    try:
        return Path(p).read_text().strip("\x00\n ")
    except OSError:
        return ""


def vc(*args):
    try:
        return subprocess.run(["vcgencmd", *args], capture_output=True, text=True, timeout=5).stdout.strip()
    except OSError:
        return ""


def rss_mb():
    for line in open("/proc/self/status"):
        if line.startswith("VmRSS"):
            return int(line.split()[1]) // 1024


def pct(v, q):
    return round(float(np.percentile(v, q)), 1)


model_name = text("/proc/device-tree/model")
is_pi = "Raspberry Pi" in model_name
out = {"kind": "pi" if is_pi else "dev", "date": time.strftime("%Y-%m-%d %H:%M"),
       "device": model_name or f"Development host ({platform.machine()}, not a Raspberry Pi)",
       "arch": platform.machine(), "cores": os.cpu_count(), "ram_total_mb": system.meminfo()[0],
       "python": platform.python_version(), "onnxruntime": ort.__version__}
base_rss = rss_mb()
if not detector.refresh():
    sys.exit(detector.error)
files = [p for p in sorted((ROOT / a.images).glob("*")) if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")]
frames = [cv2.imread(str(p)) for p in files[:20]] or [np.random.randint(0, 255, (960, 1280, 3), np.uint8)]
f = ROOT / cfg["detector"]["model"]
out["model"] = {"imgsz": detector.size, "onnx_mb": round(f.stat().st_size / 1e6, 1)}
detector.detect(frames[0])
out["detector_rss_mb"] = rss_mb()
out["detector_rss_added_mb"] = out["detector_rss_mb"] - base_rss

sweep, default = [], cfg["detector"]["threads"]
for n in range(1, min(4, os.cpu_count()) + 1):
    cfg["detector"]["threads"], detector.mtime = n, None
    for _ in range(5):
        detector.detect(frames[0])
    t0, w0, c0, ms = system.temp_c(), time.perf_counter(), time.process_time(), []
    for i in range(a.runs):
        ms.append(detector.detect(frames[i % len(frames)])[1])
    wall = time.perf_counter() - w0
    sweep.append({"threads": n, "p50": pct(ms, 50), "p95": pct(ms, 95), "fps": round(a.runs / wall, 1),
                  "cores_busy": round((time.process_time() - c0) / wall, 2), "temp_start": t0, "temp_end": system.temp_c()})
    print(sweep[-1])
out["thread_sweep"] = sweep
cfg["detector"]["threads"], detector.mtime = default, None
detector.detect(frames[0])

stage = {"preprocess": [], "inference": [], "postprocess": []}
name = detector.session.get_inputs()[0].name
for i in range(a.runs):
    img = frames[i % len(frames)]
    t = [time.perf_counter()]
    lb, r, dx, dy = letterbox(img, detector.size)
    x = np.ascontiguousarray(lb[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0)
    t.append(time.perf_counter())
    y = detector.session.run(None, {name: x})[0]
    t.append(time.perf_counter())
    decode(y, detector.names, r, dx, dy, img.shape[1], img.shape[0], cfg["detector"]["conf"], cfg["detector"]["iou"])
    t.append(time.perf_counter())
    for k, (s, e) in zip(stage, zip(t, t[1:])):
        stage[k].append((e - s) * 1000)
out["stages_ms_p50"] = {k: pct(v, 50) for k, v in stage.items()}

if a.llm:
    if not advisor.status()["ready"]:
        print("Llama not installed:", advisor.status()["missing"])
    else:
        result, during = {}, []
        th = threading.Thread(target=lambda: result.update(advisor.ask(
            "In under 100 words, what should the operator check for recurring scratches?")))
        th.start()
        peak_temp = 0
        while th.is_alive():
            during.append(detector.detect(frames[len(during) % len(frames)])[1])
            peak_temp = max(peak_temp, system.temp_c() or 0)
            time.sleep(0.2)
        th.join()
        if result.get("llm"):
            llm = {"wall_s": result.get("seconds"), "answer": result["answer"],
                   "child_peak_rss_mb": resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024,
                   "detector_p95_during_ms": pct(during, 95), "peak_temp_c": peak_temp or None}
            try:
                o = json.loads(result["observer"])
                llm.update(prompt_tokens=o["prompt_tokens"], generated_tokens=o["generated_tokens"],
                           load_s=round((o["model_load_end_ms"] - o["model_load_start_ms"]) / 1000, 2),
                           prefill_tok_s=round(1000 * o["prompt_tokens"] / (o["prompt_eval_end_ms"] - o["inference_start_ms"]), 1),
                           decode_tok_s=round(1000 * o["generated_tokens"] / (o["inference_end_ms"] - o["prompt_eval_end_ms"]), 1))
            except (TypeError, KeyError, ValueError, ZeroDivisionError):
                print("Could not parse PyTorchObserver statistics")
            out["llama"] = llm
        else:
            print("Llama did not generate:", result.get("answer"))
out["throttled"] = vc("get_throttled") or None
out["arm_clock"] = vc("measure_clock", "arm") or None
dest = ROOT / "docs" / "results" / f"measure_{out['kind']}.json"
dest.write_text(json.dumps(out, indent=1))
print("Saved", dest)
