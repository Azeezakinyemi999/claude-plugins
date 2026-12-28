"""Build branded documents from approved master lessons.

    approved lesson ──► docbuild (model) ──► docx_render ─► .docx
                                        └─► pdf_render  ─► .pdf  (or LibreOffice from the .docx)
                     then docqa checks the written file, then the manifest records it.

Refuses when the phase does not allow it, when the lesson has no approved
version, or when the approved version is outdated, cites a source file that
changed on disk since it was ingested (each is hashed again at build time),
no longer checks out or has an open blocking issue: a deliverable is only
ever as good as the lesson it was built from.

A PDF whose fonts are not all embedded fails the automated check.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import deliverables as dl
from . import docbuild, jsonio, watermark
from . import lesson as ls
from .curriculum import index as cur_index, load_current
from .manifest import Workspace
from .policy import require_content_phase

FORMATS = ("docx", "pdf")
CONFIG_SECTIONS = ("brand", "documents")


class DocError(ValueError):
    pass


def ready_lesson(ws: Workspace, lid: str, lang: Optional[str] = None, what: str = "building deliverables"):
    """The latest approved version of a lesson, checked again now. Raises
    DocError with every reason it cannot be used."""
    try:
        data, vrec = ls.load_version(ws, lid, approved_only=True)
    except ls.LessonError as e:
        raise DocError(str(e)) from None
    try:
        require_content_phase(ws, what, data.get("synthetic"))
    except Exception as e:  # StateError
        raise DocError(str(e)) from None
    reasons = ls.staleness(ws, lid, data["version"])
    if reasons:
        raise DocError(f"{lid} v{data['version']} is outdated; update the lesson and have it re-approved first:\n  - "
                       + "\n  - ".join(reasons))
    moved = changed_on_disk(ws, vrec)
    if moved:
        raise DocError(f"{lid} v{data['version']} cites source files that changed on disk since they were ingested; "
                       "run `gv.py ingest` on them, then check whether the lesson needs a new version:\n  - "
                       + "\n  - ".join(moved))
    errors, warnings, _ = ls.check(ws, data)
    if errors:
        raise DocError(f"{lid} v{data['version']} no longer checks out:\n  - " + "\n  - ".join(errors))
    blocking = [w for w in warnings if w.startswith("open ")]
    if blocking:
        raise DocError(f"{lid} has open issues to resolve first:\n  - " + "\n  - ".join(blocking))
    if lang and lang != data["language"]:
        from . import translation as tr

        try:
            loc, lrec = tr.ready(ws, None, "lesson", lid, lang, data["version"])
        except tr.TranslationError as e:
            raise DocError(str(e)) from None
        errors, _, _ = ls.check(ws, {k: v for k, v in loc.items() if k not in tr.SET_BY_TOOL}, localized=True)
        if errors:
            raise DocError(f"the {lang} translation of {lid} no longer checks out:\n  - " + "\n  - ".join(errors))
        return loc, lrec
    return {**data, "status": vrec["status"]}, vrec


def changed_on_disk(ws: Workspace, vrec: Dict[str, Any]) -> List[str]:
    """The sources a lesson version cites whose files no longer match the
    hash recorded at ingest (edited or replaced without a re-ingest)."""
    m = ws.load()
    out = []
    for sid in sorted(vrec.get("source_versions", {})):
        rec = m["sources"].get(sid)
        if rec is None or not rec.get("sha256"):
            continue                       # staleness() reports these
        p = ws.layout.abs(rec["path"])
        if not p.is_file():
            out.append(f"{sid} ({rec['path']}) is not on disk")
        elif jsonio.sha256_file(p) != rec["sha256"]:
            out.append(f"{sid} ({rec['path']}) changed on disk")
    return out


def labels(ws: Workspace, lang: str) -> Dict[str, str]:
    """Interface labels for `lang`; another language needs approved labels."""
    from . import translation as tr

    try:
        return tr.labels_for(ws, lang)
    except tr.TranslationError as e:
        raise DocError(str(e)) from None


def _prereq_titles(ws: Workspace, lang: Optional[str] = None) -> Dict[str, str]:
    """Lesson titles from the curriculum; in another language, the approved
    translation's title where there is one."""
    from .translation import title_in

    cur = load_current(ws)
    titles = {k: v["title"] for k, v in cur_index(cur)["lessons"].items()} if cur else {}
    return {k: title_in(ws, k, lang) or t for k, t in titles.items()} if lang else titles


