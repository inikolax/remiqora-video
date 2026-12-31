"""The cache keys of the default models, pinned (no GPU): a change here makes every shot and picture already made «not shot».
Change a value below only together with a decision to reshoot them.

  .venv/Scripts/python.exe tools/test_model_keys.py
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app import config, facefix, picture, render, settings  # noqa: E402
from app.engine import graphs, other_graphs  # noqa: E402

BAD = 0


def ok(cond, text):
    global BAD
    BAD += not cond
    print(("ok   " if cond else "FAIL ") + text)


# the studio's own defaults, not this computer's .env and settings.json
SRC = (ROOT / "app" / "config.py").read_text(encoding="utf-8")
for k in settings.NAMES:
    if m := re.search(rf'^{k} = os\.environ\.get\("{k}", "([^"]*)"\)', SRC, re.M):
        setattr(config, k, m[1])
config.KREA_STEPS, config.MOSS_STEPS, config.MOSS_CFG, config.FLUX2_STEPS, config.FLUX3_STEPS = 8, 50, 3.0, 4, 16
config.PIC_TEXT_MODEL, config.PIC_REF_MODEL = "krea2", "flux2"
graphs.ref_lora_768_here = lambda: False
photo = ROOT / "tools" / "test_model_keys.py"   # any bytes: their hash is stubbed
render.file_sha = lambda p: "photo"


def scene(model: str, **kw) -> str:
    return render.scene_key("A quiet lake at dawn.", 7, 960, 544, 121, [], None, model=model, **kw)


got = {"h3": scene("h3"), "h3 ref": scene("h3", refs=[photo]), "ltx25": scene("ltx25"), "ltx23": scene("ltx23"), "wan5b": scene("wan5b"),
       "facefix": facefix.signature("ltx", 0.5, "a woman")}
PINNED = {"h3": "42daba653c5386a2", "h3 ref": "db800c077195c695", "ltx25": "49942f6c85c365cf", "ltx23": "cac09483b31d4f90",
          "wan5b": "995fa402eb5f7ae2", "facefix": "e865d23c"}
for k, v in got.items():
    ok(v == PINNED.get(k), f"{k}: {v}")
ok(picture.text_key("krea2") == ["krea2_turbo_int8_convrot.safetensors"], "Krea 2: its file alone")
ok(picture.text_key("moss") == ["moss_image_sft_int8_convrot.safetensors", "steps", 50, "cfg", 3.0], "MOSS Image: file, steps, CFG")
ok(picture.text_key("flux2") == picture.edit_key("flux2") == ["flux-2-klein-4b.safetensors"], "FLUX.2 Klein: its file alone")
ok(picture.edit_key("flux3") == ["flux3-image-klein-int8-convrot.safetensors", "steps", 16], "FLUX.3 Klein: file, steps")
lora = other_graphs._ltx23_loaders("te")["lora_distilled"]["inputs"]
ok(lora["strength_model"] == 0.5 and lora["lora_name"] == config.LTX23_LORA, "LTX 2.3 dev shoots with its Distilled LoRA as before")

print("FAILED" if BAD else "all ok")
sys.exit(1 if BAD else 0)
