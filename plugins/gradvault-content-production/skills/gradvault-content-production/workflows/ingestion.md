# Resource ingestion and inventory

Apply the [shared teaching and editorial guide](../references/teaching.md) to all outputs and user reports.

Goal: register every teaching resource once, keep the registry current as
files are added or changed, and surface what a person must look at:
duplicates, near-duplicates, dated or time-sensitive statements,
contradictions, files without readable text.

## Ingest

1. Material in the workspace goes under `sources/` (any sub-folders).
   Outside folders (a Google Drive download, a USB stick) are ingested with
   `--copy`, which snapshots them into `sources/` first; add
   `--origin <URL>` when you know where they came from. A snapshot is tied
   to the file it was copied from: copying that file again after it
   changed updates the snapshot and records a new revision of the same
   source, while a different file with the same name gets its own
   snapshot (`name-2.ext`) and id.
2. `gv.py ingest <file-or-folder> [--copy] [--origin URL]`. It is
   incremental and safe to repeat:
   - `new` and `changed` files are extracted (txt, md, srt, vtt, docx, pptx,
     pdf, html; doc, rtf and odt through macOS textutil);
   - `unchanged` files are skipped by hash; `missing` files are marked;
     a file that comes back is `restored`;
   - byte-identical copies become `duplicate` (the copy-named file is the
     duplicate); near-identical text is listed as `near-duplicate`;
   - a changed file keeps its earlier text, so old citations still resolve,
     and lessons citing it become outdated; a superseded file that changes
     stays superseded;
   - extracted text is stored with its hash. If a stored extraction was
     edited or lost, ingest extracts it again (`repaired`); until then
     nothing may cite it and lessons citing it show as outdated.
   Two ingests at once are safe: each plans again under the workspace lock
   before it records anything, so one path is never registered twice.
   Each run writes `reports/ingest-<time>.md`.
3. Act on what it reports:
   - `needs-read-tool` (images, scanned PDFs): read the file with your file
     reader, save the text, then
     `gv.py sources attach-text <S-id> --file <text file> --method read-tool`.
     Say it was read by you, not extracted. attach-text works only on
     sources that are `needs-read-tool` or `needs-transcript` (or were
     attached before): a file with its own text layer keeps the text
     extracted from it. Attaching again (a corrected reading) keeps the old
     text in the revisions and makes lessons citing it outdated.
   - `needs-transcript` (audio or video): ask the user for a transcript
     (`.srt`, `.vtt`, `.txt` or `.docx`) with the same name. Do not
     transcribe by guessing. A transcript placed beside the media file is
     linked automatically on the next ingest.
   - `unsupported`: tell the user which export would work (for example
     Keynote to PDF).
   - Google Drive and YouTube: use only material the user has authorised and
     downloaded (or that an authorised connector fetched into `sources/`).
     For YouTube, ask for the caption file; nothing here downloads videos.
4. **Dated and time-sensitive lines** (old years, deadlines, fees,
   "currently") are prompts, not findings. When one would reach a lesson,
   open an issue: `gv.py issues add --kind outdated --summary "…" --ref S-id:Lx`.
5. **Contradictions:** when two sources disagree, record it and ask the
   user. Never choose for them:
   `gv.py issues add --kind contradiction --summary "…" --ref A:Lx --ref B:Ly [--topic T-…] [--lesson L-…]`.
   When the user decides: `gv.py issues resolve <I-id> --note "<their decision>"`.
6. **A newer version of a document:** `gv.py sources supersede <old> --by
   <new> --note "…"`. Superseded sources cannot be cited.

## Inventory

`gv.py inventory --write` writes `reports/inventory.md` and
`reports/inventory.csv`: every source with its kind, status, extraction,
words, mapped topics, review lines and provenance, plus lists of unmapped
sources and sources needing the user's action. `gv.py sources check`
re-hashes every file without extracting, to spot changes quickly.

## Hand-off

Counts by action; files needing the user (read-tool, transcript, export);
duplicates and near-duplicates; dated or time-sensitive lines worth review;
issues opened. Originals were only read.
