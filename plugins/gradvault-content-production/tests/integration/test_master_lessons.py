"""Master lessons: source-checked claims, versions, approvals, staleness."""
from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import run_gv

from gvlib import demo, lesson as ls
from gvlib.manifest import Workspace


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("lessons")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    run_gv("demo", base / "ws", "--no-activate", check=True)
    if old is not None:
        os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(built, dst, symlinks=True)
    return dst


def _lesson(ws):
    return demo.master_lesson(Workspace(ws))


def _write(tmp_path, data, name="lesson.json"):
    p = tmp_path / name
    p.write_text(json.dumps(data, indent=2))
    return p


def test_skeleton_from_curriculum(ws):
    r = run_gv("-w", ws, "lesson", "new", "L-01-01", check=True)
    sk = json.loads((ws / "lessons" / "L-01-01" / "draft.json").read_text())
    assert [o["id"] for o in sk["objectives"]] == ["LO-01-01-1", "LO-01-01-2"]
    assert sk["curriculum"]["topics"] == ["T-01-01-a", "T-01-01-b"] and sk["synthetic"] is True
    v = run_gv("-w", ws, "lesson", "validate", ws / "lessons" / "L-01-01" / "draft.json")
    assert v.returncode == 1, "an empty skeleton is not a lesson"
    assert run_gv("-w", ws, "lesson", "new", "L-01-01").returncode == 1, "never overwrites a draft"
    assert run_gv("-w", ws, "lesson", "new", "L-09-09").returncode == 1


def test_demo_lesson_checks_out(ws):
    errors, warnings, src = ls.check(Workspace(ws), _lesson(ws))
    assert errors == []
    assert len(src) == 2  # notes + deck


def _err(ws, mutate):
    data = _lesson(ws)
    mutate(data)
    errors, warnings, _ = ls.check(Workspace(ws), data)
    return errors, warnings


@pytest.mark.parametrize("mutate,needle", [
    (lambda d: (d["unverified_claims"][0].update(text="Fee is $50."),
                d["sections"][0]["body"].append("The fee is $50!")), "unverified claim appears"),
    (lambda d: d["claims"][0]["refs"][0].update(quote="why you, why here, why ever"), "quote is not in"),
    (lambda d: d["claims"][0]["refs"][0].update(ref=d["claims"][0]["refs"][0]["ref"].split(":")[0] + ":L999"), "past the end"),
    (lambda d: d["claims"][0]["refs"][0].update(ref="S-00000000:L1"), "unknown source"),
    (lambda d: d["sections"][0]["claims"].append("c99"), "does not exist"),
    (lambda d: d["sections"][1].update(objectives=[]), "is not taught by any section"),
    (lambda d: d["sections"][0]["body"].append("The Example University deadline is December 1, 2021."), "unverified claim appears"),
    (lambda d: d["sections"][0]["body"].append("TODO: add an example"), "placeholder"),
    (lambda d: d["objectives"].pop(), "is missing"),
    (lambda d: d.update(id="L-09-09"), "not a lesson in curriculum"),
    (lambda d: d["sections"][1].update(diagram="D9"), "unknown diagram"),
    (lambda d: d.update(surprise=True), "Additional properties"),
    # every content item rests on a claim
    (lambda d: d["recommendations"].append({"id": "R9", "text": "Pay the fee early.", "claims": []}),
     "recommendations/R9 cites no claim"),
    (lambda d: d["key_concepts"][0].update(claims=[]), "key_concepts/K1 cites no claim"),
    (lambda d: d["examples"][0].update(claims=[]), "examples/E1 cites no claim"),
    (lambda d: d["common_mistakes"][0].update(claims=[]), "common_mistakes/X1 cites no claim"),
    (lambda d: d["sections"][0].update(claims=[]), "sections/S1 cites no claim"),
    (lambda d: d["faq"][0].update(claims=[]), "faq/1 cites no claim"),
    (lambda d: d["diagrams"][0].pop("claims"), "diagrams/D1 cites no claim"),
    # text outside the sections is scanned too
    (lambda d: d["diagrams"][0]["nodes"][3].update(detail="TODO: the deadline"), "placeholder"),
    (lambda d: d["diagrams"][0].update(title="Steps TBD"), "placeholder"),
    (lambda d: d["video"].update(hook="Lorem ipsum hook"), "placeholder"),
    (lambda d: d["limitations"].append("The Example University deadline is December 1, 2021."), "unverified claim appears"),
    (lambda d: d["diagrams"].append({"id": "D2", "type": "comparison", "title": "Strong and weak", "claims": ["c3"],
                                     "nodes": [{"id": "a", "label": "Opening"}, {"id": "b", "label": "Close"}],
                                     "columns": ["Part", "Strong"],
                                     "rows": [["Opening", "A specific moment", "A childhood story"]]}),
     "row 1 has 3 cell(s) for 2 column(s)"),
    # a quote must be long enough to prove something
    (lambda d: d["claims"][0]["refs"][0].update(quote="after it"), "too short"),
    (lambda d: d["claims"][0]["refs"][0].update(quote="     a"), "too short"),
])
def test_lesson_errors(ws, mutate, needle):
    errors, _ = _err(ws, mutate)
    assert any(needle in e for e in errors), errors


