"""Approved assessment -> student copy, answer key (DOCX/PDF) and a CSV
item bank, recorded as deliverables.

A CSV cell that starts with = + - @ (or a tab or carriage return) gets a
leading apostrophe, so a spreadsheet shows it as text instead of running
it as a formula.

The student copy never carries answers: after writing it, the text read
back out of the file is searched for every model answer and explanation
(any that also appear in a question or option are exempt).
"""
from __future__ import annotations

import csv
import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import assess as asmt
from . import deliverables as dl
from . import docbuild, docqa, jsonio, watermark
from .documents import CONFIG_SECTIONS, DocError, _write, labels, ready_lesson
from .manifest import Workspace

BUILDER_VERSION = 1
KINDS = ("quiz", "answer-key", "item-bank")
FORMATS = {"quiz": ("docx", "pdf"), "answer-key": ("docx", "pdf"), "item-bank": ("csv",)}
CSV_COLUMNS = ["id", "type", "objective", "difficulty", "points", "scenario", "stem", "option_a", "option_b",
               "option_c", "option_d", "option_e", "option_f", "answer", "model_answer", "rubric", "explanation",
               "claims", "sources"]


def _answer_text(it: Dict[str, Any], L: Dict[str, str]) -> str:
    if it["type"] == "mcq":
        opts = {o["id"]: o["text"] for o in it["options"]}
        return "; ".join(f"{a}. {opts[a]}" for a in it["answer"])
    if it["type"] == "true_false":
        return L["true"] if it["answer"] else L["false"]
    if it["type"] in ("short_answer", "scenario"):
        return it["model_answer"]
    return L["no_key"]


def _lead(n: int, it: Dict[str, Any], L: Dict[str, str]) -> str:
    pts = it.get("points")
    tail = f" ({pts:g} {L['point'] if pts == 1 else L['points']})" if pts is not None else ""
    return L["question_n"].format(n=n) + tail


