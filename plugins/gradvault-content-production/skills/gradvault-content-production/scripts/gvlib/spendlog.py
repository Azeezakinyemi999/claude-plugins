"""The machine-wide record of every paid HeyGen call the guard let through.

It lives in the config home (outside every workspace and run folder), so
copying a run, a workspace or a git checkout cannot reset it. The guard:

- refuses more paid calls in one session than the configured cap, counting
  every route (workspace approvals and video-ledger jobs alike);
- refuses a request sent as many times as it was approved, wherever the
  approvals were copied to;
- answers a second copy of itself for the same tool call (the guard may be
  registered by the plugin, a skill and the user's settings at once) with
  the first copy's decision instead of spending twice.

Standard library only, Python 3.8+ (the guard hook imports this).
"""
from __future__ import annotations

import contextlib
import json
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from . import jsonio
from .workspace import config_home


def path() -> Path:
    return config_home() / "spend-log.jsonl"


@contextlib.contextmanager
def locked(timeout_s: float = 15.0) -> Iterator[None]:
    with jsonio.locked(config_home() / "spend-log.lock", timeout_s=timeout_s):
        yield


def entries() -> List[Dict[str, Any]]:
    p = path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))   # a damaged log raises: the guard then refuses
    return out


def by_tool_use(tool_use_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not tool_use_id:
        return None
    return next((e for e in entries() if e.get("tool_use_id") == tool_use_id), None)


def sent(request_sha256: str) -> int:
    return sum(1 for e in entries() if e.get("request_sha256") == request_sha256)


def session_count(session: str) -> int:
    return sum(1 for e in entries() if e.get("session") == session)


def append(**rec: Any) -> Dict[str, Any]:
    rec = {"at": jsonio.now(), **{k: v for k, v in rec.items() if v is not None}}
    jsonio.append_jsonl(path(), rec)
    return rec
