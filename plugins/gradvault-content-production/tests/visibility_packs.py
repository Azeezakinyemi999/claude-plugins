"""Good visibility packs for the synthetic lesson, and what they are checked
against. Each test changes one thing in a copy and looks at what happens."""
from __future__ import annotations

import copy

from gvlib import visibility_rules as rules
from gvlib.config import DEFAULTS, deep_merge
from gvlib.timing import Cue

SITE = "https://www.example.org"
PLAYLIST = "https://www.youtube.com/playlist?list=PLsynthetic"

# What the invented 100-second video says, and when.
SAID = [Cue(a, z, t) for a, z, t in (
    (0.3, 4.0, "Staring at a blank page?"),
    (4.2, 11.0, "A statement of purpose answers three questions."),
    (11.3, 19.6, "Why you, why this program, and why now."),
    (20.1, 27.0, "Build it in four parts, on one page."),
    (27.2, 44.0, "Opening, fit, evidence and close."),
    (45.2, 58.0, "Open with a specific moment,"),
    (58.0, 69.5, "not with a childhood story."),
    (70.0, 84.0, "Then name two or three professors, and say how their work connects to your question."),
    (84.4, 99.0, "Close with what you will do after the program."))]

POSTS = {
    "community": [{"text": "Which part of your statement of purpose is the hardest to start?\n\nA. The opening\nB. The fit\nC. The evidence\n"
                           "D. The close\n\nThe new lesson goes through all four: {link}"}],
    "instagram": [{"with": "clip 1", "text": "A blank page is a bad place to start.\n\nDraw four boxes instead: opening, fit, evidence, close. Write "
                                             "a few words in each box, and only then a sentence.\n\nThe lesson is on our YouTube channel. The link is "
                                             "in our bio.\n\n#StatementOfPurpose #GraduateSchool"}],
    "tiktok": [{"with": "clip 1", "text": "Statement of purpose for graduate school: skip the childhood story. Open with a specific moment that led to "
                                          "your question. What was yours? #StatementOfPurpose #GraduateSchool"}],
    "facebook": [{"text": "Before you write a sentence, answer three questions on paper: why you, why this program, and why now.\n\nIf the second "
                          "answer would fit any school, look at the program's professors again. The lesson shows how: {link}"}],
    "linkedin": [{"text": "\"I have been passionate about science since I was a child.\"\n\nMany drafts begin like that, and it tells a committee very "
                          "little. A specific moment from a project tells them how you think.\n\nThe new lesson covers the opening and the three "
                          "parts after it: {link}\n\n#GraduateSchool #StatementOfPurpose"}],
    "x": [{"text": "A statement of purpose answers three questions: why you, why this program, why now."},
          {"text": "Then it needs four parts: opening, fit, evidence, close. The lesson goes through each of them: {link}"}],
    "threads": [{"text": "Name two or three professors in your statement of purpose, but only if you can say how their work connects to your "
                         "question. Who is on your list?\n\n#GraduateSchool"}],
    "whatsapp": [{"text": "*New lesson: the statement of purpose*\n\nTake your draft and read only the first paragraph. Could another student have "
                          "written it? Then start with this lesson: {link}"}],
    "pinterest": [{"title": "Statement of purpose outline for graduate school", "where": "Graduate School Applications",
                   "text": "Plan your statement of purpose for graduate school before you write it. Four parts: opening, fit, evidence and "
                           "close. {link}"}],
    "reddit": [{"title": "How I split a statement of purpose into four parts", "where": "a community about applications, rules read",
                "text": "I made a short lesson about this, so this is my own work. The outline without the video: opening with a specific moment, fit "
                        "with the program, evidence that you can do it, and a close about what comes after. {link}"}],
    "bluesky": [{"text": "Your statement of purpose has room for only so much. Leave out the childhood story and use the space for evidence. {link}\n\n"
                         "#GraduateSchool"}],
}


