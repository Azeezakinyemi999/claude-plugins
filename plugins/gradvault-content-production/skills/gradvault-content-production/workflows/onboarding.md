# Curriculum onboarding

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: turn the curriculum document (for example `TheGradVault_V2.docx`) into
a validated, versioned `curriculum.json` with a roadmap, a coverage picture
and a gathering checklist. **Onboarding never starts production**: no
lesson, document, deck or video is made here.

Phase: run it in `onboarding` (or `development` with synthetic material).
If the workspace is still in `development` and the user gives a real
curriculum, ask whether to move to onboarding:
`gv.py phase set onboarding --note "<their words>"`.

## Steps

1. **Register the document.** Put it under `sources/` (or use `--copy`):
   `gv.py ingest sources/<file>`. The original is only read.
2. **Outline it.** `gv.py curriculum outline <S-id>` prints its headings,
   each with a line reference. Read the full text in parts with
   `gv.py sources text <S-id> --lines A-B`.
3. **Draft `curriculum/draft-curriculum.json`** following
   `schemas/curriculum.schema.json`:
   - categories (`C-01`), topics (`T-01-01`) and subtopics (`T-01-01-a`),
     with `source_refs` to the lines they come from;
   - modules (`M-01`) and lessons (`L-01-01`), each with objectives
     (`LO-01-01-1`, starting with a measurable verb: explain, list, compare,
     outline, choose, write, evaluate), topics, prerequisites, resource
     needs (guide, handbook, checklist, worksheet, faq, reference, template,
     slides, video, quiz), priority 1–5 and minutes;
   - programme objectives (`PO-1`), assumptions, and **open questions** for
     everything the document leaves unclear. Do not fill gaps by guessing:
     an open question is better than an invented lesson.
4. **Check it.** `gv.py curriculum validate curriculum/draft-curriculum.json`.
   Fix every ERROR (duplicate ids, unknown topics, prerequisite cycles).
   Read each WARN; fix vague objectives, keep warnings you can justify.
5. **Import it.** `gv.py curriculum import curriculum/draft-curriculum.json
   --note "<what this version is>"`. It is stored as version N (draft) with
   `curriculum.md` and `roadmap.md`. Re-importing an identical file does
   nothing; a changed file becomes version N+1 and lists the lessons that
   changed (their master lessons become outdated).
6. **First coverage picture.** Map any other registered sources
   (see [analysis](analysis.md)). Even with only the curriculum, run `gv.py coverage --write`,
   `gv.py gaps --write` (this also writes
   `curriculum/gathering-checklist.md`) and `gv.py plan --write`.
7. **Review with the user.** Show: the category and topic tree (counts),
   the lessons in roadmap order, the open questions, the coverage summary
   and the gathering checklist. Ask them to correct the structure and
   answer the questions. Apply their changes and re-import.
8. **Approval.** Only when the user approves the curriculum in words:
   `gv.py curriculum approve --note "<their words>" --session ${CLAUDE_SESSION_ID}`.

## Hand-off

Paths: `curriculum/curriculum.md`, `curriculum/roadmap.md`,
`curriculum/gathering-checklist.md`, `reports/coverage.md`,
`reports/gaps.md`, `reports/production-plan.md`. Say that the roadmap is
preliminary, list the open questions, and say that nothing was produced.
