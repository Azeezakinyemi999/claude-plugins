"""Deliverable records: every input file counts, the caption file beside a
video is tracked like the video, and `update` follows a chain of rebuilds
in one run. Synthetic files only; no media tools, no HeyGen."""
from __future__ import annotations

from pathlib import Path

import pytest

from gvlib import deliverables as dl
from gvlib import jsonio, ops
from gvlib.config import load
from gvlib.manifest import Workspace


def _build(w: Workspace, cfg, did, out: Path, inputs=None, force=False, sidecar_text=None, body="v1"):
    """One build through deliverables.build_one, with a writer that writes
    `body` (and, like a video final, a caption file beside it)."""
    def writer(path: Path):
        jsonio.write_text(path, body)
        if sidecar_text is not None:
            jsonio.write_text(path.with_suffix(".srt"), sidecar_text)
        return {"engine": "test", "text": body, "pages": None, "warnings": []}

    res = dl.build_one(
        w, cfg, family="video", builder_version=1, did=did, kind="video", fmt="mp4", lang="en", out=out,
        meta={"synthetic": True}, blocks=[], lessons=[], scope={}, force=force,
        dry_run=False, config_sections=(), extra_inputs={}, writer=writer, check=lambda t: [],
        extra_record={"input_files": inputs or {}})
    if res["action"] == "built" and sidecar_text is not None:
        srt = out.with_suffix(".srt")
        with w.transaction() as m:   # as video.compose_lesson records it
            m["deliverables"][did]["sidecar"] = {"path": w.layout.rel(srt), "sha256": jsonio.sha256_file(srt)}
    return res


@pytest.fixture
def w(ws):
    return Workspace(ws)


@pytest.fixture
def cfg(ws):
    return load(Workspace(ws).layout.config)


def test_a_changed_input_file_rebuilds_instead_of_staying_outdated(w, cfg):
    src = w.root / "glossary" / "labels.fr.json"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text('{"Lesson": "Leçon"}')
    out = w.layout.deliverables / "L-01-01" / "en" / "x.mp4"
    inputs = lambda: {"fr labels": {"path": w.layout.rel(src), "sha256": jsonio.sha256_file(src)}}
    assert _build(w, cfg, "D-x", out, inputs())["action"] == "built"
    assert _build(w, cfg, "D-x", out, inputs())["action"] == "skip"
    src.write_text('{"Lesson": "Cours"}')
    rec = w.load()["deliverables"]["D-x"]
    st, why = dl.state(w, rec)
    assert st == "outdated" and "fr labels" in why[0]
    assert _build(w, cfg, "D-x", out, inputs())["action"] == "built", "the new input means a new build"
    assert dl.state(w, w.load()["deliverables"]["D-x"])[0] == "current"


def test_the_caption_file_beside_a_video_is_tracked(w, cfg):
    out = w.layout.deliverables / "L-01-01" / "en" / "final.mp4"
    assert _build(w, cfg, "D-v", out, sidecar_text="1\n00:00:00,000 --> 00:00:01,000\nHello\n")["action"] == "built"
    rec = w.load()["deliverables"]["D-v"]
    assert dl.state(w, rec)[0] == "current"
    srt = out.with_suffix(".srt")
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nHello there, fixed by hand\n")
    st, why = dl.state(w, rec)
    assert st == "modified" and "captions file" in why[0]
    r = _build(w, cfg, "D-v", out, sidecar_text="1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    assert r["action"] == "refuse" and "captions beside the video" in r["reason"]
    assert "fixed by hand" in srt.read_text(), "a refusal changes nothing"
    with pytest.raises(ValueError, match="captions file"):
        dl.review(w, "D-v", "approved", "looks good", "S1")
    r = _build(w, cfg, "D-v", out, force=True, sidecar_text="1\n00:00:00,000 --> 00:00:01,000\nHello\n")
    assert r["action"] == "built" and "kept_edited_captions" in r
    assert "fixed by hand" in (w.root / r["kept_edited_captions"]).read_text()
    assert dl.state(w, w.load()["deliverables"]["D-v"])[0] == "current"
    srt.unlink()
    assert dl.state(w, w.load()["deliverables"]["D-v"])[0] == "missing"


def test_kept_copies_never_overwrite_each_other(w):
    f = w.layout.deliverables / "a.pdf"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("one")
    a = dl.keep_edited(w, f)
    f.write_text("two")
    b = dl.keep_edited(w, f)
    assert a != b and a.read_text() == "one" and b.read_text() == "two"


def test_update_follows_a_chain_of_rebuilds_in_one_run(w, cfg, monkeypatch):
    """A final video rebuilt makes its captions outdated; one `update` run
    rebuilds both, in order, without a second run."""
    m = w.load()
    for did, fam in (("D-final", "video"), ("D-caps", "captions")):
        m["deliverables"][did] = {"id": did, "family": fam, "kind": fam, "format": "x", "path": f"{did}.x",
                                  "language": "en", "lesson_id": "L-01-01"}
    jsonio.write_json(w.layout.manifest, m)
    outdated = {"D-final"}
    built = []

    def fake_stale(ws_, cfg_, lessons=None):
        return [{"what": "file", "id": d, "lesson": "L-01-01", "language": "en", "state": "outdated",
                 "reasons": ["test"], "auto": True, "next": "gv.py update"} for d in sorted(outdated)]

    def fake_rebuild(ws_, cfg_, rec, dry_run=False):
        built.append(rec["id"])
        outdated.discard(rec["id"])
        if rec["id"] == "D-final":
            outdated.add("D-caps")   # its sidecar changed, so the captions made from it are outdated now
        return [{"id": rec["id"], "action": "built", "path": rec["path"], "qa": "pass"}]

    monkeypatch.setattr(ops, "stale", fake_stale)
    monkeypatch.setattr(ops, "rebuild", fake_rebuild)
    res = ops.update(w, cfg)
    assert built == ["D-final", "D-caps"]
    assert [x["id"] for x in res["rebuilt"]] == ["D-final", "D-caps"] and not res["waiting"]


def test_the_ai_line_stands_in_texts_so_it_makes_no_file_outdated(w, cfg):
    sections = ("brand", "video")
    now = dl.config_sha(cfg, *sections)
    before = dl.config_sha(cfg, *sections, leave=dl.EARLIER)        # as records made up to 2026-12-27 were counted
    assert now != before and all(dl.same_config(cfg, h, *sections) for h in (now, before))
    cfg["brand"]["ai_disclosure"] = "Presented by an AI avatar of A. Synthetic."
    cfg["video"]["presenter"] = "throughout"
    assert dl.same_config(cfg, now, *sections)
    cfg["brand"]["primary"] = "#7a1f5c"
    assert not dl.same_config(cfg, now, *sections) and not dl.same_config(cfg, before, *sections)
