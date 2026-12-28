"""glossary: show, sync, validate, approve.
translate: languages, new, check, save, approve, request-changes, status, show."""
from __future__ import annotations

import re
from pathlib import Path

from . import UserError, context, emit, guard

KIND_CHOICES = ["lesson", "assessment", "storyboard", "captions", "labels"]


def register(sub):
    p = sub.add_parser("glossary", help="the shared terminology glossary and its approved translations")
    p.add_argument("action", choices=["show", "sync", "validate", "approve"])
    p.add_argument("--lang", help="show/approve: the target language")
    p.add_argument("--terms", help="approve: comma list of term ids (default: with --all, every term)")
    p.add_argument("--all", action="store_true", help="approve: every term with a translation into --lang")
    p.add_argument("--reviewer", help="approve: the fluent reviewer's name (a person, never the assistant)")
    p.add_argument("--note", default="", help="approve: the user's words")
    p.add_argument("--session", help="approve: ${CLAUDE_SESSION_ID}")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_glossary)

    t = sub.add_parser("translate", help="translations of approved lessons, assessments, storyboards, captions "
                                         "and labels: draft, check, save, fluent review")
    t.add_argument("action", choices=["languages", "new", "check", "save", "approve", "request-changes", "status",
                                      "show"])
    t.add_argument("target", nargs="*", help="new/approve/request-changes/show: KIND [LESSON]; check/save: FILE; "
                                             "status: [LESSON]")
    t.add_argument("--lang", help="target language, e.g. fr or pt-BR")
    t.add_argument("--reviewer", help="approve: the fluent reviewer's name (a person, never the assistant)")
    t.add_argument("--note", default="", help="save: what changed; approve/request-changes: the user's words")
    t.add_argument("--session", help="approve: ${CLAUDE_SESSION_ID}")
    t.add_argument("--version", type=int, help="approve/show: the source version")
    t.add_argument("--revision", type=int, help="approve/show: the translation revision")
    t.add_argument("--drafted-by", default="claude", help="save: who drafted it (default claude)")
    t.add_argument("--out", help="new: where to write the draft")
    t.add_argument("--json", action="store_true")
    t.set_defaults(fn=cmd_translate)


def _print_checks(errors, warnings):
    for e in errors:
        print(f"ERROR {e}")
    for w in warnings:
        print(f"WARN  {w}")


@guard
def cmd_glossary(a):
    from .. import glossary as gl

    c = context(a)
    try:
        if a.action == "validate":
            errors, warnings = gl.validate_file(c.ws, c.cfg)
            _print_checks(errors, warnings)
            print("OK" if not errors else f"{len(errors)} error(s)")
            return 1 if errors else 0
        if a.action == "sync":
            res = gl.sync(c.ws, c.cfg, a.dry_run)
            emit(res, a.json, f"{'would add' if a.dry_run else 'added'} {len(res['added'])} term(s) "
                              f"({', '.join(res['added']) or 'none'}); {res['terms']} in {res['path']}. Propose "
                              "translations in that file; a fluent reviewer approves them with `glossary approve`.")
            return 0
        if a.action == "approve":
            if not a.lang:
                raise UserError("glossary approve needs --lang")
            if not a.terms and not a.all:
                raise UserError("name the terms the reviewer approved (--terms T001,T002) or pass --all")
            ids = [x.strip() for x in a.terms.split(",")] if a.terms else None
            done = gl.approve(c.ws, c.cfg, a.lang, ids, a.reviewer, a.note, a.session)
            print(f"approved {len(done)} {a.lang} term translation(s): {', '.join(done)}")
            return 0
        data = gl.load(c.ws, c.cfg)
        if not a.lang:
            if a.json:
                emit(data, True)
                return 0
            print(f"do not translate: {', '.join(data['do_not_translate']) or 'none'}")
            for t in data["terms"]:
                langs = ", ".join(sorted(t["translations"])) or "no translations"
                print(f"{t['id']}  {t['term']:<28} {langs}")
            return 0
        eff = gl.effective(c.ws, c.cfg, a.lang)
        if a.json:
            emit(eff, True)
            return 0
        for r in eff["terms"]:
            tx = (r["approved"] or r["proposed"] or {}).get("text", "")
            print(f"{r['id']}  {r['term']:<28} {r['state']:<23} {tx}")
        return 0
    except gl.GlossaryError as e:
        raise UserError(str(e)) from None