def pdf_engine(cfg: Dict[str, Any], meta, blocks, L: Dict[str, str]) -> str:
    """reportlab when every character is in a simple script and the embedded
    fonts have it; otherwise LibreOffice (see pdf_render's docstring)."""
    from .pdf_render import can_draw

    want = cfg["documents"]["pdf_engine"]
    text = "\n".join([docbuild.model_text(meta, blocks), meta["built_from"], meta.get("footer", ""),
                      meta["audience"], meta["brand"], L["page"], L["for"]])
    fits = can_draw(text, cfg["brand"]["body_font"], cfg["brand"]["heading_font"])
    if want == "reportlab" and not fits:
        raise DocError("this document has text that needs shaping, right-to-left layout or glyphs the PDF fonts "
                       "lack; set documents.pdf_engine = \"auto\" or \"libreoffice\"")
    if want == "auto":
        return "reportlab" if fits else "libreoffice"
    return want


def _write(fmt: str, meta, blocks, cfg, L, out: Path) -> Dict[str, Any]:
    from . import docx_render, pdf_render, preview

    warnings: List[str] = []
    if fmt == "docx":
        docx_render.render(meta, blocks, cfg, L, out)
        return {"engine": "python-docx", "warnings": warnings, "text": docx_render.text_of(out), "pages": None}
    engine = pdf_engine(cfg, meta, blocks, L)
    if engine == "reportlab":
        _, warnings = pdf_render.render(meta, blocks, cfg, L, out)
    else:
        with tempfile.TemporaryDirectory(prefix="gv-doc-") as tmp:
            src = docx_render.render(meta, blocks, cfg, L, Path(tmp) / (out.stem + ".docx"))
            made = preview.to_pdf(src, Path(tmp) / "pdf")
            out.parent.mkdir(parents=True, exist_ok=True)
            made.replace(out)
    return {"engine": engine, "warnings": warnings, "text": pdf_render.qa_text(out),
            "pages": pdf_render.page_count(out), "problems": font_problems(out)}


def font_problems(pdf: Path) -> List[str]:
    """A PDF must carry its fonts (pdf_render.unembedded_fonts)."""
    from .pdf_render import unembedded_fonts

    bad = unembedded_fonts(pdf)
    return [f"PDF: font(s) not embedded: {', '.join(bad)} (install a TrueType brand font or substitute; "
            "see workflows/documents.md)"] if bad else []


def _one(ws: Workspace, cfg, L, *, did: str, kind: str, fmt: str, lang: str, out: Path, meta, blocks,
         lessons: List[Dict[str, Any]], scope: Dict[str, Any], force: bool, dry_run: bool) -> Dict[str, Any]:
    return dl.build_one(
        ws, cfg, family="documents", builder_version=docbuild.BUILDER_VERSION, did=did, kind=kind, fmt=fmt,
        lang=lang, out=out, meta=meta, blocks=blocks, lessons=lessons, scope=scope, force=force, dry_run=dry_run,
        config_sections=watermark.sections(cfg, *CONFIG_SECTIONS),
        extra_inputs={"labels": jsonio.sha256_json(L),
                      "pdf_engine": cfg["documents"]["pdf_engine"] if fmt == "pdf" else None},
        writer=lambda path: _write(fmt, meta, blocks, cfg, L, path))


