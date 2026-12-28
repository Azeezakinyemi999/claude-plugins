"""Local composition of a storyboard: the avatar render (and, for a presenter
seen only at the ends, the voice recording) plus slides, diagrams, cards and
the user's own recordings, put together with FFmpeg.

Every scene becomes a "plate" (a still at the canvas size, or the user's
recording scaled onto the canvas) with the avatar over it where the layout
calls for it: the whole frame (1), a side panel (2), or a rounded corner
window (4, 7). Slides, diagrams and cards are drawn in the part of the frame
the avatar leaves free and above the captions, so neither ever covers their
text; text that does not fit, or is too small for a phone, is reported.
Scenes are joined with hard cuts or FFmpeg transitions; a
transition never shortens the narration, because the outgoing scene is
lengthened by the transition's duration. The narration is the render's own
audio, cut at the scene boundaries; with `presenter: ends` only the
presenter's scenes use it, and the voice recording speaks the others
(voiceover.py). A recording with its own sound is inserted with its sound,
loudness-normalised. Captions are remapped onto the final timeline, written
as a sidecar SRT and burned in.

A review cut can be made before any render, with a stand-in avatar and
word-count timing, or with the real voice when it is there; it is marked as
such on every frame and is never a deliverable.
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import jsonio, timing, watermark
from . import voiceover as vo
from .env import VIDEO_SKILL_DIR

CANVAS = {"16:9": {"720p": (1280, 720), "1080p": (1920, 1080)},
          "9:16": {"720p": (720, 1280), "1080p": (1080, 1920)}}
FPS = 30
RATE = 48000          # samples a second of the finished sound: 1600 for every picture
PANEL = 0.34          # layout 2: the avatar panel's share of the width (16:9) or height (9:16 uses 0.5)
PIP = 0.28            # layouts 4 and 7: default window width as a share of the frame width
PLACEHOLDER_SECONDS = 5.0
MIN_TEXT = 23 / 720   # smaller text (as a share of the frame's short side) is hard to read on a phone
BUILDER_VERSION = 3
Box = Tuple[int, int, int, int]   # x, y, width, height


class ComposeError(RuntimeError):
    pass


@dataclass
class Seg:
    scene: Dict[str, Any]
    dur: float                                  # length on the final timeline
    final_start: float = 0.0
    pad: float = 0.0                            # tail for the transition into the next scene
    span: Optional[Tuple[float, float]] = None  # narrated scenes: on the render's timeline, or the voice recording's
    audio: str = "avatar"                       # avatar | voice | own | silent
    plate: Optional[Path] = None                # still at canvas size
    clip: Optional[Path] = None                 # recording
    clip_start: float = 0.0
    clip_end: Optional[float] = None
    placeholder: bool = False
    trans: Tuple[str, float] = ("cut", 0.0)    # into this scene
    notes: List[str] = field(default_factory=list)
    lead: float = 0.0                           # silence before the words (presenter: ends)
    face: Optional[Tuple[float, float]] = None  # the pictures of the render that may be shown here
    fade: Tuple[bool, bool] = (False, False)    # the sound is cut at the scene's start, at its end
    exact: bool = False                         # its length is a whole number of frames

    @property
    def layout(self) -> int:
        return int(self.scene["layout"])


# ---------------------------------------------------------------- tools

def _run(cmd: List[str], cwd: Optional[Path] = None, timeout: int = 900) -> str:
    r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        tail = "\n".join(r.stderr.strip().splitlines()[-12:])
        raise ComposeError(f"{Path(cmd[0]).name} failed:\n{tail}")
    return r.stdout


def ffmpeg_ready() -> str:
    """'' when ffmpeg can compose (xfade, overlay, alphamerge, subtitles), else why not."""
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        return "ffmpeg and ffprobe are needed (brew install ffmpeg)"
    out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
    missing = [f for f in ("xfade", "overlay", "alphamerge", "subtitles", "loudnorm", "drawtext")
               if f" {f} " not in out]
    return f"this ffmpeg lacks: {', '.join(missing)}" if missing else ""


def probe(path: Path) -> Dict[str, Any]:
    out = _run(["ffprobe", "-v", "error", "-show_entries",
                "format=duration:stream=codec_type,codec_name,width,height,r_frame_rate,duration",
                "-of", "json", str(path)])
    d = json.loads(out)
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video"), {})
    a = next((s for s in d.get("streams", []) if s["codec_type"] == "audio"), None)
    num, _, den = str(v.get("r_frame_rate", "0/1")).partition("/")
    return {"duration": float(d.get("format", {}).get("duration", 0) or 0), "width": v.get("width"),
            "height": v.get("height"), "vcodec": v.get("codec_name"),
            "fps": round(float(num) / float(den or 1), 2) if num else None,
            "audio": bool(a), "acodec": a.get("codec_name") if a else None,
            "audio_duration": float(a.get("duration", 0) or 0) if a else 0.0}


def _hex(c: str) -> str:
    return "0x" + c.lstrip("#")


def _even(x: float) -> int:
    return max(2, int(round(x / 2.0)) * 2)


def avatar_box(scene: Dict[str, Any], size: Tuple[int, int]) -> Optional[Box]:
    """Where the presenter is in this scene, or None when it shows none."""
    W, H = size
    lay, place = int(scene["layout"]), scene.get("avatar") or {}
    pos = place.get("position")
    if lay == 1:
        return 0, 0, W, H
    if lay == 2 and W > H:
        pw = _even(W * PANEL)
        return (W - pw if (pos or "right") == "right" else 0), 0, pw, H
    if lay == 2:
        ph = _even(H * 0.5)
        return 0, (H - ph if (pos or "bottom") == "bottom" else 0), W, ph
    if lay == 4 or (lay == 7 and scene.get("avatar")):
        pw = _even(W * float(place.get("size", PIP)))
        ph = min(_even(pw * 4 / 3), _even(H * 0.6))
        edge = _even(min(W, H) * 0.035)
        corner = pos or "bottom-right"
        return (W - pw - edge if corner.endswith("right") else edge,
                H - ph - edge if corner.startswith("bottom") else edge, pw, ph)
    return None


def free_region(scene: Dict[str, Any], size: Tuple[int, int]) -> Box:
    """The part of the frame the presenter leaves free: beside the panel or
    window, or above or below it in an upright frame."""
    W, H = size
    box = avatar_box(scene, size)
    if box is None or int(scene["layout"]) == 1:
        return 0, 0, W, H
    x, y, w, h = box
    if W > H:
        return (0, 0, x, H) if x > W - x - w else (x + w, 0, W - x - w, H)
    return (0, 0, W, y) if y > H - y - h else (0, y + h, W, H - y - h)


def caption_top(size: Tuple[int, int]) -> int:
    """The highest line that burned-in captions reach (two lines of them)."""
    bc = _video_skill_module("burn_captions")
    s = bc.PRESETS[bc.preset_for(size)]
    return int(size[1] * (1 - (s["MarginV"] + 2 * s["FontSize"] + s["Outline"]) / 288))


def caption_space(region: Box, size: Tuple[int, int], captions: bool) -> int:
    """Pixels to leave empty at the bottom of `region` so captions cover nothing."""
    return max(0, region[1] + region[3] - caption_top(size)) if captions else 0


def caption_area(scene: Dict[str, Any], size: Tuple[int, int]) -> Tuple[int, int]:
    """(left, width) of the strip captions are centred in: in a wide frame,
    beside the presenter when the panel or window reaches down to them."""
    W, H = size
    box = avatar_box(scene, size)
    if W <= H or int(scene["layout"]) == 1 or box is None or box[1] + box[3] <= caption_top(size):
        return 0, W
    x, _, w, _ = free_region(scene, size)
    return x, w


def text_notes(scene: Dict[str, Any], problems: Sequence[str], smallest: float, short_side: int
               ) -> Tuple[List[str], List[str]]:
    """(problems, warnings) about one scene's on-screen text, with what to do about it."""
    shared = int(scene["layout"]) in (2, 4)
    advice = "show it full screen (layout 3 or 5), or use fewer words" if shared else "use fewer words, or two scenes"
    out = [f"{scene['id']}: {p}; {advice}" for p in problems]
    if out or not smallest or smallest >= MIN_TEXT * short_side - 0.5:
        return out, []
    return [], [f"{scene['id']}: its smallest text is about {smallest / short_side * 720:.0f} pixels high on a 720p "
                f"frame, hard to read on a phone; {advice}"]


