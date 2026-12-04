# Idea-stage workflow

For a project whose stage is **idea** (see `stages.md`): a question or
hypothesis, perhaps notes or a reading list, but no data, runs or calculations
of the user's own. The questions differ from those for a results project:
- Is the idea new, or has someone already answered it?
- What would prove or disprove it, and how cheaply?
- Which papers can come out of it, before and after any test?

All hard rules in `SKILL.md` apply. Steps I1–I8 replace Phases 2–4; steps
I9–I12 reuse Phases 5–8.

**Checkpoints:** stop for the user after I1, I2, I3, I5, I7, I8 and I10, and
wherever the user asked to work one phase at a time.

## Rules for this stage
- **Nothing in the notes is evidence yet.** References in notes, reading lists
  or assistant chats are candidates until their records are verified. What a
  paper shows is unknown until the user reads it.
  - Lists, classifications and example sets made by an assistant (for
    example "oxides in each group") are also claims, and are unverified.
  - Say "from an assistant chat" wherever such material is used.
- **Unread claims may steer the plan, but only when marked.** A claim from the
  notes may shape the scope or a hypothesis if it is marked "per notes,
  unread". Any decision that rests on one is **provisional** until the key full
  texts are read; name those texts.
- **The honest paper count is usually zero today,** with some papers
  conditional on outcomes. Say so plainly.
- **The scope must be specific and testable:** named items (materials,
  systems, cases), ranges, the kinds of evidence that count, and what is
  excluded and why. A **reference case** may sit outside the user's boundary
  (for example a non-metal oxide used to calibrate a mechanism), as long as it
  is labelled as such.
- **Weigh the user's time.** When the user is short of time, prefer papers that
  need no new experiments, provided they keep their credibility. Say what is
  traded away. Estimate time from the reading load (the number of studies to
  read and extract) and any digitising, not from the paper type alone.
- **Searches:**
  - log every search in `planning/search_log.md`: the date, the phrase, the
    source and the count;
  - for a ranked or semantic search with no count, write "ranked" and the
    number of hits inspected;
  - use **one phrase template** for every item compared, and flag any
    deviation;
  - estimate precision from a random sample (10–20 hits) and log it;
  - only short topic phrases go to search services.
- **The user's preferences are options to weigh, not conclusions.** The user's
  own paper idea, a draft's claimed type ("systematic review"), and the user's
  classification are each presented as a named option. Record whether each
  was accepted, and why.
- **If the user delegates a decision** ("make the best suggestion"), record it
  as "delegated" and "provisional" in the plan's "Decisions", and confirm it
  at the next checkpoint.

## I1. Inventory of what exists
Read every source in `sources.md`. If a source is lossy (for example a
reconstructed chat whose links were lost), ask the user for the original.
Write `planning/inventory.md` in this idea-stage form, instead of the results
form in `plan-format.md`:

```markdown
# Inventory: <project> (stage: idea)

Written <YYYY-MM-DD>. Sources from `sources.md`.

## Sources read
| Location | What it is | Coverage |
| :--- | :--- | :--- |

## The idea, as found
- **Question(s):** <as the user's notes state them>
- **Competing hypotheses:** <e.g. "molecular dissolution" vs "atomic diffusion">
- **Boundaries already set:** <e.g. "gaseous H₂ only">
- **Classification proposed:** <groups, cases, categories, and who made them>
- **Application and why it matters:** <what the answer is for: a component, a model choice, a design rule>
- **The user's own paper idea:** <e.g. "one paper per group, five items each">
- **Where it came from:** <the user's own notes / an assistant chat / a supervisor>

## What exists
| ID | Kind | What it is | Where | Status |
| :--- | :--- | :--- | :--- | :--- |
| A1 | notes / reading list / evidence map / classification / draft / reusable tool / related project | <one line> | <path> | <e.g. "unverified, assistant-made", "not read", "empty draft"> |

## Reusable tools and related projects
<Code, models or data that could test the idea, with paths. Look in the
user's other projects under `projects/`, and in the research folders their
`sources.md` and inventories name. For each tool: what it can decide, what it
cannot, and whether it is ready (open fixes, unvalidated parts). Also list
**planned papers in other projects** that overlap with this idea or depend on
its answer.>

## Field and venues
<As in `plan-format.md`: the field, why, and 3–6 venues with type and fit.
Check `templates/` for a matching folder for each.>

## People and constraints
- People: <names and roles: who can screen, review, measure, compute>
- Time: <the user's words>

## Open questions for the user
- <only what blocks the next step>
```

**Checkpoint:** show the user the idea as found, and ask them to correct it.

## I2. State the idea precisely
Turn the notes into:
- **research questions,** each one sentence;
- **boundaries:** what is in and out (sources, conditions, systems), and what
  is "comparison only";
