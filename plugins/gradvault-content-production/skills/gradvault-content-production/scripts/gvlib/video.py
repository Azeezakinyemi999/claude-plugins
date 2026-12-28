"""From an approved storyboard to a composed video.

1. `request`: the words of the avatar render become one script; the video
   skill's ledger registers it as a job (duplicates across runs are caught
   there), and providers/heygen.py builds the exact request. Nothing is
   sent: the user approves that request in their session
   (`ledger.py approve --request --session`), and the guard hook lets it
   through once, in the production phase only.
   A presenter seen only at the beginning and the end (`presenter: ends`)
   makes two requests: the voice, which speaks the whole narration
   (`gv.py approve`), and the render with the presenter's scenes alone.
2. `voice` stores that recording and its word times in the run. The video
   skill's render steps submit, poll and download the render into the
   ledger run (videos/<lesson>-s<version>/).
3. `compose`: review cuts (with the render, or a stand-in before any render)
   and the final video, recorded as a deliverable with every input hashed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import compose as cp
from . import jsonio
from . import lesson as ls
from . import storyboard as sbm
from . import voiceover as vo
from . import watermark
from .env import VIDEO_SKILL_DIR
from .manifest import StateError, Workspace
from .policy import require_content_phase

LEDGER = VIDEO_SKILL_DIR / "scripts" / "ledger.py"
CHECK_SCRIPT = VIDEO_SKILL_DIR / "scripts" / "check_script.py"
SOUNDS = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus")


class VideoError(ValueError):
    pass


def _heygen():
    p = str(VIDEO_SKILL_DIR / "scripts")
    if p not in sys.path:
        sys.path.insert(0, p)
    from providers import heygen  # type: ignore

    return heygen


def _py(script: Path, *args: Any, check: bool = True) -> subprocess.CompletedProcess:
    r = subprocess.run([sys.executable, str(script), *map(str, args)], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise VideoError(f"{script.name} {args[0] if args else ''} failed: {(r.stderr or r.stdout).strip()}")
    return r


def _sfx(lang: Optional[str]) -> str:
    return f"-{lang}" if lang else ""


def run_dir(ws: Workspace, lid: str, sv: int, lang: Optional[str] = None) -> Path:
    return ws.layout.videos / f"{lid}-s{sv}{_sfx(lang)}"


def slug(lid: str, sv: int, lang: Optional[str] = None) -> str:
    return f"01-{lid.lower()}-s{sv}{_sfx(lang)}"


def vkey(sv: int, lang: Optional[str] = None) -> str:
    """Key of a render request under manifest videos[lesson]."""
    return f"{sv}{_sfx(lang)}"


def _order(k: str):
    head, _, tail = k.partition("-")
    return (int(head), tail)


def _localized(cfg: Dict[str, Any], lang: Optional[str]) -> Optional[str]:
    return lang if lang and lang != cfg["languages"]["default"] else None


def approved_storyboard(ws: Workspace, lid: str, lang: Optional[str] = None, cfg: Optional[Dict[str, Any]] = None
                        ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The approved storyboard (in `lang`: its approved translation), checked
    again now. The record returned always names the source storyboard;
    a translation adds `translation`."""
    try:
        sb, vrec = sbm.load(ws, lid, approved_only=True)
    except sbm.StoryboardError as e:
        raise VideoError(str(e)) from None
    reasons = sbm.staleness(ws, lid, sb["version"])
    if reasons:
        raise VideoError(f"the {lid} storyboard v{sb['version']} is outdated; revise it and have it re-approved:\n  - "
                         + "\n  - ".join(reasons))
    try:
        require_content_phase(ws, "video production", sb.get("synthetic"))
    except StateError as e:
        raise VideoError(str(e)) from None
    if lang and lang != sb["language"]:
        from . import translation as tr

        try:
            loc, lrec = tr.ready(ws, cfg, "storyboard", lid, lang, sb["version"])
        except tr.TranslationError as e:
            raise VideoError(str(e)) from None
        return loc, {**vrec, "translation": tr.entry(lrec)}
    return sb, vrec


def _lesson_for(ws: Workspace, cfg: Dict[str, Any], sb: Dict[str, Any]) -> Dict[str, Any]:
    """The lesson a storyboard narrates. Refused when a source it cites
    changed on disk since it was ingested (the same rule as documents)."""
    from .documents import changed_on_disk

    lid = sb["lesson_id"]
    vrec = ((ws.load()["lessons"].get(lid) or {}).get("versions") or {}).get(str(sb["lesson_version"])) or {}
    moved = changed_on_disk(ws, vrec)
    if moved:
        raise VideoError(f"{lid} v{sb['lesson_version']} cites source files that changed on disk since they were "
                         "ingested; run `gv.py ingest` on them, then check whether the lesson needs a new version:"
                         "\n  - " + "\n  - ".join(moved))
    if sb.get("translated_from"):
        from . import translation as tr

        try:
            return tr.ready(ws, cfg, "lesson", lid, sb["language"], sb["lesson_version"])[0]
        except tr.TranslationError as e:
            raise VideoError(str(e)) from None
    return ls.load_version(ws, lid, sb["lesson_version"])[0]


def provider_settings(cfg: Dict[str, Any]) -> Dict[str, Any]:
    v = cfg["video"]
    return {"aspect": v["aspect"], "resolution": v["resolution"], "fit": v["fit"],
            "voice_engine": v["voice_engine"], "voice_model": v["voice_model"] or None,
            "expressiveness": v["expressiveness"], "motion_expressiveness": v["motion_expressiveness"],
            "motion_reference_look_id": v.get("motion_reference_look_id") or None,
            "captions": "provider" if v.get("captions") == "provider" else "sidecar"}


