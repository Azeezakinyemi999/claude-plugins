# Work folder: one per approved paper

A work folder tracks what an approved paper still needs, until it is ready
for the writer. The researcher opens it to see exactly which calculation to
run next, where and how, and what result it must produce. Phase 7 builds it.
It is updated whenever results arrive, and the Phase 8 handoff reads from it.

```
projects/<project>/papers/<paper>/
├── README.md        status page: claim, status, next step, tasks at a glance
├── tasks.md         one card per missing item from the plan
├── evidence.md      the paper's claim-to-evidence table, kept current
├── results/
│   └── README.md    log of results that arrived, each checked against its task
├── inputs/          the writer's inputs (Phase 8 only)
└── runs/            the writer's drafts (written by the writer, not the skill)
```

`<paper>` is a short kebab-case name (for example `oxide-flux-model`), the
same one the handoff uses. Write the files in plain language: the researcher
reads them between calculations, often weeks later.

## README.md

```markdown
# <working title>

- **Plan ID:** U<n> (`planning/publication-plan.md`, section "U<n>")
- **Type and venue:** <type>; <venue> (template: `templates/<venue>/` or "none yet")
- **Status:** working | ready for handoff | handed over <YYYY-MM-DD> (<what the inputs were built from>)
- **Ready when:** every required task in `tasks.md` is done and every claim the
  paper makes is "supported" in `evidence.md`.

## Core claim
<the plan's core claim, scoped exactly as there>

## Next step
<the one task to do next, with its ID, and why it comes first>

## Tasks at a glance
| ID | Task | Required? | Status | Effort | Depends on |
| :--- | :--- | :--- | :--- | :--- | :--- |

## Where things are
- Plan: `planning/publication-plan.md` (U<n>); critique and decisions there.
- Sources: <the source labels and folders this paper's tasks touch>.

## History
| Date | Event |
| :--- | :--- |
```

## tasks.md

One card per missing-work item in the plan (required and strengthening), in
the order they should be done. Split an item that needs separate runs into
separate cards.

```markdown
## T<n>: <imperative title>
- **Status:** to do | in progress | done <YYYY-MM-DD> (result: `results/...`) | dropped (<reason>)
- **Required?** required | strengthens
- **Why:** <one or two sentences, citing the plan or critique>
- **Depends on:** T<m> | none
- **Where:** <source label and folder, for example `S2/alloy_A_calculation/`>
- **Steps:**
  1. <the change to make: file and line, old value → new value>
  2. <the command to run, in a code block, from which folder, in which env>
- **Outputs:** <files and where they land>
- **Done when:** <a check that can be applied to the outputs, with numbers>
- **Effort:** <rough range, and what it assumes>
- **Feeds:** <the claims in evidence.md that this task supports or changes>
```

Rules:
- **Steps come from the code.** Every file, line, setting and command is taken
  from the sources, with `path:line`. If an entry point or command isn't in
  the sources, write "not found in sources", give what is known, and say what
  the researcher has to decide.
- **The skill doesn't run tasks.** Cards are instructions for the researcher.
  Running a step, or editing the researcher's code, needs their yes in that
  run (hard rule 2).
- **"Done when" is checkable.** Use the project's own convergence or quality
  tests where they exist (for example a slope-ratio band or a failures file),
  and state the number that would change the paper's conclusion.
- **Order by dependency, then by what changes the outcome most.** A go/no-go
  test that could cancel the paper comes first.

## evidence.md

The paper's claim-to-evidence table from the plan, with one extra column for
the task that changes each row:

```markdown
| Claim | Evidence (asset, file) | Status | Task that changes it | Note |
| :--- | :--- | :--- | :--- | :--- |
```

Status is `supported`, `partly` or `not yet`, as in the plan. For a
hypothesis-led paper (an idea-stage project, or a review), `refuted` and
`not enough data` are statuses too, and they are results. Only `supported`
rows (and, for hypothesis-led papers, `refuted` and `not enough data`
verdicts with their evidence), or rows reworded to what the evidence shows, go
into the
writer's inputs. When a task's results change a row, update it and cite the
new file.

## results/README.md

```markdown
| Date | Task | What arrived | Source file | Checked |
| :--- | :--- | :--- | :--- | :--- |
```

The researcher copies output files into `results/` or writes a pointer to
where they are. Before a task is marked done:
1. Read the output.
2. Apply its "Done when" check.
3. Copy the key numbers exactly, with their file.
4. Then update `tasks.md`, `evidence.md` and the README status.

## When results arrive (returning to a project)

1. Read the work folder and the new results. Check each against its task.
2. Update the task, the evidence row, the README status and its history.
3. If a result changes the plan (a go/no-go fails, a claim flips), record it in
   the plan's "Decisions" and tell the user before going further.
4. When every required task is done, set the status to "ready for handoff" and
   ask the user whether to start Phase 8.
