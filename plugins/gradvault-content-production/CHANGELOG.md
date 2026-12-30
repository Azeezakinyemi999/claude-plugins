# Changelog

## Unreleased (2026-12-25 to 2026-12-29)

- **Folders to post from.** Name your pages in `[visibility.social.pages]`,
  and every finished wide video gets a folder on each of them, with one
  folder for each post: upright clips with captions and a cover, slides to
  swipe (a PDF for LinkedIn), a story, a poll or quiz, the full video, and the
  text to paste. `START HERE.txt` has the order. Everything comes from one
  plan for each video, checked against what is said in it. Nothing is posted.
  New: `gv.py social`, `references/social-folders.md` in the visibility skill.
  The user asked for this on 2026-12-27.
- **YouTube is in those folders too.** With `youtube` in
  `[visibility.social.pages]`, every full video gets a folder with the video,
  its picture, its captions and one file for each text. It says whether the
  video is on YouTube already, so nobody uploads it twice, and
  `0 - All videos and links.txt` has every title and address. The user asked
  for everything in one place on 2026-12-28.
- Corrected: a video that was built here got no folders, because its picture
  was looked for beside the build and not beside the finished copy. Its file
  now has the clear name in the folders too. The folders are due again when a
  page is added or its folder is renamed, and when the pack gets another
  picture or title. Every text in them can be read by whoever gets a copy.
- Corrected: `visibility check` and `social check` said OK when a file that a
  picture or a clip is made from wasn't there, and only `build` noticed. They
  name it now. And what a pack's picture shows (`picture.alt`) was checked but
  never written down, so nobody could paste it. It stands above the posts in
  the text file now, for documents and for videos. Both came up while the
  document sets of 19 lessons got their packs.
- New in the visibility skill: what each page asks for when content was made
  with AI (`references/accounts.md`), with the sources.
- Corrected while the first 26 videos were made: a clip that began with a
  drawn card lost all captions after it, without a message; a name such as
  "School A" could be split between two captions or two lines; a card could
  lie on the presenter's hat on a cover; on a slide, the tail of a very
  large "y" came too close to the line below it; a note named the presenter
  in clips where only the voice is heard; the alt texts left out the numbers
  and signs before a row ("12 people" was "people"), so those numbers
  weren't checked either, and read a table without saying which column a
  cell belongs to; and the text behind the pictures of a PDF had question
  marks where the quotation marks were. A clip whose captions end too early
  is now an error.
- **New skill, gradvault-social-media-visibility: everything finished gets
  what makes people find it, without being asked.** For a video: the words
  people search for, a title and two others, a thumbnail and an upright
  picture, the description with chapters, tags, hashtags, a comment to pin,
  the parts to cut into clips, one post for each of the creator's pages, and
  the settings to choose. Pictures get alt texts and posts. The documents of
  a lesson get one pack together, with texts for their page. Every pack is
  checked against what the item says and against each page's limits. It never
  publishes. New: `gv.py visibility`, `[visibility]` in `gradvault.toml`.
  Built from the creator's own visibility checklist, at the user's request on
  2026-12-27.
- How it starts by itself: `docs build`, `slides build`, `assess build`,
  `video compose --final`, `logo video`, `update`, `module` and `batch` say
  what comes next; `gv.py status` and `gv.py qa run` list what still waits;
  and a hook in the header of each skill asks once before Claude ends a turn,
  for example about a picture no command made. `visibility.automatic = false`
  turns it off.
- New mode: a picture for a post, from an approved lesson
  (`workflows/pictures.md`).
- Corrected after two trials with a fresh Claude and the full test run,
  before anybody used it: a module's handbook stopped `qa run`; a second
  picture or a Short of the same lesson was skipped, because its texts
  seemed to be there; a Short could get the captions of its long video; a
  picture called "... - cover" was never listed; a clip could cut into a
  word (times now go to a tenth of a second); a description could name a
  next video that nobody can open; open points were not shown to anybody;
  and a picture without a person left a third of its space empty.
- Settings: `brand.ai_disclosure` no longer makes finished files outdated when
  it changes. It stands in the texts for an upload, not in the files. Records
  made before stay valid.
- **Videos: the presenter is on screen only at the beginning and the end**,
  and their own voice carries the middle. This is the default for new videos
  (`video.presenter = "ends"`; `"throughout"` is the old way). A video now
  takes two orders, a voice for the whole narration and a short render, each
  with its own approval. New: `gv.py video voice`, `heygen.py speech`, the
  storyboard field `presenter`. The whole lesson can be heard with the real
  voice before the render is paid for, and a change in the middle needs a
  new voice only. Every cut is checked for words that are heard more than
  20 ms too early or too late. A trial with a real voice and clip had the
  voice up to 72 ms before the pictures; the sound of each scene is now
  cut to the sample. Storyboards without the field, and finished videos,
  stay as they are. The user asked for this on 2026-12-27.
