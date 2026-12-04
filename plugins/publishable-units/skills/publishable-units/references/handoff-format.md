# Handoff format: a paper's inputs for the writer

The writer (`paper_writing_cli.py`) reads one folder per paper:

```
projects/<project>/papers/<paper>/inputs/
├── idea_sparse.md
├── experimental_log.md
└── figures/
    ├── info.json
    └── <figure files: .png, .jpg or .pdf>
```

`<paper>` is a short kebab-case name (for example `oxide-flux-model`). The
writer reads these files as they are and turns every line into paper text.
The example input in `projects/tsam-test/inputs/` is a good model of length
and tone.

## idea_sparse.md (about 400–800 words)

Use these four headings, in this order:

```markdown
## Problem Statement
## Core Hypothesis
## Proposed Methodology (High-Level Technical Approach)
## Expected Contribution
```

- **Problem Statement:** the problem and the specific shortcomings of current
  approaches, drawn from the gap in the plan.
- **Core Hypothesis:** the core claim from the plan, scoped exactly as there.
- **Proposed Methodology:** what was actually built or done, concretely:
  components, equations or models, materials and procedures, key design
  choices.
- **Expected Contribution:** a bullet list matching the claims marked
  "supported" in the claim-to-evidence table. Leave out claims marked "partly"
  or "not yet", or reword them to what the evidence does show.

**Name the key prior work explicitly** (first author, title, year) where it
belongs in the text. The writer creates a targeted literature search for every
named paper, method, dataset and instrument, so naming the verified closest
papers from `literature.md` makes sure the paper cites them. Name only papers
that passed verification.

## experimental_log.md (as long as the evidence needs; the example is about 1,400 words)

Use these three headings:

```markdown
## 1. Experimental Setup
## 2. Raw Numeric Data
## 3. Qualitative Observations
```

- **Setup:** materials or datasets, conditions and parameters, instruments or
  simulation settings (solver, mesh, time step, domain), metrics, comparisons
  or baselines, and implementation details. Everything a reader needs to
  reproduce the reported results.
- **Raw Numeric Data:** every reported result as a Markdown table with exact
  numbers copied from the source files, units in the headers, uncertainties
  where they exist, a bold title per table, and a note saying what each column
  means.
- **Qualitative Observations:** patterns, where the method works and fails,
  and anything seen beyond the numbers, all from completed work.

## figures/

- Copy existing figure files from the sources. Never move or edit the
  originals.
- `info.json` is a JSON list with one entry per figure:
  `[{"name": "flux_vs_temperature.png", "caption": "…"}]`. `name` must match the
  file name exactly.
- Write each caption as it should appear in the paper: what is plotted, the
  conditions, the units, and the main takeaway.
- With no usable figures, write `[]` and tell the user to run the writer with
  `--use_plotting true`, which draws charts from the numbers in the log.

## Never put in the inputs

- Placeholder or "to do" lines, planned experiments, or future work written as
  done. Missing work stays in the plan and in the paper's work folder
  (`tasks.md`).
- File paths, asset IDs (`A3`) or literature IDs (`L5`): the writer would put
  them in the paper.
- Numbers that aren't in the sources, or rounded differently from them.
- Claims the critique or the user rejected.

Then run `check_handoff.py` on the folder and fix every ERROR.
