# GhostScreen

GhostScreen is a Windows prototype that detects a second face at the webcam and covers screen content except text judged safe. It processes camera frames and screen text locally. It reduces casual shoulder-surfing risk; it is not an operating-system security boundary and cannot guarantee privacy.

## Problem

Privacy blurs and blackout tools hide your whole screen when someone walks behind you. That keeps data safe, but stops you from reading public docs or news. GhostScreen hides content by default and only uncovers regions classified as public.

*(Before submitting, replace the paragraph above with one or two sentences about a moment you actually saw.)*

## What it does

- Watches the webcam for a second face using YuNet (CPU only, no face recognition).
- Captures the primary monitor, detects changed tiles, runs local OCR, and classifies each line using rules, nearby-label context, and a local embedding model.
- Draws one frameless, topmost overlay excluded from screen capture (`SetWindowDisplayAffinity`), shaped with `QWidget.setMask` so uncovered regions stay readable and clickable.
- Supports **strict mode** (default: cover whole screen minus safe lines) and **relaxed mode** (cover sensitive lines plus changed/stale tiles).
- Recovers about 1.5 s after the second face leaves. Fails closed on camera errors, OCR errors, stale scans, or unknown text.
- Shows a compact always-on-top status panel with state, counts, category totals, timings, CPU/RAM, and `"Processing: on this device"`. Never writes screenshots, webcam frames, or recognised text to disk or logs.

## How it works

```mermaid
flowchart LR
    Cam["Camera thread (YuNet, ~12 fps)"] --> Threat["Threat state machine"]
    Cap["Capture + tile diff (mss, 64x64)"] --> OCR["RapidOCR + rules + BGE embeddings"]
    Threat --> Cover["Cover engine (30 Hz)"]
    OCR --> Cover
    Cover --> Overlay["Topmost overlay (excluded from capture)"]
```

## Setup

