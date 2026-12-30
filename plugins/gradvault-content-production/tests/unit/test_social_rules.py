"""The plan for the folders to post from: what is checked before anything is
made, how folders and posts are named, and what the instructions say. No
picture and no clip is made here."""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

import pytest
import social_plans as sp
import visibility_packs as vp
from conftest import PLUGIN, SKILL

from gvlib import config, social
from gvlib import visibility as vis
from gvlib import visibility_rules as rules
from gvlib.config import deep_merge
from gvlib.schemas import problems

NEW = PLUGIN / "skills" / "gradvault-social-media-visibility"
ITEM = SimpleNamespace(key="an item", name=sp.NAME, kind="video", language="en", slug="an-item", seconds=100.0, lesson=None, clip=None, captions=None, files=[], basis="b")


@pytest.fixture
def check(tmp_path, monkeypatch):
    """check(plan) -> (errors, warnings), against what the invented video says."""
    def run(plan, cfg=None, item=ITEM, **facts):
        monkeypatch.setattr(vis, "facts", lambda *a: vp.about("video", **facts))
        return social.check(SimpleNamespace(root=tmp_path), cfg or sp.settings(), plan, item)
    return run


def _post(page, i, **changes):
    p = sp.plan()
    p["pages"][page][i].update(changes)
    return p


# ---------------------------------------------------------------- the check

def test_a_good_plan_has_no_errors_and_no_warnings(check):
    assert check(sp.plan()) == ([], [])


@pytest.mark.parametrize("change, says", [
    (lambda p: p["pages"].pop("x"), "pages: nothing for X"),
    (lambda p: p["pages"].update(facebook=[{"use": "text", "title": "A post", "text": "Draw four boxes first."}]), "'facebook' is not in visibility.social.pages"),
    (lambda p: p["pages"]["x"].__setitem__(1, {"use": "poll", "title": "A poll", "text": "Which one is the hardest?"}), "'poll' does not go there"),
    (lambda p: p["pages"]["x"][1].update(use="clip 4"), "there is no clip 4"),
    (lambda p: p["pages"]["threads"][1].update(use="slide 9"), "there is no slide 9"),
    (lambda p: p["pages"]["x"][1].update(title="Three questions"), "two posts have the same title"),
    (lambda p: p["pages"]["x"][1].update(text="One page, four boxes. That is the outline."), "say that the presenter is an AI avatar"),
    (lambda p: p["pages"]["linkedin"][1].update(text="The whole lesson about the statement of purpose, in one video."), "LinkedIn 2: say that the presenter is an AI avatar"),
    (lambda p: p["pages"]["instagram"][1].update(text="The full lesson: {link}"), "an address can't be tapped there"),
    (lambda p: p["pages"]["instagram"][1].pop("text"), "it needs a \"text\""),
    (lambda p: p["pages"]["instagram"][1].update(text="Hello everyone! Save this one."), "it starts with a greeting"),
    (lambda p: p["pages"]["whatsapp"].__setitem__(0, {"use": "text", "title": "Two posts", "thread": ["Draw four boxes first.", "Then fill them."]}), "has no threads"),
    (lambda p: p["pages"]["x"][1].update(text="An outline helps. " * 16 + sp.AVATAR), "characters, 280 at most"),
    (lambda p: p.update(name="Lesson 01-01: what it is"), "becomes a file name"),
    (lambda p: p["clips"][0].update(title="Why four parts?"), "becomes a file name"),
    (lambda p: p.update(question={"text": "Which one?", "answers": ["The fit", "the fit"]}), "an answer comes twice"),
    (lambda p: p["question"].update(right=5, why="Because the outline has four."), "the number of the right answer"),
    (lambda p: p["question"].update(right=1), "a quiz needs \"why\""),
    (lambda p: p["question"].update(answers=["x" * 101, "The fit"]), "100 at most"),
    (lambda p: p["question"].update(text="Which part? " * 25), "255 at most"),
    (lambda p: p.pop("question"), "a poll needs the plan's \"question\""),
    (lambda p: p["question"].update(answers=["The fit"]), "a poll needs two answers or more"),
    (lambda p: p["swipe"]["slides"][2].pop("text"), "a heading alone says too little"),
    (lambda p: p["swipe"]["slides"][2].update(object={"picture": "screens/none.png", "shows": "a page"}), "swipe, slide 4: screens/none.png is not there"),
    (lambda p: p["swipe"].update(object={"picture": "screens/none.png", "shows": "a page"}), "swipe, slide 1: screens/none.png is not there"),
    (lambda p: p["clips"][0]["cover"].update(object={"picture": "screens/none.png"}), "clip 1, cover: screens/none.png is not there"),
    (lambda p: p.update(thumbnail="screens/none.png"), "thumbnail: screens/none.png is not there"),
    (lambda p: p.update(thumbnail={"words": ["Blank", "*page?*"], "object": {"picture": "screens/none.png"}}), "thumbnail: screens/none.png is not there"),
    (lambda p: p.update(person={"file": "screens/none.png"}), "person.file: screens/none.png is not there"),
    (lambda p: p.update(person={"from": "clips/none.mp4", "at": 2}), "person.from: clips/none.mp4 is not there"),
    (lambda p: p.update(presenter=[{"clip": "clips/none.mp4"}]), "presenter 1: clips/none.mp4 is not there"),
    (lambda p: p["swipe"]["slides"][2].update(object={"still": 400, "shows": "a page"}), "the video has no second 400"),
    (lambda p: p.update(language="fr"), "the item is in en, not fr"),
    (lambda p: p["swipe"].update(line="TODO: one sentence"), "swipe, slide 1: still to be written"),
], ids=lambda x: x if isinstance(x, str) else "")
def test_what_is_wrong_is_an_error_that_says_where(check, change, says):
    p = sp.plan()
    change(p)
    errors, _ = check(p)
    assert any(says in e for e in errors), errors


