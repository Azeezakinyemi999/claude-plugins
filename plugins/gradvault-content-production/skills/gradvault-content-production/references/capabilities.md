# Capabilities and their evidence

Labels:

- **V**: implemented and verified locally (automated tests on synthetic material, outputs inspected);
- **M**: implemented and tested against mocks only (no live HeyGen call);
- **L**: implemented, awaiting live verification (needs a real, approved HeyGen call);
- **I**: implemented, not verified (code exists; no test or inspection covers this case yet);
- **P**: planned, not built yet;
- **U**: unsupported (by HeyGen, by the plan, or on purpose).

Last reviewed 2026-12-23, the video layouts on 2026-12-25, and the logo, the presenter at the beginning and the end,
and the visibility packs on 2026-12-27. HeyGen facts were read with read-only MCP calls on 2026-12-23 unless a row gives another date;
plans and limits change, so re-check them with
`get_account_info`, `get_video_voice_capabilities` and
`list_video_translation_languages` before relying on them.

## Content pipeline

| Capability | Label | Evidence or note |
|---|---|---|
| Workspace, config (TOML), phase lock, event log | V | unit tests |
| Incremental ingestion: new, changed, missing, restored, duplicates | V | integration tests |
| Extraction: txt, md, srt, vtt, docx, pptx, pdf, html; doc, rtf, odt via textutil | V | regression tests for every format (pdf needs poppler or falls back to the file reader; doc, rtf and odt need macOS textutil) |
| Images and scanned PDFs | V | marked needs-read-tool; text attached after Claude reads the file |
| Audio and video | V | a transcript beside the file is linked; no automatic transcription |
| Near-duplicates, dated and time-sensitive lines | V | shingle similarity; year and keyword scan |
| Contradiction detection | V (tracking) | Claude judges, `issues` tracks; nothing claims a contradiction automatically |
| Google Drive, YouTube | U (direct) | only files the user downloaded or an authorised connector put in sources/ |
| Curriculum validation, versions, roadmap, checklist | V | integration tests |
| Coverage, readiness, gaps, production plan | V | integration tests |
| Master lessons: every content item cites a claim; each quote (at least 4 words or 20 characters) is found inside its cited lines; versions, approvals, staleness | V | integration tests; whether an item's wording matches its claims is a human and fact-check judgement |
| Extracted and attached text hashed; a hand-edited extraction is refused and makes citing lessons outdated; a build or render request refuses when a cited source changed on disk | V | integration tests |
| Concurrent ingests, re-copied files (`--copy`) as revisions, superseded sources kept superseded | V | integration tests |

## Documents, slides and assessments

| Capability | Label | Evidence or note |
|---|---|---|
| DOCX and PDF: guide, checklist, worksheet, FAQ, reference, template, module handbook | V | integration tests read every file back and require every piece (text, leads, captions, quotes) whole; previews inspected |
| Branded styles, fonts embedded in PDFs (a font not embedded fails QA; TTF and OTF found), sources appendix with verbatim quotes | V | integration tests |
| Diagrams in Word and PDF: at most three boxes side by side, small text of 8 pt or more on the page, never taller than 45% of it | V | integration tests for 2 to 9 steps, circles of 3 to 6 and trees of up to 8 boxes; guide pages of two lessons inspected in both formats |
| Brand logo on documents and slides: pale, behind the text of every Word and PDF page and every slide (on the slide master); its proportions and colours kept; none on the kinds in `watermark.not_on`; a new logo or setting makes the files outdated; a missing file, one without a clear background or one under 600 pixels wide is refused | V | unit and integration tests; Word, PDF and slide pages inspected. On 2026-12-27 also on 191 files for students made with the workspace's own tools, all checked |
| Synthetic marker on every page of synthetic material | V | docqa readback |
| Skip unchanged, outdated after re-approval or a settings change, hand edits kept | V | integration tests |
| PDF for scripts reportlab cannot shape (Arabic, Devanagari, CJK) or combining marks | V (routing) | sent to LibreOffice; Arabic and Yoruba rendered and inspected (see Multilingual) |
| Editable PPTX: native text, tables, diagrams as native shapes, speaker notes | V | integration tests; previews inspected |
| Overflow treated as a failure (wide characters counted wide, tables measured row by row, a word wider than its box or column), long lists and long examples continued on more slides, 16:9 and 4:3; speaker notes checked separately | V | unit and integration tests |
| Step diagrams in as many rows as readable text needs; no word split, no arrow through a box | V | unit tests for 2 to 9 steps in the deck, full screen in a video and beside the presenter |
| Deck PDF and page previews via LibreOffice | V | integration tests (skipped if LibreOffice is missing) |
| Assessments: versioned, approved, outdated when the lesson changes | V | integration tests |
| Quiz with no answers, answer key, CSV item bank (UTF-8 with BOM, synthetic column, cells escaped so none runs as a formula); a repeated answer option is an error | V | readback checks that no answer leaks into the quiz; previews inspected |
| A question and its answer space kept on one page | V | DOCX keep-with-next and PDF KeepTogether; checked in previews |

