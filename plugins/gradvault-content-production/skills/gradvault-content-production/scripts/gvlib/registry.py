"""The source registry: incremental ingestion into the manifest.

Each file gets a stable id (S-xxxxxxxx) bound to its path. Re-ingesting is
cheap and safe: unchanged files are skipped by hash, changed files get a new
revision (lessons citing the old one become outdated), byte-identical copies
are recorded as duplicates, near-identical text is flagged, and files that
disappeared are marked missing. A superseded source stays superseded when
its file changes. Originals are only read, never changed; `--copy`
snapshots outside files into sources/ first, keyed by where they came from,
so copying a changed original again is a new revision of the same source.

Extracted text is stored with its hash. Reading it checks the hash, so a
hand-edited extraction is refused (and makes the lessons citing it
outdated); `gv.py ingest` re-extracts a damaged automatic extraction.

Ingest extracts text outside the workspace lock (it can be slow), then
plans again inside it, so two ingests running at once never register one
path twice.

Text extraction reuses gradvault-video-production's extract_sources.py.
"""
from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from . import jsonio, textscan
from .env import VIDEO_SKILL_DIR
from .manifest import Workspace

if str(VIDEO_SKILL_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(VIDEO_SKILL_DIR / "scripts"))
import extract_sources as _ex  # noqa: E402

USABLE = {"ok", "thin", "via-read-tool", "via-transcript"}
THIN_WORDS = 40
TRANSCRIPT_EXT = (".srt", ".vtt", ".txt", ".docx", ".md")
COPY_NAME = re.compile(r"(\bcopy\b|kopie|\(\d+\)$|[-_ ]\d+$|[-_ ]copy$)", re.I)
SKIP_DIRS = {".gradvault", "deliverables", "reports", "lessons", "videos", "glossary", "curriculum", "assets"}


def usable(rec: Dict[str, Any]) -> bool:
    return rec.get("status") == "active" and rec.get("extraction") in USABLE


def _files(layout, paths: Iterable[str]) -> List[Path]:
    out: List[Path] = []
    for p in paths:
        p = Path(p).expanduser().resolve()
        if p.is_file():
            out.append(p)
            continue
        if not p.is_dir():
            raise FileNotFoundError(f"not found: {p}")
        for dirpath, dirnames, files in os.walk(p):
            d = Path(dirpath)
            keep = []
            for name in sorted(dirnames):
                full = d / name
                if name.startswith("."):
                    continue
                if full.parent == layout.root and name in SKIP_DIRS:
                    continue  # the workspace's own outputs are never sources
                keep.append(name)
            dirnames[:] = keep
            for f in sorted(files):
                if not f.startswith(".") and not f.startswith("~$") and not f.endswith(".tmp"):
                    out.append(d / f)
    return out


def _copied(m: Dict[str, Any], src: Path) -> Optional[Dict[str, Any]]:
    """The source a `--copy` of `src` made before, if any."""
    key = str(src)
    for rec in m["sources"].values():
        if rec.get("copied_from") == key:
            return rec
    return None


def _snapshot(layout, m: Dict[str, Any], src: Path, dry_run: bool = False) -> Path:
    """Copy an outside file into sources/. The same original always goes to
    the same snapshot (so a change is a revision of that source); a different
    file is never overwritten. In a dry run, only say where it would go."""
    try:
        src.relative_to(layout.sources)
        return src
    except ValueError:
        pass
    prev = _copied(m, src)
    if prev is not None:
        dest = layout.abs(prev["path"])
        if not dry_run and (not dest.exists() or jsonio.sha256_file(dest) != jsonio.sha256_file(src)):
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(f".{dest.name}.copy.tmp")
            shutil.copy2(src, tmp)
            tmp.replace(dest)
        return dest
    taken = {rec["path"] for rec in m["sources"].values()}
    dest = layout.sources / src.name
    n = 2
    while True:
        if dest.exists():
            if jsonio.sha256_file(dest) == jsonio.sha256_file(src):
                return dest           # the same bytes are already there
        elif layout.rel(dest) not in taken:
            break                     # free (a registered but missing path is not)
        dest = layout.sources / f"{src.stem}-{n}{src.suffix}"
        n += 1
    if dry_run:
        return dest
    layout.sources.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)
    return dest


