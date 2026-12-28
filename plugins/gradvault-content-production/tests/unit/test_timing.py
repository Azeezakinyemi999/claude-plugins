"""Scene timing from a render's captions, and caption remapping."""
from __future__ import annotations

import pytest
from conftest import fake_srt

from gvlib import timing

SCENES = ["Why you, why this program, why now?",
          "A statement of purpose answers three questions.",
          "Committees use it to judge fit. They read for evidence.",
          "Outline your four parts first."]


def test_parse_and_write_round_trip():
    srt = "\ufeff1\r\n00:00:01,500 --> 00:00:03,020\r\nHello there,\r\nfriend.\r\n\r\n2\n00:00:03.1 --> 00:00:04,000\nBye.\n"
    cues = timing.parse_srt(srt)
    assert [(c.start, c.end, c.text) for c in cues] == [(1.5, 3.02, "Hello there, friend."), (3.1, 4.0, "Bye.")]
    assert timing.parse_srt(timing.srt_text(cues)) == cues


def test_boundaries_snap_to_cue_starts_when_scenes_start_cues():
    srt, secs = fake_srt(" ".join(SCENES))
    cues = timing.parse_srt(srt)
    b = timing.scene_bounds(SCENES, cues, secs)
    assert b.snapped == [True, True, True, True] and b.unmatched_words == 0
    starts = {c.text.split()[0]: c.start for c in cues}
    assert b.starts[1] == starts["A"] and b.starts[3] == starts["Outline"]
    assert b.ends[-1] == secs and b.ends[:-1] == b.starts[1:]


def test_boundary_inside_a_cue_is_interpolated_and_flagged():
    srt, secs = fake_srt(" ".join(SCENES), merge_after=0)   # "...why now? A statement..." share a cue
    cues = timing.parse_srt(srt)
    b = timing.scene_bounds(SCENES, cues, secs)
    assert b.snapped[1] is False and b.snapped[2] is True
    shared = next(c for c in cues if "now? A" in c.text)
    assert shared.start < b.starts[1] < shared.end


def test_the_mid_caption_warning_names_the_time_and_the_nearest_caption():
    cues = [timing.Cue(0.3, 2.0, "a"), timing.Cue(2.0, 6.0, "b"), timing.Cue(6.0, 8.0, "c")]
    said = timing.mid_caption("SC4", 14.5, 5.25, cues)     # a recording of 9.25 s was put in before this scene
    assert said.startswith("SC4: starts mid-caption at 14.50 s of this video (timing interpolated)")
    assert "that is 5.25 s, and the nearest caption starts at 6.00 s" in said
    assert timing.mid_caption("SC2", 3.0, 3.0, cues).endswith("starts at 2.00 s")


def test_unmatched_words_still_give_ordered_boundaries():
    srt, secs = fake_srt(" ".join(SCENES))
    garbled = srt.replace("Committees", "Comities")   # a transcription slip in the captions
    b = timing.scene_bounds(SCENES, timing.parse_srt(garbled), secs)
    assert b.unmatched_words == 1 and b.snapped[2] is False
    assert b.starts == sorted(b.starts) and b.starts[1] < b.starts[2] < b.starts[3]


def test_estimate_for_stand_in_cuts():
    b = timing.estimate_bounds(SCENES, wpm=120)
    assert b.estimated and b.starts[0] == 0.0
    assert b.ends[0] == pytest.approx(len(SCENES[0].split()) / 2.0, abs=0.01)
    cues = timing.estimated_cues(SCENES, b, max_words=4)
    assert " ".join(c.text for c in cues).split() == " ".join(SCENES).split()


def test_remap_moves_cues_and_splits_one_that_straddles_a_cut():
    cues = [timing.Cue(0.0, 2.0, "one two three four"), timing.Cue(2.0, 4.0, "five six seven eight")]
    # cut at 3.0 (inside the second cue); the second scene is placed 10 s later on the final timeline
    out = timing.remap(cues, [(0.0, 3.0, 0.0), (3.0, 4.0, 13.0)])
    assert [(c.start, c.end, c.text) for c in out] == [(0.0, 2.0, "one two three four"), (2.0, 3.0, "five six"),
                                                        (13.0, 14.0, "seven eight")]
    words = " ".join(c.text for c in out).split()
    assert words == "one two three four five six seven eight".split(), "no word lost or repeated"


def test_stand_in_timing_counts_characters_for_scripts_without_spaces():
    from gvlib import timing

    zh = "这是一个用于测试的中文句子，大约二十个字左右。"   # one "word" by spaces, about 5 s spoken
    b = timing.estimate_bounds(["Eight short words make up this English scene.", zh], 150)
    english, chinese = b.ends[0] - b.starts[0], b.ends[1] - b.starts[1]
    assert 3.0 < english < 4.0
    assert 4.0 < chinese < 6.5, "Chinese is timed by its characters, not as one word"


BRAND = {"name_spoken": "The Grad Vault", "name_written": "TheGradVault"}


def _shown(*texts, brand=BRAND):
    """The captions a video shows for narration cues of two seconds each."""
    from gvlib import compose

    end = 2.0 * len(texts)
    seg = compose.Seg({"id": "SC1", "layout": 1}, dur=end, span=(0.0, end))
    cues = [timing.Cue(2.0 * i, 2.0 * i + 2, t) for i, t in enumerate(texts)]
    return [(c.start, c.end, c.text) for c in compose.final_cues(cues, [seg], brand)]


@pytest.mark.parametrize("said,shown", [
    ("Add it to The Grad Vault, our free tool.", "Add it to TheGradVault, our free tool."),
    ("Welcome to the Grad Vault.", "Welcome to TheGradVault."),
    ("The Grad Vault's checklist helps, and The Grad Vault is free.", "TheGradVault's checklist helps, and TheGradVault is free."),
    ('Search for "The Grad Vault" and open it.', 'Search for "TheGradVault" and open it.'),
    ("Join The Grad Vaulting club, or bathe grad vault keys.", "Join The Grad Vaulting club, or bathe grad vault keys."),
])
def test_captions_show_the_brand_as_it_is_written(said, shown):
    assert _shown(said) == [(0.0, 2.0, shown)]


@pytest.mark.parametrize("first,second", [
    ("You won't search again. In The Grad", "Vault, open the school's page."),
    ("You won't search again. In The", "Grad Vault, open the school's page."),
])
def test_a_brand_name_split_over_two_captions_goes_whole_into_the_first(first, second):
    assert _shown(first, second) == [(0.0, 2.0, "You won't search again. In TheGradVault,"),
                                     (2.0, 4.0, "open the school's page.")]


def test_a_caption_that_held_only_the_end_of_the_name_joins_the_one_before():
    first = "When you have decided to apply, move the school into your list in The Grad"
    assert len(first + " Vault.") > 70, "too long for the usual merging of short sentence ends"
    assert _shown(first, "Vault.", "Start with one school today.") == [
        (0.0, 4.0, "When you have decided to apply, move the school into your list in TheGradVault."),
        (4.0, 6.0, "Start with one school today.")]


@pytest.mark.parametrize("brand", [{}, {"name_spoken": "The Grad Vault"}, {"name_written": "TheGradVault"},
                                   {"name_spoken": "The Grad Vault", "name_written": "The Grad Vault"}])
def test_captions_keep_the_narration_when_there_is_no_other_spelling(brand):
    assert _shown("In The Grad Vault, open it.", brand=brand) == [(0.0, 2.0, "In The Grad Vault, open it.")]
