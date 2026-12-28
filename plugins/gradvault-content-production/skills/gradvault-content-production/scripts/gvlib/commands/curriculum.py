"""curriculum, coverage, gaps, plan, demo."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from . import UserError, context, csv_safe, emit, guard, say


def register(sub):
    p = sub.add_parser("curriculum", help="onboard a curriculum: outline, validate, import, render, approve")
    p.add_argument("action", choices=["outline", "validate", "import", "show", "render", "approve"])
    p.add_argument("target", nargs="?", help="outline: source id; validate/import: curriculum JSON file")
    p.add_argument("--note", default="", help="import: what changed; approve: the user's words")
    p.add_argument("--session", help="approve: ${CLAUDE_SESSION_ID}")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_curriculum)

    p = sub.add_parser("coverage", help="coverage matrix and lesson readiness")
    p.add_argument("--write", action="store_true", help="write reports/coverage.md and coverage-matrix.csv")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_coverage)

    p = sub.add_parser("gaps", help="educational gap analysis and the gathering checklist")
    p.add_argument("--write", action="store_true", help="write reports/gaps.md and curriculum/gathering-checklist.md")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_gaps)

    p = sub.add_parser("plan", help="production plan (spends nothing)")
    p.add_argument("--write", action="store_true", help="write reports/production-plan.md")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_plan)

    p = sub.add_parser("demo", help="build a synthetic workspace to try every mode (development only)")
    p.add_argument("dir")
    p.add_argument("--stage", choices=["sources", "curriculum", "mapped", "lesson", "assessment", "video",
                                       "translate"],
                   default="mapped",
                   help="how far to build: lesson also saves and approves the synthetic L-01-01; translate adds "
                        "the assessment, the video setup and approved French and Spanish translations")
    p.add_argument("--no-activate", action="store_true")
    p.set_defaults(fn=cmd_demo)


def _need_curriculum(c):
    from ..curriculum import load_current

    cur = load_current(c.ws)
    meta = c.ws.load().get("curriculum")
    if not cur or not meta:
        raise UserError("no curriculum yet: onboard one with `gv.py curriculum import FILE.json`")
    return cur, meta


@guard
def cmd_curriculum(a):
    from .. import curriculum as cu, jsonio

    c = context(a)
    if a.action == "outline":
        if not a.target:
            raise UserError("outline needs the source id of the curriculum document")
        rows = cu.outline(c.ws, a.target)
        if a.json:
            emit(rows, True)
        else:
            for r in rows:
                print(f"{'  ' * max(0, r['level'] - 1)}{r['title']}   [{r['ref'] or 'no line'}]")
        return 0
    if a.action == "validate":
        if not a.target:
            raise UserError("validate needs a curriculum JSON file")
        data = jsonio.read_json(Path(a.target))
        if data is None:
            raise UserError(f"{a.target} not found")
        errors, warnings = cu.check(data)
        for e in errors:
            print(f"ERROR {e}")
        for w in warnings:
            print(f"WARN  {w}")
        print("OK" if not errors else f"{len(errors)} error(s)")
        return 1 if errors else 0
    if a.action == "import":
        if not a.target:
            raise UserError("import needs a curriculum JSON file")
        try:
            res = cu.import_file(c.ws, a.target, a.note)
        except cu.CurriculumError as e:
            raise UserError(str(e)) from None
        for w in res["warnings"]:
            print(f"WARN  {w}")
        if not res["changed"]:
            print(f"unchanged: curriculum v{res['version']} is identical")
            return 0
        print(f"curriculum v{res['version']} imported as draft")
        if res.get("changed_lessons"):
            print("lessons changed since the previous version: " + ", ".join(res["changed_lessons"]))
        _render_all(c)
        return 0
    if a.action == "approve":
        try:
            meta = cu.approve(c.ws, a.note, a.session)
        except cu.CurriculumError as e:
            raise UserError(str(e)) from None
        print(f"curriculum v{meta['version']} approved")
        _render_all(c)
        return 0
    cur, meta = _need_curriculum(c)
    if a.action == "show":
        emit({"meta": meta, "curriculum": cur} if a.json else cu.render_md(cur, meta), a.json)
        return 0
    _render_all(c)


def _render_all(c):
    from .. import curriculum as cu, jsonio

    cur, meta = _need_curriculum(c)
    d = c.layout.curriculum
    jsonio.write_text(d / "curriculum.md", cu.render_md(cur, meta))
    jsonio.write_text(d / "roadmap.md", cu.render_roadmap(cur))
    print("wrote curriculum/curriculum.md and curriculum/roadmap.md")


def _analysis(c):
    from .. import coverage as cv

    cur, meta = _need_curriculum(c)
    m = c.ws.load()
    cov = cv.topic_coverage(m, cur)
    ready = cv.lesson_readiness(m, cur, cov)
    return cur, meta, m, cov, ready


@guard
def cmd_coverage(a):
    from .. import coverage as cv, jsonio

    c = context(a)
    cur, meta, m, cov, ready = _analysis(c)
    md = cv.coverage_md(cur, cov, ready)
    if a.write:
        jsonio.write_text(c.layout.reports / "coverage.md", md)
        rows = cv.matrix_rows(cur, cov)
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(csv_safe(r) for r in rows)
        jsonio.write_text(c.layout.reports / "coverage-matrix.csv", buf.getvalue())
        counts = {}
        for r in ready.values():
            counts[r["state"]] = counts.get(r["state"], 0) + 1
        say(a, "wrote reports/coverage.md and reports/coverage-matrix.csv; lessons: " +
            ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    if a.json:
        emit({"topics": cov, "lessons": ready}, True)
    elif not a.write:
        print(md)


@guard
def cmd_gaps(a):
    from .. import coverage as cv, jsonio

    c = context(a)
    cur, meta, m, cov, ready = _analysis(c)
    g = cv.gaps(m, cur, cov, ready)
    md = cv.gaps_md(cur, g)
    if a.write:
        jsonio.write_text(c.layout.reports / "gaps.md", md)
        jsonio.write_text(c.layout.curriculum / "gathering-checklist.md", cv.checklist_md(cur, cov, ready))
        say(a, f"wrote reports/gaps.md and curriculum/gathering-checklist.md "
               f"({len(g['topics_without_sources'])} topic(s) without sources, "
               f"{len(g['lessons_not_ready'])} lesson(s) not ready)")
    if a.json:
        emit(g, True)
    elif not a.write:
        print(md)


@guard
def cmd_plan(a):
    from .. import coverage as cv, jsonio

    c = context(a)
    cur, meta, m, cov, ready = _analysis(c)
    rows = cv.plan_rows(m, cur, c.cfg, ready)
    md = cv.plan_md(cur, c.cfg, rows, m["phase"]["current"])
    if a.write:
        jsonio.write_text(c.layout.reports / "production-plan.md", md)
        say(a, "wrote reports/production-plan.md")
    if a.json:
        emit(rows, True)
    elif not a.write:
        print(md)


DEMO_MAP = {
    "sop-notes.md": [("T-01-01-a", "primary"), ("T-01-01-c", "primary"), ("T-01-01-b", "supporting")],
    "sop-workshop.pptx": [("T-01-01-b", "primary"), ("T-01-01-c", "supporting")],
    "letters-guide.docx": [("T-01-02", "primary"), ("T-01-02-a", "primary"), ("T-01-02-b", "primary")],
    "funding-talk.srt": [("T-02-01-a", "primary"), ("T-02-01-b", "supporting")],
    "funding-handout.pdf": [("T-02-01-b", "primary")],
}


@guard
def cmd_demo(a):
    """Synthetic workspace: sources -> curriculum -> mappings (+ a planted contradiction)."""
    import subprocess
    import sys

    from .. import demo, jsonio, registry
    from ..manifest import Workspace

    root = Path(a.dir).expanduser().resolve()
    gv = Path(__file__).resolve().parents[2] / "gv.py"

    def run(*args):
        r = subprocess.run([sys.executable, str(gv), *map(str, args)], capture_output=True, text=True)
        if r.returncode:
            raise UserError(f"gv.py {' '.join(map(str, args))} failed:\n{r.stdout}{r.stderr}")
        return r.stdout

    run("init", root, *(["--no-activate"] if a.no_activate else []))
    ws = Workspace(root)
    if ws.phase() != "development":
        raise UserError("demo only runs in a workspace in the development phase")
    demo.write_sources(root / "sources")
    demo.write_curriculum_docx(root / "sources" / "synthetic-curriculum.docx")
    print(run("-w", root, "ingest", root / "sources").strip().splitlines()[-2])
    if a.stage == "sources":
        return 0
    cur_file = root / "curriculum" / "draft-curriculum.json"
    m = ws.load()
    doc = next(r for r in m["sources"].values() if r["path"].endswith("synthetic-curriculum.docx"))
    cur = demo.curriculum()
    cur["source_refs"] = [f"{doc['id']}:L1-L13"]
    jsonio.write_json(cur_file, cur)
    print(run("-w", root, "curriculum", "import", cur_file, "--note", "synthetic demo curriculum").strip())
    if a.stage == "curriculum":
        return 0
    by_name = {Path(r["path"]).name: r for r in m["sources"].values() if r["status"] == "active"}
    for name, maps in DEMO_MAP.items():
        for topic, strength in maps:
            run("-w", root, "sources", "map", by_name[name]["id"], "--topic", topic, "--strength", strength,
                "--note", "synthetic demo mapping")

    def line_of(name, needle):
        text = registry.text_of(ws, by_name[name])
        return next(i for i, l in enumerate(text.splitlines(), 1) if needle in l)

    talk, hand = by_name["funding-talk.srt"]["id"], by_name["funding-handout.pdf"]["id"]
    run("-w", root, "issues", "add", "--kind", "contradiction",
        "--summary", "Fellowship X GPA rule: 3.5 minimum (talk) vs no minimum (handout) -- synthetic",
        "--ref", f"{talk}:L{line_of('funding-talk.srt', 'Fellowship X')}",
        "--ref", f"{hand}:L{line_of('funding-handout.pdf', 'Fellowship X')}", "--topic", "T-02-01-b")
    for cmd in (("inventory", "--write"), ("coverage", "--write"), ("gaps", "--write"), ("plan", "--write")):
        run("-w", root, *cmd)
    if a.stage in ("lesson", "assessment", "video", "translate"):
        draft = root / "lessons" / "L-01-01" / "draft.json"
        jsonio.write_json(draft, demo.master_lesson(ws))
        run("-w", root, "lesson", "save", draft, "--note", "synthetic demo lesson")
        run("-w", root, "lesson", "approve", "L-01-01", "--version", "1", "--note", "synthetic demo approval")
        draft2 = root / "lessons" / "L-01-02" / "draft.json"
        jsonio.write_json(draft2, demo.master_lesson_02(ws))
        run("-w", root, "lesson", "save", draft2, "--note", "synthetic demo lesson")
        run("-w", root, "lesson", "approve", "L-01-02", "--version", "1", "--note", "synthetic demo approval")
    if a.stage in ("assessment", "translate"):
        qdraft = root / "lessons" / "L-01-01" / "assessments" / "draft.json"
        jsonio.write_json(qdraft, demo.assessment(ws))
        run("-w", root, "assess", "save", qdraft, "--note", "synthetic demo assessment")
        run("-w", root, "assess", "approve", "L-01-01", "--version", "1", "--note", "synthetic demo approval")
    if a.stage in ("video", "translate"):
        cfg_file = root / "gradvault.toml"
        text = cfg_file.read_text(encoding="utf-8")
        for key, val in (("avatar_look_id", demo.DEMO_LOOK), ("voice_id", demo.DEMO_VOICE)):
            text = re.sub(rf'(?m)^{key} = ""', f'{key} = "{val}"', text, count=1)
        cfg_file.write_text(text, encoding="utf-8")
        demo.write_recordings(root)
        run("-w", root, "slides", "build", "L-01-01")
        sdraft = root / "lessons" / "L-01-01" / "storyboards" / "draft.json"
        jsonio.write_json(sdraft, demo.storyboard(ws))
        run("-w", root, "storyboard", "save", sdraft, "--note", "synthetic demo storyboard")
        run("-w", root, "storyboard", "approve", "L-01-01", "--version", "1", "--note", "synthetic demo approval")
    if a.stage == "translate":
        _demo_translations(root, ws, run)
    print(f"demo workspace ready: {root} (stage: {a.stage}); reports/ and curriculum/ hold the outputs")


def _demo_translations(root, ws, run):
    """Approved synthetic French and Spanish translations (lesson, labels,
    glossary; French assessment and storyboard too), as a fluent reviewer
    would leave them. Yoruba is enabled with nothing translated."""
    from .. import demo_i18n as di
    from .. import glossary as gl
    from .. import jsonio
    from .. import translation as tr

    cfg_file = root / "gradvault.toml"
    text = cfg_file.read_text(encoding="utf-8")
    text = di.enable_languages(text)   # French, Spanish, Yoruba, and the reviewer register
    cfg_file.write_text(text, encoding="utf-8")
    run("-w", root, "glossary", "sync")
    gpath = gl.path(ws)
    jsonio.write_json(gpath, di.fill_glossary(jsonio.read_json(gpath)))
    approve = ("--reviewer", di.DEMO_REVIEWER, "--note", "synthetic demo approval")
    for lang in ("fr", "es"):
        run("-w", root, "glossary", "approve", "--lang", lang, "--all", *approve)
        jsonio.write_json(tr.labels_path(ws, lang), {"_language": lang, **di.LABELS[lang]})
        run("-w", root, "translate", "approve", "labels", "--lang", lang, *approve)
    for kind, langs in (("lesson", ("fr", "es")), ("assessment", ("fr",)), ("storyboard", ("fr",))):
        for lang in langs:
            draft = tr.draft_path(ws, kind, "L-01-01", lang)
            run("-w", root, "translate", "new", kind, "L-01-01", "--lang", lang)
            jsonio.write_json(draft, di.localize(jsonio.read_json(draft), lang, kind))
            run("-w", root, "translate", "save", draft, "--note", "synthetic demo translation")
            run("-w", root, "translate", "approve", kind, "L-01-01", "--lang", lang, *approve)
            if kind == "lesson" and lang == "fr":
                run("-w", root, "slides", "build", "L-01-01", "--lang", "fr")
