"""What a visibility pack has to meet, and the texts made from it. Plain data:
nothing is read from a workspace, and nothing leaves this computer."""
from __future__ import annotations

import importlib.util
import json
import re
import tomllib

import pytest
from conftest import PLUGIN, SCRIPTS, SKILL, run_py
from visibility_packs import SAID, SITE, about, pack, settings

from gvlib import config
from gvlib import visibility as vis
from gvlib import visibility_rules as rules
from gvlib.timing import Cue

NEW = PLUGIN / "skills" / "gradvault-social-media-visibility"


def check(p, kind="video", cfg=None, **facts):
    return rules.check(p, cfg or settings(), about(kind, **facts))


@pytest.mark.parametrize("kind", rules.KINDS)
def test_a_good_pack_has_neither_errors_nor_warnings(kind):
    assert check(pack(kind), kind) == ([], [])


# ---------------------------------------------------------------- one mistake at a time

def _set(path, value):
    def change(p):
        *way, last = path
        for k in way:
            p = p[k]
        p[last] = value
    return change


def _posts(network, text, row=0):
    return _set(("posts", network, row, "text"), text)


@pytest.mark.parametrize("change,says", [
    (_set(("title",), "How to write a statement of purpose for graduate school " + "and more " * 6), "characters, 100 at most"),
    (_set(("title",), "Statement of purpose <for> graduate school"), "< and > are not allowed"),
    (_set(("other_titles",), ["How to write a statement of purpose for graduate school", "Your statement of purpose in four parts"]), "repeat each other"),
    (_set(("description", "first"), "Hello everyone, today we look at the statement of purpose for graduate school."), "the first lines greet"),
    (_set(("description", "more"), "x" * 5000), "characters, 5000 at most"),
    (_set(("description", "why"), "Like and subscribe to hear why you, why this program and why now."), "begs for a reaction"),
    (_set(("description", "why"), "Write to someone@example.org and ask why now."), "an email address"),
    (_set(("description", "why"), "Call +1 (555) 010-0199 22 and ask why now."), "a phone number"),
    (_set(("description", "why"), "Join us at https://chat.whatsapp.com/AbCdEf and ask why now."), "private invite"),
    (_set(("description", "why"), "It is all on https://elsewhere.example.net/page for you."), "is not your website"),
    (_set(("description", "resources"), [{"text": "The file", "url": SITE + "/a.pdf?X-Amz-Signature=abc"}]), "a signed or private address"),
    (_set(("description", "why"), "TODO: the problem"), "still to be written"),
    (_set(("description", "why"), "With the grad vault you see why you, why this program, and why now."), "write TheGradVault"),
    (_set(("tags",), ["statement of purpose for graduate school", *("a rather long tag about applications %d" % i for i in range(14))]), "500 at most"),
    (_set(("tags",), ["statement of purpose for graduate school", "sop", "SOP", "graduate school", "application"]), "one comes twice"),
    (_set(("tags",), ["statement of purpose for graduate school", "#sop", "essay", "graduate school", "application"]), "no # and no comma"),
    (_set(("hashtags",), ["#A1", "#B2", "#C3", "#D4", "#E5"]), "6 hashtags; 5 at most"),
    (_set(("hashtags",), ["#StatementOfPurpose", "#fyp"]), "says nothing about the topic"),
    (_set(("chapters",), [["0:00", "Three questions"], ["0:20", "Four parts"]]), "YouTube needs 3 or more"),
    (_set(("chapters", 0, 0), "0:04"), "the first one must be at 0:00"),
    (_set(("chapters", 1, 0), "0:58"), "it starts in the middle of a sentence"),
    (_set(("chapters", 2, 0), "0:50"), "no sentence starts there"),
    (_set(("chapters", 3, 0), "1:35"), "shorter than 10 seconds"),
    (_set(("chapters", 1, 0), "0:20.1"), "chapters"),
    (_set(("shorts", 0, "to"), "0:50"), 'it stops in the middle of "Open with a specific moment,"; use 0:44 or 1:09.5'),
    (_set(("shorts", 0, "to"), "0:43"), 'it stops in the middle of "Opening, fit, evidence and close."; use 0:27 or 0:44'),
    (_set(("shorts", 0, "from"), "0:21"), 'it starts in the middle of "Build it in four parts, on one page."; use 0:20.1 or 0:27.2'),
    (_set(("open_points",), ["TODO: what is missing"]), "open_points: still to be written"),
    (_set(("shorts", 0, "to"), "2:50"), "is not a clip of this video"),
    (_set(("cards",), [{"at": "1:38", "title": "How to write an academic CV"}]), "too close to the end"),
    (_set(("ai_presenter",), False), "made with the AI avatar"),
    (lambda p: p.pop("ai_presenter"), "say true when the presenter is an AI avatar"),
    (_set(("playlist",), "Another one"), "choose one of Applications"),
    (_set(("picture", "words"), ["How to write it", "*on a blank page*"]), "5 at most"),
    (_set(("picture", "words"), ["Statement", "*of purpose*"]), "only repeat the title"),
    (_set(("name",), "final video v2"), "does not say what it is about"),
    (_set(("name",), "Lesson 01-01"), "does not say what it is about"),
    (_set(("name",), "Picture 3"), "does not say what it is about"),
    (_set(("name",), "Lesson 01-01: What a statement is"), "it becomes a file name"),
    (_set(("search", "checked"), "TODO: where"), "say where you checked"),
    (_set(("language",), "fr"), "the item is in en, not fr"),
    (_set(("kind",), "short"), "the item is a video, not a short"),
    (lambda p: p["posts"].pop("facebook"), "nothing for Facebook"),
    (_posts("x", "A statement of purpose answers three questions. " * 7), "characters, 280 at most"),
    (_posts("instagram", "A blank page is a bad place to start. Look here: https://www.example.org"), "an address can't be tapped there"),
    (_posts("instagram", "A blank page is a bad place to start. The new lesson: {link}"), "an address can't be tapped there"),
    (_posts("whatsapp", "The lesson is ready. Read only your first paragraph today. #GraduateSchool"), "1 hashtags; none at most"),
    (_posts("facebook", "Hi everyone! Answer three questions on paper before you write: why you, why this program, why now."), "starts with a greeting"),
    (_posts("facebook", "Tag a friend who writes a statement of purpose for this program now."), "begs for a reaction"),
    (_posts("reddit", "The outline by TheGradVault: a specific moment, fit, evidence and a close. {link}"), "it is your own work"),
    (lambda p: p["posts"]["pinterest"][0].pop("where"), "name the board"),
    (lambda p: p["posts"]["pinterest"][0].pop("title"), "it needs a title"),
    (_set(("posts", "instagram", 0, "with"), "clip 3"), "there is no clip 3"),
    (lambda p: _posts("facebook", p["posts"]["linkedin"][0]["text"])(p), "say the same words"),
    (_set(("posts", "myspace"), [{"text": "Answer three questions before you write."}]), "is not one of community"),
])
def test_one_mistake_is_one_error(change, says):
    p = pack()
    change(p)
    errors, _ = check(p)
    assert any(says in e for e in errors), errors
    assert not check(pack())[0], "the pack itself is good"


