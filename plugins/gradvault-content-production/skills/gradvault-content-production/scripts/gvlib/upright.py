"""Upright clips (1080 x 1920) cut out of a finished wide video, for Reels,
TikTok, Shorts, X, Threads and a WhatsApp channel.

A wide video made narrower is a strip nobody can read on a phone. So each
clip is put together again from the same material:

  the first words   large at the top, from the first picture to the last
  big               the presenter alone, large: the first sentence, and every
                    scene where the wide video shows nobody else
  a card            what the wide video shows at that moment: its card drawn
                    again with larger letters, or the part of its picture that
                    matters. The presenter goes on speaking in a small window
  the captions      beside the window, or on the presenter when they are large

The sound is the wide video's own, made as loud as phones expect. Nothing
else is added: no music, no other page's mark. The upper 220 and the lower
360 pixels hold nothing that matters, because the apps lay their own buttons
and the caption over them. The wide video is only read.
"""
from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

from . import timing, visual
from .compose import FPS, ComposeError, _run, probe

W, H = 1080, 1920
K = visual.K
SIDE, WIDE = 40, 1000               # the cards: from the left, and how wide
FLOOR = 1556                        # below it the apps write the caption
RAIL = 964                          # right of it, in the lower half, are the apps' buttons
CARD_MOST, CARD_ALONE = 690, 800    # how high a card may be, with the presenter's window below it and without one
TAIL = 0.3                          # seconds after the last word, so the mouth closes
LOUD, PEAK = -14.0, -1.5            # LUFS and dB: about what phones play at
MOST_BYTES = 15_500_000             # WhatsApp may shrink or refuse more than 16 MB
RATE = 3_600                        # kbit a second at the most
FEW = ["-threads", "3"]             # ffmpeg takes every core it finds, and then wastes half of them waiting for each other
BT709 = ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
Box = Tuple[float, float, float, float]     # x0, y0, x1, y1


class UprightError(ValueError):
    pass


@dataclass
class Shot:
    """What is seen from `start` to `end` (seconds of the wide video)."""
    start: float
    end: float
    big: bool = False                       # the presenter alone
    view: Optional[Box] = None              # the part of the wide picture to show
    card: Optional[Dict[str, Any]] = None   # drawn again: eyebrow, title, lines
    hold: float = 0.0                       # the scene before still fades out for so long: begin with the picture after it
    stay: Optional[float] = None            # the next scene comes in at this second: keep the picture before it to the end
    label: str = ""                         # a small label on the view, such as "Example data"


@dataclass
class Presenter:
    """The presenter's own clip, without captions, logo or slides, and where
    it belongs: second t of the wide video is second t + shift of the clip."""
    clip: Path
    start: float = 0.0
    end: float = math.inf
    shift: float = 0.0


@dataclass
class Clip:
    video: Path                             # the finished wide video
    start: float
    end: float                              # of the last word
    words: List[str]                        # the first words, as in a pack's picture: *stars* mark the strongest
    shots: List[Shot]
    cues: List[timing.Cue]
    presenters: List[Presenter] = field(default_factory=list)
    style: str = "dark"

    def who(self, s: Shot) -> Optional[Presenter]:
        """The presenter's clip when it covers the whole shot."""
        return next((p for p in self.presenters if p.start - 0.05 <= s.start and s.end <= p.end + 0.05), None)


# ---------------------------------------------------------------- the pictures that don't move

def _even(x: float) -> int:
    return max(2, 2 * round(x / 2))