def _extract(path: Path) -> Dict[str, Any]:
    kind = _ex.classify(path.suffix.lower())
    try:
        text, method, status, note = _ex.extract(str(path), kind)
    except Exception as e:  # a broken file must not stop the batch
        text, method, status, note = None, "", "error", f"{type(e).__name__}: {e}"[:300]
    if kind == "media" and status == "unsupported":
        status, note = "needs-transcript", "audio/video: add a transcript (.srt/.vtt/.txt/.docx) with the same name"
    n = len(text.split()) if text else 0
    if status == "ok" and n < THIN_WORDS:
        status = "thin"
    return {"kind": kind, "text": text, "method": method, "extraction": status, "note": note, "words": n}


def _store_text(layout, sid: str, sha: str, text: str, tag: str = "") -> str:
    p = layout.extracted / sid / f"{sha[:12]}{tag}.txt"
    jsonio.write_text(p, text)
    return layout.rel(p)


class TextChanged(ValueError):
    """The stored extraction no longer matches the hash recorded with it."""


def text_problem(ws: Workspace, rec: Dict[str, Any]) -> Optional[str]:
    """Why a source's stored text cannot be trusted, or None (also None for
    records written before text hashes were kept)."""
    rel, want = rec.get("text"), rec.get("text_sha256")
    if not rel or not want:
        return None
    p = ws.layout.abs(rel)
    if not p.is_file():
        return f"the extracted text of {rec['id']} ({rel}) is missing"
    if jsonio.sha256_text(p.read_text(encoding="utf-8")) != want:
        return f"the extracted text of {rec['id']} ({rel}) was changed after it was recorded"
    return None


def text_of(ws: Workspace, rec: Dict[str, Any]) -> str:
    """A source's extracted text, checked against its recorded hash."""
    rel = rec.get("text")
    if not rel:
        raise ValueError(f"{rec['id']} has no extracted text ({rec.get('extraction')}: {rec.get('note', '')})")
    why = text_problem(ws, rec)
    if why:
        fix = ("run `gv.py ingest` on its file to extract it again" if rec.get("extraction") in ("ok", "thin")
               else "attach the text again with `gv.py sources attach-text`")
        raise TextChanged(f"{why}; nothing may cite it until you {fix}")
    return ws.layout.abs(rel).read_text(encoding="utf-8")


def _shingle_index(ws: Workspace, sources: Dict[str, Any], skip: Iterable[str] = ()) -> Dict[str, set]:
    out = {}
    for sid, rec in sources.items():
        if sid in skip or not usable(rec):
            continue
        try:
            out[sid] = textscan.shingles(text_of(ws, rec))
        except (OSError, ValueError):
            continue
    return out


def _refresh_matches(ws: Workspace, sources: Dict[str, Any]) -> None:
    # A changed or missing source also invalidates its neighbours' matches.
    index = _shingle_index(ws, sources)
    for sid, rec in sources.items():
        rec["near_duplicates"] = textscan.near_duplicates(
            index[sid], {k: v for k, v in index.items() if k != sid}
        ) if sid in index else []


