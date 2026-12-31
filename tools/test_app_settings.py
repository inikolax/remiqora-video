"""The «Настройки» page's server side, without a GPU: /api/app-settings returns the moved keys, accepts them under the same
settings.json keys, the H3 card no longer lists COMFY_ATTENTION, and the worker still reads the saved value.

    .venv\\Scripts\\python.exe tools\\test_app_settings.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, main, models_page, settings, videomodels  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    print(("  ok   " if cond else "  FAIL ") + what)
    failed += 0 if cond else 1


KEYS = [k for k in settings.KEYS]
REAL = {k: getattr(config, k) for k in KEYS}
REAL_FILE = settings.FILE
tmp = tempfile.TemporaryDirectory()
settings.FILE = Path(tmp.name) / "settings.json"   # never the real data/settings.json
try:
    print("the page's view")
    view = main.app_settings_get()
    ok({"engine", "folders", "tools", "writer"} <= set(view), "engine, folders, tools and writer are there")
    ok([p["key"] for p in view["engine"]["params"]] == ["COMFY_ATTENTION"], "the engine section carries the fast-attention switch")
    ok(view["engine"]["params"][0]["kind"] == "switch" and isinstance(view["engine"]["params"][0]["value"], bool), "it is a switch with a bool value")
    tools = {t["key"] for t in view["tools"]}
    ok({"COMFY_DIR", "COMFY_PYTHON", "LLAMA_SERVER_BIN", "FFMPEG", "FFPROBE", "RIFE_BIN", "RTX_VSR", "H3_REF_DIR"} <= tools, "every tool path moved to the page")
    ok({f["key"] for f in view["folders"]} == {"H3_MODEL_ROOTS", "LORA_DIRS", "LTX25_LORA_DIRS", "LTX23_LORA_DIRS", "WAN_LORA_DIRS",
                                              "KREA_LORA_DIRS", "MOSS_LORA_DIRS", "FLUX2_LORA_DIRS", "LLM_DIRS"}, "model roots and the LoRA / GGUF folders are listed")
    ok(view["writer"]["ctx"] == config.LLM_CTX and view["writer"]["contexts"] == list(settings.CONTEXTS), "the writer's context and its choices")
    ok({"COMFY_ATTENTION", "LLM_CTX", "COMFY_DIR"} <= set(view["values"]), "the plain settings are in `values`")

    print("the H3 card")
    snap = models_page.snapshot()
    h3 = [p["key"] for p in snap["sections"]["h3"]["params"]]
    ok("COMFY_ATTENTION" not in h3 and h3 == ["H3_TE_AHEAD"], "H3 parameters: only H3_TE_AHEAD is left")
    ok("tools" not in snap["sections"], "the models page no longer has a Tools section")
    ok(all("COMFY_ATTENTION" not in [p["key"] for p in s["params"]] for s in snap["sections"].values()), "no card lists COMFY_ATTENTION")

    print("the video models' weights")
    import struct
    from app.engine import graphs, other_graphs

    def weights(kind: str, name: str, *tensors: str, shape: tuple = (0,)) -> None:
        d = Path(tmp.name) / "roots" / kind
        d.mkdir(parents=True, exist_ok=True)
        head = json.dumps({t: {"dtype": "U8", "shape": list(shape), "data_offsets": [0, 0]} for t in tensors}).encode()
        (d / name).write_bytes(struct.pack("<Q", len(head)) + head)

    def save(key: str, name: str) -> dict:
        got = asyncio.run(main.app_settings_post(main.SettingsPatch(values={key: name})))
        return {w["slot"]["key"]: w["slot"] for w in got["weights"]}

    DM, P = "diffusion_models", "model.diffusion_model."
    h3 = ("audio_patch_proj.weight", "video_patch_proj.weight", "adaln_t_table")
    ltx = (P + "audio_patchify_proj.weight", P + "transformer_blocks.0.attn1.to_q.weight")
    full = (*ltx, "text_embedding_projection.video_aggregate_embed.weight", "vae.a", "audio_vae.a", "vocoder.a")
    wan = ("patch_embedding.weight", "text_embedding.0.weight")
    official = {"H3_UNET": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                "LTX25_UNET": "ltx-2.5-22b-distilled-transformer-comfy-int8-convrot.safetensors",
                "LTX23_CKPT": "ltx-2.3-22b-dev-fp8.safetensors", "WAN_UNET": "wan2.2_ti2v_5B_fp16.safetensors"}
    weights(DM, official["H3_UNET"], *h3)
    weights(DM, "A_TURBO.safetensors", *h3)                      # the four fine-tunes: nothing in the name says the model
    weights(DM, "minimax_h3_image_x.safetensors", *h3)           # H3's picture model, whatever is inside
    weights(DM, "h3_renamed.safetensors", "blocks.0.weight")     # a name that lies: the header decides
    weights(DM, "A_ref2va.safetensors", *h3)                     # Ref2VA is another role
    weights(DM, official["LTX25_UNET"], *ltx, P + "keyframes_abs_pos_embedding")
    weights(DM, "B.safetensors", *ltx, P + "keyframes_abs_pos_embedding")
    weights(DM, official["WAN_UNET"], *wan, shape=(3072, 48, 1, 2, 2))
    weights(DM, "C.safetensors", *wan, shape=(3072, 48, 1, 2, 2))
    weights(DM, "C_14B.safetensors", *wan, shape=(5120, 16, 1, 2, 2))   # another WAN: not for the 5B
    weights(DM, "other.safetensors", "blocks.0.weight")
    weights("checkpoints", official["LTX23_CKPT"], *full)
    weights("checkpoints", "D_distilled.safetensors", *full)
    weights("checkpoints", "D_no_vae.safetensors", *ltx)         # the transformer alone: the graph has no VAE to take
    (Path(tmp.name) / "roots" / DM / "broken.safetensors").write_bytes(b"abc")
    roots, ref_dir, engine = config.H3_MODEL_ROOTS, config.H3_REF_DIR, config.ENGINE
    config.H3_MODEL_ROOTS, config.H3_REF_DIR, config.ENGINE = [Path(tmp.name) / "roots"], Path(tmp.name) / "none", "local"
    for k, name in official.items():
        setattr(config, k, name)
    try:
        for k, own in {"H3_UNET": "A_TURBO", "LTX25_UNET": "B", "LTX23_CKPT": "D_distilled", "WAN_UNET": "C"}.items():
            slot = {w["slot"]["key"]: w["slot"] for w in main.app_settings_get()["weights"]}[k]
            ok([f["name"] for f in slot["files"]] == [official[k], own + ".safetensors"], f"{k}: the official file and the fine-tune known by its header, nothing else")
            ok(slot["current"] == official[k] and slot["ok"] and bool(slot["files"][0]["repo"]) and not slot["files"][1]["repo"], f"{k}: the official one is current and marked by its source")
        lora = lambda: other_graphs._ltx23_loaders("clip").get("lora_distilled", {}).get("inputs", {}).get("strength_model", 0)
        needs = lambda: config.LTX23_LORA in videomodels.weights_missing(videomodels.CARDS["ltx23"])
        speed = lambda k: {w["slot"]["key"]: w["slot"] for w in main.app_settings_get()["weights"]}[k]["speed"]
        ok(needs() and speed("LTX23_CKPT") == {"mark": "distilled", "lora": "Distilled-LoRA", "inside": False} and speed("WAN_UNET") is None, "LTX 2.3 dev needs its Distilled LoRA, said next to the choice")
        for k, bad in (("H3_UNET", ".."), ("H3_UNET", "nothing.safetensors"), ("H3_UNET", "minimax_h3_image_x.safetensors"), ("H3_UNET", "h3_renamed.safetensors"),
                       ("H3_UNET", "A_ref2va.safetensors"), ("WAN_UNET", "C_14B.safetensors")):
            try:
                settings.update({k: bad})
                ok(False, f"{k}: {bad} is refused")
            except ValueError:
                ok(getattr(config, k) == official[k], f"{k}: {bad} is refused, the choice stays")
        half = Path(tmp.name) / "roots" / DM / "minimax_h3_half.safetensors"
        half.write_bytes(b"abc")
        ok(half.name in [f["name"] for f in models_page.slot_view(next(s for s in models_page.SLOTS if s.key == "H3_UNET"))["files"]], "a header that can't be read: the name decides")
        half.unlink()
        ok(bool(graphs.h3_turbo_lora()) and lora() == other_graphs.LTX23_LORA_STRENGTH, "the official H3 and LTX 2.3 dev take their speed-up LoRA")
        for k, own in {"H3_UNET": "A_TURBO", "LTX25_UNET": "B", "LTX23_CKPT": "D_distilled", "WAN_UNET": "C"}.items():
            got = save(k, own + ".safetensors")[k]
            ok(got["current"] == own + ".safetensors" == json.loads(settings.FILE.read_text(encoding="utf-8"))[k] and got["ok"], f"{k}: the choice is saved")
        ok(graphs.h3_turbo_lora() is None and lora() == 0, "TURBO H3 and a distilled LTX 2.3 shoot without it")
        ok(not needs() and speed("LTX23_CKPT")["inside"] and speed("H3_UNET")["inside"], "... do not ask for its file, and the choice says so")
        spare = {s["key"]: s["optional"] for x in models_page.snapshot()["sections"].values() for s in x.get("slots", [])}
        ok(spare["LTX23_LORA"] and spare["H3_TURBO_LORA"], "... and the cards do not call it missing")
        ok({s["key"] for x in models_page.snapshot()["sections"].values() for s in x.get("slots", []) if s["main"]} == {*official, "MOSS_UNET"}, "the cards mark the same four slots and MOSS Image's")
        weights(DM, "Anything.safetensors", "model.diffusion_model.shared_block_modulation.weight", "model.diffusion_model.layers.0.proj.qkv.weight")
        moss = next(s for s in models_page.snapshot()["sections"]["moss"]["slots"] if s["key"] == "MOSS_UNET")
        ok("Anything.safetensors" in [f["name"] for f in moss["files"]] and {w["id"] for w in main.app_settings_get()["weights"]}.isdisjoint({"moss"}), "MOSS's own file is known by its header; the videos' list stays the videos'")
    finally:
        config.H3_MODEL_ROOTS, config.H3_REF_DIR, config.ENGINE = roots, ref_dir, engine

    print("saving")
    asyncio.run(main.app_settings_post(main.SettingsPatch(values={"COMFY_ATTENTION": True})))
    ok(json.loads(settings.FILE.read_text(encoding="utf-8")).get("COMFY_ATTENTION") == "ck", "settings.json keeps the same key, value «ck»")
    ok(config.COMFY_ATTENTION == "ck", "config has it at once")
    config.COMFY_ATTENTION = "sdpa"
    settings.apply(settings.saved())   # a fresh start reads the file
    ok(config.COMFY_ATTENTION == "ck", "a restart reads the saved value")
    src = (ROOT / "app" / "engine" / "worker.py").read_text(encoding="utf-8")
    ok('--use-ck-attention' in src and 'config.COMFY_ATTENTION == "ck"' in src, "the worker launches with the flag from config.COMFY_ATTENTION")
    ok(main.app_settings_get()["engine"]["params"][0]["value"] is True, "the page reads it back as on")

    asyncio.run(main.app_settings_post(main.SettingsPatch(values={"COMFY_ATTENTION": ""})))
    ok("COMFY_ATTENTION" not in json.loads(settings.FILE.read_text(encoding="utf-8")), "«Вернуть» drops the key from the file")

    asyncio.run(main.app_settings_post(main.SettingsPatch(values={"LLM_CTX": 16384})))
    ok(main.app_settings_get()["writer"]["ctx"] == 16384 and json.loads(settings.FILE.read_text(encoding="utf-8"))["LLM_CTX"] == 16384, "the writer's context saves under LLM_CTX")
    folder = str(Path(tmp.name) / "lora")
    asyncio.run(main.app_settings_post(main.SettingsPatch(values={"LORA_DIRS": [folder]})))
    got = next(f for f in main.app_settings_get()["folders"] if f["key"] == "LORA_DIRS")
    ok([d["dir"] for d in got["dirs"]] == [folder] and got["own"], "a folder list saves under its own key and shows as set here")
    try:
        asyncio.run(main.app_settings_post(main.SettingsPatch(values={"NOPE": 1})))
        ok(False, "an unknown key is refused")
    except Exception as e:   # HTTPException 400
        ok(getattr(e, "status_code", 0) == 400, "an unknown key is refused")

    print("the old route still works")
    asyncio.run(main.models_settings(main.SettingsPatch(values={"COMFY_ATTENTION": True})))
    ok(config.COMFY_ATTENTION == "ck", "/api/models/settings accepts the moved key too")
finally:
    settings.FILE = REAL_FILE
    for k, v in REAL.items():
        setattr(config, k, v)
    tmp.cleanup()

print("FAILED" if failed else "all ok")
sys.exit(1 if failed else 0)
