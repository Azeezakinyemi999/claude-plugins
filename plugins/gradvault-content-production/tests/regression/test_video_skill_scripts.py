"""Regression tests for gradvault-video-production's five scripts, plus the
ledger's new request binding. Synthetic inputs only; no HeyGen call.

The single-avatar workflow must keep working exactly as before: an approval
without --request still moves a job through gate/mark/verify.
"""
from __future__ import annotations

import itertools
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import (VIDEO_SCRIPTS, advance, make_video, needs_ffmpeg, probe, run_gv, run_hook, run_py,
                      write_request)

LEDGER = VIDEO_SCRIPTS / "ledger.py"
CHECK = VIDEO_SCRIPTS / "check_script.py"
EXTRACT = VIDEO_SCRIPTS / "extract_sources.py"
BURN = VIDEO_SCRIPTS / "burn_captions.py"
FRAMES = VIDEO_SCRIPTS / "frames.py"

SCRIPT = ("Welcome to The Grad Vault. Today we look at what a statement of purpose is for. "
          "It tells a committee why you, why this program, and why now. Keep it specific and honest.")


@pytest.mark.parametrize("script", [LEDGER, CHECK, EXTRACT, BURN, FRAMES])
def test_every_script_has_help(script):
    r = run_py(script, "-h")
    assert r.returncode == 0 and "usage:" in r.stdout


# ---------------------------------------------------------------- check_script

def _check(tmp_path, text, *args):
    p = tmp_path / "script.txt"
    p.write_text(text)
    return run_py(CHECK, p, "--wpm", "144", *args)


def test_check_script_ok(tmp_path):
    r = _check(tmp_path, SCRIPT, "--max-seconds", "60", "--forbid", "TheGradVault")
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("text,needle,rc", [
    (SCRIPT + " [pause] Thanks.", "FAIL", 1),
    (SCRIPT.replace("Welcome to", "Welcome to TheGradVault and"), "FAIL", 1),
    (SCRIPT.replace("look at what", "look at the the what"), "WARN", 0),
    (SCRIPT + " Visit example.com today.", "WARN", 0),
    (SCRIPT + " Visit thegradvault.com today.", "FAIL", 1),  # --forbid is case-insensitive
])
def test_check_script_flags(tmp_path, text, needle, rc):
    r = _check(tmp_path, text, "--forbid", "TheGradVault")
    assert r.returncode == rc and needle in r.stdout, r.stdout


def test_check_script_length_ceiling(tmp_path):
    r = _check(tmp_path, " ".join([SCRIPT] * 6), "--max-seconds", "30")
    assert r.returncode == 1 and "FAIL" in r.stdout


# ---------------------------------------------------------------- extract_sources

def _fixtures(folder: Path) -> Path:
    import docx
    from pptx import Presentation
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    folder.mkdir()
    words = " ".join(["Research statements explain your questions and methods clearly."] * 8)
    (folder / "notes.md").write_text("# Funding\n\n" + words + "\n")
    (folder / "copy-of-notes.md").write_text("# Funding\n\n" + words + "\n")  # byte-identical
    (folder / "talk.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nHello and welcome.\n\n"
                                     "2\n00:00:02,000 --> 00:00:04,000\n" + words + "\n")
    (folder / "short.txt").write_text("Too short.")
    d = docx.Document()
    d.add_heading("Statement of purpose", 1)
    d.add_paragraph(words)
    d.save(folder / "sop.docx")
    prs = Presentation()
    for title in ("Slide one", "Slide two"):
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = title
        s.placeholders[1].text = words
    prs.save(folder / "deck.pptx")
    c = canvas.Canvas(str(folder / "guide.pdf"), pagesize=A4)
    for page in range(2):
        t = c.beginText(50, 780)
        for i in range(0, len(words), 80):
            t.textLine(words[i:i + 80])
        c.drawText(t)
        c.showPage()
    c.save()
    (folder / "data.xyz").write_text("binary-ish")
    return folder