def _video_skill_module(name: str):
    p = str(VIDEO_SKILL_DIR / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)
    return __import__(name)


# ---------------------------------------------------------------- plates (Pillow)

def _font(size: int, bold: bool, family: str):
    from PIL import ImageFont

    from .pdf_render import ttf_path

    path = ttf_path(family, bold) or ttf_path("Arial", bold) or ttf_path("DejaVu Sans", bold)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default()


def _wrap(draw, text: str, font, width: int) -> List[str]:
    out: List[str] = []
    for para in text.split("\n"):
        line = ""
        for w in para.split():
            trial = f"{line} {w}".strip()
            if draw.textlength(trial, font=font) <= width or not line:
                line = trial
            else:
                out.append(line)
                line = w
        out.append(line)
    return out


def card_png(card: Dict[str, Any], brand: Dict[str, Any], size: Tuple[int, int], out: Path,
             region: Optional[Box] = None, clear: int = 0, top: int = 0) -> Dict[str, Any]:
    """A branded section card: eyebrow, title, rule and up to five lines,
    drawn inside `region` (the whole frame without one), above its last
    `clear` pixels and below its first `top` ones (where the logo is). Long
    text is set smaller until it fits. Returns the smallest text size in
    pixels and any problem."""
    from PIL import Image, ImageDraw

    W, H = size
    x0, y0, rw, rh = region or (0, 0, W, H)
    img = Image.new("RGB", size, brand["background"])
    d = ImageDraw.Draw(img)
    m, pad = int(rw * 0.08), int(rh * 0.06)
    head = max(pad, top)
    width, avail = rw - 2 * m, rh - clear - head - pad
    unit, least = min(W, H * 16 / 9), int(MIN_TEXT * min(W, H)) + 1
    fam_h, fam_b = brand.get("heading_font", "Helvetica"), brand.get("body_font", "Helvetica")
    lines, dent = card.get("lines", []), int(unit * 0.03)
    for k in (1.0, 0.94, 0.88, 0.82, 0.76, 0.7, 0.64, 0.58):
        title_size, body_size = max(least, int(unit * 0.052 * k)), max(least, int(unit * 0.028 * k))
        tf, bf = _font(title_size, True, fam_h), _font(body_size, False, fam_b)
        ef = _font(max(least, int(unit * 0.022 * k)), True, fam_b)
        titles = _wrap(d, card["title"], tf, width)
        eyebrow = _wrap(d, card["eyebrow"].upper(), ef, width) if card.get("eyebrow") else []
        body = [_wrap(d, raw, bf, width - dent) for raw in lines]
        lh_t, lh_b, lh_e = int(title_size * 1.18), int(body_size * 1.5), int(unit * 0.04)
        block = (lh_e * len(eyebrow) + lh_t * len(titles) + int(unit * 0.05)
                 + sum(lh_b * len(b) + int(body_size * 0.2) for b in body))
        wide = max([d.textlength(w, font=tf) - width for w in card["title"].split()]
                   + [d.textlength(w, font=bf) - width + dent for raw in lines for w in raw.split()])
        if block <= avail and wide <= 0 and len(titles) <= 4:
            problems: List[str] = []
            break
    else:
        problems = ["the card has more text than fits"]
    if len(titles) > 1 and len(titles[-1].split()) == 1:  # no lone last word
        for shrink in (0.9, 0.8, 0.7):
            alt = _wrap(d, card["title"], tf, int(width * shrink))
            if len(alt) == len(titles) and len(alt[-1].split()) > 1:
                titles = alt
                break
    x, y = x0 + m, y0 + head + max(0, (avail - block) // 2)
    for l in eyebrow:
        d.text((x, y), l, font=ef, fill=brand["primary"])
        y += lh_e
    for l in titles:
        d.text((x, y), l, font=tf, fill=brand["primary"])
        y += lh_t
    y += int(unit * 0.015)
    d.rectangle([x, y, x + int(width * 0.25), y + max(3, int(unit * 0.005))], fill=brand["primary"])
    y += int(unit * 0.035)
    for b in body:
        d.text((x, y), "\u2022", font=bf, fill=brand["primary"])
        for l in b:
            d.text((x + dent, y), l, font=bf, fill=brand["text"])
            y += lh_b
        y += int(body_size * 0.2)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return {"smallest": body_size if lines else title_size, "problems": problems}


def fit_png(src: Path, size: Tuple[int, int], region: Box, bg: str, out: Path, margin: float = 0.05) -> Path:
    """A canvas-size plate with `src` fitted (never cropped) into `region`:
    edge to edge when it was drawn for that shape, else with a margin."""
    from PIL import Image

    x, y, w, h = region
    plate = Image.new("RGB", size, bg)
    im = Image.open(src).convert("RGB")
    if abs(im.width / im.height - w / h) < 0.01 * w / h:
        margin = 0.0
    mw, mh = int(w * margin), int(h * margin)
    bw, bh = max(1, w - 2 * mw), max(1, h - 2 * mh)
    r = min(bw / im.width, bh / im.height)
    im = im.resize((max(1, int(im.width * r)), max(1, int(im.height * r))), Image.LANCZOS)
    plate.paste(im, (x + (w - im.width) // 2, y + (h - im.height) // 2))
    out.parent.mkdir(parents=True, exist_ok=True)
    plate.save(out)
    return out


def mask_png(w: int, h: int, radius: int, out: Path) -> Path:
    from PIL import Image, ImageDraw

    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)
    im.save(out)
    return out


# ---------------------------------------------------------------- plan

def plan(sb: Dict[str, Any], bounds: Optional[timing.Bounds], recordings: Dict[str, Optional[float]],
         final: bool, pieces: Optional[Dict[int, vo.Piece]] = None) -> List[Seg]:
    """Scenes in order with their lengths. `recordings` maps a recording's
    file to its duration, or None when the file is not there yet. With
    `pieces` (a voice recording and a render), each narrated scene is as long
    as its piece, and every length is a whole number of frames: the picture
    and the sound of the presenter's last scene are then still in step."""
    from .storyboard import narrated, own_audio

    segs: List[Seg] = []
    k = 0
    for sc in sb["scenes"]:
        tr = sc.get("transition") or {"type": "cut"}
        trans = (tr["type"], float(tr.get("seconds", 0.5)) if tr["type"] != "cut" else 0.0)
        rec = sc["visual"].get("recording")
        pending = bool(rec) and recordings.get(rec["file"]) is None
        if pending and final:
            raise ComposeError(f"{sc['id']}: recording {rec['file']} is not there yet; the final video waits for it "
                               "(a review cut shows a placeholder)")
        if narrated(sc) and pieces is not None:
            c = pieces[len(segs)]
            seg = Seg(sc, dur=c.dur, span=(c.start, c.end), audio=c.source, lead=c.lead, face=c.face, fade=c.fade)
        elif narrated(sc):
            a, z = bounds.starts[k], bounds.ends[k]
            k += 1
            seg = Seg(sc, dur=round(z - a, 3), span=(a, z), audio="avatar")
        elif own_audio(sc):
            if pending:
                seg = Seg(sc, dur=PLACEHOLDER_SECONDS, audio="silent")
            else:
                full = recordings[rec["file"]] or 0.0
                s0 = float(rec.get("start", 0.0))
                s1 = min(float(rec.get("end", full) or full), full)
                if s1 - s0 < 0.5:
                    raise ComposeError(f"{sc['id']}: recording {rec['file']} is under half a second after trimming")
                seg = Seg(sc, dur=round(s1 - s0, 3), audio="own")
        else:
            seg = Seg(sc, dur=float(sc.get("hold_seconds", 3.0)), audio="silent")
        if rec and not pending:
            seg.clip_start = float(rec.get("start", 0.0))
            seg.clip_end = rec.get("end")
        seg.placeholder = pending
        seg.trans = trans if segs else ("cut", 0.0)
        if pieces is not None:
            seg.exact, seg.dur = True, max(1, round(seg.dur * FPS)) / FPS
        segs.append(seg)
    t = 0.0
    for i, s in enumerate(segs):
        s.final_start = round(t, 3)
        t += s.dur
        if i + 1 < len(segs):
            nxt = segs[i + 1].trans
            if nxt[0] != "cut":
                d = min(nxt[1], s.dur * 0.5, segs[i + 1].dur * 0.5)
                d = max(1, round(d * FPS)) / FPS if s.exact else round(d, 3)
                segs[i + 1].trans = (nxt[0], d)
                s.pad = d
    return segs


# ---------------------------------------------------------------- per-scene video

def _avatar_chain(seg: Seg, avatar_dur: float) -> Tuple[List[str], str]:
    """Input args and the trimmed avatar stream for this scene."""
    a0 = seg.span[0] if seg.span else seg.final_start
    need = seg.dur + seg.pad
    if seg.exact:                                      # only pictures with a closed mouth around the words, held if too few
        first, last = seg.face or (0.0, avatar_dur - 0.05)
        a0 -= seg.lead
        held = max(0, math.ceil((first - a0) * FPS - 1e-6))
        p0 = max(0.0, min(a0 + held / FPS, last))
        p1 = max(min(a0 + need, last), p0 + 1 / FPS)
        hold = (f",tpad=start_mode=clone:start={held}:stop_mode=clone:"
                f"stop_duration={max(0.0, a0 + need - p1) + 0.1:.3f}")
        # start_time keeps the first picture's own time: the render has 25 a second, so it may come 40 ms after p0
        return ["-ss", f"{p0:.4f}", "-t", f"{p1 - p0:.4f}"], f"fps={FPS}:start_time=0{hold}"
    extra = max(0.0, a0 + need - avatar_dur + 0.05)
    args = ["-ss", f"{a0:.3f}", "-t", f"{need:.3f}"]
    filt = f"setpts=PTS-STARTPTS,fps={FPS}" + (f",tpad=stop_mode=clone:stop_duration={extra:.3f}" if extra > 0 else "")
    return args, filt


def render_segment(seg: Seg, avatar: Path, avatar_dur: float, size: Tuple[int, int],
                   brand: Dict[str, Any], tmp: Path, idx: int) -> Path:
    from .storyboard import on_screen

    W, H = size
    need = seg.dur + seg.pad
    out = tmp / f"seg{idx:02d}.mp4"
    lay = seg.layout
    inputs: List[str] = []
    chains: List[str] = []
    bg = _hex(brand["background"])
    # plate: still image or recording, scaled onto the canvas
    if seg.clip is not None and not seg.placeholder:
        rec = seg.scene["visual"]["recording"]
        loop = rec.get("fit") == "loop" and seg.audio != "own"
        inputs += (["-stream_loop", "-1"] if loop else []) + ["-ss", f"{seg.clip_start:.3f}", "-i", str(seg.clip)]
        clip_len = None if seg.clip_end is None else float(seg.clip_end) - seg.clip_start
        trim = f"trim=duration={clip_len:.3f}," if clip_len and not loop else ""
        chains.append(f"[0:v]{trim}setpts=PTS-STARTPTS,fps={FPS},scale={W}:{H}:force_original_aspect_ratio=decrease,"
                      f"pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color={bg},setsar=1,"
                      f"tpad=stop_mode=clone:stop_duration={need:.3f},trim=duration={need:.3f}[plate]")
    elif seg.plate is not None:
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{need:.3f}", "-i", str(seg.plate)]
        chains.append(f"[0:v]scale={W}:{H},setsar=1,fps={FPS}[plate]")
    else:  # layout 1: no plate
        chains.append(f"color=c={bg}:s={W}x{H}:r={FPS}:d={need:.3f}[plate]")
    plate_in = 1 if inputs else 0
    # the avatar appears full-frame (1), beside the plate (2), in a corner (4),
    # or in a corner over a recording it narrates (7, when placed)
    if on_screen(seg.scene):
        a_args, a_filt = _avatar_chain(seg, avatar_dur)
        inputs += a_args + ["-i", str(avatar)]
        ai = plate_in
        x, y, pw, ph = avatar_box(seg.scene, size)
        if lay == 1:
            chains.append(f"[{ai}:v]{a_filt},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1[av]")
            chains.append("[plate][av]overlay=0:0:shortest=0[v]")
        elif lay == 2:
            chains.append(f"[{ai}:v]{a_filt},scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},setsar=1[av]")
            chains.append(f"[plate][av]overlay={x}:{y}[v]")
        else:  # picture-in-picture, rounded corners
            mask = mask_png(pw, ph, int(pw * 0.08), tmp / f"mask{idx:02d}.png")
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t", f"{need:.3f}", "-i", str(mask)]
            mi = ai + 1
            chains.append(f"[{ai}:v]{a_filt},scale={pw}:{ph}:force_original_aspect_ratio=increase,crop={pw}:{ph},"
                          f"setsar=1,format=yuva420p[avc]")
            chains.append(f"[{mi}:v]scale={pw}:{ph},format=gray[m]")
            chains.append("[avc][m]alphamerge[av]")
            chains.append(f"[plate][av]overlay={x}:{y}:format=auto[v]")
    else:
        chains.append("[plate]null[v]")
    last = need - 0.25 / FPS if seg.exact else need     # a number that is rounded up must not let one more frame in
    chains.append(f"[v]trim=duration={last:.3f},setpts=PTS-STARTPTS,fps={FPS},format=yuv420p,settb=AVTB[out]")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(chains),
           "-map", "[out]", "-an", "-t", f"{need:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "16", "-pix_fmt", "yuv420p", str(out)]
    _run(cmd)
    return out


# ---------------------------------------------------------------- join, audio, finish

def join_video(segs: Sequence[Seg], files: Sequence[Path], out: Path) -> Path:
    inputs: List[str] = []
    chains: List[str] = []
    for i, f in enumerate(files):
        inputs += ["-i", str(f)]
        chains.append(f"[{i}:v]fps={FPS},format=yuv420p,settb=AVTB[s{i}]")
    acc, acc_len = "s0", segs[0].dur + segs[0].pad
    for k in range(1, len(segs)):
        kind, d = segs[k].trans
        nxt = f"j{k}"
        if kind != "cut" and d > 0:
            off = acc_len - d - (0.002 if segs[k].exact else 0.0)      # just before the frame, never just behind it
            chains.append(f"[{acc}][s{k}]xfade=transition={kind}:duration={d:.3f}:offset={off:.3f},"
                          f"settb=AVTB[{nxt}]")
            acc_len = acc_len - d + segs[k].dur + segs[k].pad
        else:
            chains.append(f"[{acc}][s{k}]concat=n=2:v=1:a=0,settb=AVTB[{nxt}]")
            acc_len += segs[k].dur + segs[k].pad
        acc = nxt
    total = sum(s.dur for s in segs) - (0.25 / FPS if segs[0].exact else 0.0)
    chains.append(f"[{acc}]trim=duration={total:.3f},setpts=PTS-STARTPTS[vout]")
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(chains),
          "-map", "[vout]", "-an", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
          "-pix_fmt", "yuv420p", str(out)])
    return out


