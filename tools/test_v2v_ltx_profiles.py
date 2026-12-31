r"""LTX 2.5 IC-LoRA profiles and prompt frames, the look picture (RemiqoraLTXRefImage), Slow-Motion speed, and the library
skipping non-LoRA side files - all without a GPU.

    .venv\Scripts\python.exe tools\test_v2v_ltx_profiles.py
"""
from __future__ import annotations

import json
import struct
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, loras, render, v2v  # noqa: E402
from app.engine import other_graphs  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def info(name: str, model: str = "ltx25"):
    return SimpleNamespace(model=model, name=name, path=Path(name + ".safetensors"), ref_down=1)


def prof(name: str) -> dict:
    return v2v.profile(info(name))


def write_st(path: Path, tensors: dict) -> None:
    head = json.dumps({k: {"dtype": "F16", "shape": s, "data_offsets": [0, 0]} for k, s in tensors.items()}).encode()
    path.write_bytes(struct.pack("<Q", len(head)) + head)


print("profiles by file name")
NAMES = {"layout": "ltx-2.5-22b-ic-lora-layout-to-render-1.0", "deblur": "ltx-2.5-22b-ic-lora-deblur-1.0",
         "color": "ltx-2.5-22b-ic-lora-colorization-1.0", "restore": "ltx-2.5-22b-ic-lora-restore-1.0",
         "clean": "ltx-2.5-22b-ic-lora-clean-plate-1.0", "night": "ltx-2.5-22b-ic-lora-day-to-night-1.0"}
for k, n in NAMES.items():
    ok(v2v._builtin("ltx25", n) is not None, f"{k}: builtin found")
ok(v2v._builtin("ltx23", NAMES["deblur"]) is None, "an LTX 2.3 folder gets no 2.5 profile")
ok(prof(NAMES["layout"])["picture"] == "required" and prof(NAMES["layout"])["prompt"] == "required" and prof(NAMES["layout"])["stages"] == 2, "layout: picture + prompt required, 2 stages")
ok(prof(NAMES["restore"])["picture"] == "optional" and prof(NAMES["restore"])["prompt"] == "required", "restore: picture optional, prompt required")
ok(all(prof(NAMES[k])["picture"] == "none" for k in ("deblur", "color", "clean", "night")), "the others take no picture")
ok(prof("ltx-2.5-22b-ic-lora-alpha-gen-1.0")["picture"] == "none", "alpha-gen keeps its profile")
ok(prof("ltx-2.5-22b-ic-lora-water-simulation-1.0")["prompt"] == "optional", "an unknown IC-LoRA keeps the defaults")
ok(all(prof(n)["note"] for n in NAMES.values()), "every new profile has a help line")
ok(v2v.key_of(prof("ltx-2.5-22b-ic-lora-alpha-gen-1.0")).get("picture") is None, "picture none is left out of the key (old results stay)")
ok(v2v.key_of(prof(NAMES["layout"])).get("picture") == "required", "picture required is in the key")