@guard
def cmd_translate(a):
    from .. import jsonio, langsupport
    from .. import translation as tr

    c = context(a)
    try:
        if a.action == "languages":
            langs = [a.lang] if a.lang else [x for x in c.cfg["languages"]["enabled"]
                                             if x != c.cfg["languages"]["default"]]
            rows = [langsupport.summary(x, c.cfg["video"]["voice_engine"]) for x in langs]
            if a.json:
                emit(rows, True)
                return 0
            if not rows:
                print("no other language is enabled (languages.enabled in gradvault.toml)")
            for r in rows:
                v, d = r["voice"], r["dubbing"]
                print(f"{r['language']}: {r['script']} script{', right to left' if r['rtl'] else ''}")
                if v["own_voice"]:
                    head = f"  your voice ({v['engine']}): listed"
                elif v["unverified"]:
                    head = (f"  voice engine {v['engine']}: listed, but NOT verified to sound like your voice "
                            "(only if the user chooses it after a sample)")
                else:
                    head = f"  your voice ({v['engine']}): NOT listed"
                others = r.get("unverified_engines") or []
                print(head + (f"; other engines listed: {', '.join(others)} (not verified to sound like your voice; "
                              "the user's choice)" if others and not v["own_voice"] else ""))
                print(f"  dubbing: {('on your plan as ' + repr(d['name'])) if d['on_plan'] else 'not on your plan'}")
                print("  routes: " + "; ".join(r["routes"]))
            if rows:
                print(f"(as HeyGen reported on {rows[0]['checked']}; re-check with get_video_voice_capabilities and "
                      "list_video_translation_languages before relying on it)")
            return 0
        if a.action == "status":
            rows = tr.rows(c.ws, c.cfg, a.target[0] if a.target else None, a.lang)
            if a.json:
                emit(rows, True)
                return 0
            for r in rows:
                flag = "OUTDATED" if r["outdated"] else ""
                print(f"{r['kind']:<10} {r['lesson']:<8} {r['language']:<6} {r['current']:<7} {r['status']:<28} "
                      f"approved: {r['approved'] or '-':<6} {('by ' + r['reviewer']) if r['reviewer'] else '':<24} {flag}")
                for why in r["outdated"]:
                    print(f"    {why}")
            print(f"{len(rows)} translation(s)")
            return 0
        if a.action in ("check", "save"):
            if len(a.target) != 1:
                raise UserError(f"translate {a.action} needs one FILE")
            f = Path(a.target[0])
            m = re.fullmatch(r"labels\.([A-Za-z0-9-]+)\.json", f.name)
            if m:
                if a.action == "save":
                    raise UserError("labels are not saved as revisions: check them, then a fluent reviewer "
                                    f"approves the file (`translate approve labels --lang {m.group(1)}`)")
                errors, warnings = tr.labels_check(c.ws, c.cfg, m.group(1))
                _print_checks(errors, warnings)
                print("OK" if not errors else f"{len(errors)} error(s)")
                return 1 if errors else 0
            data = jsonio.read_json(f)
            if data is None:
                raise UserError(f"{f} not found")
            if a.action == "check":
                errors, warnings, info = tr.check(c.ws, c.cfg, data)
                _print_checks(errors, warnings)
                print(f"OK: {info.get('fields', 0)} text field(s) checked" if not errors else f"{len(errors)} error(s)")
                return 1 if errors else 0
            res = tr.save(c.ws, c.cfg, data, a.note, a.drafted_by)
            for w in res["warnings"]:
                print(f"WARN  {w}")
            if not res["changed"]:
                print(f"unchanged: identical to v{res['version']} r{res['revision']} ({res['status']})")
            else:
                print(f"saved {data['language']} r{res['revision']} of v{res['version']} (draft, needs fluent review): "
                      f"{res['path']}\nreview sheet for the fluent reviewer: {res['review_sheet']}")
            return 0
        if not a.target or a.target[0] not in KIND_CHOICES:
            raise UserError(f"translate {a.action} needs KIND first: one of {', '.join(KIND_CHOICES)}")
        kind = a.target[0]
        if not a.lang:
            raise UserError(f"translate {a.action} needs --lang")
        if kind == "labels":
            if a.action == "new":
                p = tr.labels_new(c.ws, c.cfg, a.lang)
                print(f"wrote {c.layout.rel(p)}: translate every value (keep {{placeholders}}), then "
                      f"`gv.py translate check {c.layout.rel(p)}`")
                return 0
            if a.action == "approve":
                rec = tr.labels_approve(c.ws, c.cfg, a.lang, a.reviewer, a.note, a.session)
                print(f"{a.lang} labels approved by {rec['approval']['reviewer']}")
                return 0
            if a.action == "show":
                emit(jsonio.read_json(tr.labels_path(c.ws, a.lang)), True)
                return 0
            raise UserError("labels have new, check, approve and show")
        if len(a.target) != 2:
            raise UserError(f"translate {a.action} {kind} needs the lesson id, e.g. L-01-01")
        lid = a.target[1]
        if a.action == "new":
            sk = tr.skeleton(c.ws, c.cfg, kind, lid, a.lang)
            out = Path(a.out) if a.out else tr.draft_path(c.ws, kind, lid, a.lang)
            if out.exists():
                raise UserError(f"{out} exists; edit it, or pass --out")
            jsonio.write_json(out, sk)
            from .. import glossary as gl

            eff = gl.effective(c.ws, c.cfg, a.lang)
            terms = [r for r in eff["terms"] if r["state"] != "missing" or lid in (r.get("lessons") or [])]
            print(f"wrote {c.layout.rel(out)}: translate the wording only (ids, sources, quotes, answers and timings "
                  f"stay as they are), then `gv.py translate check {c.layout.rel(out)}`")
            print(f"do not translate: {', '.join(eff['do_not_translate']) or 'none'}")
            for r in terms:
                tx = (r["approved"] or r["proposed"] or {}).get("text", "(no translation yet)")
                print(f"  {r['id']} {r['term']!r} -> {tx!r} [{r['state']}]")
            return 0
        if a.action in ("approve", "request-changes"):
            v = tr.decide(c.ws, c.cfg, kind, lid, a.lang, "approve" if a.action == "approve" else "request-changes",
                          a.note, a.reviewer, a.session, a.version, a.revision)
            print(f"{lid} {kind} {a.lang} v{v['version']} r{v['revision']} {v['status']}"
                  + (f" (reviewer: {v['approval']['reviewer']})" if v["status"] == "approved" else ""))
            return 0
        data, rec = tr.load(c.ws, kind, lid, a.lang, a.version, a.revision)
        emit({"record": rec, "translation": data}, True)
        return 0
    except tr.TranslationError as e:
        raise UserError(str(e)) from None
