# Usage

You normally ask Claude in plain words ("onboard my curriculum", "make the
guide and slides for lesson 1.2") or start with
`/gradvault-content-production <mode>`. Claude reads the mode's workflow
and runs the commands below. You can run them yourself too:

```bash
GV="python3 ~/.claude/skills/gradvault-content-production/scripts/gv.py"
$GV -h            # every command
$GV <command> -h  # its options
```

Exit codes: 0 ok, 1 refused or failed (the message says why), 3 the Python
environment is not set up. Every command that writes has `--dry-run` or a
preview step; most have `--json`.

## First time

```bash
$GV doctor                      # what is installed; asks before --setup installs the venv
$GV init ~/Desktop/PhD_Folder/thegradvault-production   # private workspace, outside any public repo
$GV phase show                  # starts in "development": synthetic material only
$GV demo /tmp/gv-demo --stage translate --no-activate   # a synthetic workspace to try every mode
```

**Your logo.** Put its PNG in the workspace's `assets/` folder and name it
in `gradvault.toml`:

```toml
[brand]
logo = "assets/Example Forum logo.png"
logo_text = "Example Forum logo"
```

Every page, slide and video made from then on has it: pale behind the
text, and small in a corner of a video. Files a student sends to a school
under their own name (`watermark.not_on`) stay without it.

```bash
$GV logo check                                          # which logo is set, and where it goes
$GV logo video finished.mp4 --out finished-logo.mp4     # a video that is already finished
$GV logo video finished.mp4 --out new.mp4 --down 44 --hide 72-78.6   # below a label; without it for some seconds
```

Phases move one step at a time, only when you say so, with your words
recorded: development → onboarding → gathering → readiness → production.

```bash
$GV phase set onboarding --note "<your words>"
$GV phase set production --note "<your words>" --session "$CLAUDE_SESSION_ID"   # paid calls possible after this
```

## The 19 modes

Each example names what you would say, then the commands. "Spends" means a
HeyGen call that uses credits or plan allowance; it always needs your yes
to an exact quote in the same session.

### 1. Curriculum onboarding (no production)

"Onboard TheGradVault curriculum from this document."

```bash
$GV ingest ~/path/TheGradVault_V2.docx     # registers it as S-xxxxxxxx; the original is only read
$GV curriculum outline S-xxxxxxxx           # headings Claude reads first
$GV curriculum validate curriculum/draft-curriculum.json
$GV curriculum import curriculum/draft-curriculum.json --note "first draft"
$GV coverage --write && $GV gaps --write && $GV plan --write
$GV curriculum approve --note "<your words>" --session "$CLAUDE_SESSION_ID"
```

### 2. Resource ingestion

"Add the files in ~/Downloads/sop-workshop."

```bash
$GV ingest ~/Downloads/sop-workshop/ --dry-run
$GV ingest ~/Downloads/sop-workshop/
$GV sources list
$GV sources attach-text S-xxxxxxxx --file page.txt --method read-tool   # a scanned page Claude read
$GV issues add --kind contradiction --summary "…" --ref S-aaaaaaaa:L10 --ref S-bbbbbbbb:L4
```

### 3. Resource inventory

"What do we have?" → `$GV inventory --write` (writes `reports/inventory.md` and `.csv`).

### 4. Coverage analysis

"Which topics are covered?"

```bash
$GV sources map S-xxxxxxxx --topic T-01-02 --strength primary
$GV coverage --write
```

### 5. Gap analysis

"What is missing?" → `$GV gaps --write`.

### 6. Production planning

"Plan module 1." → `$GV plan --write`.

### 7. Master lesson development

"Write the master lesson for L-01-02."

```bash
$GV lesson new L-01-02                     # writes lessons/L-01-02/draft.json
$GV lesson validate lessons/L-01-02/draft.json   # every quote must be found in its source lines
$GV lesson save lessons/L-01-02/draft.json --note "first version"
$GV lesson show L-01-02                    # the review view
$GV lesson approve L-01-02 --version 1 --note "<your words>"
```

### 8. Document production

"Make the guide, checklist and worksheet for L-01-02."

```bash
$GV docs build L-01-02 --dry-run
$GV docs build L-01-02 --kinds guide,checklist,worksheet --formats docx,pdf --preview
$GV docs build --module M-01               # module handbook
$GV preview D-L-01-02-guide-en-pdf
$GV deliverables review D-L-01-02-guide-en-pdf --decision approved --note "<your words>"
```

A file whose automated checks failed cannot be signed off as it is. Fix the
lesson and rebuild; if you judge a failure wrong, say why, and it is kept
with your sign-off:

```bash
$GV deliverables review D-L-01-02-guide-en-pdf --decision approved --note "<your words>" --accept-failed-checks "<why the failure is wrong>"
```

### 9. Presentation production

"Make the slides for L-01-02." → `$GV slides build L-01-02 --preview`.

### 10. Assessment production

"Write a quiz for L-01-02."

```bash
$GV assess new L-01-02                     # writes lessons/L-01-02/assessments/draft.json
$GV assess validate lessons/L-01-02/assessments/draft.json
$GV assess save lessons/L-01-02/assessments/draft.json --note "first version"
$GV assess approve L-01-02 --version 1 --note "<your words>"
$GV assess build L-01-02                   # quiz, answer key, item bank CSV
```

### 11. Video production (spends)

"Make the video for L-01-02." You are on screen at the beginning and the
end, and your voice carries the middle, which costs a fraction of being on
screen all the time. Claude writes the storyboard, you approve it, then:

```bash
$GV video request L-01-02                  # two exact requests and their quotes; nothing is sent
```

Claude shows both quotes and asks you in its own paragraph. Only after
your yes does it record an approval for each and send them, one after the
other: first your voice for the whole lesson, then the short render. The
workspace must be in the production phase, and a yes counts for this
session, for 12 hours, for one send. Between the two you can listen to the
whole lesson:

```bash
$GV video voice L-01-02 --audio voice.mp3 --words answer.json   # stores your voice, if it says exactly these words
$GV video compose L-01-02 --stand-in       # the whole lesson with your real voice, before the render is paid for
$GV video status L-01-02                   # never contacts HeyGen; Claude polls get_video
$GV video compose L-01-02 --final          # local composition after the download
```

Do you want to be on screen from beginning to end in one video? Say so:
its storyboard then has `"presenter": "throughout"`, and one longer render
is ordered instead. `video.presenter` in `gradvault.toml` sets it for all
new videos.

If a session stops while a render is being sent, `$GV recover` says what
to do: Claude looks the job up with `lookup_videos` and records the answer
with the video skill's `ledger.py reconcile` (`--found VIDEO_ID` or
`--not-found`). A job that was not found twice, a minute apart, can be sent
again only after your new yes.

