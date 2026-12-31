"""MOSS Image as the picture-from-words model (no GPU): the graph, the setting, the cache keys, what it says when it can't draw.

  .venv/Scripts/python.exe tools/test_moss.py
"""
import asyncio
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

for k in ("PIC_TEXT_MODEL", "MOSS_STEPS", "MOSS_CFG"):
    os.environ[k] = ""   # not this computer's .env (load_dotenv keeps what is set)
os.environ["MOSS_STEPS"], os.environ["MOSS_CFG"] = "50", "3.0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.stdout.reconfigure(encoding="utf-8")

from app import config, models_page, picture, settings  # noqa: E402
from app.engine import other_graphs as og  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="moss_"))
settings.FILE = TMP / "settings.json"   # never this computer's own settings
config.PIC_TEXT_MODEL, config.MOSS_STEPS, config.MOSS_CFG, config.KREA_STEPS = "krea2", 50, 3.0, 8
BAD = 0


def ok(cond, text):
    global BAD
    BAD += not cond
    print(("ok   " if cond else "FAIL ") + text)


print("the graph")
g = og.moss("a cat", 1344, 768, 7, "x")
s = g["ksample"]["inputs"]
ok((s["steps"], s["cfg"], s["sampler_name"], s["scheduler"]) == (50, 3.0, "euler", "simple"), "the official recipe: 50 steps, CFG 3")
ok(g["kclip"]["inputs"]["type"] == "moss_image" and g["klatent"]["class_type"] == "EmptyFlux2LatentImage", "its encoder type, FLUX.2's latent")
ok(g["kneg"]["class_type"] == "CLIPTextEncode", "a real empty negative above CFG 1")
config.MOSS_STEPS, config.MOSS_CFG = 15, 1.0
g = og.moss("a cat", 1344, 768, 7, "x")
ok(g["ksample"]["inputs"]["steps"] == 15 and g["kneg"]["class_type"] == "ConditioningZeroOut", "a DMD variant: 15 steps, no negative at CFG 1")
ok(all(v[0] in g for n in g.values() for v in n["inputs"].values() if isinstance(v, list)), "no link to a missing node")
g = og.moss("a cat", 64, 64, 7, "x", loras=[("a.safetensors", 0.7)])
ok(any(n["class_type"].startswith("LoraLoader") and n["inputs"]["strength_model"] == 0.7 for n in g.values()) and g["ksample"]["inputs"]["model"] != ["kunet", 0], "its LoRA go between the weights and the sampler")
ok(og.krea2("a cat", 64, 64, 1, "x")["kclip"]["inputs"]["type"] == "krea2", "Krea's own graph is as it was")

print("the setting")
ok(picture.text_model() == "krea2" and picture.text_key() == [config.KREA_UNET], "Krea 2 by default, its cache key as before MOSS")
settings.update({"PIC_TEXT_MODEL": "moss"})
ok(config.PIC_TEXT_MODEL == "moss" and picture.text_name() == "MOSS Image", "the switch turns MOSS on")
key = picture.text_key()
settings.update({"MOSS_STEPS": 20})
ok(picture.text_key() != key, "other steps - another key")
row = next(p for p in models_page._params("moss") if p["key"] == "PIC_TEXT_MODEL")
ok(row["kind"] == "choice" and row["value"] == "moss" and [o["id"] for o in row["options"]] == ["krea2", "moss", "flux2", "flux3"], "the page shows it as a choice of four")
ok(all(any(p["key"] == "PIC_TEXT_MODEL" for p in models_page._params(s)) for s in ("krea", "moss", "flux2", "flux3")), "... on every picture model's card")
try:
    settings.update({"PIC_TEXT_MODEL": "sdxl"})
    ok(False, "an unknown model is refused")
except ValueError:
    ok(config.PIC_TEXT_MODEL == "moss", "an unknown model is refused")
ok(all(t in models_page._EN for sl in models_page.SLOTS if sl.section == "moss" for t in (sl.title, sl.text) if t != "VAE")
   and all(t in models_page._EN for _, a, b in models_page.PARAMS["moss"] for t in (a, b)), "every text has its English")

print("what it says")
real, engine = config.COMFY_DIR, config.ENGINE
has, models_page.has_file = models_page.has_file, lambda k: True
config.COMFY_DIR, config.ENGINE = TMP, "local"
ok("0.47" in (picture.problem() or ""), "an old ComfyUI core: said")
ok(picture.problem("krea2") is None, "Krea 2 is not touched by it")
core = TMP / "ComfyUI" / "comfy" / "text_encoders"
core.mkdir(parents=True)
(core / "moss_image.py").write_text("")
ok(picture.problem() is None, "a core that knows MOSS: ready")
config.ENGINE = "remote"
ok(bool(picture.problem()), "in the cloud: not yet, said")
config.ENGINE = "local"
models_page.has_file = lambda k: k != "MOSS_CLIP"
ok(config.MOSS_CLIP in (picture.problem() or ""), "a missing file is named")
models_page.has_file = lambda k: True