@pytest.mark.parametrize("change,says", [
    (_set(("title",), "How you can plan and write your own statement of purpose for graduate school"), "a phone cuts it after about 70"),
    (_set(("title",), "What a committee wants to read from you"), "the words people search for"),
    (_set(("title",), "HOW TO WRITE A STATEMENT OF PURPOSE FOR GRADUATE SCHOOL"), "looks like shouting"),
    (_set(("description", "why"), "A committee asks why you — and why now."), "a long dash"),
    (_set(("description", "why"), "9 out of 10 drafts forget why you, why this program, and why now."), "numbers that are not said in it: 9, 10"),
    (_set(("description", "why"), "This is guaranteed to answer why you and why now."), "keep it only if the source says exactly that"),
    (_set(("tags",), ["essay", "sop", "graduate school", "application"]), "exactly as they type them"),
    (_set(("pinned_comment",), "Write your first sentence below."), "a real question gets answers"),
    (lambda p: (p.update(shorts=[]), p["posts"]["instagram"][0].pop("with"), p["posts"]["tiktok"][0].pop("with")), "no part of this video stands on its own"),
    (_set(("picture", "alt"), "A picture of an empty sheet with the words blank page."), "need not say that it is a picture"),
    (_set(("picture", "alt"), "An empty sheet with the words 9 of 10."), "numbers that are not said in it: 9, 10"),
    (_set(("posts", "tiktok", 0, "text"), "Skip the childhood story. Open with a specific moment. What was yours? #GraduateSchool"), "in the first sentence"),
    (_set(("posts", "facebook", 0, "text"), "Ask @someone about the three questions: why you, why this program, and why now."), "it names somebody with @"),
])
def test_advice_is_a_warning_and_does_not_stop_anything(change, says):
    p = pack()
    change(p)
    errors, warnings = check(p)
    assert not errors and any(says in w for w in warnings), (errors, warnings)


