"""SDR -> HDR («Видео → видео» with Lightricks' LTX-2.5-22b-IC-LoRA-SDR-To-HDR): the colour math and the HDR master.

The model works in ACEScct (Lightricks' ltx_core/hdr.py, ltx_core/color/hlg.py, ltx_pipelines media_io): the SDR clip
goes in as sRGB EOTF -> Rec.709 -> AP1 (Bradford, as colour-science builds it) -> ACEScct (h3nodes.RemiqoraSRGBToACEScct
does that inside the graph, on the 8-bit frames); the float32 VAE decodes ACEScct in [0, 1], saved as 16-bit codes
(h3nodes.RemiqoraSaveACEScct, a .npy per piece). Here, after the graph: ACEScct -> linear ACEScg -> linear Rec.709 ->
Rec.2020 -> diffuse white 1.0 to HLG signal 0.75 with an exponential roll-off of the highlights toward 1.0 (Lightricks'
HlgGpuConverter) -> HLG OETF -> Y'CbCr BT.2020 non-constant luminance, limited range, 4:2:0, 10 bits -> libx265 (MP4,
tag hvc1, BT.2020 / ARIB STD-B67 in the stream and the container): what their pipeline writes, plus the clip's sound.
And an SDR picture of the last frame (the node's PNG), tone-mapped, for the studio's thumbnail.

Pure numpy; ffmpeg only in write_master.
"""
from __future__ import annotations

import math
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

import numpy as np

# ACEScct (AMPAS S-2016-001), the constants of ltx_core/hdr.py
ACESCCT_A = 10.5402377416545
ACESCCT_B = 0.0729055341958355
ACESCCT_X_BRK = 0.0078125           # linear: below it the straight segment
ACESCCT_Y_BRK = 0.155251141552511   # its ACEScct value
ACESCCT_LOG_M = 17.52
ACESCCT_LOG_B = 9.72
# IEC 61966-2-1 sRGB EOTF
SRGB_A, SRGB_THRESHOLD, SRGB_SLOPE, SRGB_GAMMA = 0.055, 0.04045, 12.92, 2.4
# ARIB STD-B67 / BT.2100 HLG (colour-science's CONSTANTS_ARIBSTDB67)
HLG_A, HLG_B, HLG_C = 0.17883277, 0.28466892, 0.55991073
WHITE_SIGNAL = 0.75                 # HlgGpuConverter.create: diffuse white (linear 1.0) at this HLG signal
# BT.2020 non-constant luminance
KR, KB = 0.2627, 0.0593
CODE_MAX = 65535                    # the saved ACEScct: round(value * CODE_MAX) as uint16

# Linear RGB -> RGB with Bradford adaptation, as colour.matrix_RGB_to_RGB gives them (ACEScg white D60 (0.32168,
# 0.33767), Rec.709 / Rec.2020 white D65 (0.3127, 0.3290)); tools/test_v2v_hdr.py derives them again from the primaries
AP1_TO_REC709 = np.array([[1.7050509926579829, -0.6217921206570044, -0.0832588720009786],
                          [-0.13025641750704353, 1.1408047365754013, -0.01054831906835806],
                          [-0.02400335680461803, -0.12896897606497051, 1.1529723328695884]])
REC709_TO_AP1 = np.linalg.inv(AP1_TO_REC709)   # ltx_core: the inverse of the AP1 -> Rec.709 matrix
REC709_TO_REC2020 = np.array([[0.6274038959346991, 0.3292830383778838, 0.04331306568741722],
                              [0.06909728935823199, 0.9195403950754585, 0.01136231556630918],
                              [0.01639143887515023, 0.08801330787722576, 0.895595253247624]])


def _mat(rgb: np.ndarray, m: np.ndarray) -> np.ndarray:
    """A 3x3 matrix on channel-last RGB."""
    return rgb @ m.T.astype(rgb.dtype)


def srgb_eotf(v: np.ndarray) -> np.ndarray:
    """sRGB-coded [0, 1] -> display-linear Rec.709."""
    x = np.clip(v, 0.0, 1.0)
    return np.where(x <= SRGB_THRESHOLD, x / SRGB_SLOPE, ((x + SRGB_A) / (1.0 + SRGB_A)) ** SRGB_GAMMA)


def acescct_encode(lin: np.ndarray) -> np.ndarray:
    """Linear ACEScg [0, inf) -> ACEScct [0, 1] (ltx_core.hdr._compress)."""
    x = np.maximum(lin, 0.0)
    log_part = (np.log2(np.maximum(x, 1e-12)) + ACESCCT_LOG_B) / ACESCCT_LOG_M
    return np.clip(np.where(x > ACESCCT_X_BRK, log_part, ACESCCT_A * x + ACESCCT_B), 0.0, 1.0)


