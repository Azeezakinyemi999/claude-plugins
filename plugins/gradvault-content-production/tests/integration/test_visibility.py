"""Visibility packs in a workspace: what counts as finished, the automatic
next step, building without touching what is finished or changed by hand,
and the hook before Claude ends its turn. Synthetic media only. The final
video has its own test in test_video.py."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import PLUGIN, SCRIPTS, SKILL, VIDEO_SKILL, make_video, needs_ffmpeg, run_gv
from PIL import Image
from visibility_packs import SITE, pack

from gvlib import jsonio
from gvlib import visibility as vis
from gvlib.config import load
from gvlib.env import data_dir
from gvlib.manifest import Workspace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from test_watermark import make_logo  # noqa: E402

NEW = PLUGIN / "skills" / "gradvault-social-media-visibility"
HOOK = SCRIPTS / "hooks" / "visibility_due.py"
SRT = "1\n00:00:00,300 --> 00:00:02,000\nStaring at a blank page?\n\n2\n00:00:02,200 --> 00:00:03,600\nStart with four boxes.\n"


# ---------------------------------------------------------------- small helpers

def _set(ws, **values):
    """Change [visibility] in gradvault.toml, as the user would."""
    p = ws / "gradvault.toml"
    head, body = p.read_text().split("[visibility]\n", 1)
    for k, v in values.items():
        body, n = re.subn(rf"(?m)^{k} = .*$", lambda m: f"{k} = {json.dumps(v)}", body, count=1)
        assert n == 1, k
    p.write_text(head + "[visibility]\n" + body)
    return load(p)


def _open(ws):
    return Workspace(ws), load(ws / "gradvault.toml")


def _items(ws):
    return {it.name: it for it in vis.items(*_open(ws))}


def _states(ws):
    return {it.key: it.state for it in vis.items(*_open(ws))}


def _picture(path, colour="#203d63", size=(320, 400)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def _word(path, text, logo=None):
    from docx import Document

    path.parent.mkdir(parents=True, exist_ok=True)
    d = Document()
    d.add_paragraph(text)
    if logo:
        d.sections[0].header.paragraphs[0].add_run().add_picture(str(logo))
    d.save(str(path))
    return path


def _sha(*paths):
    return {str(p): hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}


def _tree(ws):
    """Every file outside the tool's own notes."""
    return {str(p.relative_to(ws)) for p in ws.rglob("*") if p.is_file() and ".gradvault" not in p.parts}


def _plan(ws, name, networks=("linkedin",), **changes):
    """Write a good pack for the item called `name`; returns (workspace, settings, pack, item)."""
    w, cfg = _open(ws)
    it = vis.find(w, cfg, name)
    p = pack(it.kind, item=it.key, networks=networks, name=it.name, **changes)
    p.pop("playlist", None)
    p["posts"].update({n: {"not_this_time": "only a test"} for n in cfg["visibility"]["networks"] if n != "youtube" and n not in p["posts"]})
    if it.kind == "picture":
        p.setdefault("alt", [])
        p["alt"] = [f"Four boxes with one word each, sheet {i}." for i in range(1, len(it.files) + 1)]
    if it.kind == "downloads":
        p["documents"] = [{"kind": k, "name": f"The {k} file", "for": "Open it before you write."} for k in sorted(it.documents)]
    if "description" in p:
        p["description"]["resources"] = []
    jsonio.write_json(vis.pack_path(w, it), p)
    return w, cfg, p, it


# ---------------------------------------------------------------- what counts as finished

def test_a_picture_a_set_and_what_is_left_out(ws):
    d = ws / "Ready to post"
    _picture(d / "CV before and after.png")
    for n in (1, 2, 10):
        _picture(d / f"Three mistakes {n}.jpg", f"#20{n:02d}63")
    _picture(d / "A folder of slides" / "a.png")
    _picture(d / "A folder of slides" / "b.png")
    (d / "Lesson 05 - title, description and hashtags.txt").write_text("TITLE\nHow to search")       # the video itself was moved away
    for companion in ("Lesson 05 - thumbnail.jpg", "Lesson 05 - picture for posts.jpg", "Lesson 05 - pin.jpg", "Lesson 05 - cover.jpg",
                      "Three mistakes.edited-20261227.jpg", ".hidden.png", "Lesson 11 - a private one.png"):
        _picture(d / companion)
    _set(ws, leave=["Lesson 11*"])
    found = _items(ws)
    assert set(found) == {"CV before and after", "Three mistakes", "A folder of slides"}
    assert {it.kind for it in found.values()} == {"picture"} and {it.state for it in found.values()} == {"due"}
    assert [p.name for p in found["Three mistakes"].files] == ["Three mistakes 1.jpg", "Three mistakes 2.jpg", "Three mistakes 10.jpg"]
    assert not (ws / "visibility").exists(), "looking writes no pack"


