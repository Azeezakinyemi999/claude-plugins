"""The pictures to swipe through: their sizes, that every object can be drawn,
that too many words are an error and never small letters, and what stands on
them for people who can't see them."""
from __future__ import annotations

import copy

import pytest
import social_plans as sp
from PIL import Image

from gvlib import swipe, visual
from gvlib.social import full_swipe

CFG = sp.settings()


def _draw(tmp_path, kind="slide", stills=None, **changes):
    sw = full_swipe(CFG, sp.plan())
    sw.update(copy.deepcopy(changes))
    return swipe.draw(sw, CFG, tmp_path / kind, kind, stills or {}, tmp_path)


def _share(path, colour, by=14):
    """How much of a picture has this colour."""
    want = visual.rgb(colour)
    with Image.open(path) as im:
        small = im.convert("RGB").resize((108, round(im.height * 108 / im.width)))
    raw = small.tobytes()
    px = [raw[i:i + 3] for i in range(0, len(raw), 3)]
    return sum(all(abs(a - b) <= by for a, b in zip(p, want)) for p in px) / len(px)


@pytest.mark.parametrize("kind, size", [("slide", (1080, 1350)), ("tall", (1080, 1920))])
@pytest.mark.parametrize("style", ["dark", "light"])
def test_every_slide_has_the_size_of_its_page(tmp_path, kind, size, style):
    files = _draw(tmp_path, kind, style=style)
    assert [f.name for f in files] == ["01.jpg", "02.jpg", "03.jpg", "04.jpg", "05.jpg"]
    for f in files:
        with Image.open(f) as im:
            assert (im.format, im.size) == ("JPEG", size)
    # One colour outside, the other one inside, whichever way round.
    paper = [_share(f, CFG["brand"]["background"], 20) for f in files]
    assert (max(paper[0], paper[-1]) < min(paper[1:-1])) == (style == "dark"), paper
    assert _share(files[0], CFG["visibility"]["highlight"]) > .006, "the strongest words are highlighted"


@pytest.mark.parametrize("thing", [
    {"rows": [["check", "Granted", "3 May"], ["cross", "Only asked"], ["A", "A letter"], ["dot", "A dot"], ["none", "Nothing in front"], ["box", "To do"], ["question", "Not sure"]]},
    {"title": "Two dates", "rows": [["1", "You asked"], ["2", "They said yes"]]}, {"compare": {"no": "I've asked.", "yes": "They *agreed* on Tuesday."}},
    {"letter": ["Dear Professor *Example*,", "May I send my draft on [day]?"]}, {"letter": "One paragraph."}, {"search": "graduate programs in public health"},
    {"title": "Leave out", "struck": ["Date of birth", "Religion"]}, {"big": "14 days", "under": "before the deadline"}, {"table": [["", "A", "B"], ["Fee", "yes", "no"], ["Letters", "3", "2"]]},
    {"still": 12.5, "box": [40, 20, 600, 340], "shows": "a list", "label": "Example data"}, {"picture": "a page.png", "shows": "a page"}],
    ids=lambda t: next(k for k in t if k != "title"))
def test_every_object_can_be_drawn_and_stays_inside_the_page(tmp_path, thing):
    Image.new("RGB", (640, 360), "#88aa99").save(tmp_path / "a page.png")
    stills = {"12.50": tmp_path / "a page.png"}
    slides = [{"head": "One idea", "object": thing, "text": "A few words about it."}, {"head": "Two", "text": "More."}, {"head": "Three", "text": "Enough."}]
    files = _draw(tmp_path, stills=stills, slides=slides)
    with Image.open(files[1]) as im:
        edge = [im.getpixel((x, y)) for x in (6, 1073) for y in range(300, 1200, 60)]
    ground = visual.rgb(CFG["brand"]["background"])
    assert all(max(abs(a - b) for a, b in zip(p, ground)) < 40 for p in edge), "nothing reaches the edge of the page"


