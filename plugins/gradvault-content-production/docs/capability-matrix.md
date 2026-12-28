# Capability matrix

Every capability in the brief, with one of five labels. Evidence, dated
HeyGen facts and finer rows are in the skill's own
[references/capabilities.md](../skills/gradvault-content-production/references/capabilities.md),
which Claude reads before making any claim.

| Label | Meaning |
|---|---|
| **Locally verified** | built, and checked on this machine by automated tests on synthetic material; outputs opened and inspected |
| **Implemented** | built, but not yet verified for the case in the row, or only partly checkable on synthetic material (the row says which) |
| **Mock-tested** | built; the HeyGen side was tested against recorded payloads or a scripted fake, never live |
| **Awaiting live verification** | needs one real, approved HeyGen call in the production phase |
| **Unsupported** | not possible with HeyGen or the plan today, or excluded on purpose |

All tests ran on synthetic material only. No real curriculum, source or
lesson was used, and no HeyGen call was made during development.

## By section of the brief

| § | Capability | Label | Note |
|---|---|---|---|
| A | Incremental ingestion: new, changed, missing, restored, duplicate and near-duplicate files; dated-line flags | Locally verified | |
| A | Formats: txt, md, srt, vtt, docx, pptx, pdf, html, doc/rtf/odt; images and scans read by Claude | Locally verified | scans and images need Claude's reader |
| A | Audio and video | Implemented | a transcript beside the file is linked; no automatic transcription installed |
| A | Google Drive and YouTube | Unsupported (direct) | files the user downloads, or an authorised connector puts in `sources/` |
| B | Curriculum onboarding: outline, validation, versions, roadmap, checklist; never starts production | Locally verified | |
| C | Inventory, coverage, gaps, production plan | Locally verified | |
| D | Versioned master lessons, every claim quote-checked against its source lines, approvals in the user's words, staleness | Locally verified | whether a quote supports its claim is judged by Claude and reviewer sub-agents, then the user |
| D | Contradictions and outdated statements tracked as issues and left to the user | Locally verified | |
| E | Branded DOCX and PDF: guide, checklist, worksheet, FAQ, reference, template, module handbook | Locally verified | |
| F | Editable PPTX with native text, tables, diagrams, speaker notes; overflow detection | Locally verified | |
| G | Storyboards and layouts 1–7 composed locally from one avatar render; transitions; captions burned in (16:9) | Locally verified (synthetic media) | |
| G | The presenter only at the beginning and the end, their voice over the middle (default for new videos since 2026-12-27) | Locally verified (synthetic media, and one real voice and clip); awaiting live verification | a voice and a short render, each with its own yes; no lesson made this way yet |
| E, F, G | The brand's logo: pale behind every page and slide, small in a corner of every video; on a finished video with `gv.py logo video` | Locally verified | none on files a student sends on; not looked at in 9:16 |
| G | On-screen text kept clear of the presenter and the captions; hidden text refused and small text warned about before a render (16:9) | Locally verified | |
| G | The same layouts in 9:16, 1:1 and 4:5 | Implemented (not verified) | 9:16 review cuts showed small cards, landscape recordings as a band, the presenter's head cropped in the split layout and captions touching the corner window; use 16:9 until vertical layouts are designed |
| G | Review cut with a stand-in presenter before any spend | Locally verified | |
| G | HeyGen avatar and studio request payloads | Mock-tested | |
| G | A final video from a real render | Awaiting live verification | two avatar videos were rendered in December with the video skill, before this system |
| G | Native HeyGen multi-scene composition | Awaiting live verification | optional; whole-frame scenes only |
| G | Automated screen or app demonstrations | Unsupported (on purpose) | recordings come only from the user |
| H | Glossary (approved terms enforced even after a file edit), translation checks (numbers by value, whole-word terms, English left in), fluent-review gate with an optional reviewer register, outdated translations | Locally verified | meaning, tone and diacritics are the fluent reviewer's check |
| H | Translated documents, decks, quizzes (French, Spanish; Yoruba tone marks; Arabic right to left) | Locally verified (synthetic) | fluency and cultural fit are human checks |
| H | Chinese, Japanese, Korean, Devanagari documents | Implemented (routing only) | none rendered yet; fonts may be missing |
| H | Translated captions (SRT and burned-in copy) | Locally verified (synthetic) | |
| H | Narration in the user's own voice in another language (route a) | Mock-tested | only languages with HeyGen's `heygen_voice`: 39, incl. fr, es, pt, ar; other engines are not counted as the user's voice |
| H | Dubbing with voice preservation and lip-sync (route b) | Mock-tested / Awaiting live verification | 30 languages on Free; HeyGen does the translating |
| H | Own-voice narration or dubbing in Yoruba, Hausa, Igbo; own voice in Swahili | Unsupported | not on HeyGen's lists (2026-12-23); captions and documents instead |
| I | Assessments: quiz, answer key, item bank CSV; versioned, approved, outdated with the lesson | Locally verified | question quality is a human check |
| J | Automated QA (manifest, lessons, translations, files reopened, fonts, media streams) kept apart from the human checklist | Locally verified | |
| J | Accuracy, tone, visual quality, pronunciation, cultural fit | Unsupported (automated) | human checks; scripts never mark them done |
| K | Manifest: hashes, versions, HeyGen ids, approvals, QA, sign-offs | Locally verified | |
| K | Costs: renders sent and credits measured | Locally verified (bookkeeping) | HeyGen gives no price in advance; quotes are in plan videos |
| K | Publication status, recorded from the user's own posting | Locally verified | the skill never publishes |
| K | Outdated detection, selective regeneration in dependency order, batch, module, resume | Locally verified | |
| K | Duplicate prevention, safe retries, recovery after interruption | Locally verified (state) / Mock-tested (HeyGen) | a status check never submits a render |
| K | Spending gate: production phase, current-session approval bound to the exact request and job (12 h, one send), per-session cap, machine-wide spend log, guard hook registered by the plugin, everything else refused | Locally verified (hook) / Mock-tested (HeyGen) | the guard trusts that a recorded yes was the user's; for a linked (not installed) copy it is active only after a skill is invoked |

