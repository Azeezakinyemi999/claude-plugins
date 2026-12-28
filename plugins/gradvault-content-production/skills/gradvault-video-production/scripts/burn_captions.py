#!/usr/bin/env python3
"""Burn a video's captions into a copy of it, after tidying the cues.

Part of the gradvault-video-production skill. Use it when HeyGen returns the
caption file (captions.srt) but no captions in the picture, as seen on the
Free plan in December 2026, or when the profile says captions are burned in
locally.

In VIDEO_DIR (a run's videos/NN-<slug>/ folder) it reads video.mp4 and
captions.srt and writes:
  captions-clean.srt   the same words in the same order, with each sentence
                       tail (a cue of fewer than --min-words words that ends a
                       sentence the cue before it started) merged into the cue
                       before. Written only after checking no word was lost.
                       With --name-spoken and --name-written, the brand is
                       shown as it is written where the voice says its name.
  video-captioned.mp4  video.mp4 with captions-clean.srt burned in (H.264,
                       CRF 18, audio copied). video.mp4 is never changed.

When script.txt is in VIDEO_DIR (or --script is given) it also compares the
caption words with the script and reports any difference.

Exit codes: 0 done (or dry run); 1 error (bad input, a word lost in merging,
ffmpeg failed, output exists without --force); 2 captions-clean.srt is fine
but the burn-in is not possible here (ffmpeg missing, or built without the
subtitles filter): deliver captions-clean.srt as a caption track instead.

Needs ffmpeg built with libass for the burn-in; ffprobe for the size and
duration checks. Standard library otherwise.

Examples:
  python3 burn_captions.py RUN/videos/01-what-is-a-sop --dry-run
  python3 burn_captions.py RUN/videos/01-what-is-a-sop
  python3 burn_captions.py RUN/videos/01-what-is-a-sop --force --font-size 13
  python3 burn_captions.py RUN/videos/01-what-is-a-sop --name-spoken "The Grad Vault" --name-written TheGradVault
"""
import argparse
import difflib
import json
import os
import re
import shutil
import subprocess
import sys

TIME = re.compile(
    r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})"
)
WORD = re.compile(r"[\w'\u2019-]+")
SENTENCE_END = re.compile(r"[.?!\u2026][\"'\u201d\u2019)\]]*$")

# Style presets in libass script units (ffmpeg renders SRT on a 384x288
# canvas and scales it to the frame). Outline is the caption box's padding.
# Portrait sits higher to clear the controls phone apps draw at the bottom.
# Checked by eye on 1280x720, 720x1280 and 720x720 frames.
PRESETS = {
    "landscape": {"FontSize": 15, "MarginV": 18, "MarginL": 20, "MarginR": 20, "Outline": 4},
    "portrait": {"FontSize": 10, "MarginV": 64, "MarginL": 40, "MarginR": 40, "Outline": 1},
    "square": {"FontSize": 12, "MarginV": 20, "MarginL": 20, "MarginR": 20, "Outline": 2},
}


def box_style(layout, font="Helvetica", **changes):
    """The libass style of a caption: white words on one see-through box.

    BorderStyle 4 draws one box around the whole caption, in BackColour, with
    Shadow as its padding. BorderStyle 3 draws a box for each line, and the
    boxes of a two-line caption overlap in a darker strip."""
    style = dict(PRESETS[layout], **changes)
    style.update(Shadow=style.pop("Outline"), Outline=0, BorderStyle=4, FontName=font,
                 PrimaryColour="&H00FFFFFF", BackColour="&H70000000", Alignment=2)
    return ",".join("%s=%s" % kv for kv in style.items())


def die(msg, code=1):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(code)


def ms(h, m, s, f):
    return ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int(f.ljust(3, "0")[:3])


def fmt(t):
    h, rest = divmod(t, 3600000)
    m, rest = divmod(rest, 60000)
    s, f = divmod(rest, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, f)


def words(text):
    return [w.lower().replace("\u2019", "'") for w in WORD.findall(text)]


def parse_srt(path):
    """Return a list of (start_ms, end_ms, text) tuples."""
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        raw = fh.read().replace("\r\n", "\n").replace("\r", "\n")
    cues = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        lines = [l.strip() for l in block.split("\n") if l.strip()]
        for i, line in enumerate(lines):
            m = TIME.search(line)
            if m:
                g = m.groups()
                text = " ".join(lines[i + 1:]).strip()
                if text:
                    cues.append((ms(*g[:4]), ms(*g[4:]), text))
                break
    return cues


