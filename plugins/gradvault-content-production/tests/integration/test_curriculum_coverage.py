"""Curriculum onboarding, coverage, gaps and the production plan, on the
synthetic demo. Onboarding must never start production."""
from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import run_gv

from gvlib import curriculum as cu, demo
from gvlib.manifest import Workspace


@pytest.fixture(scope="module")
def demo_ws(tmp_path_factory):
    """The onboarded demo, shared read-only by the tests below. A test that
    changes a workspace takes its own copy (own_ws), so no test depends on
    the order the others ran in."""
    root = tmp_path_factory.mktemp("demo") / "ws"
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(root.parent / "_cfg")
    try:
        r = run_gv("demo", root, "--no-activate", check=True)
    finally:
        if old is None:
            os.environ.pop("GRADVAULT_CONFIG_HOME", None)
        else:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    assert "demo workspace ready" in r.stdout
    return root


@pytest.fixture
def own_ws(demo_ws, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(demo_ws, dst, symlinks=True)
    return dst


def test_demo_curriculum_is_valid():
    errors, warnings = cu.check(demo.curriculum())
    assert errors == []
    assert any("open question" in w for w in warnings)


def _mut(fn):
    cur = demo.curriculum()
    fn(cur)
    return cu.check(cur)


@pytest.mark.parametrize("fn,needle", [
    (lambda c: c["modules"][0]["lessons"][0].update(prerequisites=["L-01-02"]), "cycle"),
    (lambda c: c["modules"][0]["lessons"][0].update(prerequisites=["L-01-01"]), "itself"),
    (lambda c: c["modules"][0]["lessons"][0]["topics"].append("T-09-09"), "unknown topic"),
    (lambda c: c["modules"][1]["lessons"][0].update(prerequisites=["L-07-07"]), "unknown lesson"),
    (lambda c: c["modules"][1]["lessons"].append(copy.deepcopy(c["modules"][0]["lessons"][0])), "used twice"),
    (lambda c: c["categories"][0]["topics"][0]["subtopics"][0].update(id="T-02-01-z"), "does not belong"),
    (lambda c: c["modules"][0]["lessons"][0]["objectives"][0].update(id="LO-02-01-9"), "does not match its lesson"),
    (lambda c: c["modules"][0].update(category="C-09"), "unknown category"),
    (lambda c: c.update(extra=1), "Additional properties"),
])
def test_curriculum_errors(fn, needle):
    errors, _ = _mut(fn)
    assert any(needle in e for e in errors), errors


def test_curriculum_warnings_for_vague_objectives_and_untaught_topics():
    def fn(c):
        c["modules"][0]["lessons"][0]["objectives"][0]["text"] = "Understand statements of purpose."
        c["modules"][1]["lessons"].pop()  # nobody teaches assistantships now
        c["modules"][1]["lessons"][0]["prerequisites"] = []
    errors, warnings = _mut(fn)
    assert errors == []
    assert any("hard to assess" in w for w in warnings)
    assert any("T-02-02" in w and "taught by no lesson" in w for w in warnings)


def test_roadmap_respects_prerequisites():
    order = [r["id"] for r in cu.roadmap(demo.curriculum())]
    assert order.index("L-01-01") < order.index("L-01-02")
    assert order.index("L-02-01") < order.index("L-02-02")
    assert sorted(order) == sorted(cu.index(demo.curriculum())["lessons"])


def test_onboarding_outputs(demo_ws):
    for rel in ("curriculum/curriculum.json", "curriculum/curriculum.md", "curriculum/roadmap.md",
                "curriculum/gathering-checklist.md", "curriculum/versions/v1.json", "reports/coverage.md",
                "reports/coverage-matrix.csv", "reports/gaps.md", "reports/production-plan.md",
                "reports/inventory.md"):
        assert (demo_ws / rel).is_file(), rel
    m = Workspace(demo_ws).load()
    assert m["curriculum"]["status"] == "draft" and m["curriculum"]["version"] == 1
    assert m["lessons"] == {} and m["deliverables"] == {}, "onboarding never produces anything"
    assert not any((demo_ws / "deliverables").iterdir())
    assert m["phase"]["current"] == "development"


def test_coverage_and_readiness(demo_ws):
    data = json.loads(run_gv("-w", demo_ws, "coverage", "--json", check=True).stdout)
    lessons = {k: v["state"] for k, v in data["lessons"].items()}
    assert lessons == {"L-01-01": "ready", "L-01-02": "ready", "L-01-03": "ready",
                       "L-02-01": "blocked", "L-02-02": "gap"}
    assert data["topics"]["T-02-02"]["level"] == "none"
    sub = data["topics"]["T-01-02-a"]["sources"]
    assert len({e["id"] for e in sub}) == len(sub), "a source is listed once per topic"


def test_gaps_and_checklist(demo_ws):
    g = json.loads(run_gv("-w", demo_ws, "gaps", "--json", check=True).stdout)
    assert ["T-02-02", "Assistantships"] in g["topics_without_sources"]
    assert any(i[1] == "contradiction" for i in g["open_issues"])
    assert g["open_questions"]
    md = (demo_ws / "curriculum" / "gathering-checklist.md").read_text()
    assert "T-02-02 Assistantships: no source yet" in md
    assert "resolve: open contradiction" in md
    assert "you record it; nothing is automated" in md


def test_plan_spends_nothing_and_counts_renders(demo_ws):
    rows = json.loads(run_gv("-w", demo_ws, "plan", "--json", check=True).stdout)
    assert sum(r["paid_renders"] for r in rows) == 2  # two lessons need video, English only
    md = (demo_ws / "reports" / "production-plan.md").read_text()
    assert "spends nothing" in md and "its own yes in the session" in md


def test_reimport_versions_and_lesson_diff(own_ws, tmp_path):
    demo_ws = own_ws
    cur = json.loads((demo_ws / "curriculum" / "curriculum.json").read_text())
    same = tmp_path / "same.json"
    same.write_text(json.dumps(cur))
    assert "unchanged" in run_gv("-w", demo_ws, "curriculum", "import", same, check=True).stdout
    cur["modules"][0]["lessons"][1]["title"] = "Avoiding the five most common statement mistakes"
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(cur))
    r = run_gv("-w", demo_ws, "curriculum", "import", changed, "--note", "retitled L-01-02", check=True)
    assert "v2 imported" in r.stdout and "L-01-02" in r.stdout
    meta = Workspace(demo_ws).load()["curriculum"]
    assert meta["version"] == 2 and meta["changed_lessons"] == ["L-01-02"]
    assert meta["history"][-1]["version"] == 1
    assert (demo_ws / "curriculum" / "versions" / "v1.json").exists()