def student_blocks(a: Dict[str, Any], L: Dict[str, str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = [{"t": "fields", "items": [L["name"], L["date"]]}]
    if a.get("instructions"):
        out.append({"t": "para", "text": a["instructions"], "style": "lead"})
    for n, it in enumerate(a["items"], 1):
        q: List[Dict[str, Any]] = [{"t": "heading", "level": 3, "text": _lead(n, it, L)}]
        if it.get("scenario"):
            q.append({"t": "callout", "title": L["scenario"], "body": [it["scenario"]]})
        q.append({"t": "para", "text": it["stem"]})
        if it["type"] == "mcq":
            hint = L["tick_all"] if len(it["answer"]) > 1 else L["circle_one"]
            q += [{"t": "para", "text": hint, "style": "muted"},
                  {"t": "checklist", "items": [f"{o['id']}. {o['text']}" for o in it["options"]]}]
        elif it["type"] == "true_false":
            q += [{"t": "checklist", "items": [L["true"], L["false"]]}]
        else:
            q.append({"t": "lines", "count": 5 if it["type"] == "reflection" else 4})
        out.append({"t": "group", "blocks": q})
    return out


def key_blocks(a: Dict[str, Any], lesson: Dict[str, Any], L: Dict[str, str], sources: Dict[str, Any],
               appendix: bool) -> List[Dict[str, Any]]:
    citer = docbuild.Citer(sources, L)
    objectives = {o["id"]: o["text"] for o in lesson["objectives"]}
    out: List[Dict[str, Any]] = []
    for n, it in enumerate(a["items"], 1):
        q: List[Dict[str, Any]] = [{"t": "heading", "level": 3, "text": _lead(n, it, L)}]
        if it.get("scenario"):
            q.append({"t": "para", "lead": L["scenario"] + ":", "text": it["scenario"]})
        q.append({"t": "para", "text": it["stem"]})
        q.append({"t": "para", "lead": (L["model_answer"] if it["type"] in ("short_answer", "scenario")
                                          else L["answer"]) + ":", "text": _answer_text(it, L)})
        if it.get("rubric"):
            q += [{"t": "para", "text": L["rubric"] + ":", "style": "small"},
                  {"t": "bullets", "items": list(it["rubric"])}]
        if it.get("guidance"):
            q.append({"t": "para", "lead": L["guidance"] + ":", "text": it["guidance"]})
        if it.get("explanation"):
            q.append({"t": "para", "lead": L["explanation"] + ":", "text": it["explanation"]})
        nums = citer.cite(lesson, it.get("claims", []))
        tail = f" \u00b7 {L['sources']}: {', '.join(map(str, nums))}" if nums else ""
        q.append({"t": "para", "style": "muted",
                  "text": f"{L['objective']} {it['objective']}: {objectives.get(it['objective'], '')}{tail}"})
        out.append({"t": "group", "blocks": q})
    if appendix and citer.order:
        out += [{"t": "heading", "level": 2, "text": L["sources"]}, citer.block()]
    return out


FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def cell(value: Any) -> Any:
    """A CSV cell a spreadsheet will show as text: one starting with = + - @
    (or a tab or carriage return) would be run as a formula, so it gets a
    leading apostrophe, which spreadsheets hide."""
    if isinstance(value, str) and value.lstrip(" ").startswith(FORMULA_START):
        return "'" + value
    return value


def uncell(value: str) -> str:
    """The text a cell was written from (cell() undone)."""
    return value[1:] if value.startswith("'") and value[1:].lstrip(" ").startswith(FORMULA_START) else value


def item_bank(a: Dict[str, Any], lesson: Dict[str, Any], L: Dict[str, str], sources: Dict[str, Any]) -> str:
    citer = docbuild.Citer(sources, L)
    claims = {c["id"]: c for c in lesson["claims"]}
    cols = CSV_COLUMNS + (["synthetic"] if lesson.get("synthetic") else [])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for it in a["items"]:
        row = {k: "" for k in cols}
        if lesson.get("synthetic"):
            row["synthetic"] = docbuild.SYNTHETIC_MARK
        row.update(id=it["id"], type=it["type"], objective=it["objective"], difficulty=it.get("difficulty", ""),
                   points=it.get("points", ""), scenario=it.get("scenario", ""), stem=it["stem"],
                   model_answer=it.get("model_answer", it.get("guidance", "")),
                   rubric=" | ".join(it.get("rubric", [])), explanation=it.get("explanation", ""),
                   claims=" ".join(it.get("claims", [])),
                   sources=" | ".join(citer.label(r["ref"]) for c in it.get("claims", []) for r in claims[c]["refs"]))
        for o in it.get("options", []):
            row[f"option_{o['id']}"] = o["text"]
        if it["type"] == "mcq":
            row["answer"] = ",".join(it["answer"])
        elif it["type"] == "true_false":
            row["answer"] = "true" if it["answer"] else "false"
        w.writerow({k: cell(v) for k, v in row.items()})
    return buf.getvalue()


def csv_problems(text: str, a: Dict[str, Any], lesson: Dict[str, Any]) -> List[str]:
    """The CSV's own checks: one row per item, every question present, the
    synthetic column if and only if the lesson is synthetic, nothing unverified."""
    rows = list(csv.DictReader(io.StringIO(text)))
    out = []
    if len(rows) != len(a["items"]):
        out.append(f"{len(rows)} rows for {len(a['items'])} items")
    if [uncell(r.get("stem") or "") for r in rows] != [it["stem"] for it in a["items"]]:
        out.append("the questions in the CSV differ from the assessment")
    risky = [f"{r.get('id')}.{k}" for r in rows for k, v in r.items() if isinstance(v, str) and k != "synthetic"
             and v.lstrip(" ").startswith(FORMULA_START)]
    if risky:
        out.append(f"cell(s) a spreadsheet would run as a formula: {', '.join(risky[:5])}")
    marked = all(r.get("synthetic") == docbuild.SYNTHETIC_MARK for r in rows) and rows
    if bool(lesson.get("synthetic")) != bool(marked):
        out.append("the synthetic marker column is wrong")
    flat = docqa.squash(text)
    for u in lesson.get("unverified_claims", []):
        if len(docqa.squash(u["text"])) > 20 and docqa.squash(u["text"]) in flat:
            out.append(f"an unverified claim is in the CSV: \"{u['text'][:50]}\"")
    return out


def _leaks(text: str, a: Dict[str, Any]) -> List[str]:
    flat = docqa.squash(text)
    out = []
    for it in a["items"]:
        visible = docqa.squash(" ".join([it["stem"], it.get("scenario", "")] + [o["text"] for o in it.get("options", [])]))
        for secret in (it.get("model_answer", ""), it.get("explanation", ""), *it.get("rubric", [])):
            k = docqa.squash(secret)
            if len(k) > 12 and k in flat and k not in visible:
                out.append(f"{it['id']}: the student copy shows part of the answer key: \"{secret[:50]}\"")
    return out


def build(ws: Workspace, cfg: Dict[str, Any], lid: str, kinds: Optional[List[str]] = None,
          formats: Optional[List[str]] = None, force: bool = False, dry_run: bool = False,
          lang: Optional[str] = None) -> List[Dict[str, Any]]:
    try:
        a, avrec = asmt.load(ws, lid, approved_only=True)
    except asmt.AssessError as e:
        raise DocError(str(e)) from None
    lesson, _ = ready_lesson(ws, lid, None, "building assessments")
    reasons = asmt.staleness(ws, lid, a["version"])
    if reasons:
        raise DocError(f"the {lid} assessment v{a['version']} is outdated; revise it and have it re-approved:\n  - "
                       + "\n  - ".join(reasons))
    errors, _ = asmt.check(ws, a, cfg)
    if errors:
        raise DocError(f"the {lid} assessment no longer checks out:\n  - " + "\n  - ".join(errors))
    translations: List[Dict[str, Any]] = []
    if lang and lang != a["language"]:
        from . import translation as tr

        try:
            loc, lrec = tr.ready(ws, cfg, "assessment", lid, lang, a["version"])
        except tr.TranslationError as e:
            raise DocError(str(e)) from None
        lesson, _ = ready_lesson(ws, lid, lang, "building assessments")
        if loc["lesson_version"] != lesson["version"]:
            raise DocError(f"the {lang} assessment is written from {lid} v{loc['lesson_version']}, but the approved "
                           f"{lang} lesson is v{lesson['version']}")
        a = loc
        translations.append(tr.entry(lrec))
    lang = a["language"]
    L = labels(ws, lang)
    sources = ws.load()["sources"]
    stamp = L["built_from_assessment"].format(lesson=lid, version=lesson["version"], assessment=a["version"])
    base_meta = {"language": lang, "audience": lesson["audience"], "synthetic": bool(lesson.get("synthetic")),
                 "lesson_id": lid, "built_from": stamp, "brand": cfg["brand"]["name_written"],
                 "footer": cfg["brand"]["footer"], "title": a["title"], "page_label": L["page"]}
    extra_record = {"assessment": {"lesson_id": lid, "version": a["version"], "sha256": avrec["sha256"]},
                    **({"translations": translations} if translations else {})}
    extra_inputs = {"assessment": avrec["sha256"], "labels": jsonio.sha256_json(L)}
    out: List[Dict[str, Any]] = []
    for kind in kinds or list(KINDS):
        if kind not in KINDS:
            raise DocError(f"unknown assessment output {kind!r}; one of {', '.join(KINDS)}")
        if kind == "item-bank":
            meta = {**base_meta, "kind": kind, "kind_label": L["item_bank"]}
            text = item_bank(a, lesson, L, sources)
            blocks = [{"t": "para", "text": it["stem"]} for it in a["items"]]
        else:
            label = L["quiz"] if kind == "quiz" else L["answer_key"]
            meta = {**base_meta, "kind": kind, "kind_label": label}
            blocks = student_blocks(a, L) if kind == "quiz" else \
                key_blocks(a, lesson, L, sources, cfg["documents"]["include_sources_appendix"])
        for fmt in [f for f in (formats or FORMATS[kind]) if f in FORMATS[kind]]:
            path = ws.layout.deliverables / lid / lang / f"{lid}-{kind}-v{lesson['version']}-a{a['version']}.{fmt}"

            def writer(p: Path, fmt=fmt, meta=meta, blocks=blocks, kind=kind) -> Dict[str, Any]:
                if fmt == "csv":
                    jsonio.write_text(p, "\ufeff" + text)  # BOM: spreadsheets read it as UTF-8
                    return {"engine": "csv", "warnings": [], "pages": None,
                            "text": p.read_text(encoding="utf-8-sig")}
                w = _write(fmt, meta, blocks, cfg, L, p)
                if kind == "quiz":
                    w["problems"] = list(w.get("problems", [])) + _leaks(w["text"], a)
                return w

            out.append(dl.build_one(
                ws, cfg, family="assessments", builder_version=BUILDER_VERSION,
                did=dl.deliverable_id(lid, kind, lang, fmt), kind=kind, fmt=fmt, lang=lang, out=path, meta=meta,
                blocks=blocks, lessons=[lesson], scope={"lesson_id": lid}, force=force, dry_run=dry_run,
                config_sections=watermark.sections(cfg, *CONFIG_SECTIONS, "assessments"), extra_inputs=extra_inputs,
                writer=writer,
                extra_record=extra_record, check=(lambda t: csv_problems(t, a, lesson)) if fmt == "csv" else None))
    return out
