---
name: publishable-units
description: "Decides how many papers a research project can honestly support before writing starts, at any stage: idea, proposal, pilot, partial or complete results. Reads the project's code, results and notes, infers the field and venues, maps the closest published work with verified citations, and writes a publication plan: candidate papers with gap, core claim, claim-to-evidence table, missing work, venue, main rejection risk, overlap and a paper-count verdict, checked by a critic. For approved papers it builds work folders of task cards (what to run, where, how, what it must produce) kept current as results arrive; in a PaperOrchestra repo it then writes ready papers' inputs for the writer. Never runs or edits the user's code and results without a yes. Use when the user asks how many papers their work supports, what is publishable, whether results are enough for a paper, what experiments a paper still needs, to plan publications, to update a paper's work folder with new results, or types /publishable-units."
---

# Publishable units

Turns a research project (code, results, notes, or only an idea or a proposal)
into a **publication plan**. It first decides the project's **stage** (idea,
proposal, pilot, partial or complete) and follows the workflow for that stage.
The plan sets out the papers the evidence supports, what each would claim and contain, what is still
missing, and an honest verdict on how many papers there really are. After the
user approves papers, it builds a **work folder** per paper. The folder lists
every missing calculation as a task card (where, how, what it must produce, how
to tell it's done) and is updated as results arrive. In a PaperOrchestra repo,
when a paper is ready, it writes that paper's input files for the writer
(`paper_writing_cli.py`); elsewhere the work folders are the end result. It
never invents results or citations, never runs the user's code or edits their
files without a yes, and never starts the paid writing pipeline itself.

## Hard rules

1. **Writes only these paths** (relative to the git root):
   `projects/<project>/sources.md` (only to create it from the template when
   missing), `projects/<project>/planning/**`, the work-folder files of each
   approved paper (`projects/<project>/papers/<paper>/README.md`, `tasks.md`,
   `evidence.md` and `results/**`), `projects/<project>/papers/<paper>/inputs/**`
   (only in Phase 8), and the profile `.claude/publishable-units-profile.md`.
   The user's code, results and notes are read-only. Never write in
   `papers/<paper>/runs/`, which belongs to the writer.
2. **Needs the user's yes in this run:** running any of the user's code or
   scripts, including a task card's steps; replacing files from an earlier
   planning run (move them to `planning/previous-<YYYY-MM-DD>/` instead of
   deleting); writing a paper's inputs (Phase 8, per paper); overwriting an
   existing `papers/<paper>/inputs/`. Never start `paper_writing_cli.py`: it
   makes paid API calls, so give the user the command instead.
3. **Every result is traced.** Each number or finding in the plan cites the file
   it came from (`path`, plus line, sheet, column or cell where it helps), copied
   exactly. If something isn't in the sources, write "not found in sources";
   never fill gaps from memory.
4. **Every cited paper is verified** in Semantic Scholar, OpenAlex or by its
   DOI, and the record must match the citation (title, first author, year); a
   DOI that resolves to another title doesn't count. Label each paper with what
   was actually read: title only, abstract, or full text. Don't claim a paper
   says more than what was read. Unverified papers go in a "do not cite" list.
5. **Paper inputs hold completed evidence only.** Missing experiments stay in
   the plan. The writer turns anything it is given into paper text, so
   placeholder lines, planned work, file paths or internal IDs in the inputs
   become errors in the paper.
6. **Only short topic or title phrases go to search services.** Never send
   code, data, or unpublished text to an outside service.
7. **Sub-agents are read-only** and return text; only the lead writes files.
8. **Honest count.** Prefer fewer, stronger papers. Say so plainly when the
   evidence supports one paper, not several, and flag thin splits.

## Files

Everything the skill needs is in the folder this SKILL.md is in (`<skill>`):

- [references/stages.md](references/stages.md) — the five project stages, how
  to decide a project's stage, and which workflow each stage follows. Read in
  Phase 1.
- [references/plan-format.md](references/plan-format.md) — exact structure of
  `inventory.md`, `literature.md` and `publication-plan.md`. Read before Phase 2.
- [references/critique.md](references/critique.md) — the brief for the
  independent critic in Phase 5.
- [references/work-folder-format.md](references/work-folder-format.md) — the
  work folder of an approved paper: status page, task cards, evidence table,
  results log, and how to update them. Read before Phase 7, and whenever the
  user returns with results.
- [references/handoff-format.md](references/handoff-format.md) — what the writer
  expects in a paper's inputs. Read before Phase 8.
- [assets/sources_template.md](assets/sources_template.md) — the intake form
  copied to `projects/<project>/sources.md`.
- [scripts/verify_refs.py](scripts/verify_refs.py) — checks paper titles and
  records which service confirmed each one. In a PaperOrchestra repo it uses
  the repo's own lookup (Semantic Scholar, then OpenAlex); elsewhere it asks
  OpenAlex directly with the standard library. `-h` for options.
- [scripts/check_handoff.py](scripts/check_handoff.py) — checks a paper's inputs
  folder against the writer's format; read-only; `-h` for options.

In the project:

- reads: `projects/<project>/sources.md` and every location it lists;
  `templates/` (which venue folders exist), and `projects/README.md`, where
  they exist.
- writes: see hard rule 1.
- profile: `.claude/publishable-units-profile.md` (whether the repo has the
  PaperOrchestra writer, the Python command, and folder names).

## Workflow

### Phase 0 — Prepare

1. `ROOT=$(git rev-parse --show-toplevel)`. Work from `ROOT`.
2. Read the profile. If it's missing, build it and show it to the user once:
   - **Writer:** whether `ROOT` is a PaperOrchestra repo (`paper_writing_cli.py`
     and `utils/scholar_utils.py` exist). Without the writer there is no
     Phase 8: the skill stops after Phase 7, and the work folders are the
     result.
   - **Python (`PY`):** in a PaperOrchestra repo, a Python that can run
     `import requests, thefuzz, dotenv` from `ROOT` (try the repo's conda env
     with `conda run -n <env> python`, then `python3`). Elsewhere, `python3`:
     the scripts then need only the standard library.
   - **Folders:** where project folders live (`projects/` in PaperOrchestra;
     elsewhere ask, suggesting `projects/`), and the venue templates folder, if
     any (`templates/` in PaperOrchestra). Paths below say `projects/` and
     `templates/` for these.
3. Take the project name from the request (`/publishable-units <project>`). If
   none was given, list `projects/` and ask.
4. If `projects/<project>/sources.md` is missing, copy
   `<skill>/assets/sources_template.md` there, ask the user to fill it in, and
   stop. If `planning/` already has files, ask: update them, or start fresh
   (move the old ones to `planning/previous-<date>/`).

### Phase 1 — Intake

1. Read `sources.md`. For each listed location, check it exists and can be read
   (`ls`). On macOS, "Operation not permitted" means the app lacks folder
   access: tell the user rather than skipping it silently.
2. Size each location (`find <path> -type f | wc -l`, `du -sh`) and note the
   main file types. Ask, in one round, only for what blocks the work, such as a
   missing results folder or which runs are final.
3. Decide the project's stage (idea, proposal, pilot, partial or complete),
   following [references/stages.md](references/stages.md). Use the "Stage"
   section of `sources.md` if it is filled; otherwise ask the user in the same
   round as step 2. Record the stage in `planning/intake.md`, then follow the
   route stages.md gives for it. Pilot, partial and complete projects continue
   with Phase 2 below. Idea and proposal projects, and review papers, follow
   their own workflow files, which reuse the phases below where they say so.

### Phase 2 — Inventory

1. Read [references/plan-format.md](references/plan-format.md).
2. For small sources, read them directly. For large ones, launch read-only
   Explore agents in one message, one per location, each asked to return
   assets with file pointers and status (done / partial / planned) and key
   numbers copied exactly.
3. Write `planning/inventory.md`, including the **field and venue guess**:
   the field and subfield, the evidence for that guess, and 3–6 candidate venues
   with type and fit. Check `templates/` for a matching venue folder and say
   which candidates have none yet.
4. Show the user a short summary (assets, field, venues, open questions) and
   ask them to correct it before you continue. This is the first checkpoint.

### Phase 3 — Literature map

1. For each contribution in the inventory, search for the closest work. Use the
   OpenAlex tools (search, get work, resolve references) and Consensus search
   if this session has them, otherwise web search. Send only short topic or
   title phrases (hard rule 6).
2. Verify every candidate paper. Put titles one per line (optionally
   `title | year`) in a file under `planning/`, then run:
   `PY <skill>/scripts/verify_refs.py --root "$ROOT" --in planning/<file> --out planning/verified_refs.json`
   (or confirm it with an OpenAlex record or DOI). Only `"verdict": "match"`
   counts as verified; its `verified_by` field (Semantic Scholar or OpenAlex)
   goes in the "Verified by" column. "not checked" means the service refused
   the lookup, not that the paper is missing: try again later or confirm it
   another way. A "similar title" result may be a different paper, so
   confirm it through OpenAlex or the DOI, or list it under "do not cite". Read
   the abstracts the lookup returns before judging how a paper relates to the
   project.
3. Write `planning/literature.md` per plan-format.md, with the "do not cite"
   list.

### Phase 4 — Publication plan

Group the inventory into candidate papers and write
`planning/publication-plan.md` per plan-format.md. Each candidate needs a
claim-to-evidence table that cites asset IDs and files, and literature IDs for
the gap. Weigh the split: two papers need two distinct research questions, and
each must stand on its own evidence. End with the paper-count decision and its
reasons.

### Phase 5 — Independent critique

Launch one fresh general-purpose agent, read-only, with the brief in
[references/critique.md](references/critique.md) and the paths of the three
planning files. Don't send it your reasoning: it should judge the files alone.
Add its findings to the plan under "Critique", revise the plan where it is
right, and record each change and each point you rejected, with the reason.

### Phase 6 — The user decides

Present the verdict, the ranked candidates with readiness, and the most
important missing work. The user approves, merges, re-scopes or drops
candidates. Record the decisions in the plan's "Decisions" section. Stop here
until the user approves at least one paper by name.

### Phase 7 — Work folders (approved papers)

1. Read [references/work-folder-format.md](references/work-folder-format.md).
2. For each approved or conditionally approved paper, build
   `projects/<project>/papers/<paper>/`: `README.md`, `tasks.md`, `evidence.md`
   and `results/README.md`. Make one task card per missing-work item in the
   plan, including the critique's changes and the user's decisions.
3. Get the steps from the code, not from memory. For large sources, launch
   read-only agents in one message, one per source location, each asked for
   the exact files, lines, settings, commands, outputs and checks behind that
   paper's items. Write "not found in sources" where they find nothing.
4. Order the tasks: a go/no-go test that could cancel the paper first, then by
   dependency, then by what changes the outcome most. Name the next step in
   the README.
5. Show the user each paper's status and next step. A paper goes on to Phase 8
   when every required task is done, or when the user explicitly asks to hand
   it over earlier. In that case, record what is still missing in the plan's
   "Decisions" and in the README.

When the user returns with results, or asks what a paper still needs, follow
"When results arrive" in work-folder-format.md.

### Phase 8 — Handoff (ready papers, PaperOrchestra repos only)

If the profile says the repo has no writer, skip this phase: tell the user
which papers are ready, and that each one's `evidence.md` and `results/` hold
the checked material for writing it.

1. Read [references/handoff-format.md](references/handoff-format.md).
2. For each paper whose work folder says "ready for handoff" (or that the user
   asked to hand over early), write `projects/<project>/papers/<paper>/inputs/`:
   `idea_sparse.md`, `experimental_log.md`, and `figures/` with copied figure
   files and `info.json`. Copy figures, never move them. Build the inputs from
   the `supported` rows of `evidence.md` and the checked results.
3. Run `python3 <skill>/scripts/check_handoff.py projects/<project>/papers/<paper>/inputs`
   and fix every ERROR. Re-check that every number in `experimental_log.md`
   matches its source file.
4. Set the README status to "handed over <date> (<what the inputs were built
   from>)" and add a history line.