def build_audio(segs: Sequence[Seg], avatar: Path, out: Path, voice: Optional[Path] = None) -> Path:
    """The whole sound. `voice`: the voice recording, when it speaks some
    scenes. The sound of an exact scene is counted in samples, with new time
    stamps after every step: adelay leaves a gap in them, and a filter that
    cuts by time would then lose that much of the sound, so the voice of all
    later scenes would run ahead of the pictures."""
    inputs = ["-i", str(avatar)]
    n_inputs = 1
    if voice is not None:
        inputs += ["-i", str(voice)]
        n_inputs = 2
    chains: List[str] = []
    labels: List[str] = []
    fmt = f"aformat=sample_rates={RATE}:channel_layouts=stereo"
    for i, s in enumerate(segs):
        lab = f"a{i}"
        whole = f"apad=whole_dur={s.dur:.3f},atrim=duration={s.dur:.3f}"
        if s.exact:
            n = round(s.dur * RATE)
            whole = f"asetpts=N/SR/TB,apad=whole_len={n},asetpts=N/SR/TB,atrim=end_sample={n}"
        if s.exact and s.audio in ("avatar", "voice"):
            a, z = s.span
            ends = [f"afade=t={way}:st={at:.3f}:d={vo.FADE}" for way, at, cut in
                    (("in", 0.0, s.fade[0]), ("out", z - a - vo.FADE, s.fade[1])) if cut]
            chains.append(f"[{1 if s.audio == 'voice' else 0}:a]" + ",".join(
                [f"atrim=start={a:.4f}:end={z:.4f}", "asetpts=PTS-STARTPTS", *ends, fmt,
                 *([f"adelay={round(s.lead * RATE)}S:all=1"] if s.lead >= 0.001 else []), whole]) + f"[{lab}]")
        elif s.audio == "avatar":
            a, z = s.span
            chains.append(f"[0:a]atrim=start={a:.3f}:end={z:.3f},asetpts=PTS-STARTPTS,{fmt},{whole}[{lab}]")
        elif s.audio == "own" and probe(s.clip)["audio"]:
            inputs += ["-ss", f"{s.clip_start:.3f}", "-t", f"{s.dur:.3f}", "-i", str(s.clip)]
            chains.append(f"[{n_inputs}:a]asetpts=PTS-STARTPTS,loudnorm=I=-16:TP=-1.5:LRA=11,{fmt},{whole}[{lab}]")
            n_inputs += 1
        else:  # silent card, pending recording, or a recording without sound
            chains.append(f"anullsrc=r={RATE}:cl=stereo," + (f"atrim=end_sample={n}" if s.exact else
                          f"atrim=duration={s.dur:.3f}") + f",{fmt}[{lab}]")
        labels.append(f"[{lab}]")
    chains.append("".join(labels) + f"concat=n={len(labels)}:v=0:a=1[aout]")
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(chains),
          "-map", "[aout]", "-c:a", "pcm_s16le", str(out)])
    if segs and all(s.exact for s in segs):
        with wave.open(str(out), "rb") as w:
            off = w.getnframes() - sum(round(s.dur * RATE) for s in segs)
        if off:
            raise ComposeError(f"the sound came out {abs(off) / RATE * 1000:.1f} ms {'longer' if off > 0 else 'shorter'} "
                               "than the pictures, so the voice would not fit them; nothing was made")
    return out


