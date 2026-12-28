"""Curriculum onboarding: outline a curriculum document, validate the
structured curriculum Claude drafts from it, store it with versions, and
derive the roadmap and the gathering checklist.

Onboarding never starts production: these functions write only
curriculum/ and reports/.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import jsonio, schemas
from .manifest import StateError, Workspace
from .policy import require_synthetic_in_development

VAGUE_VERBS = {"understand", "know", "learn", "appreciate", "be aware", "become familiar", "grasp", "realize"}
NEEDS = ["guide", "handbook", "checklist", "worksheet", "faq", "reference", "template", "slides", "video", "quiz"]


class CurriculumError(ValueError):
    pass


# ---------------------------------------------------------------- outline

def outline(ws: Workspace, sid: str) -> List[Dict[str, Any]]:
    """Headings of a registered curriculum document, each with its line in
    the extracted text, so curriculum entries can cite S-id:Ln."""
    from .registry import text_of

    m = ws.load()
    rec = m["sources"].get(sid)
    if rec is None:
        raise KeyError(sid)
    text = text_of(ws, rec)
    lines = text.splitlines()
    heads: List[Tuple[int, str]] = []
    path = ws.layout.abs(rec["path"])
    if rec.get("kind") == "docx" and path.exists():
        import docx

        for p in docx.Document(str(path)).paragraphs:
            style = (p.style.name or "") if p.style is not None else ""
            mm = re.match(r"(Heading|Title)\s*(\d*)", style)
            if mm and p.text.strip():
                heads.append((int(mm.group(2) or 0) if mm.group(1) == "Heading" else 0, p.text.strip()))
    elif rec.get("kind") == "pptx":
        heads = [(1, l.strip()) for l in lines if re.match(r"^\[Slide \d+\]", l)]
    if not heads:  # markdown headings or numbered lines
        for l in lines:
            mm = re.match(r"^(#{1,6})\s+(.*)", l)
            if mm:
                heads.append((len(mm.group(1)), mm.group(2).strip()))
            elif re.match(r"^\d+(\.\d+)*\.?\s+\S", l.strip()):
                heads.append((l.strip().split()[0].rstrip(".").count(".") + 1, l.strip()))
    out, cursor = [], 0
    for level, title in heads:
        n = None
        for i in range(cursor, len(lines)):
            if title[:60] and title[:60] in lines[i]:
                n, cursor = i + 1, i + 1
                break
        out.append({"level": level, "title": title, "ref": f"{sid}:L{n}" if n else None})
    return out


# ---------------------------------------------------------------- validation

def index(cur: Dict[str, Any]) -> Dict[str, Any]:
    topics, lessons, objectives, cats = {}, {}, {}, {}
    for c in cur.get("categories", []):
        cats[c["id"]] = c
        for t in c.get("topics", []):
            topics[t["id"]] = {"title": t["title"], "category": c["id"], "parent": None}
            for s in t.get("subtopics", []):
                topics[s["id"]] = {"title": s["title"], "category": c["id"], "parent": t["id"]}
    order = 0
    for mod in cur.get("modules", []):
        for l in mod.get("lessons", []):
            lessons[l["id"]] = {**l, "module": mod["id"], "module_title": mod["title"], "order": order}
            order += 1
            for o in l.get("objectives", []):
                objectives[o["id"]] = {**o, "lesson": l["id"]}
    return {"topics": topics, "lessons": lessons, "objectives": objectives, "categories": cats}


def check(cur: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    """(errors, warnings). Errors block import; warnings are for review."""
    errors = schemas.problems("curriculum", cur)
    if errors:
        return errors, []
    warnings: List[str] = []
    seen: Dict[str, str] = {}

    def claim(i: str, what: str):
        if i in seen:
            errors.append(f"id {i} is used twice ({seen[i]} and {what})")
        seen[i] = what

    for o in cur.get("objectives", []):
        claim(o["id"], "programme objective")
    for c in cur["categories"]:
        claim(c["id"], "category")
        for t in c["topics"]:
            claim(t["id"], "topic")
            for s in t["subtopics"]:
                claim(s["id"], "subtopic")
                if not s["id"].startswith(t["id"] + "-"):
                    errors.append(f"subtopic {s['id']} does not belong to topic {t['id']} by its id")
    for mod in cur["modules"]:
        claim(mod["id"], "module")
        for l in mod["lessons"]:
            claim(l["id"], "lesson")
            for o in l["objectives"]:
                claim(o["id"], f"objective of {l['id']}")
                if not o["id"].startswith("LO-" + l["id"][2:] + "-"):
                    errors.append(f"objective {o['id']} does not match its lesson {l['id']}")
    ix = index(cur)
    for mod in cur["modules"]:
        if mod.get("category") and mod["category"] not in ix["categories"]:
            errors.append(f"module {mod['id']} names unknown category {mod['category']}")
        for l in mod["lessons"]:
            for t in l["topics"]:
                if t not in ix["topics"]:
                    errors.append(f"lesson {l['id']} names unknown topic {t}")
            for p in l.get("prerequisites", []):
                if p == l["id"]:
                    errors.append(f"lesson {l['id']} lists itself as a prerequisite")
                elif p not in ix["lessons"]:
                    errors.append(f"lesson {l['id']} needs unknown lesson {p}")
            for o in l["objectives"]:
                first = o["text"].strip().lower()
                if any(first.startswith(v) for v in VAGUE_VERBS):
                    warnings.append(f"{o['id']}: '{o['text'][:50]}' is hard to assess; start with a "
                                    "measurable verb (explain, list, compare, outline, choose...)")
            if not l.get("resource_needs"):
                warnings.append(f"lesson {l['id']} has no resource_needs; nothing will be planned for it")
    cyc = cycle(ix["lessons"])
    if cyc:
        errors.append("prerequisites form a cycle: " + " -> ".join(cyc))
    covered = set()
    for l in ix["lessons"].values():
        for t in l["topics"]:
            covered.add(t)
            parent = ix["topics"].get(t, {}).get("parent")
            if parent:
                covered.add(parent)
    for tid, t in ix["topics"].items():
        subs = [k for k, v in ix["topics"].items() if v["parent"] == tid]
        if tid not in covered and not any(s in covered for s in subs):
            warnings.append(f"topic {tid} '{t['title']}' is taught by no lesson")
    if not cur.get("objectives"):
        warnings.append("no programme-level objectives")
    for q in cur.get("open_questions", []):
        warnings.append(f"open question for the user: {q}")
    return errors, warnings


def cycle(lessons: Dict[str, Dict[str, Any]]) -> Optional[List[str]]:
    state: Dict[str, int] = {}
    stack: List[str] = []

    def visit(n: str) -> Optional[List[str]]:
        state[n] = 1
        stack.append(n)
        for p in lessons[n].get("prerequisites", []):
            if p not in lessons:
                continue
            if state.get(p) == 1:
                return stack[stack.index(p):] + [p]
            if state.get(p) is None:
                r = visit(p)
                if r:
                    return r
        stack.pop()
        state[n] = 2
        return None

    for n in lessons:
        if state.get(n) is None:
            r = visit(n)
            if r:
                return r
    return None


def roadmap(cur: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Lessons in teachable order: prerequisites first, then module order,
    priority and id."""
    ix = index(cur)
    lessons = ix["lessons"]
    indeg = {k: 0 for k in lessons}
    users: Dict[str, List[str]] = {k: [] for k in lessons}
    for k, l in lessons.items():
        for p in l.get("prerequisites", []):
            if p in lessons:
                indeg[k] += 1
                users[p].append(k)
    key = lambda k: (lessons[k]["order"], lessons[k].get("priority", 3), k)
    ready = sorted([k for k, d in indeg.items() if d == 0], key=key)
    out, step = [], 0
    while ready:
        k = ready.pop(0)
        step += 1
        out.append({"step": step, **{f: lessons[k].get(f) for f in
                                     ("id", "title", "module", "module_title", "prerequisites", "priority",
                                      "est_minutes", "resource_needs", "topics")}})
        for u in users[k]:
            indeg[u] -= 1
            if indeg[u] == 0:
                ready.append(u)
        ready.sort(key=key)
    return out