def test_a_name_that_only_looks_like_a_companion_is_a_picture_of_its_own(ws):
    d = ws / "Ready to post"
    names = {"Motivation letter - cover", "One tip - picture for posts", "A jacket - pin", "CV - thumbnail", "Motivation - cover letter example"}
    for n, name in enumerate(sorted(names)):
        _picture(d / f"{name}.png", f"#20{n}{n}63")
    assert set(_items(ws)) == names, "nothing there has these names, so they belong to nothing"
    _word(d / "Motivation letter.docx", "Dear Professor,")
    (d / "One tip - alt text and posts.txt").write_text("my own words")
    assert set(_items(ws)) == names - {"Motivation letter - cover", "One tip - picture for posts"} | {"Motivation letter"}


def test_a_lesson_can_have_many_pictures(ws):
    d = ws / "Ready to post"
    names = ["Lesson 05 - One search", "Lesson 05 - Twenty names"]
    for name, colour in zip(names, ("#203d63", "#f0604d")):
        _picture(d / f"{name}.png", colour)
    for name in names:
        w, cfg, p, it = _plan(ws, name)
        assert it.state == "due", "the texts of the first picture are not those of the second"
        r = vis.build(w, cfg, p, it)
        assert r["files"] == {"posts": f"Ready to post/{name} - alt text and posts.txt"} and "look" not in r
    assert set(_states(ws).values()) == {"ready"}
    assert not (ws / "reports" / "visibility").exists(), "nothing was drawn, so there is no page to look at"


@needs_ffmpeg
def test_a_short_beside_its_long_video_and_a_second_take(ws):
    d = ws / "Ready to post"
    d.mkdir()
    make_video(d / "Lesson 05 - How to search.mp4", 4)
    make_video(d / "Lesson 05 - One search is enough.mp4", 2, size="360x640")
    (d / "Lesson 05 - captions for upload.srt").write_text(SRT)
    (d / "Lesson 05 - title, description and hashtags.txt").write_text("TITLE\nHow to search")
    found = _items(ws)
    long, short = found["Lesson 05 - How to search"], found["Lesson 05 - One search is enough"]
    assert (long.state, short.state) == ("earlier", "due") and long.captions and short.captions is None, "texts and captions are the long video's"
    w, cfg = _open(ws)
    assert vis.outputs(w, cfg, long, {"name": long.name, "posts": {}})["thumbnail"].name == "Lesson 05 - thumbnail.jpg"
    assert {p.name for p in vis.outputs(w, cfg, short, {"name": short.name, "posts": {}}).values()} == {
        f"{short.name} - {x}" for x in ("cover.jpg", "title, description and hashtags.txt", "posts for other pages.txt")}
    # A second wide video with the same number: whose are the old texts? Then both are asked about, under their whole names.
    make_video(d / "Lesson 05 - A second take.mp4", 3)
    found = _items(ws)
    assert [found[n].state for n in (long.name, "Lesson 05 - A second take")] == ["due", "due"] and found[long.name].captions
    # The one that has its pack keeps the names it was given.
    vis.record(w, long, "ready", head="Lesson 05", files={"Ready to post/Lesson 05 - title, description and hashtags.txt": "x"},
               pack_sha256=jsonio.sha256_json({}))
    found = _items(ws)
    assert (found[long.name].state, vis.head(found[long.name], long.name, "en")) == ("ready", "Lesson 05")
    assert vis.head(found["Lesson 05 - A second take"], "Lesson 05 - A second take", "en") == "Lesson 05 - A second take"


def test_documents_made_elsewhere_are_one_item_for_each_folder(ws):
    d = ws / "Finished documents"
    _set(ws, folders=["Finished documents"])
    here = d / "05 - Searching for schools"
    guide = _word(here / "Guide" / "Lesson 05 - Searching for schools - guide.docx", "Start with one search.")
    guide.with_suffix(".pdf").write_bytes(b"%PDF-1.4 synthetic")
    _word(here / "Checklists" / "Lesson 05 - Searching for schools - checklist.docx", "Twenty names.")
    _word(here / "Checklists" / "Lesson 05 - Searching for schools - answer key.docx", "For the teacher.")
    _word(d / "One page about references.docx", "Ask early.")
    found = _items(ws)
    assert set(found) == {"Lesson 05 - Searching for schools", "One page about references"}
    it = found["Lesson 05 - Searching for schools"]
    assert it.kind == "downloads" and {k: [p.suffix for p in v] for k, v in it.documents.items()} == {"checklist": [".docx"], "guide": [".docx", ".pdf"]}
    assert vis._files_text(it) == "Twenty names.\nStart with one search.", "what they say, for the check of the numbers"
    w, cfg, p, it = _plan(ws, "Lesson 05 - Searching for schools")
    before = _sha(*it.files)
    r = vis.build(w, cfg, p, it)
    assert r["files"]["posts"] == "Finished documents/Lesson 05 - page text and posts for the documents.txt", "not among the files people get"
    assert _sha(*it.files) == before and _states(ws)[it.key] == "ready"
    logo = make_logo(ws / "assets" / "logo.png")
    _word(guide, "Start with one search.", logo=logo)
    assert _states(ws)[it.key] == "ready", "a new logo is not a new text"
    _word(guide, "Start with two searches.", logo=logo)
    again = _items(ws)["Lesson 05 - Searching for schools"]
    assert again.state == "outdated" and "says something else" in again.why


