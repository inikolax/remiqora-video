"""The writer and shoot() as an outside report found them: the Windows memory guard is retried once like CUDA's "out of
memory" (issue 1); the writer's user messages ask for the text language (issue 2); a reply that counts the cast from 0 is
read right (issue 3). No GPU, no worker, no LLM.

    .venv/Scripts/python.exe tools/test_issues_writer.py
"""
from __future__ import annotations

import asyncio
import json
import shutil
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config, items, jobs  # noqa: E402
from app.llm import client, writer  # noqa: E402
from app.engine.comfy import COMFY, EngineError  # noqa: E402

failed = 0


def check(cond, what):
    global failed
    print(f"  {'ok ' if cond else 'FAIL'} {what}")
    failed += not cond


# ---------- issue 1: shoot() and the memory guard ----------

GUARD = ("UNETLoader: Не хватает памяти (RAM + файл подкачки), чтобы открыть a.safetensors: нужно 19.8 ГБ. / Not enough "
         "memory (RAM + page file) to open a.safetensors: 19.8 GB needed, 18.6 GB free.")
calls: list[str] = []


async def no_engine(job, model, loras, ref):
    return []


async def free():
    calls.append("free")


def shoot(*errors):
    """shoot() on a worker whose runs raise `errors` in turn, then succeed. -> the error that came out, or None."""
    left = list(errors)
    calls.clear()

    async def run(graph, on_node, on_progress):
        calls.append("run")
        if left:
            raise EngineError(left.pop(0))
        return {"9": {"gifs": [{"filename": "a.mp4", "subfolder": "", "type": "output"}]}}

    COMFY.run = run
    try:
        asyncio.run(jobs.shoot(jobs.Job(id="t", kind="scene", params={}), "p", 64, 64, 9, 1, [], None, "x", model="h3"))
    except EngineError as e:
        return str(e)
    return None


config.ENGINE = "local"
jobs.engine = no_engine
jobs.timings.record = lambda *a, **k: None
COMFY.free = free

check(shoot(GUARD) is None and calls == ["run", "free", "run"], "the memory guard: free, then the scene once more")
check(shoot(GUARD, GUARD) == GUARD and calls == ["run", "free", "run"], "the guard twice: one retry, then the error")
check(shoot("KSampler: CUDA out of memory") is None and calls == ["run", "free", "run"], "CUDA out of memory: as before")
check(shoot("KSampler: bad prompt") is not None and calls == ["run"], "another error: no retry")


# ---------- issue 2: the user messages ask for the text language ----------

class Stub:
    """A writer's llama-server: keeps what it was asked, answers with `reply`."""

    def __init__(self, reply=None):
        self.asked, self.reply = [], reply or {}
        self.calls = self.cached = 0
        self.model = type("M", (), {"name": "stub"})()

    async def chat_json(self, system, user, schema, **kw):
        self.calls += 1
        self.asked.append(user)
        return self.reply


def with_stub(stub):
    @asynccontextmanager
    async def session(model_id=None):
        yield stub
    client.session = session


async def nothing(*a, **k):
    pass


writer._fix_round = nothing


def messages(lang, long_film):
    """The first user message of a long film's outline or of a clip's treatment, in `lang` (a video's language code)."""
    stub = Stub()
    with_stub(stub)
    if long_film:
        plan = writer.new_plan("A film: the sign says «the same in Russian»", 600, "one", seed=1)
        run = writer.write_long
    else:
        slots = [{"seconds": 5.0, "part": "verse", "chapter": 0}]
        plan = writer.new_clip_plan("A clip: «the same in Russian»", "one", "",
                                    {"song": "s", "name": "n", "from": 0, "to": 5, "bpm": 100, "bar_s": 2.4}, slots)
        run = writer.write_clip
    plan["lang"] = lang

    async def stop(*a, **k):
        raise EngineError("enough")

    writer._rewrite, rewrite = stop, writer._rewrite
    try:
        asyncio.run(run(plan))
    except EngineError:
        pass
    finally:
        writer._rewrite = rewrite
    return stub.asked[0]


for long_film, what in ((True, "outline"), (False, "treatment")):
    ru, en, de = (messages(code, long_film) for code in ("ru", "en", "de"))
    check("ru - the same in Russian; place_en" in ru, f"{what}, Russian: word for word as before")
    check("local - a plain description of the same in English; place_en" in en, f"{what}, English: a plain English description")
    check("local - the same in German; place_en" in de, f"{what}, German: the same in German")
    check(all("«the same in Russian»" in m for m in (ru, en, de)), f"{what}: the user's own words are left alone")


