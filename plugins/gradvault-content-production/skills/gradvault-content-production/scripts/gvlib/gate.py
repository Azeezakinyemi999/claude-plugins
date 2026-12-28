"""Which HeyGen tool calls may run. Used by the PreToolUse guard hook and by
`gv.py gate check`.

Three classes, decided by name so a tool HeyGen adds later is handled too:

- read: get_*, list_*, lookup_*, bulk_*_statuses, describe_task, find_skill
  (except publishing fields). Always allowed; a status check never submits.
- gated: only the calls these skills make: avatar and studio renders,
  dubbing (video translation) and asset uploads, plus, for the user's own
  avatar, Look Packs and an uploaded photo added as a look (both allowed by
  the user on 2026-12-25), and voice-only narration in the user's own voice
  (create_speech_without_player, allowed by the user on 2026-12-27).
- never: everything else, including publishing, social accounts,
  subscriptions, deleting, every other way to create or change an avatar,
  look or voice, other generators (Video Agent, text/image/reference to
  video, cinematic avatars, remixes), the speech tool with a player (its
  Regenerate button would pay again without a new yes), lip-sync, music, images,
  sandbox code and any tool HeyGen adds later. Always refused.

Gated calls are allowed only in the production phase, with an unspent approval for this
  exact request recorded in this session, within the per-session cap, and
  never more often than it was approved (the machine-wide spend log in
  spendlog.py counts every send, wherever the approvals were copied).

Any MCP server whose name contains "heygen" (any case) is treated as HeyGen:
mcp__heygen__x, mcp__plugin_<p>_heygen__x, mcp__claude_ai_HeyGen__x.

Standard library only, Python 3.8+.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from . import approvals as _approvals
from .manifest import Workspace
from .workspace import find_workspace

NEVER_EXACT = {
    "create_digital_twin", "create_avatar_consent", "create_prompt_avatar",
    "clone_voice", "create_professional_voice", "design_voice",
    "create_template_looks", "update_avatar_group", "update_avatar_look",
    "create_brand_kit", "update_brand_kit", "get_publish_fields",
}
NEVER_PATTERN = re.compile(r"(publish|social|subscription|^delete_|^cancel_|^continue_subscription)")
READ_PATTERN = re.compile(r"^(get_|list_|lookup_|bulk_\w*statuses$)")
READ_EXACT = {"describe_task", "find_skill"}
GATED_EXACT = {"create_video_from_avatar", "create_video_from_studio", "create_video_translation",
               "create_asset_upload", "complete_asset_upload", "create_look_pack_looks",
               "create_photo_avatar", "create_speech_without_player"}


def classify(tool: str) -> str:
    """'never', 'read' or 'gated' for a bare HeyGen tool name. Anything not
    known to be a read or one of the skills' own paid calls is 'never'."""
    name = tool.rsplit("__", 1)[-1]
    if name in NEVER_EXACT or NEVER_PATTERN.search(name):
        return "never"
    if name in READ_EXACT or READ_PATTERN.search(name):
        return "read"
    if name in GATED_EXACT:
        return "gated"
    return "never"


def is_heygen(tool_name: str) -> bool:
    t = tool_name or ""
    if not t.startswith("mcp__") or "__" not in t[5:]:
        return False
    server = t[5:].rsplit("__", 1)[0]
    return "heygen" in server.lower()


@dataclass
class Decision:
    allow: bool
    reason: str
    klass: str = ""
    allowed: Optional[int] = None
    owner: Optional[str] = None


def session_cap(cwd: Optional[str], workspace: Optional[str]) -> int:
    """spend.max_paid_calls_per_session of the workspace in use, else the
    default. A limit that cannot be read allows no paid call."""
    from . import config

    default = int(config.DEFAULTS["spend"]["max_paid_calls_per_session"])
    root = find_workspace(explicit=workspace, cwd=cwd)
    if root is None:
        return default
    path = Workspace(root).layout.config
    try:
        if config.tomllib is None:   # the hook runs on whichever python3 the machine has
            return config.session_limit(path.read_text(encoding="utf-8"), default)
        return int(config.load(path)["spend"]["max_paid_calls_per_session"])
    except Exception:
        return 0