def test_a_picture_gets_the_room_before_the_words(tmp_path):
    """A screen is only readable when it is large, so the words around it never grow: with large words it would fill a quarter of the slide."""
    Image.new("RGB", (900, 700), "#cc2277").save(tmp_path / "screen.png")
    slides = [{"head": "Look at the pink square", "object": {"picture": "screen.png", "shows": "a screen"}, "text": "A letter is in there when it is old and nobody has written back yet."},
              {"head": "Two", "text": "More."}, {"head": "Three", "text": "Enough."}]
    assert _share(_draw(tmp_path, slides=slides)[1], "#cc2277", 30) > .35


@pytest.mark.parametrize("changes, says", [
    ({"slides": [{"head": "Too much", "text": "word " * 340}] * 3}, "has too many words; make two of it"),
    ({"slides": [{"head": "Too much", "object": {"rows": [["check", "a rather long line that needs two of them, or even three " * 5]] * 7}}] * 3}, "has too many words"),
    ({"object": {"rows": [["check", "a rather long line that needs two of them, or even three " * 2]] * 7}}, "the first slide has too much on it"),
    ({"end": {"words": ["Which box", "*is empty?*"], "ask": "And why did you leave it empty for so long, " * 12}}, "the last slide has too many words"),
    ({"slides": [{"head": "A table", "object": {"table": [["", "A"], ["Fee", "yes", "no"]]}}] * 3}, "every row needs the same number of cells"),
    ({"slides": [{"head": "Nothing", "object": {"title": "Only a title"}}] * 3}, "choose one of")], ids=lambda x: x if isinstance(x, str) else "")
def test_too_much_is_an_error_and_never_small_letters(tmp_path, changes, says):
    with pytest.raises(swipe.SwipeError, match=says):
        _draw(tmp_path, **changes)