- **competing hypotheses,** each written so it could be wrong.

Then check the hypothesis set:
- **Exhaustive?** Is there a case none of them covers?
- **Mutually exclusive?** Can two be true at once?
- **Separate axes:** is a binary really two questions? (For example, how
  something enters and what carries it are separate.)
- **Mixed cases:** say which combinations are possible.

Add the result to `inventory.md` under `## The idea, as stated`.

**Checkpoint:** confirm with the user, and mark anything you added (a new
question, a split hypothesis) as yours.

## I3. Verify what was gathered
1. Verify every reference in the notes: run `verify_refs.py`, or find an
   OpenAlex record or DOI. **The record must match the citation:** title,
   first author and year. A DOI that resolves to a different title doesn't
   count.
2. Report the counts:
   - exist as cited;
   - match a slightly different record (another edition, a preprint);
   - DOI resolves but the cited title differs (for example a "descriptive
     label");
   - supporting-information files cited as papers;
   - not found;
   - grey literature, not checked.
3. **Trace what depends on each failed reference:** which claims or cells in
   the notes rest only on a reference that wasn't found or checked. Also list
   claims in the notes that cite nothing.
4. Put the failed references under "do not cite". Label every verified
   reference "not read (listed in notes)", and mark every claim the notes make
   about it as unverified.

Write the result in `planning/literature.md`, in a section for the notes'
bibliography.

**Checkpoint:** report the counts and the dependent claims, and say plainly
that nothing counts until it is read. Ask whether the user has read any.

## I4. Novelty check and evidence counts
1. **Has it been answered?**
   - Search for existing reviews of the topic, and for direct tests of each
     hypothesis. Use OpenAlex and Consensus if available, otherwise web
     search; short phrases only.
   - Record the closest works in `literature.md`, each with what it covers,
     how it differs, and what was read (title, abstract or full text).
2. **Count the evidence per candidate item** (material, system, case), with
   one phrase template for all items, for example "(hydrogen OR deuterium)
   permeation" with the item's names.
   - Log each count, and estimate precision from a random sample.
   - The counts are rough; say why.
3. **Find gaps in the notes themselves,** using the counts:
   - a well-established **reference case** that settles one hypothesis for one
     system (it can calibrate the others), even if it lies outside the user's
     boundary;
   - the **items with the most data** for the application that the notes
     miss;
   - items that matter for the application but have **little data** (a gap
     worth stating).
4. **Verdict:** **new**, **partly covered** (say by what), or **answered** (the
   idea then needs a new angle). Name the full texts that must be read before
   the novelty claim is made; they become the first go/no-go task.

## I5. Scope by evidence and application
Combine the counts with what the application needs, and propose a specific
scope:
- **core items,** each with its role (application-relevant / reference case /
  test case) and the forms or conditions with data;
- **optional items;**
- **excluded items,** each with its reason. Reasons include: no data, a
  different process (for example the material reacts rather than
  transports), or the wrong source (for example water instead of gas);
- **ranges** (temperature, pressure, sizes), and **minimum data for a test**
  (for example a fit needs at least one decade and 3 points);
- the **kinds of evidence that count,** those that only support, and those
  that don't count.

**The user's classification:** decide whether it should organise the paper,
or be recorded for each item or specimen during extraction. Count how many
items in each class have qualifying evidence. A class with almost none can't
carry a section, let alone a paper.

**Checkpoint:** the user agrees the scope or changes it. If the user
delegated it, record "delegated, provisional".

## I6. Hypothesis-to-test table and fingerprints
Write one row for each claim a paper might make:

| Claim | Prediction if true | What would disprove it | Decisive test | Needs new work? | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| H1. <claim> | <measurable outcome> | <the observation that kills it> | <the smallest test that settles it> | no (published data) / no (existing tool) / yes (<what>) | not yet / partly (<what was read>) |

- Prefer decisive tests that use **published data** (a re-analysis) or the
  user's **existing tools.** Say which, and what the tool can and cannot
  decide. A model can give the expected fingerprint of a mechanism, but it
  can't by itself show which mechanism occurs.
- Add a **fingerprint table:** one row per hypothesis, one column per
  measurable quantity, with the value each hypothesis predicts. Example
  columns: pressure exponent, thickness dependence, activation energy,
  isotope-mixing products, dependence on the environment (for example oxygen
  activity), spectroscopic signature.
  - **Say which hypotheses each column separates.** A column is decisive only
    where the hypotheses predict different values. A value shared by several
    mechanisms (for example a first-order pressure dependence shared by
    molecular dissolution, surface control and pore flow) decides nothing on
    its own.
  - Say which combinations of columns do decide.
- Hypotheses in idea-stage projects can be **refuted** or end in **not enough
  data.** Both are results; keep them in the table.

## I7. Paper options and the honest count
Weigh the paper types an idea can lead to. **Always include the user's own
paper idea and the type a draft claims** as named options.

| Type | Evidence | Time to submission | When it fits |
| :--- | :--- | :--- | :--- |
| Full systematic review | literature, several databases, two screeners, registered protocol | 3–6 months | a definitive reference work is wanted, and a second screener exists. Only call a paper "systematic" with these |
| Critical review with a systematic search | literature, one documented search plus citation chasing, one screener | 2–3 months, scaling with the reading load | most idea-stage projects that are short of time |
| Critical review with a quantitative re-analysis | the above, plus a fingerprint or meta-analysis of published data | 2–3 months plus digitising | a decisive test exists in published data; the most original choice |
| Evidence map or scoping review | literature, coded but not synthesised in depth | 1–2 months | the main result is where evidence is missing |
| Perspective or viewpoint | argument and selected literature | weeks | the venue takes them and the authors have standing; often better as a section |
| Theory or model paper | the user's own model or code | weeks to months | an existing, ready tool can test the hypothesis |
| Research paper after a test | new experiments or calculations | months | the decisive test needs new work |
| Methods paper | a new measurement or analysis method | months | the way of testing is itself new |

1. **Recommend a set of papers,** with their order and dependencies.
2. **Record each rejected option** with its reason. Measure thin splits: count
   the items or cells with qualifying evidence in each proposed subgroup.
3. **Check overlap with other projects:**
   - Does a planned paper elsewhere use the same model or claim?
   - Does this paper's answer feed another paper (for example by deciding a
     model's branch)?
   - Is a tool this paper relies on ready?

   Record each dependency.
4. **Write the outcome-dependent plan:** what each paper becomes if the
   decisive tests come out each way, including "the data are too sparse".
   That outcome is often still publishable, as a data-gap result with
   recommended measurements.

**Checkpoint:** the user agrees the paper type and the count. This is where
the user's own idea, if rejected, is discussed.

## I8. Plan and protocol
1. Write `planning/publication-plan.md` per `plan-format.md`, with these
   changes:
   - "Stage: idea" in each candidate;
   - the hypothesis-to-test and fingerprint tables instead of
     claim-to-evidence;
   - the outcome-dependent plan under each candidate;
   - "Decisions" recording the I5 and I7 choices, marked delegated or
     provisional where they are.
2. For a review candidate, write `planning/protocol.md` following
   `review-workflow.md`. **Until that file exists,** the protocol must contain
   at least:
   - the questions, scope and ranges;
   - the search (sources, the phrase template, citation chasing);
   - screening (stages, who screens, any second-screener sample);
   - inclusion and exclusion;
   - the extraction fields (one per fingerprint column, plus the specimen
     description);
   - the evidence grades:
     - **direct:** the species or mechanism identified under the real
       exposure;
     - **inferred:** deduced from two or more fingerprint columns;
     - **weak:** one fingerprint, or the specimen is not characterised;
     - **computed:** a calculation;
     - **open:** no evidence;
   - the output.

**Checkpoint:** show the plan and the protocol.

## I9. Independent critique (Phase 5)
Run Phase 5 as written. Add these questions to the critic's brief:
- Is the idea new against the closest works, given what was read?
- Is each hypothesis falsifiable, and is the set exhaustive?
- Does each decisive test discriminate, according to the fingerprint table?
- Is the scope specific enough to work with?
- Is the paper count honest for an idea with no data?
- Are the time estimates realistic for the reading load?

## I10. The user decides (Phase 6)
Run Phase 6 as written. Stop until the user approves at least one paper by
name.

## I11. Work folders (Phase 7)
Run Phase 7 with these changes:
- **The first two task cards are go/no-go tests.**
  - A **novelty read:** read the full texts named in I4 and stop if one
    already does this paper.
  - A **data-sufficiency pilot:** extract the two or three core items first,
    and count the datasets that meet the minimum data for a test. Decide
    beforehand the number that keeps the re-analysis paper, below which it
    becomes a data-gap review.
- **For a review,** the other task cards follow `review-workflow.md`. Until
  that file exists, their steps point to search phrases, sheets and files
  rather than code lines; "Steps come from the code" applies to any code the
  card runs.
- **`evidence.md`** tracks the hypotheses, using the statuses `supported`,
  `refuted`, `not enough data`, `partly` and `not yet`.

## I12. Handoff (Phase 8)
Only once the paper's evidence exists: for a review, after the synthesis; for
a research paper, after its tests. For a hypothesis-led paper, the
`refuted` and `not enough data` verdicts are results too, and go into the
inputs with their evidence.

## When the tests produce data
The project moves to the pilot or partial stage (see `stages.md`). Re-run
Phase 1, keep the plan, and carry each paper on from where it is.
