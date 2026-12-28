# Known limitations

What this system cannot do, or has not been shown to do, as of 2026-12-27.
Each item says what happens instead.

## Not verified live

- **No HeyGen call was made while building this system.** Every request
  it builds (avatar render, studio scenes, dubbing) is tested against
  recorded payloads and a scripted fake only. The first real render,
  studio render and dub are on the [readiness checklist](readiness-checklist.md).
- **Costs are not known in advance.** HeyGen gives no price for avatar,
  studio or translation renders before they run. Quotes are in plan videos;
  credits are recorded after each render.
- **Dubbing cost and quality on the Free plan are unknown** until one is
  tried. HeyGen writes that translation itself, so it needs a fluent
  reviewer like any other.

## Languages

- **The creator's own voice cannot narrate Yoruba, Hausa, Igbo or
  Swahili** through HeyGen (no `heygen_voice` row on 2026-12-23). Yoruba
  lists other engines, but using one would change the voice and needs the
  creator's decision. These languages get documents, decks, quizzes and
  translated captions.
- **Dubbing into Yoruba, Hausa or Igbo is not offered by HeyGen.** Swahili
  (Kenya, Tanzania) and English (Nigeria) appear only on paid plans, and
  this system never changes the subscription.
- **Every translation needs a fluent human reviewer.** The checks catch
  changed numbers, names, structure, glossary terms and untranslated text;
  they cannot judge meaning, tone or cultural fit.
- **Chinese, Japanese, Korean and Indic-script documents have not been
  rendered.** They are routed to LibreOffice, and a missing font is
  reported, but no such file has been produced or inspected.
- **Right-to-left slides keep decorative shapes where they are.** Text,
  tables, notes and diagram flow run right to left; bars and accent shapes
  are not mirrored.
- **Right-to-left video and mixed-direction text.** Video cards, burned-in
  subtitles and frame overlays are drawn left to right, and English inside
  right-to-left text (source quotes, brand names) is not wrapped in
  direction isolates, so neighbouring punctuation can land on the wrong
  side. Check right-to-left files and videos by eye before the fluent
  reviewer signs them off.
- **Language codes with a script subtag** (sr-Latn, zh-Hant, uz-Cyrl) are
  handled as their base language: script checks, fonts and direction
  follow it, so sr-Latn is checked as Cyrillic.
- **Translated handbooks keep the English module and handbook titles**;
  lesson content and interface labels are translated.
- **Tone marks are a human check.** Document read-back folds accents before
  comparing, so a missing or wrong tone mark (Yoruba ẹ̀ against ẹ) is not
  caught automatically; the fluent reviewer checks diacritics.
- **Some checks are narrow.** Counts written in words are compared only for
  French, Spanish, Portuguese, Italian and German, and only as warnings.
  Glossary terms match whole words, so inflected forms must be listed as
  variants. Narration timing for Chinese, Japanese, Korean and Thai uses
  fixed character rates, which are estimates.
- **A dubbed video is handed over as HeyGen returns it.** Composing slides
  and cards around a dubbed presenter is not built.

## Content and accuracy

- **"Accurate" means traceable to the creator's sources.** The checker
  confirms each quote exists in the cited lines. Whether the quote supports
  the claim is judged by Claude, reviewer sub-agents and the creator. The
  system cannot know whether a source is right or still current; dated and
  time-sensitive lines are flagged for the creator to confirm.
- **No automatic transcription.** Audio and video need a transcript file
  beside them (Whisper is not installed).
- **No direct Google Drive or YouTube access.** Files must be downloaded,
  or brought in by an authorised connector.

## Video

- **Scene cuts follow sentence-level caption timings**, snapped to sentence
  starts, not individual words.
- **The presenter at the beginning and the end takes two paid calls**, a
  voice and a short render. They are two recordings of the same person,
  so listen to both joins. One real voice and clip have been joined with
  this command (2026-12-27), and that showed a fault the synthetic
  recordings had hidden. No lesson has been made this way yet, so the first
  one needs a careful look and listen.
- **A video made this way can't be dubbed by HeyGen**, because its render
  holds only the beginning and the end. Order both parts in the other
  language, or translate the captions.
- **One avatar render per video**, however many scenes it has.
  Picture-in-picture, side-by-side and transitions are composed locally
  with FFmpeg; HeyGen has no native equivalent. Its native multi-scene
  mode is whole-frame scenes with hard cuts.
- **The logo in a video takes a corner.** Slides and cards keep clear of
  it by themselves; a recording can't. Keep its top right corner free, or
  move the logo for that scene. In 9:16 it has not been looked at.
- **Free plan:** 720p, watermark, three videos a month; HeyGen did not burn
  captions in on Free, so they are burned in locally.
- **An outdated render is not refreshed automatically.** `update`
  recomposes a final from the existing render; when the look or voice in
  `gradvault.toml` changed, it refuses with "needs a new render", and a new
  render needs a new request, quote and yes.
- **Vertical video (9:16) is built but not designed yet.** Slides and
  diagrams now fill the part of the frame the presenter leaves free, but
  in 9:16 review cuts on 2026-12-25 cards were small with much empty
  space, a landscape recording was a band across the middle, the split
  layout cropped the presenter's head, and captions touched the corner
  window. 1:1 and 4:5 are untested. Use 16:9 until the vertical layouts
  are designed and checked.
- **The text check measures; it does not judge.** It reports text that is
  hidden, split or too small. Whether a slide has too much to follow while
  the narration runs is for the person watching the review cut.
- **Screen demonstrations are the creator's own recordings.** Nothing
  automates a browser or an app.

