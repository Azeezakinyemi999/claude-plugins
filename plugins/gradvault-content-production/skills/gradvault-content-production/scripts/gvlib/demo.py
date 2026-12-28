"""Synthetic material for development and tests (`gv.py demo DIR`).

Everything here is invented and labelled SYNTHETIC: a small fictional
curriculum about graduate applications ("Example University", "Fellowship X")
with deliberate traps for the pipeline to catch:

- an exact duplicate and a near-duplicate of the same notes
- a dated deadline ("December 1, 2021") and other time-sensitive wording
- a contradiction between two sources about Fellowship X's GPA rule
- a scanned image with no text layer (needs the file reader)
- an audio file with a transcript beside it
- a topic (assistantships) with no source at all

None of it is real guidance and none of it may be published.
"""
from __future__ import annotations

import copy
import subprocess
from pathlib import Path
from typing import Any, Dict

BANNER = "SYNTHETIC TEST MATERIAL - invented for software testing, not real guidance."

SOP_NOTES = f"""# Statement of purpose: what it is for

{BANNER}

A statement of purpose tells an admissions committee three things: why you, why this program, and why now.
Committees read it to judge fit between your goals and the program's strengths.
Start with a specific moment that shaped your research question, not a childhood story.
Name two or three faculty whose work connects to your question, and say how.
Close with what you will do in the program and after it.

Common mistakes: repeating the CV line by line, praising the university in general terms,
and writing about passion without evidence.

The Example University deadline is December 1, 2021, and the fee is currently 75 dollars.
Keep the statement to about two pages unless the program says otherwise.
"""

SOP_NOTES_V2 = SOP_NOTES.replace("Close with what you will do in the program and after it.",
                                 "Close with what you plan to do in the program and after it.")

LETTERS = [
    ("Recommendation letters", 1),
    (BANNER, 0),
    ("Choose recommenders who know your research work closely, not only senior names.", 0),
    ("Ask at least six weeks before the deadline and offer a short brief: your goals, the programs, "
     "and two projects they saw you do.", 0),
    ("Send a polite reminder one week before each deadline.", 0),
    ("Common mistakes", 2),
    ("Asking a famous professor who barely knows you; sending no brief; asking a week before the deadline.", 0),
]

FUNDING_SRT_CUES = [
    "Welcome to this synthetic funding talk.",
    BANNER,
    "Fellowships are awards that pay a stipend without teaching duties.",
    "To find them, search your field's professional societies and your target department's funding page.",
    "Fellowship X requires a minimum GPA of 3.5 and two letters.",
    "Most fellowships ask for a research proposal of one to three pages.",
]

FUNDING_PDF_LINES = [
    "Funding handout (synthetic)",
    BANNER,
    "Fellowship X has no GPA minimum; it asks for three letters and a two-page proposal.",
    "Eligibility rules change: check the official call each cycle before applying.",
    "Keep a spreadsheet of deadlines, requirements and contacts for every fellowship.",
]

SOP_SLIDES = [
    ("Structure of a statement of purpose", ["Opening: a specific research moment", "Fit: faculty and resources",
                                             "Evidence: projects and results", "Close: plans in and after the program"],
     "Speaker notes: synthetic workshop deck. Walk through each part with an example."),
    ("What to avoid", ["Listing the CV line by line", "Generic praise of the university", "Passion without evidence"],
     "Speaker notes: ask the audience which mistake they have seen most."),
]

CURRICULUM_HEADINGS = [
    ("Synthetic Curriculum v0 (test fixture)", 0),
    (BANNER, None),
    ("Programme objectives: learners can plan and write a complete graduate application and find funding.", None),
    ("1. Applications", 1),
    ("1.1 Statement of purpose", 2),
    ("Purpose of the statement; structure; common mistakes.", None),
    ("1.2 Recommendation letters", 2),
    ("Choosing recommenders; asking and following up.", None),
    ("2. Funding", 1),
    ("2.1 Fellowships", 2),
    ("Finding fellowships; eligibility and requirements.", None),
    ("2.2 Assistantships", 2),
    ("Teaching and research assistantships.", None),
]


