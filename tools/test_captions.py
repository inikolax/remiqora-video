"""«Слова на экране» (app/captions.py, edit.py) on temp folders: the montage's key (pinned: a montage without captions
keeps the key it had before them), escaping of the user's words, times from a song's words, .srt, the safe zones
against the page's table, a real burn on a short clip (only the text's pixels change) against the preview's sprite,
the routes of a storyboard and of a canvas. ffmpeg with libass on the CPU; no GPU, no model.

    .venv\\Scripts\\python.exe tools\\test_captions.py
"""
from __future__ import annotations

import asyncio
import base64
import copy
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import app.main as main  # noqa: E402 - the routes, as the server has them
from app import captions, config, edit, graph, projects, song  # noqa: E402
from app.engine.comfy import EngineError  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_captions_"))
config.DATA_DIR = tmp / "data"
projects.ROOT = tmp / "projects"
projects.ROOT.mkdir()
song.SONGS = tmp / "songs"


class Http:
    """A request straight into the ASGI app, with its query (the test client needs a package the studio does not ship)."""

    def request(self, method: str, url: str, body=None):
        path, _, query = url.partition("?")
        data = b"" if body is None else json.dumps(body).encode()
        sent: list[dict] = []

        async def receive():
            return {"type": "http.request", "body": data, "more_body": False}

        async def send(m):
            sent.append(m)

        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "path": unquote(path),
                 "raw_path": path.encode(), "query_string": query.encode(), "root_path": "", "scheme": "http",
                 "headers": [(b"host", b"127.0.0.1"), (b"content-type", b"application/json")], "server": ("127.0.0.1", 80), "client": ("127.0.0.1", 1)}
        asyncio.run(main.app(scope, receive, send))
        start = next(m for m in sent if m["type"] == "http.response.start")
        raw = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
        return SimpleNamespace(status_code=start["status"], json=lambda: json.loads(raw), text=raw.decode("utf-8", "replace"),
                               headers={k.decode().lower(): v.decode() for k, v in start.get("headers", [])})

    def get(self, url):
        return self.request("GET", url)

    def post(self, url, body=None):
        return self.request("POST", url, body)

    def put(self, url, body=None):
        return self.request("PUT", url, body)


cl = Http()

print("the montage's key")
ED = {"clips": [{"id": "a", "file": "scenes/x.mp4", "in": 0.0, "out": 5.0, "tr": "cut", "td": 0, "speed": 1, "vol": 1},
                {"id": "b", "file": "scenes/y.mp4", "in": 0.0417, "out": 4.5, "tr": "fade", "td": 0.5, "speed": 1, "vol": 1}],
      "sounds": [], "duck": 0}
# computed by edit.signature before captions existed: a built video of an old project must stay «built»
PLAIN, LOOK = "9f157fb80256", "28e2f6d3d0f0"
ok(edit.signature(ED) == PLAIN, "a montage without captions has the key it had before them")
ok(edit.signature({**ED, "grade": "film", "duck": 0.5}) == LOOK, "the same with a look and ducking")
words = {"on": True, "style": "clean", "pos": "bottom", "size": 1, "color": "", "accent": "", "karaoke": True,
         "items": [{"id": "c1", "start": 0.5, "end": 2, "text": "Привет мир", "t": [[0.5, 1], [1.1, 2]]}]}
on = edit.signature({**ED, "captions": words})
ok(on != PLAIN, "captions change the key")
ok(edit.signature({**ED, "captions": {**words, "on": False}}) == PLAIN, "switched off, the key is the very same again")
ok(edit.signature({**ED, "captions": {**words, "items": []}}) == PLAIN, "on without a word: the same key")
ok(edit.signature({**ED, "grade": "film", "duck": 0.5, "captions": {**words, "on": False}}) == LOOK, "off with a look: the same key")
for field, value in (("style", "neon"), ("pos", "top"), ("size", 1.2), ("accent", "#ff0000"), ("karaoke", False)):
    ok(edit.signature({**ED, "captions": {**words, field: value}}) != on, f"a change of «{field}» changes the key")