def _job(run: Path, key: str) -> Optional[Dict[str, Any]]:
    data = jsonio.read_json(run / "jobs.json")
    return (data or {}).get("jobs", {}).get(key)


# ---------------------------------------------------------------- request

def request(ws: Workspace, cfg: Dict[str, Any], lid: str, dry_run: bool = False, lang: Optional[str] = None
            ) -> Dict[str, Any]:
    lang = _localized(cfg, lang)
    v = cfg["video"]
    if lang:
        from . import langsupport

        vs = langsupport.voice(lang, v["voice_engine"])
        if not vs["supported"]:
            raise VideoError(
                f"HeyGen listed no {v['voice_engine']} voice for {lang} when last checked ({vs['checked']}), so your "
                f"own voice cannot narrate it. Options: translated captions on the {cfg['languages']['default']} "
                f"video (`gv.py translate new captions {lid} --lang {lang}`), or a different engine or voice only if "
                "the user chooses one (re-check with get_video_voice_capabilities first)")
    sb, vrec = approved_storyboard(ws, lid, lang, cfg)
    # The narrated lesson (or its translation) must be approved and current,
    # and its sources unchanged on disk, before anything is quoted for spending.
    _lesson_for(ws, cfg, sb)
    sv = sb["version"]
    look, voice = (v.get("avatar_look_id") or "").strip(), (v.get("voice_id") or "").strip()
    if not look or not voice:
        raise VideoError("set video.avatar_look_id and video.voice_id in gradvault.toml to the look and voice the "
                         "user confirmed (the video skill's profile lists them); never a stock avatar or voice")
    composition = sb.get("composition", v.get("composition", "local"))
    if sb["aspect"] != v["aspect"]:
        raise VideoError(f"the storyboard is {sb['aspect']} but video.aspect is {v['aspect']}; make them agree")
    ends = sbm.presenter(sb) == "ends"
    script = sbm.render_text(sb)
    est = sbm.render_seconds(sb, v["speaking_wpm"])
    run = run_dir(ws, lid, sv, lang)
    vdir = run / "videos" / slug(lid, sv, lang)
    script_file = vdir / "script.txt"
    res: Dict[str, Any] = {"lesson": lid, "storyboard_version": sv, "composition": composition,
                           "language": sb["language"], "phase": ws.phase(),
                           "run": ws.layout.rel(run), "est_seconds": est, "words": len(script.split()),
                           "presenter": sbm.presenter(sb),
                           "total_seconds": sbm.narration_seconds(sb, v["speaking_wpm"])}
    if dry_run:
        res["action"] = "would-request"
        return res
    if script_file.exists() and script_file.read_text(encoding="utf-8").strip() != script:
        raise VideoError(f"{ws.layout.rel(script_file)} differs from storyboard v{sv}; it is frozen once registered")
    if not (run / "jobs.json").exists():
        _py(LEDGER, "init", run, "--input", vrec["path"])
    vdir.mkdir(parents=True, exist_ok=True)
    script_file.write_text(script + "\n", encoding="utf-8")
    forbid = cfg["brand"].get("name_written", "")
    chk = _py(CHECK_SCRIPT, script_file, "--wpm", v["speaking_wpm"], "--max-seconds", v["max_seconds"], "--json",
              *(["--forbid", forbid] if forbid and forbid != cfg["brand"].get("name_spoken") else []), check=False)
    try:
        report = json.loads(chk.stdout)
    except ValueError:
        raise VideoError(f"check_script.py gave no report: {chk.stderr.strip()}") from None
    if chk.returncode != 0:
        raise VideoError("the narration does not pass check_script.py:\n  - " +
                         "\n  - ".join(str(x) for x in report.get("fail", []) or [chk.stdout.strip()]))
    kind = "avatar" if composition == "local" else "multiscene"
    if ends:
        res["voice"] = _voice_request(ws, cfg, lid, sb, run, lang)
    out = _py(LEDGER, "add", run, "--slug", slug(lid, sv, lang),
              "--title", f"{sb['title']} (storyboard v{sv}{', ' + lang if lang else ''})",
              "--script", script_file, "--look", look, "--voice", voice, "--aspect", sb["aspect"],
              "--est-seconds", int(round(est)), "--kind", kind).stdout.strip()
    key, status = out.split()[0], out.split()[1]
    res.update(key=key, ledger_status=status)
    base = {"storyboard_version": sv, "language": sb["language"], "presenter": sbm.presenter(sb), "key": key,
            "kind": kind, "est_seconds": est, "updated": jsonio.now()}
    if status == "duplicate":
        res["action"] = "duplicate"
        res["note"] = out.split("--", 1)[-1].strip()
        twin = _twin(ws, lid, key, vkey(sv, lang))
        if twin:                                       # the same words, look and voice: this version uses that render
            _record_request(ws, lid, vkey(sv, lang), {**base, **{k: twin.get(k) for k in (
                "run", "slug", "tool", "request", "request_sha256")}, "render_of": twin["storyboard_version"]})
            res["render_of"] = twin["storyboard_version"]
        return res
    hg = _heygen()
    title = f"{key} {lid} storyboard v{sv}{' ' + lang if lang else ''}"
    if composition == "local":
        req = hg.avatar(script, title, look, voice, **provider_settings(cfg))
    else:
        assets_file = vdir / "assets.json"
        assets = jsonio.read_json(assets_file) or {}
        needed = [sc["id"] for sc in sb["scenes"] if sc["layout"] != 1 and sc["id"] not in assets]
        if needed:
            res.update(action="needs-uploads", needed=needed, assets_file=ws.layout.rel(assets_file))
            return res
        req = hg.studio(sb["scenes"], title, look, voice, assets, **provider_settings(cfg))
    # synthetic storyboards carry demo ids, which can never be sent for real
    errs = hg.problems(req, allow_placeholders=bool(sb.get("synthetic")))
    if errs:
        raise VideoError("the request does not check out:\n  - " + "\n  - ".join(errs))
    req_file = vdir / "request.json"
    sha = jsonio.request_sha256(req["tool"], req["input"])
    job = _job(run, key) or {}
    bound = [a for a in job.get("approvals", []) if a.get("request_sha256")]
    if bound and bound[-1]["request_sha256"] != sha:
        raise VideoError(f"job {key} was approved for a different request ({bound[-1].get('request_file')}); "
                         "settings changed since. Ask the user again for the new request")
    jsonio.write_json(req_file, req)
    _record_request(ws, lid, vkey(sv, lang), {
        **base, "run": ws.layout.rel(run), "slug": slug(lid, sv, lang), "tool": req["tool"],
        "request": ws.layout.rel(req_file), "request_sha256": sha})
    ws.event("video-request", lesson=lid, storyboard=sv, key=key, request_sha256=sha)
    res["script_warnings"] = report.get("warn", []) + _engine_warning(cfg, lang) + (_two_calls(cfg, res["voice"])
                                                                                    if ends else [])
    res.update(action="requested", tool=req["tool"], request=ws.layout.rel(req_file), request_sha256=sha,
               ledger_status=(job.get("status") or status), phase=ws.phase(),
               quote=quote(cfg, sb, est, kind))
    return res