def test_files_that_are_there_are_no_error(check, tmp_path):
    shown = {"picture": "screens/page.png"}
    p = sp.plan(thumbnail={"words": ["Blank", "*page?*"], "object": shown}, person={"file": "me.png", "from": "clips/not needed.mp4"}, presenter=[{"clip": "clips/me.mp4"}])
    p["swipe"].update(object={**shown, "shows": "a page"})
    p["swipe"]["slides"][2].update(object={**shown, "shows": "a page"})
    p["clips"][0]["cover"].update(object=shown)
    for f in ("screens/page.png", "me.png", "clips/me.mp4"):
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_bytes(b"")
    assert check(p) == ([], [])


@pytest.mark.parametrize("clip, says", [
    ({"from": "0:22"}, "it starts in the middle of"),
    ({"to": "0:40"}, "it stops in the middle of"),
    ({"from": "0:44", "to": "0:20.1"}, "is not a part of a video"),
    ({"to": "3:44"}, "is not a part of a video"),
    ({"from": "0:20.1", "to": "0:27", "shots": [{"view": [0, 0, 400, 300]}]}, "6.9 seconds are too few to say something; 8 is the least"),
    ({"shots": [{"to": "0:27", "view": [0, 0, 400, 300]}, {"to": "0:25", "view": [0, 0, 400, 300]}, {"view": [0, 0, 400, 300]}]}, "each \"to\" comes after the one before"),
    ({"shots": [{"to": "0:27", "view": [0, 0, 400, 300]}, {"to": "0:40", "view": [0, 0, 400, 300]}]}, "the last shot has none"),
    ({"shots": [{"big": True, "view": [0, 0, 400, 300]}]}, "choose one of big, view and card"),
    ({"shots": [{}]}, "choose one of big, view and card"),
    ({"shots": [{"view": [400, 0, 300, 300]}]}, "is no part of a picture"),
    ({"shots": [{"to": "0:21", "view": [0, 0, 400, 300], "hold": 1.5}, {"view": [0, 0, 400, 300]}]}, "\"hold\" is longer than the shot"),
    ({"shots": [{"view": [0, 0, 400, 300], "stay": "0:50"}]}, "\"stay\" is a moment of a view"),
    ({"shots": [{"view": [0, 0, 400, 300], "hold": 1, "stay": "0:20.5"}]}, "\"stay\" is a moment of a view"),
    ({"shots": [{"card": {"title": "Four parts"}, "stay": "0:30"}]}, "\"stay\" is a moment of a view"),
], ids=lambda x: x if isinstance(x, str) else "")
def test_the_times_and_shots_of_a_clip(check, clip, says):
    p = sp.plan()
    p["clips"][0].update(clip)
    errors, _ = check(p)
    assert any(says in e for e in errors), errors