def _plan(ws: Workspace, m: Dict[str, Any], entries, roots: List[Path]):
    """What ingest would do to manifest `m`: (rows, plans, missing). Run once
    to decide what to extract, and again under the lock to apply."""
    lay = ws.layout
    rows: List[Dict[str, Any]] = []
    plans = []
    by_path: Dict[str, str] = {}
    for sid, rec in m["sources"].items():
        if by_path.get(rec["path"]) is None or m["sources"][by_path[rec["path"]]]["status"] != "active":
            by_path[rec["path"]] = sid
    by_sha = {rec["sha256"]: sid for sid, rec in m["sources"].items()
              if rec["status"] in ("active", "superseded") and rec.get("sha256")}
    planned = set()
    for f, target, rel, sha, copied_from in entries:
        if rel in planned:
            continue
        planned.add(rel)
        sid = by_path.get(rel)
        if sid and sid in m["sources"]:
            rec = m["sources"][sid]
            if rec["sha256"] == sha:
                if rec["status"] == "missing":
                    plans.append(("restored", sid, target, rel, sha, copied_from))
                elif rec["status"] == "active" and rec.get("extraction") in ("ok", "thin") and text_problem(ws, rec):
                    plans.append(("repaired", sid, target, rel, sha, copied_from))
                else:
                    rows.append({"id": sid, "path": rel, "action": "unchanged"})
                continue
            plans.append(("changed", sid, target, rel, sha, copied_from))
        elif sha in by_sha:
            plans.append(("duplicate", jsonio.new_id("S"), target, rel, sha, copied_from))
        else:
            plans.append(("new", jsonio.new_id("S"), target, rel, sha, copied_from))
            by_sha[sha] = plans[-1][1]
    seen = {e[2] for e in entries} | {lay.rel(e[0]) for e in entries}
    missing = []
    for sid, rec in m["sources"].items():
        if rec["status"] in ("missing", "superseded") or rec["path"] in seen:
            continue
        p = lay.abs(rec["path"])
        if any(_is_under(p, r) for r in roots) and not p.exists():
            missing.append(sid)
    return rows, plans, missing


def ingest(ws: Workspace, paths: List[str], origin: Optional[str] = None, copy: bool = False,
           dry_run: bool = False, today: Optional[_dt.date] = None) -> Dict[str, Any]:
    """Register or refresh sources. Returns a summary with one row per file."""
    lay = ws.layout
    today = today or _dt.date.today()
    # Copies sort after originals, so among byte-identical files the one
    # without a copy-style name becomes the original.
    files = sorted(_files(lay, paths), key=lambda f: (bool(COPY_NAME.search(f.stem)), len(f.name), str(f)))
    roots = [Path(p).expanduser().resolve() for p in paths]
    m = ws.load()
    entries = []
    for f in files:
        target, copied_from = f, None
        if copy:
            target = _snapshot(lay, m, f, dry_run)
            copied_from = str(f) if target != f else None
        entries.append((f, target, lay.rel(target), jsonio.sha256_file(f), copied_from))
    rows, plans, missing = _plan(ws, m, entries, roots)
    if dry_run:
        rows += [{"id": sid, "path": rel, "action": act} for act, sid, _, rel, _, _ in plans]
        rows += [{"id": sid, "path": m["sources"][sid]["path"], "action": "missing"} for sid in missing]
        return {"dry_run": True, "rows": rows, "counts": _count(rows)}

    # extraction is slow: do it before taking the lock, keyed by path and hash
    extracted: Dict[Any, Dict[str, Any]] = {}
    for act, _sid, target, rel, sha, _c in plans:
        if act in ("new", "changed", "repaired"):
            extracted[(rel, sha)] = _extract(target)
    t = jsonio.now()
    with ws.transaction() as mm:
        # plan again: another ingest may have registered these files meanwhile
        rows, plans, missing = _plan(ws, mm, entries, roots)
        for act, sid, target, rel, sha, copied_from in plans:
            st = target.stat()
            if act == "duplicate":
                orig = next((k for k, r in mm["sources"].items()
                             if r.get("sha256") == sha and r["status"] in ("active", "superseded")), None)
                mm["sources"][sid] = _record(sid, rel, sha, st, origin, t, kind=_ex.classify(target.suffix.lower()),
                                             status="duplicate", extraction="skipped",
                                             note=f"byte-identical to {orig}", duplicate_of=orig)
                if copied_from:
                    mm["sources"][sid]["copied_from"] = copied_from
                rows.append({"id": sid, "path": rel, "action": "duplicate", "of": orig})
                continue
            if act == "restored":
                mm["sources"][sid].update(status="active", updated=t)
                rows.append({"id": sid, "path": rel, "action": "restored"})
                continue
            ex = extracted.get((rel, sha)) or _extract(target)
            text_path = _store_text(lay, sid, sha, ex["text"]) if ex["text"] else None
            flags = {"dated": [], "time_sensitive": []}
            title = target.stem
            if ex["text"]:
                flags = textscan.scan_flags(ex["text"], today.year)
                title = textscan.title_of(ex["text"], target.stem)
            row: Dict[str, Any] = {"id": sid, "path": rel, "action": act}
            if act == "new":
                rec = _record(sid, rel, sha, st, origin, t, kind=ex["kind"], status="active",
                              extraction=ex["extraction"], note=ex["note"])
                mm["sources"][sid] = rec
            elif act == "repaired":
                rec = mm["sources"][sid]
                rec.update(updated=t)
            else:
                rec = mm["sources"][sid]
                rec["revisions"].append({"sha256": rec["sha256"], "text": rec.get("text"),
                                         "text_sha256": rec.get("text_sha256"), "until": t})
                kept = rec["status"] == "superseded"   # a newer source replaced it; a file change does not undo that
                rec.update(sha256=sha, size=st.st_size, status="superseded" if kept else "active",
                           extraction=ex["extraction"], duplicate_of=None, updated=t,
                           note=rec["note"] if kept else ex["note"])
                if kept:
                    row["note"] = f"still superseded by {rec.get('superseded_by')}"
            rec.update(title=title, words=ex["words"], method=ex["method"], text=text_path,
                       text_sha256=jsonio.sha256_text(ex["text"]) if ex["text"] else None,
                       flags={k: len(v) for k, v in flags.items()}, flag_lines=flags)
            if origin and not rec.get("origin"):
                rec["origin"] = origin
            if copied_from:
                rec["copied_from"] = copied_from
            row.update(extraction=ex["extraction"], words=ex["words"], flags=rec["flags"])
            rows.append(row)
        for _f, _t, rel, _sha, copied_from in entries:
            rec = next((r for r in mm["sources"].values() if r["path"] == rel), None) if copied_from else None
            if rec is not None and not rec.get("copied_from"):
                rec["copied_from"] = copied_from     # an older --copy: remember where it came from
        for sid in missing:
            mm["sources"][sid]["status"] = "missing"
            mm["sources"][sid]["updated"] = t
            rows.append({"id": sid, "path": mm["sources"][sid]["path"], "action": "missing"})
        # transcripts next to media files
        _link_transcripts(mm["sources"], lay)
        if plans or missing:
            _refresh_matches(ws, mm["sources"])
            for row in rows:
                matches = mm["sources"].get(row.get("id"), {}).get("near_duplicates")
                if matches:
                    row["near_duplicates"] = [x["id"] for x in matches]
    ws.event("ingest", paths=[str(p) for p in paths], counts=_count(rows), origin=origin)
    return {"dry_run": False, "rows": rows, "counts": _count(rows)}