def evaluate(tool_name: str, tool_input: Any, session: Optional[str], cwd: Optional[str],
             spend: bool = True, workspace: Optional[str] = None,
             tool_use_id: Optional[str] = None) -> Decision:
    """Decide one call. With spend=True a matching approval is used up."""
    if not is_heygen(tool_name):
        return Decision(True, "not a HeyGen tool", "other")
    klass = classify(tool_name)
    name = tool_name.rsplit("__", 1)[-1]
    if klass == "never":
        return Decision(False, (f"{name} is never called by TheGradVault production. It makes only avatar and "
                                "studio renders, dubs, uploads, approved Look Packs, approved photo looks and "
                                "approved narration in the user's own voice; "
                                "publishing, social accounts, subscriptions, deletion, other avatar, look and "
                                "voice changes and other generators are outside it. "
                                "Tell the user it needs their own action in HeyGen."), klass)
    if klass == "read":
        return Decision(True, "read-only", klass)
    try:
        check_photo_look(name, tool_input)
        check_narration(name, tool_input)
    except ValueError as e:
        return Decision(False, f"{name} refused: {e}", klass)
    if not spend:
        return _route(tool_name, name, klass, tool_input, session, cwd, False, workspace)
    from . import spendlog

    h = _approvals.jsonio.request_sha256(tool_name, tool_input)
    try:
        lock = spendlog.locked()
        lock.__enter__()
    except TimeoutError as e:
        return Decision(False, f"the spend log is busy ({e}); refusing {name} for now", klass)
    try:
        prev = spendlog.by_tool_use(tool_use_id)
        if prev is not None:   # another copy of this guard already decided this very call
            if not session or session != prev.get("session") or tool_name != prev.get("endpoint"):
                return Decision(False, "this tool call id belongs to another session or endpoint", klass)
            owner = prev.get("owner")
            if not owner or Workspace(Path(owner)).phase() != "production":
                return Decision(False, "the original workspace is no longer in production", klass)
            if prev.get("request_sha256") == h:
                return Decision(True, "this call was already checked and recorded by another copy of the guard",
                                klass)
            return Decision(False, "this tool call id was already used for a different request", klass)
        cap = session_cap(cwd, workspace)
        if session and spendlog.session_count(session) >= cap:
            why = (f"{cap} paid call(s) were already sent in this session" if cap else
                   "no paid call is allowed in this session, or the limit in gradvault.toml cannot be read")
            return Decision(False, (f"{name} refused: {why} (spend.max_paid_calls_per_session); "
                                    "the user can raise it in gradvault.toml"), klass)
        d = _route(tool_name, name, klass, tool_input, session, cwd, False, workspace)
        if not d.allow:
            return d
        n = spendlog.sent(h)
        if d.allowed is not None and n >= d.allowed:
            return Decision(False, (f"{name} refused: this exact request was already sent {n} time(s), as often as "
                                    "it was approved (spend log); check its status with get_video or lookup_videos, "
                                    "and ask the user again only if it truly failed"), klass)
        d = _route(tool_name, name, klass, tool_input, session, cwd, True, workspace, tool_use_id)
        if d.allow:
            spendlog.append(tool=name, owner=d.owner, endpoint=tool_name, request_sha256=h, session=session, tool_use_id=tool_use_id,
                            title=(tool_input or {}).get("title") if isinstance(tool_input, dict) else None,
                            reason=d.reason)
        return d
    finally:
        lock.__exit__(None, None, None)


def check_photo_look(name, payload):
    """A photo may only join an avatar the user already has, from a picture
    uploaded under its own approval. It never starts a new identity."""
    if name != "create_photo_avatar":
        return
    if not isinstance(payload, dict) or not str(payload.get("avatarGroupId") or "").strip():
        raise ValueError("a photo look must name the user's existing avatar (avatarGroupId)")
    file = payload.get("file")
    if not isinstance(file, dict) or file.get("type") != "asset_id" or not str(file.get("asset_id") or "").strip():
        raise ValueError("a photo look must use a picture uploaded to HeyGen (file type asset_id)")


