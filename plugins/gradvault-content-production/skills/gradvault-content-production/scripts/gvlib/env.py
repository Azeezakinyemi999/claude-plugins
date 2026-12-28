"""Where the private Python environment lives, how to build it, and what the
machine can do (`gv.py doctor`).

Standard library only: this runs before the environment exists.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

PLUGIN_SLUG = "gradvault-content-production"
SCRIPTS_DIR = Path(__file__).resolve().parent.parent
SKILL_DIR = SCRIPTS_DIR.parent
PLUGIN_DIR = SKILL_DIR.parent.parent
VIDEO_SKILL_DIR = SKILL_DIR.parent / "gradvault-video-production"
REQUIREMENTS = SCRIPTS_DIR / "requirements.txt"
MIN_PY = (3, 10)
STAMP = ".gv-requirements.sha256"


def _usable(value: Optional[str]) -> bool:
    # An unexpanded "${CLAUDE_PLUGIN_DATA}" means the skill is not running as
    # an installed plugin; treat it as unset.
    return bool(value) and "${" not in value


def data_dir() -> Path:
    """Persistent folder for the environment and caches.

    Order: GRADVAULT_DATA_DIR, then CLAUDE_PLUGIN_DATA (installed plugin),
    then ~/.cache/gradvault-content-production (linked skill, development).
    """
    for var in ("GRADVAULT_DATA_DIR", "CLAUDE_PLUGIN_DATA"):
        v = os.environ.get(var)
        if _usable(v):
            return Path(v).expanduser()
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base).expanduser() if _usable(base) else Path.home() / ".cache"
    return root / PLUGIN_SLUG


def venv_dir() -> Path:
    v = os.environ.get("GRADVAULT_VENV")
    return Path(v).expanduser() if _usable(v) else data_dir() / "venv"


def venv_python() -> Path:
    d = venv_dir()
    return d / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def in_venv() -> bool:
    try:
        return Path(sys.prefix).resolve() == venv_dir().resolve()
    except OSError:
        return False


def requirements_hash() -> str:
    import hashlib

    return hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()


def venv_state() -> str:
    """'missing', 'outdated' (requirements changed) or 'ready'."""
    if not venv_python().exists():
        return "missing"
    stamp = venv_dir() / STAMP
    if not stamp.exists() or stamp.read_text().strip() != requirements_hash():
        return "outdated"
    return "ready"


def setup(python: Optional[str] = None, quiet: bool = False) -> int:
    """Create or refresh the environment. Returns a process exit code."""
    py = python or sys.executable
    out = subprocess.run([py, "-c", "import sys;print('%d.%d'%sys.version_info[:2])"],
                         capture_output=True, text=True)
    ver = tuple(int(x) for x in out.stdout.strip().split(".")) if out.returncode == 0 else (0, 0)
    if ver < MIN_PY:
        print(f"ERROR: Python {MIN_PY[0]}.{MIN_PY[1]}+ is needed to build the environment; "
              f"{py} is {'.'.join(map(str, ver)) or 'unusable'}.", file=sys.stderr)
        return 1
    vd = venv_dir()
    if not venv_python().exists():
        print(f"creating environment: {vd}")
        vd.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([py, "-m", "venv", str(vd)])
        if r.returncode:
            print("ERROR: `python -m venv` failed.", file=sys.stderr)
            return 1
    pip = [str(venv_python()), "-m", "pip"]
    flags = ["--disable-pip-version-check"] + (["-q"] if quiet else [])
    print(f"installing pinned packages from {REQUIREMENTS.name}")
    r = subprocess.run(pip + ["install", *flags, "-r", str(REQUIREMENTS)])
    if r.returncode:
        print("ERROR: package install failed; the environment was left as it was.", file=sys.stderr)
        return 1
    (vd / STAMP).write_text(requirements_hash() + "\n")
    print("environment ready")
    return 0


def soffice_path() -> Optional[str]:
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p:
            return p
    for p in ("/Applications/LibreOffice.app/Contents/MacOS/soffice",
              "/opt/homebrew/bin/soffice", "/usr/local/bin/soffice"):
        if Path(p).exists():
            return p
    return None


def _run(cmd: List[str], timeout: int = 20) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def ffmpeg_filters() -> set:
    ff = shutil.which("ffmpeg")
    if not ff:
        return set()
    names = set()
    for line in _run([ff, "-hide_banner", "-filters"]).splitlines():
        parts = line.split()
        if len(parts) >= 3 and len(parts[0]) in (2, 3):
            names.add(parts[1])
    return names


def _venv_packages() -> Dict[str, str]:
    if not venv_python().exists():
        return {}
    code = ("import importlib.metadata as m,json;"
            "print(json.dumps({d.metadata['Name'].lower():d.version for d in m.distributions()}))")
    try:
        return json.loads(_run([str(venv_python()), "-c", code]) or "{}")
    except ValueError:
        return {}


def checks() -> List[Dict[str, str]]:
    """Every capability the skill relies on, with status ok / missing / warn."""
    rows: List[Dict[str, str]] = []

    def add(name: str, ok: bool, detail: str, needed_for: str, level_if_missing: str = "missing") -> None:
        rows.append({"name": name, "status": "ok" if ok else level_if_missing,
                     "detail": detail, "needed_for": needed_for})

    v = sys.version_info
    add("python", v[:2] >= MIN_PY, f"{v.major}.{v.minor}.{v.micro} ({sys.executable})",
        "everything (3.10+; the guard hook runs on 3.8+)")
    state = venv_state()
    add("environment", state == "ready", f"{state}: {venv_dir()}",
        "documents, slides, schemas, tests (run `gv.py doctor --setup`)")
    pkgs = _venv_packages()
    for line in REQUIREMENTS.read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if "==" not in line:
            continue
        name, want = line.split("==", 1)
        have = pkgs.get(name.lower())
        add(f"pkg:{name}", have == want, f"want {want}, have {have or 'none'}", "see requirements.txt")
    ff = shutil.which("ffmpeg")
    filt = ffmpeg_filters()
    add("ffmpeg", bool(ff), ff or "not on PATH", "video composition, caption burn-in")
    for f, why in (("subtitles", "caption burn-in (libass)"), ("xfade", "optional cross-fades"),
                   ("overlay", "picture-in-picture, side-by-side"), ("loudnorm", "audio levels")):
        add(f"ffmpeg:{f}", f in filt, "present" if f in filt else "absent", why)
    add("ffprobe", bool(shutil.which("ffprobe")), shutil.which("ffprobe") or "not on PATH", "video QA")
    so = soffice_path()
    add("libreoffice", bool(so), so or "not found", "DOCX/PPTX previews and slide images for video", "warn")
    for tool, why in (("pdftoppm", "PDF page previews"), ("pdftotext", "PDF text extraction (fallback: pypdf)"),
                      ("dot", "diagrams and flowcharts (Graphviz)")):
        p = shutil.which(tool)
        add(tool, bool(p), p or "not on PATH", why, "warn")
    if platform.system() == "Darwin":
        p = shutil.which("textutil")
        add("textutil", bool(p), p or "not on PATH", ".doc/.rtf/.odt text extraction", "warn")
    return rows


def doctor(as_json: bool = False) -> int:
    rows = checks()
    if as_json:
        print(json.dumps({"data_dir": str(data_dir()), "checks": rows}, indent=2))
    else:
        print(f"data folder: {data_dir()}")
        w = max(len(r["name"]) for r in rows)
        for r in rows:
            print(f"{r['status']:<7} {r['name']:<{w}}  {r['detail']}  [{r['needed_for']}]")
    hard = [r for r in rows if r["status"] == "missing" and r["name"] in ("python", "environment")]
    return 1 if hard else 0