def test_a_moment_in_a_view_may_stay_and_a_shot_may_begin_later(check):
    p = sp.plan()
    p["clips"][0]["shots"][0].update(hold=0.6, stay="0:26.5")
    assert check(p) == ([], [])


def test_a_long_clip_is_only_a_warning_but_not_where_the_page_ends(check):
    p = sp.plan()
    p["clips"][0].update({"from": "0:20.1", "to": "1:39", "shots": [{"view": [0, 0, 400, 300]}]})
    errors, warnings = check(p)
    assert not errors and any("79 seconds; one idea in 60 or less" in w for w in warnings), (errors, warnings)
    long = [vp.Cue(0.3, 4.0, "Staring at a blank page?"), vp.Cue(4.2, 150.0, "Build it in four parts, on one page.")]
    p["clips"][0].update({"from": "0:00", "to": "2:30"})
    errors, _ = check(p, cues=long, seconds=160.0)
    assert any(e.startswith("X 2: 150 seconds; X takes 140") for e in errors), errors


def test_numbers_nobody_says_are_pointed_out_and_can_be_answered_for(check):
    p = _post("threads", 0, text="Most people name 7 professors. Two would be enough. Who is on your list?")
    _, warnings = check(p)
    assert any("numbers that are not said in it: 7" in w for w in warnings), warnings
    assert not check({**p, "numbers": [7]})[1]
    p = _post("threads", 0, text="1. Name two professors.\n2. Say how their work connects to your question.\n\nWho is on your list?")
    assert not check(p)[1], "a number that only counts the lines claims nothing"


def test_the_same_words_on_two_pages_are_an_error(check):
    p = _post("threads", 0, text="A statement of purpose answers three questions. Why you, why this program, and why now. Write them down first.")
    p["pages"]["whatsapp"][0]["text"] = p["pages"]["threads"][0]["text"]
    errors, _ = check(p)
    assert any("Threads and WhatsApp say the same words" in e for e in errors), errors


def test_the_own_address_without_https_is_no_wrong_brand_name(check):
    """The slides show the web address the way people type it."""
    cfg = sp.settings()
    cfg["brand"]["name_written"], cfg["brand"]["name_spoken"] = "ExampleVault", "Example Vault"
    cfg["visibility"]["website"] = "https://www.examplevault.org"
    p = _post("threads", 0, text="The outline is on www.examplevault.org. Who is on your list?")
    assert not check(p, cfg)[0]
    p["pages"]["threads"][0]["text"] = "The outline is on our page, examplevault. Who is on your list?"
    assert any("ExampleVault" in e for e in check(p, cfg)[0])


def test_only_a_wide_video_gets_folders(check):
    errors, _ = check(sp.plan(), item=SimpleNamespace(**{**vars(ITEM), "kind": "picture"}))
    assert any("folders for the social pages are made for a wide video" in e for e in errors), errors


# ---------------------------------------------------------------- names

@pytest.mark.parametrize("page, post, name", [
    ("instagram", {"use": "clip 1", "title": "The four parts"}, "1 - Reel - The four parts"),
    ("tiktok", {"use": "clip 1", "title": "The four parts"}, "1 - Clip - The four parts"),
    ("whatsapp", {"use": "thumbnail", "title": "The statement"}, "1 - New lesson - The statement"),
    ("x", {"use": "text", "title": "Three questions", "thread": ["a", "b"]}, "1 - Thread - Three questions"),
    ("x", {"use": "text", "title": "Three questions"}, "1 - Post - Three questions"),
    ("whatsapp", {"use": "poll", "title": "The hardest part"}, "1 - Poll - The hardest part"),
    ("linkedin", {"use": "video", "title": "Full video"}, "1 - Full video"),
    ("linkedin", {"use": "swipe", "title": "Four boxes"}, "1 - Swipe post - Four boxes")])
def test_a_posts_folder_says_what_it_is(page, post, name):
    assert social.post_name(sp.settings(), sp.plan(), page, 1, post) == name


