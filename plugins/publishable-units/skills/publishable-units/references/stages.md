# Project stages and routing

A project's stage decides which workflow plans its papers. Phase 1 decides the
stage, records it, and routes the project. Phases 0–1 are the same for every
stage; what follows depends on the stage.

## The five stages

| Stage | What exists | Typical sources |
| :--- | :--- | :--- |
| **idea** | A question or hypothesis, perhaps notes or a reading list. No data, runs or calculations of the user's own. | notes, a chat or brainstorm document, a reading list |
| **proposal** | Written aims and planned methods. No results for the aims yet. | a proposal deck or document, a grant, a thesis plan, a literature review chapter |
| **pilot** | A few runs, measurements or calculations that test feasibility. The main question is not answered yet. | scripts, a handful of result files, preliminary plots |
| **partial** | Substantial finished results for some claims, with other claims still missing. | code, results folders, a report or draft |
| **complete** | Results the user considers final for at least one paper; mainly writing remains. | final results, figures, a draft |

## Deciding the stage
1. If `sources.md` has a filled "Stage" section, start from it.
2. Check it against what Phase 1 finds. A project said to be "complete" whose
   results folder holds planned runs, or an "idea" with result files, means
   asking the user, in one question.
3. If there is no stage, ask the user one question with the five stages and
   one line each from the table above.
4. **Mixed projects.** Different strands can be at different stages; for
   example, a modelling strand with partial results and a new idea strand.
   Give each strand its own stage, and route each strand separately.
5. Record the stage in `planning/intake.md` under `## Stage`: the stage (per
   strand if mixed), the reason (what was found), the date, and whether the
   user confirmed it.

## Routing

| Stage | Workflow after Phase 1 |
| :--- | :--- |
| **complete** | Phases 2–6 as written. In Phase 7, a paper with no required missing work gets a short work folder: a README with status "ready for handoff", plus `evidence.md`. It then goes straight to Phase 8. Papers with missing work get the full work folder. |
| **partial** | Phases 2–8 as written. |
| **pilot** | Phases 2–8 as written, with two emphases. In Phase 4, mark claims that the pilot data only suggest as "partly", and make the scale-up or go/no-go test the first required item. In Phase 7, that test is the first task card. |
| **proposal** | Follow `references/stage-proposal.md`. |
| **idea** | Follow `references/stage-idea.md`. |

**Reviews at any stage.** A candidate paper whose evidence is the published
literature (a review or critical review, an evidence map, a re-analysis of
published data) follows `references/review-workflow.md` for its search,
screening, extraction and synthesis. It can come from any stage.

**If a stage workflow file is missing** (`stage-idea.md`,
`stage-proposal.md`): tell the user that this stage isn't supported yet.
Record the stage in `intake.md` and stop after Phase 1. Don't improvise a
workflow. Until `review-workflow.md` exists, the stage workflows define a
minimum protocol for review papers (see I8 in `stage-idea.md`). Use that, and
nothing beyond it.

## When a project changes stage
Projects move between stages: an idea gets pilot data, a pilot becomes partial
results.
1. On a later run, repeat Phase 1, and add the new stage to `## Stage` in
   `intake.md` with the date; don't overwrite the old stage.
2. Keep the existing plan. Update it in place, and record the change in the
   plan's "Decisions".
3. Move a paper to the new stage's workflow only for the steps still ahead
   of it. Its work folder stays.
