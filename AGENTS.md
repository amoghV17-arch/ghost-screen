Project: GhostScreen, a Windows desktop privacy tool. Python 3.12.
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
