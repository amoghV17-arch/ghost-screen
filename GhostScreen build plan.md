# GhostScreen build plan

Dec 26, 2026

GhostScreen covers private content when a second face appears at the webcam, and keeps public content readable. Two people build it in 24 working hours and submit by 9:00 PM IST on Sunday, December 27.

## Scope and rules

| Fact | Value |
| --- | --- |
| Deadline | December 27, 12:00 PM ET (10:30 PM IST) |
| Judging, equal weights | Impact, technical and AI use, innovation, execution, presentation |
| Submit | GitHub repo, write-up, public demo video (3 minutes max) |
| Eligibility | Current students, teams of 1 to 4 |
| Target | Windows 10 build 19041 or later, one monitor, CPU only, 8 GB RAM |

Sources: [Devpost rules](https://forgehacks-december-2026.devpost.com/rules); the video length comes from a [third-party announcement](https://x.com/StudentOffersHQ/status/2133337627042385989), so confirm it on Devpost.

The build must do these things:

1. Detect a second face and react in under 500 ms after confirmation (target, to be measured).
2. Cover the screen except text judged safe (strict mode), or cover only text judged sensitive (relaxed mode).
3. Work over a browser, VS Code and Notepad without changing them.
4. Uncover about 1.5 s after the second person leaves.
5. Run with the internet off and never save screenshots or screen text.

Not in this build: face recognition, head pose, face tracking, weighted threat scores, SQLite, settings screens, multiple monitors. Some return under stretch goals.

## Architecture

One Python process runs a camera thread, a scanner thread and the Qt main thread. The threads share only the latest result from each side, with no queues to back up.

![Diagram: Two pipelines feed one engine that decides what to cover (GhostScreen architecture: camera and screen pipelines into the cover engine)](images/chart-95718956074b5979.png)

+ Camera thread · webcam, YuNet, 12 fps
+ Threat state · confirm, hold, recover
+ Capture and diff · mss, changed tiles
+ OCR and classify · RapidOCR, rules, embeddings
+ Cover engine (highlighted) · rectangles to hide, 30 Hz
+ Overlay window · hidden from screen capture
+ Capture never sees the overlay, so OCR keeps reading what is underneath.
+ Camera thread → Threat state
+ Capture and diff → OCR and classify
+ Threat state → Cover engine
+ OCR and classify → Cover engine
+ Cover engine → Overlay window

### One rule for what gets covered

```
strict:  cover = whole screen - rectangles judged safe
relaxed: cover = sensitive rectangles + changed tiles not yet rescanned
```

Strict is the default. If OCR misses a line, it stays covered. When a tile changes, any safe rectangle touching it is dropped, so new content starts hidden. There is still a gap of up to one polling interval (about 100 ms) before a change is noticed.

The overlay is one opaque, frameless, topmost window shaped with `QWidget.setMask`. Uncovered areas are outside the window, so clicks pass through them. No per-pixel transparency is needed.

### Threat states

| State | Enters when | Screen |
| --- | --- | --- |
| SAFE | 1 or 0 faces | Visible, scanner keeps the cache warm |
| THREAT | 2+ faces for 3 frames in a row | Covered |
| RECOVERY | Faces drop to 1 while covered | Still covered for 1.5 s, then SAFE |
| DEGRADED | Camera fails for 1 s | Covered, status says why |
| PANIC | Ctrl+Alt+P | Fully covered until pressed again |

### Stack

| Part | Choice | Why |
| --- | --- | --- |
| Language | Python 3.11 | RapidOCR 1.4.4 needs Python below 3.13 |
| Faces | YuNet through `cv2.FaceDetectorYN` | About 230 KB, MIT, finds faces down to about 10 px |
| Capture | `mss` | Simple, returns physical pixels |
| OCR | `rapidocr-onnxruntime` 1.4.4 | Offline, returns boxes and scores |
| Semantic model | `bge-small-en-v1.5` through `fastembed` | Small, CPU, no training |
| Overlay and UI | PySide6 plus `ctypes` | One toolkit for both |
| Hotkeys | `pynput` | Global shortcuts without admin rights |
| Tests | `pytest` |  |

References: [YuNet model card](https://huggingface.co/opencv/face_detection_yunet/blob/main/README.md), [RapidOCR on PyPI](https://pypi.org/project/rapidocr-onnxruntime/), [SetWindowDisplayAffinity](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity).

## Setup and shared files

Do this together in the first 30 minutes, push it to a public GitHub repo, then split.

```
ghostscreen/
  AGENTS.md           rules for coding agents
  requirements.txt
  main.py             wiring only (A owns it)
  core/contracts.py   shared types (change only together)
  core/threat.py      A
  core/cover.py       A
  vision/camera.py    A
  overlay/window.py   A
  overlay/win32.py    A
  screen/capture.py   B
  screen/changes.py   B
  screen/ocr.py       B
  screen/scanner.py   B
  intel/rules.py      B
  intel/semantic.py   B
  intel/classify.py   B
  ui/status.py        B
  demo/*.html         B
  bench/              B
  tests/              both
  models/             downloaded, not committed
```

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
mkdir models
curl.exe -L -o models\yunet.onnx https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx
```

requirements.txt:

```
opencv-python>=4.10,<5
numpy
mss
rapidocr-onnxruntime==1.4.4
fastembed
PySide6
pynput
psutil
pytest
```

After the first good install, run `pip freeze > requirements.lock` so both laptops match. Run the semantic model once while online so it is cached before the offline demo.

### core/contracts.py

```python
from dataclasses import dataclass, field

@dataclass(frozen=True)
class Rect:            # physical pixels, primary monitor, origin top-left
    x: int
    y: int
    w: int
    h: int

@dataclass(frozen=True)
class FaceState:
    ts: float          # time.monotonic()
    count: int
    healthy: bool      # False if the camera read failed

@dataclass(frozen=True)
class ScanResult:
    ts: float
    safe: tuple[Rect, ...] = ()
    sensitive: tuple[Rect, ...] = ()
    stale: tuple[Rect, ...] = ()     # changed, not yet rescanned
    categories: dict = field(default_factory=dict)  # name -> count, no text
    ocr_ms: float = 0.0
    ok: bool = True

# Camera thread calls on_face(FaceState).
# Scanner thread calls on_scan(ScanResult).
# Both callbacks only store the latest value. The Qt timer reads it.
```

### AGENTS.md

Every prompt below assumes the agent has read this file.

```
Project: GhostScreen, a Windows desktop privacy tool. Python 3.11.
When a second face appears at the webcam, an overlay covers the screen
except text judged safe.

Rules:
- Shared types are in core/contracts.py. Do not change them without asking.
- Edit only the files named in the task.
- All processing is local. No network calls at runtime.
- Never write screenshots, webcam frames or recognised text to disk or logs.
  Log counts, categories and timings only. Never print OCR text in exceptions.
- Fail closed: if unsure or something errors during a threat, cover more.
- No work on the Qt main thread that takes over 10 ms.
- All coordinates in contracts are physical pixels.
- Keep it small. No plugin systems, no config framework.
- Add pytest tests for pure logic. Run them before saying you are done.
- Finish by telling me how to verify the result by hand.
```

## Timeline and team split

Person A owns the camera, the overlay and the wiring. Person B owns everything that reads the screen, plus the status window and demo pages. Pick roles by who knows Windows APIs better (that one is A). Times are IST and can shift, but keep the checkpoints in order.

| Hours | Clock | Person A | Person B |
| --- | --- | --- | --- |
| 0 to 2 | Sat 09:00 | M0 together, then A1 overlay spike | M0 together, then B1 OCR spike |
| 2 to 4 | Sat 11:00 | A2 camera and threat state | B2 change detection and scanner |
| 4 to 8 | Sat 14:00 | A3 cover engine and overlay | B3 rules, then B4 semantic model |
| 8 to 12 | Sat 19:00 | J1 integration | J1 integration |
| 12 to 16 | Sun 08:00 | A4 hotkeys and failures | B5 demo pages, B6 status window |
| 16 to 20 | Sun 13:00 | J2 hardening and tests | J3 benchmarks and README |
| 20 to 24 | Sun 17:30 | J4 record and edit video | J4 write-up and Devpost |

### Checkpoints

| By | Must be true | If not |
| --- | --- | --- |
| Hour 2 | Overlay shows, is absent from an `mss` grab, and OCR time is known | Use the fallbacks listed under A1 and B1 |
| Hour 4 | Second face flips state to THREAT; scanner prints rectangle counts | Drop RECOVERY polish, keep going |
| Hour 8 | Overlay follows fake scan results; rules classify test lines | Cut the semantic model to 2 hours at most |
| Hour 12 | Full loop works in a browser | Stop all features until it does |
| Hour 16 | Works in VS Code and Notepad, scroll is handled, **feature freeze** | Demo only the apps that work |
| Hour 20 | Numbers measured, README done, draft submitted on Devpost | Submit what exists, then improve |
| Hour 24 | Final video and submission in by 21:00 Sunday | 90 minutes of buffer remain |

Commit to `main` in small pieces. Because each file has one owner, conflicts should be rare. Test on both laptops at hours 4, 12 and 16. Sleep on Saturday night; the schedule assumes it.

## Milestone prompts

Paste one prompt at a time into your coding agent from the repo root. Check the “done when” line yourself before committing.

### M0: scaffold (both, 30 minutes)

```
Read AGENTS.md. Create the repo layout below with empty modules, requirements.txt,
.gitignore (ignore .venv, models/, *.png, *.jpg, *.log), and core/contracts.py
exactly as I paste it. main.py should only print "GhostScreen" for now.
[paste the file tree, requirements.txt and contracts.py]
```

Done when both laptops can run `python main.py` and `import cv2, mss, rapidocr_onnxruntime, PySide6` works.

### A1: overlay spike (hours 0 to 2)

```
Read AGENTS.md. Write overlay/win32.py and overlay/window.py.

overlay/win32.py: exclude_from_capture(hwnd) calls SetWindowDisplayAffinity with
WDA_EXCLUDEFROMCAPTURE (0x11) through ctypes, then reads it back with
GetWindowDisplayAffinity and returns True only if it stuck. Set argtypes.

overlay/window.py: class Overlay(QWidget): frameless, always on top, Tool window,
never takes focus (WindowDoesNotAcceptFocus, WA_ShowWithoutActivating), solid
dark fill (not translucent) with a small "Protected by GhostScreen" label.
Method set_cover(rects: list[Rect]) takes PHYSICAL pixels, converts to Qt logical
pixels using the primary screen devicePixelRatio (round outward), and applies
them with setMask(QRegion). An empty list hides the window.

Add spikes/overlay_spike.py: cover the screen with two holes, grab the screen
with mss after 1 s, save ONLY in this spike to spikes/out.png, and print the
read-back affinity and devicePixelRatio. Quit after 8 s.
```

Done when the holes click through, `out.png` shows the desktop without the overlay, and the rectangles line up at 100% and 150% scaling. If `out.png` shows the overlay or a black area, try one plain window per rectangle. If that fails too, run relaxed mode and pause the scanner while covered.

### B1: capture and OCR spike (hours 0 to 2)

```
Read AGENTS.md. Write screen/capture.py and screen/ocr.py.

capture.py: class Capture with grab() -> numpy BGR array of the primary monitor
in physical pixels using mss. Call SetProcessDpiAwareness(2) once at import.
Create the mss instance in the thread that uses it.

ocr.py: class Ocr with read(img, origin=(0,0)) -> list of (Rect, text, conf),
using rapidocr_onnxruntime.RapidOCR. It returns result, elapse; each item is
[4-point box, text, score]; result can be None. Turn boxes into axis-aligned
Rects offset by origin.

spikes/ocr_spike.py: time full-screen OCR 5 times, then OCR on a 640x360 crop,
then downscale factors 1.0, 0.75, 0.5. Print times and line counts, never text.
```

Done when you know the real OCR time on the slower laptop. If full screen takes over 2 s, rely on changed-region OCR and use the largest downscale that still reads 12 px text.

### A2: camera and threat state (hours 2 to 4)

```
Read AGENTS.md. Write vision/camera.py and core/threat.py.

camera.py: class CameraThread(threading.Thread) reads the webcam with OpenCV
(CAP_DSHOW), resizes to width 640, runs cv2.FaceDetectorYN with
models/yunet.onnx (score threshold 0.6, call setInputSize), at about 12 fps.
Calls on_face(FaceState). A failed read reports healthy=False and retries.

threat.py: pure class ThreatMachine with update(face: FaceState, now) -> state.
States SAFE, THREAT, RECOVERY, DEGRADED, PANIC. Rules: 2+ faces in 3 consecutive
frames -> THREAT. While covered, faces <= 1 -> RECOVERY; 1.5 s without 2+ faces
-> SAFE; a second face during RECOVERY -> THREAT at once. Unhealthy or no new
frame for 1 s -> DEGRADED. toggle_panic() enters and leaves PANIC.
No threads or OpenCV in threat.py. Test every transition with fake timestamps.

Add spikes/camera_debug.py showing the live frame with boxes and the state.
```

Done when tests pass and a teammate standing at a realistic distance behind you is detected. Note the maximum distance for the README.

### B2: change detection and scanner (hours 2 to 4)

```
Read AGENTS.md. Write screen/changes.py and screen/scanner.py.

changes.py: pure class ChangeDetector. Split the frame into 64x64 tiles, compare
grayscale with the previous frame, return rects of changed tiles merged into
larger boxes. Ignore tiny differences such as a blinking caret. Tunable threshold.

scanner.py: class Scanner(threading.Thread). Grab at 10 Hz. When tiles change:
immediately drop every cached safe rect that touches them, add them to stale,
and publish a ScanResult right away, BEFORE running OCR. Then, once the region
has been still for 150 ms, OCR its bounding box (with some padding), classify
with a function classify(lines) -> list[(Rect, label, category)] passed into the
constructor, update the cache, clear stale and publish again. On a foreground
window change, drop everything and rescan the full screen. If pixels changed
while OCR was running, discard the result for those tiles.
The overlay is excluded from capture, so scan even while covered.
Ignore any rect passed to set_ignore() (our own status window).
When the screen is still and the cache is current, republish the last result
with a fresh ts every 1 s as a heartbeat.
Any exception: publish ScanResult(ok=False) with no safe rects, log the
exception type only, and keep running.
Use a fake classify that marks everything "unknown" for now.
```

Done when tests pass, and scrolling a page publishes a result with stale tiles within about 150 ms.

### A3: cover engine and overlay control (hours 4 to 8)

```
Read AGENTS.md. Write core/cover.py and wire main.py.

cover.py: pure function cover_rects(state, scan, screen: Rect, strict: bool)
-> list[Rect].
- SAFE: empty.
- PANIC: the full screen.
- DEGRADED: full screen.
- THREAT or RECOVERY with scan None, not ok, or older than 3 s: full screen.
- strict: screen minus the union of scan.safe (shrink each safe rect by 2 px),
  and always include sensitive and stale.
- relaxed: union of sensitive (padded 8 px) and stale.
Note: a still screen produces no new scans, so the scanner sends a heartbeat
result every 1 s; treat that as the timestamp.
Implement rectangle subtraction without new dependencies (QRegion is fine if you
keep the function testable). Test overlaps, empty lists and edge rects.

main.py: start CameraThread and Scanner, store latest values under a lock, run a
QTimer at 30 Hz that updates ThreatMachine, computes the cover and calls
Overlay.set_cover only when it changes. If Scanner is not ready, use a fake one
that returns two hard-coded safe rects. Add --relaxed and --recordable flags.
--recordable skips capture exclusion and freezes scan updates while covered.
Exit with an error if exclude_from_capture fails and --recordable was not given.
```

Done when a second face covers the screen except the two test holes, and it uncovers by itself. Also tell B to add the 1 s heartbeat to the scanner.

### B3: rule detectors (hours 4 to 6)

```
Read AGENTS.md. Write intel/rules.py and tests.

detect(text) -> category or None, for: email, Indian and international phone,
card number with Luhn check, Aadhaar-like 12 digits, PAN, API keys (sk-, AKIA,
ghp_, AIza), JWT, database URL with password, private key header, password/OTP/
PIN only with a nearby label, account balance or rupee/dollar amount with a
financial word. Tolerate OCR noise such as extra spaces inside keys.
A six-digit number with no label must return None.

Also context(lines) that takes (Rect, text, conf) and marks as sensitive the
value on the same row as, or directly below, a label like "password" or
"balance". Use only fake data in tests.
```

Done when at least 20 positive and 10 negative test strings pass.

### B4: semantic classifier (hours 6 to 8)

```
Read AGENTS.md. Write intel/semantic.py and intel/classify.py.

semantic.py: use fastembed TextEmbedding("BAAI/bge-small-en-v1.5"). Keep about
15 example sentences per class in a plain dict: public (news, documentation,
menus, button labels), private_chat, financial, medical, business_confidential,
credentials. Score a text by cosine similarity to the closest examples of each
class. Join neighbouring lines into paragraphs first. Cache by text hash in
memory. score(texts) -> list of (label, category, margin).

classify.py: classify(lines) -> list[(Rect, label, category)]:
1. any rules or context hit -> sensitive;
2. else if OCR conf < 0.8 -> unknown;
3. else semantic: safe only if public wins by a margin (make it a constant);
   sensitive if a private class wins by the margin; otherwise unknown.
If the model fails to load, nothing is safe except rule-free UI words from a
small allow list.
Plug classify into Scanner.

bench/data.jsonl: 60 synthetic lines, {text, label, category}, not reusing the
example sentences. bench/eval.py prints precision, recall and F1 for rules only
and for rules plus semantic, and counts sensitive lines wrongly marked safe.
```

Done when zero sensitive benchmark lines come out as safe, or you have raised the margin until they don’t. Then check how much public text stays visible.

### J1: integration (hours 8 to 12, both at one screen)

```
Read AGENTS.md. Connect Scanner and classify to main.py, replacing all fakes.
Then add timing logs (numbers only): face confirmed -> overlay shown, screen
change -> re-cover, OCR time, rectangles per scan. Find and fix, in order:
misaligned rectangles, flicker, covers that never clear, UI thread stalls.
Do not add features. Explain each fix in one line.
```

Done when the loop works five times in a row on a browser page.

### A4: hotkeys and failures (hours 12 to 16)

```
Read AGENTS.md. Add global hotkeys with pynput: Ctrl+Alt+P panic shield,
Ctrl+Alt+Q quit, Ctrl+Alt+M switch strict/relaxed, Ctrl+Alt+S pause monitoring.
The quit key must work while the whole screen is covered. Re-assert topmost
every 500 ms while covered. If the camera or scanner thread dies, restart it once
and stay covered until it reports healthy. Release the webcam on exit.
```

Done when unplugging or blocking the camera covers the screen and Ctrl+Alt+Q always gets you out.

### B5: demo pages (hours 12 to 14)

```
Make demo/bank.html, demo/chat.html, demo/notes.py (fake code with a fake API key
and database URL) and demo/news.html. Self-contained, no external assets, all data
obviously fake, body text at least 16 px, high contrast. Each page mixes public
paragraphs with private fields so selective covering is easy to see.
```

### B6: status window (hours 14 to 16)

```
Read AGENTS.md. Write ui/status.py: a small PySide6 always-on-top window showing
state (colour and word), face count, mode, safe and sensitive rect counts,
categories, last OCR ms, last activation ms, CPU and RAM (psutil), and
"Processing: on this device". Never show recognised text. Its rectangle is passed
to Scanner.set_ignore and left uncovered by the overlay.
```

## Testing and failure handling

These 15 checks must pass before you record. Run them at hour 16 and again before submitting.

| # | Check | Pass when |
| --- | --- | --- |
| 1 | Owner alone for 5 minutes, moving around | No cover |
| 2 | Second person approaches | Covered |
| 3 | Second person leaves | Uncovers once, no flicker |
| 4 | Quick walk past | Behaviour is the same every time |
| 5 | Fake password, API key and balance | All stay covered |
| 6 | Public news paragraph | Stays readable |
| 7 | Scroll during a threat | New content arrives covered |
| 8 | Switch from browser to VS Code during a threat | Everything covers, then safe text reappears |
| 9 | Scaling at 100% and your normal setting | Rectangles line up |
| 10 | Camera blocked or taken by another app | Covered, status says degraded |
| 11 | Kill the OCR (throw on purpose) | Nothing marked safe |
| 12 | Panic and quit keys | Work while covered |
| 13 | Wi-Fi off | Everything still works |
| 14 | Search repo folder and logs after a run | No screenshots, no recognised text |
| 15 | 30 minute run | No crash, memory roughly flat |

### J2: hardening (person A, hours 16 to 20)

```
Read AGENTS.md. Review the code for any path that leaves sensitive content
uncovered during THREAT: startup before the first scan, thread exceptions, stale
results, rounding at rect edges, mode switching, foreground window changes, OCR
results arriving after the screen changed. Write a failing test for each real
gap, then fix it. List anything you cannot fix so it goes in the README.
```

### J3: benchmarks (person B, hours 16 to 18)

```
Read AGENTS.md. Write bench/perf.py, which reports median and worst of 20 runs:
face detection ms, full-screen OCR ms, changed-region OCR ms, classify ms,
cover_rects ms. Add an idle and covered CPU/RAM sample over 60 s. Print a markdown
table with the CPU model and screen resolution. Do not invent or round up.
```

Measure true activation latency by filming the screen and a second person with a phone at 60 fps, then counting frames from the face appearing to the cover. Do it 10 times. That number includes camera delay, which the logs miss.

### Known limits, to state openly

- Testing with the built-in laptop webcam confirmed blind spots beside the user and below the camera, even after repositioning. Someone there can see the screen without being detected.
- Prioritize the global panic shield (Ctrl+Alt+P) for a manual response. It depends on the user noticing the person and does not provide automatic protection.
- Someone outside the camera view, or hidden behind your head, is not detected.
- A photo or a face on a phone screen can trigger it.
- There is a short gap after a screen change before it re-covers.
- Elevated prompts, the secure desktop and exclusive full-screen apps may not be covered.
- One monitor, English text.
- If the process dies, the cover disappears.

## Demo and submission

Pitch: “Privacy blurs hide your whole screen. GhostScreen keeps it usable and hides what it can’t prove is safe.”

Film the screen with a phone or second camera, because the overlay does not show up in screen recorders.

| Time | Show |
| --- | --- |
| 0:00 to 0:20 | A person in a shared space with a bank page open, someone behind them |
| 0:20 to 0:50 | Second person arrives; private fields cover, news stays readable |
| 0:50 to 1:20 | Switch to VS Code; the fake API key and database URL are covered |
| 1:20 to 1:40 | Scroll during the threat; new lines arrive covered |
| 1:40 to 1:55 | Person leaves; screen returns |
| 1:55 to 2:10 | Wi-Fi off, run it again |
| 2:10 to 2:40 | Pipeline diagram and your measured numbers |
| 2:40 to 2:55 | Limits and what comes next |

### Likely judge questions

| Question | Answer |
| --- | --- |
| Blur apps already exist. What is new? | They hide whole screens, tabs or listed apps. This decides region by region, in any window, and defaults to hidden. Don’t claim to be first. |
| Where is the AI? | Face detection, neural OCR and an embedding classifier, all local. Show the rules-only versus hybrid numbers. |
| What if OCR misses a secret? | In strict mode unread text is never uncovered. A misread line classed as public is still possible. |
| Is this secure? | It lowers the risk of casual shoulder surfing. It is not an OS security boundary. |
| Why not a physical privacy filter? | A filter narrows side angles but not someone directly behind you, and it can’t tell secrets from news. |

### J4: README and write-up (both)

```
Read the code and bench output. Draft README.md and a Devpost write-up: problem,
what it does, how it works (one diagram), setup, hotkeys, measured results with
hardware and sample size, known limits, what we built during ForgeHacks, AI tools
used to write code, third-party models and licences. Use only numbers in the bench
output. Plain language, short sentences, no marketing words.
```

Rewrite the problem paragraph in your own words. A sentence about a moment you actually saw will do more than anything the agent writes.

### Submission checklist

- [ ] Public repo, commits dated during the event
- [ ] README with setup steps tested on the second laptop
- [ ] Video public, under 3 minutes, checked in a private browser window
- [ ] Devpost: AI + Cybersecurity track, both members listed
- [ ] Draft saved by hour 20, final by 21:00 IST Sunday

## Stretch goals

Start these only if all 15 checks pass and the draft is submitted. Take them in order, one branch each, and drop any that isn’t finished two hours before the deadline.

| # | Feature | Time | Owner |
| --- | --- | --- | --- |
| 1 | Full shield when you leave the desk (0 faces for 5 s) | 30 min | A |
| 2 | Tray icon with pause, mode and quit | 45 min | B |
| 3 | Always-strict list of apps by window title | 1 h | B |
| 4 | Ignore onlookers facing away, estimated from YuNet’s eye and nose points | 1.5 h | A |
| 5 | Privacy history: time, categories and counts only | 1 h | B |
| 6 | Draw your own always-covered region | 1.5 h | A |
| 7 | Recognise the owner with OpenCV’s SFace, opt-in | 3 h | A |

Prompt for any of them:

```
Read AGENTS.md. Add [feature] as a small change that can be switched off with a
flag. Do not alter existing behaviour when the flag is off. Add tests for the
logic and list the files you touched. Stop if it needs a change to contracts.py
and tell me why.
```

