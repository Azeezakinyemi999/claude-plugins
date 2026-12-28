"""ingest, sources, issues, inventory."""
from __future__ import annotations

import csv
import io

from . import UserError, context, csv_safe, emit, guard, say

ISSUE_KINDS = ["contradiction", "outdated", "gap", "question", "duplicate", "quality", "rights"]


def register(sub):
    p = sub.add_parser("ingest", help="register or refresh source files (incremental; originals untouched)")
    p.add_argument("paths", nargs="+", help="files or folders")
    p.add_argument("--origin", help="where they came from (Drive or YouTube URL), for provenance")
    p.add_argument("--copy", action="store_true", help="snapshot outside files into sources/ first")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_ingest)

    p = sub.add_parser("sources", help="list, inspect, map and maintain registered sources")
    p.add_argument("action", choices=["list", "show", "text", "attach-text", "map", "unmap", "supersede", "check"])
    p.add_argument("id", nargs="?")
    p.add_argument("--lines", help="for text: e.g. 10-40")
    p.add_argument("--file", help="for attach-text: the text file")
    p.add_argument("--method", choices=["read-tool", "transcript"], default="read-tool")
    p.add_argument("--topic", help="for map/unmap: topic or subtopic id")
    p.add_argument("--strength", choices=["primary", "supporting", "mention"], default="supporting")
    p.add_argument("--by", help="for supersede: the newer source id")
    p.add_argument("--note", default="")
    p.add_argument("--status", help="for list: filter by status or extraction")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_sources)

    p = sub.add_parser("issues", help="track contradictions, outdated statements, gaps and questions")
    p.add_argument("action", choices=["add", "list", "resolve"])
    p.add_argument("id", nargs="?")
    p.add_argument("--kind", choices=ISSUE_KINDS)
    p.add_argument("--summary")
    p.add_argument("--ref", action="append", default=[], help="S-id:L12-L18 (repeatable)")
    p.add_argument("--topic", action="append", default=[])
    p.add_argument("--lesson", action="append", default=[])
    p.add_argument("--note", help="for resolve: the user's decision, in their words")
    p.add_argument("--status", choices=["resolved", "wontfix"], default="resolved")
    p.add_argument("--open", action="store_true", help="for list: open issues only")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_issues)

    p = sub.add_parser("inventory", help="resource inventory (reports/inventory.md and .csv)")
    p.add_argument("--write", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_inventory)


@guard
def cmd_ingest(a):
    from .. import registry

    c = context(a)
    res = registry.ingest(c.ws, a.paths, origin=a.origin, copy=a.copy, dry_run=a.dry_run)
    if a.json:   # the report is written either way; --json only changes what is printed
        if not a.dry_run:
            res["report"] = _write_ingest_report(c, res)
        emit(res, True)
        return 0
    for r in res["rows"]:
        extra = []
        if r.get("extraction") and r["extraction"] != "ok":
            extra.append(r["extraction"])
        if r.get("of"):
            extra.append(f"same bytes as {r['of']}")
        if r.get("near_duplicates"):
            extra.append("near-duplicate of " + ", ".join(r["near_duplicates"]))
        fl = r.get("flags") or {}
        if fl.get("dated") or fl.get("time_sensitive"):
            extra.append(f"review: {fl.get('dated', 0)} dated, {fl.get('time_sensitive', 0)} time-sensitive line(s)")
        print(f"{r['action']:<10} {r['id']}  {r['path']}" + (f"  ({'; '.join(extra)})" if extra else ""))
    counts = ", ".join(f"{k} {v}" for k, v in sorted(res["counts"].items())) or "nothing to do"
    print(("dry run: " if a.dry_run else "") + counts)
    if not a.dry_run:
        print(f"report: {_write_ingest_report(c, res)}")