def _notes(ws):
    from gvlib.registry import text_of

    rec = next(r for r in Workspace(ws).load()["sources"].values() if r["path"].endswith("/sop-notes.md"))
    return rec, text_of(Workspace(ws), rec).splitlines()


def test_a_quote_counts_only_inside_the_cited_lines(ws):
    rec, lines = _notes(ws)
    n = next(i for i, l in enumerate(lines, 1) if "childhood story" in l)

    def cite(ref):
        def mutate(d):
            d["claims"].append({"id": "c9", "text": "Open with a specific moment.",
                                "refs": [{"ref": ref, "quote": "not a childhood story"}]})
            d["recommendations"].append({"id": "R9", "text": "Open with a specific moment.", "claims": ["c9"]})
        return mutate

    errors, _ = _err(ws, cite(f"{rec['id']}:L{n - 2}"))   # two lines off: the old tolerance accepted this
    assert any("the quote is not in" in e and f"it is at {rec['id']}:L{n}" in e for e in errors), errors
    assert _err(ws, cite(f"{rec['id']}:L{n}"))[0] == []
    assert _err(ws, cite(f"{rec['id']}:L{n - 1}-L{n}"))[0] == [], "a range that covers the line is fine"


def test_the_dated_check_looks_at_the_line_the_quote_is_on(ws):
    rec, lines = _notes(ws)
    dated = next(i for i, l in enumerate(lines, 1) if "2021" in l)
    keep = next(i for i, l in enumerate(lines, 1) if "two pages" in l)
    assert keep == dated + 1

    def cite(ref, quote):
        def mutate(d):
            d["claims"].append({"id": "c9", "text": "Synthetic.", "refs": [{"ref": ref, "quote": quote}]})
            d["recommendations"].append({"id": "R9", "text": "Synthetic.", "claims": ["c9"]})
        return mutate

    # the reviewer's case: the dated quote cited from a line nearby is now an error, not a quiet pass
    errors, _ = _err(ws, cite(f"{rec['id']}:L{dated - 2}", "deadline is December 1, 2021, and the fee"))
    assert any(f"it is at {rec['id']}:L{dated}" in e for e in errors), errors
    # a range that includes the dated line, quoting only the next one: no dated warning
    errors, warnings = _err(ws, cite(f"{rec['id']}:L{dated}-L{keep}", "about two pages unless the program says"))
    assert errors == [] and not any("confirm it is still current" in w for w in warnings), warnings


