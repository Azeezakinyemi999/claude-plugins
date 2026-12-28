# HeyGen MCP: the facts this skill relies on (verified 2026-12-22, updated 2026-12-23)

*Volatile. Checked against the live HeyGen MCP tool schemas and a Free-plan
account on 2026-12-22. **Re-verify quarterly**, or when a call is rejected,
by reading the tool descriptions again. If they disagree with this file, the
live tools win. Then update this file.*

## The calls, in order

| Step | Tool | Notes |
|---|---|---|
| Profile: choose presenter | `list_avatar_looks` (ownership `private`, every type), `list_voices` (type `private`) | The **look** ID is the `avatarId`; a group ID is not. One avatar group can hold a digital twin and several photo-avatar looks. Show every preview and let the user choose. |
| Preflight | `get_account_info` | Returns plan, `allowances.videos.remaining/limit`, `resets_at`, and credits on credit plans. Read-only. |
| Preflight | `get_avatar_look` | `status` must be `completed`; `avatar_type` must match the profile (`digital_twin` or `photo_avatar`). Shows `default_voice_id`, preferred orientation and signed `preview_image_url` / `preview_video_url` links (`preview_video_url` can be empty, as it was for one twin). |
| Preflight | `get_voice` | `status` must be `ACTIVE` (`PENDING` can't speak yet). |
| Preflight | `get_video_voice_capabilities` | Rows per language/locale. English (`en`, no locale) lists `heygen_voice` with model `heygen-voice-1`, plus cartesia, elevenlabs, fish and starfish. `en-US`, `en-GB` and `en-AU` list heygen_voice too. |
| Per video | `describe_task` | Once per deliverable (one video = one task). |
| Render | `create_video_from_avatar` | See below. Returns a video ID. |
| Track | `get_video` | Poll until completed/failed. |
| Cost actual | `get_credits_used` (itemId = video ID) | After completion. |
| Reconcile | `lookup_videos` (title substring) | Finds a video by the job key in its title. |

## `create_video_from_avatar`: parameters used

- `avatarId` (required), `script` (verbatim: the tool must not rewrite it),
  `voiceId`.
- `voiceSettings.engine_settings`: **always send it**. Without it the engine
  is picked at render time and the video can fail after it has been created.
  For HeyGen Voice: `{"engine_type": "heygen_voice", "model": "heygen-voice-1"}`.
  If the create call rejects the engine, pick another engine from the same row
  (one the error names, if it names any). If the *video* then fails with
  "Voice engine not supported", re-create **once** with another engine from
  that row. That is HeyGen's documented rule and the only automatic re-create
  this skill allows.
- `caption`: `{"file_format": "srt", "style": "default"}`. A sidecar SRT is
  always produced (`subtitle_url`). `style` also burns captions into the
  video, and `default` is the only style offered. Captions show the script's
  wording. **Observed on a Free plan, 2026-12-22 and 2026-12-23 (two
  renders):** with `style: "default"` the video came back with no captions in
  the picture, only the SRT. So the skill's default
  (`heygen.py avatar --captions sidecar`) is to send
  `{"file_format": "srt"}` and burn the captions in locally
  (`burn_captions.py`). That also avoids double captions if HeyGen's burn-in
  starts working. `--captions provider` asks HeyGen to burn them in as well.
  HeyGen's cues split sentences into chunks of about 2–3
  seconds and sometimes leave a one- or two-word tail ("2.", "with you."),
  which `burn_captions.py` merges back.
- `aspectRatio`: `9:16`, `16:9`, `4:5`, `5:4`, `1:1` or `auto`. `auto` keeps
  the source frame (a portrait twin is about 3:4). Send the profile's value
  explicitly.
- `resolution`: Avatar 6 renders 1080p by default. **On a Free plan Avatar 6
  always renders at 720p.** 2K needs a plan that allows it. 4K requires Avatar
  III with a twin or studio avatar.
- `engine`: **leave unset** for Avatar 6 Turbo, the MCP default.
  `{"type": "heygen-avatar-6"}` (Pro) gives higher quality at more credits:
  only on the profile's say-so. If an older look rejects Avatar 6, stop and
  tell the user: a render with `{"type": "avatar_iii"}` is a new request,
  not the voice-engine fallback, so it needs their new yes
  (`ledger.py approve --reapprove`). Avatar 6 also takes
  `reference_look_id` (`--reference-look`, when the profile names one): a
  digital-twin look in the **same avatar group** whose footage drives the
  motion. Use it to animate the user's photo-avatar look
  with their own movements. Without it, a photo look renders with no video
  reference. Verified 2026-12-23: a photo look with its group's twin as
  `reference_look_id` was accepted, and a 44 s video rendered in about 2
  minutes on Free.
- `motionExpressiveness`: `default` or `less` (calmer gestures).
  `motionPrompt` overrides it.
- `title`: names the file in the HeyGen library (2–6 words). This skill puts
  the job key first so `lookup_videos` can find it.
- `background` / `removeBackground`: replacing the background needs a twin
  trained with matting. HeyGen's own guidance is to keep the presenter's
  original background unless the user explicitly asks. This skill keeps it
  unless the profile opts in (`--background-color`, `--remove-background`),
  and the first opt-in render is a pilot.
  Verified 2026-12-22: `removeBackground` with a colour background worked on
  one twin, with clean edges. A Digital Twin reproduces its training video,
  room included, and its preview image shows that room. That is why the skill
  looks at the preview (`frames.py preview`) and records a background verdict
  before the first render.
- Not used: `audioUrl`/`audioAssetId` (the script is used instead),
  `outputFormat: webm`, `callbackUrl`, `folderId`/`projectId` (the default is
  the Library), `brandGlossaryId` (an option if the brand is mispronounced;
  creating a glossary is a separate HeyGen write that needs a yes).
- **There is no idempotency key on this tool.** Duplicate protection is the
  ledger's job: gate before create, record the ID at once, reconcile by title.

## Polling `get_video`

- Honour a returned retry delay; otherwise wait 30 s between reads.
- Never resubmit a create call to check progress. Never call `show_video`
  (raw-render viewer) in this workflow.
- On `failed`: explain `failure_message` and stop. Don't regenerate (except
  for the engine rule above).
