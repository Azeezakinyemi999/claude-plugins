"""Files written from one approved master lesson and approved on their own
(assessments, storyboards): immutable numbered versions, the user's words to
approve one, and outdated as soon as a newer lesson version is approved.

Versions live in lessons/<id>/<folder>/vN/<filename>; the manifest keeps
one record per lesson under its own key. Version numbers are chosen under
the workspace lock (see lesson.free_version).
"""
from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import jsonio
from . import lesson as ls
from .manifest import StateError, Workspace
from .policy import require_content_phase

SET_BY_TOOL = ("version", "status")
Check = Callable[[Workspace, Dict[str, Any], Dict[str, Any]], Tuple[List[str], List[str]]]


class Store:
    def __init__(self, *, key: str, folder: str, filename: str, noun: str, error: type, check: Check,
                 summary: Callable[[Dict[str, Any]], Dict[str, Any]] = lambda d: {}):
        self.key, self.folder, self.filename, self.noun = key, folder, filename, noun
        self.error, self.check, self.summary = error, check, summary

    # ---------------------------------------------------------------- basics
    def dir(self, ws: Workspace, lid: str):
        return ws.layout.lessons / lid / self.folder

    @staticmethod
    def content_sha(d: Dict[str, Any]) -> str:
        return jsonio.sha256_json({k: v for k, v in d.items() if k not in SET_BY_TOOL})

    def phase(self, ws: Workspace, what: str, synthetic) -> None:
        try:
            require_content_phase(ws, what, synthetic)
        except StateError as e:
            raise self.error(str(e)) from None

    def approved_lesson(self, ws: Workspace, lid: str) -> Dict[str, Any]:
        try:
            lesson, _ = ls.load_version(ws, lid, approved_only=True)
        except ls.LessonError as e:
            raise self.error(str(e)) from None
        self.phase(ws, f"drafting a {self.noun}", lesson.get("synthetic"))
        return lesson

    def record(self, m: Dict[str, Any], lid: str) -> Optional[Dict[str, Any]]:
        return m.get(self.key, {}).get(lid)

    def approved_version(self, m: Dict[str, Any], lid: str) -> Optional[int]:
        rec = self.record(m, lid) or {"versions": {}}
        ok = [int(v) for v, r in rec["versions"].items() if r["status"] == "approved"]
        return max(ok) if ok else None

    # ---------------------------------------------------------------- versions
    def save(self, ws: Workspace, d: Dict[str, Any], cfg: Dict[str, Any], note: str = "") -> Dict[str, Any]:
        d = copy.deepcopy(d)
        for k in SET_BY_TOOL:
            d.pop(k, None)
        self.phase(ws, f"saving a {self.noun}", d.get("synthetic"))
        errors, warnings = self.check(ws, d, cfg)
        if errors:
            raise self.error(f"the {self.noun} has errors:\n  - " + "\n  - ".join(errors))
        lid = d["lesson_id"]
        sha = self.content_sha(d)
        rec = self.record(ws.load(), lid) or {"versions": {}, "current_version": None}
        cur = rec.get("current_version")
        if cur and rec["versions"][str(cur)]["sha256"] == sha:
            return {"changed": False, "version": cur, "warnings": warnings}
        lesson, _ = ls.load_version(ws, lid, d["lesson_version"])
        with ws.transaction() as mm:
            r = mm.setdefault(self.key, {}).setdefault(lid, {"lesson_id": lid, "current_version": None,
                                                              "versions": {}})
            cur = r.get("current_version")
            if cur and r["versions"][str(cur)]["sha256"] == sha:
                return {"changed": False, "version": cur, "warnings": warnings}
            # chosen under the lock; a file from a save that was not recorded is adopted or skipped
            version, adopted = ls.free_version(r["versions"], lambda v: self.dir(ws, lid) / f"v{v}" / self.filename,
                                               sha, self.content_sha)
            path = self.dir(ws, lid) / f"v{version}" / self.filename
            if not adopted:
                jsonio.write_json(path, {**d, "version": version, "status": "draft"})
            r["versions"][str(version)] = {"version": version, "sha256": sha, "status": "draft",
                                           "path": ws.layout.rel(path), "created": jsonio.now(), "note": note,
                                           "lesson_version": d["lesson_version"],
                                           "lesson_sha256": ls.content_sha(lesson), **self.summary(d),
                                           "warnings": warnings, "approval": None,
                                           **({"adopted": "found on disk from a save that was not recorded"}
                                              if adopted else {})}
            r["current_version"] = version
        ws.event(f"{self.noun}-save", lesson=lid, version=version)
        return {"changed": True, "version": version, "warnings": warnings, "path": ws.layout.rel(path)}

    def load(self, ws: Workspace, lid: str, version: Optional[int] = None, approved_only: bool = False):
        m = ws.load()
        rec = self.record(m, lid)
        if not rec:
            raise self.error(f"no {self.noun} for {lid} yet")
        if version is None:
            if approved_only:
                version = self.approved_version(m, lid)
                if version is None:
                    raise self.error(f"the {lid} {self.noun} has no approved version")
            else:
                version = rec["current_version"]
        vrec = rec["versions"].get(str(version))
        if vrec is None:
            raise self.error(f"the {lid} {self.noun} has no version {version}")
        data = jsonio.read_json(ws.layout.abs(vrec["path"]))
        if data is None or self.content_sha(data) != vrec["sha256"]:
            raise self.error(f"{vrec['path']} is missing or was edited after it was saved; save a new version instead")
        return data, vrec

    def staleness(self, ws: Workspace, lid: str, version: Optional[int] = None) -> List[str]:
        """Why a version no longer matches its lesson."""
        from .deliverables import approved_version

        m = ws.load()
        rec = self.record(m, lid)
        if not rec:
            return []
        vrec = rec["versions"][str(version or rec["current_version"])]
        latest = approved_version(m, lid)
        out = []
        if latest is None:
            out.append(f"{lid} has no approved version now")
        elif latest["version"] != vrec["lesson_version"]:
            out.append(f"{lid} v{latest['version']} has been approved since it was written "
                       f"(from v{vrec['lesson_version']})")
        out += ls.staleness(ws, lid, vrec["lesson_version"])
        return out

    def decide(self, ws: Workspace, cfg: Dict[str, Any], lid: str, version: int, decision: str, note: str,
               session: Optional[str]) -> Dict[str, Any]:
        if not note or not note.strip():
            raise self.error("a decision needs --note with the user's own words")
        data, vrec = self.load(ws, lid, version)
        self.phase(ws, f"deciding on a {self.noun}", data.get("synthetic"))
        if vrec["status"] != "draft":
            raise self.error(f"the {lid} {self.noun} v{version} is {vrec['status']}; only drafts can be decided")
        if decision == "approve":
            errors, _ = self.check(ws, data, cfg)
            if errors:
                raise self.error("cannot approve, it no longer checks out:\n  - " + "\n  - ".join(errors))
            reasons = self.staleness(ws, lid, version)
            if reasons:
                raise self.error(f"cannot approve an outdated {self.noun}:\n  - " + "\n  - ".join(reasons))
        with ws.transaction() as m:
            r = m[self.key][lid]
            v = r["versions"][str(version)]
            if decision == "approve":
                for other in r["versions"].values():
                    if other["status"] == "approved":
                        other["status"] = "superseded"
                v["status"] = "approved"
                v["approval"] = {"note": note.strip(), "at": jsonio.now(), "session": session}
            else:
                v["status"] = "changes-requested"
                v["decision"] = {"note": note.strip(), "at": jsonio.now(), "session": session}
        ws.event(f"{self.noun}-{decision}", lesson=lid, version=version)
        return v

    def rows(self, ws: Workspace) -> List[Dict[str, Any]]:
        m = ws.load()
        out = []
        for lid, r in sorted(m.get(self.key, {}).items()):
            ok = self.approved_version(m, lid)
            out.append({"lesson": lid, "current": r["current_version"],
                        "status": r["versions"][str(r["current_version"])]["status"], "approved": ok,
                        "outdated": bool(self.staleness(ws, lid, ok)) if ok else False})
        return out