- **The brand's logo is placed everywhere**: pale behind the text of every
  Word and PDF page and every slide, and small in the top right corner of
  every video (`[brand] logo`, `[watermark]`, `gv.py logo check`). A file a
  student sends on under their own name (`watermark.not_on`, by default
  templates) has none. `gv.py logo video` puts it on a video that is already
  finished. A new logo makes the files that carry it outdated. The user asked
  for this on 2026-12-27.
- Fix: `video compose` no longer stops with an error of its own when only a
  review cut was recorded for a storyboard, and a new storyboard version with
  the same spoken words can use the earlier version's render. Before, it was
  reported as a duplicate but could not be composed.
- Videos: slides, diagrams and cards are laid out for the part of the frame
  the presenter leaves free, above the captions. Before, a card beside the
  presenter ran behind them, a deck slide was shrunk to about 60% of its
  width, the last lines of a full-screen slide sat under the captions, and
  the checks reported nothing. `storyboard validate` and every cut now
  refuse hidden or split text and warn about text too small for a phone.
  Slides and diagrams in videos are drawn with LibreOffice and Poppler
  (diagrams used Graphviz before). Comparison diagrams now work in videos.
- Videos: in a 16:9 frame, captions are centred in the space beside the
  presenter. Before, they ran onto the side panel or the corner window.
- Videos: a caption of two lines sits on one even box. Before, each line had
  its own see-through box, and the two overlapped in a darker strip. The
  size and place of the words are the same.
- Videos: captions show the brand as it is written ("TheGradVault"), although
  the voice says it as it is spoken ("The Grad Vault"). A name split over two
  captions goes whole into the first. `video compose` takes both names from
  `gradvault.toml`; `burn_captions.py` takes `--name-spoken` and
  `--name-written`. Before, captions repeated the spoken form. The user asked
  for this on 2026-12-25.
- Slides: step diagrams use as many rows as readable text needs, instead of
  a thin strip; no word is split and no arrow crosses a box. Long examples
  continue on more slides instead of overflowing, and cards that fit are no
  longer reported as overflowing.
- Slides: an example that continues on more slides keeps a list, and a
  closing and the name under it, on one slide when they fit there, and fills
  its slides evenly. Before, each slide was filled in turn: in one deck a
  slide held only "[Your name]", and question 3 came a slide after questions
  1 and 2. The words are the same. The user asked for this on 2026-12-25.
- Word and PDF files: diagrams have at most three boxes side by side, so a
  long process is drawn in rows and a wide tree grows sideways. Before, the
  small text of a five-step diagram was about 5 pt on the page, and in Word
  a tall diagram could run off it. `gv.py docs build` rebuilds files made
  before this change; as with decks, `gv.py stale` does not list them.
- **Decks built before this change:** `gv.py stale` does not list them, but
  `gv.py slides build L-xx-yy` rebuilds one instead of skipping it. Slide
  numbers can differ afterwards, so check the numbers in any storyboard that
  shows slides; `storyboard validate` and `video compose` refuse a deck
  whose slides no longer match.
- Guard: Look Packs for the user's own avatar (`create_look_pack_looks`) move
  from always refused to gated. They need the production phase and an approval
  for the exact request, once per yes, like a render. The user asked for this
  on 2026-12-25.
- Guard: adding an uploaded photo as a look (`create_photo_avatar`) moves from
  always refused to gated, at the user's request on 2026-12-25. It must name an
  avatar the user already has and use an uploaded picture, so it can't start a
  new identity. Every other avatar, look and voice tool is still refused.
- Guard: voice-only narration (`create_speech_without_player`) moves from
  always refused to gated, at the user's request on 2026-12-27, for videos
  without a presenter. It needs the production phase and an approval for the
  exact request, once per yes, and must use the `voice_id` in
  `gradvault.toml`. `create_speech` is still refused: its player has a
  Regenerate button that pays again without a new yes.
