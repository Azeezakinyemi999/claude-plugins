"""Approved master lesson -> a slide model -> editable PPTX (pptx_render).

Slides (each {"t": "slide", "layout": ..., "title": ..., "notes": ...}):
  title     the lesson title, audience, lesson id
  bullets   objectives, each section (its `slide_points`, else its body
            lines), recommendations; more than `slides.max_bullets` points
            continue on a second slide rather than being cut
  cards     key concepts (up to 3) and examples: two examples share a slide
            when both fit at a comfortable size, a long one has its own, and
            one too long for a slide continues on the next, with a list or a
            closing and its name on one slide when they fit there
  table     key concepts (4+), common mistakes, comparison diagrams
  diagram   process, cycle or hierarchy diagrams, drawn as native shapes
  summary   the lesson summary and what comes next in the curriculum
  sources   numbered claims with file and line

Speaker notes carry the lesson's full wording for each slide and the
sources it rests on, so a presenter can teach from the notes alone.
Nothing here writes new teaching content.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Optional, Tuple

from .docbuild import Citer

BUILDER_VERSION = 3
EXAMPLE_PT = 18      # examples are split over slides rather than set smaller than this
ITEM = re.compile(r"(?:\d{1,2}[.)]|[-\u2022])\s")          # a numbered or bulleted line
COMMAS = (",", "\uff0c", "\u060c")
VIDEO_CARDS = (12.0, 3.95)   # inches: a card slide's width and room for cards when a video shows it (pages.py)


def _chunks(items: List[Any], n: int) -> List[List[Any]]:
    return [items[i:i + n] for i in range(0, len(items), n)] or [[]]


def _strip(line: str) -> str:
    return line[2:].strip() if line.startswith("- ") else line


def _numbered(title: str, i: int, n: int) -> str:
    return title if n == 1 else f"{title} ({i}/{n})"


def _src_note(citer: Citer, nums: List[int], L: Dict[str, str]) -> str:
    if not nums:
        return ""
    labels = []
    for n in nums:
        _, claim = citer.order[n - 1]
        labels.append(f"[{n}] " + "; ".join(citer.label(r["ref"]) for r in claim["refs"]))
    return f"\n\n{L['sources']}: " + " | ".join(labels)


def _belong(a: str, b: str) -> bool:
    """Whether two paragraphs should share a slide: items of one list, or a
    greeting or closing ("Best regards,") and the line after it."""
    return bool(ITEM.match(a) and ITEM.match(b)) or a.rstrip().endswith(COMMAS)


def _split(paras: List[str], height: Callable[[List[str]], Optional[float]]) -> List[List[str]]:
    """The paragraphs of one example as slides, each paragraph whole.
    `height`: how tall a card with these paragraphs is, None when it does not
    fit. Of all the ways to split them, the one that parts the fewest that
    belong together, then needs the fewest slides, then fills them most evenly."""
    n = len(paras)
    # for the paragraphs from each one on: what the best split costs, and where its first slide ends
    best: Dict[int, Tuple[Tuple[float, ...], int]] = {n: ((0, 0, 0.0), n)}
    for i in reversed(range(n)):
        for j in range(i + 1, n + 1):
            tall = height(paras[i:j])
            if tall is None and j > i + 1:
                break                                    # more never fits better; one alone is shown even so
            parted = j < n and _belong(paras[j - 1], paras[j])
            cost = tuple(a + b for a, b in zip((parted, 1, (tall or 0.0) ** 2), best[j][0]))
            if i not in best or cost < best[i][0]:
                best[i] = (cost, j)
    out, i = [], 0
    while i < n:
        out.append(paras[i:best[i][1]])
        i = best[i][1]
    return out or [[]]


def _example_cards(examples: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[List[Dict[str, Any]]]:
    """The examples as slides of one or two cards, every card readable in
    the deck and full screen in a video. A split example keeps its
    paragraphs whole and numbers its parts."""
    from .pptx_render import _card_paras, card_layout

    w, h = (10.0, 7.5) if cfg["slides"]["aspect"] == "4:3" else (13.333, 7.5)

    def height(*cards: Dict[str, Any]) -> Optional[float]:
        deck, video = (card_layout(_card_paras(cards), *room, sizes=(EXAMPLE_PT,))
                       for room in ((w, h - 2.6), VIDEO_CARDS))
        return deck[3][0] if deck[1] and video[1] else None

    out: List[List[Dict[str, Any]]] = []
    i = 0
    while i < len(examples):
        e = examples[i]
        if i + 1 < len(examples) and height(e, examples[i + 1]) is not None:
            out.append([e, examples[i + 1]])
            i += 2
            continue
        parts = _split(e["body"], lambda body: height({"title": e["title"] + " (1/9)", "body": body}))
        out += [[{**e, "title": _numbered(e["title"], k, len(parts)), "body": body}]
                for k, body in enumerate(parts, 1)]
        i += 1
    return out


def build_deck(lesson: Dict[str, Any], cfg: Dict[str, Any], L: Dict[str, str], sources: Dict[str, Any],
               next_lesson: Optional[str] = None):
    maxb = int(cfg["slides"]["max_bullets"])
    citer = Citer(sources, L)
    S: List[Dict[str, Any]] = []
    add = lambda **kw: S.append({"t": "slide", **kw})

    add(layout="title", title=lesson["title"], subtitle=f"{L['for']}: {lesson['audience']}",
        eyebrow=f"{lesson['id']} \u00b7 {L['slides']}", notes=lesson["summary"])

    objs = [o["text"] for o in lesson["objectives"]]
    for i, chunk in enumerate(_chunks(objs, maxb), 1):
        add(layout="bullets", title=_numbered(L["objectives"], i, len(_chunks(objs, maxb))), bullets=chunk,
            notes="\n".join(chunk))

    kc = lesson["key_concepts"]
    if kc:
        nums = citer.cite(lesson, [c for k in kc for c in k["claims"]])
        notes = "\n".join(f"{k['term']}: {k['definition']}" for k in kc) + _src_note(citer, nums, L)
        if len(kc) <= 3:
            add(layout="cards", title=L["key_concepts"], cards=[{"title": k["term"], "body": [k["definition"]]}
                                                                 for k in kc], notes=notes)
        else:
            for i, rows in enumerate(_chunks([[k["term"], k["definition"]] for k in kc], 5), 1):
                add(layout="table", title=_numbered(L["key_concepts"], i, len(_chunks(kc, 5))),
                    columns=[L["term"], L["meaning"]], widths=[0.3, 0.7], rows=rows, notes=notes)

    diagrams = {d["id"]: d for d in lesson.get("diagrams", [])}
    for s in lesson["sections"]:
        points = list(s.get("slide_points") or [_strip(x) for x in s["body"]])
        nums = citer.cite(lesson, s["claims"])
        body_notes = "\n".join(_strip(x) for x in s["body"]) + _src_note(citer, nums, L)
        chunks = _chunks(points, maxb)
        for i, chunk in enumerate(chunks, 1):
            add(layout="bullets", title=_numbered(s["heading"], i, len(chunks)), bullets=chunk, notes=body_notes,
                section=s["id"], from_points=bool(s.get("slide_points")))
        d = diagrams.get(s.get("diagram", ""))
        if d:
            add(**_diagram_slide(d, lesson, citer, L))
    shown = {s.get("diagram") for s in lesson["sections"]}
    for d in lesson.get("diagrams", []):
        if d["id"] not in shown:
            add(**_diagram_slide(d, lesson, citer, L))

    shows = _example_cards(lesson["examples"], cfg)
    for i, chunk in enumerate(shows, 1):
        nums = citer.cite(lesson, [c for e in chunk for c in e["claims"]])
        add(layout="cards", title=_numbered(L["examples"], i, len(shows)),
            cards=[{"title": e["title"], "body": e["body"]} for e in chunk],
            notes="\n\n".join(e["title"] + "\n" + "\n".join(e["body"]) for e in chunk) + _src_note(citer, nums, L))

    xs = lesson["common_mistakes"]
    if xs:
        nums = citer.cite(lesson, [c for x in xs for c in x["claims"]])
        chunks = _chunks([[x["mistake"], x["fix"]] for x in xs], 4)
        for i, rows in enumerate(chunks, 1):
            add(layout="table", title=_numbered(L["mistakes"], i, len(chunks)), columns=[L["mistake"], L["fix"]],
                widths=[0.45, 0.55], rows=rows,
                notes="\n".join(f"{a} -> {b}" for a, b in rows) + _src_note(citer, nums, L))

    recs = [r["text"] for r in lesson["recommendations"]]
    if recs:
        nums = citer.cite(lesson, [c for r in lesson["recommendations"] for c in r["claims"]])
        chunks = _chunks(recs, maxb)
        for i, chunk in enumerate(chunks, 1):
            add(layout="bullets", title=_numbered(L["recommendations"], i, len(chunks)), bullets=chunk,
                notes="\n".join(chunk) + _src_note(citer, nums, L))

    add(layout="summary", title=L["summary"], text=lesson["summary"],
        next=f"{L['next']}: {next_lesson}" if next_lesson else "",
        notes=lesson["summary"] + ("\n\n" + L["limitations"] + ": " + " ".join(lesson["limitations"])
                                   if lesson["limitations"] else ""))

    if citer.order:
        items = [f"{n}. {c['text']} \u2014 " + "; ".join(citer.label(r["ref"]) for r in c["refs"])
                 for n, (_, c) in enumerate(citer.order, 1)]
        chunks = _chunks(items, 8)
        for i, chunk in enumerate(chunks, 1):
            add(layout="sources", title=_numbered(L["sources"], i, len(chunks)), items=chunk,
                notes="\n".join(f"{n}. {c['text']} -- " + " | ".join(f"{citer.label(r['ref'])}: \"{r['quote']}\""
                                                                       for r in c["refs"])
                                for n, (_, c) in enumerate(citer.order, 1)))

    meta = {"kind": "slides", "kind_label": L["slides"], "title": lesson["title"], "language": lesson["language"],
            "audience": lesson["audience"], "synthetic": bool(lesson.get("synthetic")), "lesson_id": lesson["id"],
            "built_from": L["built_from"].format(lesson=lesson["id"], version=lesson.get("version", "?")),
            "brand": cfg["brand"]["name_written"], "footer": cfg["brand"]["footer"]}
    return meta, S


def diagram_slide(d: Dict[str, Any]) -> Dict[str, Any]:
    """The slide that shows a diagram: a table for a comparison, shapes for the rest."""
    if d["type"] == "comparison":
        from .diagrams import as_table

        cols, rows = as_table(d)
        return {"layout": "table", "title": d["title"], "columns": cols, "rows": rows}
    return {"layout": "diagram", "title": d["title"], "diagram": d}


def _diagram_slide(d: Dict[str, Any], lesson, citer: Citer, L) -> Dict[str, Any]:
    nums = citer.cite(lesson, d.get("claims", []))
    notes = "\n".join(f"{n['label']}: {n.get('detail', '')}".rstrip(": ") for n in d["nodes"]) + \
        _src_note(citer, nums, L)
    return {**diagram_slide(d), "notes": notes}


def qa_blocks(slides: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The slide model as document blocks, for docqa's content check."""
    out: List[Dict[str, Any]] = []
    for s in slides:
        out.append({"t": "heading", "level": 2, "text": s["title"]})
        if s.get("bullets"):
            out.append({"t": "bullets", "items": s["bullets"]})
        for c in s.get("cards", []):
            out.append({"t": "callout", "title": c["title"], "body": c["body"]})
        if s.get("rows"):
            out.append({"t": "table", "columns": s["columns"], "rows": s["rows"]})
        if s.get("text"):
            out.append({"t": "para", "text": s["text"]})
        if s.get("diagram"):
            out.append({"t": "bullets", "items": [x for n in s["diagram"]["nodes"]
                                                  for x in (n["label"], n.get("detail", "")) if x]})
        if s.get("items"):
            out.append({"t": "bullets", "items": [i.split(" \u2014 ")[0] for i in s["items"]]})
    return out