| (asked for on 2026-12-27) | Every finished video, picture and set of documents gets its title, picture, description, tags, posts and settings by itself, checked against what it says and against each page's limits | Locally verified | prepared only, never published. Two trials with a fresh Claude and one real conversation started it without being asked |
| (asked for on 2026-12-27) | Folders to post from for each of the creator's pages: upright clips, slides to swipe, polls and stories, covers and texts, one folder for each topic and post | Locally verified | made for 26 real videos on one Mac and looked at; how the pages themselves show them was not tried, because nothing is posted |

## By mode

| # | Mode | Label | Spends |
|---|---|---|---|
| 1 | Curriculum onboarding | Locally verified | no |
| 2 | Resource ingestion | Locally verified | no |
| 3 | Resource inventory | Locally verified | no |
| 4 | Coverage analysis | Locally verified | no |
| 5 | Gap analysis | Locally verified | no |
| 6 | Production planning | Locally verified | no |
| 7 | Master lesson development | Locally verified | no |
| 8 | Document production | Locally verified | no |
| 9 | Presentation production | Locally verified | no |
| 10 | Assessment production | Locally verified | no |
| 11 | Video production | Mock-tested; awaiting live verification | yes, a voice and a short render per video |
| 12 | Multi-scene video | Locally verified (16:9 composition); implemented (vertical); awaiting live verification (voice, render) | yes, the same two |
| 13 | Multilingual production | Locally verified (documents, captions); mock-tested (narration, dubbing) | video only |
| 14 | Complete module | Locally verified | no (videos reported, not requested) |
| 15 | Batch production | Locally verified | no (videos reported, not requested) |
| 16 | Updating resources | Locally verified | no (an outdated render needs a new yes) |
| 17 | Quality-control audit | Locally verified | no |
| 18 | Picture for a post | Locally verified (one trial with a fresh Claude) | no |
| 19 | Visibility and the folders to post from (by itself, after every finished item) | Locally verified | no |