def acescct_decode(ct: np.ndarray) -> np.ndarray:
    """ACEScct [0, 1] -> linear ACEScg (ltx_core.hdr._decompress)."""
    ct = np.clip(ct, 0.0, 1.0)
    return np.where(ct > ACESCCT_Y_BRK, np.exp2(ct * ACESCCT_LOG_M - ACESCCT_LOG_B), (ct - ACESCCT_B) / ACESCCT_A)


def srgb_to_acescct(rgb: np.ndarray) -> np.ndarray:
    """An SDR frame (sRGB [0, 1], channel-last) -> the IC-LoRA's working space (ltx_pipelines srgb_to_acescct with
    gamma_encoded, the default srgb_gamma input). h3nodes.RemiqoraSRGBToACEScct is this in torch."""
    return acescct_encode(np.maximum(_mat(srgb_eotf(rgb), REC709_TO_AP1), 0.0))


def acescct_to_rec709(ct: np.ndarray) -> np.ndarray:
    """ACEScct -> scene-linear Rec.709, clamped at 0 (ltx_core.hdr.to_hdr_linear)."""
    return np.maximum(_mat(np.maximum(acescct_decode(ct), 0.0), AP1_TO_REC709), 0.0)


def hlg_oetf(x: np.ndarray) -> np.ndarray:
    """HLG OETF on scene-linear [0, 1] (ltx_core.color.hlg._hlg_oetf)."""
    x = np.asarray(x, dtype=np.float64) if np.isscalar(x) else x
    low = np.sqrt(np.maximum(3.0 * x, 0.0))
    high = HLG_A * np.log(np.maximum(12.0 * x - HLG_B, 1e-12)) + HLG_C
    return np.clip(np.where(x <= 1.0 / 12.0, low, high), 0.0, 1.0)


def hlg_inverse_oetf(v: float) -> float:
    """HLG signal -> scene-linear (colour's oetf_inverse_BT2100_HLG)."""
    return v * v / 3.0 if v <= 0.5 else (math.exp((v - HLG_C) / HLG_A) + HLG_B) / 12.0


WHITE_X = hlg_inverse_oetf(WHITE_SIGNAL)   # ~0.265: linear 1.0 lands here
ROLL_K = WHITE_X / (1.0 - WHITE_X)         # the slope stays continuous at 1.0


def rolloff(lin: np.ndarray) -> np.ndarray:
    """Diffuse white 1.0 -> WHITE_X; above it the highlights approach 1.0 (HLG peak) exponentially."""
    return np.where(lin <= 1.0, lin * WHITE_X, 1.0 - (1.0 - WHITE_X) * np.exp(-ROLL_K * (lin - 1.0)))


def acescct_to_hlg(ct: np.ndarray) -> np.ndarray:
    """Decoded ACEScct (channel-last) -> the HLG signal [0, 1] in Rec.2020 (HlgChunkProcessor)."""
    lin = np.maximum(_mat(acescct_to_rec709(ct), REC709_TO_REC2020), 0.0)
    lin = np.nan_to_num(lin, nan=0.0, posinf=1e6, neginf=0.0)
    return hlg_oetf(rolloff(lin))


def yuv420p10(sig: np.ndarray) -> bytes:
    """HLG R'G'B' [H, W, 3] (even H and W) -> planar yuv420p10le, BT.2020 NCL, limited range; chroma the 2x2 mean."""
    r, g, b = sig[..., 0], sig[..., 1], sig[..., 2]
    y = KR * r + (1.0 - KR - KB) * g + KB * b
    cb = (b - y) / (2.0 * (1.0 - KB))
    cr = (r - y) / (2.0 * (1.0 - KR))

    def sub(c: np.ndarray) -> np.ndarray:
        return (c[0::2, 0::2] + c[1::2, 0::2] + c[0::2, 1::2] + c[1::2, 1::2]) * 0.25
    y10 = np.clip(np.rint(64.0 + 876.0 * y), 64, 940).astype("<u2")
    cb10 = np.clip(np.rint(512.0 + 896.0 * sub(cb)), 64, 960).astype("<u2")
    cr10 = np.clip(np.rint(512.0 + 896.0 * sub(cr)), 64, 960).astype("<u2")
    return y10.tobytes() + cb10.tobytes() + cr10.tobytes()


KNEE = 0.8   # the SDR picture: linear Rec.709 straight up to here, then rolled off toward 1.0