def caption_style(size: Tuple[int, int]) -> str:
    bc = _video_skill_module("burn_captions")
    return bc.box_style(bc.preset_for(size))


def place_captions(srt: Path, segs: Sequence[Seg], size: Tuple[int, int], out: Path) -> Path:
    """Write `srt` as an ASS file with each caption centred in its scene's
    caption area (an SRT file cannot say where a caption goes)."""
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(srt.resolve()), str(out.resolve())])
    lines = out.read_text(encoding="utf-8").splitlines()
    grid = 384 / size[0]                                # ffmpeg lays captions out on a grid 384 wide
    for i, line in enumerate(lines):
        if not line.startswith("Dialogue:"):
            continue
        part = line.split(",", 9)                       # 1 is the start, 5 and 6 the left and right margins
        h, m, s = part[1].split(":")
        t = int(h) * 3600 + int(m) * 60 + float(s) + 0.02                   # ASS times are rounded to 0.01 s
        x, w = caption_area([g for g in segs if g.final_start <= t][-1].scene, size)
        if w < size[0]:
            part[5:7] = [str(round(x * grid) + 10), str(round((size[0] - x - w) * grid) + 10)]
            lines[i] = ",".join(part)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def finish(video: Path, audio: Path, out: Path, total: float, size: Tuple[int, int], tmp: Path,
           captions: Optional[Path], stamp: str, logos: Sequence[Dict[str, Any]] = ()) -> Path:
    """Burn in `captions` (a file in `tmp`), the `stamp` (words that mark a
    review cut or test material) and the logo, and add the sound."""
    vf: List[str] = []
    if captions is not None:
        vf.append(f"subtitles={captions.name}:force_style='{caption_style(size)}'")
    if stamp:
        from .pdf_render import ttf_path

        font = ttf_path("Arial", True) or ttf_path("DejaVu Sans", True)
        (tmp / "wm.txt").write_text(stamp, encoding="utf-8")
        if font:
            shutil.copyfile(font, tmp / "wm.ttf")
            fs = max(14, int(min(size) * 0.022))      # in the strip above every heading, so it covers no text
            vf.append(f"drawtext=fontfile=wm.ttf:textfile=wm.txt:x={fs}:y={fs // 2}:fontsize={fs}:fontcolor=white:"
                      f"box=1:boxcolor=0xB42318@0.85:boxborderw={fs // 3}")
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(f".{out.stem}.partial.mp4")
    if logos:
        chain = [f"[0:v]{','.join(vf) or 'null'}[v0]", *watermark.overlay_chain(logos, "v0", 2, "v")]
        picture = [*(x for m in logos for x in ("-i", str(m["file"].resolve()))), "-filter_complex", ";".join(chain),
                   "-map", "[v]"]
    else:
        picture = [*(["-vf", ",".join(vf)] if vf else []), "-map", "0:v"]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(video.resolve()), "-i", str(audio.resolve()),
           *picture, "-map", "1:a", "-t", f"{total:.3f}",
           "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(part.resolve())]
    _run(cmd, cwd=tmp)
    part.replace(out)
    return out