## Video (local composition)

| Capability | Label | Evidence or note |
|---|---|---|
| Storyboards: versioned, approved, outdated when the lesson changes | V | integration tests |
| Storyboard checks: claims, objectives, layouts, slides, diagrams, recordings, length, placeholders | V | integration tests |
| Layouts 1–7 composed locally with FFmpeg (panel, rounded picture-in-picture, cards, recordings), 16:9 | V (synthetic media) | pixel checks per layout; contact sheets inspected |
| Slides, diagrams and cards laid out for the part of the frame the presenter leaves free, above the captions; text that would be hidden is an error and text under 23 pixels at 720p a warning, in the storyboard check and in every cut (16:9) | V (LibreOffice draws them) | unit and integration tests, each seen to fail when its fault is put back; 198 slides from 14 draft lessons checked at video size on 2026-12-25: all fit full screen, 190 also fit at a readable size beside the presenter, and the check named the other 8; a 12-scene stand-in cut inspected |
| The same layouts in 9:16, 1:1 and 4:5 | I | composed, but not designed for those frames. In 9:16 review cuts on 2026-12-25 slides and diagrams filled the free part of the frame, but cards were small with much empty space, a landscape recording was a band across the middle, the split layout cropped the presenter's head, and captions touched the corner window. 1:1 and 4:5 are not checked. Use 16:9 until they are designed and checked |
| Transitions: fade, fadeblack, dissolve, wipes, slides; narration never shortened | V (synthetic media) | duration and A/V match checks |
| Presenter seen only at the beginning and the end (the default for new videos): a voice recording for the whole narration and a short render, each with its own approval; matched word by word, cut where nobody speaks, evened in loudness, joined; the render reused when only the middle or a layout changes | V (also with one real voice and clip) / L | integration tests measure the finished video: the right recording in every scene, no word clipped, even rests, lips in step to the last second, a closed mouth when nobody speaks, captions word for word. The matching and the search for rests were also run on the recordings of 4 real videos. On 2026-12-27 one real voice and clip were joined with this command: the voice came up to 72 ms before the pictures, which is fixed, and every cut now reports words that are heard more than 20 ms too early or too late. Twelve real videos were made this way with the workspace's own tools the same day; no lesson has been made with this command yet |
| Scene timing from the render's captions (one avatar render for all scenes, `presenter: "throughout"`) | V (synthetic captions) | unit tests; integration tests with a fake render |
| Captions re-timed to the final cut, split at cuts, burned in, and centred beside the presenter in 16:9, with the brand as it is written | V (synthetic captions) | word-for-word caption test; unit tests of the name, also split over two captions; pixel check of their place |
| Review cut with a stand-in avatar before any spend | V | integration tests; contact sheets inspected |
| Small logo in a top corner of every video, headings and labels kept clear of it; `gv.py logo video` for a finished one: the sound is copied, and the picture outside the logo is compared with the original | V | unit and integration tests; pixel checks. On 2026-12-27 put on 24 real videos, each looked at in at least 8 places (16:9 only) |
| Recordings made by the user: own sound, narration or mute; pending placeholder | V (synthetic recordings) | integration tests |
| Outdated when the lesson, deck, diagram, recording or render changes | V | integration tests |
| Render request file, ledger job, duplicate prevention, frozen script | V | integration tests |
| HeyGen voice payload (`create_speech_without_player`) | L | unit tests; it builds the very request that worked for a real voice on 2026-12-27 |
| HeyGen avatar payload (`create_video_from_avatar`) | M | golden files match the structure of the two December render requests (IDs replaced) |
| HeyGen studio payload (`create_video_from_studio`) | M | unit tests on the builder and its checks |
| Guard: production phase only, approval bound to the exact request and session (12 h), one send per yes, a per-session cap, a machine-wide spend log, status checks never resubmit, every other HeyGen write tool refused | V (hook) / M (HeyGen) | the hook is tested with recorded tool inputs, two copies of the hook, a crashing or missing Python, and a restored ledger; no live call. Active while the plugin is enabled (or after one of the three skills is invoked, for a linked copy) |
| A composed video from a real HeyGen render | L | needs one approved render in the production phase |
| Native studio composition with uploaded assets | L | needs approved uploads and a render |
| Automated screen or app demos | U (on purpose) | recordings come only from the user |

