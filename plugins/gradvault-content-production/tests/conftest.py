"""Shared fixtures. Run from the plugin folder with the private environment:

    ~/.cache/gradvault-content-production/venv/bin/python -m pytest tests

(or `gv.py selftest`). Every test works in a temporary folder; nothing
touches a real workspace, the active-workspace pointer or HeyGen.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

sys.dont_write_bytecode = True   # the tests import the skill's modules themselves

PLUGIN = Path(__file__).resolve().parents[1]
SKILL = PLUGIN / "skills" / "gradvault-content-production"
SCRIPTS = SKILL / "scripts"
VIDEO_SKILL = PLUGIN / "skills" / "gradvault-video-production"
VIDEO_SCRIPTS = VIDEO_SKILL / "scripts"
GV = SCRIPTS / "gv.py"
HOOK = SCRIPTS / "hooks" / "heygen_guard.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDENS = Path(__file__).resolve().parent / "goldens"

for p in (str(SCRIPTS), str(VIDEO_SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

HAS_FFMPEG = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe not installed")


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    """No test may read or change the real active-workspace pointer."""
    monkeypatch.setenv("GRADVAULT_CONFIG_HOME", str(tmp_path / "_cfghome"))
    monkeypatch.delenv("GRADVAULT_WORKSPACE", raising=False)
    monkeypatch.setenv("GV_NO_REEXEC", "1")


def run_gv(*args, cwd=None, check=False, input_text=None):
    env = dict(os.environ, GV_NO_REEXEC="1", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, str(GV), *map(str, args)], cwd=cwd, env=env,
                       capture_output=True, text=True, input=input_text)
    if check and r.returncode != 0:
        raise AssertionError(f"gv {' '.join(map(str, args))} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r


def run_py(script: Path, *args, cwd=None, check=False, python=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([python or sys.executable, str(script), *map(str, args)], cwd=cwd, env=env,
                       capture_output=True, text=True)
    if check and r.returncode != 0:
        raise AssertionError(f"{script.name} {' '.join(map(str, args))} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}")
    return r


def run_hook(payload, python=None, raw=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([python or sys.executable, str(HOOK)], input=raw if raw is not None else json.dumps(payload),
                       env=env, capture_output=True, text=True)
    decision = json.loads(r.stdout) if r.stdout.strip() else None
    return r.returncode, decision, r.stderr


@pytest.fixture
def ws(tmp_path):
    root = tmp_path / "ws"
    run_gv("init", root, check=True)
    return root


def advance(root: Path, to: str, session: str = "S-test"):
    order = ["development", "onboarding", "gathering", "readiness", "production"]
    from gvlib.manifest import Workspace

    cur = Workspace(root).phase()
    for ph in order[order.index(cur) + 1: order.index(to) + 1]:
        run_gv("-w", root, "phase", "set", ph, "--note", f"test: enter {ph}", "--session", session, check=True)


def write_request(path: Path, tool: str, inp: dict) -> Path:
    path.write_text(json.dumps({"tool": tool, "input": inp}, indent=2))
    return path


def make_video(path: Path, seconds: float = 4.0, size: str = "640x360", color: str | None = None):
    """A synthetic clip with a tone, standing in for an avatar render."""
    src = f"color=c={color}:s={size}:d={seconds}" if color else f"testsrc=s={size}:d={seconds}:r=25"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", src,
                    "-f", "lavfi", "-i", f"sine=f=440:d={seconds}", "-shortest", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)
    return path


def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def fake_srt(script: str, wpm: float = 144.0, lead: float = 0.25, max_words: int = 7,
             merge_after: int | None = None) -> tuple[str, float]:
    """Captions shaped like a render's: real-looking timestamps, cues that
    start at sentence starts (unless merge_after joins one sentence end with
    the next sentence's start into one cue). Returns (srt, spoken seconds)."""
    import re

    per = 60.0 / wpm
    sentences = [s for s in re.split(r"(?<=[.?!])\s+", script.strip()) if s]
    cues, t = [], lead
    for i, s in enumerate(sentences):
        ws = s.split()
        chunks = [ws[k:k + max_words] for k in range(0, len(ws), max_words)]
        for ch in chunks:
            cues.append([t, t + len(ch) * per, " ".join(ch)])
            t += len(ch) * per
        t += 0.15
        if merge_after is not None and i == merge_after and len(cues) >= 1:
            cues[-1].append("merge")
    out, k = [], 0
    while k < len(cues):
        c = cues[k]
        if len(c) == 4 and k + 1 < len(cues):  # join this sentence's last cue with the next one
            n = cues[k + 1]
            c = [c[0], n[1], c[2] + " " + n[2]]
            k += 1
        out.append(c[:3])
        k += 1

    def f(x):
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    srt = "".join(f"{i}\n{f(a)} --> {f(b)}\n{txt}\n\n" for i, (a, b, txt) in enumerate(out, 1))
    return srt, t + 0.3


def fake_render(ws_root: Path, lid: str = "L-01-01", sv: int = 1, video_id: str = "fakevid0001",
                lang: str | None = None, **kw) -> Path:
    """Stand in for the video skill's render steps after a yes: a synthetic
    video.mp4 and captions.srt in the ledger run, and the job moved through
    approved -> submitting -> submitted -> completed -> downloaded. `lang`
    picks a translated storyboard's render (manifest key "<sv>-<lang>")."""
    vkey = f"{sv}-{lang}" if lang else str(sv)
    rec = json.loads((ws_root / ".gradvault/manifest.json").read_text())["videos"][lid][vkey]
    run = ws_root / rec["run"]
    vdir = run / "videos" / rec["slug"]
    srt, secs = fake_srt((vdir / "script.txt").read_text(), **kw)
    (vdir / "captions.srt").write_text(srt)
    make_video(vdir / "video.mp4", seconds=round(secs, 2), size="1280x720", color="0x2b6cb0")
    ledger = VIDEO_SCRIPTS / "ledger.py"
    key = rec["key"]
    run_py(ledger, "approve", run, key, "--note", "synthetic test approval (no request bound)", check=True)
    for args in (("--status", "submitting"), ("--status", "submitted", "--video-id", video_id),
                 ("--status", "completed", "--duration", f"{secs:.1f}"),
                 ("--status", "downloaded", "--file", "video.mp4", "--file", "captions.srt")):
        run_py(ledger, "mark", run, key, *args, check=True)
    return vdir


# ---------------------------------------------------------------- a voice recording and a presenter clip that can be checked

def spoken_words(paragraphs, per_letter=0.035, early=0.18, rest=0.40):
    """[(word, start, end, when it is really over)] by paragraph, as a voice
    would say them: short closed moments between words, a rest after a
    sentence, a longer one (`rest`) between paragraphs. `early`: the last
    word of a paragraph is said to end this much too soon, as HeyGen's times
    do. A real voice rests for 0.27 to 0.55 s."""
    out, t = [], 0.34
    for p in paragraphs:
        ws, row = p.split(), []
        for i, w in enumerate(ws):
            z = t + 0.12 + per_letter * len(w)
            row.append((w, round(t, 3), round(z - early if i == len(ws) - 1 else z, 3), round(z, 3)))
            t = z + (0.22 if w[-1] in ".?!" else 0.03)
        out.append(row)
        t += rest - 0.22
    return out


def write_tones(path: Path, rows, tones, seconds, rate=48000, level=0.25):
    """A sound with one tone for every paragraph, heard only while its words are said."""
    import array
    import math
    import wave

    pcm = array.array("h", bytes(2 * int(seconds * rate)))
    for row, hz in zip(rows, tones):
        wave_ = [int(32767 * level * math.sin(2 * math.pi * hz * n / rate)) for n in range(rate // 10)]   # whole periods of 10 Hz steps
        for _, a, _, z in row:
            i, j = int(a * rate), min(int(z * rate), len(pcm))
            for k in range(i, j, len(wave_)):
                part = wave_[:min(len(wave_), j - k)]
                pcm[k:k + len(part)] = array.array("h", part)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return path


def fake_voice(folder: Path, text: str, first_tone=300, rest=0.40) -> tuple[Path, Path, list]:
    """HeyGen's answer to a voice order: the sound, and the answer with the
    word times. Paragraph n has the tone first_tone + 40 n. Returns (sound,
    answer file, the spoken words)."""
    paragraphs = text.split("\n\n")
    rows = spoken_words(paragraphs, rest=rest)
    seconds = rows[-1][-1][3] + 0.3
    folder.mkdir(parents=True, exist_ok=True)
    sound = write_tones(folder / "answer.wav", rows, [first_tone + 40 * n for n in range(len(rows))], seconds)
    answer = folder / "answer.json"
    answer.write_text(json.dumps({"audio_url": "https://files.example/voice.wav?Signature=secret", "duration": seconds,
                                  "original_words": [{"text": w, "start_time": a, "end_time": b}
                                                     for r in rows for w, a, b, _ in r]}))
    return sound, answer, rows


def fake_presenter(ws_root: Path, lid="L-01-01", sv=1, tone=800, video_id="fakevid0001", size=(640, 360), rest=0.40) -> list:
    """The presenter's render, downloaded: 25 pictures a second, bright (an
    open mouth) only while a word is said. Paragraph n has the tone
    tone + 40 n. Returns the spoken words."""
    import re as _re

    rec = json.loads((ws_root / ".gradvault/manifest.json").read_text())["videos"][lid][str(sv)]
    run = ws_root / rec["run"]
    vdir = run / "videos" / rec["slug"]
    rows = spoken_words((vdir / "script.txt").read_text().strip().split("\n\n"), per_letter=0.03, rest=rest)
    seconds = round(rows[-1][-1][3] + 0.4, 2)
    sound = write_tones(vdir / "tone.wav", rows, [tone + 40 * n for n in range(len(rows))], seconds)
    shut, wide = bytes((24, 60, 110)) * (size[0] * size[1]), bytes((235, 200, 60)) * (size[0] * size[1])
    p = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                          f"{size[0]}x{size[1]}", "-r", "25", "-i", "-", "-i", str(sound), "-c:v", "libx264", "-preset",
                          "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(vdir / "video.mp4")], stdin=subprocess.PIPE)
    for n in range(int(seconds * 25)):
        t = (n + 0.5) / 25
        p.stdin.write(wide if any(a <= t < z for r in rows for _, a, _, z in r) else shut)
    p.stdin.close()
    assert p.wait() == 0
    sound.unlink()

    def f(x):
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    cues = []
    for r in rows:
        line = []
        for i, w in enumerate(r):
            line.append(w)
            if _re.search(r"[.?!]$", w[0]) or len(line) == 7 or i == len(r) - 1:
                cues.append((line[0][1], line[-1][3] + 0.12, " ".join(x[0] for x in line)))
                line = []
    (vdir / "captions.srt").write_text("".join(f"{i}\n{f(a)} --> {f(b)}\n{txt}\n\n" for i, (a, b, txt) in enumerate(cues, 1)))
    ledger, key = VIDEO_SCRIPTS / "ledger.py", rec["key"]
    run_py(ledger, "approve", run, key, "--note", "synthetic test approval (no request bound)", check=True)
    for args in (("--status", "submitting"), ("--status", "submitted", "--video-id", video_id),
                 ("--status", "completed", "--duration", f"{seconds:.1f}"),
                 ("--status", "downloaded", "--file", "video.mp4", "--file", "captions.srt")):
        run_py(ledger, "mark", run, key, *args, check=True)
    return rows
