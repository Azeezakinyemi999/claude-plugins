# Planning file formats

The three files in `projects/<project>/planning/`. Use these headings and
tables exactly, so later runs and the critic can read them. IDs are stable
within a run: assets `A1, A2, …`, literature `L1, L2, …`, candidate papers
`U1, U2, …`.

## inventory.md

```markdown
# Inventory: <project>

Written <YYYY-MM-DD>. Sources from `sources.md`.

## Sources read
| Location | What it is | Coverage |
| :--- | :--- | :--- |
| <path> | <code / results / notes / draft> | read fully / sampled (<what>) / not readable (<why>) |

## Field and venues
- **Field:** <field> → <subfield>
- **Why:** <evidence from the sources: methods, materials, terms, earlier papers>

| Venue | Type | Fit | Why | Writer template |
| :--- | :--- | :--- | :--- | :--- |
| <name> | journal / conference / letters / workshop | high / medium / low | <scope, typical paper, length> | `templates/<folder>` or "none yet" |

## Assets
| ID | Kind | What it is | Where | Status | Key numbers (exact) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| A1 | method / model / code / experiment / simulation / dataset / result / figure | <one line> | `<path>`[:line] | done / partial / planned | <values with units, copied> |

## Open questions for the user
- <only what changes the plan: which runs are final, unclear units, missing data>
```

Kinds: a **method** or **model** is something new you built; **code** is the
implementation; an **experiment** or **simulation** is a run with its settings;
a **result** is a number, table or observation; a **figure** is an existing
plot file. Status `done` means finished and usable as evidence. `partial` means
started, short or unreliable (say why). `planned` means not run.

## literature.md

```markdown
# Literature map: <project>

Written <YYYY-MM-DD>. Tools: <OpenAlex / Consensus / Semantic Scholar / web>.

## <Contribution or topic, linked to asset IDs>
Searches: "<query>", "<query>"

| ID | Paper | Year | Venue | Verified by | Read | What it does | Relation to this project |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| L1 | <First author> et al., "<title>" | 2023 | <venue> | S2 / OpenAlex / DOI | title / abstract / full text / not read (listed in notes) | <one line> | closest work / baseline / background / contradicts / reference case |

**Closest work and the gap:** <2–4 sentences: what has been done, what hasn't,
and how sure we are given what was read>

## Do not cite
| Title as found | Why |
| :--- | :--- |
| <title> | no match in Semantic Scholar or OpenAlex / details didn't match |
```

## publication-plan.md

```markdown
# Publication plan: <project>

Written <YYYY-MM-DD>.

## Verdict
<One or two sentences, for example: "One paper is supported now (U1). U2 becomes
a separate paper only after the independent validation run; without it, fold its
model comparison into U1.">

| Paper | Type | Readiness | Biggest gap |
| :--- | :--- | :--- | :--- |
| U1 | <type> | ready now / ready after <X> / not yet | <one line> |

## U1: <working title>
- **Type:** full journal paper / letter / conference paper / workshop paper / dataset or software paper / review or critical review / thesis chapter
- **Stage:** idea / proposal / pilot / partial / complete (from `planning/intake.md`; see `stages.md`)
- **Venue type:** <type>; examples: <2–3 venues from the inventory> (template: <folder or "none yet">)
- **Research question:** <one sentence>
- **Gap:** <2–4 sentences> Closest work: L3, L7, L9 (<how this differs>)
- **Core claim:** <one or two sentences, scoped to what the evidence shows>

### Claim-to-evidence
| Claim | Evidence | Status | What's uncertain | Smallest test that could change the conclusion |
| :--- | :--- | :--- | :--- | :--- |
| <claim> | A4 (`<path>`), A6 | supported / partly / not yet | <limits: conditions tested, sample size, single run> | <the cheapest experiment or analysis that could overturn it> |

### Contents
- Sections: <the structure usual for this venue type, one line each>
- Key figures and tables: <F1: … (A5, exists) / F2: … (needs A9)>

### Missing work
| Item | Why it's needed | Effort | Required? |
| :--- | :--- | :--- | :--- |
| <experiment / longer simulation / baseline / repeats / analysis> | <which claim it supports> | <hours / days / weeks; compute or lab time> | required / strengthens |

- **Main rejection risk:** <the first reason a reviewer at this venue type would reject it> → <mitigation>
- **Overlap:** shares <asset IDs> with U2; its own evidence is <IDs>; thin-split risk: low / medium / high (<why>)

## Paper-count decision
<The options weighed (for example "one combined paper" vs "two papers") and why
the verdict chose one. A second paper needs its own research question and its
own evidence.>

## Critique
<Added in Phase 5: the critic's main points per paper, what changed in the plan,
and points rejected with the reason.>

## Decisions
| Date | Decision |
| :--- | :--- |
| <YYYY-MM-DD> | <for example "U1 approved for handoff; U2 waits for the validation run"> |
```

Readiness is decided by the "Required?" column: any required missing item means
"ready after <item>". Effort is a rough range, not a promise; say what it
assumes (for example "assumes the existing solver runs unchanged").
