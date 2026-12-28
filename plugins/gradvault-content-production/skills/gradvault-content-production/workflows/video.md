# Video production

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: one short teaching video per approved master lesson, presented by
the creator's own HeyGen avatar and voice. The video mixes the avatar
with slides, diagrams, cards and the creator's own screen recordings, and
carries captions that match the words spoken.

**The presenter is on screen at the beginning and the end.** In the middle
their own voice carries on over slides, diagrams, cards and recordings.
This is how every new video is made (`video.presenter = "ends"`), because
HeyGen charges a presenter by the second:

| What HeyGen makes | Measured on the Pro plan, 2026-12-27 |
|---|---|
| the presenter on screen | about 1 credit for every 3 seconds |
| the voice alone, for the whole video | 1 credit, for up to two and a half minutes |

Twelve videos of about two minutes made this way used 9 to 13 credits
each. Lessons with the presenter on screen throughout used 50 to 70.
Prices change: measure them again from the account's balance.

So a video takes two orders: **the voice**, which says the whole
narration, and **the render**, in which the presenter says only the words
of the beginning and the end. Everything else is put together locally
with FFmpeg, at no cost.

## Rules

- Write a storyboard only from an **approved, current** lesson version.
  The narration may say only what that lesson says. Every teaching scene
  names the claims it rests on, and nothing comes from outside the lesson.
- **Never automate a demo.** A screen recording is something the creator
  made and put in `recordings/` themselves. This skill never drives a
  browser, an app or a spreadsheet to make one. If a recording is missing,
  the review cut shows a "recording pending" placeholder, and the final
  video waits for the recording.
