"""Upright clips: where things stand, how the captions are cut, and what is
refused. The moving pictures themselves are in integration/test_social.py."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import social_plans as sp
from visibility_packs import SAID

from gvlib import upright, visual
from gvlib.timing import Cue
from gvlib.upright import Clip, Presenter, Shot, UprightError

CFG = sp.settings()
FILE = Path("a video.mp4")


def _clip(shots, start=20.1, end=44.0, cues=SAID, who=(), style="dark"):
    return Clip(FILE, start, end, ["Blank", "*page?*"], list(shots), list(cues), list(who), style)


# ---------------------------------------------------------------- captions

def test_captions_are_cut_where_a_speaker_would_pause_and_lose_no_word():
    long = [Cue(0, 6, "The letter is from March 2031, and it should say 2032, so you write it again and then look for"), Cue(6, 8, "the date on your draft.")]
    rows = upright.phrases(long)
    assert " ".join(c.text for c in rows) == " ".join(c.text for c in long), "every word, in its order"
    assert all(len(c.text) <= upright.LONGEST for c in rows)
    assert all(a.end <= b.start + 1e-6 for a, b in zip(rows, rows[1:])) and rows[0].start == 0 and abs(rows[-1].end - 8) < 1e-6
    assert rows[0].text.endswith((",", "2031,")) and not any(c.text.split()[-1].lower() in ("the", "for", "and", "you") for c in rows[:-1]), [c.text for c in rows]


def test_two_sentences_never_share_a_caption():
    rows = upright.phrases([Cue(0, 1.4, "Ask early."), Cue(1.5, 3, "Then wait."), Cue(3.1, 5, "Only the yes counts.")])
    assert [c.text for c in rows] == ["Ask early.", "Then wait.", "Only the yes counts."]


@pytest.mark.parametrize("said, whole", [
    ("Your plan says it's done, and nobody has told you that Reader A is still waiting for your draft.", "Reader A"),
    ("What you write for Reader B goes only to Reader B.", "Reader B"), ("You open the list and see that it is Version 12 which you sent to them.", "Version 12")])
def test_a_name_of_two_parts_stays_in_one_caption(said, whole):
    rows = [c.text for c in upright.phrases([Cue(0, 7, said)])]
    assert len(rows) > 1 and " ".join(rows) == said and sum(r.count(whole) for r in rows) == said.count(whole), rows


def test_a_sentence_that_begins_with_a_may_begin_a_caption():
    assert not visual.one_name("Settings.", "A") and not visual.one_name("then", "2") and not visual.one_name("Then", "I") and not visual.one_name("The", "Academic")


def test_a_name_of_two_parts_stays_on_one_line():
    f = visual.font("bold", 124, "a")
    for said in ("You begin with Reader B's copy,", "of this for Reader A last night.", "but Reader B hasn't.", "The letter is from March 2031,", "Look at Version 12 of it"):
        words = said.split()
        for room in range(300, 1500, 20):
            rows = upright.wrap(f, said, room)
            assert " ".join(rows) == said, "every word, in its order"
            for a, b in zip(words, words[1:]):
                if visual.one_name(a, b) and f.getlength(f"{a} {b}") <= room:
                    assert any(f"{a} {b}" in r for r in rows), (room, rows)
            assert all(f.getlength(r) <= room or len(r.split()) == 1 for r in rows), (room, rows)
    assert upright.wrap(f, "of this for Reader A last night.", f.getlength("Reader A last") + 1) == ["of this for", "Reader A", "last night."], "and no word is alone at the end"


def test_a_word_longer_than_a_line_is_still_shown():
    word = "Donaudampfschifffahrtsgesellschaftskapitänsmütze"
    assert upright.phrases([Cue(0, 2, word)])[0].text == word


def test_the_first_caption_is_there_from_the_first_picture_and_none_overlap():
    c = _clip([Shot(20.1, 27.1, view=(0, 0, 400, 300)), Shot(27.1, 44.0, card={"title": "Four parts"})])
    rows = upright.pieces(c)
    assert rows[0][0] == 0 and all(a[1] <= b[0] for a, b in zip(rows, rows[1:]))
    assert rows[-1][1] <= round((44.0 - 20.1) * upright.FPS)
    assert {r[2] for r in rows} == {0, 1}
    said = " ".join(dict.fromkeys(r[3] for r in rows))
    assert said == "Build it in four parts, on one page. Opening, fit, evidence and close.", "only what is said between the two times"


def test_a_caption_that_runs_over_a_change_of_the_picture_is_shown_in_both_places():
    c = _clip([Shot(20.1, 23.0, view=(0, 0, 400, 300)), Shot(23.0, 27.0, view=(0, 0, 400, 300))], end=27.0)
    rows = upright.pieces(c)
    split = [r for r in rows if r[1] == round(2.9 * upright.FPS)]
    assert split and any(r[0] == split[0][1] and r[3] == split[0][3] and r[2] == 1 for r in rows)


def test_the_list_for_ffmpeg_says_how_long_each_picture_stays(tmp_path):
    """Without the rate, times are rounded to 1/25 s and a caption stays one picture too long."""
    t = upright._listed([(Path("a.png"), 0.5), (Path("b.png"), 1.2)], tmp_path / "list.txt").read_text()
    assert t.startswith("ffconcat version 1.0\n") and t.count("option framerate 30") == 3 and t.count("file 'b.png'") == 2
    assert re.findall(r"duration ([\d.]+)", t)[:2] == ["0.500000", "1.200000"]


# ---------------------------------------------------------------- where things stand

def test_the_presenters_window_is_there_only_when_their_clip_covers_the_whole_shot():
    who = Presenter(Path("me.mp4"), 0, 30.0)
    shots = [Shot(20.1, 27.1, big=True), Shot(27.1, 30.0, view=(0, 0, 400, 300)), Shot(30.0, 44.0, view=(0, 0, 400, 300))]
    c = _clip(shots, who=[who])
    assert [c.who(s) for s in shots] == [who, who, None]
    assert c.who(Shot(29.0, 31.0, view=(0, 0, 400, 300))) is None, "half a shot is no shot: the window would be empty"
    big, beside, alone = upright.places(c, CFG, 460.0)
    assert big.big and big.window and not big.card
    assert beside.card and beside.window and beside.text[0] > beside.window[0] + beside.window[2], "the caption stands beside the window"
    assert alone.card and alone.window is None


def test_all_cards_share_one_space_and_stay_clear_of_what_the_apps_lay_over_a_clip():
    who = Presenter(Path("me.mp4"))
    shots = [Shot(20.1, 24.0, view=(0, 0, 1000, 300)), Shot(24.0, 27.1, view=(0, 0, 500, 500)), Shot(27.1, 44.0, card={"eyebrow": "On one page", "title": "Four parts", "lines": ["Opening", "Fit"]})]
    for presenters in ([], [who]):
        places = upright.places(_clip(shots, who=presenters), CFG, 460.0)
        middles = {round(p.card[1] + p.card[3] / 2) for p in places}
        assert max(middles) - min(middles) <= 2, "nothing jumps from shot to shot"
        for p in places:
            x, y, w, h = p.card
            assert x >= upright.SIDE - 1 and x + w <= upright.SIDE + upright.WIDE + 1 and y >= 460 and y + h < upright.FLOOR
            if p.window:
                assert p.window[1] >= y + h and p.window[1] + p.window[3] <= upright.FLOOR + 1
                assert p.text[0] + p.text[2] <= upright.RAIL, "no word lies under the apps' buttons"


def test_a_card_is_drawn_again_with_large_letters_or_refused():
    im = upright.card_art({"eyebrow": "Before the deadline", "title": "Two dates", "lines": ["The day you asked", "The day they said yes"]}, CFG, 690)
    assert im.width == upright.WIDE * visual.K and im.height <= 690 * visual.K
    with pytest.raises(UprightError, match="has too many words for an upright clip"):
        upright.card_art({"title": "Two dates", "lines": ["a line that is far too long for a phone " * 3] * 6}, CFG, 690)


def test_the_first_words_stand_above_and_leave_room():
    for style in ("dark", "light"):
        c = _clip([Shot(20.1, 44.0, view=(0, 0, 400, 300))], style=style)
        im, top = upright.ground(c, CFG, visual._look(CFG, style))
        assert im.size == (upright.W * visual.K, upright.H * visual.K) and 300 < top < 560


# ---------------------------------------------------------------- what is refused

@pytest.mark.parametrize("shots, end, says", [
    ([], 44.0, "something to show"), ([Shot(20.1, 22.0, view=(0, 0, 400, 300))], 22.0, "three seconds"),
    ([Shot(20.1, 27.0, view=(0, 0, 400, 300)), Shot(28.0, 44.0, view=(0, 0, 400, 300))], 44.0, "nothing is shown from 27 to 28 s"),
    ([Shot(20.1, 44.0, big=True)], 44.0, "no clip of the presenter"), ([Shot(20.1, 44.0)], 44.0, "give a view")], ids=lambda x: x if isinstance(x, str) else "")
def test_a_clip_that_would_show_nothing_is_refused_before_anything_is_made(tmp_path, shots, end, says):
    with pytest.raises(UprightError, match=says):
        upright.make(_clip(shots, end=end), CFG, tmp_path / "out.mp4", tmp_path / "tmp")
    assert not list(tmp_path.iterdir())
