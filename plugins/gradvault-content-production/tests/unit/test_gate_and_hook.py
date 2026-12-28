"""The spending gate and the PreToolUse guard hook (mocked payloads only)."""
from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import advance, run_gv, run_hook, write_request

from gvlib import approvals, gate, jsonio
from gvlib.workspace import Layout

# Every HeyGen MCP tool name seen in December 2026, with the class it must get.
NEVER = """publish_video_to_social publish_video_to_social_platforms connect_social_account cancel_social_post
get_social_connection get_social_post list_social_posts get_publish_fields show_subscription_action
cancel_subscription continue_subscription_cancellation delete_video delete_asset delete_avatar_group
delete_avatar_look delete_brand_glossary delete_brand_kit delete_lipsync delete_project delete_project_file
delete_template delete_video_translation delete_voice create_digital_twin create_avatar_consent
create_prompt_avatar clone_voice create_professional_voice design_voice
create_template_looks update_avatar_group update_avatar_look create_brand_kit
update_brand_kit""".split()
READ = """get_account_info get_current_user get_credits_used get_credit_history get_avatar_look get_avatar_group
get_avatar_creation_status get_voice get_video get_video_scenes get_video_translation get_video_batch
get_video_voice_capabilities get_video_models get_video_model_costs get_model_video get_asset get_brand_kit
get_brand_glossary get_template list_avatar_groups list_avatar_looks list_voices list_templates list_brand_kits
list_brand_glossaries list_video_translation_languages list_voice_languages list_assets list_projects
lookup_videos describe_task find_skill bulk_video_statuses bulk_asset_statuses bulk_lipsync_statuses
bulk_video_translation_statuses""".split()
GATED = """create_video_from_avatar create_video_from_studio create_video_translation create_asset_upload
complete_asset_upload create_look_pack_looks create_photo_avatar create_speech_without_player""".split()
# not used by these skills: refused, like anything HeyGen adds later
OTHER = """create_video_batch create_video_translation_batch create_speech
create_lipsync text_to_video image_to_video reference_to_video create_video_agent create_video_remix create_image
create_music create_video_upscale create_look_remix generate_from_template create_background_removal sandbox_exec
create_brand_glossary update_brand_glossary convert_speech send_video_agent_message submit_feedback create_project
rename_project_file create_video_from_cinematic_avatar create_video_from_image some_future_tool""".split()

REQ = {"avatarId": "look-test", "voiceId": "voice-test", "script": "Hello from a test.",
       "title": "gv-0000aaaa synthetic", "aspectRatio": "16:9", "resolution": "720p"}


@pytest.mark.parametrize("name", NEVER)
def test_never_class(name):
    assert gate.classify(name) == "never"


@pytest.mark.parametrize("name", READ)
def test_read_class(name):
    assert gate.classify(name) == "read"


@pytest.mark.parametrize("name", GATED)
def test_gated_class(name):
    assert gate.classify(name) == "gated"


@pytest.mark.parametrize("name", OTHER)
def test_tools_the_skills_never_use_are_refused(name):
    assert gate.classify(name) == "never"


def test_is_heygen_names():
    for t in ("mcp__heygen__get_video", "mcp__plugin_media_heygen__create_video_from_avatar",
              "mcp__claude_ai_HeyGen__create_video_from_avatar", "mcp__HeyGen__create_video_from_avatar",
              "mcp__plugin_x_heygen-mcp__create_video_from_avatar"):
        assert gate.is_heygen(t), t
    for t in ("Bash", "mcp__other__heygen_like_tool", "mcp__", "heygen__create_video_from_avatar"):
        assert not gate.is_heygen(t), t


_ids = iter(range(1, 10 ** 6))


def _payload(tool, inp, session="S-test", cwd="/", tool_use_id=None):
    return {"session_id": session, "tool_name": f"mcp__heygen__{tool}", "tool_input": inp,
            "cwd": str(cwd), "hook_event_name": "PreToolUse", "tool_use_id": tool_use_id or f"tu_{next(_ids)}"}


def _configure_presenter(ws):
    cfg = ws / "gradvault.toml"
    cfg.write_text(cfg.read_text().replace('avatar_look_id = ""', 'avatar_look_id = "look-test"')
                   .replace('voice_id = ""', 'voice_id = "voice-test"'))