def final_cues(cues: Sequence[timing.Cue], segs: Sequence[Seg], brand: Dict[str, Any]) -> List[timing.Cue]:
    """The narration's captions on the final timeline. The brand is shown as it
    is written, although the voice says it, and the script spells it, as spoken.
    Scene timing uses the spoken words, so the name changes only here."""
    spans = [(s.span[0], s.span[1], s.final_start) for s in segs if s.span]
    return _dressed(timing.remap(cues, spans), brand)


def _dressed(moved: Sequence[timing.Cue], brand: Dict[str, Any]) -> List[timing.Cue]:
    bc = _video_skill_module("burn_captions")
    named = bc.written_name([(int(c.start * 1000), int(c.end * 1000), c.text) for c in moved],
                            brand.get("name_spoken"), brand.get("name_written"))
    merged = bc.merge_tails(named, 3, 70)
    return [timing.Cue(a / 1000.0, b / 1000.0, t) for a, b, t in merged]


def frames_sheet(out: Path, segs: Sequence[Seg], dest: Path) -> Path:
    from . import preview

    dest.mkdir(parents=True, exist_ok=True)
    pngs = []
    for i, s in enumerate(segs):
        t = s.final_start + max(0.1, s.dur * 0.5)
        p = dest / f"{i + 1:02d}-{s.scene['id']}-L{s.layout}.png"
        _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{t:.3f}", "-i", str(out),
              "-frames:v", "1", "-vf", "scale=640:-2", str(p)])
        pngs.append(p)
    return preview.contact_sheet(pngs, dest / "sheet.png", cols=4 if len(pngs) > 4 else max(1, len(pngs)))