renamed = copy.deepcopy(words)
renamed["items"][0]["id"] = "other"
ok(edit.signature({**ED, "captions": renamed}) == on, "a caption's id is not part of the video")

print("what is kept")
ok(captions.clean(None) is None and captions.clean({"items": []}) is None, "nothing to keep: no key at all")
ok("captions" not in edit.stored({"clips": []}) and "captions" not in edit.stored({"clips": [], "captions": None}),
   "a montage without captions is stored without the field")
c = captions.clean({"on": True, "style": "nope", "pos": 7, "size": "9", "color": "red", "accent": "#ABCDEF", "items": [
    {"start": 3, "end": 5, "text": "  b \r\n\r\n  c\x00 "}, {"start": 1, "end": 4, "text": "a", "t": [[0, 9]], "low": [0, 5, "x"]},
    {"start": 6, "end": 6, "text": "empty"}, {"start": "nan", "end": 2, "text": ""}]})
ok(c["style"] == "clean" and c["pos"] == "bottom" and c["size"] == 1.6 and c["color"] == "" and c["accent"] == "#abcdef", "settings are checked")
ok([i["text"] for i in c["items"]] == ["a", "b\nc"] and c["items"][0]["end"] == 3, "sorted, cleaned, never overlapping")
ok(c["items"][0]["t"] == [[1, 3]] and c["items"][0]["low"] == [0], "word times stay inside their caption")

print("escaping")
nasty = "{\\an8}{\\fs200} \\N \\h a\\ }{ end"
e = captions.escape(nasty)
ok("\\{" in e and re.search(r"(?<!\\)\{", e) is None and "\\N" not in e and "\\h" not in e, "braces and backslashes are neutralised")
ok(captions.escape("a\nb\x07") == "a\\Nb", "a typed line break is a line break, control characters go")
sheet = captions.ass(captions.clean({"on": True, "items": [{"start": 0, "end": 1, "text": "x\nDialogue: 0,evil"}]}), 640, 360)
ok(len([l for l in sheet.splitlines() if l.startswith("Dialogue:")]) == 1, "a line break cannot add an event")
low = captions.sprites([{"text": nasty, "style": "clean", "pos": "bottom", "size": 1, "color": "", "accent": "", "hl": -1}], 1280, 720)[0]
ok(low and low["y"] > 360 and low["h"] < 120, f"libass draws the tags as letters, at the bottom ({low and (low['y'], low['h'])})")

print("times from the song's words")
rec = {"lines": [
    {"start": 9.0, "end": 9.5, "text": "до начала", "words": [{"start": 9.0, "end": 9.2, "word": "до", "p": 0.9}, {"start": 9.2, "end": 9.5, "word": "начала", "p": 0.9}]},
    {"start": 11.0, "end": 14.0, "text": "небо горит над городом", "words": [
        {"start": 11.0, "end": 11.5, "word": "небо", "p": 0.99}, {"start": 11.6, "end": 12.0, "word": "горит", "p": 0.3},
        {"start": 12.4, "end": 12.8, "word": "над", "p": 0.9}, {"start": 12.8, "end": 14.0, "word": "городом", "p": 0.9}]},
    {"start": 30.0, "end": 31.0, "text": "после", "words": [{"start": 30.0, "end": 31.0, "word": "после", "p": 0.9}]}]}