def wrap(f, text: str, room: float) -> List[str]:
    """Lines no wider than `room`, no single short word on the last one when
    the line before can spare one, and "School B" never on two of them."""
    words: List[str] = []
    for w in text.split():
        if words and visual.one_name(words[-1], w) and f.getlength(f"{words[-1]} {w}") <= room:
            words[-1] += " " + w
        else:
            words.append(w)
    out: List[List[str]] = [[]]
    for w in words:
        if out[-1] and f.getlength(" ".join([*out[-1], w])) > room:
            out.append([])
        out[-1].append(w)
    if len(out) > 1 and len(" ".join(out[-1]).split()) == 1 and len(" ".join(out[-2][:-1]).split()) > 1:
        moved = [out[-2][-1], *out[-1]]
        if f.getlength(" ".join(moved)) <= room:
            out[-2:] = [out[-2][:-1], moved]
    return [" ".join(x) for x in out if x]


def ground(clip: Clip, cfg: Dict[str, Any], look: Dict[str, Any]) -> Tuple[Image.Image, float]:
    """The background with the logo, the web address and the first words;
    and where the free space below them begins."""
    im = visual._canvas((W * K, H * K), *look["slope"])
    visual.header(im, cfg, SIDE, 172, visual.mix(look["plain"], look["ground"], .22))
    words, _ = visual._words(clip.words, WIDE - 10, 186, look, 260)
    visual._over(im, words, (SIDE + 6) * K, 232 * K)
    return im, 232 + words.height / K + 18


def card_art(card: Dict[str, Any], cfg: Dict[str, Any], high: float) -> Image.Image:
    """The wide video's card with letters for a phone: at most `high`."""
    b, ink = cfg["brand"], cfg["brand"]["text"]
    pad, room = 52, WIDE - 2 * 52
    for k in (1.0, .94, .88, .82, .76, .7, .64):
        e, t, l = visual.font("bold", 30 * k * K, card.get("eyebrow") or "A"), visual.font("bold", 66 * k * K, card["title"]), \
            visual.font("text", 46 * k * K, "".join(card.get("lines", [])) or "A")
        titles = wrap(t, card["title"], room * K)
        lines = [wrap(l, x, (room - 40) * K) for x in card.get("lines", [])]
        tall = pad * 2 + (46 * k if card.get("eyebrow") else 0) + 78 * k * len(titles) + 46 + sum(58 * k * len(x) + 16 * k for x in lines)
        if tall <= high:
            break
    else:
        raise UprightError(f"the card \"{card['title']}\" has too many words for an upright clip; choose another part, or show a view of it")
    im = visual._card(WIDE * K, max(tall, min(high, 440)) * K, 26, b["background"])
    d, x, y = ImageDraw.Draw(im), pad * K, (max(0, (im.height / K - tall) / 2) + pad) * K
    if card.get("eyebrow"):
        d.text((x, y), card["eyebrow"].upper(), font=e, fill=b["primary"])
        y += 46 * k * K
    for s in titles:
        d.text((x, y), s, font=t, fill=b["primary"])
        y += 78 * k * K
    y += 12 * K
    d.rounded_rectangle([x, y, x + 190 * K, y + 7 * K], 3 * K, fill=cfg["visibility"]["highlight"])
    y += 34 * K
    for x2 in lines:
        d.ellipse([x + 4 * K, y + 21 * k * K, x + 18 * K, y + 21 * k * K + 14 * K], fill=b["primary"])
        for s in x2:
            d.text((x + 40 * K, y), s, font=l, fill=ink)
            y += 58 * k * K
        y += 16 * k * K
    return im


# ---------------------------------------------------------------- where things go

def _faces(clip: Clip, tmp: Path) -> Dict[Path, Dict[str, float]]:
    """Where the presenter's face usually is in each of their clips."""
    stills: Dict[Path, List[Path]] = {}
    for i, s in enumerate(clip.shots):
        p = clip.who(s)
        if p:
            for j, share in enumerate((.25, .75)):
                at = s.start + (s.end - s.start) * share + p.shift
                stills.setdefault(p.clip, []).append(visual.still(p.clip, at, tmp / f"face-{i}-{j}.png"))
    found = visual.faces([f for fs in stills.values() for f in fs])
    out = {}
    for c, fs in stills.items():
        rows = [found[str(f)] for f in fs if str(f) in found]
        out[c] = {k: statistics.median(r[k] for r in rows) for k in "xywh"} if rows else {}
    return out


