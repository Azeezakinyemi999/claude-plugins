# Coverage, gaps and the production plan

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Needs a curriculum (see [onboarding](onboarding.md)) and registered sources.

## Map sources to topics

For each usable source, read it (`gv.py sources text <S-id>`) and decide
which topics or subtopics it teaches, and how strongly:

- `primary`: it explains the topic in the creator's own words, enough to
  write a lesson from;
- `supporting`: it adds examples, details or a second view;
- `mention`: it only touches the topic.

`gv.py sources map <S-id> --topic <T-id> --strength primary --note "why"`;
`sources unmap` undoes a mapping. A mapping to a topic counts, one level
weaker, for its subtopics. Many sources: split the reading across read-only
sub-agents, each returning proposed mappings with the lines that justify
them; review and apply them yourself. Tell the user the mappings are your
proposal and show the doubtful ones.

## Coverage

`gv.py coverage --write` writes `reports/coverage.md` and
`reports/coverage-matrix.csv` (topics × sources). Each topic is strong,
partial, thin or none. Each lesson is:

- `ready`: every topic at least partial and one strong;
- `partial`: sources exist but are weak;
- `gap`: a topic has no source;
- `blocked`: an open contradiction, outdated or rights issue touches it.

## Gaps

`gv.py gaps --write` writes `reports/gaps.md` and
`curriculum/gathering-checklist.md`: topics without sources or with thin
ones, lessons not ready and why, unmapped sources (out of scope, or a
missing topic?), sources needing the user's action, open issues and open
questions. The checklist is in roadmap order, phrased as things the user
can gather. It never suggests material from outside their own.

## Plan

`gv.py plan --write` writes `reports/production-plan.md`: lessons in
roadmap order with readiness, the documents, slides, quiz and video each
needs, the languages, and the number of paid renders the plan implies. The
plan spends nothing. Its render count is an upper bound, not a quote: the
video workflow's preflight makes the quote.

## Hand-off

The readiness counts, the three most important gaps, the open issues and
questions, and the next step: gather material, or start master lessons
for the ready ones.