print("prompt frames")
d = prof(NAMES["deblur"])
t = v2v.prompt_of(d, "a squirrel on a rock")
ok(t.startswith("Reference shows a squirrel on a rock, heavily out of focus. Edited shows the same scene in sharp focus. DEBLUR."), "deblur frame")
ok(t.endswith("only focus and sharpness differ."), "deblur frame end")
own = "Reference shows a fox. Edited shows it sharp. DEBLUR a fox."
ok(v2v.prompt_of(d, own) == own, "deblur: a text with the trigger goes in as it is")
ok("a scene" in v2v.prompt_of(d, ""), "deblur: an empty text uses the template")
c = v2v.prompt_of(prof(NAMES["color"]), "a rabbit among boulders, brown fur")
ok("Reference shows a rabbit among boulders, brown fur in grayscale." in c and "COLORIZE a rabbit among boulders, brown fur." in c, "colorization frame")
ok(v2v.prompt_of(prof(NAMES["color"]), "x COLORIZE a red car") == "x COLORIZE a red car", "colorization: trigger kept as is")
n = v2v.prompt_of(prof(NAMES["night"]), "a street with shops, warm lamps")
ok(n.startswith("A realistic nighttime scene: a street with shops, warm lamps. Only the lighting changes"), "day-to-night frame")
ok(v2v.prompt_of(prof(NAMES["night"]), "A realistic nighttime scene: a pier.") == "A realistic nighttime scene: a pier.", "day-to-night: own frame kept")
cp = v2v.prompt_of(prof(NAMES["clean"]), "an open-plan office")
ok(cp.startswith("An empty clean plate of the exact same location: an open-plan office, with no people"), "clean-plate frame")
ok(v2v.prompt_of(prof(NAMES["restore"]), "a 1954 kitchen, warm light") == "a 1954 kitchen, warm light", "restore: no frame")
ok(v2v.prompt_of(prof(NAMES["layout"]), "A forest path at dawn.") == "A forest path at dawn.", "layout: no frame")
h3 = v2v.profile(info("character-swap-v1", "h3"))
ok(v2v.prompt_of(h3, "x").startswith("<Video 1>."), "H3 prompt_of is as before")
ok(v2v.prompt_of(v2v.profile(info("3dreal-v1", "ltx23")), "a city") == "3DREAL. a city", "LTX 2.3 lead is as before")
ok(v2v.prompt_of(prof("ltx-2.5-22b-ic-lora-alpha-gen-1.0"), "x") == "", "prompt none is as before")

print("picture required")
ok(v2v.picture_error(prof(NAMES["layout"]), [], "L") is not None, "layout without a picture: an error")
ok(v2v.picture_error(prof(NAMES["layout"]), [Path("a.png")], "L") is None, "layout with a picture: fine")
ok(v2v.picture_error(prof(NAMES["restore"]), [], "R") is None, "restore: a picture is optional")

print("ltx_ic with / without the look picture")
args = ("ltx25", "p", 768, 448, 49, 1, "pre", "clip.mp4", [("l.safetensors", 1.0)])
g0 = other_graphs.ltx_ic(*args, 1.0, 2)
ok("look" not in g0 and "look1" not in g0 and g0["av1"]["inputs"]["video_latent"] == ["guide1", 2], "without look: no look nodes, as before")
g = other_graphs.ltx_ic(*args, 1.0, 2, "look.png")
ok(g["look"]["class_type"] == "LoadImage" and g["look"]["inputs"]["image"] == "look.png", "LoadImage of the picture")
for k in (1, 2):
    L = g[f"look{k}"]
    ok(L["class_type"] == "RemiqoraLTXRefImage", f"stage {k}: look node")
    ok(L["inputs"]["positive"] == [f"guide{k}", 0] and L["inputs"]["negative"] == [f"guide{k}", 1] and L["inputs"]["latent"] == [f"guide{k}", 2]
       and L["inputs"]["image"] == ["look", 0] and L["inputs"]["strength"] == 1.0, f"stage {k}: look reads the clip guide's outputs")
    ok(g[f"av{k}"]["inputs"]["video_latent"] == [f"look{k}", 2], f"stage {k}: av reads look latent")
    ok(g[f"cfg{k}"]["inputs"]["positive"] == [f"look{k}", 0] and g[f"cfg{k}"]["inputs"]["negative"] == [f"look{k}", 1], f"stage {k}: cfg reads look conditioning")
    ok(g[f"crop{k}"]["inputs"]["positive"] == [f"look{k}", 0] and g[f"crop{k}"]["inputs"]["negative"] == [f"look{k}", 1], f"stage {k}: crop reads look conditioning")
ok(g["guide1"]["inputs"]["frame_idx"] == 0, "the clip stays at frame 0")
ok(g["guide2"]["inputs"]["positive"] == ["crop1", 0], "stage 2 starts from the cropped stage 1")
g1 = other_graphs.ltx_ic(*args, 1.0, 1, "look.png")
ok("look1" in g1 and "look2" not in g1 and g1["crop1"]["inputs"]["positive"] == ["look1", 0], "one stage: one look node")
ok(json.dumps(g1)[0] == "{", "graph serialises")
src = (ROOT / "app" / "engine" / "h3nodes.py").read_text(encoding="utf-8")
ok('"RemiqoraLTXRefImage": RemiqoraLTXRefImage' in src and "-1" in src and "attach_guide_latent" in src, "the node is defined and registered")
ok("class RemiqoraLTXRefImage" in src and "causal_fix=True" in src, "frame -1 as is, causal fix for one frame")

