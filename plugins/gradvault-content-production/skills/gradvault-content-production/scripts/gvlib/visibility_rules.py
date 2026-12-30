"""The rules a visibility pack has to meet, and the texts made from it.

Everything here works on plain data: a pack (schemas/visibility.schema.json),
the workspace's settings and `Facts` about the finished item. Nothing is
written, nothing is looked up, nothing is published.

A limit is the platform's own where an official page gives one, else the
smaller of the figures in use. Sources and dates are in the skill
gradvault-social-media-visibility, references/.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import urlsplit

from .config import INVITE
from .timing import Cue

KINDS = ("video", "short", "picture", "downloads")


@dataclass(frozen=True)
class Network:
    label: str                      # its name in the texts for the creator
    limit: int                      # characters in one post
    shown: int                      # about what people see before they tap "more"
    hashtags: int                   # the most that make sense there
    kinds: Tuple[str, ...] = KINDS  # what it suits
    links: bool = True              # an address in the text can be tapped
    title: int = 0                  # it has a title of its own, at most this long
    thread: bool = False            # several posts are one thread


NETWORKS: Dict[str, Network] = {
    "community": Network("YouTube community", 1000, 150, 3),
    "instagram": Network("Instagram", 2200, 125, 5, ("video", "short", "picture"), links=False),
    "tiktok": Network("TikTok", 2200, 100, 5, ("video", "short"), links=False),
    "facebook": Network("Facebook", 2000, 250, 3),
    "linkedin": Network("LinkedIn", 3000, 200, 5),
    "x": Network("X", 280, 280, 2, thread=True),
    "threads": Network("Threads", 500, 500, 1),
    "whatsapp": Network("WhatsApp", 700, 300, 0),
    "pinterest": Network("Pinterest", 800, 100, 5, title=100),
    "reddit": Network("Reddit", 5000, 300, 0, ("video", "downloads"), title=300),
    "bluesky": Network("Bluesky", 300, 300, 3),
}

TITLE_MOST, TITLE_SEEN = 100, 70            # YouTube's limit; what a phone shows
DESCRIPTION_MOST = 5000                     # YouTube's limit in characters
FIRST_LINES = 185                           # about what stands above "more"
TAGS_MOST, TAGS_MANY = 500, 15              # YouTube's limit in characters; more than this many add nothing
HASHTAGS_MOST = 5
CHAPTER_LEAST, CHAPTERS_LEAST = 10, 3       # YouTube: seconds; how many
CHAPTER_NAME = 50
SHORT_MOST = 180                            # seconds
EDGE = 0.15                                 # seconds: a clip may lose or catch this much of a word at its edge, nobody hears it
ALT_MOST, ALT_GOOD = 500, 250
PAGE_TITLE, PAGE_TEXT = 60, 160
PICTURE_WORDS = 5
DRAWN = {"video": "picture for posts", "short": "cover", "downloads": "picture for the documents"}      # as its file is called

LABELS = {"learn": "In this video, you will learn:", "chapters": "CHAPTERS", "resources": "RESOURCES",
          "next": "WATCH NEXT", "playlist": "The whole playlist"}

GREETING = re.compile(r"^\W*(hi|hello|hey|welcome|greetings|good (?:morning|afternoon|evening))\b", re.I)
BAIT = re.compile(
    r"you won['’]?t believe|\bsmash (?:that|the)\b|\blike and subscribe\b|\b(?:don['’]?t|do not) forget to (?:like|subscribe|follow|share)\b|"
    r"\btag (?:a|your|three|3) friends?\b|\bcomment [\"'“”‘’]?(?:yes|me|info|interested)\b|\bfollow (?:me )?for more\b|"
    r"\bshare this with (?:\d+|five|ten)\b|\bthis (?:one )?(?:simple|weird) trick\b|\bgo(?:es|ing)? viral\b", re.I)
EMPTY_TAGS = {"fyp", "foryou", "foryoupage", "viral", "explore", "explorepage", "trending", "follow", "followme", "like4like",
              "likeforlike", "followforfollow", "follow4follow", "f4f", "l4l", "instagood", "reels", "shorts", "subscribe"}
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<![\w./-])\+?\d[\d ().-]{8,}\d(?![\w/-])")
URL = re.compile(r"https?://[^\s<>\"')\]]+")
HASHTAG = re.compile(r"(?<![\w/#])#\w+")
SIGNED = re.compile(r"[?&](?:x-amz-|signature=|sig=|token=|expires=|key=)", re.I)
OWN = re.compile(r"\b(?:i|we)(?:['’]m| am|['’]re| are)? (?:made|make|built|build|run|work|created|teach|wrote)\b|\bmy (?:own )?"
                 r"(?:channel|video|site|app|page|project|guide|checklist|template)\b|\bour (?:own )?\w+\b|\bdisclosure\b", re.I)
WEAK_NAME = re.compile(r"\b(?:final|export(?:ed)?|untitled|copy of|new)[ _-]*(?:video|cut|version|v?\d+)?\b(?!\w)|\bv\d+\b|\b(?:img|vid|dsc|mvi)[ _-]?\d+|"
                       r"\b\d{8}\b|\b\d{3,4}p\b", re.I)
# Words that say what kind of file it is, not what it is about.
GENERIC = set("picture image photo graphic video clip film file document post lesson module part slide slides screen screenshot test "
              "recording sheet page".split())
SMALL = set("a an the to of for in on at by with and or but is are be do does did how what when where which who why your you my our "
            "from it its this that i we can should if not as into without before after vs".split())


@dataclass
class Facts:
    """What is known about the finished item, for the checks."""
    kind: str
    name: str
    language: str = "en"
    seconds: float = 0.0
    cues: List[Cue] = field(default_factory=list)
    said: str = ""                                          # everything the item says: captions, lesson
    avatar: Optional[bool] = None                           # the presenter is an AI avatar; None: not known
    documents: Dict[str, List[str]] = field(default_factory=dict)   # {"guide": ["L-01-01-guide-v1.docx", ...], "checklist": ...}
    pictures: int = 1


# ---------------------------------------------------------------- small tools

def at(text: str) -> float:
    """'2:06', '0:20.3' or '1:02:06' -> seconds."""
    m = re.fullmatch(r"(?:(\d+):)?(\d{1,2}):(\d{2}(?:\.\d)?)", str(text).strip())
    if not m or float(m.group(3)) >= 60:
        raise ValueError(f"{text!r} is not a time like 2:06")
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def tenth(seconds: float, up: bool = False) -> str:
    """Where to cut, as '0:20.3', rounded away from the words: down for the
    beginning of a clip, `up` for its end."""
    n = math.ceil(seconds * 10 - 1e-6) if up else math.floor(seconds * 10 + 1e-6)
    return clock(n // 10) + (f".{n % 10}" if n % 10 else "")


def words(text: str) -> List[str]:
    return [w for w in re.findall(r"[\w'’]+", text.lower().replace("’", "'"))]


def core(text: str) -> List[str]:
    """The words that carry the meaning."""
    return [w.removesuffix("'s") for w in words(text) if w not in SMALL]


def share(phrase: str, text: str) -> float:
    """How much of the phrase's core words the text has (plural or not)."""
    want = core(phrase)
    have = {w.rstrip("s") for w in words(text)}
    return sum(1 for w in want if w.rstrip("s") in have) / len(want) if want else 1.0