def _around(face: Dict[str, float], size: Tuple[int, int], w: float, h: float, big: bool) -> Tuple[int, int, int, int]:
    """The part of the presenter's picture for a window of w x h: (x, y, w, h)."""
    iw, ih = size
    f = face or {"x": iw * .4, "y": ih * .22, "w": iw * .2, "h": iw * .2}
    if big:                                         # a face about as wide as a third of the window, never blown up until it is soft
        s = max(min(.37 * w / f["w"], 1.45), w / iw, h / ih)
        cw, ch = w / s, h / s
        y = f["y"] + f["h"] / 2 - .41 * ch
    else:                                           # from the top of a tall hat to below the chin
        ch = min(1.86 * f["h"], ih)
        cw = ch * w / h
        if cw > iw:
            cw, ch = iw, iw * h / w
        y = f["y"] - .64 * f["h"]
    x = f["x"] + f["w"] / 2 - cw / 2
    return round(min(max(0, x), iw - cw)), round(min(max(0, y), ih - ch)), _even(cw), _even(ch)


@dataclass
class _Place:
    """Where one shot puts its parts."""
    big: bool
    card: Optional[Tuple[float, float, float, float]] = None        # x, y, w, h
    window: Optional[Tuple[float, float, float, float]] = None
    art: Optional[Image.Image] = None
    text: Tuple[float, float, float, float] = (0, 0, 0, 0)          # where captions go


def places(clip: Clip, cfg: Dict[str, Any], top: float) -> List[_Place]:
    """Every shot's layout. All cards of a clip share one space, so nothing
    jumps from shot to shot."""
    shows = [s for s in clip.shots if not s.big]
    seen = [clip.who(s) is not None for s in shows]
    most = CARD_MOST if any(seen) else CARD_ALONE
    fit = {}
    for i, s in enumerate(clip.shots):
        if s.view:
            w, h = s.view[2] - s.view[0], s.view[3] - s.view[1]
            r = min(WIDE / w, most / h)
            fit[i] = (_even(w * r), _even(h * r))
    room = max([h for _, h in fit.values()], default=0)
    arts = {i: card_art(s.card, cfg, max(room, 560)) for i, s in enumerate(clip.shots) if s.card}
    room = max([room, *(a.height / K for a in arts.values())]) if shows else 0
    spare = max(0.0, FLOOR - top - room - 26 - 430)         # a low card leaves space: some of it goes above, some below the card
    first, below = top + .3 * spare, top + room + 26 + .6 * spare
    out = []
    for i, s in enumerate(clip.shots):
        if s.big:
            out.append(_Place(True, window=(SIDE, top, WIDE, _even(FLOOR - top)), text=(70, FLOOR - 40, 940, 0)))
            continue
        w, h = fit.get(i) or (arts[i].width / K, arts[i].height / K)
        card = (SIDE + (WIDE - w) / 2, first + (room - h) / 2, w, h)
        if clip.who(s):
            wh = _even(min(430, FLOOR - below))
            ww = _even(wh * .84)
            out.append(_Place(False, card, (SIDE, below, ww, wh), arts.get(i), (SIDE + ww + 34, below, RAIL - SIDE - ww - 34, wh)))
        else:
            out.append(_Place(False, card, None, arts.get(i), (SIDE + 10, below, WIDE - 60, FLOOR - below)))
    return out


# ---------------------------------------------------------------- captions

# A line does not end on one of these when it can end elsewhere: they belong to what follows.
LEAN = set("a an the to of for in on at by with and or but if so as that which who your you my our its their his her this these those is are was "
           "were be been do does did don't doesn't didn't not no i i'm it it's we they he she from into than over about per very can can't could "
           "will would should have has had when where because until after before then also just only one two three".split())