# ---------------------------------------------------------------- storage

def load_current(ws: Workspace) -> Optional[Dict[str, Any]]:
    return jsonio.read_json(ws.layout.curriculum / "curriculum.json")


def import_file(ws: Workspace, path: str, note: str = "") -> Dict[str, Any]:
    cur = jsonio.read_json(Path(path))
    if cur is None:
        raise CurriculumError(f"{path} not found")
    errors, warnings = check(cur)
    if errors:
        raise CurriculumError("the curriculum has errors:\n  - " + "\n  - ".join(errors))
    try:
        require_synthetic_in_development(ws, "importing a curriculum", cur.get("synthetic"))
    except StateError as e:
        raise CurriculumError(str(e)) from None
    m = ws.load()
    for t in _all_refs(cur):
        sid = t.split(":")[0]
        if sid not in m["sources"]:
            raise CurriculumError(f"source reference {t} names an unknown source")
    sha = jsonio.sha256_json(cur)
    prev = m.get("curriculum") or {}
    if prev.get("sha256") == sha:
        return {"changed": False, "version": prev["version"], "warnings": warnings}
    old = load_current(ws)
    version = int(prev.get("version", 0)) + 1
    changed_lessons = diff_lessons(old, cur) if old else []
    jsonio.write_json(ws.layout.curriculum / "versions" / f"v{version}.json", cur)
    jsonio.write_json(ws.layout.curriculum / "curriculum.json", cur)
    ix = index(cur)
    with ws.transaction() as mm:
        mm["curriculum"] = {
            "version": version, "sha256": sha, "status": "draft", "title": cur["title"],
            "imported": jsonio.now(), "note": note, "approval": None,
            "topic_ids": sorted(ix["topics"]), "lesson_ids": sorted(ix["lessons"]),
            "lesson_sha256": {k: jsonio.sha256_json(_lesson_entry(v)) for k, v in ix["lessons"].items()},
            "changed_lessons": changed_lessons, "history": (prev.get("history", []) + [
                {"version": prev["version"], "sha256": prev["sha256"], "status": prev["status"]}] if prev else []),
        }
    ws.event("curriculum-import", version=version, changed_lessons=changed_lessons)
    return {"changed": True, "version": version, "warnings": warnings, "changed_lessons": changed_lessons}