def test_a_hand_edited_extraction_is_refused_and_makes_the_lesson_outdated(ws, tmp_path):
    f = _write(tmp_path, _lesson(ws))
    run_gv("-w", ws, "lesson", "save", f, check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1", "--note", "synthetic: ok", check=True)
    rec, _ = _notes(ws)
    vrec = Workspace(ws).load()["lessons"]["L-01-01"]["versions"]["1"]
    assert vrec["source_texts"][rec["id"]] == rec["text_sha256"]
    data = _lesson(ws)
    txt = ws / rec["text"]
    txt.write_text(txt.read_text().replace("about two pages", "about ten pages"))
    errors, _, _ = ls.check(Workspace(ws), data)
    assert any("was changed after it was recorded" in e for e in errors), errors
    assert any("was changed after it was recorded" in w for w in ls.staleness(Workspace(ws), "L-01-01", 1))
    r = run_gv("-w", ws, "sources", "text", rec["id"])
    assert r.returncode == 1 and "was changed after it was recorded" in r.stderr
    # ingest re-extracts a damaged automatic extraction, and the lesson is current again
    res = json.loads(run_gv("-w", ws, "ingest", ws / "sources", "--json", check=True).stdout)
    assert res["counts"].get("repaired") == 1
    assert ls.staleness(Workspace(ws), "L-01-01", 1) == []


def test_citing_a_dated_line_warns(ws):
    def mutate(d):
        lines = None
        rec = next(r for r in Workspace(ws).load()["sources"].values() if r["path"].endswith("sop-notes.md"))
        from gvlib.registry import text_of
        lines = text_of(Workspace(ws), rec).splitlines()
        n = next(i for i, l in enumerate(lines, 1) if "2021" in l)
        d["claims"].append({"id": "c9", "text": "Synthetic fee line.",
                            "refs": [{"ref": f"{rec['id']}:L{n}", "quote": "the fee is currently 75 dollars"}]})
        d["recommendations"].append({"id": "R9", "text": "Budget for the application fee.", "claims": ["c9"]})
    errors, warnings = _err(ws, mutate)
    assert errors == [] and any("confirm it is still current" in w for w in warnings)


def test_superseded_source_cannot_be_cited(ws):
    lesson = _lesson(ws)  # drafted while the notes were current
    m = Workspace(ws).load()
    by = {Path(r["path"]).name: r["id"] for r in m["sources"].values()}
    run_gv("-w", ws, "sources", "supersede", by["sop-notes.md"], "--by", by["sop-notes-v2.md"],
           "--note", "synthetic", check=True)
    errors, _, _ = ls.check(Workspace(ws), lesson)
    assert any("superseded" in e and "cite the newer source" in e for e in errors)


def test_a_version_file_left_by_an_interrupted_save_is_adopted_or_skipped(ws, tmp_path):
    w = Workspace(ws)
    data = _lesson(ws)
    # a save that wrote v1 and stopped before recording it: same content, adopted
    orphan = ls.version_path(w, "L-01-01", 1)
    orphan.parent.mkdir(parents=True)
    orphan.write_text(json.dumps({**data, "version": 1, "status": "draft"}))
    r = ls.save(w, data, "after a crash")
    assert r["version"] == 1 and r.get("adopted")
    assert w.load()["lessons"]["L-01-01"]["versions"]["1"]["adopted"]
    # a leftover v2 with other content is never overwritten or adopted: the save goes to v3
    stray = ls.version_path(w, "L-01-01", 2)
    stray.parent.mkdir(parents=True)
    stray.write_text(json.dumps({**data, "summary": "something else entirely, never recorded", "version": 2}))
    d = copy.deepcopy(data)
    d["summary"] += " A second synthetic draft."
    r = ls.save(w, d, "next")
    assert r["version"] == 3 and not r.get("adopted")
    assert "never recorded" in stray.read_text()
    assert ls.load_version(w, "L-01-01", 3)[0]["summary"].endswith("second synthetic draft.")


def test_versions_are_immutable(ws, tmp_path):
    f = _write(tmp_path, _lesson(ws))
    r = run_gv("-w", ws, "lesson", "save", f, "--note", "first draft", check=True)
    assert "saved L-01-01 v1" in r.stdout
    assert "unchanged" in run_gv("-w", ws, "lesson", "save", f, check=True).stdout
    d = _lesson(ws)
    d["summary"] += " Second draft."
    f2 = _write(tmp_path, d, "v2.json")
    assert "saved L-01-01 v2" in run_gv("-w", ws, "lesson", "save", f2, check=True).stdout
    v1 = ws / "lessons" / "L-01-01" / "v1" / "lesson.json"
    assert v1.exists() and (v1.parent / "lesson.md").exists()
    tampered = json.loads(v1.read_text())
    tampered["summary"] = "edited by hand"
    v1.write_text(json.dumps(tampered))
    r = run_gv("-w", ws, "lesson", "show", "L-01-01", "--version", "1")
    assert r.returncode == 1 and "edited after it was saved" in r.stderr
    diff = run_gv("-w", ws, "lesson", "diff", "L-01-01", "--version", "2", "--against", "1")
    assert diff.returncode == 1  # v1 is tampered, so even diff refuses to use it


def test_validate_takes_a_lesson_id_or_a_file(ws, tmp_path):
    def validate(*args):
        return run_gv("-w", ws, "lesson", "validate", *args)

    r = validate("L-01-01")
    assert r.returncode == 1 and "no master lesson L-01-01 yet" in r.stderr
    draft = ws / "lessons" / "L-01-01" / "draft.json"
    draft.parent.mkdir(parents=True, exist_ok=True)
    draft.write_text(json.dumps(_lesson(ws)))
    r = validate("L-01-01")
    assert r.returncode == 0 and "lessons/L-01-01/draft.json (no version saved yet)" in r.stdout and "OK" in r.stdout
    run_gv("-w", ws, "lesson", "save", draft, check=True)
    broken = _lesson(ws)
    broken["sections"][0]["claims"].append("c99")
    draft.write_text(json.dumps(broken))
    r = validate("L-01-01")
    assert r.returncode == 0 and "lessons/L-01-01/v1/lesson.json (draft); to check the draft, name its file" in r.stdout
    assert validate("L-01-01", "--version", "1").returncode == 0
    r = validate("L-01-01", "--version", "7")
    assert r.returncode == 1 and "has no version 7" in r.stderr
    assert validate(draft).returncode == 1, "a file is checked itself"
    r = validate(draft, "--version", "1")
    assert r.returncode == 1 and "--version goes with a lesson id" in r.stderr
    r = validate("nowhere.json")
    assert r.returncode == 1 and "give a lesson id (L-01-01) or a lesson JSON file" in r.stderr
    r = run_gv("-w", ws, "lesson", "save", "L-01-01")
    assert r.returncode == 1 and "save needs the lesson's JSON file" in r.stderr


def test_approval_flow(ws, tmp_path):
    f = _write(tmp_path, _lesson(ws))
    run_gv("-w", ws, "lesson", "save", f, check=True)
    assert run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1").returncode == 1, "needs words"
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1", "--note", "synthetic: approved", check=True)
    md = (ws / "lessons" / "L-01-01" / "v1" / "lesson.md").read_text()
    assert "v1 · approved" in md
    shown = run_gv("-w", ws, "lesson", "show", "L-01-01", check=True).stdout
    assert "v1 · approved" in shown and "· draft" not in shown, "lesson.json keeps the status it was saved with"
    d = _lesson(ws)
    d["limitations"].append("A second synthetic limitation.")
    run_gv("-w", ws, "lesson", "save", _write(tmp_path, d, "v2.json"), check=True)
    run_gv("-w", ws, "lesson", "request-changes", "L-01-01", "--version", "2", "--note", "shorten it", check=True)
    assert run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "ok").returncode == 1
    d["limitations"].append("A third.")
    run_gv("-w", ws, "lesson", "save", _write(tmp_path, d, "v3.json"), check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "3", "--note", "synthetic: v3 ok", check=True)
    vs = Workspace(ws).load()["lessons"]["L-01-01"]["versions"]
    assert [vs[k]["status"] for k in ("1", "2", "3")] == ["superseded", "changes-requested", "approved"]
    data, vrec = ls.load_version(Workspace(ws), "L-01-01", approved_only=True)
    assert vrec["version"] == 3