def test_steps_are_counted_and_other_slides_are_not(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(swipe, "_tag", lambda text, tone, real=swipe._tag: seen.append(text) or real(text, tone))
    _draw(tmp_path, slides=[{"head": "First", "text": "No step."}, {"step": True, "head": "Ask", "text": "Early."}, {"head": "Between", "text": "No step."},
                            {"step": True, "head": "Wait", "text": "For the yes."}])
    assert seen == ["1", "2"]


def test_words_wrap_whole_and_no_short_word_stays_alone():
    f = visual.font("text", 40, "a")
    lines = [" ".join("".join(t for t, _, _ in w) for w in l) for l in swipe.flow(f, "Name two or three professors and say why it is so", f.getlength("Name two or three professors and say"))]
    assert " ".join(lines) == "Name two or three professors and say why it is so"
    assert len(lines[-1].split()) > 1
    assert swipe.runs("*Two words* and [one gap]") == [[("Two", True, False)], [("words", True, False)], [("and", False, False)], [("[one", False, True)], [("gap]", False, True)]]


def test_a_name_of_two_parts_stays_on_one_line_of_a_slide():
    f = visual.font("text", 80, "a")
    for said in ("What you write for Reader A goes only to Reader A.", "You give *Reader B* the *plan for Reader A* today", "Call it Version 2, and keep it"):
        clean, names = swipe.plain(said), [n for n in ("Reader A", "Reader B", "Version 2") if n in said]
        for room in range(int(f.getlength("What you write")), int(f.getlength(clean)) + 40, 24):
            rows = swipe.flow(f, said, room)
            lines = [" ".join("".join(t for t, _, _ in w) for w in l) for l in rows]
            assert " ".join(lines) == clean, "every word, in its order"
            assert sum(l.count(n) for l in lines for n in names) == sum(clean.count(n) for n in names), (room, lines)
            assert all(f.getlength(l) <= room + 1 for l in lines), (room, lines)
    [[word]] = swipe.flow(f, "*Reader B*", 9999)
    assert word == [("Reader", True, False), (" ", True, False), ("B", True, False)], "one highlight, not two"
    [[word]] = swipe.flow(f, "*Reader* B", 9999)
    assert [m for _, m, _ in word] == [True, False, False]


@pytest.mark.parametrize("big", ["4 days", "On the page", "very good", "20+", "8 out of 10", "Jpg, gq"])
def test_the_tail_of_a_large_letter_never_reaches_the_line_below(big):
    inks = {"blue": "#0000ff", "soft": "#ffffff", "ink": "#ff0000"}
    for under in ("is how long it takes", None):
        im = swipe._big({"big": big, **({"under": under} if under else {})}, 936, 1.0, inks)
        rows = im.convert("RGBA")
        px, w, h = rows.load(), rows.width, rows.height
        blue = [y for y in range(h) if any(px[x, y][2] > 200 and px[x, y][0] < 60 and px[x, y][3] > 200 for x in range(0, w, 3))]
        red = [y for y in range(h) if any(px[x, y][0] > 200 and px[x, y][2] < 60 and px[x, y][3] > 200 for x in range(0, w, 3))]
        end = min(red) if under else h
        assert end - max(blue) >= 20 * visual.K, (big, under, end, max(blue))


def test_the_alt_texts_say_what_stands_on_each_slide():
    sw = full_swipe(CFG, sp.plan())
    sw["slides"].append({"head": "The page", "object": {"still": 3, "shows": "The list with its three boxes", "label": "Example data"}})
    a = swipe.alts(sw)
    assert len(a) == len(sw["slides"]) + 2
    assert a[0] == "Blank page? Draw four boxes. Before you write a sentence. 1. Opening. 2. Fit."
    assert "Before: I have loved science since I was a child. After: One specific moment." in a[2]
    assert a[4] == "The page. The list with its three boxes. Example data."
    assert "The full lesson" in a[-1] and not any("*" in t for t in a)
    sw["slides"][0]["text"] = "word " * 200
    assert len(swipe.alts(sw)[1]) <= 500


def test_the_alt_texts_name_the_numbers_and_the_signs_before_the_rows():
    def alt(rows, **more):
        return swipe.alts({"words": ["Ten names.", "*Keep three.*"], "line": "From “ten” to three …", "slides": [{"head": "The list", "object": {"rows": rows}, **more}], "end": {"words": ["Try it", "*today.*"]}})

    # a number that says how many belongs to the text; one that only counts the steps gets a full stop
    assert alt([["12", "books on one shelf"], ["8", "left"], ["5", "*closest* to the door"]])[1] == "The list. 12 books on one shelf. 8 left. 5 closest to the door."
    assert alt([["1", "Open it"], ["2", "Read it"]], text="Then stop.")[1] == "The list. 1. Open it. 2. Read it. Then stop."
    assert alt([["5", "Send it"], ["6", "Wait"]])[1] == "The list. 5. Send it. 6. Wait."
    assert alt([["A", "Reader A"], ["B", "Reader B"]])[1] == "The list. A. Reader A. B. Reader B."
    # a tick or a cross says something that somebody who can't see it needs too
    assert alt([["check", "Pencil", "you can erase it"], ["cross", "Ink"], ["box", "Chalk"]])[1] == "The list. Pencil: you can erase it (tick). Ink (cross). Chalk (empty box)."
    assert alt([["question", "Your room"], ["question", "Is it before noon?"], ["file", "Draft new", "?"]])[1] == "The list. Your room (question mark). Is it before noon? Draft new?"
    assert alt([["dot", "No sign"], ["none", "September", "you like it"]])[1] == "The list. No sign. September: you like it."
    # a table is read row by row, with the name of the column; a big number together with what it counts
    o = {"table": [["", "Pages", "Read"], ["Chapter A", "16", "90%"]], "big": "15", "under": "letters"}
    assert swipe.words_of(o, True) == ["15 letters", "Chapter A", "Pages: 16", "Read: 90%"]
    o["table"] = [["Week", "Notes from", ""], ["1", "A, B", "soon"], ["", "", ""], ["2", "", ""]]
    assert swipe.words_of({"table": o["table"]}, True) == ["Week 1", "Notes from: A, B", "soon", "An empty row", "Week 2"]
    o["table"] = [["", "Pages", "Read"], ["Chapter A", "16", "90%"]]
    assert swipe.words_of(o) == ["15", "letters", " | Pages | Read", "Chapter A | 16 | 90%"]
    assert [swipe.words_of({"big": a, "under": b}, True) for a, b in (("on the left", "is where it hangs"), ("15", "PhD students"), ("Second date", "This one counts"))] == [["on the left is where it hangs"], ["15 PhD students"], ["Second date", "This one counts"]]
    # every piece begins like a sentence, except after a colon or a comma; an address and a name such as iPhone stay as they are
    assert alt([["dot", "below 10%"], ["dot", "don't wait:"], ["dot", "ask now"], ["dot", "iPhone"], ["dot", "example.com is ours"], ["dot", "n-doped"]])[1] == "The list. Below 10%. Don't wait: ask now. iPhone. example.com is ours. n-doped."
    assert alt([["none", "Dear Professor A,"], ["none", "my name is B"]], text="“so” it begins")[1] == "The list. Dear Professor A, my name is B. “So” it begins."
    # and no text gets two full stops
    a = alt([["dot", "One"]])
    assert a[0] == "Ten names. Keep three. From “ten” to three …" and a[-1] == "Try it today."


def test_a_number_that_says_how_many_is_checked_and_a_step_is_not():
    assert swipe.words_of({"rows": [["12", "books on one shelf", "about"], ["8", "left"]]}) == ["12 books on one shelf", "about", "8 left"]
    assert swipe.words_of({"rows": [["1", "Open it"], ["2", "Read it"], ["cross", "Nothing happened"]]}) == ["Open it", "Read it", "Nothing happened"]


def test_the_pdf_has_a_page_for_each_slide_and_can_be_searched(tmp_path):
    from pypdf import PdfReader

    files = _draw(tmp_path)
    sw = full_swipe(CFG, sp.plan())
    p = swipe.pdf(files, swipe.alts(sw), "Four boxes before the first sentence", "A. Synthetic", tmp_path / "out.pdf")
    r = PdfReader(str(p))
    assert len(r.pages) == len(files) and r.metadata.title == "Four boxes before the first sentence" and r.metadata.author == "A. Synthetic"
    assert "Three questions" in r.pages[1].extract_text() and p.stat().st_size < 10_000_000
    said = swipe.pdf(files[:1], ["It says “yes” and doesn’t stop … • once"], "Quotes", "A. Synthetic", tmp_path / "quotes.pdf")
    assert "“yes” and doesn’t stop … - once" in PdfReader(str(said)).pages[0].extract_text(), "no question marks where the quotation marks were"
    again = swipe.pdf(files, swipe.alts(sw), "Four boxes before the first sentence", "A. Synthetic", tmp_path / "again.pdf")
    assert again.read_bytes() == p.read_bytes(), "the same slides give the same file, so nothing looks changed"


def test_the_question_leaves_the_middle_free_for_the_sticker(tmp_path):
    outer, _ = swipe.tones(CFG, "dark")
    im = swipe.question({"text": "Which part is the hardest to write?"}, outer, CFG, ["The full lesson", "What a statement of purpose is for"]).convert("RGB")
    k = visual.K
    assert im.size == (1080 * k, 1920 * k)
    words = visual.rgb(outer["plain"])

    def written(top, low):
        return sum(max(abs(a - b) for a, b in zip(im.getpixel((x, y)), words)) < 24 for y in range(top * k, low * k, 9) for x in range(80 * k, 1000 * k, 9))

    assert written(400, 880) > 60 and written(900, 1440) == 0 and written(1450, 1570) > 5
    with pytest.raises(swipe.SwipeError, match="too long for a Story"):
        swipe.question({"text": "Which part of it " * 14}, outer, CFG)
