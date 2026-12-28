"""The pictures of a visibility pack: their sizes, their weight, what is
drawn, and what is said when something will not read well on a phone."""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest
from conftest import make_video, needs_ffmpeg
from PIL import Image, ImageDraw
from visibility_packs import SITE, pack, settings

from gvlib import visual

ITEM = SimpleNamespace(clip=None, seconds=100.0)


def _draw(tmp_path, need, cfg=None, kind="video", **picture):
    p = pack(kind)
    p["picture"].update(copy.deepcopy(picture))
    out = tmp_path / "out"
    out.mkdir(exist_ok=True)
    return visual.draw(SimpleNamespace(root=tmp_path), cfg or settings(), p, ITEM, need, out)


def _near(im, xy, colour, by):
    return all(abs(a - b) <= by for a, b in zip(im.getpixel(xy), visual.rgb(colour)))


def test_all_four_pictures_have_their_size_and_are_small_enough_to_upload(tmp_path):
    r = _draw(tmp_path, ["thumbnail", "post", "pin", "cover"])
    assert r["notes"] == []
    for kind, p in r["files"].items():
        with Image.open(p) as im:
            assert (im.format, im.size, im.mode) == ("JPEG", visual.SIZES[kind], "RGB")
        assert p.stat().st_size < visual.MOST_BYTES
    with Image.open(r["sheet"]) as im:
        assert im.width > 1500 and im.height > 700, "all of them on one page, the thumbnail also in small"
    # The strongest words are in the highlight colour, somewhere at the left of the thumbnail.
    with Image.open(r["files"]["thumbnail"]) as im:
        strong = sum(1 for x in range(80, 1000, 7) for y in range(80, 1000, 7) if _near(im, (x, y), "#ffc233", 12))
    assert strong > 200


@pytest.mark.parametrize("thing", [
    {"search": "graduate programs in public health"}, {"title": "Before you send it", "list": [["check", "Names"], ["cross", "Date of birth"], ["mail", "Ask", "today"]]},
    {"title": "CV", "struck": ["Date of birth", "Religion"]}, {"note": ["Dear Professor,", "I read your paper."]}, {"yes_no": True}, {"title": "Letter", "stamp": "TOO LATE"},
    {"picture": "a page.png"}], ids=lambda t: next(k for k in t if k != "title"))
def test_every_object_can_be_drawn_and_fits(tmp_path, thing):
    Image.new("RGB", (900, 1200), "#dddddd").save(tmp_path / "a page.png")
    im = visual.thing(thing, tmp_path, "#0a1726", "#203d63", 800)
    assert im.mode == "RGBA" and im.width <= 800 * visual.K * 1.02 and im.getchannel("A").getbbox(), thing
    r = _draw(tmp_path, ["thumbnail"], object=thing, style="light")
    assert r["files"]["thumbnail"].is_file()


def test_a_picture_that_is_not_there_is_named(tmp_path):
    with pytest.raises(visual.VisualError, match="screens/none.png is not there"):
        _draw(tmp_path, ["thumbnail"], object={"picture": "screens/none.png"})
    with pytest.raises(visual.VisualError, match="picture.person.from: videos/none.mp4 is not there"):
        _draw(tmp_path, ["thumbnail"], person={"from": "videos/none.mp4", "at": 1})


def test_it_says_when_something_will_not_read_well(tmp_path):
    r = _draw(tmp_path, ["thumbnail"], words=["Extraordinarilylongwordsthat", "*nobodycaneverreadonaphone*", "becausetheyaretoosmall"])
    assert any("pixels high on a phone" in n for n in r["notes"])
    r = _draw(tmp_path, ["thumbnail"], cfg=settings(highlight="#2a4a75"))
    assert any("hardly stand out" in n for n in r["notes"])
    r = _draw(tmp_path, ["thumbnail"], person={"at": 1})
    assert any("no clip of the presenter alone" in n for n in r["notes"])


