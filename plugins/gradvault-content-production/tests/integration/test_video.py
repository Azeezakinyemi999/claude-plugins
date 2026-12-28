"""Video: storyboards, the render request and its guard, local composition
of layouts 1-7, and staleness. Synthetic media only; no HeyGen call.

The "render" is simulated by conftest.fake_render: a synthetic video and
captions placed where the video skill would download them, with the job
moved through the ledger the same way."""
from __future__ import annotations

import copy
import json
import os
import shutil
import subprocess

import pytest
from conftest import VIDEO_SCRIPTS, advance, fake_render, needs_ffmpeg, run_gv, run_hook, run_py

from gvlib import demo, jsonio, storyboard, timing
from gvlib import visibility as vis
from gvlib.config import load
from gvlib.manifest import Workspace
from providers import heygen
from visibility_packs import pack

pytestmark = needs_ffmpeg
LEDGER = VIDEO_SCRIPTS / "ledger.py"
RENDER_RGB = (0x2B, 0x6C, 0xB0)   # fake_render's colour
FINAL = "deliverables/L-01-01/en/L-01-01-video-v1-s1.mp4"


def _with_cfg(base, fn):
    old = os.environ.get("GRADVAULT_CONFIG_HOME")
    os.environ["GRADVAULT_CONFIG_HOME"] = str(base / "_cfg")
    try:
        return fn()
    finally:
        if old is not None:
            os.environ["GRADVAULT_CONFIG_HOME"] = old


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    base = tmp_path_factory.mktemp("video")
    _with_cfg(base, lambda: (run_gv("demo", base / "ws", "--stage", "video", "--no-activate", check=True),
                             run_gv("-w", base / "ws", "video", "request", "L-01-01", check=True)))
    return base / "ws"


@pytest.fixture(scope="module")
def composed(built, tmp_path_factory):
    dst = tmp_path_factory.mktemp("composed") / "ws"
    shutil.copytree(built, dst, symlinks=True)
    fake_render(dst, merge_after=2)
    r = run_gv("-w", dst, "video", "compose", "L-01-01", "--final", check=True)
    (dst / "said.txt").write_text(r.stdout)
    return dst


def _copy(src, tmp_path):
    dst = tmp_path / "ws"
    shutil.copytree(src, dst, symlinks=True)
    return dst


@pytest.fixture
def ws(built, tmp_path):
    return _copy(built, tmp_path)


def _m(ws):
    return json.loads((ws / ".gradvault/manifest.json").read_text())


def _save_approve(ws, tmp_path, sb, name="sb.json"):
    p = tmp_path / name
    p.write_text(json.dumps(sb))
    r = run_gv("-w", ws, "storyboard", "save", p, "--note", "test", check=True)
    v = int(r.stdout.split(" storyboard v")[1].split()[0])
    run_gv("-w", ws, "storyboard", "approve", "L-01-01", "--version", v, "--note", "synthetic yes", check=True)
    return v


def _frame(path, t):
    from PIL import Image

    png = path.with_name(f"f-{t:.2f}.png")
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", "-i", str(path),
                    "-frames:v", "1", str(png)], check=True)
    return Image.open(png).convert("RGB")


def _near(px, rgb, tol=28):
    return all(abs(a - b) <= tol for a, b in zip(px, rgb))


# ---------------------------------------------------------------- storyboards

def test_demo_storyboard_uses_all_seven_layouts_and_checks_out(built):
    rec = _m(built)["storyboards"]["L-01-01"]["versions"]["1"]
    assert rec["status"] == "approved" and rec["layouts"] == [1, 2, 3, 4, 5, 6, 7]
    r = run_gv("-w", built, "storyboard", "validate", built / rec["path"])
    assert r.returncode == 0 and "framing scenes with no claim" in r.stdout and "SC8: a recording with its own sound" in r.stdout