def _record_request(ws: Workspace, lid: str, k: str, rec: Dict[str, Any]) -> None:
    """The request of one storyboard version. A voice recording that is
    already stored for it stays."""
    with ws.transaction() as m:
        recs = m.setdefault("videos", {}).setdefault(lid, {})
        old = recs.get(k) or {}
        recs[k] = {**rec, **({"voice": old["voice"]} if old.get("voice") else {})}


def _twin(ws: Workspace, lid: str, key: str, k: str) -> Optional[Dict[str, Any]]:
    """Another version of this lesson's storyboard whose render is this very
    one, downloaded: only the layout, or the middle, was changed since."""
    for other, r in (ws.load().get("videos", {}).get(lid) or {}).items():
        if other != k and r.get("key") == key and r.get("run") and not r.get("render_of") \
                and (_job(ws.layout.abs(r["run"]), key) or {}).get("status") == "downloaded":
            return r
    return None


def _two_calls(cfg: Dict[str, Any], voice: Dict[str, Any]) -> List[str]:
    cap = int(cfg["spend"]["max_paid_calls_per_session"])
    if voice["action"] != "requested" or cap >= 2:
        return []
    return [f"this video needs two paid calls, the voice and the render, and spend.max_paid_calls_per_session is {cap}: "
            "the user can raise it in gradvault.toml, or order one of them in another session"]


def _engine_warning(cfg: Dict[str, Any], lang: Optional[str]) -> List[str]:
    """Only heygen_voice is known to speak with the user's own cloned voice."""
    eng = cfg["video"]["voice_engine"]
    if eng == "heygen_voice":
        return []
    return [f"video.voice_engine is {eng}, not heygen_voice: it is not verified to sound like your own voice"
            + (f" in {lang}" if lang else "") + "; use it only if the user chose it after hearing a sample"]


def quote(cfg: Dict[str, Any], sb: Dict[str, Any], est: float, kind: str) -> str:
    v, sp = cfg["video"], cfg["spend"]
    what = "1 avatar video" if kind == "avatar" else f"1 multi-scene video ({len(sb['scenes'])} scenes)"
    if sbm.presenter(sb) == "ends":
        what += " of the beginning and the end only"
    if sb.get("translated_from"):
        what += f" narrated in {sb['language']}"
    allowance = "1 of your plan videos" if sp.get("plan") == "free" else "credits at your plan's rate"
    engine = ("" if v["voice_engine"] == "heygen_voice" else
              f" through the {v['voice_engine']} voice engine (not verified to sound like you)")
    return (f"Render {what} for {sb['lesson_id']} \"{sb['title']}\" (storyboard v{sb['version']}, about "
            f"{est:.0f} s of narration, {sb['aspect']}, {v['resolution']}) with your look {v['avatar_look_id']} "
            f"and voice {v['voice_id']}{engine}? It uses {allowance}; HeyGen gives no price in advance.")


# ---------------------------------------------------------------- the voice recording (presenter: ends)

def voice_record(ws: Workspace, cfg: Dict[str, Any], lid: str, sb: Dict[str, Any], lang: Optional[str] = None
                 ) -> Optional[Dict[str, Any]]:
    """The stored voice recording that says exactly these words, in the voice
    gradvault.toml names: this version's own, or an earlier version's when
    only the layout was changed since."""
    want, mine = jsonio.sha256_text(sbm.voice_text(sb)), (cfg["video"].get("voice_id") or "").strip()
    recs = ws.load().get("videos", {}).get(lid) or {}
    own = vkey(sb["version"], lang)
    fits = [k for k, r in recs.items() if (r.get("voice") or {}).get("text_sha256") == want
            and r["voice"].get("voice_id") == mine]
    return recs[own if own in fits else max(fits, key=_order)]["voice"] if fits else None