def _production_with_approval(ws, tmp_path, session="S-test", inp=REQ):
    _configure_presenter(ws)
    advance(ws, "production", session)
    req = write_request(tmp_path / "req.json", "create_video_from_avatar", inp)
    run_gv("-w", ws, "approve", "--request", req, "--quote", "Render 1 synthetic test video",
           "--words", "yes, render it", "--session", session, "--job", "gv-0000aaaa", check=True)
    return req


# ---------------------------------------------------------------- hook decisions

def test_hook_passes_non_heygen_and_reads_silently(ws):
    assert run_hook({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(ws)})[1] is None
    rc, dec, _ = run_hook(_payload("get_video", {"video_id": "x"}, cwd=ws))
    assert rc == 0 and dec is None


@pytest.mark.parametrize("tool", ["publish_video_to_social", "connect_social_account", "delete_video",
                                  "create_digital_twin", "show_subscription_action"])
def test_hook_always_denies_never_class(ws, tmp_path, tool):
    _production_with_approval(ws, tmp_path)  # even in production with approvals around
    rc, dec, _ = run_hook(_payload(tool, {}, cwd=ws))
    assert rc == 0 and dec["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "never called" in dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_hook_never_returns_allow(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))
    assert dec is None, "a passing call prints nothing, so the user's own permission rules still apply"


def test_hook_denies_in_development(ws):
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))
    reason = dec["hookSpecificOutput"]["permissionDecisionReason"]
    assert "development phase" in reason


def _reason(tool, inp, ws):
    dec = run_hook(_payload(tool, inp, cwd=ws))[1]
    return dec and dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_look_pack_runs_once_per_yes(ws, tmp_path):
    """Allowed by the user on 2026-12-25: only in production, only the exact
    approved request, and only once."""
    pack = {"referenceLookId": "look-own", "templateId": "pack-test", "aspectRatio": "16:9"}
    assert "development phase" in _reason("create_look_pack_looks", pack, ws)
    advance(ws, "production")
    assert "no approval matches" in _reason("create_look_pack_looks", pack, ws)
    req = write_request(tmp_path / "pack.json", "create_look_pack_looks", pack)
    run_gv("-w", ws, "approve", "--request", req, "--quote", "Make 1 synthetic Look Pack",
           "--words", "yes, make it", "--session", "S-test", check=True)
    for change in ({"templateId": "other-pack"}, {"referenceLookId": "someone-else"}, {"aspectRatio": "9:16"}):
        assert "no approval matches" in _reason("create_look_pack_looks", {**pack, **change}, ws), change
    assert _reason("create_look_pack_looks", pack, ws) is None, "the approved request passes"
    assert "already submitted once" in _reason("create_look_pack_looks", pack, ws)


def test_photo_look_joins_the_users_avatar_once_per_yes(ws, tmp_path):
    """Allowed by the user on 2026-12-25: only in production, only the exact
    approved request, and only once."""
    photo = {"name": "Library", "avatarGroupId": "own-avatar", "file": {"type": "asset_id", "asset_id": "asset-test"}}
    assert "development phase" in _reason("create_photo_avatar", photo, ws)
    advance(ws, "production")
    assert "no approval matches" in _reason("create_photo_avatar", photo, ws)
    req = write_request(tmp_path / "photo.json", "create_photo_avatar", photo)
    run_gv("-w", ws, "approve", "--request", req, "--quote", "Add 1 synthetic photo look",
           "--words", "yes, add it", "--session", "S-test", check=True)
    for change in ({"name": "Other"}, {"avatarGroupId": "someone-else"},
                   {"file": {"type": "asset_id", "asset_id": "other-asset"}}):
        assert "no approval matches" in _reason("create_photo_avatar", {**photo, **change}, ws), change
    assert _reason("create_photo_avatar", photo, ws) is None, "the approved request passes"
    assert "already submitted once" in _reason("create_photo_avatar", photo, ws)


@pytest.mark.parametrize("change, why", [
    ({"avatarGroupId": None}, "existing avatar"), ({"avatarGroupId": "  "}, "existing avatar"),
    ({"file": {"type": "url", "url": "https://example.com/a.jpg"}}, "uploaded to HeyGen"),
    ({"file": {"type": "asset_id", "asset_id": ""}}, "uploaded to HeyGen"), ({"file": None}, "uploaded to HeyGen")])
