"""Our own ComfyUI nodes for the worker (h3worker.py registers them after the core's; ComfyUI's modules are on
sys.path there, so `comfy.*` imports resolve).

RemiqoraH3ConcatAV: a video latent (VAEEncode with the H3 video VAE: [B, 24, T, H/16, W/16]) and an audio latent
(VAEEncodeAudio with the H3 audio VAE: [B, 32, 2, T40]) as the joint AV latent the H3 model samples - the pair
comfy_extras/nodes_minimax_h3.py builds empty. The core has no node for it, and a second pass of H3 (graphs.scene,
pass2: the first pass decoded, scaled up, encoded again, denoised a little at the big size) starts from one. The audio
latent is cut or padded with silence to the video's length (24 fps frames 17k+5 <-> 40 audio latent frames a second).
"""
from collections import OrderedDict

import torch

import comfy.nested_tensor

FPS, AUDIO_LATENT_FPS = 24, 40


class RemiqoraH3ConcatAV:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"video_latent": ("LATENT",), "audio_latent": ("LATENT",)}}

    RETURN_TYPES = ("LATENT",)
    FUNCTION = "concat"
    CATEGORY = "latent/minimax"

    def concat(self, video_latent, audio_latent):
        video = video_latent["samples"]
        audio = audio_latent["samples"]
        frames = (video.shape[2] - 2) // 5 * 17 + 5
        audio_t = round(frames / FPS * AUDIO_LATENT_FPS)
        if audio.shape[-1] >= audio_t:
            audio = audio[..., :audio_t]
        else:
            audio = torch.cat([audio, torch.zeros(*audio.shape[:-1], audio_t - audio.shape[-1], device=audio.device, dtype=audio.dtype)], dim=-1)
        return ({"samples": comfy.nested_tensor.NestedTensor((video.to(audio.device), audio))},)


# The text-encoder pass ahead of a run's scenes (graphs.text_part, jobs.encode_ahead): each scene's H3 conditioning,
# by a key the studio makes of its inputs. Not ComfyUI's cache: under RAM pressure that drops whatever the graph being
# run doesn't use (measured 2026-11-05: the next scene's model load evicted the other scenes' conditionings). Measured:
# 0.4 MB a text-only scene, ~20 MB one with a start frame (the TE's image tokens); the oldest go beyond STORE_MAX, "free" empties it (h3worker.py).
STORE: "OrderedDict[str, list]" = OrderedDict()
STORE_MAX = 32


class RemiqoraKeep:
    """An output node (ComfyUI runs only what an output needs): the conditioning into STORE under `key`."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"conditioning": ("CONDITIONING",), "key": ("STRING", {"default": ""})}}

    @classmethod
    def IS_CHANGED(cls, **kwargs):
        return float("nan")   # always: STORE may have been emptied since ComfyUI cached this node

    RETURN_TYPES = ()
    FUNCTION = "keep"
    OUTPUT_NODE = True
    CATEGORY = "conditioning/minimax"

    def keep(self, conditioning, key):
        STORE[key] = conditioning
        STORE.move_to_end(key)
        while len(STORE) > STORE_MAX:
            STORE.popitem(last=False)
        size = sum(c[0].numel() * c[0].element_size() for c in conditioning if isinstance(c[0], torch.Tensor))
        print(f"[remiqora] conditioning {key[:10]} kept ahead: {size / 2 ** 20:.1f} MB, {len(STORE)} kept", flush=True)
        return {}


class RemiqoraH3Cond:
    """MiniMaxH3ImageToVideo with a STORE key: the conditioning from STORE when it is there (the TE, the VAE and the
    start frame - lazy inputs - are not touched then), else the core node's own work. The latent is the core's empty
    AV latent either way, so a scene shot through here is the scene shot without it."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"key": ("STRING", {"default": ""}), "clip": ("CLIP", {"lazy": True}), "vae": ("VAE", {"lazy": True}),
                             "prompt": ("STRING", {"multiline": True}), "width": ("INT", {"default": 1344, "min": 32, "max": 16384}),
                             "height": ("INT", {"default": 768, "min": 32, "max": 16384}), "length": ("INT", {"default": 124, "min": 5, "max": 3600})},
                "optional": {"first_frame": ("IMAGE", {"lazy": True})}}

    RETURN_TYPES = ("CONDITIONING", "LATENT")
    RETURN_NAMES = ("positive", "latent")
    FUNCTION = "cond"
    CATEGORY = "conditioning/minimax"

    def check_lazy_status(self, key, **kw):
        return [] if key in STORE else [n for n in ("clip", "vae", "first_frame") if n in kw and kw[n] is None]

    def cond(self, key, prompt, width, height, length, clip=None, vae=None, first_frame=None):
        from comfy_extras import nodes_minimax_h3 as h3
        if key in STORE:
            STORE.move_to_end(key)
            latent, _ = h3._empty_av_latent(width, height, length)
            return (STORE[key], latent)
        return tuple(h3.MiniMaxH3ImageToVideo.execute(clip, vae, prompt, width, height, length, first_frame=first_frame).args)