def build_lesson(ws: Workspace, cfg: Dict[str, Any], lid: str, kinds: Optional[List[str]] = None,
                 formats: Optional[List[str]] = None, lang: Optional[str] = None, force: bool = False,
                 dry_run: bool = False) -> List[Dict[str, Any]]:
    lesson, _ = ready_lesson(ws, lid, lang, "building documents")
    lang = lesson["language"]
    L = labels(ws, lang)
    explicit = kinds is not None
    kinds = kinds or [k for k in cfg["documents"]["kinds"] if k in docbuild.LESSON_KINDS]
    formats = formats or list(FORMATS)
    m = ws.load()
    asset_dir = ws.layout.deliverables / lid / "_assets"
    titles = _prereq_titles(ws, lang if lesson.get("translated_from") else None)
    out: List[Dict[str, Any]] = []
    for kind in kinds:
        if kind in docbuild.MODULE_KINDS:
            out.append({"id": "-", "kind": kind, "action": "not-applicable",
                        "reason": "a handbook covers a module: docs build --module M-.."})
            continue
        if kind not in docbuild.BUILDERS:
            raise DocError(f"unknown document kind {kind!r}; one of {', '.join(docbuild.ALL_KINDS)}")
        try:
            meta, blocks = docbuild.BUILDERS[kind](lesson, cfg, asset_dir, L, m["sources"], titles)
        except docbuild.Skip as s:
            out.append({"id": "-", "kind": kind, "action": "not-applicable", "reason": str(s),
                        "explicit": explicit})
            continue
        for fmt in formats:
            path = ws.layout.deliverables / lid / lang / f"{lid}-{kind}-v{lesson['version']}.{fmt}"
            out.append(_one(ws, cfg, L, did=dl.deliverable_id(lid, kind, lang, fmt), kind=kind, fmt=fmt, lang=lang,
                            out=path, meta=meta, blocks=blocks, lessons=[lesson], scope={"lesson_id": lid},
                            force=force, dry_run=dry_run))
    return out


def build_handbook(ws: Workspace, cfg: Dict[str, Any], module_id: str, formats: Optional[List[str]] = None,
                   lang: Optional[str] = None, force: bool = False, dry_run: bool = False) -> List[Dict[str, Any]]:
    cur = load_current(ws)
    if not cur:
        raise DocError("no curriculum imported")
    mod = next((x for x in cur["modules"] if x["id"] == module_id), None)
    if mod is None:
        raise DocError(f"{module_id} is not a module in the curriculum")
    m = ws.load()
    lessons, missing = [], []
    for l in mod["lessons"]:
        loc = lang if lang and lang != dl.lesson_language(m, l["id"]) else None
        if dl.approved_version(m, l["id"]) is None or (loc and dl.approved_version(m, l["id"], loc) is None):
            missing.append((l["id"], l["title"]))
            continue
        data, _ = ready_lesson(ws, l["id"], lang, "building a handbook")
        lessons.append(data)
    if not lessons:
        raise DocError(f"{module_id} has no approved lessons yet")
    lang = lessons[0]["language"]
    L = labels(ws, lang)
    meta, blocks = docbuild.build_handbook(mod, lessons, missing, cfg,
                                           {l["id"]: ws.layout.deliverables / l["id"] / "_assets" for l in lessons},
                                           L, m["sources"],
                                           _prereq_titles(ws, lang if lang != dl.lesson_language(m, lessons[0]["id"])
                                                          else None))
    stamp = jsonio.sha256_json([(l["id"], l["version"]) for l in lessons])[:8]
    out = []
    for fmt in formats or list(FORMATS):
        path = ws.layout.deliverables / module_id / lang / f"{module_id}-handbook-{stamp}.{fmt}"
        out.append(_one(ws, cfg, L, did=dl.deliverable_id(module_id, "handbook", lang, fmt), kind="handbook",
                        fmt=fmt, lang=lang, out=path, meta=meta, blocks=blocks, lessons=lessons,
                        scope={"module": module_id}, force=force, dry_run=dry_run))
    return out