def _lesson_entry(l: Dict[str, Any]) -> Dict[str, Any]:
    return {k: l.get(k) for k in ("id", "title", "topics", "objectives", "prerequisites", "resource_needs")}


def diff_lessons(old: Dict[str, Any], new: Dict[str, Any]) -> List[str]:
    a, b = index(old)["lessons"], index(new)["lessons"]
    out = []
    for k in sorted(set(a) | set(b)):
        if k not in a or k not in b or jsonio.sha256_json(_lesson_entry(a[k])) != jsonio.sha256_json(_lesson_entry(b[k])):
            out.append(k)
    return out


def _all_refs(cur: Dict[str, Any]) -> List[str]:
    out = list(cur.get("source_refs", []))
    for c in cur.get("categories", []):
        out += c.get("source_refs", [])
        for t in c.get("topics", []):
            out += t.get("source_refs", [])
            for s in t.get("subtopics", []):
                out += s.get("source_refs", [])
    for mod in cur.get("modules", []):
        for l in mod.get("lessons", []):
            out += l.get("source_refs", [])
    return out


def approve(ws: Workspace, note: str, session: Optional[str]) -> Dict[str, Any]:
    if not note.strip():
        raise CurriculumError("approval needs --note with the user's own words")
    with ws.transaction() as m:
        cur = m.get("curriculum")
        if not cur:
            raise CurriculumError("no curriculum imported yet")
        if cur["status"] == "approved":
            raise CurriculumError(f"curriculum v{cur['version']} is already approved")
        cur["status"] = "approved"
        cur["approval"] = {"note": note.strip(), "at": jsonio.now(), "session": session}
    ws.event("curriculum-approve", version=cur["version"])
    return cur


# ---------------------------------------------------------------- rendering

def render_md(cur: Dict[str, Any], meta: Optional[Dict[str, Any]] = None) -> str:
    status = f"v{meta['version']} ({meta['status']})" if meta else "not imported"
    out = [f"# {cur['title']}", "", f"Curriculum {status}." +
           (" SYNTHETIC: test material only." if cur.get("synthetic") else ""), ""]
    if cur.get("audience"):
        out += [f"Audience: {cur['audience']}", ""]
    if cur.get("objectives"):
        out += ["## Programme objectives", ""] + [f"- **{o['id']}** {o['text']}" for o in cur["objectives"]] + [""]
    out += ["## Categories and topics", ""]
    for c in cur["categories"]:
        out.append(f"### {c['id']} {c['title']}")
        for t in c["topics"]:
            out.append(f"- **{t['id']}** {t['title']}")
            for s in t["subtopics"]:
                out.append(f"  - {s['id']} {s['title']}")
        out.append("")
    out += ["## Modules and lessons", ""]
    for mod in cur["modules"]:
        out += [f"### {mod['id']} {mod['title']}", "", "| Lesson | Objectives | Topics | Needs | Prerequisites |",
                "|---|---|---|---|---|"]
        for l in mod["lessons"]:
            objs = "<br>".join(f"{o['id']}: {o['text']}" for o in l["objectives"])
            out.append(f"| **{l['id']}** {l['title']} | {objs} | {', '.join(l['topics'])} | "
                       f"{', '.join(l.get('resource_needs', []))} | {', '.join(l.get('prerequisites', [])) or '-'} |")
        out.append("")
    if cur.get("assumptions"):
        out += ["## Assumptions", ""] + [f"- {a}" for a in cur["assumptions"]] + [""]
    if cur.get("open_questions"):
        out += ["## Open questions for you", ""] + [f"- [ ] {q}" for q in cur["open_questions"]] + [""]
    return "\n".join(out)


def render_roadmap(cur: Dict[str, Any]) -> str:
    rows = roadmap(cur)
    out = [f"# Preliminary roadmap: {cur['title']}", "",
           "Teaching order from the prerequisites, then module order and priority. Preliminary: it changes "
           "as sources are gathered and coverage is known. Nothing is produced from it without your approval.", "",
           "| Step | Lesson | Module | Prerequisites | Priority | Minutes | Planned resources |",
           "|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['step']} | **{r['id']}** {r['title']} | {r['module']} | "
                   f"{', '.join(r['prerequisites'] or []) or '-'} | {r.get('priority') or '-'} | "
                   f"{r.get('est_minutes') or '-'} | {', '.join(r.get('resource_needs') or [])} |")
    return "\n".join(out) + "\n"
