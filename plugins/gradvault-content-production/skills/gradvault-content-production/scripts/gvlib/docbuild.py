"""Approved master lesson -> a document model -> DOCX and PDF.

The model is a list of plain blocks, so one builder per document kind feeds
both renderers (docx_render, pdf_render) and the automated checks:

  {"t": "heading", "level": 1|2|3, "text": str}
  {"t": "para", "text": str, "lead": str?, "style": "lead"|"muted"|"small"?, "cites": [int]?}
  {"t": "bullets", "items": [str], "numbered": bool?}
  {"t": "checklist", "items": [str]}
  {"t": "table", "columns": [str], "rows": [[str]], "widths": [float]?}
  {"t": "callout", "title": str, "body": [str]}
  {"t": "image", "path": str, "caption": str?, "width": float (fraction of text width)}
  {"t": "lines", "count": int}                      writing space
  {"t": "fields", "items": [str]}                   "Name ____  Date ____"
  {"t": "pagebreak"}
  {"t": "sources", "items": [{"n": int, "text": str, "refs": [{"label": str, "quote": str}]}]}

Only content from the approved lesson goes in. Unverified claims never do.
Wording that is not lesson content (headings like "Common mistakes",
worksheet prompts) comes from a label set, per language (`labels()`).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import diagrams, textscan
from .env import SKILL_DIR

BUILDER_VERSION = 2
TEXT_IN = 170 / 25.4      # the width of the text on an A4 page, in inches (a Letter page's is a little wider)
LESSON_KINDS = ("guide", "checklist", "worksheet", "faq", "reference", "template")
MODULE_KINDS = ("handbook",)
ALL_KINDS = LESSON_KINDS + MODULE_KINDS
SYNTHETIC_MARK = "SYNTHETIC TEST MATERIAL - NOT REAL GUIDANCE"


class BuildError(ValueError):
    pass


class Skip(Exception):
    """This kind does not apply to this lesson (reason in args[0])."""


# ---------------------------------------------------------------- labels

def labels(lang: str, workspace_glossary: Optional[Path] = None) -> Dict[str, str]:
    """English labels ship with the skill. Another language needs a reviewed
    labels file: <workspace>/glossary/labels.<lang>.json (see the translation
    workflow); missing keys fall back to English and are reported."""
    base = json.loads((SKILL_DIR / "assets" / "labels.en.json").read_text(encoding="utf-8"))
    if lang.split("-")[0] == "en":
        return base
    path = Path(workspace_glossary or "") / f"labels.{lang}.json"
    if not path.is_file():
        raise BuildError(f"no labels for {lang}: write and have a fluent reviewer check {path} "
                         f"(copy the keys of assets/labels.en.json)")
    over = json.loads(path.read_text(encoding="utf-8"))
    return {**base, **{k: v for k, v in over.items() if isinstance(v, str) and v.strip()}}


# ---------------------------------------------------------------- helpers

def body_blocks(body: List[str]) -> List[Dict[str, Any]]:
    """Lesson body items -> paragraphs and bullet groups ('- ' lines)."""
    out: List[Dict[str, Any]] = []
    for p in body:
        if p.startswith("- "):
            if out and out[-1]["t"] == "bullets":
                out[-1]["items"].append(p[2:].strip())
            else:
                out.append({"t": "bullets", "items": [p[2:].strip()]})
        else:
            out.append({"t": "para", "text": p})
    return out


def lines_hint(text: str) -> str:
    return " ".join(text.split())


class Citer:
    """Numbers claims in order of first use, across a whole document."""

    def __init__(self, sources: Dict[str, Any], L: Optional[Dict[str, str]] = None):
        self.sources = sources
        self.L = L or {}
        self.order: List[Tuple[str, Dict[str, Any]]] = []
        self.keys: Dict[str, int] = {}

    def cite(self, lesson: Dict[str, Any], ids: List[str]) -> List[int]:
        claims = {c["id"]: c for c in lesson["claims"]}
        out = []
        for cid in ids:
            if cid not in claims:
                continue
            key = f"{lesson['id']}/{cid}"
            if key not in self.keys:
                self.order.append((key, claims[cid]))
                self.keys[key] = len(self.order)
            if self.keys[key] not in out:
                out.append(self.keys[key])
        return sorted(out)

    def label(self, ref: str) -> str:
        sid, a, b = textscan.parse_ref(ref)
        rec = self.sources.get(sid, {})
        name = Path(rec.get("path", sid)).name
        if a == b:
            return self.L.get("line_one", "{name}, line {a}").format(name=name, a=a)
        return self.L.get("line_range", "{name}, lines {a}-{b}").format(name=name, a=a, b=b)

    def block(self) -> Dict[str, Any]:
        return {"t": "sources", "items": [
            {"n": i, "text": c["text"], "refs": [{"label": self.label(r["ref"]), "quote": r["quote"]} for r in c["refs"]]}
            for i, (_, c) in enumerate(self.order, 1)]}


def _meta(kind: str, L: Dict[str, str], lesson: Dict[str, Any], cfg: Dict[str, Any], title: str,
          built_from: str) -> Dict[str, Any]:
    return {"kind": kind, "kind_label": L[kind], "title": title, "language": lesson["language"],
            "audience": lesson["audience"], "synthetic": bool(lesson.get("synthetic")),
            "lesson_id": lesson["id"], "built_from": built_from,
            "brand": cfg["brand"]["name_written"], "footer": cfg["brand"]["footer"], "page_label": L["page"]}


def _built_from(L: Dict[str, str], lesson: Dict[str, Any]) -> str:
    return L["built_from"].format(lesson=lesson["id"], version=lesson.get("version", "?"))


def _diagram_blocks(lesson: Dict[str, Any], did: str, cfg: Dict[str, Any], asset_dir: Path,
                    L: Dict[str, str]) -> List[Dict[str, Any]]:
    d = next((x for x in lesson.get("diagrams", []) if x["id"] == did), None)
    if not d:
        return []
    if diagrams.is_table(d):
        cols, rows = diagrams.as_table(d)
        return [{"t": "para", "text": d["title"], "style": "small", "lead": L["diagram"] + ":"},
                {"t": "table", "columns": cols, "rows": rows}]
    from .langsupport import RTL, base

    path = diagrams.png(d, cfg["brand"], asset_dir, rtl=base(lesson.get("language") or "en") in RTL)
    width = diagrams.size(path)[0] / diagrams.DPI / TEXT_IN  # a small diagram is not blown up
    return [{"t": "image", "path": str(path), "caption": f"{L['diagram']} {d['id']}: {d['title']}",
             "width": round(min(1.0, width), 3), "alt": " -> ".join(n["label"] for n in d["nodes"])}]


# ---------------------------------------------------------------- lesson content (shared)

def lesson_body(lesson: Dict[str, Any], cfg: Dict[str, Any], asset_dir: Path, L: Dict[str, str],
                citer: Citer, level: int = 2, prereq_titles: Optional[Dict[str, str]] = None
                ) -> List[Dict[str, Any]]:
    """The full teaching content of one lesson, as used by guides and handbooks."""
    h = lambda text, lv=level: {"t": "heading", "level": lv, "text": text}
    out: List[Dict[str, Any]] = [{"t": "para", "text": lesson["summary"], "style": "lead"},
                                 h(L["objectives"]),
                                 {"t": "bullets", "items": [o["text"] for o in lesson["objectives"]]}]
    if lesson["prerequisites"]:
        names = [f"{p} {(prereq_titles or {}).get(p, '')}".strip() for p in lesson["prerequisites"]]
        out.append({"t": "para", "lead": L["before"] + ":", "text": "; ".join(names)})
    if lesson["key_concepts"]:
        out += [h(L["key_concepts"]),
                {"t": "table", "columns": [L["term"], L["meaning"]], "widths": [0.3, 0.7],
                 "rows": [[k["term"], k["definition"]] for k in lesson["key_concepts"]],
                 "cites": citer.cite(lesson, [c for k in lesson["key_concepts"] for c in k["claims"]])}]
    for s in lesson["sections"]:
        out.append(h(s["heading"]))
        blocks = body_blocks(s["body"])
        out += blocks
        if s.get("diagram"):
            out += _diagram_blocks(lesson, s["diagram"], cfg, asset_dir, L)
        nums = citer.cite(lesson, s["claims"])
        if nums:
            out.append({"t": "para", "style": "muted", "text": f"{L['sources']}: " + ", ".join(map(str, nums))})
    if lesson["examples"]:
        out.append(h(L["examples"]))
        for e in lesson["examples"]:
            citer.cite(lesson, e["claims"])
            out.append({"t": "callout", "title": e["title"], "body": [lines_hint(b) for b in e["body"]]})
    if lesson["common_mistakes"]:
        out += [h(L["mistakes"]),
                {"t": "table", "columns": [L["mistake"], L["fix"]], "widths": [0.45, 0.55],
                 "rows": [[x["mistake"], x["fix"]] for x in lesson["common_mistakes"]],
                 "cites": citer.cite(lesson, [c for x in lesson["common_mistakes"] for c in x["claims"]])}]
    if lesson["recommendations"]:
        citer.cite(lesson, [c for r in lesson["recommendations"] for c in r["claims"]])
        out += [h(L["recommendations"]), {"t": "bullets", "items": [r["text"] for r in lesson["recommendations"]]}]
    if lesson.get("faq"):
        out.append(h(L["faq_short"]))
        for f in lesson["faq"]:
            citer.cite(lesson, f["claims"])
            out.append({"t": "para", "lead": f["q"], "text": f["a"]})
    if lesson["limitations"]:
        out += [h(L["limitations"]), {"t": "bullets", "items": list(lesson["limitations"]), "style": "muted"}]
    return out


# ---------------------------------------------------------------- kinds

def build_guide(lesson, cfg, asset_dir, L, sources, prereq_titles=None):
    citer = Citer(sources, L)
    blocks = lesson_body(lesson, cfg, asset_dir, L, citer, prereq_titles=prereq_titles)
    if cfg["documents"]["include_sources_appendix"] and citer.order:
        blocks += [{"t": "heading", "level": 2, "text": L["sources"]}, citer.block()]
    return _meta("guide", L, lesson, cfg, lesson["title"], _built_from(L, lesson)), blocks


def build_checklist(lesson, cfg, asset_dir, L, sources, prereq_titles=None):
    do = [r["text"] for r in lesson["recommendations"]] + [x["fix"] for x in lesson["common_mistakes"]]
    avoid = [x["mistake"] for x in lesson["common_mistakes"]]
    if not do and not avoid:
        raise Skip("the lesson has no recommendations or common mistakes to check against")
    blocks: List[Dict[str, Any]] = [{"t": "para", "text": L["checklist_intro"], "style": "lead"}]
    if do:
        blocks += [{"t": "heading", "level": 2, "text": L["do"]}, {"t": "checklist", "items": _dedupe(do)}]
    if avoid:
        blocks += [{"t": "heading", "level": 2, "text": L["avoid"]}, {"t": "checklist", "items": avoid}]
    blocks += [{"t": "heading", "level": 2, "text": L["can_you"]},
               {"t": "checklist", "items": [o["text"] for o in lesson["objectives"]]}]
    return _meta("checklist", L, lesson, cfg, lesson["title"], _built_from(L, lesson)), blocks


def build_worksheet(lesson, cfg, asset_dir, L, sources, prereq_titles=None):
    blocks: List[Dict[str, Any]] = [{"t": "fields", "items": [L["name"], L["date"]]},
                                    {"t": "para", "text": L["worksheet_intro"], "style": "lead"},
                                    {"t": "heading", "level": 2, "text": L["objectives"]},
                                    {"t": "bullets", "items": [o["text"] for o in lesson["objectives"]]}]
    part = 1
    if lesson["key_concepts"]:
        blocks.append({"t": "heading", "level": 2, "text": L["part"].format(n=part) + " " + L["in_your_words_h"]})
        for k in lesson["key_concepts"]:
            blocks += [{"t": "para", "text": L["in_your_words"].format(term=k["term"])}, {"t": "lines", "count": 3}]
        part += 1
    plan = next((d for d in lesson.get("diagrams", []) if d["type"] in ("process", "cycle", "hierarchy")), None)
    if plan:
        blocks += [{"t": "heading", "level": 2, "text": L["part"].format(n=part) + " " + L["plan"]},
                   {"t": "para", "text": L["plan_intro"].format(title=plan["title"])},
                   {"t": "table", "columns": [L["step"], L["prompt"], L["your_notes"]], "widths": [0.2, 0.35, 0.45],
                    "rows": [[n["label"], n.get("detail", ""), ""] for n in plan["nodes"]], "tall": True}]
        part += 1
    blocks.append({"t": "heading", "level": 2, "text": L["part"].format(n=part) + " " + L["reflect"]})
    for o in lesson["objectives"]:
        blocks += [{"t": "para", "text": o["text"]}, {"t": "lines", "count": 5}]
    if lesson["common_mistakes"]:
        blocks += [{"t": "heading", "level": 2, "text": L["check_yourself"]},
                   {"t": "checklist", "items": [L["avoided"].format(m=x["mistake"].rstrip(".")) for x in
                                                lesson["common_mistakes"]]}]
    return _meta("worksheet", L, lesson, cfg, lesson["title"], _built_from(L, lesson)), blocks


def build_faq(lesson, cfg, asset_dir, L, sources, prereq_titles=None):
    if not lesson.get("faq"):
        raise Skip("the lesson has no FAQ entries")
    citer = Citer(sources, L)
    blocks: List[Dict[str, Any]] = []
    for f in lesson["faq"]:
        nums = citer.cite(lesson, f["claims"])
        blocks += [{"t": "heading", "level": 3, "text": f["q"]}, {"t": "para", "text": f["a"], "cites": nums}]
    if cfg["documents"]["include_sources_appendix"] and citer.order:
        blocks += [{"t": "heading", "level": 2, "text": L["sources"]}, citer.block()]
    return _meta("faq", L, lesson, cfg, lesson["title"], _built_from(L, lesson)), blocks


def build_reference(lesson, cfg, asset_dir, L, sources, prereq_titles=None):
    if not (lesson["key_concepts"] or lesson.get("diagrams") or lesson["recommendations"]):
        raise Skip("the lesson has no key concepts, diagrams or recommendations to summarise")
    blocks: List[Dict[str, Any]] = [{"t": "para", "text": lesson["summary"], "style": "lead"}]
    if lesson["key_concepts"]:
        blocks += [{"t": "heading", "level": 2, "text": L["key_concepts"]},
                   {"t": "table", "columns": [L["term"], L["meaning"]], "widths": [0.3, 0.7],
                    "rows": [[k["term"], k["definition"]] for k in lesson["key_concepts"]]}]
    for d in lesson.get("diagrams", []):
        blocks.append({"t": "heading", "level": 2, "text": d["title"]})
        blocks += _diagram_blocks(lesson, d["id"], cfg, asset_dir, L)
    if lesson["recommendations"]:
        blocks += [{"t": "heading", "level": 2, "text": L["recommendations"]},
                   {"t": "bullets", "items": [r["text"] for r in lesson["recommendations"]]}]
    if lesson["common_mistakes"]:
        blocks += [{"t": "heading", "level": 2, "text": L["mistakes"]},
                   {"t": "table", "columns": [L["mistake"], L["fix"]], "widths": [0.45, 0.55],
                    "rows": [[x["mistake"], x["fix"]] for x in lesson["common_mistakes"]]}]
    return _meta("reference", L, lesson, cfg, lesson["title"], _built_from(L, lesson)), blocks


def build_template(lesson, cfg, asset_dir, L, sources, prereq_titles=None):
    plan = next((d for d in lesson.get("diagrams", []) if d["type"] in ("process", "hierarchy", "cycle")), None)
    if plan:
        parts = [(n["label"], n.get("detail", "")) for n in plan["nodes"]]
        title = plan["title"]
    elif len(lesson["sections"]) >= 2:
        parts = [(s["heading"], "") for s in lesson["sections"]]
        title = lesson["title"]
    else:
        raise Skip("the lesson has no process diagram or multi-part structure to turn into a template")
    blocks: List[Dict[str, Any]] = [{"t": "para", "text": L["template_intro"], "style": "lead"}]
    for label, detail in parts:
        blocks.append({"t": "heading", "level": 2, "text": label})
        if detail:
            blocks.append({"t": "para", "text": L["prompt_line"].format(detail=detail), "style": "muted"})
        blocks.append({"t": "lines", "count": 6})
    meta = _meta("template", L, lesson, cfg, title, _built_from(L, lesson))
    return meta, blocks


BUILDERS = {"guide": build_guide, "checklist": build_checklist, "worksheet": build_worksheet,
            "faq": build_faq, "reference": build_reference, "template": build_template}


def build_handbook(module: Dict[str, Any], lessons: List[Dict[str, Any]], missing: List[Tuple[str, str]],
                   cfg, asset_dirs: Dict[str, Path], L, sources, prereq_titles=None):
    """One module: every approved lesson as a chapter, one shared Sources list."""
    if not lessons:
        raise BuildError(f"module {module['id']} has no approved lessons yet")
    citer = Citer(sources, L)
    first = lessons[0]
    blocks: List[Dict[str, Any]] = [{"t": "heading", "level": 2, "text": L["contents"]},
                                    {"t": "bullets", "numbered": True,
                                     "items": [f"{l['id']} {l['title']}" for l in lessons]}]
    if missing:
        blocks += [{"t": "para", "style": "muted", "lead": L["not_included"] + ":",
                    "text": "; ".join(f"{i} {t}" for i, t in missing)}]
    for l in lessons:
        blocks += [{"t": "pagebreak"}, {"t": "heading", "level": 1, "text": f"{l['id']} {l['title']}"},
                   {"t": "para", "style": "small", "text": _built_from(L, l)}]
        blocks += lesson_body(l, cfg, asset_dirs[l["id"]], L, citer, level=2, prereq_titles=prereq_titles)
    if cfg["documents"]["include_sources_appendix"] and citer.order:
        blocks += [{"t": "pagebreak"}, {"t": "heading", "level": 1, "text": L["sources"]}, citer.block()]
    meta = {"kind": "handbook", "kind_label": L["handbook"], "title": module["title"],
            "language": first["language"], "audience": first["audience"],
            "synthetic": any(l.get("synthetic") for l in lessons), "lesson_id": None, "module": module["id"],
            "built_from": L["built_from_many"].format(
                lessons=", ".join(f"{l['id']} v{l.get('version', '?')}" for l in lessons)),
            "brand": cfg["brand"]["name_written"], "footer": cfg["brand"]["footer"], "page_label": L["page"]}
    return meta, blocks


def _dedupe(items: List[str]) -> List[str]:
    seen, out = set(), []
    for i in items:
        k = textscan.norm(i)
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out


# ---------------------------------------------------------------- text of a model (for checks)

def flatten(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Blocks with every group opened up (a group is kept on one page when it fits)."""
    out: List[Dict[str, Any]] = []
    for b in blocks:
        out += flatten(b["blocks"]) if b["t"] == "group" else [b]
    return out


def model_text(meta: Dict[str, Any], blocks: List[Dict[str, Any]]) -> str:
    parts = [meta["title"], meta.get("kind_label", "")]
    for b in flatten(blocks):
        t = b["t"]
        if t in ("heading",):
            parts.append(b["text"])
        elif t == "para":
            parts.append(f"{b.get('lead', '')} {b['text']}")
        elif t in ("bullets", "checklist", "fields"):
            parts += b["items"]
        elif t == "table":
            parts += b["columns"] + [c for r in b["rows"] for c in r]
        elif t == "callout":
            parts += [b["title"], *b["body"]]
        elif t == "image":
            parts.append(b.get("caption", ""))
        elif t == "sources":
            for it in b["items"]:
                parts.append(it["text"])
                parts += [f"{r['label']} {r['quote']}" for r in it["refs"]]
    return "\n".join(p for p in parts if p)
