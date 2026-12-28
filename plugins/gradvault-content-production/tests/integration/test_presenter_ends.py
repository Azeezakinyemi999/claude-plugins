"""A presenter seen only at the beginning and the end: the storyboard's rules,
the two orders and their two approvals, the stored voice, and the picture and
sound of the finished video. Synthetic material only; no HeyGen call.

Every scene of the fake voice has its own tone, and the fake presenter's
picture is bright only while a word is said (conftest), so a test can tell
which recording is heard and whether the lips fit."""
from __future__ import annotations

import array
import json
import os
import shutil
import subprocess

import pytest
from conftest import advance, fake_presenter, fake_voice, needs_ffmpeg, run_gv, run_hook

from gvlib import compose, demo, storyboard, timing
from gvlib import voiceover as vo
from gvlib.manifest import Workspace

pytestmark = needs_ffmpeg
LID, SV = "L-01-01", 2
FINAL = f"deliverables/{LID}/en/{LID}-video-v1-s{SV}.mp4"
OPEN, SHUT = (235, 200, 60), (24, 60, 110)        # the fake presenter with an open and a closed mouth
SEEN = ("SC1", "SC2", "SC8")


def ends_storyboard(ws):
    """Two scenes with the presenter, four with the voice alone, a silent card, and the presenter again."""
    sb = demo.storyboard(Workspace(ws))
    s = {x["id"]: x for x in sb["scenes"]}
    order = [({**s["SC1"], "layout": 2, "narration": "Staring at a blank page? Here is the way out."}, ()), (s["SC2"], ()),
             (s["SC4"], ()), ({**s["SC5"], "layout": 3}, ("avatar",)), (s["SC6"], ()), (s["SC7"], ("avatar",)),
             ({**s["SC9"], "hold_seconds": 2}, ()), (s["SC10"], ())]
    sb["scenes"] = [{**{k: v for k, v in x.items() if k not in drop}, "id": f"SC{n}"} for n, (x, drop) in enumerate(order, 1)]
    sb["presenter"] = "ends"
    return sb


def save_approve(ws, tmp, sb):
    p = tmp / "sb.json"
    p.write_text(json.dumps(sb))
    r = run_gv("-w", ws, "storyboard", "save", p, "--note", "test", check=True)
    v = int(r.stdout.split(" storyboard v")[1].split()[0])
    run_gv("-w", ws, "storyboard", "approve", LID, "--version", v, "--note", "synthetic yes", check=True)
    return v


def manifest(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


@pytest.fixture(scope="module")
def ordered(tmp_path_factory):
    """The storyboard is approved and both requests are written."""
    base = tmp_path_factory.mktemp("ends")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        ws = base / "ws"
        run_gv("demo", ws, "--stage", "video", "--no-activate", check=True)
        assert save_approve(ws, base, ends_storyboard(ws)) == SV
        (base / "request.txt").write_text(run_gv("-w", ws, "video", "request", LID, check=True).stdout)
        return ws
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old


@pytest.fixture(scope="module")
def finished(ordered, tmp_path_factory):
    """Both recordings are there and the final video is made: (workspace, voice words, presenter words)."""
    base = tmp_path_factory.mktemp("finished")
    ws = base / "ws"
    shutil.copytree(ordered, ws, symlinks=True)
    req = json.loads((ws / f"videos/{LID}-s{SV}/voice/request.json").read_text())
    # rests as short as the shortest of a real voice: silence has to be added before every scene, and the first
    # pictures of the closing scene have to be held
    sound, answer, said = fake_voice(base / "voice", req["input"]["text"], rest=0.28)
    run_gv("-w", ws, "video", "voice", LID, "--audio", sound, "--words", answer, check=True)
    seen = fake_presenter(ws, sv=SV, rest=0.28)
    r = run_gv("-w", ws, "video", "compose", LID, "--final")
    assert r.returncode == 0, r.stdout + r.stderr
    return ws, said, seen


@pytest.fixture
def ws(ordered, tmp_path):
    shutil.copytree(ordered, tmp_path / "ws", symlinks=True)
    return tmp_path / "ws"


@pytest.fixture
def done(finished, tmp_path):
    shutil.copytree(finished[0], tmp_path / "ws", symlinks=True)
    return tmp_path / "ws"


# ---------------------------------------------------------------- the storyboard

def validate(ws, tmp_path, sb):
    p = tmp_path / "check.json"
    p.write_text(json.dumps(sb))
    r = run_gv("-w", ws, "storyboard", "validate", p)
    return r.returncode, r.stdout


def test_validate_says_how_long_the_presenter_is_on_screen(ws, tmp_path):
    sb = ends_storyboard(ws)
    code, out = validate(ws, tmp_path, sb)
    total, seen = storyboard.narration_seconds(sb, 144), storyboard.render_seconds(sb, 144)
    assert code == 0 and seen < total / 2
    assert f"about {total:.0f} s of narration in one voice recording" in out and f"on screen for about {seen:.0f} s" in out


def test_a_new_storyboard_has_to_say_when_the_presenter_is_seen(ws, tmp_path):
    sb = ends_storyboard(ws)
    del sb["presenter"]
    code, out = validate(ws, tmp_path, sb)
    assert code == 1 and 'say when the presenter is seen: "presenter": "ends"' in out and "paid by the second" in out
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('presenter = "ends"', 'presenter = "throughout"'))
    assert validate(ws, tmp_path, sb)[0] == 0, "with the other setting an older storyboard is read as it always was"