def test_a_quiz_is_called_a_quiz_and_says_it_once():
    p = sp.plan(question={"text": "Which one comes first?", "answers": ["The fit", "The opening"], "right": 2, "why": "It opens the page."})
    assert social.post_name(sp.settings(), p, "whatsapp", 3, {"use": "poll", "title": "Quiz - Which one is first"}) == "3 - Quiz - Which one is first"
    assert social.post_name(sp.settings(), p, "whatsapp", 3, {"use": "poll", "title": "Which one is first"}) == "3 - Quiz - Which one is first"


def test_a_lesson_is_known_by_its_name_not_by_its_colours():
    cfg, extra = sp.settings(), sp.plan(name="App video 1 - How to add a school")
    for style in ("dark", "light"):
        assert social.is_lesson(cfg, sp.plan(style=style)) and not social.is_lesson(cfg, {**extra, "style": style})
        assert social.full_swipe(cfg, sp.plan(style=style))["end"]["more"][0] == "The full lesson"
        assert social.full_swipe(cfg, {**extra, "style": style})["end"]["more"] == ["The full video", "How to add a school", "YouTube: @synthetic"]
    assert social.post_name(cfg, extra, "whatsapp", 1, {"use": "thumbnail", "title": "How to add a school"}) == "1 - New video - How to add a school"
    assert social.is_lesson(deep_merge(cfg, {"visibility": {"name": "{number} {title}"}}), extra), "without a word in front nothing tells them apart"


# ---------------------------------------------------------------- the instructions

def _read(page, plan=None, cfg=None):
    cfg, plan = cfg or sp.settings(), plan or sp.plan()
    rows = [(social.post_name(cfg, plan, page, i, p), p, ["The four parts.mp4"] if p["use"].startswith(("clip", "video")) else [f"Slide {j}.jpg" for j in range(1, 6)])
            for i, p in enumerate(plan["pages"][page], 1)]
    return social.read_first(cfg, plan, page, rows)


def test_the_instructions_name_each_file_and_each_switch():
    t = _read("instagram")
    assert t.startswith(sp.NAME.upper() + "\nFor: Instagram\n")
    assert f"First make the full video public on YouTube: {sp.LINK}" in t and "through the link in your bio" in t
    assert "- Upload: The four parts.mp4\n- Cover: Cover.jpg\n- Text: Text to paste.txt\n- Switch on the label for AI content" in t
    assert "Upload the 5 pictures in this order" in t and "Put the poll sticker" in t and f"Add a link sticker too: {sp.LINK}" in t
    assert "The full video is public already" in _read("instagram", sp.plan(public=True))
    assert "bio" not in _read("x") and "3 posts in Thread to paste.txt" in _read("x")
    assert "Document title: Four boxes before the first sentence" in _read("linkedin")
    t = _read("whatsapp")
    assert "Send the picture with the text below it: Picture.jpg" in t and "Switch off \"Allow multiple answers\"." in t and "A day later" in t


def test_every_page_says_where_its_label_for_ai_content_is():
    where = {"tiktok": "More options > AI-generated content", "instagram": "Switch on the label for AI content before you share it", "threads": "Switch on the label for AI content",
             "x": "switch on \"Made with AI\" there, too", "linkedin": "Keep that sentence."}
    for page, words in where.items():
        assert words in _read(page), page
    p = sp.plan()
    p["pages"]["whatsapp"].append({"use": "clip 1", "title": "The four parts", "text": sp.AVATAR})
    assert "Add AI content label" in _read("whatsapp", p)


def test_a_clip_without_the_presenter_speaks_of_the_voice():
    """The first shot of a clip about the app shows nobody, but the voice is still made with AI."""
    assert "The voice is made with AI" in _read("tiktok")
    p = sp.plan(presenter=[{"clip": "videos/presenter.mp4", "start": 0, "end": 30}])
    assert "The presenter is an AI avatar" in _read("tiktok", p)
    p["presenter"][0]["end"] = 21                                           # it covers no whole shot, so nobody is seen
    assert "The voice is made with AI" in _read("tiktok", p)


def test_what_has_to_wait_says_so_first():
    p = sp.plan(wait="Post this when the page can be printed.")
    assert _read("x", p).split("\n")[3:5] == ["WAIT", "Post this when the page can be printed."]
    assert social.topic_name(p) == sp.NAME + " (post later)" and social.topic_name(sp.plan()) == sp.NAME