def write_sources(folder: Path, with_media: bool = True) -> Path:
    """Write the synthetic source files into `folder` (created)."""
    import docx
    from pptx import Presentation
    from pptx.util import Inches
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "sop-notes.md").write_text(SOP_NOTES, encoding="utf-8")
    (folder / "sop-notes-copy.md").write_text(SOP_NOTES, encoding="utf-8")
    (folder / "sop-notes-v2.md").write_text(SOP_NOTES_V2, encoding="utf-8")

    d = docx.Document()
    for text, level in LETTERS:
        if level:
            d.add_heading(text, level)
        else:
            d.add_paragraph(text)
    d.save(folder / "letters-guide.docx")

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for title, bullets, notes in SOP_SLIDES:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        body = s.placeholders[1].text_frame
        body.text = bullets[0]
        for b in bullets[1:]:
            body.add_paragraph().text = b
        s.notes_slide.notes_text_frame.text = notes
    prs.save(folder / "sop-workshop.pptx")

    srt = []
    for i, cue in enumerate(FUNDING_SRT_CUES, 1):
        a, b = (i - 1) * 4, i * 4
        srt.append(f"{i}\n00:00:{a:02d},000 --> 00:00:{b:02d},000\n{cue}\n")
    (folder / "funding-talk.srt").write_text("\n".join(srt), encoding="utf-8")

    c = canvas.Canvas(str(folder / "funding-handout.pdf"), pagesize=A4)
    t = c.beginText(60, 780)
    for line in FUNDING_PDF_LINES:
        t.textLine(line)
    c.drawText(t)
    c.showPage()
    c.save()

    _scan_image(folder / "whiteboard-scan.png")
    if with_media:
        _tone(folder / "funding-talk.m4a")  # transcript: funding-talk.srt beside it
    return folder


def _scan_image(path: Path) -> None:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (800, 300), "white")
    dr = ImageDraw.Draw(img)
    dr.text((20, 20), "SYNTHETIC whiteboard: SOP = why you, why here, why now", fill="black")
    img.save(path)


def _tone(path: Path) -> None:
    try:
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                        "-i", "sine=f=330:d=2", "-c:a", "aac", str(path)], check=True)
    except (OSError, subprocess.CalledProcessError):
        path.write_bytes(b"")  # still a media file for classification


def write_curriculum_docx(path: Path) -> Path:
    import docx

    d = docx.Document()
    for text, level in CURRICULUM_HEADINGS:
        if level is None:
            d.add_paragraph(text)
        else:
            d.add_heading(text, level)
    d.save(path)
    return path


