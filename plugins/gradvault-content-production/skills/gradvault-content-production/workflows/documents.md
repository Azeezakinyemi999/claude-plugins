# Document production

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: branded, editable Word files and matching PDFs built from approved
master lessons. Nothing in a document is written here: every word of
content comes from the approved lesson. Headings and prompts (such as
"Common mistakes" or "In your own words") come from the label set
(`assets/labels.en.json`, or a reviewed `glossary/labels.<lang>.json`).

| Kind | Per | Built from | Not built when |
|---|---|---|---|
| guide | lesson | everything, with a numbered Sources list | never skipped |
| checklist | lesson | recommendations, fixes, mistakes, objectives | no recommendations or mistakes |
| worksheet | lesson | objectives, key concepts, the first process diagram, mistakes | never skipped |
| faq | lesson | the lesson's FAQ | no FAQ entries |
| reference | lesson | key concepts, diagrams, recommendations, mistakes | none of those |
| template | lesson | the first process diagram's parts, else the section headings | neither exists |
| handbook | module | every approved lesson in the module, one Sources list | no approved lesson |

## Before building

- The phase allows it: readiness or production (development: synthetic
  lessons only). Real lessons also need an approved curriculum.
- The lesson has an approved version that is still current, still checks
  out, and has no open contradiction, outdated or rights issue. The
  command refuses otherwise and says why; fix the lesson, never the
  document.

## The logo

With a logo in the settings, every page of every Word and PDF file has it
pale, behind the text. To set it, put its PNG (with a clear background, at
least 600 pixels wide) in the workspace's `assets/` folder and name it in
`gradvault.toml`:

```toml
[brand]
logo = "assets/Example Forum logo.png"
logo_text = "Example Forum logo"   # what a screen reader says
```

`gv.py logo check` shows which logo is set and where it goes.

- **Files a student sends on get no logo.** `watermark.not_on` names those
  kinds (by default `template`). A student fills in a template and sends it
  to a school under their own name, so nobody else's logo belongs on it.
- The logo is never stretched, turned or recoloured. `watermark.strength`
  (0.04 to 0.3) makes it stronger or paler. Look at a full page of text
  before changing it: the text must stay easy to read.
- A new logo, or another `[watermark]` setting, makes every file that
  carries it outdated. `gv.py update` rebuilds them.
- In Word it can still be deleted by hand, in the header. It shows who
  made the file. It doesn't protect the file.
- Spreadsheets (the item bank) have no pages to put it behind, and stay
  without it.

## Steps

1. Dry run: `gv.py docs build L-xx-yy --dry-run`. It lists what would be
   built (`would-build`), skipped as unchanged, refused or not applicable.
2. Build: `gv.py docs build L-xx-yy [--kinds guide,checklist] [--formats docx,pdf]`.
   For a module handbook: `gv.py docs build --module M-xx`.
   Files go to `deliverables/<L or M id>/<lang>/<id>-<kind>-v<version>.<ext>`.
3. Read the result line by line:
   - `built … QA pass`: the text read back out of the file has the title,
     the build stamp, the SYNTHETIC marker if and only if the lesson is
     synthetic, and every heading, paragraph (with its bold lead, such as
     an FAQ question), list item, table cell, callout, image caption and
     source label and verbatim quote of the model, each one whole (letters
     and digits compared, so line breaks and spacing do not matter); no
     unverified claim or placeholder; and, in a PDF, every font embedded.
     A PDF is read by pypdf and, when installed, poppler's `pdftotext`,
     which reads shaped scripts such as Devanagari that pypdf garbles.
   - `QA FAIL`: do not hand the file over. Report the problem; fix the
     cause (usually the lesson or a label file) and rebuild with `--force`.
   - `refuse`: the file was edited by hand after it was built. Ask the user
     whether the edit belongs in the master lesson. Only on their say-so,
     rebuild with `--force` (their edited copy is kept beside it as
     `*.edited-<time>.*`).
   - `not-applicable`: the lesson has no content for that kind. Say so;
     never invent content to fill it.
4. **Look at it.** `gv.py docs build … --preview`, or
   `gv.py preview <deliverable id>`, writes page images and a contact sheet
   to `reports/previews/<file>-<lang>-<ext>/sheet.png`. Read the sheet (and single
   pages where needed) and check: nothing cut off or overlapping, headings
   not stranded at a page foot, tables readable, diagram legible, header
   and footer right, the logo pale behind the text and the text easy to
   read over it, writing space usable. The preview is LibreOffice's
   rendering: close to Word's, not identical.
5. **Visibility pack, without being asked.** When the last file of this
   lesson is built (documents, and the deck and the quiz if they were asked
   for too), follow
   [gradvault-social-media-visibility](../../gradvault-social-media-visibility/SKILL.md)
   once for all of them: a page title and description, names people
   understand, a picture and a few posts. The files stay as they are. A
   rebuild with the same words (a new logo, another font) needs no new pack.
6. Hand the files to the user to review. Record their decision, in their
   words: `gv.py deliverables review <id> --decision approved|changes-requested --note "<their words>" --session ${CLAUDE_SESSION_ID}`.
   A review is tied to the file's hash; a rebuild with different inputs
   needs a new review.

Before anything is written, every source file the lesson cites is hashed
again. If one changed on disk since it was ingested, the build refuses:
run `gv.py ingest` on it, then see whether the lesson needs a new version.

## PDF engine

`documents.pdf_engine = "auto"` (default) draws the PDF with reportlab,
embedding the brand font or a metric-compatible substitute (Helvetica ->
Arial, Liberation Sans or DejaVu Sans), when every character is Latin,
Greek or Cyrillic. Anything else (Arabic, Hebrew, Indic, Chinese, Japanese,
Korean...) needs shaping or right-to-left layout, so the PDF is made from
the DOCX by LibreOffice instead. `"libreoffice"` always converts the DOCX,
which keeps the PDF identical to the Word file; `"reportlab"` refuses text
it cannot draw.

Fonts are looked for as `.ttf` and `.otf` files (an `.otf` with PostScript
outlines cannot be embedded by reportlab and is skipped). With no usable
font installed the PDF falls back to built-in Helvetica, which is not
embedded, and the automated check fails it: install the brand font or a
substitute (Arial, Liberation Sans, DejaVu Sans), then rebuild.

## Keeping documents current

`gv.py deliverables stale` lists every deliverable that is outdated (a
lesson was re-approved, a cited source changed, a newly approved lesson
belongs in a handbook, or brand or document settings changed), modified
by hand, or missing, with the reason. Rebuilding writes new files beside
the old ones when the lesson version changed; the record keeps a history.
`gv.py status` summarises the states.

## Hand-off

Per document: path, pages, engine, automated QA result, what you saw in
the preview, where the lesson's visibility texts are, and anything the user
should look at (for example a long
table split across pages). Say what was not checked: wording quality and
teaching value are for the user; Word's own rendering was not seen.
