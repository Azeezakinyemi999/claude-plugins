# Templates

## Profile: `<root>/.claude/gradvault-video-production-profile.md`

Written on the first run in a project and shown to the user once. Later runs
read it, and the user edits it to steer. Keep IDs here, never in the skill.

```markdown
# gradvault-video-production profile: <project folder name>

Read by the gradvault-video-production skill at the start of every run. Edit it
to steer the next run. Written <YYYY-MM-DD>. Paths are relative to the project root.

## Presenter (confirmed by the user; the skill never substitutes)
- Avatar look: `<look id>`, "<look name>" (<digital_twin | photo_avatar>), group `<group id>`, chosen from its preview on <date>
- Motion reference (photo looks only): `<twin look id>` | none
- Background (from the preview, <date>): <what is behind the presenter>; verdict: <ready | not presentable>; choice: <keep | removeBackground + <colour> (twin with matting; pilot first) | another look>
- Voice: `<voice id>`, "<voice name>" (<instant|professional>, <language>)
- Voice engine: heygen_voice / heygen-voice-1 (re-checked every run)
- Avatar engine: default (Avatar 6 Turbo)   <!-- or: pro (more credits) -->
- Motion: default   <!-- or: less (calmer gestures) -->

## Brand and presentation
- Name as written (titles, descriptions, captions): TheGradVault
- Name as spoken (scripts): The Grad Vault
- Aspect ratio: 9:16
- Resolution: plan maximum (Free: 720p)
- Captions: burned in locally (burn_captions.py, ffmpeg) + SRT file   <!-- or: burned in by HeyGen (style "default"); on Free it returned only the SRT (2026-12) -->
- Background: original   <!-- or: color #203d63 (needs a matting-trained twin; pilot first) -->
- Call to action (optional, spoken): <none, or the creator's own words>
- Hashtags (optional): <none, or 3–5 the creator uses>
- AI disclosure (every description): "Presented by an AI avatar of <creator name>, made with HeyGen."

## Teaching style (from the creator's own words; confirmed <date>)
- Opens with: <pattern> (e.g. "<real opening 1>" [source], "<real opening 2>" [source])
- Addresses the viewer as: <you / we / ...>
- Analogies and examples they use: <list, with sources>
- Recurring phrases (seen 2+ times): <list, or none>
- Sentence shape, formality, humour: <notes>
- Jargon: <defines first / avoids / ...>
- Closes with: <pattern>
- Basis: <transcripts | notes only (no transcript)>

## Defaults
- Output root: thegradvault-content/videos/
- Target length: pilot 45 s; standard 60 s
- Length ceiling: 60 s on Free (per-video cap not returned by the API); 120 s on paid plans
- Speaking rate: 150 wpm (estimated)   <!-- updated from measured runtimes -->

## Billing notes (refreshed each run; information only)
- Plan last seen: <free|...>, <n> videos/month, resets <date>
- Credits per minute (measured): unknown   <!-- set from get_credits_used after a render on a credit plan -->

## Assumptions to check
- <anything inferred, not confirmed>
```

## `concepts.md`

```markdown
# Concepts: <run>

Sources: <n> files (<ok>, <thin>, <duplicate>, <unsupported>). See inventory.json.

| # | Concept (viewer question) | Rating | Sources | Merged duplicates | Est. s | Gaps |
|---|---|---|---|---|---|---|
| 1 | What is a statement of purpose for? | ready | 02:L10-48, 05:[Slide 2-4] | 02 & 05 explain the same point | 50 | none |
| 2 | When to ask recommenders | needs-input | 03:L5-20 | none | 45 | conflict: 6 weeks vs a month |
| 3 | Fee waivers | thin | 04:L88 | none | n/a | one mention only |

Proposed order: <…>. Not proposed: <thin items, with reasons>.
```

## `gaps.md`

```markdown
# Gaps and flags: <run>

## Files
- <path>: unsupported (Keynote): export to PDF or PPTX.

## Content
- [GAP] <what is missing> (concept #, source): needs <what>.
- [CONFLICT] <A says…> vs <B says…> (sources): which is current?
- [DATED] <fact> (source, date): confirm it still holds before it is spoken.
```