# ---------------------------------------------------------------- YouTube

TUBE = {"youtube": "YouTube", **sp.PAGES}


def test_the_text_for_youtube_comes_apart_as_it_was_put_together():
    """The folder has one file for each field in YouTube Studio, so nobody copies a heading along."""
    cfg, p = vp.settings(), vp.pack(open_points=["Is the outline free for everybody?"])
    p["description"]["why"] += "\n\nTAGS and hashtags are two things.\nTITLE: not a heading either."          # words the user may write
    text = rules.youtube_text(p, cfg, {"captions": "Lesson 01-01 - captions for upload.srt"})
    parts = rules.youtube_parts("SYNTHETIC TEST MATERIAL. NOT FOR USE.\n\n\n" + text)
    assert list(parts) == ["OPEN POINTS FOR YOU", *social.FIELDS]
    assert parts["TITLE"] == p["title"] and parts["OTHER TITLES YOU CAN USE"].split("\n") == p["other_titles"]
    assert parts["DESCRIPTION AND HASHTAGS"] == rules.description(p, cfg).strip() and "CHAPTERS" in parts["DESCRIPTION AND HASHTAGS"]
    assert parts["TAGS"] == ", ".join(rules.tags(p, cfg)) and parts["COMMENT TO PIN"] == p["pinned_comment"]
    assert parts["IN YOUTUBE STUDIO"].startswith("Category: Education\n") and parts["IN YOUTUBE STUDIO"].endswith(rules.MADE_WITH_AI)
    assert rules.youtube_parts("Only a few words of my own.") == {}


def _tube(plan, *without):
    files = ["The four parts.mp4", "Thumbnail.jpg", "Captions.srt", *(f for f in social.FIELDS.values() if f not in without)]
    return social.youtube_first(sp.settings(pages=TUBE), plan, files)


def test_the_folder_says_where_the_video_stands_so_nobody_uploads_it_twice():
    new = _tube(sp.plan(link=""))
    assert "IT ISN'T ON YOUTUBE YET\n- Upload: The four parts.mp4\n- Title: Title.txt" in new and "YOUR COPY" not in new and "again" not in new
    here = _tube(sp.plan())
    assert "BUT NOT PUBLIC\n- Don't upload it again.\n- Watch it: " + sp.LINK in here and "- Upload:" not in here
    assert "- Change it: https://studio.youtube.com/video/synthetic01/edit" in here and "TO MAKE IT PUBLIC\n- Open the second address, and choose what Settings.txt says." in here
    assert "Not here" not in here and "write the comment in Comment to pin.txt" in here and "What you changed on YouTube yourself is not changed here." in here
    out = _tube(sp.plan(public=True, thumbnail={"words": ["Blank", "*page?*"]}), "Tags.txt", "Comment to pin.txt", "Settings.txt")
    assert "IT IS PUBLIC ON YOUTUBE" in out and "nothing left to do here" in out and "TO MAKE IT PUBLIC" not in out and "- Upload:" not in out
    assert "drawn for your other pages" in out and "nobody wrote them for this video: Tags.txt, Comment to pin.txt, Settings.txt." in out and "pin it" not in out
    late = _tube(sp.plan(wait="Post this when the page can be printed."))
    assert late.split("\n")[1:5] == ["For: YouTube", "", "WAIT", "Post this when the page can be printed."] and "TO MAKE IT PUBLIC, LATER" in late


@pytest.mark.parametrize("link, id_", [("https://youtu.be/dQw4w9WgX-Q", "dQw4w9WgX-Q"), ("https://www.youtube.com/watch?v=dQw4w9WgX-Q&t=3", "dQw4w9WgX-Q"),
                                       ("https://www.youtube.com/shorts/dQw4w9WgX-Q", "dQw4w9WgX-Q"), ("https://www.example.org/video", ""), ("", "")])
def test_the_address_in_youtube_studio(link, id_):
    assert social.studio(link) == (f"https://studio.youtube.com/video/{id_}/edit" if id_ else "")