def written_name(cues, spoken, written):
    """Show the brand as it is written ("TheGradVault") where the narration says
    it as it is spoken ("The Grad Vault"). A name split over two cues goes whole
    into the first; a cue left empty is added to the one before."""
    parts = (spoken or "").split()
    if not parts or not written or spoken == written:
        return list(cues)
    cut = "\0"  # stands between two cues while the name is looked for across them
    name = re.compile(r"(?<!\w)" + r"[\s\0]+".join(map(re.escape, parts)) + r"(?!\w)([^\s\0]*)", re.I)
    joined = (" " + cut + " ").join(c[2] for c in cues)
    texts = name.sub(lambda m: written + m.group(1) + cut * m.group(0).count(cut), joined).split(cut)
    out = []
    for (start, end, _), text in zip(cues, texts):
        if text.strip() or not out:
            out.append((start, end, text.strip()))
        else:
            out[-1] = (out[-1][0], end, out[-1][2])
    return out


def merge_tails(cues, min_words, max_chars):
    """Merge sentence tails into the cue before. Tuples only: no shared state."""
    out = []
    for cue in cues:
        if out:
            prev = out[-1]
            joined = prev[2] + " " + cue[2]
            if (len(words(cue[2])) < min_words
                    and not SENTENCE_END.search(prev[2])
                    and len(joined) <= max_chars):
                out[-1] = (prev[0], cue[1], joined)
                continue
        out.append(cue)
    return out


def srt_text(cues):
    parts = []
    for n, (a, b, text) in enumerate(cues, 1):
        parts.append("%d\n%s --> %s\n%s\n" % (n, fmt(a), fmt(b), text))
    return "\n".join(parts)


def probe(path):
    """(width, height, duration) via ffprobe, or None."""
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration",
             "-of", "json", path],
            capture_output=True, text=True, check=True).stdout
        data = json.loads(out)
        st = data["streams"][0]
        return int(st["width"]), int(st["height"]), float(data["format"]["duration"])
    except (subprocess.CalledProcessError, KeyError, IndexError, ValueError):
        return None


def burn_ready():
    """'' when ffmpeg can burn subtitles, else the reason it can't."""
    if not shutil.which("ffmpeg"):
        return "ffmpeg is not installed"
    try:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"],
                             capture_output=True, text=True).stdout
    except OSError as exc:
        return "ffmpeg did not run (%s)" % exc
    if not re.search(r"^\s*\S*\s+subtitles\s", out, re.M):
        return "this ffmpeg has no subtitles filter (built without libass)"
    return ""


def preset_for(dims):
    if not dims:
        return "landscape"
    w, h = dims[0], dims[1]
    if w > h * 1.1:
        return "landscape"
    if h > w * 1.1:
        return "portrait"
    return "square"


