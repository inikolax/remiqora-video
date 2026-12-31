r"""A model's own scene sound made audible (app/render.py lift_quiet) without a GPU - GPU test 2026-12-11: an LTX 2.3 scene
with «Audio: soft wind and distant city traffic» came out at -51 LUFS, nearly silence in the montage, and nothing evened
it out. A shot quieter than QUIET_LUFS is raised toward SCENE_LUFS by one gain (peaks under the limiter); a loud enough
one, a prompt asking for silence, a shot to a song's track or with a voice, and H3's shots are left as they were.
An LTX 2.5 shot that came out with no sound at all (-70 LUFS on one seed, audible on another) gets its sound made again
for the same picture (render.sound_again, other_graphs.ltx25_sound): the first audible try replaces the silent track.
Synthetic clips made by ffmpeg, jobs.shoot and jobs.sound stand-ins.

    .venv\Scripts\python.exe tools\test_scene_loudness.py
"""
from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, jobs, render  # noqa: E402
from app.engine import other_graphs  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


tmp = Path(tempfile.mkdtemp(prefix="test_scene_loudness_"))
config.COMFY_INPUT = tmp / "input"   # the shots' inputs here, never in the studio's data/
config.COMFY_INPUT.mkdir()


def clip(path: Path, gain_db: float) -> Path:
    """A 3 s 64x112 clip with pink noise at `gain_db` (about -51 LUFS at -30)."""
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x112:d=3:r=24", "-f", "lavfi",
                    "-i", "anoisesrc=color=pink:r=48000:d=3:a=0.5", "-af", f"volume={gain_db}dB", "-map", "0:v", "-map", "1:a",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def unit() -> None:
    print("lift_quiet")
    quiet = clip(tmp / "quiet.mp4", -30)
    before = render.loudness(quiet)
    ok(before is not None and before < -45, f"the quiet clip measures ({before})")
    r = render.lift_quiet(quiet, "Audio: soft wind and distant city traffic.")
    after = render.loudness(quiet)
    ok(r and r["gain"] > 20 and after is not None and -22 <= after <= -18, f"raised to about {render.SCENE_LUFS} LUFS ({r}, {after})")
    loud = clip(tmp / "loud.mp4", 0)
    lb = render.loudness(loud)
    ok(render.lift_quiet(loud, "") is None and abs(render.loudness(loud) - lb) < 0.2, f"a loud enough one stays ({lb})")
    hush = clip(tmp / "hush.mp4", -40)
    ok(render.lift_quiet(hush, "Scene: a library.\n\nAudio: silence, no sound at all.") is None, "a prompt asking for silence stays silent")
    ok(render.lift_gain(-80.0) == render.MAX_LIFT_DB and render.lift_gain(None) == 0.0, "the gain has a ceiling; no sound - no gain")


def through_shoot() -> None:
    print("shoot_scene: which shots are raised")
    made = {"n": 0}

    async def fake_shoot(job, prompt, w, h, length, seed, loras, first, prefix, quality, ref_names, model, tname, track_start, voice, last, *rest, **kw):
        made["n"] += 1
        out = clip(tmp / f"shot{made['n']}.mp4", -30)
        png = tmp / f"shot{made['n']}.png"
        subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x112:d=1", "-frames:v", "1", str(png)], check=True)
        return out, png
    saved = jobs.shoot
    jobs.shoot = fake_shoot
    try:
        job = jobs.Job(id="tloud", params={}, kind="test", status="running", steps=0)
        shots = tmp / "shots"
        track = clip(tmp / "song.mp4", 0)

        def shoot(model: str, seed: int, **kw) -> dict:
            return asyncio.run(render.shoot_scene(job, "p", shots, "A rooftop at dusk.\n\nAudio: soft wind.", "new", seed, 64, 112, 73, [],
                                                  None, [], "draft", model=model, **kw))
        r = shoot("ltx23", 1)
        ok("lifted" in r and render.loudness(r["mp4"]) > -24, f"LTX 2.3's own quiet sound: raised ({r.get('lifted')})")
        r = shoot("ltx25", 2)
        ok("lifted" in r, "LTX 2.5's too")
        r = shoot("ltx23", 3, track=track)
        ok("lifted" not in r and render.loudness(r["mp4"]) < -40, "a shot to the song's track: as made")
        r = shoot("h3", 4)
        ok("lifted" not in r, "H3's shot: as made")
    finally:
        jobs.shoot = saved


