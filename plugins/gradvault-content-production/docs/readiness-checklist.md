# Readiness checklist

What must happen, in order, before this system produces real TheGradVault
content and spends anything. Every step is yours to start; Claude does
none of them on its own. Tick each one as it is done.

## 1. Before real material (development → onboarding)

- [ ] Read [limitations.md](limitations.md) and the
      [capability matrix](capability-matrix.md).
- [ ] Choose the private workspace folder (outside any public repository)
      and create it: `gv.py init <folder>`.
- [ ] Fill in `gradvault.toml`: brand colours, fonts, tone; enabled
      languages and, for each, the fluent reviewers allowed to approve it
      (`[languages.reviewers]`); video look and voice ids (only your own);
      `video.aspect = "16:9"` until vertical layouts are designed; under
      `[visibility]` the pages you have, your website, channel and playlists.
- [ ] Decide where the guard hook runs. Installed from the marketplace, the
      plugin runs it on every HeyGen call. With the linked copy on this
      machine it runs only after a skill is invoked; to cover every
      session, add it to `~/.claude/settings.json`.
- [ ] `gv.py doctor` shows every tool you need (LibreOffice and Poppler for
      previews and for the slides and diagrams in videos; FFmpeg for video).
- [ ] Move to onboarding: `gv.py phase set onboarding --note "<your words>"`.

## 2. Curriculum (onboarding)

- [ ] Ingest `TheGradVault_V2.docx` (the original is only read).
- [ ] Review the draft curriculum, answer its open questions, and approve
      it in your words.

## 3. Sources (gathering)

- [ ] `gv.py phase set gathering --note "<your words>"`.
- [ ] Ingest your teaching material; provide transcripts for audio and
      video; resolve contradictions and dated statements.
- [ ] Coverage and gap reports reviewed; missing material gathered or the
      gaps accepted.

## 4. First real lesson (readiness)

- [ ] `gv.py phase set readiness --note "<your words>"`.
- [ ] One master lesson written, fact-checked by reviewer sub-agents, and
      approved by you.
- [ ] Its guide, checklist, deck and quiz built; previews looked at; each
      file signed off or sent back.
- [ ] `gv.py qa run L-xx-yy --write`: no automated failures; the human
      checklist worked through.
- [ ] One translation (if wanted) drafted, checked, and approved by a
      named fluent reviewer.

## 5. First paid action (production), one at a time

Each item needs the production phase, a quote, and your yes in that same
session. None is required; each turns an "awaiting live verification" row
into a verified one.

- [ ] `gv.py phase set production --note "<your words>" --session ...`.
- [ ] Keep video runs inside the workspace's `videos/` folder: the video
      skill used on its own outside a workspace can no longer render.
- [ ] **One voice recording** for one approved storyboard. Check: it says
      exactly the storyboard's words (`gv.py video voice`); the review cut
      sounds right from beginning to end; credits recorded.
- [ ] **One avatar render** of its beginning and end. Check: one
      submission only; the ledger records the id; polling never resubmits;
      the MP4 and captions download; the final composes; both joins between
      the render and the voice sound natural; credits recorded.
- [ ] **Status after an interruption**: close the session mid-render, run
      `gv.py recover` in a new one, and confirm it polls rather than
      resubmits.
- [ ] (Optional) **One native studio render**, if you want HeyGen's own
      multi-scene output.
- [ ] (Optional) **One translated render** in your own voice (a language
      with `heygen_voice`, e.g. French).
- [ ] (Optional) **One dub** of a short English render (needs an asset
      upload first: another yes).
- [ ] Update [capability-matrix.md](capability-matrix.md) and the skill's
      `references/capabilities.md` with what each live run showed.

## 6. Ongoing

- [ ] Before each batch: `gv.py stale`, `gv.py update --dry-run`, then
      `gv.py qa run --write`.
- [ ] Re-check HeyGen plan, voice languages and dubbing languages
      (read-only calls) when the plan changes, and at least monthly.
- [ ] Before you post: read the texts and look at the picture that came with
      the item (`gv.py visibility list`).
- [ ] Record what you post yourself:
      `gv.py deliverables published <id> --where ... --note ...`.
