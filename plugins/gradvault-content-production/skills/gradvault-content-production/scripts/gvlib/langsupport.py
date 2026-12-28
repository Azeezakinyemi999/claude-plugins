"""What HeyGen could do per language when last checked
(assets/heygen-languages.json, from the read-only tools
get_video_voice_capabilities and list_video_translation_languages), and
which writing system and direction a language uses.

Nothing here is a live answer: `checked` says when the file was made, and
the workflow re-checks with the read-only tools before relying on a row.
"""
from __future__ import annotations

import functools
import json
import re
import shutil
import subprocess
from typing import Any, Dict, Optional

from .env import SKILL_DIR

RTL = {"ar", "he", "fa", "ur", "ps", "sd", "ug", "yi", "dv"}
SCRIPTS = {
    "Arabic": ({"ar", "fa", "ur", "ps", "sd", "ug"}, r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]"),
    "Hebrew": ({"he", "yi"}, r"[\u0590-\u05ff]"),
    "Devanagari": ({"hi", "mr", "ne", "sa"}, r"[\u0900-\u097f]"),
    "Bengali": ({"bn", "as"}, r"[\u0980-\u09ff]"),
    "Tamil": ({"ta"}, r"[\u0b80-\u0bff]"),
    "Thai": ({"th"}, r"[\u0e00-\u0e7f]"),
    "Cyrillic": ({"ru", "uk", "bg", "be", "mk", "sr", "kk", "ky", "mn"}, r"[\u0400-\u04ff]"),
    "Greek": ({"el"}, r"[\u0370-\u03ff\u1f00-\u1fff]"),
    "Han": ({"zh"}, r"[\u4e00-\u9fff\u3400-\u4dbf]"),
    "Japanese": ({"ja"}, r"[\u3040-\u30ff\u4e00-\u9fff]"),
    "Hangul": ({"ko"}, r"[\uac00-\ud7af\u1100-\u11ff]"),
    "Ethiopic": ({"am", "ti"}, r"[\u1200-\u137f]"),
}
LATIN = re.compile(r"[A-Za-z\u00c0-\u024f\u1e00-\u1eff]")


@functools.lru_cache(maxsize=1)
def data() -> Dict[str, Any]:
    return json.loads((SKILL_DIR / "assets" / "heygen-languages.json").read_text(encoding="utf-8"))


def name_of(lang: str) -> str:
    """A language's English name ("French"), or its code when unknown."""
    d = data()["dubbing"]
    by_base = (d.get("name_languages") or {}).get("by_base") or {}
    return d["available_on_current_plan"].get(base(lang)) or next((n for n, c in by_base.items() if c == base(lang)), lang)


def base(lang: str) -> str:
    return lang.split("-")[0].lower()


def script_of(lang: str) -> str:
    b = base(lang)
    for name, (langs, _) in SCRIPTS.items():
        if b in langs:
            return name
    return "Latin"


def script_share(lang: str, text: str) -> Optional[float]:
    """Share of the letters in `text` written in the language's script
    (None when there are too few letters to judge)."""
    name = script_of(lang)
    pat = LATIN if name == "Latin" else re.compile(SCRIPTS[name][1])
    letters = [ch for ch in text if ch.isalpha()]
    if len(letters) < 12:
        return None
    return sum(1 for ch in letters if pat.match(ch)) / len(letters)


def voice(lang: str, engine: str = "heygen_voice") -> Dict[str, Any]:
    """Can the configured voice engine speak `lang` in an avatar render?

    Only `heygen_voice` speaks with the user's own cloned voice (`own_voice`).
    Another engine HeyGen lists for the language may speak it, but whether
    it sounds like the user is unverified, so using one is the user's choice
    and never counts as their own voice."""
    d = data()["voice_engines"]
    engines = d["all"].get(base(lang))
    supported = engine in (engines or []) or (engine == "heygen_voice" and base(lang) in d["heygen_voice"])
    own = engine == "heygen_voice" and supported
    return {"language": lang, "engine": engine, "supported": supported, "own_voice": own,
            "unverified": supported and not own,
            "listed": engines is not None, "other_engines": [e for e in (engines or []) if e != engine],
            "checked": data()["checked"]}


def dubbing(lang: str, name: Optional[str] = None) -> Dict[str, Any]:
    """Is `lang` (or HeyGen's exact language `name`) a dubbing target on the
    plan HeyGen reported, and under what name? `matches` says whether the
    name belongs to `lang` at all (a French name for --lang yo does not)."""
    d = data()["dubbing"]
    plan = d["available_on_current_plan"]
    if name:
        known = name in d["all_names"]
        on_plan = name in plan.values()
        code = name_language(name)
        return {"language": lang, "name": name, "known": known, "on_plan": on_plan, "name_language": code,
                "matches": code is not None and same_language(lang, code), "checked": data()["checked"]}
    nm = plan.get(lang) or plan.get(base(lang))
    return {"language": lang, "name": nm, "known": nm is not None, "on_plan": nm is not None,
            "name_language": base(lang) if nm else None, "matches": nm is not None, "checked": data()["checked"]}


# a code that stands for a group of languages HeyGen names separately
MACRO = {"zh": {"zh", "cmn", "yue", "wuu"}, "no": {"no", "nb", "nn"}, "nb": {"nb", "no"}, "fil": {"fil", "tl"},
         "tl": {"tl", "fil"}}


def name_language(name: str) -> Optional[str]:
    """The language code a HeyGen dubbing name belongs to, or None."""
    t = data()["dubbing"].get("name_languages") or {}
    return (t.get("by_name") or {}).get(name) or (t.get("by_base") or {}).get(name.split(" (")[0])


def same_language(lang: str, code: str) -> bool:
    b = base(lang)
    return code == b or code in MACRO.get(b, set())


def fonts(lang: str) -> Optional[bool]:
    """Does this machine have a font for the language (fontconfig), or None
    when it cannot tell."""
    if not shutil.which("fc-list"):
        return None
    try:
        out = subprocess.run(["fc-list", f":lang={base(lang)}", "family"], capture_output=True, text=True,
                             timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(out.strip())


def summary(lang: str, engine: str = "heygen_voice") -> Dict[str, Any]:
    v, d = voice(lang, engine), dubbing(lang)
    routes = ["documents, slides and assessments (translated by Claude, reviewed by a fluent person)",
              "translated captions on the English video"]
    if v["own_voice"]:
        routes.append(f"a new avatar render narrated in {lang} with your voice ({engine})")
    elif v["unverified"]:
        routes.append(f"a new avatar render narrated in {lang} with the {engine} engine: NOT verified to sound "
                      "like your voice; only if the user chooses it after hearing a sample")
    if d["on_plan"]:
        routes.append(f"dubbing a finished presenter video into {d['name']} (HeyGen writes the translation)")
    others = [e for e in v["other_engines"] if e != "heygen_voice"]
    return {"language": lang, "script": script_of(lang), "rtl": base(lang) in RTL, "voice": v, "dubbing": d,
            "routes": routes, "unverified_engines": others, "checked": data()["checked"]}