def _is_under(p: Path, root: Path) -> bool:
    try:
        p.resolve().relative_to(root)
        return True
    except ValueError:
        return p.resolve() == root


def _record(sid, rel, sha, st, origin, t, *, kind, status, extraction, note, duplicate_of=None):
    return {"id": sid, "path": rel, "origin": origin, "kind": kind, "sha256": sha, "size": st.st_size,
            "status": status, "extraction": extraction, "note": note, "duplicate_of": duplicate_of,
            "title": Path(rel).stem, "words": 0, "method": "", "text": None,
            "flags": {"dated": 0, "time_sensitive": 0}, "flag_lines": {"dated": [], "time_sensitive": []},
            "near_duplicates": [], "topics": {}, "revisions": [], "superseded_by": None,
            "transcript": None, "added": t, "updated": t}


def _link_transcripts(sources: Dict[str, Any], lay) -> None:
    by_stem: Dict[str, str] = {}
    for sid, rec in sources.items():
        p = Path(rec["path"])
        if p.suffix.lower() in TRANSCRIPT_EXT and usable(rec):
            by_stem[str(p.with_suffix(""))] = sid
    for sid, rec in sources.items():
        if rec.get("kind") == "media" and rec["status"] == "active":
            t = by_stem.get(str(Path(rec["path"]).with_suffix("")))
            if t:
                rec["transcript"] = t
                rec["extraction"] = "via-transcript"
                rec["note"] = f"transcript is {t}"


