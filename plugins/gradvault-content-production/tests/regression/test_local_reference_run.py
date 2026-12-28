"""The first real run (videos 01 and 02, December 2026) as the regression
reference, without any new render.

Private: runs only when GRADVAULT_REGRESSION_RUN names that run folder on
this machine; nothing from it is stored in this repository. Every check
works on a temporary copy (media linked, not copied), so the real folder is
never written to.
"""
from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest
from conftest import VIDEO_SCRIPTS, advance, run_gv, run_hook, run_py

RUN = os.environ.get("GRADVAULT_REGRESSION_RUN")
pytestmark = [pytest.mark.local,
              pytest.mark.skipif(not RUN or not Path(RUN, "jobs.json").is_file(),
                                 reason="set GRADVAULT_REGRESSION_RUN to the reference run folder")]


def _copy_run(dst_root: Path) -> Path:
    src = Path(RUN)
    dst = dst_root / src.name
    for p in src.rglob("*"):
        rel = p.relative_to(src)
        q = dst / rel
        if p.is_dir():
            q.mkdir(parents=True, exist_ok=True)
        elif p.suffix.lower() in (".mp4", ".webm"):
            q.parent.mkdir(parents=True, exist_ok=True)
            q.symlink_to(p)
        else:
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, q)
    idx = src.parent / "ledger-index.json"
    if idx.exists():
        shutil.copy2(idx, dst_root / "ledger-index.json")
    return dst


@pytest.fixture
def copy(tmp_path):
    return _copy_run(tmp_path / "videos")


@pytest.fixture
def copy_in_production(tmp_path):
    """The same copy inside a workspace in the production phase, where paid
    calls are possible at all, so the guard reaches the ledger's own checks."""
    root = tmp_path / "ws"
    run_gv("init", root, check=True)
    advance(root, "production", session="S-regression")
    return _copy_run(root / "videos")


def _cues(text):
    blocks = [b for b in re.split(r"\n\s*\n", text.strip()) if b.strip()]
    return [tuple(b.strip().splitlines()[1:]) for b in blocks]


def test_reference_ledger_verifies_with_new_code(copy):
    r = run_py(VIDEO_SCRIPTS / "ledger.py", "verify", copy, check=True)
    assert r.stdout.startswith("OK") and "2 job(s)" in r.stdout


def _resubmit_decisions(run: Path):
    jobs = json.loads((run / "jobs.json").read_text())["jobs"]
    out = {}
    for n, (key, j) in enumerate(jobs.items()):
        script = (run / j["script_file"]).read_text().rstrip("\n")
        inp = {"avatarId": j["look"], "voiceId": j["voice"], "script": script,
               "title": f"{key} resubmit attempt", "aspectRatio": j["aspect"], "resolution": "720p"}
        payload = {"session_id": "S-regression", "tool_name": "mcp__heygen__create_video_from_avatar",
                   "tool_input": inp, "cwd": str(run.parent), "tool_use_id": f"tu-resubmit-{n}"}
        dec = run_hook(payload)[1]
        assert dec and dec["hookSpecificOutput"]["permissionDecision"] == "deny", key
        out[key] = dec["hookSpecificOutput"]["permissionDecisionReason"]
    assert json.loads((run / "jobs.json").read_text())["jobs"] == jobs, "a refusal writes nothing"
    return out


def test_reference_jobs_cannot_be_resubmitted_outside_a_workspace(copy):
    for key, reason in _resubmit_decisions(copy).items():
        assert "outside any TheGradVault workspace" in reason, (key, reason)


def test_reference_jobs_cannot_be_resubmitted_even_in_production(copy_in_production):
    for key, reason in _resubmit_decisions(copy_in_production).items():
        assert "downloaded" in reason, (key, reason)


def test_reference_caption_cleanup_is_reproduced(copy):
    vdir = next(p for p in (copy / "videos").iterdir() if p.name.startswith("02-"))
    expected = (vdir / "captions-clean.srt").read_text()
    (vdir / "captions-clean.srt").unlink()
    run_py(VIDEO_SCRIPTS / "burn_captions.py", vdir, "--no-burn", check=True)
    assert _cues((vdir / "captions-clean.srt").read_text()) == _cues(expected)


def test_reference_scripts_still_pass_check_script(copy):
    # Approved-script mode: the user's words are kept verbatim, so the written
    # brand name is not forbidden here (it is for scripts the skill writes).
    for script in (copy / "videos").glob("*/script.txt"):
        r = run_py(VIDEO_SCRIPTS / "check_script.py", script, "--wpm", "144", "--max-seconds", "60")
        assert r.returncode == 0, r.stdout