def voice_files(ws: Workspace, lid: str, rec: Dict[str, Any]) -> Tuple[Path, List[List[vo.Word]]]:
    """(the recording, the times of its words by scene), unchanged since they were stored."""
    audio, times = ws.layout.abs(rec["path"]), ws.layout.abs(rec["times"])
    for f, sha in ((audio, rec["sha256"]), (times, rec["times_sha256"])):
        if not f.is_file() or jsonio.sha256_file(f) != sha:
            raise VideoError(f"{ws.layout.rel(f)} is missing or was changed after it was stored; store the voice "
                             f"recording again (`gv.py video voice {lid} --audio FILE --words FILE`)")
    return audio, [[(w, float(a), float(b)) for w, a, b in scene] for scene in jsonio.read_json(times)["scenes"]]


def _voice_request(ws: Workspace, cfg: Dict[str, Any], lid: str, sb: Dict[str, Any], run: Path, lang: Optional[str]
                   ) -> Dict[str, Any]:
    """The request for the voice recording, unless one with these words is stored."""
    v = cfg["video"]
    have = voice_record(ws, cfg, lid, sb, lang)
    if have:
        return {"action": "recorded", "path": have["path"], "seconds": have["seconds"],
                "storyboard_version": have["storyboard_version"]}
    hg = _heygen()
    text = sbm.voice_text(sb)
    try:
        req = hg.speech(text, v["voice_id"].strip(), f"{lid} v{sb['version']} voice{' ' + lang if lang else ''}",
                        sb["language"], v["expressiveness"])
    except hg.RequestError as e:
        raise VideoError(f"the voice request does not check out: {e}") from None
    errs = hg.problems(req, allow_placeholders=bool(sb.get("synthetic")))
    if errs:
        raise VideoError("the voice request does not check out:\n  - " + "\n  - ".join(errs))
    f = run / "voice" / "request.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    jsonio.write_json(f, req)
    from . import approvals

    sha = jsonio.request_sha256(req["tool"], req["input"])
    sent = next((r["id"] for r in approvals.load(ws.layout)["approvals"]
                 if r.get("request_sha256") == sha and r.get("status") == "used"), None)
    secs = sbm.narration_seconds(sb, v["speaking_wpm"])
    return {"action": "requested", "tool": req["tool"], "request": ws.layout.rel(f), "request_sha256": sha,
            "characters": len(text), "seconds": secs, "sent": sent,
            "quote": f"Speak the whole narration of {lid} \"{sb['title']}\" (storyboard v{sb['version']}, "
                     f"{len(text.split())} words, about {secs:.0f} s) once, as sound only, with your voice "
                     f"{v['voice_id']}? It uses credits at your plan's rate; HeyGen gives no price in advance."}


def store_voice(ws: Workspace, cfg: Dict[str, Any], lid: str, audio: Path, words: Path, lang: Optional[str] = None,
                dry_run: bool = False) -> Dict[str, Any]:
    """Keep a voice recording and the times of its words with the storyboard.
    Refused unless it says exactly the storyboard's words. Signed links in
    HeyGen's answer are not kept."""
    lang = _localized(cfg, lang)
    sb, _ = approved_storyboard(ws, lid, lang, cfg)
    sv = sb["version"]
    if sbm.presenter(sb) != "ends":
        raise VideoError(f"the {lid} storyboard v{sv} has the presenter throughout: its sound is the render's own, and "
                         "no voice recording is used")
    audio, words = Path(audio).expanduser(), Path(words).expanduser()
    if audio.suffix.lower() not in SOUNDS:
        raise VideoError(f"{audio.name}: the voice is a sound file ({', '.join(SOUNDS)})")
    if not audio.is_file():
        raise VideoError(f"{audio} is not there")
    data = jsonio.read_json(words)
    if data is None:
        raise VideoError(f"{words} is not there")
    try:
        spoken, seconds = vo.read_answer(data)
        said = vo.match([p.split() for p in sbm.voice_text(sb).split("\n\n")], spoken)
        sound = vo.Sound(audio)
        bad = vo.recording_problems(sound, said, seconds)
    except vo.VoiceError as e:
        raise VideoError(f"this is not the {lid} storyboard v{sv} recording: {e}") from None
    if bad:
        raise VideoError("the voice recording does not check out:\n  - " + "\n  - ".join(bad))
    folder = run_dir(ws, lid, sv, lang) / "voice"
    target, times = folder / f"voice{audio.suffix.lower()}", folder / "words.json"
    res = {"lesson": lid, "storyboard_version": sv, "language": sb["language"], "path": ws.layout.rel(target),
           "seconds": round(sound.seconds, 2), "words": sum(map(len, said)), "scenes": len(said),
           "loudness": round(sound.loud, 1)}
    if dry_run:
        return {**res, "action": "would-store"}
    folder.mkdir(parents=True, exist_ok=True)
    if audio.resolve() != target.resolve():
        part = folder / f".{target.name}.partial"
        shutil.copyfile(audio, part)
        part.replace(target)
    jsonio.write_json(times, {"schema_version": 1, "scenes": [[[w, round(a, 3), round(b, 3)] for w, a, b in s]
                                                              for s in said]})
    rec = {"path": ws.layout.rel(target), "sha256": jsonio.sha256_file(target), "times": ws.layout.rel(times),
           "times_sha256": jsonio.sha256_file(times), "text_sha256": jsonio.sha256_text(sbm.voice_text(sb)),
           "voice_id": (cfg["video"].get("voice_id") or "").strip(), "seconds": round(sound.seconds, 2),
           "storyboard_version": sv, "stored": jsonio.now()}
    with ws.transaction() as m:
        r = m.setdefault("videos", {}).setdefault(lid, {}).setdefault(vkey(sv, lang), {"storyboard_version": sv})
        r["voice"] = rec
    ws.event("video-voice", lesson=lid, storyboard=sv, sha256=rec["sha256"])
    return {**res, "action": "stored"}