# The curriculum Claude would produce from the document above, reviewed by a
# person. Source references are filled in by `demo` once ids are known.
CURRICULUM: Dict[str, Any] = {
    "schema_version": 1,
    "title": "Synthetic Curriculum v0 (test fixture)",
    "synthetic": True,
    "audience": "Prospective graduate students (synthetic)",
    "objectives": [
        {"id": "PO-1", "text": "Plan and write a complete graduate application."},
        {"id": "PO-2", "text": "Find and assess funding options."},
    ],
    "categories": [
        {"id": "C-01", "title": "Applications", "topics": [
            {"id": "T-01-01", "title": "Statement of purpose", "subtopics": [
                {"id": "T-01-01-a", "title": "Purpose of the statement"},
                {"id": "T-01-01-b", "title": "Structure"},
                {"id": "T-01-01-c", "title": "Common mistakes"}]},
            {"id": "T-01-02", "title": "Recommendation letters", "subtopics": [
                {"id": "T-01-02-a", "title": "Choosing recommenders"},
                {"id": "T-01-02-b", "title": "Asking and following up"}]}]},
        {"id": "C-02", "title": "Funding", "topics": [
            {"id": "T-02-01", "title": "Fellowships", "subtopics": [
                {"id": "T-02-01-a", "title": "Finding fellowships"},
                {"id": "T-02-01-b", "title": "Eligibility and requirements"}]},
            {"id": "T-02-02", "title": "Assistantships", "subtopics": []}]},
    ],
    "modules": [
        {"id": "M-01", "title": "Applications", "category": "C-01", "lessons": [
            {"id": "L-01-01", "title": "What a statement of purpose is for", "topics": ["T-01-01-a", "T-01-01-b"],
             "objectives": [
                 {"id": "LO-01-01-1", "text": "Explain the three questions a statement of purpose answers.", "bloom": "understand"},
                 {"id": "LO-01-01-2", "text": "Outline a statement of purpose with an opening, fit, evidence and close.", "bloom": "apply"}],
             "prerequisites": [], "resource_needs": ["guide", "checklist", "slides", "video", "quiz"],
             "priority": 1, "est_minutes": 10},
            {"id": "L-01-02", "title": "Avoiding common statement mistakes", "topics": ["T-01-01-c"],
             "objectives": [{"id": "LO-01-02-1", "text": "Identify three common mistakes in a draft statement.", "bloom": "analyze"}],
             "prerequisites": ["L-01-01"], "resource_needs": ["checklist", "worksheet", "quiz"],
             "priority": 2, "est_minutes": 8},
            {"id": "L-01-03", "title": "Getting strong recommendation letters", "topics": ["T-01-02-a", "T-01-02-b"],
             "objectives": [{"id": "LO-01-03-1", "text": "Choose recommenders and prepare a request brief.", "bloom": "apply"}],
             "prerequisites": [], "resource_needs": ["guide", "template", "slides"],
             "priority": 2, "est_minutes": 8}]},
        {"id": "M-02", "title": "Funding", "category": "C-02", "lessons": [
            {"id": "L-02-01", "title": "Finding fellowships", "topics": ["T-02-01-a", "T-02-01-b"],
             "objectives": [{"id": "LO-02-01-1", "text": "Describe where to search for fellowships and how to track them.", "bloom": "understand"}],
             "prerequisites": [], "resource_needs": ["guide", "worksheet", "video"],
             "priority": 1, "est_minutes": 10},
            {"id": "L-02-02", "title": "Assistantships explained", "topics": ["T-02-02"],
             "objectives": [{"id": "LO-02-02-1", "text": "Compare teaching and research assistantships.", "bloom": "analyze"}],
             "prerequisites": ["L-02-01"], "resource_needs": ["guide", "faq"],
             "priority": 3, "est_minutes": 6}]},
    ],
    "assumptions": ["Learners are applying to research master's or doctoral programs (synthetic)."],
    "open_questions": ["Which regions do the funding lessons cover? (synthetic question)"],
}


def curriculum() -> Dict[str, Any]:
    return copy.deepcopy(CURRICULUM)