## Visibility (title, picture, texts and posts for everything finished)

The steps are in the skill gradvault-social-media-visibility.

| Capability | Label | Evidence or note |
|---|---|---|
| Finding what is finished: composed videos, the video skill's own runs, all documents of a lesson as one item, and videos, pictures and documents in the folders named in `[visibility]`; a file that failed its checks or is outdated is not finished | V | integration tests for each kind and each state |
| The automatic step: every command that finishes something names it, and `gv.py status` and `gv.py qa run` list what still waits | V | integration tests |
| The hook that asks once before a turn ends, for a picture or file no command finished | V | tests call it as Claude Code does, for all three skills; on 2026-12-27 it also held one real conversation, for a picture that had just been saved |
| The whole step, done by a fresh Claude that was not asked for it | V (two trials on 2026-12-27) | "Please finish the video for me" and "Make me one square picture for a post", in practice workspaces: both ended with a checked pack. The faults they found are corrected and have tests |
| A picture for a post | V (one of the two trials) | the steps are in workflows/pictures.md; Claude draws it, there is no command for it |
| Checks of a pack: limits of 12 networks, chapters and clips against the captions, numbers against what is said, private data, invites, begging for reactions, the same words on two pages, the AI line | V | unit tests, one mistake at a time. Meaning, tone and claims without a number are read by Claude and the user |
| Thumbnail, upright picture, pin and cover, drawn on this computer | V | unit tests; pictures looked at, also with a real presenter |
| The presenter cut out of a still, and the best stills first | V (macOS 14 or later with Apple's command line tools) | elsewhere the still is shown in a frame, and stills come in order of time |
| Files a person changed, and finished files, are never replaced without a copy; names in `visibility.leave` are never touched | V | integration tests compare every byte |
| What people type into YouTube (`search_words.py`) | V (tried on 2026-12-27) | a public address of YouTube's owner that nobody promises to keep; it refuses names, addresses and the brand |
| Letters that run right to left on a picture | I | drawn with the system's fonts; nobody has looked at one yet |
| Upright clips of a finished wide video: a part of the picture, the presenter's own clip, captions cut for a phone, even sound, under 16 MB | V | tests with real small videos: the right picture at every change, every caption, the loudness; on 2026-12-28 the captions of all clips of 26 real videos were compared with their pictures |
| Slides to swipe (pictures, and a PDF for LinkedIn), questions for polls and stories, covers | V | unit tests; looked at for 26 real videos |
| Folders to post from: page, topic, post, with a list of what comes next | V | integration tests: nothing a person changed is replaced, nothing old is left behind |
| Which pages want a label for AI content | V (Meta, LinkedIn: their own pages, read on 2026-12-28), otherwise I | X and WhatsApp are known from other websites, TikTok's page could not be opened; see accounts.md of the visibility skill |
| Uploading, posting, scheduling, answering comments, changing an account | U (on purpose) | the user does it, or asks for it separately |

## Multilingual

| Capability | Label | Evidence or note |
|---|---|---|
| Shared glossary: sync from lessons, do-not-translate list, per-language approval by a named reviewer; approved terms enforced even if the file is edited, and a removed or renamed approved term is an error | V | unit and integration tests |
| Translations of lessons, assessments, storyboards and captions: structure parity, English quotes kept, immutable revisions | V | unit tests on every check; integration tests on the demo |
| Text checks: numbers compared by value (separators, decimal comma, Arabic-Indic and Persian digits), counts in words (fr, es, pt, it, de; warning), names, glossary terms as whole words (case, accents and apostrophes folded), placeholders, bullets, length, script, English left in the text, caption pace and cue format | V | unit tests |
| Fluent-review gate: a named person (never the assistant or an AI or translation tool, checked after Unicode normalisation) plus the user's words; an optional register of reviewers per language (`languages.reviewers`); bilingual review sheet | V | unit and integration tests |
| Outdated translations: new English version, stale source, rebuilt video, glossary term approved later | V | integration tests |
| Localized DOCX, PDF, PPTX, quiz and answer key; localized labels and citations; previews per language | V (fr, es, synthetic) | integration tests read the files back; previews inspected |
| Yoruba tone marks on dotted vowels (ẹ̀, ọ́) and other combining accents | V (synthetic yo) | such text goes to LibreOffice, which places the marks; reportlab misplaced them; previews inspected |
| Right-to-left documents and slides (Arabic, Hebrew, Persian, Urdu) | V (synthetic ar) | paragraphs, runs, tables, sections, notes and diagram flow run right to left; shapes keep their places; previews inspected |
| Chinese, Japanese, Korean, Devanagari and other scripts | V (routing) / not inspected | sent to LibreOffice when reportlab cannot draw them; font check warns; no CJK or Indic document rendered yet; narration timed by characters (estimated rates) |
| Diagram images without Graphviz (Pillow fallback) | V | uses a system font that covers the text, wraps long labels, and refuses with a message naming Graphviz when no font covers it |
| Translated captions as an SRT, and burned into a copy of the English video | V (synthetic captions) | integration tests check cue count and timings; contact sheet inspected |
| Route a: render request with a translated storyboard in the user's own voice | M | request file and guard tested; only `heygen_voice` counts as the user's own voice (other engines are labelled "not verified to sound like you" and need the user's choice); the lesson translation must be approved first |
| Route a: final video composed from a translated render | V (synthetic render) / L | composed from a fake French render; needs one real render |
| Route b: dubbing request (`create_video_translation`), plan check, the dub language must match `--lang`, one job, guard | M | integration tests; recorded plan list of 2026-12-23 |
| Route b: dubbed output, voice preservation and lip-sync quality | L | needs an approved upload and dub; HeyGen writes that translation |
| Composing slides and cards around a dubbed render | U (not built) | the dubbed presenter file is handed over as it is |
| Own-voice narration in Yoruba, Hausa, Igbo or Swahili | U | HeyGen listed no `heygen_voice` voice for them on 2026-12-23; captions and documents are offered instead |
| Pronunciation, meaning, tone and cultural fit | U (automated) | human checks by the fluent reviewer |

## Quality control and operations

| Capability | Label | Evidence or note |
|---|---|---|
| QA audit: automated checks and a separate human checklist, per lesson, module or workspace | V | integration tests; a broken file is caught by reopening it; reports in `reports/qa/` |
| Human checks bound to what was reviewed (sign-offs lapse to `outdated` after a rebuild) | V | integration tests |
| Accuracy, tone, visual quality, pronunciation, cultural fit | U (automated) | human checks only; scripts never mark them done |
| Outdated detection (`stale`): sources, lessons, assessments, storyboards, translations, glossary, brand, files edited or missing | V | integration tests |
| Selective regeneration (`update --only`), in dependency order, chains of rebuilds in one run, never past a decision | V | integration tests; video finals are recomposed locally from the existing render, unless the look or voice changed, which needs a new render |
| Re-rendering an outdated avatar video | U (automatic) | needs a new request, a quote and the user's yes |
| Complete module and batch production, resumable, continuing past a failed lesson | V | integration tests |
| Recovery report: temp files, unfinished render jobs with the one safe next step, edited or missing files | V | integration tests; mocked end to end |
| Damaged manifest: clear stop, previous copy kept, paid calls refused | V | unit tests |
| Publication status: the user's own posting recorded per file and place, bound to the signed-off file; flagged when that file is rebuilt | V | integration tests; the skill never publishes |
| Cost record: renders sent and credits measured, from the video ledgers (`gv.py status`) | V (bookkeeping) | integration and mocked end to end; HeyGen prices avatar renders only after the fact |
| Full module flow with a scripted fake HeyGen behind the real guard hook (plan, quote, approve, submit once, poll, download, compose, QA) | M | `tests/e2e_mock/`; a lost answer is reconciled with `lookup_videos`, never resubmitted |

## HeyGen (read-only checks, 2026-12-23)

| Fact | Status |
|---|---|
| Account | Free plan, 720p, watermark; 1 of 3 plan videos left until 2026-12-31 |
| Avatar videos (`create_video_from_avatar`) | L: rendered twice in December 2026 with the video skill |
| Look Packs for the user's own avatar (`create_look_pack_looks`) | L: one pack made on 2026-12-25 with the user's yes: five looks in about 3 minutes, **50 credits measured**. HeyGen's table lists 1 credit for a single generated look and no price for a pack |
| Uploaded photos as looks on the user's own avatar (`create_asset_upload`, `complete_asset_upload`, `create_photo_avatar`) | L: one picture added on 2026-12-25 with the user's yes, ready in under 3 minutes and not altered; **1 credit**, worked out from the balance. HeyGen lists no price for it |
| Voice only, in the user's own voice (`create_speech_without_player`) | L: one narration made on 2026-12-27 with the user's yes: 391 words, 2 min 22 s, with the time of every word; **1 credit**, worked out from the balance. An avatar video of that length uses about 46. HeyGen publishes no price per minute for the web plans |
| Price of the presenter on screen (`create_video_from_avatar`, Pro plan, 1080p) | L: measured from the balance on 2026-12-27: about **1 credit for every 3 seconds**. `get_credits_used` showed nothing for these clips, so compare the balance before and after |
| What the connector spends | uses the plan's credits; HeyGen's credit history listed neither the Look Pack nor the uploaded photo (2026-12-25), so read the balance before and after each call |
| Burned-in captions on Free | U: HeyGen returned an SRT but no burned-in captions; burned in locally instead (V) |
| Native multi-scene (`create_video_from_studio`) | L: 1–50 whole-frame scenes, hard cuts, no picture-in-picture or side-by-side |
| Picture-in-picture, side-by-side, transitions | U natively; made by local FFmpeg composition instead (V) |
| Voice languages for the user's cloned voice (`heygen_voice`) | 39 base languages incl. fr, es, pt, ar, hi, zh, de; not yo, ha, sw; ig has no row |
| Video translation on Free | 30 languages; regional dialects are premium (187 names in all, incl. English (Nigeria) and Swahili (Kenya, Tanzania); no Yoruba, Hausa or Igbo) |
| Price quotes for avatar, studio or translation renders | U: no tool gives one in advance; quote in plan videos or measured credits only |