LONGEST, GOOD, LEAST = 44, 32, 0.8    # characters in one caption, and what reads best; seconds it stays


def phrases(cues: Sequence[timing.Cue]) -> List[timing.Cue]:
    """The captions cut anew where a speaker would pause. A video's own cues
    are as long as its wide picture allows and may end on "by over". Every
    word keeps the time it has inside its cue."""
    out: List[timing.Cue] = []
    groups: List[List[timing.Cue]] = []
    for i, c in enumerate(cues):                    # one group for each sentence
        if i == 0 or re.search(r"[.?!:…][\"'”’)]*$", cues[i - 1].text.strip()) or c.start - cues[i - 1].end > 1:
            groups.append([])
        groups[-1].append(c)
    for g in groups:
        words: List[Tuple[str, float, float]] = []
        for c in g:
            ws, size = c.text.split(), sum(len(w) + 1 for w in c.text.split())
            t = c.start
            for w in ws:
                step = (c.end - c.start) * (len(w) + 1) / size
                words.append((w, t, t + step))
                t += step
        n = len(words)
        best: List[Tuple[float, int]] = [(0.0, 0)] + [(math.inf, 0)] * n
        for z in range(1, n + 1):
            for a in range(z - 1, -1, -1):
                text = " ".join(w for w, _, _ in words[a:z])
                if len(text) > LONGEST and z - a > 1:
                    break
                secs, last = words[z - 1][2] - words[a][1], words[z - 1][0]
                bad = ((GOOD - len(text)) / GOOD) ** 2 + 1.0
                if z < n:
                    bad += 0.0 if last[-1] in ",;:.?!" else 1.6 if last.lower().strip("\"'“”‘’") in LEAN else 0.5
                    bad += 4.0 if visual.one_name(last, words[z][0]) else 0.0
                if secs < LEAST:
                    bad += 3 * (LEAST - secs)
                if best[a][0] + bad < best[z][0]:
                    best[z] = (best[a][0] + bad, a)
        cut, z = [], n
        while z:
            cut.append((best[z][1], z))
            z = best[z][1]
        out += [timing.Cue(words[a][1], words[z - 1][2], " ".join(w for w, _, _ in words[a:z])) for a, z in reversed(cut)]
    return out


def pieces(clip: Clip, rate: int = FPS) -> List[Tuple[int, int, int, str]]:
    """(first picture, one after the last, shot, words). One stays until the
    next comes, the first is there from the first picture, and one that runs
    over a change of the picture is shown in both places."""
    ends = [round((s.end - clip.start) * rate) for s in clip.shots]
    total, out = ends[-1], []
    rows = [(c.start, c.end, c.text) for c in phrases([c for c in clip.cues if c.end > clip.start + 0.15 and c.start < clip.end - 0.15])]
    for k, (a, z, text) in enumerate(rows):
        after = rows[k + 1][0] if k + 1 < len(rows) else clip.shots[-1].end
        lo = 0 if k == 0 and a - clip.start < 1 else max(0, round((a - clip.start) * rate))
        hi = min(total, round(((after if after - z < 1.2 else z + 0.4) - clip.start) * rate))
        for i, end in enumerate(ends):
            begin = ends[i - 1] if i else 0
            if min(hi, end) - max(lo, begin) >= 3:
                out.append((max(lo, begin), min(hi, end), i, text))
    return out


