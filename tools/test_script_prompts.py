"""The screenwriter fixes after the night tests of 2026-12-10 (prompt formula 4, writer.RULES_V 7), without a GPU or an
LLM: a hero's carried things said as their own (test 05), strangers in the background not the hero (test 04), a clip
showing its singer in two scenes of three and the idea's clothes over an actor's card (test 06), «Оживить фото» with no
portrait, places or frames for one shot and the user's photo never drawn over (test 02), ru in the third person; older
plans word for word. RULES_V 8 (test 04): the singer sings in every scene the voice sings through, walking or not, and
her scenes change framing; the delivery never raises the autopilot's share of inserts.

    .venv\\Scripts\\python.exe tools\\test_script_prompts.py
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import autopilot as ap, clip_api, frames  # noqa: E402
from app.llm import writer  # noqa: E402
from app.planner import prompts  # noqa: E402

failed = 0


def ok(cond, what: str) -> None:
    global failed
    if cond:
        print(f"  ok  {what}")
    else:
        failed += 1
        print(f"FAIL  {what}")


KAI = {"name": "Кай", "kind": "person", "gender": "male", "age": 27, "from_actor": True, "photo": "kai.png",
       "en": "a man of about 27 with tousled light-brown hair, a short beard and grey eyes",
       "outfit_en": "a worn brown leather coat over a dark green shirt, leather gloves, a satchel, a pale bone wand"}
LIRA = {"name": "Лира", "kind": "person", "gender": "female", "age": 25, "from_actor": True, "photo": "lira.png",
        "en": "a woman of about 25 with long wavy dark-auburn hair and green eyes",
        "outfit_en": "a dark emerald velvet robe, a black corset belt, a silver crescent pendant, holding a slim dark wooden wand"}
NIKA = {"name": "Ника", "kind": "person", "gender": "female", "age": 27, "from_actor": True, "photo": "nika.png",
        "en": "a woman of about 27 with long black hair in a high ponytail and dark eyes",
        "outfit_en": "a fitted black tank top, olive cargo pants, fingerless gloves and a thin leather choker",
        "outfit_ru": "облегающая чёрная майка, оливковые карго-штаны, перчатки без пальцев, тонкий кожаный чокер"}


def scene(i: int, kind: str = "new", **kw) -> dict:
    return {"index": i, "kind": kind, "chain": 0, "start": 5.0 * i, "end": 5.0 * i + 5, "framing": "medium", "camera": "static",
            "beats_en": ["He walks toward the camera slowly."], "place_en": "A quiet street at dusk with old brick houses.",
            "sound_en": "", "to_en": "", "ru": "Он идёт к камере по тихой улице.", **kw}


def story(v: int, cast: list[dict], scenes: list[dict], mode: str = "") -> dict:
    return {"mode": mode or ("one" if len(cast) == 1 else "several"), "cast": copy.deepcopy(cast), "scenes": scenes,
            "style_en": "live-action cinematic film, natural light, shallow depth of field, warm palette.", "audio_en": "",
            "prompt_v": v, "rules_v": 7 if v >= 4 else 6, "idea": "x", "lang": "ru"}


def carried() -> None:
    print("the things a hero carries (formula 4, test 05)")
    worn, items = prompts.split_outfit(KAI["outfit_en"])
    ok(worn == "a worn brown leather coat over a dark green shirt, leather gloves" and items == ["a satchel", "a pale bone wand"],
       f"Kai's card: clothes and items apart ({worn!r} | {items})")
    worn, items = prompts.split_outfit(LIRA["outfit_en"])
    ok(items == ["a slim dark wooden wand"] and "holding" not in worn, "«holding a wand» is an item, the verb dropped")
    ok(prompts.split_outfit(NIKA["outfit_en"]) == (NIKA["outfit_en"], []), "nothing carried: the outfit as it is")
    ok(prompts.split_outfit("a leather belt with a dagger, black boots")[1] == [], "a belt with a dagger is worn, not carried")
    ok(prompts.split_outfit("a red coat and a black umbrella")[1] == ["a black umbrella"], "«and an umbrella» splits off")

    both = scene(0, who=[1, 2])
    new, old = story(4, [KAI, LIRA], [both]), story(3, [KAI, LIRA], [copy.deepcopy(both)])
    lock = prompts.lock_text(new, new["scenes"][0])
    ok("Character 1's own items: a satchel and a pale bone wand." in lock and "Character 2's own items: a slim dark wooden wand." in lock,
       "each character's items attached to them by name")
    ok(lock.endswith(prompts.EACH_OWN), "two people with items: each keeps only their own")
    ok("Wearing a worn brown leather coat over a dark green shirt, leather gloves." in lock, "the clothes stay a «Wearing» line")
    old_lock = prompts.lock_text(old, old["scenes"][0])
    ok("Wearing a worn brown leather coat over a dark green shirt, leather gloves, a satchel, a pale bone wand." in old_lock
       and prompts.EACH_OWN not in old_lock, "formula 3: the lock word for word as before")
    alone = story(4, [KAI, LIRA], [scene(0, who=[2])])
    ok(prompts.EACH_OWN not in prompts.lock_text(alone, alone["scenes"][0]) and "Character 1" not in prompts.lock_text(alone, alone["scenes"][0]),
       "one of them in the scene: only her items, no «each keeps»")
    one = story(4, [KAI], [scene(0)])
    ok("His own items: a satchel and a pale bone wand." in prompts.lock_text(one, one["scenes"][0]), "one hero: «His own items»")
    plain = story(4, [NIKA, KAI], [scene(0, who=[1])])
    ok(prompts.lock_text(plain, plain["scenes"][0]) == prompts.lock_text({**plain, "prompt_v": 3}, plain["scenes"][0]),
       "nothing carried by the people in the scene: the lock as formula 3 has it")


def crowd() -> None:
    print("strangers in the background (formula 4, test 04)")
    market = scene(0, beats_en=["He walks toward the camera through a crowded night market."],
                   place_en="A narrow street market at night, lit by warm paper lanterns.")
    p = story(4, [KAI], [market, scene(1, "continue", beats_en=["He stops at a stall with old watches."], place_en="")])
    line = prompts.crowd_line(p, p["scenes"][0])
    ok(line.startswith("The people in the background are strangers") and "the hero" in line, f"a crowded market: {line!r}")
    ok(line in prompts.compose(p, p["scenes"][0]), "the line is in the scene's prompt")
    ok(prompts.crowd_line(p, p["scenes"][1]), "a continuation in the market: its opener's place says it")
    ok(not prompts.crowd_line({**p, "prompt_v": 3}, p["scenes"][0]) and line not in prompts.compose({**p, "prompt_v": 3}, p["scenes"][0]),
       "formula 3: no such line")
    empty = story(4, [KAI], [scene(0, place_en="A vast, empty train station platform at dawn.", beats_en=["He waits on the platform, looking at the camera."])])
    ok(not prompts.crowd_line(empty, empty["scenes"][0]), "an empty station: nothing said")
    quiet_market = story(4, [KAI], [scene(0, place_en="A deserted market square at night, the stalls closed.")])
    ok(not prompts.crowd_line(quiet_market, quiet_market["scenes"][0]), "a deserted market: nothing said")
    two = story(4, [KAI, LIRA], [scene(0, who=[1, 2], beats_en=["They walk through the bustling festival toward the camera."])])
    ok("none of them looks like Character 1 or Character 2" in prompts.crowd_line(two, two["scenes"][0]), "two heroes: both named")
    fr = frames.prompt_of({**p, "rules_v": 7}, market, ["The hero"], False, True, [KAI["outfit_en"]])
    ok("The hero is the only one with this face: the people in the background are strangers" in fr and "Only this one person" not in fr,
       "the frame: the hero is the only one with this face")
    ok("Only this one person in the picture." in frames.prompt_of({**p, "rules_v": 6}, market, ["The hero"], False, True, [KAI["outfit_en"]]),
       "the frame of an older plan: as before")


def clip_plan(shots: list[str], fixed: tuple = (), v: int = 7) -> dict:
    scenes = [{"index": i, "kind": "new", "chain": i, "start": 2.0 * i, "end": 2.0 * i + 2, "shot": sh, "voice": 1.0,
               "beats_en": ["She sings toward the camera softly."], "framing": "medium", "camera": "static",
               "place_en": "A neon street at night.", "ru": "Она поёт в камеру на ночной улице.",
               **({"shot_user": True} if i in fixed else {})} for i, sh in enumerate(shots)]
    return {"mode": "one", "cast": [dict(NIKA)], "scenes": scenes, "clip": {"lang": "en"}, "prompt_v": 4 if v >= 7 else 3,
            "rules_v": v, "style_en": "live-action, neon light.", "audio_en": "", "no_music": True, "idea": "x", "lang": "ru"}


def singer_share() -> None:
    print("a clip shows its singer (rules_v 7, tests 06 and 09p)")
    ok(ap.FACELESS <= 1 / 3, f"the autopilot's fixed inserts: {ap.FACELESS} of the scenes")
    s11 = [{"index": i, "voice": 1.0} for i in range(11)]
    picked = sorted(x["index"] for x in clip_api.faceless(s11, round(11 * ap.FACELESS)))
    ok(len(picked) == 3 and 0 not in picked and all(b - a > 1 for a, b in zip(picked, picked[1:])),
       f"11 sung scenes: 3 inserts, none first, none side by side {picked}")
    intro = [{"index": 0, "voice": 0.0}] + [{"index": i, "voice": 1.0} for i in range(1, 9)]
    ok(0 in [x["index"] for x in clip_api.faceless(intro, 3)], "an instrumental intro still becomes an insert")

    test06 = ["insert", "insert", "sing", "insert", "sing", "insert", "sing", "insert", "sing", "insert", "sing"]
    p = clip_plan(test06)
    got = [i for i, s in enumerate(p["scenes"]) if prompts.insert_problem(p, s)]
    ok(1 in got, f"test 06's scenes: the second insert in a row is sent back ({got})")
    ok(len(got) >= 6 - 11 // 3, "... and the inserts past one in three")
    ok(all(prompts.insert_problem(p, p["scenes"][i]) is None for i in range(11) if p["scenes"][i]["shot"] != "insert"), "a singing scene: no problem")
    ok(not [s for s in p["scenes"] if prompts.insert_problem(clip_plan(test06, v=6), s)], "rules_v 6: nothing sent back")
    fixed = clip_plan(["sing", "insert", "sing", "sing", "insert", "sing", "sing", "insert", "sing"], fixed=(1, 4, 7))
    ok(not [s for s in fixed["scenes"] if prompts.insert_problem(fixed, s)], "inserts fixed beforehand, one in three: fine")
    extra = clip_plan(["sing", "insert", "sing", "insert", "insert", "sing", "sing", "insert", "sing"], fixed=(1, 4, 7))
    bad = [s["index"] for s in extra["scenes"] if prompts.insert_problem(extra, s)]
    ok(bad == [3], f"the writer's own insert next to a fixed one is sent back ({bad})")
    probs = prompts.scene_problems(p, p["scenes"][1])
    ok(any(x.startswith("two inserts in a row") for x in probs) and prompts.problem_ru(probs[-1]) != probs[-1], "in scene_problems, with its Russian words")
    ok(writer.CLIP_SHARE in writer._clip_rules(p) and writer.CLIP_MOSTLY not in writer._clip_rules(p), "rules_v 7: the writer told two scenes of three")
    ok(writer.CLIP_MOSTLY in writer._clip_rules(clip_plan(test06, v=6)), "rules_v 6: the clip's rules word for word")
    ok(writer.CLIP_SHARE not in writer._clip_rules({**p, "mode": "none"}), "a clip without people: no singer to show")


def outfits() -> None:
    print("the idea's clothes over the card (rules_v 7, test 06)")
    idea = "Она идёт по ночному городу на каблуках и поёт, огни города как прожекторы Shot plan: the singing scenes are spread over at least two different places."
    ok(writer.in_idea("на каблуках", idea) and writer.in_idea("каблуки", idea), "the idea's words, inflected too")
    ok(not writer.in_idea("в красном платье", idea) and not writer.in_idea("", idea), "words the idea does not have")
    ok(not writer.in_idea("two different places", idea), "the shot plan is not the idea")
    p = {"mode": "one", "rules_v": 7, "idea": idea, "cast": [dict(NIKA)]}
    ok(writer.given_count(p, [NIKA], NIKA) == 1 and writer.given_count({**p, "rules_v": 6}, [NIKA], NIKA) == 0, "one given hero; none for an older plan")
    sch = writer.with_outfits({"type": "object", "properties": {"a": {}}, "required": ["a"]}, 1)
    ok(sch["required"] == ["a", "outfits"] and sch["properties"]["outfits"]["minItems"] == 1, "the answer's schema gets outfits")
    ok(writer.with_outfits({"properties": {"a": {}}, "required": ["a"]}, 0) == {"properties": {"a": {}}, "required": ["a"]}, "none given: the schema as it is")
    heels = "a fitted black tank top, a short black leather skirt, fingerless gloves, a thin leather choker and black high-heeled shoes"
    writer.take_outfits(p, [{"idea_words": "на каблуках", "outfit_en": heels, "outfit_ru": "чёрная майка, кожаная юбка, туфли на каблуках"}], 1)
    c = p["cast"][0]
    ok(c["outfit_en"] == heels and c["outfit_idea"] == "на каблуках" and c["outfit_card"]["en"] == NIKA["outfit_en"], "the idea's heels win, the card kept beside")
    q = {"mode": "one", "rules_v": 7, "idea": idea, "cast": [dict(NIKA)]}
    writer.take_outfits(q, [{"idea_words": "в вечернем платье", "outfit_en": "an evening gown", "outfit_ru": "вечернее платье"}], 1)
    ok(q["cast"][0]["outfit_en"] == NIKA["outfit_en"] and "outfit_idea" not in q["cast"][0], "words not in the idea: the card stays")
    writer.take_outfits(q, [{"idea_words": "", "outfit_en": "", "outfit_ru": ""}], 1)
    ok(q["cast"][0]["outfit_en"] == NIKA["outfit_en"], "the idea says nothing: the card stays")
    ok("idea decides what they wear" in writer.OUTFIT_RULE and "«на каблуках»" in writer.OUTFIT_RULE, "the writer is told the idea decides")
    # the frame: the face and hair of the picture, the clothes of the idea
    pl = {**clip_plan(["sing"]), "cast": [c]}
    fr = frames.prompt_of(pl, pl["scenes"][0], ["The heroine"], False, True, [c["outfit_en"]])
    # a singer's medium frame shows no shoes (frames.visible_outfit, GPU test 2026-12-11): the rest of the idea's clothes
    ok("exactly the same face and hair; the clothes as written below, not as in the image" in fr
       and "is wearing a fitted black tank top, a short black leather skirt, fingerless gloves, a thin leather choker." in fr,
       "the frame keeps the picture's face, not its clothes")
    fr6 = frames.prompt_of({**pl, "rules_v": 6}, pl["scenes"][0], ["The heroine"], False, True, [c["outfit_en"]])
    ok("exactly the same face, hair and clothes." in fr6, "an older plan's frame: as before")


def photo_start() -> None:
    print("«Оживить фото» (story_start, test 02)")
    A = ap.Autopilot
    base = dict(what="story_start", photo="p.jpg", idea="Она поворачивает голову к окну и делает шаг навстречу солнцу", video_model="h3", stops="never")
    ok(ap.stages_of(A(**base, seconds=10)) == ("write", "render"), f"10 s, one shot: no portrait, places or frames {ap.stages_of(A(**base, seconds=10))}")
    st30 = ap.stages_of(A(**base, seconds=30))
    ok(st30 == ("write", "places", "frames", "render"), f"30 s, two chains: the later chain's places and frames, no portrait {st30}")
    ok(ap.stages_of(A(**base, seconds=30, places=False)) == ("write", "frames", "render"), "the places switch is still the user's")
    ok("hero" in ap.stages_of(A(**{**base, "seconds": 30, "mode": "several"})), "several people, two chains: the others' portraits are drawn")
    ok("hero" not in ap.stages_of(A(**{**base, "seconds": 30, "mode": "several"}, hero=False)), "... unless the hero switch is off")
    hero = dict(base, what="story_hero")
    ok(ap.stages_of(A(**hero, seconds=10)) == ("write", "hero", "places", "frames", "render"), "story_hero: the stages as before")

    plan = {"mode": "one", "cast": [{"gender": "female", "en": "a woman", "from_photo": True}], "rules_v": 7,
            "scenes": [scene(0, start_photo="hero.jpg"), scene(1, "continue"), scene(2, beats_en=["She walks toward the camera."])]}
    ok(frames.users_start(plan, plan["scenes"][0]) and not frames.auto_draw(plan, plan["scenes"][0]) and frames.can_draw(plan, plan["scenes"][0]),
       "the user's photo: never drawn over by «Кадры», the scene's own button still may")
    ok(frames.auto_draw(plan, plan["scenes"][2]), "a later new scene: drawn")
    drawn = scene(0, start_photo="frame_ab_1.png")
    ok(not frames.users_start(plan, drawn), "a drawn frame is not the user's")
    clip = {**plan, "clip": {"photo": "nika.png"}, "cast": [dict(NIKA)]}
    ok(not frames.users_start(clip, scene(0, start_photo="nika.png")), "a clip's singer photo is drawn over as before")

    one = writer._start_note(scene(0, start_photo="hero.jpg", start_en="A woman on a beach."), {"rules_v": 7})
    ok("the first beat is already the idea's first action" in one and "never a beat that only says what the picture shows" in one,
       "rules_v 7: the idea's action leads the photo's scene")
    old = writer._start_note(scene(0, start_photo="hero.jpg", start_en="A woman on a beach."), {"rules_v": 6})
    ok(old.endswith("let the action grow out of it; place_en is that place."), "an older plan: the note word for word")
    p = {"mode": "one", "cast": [{"gender": "female", "en": "a woman"}], "prompt_v": 4, "rules_v": 7, "style_en": "x", "audio_en": "",
         "scenes": [scene(0, start_photo="hero.jpg", place_en="A wide sandy beach at golden hour.")]}
    text = prompts.compose(p, p["scenes"][0])
    ok("sandy beach" not in text and prompts.FRAME_HOLD in text, "the scene from the photo still says no place (H3 would cut to it)")


def third_person() -> None:
    print("ru in the third person (rules_v 7)")
    ok(writer.RULES_V == 13 and prompts.PROMPT_V == 4, "the versions: rules 13, formula 4")
    new = writer._system({"mode": "one", "rules_v": 7, "generic": True})
    old = writer._system({"mode": "one", "rules_v": 6, "generic": True})
    ok(new == old + writer.RU_THIRD and "third person" in writer.RU_THIRD and "never \"you\"" in writer.RU_THIRD, "the rule at the end, an older plan without it")


def singer_sings() -> None:
    print("the singer sings where the voice is, in varied framings (rules_v 8, test 04)")
    sung = [{"start": 0.1, "end": 1.9, "text": "walk it, walk it, run"}]

    def p8(shots: list[str], framings: list[str], fixed: tuple = (), v: int = 8, **kw) -> dict:
        p = clip_plan(shots, fixed, v=v)
        for s, f in zip(p["scenes"], framings):
            s.update(framing=f, sung=sung, source="llm", **kw)
        return p

    # test 04 as shot: perform / insert / sing / insert / perform / insert, all sung through
    t04 = ["perform", "insert", "sing", "insert", "perform", "insert"]
    p = p8(t04, ["wide", "close", "close", "medium", "wide", "medium"], fixed=(1, 3, 5))
    got = [s["index"] for s in p["scenes"] if prompts.sing_problem(p, s)]
    ok(got == [0, 4], f"a walking 'perform' over the voice is sent back ({got})")
    ok(not [s for s in p8(t04, ["wide"] * 6, fixed=(1, 3, 5), v=7)["scenes"] if prompts.sing_problem(p8(t04, ["wide"] * 6, v=7), s)],
       "rules_v 7: nothing sent back")
    quiet = p8(["perform", "sing"], ["wide", "close"])
    quiet["scenes"][0]["voice"] = 0.4
    ok(prompts.sing_problem(quiet, quiet["scenes"][0]) is None, "a scene sung only in part may stay 'perform'")
    nosung = p8(["perform"], ["wide"])
    nosung["scenes"][0]["sung"] = []
    ok(prompts.sing_problem(nosung, nosung["scenes"][0]) is None, "no words sung in it: 'perform' is fine")
    mine = p8(["perform"], ["wide"], fixed=(0,))
    ok(prompts.sing_problem(mine, mine["scenes"][0]) is None, "a 'perform' the user picked stays theirs")
    robot = p8(["perform"], ["wide"])
    robot["cast"] = [{"kind": "robot", "gender": "other", "age": 0, "en": "a small boxy robot on wheels", "outfit_en": ""}]
    ok(prompts.sing_problem(robot, robot["scenes"][0]) is None, "a robot 'sings' in its own way: not asked")
    probs = prompts.scene_problems(p, p["scenes"][0])
    ok(any(x.startswith("the voice sings through this scene") for x in probs)
       and any(prompts.problem_ru(x).startswith("Здесь звучит голос, а в кадре не поют") for x in probs), "in scene_problems, with its Russian words")

    # framing: the singer's scenes in a row (inserts skipped) never the same
    same = p8(["sing", "insert", "sing", "sing", "perform"], ["medium", "close", "medium", "close", "close"], fixed=(1,))
    got = [s["index"] for s in same["scenes"] if prompts.framing_problem(same, s)]
    ok(got == [2, 4], f"medium, (insert), medium and close, close are sent back ({got})")
    ok(prompts.problem_ru(prompts.framing_problem(same, same["scenes"][2])).startswith("Тот же план, что в сцене 1"), "its Russian words")
    ok(not [s for s in p8(["sing", "insert", "sing"], ["medium", "close", "medium"], fixed=(1,), v=7)["scenes"]
            if prompts.framing_problem(p8(["sing", "insert", "sing"], ["medium", "close", "medium"], fixed=(1,), v=7), s)],
       "rules_v 7: no framing check")
    cont = p8(["sing", "sing"], ["close", "close"])
    cont["scenes"][1]["kind"] = "continue"
    ok(prompts.framing_problem(cont, cont["scenes"][1]) is None, "a continuation keeps its source's framing")
    ok(prompts.other_framing(same, same["scenes"][2]) == "close" and prompts.other_framing(same, same["scenes"][4]) == "wide",
       "another framing: close for a singer after a medium, wide for a performer")

    # the writer told it per scene, and the rules
    line = writer._clip_line(p["scenes"][0], p)
    ok(line.endswith('shot "sing" (the voice is strong)'), f"the writer reads a strong voice as 'sing': {line}")
    ok(writer._clip_line(p["scenes"][1], p).endswith('its shot is fixed: "insert" (no face in it)'), "a fixed insert stays fixed")
    ok(writer._clip_line(p["scenes"][0]) == writer._clip_line(p8(t04, ["wide"] * 6, v=7)["scenes"][0], p8(t04, ["wide"] * 6, v=7)),
       "rules_v 7 and no plan: the line as before")
    rules = writer._clip_rules(p)
    ok(writer.CLIP_SING_V8 in rules and writer.CLIP_PERFORM_V8 in rules and writer.CLIP_SHARE_V8 in rules and writer.CLIP_VARIETY in rules
       and writer.CLIP_PERFORM not in rules and writer.CLIP_SHARE not in rules, "rules_v 8: walking while singing is 'sing', the framings vary")
    ok('walking while singing is "sing"' in writer.CLIP_SING_V8 and "only where nobody sings" in writer.CLIP_PERFORM_V8, "... said in so many words")
    r7 = writer._clip_rules(clip_plan(t04, v=7))
    ok(writer.CLIP_SHARE in r7 and writer.CLIP_PERFORM in r7 and writer.CLIP_VARIETY not in r7, "rules_v 7: the clip's rules word for word")
    ok(writer.CLIP_VARIETY not in writer._clip_rules({**p, "mode": "none"}), "a clip without people: no singer's framings")
    for bad_word in ("beautiful", "feminine", "pretty"):
        ok(bad_word not in (writer.CLIP_SING_V8 + writer.CLIP_PERFORM_V8 + writer.CLIP_SHARE_V8 + writer.CLIP_VARIETY).lower(), f"no «{bad_word}»")

    # what the fixing round leaves is decided in code: test 04 with the autopilot's two inserts
    t = p8(["perform", "insert", "sing", "insert", "perform", "perform"], ["wide", "close", "close", "medium", "wide", "medium"], fixed=(1, 3))
    t["scenes"][5]["beats_en"] = ["Her legs walk away from the camera toward a distant red light."]
    bad = writer.check(t)
    ok(bad == [0, 4, 5], f"three scenes sent back ({bad})")
    writer._settle_clip(t, bad)
    writer.check(t)
    shots = [s["shot"] for s in t["scenes"]]
    singers = [s["framing"] for s in t["scenes"] if s["shot"] != "insert"]
    ok(shots == ["sing", "insert", "sing", "insert", "sing", "sing"], f"every scene but the inserts sings ({shots})")
    ok(all(a != b for a, b in zip(singers, singers[1:])) and all(f in prompts.SING_FRAMINGS for f in singers),
       f"the singer's framings alternate, close or medium ({singers})")
    ok(not any(s["problems"] for s in t["scenes"]), "nothing left to fix")
    ok(t["scenes"][5]["beats_en"] == [writer.SING_BEAT["female"]], "a beat walking away from the camera gives way to her face")
    ok(t["scenes"][0]["lines"] == [{"who": 1, "text": "walk it, walk it, run", "how": "sing"}], "a scene made 'sing' gets its words")
    pr = t["scenes"][0]["prompt"]
    ok('sings the words, the lips moving with them, in English: "walk it, walk it, run"' in pr and "lips stay closed" not in pr,
       "its prompt: she sings the words, the lips moving")
    old = p8(["sing"], ["close"], v=7)
    writer.clip_shot(old, old["scenes"][0], "sing")
    writer.check(old)
    ok('The heroine sings, in English: "walk it, walk it, run"' in old["scenes"][0]["prompt"], "rules_v 7: the sung line as before")
    keep = p8(["perform", "sing"], ["wide", "close"], v=7)
    ok(writer._settle_clip(keep, [0]) is False and keep["scenes"][0]["shot"] == "perform", "rules_v 7: nothing decided in code")

    # the fixed inserts: the delivery never raises the autopilot's share
    mv = {"delivery": "clip", "look": "night_neon", "looks_v": 2, "rules_v": 8}
    ok(clip_api.insert_share(mv, ap.FACELESS) == ap.FACELESS and clip_api.insert_share({**mv, "rules_v": 7}, ap.FACELESS) == 0.5,
       "the music video's 0.5 is capped at the autopilot's share (rules_v 7: 0.5)")
    ok(clip_api.insert_share({**mv, "delivery": "concert"}, ap.FACELESS) == 0.2, "a concert's fewer inserts still count")
    a = clip_api.faceless([{"index": i, "voice": 1.0} for i in range(6)], round(6 * clip_api.insert_share(mv, ap.FACELESS)))
    ok(len(a) == 2 and 0 not in [x["index"] for x in a], f"6 sung scenes: 2 inserts {sorted(x['index'] for x in a)}")


def main() -> None:
    carried()
    crowd()
    singer_share()
    singer_sings()
    outfits()
    photo_start()
    third_person()
    print("failed:", failed)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
