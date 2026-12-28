# Multilingual production

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: guides, slides, quizzes, captions and videos in another language,
made from approved English material, worded consistently through a shared
glossary, and used only after a fluent person has reviewed them.

English (`languages.default`) is always the source. A translation is a copy
of an approved English version in which **only the wording changes**.

## Rules

- **Only enabled languages.** A language is used only if the user added it
  to `languages.enabled` in `gradvault.toml`. Never add one on your own.
- **Wording only.** Ids, claim references, objectives, answers, layouts,
  timings and every other non-text value stay identical to the source
  (`translate check` compares them). **Source quotes stay in English**,
  word for word, so every translated claim still traces to the same lines
  of a source. The guides show those quotes in their Sources appendix.
- **Nothing new.** Translate what the source says. Add no fact, example,
  softening or emphasis, and drop nothing. Numbers stay numbers, and names
  on the do-not-translate list stay exactly as written (the brand,
  programs, people).
- **A fluent person approves, never Claude.** A draft you write is
  machine-drafted. `--reviewer` must name the fluent person who reviewed it,
  and `--note` carries the user's own words. Names that are an assistant, a
  translation engine or a placeholder ("Claude", "AI", "GPT-4", "DeepL",
  "Google Translate", "TBD", "Reviewer") are refused, as are names that mix
  writing systems; a real name such as "Claude Dubois" is fine. When the
  user lists reviewers for a language under `[languages.reviewers]` in
  `gradvault.toml` (`fr = ["Amina Bello"]`), only those names are accepted
  for it. Only the user adds a name there. Until approval, the draft needs
  fluent review and nothing is built from it. Never describe a draft as
  reviewed.
- **Saved revisions never change.** `lessons/<id>/<source version>/<lang>/rR.json`
  (with `assessments/`, `storyboards/` or `captions/` in the path as
  needed) is immutable. A fix is a new revision and needs a new approval.
  Editing a saved file by hand makes every build from it refuse.
- **HeyGen claims.** Say HeyGen can do something in a language only when
  [capabilities.md](../references/capabilities.md) and
  `translate languages` list it, and re-check with
  `get_video_voice_capabilities` or `list_video_translation_languages`
  before a request. The recorded lists date from 2026-12-23.

## What each language can get

`gv.py translate languages` lists the routes per enabled language, from
HeyGen's lists as recorded on 2026-12-23:

| Route | Needs | Who writes the words |
|---|---|---|
| Documents, slides and assessments | approved lesson translation, plus the assessment translation for quizzes, plus approved labels | Claude drafts; a fluent person reviews |
| Translated captions on the English video | the current English final video, and an approved captions translation | Claude drafts; a fluent person reviews |
| The video in the language, in the user's own voice: a voice and a short render, or one long render when the presenter is on screen throughout | an approved storyboard translation; the language must have the `heygen_voice` engine (39 languages, including fr, es, pt, de, ar, hi and zh) | Claude drafts; a fluent person reviews |
| Dubbing the English presenter render (HeyGen video translation with voice preservation and lip-sync) | a presenter who is on screen throughout (a render of the beginning and the end only is refused); the language on the plan's dubbing list (30 on Free), and the render uploaded to HeyGen as an asset | **HeyGen** translates; a fluent person must check the result |

Yoruba, Hausa, Igbo and Swahili have no `heygen_voice` voice. Yoruba and
Swahili list other engines (ElevenLabs, Fish), Hausa lists ElevenLabs, and
Igbo lists none. Only `heygen_voice` is known to speak with the user's
cloned voice: another engine is not verified to sound like them, so it is
never called "your voice", and using one is the user's choice
(`video.voice_engine`), after they have heard a sample. So for these
languages, offer documents and captions, and say why. Dubbing into Yoruba, Hausa or Igbo is
not on HeyGen's list. Swahili (Kenya, Tanzania) and English (Nigeria)
appear only on paid plans, and this skill never changes the subscription.

## Steps

### 1. Prepare the language

1. The user adds the language to `languages.enabled`.
2. `gv.py translate languages` shows its routes, its script, whether it is
   written right to left, and whether this machine has a font for it.
   Report any missing font before building PDFs or slides.