def test_extract_sources_inventory(tmp_path):
    src = _fixtures(tmp_path / "in")
    before = {p.name: p.read_bytes() for p in src.iterdir()}
    out, inv = tmp_path / "sources", tmp_path / "inventory.json"
    run_py(EXTRACT, src, "--out", out, "--inventory", inv, check=True)
    items = json.loads(inv.read_text())
    items = items.get("files", items) if isinstance(items, dict) else items
    by = {Path(i["path"]).name: i for i in items}
    assert by["copy-of-notes.md"]["status"] == "duplicate" or by["notes.md"]["status"] == "duplicate"
    assert by["short.txt"]["status"] == "thin"
    assert by["data.xyz"]["status"] == "unsupported"
    for name in ("sop.docx", "deck.pptx", "guide.pdf", "talk.srt"):
        assert by[name]["status"] == "ok", by[name]
    texts = {p.name: p.read_text() for p in out.iterdir()}
    assert any("[Slide 2]" in t for t in texts.values())
    assert any("[Page 2]" in t for t in texts.values())
    assert {p.name: p.read_bytes() for p in src.iterdir()} == before, "inputs must stay untouched"


needs_textutil = pytest.mark.skipif(not shutil.which("textutil"), reason="macOS textutil not available")


def _extract_one(tmp_path, name, content):
    src = tmp_path / "in"
    src.mkdir()
    f = src / name
    if isinstance(content, bytes):
        f.write_bytes(content)
    else:
        f.write_text(content, encoding="utf-8")
    out, inv = tmp_path / "sources", tmp_path / "inventory.json"
    run_py(EXTRACT, src, "--out", out, "--inventory", inv, check=True)
    items = json.loads(inv.read_text())
    items = items.get("files", items) if isinstance(items, dict) else items
    (item,) = [i for i in items if Path(i["path"]).name == name]
    text = "\n".join(p.read_text() for p in out.iterdir()) if out.exists() else ""
    return item, text


WORDS = "Research statements explain your questions and methods clearly and honestly. " * 6


def test_extract_vtt_keeps_the_words_and_drops_the_timings(tmp_path):
    vtt = ("WEBVTT\n\nNOTE a comment line\n\n00:00:00.000 --> 00:00:02.000\nHello and welcome.\n\n"
           "intro\n00:00:02.000 --> 00:00:09.000 align:start\n" + WORDS + "\n")
    item, text = _extract_one(tmp_path, "talk.vtt", vtt)
    assert item["status"] == "ok" and "Hello and welcome." in text and "methods clearly" in text
    assert "-->" not in text and "WEBVTT" not in text


def test_extract_html_keeps_text_not_markup_or_scripts(tmp_path):
    html = ("<html><head><title>T</title><style>p{color:red}</style><script>var x = 'secret code';</script>"
            "</head><body><h1>Funding</h1><p>" + WORDS + "</p><p>Fees &amp; costs</p></body></html>")
    item, text = _extract_one(tmp_path, "page.html", html)
    assert item["status"] == "ok" and "Funding" in text and "Fees & costs" in text
    assert "<p>" not in text and "secret code" not in text and "color:red" not in text


@needs_textutil
@pytest.mark.parametrize("fmt", ["rtf", "odt", "doc"])
def test_extract_office_formats_through_textutil(tmp_path, fmt):
    import subprocess

    txt = tmp_path / "note.txt"
    txt.write_text("Funding basics\n\n" + WORDS)
    made = tmp_path / f"note.{fmt}"
    subprocess.run(["textutil", "-convert", fmt, str(txt), "-output", str(made)], check=True,
                   capture_output=True)
    (tmp_path / "x").mkdir()
    item, text = _extract_one(tmp_path / "x", made.name, made.read_bytes())
    assert item["status"] == "ok", item
    assert "Funding basics" in text and "methods clearly" in text


def test_extract_sources_dry_run_writes_nothing(tmp_path):
    src = _fixtures(tmp_path / "in")
    run_py(EXTRACT, src, "--out", tmp_path / "s", "--inventory", tmp_path / "i.json", "--dry-run", check=True)
    assert not (tmp_path / "s").exists() and not (tmp_path / "i.json").exists()


# ---------------------------------------------------------------- ledger