- Guard fix: on a Python older than 3.11 (a Mac's own Python is 3.9) the hook
  could not read `gradvault.toml` and silently used 3 as the limit of paid
  calls per session. It now follows `spend.max_paid_calls_per_session`, and
  allows no paid call when that limit cannot be read.
- Five small fixes, found in the trials of 2026-12-27:
  - `lesson show` prints the version's status from the manifest. Before, an
    approved version was shown as a draft.
  - `lesson validate` takes a lesson id as well as a file. It checks the
    saved version (`--version`, else the current one), or the draft when
    nothing is saved yet, and says which. `lesson save` says that it needs a
    file.
  - The warning that a scene "starts mid-caption" names the second in the
    video, the same moment in the render's captions, and the nearest caption
    start.
  - `gv.py -h` names the real actions of `config`: show or validate.
  - The scripts and hooks no longer leave `__pycache__` folders in the skill
    folders.

## 0.2.0 (2026-12-23)

The plugin becomes **gradvault-content-production** and holds two skills:
the new content production skill, and the video skill that was published
on its own as gradvault-video-production 0.1.0. That plugin is replaced by
this one.

### New: gradvault-content-production

- Workspace with five phases (development, onboarding, gathering,
  readiness, production); paid calls only in production; every phase move
  records the user's words.
- Curriculum onboarding, versioned, with roadmap and gathering checklist;
  never starts production.
- Incremental ingestion: new, changed, missing, restored and duplicate
  sources; near-duplicates; dated and time-sensitive lines flagged;
  extraction for txt, md, srt, vtt, html, docx, pptx, pdf, and doc, rtf,
  odt through macOS textutil.
- Inventory, coverage, gaps and production plan, as Markdown and CSV.
- Versioned master lessons: every content item rests on a claim, every
  claim cites `S-id:Lx-Ly` with a verbatim quote (at least 4 words) that
  the checker finds inside those lines; approval only in the user's words;
  outdated when a cited source or its extracted text changes. A build or
  render request refuses when a cited file changed on disk without a new
  ingest.
- Branded Word and PDF guides, checklists, worksheets, FAQs, references,
  templates and module handbooks; editable PowerPoint decks with native
  tables, diagrams and speaker notes; quizzes, answer keys and CSV item
  banks. Every file is read back and checked after it is written: every
  piece of text whole, fonts embedded, slides fitting (wide characters and
  table heights counted), notes checked apart, CSV cells that cannot run
  as formulas.
- Multi-scene video: storyboards, seven layouts composed locally with
  FFmpeg from one avatar render, captions re-timed and burned in, a free
  stand-in review cut before any spend.
- Languages: shared glossary with per-language approval (approved terms
  enforced even after a file edit), translated lessons, assessments,
  storyboards and captions with structure, number (by value, any digits),
  name, whole-word glossary and English-left-in checks, a fluent-human
  review gate with an optional register of reviewers per language,
  right-to-left documents and slides, and two video routes (a new render
  in the user's own voice where HeyGen's `heygen_voice` supports the
  language, or a dub in the matching language), both behind the guard.
  Narration in scripts without spaces is timed by characters.
- Production manifest with hashes: outdated detection (`stale`),
  selective rebuilds in dependency order (`update --only`), complete
  module and batch runs that resume after an interruption, a recovery
  report, QA audits that keep automated and human checks apart, sign-offs
  bound to the reviewed file, the user's own postings recorded, and a cost
  record.
- Guard hook on every HeyGen call, registered by the plugin and by both
  skills: production phase only; approvals bound to the exact request and
  session, one send each, 12 hours; a per-session cap and a machine-wide
  spend log; all publishing, social, subscription, deletion, avatar- and
  voice-creation tools and any unknown HeyGen tool refused; a crashing
  guard or missing Python refuses the call.

### Changed: gradvault-video-production

- Approvals are bound to the exact request file and session
  (`approve --request --session`), and the request must make exactly the
  registered job (look, voice, aspect, frozen script, dub language).
- New `ledger.py reconcile`: an unknown outcome is looked up and recorded;
  a new yes for it is accepted only after two not-found lookups a minute
  apart.
- `retry-engine` needs HeyGen's exact "Voice engine not supported" error,
  the same session as the original yes, and a request that differs only in
  the voice engine.
- Ledger writes are locked; approvals expire after 12 hours; the gate
  blocks when the approval was already used.
- A run outside a TheGradVault workspace can no longer render unless a
  workspace in production is in use.
- An older look that rejects Avatar 6 is reported to the user; a render
  with Avatar III needs a new yes.

### Not verified live

No HeyGen render, studio render or dub was made while building 0.2.0. See
[docs/readiness-checklist.md](docs/readiness-checklist.md).

## 0.1.0 (2026-12-22)

gradvault-video-production, published as its own plugin: concept-explainer
scripts from the creator's material, presenter videos with their HeyGen
avatar and voice, a job ledger, local caption burn-in. Two videos rendered
with it in December 2026.