def test_the_pack_of_a_lessons_documents_names_every_file_once():
    p = pack("downloads")
    p["documents"].pop()
    assert "documents: the checklist is missing from the list" in check(p, "downloads")[0]
    p["documents"] += [{"kind": "quiz", "name": "The quiz", "for": "Test yourself afterwards."}]
    assert "documents: there is no quiz among the finished files" in check(p, "downloads")[0]
    p = pack("downloads")
    p["page"].update(title="A page title that is much too long for a search result, really", address="With Spaces")
    said = " | ".join(check(p, "downloads")[0])
    assert "a search result shows 60" in said and "small letters and - only" in said


def test_a_set_of_pictures_needs_one_alt_text_for_each():
    assert any("1 text(s) for 3 picture(s)" in e for e in check(pack("picture"), "picture", pictures=3)[0])


def test_another_language_needs_its_own_lines_and_a_fluent_reader():
    cfg, facts = settings(), about(language="fr")
    p = pack(language="fr")
    errors, warnings = rules.check(p, cfg, facts)
    assert any(e.startswith("labels: write ai, chapters, learn, next, playlist, resources in fr") for e in errors)
    assert any("a fluent reader has to read them" in w for w in warnings)
    p["labels"] = {"learn": "Dans cette leçon :", "chapters": "CHAPITRES", "resources": "RESSOURCES", "next": "À VOIR ENSUITE",
                   "playlist": "Toute la série", "ai": "Présenté par un avatar."}
    assert not rules.check(p, cfg, facts)[0]
    text = rules.youtube_text(p, cfg, {})
    assert "CHAPITRES\n0:00" in text and "Présenté par un avatar." in text and "CHAPTERS" not in text and "Video language: French" in text


def test_a_clip_begins_and_ends_with_whole_sentences():
    p = pack()
    p["shorts"][0].update({"from": "0:20.1", "to": "0:44"})
    assert check(p) == ([], []), "the time the message gives is right"
    assert "1. From 0:20.1 to 0:44 (24 seconds)" in rules.posts_text(p, settings(), about())
    p["shorts"][0].update({"from": "0:00", "to": "0:19.6"})
    late = [Cue(3.4, 4.0, "Staring at a blank page?"), *SAID[1:]]
    assert check(p, cues=late) == ([], ["shorts 1: nobody speaks for the first 3 seconds; start at 0:03.4"])


@pytest.mark.parametrize("seconds,down,up", [(20.04, "0:20", "0:20.1"), (60.0, "1:00", "1:00"), (27.2, "0:27.2", "0:27.2"), (3725.96, "1:02:05.9", "1:02:06")])
def test_where_to_cut_is_rounded_away_from_the_words(seconds, down, up):
    assert (rules.tenth(seconds), rules.tenth(seconds, up=True)) == (down, up) and rules.at(up) >= seconds - 1e-6


def test_what_to_watch_next_is_shown_only_when_it_leads_somewhere():
    alone, p = settings(playlists={}), pack()
    assert "WATCH NEXT\nHow to write an academic CV\nThe whole playlist: https://" in rules.description(p, settings())
    p.pop("playlist")
    text = rules.youtube_text(p, alone, {})
    assert "WATCH NEXT\n" not in text and 'Later: when "How to write an academic CV" is public' in text
    assert "End screen, last 5 seconds: Subscribe. When both videos are public, add Lesson 2: How to write an academic CV\n" in text
    p["watch_next"]["url"] = "https://youtu.be/abcdefghijk"
    text = rules.youtube_text(p, alone, {})
    assert "WATCH NEXT\nHow to write an academic CV\nhttps://youtu.be/abcdefghijk\n" in text and "Later:" not in text
    p["watch_next"] = None                                  # the last one of a series
    assert check(p, cfg=alone) == ([], [])
    text = rules.youtube_text(p, alone, {})
    assert "WATCH NEXT" not in text and "End screen, last 5 seconds: Subscribe\n" in text


