# Assessment production

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: a student quiz, an answer key and a CSV item bank for each approved
master lesson. Every scored question tests something the lesson actually
teaches. Assessments are versioned and approved the same way lessons are:
they are drafted, checked, then approved in the user's own words.

## Rules

- Write items only from an **approved, current** lesson version. Every
  scored item (all types except reflection) names an `objective` of that
  lesson and at least one of its `claims`. The answer must follow from
  those claims. Nothing comes from outside the lesson. Do not use the
  lesson's unverified claims.
- The student quiz never shows an answer, an explanation or a rubric. The
  build checks this by reading the file back, and a leak is a failure.
- Saved versions (`lessons/<id>/assessments/vN/assessment.json`) are never
  edited. A change becomes a new version, and that version needs a new
  approval.
- When a newer lesson version is approved, the assessment is **outdated**.
  It will not build until the items are revised against the new lesson
  and approved again.

## Item types

Item types are configured in `assessments.kinds`.

| Type | Needs | Shown to students as |
|---|---|---|
| `mcq` | 3–6 unique `options` (ids a–f), `answer` as a list of ids, `explanation` | tick boxes; "Tick one." or "Tick all that apply." |
| `true_false` | `answer` true or false, `explanation` | True / False boxes |
| `short_answer` | `model_answer`, `rubric` (what a good answer includes) | writing lines |
| `scenario` | `scenario` text, `model_answer`, `rubric` | the scenario in a box, then writing lines |
| `reflection` | optional `guidance`; no answer, no claims needed | writing lines; the key says "No single right answer." |

Optional on any item: `difficulty` (easy, medium or hard) and `points`.
Avoid "all of the above" and "none of the above" options (they trigger a
warning). The validator also warns when an objective has fewer scored items
than `assessments.items_per_objective`.

## Steps

1. `gv.py assess new L-xx-yy` writes
   `lessons/L-xx-yy/assessments/draft.json`, tied to the lesson's approved
   version, with `synthetic` copied from the lesson.
2. Write the items. For each objective, test the claims a student must
   understand to meet it. Mix recall (mcq, true/false) with application
   (scenario). Use the lesson's own examples and common mistakes as the
   source for scenarios and wrong options.
3. Check the draft with `gv.py assess validate <file>`. Fix every ERROR,
   then decide what to do about each WARN. A multiple-choice answer lists
   each correct option once.
4. `gv.py assess save <file> --note "<what changed>"` records version N as
   a draft. If nothing changed, it reports "unchanged".
5. **Review with the user.** Show the items next to their answers and the
   claims each one rests on. Ask the user to approve them or request
   changes. Only the user's own words count:
   `gv.py assess approve L-xx-yy --version N --note "<their words>"`.
   For changes, run `assess request-changes` with their words.
6. Build with `gv.py assess build L-xx-yy [--kinds quiz,answer-key,item-bank] [--formats docx,pdf,csv] [--preview]`.
   Files are written to `deliverables/<id>/<lang>/<id>-<kind>-v<lesson>-a<assessment>.<ext>`.
7. Look at the preview with `gv.py preview <file>`. Check that each
   question and its answer space stay on one page, that the boxes line up,
   and that the answer key reads in order.
8. **Visibility pack, without being asked.** The quiz belongs to the
   lesson's documents ([documents](documents.md#steps), step 5). The answer
   key and the item bank are for teachers: they are never in a pack.
9. Record the user's review of each file:
   `gv.py deliverables review <id> --decision approved|changes-requested --note "<their words>"`.

## The item bank

The item bank is a UTF-8 CSV with a byte-order mark, so spreadsheet apps
show accented characters correctly. It has one row per item, with these
columns:

- id, type, objective, difficulty, points
- scenario, stem, option_a–option_f
- answer, model_answer, rubric (joined with " | ")
- explanation, claims, sources

A cell that starts with `=`, `+`, `-` or `@` (or a tab or carriage
return) is written with a leading apostrophe, so a spreadsheet shows it as
text instead of running it as a formula; the check fails a file with any
cell that would run.

Synthetic test material adds a `synthetic` column holding the marker on
every row. A CSV cannot carry a header, so this column is how a synthetic
item bank stays visibly synthetic once it is imported somewhere else.

## Hand-off

Report:

- the assessment version and the lesson version it was written from;
- the number of items per type and per objective, and any coverage
  warnings;
- the paths, QA results and anything seen in the preview;
- whether the user has approved the assessment and reviewed each file.