def settings(**visibility):
    """The default settings with an invented site and playlist, every network on."""
    return deep_merge(DEFAULTS, {
        "brand": {"creator": "A. Synthetic", "ai_disclosure": "Presented by an AI avatar of A. Synthetic."},
        "visibility": {"website": SITE, "playlists": {"Applications": PLAYLIST}, "networks": ["youtube", *rules.NETWORKS], **visibility}})


def about(kind="video", **more):
    """The facts about the finished item."""
    known = {"video": dict(seconds=100.0, cues=list(SAID), said=" ".join(c.text for c in SAID), avatar=True),
             "short": dict(seconds=100.0, cues=list(SAID), said=" ".join(c.text for c in SAID), avatar=True),
             "picture": dict(pictures=1), "downloads": dict(documents={"guide": ["guide.docx", "guide.pdf"], "checklist": ["checklist.docx"]})}[kind]
    return rules.Facts(kind=kind, name=NAME[kind], **{**known, **more})


NAME = {"video": "Lesson 01-01 - What a statement of purpose is for", "short": "Lesson 01-01 - What a statement of purpose is for",
        "picture": "Four parts of a statement of purpose", "downloads": "Lesson 01-01 - What a statement of purpose is for"}


def pack(kind="video", item="an item", networks=None, **changes):
    """A pack without errors or warnings. `networks`: only the posts for these."""
    p = {"schema_version": 1, "item": item, "kind": kind, "language": "en", "name": NAME[kind],
         "search": {"phrase": "statement of purpose for graduate school", "also": ["how to write a statement of purpose"],
                    "checked": "YouTube suggestions, on the day of the test"},
         "promise": "After this you can plan a statement of purpose in four parts."}
    if kind in ("video", "short"):
        p.update(ai_presenter=True, title="How to write a statement of purpose for graduate school",
                 other_titles=["Statement of purpose: what goes into each part", "Your statement of purpose in four parts"],
                 description={"first": "Learn how to write a statement of purpose for graduate school, starting from a blank page.",
                              "why": "A committee wants to know why you, why this program, and why now.",
                              "learn": ["The three questions it has to answer", "What goes into each of the four parts", "How to open it"],
                              "resources": [{"text": "The outline to copy", "url": SITE + "/outline"}]},
                 hashtags=["#StatementOfPurpose", "#GraduateSchool"], playlist="Applications",
                 watch_next={"name": "Lesson 2", "title": "How to write an academic CV", "url": ""})
    if kind == "video":
        p.update(chapters=[["0:00", "Three questions"], ["0:20", "Four parts"], ["0:45", "The opening"], ["1:10", "Naming professors"]],
                 tags=["statement of purpose for graduate school", "how to write a statement of purpose", "statement of purpose outline",
                       "graduate school application"],
                 pinned_comment="What is the first sentence of your statement of purpose right now?", cards=[],
                 shorts=[{"from": "0:20", "to": "0:44", "title": "The parts of a statement of purpose", "first_words": "Draw four boxes"}])
    if kind == "picture":
        p["alt"] = ["Four boxes with the words opening, fit, evidence and close."]
    if kind == "downloads":
        p.update(page={"title": "Statement of purpose: guide and checklist", "address": "statement-of-purpose",
                       "description": "A short guide and a checklist for your statement of purpose, to plan it before you write it."},
                 documents=[{"kind": "guide", "name": "The guide", "for": "Start here, before you write."},
                            {"kind": "checklist", "name": "The checklist", "for": "Use it before you send your statement."}])
    if kind != "picture":
        p["picture"] = {"words": ["Blank", "*page?*"], "alt": "An empty sheet with the words blank page.", "style": "dark",
                        "object": {"list": [["check", "a specific moment"], ["cross", "a childhood story"]]}, "person": False}
    posts = {n: copy.deepcopy(x) for n, x in POSTS.items() if kind in rules.NETWORKS[n].kinds and (networks is None or n in networks)}
    if kind != "video":
        for rows in posts.values():
            for row in rows:
                row.pop("with", None)
    p["posts"] = posts
    p.update(copy.deepcopy(changes))
    return p