def test_approve_needs_words(own_ws):
    demo_ws = own_ws
    assert run_gv("-w", demo_ws, "curriculum", "approve").returncode == 1
    run_gv("-w", demo_ws, "curriculum", "approve", "--note", "synthetic: looks right", check=True)
    assert Workspace(demo_ws).load()["curriculum"]["status"] == "approved"
    assert run_gv("-w", demo_ws, "curriculum", "approve", "--note", "again").returncode == 1


def test_import_refuses_bad_refs_and_mapping_to_unknown_topics(own_ws, tmp_path):
    demo_ws = own_ws
    cur = demo.curriculum()
    cur["source_refs"] = ["S-00000000:L1"]
    f = tmp_path / "bad.json"
    f.write_text(json.dumps(cur))
    r = run_gv("-w", demo_ws, "curriculum", "import", f)
    assert r.returncode == 1 and "unknown source" in r.stderr
    sid = next(iter(Workspace(demo_ws).load()["sources"]))
    r = run_gv("-w", demo_ws, "sources", "map", sid, "--topic", "T-99-99")
    assert r.returncode == 1 and "not a topic" in r.stderr


def test_outline_of_the_curriculum_document(demo_ws):
    m = Workspace(demo_ws).load()
    sid = next(r["id"] for r in m["sources"].values() if r["path"].endswith("synthetic-curriculum.docx"))
    rows = json.loads(run_gv("-w", demo_ws, "curriculum", "outline", sid, "--json", check=True).stdout)
    titles = [r["title"] for r in rows]
    assert "2.2 Assistantships" in titles and all(r["ref"] for r in rows)


def test_json_output_still_writes_the_reports(own_ws):
    for f in ("reports/coverage.md", "reports/gaps.md", "reports/production-plan.md", "reports/inventory.md",
              "reports/inventory.csv", "curriculum/gathering-checklist.md"):
        (own_ws / f).unlink()
    for cmd in ("coverage", "gaps", "plan", "inventory"):
        r = run_gv("-w", own_ws, cmd, "--write", "--json", check=True)
        json.loads(r.stdout)                      # stdout stays pure JSON
        assert "wrote reports/" in r.stderr, cmd   # the progress line goes to stderr
    for f in ("reports/coverage.md", "reports/gaps.md", "reports/production-plan.md", "reports/inventory.md",
              "reports/inventory.csv", "curriculum/gathering-checklist.md"):
        assert (own_ws / f).is_file(), f


def test_csv_cells_cannot_run_as_formulas(own_ws):
    from gvlib.commands import csv_safe

    assert csv_safe({"title": "=HYPERLINK(\"http://x\")", "n": 3, "p": "notes.md"}) == \
        {"title": "'=HYPERLINK(\"http://x\")", "n": 3, "p": "notes.md"}
    src = own_ws / "sources" / "=cmd.md"
    src.parent.mkdir(exist_ok=True)
    src.write_text("# =cmd\n\nA source whose name starts like a formula.\n")
    run_gv("-w", own_ws, "ingest", src, check=True)
    run_gv("-w", own_ws, "inventory", "--write", check=True)
    text = (own_ws / "reports" / "inventory.csv").read_text()
    assert ",=" not in text and "\n=" not in text