@needs_ffmpeg
def test_videos_in_the_folders(ws):
    d = ws / "Ready to post"
    d.mkdir()
    make_video(d / "Lesson 05 - How to search.mp4", 4)
    (d / "Lesson 05 - captions for upload.srt").write_text(SRT)
    make_video(d / "One mistake in a CV.mp4", 3, size="360x640")
    (d / "Not finished yet.mp4").write_bytes(b"still being written")
    found = _items(ws)
    assert {n: it.state for n, it in found.items()} == {"Lesson 05 - How to search": "due", "One mistake in a CV": "due",
                                                        "Not finished yet": "unreadable"}
    assert found["Lesson 05 - How to search"].kind == "video" and found["One mistake in a CV"].kind == "short"
    it = found["Lesson 05 - How to search"]
    assert it.seconds == pytest.approx(4, abs=.2) and it.captions.name == "Lesson 05 - captions for upload.srt" and it.avatar is None
    assert vis.facts(*_open(ws), it).said == "Staring at a blank page? Start with four boxes."
    # The texts were made before, by hand: nothing is due.
    (d / "Lesson 05 - title, description and hashtags.txt").write_text("TITLE\nHow to search")
    assert _items(ws)["Lesson 05 - How to search"].state == "earlier"
    assert [it.name for it in vis.due(*_open(ws))] == ["One mistake in a CV"]


def test_since_keeps_older_files_quiet_until_the_user_asks(ws):
    old = _picture(ws / "Ready to post" / "An old one.png")
    then = dt.datetime(2026, 11, 3, 12).timestamp()
    os.utime(old, (then, then))
    _picture(ws / "Ready to post" / "A new one.png")
    _set(ws, since="2026-12-01")
    found = _items(ws)
    assert found["An old one"].state == "earlier" and "2026-12-01" in found["An old one"].why and found["A new one"].state == "due"
    w, cfg, p, it = _plan(ws, "An old one")
    vis.build(w, cfg, p, it, missing=True)
    assert _items(ws)["An old one"].state == "ready"
    # A time of day counts too, so what is made in the evening is not lost.
    for name, minutes in (("At six", 0), ("At seven", 60)):
        at = then + 6 * 3600 + minutes * 60
        os.utime(_picture(ws / "Ready to post" / f"{name}.png", colour=(60, 20 + minutes, 90)), (at, at))
    _set(ws, since="2026-11-03 18:30")
    found = _items(ws)
    assert (found["At six"].state, found["At seven"].state) == ("earlier", "due")


@needs_ffmpeg
def test_the_video_skills_own_runs(ws):
    run = ws / "videos" / "2027-01-02-notes"
    d = run / "videos" / "01-what-fit-means"
    d.mkdir(parents=True)
    make_video(d / "video.mp4", 2, size="360x640")
    (d / "captions-clean.srt").write_text(SRT)
    jobs = {"jobs": {"k1": {"slug": "01-what-fit-means", "title": "What \"fit\" means: an example", "status": "downloaded"}}}
    (run / "jobs.json").write_text(json.dumps(jobs))
    assert not _items(ws), "without captions in the picture it is not finished"
    shutil.copyfile(d / "video.mp4", d / "video-captioned.mp4")
    (it,) = _items(ws).values()
    assert (it.name, it.kind, it.state, it.avatar) == ("What fit means, an example", "short", "due", True) and it.clip == d / "video.mp4"
    make_logo(ws / "assets" / "logo.png")
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('\nlogo = ""', '\nlogo = "assets/logo.png"'))
    assert not _items(ws), "with a logo set, it is finished when the logo is on it"
    shutil.copyfile(d / "video.mp4", d / "video-final.mp4")
    assert [it.files[0].name for it in _items(ws).values()] == ["video-final.mp4"]


# ---------------------------------------------------------------- building