def silent_clip(path: Path) -> Path:
    """A 3 s clip whose sound track is digital silence - what LTX 2.5 gave."""
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x112:d=3:r=24", "-f", "lavfi",
                    "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def flac(path: Path, gain_db: float | None) -> Path:
    """3 s of pink noise at `gain_db` as a FLAC (the sound pass's file); None: silence."""
    src = "anullsrc=r=48000:cl=stereo" if gain_db is None else "anoisesrc=color=pink:r=48000:d=3:a=0.5"
    af = [] if gain_db is None else ["-af", f"volume={gain_db}dB"]
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", src, *af, "-t", "3", str(path)], check=True)
    return path


def sound_unit() -> None:
    print("a silent shot: the sound made again")
    hush = silent_clip(tmp / "none.mp4")
    ok(render.loudness(hush) is None, "digital silence has no loudness")
    ok(render.wants_sound(hush, "A rooftop at dusk. Audio: soft wind."), "a silent shot wants its sound")
    ok(not render.wants_sound(hush, "A library.\n\nAudio: silence, no sound at all."), "not when the prompt asks for silence")
    ok(not render.wants_sound(clip(tmp / "heard.mp4", -30), "Audio: soft wind."), "a quiet but audible one does not (lift_quiet's)")
    frames = render.frame_count(hush)
    render.put_sound(hush, flac(tmp / "new.flac", -10))
    ok(render.loudness(hush) is not None and render.frame_count(hush) == frames, "put_sound: the new track in, the picture as it was")

    g = other_graphs.ltx25_sound("p", 576, 1024, 121, 5, "x/y_sound1", "shot.mp4", [("a.safetensors", 0.8)])
    kinds = {n["class_type"] for n in g.values()}
    ok(g["shot"]["inputs"]["file"] == "shot.mp4" and g["shot_small"]["inputs"]["width"] == 288 and g["shot_small"]["inputs"]["height"] == 512,
       "the graph: the shot's frames at half the size")
    ok(g["shot_mask"]["inputs"]["value"] == 0.0 and g["shot_held"]["inputs"]["samples"] == ["shot_enc", 0]
       and g["av1"]["inputs"] == {"video_latent": ["shot_held", 0], "audio_latent": ["alat", 0]}, "the picture held by a zero mask, the audio empty")
    ok(g["alat"]["inputs"]["frames_number"] == 121 and g["noise1"]["inputs"]["noise_seed"] == 5 and g["guide1"]["inputs"]["model"] == ["lora0", 0],
       "the scene's length, the seed, the LoRA")
    ok(g["save_sound"]["inputs"] == {"audio": ["adecode", 0], "filename_prefix": "x/y_sound1"} and not kinds & {"SaveVideo", "VAEDecodeTiled", "SaveImage"},
       "only the sound is decoded and saved")


