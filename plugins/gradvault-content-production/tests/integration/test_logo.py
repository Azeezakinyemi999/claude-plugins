"""The logo in a workspace: documents and slides that carry it are recorded
and go out of date with it, and a finished video gets it without any other
change. The picture is invented; nothing is rendered by HeyGen."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import make_video, needs_ffmpeg, run_gv

from gvlib import compose as cp
from gvlib import deliverables as dl
from gvlib import watermark as wm
from gvlib.config import load
from gvlib.manifest import Workspace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from test_watermark import make_logo  # noqa: E402

PLATE = (250, 251, 253)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("logo")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        run_gv("demo", base / "ws", "--stage", "lesson", "--no-activate", check=True)
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(built, dst, symlinks=True)
    return dst


def _set_logo(ws, **settings):
    make_logo(ws / "assets" / "logo.png")
    p = ws / "gradvault.toml"
    text = p.read_text()
    assert text.count('\nlogo = ""') == 1
    p.write_text(text.replace('\nlogo = ""', '\nlogo = "assets/logo.png"'))


def _state(ws, did):
    w = Workspace(ws)
    return dl.state(w, w.load()["deliverables"][did], cfg=load(ws / "gradvault.toml"))[0]


def _logos(path):
    """Pictures in the page header; a lesson's own diagrams are in the text."""
    from docx import Document

    return Document(str(path)).sections[0].header._element.xpath(".//wp:anchor[@behindDoc='1']")


def test_logo_check_says_what_is_set(ws):
    assert "no logo is set" in run_gv("-w", ws, "logo", "check", check=True).stdout
    _set_logo(ws)
    r = json.loads(run_gv("-w", ws, "logo", "check", "--json", check=True).stdout)
    assert r["size"] == [1000, 420] and r["documents"] and r["not_on"] == ["template"]


def test_documents_carry_the_logo_and_go_out_of_date_with_it(ws):
    kinds = ("docs", "build", "L-01-01", "--kinds", "guide,template", "--formats", "docx", "--json")
    first = json.loads(run_gv("-w", ws, *kinds, check=True).stdout)
    assert {r["action"] for r in first} == {"built"} and not any(_logos(ws / r["path"]) for r in first)
    rec = Workspace(ws).load()["deliverables"]["D-L-01-01-guide-en-docx"]
    assert rec["config_sections"] == ["brand", "documents"], "a workspace without a logo is as it was"
    _set_logo(ws)
    assert _state(ws, "D-L-01-01-guide-en-docx") == "outdated"
    again = {r["kind"]: r for r in json.loads(run_gv("-w", ws, *kinds, check=True).stdout)}
    assert all(r["action"] == "built" and r["qa"] == "pass" for r in again.values())
    assert _logos(ws / again["guide"]["path"]) and not _logos(ws / again["template"]["path"]), \
        "a template is sent on under the student's own name"
    assert _state(ws, "D-L-01-01-guide-en-docx") == "current"
    make_logo(ws / "assets" / "logo.png", size=(1000, 400))               # a new picture under the same name
    assert _state(ws, "D-L-01-01-guide-en-docx") == "outdated"


def test_a_missing_logo_stops_the_build_instead_of_leaving_it_out(ws):
    _set_logo(ws)
    (ws / "assets" / "logo.png").unlink()
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide")
    assert r.returncode == 1 and "assets/logo.png is not there" in r.stderr


# ---------------------------------------------------------------- videos

def _shot(video, t, box=None):
    from PIL import Image

    png = Path(video).with_name(f"shot-{t}.png")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                    str(png)], check=True)
    im = Image.open(png).convert("RGB")
    return im.crop(box) if box else im


