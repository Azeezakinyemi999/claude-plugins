"""Slides, diagrams and cards inside a video frame: checked with the
storyboard before anything is rendered, drawn for the space the presenter
leaves free, and reported when their text would be hidden or too small.
(tests/unit/test_slide_layout.py covers the layout of each page.)"""
from __future__ import annotations

import copy
import os
import shutil

import pytest
from conftest import HAS_FFMPEG, needs_ffmpeg, run_gv

from gvlib import compose as cp
from gvlib import demo, documents, pages, preview, storyboard, video
from gvlib.config import DEFAULTS, load
from gvlib.env import soffice_path
from gvlib.manifest import Workspace

pytestmark = needs_ffmpeg                     # the demo workspace makes two synthetic recordings
needs_office = pytest.mark.skipif(not (soffice_path() and shutil.which("pdftoppm")),
                                  reason="LibreOffice and poppler are needed")
SIZE = (1280, 720)
LONG = {"title": "Write to the department and ask about the graduate application fee waiver now.",
        "lines": ["Ask whether they waive the application fee for students applying from your own country."] * 5}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("pages")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        run_gv("demo", base / "ws", "--stage", "video", "--no-activate", check=True)
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def parts(built):
    w = Workspace(built)
    return w, load(built / "gradvault.toml"), demo.storyboard(w), documents.ready_lesson(w, "L-01-01")[0]


def _scene(sb, sid):
    return next(s for s in sb["scenes"] if s["id"] == sid)


def test_the_check_refuses_text_that_would_be_hidden_and_says_what_to_do(parts, tmp_path):
    ws, cfg, sb, _ = parts
    assert storyboard.check(ws, sb, cfg)[0] == [], "the demo storyboard is clean"
    bad = copy.deepcopy(sb)
    _scene(bad, "SC3")["visual"] = {"kind": "card", "card": LONG}                  # beside the presenter
    errors, _ = storyboard.check(ws, bad, cfg)
    assert errors == ["SC3: the card has more text than fits; show it full screen (layout 3 or 5), or use fewer words"]
    with pytest.raises(storyboard.StoryboardError, match="more text than fits"):
        storyboard.save(ws, bad, cfg, "test")
    good = copy.deepcopy(bad)                                                       # the advice works
    _scene(good, "SC3").update(layout=3)
    del _scene(good, "SC3")["avatar"]
    assert storyboard.check(ws, good, cfg)[0] == []


def test_the_check_warns_about_text_too_small_for_a_phone(parts, monkeypatch):
    ws, cfg, sb, _ = parts
    assert not any("hard to read on a phone" in w for w in storyboard.check(ws, sb, cfg)[1])
    monkeypatch.setattr(cp, "MIN_TEXT", 60 / 720)
    errors, warnings = storyboard.check(ws, sb, cfg)
    small = [w for w in warnings if "hard to read on a phone" in w]
    assert not any("pixels" in e for e in errors), "small text is a warning, never a refusal"
    assert any(w.startswith("SC4: ") for w in small) and any(w.startswith("SC6: ") for w in small), small


def test_a_deck_built_by_another_version_is_refused_before_a_wrong_slide_is_shown(parts, monkeypatch):
    """The storyboard numbers slides by the deck file; the video draws them
    from the lesson. When the two disagree, slide 6 may be another slide."""
    ws, cfg, sb, lesson = parts
    titles = storyboard.deck_titles(ws, "L-01-01", "en")
    monkeypatch.setattr(storyboard, "deck_titles", lambda *a: titles[:4] + ["A slide that is gone"] + titles[4:])
    errors, _ = storyboard.check(ws, sb, cfg)
    assert any("slides build L-01-01 --force" in e for e in errors), errors
    with pytest.raises(video.VideoError, match="slides build L-01-01 --force"):
        video._visuals(ws, cfg, sb, lesson, SIZE)


def test_a_missing_drawing_tool_is_named(parts, monkeypatch):
    ws, cfg, sb, lesson = parts
    monkeypatch.setattr(preview, "soffice_path", lambda: None)
    fresh = {**sb, "language": "en", "title": "Never drawn before"}
    monkeypatch.setattr(pages, "VERSION", 999)                                     # so that no cached page is used
    with pytest.raises(video.VideoError, match="drawn with LibreOffice and poppler: LibreOffice"):
        video._visuals(ws, cfg, fresh, lesson, SIZE)