def sdr_picture(ct: np.ndarray) -> np.ndarray:
    """Decoded ACEScct -> an 8-bit sRGB picture (the thumbnail): the highlights above KNEE rolled off, not clipped."""
    lin = acescct_to_rec709(ct)
    lin = np.where(lin <= KNEE, lin, KNEE + (1.0 - KNEE) * (1.0 - np.exp(-(lin - KNEE) / (1.0 - KNEE))))
    v = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * np.power(np.maximum(lin, 0.0031308), 1.0 / 2.4) - 0.055)
    return np.clip(np.rint(v * 255.0), 0, 255).astype(np.uint8)


def frames(path: Path, n: int, w: int, h: int, left: int, top: int):
    """The first n decoded frames of a saved piece (uint16 ACEScct [F, H, W, 3]), cropped to w x h at (left, top),
    one at a time as float32 [0, 1]."""
    arr = np.load(path, mmap_mode="r")
    if arr.ndim != 4 or arr.shape[-1] != 3 or arr.shape[0] < n or arr.shape[1] < top + h or arr.shape[2] < left + w:
        raise ValueError(f"{path.name}: frames of shape {arr.shape}, need {n} x {top + h} x {left + w}")
    for i in range(n):
        yield arr[i, top:top + h, left:left + w].astype(np.float32) / CODE_MAX


def _even(img: np.ndarray) -> np.ndarray:
    """4:2:0 needs even sides: an odd one gets its last row / column once more."""
    ph, pw = img.shape[0] % 2, img.shape[1] % 2
    return np.pad(img, ((0, ph), (0, pw), (0, 0)), mode="edge") if ph or pw else img


def encode_args(ffmpeg: str, w: int, h: int, fps: int, dest: Path, sound: Optional[Path], seconds: float) -> list[str]:
    """ffmpeg reading yuv420p10le HLG frames from its stdin -> a 10-bit HEVC MP4 tagged BT.2020 / HLG (hvc1: Chrome,
    Safari and Windows' player take it), the sound of `sound` when it has one."""
    tags = ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", "-color_range", "tv"]
    args = [ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "yuv420p10le", "-s", f"{w}x{h}", "-r", str(fps), *tags,
            "-i", "pipe:0"]
    if sound:
        args += ["-i", str(sound), "-map", "0:v", "-map", "1:a?"]
    return args + ["-t", f"{seconds:.4f}", "-c:v", "libx265", "-preset", "fast", "-crf", "12", "-pix_fmt", "yuv420p10le",
                   "-profile:v", "main10", "-x265-params",
                   "colorprim=bt2020:transfer=arib-std-b67:colormatrix=bt2020nc:range=limited:log-level=error",
                   *tags, "-tag:v", "hvc1", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-f", "mp4", str(dest)]


def _pipe(args: list[str], chunks, flags: int = 0) -> None:
    """Feed the byte chunks to ffmpeg's stdin; its error text on failure."""
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=err, stdout=subprocess.DEVNULL, creationflags=flags)
        done = False
        try:
            try:
                for c in chunks:
                    p.stdin.write(c)
            except (BrokenPipeError, OSError):
                pass
            done = True
        finally:   # the frames failed (a bad piece: ValueError): ffmpeg must not live on holding the .part file
            try:
                p.stdin.close()
            except OSError:
                pass
            if not done:
                p.kill()
                p.wait()
        code = p.wait()
        if code:
            err.seek(0)
            raise RuntimeError("ffmpeg: " + err.read().decode("utf-8", "replace").strip()[-800:])


def write_master(pieces: list[tuple[Path, int]], w: int, h: int, left: int, top: int, sound: Optional[Path], dest: Path,
                 png: Path, ffmpeg: str = "ffmpeg", fps: int = 24, flags: int = 0) -> None:
    """The saved pieces (uint16 ACEScct .npy, their real frames) cropped to w x h at (left, top), glued -> the HDR master
    `dest` (HLG BT.2020 10-bit HEVC, the sound of `sound`) and the last frame as an SDR PNG `png`. Through a temp file:
    a failed run never leaves a half-written `dest` that looks done."""
    n = sum(k for _, k in pieces)
    last: list[np.ndarray] = []

    def chunks():
        for path, k in pieces:
            for ct in frames(path, k, w, h, left, top):
                last[:] = [ct]
                yield yuv420p10(_even(acescct_to_hlg(ct)))
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.stem + ".part.mp4")
    ew, eh = w + w % 2, h + h % 2
    try:
        _pipe(encode_args(ffmpeg, ew, eh, fps, part, sound, n / fps), chunks(), flags)
        part.replace(dest)
    finally:
        try:
            part.unlink(missing_ok=True)
        except OSError:   # never hides the real error
            pass
    pic = sdr_picture(last[0])
    _pipe([ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-i", "pipe:0",
           "-frames:v", "1", str(png)], [pic.tobytes()], flags)