### 2. Glossary

The glossary (`glossary/terminology.json`) holds the curriculum's terms and
a do-not-translate list (the brand is added automatically).

1. `gv.py glossary sync` adds each approved lesson's `glossary_terms` and
   key concepts, and links terms to lessons. It never removes a term.
2. Add each term's translation under `translations.<lang>`: `text`, any
   accepted `variants` (plurals, inflections), and a `note`.
   `gv.py glossary validate` checks the file.
3. Show the terms to the fluent reviewer (`gv.py glossary show --lang xx`).
   Record their approval with
   `gv.py glossary approve --lang xx --terms T001,T002 --reviewer "<name>" --note "<user's words>"`,
   or use `--all` in place of `--terms`.
4. Translations then must use approved terms (an error otherwise). Proposed
   terms are warnings. A term approved later makes earlier translations
   that break it outdated. Terms match as whole words, whatever the case,
   accent encoding or apostrophe (’ or '), so list inflected forms as
   `variants`.
5. An approved term stays approved in the manifest. Editing its
   translation in the file does not change what is enforced: the approved
   wording is required until the reviewer approves the new one. Renaming
   or removing an approved term is an error (`glossary validate`); add a
   new term instead.

### 3. Interface labels

Headings like "Sources", "Objectives" and "line 5" come from labels.

1. `gv.py translate new labels --lang xx` writes `glossary/labels.xx.json`
   from the English labels. Translate every value, and keep the
   `{placeholders}`.
2. `gv.py translate check glossary/labels.xx.json`, then the fluent
   reviewer approves it:
   `gv.py translate approve labels --lang xx --reviewer "<name>" --note "<user's words>"`.
3. Any edit after approval blocks builds until it is approved again.

### 4. Translate a lesson, assessment or storyboard

Translate in this order: lesson, then assessment and storyboard, because
each is built against the approved lesson translation.

1. `gv.py translate new lesson L-xx-yy --lang xx` writes
   `lessons/L-xx-yy/translations/xx/lesson-draft.json`, a copy of the
   approved English version. Use `assessment` or `storyboard` in place of
   `lesson` for the others.
2. Translate the text fields in place. Leave everything else, including
   every `quote`, as it is. For storyboards:
   - each scene's narration starts and ends a sentence;
   - the brand is written as it is spoken;
   - the presenter's words stay under `video.max_seconds` (all the words,
     when the presenter is on screen throughout). Many languages run
     longer than English, so tighten the wording rather than cut meaning;
   - `presenter` stays as it is in the English storyboard.
3. `gv.py translate check <file>` reports ERRORs and WARNs. Fix every error.
   Read each warning and fix it or explain it to the reviewer. Among the
   checks: every number survives, by value (1.5 and 1,5 are the same; so
   are Arabic-Indic digits), and a changed count in words ("three" became
   "deux") is a warning for French, Spanish, Portuguese, Italian and
   German; text that still reads as English is a warning, and an error
   when much of the translation does; Chinese, Japanese, Korean and Thai
   narration is timed by characters, not words.
4. `gv.py translate save <file> --note "<what changed>"` writes revision R
   and a bilingual review sheet (`rR.review.md`): source and translation
   side by side, with the warnings and glossary terms used.
5. **Fluent review.** Give the user the review sheet for their reviewer.
   Record the outcome in the user's words:
   `gv.py translate approve lesson L-xx-yy --lang xx --reviewer "<name>" --note "<their words>"`,
   or `translate request-changes … --note "<their words>"`. A revision with
   changes requested stays on file. Save the fixed text as a new
   revision.

### 5. Build in the language

The builders take `--lang`. They refuse until the lesson translation, any
assessment translation and the labels are approved and current:

```bash
gv.py docs build L-xx-yy --lang xx [--preview]
gv.py slides build L-xx-yy --lang xx [--preview]
gv.py assess build L-xx-yy --lang xx [--preview]
```

Files go to `deliverables/<id>/<lang>/`, and previews to
`reports/previews/<file>-<lang>-<ext>/`. **Look at every preview**:

- accents and special letters;
- text that runs longer than in English (the slide QA flags overflow);
- for right-to-left and non-Latin scripts, layout and line breaks. These
  are human checks; no automated check proves them.