def test_nothing_is_written_while_the_pack_has_mistakes_or_it_is_a_dry_run(ws):
    _picture(ws / "Ready to post" / "CV before and after.png")
    w, cfg, p, it = _plan(ws, "CV before and after")
    p["posts"]["linkedin"][0]["text"] = "TODO: written for LinkedIn"
    there = _tree(ws)
    with pytest.raises(vis.VisibilityError, match="LinkedIn: still to be written"):
        vis.build(w, cfg, p, it)
    r = vis.build(w, cfg, _plan(ws, "CV before and after")[2], it, dry_run=True)
    assert r["action"] == "would-build" and list(r["files"].values()) == ["Ready to post/CV before and after - alt text and posts.txt"]
    assert _tree(ws) == there and _states(ws)[it.key] == "due"


def test_a_file_the_picture_is_drawn_from_has_to_be_there(ws):
    _word(ws / "Ready to post" / "How to plan a statement.docx", "A statement of purpose answers three questions in four parts.")
    w, cfg, p, it = _plan(ws, "How to plan a statement")
    assert vis.check(w, cfg, p, it)[0] == []
    p["picture"].update(object={"picture": "screens/page.png"}, person={"from": "clips/me.mp4", "at": 1})
    jsonio.write_json(vis.pack_path(w, it), p)
    there = _tree(ws)
    for action in ("check", "build"):
        r = run_gv("-w", ws, "visibility", action, it.key)
        assert r.returncode == 1 and "Traceback" not in r.stderr and "OK" not in r.stdout
        for missing in ("picture.object.picture: screens/page.png is not there", "picture.person.from: clips/me.mp4 is not there"):
            assert missing in r.stdout + r.stderr, action
    assert _tree(ws) == there and _states(ws)[it.key] == "due", "nothing was written"
    p["picture"]["person"]["file"] = "me.png"                               # used instead of a clip, so the clip doesn't matter
    assert [e.split(":")[0] for e in vis.check(w, cfg, p, it)[0]] == ["picture.object.picture", "picture.person.file"]
    p["picture"]["words"] = "Blank page?"                                   # a pack of the wrong shape is an error too, and no crash
    assert len(vis.check(w, cfg, p, it)[0]) == 1
    p["picture"].update(words=["Blank", "*page?*"], person=False)
    screen = _picture(ws / "screens" / "page.png")
    jsonio.write_json(vis.pack_path(w, it), p)
    assert run_gv("-w", ws, "visibility", "check", it.key, check=True).stdout.startswith("OK\n")
    run_gv("-w", ws, "visibility", "build", it.key, check=True)
    text = (ws / "Ready to post" / "How to plan a statement - page text and posts for the documents.txt").read_text()
    assert "\nALT TEXT OF THE PICTURE FOR THE DOCUMENTS (" in text and p["picture"]["alt"] in text
    # Its picture is made. Where the screen went afterwards is no fault of what is finished.
    screen.unlink()
    rows = json.loads(run_gv("-w", ws, "qa", "run", "--json").stdout)["automated"]["results"]
    assert [r["status"] for r in rows if r["check"] == "visibility pack"] == ["pass"]


def test_what_a_person_changed_or_put_there_is_never_replaced_without_a_copy(ws):
    d = ws / "Ready to post"
    picture = _picture(d / "CV before and after.png")
    text = d / "CV before and after - alt text and posts.txt"
    w, cfg, p, it = _plan(ws, "CV before and after")
    text.write_text("my own words")
    with pytest.raises(vis.VisibilityError, match="this tool did not make them"):
        vis.build(w, cfg, p, it)
    assert vis.build(w, cfg, p, it, dry_run=True)["in_the_way"] == ["Ready to post/CV before and after - alt text and posts.txt"]
    r = vis.build(w, cfg, p, it, missing=True)
    assert r["left_alone"] == ["Ready to post/CV before and after - alt text and posts.txt"] and text.read_text() == "my own words"
    r = vis.build(w, cfg, p, it, force=True)
    (kept,) = r["kept"]
    assert (ws / kept).read_text() == "my own words" and "ALT TEXT" in text.read_text()
    assert vis.build(w, cfg, p, it)["kept"] == [], "the same again changes nothing"
    text.write_text(text.read_text() + "\nmy note\n")                       # changed by hand after it was built
    p["promise"] = "After this you can plan the four parts of a statement of purpose."
    p["posts"]["linkedin"][0]["text"] += " #PhDApplications"
    with pytest.raises(vis.VisibilityError, match="was changed by hand after it was built"):
        vis.build(w, cfg, p, it)
    assert "my note" in text.read_text() and picture.is_file()
    assert len([x for x in _items(ws)]) == 1, "the kept copy is not a new picture or text to do"


