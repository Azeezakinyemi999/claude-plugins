"""voiceover.py: word times, quiet places, captions, and where every scene of
a video with two recordings is; and compose.py: that each scene is heard, and
its presenter seen, exactly there. Synthetic sound only."""
from __future__ import annotations

import array
import json
import random
import subprocess
import wave

import pytest
from conftest import fake_voice, needs_ffmpeg, spoken_words, write_tones

from gvlib import compose, timing
from gvlib import voiceover as vo

TEXT = ("Staring at a blank page?\n\nA statement answers three questions. Write them down, one by one.\n\n"
        "Build it in four parts: opening, fit, evidence and close.\n\nSo start with the outline today.")


def said_of(text):
    return [[(w, a, b) for w, a, b, _ in r] for r in spoken_words(text.split("\n\n"))]


# ---------------------------------------------------------------- words

def test_the_answer_of_the_speech_tool_is_read_in_every_shape_it_comes_in():
    words = [{"text": "You", "start_time": 0.3, "end_time": 0.4}, {"text": "start", "start_time": 0.5, "end_time": 0.7}]
    want = [("You", 0.3, 0.4), ("start", 0.5, 0.7)]
    assert vo.read_answer({"audio_url": "x", "duration": 9.5, "original_words": words}) == (want, 9.5)
    assert vo.read_answer({"result": {"duration": 9.5, "original_words": words}}) == (want, 9.5)
    assert vo.read_answer({"words": [{"word": "You", "start": 0.3, "end": 0.4}]})[0] == [("You", 0.3, 0.4)]
    assert vo.read_answer([["You", 0.3, 0.4], ["start", 0.5, 0.7]]) == (want, None)


@pytest.mark.parametrize("bad, why", [
    ({"audio_url": "x", "duration": 3}, "withTimestamps"),
    ({"original_words": None}, "cannot be read"),
    ([], "empty"),
    ([["You", 0.3, 0.4], ["start", 0.2, 0.7]], "backwards"),
    ([["You", "soon", 0.4]], "cannot be read"),
])
def test_word_times_that_cannot_be_used_are_refused(bad, why):
    with pytest.raises(vo.VoiceError, match=why):
        vo.read_answer(bad)


def test_words_are_matched_exactly_and_a_word_written_as_two_is_joined():
    scenes = ["School B\u2019s page \u2014 open it.".split(), ["Done."]]
    spoken = [("School", 0, 1), ("B", 1, 2), ("'s", 2, 3), ("page", 3, 4), ("open", 5, 6), ("it", 6, 7), ("done", 8, 9)]
    got = vo.match(scenes, spoken)
    assert got[0][1] == ("B\u2019s", 1, 3) and got[0][3] == ("\u2014", 4, 4) and got[1] == [("Done.", 8, 9)]


@pytest.mark.parametrize("spoken, why", [
    ([("Open", 0, 1), ("the", 1, 2), ("page", 2, 3)], "other words"),
    ([("Open", 0, 1)], "ends before the script"),
    ([("Open", 0, 1), ("it", 1, 2), ("now", 2, 3), ("please", 3, 4)], "says more than the script"),
])
def test_a_recording_of_other_words_is_refused(spoken, why):
    with pytest.raises(vo.VoiceError, match=why):
        vo.match([["Open", "it."]], spoken)


def test_words_in_other_scripts_are_matched_too():
    zh = vo.match([["\u4f60\u597d\uff0c\u4e16\u754c\u3002"]], [("\u4f60", 0, 1), ("\u597d", 1, 2), ("\u4e16\u754c", 2, 3)])
    assert zh == [[("\u4f60\u597d\uff0c\u4e16\u754c\u3002", 0, 3)]]
    assert vo.match([["\u00c9cole", "d\u2019\u00e9t\u00e9."]], [("\u00e9cole", 0, 1), ("d'", 1, 2), ("\u00e9t\u00e9", 2, 3)])[0][1][2] == 3


# ---------------------------------------------------------------- the sound

@needs_ffmpeg
def test_a_rest_is_found_by_the_sound_not_by_the_given_times(tmp_path):
    rows = spoken_words(TEXT.split("\n\n"), early=0.18)
    s = vo.Sound(write_tones(tmp_path / "a.wav", rows, [300, 340, 380, 420], rows[-1][-1][3] + 0.3))
    for one, two in zip(rows, rows[1:]):
        end, cut, start = s.rest(*vo.joint([w[:3] for w in one], [w[:3] for w in two]))
        assert end == pytest.approx(one[-1][3], abs=0.02), "the real end of the last word, 0.18 s after the given one"
        assert start == pytest.approx(two[0][1], abs=0.02) and end < cut < start


@needs_ffmpeg
def test_the_short_closed_moment_inside_a_word_is_not_taken_for_a_rest(tmp_path):
    row = [("da", 0.2, 0.5, 0.5), ("tes.", 0.56, 0.8, 0.8), ("So", 1.3, 1.6, 1.6)]
    s = vo.Sound(write_tones(tmp_path / "a.wav", [row], [300], 2.0))
    end, cut, start = s.rest(0.45, 1.4)
    assert end == pytest.approx(0.8, abs=0.02) and start == pytest.approx(1.3, abs=0.02)


