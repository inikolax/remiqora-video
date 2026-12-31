"""«Раскадровка перед съёмкой» (app/storyboard.py): the marks in storyboard.json (reading writes nothing, project.json and the
shots' keys untouched), what «Применить» starts (the usual frames job for a scene without a frame, an offer beside the frame of
one that has it), taking a picture and taking the old one back, the time by render.preview, the retake budget, the studio's
remarks and their silence on short and one-place videos, the animatic cut on the scenes' times. Temp projects, pictures drawn by
a stand-in; no GPU, no LLM.

    .venv\\Scripts\\python.exe tools\\test_storyboard.py
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402
from PIL import Image  # noqa: E402

from app import config, frames, jobs, picture, projects, render, storyboard as sb, timings, videomodels  # noqa: E402
from app.planner import check  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    print(f"  ok  {what}" if cond else f"FAIL  {what}")
    failed += not cond


def refused(code: int, fn, what: str) -> None:
    try:
        fn()
        ok(False, what)
    except HTTPException as e:
        ok(e.status_code == code, f"{what} ({e.status_code})")


COLOURS = [(200, 30, 30), (30, 200, 30), (30, 30, 200), (200, 200, 30), (30, 200, 200), (200, 30, 200)]
BEATS = ["She opens the heavy wooden door.", "She pours black coffee into two cups.", "She runs across the wet bridge.", "Rain drums against the old tram window.",
         "She ties a yellow scarf around the railing.", "She throws a paper plane from the roof.", "She turns the brass key twice.", "She climbs the lighthouse stairs.",
         "She waves at the departing ferry.", "She unfolds a crumpled map.", "She lights a lantern under the pier.", "She laughs with her head on the table.",
         "She drops coins in the fountain.", "She paints a blue circle on the wall.", "She pushes the bicycle uphill.", "She sits down beside the sleeping dog."]
FRAMING = ["wide", "medium", "close", "full", "medium_close"]


def make(n: int, clip: bool = True, framed: bool = True, chain: bool = False, places: int = 4, **plan) -> str:
    """A clip of `n` scenes on uneven bars with its song, or a story whose every second scene goes on from the one before."""
    proj = projects.create({"idea": "x", "seconds": 5 * n, "mode": "one", "aspect": "16:9", "video_model": "h3", "quality": "draft"})
    f = projects.folder(proj["id"])
    Image.new("RGB", (64, 64), (90, 90, 90)).save(f / "hero.png")
    scenes, at = [], 0.0
    for i in range(n):
        cont = chain and i % 2 == 1
        s = {"index": i, "id": f"s{i}", "kind": "continue" if cont else "new", "seed": 10 + i, "seconds": 3.5 if clip and i % 3 else 5, "prompt": "",
             "beats_en": [BEATS[i % len(BEATS)]], "beats_ru": [f"Она идёт, часть {i}."], "ru": f"Она идёт, часть {i}.", "framing": FRAMING[i % 5], "camera": "static",
             "who": [1], "chain": i // 2 if chain else i, "place": f"p{i * places // n}"}
        if clip:
            s.update(start=at, part="chorus" if i % 8 > 3 else "groove", shot="perform")
            at += s["seconds"]
        if framed and not cont:
            Image.new("RGB", (320, 180), COLOURS[i % 6]).save(f / f"frame_s{i}_1.png")
            s.update(start_photo=f"frame_s{i}_1.png", start_en="A woman.", frame={"seed": 1, "face": 0.7, "ok": True})
        scenes.append(s)
    proj["plan"] = check.plan({"mode": "one", "seconds": 5 * n, "idea": "x", "scenes": scenes, "cast": [{"name": "Марина", "kind": "person", "en": "a woman", "outfit_en": "a red coat", "photo": "hero.png"}],
                               "places": [{"id": f"p{k}", "name_ru": f"Место {k}", "en": f"place {k}"} for k in range(places)],
                               **({"clip": {"song": "", "from": 0}} if clip else {}), **plan})
    projects.save(proj)
    return proj["id"]


def raw(pid: str) -> str:
    return (projects.folder(pid) / "project.json").read_text(encoding="utf-8")


def mark(pid: str, i: int, m, note: str = "") -> dict:
    return sb.put_mark(pid, sb.Mark(scene=f"s{i}", mark=m, note=note))


def change(pid: str, i: int, **kw) -> None:
    projects.update(pid, lambda p: p["plan"]["scenes"][i].update(kw))


def go(pid: str, count: int = 3, words: dict | None = None) -> list[dict]:
    """«Применить» and its jobs run to the end here."""
    r = sb.apply(pid, sb.Apply(count=count, words=words or {}))
    for j in r["jobs"]:
        job = jobs.JOBS[j["id"]]
        job.status = "running"
        try:
            asyncio.run(jobs._tasks[job.id](job))
            job.status = "done"
        except Exception as e:  # noqa: BLE001
            job.status, job.error = "error", str(e)
    return [jobs.JOBS[j["id"]] for j in r["jobs"]]


def marks() -> None:
    print("the marks")
    pid = make(6, chain=True, clip=False)
    before, keys = raw(pid), render.preview(projects.load(pid))["keys"]
    v = sb.get_storyboard(pid)
    ok(v["marks"] == {} and v["offers"] == {} and v["budget"] == 1 and not v["waits"], "nothing marked, one retake by default")
    ok(raw(pid) == before and not (projects.folder(pid) / sb.FILE).exists(), "opening the screen wrote nothing")
    ok([x["state"] for x in v["scenes"]] == ["drawn", "cont"] * 3 and v["scenes"][3]["from"] == 2 and v["scenes"][3]["file"] == "frame_s2_1.png",
       "a continuation is shown on the frame its chain starts from")
    ok(not v["scenes"][1]["redraw"] and v["scenes"][1]["words"], "... it has no frame of its own to redraw, its words can change")
    ok(mark(pid, 0, "redraw")["marks"]["s0"]["mark"] == "redraw", "another frame")
    d = mark(pid, 1, "words", "  она \n стоит ")
    ok(d["marks"]["s1"] == {"mark": "words", "note": "она стоит", "frame": None}, "in words, the spaces tidied")
    refused(400, lambda: mark(pid, 1, "words", "  "), "words without words")
    refused(400, lambda: mark(pid, 1, "redraw"), "a continuation's frame")
    refused(404, lambda: mark(pid, 9, "keep"), "no such scene")
    refused(404, lambda: sb.get_storyboard("../../etc"), "a path for an id")
    ok("s0" not in mark(pid, 0, None)["marks"], "a mark taken off")
    mark(pid, 2, "keep")
    ok(raw(pid) == before and render.preview(projects.load(pid))["keys"] == keys, "project.json and the shots' keys are as they were")
    Image.new("RGB", (32, 18)).save(projects.folder(pid) / "frame_s2_2.png")
    change(pid, 2, start_photo="frame_s2_2.png")
    m = sb.get_storyboard(pid)["marks"]
    ok("s2" not in m and "s1" in m, "a frame drawn since: «оставить» of the old one is off, a wish stays")
    for i in range(5):
        mark(pid, i, "drop")
    refused(409, lambda: mark(pid, 5, "drop"), "the last scene stays")
    change(pid, 5, raw="My own prompt")
    refused(400, lambda: mark(pid, 5, "words", "x"), "a scene of one's own prompt is not the writer's")
    (projects.folder(pid) / sb.FILE).write_text("{broken", encoding="utf-8")
    mark(pid, 0, "keep")
    ok((projects.folder(pid) / "storyboard.json.bad").exists(), "an unreadable file is kept aside")
    empty = projects.create({"aspect": "16:9"})["id"]
    ok(sb.get_storyboard(empty)["scenes"] == [], "no scenes yet: an answer, not an error")
    refused(400, lambda: sb.storyboard_cost(empty), "... and no price")


def draws() -> None:
    print("«Применить» and the offers")
    seen = []

    async def edit(job, prompt, refs, sd, w, h, dest, loras=(), pick=None):
        seen.append(sd)
        Image.new("RGB", (64, 36), COLOURS[len(seen) % 6]).save(dest)
    scores = iter([0.2, 0.5, 0.8] * 20)
    had = picture.edit, picture.edit_problem, picture.project_loras, frames.similarity, frames.face_crop, picture.generate
    picture.edit, picture.edit_problem, picture.project_loras = edit, lambda *a: None, lambda *a: []
    picture.generate = lambda job, prompt, sd, w, h, dest, loras=(): edit(job, prompt, [], sd, w, h, dest)
    frames.similarity, frames.face_crop = lambda *a: next(scores), lambda *a: None
    try:
        pid = make(6)
        f = projects.folder(pid)
        before = raw(pid)
        mark(pid, 0, "redraw")
        mark(pid, 3, "keep")
        c = sb.storyboard_cost(pid)
        ok(c["redraw"] == 1 and c["pictures"] == 3 and c["draw_seconds"] == round(frames.estimate(3)), f"the price: 1 frame, 3 pictures, {c['draw_seconds']} s")
        js = go(pid)
        d = sb.get_storyboard(pid)
        ok(len(js) == 1 and js[0].kind == "frame" and js[0].progress["done"] == 3 and len(set(seen)) == 3, "one job of three pictures, a seed each")
        ok(raw(pid) == before and d["offers"]["s0"]["done"] is False and [x["face"] for x in d["offers"]["s0"]["items"]] == [0.2, 0.5, 0.8],
           "they stand beside the frame with their likeness, the scene keeps its own")
        ok("s0" not in d["marks"] and "s3" in d["marks"], "the mark done is off, the other stays")

        best = d["offers"]["s0"]["items"][2]["file"]
        d = sb.pick(pid, sb.Pick(scene="s0", file=best))
        s = projects.load(pid)["plan"]["scenes"][0]
        ok(s["start_photo"] == best and s["frame"]["face"] == 0.8 and d["marks"]["s0"]["mark"] == "keep" and d["offers"]["s0"]["done"], "taken: the scene's frame, marked «оставить»")
        ok(d["offers"]["s0"]["items"][0]["file"] == "frame_s0_1.png" and (f / "frame_s0_1.png").exists(), "the frame before is in the offer")
        sb.pick(pid, sb.Pick(scene="s0", file="frame_s0_1.png"))
        ok(projects.load(pid)["plan"]["scenes"][0] == json.loads(before)["plan"]["scenes"][0], "taken back: the scene is to the letter what it was")
        refused(404, lambda: sb.pick(pid, sb.Pick(scene="s0", file="../project.json")), "a file that was not offered")
        sb.close_offer(pid, "s0")
        ok(sorted(x.name for x in f.glob("frame_s0_*")) == ["frame_s0_1.png"], "the offer closed: only the frame is left on disk")

        mark(pid, 1, "words", "она стоит")
        mark(pid, 2, "words", "она сидит")
        jobs.JOBS["w1"] = jobs.Job(id="w1", params={"project": pid}, kind="rewrite", status="done")
        jobs.JOBS["w2"] = jobs.Job(id="w2", params={"project": pid}, kind="rewrite", status="error")
        js = go(pid, 2, {"s1": "w1", "s2": "w2"})
        d = sb.get_storyboard(pid)
        ok(set(d["offers"]) == {"s1"} and len(d["offers"]["s1"]["items"]) == 2 and js[0].progress["notes"], "rewritten: two frames; not rewritten: none, and it is said")
        mark(pid, 4, "words", "она бежит")
        ok(go(pid) == [] and "s4" in sb.get_storyboard(pid)["marks"], "a wish whose rewriting did not start keeps its mark")
        mark(pid, 1, "keep")
        ok(sb.get_storyboard(pid)["offers"]["s1"]["done"], "«оставить» on a scene with an offer is the choice made")

        pid = make(3, framed=False)
        ok(sb.get_storyboard(pid)["missing"] == [0, 1, 2], "no frames yet: all three are asked for")
        mark(pid, 1, "redraw")
        ok(sb.storyboard_cost(pid)["pictures"] == 1, "a scene without a frame gets one, not three")
        go(pid)
        ok((projects.load(pid)["plan"]["scenes"][1].get("start_photo") or "").startswith("frame_s1_") and not sb.get_storyboard(pid)["offers"], "... by the usual job, on the scene")
        jobs.JOBS["r"] = jobs.Job(id="r", params={"project": pid}, kind="render", status="running")
        refused(409, lambda: sb.apply(pid), "a video being shot")
        jobs.JOBS.pop("r")
        picture.edit_problem = lambda *a: "FLUX.2: нет файлов"
        mark(pid, 0, "redraw")
        refused(400, lambda: sb.apply(pid), "no picture model")
        ok("s0" in sb.get_storyboard(pid)["marks"], "... and the mark is still there")
    finally:
        picture.edit, picture.edit_problem, picture.project_loras, frames.similarity, frames.face_crop, picture.generate = had


def costs() -> None:
    print("the time and the settings")
    lack = videomodels.weights_missing
    videomodels.weights_missing = lambda c: [] if c.id in ("h3", "ltx25") else ["x"]
    try:
        pid = make(8)
        before = raw(pid)
        est, c = render.preview(projects.load(pid)), sb.storyboard_cost(pid, sb.Cost(options=True))
        ok(c["seconds"] == est["seconds"] == c["qualities"]["draft"] and c["to_shoot"] == 8, "the shooting's time is render.preview's")
        ok(c["qualities"]["final"] == render.preview(projects.load(pid), "final")["seconds"], "... the final's too")
        ok([m["id"] for m in c["models"]] == ["h3", "ltx25"] and c["models"][1]["seconds"] < c["seconds"], "the other model that is here, with its own time")
        quick = sb.storyboard_cost(pid)
        ok(quick["seconds"] == c["seconds"] and quick["qualities"]["final"] is None and quick["models"][1]["seconds"] is None, "... they are counted only when asked for")
        mark(pid, 1, "drop")
        mark(pid, 2, "drop")
        less = sb.storyboard_cost(pid)
        ok(less["scenes"] == 6 and less["to_shoot"] == 6 and less["seconds"] < c["seconds"], "two dropped scenes are not counted")
        ok(raw(pid) == before, "asking the price changes nothing")
        projects.update(pid, lambda p: p.update(autopilot={"req": {"idea": "x", "quality": "draft", "video_model": "h3"}, "paused": True, "stopped": True, "stage": "storyboard"}))
        ok(sb.get_storyboard(pid)["waits"], "the autopilot paused here: «Снимать» is its «Продолжить»")
        sb.put_shooting(pid, sb.Shooting(quality="final", video_model="ltx25", budget=2))
        p = projects.load(pid)
        ok(p["settings"]["retake_budget"] == 2 and p["settings"]["quality"] == "final" and p["autopilot"]["req"]["quality"] == "final"
           and p["autopilot"]["req"]["video_model"] == "ltx25", "quality, model and budget: in the settings and in the autopilot's request")
        ok(sb.get_storyboard(pid)["budget"] == 2, "... and read back")
        refused(400, lambda: sb.put_shooting(pid, sb.Shooting(video_model="wan5b")), "a model without its files")
        refused(400, lambda: sb.put_shooting(pid, sb.Shooting(quality="8k")), "an unknown quality")
        projects.update(pid, lambda p: p["autopilot"].update(stage="places"))
        ok(not sb.get_storyboard(pid)["waits"], "paused at another step: not here")
    finally:
        videomodels.weights_missing = lack


def kinds(pid: str) -> dict:
    return {x["kind"]: x for x in sb.remarks(projects.load(pid))}


def remarks() -> None:
    print("the studio's remarks")
    ok(kinds(make(16)) == {}, "a varied clip of 16: silent")
    ok(kinds(make(16, clip=False, chain=True)) == {}, "a story with chains: silent")
    ok(kinds(make(16, places=1)) == {}, "all in one place, on purpose: silent")

    pid = make(6)
    projects.update(pid, lambda p: [s.update(place="p0", framing="close", beats_en=["She walks slowly along the empty beach."]) for s in p["plan"]["scenes"][:5]])
    ok(kinds(pid) == {}, "a short video: silent whatever it repeats")
    change(pid, 5, frame={"seed": 1, "face": 0.1, "ok": False})
    ok(kinds(pid)["unlike"]["scenes"] == [5], "... but a frame unlike the hero is said in any")

    pid = make(16)
    projects.update(pid, lambda p: [s.update(place="p1") for s in p["plan"]["scenes"][2:9]])
    k = kinds(pid)
    ok(set(k) == {"place_run"} and k["place_run"]["scenes"] == list(range(2, 9)) and k["place_run"]["place"] == "Место 1", f"scenes 3-9 in one place ({k})")
    pid = make(16)
    projects.update(pid, lambda p: [s.update(framing="medium") for s in p["plan"]["scenes"][4:10]])
    ok(set(kinds(pid)) == {"framing"} and kinds(pid)["framing"]["scenes"] == [4, 5, 6, 7, 8, 9], "one shot size six times in a row")
    pid = make(16)
    change(pid, 6, beats_en=["Marina walks slowly along the empty beach at sunset."])
    change(pid, 7, beats_en=["She walks along the empty beach at the sunset."])
    ok(set(kinds(pid)) == {"action"} and kinds(pid)["action"]["scenes"] == [6, 7], "two neighbours do the same")
    projects.update(pid, lambda p: [p["plan"]["scenes"][i].update(shot="sing") for i in (6, 7)])
    ok(kinds(pid) == {}, "... singing twice to the camera is not that")

    pid = make(24, places=6)
    ok(set(kinds(pid)) == {"outfit"}, f"a long clip over six places in one outfit ({set(kinds(pid))})")
    projects.update(pid, lambda p: p["plan"]["cast"][0].update(outfit_idea=True))
    ok(kinds(pid) == {}, "... the idea's own clothes: silent")

    pid = make(82, places=6)   # 12 December: 37 scenes of 82 on one road, told apart by other places
    projects.update(pid, lambda p: [p["plan"]["scenes"][i].update(place="p0") for i in range(0, 82, 2)])
    k = kinds(pid)
    ok("place_share" in k and k["place_share"]["all"] == 82 and len(k["place_share"]["scenes"]) >= 37, "half of a long clip in one place, not in a row")


def pixel(mp4: Path, t: float) -> tuple:
    r = subprocess.run([config.FFMPEG, "-v", "error", "-ss", f"{t:.4f}", "-i", str(mp4), "-frames:v", "1", "-vf", "crop=2:2:300:200,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, timeout=30, check=True)
    return tuple(r.stdout[:3])


def near(a: tuple, b: tuple) -> bool:
    return all(abs(x - y) < 40 for x, y in zip(a, b))


def animatics() -> None:
    print("the animatic")
    pid = make(6)
    f = projects.folder(pid)
    subprocess.run([config.FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=440:d=60", str(f / "track.mp3")], check=True, timeout=60)
    projects.update(pid, lambda p: p["settings"].update(track={"file": "track.mp3", "offset": 2.0, "name": "t"}))
    ok(sb.get_storyboard(pid)["animatic"]["state"] == "none", "none yet")
    a = sb.make_animatic(pid)
    mp4 = f / a["file"]
    from app import music
    at = sb.spans(projects.load(pid))
    ok(a["state"] == "ready" and a["sound"] and music.has_audio(mp4), "made, with the song")
    ok(abs(music.duration(mp4) - sum(at[-1]) / 24) < 0.1, f"as long as the scenes ({music.duration(mp4):.2f} s)")
    cuts = all(near(pixel(mp4, (at[k][0] - 1.5) / 24), COLOURS[(k - 1) % 6]) and near(pixel(mp4, (at[k][0] + 0.5) / 24), COLOURS[k % 6]) for k in range(1, 6))
    ok(cuts, "every picture changes on the very frame of its scene")
    was = mp4.stat().st_mtime_ns
    ok(sb.make_animatic(pid)["file"] == a["file"] and mp4.stat().st_mtime_ns == was, "asked again: the same file, not made anew")
    Image.new("RGB", (320, 180), (250, 250, 250)).save(f / "frame_s2_9.png")
    change(pid, 2, start_photo="frame_s2_9.png")
    ok(sb.get_storyboard(pid)["animatic"]["state"] == "stale", "another frame: stale")
    b = sb.make_animatic(pid)
    ok(b["state"] == "ready" and [x.name for x in sb._files(pid)] == [Path(b["file"]).name], "made anew, the old file gone")
    pid = make(4, clip=False, chain=True)
    a, at = sb.make_animatic(pid), sb.spans(projects.load(pid))
    spec = [x for x in render.preview(projects.load(pid))["lengths"]]
    ok(at[1] == (spec[0], spec[1] - 1) and not a["sound"] and a["state"] == "ready", "a story: silent, by the shots' own lengths")
    projects.update(pid, lambda p: p["plan"].update(clip={"song": "", "from": 0}) or [s.update(start=300.0 * k, end=300.0 * (k + 1), seconds=300) for k, s in enumerate(p["plan"]["scenes"])])
    refused(400, lambda: sb.make_animatic(pid), "twenty minutes: not made")


def run() -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        projects.ROOT, timings.FILE, timings.WRITER_FILE = Path(tmp), Path(tmp) / "timings.json", Path(tmp) / "writer.json"
        for part in (marks, draws, costs, remarks, animatics):
            part()


if __name__ == "__main__":
    run()
    print("FAILED" if failed else "all ok")
    sys.exit(1 if failed else 0)