def test_names_to_leave_are_never_written(ws):
    outside = _picture(ws / "elsewhere" / "Lesson 11 - An email.png")
    _set(ws, leave=["Lesson 11 - An email*"])
    w, cfg, p, it = _plan(ws, str(outside))
    there = _tree(ws)
    with pytest.raises(vis.VisibilityError, match="visibility.leave"):
        vis.build(w, cfg, p, it, force=True)
    assert _tree(ws) == there


def test_a_picture_from_elsewhere_gets_a_copy_under_its_clear_name(ws):
    made = _picture(ws / "work" / "export_7.png")
    w, cfg, p, it = _plan(ws, "work/export_7.png")
    p["name"] = "Four boxes for a statement of purpose"
    r = vis.build(w, cfg, p, it)
    copy = ws / "Ready to post" / "Four boxes for a statement of purpose.png"
    assert r["files"]["picture 1"] == "Ready to post/Four boxes for a statement of purpose.png"
    assert copy.read_bytes() == made.read_bytes() and _states(ws) == {}, "its copy is not another item"
    p["name"] = "A plan for a statement of purpose"
    r = vis.build(w, cfg, p, it)
    assert copy.is_file() and any("from an earlier build of this pack, under another name" in x for x in r["warnings"])


def test_a_pack_changed_after_the_build_is_built_again(ws):
    _picture(ws / "Ready to post" / "CV before and after.png")
    w, cfg, p, it = _plan(ws, "CV before and after")
    vis.build(w, cfg, p, it)
    assert _states(ws)[it.key] == "ready" and vis.notice(w, cfg) == ""
    p["alt"] = ["Two sheets beside each other, a full one and a short one."]
    jsonio.write_json(vis.pack_path(w, it), p)
    now = _items(ws)["CV before and after"]
    assert now.state == "outdated" and "its pack was changed" in now.why and "visibility check" in vis.notice(w, cfg)
    vis.build(w, cfg, p, now)
    assert "a full one and a short one" in (ws / "Ready to post/CV before and after - alt text and posts.txt").read_text()
    (ws / "Ready to post/CV before and after - alt text and posts.txt").unlink()        # moved away after posting
    gone = _items(ws)["CV before and after"]
    assert gone.state == "ready" and "no longer there" in gone.why


def test_a_picture_the_user_does_not_want_posts_for(ws):
    _picture(ws / "Ready to post" / "A private joke.png")
    w, cfg = _open(ws)
    it = vis.find(w, cfg, "A private joke")
    with pytest.raises(vis.VisibilityError, match="own words"):
        vis.skip(w, cfg, it, " ")
    r = run_gv("-w", ws, "visibility", "skip", "A private joke", "--note", "just for us", check=True)
    assert "just for us" in r.stdout and _states(ws)[it.key] == "skipped" and not vis.due(w, cfg)
    _picture(ws / "Ready to post" / "A private joke.png", "#f0604d")
    assert _states(ws)[it.key] == "due", "another picture under the same name is asked about again"


def test_find_says_what_it_cannot_decide(ws):
    _picture(ws / "Ready to post" / "Lesson 05 - A page.png")
    _word(ws / "Ready to post" / "Lesson 05 - Searching.docx", "Start with one search.")
    w, cfg = _open(ws)
    with pytest.raises(vis.VisibilityError, match="fits several items"):
        vis.find(w, cfg, "Lesson 05")
    assert vis.find(w, cfg, "lesson 05 - a page").kind == "picture" and vis.find(w, cfg, "Ready to post/Lesson 05 - Searching.docx").kind == "downloads"
    with pytest.raises(vis.VisibilityError, match="nothing finished is called"):
        vis.find(w, cfg, "Lesson 99")


# ---------------------------------------------------------------- the commands and the automatic step

@pytest.fixture(scope="module")
def lesson(tmp_path_factory):
    """The demo with an approved lesson and quiz."""
    base = tmp_path_factory.mktemp("visibility")
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        run_gv("demo", base / "ws", "--stage", "assessment", "--no-activate", check=True)
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old
    return base / "ws"


