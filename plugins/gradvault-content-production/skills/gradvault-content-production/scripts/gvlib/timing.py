"""Scene timing from the avatar render's captions.

One render speaks all the narration, or only the presenter's scenes (then
the rest is in a voice recording, see voiceover.py). Its SRT gives real
timestamps (HeyGen times each cue; nothing here divides a video evenly).
Each script word is matched to the caption words; a scene starts where its
first word is spoken, snapped to the start of the cue that begins with that
word when there is one (scenes start sentences, and cues usually do too).

Without a render (stand-in review cuts) the timing is estimated from word
counts and marked as an estimate.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

TIME = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")
WORD = re.compile(r"[\w']+", re.UNICODE)


@dataclass
class Cue:
    start: float
    end: float
    text: str


@dataclass
class Bounds:
    starts: List[float]
    ends: List[float]
    snapped: List[bool] = field(default_factory=list)
    estimated: bool = False
    unmatched_words: int = 0


def _t(m: "re.Match[str]") -> float:
    h, mi, s, ms = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def parse_srt(text: str) -> List[Cue]:
    cues: List[Cue] = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\ufeff", "").strip()):
        lines = [l for l in block.split("\n") if l.strip()]
        for i, l in enumerate(lines):
            if "-->" in l:
                a, b = l.split("-->", 1)
                ma, mb = TIME.search(a), TIME.search(b)
                if ma and mb:
                    body = " ".join(lines[i + 1:]).strip()
                    if body:
                        cues.append(Cue(_t(ma), _t(mb), body))
                break
    return cues


def fmt(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def srt_text(cues: Sequence[Cue]) -> str:
    return "".join(f"{i}\n{fmt(c.start)} --> {fmt(c.end)}\n{c.text}\n\n" for i, c in enumerate(cues, 1))


def tokens(text: str) -> List[str]:
    return [w.lower() for w in WORD.findall(text.replace("\u2019", "'"))]


def _cue_words(cues: Sequence[Cue]) -> Tuple[List[str], List[float], List[bool]]:
    """Every caption word, the time it is (approximately) spoken, and
    whether it opens its cue."""
    out_w: List[str] = []
    out_t: List[float] = []
    first: List[bool] = []
    for c in cues:
        ws = tokens(c.text)
        n = max(1, len(ws))
        for i, w in enumerate(ws):
            out_w.append(w)
            out_t.append(c.start + (c.end - c.start) * i / n)
            first.append(i == 0)
    return out_w, out_t, first


def _matched(scene_texts: Sequence[str], caption_words: Sequence[str]) -> Tuple[List[str], List[int], Dict[int, int]]:
    """(the script's words, where each scene starts in them, {script word: caption word})."""
    script: List[str] = []
    first_idx: List[int] = []
    for t in scene_texts:
        first_idx.append(len(script))
        script += tokens(t)
    match: Dict[int, int] = {}
    for blk in difflib.SequenceMatcher(a=script, b=caption_words, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            match[blk.a + k] = blk.b + k
    return script, first_idx, match


def scene_bounds(scene_texts: Sequence[str], cues: Sequence[Cue], duration: float) -> Bounds:
    """Start and end of each narrated scene on the render's timeline."""
    cw, ct, cfirst = _cue_words(cues)
    script, first_idx, match = _matched(scene_texts, cw)
    starts, snapped = [], []
    for si, i in enumerate(first_idx):
        if si == 0:
            starts.append(0.0)
            snapped.append(True)
            continue
        j = match.get(i)
        if j is not None:
            if cfirst[j]:
                starts.append(ct[j])
                snapped.append(True)
            else:  # mid-cue: the word's interpolated time
                starts.append(ct[j])
                snapped.append(False)
            continue
        # unmatched first word: interpolate between the nearest matched words
        before = max((k for k in match if k < i), default=None)
        after = min((k for k in match if k > i), default=None)
        tb = ct[match[before]] if before is not None else 0.0
        ta = ct[match[after]] if after is not None else duration
        nb = before if before is not None else 0
        na = after if after is not None else len(script)
        starts.append(tb + (ta - tb) * (i - nb) / max(1, na - nb))
        snapped.append(False)
    for k in range(1, len(starts)):  # never go backwards
        starts[k] = max(starts[k], starts[k - 1] + 0.05)
    ends = starts[1:] + [duration]
    return Bounds(starts, ends, snapped, False, len(script) - len(match))


def mid_caption(scene_id: str, in_video: float, in_render: float, cues: Sequence[Cue]) -> str:
    """The warning about a scene that does not start with a caption: where to
    look in the composed video, and the caption start nearest to the cut. That
    one is on the render's own clock, because the composed video's captions
    are already split at the cut."""
    near = min((c.start for c in cues), key=lambda s: abs(s - in_render))
    return (f"{scene_id}: starts mid-caption at {in_video:.2f} s of this video (timing interpolated); in the render's "
            f"captions that is {in_render:.2f} s, and the nearest caption starts at {near:.2f} s")


def split_by_scene(cues: Sequence[Cue], scene_texts: Sequence[str]) -> List[Tuple[int, Cue]]:
    """Every caption with the scene (its place in `scene_texts`) that says it.
    A caption two scenes share is split at the word the second one starts
    with, its time shared out by words, so no word is lost or shown in the
    wrong scene."""
    cw, _, _ = _cue_words(cues)
    script, first_idx, match = _matched(scene_texts, cw)
    scene_of: Dict[int, int] = {}
    for i, j in match.items():
        scene_of[j] = max(k for k, f in enumerate(first_idx) if f <= i)
    out: List[Tuple[int, Cue]] = []
    j = now = 0
    for c in cues:
        shown = c.text.split()
        whose = []
        for w in shown:
            n = len(tokens(w))
            now = max(now, next((scene_of[x] for x in range(j, j + n) if x in scene_of), now))
            whose.append(now)
            j += n
        cuts = [0] + [i for i in range(1, len(shown)) if whose[i] != whose[i - 1]] + [len(shown)]
        step = (c.end - c.start) / max(1, len(shown))
        for a, z in zip(cuts, cuts[1:]):
            whole = z - a == len(shown)
            out.append((whose[a], c if whole else Cue(c.start + a * step, c.start + z * step, " ".join(shown[a:z]))))
    return out


def estimate_bounds(scene_texts: Sequence[str], wpm: float, lead: float = 0.3) -> Bounds:
    """Spoken-length estimate for a stand-in review cut (no render yet):
    words at `wpm`, and scripts written without spaces (Chinese, Japanese,
    Thai ...) by characters, as the storyboard's own length check does."""
    from .storyboard import speech_seconds

    secs = [max(1.0, speech_seconds(t, wpm)) for t in scene_texts]
    starts, t = [], 0.0
    for s in secs:
        starts.append(round(t, 3))
        t += s
    total = round(t + lead, 3)
    return Bounds(starts, starts[1:] + [total], [False] * len(secs), True, 0)


def estimated_cues(scene_texts: Sequence[str], b: Bounds, max_words: int = 8) -> List[Cue]:
    """Caption cues spread over the estimated scene times (stand-in cuts)."""
    cues: List[Cue] = []
    for text, a, z in zip(scene_texts, b.starts, b.ends):
        ws = text.split()
        if not ws:
            continue
        chunks = [ws[i:i + max_words] for i in range(0, len(ws), max_words)]
        step = (z - a) / len(chunks)
        for k, ch in enumerate(chunks):
            cues.append(Cue(a + k * step, a + (k + 1) * step - 0.05, " ".join(ch)))
    return cues


def remap(cues: Sequence[Cue], spans: Sequence[Tuple[float, float, float]]) -> List[Cue]:
    """Move cues from the render's timeline to the final one. `spans` are
    (render_start, render_end, final_start) for each narrated scene, in
    order. A cue that straddles a scene cut is split at the word the cut
    falls on (words are spread evenly over a cue, the same rule scene_bounds
    uses), so each word is shown in the scene where it is spoken."""
    out: List[Cue] = []
    for c in cues:
        words = c.text.split()
        n, length = len(words), max(1e-6, c.end - c.start)
        for a, z, f in spans:
            lo, hi = max(c.start, a), min(c.end, z)
            if hi <= lo:
                continue
            i0 = int(round(n * (lo - c.start) / length))
            i1 = n if hi >= c.end else int(round(n * (hi - c.start) / length))
            part = words[i0:i1]
            s, e = lo - a + f, hi - a + f
            if part and e - s >= 0.2:
                out.append(Cue(round(s, 3), round(e, 3), " ".join(part)))
            elif part and out:  # too short to show alone: join the previous cue
                out[-1] = Cue(out[-1].start, out[-1].end, out[-1].text + " " + " ".join(part))
    return out


def cue_at(cues: Sequence[Cue], t: float) -> Optional[Cue]:
    return next((c for c in cues if c.start <= t < c.end), None)
