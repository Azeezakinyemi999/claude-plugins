"""Approvals recorded in the video skill's job ledger.

A render call passes only when its title starts with a ledger job key, the
request makes exactly that registered job (tool, look, voice, aspect, frozen
script), the job was approved in this session for this exact request, the
job has an unspent attempt, and the workspace the run belongs to is in the
production phase. A run outside any workspace (the video skill used on its
own) follows the phase of the workspace in use; with none, it is refused.
The hook spends the attempt before the call goes out.

Standard library only, Python 3.8+.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, List, Optional

from . import jsonio
from .env import VIDEO_SKILL_DIR

KEY_RE = re.compile(r"^(gv-[0-9a-f]{8})\b")
LEDGER_TOOLS = {"create_video_from_avatar", "create_video_from_studio", "create_video_translation"}


def _ledger_module():
    p = str(VIDEO_SKILL_DIR / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)
    import ledger  # type: ignore

    return ledger


def candidate_indexes(cwd: Optional[str]) -> List[Path]:
    """ledger-index.json files the video skill may have written, nearest first."""
    out: List[Path] = []
    here = Path(cwd or ".").resolve()
    for d in (here, *here.parents):
        for rel in ("thegradvault-content/videos", "gradvault-videos", "videos", "."):
            idx = d / rel / "ledger-index.json"
            if idx.is_file() and idx not in out:
                out.append(idx)
        if (d / ".git").exists():
            break
    return out


def _enclosing_workspace(run_dir: Path) -> Optional[Path]:
    """The workspace a run folder lives in, by the path it was found under
    (walking up, symlinks not followed, so a videos/ folder linked to other
    storage still belongs to its workspace)."""
    import os

    from .workspace import is_workspace

    d = Path(os.path.abspath(str(run_dir)))
    for x in (d, *d.parents):
        if is_workspace(x):
            return x
    return None


def evaluate(name: str, tool_input: Any, session: Optional[str], cwd: Optional[str], spend: bool = True,
             workspace: Optional[str] = None):
    """A gate.Decision, or None when no ledger job claims this call."""
    from .gate import Decision, phase_refusal
    from .manifest import Workspace
    from .workspace import find_workspace

    if name not in LEDGER_TOOLS or not isinstance(tool_input, dict):
        return None
    m = KEY_RE.match(str(tool_input.get("title", "")))
    if not m:
        return None
    key = m.group(1)
    roots = list(candidate_indexes(cwd))
    ws_root = find_workspace(explicit=workspace, cwd=cwd)
    if ws_root is not None:  # workspace video runs live under <workspace>/videos/
        roots += [i for i in candidate_indexes(str(ws_root / "videos")) if i not in roots]
        roots += [p for p in sorted((ws_root / "videos").glob("*/ledger-index.json")) if p not in roots]
    for idx in roots:
        try:
            index = json.loads(idx.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        # index["jobs"][key] is a list of {run, slug, status, ...}; the run
        # folder is a sibling of the index. Prefer the entry not yet finished.
        entries = index.get("jobs", {}).get(key) or []
        entries = sorted(entries, key=lambda e: e.get("status") in ("downloaded", "cancelled", "duplicate"))
        for e in entries:
            run_dir = idx.parent / str(e.get("run", ""))
            if not (run_dir / "jobs.json").is_file():
                continue
            owner = _enclosing_workspace(run_dir) or ws_root
            if owner is None:
                return Decision(False, (f"{name} refused: job {key} is in a run outside any TheGradVault "
                                        "workspace, and no workspace is in use, so there is no phase that allows "
                                        "spending. Paid renders need a workspace in the production phase "
                                        "(`gv.py init`, then `gv.py phase set` on the user's say-so)."), "gated")
            try:
                phase = Workspace(owner).phase()
            except Exception as err:  # unreadable state fails closed
                return Decision(False, f"cannot read the workspace state ({err}); refusing {name}", "gated")
            if phase != "production":
                return phase_refusal(name, phase)
            ledger = _ledger_module()
            h = jsonio.request_sha256(name, tool_input)
            ok, why = ledger.hook_spend(str(run_dir), key, name, h, session or "", spend=spend,
                                        tool_input=tool_input)
            try:
                job = (json.loads((run_dir / "jobs.json").read_text(encoding="utf-8"))["jobs"].get(key) or {})
            except (OSError, ValueError, KeyError):
                job = {}
            allowed = sum(1 for a in job.get("approvals", []) if a.get("request_sha256") == h)
            return Decision(ok, why if ok else f"{name} refused: {why}", "gated", allowed, str(owner.resolve()))
    return None