ls = captions.song_lines(rec, "")
items = captions.from_words(ls, offset=10.0, delay=0.0, duration=8.0, w=1280, h=720)
ok([i["text"] for i in items] == ["небо горит над городом"], "only what the video's piece of the song sings")
ok(items[0]["start"] == 1.0 and items[0]["end"] == 4.0 and items[0]["t"][1] == [1.6, 2.0], f"in the video's time ({items[0]['start']}, {items[0]['end']})")
ok(items[0]["low"] == [1], "a word heard badly is marked")
ok(captions.from_words(ls, 10.0, 2.0, 8.0, 1280, 720)[0]["start"] == 3.0, "an intro before the song moves the words later")
short = captions.from_words(ls, 10.0, 0.0, 8.0, 540, 960)
ok(len(short) == 1 or all(len(i["text"]) <= 22 for i in short), "a vertical frame gets short lines")
long = captions.from_words([[{"s": k, "e": k + 0.8, "word": "слово", "p": 1} for k in range(12)]], 0, 0, 20, 540, 960)
ok(len(long) >= 3 and all(len(i["text"]) <= 22 and len(i["t"]) == len(i["text"].split()) for i in long), "a long line is cut into captions with their words")
mine = captions.song_lines(rec, "[куплет]\nНебо горит!\nНад городом, ах")
ok([" ".join(w["word"] for w in l) for l in mine] == ["Небо горит!", "Над городом, ах"], "the user's own lines and spelling")
ok(mine[0][0]["s"] == 11.0 and mine[1][-1]["s"] >= mine[1][-2]["e"] - 0.01, "with the recognised times, a word not heard after its neighbour")

print(".srt")
text = captions.srt([{"start": 0.5, "end": 3661.25, "text": "раз --> два\nтри"}])
ok(text == "1\r\n00:00:00,500 --> 01:01:01,250\r\nраз → два\r\nтри\r\n\r\n", "times, line breaks, no stray arrow")

print("safe zones")
ts = (ROOT / "frontend" / "src" / "lib" / "release.ts").read_text(encoding="utf-8")
rows = [dict((k, int(v)) for k, v in re.findall(r"(top|bottom|left|right): (\d+)", line)) for line in ts.splitlines() if re.match(r"\s+(tiktok|reels|shorts): \{", line)]
ok(len(rows) == 3 and captions.SAFE_VERTICAL == {k: max(r[k] for r in rows) for k in rows[0]}, "the same as «Выпуск»'s «all»")

print("a real burn")
folder = tmp / "Папка с 'кавычкой' [1],2 {x}"
(folder / "scenes").mkdir(parents=True)