# ---------------------------------------------------------------- render files

def render_files(ws: Workspace, lid: str, sv: int, lang: Optional[str] = None
                 ) -> Tuple[Path, Path, Dict[str, Any], Dict[str, Any]]:
    rec = (ws.load().get("videos", {}).get(lid) or {}).get(vkey(sv, lang))
    if not rec or not rec.get("key"):                  # a review cut or a stored voice alone is no request
        raise VideoError(f"no render request for {lid} storyboard v{sv}{' in ' + lang if lang else ''}; run "
                         f"`gv.py video request {lid}{' --lang ' + lang if lang else ''}`")
    run = ws.layout.abs(rec["run"])
    job = _job(run, rec["key"])
    if not job:
        raise VideoError(f"job {rec['key']} is not in {rec['run']}/jobs.json")
    if job["status"] != "downloaded":
        raise VideoError(f"job {rec['key']} is {job['status']}; the render must be downloaded first "
                         "(video skill: poll get_video, download, `ledger.py mark --status downloaded`)")
    vdir = run / "videos" / rec["slug"]
    mp4, srt = vdir / "video.mp4", vdir / "captions.srt"
    for f in (mp4, srt):
        if not f.is_file() or f.stat().st_size == 0:
            raise VideoError(f"{ws.layout.rel(f)} is missing or empty")
    return mp4, srt, job, rec


def _same_presenter(cfg: Dict[str, Any], job: Dict[str, Any], lid: str, lang: Optional[str]) -> None:
    """A render shows the look and voice it was made with. When gradvault.toml
    now names another, recomposing would only repeat the old presenter: the
    video needs a new render (a new request, the user's yes and spend)."""
    v = cfg["video"]
    changed = [f"{what} {job.get(k)} -> {(v.get(c) or '').strip()}" for what, k, c in
               (("look", "look", "avatar_look_id"), ("voice", "voice", "voice_id"))
               if job.get(k) and job.get(k) != (v.get(c) or "").strip()]
    if changed:
        raise VideoError(f"needs a new render: the {lid} render was made with another presenter than gradvault.toml "
                         f"now names ({'; '.join(changed)}). Recomposing would keep the old one. Request a new render "
                         f"(`gv.py video request {lid}{' --lang ' + lang if lang else ''}`) and ask the user before it "
                         "is sent, or put the old look and voice back in gradvault.toml")


# ---------------------------------------------------------------- compose

def _deck_model(ws: Workspace, cfg: Dict[str, Any], sb: Dict[str, Any], lesson: Dict[str, Any], sid: str):
    """(the deck's record, its slide model). The storyboard numbers slides by
    the lesson's current deck, so the model must still be that deck."""
    from . import slides
    from .deliverables import state

    drec = sbm.deck_record(ws, sb["lesson_id"], sb["language"])
    if not drec or state(ws, drec)[0] != "current":
        raise VideoError(f"{sid} shows a slide, but there is no current deck: "
                         f"run `gv.py slides build {sb['lesson_id']}` first")
    model = slides.model(ws, cfg, lesson)[1]
    if [s["title"] for s in model] != sbm.deck_titles(ws, sb["lesson_id"], sb["language"]):
        raise VideoError(f"{sid} shows a slide, but the {sb['lesson_id']} deck was built by another version of this "
                         f"plugin and its slides are numbered differently now: run `gv.py slides build "
                         f"{sb['lesson_id']} --force`, then check the slide numbers in the storyboard")
    return drec, model


def _visuals(ws: Workspace, cfg: Dict[str, Any], sb: Dict[str, Any], lesson: Dict[str, Any], size: Tuple[int, int],
             captions: bool = False):
    """({scene: picture or recording}, {recording: length or None}, inputs to
    record, {scene: what was wrong with its on-screen text}). `captions`:
    translated ones are burned in even when the storyboard's own are not."""
    from . import pages, preview

    recordings: Dict[str, Optional[float]] = {}
    inputs: Dict[str, Dict[str, str]] = {}
    clips: Dict[str, Path] = {}
    model: List[Dict[str, Any]] = []
    for sc in sb["scenes"]:
        vis = sc["visual"]
        if vis["kind"] == "slide":
            if not model:
                drec, model = _deck_model(ws, cfg, sb, lesson, sc["id"])
                inputs["deck"] = {"path": drec["path"], "sha256": drec["sha256"]}
            if vis["slide"] > len(model):
                raise VideoError(f"{sc['id']}: the deck has {len(model)} slides, not {vis['slide']}")
        elif vis["kind"] == "recording":
            f = vis["recording"]["file"]
            p = ws.layout.abs(f)
            if p.is_file():
                recordings[f] = cp.probe(p)["duration"]
                clips[sc["id"]] = p
                inputs[f"recording {f}"] = {"path": f, "sha256": jsonio.sha256_file(p)}
            else:
                recordings[f] = None
    shown = {**sb, "captions": {"burn": True}} if captions else sb
    try:
        visuals, notes = pages.draw(pages.needs(shown, lesson, model, size, cfg=cfg), sb, cfg, size,
                                    ws.layout.reports / "video" / sb["lesson_id"] / "_assets")
    except preview.PreviewError as e:
        raise VideoError(f"the slides and diagrams of a video are drawn with LibreOffice and poppler: {e}") from None
    return {**visuals, **clips}, recordings, inputs, notes


