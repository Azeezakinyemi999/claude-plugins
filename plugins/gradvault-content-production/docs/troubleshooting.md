# Troubleshooting

Every refusal prints what is missing; start there. `gv.py status` and
`gv.py recover` show where the workspace stands. Never edit files under
`.gradvault/` by hand.

## Setup

| Symptom | Cause | Fix |
|---|---|---|
| `gv.py` exits with code 3 | the Python environment is not set up | `gv.py doctor`, then (with your yes; about 80 MB) `gv.py doctor --setup` |
| `no workspace found` | no `gradvault.toml` in or above the current folder, and no active workspace | `gv.py init DIR` for a new one, `gv.py use DIR` to switch, or `-w DIR` on each command |
| `has gradvault.toml but no .gradvault/manifest.json` | an incomplete workspace | `gv.py init DIR` (it never overwrites an existing workspace) |
| a config error naming a key | a typo or a wrong type in `gradvault.toml` | compare with `assets/gradvault.example.toml`; `gv.py config validate` |
| `could not lock … within 30s` | another `gv.py` command is still running in this workspace | wait for it to finish. The lock is released the moment a command exits, even after a crash, so it cannot go stale |

## Phases and approvals

| Symptom | Cause | Fix |
|---|---|---|
| `not allowed in the development phase` | real material while the system is still being developed | only synthetic material is accepted; move phase when you decide to (`gv.py phase set onboarding --note …`) |
| `not part of the onboarding phase` | asking for lessons or files during onboarding or gathering | those phases analyse only; lessons start in readiness |
| `needs an approved curriculum` | building with a draft curriculum | review and approve the curriculum first |
| `phases advance one step at a time` | skipping a phase | move through each phase in order |
| `a … needs --note with the user's own words` | an approval or record without your words | Claude must quote what you said; it never approves for you |
| a lesson or file refused as outdated | its source changed, or a newer version exists | `gv.py stale` says why; revise and re-approve the lesson, then `gv.py update` |
| an open issue blocks approval | a contradiction, outdated statement or rights question touches the lesson | decide it: `gv.py issues resolve I-… --note "<your decision>"` |

## Lessons and sources

| Symptom | Cause | Fix |
|---|---|---|
| `lesson validate`: quote not found | the quote differs from the cited lines (wording, or the wrong lines) | `gv.py sources text S-… --lines A-B` and copy the words exactly; spacing, line breaks and capitals do not matter. When the words are elsewhere in the source, the message says where (`it is at S-…:Ln`): fix the line numbers |
| `lesson validate`: quote too short | under 4 words and 20 characters once normalised | quote enough of the sentence to show the claim |
| `lesson validate`: an item has no claim | a section, concept, example, mistake, recommendation, comparison, diagram or FAQ answer cites no claim | add the claim it rests on, or cut the item |
| `extracted text … was changed after it was recorded` | the text kept for a source was edited by hand | `gv.py ingest` the source again (reported as `repaired`); lessons citing it are outdated until checked |
| `attach-text` refused | the source already has its own text, or is not active | attach text only to sources marked `needs-read-tool` or `needs-transcript` |
| a source shows `needs-read-tool` | a scan or an image | Claude reads it and attaches the text (`sources attach-text … --method read-tool`) |
| a source shows `needs-transcript` | audio or video | put a transcript with the same name beside it and ingest again |
| `sources check` lists a changed file | the original was edited | `gv.py ingest` it again; lessons citing it become outdated |
| `cites source files that changed on disk since they were ingested` | a build or render request found a cited file edited without a new ingest | `gv.py ingest` it, then `gv.py stale` says whether the lesson needs a new version |

## Documents, decks and quizzes

| Symptom | Cause | Fix |
|---|---|---|
| `QA FAIL` after a build | the text read back from the file lacks something from the lesson, or has a placeholder | report it; fix the lesson or the builder, never the file |
| `modified` in `stale` | the file was edited after it was built | move the change into the lesson, or `gv.py update --force` (keeps the edited copy beside it) |
| `QA FAIL`: font(s) not embedded | a PDF font missing on this machine, so the reader substitutes another | install the font (TTF or OTF), rebuild; check the preview |
| `speaker notes did not make it` | a deck's notes lack text from the lesson | report it; fix the lesson or the builder, never the file |
| a cell in an item bank or inventory CSV starts with `'` | the text began with `=`, `+`, `-`, `@`, a tab or a return, which a spreadsheet would run as a formula | intended; the apostrophe is not shown as text in Excel or LibreOffice |
| no previews | LibreOffice missing | install it (`brew install --cask libreoffice`), then `gv.py preview <id>` |
| a deck slide flagged as overflowing | too much text for the layout | shorten the lesson section, or let the list continue onto another slide |
| boxes instead of letters in a translated PDF | no font for that script | install a font for it (for example Noto Sans for the script); `gv.py translate languages` reports the check |

## Video