def _bad(ws):
    sb = demo.storyboard(Workspace(ws))
    unverified = demo.master_lesson(Workspace(ws))["unverified_claims"][0]["text"]
    s = {x["id"]: x for x in sb["scenes"]}
    s["SC2"]["narration"] = "and then a lower-case start without an end"
    s["SC3"]["claims"] = ["c99"]
    s["SC3"]["avatar"] = {"position": "top-right"}
    s["SC4"]["visual"] = {"kind": "slide", "slide": 99}
    s["SC5"]["claims"] = []
    s["SC6"]["narration"] = f"TODO say that {unverified}"
    s["SC6"]["avatar"] = {"position": "top-left"}
    s["SC8"]["narration"] = "This would be lost under its own sound."
    s["SC9"]["hold_seconds"] = None
    del s["SC9"]["hold_seconds"]
    s["SC10"]["narration"] = "Visit TheGradVault for more."
    sb["scenes"].append(copy.deepcopy(s["SC1"]))
    sb["scenes"].append({"id": "SC11", "layout": 3, "visual": {"kind": "card", "card": {"title": "Silent"}}})
    return sb


def test_validate_reports_every_rule_it_breaks(ws, tmp_path):
    p = tmp_path / "bad.json"
    p.write_text(json.dumps(_bad(ws)))
    r = run_gv("-w", ws, "storyboard", "validate", p)
    assert r.returncode == 1
    for msg in ("duplicate scene id(s): SC1", "SC2: narration must start a new sentence", "SC2: narration must end a sentence",
                "SC3: claim c99 is not in", "SC3: in 16:9 the avatar sits right or left",
                "SC4: layout 5 (full-screen diagram) shows diagram, not slide", "SC4: the deck has 11 slides, not 99",
                "SC5: narration that teaches must name the lesson claims", "SC6: placeholder text",
                "SC6: uses an unverified claim", "SC6: `avatar` placement applies to layouts 2, 4 and 7 only",
                "SC8: a recording with its own sound has no narration", "SC9: a silent card needs hold_seconds",
                "SC10: narration writes 'TheGradVault'", "SC11: needs narration"):
        assert msg in r.stdout, msg


def test_native_composition_refuses_what_heygen_studio_cannot_do(ws, tmp_path):
    sb = demo.storyboard(Workspace(ws))
    sb["composition"] = "native"
    p = tmp_path / "n.json"
    p.write_text(json.dumps(sb))
    out = run_gv("-w", ws, "storyboard", "validate", p).stdout
    assert "SC3: layout 2 is not possible in HeyGen studio scenes" in out
    assert "SC3: HeyGen studio scenes join with hard cuts only" in out
    assert "SC5: layout 4 is not possible" in out and "SC7: HeyGen studio scenes have no picture-in-picture" in out


def test_narration_longer_than_one_render_is_refused(ws, tmp_path):
    sb = demo.storyboard(Workspace(ws))
    sb["scenes"][1]["narration"] = " ".join([sb["scenes"][1]["narration"]] * 12)
    p = tmp_path / "long.json"
    p.write_text(json.dumps(sb))
    r = run_gv("-w", ws, "storyboard", "validate", p)
    assert r.returncode == 1 and "the render limit is 60 s" in r.stdout


def test_skeleton_maps_sections_to_deck_slides(ws, tmp_path):
    r = run_gv("-w", ws, "storyboard", "new", "L-01-01")
    assert r.returncode == 1 and "exists" in r.stderr, "an existing draft is never overwritten"
    run_gv("-w", ws, "storyboard", "new", "L-01-01", "--out", tmp_path / "sk.json", check=True)
    sk = json.loads((tmp_path / "sk.json").read_text())
    assert sk["synthetic"] is True and sk["presenter"] == "ends"
    teach = [s for s in sk["scenes"] if s["layout"] == 3]
    assert [s["visual"] for s in teach] == [{"kind": "slide", "slide": 4}, {"kind": "slide", "slide": 5}]
    assert any(s["layout"] == 5 and s["visual"]["diagram"] == "D1" for s in sk["scenes"])
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('presenter = "ends"', 'presenter = "throughout"'))
    run_gv("-w", ws, "storyboard", "new", "L-01-01", "--out", tmp_path / "all.json", check=True)
    sk = json.loads((tmp_path / "all.json").read_text())
    assert sk["presenter"] == "throughout" and sk["scenes"][0]["layout"] == 6
    teach = [s for s in sk["scenes"] if s["layout"] == 2]
    assert [s["visual"] for s in teach] == [{"kind": "slide", "slide": 4}, {"kind": "slide", "slide": 5}]


