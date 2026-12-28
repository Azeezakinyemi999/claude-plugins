"""Mocked end to end: a scripted fake HeyGen drives one module from plan to
a composed, QA-checked video, through the real guard hook, the real
ledger and the real commands. Nothing leaves the machine.

The fake stands where the MCP tools would be. Every call it receives first
goes through the PreToolUse hook exactly as Claude Code would send it, so a
call the guard denies never reaches the fake."""
from __future__ import annotations

import json
import os
import shutil

import pytest
from conftest import (VIDEO_SCRIPTS, advance, fake_srt, make_video, needs_ffmpeg, probe, run_gv, run_hook,
                      run_py)

LEDGER = VIDEO_SCRIPTS / "ledger.py"
SESSION = "S-e2e"
pytestmark = needs_ffmpeg


class Denied(Exception):
    pass


class FakeHeyGen:
    """Scripted responses for the tools the skill may call."""

    def __init__(self, ws, statuses=("pending", "processing", "completed"), fail_create=None):
        self.ws, self.statuses, self.fail_create = ws, list(statuses), fail_create
        self.created = []          # (title, input) of every create that reached HeyGen
        self.polls = 0
        self.files = {}

    def call(self, tool, inp, session=SESSION):
        code, decision, err = run_hook({"tool_name": f"mcp__heygen__{tool}", "tool_input": inp,
                                        "session_id": session, "cwd": str(self.ws),
                                        "hook_event_name": "PreToolUse", "tool_use_id": f"tu-{len(self.created)}"})
        if decision and decision["hookSpecificOutput"]["permissionDecision"] == "deny":
            raise Denied(decision["hookSpecificOutput"]["permissionDecisionReason"])
        return getattr(self, tool)(inp)

    # paid
    def create_video_from_avatar(self, inp):
        self.created.append((inp["title"], inp))
        if self.fail_create:
            raise TimeoutError(self.fail_create)       # the request reached HeyGen, the answer was lost
        return {"video_id": f"vid-{len(self.created)}"}

    # free
    def get_video(self, inp):
        st = self.statuses[min(self.polls, len(self.statuses) - 1)]
        self.polls += 1
        out = {"video_id": inp["video_id"], "status": st}
        if st == "completed":
            out.update(video_url="fake://video.mp4", caption_url="fake://captions.srt", duration=self.files["secs"])
        return out

    def lookup_videos(self, inp):
        return {"videos": [{"video_id": f"vid-{i + 1}", "title": t} for i, (t, _) in enumerate(self.created)
                           if t.startswith(inp["title"])]}

    def prepare_render(self, script):
        """What HeyGen would render: synthetic media for the exact script."""
        srt, secs = fake_srt(script)
        d = self.ws / "_fake_heygen"
        d.mkdir(exist_ok=True)
        (d / "captions.srt").write_text(srt)
        make_video(d / "video.mp4", seconds=round(secs, 2), size="1280x720", color="0x2b6cb0")
        self.files = {"video": d / "video.mp4", "captions": d / "captions.srt", "secs": round(secs, 1)}