print("generate() without a GPU")
runs = []


class Comfy:
    model, warm, folders = "h3", True, None

    async def ensure(self): pass
    async def free(self): runs.append("free")

    async def run(self, graph, *_):
        runs.append(graph)
        out = TMP / "out.png"
        out.write_bytes(b"x")
        return out


async def nothing(*_a): return []
picture.COMFY, picture.output_files = Comfy(), lambda out: [str(out)]
picture.llm.SERVER.stop, picture._lora_names = nothing, nothing
picture.timings.record = lambda key, *_a: runs.append(key)


async def comfy_loras(_job, items): return [(x["id"], x["strength"]) for x in items]
picture.jobs.comfy_loras = comfy_loras


def draw(loras, pick=None):
    runs.clear()
    job = SimpleNamespace(progress={}, phase="", step=0, steps=0)
    return job, asyncio.run(picture.generate(job, "a cat", 1, 64, 64, TMP / "d.png", loras, pick))


job, notes = draw([{"id": "a.safetensors", "strength": 1}])
ok(next(r for r in runs if isinstance(r, dict))["kclip"]["inputs"]["type"] == "moss_image" and "moss:64x64" in runs, "MOSS's graph, its own timing")
ok("free" in runs and picture.COMFY.model == "moss" and job.progress["drawer"] == "MOSS Image", "the video model out first, the status bar's name")
ok(len(notes) == 1 and not draw([])[1], "Krea's LoRA left out and said; none - no note")
ok("free" not in runs, "the model stays in memory for the next picture")
asyncio.run(picture.ready(SimpleNamespace(progress={}, phase="", step=0, steps=0)))
ok(picture.COMFY.model == "krea2", "the face fix still gets Krea 2")
settings.update({"PIC_TEXT_MODEL": "krea2"})
job, notes = draw([{"id": "d0/k.safetensors", "strength": 1}, {"id": "moss:d0/m.safetensors", "strength": 0.6}], "moss")
g = next(r for r in runs if isinstance(r, dict))
ok(g["kclip"]["inputs"]["type"] == "moss_image" and config.PIC_TEXT_MODEL == "krea2", "a node's own MOSS draws while «Настройки» say Krea 2")
ok([n["inputs"]["lora_name"] for n in g.values() if "Lora" in n["class_type"]] == ["moss:d0/m.safetensors"] and len(notes) == 1, "only MOSS's LoRA goes in, the other is said")
job, _ = draw([])
ok(next(r for r in runs if isinstance(r, dict))["kclip"]["inputs"]["type"] == "krea2" and job.progress["drawer"] == "Krea 2", "switched back: Krea 2 draws")
for who, fl in (("flux2", 1), ("flux3", 0)):   # FLUX chosen for words: edit() without references, its own LoRA
    settings.update({"PIC_TEXT_MODEL": who})
    job, notes = draw([{"id": "d0/k.safetensors", "strength": 1}, {"id": "flux2:d0/f.safetensors", "strength": 0.6}])
    g = next(r for r in runs if isinstance(r, dict))
    ok("fsample" in g and not any(n["class_type"] in ("LoadImage", "ReferenceLatent") for n in g.values()) and g["fclip"]["inputs"]["type"] == who, f"{who}: draws from words, no reference")
    ok(f"{who}:64x64" in runs and job.progress["drawer"] == picture.TEXT_NAMES[who] and picture.COMFY.model == who, f"{who}: its timing and name")
    ok(sum("Lora" in n["class_type"] for n in g.values()) == fl and len(notes) == 1, f"{who}: LoRA that do not fit are left out and said")
settings.update({"PIC_TEXT_MODEL": "krea2"})
models_page.has_file = lambda k: k != "FLUX3_UNET"
ok(picture.problem() is None and config.FLUX3_UNET in (picture.problem("flux3") or ""), "FLUX.3 without its file: said, Krea 2 draws")
config.COMFY_DIR, config.ENGINE, models_page.has_file = real, engine, has

print("a «Картинка» node's own model, the LoRA folder")
from app import graph, loras  # noqa: E402


