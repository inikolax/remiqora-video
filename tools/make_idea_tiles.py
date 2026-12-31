r"""Cuts an idea's loop and poster from a finished video for the home page (app/ideas.py).

Output <id>.mp4 (silent, H.264 yuv420p, 24 fps, 360 px high, CRF 27, +faststart) and <id>.webp (the frame at at+0.5 s).
Goes to data/ideas/ (the studio's own, private) or, with --ship, to app/idea_tiles/ (shipped with the app).

  .venv\Scripts\python.exe tools\make_idea_tiles.py --id roof-evening --src film.mp4 [--at 12] [--len 4] [--ship]
  .venv\Scripts\python.exe tools\make_idea_tiles.py --list
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config, ideas  # noqa: E402

HEIGHT = 360


def duration(src: Path) -> float:
    r = subprocess.run([config.FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(src)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise SystemExit(f"ffprobe could not read the duration of {src}: {r.stderr.strip()[-200:]}")


def run(cmd: list) -> None:
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("ffmpeg failed: " + r.stderr[-400:])


def make(iid: str, src: Path, at: float | None, length: float, out_dir: Path) -> None:
    total = duration(src)
    if at is None:
        at = total * 0.38
    at = max(0.0, min(at, total - length))   # the loop must fit into the video
    out_dir.mkdir(parents=True, exist_ok=True)
    scale = f"scale=-2:{HEIGHT}"
    run([config.FFMPEG, "-v", "error", "-y", "-ss", f"{at:.3f}", "-t", f"{length:.3f}", "-i", src, "-an",
         "-vf", f"fps=24,{scale},format=yuv420p", "-c:v", "libx264", "-crf", "27", "-preset", "slow",
         "-movflags", "+faststart", out_dir / f"{iid}.mp4"])
    run([config.FFMPEG, "-v", "error", "-y", "-ss", f"{at + 0.5:.3f}", "-i", src, "-frames:v", "1",
         "-vf", scale, "-c:v", "libwebp", "-quality", "80", out_dir / f"{iid}.webp"])
    print(f"{iid}: {out_dir} (from {at:.1f} s of {total:.1f} s)")


def listing() -> None:
    for x in ideas.IDEAS:
        have = []
        for label, base in (("own", ideas.OWN), ("shipped", ideas.TILES)):
            got = [e for e in (".webp", ".jpg", ".mp4") if (base / f"{x['id']}{e}").is_file()]
            have.append(f"{label}: {','.join(got) or '-'}")
        print(f"{x['id']:18} {x['kind']:6} {'; '.join(have)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--id")
    ap.add_argument("--src", type=Path)
    ap.add_argument("--at", type=float)
    ap.add_argument("--len", type=float, default=4.0)
    ap.add_argument("--ship", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        return listing()
    if a.id not in ideas.BY_ID:
        raise SystemExit("--id must be one of: " + ", ".join(ideas.BY_ID))
    if not a.src or not a.src.is_file():
        raise SystemExit("--src: a video file is required")
    make(a.id, a.src, a.at, a.len, ideas.TILES if a.ship else ideas.OWN)


if __name__ == "__main__":
    main()
