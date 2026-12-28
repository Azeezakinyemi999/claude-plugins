#!/usr/bin/env python3
"""Inventory teaching material and extract its text, without touching the inputs.

Part of the gradvault-video-production skill. Give it one file or a folder
(searched recursively). For every readable source it writes one UTF-8 .txt
into --out, with [Page N] / [Slide N] markers so a script line can be traced
back to the original, and it writes an inventory (JSON) that records each
file's type, hash, extraction method and status.

Statuses in the inventory:
  ok               text extracted
  thin             fewer than --min-words words (check it is the right file)
  needs-read-tool  no text layer here (image, scanned PDF, or no pdftotext):
                   read it with the agent's file reader instead
  duplicate        byte-identical to an earlier file (same_as says which)
  unsupported      a type this script cannot read; the note says what to do
  error            reading failed; the note has the reason

Standard library only (Python 3.7+). Uses `pdftotext` (poppler) for PDFs and
macOS `textutil` for .doc/.rtf/.odt when they are installed; otherwise those
files are marked needs-read-tool or unsupported, never guessed.

Examples:
  python3 extract_sources.py notes/ --out RUN/sources --inventory RUN/inventory.json
  python3 extract_sources.py lecture.docx --out RUN/sources --inventory RUN/inventory.json --dry-run
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from xml.etree import ElementTree as ET

TEXT_EXT = {".txt", ".md", ".markdown"}
CAPTION_EXT = {".srt", ".vtt"}
DOCX_EXT = {".docx"}
PPTX_EXT = {".pptx"}
PDF_EXT = {".pdf"}
HTML_EXT = {".html", ".htm"}
TEXTUTIL_EXT = {".doc", ".rtf", ".odt"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".tif", ".tiff", ".bmp"}
MEDIA_EXT = {".mp3", ".m4a", ".wav", ".aac", ".mp4", ".mov", ".m4v", ".webm", ".mkv"}
EXPORT_FIRST = {".key": "Keynote", ".pages": "Pages", ".numbers": "Numbers", ".ppt": "PowerPoint 97"}

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def slugify(name, limit=48):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s[:limit].rstrip("-")) or "source"


def read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def from_captions(text):
    """Strip cue numbers, timestamps and tags; drop auto-caption repeats."""
    out, last = [], None
    ts = re.compile(r"^\s*\d{1,2}:\d{2}(:\d{2})?[.,]\d{1,3}\s*-->")
    in_note = False
    for line in text.splitlines():
        s = line.strip()
        if s.upper().startswith("WEBVTT"):
            continue
        if s.startswith("NOTE") or s.startswith("STYLE") or s.startswith("REGION"):
            in_note = True
            continue
        if in_note:
            if not s:
                in_note = False
            continue
        if not s or s.isdigit() or ts.match(s):
            continue
        s = re.sub(r"<[^>]+>", "", s).strip()
        if s and s != last:
            out.append(s)
            last = s
    return "\n".join(out)


def from_docx(path):
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    lines = []
    for p in root.iter(W + "p"):
        style = p.find(f"{W}pPr/{W}pStyle")
        parts = []
        for node in p.iter():
            if node.tag == W + "t" and node.text:
                parts.append(node.text)
            elif node.tag == W + "tab":
                parts.append("\t")
            elif node.tag in (W + "br", W + "cr"):
                parts.append("\n")
        text = "".join(parts).strip()
        if not text:
            continue
        sval = style.get(W + "val", "") if style is not None else ""
        if sval.lower().startswith("heading") or sval.lower() == "title":
            text = "## " + text
        lines.append(text)
    return "\n".join(lines)


def _slide_paragraphs(xml_bytes):
    root = ET.fromstring(xml_bytes)
    paras = []
    for p in root.iter(A + "p"):
        t = "".join(n.text or "" for n in p.iter(A + "t")).strip()
        if t:
            paras.append(t)
    return paras


def from_pptx(path):
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        slides = sorted(
            (int(m.group(1)), n)
            for n in names
            for m in [re.match(r"ppt/slides/slide(\d+)\.xml$", n)]
            if m
        )
        blocks = []
        for num, name in slides:
            blocks.append(f"[Slide {num}]")
            blocks.extend(_slide_paragraphs(z.read(name)))
            rels = f"ppt/slides/_rels/slide{num}.xml.rels"
            if rels in names:
                for rel in ET.fromstring(z.read(rels)).iter(REL + "Relationship"):
                    target = rel.get("Target", "")
                    if "notesSlide" in target:
                        note = "ppt/notesSlides/" + os.path.basename(target)
                        if note in names:
                            paras = [p for p in _slide_paragraphs(z.read(note)) if not p.isdigit()]
                            if paras:
                                blocks.append(f"[Slide {num} notes]")
                                blocks.extend(paras)
            blocks.append("")
    return "\n".join(blocks).strip()


def from_pdf(path):
    tool = shutil.which("pdftotext")
    if not tool:
        return None, "pdftotext not installed: read this PDF with the file reader"
    res = subprocess.run([tool, "-layout", "-enc", "UTF-8", path, "-"],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    if res.returncode != 0:
        return None, "pdftotext failed: " + res.stderr.decode("utf-8", "replace").strip()[:200]
    pages = res.stdout.decode("utf-8", "replace").split("\f")
    out = []
    for i, page in enumerate(pages, 1):
        body = "\n".join(l.rstrip() for l in page.splitlines()).strip()
        if body:
            out.append(f"[Page {i}]\n{body}")
    text = "\n\n".join(out)
    if len(text.split()) < 5:
        return None, "no text layer (scanned?): read this PDF with the file reader"
    return text, "pdftotext"


def from_html(text):
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</h\d>|</li>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return "\n".join(l.strip() for l in text.splitlines() if l.strip())


def from_textutil(path):
    tool = shutil.which("textutil")
    if not tool:
        return None
    res = subprocess.run([tool, "-convert", "txt", "-stdout", path],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    if res.returncode != 0:
        return None
    return res.stdout.decode("utf-8", "replace")


def classify(ext):
    for group, kind in ((TEXT_EXT, "text"), (CAPTION_EXT, "captions"), (DOCX_EXT, "docx"),
                        (PPTX_EXT, "pptx"), (PDF_EXT, "pdf"), (HTML_EXT, "html"),
                        (TEXTUTIL_EXT, "textutil"), (IMAGE_EXT, "image"), (MEDIA_EXT, "media")):
        if ext in group:
            return kind
    if ext in EXPORT_FIRST:
        return "export-first"
    return "other"


def gather(inputs, out_dir):
    out_abs = os.path.abspath(out_dir)
    found = []
    for inp in inputs:
        if os.path.isfile(inp):
            found.append((inp, os.path.basename(inp)))
            continue
        if not os.path.isdir(inp):
            print(f"error: not found: {inp}", file=sys.stderr)
            sys.exit(2)
        for dirpath, dirnames, files in os.walk(inp):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".")
                                 and os.path.abspath(os.path.join(dirpath, d)) != out_abs)
            for f in sorted(files):
                if f.startswith(".") or f.startswith("~$"):
                    continue
                p = os.path.join(dirpath, f)
                found.append((p, os.path.relpath(p, inp)))
    return found


def extract(path, kind):
    """Return (text or None, method, status, note)."""
    if kind == "text":
        return read_text(path), "plain text", "ok", ""
    if kind == "captions":
        return from_captions(read_text(path)), "caption cues stripped", "ok", ""
    if kind == "docx":
        return from_docx(path), "docx xml", "ok", ""
    if kind == "pptx":
        return from_pptx(path), "pptx slides + notes", "ok", ""
    if kind == "pdf":
        text, how = from_pdf(path)
        if text is None:
            return None, "", "needs-read-tool", how
        return text, how, "ok", ""
    if kind == "html":
        return from_html(read_text(path)), "html stripped", "ok", ""
    if kind == "textutil":
        text = from_textutil(path)
        if text is None:
            return None, "", "unsupported", "export it as .docx, .txt or .pdf (textutil unavailable)"
        return text, "textutil", "ok", ""
    if kind == "image":
        return None, "", "needs-read-tool", "image: read it with the file reader if it holds text"
    if kind == "media":
        return None, "", "unsupported", "audio/video: supply a transcript (.txt/.srt/.vtt/.docx)"
    if kind == "export-first":
        return None, "", "unsupported", "export it to PDF, PPTX or DOCX first"
    return None, "", "unsupported", "unknown file type"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="a file or folder of teaching material (read-only)")
    ap.add_argument("--out", required=True, help="folder for the extracted .txt files (e.g. RUN/sources)")
    ap.add_argument("--inventory", required=True, help="inventory JSON to write (e.g. RUN/inventory.json)")
    ap.add_argument("--min-words", type=int, default=40, help="below this a source is marked thin (default 40)")
    ap.add_argument("--dry-run", action="store_true", help="list what would be extracted; write nothing")
    args = ap.parse_args()

    files = gather(args.inputs, args.out)
    if not files:
        print("No files found.", file=sys.stderr)
        sys.exit(1)

    seen, records = {}, []
    width = max(2, len(str(len(files))))
    for i, (path, rel) in enumerate(files, 1):
        ext = os.path.splitext(path)[1].lower()
        kind = classify(ext)
        rec = {"index": i, "path": rel, "type": kind, "bytes": os.path.getsize(path),
               "sha256": None, "method": "", "status": "", "note": "", "words": 0, "out": None}
        try:
            rec["sha256"] = sha256(path)
        except OSError as e:
            rec.update(status="error", note=str(e))
            records.append(rec)
            continue
        if rec["sha256"] in seen:
            rec.update(status="duplicate", note="same_as " + seen[rec["sha256"]])
            records.append(rec)
            continue
        seen[rec["sha256"]] = rel
        if args.dry_run:
            rec.update(status="planned", method=kind)
            records.append(rec)
            continue
        try:
            text, method, status, note = extract(path, kind)
        except Exception as e:  # corrupt zip, bad xml, timeout
            text, method, status, note = None, "", "error", f"{type(e).__name__}: {e}"[:300]
        rec.update(method=method, status=status, note=note)
        if text is not None:
            text = text.strip()
            rec["words"] = len(text.split())
            if rec["words"] < args.min_words:
                rec["status"] = "thin"
                rec["note"] = f"only {rec['words']} words"
            name = f"{str(i).zfill(width)}-{slugify(os.path.splitext(os.path.basename(rel))[0])}.txt"
            os.makedirs(args.out, exist_ok=True)
            with open(os.path.join(args.out, name), "w", encoding="utf-8") as f:
                f.write(f"# source: {rel}\n# method: {method}\n\n{text}\n")
            rec["out"] = name
        records.append(rec)

    summary = {}
    for r in records:
        summary[r["status"]] = summary.get(r["status"], 0) + 1
    inv = {"generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "inputs": [os.path.basename(os.path.normpath(p)) for p in args.inputs],
           "summary": summary, "files": records}

    for r in records:
        extra = f" -> {r['out']}" if r["out"] else ""
        note = f" ({r['note']})" if r["note"] else ""
        print(f"{r['status']:>15}  {r['path']}{extra}{note}")
    print("summary:", ", ".join(f"{k} {v}" for k, v in sorted(summary.items())))
    if args.dry_run:
        print("dry run: nothing written")
        return
    os.makedirs(os.path.dirname(os.path.abspath(args.inventory)), exist_ok=True)
    with open(args.inventory, "w", encoding="utf-8") as f:
        json.dump(inv, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