def test_youtube_needs_no_posts_in_the_plan(check, monkeypatch):
    cfg = sp.settings(pages=TUBE)
    assert check(sp.plan(), cfg) == ([], [])
    p = sp.plan()
    p["pages"]["youtube"] = [{"use": "video", "title": "The whole lesson", "text": p["pages"]["linkedin"][1]["text"]}]
    errors, _ = check(p, cfg)
    assert errors == ["pages: YouTube needs no posts here; its folder is made from the full video and its visibility pack"]
    monkeypatch.setattr(social, "_composed", lambda *a: None)
    ws = SimpleNamespace(layout=SimpleNamespace(visibility=PLUGIN, rel=str))
    assert set(social.skeleton(ws, cfg, ITEM)["pages"]) == set(sp.PAGES)


def test_the_first_page_and_the_list_say_what_is_on_youtube(monkeypatch, tmp_path):
    a, b = sp.plan(name="Lesson 05 - How to search", order=1), sp.plan(name="Lesson 06 - How to choose", order=2, public=True)
    c, d = sp.plan(name="App video 10 - How to print", order=101, wait="Post this when the page can be printed."), sp.plan(name="App video 9 - How to add a school", order=102, link="")
    cfg = sp.settings(pages=TUBE)
    (tmp_path / "Social media/YouTube" / a["name"]).mkdir(parents=True)
    (tmp_path / "Social media/YouTube" / a["name"] / "Title.txt").write_text("One search, 20 schools\n")
    t = _start(monkeypatch, tmp_path, [a, b, d, c], cfg)
    assert "Nothing here has been posted, except the full videos: 2 are on YouTube already, but not public. 1 is public." in t
    assert "WHAT IS IN HERE\n\nYouTube/\nLinkedIn page/" in t and "In YouTube/ there is one folder for each full video" in t and "In each of the others there is one folder for each topic" in t
    rows = (tmp_path / "Social media/YouTube" / social.VIDEOS_LIST).read_text()
    assert "4 videos. 2 are on YouTube already, but not public. 1 is public. 1 is not on YouTube yet." in rows and "Your channel: https://www.youtube.com/@synthetic" in rows
    assert f"Lesson 05 - How to search\n   Title: One search, 20 schools\n   Watch: {sp.LINK}\n   Change: {social.studio(sp.LINK)}\n   Not public yet\n" in rows
    assert f"Lesson 06 - How to choose\n   Watch: {sp.LINK}\n   Change: {social.studio(sp.LINK)}\n   Public\n" in rows
    assert rows.index("App video 9 - How to add a school\n   Not on YouTube yet") < rows.index("App video 10 - How to print (post later)"), "9 comes before 10"
    t = _start(monkeypatch, tmp_path, [d], cfg)
    assert "Nothing here has been posted.\n" in t, "nothing is on YouTube"
    assert "YouTube/" not in _start(monkeypatch, tmp_path, [a], sp.settings())


# ---------------------------------------------------------------- the first page of all

def _start(monkeypatch, tmp_path, plans, cfg):
    monkeypatch.setattr(social, "plans", lambda ws: plans)
    return social.start_here(SimpleNamespace(root=tmp_path), cfg).read_text(encoding="utf-8")


def test_the_first_page_lists_lessons_by_week_then_the_others_then_what_waits(monkeypatch, tmp_path):
    a, b = sp.plan(name="Lesson 05 - How to search", order=1), sp.plan(name="Lesson 06 - How to choose", order=3, public=True)
    c = sp.plan(name="App video 1 - How to add a school", order=101, goes_with="Lesson 06 - How to choose")
    d = sp.plan(name="App video 8 - How to print", order=109, wait="Post this when the page can be printed.")
    t = _start(monkeypatch, tmp_path, [a, b, c, d], sp.settings(social={"first_week": "2027-01-04", "others": "The videos about the app"}))
    assert "Week of 4 January 2027: Lesson 05 - How to search\n   First make the full video public: " + sp.LINK in t
    assert "Week of 18 January 2027: Lesson 06 - How to choose\n   The full video is public already." in t
    assert "THE VIDEOS ABOUT THE APP, IN THIS ORDER" in t and "1. App video 1 - How to add a school\n   Goes well after: Lesson 06 - How to choose" in t
    assert t.index("THE LESSONS") < t.index("THE VIDEOS ABOUT THE APP") < t.index("WAIT WITH THESE") < t.index("App video 8")
    assert "LinkedIn page/\nThreads/\nX/\nInstagram/\nTikTok/\nWhatsApp Channel/" in t
    assert "Nothing here has been posted." in t and "\n\n\n\n" not in t