Arabic, Hebrew, Persian and Urdu files are laid out right to left
automatically: paragraphs, tables, page direction, speaker notes and
diagram flow. On slides, decorative shapes (the title rule, callout bars)
keep their places; say so to the reviewer. Text with combining accents
(Yoruba ẹ̀ and ọ́, for example) and scripts that need shaping are sent to
LibreOffice for PDFs, so those need LibreOffice installed.

A title the next or previous lesson shows comes from its approved
translation, otherwise the English title stays.

### 6. Video in the language

**Translated captions** (any enabled language):

1. Compose the English final first (`video compose L-xx-yy --final`).
2. `gv.py translate new captions L-xx-yy --lang xx` copies the cues of its
   sidecar SRT. Translate each cue, keeping the count and timings.
   Aim for ≤ 42 characters a line and ≤ 20 characters a second; the check
   warns past those.
3. Check, save, and have the fluent reviewer approve it, as in step 4.
4. `gv.py video subtitles L-xx-yy --lang xx` writes the SRT deliverable.
   `--burn` also writes `…subtitled.mp4`, the English video with the
   translated captions burned in. The narration and slides stay in
   English.

**A new render in the user's own voice** (route a):

1. Translate and approve the storyboard (step 4). `video compose
   L-xx-yy --lang xx --stand-in` gives a review cut before any spend.
2. `gv.py video request L-xx-yy --lang xx` writes a request with the same
   avatar look and voice, the translated narration, and its own ledger
   job. It refuses a language with no `heygen_voice` voice.
3. From here the render follows [video.md](video.md) exactly: the quote,
   the user's yes in this session, the video skill's render steps, and
   then `video compose L-xx-yy --lang xx --final`.
4. After the render, the fluent reviewer also listens to it, because
   pronunciation is not checked by any script.

**Dubbing the English render** (route b, HeyGen translates):

1. Uploading the English render to HeyGen (`create_asset_upload`) is its
   own outward action, and it needs the user's yes.
2. `gv.py video dub L-xx-yy --lang xx --asset-id <id>` (or `--url` with a
   public https link). Use `--dub-language "<HeyGen's exact name>"` for a
   regional variant, `--mode precision` only if the user asks, and
   `--heygen-glossary <id>` if the user made a HeyGen brand glossary. The
   command checks the language against the recorded plan list. It
   registers one ledger job, writes the `create_video_translation`
   request, and prints a quote. The guard applies exactly as for a render.
3. **Say plainly**: HeyGen writes this translation itself, so the glossary
   and the fluent review of the text do not apply to it. A fluent person
   must review the dubbed speech before it is used. The dubbed file
   contains only the presenter render: the slides, cards and captions of
   the composed video are not in it.
4. Downloading and composing a dubbed render is not built yet. Hand the
   downloaded file to the user as it is.

### 7. Its visibility pack

A video or a set of documents in another language is an item of its own. It
gets its own pack in that language, without being asked, like the English
one ([how](../../gradvault-social-media-visibility/references/pack.md#in-another-language)).
Its title, texts and posts are drafts until a fluent person has read them.
Say so in the hand-off, and never call them reviewed yourself.

## Outdated translations

`gv.py translate status` lists every translation with its reviewer, and
gives the reason when one is outdated:

- a newer English version was approved;
- the English source itself went stale (a changed source file);
- the English video was rebuilt, so its captions changed;
- a glossary term approved since is not used.

An outdated translation blocks builds in that language, and files built
from it show as outdated in `gv.py deliverables list`. Translate the
changed parts again from `translate new`, then save and approve.

## Hand-off

Report, per language:

- what is approved, and by whom;
- what is drafted but waiting for fluent review;
- what is outdated, and why;
- the files built, their QA results, and their visibility texts (drafts until
  a fluent person has read them);
- what you saw in the previews.

Say which checks were automated (structure, numbers, names, glossary,
placeholders, length, script, caption pace) and which still need a person:
- meaning;
- tone;
- cultural fit;
- pronunciation;
- right-to-left layout.

State that no HeyGen request was sent unless the user approved one in this
session.