def compose_lesson(ws: Workspace, cfg: Dict[str, Any], lid: str, *, stand_in: bool = False, final: bool = False,
                   force: bool = False, dry_run: bool = False, lang: Optional[str] = None,
                   subtitles: Optional[Tuple[str, List[Any], Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Review cut or final. `lang`: the translated storyboard narrated in
    that language. `subtitles`: (language, cues, translation entry) to burn
    translated captions into the source-language final instead."""
    from . import deliverables as dl

    lang = _localized(cfg, lang)
    if subtitles and (lang or not final):
        raise VideoError("subtitles go on the source-language final video")
    sb, svrec = approved_storyboard(ws, lid, lang, cfg)
    sv = sb["version"]
    lesson = _lesson_for(ws, cfg, sb)
    size = cp.CANVAS[sb["aspect"]][cfg["video"]["resolution"] if cfg["video"]["resolution"] in ("720p", "1080p")
                                   else "720p"]
    avatar = srt = None
    job: Dict[str, Any] = {}
    vreq: Dict[str, Any] = {}
    narration = narrator = None
    if sbm.presenter(sb) == "ends":
        narrator = voice_record(ws, cfg, lid, sb, lang)
        if narrator:
            narration = voice_files(ws, lid, narrator)
        elif not stand_in:
            raise VideoError(f"the voice recording of the {lid} storyboard v{sv} is missing (or it says other words, or "
                             "is in another voice than gradvault.toml names). Order it with the request from "
                             f"`gv.py video request {lid}`, then store it: `gv.py video voice {lid} --audio FILE "
                             "--words FILE`")
    if not stand_in:
        avatar, srt, job, vreq = render_files(ws, lid, sv, lang)
        _same_presenter(cfg, job, lid, lang)
    if dry_run:
        return {"lesson": lid, "storyboard_version": sv, "action": "would-compose",
                "final": final, "stand_in": stand_in}
    visuals, recordings, inputs, drawn = _visuals(ws, cfg, sb, lesson, size, captions=bool(subtitles))
    if not final:
        out = ws.layout.reports / "video" / lid / f"{lid}-s{sv}{_sfx(lang)}-review{'-standin' if stand_in else ''}.mp4"
        r = cp.compose(sb=sb, lesson=lesson, cfg=cfg, avatar=avatar, srt=srt, out=out, visuals=visuals,
                       recordings=recordings, stand_in=stand_in, final=False, drawn=drawn, voice=narration,
                       frames_dir=out.parent / f"{out.stem}-frames")
        with ws.transaction() as m:
            m.setdefault("videos", {}).setdefault(lid, {}).setdefault(vkey(sv, lang), {"storyboard_version": sv})[
                "last_review"] = {"path": ws.layout.rel(out), "stand_in": stand_in, "at": jsonio.now(),
                                  "problems": r["problems"], "seconds": r["total"]}
        return {**_summary(ws, r), "action": "review-cut", "stand_in": stand_in}
    pending = [f for f, d in recordings.items() if d is None]
    if pending:
        raise VideoError(f"the final video waits for recording(s): {', '.join(pending)} (put them in recordings/)")
    lang = sb["language"]
    did = f"D-{lid}-video-{lang}-mp4"
    out = ws.layout.deliverables / lid / lang / f"{lid}-video-v{lesson['version']}-s{sv}.mp4"
    override = None
    translations = [svrec["translation"]] if svrec.get("translation") else []
    if subtitles:
        sub_lang, override, sub_entry = subtitles
        lang = sub_lang
        did = f"D-{lid}-video-subtitled-{lang}-mp4"
        out = ws.layout.deliverables / lid / lang / f"{lid}-video-v{lesson['version']}-s{sv}.subtitled.mp4"
        translations.append(sub_entry)
    inputs["render"] = {"path": ws.layout.rel(avatar), "sha256": jsonio.sha256_file(avatar)}
    inputs["render captions"] = {"path": ws.layout.rel(srt), "sha256": jsonio.sha256_file(srt)}
    if narrator:
        inputs["voice"] = {"path": narrator["path"], "sha256": narrator["sha256"]}
        inputs["voice word times"] = {"path": narrator["times"], "sha256": narrator["times_sha256"]}
    holder: Dict[str, Any] = {}

    def writer(path: Path) -> Dict[str, Any]:
        r = cp.compose(sb=sb, lesson=lesson, cfg=cfg, avatar=avatar, srt=srt, out=path, visuals=visuals,
                       recordings=recordings, stand_in=False, final=True, drawn=drawn, voice=narration,
                       frames_dir=ws.layout.reports / "video" / lid / f"{out.stem}-{lang}-frames",
                       caption_override=override)
        holder.update(r)
        return {"engine": "ffmpeg", "text": "", "pages": None, "problems": r["problems"],
                "warnings": r.get("warnings", [])}

    meta = {"title": sb["title"], "synthetic": bool(sb.get("synthetic")), "kind_label": "Video"}
    res = dl.build_one(
        ws, cfg, family="video", builder_version=cp.BUILDER_VERSION, did=did,
        kind="video-subtitled" if subtitles else "video", fmt="mp4",
        lang=lang, out=out, meta=meta, blocks=[], lessons=[lesson], scope={"lesson_id": lid}, force=force,
        dry_run=False, config_sections=watermark.sections(cfg, "brand", "video"),
        extra_inputs={"storyboard": [sv, svrec["sha256"]], "inputs": {k: v["sha256"] for k, v in inputs.items()}},
        writer=writer, check=lambda text: [],
        extra_record={"storyboard": {"lesson_id": lid, "version": sv, "sha256": svrec["sha256"]},
                      "input_files": inputs, **({"translations": translations} if translations else {}),
                      "render": {"key": vreq.get("key"), "video_id": job.get("video_id"),
                                 "page_url": job.get("page_url")}})
    if holder:
        srt_out = Path(holder["srt"])
        with ws.transaction() as m:
            d = m["deliverables"][did]
            d["sidecar"] = {"path": ws.layout.rel(srt_out), "sha256": jsonio.sha256_file(srt_out)}
            d["seconds"] = holder["total"]
            d["scenes"] = holder["scenes"]
        res.update(_summary(ws, holder))
    return res


def _summary(ws: Workspace, r: Dict[str, Any]) -> Dict[str, Any]:
    return {"path": ws.layout.rel(r["path"]), "srt": ws.layout.rel(r["srt"]), "sheet": ws.layout.rel(r["sheet"]),
            "seconds": r["total"], "problems": r["problems"], "warnings": r.get("warnings", []),
            "estimated_timing": r["estimated"], "scenes": r["scenes"]}


def status(ws: Workspace, lid: str) -> Dict[str, Any]:
    m = ws.load()
    out: Dict[str, Any] = {"lesson": lid, "storyboards": sbm.STORE.rows(ws)}
    out["storyboards"] = [r for r in out["storyboards"] if r["lesson"] == lid]
    reqs = m.get("videos", {}).get(lid, {})
    rows = []
    for k, rec in sorted(reqs.items(), key=lambda kv: _order(kv[0])):
        row = {"id": k, "storyboard_version": rec.get("storyboard_version"),
               **{x: rec.get(x) for x in ("language", "key", "kind", "request", "last_review")},
               **({"presenter": "ends", "voice": (rec.get("voice") or {}).get("path") or "not stored yet"}
                  if rec.get("presenter") == "ends" or rec.get("voice") else {})}
        if rec.get("key"):
            job = _job(ws.layout.abs(rec["run"]), rec["key"]) or {}
            row.update(ledger_status=job.get("status"), video_id=job.get("video_id"),
                       submissions=job.get("hook_spends", 0), allowance=job.get("spend_allowance", 0))
        rows.append(row)
    out["requests"] = rows
    from .deliverables import state

    out["finals"] = [{"id": d, "path": m["deliverables"][d]["path"], "state": state(ws, m["deliverables"][d])[0]}
                     for d in sorted(m["deliverables"]) if d.startswith(f"D-{lid}-video-")]
    if out["finals"]:
        out["final"] = out["finals"][0]
    return out


# ---------------------------------------------------------------- other languages

def subtitles(ws: Workspace, cfg: Dict[str, Any], lid: str, lang: str, burn: bool = False, force: bool = False,
              dry_run: bool = False) -> List[Dict[str, Any]]:
    """Translated captions for the source-language final video: an SRT
    deliverable, and with `burn` a copy of the video with them burned in."""
    from . import deliverables as dl
    from . import timing
    from . import translation as tr

    src = cfg["languages"]["default"]
    did_src = f"D-{lid}-video-{src}-mp4"
    m = ws.load()
    vrec = m["deliverables"].get(did_src)
    if not vrec:
        raise VideoError(f"no final {src} video for {lid} yet (`gv.py video compose {lid} --final`)")
    st, why = dl.state(ws, vrec, m, cfg)
    if st != "current":
        raise VideoError(f"{did_src} is {st}: " + "; ".join(why))
    sv = vrec["storyboard"]["version"]
    try:
        cap, crec = tr.ready(ws, cfg, "captions", lid, lang, sv)
    except tr.TranslationError as e:
        raise VideoError(str(e)) from None
    cues = [timing.Cue(timing._t(timing.TIME.search(c["start"])), timing._t(timing.TIME.search(c["end"])), c["text"])
            for c in cap["cues"]]
    lesson, _ = ls.load_version(ws, lid, vrec["lessons"][0]["version"])
    entry = tr.entry(crec)
    text = timing.srt_text(cues)

    def writer(path: Path) -> Dict[str, Any]:
        jsonio.write_text(path, text)
        return {"engine": "srt", "text": "", "pages": None, "warnings": []}

    out = [dl.build_one(
        ws, cfg, family="captions", builder_version=1, did=f"D-{lid}-captions-{lang}-srt", kind="captions",
        fmt="srt", lang=lang, out=ws.layout.deliverables / lid / lang / f"{lid}-captions-v{lesson['version']}-s{sv}.srt",
        meta={"synthetic": bool(lesson.get("synthetic"))}, blocks=[], lessons=[lesson], scope={"lesson_id": lid},
        force=force, dry_run=dry_run, config_sections=(), extra_inputs={"captions": crec["sha256"]}, writer=writer,
        check=lambda t: [], extra_record={"translations": [entry], "input_files": {"source captions": vrec["sidecar"]}})]
    if burn:
        if dry_run:
            out.append({"id": f"D-{lid}-video-subtitled-{lang}-mp4", "kind": "video-subtitled", "format": "mp4",
                        "action": "would-build", "path": ""})
        else:
            out.append(compose_lesson(ws, cfg, lid, final=True, force=force, subtitles=(lang, cues, entry)))
    return out


def dub(ws: Workspace, cfg: Dict[str, Any], lid: str, lang: str, *, asset_id: Optional[str] = None,
        url: Optional[str] = None, name: Optional[str] = None, mode: str = "speed",
        glossary_id: Optional[str] = None, dry_run: bool = False) -> Dict[str, Any]:
    """A create_video_translation request that dubs the lesson's downloaded
    presenter render into `lang` (HeyGen's own translation, your cloned
    voice, lip-sync). Registered in the ledger like a render; nothing is sent."""
    from . import langsupport
    from . import translation as tr

    try:
        tr.require_language(cfg, lang)
    except tr.TranslationError as e:
        raise VideoError(str(e)) from None
    sb, _ = approved_storyboard(ws, lid, None, cfg)
    sv = sb["version"]
    if sbm.presenter(sb) == "ends":
        raise VideoError(f"the {lid} render holds only the beginning and the end, so a dub of it would leave out the "
                         f"lesson itself. Translate the storyboard (`gv.py translate new storyboard {lid} --lang {lang}`) "
                         "and order its voice and render in that language instead")
    mp4, _, job, rec = render_files(ws, lid, sv)
    _same_presenter(cfg, job, lid, None)   # a dub keeps the render's presenter
    d = langsupport.dubbing(lang, name)
    if not d["known"] and name:
        raise VideoError(f"HeyGen did not list {name!r} as a dubbing language when last checked "
                         f"({d['checked']}); re-check with list_video_translation_languages")
    if name and not d["matches"]:
        raise VideoError(f"{name!r} is a dubbing language for {d['name_language'] or 'another language'}, not {lang}; "
                         f"name one of HeyGen's {lang} languages (dubbing.all_names in assets/heygen-languages.json), "
                         "or dub with the --lang it belongs to")
    if not d["known"]:
        raise VideoError(f"no {lang} dubbing language was on the plan HeyGen reported ({d['checked']}). Paid plans "
                         "list more (dubbing.all_names in assets/heygen-languages.json); if one fits, name it "
                         "exactly with --dub-language, and the plan check still applies")
    if not d["on_plan"]:
        raise VideoError(f"dubbing into {d['name'] or lang} was not available on the plan HeyGen reported "
                         f"({d['checked']}); it would need a paid plan, and this skill never changes the subscription")
    if bool(asset_id) == bool(url):
        raise VideoError("name the uploaded render: --asset-id ID (from create_asset_upload, its own approved call) "
                         "or --url with a public https link; local files are never sent")
    sha = jsonio.sha256_file(mp4)
    run = ws.layout.videos / f"{lid}-s{sv}-dub-{lang}"
    sl = f"01-{lid.lower()}-s{sv}-dub-{lang}"
    vdir = run / "videos" / sl
    spec = (f"dub\nsource job: {rec['key']}\nsource video: {job.get('video_id')}\nsource sha256: {sha}\n"
            f"language: {d['name']}\nmode: {mode}\n")
    res: Dict[str, Any] = {"lesson": lid, "storyboard_version": sv, "language": lang, "dub_language": d["name"],
                           "run": ws.layout.rel(run), "source": {"key": rec["key"], "video_id": job.get("video_id")}}
    if dry_run:
        return {**res, "action": "would-request"}
    spec_file = vdir / "dub-spec.txt"
    if spec_file.exists() and spec_file.read_text(encoding="utf-8") != spec:
        raise VideoError(f"{ws.layout.rel(spec_file)} names a different source or setting; it is frozen once registered")
    if not (run / "jobs.json").exists():
        _py(LEDGER, "init", run, "--input", rec["run"])
    vdir.mkdir(parents=True, exist_ok=True)
    spec_file.write_text(spec, encoding="utf-8")
    out = _py(LEDGER, "add", run, "--slug", sl, "--title", f"{sb['title']} dubbed into {d['name']}",
              "--script", spec_file, "--look", job["look"], "--voice", job["voice"], "--aspect", job["aspect"],
              "--kind", "translation").stdout.strip()
    key, status = out.split()[0], out.split()[1]
    res.update(key=key, ledger_status=status)
    if status == "duplicate":
        return {**res, "action": "duplicate", "note": out.split("--", 1)[-1].strip()}
    hg = _heygen()
    req = hg.translation({"asset_id": asset_id} if asset_id else {"url": url}, [d["name"]],
                         f"{key} {lid} dub {lang}", mode, glossary_id)
    errs = hg.problems(req, allow_placeholders=bool(sb.get("synthetic")))
    if errs:
        raise VideoError("the request does not check out:\n  - " + "\n  - ".join(errs))
    req_file = vdir / "request.json"
    rsha = jsonio.request_sha256(req["tool"], req["input"])
    j = _job(run, key) or {}
    bound = [a for a in j.get("approvals", []) if a.get("request_sha256")]
    if bound and bound[-1]["request_sha256"] != rsha:
        raise VideoError(f"job {key} was approved for a different request; ask the user again for the new one")
    jsonio.write_json(req_file, req)
    with ws.transaction() as m:
        m.setdefault("videos", {}).setdefault(lid, {})[f"{sv}-dub-{lang}"] = {
            "storyboard_version": sv, "language": lang, "run": ws.layout.rel(run), "slug": sl, "key": key,
            "kind": "translation", "tool": req["tool"], "request": ws.layout.rel(req_file), "request_sha256": rsha,
            "source": {"key": rec["key"], "video_id": job.get("video_id"), "sha256": sha}, "updated": jsonio.now()}
    ws.event("video-dub-request", lesson=lid, language=lang, key=key, request_sha256=rsha)
    quote = (f"Dub the {lid} presenter render (storyboard v{sv}, about {job.get('duration') or '?'} s) into "
             f"{d['name']} with HeyGen video translation ({mode} mode, your cloned voice, lip-sync)? HeyGen gives "
             "no price in advance and writes the translation itself, so a fluent reviewer must check the dubbed "
             "speech before it is used. Slides and captions are not part of a dubbed presenter render.")
    return {**res, "action": "requested", "tool": req["tool"], "request": ws.layout.rel(req_file),
            "request_sha256": rsha, "phase": ws.phase(), "quote": quote}
