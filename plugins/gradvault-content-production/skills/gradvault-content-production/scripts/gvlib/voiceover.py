"""The sound of a video whose presenter is seen only at the beginning and the
end (a storyboard with `presenter: ends`).

Two recordings carry its words:

  the voice    the whole narration, spoken once in the user's own voice, with
               the time of every word (HeyGen's speech tool gives both)
  the render   the avatar video: only the scenes the presenter is seen in. Its
               own sound is used there, because the lips were made for it

This module checks a voice recording against the storyboard's words, finds
where every scene is in the two recordings, brings both to the same loudness
and keeps an even rest between the scenes. No word is cut, stretched or
changed: every cut falls in the quiet between two sentences. That quiet is
looked for in the sound itself, because the times that come with a voice say
a sentence is over up to half a second before it can no longer be heard.
While nobody speaks, the render shows a picture with a closed mouth.

Standard library and ffmpeg only.
"""
from __future__ import annotations

import array
import math
import re
import subprocess
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import timing

# Silence in seconds: before the video's first word, before and after the words of a scene, after the last word. Between
# two scenes that makes 0.55 s, as in the app videos the creator approved.
FIRST, BEFORE, AFTER, LAST = 0.30, 0.25, 0.30, 0.50
LOUD = -18.2                # LUFS, as HeyGen's renders and the finished lessons are
PEAK = -1.5                 # dB: louder peaks are held back
QUIET = 28.0                # dB under the loudness: nobody is speaking
FADE = 0.012                # seconds, where a recording is cut, so the cut makes no click
JOINT = 0.10                # seconds of quiet that a rest between two scenes has at least
RATE = 16000                # samples a second, for finding the quiet places
CAPTION = 48                # letters in one caption made from word times

Word = Tuple[str, float, float]      # what is said, from, to (seconds)


class VoiceError(ValueError):
    pass


# ---------------------------------------------------------------- words and their times

def plain(word: str) -> str:
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", word).lower())


def read_answer(data: Any) -> Tuple[List[Word], Optional[float]]:
    """(the spoken words with their times, the length or None) from HeyGen's
    answer to the speech tool (its word times), or from a plain list of
    [word, start, end]."""
    seconds = None
    for _ in range(3):                                  # the answer may be wrapped once or twice
        if isinstance(data, dict) and not any(k in data for k in ("original_words", "words")):
            inner = next((data[k] for k in ("result", "data", "structuredContent") if k in data), None)
            if inner is None:
                raise VoiceError("the word times are missing: order the voice with withTimestamps, and save the whole "
                                 "answer (it has `original_words`)")
            data = inner
    if isinstance(data, dict):
        seconds = data.get("duration")
        data = data.get("original_words") or data.get("words")
    out: List[Word] = []
    try:
        for w in data:
            text, a, b = ((w["text"] if "text" in w else w["word"], w.get("start_time", w.get("start")),
                           w.get("end_time", w.get("end"))) if isinstance(w, dict) else w)
            out.append((str(text), float(a), float(b)))
    except (KeyError, TypeError, ValueError):
        raise VoiceError("the word times cannot be read: expected HeyGen's `original_words`, or a list of "
                         "[word, start, end]") from None
    if not out:
        raise VoiceError("the list of word times is empty")
    for (w, a, b), (_, c, _) in zip(out, out[1:] + [("", math.inf, math.inf)]):
        if b < a or c < a:
            raise VoiceError(f"the word times run backwards at {w!r} ({a:.2f} s)")
    return out, float(seconds) if seconds else None


def match(scenes: Sequence[Sequence[str]], spoken: Sequence[Word]) -> List[List[Word]]:
    """The times of every word of the script, scene by scene. A word the
    voice wrote as two ("B", "'s") is joined again; anything else that
    differs is refused, because the recording would say other words."""
    out: List[List[Word]] = []
    k, now = 0, 0.0
    for scene in scenes:
        times: List[Word] = []
        for want in scene:
            target, got, start = plain(want), "", None
            if not target:                              # a dash on its own is not said
                times.append((want, now, now))
                continue
            while got != target:
                while k < len(spoken) and not plain(spoken[k][0]):
                    k += 1
                if k == len(spoken):
                    raise VoiceError(f"the recording ends before the script does: {want!r} is not in it")
                word, a, b = spoken[k]
                if not target.startswith(got + plain(word)):
                    raise VoiceError(f"the script says {want!r}, but the recording says {word!r} at {a:.1f} s: it was "
                                     "made from other words")
                got += plain(word)
                start = a if start is None else start
                now, k = b, k + 1
            times.append((want, start, now))
        out.append(times)
    rest = [w for w, _, _ in spoken[k:] if plain(w)]
    if rest:
        raise VoiceError(f"the recording says more than the script: {' '.join(rest[:6])!r} at {spoken[k][1]:.1f} s")
    return out