@pytest.fixture
def made(lesson, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(lesson, dst, symlinks=True)
    return dst


DOCS = "downloads-L-01-01-en"


def test_a_lessons_documents_from_the_first_file_to_the_finished_pack(made):
    ws = made
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide,checklist", "--formats", "docx,pdf", "--json", check=True)
    assert len(json.loads(r.stdout)) == 4, "the notice does not disturb the JSON"
    assert "NEXT, without being asked: a visibility pack" in r.stderr and f'gv.py visibility new "{DOCS}"' in r.stderr
    assert "Documents of a lesson get one pack, after the last of them is built." in r.stderr
    assert f"the skill {NEW.name} (Skill tool), or read {NEW / 'SKILL.md'}" in r.stderr
    r = run_gv("-w", ws, "assess", "build", "L-01-01", "--formats", "docx", check=True)
    assert "NEXT, without being asked" in r.stdout
    assert "NEXT" not in run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide", "--dry-run", check=True).stdout
    assert "finished, still without a visibility pack: Lesson 01-01 - What a statement of purpose is for (documents)" in \
        run_gv("-w", ws, "status", check=True).stdout
    (row,) = json.loads(run_gv("-w", ws, "visibility", "due", "--json", check=True).stdout)
    assert row["id"] == DOCS and row["kind"] == "downloads" and not any("answer-key" in f for f in row["files"]), "the answer key is not for the public"

    r = run_gv("-w", ws, "visibility", "new", DOCS, check=True)
    assert "gv.py lesson show L-01-01" in r.stdout
    r = run_gv("-w", ws, "visibility", "check", DOCS)
    assert r.returncode == 1 and "still to be written" in r.stdout and "Traceback" not in r.stderr
    assert run_gv("-w", ws, "visibility", "new", DOCS).returncode == 1, "a pack that is there is not written over"

    _set(ws, networks=["youtube", "linkedin", "pinterest"], website=SITE)
    w, cfg, p, it = _plan(ws, DOCS, networks=("linkedin", "pinterest"))
    assert set(it.documents) == {"guide", "checklist", "quiz"}
    p["picture"]["object"] = {"picture": "deliverables/L-01-01/en/L-01-01-guide-v1.pdf"}
    p["posts"]["linkedin"][0]["text"] = "A statement of purpose answers three questions: why you, why this program, and why now. {link}"
    p["open_points"] = ["On which page will people find the files?"]
    jsonio.write_json(vis.pack_path(w, it), p)
    before = _sha(*it.files)
    r = run_gv("-w", ws, "visibility", "check", DOCS)
    assert r.returncode == 0, r.stdout
    r = run_gv("-w", ws, "visibility", "build", DOCS, check=True)
    assert "nothing was published or uploaded" in r.stdout and "look.jpg" in r.stdout
    assert "open points, for the user to decide or to give:\n  - On which page will people find the files?" in r.stdout
    d = ws / "Ready to post"
    assert {f.name for f in d.iterdir()} == {"Lesson 01-01 - page text and posts for the documents.txt", "Lesson 01-01 - picture for the documents.jpg",
                                             "Lesson 01-01 - pin for the documents.jpg"}
    text = (d / "Lesson 01-01 - page text and posts for the documents.txt").read_text()
    assert text.startswith(vis.SYNTHETIC) and "L-01-01-guide-v1.docx, L-01-01-guide-v1.pdf" in text
    assert text.index("OPEN POINTS FOR YOU\n- On which page") < text.index("TITLE OF THE PAGE"), "what only the user can answer stands first"
    assert [Image.open(d / f"Lesson 01-01 - {n} for the documents.jpg").size for n in ("picture", "pin")] == [(1080, 1350), (1000, 1500)]
    assert _sha(*it.files) == before, "the documents are as they were"
    assert "still without" not in run_gv("-w", ws, "status", check=True).stdout

    rows = json.loads(run_gv("-w", ws, "qa", "run", "--json").stdout)["automated"]["results"]
    assert [r["status"] for r in rows if r["check"] == "visibility pack"] == ["pass"]
    assert "NEXT" not in run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide", check=True).stdout, "nothing new, nothing to do"
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "faq", "--formats", "docx", check=True)
    assert "NEXT, without being asked" in r.stdout and "then build" in r.stdout, "one more kind of document changes the pack"
    rows = json.loads(run_gv("-w", ws, "qa", "run", "--json").stdout)["automated"]["results"]
    assert [r["status"] for r in rows if r["check"] == "visibility pack"] == ["warn"]


def test_the_handbook_of_a_module_is_an_item_too(made):
    ws = made
    run_gv("-w", ws, "docs", "build", "--module", "M-01", "--formats", "docx", check=True)
    title = json.loads((ws / "curriculum" / "curriculum.json").read_text())["modules"][0]["title"]
    (it,) = _items(ws).values()
    assert (it.name, it.kind, list(it.documents)) == (f"Module 01 - {title}", "downloads", ["handbook"])
    assert it.name in run_gv("-w", ws, "status", check=True).stdout
    rows = json.loads(run_gv("-w", ws, "qa", "run", "--json").stdout)["automated"]["results"]
    assert [r["status"] for r in rows if r["check"] == "visibility pack"] == ["warn"]


