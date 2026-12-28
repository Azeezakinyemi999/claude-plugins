"""jsonio, config, workspace discovery and the manifest's phase rules."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time

import pytest
from conftest import PLUGIN, SKILL, run_gv

from gvlib import config, jsonio, manifest
from gvlib.workspace import Layout, find_workspace


# ---------------------------------------------------------------- jsonio

def test_canonical_drops_nulls_and_sorts():
    a = {"b": 1, "a": {"y": None, "x": [1, {"k": None, "j": 2}]}}
    assert jsonio.canonical(a) == '{"a":{"x":[1,{"j":2}]},"b":1}'


def test_request_hash_ignores_key_order_and_mcp_prefix():
    one = jsonio.request_sha256("mcp__heygen__create_video_from_avatar", {"a": 1, "b": "x"})
    two = jsonio.request_sha256("create_video_from_avatar", {"b": "x", "a": 1})
    three = jsonio.request_sha256("mcp__plugin_x_heygen__create_video_from_avatar", {"a": 1, "b": "x", "c": None})
    assert one == two == three
    assert jsonio.request_sha256("create_video_from_avatar", {"a": 1, "b": "x "}) != one


def test_request_hash_matches_the_ledger_copy():
    import ledger  # the video skill keeps its own stdlib copy; they must agree

    for inp in ({"script": "Héllo — “quotes”", "n": 0.5, "z": None}, {"nested": {"b": [1, None, 2]}}):
        assert ledger.request_sha256("mcp__heygen__create_video_from_avatar", inp) == \
            jsonio.request_sha256("create_video_from_avatar", inp)


def test_write_json_is_atomic_and_leaves_no_temp(tmp_path):
    p = tmp_path / "d" / "x.json"
    jsonio.write_json(p, {"a": 1})
    jsonio.write_json(p, {"a": 2})
    assert json.loads(p.read_text()) == {"a": 2}
    assert [f.name for f in p.parent.iterdir()] == ["x.json"]


def test_lock_serialises_writers(tmp_path):
    lock = tmp_path / "lock"
    order = []

    def worker(name):
        with jsonio.locked(lock):
            order.append(f"{name}+")
            time.sleep(0.05)
            order.append(f"{name}-")

    ts = [threading.Thread(target=worker, args=(n,)) for n in "ab"]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert order in (["a+", "a-", "b+", "b-"], ["b+", "b-", "a+", "a-"])


# ---------------------------------------------------------------- config

def _flatten(d, prefix=""):
    out = set()
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out |= _flatten(v, key + ".")
        else:
            out.add(key)
    return out


def test_example_config_parses_validates_and_matches_defaults():
    raw = config.parse_toml(config.EXAMPLE.read_text())
    assert _flatten(raw) == _flatten(config.DEFAULTS), "example TOML and DEFAULTS must list the same keys"
    cfg = config.deep_merge(config.DEFAULTS, raw)
    assert config.schema_problems(cfg) == [] and config.problems(cfg) == []


def test_example_config_has_no_real_ids():
    text = config.EXAMPLE.read_text()
    import re

    assert not re.search(r"\b[0-9a-f]{32}\b", text), "the shipped example must not carry real HeyGen IDs"


@pytest.mark.parametrize("snippet,needle", [
    ('phase = "production"\n', "`phase` is not a setting"),
    ('[brand]\nprimary = "blue"\n', "brand.primary"),
    ('[languages]\nreview_required = false\n', "review_required cannot be turned off"),
    ('[languages]\ndefault = "fr"\n', "must also be in languages.enabled"),
    ('[video]\ncaptions = "both"\n', "video.captions"),
    ('[spend]\nmax_videos_per_run = -1\n', "max_videos_per_run"),
    ('[surprise]\nx = 1\n', "Additional properties"),
])
def test_bad_config_is_refused(tmp_path, snippet, needle):
    p = tmp_path / "gradvault.toml"
    p.write_text("schema_version = 1\n" + snippet)
    with pytest.raises(config.ConfigError) as e:
        config.load(p)
    assert needle in str(e.value)


def test_invalid_toml_reports_cleanly(tmp_path):
    p = tmp_path / "gradvault.toml"
    p.write_text("[brand\n")
    with pytest.raises(config.ConfigError, match="not valid TOML"):
        config.load(p)


# ---------------------------------------------------------------- workspace

def test_init_creates_layout_and_never_overwrites(ws):
    lay = Layout(ws)
    for d in lay.human_dirs() + [lay.state]:
        assert d.is_dir()
    lay.config.write_text(lay.config.read_text() + "\n# my edit\n")
    r = run_gv("init", ws, check=True)
    assert "keep existing gradvault.toml" in r.stdout
    assert "# my edit" in lay.config.read_text()


def test_init_dry_run_writes_nothing(tmp_path):
    r = run_gv("init", tmp_path / "nope", "--dry-run", check=True)
    assert "would write gradvault.toml" in r.stdout
    assert not (tmp_path / "nope").exists()


def test_find_workspace_order(ws, tmp_path, monkeypatch):
    inner = ws / "lessons" / "deep"
    inner.mkdir(parents=True)
    assert find_workspace(cwd=str(inner)) == ws.resolve()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    # init set the (test-local) pointer, so it is found from anywhere
    assert find_workspace(cwd=str(elsewhere)) == ws.resolve()
    monkeypatch.setenv("GRADVAULT_WORKSPACE", str(elsewhere))
    assert find_workspace(cwd=str(inner)) is None  # an explicit, wrong env wins and fails


# ---------------------------------------------------------------- manifest / phase

def test_phase_rules(ws):
    w = manifest.Workspace(ws)
    assert w.phase() == "development"
    with pytest.raises(manifest.StateError, match="one step at a time"):
        w.set_phase("gathering", "skip ahead", None)
    with pytest.raises(manifest.StateError, match="needs --note"):
        w.set_phase("onboarding", "  ", None)
    for ph in ("onboarding", "gathering", "readiness"):
        w.set_phase(ph, f"ok {ph}", None)
    with pytest.raises(manifest.StateError, match="needs --session"):
        w.set_phase("production", "go", "${CLAUDE_SESSION_ID}")
    w.set_phase("production", "go", "S1")
    w.set_phase("onboarding", "back to onboarding for a new curriculum", None)  # backwards: any step
    hist = w.load()["phase"]["history"]
    assert [h["phase"] for h in hist] == ["development", "onboarding", "gathering", "readiness", "production", "onboarding"]
    assert hist[4]["session"] == "S1"
    assert len(w.events("phase")) == 5


def test_manifest_invariants_block_inconsistent_writes(ws):
    w = manifest.Workspace(ws)
    with pytest.raises(manifest.StateError, match="unknown lesson"):
        with w.transaction() as m:
            m["deliverables"]["D-1"] = {"lesson_id": "L-missing", "depends_on": []}
    assert w.load()["deliverables"] == {}, "a refused transaction must leave the file unchanged"
    with pytest.raises(manifest.StateError, match="approved without an approval record"):
        with w.transaction() as m:
            m["lessons"]["L-1"] = {"current_version": 1, "versions": {"1": {"status": "approved"}}}


def test_a_damaged_manifest_is_explained_and_the_last_good_copy_kept(ws):
    from conftest import run_hook

    w = manifest.Workspace(ws)
    advance_one = w.set_phase("onboarding", "test", None)
    assert advance_one["phase"] == "onboarding"
    prev = json.loads(w.layout.manifest_prev.read_text())
    assert prev["phase"]["current"] == "development", "the copy is the state before the last change"
    good = w.layout.manifest.read_text()
    w.layout.manifest.write_text(good[: len(good) // 2])            # a hand edit gone wrong
    with pytest.raises(manifest.StateError, match="manifest.prev.json"):
        w.load()
    r = run_gv("-w", ws, "status")
    assert r.returncode == 1 and "cannot be read" in r.stderr and "Traceback" not in r.stderr
    r = run_gv("-w", ws, "recover")
    assert r.returncode == 1 and "manifest.prev.json" in r.stderr
    assert w.layout.manifest.read_text() == good[: len(good) // 2], "nothing rewrites a damaged manifest"
    # the guard refuses paid calls while the state cannot be read
    _, d, _ = run_hook({"tool_name": "mcp__heygen__create_video_from_avatar", "tool_input": {"script": "x"},
                        "session_id": "S", "cwd": str(ws), "hook_event_name": "PreToolUse"})
    assert d and d["hookSpecificOutput"]["permissionDecision"] == "deny"
    _, d, _ = run_hook({"tool_name": "mcp__heygen__get_video", "tool_input": {"video_id": "v"},
                        "session_id": "S", "cwd": str(ws), "hook_event_name": "PreToolUse"})
    assert d is None, "status reads stay allowed"


def test_a_damaged_manifest_stops_paid_calls_even_in_production(ws):
    from conftest import advance, run_hook

    advance(ws, "production")
    w = manifest.Workspace(ws)
    w.layout.manifest.write_text(w.layout.manifest.read_text()[:40])
    _, d, _ = run_hook({"tool_name": "mcp__heygen__create_video_from_avatar", "tool_input": {"script": "x"},
                        "session_id": "S-test", "cwd": str(ws), "hook_event_name": "PreToolUse",
                        "tool_use_id": "tu-damaged"})
    reason = d["hookSpecificOutput"]["permissionDecisionReason"]
    assert d["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert "cannot read the workspace state" in reason and "manifest.prev.json" in reason


def test_config_and_phase_cli(ws):
    assert run_gv("-w", ws, "config", "validate").returncode == 0
    assert "show or validate gradvault.toml" in run_gv("-h", check=True).stdout, "the help names the real actions"
    r = run_gv("-w", ws, "phase", "show", check=True)
    assert r.stdout.startswith("phase: development")
    r = run_gv("-w", ws, "phase", "set", "production", "--note", "x", "--session", "S")
    assert r.returncode == 1 and "one step at a time" in r.stderr


def test_skill_tree_has_required_files():
    for rel in ("SKILL.md", "assets/gradvault.example.toml", "schemas/config.schema.json",
                "scripts/gv.py", "scripts/requirements.txt", "scripts/hooks/heygen_guard.py"):
        assert (SKILL / rel).is_file(), rel


def test_the_scripts_leave_no_pycache_in_the_skill_folder(tmp_path):
    skills = tmp_path / "skills"
    shutil.copytree(PLUGIN / "skills", skills, ignore=shutil.ignore_patterns("__pycache__"))
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")}
    scripts = skills / "gradvault-content-production" / "scripts"
    root = tmp_path / "ws"

    def run(script, *args, stdin="{}"):
        return subprocess.run([sys.executable, str(script), *map(str, args)], env=env, cwd=tmp_path, input=stdin,
                              capture_output=True, text=True)

    for args in (("version",), ("init", root, "--no-activate"), ("-w", root, "status")):
        r = run(scripts / "gv.py", *args)
        assert r.returncode == 0, r.stderr
    call = json.dumps({"tool_name": "mcp__heygen__get_video", "tool_input": {}, "cwd": str(root), "session_id": "S-test"})
    for hook in ("heygen_guard.py", "visibility_due.py"):
        assert run(scripts / "hooks" / hook, stdin=call).returncode == 0
    assert run(scripts / "review_export.py", "-h").returncode == 0
    code = "import runpy, sys; runpy.run_path(sys.argv[1])['private_names'](sys.argv[2])"    # reads names only, asks no website
    r = subprocess.run([sys.executable, "-c", code, str(skills / "gradvault-social-media-visibility/scripts/search_words.py"),
                        str(root)], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert [str(p.relative_to(skills)) for p in skills.rglob("__pycache__")] == []
