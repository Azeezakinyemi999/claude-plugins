"""HeyGen request builders: the exact shape of the two real renders (video
01 and 02, with placeholder ids), native studio scenes and translation, and
the checks that keep local paths and placeholder ids from ever being sent.
No HeyGen call is made."""
from __future__ import annotations

import json

import pytest
from conftest import GOLDENS, VIDEO_SCRIPTS, run_py

from providers import heygen

SCRIPT = "Hello, everyone. This is a synthetic script for the golden test."


def golden(name):
    return json.loads((GOLDENS / name).read_text())


def test_video02_request_is_rebuilt_exactly_from_settings():
    req = heygen.avatar(SCRIPT, "gv-7fc4c297 TheGradVault V2 podcast look", "LOOK_PHOTO_AVATAR", "VOICE_OWN",
                        captions="provider", motion_reference_look_id="LOOK_TWIN")
    assert req == golden("heygen-avatar-video02.json")


def test_video01_request_is_rebuilt_exactly_from_settings():
    req = heygen.avatar(SCRIPT, "gv-8e7bc21f TheGradVault Version 2 intro", "LOOK_TWIN", "VOICE_OWN",
                        captions="provider", fit="contain", remove_background=True, background_color="#f7f4f0")
    assert req == golden("heygen-avatar-video01.json")


def test_local_captions_ask_for_a_sidecar_only_and_no_engine_by_default():
    inp = heygen.avatar(SCRIPT, "gv-0123abcd Short title", "L1", "V1")["input"]
    assert inp["caption"] == {"file_format": "srt"}
    assert "engine" not in inp and "background" not in inp and "removeBackground" not in inp


def test_cli_writes_the_same_request_and_check_passes(tmp_path):
    (tmp_path / "script.txt").write_text(SCRIPT + "\n")
    out = tmp_path / "request.json"
    run_py(VIDEO_SCRIPTS / "providers" / "heygen.py", "avatar", "--script", tmp_path / "script.txt",
           "--title", "gv-7fc4c297 TheGradVault V2 podcast look", "--look", "a1b2c3d4", "--voice", "e5f6a7b8",
           "--captions", "provider", "--reference-look", "f0e1d2c3", "--out", out, check=True)
    req = json.loads(out.read_text())
    want = golden("heygen-avatar-video02.json")
    want["input"].update(avatarId="a1b2c3d4", voiceId="e5f6a7b8")
    want["input"]["engine"]["reference_look_id"] = "f0e1d2c3"
    assert req == want
    r = run_py(VIDEO_SCRIPTS / "providers" / "heygen.py", "check", out)
    assert r.returncode == 0 and "OK" in r.stdout


@pytest.mark.parametrize("change,needle", [
    (lambda i: i.update(title="TheGradVault intro"), "title must start with the ledger job key"),
    (lambda i: i.update(avatarId="PLACEHOLDER_LOOK"), "avatarId is empty or a placeholder"),
    (lambda i: i.update(voiceId="demo-voice-0000"), "voiceId is empty or a placeholder"),
    (lambda i: i.update(voiceId=""), "voiceId is empty"),
    (lambda i: i.update(script="  "), "script is empty"),
    (lambda i: i.update(aspectRatio="21:9"), "aspectRatio"),
    (lambda i: i.update(background={"type": "image", "url": "/Users/me/bg.png"}), "public https URL"),
    (lambda i: i.update(background={"type": "image", "value": "file:///tmp/bg.png"}), "local or sandbox paths"),
])
def test_check_refuses_what_must_never_be_sent(change, needle):
    req = heygen.avatar(SCRIPT, "gv-0123abcd Short title", "a1b2c3d4", "e5f6a7b8")
    change(req["input"])
    assert any(needle in p for p in heygen.problems(req)), heygen.problems(req)


SCENES = [
    {"id": "SC1", "layout": 1, "narration": "Hello there.", "visual": {"kind": "avatar"}},
    {"id": "SC2", "layout": 3, "narration": "This is a slide.", "visual": {"kind": "slide", "slide": 2}},
    {"id": "SC3", "layout": 6, "hold_seconds": 2, "visual": {"kind": "card", "card": {"title": "Summary"}}},
    {"id": "SC4", "layout": 7, "narration": "Over my recording.", "visual": {"kind": "recording", "recording": {
        "file": "recordings/a.mp4", "audio": "narration", "fit": "loop", "description": "x"}}},
    {"id": "SC5", "layout": 7, "visual": {"kind": "recording", "recording": {
        "file": "recordings/b.mp4", "audio": "own", "description": "y"}}},
]
ASSETS = {"SC2": {"asset_id": "asset-slide-2"}, "SC3": {"asset_id": "asset-card"},
          "SC4": {"asset_id": "asset-rec-a"}, "SC5": {"asset_id": "asset-rec-b"}}


def test_studio_request_maps_layouts_to_whole_frame_scenes():
    req = heygen.studio(SCENES, "gv-0123abcd L-01-01 storyboard v1", "a1b2c3d4", "e5f6a7b8", ASSETS)
    sc = req["input"]["scenes"]
    assert [s["type"] for s in sc] == ["avatar_video", "image", "image", "video", "video"]
    assert sc[0]["input"]["script"] == "Hello there." and sc[0]["input"]["avatar_id"] == "a1b2c3d4"
    assert sc[1]["script"] == "This is a slide." and sc[1]["source"] == {"type": "asset_id", "asset_id": "asset-slide-2"}
    assert sc[2]["duration"] == 2.0 and "script" not in sc[2]
    assert sc[3]["playback"] == {"mode": "loop", "mute": True} and sc[3]["script"] == "Over my recording."
    assert "script" not in sc[4] and "playback" not in sc[4], "its own sound, no voiceover"
    assert req["input"]["caption"] == {"file_format": "srt"}
    assert heygen.problems(req) == []


def test_studio_refuses_layouts_heygen_cannot_do_and_missing_uploads():
    with pytest.raises(heygen.RequestError, match="local composition"):
        heygen.studio([{"id": "SC1", "layout": 2, "narration": "x.", "visual": {"kind": "slide", "slide": 1}}],
                      "gv-0123abcd t", "a", "v", {"SC1": {"asset_id": "z"}})
    with pytest.raises(heygen.RequestError, match="uploaded asset_id"):
        heygen.studio(SCENES[1:2], "gv-0123abcd t", "a", "v", {})
    with pytest.raises(heygen.RequestError, match="https"):
        heygen.studio(SCENES[1:2], "gv-0123abcd t", "a", "v", {"SC2": {"url": "file:///tmp/s.png"}})


def test_translation_request():
    req = heygen.translation({"asset_id": "asset-video-1"}, ["French", "Spanish"], "gv-0123abcd L-01-01 fr es")
    assert req == {"tool": "create_video_translation", "input": {
        "video": {"type": "asset_id", "asset_id": "asset-video-1"}, "outputLanguages": ["French", "Spanish"],
        "title": "gv-0123abcd L-01-01 fr es", "mode": "speed"}}
    with pytest.raises(heygen.RequestError):
        heygen.translation({"asset_id": "a"}, ["French"], "t", mode="turbo")
