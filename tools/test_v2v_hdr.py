r"""SDR -> HDR in «Видео → видео» (Lightricks' LTX-2.5-22b-IC-LoRA-SDR-To-HDR), without a GPU: the colour math of
app/hdr.py against values from Lightricks' formulas (ltx_core/hdr.py, ltx_core/color/hlg.py, primaries.py), the same
math in h3nodes.py (its literals; in torch when the engine's venv is there), the profile by the file's name, the
graph's structure (video only, no text encoder, the float32 VAE both ways, no 8-bit save), ltx_ic left as it was, and
with ffmpeg + libx265 a small HLG master written and probed.

    .venv\Scripts\python.exe tools\test_v2v_hdr.py
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, hdr, v2v  # noqa: E402
from app.engine import other_graphs  # noqa: E402
from app.engine.remote import RemoteWorker  # noqa: E402

failed = 0
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


def close(a, b, tol=1e-6) -> bool:
    return bool(np.all(np.abs(np.asarray(a, dtype=np.float64) - np.asarray(b, dtype=np.float64)) <= tol))


# ---------- colour matrices: Bradford from the primaries (what colour.matrix_RGB_to_RGB does) ----------
def xyz(x, y):
    return np.array([x / y, 1.0, (1 - x - y) / y])


def npm(prim, white):
    p = np.stack([xyz(*q) for q in prim], axis=1)
    return p * np.linalg.solve(p, xyz(*white))


BRADFORD = np.array([[0.8951, 0.2664, -0.1614], [-0.7502, 1.7135, 0.0367], [0.0389, -0.0685, 1.0296]])


def rgb2rgb(sp, sw, dp, dw):
    s, d = BRADFORD @ xyz(*sw), BRADFORD @ xyz(*dw)
    cat = np.linalg.inv(BRADFORD) @ np.diag(d / s) @ BRADFORD
    return np.linalg.inv(npm(dp, dw)) @ cat @ npm(sp, sw)


D65, D60 = (0.3127, 0.3290), (0.32168, 0.33767)
AP1 = ((0.713, 0.293), (0.165, 0.830), (0.128, 0.044))
R709 = ((0.64, 0.33), (0.30, 0.60), (0.15, 0.06))
R2020 = ((0.708, 0.292), (0.170, 0.797), (0.131, 0.046))

print("colour math")
ok(close(hdr.AP1_TO_REC709, rgb2rgb(AP1, D60, R709, D65), 1e-12), "AP1 -> Rec.709 = Bradford from the primaries")
ok(close(hdr.REC709_TO_REC2020, rgb2rgb(R709, D65, R2020, D65), 1e-12), "Rec.709 -> Rec.2020 = from the primaries")
ok(close(hdr.AP1_TO_REC709[0], [1.70505, -0.62179, -0.08326], 1e-5), "AP1 -> Rec.709 = the published ACES matrix")
ok(close(hdr.REC709_TO_AP1.sum(axis=1), 1.0, 1e-9) and close(hdr.REC709_TO_REC2020.sum(axis=1), 1.0, 1e-9), "white stays white")

# ACEScct (AMPAS S-2016-001 as ltx_core.hdr): the break, known points, the round trip
x_brk = hdr.ACESCCT_X_BRK
ok(close(hdr.acescct_encode(np.array(x_brk)), hdr.ACESCCT_Y_BRK, 1e-12), "ACEScct at the 0.0078125 break = 0.155251141552511 (straight part)")
ok(close((np.log2(x_brk) + 9.72) / 17.52, hdr.ACESCCT_Y_BRK, 1e-12), "the log part meets it there")
ok(close(hdr.acescct_encode(np.array([0.0, 0.18, 1.0])), [0.0729055341958355, (np.log2(0.18) + 9.72) / 17.52, 9.72 / 17.52], 1e-12),
   "ACEScct of 0, 0.18, 1.0")
lin = np.concatenate([np.linspace(0, 0.0078125, 50), np.geomspace(0.0079, 200.0, 200)])
ok(close(hdr.acescct_decode(hdr.acescct_encode(lin)), lin, 1e-9 + 1e-9 * lin.max()), "ACEScct encode -> decode round trip")
ct = np.linspace(0.0729055341958355, 1.0, 300)
ok(close(hdr.acescct_encode(hdr.acescct_decode(ct)), ct, 1e-12), "ACEScct decode -> encode round trip")
ok(close(hdr.acescct_encode(np.array([1e9, -1.0])), [1.0, 0.0729055341958355]), "ACEScct clamps to [0, 1], negatives to 0")

# sRGB EOTF (IEC 61966-2-1)
ok(close(hdr.srgb_eotf(np.array([0.0, 0.04045, 0.5, 1.0])), [0.0, 0.04045 / 12.92, ((0.5 + 0.055) / 1.055) ** 2.4, 1.0], 1e-12),
   "sRGB EOTF at 0, the break, 0.5, 1")
ok(close(hdr.srgb_to_acescct(np.ones((1, 1, 3))), 9.72 / 17.52, 1e-9), "sRGB white -> ACEScct 0.5548 (linear 1.0)")
grey = hdr.srgb_to_acescct(np.full((1, 1, 3), 0.5))
ok(close(grey, (np.log2(((0.5 + 0.055) / 1.055) ** 2.4) + 9.72) / 17.52, 1e-9), "sRGB 0.5 grey -> its ACEScct")

# HLG (BT.2100 / ARIB STD-B67) and the roll-off
ok(close(hdr.hlg_oetf(np.array([0.0, 1 / 12, 1.0])), [0.0, 0.5, 1.0], 1e-6), "HLG OETF: 0, 1/12 -> 0.5, 1 -> 1")
ok(close(hdr.hlg_oetf(np.array([1 / 12 - 1e-9, 1 / 12 + 1e-9])), 0.5, 1e-6), "HLG OETF continuous at 1/12")
ok(close(hdr.hlg_inverse_oetf(0.5), 1 / 12, 1e-12) and close(hdr.hlg_oetf(np.array(hdr.hlg_inverse_oetf(0.75))), 0.75, 1e-9),
   "HLG inverse OETF: 0.5 -> 1/12, 0.75 round trip")
ok(close(hdr.WHITE_X, 0.26496256, 1e-7), "diffuse white's linear HLG level = inverse OETF(0.75) = 0.26496")
ok(close(hdr.hlg_oetf(hdr.rolloff(np.array(1.0))), 0.75, 1e-9), "roll-off: linear 1.0 -> HLG signal 0.75")
e = 1e-6
slope_lo = (hdr.rolloff(np.array(1.0)) - hdr.rolloff(np.array(1.0 - e))) / e
slope_hi = (hdr.rolloff(np.array(1.0 + e)) - hdr.rolloff(np.array(1.0))) / e
ok(close(slope_lo, slope_hi, 1e-5), "roll-off: the slope continuous at 1.0")
r = hdr.rolloff(np.array([2.0, 8.0, 20.0, 40.0]))
ok(bool(np.all(np.diff(r) > 0) and np.all(r < 1.0) and r[-1] > 0.999 and hdr.rolloff(np.array(1e6)) <= 1.0), "roll-off: highlights rise toward 1.0, never past it")
white = np.full((2, 2, 3), 9.72 / 17.52)
ok(close(hdr.acescct_to_hlg(white), 0.75, 1e-6), "ACEScct white -> HLG 0.75 in all channels (the whole chain)")
ok(close(hdr.acescct_to_hlg(np.zeros((2, 2, 3))), 0.0), "ACEScct 0 -> HLG 0")

# Y'CbCr BT.2020 NCL, limited, 4:2:0, 10 bit
raw = np.frombuffer(hdr.yuv420p10(np.full((2, 2, 3), 0.75)), dtype="<u2")
ok(list(raw) == [721] * 4 + [512, 512], "yuv420p10: grey 0.75 -> Y 721, Cb Cr 512")
red = np.zeros((2, 2, 3))
red[..., 0] = 1.0
raw = np.frombuffer(hdr.yuv420p10(red), dtype="<u2")
ok(raw[0] == round(64 + 876 * 0.2627) and raw[5] == 960, "yuv420p10: red -> Y of Kr 0.2627, Cr at the top (960)")
pic = hdr.sdr_picture(white)
ok(pic.dtype == np.uint8 and 240 <= int(pic[0, 0, 0]) <= 250, "SDR thumbnail: white rolled off just under 255, not clipped")

# ---------- h3nodes.py: the same constants (its literals), the same math in torch ----------
print("h3nodes")
src = (ROOT / "app" / "engine" / "h3nodes.py").read_text(encoding="utf-8")
lit = {}
for node in ast.parse(src).body:
    if isinstance(node, ast.Assign):
        try:
            value = ast.literal_eval(node.value)
        except (ValueError, TypeError, SyntaxError):
            continue
        for t in node.targets:
            names = [x.id for x in t.elts] if isinstance(t, ast.Tuple) else [getattr(t, "id", None)]
            values = value if isinstance(t, ast.Tuple) else [value]
            lit.update(zip(names, values))
ok(close(lit["REC709_TO_AP1"], hdr.REC709_TO_AP1, 1e-12), "its Rec.709 -> AP1 = inverse of hdr's AP1 -> Rec.709")
ok([lit[k] for k in ("_ACESCCT_A", "_ACESCCT_B", "_ACESCCT_X_BRK", "_ACESCCT_LOG_M", "_ACESCCT_LOG_B")] ==
   [hdr.ACESCCT_A, hdr.ACESCCT_B, hdr.ACESCCT_X_BRK, hdr.ACESCCT_LOG_M, hdr.ACESCCT_LOG_B], "its ACEScct constants = hdr's")
ok([lit[k] for k in ("_SRGB_A", "_SRGB_THRESHOLD", "_SRGB_SLOPE", "_SRGB_GAMMA")] ==
   [hdr.SRGB_A, hdr.SRGB_THRESHOLD, hdr.SRGB_SLOPE, hdr.SRGB_GAMMA], "its sRGB constants = hdr's")
ok(lit["ACESCCT_CODES"] == hdr.CODE_MAX, "its 16-bit codes = what hdr reads back")
mapped = re.search(r"NODE_CLASS_MAPPINGS\.update\(\{(.*?)\}\)", src, re.S)
ours = set(re.findall(r'"(Remiqora\w+)"', mapped.group(1))) if mapped else set()
ok({"RemiqoraSRGBToACEScct", "RemiqoraLoraSceneEmb", "RemiqoraVAELoaderFloat32", "RemiqoraSaveACEScct"} <= ours, "the new nodes are registered")

ENGINE_PY = ROOT / "engine" / ".venv" / "Scripts" / "python.exe"
CORE = ENGINE_PY.parent.parent.parent / "ComfyUI"
EMB_DIRS = [*config.LTX25_LORA_DIRS, *([Path(os.environ["HDR_EMB_DIR"])] if os.environ.get("HDR_EMB_DIR") else [])]   # the real file, when here
EMB = next((p for d in EMB_DIRS if d.is_dir() for p in d.glob("*scene*emb*.safetensors")), None)
TORCH_CHECK = r"""
import importlib.util, json, sys
import numpy as np, torch
sys.path.insert(0, sys.argv[2])
spec = importlib.util.spec_from_file_location("h3nodes", sys.argv[1]); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
rng = np.random.default_rng(1)
x = np.concatenate([rng.random((4000, 3)), np.eye(3), np.zeros((1, 3)), np.ones((1, 3))]).astype(np.float32)
out = {"aces": m.srgb_to_acescct(torch.from_numpy(x)).numpy().tolist(), "x": x.tolist()}
ctx = m.scene_context({"video_context": torch.zeros(1024, 4096, dtype=torch.bfloat16), "audio_context": torch.ones(1024, 2048, dtype=torch.bfloat16)})
out["ctx"] = [list(ctx.shape), float(ctx[0, 0, 4095]), float(ctx[0, 0, 4096])]
if len(sys.argv) > 3:
    from safetensors.torch import load_file
    out["emb"] = list(m.scene_context(load_file(sys.argv[3])).shape)