def test_photo_look_never_starts_a_new_avatar(ws, tmp_path, change, why):
    """Refused by the guard, and no approval can be recorded for it."""
    advance(ws, "production")
    photo = {"name": "Library", "avatarGroupId": "own-avatar",
             "file": {"type": "asset_id", "asset_id": "asset-test"}, **change}
    assert why in _reason("create_photo_avatar", photo, ws)
    req = write_request(tmp_path / "photo.json", "create_photo_avatar", photo)
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "Add 1 synthetic photo look",
               "--words", "yes, add it", "--session", "S-test")
    assert r.returncode == 1 and why in r.stderr


NARRATION = {"voiceId": "voice-test", "text": "Hello from a test.", "withTimestamps": True, "title": "synthetic voice"}


def test_narration_runs_once_per_yes(ws, tmp_path):
    """Voice only, allowed by the user on 2026-12-27: only in production, only
    the exact approved request, and only once."""
    tool = "create_speech_without_player"
    _configure_presenter(ws)
    assert "development phase" in _reason(tool, NARRATION, ws)
    advance(ws, "production")
    assert "no approval matches" in _reason(tool, NARRATION, ws)
    req = write_request(tmp_path / "voice.json", tool, NARRATION)
    run_gv("-w", ws, "approve", "--request", req, "--quote", "Make 1 synthetic narration",
           "--words", "yes, make it", "--session", "S-test", check=True)
    for change in ({"text": "Hello from another test."}, {"voiceId": "someone-else"}, {"withTimestamps": False}):
        assert "no approval matches" in _reason(tool, {**NARRATION, **change}, ws), change
    assert "never called" in _reason("create_speech", NARRATION, ws), "the tool with a player stays refused"
    assert _reason(tool, NARRATION, ws) is None, "the approved request passes"
    assert "already submitted once" in _reason(tool, NARRATION, ws)


@pytest.mark.parametrize("change, why, by_hook", [
    ({"voiceId": "someone-else"}, "own voice", False), ({"voiceId": " voice-test"}, "own voice", False),
    ({"voiceId": ""}, "must name the voice", True), ({"voiceId": None}, "must name the voice", True),
    ({"text": "  "}, "needs the words", True), ({"text": None}, "needs the words", True)])
def test_narration_takes_no_other_voice(ws, tmp_path, change, why, by_hook):
    """No approval can be recorded for a stand-in voice or for no words."""
    _configure_presenter(ws)
    advance(ws, "production")
    req = write_request(tmp_path / "voice.json", "create_speech_without_player", {**NARRATION, **change})
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "Make 1 synthetic narration",
               "--words", "yes, make it", "--session", "S-test")
    assert r.returncode == 1 and why in r.stderr
    assert (why if by_hook else "no approval matches") in _reason("create_speech_without_player", {**NARRATION, **change}, ws)


def test_narration_needs_a_confirmed_voice(ws, tmp_path):
    advance(ws, "production")   # voice_id is still empty in gradvault.toml
    req = write_request(tmp_path / "voice.json", "create_speech_without_player", NARRATION)
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "q", "--words", "yes", "--session", "S-test")
    assert r.returncode == 1 and "own voice" in r.stderr


@pytest.mark.parametrize("tool", ["create_template_looks", "create_prompt_avatar",
                                  "create_look_remix", "create_digital_twin", "update_avatar_look",
                                  "delete_avatar_look", "clone_voice"])
def test_other_avatar_tools_stay_refused(ws, tool):
    advance(ws, "production")
    assert "never called" in _reason(tool, {"referenceLookId": "look-own"}, ws)