def request(lang, reply):
    """What chat_json sends in `lang` and what it gives back for the model's `reply`."""
    sent = {}
    post, client._post = client._post, lambda path, body: sent.update(body) or {"choices": [{"message": {"content": json.dumps(reply)}}]}
    client.use_lang(lang)
    c = client.Client(type("M", (), {"name": "stub", "bytes": 1, "mmproj": None})())
    s = {"type": "string"}
    schema = {"type": "object", "properties": {"title_ru": s, "cast": {"type": "array", "items": {
        "type": "object", "properties": {"en": s, "ru": s}, "required": ["en", "ru"]}}}, "required": ["title_ru", "cast"]}
    try:
        got = asyncio.run(c.chat_json("- ru, title_ru: in Russian", 'Idea: le ru du village\n{"ru": "x"}', schema, use_cache=False))
    finally:
        client._post = post
    return sent, got


cache_dir, config.LLM_CACHE = config.LLM_CACHE, Path(tempfile.mkdtemp())
sent, got = request("English", {"title_local": "T", "cast": [{"en": "a", "local": "b"}]})
sys_text, user_text = (m["content"] if isinstance(m["content"], str) else json.dumps(m["content"], ensure_ascii=False) for m in sent["messages"])
check("_ru" not in json.dumps(sent) and '"ru"' not in json.dumps(sent["response_format"]), "English: no field is named ru in the request")
check(sys_text.startswith("- local, title_local: in English"), "English: the rules name the fields as the schema does")
check("le ru du village" in user_text and '"ru' not in user_text.replace("\\", ""), "English: the user's own «ru» stays, the JSON's name changes")
check(got == {"title_ru": "T", "cast": [{"en": "a", "ru": "b"}]}, "English: the answer comes back with our names")
sent, got = request("Russian", {"title_ru": "Т", "cast": []})
check('"title_ru"' in json.dumps(sent["response_format"]) and "local" not in json.dumps(sent), "Russian: the request as before")
shutil.rmtree(config.LLM_CACHE)
config.LLM_CACHE = cache_dir

for lang, want in (("English", "A 40-year-old woman with brown hair"), ("German", "Die Frau")):
    client.use_lang(lang)
    plan = {"cast": [{"en": "a 40-year-old woman with brown hair", "ru": "Die Frau"}]}
    writer._full_looks(plan)
    check(plan["cast"][0]["ru"] == want, f"{lang}: a hero's short look for the user -> {want}")

client.use_lang("English")
prop = {"mode": "one", "items": [{"kind": "guitar", "name": "Russian doll", "en": "a doll"}]}
real = items.props, items.clothes
items.props = lambda plan: plan["items"]
items.clothes = lambda plan: []
check("Russian text" not in items.writer_lines(prop) and "Russian doll" in items.writer_lines(prop), "items, English: no Russian text asked, the name stays")
client.use_lang("Russian")
check("in the Russian text by its name" in items.writer_lines(prop), "items, Russian: as before")
items.props, items.clothes = real


# ---------- issue 3: a reply that counts the cast from 0 ----------

def several(n=2, scenes=6):
    plan = writer.new_plan("two friends", scenes * 5, "several", seed=1)
    plan["cast"] = [{"en": f"person {k}", "outfit_en": "coat", "gender": "female"} for k in range(1, n + 1)]
    return plan


def reply(*whos):
    return {"scenes": [{"scene": i + 1, "who": w, "beats_en": ["She waves."]} for i, w in enumerate(whos)]}


def rewrite(*whos, n=2):
    """A rewrite batch answered with `whos`. -> (the scenes' who after it, the reply as the cache holds it)."""
    plan, got = several(n, len(whos)), reply(*whos)
    for s in plan["scenes"]:
        s["who"] = []
    asyncio.run(writer._rewrite(Stub(got), plan, list(range(len(whos))), {}, "Rewrite.", 1))
    return [s["who"] for s in plan["scenes"]], got


who, cached = rewrite([0], [0], [0], [1], [1], [1])
check(who == [[1], [1], [1], [2], [2], [2]], "a batch counted from 0: A, A, A, B, B, B")
check(cached == reply([0], [0], [0], [1], [1], [1]), "the cached reply is not changed")
check(rewrite([1], [2], [1, 2])[0] == [[1], [2], [1, 2]], "counted from 1: as it is")
check(rewrite([1], [1])[0] == [[1], [1]], "a part of a batch without 0: as it is")
check(rewrite([0], [2])[0] == [[], [2]], "0 beside 2 of two people: no shift, the 0 dropped as before")
check(rewrite([0, "B"], [1, None])[0] == [[], [1]], "not numbers: no shift, no crash")

plan = several()
plan.pop("cast")   # the reply decides the cast: how many there are is read from the same reply
with_stub(Stub({**reply([0], [2], [1]), "cast": [{"en": f"p{k}", "outfit_en": "coat", "gender": "female", "age": 30, "ru": "", "outfit_ru": ""}
                                                  for k in range(3)]}))
plan["scenes"] = plan["scenes"][:3]
asyncio.run(writer.write(plan))
check([s["who"] for s in plan["scenes"]] == [[1], [3], [2]], "the storyboard, its cast in the same reply: shifted by it")


if __name__ == "__main__":
    print("FAILED" if failed else "all ok")
    sys.exit(1 if failed else 0)
