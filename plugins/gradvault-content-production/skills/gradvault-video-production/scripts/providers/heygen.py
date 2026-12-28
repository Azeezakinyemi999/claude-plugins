#!/usr/bin/env python3
"""HeyGen request builders: the one place payloads are made.

Each builder returns {"tool": <MCP tool name>, "input": {...}}, the request
file format `ledger.py approve --request` binds the user's yes to. The guard
hook then lets exactly that input through once. Nothing here calls HeyGen.

Builders:
  avatar       create_video_from_avatar: one presenter video (the single-video
               workflow, and the render behind a locally composed video)
  speech       create_speech_without_player: the user's own voice as sound,
               with the time of every word (the middle of a video whose
               presenter is seen only at the beginning and the end)
  studio       create_video_from_studio: native multi-scene (whole-frame
               scenes, hard cuts) from a storyboard and uploaded asset ids
  translation  create_video_translation: dub a finished video

`check(request)` refuses local paths, placeholder or empty ids, video titles
that do not start with a ledger job key, and settings the API does not accept.

CLI (writes a request file; -h on each command):
  heygen.py avatar --script script.txt --title "gv-xxxxxxxx Short title" \\
      --look ID --voice ID [--aspect 16:9] [--resolution 720p] ... --out request.json
  heygen.py speech --script script.txt --title "Short title" --voice ID [--language en] --out "voice request.json"
  heygen.py check request.json

Standard library only, Python 3.8+.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from typing import Any, Dict, Iterable, List, Mapping, Optional

ASPECTS = {"16:9", "9:16", "1:1", "4:5", "5:4"}
RESOLUTIONS = {"720p", "1080p", "4k"}
AVATAR_ENGINES = {"heygen-avatar-6-turbo", "heygen-avatar-6"}
KEY = re.compile(r"^gv-[0-9a-f]{8} \S")
LOCAL = re.compile(r"^(file:|/|~|\.{1,2}/|sandbox:|[A-Za-z]:\\)|/mnt/data")
PLACEHOLDER = re.compile(r"(PLACEHOLDER|<[^>]*>|\bTODO\b|^x+$|^demo-)", re.I)

# create_speech_without_player, from its own description (2026-12-27)
SPEECH_CHARACTERS = 10000
SPEECH_LANGUAGES = set("ar be bg ca cs da de el en es fa fi fr he hi hr hu id it ja ko mk ms nl pl pt ro ru sk sl sr sv "
                       "ta th tl tr uk vi zh".split())
SPEECH_CODES = {"fil": "tl", "cmn": "zh", "iw": "he", "in": "id"}

AVATAR_DEFAULTS = {
    "voice_engine": "heygen_voice", "voice_model": "heygen-voice-1", "expressiveness": 0.5,
    "motion_expressiveness": "default", "aspect": "16:9", "resolution": "720p", "fit": "cover",
    "captions": "sidecar", "avatar_engine": None, "motion_reference_look_id": None,
    "background_color": None, "remove_background": False,
}


class RequestError(ValueError):
    pass


def _engine_settings(s: Mapping[str, Any]) -> Dict[str, Any]:
    es: Dict[str, Any] = {"engine_type": s["voice_engine"]}
    if s["voice_engine"] in ("heygen_voice", "orca"):
        if s.get("voice_model"):
            es["model"] = s["voice_model"]
        if s.get("expressiveness") is not None:
            es["expressiveness"] = float(s["expressiveness"])
    elif s.get("voice_model"):
        es["model"] = s["voice_model"]
    return es


def _caption(mode: str) -> Dict[str, Any]:
    """sidecar: an SRT only (captions are burned locally); provider: HeyGen burns them too."""
    if mode not in ("sidecar", "provider"):
        raise RequestError(f"captions must be sidecar or provider, not {mode!r}")
    return {"file_format": "srt", **({"style": "default"} if mode == "provider" else {})}


def settings(**over: Any) -> Dict[str, Any]:
    s = dict(AVATAR_DEFAULTS)
    s.update({k: v for k, v in over.items() if v is not None})
    return s


def avatar(script: str, title: str, look: str, voice: str, **over: Any) -> Dict[str, Any]:
    """create_video_from_avatar, as the single-video workflow sends it."""
    s = settings(**over)
    inp: Dict[str, Any] = {
        "avatarId": look, "voiceId": voice, "script": script,
        "voiceSettings": {"engine_settings": _engine_settings(s)},
        "caption": _caption(s["captions"]),
        "aspectRatio": s["aspect"], "resolution": s["resolution"], "fit": s["fit"],
    }
    if s.get("remove_background"):
        inp["removeBackground"] = True
    if s.get("background_color"):
        inp["background"] = {"type": "color", "value": s["background_color"]}
    if s.get("avatar_engine") or s.get("motion_reference_look_id"):
        eng: Dict[str, Any] = {"type": s.get("avatar_engine") or "heygen-avatar-6-turbo"}
        if s.get("motion_reference_look_id"):
            eng["reference_look_id"] = s["motion_reference_look_id"]
        inp["engine"] = eng
    inp["motionExpressiveness"] = s["motion_expressiveness"]
    inp["title"] = title
    req = {"tool": "create_video_from_avatar", "input": inp}
    check(req)
    return req


def speech(text: str, voice: str, title: str, language: Optional[str] = None,
           expressiveness: Optional[float] = None) -> Dict[str, Any]:
    """create_speech_without_player: these words in the user's own voice, as
    sound only, with the time of every word. No model is named (HeyGen picks
    the plan's), and `language` is the base code ("pt" for pt-BR)."""
    inp: Dict[str, Any] = {"voiceId": voice, "text": text, "withTimestamps": True, "title": title}
    if language:
        base = language.split("-")[0].lower()
        inp["language"] = SPEECH_CODES.get(base, base)
    if expressiveness is not None:
        inp["expressivenessBoost"] = float(expressiveness)
    req = {"tool": "create_speech_without_player", "input": inp}
    check(req)
    return req


def _asset(ref: Mapping[str, Any]) -> Dict[str, Any]:
    if ref.get("asset_id"):
        return {"type": "asset_id", "asset_id": ref["asset_id"]}
    if ref.get("url"):
        return {"type": "url", "url": ref["url"]}
    raise RequestError("a scene's media needs an uploaded asset_id or a public https URL")


def studio(scenes: Iterable[Mapping[str, Any]], title: str, look: str, voice: str,
           assets: Mapping[str, Mapping[str, Any]], **over: Any) -> Dict[str, Any]:
    """create_video_from_studio from storyboard scenes (layouts 1, 3, 5, 6, 7).

    `assets` maps a scene id to {"asset_id": ...} (or {"url": ...}) for its
    slide, diagram, card or recording; each must be uploaded first, and each
    upload is its own approved call."""
    s = settings(**over)
    vs = {"engine_settings": _engine_settings(s)}
    out: List[Dict[str, Any]] = []
    for sc in scenes:
        lay, sid = int(sc["layout"]), sc["id"]
        text = (sc.get("narration") or "").strip()
        vis = sc["visual"]
        if lay in (2, 4) or sc.get("avatar"):
            raise RequestError(f"{sid}: layout {lay} needs local composition (no side-by-side or "
                               "picture-in-picture in HeyGen studio scenes)")
        if lay == 1:
            inp: Dict[str, Any] = {"type": "avatar", "avatar_id": look, "script": text, "voice_id": voice,
                                   "voice_settings": vs}
            if s.get("avatar_engine") or s.get("motion_reference_look_id"):
                eng = {"type": s.get("avatar_engine") or "heygen-avatar-6-turbo",
                       "motion_expressiveness": s["motion_expressiveness"]}
                if s.get("motion_reference_look_id"):
                    eng["reference_look_id"] = s["motion_reference_look_id"]
                inp["engine"] = eng
            if s.get("background_color"):
                inp["background"] = {"type": "color", "color": s["background_color"]}
            out.append({"type": "avatar_video", "input": inp})
        elif lay in (3, 5, 6):
            scene: Dict[str, Any] = {"type": "image", "source": _asset(assets.get(sid, {}))}
            if text:
                scene.update(script=text, voice_id=voice, voice_settings=vs)
            else:
                scene["duration"] = float(sc.get("hold_seconds") or 3.0)
            out.append(scene)
        elif lay == 7:
            rec = vis.get("recording") or {}
            scene = {"type": "video", "source": _asset(assets.get(sid, {}))}
            if rec.get("audio") == "own":
                pass
            else:
                scene.update(script=text, voice_id=voice, voice_settings=vs,
                             playback={"mode": {"loop": "loop", "trim": "fit_to_scene"}.get(rec.get("fit"), "freeze"),
                                       "mute": True})
            out.append(scene)
        else:
            raise RequestError(f"{sid}: unknown layout {lay}")
    inp = {"scenes": out, "aspectRatio": s["aspect"], "resolution": s["resolution"],
           "caption": _caption(s["captions"]), "title": title}
    req = {"tool": "create_video_from_studio", "input": inp}
    check(req)
    return req


def translation(video: Mapping[str, Any], languages: List[str], title: str, mode: str = "speed",
                glossary_id: Optional[str] = None) -> Dict[str, Any]:
    """create_video_translation: dub a finished video (your voice, lip-sync)."""
    if mode not in ("speed", "precision"):
        raise RequestError("mode must be speed or precision")
    inp: Dict[str, Any] = {"video": _asset(video), "outputLanguages": list(languages), "title": title,
                           "mode": mode}
    if glossary_id:
        inp["brandGlossaryId"] = glossary_id
    req = {"tool": "create_video_translation", "input": inp}
    check(req)
    return req


# ---------------------------------------------------------------- checks

def _strings(x: Any, path: str = ""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield from _strings(v, f"{path}.{k}" if path else k)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _strings(v, f"{path}[{i}]")
    elif isinstance(x, str):
        yield path, x


def _id_ok(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip()) and not PLACEHOLDER.search(v)


def problems(req: Mapping[str, Any], allow_placeholders: bool = False) -> List[str]:
    out: List[str] = []
    tool, inp = req.get("tool", ""), req.get("input")
    if tool not in ("create_video_from_avatar", "create_video_from_studio", "create_video_translation",
                    "create_speech_without_player"):
        return [f"unknown tool {tool!r}"]
    if not isinstance(inp, dict):
        return ["input must be an object"]
    if tool == "create_speech_without_player":
        return _speech_problems(inp, allow_placeholders)
    if not KEY.match(str(inp.get("title", ""))):
        out.append("title must start with the ledger job key: 'gv-xxxxxxxx <2-5 words>'")
    for p, v in _strings(inp):
        last = p.rsplit(".", 1)[-1]
        if last in ("url",) and not v.startswith("https://"):
            out.append(f"{p}: media must be a public https URL or an uploaded asset id, not {v[:40]!r}")
        elif last not in ("script", "title") and LOCAL.search(v):
            out.append(f"{p}: local or sandbox paths are never sent ({v[:40]!r})")
    ids = []
    if tool == "create_video_from_avatar":
        ids = [("avatarId", inp.get("avatarId")), ("voiceId", inp.get("voiceId"))]
        if not str(inp.get("script", "")).strip():
            out.append("script is empty")
        if inp.get("aspectRatio") not in ASPECTS:
            out.append(f"aspectRatio {inp.get('aspectRatio')!r} is not one HeyGen takes")
        if inp.get("resolution") not in RESOLUTIONS:
            out.append(f"resolution {inp.get('resolution')!r} is not one HeyGen takes")
        eng = (inp.get("engine") or {}).get("type")
        if eng and eng not in AVATAR_ENGINES:
            out.append(f"engine {eng!r} is not an Avatar 6 engine")
    elif tool == "create_video_from_studio":
        sc = inp.get("scenes") or []
        if not 1 <= len(sc) <= 50:
            out.append("a studio video has 1 to 50 scenes")
        for i, s in enumerate(sc):
            if s.get("type") == "avatar_video":
                ids += [(f"scenes[{i}].avatar_id", s["input"].get("avatar_id")),
                        (f"scenes[{i}].voice_id", s["input"].get("voice_id"))]
            elif s.get("type") == "image":
                narrated, silent = bool(s.get("script")), s.get("duration") is not None
                if narrated == silent:
                    out.append(f"scenes[{i}]: an image scene is either narrated or held for a duration")
                if narrated:
                    ids.append((f"scenes[{i}].voice_id", s.get("voice_id")))
            elif s.get("type") == "video":
                if s.get("script"):
                    ids.append((f"scenes[{i}].voice_id", s.get("voice_id")))
            else:
                out.append(f"scenes[{i}]: unknown scene type {s.get('type')!r}")
            src = s.get("source") or {}
            if src.get("type") == "asset_id":
                ids.append((f"scenes[{i}].source.asset_id", src.get("asset_id")))
    else:
        if not inp.get("outputLanguages"):
            out.append("outputLanguages is empty")
        v = inp.get("video") or {}
        if v.get("type") == "asset_id":
            ids.append(("video.asset_id", v.get("asset_id")))
    if not allow_placeholders:
        for name, v in ids:
            if not _id_ok(v):
                out.append(f"{name} is empty or a placeholder ({v!r})")
    return out


def _speech_problems(inp: Mapping[str, Any], allow_placeholders: bool) -> List[str]:
    """A voice recording is not a ledger job, so its title carries no key: the
    approval is bound to these exact words and this voice."""
    out: List[str] = []
    text = str(inp.get("text") or "")
    if not text.strip():
        out.append("text is empty")
    if len(text) > SPEECH_CHARACTERS:
        out.append(f"text has {len(text)} characters; one call takes {SPEECH_CHARACTERS}")
    if re.search(r"\[[^\]]*\]|<[^>]*>", text):
        out.append("text has [brackets] or <marks>: the voice would act on them, or leave them out")
    if inp.get("withTimestamps") is not True:
        out.append("withTimestamps must be true: the scenes and captions are timed by the words")
    if inp.get("language") and inp["language"] not in SPEECH_LANGUAGES:
        out.append(f"language {inp['language']!r} is not one HeyGen's speech tool takes")
    boost = inp.get("expressivenessBoost")
    if boost is not None and not 0 <= float(boost) <= 1:
        out.append("expressivenessBoost must be between 0 and 1")
    if not allow_placeholders and not _id_ok(inp.get("voiceId")):
        out.append(f"voiceId is empty or a placeholder ({inp.get('voiceId')!r})")
    return out


def check(req: Mapping[str, Any], allow_placeholders: bool = True) -> None:
    """Structural check while building (ids may still be placeholders in tests)."""
    errs = problems(req, allow_placeholders=allow_placeholders)
    if errs:
        raise RequestError("; ".join(errs))


# ---------------------------------------------------------------- CLI

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("avatar", help="write a create_video_from_avatar request file")
    p.add_argument("--script", required=True, help="script.txt: the exact approved words")
    p.add_argument("--title", required=True, help="'<job key> <2-5 words>'")
    p.add_argument("--look", required=True)
    p.add_argument("--voice", required=True)
    p.add_argument("--aspect", choices=sorted(ASPECTS))
    p.add_argument("--resolution", choices=sorted(RESOLUTIONS))
    p.add_argument("--fit", choices=["cover", "contain"])
    p.add_argument("--voice-engine", help="engine from get_video_voice_capabilities (default heygen_voice)")
    p.add_argument("--voice-model", help="model of that engine (default heygen-voice-1)")
    p.add_argument("--expressiveness", type=float)
    p.add_argument("--motion", dest="motion_expressiveness", choices=["default", "less"])
    p.add_argument("--avatar-engine", choices=sorted(AVATAR_ENGINES))
    p.add_argument("--reference-look", dest="motion_reference_look_id")
    p.add_argument("--background-color", help="#rrggbb, with --remove-background")
    p.add_argument("--remove-background", action="store_true", default=None)
    p.add_argument("--captions", choices=["sidecar", "provider"], help="sidecar SRT only (default) or burned by HeyGen")
    p.add_argument("--out", required=True)
    p.add_argument("--dry-run", action="store_true", help="print the request; write nothing")
    s = sub.add_parser("speech", help="write a create_speech_without_player request file (your voice as sound only)")
    s.add_argument("--script", required=True, help="the exact approved words; an empty line between two parts is a rest")
    s.add_argument("--title", required=True, help="2-6 words")
    s.add_argument("--voice", required=True)
    s.add_argument("--language", default="en")
    s.add_argument("--expressiveness", type=float, default=AVATAR_DEFAULTS["expressiveness"])
    s.add_argument("--out", required=True)
    s.add_argument("--dry-run", action="store_true", help="print the request; write nothing")
    c = sub.add_parser("check", help="check a request file before approval")
    c.add_argument("file")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        with open(a.file, encoding="utf-8") as f:
            req = json.load(f)
        errs = problems(req)
        for e in errs:
            print(f"ERROR {e}")
        print("OK" if not errs else f"{len(errs)} problem(s)")
        return 1 if errs else 0
    with open(a.script, encoding="utf-8") as f:
        script = f.read().strip()
    try:
        if a.cmd == "speech":
            req = speech(script, a.voice, a.title, a.language, a.expressiveness)
        else:
            over = {k: getattr(a, k) for k in ("aspect", "resolution", "fit", "voice_engine", "voice_model",
                                               "expressiveness", "motion_expressiveness", "avatar_engine",
                                               "motion_reference_look_id", "remove_background", "captions",
                                               "background_color")}
            req = avatar(script, a.title, a.look, a.voice, **over)
        errs = problems(req)
        if errs:
            raise RequestError("; ".join(errs))
    except RequestError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    text = json.dumps(req, indent=2, ensure_ascii=False) + "\n"
    if a.dry_run:
        print(text, end="")
        return 0
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"wrote {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
