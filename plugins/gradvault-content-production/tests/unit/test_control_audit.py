import pytest
from conftest import run_hook, run_gv
from test_gate_and_hook import REQ, _payload, _production_with_approval
from gvlib import jsonio
from gvlib.manifest import Workspace


def test_repeated_guard_is_bound_to_session_and_phase(ws, tmp_path):
    _production_with_approval(ws, tmp_path)
    p = _payload("create_video_from_avatar", REQ, cwd=ws)
    assert run_hook(p)[1] is None
    assert run_hook(p)[1] is None
    assert run_hook(dict(p, session_id="new"))[1]["hookSpecificOutput"]["permissionDecision"] == "deny"
    Workspace(ws).set_phase("development", "pause", None)
    assert run_hook(p)[1]["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("secret", ["Bearer FAKE-123", "token=FAKE-123", "https://example.org/?sig=FAKE-123"])
def test_secret_rejected_before_writing(ws, secret):
    with pytest.raises(ValueError, match="credentials"):
        Workspace(ws).set_phase("onboarding", secret, None)
    assert Workspace(ws).phase() == "development"
    with pytest.raises(ValueError, match="credentials"):
        jsonio.append_jsonl(ws / "events", {"note": secret})
    assert not (ws / "events").exists()


def test_changed_profile_blocks_existing_approval(ws, tmp_path):
    req = _production_with_approval(ws, tmp_path)
    cfg = ws / "gradvault.toml"
    cfg.write_text(cfg.read_text().replace('avatar_look_id = ""', 'avatar_look_id = "look-test"')
                   .replace('voice_id = "voice-test"', 'voice_id = "different"'))
    assert run_hook(_payload("create_video_from_avatar", REQ, cwd=ws))[1]["hookSpecificOutput"]["permissionDecision"] == "deny"
    r = run_gv("-w", ws, "approve", "--request", req, "--quote", "q", "--words", "yes", "--session", "new")
    assert r.returncode and "configured presenter" in r.stderr


def test_mock_credit_preflight(ws, tmp_path):
    from gvlib import approvals
    from gvlib.workspace import Layout
    req = _production_with_approval(ws, tmp_path)
    args = ("-w", ws, "gate", "check", "--request", req, "--session", "S-test", "--mock-credits")
    refused = run_gv(*args, "0.01", "0.02")
    assert refused.returncode and "insufficient simulated credits" in refused.stderr
    for malformed in ["NaN", "Infinity", "-1", "unknown"]:
        assert run_gv(*args, malformed, "0.02").returncode
    assert run_gv(*args, "0.02", "0.02").returncode == 0
    assert approvals.load(Layout(ws))["approvals"][0]["attempts_used"] == 0


def test_host_asks_even_after_local_approval(ws, tmp_path):
    import subprocess, os, json
    from conftest import PLUGIN
    from test_skill_hook_command import plugin_hook, hook_command, SKILLS
    _production_with_approval(ws, tmp_path)
    payload = _payload("create_video_from_avatar", REQ, cwd=ws)
    for cmd in [plugin_hook(), *(hook_command(f) for f in SKILLS)]:
        result = subprocess.run(["/bin/sh", "-c", cmd], input=json.dumps(payload), text=True,
                                env={**os.environ, "CLAUDE_PLUGIN_ROOT": str(PLUGIN)},
                                capture_output=True, check=True)
        assert json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"


def test_sensitive_fields_and_decimal_boundaries():
    from gvlib.textscan import contains_claim
    jsonio.check_private_fields("Each bearer of a ticket")
    with pytest.raises(ValueError):
        jsonio.check_private_fields({"refresh_token": "synthetic"})
    assert not contains_claim("Fee is $50.75", "Fee is $50.")
    assert contains_claim("Fee is $50.", "Fee is $50.")


def test_missing_identity_and_incomplete_studio_scenes_are_refused():
    from gvlib.gate import check_presenter
    with pytest.raises(ValueError):
        check_presenter("create_video_from_avatar", REQ, {"avatar_look_id": "", "voice_id": ""})
    profile = {"avatar_look_id": "look-test", "voice_id": "voice-test"}
    studio = "create_video_from_studio"
    avatar = {"type": "avatar_video", "input": {"avatar_id": "look-test", "voice_id": "voice-test"}}
    check_presenter(studio, {"scenes": [avatar, {"type": "image", "script": "Hi", "voice_id": "voice-test"}]}, profile)
    for scenes in [[], [{"type": "avatar_video"}], [avatar, {"type": "image", "script": "Hi"}],
                   [avatar, {"type": "video", "script": "Hi", "voice_id": "other"}]]:
        with pytest.raises(ValueError):
            check_presenter(studio, {"scenes": scenes}, profile)
