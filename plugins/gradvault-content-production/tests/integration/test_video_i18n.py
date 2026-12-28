"""Video rules that touch languages and the presenter, on the synthetic
translate demo: a render request in another language needs the lesson's
own translation approved; a voice engine other than heygen_voice is never
called "your voice"; and a new look or voice in gradvault.toml means a new
render, never a recomposition of the old one. No HeyGen call: renders are
conftest.fake_render."""
from __future__ import annotations

import json
import os
import shutil

import pytest
from conftest import fake_render, needs_ffmpeg, run_gv


def _with_cfg(base, fn):
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        return fn()
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old


def _copy(src, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(src, dst, symlinks=True)
    return dst


def _manifest(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


def _set(ws, key, value):
    toml = ws / "gradvault.toml"
    lines = toml.read_text().splitlines()
    i = next(n for n, line in enumerate(lines) if line.split("=")[0].strip() == key)
    lines[i] = f"{key} = {json.dumps(value)}"
    toml.write_text("\n".join(lines) + "\n")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("video-i18n")
    _with_cfg(base, lambda: run_gv("demo", base / "ws", "--stage", "translate", "--no-activate", check=True))
    return base / "ws"


@pytest.fixture
def ws(built, tmp_path):
    return _copy(built, tmp_path)


@pytest.fixture(scope="module")
def final(built, tmp_path_factory):
    """The English final video composed from a fake render."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        pytest.skip("ffmpeg/ffprobe not installed")
    dst = _copy(built, tmp_path_factory.mktemp("video-i18n-final"))
    run_gv("-w", dst, "video", "request", "L-01-01", check=True)
    fake_render(dst, video_id="fakevid-en")
    run_gv("-w", dst, "video", "compose", "L-01-01", "--final", check=True)
    return dst


def test_a_translated_render_needs_the_lessons_own_translation(ws):
    m = _manifest(ws)
    m["translations"]["lesson"]["L-01-01"]["fr"]["versions"]["1.1"]["status"] = "changes-requested"
    (ws / ".gradvault/manifest.json").write_text(json.dumps(m))
    r = run_gv("-w", ws, "video", "request", "L-01-01", "--lang", "fr")
    assert r.returncode == 1 and "no approved fr lesson translation" in r.stderr
    assert "1-fr" not in (_manifest(ws).get("videos") or {}).get("L-01-01", {})


def test_another_voice_engine_is_never_called_your_voice(ws):
    _set(ws, "voice_engine", "elevenlabs")
    _set(ws, "voice_model", "")
    res = json.loads(run_gv("-w", ws, "video", "request", "L-01-01", "--lang", "fr", "--json", check=True).stdout)
    assert "not verified to sound like you" in res["quote"]
    assert any("not heygen_voice" in w for w in res["script_warnings"])
    rows = {r["language"]: r for r in
            json.loads(run_gv("-w", ws, "translate", "languages", "--json", check=True).stdout)}
    assert rows["fr"]["voice"]["unverified"] and not rows["fr"]["voice"]["own_voice"]
    assert not any("with your voice" in x for x in rows["fr"]["routes"])
    out = run_gv("-w", ws, "translate", "languages", check=True).stdout
    assert "NOT verified to sound like your voice" in out


@needs_ffmpeg
def test_a_new_voice_needs_a_new_render_not_a_recomposition(final, tmp_path):
    ws = _copy(final, tmp_path)
    _set(ws, "voice_id", "another-voice-0001")
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--final")
    assert r.returncode == 1 and "needs a new render" in r.stderr and "another-voice-0001" in r.stderr
    items = {x["id"]: x for x in json.loads(run_gv("-w", ws, "stale", "--json", check=True).stdout)}
    video = items["D-L-01-01-video-en-mp4"]
    assert video["auto"] is False and "needs a new render" in video["next"]
    res = json.loads(run_gv("-w", ws, "update", "--json", check=True).stdout)
    assert not any(x["id"] == "D-L-01-01-video-en-mp4" for x in res["rebuilt"])
    assert any(x["id"] == "D-L-01-01-video-en-mp4" and "needs a new render" in x["next"] for x in res["waiting"])
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--stand-in")
    assert r.returncode == 0, "a review cut before the new render still works"


@needs_ffmpeg
def test_a_new_look_needs_a_new_render_too(final, tmp_path):
    ws = _copy(final, tmp_path)
    _set(ws, "avatar_look_id", "another-look-0001")
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--final")
    assert r.returncode == 1 and "needs a new render" in r.stderr and "look" in r.stderr
    _set(ws, "avatar_look_id", _look(final))   # the look it was rendered with: recomposing is fine again
    run_gv("-w", ws, "video", "compose", "L-01-01", "--final", check=True)


def _look(ws):
    rec = _manifest(ws)["videos"]["L-01-01"]["1"]
    jobs = json.loads((ws / rec["run"] / "jobs.json").read_text())["jobs"]
    return jobs[rec["key"]]["look"]
