# SteelSight QC

Offline steel surface quality control for **Raspberry Pi 5 (CPU only)**: label, train, inspect, report and get SOP advice on one device.

![Inspection screen](docs/img/01-inspection.jpg)

> **About the screenshots:** they come from the real application running on an x86-64 development machine, with a demonstration model trained on **synthetic** steel textures. "Folder replay" stands in for the camera. They are not Raspberry Pi or real-steel results. Llama was not installed when they were taken.

## Contents
[Tools](#tools) · [Setup](#setup) · [First model](#first-model) · [Run](#run) · [Report](#technical-report) · [Shortcuts](#keyboard-shortcuts) · [Layout](#project-layout) · [Before real use](#before-real-use)

## Tools

### 1. Inspection station
The main operator screen: live camera or image file, manual or auto (stop-and-inspect) trigger, a large **Pass / Rework / Reject / Hold** verdict with instruction, defect list with severity and area, operator override with note, shift tally, history strip, reject alerts and **Ask Llama**. Held and overridden parts go to the labelling queue.

### 2. Labelling studio
![Labelling studio](docs/img/02-labelling-studio.jpg)

| Need | How |
|---|---|
| Draw, resize, edit boxes | Box tool, eight resize handles, drag to move, arrow-key nudge, undo/redo, copy/paste, duplicate |
| Defect classes | Six classes, keys `1`–`6` |
| Multiple defects per image | Any number of boxes; box list in the right panel |
| Zoom, pan, navigate | Wheel or `+`/`−`, hold `Space` to pan, Fit, 1:1, previous/next, filters by status, split and class |
| Model assistance | **Suggest with model** (dashed until you edit; check every box) |
| Good parts | **Good part** saves a defect-free image as a negative sample |

### 3. Import from inspection history
Filter by result, hold or operator override, select parts and import. Model boxes are optional and marked as needing review. Already imported images are skipped.

![Import from history](docs/img/05-import-history.jpg)

### 4. Camera capture
Live preview from the connected camera; capture repeatedly without leaving the dialog.

![Camera capture](docs/img/06-camera-capture.jpg)

### 5. Crop
Creates a **new** image; the original is unchanged. Boxes at least 30% inside the crop are kept and clipped. The crop stays in its source's split.

![Crop](docs/img/08-crop.jpg)

### 6. Review and approval
`To label → Needs review → Approved` (or `Changes requested`). Approve one at a time or in bulk. Editing an approved image removes its approval. **Only approved images are trained on.** There are no user accounts, so a second reviewer is not enforced.

![Review](docs/img/09-review.jpg)

### 7. Dataset versions, splits and YOLO export
New images are split 70/20/10 into train/validation/test by content hash (change in `config.yaml`; applies to new images). You can override an image's split. A version freezes approved images and labels. Download any version as a YOLO `.zip` with `data.yaml` and `manifest.json`.

![Versions](docs/img/10-versions.jpg)

### 8. Training
Scheduled idle-hours fine-tuning (default Sunday 23:00–05:00), manual start, cancel, log and rollback. Each run records its dataset version. A new model goes live only if mAP50 does not fall and no class loses more than 5 points of recall.

![Training](docs/img/04-training.jpg)

### 9. Reports
Yield, defects by type, outcomes over time, position heatmap, statistical patterns, overrides, latency, CSV, print to PDF, and a Llama explanation based on your SOPs.

![Reports](docs/img/03-reports.jpg)

### 10. SOP advisor
Local search over inspection SOPs, tolerances, defect manual, maintenance, rejection criteria and safety documents; Llama 3.2 1B on ExecuTorch writes a cited answer. Without Llama it says so and shows the matching sections.

![SOP advisor](docs/img/11-sop-advisor.jpg)

### 11. System
CPU temperature, load, memory, disk, camera, model and Llama status.

![System](docs/img/12-system.jpg)

## Setup
64-bit Raspberry Pi OS. Internet is needed once.
```bash
./scripts/install_pi.sh
./scripts/setup_executorch.sh     # builds llama_main, then follow its model export steps
```
The native build script has not been run on a Pi. If it fails, use the [official ExecuTorch guide](https://docs.pytorch.org/executorch/stable/raspberry_pi_llama_tutorial.html). You must accept Meta's Llama licence.

## First model
No weights are shipped. Get NEU-DET (check its terms). A GPU laptop or Colab is far faster than the Pi.
```bash
python scripts/import_neu.py /path/to/NEU-DET          # imported as approved ground truth
python scripts/train_baseline.py --device 0 --epochs 100
python scripts/evaluate.py --source "NEU-DET" --machine "your GPU"
```
Copy `models/`, `data/` and `docs/results/accuracy.json` to the Pi. Keeping `data/` keeps the same splits. Download `yolov8n.pt` before going offline.

## Run
```bash
.venv/bin/python run.py            # open http://127.0.0.1:8000
.venv/bin/python -m unittest discover tests -v
```
No camera? Put images in `data/replay/` or use **Open image**. Autostart: `scripts/steelsight.service`.

## Technical report
[`docs/SteelSight_Technical_Report.pdf`](docs/SteelSight_Technical_Report.pdf) is built from files in `docs/results/`. To add **your Pi's** numbers, stop the app, then:
```bash
.venv/bin/python scripts/measure.py --llm --images data/dataset/images   # writes measure_pi.json
.venv/bin/pip install playwright                                          # uses the system Chromium
.venv/bin/python scripts/build_report.py
```
If the PDF step fails, open `docs/SteelSight_Technical_Report.html` in Chromium and use **Print → Save as PDF** (turn off the browser's own headers and footers). Check that every page reads correctly before submitting.

## Keyboard shortcuts
**Inspection:** `Space` inspect · `P` pass · `W` rework · `X` reject · `L` live view

**Labelling** (press `?` in the app):

| Key | Action | Key | Action |
|---|---|---|---|
| `V` `B` `H` `C` | Select, box, pan, crop | `1`–`6` | Class |
| `Space` (hold) | Pan | `Tab` | Next box |
| Arrows / +`Shift` | Nudge 1 / 10 px | `Del` | Delete box |
| `Ctrl C` / `V` / `D` | Copy, paste, duplicate | `Z` / `Shift Z` | Undo, redo |
| `A` / `D` | Previous, next image | `+` `−` `F` | Zoom, fit |
| `O` | Show/hide boxes | `Enter` | Save and next |
| `G` | Good part | `S` | Skip |
| `R` | Approve | `Q` | Request changes |

## Project layout
```
qc/         backend (API, camera, detector, rules, dataset, training, reports, advisor)
web/        interface, bundled IBM Plex fonts (SIL OFL), no CDN
knowledge/  SOP documents
scripts/    setup, import, training, evaluation, measurement, report
tests/      unit tests
docs/       technical report, screenshots, result files
```

## Before real use
- Replace the **sample** SOPs and the **demonstration** pass/reject limits.
- Calibrate `calibration.px_per_mm` for millimetre sizes.
- No login: keep `host: 127.0.0.1`.
- Set the clock and timezone; the training schedule depends on them.
- Upgrading from the first build: previously labelled images now need approval.
- Check the licences of Ultralytics YOLOv8 (AGPL-3.0 or commercial), Llama and your dataset before distributing.
