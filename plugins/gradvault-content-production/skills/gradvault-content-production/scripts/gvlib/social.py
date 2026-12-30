"""The folders a person posts from: for each social page one folder, in it one
for each topic, and in that one for each post, with everything it needs.

  <visibility.social.folder>/START HERE.txt
  <…>/Instagram/Lesson 05 - How to ask for a deadline extension/
        0 - Read this first.txt
        1 - Reel - Asking isn't enough/   the clip, its cover, Text to paste.txt
        2 - Swipe post - Two dates to write down/   Slide 1.jpg …, Text to paste.txt
  <…>/YouTube/Lesson 05 - How to ask for a deadline extension/
        the full video, its picture and captions, and every text for it

One plan (visibility/social/<item>.json, schemas/social.schema.json) holds
every word, the parts to cut and what each slide shows. From it come the
upright clips (upright.py), the pictures (swipe.py, visual.py) and the texts.
Everything is made on this computer. Nothing is posted, and the finished
video is only read.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import deliverables as dl, jsonio, swipe, upright, visual
from . import visibility as vis
from . import visibility_rules as rules
from .visibility import Item, VisibilityError
from .manifest import Workspace

YOUTUBE = "youtube"                 # its folders hold the full videos, with what their visibility packs made; a plan has no posts for it
FIELDS = {"TITLE": "Title.txt", "OTHER TITLES YOU CAN USE": "Other titles.txt", "DESCRIPTION AND HASHTAGS": "Description.txt", "TAGS": "Tags.txt",
          "COMMENT TO PIN": "Comment to pin.txt", "IN YOUTUBE STUDIO": "Settings.txt"}
VIDEOS_LIST = "0 - All videos and links.txt"
# What a page can take, in the words of a plan's "use".
USES: Dict[str, Tuple[str, ...]] = {
    "linkedin": ("swipe", "slide", "video", "clip", "thumbnail", "text"),
    "facebook": ("swipe", "slide", "video", "clip", "thumbnail", "text"),
    "instagram": ("clip", "swipe", "slide", "story"),
    "tiktok": ("clip", "swipe"),
    "threads": ("text", "slide", "swipe", "clip", "thumbnail"),
    "x": ("text", "slide", "clip", "thumbnail"),
    "whatsapp": ("thumbnail", "slide", "clip", "poll", "text"),
    "community": ("poll", "slide", "thumbnail", "text"),
}
CLIP_MOST = {"x": 140, "instagram": 180, "threads": 300, "linkedin": 600, "tiktok": 600}       # seconds, from each page's own help
CLIP_LEAST, CLIP_LONG = 8, 60
VIDEO_MOST = {"linkedin": 600}
SWIPE_MOST = {"instagram": 20, "threads": 10, "linkedin": 300, "facebook": 10}
ANSWER_MOST, POLL_MOST, ANSWERS_MOST = 100, 255, 4        # WhatsApp: 100 and 255 characters; four answers fit every app
STORED = 2                                                # raise it when clips made before have to be made again
AI_WORDS = re.compile(r"\bAI\b")
NO_ALT = ("whatsapp", "tiktok", "community")             # they have no field for an alt text
BAD_NAME = re.compile(r"[\\/:*?\"<>|\n]")
GUIDE = vis.GUIDE.parent / "references" / "social-folders.md"


def _use(p: Dict[str, Any]) -> Tuple[str, int]:
    """'clip 2' -> ('clip', 2)"""
    name, _, n = p["use"].partition(" ")
    return name, int(n) if n.isdigit() else 0


def pages(cfg: Dict[str, Any]) -> Dict[str, str]:
    """The pages that get a folder, and what each folder is called."""
    return cfg["visibility"]["social"]["pages"]


def folder(ws: Workspace, cfg: Dict[str, Any]) -> Path:
    return ws.root / cfg["visibility"]["social"]["folder"]


def plan_path(ws: Workspace, it: Item) -> Path:
    return ws.layout.visibility / "social" / f"{it.slug}.json"


def made_dir(ws: Workspace, it: Item) -> Path:
    return ws.layout.reports / "social" / it.slug


def is_lesson(cfg: Dict[str, Any], plan: Dict[str, Any]) -> bool:
    """A lesson's name begins the way visibility.name says ("Lesson 05 - …").
    Every other video is an extra one."""
    start = cfg["visibility"]["name"].split("{")[0].strip().lower()
    return plan["name"].lower().startswith(start)


def texts_of(p: Dict[str, Any]) -> List[str]:
    return [p["text"]] if p.get("text") else list(p.get("thread", []))


# ---------------------------------------------------------------- the material

def _composed(ws: Workspace, it: Item) -> Optional[Dict[str, Any]]:
    """The record of the build this video came from: when each scene starts
    and what it shows."""
    rows = [d for d in (ws.load().get("deliverables") or {}).values()
            if isinstance(d, dict) and d.get("scenes") and it.lesson and d.get("lesson_id") == it.lesson[0]
            and d.get("language", "en") == it.language and abs(float(d.get("seconds") or 0) - it.seconds) < 0.25]
    return max(rows, key=lambda d: str(d.get("built") or ""), default=None)


def scenes(ws: Workspace, it: Item) -> List[Dict[str, Any]]:
    """[{id, start, seconds, layout, card}] of a lesson video built here."""
    d = _composed(ws, it)
    if not d:
        return []
    s = d.get("storyboard") or {}
    cards = {}
    if s.get("lesson_id"):
        data = jsonio.read_json(ws.layout.lessons / s["lesson_id"] / "storyboards" / f"v{s['version']}" / "storyboard.json") or {}
        cards = {x["id"]: (x.get("visual") or {}).get("card") for x in data.get("scenes", [])}
    return [{"id": x["id"], "start": float(x["start"]), "seconds": float(x["seconds"]), "layout": x.get("layout"), "card": cards.get(x["id"])} for x in d["scenes"]]


def presenters(ws: Workspace, it: Item) -> List[Dict[str, Any]]:
    """The presenter's own clip, when the build says which one it was."""
    d = _composed(ws, it)
    p = ((d or {}).get("input_files") or {}).get("render", {}).get("path")
    if p and ws.layout.abs(p).is_file():
        return [{"clip": p}]
    return [{"clip": ws.layout.rel(it.clip)}] if it.clip else []


def skeleton(ws: Workspace, cfg: Dict[str, Any], it: Item) -> Dict[str, Any]:
    """An empty plan with everything that is already known."""
    pack = jsonio.read_json(vis.pack_path(ws, it)) or {}
    pic = pack.get("picture") or {}
    clips = [{"from": s["from"], "to": s["to"], "title": s["title"], "words": ["TODO: the first words,", "*the strongest in stars*"],
              "shots": [{"to": "TODO", "big": True}, {"view": [0, 0, 0, 0]}]} for s in pack.get("shorts", [])[:3]]
    return {
        "schema_version": 1, "item": it.key, "name": it.name, "language": it.language, "link": pack.get("link", ""), "public": False, "wait": "",
        "style": pic.get("style", "dark"), "person": pic.get("person") or False, "presenter": presenters(ws, it),
        "clips": clips or [{"from": "0:00", "to": "0:20", "title": "TODO", "words": ["TODO"], "shots": [{"big": True}]}],
        "swipe": {"title": "TODO", "words": ["TODO"], "line": "TODO", "slides": [{"head": "TODO", "text": "TODO"} for _ in range(4)],
                  "end": {"words": ["TODO"], "ask": "TODO"}},
        "question": {"text": "TODO", "answers": ["TODO", "TODO"]},
        "pages": {n: [{"use": USES[n][0] + (" 1" if USES[n][0] in ("clip", "slide") else ""), "title": "TODO", "text": "TODO"}] for n in pages(cfg) if n != YOUTUBE}}