def test_a_picture_is_compared_with_the_lesson_in_its_name(made):
    ws = made
    d = ws / "Ready to post"
    _picture(d / "Lesson 01-01 - Three questions.png")
    _picture(d / "Lesson 07-09 - Nobody knows this one.png", "#f0604d")
    found = _items(ws)
    assert found["Lesson 01-01 - Three questions"].lesson == ("L-01-01", 1) and found["Lesson 07-09 - Nobody knows this one"].lesson is None
    assert "gv.py lesson show L-01-01" in run_gv("-w", ws, "visibility", "new", "Lesson 01-01 - Three questions", check=True).stdout
    w, cfg, p, it = _plan(ws, "Lesson 01-01 - Three questions")
    p["alt"] = ["Four boxes, and under them the words: 57 of 58 drafts miss the third question."]
    assert vis.build(w, cfg, p, it)["warnings"] == ["numbers that are not in its lesson: 57, 58. Count again, or take them out"]
    text = (d / "Lesson 01-01 - Three questions - alt text and posts.txt").read_text()
    assert text.startswith(vis.SYNTHETIC), "everything in this workspace is test material"


def test_a_new_logo_needs_new_files_but_no_new_pack(made):
    ws = made
    run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide", "--formats", "docx", check=True)
    w, cfg, p, it = _plan(ws, DOCS, networks=())
    vis.build(w, cfg, p, it)
    make_logo(ws / "assets" / "logo.png")
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('\nlogo = ""', '\nlogo = "assets/logo.png"'))
    r = run_gv("-w", ws, "update", check=True)
    assert "1 rebuilt" in r.stdout and "NEXT" not in r.stdout, r.stdout
    assert _states(ws)[DOCS] == "ready"


def test_a_file_that_failed_its_checks_is_not_finished(made):
    ws = made
    run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide", "--formats", "docx", check=True)
    assert _states(ws) == {DOCS: "due"}
    with Workspace(ws).transaction() as m:
        m["deliverables"]["D-L-01-01-guide-en-docx"]["qa"]["automated"] = "fail"
    assert _states(ws) == {}


def test_module_batch_and_logo_tell_the_next_step_too(made):
    ws = made
    _set(ws, networks=["youtube", "linkedin"])
    r = run_gv("-w", ws, "batch", "--lessons", "L-01-01", "--parts", "docs", check=True)
    assert "NEXT, without being asked" in r.stdout
    make_logo(ws / "assets" / "logo.png")
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('\nlogo = ""', '\nlogo = "assets/logo.png"'))
    if shutil.which("ffmpeg"):
        clip = make_video(ws / "clip.mp4", 2)
        r = run_gv("-w", ws, "logo", "video", clip, "--out", ws / "Ready to post" / "A short talk about CVs.mp4", check=True)
        assert "A short talk about CVs: gv.py visibility new" in r.stdout and "(documents)" not in r.stdout, "only what this command finished"
        r = run_gv("-w", ws, "logo", "video", clip, "--out", ws / "Ready to post" / "Another.mp4", "--dry-run", check=True)
        assert "NEXT" not in r.stdout


def test_turned_off_it_only_answers_when_asked(made):
    ws = made
    _set(ws, automatic=False)
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide", "--formats", "docx", check=True)
    assert "NEXT" not in r.stdout + r.stderr
    assert [r["id"] for r in json.loads(run_gv("-w", ws, "visibility", "due", "--json", check=True).stdout)] == [DOCS]
    rows = json.loads(run_gv("-w", ws, "qa", "run", "--json").stdout)["automated"]["results"]
    assert not [r for r in rows if r["check"] == "visibility pack"]
    assert _hook(ws) == ""


def test_a_problem_in_this_step_does_not_spoil_what_was_finished(made):
    ws = made
    for damaged in ("[1]", '{"seen": ', '{"seen": [2]}'):
        (ws / ".gradvault" / "visibility-due.json").write_text(damaged)
        assert [it.key for it in vis.items(*_open(ws))] == [], "its own notes are only written anew"
    with Workspace(ws).transaction() as m:
        m["visibility"] = {DOCS: {"basis": "x"}}                            # a record nobody can read
    r = run_gv("-w", ws, "docs", "build", "L-01-01", "--kinds", "guide", "--formats", "docx")
    assert r.returncode == 0 and "Traceback" not in r.stderr and (ws / "deliverables/L-01-01/en/L-01-01-guide-v1.docx").is_file()
    assert "the list of finished items could not be read" in r.stdout
    r = run_gv("-w", ws, "status", check=True)
    assert "the list of finished items could not be read" in r.stdout and "last QA run" in r.stdout
    rows = json.loads(run_gv("-w", ws, "qa", "run", "--json").stdout)["automated"]["results"]
    (bad,) = [r for r in rows if r["check"] == "visibility pack"]
    assert bad["status"] == "fail" and len(rows) > 3, "the other checks were made all the same"


