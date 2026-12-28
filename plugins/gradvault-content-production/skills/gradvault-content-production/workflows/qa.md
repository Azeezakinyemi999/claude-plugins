# Quality-control audit

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: one report that says, for a lesson, a module or the whole workspace,
what the scripts checked and what only a person can judge. The two lists
stay apart. **A script never marks a human check done**, and passing every
automated check says nothing about accuracy, tone or how a file looks.

## What is checked automatically

`gv.py qa run` re-runs every check the tools can make, without changing
anything:

| Area | Checks |
|---|---|
| Workspace | the manifest's consistency rules; the curriculum checks; the glossary file |
| Lessons | an approved version exists; the lesson checks (sourced claims, no placeholder, structure); still current against its sources; unverified claims counted |
| Assessments and storyboards | their checks, and whether they still match the approved lesson |
| Translations | each language's text checks; still current against the English version and the glossary |
| Render jobs | the ledger: one render per job, no video id on two jobs, every downloaded job has a file, no frozen script changed |
| Every built file | still matches what was built (not missing, not edited); its own checks still pass; it opens: Word and PowerPoint files load, PDFs have pages and embedded fonts (a missing font is a warning), CSVs parse, SRTs have cues, MP4s have video and audio streams and the recorded length |
| Visibility packs (when `visibility.automatic` is on) | a finished item without a pack, or with one that is out of date, is a warning; the texts of a finished pack still keep the rules (length, times, private details) |

Each row is `pass`, `warn` or `fail`. The command exits 1 if anything
fails.

## What only a person can judge

The report's second half is a checklist. Each item has an id, a question,
a state (`pending`, `done`, `failed` or `outdated`) and the command that
records the answer:

| Area | Recorded by |
|---|---|
| Accuracy, sourcing, stance and voice of each lesson | the user's lesson approval ([lessons](lessons.md)) |
| Time-sensitive facts (deadlines, fees, rules) still true | `gv.py qa record time-sensitive:L-…:vN --decision pass\|fail --note "<their words>"` |
| Open contradictions and questions | `gv.py issues resolve` with the user's decision |
| Assessment and storyboard quality | their approvals |
| Translation fluency and cultural fit | the fluent reviewer's approval ([translation](translation.md)) |
| Visual quality and final sign-off, per file | `gv.py deliverables review <id> --decision approved\|changes-requested --note "<their words>"` |
| Brand feel across the files | `gv.py qa record brand:workspace --decision pass\|fail --note "<their words>"` |

A recorded answer is bound to exactly what was reviewed. When the file is
rebuilt, the lesson gets a new version, or the brand settings change, the
item goes back to `outdated` and needs a new look.

## Steps

1. **Run it.** `gv.py qa run L-01-01 [L-01-02 …]`, `gv.py qa run --module M-01`,
   or `gv.py qa run` for everything. Add `--write` to save
   `reports/qa/qa-<scope>-<time>.md` and `.json` and to record the run in
   the manifest (`gv.py status` shows the last one).
2. **Automated failures first.** For each `fail`, follow the workflow that
   made the item (a lesson check: [lessons](lessons.md); a file that
   changed or is missing: [operations](operations.md#update); a render
   job: [operations](operations.md#recovery)). Never edit a built file to
   make a check pass; fix its source and rebuild.
3. **Warnings.** Report them. Common ones: a PDF font not embedded, a
   dated line to confirm, a translation longer than its English layout
   allows. A missing visibility pack is yours to make
   ([gradvault-social-media-visibility](../../gradvault-social-media-visibility/SKILL.md)).
4. **The human checklist.** Show the user the pending and outdated items,
   grouped by area, each with its question and how to look
   (`gv.py preview <id>` makes a contact sheet for a document or deck;
   `video compose` leaves a frame sheet for each video, and the video
   itself must be watched with sound). Record each answer **only in the user's own
   words, from this conversation**: never record a check on their behalf,
   never infer one from silence, and never mark one done because the
   automated checks passed.
5. Re-run `gv.py qa run --write` after fixes, so the saved report matches
   the workspace.

## After sign-off: posting is the user's

The skill never posts anything. When the user says they posted a file
(or took one down), record it in their words:
`gv.py deliverables published <id> --where "<place>" [--url <public page>] --note "<their words>"`
(or `withdrawn`). Only a file with the user's sign-off on its exact hash can
be recorded as posted. If that file is rebuilt later, `gv.py stale` says
the posted copy is outdated; replacing it is again the user's manual step.

## Hand-off

Automated: counts of pass, warn and fail, and every fail and warn with its
next step. Human: counts by state, and the pending items the user still
has to look at. Give the report paths. Say that nothing is ready to use or
post until its sign-off is `done`, and that posting is outside this skill.