def caption_art(text: str, p: _Place, look: Dict[str, Any]) -> Image.Image:
    """A whole transparent picture with one caption in its place."""
    x, y, w, h = (v * K for v in p.text)
    boxed = p.big
    im = Image.new("RGBA", (W * K, H * K), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for size in (62, 58, 54, 50, 46, 42):
        f = visual.font("bold", size * K, text)
        lines, step = wrap(f, text, w - (56 * K if boxed else 0)), size * 1.24 * K
        if len(lines) <= 2 if boxed else step * len(lines) <= h:
            break
    wide = max(f.getlength(t) for t in lines)
    if boxed:
        bw, bh = wide + 56 * K, step * len(lines) + 34 * K
        left, top = (W * K - bw) / 2, y - bh
        d.rounded_rectangle([left, top, left + bw, top + bh], 20 * K, fill=(9, 18, 34, 236))
        for i, t in enumerate(lines):
            d.text((W * K / 2, top + 17 * K + step * (i + .5)), t, font=f, fill="#ffffff", anchor="mm")
    else:
        top = y + (h - step * len(lines)) / 2
        beside = p.window is not None
        for i, t in enumerate(lines):
            d.text((x if beside else x + w / 2, top + step * (i + .5)), t, font=f, fill=look["plain"], anchor="lm" if beside else "mm")
    return im.resize((W, H), Image.LANCZOS)


# ---------------------------------------------------------------- moving pictures

def _mask(w: float, h: float, r: float, out: Path) -> Path:
    big = Image.new("L", (round(w * K), round(h * K)), 0)
    ImageDraw.Draw(big).rounded_rectangle([0, 0, big.width - 1, big.height - 1], r * K, fill=255)
    big.resize((round(w), round(h)), Image.LANCZOS).save(out)
    return out


def _shot(clip: Clip, i: int, p: _Place, count: int, start: float, base: Image.Image, faces: Dict[Path, Dict[str, float]], tmp: Path, blue: str) -> Path:
    """One shot without captions, `count` pictures long."""
    s, out = clip.shots[i], tmp / f"shot{i:02d}.mp4"
    still = base.copy()
    for box, art in ((p.card, p.art), (p.window, None)):
        if box:
            what = art or visual._card(box[2] * K, box[3] * K, 26, "#10233d")
            visual._put(still, what, box[0] * K, box[1] * K)
    still.convert("RGB").resize((W, H), Image.LANCZOS).save(tmp / f"base{i:02d}.png")
    # A still is read once and repeated from memory: reading it again for every picture takes most of the time.
    again = f"loop=loop=-1:size=1,fps={FPS},trim=end_frame={count}"
    args = ["-i", str(tmp / f"base{i:02d}.png")]
    # The drawing gets the same colours as a video. Without that a shot of drawings alone says nothing about its colours, and
    # when the next shot does, ffmpeg starts its chain anew and loses the captions that still wait in it.
    chain, last, n = [f"[0:v]scale=out_color_matrix=bt709:out_range=tv,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709,{again},"
                      "format=yuv420p[v0]"], "v0", 1
    layers: List[Tuple[Path, float, Tuple[int, int, int, int], Tuple[float, float, float, float], int, int]] = []
    if s.view:
        x0, y0, x1, y1 = (round(v) for v in s.view)
        skip = min(round(s.hold * FPS), count - 1)
        last_one = count if s.stay is None else min(count, max(skip + 1, math.floor((s.stay - start) * FPS + 0.001)))
        layers.append((clip.video, start + skip / FPS, (x0, y0, _even(x1 - x0), _even(y1 - y0)), p.card, skip, last_one - skip))
    who = clip.who(s)
    if p.window and who:
        size = probe(who.clip)
        crop = _around(faces.get(who.clip, {}), (size["width"], size["height"]), p.window[2], p.window[3], p.big)
        layers.append((who.clip, start + who.shift, crop, p.window, 0, count))
    for file, at, (cx, cy, cw, ch), (x, y, w, h), skip, seen in layers:
        mask = _mask(w, h, 26, tmp / f"mask{i:02d}-{n}.png")
        args += [*FEW, "-ss", f"{max(0.0, at - 0.004):.4f}", "-t", f"{count / FPS + 0.5:.3f}", "-i", str(file), "-i", str(mask)]
        chain += [f"[{n}:v]crop={cw}:{ch}:{cx}:{cy},scale={round(w)}:{round(h)}:flags=lanczos,setsar=1,fps={FPS}:start_time=0,"
                  f"trim=end_frame={seen},tpad=start_mode=clone:start={skip}:stop_mode=clone:stop={count},format=yuva420p[p{n}]",
                  f"[{n + 1}:v]{again},format=gray[m{n}]", f"[p{n}][m{n}]alphamerge[c{n}]",
                  f"[{last}][c{n}]overlay={round(x)}:{round(y)}:format=auto[v{n}]"]
        last, n = f"v{n}", n + 2
    if s.label and p.card:                          # across the lower edge of the card, where nothing else is
        t = visual.tag(s.label, blue)
        t = t.resize((_even(t.width / K), _even(t.height / K)), Image.LANCZOS)
        t.save(tmp / f"label{i:02d}.png")
        x, y, w, h = p.card
        args += ["-i", str(tmp / f"label{i:02d}.png")]
        chain += [f"[{n}:v]{again},format=rgba[tag]", f"[{last}][tag]overlay={round(x + w - t.width - 26)}:{round(y + h - t.height / 2)}:format=auto[v{n}]"]
        last = f"v{n}"
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args, "-filter_complex_threads", "3", "-filter_complex", ";".join([*chain, f"[{last}]format=yuv420p[out]"]),
          "-map", "[out]", "-an", "-frames:v", str(count), "-r", str(FPS), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
          *FEW, "-pix_fmt", "yuv420p", *BT709, str(out)])
    return out


