"""The spending guard's second line: the video skill's job ledger, as the
guard hook sees it. Synthetic runs only; no HeyGen call.

Each test is one way a render could slip past a yes, or be sent twice, and
checks that it is refused, with a reason that says what to do.
"""
from __future__ import annotations

import itertools
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from conftest import VIDEO_SCRIPTS, advance, run_gv, run_hook, run_py, write_request

LEDGER = VIDEO_SCRIPTS / "ledger.py"
SCRIPT = ("Welcome to The Grad Vault. Today we look at what a statement of purpose is for. "
          "It tells a committee why you, why this program, and why now. Keep it specific and honest.")
_TU = itertools.count(1)


def _ws(tmp_path, phase="production"):
    ws = tmp_path / "ws"
    run_gv("init", ws, check=True)
    if phase != "development":
        advance(ws, phase, session="S1")
    return ws


def _job(base: Path, name="2026-01-01-test", slug="01-sop", script=SCRIPT):
    run = base / "videos" / name
    if not (run / "jobs.json").exists():
        run_py(LEDGER, "init", run, "--input", "synthetic", check=True)
    vdir = run / "videos" / slug
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "script.txt").write_text(script)
    r = run_py(LEDGER, "add", run, "--slug", slug, "--title", slug, "--script", vdir / "script.txt",
               "--look", "look-test", "--voice", "voice-test", "--aspect", "16:9", "--est-seconds", "30", check=True)
    key = r.stdout.split()[0]
    assert re.fullmatch(r"gv-[0-9a-f]{8}", key)
    return run, key


def _inp(key, script=SCRIPT, **over):
    return {"avatarId": "look-test", "voiceId": "voice-test", "script": script, "title": f"{key} what a sop is for",
            "aspectRatio": "16:9", "resolution": "720p", **over}


def _request(tmp_path, key, inp, name=None):
    return write_request(tmp_path / (name or f"{key}-request.json"), "create_video_from_avatar", inp)


def _approve(run, key, req, session="S1", *extra):
    return run_py(LEDGER, "approve", run, key, "--note", "yes, render it", "--request", req, "--session", session,
                  *extra)


def _hook(cwd, inp, session="S1"):
    payload = {"session_id": session, "tool_name": "mcp__heygen__create_video_from_avatar", "tool_input": inp,
               "cwd": str(cwd), "tool_use_id": f"tu-{next(_TU)}"}
    dec = run_hook(payload)[1]
    return None if dec is None else dec["hookSpecificOutput"]["permissionDecisionReason"]


def _edit_job(run, key, fn):
    p = run / "jobs.json"
    data = json.loads(p.read_text())
    fn(data["jobs"][key])
    p.write_text(json.dumps(data, indent=2))


def _ago(hours=0.0, seconds=0.0):
    return (datetime.now(timezone.utc) - timedelta(hours=hours, seconds=seconds)).isoformat(timespec="seconds")


# ---------------------------------------------------------------- the request must be the job