- If it's still pending after about 20 minutes, report the status and video
  ID, keep the run, and resume later.
- On completion it gives `video_url` (a signed, **expiring** link: download it
  at once), the subtitle URL when captions were requested, a duration and
  `video_page_url` (the lasting link to keep). Use the field names it actually
  returns, and never construct a URL.

## Costs, credits and plan limits

- **`get_video_model_costs` does not price avatar videos.** It covers
  `text_to_video`, `image_to_video` and `reference_to_video` only. No tool
  quotes an avatar render in advance. Quote in plan allowance ("1 of your N
  remaining videos"). On credit plans, add estimated minutes × the
  **measured** credits per minute from the profile, if one exists. Otherwise
  say the rate is unknown until the first render, and read it afterwards with
  `get_credits_used`.
- **Free plan observed 2026-12-22:** 3 videos per month (allowance resets at
  the month's end, per `resets_at`), 3 Video Agent videos, 1 digital twin,
  Avatar 6 at 720p. **The per-video length cap is not returned by any tool.**
  Third-party summaries cite about 1 minute on Free (unverified), so this skill
  keeps Free-plan scripts at 60 s or under.
- MCP usage bills against the web plan (not the separate API wallet).
- Renders consume allowance or credits even when the user later discards the
  video. That is why every render needs a yes.

## Why this skill doesn't follow HeyGen's full talking-head workflow

`find_skill` returns HeyGen's "talking-head" workflow. That is a full edited
production: the avatar render is only A-roll, followed by B-roll, generated
images, motion graphics and a coded edit in HeyGen's sandbox. The user asked
for **presenter-led videos only**, so this skill keeps the parts that apply
(choosing the look, confirming the script, voice capabilities, submit once,
the polling loop, the engine fallback, no `show_video`) and leaves out the
edit. Don't call `find_skill` on every run: it is large, and its scope is
wider than this skill's. Re-read it when re-verifying this file.

## Tools this skill never calls

Social: `connect_social_account`, `publish_video_to_social`,
`publish_video_to_social_platforms`, `cancel_social_post`. Billing:
`show_subscription_action`, `cancel_subscription`,
`continue_subscription_cancellation`. Destructive: every `delete_*`.
Creation of avatars and voices: `create_digital_twin`,
`create_avatar_consent`, `create_photo_avatar`, `create_prompt_avatar`,
`clone_voice`, `design_voice`, `create_professional_voice`. Other generators:
`create_video_agent`, `text_to_video`, `image_to_video`, `reference_to_video`,
`create_video_from_image`, `create_video_from_studio`,
`create_video_from_cinematic_avatar`, `create_video_remix`.