def _listed(rows: Sequence[Tuple[Path, float]], out: Path) -> Path:
    """A list for ffmpeg's concat reader. The last picture is named twice, or
    its time does not count. Each one says how many pictures a second it
    has: without that, times are rounded to 1/25 s, and a caption stays one
    picture too long."""
    lines = ["ffconcat version 1.0"]
    for p, secs in [*rows, (rows[-1][0], 1 / FPS)]:
        lines += [f"file '{p.name}'", f"option framerate {FPS}", f"duration {secs:.6f}"]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


def _sound(clip: Clip, seconds: float, out: Path) -> Path:
    """The wide video's own sound, as loud as phones expect, never clipped."""
    fade = f"afade=t=in:d=0.03,afade=t=out:st={max(0, seconds - 0.12):.3f}:d=0.12"
    source = ["-ss", f"{clip.start:.4f}", "-t", f"{seconds:.4f}", "-i", str(clip.video)]
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *source, "-af", f"loudnorm=I={LOUD}:TP={PEAK}:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    try:
        seen = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
        now, peak = float(seen["input_i"]), float(seen["input_tp"])
    except (ValueError, KeyError):
        raise UprightError(f"the sound of {clip.video.name} could not be measured") from None
    if not math.isfinite(now) or now < -50:
        raise UprightError(f"nobody can be heard from {clip.start:g} to {clip.end:g} s")
    gain = LOUD - now
    # A few loud syllables may not hold back the whole clip: up to 6 dB of them are rounded off, more is not asked for.
    gain = min(gain, PEAK - peak + 6)
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *source, "-af",
          f"volume={gain:.2f}dB,alimiter=limit={10 ** (PEAK / 20):.4f}:attack=4:release=60:level=disabled,{fade},apad,atrim=duration={seconds:.4f}",
          "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out)])
    return out