def test_the_first_page_without_dates_and_without_lessons(monkeypatch, tmp_path):
    c = sp.plan(name="App video 1 - How to add a school")
    t = _start(monkeypatch, tmp_path, [c], sp.settings(pages={"x": "X"}))
    assert "THE OTHER VIDEOS, IN THIS ORDER\n\n1. App video 1" in t and "THE LESSONS" not in t and "Week of" not in t and "between the lessons" not in t
    assert "ONCE, BEFORE THE FIRST POST" not in t, "X has no setting to make first"


def test_the_label_for_the_account_is_left_to_the_user(monkeypatch, tmp_path):
    """Everybody sees that label on the profile, and no rule says whether an avatar of oneself needs it."""
    t = _start(monkeypatch, tmp_path, [sp.plan()], sp.settings(pages={"instagram": "Instagram", "facebook": "Facebook"}))
    assert "decide about the label \"AI-generated profile\"" in t and "doesn't say whether an avatar of yourself counts" in t and "\"AI-generated Page\"" in t


# ---------------------------------------------------------------- the settings, the schema and the guide

@pytest.mark.parametrize("social_, says", [
    ({"pages": {"myspace": "MySpace"}}, "'myspace' is not one of"), ({"pages": {"x": "X/Twitter"}}, "can't be the name of a folder"), ({"pages": {"x": " . "}}, "can't be the name"),
    ({"pages": {"x": "Posts", "threads": "posts"}}, "two pages have the same folder"), ({"first_week": "2027-01-05"}, "must be a Monday"), ({"first_week": "soon"}, "must be a Monday"),
    ({"folder": "../elsewhere"}, "a folder inside the workspace"), ({"folder": ""}, "a folder inside the workspace")], ids=lambda x: x if isinstance(x, str) else "")
def test_wrong_settings_are_named(social_, says):
    v = deep_merge(config.DEFAULTS, {"visibility": {"social": social_}})["visibility"]
    assert any(says in e for e in config._visibility_problems(v)), config._visibility_problems(v)


def test_the_settings_know_the_pages_the_folders_know():
    assert set(config.SOCIAL_PAGES) - {social.YOUTUBE} == set(social.USES) <= set(rules.NETWORKS)
    assert not config._visibility_problems(sp.settings(social={"first_week": "2027-01-04"})["visibility"])


def test_the_empty_plan_is_valid_and_every_todo_is_an_error(check, monkeypatch):
    monkeypatch.setattr(social, "_composed", lambda *a: None)
    ws = SimpleNamespace(layout=SimpleNamespace(visibility=PLUGIN, rel=str))
    p = social.skeleton(ws, sp.settings(), ITEM)
    assert set(p["pages"]) == set(sp.PAGES)
    assert not [e for e in problems("social", p) if "TODO" not in e], "only what is still to be written may be wrong"
    errors, _ = check(p)
    assert errors and all("still to be written" in e for e in errors), errors


def test_the_examples_in_the_guide_are_valid():
    """Each JSON block of social-folders.md, put into a good plan."""
    text = (NEW / "references" / "social-folders.md").read_text(encoding="utf-8")
    blocks = [json.loads(b) for b in re.findall(r"```json\n(.*?)```", text, flags=re.S)]
    assert len(blocks) == 2
    for b in blocks:
        assert not problems("social", sp.plan(**({"clips": [b]} if "shots" in b else {"swipe": b}))), b
    for page, uses in social.USES.items():                                 # the table of what goes where names every use
        row = next(r for r in text.splitlines() if r.startswith(f"| {rules.NETWORKS[page].label} |"))
        assert all(f"`{u}" in row or page == "facebook" or f"`{u} 1`" in row for u in uses), (page, row)


def test_the_plan_in_the_schema_has_what_the_code_reads():
    s = json.loads((SKILL / "schemas" / "social.schema.json").read_text(encoding="utf-8"))
    assert set(sp.plan()) <= set(s["properties"])
    assert {"to", "big", "view", "card", "hold", "stay", "label"} == set(s["properties"]["clips"]["items"]["properties"]["shots"]["items"]["properties"])
