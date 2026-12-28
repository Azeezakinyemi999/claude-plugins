#!/usr/bin/env python3
"""Job ledger for gradvault-video-production.

One record per video job, so a retry or a resumed run never renders a video
that already exists. Each run folder holds jobs.json; the output root (the
run folder's parent) holds ledger-index.json, which lists every job of every
run, so the same script is not rendered twice across runs either.

A job key is a hash of the normalized script text + avatar look + voice +
aspect ratio. The same script with the same presenter is the same video.

Statuses and allowed moves:
  planned    -> approved | cancelled
  approved   -> submitting | cancelled
  submitting -> submitted (with --video-id) | unknown | failed
  submitted  -> processing | completed | failed
  processing -> processing | completed | failed
  completed  -> downloaded
  unknown    -> submitted (reconciled, with --video-id) | failed | cancelled
  failed     -> cancelled   (re-render only via `approve --reapprove` or `retry-engine`)

A bound approval (approve --request --session) must match the job it covers:
the tool for its kind, the job's look, voice, aspect and frozen script. A yes
expires after APPROVAL_TTL_HOURS. Re-approving a job whose last submission
has an unknown outcome (or failed without a video id) needs two `reconcile
--not-found` lookups at least a minute apart: never resubmit blind.
  duplicate, downloaded, cancelled: final

Commands (run `ledger.py COMMAND -h`):
  init RUN           create RUN/jobs.json, the index and the output root's .gitignore
  add RUN ...        register a frozen script as a job; flags duplicates
  approve RUN KEY..  record the user's yes for these jobs; with --request FILE and
                     --session ID (one key) it also binds the yes to that exact
                     request, so the guard hook lets exactly one submission through
  gate RUN KEY       may this job be submitted now? exit 0 SUBMIT, 2 RECONCILE, 1 BLOCKED
  mark RUN KEY ...   move a job to a new status and record IDs, URLs, errors
  reconcile RUN KEY  record a lookup_videos result: --found VIDEO_ID or --not-found
  retry-engine ...   HeyGen's one documented re-create after "Voice engine not supported"
  show RUN [KEY]     print the ledger (or one job) as JSON
  report RUN         status table as Markdown; --write updates RUN/STATUS.md
  verify RUN         consistency checks; exit 1 on any problem

Every command that writes accepts --dry-run. Standard library only.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys

FINAL = {"downloaded", "cancelled", "duplicate"}
IN_FLIGHT = {"submitting", "submitted", "processing", "unknown"}
DONE = {"completed", "downloaded"}
MOVES = {
    "planned": {"approved", "cancelled"},
    "approved": {"submitting", "cancelled"},
    "submitting": {"submitted", "unknown", "failed"},
    "submitted": {"processing", "completed", "failed"},
    "processing": {"processing", "completed", "failed"},
    "completed": {"downloaded"},
    "unknown": {"submitted", "failed", "cancelled"},
    "failed": {"cancelled"},
    "downloaded": set(),
    "cancelled": set(),
    "duplicate": set(),
}
SIGNED = re.compile(r"(Signature=|Expires=|X-Amz-|Key-Pair-Id=)", re.I)
KIND_TOOL = {"avatar": "create_video_from_avatar", "multiscene": "create_video_from_studio",
             "translation": "create_video_translation"}
APPROVAL_TTL_HOURS = 12
LOCK_TIMEOUT_S = 10.0
RECONCILE_GAP_S = 60
ENGINE_ERROR = re.compile(r"voice engine[^.]*not supported|not supported[^.]*voice engine", re.I)
WRITERS = ("add", "approve", "mark", "reconcile", "retry-engine")
NOTES_MARK = "<!-- notes: everything below this line is kept when the report is rewritten -->"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def _drop_nulls(obj):
    if isinstance(obj, dict):
        return {k: _drop_nulls(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_drop_nulls(v) for v in obj]
    return obj


def request_sha256(tool, tool_input):
    """Hash binding an approval to one exact request. Must match
    gradvault-content-production's gvlib.jsonio.request_sha256."""
    name = tool.rsplit("__", 1)[-1] if "__" in tool else tool
    text = json.dumps(_drop_nulls({"tool": name, "input": tool_input}), sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def usable_session(session):
    s = str(session or "").strip()
    return bool(s) and "${" not in s and s.lower() not in ("none", "null")


def read_request(path):
    """A request file: {"tool": "<tool name>", "input": {...exact tool arguments...}}."""
    with open(path, encoding="utf-8") as f:
        req = json.load(f)
    if not isinstance(req, dict) or "tool" not in req or not isinstance(req.get("input"), dict):
        sys.exit(f"error: {path} must hold {{\"tool\": ..., \"input\": {{...}}}}")
    return req


def norm_script(text):
    return re.sub(r"\s+", " ", text).strip()


def _sha_text(text):
    return hashlib.sha256(norm_script(text).encode()).hexdigest()


def _parse_ts(ts):
    return datetime.datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def _age_s(ts):
    return (datetime.datetime.now(datetime.timezone.utc) - _parse_ts(ts)).total_seconds()


class LockTimeout(Exception):
    pass


class _Locked:
    """Exclusive lock on PATH + '.lock' (released when the process ends,
    even after a crash), waiting at most LOCK_TIMEOUT_S."""

    def __init__(self, path, timeout=LOCK_TIMEOUT_S):
        self.path, self.timeout, self.fh = path + ".lock", timeout, None

    def __enter__(self):
        import fcntl
        import time

        d = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(d, exist_ok=True)
        self.fh = open(self.path, "a+")
        end = time.monotonic() + self.timeout
        while True:
            try:
                fcntl.flock(self.fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.monotonic() > end:
                    self.fh.close()
                    raise LockTimeout(f"{self.path} is held by another command")
                time.sleep(0.05)

    def __exit__(self, *exc):
        import fcntl

        fcntl.flock(self.fh.fileno(), fcntl.LOCK_UN)
        self.fh.close()


def _engine_free(inp):
    """The request without its voice-engine settings (all that a voice-engine
    fallback may change)."""
    x = json.loads(json.dumps(inp))
    (x.get("voiceSettings") or {}).pop("engine_settings", None)
    for sc in x.get("scenes") or []:
        for holder in (sc, sc.get("input") or {}):
            (holder.get("voice_settings") or {}).pop("engine_settings", None)
    return _drop_nulls(x)


def _spec(run, job):
    """key: value lines of a dub job's frozen spec file."""
    try:
        with open(os.path.join(run, job["script_file"]), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return {}
    return dict(l.split(": ", 1) for l in text.splitlines() if ": " in l)


def request_problems(run, key, job, tool, inp):
    """Does this request make exactly the job that was registered and
    frozen? [] when it does."""
    out = []
    name = tool.rsplit("__", 1)[-1]
    want = KIND_TOOL.get(job.get("kind") or "avatar")
    if name != want:
        return [f"job {key} is a {job.get('kind') or 'avatar'} job, made with {want}, not {name}"]
    if not isinstance(inp, dict):
        return ["the request input is not an object"]
    if not str(inp.get("title", "")).startswith(key):
        out.append(f"the request title must start with the job key {key}")
    if name == "create_video_from_avatar":
        if inp.get("avatarId") != job["look"]:
            out.append(f"avatarId {inp.get('avatarId')!r} is not the job's look {job['look']!r}")
        if inp.get("voiceId") != job["voice"]:
            out.append(f"voiceId {inp.get('voiceId')!r} is not the job's voice {job['voice']!r}")
        if _sha_text(str(inp.get("script", ""))) != job["script_sha256"]:
            out.append("the script differs from the job's frozen script.txt")
        if inp.get("aspectRatio") != job["aspect"]:
            out.append(f"aspectRatio {inp.get('aspectRatio')!r} is not the job's {job['aspect']!r}")
    elif name == "create_video_from_studio":
        texts = []
        for i, sc in enumerate(inp.get("scenes") or []):
            if sc.get("type") == "avatar_video":
                x = sc.get("input") or {}
                if x.get("avatar_id") != job["look"]:
                    out.append(f"scenes[{i}] avatar_id is not the job's look")
                if x.get("voice_id") != job["voice"]:
                    out.append(f"scenes[{i}] voice_id is not the job's voice")
                texts.append(str(x.get("script", "")))
            elif sc.get("script"):
                if sc.get("voice_id") != job["voice"]:
                    out.append(f"scenes[{i}] voice_id is not the job's voice")
                texts.append(str(sc["script"]))
        if _sha_text(" ".join(texts)) != job["script_sha256"]:
            out.append("the scenes' narration differs from the job's frozen script.txt")
        if inp.get("aspectRatio") != job["aspect"]:
            out.append(f"aspectRatio {inp.get('aspectRatio')!r} is not the job's {job['aspect']!r}")
    else:
        spec = _spec(run, job)
        if spec.get("language") and inp.get("outputLanguages") != [spec["language"]]:
            out.append(f"outputLanguages must be exactly [{spec['language']!r}] as registered")
        if spec.get("mode") and inp.get("mode") != spec["mode"]:
            out.append(f"mode must be {spec['mode']!r} as registered")
    return out


def _reconciled(job):
    """Two not-found lookups, a minute apart, since the last attempt began."""
    start = job["attempts"][-1].get("started") if job["attempts"] else None
    miss = [x for x in job.get("lookups", []) if x["result"] == "not-found" and (not start or x["at"] >= start)]
    return len(miss) >= 2 and (_parse_ts(miss[-1]["at"]) - _parse_ts(miss[0]["at"])).total_seconds() >= RECONCILE_GAP_S


def job_key(script, look, voice, aspect):
    h = hashlib.sha256("\x1f".join([norm_script(script), look, voice, aspect]).encode("utf-8"))
    return "gv-" + h.hexdigest()[:8]


def load(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save(path, data, dry):
    if dry:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def paths(run):
    run = os.path.normpath(run)
    root = os.path.dirname(os.path.abspath(run))
    return run, os.path.join(run, "jobs.json"), os.path.join(root, "ledger-index.json"), root


def load_run(run):
    run, jp, ip, root = paths(run)
    if not os.path.exists(jp):
        sys.exit(f"error: {jp} not found; run `ledger.py init {run}` first")
    return run, jp, ip, load(jp, None), load(ip, {"jobs": {}})


def sync_index(index, ledger, key):
    job = ledger["jobs"][key]
    entries = index["jobs"].setdefault(key, [])
    mine = [e for e in entries if e["run"] == ledger["run"] and e["slug"] == job["slug"]]
    entry = mine[0] if mine else {"run": ledger["run"], "slug": job["slug"]}
    entry.update(status=job["status"], video_id=job.get("video_id"), updated=now())
    if not mine:
        entries.append(entry)


def others(index, ledger, key):
    return [e for e in index["jobs"].get(key, [])
            if not (e["run"] == ledger["run"] and e["slug"] == ledger["jobs"][key]["slug"])]


def get_job(ledger, key):
    if key not in ledger["jobs"]:
        sys.exit(f"error: no job {key} in this run")
    return ledger["jobs"][key]


# ---------------------------------------------------------------- commands

def cmd_init(a):
    run, jp, ip, root = paths(a.run)
    actions = []
    if not os.path.exists(jp):
        actions.append(f"create {jp}")
    if not os.path.exists(ip):
        actions.append(f"create {ip}")
    gi = os.path.join(root, ".gitignore")
    if not os.path.exists(gi):
        actions.append(f"create {gi} (keeps *.mp4/*.webm out of git)")
    for act in actions:
        print(("would " if a.dry_run else "") + act)
    if a.dry_run:
        return
    os.makedirs(run, exist_ok=True)
    if not os.path.exists(jp):
        save(jp, {"run": os.path.basename(run), "created": now(), "input": a.input or "", "jobs": {}}, False)
    if not os.path.exists(ip):
        save(ip, {"jobs": {}}, False)
    if not os.path.exists(gi):
        with open(gi, "w", encoding="utf-8") as f:
            f.write("# Written by gradvault-video-production: rendered media stay out of git.\n*.mp4\n*.webm\n")
    if not actions:
        print("already initialized")


def cmd_add(a):
    run, jp, ip, ledger, index = load_run(a.run)
    with open(a.script, encoding="utf-8") as f:
        script = f.read()
    if not norm_script(script):
        sys.exit("error: script is empty")
    key = job_key(script, a.look, a.voice, a.aspect)
    if key in ledger["jobs"]:
        j = ledger["jobs"][key]
        print(f"{key} {j['status']} (already in this run as {j['slug']})")
        return
    clash = [e for e in index["jobs"].get(key, []) if e["status"] in IN_FLIGHT | DONE]
    status = "planned"
    note = ""
    if clash and not a.allow_rerender:
        status = "duplicate"
        c = clash[0]
        note = f"same script, look, voice and aspect as {c['run']}/{c['slug']} ({c['status']}, video {c.get('video_id') or 'n/a'})"
    elif clash:
        note = "deliberate re-render: " + a.allow_rerender
    job = {"slug": a.slug, "title": a.title, "kind": a.kind, "script_file": os.path.relpath(a.script, run),
           "rerender": a.allow_rerender or None,
           "script_sha256": hashlib.sha256(norm_script(script).encode()).hexdigest(),
           "words": len(script.split()), "est_seconds": a.est_seconds,
           "look": a.look, "voice": a.voice, "aspect": a.aspect, "status": status,
           "note": note, "video_id": None, "page_url": None, "duration": None, "credits": None,
           "engine": None, "fallback_used": False, "approvals": [], "attempts": [],
           "files": [], "created": now(), "updated": now()}
    ledger["jobs"][key] = job
    if status != "duplicate":
        sync_index(index, ledger, key)
    print(f"{key} {status}" + (f" -- {note}" if note else ""))
    if a.dry_run:
        print("dry run: nothing written")
    save(jp, ledger, a.dry_run)
    save(ip, index, a.dry_run)


def cmd_approve(a):
    run, jp, ip, ledger, index = load_run(a.run)
    bind = None
    if a.request or a.session:
        if not (a.request and a.session):
            sys.exit("error: --request and --session go together")
        if len(a.keys) != 1:
            sys.exit("error: --request binds one job; approve one key at a time")
        if not usable_session(a.session):
            sys.exit("error: --session needs the real session id (${CLAUDE_SESSION_ID} expanded)")
        req = read_request(a.request)
        title = str(req["input"].get("title", ""))
        if not title.startswith(a.keys[0]):
            sys.exit(f"error: the request title must start with the job key {a.keys[0]} (got {title!r})")
        bad = request_problems(run, a.keys[0], get_job(ledger, a.keys[0]), req["tool"], req["input"])
        if bad:
            sys.exit("error: this request does not make the registered job:\n  - " + "\n  - ".join(bad))
        bind = {"tool": req["tool"].rsplit("__", 1)[-1], "request_sha256": request_sha256(req["tool"], req["input"]),
                "request_file": os.path.relpath(a.request, run), "session": a.session}
    for key in a.keys:
        j = get_job(ledger, key)
        if j["status"] == "planned":
            pass
        elif j["status"] == "approved" and bind:
            pass  # a fresh yes in this session, e.g. on resume; it replaces the earlier binding
        elif j["status"] in ("failed", "unknown") and a.reapprove:
            blind = j["status"] == "unknown" or not (j["attempts"] and j["attempts"][-1].get("video_id"))
            if blind and not _reconciled(j):
                sys.exit(f"error: {key}'s last submission may have reached HeyGen. Look it up first: "
                         f"lookup_videos with title {key}, then `ledger.py reconcile RUN {key} --not-found` "
                         f"(twice, at least {RECONCILE_GAP_S} s apart) or `--found VIDEO_ID`")
            print(f"{key}: {j['status']} -- re-approving because: {a.reapprove}")
        else:
            hint = " (needs --reapprove REASON)" if j["status"] in ("failed", "unknown") else ""
            sys.exit(f"error: {key} is {j['status']}; cannot approve{hint}")
        rec = {"at": now(), "note": a.note, "reapprove": a.reapprove or None}
        if bind:
            rec.update(bind)
            # Each bound yes lets exactly one more submission past the guard hook.
            j["spend_allowance"] = int(j.get("hook_spends", 0)) + 1
        j["approvals"].append(rec)
        j["status"] = "approved"
        j["updated"] = now()
        sync_index(index, ledger, key)
        print(f"{key} approved" + (f" (bound to request {bind['request_sha256'][:12]}…, this session)" if bind else ""))
    save(jp, ledger, a.dry_run)
    save(ip, index, a.dry_run)


def cmd_gate(a):
    run, jp, ip, ledger, index = load_run(a.run)
    j = get_job(ledger, a.key)
    if j["status"] in ("submitting", "unknown"):
        print(f"RECONCILE: {a.key} is {j['status']} -- look it up by its key before any retry")
        sys.exit(2)
    if j["status"] != "approved":
        print(f"BLOCKED: {a.key} is {j['status']}, not approved")
        sys.exit(1)
    # A deliberate re-render (add --allow-rerender) may repeat a finished video,
    # never one that is still in flight.
    blocking = IN_FLIGHT if j.get("rerender") else IN_FLIGHT | DONE
    live = [e for e in others(index, ledger, a.key) if e["status"] in blocking]
    if live:
        e = live[0]
        print(f"BLOCKED: same job is {e['status']} in {e['run']}/{e['slug']} (video {e.get('video_id') or 'n/a'})")
        sys.exit(1)
    succeeded = [t for t in j["attempts"] if t.get("status") in DONE]
    if succeeded:
        print(f"BLOCKED: {a.key} already has a successful attempt ({succeeded[0].get('video_id')})")
        sys.exit(1)
    appr = j["approvals"][-1] if j["approvals"] else {}
    if appr.get("request_sha256") and int(j.get("hook_spends", 0)) >= int(j.get("spend_allowance", 0)):
        print(f"BLOCKED: {a.key}'s approval was already used; poll or reconcile, or ask the user again")
        sys.exit(1)
    if appr.get("at") and _age_s(appr["at"]) > APPROVAL_TTL_HOURS * 3600:
        print(f"BLOCKED: {a.key}'s approval is older than {APPROVAL_TTL_HOURS} h; ask the user again")
        sys.exit(1)
    print(f"SUBMIT: {a.key} ({j['slug']})")


def cmd_mark(a):
    run, jp, ip, ledger, index = load_run(a.run)
    j = get_job(ledger, a.key)
    old, new = j["status"], a.status
    if new not in MOVES.get(old, set()):
        sys.exit(f"error: {a.key} cannot move {old} -> {new}")
    if a.page_url and SIGNED.search(a.page_url):
        sys.exit("error: that looks like a signed, expiring media URL; store the HeyGen video page URL instead")
    if new == "submitting":
        # A new attempt starts clean; earlier attempts keep their IDs in the history.
        j.update(video_id=None, page_url=None, duration=None, error=None)
        j["attempts"].append({"n": len(j["attempts"]) + 1, "started": now(), "status": "submitting",
                              "video_id": None, "engine": a.engine or j.get("engine"), "error": None})
    if new == "submitted" and not (a.video_id or j.get("video_id")):
        sys.exit("error: submitted needs --video-id")
    if new == "downloaded" and not a.dry_run:
        vid = os.path.join(run, "videos", j["slug"], "video.mp4")
        if not os.path.exists(vid) or os.path.getsize(vid) == 0:
            sys.exit(f"error: {vid} missing or empty; download it before marking downloaded")
    if a.video_id:
        if j.get("video_id") and j["video_id"] != a.video_id and old not in ("failed", "unknown"):
            sys.exit(f"error: job already has video {j['video_id']}")
        j["video_id"] = a.video_id
    if new in ("submitted", "processing", "completed", "downloaded") and a.error is None:
        j["error"] = None  # recovered; the attempt history keeps the old error
    for field in ("page_url", "duration", "credits", "engine", "error"):
        v = getattr(a, field)
        if v is not None:
            j[field] = v
    if a.file:
        j["files"] = sorted(set(j["files"]) | set(a.file))
    if j["attempts"]:
        t = j["attempts"][-1]
        t["status"] = new
        if a.video_id:
            t["video_id"] = a.video_id
        if a.error:
            t["error"] = a.error
        t["updated"] = now()
    j["status"] = new
    j["updated"] = now()
    sync_index(index, ledger, a.key)
    print(f"{a.key} {old} -> {new}")
    save(jp, ledger, a.dry_run)
    save(ip, index, a.dry_run)


def cmd_reconcile(a):
    run, jp, ip, ledger, index = load_run(a.run)
    j = get_job(ledger, a.key)
    if j["status"] not in ("submitting", "unknown", "failed"):
        sys.exit(f"error: {a.key} is {j['status']}; only submitting, unknown or failed jobs are reconciled")
    rec = {"at": now(), "result": "found" if a.found else "not-found", "video_id": a.found}
    j.setdefault("lookups", []).append(rec)
    if a.found:
        if j["status"] in ("submitting", "unknown"):
            j["video_id"] = a.found
            if j["attempts"]:
                j["attempts"][-1].update(status="submitted", video_id=a.found, updated=now())
            j["status"] = "submitted"
        print(f"{a.key}: found {a.found}; now {j['status']} -- poll get_video, never resubmit")
    else:
        n = len([x for x in j["lookups"] if x["result"] == "not-found"])
        print(f"{a.key}: not found ({n} lookup(s)); "
              + ("reconciled: a resubmission still needs the user's new yes" if _reconciled(j)
                 else f"look again in {RECONCILE_GAP_S} s before anything else"))
    j["updated"] = now()
    sync_index(index, ledger, a.key)
    save(jp, ledger, a.dry_run)
    save(ip, index, a.dry_run)


def cmd_retry_engine(a):
    run, jp, ip, ledger, index = load_run(a.run)
    j = get_job(ledger, a.key)
    last_err = (j["attempts"][-1].get("error") if j["attempts"] else None) or j.get("error") or ""
    if j["status"] != "failed":
        sys.exit(f"error: {a.key} is {j['status']}, not failed")
    if not ENGINE_ERROR.search(last_err):
        sys.exit("error: the last failure is not HeyGen's \"Voice engine not supported\"; a re-render needs the "
                 "user's new yes (approve --reapprove)")
    if j["fallback_used"]:
        sys.exit("error: the one engine fallback was already used; ask the user")
    if a.engine == (j["attempts"][-1].get("engine") if j["attempts"] else None):
        sys.exit("error: choose a different engine from the same capabilities row")
    rec = {"at": now(), "note": f"HeyGen voice-engine fallback to {a.engine} (covered by the original yes)", "reapprove": None}
    if not (a.request and a.session and usable_session(a.session)):
        sys.exit("error: retry-engine needs --request FILE and the real --session")
    orig = next((x for x in reversed(j["approvals"]) if x.get("request_sha256")), None)
    if not orig:
        sys.exit("error: the original yes was not bound to a request; ask the user again")
    if orig.get("session") != a.session:
        sys.exit("error: the original yes was given in another session; ask the user again (approve --reapprove)")
    if _age_s(orig["at"]) > APPROVAL_TTL_HOURS * 3600:
        sys.exit(f"error: the original yes is older than {APPROVAL_TTL_HOURS} h; ask the user again")
    try:
        before = read_request(os.path.join(run, orig["request_file"]))
    except (OSError, ValueError):
        sys.exit("error: the originally approved request file cannot be read; ask the user again")
    if request_sha256(before["tool"], before["input"]) != orig["request_sha256"]:
        sys.exit("error: the originally approved request file changed after approval; ask the user again")
    req = read_request(a.request)
    es = (req["input"].get("voiceSettings") or {}).get("engine_settings") or {}
    scenes_es = [((sc.get("input") or sc).get("voice_settings") or {}).get("engine_settings") or {}
                 for sc in req["input"].get("scenes") or [] if (sc.get("input") or sc).get("voice_settings")]
    if any(e.get("engine_type") != a.engine for e in ([es] if not scenes_es else scenes_es)):
        sys.exit(f"error: the request's voice engine_settings.engine_type must be {a.engine}")
    if req["tool"].rsplit("__", 1)[-1] != before["tool"].rsplit("__", 1)[-1] or \
            _engine_free(req["input"]) != _engine_free(before["input"]):
        sys.exit("error: only the voice engine may change in a fallback; everything else must match the approved "
                 "request")
    bad = request_problems(run, a.key, j, req["tool"], req["input"])
    if bad:
        sys.exit("error: this request does not make the registered job:\n  - " + "\n  - ".join(bad))
    rec.update({"tool": req["tool"].rsplit("__", 1)[-1], "request_sha256": request_sha256(req["tool"], req["input"]),
                "request_file": os.path.relpath(a.request, run), "session": a.session})
    j["spend_allowance"] = int(j.get("hook_spends", 0)) + 1
    j["fallback_used"] = True
    j["engine"] = a.engine
    j["status"] = "approved"
    j["approvals"].append(rec)
    j["updated"] = now()
    sync_index(index, ledger, a.key)
    print(f"{a.key} approved for one re-create with engine {a.engine}")
    save(jp, ledger, a.dry_run)
    save(ip, index, a.dry_run)


def hook_spend(run, key, tool, req_sha, session, spend=True, tool_input=None):
    """Called by the guard hook just before a render call goes out.

    Returns (ok, reason). Passes only when the job's latest approval is bound
    to this exact request and this session, the job is approved or
    submitting, and an unspent allowance remains. With spend=True it uses
    the allowance up, so the same yes can never submit twice."""
    run, jp, ip, root = paths(run)
    if not os.path.exists(jp):
        return False, f"no ledger at {jp}"
    try:
        lock = _Locked(jp)
        lock.__enter__()
    except LockTimeout as e:
        return False, f"the ledger is busy ({e}); try the call again in a moment"
    try:
        ledger = load(jp, None)
        j = ledger["jobs"].get(key)
        if not j:
            return False, f"job {key} is not in {ledger['run']}"
        st = j["status"]
        if st in ("submitted", "processing", "completed", "downloaded"):
            return False, (f"job {key} is {st}: it was already submitted (video {j.get('video_id') or '?'}); "
                           "check progress with get_video, never resubmit")
        if st == "unknown":
            return False, (f"job {key}'s last submission has an unknown outcome; reconcile it with "
                           "lookup_videos first, and resubmit only after a new yes")
        if st not in ("approved", "submitting"):
            return False, (f"job {key} is {st}; it needs the user's yes recorded with `ledger.py approve "
                           "--request`, then `ledger.py gate` and `mark --status submitting`")
        appr = j["approvals"][-1] if j["approvals"] else {}
        if not appr.get("request_sha256"):
            return False, (f"job {key}'s approval is not bound to a request; record it with "
                           "`ledger.py approve RUN KEY --request FILE --session ${CLAUDE_SESSION_ID} --note ...`")
        if appr.get("tool") != tool.rsplit("__", 1)[-1]:
            return False, f"job {key} was approved for {appr.get('tool')}, not {tool}"
        if appr["request_sha256"] != req_sha:
            return False, (f"this request differs from the one approved for {key} "
                           f"({appr.get('request_file')}); send that file's input exactly")
        if appr.get("session") != session or not usable_session(session):
            return False, f"job {key} was approved in another session; ask the user again in this one"
        if _age_s(appr.get("at") or "1970-01-01T00:00:00+00:00") > APPROVAL_TTL_HOURS * 3600:
            return False, f"job {key}'s approval is older than {APPROVAL_TTL_HOURS} h; ask the user again"
        if tool_input is not None:
            bad = request_problems(run, key, j, tool, tool_input)
            if bad:
                return False, "this request does not make the registered job: " + "; ".join(bad)
        spent, allowed = int(j.get("hook_spends", 0)), int(j.get("spend_allowance", 0))
        if spent >= allowed:
            return False, (f"job {key} was already submitted under this approval; poll get_video or "
                           "reconcile with lookup_videos, and resubmit only after a new yes")
        if spend:
            j["hook_spends"] = spent + 1
            appr["spent_at"] = now()
            j["updated"] = now()
            save(jp, ledger, False)
        return True, f"job {key}: approved request, submission {spent + 1} of {allowed}"
    finally:
        lock.__exit__()


def cmd_show(a):
    run, jp, ip, ledger, index = load_run(a.run)
    print(json.dumps(get_job(ledger, a.key) if a.key else ledger, indent=2))


NEXT = {
    "planned": "waiting for the user's yes",
    "approved": "ready to submit (gate first)",
    "submitting": "RECONCILE: look up by key before any retry",
    "unknown": "RECONCILE: look up by key; ask before resubmitting",
    "submitted": "poll get_video",
    "processing": "poll get_video",
    "completed": "download video + captions",
    "downloaded": "review, then post manually",
    "failed": "see error; re-render only with a new yes",
    "cancelled": "-",
    "duplicate": "skipped: already rendered",
}


def report_md(ledger):
    jobs = ledger["jobs"]
    counts = {}
    for j in jobs.values():
        counts[j["status"]] = counts.get(j["status"], 0) + 1
    lines = [f"# Status -- {ledger['run']}", "",
             f"Updated {now()} from jobs.json. Nothing in this run was published or scheduled.", "",
             "Counts: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "no jobs yet"), "",
             "| # | Video | Job key | Status | Est. s | Actual s | Credits | HeyGen video | Next |",
             "|---|---|---|---|---|---|---|---|---|"]
    for i, (key, j) in enumerate(sorted(jobs.items(), key=lambda kv: kv[1]["slug"]), 1):
        vid = j.get("video_id") or ""
        if j.get("page_url"):
            vid = f"[{vid or 'page'}]({j['page_url']})"
        cells = [str(i), f"{j['title']} (`videos/{j['slug']}/`)", f"`{key}`", j["status"],
                 str(j.get("est_seconds") or ""), str(j.get("duration") or ""),
                 str(j.get("credits") if j.get("credits") is not None else ""), vid, NEXT[j["status"]]]
        lines.append("| " + " | ".join(c.replace("|", "/") for c in cells) + " |")
    errs = [(k, j) for k, j in jobs.items() if j.get("error")]
    if errs:
        lines += ["", "## Errors", ""]
        lines += [f"- `{k}` {j['slug']}: {j['error']}" for k, j in errs]
    return "\n".join(lines) + "\n"


def cmd_report(a):
    run, jp, ip, ledger, index = load_run(a.run)
    md = report_md(ledger)
    if not a.write:
        print(md)
        return
    sp = os.path.join(run, "STATUS.md")
    notes = "\n## Review notes\n\n(added by the skill after each run: gaps, flags, fact-check results)\n"
    if os.path.exists(sp):
        old = open(sp, encoding="utf-8").read()
        if NOTES_MARK in old:
            notes = old.split(NOTES_MARK, 1)[1]
    if a.dry_run:
        print(md)
        print("dry run: STATUS.md not written")
        return
    with open(sp, "w", encoding="utf-8") as f:
        f.write(md + "\n" + NOTES_MARK + notes)
    print(f"wrote {sp}")


def cmd_verify(a):
    run, jp, ip, ledger, index = load_run(a.run)
    problems, seen_ids = [], {}
    for key, j in ledger["jobs"].items():
        if j["status"] not in MOVES:
            problems.append(f"{key}: unknown status {j['status']}")
        ok_attempts = [t for t in j["attempts"] if t.get("status") in DONE]
        if len(ok_attempts) > 1:
            problems.append(f"{key}: {len(ok_attempts)} successful renders (duplicate video)")
        vid = j.get("video_id")
        if vid:
            if vid in seen_ids:
                problems.append(f"{key}: video {vid} also recorded for {seen_ids[vid]}")
            seen_ids[vid] = key
        if j["status"] in IN_FLIGHT | DONE and not vid and j["status"] not in ("submitting", "unknown"):
            problems.append(f"{key}: {j['status']} without a video id")
        if j["status"] == "downloaded":
            for name in ["video.mp4"] + [f for f in j["files"] if f != "video.mp4"]:
                p = os.path.join(run, "videos", j["slug"], name)
                if not os.path.exists(p) or os.path.getsize(p) == 0:
                    problems.append(f"{key}: missing or empty {os.path.relpath(p, run)}")
        sf = os.path.join(run, j["script_file"])
        if os.path.exists(sf):
            text = open(sf, encoding="utf-8").read()
            if hashlib.sha256(norm_script(text).encode()).hexdigest() != j["script_sha256"]:
                problems.append(f"{key}: {j['script_file']} changed after it was registered (new script = new job)")
        else:
            problems.append(f"{key}: script file {j['script_file']} missing")
        for field in ("page_url",):
            if j.get(field) and SIGNED.search(j[field]):
                problems.append(f"{key}: {field} is a signed, expiring URL")
        if j["status"] != "duplicate":
            mine = [e for e in index["jobs"].get(key, []) if e["run"] == ledger["run"] and e["slug"] == j["slug"]]
            if not mine or mine[0]["status"] != j["status"]:
                problems.append(f"{key}: ledger-index.json out of step (run `mark` again or re-sync)")
    for p in problems:
        print("PROBLEM", p)
    if problems:
        sys.exit(1)
    print(f"OK -- {len(ledger['jobs'])} job(s) consistent")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="create the run ledger, the index and .gitignore")
    p.add_argument("run"); p.add_argument("--input", help="the input path, for the record")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_init)

    p = sub.add_parser("add", help="register a frozen script as a job")
    p.add_argument("run"); p.add_argument("--slug", required=True, help="e.g. 01-what-is-a-sop")
    p.add_argument("--title", required=True); p.add_argument("--script", required=True, help="path to script.txt")
    p.add_argument("--look", required=True, help="avatar look id"); p.add_argument("--voice", required=True)
    p.add_argument("--aspect", required=True); p.add_argument("--est-seconds", type=int)
    p.add_argument("--allow-rerender", metavar="REASON", help="the user asked to render this exact script again")
    p.add_argument("--kind", default="avatar", choices=["avatar", "translation", "multiscene"],
                   help="what the paid call makes (default avatar)")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_add)

    p = sub.add_parser("approve", help="record the user's yes")
    p.add_argument("run"); p.add_argument("keys", nargs="+")
    p.add_argument("--note", required=True, help="what the user approved, in their words")
    p.add_argument("--reapprove", metavar="REASON", help="re-render a failed/unknown job (new yes needed)")
    p.add_argument("--request", metavar="FILE", help='request file {"tool": ..., "input": {...}} the yes covers')
    p.add_argument("--session", metavar="ID", help="the current session id (${CLAUDE_SESSION_ID})")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_approve)

    p = sub.add_parser("gate", help="may this job be submitted now?")
    p.add_argument("run"); p.add_argument("key"); p.set_defaults(fn=cmd_gate)

    p = sub.add_parser("mark", help="move a job to a new status")
    p.add_argument("run"); p.add_argument("key")
    p.add_argument("--status", required=True, choices=sorted(MOVES))
    p.add_argument("--video-id"); p.add_argument("--page-url"); p.add_argument("--duration", type=float)
    p.add_argument("--credits", type=float); p.add_argument("--engine"); p.add_argument("--error")
    p.add_argument("--file", action="append", help="a file saved in videos/<slug>/ (repeatable)")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_mark)

    p = sub.add_parser("reconcile", help="record a lookup_videos result for a job whose outcome is unclear")
    p.add_argument("run"); p.add_argument("key")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--found", metavar="VIDEO_ID", help="lookup_videos found it: record its id and keep polling")
    g.add_argument("--not-found", action="store_true", help="lookup_videos did not find it (look twice, a minute apart)")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_reconcile)

    p = sub.add_parser("retry-engine", help="one re-create after 'Voice engine not supported'")
    p.add_argument("run"); p.add_argument("key"); p.add_argument("--engine", required=True)
    p.add_argument("--request", metavar="FILE", help="the re-create request, bound like approve --request")
    p.add_argument("--session", metavar="ID", help="the current session id")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_retry_engine)

    p = sub.add_parser("show", help="print the ledger or one job")
    p.add_argument("run"); p.add_argument("key", nargs="?"); p.set_defaults(fn=cmd_show)

    p = sub.add_parser("report", help="status table as Markdown")
    p.add_argument("run"); p.add_argument("--write", action="store_true", help="update RUN/STATUS.md")
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(fn=cmd_report)

    p = sub.add_parser("verify", help="consistency checks")
    p.add_argument("run"); p.set_defaults(fn=cmd_verify)

    a = ap.parse_args()
    run, jp, ip, root = paths(a.run)
    if a.cmd in WRITERS and not getattr(a, "dry_run", False) and os.path.exists(jp):
        # one writer at a time per run (and per output root, for the index),
        # the same lock the guard hook takes before it spends an approval
        try:
            with _Locked(jp), _Locked(ip):
                a.fn(a)
        except LockTimeout as e:
            sys.exit(f"error: {e}; wait for the other command, then try again")
    else:
        a.fn(a)


if __name__ == "__main__":
    main()