def check_narration(name, payload, voice=None):
    """Voice-only narration names its voice and its words. When it is approved,
    the voice must be the one in gradvault.toml: never a stand-in."""
    if name != "create_speech_without_player":
        return
    if not isinstance(payload, dict) or not str(payload.get("text") or "").strip():
        raise ValueError("narration needs the words to say (text)")
    if not str(payload.get("voiceId") or "").strip():
        raise ValueError("narration must name the voice (voiceId)")
    if voice is not None and (not voice.strip() or payload["voiceId"] != voice.strip()):
        raise ValueError("narration must use the user's own voice, the voice_id in gradvault.toml")


def check_presenter(name, payload, video):
    """Check configured identity when approving generic requests."""
    check_narration(name, payload, video["voice_id"])
    if name not in {"create_video_from_avatar", "create_video_from_studio"}:
        return
    look, voice = video["avatar_look_id"].strip(), video["voice_id"].strip()
    if not look or not voice:
        raise ValueError("Confirm both presenter identifiers before rendering")
    def inspect(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if ((key in ("avatarId", "avatar_id") and value != look)
                        or (key in ("voiceId", "voice_id") and value != voice)):
                    raise ValueError("Request does not match the configured presenter")
                inspect(value)
        elif isinstance(node, list):
            for child in node:
                inspect(child)
    if not isinstance(payload, dict):
        raise ValueError("Expected a structured presenter request")
    inspect(payload)
    if name == "create_video_from_studio":
        scenes = payload.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise ValueError("Studio requests need scenes")
        for scene in scenes:
            if not isinstance(scene, dict) or scene.get("type") not in ("avatar_video", "image", "video"):
                raise ValueError("Unknown studio scene type")
            if scene["type"] == "avatar_video":
                data = scene.get("input")
                if not isinstance(data, dict) or not data.get("avatar_id") or not data.get("voice_id"):
                    raise ValueError("Studio avatar scene needs presenter identifiers")
            elif scene.get("script") and not scene.get("voice_id"):
                raise ValueError("Studio narration needs a voice identifier")
    if name == "create_video_from_avatar" and not (payload.get("avatarId") and payload.get("voiceId")):
        raise ValueError("Request is missing the presenter identifiers")


def _route(tool_name: str, name: str, klass: str, tool_input: Any, session: Optional[str], cwd: Optional[str],
           spend: bool, workspace: Optional[str], tool_use_id: Optional[str] = None) -> Decision:
    # 1. A render tied to a video-ledger job (title starts with its key) is
    #    judged by that job's bound approval, plus the phase of the workspace
    #    it belongs to (or of the workspace in use, for a standalone run).
    from . import ledger_gate

    d = ledger_gate.evaluate(name, tool_input, session, cwd, spend=spend, workspace=workspace)
    if d is not None:
        return d
    # 2. Any other gated call needs a workspace approval for this exact request.
    ws_root = find_workspace(explicit=workspace, cwd=cwd)
    if ws_root is None:
        return Decision(False, (f"{name} spends credits or changes the HeyGen account. No TheGradVault workspace "
                                "was found (gradvault.toml in or above the current folder, GRADVAULT_WORKSPACE, "
                                "or the active-workspace pointer) and no video-ledger job claims this call."), klass)
    ws = Workspace(ws_root)
    try:
        phase = ws.phase()
    except Exception as e:  # unreadable state fails closed
        return Decision(False, f"cannot read the workspace state ({e}); refusing {name}", klass)
    if phase != "production":
        return phase_refusal(name, phase, klass)
    h = _approvals.jsonio.request_sha256(tool_name, tool_input)
    allowed = sum(int(r.get("attempts_allowed", 1)) for r in _approvals.load(ws.layout)["approvals"]
                  if r.get("request_sha256") == h and r.get("status") != "revoked")
    ok, why = _approvals.consume(ws.layout, tool_name, tool_input, session or "", tool_use_id=tool_use_id,
                                 dry=not spend)
    return Decision(ok, why if ok else f"{name} refused: {why}", klass, allowed, str(ws_root.resolve()))


def phase_refusal(name: str, phase: str, klass: str = "gated") -> Decision:
    return Decision(False, (f"{name} is refused: the workspace is in the {phase} phase. Paid HeyGen calls "
                            "need the production phase, entered only on the user's say-so "
                            "(`gv.py phase set`), plus an approval for this exact request."), klass)