def test_a_note_stands_on_its_own_and_not_among_the_links():
    p = pack()
    p["description"]["notes"] = ["The names on the screen are made up."]
    assert "/outline\n\nThe names on the screen are made up.\n\nWATCH NEXT" in rules.description(p, settings())
    p["description"]["resources"] = []
    text = rules.description(p, settings())
    assert "RESOURCES" not in text and "\n\nThe names on the screen are made up.\n\n" in text


@pytest.mark.parametrize("kind", rules.KINDS)
def test_what_only_the_creator_can_answer_stands_first(kind):
    p, cfg, facts = pack(kind, open_points=["Is the deadline still right?", "Which page do you want?"]), settings(), about(kind)
    assert check(p, kind) == ([], [])
    text = {"picture": rules.posts_text, "downloads": rules.page_text}.get(kind, lambda p, cfg, _: rules.youtube_text(p, cfg, {}))(p, cfg, facts)
    assert text.startswith("OPEN POINTS FOR YOU\n- Is the deadline still right?\n- Which page do you want?\n\n\n")
    assert "OPEN POINTS" not in rules.youtube_text(pack(), cfg, {})


def test_which_lesson_a_name_belongs_to():
    def lesson(*states):
        return {"versions": {str(n): {"status": s} for n, s in enumerate(states, 1)}}

    def found(name, pattern="Lesson {module}-{number} - {title}"):
        return vis._lesson_in(settings(name=pattern), m, name)
    m = {"lessons": {"L-01-05": lesson("superseded", "approved", "draft"), "L-02-05": lesson("approved"), "L-02-06": lesson("draft"),
                     "L-02-07": lesson("approved")}}
    assert found("Lesson 01-05 - One search") == ("L-01-05", 2), "the newest approved version"
    assert [found(n) for n in ("Lesson 02-06 - A draft", "Lesson 05 - One search", "Lesson 09-01 - Another", "One search")] == [None] * 4
    assert found("Lesson 07 - One search", "Lesson {number} - {title}") == ("L-02-07", 1)
    assert found("Lesson 05 - One search", "Lesson {number} - {title}") is None, "two lessons have this number"
    assert found("One search [L-01-05]", "{title} [{lesson}]") == ("L-01-05", 2) and found("One search", "{title}") is None


def test_a_network_that_does_not_suit_says_why_instead_of_a_weak_post():
    p = pack()
    p["posts"]["reddit"] = {"not_this_time": "no community fits this one"}
    assert not check(p)[0]
    assert "REDDIT\nNothing this time: no community fits this one" in rules.posts_text(p, settings(), about())


# ---------------------------------------------------------------- counting

@pytest.mark.parametrize("text,found", [
    ("Twenty-one names, 1,250 dollars and 3.5 years", {21, 1250, 3.5}), ("one hundred and twenty", {120}), ("two thousand five hundred", {2500}),
    ("three, four or five", {3, 4, 5}), ("nobody", set())])
def test_numbers_in_figures_and_in_words(text, found):
    got = rules.numbers(text)
    assert set(map(float, found)) <= got and (found or not got)


def test_the_names_of_other_videos_and_times_are_not_numbers_that_need_a_source():
    p = pack()
    p["description"]["why"] = "Lesson 12 at 2:30 shows why you, why this program, and why now."
    p["watch_next"]["title"] = "7 mistakes in an academic CV"
    assert check(p) == ([], [])


