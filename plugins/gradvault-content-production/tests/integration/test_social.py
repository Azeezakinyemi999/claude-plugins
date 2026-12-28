"""The folders to post from, made for real: an upright clip that shows the
right picture at every change, every file in its place, nothing of the user's
replaced, and the step that comes after a video's pack. Synthetic media only."""
from __future__ import annotations

import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import social_plans as sp
import visibility_packs as vp
from conftest import needs_ffmpeg, run_gv
from PIL import Image

from gvlib import jsonio, social, upright, visual
from gvlib import visibility as vis
from gvlib import visibility_rules as rules
from gvlib.config import load
from gvlib.manifest import Workspace
from gvlib.timing import Cue
from gvlib.upright import Clip, Presenter, Shot, UprightError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "integration"))
from test_video import FINAL, VID, built, composed  # noqa: E402, F401
from test_visibility import _plan, _set  # noqa: E402

pytestmark = needs_ffmpeg

RED, GREEN, BLUE, YELLOW, ROSE = "#c03030", "#30a040", "#3048c8", "#d8c020", "#d86090"
SAID = [(2.0, 5.0, "Asking isn't enough."), (5.1, 9.6, "Only the yes counts."), (9.8, 20.0, "Write down the day you asked, and the day they agreed."),
        (20.4, 28.0, "Then you never have to guess.")]


def _colours(path: Path, parts, sound="sine=f=300", size="640x360"):
    """A wide video whose colour says which part of it one sees: [(colour, seconds)].
    Like every finished video it says which kind of colours it has (BT.709)."""
    total, args, names = sum(s for _, s in parts), [], ""
    for i, (c, s) in enumerate(parts):
        args += ["-f", "lavfi", "-i", f"color=c={c.replace('#', '0x')}:s={size}:r=25:d={s}"]
        names += f"[{i}:v]"
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, "-f", "lavfi", "-i", f"{sound}:d={total}" if "sine" in sound else sound,
                    "-filter_complex", f"{names}concat=n={len(parts)}:v=1[v]", "-map", "[v]", "-map", f"{len(parts)}:a", "-t", str(total), "-c:v", "libx264",
                    "-preset", "ultrafast", "-g", "25", "-pix_fmt", "yuv420p", *upright.BT709, "-c:a", "aac", str(path)], check=True)
    return path


