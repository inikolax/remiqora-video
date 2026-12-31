"""The studio's start: old «Видео → видео» inputs (v2v_*) leave ComfyUI's input folder, h3s_* and fresh files stay;
an ffmpeg older than 7 is said in the console and by the ffmpeg path in «Настройки». No GPU, no ffmpeg runs.

    .venv\\Scripts\\python.exe tools\\test_startup_checks.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import comfy_inputs, config, edit, main, models_page  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    print(("  ok  " if cond else "  FAIL ") + what)
    if not cond:
        failed += 1


tmp = Path(tempfile.mkdtemp())
old = time.time() - comfy_inputs.SWEEP_AGE - 3600
for name, age in (("v2v_old_k.mp4", old), ("v2v_new_k.mp4", None), ("h3s_old.png", old), ("other_old.png", old)):
    f = tmp / name
    f.write_bytes(b"x")
    if age:
        os.utime(f, (age, age))
real_input = config.COMFY_INPUT
config.COMFY_INPUT = tmp
try:
    n = main.sweep_v2v()
finally:
    config.COMFY_INPUT = real_input
left = sorted(p.name for p in tmp.iterdir())
ok(n == 1 and "v2v_old_k.mp4" not in left, "start: an old v2v_* input is removed")
ok({"v2v_new_k.mp4", "h3s_old.png", "other_old.png"} <= set(left), "start: a fresh v2v_*, h3s_* (own age) and foreign files stay")

# ffmpeg 6: a warning at start and on the settings row; ffmpeg 7 or a git build: nothing
real_major = edit._ffmpeg_major
for major, want in ((6, True), (7, False), (None, False)):
    edit._ffmpeg_major = lambda exe, m=major: m
    w = main.startup_warnings()
    ok(bool(w) == want and (not w or "ffmpeg 7" in w[0]), f"start: ffmpeg {major} -> warning {want}")
    row = next(r for r in models_page.tools_view() if r["key"] == "FFMPEG")
    ok(bool(row.get("problem")) == (want and row["ok"]), f"settings: ffmpeg {major} -> row problem {want and row['ok']}")
edit._ffmpeg_major = real_major

print("all passed" if not failed else f"{failed} FAILED")
sys.exit(1 if failed else 0)