def _middle(sb):
    sb["scenes"][3].update(layout=2)


def _recording(sb):
    s = sb["scenes"]
    s[4], s[5] = s[5], s[4]                            # the diagram follows the recording, so it is in the middle
    s[4]["avatar"] = {"position": "top-right"}


def _all(sb):
    sb["scenes"] = [sb["scenes"][0], sb["scenes"][1], sb["scenes"][7]]


def _none(sb):
    sb["scenes"] = sb["scenes"][2:7]


def _native(sb):
    sb["composition"] = "native"
    sb["scenes"] = [s for s in sb["scenes"] if s["layout"] != 2]
    for s in sb["scenes"]:
        s.pop("transition", None)


@pytest.mark.parametrize("change, message", [
    (_middle, "SC4: the presenter is seen only at the beginning and the end"),
    (_recording, "SC6: the presenter is seen only at the beginning and the end"),
    (_all, "every narrated scene shows the presenter"), (_none, "no scene shows the presenter"),
    (_native, "needs local composition")])
def test_what_does_not_fit_a_presenter_at_the_ends_is_refused(ws, tmp_path, change, message):
    sb = ends_storyboard(ws)
    change(sb)
    code, out = validate(ws, tmp_path, sb)
    assert code == 1 and message in out, out


def test_one_missing_end_is_a_warning(ws, tmp_path):
    sb = ends_storyboard(ws)
    sb["scenes"] = sb["scenes"][:7]
    code, out = validate(ws, tmp_path, sb)
    assert code == 0 and "WARN  the presenter is not seen at the end" in out


def test_only_the_presenters_part_counts_for_the_render_limit(ws, tmp_path):
    sb = ends_storyboard(ws)
    sb["scenes"][3]["narration"] = " ".join([sb["scenes"][3]["narration"]] * 5)      # far over 60 s, said by the voice
    code, out = validate(ws, tmp_path, sb)
    assert storyboard.narration_seconds(sb, 144) > 60 and "render limit" not in out
    sb = ends_storyboard(ws)
    sb["scenes"][1]["narration"] = " ".join([sb["scenes"][1]["narration"]] * 12)
    code, out = validate(ws, tmp_path, sb)
    assert code == 1 and "the presenter's part runs about" in out and "the render limit is 60 s" in out


def test_the_first_draft_has_the_presenter_at_the_ends(ws, tmp_path):
    run_gv("-w", ws, "storyboard", "new", LID, "--out", tmp_path / "sk.json", check=True)
    sk = json.loads((tmp_path / "sk.json").read_text())
    assert sk["presenter"] == "ends" and [s["layout"] for s in sk["scenes"]] == [2, 3, 3, 5, 1]
    assert sk["scenes"][0]["visual"]["kind"] == "card"
    assert [s["visual"] for s in sk["scenes"][1:3]] == [{"kind": "slide", "slide": 4}, {"kind": "slide", "slide": 5}]