def test_length_is_counted_as_the_network_counts_it():
    assert rules.weight("x", "a" * 10 + " https://www.example.org/a/very/long/address") == 10 + 1 + 23
    assert rules.weight("x", "🎓") == 2 and rules.weight("threads", "🎓") == 4 and rules.weight("linkedin", "🎓") == 1
    assert rules.tag_length(["cv", "academic cv"]) == 2 + 11 + 2 + 1      # the quotes of a tag with a space, one comma
    p = pack()
    p["posts"]["x"][0]["text"] = "a" * 255 + " {link}"                    # the address is not known yet, but it counts
    assert not check(p)[0]
    p["posts"]["x"][0]["text"] = "a" * 258 + " {link}"
    assert any("X 1: 282 characters, 280 at most" in e for e in check(p)[0])


@pytest.mark.parametrize("text,says", [("0:00", 0), ("2:06", 126), ("1:02:06", 3726)])
def test_times(text, says):
    assert rules.at(text) == says and rules.clock(says) == text and rules.at("0:20.3") == 20.3
    for wrong in ("2:66", "2:6", "0:20.35", "20"):
        with pytest.raises(ValueError):
            rules.at(wrong)


# ---------------------------------------------------------------- the texts

def test_the_text_for_youtube_has_everything_in_the_order_of_the_upload():
    text = rules.youtube_text(pack(), settings(), {"captions": "Lesson 01-01 - captions for upload.srt"})
    heads = ["TITLE", "OTHER TITLES YOU CAN USE", "DESCRIPTION AND HASHTAGS", "CHAPTERS", "RESOURCES", "WATCH NEXT", "TAGS", "COMMENT TO PIN",
             "IN YOUTUBE STUDIO, AFTER THE UPLOAD"]
    where = [re.search(rf"^{re.escape(h)}", text, re.M).start() for h in heads]
    assert where == sorted(where)
    assert "Presented by an AI avatar of A. Synthetic.\n\n#StatementOfPurpose #GraduateSchool #TheGradVault" in text
    assert "Altered or synthetic content: Yes" in text and "Subtitles: Lesson 01-01 - captions for upload.srt" in text
    assert "statement of purpose for graduate school, how to write" in text and "The Grad Vault, TheGradVault" in text


def test_the_link_is_a_note_until_the_video_is_public():
    p, cfg = pack(), settings()
    text = rules.posts_text(p, cfg, about())
    assert "[link to the video]" in text and "{link}" not in text and "Nothing here has been posted." in text
    p["link"] = "https://youtu.be/abcdefghijk"
    text = rules.posts_text(p, cfg, about())
    assert "https://youtu.be/abcdefghijk" in text and "[link to" not in text and not check(p)[0]


def test_the_text_for_the_other_pages_has_each_page_once_and_the_clips():
    text = rules.posts_text(pack(), settings(), about())
    for n in rules.NETWORKS.values():
        assert len(re.findall(rf"^{re.escape(n.label.upper())}\b", text, re.M)) == 1, n.label
    assert "a thread of 2" in text and "1. From 0:20 to 0:44 (24 seconds)" in text and "switch on the label for AI content" in text


@pytest.mark.parametrize("kind,head", [("video", "ALT TEXT OF THE PICTURE FOR POSTS"), ("short", "ALT TEXT OF THE COVER"), ("picture", "ALT TEXT"),
                                       ("downloads", "ALT TEXT OF THE PICTURE FOR THE DOCUMENTS")])
def test_what_the_picture_shows_stands_once_above_the_posts(kind, head):
    p = pack(kind)
    p["posts"].pop("pinterest")                             # a pin repeats it, because it has a field of its own for it
    text = (rules.page_text if kind == "downloads" else rules.posts_text)(p, settings(), about(kind))
    shows = p["alt"][0] if kind == "picture" else p["picture"]["alt"]
    assert re.search(rf"^{head} \([^\n]+\)\n{re.escape(shows)}\n\n\n", text, re.M), text
    assert text.count(shows) == 1 and text.index("POSTS FOR: ") < text.index(shows) < text.index("YOUTUBE COMMUNITY")


def test_the_text_for_a_page_with_documents():
    text = rules.page_text(pack("downloads"), settings(), about("downloads"))
    assert text.startswith("TITLE OF THE PAGE") and f"{SITE}/.../statement-of-purpose" in text
    assert "The guide\n   Start here, before you write.\n   guide.docx, guide.pdf" in text and "[link to the page]" in text


