"""Spending approvals: one record per approved provider call.

An approval binds the user's words, the quote they said yes to, the exact
request (by hash) and the session it was given in. The guard hook lets a
gated call through only when such an approval matches, and spends one of its
attempts as it does, so the same approval can never submit twice.

Standard library only, Python 3.8+ (the guard hook imports this).
"""
from __future__ import annotations

import datetime as _dt
from typing import Any, Dict, List, Optional, Tuple

from . import jsonio
from .manifest import usable_session
from .workspace import Layout

SCHEMA_VERSION = 1
DEFAULT_TTL_HOURS = 12


def empty() -> Dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "approvals": []}


def load(layout: Layout) -> Dict[str, Any]:
    return jsonio.read_json(layout.approvals, empty())


def _parse(ts: str) -> _dt.datetime:
    return _dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))


def _expired(rec: Dict[str, Any], at: Optional[_dt.datetime] = None) -> bool:
    exp = rec.get("expires_at")
    if not exp:
        return False
    at = at or _dt.datetime.now(_dt.timezone.utc)
    return at >= _parse(exp)


def session_used(data: Dict[str, Any], session: str) -> int:
    """Attempts already spent in this session, across all approvals."""
    return sum(int(r.get("attempts_used", 0)) for r in data["approvals"] if r.get("session") == session)


def add(layout: Layout, *, tool: str, tool_input: Any, quote: str, user_words: str, session: str,
        session_cap: int, job: Optional[str] = None, deliverable: Optional[str] = None,
        ttl_hours: int = DEFAULT_TTL_HOURS, again: Optional[str] = None) -> Dict[str, Any]:
    """Record an approval. Callers check phase and budget first. A request
    that was already sent once is approved again only with `again`: the
    reason, after its outcome was looked up (never to check on it)."""
    if not usable_session(session):
        raise ValueError("an approval needs the current session id (${CLAUDE_SESSION_ID})")
    if not quote.strip() or not user_words.strip():
        raise ValueError("an approval needs both the quote shown and the user's own words")
    t = _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0)
    rec = {
        "id": jsonio.new_id("ap"),
        "tool": jsonio.short_tool_name(tool),
        "request_sha256": jsonio.request_sha256(tool, tool_input),
        "job": job,
        "deliverable": deliverable,
        "quote": quote.strip(),
        "user_words": user_words.strip(),
        "session": session,
        "session_cap": int(session_cap),
        "config_sha256": jsonio.sha256_file(layout.config),
        "created": t.isoformat().replace("+00:00", "Z"),
        "expires_at": (t + _dt.timedelta(hours=ttl_hours)).isoformat().replace("+00:00", "Z"),
        "attempts_allowed": 1,
        "attempts_used": 0,
        "uses": [],
        "status": "active",
        "again": (again or "").strip() or None,
    }
    with jsonio.locked(layout.lock):
        data = load(layout)
        for r in data["approvals"]:
            if (r["status"] == "active" and r["request_sha256"] == rec["request_sha256"]
                    and r["session"] == session and not _expired(r)):
                raise ValueError(f"approval {r['id']} already covers this exact request in this session")
            if r["request_sha256"] == rec["request_sha256"] and r["status"] == "used" and not rec["again"]:
                raise ValueError(f"this exact request was already sent under approval {r['id']}. Look up what "
                                 "happened to it first; approve it again only with --again \"<why>\" after the "
                                 "user says yes to sending it again")
        data["approvals"].append(rec)
        jsonio.write_json(layout.approvals, data)
    return rec


def revoke(layout: Layout, approval_id: str, note: str) -> Dict[str, Any]:
    with jsonio.locked(layout.lock):
        data = load(layout)
        for r in data["approvals"]:
            if r["id"] == approval_id:
                if r["status"] != "active":
                    raise ValueError(f"approval {approval_id} is {r['status']}, not active")
                r["status"] = "revoked"
                r["revoked"] = {"at": jsonio.now(), "note": note}
                jsonio.write_json(layout.approvals, data)
                return r
    raise KeyError(approval_id)


def consume(layout: Layout, tool: str, tool_input: Any, session: str,
            tool_use_id: Optional[str] = None, dry: bool = False) -> Tuple[bool, str]:
    """Spend one attempt of the matching approval. (ok, reason). With dry,
    only say whether it would pass."""
    if not usable_session(session):
        return False, "the call carries no session id, so no approval can match it"
    h = jsonio.request_sha256(tool, tool_input)
    name = jsonio.short_tool_name(tool)
    with jsonio.locked(layout.lock):
        data = load(layout)
        same_req = [r for r in data["approvals"] if r.get("request_sha256") == h and r.get("tool") == name]
        live = [r for r in same_req if r.get("session") == session and r.get("status") == "active" and not _expired(r)]
        if not live:
            if any(r.get("status") == "used" for r in same_req):
                return False, ("this exact request was already submitted once under an approval; "
                               "check its status (get_video / lookup_videos) instead of resubmitting, "
                               "and ask the user again only if it truly failed")
            if any(r.get("session") != session for r in same_req):
                return False, "an approval for this request exists but from another session; ask the user again in this session"
            if any(_expired(r) for r in same_req):
                return False, "the approval for this request has expired; ask the user again"
            return False, (f"no approval matches this exact {name} request (sha256 {h[:12]}…); "
                           "the request must be byte-for-byte the one quoted to the user")
        rec = live[0]
        # Bind the checked presenter profile without requiring TOML in older guard runtimes.
        if rec.get("config_sha256") != jsonio.sha256_file(layout.config):
            return False, "workspace settings changed or approval predates profile checks. Revoke and reapprove"
        cap = min(int(r.get("session_cap", 0)) for r in live)
        if session_used(data, session) >= cap:
            return False, f"the per-session limit of {cap} paid call(s) is reached"
        if int(rec["attempts_used"]) >= int(rec["attempts_allowed"]):
            return False, f"approval {rec['id']} has no attempts left"
        if dry:
            return True, f"approval {rec['id']} matches"
        rec["attempts_used"] = int(rec["attempts_used"]) + 1
        rec["uses"].append({"at": jsonio.now(), "tool_use_id": tool_use_id})
        if rec["attempts_used"] >= rec["attempts_allowed"]:
            rec["status"] = "used"
        jsonio.write_json(layout.approvals, data)
    return True, f"approval {rec['id']} (job {rec.get('job') or '-'}) spent"


def active(layout: Layout, session: Optional[str] = None) -> List[Dict[str, Any]]:
    data = load(layout)
    return [r for r in data["approvals"]
            if r["status"] == "active" and not _expired(r) and (session is None or r["session"] == session)]
