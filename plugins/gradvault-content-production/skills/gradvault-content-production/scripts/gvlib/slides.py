"""Build an editable slide deck (and optionally a PDF of it) from an
approved master lesson. Same rules as documents: approved, current, clean
lessons only; every file checked after it is written; recorded in the
manifest."""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import deckbuild, docbuild, watermark
from . import deliverables as dl
from .curriculum import index as cur_index, load_current
from .documents import DocError, labels, ready_lesson
from .manifest import Workspace

FORMATS = ("pptx", "pdf")
CONFIG_SECTIONS = ("brand", "slides")


def _next_lesson(ws: Workspace, lid: str, lang: Optional[str] = None) -> Optional[str]:
    from .translation import title_in

    cur = load_current(ws)
    if not cur:
        return None
    order = sorted(cur_index(cur)["lessons"].values(), key=lambda x: x["order"])
    ids = [x["id"] for x in order]
    i = ids.index(lid) if lid in ids else -1
    if not 0 <= i < len(ids) - 1:
        return None
    nxt = order[i + 1]
    return f"{nxt['id']} {(title_in(ws, nxt['id'], lang) if lang else None) or nxt['title']}"


def model(ws: Workspace, cfg: Dict[str, Any], lesson: Dict[str, Any]):
    """(meta, slides, labels) of a checked lesson: what its deck is written
    from, and what a video lays out again for its frame."""
    L = labels(ws, lesson["language"])
    loc = lesson["language"] if lesson.get("translated_from") else None
    meta, slides = deckbuild.build_deck(lesson, cfg, L, ws.load()["sources"], _next_lesson(ws, lesson["id"], loc))
    return meta, slides, L


def _write(fmt: str, meta, slides, cfg, L, out: Path) -> Dict[str, Any]:
    from . import pptx_render, preview

    if fmt == "pptx":
        problems, warnings = pptx_render.render(meta, slides, cfg, L, out)
        # the slides are checked without their notes (so text only in the notes
        # does not hide a slide that lost it), and the notes on their own
        return {"engine": "python-pptx", "warnings": warnings,
                "problems": problems + notes_problems(out, slides, cfg),
                "text": pptx_render.text_of(out, notes=False), "pages": pptx_render.slide_count(out)}
    from .pdf_render import page_count, qa_text

    with tempfile.TemporaryDirectory(prefix="gv-deck-") as tmp:
        src = Path(tmp) / (out.stem + ".pptx")
        problems, warnings = pptx_render.render(meta, slides, cfg, L, src)
        try:
            made = preview.to_pdf(src, Path(tmp) / "pdf")
        except preview.PreviewError as e:
            raise DocError(f"a PDF of the slides needs LibreOffice: {e}") from None
        out.parent.mkdir(parents=True, exist_ok=True)
        made.replace(out)
    from .documents import font_problems

    return {"engine": "libreoffice", "warnings": warnings, "problems": problems + font_problems(out),
            "text": qa_text(out), "pages": page_count(out)}


def notes_problems(path: Path, slides: List[Dict[str, Any]], cfg: Dict[str, Any]) -> List[str]:
    """Each slide's speaker notes, read back from the file, must hold the
    notes the model wrote for it."""
    from . import pptx_render
    from .docqa import squash

    if not cfg["slides"]["speaker_notes"]:
        return []
    got = pptx_render.notes_of(path)
    if len(got) != len(slides):
        return [f"the file has {len(got)} slides for {len(slides)} in the model"]
    bad = [n for n, (s, g) in enumerate(zip(slides, got), 1)
           if s.get("notes") and squash(s["notes"]) not in squash(g)]
    if bad:
        return [f"speaker notes did not make it into the file whole on slide(s) {', '.join(map(str, bad[:8]))}"]
    return []


def build(ws: Workspace, cfg: Dict[str, Any], lid: str, formats: Optional[List[str]] = None,
          lang: Optional[str] = None, force: bool = False, dry_run: bool = False) -> List[Dict[str, Any]]:
    lesson, _ = ready_lesson(ws, lid, lang, "building slides")
    lang = lesson["language"]
    meta, slides, L = model(ws, cfg, lesson)
    blocks = deckbuild.qa_blocks(slides)
    out = []
    for fmt in formats or ["pptx"]:
        if fmt not in FORMATS:
            raise DocError(f"unknown slide format {fmt!r}; pptx or pdf")
        path = ws.layout.deliverables / lid / lang / f"{lid}-slides-v{lesson['version']}.{fmt}"
        out.append(dl.build_one(
            ws, cfg, family="slides", builder_version=deckbuild.BUILDER_VERSION,
            did=dl.deliverable_id(lid, "slides", lang, fmt), kind="slides", fmt=fmt, lang=lang, out=path,
            meta=meta, blocks=blocks, lessons=[lesson], scope={"lesson_id": lid}, force=force, dry_run=dry_run,
            config_sections=watermark.sections(cfg, *CONFIG_SECTIONS), extra_inputs={"labels": dl.jsonio.sha256_json(L)},
            writer=lambda p, fmt=fmt: _write(fmt, meta, slides, cfg, L, p)))
    return out