def test_approve_refuses_a_request_that_is_not_the_registered_job(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    cases = {
        "a stock avatar": (_inp(key, avatarId="stock-avatar-1"), "is not the job's look"),
        "another voice": (_inp(key, voiceId="stock-voice-1"), "is not the job's voice"),
        "changed words": (_inp(key, script=SCRIPT + " And one more thing."), "differs from the job's frozen"),
        "another shape": (_inp(key, aspectRatio="9:16"), "is not the job's '16:9'"),
    }
    for label, (inp, why) in cases.items():
        r = _approve(run, key, _request(tmp_path, key, inp, f"{label}.json"))
        assert r.returncode != 0 and why in (r.stdout + r.stderr), label
    assert json.loads((run / "jobs.json").read_text())["jobs"][key]["status"] == "planned"


def test_the_guard_checks_the_request_against_the_job_too(tmp_path):
    """A request file approved, then a different payload sent with the same
    hash is impossible; but a job whose approval came from an older ledger
    must still be checked against what it registered."""
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    _edit_job(run, key, lambda j: j.update(look="another-look"))
    reason = _hook(ws, inp)
    assert reason and "is not the job's look" in reason


# ---------------------------------------------------------------- phase and workspace

def test_a_standalone_run_with_no_workspace_is_refused(tmp_path):
    run, key = _job(tmp_path)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    reason = _hook(tmp_path, inp)
    assert reason and "outside any TheGradVault workspace" in reason
    assert json.loads((run / "jobs.json").read_text())["jobs"][key].get("hook_spends", 0) == 0


def test_a_symlinked_videos_folder_still_follows_its_workspace(tmp_path):
    ws = _ws(tmp_path, phase="development")
    elsewhere = tmp_path / "external-drive" / "videos"
    elsewhere.parent.mkdir()
    if (ws / "videos").exists():
        shutil.move(str(ws / "videos"), str(elsewhere))
    else:
        elsewhere.mkdir()
    (ws / "videos").symlink_to(elsewhere, target_is_directory=True)
    run, key = _job(ws)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    reason = _hook(ws, inp)
    assert reason and "development phase" in reason
    # Seen from the storage side, the run is outside any workspace: refused too.
    reason = _hook(elsewhere.parent, inp)
    assert reason and "refused" in reason


# ---------------------------------------------------------------- approvals

def test_an_approval_expires_after_twelve_hours(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    _edit_job(run, key, lambda j: j["approvals"][-1].update(at=_ago(hours=13)))
    g = run_py(LEDGER, "gate", run, key)
    assert g.returncode == 1 and "older than 12 h" in g.stdout
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    reason = _hook(ws, inp)
    assert reason and "older than 12 h" in reason


def test_a_fresh_yes_in_a_new_session_replaces_the_old_one(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    req = _request(tmp_path, key, inp)
    assert _approve(run, key, req, "S1").returncode == 0
    assert _approve(run, key, req, "S2").returncode == 0, "an approved job takes a fresh bound yes"
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    assert "another session" in _hook(ws, inp, session="S1")
    assert _hook(ws, inp, session="S2") is None
    job = json.loads((run / "jobs.json").read_text())["jobs"][key]
    assert job["hook_spends"] == 1 and job["spend_allowance"] == 1, "two yeses to one job still send once"
    assert "already submitted" in _hook(ws, inp, session="S2")
    g = run_py(LEDGER, "gate", run, key)
    assert g.returncode != 0


# ---------------------------------------------------------------- unknown outcomes

def test_an_unknown_outcome_must_be_looked_up_before_a_new_yes(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    req = _request(tmp_path, key, inp)
    assert _approve(run, key, req).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    assert _hook(ws, inp) is None
    run_py(LEDGER, "mark", run, key, "--status", "unknown", "--error", "timed out", check=True)
    assert "unknown outcome" in _hook(ws, inp)

    r = _approve(run, key, req, "S1", "--reapprove", "the user said try again")
    assert r.returncode != 0 and "Look it up first" in (r.stdout + r.stderr)
    run_py(LEDGER, "reconcile", run, key, "--not-found", check=True)
    r = _approve(run, key, req, "S1", "--reapprove", "the user said try again")
    assert r.returncode != 0, "one lookup is not enough"
    out = run_py(LEDGER, "reconcile", run, key, "--not-found", check=True).stdout
    assert "look again in 60 s" in out, "two lookups seconds apart are not enough either"
    # The same lookups on a real timeline: submitted 5 min ago, looked up 2 min ago and now.
    def back_in_time(j):
        j["attempts"][-1]["started"] = _ago(seconds=300)
        j["lookups"][0]["at"] = _ago(seconds=120)
    _edit_job(run, key, back_in_time)
    r = _approve(run, key, req, "S1", "--reapprove", "the user said try again")
    assert r.returncode == 0, r.stdout + r.stderr
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    assert _hook(ws, inp) is None, "the new yes allows exactly one more send"
    assert "already" in _hook(ws, inp)


def test_a_found_video_is_polled_never_resubmitted(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    assert _hook(ws, inp) is None
    out = run_py(LEDGER, "reconcile", run, key, "--found", "vid-123", check=True).stdout
    assert "never resubmit" in out
    job = json.loads((run / "jobs.json").read_text())["jobs"][key]
    assert job["status"] == "submitted" and job["video_id"] == "vid-123"
    assert "already submitted" in _hook(ws, inp)


# ---------------------------------------------------------------- the engine fallback

def _failed_on_engine(tmp_path, ws):
    run, key = _job(ws)
    inp = _inp(key, voiceSettings={"engine_settings": {"engine_type": "heygen_voice"}})
    req = _request(tmp_path, key, inp)
    assert _approve(run, key, req).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", "--engine", "heygen_voice", check=True)
    assert _hook(ws, inp) is None
    run_py(LEDGER, "mark", run, key, "--status", "failed", "--error", "Voice engine not supported", check=True)
    return run, key, inp, req


def test_the_engine_fallback_is_narrow(tmp_path):
    ws = _ws(tmp_path)
    run, key, inp, req = _failed_on_engine(tmp_path, ws)
    other = {**inp, "voiceSettings": {"engine_settings": {"engine_type": "elevenlabs"}}}
    ok_req = write_request(tmp_path / "fallback.json", "create_video_from_avatar", other)

    r = run_py(LEDGER, "retry-engine", run, key, "--engine", "elevenlabs", "--request", ok_req, "--session", "S2")
    assert r.returncode != 0 and "another session" in (r.stdout + r.stderr)

    changed = {**other, "script": SCRIPT + " Bonus line."}
    bad_req = write_request(tmp_path / "changed.json", "create_video_from_avatar", changed)
    r = run_py(LEDGER, "retry-engine", run, key, "--engine", "elevenlabs", "--request", bad_req, "--session", "S1")
    assert r.returncode != 0 and "only the voice engine may change" in (r.stdout + r.stderr)

    original = json.loads(req.read_text())
    original["input"]["resolution"] = "1080p"
    req.write_text(json.dumps(original))
    r = run_py(LEDGER, "retry-engine", run, key, "--engine", "elevenlabs", "--request", ok_req, "--session", "S1")
    assert r.returncode != 0 and "changed after approval" in (r.stdout + r.stderr)


def test_the_engine_fallback_needs_the_exact_engine_error(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "failed", "--error", "Internal error: please retry", check=True)
    other = {**inp, "voiceSettings": {"engine_settings": {"engine_type": "elevenlabs"}}}
    r = run_py(LEDGER, "retry-engine", run, key, "--engine", "elevenlabs", "--request",
               write_request(tmp_path / "f.json", "create_video_from_avatar", other), "--session", "S1")
    assert r.returncode != 0 and "Voice engine not supported" in (r.stdout + r.stderr)


# ---------------------------------------------------------------- the machine-wide spend log

def test_the_session_cap_applies_to_ledger_runs(tmp_path):
    ws = _ws(tmp_path)
    toml = ws / "gradvault.toml"
    toml.write_text(re.sub(r"max_paid_calls_per_session\s*=\s*\d+", "max_paid_calls_per_session = 1",
                           toml.read_text()))
    run, k1 = _job(ws, slug="01-a", script=SCRIPT)
    _, k2 = _job(ws, slug="02-b", script=SCRIPT + " Part two.")
    i1, i2 = _inp(k1), _inp(k2, script=SCRIPT + " Part two.")
    for k, i in ((k1, i1), (k2, i2)):
        assert _approve(run, k, _request(tmp_path, k, i)).returncode == 0
        run_py(LEDGER, "mark", run, k, "--status", "submitting", check=True)
    assert _hook(ws, i1) is None
    reason = _hook(ws, i2)
    assert reason and "1 paid call(s) were already sent in this session" in reason
    assert json.loads((run / "jobs.json").read_text())["jobs"][k2].get("hook_spends", 0) == 0
    assert _hook(ws, i2, session="S9") is not None, "and the yes stays bound to its own session"


def test_restoring_an_old_ledger_does_not_reset_what_was_sent(tmp_path):
    ws = _ws(tmp_path)
    run, key = _job(ws)
    inp = _inp(key)
    assert _approve(run, key, _request(tmp_path, key, inp)).returncode == 0
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    before = (run / "jobs.json").read_text()
    assert _hook(ws, inp) is None
    (run / "jobs.json").write_text(before)   # a backup copied back, or a run folder copied over
    reason = _hook(ws, inp)
    assert reason and "already sent 1 time(s)" in reason
