"""The production manifest: one JSON file recording every source, the
curriculum, master-lesson versions, deliverables and the workflow phase.

All writes go through `Workspace.transaction()`, which takes the workspace
lock, re-reads the file, lets the caller change it, checks invariants and
writes it atomically. An append-only `events.jsonl` keeps the history.

Standard library only (Python 3.8+), so the guard hook can read the phase.
"""
from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from . import jsonio
from .workspace import Layout

SCHEMA_VERSION = 1
PHASES = ["development", "onboarding", "gathering", "readiness", "production"]

# What each phase allows. Paid provider calls need "production" (and a
# per-call approval besides); everything else is local work.
PHASE_ALLOWS = {
    "development": "skill development with synthetic material; no real sources needed",
    "onboarding": "curriculum onboarding and analysis; no production",
    "gathering": "resource gathering, inventory, coverage and gap analysis",
    "readiness": "master lessons, local documents, slides, assessments, storyboards and QA; no paid calls",
    "production": "everything above, plus paid provider calls, each with its own approval in this session",
}


class StateError(RuntimeError):
    pass


def empty(workspace_id: str) -> Dict[str, Any]:
    t = jsonio.now()
    return {
        "schema_version": SCHEMA_VERSION,
        "workspace": {"id": workspace_id, "created": t},
        "phase": {"current": "development",
                  "history": [{"phase": "development", "at": t, "note": "workspace created", "session": None}]},
        "sources": {},
        "curriculum": None,
        "lessons": {},
        "assessments": {},
        "storyboards": {},
        "videos": {},
        "deliverables": {},
        "issues": {},
    }


def invariants(m: Dict[str, Any]) -> List[str]:
    """Cheap structural checks run before every write."""
    errs: List[str] = []
    if m.get("schema_version") != SCHEMA_VERSION:
        errs.append(f"schema_version must be {SCHEMA_VERSION}")
    cur = m.get("phase", {}).get("current")
    if cur not in PHASES:
        errs.append(f"unknown phase {cur!r}")
    for sid, s in m.get("sources", {}).items():
        dup = s.get("duplicate_of")
        if dup and dup not in m["sources"]:
            errs.append(f"source {sid} is a duplicate of unknown source {dup}")
    for lid, lesson in m.get("lessons", {}).items():
        versions = lesson.get("versions", {})
        cur_v = lesson.get("current_version")
        if cur_v is not None and str(cur_v) not in versions:
            errs.append(f"lesson {lid} current_version {cur_v} has no record")
        for vn, rec in versions.items():
            if rec.get("status") == "approved" and not rec.get("approval"):
                errs.append(f"lesson {lid} v{vn} is approved without an approval record")
    for key, noun in (("assessments", "assessment"), ("storyboards", "storyboard")):
        for lid, a in m.get(key, {}).items():
            for vn, rec in a.get("versions", {}).items():
                if rec.get("status") == "approved" and not rec.get("approval"):
                    errs.append(f"{noun} {lid} v{vn} is approved without an approval record")
    for kind, by_lesson in (m.get("translations") or {}).items():
        if kind == "labels":
            for lang, rec in by_lesson.items():
                if not (rec.get("approval") or {}).get("reviewer"):
                    errs.append(f"{lang} labels are recorded without a named reviewer's approval")
            continue
        for lid, by_lang in by_lesson.items():
            for lang, node in by_lang.items():
                for key, rec in node.get("versions", {}).items():
                    if rec.get("status") == "approved" and not (rec.get("approval") or {}).get("reviewer"):
                        errs.append(f"{kind} {lid} {lang} {key} is approved without a named fluent reviewer")
    for lang, terms in ((m.get("glossary") or {}).get("approved") or {}).items():
        for tid, t in terms.items():
            if not t.get("reviewer"):
                errs.append(f"glossary {tid} ({lang}) is approved without a named fluent reviewer")
    for did, d in m.get("deliverables", {}).items():
        lid = d.get("lesson_id")
        if lid and lid not in m.get("lessons", {}):
            errs.append(f"deliverable {did} refers to unknown lesson {lid}")
        for dep in d.get("depends_on", []):
            if dep not in m.get("deliverables", {}):
                errs.append(f"deliverable {did} depends on unknown deliverable {dep}")
    return errs