def qa(out: Path, segs: Sequence[Seg], size: Tuple[int, int], cues: Sequence[timing.Cue],
       stand_in: bool) -> Tuple[List[str], Dict[str, Any]]:
    total = sum(s.dur for s in segs)
    p = probe(out)
    problems: List[str] = []
    if abs(p["duration"] - total) > 0.25:
        problems.append(f"length {p['duration']:.2f} s, planned {total:.2f} s")
    if (p["width"], p["height"]) != tuple(size):
        problems.append(f"frame {p['width']}x{p['height']}, expected {size[0]}x{size[1]}")
    if p["fps"] and abs(p["fps"] - FPS) > 0.1:
        problems.append(f"{p['fps']} fps, expected {FPS}")
    if not p["audio"]:
        problems.append("no audio stream")
    elif abs(p["audio_duration"] - p["duration"]) > 0.25:
        problems.append(f"audio runs {p['audio_duration']:.2f} s against video {p['duration']:.2f} s")
    if any(s.span for s in segs) and not cues:
        problems.append("narrated scenes but no captions")
    if cues and cues[-1].end > total + 0.1:
        problems.append("a caption runs past the end")
    if any(s.audio == "voice" or (s.audio == "avatar" and not stand_in) for s in segs):
        vol = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out), "-af", "volumedetect",
                              "-f", "null", "-"], capture_output=True, text=True).stderr
        mv = re.search(r"mean_volume: (-?[\d.]+) dB", vol)
        if mv and float(mv.group(1)) < -55:
            problems.append(f"the narration is nearly silent (mean {mv.group(1)} dB)")
    return problems, p


