#!/usr/bin/env python3
"""Make still images to look at: avatar-look previews, and frames of a render.

Part of the gradvault-video-production skill. It writes images only into the
--out folder; use a temporary folder outside the project (preview links are
signed and expire, and the images are only for looking at).

  preview URL [URL ...] --out DIR
      Downloads each HeyGen preview (preview_image_url or preview_video_url
      from list_avatar_looks / get_avatar_look). A video preview is reduced to
      three frames (10%, 50%, 90%). Use it to see a look's clothes, framing
      and background before the user chooses it, and to judge whether that
      background is presentable as it is.

  sheet VIDEO --out DIR [--every 4] [--at 3,22]
      A contact sheet of VIDEO (one frame every --every seconds, 4 across),
      plus full-size frames at the --at times. Use it to check a finished
      render: the presenter matches the chosen look, the background is as
      planned, captions are readable and clear of the watermark.

Prints the image paths, one per line, for the file reader. Only https links
on heygen.ai or heygen.com are fetched unless --any-host is given; downloads
are capped at --max-mb. Needs ffmpeg/ffprobe for video; standard library
otherwise. Exit 0 on success, 1 on error, 2 when a step needs ffmpeg and it
is missing (image previews still work).

Examples:
  OUT=$(mktemp -d)
  python3 frames.py preview "<preview_image_url>" "<preview_video_url>" --out "$OUT"
  python3 frames.py sheet RUN/videos/01-what-is-a-sop/video-captioned.mp4 --out "$OUT" --at 3,22
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request

HOSTS = ("heygen.ai", "heygen.com")
TYPES = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
}


def die(msg, code=1):
    print("ERROR: " + msg, file=sys.stderr)
    sys.exit(code)


def host_ok(url, any_host):
    p = urllib.parse.urlparse(url)
    if p.scheme != "https":
        return False
    if any_host:
        return True
    host = (p.hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in HOSTS)


def duration(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path],
        capture_output=True, text=True)
    try:
        return float(json.loads(out.stdout)["format"]["duration"])
    except (ValueError, KeyError):
        return None


def grab(video, t, dest, width=None):
    vf = ["-vf", "scale=%d:-2" % width] if width else []
    res = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", "%.2f" % t, "-i", video, "-frames:v", "1"] + vf + [dest],
        capture_output=True, text=True)
    return res.returncode == 0 and os.path.isfile(dest) and os.path.getsize(dest) > 0


def fetch(url, dest_base, max_bytes):
    req = urllib.request.Request(url, headers={"User-Agent": "frames.py"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        ctype = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        ext = TYPES.get(ctype)
        if not ext:
            path_ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
            ext = path_ext if path_ext in set(TYPES.values()) else None
        if not ext:
            raise ValueError("not an image or video (Content-Type %r)" % ctype)
        dest = dest_base + ext
        got = 0
        with open(dest, "wb") as fh:
            while True:
                chunk = resp.read(1 << 16)
                if not chunk:
                    break
                got += len(chunk)
                if got > max_bytes:
                    fh.close()
                    os.remove(dest)
                    raise ValueError("larger than the --max-mb cap")
                fh.write(chunk)
    if got == 0:
        os.remove(dest)
        raise ValueError("empty download")
    return dest, ext


def cmd_preview(args):
    os.makedirs(args.out, exist_ok=True)
    have_ff = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    code = 0
    for n, url in enumerate(args.urls, 1):
        if not host_ok(url, args.any_host):
            print("SKIP preview %d: not an https link on %s (use --any-host to allow)" % (n, " or ".join(HOSTS)))
            code = max(code, 1)
            continue
        try:
            path, ext = fetch(url, os.path.join(args.out, "preview-%d" % n), args.max_mb << 20)
        except (OSError, ValueError) as exc:
            print("SKIP preview %d: %s" % (n, exc))
            code = max(code, 1)
            continue
        if ext in (".mp4", ".mov", ".webm"):
            if not have_ff:
                print("NOTE preview %d is a video and ffmpeg is missing: %s" % (n, path))
                code = max(code, 2)
                continue
            d = duration(path) or 0
            for k, frac in enumerate((0.1, 0.5, 0.9), 1):
                dest = os.path.join(args.out, "preview-%d-frame-%d.jpg" % (n, k))
                if grab(path, d * frac, dest, width=960):
                    print(dest)
        else:
            print(path)
    return code


def cmd_sheet(args):
    if not os.path.isfile(args.video):
        die("no video at %s" % args.video)
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        die("ffmpeg and ffprobe are needed for a contact sheet", 2)
    os.makedirs(args.out, exist_ok=True)
    stem = os.path.splitext(os.path.basename(args.video))[0]
    d = duration(args.video)
    if not d:
        die("could not read the duration of %s" % args.video)
    count = max(1, int(d // args.every) + 1)
    rows = max(1, math.ceil(count / 4))
    sheet = os.path.join(args.out, "%s-sheet.jpg" % stem)
    res = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", args.video, "-vf",
         "fps=1/%g,scale=320:-2,tile=4x%d" % (args.every, rows), "-frames:v", "1", sheet],
        capture_output=True, text=True)
    if res.returncode == 0 and os.path.isfile(sheet):
        print(sheet)
    else:
        die("ffmpeg failed: %s" % res.stderr.strip()[-300:])
    for t in [x for x in (args.at or "").split(",") if x.strip()]:
        try:
            sec = float(t)
        except ValueError:
            die("--at takes seconds, e.g. 3,22")
        if sec >= d:
            print("SKIP frame at %s s: the video is %.1f s long" % (t, d))
            continue
        dest = os.path.join(args.out, "%s-at-%s.jpg" % (stem, t.strip().replace(".", "_")))
        if grab(args.video, sec, dest):
            print(dest)
    return 0


def main():
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n\n")[0],
        epilog=__doc__.split("\n\n", 1)[1],
        formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("preview", help="download look previews and turn video previews into frames")
    p.add_argument("urls", nargs="+", help="preview_image_url / preview_video_url values")
    p.add_argument("--out", required=True, help="folder for the images (use a temp folder)")
    p.add_argument("--any-host", action="store_true", help="allow https links outside heygen.ai/heygen.com")
    p.add_argument("--max-mb", type=int, default=150, help="download cap per file (default 150)")
    s = sub.add_parser("sheet", help="contact sheet and frames of a rendered video")
    s.add_argument("video")
    s.add_argument("--out", required=True, help="folder for the images (use a temp folder)")
    s.add_argument("--every", type=float, default=4.0, help="seconds between sheet frames (default 4)")
    s.add_argument("--at", help="comma-separated seconds for full-size frames, e.g. 3,22")
    args = ap.parse_args()
    if args.cmd == "sheet" and args.every <= 0:
        die("--every must be above 0")
    return cmd_preview(args) if args.cmd == "preview" else cmd_sheet(args)


if __name__ == "__main__":
    sys.exit(main())