print(json.dumps(out))
"""
if ENGINE_PY.exists() and CORE.is_dir():
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": ""}
    r = subprocess.run([str(ENGINE_PY), "-c", TORCH_CHECK, str(ROOT / "app" / "engine" / "h3nodes.py"), str(CORE),
                        *([str(EMB)] if EMB else [])], capture_output=True, text=True, env=env)
    if r.returncode:
        ok(False, "h3nodes in the engine's venv: " + r.stderr.strip()[-400:])
    else:
        res = json.loads(r.stdout.strip().splitlines()[-1])
        ref = hdr.srgb_to_acescct(np.array(res["x"], dtype=np.float64))
        ok(close(res["aces"], ref, 2e-6), "RemiqoraSRGBToACEScct's math (torch, float32) = hdr.srgb_to_acescct")
        ok(res["ctx"] == [[1, 1024, 6144], 0.0, 1.0], "scene_context: video + audio on the last axis -> [1, 1024, 6144]")
        if EMB:
            ok(res["emb"] == [1, 1024, 6144], f"the real {EMB.name} -> [1, 1024, 6144]")
else:
    print("  --  the engine's venv is not here: h3nodes' torch side not run")

# ---------- the profile by the file's name, the scene embedding beside it ----------
print("profile")
tmp = Path(tempfile.mkdtemp())
(tmp / "sub").mkdir()
lora = tmp / "sub" / "ltx-2.5-22b-ic-lora-sdr-to-hdr-1.0.safetensors"
for p in (lora, tmp / "sub" / "ltx-2.5-22b-ic-lora-sdr-to-hdr-scene-emb.safetensors", tmp / "sub" / "other-scene-emb.safetensors"):
    p.write_bytes(b"x")


def info(path: Path, model: str = "ltx25", comfy: str = "") -> SimpleNamespace:
    return SimpleNamespace(model=model, name=path.stem, path=path, ref_down=1, comfy_name=comfy or path.name, id="x")


prof = v2v.profile(info(lora))
ok(prof["out"] == "hdr" and prof["prompt"] == "none" and prof["stages"] == 1 and prof["max_frames"] == 97 and prof["sound"] == "source",
   "the SDR-To-HDR LoRA: out hdr, no prompt, one stage, 97 frames, the clip's sound")
ok(v2v.prompt_of(prof, "make it pop") == "", "it never gets a prompt")
ok("HDR" in prof["note"] and v2v.known(info(lora)), "it has a note and counts as known")
for name in ("LTX-2.5-22b-IC-LoRA-SDR-To-HDR", "sdr_to_hdr", "my sdr to hdr v2"):
    ok(v2v.profile(info(tmp / f"{name}.safetensors"))["out"] == "hdr", f"«{name}» is SDR-To-HDR")
emb_prof = v2v.profile(info(tmp / "sub" / "ltx-2.5-22b-ic-lora-sdr-to-hdr-scene-emb.safetensors"))
ok(emb_prof["out"] != "hdr", "the scene embedding file itself does not get the HDR profile")
ok(v2v.profile(info(tmp / "ltx-2.5-22b-ic-lora-alpha-gen.safetensors"))["out"] == "matte", "Alpha-Gen still a matte")
ok(v2v.profile(info(tmp / "x-sdr-to-hdr.safetensors", "ltx23"))["out"] == "video", "on LTX 2.3 the name means nothing")
ok(v2v.key_of(prof)["out"] == "hdr", "out hdr is in the result's key")
emb = v2v.scene_emb(info(lora, comfy=os.path.join("sub", lora.name)))
ok(emb == os.path.join("sub", "ltx-2.5-22b-ic-lora-sdr-to-hdr-scene-emb.safetensors"), f"scene_emb: the matching file, the LoRA's sub-path ({emb})")
lone = Path(tempfile.mkdtemp()) / "sdr-to-hdr.safetensors"
lone.write_bytes(b"x")
try:
    v2v.scene_emb(info(lone))
    ok(False, "no scene embedding -> an error")
except Exception as ex:  # noqa: BLE001
    ok("scene-emb" in str(ex), "no scene embedding -> a clear error")

# ---------- the graph ----------
print("graph")
for k in ("LTX25_UNET", "LTX25_VAE", "LTX25_AUDIO_VAE", "LTX25_CLIP", "LTX25_UPSCALER", "LTX23_CKPT", "LTX23_CLIP", "LTX23_LORA",
          "LTX23_UPSCALER"):
    setattr(config, k, k.lower() + ".safetensors")
names = [("plain.safetensors", 0.5), (os.path.join("sub", lora.name), 1.0)]
g = other_graphs.ltx_hdr(768, 512, 97, 7, "h3studio/v2v/t_0", "v2v_t_0.mp4", names, emb, 1.0)
types = {n["class_type"] for n in g.values()}
refs_ok = all(v[0] in g for n in g.values() for v in n["inputs"].values() if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str))
ok(refs_ok, "every link points to a node of the graph")
ok(not types & {"CLIPLoader", "CLIPTextEncode", "LTXAVTextEncoderLoader"}, "no text encoder: the scene embedding is the prompt")
ok(not types & {"LTXVEmptyLatentAudio", "LTXVConcatAVLatent", "LTXVSeparateAVLatent", "LTXVAudioVAEDecode"} and "avae" not in g,
   "video-only latent: no audio latent, no audio VAE")
ok(not types & {"SaveVideo", "CreateVideo", "SaveImage", "SaveAnimatedWEBP"}, "no 8-bit save")
ok(g["save"]["class_type"] == "RemiqoraSaveACEScct" and g["save"]["inputs"]["images"] == ["decode", 0], "16-bit save of the decode")
ok(g["vae"]["class_type"] == "RemiqoraVAELoaderFloat32" and g["vae"]["inputs"]["vae_name"] == config.LTX25_VAE, "the VAE loaded in float32")
ok(g["guide1"]["inputs"]["vae"] == ["vae", 0] and g["decode"]["inputs"]["vae"] == ["vae", 0] and "VAELoader" not in types,
   "float32 VAE for the guide's encode and the decode, no bf16 VAE")
ok(g["decode"]["class_type"] == "VAEDecodeTiled" and all(g["decode"]["inputs"][k] == v for k, v in other_graphs.HDR_TILES.items()),
   "tiled decode with HDR_TILES (temporal tiles too)")
ok(g["free"]["class_type"] == "RemiqoraFreeModels" and g["free"]["inputs"]["samples"] == ["crop1", 2], "every model out of VRAM before the fp32 decode")
ok(g["decode"]["inputs"]["samples"] == ["free", 0] and g["crop1"]["inputs"]["latent"] == ["sample1", 0], "the guide frames cropped before the decode")
ok(g["guide1"]["inputs"]["image"] == ["aces", 0] and g["aces"]["inputs"]["image"] == ["ref_parts", 0]
   and g["aces"]["class_type"] == "RemiqoraSRGBToACEScct", "the guide: the clip's frames converted to ACEScct in the graph")
ok(g["guide1"]["inputs"]["frame_idx"] == 0 and g["guide1"]["inputs"]["strength"] == 1.0 and g["guide1"]["inputs"]["iclora_parameters"] == ["iclora", 0],
   "IC guide at frame 0, strength 1, with the LoRA's IC parameters")
ok(g["lat1"]["class_type"] == "EmptyLTXVLatentVideo" and g["sample1"]["inputs"]["latent_image"] == ["guide1", 2], "the target from an empty latent (pure noise)")
ok(g["cfg1"]["class_type"] == "CFGGuider" and g["cfg1"]["inputs"]["cfg"] == 1.0, "CFGGuider at 1 (no CFG)")
ok(g["sampler1"]["inputs"]["sampler_name"] == "euler" and g["sigmas1"]["inputs"]["sigmas"] == other_graphs.LTX_SIGMAS_1,
   "euler on the distilled 8-step sigmas")
ok(other_graphs.LTX_SIGMAS_1.replace(" ", "") == "1.0,0.99375,0.9875,0.98125,0.975,0.909375,0.725,0.421875,0.0", "= DISTILLED_SIGMA_VALUES")
ok(g["emb"]["class_type"] == "RemiqoraLoraSceneEmb" and g["emb"]["inputs"]["lora_name"] == emb
   and g["cond"]["inputs"]["positive"] == ["emb", 0] and g["cond"]["inputs"]["frame_rate"] == 24.0, "conditioning: the scene embedding at 24 fps")
ok(g["unet"]["inputs"]["unet_name"] == config.LTX25_UNET and g["lora1"]["inputs"]["lora_name"] == names[-1][0]
   and g["iclora"]["inputs"]["iclora_model"] == ["lora1", 0] and g["cfg1"]["inputs"]["model"] == ["lora1", 0],
   "our distilled transformer, the IC-LoRA last: GetICLoRAParameters and the guider read it")
ok(all(other_graphs.phase_of(n) for n in ("aces", "emb", "decode", "save", "vae")), "every step has a phase for the job")
if CORE.is_dir():   # every class the graph names exists: the core's (node_id / mappings) or ours
    core = "\n".join(p.read_text(encoding="utf-8", errors="replace") for d in ("comfy_extras",) for p in (CORE / d).glob("*.py"))
    core += (CORE / "nodes.py").read_text(encoding="utf-8", errors="replace")
    missing = [t for t in types if t not in ours and not re.search(rf'node_id="{t}"|"{t}"\s*:\s*{t}\b|^class {t}\b', core, re.M)]
    ok(not missing, f"every node class exists in the pinned core or h3nodes ({missing or 'all'})")
rw_dirs = config.LTX25_LORA_DIRS
config.LTX25_LORA_DIRS = [tmp]
sent = RemoteWorker._lora_files(g)
config.LTX25_LORA_DIRS = rw_dirs
ok(emb.replace("\\", "/") in sent and names[-1][0].replace("\\", "/") in sent, "the cloud worker gets the scene embedding sent like a LoRA")

# ltx_ic as it was before this branch (master 0216588 = dev 060d7b8 for these files): the graphs' digests
GOLDEN = ("92c6dd493d36883f85686d704ec01c111946551bf5bb6d2b3b42ea6863b6ab63",
          "27a9a2f86b455d9f17d0b8498c167a71ec999c90fd96be9c456c09930b0d3aa8",
          "bf170280161e89a130d58cb038a6bcd61de89cebec90a91d18a554316a79faa1")
cases = (("ltx25", "p", 768, 512, 97, 7, "pre", "clip.mp4", [("a.safetensors", 0.7), ("ic.safetensors", 1.0)], 1.0, 1),
         ("ltx25", "", 768, 512, 97, 7, "pre", "clip.mp4", [("ic.safetensors", 1.0)], 0.8, 2),
         ("ltx23", "p", 768, 512, 97, 7, "pre", "clip.mp4", [("ic.safetensors", 1.0)], 1.0, 1))
digests = tuple(hashlib.sha256(json.dumps(other_graphs.ltx_ic(*c), sort_keys=True).encode()).hexdigest() for c in cases)
ok(digests == GOLDEN, "ltx_ic's graphs unchanged (2.5 one stage, 2.5 two stages, 2.3)")

# ---------- ffmpeg: the guide's mirrored padding, the HLG master from 16-bit pieces ----------
print("ffmpeg")
ffmpeg, ffprobe = shutil.which(config.FFMPEG), shutil.which(config.FFPROBE)
x265 = ffmpeg and "libx265" in subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
if not x265 or not ffprobe:
    print("  --  no ffmpeg with libx265 / ffprobe: the master is not written")
else:
    work = Path(tempfile.mkdtemp())
    w, h, W, H = 100, 60, 128, 64
    srcclip = work / "src.mp4"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={w}x{h}:rate=24:duration=1", "-f", "lavfi",
                    "-i", "sine=frequency=440:duration=1", "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(srcclip)], check=True)
    guide = work / "guide.mp4"
    r = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(srcclip), "-vf", v2v._mirror_pad(w, h, W, H) + ",tpad=stop_mode=clone:stop=1",
                        "-an", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(guide)], capture_output=True, text=True)
    ok(r.returncode == 0 and v2v.probe(guide)["w"] == W and v2v.probe(guide)["h"] == H, f"the guide padded {w}x{h} -> {W}x{H} (mirrored)")
    def planes(vf: str, ww: int, hh: int) -> np.ndarray:
        out = subprocess.run([ffmpeg, "-v", "error", "-i", str(srcclip), "-vf", vf, "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gbrp", "-"],
                             capture_output=True).stdout
        return np.frombuffer(out, np.uint8).reshape(3, hh, ww)
    left, top = (W - w) // 2, (H - h) // 2
    want = np.pad(planes("format=gbrp", w, h), ((0, 0), (top, H - h - top), (left, W - w - left)), mode="reflect")
    ok(np.array_equal(planes(v2v._mirror_pad(w, h, W, H), W, H), want), "the border is the picture reflected (numpy's / torch's reflect pad)")
    # two pieces of decoded ACEScct (padded W x H, 8n+1 frames), the first white, the second mid grey
    p1, p2 = work / "p1.npy", work / "p2.npy"
    np.save(p1, np.full((17, H, W, 3), round(9.72 / 17.52 * hdr.CODE_MAX), np.uint16))
    np.save(p2, np.full((9, H, W, 3), round(0.4 * hdr.CODE_MAX), np.uint16))
    dest, png = work / "v2v_x.mp4", work / "v2v_x.png"
    meta = v2v.probe(srcclip)
    v2v._finish(srcclip, meta, [(p1, 15), (p2, 9)], W, H, prof, dest, png, None)
    pr = json.loads(subprocess.run([ffprobe, "-v", "error", "-count_packets", "-show_streams", "-of", "json", str(dest)],
                                   capture_output=True, text=True).stdout)["streams"]
    vs = next(s for s in pr if s["codec_type"] == "video")
    ok(vs["codec_name"] == "hevc" and vs["pix_fmt"] == "yuv420p10le", f"HEVC 10-bit ({vs['codec_name']}, {vs['pix_fmt']})")
    ok(vs.get("color_transfer") == "arib-std-b67" and vs.get("color_primaries") == "bt2020" and vs.get("color_space") == "bt2020nc"
       and vs.get("color_range") == "tv", "tagged HLG, BT.2020, BT.2020 NCL, limited")
    ok(vs.get("codec_tag_string") == "hvc1", "tag hvc1 (Chrome / Windows)")
    ok((vs["width"], vs["height"], int(vs["nb_read_packets"])) == (w, h, 24), "cropped back to the clip's size, 15 + 9 frames glued")
    ok(any(s["codec_type"] == "audio" for s in pr), "the clip's sound is in")
    y = subprocess.run([ffmpeg, "-v", "error", "-i", str(dest), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-"],
                       capture_output=True).stdout
    luma = np.frombuffer(y[:w * h * 2], "<u2")
    ok(abs(float(luma.mean()) - 721) < 4, f"white decodes back at Y ~721 = HLG 0.75 ({luma.mean():.1f})")
    ok(png.exists() and v2v.probe(png)["w"] == w and not list(work.glob("*.part.mp4")), "the SDR last frame, no temp file left")
    shutil.rmtree(work, ignore_errors=True)

shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(lone.parent, ignore_errors=True)
print("all ok" if not failed else f"FAILED: {failed}")
sys.exit(1 if failed else 0)