def test_open_contradiction_blocks_approval(ws, tmp_path):
    f = _write(tmp_path, _lesson(ws))
    run_gv("-w", ws, "lesson", "save", f, check=True)
    r = run_gv("-w", ws, "issues", "add", "--kind", "outdated", "--summary", "synthetic: length rule may be old",
               "--lesson", "L-01-01", check=True)
    iid = r.stdout.split()[0]
    r = run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1", "--note", "ok")
    assert r.returncode == 1 and "issues are open" in r.stderr
    run_gv("-w", ws, "issues", "resolve", iid, "--note", "synthetic: still current", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1", "--note", "ok", check=True)


def test_source_change_makes_lesson_outdated(ws, tmp_path):
    f = _write(tmp_path, _lesson(ws))
    run_gv("-w", ws, "lesson", "save", f, check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1", "--note", "ok", check=True)
    assert run_gv("-w", ws, "lesson", "stale", "L-01-01").returncode == 0
    notes = ws / "sources" / "sop-notes.md"
    notes.write_text(notes.read_text() + "\nSynthetic addendum.\n")
    run_gv("-w", ws, "ingest", ws / "sources", check=True)
    r = run_gv("-w", ws, "lesson", "stale", "L-01-01")
    assert r.returncode == 1 and "changed since v1" in r.stdout
    assert "OUTDATED" in run_gv("-w", ws, "lesson", "list", check=True).stdout


def test_curriculum_change_makes_lesson_outdated(ws, tmp_path):
    f = _write(tmp_path, _lesson(ws))
    run_gv("-w", ws, "lesson", "save", f, check=True)
    cur = json.loads((ws / "curriculum" / "curriculum.json").read_text())
    cur["modules"][0]["lessons"][0]["resource_needs"].append("faq")
    cf = _write(tmp_path, cur, "cur.json")
    run_gv("-w", ws, "curriculum", "import", cf, check=True)
    r = run_gv("-w", ws, "lesson", "stale", "L-01-01")
    assert r.returncode == 1 and "curriculum entry for L-01-01 changed" in r.stdout
    r = run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "1", "--note", "ok")
    assert r.returncode == 1 and "outdated" in r.stderr


def test_rendered_md_lists_unverified_separately(ws, tmp_path):
    md = ls.render_md(_lesson(ws))
    body, unverified = md.split("## Unverified", 1)
    assert "December 1, 2021" not in body and "December 1, 2021" in unverified
    assert md.count("[^1]:") == 1