@needs_office
@pytest.mark.office
def test_pages_fill_their_place_keep_the_captions_space_and_are_drawn_once(parts, monkeypatch):
    from PIL import Image, ImageChops

    ws, cfg, sb, lesson = parts
    pictures, _, inputs, notes = video._visuals(ws, cfg, sb, lesson, SIZE)
    assert "deck" in inputs and set(notes) == {"SC3", "SC4", "SC5", "SC6"}
    for sid, note in notes.items():
        assert note["problems"] == [] and note["smallest"] >= cp.MIN_TEXT * 720, (sid, note)
        x, y, w, h = cp.free_region(_scene(sb, sid), SIZE)
        im = Image.open(pictures[sid]).convert("RGB")
        assert im.width / im.height == pytest.approx(w / h, rel=0.01) and im.width >= w, "never enlarged"
        ink = ImageChops.difference(im, Image.new("RGB", im.size, im.getpixel((im.width - 3, im.height - 3))))
        box = ink.point(lambda v: 255 if v > 24 else 0).getbbox()                  # soft shadows aside
        assert box[3] / im.height * h <= cp.caption_top(SIZE) - y + 6, f"{sid}: something is under the captions"
        assert box[2] < im.width - 4, f"{sid}: something runs to the edge beside the presenter"

    def never(*a, **k):
        raise AssertionError("an unchanged page was drawn again")

    monkeypatch.setattr(pages, "_render", never)
    again, _, _, same = video._visuals(ws, cfg, sb, lesson, SIZE)
    assert {k: again[k] for k in notes} == {k: pictures[k] for k in notes} and same == notes


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")
def test_a_cut_reports_hidden_and_small_text_and_keeps_card_and_captions_beside_the_presenter(tmp_path):
    import subprocess

    from PIL import Image

    img = tmp_path / "wide.png"
    Image.new("RGB", (1280, 720), "#ffffff").save(img)
    say = "Ask before you apply."
    sb = {"lesson_id": "L-09-09", "lesson_version": 1, "language": "en", "aspect": "16:9", "title": "T", "scenes": [
        {"id": "SC1", "layout": 2, "narration": say, "avatar": {"position": "right"},
         "visual": {"kind": "card", "card": {**LONG, "lines": LONG["lines"][:2]}}},
        {"id": "SC2", "layout": 5, "narration": say, "visual": {"kind": "diagram", "diagram": "D1"}},
        {"id": "SC3", "layout": 3, "narration": say, "visual": {"kind": "slide", "slide": 1}}]}
    r = cp.compose(sb=sb, lesson={}, cfg=DEFAULTS, avatar=None, srt=None, visuals={"SC2": img, "SC3": img},
                   recordings={}, out=tmp_path / "cut.mp4", stand_in=True, final=False, frames_dir=tmp_path / "frames",
                   drawn={"SC2": {"problems": ["diagram node 'Fit' does not fit its box"], "smallest": 24},
                          "SC3": {"problems": [], "smallest": 19}})
    assert r["problems"] == ["SC2: diagram node 'Fit' does not fit its box; use fewer words, or two scenes"]
    assert [w for w in r["warnings"] if "phone" in w] == [
        "SC3: its smallest text is about 19 pixels high on a 720p frame, hard to read on a phone; "
        "use fewer words, or two scenes"]

    def shot(scene):
        png = tmp_path / "f.png"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{scene['start'] + 0.3:.2f}", "-i",
                        str(r["path"]), "-frames:v", "1", str(png)], check=True)
        return Image.open(png).convert("RGB")

    def caption_middle(frame, width):                     # a row under the caption's letters, inside its dark box
        dark = [px for px in range(width) if max(frame.getpixel((px, 680))) < 170]
        assert dark and dark[-1] - dark[0] > 200, "no caption found"
        return (dark[0] + dark[-1]) / 2

    frame = shot(r["scenes"][0])
    x, y, w, h = cp.avatar_box(sb["scenes"][0], SIZE)
    navy, cream = (0x20, 0x3D, 0x63), tuple(int(DEFAULTS["brand"]["background"][i:i + 2], 16) for i in (1, 3, 5))
    near = lambda p, c: all(abs(a - b) < 30 for a, b in zip(p, c))
    primary = tuple(int(DEFAULTS["brand"]["primary"][i:i + 2], 16) for i in (1, 3, 5))
    strip = [frame.getpixel((px, py)) for px in range(x - 30, x - 6, 6) for py in range(60, 560, 10)]
    assert all(near(p, cream) for p in strip), "a clear gap between the card's text and the presenter"
    title = [frame.getpixel((px, py)) for px in range(40, x - 40, 2) for py in range(60, 560, 2)]
    assert sum(near(p, primary) or near(p, navy) for p in title) > 500, "the card's title is in the free part"
    assert caption_middle(frame, x) == pytest.approx(x / 2, abs=6), "the caption is centred beside the presenter"
    assert caption_middle(shot(r["scenes"][2]), SIZE[0]) == pytest.approx(SIZE[0] / 2, abs=6), "and in the middle without one"
