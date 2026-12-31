"""The home page's catalogue of «ideas»: a ready idea (text, kind, frame, length, look) with a poster and a short loop.

Media per idea id: the studio's own (data/ideas/<id>.webp|.jpg, <id>.mp4: private, not in git) win over the shipped ones
(app/idea_tiles/, made by tools/make_idea_tiles.py --ship). The folder of shipped tiles may not exist."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from PIL import Image

from . import config

OWN = config.DATA_DIR / "ideas"
TILES = Path(__file__).resolve().parent / "idea_tiles"

KINDS = ("story", "clip", "photo", "toon", "beat")
NEEDS = (None, "song", "photo")
ASPECTS = ("16:9", "9:16", "1:1", None)   # None: as the photo
ASPECT_RATIO = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, None: 0.8}
SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")

# id, kind, aspect, seconds, look id (None: as the photo), needs, name_ru, text_ru, name_en, text_en
_ROWS = [
    ("roof-evening", "story", "16:9", 30, "night_neon", None, "Вечер на крыше",
     "Двое встречаются на крыше над ночным городом и не решаются сказать главное.", "Evening on the Roof",
     "Two people meet on a rooftop above the night city, and neither dares to say what matters."),
    ("forest-breath", "clip", "9:16", 30, "fairy_forest", "song", "Как дышит лес",
     "Девушка идёт через утренний лес и поёт, а свет пробивается сквозь кроны.", "How the Forest Breathes",
     "A girl walks through a morning forest, singing, while light breaks through the treetops."),
    ("bottle-letter", "story", "16:9", 30, "live_cinema", None, "Письмо в бутылке",
     "Смотритель маяка находит бутылку с письмом и плывёт искать того, кто его написал.", "Message in a Bottle",
     "A lighthouse keeper finds a bottle with a letter and sails off to find whoever wrote it."),
    ("first-pancake", "toon", "1:1", 20, "cartoon3d", None, "Первый блин",
     "Маленький дракон учится печь блины. Первый блин улетает в окно.", "The First Pancake",
     "A little dragon learns to bake pancakes. The first one flies out of the window."),
    ("jungle-dj", "beat", "16:9", 24, "synthwave", "song", "Диджей в джунглях",
     "Диджей играет в ночных джунглях: лазеры, неон и цветы вспыхивают в такт.", "DJ in the Jungle",
     "A DJ plays in the night jungle: lasers, neon and flowers flash in time with the beat."),
    ("lamp-man", "story", "16:9", 60, "noir", None, "Человек под фонарём",
     "Детектив ждёт под фонарём человека, который уже не придёт.", "The Man Under the Lamp",
     "A detective waits under a streetlamp for a man who is never going to come."),
    ("over-shoulder", "photo", None, 8, None, "photo", "Взгляд через плечо",
     "Девушка на берегу оборачивается к камере и улыбается.", "Over the Shoulder",
     "A girl on the shore turns to the camera and smiles."),
    ("first-spark", "story", "16:9", 30, "fantasy_epic", None, "Первая искра",
     "Ученик мага впервые берёт палочку, и искры разлетаются по всему залу.", "The First Spark",
     "A young mage's apprentice picks up a wand for the first time, and sparks fly across the whole hall."),
    ("yellow-dress", "clip", "16:9", 60, "live_cinema", "song", "Жёлтое платье",
     "Девушка в жёлтом платье идёт по ночной набережной и поёт о том, что не вернётся.", "The Yellow Dress",
     "A girl in a yellow dress walks along a night embankment, singing about what will not come back."),
    ("misty-river", "toon", "16:9", 30, "watercolor", None, "Туманная река",
     "Олень переходит туманную реку на рассвете. Ни слова, только лес и вода.", "The Misty River",
     "A deer crosses a misty river at dawn. Not a word, only forest and water."),
    ("on-air-95", "clip", "9:16", 60, "synthwave", "song", "Эфир 95-го",
     "Певица из девяностых поёт на ярком фоне, как в старом телеэфире.", "On Air, 1995",
     "A singer from the nineties performs against a bright backdrop, like on an old TV broadcast."),
    ("night-race", "story", "16:9", 30, "cyberpunk", None, "Ночной заезд",
     "Гонщица выходит из машины посреди ночного города. Соперники уже ждут.", "Night Race",
     "A racer steps out of her car in the middle of the night city. Her rivals are already waiting."),
    ("guitar-waited", "clip", "16:9", 30, "golden_hour", "song", "Гитара ждала",
     "Клип без людей: старая гитара десять лет ждала в футляре.", "The Guitar Waited",
     "A clip with no people: an old guitar has waited in its case for ten years."),
    ("future-city", "story", "16:9", 30, "space", None, "Город будущего",
     "Девушка впервые в городе будущего: над мостом летят корабли, и она не может отвести взгляд.", "City of the Future",
     "A girl is in the city of the future for the first time: ships fly over the bridge and she cannot look away."),
    ("beat-butterflies", "beat", "16:9", 24, "fairy_forest", "song", "Бабочки под бит",
     "Ночной лес под бит: светящиеся бабочки взлетают на каждую долю.", "Butterflies to the Beat",
     "A night forest to the beat: glowing butterflies take off on every beat."),
    ("portrait-alive", "photo", None, 8, None, "photo", "Портрет оживает",
     "Портрет оживает: она медленно поднимает взгляд в камеру.", "The Portrait Comes Alive",
     "The portrait comes alive: she slowly raises her eyes to the camera."),
    ("grandma-fence", "story", "16:9", 60, "live_cinema", None, "Забор у бабушки",
     "Дед чинит забор, бабушка командует. Забор падает в третий раз.", "Grandma's Fence",
     "Grandpa mends the fence while grandma gives orders. The fence falls down for the third time."),
    ("first-step", "story", "16:9", 30, "space", None, "Первый шаг",
     "Капсула садится в светящемся лесу. Она делает первый шаг по чужой планете.", "The First Step",
     "A capsule lands in a glowing forest. She takes her first step on an alien planet."),
    ("umbrella-market", "story", "16:9", 30, "rainy_city", None, "Рынок зонтов",
     "Ночной рынок под дождём: сотни светящихся зонтов, и она ищет в толпе один.", "The Umbrella Market",
     "A night market in the rain: hundreds of glowing umbrellas, and she looks for one in the crowd."),
]
_KEYS = ("id", "kind", "aspect", "seconds", "look", "needs", "name_ru", "text_ru", "name_en", "text_en")
IDEAS = [dict(zip(_KEYS, r)) for r in _ROWS]
BY_ID = {x["id"]: x for x in IDEAS}

_ratio_cache: dict = {}   # (path, mtime_ns) -> width / height


def _find(iid: str, exts: tuple[str, ...]) -> Optional[Path]:
    """The studio's own file wins over the shipped one; an id outside the catalogue never builds a path."""
    if iid not in BY_ID:
        return None
    for base in (OWN, TILES):
        for ext in exts:
            p = base / f"{iid}{ext}"
            if p.is_file():
                return p
    return None


def poster_path(iid: str) -> Optional[Path]:
    return _find(iid, (".webp", ".jpg"))


def video_path(iid: str) -> Optional[Path]:
    return _find(iid, (".mp4",))


def _ratio(x: dict, poster: Optional[Path]) -> float:
    if poster:
        key = (str(poster), poster.stat().st_mtime_ns)
        if key not in _ratio_cache:
            try:
                with Image.open(poster) as im:
                    w, h = im.size
                _ratio_cache[key] = w / h if h else None
            except Exception:   # a broken file: fall back to the aspect
                _ratio_cache[key] = None
        if _ratio_cache[key]:
            return round(_ratio_cache[key], 4)
    return round(ASPECT_RATIO[x["aspect"]], 4)


def _url(iid: str, what: str, p: Optional[Path]) -> Optional[str]:
    return f"/api/ideas/{iid}/{what}?v={p.stat().st_mtime_ns // 1_000_000}" if p else None


def public() -> list[dict]:
    out = []
    for x in IDEAS:
        pp, vp = poster_path(x["id"]), video_path(x["id"])
        out.append({**x, "poster": _url(x["id"], "poster", pp), "video": _url(x["id"], "video", vp), "ratio": _ratio(x, pp)})
    return out