class Workspace:
    def __init__(self, root: Path):
        self.layout = Layout(root)

    @property
    def root(self) -> Path:
        return self.layout.root

    def exists(self) -> bool:
        return self.layout.manifest.is_file()

    def load(self) -> Dict[str, Any]:
        try:
            m = jsonio.read_json(self.layout.manifest)
        except ValueError as e:   # json.JSONDecodeError, UnicodeDecodeError
            prev = self.layout.manifest_prev
            had = (f" The copy saved before the last change is {prev}: compare the two, then restore it by "
                   "hand (or restore your own backup) and run `gv.py recover`." if prev.is_file() else
                   " Restore it from your own backup, then run `gv.py recover`.")
            raise StateError(f"{self.layout.manifest} cannot be read ({e.__class__.__name__}: {e}). The tools "
                             "write it in one step, so it was edited by hand or damaged; nothing was "
                             "changed." + had) from None
        if m is None:
            raise StateError(f"no manifest at {self.layout.manifest}; run `gv.py init`")
        return m

    def phase(self) -> str:
        return self.load()["phase"]["current"]

    @contextlib.contextmanager
    def transaction(self) -> Iterator[Dict[str, Any]]:
        with jsonio.locked(self.layout.lock):
            m = self.load()
            before = self.layout.manifest.read_text(encoding="utf-8")
            yield m
            errs = invariants(m)
            if errs:
                raise StateError("refusing to save an inconsistent manifest:\n  - " + "\n  - ".join(errs))
            jsonio.write_text(self.layout.manifest_prev, before)   # one step back, for a hand-made mistake
            jsonio.write_json(self.layout.manifest, m)

    def event(self, _event: str, **data: Any) -> None:
        rec = {"at": jsonio.now(), "event": _event}
        rec.update({k: v for k, v in data.items() if v is not None})
        jsonio.append_jsonl(self.layout.events, rec)

    def events(self, event: Optional[str] = None) -> List[Dict[str, Any]]:
        import json

        out = []
        if self.layout.events.exists():
            for line in self.layout.events.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    if event is None or rec.get("event") == event:
                        out.append(rec)
        return out

    # ---- phase -------------------------------------------------------------
    def set_phase(self, target: str, note: str, session: Optional[str]) -> Dict[str, Any]:
        """Move one step forward, or back to any earlier phase.

        Every move needs the user's words as `note`. Entering production also
        needs the session that recorded it."""
        if target not in PHASES:
            raise StateError(f"unknown phase {target!r}; one of {', '.join(PHASES)}")
        if not note or not note.strip():
            raise StateError("a phase change needs --note with the user's own words")
        if target == "production" and not usable_session(session):
            raise StateError("entering production needs --session ${CLAUDE_SESSION_ID}")
        with self.transaction() as m:
            cur = m["phase"]["current"]
            ci, ti = PHASES.index(cur), PHASES.index(target)
            if ti == ci:
                raise StateError(f"already in phase {cur}")
            if ti > ci + 1:
                raise StateError(f"phases advance one step at a time: {cur} -> {PHASES[ci + 1]}, not {target}")
            rec = {"phase": target, "from": cur, "at": jsonio.now(), "note": note.strip(),
                   "session": session if usable_session(session) else None}
            m["phase"]["current"] = target
            m["phase"]["history"].append(rec)
        self.event("phase", **rec)
        return rec


def usable_session(session: Optional[str]) -> bool:
    return bool(session) and "${" not in str(session) and str(session).strip().lower() not in ("none", "null", "")