def test_the_command_explains_what_it_needs(ws):
    r = run_gv("-w", ws, "visibility", "build")
    assert r.returncode == 1 and "needs an item" in r.stderr
    r = run_gv("-w", ws, "visibility", "build", "x", "--missing", "--force")
    assert r.returncode == 1 and "Traceback" not in r.stderr
    assert "0 finished items" in run_gv("-w", ws, "visibility", "list", check=True).stdout


# ---------------------------------------------------------------- the hook before Claude ends its turn

def _hook(ws, session="S1", raw=None, **more):
    r = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
                       input=raw if raw is not None else json.dumps({"session_id": session, "cwd": str(ws), "hook_event_name": "Stop", **more}))
    assert r.returncode == 0, "it never stands in the way"
    if not r.stdout.strip():
        return ""
    d = json.loads(r.stdout)
    assert d["decision"] == "block"
    return d["reason"]


def test_the_hook_asks_once_for_a_picture_no_command_finished(ws):
    assert _hook(ws) == ""
    p = _picture(ws / "Ready to post" / "CV before and after.png")
    assert _hook(ws, stop_hook_active=True) == "", "never twice in a row"
    said = _hook(ws)
    assert "CV before and after [id: Ready to post/CV before and after.png]" in said and "nothing gets published" in said
    assert "still without alt text and posts" in said and f"skill {NEW.name} (Skill tool), or read {NEW / 'SKILL.md'}" in said
    assert _hook(ws) == "" and _hook(ws, session="S2") == said, "once in each session"
    _picture(ws / "Ready to post" / "Another picture.png")
    said = _hook(ws)
    assert "Another picture" in said and "CV before and after" not in said
    then = (dt.datetime.now() - dt.timedelta(hours=13)).timestamp()
    os.utime(p, (then, then))
    os.utime(ws / "Ready to post" / "Another picture.png", (then, then))
    assert _hook(ws, session="S3") == "", "yesterday's files are for `status`, not for this"


def test_the_hook_is_silent_wherever_it_has_nothing_to_say(ws, tmp_path):
    assert _hook(tmp_path / "nowhere") == "" and _hook(ws, raw="not json") == "" and _hook(ws, raw="[]") == "" and _hook(ws, raw="") == ""
    _picture(ws / "Ready to post" / "CV before and after.png")
    for notes in ("visibility-due.json", "visibility-asked.json"):
        (ws / ".gradvault" / notes).write_text("{ half a file")
    assert "CV before and after" in _hook(ws), "damaged notes are written anew"
    (ws / "gradvault.toml").write_text("not toml at all [")
    assert _hook(ws, session="S2") == ""


def _stop_command(skill_md):
    front = skill_md.read_text().split("---\n")[1]
    m = re.search(r"  Stop:\n    - hooks:\n        - type: command\n          command: '(.+)'\n          timeout: (\d+)\n", front)
    assert m and int(m.group(2)) >= 30, "the Stop hook is missing from the header"
    return m.group(1)


@pytest.mark.parametrize("skill", [SKILL, VIDEO_SKILL, NEW], ids=lambda p: p.name)
def test_every_skill_of_the_plugin_brings_the_hook(skill, ws, tmp_path):
    _picture(ws / "Ready to post" / "CV before and after.png")
    cmd = _stop_command(skill / "SKILL.md")
    linked = tmp_path / "home" / ".claude" / "skills"
    linked.mkdir(parents=True)
    (linked / "gradvault-content-production").symlink_to(SKILL)
    base = {"PATH": os.environ["PATH"], "GRADVAULT_CONFIG_HOME": os.environ["GRADVAULT_CONFIG_HOME"], "PYTHONDONTWRITEBYTECODE": "1",
            "GRADVAULT_DATA_DIR": str(data_dir())}                  # the Python environment is the real one, the home folder is not

    def run(session, **env):
        return subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, env={**base, "HOME": str(tmp_path), **env},
                              input=json.dumps({"session_id": session, "cwd": str(ws)}))
    for n, env in enumerate(({"CLAUDE_SKILL_DIR": str(skill)}, {"CLAUDE_PLUGIN_ROOT": str(PLUGIN)}, {"HOME": str(tmp_path / "home")})):
        r = run(f"S{n}", **env)
        assert r.returncode == 0 and "CV before and after" in json.loads(r.stdout)["reason"], (env, r.stderr)
    r = run("S9")
    assert (r.returncode, r.stdout) == (0, ""), "a missing hook never holds Claude back"


def test_the_plugins_always_on_hooks_do_not_include_this_one():
    # It would run at the end of every turn of every conversation, also those that have nothing to do with TheGradVault.
    assert set(json.loads((PLUGIN / "hooks" / "hooks.json").read_text())["hooks"]) == {"PreToolUse"}