def test_hook_denies_without_workspace(tmp_path):
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, cwd=tmp_path))
    assert "No TheGradVault workspace" in dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_hook_fails_closed_on_garbage():
    rc, dec, _ = run_hook(None, raw="{not json")
    assert dec["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_two_copies_of_the_guard_agree_on_one_call(ws, tmp_path):
    """The plugin, a skill and the user's settings may each register the
    guard: every copy sees the same call, and only one approval is spent."""
    _production_with_approval(ws, tmp_path)
    same = _payload("create_video_from_avatar", REQ, cwd=ws, tool_use_id="tu_same")
    assert run_hook(same)[1] is None and run_hook(same)[1] is None
    again = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))[1]
    assert again["hookSpecificOutput"]["permissionDecision"] == "deny", "a new call is a second submission"
    other = _payload("create_video_from_avatar", {**REQ, "script": "Changed."}, cwd=ws, tool_use_id="tu_same")
    assert run_hook(other)[1]["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_one_approval_submits_exactly_once(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    p1 = _payload("create_video_from_avatar", REQ, cwd=ws)
    first = run_hook(p1)[1]
    second = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))[1]
    assert first is None
    reason = second["hookSpecificOutput"]["permissionDecisionReason"]
    assert "already submitted once" in reason and "get_video" in reason
    rec = approvals.load(Layout(ws))["approvals"][0]
    assert rec["status"] == "used" and rec["attempts_used"] == 1 and rec["uses"][0]["tool_use_id"] == p1["tool_use_id"]
    # approving the same request again needs a reason, and then sends once more
    req = tmp_path / "req.json"
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "q", "--words", "yes", "--session", "S-test")
    assert r.returncode == 1 and "--again" in r.stderr
    run_gv("-w", ws, "approve", "--request", req, "--quote", "Render it again", "--words", "yes, again",
           "--session", "S-test", "--again", "lookup_videos found nothing twice", check=True)
    assert run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))[1] is None
    third = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))[1]
    assert third["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_status_checks_never_spend_or_submit(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    for _ in range(3):
        assert run_hook(_payload("get_video", {"video_id": "v"}, cwd=ws))[1] is None
    rec = approvals.load(Layout(ws))["approvals"][0]
    assert rec["attempts_used"] == 0 and rec["status"] == "active"


@pytest.mark.parametrize("change", [
    {"script": "Hello from a test!"},          # one character
    {"resolution": "1080p"},                   # a costlier setting
    {"avatarId": "someone-else"},              # another presenter
])
def test_changed_request_is_refused(ws, tmp_path, change):
    _production_with_approval(ws, tmp_path)
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", {**REQ, **change}, cwd=ws))
    assert "no approval matches this exact" in dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_other_session_is_refused(ws, tmp_path):
    _production_with_approval(ws, tmp_path, session="S-old")
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, session="S-new", cwd=ws))
    assert "another session" in dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_expired_approval_is_refused(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    lay = Layout(ws)
    data = approvals.load(lay)
    data["approvals"][0]["expires_at"] = "2000-01-01T00:00:00Z"
    jsonio.write_json(lay.approvals, data)
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))
    assert "expired" in dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_revoked_approval_is_refused(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    ap_id = approvals.load(Layout(ws))["approvals"][0]["id"]
    run_gv("-w", ws, "approvals", "revoke", ap_id, "--note", "user changed their mind", check=True)
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))
    assert dec["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_session_cap_limits_approvals(ws, tmp_path):
    _configure_presenter(ws)
    advance(ws, "production")
    cfg = ws / "gradvault.toml"
    cfg.write_text(cfg.read_text().replace("max_paid_calls_per_session = 3", "max_paid_calls_per_session = 1"))
    r1 = write_request(tmp_path / "r1.json", "create_video_from_avatar", REQ)
    r2 = write_request(tmp_path / "r2.json", "create_video_from_avatar", {**REQ, "title": "gv-0000bbbb other"})
    run_gv("-w", ws, "approve", "--request", r1, "--quote", "q", "--words", "yes", "--session", "S-test", check=True)
    r = run_gv("-w", ws, "approve", "--request", r2, "--quote", "q", "--words", "yes", "--session", "S-test")
    assert r.returncode == 1 and "max_paid_calls_per_session" in r.stderr


def _old_python():
    """A python3 without tomllib, like the one the hook gets on a Mac."""
    for p in ("/usr/bin/python3", shutil.which("python3")):
        if p and Path(p).exists() and subprocess.run([p, "-c", "import tomllib"], capture_output=True).returncode:
            if subprocess.run([p, "-c", "pass"], capture_output=True).returncode == 0:
                return p
    return None


@pytest.mark.parametrize("line, limit", [
    ("max_paid_calls_per_session = 1     # note", 1), ("max_paid_calls_per_session=14", 14),
    ("max_paid_calls_per_session = 0", 0), ("# max_paid_calls_per_session = 9", 3),
    ("max_paid_calls_per_session = lots", 0), ("max_paid_calls_per_session = -5", 0),
    ("max_paid_calls_per_session = 2\nmax_paid_calls_per_session = 9", 0),
    ("[video]\nmax_paid_calls_per_session = 9", 0)])
def test_the_limit_is_read_without_a_toml_parser(ws, monkeypatch, line, limit):
    """Python 3.9 has no tomllib: the hook must still follow the user's own
    limit, and refuse when it cannot be read (2026-12-25: it silently used 3)."""
    from gvlib import config

    toml = ws / "gradvault.toml"
    old = next(l for l in toml.read_text().splitlines() if l.startswith("max_paid_calls_per_session"))
    toml.write_text(toml.read_text().replace(old, line))
    monkeypatch.setattr(config, "tomllib", None)
    assert gate.session_cap(str(ws), None) == limit


@pytest.mark.skipif(_old_python() is None, reason="every python3 here can read TOML")
@pytest.mark.parametrize("limit", [1, 4])
def test_the_real_hook_follows_the_users_limit_on_an_old_python(ws, tmp_path, limit):
    _configure_presenter(ws)
    advance(ws, "production")
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace("max_paid_calls_per_session = 3", f"max_paid_calls_per_session = {limit}"))
    reqs = [{**REQ, "title": f"gv-0000aa{i:02d} other"} for i in range(limit + 1)]
    for i, r in enumerate(reqs[:limit]):
        run_gv("-w", ws, "approve", "--request", write_request(tmp_path / f"r{i}.json", "create_video_from_avatar", r),
               "--quote", "q", "--words", "yes", "--session", "S-test", check=True)
    out = [run_hook(_payload("create_video_from_avatar", r, cwd=ws), python=_old_python())[1] for r in reqs]
    assert out[:limit] == [None] * limit, "every call within the limit passes"
    assert f"{limit} paid call(s) were already sent" in out[limit]["hookSpecificOutput"]["permissionDecisionReason"]


