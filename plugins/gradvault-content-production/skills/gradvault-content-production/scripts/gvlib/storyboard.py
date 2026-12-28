"""Video storyboards: one video per approved master lesson, as ordered
scenes, each with a layout (1-7), its narration and its visual.

`presenter` says how much of the video the presenter is seen in:

  ends        (the default, `video.presenter`) only at the beginning and the
              end. The avatar render speaks those scenes alone; a voice
              recording of the whole narration carries the middle. A render
              is paid by the second, so this costs a fraction
  throughout  every scene is spoken in one avatar render, which can then be
              shown in any of them. A storyboard that does not say is an
              older one, and means this

The layouts are composed locally afterwards (compose.py). So the checker
insists that each narrated scene is made of whole sentences (the cut between
scenes then falls on a sentence start the captions can locate), and that the
render stays within its length limit.

Layouts:
  1 full-screen avatar          visual: avatar
  2 avatar beside a slide       visual: slide, diagram or card
  3 full-screen slide, narrated visual: slide or card
  4 picture-in-picture          visual: slide, diagram or recording; avatar in a corner
  5 full-screen diagram         visual: diagram
  6 section card or summary     visual: card; narrated, or silent for hold_seconds
  7 the user's own recording    visual: recording (own sound, narration over it, or muted)

On-screen text has to fit the part of the frame the presenter leaves free,
above the captions: the checker lays every slide, diagram and card out as
the video will show it (pages.py) and refuses text that does not fit. Text
too small for a phone is a warning.

Facts: a narrated "teach" scene names the lesson claims it rests on; a
"framing" scene (opening, transition, call to action) makes no claim and
is listed for the human fact check. Unverified claims and placeholders are
refused, as in every other output.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from . import schemas, textscan, watermark
from . import lesson as ls
from .lessonbound import Store
from .manifest import Workspace

LAYOUTS = {
    1: ("full-screen avatar", {"avatar"}),
    2: ("avatar beside a slide", {"slide", "diagram", "card"}),
    3: ("full-screen slide with narration", {"slide", "card"}),
    4: ("picture-in-picture", {"slide", "diagram", "recording"}),
    5: ("full-screen diagram", {"diagram"}),
    6: ("section card or summary", {"card"}),
    7: ("your recording", {"recording"}),
}
NATIVE_LAYOUTS = {1, 3, 5, 6, 7}  # HeyGen studio scenes are whole-frame with hard cuts
SIDE = {"16:9": ("right", "left"), "9:16": ("bottom", "top")}
CORNERS = ("top-right", "top-left", "bottom-right", "bottom-left")
STARTS = re.compile(r"^[\"'\u201c\u2018(\u00bf\u00a1]*[^\W_a-z]", re.UNICODE)  # not a lower-case letter
ENDS = re.compile(r"[.!?\u3002\uff01\uff1f\u061f\u0964][\"'\u201d\u2019)\]]*$")
PRESENTER = ("ends", "throughout")
VOICE_CHARACTERS = 10000   # the most HeyGen's speech tool takes in one call (its own description, 2026-12-27)


class StoryboardError(ValueError):
    pass


# ---------------------------------------------------------------- narration

def own_audio(sc: Dict[str, Any]) -> bool:
    rec = sc["visual"].get("recording") or {}
    return sc["visual"]["kind"] == "recording" and rec.get("audio") == "own"


def narrated(sc: Dict[str, Any]) -> bool:
    return bool((sc.get("narration") or "").strip()) and not own_audio(sc)


def script_text(sb: Dict[str, Any]) -> str:
    """Everything the video says: every narrated scene, in order."""
    return " ".join(" ".join(sc["narration"].split()) for sc in sb["scenes"] if narrated(sc))


def presenter(sb: Dict[str, Any]) -> str:
    """ends | throughout (see the top). Older storyboards do not say."""
    return sb.get("presenter") or "throughout"


def on_screen(sc: Dict[str, Any]) -> bool:
    """Whether the presenter is seen speaking in this scene."""
    return narrated(sc) and (sc["layout"] in (1, 2, 4) or (sc["layout"] == 7 and bool(sc.get("avatar"))))


def _paragraphs(scenes: List[Dict[str, Any]]) -> str:
    return "\n\n".join(" ".join(sc["narration"].split()) for sc in scenes)


def render_text(sb: Dict[str, Any]) -> str:
    """The exact words of the avatar render: only the scenes the presenter is
    seen in, each its own paragraph, when they are seen at the ends."""
    if presenter(sb) == "ends":
        return _paragraphs([sc for sc in sb["scenes"] if on_screen(sc)])
    return script_text(sb)


def voice_text(sb: Dict[str, Any]) -> str:
    """The exact words of the voice recording: the whole narration, a
    paragraph for each scene. The voice rests between paragraphs."""
    return _paragraphs([sc for sc in sb["scenes"] if narrated(sc)])


def words(text: str) -> int:
    return len(text.split())


# Scripts written without spaces between words are timed by characters:
# characters per second at 150 words a minute, scaled with speaking_wpm.
# The same table is in the video skill's check_script.py; keep them equal.
CHAR_RATES = (
    (re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"), 4.5),      # Chinese characters (kanji)
    (re.compile(r"[\u3040-\u30ff\u31f0-\u31ff]"), 6.0),                    # kana
    (re.compile(r"[\uac00-\ud7af]"), 5.0),                                 # Hangul syllables
    (re.compile(r"[\u0e00-\u0e7f\u0e80-\u0eff\u1780-\u17ff\u1000-\u109f]"), 12.0),  # Thai, Lao, Khmer, Myanmar
)
WIDE_PUNCT = re.compile(r"[\u3000-\u303f\uff00-\uffef]")


def speech_seconds(text: str, wpm: float) -> float:
    """Spoken length: words at `wpm`, and characters of scripts written
    without spaces at their own rate (so Chinese or Thai is not one long
    "word")."""
    scale = float(wpm) / 150.0
    secs = 0.0
    rest = WIDE_PUNCT.sub(" ", text)
    for rx, per_second in CHAR_RATES:
        n = sum(1 for ch in rx.findall(rest) if not unicodedata.category(ch).startswith("M"))
        secs += n / (per_second * scale)
        rest = rx.sub(" ", rest)
    return secs + len(rest.split()) / float(wpm) * 60.0


def narration_seconds(sb: Dict[str, Any], wpm: float) -> float:
    return round(speech_seconds(script_text(sb), wpm), 1)


def render_seconds(sb: Dict[str, Any], wpm: float) -> float:
    """About how long the avatar render is, which is what it is paid by."""
    return round(speech_seconds(render_text(sb), wpm), 1)


def length_problem(sb: Dict[str, Any], video: Dict[str, Any], what: str = "the narration") -> Optional[str]:
    """Why the narration is too long to order, or None."""
    secs, most = render_seconds(sb, video["speaking_wpm"]), video["max_seconds"]
    if secs > float(most):
        whose = "the presenter's part" if presenter(sb) == "ends" else what
        return (f"{whose} runs about {secs:.0f} s at {video['speaking_wpm']} wpm; the render limit is {most} s "
                "(video.max_seconds): split the video or cut narration")
    if presenter(sb) == "ends" and len(voice_text(sb)) > VOICE_CHARACTERS:
        return (f"{what} has {len(voice_text(sb))} characters; one voice recording takes {VOICE_CHARACTERS}: split the "
                "video")
    return None


def presenter_problems(sb: Dict[str, Any], composition: str) -> Tuple[List[str], List[str]]:
    """(errors, warnings) about when the presenter is seen (`presenter: ends`)."""
    if composition != "local":
        return ["a presenter seen only at the beginning and the end needs local composition (HeyGen studio scenes "
                "cannot use a voice recording)"], []
    said = [sc for sc in sb["scenes"] if narrated(sc)]
    seen = [on_screen(sc) for sc in said]
    if not any(seen):
        return ["presenter: ends, but no scene shows the presenter: open with layout 1 or 2 and close with layout 1"], []
    if all(seen):
        return ["presenter: ends, but every narrated scene shows the presenter: give the middle layouts 3, 5, 6 or 7, "
                "or say presenter: throughout"], []
    first = seen.index(False)                          # where the opening ends and the closing starts
    last = len(seen) - seen[::-1].index(False)
    middle = [sc["id"] for sc, s in zip(said[first:last], seen[first:last]) if s]
    if middle:
        return [f"{', '.join(middle)}: the presenter is seen only at the beginning and the end; in the middle use layout 3 "
                "for a slide, 5 for a diagram, 6 for a card, 7 without `avatar` for a recording (or say presenter: "
                "throughout)"], []
    missing = [n for n, there in (("beginning", first > 0), ("end", last < len(seen))) if not there]
    return [], [f"the presenter is not seen at the {n}" for n in missing]


# ---------------------------------------------------------------- deck

def deck_record(ws: Workspace, lid: str, lang: str) -> Optional[Dict[str, Any]]:
    return ws.load()["deliverables"].get(f"D-{lid}-slides-{lang}-pptx")


def deck_titles(ws: Workspace, lid: str, lang: str) -> Optional[List[str]]:
    """Slide titles of the lesson's current deck, or None without one."""
    from .deliverables import state

    rec = deck_record(ws, lid, lang)
    if not rec or state(ws, rec)[0] != "current":
        return None
    from pptx import Presentation

    try:
        prs = Presentation(str(ws.layout.abs(rec["path"])))
    except Exception:   # unreadable: treated as no deck; `gv.py qa run` reports the file itself
        return None
    return [(s.shapes.title.text if s.shapes.title is not None else "") for s in prs.slides]


