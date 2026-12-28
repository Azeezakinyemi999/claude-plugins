"""Workspace preferences: `gradvault.toml` merged over defaults, then checked.

Preferences only. Workflow state (phase, approvals, versions) lives in
`.gradvault/*.json`, never here, so editing this file cannot authorise
spending.
"""
from __future__ import annotations

import copy
import datetime as dt
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import tomllib  # Python 3.11+
except ImportError:  # pragma: no cover
    tomllib = None  # type: ignore

from .env import SKILL_DIR

EXAMPLE = SKILL_DIR / "assets" / "gradvault.example.toml"
SCHEMA = SKILL_DIR / "schemas" / "config.schema.json"

DEFAULTS: Dict[str, Any] = {
    "schema_version": 1,
    "workspace": {"name": "TheGradVault"},
    "brand": {
        "name_written": "TheGradVault",
        "name_spoken": "The Grad Vault",
        "organisation": "",
        "creator": "",
        "primary": "#203d63",
        "background": "#f7f4f0",
        "accent": "#f7ecd8",
        "text": "#1f2328",
        "muted": "#5b6470",
        "heading_font": "Helvetica",
        "body_font": "Helvetica",
        "logo": "",
        "logo_text": "",
        "footer": "TheGradVault",
        "ai_disclosure": "",
    },
    "audience": {
        "default": "Prospective and current graduate students",
        "reading_level": "plain English",
    },
    "languages": {"default": "en", "enabled": ["en"], "review_required": True, "reviewers": {}},
    "documents": {
        "page_size": "A4",
        "kinds": ["guide", "handbook", "checklist", "worksheet", "faq", "reference", "template"],
        "include_sources_appendix": True,
        "pdf_engine": "auto",
    },
    "slides": {"aspect": "16:9", "max_bullets": 5, "max_words_per_bullet": 12, "speaker_notes": True},
    "watermark": {
        "documents": True,
        "slides": True,
        "videos": True,
        "not_on": ["template"],
        "strength": 0.13,
        "video_corner": "top-right",
        "video_width": 0.092,
        "video_plate": "#fafbfd",
    },
    "assessments": {"kinds": ["mcq", "true_false", "short_answer", "scenario", "reflection"],
                    "items_per_objective": 2},
    "visibility": {
        "automatic": True,
        "folder": "Ready to post",
        "folders": [],
        "leave": [],
        "since": "",
        "name": "Lesson {module}-{number} - {title}",
        "networks": ["youtube", "instagram", "tiktok", "linkedin", "pinterest"],
        "website": "",
        "channel": "",
        "playlists": {},
        "category": "Education",
        "hashtag": "",
        "tags": [],
        "highlight": "#ffc233",
        "social": {"folder": "Social media", "pages": {}, "first_week": "", "others": "The other videos"},
    },
    "video": {
        "provider": "heygen",
        "avatar_look_id": "",
        "avatar_type": "",
        "motion_reference_look_id": "",
        "voice_id": "",
        "voice_engine": "heygen_voice",
        "voice_model": "heygen-voice-1",
        "expressiveness": 0.5,
        "motion_expressiveness": "default",
        "aspect": "16:9",
        "resolution": "720p",
        "fit": "cover",
        "captions": "local",
        "composition": "local",
        "presenter": "ends",
        "max_seconds": 60,
        "speaking_wpm": 144,
        "profile": "",
    },
    "spend": {"plan": "free", "max_videos_per_run": 1, "max_paid_calls_per_session": 3},
}

PHASES = ["development", "onboarding", "gathering", "readiness", "production"]
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
LANG = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")


class ConfigError(ValueError):
    pass


def deep_merge(base: Dict[str, Any], over: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def parse_toml(text: str) -> Dict[str, Any]:
    if tomllib is None:  # pragma: no cover
        raise ConfigError("Python 3.11+ is needed to read gradvault.toml (tomllib)")
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"gradvault.toml is not valid TOML: {e}") from None


def session_limit(text: str, default: int) -> int:
    """spend.max_paid_calls_per_session read without a TOML parser, for the
    guard hook on Python older than 3.11 (a Mac's own Python is 3.9). Raises
    ConfigError for anything but one plain whole number, so the hook refuses
    instead of guessing."""
    key, table, found = "max_paid_calls_per_session", "", []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            continue
        head = re.match(r"^\[([^\[\]]+)\]\s*(#.*)?$", s)
        if head:
            table = head.group(1).strip()
        elif key in s.split("#")[0]:
            m = re.match(r"^(spend\s*\.\s*)?" + key + r"\s*=\s*(\d+)\s*(#.*)?$", s)
            if not m or table != ("" if m.group(1) else "spend"):
                raise ConfigError(f"cannot read spend.{key} in gradvault.toml: {s!r}")
            found.append(int(m.group(2)))
    if len(found) > 1:
        raise ConfigError(f"spend.{key} is set more than once in gradvault.toml")
    return found[0] if found else default