@needs_ffmpeg
def test_both_recordings_come_out_equally_loud(tmp_path):
    rows = spoken_words(TEXT.split("\n\n"))
    n = rows[-1][-1][3] + 0.3
    quiet = vo.Sound(write_tones(tmp_path / "q.wav", rows, [300] * 4, n, level=0.05))
    loud = vo.Sound(write_tones(tmp_path / "l.wav", rows, [300] * 4, n, level=0.7))
    got = [vo.loudness(vo.prepared(x, tmp_path / f"{i}.wav"))[0] for i, x in enumerate((quiet, loud))]
    assert got == [pytest.approx(vo.LOUD, abs=0.4)] * 2


@needs_ffmpeg
def test_a_sound_that_does_not_fit_its_word_times_is_reported(tmp_path):
    text = TEXT + "\n\nThen write the first part.\n\nRead it aloud, and change what sounds wrong.\n\nShow it to a friend."
    sound, _, _ = fake_voice(tmp_path, text)
    s, said = vo.Sound(sound), said_of(text)
    assert vo.recording_problems(s, said, s.seconds) == []
    assert "word times are for" in vo.recording_problems(s, said, s.seconds + 2)[0]
    assert "its last word ends" in vo.recording_problems(s, [[(w, a + 60, b + 60) for w, a, b in r] for r in said])[0]
    steady = vo.Sound(write_tones(tmp_path / "steady.wav", [[("x", 0, s.seconds, s.seconds)]], [300], s.seconds))
    assert "different recordings" in vo.recording_problems(steady, said, s.seconds)[0]


# ---------------------------------------------------------------- captions

def test_captions_from_word_times_follow_the_sentences():
    words = said_of("When a school asks for it, you open one page and copy the line. Then you close it.")[0]
    cues = vo.lines(words)
    assert " ".join(c.text for c in cues) == " ".join(w for w, _, _ in words), "every word once, in order"
    assert all(len(c.text) <= vo.CAPTION for c in cues) and any(c.text.startswith("Then you close it") for c in cues)
    assert all(len(c.text.split()) > 1 for c in cues), "no word stands alone"
    assert cues[0].start == words[0][1] and cues[-1].end == words[-1][2]


def test_a_sentence_without_spaces_is_cut_into_captions():
    text = "\u5199" * 100 + "\u3002"
    cues = vo.lines([(text, 1.0, 11.1)], english=False)
    assert len(cues) == 3 and "".join(c.text for c in cues) == text and all(len(c.text) <= vo.CAPTION for c in cues)
    assert cues[0].start == 1.0 and cues[-1].end == pytest.approx(11.1)


def test_a_caption_two_scenes_share_is_split_at_the_word():
    cues = [timing.Cue(0, 2, "Open the page."), timing.Cue(2, 6, "Copy it. So start today."), timing.Cue(6, 8, "Do it now.")]
    got = timing.split_by_scene(cues, ["Open the page. Copy it.", "So start today. Do it now."])
    assert [(k, c.text) for k, c in got] == [(0, "Open the page."), (0, "Copy it."), (1, "So start today."), (1, "Do it now.")]
    assert got[1][1].end == got[2][1].start == pytest.approx(2 + 4 * 2 / 5)


def test_a_caption_word_the_script_does_not_have_stays_in_its_scene():
    cues = [timing.Cue(0, 2, "Open uh the page."), timing.Cue(2, 4, "So start today.")]
    assert [k for k, _ in timing.split_by_scene(cues, ["Open the page.", "So start today."])] == [0, 1]


def test_the_word_times_file_is_plain_json(tmp_path):
    _, answer, rows = fake_voice(tmp_path, TEXT)
    spoken, seconds = vo.read_answer(json.loads(answer.read_text()))
    assert len(vo.match([p.split() for p in TEXT.split("\n\n")], spoken)) == 4 and seconds > rows[-1][-1][3]


# ---------------------------------------------------------------- sound and picture stay together

def seg(n, source, start=0.0, seconds=0.0, lead=0.0, dur=2.0, **more):
    return compose.Seg({"id": f"SC{n}", "layout": 1}, dur=round(dur * compose.FPS) / compose.FPS, audio=source, lead=lead,
                       span=(start, start + seconds) if seconds else None, exact=True, **more)


def in_order(segs):
    t = 0.0
    for s in segs:
        s.final_start, t = round(t, 3), t + s.dur
    return segs