# ---------------------------------------------------------------- checker

def check(ws: Workspace, sb: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    errors = schemas.problems("storyboard", sb)
    if errors:
        return errors, []
    warnings: List[str] = []
    m = ws.load()
    rec = m["lessons"].get(sb["lesson_id"])
    if not rec:
        return [f"no master lesson {sb['lesson_id']}"], []
    vrec = rec["versions"].get(str(sb["lesson_version"]))
    if not vrec:
        return [f"{sb['lesson_id']} has no version {sb['lesson_version']}"], []
    if vrec["status"] not in ("approved", "superseded"):
        errors.append(f"{sb['lesson_id']} v{sb['lesson_version']} is {vrec['status']}; storyboard an approved version")
    lesson, _ = ls.load_version(ws, sb["lesson_id"], sb["lesson_version"])
    if sb["language"] != lesson["language"]:
        errors.append(f"language {sb['language']} differs from the lesson's ({lesson['language']})")
    if bool(sb.get("synthetic")) != bool(lesson.get("synthetic")):
        errors.append("`synthetic` must match the lesson")
    vcfg = cfg["video"]
    composition = sb.get("composition", vcfg.get("composition", "local"))
    claims = {c["id"] for c in lesson["claims"]}
    objectives = {o["id"] for o in lesson["objectives"]}
    diagrams = {d["id"] for d in lesson.get("diagrams", [])}
    ids = [s["id"] for s in sb["scenes"]]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errors.append(f"duplicate scene id(s): {', '.join(dup)}")
    titles = deck_titles(ws, sb["lesson_id"], sb["language"])
    brand_written = cfg["brand"].get("name_written", "").strip()
    brand_spoken = cfg["brand"].get("name_spoken", "").strip()
    framing, touched = [], set()
    header = sb["title"]
    if ls.placeholder(header, sb.get("language")):
        errors.append("placeholder text in heading or instructions")
    for u in lesson["unverified_claims"]:
        if textscan.contains_claim(header, u["text"]):
            errors.append("heading or instructions uses an unverified claim")
    for n, sc in enumerate(sb["scenes"]):
        q, lay, vis = sc["id"], sc["layout"], sc["visual"]
        kind = vis["kind"]
        name, kinds = LAYOUTS[lay]
        if kind not in kinds:
            errors.append(f"{q}: layout {lay} ({name}) shows {' or '.join(sorted(kinds))}, not {kind}")
        if kind == "slide" and "slide" not in vis or kind == "diagram" and "diagram" not in vis \
                or kind == "card" and "card" not in vis or kind == "recording" and "recording" not in vis:
            errors.append(f"{q}: visual {kind} needs its `{kind}` field")
        if kind == "diagram" and vis.get("diagram") and vis["diagram"] not in diagrams:
            errors.append(f"{q}: diagram {vis['diagram']} is not in {sb['lesson_id']} v{sb['lesson_version']}")
        if kind == "slide" and vis.get("slide"):
            if titles is None:
                warnings.append(f"{q}: no current deck for {sb['lesson_id']}; build it (`slides build`) so slide "
                                f"{vis['slide']} can be checked and shown")
            elif vis["slide"] > len(titles):
                errors.append(f"{q}: the deck has {len(titles)} slides, not {vis['slide']}")
        text = (sc.get("narration") or "").strip()
        rec_ = vis.get("recording") or {}
        if own_audio(sc):
            warnings.append(f"{q}: a recording with its own sound is not fact-checked here; the user vouches for "
                            "what it says")
            if text:
                errors.append(f"{q}: a recording with its own sound has no narration (it would be lost)")
            if sc.get("avatar"):
                errors.append(f"{q}: no avatar over a recording with its own sound (its lips would move silently)")
        elif not text:
            if lay != 6:
                errors.append(f"{q}: needs narration (only a layout-6 card may be silent)")
            elif not sc.get("hold_seconds"):
                errors.append(f"{q}: a silent card needs hold_seconds")
        if sc.get("hold_seconds") and (text or lay != 6):
            errors.append(f"{q}: hold_seconds is only for a silent layout-6 card")
        if rec_ and rec_.get("start") is not None and rec_.get("end") is not None and rec_["end"] <= rec_["start"]:
            errors.append(f"{q}: the recording's end must come after its start")
        if lay == 4 and kind == "recording" and rec_.get("audio") == "own":
            errors.append(f"{q}: picture-in-picture over a recording needs narration or a muted recording")
        if rec_:
            f = ws.layout.abs(rec_["file"])
            if ".." in rec_["file"].split("/"):
                errors.append(f"{q}: recordings live in the workspace recordings/ folder")
            elif not f.is_file():
                warnings.append(f"{q}: recording {rec_['file']} is not there yet (pending): review cuts show a "
                                "placeholder and the final video waits for it")
        pos = (sc.get("avatar") or {}).get("position")
        if lay == 2 and pos and pos not in SIDE[sb["aspect"]]:
            errors.append(f"{q}: in {sb['aspect']} the avatar sits {' or '.join(SIDE[sb['aspect']])} of the slide")
        if lay in (4, 7) and pos and pos not in CORNERS:
            errors.append(f"{q}: picture-in-picture goes in a corner ({', '.join(CORNERS)})")
        if lay in (4, 7) and sc.get("avatar") and pos and pos == watermark.corner_of(cfg, sc):
            warnings.append(f"{q}: the presenter's window is in the {pos} corner, where the logo is; move the window, "
                            "or give the scene another `logo` corner")
        if sc.get("avatar") and lay not in (2, 4, 7):
            errors.append(f"{q}: `avatar` placement applies to layouts 2, 4 and 7 only")
        if lay == 7 and sc.get("avatar") and rec_.get("audio") != "narration":
            errors.append(f"{q}: the avatar can only appear over a recording it narrates")
        if n == 0 and sc.get("transition") and sc["transition"]["type"] != "cut":
            warnings.append(f"{q}: the first scene has nothing to transition from; its transition is ignored")
        for c in sc.get("claims", []):
            if c not in claims:
                errors.append(f"{q}: claim {c} is not in {sb['lesson_id']} v{sb['lesson_version']}")
        for o in sc.get("objectives", []):
            if o not in objectives:
                errors.append(f"{q}: objective {o} is not one of {sb['lesson_id']}'s")
            touched.add(o)
        if narrated(sc):
            if not sc.get("claims"):
                if sc.get("role") == "framing":
                    framing.append(q)
                else:
                    errors.append(f"{q}: narration that teaches must name the lesson claims it rests on "
                                  "(or mark the scene role: framing if it states no fact)")
            if not STARTS.search(text):
                errors.append(f"{q}: narration must start a new sentence (scene cuts fall on sentence starts)")
            if not ENDS.search(text):
                errors.append(f"{q}: narration must end a sentence (. ? or !), so the next scene starts a new one")
        body = " ".join(filter(None, [text, (vis.get("card") or {}).get("title", ""),
                                      *((vis.get("card") or {}).get("lines", []))]))
        hit = ls.placeholder(body, sb.get("language"))
        if hit:
            errors.append(f"{q}: placeholder text {hit.group(0)!r}")
        for u in lesson["unverified_claims"]:
            if textscan.contains_claim(body, u["text"]):
                errors.append(f"{q}: uses an unverified claim: \"{u['text'][:50]}\"")
        if text and brand_written and brand_written != brand_spoken and brand_written in text:
            errors.append(f"{q}: narration writes {brand_written!r}; say it as it is spoken ({brand_spoken!r})")
        if composition == "native":
            if lay not in NATIVE_LAYOUTS:
                errors.append(f"{q}: layout {lay} is not possible in HeyGen studio scenes; use local composition")
            if sc.get("transition") and sc["transition"]["type"] != "cut" and n > 0:
                errors.append(f"{q}: HeyGen studio scenes join with hard cuts only")
            if sc.get("avatar"):
                errors.append(f"{q}: HeyGen studio scenes have no picture-in-picture")
    if not any(narrated(sc) for sc in sb["scenes"]):
        errors.append("no scene is narrated; there is nothing for the avatar to say")
    elif presenter(sb) == "ends":
        bad, soft = presenter_problems(sb, composition)
        errors += bad
        warnings += soft
    elif "presenter" not in sb and vcfg.get("presenter") == "ends":
        errors.append(f"say when the presenter is seen: \"presenter\": \"ends\" (only at the beginning and the end, the "
                      f"default) or \"throughout\" (about {render_seconds(sb, vcfg['speaking_wpm']):.0f} s of avatar "
                      "render, which is paid by the second)")
    long = length_problem(sb, vcfg)
    if long:
        errors.append(long)
    if not errors and composition == "local":
        hidden, small = on_screen_text(ws, sb, cfg, lesson, titles)
        errors += hidden
        warnings += small
    if framing:
        warnings.append(f"framing scenes with no claim, for the human fact check: {', '.join(framing)}")
    missed = sorted(objectives - touched)
    if missed:
        warnings.append(f"objective(s) not covered by any scene: {', '.join(missed)}")
    return errors, warnings


def on_screen_text(ws: Workspace, sb: Dict[str, Any], cfg: Dict[str, Any], lesson: Dict[str, Any],
                   titles: Optional[List[str]]) -> Tuple[List[str], List[str]]:
    """(text that does not fit, text too small for a phone) in the frames of
    this storyboard. Slides are checked only against a current deck."""
    import tempfile
    from pathlib import Path

    from . import compose as cp
    from . import pages, slides

    size = cp.CANVAS[sb["aspect"]]["720p"]
    burn = (sb.get("captions") or {}).get("burn", True)
    model = []
    if titles is not None and any(sc["visual"]["kind"] == "slide" for sc in sb["scenes"]):
        model = slides.model(ws, cfg, lesson)[1]
        if [s["title"] for s in model] != titles:
            return [f"the {sb['lesson_id']} deck was built by another version of this plugin and its slides are numbered "
                    f"differently now: run `gv.py slides build {sb['lesson_id']} --force`, then check the slide "
                    "numbers here"], []
    notes = pages.check(pages.needs(sb, lesson, model, size, cfg=cfg), sb, cfg, size)
    problems: List[str] = []
    warnings: List[str] = []
    with tempfile.TemporaryDirectory(prefix="gv-cards-") as tmp:
        for sc in sb["scenes"]:
            if sc["visual"]["kind"] == "card":
                region = cp.free_region(sc, size)
                notes[sc["id"]] = cp.card_png(sc["visual"]["card"], cfg["brand"], size, Path(tmp) / "card.png", region,
                                              cp.caption_space(region, size, burn and narrated(sc)),
                                              (watermark.room(cfg, sc, region, size) or ("", 0, 0))[2])
            note = notes.get(sc["id"]) or {}
            bad, small = cp.text_notes(sc, note.get("problems", []), note.get("smallest", 0), min(size))
            problems += bad
            warnings += small
    return problems, warnings


def _summary(sb: Dict[str, Any]) -> Dict[str, Any]:
    return {"scenes": len(sb["scenes"]), "layouts": sorted({s["layout"] for s in sb["scenes"]}),
            "narration_words": words(script_text(sb))}


STORE = Store(key="storyboards", folder="storyboards", filename="storyboard.json", noun="storyboard",
              error=StoryboardError, check=check, summary=_summary)
save, load, staleness, decide = STORE.save, STORE.load, STORE.staleness, STORE.decide


# ---------------------------------------------------------------- skeleton

def skeleton(ws: Workspace, cfg: Dict[str, Any], lid: str) -> Dict[str, Any]:
    """A starting point: one scene per part of the lesson, layouts filled in,
    narration left for Claude to write from the lesson's own wording. With
    `video.presenter = "ends"` the presenter opens beside the title and
    closes full screen, and the voice alone carries the lesson."""
    lesson = STORE.approved_lesson(ws, lid)
    local = cfg["video"].get("composition", "local") == "local"
    ends = cfg["video"].get("presenter") == "ends" and local
    titles = deck_titles(ws, lid, lesson["language"]) or []

    def slide_for(heading: str) -> Optional[int]:
        return next((i for i, t in enumerate(titles, 1) if t.split(" (")[0] == heading), None)

    video = lesson.get("video", {})
    scenes: List[Dict[str, Any]] = [
        {"id": "SC1", "layout": 2 if ends else 6, "role": "framing", "narration": video.get("hook", ""),
         "visual": {"kind": "card", "card": {"eyebrow": cfg["brand"].get("name_written", ""),
                                             "title": lesson["title"]}}}]
    for s in lesson["sections"]:
        n = slide_for(s["heading"])
        vis = ({"kind": "slide", "slide": n} if n else
               {"kind": "card", "card": {"title": s["heading"], "lines": s.get("slide_points", [])[:5]}})
        scenes.append({"id": f"SC{len(scenes) + 1}", "layout": 3 if ends else 2, "objectives": s["objectives"],
                       "claims": s["claims"], "narration": "", "visual": vis,
                       "transition": {"type": "fade", "seconds": 0.5}})
        if s.get("diagram"):
            d = next(x for x in lesson["diagrams"] if x["id"] == s["diagram"])
            scenes.append({"id": f"SC{len(scenes) + 1}", "layout": 5, "objectives": s["objectives"],
                           "claims": d.get("claims", []), "narration": "",
                           "visual": {"kind": "diagram", "diagram": d["id"]}})
    scenes.append({"id": f"SC{len(scenes) + 1}", "layout": 1, "role": "framing",
                   "narration": video.get("call_to_action", ""), "visual": {"kind": "avatar"},
                   "transition": {"type": "fade", "seconds": 0.5}})
    return {"schema_version": 1, "lesson_id": lid, "lesson_version": lesson["version"],
            "language": lesson["language"], **({"synthetic": True} if lesson.get("synthetic") else {}),
            "title": lesson["title"], "aspect": cfg["video"]["aspect"] if cfg["video"]["aspect"] in SIDE else "16:9",
            "composition": cfg["video"].get("composition", "local"), "presenter": "ends" if ends else "throughout",
            "captions": {"burn": True}, "scenes": scenes}