def _count(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    c: Dict[str, int] = {}
    for r in rows:
        c[r["action"]] = c.get(r["action"], 0) + 1
    return c


ATTACHABLE = {"needs-read-tool", "needs-transcript", "via-read-tool", "via-transcript"}


def attach_text(ws: Workspace, sid: str, text_file: str, method: str) -> Dict[str, Any]:
    """Text read by Claude's file reader (images, scans) or a transcript the
    user supplied, attached to a source the extractor could not read. Not
    for files whose text was extracted automatically: that text is the
    file's own, and replacing it would hide what the file says. Attaching
    again (a corrected reading) makes lessons citing the old text outdated."""
    text = Path(text_file).read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("the text file is empty")
    with ws.transaction() as m:
        rec = m["sources"].get(sid)
        if not rec:
            raise KeyError(sid)
        if rec["status"] != "active" or rec.get("extraction") not in ATTACHABLE:
            raise ValueError(f"{sid} is {rec['status']}/{rec.get('extraction')}: attach-text is only for an active "
                             "source with no text layer (needs-read-tool) or media that needs a transcript "
                             "(needs-transcript); a file with its own text is re-read by `gv.py ingest`")
        t = jsonio.now()
        sha_t = jsonio.sha256_text(text)
        if rec.get("text"):
            rec["revisions"].append({"sha256": rec["sha256"], "text": rec["text"],
                                     "text_sha256": rec.get("text_sha256"), "until": t, "why": "text attached again"})
        rec["text"] = _store_text(ws.layout, sid, rec["sha256"], text, tag=f"-{method}-{sha_t[:8]}")
        rec["text_sha256"] = sha_t
        rec["extraction"] = "via-read-tool" if method == "read-tool" else "via-transcript"
        rec["method"] = method
        rec["words"] = len(text.split())
        rec["title"] = textscan.title_of(text, rec["title"])
        flags = textscan.scan_flags(text, _dt.date.today().year)
        rec["flags"] = {k: len(v) for k, v in flags.items()}
        rec["flag_lines"] = flags
        rec["note"] = f"text attached ({method}); check it against the original"
        rec["updated"] = t
        _refresh_matches(ws, m["sources"])
    ws.event("attach-text", id=sid, method=method)
    return rec


def map_topic(ws: Workspace, sid: str, topic: str, strength: str, note: str = "", remove: bool = False):
    if strength not in ("primary", "supporting", "mention"):
        raise ValueError("strength must be primary, supporting or mention")
    with ws.transaction() as m:
        rec = m["sources"].get(sid)
        if not rec:
            raise KeyError(sid)
        cur = m.get("curriculum") or {}
        known = set(cur.get("topic_ids", []))
        if known and topic not in known:
            raise ValueError(f"{topic} is not a topic or subtopic in the current curriculum")
        if remove:
            rec["topics"].pop(topic, None)
        else:
            rec["topics"][topic] = {"strength": strength, "note": note, "at": jsonio.now()}
    ws.event("map", id=sid, topic=topic, strength=None if remove else strength)


def supersede(ws: Workspace, old: str, new: str, note: str):
    with ws.transaction() as m:
        if old not in m["sources"] or new not in m["sources"]:
            raise KeyError(old if old not in m["sources"] else new)
        if old == new:
            raise ValueError("a source cannot supersede itself")
        m["sources"][old].update(status="superseded", superseded_by=new, updated=jsonio.now())
        m["sources"][old]["note"] = f"superseded by {new}: {note}"
        _refresh_matches(ws, m["sources"])
    ws.event("supersede", old=old, new=new, note=note)


def check(ws: Workspace) -> List[Dict[str, Any]]:
    """Re-hash every registered file without extracting: changed or missing."""
    out = []
    m = ws.load()
    for sid, rec in m["sources"].items():
        if rec["status"] in ("superseded",):
            continue
        p = ws.layout.abs(rec["path"])
        if not p.exists():
            if rec["status"] != "missing":
                out.append({"id": sid, "path": rec["path"], "state": "missing"})
        elif rec.get("sha256") and jsonio.sha256_file(p) != rec["sha256"]:
            out.append({"id": sid, "path": rec["path"], "state": "changed"})
    return out