# ---------------------------------------------------------------- request and guard

def test_request_registers_one_ledger_job_with_the_exact_request(built):
    rec = _m(built)["videos"]["L-01-01"]["1"]
    run = built / rec["run"]
    req = json.loads((built / rec["request"]).read_text())
    sb = json.loads((built / "lessons/L-01-01/storyboards/v1/storyboard.json").read_text())
    assert req["input"]["script"] == storyboard.script_text(sb)
    assert req["input"]["title"].startswith(rec["key"] + " ")
    assert req["input"]["caption"] == {"file_format": "srt"}, "captions are burned locally"
    assert req["input"]["avatarId"] == demo.DEMO_LOOK
    assert any("placeholder" in p for p in heygen.problems(req)), "demo ids can never be sent for real"
    jobs = json.loads((run / "jobs.json").read_text())["jobs"]
    assert list(jobs) == [rec["key"]] and jobs[rec["key"]]["status"] == "planned"


def test_requesting_again_is_idempotent(ws):
    before = _m(ws)["videos"]["L-01-01"]["1"]
    r = run_gv("-w", ws, "video", "request", "L-01-01", "--json", check=True)
    res = json.loads(r.stdout)
    assert res["key"] == before["key"] and res["request_sha256"] == before["request_sha256"]
    jobs = json.loads((ws / before["run"] / "jobs.json").read_text())["jobs"]
    assert len(jobs) == 1


def test_a_source_changed_on_disk_blocks_the_render_request(ws):
    m = _m(ws)
    v = m["lessons"]["L-01-01"]["versions"]["1"]
    sid = sorted(v["source_versions"])[0]
    src = ws / m["sources"][sid]["path"]
    src.write_bytes(src.read_bytes() + b"\n")   # any edit without a new ingest (the file may be a .docx)
    r = run_gv("-w", ws, "video", "request", "L-01-01")
    assert r.returncode == 1 and "changed on disk" in r.stderr and sid in r.stderr


def _hook(ws, inp, session="S1", tool="create_video_from_avatar"):
    return run_hook({"tool_name": f"mcp__heygen__{tool}", "tool_input": inp, "session_id": session,
                     "cwd": str(ws), "hook_event_name": "PreToolUse"})


def _approve_bound(ws, session="S1"):
    rec = _m(ws)["videos"]["L-01-01"]["1"]
    run_py(LEDGER, "approve", ws / rec["run"], rec["key"], "--request", ws / rec["request"], "--session", session,
           "--note", "synthetic yes", check=True)
    return rec, json.loads((ws / rec["request"]).read_text())["input"]