def _m(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


def _with_cfg(base, fn):
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        return fn()
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old


@pytest.fixture(scope="module")
def demo_ws(tmp_path_factory):
    base = tmp_path_factory.mktemp("e2e")
    _with_cfg(base, lambda: run_gv("demo", base / "ws", "--stage", "video", "--no-activate", check=True))
    return base / "ws"


@pytest.fixture
def ws(demo_ws, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(demo_ws, dst, symlinks=True)
    return dst


def _job(ws):
    rec = _m(ws)["videos"]["L-01-01"]["1"]
    run = ws / rec["run"]
    vdir = run / "videos" / rec["slug"]
    req = json.loads((ws / rec["request"]).read_text())
    return rec, run, vdir, req


def _ledger(run, key, *args):
    return run_py(LEDGER, "mark", run, key, *args, check=True)


def test_one_module_from_plan_to_a_checked_video(ws):
    # plan and the free deliverables
    run_gv("-w", ws, "plan", "--write", check=True)
    r = json.loads(run_gv("-w", ws, "module", "M-01", "--json").stdout)
    assert r["lessons"][0]["status"] in ("ok", "partial") and r["handbook"]["status"] == "ok"
    assert not _m(ws)["videos"], "a module run prepares no render"

    # the render request, and the quote the user would see
    q = json.loads(run_gv("-w", ws, "video", "request", "L-01-01", "--json", check=True).stdout)
    assert "Render 1 avatar video" in q["quote"]
    rec, run, vdir, req = _job(ws)
    heygen = FakeHeyGen(ws)
    heygen.prepare_render(req["input"]["script"])

    # development phase: even a correct call is refused
    with pytest.raises(Denied, match="development phase"):
        heygen.call(req["tool"], req["input"])
    assert heygen.created == []

    # production, then the user's yes bound to this exact request in this session
    advance(ws, "production", SESSION)
    with pytest.raises(Denied):
        heygen.call(req["tool"], req["input"])                      # no yes yet
    run_py(LEDGER, "approve", run, rec["key"], "--request", ws / rec["request"], "--session", SESSION,
           "--note", "yes, render it (synthetic e2e)", check=True)
    assert "SUBMIT" in run_py(LEDGER, "gate", run, rec["key"]).stdout
    _ledger(run, rec["key"], "--status", "submitting")
    out = heygen.call(req["tool"], req["input"])
    _ledger(run, rec["key"], "--status", "submitted", "--video-id", out["video_id"])
    assert len(heygen.created) == 1

    # polling: free, repeated, and never a second submission
    while True:
        st = heygen.call("get_video", {"video_id": out["video_id"]})
        with pytest.raises(Denied, match="already submitted"):
            heygen.call(req["tool"], req["input"])                  # a "retry" while waiting is refused
        if st["status"] == "completed":
            break
    assert heygen.polls == 3 and len(heygen.created) == 1

    # download (what curl would do with the signed links), then the ledger
    shutil.copy(heygen.files["video"], vdir / "video.mp4")
    shutil.copy(heygen.files["captions"], vdir / "captions.srt")
    _ledger(run, rec["key"], "--status", "completed", "--duration", str(st["duration"]))
    _ledger(run, rec["key"], "--status", "downloaded", "--file", "video.mp4", "--file", "captions.srt")
    assert run_py(LEDGER, "verify", run).returncode == 0

    # local composition, QA and the manifest
    run_gv("-w", ws, "video", "compose", "L-01-01", "--final", check=True)
    final = _m(ws)["deliverables"]["D-L-01-01-video-en-mp4"]
    assert final["render"]["video_id"] == out["video_id"]
    assert abs(float(probe(ws / final["path"])["format"]["duration"]) - final["seconds"]) < 0.2
    qa = json.loads(run_gv("-w", ws, "qa", "run", "L-01-01", "--write", "--json").stdout)
    assert qa["automated"]["summary"]["fail"] == 0
    video_item = next(i for i in qa["human"]["items"] if i["id"] == "signoff:D-L-01-01-video-en-mp4")
    assert video_item["state"] == "pending" and "pronunciation" in video_item["question"]
    s = json.loads(run_gv("-w", ws, "status", "--json", check=True).stdout)
    assert s["videos"] == {"downloaded": 1} and s["active_approvals"] == 0
    assert s["spend"]["renders_sent"] == 1
    assert json.loads(run_gv("-w", ws, "stale", "--json").stdout) == []
    assert json.loads(run_gv("-w", ws, "recover", "--json").stdout)["ok"]

    # asking again changes nothing and cannot spend again
    again = json.loads(run_gv("-w", ws, "video", "request", "L-01-01", "--json", check=True).stdout)
    assert again["key"] == rec["key"]
    with pytest.raises(Denied):
        heygen.call(req["tool"], req["input"])
    assert len(heygen.created) == 1


def test_a_lost_answer_is_reconciled_not_resubmitted(ws):
    run_gv("-w", ws, "video", "request", "L-01-01", check=True)
    rec, run, vdir, req = _job(ws)
    heygen = FakeHeyGen(ws, fail_create="connection reset after sending")
    advance(ws, "production", SESSION)
    run_py(LEDGER, "approve", run, rec["key"], "--request", ws / rec["request"], "--session", SESSION,
           "--note", "yes (synthetic e2e)", check=True)
    _ledger(run, rec["key"], "--status", "submitting")
    with pytest.raises(TimeoutError):
        heygen.call(req["tool"], req["input"])
    _ledger(run, rec["key"], "--status", "unknown", "--error", "connection reset after sending")

    # the workspace says what to do, and the guard refuses a blind retry
    rec_out = json.loads(run_gv("-w", ws, "recover", "--json").stdout)
    assert rec_out["jobs"][0]["status"] == "unknown" and "lookup_videos" in rec_out["jobs"][0]["next"]
    assert "RECONCILE" in run_py(LEDGER, "gate", run, rec["key"]).stdout
    with pytest.raises(Denied):
        heygen.call(req["tool"], req["input"])
    assert len(heygen.created) == 1

    # reconcile by title: the render exists, so the job carries on
    found = heygen.call("lookup_videos", {"title": rec["key"]})["videos"]
    assert len(found) == 1
    _ledger(run, rec["key"], "--status", "submitted", "--video-id", found[0]["video_id"])
    job = json.loads((run / "jobs.json").read_text())["jobs"][rec["key"]]
    assert job["status"] == "submitted" and job["video_id"] == "vid-1" and job["hook_spends"] == 1