def problems(cfg: Dict[str, Any]) -> List[str]:
    """Checks the JSON schema cannot express (or that must work without it)."""
    out: List[str] = []
    if "phase" in cfg:
        out.append("`phase` is not a setting: the phase is changed with `gv.py phase set`, which records who approved it")
    for key in ("primary", "background", "accent", "text", "muted"):
        val = cfg["brand"].get(key, "")
        if not HEX.match(str(val)):
            out.append(f"brand.{key} must be a #RRGGBB colour, got {val!r}")
    langs = cfg["languages"]
    for code in [langs["default"], *langs["enabled"]]:
        if not LANG.match(str(code)):
            out.append(f"languages: {code!r} is not a language code like 'en' or 'pt-BR'")
    if langs["default"] not in langs["enabled"]:
        out.append(f"languages.default {langs['default']!r} must also be in languages.enabled")
    if langs.get("review_required") is not True:
        out.append("languages.review_required cannot be turned off: every non-default language needs a fluent reviewer")
    out += _register_problems(langs)
    v = cfg["video"]
    if v["captions"] not in ("local", "provider"):
        out.append("video.captions must be 'local' or 'provider'")
    if v["composition"] not in ("local", "native"):
        out.append("video.composition must be 'local' or 'native'")
    if v["presenter"] not in ("ends", "throughout"):
        out.append("video.presenter must be 'ends' (seen at the beginning and the end) or 'throughout'")
    if v["aspect"] not in ("16:9", "9:16", "1:1", "4:5"):
        out.append("video.aspect must be one of 16:9, 9:16, 1:1, 4:5")
    if v["resolution"] not in ("720p", "1080p", "4k"):
        out.append("video.resolution must be 720p, 1080p or 4k")
    if not (0 <= float(v["expressiveness"]) <= 1):
        out.append("video.expressiveness must be between 0 and 1")
    s = cfg["spend"]
    if int(s["max_videos_per_run"]) < 0 or int(s["max_paid_calls_per_session"]) < 0:
        out.append("spend limits cannot be negative")
    if cfg["documents"]["pdf_engine"] not in ("auto", "reportlab", "libreoffice"):
        out.append("documents.pdf_engine must be auto, reportlab or libreoffice")
    if cfg["documents"]["page_size"] not in ("A4", "Letter"):
        out.append("documents.page_size must be A4 or Letter")
    if cfg["slides"]["aspect"] not in ("16:9", "4:3"):
        out.append("slides.aspect must be 16:9 or 4:3")
    w = cfg["watermark"]
    if w["video_plate"] and not HEX.match(str(w["video_plate"])):
        out.append(f"watermark.video_plate must be a #RRGGBB colour, or empty for none, got {w['video_plate']!r}")
    return out + _visibility_problems(cfg["visibility"])


# The pages a visibility pack can write for. visibility.NETWORKS knows what each one allows.
VISIBILITY_NETWORKS = ("youtube", "community", "instagram", "tiktok", "facebook", "linkedin", "x", "threads", "whatsapp",
                       "pinterest", "reddit", "bluesky")
# The pages that can get a folder with everything to post (social.USES says what each one takes).
SOCIAL_PAGES = ("youtube", "linkedin", "threads", "x", "instagram", "tiktok", "whatsapp", "facebook", "community")
INVITE = re.compile(r"chat\.whatsapp\.com|t\.me/(?:\+|joinchat)|discord\.gg|discord\.com/invite", re.I)