def _srt(path: Path, rows=SAID):
    def f(x):
        ms = round(x * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    path.write_text("".join(f"{i}\n{f(a)} --> {f(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(rows, 1)))
    return path


def _seen(clip: Path, at: float, xy, tmp: Path) -> str:
    """Which of the test's colours stands at that place at that second."""
    png = visual.still(clip, at, tmp / "seen.png")
    with Image.open(png) as im:
        p = im.convert("RGB").getpixel(xy)
    near = {name: max(abs(a - b) for a, b in zip(p, visual.rgb(c))) for name, c in
            (("red", RED), ("green", GREEN), ("blue", BLUE), ("yellow", YELLOW), ("rose", ROSE))}
    best = min(near, key=near.get)
    return best if near[best] < 40 else f"none of them ({p})"


# ---------------------------------------------------------------- one clip

def test_a_clip_shows_the_right_picture_at_every_change(tmp_path):
    """The wide video moves on at 10, 20 and 28 s. The clip must begin its
    third shot after that movement (hold), keep its picture when the next
    scene already comes in (stay), and show nothing of what follows its last
    word. The presenter's own clip has three yellow seconds before the wide
    video begins (shift)."""
    wide = _colours(tmp_path / "wide.mp4", [(RED, 10), (GREEN, 10), (BLUE, 8), (YELLOW, 2)])
    me = _colours(tmp_path / "me.mp4", [(YELLOW, 5), (ROSE, 10)])
    view = (100, 60, 540, 300)
    clip = Clip(wide, 2.0, 28.0, ["Asking", "*isn't enough*"],
                [Shot(2.0, 5.0, big=True), Shot(5.0, 9.5, view=view, label="Example data"), Shot(9.5, 20.3, view=view, hold=1.0, stay=19.8), Shot(20.3, 28.0, view=view)],
                [Cue(a, z, t) for a, z, t in SAID], [Presenter(me, 0, 9.5, 3.0)])
    cfg, out = sp.settings(), tmp_path / "out" / "clip.mp4"
    r = upright.make(clip, cfg, out, tmp_path / "tmp")
    _, top = upright.ground(clip, cfg, visual._look(cfg, "dark"))
    places = upright.places(clip, cfg, top)

    def middle(box):
        return round(box[0] + box[2] / 2), round(box[1] + box[3] / 2)

    assert abs(r["seconds"] - 26.3) < 0.05 and r["bytes"] < 16_000_000 and r["shots"] == 4
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate:format=duration", "-of", "json", str(out)],
                       capture_output=True, text=True, check=True).stdout
    video = next(s for s in json.loads(p)["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"], video["r_frame_rate"]) == (1080, 1920, "30/1")
    big, beside, third, last = places
    assert _seen(out, 0.05, middle(big.window), tmp_path) == "rose" and _seen(out, 2.9, middle(big.window), tmp_path) == "rose"
    for at in (3.05, 7.4):
        assert _seen(out, at, middle(beside.card), tmp_path) == "red" and _seen(out, at, middle(beside.window), tmp_path) == "rose"
    assert _seen(out, 7.55, middle(third.card), tmp_path) == "green", "hold: at 9.55 s the wide video is still red"
    assert _seen(out, 18.25, middle(third.card), tmp_path) == "green", "stay: at 20.25 s the wide video is blue already"
    assert _seen(out, 18.4, middle(last.card), tmp_path) == "blue"
    assert _seen(out, r["seconds"] - 0.06, middle(last.card), tmp_path) == "blue", "the last picture stays: at 28.2 s the wide video is yellow"
    # The sound is as loud as phones expect.
    heard = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
    loud = float(heard[heard.rindex("Integrated loudness"):].split("I:")[1].split("LUFS")[0])
    assert abs(loud - upright.LOUD) < 1.2, loud
    sheet = upright.sheet(out, tmp_path / "sheet.jpg")
    with Image.open(sheet) as im:
        assert im.width > 1500


def _drawing_first(tmp_path):
    """A card, a part of the video, a card: the first shot has no video in it."""
    wide = _colours(tmp_path / "wide.mp4", [(RED, 10), (GREEN, 10), (BLUE, 8), (YELLOW, 2)])
    card = {"eyebrow": "Write down", "title": "Two dates", "lines": ["You asked", "They agreed"]}
    return Clip(wide, 5.0, 20.1, ["Two", "*dates*"], [Shot(5.0, 9.7, card=card), Shot(9.7, 15.0, view=(100, 60, 540, 300)), Shot(15.0, 20.1, card=card)],
                [Cue(a, z, t) for a, z, t in SAID])


def test_the_captions_stay_when_a_drawing_comes_first(tmp_path):
    """A shot of drawings alone once said nothing about its colours. At the change to the video ffmpeg then began anew, and every
    caption that was still to come was lost, without a word about it."""
    clip, cfg, out = _drawing_first(tmp_path), sp.settings(), tmp_path / "clip.mp4"
    upright.make(clip, cfg, out, tmp_path / "tmp")
    look = visual._look(cfg, "dark")
    places = upright.places(clip, cfg, upright.ground(clip, cfg, look)[1])
    rows = [r for r in upright.pieces(clip) if r[1] - r[0] > 8]
    assert {i for _, _, i, _ in rows} == {0, 1, 2}
    for a, z, i, text in rows:
        art = upright.caption_art(text, places[i], look)
        letters = [n for n, v in enumerate(art.getchannel("A").tobytes()) if v > 250]
        with Image.open(visual.still(out, (a + z) / 2 / upright.FPS, tmp_path / "seen.png")) as im:
            seen, want = im.convert("RGB").tobytes(), art.convert("RGB").tobytes()
        there = sum(max(abs(seen[3 * n + k] - want[3 * n + k]) for k in range(3)) < 70 for n in letters) / len(letters)
        assert there > .8, f"\"{text}\" is missing at {a / upright.FPS:.1f} s ({there:.0%})"


def test_a_clip_whose_captions_stop_early_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(upright, "_listed", lambda rows, out, real=upright._listed: real(rows[:2], out))
    with pytest.raises(UprightError, match="came out wrong"):
        upright.make(_drawing_first(tmp_path), sp.settings(), tmp_path / "clip.mp4", tmp_path / "tmp")
    assert not (tmp_path / "clip.mp4").exists()


def test_a_part_where_nobody_speaks_is_refused(tmp_path):
    wide = _colours(tmp_path / "wide.mp4", [(RED, 12)], sound="anullsrc=r=48000:cl=mono")
    clip = Clip(wide, 1.0, 9.0, ["Nothing", "*to hear*"], [Shot(1.0, 9.0, view=(0, 0, 400, 300))], [Cue(1.0, 9.0, "Asking isn't enough.")])
    with pytest.raises(UprightError, match="nobody can be heard"):
        upright.make(clip, sp.settings(), tmp_path / "clip.mp4", tmp_path / "tmp")
    assert not (tmp_path / "clip.mp4").exists()


# ---------------------------------------------------------------- the folders

NAME = "Lesson 01-01 - How to ask for a deadline extension"
VIEW = {"view": [100, 60, 540, 300]}
ITEM = f"Ready to post/{NAME}.mp4"


def _pages(ws, pages, **more):
    """Name the pages in gradvault.toml, as the user would."""
    p = ws / "gradvault.toml"
    head, rest = p.read_text().split("[visibility.social.pages]", 1)
    tail = rest[rest.index("\n["):]
    for k, v in more.items():
        old = next(line for line in head.splitlines() if line.startswith(f"{k} = ") and head.index(line) > head.index("[visibility.social]"))
        head = head.replace(old, f"{k} = {json.dumps(v)}")
    p.write_text(head + "[visibility.social.pages]\n" + "".join(f'{k} = "{v}"\n' for k, v in pages.items()) + tail)
    return load(p)


def _write(ws, plan):
    w, cfg = Workspace(ws), load(ws / "gradvault.toml")
    p = social.plan_path(w, vis.find(w, cfg, plan["item"]))
    jsonio.write_json(p, plan)
    return p


def _small(**changes):
    """A plan for X alone: one clip and one text, nothing to draw."""
    clip = {"from": "0:02", "to": "0:20", "title": "Asking isn't enough", "words": ["Asking", "*isn't enough*"], "shots": [{"to": "0:09.6", **VIEW}, dict(VIEW)]}
    posts = {"x": [{"use": "clip 1", "title": "Asking isn't enough", "text": "You asked for more time. That isn't a yes yet. The voice is made with AI."},
                   {"use": "text", "title": "Two dates", "text": "Write down the day you asked, and the day they agreed. {link}"}]}
    return {**sp.plan(item=ITEM, name=NAME, clips=[clip]), "pages": posts, **changes}


@pytest.fixture(scope="module")
def shop(tmp_path_factory):
    """A workspace with one finished wide video, its captions and its thumbnail."""
    root = tmp_path_factory.mktemp("shop") / "ws"
    with pytest.MonkeyPatch.context() as mp:                                # this runs before the fixture that keeps tests away from the real settings
        mp.setenv("GRADVAULT_CONFIG_HOME", str(root.parent / "_cfghome"))
        mp.setenv("GV_NO_REEXEC", "1")
        run_gv("init", root, check=True)
    d = root / "Ready to post"
    _colours(d / f"{NAME}.mp4", [(RED, 10), (GREEN, 10), (BLUE, 8), (YELLOW, 2)])
    _srt(d / f"{NAME}.srt")
    Image.new("RGB", (1920, 1080), BLUE).save(d / f"{vis.label(NAME)} - thumbnail.jpg")
    _set(root, website="https://www.example.org", channel="https://www.youtube.com/@synthetic")
    _pages(root, {"x": "X"})
    _write(root, _small())
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("GRADVAULT_CONFIG_HOME", str(root.parent / "_cfghome"))
        mp.setenv("GV_NO_REEXEC", "1")
        run_gv("-w", root, "social", "build", ITEM, check=True)
    return root


@pytest.fixture
def ws(shop, tmp_path):
    return Path(shutil.copytree(shop, tmp_path / "ws"))


def _files(ws, folder="Social media"):
    d = ws / folder
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


BASE = f"X/{NAME}"
CLIP, POST = f"{BASE}/1 - Clip - Asking isn't enough", f"{BASE}/2 - Post - Two dates"


def test_a_small_plan_makes_exactly_what_the_page_needs(ws):
    assert _files(ws) == sorted(["START HERE.txt", f"{BASE}/0 - Read this first.txt", f"{CLIP}/Asking isn't enough.mp4", f"{CLIP}/Text to paste.txt",
                                 f"{POST}/Text to paste.txt"])
    assert (ws / "Social media" / POST / "Text to paste.txt").read_text() == f"Write down the day you asked, and the day they agreed. {sp.LINK}\n"
    r = run_gv("-w", ws, "social", "list")
    assert "ready     " + NAME in r.stdout and "1 finished video, 1 with folders in Social media" in r.stdout
    text = (ws / "Social media" / "START HERE.txt").read_text()
    assert "THE LESSONS, IN THIS ORDER\n\n1. " + NAME in text


def test_all_six_pages_get_everything_and_the_finished_video_stays_as_it_is(ws):
    _pages(ws, sp.PAGES, first_week="2027-01-04")
    before = {p: _sha(p) for p in (ws / "Ready to post").iterdir()}
    p = _small(pages=sp.plan()["pages"], swipe=sp.plan()["swipe"])
    p["swipe"]["slides"][2]["object"] = {"still": 12, "box": [100, 60, 540, 300], "shows": "a green page"}
    p["numbers"] = [1, 2, 3, 4, 5]
    path = _write(ws, p)
    r = run_gv("-w", ws, "social", "build", path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert {p: _sha(p) for p in (ws / "Ready to post").iterdir()} == before
    d, got = ws / "Social media", _files(ws)
    want = {"LinkedIn page": ["1 - Swipe post - Four boxes before the first sentence/Four boxes before the first sentence.pdf", f"2 - Full video - The whole lesson/{NAME}.mp4",
                              "2 - Full video - The whole lesson/Captions.srt", "2 - Full video - The whole lesson/Thumbnail.jpg", "3 - Post - The childhood story/Text to paste.txt"],
            "Threads": ["1 - Post - Name them only if you can say why/Text to paste.txt", "2 - Clip - The four parts/Asking isn't enough.mp4"],
            "X": ["1 - Thread - Three questions/Thread to paste.txt", "2 - Clip - The four parts/Asking isn't enough.mp4"],
            "Instagram": ["1 - Reel - The four parts/Cover.jpg", "2 - Swipe post - Four boxes before the first sentence/Slide 5.jpg",
                          "2 - Swipe post - Four boxes before the first sentence/Alt texts.txt", "3 - Story - Which part is the hardest/Question.jpg",
                          "3 - Story - Which part is the hardest/Words for the sticker.txt"],
            "TikTok": ["1 - Clip - The four parts/Cover.jpg", "2 - Swipe post - Four boxes before the first sentence/Slide 1.jpg"],
            "WhatsApp Channel": ["1 - New lesson - The statement of purpose/Picture.jpg", "2 - Poll - Which part is the hardest/Poll.txt",
                                 "2 - Poll - Which part is the hardest/Message for the next day.txt"]}
    for page, files in want.items():
        for f in [*files, "0 - Read this first.txt"]:
            assert f"{page}/{NAME}/{f}" in got, f
    assert "Alt texts.txt" not in " ".join(x for x in got if x.startswith("TikTok"))
    assert not (ws / "Social media" / CLIP).exists(), "the folder of the earlier plan is gone"
    with Image.open(d / f"TikTok/{NAME}/2 - Swipe post - Four boxes before the first sentence/Slide 1.jpg") as im:
        assert im.size == (1080, 1920)
    with Image.open(d / f"Instagram/{NAME}/2 - Swipe post - Four boxes before the first sentence/Slide 4.jpg") as im:
        px = im.convert("RGB").resize((54, 68)).tobytes()            # getdata() is deprecated in Pillow 13
    green = sum(1 for i in range(0, len(px), 3) if max(abs(a - b) for a, b in zip(px[i:i + 3], visual.rgb(GREEN))) < 40)
    assert green > 200, "the still is on its slide"
    assert _sha(d / f"LinkedIn page/{NAME}/2 - Full video - The whole lesson/{NAME}.mp4") == before[ws / "Ready to post" / f"{NAME}.mp4"]
    thread = (d / f"X/{NAME}/1 - Thread - Three questions/Thread to paste.txt").read_text()
    assert thread.count("----- ") == 3 and sp.LINK in thread and "{link}" not in thread
    assert "Which part is the hardest to write?\n\nThe opening\nThe fit" in (d / f"WhatsApp Channel/{NAME}/2 - Poll - Which part is the hardest/Poll.txt").read_text()
    assert "Week of 4 January 2027: " + NAME in (d / "START HERE.txt").read_text()
    look = next((ws / "reports" / "social").glob("*/look.jpg"))
    with Image.open(look) as im:
        assert im.width > 1500
    # Nothing changed: the clip is not cut again.
    clip = look.parent / "clip 1.mp4"
    was = clip.stat().st_mtime_ns
    assert run_gv("-w", ws, "social", "build", path).returncode == 0 and clip.stat().st_mtime_ns == was and _files(ws) == got


def test_a_clip_is_cut_again_when_its_plan_changes_but_not_for_another_name(ws):
    """A finished clip is used again as long as its words, times and pictures are the same."""
    clip = next((ws / "reports" / "social").glob("*/clip 1.mp4"))
    was, p = clip.stat().st_mtime_ns, _small()
    p["clips"][0]["title"] = p["pages"]["x"][0]["title"] = "Only the yes counts"
    run_gv("-w", ws, "social", "build", _write(ws, p), check=True)
    posted = ws / "Social media" / BASE / "1 - Clip - Only the yes counts" / "Only the yes counts.mp4"
    assert clip.stat().st_mtime_ns == was and _sha(posted) == _sha(clip)
    # It begins later now, and nothing else is different.
    p["clips"][0]["from"] = "0:05.1"
    run_gv("-w", ws, "social", "build", _write(ws, p), check=True)
    assert upright.probe(clip)["duration"] < 16 and _sha(posted) == _sha(clip), "the clip in the folder is the new one"
    # The presenter is seen in the first shot.
    _colours(ws / "videos" / "me.mp4", [(YELLOW, 8), (ROSE, 7)])
    p["presenter"] = [{"clip": "videos/me.mp4", "start": 0, "end": 9.6, "shift": 3}]
    p["clips"][0]["shots"][0] = {"to": "0:09.6", "big": True}
    run_gv("-w", ws, "social", "build", _write(ws, p), check=True)
    assert _seen(posted, 0.05, (540, 900), ws) == "rose", "second 5.1 of the wide video is second 8.1 of the presenter's clip"


def test_a_text_the_user_changed_is_never_replaced_without_their_yes(ws):
    mine = ws / "Social media" / POST / "Text to paste.txt"
    mine.write_text("My own words.\n")
    p = _small()
    p["pages"]["x"][1]["text"] = "Two dates: the day you asked, and the day they agreed. {link}"
    path = _write(ws, p)
    r = run_gv("-w", ws, "social", "build", path)
    assert r.returncode == 1 and "nothing was changed in the folders" in r.stdout + r.stderr and "Two dates" in r.stdout + r.stderr
    assert mine.read_text() == "My own words.\n"
    r = run_gv("-w", ws, "social", "build", path, "--force", "--json", check=True)
    kept = json.loads(r.stdout)["kept"]
    assert len(kept) == 1 and (ws / kept[0]).read_text() == "My own words.\n" and mine.read_text().startswith("Two dates")


def test_other_names_leave_nothing_old_behind_but_what_the_user_changed(ws):
    p = _small(wait="Post this when the page can be printed.")
    p["pages"]["x"][1]["title"] = "Both dates"
    (ws / "Social media" / CLIP / "Text to paste.txt").write_text("My own words.\n")
    r = run_gv("-w", ws, "social", "build", _write(ws, p), check=True)
    later = f"X/{NAME} (post later)"
    got = _files(ws)
    assert f"{later}/2 - Post - Both dates/Text to paste.txt" in got and f"{later}/1 - Clip - Asking isn't enough/Asking isn't enough.mp4" in got
    assert [f for f in got if f.startswith(BASE + "/")] == [f"{CLIP}/Text to paste.txt"] and "changed by hand, and no longer part of the plan" in r.stdout
    text = (ws / "Social media" / "START HERE.txt").read_text()
    assert "WAIT WITH THESE\n\n" + NAME + "\n   Post this when the page can be printed." in text and "THE LESSONS" not in text


def test_the_list_knows_what_changed_and_keeps_what_the_settings_hide(ws):
    def state():
        return {r["name"]: r["state"] for r in json.loads(run_gv("-w", ws, "social", "list", "--json", check=True).stdout)}

    assert state() == {NAME: "ready"}
    _set(ws, leave=["Lesson 01-01*"])
    assert state() == {NAME: "ready"}, "no pack for it, but it has folders"
    _set(ws, leave=[])
    _write(ws, _small(public=True))
    assert state() == {NAME: "changed"}
    _srt(ws / "Ready to post" / f"{NAME}.srt", [*SAID[:-1], (20.4, 28.0, "Then nobody has to guess.")])
    assert state() == {NAME: "outdated"}


def test_a_new_plan_is_written_once_and_says_what_is_seen_when(ws):
    plan = next((ws / "visibility" / "social").glob("*mp4.json"))
    plan.unlink()
    r = run_gv("-w", ws, "social", "new", ITEM, "--dry-run", check=True)
    assert "dry run: would write" in r.stdout and not plan.exists()
    r = run_gv("-w", ws, "social", "new", ITEM, check=True)
    assert plan.is_file() and "social-folders.md" in r.stdout and list(json.loads(plan.read_text())["pages"]) == ["x"]
    r = run_gv("-w", ws, "social", "new", ITEM)
    assert r.returncode == 1 and "is there already" in r.stdout + r.stderr
    r = run_gv("-w", ws, "social", "check", ITEM)
    assert r.returncode == 1 and "still to be written" in r.stdout
    r = run_gv("-w", ws, "social", "scenes", ITEM, check=True)
    assert "0:02 to 0:05  Asking isn't enough." in r.stdout and next((ws / "reports" / "social").glob("*/scenes.jpg")).stat().st_size > 20_000


def test_without_pages_there_is_nothing_to_make_and_pictures_get_no_folders(ws):
    Image.new("RGB", (320, 400), RED).save(ws / "Ready to post" / "CV before and after.png")
    r = run_gv("-w", ws, "social", "new", "CV before and after")
    assert r.returncode == 1 and "is a picture; these folders are made for a wide video" in r.stdout + r.stderr
    assert "needs a finished video" in run_gv("-w", ws, "social", "build").stderr + run_gv("-w", ws, "social", "build").stdout
    _pages(ws, {})
    r = run_gv("-w", ws, "social", "list")
    assert r.returncode == 1 and "no pages are named" in r.stdout + r.stderr


# ---------------------------------------------------------------- YouTube

def _texts(ws, **changes):
    """The text file that a pack puts beside the finished video."""
    p, name = vp.pack(name=NAME, **changes), vis.label(NAME)
    f = ws / "Ready to post" / f"{name} - {vis.TEXTS['video']}"
    f.write_text(rules.youtube_text(p, vp.settings(), {"captions": f"{name} - captions for upload.srt"}))
    return p


def _state(ws):
    return json.loads(run_gv("-w", ws, "social", "list", "--json", check=True).stdout)[0]["state"]


def test_youtube_gets_the_full_video_and_one_file_for_each_text(ws):
    _pages(ws, {"youtube": "YouTube", "x": "X"})
    assert _state(ws) == "changed", "a page was added, and its folder is still missing"
    r = run_gv("-w", ws, "social", "build", ITEM)
    assert r.returncode == 1 and f"YouTube: there are no texts for {NAME}; build its visibility pack first" in r.stdout + r.stderr
    p, before = _texts(ws), {f: _sha(f) for f in (ws / "Ready to post").iterdir()}
    run_gv("-w", ws, "social", "build", ITEM, check=True)
    d = ws / "Social media" / "YouTube" / NAME
    assert sorted(f.name for f in d.iterdir()) == sorted(["0 - Read this first.txt", f"{NAME}.mp4", "Thumbnail.jpg", "Captions.srt", *social.FIELDS.values()])
    assert {f: _sha(f) for f in before} == before, "what lies beside the video stays as it is"
    beside = ws / "Ready to post"
    assert [_sha(d / f) for f in (f"{NAME}.mp4", "Thumbnail.jpg", "Captions.srt")] == [before[beside / f] for f in (f"{NAME}.mp4", f"{vis.label(NAME)} - thumbnail.jpg", f"{NAME}.srt")]
    assert (d / "Title.txt").read_text() == p["title"] + "\n" and (d / "Description.txt").read_text() == rules.description(p, vp.settings()).strip() + "\n"
    settings = (d / "Settings.txt").read_text()
    assert "Subtitles: Captions.srt\n" in settings and settings.count("Made for kids:") == settings.count("Altered or synthetic content: Yes") == 1
    first = (d / "0 - Read this first.txt").read_text()
    assert first.startswith(NAME.upper() + "\nFor: YouTube\n") and "Don't upload it again." in first
    listed = (ws / "Social media" / "YouTube" / social.VIDEOS_LIST).read_text()
    assert f"{NAME}\n   Title: {p['title']}\n   Watch: {sp.LINK}\n" in listed
    assert "except the full videos: 1 is on YouTube already, but not public." in (ws / "Social media" / "START HERE.txt").read_text()
    assert _state(ws) == "ready" and (ws / "Social media" / CLIP / "Asking isn't enough.mp4").is_file()
    if sys.platform != "win32":
        assert {oct(f.stat().st_mode & 0o777) for f in (ws / "Social media").rglob("*") if f.is_file()} == {"0o644"}, "readable for whoever gets the folder"


def test_older_texts_get_the_two_settings_they_do_not_have_yet(ws):
    _pages(ws, {"youtube": "YouTube", "x": "X"})
    _texts(ws)
    f = ws / "Ready to post" / f"{vis.label(NAME)} - {vis.TEXTS['video']}"
    f.write_text("\n".join(r for r in f.read_text().splitlines() if not r.startswith(("Made for kids", "Altered or"))) + "\n")
    run_gv("-w", ws, "social", "build", ITEM, check=True)
    settings = (ws / "Social media/YouTube" / NAME / "Settings.txt").read_text()
    assert settings.endswith(f"\n{rules.KIDS}\n{rules.MADE_WITH_AI}\n")
    f.write_text("TITLE\nOne title\n")
    r = run_gv("-w", ws, "social", "build", ITEM)
    assert r.returncode == 1 and "has no TITLE or no DESCRIPTION AND HASHTAGS" in r.stdout + r.stderr
    f.write_text("TITLE\r\nOne title\r\n\r\n\r\nDESCRIPTION AND HASHTAGS\r\nTwo dates to write down.\r\n")            # saved by hand on another computer
    run_gv("-w", ws, "social", "build", ITEM, check=True)
    left = sorted(p.name for p in (ws / "Social media/YouTube" / NAME).iterdir())
    assert left == sorted(["0 - Read this first.txt", f"{NAME}.mp4", "Thumbnail.jpg", "Captions.srt", "Title.txt", "Description.txt"])


def test_another_title_in_the_pack_makes_the_folder_due_again(ws):
    _pages(ws, {"youtube": "YouTube", "x": "X"})
    _texts(ws)
    run_gv("-w", ws, "social", "build", ITEM, check=True)
    assert _state(ws) == "ready"
    _texts(ws, title="How to plan a statement of purpose for graduate school")
    assert _state(ws) == "changed"
    run_gv("-w", ws, "social", "build", ITEM, check=True)
    assert (ws / "Social media/YouTube" / NAME / "Title.txt").read_text().startswith("How to plan") and _state(ws) == "ready"
    Image.new("RGB", (1920, 1080), RED).save(ws / "Ready to post" / f"{vis.label(NAME)} - thumbnail.jpg")
    assert _state(ws) == "changed", "another picture"


def test_a_video_that_was_built_here_gets_its_folders_from_its_pack(composed, tmp_path):  # noqa: F811
    """The build lies in deliverables/ under a technical name. Its picture, its texts and the copy with the clear name lie elsewhere."""
    ws = Path(shutil.copytree(composed, tmp_path / "built", symlinks=True))
    _set(ws, networks=["youtube", "linkedin"], website="https://www.example.org", channel="https://www.youtube.com/@synthetic")
    _pages(ws, {"youtube": "YouTube", "linkedin": "LinkedIn page"})
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('ai_disclosure = ""', 'ai_disclosure = "Presented by an AI avatar of A. Synthetic."'))
    w, cfg, p, it = _plan(ws, VID, chapters=[], shorts=[])
    p["posts"]["linkedin"][0]["text"] = "A blank page is where most statements of purpose go wrong. Draw four boxes first. {link}"
    vis.build(w, cfg, p, it)
    it = vis.find(w, cfg, VID)
    said = rules.spoken(vis._cues(it.captions))
    a, z = said[0][0], next(e for _, e, _ in said if e - said[0][0] >= social.CLIP_LEAST)
    clip = {"from": rules.tenth(a), "to": rules.tenth(z, True), "title": "The four parts", "words": ["Blank", "*page?*"], "shots": [{"view": [100, 60, 900, 600]}]}
    posts = {"linkedin": [{"use": "video", "title": "The whole lesson", "text": sp.POSTS["linkedin"][1]["text"]}]}
    social.build(w, cfg, {**sp.plan(item=VID, name=it.name, clips=[clip], link=""), "pages": posts}, it)
    d = ws / "Social media"
    for folder in (f"YouTube/{it.name}", f"LinkedIn page/{it.name}/1 - Full video - The whole lesson"):
        assert _sha(d / folder / f"{it.name}.mp4") == _sha(ws / FINAL), folder
        assert _sha(d / folder / "Thumbnail.jpg") == _sha(ws / "Ready to post" / f"{vis.label(it.name)} - thumbnail.jpg"), folder
        assert (d / folder / "Captions.srt").is_file(), folder
    assert "IT ISN'T ON YOUTUBE YET\n- Upload: " + it.name + ".mp4" in (d / f"YouTube/{it.name}/0 - Read this first.txt").read_text()
    assert social.state(w, cfg, vis.find(w, cfg, VID)) == "ready"


# ---------------------------------------------------------------- the step after a pack

def test_the_folders_follow_the_pack_without_being_asked_for(ws):
    book = next((ws / "visibility" / "social").glob("*.files.json"))
    shutil.rmtree(ws / "Social media")
    book.unlink()
    _set(ws, networks=["youtube", "x"])
    (ws / "Ready to post" / f"{vis.label(NAME)} - thumbnail.jpg").unlink()
    chapters = [["0:00", "Asking"], ["0:10", "Two dates"], ["0:20", "No guessing"]]
    _plan(ws, NAME, networks=("x",), chapters=chapters, shorts=[], ai_presenter=False,
          search={"phrase": "ask for a deadline extension", "checked": "not looked up"})
    r = run_gv("-w", ws, "visibility", "build", ITEM)
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"NEXT, without being asked: the folders to post from (X) for\n  {NAME}: gv.py social check \"{ITEM}\", then build" in r.stdout
    next((ws / "visibility" / "social").glob("*mp4.json")).unlink()
    w, cfg = Workspace(ws), load(ws / "gradvault.toml")
    it = vis.find(w, cfg, ITEM)
    assert f"gv.py social new \"{ITEM}\"" in social.step(w, cfg, it)
    cfg["visibility"]["automatic"] = False
    assert social.step(w, cfg, it) == "", "the user turned the automatic steps off"
    cfg["visibility"].update(automatic=True)
    cfg["visibility"]["social"]["pages"] = {}
    assert social.step(w, cfg, it) == "", "no pages, no folders"


def test_nothing_is_said_after_a_pack_when_the_folders_are_there(ws):
    w, cfg = Workspace(ws), load(ws / "gradvault.toml")
    assert social.step(w, cfg, vis.find(w, cfg, ITEM)) == ""


def test_the_length_of_the_test_video_is_what_the_plans_say():
    assert math.isclose(sum((10, 10, 8, 2)), 30) and SAID[-1][1] == 28.0