def _has_plate(video, t, size, down=0, corner="top-right", cfg=None):
    w, h = wm.plate_size(cfg, size)
    x, y = wm.place(size, (w, h), corner, down)
    px = _shot(video, t).getpixel((x + w // 2, y + 3))
    return all(abs(a - b) < 14 for a, b in zip(px, PLATE))


@needs_ffmpeg
def test_a_composed_video_shows_the_logo_where_its_scenes_say(ws, tmp_path):
    from PIL import Image

    _set_logo(ws)
    cfg = load(ws / "gradvault.toml")
    img = tmp_path / "wide.png"
    Image.new("RGB", (1280, 720), "#224466").save(img)
    say = "Ask before you apply."
    slide = {"narration": say, "layout": 3, "visual": {"kind": "slide", "slide": 1}}
    sb = {"lesson_id": "L-09-09", "lesson_version": 1, "language": "en", "aspect": "16:9", "title": "T", "scenes": [
        {"id": "SC1", **slide}, {"id": "SC2", **slide, "logo": "none"}, {"id": "SC3", **slide, "logo": "top-left"}]}
    r = cp.compose(sb=sb, lesson={}, cfg=cfg, avatar=None, srt=None, visuals={f"SC{i}": img for i in (1, 2, 3)},
                   recordings={}, out=tmp_path / "cut.mp4", stand_in=True, final=False, frames_dir=tmp_path / "frames",
                   drawn={})
    assert r["problems"] == []
    mid = [round(s["start"] + s["seconds"] / 2, 2) for s in r["scenes"]]
    size = (1280, 720)
    assert [_has_plate(r["path"], t, size, cfg=cfg) for t in mid] == [True, False, False]
    assert [_has_plate(r["path"], t, size, corner="top-left", cfg=cfg) for t in mid] == [False, False, True]


@needs_ffmpeg
def test_a_finished_video_gets_the_logo_and_nothing_else_changes(ws, tmp_path):
    _set_logo(ws)
    cfg = load(ws / "gradvault.toml")
    src = make_video(tmp_path / "Lesson 01 - finished.mp4", seconds=6, size="1280x720", color="0x336655")
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    out = tmp_path / "with logo" / "Lesson 01 - finished.mp4"
    args = ("-w", ws, "logo", "video", src, "--out", out, "--hide", "2-4", "--down", "40")
    dry = run_gv(*args, "--dry-run", check=True)
    assert "dry run" in dry.stdout and not out.exists()
    r = json.loads(run_gv(*args, "--json", check=True).stdout)
    assert r["action"] == "stamped" and r["likeness_db"] >= 38
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before, "the source is never changed"
    assert wm._sound(out) == wm._sound(src) and wm._count(out) == wm._count(src)
    a, b = cp.probe(src), cp.probe(out)
    assert abs(a["duration"] - b["duration"]) < 0.05 and (a["width"], a["fps"]) == (b["width"], b["fps"])
    size = (1280, 720)
    assert [_has_plate(out, t, size, down=40, cfg=cfg) for t in (1, 3, 5)] == [True, False, True]
    again = run_gv(*args)
    assert again.returncode == 1 and "exists already" in again.stderr, "nothing is ever replaced"
    assert not list(out.parent.glob(".*partial*"))


@needs_ffmpeg
def test_a_damaged_copy_is_never_saved(ws, tmp_path, monkeypatch):
    _set_logo(ws)
    cfg = load(ws / "gradvault.toml")
    src = make_video(tmp_path / "v.mp4", seconds=2, size="640x360", color="0x336655")
    monkeypatch.setattr(wm, "_same_picture", lambda *a: 21.0)
    with pytest.raises(wm.LogoError, match="picture outside the logo changed"):
        wm.stamp(src, tmp_path / "o.mp4", cfg)
    assert sorted(p.name for p in tmp_path.iterdir() if p.suffix == ".mp4") == ["v.mp4"]


def test_logo_video_refuses_what_it_cannot_do(ws, tmp_path):
    f = tmp_path / "v.mp4"
    f.write_bytes(b"x")
    r = run_gv("-w", ws, "logo", "video", f)
    assert r.returncode == 1 and "--out" in r.stderr
    r = run_gv("-w", ws, "logo", "video", f, "--out", tmp_path / "o.mp4", "--hide", "9-3")
    assert r.returncode == 1 and "seconds from-to" in r.stderr
