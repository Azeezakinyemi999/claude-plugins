# Writing a master lesson

A master lesson is the single, approved statement of what one lesson
teaches. Documents, decks, quizzes, storyboards, scripts and translations
are re-arrangements of it, never new content. So everything a learner will
read or hear must already be in the master lesson, sourced.

## The shape (schemas/lesson.schema.json)

| Field | What goes in it |
|---|---|
| `summary` | 2–4 sentences: what the lesson teaches and why it matters |
| `objectives` | copied from the curriculum; each must be taught by a section |
| `key_concepts` | term + one-sentence definition, each with claims |
| `sections` | the explanation, in teaching order; `body` is a list of paragraphs, and a line starting `- ` is a bullet |
| `sections[].slide_points` | optional, up to 6 short on-slide points (≤ `slides.max_words_per_bullet` words) restating the section; the body becomes the speaker notes. Without them the slides use the body lines as they are |
| `examples` | worked, scenario, sample or before-after, only from the sources |
| `common_mistakes` | mistake + fix |
| `recommendations` | what to do, short and actionable |
| `faq` | questions the sources answer |
| `diagrams` | process, cycle, hierarchy or comparison, 2–12 nodes; drawn in documents, slides and videos. Keep a cycle to 6 steps, or its small text gets hard to read |
| `claims` | the checkable statements everything above rests on, each with verbatim quotes |
| `unverified_claims` | useful but unsourced, dated or disputed statements, kept out of the content |
| `limitations` | what the lesson does not cover or cannot promise |
| `glossary_terms` | terms translators must handle consistently |
| `video` | optional hook, key line and call to action for the video script |

## Claims

- One claim, one idea. Long paragraphs in a source become several claims.
- Quote exactly. Pick the shortest verbatim span that proves the claim,
  at least 4 words or 20 characters (a Chinese or Japanese character counts
  as a word), from inside the cited lines. Cite a range when it runs onto
  the next line. Two references are better than one when two sources agree.
- A paraphrase in `text` may simplify but must not add: no stronger
  wording ("always", "guarantees"), no new numbers, names or dates.
- A claim about the creator's opinion is still a claim: quote where they
  said it.

## What never goes in

- Facts, figures, dates, deadlines, fees, school or programme names from
  outside the sources, including your general knowledge.
- Examples the sources do not give. You may reshape a source's example
  (before/after), not invent a new scenario.
- Anything from `unverified_claims`, and anything touched by an open
  contradiction (record it with `gv.py issues add` and ask the user).
- Placeholders (TODO, TBD, lorem ipsum, {{...}}).

## Style

- The creator's voice: their explanations, their order, their phrases.
  Plain English for the configured reading level. Short sentences.
- Concrete over abstract; one idea per paragraph.
- Bloom-aligned objectives: the sections teach to the verb (explain → an
  explanation; outline → a structure the learner can copy).

## Before saving

`gv.py lesson validate` checks: schema, curriculum ids and objectives,
duplicate ids, every cited claim exists, every content item and diagram
cites at least one claim, comparison rows match their columns, every
reference resolves to a current, citable source whose stored text still
matches its hash, every quote is long enough and inside the cited lines,
every objective is taught, and no placeholder or unverified claim in the
content, limitations, diagram text or video lines. It warns on dated or
time-sensitive cited lines and open issues.
