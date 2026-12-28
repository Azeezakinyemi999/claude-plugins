"""status, stale, update, module, batch, recover."""
from __future__ import annotations

from . import context, emit, guard


def register(sub):
    p = sub.add_parser("status", help="where the workspace stands")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_status)

    p = sub.add_parser("stale", help="everything outdated, why, and the next step for each")
    p.add_argument("lessons", nargs="*", help="only these lessons")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_stale)

    p = sub.add_parser("update", help="rebuild outdated or missing files that need no decision (spends nothing)")
    p.add_argument("lessons", nargs="*", help="only these lessons")
    p.add_argument("--only", help="comma list of deliverable ids, kinds (guide, slides, quiz, video ...), "
                                  "families, formats or languages; different sorts must all match "
                                  "(slides,fr = the French decks)")
    p.add_argument("--max", type=int, help="rebuild at most N files this run")
    p.add_argument("--force", action="store_true", help="also rebuild hand-edited files (keeps the edited copy)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_update)

    p = sub.add_parser("module", help="every free deliverable of a module's lessons, then its handbook")
    p.add_argument("module", help="module id, e.g. M-01")
    p.add_argument("--lang", help="language (default the curriculum's); needs approved translations")
    p.add_argument("--parts", default="docs,slides,assess", help="comma list of docs, slides, assess")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_module)

    p = sub.add_parser("batch", help="produce many lessons in a row; resumable; never requests a render")
    p.add_argument("--lessons", help="comma list of lesson ids")
    p.add_argument("--ready", action="store_true", help="every lesson with an approved version")
    p.add_argument("--lang", help="language (default each lesson's)")
    p.add_argument("--parts", default="docs,slides,assess", help="comma list of docs, slides, assess")
    p.add_argument("--max", type=int, help="process at most N lessons this run")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_batch)

    p = sub.add_parser("recover", help="after an interruption: what was left half-done and what to do")
    p.add_argument("--clean-temp", action="store_true",
                   help="remove leftover temporary files (.name.tmp, older than ten minutes)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_recover)


def _tell(a, c, ids=None):
    """What was finished and still needs its title, picture and posts."""
    from .visibility import tell

    if not a.dry_run:
        tell(a, c, ids)


def summary(c):
    from .. import approvals, deliverables as dl, lesson as ls

    m = c.ws.load()
    count = lambda items, key: {k: sum(1 for x in items if x.get(key) == k) for k in
                                sorted({x.get(key) for x in items if x.get(key)})}
    srcs = list(m["sources"].values())
    lessons = {}
    outdated = []
    for lid, r in m["lessons"].items():
        st = r["versions"][str(r["current_version"])]["status"]
        lessons[st] = lessons.get(st, 0) + 1
        approved = [int(v) for v, x in r["versions"].items() if x["status"] == "approved"]
        if approved and ls.staleness(c.ws, lid, max(approved)):
            outdated.append(lid)
    cur = m.get("curriculum")
    return {
        "workspace": str(c.ws.root),
        "phase": m["phase"]["current"],
        "curriculum": ({"version": cur["version"], "status": cur["status"], "title": cur["title"]} if cur else None),
        "sources": count(srcs, "status"),
        "sources_needing_action": sum(1 for s in srcs if s["status"] == "active" and s.get("extraction") in
                                      ("needs-read-tool", "needs-transcript", "unsupported", "error")),
        "lessons": lessons, "outdated_lessons": outdated,
        "deliverables": count([{"state": dl.state(c.ws, d, m, c.cfg)[0]} for d in m["deliverables"].values()], "state"),
        "deliverables_failing_qa": sorted(d["id"] for d in m["deliverables"].values()
                                          if (d.get("qa") or {}).get("automated") == "fail"),
        "open_issues": sum(1 for i in m["issues"].values() if i["status"] == "open"),
        "active_approvals": len(approvals.active(c.layout)),
        "translations": _translations(c),
        "videos": _videos(c, m),
        "spend": _spend(c, m),
        "published": sorted(did for did, d in m["deliverables"].items()
                            if dl.publication_state(d)["status"] == "published"),
        "last_qa": ((m.get("qa") or {}).get("runs") or [None])[-1],
        "without_visibility_pack": _visibility(c),
    }


def _visibility(c):
    """Names of the finished items that still wait for their visibility pack;
    None when they can't be listed. The rest of the status is shown anyway."""
    from .. import visibility as vis

    try:
        return [it.name + (" (documents)" if it.kind == "downloads" else "") for it in vis.due(c.ws, c.cfg)]
    except Exception:  # noqa: BLE001
        return None


def _spend(c, m):
    """What render jobs used, from the video ledgers (the record of costs)."""
    from ..ops import _jobs

    sent, credits, unmeasured = 0, 0.0, 0
    for by in m.get("videos", {}).values():
        for rec in by.values():
            if not (rec.get("key") and rec.get("run")):
                continue
            j = _jobs(c.layout.abs(rec["run"])).get(rec["key"]) or {}
            if j.get("video_id") or j.get("status") in ("submitting", "unknown"):
                sent += 1
                if j.get("credits") is None:
                    unmeasured += 1
                else:
                    credits += float(j["credits"])
    return {"renders_sent": sent, "credits_recorded": round(credits, 2), "renders_without_a_cost": unmeasured}


def _translations(c):
    from .. import translation as tr

    rows = tr.rows(c.ws, c.cfg)
    return {"approved": sum(1 for r in rows if r["approved"] and not r["outdated"]),
            "awaiting_fluent_review": sum(1 for r in rows if r["status"].startswith("draft")),
            "outdated": sum(1 for r in rows if r["outdated"])}


def _videos(c, m):
    from ..ops import _jobs

    out = {}
    for by in m.get("videos", {}).values():
        for rec in by.values():
            if rec.get("key") and rec.get("run"):
                st = (_jobs(c.layout.abs(rec["run"])).get(rec["key"]) or {}).get("status") or "unknown"
                out[st] = out.get(st, 0) + 1
    return out


@guard
def cmd_status(a):
    c = context(a)
    s = summary(c)
    if a.json:
        emit(s, True)
        return 0
    fmt = lambda d: ", ".join(f"{k} {v}" for k, v in d.items()) or "none"
    cur = s["curriculum"]
    print(f"workspace: {s['workspace']}")
    print(f"phase: {s['phase']}")
    print(f"curriculum: {('v%d %s -- %s' % (cur['version'], cur['status'], cur['title'])) if cur else 'not onboarded'}")
    n = s["sources_needing_action"]
    print(f"sources: {fmt(s['sources'])}" + (f"; {n} need{'s' if n == 1 else ''} your action" if n else ""))
    print(f"lessons: {fmt(s['lessons'])}" + (f"; outdated: {', '.join(s['outdated_lessons'])}"
                                             if s['outdated_lessons'] else ""))
    print(f"deliverables: {fmt(s['deliverables'])}" + (f"; failing automated QA: {', '.join(s['deliverables_failing_qa'])}"
                                                    if s["deliverables_failing_qa"] else ""))
    print(f"open issues: {s['open_issues']}; active spending approvals: {s['active_approvals']}")
    t = s["translations"]
    if any(t.values()):
        print(f"translations: {t['approved']} approved, {t['awaiting_fluent_review']} awaiting fluent review, "
              f"{t['outdated']} outdated")
    if s["videos"]:
        print(f"render jobs: {fmt(s['videos'])}")
    sp = s["spend"]
    print(f"spent: {sp['renders_sent']} render(s) sent to HeyGen" +
          (f", {sp['credits_recorded']:g} credits recorded" if sp["renders_sent"] else "") +
          (f" ({sp['renders_without_a_cost']} without a recorded cost)" if sp["renders_without_a_cost"] else ""))
    if s["published"]:
        print(f"recorded as posted by you: {', '.join(s['published'])}")
    v = s["without_visibility_pack"]
    if v is None:
        print("the list of finished items could not be read: run `gv.py visibility due` to see why")
    elif v:
        print(f"finished, still without a visibility pack: {'; '.join(v[:4])}"
              + (f" and {len(v) - 4} more" if len(v) > 4 else "") + " (`gv.py visibility due`)")
    q = s["last_qa"]
    print("last QA run: " + (f"{q['at']} ({q['scope']}): automated {fmt(q['automated'])}; human {fmt(q['human'])}"
                             if q else "none (`gv.py qa run --write`)"))


def _csv(x):
    return [p.strip() for p in x.split(",") if p.strip()] if x else None


def _print_stale(items):
    if not items:
        print("nothing is outdated")
        return
    for x in items:
        tag = "auto" if x.get("auto") else "needs you"
        print(f"{x['what']:22} {x['id']}  [{tag}]")
        for r in x["reasons"][:3]:
            print(f"    - {r}")
        print(f"    next: {x['next']}")


@guard
def cmd_stale(a):
    from .. import ops

    c = context(a)
    items = ops.stale(c.ws, c.cfg, a.lessons or None)
    if a.json:
        emit(items, True)
    else:
        _print_stale(items)
        auto = sum(1 for x in items if x.get("auto"))
        if items:
            print(f"{len(items)} outdated; {auto} can be rebuilt with `gv.py update`, {len(items) - auto} need you")
    return 0


@guard
def cmd_update(a):
    from .. import ops

    c = context(a)
    res = ops.update(c.ws, c.cfg, a.lessons or None, _csv(a.only), a.dry_run, a.max, a.force)
    done = res.get("rebuilt", res.get("would_rebuild", []))
    if a.json:
        emit(res, True)
        _tell(a, c, [r.get("id") for x in done for r in x["results"]])
        return 1 if res["failed"] else 0
    verb = "would rebuild" if a.dry_run else "rebuilt"
    for x in done:
        for r in x["results"]:
            print(f"{verb:14} {r.get('id')}  {r.get('path') or ''}  [{r.get('action')}"
                  + (f"; QA {r['qa']}" if r.get("qa") else "") + "]")
    for x in res["failed"]:
        print(f"FAILED         {x['id']}: {x['error']}")
    if res["waiting"] or res["other_outdated"]:
        print("needs you first:")
        _print_stale(res["waiting"] + res["other_outdated"])
    print(f"{len(done)} {verb}, {len(res['failed'])} failed, "
          f"{len(res['waiting']) + len(res['other_outdated'])} waiting for a decision")
    _tell(a, c, [r.get("id") for x in done for r in x["results"]])
    return 1 if res["failed"] else 0


def _print_rows(rows):
    for r in rows:
        def counts(v):
            made = f"{v['would_build']} would be built" if "would_build" in v else f"{v.get('built', 0)} built"
            return f" ({made}, {v.get('unchanged', 0)} unchanged)"
        parts = ", ".join(f"{k} {v['status']}" + (counts(v) if v["status"] == "ok" else "")
                          for k, v in r.get("parts", {}).items())
        print(f"{r['lesson']:10} {r['status']:8} {parts}")
        for n in r.get("needs", []):
            print(f"    needs: {n}")
        if r.get("video"):
            print(f"    video: {r['video']}")


@guard
def cmd_module(a):
    from .. import ops

    c = context(a)
    res = ops.module(c.ws, c.cfg, a.module, a.lang, tuple(_csv(a.parts) or ops.PARTS), a.dry_run)
    if a.json:
        emit(res, True)
    else:
        print(f"module {res['module']} ({res['language']})" + (" -- dry run" if a.dry_run else ""))
        _print_rows(res["lessons"])
        hb = res["handbook"]
        print(f"handbook: {hb['status']}" + (f" -- {hb['detail']}" if hb.get("detail") else
                                              f" ({', '.join(hb.get('files', []))})"))
        print("nothing was requested from HeyGen; renders need their own quote and yes")
    _tell(a, c)
    return 1 if any(r["status"] == "failed" for r in res["lessons"]) else 0


@guard
def cmd_batch(a):
    from .. import ops

    c = context(a)
    res = ops.batch(c.ws, c.cfg, _csv(a.lessons), a.ready, a.lang, tuple(_csv(a.parts) or ops.PARTS), a.max,
                    a.dry_run)
    if a.json:
        emit(res, True)
    else:
        _print_rows(res["lessons"])
        if res["not_reached"]:
            print(f"not reached (--max): {', '.join(res['not_reached'])}; run the batch again to continue")
        print("nothing was requested from HeyGen; renders need their own quote and yes")
    _tell(a, c)
    return 1 if any(r["status"] == "failed" for r in res["lessons"]) else 0


@guard
def cmd_recover(a):
    from .. import ops

    c = context(a)
    res = ops.recover(c.ws, c.cfg, a.clean_temp)
    if a.json:
        emit(res, True)
        return 0 if res["ok"] else 1
    for e in res["manifest"]:
        print(f"manifest: {e}")
    for t in res["temp_files"]:
        print(f"temp file: {t['path']} ({t['age_s']} s old)" + (" -- removed" if t.get("removed") else ""))
    for j in res["jobs"]:
        print(f"render job {j['key']} ({j['lesson']} video {j['video']}): {j['status']} -- {j['next']}")
    for f in res["files"]:
        print(f"file {f['id']}: {f['problem']} -- {f['next']}")
    for v in res["versions"]:
        print(f"{v['what']}: {v['problem']} ({v['path']})")
    for ap in res["approvals"]:
        print(f"active spending approval {ap['id']} for {ap['tool']} (job {ap['job']}), expires {ap['expires_at']}")
    print("OK: nothing left half-done" if res["ok"] else "the items above need attention")
    return 0 if res["ok"] else 1
