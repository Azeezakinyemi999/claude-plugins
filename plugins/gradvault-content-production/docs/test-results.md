# Test results

Latest run: 2026-12-28, on the development Mac (macOS 15, Python
3.14.6, pytest 9.2.0, FFmpeg 7.1.1, LibreOffice 26.8.4, Poppler 25.08,
Graphviz 13.1.2). All material is synthetic. No HeyGen call was made: every
HeyGen answer in these tests is a recorded payload or a scripted fake.

```bash
GRADVAULT_REGRESSION_RUN=<the December run folder> \
  ~/.cache/gradvault-content-production/venv/bin/python -m pytest tests -q -W error::DeprecationWarning
```

## Result

| Run | Result |
|---|---|
| Every test file on the code of 2026-12-28 with the folders for the social pages, 1268 tests, in eleven parts, four at a time, 25 minutes | **1264 passed, 4 skipped**, none failed |
| The seven files about pictures, packs, social folders and documentation once more, after three new tests and one clearer message, 237 tests | **237 passed**, none failed |
| The six files that read the code or the documentation changed for the YouTube folders, after that change, 324 tests | **324 passed**, none failed |
| The 4 skipped | pairs that do not exist: a left or right panel in an upright frame, a top or bottom one in a wide frame |
| `claude plugin validate` | passed |
| `skillkit.py test-install` (an install into an empty configuration, then removed) | passed, three skills |
| `skillkit.py check gradvault-content-production` | 0 errors, 0 warnings |