def weight(network: str, text: str) -> int:
    """Length as the network counts it: X counts every address as 23 and wide
    letters as two; Threads counts emoji by their bytes."""
    if network == "x":
        bare = URL.sub("x" * 23, text)
        return sum(1 if ord(c) < 0x1100 or 0x2000 <= ord(c) <= 0x201F or 0x2032 <= ord(c) <= 0x2037 else 2 for c in bare)
    if network == "threads":
        return sum(len(c.encode("utf-8")) if ord(c) > 0xFFFF else 1 for c in text)
    return len(text)


_UNIT = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
                                    "sixteen seventeen eighteen nineteen".split())}
_TEN = {w: 10 * n for n, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}


def numbers(text: str) -> Set[float]:
    """Every number in a text, written in figures or in English words."""
    out = {float(n.replace(",", "")) for n in re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?", text)}
    total, cur, open_ = 0, 0, False
    for w in [*re.findall(r"[a-z]+", text.lower().replace("-", " ")), ""]:
        if w in _UNIT:
            out |= {float(_UNIT[w])}
            cur, open_ = (cur + _UNIT[w] if open_ and cur % 100 >= 20 and cur % 10 == 0 or open_ and cur % 100 == 0 else _UNIT[w]), True
        elif w in _TEN:
            cur, open_ = (cur + _TEN[w] if open_ and cur % 100 == 0 else _TEN[w]), True
        elif w == "hundred" and open_:
            cur *= 100
        elif w == "thousand" and open_:
            total, cur = (total + cur) * 1000, 0
        elif w == "and" and open_:
            continue
        else:
            if open_:
                out.add(float(total + cur))
            total, cur, open_ = 0, 0, False
    return out


def _bare(text: str) -> str:
    """A text without the numbers that are only names or times."""
    text = URL.sub(" ", text)
    text = re.sub(r"\b\d{1,2}(?::\d{2}){1,2}\b", " ", text)
    text = HASHTAG.sub(" ", text)
    return re.sub(r"(?i)\b(?:lesson|video|part|episode|chapter|step|number|no\.?|clip|unit|module)s? \d+(?:-\d+)?\b", " ", text)


LINK = "{link}"                              # in a post: the address of the video or page, known only once it is public


def linked(text: str, pack: Dict[str, Any], count: bool = False) -> str:
    """A post with its link: the real one, or a note where it goes. `count`:
    something as long as a real one."""
    what = "page" if pack["kind"] == "downloads" else "post" if pack["kind"] == "picture" else "video"
    return text.replace(LINK, pack.get("link") or ("https://youtu.be/xxxxxxxxxxx" if count else f"[link to the {what}]"))


def pin_alt(pack: Dict[str, Any]) -> str:
    """What a pin shows when its post doesn't say: the pack's picture, or
    the first of the finished pictures."""
    return (pack.get("picture") or {}).get("alt") or next(iter(pack.get("alt") or []), "")


def brand_hashtag(cfg: Dict[str, Any]) -> str:
    return cfg["visibility"]["hashtag"] or "#" + re.sub(r"\W", "", cfg["brand"]["name_written"])


def hashtags(pack: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    """The pack's hashtags with the brand's own one last."""
    own = brand_hashtag(cfg)
    return [h for h in pack.get("hashtags", []) if h.lower() != own.lower()] + [own]


def tags(pack: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    b = cfg["brand"]
    out: List[str] = []
    for t in [*pack.get("tags", []), *(cfg["visibility"]["tags"] or [b["name_spoken"], b["name_written"]])]:
        if t.lower() not in (x.lower() for x in out):
            out.append(t)
    return out


def tag_length(ts: Sequence[str]) -> int:
    """As YouTube counts: a tag with a space gets quotes, tags get commas."""
    return sum(len(t) + (2 if " " in t else 0) for t in ts) + max(0, len(ts) - 1)


def playlist(pack: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[str, str]:
    name = pack.get("playlist") or ""
    return name, cfg["visibility"]["playlists"].get(name, "")


def description(pack: Dict[str, Any], cfg: Dict[str, Any]) -> str:
    """The whole YouTube description, hashtags last."""
    d, L = pack["description"], {**LABELS, **(pack.get("labels") or {})}
    parts = [d["first"]]
    if d.get("why"):
        parts.append(d["why"])
    if d.get("learn"):
        parts.append(L["learn"] + "\n" + "\n".join("• " + x for x in d["learn"]))
    if d.get("more"):
        parts.append(d["more"])
    if pack.get("chapters"):
        parts.append(L["chapters"] + "\n" + "\n".join(f"{t} {name}" for t, name in pack["chapters"]))
    if d.get("resources"):
        parts.append(L["resources"] + "\n" + "\n".join(f"{r['text']}: {r['url']}" if r.get("url") else r["text"] for r in d["resources"]))
    if d.get("notes"):
        parts.append("\n".join(d["notes"]))
    nxt, (_, url) = pack.get("watch_next") or {}, playlist(pack, cfg)
    if nxt.get("url") or url:                   # a title nobody can follow is no help
        parts.append(L["next"] + "\n" + "\n".join([x for x in (nxt.get("title"), nxt.get("url")) if x]
                                                  + ([f"{L['playlist']}: {url}"] if url else [])))
    if pack.get("ai_presenter"):
        parts.append(L.get("ai") or cfg["brand"]["ai_disclosure"])
    return "\n\n".join([*parts, " ".join(hashtags(pack, cfg))])


# ---------------------------------------------------------------- the checks

class _Out:
    def __init__(self):
        self.errors: List[str] = []
        self.warnings: List[str] = []

    def no(self, ok: Any, message: str) -> None:
        if not ok:
            self.errors.append(message)

    def look(self, ok: Any, message: str) -> None:
        if not ok:
            self.warnings.append(message)


def _links(pack: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[Set[str], List[str]]:
    v = cfg["visibility"]
    exact = {u for u in (*v["playlists"].values(), pack.get("link"), (pack.get("watch_next") or {}).get("url"),
                         *(r.get("url") for r in (pack.get("description") or {}).get("resources", []))) if u}
    return exact, [u.rstrip("/") for u in (v["website"], v["channel"]) if u]


def _allowed(url: str, exact: Set[str], starts: Sequence[str]) -> bool:
    url = url.rstrip(".,;:!?")
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    own = {(urlsplit(s).hostname or "").removeprefix("www.") for s in starts if "youtube.com" not in s}
    return url in exact or host in own or any(url == s or url.startswith(s + "/") or url.startswith(s + "?") for s in starts)


def _spelled(cfg: Dict[str, Any]) -> Optional["re.Pattern[str]"]:
    """Finds the brand's name in any spelling."""
    parts = words(cfg["brand"]["name_spoken"])
    return re.compile(r"\b" + r"[\s-]?".join(map(re.escape, parts)) + r"\b", re.I) if parts else None


def _no_address(text: str, starts: Sequence[str]) -> str:
    """Without the user's own web address as people say it: www.name.com."""
    for host in {h for h in (urlsplit(u).hostname for u in starts) if h}:
        text = re.sub(rf"(?i)(?<![\w.])(?:www\.)?{re.escape(re.sub(r'^www[.]', '', host))}(?![\w-])", " ", text)
    return text


def _text(out: _Out, where: str, text: str, cfg: Dict[str, Any], exact: Set[str], starts: Sequence[str]) -> None:
    """What holds for every sentence the public will read."""
    if "TODO" in text:
        out.errors.append(f"{where}: still to be written")
        return
    out.no("  " not in text, f"{where}: two spaces in a row")
    out.look(not re.search("[—–]", text), f"{where}: a long dash; a comma or a full stop reads better")
    out.no(not EMAIL.search(text), f"{where}: an email address must not be in a public text")
    for m in PHONE.finditer(URL.sub(" ", text)):
        out.no(sum(c.isdigit() for c in m.group()) < 10, f"{where}: a phone number must not be in a public text")
    out.no(not INVITE.search(text), f"{where}: that address is a private invite")
    for url in URL.findall(text):
        out.no(not SIGNED.search(url), f"{where}: a signed or private address: {url[:60]}")
        out.no(INVITE.search(url) or _allowed(url, exact, starts),
               f"{where}: {url} is not your website, channel or playlist, and not in description.resources")
    m = BAIT.search(text)
    out.no(m is None, f"{where}: \"{m.group() if m else ''}\" begs for a reaction; say what the reader gets instead")
    out.look(not re.search(r"\bguarantee", text, re.I), f"{where}: \"guarantee\": keep it only if the source says exactly that")
    name = cfg["brand"]["name_written"]
    pat = _spelled(cfg)
    for m in pat.finditer(_no_address(HASHTAG.sub(" ", URL.sub(" ", text)), starts)) if pat else ():
        out.no(m.group() == name, f"{where}: write {name}, not \"{m.group()}\"")
    out.look("@" not in EMAIL.sub("", text) or not re.search(r"(?<!\w)@\w", URL.sub("", text)),
             f"{where}: it names somebody with @; keep that only if they agreed or it is your own page")


def _tag_words(out: _Out, where: str, found: Sequence[str], most: int) -> None:
    out.no(len(found) <= most, f"{where}: {len(found)} hashtags; {most or 'none'} at most")
    out.no(len({h.lower() for h in found}) == len(found), f"{where}: a hashtag comes twice")
    for h in found:
        out.no(h[1:].lower() not in EMPTY_TAGS, f"{where}: {h} says nothing about the topic")


def _fresh(cues: Sequence[Cue], i: int) -> bool:
    """Does a sentence, or a new part after a rest, begin with this caption?"""
    return i == 0 or bool(re.search(r"[.?!:…]['\"”’)]*$", cues[i - 1].text.strip())) or cues[i - 1].end < cues[i].start - 0.25


def spoken(cues: Sequence[Cue]) -> List[Tuple[float, float, str]]:
    """The captions put together to what is said in one go: (from, to, its first words)."""
    first = [i for i in range(len(cues)) if _fresh(cues, i)]
    return [(cues[a].start, max(c.end for c in cues[a:b]), cues[a].text) for a, b in zip(first, [*first[1:], len(cues)])]


def _cut(cues: Sequence[Cue], t: float, end: bool = False) -> Optional[str]:
    """None when a clip can begin (`end`: stop) at t with whole sentences,
    else what is wrong and which times are right."""
    rows = spoken(cues)
    i = next((i for i, (a, z, _) in enumerate(rows) if a + EDGE < t < z - EDGE), None)
    if i is None:
        return None
    a, z, text = rows[i]
    use = [tenth(rows[i - 1][1], True)] * (i > 0) + [tenth(z, True)] if end else [tenth(a)] + [tenth(r[0]) for r in rows[i + 1:i + 2]]
    return f"it {'stops' if end else 'starts'} in the middle of \"{text[:50]}\"; use {' or '.join(use)}"


def _near(cues: Sequence[Cue], t: float) -> Optional[str]:
    """None when a chapter can begin at t, else what is wrong."""
    if not cues:
        return None
    # Chapters are whole seconds, so the words may start a moment later; a silence before them is fine too.
    near = [c for c in cues if -0.5 <= c.start - t <= 1.5]
    if near:
        c = min(near, key=lambda c: abs(c.start - t))
        return None if _fresh(cues, cues.index(c)) else f"it starts in the middle of a sentence: \"{c.text[:50]}\""
    running = [c for c in cues if c.start < t < c.end]
    if not running and any(0 <= c.start - t <= 5 for c in cues):
        return None
    return "no sentence starts there" + (f"; the voice is saying \"{running[0].text[:50]}\"" if running else "")


def _packaging(out: _Out, pack: Dict[str, Any], cfg: Dict[str, Any], facts: Facts, check_text) -> None:
    """Title, first lines, description, tags, hashtags: what YouTube shows."""
    phrase = pack["search"]["phrase"]
    titles = [pack["title"], *pack["other_titles"]]
    for t in titles:
        check_text("a title", t)
        out.no(len(t) <= TITLE_MOST, f"title: {len(t)} characters, {TITLE_MOST} at most: {t}")
        out.no(not set("<>") & set(t), f"title: < and > are not allowed: {t}")
    out.no(len({t.lower() for t in titles}) == len(titles), "the titles repeat each other")
    out.look(len(pack["title"]) <= TITLE_SEEN, f"title: {len(pack['title'])} characters; a phone cuts it after about {TITLE_SEEN}")
    out.look(pack["title"] != pack["title"].upper(), "title: all capitals looks like shouting")
    if facts.language == cfg["languages"]["default"]:
        out.look(share(phrase, pack["title"]) >= 0.5, f"title: the words people search for (\"{phrase}\") are not in it")
        out.look(any(w.rstrip("s") in {x.rstrip("s") for x in words(pack["title"][:40])} for w in core(phrase)) or not core(phrase),
                 "title: put the words people search for near its beginning")
    d = pack["description"]
    out.no(not GREETING.search(d["first"]), "description: the first lines greet; say what the viewer gets")
    out.look(len(d["first"]) <= FIRST_LINES, f"description: the first lines have {len(d['first'])} characters; about "
                                             f"{FIRST_LINES} stand above \"more\"")
    if facts.language == cfg["languages"]["default"]:
        out.look(share(phrase, d["first"]) >= 0.5, f"description: the first lines do not say \"{phrase}\"")
    whole = description(pack, cfg)
    out.no(len(whole) <= DESCRIPTION_MOST, f"description: {len(whole)} characters, {DESCRIPTION_MOST} at most")
    out.no(not set("<>") & set(whole), "description: < and > are not allowed")
    for key, value in d.items():
        for i, x in enumerate(value if isinstance(value, list) else [value]):
            t = x if isinstance(x, str) else f"{x.get('text', '')} {x.get('url', '')}".strip()
            check_text(f"description, {key}" + (f" {i + 1}" if isinstance(value, list) else ""), t)
    hs = hashtags(pack, cfg)
    _tag_words(out, "hashtags", hs, HASHTAGS_MOST)
    out.no(all(re.fullmatch(r"#\w+", h) for h in hs), "hashtags: each one is # and one word")
    out.look(len(hs) >= 3, f"hashtags: {len(hs)}; three to five help most")
    ai = pack.get("ai_presenter")
    out.no(ai is not None, "ai_presenter: say true when the presenter is an AI avatar, false for a video of the person themselves; viewers "
                           "have a right to know")
    out.no(ai is None or facts.avatar is None or ai == facts.avatar, "ai_presenter: this video was made with the AI avatar, so it is true")
    if ai:
        out.no(cfg["brand"]["ai_disclosure"] or (pack.get("labels") or {}).get("ai"),
               "ai_presenter: set brand.ai_disclosure in gradvault.toml, so every description says it")
    if facts.language != cfg["languages"]["default"]:
        need = {*LABELS, *(["ai"] if ai else [])} - set(pack.get("labels") or {})
        out.no(not need, f"labels: write {', '.join(sorted(need))} in {facts.language}; they are part of the description")
        out.look(False, f"these texts are in {facts.language}: a fluent reader has to read them before you use them")
    name, url = playlist(pack, cfg)
    if cfg["visibility"]["playlists"]:
        out.no(name in cfg["visibility"]["playlists"], f"playlist: choose one of {', '.join(cfg['visibility']['playlists'])}")


def _video(out: _Out, pack: Dict[str, Any], cfg: Dict[str, Any], facts: Facts, check_text) -> None:
    ts = tags(pack, cfg)
    out.no(tag_length(ts) <= TAGS_MOST, f"tags: {tag_length(ts)} characters, {TAGS_MOST} at most")
    out.no(len({t.lower() for t in pack["tags"]}) == len(pack["tags"]), "tags: one comes twice")
    out.no(not any("#" in t or "," in t for t in ts), "tags: no # and no comma inside a tag")
    out.look(5 <= len(ts) <= TAGS_MANY, f"tags: {len(ts)}; between 5 and {TAGS_MANY} is enough")
    out.look(words(pack["tags"][0]) == words(pack["search"]["phrase"]) if pack["tags"] else False,
             "tags: put the words people search for first, exactly as they type them")
    chapters = [(at(t), t, name) for t, name in pack["chapters"]]
    if chapters or facts.seconds >= 60:
        out.no(len(chapters) >= CHAPTERS_LEAST, f"chapters: YouTube needs {CHAPTERS_LEAST} or more")
        out.no(chapters and chapters[0][0] == 0, "chapters: the first one must be at 0:00")
    end = facts.seconds or None
    for i, (t, shown, name) in enumerate(chapters):
        after = chapters[i + 1][0] if i + 1 < len(chapters) else end
        out.no(after is None or after - t >= CHAPTER_LEAST, f"chapters: \"{name}\" at {shown} is shorter than {CHAPTER_LEAST} seconds")
        out.no(len(name) <= CHAPTER_NAME, f"chapters: \"{name}\" is longer than {CHAPTER_NAME} characters")
        check_text(f"chapter {shown}", name)
        why = _near(facts.cues, t) if t else None
        out.no(why is None, f"chapters: {shown} \"{name}\": {why}")
    check_text("pinned_comment", pack["pinned_comment"])
    out.look("?" in pack["pinned_comment"], "pinned_comment: a real question gets answers")
    for c in pack.get("cards", []):
        out.no(end is None or at(c["at"]) < end - 5, f"cards: {c['at']} is too close to the end")
        check_text(f"card {c['at']}", c["title"], False)
    out.no(len(pack.get("cards", [])) <= 5, "cards: YouTube allows five")
    out.look(pack["shorts"], "shorts: no part of this video stands on its own? One good clip brings more people than none")
    for n, s in enumerate(pack["shorts"], 1):
        a, z = at(s["from"]), at(s["to"])
        out.no(0 < z - a <= SHORT_MOST and (end is None or z <= end + 1), f"shorts {n}: {s['from']} to {s['to']} is not a clip of this video")
        out.look(10 <= z - a <= 60, f"shorts {n}: {z - a:.0f} seconds; 15 to 60 are watched to the end most")
        for why in (_cut(facts.cues, a), _cut(facts.cues, z, end=True)):
            out.no(why is None, f"shorts {n}: {why}")
        first = next((c.start for c in facts.cues if c.end > a + EDGE), a)
        out.look(first - a <= 1, f"shorts {n}: nobody speaks for the first {first - a:.0f} seconds; start at {tenth(first)}")
        check_text(f"shorts {n}", s["title"])
        check_text(f"shorts {n}, first words", s["first_words"])
        out.no(len(s["title"]) <= TITLE_MOST, f"shorts {n}: the title is longer than {TITLE_MOST} characters")


def _art(out: _Out, pack: Dict[str, Any], facts: Facts, check_text) -> None:
    p = pack.get("picture")
    if not p:
        return
    line = re.sub(r"\*", "", " ".join(p["words"]))
    check_text("picture, words", line)
    n = len(line.split())
    out.no(1 <= n <= PICTURE_WORDS, f"picture: {n} words; {PICTURE_WORDS} at most, or nobody reads them on a phone")
    title = pack.get("title") or (pack.get("page") or {}).get("title", "")
    if core(line) and facts.kind in ("video", "short"):
        out.no(share(line, title) < 1.0, "picture: its words only repeat the title; let them add something, a question or the surprise")
    if p.get("alt"):
        _alt(out, "picture", p["alt"], check_text)


def _alt(out: _Out, where: str, text: str, check_text) -> None:
    check_text(f"{where}, alt text", text, "figures")       # "four boxes" only counts what is seen
    out.no(len(text) <= ALT_MOST, f"{where}: the alt text has {len(text)} characters, {ALT_MOST} at most")
    out.look(len(text) <= ALT_GOOD, f"{where}: the alt text is long; one or two sentences are enough")
    out.look(not re.match(r"(?i)(an? |the )?(image|picture|photo|graphic) (of|showing)\b", text),
             f"{where}: the alt text need not say that it is a picture")


def _posts(out: _Out, pack: Dict[str, Any], cfg: Dict[str, Any], facts: Facts, check_text) -> None:
    from .textscan import shingles, similarity

    on = [n for n in cfg["visibility"]["networks"] if n != "youtube"]
    posts = pack["posts"]
    for n in posts:
        out.no(n in NETWORKS, f"posts: {n!r} is not one of {', '.join(NETWORKS)}")
        out.look(n not in NETWORKS or n in on, f"posts: {n} is not in visibility.networks")
    for n in on:
        if facts.kind in NETWORKS[n].kinds:
            out.no(posts.get(n), f"posts: nothing for {NETWORKS[n].label}; write one, or say why not: {{\"not_this_time\": \"...\"}}")
    seen: List[Tuple[str, str]] = []
    for n, rows in posts.items():
        net = NETWORKS.get(n)
        if net is None or isinstance(rows, dict):
            continue
        for i, p in enumerate(rows, 1):
            where = net.label + (f" {i}" if len(rows) > 1 else "")
            text = p["text"]
            check_text(where, text)
            size = weight(n, linked(text, pack, count=True))
            out.no(size <= net.limit, f"{where}: {size} characters, {net.limit} at most")
            _tag_words(out, where, HASHTAG.findall(text), net.hashtags)
            first = re.split(r"\n|(?<=[.?!])\s", text.strip(), maxsplit=1)[0]
            out.look(len(first) <= net.shown, f"{where}: the first sentence has {len(first)} characters; people see about {net.shown} before \"more\"")
            out.no(not GREETING.search(text), f"{where}: it starts with a greeting; start with the problem or the result")
            out.no(net.links or not (URL.search(text) or LINK in text), f"{where}: an address can't be tapped there; write \"link in bio\"")
            if net.title:
                out.no(p.get("title"), f"{where}: it needs a title")
                if p.get("title"):
                    check_text(f"{where}, title", p["title"])
                    out.no(len(p["title"]) <= net.title, f"{where}: the title has {len(p['title'])} characters, {net.title} at most")
            if n == "pinterest":
                out.no(p.get("where"), f"{where}: name the board in \"where\"")
                out.no(p.get("alt") or pin_alt(pack), f"{where}: the pin needs an alt text")
            if n == "reddit":
                out.no(p.get("where"), f"{where}: name the community in \"where\", and read its rules first")
                brand = cfg["brand"]["name_written"].lower() in text.lower() or bool(URL.search(text))
                out.no(not brand or OWN.search(text), f"{where}: say that it is your own work (\"I made ...\")")
            if n == "tiktok" and facts.language == cfg["languages"]["default"]:
                out.look(share(pack["search"]["phrase"], first) >= 0.5, f"{where}: say \"{pack['search']['phrase']}\" in the first sentence")
            m = re.match(r"(?i)\s*clip (\d+)", p.get("with", ""))
            if m and facts.kind == "video":
                out.no(1 <= int(m.group(1)) <= len(pack.get("shorts", [])), f"{where}: there is no clip {m.group(1)} in \"shorts\"")
            if p.get("alt"):
                _alt(out, where, p["alt"], check_text)
            seen.append((n, text))
    for i, (a, x) in enumerate(seen):
        for b, y in seen[i + 1:]:
            if a == b or min(len(words(x)), len(words(y))) < 12:
                continue
            if similarity(shingles(x, 4), shingles(y, 4))[1] >= 0.7:
                out.errors.append(f"posts: {NETWORKS[a].label} and {NETWORKS[b].label} say the same words; write each one for its page")


def _downloads(out: _Out, pack: Dict[str, Any], facts: Facts, check_text) -> None:
    p = pack["page"]
    check_text("page, title", p["title"])
    check_text("page, description", p["description"])
    out.no(len(p["title"]) <= PAGE_TITLE, f"page: the title has {len(p['title'])} characters; a search result shows {PAGE_TITLE}")
    out.no(50 <= len(p["description"]) <= PAGE_TEXT, f"page: the description has {len(p['description'])} characters; use 50 to {PAGE_TEXT}")
    out.no(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", p["address"]) and len(p["address"]) <= 70,
           "page: the address is short, small letters and - only, for example how-to-write-an-academic-cv")
    got = [d["kind"] for d in pack["documents"]]
    out.no(len(set(got)) == len(got), "documents: a kind is listed twice")
    for k in sorted(set(facts.documents) - set(got)):
        out.errors.append(f"documents: the {k} is missing from the list")
    for k in sorted(set(got) - set(facts.documents)):
        out.errors.append(f"documents: there is no {k} among the finished files")
    for d in pack["documents"]:
        check_text(f"documents, {d['kind']}", f"{d['name']}. {d['for']}")


def check(pack: Dict[str, Any], cfg: Dict[str, Any], facts: Facts) -> Tuple[List[str], List[str]]:
    """(errors, warnings). An error stops `build`; a warning is advice to
    follow or to answer."""
    from .schemas import problems

    out = _Out()
    out.errors += problems("visibility", pack)
    if out.errors:                              # the parts below rely on the shape
        return out.errors, out.warnings
    exact, starts = _links(pack, cfg)
    texts: List[str] = []

    def check_text(where: str, text: str, own: Any = True) -> None:
        """`own`: compare its numbers with the item: all of them, only the
        "figures", or none (the title of another video has its own)."""
        if own and "TODO" not in text:
            texts.append(re.sub(r"[^\W\d_]+", " ", text) if own == "figures" else text)
        _text(out, where, text, cfg, exact, starts)

    out.no(pack["kind"] == facts.kind, f"kind: the item is a {facts.kind}, not a {pack['kind']}")
    out.no(pack["language"] == facts.language, f"language: the item is in {facts.language}, not {pack['language']}")
    out.no(not re.search(r"[\\/:*?\"<>|\n]", pack["name"]) and pack["name"].strip(". ") == pack["name"],
           "name: it becomes a file name; leave out \\ / : * ? \" < > | and a dot or space at the end")
    about = [w for w in core(pack["name"]) if w not in GENERIC and not w.isdigit()]
    out.no("TODO" not in pack["name"] and not WEAK_NAME.search(pack["name"]) and about,
           f"name: \"{pack['name']}\" does not say what it is about")
    check_text("promise", pack["promise"])
    check_text("search, phrase", pack["search"]["phrase"])
    n = len(pack["search"]["phrase"].split())
    out.look(2 <= n <= 9, f"search: \"{pack['search']['phrase']}\" has {n} words; people type two to nine")
    out.no("TODO" not in pack["search"]["checked"], "search: say where you checked what people type, and when")
    out.no(not any("TODO" in x for x in pack.get("open_points", [])), "open_points: still to be written")
    if facts.kind in ("video", "short"):
        _packaging(out, pack, cfg, facts, check_text)
        if pack["watch_next"]:
            check_text("watch_next", pack["watch_next"]["title"], False)
    if facts.kind == "video":
        _video(out, pack, cfg, facts, check_text)
    if facts.kind == "downloads":
        _downloads(out, pack, facts, check_text)
    if facts.kind == "picture":
        out.no(len(pack["alt"]) == facts.pictures, f"alt: {len(pack['alt'])} text(s) for {facts.pictures} picture(s)")
        for i, a in enumerate(pack["alt"], 1):
            _alt(out, f"picture {i}" if facts.pictures > 1 else "picture", a, check_text)
    _art(out, pack, facts, check_text)
    _posts(out, pack, cfg, facts, check_text)
    said = numbers(facts.said)
    odd = sorted({n for t in texts for n in numbers(_bare(re.sub(r"\*", "", t)))} - said)
    if odd and facts.said:
        shown = ", ".join(f"{n:g}" for n in odd[:12])
        where = {"picture": "in its lesson", "downloads": "in its documents"}.get(facts.kind, "said in it")
        out.warnings.append(f"numbers that are not {where}: {shown}. Count again, or take them out")
    return list(dict.fromkeys(out.errors)), list(dict.fromkeys(out.warnings))


# ---------------------------------------------------------------- the texts for the creator

def _block(title: str, body: str) -> str:
    return f"{title}\n{body}"


def _join(blocks: Iterable[str]) -> str:
    return "\n\n\n".join(b for b in blocks if b) + "\n"


def _open(pack: Dict[str, Any]) -> str:
    """What only the creator can decide or give. It stands first, or nobody sees it."""
    rows = pack.get("open_points") or []
    return _block("OPEN POINTS FOR YOU", "\n".join("- " + x for x in rows)) if rows else ""


KIDS = "Made for kids: say what is true. For students and adults it is \"No\""
MADE_WITH_AI = "Altered or synthetic content: Yes, because the presenter looks real and is an AI avatar"
_HEADING = re.compile(r"^(OPEN POINTS FOR YOU|TITLE|OTHER TITLES YOU CAN USE|DESCRIPTION AND HASHTAGS|TAGS|COMMENT TO PIN|IN YOUTUBE STUDIO)"
                      r"(?:, AFTER THE UPLOAD| \([^)\n]*\))?[ \t]*$", re.M)


def youtube_text(pack: Dict[str, Any], cfg: Dict[str, Any], files: Dict[str, str]) -> str:
    """Everything for the upload, in the order YouTube Studio asks for it."""
    from .langsupport import name_of

    short = pack["kind"] == "short"
    rows = [f"Category: {cfg['visibility']['category']}", f"Video language: {name_of(pack['language'])}"]
    if files.get("captions"):
        rows.append(f"Subtitles: {files['captions']}")
    if pack.get("playlist"):
        rows.append(f"Playlist: {pack['playlist']}")
    nxt, (_, whole) = pack.get("watch_next") or {}, playlist(pack, cfg)
    title = f"{nxt['name']}: {nxt['title']}" if nxt.get("name") else nxt.get("title", "")
    if short:
        rows += [f"Related video: {title}"] if nxt else []
    else:
        rows.append(f"End screen, last 5 seconds: {'the playlist and Subscribe' if pack.get('playlist') else 'Subscribe'}"
                    + (f". When both videos are public, add {title}" if nxt else ""))
    if nxt and not short and not nxt.get("url") and not whole:
        rows.append(f"Later: when \"{nxt['title']}\" is public, add WATCH NEXT with its title and address to the description")
    rows += [f"Card at {c['at']}, when both videos are public: {(c['to'] + ', ') if c.get('to') else ''}{c['title']}"
             for c in pack.get("cards", [])]
    rows.append(KIDS)
    if pack.get("ai_presenter"):
        rows.append(MADE_WITH_AI)
    ts = tags(pack, cfg) if not short else []
    return _join([
        _open(pack), _block("TITLE", pack["title"]), _block("OTHER TITLES YOU CAN USE", "\n".join(pack["other_titles"])),
        _block("DESCRIPTION AND HASHTAGS", description(pack, cfg)), _block("TAGS", ", ".join(ts)) if ts else "",
        _block("COMMENT TO PIN (when the video is public)", pack["pinned_comment"]) if pack.get("pinned_comment") else "",
        _block("IN YOUTUBE STUDIO, AFTER THE UPLOAD", "\n".join(rows))])


def youtube_parts(text: str) -> Dict[str, str]:
    """That text taken apart again: {heading: what stands below it}."""
    found = list(_HEADING.finditer(text))
    return {m.group(1): text[m.end():n.start() if n else None].strip() for m, n in zip(found, [*found[1:], None])}


def _post_blocks(pack: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    out = []
    order = [n for n in cfg["visibility"]["networks"] if n in pack["posts"]] + \
            [n for n in pack["posts"] if n not in cfg["visibility"]["networks"]]
    for n in order:
        rows, net = pack["posts"][n], NETWORKS[n]
        if isinstance(rows, dict):
            out.append(_block(net.label.upper(), f"Nothing this time: {rows['not_this_time']}"))
            continue
        many = len(rows) > 1
        head = net.label.upper() + (f" (a thread of {len(rows)}: post each one as a reply to the one before)" if many and net.thread
                                    else f" ({len(rows)} posts, for different days)" if many else "")
        parts = []
        for i, p in enumerate(rows, 1):
            lines = [f"{i} of {len(rows)}"] if many else []
            if p.get("where"):
                lines.append(f"{'Board' if n == 'pinterest' else 'Where'}: {p['where']}")
            if p.get("with"):
                lines.append(f"Goes with: {p['with']}")
            alt = p.get("alt") or (pin_alt(pack) if n == "pinterest" else "")
            if alt:
                lines.append(f"Alt text: {alt}")
            if p.get("title"):
                lines.append(f"Title: {p['title']}")
            text = linked(p["text"], pack)
            parts.append("\n".join([*lines, "", text] if lines else [text]))
        out.append(_block(head, "\n\n".join(parts)))
    return out


AFTER = {
    "video": ["Look at it on a phone: the picture, HD, the first ten seconds.",
              "Pin the comment. Answer every real question.",
              "Write the YouTube community post, and link the new video from older ones on the same topic.",
              "Look at the numbers after 24 hours, 72 hours and 7 days. Few people see it: the topic or the title. Many see it, few "
              "click: the picture or the title. Many click, few stay: the first 30 seconds."],
    "short": ["Look at it on a phone: nothing important under the buttons or the caption.",
              "Choose the long video as its related video.", "Answer every real question; a good one is your next Short."],
    "picture": ["Look at it on a phone: every word can be read, and nothing is cut off.", "Answer every real question; a good one is your next picture.",
                "After a week, see where people saved it or sent it on. Make more like that one."],
    "downloads": ["Open every file from the page once, on a phone too.", "Answer every real question."],
}


def posts_text(pack: Dict[str, Any], cfg: Dict[str, Any], facts: Facts) -> str:
    """Posts for the other networks, the clips, and what to do afterwards."""
    what = {"video": "the video", "short": "the video", "picture": "the picture", "downloads": "the page"}[pack["kind"]]
    lead = [f"Nothing here has been posted. Use it when {what} is ready for everybody: one or two pages a day, not all at once."]
    if not pack.get("link") and any(LINK in r["text"] for rows in pack["posts"].values() if isinstance(rows, list) for r in rows):
        lead.append("Where it says [link to the ...], put the address in: it exists once this is public.")
    if pack.get("ai_presenter"):
        lead.append("When you post the video or a clip of it, switch on the label for AI content: the presenter is an AI avatar.")
    blocks = [_block(f"POSTS FOR: {pack['name']}", "\n".join(lead))]
    if pack["kind"] == "picture":
        blocks.insert(0, _open(pack))
        n = len(pack["alt"])
        blocks.append(_block("ALT TEXT (what the picture shows, for people who can't see it)",
                             "\n".join((f"{i}. " if n > 1 else "") + a for i, a in enumerate(pack["alt"], 1))))
    else:
        blocks.append(_block(f"ALT TEXT OF THE {DRAWN[pack['kind']].upper()} (what it shows, for people who can't see it)", pack["picture"]["alt"]))
    blocks += _post_blocks(pack, cfg)
    if pack.get("shorts"):
        rows = [f"{i}. From {s['from']} to {s['to']} ({at(s['to']) - at(s['from']):.0f} seconds)\n   Title: {s['title']}\n"
                f"   First words on the screen: {s['first_words']}" for i, s in enumerate(pack["shorts"], 1)]
        rows.append("The tenths matter: they are where a sentence begins and ends. Make the clips upright, 1080 x 1920, with large captions and "
                    "without another page's mark. On YouTube, choose this video as the Short's related video.")
        blocks.append(_block("CLIPS FOR SHORTS, REELS AND TIKTOK", "\n\n".join(rows)))
    blocks.append(_block("AFTER IT IS PUBLIC", "\n".join("- " + x for x in AFTER[pack["kind"]])))
    return _join(blocks)


def page_text(pack: Dict[str, Any], cfg: Dict[str, Any], facts: Facts) -> str:
    """For the page that offers a lesson's documents, then the posts."""
    p = pack["page"]
    site = cfg["visibility"]["website"].rstrip("/")
    files = "\n".join(f"{d['name']}\n   {d['for']}\n   {', '.join(facts.documents.get(d['kind'], []))}" for d in pack["documents"])
    return _join([
        _open(pack), _block("TITLE OF THE PAGE (what a search result shows)", p["title"]), _block("DESCRIPTION OF THE PAGE", p["description"]),
        _block("END OF ITS ADDRESS", (f"{site}/.../" if site else ".../") + p["address"]),
        _block("THE FILES, AS PEOPLE SHOULD SEE THEM", files)]).rstrip("\n") + "\n\n\n" + posts_text(pack, cfg, facts)
