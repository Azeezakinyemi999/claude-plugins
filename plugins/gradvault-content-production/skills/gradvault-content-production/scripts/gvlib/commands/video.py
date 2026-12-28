"""storyboard: new, validate, save, approve, request-changes, show, list.
video: request, voice, status, compose, subtitles, dub."""
from __future__ import annotations

from pathlib import Path

from . import UserError, context, emit, guard


def register(sub):
    p = sub.add_parser("storyboard", help="video storyboards from approved lessons: draft, check, approve")
    p.add_argument("action", choices=["new", "validate", "save", "approve", "request-changes", "show", "list"])
    p.add_argument("target", nargs="?", help="lesson id (L-01-01), or a storyboard JSON file for validate/save")
    p.add_argument("--version", type=int, help="approve/request-changes/show: the storyboard version")
    p.add_argument("--note", default="", help="save: what changed; approve/request-changes: the user's words")
    p.add_argument("--session", help="approve: ${CLAUDE_SESSION_ID}")
    p.add_argument("--out", help="new: where to write the draft (default lessons/<id>/storyboards/draft.json)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_storyboard)

    v = sub.add_parser("video", help="voice and render requests, status and local composition for a storyboard; "
                                     "subtitles and dubbing requests for other languages")
    v.add_argument("action", choices=["request", "voice", "status", "compose", "subtitles", "dub"])
    v.add_argument("lesson", help="lesson id, e.g. L-01-01")
    v.add_argument("--lang", help="request/voice/compose: narrate the approved translated storyboard in this language; "
                                  "subtitles/dub: the target language")
    v.add_argument("--audio", help="voice: the downloaded voice recording (presenter: ends)")
    v.add_argument("--words", help="voice: the times of its words: HeyGen's whole answer, or a list of [word, start, end]")
    v.add_argument("--stand-in", action="store_true", help="compose: a review cut before any render")
    v.add_argument("--final", action="store_true", help="compose: the final video, recorded as a deliverable")
    v.add_argument("--burn", action="store_true", help="subtitles: also a copy of the video with them burned in")
    v.add_argument("--asset-id", help="dub: the render uploaded to HeyGen (create_asset_upload, approved separately)")
    v.add_argument("--url", help="dub: or a public https URL of the render")
    v.add_argument("--dub-language", help="dub: HeyGen's exact language name, e.g. 'Portuguese (Brazil)'")
    v.add_argument("--mode", choices=["speed", "precision"], default="speed", help="dub: HeyGen translation mode")
    v.add_argument("--heygen-glossary", help="dub: a HeyGen brand glossary id to apply, if the user made one")
    v.add_argument("--force", action="store_true")
    v.add_argument("--dry-run", action="store_true")
    v.add_argument("--json", action="store_true")
    v.set_defaults(fn=cmd_video)


@guard
def cmd_storyboard(a):
    from .. import jsonio
    from .. import storyboard as sbm

    c = context(a)
    try:
        if a.action == "list":
            rows = sbm.STORE.rows(c.ws)
            if a.json:
                emit(rows, True)
            else:
                for r in rows:
                    print(f"{r['lesson']}  v{r['current']} {r['status']:<17} approved: "
                          f"{('v' + str(r['approved'])) if r['approved'] else '-':<4} {'OUTDATED' if r['outdated'] else ''}")
                print(f"{len(rows)} storyboard(s)")
            return 0
        if not a.target:
            raise UserError(f"storyboard {a.action} needs a lesson id or file")
        if a.action == "new":
            sk = sbm.skeleton(c.ws, c.cfg, a.target)
            out = Path(a.out) if a.out else sbm.STORE.dir(c.ws, a.target) / "draft.json"
            if out.exists():
                raise UserError(f"{out} exists; edit it, or pass --out")
            jsonio.write_json(out, sk)
            print(f"wrote {c.layout.rel(out)}: {len(sk['scenes'])} scenes for {a.target} v{sk['lesson_version']}; "
                  "write the narration (workflows/video.md), then `gv.py storyboard validate <file>`")
            return 0
        if a.action in ("validate", "save"):
            data = jsonio.read_json(Path(a.target))
            if data is None:
                raise UserError(f"{a.target} not found")
            if a.action == "validate":
                errors, warnings = sbm.check(c.ws, data, c.cfg)
                for e in errors:
                    print(f"ERROR {e}")
                for w in warnings:
                    print(f"WARN  {w}")
                if not errors:
                    wpm = c.cfg["video"]["speaking_wpm"]
                    secs, seen = sbm.narration_seconds(data, wpm), sbm.render_seconds(data, wpm)
                    print(f"OK: {len(data['scenes'])} scenes, about {secs:.0f} s of narration " + (
                        "in one render" if sbm.presenter(data) != "ends" else
                        f"in one voice recording; the presenter is on screen for about {seen:.0f} s of it (the render)"))
                else:
                    print(f"{len(errors)} error(s)")
                return 1 if errors else 0
            res = sbm.save(c.ws, data, c.cfg, a.note)
            for w in res["warnings"]:
                print(f"WARN  {w}")
            print(f"unchanged: identical to v{res['version']}" if not res["changed"]
                  else f"saved the {data['lesson_id']} storyboard v{res['version']} (draft): {res['path']}")
            return 0
        lid = a.target
        if a.action in ("approve", "request-changes"):
            if a.version is None:
                raise UserError(f"{a.action} needs --version (the version the user reviewed)")
            v = sbm.decide(c.ws, c.cfg, lid, a.version, "approve" if a.action == "approve" else "request-changes",
                           a.note, a.session)
            print(f"{lid} storyboard v{a.version} {v['status']}")
            return 0
        data, vrec = sbm.load(c.ws, lid, a.version)
        emit({"record": vrec, "storyboard": data}, True)
        return 0
    except sbm.StoryboardError as e:
        raise UserError(str(e)) from None


@guard
def cmd_video(a):
    from .. import video as vid
    from ..compose import ComposeError
    from .visibility import tell

    c = context(a)
    try:
        if a.action == "status":
            emit(vid.status(c.ws, a.lesson), True)
            return 0
        if a.action == "request":
            res = vid.request(c.ws, c.cfg, a.lesson, dry_run=a.dry_run, lang=a.lang)
            if a.json:
                emit(res, True)
                return 0
            _print_request(res)
            return 0 if res["action"] in ("requested", "would-request") else 1
        if a.action == "voice":
            if not a.audio or not a.words:
                raise UserError("video voice needs --audio (the recording) and --words (the times of its words)")
            res = vid.store_voice(c.ws, c.cfg, a.lesson, Path(a.audio), Path(a.words), lang=a.lang, dry_run=a.dry_run)
            if a.json:
                emit(res, True)
            else:
                print(f"{'dry run: would store' if a.dry_run else 'stored'} {res['path']}: {res['seconds']:.1f} s, "
                      f"{res['words']} words in {res['scenes']} scenes, the storyboard's words exactly")
                print("listen to the whole lesson with a stand-in presenter: "
                      f"gv.py video compose {a.lesson} --stand-in{' --lang ' + a.lang if a.lang else ''}")
            return 0
        if a.action in ("subtitles", "dub") and not a.lang:
            raise UserError(f"video {a.action} needs --lang")
        if a.action == "subtitles":
            from .documents import print_results

            res = vid.subtitles(c.ws, c.cfg, a.lesson, a.lang, burn=a.burn, force=a.force, dry_run=a.dry_run)
            if a.json:
                emit(res, True)
            else:
                print_results(res)
            if a.burn and not a.dry_run:
                tell(a, c, [r.get("id") for r in res])
            return 1 if any(r.get("problems") or r.get("action") == "refuse" for r in res) else 0
        if a.action == "dub":
            res = vid.dub(c.ws, c.cfg, a.lesson, a.lang, asset_id=a.asset_id, url=a.url, name=a.dub_language,
                          mode=a.mode, glossary_id=a.heygen_glossary, dry_run=a.dry_run)
            if a.json:
                emit(res, True)
                return 0
            _print_request(res)
            return 0 if res["action"] in ("requested", "would-request") else 1
        if a.stand_in and a.final:
            raise UserError("--stand-in makes review cuts only; the final video needs the real render")
        res = vid.compose_lesson(c.ws, c.cfg, a.lesson, stand_in=a.stand_in, final=a.final, force=a.force,
                                 dry_run=a.dry_run, lang=a.lang)
        if a.json:
            emit(res, True)
        else:
            _print_compose(res)
        if a.final and not a.dry_run:
            tell(a, c, [res.get("id")])
        return 1 if res.get("problems") or res.get("action") == "refuse" else 0
    except (vid.VideoError, ComposeError) as e:
        raise UserError(str(e)) from None


def _print_voice(r, phase):
    v = r["voice"]
    if v["action"] == "recorded":
        print(f"1. the voice is there: {v['path']} ({v['seconds']:.0f} s"
              + (f", from storyboard v{v['storyboard_version']}: the words are the same" if
                 v["storyboard_version"] != r["storyboard_version"] else "") + ")")
        return
    print(f"1. the voice, for the whole lesson: {v['request']}  [{v['tool']}, sha256 {v['request_sha256'][:12]}…]")
    if v.get("sent"):
        print(f"WARN  this exact request was already sent (approval {v['sent']}): store its recording with `gv.py video "
              "voice` instead of ordering it again")
    print(f"quote: {v['quote']}")
    if phase == "production":
        print("after the user's explicit yes in this session:\n"
              f"  gv.py approve --request {v['request']} --session ${{CLAUDE_SESSION_ID}} --quote \"<the quote>\" "
              "--words \"<their words>\"\n"
              f"then send its `input`, save the sound and the whole answer, and run\n"
              f"  gv.py video voice {r['lesson']} --audio FILE --words FILE")


def _print_request(r):
    if r["action"] == "would-request":
        if "words" in r:
            print(f"dry run: {r['lesson']} storyboard v{r['storyboard_version']} ({r.get('language')}): {r['words']} "
                  f"words, about {r['est_seconds']:.0f} s, run {r['run']}"
                  + (f"; the voice speaks the whole lesson, about {r['total_seconds']:.0f} s"
                     if r["presenter"] == "ends" else ""))
        else:
            print(f"dry run: dub {r['lesson']} storyboard v{r['storyboard_version']} into {r['dub_language']}, "
                  f"run {r['run']}")
        return
    if r.get("voice"):
        _print_voice(r, r.get("phase"))
        print("2. the presenter, for the beginning and the end:")
    if r["action"] == "duplicate":
        print(f"{r['key']} duplicate: {r['note']}. Nothing new to render; "
              + (f"`gv.py video compose {r['lesson']}` uses that render." if r.get("render_of") else
                 "compose from that render."))
        return
    if r["action"] == "needs-uploads":
        print(f"native composition needs uploaded media first for scenes {', '.join(r['needed'])}: each upload is "
              f"its own approved call; record the asset ids in {r['assets_file']}")
        return
    print(f"job {r['key']} ({r['ledger_status']}) in {r['run']}")
    print(f"request: {r['request']}  [{r['tool']}, sha256 {r['request_sha256'][:12]}…]")
    for w in r.get("script_warnings", []):
        print(f"WARN  {w}")
    print(f"quote: {r['quote']}")
    if r["phase"] != "production":
        print(f"phase {r['phase']}: the guard refuses every paid call; this request is for review only.")
    else:
        print("after the user's explicit yes in this session:\n"
              f"  ledger.py approve {r['run']} {r['key']} --request {r['request']} "
              "--session ${CLAUDE_SESSION_ID} --note \"<their words>\"")


def _print_compose(r):
    if r.get("action") == "would-compose":
        print(f"dry run: would compose {r['lesson']} storyboard v{r['storyboard_version']}"
              f"{' (final)' if r['final'] else ''}{' with a stand-in avatar' if r['stand_in'] else ''}")
        return
    if r.get("action") == "skip":
        print(f"skip  {r['path']} ({r.get('reason', 'unchanged')})")
        return
    label = {"review-cut": "review cut", "built": "final"}.get(r.get("action"), r.get("action"))
    qa = "QA FAIL" if r.get("problems") else "QA pass"
    print(f"{label}: {r['path']}  [{r.get('seconds', 0):.1f} s; {qa}]"
          + (f"  (stand-in avatar, {'estimated timing' if r.get('estimated_timing') else 'your real voice'})"
             if r.get("stand_in") else ""))
    for s in r.get("scenes", []):
        mark = " placeholder" if s["placeholder"] else ""
        print(f"  {s['id']:<5} layout {s['layout']}  {s['start']:6.2f}s +{s['seconds']:5.2f}s  "
              f"{s['audio']:<6} {s['transition']}{mark}")
    for p in r.get("problems", []):
        print(f"  QA FAIL: {p}")
    for w in r.get("warnings", []):
        print(f"  WARN: {w}")
    print(f"captions: {r['srt']}\nframes: {r['sheet']}")