# ---------------------------------------------------------------- a recording

def _ffmpeg(args: List[str], what: str) -> subprocess.CompletedProcess:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True)
    if r.returncode != 0:
        raise VoiceError(f"{what} cannot be read: {r.stderr.decode('utf-8', 'replace').strip().splitlines()[-1:]}")
    return r


def _mono(path: Path) -> str:
    """The filter that makes one channel out of all: their average, written
    out, because ffmpeg's own way adds 3 dB for some formats."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels", "-of",
                        "csv=p=0", str(path)], capture_output=True, text=True)
    n = r.stdout.strip().strip(",")
    if r.returncode != 0 or not n.isdigit() or not int(n):
        raise VoiceError(f"{path.name} has no sound that can be read")
    return "pan=mono|c0=" + "+".join(f"{1 / int(n):.6f}*c{i}" for i in range(int(n)))


def loudness(path: Path) -> Tuple[float, float]:
    """(loudness in LUFS, highest peak in dB) as it is heard from two speakers."""
    text = _ffmpeg(["-i", str(path), "-vn", "-af", _mono(path) + ",ebur128=peak=true:dualmono=true", "-f", "null", "-"],
                   path.name).stderr.decode("utf-8", "replace")
    tail = text[text.rfind("Summary:"):]
    level, peak = re.search(r"I:\s+(-?[\d.]+) LUFS", tail), re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    if not level or not peak:
        raise VoiceError(f"the loudness of {path.name} cannot be measured")
    return float(level[1]), float(peak[1])


class Sound:
    """A recording as numbers, for finding its quiet places."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.loud, self.peak = loudness(self.path)
        raw = _ffmpeg(["-v", "error", "-i", str(path), "-vn", "-af", _mono(self.path), "-ar", str(RATE), "-f", "s16le",
                       "-"], self.path.name).stdout
        self.pcm = array.array("h", raw[: len(raw) // 2 * 2])
        self.seconds = len(self.pcm) / RATE

    def level(self, a: float, b: float) -> float:
        """dB of the sound between two moments (-120 for none)."""
        part = self.pcm[max(0, int(a * RATE)): max(0, int(b * RATE))]
        power = sum(x * x for x in part) / len(part) if part else 0.0
        return 10 * math.log10(power / 32768 ** 2) if power else -120.0

    def quietest(self, a: float, b: float) -> float:
        """The middle of the quietest 40 ms between two moments."""
        spots = [a + i * 0.01 for i in range(max(1, int((b - a - 0.04) / 0.01) + 1))]
        return min(max(min(spots, key=lambda t: self.level(t, t + 0.04)) + 0.02, a), b)

    def rest(self, a: float, b: float) -> Tuple[float, float, float]:
        """The rest between two sentences, looked for between two moments:
        (when the first one is over, the place to cut, when the second one is
        heard). It is the longest quiet stretch, so the short closed moment
        inside a word ("da-tes") is not taken for it."""
        floor, step = self.loud - QUIET, 0.01
        n = max(1, int(round((b - a) / step)))
        quiet = [self.level(a + i * step - 0.005, a + i * step + 0.015) < floor for i in range(n)]
        best, i = (0, 0), 0
        while i < n:
            j = i
            while j < n and quiet[j]:
                j += 1
            if j - i > best[1] - best[0]:
                best = (i, j)
            i = max(j, i + 1)
        if best[1] - best[0] < 2:                       # the voice goes on without a rest
            cut = self.quietest(a, b)
            return cut, cut, cut
        end, start = a + best[0] * step, a + best[1] * step
        if best[1] == n:                                # it goes on after the place that was looked at
            while start < min(b + 0.6, self.seconds) and self.level(start, start + 0.02) < floor:
                start += step
        return end, (end + start) / 2, start


    def onset(self, a: float, b: float) -> float:
        """When the voice is first heard between two moments (`a` when it never is)."""
        t = a
        while t < b:
            if self.level(t, t + 0.02) >= self.loud - QUIET:
                return t
            t += 0.01
        return a

    def offset(self, a: float, b: float) -> float:
        """When the voice is last heard between two moments (`b` when it never is)."""
        t = b
        while t > a:
            if self.level(t - 0.02, t) >= self.loud - QUIET:
                return t
            t -= 0.01
        return b


def joint(one: Sequence[Word], two: Sequence[Word]) -> Tuple[float, float]:
    """Where to look for the rest between two scenes: from the end of the last
    word to somewhere in the first one (never behind it: "First, ..." has a
    rest of its own)."""
    last, first = one[-1], two[0]
    return max(last[1], last[2] - 0.05), max(first[1] + 0.05, min(first[1] + 0.35, first[2]))


def prepared(sound: Sound, out: Path) -> Path:
    """The recording at the common loudness, in both channels."""
    gain = LOUD - sound.loud
    limit = f",alimiter=limit={10 ** (PEAK / 20):.3f}:level=false:attack=2:release=60" if sound.peak + gain > PEAK else ""
    _ffmpeg(["-v", "error", "-y", "-i", str(sound.path), "-vn", "-af",
             f"{_mono(sound.path)},volume={gain:.2f}dB{limit},aresample=48000,pan=stereo|c0=c0|c1=c0",
             "-c:a", "pcm_s16le", str(out)], sound.path.name)
    return out


def recording_problems(sound: Sound, said: Sequence[Sequence[Word]], seconds: Optional[float] = None) -> List[str]:
    """What shows that this sound and these word times do not belong together."""
    out = []
    last = said[-1][-1][2]
    if sound.seconds < last - 0.1:
        out.append(f"{sound.path.name} is {sound.seconds:.1f} s long, but its last word ends at {last:.1f} s")
    if seconds and abs(seconds - sound.seconds) > 0.3:
        out.append(f"{sound.path.name} is {sound.seconds:.1f} s long, but the word times are for {seconds:.1f} s")
    if sound.loud < -50:
        out.append(f"{sound.path.name} is nearly silent ({sound.loud:.0f} LUFS)")
    if len(said) > 2 and not out:                       # the voice must rest where the scenes meet
        rests = [sound.rest(*joint(a, b)) for a, b in zip(said, said[1:])]
        loud = sum(1 for end, _, start in rests if start - end < JOINT)
        if loud > len(rests) * 0.4:
            out.append(f"{sound.path.name} speaks where these word times have a rest ({loud} of {len(rests)} places): "
                       "the sound and the times are from different recordings")
    return out


# ---------------------------------------------------------------- where every scene is

@dataclass
class Piece:
    """The words of one narrated scene."""
    source: str                                  # avatar (the render, with its lips) | voice
    start: float                                 # the sound that is used, on that recording's own clock
    end: float
    lead: float                                  # silence before it
    dur: float                                   # how long the scene is
    face: Optional[Tuple[float, float]] = None   # the pictures of the render that may be shown (closed mouth outside the words)
    fade: Tuple[bool, bool] = (True, True)       # it is cut at its start, at its end
    snapped: bool = True


def runs(sb: Dict[str, Any]) -> List[List[int]]:
    """Scenes (their places in the storyboard) the presenter is seen in,
    grouped: scenes of one group follow each other without a cut."""
    from .storyboard import on_screen

    out: List[List[int]] = []
    for i, sc in enumerate(sb["scenes"]):
        if on_screen(sc):
            if out and out[-1][-1] == i - 1:
                out[-1].append(i)
            else:
                out.append([i])
    return out


def _margins(i: int, n: int) -> Tuple[float, float]:
    return (FIRST if i == 0 else BEFORE), (LAST if i == n - 1 else AFTER)


def _piece(source: str, first: float, last: float, cut0: float, cut1: float, before: float, after: float) -> Piece:
    a, z = max(cut0, first - before), min(cut1, last + after)
    return Piece(source, a, z, lead=round(before - (first - a), 4), dur=before + (last - first) + after)


def from_voice(sb: Dict[str, Any], said: Sequence[Sequence[Word]], sound: Sound, seen: bool) -> Dict[int, Piece]:
    """The scenes the voice recording speaks: all but the presenter's, or
    (`seen`: no render yet) every one."""
    from .storyboard import narrated, on_screen

    order = [i for i, sc in enumerate(sb["scenes"]) if narrated(sc)]
    first, last = said[0][0], said[-1][-1]
    begin = [(0.0, sound.onset(max(0.0, first[1] - 0.25), first[2]))]      # (place to cut, when it is heard)
    over = []                                                             # (when it is over, place to cut)
    for a, b in zip(said, said[1:]):
        end, cut, start = sound.rest(*joint(a, b))
        over.append((end, cut))
        begin.append((cut, start))
    over.append((sound.offset(last[1], min(sound.seconds, last[2] + 0.7)), sound.seconds))
    return {i: _piece("voice", begin[k][1], over[k][0], begin[k][0], over[k][1], *_margins(i, len(sb["scenes"])))
            for k, i in enumerate(order) if seen or not on_screen(sb["scenes"][i])}


def from_render(sb: Dict[str, Any], sound: Sound, cues: Sequence[timing.Cue]
                ) -> Tuple[Dict[int, Piece], List[Tuple[int, timing.Cue]], timing.Bounds]:
    """The presenter's scenes in the render: (their pieces, its captions with
    the scene each belongs to, the scene bounds they come from)."""
    groups = runs(sb)
    order = [i for g in groups for i in g]
    texts = [sb["scenes"][i]["narration"] for i in order]
    b = timing.scene_bounds(texts, cues, sound.seconds)
    tagged = timing.split_by_scene(cues, texts)
    at = {i: k for k, i in enumerate(order)}
    # per group: when it is first and last heard, and where the render is cut before and after it
    a0, z0 = cues[0].start, cues[-1].end
    ends = [[sound.onset(max(0.0, a0 - 0.25), a0 + 0.4), sound.offset(z0 - 0.5, min(sound.seconds, z0 + 0.5)), 0.0,
             sound.seconds] for _ in groups]
    for n, (one, two) in enumerate(zip(groups, groups[1:])):
        k = at[two[0]]
        before = [c for j, c in tagged if j < k]
        lo, hi = ((before[-1].end - 0.35, b.starts[k] + 0.12) if b.snapped[k] and before else
                  (b.starts[k] - 0.7, b.starts[k] + 0.7))
        end, cut, start = sound.rest(max(0.0, min(lo, hi - 0.1)), min(hi, sound.seconds))
        ends[n][1], ends[n][3] = end, cut
        ends[n + 1][0], ends[n + 1][2] = start, cut
    pieces: Dict[int, Piece] = {}
    for n, g in enumerate(groups):
        first, last, cut0, cut1 = ends[n]
        before, _ = _margins(g[0], len(sb["scenes"]))
        _, after = _margins(g[-1], len(sb["scenes"]))
        whole = _piece("avatar", first, last, cut0, cut1, before, after)
        face = (min(ends[n - 1][1] + 0.12, cut0) if n else 0.0,
                max(ends[n + 1][0] - 0.15, cut1) if n + 1 < len(groups) else sound.seconds - 0.05)
        inner = [b.starts[at[i]] for i in g[1:]]
        for i, a, z in zip(g, [whole.start, *inner], [*inner, whole.end]):
            pieces[i] = Piece("avatar", a, z, lead=whole.lead if i == g[0] else 0.0,
                              dur=(whole.lead if i == g[0] else 0.0) + (z - a if i != g[-1] else last + after - a),
                              face=face, fade=(i == g[0], i == g[-1]), snapped=b.snapped[at[i]])
    return pieces, [(order[k], c) for k, c in tagged], b


# ---------------------------------------------------------------- captions

# A caption never ends on a word that belongs to the next one ("until the / graduate coordinator"), and it is best cut
# before a word that starts a new part of the sentence ("/ until the graduate coordinator").
LEANS = set("""a an the and or but so nor of to for in on at with from by into beside about until because if when while as
than that which who what how my your our their its his her this these those each every no is are was were be been has have
had do does did can could will would should must may might isn't aren't wasn't weren't hasn't haven't hadn't don't doesn't
didn't can't couldn't won't wouldn't shouldn't not still i we they""".split())
OPENS = set("and or but so because until if when while before after as for with that which who what how where in on at from"
            .split())
STOPS, RESTS = ".?!\u3002\uff01\uff1f\u061f\u0964", ",:;\uff0c\u3001\uff1b\uff1a\u060c"


def _last(word: str) -> str:
    """The last sign of a word, behind any closing quote or bracket."""
    return (word.rstrip("\"'\u201d\u2019)]") or word)[-1]


def _short(words: Sequence[Word], most: int) -> List[Word]:
    """Words, with one that is longer than a caption (a sentence in a script
    without spaces) cut in pieces, its time shared out by letters."""
    out: List[Word] = []
    for w, a, b in words:
        n = -(-len(w) // most)
        size = -(-len(w) // max(1, n))
        for j in range(max(1, n)):
            out.append((w[j * size:(j + 1) * size], a + (b - a) * j / max(1, n), a + (b - a) * (j + 1) / max(1, n)))
    return out


def lines(words: Sequence[Word], english: bool = True, most: int = CAPTION) -> List[timing.Cue]:
    """One scene's captions from its word times: cut where the sentence
    rests, never leaving one short word alone, a new sentence on a new one."""
    words = _short(words, most)
    n = len(words)
    norm = [w.lower().replace("\u2019", "'").strip(STOPS + RESTS + "\"()\u201c\u201d") for w, _, _ in words]
    best: Dict[int, Tuple[float, int]] = {0: (0.0, 0)}
    for j in range(1, n + 1):
        for i in range(max(0, j - 14), j):
            if i not in best:
                continue
            text = " ".join(w for w, _, _ in words[i:j])
            if len(text) > most and j - i > 1:
                continue
            last = _last(words[j - 1][0])
            cost = (most - len(text)) ** 2 / 100 + (0 if last in STOPS else 5 if last in RESTS else 24)
            if english and last not in STOPS + RESTS and j < n:
                cost += (40 if norm[j - 1] in LEANS else 0) + (30 if norm[j] in ("you", "me", "us", "them", "it") else 0)
                cost -= 8 if norm[j] in OPENS else 0
            cost += 40 if j - i < 3 and last not in STOPS else 25 if j - i < 2 else 0
            cost += 60 * sum(1 for w, _, _ in words[i:j - 1] if _last(w) in STOPS)
            if j not in best or best[i][0] + cost < best[j][0]:
                best[j] = (best[i][0] + cost, i)
    cuts, j = [], n
    while j:
        cuts.append((best[j][1], j))
        j = best[j][1]
    return [timing.Cue(words[i][1], words[j - 1][2], " ".join(w for w, _, _ in words[i:j])) for i, j in reversed(cuts)]


def place(tagged: Sequence[Tuple[int, timing.Cue]], segs: Sequence[Any]) -> List[timing.Cue]:
    """Captions on the video's own clock. Each stays with the scene it belongs
    to, a little longer than its last word, and long enough to be read when
    nobody is speaking yet."""
    out: List[timing.Cue] = []
    for i, s in enumerate(segs):
        mine = [c for k, c in tagged if k == i]
        move = s.final_start + s.lead - (s.span[0] if s.span else 0.0)
        end = s.final_start + s.dur - 0.04
        for c, after in zip(mine, [*mine[1:], None]):
            a = min(max(c.start + move, s.final_start), end - 0.2)
            limit = min(end, max(after.start + move - 0.04, a + 0.2)) if after else end
            out.append(timing.Cue(round(a, 3), round(min(limit, max(c.end + move + 0.2, a + 1.2)), 3), c.text))
    return out


# ---------------------------------------------------------------- the finished sound

def heard(sound: Sound, segs: Sequence[Any]) -> List[str]:
    """Scenes that should speak but are silent, and rests that are not: a check of the finished video."""
    out = []
    for i, s in enumerate(segs):
        if s.audio not in ("avatar", "voice"):
            continue
        a, z = s.final_start + max(s.lead, 0.0), s.final_start + s.dur
        parts = [sound.level(t, t + 0.25) for t in (a + (z - a) * k / 8 for k in range(8)) if t + 0.25 <= z]
        if parts and max(parts) < sound.loud - 15:
            out.append(f"{s.scene['id']}: nothing is heard while it should speak")
        if i and s.fade[0] and segs[i - 1].audio != "own":
            t = s.final_start
            if sound.level(t - 0.03, t + 0.03) > sound.loud - 12:
                out.append(f"{s.scene['id']}: the voice is still speaking when the scene starts")
    return out


def misplaced(sound: Sound, segs: Sequence[Any], recordings: Dict[str, Sound]) -> List[str]:
    """Scenes whose words are not heard where they were planned: a check of
    the finished video. The pictures, the lips and the captions go by the
    plan, so the loudness of each scene, in steps of 10 ms, is laid over its
    recording's. Up to 20 ms is not seen on lips."""
    out, step, far = [], 0.01, 20
    for s in segs:
        rec = recordings.get(s.audio)
        if rec is None or not s.span:
            continue
        a, at = s.span[0], s.final_start + s.lead
        n = int((min(s.span[1] - a, s.dur - s.lead) - 0.02) / step)
        want = [max(rec.level(a + k * step, a + k * step + 0.02) - rec.loud, -40.0) for k in range(n)]
        got = [max(sound.level(at + k * step, at + k * step + 0.02) - sound.loud, -40.0) for k in range(-far, n + far)]
        off = min(range(2 * far + 1), key=lambda m: (sum(abs(x - got[k + m]) for k, x in enumerate(want)), abs(m - far))) - far
        if abs(off) > 2:
            out.append(f"{s.scene['id']}: its words are heard {abs(off) * 10} ms too {'early' if off < 0 else 'late'}")
    return out