class RemiqoraLTXRefImage:
    """A look picture for an LTX IC-LoRA (Layout-To-Render, Restore): one image as a guide at RoPE time position -1, just
    BEFORE the clip (Lightricks' LTXAddVideoICLoRAGuide with frame_idx -1), so it does not take frame 0. The core
    LTXVAddGuide cannot do it (a negative index counts from the end there), so this calls its helpers with -1 as it is:
    centre-cropped to the latent's size, VAE-encoded, attached with a guide-attention entry (LTXVCropGuides then
    removes exactly these tokens)."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"positive": ("CONDITIONING",), "negative": ("CONDITIONING",), "vae": ("VAE",), "latent": ("LATENT",),
                             "image": ("IMAGE",), "strength": ("FLOAT", {"default": 1.0, "min": 0.0, "max": 10.0, "step": 0.01})}}

    RETURN_TYPES = ("CONDITIONING", "CONDITIONING", "LATENT")
    RETURN_NAMES = ("positive", "negative", "latent")
    FUNCTION = "add"
    CATEGORY = "conditioning/ltxv"

    def add(self, positive, negative, vae, latent, image, strength):
        from comfy_extras.nodes_lt import LTXVAddGuide, get_noise_mask
        scale_factors = vae.downscale_index_formula
        latent_image = latent["samples"]
        noise_mask = get_noise_mask(latent)
        _, _, _, latent_height, latent_width = latent_image.shape
        _, t = LTXVAddGuide.encode(vae, latent_width, latent_height, image[:1], scale_factors)   # centre crop, one frame
        positive, negative, latent_image, noise_mask = LTXVAddGuide.attach_guide_latent(
            positive, negative, latent_image, noise_mask, t, -1, strength, scale_factors, latent_downscale_factor=1, causal_fix=True)
        return (positive, negative, {"samples": latent_image, "noise_mask": noise_mask})


# ---------- SDR -> HDR (other_graphs.ltx_hdr, Lightricks' LTX-2.5-22b-IC-LoRA-SDR-To-HDR; the colour math is app/hdr.py's) ----------
# The constants of ltx_core/hdr.py; the matrix is colour-science's Rec.709 -> ACEScg (Bradford), as app/hdr.py holds it
# (tools/test_v2v_hdr.py checks the two agree).
_SRGB_A, _SRGB_THRESHOLD, _SRGB_SLOPE, _SRGB_GAMMA = 0.055, 0.04045, 12.92, 2.4
_ACESCCT_A, _ACESCCT_B, _ACESCCT_X_BRK, _ACESCCT_LOG_M, _ACESCCT_LOG_B = 10.5402377416545, 0.0729055341958355, 0.0078125, 17.52, 9.72
REC709_TO_AP1 = ((0.6130974024011879, 0.3395231461841057, 0.04737945141470669),
                 (0.07019372246958182, 0.9163538790573443, 0.01345239847307415),
                 (0.02061559288222694, 0.10956977293813543, 0.8698146341796377))
ACESCCT_CODES = 65535   # RemiqoraSaveACEScct: round(value * this) as uint16
_CHUNK = 8              # frames converted / saved at a time (a 1080p float32 frame is 25 MB)


def srgb_to_acescct(rgb: torch.Tensor) -> torch.Tensor:
    """sRGB [0, 1] (channel-last) -> ACEScct [0, 1]: the sRGB EOTF (IEC 61966-2-1), Rec.709 -> AP1, ACEScct - the
    pipeline's srgb_to_acescct(gamma_encoded=True), in float32."""
    x = rgb.float().clamp(0.0, 1.0)
    lin = torch.where(x <= _SRGB_THRESHOLD, x / _SRGB_SLOPE, ((x + _SRGB_A) / (1.0 + _SRGB_A)) ** _SRGB_GAMMA)
    ap1 = (lin @ torch.tensor(REC709_TO_AP1, dtype=torch.float32, device=lin.device).T).clamp(min=0.0)
    log_part = (torch.log2(ap1.clamp(min=1e-12)) + _ACESCCT_LOG_B) / _ACESCCT_LOG_M
    return torch.where(ap1 > _ACESCCT_X_BRK, log_part, _ACESCCT_A * ap1 + _ACESCCT_B).clamp(0.0, 1.0)