# ---------------------------------------------------------------- the checks

def _limits(cfg: Dict[str, Any], plan: Dict[str, Any]) -> Tuple[set, List[str]]:
    v = cfg["visibility"]
    exact = {u for u in (*v["playlists"].values(), plan.get("link"), *plan.get("links", [])) if u}
    return exact, [u.rstrip("/") for u in (v["website"], v["channel"]) if u]


def _files(plan: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """{where: path} of every file a plan names."""
    def shown(thing: Optional[Dict[str, Any]]) -> Optional[str]:
        return (thing or {}).get("picture")

    own, sw = plan.get("thumbnail") or {}, plan["swipe"]
    return {"thumbnail": own if isinstance(own, str) else shown(own.get("object")), **vis.drawn_from({"person": plan.get("person")}),
            **{f"presenter {i}": p["clip"] for i, p in enumerate(plan.get("presenter", []), 1)},
            **{f"clip {i}, cover": shown((c.get("cover") or {}).get("object")) for i, c in enumerate(plan["clips"], 1)},
            "swipe, slide 1": shown(sw.get("object")), **{f"swipe, slide {i}": shown(s.get("object")) for i, s in enumerate(sw["slides"], 2)}}


def check(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item) -> Tuple[List[str], List[str]]:
    """(errors, warnings) for a plan. The pictures themselves are checked
    while they are drawn."""
    from .schemas import problems
    from .textscan import shingles, similarity

    out = rules._Out()
    out.errors += [e.replace("'TODO' is too short", "still to be written") for e in problems("social", plan)]
    if out.errors:
        return out.errors, out.warnings
    facts = vis.facts(ws, cfg, it)
    exact, starts = _limits(cfg, plan)
    said: List[str] = []

    def text(where: str, t: str, count: bool = True) -> None:
        if count:
            said.append(t)
        rules._text(out, where, swipe.plain(t), cfg, exact, starts)

    def name(where: str, t: str) -> None:
        text(where, t)
        out.no(not BAD_NAME.search(t) and t.strip(". ") == t, f"{where}: \"{t}\" becomes a file name; leave out \\ / : * ? \" < > | and a dot at the end")

    out.no(it.kind == "video", f"{it.name} is a {it.kind}; folders for the social pages are made for a wide video")
    out.no(plan["language"] == facts.language, f"language: the item is in {facts.language}, not {plan['language']}")
    name("name", plan["name"])
    if plan.get("wait"):
        text("wait", plan["wait"])
    out.errors += vis.not_there(ws, _files(plan))
    _clips(out, plan, facts, text, name)
    if isinstance(plan.get("thumbnail"), dict):
        for t in [" ".join(plan["thumbnail"]["words"]), *swipe_words(plan["thumbnail"].get("object"))]:
            text("thumbnail", t)
    sw = plan["swipe"]
    name("swipe, title", sw["title"])
    for t in [" ".join(sw["words"]), sw.get("line", ""), *swipe.words_of(sw.get("object"))]:
        text("swipe, slide 1", t) if t else None
    for i, s in enumerate(sw["slides"], 2):
        for t in [s["head"], s.get("text", ""), *swipe.words_of(s.get("object"))]:
            text(f"swipe, slide {i}", t) if t else None
        out.no(s.get("object") or s.get("text"), f"swipe, slide {i}: a heading alone says too little; add a text or an object")
        at = (s.get("object") or {}).get("still")
        out.no(at is None or at < facts.seconds, f"swipe, slide {i}: the video has no second {at}")
    for t in [" ".join(sw["end"]["words"]), sw["end"].get("ask", "")]:
        text("swipe, last slide", t) if t else None
    q = plan.get("question")
    if q:
        text("question", q["text"])
        out.no(len(q["text"]) <= POLL_MOST, f"question: {len(q['text'])} characters, {POLL_MOST} at most")
        for a in q.get("answers", []):
            text("question, answer", a, False)          # "3 to 5" is an answer to choose, no claim
            out.no(len(a) <= ANSWER_MOST, f"question: the answer \"{a[:30]}…\" has {len(a)} characters, {ANSWER_MOST} at most")
        out.no(len({a.lower() for a in q.get("answers", [])}) == len(q.get("answers", [])), "question: an answer comes twice")
        if q.get("right") is not None:
            out.no(1 <= q["right"] <= len(q.get("answers", [])), "question: \"right\" is the number of the right answer, counted from 1")
            out.no(q.get("why"), "question: a quiz needs \"why\", for people who chose another answer")
        if q.get("why"):
            text("question, why", q["why"])
    _pages(out, plan, cfg, facts, text, name)
    rows = [(n, "\n".join(texts_of(p))) for n, ps in plan["pages"].items() if n in rules.NETWORKS for p in ps]
    for i, (a, x) in enumerate(rows):
        for b, y in rows[i + 1:]:
            if min(len(rules.words(x)), len(rules.words(y))) >= 12 and similarity(shingles(x, 4), shingles(y, 4))[1] >= 0.7:
                out.errors.append(f"{rules.NETWORKS[a].label} and {rules.NETWORKS[b].label} say the same words (\"{x[:40]}…\"); write each post for its page")
    count = re.compile(r"(?m)^\d{1,2}\.\s")            # "2. " at the beginning of a line counts, it claims nothing
    odd = sorted({n for t in said for n in rules.numbers(rules._bare(count.sub("", swipe.plain(t))))} - rules.numbers(facts.said) - set(map(float, plan.get("numbers", []))))
    if odd and facts.said:
        out.warnings.append(f"numbers that are not said in it: {', '.join(f'{n:g}' for n in odd[:12])}. Count again, or take them out")
    return list(dict.fromkeys(out.errors)), list(dict.fromkeys(out.warnings))


def _clips(out: Any, plan: Dict[str, Any], facts: rules.Facts, text: Callable[[str, str], None], name: Callable[[str, str], None]) -> None:
    for i, c in enumerate(plan["clips"], 1):
        where = f"clip {i}"
        name(f"{where}, title", c["title"])
        text(f"{where}, first words", " ".join(c["words"]))
        out.look(len(rules.words(" ".join(c["words"]))) <= 7, f"{where}: its first words are {len(rules.words(' '.join(c['words'])))}; two to six can be read at once")
        for t in swipe_words((c.get("cover") or {}).get("object")):
            text(f"{where}, cover", t)
        try:
            a, z = rules.at(c["from"]), rules.at(c["to"])
            ends = [rules.at(s["to"]) if s.get("to") else z for s in c["shots"]]
        except ValueError as e:
            out.errors.append(f"{where}: {e}")
            continue
        out.no(a < z <= facts.seconds + 0.5, f"{where}: from {c['from']} to {c['to']} is not a part of a video of {rules.clock(facts.seconds)}")
        out.no(z - a >= CLIP_LEAST, f"{where}: {round(z - a, 1):g} seconds are too few to say something; {CLIP_LEAST} is the least")
        out.look(z - a <= CLIP_LONG, f"{where}: {z - a:.0f} seconds; one idea in {CLIP_LONG} or less keeps people to the end")
        for t, end in ((a, False), (z, True)):
            wrong = rules._cut(facts.cues, t, end)
            out.no(wrong is None, f"{where}: {wrong}")
        out.no(ends[-1] == z and all(x < y for x, y in zip([a, *ends], ends)), f"{where}: the shots end at {', '.join(s.get('to', '?') for s in c['shots'])}; "
               f"each \"to\" comes after the one before, and the last shot has none (it runs to {c['to']})")
        for j, s in enumerate(c["shots"], 1):
            what = [k for k in ("big", "view", "card") if s.get(k)]
            out.no(len(what) == 1, f"{where}, shot {j}: choose one of big, view and card")
            if s.get("view"):
                x0, y0, x1, y1 = s["view"]
                out.no(x1 - x0 >= 200 and y1 - y0 >= 100, f"{where}, shot {j}: the view {s['view']} is no part of a picture (left, top, right, bottom)")
            begins, still = [a, *ends][j - 1] + float(s.get("hold", 0)), rules.at(s["stay"]) if s.get("stay") else None
            out.no(still is None or (s.get("view") and begins < still < ends[j - 1]), f"{where}, shot {j}: \"stay\" is a moment of a view, after its first picture and before its end")
            out.no(begins < ends[j - 1], f"{where}, shot {j}: \"hold\" is longer than the shot")


def swipe_words(o: Optional[Dict[str, Any]]) -> List[str]:
    """The words on a cover's object: it takes the thumbnail's objects."""
    if not o:
        return []
    out = [o[k] for k in ("title", "search", "stamp") if o.get(k)] + [x for k in ("struck", "note") for x in o.get(k, [])]
    return out + [x for r in o.get("list", []) for x in r[1:] if x]


def _pages(out: Any, plan: Dict[str, Any], cfg: Dict[str, Any], facts: rules.Facts, text: Callable[[str, str], None], name: Callable[[str, str], None]) -> None:
    on, own = pages(cfg), rules.brand_hashtag(cfg)
    for n in on:
        out.no(n == YOUTUBE or plan["pages"].get(n), f"pages: nothing for {rules.NETWORKS[n].label if n in rules.NETWORKS else n}")
    for n, ps in plan["pages"].items():
        if n == YOUTUBE:
            out.errors.append("pages: YouTube needs no posts here; its folder is made from the full video and its visibility pack")
            continue
        if n not in USES or n not in on:
            out.errors.append(f"pages: {n!r} is not in visibility.social.pages")
            continue
        net, titles = rules.NETWORKS[n], [p["title"].lower() for p in ps]
        out.no(len(set(titles)) == len(titles), f"{net.label}: two posts have the same title")
        for i, p in enumerate(ps, 1):
            where = f"{net.label} {i}"
            kind, k = _use(p)
            name(f"{where}, title", p["title"])
            if kind not in USES[n]:
                out.errors.append(f"{where}: {p['use']!r} does not go there; use one of {', '.join(USES[n])}")
                continue
            out.no(kind != "clip" or 1 <= k <= len(plan["clips"]), f"{where}: there is no {p['use']}")
            out.no(kind != "slide" or 1 <= k <= len(plan["swipe"]["slides"]) + 2, f"{where}: there is no {p['use']}")
            if kind == "clip" and 1 <= k <= len(plan["clips"]) and n in CLIP_MOST:
                try:
                    secs = rules.at(plan["clips"][k - 1]["to"]) - rules.at(plan["clips"][k - 1]["from"])
                    out.no(secs <= CLIP_MOST[n], f"{where}: {secs:.0f} seconds; {net.label} takes {CLIP_MOST[n]}")
                except ValueError:
                    pass
            if kind == "video" and n in VIDEO_MOST:
                out.no(facts.seconds <= VIDEO_MOST[n], f"{where}: {facts.seconds:.0f} seconds; {net.label} takes {VIDEO_MOST[n]}")
            if kind == "swipe":
                out.no(len(plan["swipe"]["slides"]) + 2 <= SWIPE_MOST.get(n, 35), f"{where}: {net.label} takes {SWIPE_MOST.get(n, 35)} pictures")
            if kind in ("poll", "story"):
                out.no(plan.get("question"), f"{where}: a {kind} needs the plan's \"question\"")
                out.no(kind != "poll" or len((plan.get("question") or {}).get("answers", [])) >= 2, f"{where}: a poll needs two answers or more")
            ts = texts_of(p)
            out.no(ts or kind == "story", f"{where}: it needs a \"text\"")
            out.no(not p.get("thread") or net.thread or n == "threads", f"{where}: {net.label} has no threads; write one text")
            for j, t in enumerate(ts, 1):
                spot = where + (f", post {j}" if len(ts) > 1 else "")
                text(spot, t)
                size = rules.weight(n, rules.linked(t, {"kind": "video", **plan}, count=True))
                out.no(size <= net.limit, f"{spot}: {size} characters, {net.limit} at most")
                found = rules.HASHTAG.findall(t)
                rules._tag_words(out, spot, found, net.hashtags)
                out.look(not found or found[-1].lower() == own.lower() or net.hashtags < 3, f"{spot}: {own} comes last")
                first = re.split(r"\n|(?<=[.?!])\s", t.strip(), maxsplit=1)[0]
                out.look(len(first) <= net.shown, f"{spot}: the first sentence has {len(first)} characters; people see about {net.shown} before \"more\"")
                out.no(not rules.GREETING.search(t), f"{spot}: it starts with a greeting; start with the problem or the result")
                out.no(net.links or not (rules.URL.search(t) or rules.LINK in t), f"{spot}: an address can't be tapped there; say where the link is")
            if kind in ("clip", "video") and facts.avatar is not False:
                out.no(any(AI_WORDS.search(t) for t in ts), f"{where}: say that the presenter is an AI avatar")


# ---------------------------------------------------------------- making the pictures and clips

def _clip(ws: Workspace, plan: Dict[str, Any], it: Item, c: Dict[str, Any]) -> upright.Clip:
    a, z = rules.at(c["from"]), rules.at(c["to"])
    shots, start = [], a
    for s in c["shots"]:
        end = rules.at(s["to"]) if s.get("to") else z
        card = s.get("card")
        if isinstance(card, str):                       # a scene's own card, by the scene's id
            card = next((x["card"] for x in scenes(ws, it) if x["id"] == card), None)
            if not card:
                raise VisibilityError(f"scene {s['card']} has no card")
        shots.append(upright.Shot(start, end, big=bool(s.get("big")), view=tuple(s["view"]) if s.get("view") else None, card=card, hold=float(s.get("hold", 0)),
                                  stay=rules.at(s["stay"]) if s.get("stay") else None,
                                  label=s.get("label", "")))
        start = end
    who = [upright.Presenter(vis.named(ws, p["clip"]), float(p.get("start", 0)), float(p.get("end", 1e9)), float(p.get("shift", 0))) for p in plan.get("presenter", [])]
    return upright.Clip(it.files[0], a, z, c["words"], shots, vis._cues(it.captions), who, plan.get("style", "dark"))


def _look_of(cfg: Dict[str, Any]) -> Dict[str, Any]:
    return {"brand": cfg["brand"], "highlight": cfg["visibility"]["highlight"], "site": cfg["visibility"]["website"], "mark": cfg["watermark"]}


def make_clips(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item, need: Iterable[int], out: Path) -> Dict[int, Dict[str, Any]]:
    """The clips with these numbers. One that was made from the same words,
    times and colours is used again."""
    out.mkdir(parents=True, exist_ok=True)
    book = out / "clips.json"
    known = jsonio.read_json(book) or {}
    st = it.files[0].stat()
    keys = {n: jsonio.sha256_json([STORED, plan["clips"][n - 1] | {"cover": None, "title": None}, plan.get("style"), plan.get("presenter"), _look_of(cfg), st.st_size, it.version or it.basis])
            for n in need}
    todo = [n for n, key in keys.items() if (known.get(str(n)) or {}).get("key") != key or not (out / f"clip {n}.mp4").is_file()]

    def one(n: int) -> Dict[str, Any]:
        with tempfile.TemporaryDirectory(prefix="gv-clip-") as tmp:
            r = upright.make(_clip(ws, plan, it, plan["clips"][n - 1]), cfg, out / f"clip {n}.mp4", Path(tmp))
        upright.sheet(out / f"clip {n}.mp4", out / f"clip {n}.jpg")
        return {"key": keys[n], "seconds": r["seconds"], "bytes": r["bytes"]}

    with ThreadPoolExecutor(2) as pool:
        for n, r in zip(todo, pool.map(one, todo)):
            known[str(n)] = r
    jsonio.write_json(book, {k: v for k, v in known.items() if int(k) <= len(plan["clips"])})
    return {n: known[str(n)] for n in need}


def make_pictures(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item, need: Dict[str, Any], out: Path) -> Dict[str, Any]:
    """{"slide": [...], "tall": [...], "question": file, "cover": {n: file}, "notes": [...]}"""
    sw = full_swipe(cfg, plan)
    stills: Dict[str, Path] = {}
    notes: List[str] = []
    done: Dict[str, Any] = {"cover": {}, "notes": notes}
    look = visual._look(cfg, plan.get("style", "dark"))
    with tempfile.TemporaryDirectory(prefix="gv-swipe-") as tmp:
        t = Path(tmp)
        for o in [sw.get("object"), *(s.get("object") for s in sw["slides"])]:
            if o and o.get("still") is not None:
                key = swipe.still_key(o)
                stills.setdefault(key, visual.still(it.files[0], float(o["still"]), t / f"still-{key}.png"))
        for kind in ("slide", "tall"):
            if need.get(kind):
                shutil.rmtree(out / kind, ignore_errors=True)
                done[kind] = swipe.draw(sw, cfg, out / kind, kind, stills, ws.root)
        if need.get("question"):
            outer, _ = swipe.tones(cfg, plan.get("style", "dark"))
            q = plan["question"]
            label = q.get("label") or ("Quiz" if q.get("right") is not None else "Question")
            page = swipe.PAGES["question"]
            done["question"] = visual._jpg(swipe.question({**q, "label": label}, outer, cfg, sw["end"]["more"][:2]), (page.w, page.h), out / "question.jpg")
        own = plan.get("thumbnail") if need.get("thumbnail") and isinstance(plan.get("thumbnail"), dict) else None
        person = plan.get("person") or None
        who = visual._presenter(person, it, ws.root, t, notes) if person and (need.get("cover") or own) else None
        if own:                                         # the video has no thumbnail beside it, and may get none
            done["thumbnail"] = visual._jpg(visual.wide(own, look, who, ws.root, notes), visual.SIZES["thumbnail"], out / "thumbnail.jpg")
        if need.get("cover"):
            for n in need["cover"]:
                c = plan["clips"][n - 1]
                p = {"words": (c.get("cover") or {}).get("words") or c["words"], "object": (c.get("cover") or {}).get("object"), "style": plan.get("style", "dark")}
                im = visual.tall("cover", p, look, who, ws.root, "", notes)
                visual.header(im, cfg, .072 * visual.SIZES["cover"][0], 184, visual.mix(look["plain"], look["ground"], .22))
                done["cover"][n] = visual._jpg(im, visual.SIZES["cover"], out / f"cover {n}.jpg")
    return done


def full_swipe(cfg: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """The plan's swipe post with what every one has at its end: where the
    whole lesson is."""
    sw = {**plan["swipe"], "style": plan.get("style", "dark")}
    if "more" not in sw["end"]:
        title, channel = re.sub(r"^.*? - ", "", plan["name"], count=1), cfg["visibility"]["channel"].rstrip("/").rsplit("/", 1)[-1]
        what = "The full lesson" if is_lesson(cfg, plan) else "The full video"
        sw["end"] = {**sw["end"], "more": [what, title, *([f"YouTube: {channel}"] if channel else [])]}
    return sw


# ---------------------------------------------------------------- the texts beside them

LABEL_POST = {
    "instagram": "Switch on the label for AI content before you share it: the presenter is an AI avatar.",
    "threads": "Switch on the label for AI content before you post it: the presenter is an AI avatar.",
    "facebook": "Switch on the label for AI content before you post it: the presenter is an AI avatar.",
    "tiktok": "Before you post: More options > AI-generated content > on. The presenter is an AI avatar.",
}
LABEL_TEXT = "The text already says that the presenter is an AI avatar. Keep that sentence."
LABEL_MORE = {                                           # where the page's own switch is only known from others, or still new
    "x": "If you see a flag below the text, switch on \"Made with AI\" there, too.",
    "whatsapp": "If WhatsApp offers \"Add AI content label\" when you hold the post, choose it, too. It can't be taken off again.",
}
SEEN, HEARD = "the presenter is an AI avatar", "the voice is made with AI"         # a clip that shows only the app has no presenter
KIND = {"clip": "Clip", "swipe": "Swipe post", "slide": "Picture post", "video": "Full video", "thumbnail": "New video", "story": "Story", "poll": "Poll", "text": "Post"}


def kind_name(cfg: Dict[str, Any], plan: Dict[str, Any], page: str, p: Dict[str, Any]) -> str:
    kind, _ = _use(p)
    if kind == "clip" and page == "instagram":
        return "Reel"
    if kind == "poll" and (plan.get("question") or {}).get("right") is not None:
        return "Quiz"
    if kind == "text" and p.get("thread"):
        return "Thread"
    if kind == "thumbnail" and is_lesson(cfg, plan):
        return "New lesson"
    return KIND[kind]


def _seen(plan: Dict[str, Any], c: Dict[str, Any]) -> bool:
    """Whether the presenter can be seen in this clip."""
    start = rules.at(c["from"])
    for s in c["shots"]:
        end = rules.at(s.get("to") or c["to"])
        if s.get("big") or any(p.get("start", 0) - 0.05 <= start and end <= p.get("end", 1e9) + 0.05 for p in plan.get("presenter", [])):
            return True
        start = end
    return False


def _label(page: str) -> str:
    return " ".join(filter(None, (LABEL_POST.get(page, LABEL_TEXT), LABEL_MORE.get(page))))


def _steps(plan: Dict[str, Any], page: str, p: Dict[str, Any], files: Sequence[str]) -> List[str]:
    """What to do with one post, in the order it is done."""
    kind, k = _use(p)
    q = plan.get("question") or {}
    out: List[str] = []
    label = ""
    if kind == "clip":
        out.append(f"Upload: {files[0]}")
        if page == "instagram":
            out.append("Cover: Cover.jpg")
        elif page == "tiktok":
            out.append("Cover: Cover.jpg. If the app only offers pictures from the clip, take the first one.")
        label = _label(page)
        if not _seen(plan, plan["clips"][k - 1]):
            label = label.replace(SEEN, HEARD).replace("T" + SEEN[1:], "T" + HEARD[1:])
    elif kind == "swipe" and page == "linkedin":
        out += [f"Add a document: {files[0]}", f"Document title: {p['title']}"]
    elif kind == "swipe":
        out.append(f"Upload the {sum(f.startswith('Slide ') for f in files)} pictures in this order: Slide 1, Slide 2, and so on.")
    elif kind == "slide":
        out.append("Upload: Picture.jpg")
    elif kind == "thumbnail":
        out.append("Send the picture with the text below it: Picture.jpg")
    elif kind == "video":
        out += [f"Upload: {files[0]}", "Captions are in the picture already. Captions.srt is there if the page asks for a file.", "Picture for the video: Thumbnail.jpg"]
        label = _label(page)
    elif kind == "story":
        out.append("Upload: Question.jpg")
        what = "quiz" if q.get("right") is not None else "poll" if q.get("answers") else "question"
        out.append(f"Put the {what} sticker into the free space in the middle. Its words are in Words for the sticker.txt.")
        if plan.get("link"):
            out.append(f"Add a link sticker too: {plan['link']}")
    elif kind == "poll":
        out.append("Make a poll in the app. The question and the answers are in Poll.txt.")
        out.append("Switch off \"Allow multiple answers\"." if not q.get("many") else "Leave \"Allow multiple answers\" on.")
        if q.get("right") is not None:
            out.append(f"The right answer is number {q['right']}.")
        out.append("A day later, send Message for the next day.txt.")
    if kind not in ("story", "poll"):
        out.append("Text: Text to paste.txt" if not p.get("thread") else
                   f"Texts: {len(p['thread'])} posts in Thread to paste.txt. Post the first one, then each of the others as a reply to the one before.")
    if label:
        out.append(label)
    alt = next((f for f in files if f.startswith("Alt text")), None)
    if alt:
        out.append(f"Alt text (what a picture shows, for people who can't see it): {alt}")
    if p.get("note"):
        out.append(p["note"])
    return out


def read_first(cfg: Dict[str, Any], plan: Dict[str, Any], page: str, rows: Sequence[Tuple[str, Dict[str, Any], Sequence[str]]]) -> str:
    """The page's own list for this topic."""
    head = [plan["name"].upper(), f"For: {pages(cfg)[page]}", ""]
    if plan.get("wait"):
        head += ["WAIT", plan["wait"], ""]
    link = plan.get("link")
    todo = []
    if link:
        todo.append(f"The full video is public already: {link}" if plan.get("public") else f"First make the full video public on YouTube: {link}")
    if page in ("instagram", "tiktok"):
        todo.append("A link can't be tapped in a post here. People find the full video through the link in your bio.")
    todo.append("Post in the order of the numbers. One post every second day is enough.")
    out = [*head, "BEFORE YOU START", *(f"- {x}" for x in todo)]
    for name, p, files in rows:
        out += ["", "", name.upper(), *(f"- {x}" for x in _steps(plan, page, p, files))]
    return "\n".join(out) + "\n"


def post_name(cfg: Dict[str, Any], plan: Dict[str, Any], page: str, i: int, p: Dict[str, Any]) -> str:
    kind, title = kind_name(cfg, plan, page, p), p["title"]
    if title.lower().startswith(kind.lower() + " - "):              # "Quiz - Is it official" is a quiz already
        title = title[len(kind) + 3:]
    return f"{i} - {kind}" + ("" if title.lower() == kind.lower() else f" - {title}")


def topic_name(plan: Dict[str, Any]) -> str:
    return plan["name"] + (" (post later)" if plan.get("wait") else "")


def tree(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item, made: Dict[str, Any], clips: Path) -> Dict[str, Any]:
    """{path inside the social folder: a file to copy, or a text to write}"""
    out: Dict[str, Any] = {}
    sw = full_swipe(cfg, plan)
    alts = swipe.alts(sw)
    link = {"kind": "video", **plan}
    q = plan.get("question") or {}
    for page, ps in plan["pages"].items():
        base = f"{pages(cfg)[page]}/{topic_name(plan)}"
        rows = []
        for i, p in enumerate(ps, 1):
            kind, k = _use(p)
            d, mine = f"{base}/{post_name(cfg, plan, page, i, p)}", {}
            if kind == "clip":
                mine[f"{plan['clips'][k - 1]['title']}.mp4"] = clips / f"clip {k}.mp4"
                if page in ("instagram", "tiktok"):
                    mine["Cover.jpg"] = made["cover"][k]
            elif kind == "swipe":
                if page == "linkedin":
                    mine[f"{p['title']}.pdf"] = made["pdf"]
                else:
                    pics = made["tall" if page == "tiktok" else "slide"]
                    mine.update({f"Slide {j}.jpg": f for j, f in enumerate(pics, 1)})
                    if page not in NO_ALT:
                        mine["Alt texts.txt"] = "\n\n".join(f"Slide {j}\n{a}" for j, a in enumerate(alts, 1)) + "\n"
            elif kind == "slide":
                mine["Picture.jpg"] = made["slide"][k - 1]
                if page not in NO_ALT:
                    mine["Alt text.txt"] = alts[k - 1] + "\n"
            elif kind == "thumbnail":
                mine["Picture.jpg"] = made.get("thumbnail") or _thumbnail(ws, cfg, plan, it)
                if p.get("alt") and page not in NO_ALT:
                    mine["Alt text.txt"] = p["alt"] + "\n"
            elif kind == "video":
                mine.update(_full_video(ws, cfg, plan, it, made))
            elif kind == "story":
                mine["Question.jpg"] = made["question"]
                mine["Words for the sticker.txt"] = _sticker(q)
            elif kind == "poll":
                mine["Poll.txt"] = _sticker(q)
                mine["Message for the next day.txt"] = rules.linked(p["text"], link) + "\n"
            if kind not in ("story", "poll"):
                if p.get("thread"):
                    n = len(p["thread"])
                    mine["Thread to paste.txt"] = "\n\n\n".join(f"----- {j} of {n} -----\n\n{rules.linked(t, link)}" for j, t in enumerate(p["thread"], 1)) + "\n"
                else:
                    mine["Text to paste.txt"] = rules.linked(p["text"], link) + "\n"
            out.update({f"{d}/{f}": v for f, v in mine.items()})
            rows.append((post_name(cfg, plan, page, i, p), p, list(mine)))
        out[f"{base}/0 - Read this first.txt"] = read_first(cfg, plan, page, rows)
    if YOUTUBE in pages(cfg):
        base = f"{pages(cfg)[YOUTUBE]}/{topic_name(plan)}"
        out.update({f"{base}/{f}": v for f, v in youtube(ws, cfg, plan, it, made).items()})
    return out


def _full_video(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item, made: Dict[str, Any]) -> Dict[str, Path]:
    """The wide video under its clear name, its captions and its picture."""
    out = {f"{plan['name']}{it.files[0].suffix.lower()}": it.files[0], "Thumbnail.jpg": made.get("thumbnail") or _thumbnail(ws, cfg, plan, it)}
    return {**out, "Captions.srt": it.captions} if it.captions else out


# ---------------------------------------------------------------- YouTube

def youtube(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item, made: Dict[str, Any]) -> Dict[str, Any]:
    """{file name: a file to copy, or a text to write} for the full video:
    one file for each field in YouTube Studio."""
    src = _beside(ws, cfg, it, vis.TEXTS["video"])
    parts = rules.youtube_parts(src.read_text(encoding="utf-8-sig")) if src else {}
    if not (parts.get("TITLE") and parts.get("DESCRIPTION AND HASHTAGS")):
        raise VisibilityError(f"YouTube: {f'{src.name} has no TITLE or no DESCRIPTION AND HASHTAGS' if src else f'there are no texts for {it.name}'}; "
                              "build its visibility pack first")
    if parts.get("IN YOUTUBE STUDIO"):
        rows = re.sub(r"(?m)^Subtitles: .*$", "Subtitles: Captions.srt", parts["IN YOUTUBE STUDIO"]).splitlines()
        for row in (rules.KIDS, rules.MADE_WITH_AI if "AI avatar" in parts["DESCRIPTION AND HASHTAGS"] else ""):    # packs from before had no such lines
            rows += [row] if row and not any(r.startswith(row.split(":")[0]) for r in rows) else []
        parts["IN YOUTUBE STUDIO"] = "\n".join(rows)
    out: Dict[str, Any] = {**_full_video(ws, cfg, plan, it, made), **{f: parts[h] + "\n" for h, f in FIELDS.items() if parts.get(h)}}
    return {"0 - Read this first.txt": youtube_first(cfg, plan, list(out), parts.get("OPEN POINTS FOR YOU", "")), **out}


def studio(link: str) -> str:
    """Where a video is changed in YouTube Studio."""
    m = re.search(r"(?:youtu\.be/|/shorts/|[?&]v=)([\w-]{11})(?![\w-])", link or "")
    return f"https://studio.youtube.com/video/{m.group(1)}/edit" if m else ""


def youtube_first(cfg: Dict[str, Any], plan: Dict[str, Any], files: Sequence[str], points: str = "") -> str:
    """Where the full video stands, and what is left to do."""
    link, video = plan.get("link", ""), next(f for f in files if Path(f).suffix.lower() in vis.VIDEOS)
    out = [plan["name"].upper(), f"For: {pages(cfg)[YOUTUBE]}", ""]
    if plan.get("wait"):
        out += ["WAIT", plan["wait"], ""]
    if points:
        out += ["OPEN POINTS FOR YOU", points, ""]
    pin = ["When it is public, write the comment in Comment to pin.txt below the video, and pin it."] if "Comment to pin.txt" in files else []
    if not link:
        steps = [f"Upload: {video}", "Title: Title.txt" + (". There are more to choose from in Other titles.txt." if "Other titles.txt" in files else ""),
                 "Description, with the hashtags at its end: Description.txt", "Picture for the video (thumbnail): Thumbnail.jpg",
                 *(["Tags: Tags.txt"] if "Tags.txt" in files else []), *(["Everything else you choose: Settings.txt"] if "Settings.txt" in files else []), *pin]
        return "\n".join([*out, "IT ISN'T ON YOUTUBE YET", *(f"- {x}" for x in steps)]) + "\n"
    if plan.get("public"):
        out += ["IT IS PUBLIC ON YOUTUBE", f"- Watch it: {link}", "- Don't upload it again. There is nothing left to do here."]
    else:
        change = studio(link)
        out += ["IT IS ON YOUTUBE ALREADY, BUT NOT PUBLIC", "- Don't upload it again.", f"- Watch it: {link} (a private video opens only when you are signed in)",
                *([f"- Change it: {change}"] if change else []), "", f"TO MAKE IT PUBLIC{', LATER' if plan.get('wait') else ''}",
                f"- Open {'the second address' if change else 'it in YouTube Studio'}{', and choose what Settings.txt says' if 'Settings.txt' in files else ''}.",
                "- Visibility: Public.", *(f"- {x}" for x in pin)]
    out += ["", "YOUR COPY", "- The other files are the full video, its captions, its picture and its texts.",
            "- What you changed on YouTube yourself is not changed here."]
    if isinstance(plan.get("thumbnail"), dict):
        out.append("- Thumbnail.jpg was drawn for your other pages. YouTube may show another picture.")
    gone = [f for f in FIELDS.values() if f not in files]
    if gone:
        out.append(f"- Not here, because nobody wrote them for this video: {', '.join(gone)}.")
    return "\n".join(out) + "\n"


def _beside(ws: Workspace, cfg: Dict[str, Any], it: Item, what: str) -> Optional[Path]:
    """A file of its visibility pack, by the end of its name ("thumbnail.jpg").
    The pack of a video that was built here lies beside its finished copy."""
    rows = [ws.layout.abs(f) for f in it.record.get("files", {}) if f.endswith(f" - {what}")]
    rows.append(it.files[0].parent / f"{vis.head(it, it.name, cfg['languages']['default'])} - {what}")
    return next((p for p in rows if p.is_file()), None)


def _sticker(q: Dict[str, Any]) -> str:
    out = [q["text"], "", *q.get("answers", [])]
    if q.get("right") is not None:
        out += ["", f"(The right answer: {q['answers'][q['right'] - 1]})"]
    return "\n".join(out).rstrip() + "\n"


def _thumbnail(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item) -> Path:
    if plan.get("thumbnail"):
        p = vis.named(ws, plan["thumbnail"])
        if not p.is_file():
            raise VisibilityError(f"thumbnail: {plan['thumbnail']} is not there")
        return p
    p = _beside(ws, cfg, it, "thumbnail.jpg")
    if p:
        return p
    raise VisibilityError(f"there is no thumbnail of {it.name}; build its visibility pack first, name a picture in \"thumbnail\", or give its words there")


# ---------------------------------------------------------------- building

def clone(src: Path, to: Path) -> None:
    """A copy that takes no room on a disk that can share it."""
    part = to.with_name(f".{to.name}.tmp")
    if part.exists():
        part.unlink()
    r = subprocess.run(["cp", "-c", str(src), str(part)], capture_output=True) if os.uname().sysname == "Darwin" else None
    if r is None or r.returncode != 0:
        shutil.copyfile(src, part)
    os.chmod(part, 0o644)
    part.replace(to)


def _needs(plan: Dict[str, Any], on: Iterable[str] = ()) -> Dict[str, Any]:
    use = [(n, *_use(p)) for n, ps in plan["pages"].items() for p in ps]
    return {"clips": sorted({k for _, kind, k in use if kind == "clip"}), "slide": any(kind == "slide" or kind == "swipe" and n != "tiktok" for n, kind, _ in use),
            "tall": any(kind == "swipe" and n == "tiktok" for n, kind, _ in use), "question": any(kind == "story" for _, kind, _ in use),
            "pdf": any(kind == "swipe" and n == "linkedin" for n, kind, _ in use),
            "cover": sorted({k for n, kind, k in use if kind == "clip" and n in ("instagram", "tiktok")}),
            "thumbnail": YOUTUBE in on or any(kind in ("thumbnail", "video") for _, kind, _ in use)}


def build(ws: Workspace, cfg: Dict[str, Any], plan: Dict[str, Any], it: Item, *, force: bool = False, pictures_only: bool = False) -> Dict[str, Any]:
    """Make everything, then put it into the folders. A file somebody changed
    or put there is never replaced without `force`, which keeps a copy."""
    errors, warnings = check(ws, cfg, plan, it)
    if errors:
        raise VisibilityError("the plan is not ready:\n  - " + "\n  - ".join(errors))
    out, need = made_dir(ws, it), _needs(plan, pages(cfg))
    out.mkdir(parents=True, exist_ok=True)
    made = make_pictures(ws, cfg, plan, it, need, out)
    sw = full_swipe(cfg, plan)
    if need["pdf"]:
        made["pdf"] = swipe.pdf(made["slide"], swipe.alts(sw), plan["swipe"]["title"], cfg["brand"]["name_written"], out / "swipe.pdf")
    res: Dict[str, Any] = {"item": it.key, "name": plan["name"], "warnings": warnings + made["notes"], "look": ws.layout.rel(_sheet(made, out))}
    if pictures_only:
        return {**res, "action": "pictures", "files": []}
    clips = make_clips(ws, cfg, plan, it, need["clips"], out)
    for n, r in clips.items():
        if r["bytes"] > upright.MOST_BYTES * 1.03:
            res["warnings"].append(f"clip {n} has {r['bytes'] / 1e6:.1f} MB; WhatsApp may refuse more than 16")
    files = tree(ws, cfg, plan, it, made, out)
    root = folder(ws, cfg)
    book = plan_path(ws, it).with_suffix(".files.json")
    mine: Dict[str, str] = (jsonio.read_json(book) or {}).get("files", {})
    new = {rel: jsonio.sha256_file(v) if isinstance(v, Path) else jsonio.sha256_text(v) for rel, v in files.items()}
    there = {rel: jsonio.sha256_file(root / rel) for rel in files if (root / rel).is_file()}
    clash = [rel for rel, sha in there.items() if sha != new[rel] and sha != mine.get(rel)]
    if clash and not force:
        raise VisibilityError("nothing was changed in the folders, because these files were changed by hand or made elsewhere: " + ", ".join(clash[:8])
                              + (f" and {len(clash) - 8} more" if len(clash) > 8 else "") + ". --force replaces them and keeps a copy of each")
    res["kept"] = [ws.layout.rel(dl.keep_edited(ws, root / rel)) for rel in clash]
    for rel, v in files.items():
        if there.get(rel) == new[rel]:
            continue
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(v, Path):
            clone(v, p)
        else:
            _write(p, v)
    left = []
    for rel, sha in mine.items():                       # its own files from before, under names that are no longer used
        p = root / rel
        if rel not in files and p.is_file():
            if jsonio.sha256_file(p) == sha:
                p.unlink()
                _tidy(p.parent, root)
            else:
                left.append(rel)
    if left:
        res["warnings"].append("changed by hand, and no longer part of the plan: " + ", ".join(left))
    jsonio.write_json(plan_path(ws, it), plan)
    near = [_beside(ws, cfg, it, vis.TEXTS["video"])] if YOUTUBE in pages(cfg) else []
    near += [_beside(ws, cfg, it, "thumbnail.jpg")] if need["thumbnail"] and not plan.get("thumbnail") else []
    jsonio.write_json(book, {"item": it.key, "at": jsonio.now(), "basis": it.basis, "plan_sha256": jsonio.sha256_json(plan),
                             "beside": {ws.layout.rel(p): jsonio.sha256_file(p) for p in near if p},
                             "clips": {str(n): r["seconds"] for n, r in clips.items()}, "files": new})
    start_here(ws, cfg)
    ws.event("social", item=it.key, status="built", files=len(new))
    return {**res, "action": "built", "files": sorted(new), "folder": ws.layout.rel(root)}


def _write(p: Path, text: str) -> None:
    """A text everybody can open who gets the folder, on another disk too."""
    jsonio.write_text(p, text)
    os.chmod(p, 0o644)


def _tidy(d: Path, root: Path) -> None:
    """Remove folders that are empty now (a Mac leaves .DS_Store in them)."""
    while d != root and root in d.parents:
        rest = list(d.iterdir())
        if any(p.name != ".DS_Store" for p in rest):
            return
        for p in rest:
            p.unlink()
        d.rmdir()
        d = d.parent


def _sheet(made: Dict[str, Any], out: Path) -> Path:
    """Every picture on one page, for the one who made it to look at."""
    from PIL import Image

    rows = [[*made.get("slide", [])], [*made.get("tall", [])], [*made["cover"].values(), *(made[k] for k in ("question", "thumbnail") if made.get(k))]]
    rows, high = [r for r in rows if r], 620
    strips = []
    for r in rows:
        ims = []
        for p in r:
            with Image.open(p) as im:
                ims.append(im.convert("RGB").resize((round(im.width * high / im.height), high), Image.LANCZOS))
        s = Image.new("RGB", (sum(i.width + 10 for i in ims) + 10, high + 20), "#8a8f96")
        x = 10
        for i in ims:
            s.paste(i, (x, 10))
            x += i.width + 10
        strips.append(s)
    page = Image.new("RGB", (max((s.width for s in strips), default=100), sum(s.height for s in strips) or 100), "#8a8f96")
    y = 0
    for s in strips:
        page.paste(s, (0, y))
        y += s.height
    page.save(out / "look.jpg", quality=88)
    return out / "look.jpg"


# ---------------------------------------------------------------- the first page of the whole folder

def plans(ws: Workspace) -> List[Dict[str, Any]]:
    """Every plan whose folders are built, in the order to post them."""
    d = ws.layout.visibility / "social"
    rows = [p for f in sorted(d.glob("*.json")) if not f.name.endswith(".files.json") and f.with_suffix(".files.json").is_file()
            and isinstance(p := jsonio.read_json(f), dict)]
    return sorted(rows, key=lambda p: (bool(p.get("wait")), p.get("order", 9999), p["name"]))


def _day(first: dt.date, week: int) -> str:
    d = first + dt.timedelta(days=7 * (week - 1))
    return f"{d.day} {d:%B %Y}"


def _online(rows: Sequence[Dict[str, Any]]) -> str:
    """'24 are on YouTube already, but not public. 2 are public.'"""
    up = [p for p in rows if p.get("link")]
    seen = sum(bool(p.get("public")) for p in up)
    said = ((len(up) - seen, "on YouTube already, but not public"), (seen, "public"), (len(rows) - len(up), "not on YouTube yet"))
    return " ".join(f"{n} {'is' if n == 1 else 'are'} {what}." for n, what in said if n)


def _in_turn(name: str) -> List[Any]:
    """Sorts "App video 9" before "App video 10"."""
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", name)]


def videos_list(ws: Workspace, cfg: Dict[str, Any], rows: Sequence[Dict[str, Any]]) -> Path:
    """Every full video with its title and its addresses, by number."""
    v, here = cfg["visibility"], folder(ws, cfg) / pages(cfg)[YOUTUBE]
    out = ["ALL VIDEOS AND LINKS", "", *([f"Your channel: {v['channel']}"] if v["channel"] else []),
           *(f"Playlist \"{k}\": {u}" for k, u in v["playlists"].items() if u), "", f"{len(rows)} video{'s' if len(rows) != 1 else ''}. {_online(rows)}"]
    for mine, title in (([p for p in rows if is_lesson(cfg, p)], "The lessons"), ([p for p in rows if not is_lesson(cfg, p)], v["social"]["others"])):
        out += ["", "", title.upper()] if mine else []
        for p in sorted(mine, key=lambda p: _in_turn(p["name"])):
            t, link = here / topic_name(p) / FIELDS["TITLE"], p.get("link", "")
            out += ["", topic_name(p), *([f"   Title: {t.read_text(encoding='utf-8').strip()}"] if t.is_file() else [])]
            out += [f"   Watch: {link}", *([f"   Change: {studio(link)}"] if studio(link) else []), f"   {'Public' if p.get('public') else 'Not public yet'}"] if link else \
                   ["   Not on YouTube yet"]
    _write(here / VIDEOS_LIST, "\n".join(out) + "\n")
    return here / VIDEOS_LIST


def start_here(ws: Workspace, cfg: Dict[str, Any]) -> Path:
    s, rows, on = cfg["visibility"]["social"], plans(ws), pages(cfg)
    first = dt.date.fromisoformat(s["first_week"]) if s["first_week"] else None
    tube = on.get(YOUTUBE)
    up = [p for p in rows if p.get("link")] if tube else []
    if tube:
        videos_list(ws, cfg, rows)
    out = ["START HERE", "", f"Everything for your {'YouTube channel and your ' if tube else ''}social pages. You do the posting. Nothing here has been posted"
           + (f", except the full videos: {_online(up)}" if up else "."), "",
           "", "WHAT IS IN HERE", "", *(f"{v}/" for v in on.values()), "",
           *([f"In {tube}/ there is one folder for each full video: the video, its captions, its picture, and a file for each text. Its \"0 - Read this first.txt\" "
              f"says if it is on YouTube already, and how to make it public. \"{VIDEOS_LIST}\" has every title and address."] if tube else []),
           f"In each of {'the others' if tube else 'them'} there is one folder for each topic, and in that one numbered folder for each post.",
           "A post's folder has everything it needs: the clip or the pictures, and the text to paste.",
           "", "", "HOW TO POST", "", "1. Open the page, then the topic.", "2. Read \"0 - Read this first.txt\".",
           "3. Open the numbered folder. Upload what is in it, and paste the text.", ""]
    once = []
    if "instagram" in on:
        once.append("Instagram: decide about the label \"AI-generated profile\" (Edit profile). Meta asks for it when an account regularly shows a person made with AI. "
                    "It doesn't say whether an avatar of yourself counts. Instagram says that the label doesn't change how many people see you, and that you may be shown to fewer without it.")
    if "facebook" in on:
        once.append("Facebook: the same label for a page is called \"AI-generated Page\".")
    if {"instagram", "threads", "facebook", "tiktok"} & set(on):
        once.append("Every clip shows your AI avatar or has your AI voice. Switch on the app's AI label each time. The swipe pictures don't need it: you aren't on them.")
    if {"instagram", "tiktok"} & set(on):
        once.append("Put a link to your YouTube channel in your bio on Instagram and TikTok.")
    if once:
        out += ["", "ONCE, BEFORE THE FIRST POST", "", *(f"- {x}" for x in once), ""]
    ready = [p for p in rows if not p.get("wait")]
    lessons, others = [p for p in ready if is_lesson(cfg, p)], [p for p in ready if not is_lesson(cfg, p)]
    for mine, title in ((lessons, "The lessons"), (others, s["others"])):
        if not mine:
            continue
        out += ["", f"{title.upper()}, IN THIS ORDER", ""]
        if mine is lessons and first:
            out += ["One lesson a week. It has three or four posts for each page, so one every second day is enough.", ""]
        if mine is others and lessons:
            out += ["They have two or three posts for each page. Put them between the lessons, or after them.", ""]
        for i, p in enumerate(mine):
            day = f"Week of {_day(first, p.get('order', i + 1))}: " if first and mine is lessons else f"{i + 1}. "
            out.append(day + p["name"])
            if p.get("goes_with"):
                out.append(f"   Goes well after: {p['goes_with']}")
            if p.get("link"):
                out.append("   " + ("The full video is public already." if p.get("public") else f"First make the full video public: {p['link']}"))
        out.append("")
    later = [p for p in rows if p.get("wait")]
    if later:
        out += ["", "WAIT WITH THESE", ""]
        for why in dict.fromkeys(p["wait"] for p in later):
            out += [*(p["name"] for p in later if p["wait"] == why), "   " + why, ""]
    p = folder(ws, cfg) / "START HERE.txt"
    _write(p, re.sub(r"\n{4,}", "\n\n\n", "\n".join(out)).rstrip() + "\n")
    return p


# ---------------------------------------------------------------- which ones are missing

def state(ws: Workspace, cfg: Dict[str, Any], it: Item) -> str:
    book = jsonio.read_json(plan_path(ws, it).with_suffix(".files.json"))
    if not book:
        return "due"
    if book.get("basis") != it.basis:
        return "outdated"
    plan = jsonio.read_json(plan_path(ws, it))
    same = plan is not None and jsonio.sha256_json(plan) == book.get("plan_sha256") and {f.split("/")[0] for f in book["files"]} == set(pages(cfg).values())
    return "ready" if same and all(jsonio.sha256_file(p) == sha for f, sha in book.get("beside", {}).items() if (p := ws.layout.abs(f)).is_file()) else "changed"


def rows(ws: Workspace, cfg: Dict[str, Any]) -> List[Tuple[Item, str]]:
    """Every wide video with its state. One that visibility.leave names gets
    no pack, but it is listed here when somebody made a plan for it."""
    found = [it for it in vis.items(ws, cfg) if it.kind == "video"]
    known = {it.key for it in found}
    for f in sorted((ws.layout.visibility / "social").glob("*.json")):
        key = (jsonio.read_json(f) or {}).get("item") if not f.name.endswith(".files.json") else None
        if isinstance(key, str) and key not in known:
            try:
                found.append(vis.find(ws, cfg, key))
            except VisibilityError:                     # the video is gone; its folders stay
                pass
    return [(it, state(ws, cfg, it)) for it in found]


def step(ws: Workspace, cfg: Dict[str, Any], it: Item) -> str:
    """What comes after the pack of a wide video: its folders to post from.
    '' when no pages are named, when they are there, or when the user turned
    the automatic steps off."""
    if it.kind != "video" or not pages(cfg) or not cfg["visibility"]["automatic"] or state(ws, cfg, it) == "ready":
        return ""
    todo = f"gv.py social new \"{it.key}\"" if not plan_path(ws, it).is_file() else f"gv.py social check \"{it.key}\", then build"
    return f"NEXT, without being asked: the folders to post from ({', '.join(pages(cfg).values())}) for\n  {it.name}: {todo}\nHow: {GUIDE}\nIt prepares; it never publishes."
