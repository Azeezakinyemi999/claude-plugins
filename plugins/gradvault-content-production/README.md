# gradvault-content-production

Three Claude Code skills for producing TheGradVault's educational content from
the creator's own material:

- **gradvault-content-production** coordinates everything: curriculum
  onboarding, incremental ingestion of sources, coverage and gaps, versioned
  master lessons with every claim traced to a quote, Word and PDF documents,
  editable PowerPoint decks, assessments, multi-scene video storyboards and
  local video composition (the presenter at the beginning and the end, their
  voice in between), translations with a fluent-review gate, the brand's logo
  on all of it, quality checks, and a production manifest that knows what is
  outdated.
- **gradvault-video-production** renders presenter videos with the
  creator's own HeyGen avatar and voice, through a job ledger that never
  submits the same job twice.
- **gradvault-social-media-visibility** follows both by itself. When a video,
  a picture or the documents of a lesson are finished, it makes what helps
  people find them: search words, titles, a thumbnail, the description with
  chapters, tags, a comment to pin, and one post for each of the creator's
  pages. From a video it also fills folders to post from: upright clips,
  slides to swipe, questions and texts, sorted by page. It prepares; the
  creator posts.

Nothing here publishes, schedules, connects social accounts or changes a
subscription. A HeyGen call that spends credits or plan allowance needs the
workspace in its production phase and the user's yes, given in the current
session, to a quote for that exact request. A guard hook enforces this.

## Install

For a local checkout, start Claude Code with `claude --plugin-dir /absolute/path/to/gradvault-content-production` in a clean session without duplicate skill links. Check the three names in /skills and try a synthetic status request with external tools disabled. Marketplace instructions below require a published revision containing the plugin.

```text
/plugin marketplace add Azeezakinyemi999/claude-plugins
/plugin install gradvault-content-production@research-tools
```

Then, once per machine, `python3 <skill>/scripts/gv.py doctor` and, with the
user's yes, `gv.py doctor --setup` (a private Python environment, about
80 MB). FFmpeg, LibreOffice, Poppler and Graphviz are optional; `doctor`
says what each one adds.

## Documents

| Document | What it covers |
|---|---|
| [docs/usage.md](docs/usage.md) | first-time setup, phases, and example commands for all 19 modes |
| [docs/architecture.md](docs/architecture.md) | how the parts fit: workspace, manifest, outdated detection, spending control, video, languages |
| [docs/capability-matrix.md](docs/capability-matrix.md) | every brief requirement and mode, labelled verified, mock-tested, awaiting live verification or unsupported |
| [docs/test-results.md](docs/test-results.md) | the test suites and their latest results |
| [docs/limitations.md](docs/limitations.md) | what the system cannot do, or has not been shown to do |
| [docs/troubleshooting.md](docs/troubleshooting.md) | errors and what to do about them |
| [docs/readiness-checklist.md](docs/readiness-checklist.md) | what must happen before real production starts |
| [CHANGELOG.md](CHANGELOG.md) | versions |

## Tests

```bash
~/.cache/gradvault-content-production/venv/bin/python -m pytest tests -q
```

The suite uses synthetic material only and makes no HeyGen call. Tests that
need FFmpeg or LibreOffice are skipped where those are missing.

## Isolated review

For text inspection only, start in a folder containing just the exported text and run `sh /absolute/plugin/path/review-only.sh`. This profile requests Read alone, disables MCP and removes shell access. Check host support and the active tool list before supplying private data. Use a separate offline operator session for local builds. The profile cannot run gv.py.

The registered spending guard now requests host confirmation after local authorization. A local phase or approval note is a record of intent and cannot authenticate a person. A declined prompt still consumes the local reservation. Check status before a new approval. Keep paid integrations unavailable until interactive confirmation, identity and available allowance have been checked on the target host.

For generic avatar and studio approvals, configure both video.avatar_look_id and video.voice_id first. Missing or mismatched scene identities are refused. The dry check option `--mock-credits AVAILABLE REQUIRED` simulates an allowance decision only. It cannot query a live balance.

If Claude Code is installed outside PATH, set CLAUDE_CODE_BIN to the absolute path of a trusted local Claude Code executable. The review launcher accepts only its default interactive mode and --print, which reads the request on stdin without saving session history. Invoke /gradvault-content-production:gradvault-content-production for curriculum review or /gradvault-content-production:gradvault-video-production for script review. Export only the intended text to an otherwise empty review folder. The launcher restricts tools but does not make model inference offline. Check the selected inference service and data permissions first. Keep the original and the production workspace outside the review folder.

After registering a copy of the curriculum, use the plugin's private Python environment to run `python skills/gradvault-content-production/scripts/review_export.py WORKSPACE SOURCE_ID NEW_FOLDER` from the plugin directory. Check the resulting course.md before sharing it. The export preserves numbered DOCX heading levels using the curriculum outline and refuses an existing destination folder. Run review-only.sh from inside NEW_FOLDER using its absolute path. This step does not approve a curriculum or authorize production.