# ---------------------------------------------------------------- the two orders

def test_request_writes_two_orders_with_their_own_quotes(ordered):
    sb = json.loads((ordered / f"lessons/{LID}/storyboards/v{SV}/storyboard.json").read_text())
    said = [x["narration"] for x in sb["scenes"] if x.get("narration")]
    seen = [x["narration"] for x in sb["scenes"] if x["id"] in SEEN]
    voice = json.loads((ordered / f"videos/{LID}-s{SV}/voice/request.json").read_text())
    assert voice["tool"] == "create_speech_without_player" and voice["input"]["text"].split("\n\n") == said
    assert voice["input"]["voiceId"] == demo.DEMO_VOICE and voice["input"]["withTimestamps"] is True
    assert voice["input"]["language"] == "en" and "model" not in voice["input"]
    rec = manifest(ordered)["videos"][LID][str(SV)]
    render = json.loads((ordered / rec["request"]).read_text())
    assert render["tool"] == "create_video_from_avatar" and render["input"]["script"].split("\n\n") == seen
    out = (ordered.parent / "request.txt").read_text()
    assert "1. the voice, for the whole lesson" in out and "2. the presenter, for the beginning and the end" in out
    assert out.count("quote: ") == 2 and "Speak the whole narration" in out and "of the beginning and the end only" in out


def test_a_limit_of_one_paid_call_is_pointed_out(ws):
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace("max_paid_calls_per_session = 3", "max_paid_calls_per_session = 1"))
    assert "needs two paid calls" in run_gv("-w", ws, "video", "request", LID, check=True).stdout


def test_each_order_needs_its_own_yes_and_goes_out_once(ws):
    advance(ws, "production", "S1")
    voice = json.loads((ws / f"videos/{LID}-s{SV}/voice/request.json").read_text())
    rec = manifest(ws)["videos"][LID][str(SV)]
    render = json.loads((ws / rec["request"]).read_text())

    def refused(req, **over):
        code, d, _ = run_hook({"tool_name": f"mcp__heygen__{req['tool']}", "tool_input": {**req["input"], **over},
                               "session_id": "S1", "cwd": str(ws), "hook_event_name": "PreToolUse"})
        return code == 0 and bool(d) and d["hookSpecificOutput"]["permissionDecision"] == "deny"

    assert refused(voice) and refused(render), "no yes yet"
    run_gv("-w", ws, "approve", "--request", ws / f"videos/{LID}-s{SV}/voice/request.json", "--quote", "synthetic quote",
           "--words", "synthetic yes", "--session", "S1", check=True)
    assert refused(render), "a yes to the voice is not a yes to the render"
    assert refused(voice, text=voice["input"]["text"] + " More."), "other words are not the approved ones"
    assert not refused(voice)
    assert refused(voice), "the same yes never orders twice"
    out = run_gv("-w", ws, "video", "request", LID, check=True).stdout
    assert "was already sent" in out and "gv.py video voice" in out


# ---------------------------------------------------------------- the voice

def test_the_voice_is_stored_only_when_it_says_exactly_these_words(ws, tmp_path):
    text = json.loads((ws / f"videos/{LID}-s{SV}/voice/request.json").read_text())["input"]["text"]
    r = run_gv("-w", ws, "video", "compose", LID, "--final")
    assert r.returncode == 1 and "voice recording" in r.stderr and "is missing" in r.stderr
    sound, answer, _ = fake_voice(tmp_path / "other", text.replace("Staring", "Looking"))
    r = run_gv("-w", ws, "video", "voice", LID, "--audio", sound, "--words", answer)
    assert r.returncode == 1 and "the script says 'Staring'" in r.stderr
    sound, answer, said = fake_voice(tmp_path / "right", text)
    short = tmp_path / "short.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-t", "8", "-i", str(sound), str(short)], check=True)
    r = run_gv("-w", ws, "video", "voice", LID, "--audio", short, "--words", answer)
    assert r.returncode == 1 and "its last word ends at" in r.stderr
    assert not (ws / f"videos/{LID}-s{SV}/voice/words.json").exists(), "nothing is stored when it does not fit"
    run_gv("-w", ws, "video", "voice", LID, "--audio", sound, "--words", answer, "--dry-run", check=True)
    assert "voice" not in manifest(ws)["videos"][LID][str(SV)]
    out = run_gv("-w", ws, "video", "voice", LID, "--audio", sound, "--words", answer, check=True).stdout
    assert "the storyboard's words exactly" in out
    folder = ws / f"videos/{LID}-s{SV}/voice"
    assert "Signature" not in "".join(f.read_text() for f in folder.glob("*.json")), "no signed link is kept"
    status = json.loads(run_gv("-w", ws, "video", "status", LID, check=True).stdout)
    row = next(r for r in status["requests"] if r["storyboard_version"] == SV)
    assert row["presenter"] == "ends" and row["voice"].endswith("voice/voice.wav")