def master_lesson(ws) -> Dict[str, Any]:
    """The master lesson Claude would draft for L-01-01 from the synthetic
    sources: every quote is located in the extracted text, so the checker
    can verify it. The dated 2021 deadline stays unverified."""
    from .registry import text_of

    m = ws.load()
    src = {Path(r["path"]).name: r for r in m["sources"].values() if r["status"] == "active"}

    def ref(name: str, quote: str) -> Dict[str, str]:
        rec = src[name]
        lines = text_of(ws, rec).splitlines()
        n = next(i for i, l in enumerate(lines, 1) if quote in l)
        return {"ref": f"{rec['id']}:L{n}", "quote": quote}

    notes, deck = "sop-notes.md", "sop-workshop.pptx"
    claims = [
        ("c1", "A statement of purpose answers three questions: why you, why this program, why now.",
         [ref(notes, "why you, why this program, and why now")]),
        ("c2", "Committees read it to judge fit between the applicant's goals and the program's strengths.",
         [ref(notes, "Committees read it to judge fit between your goals and the program's strengths.")]),
        ("c3", "Open with a specific moment that shaped the research question, not a childhood story.",
         [ref(notes, "Start with a specific moment that shaped your research question, not a childhood story.")]),
        ("c4", "Name two or three faculty whose work connects to the question, and say how.",
         [ref(notes, "Name two or three faculty whose work connects to your question, and say how.")]),
        ("c5", "Close with plans in the program and after it.",
         [ref(notes, "Close with what you will do in the program and after it."),
          ref(deck, "Close: plans in and after the program")]),
        ("c6", "A four-part structure: opening, fit, evidence, close.",
         [ref(deck, "Opening: a specific research moment"), ref(deck, "Evidence: projects and results")]),
        ("c7", "Common mistakes: repeating the CV, generic praise of the university, passion without evidence.",
         [ref(notes, "repeating the CV line by line, praising the university in general terms"),
          ref(notes, "writing about passion without evidence")]),
        ("c8", "Keep it to about two pages unless the program says otherwise.",
         [ref(notes, "Keep the statement to about two pages unless the program says otherwise.")]),
    ]
    return {
        "schema_version": 1, "id": "L-01-01", "title": "What a statement of purpose is for", "language": "en",
        "synthetic": True,
        "curriculum": {"version": m["curriculum"]["version"], "module": "M-01", "category": "C-01",
                       "topics": ["T-01-01-a", "T-01-01-b"]},
        "audience": "Prospective graduate students (synthetic)",
        "summary": ("SYNTHETIC. A statement of purpose answers why you, why this program and why now. "
                    "This lesson explains what committees look for and a four-part structure for writing one."),
        "objectives": [
            {"id": "LO-01-01-1", "text": "Explain the three questions a statement of purpose answers.", "bloom": "understand"},
            {"id": "LO-01-01-2", "text": "Outline a statement of purpose with an opening, fit, evidence and close.", "bloom": "apply"}],
        "prerequisites": [],
        "key_concepts": [
            {"id": "K1", "term": "Statement of purpose", "definition": "A document that answers why you, why this program and why now.", "claims": ["c1"]},
            {"id": "K2", "term": "Fit", "definition": "How well your goals match the program's strengths.", "claims": ["c2"]}],
        "sections": [
            {"id": "S1", "heading": "What the statement is for", "objectives": ["LO-01-01-1"], "claims": ["c1", "c2"],
             "slide_points": ["Why you?", "Why this program?", "Why now?",
                              "Committees judge fit: your goals and the program's strengths"],
             "body": ["A statement of purpose answers three questions: why you, why this program, and why now.",
                      "Committees use it to judge fit: how your goals line up with what the program does well."]},
            {"id": "S2", "heading": "A four-part structure", "objectives": ["LO-01-01-2"], "claims": ["c3", "c4", "c5", "c6"],
             "diagram": "D1",
             "slide_points": ["Opening: a specific research moment", "Fit: two or three faculty, and how",
                              "Evidence: projects and results", "Close: plans in and after the program"],
             "body": ["Build it in four parts.",
                      "- Opening: a specific moment that shaped your research question.",
                      "- Fit: two or three faculty whose work connects to your question, and how.",
                      "- Evidence: the projects and results that show you can do the work.",
                      "- Close: what you will do in the program and after it."]}],
        "examples": [
            {"id": "E1", "title": "Opening: before and after", "kind": "before-after", "claims": ["c3"],
             "body": ["Before: a childhood story about loving the subject.",
                      "After: the specific moment that shaped your research question."]}],
        "common_mistakes": [
            {"id": "X1", "mistake": "Repeating the CV line by line.", "fix": "Pick the evidence that supports your question.", "claims": ["c7"]},
            {"id": "X2", "mistake": "Praising the university in general terms.", "fix": "Name faculty and say how their work connects.", "claims": ["c7", "c4"]},
            {"id": "X3", "mistake": "Passion without evidence.", "fix": "Show it with projects and results.", "claims": ["c7", "c6"]}],
        "recommendations": [
            {"id": "R1", "text": "Keep it to about two pages unless the program says otherwise.", "claims": ["c8"]},
            {"id": "R2", "text": "Name two or three faculty and say how their work connects to yours.", "claims": ["c4"]}],
        "claims": [{"id": i, "text": t, "refs": r} for i, t, r in claims],
        "unverified_claims": [
            {"text": "The Example University deadline is December 1, 2021.",
             "why": "dated (2021) and time-sensitive in the source",
             "needed": "the current deadline from the official program page"}],
        "limitations": ["Synthetic test material, not real guidance.",
                        "Programs set their own length and prompts; their instructions come first."],
        "glossary_terms": ["statement of purpose", "fit", "admissions committee"],
        "diagrams": [{"id": "D1", "type": "process", "title": "Four-part structure", "claims": ["c6"],
                      "nodes": [{"id": "n1", "label": "Opening", "detail": "a specific research moment"},
                                {"id": "n2", "label": "Fit", "detail": "faculty and resources"},
                                {"id": "n3", "label": "Evidence", "detail": "projects and results"},
                                {"id": "n4", "label": "Close", "detail": "plans in and after the program"}]}],
        "faq": [{"q": "How long should it be?", "a": "About two pages, unless the program says otherwise.", "claims": ["c8"]}],
        "video": {"hook": "Staring at a blank page?",
                  "key_line": "Open with a specific moment, not a childhood story.",
                  "call_to_action": "Outline your four parts before you write a full draft."},
    }


