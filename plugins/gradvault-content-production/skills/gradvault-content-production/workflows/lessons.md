# Master lesson development

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: one approved, versioned master lesson per curriculum lesson, written
only from the creator's sources, in their teaching voice. Every deliverable
is built from it. Read [lesson-writing](../references/lesson-writing.md)
first.

Pick lessons that `gv.py coverage` marks `ready`. For `partial`, say what
is weak and ask before drafting. Never draft `gap` or `blocked` lessons.

## Steps

1. **Skeleton.** `gv.py lesson new L-xx-yy` writes
   `lessons/L-xx-yy/draft.json` with the title, objectives, prerequisites,
   topics and audience from the curriculum.
2. **Read the sources** the coverage report lists for the lesson's topics
   (`gv.py sources text <S-id> --lines A-B`), plus the style notes in the
   video profile if one exists. Note the exact sentences you will rely on.
3. **Write the claims first.** Each claim is one checkable statement, with
   one or more references `{"ref": "S-id:Lx-Ly", "quote": "<verbatim>"}`.
   The quote must be at least 4 words or 20 characters and must appear
   inside those lines; case and spacing do not matter. Nothing outside the
   range counts: a quote that wraps onto the next line needs a range that
   covers both (`S-id:L11-L12`). When a quote is in the source but not in
   the cited lines, the error says where it is. A cited line with an old
   year or time-sensitive wording (deadline, fee, "currently") gets a
   warning to confirm it is still current.
4. **Write the content on the claims:** summary, key concepts, sections
   (each names the objectives it teaches and the claims it rests on),
   examples, common mistakes with fixes, recommendations, FAQ, diagrams
   (process, cycle, hierarchy or comparison), limitations and glossary
   terms. Every concept, section, example, mistake, recommendation, FAQ
   answer and diagram cites at least one claim; an item without one is an
   error. A comparison diagram's rows have exactly as many cells as it has
   columns. Keep the creator's explanations and phrasing; tighten them,
   don't change the stance.
5. **Unverified material:** anything useful you could not source, anything
   dated or time-sensitive you could not confirm, goes to
   `unverified_claims` with why and what would confirm it. It must not
   appear in the content, the limitations, diagram text or the video
   lines; the checker refuses it there, and refuses placeholders (TODO,
   TBD, lorem ipsum, `{{…}}`) in all of them.
6. **Check:** `gv.py lesson validate lessons/L-xx-yy/draft.json` (with
   `L-xx-yy` instead of the file it checks the saved version). Fix every
   ERROR. Read every WARN, especially "cites a dated line" and "open
   contradiction".
7. **Independent fact check.** Launch read-only sub-agents in one message
   (one per 2–3 lessons) with the draft JSON and the cited source texts
   (`gv.py sources text`). Ask each to report, for every claim and every
   content item: SUPPORTED, UNSUPPORTED, CHANGED-MEANING, or OVERSTATED,
   with the quote, and to edit nothing. Fix every finding.
8. **Save:** `gv.py lesson save lessons/L-xx-yy/draft.json --note "<what
   changed>"`. This writes the immutable `lessons/L-xx-yy/vN/lesson.json`
   and a readable `lesson.md`. The version number is chosen under the
   workspace lock. If an earlier save stopped after writing its file but
   before recording it, the next save adopts that file when it holds the
   same content, and otherwise skips its number and leaves it on disk.
9. **Review with the user.** Share `lesson.md` (summary, objectives, the
   content with numbered sources, the unverified list, the limitations)
   and the fact-check result. Ask them to approve it or ask for changes.
   - Approved, in their words:
     `gv.py lesson approve L-xx-yy --version N --note "<their words>" --session ${CLAUDE_SESSION_ID}`.
     It re-checks the lesson and refuses while issues are open or the
     sources changed.
   - Changes: `gv.py lesson request-changes L-xx-yy --version N --note "<their words>"`,
     edit the draft, save again (a new version), review again.

## Updating a lesson

When `gv.py lesson stale L-xx-yy` (or `lesson list`, which says OUTDATED)
reports a changed source or curriculum entry, re-read the changed parts,
edit the draft, save a new version, and ask for approval again. Older
versions stay on disk; `gv.py lesson diff L-xx-yy --version A --against B`
shows what changed.

## Hand-off

Per lesson: version, status, number of claims and sources, unverified
items, warnings kept and why, fact-check outcome, and what the user must
decide.
