"""Checks of a shot, from remiqora-video render/checks.py: the clip's (phase 10, stage A - black, frozen, cut, blur,
face; below) and phase 11 (K5): «не поёт» - the voice sings but the lips stand still (`mute`).

Where the voice is in a clip's scene comes from the song's separated vocals (song.py, Demucs: lyrics/vocals.wav) - a
frame is voiced when the vocals there are louder than a quarter of their loud level over the clip's stretch - or,
without them, from the timed lines. The mouth is found in every voiced frame (YuNet's two mouth corners), cut out,
scaled to the face's own brightness and compared with the frame before: the mean change is the lips' motion.
Calibrated in remiqora-video on 16 LTX 2.3 clips labelled by eye (2026-10-08): standing lips 0.0015-0.013, singing
0.044-0.103; under MUTE_MOTION is «не поёт». Not judged with under a second of voice or without a face in most voiced
frames. A check is a bonus, never a blocker: anything going wrong is «not judged».

opencv-python-headless (Apache-2.0) and YuNet (OpenCV Zoo, Apache-2.0, ~230 KB, downloaded once to data/models/face).
"""
from __future__ import annotations

import functools
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np

from . import config, proc
from . import i18n

FACE_DIR = config.DATA_DIR / "models" / "face"
# pinned: the commit and the file's sha256 (downloads.fetch_pinned checks it)
YUNET_URL = "https://github.com/opencv/opencv_zoo/raw/f12e12798e8314f7c074a6656816c048dcc95b7a/models/face_detection_yunet/face_detection_yunet_2023mar.onnx"
YUNET_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
FACE_MIN_SCORE = 0.6
LIPS_WIDTH = 640          # the lips are measured at this width (at 320 a mid shot's mouth is a few pixels)
MUTE_MOTION = 0.025       # the lips' motion on the voice below this: not singing
MUTE_MIN_VOICE_S = 1.0    # less voice than this in a scene isn't judged
MUTE_FACE_SHARE = 0.6     # the face must be found in this share of the voiced frames
VOICED = 0.25             # a frame is voiced when the vocals are louder than this share of their loud level
VOICE_SR = 16000
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _yunet() -> str:
    from .downloads import fetch_pinned
    return str(fetch_pinned(YUNET_URL, FACE_DIR / "yunet.onnx", YUNET_SHA256))


@functools.lru_cache(maxsize=1)
def _detector():
    import cv2   # only the lips check loads opencv
    return cv2, cv2.FaceDetectorYN_create(_yunet(), "", (320, 320), score_threshold=FACE_MIN_SCORE)


def _load(path: Path, start: float, length: float) -> np.ndarray:
    r = proc.run([config.FFMPEG, "-v", "error", "-ss", f"{max(start, 0):.4f}", "-t", f"{length:.4f}", "-i", str(path),
                        "-ac", "1", "-ar", str(VOICE_SR), "-f", "f32le", "-"], capture_output=True, creationflags=NO_WINDOW)
    return np.frombuffer(r.stdout, np.float32) if r.returncode == 0 else np.zeros(0, np.float32)