# ---------------------------------------------------------------- settings

def _toml(tmp_path, body):
    p = tmp_path / "gradvault.toml"
    p.write_text("schema_version = 1\n" + body)
    return p


def test_the_example_settings_are_the_defaults():
    example = tomllib.loads(config.EXAMPLE.read_text(encoding="utf-8"))["visibility"]
    assert example == config.DEFAULTS["visibility"]
    assert set(rules.NETWORKS) == set(config.VISIBILITY_NETWORKS) - {"youtube"}


@pytest.mark.parametrize("line,says", [
    ('networks = ["youtube", "myspace"]', "'myspace' is not one of"), ('highlight = "yellow"', "#RRGGBB"), ('hashtag = "TheGradVault"', "starts with #"),
    ('website = "http://example.org"', "https://"), ('website = "https://chat.whatsapp.com/AbC"', "private invite"),
    ('folder = "/tmp/elsewhere"', "a folder inside the workspace"), ('folders = ["../elsewhere"]', "a folder inside the workspace"),
    ('since = "soon"', "a day such as"), ('since = "2027-02-30"', "a day such as"), ('since = "2027-01-31T18:30:00Z"', "a day such as"),
    ('name = "Lesson {number}"', "needs {title}"), ('name = "{title} {file}"', "needs {title}")])
def test_a_wrong_setting_is_named(tmp_path, line, says):
    with pytest.raises(config.ConfigError) as e:
        config.load(_toml(tmp_path, "[visibility]\n" + line + "\n"))
    assert says in str(e.value)


# ---------------------------------------------------------------- the search helper

def _search_words():
    spec = importlib.util.spec_from_file_location("search_words", NEW / "scripts" / "search_words.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("phrase,says", [
    ("the grad vault application manager", "it names"), ("how TheGradVault works", "it names"), ("cv help by a synthetic", "it names A. Synthetic"),
    ("write to someone@example.org please", "an address or an account"), ("@someone statement of purpose", "an address or an account"),
    ("example.org statement of purpose", "an address or an account"), ("statement", "two to ten words"), ("a b c d e f g h i j k", "two to ten words"),
    ("statement of purpose for graduate school", None), ("cv for phd application", None)])
def test_only_general_phrases_may_leave_this_computer(phrase, says):
    why = _search_words().why_not(phrase, ["TheGradVault", "The Grad Vault", "A. Synthetic"])
    assert why is None if says is None else says in why


def test_one_refused_phrase_stops_all_of_them_before_anything_is_sent(ws, monkeypatch, capsys):
    mod, sent = _search_words(), []
    monkeypatch.setattr(mod, "ask", lambda *a: sent.append(a) or ["statement of purpose for masters"])
    monkeypatch.setattr("sys.argv", ["search_words.py", "-w", str(ws), "statement of purpose", "what is TheGradVault"])
    assert mod.main() == 1 and not sent
    assert "refused, nothing was sent" in capsys.readouterr().err
    monkeypatch.setattr("sys.argv", ["search_words.py", "-w", str(ws), "statement of purpose", "--json"])
    assert mod.main() == 0 and sent == [("statement of purpose", "en", "US")]
    assert json.loads(capsys.readouterr().out)["answers"] == {"statement of purpose": ["statement of purpose for masters"]}
    monkeypatch.setattr(mod, "ask", lambda *a: None)                      # no network
    assert mod.main() == 2


def test_the_search_helper_explains_itself():
    assert "Writes nothing" in run_py(NEW / "scripts" / "search_words.py", "-h", check=True).stdout


# ---------------------------------------------------------------- nothing is published

def test_the_visibility_code_has_no_way_to_reach_the_internet():
    files = [SCRIPTS / "gvlib" / n for n in ("visibility.py", "visibility_rules.py", "visual.py", "commands/visibility.py")]
    files += [SCRIPTS / "hooks" / "visibility_due.py", SCRIPTS / "tools" / "person.swift"]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(?:import|from)\s+(?:urllib\.request|http|socket|requests|smtplib|webbrowser)\b|URLSession|\bcurl\b", text, re.M), f.name
    assert "never publish" in (NEW / "SKILL.md").read_text().lower() and (SKILL / "SKILL.md").is_file()
