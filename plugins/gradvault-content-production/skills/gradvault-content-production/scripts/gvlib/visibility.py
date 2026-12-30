"""Visibility packs: what makes people find one finished video, picture or
set of documents (title, description, tags, thumbnail, posts), prepared as
soon as the item is finished. Nothing here publishes, uploads or schedules.

An item is something finished that the public may see:

  video, short   a composed video among the deliverables; a finished video of
                 the video skill's own runs; a video in the folders the
                 settings name. A short is upright or square.
  picture        a picture, or a set of them, in one of those folders
  downloads      all documents, slides and quizzes of one lesson or module in
                 one language: one item, however many files (slides that were
                 only made for a video don't count alone). Also a folder of
                 documents (or a single one) in one of those folders

States:
  due       finished, and no pack yet
  outdated  the item says something else than when its pack was made, or it
            was built again and the copy beside the pack is the earlier one
  ready     its pack was built (`build`)
  skipped   the user does not want one (`skip`, with their words)
  earlier   its texts already lie beside it, made before or by hand; or it was
            finished before visibility.since
  unreadable  the file is not a video ffprobe can read (still being written?)

What was built is recorded in the manifest under `visibility`. The list of
what is due is also kept in `.gradvault/visibility-due.json`, so the Stop
hook can read it without loading anything else.
"""
from __future__ import annotations

import datetime as dt
import fnmatch
import html
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from . import config
from . import deliverables as dl
from . import jsonio, timing
from . import visibility_rules as rules
from .env import SKILL_DIR
from .manifest import Workspace

GUIDE = SKILL_DIR.parent / "gradvault-social-media-visibility" / "SKILL.md"
VIDEOS, PICTURES = (".mp4", ".mov", ".m4v", ".webm"), (".jpg", ".jpeg", ".png", ".webp")
OFFICE, DOCUMENTS = (".docx", ".pptx", ".xlsx"), (".docx", ".pptx", ".xlsx", ".pdf")
NOT_PUBLIC = {"answer-key", "item-bank"}                    # for the teacher only
# What the names of an item's own texts and pictures end with: "Lesson 05 - thumbnail".
COMPANION = re.compile(r" - (?:captions(?: for upload)?|thumbnail|cover|pin|(?:picture|pin) for (?:posts|the documents)|title, description[^-]*|"
                       r"posts for[^-]*|page text[^-]*|alt text[^-]*)(?:[ _]?\(?\d+\)?)?$", re.I)
TEXTS = {"video": "title, description and hashtags.txt", "short": "title, description and hashtags.txt",
         "picture": "alt text and posts.txt", "downloads": "page text and posts for the documents.txt"}
SYNTHETIC = "SYNTHETIC TEST MATERIAL. NOT FOR USE."
HTTP_NAME = re.compile(r"[^a-z0-9]+")


class VisibilityError(ValueError):
    pass


@dataclass
class Item:
    key: str
    kind: str                                   # one of rules.KINDS
    name: str                                   # the clear name its files get
    files: List[Path]
    finished: str                               # UTC, ISO 8601
    basis: str                                  # a hash of what it says; another one makes its pack outdated
    language: str = "en"
    captions: Optional[Path] = None
    seconds: float = 0.0
    clip: Optional[Path] = None                 # the presenter without captions, logo or slides
    avatar: Optional[bool] = None               # the presenter is an AI avatar; None: this tool cannot know
    lesson: Optional[Tuple[str, int]] = None
    documents: Dict[str, List[Path]] = field(default_factory=dict)
    records: List[str] = field(default_factory=list)        # ids of its deliverables
    scenes: List[Tuple[float, str]] = field(default_factory=list)
    place: Optional[Path] = None                # the settings' folder it already lies in
    version: str = ""                           # which build of the file this is, for one that gets copied
    synthetic: bool = False                     # made from test material: everything about it says so
    taken: Set[str] = field(default_factory=set)    # short names ("lesson 05") that another item there has or may have
    state: str = "due"
    why: str = ""
    record: Dict[str, Any] = field(default_factory=dict)

    @property
    def slug(self) -> str:
        return HTTP_NAME.sub("-", self.key.lower()).strip("-")[:80] or "item"


def label(name: str) -> str:
    """'Lesson 05 - How to search' -> 'Lesson 05'; without a number the whole name."""
    head = name.split(" - ", 1)[0].strip()
    return head if re.search(r"\d", head) else name


def base(name: str, language: str, default: str) -> str:
    """'Lesson 05', with its language when that is not the default one."""
    return label(name) + (f" ({language})" if language != default and f"({language})" not in label(name) else "")


def head(it: Item, name: str, default: str) -> str:
    """What the names of its files begin with: 'Lesson 05' for the one wide
    video, or the one set of documents, that has this number in its folder.
    A lesson can have many pictures and Shorts, so theirs begin with the
    whole name. A name once used stays."""
    whole = name + (f" ({it.language})" if it.language != default and f"({it.language})" not in name else "")
    short = base(name, it.language, default)
    if it.record.get("head") in (short, whole):
        return it.record["head"]
    return whole if it.kind in ("picture", "short") or short.lower() in it.taken else short


def pack_path(ws: Workspace, it: Item) -> Path:
    return ws.layout.visibility / f"{it.slug}.json"


