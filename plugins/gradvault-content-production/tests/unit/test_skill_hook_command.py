"""The hook command in SKILL.md frontmatter: it must find the guard however
the skill is installed, and block (exit 2) if it cannot find it at all."""
from __future__ import annotations

import json
import os
import re
import subprocess

import pytest
from conftest import PLUGIN, SKILL, VIDEO_SKILL, run_gv


MATCHER = "^mcp__.*[Hh][Ee][Yy][Gg][Ee][Nn]"


def hook_command(skill_md):
    front = skill_md.read_text().split("---")[1]
    m = re.search(r"matcher: \"(.+?)\"\s+hooks:\s+- type: command\s+command: '(.+)'", front)
    assert m and m.group(1) == MATCHER, "the HeyGen PreToolUse hook is missing from the frontmatter"
    return m.group(2)


def plugin_hook():
    data = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())
    (entry,) = data["hooks"]["PreToolUse"]
    assert entry["matcher"] == MATCHER
    (h,) = entry["hooks"]
    assert h["type"] == "command" and h.get("onFailure") == "block"
    return h["command"]


@pytest.mark.parametrize("tool,hit", [
    ("mcp__heygen__create_video_from_avatar", True),
    ("mcp__plugin_media_heygen__create_video_from_avatar", True),
    ("mcp__claude_ai_HeyGen__create_video_from_avatar", True),
    ("mcp__HeyGen__get_video", True),
    ("Bash", False), ("mcp__github__create_issue", False)])
def test_matcher_covers_every_way_heygen_is_named(tool, hit):
    # Claude Code tests matchers as unanchored JavaScript regexes; this one
    # behaves the same in Python
    assert bool(re.search(MATCHER, tool)) is hit


def test_plugin_hook_is_always_on_and_fails_closed(tmp_path):
    r = _run(plugin_hook(), {"CLAUDE_PLUGIN_ROOT": str(PLUGIN), "HOME": str(tmp_path)})
    assert r.returncode == 0 and json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    r = _run(plugin_hook(), {"CLAUDE_PLUGIN_ROOT": str(tmp_path / "nowhere"), "HOME": str(tmp_path)})
    assert r.returncode == 2, "a guard that cannot be found blocks"


@pytest.mark.parametrize("which", ["plugin", "skill"])
def test_no_python_or_a_crashing_guard_blocks(which, tmp_path):
    cmd = plugin_hook() if which == "plugin" else hook_command(SKILL / "SKILL.md")
    env = {"CLAUDE_PLUGIN_ROOT": str(PLUGIN), "CLAUDE_SKILL_DIR": str(SKILL), "HOME": str(tmp_path)}
    bare = tmp_path / "bin"
    bare.mkdir()
    for tool in ("sh", "echo"):            # a PATH without python3
        src = subprocess.run(["sh", "-c", f"command -v {tool}"], capture_output=True, text=True).stdout.strip()
        if src.startswith("/"):
            (bare / tool).symlink_to(src)
    r = subprocess.run(["/bin/sh", "-c", cmd], input=PAYLOAD, capture_output=True, text=True,
                       env={**env, "PATH": str(bare)})
    assert r.returncode == 2 and "python3 not found" in r.stderr
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "python3").write_text("#!/bin/sh\nexit 1\n")      # a guard that crashes
    (fake / "python3").chmod(0o755)
    r = subprocess.run(["/bin/sh", "-c", cmd], input=PAYLOAD, capture_output=True, text=True,
                       env={**env, "PATH": f"{fake}:{os.environ['PATH']}"})
    assert r.returncode == 2, "exit 1 would be Claude Code's non-blocking error, so it is turned into 2"


def test_guard_script_denies_on_a_bad_payload():
    from conftest import run_hook

    code, d, _ = run_hook(None, raw="[1, 2]")
    assert code == 0 and d["hookSpecificOutput"]["permissionDecision"] == "deny"


SKILLS = [d / "SKILL.md" for d in (SKILL, VIDEO_SKILL, PLUGIN / "skills" / "gradvault-social-media-visibility")]
PAYLOAD = json.dumps({"tool_name": "mcp__heygen__publish_video_to_social", "tool_input": {},
                      "session_id": "S", "cwd": "/"})


def _run(cmd, env):
    base = {"PATH": os.environ["PATH"], "HOME": env.pop("HOME", os.environ["HOME"])}
    return subprocess.run(["sh", "-c", cmd], input=PAYLOAD, capture_output=True, text=True, env={**base, **env})


@pytest.mark.parametrize("skill_md", SKILLS, ids=lambda p: p.parent.name)
def test_found_via_skill_dir(skill_md, tmp_path):
    r = _run(hook_command(skill_md), {"CLAUDE_SKILL_DIR": str(skill_md.parent), "HOME": str(tmp_path)})
    assert r.returncode == 0 and json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("skill_md", SKILLS, ids=lambda p: p.parent.name)
def test_found_via_plugin_root(skill_md, tmp_path):
    r = _run(hook_command(skill_md), {"CLAUDE_PLUGIN_ROOT": str(PLUGIN), "HOME": str(tmp_path)})
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("skill_md", SKILLS, ids=lambda p: p.parent.name)
def test_found_via_linked_skill(skill_md, tmp_path):
    skills = tmp_path / ".claude" / "skills"
    skills.mkdir(parents=True)
    (skills / "gradvault-content-production").symlink_to(SKILL)
    (skills / "gradvault-video-production").symlink_to(VIDEO_SKILL)
    r = _run(hook_command(skill_md), {"HOME": str(tmp_path)})
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"


@pytest.mark.parametrize("skill_md", SKILLS, ids=lambda p: p.parent.name)
def test_missing_guard_blocks(skill_md, tmp_path):
    r = _run(hook_command(skill_md), {"HOME": str(tmp_path)})
    assert r.returncode == 2, "exit 2 is Claude Code's blocking error, so a missing guard fails closed"


def test_status_command(tmp_path):
    root = tmp_path / "ws"
    run_gv("init", root, check=True)
    out = run_gv("-w", root, "status", check=True).stdout
    assert "phase: development" in out and "curriculum: not onboarded" in out
    data = json.loads(run_gv("-w", root, "status", "--json", check=True).stdout)
    assert data["phase"] == "development" and data["active_approvals"] == 0