def make(clip: Clip, cfg: Dict[str, Any], out: Path, tmp: Path) -> Dict[str, Any]:
    """Write the clip to `out` and return what is known about it."""
    if not clip.shots or clip.end - clip.start < 3:
        raise UprightError("a clip needs three seconds and something to show")
    for a, b in zip(clip.shots, clip.shots[1:]):
        if abs(a.end - b.start) > 0.001:
            raise UprightError(f"nothing is shown from {a.end:g} to {b.start:g} s")
    for s in clip.shots:
        if s.big and not clip.who(s):
            raise UprightError(f"there is no clip of the presenter from {s.start:g} to {s.end:g} s")
        if not (s.big or s.view or s.card):
            raise UprightError(f"nothing is shown from {s.start:g} to {s.end:g} s; give a view")
    tmp.mkdir(parents=True, exist_ok=True)
    whole = probe(clip.video)
    stop = min(clip.end + TAIL, whole["duration"], next((c.start for c in clip.cues if c.start >= clip.end - 0.06), math.inf) - 0.02)
    clip.shots[-1].end = max(clip.end, stop)
    if clip.shots[-1].stay is None:                 # what comes after the last word belongs to the next scene
        clip.shots[-1].stay = clip.end - 0.05
    total = math.floor((clip.shots[-1].end - clip.start) * FPS)
    clip.shots[-1].end = clip.start + total / FPS
    look = visual._look(cfg, clip.style)
    base, top = ground(clip, cfg, look)
    where = places(clip, cfg, top)
    faces = _faces(clip, tmp)
    marks = [0, *(round((s.end - clip.start) * FPS) for s in clip.shots)]
    jobs = [(i, where[i], b - a, clip.start + a / FPS) for i, (a, b) in enumerate(zip(marks, marks[1:]))]
    if any(n < 6 for _, _, n, _ in jobs):
        raise UprightError("a shot is shorter than a fifth of a second")
    with ThreadPoolExecutor(3) as pool:
        files = list(pool.map(lambda j: _shot(clip, j[0], j[1], j[2], j[3], base, faces, tmp, cfg["brand"]["primary"]), jobs))
    (tmp / "shots.txt").write_text("ffconcat version 1.0\n" + "".join(f"file '{f.name}'\n" for f in files), encoding="utf-8")
    blank = tmp / "blank.png"
    Image.new("RGBA", (W, H), (0, 0, 0, 0)).save(blank)
    rows, now = [], 0
    for k, (a, z, i, text) in enumerate(pieces(clip)):
        if a > now:
            rows.append((blank, (a - now) / FPS))
        f = tmp / f"caption{k:03d}.png"
        caption_art(text, where[i], look).save(f, compress_level=1)
        rows.append((f, (z - max(a, now)) / FPS))
        now = z
    rows.append((blank, max(1, total - now) / FPS))
    _listed(rows, tmp / "captions.txt")
    seconds = total / FPS
    sound = _sound(clip, seconds, tmp / "sound.wav")
    part = out.with_name(f".{out.stem}.partial.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    rate = min(RATE, round((MOST_BYTES * 8 / seconds) / 1000 - 140))
    # The captions last to the end. If they stop earlier, so does the clip (endall), and the check of its length below notices.
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-xerror", "-y", "-f", "concat", "-safe", "0", "-i", "shots.txt", "-f", "concat", "-safe", "0", "-i", "captions.txt",
          "-i", "sound.wav", "-filter_complex",
          f"[1:v]fps={FPS},format=rgba[t];[0:v]settb=AVTB,fps={FPS}[b];[b][t]overlay=0:0:format=auto:eof_action=endall,format=yuv420p[v]",
          "-map", "[v]", "-map", "2:a", "-frames:v", str(total), "-r", str(FPS), "-c:v", "libx264", "-preset", "medium", "-crf", "20",
          "-maxrate", f"{rate}k", "-bufsize", f"{2 * rate}k", "-profile:v", "high", "-pix_fmt", "yuv420p", *BT709, "-threads", "6", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
          str(part.resolve())], cwd=tmp)
    got = probe(part)
    if (got["width"], got["height"]) != (W, H) or abs(got["duration"] - seconds) > 0.1 or not got["audio"] or abs(got["audio_duration"] - seconds) > 0.12:
        part.unlink()
        raise UprightError(f"the clip came out wrong ({got['width']}x{got['height']}, {got['duration']:.2f} s instead of {seconds:.2f})")
    part.replace(out)
    return {"file": out, "seconds": round(seconds, 2), "bytes": out.stat().st_size, "shots": len(files),
            "face": {str(k): v for k, v in faces.items()}}