def _denied(res):
    code, decision, _ = res
    return code == 0 and decision and decision["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_development_phase_refuses_the_render_even_when_approved(ws):
    rec, inp = _approve_bound(ws)
    res = _hook(ws, inp)
    assert _denied(res) and "development phase" in res[1]["hookSpecificOutput"]["permissionDecisionReason"]
    code, decision, _ = _hook(ws, {"video_id": "x"}, tool="get_video")
    assert code == 0 and (decision is None or decision["hookSpecificOutput"]["permissionDecision"] != "deny")


def test_production_bound_approval_submits_once_and_status_checks_never_resubmit(ws):
    advance(ws, "production", "S1")
    rec = _m(ws)["videos"]["L-01-01"]["1"]
    inp = json.loads((ws / rec["request"]).read_text())["input"]
    assert _denied(_hook(ws, inp)), "no approval yet"
    _approve_bound(ws)
    assert _denied(_hook(ws, inp, session="S2")), "a yes from another session does not count"
    changed = dict(inp, script=inp["script"] + " Extra words.")
    assert _denied(_hook(ws, changed)), "a different request is not the approved one"
    code, decision, _ = _hook(ws, inp)
    assert code == 0 and (decision is None or decision["hookSpecificOutput"]["permissionDecision"] != "deny")
    run_py(LEDGER, "mark", ws / rec["run"], rec["key"], "--status", "submitting", check=True)
    run_py(LEDGER, "mark", ws / rec["run"], rec["key"], "--status", "submitted", "--video-id", "v-1", check=True)
    for _ in range(3):   # polling status is free and never submits
        code, decision, _ = _hook(ws, {"video_id": "v-1"}, tool="get_video")
        assert decision is None or decision["hookSpecificOutput"]["permissionDecision"] != "deny"
    res = _hook(ws, inp)
    assert _denied(res) and "already submitted" in res[1]["hookSpecificOutput"]["permissionDecisionReason"]
    r = run_py(LEDGER, "gate", ws / rec["run"], rec["key"])
    assert r.returncode == 1 and "BLOCKED" in r.stdout
    job = json.loads((ws / rec["run"] / "jobs.json").read_text())["jobs"][rec["key"]]
    assert job["hook_spends"] == 1 and job["spend_allowance"] == 1


def test_unknown_outcome_must_be_reconciled_not_resubmitted(ws):
    advance(ws, "production", "S1")
    rec, inp = _approve_bound(ws)
    assert not _denied(_hook(ws, inp))
    run_py(LEDGER, "mark", ws / rec["run"], rec["key"], "--status", "submitting", check=True)
    run_py(LEDGER, "mark", ws / rec["run"], rec["key"], "--status", "unknown", "--error", "timeout", check=True)
    r = run_py(LEDGER, "gate", ws / rec["run"], rec["key"])
    assert r.returncode == 2 and "RECONCILE" in r.stdout
    assert _denied(_hook(ws, inp)), "the spent approval cannot submit again"


def test_compose_before_the_render_is_refused(ws):
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--final")
    assert r.returncode == 1 and "planned; the render must be downloaded first" in r.stderr
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--final", "--stand-in")
    assert r.returncode == 1 and "review cuts only" in r.stderr


# ---------------------------------------------------------------- composition

def test_final_video_is_composed_checked_and_recorded(composed):
    d = _m(composed)["deliverables"]["D-L-01-01-video-en-mp4"]
    assert d["qa"]["automated"] == "pass", d["qa"]
    assert d["path"] == FINAL and d["family"] == "video" and d["render"]["video_id"] == "fakevid0001"
    assert set(d["input_files"]) == {"deck", "render", "render captions",
                                     "recording recordings/outline-demo-synthetic.mp4",
                                     "recording recordings/tone-demo-synthetic.mp4"}
    assert [s["layout"] for s in d["scenes"]] == [6, 1, 2, 5, 4, 3, 7, 7, 6, 1]
    assert [s["transition"] for s in d["scenes"]][2:6] == ["fade", "fade", "cut", "wipeleft"]
    assert d["seconds"] == pytest.approx(sum(s["seconds"] for s in d["scenes"]), abs=0.01)
    from gvlib.compose import probe

    p = probe(composed / FINAL)
    assert (p["width"], p["height"], p["fps"], p["audio"]) == (1280, 720, 30.0, True)
    assert abs(p["duration"] - d["seconds"]) < 0.25
    rows = {x["id"]: x for x in json.loads(run_gv("-w", composed, "deliverables", "list", "--json", check=True).stdout)}
    assert rows["D-L-01-01-video-en-mp4"]["state"] == "current"


def test_each_layout_puts_the_avatar_where_it_belongs(composed):
    d = _m(composed)["deliverables"]["D-L-01-01-video-en-mp4"]
    mid = {s["id"]: s["start"] + s["seconds"] / 2 for s in d["scenes"]}
    video = composed / FINAL
    W, H = 1280, 720
    f = _frame(video, mid["SC2"])                                  # 1: the whole frame
    assert _near(f.getpixel((W // 2, H // 3)), RENDER_RGB)
    f = _frame(video, mid["SC3"])                                  # 2: a panel on the right
    assert _near(f.getpixel((int(W * 0.9), H // 3)), RENDER_RGB)
    assert not _near(f.getpixel((int(W * 0.3), H // 3)), RENDER_RGB)
    f = _frame(video, mid["SC5"])                                  # 4: a window bottom-right
    assert _near(f.getpixel((int(W * 0.85), int(H * 0.8))), RENDER_RGB)
    assert not _near(f.getpixel((int(W * 0.2), int(H * 0.5))), RENDER_RGB)
    for sid in ("SC1", "SC4", "SC6", "SC9"):                         # 6, 5, 3, 6: no avatar
        f = _frame(video, mid[sid])
        assert not any(_near(f.getpixel((x, y)), RENDER_RGB, 12) for x in (W // 4, W // 2, int(W * 0.9))
                       for y in (H // 3, int(H * 0.8))), sid
    f = _frame(video, mid["SC7"])                                  # 7 + narration: a window top-right
    assert _near(f.getpixel((int(W * 0.88), int(H * 0.2))), RENDER_RGB)
    f = _frame(video, mid["SC8"])                                  # 7, its own sound: no avatar
    assert not _near(f.getpixel((int(W * 0.88), int(H * 0.2))), RENDER_RGB, 12)
    corner = _frame(video, 1.0).crop((0, 0, 400, 60))               # synthetic watermark, top-left
    px = corner.convert("RGB").tobytes()                           # getdata() is deprecated in Pillow 13
    red = sum(1 for i in range(0, len(px), 3) if px[i] > 150 and px[i + 1] < 80 and px[i + 2] < 80)
    assert red > 2000, red


def test_final_captions_keep_every_word_and_split_at_the_cut(composed):
    sb = json.loads((composed / "lessons/L-01-01/storyboards/v1/storyboard.json").read_text())
    cues = timing.parse_srt((composed / FINAL.replace(".mp4", ".srt")).read_text())
    assert timing.tokens(" ".join(c.text for c in cues)) == timing.tokens(storyboard.script_text(sb))
    d = _m(composed)["deliverables"]["D-L-01-01-video-en-mp4"]
    sc4 = next(s for s in d["scenes"] if s["id"] == "SC4")
    assert sc4["snapped"] is False, "fake_render merged this boundary into one cue"
    first = next(c for c in cues if c.start >= sc4["start"] - 0.01)
    assert first.text.startswith("Build it in four parts")
    warned = [x for x in (composed / "said.txt").read_text().splitlines() if "starts mid-caption" in x]
    assert len(warned) == sum(s["snapped"] is False for s in d["scenes"])
    line = next(x for x in warned if "SC4:" in x)
    assert f"at {sc4['start']:.2f} s of this video" in line
    render = timing.parse_srt(next(composed.rglob("videos/*/captions.srt")).read_text())
    assert float(line.rsplit("starts at ", 1)[1].split()[0]) in [round(c.start, 2) for c in render]


def test_a_changed_render_marks_the_final_outdated(composed, tmp_path):
    ws = _copy(composed, tmp_path)
    rec = _m(ws)["videos"]["L-01-01"]["1"]
    srt = ws / rec["run"] / "videos" / rec["slug"] / "captions.srt"
    original = srt.read_text()
    assert "Staring" in original
    srt.write_text(original.replace("Staring", "Starting", 1))
    rows = {x["id"]: x for x in json.loads(run_gv("-w", ws, "deliverables", "list", "--json", check=True).stdout)}
    row = rows["D-L-01-01-video-en-mp4"]
    assert row["state"] == "outdated" and any("render captions" in w for w in row["reasons"])


def test_a_new_lesson_version_outdates_storyboard_video_and_blocks_requests(composed, tmp_path):
    ws = _copy(composed, tmp_path)
    data = demo.master_lesson(Workspace(ws))
    data["summary"] += " Version two (synthetic)."
    p = tmp_path / "v2.json"
    p.write_text(json.dumps(data))
    run_gv("-w", ws, "lesson", "save", p, "--note", "v2", check=True)
    run_gv("-w", ws, "lesson", "approve", "L-01-01", "--version", "2", "--note", "synthetic yes", check=True)
    assert "OUTDATED" in run_gv("-w", ws, "storyboard", "list", check=True).stdout
    r = run_gv("-w", ws, "video", "request", "L-01-01")
    assert r.returncode == 1 and "outdated" in r.stderr
    rows = {x["id"]: x for x in json.loads(run_gv("-w", ws, "deliverables", "list", "--json", check=True).stdout)}
    assert rows["D-L-01-01-video-en-mp4"]["state"] == "outdated"


def test_same_narration_in_a_new_storyboard_is_a_duplicate_render(composed, tmp_path):
    ws = _copy(composed, tmp_path)
    sb = demo.storyboard(Workspace(ws))
    sb["scenes"][8]["hold_seconds"] = 4            # a layout change only: the narration is the same
    v = _save_approve(ws, tmp_path, sb)
    r = run_gv("-w", ws, "video", "request", "L-01-01", "--json", check=True)
    res = json.loads(r.stdout)
    assert v == 2 and res["action"] == "duplicate" and "downloaded" in res["note"]


def test_pending_recording_shows_a_placeholder_in_review_and_blocks_the_final(composed, tmp_path):
    ws = _copy(composed, tmp_path)
    sb = demo.storyboard(Workspace(ws))
    keep = {"SC2", "SC8", "SC9"}
    sb["scenes"] = [s for s in sb["scenes"] if s["id"] in keep]
    sb["scenes"][1]["visual"]["recording"]["file"] = "recordings/not-yet-recorded.mp4"
    sb["scenes"][1]["visual"]["recording"].pop("start")
    sb["scenes"][1]["visual"]["recording"].pop("end")
    v = _save_approve(ws, tmp_path, sb)
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--stand-in", "--json", check=True)
    res = json.loads(r.stdout)
    assert res["action"] == "review-cut" and res["stand_in"] and res["problems"] == []
    assert [s["placeholder"] for s in res["scenes"]] == [False, True, False]
    assert "D-L-01-01-video-en-mp4" in _m(ws)["deliverables"], "the v1 final is still there"
    assert _m(ws)["deliverables"]["D-L-01-01-video-en-mp4"]["storyboard"]["version"] == 1, "a review cut is no deliverable"
    run_gv("-w", ws, "video", "request", "L-01-01", check=True)
    fake_render(ws, sv=v, video_id="fakevid0002")
    r = run_gv("-w", ws, "video", "compose", "L-01-01", "--final")
    assert r.returncode == 1 and "waits for recording(s): recordings/not-yet-recorded.mp4" in r.stderr


# ---------------------------------------------------------------- what makes people find it

VID = "D-L-01-01-video-en-mp4"


def test_a_final_video_gets_its_pack_and_is_itself_unchanged(composed, tmp_path):
    said = (composed / "said.txt").read_text()
    assert "NEXT, without being asked: a visibility pack" in said and f'gv.py visibility new "{VID}"' in said
    ws = _copy(composed, tmp_path)
    toml = ws / "gradvault.toml"
    toml.write_text(toml.read_text().replace('ai_disclosure = ""', 'ai_disclosure = "Presented by an AI avatar of A. Synthetic."')
                    .replace('networks = ["youtube", "instagram", "tiktok", "linkedin", "pinterest"]', 'networks = ["youtube", "linkedin"]'))
    w, cfg = Workspace(ws), load(toml)
    it = vis.find(w, cfg, VID)
    assert (it.kind, it.name, it.state, it.avatar) == ("video", "Lesson 01-01 - What a statement of purpose is for", "due", True)
    assert it.clip and it.clip.name == "video.mp4" and it.captions and it.seconds == pytest.approx(54.8, abs=1.5)
    empty = vis.skeleton(w, cfg, it)
    assert empty["ai_presenter"] is True and empty["chapters"] == [] and empty["picture"]["person"] == {"at": 0}, "under a minute: no chapters"

    p = pack("video", item=VID, networks=("linkedin",), name=it.name, chapters=[], shorts=[])
    p.pop("playlist")
    p["description"]["resources"] = []
    p["posts"]["linkedin"][0]["text"] = "A blank page is where most statements of purpose go wrong. Draw four boxes first. {link}"
    video = ws / FINAL
    before = video.read_bytes()
    r = vis.build(w, cfg, p, it)
    d = ws / "Ready to post"
    assert {f.name for f in d.iterdir()} == {
        "Lesson 01-01 - What a statement of purpose is for.mp4", "Lesson 01-01 - captions for upload.srt", "Lesson 01-01 - thumbnail.jpg",
        "Lesson 01-01 - picture for posts.jpg", "Lesson 01-01 - title, description and hashtags.txt", "Lesson 01-01 - posts for other pages.txt"}
    assert video.read_bytes() == before == (d / "Lesson 01-01 - What a statement of purpose is for.mp4").read_bytes()
    text = (d / "Lesson 01-01 - title, description and hashtags.txt").read_text()
    assert text.startswith(vis.SYNTHETIC) and "Presented by an AI avatar of A. Synthetic." in text and "CHAPTERS" not in text
    assert "Subtitles: Lesson 01-01 - captions for upload.srt" in text and (ws / r["look"]).is_file()
    assert {x.key: x.state for x in vis.items(w, cfg)} == {VID: "ready"}, "neither its copy nor the slides made for it are items of their own"
    assert not vis.notice(w, cfg)

    with w.transaction() as m:                      # built again: the same words, another file
        m["visibility"][VID]["version"] = "an earlier build"
    again = vis.find(w, cfg, VID)
    assert again.state == "outdated" and "the copy beside its texts is the earlier one" in again.why
    assert vis.build(w, cfg, p, again)["kept"] == [] and vis.find(w, cfg, VID).state == "ready"


def test_a_video_copied_to_the_folder_by_hand_is_one_item_not_two(composed, tmp_path):
    ws = _copy(composed, tmp_path)
    (ws / "Ready to post").mkdir()
    shutil.copyfile(ws / FINAL, ws / "Ready to post" / "Lesson 01-01 - What a statement of purpose is for.mp4")
    w, cfg = Workspace(ws), load(ws / "gradvault.toml")
    assert [x.key for x in vis.items(w, cfg)] == [VID]
    # With other pixels but the same words (a logo added later, say) the one in the folder stands for both.
    named = ws / "Ready to post" / "Lesson 01-01 - What a statement of purpose is for.mp4"
    named.write_bytes(named.read_bytes() + b"\0" * 64)
    shutil.copyfile(ws / FINAL.replace(".mp4", ".srt"), named.with_name("Lesson 01-01 - captions for upload.srt"))
    assert [x.key for x in vis.items(w, cfg)] == ["Ready to post/Lesson 01-01 - What a statement of purpose is for.mp4"]


def test_stills_come_from_the_presenter_alone(composed, tmp_path):
    ws = _copy(composed, tmp_path)
    r = json.loads(run_gv("-w", ws, "visibility", "stills", VID, "--json", check=True).stdout)
    assert r["clip"].endswith("/video.mp4") and r["ranked"] is False and os.path.isfile(r["sheet"]) and len(r["best"]) == 6