| Symptom | Cause | Fix |
|---|---|---|
| `ffmpeg` not found | FFmpeg missing | `brew install ffmpeg` |
| `storyboard validate` says text does not fit, a word is wider than its box, or `the card has more text than fits` | the scene's text is too much for its place, and part of it would be hidden | show it full screen (layout 3 or 5), split it over two scenes, or use fewer words (a card is edited in the storyboard, a slide or diagram in a new lesson version) |
| `hard to read on a phone` | the smallest text is under 23 pixels on a 720p frame | the same, or accept it for a table people will pause on |
| `deck was built by another version of this plugin` | the slides are numbered differently now, so slide 6 may be another slide | `gv.py slides build L-xx-yy --force`, then check the slide numbers in the storyboard |
| `drawn with LibreOffice and poppler` | one of the two is missing | `brew install --cask libreoffice`, `brew install poppler` |
| compose refused: no render | the render has not been downloaded | run the video workflow; a review cut works without one (`--stand-in`) |
| a job stuck in `submitting` or `unknown` | the call may or may not have reached HeyGen | reconcile with `lookup_videos` by the job key; never resubmit to check (`gv.py recover` says the next step) |
| a job `completed` but no file | the download did not happen; links expire | download now and mark it downloaded |
| "Voice engine not supported" | HeyGen rejected the engine | the video skill's single documented retry with another engine (`ledger.py retry-engine`) |

## Visibility packs

| Symptom | Cause | Fix |
|---|---|---|
| `the pack is not ready` | a text is missing, too long, or says something the item doesn't | each line names the place; change the pack (`visibility/<item>.json`), then `gv.py visibility check` |
| `nothing was written, because these files would be replaced` | a file with that name was changed by hand, or was made elsewhere | `--missing` writes only what isn't there; `--force` replaces it and keeps a copy beside it |
| `visibility.leave in gradvault.toml says to leave this one alone` | the name is on your own list | intended; take it off the list if you changed your mind |
| a finished item isn't on the list | it failed its checks, is outdated, or its folder isn't named in `[visibility]` | `gv.py status`, `gv.py stale`; add the folder to `visibility.folders` |
| `unreadable` in `visibility list` | the file isn't a video ffprobe can read | wait until it is saved completely; install FFmpeg |
| old files are suddenly due | they were finished before the skill had this step | set `visibility.since` to the day you want to start, or to a day and a time (`"2027-01-31 18:30"`) |
| `the presenter could not be cut out on this computer` | no Mac with macOS 14 or later, or Apple's command line tools are missing | the picture shows them in a frame; or `xcode-select --install` |
| `no answer` from `search_words.py` | no connection, or the address changed | look at the suggestions in YouTube's own search box, and write into `search.checked` where you looked |

## The guard hook

The hook runs before every HeyGen tool call. Its refusals:

| Message | Meaning |
|---|---|
| `… is never called by TheGradVault production` | publishing, social, subscription, deletion, avatar/voice creation or another generator: always refused; that is your own action in HeyGen. Look Packs and uploaded photos for your own avatar, and narration in your own voice, are the exceptions: each needs an approval, like a render |
| `create_photo_avatar refused: a photo look must …` | a photo can only be added to an avatar you already have, from a picture uploaded to HeyGen first |
| `narration must use the user's own voice …` | voice-only audio takes only the `voice_id` in `gradvault.toml` |
| `… is refused: the workspace is in the … phase` | paid calls exist only in production |
| `No TheGradVault workspace was found …` | the call is paid, and neither a workspace nor a video-ledger job claims it |
| `job … is in a run outside any TheGradVault workspace, and no workspace is in use` | the video skill was used on its own: create a workspace (`gv.py init`), move it to production on your say-so, and keep runs in its `videos/` folder (or make it the workspace in use with `gv.py use`) |
| `… refused: no approval …` / `already used` / `already submitted under this approval` | there is no yes from this session for this exact request, or it was used already |
| `… approval is older than 12 h` | ask again; approvals expire |
| `this request does not make the registered job` | the request names another look, voice, aspect, script or language than the job: rebuild the request from the job |
| `… paid call(s) were already sent in this session` | the per-session cap (`spend.max_paid_calls_per_session` in `gradvault.toml`) was reached |
| `no paid call is allowed in this session, or the limit … cannot be read` | the cap is 0, or its line in `gradvault.toml` is not one plain whole number: correct that line |
| `this exact request was already sent … as often as it was approved (spend log)` | the machine-wide spend log has seen it: check `get_video` or `lookup_videos`; a new yes for the same request needs `gv.py approve --again "<reason>"` |
| `the spend log is busy` / `the ledger is busy` | another call holds the lock; try again in a moment |
| `cannot read the workspace state` | the manifest is damaged or missing: see below |
| `the guard could not load its rules` / `hit an error` | an internal error; everything except plain reads is refused until it is fixed |

If the hook itself cannot start (no `python3` on the PATH, or the skill
folder moved), the wrapper exits with code 2 and the call is blocked. Check
`which python3`, and that the installed plugin folder (or
`~/.claude/skills/gradvault-content-production` for a linked copy) exists.

**Where the guard is active.** An installed plugin registers it for every
HeyGen call while the plugin is enabled. A linked copy (a symlink in
`~/.claude/skills/`) registers it only after one of the three skills has been
invoked in the session, and again after `/clear` or `/resume`. To cover
every session, add the same hook to `~/.claude/settings.json` (the user's
decision).

## Busy workspace

`could not lock … within 30s` ("another command is still working"):
another command (often a long `ingest`) holds the workspace lock. Wait for
it, then run the command again; nothing was changed. The lock is the
operating system's, so it is released when its holder exits, even after a
crash. `GRADVAULT_LOCK_TIMEOUT_S` changes the wait.

## Damaged manifest

`… manifest.json cannot be read`: the file was edited by hand or damaged
(the tools write it in one step). Nothing was changed. The state before the
last change is in `.gradvault/manifest.prev.json`; compare the two, restore
one only after you decide, then run `gv.py recover` and `gv.py qa run`. Paid
calls are refused until the manifest reads again.
