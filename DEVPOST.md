# GhostScreen — Devpost Write-Up Draft

## Inspiration
*(Rewrite this in your own words with one sentence about a moment you actually saw.)*

Existing privacy blur tools hide your entire screen when someone stands behind you. We wanted a local tool that defaults to hiding content, keeps obvious public text readable, and never sends screen data off the device.

## What it does
GhostScreen runs on Windows and watches the webcam for a second face. When a second person appears for 3 consecutive frames, it raises a capture-excluded, topmost overlay shaped around text lines judged safe.

- **Strict mode (default):** covers the whole screen minus lines classified as safe.
- **Relaxed mode (`--relaxed`):** covers sensitive lines plus changed/stale tiles.
- **Fail-closed:** camera failures, OCR errors, stale results, low-confidence OCR, or uncertain classifications stay covered.
- **Local only:** no network calls at runtime; screenshots, webcam frames, and recognised text are never written to disk or logs.
- **Hotkeys:** `Ctrl+Alt+P` (panic shield), `Ctrl+Alt+Q` (quit), `Ctrl+Alt+M` (strict/relaxed), `Ctrl+Alt+S` (pause/resume).

## How we built it
One Python 3.12 process runs three loops sharing only the latest snapshot:
1. **Camera thread:** OpenCV + YuNet (`face_detection_yunet_2023mar.onnx`) at ~12 fps feeding a 5-state threat machine (`SAFE`, `THREAT`, `RECOVERY`, `DEGRADED`, `PANIC`).
2. **Scanner thread:** `mss` captures physical pixels, a 64x64 tile diff detector immediately marks changed regions stale, and `rapidocr-onnxruntime==1.4.4` scans settled regions.
3. **Classifier:** Regex/Luhn rules + adjacent-label context (`intel/rules.py`), confidence gate (`< 0.8` -> unknown), and `BAAI/bge-small-en-v1.5` running locally via `onnxruntime` + `tokenizers` (`intel/semantic.py`).
4. **Qt main thread (30 Hz):** `core/cover.py` subtracts safe holes and renders the overlay via `QWidget.setMask` and `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`. A compact status panel (`ui/status.py`) shows only counts, categories, timings, and CPU/RAM.

## Measured results
Hardware: `Intel(R) Core(TM) i5-10210U CPU @ 1.60GHz`, `1366x768` physical pixels, Windows, Python `3.12.10`.

- **Classifier (`bench/eval.py`, 60 synthetic lines, `safe_margin=0.05`, `sensitive_margin=0.04`):**
  - Rules only: precision `1.000`, recall `0.175`, F1 `0.298`, sensitive marked safe `0`, public kept visible `0/20 (0.0%)`.
  - Rules + semantic: precision `1.000`, recall `0.900`, F1 `0.947`, sensitive marked safe `0`, public kept visible `11/20 (55.0%)`.
- **Pipeline smoke test (`bench/perf.py --runs 2 --sample-seconds 2`, `150` OCR lines, webcam face input):**
  - Face detection (YuNet): median `83.27 ms`, worst `110.53 ms`.
  - Full-screen OCR (`1366x768`): median `25034.56 ms`, worst `25217.38 ms`.
  - Changed-region OCR (`640x360`): median `6497.95 ms`, worst `7828.01 ms`.
  - Classify (rules + semantic, fresh cache): median `4171.49 ms`, worst `4258.69 ms`.
  - `cover_rects` (strict): median `0.8795 ms`, worst `1.1550 ms`.
  - RAM: `487.6 MB` average (idle and covered).

## Known limits
- Webcam blind spots beside the user and below the camera can miss onlookers; a photo or phone face can trigger false positives.
- Full-screen OCR is slow on CPU (~11.8 s to ~25.6 s depending on line count); changed-region scanning helps, and the screen stays shielded while OCR runs.
- OCR/classification can misread text. Strict mode reduces risk by defaulting to hidden, but is not an OS security boundary.
- One monitor, English text only; elevated prompts, secure desktop, and exclusive full-screen apps may not be covered.
- Windows Application Control on our test laptop blocked `fastembed`'s `mmh3` DLL, so we switched `intel/semantic.py` to run the same ONNX model directly with `onnxruntime` and `tokenizers`.

## AI tools & third-party models
- AI coding assistants were used to help draft code, tests, and documentation; all changes were reviewed and tested by the team.
- Models: YuNet (MIT), RapidOCR (Apache-2.0), `BAAI/bge-small-en-v1.5` (MIT).