def test_duplicate_approval_for_same_request_is_refused(ws, tmp_path):
    req = _production_with_approval(ws, tmp_path)
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "q", "--words", "yes", "--session", "S-test")
    assert r.returncode == 1 and "already covers this exact request" in r.stderr


def test_approve_refuses_non_gated_tools(ws, tmp_path):
    advance(ws, "production")
    req = write_request(tmp_path / "p.json", "publish_video_to_social", {"video_id": "x"})
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "q", "--words", "yes", "--session", "S-test")
    assert r.returncode == 1 and "never-class" in r.stderr


def test_gate_check_cli_spends_nothing(ws, tmp_path):
    req = _production_with_approval(ws, tmp_path)
    for _ in range(2):
        assert run_gv("-w", ws, "gate", "check", "--request", req, "--session", "S-test").returncode == 0
    assert approvals.load(Layout(ws))["approvals"][0]["attempts_used"] == 0


def test_corrupt_state_fails_closed(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    (ws / ".gradvault" / "manifest.json").write_text("{broken")
    rc, dec, _ = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))
    assert dec["hookSpecificOutput"]["permissionDecision"] == "deny"
    rc, dec, _ = run_hook(_payload("get_video", {"video_id": "v"}, cwd=ws))
    assert dec is None, "reads still pass when the state is unreadable"


def test_hook_runs_on_an_older_system_python(ws, tmp_path):
    """The hook command is plain `python3`; it must work on Python 3.8+."""
    old = shutil.which("python3", path="/usr/bin")
    if not old:
        pytest.skip("no /usr/bin/python3")
    ver = subprocess.run([old, "-c", "import sys;print(sys.version_info[:2]>=(3,8))"],
                         capture_output=True, text=True).stdout.strip()
    if ver != "True":
        pytest.skip("system python older than 3.8")
    _production_with_approval(ws, tmp_path)
    assert run_hook(_payload("create_video_from_avatar", REQ, cwd=ws), python=old)[1] is None
    dec = run_hook(_payload("create_video_from_avatar", REQ, cwd=ws), python=old)[1]
    assert "already submitted once" in dec["hookSpecificOutput"]["permissionDecisionReason"]
