# Operations: modules, batches, updates and recovery

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: produce many files at once, keep them in step with their sources,
and pick up safely after an interruption. These commands only run the
builders from the other workflows. They write no content, approve nothing,
and never request a render.

All of them have `--dry-run` (where they write anything) and `--json`.
Each refusal names what is missing; report it as it is written.

## Module

Every free deliverable for one module, lesson by lesson in curriculum
order, plus the module handbook.

1. `gv.py module M-01 --dry-run` shows what each lesson would get.
2. `gv.py module M-01 [--parts docs,slides,assess] [--lang fr]`.
3. Read the result per lesson:
   - `ok`: every part built (or already current).
   - `partial`: some parts wait for something, such as an approved
     assessment. The `needs` list says what.
   - `waiting`: the lesson has no approved, current version yet, so nothing
     was built for it.
   - `failed`: a file failed its automated check. Report it; do not hand it
     over.
4. Video is **reported, never requested**: each lesson says whether a
   storyboard is approved and whether a render is registered. A render
   goes through [video](video.md), with its own quote and the user's yes.
5. With `--lang`, each lesson needs its approved translations
   ([translation](translation.md)). Drafts awaiting fluent review are listed
   under `needs`.
6. **Visibility packs, without being asked:** one for each lesson that is
   `ok`, with
   [gradvault-social-media-visibility](../../gradvault-social-media-visibility/SKILL.md).
   For a `partial` lesson, wait for the missing parts, unless the user
   takes it as it is.

## Batch

Many lessons in one run, possibly across modules.

1. Choose the lessons: `--lessons L-01-01,L-02-03`, or `--ready` for every
   lesson with an approved version (in curriculum order). A batch with
   neither is refused.
2. `gv.py batch --ready --dry-run`, then `gv.py batch --ready [--max 5]`.
3. A failure in one lesson is recorded and the batch carries on.
   **Resume** by running the same command again: files that are already
   current are skipped as unchanged, so nothing is rebuilt twice.
   `--max N` stops after N lessons and lists the rest as `not_reached`.
4. Visibility packs as for a module. With many lessons, read-only
   sub-agents may draft the texts of a pack each; you write, check and build
   them.
5. Report counts per status, every `needs` line, and every failure.

## Update

Bring files back in step after a change: a source file changed, the user
approved a new lesson version, a glossary term was approved, the brand
settings changed, or a file went missing.

1. **Find changes.**
   - `gv.py sources check` re-hashes every registered source and lists the
     changed and missing ones. Changed files go back through
     [ingestion](ingestion.md) (`gv.py ingest <path>`), which records a new
     source version. Originals are only read.
   - `gv.py stale [L-01-01 …]` lists everything that is out of date, with
     its reasons, in build order. Each row says what to do next.
2. **Rows that need a person** (`auto: no`). Never resolve them yourself.
   - A lesson whose sources changed: revise it and get the user's approval
     ([lessons](lessons.md)).
   - An assessment or storyboard made from an older lesson version: revise
     it, then the user's approval.
   - A translation made from an older English version, or using a glossary
     term approved since: translate the changed parts again, then a fluent
     reviewer's approval ([translation](translation.md)).
   - A file **edited by hand** after it was built (`modified`): ask the user
     whether to move the change into the master lesson (the right fix) or
     to rebuild with `--force`. A forced rebuild keeps the edited copy
     beside the new file.
   - A file whose rebuild is refused (for example a deck whose lesson is no
     longer approved): the row quotes the refusal.
3. **Rows that need no decision** (`auto: yes`): files whose inputs are all
   approved and current.
   - `gv.py update --dry-run` lists what would be rebuilt.
   - `gv.py update [--only slides,fr,D-…] [--max N]` rebuilds them in order:
     documents, decks and assessments first, then the videos that show
     them, then captions and subtitled copies made from those videos. A row
     marked `(after D-…)` waits only for a file earlier in the same run.
   - A video final is **recomposed locally** from the existing render. If
     the render itself is outdated (the storyboard or narration changed),
     update cannot help: that needs a new render request, a quote and the
     user's yes.
4. Read the result: `rebuilt` (with each file's QA), `waiting` (what each
   needs), `failed` (QA failed: report, do not hand over), and
   `other_outdated` (the rows from step 2, still waiting for a person).
5. A rebuilt file loses its sign-off. The user's earlier review shows as
   `outdated` in [qa](qa.md) until they look again.
6. `gv.py visibility due` says which packs are out of date: those whose item
   says something else now, and videos that were made again. Correct the pack
   and build it, without being asked.

### Selective regeneration

`--only` takes a comma list of deliverable ids, kinds (`guide`,
`checklist`, `slides`, `quiz`, `video`, `captions` …), families
(`documents`, `slides`, `assessments`, `video`, `captions`), formats
(`docx`, `pdf`, `pptx` …) and language codes. Terms of one sort are
alternatives; different sorts must all match. Lesson ids as arguments
narrow it further. Examples:

- `gv.py update L-01-02 --only slides,fr`: the French deck of one lesson.
- `gv.py update --only guide,checklist,pdf`: the PDF guides and checklists.

Check the dry run first.

## Recovery

After a crash, a closed laptop or a killed command:

1. `gv.py recover` changes nothing. It reports:
   - manifest consistency problems;
   - leftover temporary files (`.name.tmp`) from an interrupted write;
   - render jobs that are not finished, each with the one safe next step;
   - deliverables missing or edited after they were built;
   - lesson and translation versions missing or edited after they were
     saved;
   - approvals still open.
2. Render jobs, by status:

   | Status | Next step |
   |---|---|
   | `submitting` or `unknown` | The call may have reached HeyGen. Reconcile with `lookup_videos` (title = the job key) **before anything else**. Found: record its id and poll. Not found after a second look a minute later: tell the user; a new submission needs a new yes. |
   | `submitted` or `processing` | Poll `get_video` with the recorded id. Polling never submits anything. |
   | `completed` | Download the video and captions now (the signed links expire), then mark it downloaded. |
   | `failed` | A new render needs a new yes. |
   | `approved` (in an earlier session) | A render needs a fresh yes in this session. |

   **A status check or retry never submits another render.** The guard
   hook refuses a second `create_video_from_avatar` for a job that was
   already submitted or whose outcome is unknown.
3. `gv.py recover --clean-temp` removes temporary files older than ten
   minutes (never newer ones: a command may still be writing them).
4. **A damaged manifest** (`.gradvault/manifest.json` cannot be read):
   every command stops with a message, and the guard hook refuses paid
   calls. The tools write the manifest in one step, so damage means a hand
   edit or a disk problem. The state before the last change is in
   `.gradvault/manifest.prev.json`. Show the user both files; restore only
   on their yes, then run `gv.py recover` and `gv.py qa run`.
5. `gv.py status` shows counts for lessons, deliverables, translations,
   render jobs and the last QA run.

## Hand-off

Per lesson or file: what was built, what is waiting and for whom, what
failed, and which visibility packs were made. List the decisions the user must make (step 2 of Update), and any
render job that needs reconciling. Say plainly that nothing was rendered,
published or approved by these commands.
