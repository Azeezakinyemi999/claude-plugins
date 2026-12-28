"""A good plan for the folders to post from, for the synthetic lesson of
visibility_packs, and the settings it is checked with. Each test changes one
thing in a copy and looks at what happens."""
from __future__ import annotations

import copy

import visibility_packs as vp
from gvlib.config import deep_merge

PAGES = {"linkedin": "LinkedIn page", "threads": "Threads", "x": "X", "instagram": "Instagram", "tiktok": "TikTok", "whatsapp": "WhatsApp Channel"}
LINK = "https://youtu.be/synthetic01"
NAME = vp.NAME["video"]
AVATAR = "The presenter is an AI avatar."

POSTS = {
    "linkedin": [
        {"use": "swipe", "title": "Four boxes before the first sentence", "text": "A blank page is a bad place to start a statement of purpose.\n\n"
                                                                                  "These slides show the outline: opening, fit, evidence, close.\n\n#StatementOfPurpose #TheGradVault"},
        {"use": "video", "title": "The whole lesson", "text": f"Your statement of purpose has to say why you, why this program, and why now.\n\nThe lesson goes "
                                                              f"through its four parts. {AVATAR}\n\n#GraduateSchool #TheGradVault"},
        {"use": "text", "title": "The childhood story", "text": "\"I have been passionate about science since I was a child.\"\n\nIt tells a committee very little. "
                                                                "A specific moment tells them how you think.\n\n{link}"}],
    "threads": [
        {"use": "text", "title": "Name them only if you can say why", "text": "Name two or three professors, but only if you can say how their work connects to your "
                                                                              "question. Who is on your list?"},
        {"use": "clip 1", "title": "The four parts", "text": f"Draw four boxes before you write a word. {AVATAR}"}],
    "x": [
        {"use": "text", "title": "Three questions", "thread": ["A statement of purpose answers three questions: why you, why this program, why now.",
                                                               "Then it needs four parts: opening, fit, evidence, close.", "The lesson goes through each of them: {link}"]},
        {"use": "clip 1", "title": "The four parts", "text": f"One page, four boxes. That is the outline. {AVATAR}"}],
    "instagram": [
        {"use": "clip 1", "title": "The four parts", "text": f"Four boxes on one page: that's how a statement of purpose begins.\n\n{AVATAR} The full lesson is on "
                                                             "YouTube. The link is in our bio.\n\n#StatementOfPurpose #TheGradVault"},
        {"use": "swipe", "title": "Four boxes before the first sentence", "text": "Save this before you open an empty document.\n\nWhich box is the hardest for you?"},
        {"use": "story", "title": "Which part is the hardest"}],
    "tiktok": [
        {"use": "clip 1", "title": "The four parts", "text": f"Statement of purpose outline: four boxes, then a few words in each. {AVATAR} #StatementOfPurpose #TheGradVault"},
        {"use": "swipe", "title": "Four boxes before the first sentence", "text": "How to plan a statement of purpose for graduate school before you write it."}],
    "whatsapp": [
        {"use": "thumbnail", "title": "The statement of purpose", "text": "*New lesson: the statement of purpose*\n\nRead only your first paragraph. Could another "
                                                                          "student have written it? Then start here: {link}"},
        {"use": "poll", "title": "Which part is the hardest", "text": "Most of you find one part harder than the others. The lesson shows how to fill it: {link}"}],
}


def settings(pages=PAGES, **visibility):
    """The settings of visibility_packs, with folders for these pages."""
    social = {"pages": dict(pages), **visibility.pop("social", {})}
    return deep_merge(vp.settings(channel="https://www.youtube.com/@synthetic", **visibility), {"visibility": {"social": social}})


def plan(item="an item", pages=PAGES, **changes):
    """A plan without errors or warnings."""
    p = {"schema_version": 1, "item": item, "name": NAME, "language": "en", "link": LINK, "public": False, "wait": "", "style": "dark", "person": False,
         "presenter": [],
         "clips": [{"from": "0:20.1", "to": "0:44", "title": "The four parts", "words": ["Blank", "*page?*"],
                    "shots": [{"to": "0:27.1", "view": [20, 20, 420, 300]}, {"card": {"eyebrow": "On one page", "title": "Four parts", "lines": ["Opening", "Fit", "Evidence", "Close"]}}],
                    "cover": {"object": {"list": [["check", "a specific moment"], ["cross", "a childhood story"]]}}}],
         "swipe": {"title": "Four boxes before the first sentence", "words": ["Blank page?", "*Draw four boxes*"], "line": "Before you write a sentence",
                   "object": {"rows": [["1", "Opening"], ["2", "Fit"]]},
                   "slides": [{"head": "Three questions", "object": {"rows": [["question", "Why you?"], ["question", "Why this program?"], ["question", "Why now?"]]}},
                              {"step": True, "head": "The opening", "object": {"compare": {"no": "I have loved science since I was a child.", "yes": "One specific moment."}}},
                              {"step": True, "head": "The fit", "text": "Name two or three professors, and say how their work connects to your question."}],
                   "end": {"words": ["Which box", "*is empty?*"], "ask": "Which part is the hardest for you?"}},
         "question": {"text": "Which part is the hardest to write?", "answers": ["The opening", "The fit", "The evidence", "The close"]},
         "pages": {n: copy.deepcopy(POSTS[n]) for n in pages}}
    p.update(copy.deepcopy(changes))
    return p