def master_lesson_02(ws) -> Dict[str, Any]:
    """L-01-02: no FAQ and no diagram, so the builders' "not applicable"
    paths and the section-based template are exercised."""
    from .registry import text_of

    m = ws.load()
    src = {Path(r["path"]).name: r for r in m["sources"].values() if r["status"] == "active"}

    def ref(name: str, quote: str) -> Dict[str, str]:
        rec = src[name]
        lines = text_of(ws, rec).splitlines()
        n = next(i for i, l in enumerate(lines, 1) if quote in l)
        return {"ref": f"{rec['id']}:L{n}", "quote": quote}

    notes, deck = "sop-notes.md", "sop-workshop.pptx"
    claims = [
        ("c1", "Repeating the CV line by line is a common mistake.",
         [ref(notes, "repeating the CV line by line"), ref(deck, "Listing the CV line by line")]),
        ("c2", "Praising the university in general terms is a common mistake.",
         [ref(notes, "praising the university in general terms"), ref(deck, "Generic praise of the university")]),
        ("c3", "Writing about passion without evidence is a common mistake.",
         [ref(notes, "writing about passion without evidence"), ref(deck, "Passion without evidence")]),
        ("c4", "Name two or three faculty whose work connects to the question, and say how.",
         [ref(notes, "Name two or three faculty whose work connects to your question, and say how.")]),
        ("c5", "Evidence means projects and results.", [ref(deck, "Evidence: projects and results")]),
    ]
    return {
        "schema_version": 1, "id": "L-01-02", "title": "Avoiding common statement mistakes", "language": "en",
        "synthetic": True,
        "curriculum": {"version": m["curriculum"]["version"], "module": "M-01", "category": "C-01",
                       "topics": ["T-01-01-c"]},
        "audience": "Prospective graduate students (synthetic)",
        "summary": ("SYNTHETIC. Three mistakes come up again and again in draft statements of purpose. "
                    "This lesson shows how to spot each one and what to write instead."),
        "objectives": [{"id": "LO-01-02-1", "text": "Identify three common mistakes in a draft statement.",
                        "bloom": "analyze"}],
        "prerequisites": ["L-01-01"],
        "key_concepts": [{"id": "K1", "term": "Generic praise",
                          "definition": "Praising the university in general terms instead of naming a real connection.",
                          "claims": ["c2"]}],
        "sections": [
            {"id": "S1", "heading": "Three mistakes to look for", "objectives": ["LO-01-02-1"],
             "claims": ["c1", "c2", "c3"],
             "body": ["Three mistakes come up again and again in draft statements.",
                      "- Repeating the CV line by line.", "- Praising the university in general terms.",
                      "- Writing about passion without evidence."]},
            {"id": "S2", "heading": "What to write instead", "objectives": ["LO-01-02-1"], "claims": ["c4", "c5"],
             "body": ["Replace each mistake with something specific.",
                      "- Instead of the CV, choose the projects and results that matter for your question.",
                      "- Instead of general praise, name two or three faculty and say how their work connects.",
                      "- Instead of claiming passion, show it with projects and results."]}],
        "examples": [{"id": "E1", "title": "Generic praise: before and after", "kind": "before-after",
                      "claims": ["c2", "c4"],
                      "body": ["Before: praising the university in general terms.",
                               "After: naming faculty whose work connects to your question, and how."]}],
        "common_mistakes": [
            {"id": "X1", "mistake": "Repeating the CV line by line.",
             "fix": "Choose the projects and results that matter for your question.", "claims": ["c1", "c5"]},
            {"id": "X2", "mistake": "Praising the university in general terms.",
             "fix": "Name two or three faculty and say how their work connects.", "claims": ["c2", "c4"]},
            {"id": "X3", "mistake": "Passion without evidence.", "fix": "Show it with projects and results.",
             "claims": ["c3", "c5"]}],
        "recommendations": [{"id": "R1", "text": "Name faculty and say how their work connects, instead of praising "
                                                 "the university.", "claims": ["c4"]}],
        "claims": [{"id": i, "text": t, "refs": r} for i, t, r in claims],
        "unverified_claims": [],
        "limitations": ["Synthetic test material, not real guidance."],
        "glossary_terms": ["statement of purpose"],
        "diagrams": [], "faq": [],
    }