def _rms(x: np.ndarray, n: int) -> list[float]:
    hop = max(1, len(x) // max(n, 1))
    return [float(np.sqrt(np.mean(x[i * hop:(i + 1) * hop] ** 2))) if len(x[i * hop:(i + 1) * hop]) else 0.0 for i in range(n)]


@functools.lru_cache(maxsize=16)
def _vocal_level(vocals: str, mtime: float, start: float, end: float) -> float:
    """The loud level of the vocals over the clip's stretch (95th percentile of 1/24 s RMS)."""
    env = _rms(_load(Path(vocals), start, end - start), max(1, int((end - start) * 24)))
    return float(np.percentile(env, 95)) if env else 0.0


def voice_frames(vocals: Optional[Path], lines: list[dict], start: float, n_frames: int, fps: float,
                 stretch: tuple[float, float]) -> Optional[list[bool]]:
    """Where the voice is, a flag per frame of a scene starting at `start` (song time): from the vocals against their
    level over `stretch`, else from the lines; None without either."""
    if vocals is not None and vocals.exists():
        try:
            level = _vocal_level(str(vocals), vocals.stat().st_mtime, *stretch)
            env = _rms(_load(vocals, start, n_frames / fps), n_frames)
            if level > 0:
                return [bool(e > VOICED * level) for e in env]
        except Exception:  # noqa: BLE001 - the lines then
            pass
    if not lines:
        return None
    t = [start + (i + 0.5) / fps for i in range(n_frames)]
    return [any(l["start"] <= x < l["end"] for l in lines) for x in t]


def _mouth(cv2, detector, frame: np.ndarray) -> Optional[np.ndarray]:
    """The mouth of the most confident face, a small grey patch in units of the face's median brightness (light and
    size don't count), or None without a face."""
    _, faces = detector.detect(frame)
    faces = [x for x in (faces if faces is not None else []) if x[-1] >= FACE_MIN_SCORE]
    if not faces:
        return None
    x = max(faces, key=lambda r: r[-1])
    right, left = np.array(x[10:12]), np.array(x[12:14])   # YuNet: ... right mouth corner, left mouth corner, score
    d = float(np.linalg.norm(left - right))
    if d < 4:
        return None
    mx, my = (right + left) / 2
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    fx, fy, fw, fh = (max(int(v), 0) for v in x[:4])
    face = gray[fy:fy + fh, fx:fx + fw]
    mouth = gray[max(int(my - 0.35 * d), 0):int(my + 0.55 * d), max(int(mx - 0.45 * d), 0):int(mx + 0.45 * d)]
    if face.size == 0 or mouth.size == 0:
        return None
    return cv2.resize(mouth, (24, 16)) / (float(np.median(face)) + 1.0)


def lip_motion(video: Path, n_frames: int, voice: list[bool], fps: float = 24.0) -> Optional[float]:
    """How much the lips move while the voice sings, or None when it can't be judged."""
    try:
        if sum(voice[:n_frames]) < MUTE_MIN_VOICE_S * fps:
            return None
        r = proc.run([config.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                            "-of", "csv=p=0", str(video)], capture_output=True, text=True, creationflags=NO_WINDOW)
        w, h = (int(v) for v in r.stdout.strip().split(",")[:2])
        # the mouth the size it was calibrated at (9:16, 640 wide): a wide frame is measured at that height, not width
        ww = max(LIPS_WIDTH, round(LIPS_WIDTH * w / h / 2) * 2)
        hh = max(2, round(h * ww / w / 2) * 2)
        r = proc.run([config.FFMPEG, "-v", "error", "-i", str(video), "-frames:v", str(n_frames),
                            "-vf", f"scale={ww}:{hh}", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
                           capture_output=True, creationflags=NO_WINDOW)
        frames = np.frombuffer(r.stdout, np.uint8).reshape(-1, hh, ww, 3)
        cv2, detector = _detector()
        detector.setInputSize((ww, hh))
        crops = [_mouth(cv2, detector, f) if v else None for f, v in zip(frames, voice)]
        seen = [c is not None for c, v in zip(crops, voice) if v]
        if not seen or sum(seen) / len(seen) < MUTE_FACE_SHARE:
            return None
        moves = [float(np.abs(a - b).mean()) for a, b in zip(crops, crops[1:]) if a is not None and b is not None]
        return float(np.mean(moves)) if moves else None
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        return None


def mute(motion: Optional[float]) -> bool:
    return motion is not None and motion < MUTE_MOTION


def audio_lips(video: Path, audio: Path, audio_from: float, n_frames: int, fps: float = 24.0) -> Optional[dict]:
    """An H3 scene drawn under a given sound (graphs.scene `audio`): how much the lips move where the sound is voiced and
    where it is silent - {voiced, silent, ratio, mute}; the proven shot moved the lips 3.2x more in the voiced frames.
    Non-blocking, a number for the page: None when it can't be judged (no face, under a second of voice or of pause)."""
    try:
        voice = voice_frames(audio, [], audio_from, n_frames, fps, (audio_from, audio_from + n_frames / fps))
        if not voice:
            return None
        v = lip_motion(video, n_frames, voice, fps)
        s = lip_motion(video, n_frames, [not x for x in voice], fps)
        if v is None and s is None:
            return None
        out: dict = {"voiced": None if v is None else round(v, 4), "silent": None if s is None else round(s, 4), "mute": mute(v)}
        if v is not None and s:
            out["ratio"] = round(v / s, 2)
        return out
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        return None


def save_lips(video: Path, lips: Optional[dict]) -> None:
    side = video.with_suffix(".lips.json")
    try:
        if lips:
            side.write_text(json.dumps(lips), encoding="utf-8")
        else:
            side.unlink(missing_ok=True)
    except OSError:
        pass


def saved_lips(video: Path) -> Optional[dict]:
    try:
        d = json.loads(video.with_suffix(".lips.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------------------------------------------
# Phase 10, stage A: the clip's checks (remiqora-video render/checks.py) - what needed a person watching the draft.
#   black  - (near) black frames;  frozen - the picture stops moving for a while (the model stalled);
#   cut    - a jump inside the shot: a frame far from the one before it, many times the shot's usual motion;
#   blur   - the picture loses its detail against its first frame (smeared, or changed a lot: a close-up, turned away);
#   face   - the last frame's face doesn't look like the shot's reference (its start photo or frame; SFace).
# black / frozen / cut and a long, deep blur are severe: one retake with another seed (render.run, like «не поёт»).
# Frames small and grey through ffmpeg, numpy only, ~1 s a shot; kept next to the shot as <key>.checks.json.
# Thresholds: remiqora-video's (LTX 2.3 and WAN, labelled by eye there), checked on 700 shots of this cache (H3, LTX
# 2.5 / 2.3, 2026-10-23, by eye): every `cut` looked at was a real cut inside the shot (a man in a street becomes a robot
# in a desert, a motorbike a biker, a two-shot a close-up) but one - a flash of light; `black` was only dark night scenes
# (BLACK_* tightened); one `frozen` was a singer standing still - the lips' check drops it (render.run).
# ---------------------------------------------------------------------------------------------------------------
import hashlib  # noqa: E402
import json  # noqa: E402
from dataclasses import asdict, dataclass  # noqa: E402

CHECKS_VERSION = 4        # 4: `hero` / `face` judge only a face turned to the camera (judgeable); 3: `lost` - the face that leaves a close / medium shot; 2: `hero` - the face against the hero's portrait, `still`
WIDTH = 320               # decode width; sharpness is measured at this scale
BLUR_RATIO = 0.35         # a stretch this much softer than the first frame...
BLUR_DIP = 0.6            # ...and softer than the shot's own median by this much (a dip, not the whole shot)
BLUR_STRONG = 0.15        # this soft next to the first frame counts on its own
BLUR_MIN_S = 0.5          # ...for at least this long
BLUR_SEVERE_RATIO = 0.12  # this soft for BLUR_SEVERE_S: smeared or lost - a retake
BLUR_SEVERE_S = 1.0
BLACK_LUMA = 4.0          # mean luma (0-255) below this with the brightest 1 % below BLACK_BRIGHT is a black frame.
BLACK_BRIGHT = 20.0       # remiqora-video's 12 / 48 flagged 9 of 700 shots here - all of them deliberately dark night
                          # scenes (a man in the rain at luma 5, a door in the dark, a lighthouse at night; 2026-10-23)
BLACK_MIN_S = 0.25
FROZEN_DIFF = 0.25        # mean abs difference (0-255) between frames below this is no motion
FROZEN_MIN_S = 1.5
CUT_DIFF = 28.0           # a frame-to-frame jump above this...
CUT_TIMES_MEDIAN = 8.0    # ...and this many times the shot's median motion is a cut
FACE_COSINE_MIN = 0.12    # SFace cosine below this: the shot's face isn't its reference's (remiqora-video's calibration)
# `hero` (severe): the shot's face against the hero's own portrait, the median of FACE_AT's frames - a continuation's
# last frame or a frame drawn unlike her let the face drift from her unseen (a test clip's
# shots at 0.082 and 0.019 went into the video). A wide shot's small face isn't judged; FRAME_FACE_MIN is the frames' own line
HERO_MIN = {"close": 0.3, "medium": 0.3, "medium_close": 0.3}   # the face big enough to judge (not wide, full, a detail)
FACE_AT = tuple(i / 8 for i in range(9))   # nine frames: only the frontal ones count, five left too few
FACE_SEEN = 3             # the face judged in at least this many of them, else not judged (turned away, two people)
# Which faces SFace can judge (`judgeable`). Night trial 2026-12-31: a heroine turned to profile and looking down scored
# 0.0-0.27 against her own portrait (0.47-0.57 on the frames where she faced the camera) - every scene was shot twice.
# Calibrated on 358 judged shots of 22 projects, 2400 one-face frames (2026-12-31): the share of the hero's own frames
# under 0.3 is 1 % on a frontal face and rises to 17 % past yaw 0.35, 42 % past the foreshortening 1.5, 24-63 % under
# 30 px between the eyes, 40-53 % under a detector score of 0.85 (profiles YuNet marks as symmetrical: the score is
# what tells them). With these lines no shot of the hero was flagged (9 before, all turned away) and another person's
# portrait is flagged as often as before (98.0 % against 98.1 % of judged pairs)
FACE_MIN_EYES = 30.0      # pixels between the eyes: a smaller face loses what tells people apart
FACE_MAX_YAW = 0.35       # the nose off the middle between the eyes, along their line, in eye distances
FACE_LENGTH = (0.6, 1.5)  # eyes-to-mouth height in eye distances: above - the eyes are foreshortened (a profile)
FACE_PITCH = (0.4, 0.8)   # where the nose sits between the eyes (0) and the mouth (1): head thrown back / bowed
FACE_JUDGE_SCORE = 0.88   # YuNet's score: a half-turned, dark or smeared face stays under it (a frontal one is 0.9+)
FACE_MIN_SHARP = 60.0     # Laplacian variance of the aligned 112 px face: under it a smear
# `still` (not severe): the median motion of a shot with people below this - an almost still picture (LTX singing from
# its frame with a static camera or a push-in). The median frame-to-frame difference at WIDTH, measured on 100 shots
# of 7 projects (2026-10-30): H3 perform 4.3-14.8 (median 9.7), LTX 2.3 sing 0.5-13.8 (p25 2.7, median 4.1); the
# audit's «almost a still» Golden Hour singers 2.2-2.9 here. A quarter of LTX's singers fall under it, no H3 shot
STILL_DIFF = 3.0
# ...but the line was too strict to say: singing close-ups at 0.5-2.9 looked normal by eye, and on an anime clip it
# marked 12 scenes of 18 (cel-shading and flat fills move few pixels). STILL_DIFF stays what a shot's check records
# (the measure kept next to it); a `still` counts only below STILL_LINE of the scene's framing - a stylized picture
# (anime, cartoon, 3D animation: prompts.stylized) at STILL_STYLIZED of it - and it is a quiet note: grey on the board,
# not among the notes, never a retake but a singer's (render.still_retake). Applied when read, so the shots checked
# before follow it without being checked again. The cache's flagged values 2026-11-01: close sing 0.45-2.9 (40 of 62),
# medium perform 0.9-2.6, anime 0.14-2.7
STILL_LINE = {"close": 0.5, "medium": 1.0, "wide": 1.0,
              "extreme_wide": 1.0, "full": 1.0, "medium_close": 0.5, "detail": 0.5}   # the seven sizes (prompts.FRAMING)
STILL_STYLIZED = 0.5


def still_line(framing: Optional[str], stylized: bool = False) -> float:
    """The motion below which a shot of this framing counts as almost still (`still`)."""
    return STILL_LINE.get(framing or "", STILL_LINE["medium"]) * (STILL_STYLIZED if stylized else 1.0)


def calm(problems, framing: Optional[str], stylized: bool = False):
    """The problems without a `still` above the scene's line (Problem objects or their public dicts); a kept `still`
    dict says its line (`line`), so the board can say «движение 0,4 при норме от 0,5»."""
    if problems is None:
        return None
    line = still_line(framing, stylized)
    out = []
    for p in problems:
        code, value = (p.get("code"), p.get("value")) if isinstance(p, dict) else (p.code, p.value)
        if code == "still":
            if value is not None and float(value) >= line:
                continue
            if isinstance(p, dict):
                p = {**p, "line": round(line, 2), "quiet": True}
        out.append(p)
    return out


SFACE_URL = "https://github.com/opencv/opencv_zoo/raw/ba91a3b91d00d76e86540d4013f944bd6b514e39/models/face_recognition_sface/face_recognition_sface_2021dec.onnx"
SFACE_SHA256 = "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79"
_NAMES = {"black": ("чёрные кадры", "black frames"), "frozen": ("замерло", "frozen"), "cut": ("скачок внутри сцены", "a jump inside the scene"),
          "blur": ("смаз или сильно изменилось", "blurred or changed a lot"), "face": ("лицо не похоже", "the face is not alike"),
          "mute": ("не поёт", "not singing"), "hero": ("лицо не как у героя", "the face is not the hero's"),
          "still": ("почти не движется", "almost still"), "frame": ("кадр не похож на героя", "the frame is not like the hero"),
          "lost": ("лицо ушло из кадра", "the face left the frame")}


def name(code: str) -> str:
    """A problem's name in the interface's language."""
    return i18n.L(*_NAMES[code]) if code in _NAMES else code


@dataclass
class Problem:
    code: str      # black | frozen | cut | blur | face
    at: float      # seconds into the shot
    length: float  # seconds (0 for a cut or a face)
    value: float   # the measure that tripped it

    def to_dict(self) -> dict:
        return {k: round(float(v), 3) if k != "code" else v for k, v in asdict(self).items()}

    @property
    def severe(self) -> bool:
        if self.code == "blur":
            return self.value < BLUR_SEVERE_RATIO and self.length >= BLUR_SEVERE_S
        return self.code in SEVERE


# the codes whose problem asks for a retake (blur: only a long, very soft stretch - Problem.severe); a new detector
# registered in shotcheck.register adds its own codes here and its names to _NAMES
SEVERE = {"black", "frozen", "cut", "hero", "lost"}


def load_gray(video: Path) -> tuple[np.ndarray, float]:
    """Every frame, grey, WIDTH wide: (n, h, w) float32 0..255, and the fps."""
    r = proc.run([config.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, creationflags=NO_WINDOW)
    w, h, rate = r.stdout.strip().split(",")[:3]
    num, _, den = rate.partition("/")
    fps = float(num) / float(den or 1)
    hh = max(2, round(int(h) * WIDTH / int(w) / 2) * 2)
    r = proc.run([config.FFMPEG, "-v", "error", "-i", str(video), "-vf", f"scale={WIDTH}:{hh}:flags=area",
                        "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, creationflags=NO_WINDOW)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, hh, WIDTH).astype(np.float32), fps


def measure(frames: np.ndarray) -> dict:
    f = frames
    lap = -4 * f[:, 1:-1, 1:-1] + f[:, :-2, 1:-1] + f[:, 2:, 1:-1] + f[:, 1:-1, :-2] + f[:, 1:-1, 2:]
    flat = f.reshape(len(f), -1)
    return {"sharp": lap.reshape(len(f), -1).var(axis=1), "luma": flat.mean(axis=1),
            "bright": np.percentile(flat, 99, axis=1),   # the highlights: a dark scene has them, a black frame doesn't
            "diff": np.abs(np.diff(f, axis=0)).reshape(len(f) - 1, -1).mean(axis=1) if len(f) > 1 else np.zeros(0, np.float32)}


def _runs(mask: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= min_len:
                out.append((start, i - start))
            start = None
    return out


def find_problems(m: dict, fps: float) -> list[Problem]:
    sharp, luma, diff = m["sharp"], m["luma"], m["diff"]
    problems: list[Problem] = []
    if len(sharp) < 2:
        return problems
    black = (luma < BLACK_LUMA) & (m["bright"] < BLACK_BRIGHT)
    for s, k in _runs(black, max(1, round(BLACK_MIN_S * fps))):
        problems.append(Problem("black", s / fps, k / fps, float(luma[s:s + k].mean())))
    ref = float(sharp[0])
    if ref > 1.0:
        to_first, to_shot = sharp / ref, sharp / (float(np.median(sharp)) + 1e-6)
        soft = (((to_first < BLUR_RATIO) & (to_shot < BLUR_DIP)) | (to_first < BLUR_STRONG)) & ~black
        for s, k in _runs(soft, max(1, round(BLUR_MIN_S * fps))):
            problems.append(Problem("blur", s / fps, k / fps, float(np.median(sharp[s:s + k]) / ref)))
    if len(diff):
        for s, k in _runs(diff < FROZEN_DIFF, max(1, round(FROZEN_MIN_S * fps))):
            if not black[s:s + k + 1].all():
                problems.append(Problem("frozen", s / fps, (k + 1) / fps, float(diff[s:s + k].mean())))
        typical = float(np.median(diff)) + 1e-3
        for i in np.flatnonzero((diff > CUT_DIFF) & (diff > CUT_TIMES_MEDIAN * typical)):
            if not (black[i] or black[i + 1]):
                problems.append(Problem("cut", float(i + 1) / fps, 0.0, float(diff[i])))
    return sorted(problems, key=lambda p: p.at)


def _sface() -> str:
    from .downloads import fetch_pinned
    return str(fetch_pinned(SFACE_URL, FACE_DIR / "sface.onnx", SFACE_SHA256))


@functools.lru_cache(maxsize=1)
def _recognizer():
    import cv2
    return cv2.FaceRecognizerSF_create(_sface(), "")


def _confident_faces(image: np.ndarray) -> list:
    """YuNet's faces with a confident score (a row: x, y, w, h, five landmarks, the score)."""
    _, detector = _detector()
    detector.setInputSize((image.shape[1], image.shape[0]))
    _, faces = detector.detect(image)
    return [f for f in (faces if faces is not None else []) if f[-1] >= FACE_MIN_SCORE]


def frontal(face) -> bool:
    """A YuNet row's face is turned to the camera and big enough, by its box's score and five points."""
    right_eye, left_eye, nose, right_mouth, left_mouth = np.asarray(face[4:14], np.float64).reshape(5, 2)
    eyes = left_eye - right_eye
    d = float(np.linalg.norm(eyes))
    if d < FACE_MIN_EYES or float(face[-1]) < FACE_JUDGE_SCORE:
        return False
    along = eyes / d
    down = np.array([-along[1], along[0]])   # across the eyes' line, towards the chin (a tilted head counts upright)
    middle = (right_eye + left_eye) / 2
    length = float(((right_mouth + left_mouth) / 2 - middle) @ down)
    if not FACE_LENGTH[0] <= length / d <= FACE_LENGTH[1]:
        return False
    return (abs(float((nose - middle) @ along)) / d <= FACE_MAX_YAW
            and FACE_PITCH[0] <= float((nose - middle) @ down) / length <= FACE_PITCH[1])


def judgeable(image: np.ndarray, face) -> bool:
    """Whether SFace may judge this face of a shot's frame: `frontal`, and not smeared."""
    if not frontal(face):
        return False
    import cv2
    gray = cv2.cvtColor(_recognizer().alignCrop(image, face), cv2.COLOR_BGR2GRAY)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var()) >= FACE_MIN_SHARP


def _face_feature(image: np.ndarray, judged: bool = False):
    """The embedding of the one confident face in `image`; more than one isn't judged (two people: which is whose?).
    `judged`: a shot's frame - a face turned away, too small or smeared gives None too (`judgeable`)."""
    faces = _confident_faces(image)
    if len(faces) != 1 or (judged and not judgeable(image, faces[0])):
        return None
    rec = _recognizer()
    return rec.feature(rec.alignCrop(image, faces[0]))


@functools.lru_cache(maxsize=1)
def _still_detector():
    """A detector of its own for a photo's crop (render.start_crop): the lips check's one is fed by another thread and
    its input size is its own state."""
    import cv2
    return cv2.FaceDetectorYN_create(_yunet(), "", (320, 320), score_threshold=FACE_MIN_SCORE)


def imread(path, flags: int = 1):
    """cv2.imread that works for non-ASCII paths on Windows (plain cv2.imread returns None there): None when unreadable."""
    import cv2
    try:
        data = np.fromfile(str(path), np.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def imwrite(path, img) -> bool:
    """cv2.imwrite that works for non-ASCII paths on Windows; the format comes from the file's extension."""
    import cv2
    ok, buf = cv2.imencode(Path(path).suffix or ".png", img)
    if ok:
        buf.tofile(str(path))
    return bool(ok)


def face_picture(path: Path) -> tuple[Optional[tuple[int, int, int, int]], Optional[tuple[int, int]]]:
    """A photo's one confident face (x, y, w, h in its pixels) and the photo's size: (None, size) when there is no face
    or more than one (a group: which face is whose?), (None, None) when it can't be read. The photo is the one
    cv2.imread returns, EXIF rotation and all - the same picture render.fit_frame crops."""
    try:
        import cv2
        img = imread((path))
    except Exception:  # noqa: BLE001 - a crop is a bonus, never a blocker
        return None, None
    if img is None:
        return None, None
    h, w = img.shape[:2]
    try:
        detector = _still_detector()
        detector.setInputSize((w, h))
        _, rows = detector.detect(img)
    except Exception:  # noqa: BLE001 - YuNet is downloaded on the first call: no net, no crop
        return None, (w, h)
    faces = [f for f in (rows if rows is not None else []) if f[-1] >= FACE_MIN_SCORE]
    if len(faces) != 1:
        return None, (w, h)
    x, y, fw, fh = (round(float(v)) for v in faces[0][:4])
    return (x, y, fw, fh), (w, h)


def face_similarity(video: Path, reference: Path) -> Optional[float]:
    """SFace cosine of the reference's face and the clip's last frame's face; None when not judged (either face is
    turned away, too small or smeared: a continuation's start frame may be a profile)."""
    try:
        import cv2
        ref = imread((reference))
        a = _face_feature(ref, judged=True) if ref is not None else None
        if a is None:
            return None
        r = proc.run([config.FFMPEG, "-v", "error", "-sseof", "-0.1", "-i", str(video), "-frames:v", "1", "-f", "image2pipe",
                            "-vcodec", "png", "-"], capture_output=True, creationflags=NO_WINDOW)
        frame = cv2.imdecode(np.frombuffer(r.stdout, np.uint8), cv2.IMREAD_COLOR) if r.stdout else None
        b = _face_feature(frame, judged=True) if frame is not None else None
        return None if b is None else float(_recognizer().match(a, b, cv2.FaceRecognizerSF_FR_COSINE))
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        return None


def frames_at(video: Path, at: tuple[float, ...] = FACE_AT) -> list[np.ndarray]:
    """The shot's frames at these shares of its length (0 - the first, 1 - the last), full size, BGR."""
    r = proc.run([config.FFPROBE, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, creationflags=NO_WINDOW)
    w, h, n = (int(v) for v in r.stdout.strip().split(",")[:3])
    idx = sorted({min(n - 1, round(a * (n - 1))) for a in at})
    pick = "+".join(f"eq(n,{i})" for i in idx)
    r = proc.run([config.FFMPEG, "-v", "error", "-i", str(video), "-vf", f"select='{pick}'", "-fps_mode", "passthrough",
                        "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], capture_output=True, creationflags=NO_WINDOW)
    return list(np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w, 3))


# GPU night trial 2026-12-12: a medium close-up whose camera slid from the face down to the trousers in 3 s passed every
# check - hero_similarity's median only counts the frames that show a face. A close / medium shot that starts on a face
# and ends without one lost its subject: severe, a retake.
LOST_AT = (0.0, 0.2, 0.7, 0.85, 1.0)


def face_lost(video: Path) -> Optional[float]:
    """The share of the shot where its face is gone: a face in the first two of LOST_AT's frames and none in the last
    three; None when the face stays (or was never there: a back, a stylized face YuNet does not find)."""
    try:
        seen = [bool(_confident_faces(np.ascontiguousarray(f))) for f in frames_at(video, LOST_AT)]
        if len(seen) == len(LOST_AT) and seen[0] and seen[1] and not any(seen[2:]):
            return LOST_AT[2]
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        pass
    return None


def hero_similarity(video: Path, portrait: Path) -> Optional[float]:
    """SFace cosine of the hero's portrait and the shot's face: the median over FACE_AT's frames that show one face it
    can judge (`judgeable`); None - cannot judge: the portrait has no face or fewer than FACE_SEEN frames do."""
    try:
        import cv2
        ref = imread((portrait))
        a = _face_feature(ref) if ref is not None else None
        if a is None:
            return None
        scores = []
        for f in frames_at(video):
            b = _face_feature(np.ascontiguousarray(f), judged=True)
            if b is not None:
                scores.append(float(_recognizer().match(a, b, cv2.FaceRecognizerSF_FR_COSINE)))
        return float(np.median(scores)) if len(scores) >= FACE_SEEN else None
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        return None


def heroes_similarity(video: Path, portraits: list[Path]) -> Optional[float]:
    """Several heroes in one shot (a film's scene, its «лица»): per portrait the SFace cosine to the likest face of a
    frame, the median over FACE_AT's frames; the shot is as like as its least like hero, so a hero missing from the
    shot (or turned into the other one) fails it. A frame counts when its faces can be judged - one with a turned face
    beside them is left out (it may be the very hero looked for), a passer-by's small one is not minded. None when no
    portrait has one face or fewer than FACE_SEEN frames count."""
    try:
        import cv2
        refs = []
        for p in portraits:
            im = imread((p))
            a = _face_feature(im) if im is not None else None
            if a is not None:
                refs.append(a)
        if not refs:
            return None
        rec = _recognizer()
        per: list[list[float]] = [[] for _ in refs]
        for f in frames_at(video):
            f = np.ascontiguousarray(f)
            faces = _confident_faces(f)
            good = [judgeable(f, x) for x in faces]
            widest = max((float(x[2]) for x in faces), default=0.0)
            if not any(good) or any(not g and float(x[2]) >= widest / 2 for x, g in zip(faces, good)):
                continue
            feats = [rec.feature(rec.alignCrop(f, x)) for x, g in zip(faces, good) if g]
            for k, a in enumerate(refs):
                per[k].append(max(float(rec.match(a, b, cv2.FaceRecognizerSF_FR_COSINE)) for b in feats))
        if len(per[0]) < FACE_SEEN:
            return None
        return min(float(np.median(v)) for v in per)
    except Exception:  # noqa: BLE001 - a check is a bonus, never a blocker
        return None


def motion(m: dict) -> Optional[float]:
    """The shot's typical motion: the median frame-to-frame difference (`still` below STILL_DIFF)."""
    return float(np.median(m["diff"])) if len(m["diff"]) else None


def check_clip(video: Path, reference: Optional[Path] = None, hero: Optional[Path] = None, framing: Optional[str] = None,
               people: bool = False) -> list[Problem]:
    """The problems of a shot, kept next to it (<key>.checks.json); `reference` - the face it should keep (a start
    photo, the last frame a continuation starts from, a Ref2VA photo) - adds the face check. `hero` - the portrait of
    the one hero in the scene: the face is judged against it instead (`hero`, severe; `framing` - a wide shot's isn't
    judged). `people`: a scene with someone in it - an almost still shot is `still`. Never raises: a shot that can't be
    read has no problems."""
    side = video.with_suffix(".checks.json")
    judge = bool(hero and hero.exists() and framing in HERO_MIN)
    face_sig = (f"hero:{hashlib.sha1(hero.read_bytes()).hexdigest()[:12]}:{framing}" if judge
                else hashlib.sha1(reference.read_bytes()).hexdigest()[:12] if reference and reference.exists() else "")
    sig = face_sig + (":people" if people else "")
    try:
        saved = json.loads(side.read_text(encoding="utf-8"))
        if saved.get("version") == CHECKS_VERSION and saved.get("face_sig", "") == sig:
            return [Problem(**p) for p in saved["problems"]]
    except (OSError, ValueError, TypeError, KeyError):
        pass
    try:
        frames, fps = load_gray(video)
        m = measure(frames)
        problems = find_problems(m, fps)
        if people and (mo := motion(m)) is not None and mo < STILL_DIFF:
            problems.append(Problem("still", 0.0, len(frames) / fps, mo))
        if framing in HERO_MIN and (reference or hero) and (at := face_lost(video)) is not None:
            problems.append(Problem("lost", at * len(frames) / fps, 0.0, 0.0))
        score = hero_similarity(video, hero) if judge else None
        if score is not None and score < HERO_MIN[framing]:
            problems.append(Problem("hero", 0.0, 0.0, score))
        # the portrait's face not found (a stylized portrait) or the face seen too seldom: the start frame's check as
        # before, so a scene is never left with no face check at all
        if score is None and reference and reference.exists():
            score = face_similarity(video, reference)
            if score is not None and score < FACE_COSINE_MIN:
                problems.append(Problem("face", (len(frames) - 1) / fps, 0.0, score))
    except Exception:  # noqa: BLE001
        return []
    problems.sort(key=lambda p: p.at)
    try:
        side.write_text(json.dumps({"version": CHECKS_VERSION, "face_sig": sig, "problems": [p.to_dict() for p in problems]}),
                        encoding="utf-8")
    except OSError:
        pass
    return problems


# The beat clip's `still`: EVERY scene is judged, not only those with people - the renderer
# cuts a 3 s shot on the beat and a frozen one is a hole. Lines by framing, motion = the median frame-to-frame difference
# at WIDTH (the same measure as STILL_DIFF). 31 accepted scenes of trial beat clips (H3 final, 73 frames)
# moved: macro 2.2-27 (median 4.7), medium 2.3-19 (6.5), wide 1.15-11 (3.9); the lowest are a pyro fountain at 1.15, sparks
# 1.52 and rain of sparks 1.68. A line at 0.4-0.7 of the lowest of each framing keeps all of them and flags a picture that
# barely lives (a frozen take measures < 0.3: FROZEN_DIFF is 0.25)
BEAT_STILL = {"macro": 1.0, "close": 1.0, "medium": 1.5, "wide": 0.8}


# Per model of the beat clip's scenes (beat_models.MODELS). H3's are the measured lines above.
# LTX 2.5 moves about three times less than H3 (live test 2026-11-07, same pool «Neon Samurai», final: median motion 1.57 vs
# 4.68, the calmest accepted LTX scene 0.77): half of H3's lines, still above a frozen take (< FROZEN_DIFF 0.25 + margin)
BEAT_STILL_BY_MODEL = {"h3": BEAT_STILL, "ltx25": {"macro": 0.5, "close": 0.5, "medium": 0.75, "wide": 0.4}}
MIN_MEASURED = 8   # frames left after the pre-roll is cut: fewer than that - the whole scene is measured


def beat_still_line(framing: Optional[str], model: Optional[str] = None) -> float:
    lines = BEAT_STILL_BY_MODEL.get(model or "h3", BEAT_STILL)
    return lines.get(framing or "", lines["medium"])


def scene_still(video: Path, framing: Optional[str] = None, model: Optional[str] = None) -> dict:
    """{motion, line, still} for a beat clip's scene of this framing and model; `still` True below the line. The scene's pre-roll
    (beat_models.preroll: the first frames of an i2v scene stand still) is not measured. A scene that can't be read
    gives motion None and still False (an unreadable file is not a reason to reshoot it again)."""
    try:
        frames, fps = load_gray(video)
        mo = motion(measure(_after_preroll(frames, fps, model)))
    except Exception:  # noqa: BLE001
        mo = None
    line = beat_still_line(framing, model)
    return {"motion": None if mo is None else round(mo, 3), "line": line, "still": mo is not None and mo < line}


def _after_preroll(frames: np.ndarray, fps: float, model: Optional[str]) -> np.ndarray:
    from . import beat_models
    k = int(round(beat_models.preroll(model) * fps))
    return frames[k:] if len(frames) - k >= MIN_MEASURED else frames


def best_take(videos: list[Path], avoid=(), model: Optional[str] = None) -> Optional[Path]:
    """The most moving of several takes of a scene (the biggest median motion); the first when they are equal, None when
    none is readable. `avoid`: takes with a fault the caller found (a face on a faceless hero) - a take outside it always
    beats one inside it, however much it moves; when all are in it, the most moving of them."""
    avoid = set(avoid)
    pool = [v for v in videos if v not in avoid] or list(videos)
    best, best_mo = None, -1.0
    for v in pool:
        mo = scene_still(v, model=model)["motion"]
        if mo is not None and mo > best_mo:
            best, best_mo = v, mo
    return best


def saved(video: Path) -> Optional[list[dict]]:
    """The checks kept next to a shot (public form), None when it was never checked. A shot checked by an older
    version keeps what it found then (check_clip checks only a new shot)."""
    try:
        d = json.loads(video.with_suffix(".checks.json").read_text(encoding="utf-8"))
        return public([Problem(**p) for p in d["problems"]]) if 1 <= int(d.get("version") or 0) <= CHECKS_VERSION else None
    except (OSError, ValueError, TypeError, KeyError):
        return None


def severe(problems: list[Problem]) -> bool:
    return any(p.severe for p in problems)


def badness(problems: list[Problem]) -> float:
    """For picking the better of two takes (remiqora-video chain._badness): a severe one weighs most; `still` (the
    whole shot's length) weighs as one light problem - an 8 s calm shot weighed almost as much as a severe one."""
    return sum((10 if p.severe else 1) + (0 if p.code == "still" else p.length) for p in problems)


def better(a: list[Problem], b: list[Problem]) -> bool:
    """Whether take `a` is better than `b`: fewer and lighter problems; alike - the face closer to the hero's and the
    livelier shot (`hero` and `still` carry their measure)."""
    if badness(a) != badness(b):
        return badness(a) < badness(b)
    val = lambda ps, code: next((p.value for p in ps if p.code == code), None)  # noqa: E731
    for code in ("hero", "still"):
        x, y = val(a, code), val(b, code)
        if x is not None and y is not None and x != y:
            return x > y
    return False


def public(problems: list[Problem]) -> list[dict]:
    """The board's form: `quiet` - a note to glance at, not a fault (`still`); `line` - the measure's line where the
    note says it (the hero's face: the similarity it must reach)."""
    return [{**p.to_dict(), "name": name(p.code), "severe": p.severe, **({"quiet": True} if p.code == "still" else {}),
             **({"line": HERO_MIN.get("close")} if p.code == "hero" else {})} for p in problems]