def _run(tmp_path, name="2026-01-01-test"):
    root = tmp_path / "videos"
    run = root / name
    run_py(LEDGER, "init", run, "--input", "synthetic", check=True)
    vdir = run / "videos" / "01-sop"
    vdir.mkdir(parents=True)
    (vdir / "script.txt").write_text(SCRIPT)
    r = run_py(LEDGER, "add", run, "--slug", "01-sop", "--title", "What a SOP is for", "--script",
               vdir / "script.txt", "--look", "look-test", "--voice", "voice-test", "--aspect", "16:9",
               "--est-seconds", "30", check=True)
    key = r.stdout.split()[0]
    assert re.fullmatch(r"gv-[0-9a-f]{8}", key)
    return run, key, vdir


def _request(run, key, tmp_path, script=SCRIPT, **extra):
    inp = {"avatarId": "look-test", "voiceId": "voice-test", "script": script,
           "title": f"{key} what a sop is for", "aspectRatio": "16:9", "resolution": "720p", **extra}
    return write_request(tmp_path / f"{key}-request.json", "create_video_from_avatar", inp), inp


def test_ledger_original_flow_still_works(tmp_path):
    run, key, vdir = _run(tmp_path)
    run_py(LEDGER, "approve", run, key, "--note", "yes (synthetic)", check=True)
    assert run_py(LEDGER, "gate", run, key).stdout.startswith("SUBMIT")
    run_py(LEDGER, "mark", run, key, "--status", "submitting", "--engine", "heygen_voice", check=True)
    assert run_py(LEDGER, "gate", run, key).returncode == 2, "in flight means RECONCILE"
    run_py(LEDGER, "mark", run, key, "--status", "submitted", "--video-id", "vid-1", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "completed", "--duration", "30.2",
           "--page-url", "https://app.heygen.com/videos/vid-1", check=True)
    (vdir / "video.mp4").write_bytes(b"\x00" * 64)
    run_py(LEDGER, "mark", run, key, "--status", "downloaded", "--file", "video.mp4", check=True)
    assert run_py(LEDGER, "verify", run).stdout.startswith("OK")
    assert run_py(LEDGER, "gate", run, key).returncode == 1
    job = json.loads((run / "jobs.json").read_text())["jobs"][key]
    assert job["kind"] == "avatar"