def _write_ingest_report(c, res) -> str:
    from .. import jsonio

    t = jsonio.now()
    lines = [f"# Ingest report {t}", "", "| Action | Source | Path | Notes |", "|---|---|---|---|"]
    m = c.ws.load()
    for r in res["rows"]:
        if r["action"] == "unchanged":
            continue
        rec = m["sources"].get(r["id"], {})
        notes = []
        if rec.get("extraction") not in (None, "ok", "skipped"):
            notes.append(f"{rec['extraction']}: {rec.get('note', '')}")
        if r.get("of"):
            notes.append(f"byte-identical to {r['of']}")
        if r.get("near_duplicates"):
            notes.append("near-duplicate of " + ", ".join(r["near_duplicates"]))
        for f in (rec.get("flag_lines") or {}).get("dated", [])[:3]:
            notes.append(f"dated L{f['line']}: {f['text'][:70]}")
        for f in (rec.get("flag_lines") or {}).get("time_sensitive", [])[:3]:
            notes.append(f"time-sensitive L{f['line']} ({f['cue']}): {f['text'][:70]}")
        lines.append(f"| {r['action']} | {r['id']} | `{r['path']}` | {'<br>'.join(n.replace('|', '/') for n in notes)} |")
    lines += ["", "Unchanged files are omitted. Dated and time-sensitive lines are prompts for review, "
              "not findings: confirm each against a current source before it reaches a lesson.", ""]
    path = c.layout.reports / f"ingest-{t[:19].replace(':', '')}.md"
    jsonio.write_text(path, "\n".join(lines))
    return c.layout.rel(path)


@guard
def cmd_sources(a):
    from .. import registry, textscan

    c = context(a)
    m = c.ws.load()
    if a.action == "list":
        rows = [r for r in m["sources"].values()
                if not a.status or a.status in (r["status"], r.get("extraction"))]
        if a.json:
            emit(rows, True)
            return 0
        for r in sorted(rows, key=lambda r: r["path"]):
            topics = len(r.get("topics", {}))
            print(f"{r['id']}  {r['status']:<10} {r.get('extraction', ''):<15} {r.get('words', 0):>6}w "
                  f"{topics:>2}t  {r['path']}")
        print(f"{len(rows)} source(s)")
        return 0
    if a.action == "check":
        res = registry.check(c.ws)
        for r in res:
            print(f"{r['state']:<8} {r['id']}  {r['path']}")
        print("all registered files match their recorded hashes" if not res
              else f"{len(res)} file(s) changed or missing: run `gv.py ingest` on their folder to refresh")
        return 1 if res else 0
    if not a.id:
        raise UserError(f"sources {a.action} needs a source id")
    rec = m["sources"].get(a.id)
    if rec is None:
        raise UserError(f"no source {a.id}")
    if a.action == "show":
        emit(rec, True)
    elif a.action == "text":
        text = registry.text_of(c.ws, rec)
        lo, hi = 1, None
        if a.lines:
            parts = a.lines.split("-")
            lo, hi = int(parts[0]), int(parts[-1])
        print(textscan.numbered(text, lo, hi))
    elif a.action == "attach-text":
        if not a.file:
            raise UserError("attach-text needs --file")
        registry.attach_text(c.ws, a.id, a.file, a.method)
        print(f"{a.id}: text attached ({a.method})")
    elif a.action in ("map", "unmap"):
        if not a.topic:
            raise UserError(f"{a.action} needs --topic")
        registry.map_topic(c.ws, a.id, a.topic, a.strength, a.note, remove=a.action == "unmap")
        print(f"{a.id} {'unmapped from' if a.action == 'unmap' else f'mapped ({a.strength}) to'} {a.topic}")
    elif a.action == "supersede":
        if not a.by:
            raise UserError("supersede needs --by NEWER_ID")
        registry.supersede(c.ws, a.id, a.by, a.note)
        print(f"{a.id} superseded by {a.by}")