class RemiqoraSRGBToACEScct:
    """The SDR clip's frames (LoadVideo: 8-bit sRGB) into the IC-LoRA's working space, before the VAE encodes them as
    the guide - in the graph, so the guide file stays a plain sRGB clip and the conversion sees its 8-bit codes."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE",)}}

    RETURN_TYPES = ("IMAGE",)
    FUNCTION = "convert"
    CATEGORY = "image/color"

    def convert(self, image):
        import comfy.model_management as mm
        device = mm.get_torch_device()
        out = torch.empty(image.shape[:-1] + (3,), dtype=torch.float32, device=mm.intermediate_device())
        for i in range(0, image.shape[0], _CHUNK):
            out[i:i + _CHUNK] = srgb_to_acescct(image[i:i + _CHUNK, ..., :3].to(device)).to(out.device)
        return (out,)


_VIDEO_KEYS, _AUDIO_KEYS = ("video_context", "video_prompt_embeds"), ("audio_context", "audio_prompt_embeds")
AV_CONTEXT = 4096 + 2048   # LTX 2.5's video + audio cross-attention width: a context this wide goes in as it is


def scene_context(tensors: dict) -> torch.Tensor:
    """The scene embedding's tensors -> one [1, T, 6144] context: video_context ∥ audio_context on the last axis, the
    layout of a processed LTX-AV text encode (ComfyUI-LTXVideo's LTXVLoadConditioning reads the file the same way)."""
    def batch(t: torch.Tensor) -> torch.Tensor:
        return t.unsqueeze(0) if t.ndim == 2 else t
    video = batch(next(tensors[k] for k in _VIDEO_KEYS if k in tensors))
    if video.shape[-1] == AV_CONTEXT:
        return video
    audio = batch(next(tensors[k] for k in _AUDIO_KEYS if k in tensors))
    if video.shape[-1] + audio.shape[-1] != AV_CONTEXT or video.shape[:-1] != audio.shape[:-1]:
        raise ValueError(f"scene embedding: video {tuple(video.shape)} + audio {tuple(audio.shape)} is not a {AV_CONTEXT}-wide context")
    return torch.cat([video, audio], dim=-1)


class RemiqoraLoraSceneEmb:
    """The SDR-To-HDR IC-LoRA's fixed scene embedding (…-scene-emb.safetensors beside the LoRA: the text side after the
    connectors, so no text encoder) as the conditioning. By its name in the LoRA folders: "Lora" in the class and its
    `lora_name` input make remote.RemoteWorker send the file to the cloud like a LoRA."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"lora_name": ("STRING", {"default": ""})}}

    RETURN_TYPES = ("CONDITIONING",)
    FUNCTION = "load"
    CATEGORY = "conditioning/ltxv"

    def load(self, lora_name):
        import folder_paths
        from safetensors.torch import load_file
        path = folder_paths.get_full_path("loras", lora_name)
        if not path:
            raise FileNotFoundError(f"scene embedding not found in the LoRA folders: {lora_name}")
        return ([[scene_context(load_file(path, device="cpu")), {}]],)


class RemiqoraVAELoaderFloat32:
    """VAELoader with the VAE computing in float32 (the card and Lightricks' workflow: the HDR decode needs it; cores
    before 0.47 have no VAEComputeDtype). Its own VAE object from the file - the bf16 one other graphs cache is not touched."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"vae_name": ("STRING", {"default": ""})}}

    RETURN_TYPES = ("VAE",)
    FUNCTION = "load"
    CATEGORY = "loaders"

    def load(self, vae_name):
        import comfy.sd
        import comfy.utils
        import folder_paths
        path = folder_paths.get_full_path_or_raise("vae", vae_name)
        sd, metadata = comfy.utils.load_torch_file(path, return_metadata=True)
        vae = comfy.sd.VAE(sd=sd, metadata=metadata, dtype=torch.float32)
        vae.throw_exception_if_invalid()
        return (vae,)


class RemiqoraFreeModels:
    """A latent passed through after every model is put out of VRAM: the HDR graph's float32 VAE decode needs the card
    to itself (on 16 GB at 1344x768 ComfyUI kept 8.7 GB of the transformer beside it and the decode crawled through
    shared memory, 2026-12-08)."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"samples": ("LATENT",)}}

    RETURN_TYPES = ("LATENT",)
    FUNCTION = "free"
    CATEGORY = "latent"

    def free(self, samples):
        import comfy.model_management as mm
        mm.unload_all_models()
        mm.soft_empty_cache(True)
        return (samples,)


class RemiqoraSaveACEScct:
    """The decoded ACEScct frames as 16-bit codes, one .npy [F, H, W, 3] uint16 in the output folder - not an 8-bit
    video: app/hdr.py makes the HLG master of it. Its file is in the node's ui like SaveImage's (output_files)."""
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"images": ("IMAGE",), "filename_prefix": ("STRING", {"default": "hdr"})}}

    RETURN_TYPES = ()
    FUNCTION = "save"
    OUTPUT_NODE = True
    CATEGORY = "image"

    def save(self, images, filename_prefix):
        import os

        import folder_paths
        import numpy as np
        f, h, w = images.shape[0], images.shape[1], images.shape[2]
        folder, name, counter, subfolder, _ = folder_paths.get_save_image_path(filename_prefix, folder_paths.get_output_directory(), w, h)
        file = f"{name}_{counter:05}_.npy"
        arr = np.lib.format.open_memmap(os.path.join(folder, file), mode="w+", dtype=np.uint16, shape=(f, h, w, 3))
        for i in range(0, f, _CHUNK):
            arr[i:i + _CHUNK] = (images[i:i + _CHUNK, ..., :3].float().clamp(0.0, 1.0) * ACESCCT_CODES).round().to(torch.int32).cpu().numpy()
        arr.flush()
        del arr
        return {"ui": {"images": [{"filename": file, "subfolder": subfolder, "type": "output"}]}}


NODE_CLASS_MAPPINGS = {"RemiqoraH3ConcatAV": RemiqoraH3ConcatAV, "RemiqoraKeep": RemiqoraKeep, "RemiqoraH3Cond": RemiqoraH3Cond,
                       "RemiqoraLTXRefImage": RemiqoraLTXRefImage}
NODE_CLASS_MAPPINGS.update({"RemiqoraSRGBToACEScct": RemiqoraSRGBToACEScct, "RemiqoraLoraSceneEmb": RemiqoraLoraSceneEmb,
                            "RemiqoraVAELoaderFloat32": RemiqoraVAELoaderFloat32, "RemiqoraSaveACEScct": RemiqoraSaveACEScct,
                            "RemiqoraFreeModels": RemiqoraFreeModels})
