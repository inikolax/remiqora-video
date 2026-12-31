"""«Выпуск» (app/publish.py) on temp folders: the finished video of a storyboard and of a canvas, the words (the filter,
the writer with a stand-in), the cover, the phone copy, the loudness, stale marks when the video changes, and that
opening the screen writes nothing. ffmpeg on the CPU; no GPU, no model.

    .venv\\Scripts\\python.exe tools\\test_publish.py
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI  # noqa: E402

from app import config  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="test_publish_"))
config.DATA_DIR = tmp / "data"

from app import jobs, projects, publish, song  # noqa: E402

projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
song.SONGS = tmp / "songs"

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def video(path: Path, seconds: int = 4, gain: str = "-30dB", size: str = "540x960", audio: bool = True) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    args = [config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=24:duration={seconds}"]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-af", f"volume={gain}", "-c:a", "aac"]
    args += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-shortest", str(path)]
    subprocess.run(args, check=True)
    return path


def snapshot(d: Path) -> dict:
    return {str(p.relative_to(d)): (p.stat().st_size, p.stat().st_mtime_ns) for p in d.rglob("*") if p.is_file()}


app = FastAPI()
app.include_router(publish.router)


class Http:
    """A request straight into the ASGI app (the test client needs a package the studio does not ship)."""

    def request(self, method: str, url: str, json_body=None):
        path, _, query = url.partition("?")
        body = b"" if json_body is None else json.dumps(json_body).encode()
        sent: list[dict] = []

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        async def send(m):
            sent.append(m)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": path,
                 "raw_path": path.encode(), "query_string": query.encode(), "headers": [(b"content-type", b"application/json")],
                 "scheme": "http", "server": ("test", 80), "client": ("test", 1), "root_path": ""}
        asyncio.run(app(scope, receive, send))
        status = next(m["status"] for m in sent if m["type"] == "http.response.start")
        data = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return SimpleNamespace(status_code=status, json=lambda: json.loads(data))

    def get(self, url):
        return self.request("GET", url)

    def post(self, url, json=None):
        return self.request("POST", url, json)

    def put(self, url, json=None):
        return self.request("PUT", url, json)

    def delete(self, url):
        return self.request("DELETE", url)


http = Http()


def wait(pid: str, what: str, node: str = "") -> dict:
    t0 = time.time()
    while time.time() - t0 < 90:
        v = http.get(f"/api/projects/{pid}/release{node}").json()
        if what not in v["busy"]:
            return v
        time.sleep(0.2)
    raise AssertionError(f"{what} did not end")


def storyboard() -> str:
    proj = projects.create({"aspect": "9:16"})
    pid = proj["id"]
    proj["name"] = "Ночной город"
    proj["plan"] = {"idea": "Девушка идёт по ночному городу", "title_ru": "Огни", "scenes": [{"id": "a", "ru": "Неон и дождь"}], "mode": "one"}
    projects.save(proj)
    return pid


def set_render(pid: str, name: str) -> None:
    projects.update(pid, lambda p: p.update(renders={"draft": {"finished": time.time(), "video": name, "shots": []}}))


print("no video yet")
pid = storyboard()
v = http.get(f"/api/projects/{pid}/release").json()
ok(v["video"] is None and v["copy"]["title"] == "" and v["cover"] is None, "an empty view")
ok(http.post(f"/api/projects/{pid}/release/cover", json={"at": 1}).status_code == 400, "no cover without a video")
ok(http.get("/api/projects/nope-nope/release").status_code == 404, "no such project")
ok(not (projects.folder(pid) / "release").exists(), "nothing made by opening")

print("a storyboard's video")
folder = projects.folder(pid)
video(folder / "video_draft.mp4")
set_render(pid, "video_draft.mp4")
before = snapshot(folder)
v = http.get(f"/api/projects/{pid}/release").json()
ok(v["video"]["file"] == "video_draft.mp4" and v["video"]["width"] == 540 and v["video"]["codec"] == "h264" and v["video"]["height"] == 960 and 3.9 < v["video"]["seconds"] < 4.2, "the video is found and probed")
ok(v["marks"] and all(0 <= m["at"] < 4.2 for m in v["marks"]), "frames to suggest, inside the video")
l = http.get(f"/api/projects/{pid}/release/loudness").json()
ok(l["has_sound"] and l["lufs"] < -25, f"the loudness is measured ({l.get('lufs')} LUFS)")
ok(snapshot(folder) == before, "opening and measuring write nothing")

print("the words")
r = http.put(f"/api/projects/{pid}/release/copy", json={"title": "Огни", "description": "Ночь", "hashtags": "#acid #city"}).json()
ok(r["removed"] and r["copy"]["hashtags"] == "#city" and r["copy"]["stale"] is None, "saved, the drug hint cut")
ok(http.put(f"/api/projects/{pid}/release/copy", json={"title": "x" * 200}).status_code == 422, "a too long title is refused")
ok("Девушка идёт" in publish.facts(projects.load(pid)) and "Неон и дождь" in publish.facts(projects.load(pid)), "the writer's facts are the project's own")
ok(publish.tidy({"title": " T ", "description": "d", "hashtags": ["Night City", "#neon!", "neon", "acid"]})["hashtags"] == "#NightCity #neon", "hashtags tidied")


@contextlib.asynccontextmanager
async def fake_session(_model=None):
    async def chat_json(system, user, schema, **kw):
        assert "Девушка идёт" in user
        return {"title": "Новое название", "description": "Описание", "hashtags": ["neon"]}
    yield SimpleNamespace(chat_json=chat_json)


publish.llm.session = fake_session
publish.llm.find = lambda _m=None: SimpleNamespace(id="m", name="stub")


def run_writer() -> None:
    job = next(j for j in jobs.JOBS.values() if j.kind == "release" and j.status == "queued")
    job.status = "running"
    job.result = asyncio.run(jobs._tasks[job.id](job))
    job.status = "done"


r = http.post(f"/api/projects/{pid}/release/suggest", json={}).json()
ok("suggest" in r["busy"], "the writer is a queue job")
ok(http.post(f"/api/projects/{pid}/release/suggest", json={}).status_code == 409, "one writer job per video")
run_writer()
r = http.get(f"/api/projects/{pid}/release").json()
ok(r["copy"]["title"] == "Огни" and r["copy"]["suggestion"]["title"] == "Новое название", "typed words stay, the writer's lie beside")
r = http.delete(f"/api/projects/{pid}/release/suggestion").json()
ok(r["copy"]["suggestion"] is None, "the suggestion is dismissed")
http.put(f"/api/projects/{pid}/release/copy", json={})
http.post(f"/api/projects/{pid}/release/suggest", json={})
run_writer()
r = http.get(f"/api/projects/{pid}/release").json()
ok(r["copy"]["title"] == "Новое название" and r["copy"]["hashtags"] == "#neon", "empty fields are filled")

print("the files")
r = http.post(f"/api/projects/{pid}/release/cover", json={"at": 99}).json()
ok(r["cover"] and r["cover"]["at"] < 4 and r["cover"]["stale"] is None, "the cover (a second past the end is pulled in)")
ok((folder / "release" / "cover.png").stat().st_size > 1000, "cover.png is written")
r = http.post(f"/api/projects/{pid}/release/phone", json={"max_mb": 8}).json()
ok(http.post(f"/api/projects/{pid}/release/loudness").status_code in (200, 409), "one file at a time")
r = wait(pid, "phone")
ok(r["phone"] and r["phone"]["size_mb"] <= 8 and r["phone"]["from"] == "original" and not r["phone"]["stale"], "the phone copy within its size")
ok(http.post(f"/api/projects/{pid}/release/phone", json={"max_mb": 1}).status_code == 422, "the size has limits")
wait(pid, "loud")
size = (folder / "video_draft.mp4").stat()
http.post(f"/api/projects/{pid}/release/loudness")
r = wait(pid, "loud")
ok(r["loud"] and r["loud"]["from"] < -25 and abs(r["loud"]["to"] + 14) <= 1.6, f"evened to about -14 ({r['loud'] and r['loud']['to']})")
ok((folder / "video_draft.mp4").stat().st_mtime_ns == size.st_mtime_ns, "the original is not touched")
ok(r["phone"]["stale"] == {"reason": "loud", "file": None}, "the copy made before is stale")
http.post(f"/api/projects/{pid}/release/phone", json={})
r = wait(pid, "phone")
ok(r["phone"]["from"] == "loud" and not r["phone"]["stale"], "made again from the evened file")
ok(publish.projects._video_url(projects.load(pid)).endswith("/video_draft.mp4"), "the project's video is still the original")

print("the video changes")
time.sleep(0.05)
video(folder / "video_draft.mp4", seconds=5)
r = http.get(f"/api/projects/{pid}/release").json()
ok(all(r[k]["stale"]["reason"] == "remade" for k in ("cover", "phone", "loud")) and r["copy"]["stale"]["reason"] == "remade", "everything is stale: made again")
video(folder / "video_final.mp4")
set_render(pid, "video_final.mp4")
r = http.get(f"/api/projects/{pid}/release").json()
ok(r["cover"]["stale"] == {"reason": "other", "file": "video_draft.mp4"}, "stale: another file is the video now")
r = http.put(f"/api/projects/{pid}/release/copy", json={k: r["copy"][k] for k in publish.FIELDS}).json()
ok(r["copy"]["stale"] is None, "«the words still fit»")

print("silence and failure")
video(folder / "video_mute.mp4", audio=False)
set_render(pid, "video_mute.mp4")
ok(http.get(f"/api/projects/{pid}/release/loudness").json()["has_sound"] is False, "no sound is said")
http.post(f"/api/projects/{pid}/release/loudness")
r = wait(pid, "loud")
ok(r["errors"].get("loud"), "evening a silent video fails with words")
publish.MAX_SECONDS = 1
ok(http.post(f"/api/projects/{pid}/release/phone", json={}).status_code == 400, "a too long video is refused")
publish.MAX_SECONDS = 20 * 60

print("a canvas")
g = projects.create({"aspect": "9:16"})
gid = g["id"]
projects.update(gid, lambda p: p.update(type="graph", name="Холст"))
gf = projects.folder(gid)
graph_doc = {"rev": 1, "edges": [], "nodes": [{"id": "out1", "type": "output", "position": {"x": 0, "y": 0},
                                              "data": {"publish": "Клип #techno", "cover_at": 2.5}}]}
(gf / "graph.json").write_text(json.dumps(graph_doc), encoding="utf-8")
ok(http.get(f"/api/projects/{gid}/release").json()["video"] is None, "no output yet")
video(gf / "out" / "abc123.mp4")
video(gf / "out" / "phone_abc123.mp4", seconds=2)
before = snapshot(gf)
r = http.get(f"/api/projects/{gid}/release").json()
ok(r["kind"] == "graph" and r["video"]["file"] == "out/abc123.mp4", "the newest whole video, not its phone copy")
ok(r["copy"]["description"] == "Клип #techno" and r["copy"]["from_node"] and r["cover_default"] == 2.5, "starts from the «Выход» panel's text and cover second")
ok(snapshot(gf) == before, "opening writes nothing")
ok(http.get(f"/api/projects/{gid}/release?node=nope").status_code == 404, "no such output node")
ok(http.get(f"/api/projects/{gid}/release?node=..%2F..").status_code == 422, "a path is no node")
ok(http.get(f"/api/projects/{gid}/release?node=out1").json()["video"] is None, "an output with nothing wired has no video")
http.post(f"/api/projects/{gid}/release/cover", json={"at": 1})
ok(http.get(f"/api/projects/{gid}/release").json()["video"]["file"] == "out/abc123.mp4", "release/ does not become the canvas's video")

print("a clip's beats")
(song.SONGS / "aaaaaaaaaaaa").mkdir(parents=True)
(song.SONGS / "aaaaaaaaaaaa" / "analysis.json").write_text(json.dumps({"sections": [
    {"kind": "intro", "start": 8}, {"kind": "drop", "start": 11}, {"kind": "drop", "start": 40}]}), encoding="utf-8")
set_render(pid, "video_final.mp4")
projects.update(pid, lambda p: p["plan"].update(clip={"song": "aaaaaaaaaaaa", "from": 10, "to": 14, "name": "Song"}))
r = http.get(f"/api/projects/{pid}/release").json()
ok([m["at"] for m in r["marks"] if m["kind"] == "drop"] == [1.15] and r["cover_default"] == 1.15, "the drop inside the clip's piece is suggested")

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{'FAILED: ' + str(failed) if failed else 'all ok'}")
sys.exit(1 if failed else 0)