@guard
def cmd_issues(a):
    from .. import jsonio, textscan

    c = context(a)
    if a.action == "add":
        if not (a.kind and a.summary):
            raise UserError("issues add needs --kind and --summary")
        m = c.ws.load()
        for ref in a.ref:
            sid, lo, hi = textscan.parse_ref(ref)
            if sid not in m["sources"]:
                raise UserError(f"{ref}: unknown source {sid}")
        iid = jsonio.new_id("I")
        with c.ws.transaction() as mm:
            mm["issues"][iid] = {"id": iid, "kind": a.kind, "summary": a.summary, "refs": a.ref,
                                 "topics": a.topic, "lessons": a.lesson, "status": "open",
                                 "created": jsonio.now(), "resolution": None}
        c.ws.event("issue", id=iid, kind=a.kind)
        print(f"{iid} opened ({a.kind})")
        return 0
    if a.action == "resolve":
        if not (a.id and a.note):
            raise UserError("issues resolve needs an id and --note with the user's decision")
        with c.ws.transaction() as mm:
            rec = mm["issues"].get(a.id)
            if not rec:
                raise UserError(f"no issue {a.id}")
            rec["status"] = a.status
            rec["resolution"] = {"note": a.note, "at": jsonio.now()}
        c.ws.event("issue-resolved", id=a.id, status=a.status)
        print(f"{a.id} {a.status}")
        return 0
    rows = [r for r in c.ws.load()["issues"].values() if not a.open or r["status"] == "open"]
    if a.json:
        emit(rows, True)
        return 0
    for r in sorted(rows, key=lambda r: r["created"]):
        print(f"{r['id']}  {r['status']:<8} {r['kind']:<13} {r['summary'][:70]}  {' '.join(r['refs'])}")
    print(f"{len(rows)} issue(s)")


def inventory_rows(m):
    rows = []
    for r in sorted(m["sources"].values(), key=lambda r: r["path"]):
        rows.append({
            "id": r["id"], "title": r.get("title", ""), "path": r["path"], "kind": r.get("kind", ""),
            "status": r["status"], "extraction": r.get("extraction", ""), "words": r.get("words", 0),
            "topics": ";".join(sorted(r.get("topics", {}))),
            "dated_lines": r.get("flags", {}).get("dated", 0),
            "time_sensitive_lines": r.get("flags", {}).get("time_sensitive", 0),
            "duplicate_of": r.get("duplicate_of") or "",
            "near_duplicates": ";".join(x["id"] for x in r.get("near_duplicates", [])),
            "origin": r.get("origin") or "", "sha256": r.get("sha256", "")[:12],
        })
    return rows


@guard
def cmd_inventory(a):
    from .. import jsonio

    c = context(a)
    m = c.ws.load()
    rows = inventory_rows(m)
    by_status = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    unmapped = [r for r in rows if r["status"] == "active" and not r["topics"]]
    needs = [r for r in rows if r["extraction"] in ("needs-read-tool", "needs-transcript", "unsupported", "error")]
    md = [f"# Resource inventory", "", f"Generated {jsonio.now()} from the manifest.", "",
          "Totals: " + (", ".join(f"{k} {v}" for k, v in sorted(by_status.items())) or "no sources"), "",
          "| Id | Title | Kind | Status | Extraction | Words | Topics | Review lines | Path |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        review = r["dated_lines"] + r["time_sensitive_lines"]
        md.append(f"| {r['id']} | {r['title'][:50].replace('|', '/')} | {r['kind']} | {r['status']} | "
                  f"{r['extraction']} | {r['words']} | {r['topics'].count(';') + 1 if r['topics'] else 0} | "
                  f"{review} | `{r['path']}` |")
    if unmapped:
        md += ["", f"## Not mapped to any topic ({len(unmapped)})", ""] + [f"- {r['id']} {r['title']}" for r in unmapped]
    if needs:
        md += ["", f"## Needs your action ({len(needs)})", ""] + \
              [f"- {r['id']} `{r['path']}`: {r['extraction']}" for r in needs]
    text = "\n".join(md) + "\n"
    if a.write:
        jsonio.write_text(c.layout.reports / "inventory.md", text)
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()) if rows else ["id"])
        w.writeheader()
        w.writerows(csv_safe(r) for r in rows)
        jsonio.write_text(c.layout.reports / "inventory.csv", buf.getvalue())
        say(a, f"wrote reports/inventory.md and reports/inventory.csv ({len(rows)} sources)")
    if a.json:
        emit(rows, True)
    elif not a.write:
        print(text)