def assessment(ws) -> Dict[str, Any]:
    """Items for L-01-01 v1, one of each type, each resting on lesson claims."""
    return {
        "schema_version": 1, "lesson_id": "L-01-01", "lesson_version": 1, "language": "en", "synthetic": True,
        "title": "What a statement of purpose is for: check your understanding",
        "instructions": "SYNTHETIC. Answer every question. The answer key is a separate file.",
        "items": [
            {"id": "Q1", "type": "mcq", "objective": "LO-01-01-1", "difficulty": "easy", "points": 1,
             "stem": "Which three questions does a statement of purpose answer?",
             "options": [{"id": "a", "text": "What, where and when"},
                         {"id": "b", "text": "Why you, why this program and why now"},
                         {"id": "c", "text": "Your grades, your scores and your awards"},
                         {"id": "d", "text": "Who pays, how much and for how long"}],
             "answer": ["b"], "claims": ["c1", "c2"],
             "explanation": "Your grades show how you did. These questions help a reader see how your plans fit the program."},
            {"id": "Q2", "type": "true_false", "objective": "LO-01-01-1", "difficulty": "easy", "points": 1,
             "stem": "Committees read a statement of purpose mainly to check grades.", "answer": False,
             "claims": ["c2"],
             "explanation": "Committees read it to judge fit between your goals and the program's strengths."},
            {"id": "Q3", "type": "short_answer", "objective": "LO-01-01-2", "difficulty": "medium", "points": 2,
             "stem": "Name the four parts of the structure from this lesson, in order.",
             "model_answer": "Opening, fit, evidence, close.", "claims": ["c6"],
             "rubric": ["names the opening and the close", "names fit and evidence", "puts them in that order"]},
            {"id": "Q4", "type": "scenario", "objective": "LO-01-01-2", "difficulty": "medium", "points": 2,
             "scenario": "A draft opens with a childhood story about loving the subject.",
             "stem": "What would this lesson suggest the writer open with instead?",
             "model_answer": "A specific moment that shaped their research question.", "claims": ["c3"],
             "rubric": ["a specific moment rather than a general story", "linked to the research question"]},
            {"id": "Q5", "type": "reflection", "objective": "LO-01-01-2",
             "stem": "Which of the four parts will be hardest for you to write, and why?",
             "guidance": "Use your answer to decide where to start your draft."},
        ],
    }


DEMO_LOOK, DEMO_VOICE = "demo-look-0000", "demo-voice-0000"


def write_recordings(root: Path) -> None:
    """Two synthetic screen recordings standing in for the user's own: one
    narrated over (no sound needed), one with its own sound (a tone)."""
    import subprocess

    rec = root / "recordings"
    rec.mkdir(parents=True, exist_ok=True)
    for name, secs, freq in (("outline-demo-synthetic.mp4", 6, None), ("tone-demo-synthetic.mp4", 3, 660)):
        cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
               f"testsrc2=s=1280x720:d={secs}:r=30"]
        cmd += (["-f", "lavfi", "-i", f"sine=f={freq}:d={secs}", "-shortest", "-c:a", "aac"] if freq else ["-an"])
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(rec / name)]
        subprocess.run(cmd, check=True)


