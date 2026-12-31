"""FLUX.3 Klein as the picture-by-reference model (no GPU): the graph, the prompt's reference names, the setting, the cache keys.

  .venv/Scripts/python.exe tools/test_flux3.py
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

os.environ.pop("PIC_REF_MODEL", None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from app import config, models_page, picture, settings  # noqa: E402
from app.engine import other_graphs as og  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="flux3_"))
settings.FILE = TMP / "settings.json"   # never this computer's own settings
BAD = 0


def ok(cond, text):
    global BAD
    BAD += not cond
    print(("ok   " if cond else "FAIL ") + text)


print("the prompt")
ok(og.flux3_prompt("The woman in the first image stands in the place in the second image.", 2)
   == "The woman in <ref_image_0> stands in the place in <ref_image_1>.", "the first / second image -> tags")
ok(og.flux3_prompt("The first image, with a red car.", 1) == "<ref_image_0>, with a red car.", "at the start of a sentence")
ok(og.flux3_prompt("People from the first and the second image.", 2) == "People from <ref_image_0> and <ref_image_1>.", "«the first and the second image»")
ok(og.flux3_prompt("the first image and the third image", 1) == "<ref_image_0> and the third image", "a picture that was not given keeps its words")
ok(og.flux3_prompt("Her first smile, the second floor.", 2) == "Her first smile, the second floor.", "other ordinals are left alone")

print("the graph")
g = og.flux3_edit("the first image", ["a.png", "b.png"], 1344, 768, 7, "x")
s = g["fsample"]
ok(s["class_type"] == "KSampler" and s["inputs"]["steps"] == 16 and s["inputs"]["cfg"] == 1.0 and s["inputs"]["sampler_name"] == "euler", "16 steps, no CFG, euler")
ok(s["inputs"]["positive"] == ["fref1", 0] and s["inputs"]["negative"] == ["frefn1", 0], "both references on both conditionings")
ok(g["fclip"]["inputs"]["type"] == "flux3" and g["fpos"]["inputs"]["text"] == "<ref_image_0>", "encoder type flux3, the prompt with tags")
ok(all(v[0] in g for n in g.values() for v in n["inputs"].values() if isinstance(v, list)), "no link to a removed node")
ok(og.flux3_edit("a cat", [], 64, 64, 1, "x")["fsample"]["inputs"]["sampler_name"] == "er_sde", "from the words alone: er_sde")

print("the setting")
ok(config.PIC_REF_MODEL == "flux2" and picture.edit_model() == "flux2", "FLUX.2 by default")
ok(picture.edit_key() == [config.FLUX2_UNET], "FLUX.2's cache key is what it was before FLUX.3")
settings.update({"PIC_REF_MODEL": True})
ok(config.PIC_REF_MODEL == "flux3" and picture.edit_name() == "FLUX.3 Klein", "the switch turns FLUX.3 on")
ok(picture.edit_key() != [config.FLUX2_UNET], "another key for FLUX.3")
row = next(p for p in models_page._params("flux3") if p["key"] == "PIC_REF_MODEL")
ok(row["kind"] == "switch" and row["value"] is True and row["default"] is False, "the page shows it as a switch")
ok(all(t in models_page._EN for sl in models_page.SLOTS if sl.section == "flux3" for t in (sl.title, sl.text) if t != "VAE"), "the slots have English texts")
ok(all(t in models_page._EN for _, a, b in models_page.PARAMS["flux3"] for t in (a, b)), "the parameters have English texts")

print("edit() without a GPU")
runs = []


class Comfy:
    model, warm, folders = "flux2", True, None

    async def ensure(self): pass
    async def free(self): runs.append("free")

    async def run(self, graph, *_):
        runs.append(graph)
        out = TMP / "out.png"
        out.write_bytes(b"x")
        return out


async def nothing(*_a): return []
picture.COMFY, picture.edit_problem = Comfy(), lambda model=None: None
picture.output_files = lambda out: [str(out)]
picture.llm.SERVER.stop = nothing
picture.jobs.comfy_loras = nothing
picture.timings.record = lambda key, *_a: runs.append(key)
config.COMFY_INPUT = Path(tempfile.mkdtemp())
ref = TMP / "ref.png"
ref.write_bytes(b"x")
for lo in ([{"id": "flux2:d0/a.safetensors", "strength": 1}], []):
    job = SimpleNamespace(progress={}, phase="", step=0, steps=0)
    runs.clear()
    asyncio.run(picture.edit(job, "the first image", [ref], 1, 64, 64, TMP / "d.png", lo))
    graph = next(r for r in runs if isinstance(r, dict))
    ok(graph["fclip"]["inputs"]["type"] == "flux3" and "flux3:64x64" in runs and job.steps == 16, "FLUX.3's graph, its own timing")
    ok(bool(job.progress.get("notes")) == bool(lo), "FLUX.2 LoRA left out and said" if lo else "no LoRA - no note")
    ok(job.progress["drawer"] == "FLUX.3 Klein" and not list(config.COMFY_INPUT.iterdir()), "the status bar's name; the references cleaned up")
ok("free" not in runs and picture.COMFY.model == "flux3", "the model stays in memory for the next picture")
settings.update({"PIC_REF_MODEL": False})
job = SimpleNamespace(progress={}, phase="", step=0, steps=0)
runs.clear()
asyncio.run(picture.edit(job, "the first image", [ref], 1, 64, 64, TMP / "d.png"))
ok("free" in runs and any(isinstance(r, dict) and r["fclip"]["inputs"]["type"] == "flux2" for r in runs), "switched back: FLUX.3 out, FLUX.2 draws")
print("FAILED" if BAD else "all ok", BAD)
sys.exit(bool(BAD))