def make(path: Path, size: str, seconds: int = 3) -> Path:
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x406080:size={size}:rate=24:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def frame(video: Path, at: float, w: int, h: int) -> np.ndarray:
    raw = subprocess.run([config.FFMPEG, "-v", "error", "-ss", f"{at:.3f}", "-i", str(video), "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(h, w, 3).astype(np.int16)


for W, H, style in ((960, 544, "clean"), (540, 960, "marker")):
    name = f"s{W}"
    make(folder / "scenes" / f"{name}.mp4", f"{W}x{H}")
    item = {"id": name, "index": 0, "chain": 0, "kind": "new", "from": None, "chosen": None, "takes": [],
            "shot": {"key": name, "file": f"scenes/{name}.mp4", "png": "", "src": str(folder / "scenes" / f"{name}.mp4")}}
    look = {"on": True, "style": style, "pos": "bottom", "size": 1, "color": "", "accent": "", "karaoke": True,
            "items": [{"id": "c", "start": 1.0, "end": 2.0, "text": "Ёжик {поёт} \\ щётка", "t": [[1.0, 1.2], [1.3, 1.5], [1.6, 1.7], [1.7, 2.0]]}]}
    plain_ed = edit.lay([item], {}, folder)
    with_ed = edit.lay([item], edit.stored({"clips": [], "captions": look}), folder)
    edit.render(plain_ed, folder, folder / f"{name}_plain.mp4")
    edit.render(with_ed, folder, folder / f"{name}_words.mp4")
    ok((folder / f"{name}_plain.mp4").read_bytes() == (folder / "scenes" / f"{name}.mp4").read_bytes(),
       f"{style}: without captions one whole shot is still copied as it is")
    ok(not list(folder.glob("*.ass")) and not list(folder.glob("*.part-*")), f"{style}: nothing left beside the video")
    sp = captions.sprites([{"text": look["items"][0]["text"], "style": style, "pos": "bottom", "size": 1, "color": "", "accent": "", "hl": 3}], W, H)[0]
    a, b = frame(folder / f"{name}_plain.mp4", 1.85, W, H), frame(folder / f"{name}_words.mp4", 1.85, W, H)
    diff = np.abs(a - b).max(axis=2)
    x0, y0, x1, y1 = sp["x"], sp["y"], sp["x"] + sp["w"], sp["y"] + sp["h"]
    inside = diff[y0:y1, x0:x1]
    outside = diff.copy()
    outside[max(0, y0 - 4):y1 + 4, max(0, x0 - 4):x1 + 4] = 0
    ok((inside > 60).sum() > 500, f"{style}: letters are burnt in the text's area ({int((inside > 60).sum())} px)")
    ok((outside > 24).sum() == 0, f"{style}: nothing changes outside it (max {int(outside.max())})")
    before, after = frame(folder / f"{name}_plain.mp4", 0.5, W, H), frame(folder / f"{name}_words.mp4", 0.5, W, H)
    ok(np.abs(before - after).max() <= 24, f"{style}: no words before their time")
    png = np.asarray(Image.open(io.BytesIO(base64.b64decode(sp["url"].split(",", 1)[1])))).astype(np.float32)
    seen = a.astype(np.float32).copy()
    al = png[..., 3:] / 255
    seen[y0:y1, x0:x1] = png[..., :3] * al + seen[y0:y1, x0:x1] * (1 - al)
    # the video keeps colour at half the resolution: the composite goes through the same before it is compared
    Image.fromarray(seen.clip(0, 255).round().astype(np.uint8)).save(folder / f"{name}_seen.png")
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-i", str(folder / f"{name}_seen.png"), "-vf", "format=yuv420p,format=rgb24",
                    str(folder / f"{name}_seen420.png")], check=True)
    seen = np.asarray(Image.open(folder / f"{name}_seen420.png").convert("RGB")).astype(np.float32)
    err = np.abs(seen - b)[y0:y1, x0:x1]
    ok(err.mean() < 6, f"{style}: the preview's picture over the frame is the burnt frame (mean difference {err.mean():.2f})")
    if H > W:
        ok(x0 >= 150 * W / 1080 - 14 and x1 <= W - 150 * W / 1080 + 14 and y1 <= H - 480 * H / 1920 + 14,
           f"9:16: inside the platforms' safe zone ({x0}, {x1}, {y1})")

words_key = edit.signature(with_ed)
ok(words_key != edit.signature(plain_ed), "the resolved montage with captions has another key")
off_ed = edit.lay([item], edit.stored({"clips": plain_ed["clips"], "captions": {**look, "on": False}}), folder)
ok(edit.signature(off_ed) == edit.signature(plain_ed), "saved through the editor with captions off: the key of the montage without them")

real = captions.problem
captions.problem = lambda: "no libass"
try:
    edit.render(with_ed, folder, folder / "refused.mp4")
    ok(False, "an ffmpeg without libass refuses")
except EngineError:
    ok(not (folder / "refused.mp4").exists(), "an ffmpeg without libass refuses and leaves no file")
captions.problem = real