# ---------------------------------------------------------------- stand-in avatar

def stand_in_avatar(size: Tuple[int, int], seconds: float, brand: Dict[str, Any], out: Path) -> Path:
    """A clearly fake presenter for review cuts: a labelled panel and silence."""
    from PIL import Image, ImageDraw

    W, H = size
    im = Image.new("RGB", size, brand["primary"])
    d = ImageDraw.Draw(im)
    r = int(min(W, H) * 0.16)
    d.ellipse([W // 2 - r, int(H * 0.3) - r, W // 2 + r, int(H * 0.3) + r], fill=brand["accent"])
    d.rounded_rectangle([W // 2 - int(r * 1.6), int(H * 0.3) + int(r * 1.2), W // 2 + int(r * 1.6), H],
                        radius=r // 2, fill=brand["accent"])
    f = _font(max(14, int(min(W, H) * 0.045)), True, "Arial")
    label = "AVATAR STAND-IN"
    tw = d.textlength(label, font=f)
    d.text(((W - tw) / 2, int(H * 0.06)), label, font=f, fill="#ffffff")
    png = out.with_suffix(".png")
    im.save(png)
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-t",
          f"{seconds:.3f}", "-i", str(png), "-f", "lavfi", "-t", f"{seconds:.3f}", "-i",
          "anullsrc=r=48000:cl=stereo", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-shortest", str(out)])
    return out


# ---------------------------------------------------------------- a voice recording and a render

def _two_recordings(sb: Dict[str, Any], brand: Dict[str, Any], avatar: Optional[Path], cues: Sequence[timing.Cue],
                    voice: Tuple[Path, List[List[vo.Word]]], stand_in: bool, size: Tuple[int, int], tmp: Path):
    """(each narrated scene's piece, [(scene, caption)], the presenter's
    picture, the sounds at one loudness, the scenes' bounds). With a
    stand-in the voice speaks the presenter's scenes too."""
    from .storyboard import narrated

    file, said = voice
    order = [i for i, sc in enumerate(sb["scenes"]) if narrated(sc)]
    if len(said) != len(order):
        raise ComposeError(f"the voice recording has {len(said)} scenes, the storyboard {len(order)}")
    spoken = vo.Sound(file)
    pieces = vo.from_voice(sb, said, spoken, seen=stand_in)
    english = sb["language"].split("-")[0] == "en"
    tagged = [(i, c) for k, i in enumerate(order) if i in pieces for c in vo.lines(said[k], english)]
    sounds = {"voice": vo.prepared(spoken, tmp / "voice.wav")}
    unmatched = 0
    if stand_in:
        avatar = stand_in_avatar(size, spoken.seconds + 3, brand, tmp / "stand-in.mp4")
        sounds["avatar"] = avatar
    else:
        clip = vo.Sound(avatar)
        mine, seen, found = vo.from_render(sb, clip, cues)
        pieces.update(mine)
        tagged += seen
        unmatched = found.unmatched_words
        sounds["avatar"] = vo.prepared(clip, tmp / "render.wav")
    return pieces, tagged, avatar, sounds, timing.Bounds([], [], [pieces[i].snapped for i in order], False, unmatched)


# ---------------------------------------------------------------- entry point

def compose(*, sb: Dict[str, Any], lesson: Dict[str, Any], cfg: Dict[str, Any], avatar: Optional[Path],
            srt: Optional[Path], out: Path, visuals: Dict[str, Path], recordings: Dict[str, Optional[float]],
            stand_in: bool, final: bool, frames_dir: Path, work: Optional[Path] = None,
            caption_override: Optional[List[timing.Cue]] = None,
            drawn: Optional[Dict[str, Dict[str, Any]]] = None,
            voice: Optional[Tuple[Path, List[List[vo.Word]]]] = None) -> Dict[str, Any]:
    """Compose the storyboard into `out`. `visuals` maps a scene id to its
    image (a slide or diagram drawn for its place in the frame by pages.py,
    which reports on its text in `drawn`); `recordings` maps a recording file to its
    absolute path's duration (None when pending) and is resolved by the
    caller. `caption_override`: translated cues on the final timeline (made
    from this cut's own captions) to show instead of the narration's.
    `voice`: the voice recording and its word times by scene, for a presenter
    seen only at the ends. Returns the plan, QA problems, probe, captions and
    sheet."""
    from .storyboard import narrated, presenter

    why = ffmpeg_ready()
    if why:
        raise ComposeError(why)
    if final and stand_in:
        raise ComposeError("a stand-in avatar is for review cuts only")
    brand = cfg["brand"]
    res = "720p" if cfg["video"].get("resolution", "720p") not in ("720p", "1080p") else cfg["video"]["resolution"]
    size = CANVAS[sb["aspect"]][res]
    ends = presenter(sb) == "ends"
    if ends and voice is None and not stand_in:
        raise ComposeError("a presenter seen only at the beginning and the end needs the voice recording for the middle")
    texts = [sc["narration"] for sc in sb["scenes"] if narrated(sc)]
    pieces: Optional[Dict[int, vo.Piece]] = None
    tagged: List[Tuple[int, timing.Cue]] = []
    sounds: Dict[str, Path] = {}
    tmp_ctx = tempfile.TemporaryDirectory(prefix="gv-compose-") if work is None else None
    tmp = Path(tmp_ctx.name) if tmp_ctx else work
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        if ends and voice is not None and stand_in:
            cues = []
        elif stand_in:
            b = timing.estimate_bounds(texts, cfg["video"]["speaking_wpm"])
            cues = timing.estimated_cues(texts, b)
            avatar = stand_in_avatar(size, b.ends[-1] if b.ends else 1.0, brand, tmp / "stand-in.mp4")
        else:
            if avatar is None or not avatar.is_file():
                raise ComposeError("no avatar render to compose from")
            ad = probe(avatar)["duration"]
            cues = timing.parse_srt(srt.read_text(encoding="utf-8-sig")) if srt and srt.is_file() else []
            if not cues:
                raise ComposeError("the render's captions (SRT) are needed to find the scene boundaries")
            if not ends:
                b = timing.scene_bounds(texts, cues, ad)
        if ends and voice is not None:
            pieces, tagged, avatar, sounds, b = _two_recordings(sb, brand, avatar, cues, voice, stand_in, size, tmp)
        avatar_dur = probe(avatar)["duration"]
        segs = plan(sb, b, recordings, final, pieces)
        burn = (sb.get("captions") or {}).get("burn", True) or caption_override is not None
        hidden: List[str] = []
        small: List[str] = []
        for i, s in enumerate(segs):
            vis = s.scene["visual"]
            region = free_region(s.scene, size)
            clear = caption_space(region, size, burn and s.span is not None)
            top = (watermark.room(cfg, s.scene, region, size) or ("", 0, 0))[2]
            note: Dict[str, Any] = {}
            if s.placeholder:
                rec = vis["recording"]
                s.plate = tmp / f"plate{i:02d}.png"
                card_png({"eyebrow": "Recording pending", "title": rec["description"],
                          "lines": [f"Place {rec['file']} in the workspace."]},
                         {**brand, "background": "#fff4e5"}, size, s.plate, region, clear, top)
                s.notes.append("placeholder for a pending recording")
            elif vis["kind"] == "card":
                s.plate = tmp / f"plate{i:02d}.png"
                note = card_png(vis["card"], brand, size, s.plate, region, clear, top)
            elif vis["kind"] in ("slide", "diagram"):
                src = visuals.get(s.scene["id"])
                if src is None:
                    raise ComposeError(f"{s.scene['id']}: no image for its {vis['kind']}")
                s.plate = fit_png(src, size, region, brand["background"], tmp / f"plate{i:02d}.png")
                note = (drawn or {}).get(s.scene["id"], {})
            elif vis["kind"] == "recording":
                s.clip = visuals.get(s.scene["id"])
            bad, warn = text_notes(s.scene, note.get("problems", []), note.get("smallest", 0), min(size))
            hidden += bad
            small += warn
        files = [render_segment(s, avatar, avatar_dur, size, brand, tmp, i) for i, s in enumerate(segs)]
        video = join_video(segs, files, tmp / "video-only.mp4")
        audio = build_audio(segs, sounds.get("avatar", avatar), tmp / "audio.wav", sounds.get("voice"))
        fcues = _dressed(vo.place(tagged, segs), brand) if pieces is not None else final_cues(cues, segs, brand)
        if caption_override is not None:
            same = len(caption_override) == len(fcues) and all(
                abs(a.start - b.start) < 0.002 and abs(a.end - b.end) < 0.002 for a, b in zip(caption_override, fcues))
            if not same:
                raise ComposeError("the translated captions were made from a different cut of this video; "
                                   "translate the current captions again")
            fcues = list(caption_override)
        srt_out = out.with_suffix(".srt")
        jsonio.write_text(srt_out, timing.srt_text(fcues))   # atomic: never a half-written sidecar
        marks = ["SYNTHETIC TEST MATERIAL"] if sb.get("synthetic") else []
        if stand_in:
            marks.append("REVIEW CUT - stand-in avatar, " + ("estimated timing" if b.estimated else "your real voice"))
        elif not final:
            marks.append("REVIEW CUT")
        if any(s.placeholder for s in segs):
            marks.append("recording pending")
        total = round(sum(s.dur for s in segs), 3)
        placed = place_captions(srt_out, segs, size, tmp / "captions.ass") if burn and fcues else None
        logos = watermark.overlays(cfg, [(s.scene, s.final_start, s.final_start + s.dur) for s in segs], size, tmp)
        finish(video, audio, out, total, size, tmp, placed, " - ".join(marks), logos)
        problems, info = qa(out, segs, size, fcues, stand_in)
        problems = hidden + problems
        if pieces is not None and info["audio"]:
            film, used = vo.Sound(out), {s.audio for s in segs}
            problems += vo.heard(film, segs)
            problems += vo.misplaced(film, segs, {k: vo.Sound(f) for k, f in sounds.items() if k in used})
        sheet = frames_sheet(out, segs, frames_dir)
        snapped = iter(b.snapped)
        scenes = [{"id": s.scene["id"], "layout": s.layout, "start": s.final_start, "seconds": s.dur,
                   "audio": s.audio, "transition": s.trans[0], "placeholder": s.placeholder,
                   "snapped": next(snapped) if s.span else None} for s in segs]
        if not b.estimated and any(x["snapped"] is False for x in scenes):
            problems_soft = [timing.mid_caption(s.scene["id"], s.final_start, s.span[0], cues)
                             for s, x in zip(segs, scenes) if x["snapped"] is False]
        else:
            problems_soft = []
        return {"path": out, "srt": srt_out, "sheet": sheet, "problems": problems, "probe": info,
                "warnings": small + problems_soft, "total": total, "estimated": b.estimated,
                "unmatched_words": b.unmatched_words, "scenes": scenes}
    finally:
        if tmp_ctx:
            tmp_ctx.cleanup()