## Verify

- The stage is recorded in `planning/intake.md` (per strand if mixed), and the
  workflow followed is the one stages.md gives for it.
- Every asset in `inventory.md` has a file pointer; every number in the plan
  and the inputs matches its source exactly (spot-check at least five).
- Every paper in `literature.md` is verified, or listed under "do not cite".
- Every approved paper has a work folder. Every task card has steps with
  `path:line` pointers (or "not found in sources") and a checkable "Done
  when". Each README's status and next step match its `tasks.md`.
- `check_handoff.py` reports 0 errors for every written inputs folder.
- No file outside hard rule 1's paths was changed (`git status --short`; note
  that `projects/` is git-ignored, so also list what you wrote).

## Hand-off

Tell the user:

- the verdict in one sentence (for example "one paper ready now, a second after
  the validation run"), and where the plan is;
- for each approved paper, where its work folder is, its status and its next
  task;
- for each handed-over paper, where its inputs are and the command to write it:
  `python paper_writing_cli.py --raw_materials_dir projects/<project>/papers/<paper>/inputs --latex_template_dir templates/<venue> --output_dir projects/<project>/papers/<paper>/runs/<date>_<label>`
  (a paid run, so they start it or ask for it). Add `--use_plotting true` if
  the paper has no figures;
- which target venues have no template folder yet, since the writer needs one
  (the `venue-setup` skill builds one, if it is installed);
- anything not done or not verified: abstract-only comparisons, sources that
  couldn't be read, numbers you couldn't trace.