def _iso(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def written(path: Path) -> str:
    """The words of a Word, PowerPoint or Excel file: no headers, notes or
    dates, so a new logo does not look like new words."""
    parts = {".docx": r"word/document\.xml", ".pptx": r"ppt/slides/slide\d+\.xml", ".xlsx": r"xl/(?:sharedStrings|worksheets/sheet\d+)\.xml"}
    try:
        with zipfile.ZipFile(path) as z:
            names = sorted((n for n in z.namelist() if re.fullmatch(parts[path.suffix.lower()], n)), key=lambda n: (len(n), n))
            xml = "\n".join(z.read(n).decode("utf-8", "replace") for n in names)
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""
    xml = re.sub(r"</(?:w:p|a:p|c|si)>", "\n", xml)
    return re.sub(r"[ \t]+", " ", html.unescape(re.sub(r"<[^>]+>", "", xml))).strip()


def _spoken(cues: Sequence[timing.Cue]) -> str:
    return jsonio.sha256_json([[round(c.start, 1), c.text] for c in cues])


def _cues(path: Optional[Path]) -> List[timing.Cue]:
    return timing.parse_srt(path.read_text(encoding="utf-8-sig")) if path and path.is_file() else []


# ---------------------------------------------------------------- finding what is finished

def _notes(ws: Workspace) -> Dict[str, Any]:
    """What was written down last time. A damaged file is only written anew."""
    try:
        d = jsonio.read_json(ws.layout.visibility_due)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


class _Seen:
    """What is known about a file (its size as a video, its hash), kept until
    the file changes: finished videos are large, and this runs often."""

    def __init__(self, ws: Workspace):
        seen = _notes(ws).get("seen")
        self.ws, self.known = ws, seen if isinstance(seen, dict) else {}
        self.now: Dict[str, Any] = {}

    def _row(self, path: Path) -> Dict[str, Any]:
        rel, st = self.ws.layout.rel(path), path.stat()
        row = self.now.get(rel) or self.known.get(rel)
        if not row or row["at"] != [st.st_size, st.st_mtime_ns]:
            row = {"at": [st.st_size, st.st_mtime_ns]}
        self.now[rel] = row
        return row

    def sha(self, path: Path) -> str:
        row = self._row(path)
        if "sha256" not in row:
            row["sha256"] = jsonio.sha256_file(path)
        return row["sha256"]

    def words(self, path: Path) -> str:
        """A hash of what a document says; of the whole file when its words
        can't be read."""
        row = self._row(path)
        if "words" not in row:
            text = written(path) if path.suffix.lower() in OFFICE else ""
            row["words"] = jsonio.sha256_json(text) if text else self.sha(path)
        return row["words"]

    def video(self, path: Path) -> Dict[str, Any]:
        from .compose import ComposeError, probe

        row = self._row(path)
        if not row.get("width"):
            try:
                p = probe(path)
                row.update(seconds=round(p["duration"], 2), width=p["width"] or 0, height=p["height"] or 0)
            except (ComposeError, OSError, ValueError):         # not a video, or still being written
                row.update(seconds=0.0, width=0, height=0)
        return row


def _name(cfg: Dict[str, Any], lid: Optional[str], title: str) -> str:
    """The clear name of a lesson's file, by visibility.name."""
    m = re.fullmatch(r"L-(\d+)-(\d+)", lid or "")
    title = re.sub(r"\s+", " ", re.sub(r"[\\/*?\"<>|]", "", title.replace(": ", ", ").replace(":", ""))).strip(" .")
    if not m:
        return title
    return cfg["visibility"]["name"].format(lesson=lid, module=m.group(1), number=m.group(2), title=title).strip()


def _deliverable_videos(ws: Workspace, cfg: Dict[str, Any], m: Dict[str, Any]) -> Iterable[Item]:
    from . import storyboard

    for did, rec in sorted(m["deliverables"].items()):
        path = ws.layout.abs(rec["path"])
        if rec["family"] != "video" or rec["format"] != "mp4" or not path.is_file():
            continue
        side = (rec.get("sidecar") or {}).get("path")
        cap = ws.layout.abs(side) if side else None
        cues, lid, sb = _cues(cap), rec.get("lesson_id"), {}
        if rec.get("storyboard"):
            try:
                sb, _ = storyboard.STORE.load(ws, rec["storyboard"]["lesson_id"], rec["storyboard"]["version"])
            except ValueError:                                  # gone or edited: the name comes from the lesson then
                pass
        names = {x.get("id"): x.get("title") or x.get("purpose") or "" for x in sb.get("scenes", [])}
        title = sb.get("title") or (m["lessons"].get(lid) or {}).get("title") or path.stem
        render = (rec.get("input_files") or {}).get("render", {}).get("path")
        clip = ws.layout.abs(render) if render else None
        version = next((l["version"] for l in rec.get("lessons", []) if l["id"] == lid), 0)
        yield Item(key=did, kind="video" if sb.get("aspect", cfg["video"]["aspect"]) == "16:9" else "short",
                   name=_name(cfg, lid, title), files=[path], finished=rec["built"], version=rec["sha256"],
                   basis=_spoken(cues) if cues else rec["sha256"], language=rec["language"], captions=cap if cues else None,
                   seconds=float(rec.get("seconds") or 0), clip=clip if clip and clip.is_file() else None, avatar=True,
                   lesson=(lid, version) if lid else None, records=[did], synthetic=bool(rec.get("synthetic")),
                   scenes=[(float(x["start"]), names.get(x["id"], "")) for x in rec.get("scenes") or []])


def _run_videos(ws: Workspace, cfg: Dict[str, Any], m: Dict[str, Any], seen: _Seen) -> Iterable[Item]:
    """The video skill's own runs: finished, and not part of a storyboard."""
    from . import watermark

    known = {rec.get("run") for by in m.get("videos", {}).values() for rec in by.values()}
    logo = watermark.wanted(cfg, None, "videos")
    names = ["video-final.mp4"] + ([] if logo else ["video-captioned.mp4"] +
                                   (["video.mp4"] if cfg["video"]["captions"] == "provider" else []))
    for jobs in sorted(ws.layout.videos.glob("*/jobs.json")):
        run = jobs.parent
        if ws.layout.rel(run) in known:
            continue
        for job in (jsonio.read_json(jobs) or {}).get("jobs", {}).values():
            d = run / "videos" / str(job.get("slug"))
            path = next((d / n for n in names if (d / n).is_file()), None)
            if path is None or job.get("status") not in ("completed", "downloaded"):
                continue
            cap = next((d / n for n in ("captions-clean.srt", "captions.srt") if (d / n).is_file()), None)
            cues, p = _cues(cap), seen.video(path)
            yield Item(key=ws.layout.rel(path), kind="video" if p["width"] > p["height"] else "short",
                       name=_name(cfg, None, job.get("title") or d.name), files=[path], finished=_iso(path.stat().st_mtime),
                       version=":".join(map(str, p["at"])),
                       basis=_spoken(cues) if cues else seen.sha(path), language=cfg["languages"]["default"],
                       captions=cap if cues else None, seconds=p["seconds"],
                       clip=d / "video.mp4" if (d / "video.mp4").is_file() else None, avatar=True)


def _downloads(ws: Workspace, cfg: Dict[str, Any], m: Dict[str, Any]) -> Iterable[Item]:
    sets: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for rec in m["deliverables"].values():
        if rec["family"] in ("documents", "slides", "assessments") and rec["kind"] not in NOT_PUBLIC \
                and ws.layout.abs(rec["path"]).is_file():
            sets.setdefault((rec.get("lesson_id") or rec.get("module") or "", rec["language"]), []).append(rec)
    from .curriculum import load_current

    cur = load_current(ws) if any(k[0].startswith("M-") for k in sets) else None
    for (scope, lang), recs in sorted(sets.items()):
        if not scope or ({r["kind"] for r in recs} == {"slides"} and scope in m.get("storyboards", {})):
            continue                                # slides alone, made for a video, are not yet something to download
        docs: Dict[str, List[Path]] = {}
        for r in sorted(recs, key=lambda r: (r["kind"], r["format"])):
            docs.setdefault(r["kind"], []).append(ws.layout.abs(r["path"]))
        if scope.startswith("M-"):
            title = next((x["title"] for x in (cur or {}).get("modules", []) if x["id"] == scope), scope)
            name = f"Module {scope[2:]} - {_name(cfg, None, title)}"
        else:
            name = _name(cfg, scope, (m["lessons"].get(scope) or {}).get("title") or scope)
        lessons = sorted({(l["id"], l["version"], l.get("revision", 0)) for r in recs for l in r.get("lessons", [])})
        yield Item(key=f"downloads-{scope}-{lang}", kind="downloads", name=name, files=[p for v in docs.values() for p in v],
                   finished=max(r["built"] for r in recs), basis=jsonio.sha256_json([lessons, sorted(docs)]), language=lang,
                   lesson=(scope, max((v for i, v, _ in lessons if i == scope), default=0)) if scope.startswith("L-") else None,
                   documents=docs, records=[r["id"] for r in recs], synthetic=any(r.get("synthetic") for r in recs))


def _left(cfg: Dict[str, Any], *names: str) -> bool:
    return any(fnmatch.fnmatchcase(n.lower(), str(pat).lower()) for n in names for pat in cfg["visibility"]["leave"])


def folders(ws: Workspace, cfg: Dict[str, Any]) -> List[Path]:
    v = cfg["visibility"]
    return [ws.root / f for f in dict.fromkeys([v["folder"], *v["folders"]])]


def _captions_beside(path: Path, seen: _Seen) -> Optional[Path]:
    """Its subtitles: under its whole name, or as 'Lesson 05'. When several
    videos there have that number, they belong to the one that is as long."""
    def there(*names: str) -> Optional[Path]:
        return next((path.parent / n for n in names if (path.parent / n).is_file()), None)

    number = label(path.stem)
    run = ("captions-clean.srt", "captions.srt") if path.stem in ("video-final", "video-captioned", "video") else ()
    own = there(f"{path.stem} - captions for upload.srt", f"{path.stem}.srt", *run)
    cap = own or there(f"{number} - captions for upload.srt", f"{number}.srt")
    if own or not cap:
        return own
    same = [p for p in path.parent.iterdir() if p.suffix.lower() in VIDEOS and not p.name.startswith(".") and label(p.stem) == number]
    if len(same) > 1:
        end = max((c.end for c in _cues(cap)), default=0.0)
        return cap if min(same, key=lambda p: (abs(seen.video(p)["seconds"] - end), p.name)) == path else None
    return cap


def _lesson_in(cfg: Dict[str, Any], m: Dict[str, Any], name: str) -> Optional[Tuple[str, int]]:
    """The approved lesson whose number stands at the beginning of a name, by
    visibility.name, and its version. None unless exactly one fits."""
    pat = re.escape(cfg["visibility"]["name"])
    for hole, what in (("lesson", r"(?P<lesson>L-\d+-\d+)"), ("module", r"(?P<module>\d+)"), ("number", r"(?P<number>\d+)"), ("title", ".+")):
        pat = pat.replace(re.escape("{" + hole + "}"), what, 1)
    got = re.match(pat, name)
    want = {k: v if k == "lesson" else int(v) for k, v in got.groupdict().items()} if got else {}
    hits = []
    for lid in m["lessons"] if want else ():
        p = re.fullmatch(r"L-(\d+)-(\d+)", lid)
        if p and want.items() <= {"lesson": lid, "module": int(p.group(1)), "number": int(p.group(2))}.items():
            hits.append(lid)
    approved = [int(v) for v, r in m["lessons"][hits[0]]["versions"].items() if r["status"] == "approved"] if len(hits) == 1 else []
    return (hits[0], max(approved)) if approved else None


def _only_test(ws: Workspace, m: Dict[str, Any]) -> bool:
    """Is everything in this workspace test material?"""
    from .curriculum import load_current

    return bool(m.get("curriculum") and (load_current(ws) or {}).get("synthetic"))


def _language_in(name: str, cfg: Dict[str, Any]) -> str:
    m = re.search(r"\(([a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*)\)", name)
    return m.group(1) if m and m.group(1) in cfg["languages"]["enabled"] else cfg["languages"]["default"]


def _video_file(ws: Workspace, cfg: Dict[str, Any], path: Path, seen: _Seen, place: Optional[Path] = None) -> Item:
    cap, p = _captions_beside(path, seen), seen.video(path)
    cues = _cues(cap)
    return Item(key=ws.layout.rel(path), kind="video" if p["width"] > p["height"] else "short", name=path.stem, files=[path],
                finished=_iso(path.stat().st_mtime), basis=_spoken(cues) if cues else seen.sha(path),
                language=_language_in(path.stem, cfg), captions=cap if cues else None, seconds=p["seconds"], place=place,
                version=":".join(map(str, p["at"])), state="due" if p["width"] else "unreadable",
                why="" if p["width"] else "ffprobe can't read it: is it a finished video, and is ffmpeg installed?")


def _pictures(cfg: Dict[str, Any], paths: Sequence[Path], name: str, key: str, seen: _Seen, place: Optional[Path] = None) -> Item:
    def order(p: Path):
        return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", p.name)]

    paths = sorted(paths, key=order)
    return Item(key=key, kind="picture", name=name, files=paths, finished=_iso(max(p.stat().st_mtime for p in paths)),
                basis=jsonio.sha256_json([seen.sha(p) for p in paths]), language=_language_in(name, cfg), place=place)


def _document_set(cfg: Dict[str, Any], paths: Sequence[Path], name: str, key: str, seen: _Seen, place: Optional[Path] = None) -> Optional[Item]:
    """Documents made outside `docs build`, as one item. What each one is
    stands at the end of its name: 'Lesson 05 - Searching - guide.docx'."""
    docs: Dict[str, List[Path]] = {}
    for p in sorted(paths, key=lambda p: (p.stem.lower(), DOCUMENTS.index(p.suffix.lower()))):
        kind = "document" if p.stem == name else re.sub(r"\s+", " ", p.stem.rsplit(" - ", 1)[-1]).strip().lower()
        if re.sub(r"[\s_]+", "-", kind) not in NOT_PUBLIC:
            docs.setdefault(kind, []).append(p)
    if not docs:
        return None
    files = [p for v in docs.values() for p in v]
    heads = {p.stem.rsplit(" - ", 1)[0] for p in files if " - " in p.stem and p.stem != name}
    return Item(key=key, kind="downloads", name=next(iter(heads)) if len(heads) == 1 else name, files=files,
                finished=_iso(max(p.stat().st_mtime for p in files)),
                basis=jsonio.sha256_json([[k, seen.words(v[0])] for k, v in sorted(docs.items())]),    # v[0]: the Word file, when there is one
                language=_language_in(name, cfg), documents=docs, place=place)


def _watched(ws: Workspace, cfg: Dict[str, Any], own: Iterable[str], seen: _Seen) -> Iterable[Item]:
    """Videos, pictures and documents in the settings' folders. A folder of
    documents is one item, and so is a folder of pictures, or pictures whose
    names differ only in the last number."""
    own = set(own)
    owners: Dict[Path, Set[str]] = {}

    def owned(p: Path) -> bool:
        """Is it the thumbnail, cover or pin of something that lies there?
        Only then: a picture may be called '... - cover' for its own reasons."""
        c = COMPANION.search(p.stem)
        if not c:
            return False
        if p.parent not in owners:
            names = owners[p.parent] = set()
            for q in p.parent.iterdir():
                stem, text = q.name if q.is_dir() else q.stem, COMPANION.search(q.stem)
                if q.suffix.lower() in (".txt", ".srt") and text:
                    names.add(stem[:text.start()].lower())
                elif q.is_dir() or (q.suffix.lower() in (*VIDEOS, *DOCUMENTS) and not text):
                    names.update((stem.lower(), label(stem).lower()))
        whose = p.stem[:c.start()].lower()
        return bool({whose, re.sub(r" \([a-z]{2,3}(?:-[a-z0-9]{2,8})*\)$", "", whose)} & owners[p.parent])

    def wanted(p: Path) -> bool:
        return p.is_file() and not p.name.startswith((".", "~$")) and ".edited-" not in p.name \
            and ws.layout.rel(p) not in own and not _left(cfg, p.name, p.stem) and not owned(p)

    for d in folders(ws, cfg):
        if not d.is_dir():
            continue
        entries = sorted(d.iterdir())
        for p in entries:
            if p.suffix.lower() in VIDEOS and wanted(p):
                yield _video_file(ws, cfg, p, seen, d)
        groups: Dict[str, List[Path]] = {}
        for p in entries:
            if p.suffix.lower() in PICTURES and wanted(p):
                groups.setdefault(re.sub(r"[\s_-]*\(?\d+\)?$", "", p.stem) or p.stem, []).append(p)
        for name, ps in groups.items():
            one = len(ps) == 1
            yield _pictures(cfg, ps, ps[0].stem if one else name, ws.layout.rel(ps[0] if one else d / name), seen, d)
        loose: Dict[str, List[Path]] = {}
        for p in entries:
            if p.suffix.lower() in DOCUMENTS and wanted(p):
                loose.setdefault(p.stem.rsplit(" - ", 1)[0] if p.stem.count(" - ") > 1 else p.stem, []).append(p)
        found = [_document_set(cfg, ps, name, ws.layout.rel(ps[0] if len(ps) == 1 else d / name), seen, d) for name, ps in loose.items()]
        for sub in entries:
            if not sub.is_dir() or sub.name.startswith(".") or _left(cfg, sub.name):
                continue
            docs = [p for p in sorted(sub.rglob("*")) if p.suffix.lower() in DOCUMENTS and wanted(p)]
            ps = [p for p in sorted(sub.iterdir()) if p.suffix.lower() in PICTURES and wanted(p)]
            if docs:
                found.append(_document_set(cfg, docs, sub.name, ws.layout.rel(sub), seen, d))
            elif ps:
                yield _pictures(cfg, ps, sub.name, ws.layout.rel(sub), seen, d)
        yield from filter(None, found)


def _judge(ws: Workspace, cfg: Dict[str, Any], m: Dict[str, Any], it: Item, seen: _Seen) -> Optional[Item]:
    """Its state; None when it is not finished after all."""
    rec = (m.get("visibility") or {}).get(it.key)
    it.record = rec or {}
    if it.state == "unreadable":
        return it
    if rec and rec["basis"] == it.basis and rec["status"] == "skipped":
        it.state, it.why = "skipped", rec.get("note", "")
        return it
    if rec and rec["status"] == "ready" and jsonio.sha256_json(jsonio.read_json(pack_path(ws, it)) or {}) != rec["pack_sha256"]:
        it.state, it.why = "outdated", "its pack was changed after its files were made"
        return it
    if rec and rec["basis"] == it.basis and (it.place or it.version == rec.get("version", "")):
        gone = [f for f in rec.get("files", {}) if not ws.layout.abs(f).exists()]
        it.state, it.why = "ready", f"no longer there: {', '.join(gone)}" if gone else ""       # moved after posting: no need to ask
        return it
    for did in it.records:
        d = m["deliverables"][did]
        if (d.get("qa") or {}).get("automated") == "fail" and not (d.get("human_review") or {}).get("accepted_failed_checks"):
            return None                                             # fix it first
        if d.get("config_sections") and not dl.same_config(cfg, d.get("config_sha256"), *d["config_sections"]):
            return None                                             # the settings changed: rebuild it first
        if dl.state(ws, d, m, cfg, seen.sha)[0] != "current":
            return None
    if rec and rec["status"] == "ready":
        it.state, it.why = "outdated", ("it was built again; the copy beside its texts is the earlier one" if rec["basis"] == it.basis else
                                        "it says something else now than when its pack was made")
    elif it.place and _texts_there(ws, cfg, m, it):
        it.state, it.why = "earlier", "its texts already lie beside it"
    elif it.finished < _since(cfg):
        it.state, it.why = "earlier", f"finished before {cfg['visibility']['since']} (visibility.since)"
    return it


def _texts_there(ws: Workspace, cfg: Dict[str, Any], m: Dict[str, Any], it: Item) -> bool:
    """Texts under its name that no other item has."""
    p = it.place / f"{head(it, it.name, cfg['languages']['default'])} - {TEXTS[it.kind]}"
    return p.is_file() and not any(ws.layout.rel(p) in r.get("files", {}) for k, r in (m.get("visibility") or {}).items() if k != it.key)


def _numbers(ws: Workspace, cfg: Dict[str, Any], packs: Dict[str, Any], found: Sequence[Item], everything: Sequence[Item]) -> None:
    """Which short names are not free for an item: those of others of its
    kind that lie, or put their files, in the same folder."""
    default, elsewhere = cfg["languages"]["default"], ws.root / cfg["visibility"]["folder"]
    for it in found:
        here = it.place or elsewhere
        it.taken = {base(o.name, o.language, default).lower() for o in everything
                    if o.key != it.key and o.kind == it.kind and (o.place == here or it.place is o.place is None)}
        it.taken |= {r["head"].lower() for k, r in packs.items() if k != it.key and r.get("kind") == it.kind and r.get("head")
                     and any(ws.layout.abs(f).parent == here for f in r.get("files", {}))}


def _since(cfg: Dict[str, Any]) -> str:
    """That moment here, as the records write it; '' for no limit."""
    when = config.since(cfg["visibility"]["since"])
    return _iso(when.timestamp()) if when else ""


def items(ws: Workspace, cfg: Dict[str, Any], refresh: bool = True) -> List[Item]:
    """Everything finished, newest first, with its state."""
    m = ws.load()
    seen = _Seen(ws)
    packs = m.get("visibility") or {}
    own = {f for r in packs.values() for f in r.get("files", {})}
    built = {(d["bytes"], d["sha256"]) for d in m["deliverables"].values() if d["family"] == "video"}
    beside, test = [], _only_test(ws, m)
    for it in _watched(ws, cfg, own, seen):
        size = it.files[0].stat().st_size
        if it.kind == "picture" or size not in {b for b, _ in built} or (size, seen.sha(it.files[0])) not in built:
            it.lesson, it.synthetic = _lesson_in(cfg, m, it.name), test
            beside.append(it)                                   # else it is a copy of a deliverable, which is listed anyway
    said = {it.basis for it in beside}
    # A video that also lies in the finished folder under its clear name is one item, not two.
    rest = [it for it in [*_deliverable_videos(ws, cfg, m), *_run_videos(ws, cfg, m, seen)] if it.basis not in said or it.key in packs]
    found = [*beside, *rest, *_downloads(ws, cfg, m)]
    _numbers(ws, cfg, packs, found, found)
    out = [x for x in (_judge(ws, cfg, m, it, seen) for it in found) if x]
    out.sort(key=lambda it: (it.finished, it.key), reverse=True)
    if refresh:
        _keep(ws, cfg, out, seen)
    return out


def _keep(ws: Workspace, cfg: Dict[str, Any], found: Sequence[Item], seen: _Seen) -> None:
    rows = [{"key": it.key, "kind": it.kind, "name": it.name, "finished": it.finished, "state": it.state}
            for it in found if it.state in ("due", "outdated")]
    new = {"automatic": bool(cfg["visibility"]["automatic"]), "guide": str(GUIDE), "due": rows, "seen": seen.now}
    old = _notes(ws)
    if {k: v for k, v in old.items() if k != "at"} != new:
        jsonio.write_json(ws.layout.visibility_due, {"at": jsonio.now(), **new})


def due(ws: Workspace, cfg: Dict[str, Any]) -> List[Item]:
    return [it for it in items(ws, cfg) if it.state in ("due", "outdated")]


def find(ws: Workspace, cfg: Dict[str, Any], what: str) -> Item:
    """An item by its id, its file, its name or the start of its name. Any
    other finished video or picture on this computer is an item too."""
    every = items(ws, cfg)
    want = what.strip()
    p = Path(want).expanduser()
    p = p if p.is_absolute() else next((q for q in (ws.root / p, Path.cwd() / p) if q.exists()), ws.root / p)
    rel = ws.layout.rel(p)
    for match in (lambda it: it.key == want or it.key == rel, lambda it: p in it.files or rel in it.record.get("files", {}),
                  lambda it: it.name.lower() == want.lower(), lambda it: label(it.name).lower() == want.lower(),
                  lambda it: want.lower() in it.name.lower()):
        hits = [it for it in every if match(it)]
        if len(hits) > 1:
            raise VisibilityError(f"{what!r} fits several items; give one of these ids: " + ", ".join(it.key for it in hits))
        if hits:
            return hits[0]
    if p.exists():
        m, seen = ws.load(), _Seen(ws)
        if p.is_file() and p.suffix.lower() in VIDEOS:
            it = _video_file(ws, cfg, p, seen)
        elif p.is_file() and p.suffix.lower() in PICTURES:
            it = _pictures(cfg, [p], p.stem, rel, seen)
        else:
            inside = [q for q in ([p] if p.is_file() else p.rglob("*")) if not q.name.startswith((".", "~$"))]
            docs = [q for q in inside if q.suffix.lower() in DOCUMENTS]
            pics = [q for q in inside if q.suffix.lower() in PICTURES and q.parent == p]
            it = _document_set(cfg, docs, p.stem if p.is_file() else p.name, rel, seen) if docs else \
                _pictures(cfg, pics, p.name, rel, seen) if pics else None
            if it is None:
                raise VisibilityError(f"{what} holds no video, picture or document for the public")
        it.lesson, it.synthetic = _lesson_in(cfg, m, it.name), _only_test(ws, m)
        _numbers(ws, cfg, m.get("visibility") or {}, [it], every)
        return _judge(ws, cfg, m, it, seen) or it
    raise VisibilityError(f"nothing finished is called {what!r}; `gv.py visibility list` shows what there is")


# ---------------------------------------------------------------- facts and the empty pack

def _lesson_text(ws: Workspace, it: Item) -> str:
    if not it.lesson:
        return ""
    from . import lesson as ls

    lid, version = it.lesson
    m = ws.load()
    try:
        if it.language != dl.lesson_language(m, lid):
            from .translation import approved_record

            rec = approved_record(m, "lesson", lid, it.language)
            data = jsonio.read_json(ws.layout.abs(rec["path"])) if rec else None
        else:
            data, _ = ls.load_version(ws, lid, version or None)
        return ls._content_text(data) if data else ""
    except (ls.LessonError, KeyError):
        return ""


def _files_text(it: Item) -> str:
    """What documents without a lesson of their own say. '' when one of them
    can't be read, so nothing is held against a text by mistake."""
    if it.kind != "downloads" or it.records:
        return ""
    texts = [next((t for t in (written(p) for p in v if p.suffix.lower() in OFFICE) if t), "") for v in it.documents.values()]
    return "\n".join(texts) if all(texts) else ""


def facts(ws: Workspace, cfg: Dict[str, Any], it: Item) -> rules.Facts:
    cues = _cues(it.captions)
    return rules.Facts(kind=it.kind, name=it.name, language=it.language, seconds=it.seconds, cues=cues,
                       said="\n".join([" ".join(c.text for c in cues), _lesson_text(ws, it), _files_text(it)]).strip(),
                       avatar=it.avatar, documents={k: [p.name for p in v] for k, v in it.documents.items()}, pictures=len(it.files))


def _chapters(it: Item, cues: Sequence[timing.Cue]) -> List[List[str]]:
    """Where a chapter can begin: scenes when they are known, else sentences
    after a pause. Far enough apart; the names are for the writer."""
    at = [(t, n) for t, n in it.scenes]
    if not at:
        at = [(c.start, "") for i, c in enumerate(cues) if i == 0 or (c.start - cues[i - 1].end > 0.25
                                                                      and re.search(r"[.?!]['\"”’)]*$", cues[i - 1].text.strip()))]
    step = max(12.0, it.seconds / 10)
    out: List[List[str]] = [["0:00", "TODO: what the first part is about"]]
    last = 0.0
    for t, n in at:
        if t - last >= step and it.seconds - t >= rules.CHAPTER_LEAST:
            said = next((c.text for c in cues if c.start >= t - 0.5), "")
            out.append([rules.clock(round(t)), f"TODO: {n or said}"[:rules.CHAPTER_NAME]])
            last = t
    return out


def skeleton(ws: Workspace, cfg: Dict[str, Any], it: Item) -> Dict[str, Any]:
    """An empty pack with everything that is already known. Each TODO is an
    error until it is written."""
    v = cfg["visibility"]
    big = it.kind in ("video", "short")
    pack: Dict[str, Any] = {
        "schema_version": 1, "item": it.key, "kind": it.kind, "language": it.language, "name": it.name,
        "search": {"phrase": "TODO: what people type to find this", "also": [], "checked": "TODO: where you looked, and the date"},
        "promise": "TODO: one sentence: what somebody can do after this",
    }
    if big:
        if it.avatar is not None:
            pack["ai_presenter"] = it.avatar
        pack.update(title="TODO: the search words early, and a reason to click",
                    other_titles=["TODO: another title", "TODO: a third title"])
    if it.kind != "picture":
        pack["picture"] = {"words": ["TODO", "*TODO*"], "alt": "TODO: what the picture shows, in one sentence", "style": "dark",
                           "object": {"list": [["check", "TODO"], ["cross", "TODO"]]}}
        if it.clip:
            pack["picture"]["person"] = {"at": 0}
        elif big:
            pack["picture"]["person"] = False
    if big:
        pack["description"] = {"first": "TODO: what the viewer gets, with the search words, in one or two sentences",
                               "why": "TODO: the problem, in the creator's own words",
                               "learn": ["TODO: a result", "TODO: a result", "TODO: a result"],
                               "resources": [{"text": cfg["brand"]["name_written"], "url": v["website"]}] if v["website"] else []}
        if it.language != cfg["languages"]["default"]:
            pack["labels"] = {k: f"TODO: {x}" for k, x in {**rules.LABELS, "ai": cfg["brand"]["ai_disclosure"] or "the AI line"}.items()}
        if it.kind == "video":
            pack["chapters"] = _chapters(it, _cues(it.captions)) if it.seconds >= 60 else []
            pack["tags"] = ["TODO: the search words, exactly", "TODO: a tag", "TODO: another tag"]
        pack["hashtags"] = ["#TODO", "#TODO_2"]
        if v["playlists"]:
            pack["playlist"] = next(iter(v["playlists"]))
        pack["watch_next"] = {"name": "TODO: such as Lesson 6", "title": "TODO: the title of the video to watch next", "url": ""}
        if it.kind == "video":
            pack["pinned_comment"] = "TODO: a real question to the viewers?"
            ends = [z for _, z, _ in rules.spoken(_cues(it.captions)) if z <= 60]
            pack["shorts"] = [{"from": "0:00", "to": rules.tenth(next((z for z in ends if z >= 20), ends[-1] if ends else min(30, it.seconds or 30)), up=True),
                               "title": "TODO: a title of its own", "first_words": "TODO"}]
    if it.kind == "picture":
        pack["alt"] = [f"TODO: what {p.name} shows, in one or two sentences" for p in it.files]
    if it.kind == "downloads":
        pack["page"] = {"title": "TODO: the page's title, 60 characters at most",
                        "description": "TODO: what people get on this page and what it helps them do, in 50 to 160 characters",
                        "address": HTTP_NAME.sub("-", it.name.split(" - ", 1)[-1].lower()).strip("-")[:70]}
        pack["documents"] = [{"kind": k, "name": "TODO: a name people understand", "for": "TODO: when they need it"} for k in sorted(it.documents)]
        pack["picture"]["object"] = {"picture": ws.layout.rel(_cover(it))} if _cover(it) else pack["picture"]["object"]
    posts: Dict[str, Any] = {}
    for n in v["networks"]:
        net = rules.NETWORKS.get(n)
        if net is None or it.kind not in net.kinds:
            continue
        p: Dict[str, Any] = {"text": f"TODO: written for {net.label}, {net.limit} characters at most"}
        if net.title:
            p["title"] = "TODO: a title"
        if n in ("pinterest", "reddit"):
            p["where"] = "TODO: the board" if n == "pinterest" else "TODO: the community whose rules you read"
        if it.kind == "video" and n in ("instagram", "tiktok"):
            p["with"] = "clip 1"
        posts[n] = [p]
    pack["posts"] = posts
    return pack


def _cover(it: Item) -> Optional[Path]:
    """The document whose first page stands for a lesson's files."""
    for kind in ("guide", "handbook", "checklist", "reference", "worksheet", "template", "faq", "quiz", "slides"):
        for p in sorted(it.documents.get(kind, []), key=lambda p: p.suffix != ".pdf"):
            return p
    return None


# ---------------------------------------------------------------- the check

def named(ws: Workspace, name: str) -> Path:
    """A file that a pack or a plan names: its path begins at the workspace,
    unless it is a whole one."""
    return ws.root / Path(name).expanduser()


def not_there(ws: Workspace, files: Dict[str, Optional[str]]) -> List[str]:
    """An error for each file that is named but doesn't exist. `files`:
    {where it is named: its path}."""
    return [f"{where}: {name} is not there" for where, name in files.items() if name and not named(ws, name).is_file()]


def drawn_from(picture: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """The files a picture is drawn from: what its object shows, and a
    picture of the presenter or, without one, another clip of theirs."""
    thing, who = picture.get("object") or {}, picture.get("person") or {}
    return {"object.picture": thing.get("picture"), **({"person.file": who["file"]} if who.get("file") else {"person.from": who.get("from")})}


def check(ws: Workspace, cfg: Dict[str, Any], pack: Dict[str, Any], it: Item) -> Tuple[List[str], List[str]]:
    """(errors, warnings): the rules for a pack, and whether the files for
    its picture are there."""
    from .schemas import problems

    errors, warnings = rules.check(pack, cfg, facts(ws, cfg, it))
    if not problems("visibility", pack):                            # else nobody knows where to look
        errors += not_there(ws, {f"picture.{k}": v for k, v in drawn_from(pack.get("picture") or {}).items()})
    return errors, warnings


# ---------------------------------------------------------------- building

def outputs(ws: Workspace, cfg: Dict[str, Any], it: Item, pack: Dict[str, Any]) -> Dict[str, Path]:
    """What `build` writes, and where: beside the item when it already lies
    in one of the settings' folders, else in visibility.folder, together with
    a copy of the item under its clear name."""
    d, default = it.place or ws.root / cfg["visibility"]["folder"], cfg["languages"]["default"]
    b = head(it, pack["name"], default)
    full = pack["name"] + (f" ({it.language})" if it.language != default and f"({it.language})" not in pack["name"] else "")
    out: Dict[str, Path] = {}
    if it.kind in ("video", "short"):
        if not it.place:
            out["video"] = d / f"{full}{it.files[0].suffix.lower()}"
        if it.captions and it.captions.parent != it.place:
            out["captions"] = d / f"{b} - captions for upload.srt"
        if it.kind == "video":
            out.update(thumbnail=d / f"{b} - thumbnail.jpg", post=d / f"{b} - picture for posts.jpg")
        else:
            out["cover"] = d / f"{b} - cover.jpg"
        out.update(text=d / f"{b} - title, description and hashtags.txt", posts=d / f"{b} - posts for other pages.txt")
    elif it.kind == "picture":
        for i, p in enumerate(it.files if not it.place else [], 1):
            out[f"picture {i}"] = d / f"{full}{f' {i}' if len(it.files) > 1 else ''}{p.suffix.lower()}"
        out["posts"] = d / f"{b} - alt text and posts.txt"
    else:
        out.update(posts=d / f"{b} - page text and posts for the documents.txt", post=d / f"{b} - picture for the documents.jpg")
    if it.kind != "picture" and isinstance(pack["posts"].get("pinterest"), list):
        out["pin"] = d / f"{b} - pin{' for the documents' if it.kind == 'downloads' else ''}.jpg"
    return out


def _respect(cfg: Dict[str, Any], out: Dict[str, Path], pack: Dict[str, Any]) -> None:
    for p in out.values():
        if _left(cfg, p.name, p.stem, pack["name"]):
            raise VisibilityError(f"{p.name}: visibility.leave in gradvault.toml says to leave this one alone; nothing was written")


def build(ws: Workspace, cfg: Dict[str, Any], pack: Dict[str, Any], it: Item, *, dry_run: bool = False, force: bool = False,
          missing: bool = False) -> Dict[str, Any]:
    """Draw the pictures, write the texts and put everything beside the
    finished item. Everything is made first; then nothing that a person
    changed or put there is replaced: `force` keeps a copy of it, `missing`
    writes only what is not there yet."""
    from . import visual

    errors, warnings = check(ws, cfg, pack, it)
    if errors:
        raise VisibilityError("the pack is not ready:\n  - " + "\n  - ".join(errors))
    out = outputs(ws, cfg, it, pack)
    _respect(cfg, out, pack)
    mine = dict(((ws.load().get("visibility") or {}).get(it.key) or {}).get("files") or {})
    there, edited, foreign = [], [], []
    for p in out.values():
        if p.exists():
            rel = ws.layout.rel(p)
            (there if rel in mine and jsonio.sha256_file(p) == mine[rel] else edited if rel in mine else foreign).append(p)
    kept = [*edited, *foreign]
    res: Dict[str, Any] = {"item": it.key, "name": pack["name"], "warnings": warnings, "files": {k: ws.layout.rel(p) for k, p in out.items()},
                           "kept": [], "open_points": list(pack.get("open_points") or [])}
    if missing:
        out = {k: p for k, p in out.items() if p not in kept}
        res.update(files={k: ws.layout.rel(p) for k, p in out.items()}, left_alone=[ws.layout.rel(p) for p in kept])
    if dry_run:
        return {**res, "action": "would-build", "in_the_way": [] if missing else [ws.layout.rel(p) for p in kept]}
    with tempfile.TemporaryDirectory(prefix="gv-visibility-") as tmp:
        t = Path(tmp)
        made: Dict[str, Path] = {}
        drawn: Dict[str, Any] = {}
        need = [k for k in ("thumbnail", "post", "pin", "cover") if k in out]
        if need:
            drawn = visual.draw(ws, cfg, pack, it, need, t)
            made.update(drawn["files"])
            res["warnings"] = warnings + drawn["notes"]
        names = {k: p.name for k, p in outputs(ws, cfg, it, pack).items()}
        if it.captions:
            names.setdefault("captions", it.captions.name)
        f = facts(ws, cfg, it)
        texts = {"text": lambda: rules.youtube_text(pack, cfg, names),
                 "posts": lambda: rules.page_text(pack, cfg, f) if it.kind == "downloads" else rules.posts_text(pack, cfg, f)}
        for k, make in texts.items():
            if k in out:
                made[k] = t / f"{k}.txt"
                jsonio.write_text(made[k], (SYNTHETIC + "\n\n\n" if it.synthetic else "") + make())
        for k, src in [("video", it.files[0]), ("captions", it.captions), *((f"picture {i}", p) for i, p in enumerate(it.files, 1))]:
            if k in out and src:
                made[k] = src
        new = {k: jsonio.sha256_file(p) for k, p in made.items()}
        clash = [p for k, p in out.items() if p in kept and jsonio.sha256_file(p) != new[k]]
        if clash and not force:
            hand = [p.name for p in clash if p in edited]
            raise VisibilityError(
                "nothing was written, because these files would be replaced: " + ", ".join(p.name for p in clash)
                + (f" ({', '.join(hand)} was changed by hand after it was built)" if hand else " (this tool did not make them)")
                + ". Use --missing to write only what is not there yet, or --force to replace them (a copy of each is kept beside it)")
        for p in clash:
            res["kept"].append(ws.layout.rel(dl.keep_edited(ws, p)))
        for k, p in out.items():
            if p.exists() and jsonio.sha256_file(p) == new[k]:
                continue
            p.parent.mkdir(parents=True, exist_ok=True)
            part = p.with_name(f".{p.name}.tmp")
            shutil.copyfile(made[k], part)
            part.replace(p)
        if drawn.get("sheet"):
            look = ws.layout.reports / "visibility" / it.slug / "look.jpg"
            look.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(drawn["sheet"], look)
            res["look"] = ws.layout.rel(look)
    gone = [f for f in mine if f not in res["files"].values() and ws.layout.abs(f).exists()]
    if gone:
        res["warnings"].append("from an earlier build of this pack, under another name: " + ", ".join(gone) + ". Delete them if you no longer need them")
    path = pack_path(ws, it)
    jsonio.write_json(path, pack)
    record(ws, it, "ready", name=pack["name"], head=head(it, pack["name"], cfg["languages"]["default"]), version=it.version,
           pack=ws.layout.rel(path), pack_sha256=jsonio.sha256_json(pack),
           files={**({f: mine[f] for f in gone}), **{ws.layout.rel(p): new[k] for k, p in out.items()}})
    items(ws, cfg)
    return {**res, "action": "built", "pack": ws.layout.rel(path)}


def record(ws: Workspace, it: Item, status: str, **more: Any) -> Dict[str, Any]:
    rec = {"kind": it.kind, "name": it.name, "basis": it.basis, "status": status, "at": jsonio.now(), **more}
    with ws.transaction() as m:
        m.setdefault("visibility", {})[it.key] = rec
    ws.event("visibility", item=it.key, status=status, note=more.get("note"))
    return rec


def skip(ws: Workspace, cfg: Dict[str, Any], it: Item, note: str) -> Dict[str, Any]:
    if not note.strip():
        raise VisibilityError("say why with --note, in the user's own words")
    if it.state == "ready":
        raise VisibilityError(f"{it.name} already has its pack")
    rec = record(ws, it, "skipped", note=note.strip())
    items(ws, cfg)
    return rec


# ---------------------------------------------------------------- the automatic step

def step(ws: Workspace, it: Item) -> str:
    """The command that comes next for this item."""
    if not pack_path(ws, it).exists():
        return f"gv.py visibility new \"{it.key}\""
    return f"gv.py visibility check \"{it.key}\"" + (", then build" if it.state == "outdated" else "")


def missing(rows: Sequence[Any]) -> str:
    """What these items lack, in words. `rows`: their kinds."""
    return "alt text and posts" if set(rows) == {"picture"} else "title, picture, texts and posts"


def notice(ws: Workspace, cfg: Dict[str, Any], keys: Optional[Iterable[str]] = None) -> str:
    """What a finishing command prints: the next step, for Claude to take
    without being asked. '' when nothing is due, or the user turned it off.
    `keys`: only items made from these deliverables."""
    rows = due(ws, cfg)
    if keys is not None:
        keys = set(keys)
        rows = [it for it in rows if keys & {*it.records, it.key}]
    if not rows or not cfg["visibility"]["automatic"]:
        return ""
    many = len(rows) > 1
    first = f"NEXT, without being asked: {len(rows) if many else 'a'} visibility pack{'s' if many else ''} ({missing([it.kind for it in rows])}) for\n"
    lines = "".join(f"  {it.name}{' (documents)' if it.kind == 'downloads' else ''}: {step(ws, it)}\n" for it in rows[:6])
    more = f"  and {len(rows) - 6} more: gv.py visibility due\n" if len(rows) > 6 else ""
    later = "Documents of a lesson get one pack, after the last of them is built.\n" if any(it.kind == "downloads" for it in rows) else ""
    return first + lines + more + later + f"How: the skill {GUIDE.parent.name} (Skill tool), or read {GUIDE}\nIt prepares; it never publishes."