def art(**data):
    c = graph.Ctx.__new__(graph.Ctx)
    c.folder, c.pw, c.ph, c.auto_outfit = TMP, 64, 64, set()
    n = {"id": "p", "type": "picture", "data": {"prompt": "a cat", "seed": 1, **data}}
    c.by, c.memo = {"p": n}, {}
    c.inputs = lambda *_a: []
    return graph._evaluate(c, n, set())


both = [{"id": "d0/k.safetensors", "strength": 0.8}, {"id": "moss:d0/m.safetensors", "strength": 0.8}]
plain, own = art(), art(drawer="moss", loras=both)
ok(plain.key == graph._sha("krea2", "a cat", 1, 64, 64, "worker", config.KREA_UNET) == art(drawer="krea2").key, "a node without a choice keeps its old key")
ok(own.key != plain.key and [x["id"] for x in own.loras] == ["moss:d0/m.safetensors"] and not own.warn, "MOSS chosen: its key, its LoRA")
ok([x["id"] for x in art(loras=both).loras] == ["d0/k.safetensors"], "Krea takes its own from the same list")
ok(bool(art(drawer="moss", loras=both[:1]).warn), "only Krea's LoRA on MOSS: said on the node")
ok(art(model="flux2", drawer="flux3").key != art(model="flux2", drawer="flux2").key and art(model="flux2", drawer="moss").key == art(model="flux2").key, "by reference: FLUX.2 or FLUX.3, MOSS is not taken there")
settings.update({"PIC_TEXT_MODEL": "moss"})
ok(art(drawer="krea2").key == plain.key and art().key != plain.key, "MOSS in «Настройки»: a node with Krea 2 stays on it")
proj = {"pic_loras": {"krea": [{"id": "d0/k"}], "moss": [{"id": "moss:d0/m"}]}}
ok(picture.project_loras(proj, "krea") == [{"id": "moss:d0/m"}] and set(picture.pick_pic_loras(proj["pic_loras"])) == {"krea", "moss"}, "a video's portraits take MOSS's LoRA")
settings.update({"PIC_TEXT_MODEL": "krea2"})
ok(picture.project_loras(proj, "krea") == [{"id": "d0/k"}], "... and Krea's again when it is off")
fx = art(drawer="flux2", loras=both + [{"id": "flux2:d0/f.safetensors", "strength": 0.8}])
ok(fx.key != plain.key and [x["id"] for x in fx.loras] == ["flux2:d0/f.safetensors"] and not fx.warn, "FLUX.2 on a node from words: drawn by it, not by Krea")
settings.update({"PIC_TEXT_MODEL": "flux2"})
proj["pic_loras"]["flux2"] = [{"id": "flux2:d0/f"}]
ok(picture.project_loras(proj, "krea") == [{"id": "flux2:d0/f"}] and art().key == art(drawer="flux2").key and art(drawer="krea2").key == plain.key, "FLUX.2 for words: its LoRA for the portraits, its key; Krea's node stays")
settings.update({"PIC_TEXT_MODEL": "flux3"})
ok(picture.project_loras(proj, "krea") == [] and art(loras=both[:1]).warn, "FLUX.3: no LoRA, said on the node")
settings.update({"PIC_TEXT_MODEL": "krea2"})


def lora(name, *keys):
    import json
    import struct
    head = json.dumps({k: {"dtype": "F32", "shape": [1, 1], "data_offsets": [i * 4, i * 4 + 4]} for i, k in enumerate(keys)}).encode()
    (TMP / "loras").mkdir(exist_ok=True)
    (TMP / "loras" / name).write_bytes(struct.pack("<Q", len(head)) + head + b"\0" * 4 * len(keys))


for name, k in (("good", "diffusion_model.layers.0.proj.q"), ("kohya", "lora_unet_layers_0_proj_q"), ("krea", "diffusion_model.blocks.0.attn.wq")):
    lora(name + ".safetensors", k + ".lora_A.weight", k + ".lora_B.weight")
settings.update({"MOSS_LORA_DIRS": [str(TMP / "loras")]})
got = {x.name: x.verdict for x in loras.LIBRARIES["moss"].scan()}
ok(got == {"good": "ok", "kohya": "ok", "krea": "warn"}, f"its folder is read, a foreign LoRA is marked: {got}")
from app.engine import worker  # noqa: E402
ok(str(TMP / "loras") in worker.model_folders()["loras"], "the worker gets the folder")
view = models_page.snapshot()
ok(view["sections"]["moss"]["loras"]["key"] == "MOSS_LORA_DIRS" and view["drawers"] == {"text": "krea2", "ref": picture.edit_model()}, "the card has the folder, the page knows who draws")
print("FAILED" if BAD else "all ok", BAD)
sys.exit(bool(BAD))