def ruler(video: Path, at: Sequence[float], out: Path, wide: int = 600, cols: int = 4) -> Path:
    """Pictures of the wide video with a grid of its own pixels, to choose a
    view from: every 200 pixels a line, with its number at the edge."""
    size = probe(video)
    high = round(wide * size["height"] / size["width"])
    s = wide / size["width"]
    page = Image.new("RGB", (cols * (wide + 34) + 6, -(-len(at) // cols) * (high + 44) + 6), "#ffffff")
    d, f, g = ImageDraw.Draw(page), visual.font("bold", 19), visual.font("text", 12)

    def one(j: Tuple[int, float]) -> Tuple[int, Image.Image]:
        png = out.with_name(f".{out.stem}-{j[0]}.png")
        visual.still(video, min(j[1], size["duration"] - 0.05), png)
        with Image.open(png) as im:
            small = im.convert("RGB").resize((wide, high), Image.LANCZOS)
        png.unlink()
        return j[0], small

    with ThreadPoolExecutor(6) as pool:
        for i, im in pool.map(one, enumerate(at)):
            x, y = (i % cols) * (wide + 34) + 30, (i // cols) * (high + 44) + 36
            t = ImageDraw.Draw(im, "RGBA")
            for v in range(200, size["width"], 200):
                t.line([(v * s, 0), (v * s, high)], fill=(255, 0, 120, 90))
                d.text((x + v * s, y - 8), str(v), font=g, fill="#c0005a", anchor="mm")
            for v in range(200, size["height"], 200):
                t.line([(0, v * s), (wide, v * s)], fill=(255, 0, 120, 90))
                d.text((x - 14, y + v * s), str(v), font=g, fill="#c0005a", anchor="mm")
            page.paste(im, (x, y))
            d.text((x, y - 25), f"{at[i]:.1f} s", font=f, fill="#000000", anchor="lm")
    page.save(out, quality=88)
    return out


def sheet(video: Path, out: Path, step: float = 1.5, high: int = 620, cols: int = 7, marks: bool = True) -> Path:
    """Moments of a clip side by side, the first and the last one too. With
    `marks`, what an app lays over a clip is tinted red."""
    seconds = probe(video)["duration"]
    at = [0.0]
    while at[-1] + step < seconds - 0.5:
        at.append(at[-1] + step)
    at.append(seconds - 0.05)
    wide = round(high * W / H)
    rows = -(-len(at) // cols)
    page = Image.new("RGB", (cols * (wide + 8), rows * (high + 30)), "#8a8f96")
    d, f = ImageDraw.Draw(page), visual.font("bold", 20)

    def one(j: Tuple[int, float]) -> Tuple[int, Image.Image]:
        png = out.with_name(f".{out.stem}-{j[0]}.png")
        visual.still(video, j[1], png)
        with Image.open(png) as im:
            small = im.convert("RGB").resize((wide, high), Image.LANCZOS)
        png.unlink()
        return j[0], small

    with ThreadPoolExecutor(6) as pool:
        for i, im in pool.map(one, enumerate(at)):
            if marks:
                t = ImageDraw.Draw(im, "RGBA")
                s = high / H
                for box in ((0, 0, W, 130), (0, 1600, W, H), (RAIL, 900, W, 1600)):
                    t.rectangle([v * s for v in box], fill=(255, 0, 0, 46))
            x, y = (i % cols) * (wide + 8) + 4, (i // cols) * (high + 30) + 26
            page.paste(im, (x, y))
            d.text((x + 2, y - 22), f"{at[i]:.1f}", font=f, fill="#000000")
    page.save(out, quality=88)
    return out