def storyboard(ws) -> Dict[str, Any]:
    """A storyboard for L-01-01 v1 that uses all seven layouts, with the
    presenter throughout."""
    from . import storyboard as sbm

    titles = sbm.deck_titles(ws, "L-01-01", "en") or []

    def slide(title: str) -> Dict[str, Any]:
        n = next(i for i, t in enumerate(titles, 1) if t.startswith(title))
        return {"kind": "slide", "slide": n}

    fade = {"type": "fade", "seconds": 0.5}
    return {
        "schema_version": 1, "lesson_id": "L-01-01", "lesson_version": 1, "language": "en", "synthetic": True,
        "title": "What a statement of purpose is for", "aspect": "16:9", "composition": "local",
        "presenter": "throughout", "captions": {"burn": True},
        "scenes": [
            {"id": "SC1", "layout": 6, "role": "framing", "narration": "Staring at a blank page?",
             "visual": {"kind": "card", "card": {"eyebrow": "TheGradVault",
                                                 "title": "What a statement of purpose is for"}}},
            {"id": "SC2", "layout": 1, "objectives": ["LO-01-01-1"], "claims": ["c1"],
             "narration": "A statement of purpose answers three questions: why you, why this program, and why now.",
             "visual": {"kind": "avatar"}},
            {"id": "SC3", "layout": 2, "objectives": ["LO-01-01-1"], "claims": ["c2"], "transition": fade,
             "narration": "Committees use it to judge fit: how your goals line up with what the program does well.",
             "visual": slide("What the statement is for"), "avatar": {"position": "right"}},
            {"id": "SC4", "layout": 5, "objectives": ["LO-01-01-2"], "claims": ["c6"], "transition": fade,
             "narration": "Build it in four parts: opening, fit, evidence and close.",
             "visual": {"kind": "diagram", "diagram": "D1"}},
            {"id": "SC5", "layout": 4, "objectives": ["LO-01-01-2"], "claims": ["c3", "c4"],
             "narration": ("Open with a specific moment that shaped your research question, not a childhood story. "
                           "Then name two or three faculty whose work connects to your question, and say how."),
             "visual": slide("A four-part structure"), "avatar": {"position": "bottom-right"}},
            {"id": "SC6", "layout": 3, "objectives": ["LO-01-01-2"], "claims": ["c7"],
             "transition": {"type": "wipeleft", "seconds": 0.5},
             "narration": ("Watch for three mistakes: repeating the CV, praising the university in general terms, "
                           "and passion without evidence."),
             "visual": slide("Common mistakes")},
            {"id": "SC7", "layout": 7, "objectives": ["LO-01-01-2"], "claims": ["c5"],
             "narration": "Close with what you will do in the program and after it.",
             "visual": {"kind": "recording", "recording": {
                 "file": "recordings/outline-demo-synthetic.mp4", "audio": "narration", "fit": "freeze",
                 "description": "Synthetic screen recording standing in for the creator's outline walk-through"}},
             "avatar": {"position": "top-right", "size": 0.22}},
            {"id": "SC8", "layout": 7,
             "visual": {"kind": "recording", "recording": {
                 "file": "recordings/tone-demo-synthetic.mp4", "audio": "own", "start": 0.5, "end": 2.5,
                 "description": "Synthetic recording with its own sound (a test tone)"}}},
            {"id": "SC9", "layout": 6, "hold_seconds": 3, "transition": {"type": "fadeblack", "seconds": 0.6},
             "visual": {"kind": "card", "card": {"title": "Summary", "lines": [
                 "Why you, why this program, why now", "Opening, fit, evidence, close",
                 "Specific moments, named faculty, real results"]}}},
            {"id": "SC10", "layout": 1, "role": "framing", "transition": fade,
             "narration": "Outline your four parts before you write a full draft.", "visual": {"kind": "avatar"}},
        ],
    }
