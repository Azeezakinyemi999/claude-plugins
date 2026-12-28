"""Incremental ingestion, the source registry, issues and the inventory,
on the synthetic demo sources."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from conftest import run_gv

from gvlib import demo, jsonio
from gvlib.manifest import Workspace


def _hashes(folder: Path):
    return {p.name: jsonio.sha256_file(p) for p in sorted(folder.iterdir()) if p.is_file()}


@pytest.fixture
def ingested(ws):
    demo.write_sources(ws / "sources")
    before = _hashes(ws / "sources")
    r = run_gv("-w", ws, "ingest", ws / "sources", check=True)
    return ws, before, r


def _by_name(ws):
    m = Workspace(ws).load()
    return {Path(r["path"]).name: r for r in m["sources"].values()}


def test_first_ingest_classifies_everything(ingested):
    ws, before, r = ingested
    s = _by_name(ws)
    assert s["sop-notes-copy.md"]["status"] == "duplicate"
    assert s["sop-notes-copy.md"]["duplicate_of"] == s["sop-notes.md"]["id"]
    near = {x["id"] for x in s["sop-notes-v2.md"]["near_duplicates"]}
    assert s["sop-notes.md"]["id"] in near
    assert s["whiteboard-scan.png"]["extraction"] == "needs-read-tool"
    assert s["funding-talk.m4a"]["extraction"] == "via-transcript"
    assert s["funding-talk.m4a"]["transcript"] == s["funding-talk.srt"]["id"]
    for name in ("letters-guide.docx", "sop-workshop.pptx", "funding-handout.pdf", "sop-notes.md"):
        assert s[name]["extraction"] in ("ok", "thin") and s[name]["text"], name
    flags = s["sop-notes.md"]["flag_lines"]
    assert any(2021 in f["years"] for f in flags["dated"])
    cues = {c for f in flags["time_sensitive"] for c in f["cues"]}
    assert {"deadline", "currently", "fee"} <= cues
    assert "report: reports/ingest-" in r.stdout
    assert _hashes(ws / "sources") == before, "originals are never changed"


def test_reingest_is_incremental(ingested):
    ws, _, _ = ingested
    m1 = Workspace(ws).load()
    r = run_gv("-w", ws, "ingest", ws / "sources", "--json", check=True)
    res = json.loads(r.stdout)
    assert set(res["counts"]) == {"unchanged"}
    assert Workspace(ws).load()["sources"] == m1["sources"]


def test_changed_missing_and_restored(ingested):
    ws, _, _ = ingested
    notes = ws / "sources" / "sop-notes.md"
    sid = _by_name(ws)["sop-notes.md"]["id"]
    old_text = _by_name(ws)["sop-notes.md"]["text"]
    notes.write_text(notes.read_text() + "\nA new synthetic line about word limits.\n")
    res = json.loads(run_gv("-w", ws, "ingest", ws / "sources", "--json", check=True).stdout)
    assert res["counts"].get("changed") == 1
    rec = Workspace(ws).load()["sources"][sid]
    assert rec["revisions"][-1]["text"] == old_text and rec["text"] != old_text
    assert (ws / old_text).exists(), "the old extracted text is kept for citations"

    letters = ws / "sources" / "letters-guide.docx"
    stash = ws / "letters.bak"
    shutil.move(letters, stash)
    assert run_gv("-w", ws, "sources", "check").returncode == 1
    res = json.loads(run_gv("-w", ws, "ingest", ws / "sources", "--json", check=True).stdout)
    assert res["counts"].get("missing") == 1
    shutil.move(stash, letters)
    res = json.loads(run_gv("-w", ws, "ingest", ws / "sources", "--json", check=True).stdout)
    assert res["counts"].get("restored") == 1
    assert run_gv("-w", ws, "sources", "check").returncode == 0


def test_copy_snapshots_outside_files(ws, tmp_path):
    outside = demo.write_sources(tmp_path / "drive-export", with_media=False)
    before = _hashes(outside)
    run_gv("-w", ws, "ingest", outside / "letters-guide.docx", "--copy",
           "--origin", "https://drive.example/synthetic", check=True)
    assert (ws / "sources" / "letters-guide.docx").exists()
    rec = _by_name(ws)["letters-guide.docx"]
    assert rec["path"] == "sources/letters-guide.docx" and rec["origin"] == "https://drive.example/synthetic"
    assert _hashes(outside) == before


def test_dry_run_writes_nothing(ws):
    demo.write_sources(ws / "sources", with_media=False)
    m1 = (ws / ".gradvault" / "manifest.json").read_text()
    r = run_gv("-w", ws, "ingest", ws / "sources", "--dry-run", check=True)
    assert "dry run" in r.stdout
    assert (ws / ".gradvault" / "manifest.json").read_text() == m1
    assert not any((ws / ".gradvault" / "extracted").iterdir())


def test_workspace_outputs_are_never_ingested(ingested):
    ws, _, _ = ingested
    (ws / "reports" / "x.md").write_text("generated")
    (ws / "deliverables" / "y.md").write_text("generated")
    res = json.loads(run_gv("-w", ws, "ingest", ws, "--json", check=True).stdout)
    paths = {r["path"] for r in res["rows"]}
    assert not any(p.startswith(("reports/", "deliverables/", ".gradvault/")) for p in paths)


def test_attach_text_for_a_scan(ingested, tmp_path):
    ws, _, _ = ingested
    sid = _by_name(ws)["whiteboard-scan.png"]["id"]
    t = tmp_path / "read.txt"
    t.write_text("SYNTHETIC whiteboard: SOP = why you, why here, why now")
    run_gv("-w", ws, "sources", "attach-text", sid, "--file", t, check=True)
    rec = Workspace(ws).load()["sources"][sid]
    assert rec["extraction"] == "via-read-tool" and rec["words"] > 5
    assert rec["text_sha256"] == jsonio.sha256_text(t.read_text())
    # a corrected reading is a new text: the old one is kept in the revisions
    t.write_text("SYNTHETIC whiteboard: SOP = why you, why this program, why now")
    run_gv("-w", ws, "sources", "attach-text", sid, "--file", t, check=True)
    rec2 = Workspace(ws).load()["sources"][sid]
    assert rec2["text"] != rec["text"] and rec2["revisions"][-1]["text"] == rec["text"]
    assert (ws / rec["text"]).exists()
    # a hand edit to the stored reading is refused
    (ws / rec2["text"]).write_text("SYNTHETIC whiteboard: something else")
    r = run_gv("-w", ws, "sources", "text", sid)
    assert r.returncode == 1 and "changed after it was recorded" in r.stderr and "attach the text again" in r.stderr


def test_attach_text_is_only_for_sources_without_their_own_text(ingested, tmp_path):
    ws, _, _ = ingested
    s = _by_name(ws)
    t = tmp_path / "other.txt"
    t.write_text("Words that are not in the file at all.")
    for name in ("sop-notes.md", "sop-notes-copy.md"):          # extracted automatically; a duplicate
        r = run_gv("-w", ws, "sources", "attach-text", s[name]["id"], "--file", t)
        assert r.returncode == 1 and "attach-text is only for" in r.stderr, name
    assert Workspace(ws).load()["sources"][s["sop-notes.md"]["id"]]["text"] == s["sop-notes.md"]["text"]


def test_a_superseded_source_stays_superseded_when_its_file_changes(ingested):
    ws, _, _ = ingested
    s = _by_name(ws)
    old, new = s["sop-notes.md"]["id"], s["sop-notes-v2.md"]["id"]
    run_gv("-w", ws, "sources", "supersede", old, "--by", new, "--note", "v2 is current", check=True)
    notes = ws / "sources" / "sop-notes.md"
    notes.write_text(notes.read_text() + "\nA late synthetic edit.\n")
    res = json.loads(run_gv("-w", ws, "ingest", ws / "sources", "--json", check=True).stdout)
    row = next(r for r in res["rows"] if r["id"] == old)
    assert row["action"] == "changed" and "still superseded" in row["note"]
    rec = Workspace(ws).load()["sources"][old]
    assert rec["status"] == "superseded" and rec["superseded_by"] == new and len(rec["revisions"]) == 1


def test_copying_a_changed_original_again_is_a_revision_of_the_same_source(ws, tmp_path):
    outside = tmp_path / "drive-export"
    outside.mkdir()
    (outside / "notes.md").write_text("# Synthetic notes\n\nSYNTHETIC first version of a shared note.\n")
    run_gv("-w", ws, "ingest", outside / "notes.md", "--copy", check=True)
    first = _by_name(ws)["notes.md"]
    assert first["copied_from"] == str((outside / "notes.md").resolve())
    (outside / "notes.md").write_text("# Synthetic notes\n\nSYNTHETIC second version of a shared note.\n")
    dry = json.loads(run_gv("-w", ws, "ingest", outside / "notes.md", "--copy", "--dry-run", "--json",
                            check=True).stdout)
    assert [r["action"] for r in dry["rows"]] == ["changed"]
    res = json.loads(run_gv("-w", ws, "ingest", outside / "notes.md", "--copy", "--json", check=True).stdout)
    assert res["rows"] == [{**res["rows"][0], "id": first["id"], "action": "changed", "path": "sources/notes.md"}]
    rec = Workspace(ws).load()["sources"][first["id"]]
    assert len(rec["revisions"]) == 1 and "second version" in (ws / "sources" / "notes.md").read_text()
    assert len(Workspace(ws).load()["sources"]) == 1
    # a different file that happens to have the same name gets its own snapshot and id
    other = tmp_path / "elsewhere"
    other.mkdir()
    (other / "notes.md").write_text("# Other synthetic notes\n\nSYNTHETIC unrelated text.\n")
    run_gv("-w", ws, "ingest", other / "notes.md", "--copy", check=True)
    paths = sorted(r["path"] for r in Workspace(ws).load()["sources"].values())
    assert paths == ["sources/notes-2.md", "sources/notes.md"]
    assert "second version" in (ws / "sources" / "notes.md").read_text(), "never overwritten by another file"


def test_two_ingests_at_once_never_register_one_path_twice(ws, monkeypatch):
    """The slow part (extraction) runs outside the lock; the plan is made
    again under the lock, so a file another ingest registered meanwhile is
    not registered a second time."""
    from gvlib import registry

    src = ws / "sources"
    src.mkdir(exist_ok=True)
    (src / "a.md").write_text("# A\n\nSYNTHETIC note A for the race test, long enough to read.\n")
    w = Workspace(ws)
    real = registry._extract
    raced = []

    def extract_and_let_another_ingest_finish_first(path):
        if not raced:
            raced.append(path)
            registry.ingest(w, [str(src)])          # the other process, finishing while we extract
        return real(path)

    monkeypatch.setattr(registry, "_extract", extract_and_let_another_ingest_finish_first)
    res = registry.ingest(w, [str(src)])
    assert raced and res["counts"] == {"unchanged": 1}
    recs = [r for r in w.load()["sources"].values() if r["path"] == "sources/a.md"]
    assert len(recs) == 1


def test_text_with_line_numbers(ingested):
    ws, _, _ = ingested
    sid = _by_name(ws)["sop-notes.md"]["id"]
    out = run_gv("-w", ws, "sources", "text", sid, "--lines", "1-3", check=True).stdout.splitlines()
    assert out[0].startswith("L1") and len(out) == 3


def test_issues_lifecycle(ingested):
    ws, _, _ = ingested
    s = _by_name(ws)
    a, b = s["funding-talk.srt"]["id"], s["funding-handout.pdf"]["id"]
    r = run_gv("-w", ws, "issues", "add", "--kind", "contradiction", "--summary",
               "Fellowship X GPA rule differs (synthetic)", "--ref", f"{a}:L5", "--ref", f"{b}:L3", check=True)
    iid = r.stdout.split()[0]
    bad = run_gv("-w", ws, "issues", "add", "--kind", "gap", "--summary", "x", "--ref", "S-deadbeef:L1")
    assert bad.returncode == 1 and "unknown source" in bad.stderr
    assert iid in run_gv("-w", ws, "issues", "list", "--open", check=True).stdout
    assert run_gv("-w", ws, "issues", "resolve", iid).returncode == 1, "needs the user's words"
    run_gv("-w", ws, "issues", "resolve", iid, "--note", "use the handout; the talk is older", check=True)
    assert iid not in run_gv("-w", ws, "issues", "list", "--open", check=True).stdout


def test_supersede_and_inventory(ingested):
    ws, _, _ = ingested
    s = _by_name(ws)
    run_gv("-w", ws, "sources", "supersede", s["sop-notes.md"]["id"], "--by", s["sop-notes-v2.md"]["id"],
           "--note", "v2 is the current notes", check=True)
    run_gv("-w", ws, "inventory", "--write", check=True)
    md = (ws / "reports" / "inventory.md").read_text()
    assert "superseded" in md and "Needs your action" in md and "whiteboard-scan.png" in md
    csv_text = (ws / "reports" / "inventory.csv").read_text()
    assert csv_text.splitlines()[0].startswith("id,title,path")


def test_changed_neighbour_removes_old_match(ingested):
    ws, _, _ = ingested
    other = ws / "sources" / "sop-notes-v2.md"
    before = _by_name(ws)
    sid = before[other.name]["id"]
    def links():
        return {x["id"] for x in _by_name(ws)["sop-notes.md"]["near_duplicates"]}
    assert sid in links()
    other.write_text("A separate synthetic exercise about counting blue paper circles. " * 20)
    run_gv("-w", ws, "ingest", other, check=True)
    assert sid not in links()
