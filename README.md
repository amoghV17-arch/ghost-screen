# GhostScreen

GhostScreen is a Windows prototype that uses a webcam to detect another face and
cover screen content. It processes camera frames and screen text locally. The
tool reduces casual shoulder-surfing risk; it is not an operating-system security
boundary and cannot guarantee privacy.

Run from the project directory with the Python 3.12 environment activated:

```powershell
python main.py
```

The Python dependencies and model setup are described in the build plan. The
YuNet model must be present at `models/yunet.onnx`; the semantic model must be
cached before offline use. Without the semantic model, classification falls back
to a restrictive allowlist.

Shortcuts: Ctrl+Alt+P toggles the panic shield; Ctrl+Alt+Q quits; Ctrl+Alt+M
switches strict/relaxed mode; Ctrl+Alt+S pauses or resumes monitoring. Pause
shows a full shield. `python main.py --recordable` also uses a full shield while
covered, because the scanner cannot safely inspect beneath a recordable overlay.

## Known limitations

- The laptop webcam has blind spots beside the user and below the camera. A person
  outside its view can see the screen without detection. A dark frame can indicate
  a covered lens, but not every obstruction can be detected.
- The scanner polls the desktop. Screen changes can be visible until the next
  capture and overlay update. Exact-pixel change detection reduces missed changes
  but can cause frequent shielding when a caret, animation or video changes.
- OCR and classification can misread or misclassify text. Strict mode leaves
  unknown content covered, but it cannot guarantee that content labelled safe is
  actually public. Relaxed mode covers detected sensitive and stale regions and
  can leave unknown or missed content visible.
- The screen is fully shielded while OCR and classification are running because
  the scanner cannot poll during inference. If inference or capture stalls, a
  stale worker result also causes a full shield.
- OCR and model inference are synchronous native calls and cannot be interrupted
  by the scanner's stop event while a call is in progress. After the call returns,
  shutdown skips classification and publishing. The app waits up to three seconds
  for the scanner; an in-flight daemon thread may outlast that wait.
- Only one monitor and English text are targeted. Elevated prompts, secure desktop
  and exclusive full-screen apps may not be covered. If the app process exits or
  crashes, its overlay disappears.

Measure actual detection, activation and re-cover times on the target laptop;
the status panel's face-to-UI number is not end-to-end activation latency.
