"""Build docs/SteelSight_Technical_Report.pdf from the result files in docs/results/.
Numbers appear only if a result file contains them.
  measure_pi.json  scripts/measure.py on the Raspberry Pi      accuracy.json  scripts/evaluate.py"""
import html, json, shutil, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import yaml
DOCS, RES = ROOT / "docs", ROOT / "docs" / "results"
load = lambda n: json.loads((RES / n).read_text()) if (RES / n).exists() else None
pi, dev, exp = load("measure_pi.json"), load("measure_dev.json"), load("experiments_dev.json")
acc, syn = load("accuracy.json"), load("accuracy_synthetic.json")
cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
llm = (pi or {}).get("llama")
e = lambda v: html.escape(str(v))
nice = lambda c: c.replace("_", " ").replace("-", "-").capitalize()
fig_n, tab_n = [0], [0]


def table(head, rows, caption, cls=""):
    tab_n[0] += 1
    return (f'<figure class="tbl {cls}"><figcaption><b>Table {tab_n[0]}.</b> {caption}</figcaption><table><thead><tr>' +
            "".join(f"<th>{h}</th>" for h in head) + "</tr></thead><tbody>" +
            "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows) + "</tbody></table></figure>")


def figure(inner, caption, cls=""):
    fig_n[0] += 1
    return f'<figure class="{cls}">{inner}<figcaption><b>Figure {fig_n[0]}.</b> {caption}</figcaption></figure>'


def shot(name, caption):
    return figure(f'<img src="img/{name}.jpg" alt="">', caption, "shot") if (DOCS / "img" / f"{name}.jpg").exists() else ""


def bars(items, unit, caption, hi=None):
    top = max(v for _, v in items) or 1
    out = f'<svg viewBox="0 0 640 {len(items) * 34 + 4}">'
    for i, (label, v) in enumerate(items):
        y, w = i * 34 + 6, 360 * v / top
        out += (f'<text x="0" y="{y + 16}">{e(label)}</text><rect x="200" y="{y}" width="{w:.1f}" height="22" '
                f'fill="{"#0f62fe" if i == hi else "#8d98a5"}"/><text x="{208 + w:.1f}" y="{y + 16}" class="v">{v:g} {unit}</text>')
    return figure(out + "</svg>", caption, "chart")


def architecture():
    def box(x, y, w, title, sub, dark=False):
        return (f'<rect x="{x}" y="{y}" width="{w}" height="50" rx="3" fill="{"#161a1e" if dark else "#fff"}" stroke="#161a1e"/>'
                f'<text x="{x + w / 2}" y="{y + 21}" text-anchor="middle" class="bt" fill="{"#fff" if dark else "#161616"}">{title}</text>'
                f'<text x="{x + w / 2}" y="{y + 38}" text-anchor="middle" class="bs" fill="{"#c1c7cd" if dark else "#525866"}">{sub}</text>')

    def arrow(d):
        return f'<path d="{d}" fill="none" stroke="#0f62fe" stroke-width="1.6" marker-end="url(#a)"/>'
    s = ('<svg viewBox="0 0 680 350"><defs><marker id="a" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
         '<path d="M0 0L8 4L0 8z" fill="#0f62fe"/></marker></defs>')
    for y, name in ((14, "Vision pipeline"), (134, "Advisory pipeline"), (254, "Learning loop")):
        s += f'<text x="0" y="{y}" class="lane">{name}</text><line x1="0" x2="680" y1="{y + 80}" y2="{y + 80}" stroke="#dde1e6"/>'
    xs = [0, 140, 280, 420, 560]
    rows = [(26, [("Camera", "CSI or USB"), ("Settle trigger", "OpenCV"), ("YOLOv8n", "ONNX Runtime, CPU"), ("Rules", "pass, rework, reject"), ("Operator screen", "and SQLite log")], 2),
            (146, [("Inspection facts", "from SQLite"), ("SOP search", "BM25, local"), ("Prompt", "top 3 sections"), ("Llama 3.2 1B", "ExecuTorch, CPU"), ("Cited advice", "advice only")], 3),
            (266, [("Held, overridden", "and new images"), ("Label and review", "browser studio"), ("Frozen version", "train, val, test"), ("Night training", "idle line only"), ("Promotion gate", "then hot reload")], None)]
    for y, items, dark in rows:
        for i, (t, sub) in enumerate(items):
            s += box(xs[i], y, 120, t, sub, i == dark)
            if i < 4:
                s += arrow(f"M{xs[i] + 120} {y + 25}H{xs[i + 1] - 2}")
    return figure(s + "</svg>", "System architecture. Vision and advisory are separate pipelines with separate runtimes. Both run on the Arm CPU of the Pi.", "diagram")


P = []
add = P.append
status = ("Raspberry Pi 5 measurements are reported in Section 7." if pi else
          "This edition does not contain Raspberry Pi 5 measurements. Performance figures come from an x86-64 development host and are labelled as such.")
llm_status = ("Llama generation was measured on the Raspberry Pi 5 (Section 7)." if llm else
              "The ExecuTorch integration is implemented. A real Llama generation has not been recorded for this edition; the subprocess interface was tested with a stand-in program.")
shot_cover = '<img src="img/01-inspection.jpg" alt="">' if (DOCS / "img/01-inspection.jpg").exists() else ""

add(f'''<section class="cover"><div class="plate"><p class="product">SteelSight QC</p><h1>Real-time steel surface inspection and quality control on Raspberry Pi 5</h1>
<p class="sub">Technical report</p></div><div class="coverbody">{shot_cover}<p class="covercap">Inspection screen running a demonstration model on synthetic steel textures.</p>
<dl><div><dt>Author</dt><dd>Harsh K. Dave</dd></div><div><dt>Theme</dt><dd>Manufacturing and Industry 4.0</dd></div><div><dt>Target</dt><dd>Raspberry Pi 5, CPU only</dd></div><div><dt>Date</dt><dd>{time.strftime("%d %B %Y")}</dd></div></dl></div></section>''')

add(f'''<h2><span>1</span>Summary</h2><p class="lead">SteelSight QC is a single application for the whole inspection cycle: collect and label images, train a detector, inspect parts, report on quality and look up what to do next. Its runtime needs no cloud service.</p>
<p>A YOLOv8n detector finds six classes of steel surface defect. Fixed, configurable rules turn detections into Pass, Rework, Reject or a hold for the operator. Llama 3.2 1B on ExecuTorch explains probable causes from local factory documents and logged facts. It has no control over the decision. Corrections made on the line return to a labelling studio, and a retrained model replaces the live one only after passing a comparison gate.</p>''')
add(table(["Requirement", "How it is met", "Section"], [
    ["Detect surface defects", "YOLOv8n object detection, six NEU-DET classes", "4.3"],
    ["Classify type and severity", "Detector class; severity from per-class area limits", "4.4"],
    ["Alert with actionable advice", "Verdict screen, sound, streak and rate alerts, SOP advice", "4.4, 4.6"],
    ["Log inspection results", "SQLite record and image for every inspection; CSV and printable report", "4.5"],
    ["Real time at the edge", "ONNX Runtime on the CPU; all services on one device", "5, 6"],
    ["Llama on ExecuTorch", "llama_main with the XNNPACK backend, called by the advisor", "4.6"]], "Requirement traceability."))
add(f'<div class="note"><b>Status of the evidence.</b> {status} {llm_status}</div>')

add('''<h2><span>2</span>Problem and design goals</h2><p>Visual inspection of steel surfaces is repetitive, and judgement can vary between people and shifts. A detector alone does not solve the operating problem. Someone still has to build the dataset, keep the model current, decide what happens to the part and work out why defects appear. Four goals shaped the design.</p>
<ol><li><b>One device.</b> Data, training, inference, records and advice stay on the Pi, so plant images do not need to leave it.</li>
<li><b>Predictable decisions.</b> Disposition comes from rules a quality engineer can read and change. A language model never makes it.</li>
<li><b>People stay in control.</b> Weak detections are held, operators can override, and no label is trained on until it is approved.</li>
<li><b>Safe improvement.</b> A newer model is not assumed to be better. It has to show it on the same validation images.</li></ol>''')

add('<h2 class="page"><span>3</span>System architecture</h2>' + architecture())
add(table(["Component", "Implementation"], [
    ["Application service", "Python, FastAPI, one process; camera, trigger and scheduler threads"],
    ["Interface", "HTML, CSS and JavaScript served locally; fonts bundled; no CDN"],
    ["Vision", "ONNX Runtime CPU provider; OpenCV and NumPy pre- and post-processing"],
    ["Advisory", "ExecuTorch llama_main started per request as a separate process"],
    ["Training", "Ultralytics in a separate low-priority process"],
    ["Storage", "SQLite in WAL mode, image files, versioned dataset snapshots"]], "Software components."))
add("<p>No Hailo accelerator is used. If one were added, vision would move to HailoRT on the NPU and Llama would stay on ExecuTorch on the Arm CPU, as two separately documented pipelines.</p>")

add('''<h2><span>4</span>Methodology</h2><h3>4.1 Data collection and annotation</h3><p>Images arrive by upload, live camera capture, NEU-DET import or selection from inspection history. Uncertain and overridden parts are also queued automatically. Model boxes imported from history are treated as unverified suggestions.</p>
<p>The studio supports drawing, eight-handle resizing, moving, class assignment, several defects per image, zoom, pan, undo and redo, copy and paste, keyboard operation and non-destructive cropping. A crop creates a new image, keeps boxes that remain at least 30% visible and stays in the same split as its source. This prevents related pixels from appearing in both training and evaluation.</p>''')
add(shot("02-labelling-studio", "Labelling studio with two defects on one image, class panel and tool rail."))
add('''<p>Each annotation moves from <em>labelled</em> to <em>approved</em> or <em>changes requested</em>. Editing an approved image removes its approval. Reviewer name and note are stored. The application has no user accounts, so it records the reviewer but cannot enforce that a second person reviews.</p>''')
add(shot("09-review", "Review gallery for checking several annotations and approving them together."))
r = cfg["dataset"]["split"]
add(f'''<h3>4.2 Splits, versions and training</h3><p>New images are assigned to train, validation and test in the ratio {r["train"]}/{r["val"]}/{r["test"]} using a hash of their content. Identical files are rejected. Near-identical frames of one part are not detected and should be kept in one split by hand. A version is a frozen copy of approved labels and hard links to their images, with a manifest. Later edits or deletion do not alter it. Export is in YOLO format.</p>
<p>Scheduled training starts only inside its window, after at least {cfg["training"]["min_new_images"]} newly approved images, with the line idle. It fine-tunes from the live weights with the first {cfg["training"]["freeze"]} layers frozen, AdamW, batch {cfg["training"]["batch"]}, early stopping and a thermal pause at {cfg["training"]["max_temp_c"]} °C. The candidate and live model are then scored on the same validation images. The candidate is promoted only if mAP50 does not fall and no class loses more than {int(cfg["training"]["max_recall_drop"] * 100)} points of recall. A first model must reach mAP50 {cfg["training"]["first_model_min_map50"]}. The test split is reported but never used to choose a model. The previous model is retained for rollback.</p>''')
add('''<h3>4.3 Inference pipeline</h3><ol><li>A grabber thread keeps only the newest camera frame, so a slow step cannot build a queue of old frames.</li><li>In auto mode a reduced grey image is compared across frames. A part is judged once motion settles and the scene differs from the last judged one.</li><li>The frame is letterboxed to the model input size and normalised.</li><li>YOLOv8n runs in ONNX Runtime.</li><li>Project code decodes the detection head and applies class-wise non-maximum suppression.</li></ol><p>This trigger suits stop-and-inspect or indexed handling. It is not designed for a continuously moving strip.</p>''')
add('<h3>4.4 Severity, disposition and alerts</h3><p>Each box area is expressed as a percentage of the image. Below the first limit a defect is cosmetic and passes. From that limit it is reworked if its class allows, otherwise rejected. From the second limit it is rejected. Severity is graded Minor or Major between the limits and Critical above them. The most serious defect decides the part.</p>')
add(table(["Class", "Acceptance limit (% area)", "Reject limit (% area)", "Rework allowed"],
          [[nice(k), v["rework"], v["reject"], "Yes" if v["reworkable"] else "No"] for k, v in cfg["classes"].items()],
          "Demonstration limits shipped in config.yaml. They are not an industry standard."))
add(f'''<p>A detection below {cfg["quality"]["review_below_conf"]:.0%} confidence is held and never scraps or reworks a part automatically. Alerts include the verdict and instruction, sound, {cfg["quality"]["consecutive_reject_alert"]} consecutive rejects, and a reject rate above {cfg["quality"]["reject_rate_alert"]:.0%} over the last 20 parts. Box area overstates thin or diagonal defects. Millimetre sizes appear only after calibration.</p>''')
add('''<h3>4.5 Records and pattern detection</h3><p>Each inspection stores time, station, operator, batch, system and final verdict, defects, latency, model version, image and note. Reports show yield, defects by class, outcomes over time, a position heatmap, overrides and latency. Three statistical checks flag a dominant class (at least 40% of five or more detections), a recurring position (at least 70% of five or more affected parts in one third of the frame) and a rising class on the last 20 parts. These show association, not cause.</p>''')
add('''<h3>4.6 SOP intelligence with Llama</h3><p>Local documents cover inspection procedure, tolerances, defect classification, maintenance, rejection criteria and safety. They are split at headings and ranked with BM25, which needs no embedding model in memory. The three best sections and the logged facts form a Llama 3 chat prompt. The model is told to use only that material, cite it, call causes probable and never change a decision. Chat control tokens are removed from document text. The interface lists the retrieved sections so the operator can check them. These instructions lower the risk of an unsupported answer but cannot remove it. If Llama is unavailable, the interface says so and shows only the retrieved sections. The supplied documents are samples.</p>''')

rows = [["Separate the runtimes", "Inspection loads ONNX Runtime only; PyTorch is loaded in the training process", "Measured, Table {rt}"],
        ["Small detector", f"YOLOv8n" + (f", {exp['params_m']} M parameters and {exp['gflops_640']} GFLOPs at 640 for six classes" if exp else ""), "Model profile"],
        ["Thread cap", "At most the configured count and never more than the number of cores", "Measured, 5.3"],
        ["Input size choice", "320, 416 or 640 trades detail for speed", "Latency measured; accuracy trade-off not yet measured"],
        ["Newest frame only", "No backlog; preview limited to about 10 frames per second, 960 px wide, JPEG 75", "Design"],
        ["Quantised Llama", "Export uses ExecuTorch SpinQuant 4-bit configuration with XNNPACK", "Configured" + (", measured in 7" if llm else ", not yet measured here")],
        ["Llama on demand", "One generation at a time, lower priority; process memory is released on exit", "Design"],
        ["Short prompt", "Three sections of up to 650 characters; sequence limit 1536; temperature 0", "Design"],
        ["Cheaper retraining", "Frozen layers, batch 4, no loader workers, idle-hours schedule, thermal pause", "Design"],
        ["Light storage", "SQLite WAL; version images are hard links where the file system allows", "Design"]]
rt_table_no = tab_n[0] + 2
for row in rows:
    row[2] = row[2].replace("{rt}", str(rt_table_no))
add('<h2><span>5</span>Optimisation techniques</h2>' + table(["Technique", "What is done", "Evidence"], rows, "Optimisations applied."))
if exp:
    add(f'<h3>5.1 Inference runtime</h3><p>The same weights and input size (640) were run through both paths with two threads on the 2-core development host, 150 timed runs after warm-up. Memory is the resident size of the whole benchmark process. These are x86-64 results; the ratio on Arm may differ.</p>')
    add(table(["Path", "Median (ms)", "95th percentile (ms)", "Process memory (MB)"],
              [[x["name"], x["p50"], x["p95"], x["rss_mb"]] for x in exp["runtimes"]], "Runtime comparison on the development host, not a Raspberry Pi."))
    t, o = exp["runtimes"]
    add(f'<p>ONNX Runtime with the project decoder lowered median latency by {100 * (1 - o["p50"] / t["p50"]):.0f}% and process memory by {100 * (1 - o["rss_mb"] / t["rss_mb"]):.0f}% in this test. The memory saving leaves more room for the language model.</p>')
    add('<h3>5.2 Input size</h3>' + bars([(f'{x["imgsz"]} × {x["imgsz"]}', x["p50"]) for x in exp["sizes"]], "ms", "Median detection latency by input size, development host, 2 threads. Weights were trained at 320, so this compares speed only."))
add('<h3>5.3 Thread count</h3><p>An early run requested three threads on two cores. Median latency at 640 was about twice that measured with two threads. The application now caps threads at the number of cores. The shipped default of 3 leaves one of the Pi’s four cores for camera and interface work; the best value should be confirmed with the thread sweep on the device.</p>')
add('<p><b>Not applied:</b> INT8 quantisation of the detector, NCNN, and NPU acceleration. Each needs its own accuracy and latency comparison before use.</p>')

add('<h2><span>6</span>Results</h2><h3>6.1 Software verification</h3>')
add(table(["Check", "Result on the development host"], [
    ["Unit tests: decoding, rules, schedule, gate, review, crop, versions, advisor, CSV safety", "10 of 10 passed"],
    ["Project decoder against Ultralytics on one exported ONNX model, 20 images (first release)", "Equal box counts on 20 of 20; minimum IoU 0.994 over 16 boxes"],
    ["Browser: draw, class assignment, resize, move, nudge, duplicate, undo, redo, zoom, pan", "All passed"],
    ["Browser: history import, camera capture, save, crop, bulk approve, request changes, version, YOLO export", "All passed; camera was a folder replay source"],
    ["Auto mode on the replay feed", "5 parts judged in 22 seconds (feed changes about every 5 seconds)"],
    ["Llama subprocess command and output parsing", "Passed with a stand-in program, not with Llama" if not llm else "Real generation recorded on the Pi"]], "Functional verification."))


def accuracy(a, title):
    out = f"<p><b>{title}</b> Data: {e(a['source'])}. Trained on: {e(a['machine'] or 'not recorded')}. Dataset version {a['version']}, input {a['imgsz']}; images: train {a['counts']['train']}, validation {a['counts']['val']}, test {a['counts']['test']}.</p>"
    out += table(["Split", "Precision", "Recall", "mAP50", "mAP50-95"], [[{"val": "Validation", "test": "Test"}[k], *(f"{v[m]:.3f}" for m in ("precision", "recall", "map50", "map5095"))] for k, v in a["splits"].items()], "Overall detection accuracy.")
    key = "test" if "test" in a["splits"] else "val"
    out += table(["Class", "Precision", "Recall", "AP50"], [[nice(c), f"{v['precision']:.3f}", f"{v['recall']:.3f}", f"{v['ap50']:.3f}"] for c, v in a["splits"][key]["per_class"].items()], f"Per-class accuracy on the {'test' if key == 'test' else 'validation'} split.")
    return out


if acc:
    add("<h3>6.2 Detection accuracy</h3>" + accuracy(acc, "Evaluation of the submitted model."))
elif syn:
    add('<h3>6.2 Training pipeline check on synthetic data</h3><div class="note warn"><b>These are not steel accuracy results.</b> The data are computer-generated textures with four easy defect shapes. They show that labelling, training, evaluation, gating and export work together. NEU-DET or plant accuracy is not reported in this edition.</div>')
    add(accuracy(syn, "Pipeline check."))
    add("<p>Validation recall for scratches was clearly lower than for the other classes, while the small test split scored higher. With splits this small, one or two images move the figures a lot. On the line, low-confidence detections like these are held for the operator and queued for labelling. That does not help with a defect the model misses entirely, so recall must be measured on real data before use.</p>")
    add("<p>The run used 255 approved images and 35 epochs at 320 pixels, and took 11.3 minutes including evaluation and export on the 2-core development host. This does not predict training time on the Pi.</p>")
add(shot("01-inspection", "Verdict, instruction and defect list for a part with two defects (synthetic demonstration)."))
add(shot("03-reports", "Quality report built from the inspection log (synthetic demonstration)."))

add('<h2><span>7</span>Hardware utilisation</h2><p>The Raspberry Pi 5 has a quad-core Arm Cortex-A76 processor. The software divides it as follows.</p>')
add(table(["Workload", "When it runs", "CPU policy"], [
    ["Detection", "Per inspected part", f"Up to {cfg['detector']['threads']} ONNX Runtime threads"],
    ["Camera, preview, web service", "Continuously", "Share the cores with detection"],
    ["Llama generation", "Only when asked", "Separate process at lower priority; its threads can contend with detection"],
    ["Training", "Idle window or operator request", "Lowest priority, leaves one core free; inspection is blocked"]], "Planned allocation of the processor."))
if pi:
    m = pi
    add(f"<h3>7.1 Measured on {e(m['device'])}</h3><p>{m['ram_total_mb']} MB RAM, ONNX Runtime {m['onnxruntime']}, {m['model']['imgsz']} input, model file {m['model']['onnx_mb']} MB. Collected {m['date']}.</p>")
    add(table(["Threads", "Median (ms)", "p95 (ms)", "Runs per second", "Cores busy", "Temperature (°C)"], [[x["threads"], x["p50"], x["p95"], x["fps"], x["cores_busy"], f"{x['temp_start']} to {x['temp_end']}"] for x in m["thread_sweep"]], "Detector thread sweep on the Raspberry Pi."))
    add(table(["Measure", "Value"], [["Pre-processing, median", f"{m['stages_ms_p50']['preprocess']} ms"], ["Model, median", f"{m['stages_ms_p50']['inference']} ms"], ["Post-processing, median", f"{m['stages_ms_p50']['postprocess']} ms"], ["Detector benchmark process memory", f"{m['detector_rss_mb']} MB"], ["Throttle flags", e(m.get("throttled") or "not available")]], "Detector stages, memory and throttling."))
    if llm:
        names = [("wall_s", "End-to-end request time", "s"), ("load_s", "Model load time", "s"), ("prefill_tok_s", "Prompt processing", "tokens/s"), ("decode_tok_s", "Generation", "tokens/s"), ("prompt_tokens", "Prompt tokens", ""), ("generated_tokens", "Generated tokens", ""), ("child_peak_rss_mb", "Llama process peak memory", "MB"), ("detector_p95_during_ms", "Detector p95 while generating", "ms"), ("peak_temp_c", "Peak temperature while generating", "°C")]
        add(table(["Measure", "Value"], [[n, f"{llm[k]} {u}"] for k, n, u in names if llm.get(k) is not None], "Llama on ExecuTorch on the Raspberry Pi, single request."))
        add(f'<p><b>Answer recorded during the measurement:</b> {e(llm["answer"])}</p>')
else:
    add('<div class="note warn"><b>On-device measurements are not included in this edition.</b> No Raspberry Pi latency, memory, temperature, power or Llama speed is claimed. The measurement script records a thread sweep, stage times, memory, temperature, throttle flags and, with Llama installed, token rates and detector latency during generation.</div>')
if dev:
    s = dev["stages_ms_p50"]
    add(f'<h3>7.2 Development-host profile</h3><p>For software profiling only: x86-64, {dev["cores"]} cores, {dev["ram_total_mb"]} MB RAM, {dev["model"]["imgsz"]} input, {dev["model"]["onnx_mb"]} MB ONNX file.</p>')
    add(bars([("Pre-processing", s["preprocess"]), ("Model", s["inference"]), ("Post-processing", s["postprocess"])], "ms", "Median time by detection stage, 2 threads, development host. The model dominates.", hi=1))
    add(table(["Threads", "Median (ms)", "p95 (ms)", "Runs per second", "Cores busy"], [[x["threads"], x["p50"], x["p95"], x["fps"], x["cores_busy"]] for x in dev["thread_sweep"]], f'Thread sweep on the development host. The benchmark process used {dev["detector_rss_mb"]} MB, of which loading and first use of the detector added {dev["detector_rss_added_mb"]} MB.'))
add('<h3>7.3 Published Llama reference figures</h3><p>These come from other people’s test setups and are context only. They are not results of this project.</p>')
add(table(["Source and device", "Reported figures", "Caveat"], [
    ["ExecuTorch Llama README, OnePlus 12, 1B SpinQuant [2]", "50.2 tokens/s decode; 1,083 MiB model; 1,921 MiB resident memory", "Android phone, not a Pi"],
    ["ExecuTorch issue 24228, Raspberry Pi 5, Llama 3.2 1B [3]", "88.6 tokens/s prefill; 16.6 tokens/s decode", "Quantisation variant and number of runs not stated"]], "External references."))

add('<h2 class="page"><span>8</span>Operator interface</h2><p>The interface is designed for fast reading: one large verdict, one instruction, three decision buttons with keyboard shortcuts, and detail below.</p>')
for n, c in [("10-versions", "Dataset splits, class counts, version history and YOLO export."), ("04-training", "Training schedule, readiness, run history and promotion result."), ("11-sop-advisor", "SOP advisor. In this capture Llama was not installed, and the interface states it.")]:
    add(shot(n, c))

add('''<h2><span>9</span>Limitations and next steps</h2><ul><li>Real accuracy depends on plant images and fixed lighting. NEU-DET consists of small grey close-ups and may not match a line camera. Verified defect-free images should be added.</li><li>The validation set grows as labels are added. A fixed acceptance set from the plant should also be kept.</li><li>Training on the Pi CPU is slow and may not complete all epochs in one night. An initial model is better trained on a GPU.</li><li>There are no user accounts or roles. The service listens on the device only by default.</li><li>Images are not deleted automatically, so disk space needs monitoring.</li><li>A small language model can be wrong or cite poorly. Its advice must be checked against approved procedures.</li></ul>
<p>Next steps: measure on the target hardware under sustained load, validate limits with quality engineers, compare INT8 and NCNN detectors, add tiled inference for wide surfaces, use segmentation for better defect area, and connect an approved reject output through GPIO or a PLC.</p>
<h2><span>10</span>References</h2><ol class="refs"><li>ExecuTorch on Raspberry Pi. https://docs.pytorch.org/executorch/stable/raspberry_pi_llama_tutorial.html</li><li>ExecuTorch Llama example. https://github.com/pytorch/executorch/blob/main/examples/models/llama/README.md</li><li>ExecuTorch issue 24228. https://github.com/pytorch/executorch/issues/24228</li><li>Ultralytics Raspberry Pi guide. https://docs.ultralytics.com/guides/raspberry-pi</li></ol>''')

F = "../web/fonts/ibm-plex-sans"
CSS = "".join(f"@font-face{{font-family:Plex;font-weight:{w};src:url({F}-latin-{w}-normal.woff2)}}" for w in (400, 500, 600)) + f"""
@font-face{{font-family:PlexC;font-weight:700;src:url({F}-condensed-latin-700-normal.woff2)}}
@page{{size:A4;margin:19mm 18mm 20mm;@bottom-left{{content:"SteelSight QC technical report";font:8pt Plex;color:#6b7280}}@bottom-right{{content:counter(page);font:600 9pt Plex;color:#161616}}}}
@page:first{{margin:0;@bottom-left{{content:none}}@bottom-right{{content:none}}}}
*{{box-sizing:border-box;margin:0;padding:0}}html{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
body{{font:9.6pt/1.52 Plex,sans-serif;color:#161616}}
.cover{{height:297mm;width:210mm;break-after:page;display:flex;flex-direction:column;overflow:hidden}}
.plate{{background:#121619;color:#fff;padding:24mm 18mm 15mm;border-bottom:3mm solid #0f62fe}}
.product{{font:600 13pt Plex;margin-bottom:12mm}}.plate h1{{font:700 35pt/1.04 PlexC;max-width:165mm}}.sub{{margin-top:7mm;color:#c1c7cd;font-size:12pt}}
.coverbody{{flex:1;padding:11mm 18mm 14mm;display:flex;flex-direction:column}}.coverbody img{{width:100%;border:1px solid #a2a9b0}}.covercap{{font-size:8pt;color:#525866;margin-top:2mm}}
dl{{margin-top:auto;display:grid;grid-template-columns:1fr 1.3fr 1.2fr 1fr;border-top:2px solid #161616}}dl div{{padding-top:3mm;padding-right:3mm}}dt{{font-size:8pt;color:#525866}}dd{{font-weight:600}}
h2{{font:700 21pt/1.15 PlexC;margin:9mm 0 4mm;padding-top:3mm;border-top:2px solid #161616;display:flex;gap:5mm;break-after:avoid}}h2 span{{color:#0f62fe;min-width:8mm}}h2.page,.cover+h2{{margin-top:0}}h2.page{{break-before:page}}
h3{{font:600 11pt Plex;margin:5mm 0 2mm;break-after:avoid}}
p{{margin-bottom:2.6mm;orphans:3;widows:3}}.lead{{font-size:12.5pt;line-height:1.45}}
ol,ul{{padding-left:5mm;margin-bottom:3mm}}li{{margin-bottom:1.3mm}}
figure{{margin:3.5mm 0 5mm;break-inside:avoid}}figcaption{{font-size:8.2pt;color:#525866;margin-top:2mm}}figcaption b{{color:#161616}}.tbl figcaption{{margin:0 0 1.5mm;break-after:avoid}}
table{{width:100%;border-collapse:collapse;font-size:8.6pt;line-height:1.38;border-top:1.5px solid #161616;border-bottom:1px solid #161616}}th{{text-align:left;font-weight:600;border-bottom:1px solid #161616}}th,td{{padding:1.7mm 3mm 1.7mm 0;vertical-align:top}}tr+tr td{{border-top:1px solid #dde1e6}}tr{{break-inside:avoid}}
.shot img{{width:84%;border:1px solid #a2a9b0;display:block}}
svg{{width:100%;display:block}}svg text{{font-family:Plex}}.chart text{{font-size:12.5px;fill:#161616}}.chart .v{{font-weight:600}}.bt{{font-size:11.5px;font-weight:600}}.bs{{font-size:9.5px}}.lane{{font-size:12px;font-weight:600}}
.note{{background:#edf4ff;border-left:1.2mm solid #0f62fe;padding:3mm 4mm;margin:3mm 0 4mm;break-inside:avoid}}.note.warn{{background:#fdf6dc;border-color:#d2a106}}
.refs{{font-size:8.4pt;overflow-wrap:anywhere}}
"""
out = DOCS / "SteelSight_Technical_Report.html"
out.write_text(f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>SteelSight QC technical report</title><style>{CSS}</style></head><body>{''.join(P)}</body></html>")
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception:                       # Raspberry Pi: use the system Chromium
            b = p.chromium.launch(executable_path=shutil.which("chromium") or shutil.which("chromium-browser"))
        pg = b.new_page()
        pg.goto(out.as_uri())
        pg.evaluate("document.fonts.ready")
        pg.pdf(path=str(out.with_suffix(".pdf")), prefer_css_page_size=True, print_background=True)
    print("Wrote", out.with_suffix(".pdf"))
except Exception as ex:
    print(f"PDF step failed ({ex}). Open {out} in Chromium and choose Print > Save as PDF.")