@needs_ffmpeg
def test_every_scene_is_heard_at_the_very_sample_it_was_planned_for(tmp_path):
    """The silence before one scene's words must not move the next scenes.
    ffmpeg's delay leaves a gap in the time stamps; a real voice, with rests
    under 0.4 s, once came 72 ms before the lips because of it."""
    rnd, sources = random.Random(7), {}
    for name in ("avatar", "voice"):
        noise = array.array("h", (rnd.randrange(-9000, 9000) for _ in range(12 * compose.RATE)))
        both = array.array("h", bytes(4 * len(noise)))
        both[0::2] = both[1::2] = noise
        with wave.open(str(tmp_path / f"{name}.wav"), "wb") as w:
            w.setnchannels(2), w.setsampwidth(2), w.setframerate(compose.RATE)
            w.writeframes(both.tobytes())
        sources[name] = noise
    segs = in_order([seg(1, "avatar", 0.03, 1.5, dur=1.8), seg(2, "voice", 1.0, 2.0, 0.115, 2.4), seg(3, "voice", 3.4, 1.2, 0.09, 1.5),
                     seg(4, "silent", dur=1.0), seg(5, "voice", 5.123, 2.0, 0.2, 2.5), seg(6, "voice", 8.0, 1.9, 0.01, 2.2),
                     seg(7, "avatar", 6.44, 2.0, 0.03, 2.6)])
    for s in segs:
        s.fade = (True, True)
    out = compose.build_audio(segs, tmp_path / "avatar.wav", tmp_path / "out.wav", tmp_path / "voice.wav")
    with wave.open(str(out), "rb") as w:
        got = array.array("h", w.readframes(w.getnframes()))[0::2]
    assert len(got) == sum(round(s.dur * compose.FPS) for s in segs) * 1600
    at = 0
    for s in segs:
        if s.span:
            here, there = at + round(s.lead * compose.RATE), round(s.span[0] * compose.RATE)
            assert all(abs(got[here + k] - sources[s.audio][there + k]) <= 1 for k in range(1000, 40000, 7)), s.scene["id"]
            assert not any(got[at:here]), "silence before the words"
        at += round(s.dur * compose.RATE)


def test_a_sound_that_is_not_as_long_as_the_pictures_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(compose, "_run", lambda cmd, **_: write_tones(tmp_path / "out.wav", [[("x", 0, 1, 1)]], [300], 1.93))
    with pytest.raises(compose.ComposeError, match="70.0 ms shorter than the pictures"):
        compose.build_audio([seg(1, "silent", dur=2.0)], tmp_path / "none.mp4", tmp_path / "out.wav")


@needs_ffmpeg
@pytest.mark.parametrize("start, lead, first", [(0.03, 0.0, 0.0), (0.02, 0.21, 0.0), (3.002, 0.0, 0.0), (3.251, 0.25, 3.10), (3.4, 0.03, 0.0)])
def test_the_picture_is_the_one_that_belongs_to_the_voice(tmp_path, start, lead, first):
    """The render has 25 pictures a second and the video 30, so half a picture
    is the best that can be done, wherever the scene is cut."""
    grey = b"".join(bytes([20 + n]) * 256 for n in range(200))                       # every picture has its own grey
    clip = tmp_path / "clip.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s", "16x16", "-r", "25", "-i", "-", "-c:v",
                    "ffv1", str(clip)], input=grey, check=True)
    s = seg(1, "avatar", start, 2.4, lead, 2.5 + lead, face=(first, 7.9))
    args, chain = compose._avatar_chain(s, 8.0)
    raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-i", str(clip), "-vf", chain + ",format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    shown = [(raw[i] - 20) / 25 for i in range(0, len(raw), 256)][:round(s.dur * 30)]   # when each one is said in the render
    assert len(shown) == round(s.dur * 30) and min(shown) >= first - 0.001 and max(shown) <= 7.9
    # not the pictures that are held, and not the scene's very first one: ffmpeg drops the picture that is on when it cuts
    off = [p + 0.02 - (start - lead + (k + 0.5) / 30) for k, p in enumerate(shown) if k and start - lead + k / 30 > first + 0.04]
    assert len(off) > 60 and max(map(abs, off)) < 0.034, "the middle of the picture against the middle of its moment"
    assert abs(sum(off) / len(off)) < 0.008, "and on average at the same time"


@needs_ffmpeg
def test_words_that_come_early_or_late_are_found_in_the_finished_sound(tmp_path):
    rows = spoken_words(TEXT.split("\n\n"))
    s = vo.Sound(write_tones(tmp_path / "a.wav", rows, [300, 340, 380, 420], rows[-1][-1][3] + 0.3))
    edges = [0.0, *(b[0][1] - 0.2 for b in rows[1:]), s.seconds]
    segs = [seg(n, "voice", a, z - a, dur=z - a) for n, (a, z) in enumerate(zip(edges, edges[1:]), 1)]
    for x in segs:
        x.final_start, x.dur = x.span[0], x.span[1] - x.span[0]
    assert vo.misplaced(s, segs, {"voice": s}) == []
    segs[2].final_start += 0.07                            # planned 70 ms behind the place where the words are heard
    segs[3].final_start -= 0.05
    assert vo.misplaced(s, segs, {"voice": s}) == ["SC3: its words are heard 70 ms too early", "SC4: its words are heard 50 ms too late"]