def _visibility_problems(v: Dict[str, Any]) -> List[str]:
    out: List[str] = []
    for n in v["networks"]:
        if n not in VISIBILITY_NETWORKS:
            out.append(f"visibility.networks: {n!r} is not one of {', '.join(VISIBILITY_NETWORKS)}")
    if not HEX.match(str(v["highlight"])):
        out.append(f"visibility.highlight must be a #RRGGBB colour, got {v['highlight']!r}")
    if v["hashtag"] and not re.fullmatch(r"#\w+", v["hashtag"]):
        out.append(f"visibility.hashtag must be one word that starts with #, got {v['hashtag']!r}")
    links = [("website", v["website"]), ("channel", v["channel"]), *((f"playlists.{k}", u) for k, u in v["playlists"].items())]
    for key, url in links:
        if url and not re.fullmatch(r"https://[^\s<>\"]+", str(url)):
            out.append(f"visibility.{key} must be an address that starts with https://, got {url!r}")
        elif url and INVITE.search(str(url)):
            out.append(f"visibility.{key} is a private invite; texts for the public must not carry it")
    for f in [v["folder"], *v["folders"]]:
        if not str(f).strip() or Path(f).is_absolute() or ".." in Path(f).parts or str(f).startswith("~"):
            out.append(f"visibility: {f!r} must be a folder inside the workspace, such as \"Ready to post\"")
    if v["since"] and since(v["since"]) is None:
        out.append(f"visibility.since must be a day such as \"2027-01-31\", or \"2027-01-31 18:30\", got {v['since']!r}")
    s = v["social"]
    if not str(s["folder"]).strip() or Path(s["folder"]).is_absolute() or ".." in Path(s["folder"]).parts or str(s["folder"]).startswith("~"):
        out.append(f"visibility.social.folder: {s['folder']!r} must be a folder inside the workspace, such as \"Social media\"")
    for n, name in s["pages"].items():
        if n not in SOCIAL_PAGES:
            out.append(f"visibility.social.pages: {n!r} is not one of {', '.join(SOCIAL_PAGES)}")
        if not str(name).strip(" .") or re.search(r"[\\/:*?\"<>|]", str(name)):
            out.append(f"visibility.social.pages: {name!r} can't be the name of a folder")
    if len({str(x).lower() for x in s["pages"].values()}) < len(s["pages"]):
        out.append("visibility.social.pages: two pages have the same folder")
    if s["first_week"] and not _monday(s["first_week"]):
        out.append(f"visibility.social.first_week must be a Monday such as \"2027-01-04\", got {s['first_week']!r}")
    holes = set(re.findall(r"\{([^{}]*)\}", v["name"]))
    if "title" not in holes or holes - {"lesson", "module", "number", "title"}:
        out.append("visibility.name needs {title}, and may use {lesson}, {module} and {number}")
    return out


def _monday(text: str) -> bool:
    try:
        return dt.date.fromisoformat(str(text)).weekday() == 0
    except ValueError:
        return False


def since(text: str) -> Optional[dt.datetime]:
    """visibility.since as local time: a day (its start), or a day and a time.
    None when it is neither."""
    for form in ("%Y-%m-%d", "%Y-%m-%d %H:%M"):
        try:
            return dt.datetime.strptime(text.strip(), form)
        except ValueError:
            continue
    return None


def _register_problems(langs: Dict[str, Any]) -> List[str]:
    """languages.reviewers: per language, the fluent people the user named.
    When a language has a register, only those names can approve."""
    from .glossary import name_problem

    out: List[str] = []
    regs = langs.get("reviewers") or {}
    if not isinstance(regs, dict):
        return ["languages.reviewers must be a table of language = [names]"]
    for code, names in regs.items():
        if not LANG.match(str(code)):
            out.append(f"languages.reviewers: {code!r} is not a language code like 'fr' or 'pt-BR'")
        if code == langs["default"]:
            out.append(f"languages.reviewers.{code}: the source language has no fluent review")
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            out.append(f"languages.reviewers.{code} must be a list of names")
            continue
        for n in names:
            why = name_problem(n)
            if why:
                out.append(f"languages.reviewers.{code}: {why}")
    return out


def schema_problems(cfg: Dict[str, Any]) -> List[str]:
    try:
        import jsonschema  # venv only
    except ImportError:
        return []
    import json

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    v = jsonschema.Draft202012Validator(schema)
    return [f"{'.'.join(map(str, e.absolute_path)) or '(top)'}: {e.message}" for e in v.iter_errors(cfg)]


def load(path: Path) -> Dict[str, Any]:
    from . import watermark

    path = Path(path)
    raw = parse_toml(path.read_text(encoding="utf-8"))
    cfg = deep_merge(DEFAULTS, raw)
    errs = schema_problems(cfg) + problems(cfg) + watermark.file_problems(cfg, path.parent)
    if errs:
        raise ConfigError("gradvault.toml has problems:\n  - " + "\n  - ".join(errs))
    return watermark.attach(cfg, path.parent)