print("a storyboard's routes")
audio = tmp / "track.wav"
subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=20", str(audio)], check=True)
sid = hashlib.sha1(audio.read_bytes()).hexdigest()[:12]
d = song.SONGS / sid
(d / "lyrics").mkdir(parents=True)
(d / "song.wav").write_bytes(audio.read_bytes())
(d / "meta.json").write_text(json.dumps({"name": "Небо.wav"}, ensure_ascii=False), encoding="utf-8")
(d / "lyrics" / "lyrics.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
proj = projects.create({"aspect": "16:9", "quality": "draft"})
pid = proj["id"]
pf = projects.folder(pid)
(pf / "track.wav").write_bytes(audio.read_bytes())
proj["name"] = 'Клип "Небо": 1/2'
proj["settings"]["track"] = {"file": "track.wav", "name": "Небо.wav", "offset": 10.0}
proj["plan"] = {"scenes": [{"prompt": "a", "kind": "new", "chain": 0, "index": 0}]}
projects.save(proj)

info = cl.get("/api/captions/info").json()
ok(len(info["styles"]) == 6 and info["problem"] is None and not any(s["missing"] for s in info["styles"]), "six looks, their fonts here")
q = f"/api/projects/{pid}/captions/source?duration=8&width=960&height=544"
src = cl.get(q).json()
ok(src["song"] == sid and [i["text"] for i in src["items"]] == ["небо горит над городом"] and src["reason"] is None, "the track is the song: its words")
(d / "lyrics" / "lyrics.json").rename(d / "lyrics" / "off.json")
ok(cl.get(q).json()["reason"] == "no_words", "a song not recognised says so (nothing is recognised by itself)")
(d / "lyrics" / "off.json").rename(d / "lyrics" / "lyrics.json")
(pf / "track.wav").write_bytes(audio.read_bytes() + b"\0")
ok(cl.get(q).json()["reason"] == "not_song", "a track that is no song of the library")
(pf / "track.wav").write_bytes(audio.read_bytes())

ok(cl.get(f"/api/projects/{pid}/captions.srt").status_code == 400, "no words yet: no .srt")
view = cl.get(f"/api/projects/{pid}/edit").json()
ok("captions" not in view and "edit" not in projects.load(pid), "opening the montage writes nothing of captions")
key0 = view["sig"]
body = {"clips": view["clips"], "captions": {**words, "items": src["items"]}}
put = cl.put(f"/api/projects/{pid}/edit", body).json()
ok(put["captions"]["items"][0]["text"] == "небо горит над городом" and put["sig"] != key0, "saved and in the key")
r = cl.get(f"/api/projects/{pid}/captions.srt")
ok(r.status_code == 200 and "небо горит над городом" in r.text and "filename*=UTF-8''" in r.headers.get("content-disposition", ""), ".srt downloads")
ok(cl.put(f"/api/projects/{pid}/edit", {**body, "captions": {**body["captions"], "on": False}}).json()["sig"] == key0,
   "switched off in the room: the key before captions")
spr = cl.post("/api/captions/sprites", {"width": 640, "height": 360, "states": [{"text": "Раз два", "hl": 1, "style": "neon"}, {"text": " "}]})
ok(spr.status_code == 200 and spr.json()["sprites"][0]["url"].startswith("data:image/png") and spr.json()["sprites"][1] is None, "sprites")
ok(cl.post("/api/captions/sprites", {"width": 99999, "height": 360, "states": []}).status_code == 422, "a huge frame is refused")
ok(cl.get("/api/projects/..%2F..%2Fx/captions.srt").status_code == 404, "no path out of the projects")

print("a canvas's montage")
g_proj = projects.create({"aspect": "16:9", "quality": "draft"})
g_proj["type"] = "graph"
projects.save(g_proj)
gid = g_proj["id"]
graph.save(gid, {"nodes": [{"id": "m1", "type": "montage", "position": {"x": 0, "y": 0}, "data": {}}], "edges": []}, None)
r = cl.get(f"/api/projects/{gid}/nodes/m1/edit")
ok(r.status_code == 200, "a «Монтаж» node opens")
r = cl.put(f"/api/projects/{gid}/nodes/m1/edit", {"clips": [], "captions": words})
ok(r.status_code == 200 and r.json()["captions"]["items"][0]["text"] == "Привет мир"
   and graph.node(graph.load(gid), "m1")["data"]["edit"]["captions"]["on"], "its captions are kept in the node")
ok("Привет мир" in cl.get(f"/api/projects/{gid}/captions.srt?node=m1").text, ".srt of the node")
ok(cl.get(f"/api/projects/{gid}/captions/source?duration=8&width=960&height=544&node=m1").json()["reason"] == "no_track",
   "nothing on «трек»: says so")

print()
print("FAILED" if failed else "all ok", failed or "")
sys.exit(1 if failed else 0)
