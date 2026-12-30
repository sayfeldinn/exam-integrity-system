# phone_detection

Detects a phone in the exam camera feed using a YOLO model (`yolo11n`), and
logs a violation to a local SQLite database after a few consecutive detections.

> Original contribution: PR #50 by **Jana Mostafa** (`@janamostafa317-ux`).
> Moved to a clean single-level `research/phone_detection/` folder, deps pinned,
> and camera backend made cross-platform at M0 close (PR #82). Still a research
> spike — not yet graduated to `services/cv-objects/`.

## Setup

```bash
python -m venv venv
source venv/bin/activate      # Linux/macOS
venv\Scripts\activate         # Windows
pip install -r requirements.txt
```

Download the YOLO weights file (`yolo11n.pt`) and place it directly in
this folder (or let Ultralytics download it on first run). It is not committed
to the repository (see `.gitignore` / root `.gitignore`).

## Run

```bash
python detect_live.py test-session-001
```

Press `q` in the video window to stop.

## Files

- `capture.py` — opens the camera and captures frames (DirectShow on Windows,
  default backend on Linux/macOS).
- `detector.py` — loads the YOLO model once and detects forbidden objects.
- `local_db.py` — local SQLite database for this feature's violations
  (`local_phone_detection.db`, created automatically, not committed).
- `detect_live.py` — runs detection every `PROCESS_EVERY_N_FRAMES` frames,
  draws a box around any detected phone, and logs a violation after
  `CONSECUTIVE_REQUIRED` consecutive detections.

## Notes

- `local_phone_detection.db`, `venv/`, `__pycache__/` and `*.pt` files are
  local-only and are not meant to be committed.
- Tune `CONFIDENCE_THRESHOLD`, `IMG_SIZE`, and `FORBIDDEN_CLASS_NAMES` in
  `detector.py`, and `PROCESS_EVERY_N_FRAMES` / `CONSECUTIVE_REQUIRED` in
  `detect_live.py`, based on testing.
- Graduation checklist: `research/README.md` (tests, cross-platform, Postgres
  migration, `services/api` schemas, Dockerfile).