### 12. Multi-scene video (spends the same two)

"Make a video with slides and a diagram." Same as mode 11, with layouts
chosen in the storyboard:

```bash
$GV storyboard new L-01-02                 # writes lessons/L-01-02/storyboards/draft.json
$GV storyboard validate lessons/L-01-02/storyboards/draft.json
$GV storyboard save lessons/L-01-02/storyboards/draft.json --note "first version"
$GV storyboard approve L-01-02 --version 1 --note "<your words>"
$GV video compose L-01-02 --stand-in       # a free review cut with a placeholder presenter
```

### 13. Multilingual production (video spends; documents do not)

"Make the French guide and slides for L-01-01."

```bash
$GV translate languages                    # routes per enabled language
$GV glossary sync && $GV glossary show --lang fr
$GV glossary approve --lang fr --all --reviewer "<fluent person>" --note "<your words>"
$GV translate new lesson L-01-01 --lang fr  # writes lessons/L-01-01/translations/fr/lesson-draft.json
$GV translate check lessons/L-01-01/translations/fr/lesson-draft.json
$GV translate save lessons/L-01-01/translations/fr/lesson-draft.json --note "first draft"
$GV translate approve lesson L-01-01 --lang fr --reviewer "<fluent person>" --note "<your words>"
$GV docs build L-01-01 --lang fr
$GV slides build L-01-01 --lang fr
$GV video subtitles L-01-01 --lang fr --burn   # translated captions on the English video
```

### 14. Complete module

"Produce everything for module 1." → `$GV module M-01 --dry-run`, then
`$GV module M-01`. Videos are reported, never requested.

### 15. Batch production

"Build every approved lesson." → `$GV batch --ready --max 5`. Run it again
to resume.

### 16. Updating resources

"Some sources changed; bring everything up to date."