def test_the_whole_lesson_can_be_heard_before_the_render_is_ordered(ws, tmp_path):
    estimated = json.loads(run_gv("-w", ws, "video", "compose", LID, "--stand-in", "--json", check=True).stdout)
    assert estimated["estimated_timing"] and estimated["problems"] == []
    text = json.loads((ws / f"videos/{LID}-s{SV}/voice/request.json").read_text())["input"]["text"]
    sound, answer, said = fake_voice(tmp_path / "v", text)
    run_gv("-w", ws, "video", "voice", LID, "--audio", sound, "--words", answer, check=True)
    r = json.loads(run_gv("-w", ws, "video", "compose", LID, "--stand-in", "--json", check=True).stdout)
    assert r["stand_in"] and not r["estimated_timing"] and r["problems"] == []
    assert [s["audio"] for s in r["scenes"]] == ["voice"] * 6 + ["silent", "voice"], "the voice says the presenter's scenes too"
    heard = _words(_sound(ws / r["path"]))
    for s, hz in zip([s for s in r["scenes"] if s["audio"] == "voice"], range(300, 700, 40)):
        assert _tones(heard, s) == {hz}, s["id"]


# ---------------------------------------------------------------- the finished video

def _sound(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return array.array("h", raw)


def _words(pcm, step=0.005):
    """[(start, end, tone)] of every word heard: between the silences around it."""
    n = int(16000 * step)
    loud = [sum(x * x for x in pcm[k:k + n]) / n > (0.0056 * 32768) ** 2 for k in range(0, len(pcm) - n, n)] + [False]
    out, on = [], None
    for k, there in enumerate(loud):
        if there and on is None:
            on = k
        elif not there and on is not None:
            part = pcm[(on + 2) * n:(k - 2) * n]
            up = [i for i, (x, y) in enumerate(zip(part, part[1:])) if x < 0 <= y]
            if len(up) > 5:
                out.append((on * step, k * step, 16000 * (len(up) - 1) / (up[-1] - up[0])))
            on = None
    return out


def _tones(heard, scene):
    """The tones of all the words in a scene, to the nearest of the test's (40 Hz apart)."""
    a, z = scene["start"], scene["start"] + scene["seconds"]
    return {20 * round(hz / 20) for x, y, hz in heard if a - 0.02 <= x and y <= z + 0.02}


def _picture(path, x, y):
    """The colour of one place in every picture of the video."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"crop=16:16:{x}:{y},scale=1:1:flags=area,format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]


def _near(px, rgb, tol=40):
    return all(abs(a - b) <= tol for a, b in zip(px, rgb))


@pytest.fixture(scope="module")
def film(finished):
    ws, said, seen = finished
    d = manifest(ws)["deliverables"][f"D-{LID}-video-en-mp4"]
    return {"ws": ws, "d": d, "scenes": {s["id"]: s for s in d["scenes"]}, "heard": _words(_sound(ws / FINAL)), "path": ws / FINAL,
            "said": said, "seen": seen}


def test_the_final_video_passes_its_checks_and_names_all_it_is_made_of(film):
    d = film["d"]
    assert d["qa"] == {**d["qa"], "automated": "pass", "problems": []} and d["path"] == FINAL
    assert {"voice", "voice word times", "render", "render captions"} <= set(d["input_files"])
    assert [(s["id"], s["audio"]) for s in d["scenes"]] == [
        ("SC1", "avatar"), ("SC2", "avatar"), ("SC3", "voice"), ("SC4", "voice"), ("SC5", "voice"), ("SC6", "voice"),
        ("SC7", "silent"), ("SC8", "avatar")]
    assert abs(compose.probe(film["path"])["duration"] - d["seconds"]) < 0.05


def test_every_scene_speaks_from_the_right_recording(film):
    want = {"SC1": 800, "SC2": 840, "SC3": 380, "SC4": 420, "SC5": 460, "SC6": 500, "SC8": 880}
    assert {sid: _tones(film["heard"], film["scenes"][sid]) for sid in want} == {sid: {hz} for sid, hz in want.items()}


def test_no_word_is_clipped_and_the_rests_are_even(film):
    """Every word is heard, for as long as it was said, and from the real end
    of a scene's last word to the start of the next one is always the same."""
    seen, said, heard = film["seen"], film["said"], film["heard"]
    spoken = [w for row in (seen[0], seen[1], said[2], said[3], said[4], said[5], seen[2]) for w in row]
    assert len(heard) == len(spoken)
    for (word, a, _, z), (x, y, _) in zip(spoken, heard):
        assert y - x == pytest.approx(z - a, abs=0.02), word
    sc, k = film["scenes"], 0
    ends = {}
    for sid, row in zip(("SC1", "SC2", "SC3", "SC4", "SC5", "SC6", "SC8"), (seen[0], seen[1], *said[2:6], seen[2])):
        ends[sid] = (heard[k][0], heard[k + len(row) - 1][1])
        k += len(row)
    for one, two in (("SC2", "SC3"), ("SC3", "SC4"), ("SC4", "SC5"), ("SC5", "SC6")):
        assert ends[two][0] - ends[one][1] == pytest.approx(vo.BEFORE + vo.AFTER, abs=0.04), (one, two)   # lengths are whole pictures
    for sid in ("SC3", "SC4", "SC5", "SC6", "SC8"):       # by the pictures' clock: nothing is lost on the way to the end
        assert ends[sid][0] - sc[sid]["start"] == pytest.approx(vo.BEFORE, abs=0.025), sid
    assert film["d"]["seconds"] - ends["SC8"][1] == pytest.approx(vo.LAST, abs=0.05)


def test_the_lips_move_with_the_words_to_the_very_end(film):
    """The presenter's picture is bright while a word is said: the first and
    the last scene, after six others, are both in step with the sound."""
    whole = _picture(film["path"], 640, 300)
    for sid in ("SC2", "SC8"):
        s = film["scenes"][sid]
        a, z = s["start"] + (0.6 if s["transition"] != "cut" else 0.05), s["start"] + s["seconds"] - 0.05
        looked = wrong = 0
        for n in range(int(a * 30) + 1, int(z * 30)):
            t = (n + 0.5) / 30
            if any(x + 0.06 <= t <= y - 0.06 for x, y, _ in film["heard"]):
                want = OPEN
            elif not any(x - 0.06 <= t <= y + 0.06 for x, y, _ in film["heard"]):
                want = SHUT
            else:
                continue                                   # the edge of a word
            looked += 1
            wrong += not _near(whole[n], want)
        assert wrong == 0 and looked > 40, (sid, wrong, looked)


def test_the_mouth_is_closed_while_nobody_speaks(film):
    whole, sc = _picture(film["path"], 640, 300), film["scenes"]
    last = sc["SC2"]
    for t in (last["start"] + last["seconds"] - 0.2, last["start"] + last["seconds"] - 0.05):
        assert _near(whole[int(t * 30)], SHUT), "after the last word of the opening"
    end = film["d"]["seconds"]
    assert _near(whole[int((end - 0.2) * 30)], SHUT) and _near(whole[-1], SHUT), "after the last word of the video"


def test_the_presenter_is_seen_only_at_the_beginning_and_the_end(film):
    left, right = _picture(film["path"], 200, 300), _picture(film["path"], 1150, 300)
    for sid, s in film["scenes"].items():
        n = int((s["start"] + s["seconds"] * 0.6) * 30)
        there = [any(_near(p[n], c, 25) for c in (OPEN, SHUT)) for p in (left, right)]
        assert there == {"SC1": [False, True], "SC2": [True, True], "SC8": [True, True]}.get(sid, [False, False]), sid


def test_the_captions_say_every_word_in_its_own_scene(film):
    ws = film["ws"]
    sb = json.loads((ws / f"lessons/{LID}/storyboards/v{SV}/storyboard.json").read_text())
    cues = timing.parse_srt((ws / FINAL.replace(".mp4", ".srt")).read_text())
    assert timing.tokens(" ".join(c.text for c in cues)) == timing.tokens(storyboard.script_text(sb))
    assert all(a.end <= b.start + 0.001 for a, b in zip(cues, cues[1:])), "never two at once"
    for sc in sb["scenes"]:
        s = film["scenes"][sc["id"]]
        mine = [c for c in cues if s["start"] - 0.05 <= c.start < s["start"] + s["seconds"] - 0.05]
        assert timing.tokens(" ".join(c.text for c in mine)) == timing.tokens(sc.get("narration") or ""), sc["id"]
        assert all(c.end <= s["start"] + s["seconds"] + 0.05 for c in mine)


# ---------------------------------------------------------------- later changes

def test_a_change_of_layout_needs_no_new_order(done, tmp_path):
    sb = ends_storyboard(done)
    sb["scenes"][6]["hold_seconds"] = 3
    assert save_approve(done, tmp_path, sb) == 3
    r = json.loads(run_gv("-w", done, "video", "request", LID, "--json", check=True).stdout)
    assert r["action"] == "duplicate" and r["render_of"] == SV and r["voice"]["action"] == "recorded"
    r = run_gv("-w", done, "video", "compose", LID, "--final", "--json", check=True)
    res = json.loads(r.stdout)
    assert res["action"] == "built" and res["path"].endswith("-s3.mp4") and res["problems"] == []


def test_a_changed_middle_needs_only_a_new_voice(done, tmp_path):
    sb = ends_storyboard(done)
    sb["scenes"][2]["narration"] = "Build it in these four parts: opening, fit, evidence and close."
    save_approve(done, tmp_path, sb)
    r = json.loads(run_gv("-w", done, "video", "request", LID, "--json", check=True).stdout)
    assert r["action"] == "duplicate" and r["render_of"] == SV and r["voice"]["action"] == "requested"
    r = run_gv("-w", done, "video", "compose", LID, "--final")
    assert r.returncode == 1 and "voice recording" in r.stderr and "says other words" in r.stderr


def test_a_changed_recording_is_noticed(done):
    voice = done / f"videos/{LID}-s{SV}/voice/voice.wav"
    voice.write_bytes(voice.read_bytes() + b"\0\0")
    rows = {x["id"]: x for x in json.loads(run_gv("-w", done, "deliverables", "list", "--json", check=True).stdout)}
    row = rows[f"D-{LID}-video-en-mp4"]
    assert row["state"] == "outdated" and any("voice" in w for w in row["reasons"])
    r = run_gv("-w", done, "video", "compose", LID, "--final")
    assert r.returncode == 1 and "was changed after it was stored" in r.stderr


def test_a_render_of_the_ends_is_not_dubbed(done):
    toml = done / "gradvault.toml"
    toml.write_text(toml.read_text().replace('enabled = ["en"]', 'enabled = ["en", "es"]'))
    r = run_gv("-w", done, "video", "dub", LID, "--lang", "es", "--asset-id", "a1")
    assert r.returncode == 1 and "holds only the beginning and the end" in r.stderr


def test_changing_the_setting_does_not_outdate_a_finished_video(done):
    toml = done / "gradvault.toml"
    assert 'presenter = "ends"' in toml.read_text()
    toml.write_text(toml.read_text().replace('presenter = "ends"', 'presenter = "throughout"'))
    rows = {x["id"]: x for x in json.loads(run_gv("-w", done, "deliverables", "list", "--json", check=True).stdout)}
    assert rows[f"D-{LID}-video-en-mp4"]["state"] == "current"