Target: Windows 10 build 19041 or later, one monitor, CPU only, Python 3.12 (note: `rapidocr-onnxruntime==1.4.4` requires Python `<3.13`).

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
mkdir models
curl.exe -L -o models\yunet.onnx https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx
```

Cache the semantic model (`BAAI/bge-small-en-v1.5` via `onnxruntime` + `tokenizers`) once while online so runtime stays fully offline:

```powershell
python bench/eval.py --download
```

Run GhostScreen:

```powershell
python main.py
```

Optional flags:

- `python main.py --relaxed` — cover only sensitive and stale regions.
- `python main.py --recordable` — skip capture exclusion and use a full shield while covered so the overlay can be screen-recorded safely.
- `python main.py --debug-metrics` — print detailed scan and overlay timings. Keep the terminal outside the monitored area when possible, since scrolling logs can trigger rescans.

Without the cached semantic model, classification falls back to a small UI allow-list (`Save`, `Cancel`, `Help`, etc.).

Strict mode also covers unknown text and non-text screen areas. Relaxed mode
keeps more of the screen visible, but OCR misses and unknown or misclassified
text can remain visible. Neither mode guarantees privacy. The first scan starts
with the whole screen stale and covered; regions become available as their scans
finish. Screen monitoring continues while OCR runs, and changed areas stay covered until
they are rescanned. Large or continuously changing regions may still cause a
large cover. The status panel displays `OCR: scanning…` during inference. A dead
scanner or an OCR job stalled for more than 60 seconds causes a full shield.

Demo pages (all obviously fake data, no external assets): `demo/bank.html`, `demo/chat.html`, `demo/news.html`, and `demo/notes.py`.

### Predetermined video simulation

The bank and chat demo pages also contain a visibly labelled **SIMULATION**
control. It covers preselected fake fields and messages; it does not use the
webcam, OCR, classifier, or GhostScreen's overlay. Describe it as a simulation
when recording or presenting it.

Serve the repository locally with `python -m http.server 5500 --bind 127.0.0.1`
and open `/demo/bank.html` and `/demo/chat.html` on that server. Click the cover
button or press **S** while the page is focused to toggle
the masks. Pages on the same local origin synchronize the toggle. The normal
GhostScreen application does not need to be running for this simulation.

## Hotkeys

| Shortcut | Action |
| --- | --- |
| `Ctrl+Alt+P` | Toggle panic shield (full cover until pressed again) |
| `Ctrl+Alt+Q` | Quit (works while covered) |
| `Ctrl+Alt+M` | Switch strict / relaxed mode |
| `Ctrl+Alt+S` | Pause or resume monitoring (full shield while paused) |

## Measured results

All numbers below were measured on `Intel(R) Core(TM) i5-10210U CPU @ 1.60GHz`, `1366x768` physical pixels, Windows, Python `3.12.10`.

### Classifier evaluation (`bench/eval.py`, 60 synthetic lines in `bench/data.jsonl`)

`safe_margin=0.05`, `sensitive_margin=0.04`, semantic model available (`True`):

| Mode | Precision | Recall | F1 | Sensitive marked `safe` | Public kept visible |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rules only | `1.000` | `0.175` | `0.298` (`tp=7 fp=0 fn=33`) | `0` | `0/20 (0.0%)` |
| Rules + semantic | `1.000` | `0.900` | `0.947` (`tp=36 fp=0 fn=4`) | `0` | `14/20 (70.0%)` |

The classifier numbers above were rechecked after the field-label and navigation
changes. The OCR and pipeline timings below are from the earlier OCR settings;
rerun the benchmarks to measure the current version on your machine.

### OCR timing spike (`spikes/ocr_spike.py`, 5 full-screen runs)

| Content density | Full-screen avg (ms) | Full-screen range (ms) | `640x360` crop (ms) |
| --- | ---: | ---: | ---: |
| `44` lines | `11847.2` | `9828.4–15790.4` | `4115.4` (`7` lines) |
| `135` lines | `25580.5` | `22187.4–31170.5` | `17544.8` (`39` lines) |

### Pipeline benchmark (`bench/perf.py --runs 2 --sample-seconds 2`)

Smoke-test run (`n=2` per stage, `150` OCR lines, webcam face input, semantic model available `True`):

| Metric | Median (ms) | Worst (ms) |
| --- | ---: | ---: |
| Face detection (YuNet) | `83.27` | `110.53` |
| Full-screen OCR (`1366x768`) | `25034.56` | `25217.38` |
| Changed-region OCR (`640x360`) | `6497.95` | `7828.01` |
| Classify (rules + semantic, fresh cache) | `4171.49` | `4258.69` |
| `cover_rects` (strict) | `0.8795` | `1.1550` |

| State (`2s` @ 30 Hz) | Avg CPU (%) | Peak CPU (%) | Avg RAM (MB) |
| --- | ---: | ---: | ---: |
| Idle (`SAFE`) | `41.5` | `41.5` | `487.6` |
| Covered (`THREAT`) | `3.1` | `3.1` | `487.6` |

To run the full 20-run / 60 s sample benchmark:

```powershell
python -u bench/perf.py
```

The status panel's face-to-UI number is not end-to-end activation latency; measure true latency by filming the screen and a second person externally.

## Known limits

- The laptop webcam has blind spots beside the user and below the camera. A person outside its view, or hidden behind your head, can see the screen without detection. A dark frame can indicate a covered lens, but not every obstruction can be detected.
- A photo or a face on a phone screen can trigger detection.
- The scanner polls the desktop. Screen changes can be visible briefly until the next capture and overlay update. Exact-pixel change detection reduces missed changes but can cause frequent shielding when a caret, animation, or video changes.
- OCR and classification can misread or misclassify text. Strict mode leaves unknown content covered, but cannot guarantee that content labelled safe is actually public. Relaxed mode covers detected sensitive and stale regions and can leave unknown or missed content visible.
- Screen monitoring and OCR run in separate threads. Changed regions are covered
  while awaiting OCR, and OCR results for regions that changed during inference
  are discarded. An OCR or capture failure, an unresponsive monitor, or an OCR job
  stalled for more than 60 seconds causes a full shield.
- OCR and model inference are synchronous native calls and cannot be interrupted
  by the scanner's stop event while in progress. The scanner can stop monitoring
  promptly, but an in-flight OCR daemon thread may continue until its call returns
  or the application exits; its result is not published after shutdown.
- Only one monitor and English text are targeted. Elevated prompts, the secure desktop, and exclusive full-screen apps may not be covered.
- If the app process exits or crashes, its overlay disappears.

## What we built during ForgeHacks

- **Camera & threat engine:** YuNet webcam thread (`vision/camera.py`), threat state machine (`core/threat.py`), rectangle-subtraction cover engine (`core/cover.py`), capture-excluded masked overlay (`overlay/window.py`, `overlay/win32.py`), global hotkeys and worker restart supervision (`core/workers.py`, `main.py`).
- **Screen & intelligence pipeline:** DPI-aware capture (`screen/capture.py`), RapidOCR wrapper (`screen/ocr.py`), 64x64 tile change detector (`screen/changes.py`), scanner thread with mid-OCR invalidation and heartbeat (`screen/scanner.py`), rule and context detectors (`intel/rules.py`), offline ONNX semantic classifier (`intel/semantic.py`, `intel/classify.py`).
- **UI, demos, and benchmarks:** non-activating status window (`ui/status.py`), four self-contained fake demo pages (`demo/`), classifier evaluator (`bench/eval.py`, `bench/data.jsonl`), performance benchmark (`bench/perf.py`), and 81+ unit tests (`tests/`).

## AI tools used

Code, tests, and documentation drafts were written with AI coding assistance and reviewed and run by the team.

## Third-party models and licences

- **YuNet** (`face_detection_yunet_2023mar.onnx`) — MIT License (`opencv/face_detection_yunet`).
- **RapidOCR** (`rapidocr-onnxruntime==1.4.4`) — Apache-2.0 License.
- **BAAI/bge-small-en-v1.5** (ONNX, loaded via `onnxruntime` + `tokenizers`) — MIT License.
- Runtime libraries: OpenCV, NumPy, mss, ONNX Runtime, Hugging Face `tokenizers`/`huggingface_hub`, PySide6, pynput, psutil, pytest.