- **Never claim a capability HeyGen lacks.** HeyGen's studio scenes fill
  the whole frame and join with hard cuts. Side panels, picture-in-picture
  and transitions are made locally. See [Native composition](#native-composition).
- **One order, one approval.** `video request` writes the exact request
  files, one for the voice and one for the render. The user can say yes to
  both in one answer, but each yes is recorded on its own, against that
  file's hash, in this session. Checking a status never sends anything.
- Saved storyboard versions are never edited. A change is a new version,
  and that version needs a new approval. When a newer lesson version is
  approved, the storyboard is **outdated**, and no request is made from
  it.
- Use the look and voice set in `gradvault.toml` (`video.avatar_look_id`,
  `video.voice_id`), exactly as the user confirmed them. Never swap in
  another avatar or voice.

## When the presenter is seen

A storyboard says it in `presenter`:

- `ends` (the default): the presenter is seen in the first scenes and the
  last ones. Open with layout 2, the title beside them, or layout 1. Close
  with layout 1. Two short scenes at each end are enough: about 10 to 20
  seconds to open and 10 to 15 to close. In between, use layouts 3, 5 and
  6, and 7 without `avatar`.
- `throughout`: every scene is spoken in one render, so the presenter can
  be shown in any of them. Use it only when the user asks to be on screen
  all the time, after telling them what the longer render costs.

`storyboard validate` refuses a presenter in the middle of an `ends`
video, and a new storyboard that doesn't say which way it is. It prints
how many seconds the presenter is on screen, which is what the render is
paid by. Storyboards from before 2026-12-27 don't have the field. They
mean `throughout`, and their finished videos stay as they are.

## Layouts

| # | Layout | Visual | Avatar |
|---|---|---|---|
| 1 | full-screen avatar | `avatar` | fills the frame |
| 2 | avatar beside a slide | `slide`, `diagram` or `card` | a panel, right or left (16:9), bottom or top (9:16) |
| 3 | full-screen slide with narration | `slide` or `card` | not seen; the voice carries on |
| 4 | picture-in-picture | `slide`, `diagram` or `recording` | a rounded window in one corner |
| 5 | full-screen diagram | `diagram` (`D1`, …) | not seen |
| 6 | section card or summary | `card` (title, up to 5 lines) | not seen; may be silent with `hold_seconds` |
| 7 | your recording | `recording` | none, or a corner window when narrated |

`slide` is a slide number in the lesson's current deck, so build the deck
first (`gv.py slides build L-xx-yy`). A recording's `audio` is one of:

- `narration`: the voice speaks over the recording.
- `own`: the recording keeps its own sound. That sound is not
  fact-checked here, so the user vouches for it. The scene has no
  narration and no avatar.
- `mute`: the recording's own sound is dropped. The scene's narration
  plays over it, with no avatar in the picture.

`fit` says what happens when a recording is shorter or longer than its
scene: `freeze`, `loop` or `trim`. `start` and `end` (in seconds) choose
the part of the recording to use. Transitions are `cut`, `fade`,
`fadeblack`, `dissolve`, `wipeleft`, `wiperight`, `slideleft` and
`slideright`, each lasting 0.2–1.5 s. A transition never shortens the
narration; the outgoing scene is held for the overlap.

### Text on screen

Slides, diagrams and cards are laid out again for their place in the
frame. They are never shrunk from the deck. Beside the presenter (2) and
with a corner window (4), they use only the part the presenter leaves
free. The bottom stays empty for captions, which sit in the middle of the
space beside the presenter (16:9). The deck's footer and page number are
left out. The words stay exactly as they are in the deck or card. Drawing
slides and diagrams needs LibreOffice and Poppler.

`storyboard validate` checks this text before anything is rendered, and
every cut checks it again:

- **ERROR**: the text does not fit its place, or a word is wider than its
  box. In a cut this fails the QA.
- **WARN**: the smallest text is under 23 pixels high on a 720p frame,
  which is hard to read on a phone.

Each message says what to do: show the visual full screen, use fewer
words, or split it over two scenes. What fits a 16:9 frame with captions:

| Content | With the presenter (2, 4) | Full screen (3, 5) |
|---|---|---|
| bullets of up to 8 words | 7 | 7 |
| steps with a short line each | 6 | 9 |
| steps with a label only | 9 | 9 |
| a circle of steps with a short line each | 4 | 5 |
| table rows, up to 4 columns, about 20 letters a cell | 5 | 8 |
| table rows, 3 or 4 columns, about 40 letters a cell | 3 | 5 |
| an example to read, such as an email | a short one | yes; a long one continues on the next slide |

### The role of a scene

Each scene also has a `role`. `teach` scenes need `claims`. `framing`
scenes (hook, recap, call to action) may have none, and the validator
lists them for the human fact check.

### The logo

With a logo in the settings (`[brand] logo`, `gv.py logo check`), every
video has it small in the top right corner, on a light plate, from the
first second to the last. The skill puts it there; it takes 176 × 72
pixels of a 1920 × 1080 frame. Headings and labels on slides and cards
keep clear of it by themselves.

- **Recordings:** keep that corner free, or give the scene
  `logo: "top-left"`. `logo: "none"` leaves it out of one scene.
- **The presenter's window** never goes in the logo's corner. The check
  warns about it.
- **A video that is already finished** gets the logo with
  `gv.py logo video <finished.mp4> --out <new.mp4>`. The sound is copied
  untouched and the first file is never changed. `--down 44` moves the
  logo below a label in that corner, and `--hide 72-78.6` leaves it out
  for those seconds. Look at a frame of every kind of scene afterwards.

## Steps

1. `gv.py storyboard new L-xx-yy` writes
   `lessons/L-xx-yy/storyboards/draft.json`. Its scenes are the presenter
   beside the title, one full-screen slide per lesson section (with a
   diagram scene where the section has one) and the presenter again to
   close.
2. **Search words first.** Look up what people type when they have this
   question
   (`python3 <skill>/../gradvault-social-media-visibility/scripts/search_words.py "<phrase>" …`),
   and note a first title. The presenter's first sentence says those words
   and names the problem, without a greeting. Then write each scene's
   `narration` from the lesson, in the creator's
   teaching voice. Use full sentences that end at the scene boundary.
   Write the brand name as it is spoken. Choose the layouts, visuals and
   transitions. The presenter's own scenes are the expensive ones:
   open with the question the lesson answers, close with the one thing to
   do next, and put the teaching in the middle.
3. `gv.py storyboard validate <file>`. Fix every ERROR, then decide what
   to do about each WARN. It checks:
   - when the presenter is seen
     ([When the presenter is seen](#when-the-presenter-is-seen)), and the
     length of the render against `video.max_seconds`;
   - layouts against visuals;
   - that slides, diagrams and recordings exist;
   - that the text on each slide, diagram and card fits its place and is
     large enough to read ([Text on screen](#text-on-screen));
   - that the claims and objectives are real;
   - placeholders and unverified claims;
   - the native-composition limits.
4. `gv.py storyboard save <file> --note "<what changed>"`, then **review
   with the user**. Show each scene's narration next to its claims and
   visual. Approve only with the user's words:
   `gv.py storyboard approve L-xx-yy --version N --note "<their words>"`.
5. **Review cut (free).**
   `gv.py video compose L-xx-yy --stand-in` builds the whole video with a
   stand-in avatar. Its timing is estimated from `video.speaking_wpm`,
   and the frame carries a "REVIEW CUT" mark. It is written to
   `reports/video/<id>/`, with a contact sheet of frames. Look at the
   sheet, and then at the cut, with the user. This is where layout
   problems show up, before anything is paid for.
6. **Request.** `gv.py video request L-xx-yy` writes both orders and
   prints a quote for each. Nothing is sent.
   - **The voice** (`ends` only): `videos/<id>-s<N>/voice/request.json`,
     with the whole narration and a rest between scenes.
   - **The render**: it freezes the presenter's words as `script.txt` in
     `videos/<id>-s<N>/videos/01-<id in lower case>-s<N>/` (for example
     `videos/L-01-01-s1/videos/01-l-01-01-s1/`), runs the video skill's
     `check_script.py` on them, registers a ledger job, and writes
     `request.json`, which is exactly what will be sent.

   Running it again for the same storyboard gives the same orders. When
   the words have not changed since an earlier version, it says so and
   uses the voice or the render that is already there.

   Two orders are two paid calls. If `spend.max_paid_calls_per_session`
   is 1, tell the user before asking: they decide whether to raise it.
7. **Order.** Ask for the yes in a paragraph of its own, with both quotes
   and the total. Then send one after the other. The voice comes first,
   because the whole lesson can be heard before the expensive part is
   ordered.
   - **The voice.** Record the yes:
     `gv.py approve --request <voice/request.json> --session "${CLAUDE_SESSION_ID}" --quote "<the quote>" --words "<their words>"`.
     Send that file's `input` unchanged to
     `create_speech_without_player`. Save the sound and the whole answer
     to a temporary folder, then run
     `gv.py video voice L-xx-yy --audio <sound file> --words <answer file>`.
     It stores the voice only if it says exactly the storyboard's words,
     and it keeps no signed link.
   - **Listen first (free).** `gv.py video compose L-xx-yy --stand-in`
     now has the real voice and the real timing. Check with the user how
     names, numbers and the brand are said. If something is wrong, change
     the wording and order the voice again, with a new yes. The render has
     not been paid for yet.
   - **The render** with the video skill (`gradvault-video-production`),
     Phases 5 and 6, on the run folder `videos/<id>-s<N>`. Record the yes:
     `ledger.py approve <run> <key> --request <request.json> --session "${CLAUDE_SESSION_ID}" --note "<their words>"`.
     Run `gate`, then `mark --status submitting`, then send
     `request.json`'s input unchanged. Record the video ID, then poll
     `get_video`. Download `video.mp4` and `captions.srt` into the job
     folder, then mark it `downloaded`.

   The guard refuses every paid call outside the production phase. It
   refuses a request that differs from the approved file. It refuses a
   second send under the same yes.
8. **Final.** `gv.py video compose L-xx-yy --final` does the following:
   - finds each scene in the voice (from the time of every word) and in
     the render (from its captions), and cuts only where nobody speaks:
     it listens for the rest in the sound itself, because the times
     HeyGen gives for the last word of a sentence can be up to half a
     second too early;
   - gives the voice and the render the same loudness, and keeps the rest
     between two scenes even, at about half a second;
   - composes the layouts, and puts the logo on;
   - re-times the captions to the final cut (a caption that crosses a
     cut is split by word), shows the brand as `brand.name_written` where
     the voice says `brand.name_spoken`, and burns them in;
   - checks the result, and records it at
     `deliverables/<id>/<lang>/<id>-video-v<lesson>-s<N>.mp4` with a
   sidecar `.srt`.

   A WARN "starts mid-caption (timing interpolated)" means a scene
   boundary fell inside a caption. Check that cut in the frames.
   Watch the two places where the sound changes from the render to the
   voice and back: the lips, the loudness and the rest.
9. **Visibility pack, without being asked.** `--final` prints
   `NEXT, without being asked:` as soon as the video passed its checks. Follow
   [gradvault-social-media-visibility](../../gradvault-social-media-visibility/SKILL.md)
   in the same turn: title, thumbnail, description with chapters, the parts
   to cut into clips, and a post for each page. It copies the video under a
   clear name to the folder in `[visibility]`. If the user wants a change in
   the video afterwards, build the pack again after the new final: the
   chapters may have moved.
10. Watch the final video with the user, show them its title and picture, and
   record their review:
   `gv.py deliverables review D-<id>-video-<lang>-mp4 --decision approved|changes-requested --note "<their words>"`.

`gv.py video status L-xx-yy` shows the storyboard, the voice, the job and
its ledger state, and the last review cut and final. Checking it never
contacts HeyGen.

## Multi-scene

"Multi-scene" means steps 1–10 with more than one layout. The number of
scenes costs nothing. What counts is how long the presenter is on screen:
one render serves all the presenter's scenes, and one voice recording
serves the whole video.

The QA after composition checks the following:

- duration within 0.25 s of the plan;
- frame size, frame rate and an audio stream;
- that audio and video lengths match;
- that captions are present;
- that no text on a slide, diagram or card is hidden or cut off;
- that the sound is not silent (except with a stand-in);
- in an `ends` video, that every scene with words is heard, that its words
  come at the planned moment (more than 20 ms too early or too late is
  reported, because lips and captions go by the plan), and that the sound
  rests where two scenes meet.

It also writes the contact sheet. People still need to watch for the
avatar's lip sync over a cut, whether each slide is easy to follow while
the narration runs, and whether each recording shows what its scene says.

## Updates and outdated videos

The final video records the hashes of everything it was built from:

- the lesson;
- the storyboard;
- the deck;
- each diagram and recording;
- the voice and the times of its words;
- the render and its captions;
- the logo.

`gv.py deliverables stale` lists the video as outdated when any of these changes.

- A new lesson version outdates the storyboard. Revise it, approve it,
  and request a new render.
- A new deck, a new recording, a new logo or another layout needs only a
  new `video compose --final`. It uses the same voice and render, at no
  cost.
- **Other words in the middle** need a new voice, and no new render.
  Other words at the beginning or the end need both. `video request`
  says which.
- A new look or voice in `gradvault.toml` (`video.avatar_look_id`,
  `video.voice_id`) needs a new render: the old render still shows the old
  presenter, so `video compose` and `gv.py update` refuse with "needs a new
  render" instead of recomposing it. Request the render again and ask the
  user before it is sent.

## Native composition

Setting `composition: "native"` in the storyboard (or `video.composition`)
builds the scenes in HeyGen's studio (`create_video_from_studio`) instead of
locally. The limits that apply there:

- **Layouts 1, 3, 5, 6 and 7 only.** Studio scenes are whole-frame, with an
  avatar, image or video scene. There is no side panel (2) and no
  picture-in-picture (4).
- Scenes join with hard cuts only.
- The presenter speaks throughout: studio scenes can't use a voice
  recording, so `presenter: "ends"` needs local composition.
- Each slide, diagram and recording must first be uploaded to HeyGen. Each
  upload is a separate call, and each needs approval. `video request`
  stops with `needs-uploads` until `assets.json` lists their asset IDs.
- Live verification of this path is still pending. Local composition is
  the default and is verified.

## Limits

- The render is capped by `video.max_seconds` (60 s on the Free plan). In
  an `ends` video only the presenter's part counts. A voice recording
  takes up to 10,000 characters. Split a longer lesson into parts. Each
  part is its own storyboard.
- An `ends` video can't be dubbed by HeyGen, because its render holds only
  the beginning and the end. For another language, translate the
  storyboard and order both parts in that language, or translate the
  captions ([translation](translation.md)).
- The voice and the render are two recordings of the same person. They
  can sound slightly different. Listen to both joins.
- Scene timing depends on matching the narration to HeyGen's captions. If
  many words don't match, check the frames closely. This happens when
  the voice says a number or name differently from how it is written.
- Captions follow the render's own SRT. Apart from the brand name, their
  spelling is HeyGen's, so read them during review.

## Hand-off

Report:

- the storyboard version and the lesson version it was written from;
- the scenes, with layouts and timing;
- the review cut and the final, with their paths, QA results and
  warnings;
- the voice, the job key, the video ID, and the credits used for each;
- any recording still pending;
- whether the user has approved the storyboard and reviewed the final;
- the title, the thumbnail and the posts from its visibility pack.

Nothing is published. Posting is manual.