```bash
$GV sources check                          # changed or missing source files
$GV ingest ~/Downloads/sop-workshop/        # records the new versions
$GV stale                                   # everything outdated, and why
$GV update --dry-run
$GV update --only slides,fr                 # selective: the French decks
```

### 17. Quality-control audit

"Run QA on module 1."

```bash
$GV qa run --module M-01 --write
$GV qa record brand:workspace --decision pass --note "<your words>"
```

### 18. Picture for a post

"Make me a picture with one good tip from lesson 1.2."

Claude takes the tip from the approved lesson, draws the picture on this
computer in your colours, looks at it as small as on a phone, and saves it in
the folder for finished pictures. Its alt text and posts follow by
themselves.

```bash
$GV lesson show L-01-02
$GV visibility due            # the picture is on the list as soon as it is saved
```

### 19. Visibility (by itself)

You don't have to ask. When a video, a picture or the documents of a lesson
are finished, Claude makes what helps people find them: search words, a
title and two others, a thumbnail and an upright picture, the description
with chapters, tags, hashtags, a comment to pin, the parts to cut into
clips, one post for each of your pages, and the settings to choose. It
never publishes.

Tell it once which pages you have, in `gradvault.toml`:

```toml
[visibility]
networks = ["youtube", "community", "instagram", "linkedin"]
website = "https://www.example.org"
channel = "https://www.youtube.com/@example"
folder = "Ready to post"
folders = ["Finished pictures"]     # more folders with finished things
leave = ["Lesson 11*"]              # never touched
since = "2027-01-31"                # older files stay quiet; "" for none

[visibility.playlists]
"Applications" = "https://www.youtube.com/playlist?list=..."
```

```bash
$GV visibility due                          # what still waits
$GV visibility list                         # everything finished, with its state
$GV visibility new D-L-01-02-video-en-mp4   # the pack with everything already known
$GV visibility stills D-L-01-02-video-en-mp4   # stills of the presenter, for the thumbnail
$GV visibility check D-L-01-02-video-en-mp4
$GV visibility build D-L-01-02-video-en-mp4 --dry-run
$GV visibility build D-L-01-02-video-en-mp4
$GV visibility build "Lesson 05" --missing     # writes only what is not there yet
$GV visibility skip "A private joke" --note "<your words>"
```

A picture you make yourself: save it under a clear name in one of these
folders. To turn the step off, set `automatic = false`; then it only
answers when you ask.

**Folders to post from.** Name the pages you post on, and every finished
video also gets a folder on each of them: upright clips with captions, slides
to swipe, a question, covers and texts. Open a post's folder, upload what is
in it, and paste the text. `START HERE.txt` has the order.

```toml
[visibility.social]
folder = "Social media"
first_week = "2027-02-01"           # the Monday of the first lesson; "" for no dates
others = "The other videos"         # their heading in START HERE.txt

[visibility.social.pages]
youtube = "YouTube"                 # the full videos, each with its picture, captions and texts
instagram = "Instagram"             # page = the name of its folder
linkedin = "LinkedIn page"
```

```bash
$GV social list                                 # which videos have their folders
$GV social new D-L-01-02-video-en-mp4           # the plan, with everything already known
$GV social scenes D-L-01-02-video-en-mp4        # what is said and shown when
$GV social check D-L-01-02-video-en-mp4
$GV social build D-L-01-02-video-en-mp4 --pictures   # only the pictures, for a first look
$GV social build D-L-01-02-video-en-mp4         # clips, pictures and texts, in their folders
$GV social start                                # writes START HERE.txt again
```

Older videos get their folders when you ask. A text you changed in a folder is
never replaced: the build stops and names it.

## Status and recovery

```bash
$GV status        # phase, lessons, files, translations, render jobs, spend, what has no title and posts yet, last QA
$GV recover       # what an interruption left behind, and the safe next step for each
$GV approvals list
$GV approve --request .gradvault/requests/x.json --quote "<the quote you saw>" --words "<your words>" --session "$CLAUDE_SESSION_ID" --again "the first dub failed"
```

A request that was already sent once needs `--again` and a reason before a
second yes can be recorded for it.

## After you post something yourself

The skill never publishes. To keep the record straight:

```bash
$GV deliverables published D-L-01-02-guide-en-pdf --where "course site" --note "<your words>"
```
