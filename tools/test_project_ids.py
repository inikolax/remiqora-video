"""Two projects made in the same second may draw the same four digits for their id: the second one draws again.
No GPU, no engine: python tools/test_project_ids.py"""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
from app import projects  # noqa: E402

fails = []


def ok(cond, name):
    print(("  ok  " if cond else "FAIL  ") + name)
    if not cond:
        fails.append(name)


class Clock:
    @staticmethod
    def now():
        return SimpleNamespace(strftime=lambda f: "20260101-000000", isoformat=lambda *a, **k: "2026-01-01T00:00:00", timestamp=lambda: 0.0)


with tempfile.TemporaryDirectory() as tmp:
    projects.folder = lambda pid: Path(tmp) / pid
    drawn = iter(["aaaa1", "aaaa2", "aaaa3", "bbbb1"])
    projects.datetime, projects.uuid = Clock, SimpleNamespace(uuid4=lambda: SimpleNamespace(hex=next(drawn)))
    a, b = projects._new_folder(), projects._new_folder()
    ok(a == "20260101-000000-aaaa", f"the first project's id ({a})")
    ok(b == "20260101-000000-bbbb", f"the taken id is drawn again till a free one ({b})")
    ok((Path(tmp) / a).is_dir() and (Path(tmp) / b).is_dir(), "both have their folders")

print("FAILED: " + str(len(fails)) if fails else "all ok")
sys.exit(1 if fails else 0)