def test_a_presenter_from_a_clear_picture_stands_at_the_right(tmp_path):
    figure = Image.new("RGBA", (800, 1000), (0, 0, 0, 0))
    d = ImageDraw.Draw(figure)
    d.ellipse((280, 40, 520, 340), fill=(200, 30, 200, 255))
    d.rectangle((160, 340, 640, 1000), fill=(200, 30, 200, 255))
    figure.save(tmp_path / "me.png")
    r = _draw(tmp_path, ["thumbnail", "post"], person={"file": "me.png"})
    assert not any("could not be cut out" in n for n in r["notes"]) and any("no face was found" in n for n in r["notes"])
    with Image.open(r["files"]["thumbnail"]) as im:
        at = [x for x in range(0, 1920, 10) if _near(im, (x, 1000), "#c81ec8", 45)]
    assert at and min(at) > 960, "nothing of the presenter covers the words"


@pytest.mark.parametrize("hat,beside", [(240, True), (640, False)], ids=["a narrow hat", "a wide hat"])
def test_a_card_stands_beside_the_presenter_and_never_on_a_wide_hat(tmp_path, hat, beside):
    figure = Image.new("RGBA", (800, 1000), (0, 0, 0, 0))
    d = ImageDraw.Draw(figure)
    d.ellipse((400 - hat / 2, 40, 400 + hat / 2, 340), fill=(200, 30, 200, 255))
    d.rectangle((80, 340, 720, 1000), fill=(200, 30, 200, 255))
    figure.save(tmp_path / "me.png")
    r = _draw(tmp_path, ["cover"], person={"file": "me.png"}, object={"list": [["check", "Names"], ["cross", "Age"]]})
    with Image.open(r["files"]["cover"]) as im:
        w, h = im.size
        card = [y for y in range(0, h, 4) if _near(im, (round(.072 * w) + 12, y), "#ffffff", 6)]
        me = [y for y in range(0, h, 4) if any(_near(im, (x, y), "#c81ec8", 45) for x in range(0, w, 12))]
    assert len(card) > 20 and len(me) > 100
    assert (max(card) > min(me)) == beside, "beside: next to the figure; otherwise the whole card is above it"


def _white(path, box):
    """The columns and rows with white in a part of a picture (shares of it)."""
    with Image.open(path) as im:
        w, h = im.size
        at = [(x, y) for x in range(round(box[0] * w), round(box[2] * w), 6) for y in range(round(box[1] * h), round(box[3] * h), 6)
              if _near(im, (x, y), "#ffffff", 6)]
    return [x / w for x, _ in at], [y / h for _, y in at]


@pytest.mark.parametrize("thing,below", [({"list": [["check", "Yes"], ["cross", "No"]]}, False), ({"title": "CV", "struck": ["Date of birth", "Religion"]}, False),
                                         ({"search": "public health programs"}, True), ({"note": ["Dear Professor,", "I read your paper."]}, True)])
def test_without_a_person_the_object_fills_the_space(tmp_path, thing, below):
    r = _draw(tmp_path, ["thumbnail", "post"], words=["Two", "*dates*"], object=thing, person=False)
    xs, ys = _white(r["files"]["post"], (0, .5, 1, .88))
    assert max(xs) - min(xs) > .7 and min(ys) < .7, "large, and not pushed down to the web address"
    xs, ys = _white(r["files"]["thumbnail"], (.61, 0, 1, 1) if not below else (0, .55, 1, 1))
    assert max(xs) - min(xs) > (.3 if not below else .5)
    assert not _white(r["files"]["thumbnail"], (.86, .88, 1, 1))[0], "YouTube writes the length into this corner"


def test_the_web_address_is_on_the_upright_picture_only_when_there_is_one(tmp_path):
    a = _draw(tmp_path, ["post"])["files"]["post"].read_bytes()
    b = _draw(tmp_path, ["post"], cfg=settings(website=""))["files"]["post"].read_bytes()
    c = _draw(tmp_path, ["post"], cfg=settings(website=SITE + "/"))["files"]["post"].read_bytes()
    assert a != b and a == c


@needs_ffmpeg
def test_stills_of_a_clip_without_a_face_are_in_order(tmp_path):
    clip = make_video(tmp_path / "clip.mp4", 5)
    r = visual.stills(clip, tmp_path / "stills", 5.0, count=6)
    assert r["faces"] is False and r["sheet"].is_file()
    at = [x["at"] for x in r["rows"]]
    assert len(at) >= 5 and at == sorted(at) and 0 < at[0] < 1 and at[-1] < 5


def test_contrast_is_the_one_of_the_web_rules():
    assert visual.contrast("#000000", "#ffffff") == pytest.approx(21) and visual.contrast("#777777", "#777777") == 1
