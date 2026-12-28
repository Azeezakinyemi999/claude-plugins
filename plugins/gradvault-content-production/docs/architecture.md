# Architecture

How the `gradvault-content-production` plugin is put together, and why.
For what each part can do and how well it is tested, see
[capability-matrix.md](capability-matrix.md).

## The idea in one paragraph

Every resource (guide, checklist, worksheet, FAQ, reference sheet,
template, handbook, deck, quiz, storyboard, translation, captions, video)
is built from one **approved, versioned master lesson**, and every factual
claim in that lesson cites a verbatim quote from a registered source. A
manifest of content hashes links source → lesson version → resource, so the
system can say exactly what is outdated when anything upstream changes,
rebuild only that, and never do the same paid work twice. Claude does the
work that needs judgement (reading sources, writing lessons, drafting
translations); deterministic scripts do the work that must be exact
(validation, hashing, rendering, gating spend). People make every decision
that matters: approvals, contradictions, fluent review, sign-off.

## Packaging

One plugin, three skills:

| Skill | Role |
|---|---|
| `gradvault-content-production` | The coordinator. Routes the 19 modes, holds the engine (`scripts/gvlib/`, CLI `scripts/gv.py`), the schemas, the workflows and the HeyGen guard hook. |
| `gradvault-video-production` | Renders presenter videos with the creator's own avatar and voice. Keeps its own job ledger (`scripts/ledger.py`) and the HeyGen request builders (`scripts/providers/heygen.py`). Its original single-video workflow is unchanged. |
| `gradvault-social-media-visibility` | The last step after both: title, picture, texts and posts for everything finished. Holds the writing rules and the search helper (`scripts/search_words.py`); its engine is in `gvlib/`. |

They share one plugin so the guard hook and the ledger rules sit beside
all of them. Each skill's frontmatter registers the same PreToolUse hook on
`mcp__heygen__.*`, and the same Stop hook (`visibility_due.py`).

## Layers

```text
SKILL.md + workflows/*.md        what Claude does, step by step, per mode
        │
scripts/gv.py → gvlib/commands/  one CLI, one command group per area
        │
gvlib/ (domain)                  registry, curriculum, coverage, lesson, assess, storyboard,
        │                        translation, glossary, documents, slides, video, visibility,
        │                        social, ops, qa
        │
gvlib/ (renderers)               docx_render, pdf_render, pptx_render, diagrams, compose (ffmpeg),
        │                        visual (thumbnails, pictures for posts), upright (clips),
        │                        swipe (slides to swipe, questions)
        │
gvlib/ (state and safety)        manifest, jsonio, config, approvals, gate, policy, ledger_gate
        │
scripts/hooks/heygen_guard.py    PreToolUse hook: every HeyGen call passes through it
scripts/hooks/visibility_due.py  Stop hook: asks once for what was finished and forgotten
```

The domain modules never call HeyGen. Scripts cannot call MCP tools;
Claude does, and only after the guard allows it. Scripts build the exact
request, record the approval and update the ledger.

## Workspace

A private folder outside any public repository, created with `gv.py init`.

```text
<workspace>/
  gradvault.toml                 preferences: brand, languages, video, documents, spend
  .gradvault/                    machine state (never edited by hand)
    manifest.json                the production manifest (atomic writes, file lock)
    manifest.prev.json           the manifest before the last change
    approvals.json               paid-call approvals: words, quote, request hash, session
    events.jsonl                 append-only log of every state change
    requests/                    exact HeyGen request files, hashed
    extracted/                   text extracted from sources
  sources/                       registered material (originals elsewhere are only read)
  curriculum/                    approved curriculum versions, coverage, roadmap
  lessons/<L-id>/vN/             master lesson versions; assessments/, storyboards/,
                                 translations/, captions/ beside them
  glossary/                      terminology.json, labels.<lang>.json
  deliverables/<L-id>/<lang>/    built files; module handbooks under deliverables/<M-id>/
  videos/<L-id>-sN[-lang]/       render runs (the video skill's run folders and ledgers)
  recordings/                    the creator's own screen recordings (never generated)
  visibility/                    one pack for each finished item: search words, titles, texts, posts;
                                 social/ holds the plan of each video's folders to post from
  Ready to post/                 finished videos and pictures under clear names, with their texts
                                 (visibility.folder; another name is fine)
  Social media/                  folders to post from: page, topic, post (visibility.social.folder)
  reports/                       inventory, coverage, gaps, plan, previews, qa, video frames
```

## The manifest

`.gradvault/manifest.json` records:

- the phase and its history (each move with the user's words);
- sources with their hashes, versions and status;
- the curriculum versions and approval;
- lesson versions with their hash, source versions used and approval;
- assessments, storyboards and translations, each with the lesson version
  it was made from and its approval (translations also record the fluent
  reviewer);
- every deliverable: kind, family, language, format, path, sha256, the
  hash of its inputs, the lesson version, generator version, automated QA
  result, the human sign-off bound to the file's hash, publication status
  (always "not published" unless the user records otherwise) and a history
  of earlier builds;
- render jobs as pointers into the video ledger (run folder and job key),
  plus measured costs;
- QA runs.

Every write goes through `Workspace.transaction()`: it takes a file lock,
checks the consistency rules (`manifest.invariants`) and replaces the file
atomically, keeping the previous copy. A refused write leaves the file
unchanged.

## Outdated detection and rebuilds

Each deliverable records the hash of everything it was built from: the
lesson version, assessment or storyboard version, translation revision,
glossary terms used, label set, brand settings and generator version. A
deliverable is **current**, **outdated** (an input changed), **missing**
or **modified** (edited by hand). `gv.py stale` lists everything outdated
across lessons, assessments, storyboards, translations and files, each with
its reasons. `gv.py update` rebuilds only files whose inputs are all
approved and current, in dependency order (documents and decks, then video
finals, then captions and subtitled copies). It never rebuilds over a hand
edit without `--force`, and then keeps the edited copy. Anything needing a
decision is listed, not done.

## Spending control (defence in depth)

1. **Rules** in the SKILL.md files: ask first, with a quote naming what a
   call makes and uses.
2. **Phases**: development → onboarding → gathering → readiness →
   production. Paid calls exist only in production; each move records the
   user's words, and entering production records the session. A video
   ledger run follows the phase of the workspace it lives in (found by its
   path, symlinks not followed); a run outside any workspace follows the
   workspace in use, and with none it is refused.
3. **Approvals**: `gv.py approve` (or the ledger's `approve --request
   --session`) binds the user's words to the sha256 of the exact request
   and to the current session id. One approval allows one submission, for
   12 hours. Approving the same request again after it was used needs
   `--again REASON`. The ledger also checks that the request makes exactly
   the registered job (tool, look, voice, aspect, frozen script, dub
   language and mode).
4. **Guard hook**: every HeyGen MCP call (any server name containing
   "heygen", any case) goes through `heygen_guard.py`. It is registered by
   the plugin itself (`hooks/hooks.json`, active while the plugin is
   enabled) and in each skill's frontmatter. Read-only tools are allowed;
   the paid tools the skills use (avatar render, studio render, voice alone,
   new looks for the user's own avatar, translation, asset upload
   and its completion) are allowed only as above; every other HeyGen tool,
   including any tool HeyGen adds later, is refused. A guard that crashes,
   or a missing `python3`, refuses the call (exit 2).
5. **Spend log**: a machine-wide `spend-log.jsonl` in the config folder
   records every paid call the guard let through, under one lock. It makes
   two copies of the guard agree on one call (by tool call id), caps paid
   calls per session (`spend.max_paid_calls_per_session`, default 3), and
   never lets a request through more often than it was approved, even if a
   ledger or workspace is copied or restored from a backup.
6. **Ledger**: one submission per job. `submitting` or `unknown` jobs must
   be reconciled with `lookup_videos` (`ledger.py reconcile`) before
   anything else; a new yes for them is accepted only after two not-found
   lookups a minute apart. Status polling never submits; a failed job needs
   a new yes, except HeyGen's documented single re-create after "Voice
   engine not supported", which may change only the voice engine.

## Video design

A new video uses **one voice recording** for the whole narration and **one
short avatar render** for the beginning and the end, because a render is
paid by the second (`presenter: "ends"`). `voiceover.py` finds every scene
in the voice by the times of its words and in the render by its captions,
looks for the rest between two scenes in the sound itself, and gives
`compose.py` one piece of sound per scene, with even rests and the same
loudness. With `presenter: "throughout"` (and in storyboards from before
2026-12-27) one render speaks the whole narration, and scene cuts come
from its caption timings, snapped to sentence starts. Layouts are
composed locally with ffmpeg from the storyboard: full-screen avatar,
avatar beside slides, slides with narration, picture-in-picture, diagram,
section cards, and the creator's own recordings. Captions and the logo are
put on locally. Slides, diagrams and cards are laid out again for the part of the
frame the presenter leaves free, above the captions (`pages.py`, with the
deck's own slide model and renderer), so the storyboard check can report
hidden or tiny text before anything is rendered. HeyGen's native multi-scene
(studio) requests can be built from the same storyboard, with the presenter
throughout, but are mock-tested only.

## Logo

`watermark.py` places `brand.logo` everywhere: pale in the header of a Word
file, first on every PDF page, on the slide master of a deck, and as a small
plate in the last step of a video. The settings and the picture's hash are
part of what a file was built from, so a new logo makes it outdated. A kind
in `watermark.not_on` is built without it.

## Visibility

`visibility.py` lists what is finished: composed videos, the video skill's
own runs, the documents of a lesson as one item, and whatever lies in the
folders named in `[visibility]`. Each item has a **basis**, a hash of what
it says (the words and times of the captions, the lesson versions, the
words of a document, the pixels of a picture). A pack belongs to that
basis. So a new logo asks for no new pack, and a new sentence does.

A video or a picture that somebody only saved in a folder has no record. Its
lesson is found from the number in its name (`visibility.name`), its captions
from the same number and the length. The texts beside it count as its own only
when no other item can have them; when that isn't clear, it is asked about.

The list is read in four places, so the step does not depend on anyone
remembering it: the commands that finish something print what comes next,
`status` and `qa run` name what still waits, and a Stop hook asks once
before a turn ends. The hook is registered in the skills' frontmatter and
not in `hooks/hooks.json`, because there it would run at the end of every
turn of every conversation.

`visibility_rules.py` checks a pack (plain data in, errors and warnings
out) and writes the texts; `visual.py` draws the pictures with Pillow, and
`tools/person.swift` finds faces and outlines on a Mac. Everything is made
in a temporary folder first. Then nothing a person changed or put there is
replaced. None of these files can reach the internet, and a test keeps it
that way.

`social.py` fills the folders to post from. A plan for each video
(`schemas/social.schema.json`) holds every word, the parts to cut and what
each slide shows, and is checked with the same rules as a pack. `upright.py`
cuts the clips with ffmpeg: it takes a part of the wide picture, the
presenter's own clip and the captions, and lays them out anew for a phone,
between the places an app covers with its buttons. `swipe.py` draws the
slides and questions with Pillow. Each file's hash is kept in
`visibility/social/<item>.files.json`, so a file the user changed is known,
and one that is no longer needed goes away. A clip is cut again only when its
part of the plan, the video or the brand changed.

## Multilingual design

English is the source. A translation is a revision (`rN.json`) of an
approved English version in which only the wording changes; `translate
check` compares every non-text value, numbers, names, glossary terms,
placeholders and length. A named fluent person approves it, never Claude.
Documents, decks and quizzes use the same renderers (right-to-left layout
for Arabic-script languages; scripts with combining marks go through
LibreOffice for correct PDF shaping). Video has three routes: translated
captions on the English video, a new render in the language with the
creator's own voice (only where HeyGen lists `heygen_voice`), or HeyGen
dubbing (only languages on the plan's list).

## Deviations from the approved proposal

| Proposal | Built | Why |
|---|---|---|
| `storyboard.py`, `compose.py`, `timing.py` in the video skill | in `gvlib/` of the content skill | they need the manifest and the lesson model; the video skill stays provider-focused |
| Schemas for registry, manifest and approvals | consistency rules in code (`manifest.invariants`) and the QA run | these files are machine-written only; schemas cover every file Claude or a person writes, plus the QA report |
| Venv in `${CLAUDE_PLUGIN_DATA}` | `~/.cache/gradvault-content-production/venv` | the local link install has no plugin data folder; `doctor` reports where it is |
| `claude plugin validate --strict`, `claude plugin eval` | `claude plugin validate` passes; eval cases written in `evals/evals.json` but not run | the installed Claude Code (2.1.94) has no `--strict` flag or `plugin eval` command |
| Transcription (faster-whisper), yt-dlp, Noto fonts | not installed | needed only when real audio, YouTube captions or non-Latin PDFs are requested; each is detected and reported |
| Guard hook in the skills' frontmatter | also in the plugin's `hooks/hooks.json`, with `onFailure: "block"` | frontmatter hooks run only after a skill is invoked; the plugin hook covers every HeyGen call while the plugin is enabled (`onFailure` takes effect from Claude Code 2.1.295) |
| The video skill usable on its own for renders | a render needs a TheGradVault workspace in production (the run's own, or the one in use) | one phase rule for every paid call; the review found a standalone run could spend outside any phase |
| Vertical (9:16) layouts | composed, labelled implemented, not verified | a review cut showed layout defects; 16:9 is the verified format |