All eleven parts ran with deprecation warnings as errors, and with
`GRADVAULT_REGRESSION_RUN` set, so the five tests on the December videos are
among them. After that run, two test files got more tests (see "Faults put
back"), some sentences in two others were replaced by invented ones, one
message about clips that are too short was made exact, and this page was
written. The files that read any of it were run again.

**With real recordings.** On 2026-12-27 the voice and the clip of one finished
app video were joined with `video compose`, which the synthetic recordings
could not replace: from the fifth scene on, the voice came up to 72 ms before
the pictures. The sound of each scene is now cut to the sample, the picture
waits for it, and every cut is checked for words that come more than 20 ms
too early or too late. After the fix, each scene's sound was within 0.3 ms of
its place and the picture within 15 ms of the voice. Both joins and the last
second were looked at.

On 2026-12-27 and 28 the folders for six social pages were made from 26
finished videos: 66 upright clips, 26 sets of slides and the text of every
post. All texts were read, and every slide, cover and clip was looked at. In
each clip, every caption was looked for in the finished file, and the sound
was measured (-14.4 to -13.7 LUFS). The largest clip has 12 MB. This found
what the tests on synthetic videos had not, such as captions that were gone
after a first drawn card, or a name split over two lines. The faults are
corrected and have tests. The [changelog](../CHANGELOG.md) names them.

Then the YouTube folders of the same 26 videos were added. Every word of the
small text files was looked for in the text they come from, and 24 videos were
compared with the files that had been uploaded. The whole folder (1,620 files)
was copied to an exFAT disk image, and every file arrived unchanged.

**With a Claude that wasn't told.** On 2026-12-27 two sub-agents each got a
practice workspace and one ordinary request: "Please finish the video for me"
and "Make me one square picture for a post". Nobody told them that another
step follows. Both made a checked visibility pack in the same turn. In a real
conversation, with a test picture saved in the folder for pictures, the hook
held the end of the turn and named the picture. The trials and the full test
run before them found twelve faults. They are corrected and have tests. The
[changelog](../CHANGELOG.md) names the main ones.

**Faults put back.** On 2026-12-25, 23 layout faults, and later the old way of
splitting examples and four partial versions of the new one, were put back
one at a time in a throwaway copy. On 2026-12-27, 14 faults of the
visibility step were put back in the same way. A test caught every one. On
2026-12-28 it was 24 faults of the social folders, and four of them went
unnoticed at first: a clip that wasn't cut again after its plan had changed,
a drawing that didn't say which colours it has, the presenter's clip from the
wrong second, and a card on the presenter's hat. Three tests were added and
two corrected. Then a test caught every one of the 24. After the YouTube
folders were added, 13 faults of theirs were put back, and a test caught every
one.

The last run in one piece was on 2026-12-23: 624 tests in 28 min 40 s, of
which 2 failed because of mistakes in the tests themselves. Both were fixed
and passed when run again.

## What each suite covers

| Suite | Tests | Covers |
|---|---|---|
| `unit/test_gate_and_hook.py` | 163 | the guard: tool classes, phases, a voice without a presenter, approvals bound to request and session, one send per yes, two guard copies agreeing, the spend log, damaged state, every HeyGen name form |
| `unit/test_translation_checks.py` | 132 | numbers by value, names, glossary terms, placeholders, script, English left in, reviewer names, caption cues, narration length |
| `unit/test_slide_layout.py` | 118 | where text lands: cards, slides and captions beside the presenter, step diagrams, where long examples are split |
| `unit/test_state_core.py` | 25 | workspace, config, phases, manifest consistency, damaged manifest (also in production) |
| `unit/test_skill_docs.py` | 39 | every link and anchor resolves; every command the docs name exists; every usage and workflow command parses |
| `unit/test_skill_hook_command.py` | 23 | the hook command in all three SKILL.md files and `hooks/hooks.json`: matcher, fail-closed without Python or with a crashing one |
| `unit/test_heygen_payloads.py` | 15 | avatar and studio request builders against golden payloads |
| `unit/test_control_audit.py` | 9 | the guard's session and phase binding, secrets kept out of notes, a changed profile voiding an approval, credit preflight |
| `unit/test_timing.py` | 20 | scene timing from captions, stand-in timing (also for scripts without spaces), the brand name in captions |
| `unit/test_watermark.py` | 31 | where the logo goes, how pale it is, which files stay without it, headings and labels kept clear of its corner, damaged or missing logo files |
| `unit/test_visibility_rules.py` | 128 | what a pack may say: lengths for each page, chapters and clips against the captions, numbers nobody says, private details, begging, the same post twice, the texts for the upload and the posts, search words that may not be sent |
| `unit/test_visual.py` | 20 | the pictures: every size and kind of card, words that fit, a free corner for the video's length, the presenter at the right, larger cards when nobody stands beside them, no card on the presenter's hat, a picture that isn't there |
| `unit/test_social_rules.py` | 86 | what a plan for the social folders may say (times and shots of a clip, lengths, numbers nobody says, the same words on two pages), the names of the folders, the instructions in them, the note about AI content, the start page with its order and what has to wait, the settings; for YouTube: its texts taken apart, whether a video is online already, the list of all videos |
| `unit/test_swipe.py` | 36 | the pictures to swipe through: every object, too many words refused instead of small letters, names on one line, room below a large letter, alt texts, the PDF with its text |
| `unit/test_upright.py` | 20 | upright clips: where captions are cut, names kept whole, places for card, presenter and caption, what is refused |
| `unit/test_voiceover.py` | 28 | words of a recording matched to the script, rests found in the sound, the pieces of each scene, words heard too early or too late |
| `integration/test_master_lessons.py` | 41 | lesson checks (claims on every item, quotes inside cited lines), versions, approvals, staleness, leftover version files |
| `integration/test_translation.py` | 37 | glossary, translations, fluent-review gate, reviewer register, localized documents and decks, captions, dubbing requests |
| `integration/test_documents.py` | 44 | DOCX and PDF build and read-back, fonts, handbooks, changed sources, the size and order of diagrams on a page |
| `integration/test_curriculum_coverage.py` | 22 | onboarding, coverage, gaps, plan, reports written with `--json`, CSV safety |
| `integration/test_operations.py` | 21 | stale, update, module, batch, recover, QA, sign-off, posting records |
| `integration/test_assessments.py` | 19 | quizzes, answer keys, item banks, answer checks, CSV formulas |
| `integration/test_video.py` | 22 | storyboards, the seven layouts, requests, the guard around renders, composition, captions |
| `integration/test_slides.py` | 17 | editable decks, overflow, wide text, tables, notes |
| `integration/test_ingest_registry.py` | 15 | incremental ingestion, duplicates, attach-text, concurrent ingests, re-copies |
| `integration/test_spend_hardening.py` | 12 | the ledger route of the guard: request must be the job, workspace and phase, expiry, reconcile, engine fallback, session cap, restored ledger |
| `integration/test_deliverable_records.py` | 5 | input files in the build hash, the caption file beside a video, kept copies, chains of rebuilds |
| `integration/test_presenter_ends.py` | 27 | a video from a voice and a short render, measured in the finished file: the right recording in every scene, no word clipped, even rests, lips in step to the last second, a render used again |
| `integration/test_logo.py` | 7 | documents that carry the logo and go out of date with it, a missing logo that stops a build, a composed video, a finished video that gets the logo and nothing else |
| `integration/test_visibility.py` | 30 | what counts as finished, in folders and from every builder; one pack from start to end; what a person wrote stays; many pictures and Shorts of one lesson; older files stay quiet; the hook that asks once |
| `integration/test_social.py` | 19 | clips with the right picture at every change and captions to the end, clips that are refused, a clip cut again when its plan changes, all six pages from one plan, a text the user changed stays, new names leave nothing old behind, the folders follow the visibility pack without being asked for, the full video for YouTube with a file for each text, a video that was built here |
| `integration/test_video_pages.py` | 6 | hidden and small text reported before and after a cut, pages drawn once, card and captions beside the presenter |
| `integration/test_video_i18n.py` | 4 | translated renders, other voice engines, a new look or voice needs a new render |
| `regression/test_video_skill_scripts.py` | 36 | the video skill's five scripts, every extraction format, the ledger, caption burn-in |
| `regression/test_local_reference_run.py` | 5 | the two December 2026 videos as a reference: ledger verifies, jobs cannot be resubmitted, captions reproduced (private; skipped without `GRADVAULT_REGRESSION_RUN`) |
| `e2e_mock/test_module_mock.py` | 2 | one module from plan to a checked video with a scripted fake HeyGen behind the real guard; a lost answer reconciled, never resubmitted |

## Inspected by eye

Besides the automated checks, these outputs were rendered and looked at
during development: guide, checklist, worksheet and handbook pages (English,
French, Spanish, Yoruba, Arabic); deck slides including tables, diagrams
and right-to-left layouts; quiz and answer-key pages; contact sheets of
every video layout at 16:9; a 9:16 review cut (defects found, see
[limitations](limitations.md#video)). On 2026-12-25: a 12-scene review cut
with a stand-in presenter, a 7-scene cut made from a real HeyGen render, and
the diagram pages of two guides in Word and PDF. On 2026-12-27: the logo on
pages, slides and 24 real videos (each in at least 8 places), the joins
of one video made from a real voice and a real clip, every kind of card
in all four picture sizes, the pictures and texts of both trials, and those of
one real finished lesson video. On 2026-12-28: every slide, cover and question
picture and all 66 clips made from 26 real videos.

## Independent review

Five reviewer sub-agents read the code without the author's conclusions:
spending safety, reliability, brief compliance, accuracy of documents, and
multilingual workflows. Their findings and what became of each are in the
M10 report; items not fixed are in [limitations.md](limitations.md).
