"""Coverage of the curriculum by the registered sources, lesson readiness,
gaps, the gathering checklist and the production plan.

Mappings (source -> topic, with strength) are made by Claude and checked by
the user; this module only counts and reports. Levels:

  strong   a primary source with enough text
  partial  supporting sources only (or a thin primary)
  thin     mentions only
  none     nothing mapped
"""
from __future__ import annotations

from typing import Any, Dict, List

from .curriculum import index, roadmap
from .registry import THIN_WORDS, usable

LEVELS = ["none", "thin", "partial", "strong"]
BLOCKING_ISSUES = {"contradiction", "outdated", "rights"}
DOC_KINDS = {"guide", "handbook", "checklist", "worksheet", "faq", "reference", "template"}


def _level(entries: List[Dict[str, Any]]) -> str:
    best = "none"
    for e in entries:
        if e["strength"] == "primary":
            lvl = "strong" if e["words"] >= THIN_WORDS else "partial"
        elif e["strength"] == "supporting":
            lvl = "partial"
        else:
            lvl = "thin"
        if LEVELS.index(lvl) > LEVELS.index(best):
            best = lvl
    return best


def topic_coverage(m: Dict[str, Any], cur: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    ix = index(cur)
    direct: Dict[str, List[Dict[str, Any]]] = {t: [] for t in ix["topics"]}
    for sid, rec in m["sources"].items():
        if not usable(rec):
            continue
        for tid, mp in rec.get("topics", {}).items():
            if tid in direct:
                direct[tid].append({"id": sid, "strength": mp["strength"], "words": rec.get("words", 0),
                                    "inherited": False})
    out: Dict[str, Dict[str, Any]] = {}
    weaker = {"primary": "supporting", "supporting": "mention", "mention": "mention"}
    for tid, info in ix["topics"].items():
        entries = list(direct[tid])
        parent = info["parent"]
        if parent:  # a source about the whole topic partly covers each subtopic
            mine = {e["id"] for e in entries}
            entries += [{**e, "strength": weaker[e["strength"]], "inherited": True}
                        for e in direct[parent] if e["id"] not in mine]
        out[tid] = {"title": info["title"], "parent": parent, "sources": entries, "level": _level(entries)}
    for tid, info in ix["topics"].items():  # a topic is at least as covered as its subtopics, up to partial
        subs = [k for k, v in ix["topics"].items() if v["parent"] == tid]
        if subs:
            sub_best = max((LEVELS.index(out[s]["level"]) for s in subs), default=0)
            lifted = min(sub_best, LEVELS.index("partial"))
            if lifted > LEVELS.index(out[tid]["level"]):
                out[tid]["level"] = LEVELS[lifted]
    return out


def _open_issues(m: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [i for i in m.get("issues", {}).values() if i["status"] == "open"]


def lesson_readiness(m: Dict[str, Any], cur: Dict[str, Any],
                     cov: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    ix = index(cur)
    issues = _open_issues(m)
    out = {}
    for lid, l in ix["lessons"].items():
        levels = {t: cov[t]["level"] for t in l["topics"] if t in cov}
        srcs = sorted({e["id"] for t in l["topics"] for e in cov.get(t, {}).get("sources", [])})
        reasons = []
        blocking = [i for i in issues if i["kind"] in BLOCKING_ISSUES and (
            lid in i.get("lessons", []) or set(i.get("topics", [])) & set(l["topics"]) or
            {r.split(":")[0] for r in i.get("refs", [])} & set(srcs))]
        if blocking:
            state = "blocked"
            reasons += [f"open {i['kind']} {i['id']}: {i['summary']}" for i in blocking]
        elif any(v == "none" for v in levels.values()):
            state = "gap"
            reasons += [f"no source for {t} {cov[t]['title']}" for t, v in levels.items() if v == "none"]
        elif all(LEVELS.index(v) >= LEVELS.index("partial") for v in levels.values()) and \
                any(v == "strong" for v in levels.values()):
            state = "ready"
        else:
            state = "partial"
            reasons += [f"{t} {cov[t]['title']} is {v}" for t, v in levels.items() if v != "strong"]
        out[lid] = {"title": l["title"], "state": state, "topics": levels, "sources": srcs, "reasons": reasons}
    return out


def gaps(m: Dict[str, Any], cur: Dict[str, Any], cov, ready) -> Dict[str, List[Any]]:
    mapped = {e["id"] for t in cov.values() for e in t["sources"] if not e["inherited"]}
    return {
        "topics_without_sources": [(t, v["title"]) for t, v in cov.items() if v["level"] == "none"],
        "thin_topics": [(t, v["title"]) for t, v in cov.items() if v["level"] == "thin"],
        "lessons_not_ready": [(k, v["title"], v["state"], v["reasons"]) for k, v in ready.items()
                              if v["state"] != "ready"],
        "unmapped_sources": [(sid, r["title"]) for sid, r in m["sources"].items()
                             if usable(r) and sid not in mapped],
        "sources_needing_action": [(sid, r["path"], r["extraction"]) for sid, r in m["sources"].items()
                                   if r["status"] == "active" and r.get("extraction") in
                                   ("needs-read-tool", "needs-transcript", "unsupported", "error")],
        "open_issues": [(i["id"], i["kind"], i["summary"]) for i in _open_issues(m)],
        "open_questions": list(cur.get("open_questions", [])),
    }


# ---------------------------------------------------------------- reports

def coverage_md(cur, cov, ready) -> str:
    ix = index(cur)
    out = [f"# Coverage: {cur['title']}", "",
           "Levels: strong (a primary source with enough text), partial (supporting only), thin (mentions), "
           "none. Mappings are proposals until you confirm them.", "",
           "## Topics", "", "| Topic | Level | Sources |", "|---|---|---|"]
    for tid in ix["topics"]:
        v = cov[tid]
        indent = "&nbsp;&nbsp;&nbsp;" if v["parent"] else ""
        srcs = ", ".join(f"{e['id']} ({e['strength'][0].upper()}{'*' if e['inherited'] else ''})" for e in v["sources"])
        out.append(f"| {indent}**{tid}** {v['title']} | {v['level']} | {srcs or '-'} |")
    out += ["", "P primary, S supporting, M mention; * inherited from the parent topic.", "",
            "## Lessons", "", "| Lesson | Readiness | Why |", "|---|---|---|"]
    for lid, r in ready.items():
        out.append(f"| **{lid}** {r['title']} | {r['state']} | {'<br>'.join(r['reasons']) or '-'} |")
    return "\n".join(out) + "\n"


def matrix_rows(cur, cov) -> List[Dict[str, str]]:
    ix = index(cur)
    sids = sorted({e["id"] for v in cov.values() for e in v["sources"]})
    rows = []
    for tid in ix["topics"]:
        row = {"topic": tid, "title": cov[tid]["title"], "level": cov[tid]["level"]}
        marks = {e["id"]: e["strength"][0].upper() + ("*" if e["inherited"] else "") for e in cov[tid]["sources"]}
        for s in sids:
            row[s] = marks.get(s, "")
        rows.append(row)
    return rows


def gaps_md(cur, g) -> str:
    out = [f"# Gaps: {cur['title']}", ""]

    def sec(title, items, fmt):
        out.extend([f"## {title} ({len(items)})", ""])
        if items:
            out.extend(fmt(x) for x in items)
        else:
            out.append("None.")
        out.append("")

    sec("Topics with no source", g["topics_without_sources"], lambda x: f"- [ ] {x[0]} {x[1]}: find or write source material")
    sec("Thinly covered topics", g["thin_topics"], lambda x: f"- [ ] {x[0]} {x[1]}: only mentioned; add a fuller source")
    sec("Lessons not ready", g["lessons_not_ready"],
        lambda x: f"- {x[0]} {x[1]} -- {x[2]}: " + "; ".join(x[3]))
    sec("Sources not mapped to any topic", g["unmapped_sources"],
        lambda x: f"- {x[0]} {x[1]}: map it, or confirm it is out of scope")
    sec("Sources that need your action", g["sources_needing_action"], lambda x: f"- [ ] {x[0]} `{x[1]}`: {x[2]}")
    sec("Open issues", g["open_issues"], lambda x: f"- [ ] {x[0]} ({x[1]}): {x[2]}")
    sec("Open questions", g["open_questions"], lambda x: f"- [ ] {x}")
    return "\n".join(out)


def checklist_md(cur, cov, ready) -> str:
    ix = index(cur)
    out = [f"# Resource-gathering checklist: {cur['title']}", "",
           "Work top to bottom (roadmap order). Tick an item when the material is in sources/ and ingested.", ""]
    for r in roadmap(cur):
        rd = ready[r["id"]]
        out.append(f"## {r['id']} {r['title']} ({rd['state']})")
        need_any = False
        for t in ix["lessons"][r["id"]]["topics"]:
            lvl = cov[t]["level"]
            if lvl in ("none", "thin"):
                need_any = True
                out.append(f"- [ ] {t} {cov[t]['title']}: {'no source yet' if lvl == 'none' else 'only mentioned'}"
                           " -- notes, a workshop recording or transcript, slides, or a handout")
            elif lvl == "partial":
                need_any = True
                out.append(f"- [ ] {t} {cov[t]['title']}: supporting material only -- a primary source "
                           "(your own explanation of it) would make the lesson reliable")
        needs = set(r.get("resource_needs") or [])
        if "template" in needs:
            out.append("- [ ] a sample or template you are happy to share (for the template deliverable)")
        if "worksheet" in needs or "quiz" in needs:
            out.append("- [ ] two or three worked examples or scenarios from your teaching (for exercises)")
        if "video" in needs:
            out.append("- [ ] any screen recording you want in the video (you record it; nothing is automated)")
        for reason in rd["reasons"]:
            if reason.startswith("open "):
                out.append(f"- [ ] resolve: {reason}")
        if not need_any and rd["state"] == "ready":
            out.append("- [x] sources in place")
        out.append("")
    return "\n".join(out)


def plan_rows(m, cur, cfg, ready) -> List[Dict[str, Any]]:
    kinds = set(cfg["documents"]["kinds"])
    langs = cfg["languages"]["enabled"]
    rows = []
    for r in roadmap(cur):
        needs = r.get("resource_needs") or []
        docs = [n for n in needs if n in DOC_KINDS and n in kinds]
        skipped = [n for n in needs if n in DOC_KINDS and n not in kinds]
        rows.append({
            "step": r["step"], "lesson": r["id"], "title": r["title"], "readiness": ready[r["id"]]["state"],
            "documents": docs, "skipped_kinds": skipped, "slides": "slides" in needs,
            "quiz": "quiz" in needs, "video": "video" in needs, "languages": langs,
            "paid_renders": (len(langs) if "video" in needs else 0),
            "prerequisites": r.get("prerequisites") or [],
        })
    return rows


def plan_md(cur, cfg, rows, phase: str) -> str:
    renders = sum(r["paid_renders"] for r in rows)
    ready_n = sum(r["readiness"] == "ready" for r in rows)
    out = [f"# Production plan: {cur['title']}", "",
           f"Phase: **{phase}**. Lessons ready for drafting: {ready_n} of {len(rows)}. "
           "This plan spends nothing and produces nothing by itself.", "",
           "| Step | Lesson | Readiness | Documents | Slides | Quiz | Video | Languages |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['step']} | **{r['lesson']}** {r['title']} | {r['readiness']} | "
                   f"{', '.join(r['documents']) or '-'} | {'yes' if r['slides'] else '-'} | "
                   f"{'yes' if r['quiz'] else '-'} | {'yes' if r['video'] else '-'} | {', '.join(r['languages'])} |")
    out += ["", "## What would cost money", "",
            f"- Avatar video renders if every planned video is made in every enabled language: **{renders}** "
            f"(at most {cfg['video']['max_seconds']} s each, {cfg['video']['resolution']}).",
            "- Each one needs the production phase and its own yes in the session it is made, with the exact "
            "request quoted. The plan's numbers are not a quote: the preflight checks the account first.",
            "- Documents, slides, quizzes, storyboards and local video composition cost nothing.", ""]
    skipped = sorted({k for r in rows for k in r["skipped_kinds"]})
    if skipped:
        out += [f"Not planned because `documents.kinds` leaves them out: {', '.join(skipped)}.", ""]
    return "\n".join(out)