def main():
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video_dir", help="the run's videos/NN-<slug>/ folder")
    ap.add_argument("--video", default="video.mp4", help="input video in VIDEO_DIR (default video.mp4)")
    ap.add_argument("--srt", default="captions.srt", help="input captions in VIDEO_DIR (default captions.srt)")
    ap.add_argument("--script", help="script to compare with (default: VIDEO_DIR/script.txt if present)")
    ap.add_argument("--min-words", type=int, default=3,
                    help="a sentence tail shorter than this is merged (default 3)")
    ap.add_argument("--max-chars", type=int, default=70,
                    help="never merge into a cue longer than this (default 70)")
    ap.add_argument("--name-spoken", help='the brand as the voice says it, such as "The Grad Vault"')
    ap.add_argument("--name-written", help="the brand as captions should show it, such as TheGradVault")
    ap.add_argument("--layout", choices=sorted(PRESETS), help="style preset (default: from the video's shape)")
    ap.add_argument("--font", default="Helvetica", help="font name (default Helvetica; fontconfig falls back)")
    ap.add_argument("--font-size", type=int, help="override the preset font size")
    ap.add_argument("--margin-v", type=int, help="override the preset bottom margin")
    ap.add_argument("--no-burn", action="store_true", help="write captions-clean.srt only")
    ap.add_argument("--force", action="store_true", help="overwrite existing outputs")
    ap.add_argument("--dry-run", action="store_true", help="check and report; write nothing")
    args = ap.parse_args()
    if bool(args.name_spoken) != bool(args.name_written):
        ap.error("give --name-spoken and --name-written together")

    vdir = os.path.abspath(args.video_dir)
    video = os.path.join(vdir, args.video)
    srt = os.path.join(vdir, args.srt)
    clean = os.path.join(vdir, "captions-clean.srt")
    target = os.path.join(vdir, "video-captioned.mp4")
    if not os.path.isfile(srt) or os.path.getsize(srt) == 0:
        die("no caption file at %s" % srt)
    if not args.no_burn and (not os.path.isfile(video) or os.path.getsize(video) == 0):
        die("no video at %s" % video)

    cues = parse_srt(srt)
    if not cues:
        die("%s has no cues" % srt)
    said = words(" ".join(c[2] for c in cues))
    named = written_name(cues, args.name_spoken, args.name_written)
    merged = merge_tails(named, args.min_words, args.max_chars)
    before = words(" ".join(c[2] for c in named))
    after = words(" ".join(c[2] for c in merged))
    if before != after:
        die("merging changed the words; nothing written")
    print("cues: %d -> %d (sentence tails merged); words: %d, unchanged%s" % (
        len(cues), len(merged), len(said), "" if said == after else ", with the name written %s" % args.name_written))

    script = args.script or os.path.join(vdir, "script.txt")
    if os.path.isfile(script):
        with open(script, encoding="utf-8") as fh:
            sw = words(fh.read())
        if sw == said:
            print("script: captions match script.txt word for word (%d words)" % len(sw))
        else:
            print("WARN: captions differ from %s:" % os.path.basename(script))
            sm = difflib.SequenceMatcher(a=sw, b=said, autojunk=False)
            for op, a0, a1, b0, b1 in sm.get_opcodes():
                if op != "equal":
                    print("  %s: script %r -> captions %r" % (op, " ".join(sw[a0:a1]), " ".join(said[b0:b1])))
    elif args.script:
        die("no script at %s" % script)
    else:
        print("script: no script.txt here; word check against the script skipped")

    reason = "" if args.no_burn else burn_ready()
    dims = probe(video) if not args.no_burn else None
    layout = args.layout or preset_for(dims)
    changes = {}
    if args.font_size:
        changes["FontSize"] = args.font_size
    if args.margin_v is not None:
        changes["MarginV"] = args.margin_v
    force_style = box_style(layout, args.font, **changes)

    if not args.force:
        for path in [clean] + ([] if args.no_burn or reason else [target]):
            if os.path.exists(path) and not args.dry_run:
                die("%s exists; pass --force to replace it" % os.path.basename(path))

    if args.dry_run:
        print("dry run: would write %s" % clean)
        if args.no_burn:
            pass
        elif reason:
            print("dry run: burn-in not possible here: %s" % reason)
        else:
            print("dry run: would write %s (%s preset, %s)" % (target, layout, force_style))
        return 0

    with open(clean, "w", encoding="utf-8") as fh:
        fh.write(srt_text(merged))
    print("wrote %s" % clean)
    if args.no_burn:
        return 0
    if reason:
        print("BLOCKED: no burn-in: %s. Deliver captions-clean.srt as the caption track." % reason)
        return 2

    partial = os.path.join(vdir, ".video-captioned.partial.mp4")
    vf = "subtitles=captions-clean.srt:force_style='%s'" % force_style
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", os.path.basename(video), "-vf", vf,
           "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
           "-c:a", "copy", "-movflags", "+faststart", os.path.basename(partial)]
    # Run inside VIDEO_DIR so the subtitles filter gets a plain file name
    # (no path escaping).
    res = subprocess.run(cmd, cwd=vdir, capture_output=True, text=True)
    if res.returncode != 0 or not os.path.isfile(partial) or os.path.getsize(partial) == 0:
        if os.path.exists(partial):
            os.remove(partial)
        die("ffmpeg failed: %s" % (res.stderr.strip()[-500:] or "no output"))
    os.replace(partial, target)
    out_dims = probe(target)
    if dims and out_dims:
        drift = abs(out_dims[2] - dims[2])
        print("wrote %s (%dx%d, %.2f s; source %.2f s%s)" % (
            target, out_dims[0], out_dims[1], out_dims[2], dims[2],
            "" if drift < 0.15 else "; WARN: durations differ"))
    else:
        print("wrote %s (not probed: ffprobe missing)" % target)
    print("next: look at a frame mid-cue to check the captions are readable")
    return 0


if __name__ == "__main__":
    sys.exit(main())