## Visibility packs

- **Nothing is published.** Uploading, posting, scheduling, answering
  comments and changing account settings are the user's own steps.
- **Clips are cut only for the folders to post from**, so only when
  `[visibility.social.pages]` names pages, and only from a wide video.
  Without them a pack says from which second to which a clip can run.
- **What a clip shows is chosen by Claude and has to be looked at.** The
  check knows the words and the times. It doesn't see that a view cuts
  through a word or begins while a scene still moves. A view is a part of the
  wide picture, so what is small there stays small.
- **The folders don't know what was posted.** Which topic comes next is for
  the user to remember.
- **Two safety nets have limits.** The commands always say what comes next.
  The hook before the end of a turn works only in a conversation that has
  used one of the three skills, only for files finished in the last twelve
  hours, and it asks once. It was tried in one real conversation, with
  linked skills on a Mac. An installed copy and other systems were tested
  only as Claude Code calls the hook.
- **A picture for a post is drawn by Claude each time.** There is no
  command for it. The steps and the brand's colours are fixed, the layout
  is not, so look at every picture.
- **Numbers in names decide what belongs together.** A picture or video
  that somebody saved without its lesson's number is compared only with its
  own captions, and a picture with nothing.
- **The check knows numbers, not truth.** It reports a number that is not
  said in the video or the document. Whether a sentence promises too much
  is for the reader.
- **Limits change.** They were read on the platforms' own pages on
  2026-12-27 and 28 where such a page gives one; the reference files name
  the source of each. Bluesky's, Reddit's and TikTok's pages could not be
  read. What X and WhatsApp call their label for AI content is known only
  from other websites.
- **Search words show what people type, not how many do.** The address
  behind `search_words.py` is public, but nobody promises that it stays.
- **Cutting out the presenter needs a Mac** (macOS 14 or later with
  Apple's command line tools). Elsewhere the picture shows them in a frame.
- **Older files.** What was finished before the skill had this step counts
  as due, unless its texts lie beside it or `visibility.since` names a
  later day or time.

## Spending guard

- **The guard trusts a recorded yes.** It checks that a yes was recorded
  in this session for this exact request; it cannot check that the user
  typed it. Recording a yes the user did not give breaks the skills' hard
  rules, and no check against the conversation transcript is built.
- **Where it runs.** An installed plugin registers the guard for every
  HeyGen call while the plugin is enabled. A linked copy (a symlink in
  `~/.claude/skills/`, as on the development machine) registers it only
  after one of the three skills is invoked, and again after `/clear` or
  `/resume`. Adding the hook to `~/.claude/settings.json` closes that gap.
- **A hook that times out does not block** on Claude Code before 2.1.295
  (the installed version is 2.1.94). A guard that fails or a missing
  `python3` does block (exit 2).
- **The video skill on its own cannot render any more.** A ledger run
  outside a TheGradVault workspace follows the workspace in use, and with
  none, every render is refused. The December 2026 run folder is outside
  any workspace.
- **The per-session cap counts calls by Claude Code session id**; a new
  session starts a new count. The machine-wide spend log still stops the
  same approved request from going out more often than it was approved.

## Operations

- **A crash between writing a file and recording it** leaves a file whose
  hash the manifest does not know, so `stale` reports it as edited by hand.
  Rebuild it with `--force` (the copy is kept beside it).
- **A long `ingest` holds the workspace lock** for the whole scan. Other
  commands wait 30 s (`GRADVAULT_LOCK_TIMEOUT_S`) and then stop with a
  clear message, changing nothing.

## Documents

- **The logo shows who made a file; it doesn't protect it.** Anyone can
  delete it from a Word file or a deck. Spreadsheets (the item bank) don't
  have it.
- **How strong the pale logo looks depends on the screen.** Word shows
  everything in a page's header paler on the screen than on paper; the
  skill evens that out by about a third, but the two are not identical.
- **Graphviz diagrams use Helvetica**, not the brand font.
- **A module handbook's PDF footer lists every lesson and version on one
  line.** With about eight or more lessons it runs into the page number;
  check it in the preview.
- **A circle has room for fewer steps than a process.** With a short line
  under each step: 8 on a slide, 5 full screen in a video and 4 beside the
  presenter. Slides and videos report one that does not fit. A Word or PDF
  file does not: above 6 steps its small text falls under 8 pt. Use a step
  diagram instead.
- **Source numbers are not shown beside every item.** Guides and handbooks
  show them on sections and on the concept and mistake tables; examples,
  recommendations and FAQ answers have none beside the text, though their
  claims are in the numbered Sources list.
- **Wording against claims is not compared automatically.** The checker
  confirms that every item cites a claim and every quote is in its source;
  whether an item says what its claims say is the independent fact-check's
  and the creator's review.
- **Office rendering differs slightly** between Word, PowerPoint,
  LibreOffice, Pages and Google Docs. Previews are LibreOffice renders.
- **Visual quality is a human check.** Overflow, missing fonts and page
  counts are detected; whether a page looks right is not.

## Tooling

- **`claude plugin eval` and `claude plugin validate --strict` are not in
  the installed Claude Code (2.1.94).** `claude plugin validate` passes; the
  eval cases in `evals/evals.json` have not been run.
- **The full test suite takes about 20 minutes**, mostly FFmpeg composition
  and LibreOffice conversions. Tests needing FFmpeg or LibreOffice are
  skipped where those are missing.
- **The guard hook depends on `python3` being on the PATH.** If the hook
  cannot start, Claude Code reports a hook error; see
  [troubleshooting](troubleshooting.md#the-guard-hook).
