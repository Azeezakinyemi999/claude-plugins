# Presentation production

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: an editable, branded PowerPoint deck per approved master lesson, with
speaker notes a presenter can teach from. Same rules as documents: only
approved, current, clean lessons; nothing new is written into the deck.

## The deck

| Slide | From the lesson |
|---|---|
| Title | title, audience, lesson id |
| What you will learn | objectives |
| Key concepts | cards (up to 3) or a table |
| One per section | `slide_points`, else the body lines; the full body goes in the notes |
| Diagram | process, cycle and hierarchy as native shapes joined by arrows; a process moves to a second or third row when one row would make its text small; comparison as a table |
| Examples | cards: two short examples share a slide; a long one has its own and continues on the next ("(1/3)"), with every paragraph kept whole, and a list, or a closing and the name under it, on one slide when they fit there |
| Common mistakes | table: mistake / what to do instead |
| Recommendations | bullets |
| Summary | the summary, and the next lesson in the curriculum |
| Sources | numbered claims with file and line; the notes add the quotes |

More than `slides.max_bullets` points continue on a second slide
("(1/2)", "(2/2)"); nothing is cut. Titles are real title placeholders,
so outline view and screen readers see them. Every object is editable.

With a logo in the settings ([The logo](documents.md#the-logo)), every
slide has it pale in the lower right, behind the content. It sits on the
slide master, so nobody moves it by accident, and slides added later in
PowerPoint have it too. In a video the slides are drawn without it,
because the video has its own small logo.

## Steps

1. **Slide points.** Short on-slide wording is part of the lesson, not the
   deck: while drafting, give each section `slide_points` (up to 6, each
   within `slides.max_words_per_bullet` words), restating that section and
   nothing more. They are approved with the lesson. A lesson approved
   without them still builds, using its body lines, with a warning.
2. Build: `gv.py slides build L-xx-yy [--formats pptx,pdf] [--preview]`.
   PDF export needs LibreOffice.
3. Read the result:
   - `QA FAIL: … does not fit` means a text box, table or diagram node
     would overflow even at the smallest allowed size, and `a word is
     wider than its box` (or `its column`) means a word would be split in
     two. Shorten the
     `slide_points` (or split the section) in a new lesson version; never
     shrink text below the limits or cut it. The estimate counts a
     Chinese, Japanese or Korean character as twice an average Latin
     letter, and measures a table as a whole, each row at least its set
     height.
   - The slide text is checked without the speaker notes, so words that
     survive only in the notes cannot hide a slide that lost them; the
     notes are checked on their own, slide by slide (`speaker notes did not
     make it into the file whole on slide(s) …`).
   - `WARN: a point has N words`: tighten the slide points in the next
     lesson version, or accept it.
   - `no speaker notes` with `slides.speaker_notes = true` is a failure.
4. **Look at it.** `gv.py preview D-L-xx-yy-slides-<lang>-pptx` writes
   slide images and a contact sheet. Check: titles on one line, nothing
   overlapping the footer, diagrams readable, arrows pointing the right
   way, tables not cramped. LibreOffice's rendering is close to
   PowerPoint's, not identical; the fit check is an estimate, so a slide
   near the limit deserves a look.
5. **Visibility pack, without being asked.** The deck belongs to the
   lesson's documents. When it is the last of them to be built, make their
   one pack ([documents](documents.md#steps), step 5).
6. Hand over and record the user's review:
   `gv.py deliverables review D-L-xx-yy-slides-<lang>-pptx --decision approved|changes-requested --note "<their words>"`.

## Hand-off

Per deck: path, number of slides, QA result and warnings, what you saw in
the preview, and that it has not been opened in PowerPoint itself.