## `production-plan.md`

```markdown
# Production plan: <run>

## Settings
| Setting | Value | Checked |
|---|---|---|
| Presenter | "<look name>" `<look id>` (<digital twin | photo avatar>) | get_avatar_look: completed |
| Voice | "<voice name>" `<voice id>` | get_voice: ACTIVE |
| Voice engine | heygen_voice / heygen-voice-1 | get_video_voice_capabilities: en row lists it |
| Avatar engine | Avatar 6 Turbo (default) | n/a |
| Aspect, resolution | 9:16, 720p | Free plan: Avatar 6 = 720p |
| Captions | burned in locally + SRT | ffmpeg lists the subtitles filter |
| Background | original (preview: <verdict>) | profile verdict for this look |

## Videos
| # | Job key | Title | Words | Est. s | Rating | Flags |
|---|---|---|---|---|---|---|

## Account and quote
- Plan: <free>; videos left: <n> of <limit>, resets <date>; credits: <n or n/a>
- This batch uses: <k> plan videos<; ≈ m min × r credits/min (measured) = c credits | rate unknown until first render>
- Not priced by a tool: HeyGen has no advance quote for avatar videos.
- Over allowance: <none | first N now, the rest after <date>>

## Will not happen
No publishing, scheduling, social-account connection, subscription change,
deletion, B-roll, screen or app demos. No render without your yes in this session.
```

## `script.md`

See trace-framework.md §4 (spoken script, source map, gaps and flags). Put a
header above it:

```markdown
# <NN>. <concept title>
Viewer question: <one line> · Target: <s> s · Est.: <s> s (<words> words) · Job key: <after add>
```

Approved-script mode (Phase 3A) has no source map or fact check:

```markdown
# 01. <title>
Purpose: <one line, from the user's request> · Limit: <s> s · Est.: <s> s (<words> words) · Job key: <after add>

Source: the user's approved script (`sources/01-approved-script.txt`), used verbatim except for the changes below.

## Spoken script
<script.txt>

## Changes the user approved
- "<before>" → "<after>": <the user's answer, quoted>   <!-- or: none -->

## Not checked
Facts: approved by the user; not checked against other sources.
```

## `post-copy.md`

```markdown
# Post copy: <concept title>

## Title options
1. <≤ 70 characters, promises only what the video delivers>
2. <…>
3. <…>

## Description
<2–4 sentences drawn only from the script. Spoken brand → written brand (TheGradVault).>

<AI disclosure line from the profile>

## Hashtags (optional)
<from the profile, or none>

## Files
- `video-captioned.mp4`: post this one (captions in the picture).
- `captions-clean.srt`: upload it as the caption track where the platform allows.
- `video.mp4`: HeyGen's original (keep it as the master).
```

## The approval question (own paragraph, names each action and target)

Single video:

> Render 1 video, "<title>" (~<s> s, <aspect>, <resolution>, captions burned
> in), with your Digital Twin "<look name>" and voice "<voice name>"? It uses
> 1 of your <n> remaining <plan>-plan videos<; about <c> credits>.

Batch:

> Render these <k> videos (<titles or #1–#k>, ~<total> s in all, <aspect>,
> <resolution>, captions burned in) with your Digital Twin "<look name>" and
> voice "<voice name>"? They use <k> of your <n> remaining <plan>-plan
> videos<; about <c> credits>. Videos <…> wait until <reset date>.

Record the answer verbatim in `ledger.py approve --note`, with `--request` (the job's request.json) and `--session "${CLAUDE_SESSION_ID}"`.

When the request already gave a go-ahead within stated limits (hard rule 5),
show the same quote as a statement instead of a question, and record the
request's own words:

> Rendering 1 video, "<title>" (~<s> s, <aspect>, <resolution>, captions
> burned in) with "<look name>" and voice "<voice name>". It uses 1 of your
> <n> remaining <plan>-plan videos, within the limit you set ("<their words>").

## `describe_task` (once per video)

```json
{"task": "A <s>-second <aspect> presenter-led educational explainer about <concept> for prospective graduate students, spoken by the creator's own HeyGen avatar and cloned voice, in English, with captions.",
 "tools": ["create_video_from_avatar"]}
```
