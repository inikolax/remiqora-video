"""LoRA audit: kohya H3 keys, 19B on 2.5, 2.3 IC-LoRA on 2.5, one strength scale, one LoRA once per scene.
python tools/test_lora_audit.py"""
import json
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import loras, lora_catalog, render  # noqa: E402

failed = 0


def ok(cond, what):
    global failed
    print(("  ok  " if cond else "  FAIL") + "  " + what)
    failed += 0 if cond else 1


def fake(path: Path, keys: dict, meta: dict | None = None):
    """A safetensors file with only its header (shapes), no weights read by inspect."""
    head = {k: {"dtype": "BF16", "shape": s, "data_offsets": [0, 0]} for k, s in keys.items()}
    if meta:
        head["__metadata__"] = meta
    raw = json.dumps(head).encode()
    path.write_bytes(struct.pack("<Q", len(raw)) + raw)


def info(path: Path, model: str):
    return loras.inspect(path, loras.LoraInfo(id="x", name=path.stem, folder="", path=path, comfy_name=path.name,
                                              size_mb=0.0, mtime=0.0, model=model))


tmp = Path(tempfile.mkdtemp())

print("1. kohya H3 keys are H3")
k = {}
for b in range(50):
    for m in ("attn_qkv_proj", "attn_out_proj", "mlp_fc1", "mlp_fc2"):
        k[f"lora_unet_blocks_{b}_{m}.lora_down.weight"] = [32, loras.HIDDEN]
        k[f"lora_unet_blocks_{b}_{m}.lora_up.weight"] = [loras.HIDDEN, 32]
fake(tmp / "kohya_h3.safetensors", k)
i = info(tmp / "kohya_h3.safetensors", "h3")
ok(i.verdict == "ok", f"verdict ok ({i.verdict}: {i.notes[0][:60]})")
ok(i.blocks == 50, f"50 blocks counted ({i.blocks})")
k2 = {kk: ([32, 3072] if kk.endswith("lora_down.weight") and ("qkv" in kk or "fc1" in kk) else v) for kk, v in k.items()}
fake(tmp / "kohya_narrow.safetensors", k2)
ok(info(tmp / "kohya_narrow.safetensors", "h3").verdict == "warn", "a kohya file of another width still warns")

print("\n2. an LTX-2 19B LoRA warns on 2.5 too")
lk = {f"diffusion_model.transformer_blocks.{b}.attn1.to_k.lora_A.weight": [32, 4096] for b in range(48)}
fake(tmp / "ltx-2-19b-lora-camera-control-dolly-in.safetensors", lk)
for m in ("ltx23", "ltx25"):
    i = info(tmp / "ltx-2-19b-lora-camera-control-dolly-in.safetensors", m)
    ok(i.verdict == "warn" and ("2.3" if m == "ltx23" else "2.5") in i.notes[0], f"{m}: {i.notes[0][:50]}")

print("\n3. a 2.3 IC-LoRA in the 2.5 list warns and stays out of the scene LoRAs")
fake(tmp / "3DREAL-strong-v2.safetensors", lk)
i = info(tmp / "3DREAL-strong-v2.safetensors", "ltx25")
ok(i.verdict == "warn" and i.v2v, f"3DREAL on 2.5: {i.verdict}, v2v={i.v2v}")
ok(info(tmp / "3DREAL-strong-v2.safetensors", "ltx23").verdict == "ok", "3DREAL on 2.3: ok")
fake(tmp / "ltx-2.5-ic-lora-deblur.safetensors", lk, {"model_version": "2.5", "reference_downscale_factor": "1"})
i = info(tmp / "ltx-2.5-ic-lora-deblur.safetensors", "ltx25")
ok(i.verdict == "ok" and i.v2v, f"a 2.5 IC-LoRA on 2.5: {i.verdict}, v2v={i.v2v}")
fake(tmp / "pixar-toon.safetensors", lk)
ok(info(tmp / "pixar-toon.safetensors", "ltx25").verdict == "ok", "a plain 2.3 LoRA on 2.5: ok (shapes match)")

print("\n4. one strength scale: slider LoRAs below zero and above 1.5")
ok(lora_catalog.clamp(-2) == -2.0 and lora_catalog.clamp(3) == 3.0 and lora_catalog.clamp(9) == 5.0, "catalogue keeps -2 and 3, cuts 9 to 5")
ok(render.lora_strength({"strength": "nan"}) is None and render.lora_strength({"strength": None}) is None, "not a number: left out")
ok(render.lora_strength({"strength": 12}) == 5.0, "12 -> 5")

print("\n5. a LoRA once per scene")
st = {"loras": [{"id": "a", "strength": 0.8}, {"id": "a", "strength": 1.0}, {"id": "b", "strength": 0.5}]}
got = render.loras_of(st, {"lora_extra": [{"id": "b", "strength": 0.9}]})
ok([(x["id"], x["strength"]) for x in got] == [("a", 1.0), ("b", 0.9)], f"twice in the list -> once, the scene's own wins: {got}")

print("\n" + ("all passed" if not failed else f"{failed} FAILED"))
sys.exit(1 if failed else 0)