def through_sound() -> None:
    print("shoot_scene: a silent LTX 2.5 shot")
    made, asked = {"n": 0}, []
    plan = {"sound": []}   # what each sound pass gives: a gain (dB) or None for silence

    async def fake_shoot(job, prompt, w, h, length, seed, loras, first, prefix, quality, ref_names, model, *rest, **kw):
        made["n"] += 1
        out = silent_clip(tmp / f"sshot{made['n']}.mp4")
        png = tmp / f"sshot{made['n']}.png"
        subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=64x112:d=1", "-frames:v", "1", str(png)], check=True)
        return out, png

    async def fake_sound(job, prompt, w, h, length, seed, loras, video, prefix):
        asked.append({"seed": seed, "video": (config.COMFY_INPUT / video).exists(), "prompt": prompt})
        return str(flac(tmp / f"pass{len(asked)}.flac", plan["sound"].pop(0)))
    saved = jobs.shoot, jobs.sound
    jobs.shoot, jobs.sound = fake_shoot, fake_sound
    try:
        shots = tmp / "sshots"

        def shoot(model: str, seed: int, prompt: str = "A rooftop at dusk.\n\nAudio: soft wind."):
            job = jobs.Job(id="tsnd", params={}, kind="test", status="running", steps=0)
            return job, asyncio.run(render.shoot_scene(job, "p", shots, prompt, "new", seed, 64, 112, 73, [], None, [], "draft", model=model))
        plan["sound"] = [None, -10]
        job, r = shoot("ltx25", 11)
        ok(r.get("resound") == {"tries": 2} and len(asked) == 2 and render.loudness(r["mp4"]) is not None,
           f"the second try is audible: it is the shot's sound ({r.get('resound')})")
        ok(asked[0]["video"] and asked[0]["seed"] != 11 and asked[0]["seed"] != asked[1]["seed"] and "Audio: soft wind." in asked[0]["prompt"],
           "each try on its own seed, the shot given as the picture, the scene's prompt")
        ok(not list(config.COMFY_INPUT.glob("*_shot.mp4")) and any("LTX 2.5" in n for n in job.progress.get("notes", [])),
           "the shot's copy is removed from the input; the job's notes say the sound was made again")
        plan["sound"], n0 = [-30], len(asked)
        job, r = shoot("ltx25", 12)
        ok(r.get("resound") == {"tries": 1} and "lifted" in r and render.loudness(r["mp4"]) > -24, "a quiet new sound is then raised as any other")
        plan["sound"], n0 = [None] * render.SOUND_TRIES, len(asked)
        job, r = shoot("ltx25", 13)
        ok(r.get("resound", {}).get("failed") and len(asked) - n0 == render.SOUND_TRIES and render.loudness(r["mp4"]) is None
           and len(job.progress.get("notes", [])) == 1, "every try silent: the shot stays, one note says so")
        n0 = len(asked)
        job, r = shoot("ltx25", 14, "A library.\n\nAudio: silence, no sound at all.")
        ok("resound" not in r and len(asked) == n0, "a prompt asking for silence: nothing is made again")
        job, r = shoot("ltx23", 15)
        ok("resound" not in r and len(asked) == n0, "LTX 2.3's shot: as made")

        # own_sound=False (a clip under a song: the montage drops the shot's sound): the sound pass is not asked at all
        plan["sound"], n0 = [-10], len(asked)
        job = jobs.Job(id="tsnd", params={}, kind="test", status="running", steps=0)
        r = asyncio.run(render.shoot_scene(job, "p", shots, "A rooftop at dusk.\n\nAudio: soft wind.", "new", 17, 64, 112, 73, [], None, [],
                                           "draft", model="ltx25", own_sound=False))
        ok("resound" not in r and len(asked) == n0 and r["mp4"].exists(), "own_sound False: no sound pass, the shot kept")
        ok(render.scenes_muted({"settings": {}}, {"clip": {"song": "s1"}}) and not render.scenes_muted({"settings": {}}, {})
           and render.scenes_muted({"settings": {"track": {"scene_volume": 0.0}}}, {})
           and not render.scenes_muted({"settings": {"track": {"scene_volume": 0.3}}}, {}), "scenes_muted: a song clip or a track with scene sound 0")
        job, r = shoot("ltx25", 18)
        ok(r.get("resound") == {"tries": 1} and len(asked) == n0 + 1, "default own_sound: the sound pass still runs")

        async def broken(*a, **kw):
            raise render.EngineError("no worker")
        jobs.sound = broken
        job, r = shoot("ltx25", 16)
        ok(r.get("resound", {}).get("failed") and r["mp4"].exists() and len(job.progress.get("notes", [])) == 1,
           "the sound pass failing: the shot is kept, a note says why")
    finally:
        jobs.shoot, jobs.sound = saved


if __name__ == "__main__":
    try:
        unit()
        through_shoot()
        sound_unit()
        through_sound()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("FAILED: %d" % failed if failed else "all passed")
    sys.exit(1 if failed else 0)