print("Slow-Motion speed")
SLOW = "ltx25:d0/ltx-2.5-22b-lora-slow-motion-control-1.0.safetensors"
OTHER = "ltx25:d0/other.safetensors"
ok(loras.slow_speed([{"id": OTHER, "strength": 1}]) == 1.0, "no slow-motion LoRA: speed 1")
ok(loras.slow_speed([{"id": SLOW, "strength": 1}]) == 0.5, "default speed 0.5")
ok(loras.slow_speed([{"id": SLOW, "strength": 1, "speed": 0.2}]) == 0.2, "speed 0.2")
ok(loras.slow_speed([{"id": SLOW, "strength": 1, "speed": 0.01}]) == 0.1, "clamped to 0.1")
ok(loras.slow_speed([{"id": "d0/ltx-2.5-22b-lora-slow-motion-control-1.0.safetensors", "strength": 1}]) == 1.0, "an H3-folder file is not the LTX 2.5 one")
gs = other_graphs.ltx25("p", 768, 448, 49, 1, "pre", [], speed=0.2)
ok(gs["cond"]["inputs"]["frame_rate"] == 120.0, "speed 0.2 -> frame_rate 120.0")
ok(other_graphs.ltx25("p", 768, 448, 49, 1, "pre", [], speed=0.5)["cond"]["inputs"]["frame_rate"] == 48.0, "speed 0.5 -> 48.0")
ok(other_graphs.ltx25("p", 768, 448, 49, 1, "pre", [])["cond"]["inputs"]["frame_rate"] == 24.0, "no speed -> 24.0, as before")
ok(gs["save"]["inputs"]["fps"] == 24.0 if "save" in gs and "fps" in gs["save"]["inputs"] else True, "the video is still saved at 24 fps")
from app import jobs  # noqa: E402
gj = jobs.scene_graph("ltx25", "p", 768, 448, 49, 1, "pre", [], speed=0.2)
ok(gj["cond"]["inputs"]["frame_rate"] == 120.0, "jobs.scene_graph passes the speed")
key = lambda items: render.scene_key("p", 1, 768, 448, 49, items, None, [], "ltx25")  # noqa: E731
a, b, c_ = (key([{"id": SLOW, "strength": 1, "speed": s}]) for s in (0.5, 0.2, 1.0))
ok(a != b and a != c_, "the scene key changes with the speed")
ok(key([{"id": SLOW, "strength": 1}]) == a, "no speed in the item = the default 0.5")
ok(key([{"id": OTHER, "strength": 1, "speed": 0.2}]) == key([{"id": OTHER, "strength": 1}]), "speed of another LoRA changes nothing")
ok(render.scene_key("p", 1, 768, 448, 49, [], None, [], "ltx23") == render.scene_key("p", 1, 768, 448, 49, [{"id": SLOW, "strength": 1, "speed": 0.2}], None, [], "ltx23"), "a model without it: key untouched")

print("side files are not in the library")
tmp = Path(tempfile.mkdtemp())
write_st(tmp / "ltx-2.5-22b-ic-lora-sdr-to-hdr-scene-emb.safetensors", {"video_context": [1, 4096], "audio_context": [1, 2048]})
write_st(tmp / "real.safetensors", {"transformer_blocks.0.attn1.to_q.lora_A.weight": [8, 64], "transformer_blocks.0.attn1.to_q.lora_B.weight": [64, 8]})
write_st(tmp / "x-emb.safetensors", {"foo": [1, 2]})
saved = config.LTX25_LORA_DIRS
config.LTX25_LORA_DIRS = [tmp]
try:
    names = [x.name for x in loras.Library("ltx25", "LTX25_LORA_DIRS").scan()]
finally:
    config.LTX25_LORA_DIRS = saved
ok(names == ["real"], f"only the real LoRA is listed ({names})")

print("all ok" if not failed else "FAILED")
sys.exit(1 if failed else 0)