def test_ledger_duplicate_across_runs(tmp_path):
    run, key, vdir = _run(tmp_path)
    run_py(LEDGER, "approve", run, key, "--note", "yes", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitted", "--video-id", "vid-1", check=True)
    run2, key2, _ = _run(tmp_path, "2026-01-02-again")
    assert key2 == key
    assert json.loads((run2 / "jobs.json").read_text())["jobs"][key]["status"] == "duplicate"


def test_ledger_refuses_signed_urls(tmp_path):
    run, key, _ = _run(tmp_path)
    run_py(LEDGER, "approve", run, key, "--note", "yes", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitted", "--video-id", "v", check=True)
    r = run_py(LEDGER, "mark", run, key, "--status", "completed",
               "--page-url", "https://x.example/v.mp4?Signature=abc&Expires=1")
    assert r.returncode != 0 and "signed" in (r.stdout + r.stderr)


def test_ledger_binding_validation(tmp_path):
    run, key, _ = _run(tmp_path)
    req, _ = _request(run, key, tmp_path)
    r = run_py(LEDGER, "approve", run, key, "--note", "yes", "--request", req)
    assert r.returncode != 0 and "go together" in (r.stdout + r.stderr)
    r = run_py(LEDGER, "approve", run, key, "--note", "yes", "--request", req, "--session", "${CLAUDE_SESSION_ID}")
    assert r.returncode != 0 and "real session id" in (r.stdout + r.stderr)
    bad, _ = _request(run, key, tmp_path, title="gv-ffffffff someone else")
    r = run_py(LEDGER, "approve", run, key, "--note", "yes", "--request", bad, "--session", "S1")
    assert r.returncode != 0 and "must start with the job key" in (r.stdout + r.stderr)


_TU = itertools.count(1)


def _hook(cwd, inp, session="S1", tool="create_video_from_avatar"):
    # Every call is a new tool call, with its own id, as in Claude Code.
    payload = {"session_id": session, "tool_name": f"mcp__heygen__{tool}", "tool_input": inp,
               "cwd": str(cwd), "tool_use_id": f"tu-{next(_TU)}"}
    return run_hook(payload)[1]


def _production(tmp_path):
    """A workspace in the production phase: the only place a paid call can
    pass. The ledger run lives in its videos/ folder."""
    ws = tmp_path / "ws"
    run_gv("init", ws, check=True)
    advance(ws, "production", session="S1")
    return ws


def test_hook_with_ledger_binding_submits_once(tmp_path):
    ws = _production(tmp_path)
    run, key, _ = _run(ws)
    req, inp = _request(run, key, tmp_path)
    run_py(LEDGER, "approve", run, key, "--note", "yes, render it", "--request", req, "--session", "S1", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    assert _hook(ws, inp) is None
    second = _hook(ws, inp)["hookSpecificOutput"]["permissionDecisionReason"]
    assert "already submitted under this approval" in second
    job = json.loads((run / "jobs.json").read_text())["jobs"][key]
    assert job["hook_spends"] == 1 and job["spend_allowance"] == 1


@pytest.mark.parametrize("case", ["unbound", "other-session", "changed", "planned"])
def test_hook_with_ledger_refusals(tmp_path, case):
    ws = _production(tmp_path)
    run, key, _ = _run(ws)
    req, inp = _request(run, key, tmp_path)
    if case == "unbound":
        run_py(LEDGER, "approve", run, key, "--note", "yes", check=True)
        expect = "not bound to a request"
    elif case != "planned":
        run_py(LEDGER, "approve", run, key, "--note", "yes", "--request", req, "--session", "S1", check=True)
        expect = {"other-session": "another session", "changed": "differs from the one approved"}[case]
    else:
        expect = "is planned"
    session = "S2" if case == "other-session" else "S1"
    send = {**inp, "script": inp["script"] + " Extra."} if case == "changed" else inp
    dec = _hook(ws, send, session=session)
    assert dec and expect in dec["hookSpecificOutput"]["permissionDecisionReason"]


def test_retry_engine_grants_one_more_bound_submission(tmp_path):
    ws = _production(tmp_path)
    run, key, _ = _run(ws)
    req, inp = _request(run, key, tmp_path, voiceSettings={"engine_settings": {"engine_type": "heygen_voice"}})
    run_py(LEDGER, "approve", run, key, "--note", "yes", "--request", req, "--session", "S1", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitting", "--engine", "heygen_voice", check=True)
    assert _hook(ws, inp) is None
    run_py(LEDGER, "mark", run, key, "--status", "failed", "--error", "Voice engine not supported", check=True)
    inp2 = {**inp, "voiceSettings": {"engine_settings": {"engine_type": "elevenlabs"}}}
    req2 = write_request(tmp_path / "retry.json", "create_video_from_avatar", inp2)
    run_py(LEDGER, "retry-engine", run, key, "--engine", "elevenlabs", "--request", req2, "--session", "S1", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitting", "--engine", "elevenlabs", check=True)
    assert _hook(ws, inp) is not None, "the old request is no longer covered"
    assert _hook(ws, inp2) is None
    assert _hook(ws, inp2) is not None, "and the fallback is single-use"


def test_ledger_run_inside_workspace_needs_production(tmp_path):
    ws = tmp_path / "ws"
    run_gv("init", ws, check=True)
    run, key, _ = _run(ws)  # <ws>/videos/<run>
    req, inp = _request(run, key, tmp_path)
    run_py(LEDGER, "approve", run, key, "--note", "yes", "--request", req, "--session", "S1", check=True)
    run_py(LEDGER, "mark", run, key, "--status", "submitting", check=True)
    dec = _hook(ws, inp)
    assert "development phase" in dec["hookSpecificOutput"]["permissionDecisionReason"]
    job = json.loads((run / "jobs.json").read_text())["jobs"][key]
    assert job.get("hook_spends", 0) == 0, "a phase refusal spends nothing"


# ---------------------------------------------------------------- burn_captions and frames (media)

SRT = """1
00:00:00,000 --> 00:00:01,500
Welcome to the Grad Vault.

2
00:00:01,500 --> 00:00:02,600
Today we look at

3
00:00:02,600 --> 00:00:03,200
statements.

4
00:00:03,200 --> 00:00:04,000
Keep them specific.
"""


@needs_ffmpeg
def test_burn_captions_end_to_end(tmp_path):
    vdir = tmp_path / "01-x"
    vdir.mkdir()
    make_video(vdir / "video.mp4", seconds=4, size="640x360")
    (vdir / "captions.srt").write_text(SRT)
    (vdir / "script.txt").write_text("Welcome to the Grad Vault. Today we look at statements. Keep them specific.")
    r = run_py(BURN, vdir, "--dry-run", check=True)
    assert not (vdir / "video-captioned.mp4").exists() and not (vdir / "captions-clean.srt").exists()
    run_py(BURN, vdir, check=True)
    clean = (vdir / "captions-clean.srt").read_text()
    assert "Today we look at statements." in clean, "the one-word tail cue is merged"
    words = lambda s: re.findall(r"[A-Za-z']+", re.sub(r"\d\d:\d\d:\d\d,\d\d\d --> .*|^\d+$", "", s, flags=re.M))
    assert words(clean) == words(SRT), "merging never changes the words"
    a, b = probe(vdir / "video.mp4"), probe(vdir / "video-captioned.mp4")
    assert abs(float(a["format"]["duration"]) - float(b["format"]["duration"])) < 0.15
    assert {s["codec_type"] for s in b["streams"]} == {"video", "audio"}
    assert run_py(BURN, vdir).returncode != 0, "refuses to overwrite without --force"


def test_burn_captions_writes_the_brand_name_the_voice_says(tmp_path):
    vdir = tmp_path / "01-x"
    vdir.mkdir()
    (vdir / "captions.srt").write_text(SRT)
    (vdir / "script.txt").write_text("Welcome to the Grad Vault. Today we look at statements. Keep them specific.")
    r = run_py(BURN, vdir, "--no-burn", "--name-spoken", "The Grad Vault", "--name-written", "TheGradVault", check=True)
    assert "captions match script.txt word for word" in r.stdout, "the spoken words are what is compared"
    clean = (vdir / "captions-clean.srt").read_text()
    assert "Welcome to TheGradVault." in clean and "Grad Vault" not in clean
    assert run_py(BURN, vdir, "--no-burn", "--force", "--name-written", "TheGradVault").returncode != 0, "needs both names"


@needs_ffmpeg
@pytest.mark.parametrize("w,h", [(1280, 720), (720, 1280), (720, 720)])
def test_a_wrapped_caption_sits_on_one_even_box(tmp_path, w, h):
    """Each line had its own see-through box, and the two overlapped in a darker strip."""
    vdir = tmp_path / "01-x"
    vdir.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=white:s={w}x{h}:d=1", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=stereo", "-shortest", "-pix_fmt", "yuv420p", str(vdir / "video.mp4")], check=True)
    (vdir / "captions.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nWill it waive the application fee, the English "
                                       "test, or the GRE, which is a standardised exam?\n")
    run_py(BURN, vdir, check=True)
    px = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.5", "-i", str(vdir / "video-captioned.mp4"), "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
    box = [i for i, v in enumerate(px) if v < 200]
    left, right = min(i % w for i in box), max(i % w for i in box)
    top, bottom = box[0] // w, box[-1] // w
    assert bottom - top > 2 * 10 / 288 * h, "the caption has more than one line"
    corners = [px[y * w + x] for y in (top + 3, bottom - 3) for x in (left + 3, right - 3)]
    assert max(corners) < 160, "one box reaches all four corners, whichever line is longer"
    assert min(corners) - min(px) <= 10, "nothing in the box is darker than the box"


@needs_ffmpeg
def test_frames_sheet(tmp_path):
    v = make_video(tmp_path / "v.mp4", seconds=6)
    out = tmp_path / "frames"
    run_py(FRAMES, "sheet", v, "--out", out, "--every", "2", "--at", "1,5", check=True)
    assert len(list(out.glob("*.png")) + list(out.glob("*.jpg"))) >= 3
