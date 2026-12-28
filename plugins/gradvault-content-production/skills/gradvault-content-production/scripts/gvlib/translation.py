"""Translations of approved files: master lessons, assessments,
storyboards and video captions, plus the interface labels.

English (the configured default) stays the source. A translation is a copy
of an approved source version in which only the wording changes:

- **Structure parity.** Ids, claim references, verbatim source quotes,
  answers, objectives, layouts, timings and every other non-text value
  must equal the source's (`parity`). Quotes stay in the source's language,
  so every translated claim still traces to the same lines of a source.
- **Text checks** on each translated string (`text_checks`): numbers kept
  by value (separators and digits of any script; counts in words warned),
  do-not-translate names kept, approved glossary terms used as whole words
  (proposed ones warned), `{placeholders}` and bullet markers kept, length
  plausible, written in the language's script, not left untranslated and
  not still reading as English.
- **Versions.** Saved revisions are immutable: lessons/<id>/<source>/<lang>/rR.json
  with a bilingual review sheet beside it (rR.review.md). The number is
  chosen under the manifest lock; a file left by a save that did not
  finish is adopted (same text) or stepped over (other text).
- **Approval** needs a *named fluent reviewer* (never the assistant, an
  engine or a placeholder; one of `languages.reviewers.<lang>` when the
  user keeps a register) and the user's words. Until then every revision is a draft that needs fluent
  review, and nothing is built from it.
- **Outdated** when a newer source version is approved, when the source
  itself goes stale, or when the text breaks a glossary term approved since.

The manifest keeps translations[kind][lesson][lang].versions["N.R"] and
translations.labels[lang].
"""
from __future__ import annotations

import copy
import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from . import glossary as gl
from . import jsonio, langsupport, schemas
from . import lesson as ls
from .manifest import StateError, Workspace
from .policy import require_content_phase

KINDS = ("lesson", "assessment", "storyboard", "captions")
TRANSLATABLE = {
    "lesson": {"title", "audience", "summary", "text", "term", "definition", "heading", "body", "slide_points",
               "mistake", "fix", "q", "a", "label", "detail", "columns", "rows", "limitations", "glossary_terms",
               "why", "needed", "hook", "key_line", "call_to_action"},
    "assessment": {"title", "instructions", "stem", "scenario", "model_answer", "guidance", "explanation",
                   "rubric", "text"},
    "storyboard": {"title", "narration", "lines", "eyebrow", "description", "notes"},
    "captions": {"text"},
}
TOP_FREE = {"language", "translated_from", "version", "status", "revision"}
SET_BY_TOOL = ("version", "status", "revision")
# a number: digits (any script) joined by decimal or grouping separators
THOUSANDS = "\u00a0\u202f\u2009'\u2019\u066c"
NUM = re.compile(r"\d+(?:[.,\u066b]\d+|[" + THOUSANDS + r"]\d{3})*")
PLACE = re.compile(r"\{[a-z_]+\}")
WORDS = re.compile(r"[^\W\d_]{2,}", re.UNICODE)
LETTER_WORDS = re.compile(r"[^\W\d_]+", re.UNICODE)
MARKS = "\u0300-\u036f"
APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'", "\u2032": "'", "`": "'", "\u00b4": "'"})
CAPTION_LINE = 42          # characters per caption line before a warning
CAPTION_CPS = 20.0         # characters per second before a warning


class TranslationError(ValueError):
    pass


# ---------------------------------------------------------------- basics

def content_sha(d: Dict[str, Any]) -> str:
    return jsonio.sha256_json({k: v for k, v in d.items() if k not in SET_BY_TOOL})


def _store(kind: str):
    if kind == "assessment":
        from . import assess

        return assess.STORE
    from . import storyboard

    return storyboard.STORE


def detect_kind(d: Dict[str, Any]) -> str:
    if "cues" in d:
        return "captions"
    if "scenes" in d:
        return "storyboard"
    if "items" in d:
        return "assessment"
    if "sections" in d:
        return "lesson"
    raise TranslationError("not a lesson, assessment, storyboard or captions translation")


def lesson_of(d: Dict[str, Any]) -> str:
    return d.get("lesson_id") or d["id"]


def tdir(ws: Workspace, kind: str, lid: str, version: int, lang: str) -> Path:
    sub = {"lesson": f"v{version}", "assessment": f"assessments/v{version}",
           "storyboard": f"storyboards/v{version}", "captions": f"captions/s{version}"}[kind]
    return ws.layout.lessons / lid / sub / lang


def draft_path(ws: Workspace, kind: str, lid: str, lang: str) -> Path:
    return ws.layout.lessons / lid / "translations" / lang / f"{kind}-draft.json"


def _cfg(ws: Workspace, cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if cfg is not None:
        return cfg
    from .config import load

    return load(ws.layout.config)


def records(m: Dict[str, Any], kind: str, lid: str, lang: str) -> Dict[str, Dict[str, Any]]:
    return (((m.get("translations") or {}).get(kind) or {}).get(lid) or {}).get(lang, {}).get("versions", {})


def latest(recs: Dict[str, Dict[str, Any]], status: Optional[str] = None, version: Optional[int] = None
           ) -> Optional[Dict[str, Any]]:
    ok = [r for r in recs.values() if (status is None or r["status"] == status)
          and (version is None or r["version"] == version)]
    return max(ok, key=lambda r: (r["version"], r["revision"])) if ok else None


def approved_record(m: Dict[str, Any], kind: str, lid: str, lang: str, version: Optional[int] = None
                    ) -> Optional[Dict[str, Any]]:
    return latest(records(m, kind, lid, lang), "approved", version)


def default_lang(cfg: Dict[str, Any]) -> str:
    return cfg["languages"]["default"]


# ---------------------------------------------------------------- the source

def source(ws: Workspace, cfg: Dict[str, Any], kind: str, lid: str, version: Optional[int] = None
           ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The source-language object a translation copies, and its
    {version, sha256, status} (the approved one when version is None)."""
    if kind == "lesson":
        try:
            data, vrec = ls.load_version(ws, lid, version, approved_only=version is None)
        except ls.LessonError as e:
            raise TranslationError(str(e)) from None
        return data, {"version": data["version"], "sha256": ls.content_sha(data), "status": vrec["status"]}
    if kind in ("assessment", "storyboard"):
        st = _store(kind)
        try:
            data, vrec = st.load(ws, lid, version, approved_only=version is None)
        except ValueError as e:
            raise TranslationError(str(e)) from None
        return data, {"version": data["version"], "sha256": st.content_sha(data), "status": vrec["status"]}
    return caption_source(ws, cfg, lid)


def caption_source(ws: Workspace, cfg: Dict[str, Any], lid: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Captions to translate: the sidecar of the current source-language video."""
    from . import timing
    from .deliverables import state

    lang = default_lang(cfg)
    did = f"D-{lid}-video-{lang}-mp4"
    rec = ws.load()["deliverables"].get(did)
    if not rec or not rec.get("sidecar"):
        raise TranslationError(f"no final {lang} video for {lid} yet (`gv.py video compose {lid} --final`); "
                               "captions are translated from its sidecar SRT")
    st, why = state(ws, rec)
    if st != "current":
        raise TranslationError(f"{did} is {st}: " + "; ".join(why))
    srt = ws.layout.abs(rec["sidecar"]["path"])
    if not srt.is_file() or jsonio.sha256_file(srt) != rec["sidecar"]["sha256"]:
        raise TranslationError(f"{rec['sidecar']['path']} is missing or changed since the video was built")
    cues = timing.parse_srt(srt.read_text(encoding="utf-8-sig"))
    data = {"schema_version": 1, "lesson_id": lid, "language": lang,
            **({"synthetic": True} if rec.get("synthetic") else {}),
            "video": did, "cues": [{"n": i, "start": timing.fmt(c.start), "end": timing.fmt(c.end), "text": c.text}
                                   for i, c in enumerate(cues, 1)]}
    sv = (rec.get("storyboard") or {}).get("version") or 1
    return data, {"version": sv, "sha256": rec["sidecar"]["sha256"], "status": "approved", "deliverable": did}


def _strip(d: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in d.items() if k not in SET_BY_TOOL}


# ---------------------------------------------------------------- skeleton

def skeleton(ws: Workspace, cfg: Dict[str, Any], kind: str, lid: str, lang: str) -> Dict[str, Any]:
    """A draft to translate: the approved source with its language set and
    `translated_from` filled in. Only wording may change."""
    require_language(cfg, lang)
    data, info = source(ws, cfg, kind, lid)
    _phase(ws, f"translating a {kind}", data.get("synthetic"))
    d = copy.deepcopy(_strip(data))
    d["language"] = lang
    tf = {"version": info["version"], "sha256": info["sha256"], "language": default_lang(cfg)}
    if kind == "captions":
        tf["deliverable"] = info["deliverable"]
    d["translated_from"] = tf
    return d


def require_language(cfg: Dict[str, Any], lang: str) -> None:
    if lang == default_lang(cfg):
        raise TranslationError(f"{lang} is the source language")
    if lang not in cfg["languages"]["enabled"]:
        raise TranslationError(f"{lang} is not in languages.enabled in gradvault.toml; add it there first "
                               "(other languages run only when the user asks for them)")


def _phase(ws: Workspace, what: str, synthetic) -> None:
    try:
        require_content_phase(ws, what, synthetic)
    except StateError as e:
        raise TranslationError(str(e)) from None


# ---------------------------------------------------------------- parity

def _key(item: Any, i: int) -> str:
    if isinstance(item, dict):
        for k in ("id", "n"):
            if k in item:
                return str(item[k])
    return str(i)


def parity(en: Any, loc: Any, tkeys, path: str = "", top: bool = True
           ) -> Tuple[List[str], List[Tuple[str, str, str]]]:
    """(errors, pairs): every non-text value must equal the source's; pairs
    are (path, source text, translated text) for the text checks."""
    errs: List[str] = []
    pairs: List[Tuple[str, str, str]] = []
    where = path or "(top)"
    if isinstance(en, dict):
        if not isinstance(loc, dict):
            return [f"{where}: must be an object, as in the source"], []
        ek, lk = set(en), set(loc)
        if top:
            ek -= TOP_FREE
            lk -= TOP_FREE
        for k in sorted(ek - lk):
            errs.append(f"{path + '.' if path else ''}{k}: missing (the source has it)")
        for k in sorted(lk - ek):
            errs.append(f"{path + '.' if path else ''}{k}: not in the source; a translation adds nothing")
        for k in sorted(ek & lk):
            sub = f"{path}.{k}" if path else k
            if k in tkeys:
                e2, p2 = _texts(en[k], loc[k], sub, tkeys)
            else:
                e2, p2 = parity(en[k], loc[k], tkeys, sub, False)
            errs += e2
            pairs += p2
    elif isinstance(en, list):
        if not isinstance(loc, list) or len(loc) != len(en):
            return [f"{where}: must have {len(en)} item(s), as in the source"], []
        for i, (a, b) in enumerate(zip(en, loc)):
            e2, p2 = parity(a, b, tkeys, f"{path}[{_key(a, i)}]", False)
            errs += e2
            pairs += p2
    elif en != loc:
        errs.append(f"{where}: must stay {en!r} (only wording is translated), found {loc!r}")
    return errs, pairs


def _texts(en: Any, loc: Any, path: str, tkeys) -> Tuple[List[str], List[Tuple[str, str, str]]]:
    if isinstance(en, str):
        if not isinstance(loc, str) or not loc.strip():
            return [f"{path}: needs translated text"], []
        return [], [(path, en, loc)]
    if isinstance(en, list):
        if not isinstance(loc, list) or len(loc) != len(en):
            return [f"{path}: must have {len(en)} item(s), as in the source"], []
        errs, pairs = [], []
        for i, (a, b) in enumerate(zip(en, loc)):
            e2, p2 = _texts(a, b, f"{path}[{i}]", tkeys)
            errs += e2
            pairs += p2
        return errs, pairs
    if isinstance(en, dict):
        return parity(en, loc, tkeys, path, False)
    return ([] if en == loc else [f"{path}: must stay {en!r}"]), []


# ---------------------------------------------------------------- text checks

def _ascii_digits(s: str) -> str:
    return "".join(str(unicodedata.decimal(ch)) if ch.isdigit() and unicodedata.decimal(ch, None) is not None
                   else ch for ch in s)


def _canon(x: str) -> str:
    try:
        return format(Decimal(x).normalize(), "f")
    except InvalidOperation:
        return x


# languages that group thousands with a comma and mark decimals with a point
COMMA_GROUPS = {"en", "zh", "ja", "ko", "th", "hi", "he", "ms", "fil", "tl", "sw", "yo", "ha", "ig"}


def number_values(tok: str, lang: Optional[str] = None) -> frozenset:
    """What a written number can mean: 1,5 and 1.5 are both one and a half;
    1,000 is a thousand in English but may be one point zero in French, so
    for a language not known to group with commas it means either."""
    t = re.sub("[" + THOUSANDS + "]", "", _ascii_digits(tok)).replace("\u066b", ".")
    seps = [ch for ch in t if ch in ".,"]
    if not seps:
        return frozenset({_canon(t)})
    if len(set(seps)) == 2:
        k = max(t.rfind("."), t.rfind(","))
        return frozenset({_canon(re.sub(r"[.,]", "", t[:k]) + "." + t[k + 1:])})
    parts = t.split(seps[0])
    if len(parts) > 2:
        return frozenset({_canon("".join(parts))} if all(len(p) == 3 for p in parts[1:]) else {t})
    a, b = parts
    if len(b) == 3:
        if lang and langsupport.base(lang) in COMMA_GROUPS:
            return frozenset({_canon(a + b) if seps[0] == "," else _canon(a + "." + b)})
        return frozenset({_canon(a + b), _canon(a + "." + b)})
    return frozenset({_canon(a + "." + b)})


def _numbers(s: str, lang: Optional[str] = None) -> List[Tuple[str, frozenset]]:
    return [(x, number_values(x, lang)) for x in NUM.findall(s)]


def number_mismatch(en: str, tx: str, src_lang: str = "en") -> Tuple[List[str], List[str]]:
    """(source numbers missing from the translation, translation numbers not
    in the source), matching by value whatever the digits or separators."""
    left = _numbers(tx)
    missing = []
    for tok, vals in _numbers(en, src_lang):
        hit = next((i for i, (_, v) in enumerate(left) if v == vals), None)
        if hit is None:
            hit = next((i for i, (_, v) in enumerate(left) if v & vals), None)
        if hit is None:
            missing.append(tok)
        else:
            left.pop(hit)
    return missing, [tok for tok, _ in left]


# number words from 2 up (1 is also an article in most of these languages)
NUMBER_WORDS = {
    "en": {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
           "eleven": 11, "twelve": 12, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100,
           "thousand": 1000},
    "fr": {"deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
           "onze": 11, "douze": 12, "vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "cent": 100,
           "cents": 100, "mille": 1000},
    "es": {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
           "once": 11, "doce": 12, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "cien": 100,
           "ciento": 100, "mil": 1000},
    "pt": {"dois": 2, "duas": 2, "três": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7, "oito": 8, "nove": 9,
           "dez": 10, "onze": 11, "doze": 12, "vinte": 20, "trinta": 30, "quarenta": 40, "cinquenta": 50,
           "cem": 100, "cento": 100, "mil": 1000},
    "it": {"due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10,
           "undici": 11, "dodici": 12, "venti": 20, "trenta": 30, "quaranta": 40, "cinquanta": 50, "cento": 100,
           "mille": 1000},
    "de": {"zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10,
           "elf": 11, "zwölf": 12, "zwanzig": 20, "dreißig": 30, "vierzig": 40, "fünfzig": 50, "hundert": 100,
           "tausend": 1000},
}


def _number_words(s: str, lang: str) -> Counter:
    table = NUMBER_WORDS.get(langsupport.base(lang), {})
    return Counter(table[w] for w in LETTER_WORDS.findall(_fold(s)) if w in table)


def number_word_warning(en: str, tx: str, lang: str, src_lang: str = "en") -> Optional[str]:
    """A warning when the counts written in words (or as digits in their
    place) differ, e.g. "three" became "deux". Only where both languages
    have a number-word table; a warning, since words have other meanings."""
    if langsupport.base(lang) not in NUMBER_WORDS or langsupport.base(src_lang) not in NUMBER_WORDS:
        return None
    a, b = _number_words(en, src_lang), _number_words(tx, lang)
    if not a and not b:
        return None
    digits = lambda s: Counter(min(v, key=len) for _, v in _numbers(s))   # noqa: E731
    sa = Counter({str(k): n for k, n in a.items()}) + digits(en)
    sb = Counter({str(k): n for k, n in b.items()}) + digits(tx)
    if sa == sb:
        return None
    return (f"the counts differ: the source says {', '.join(sorted(sa.elements())) or 'none'}, the translation "
            f"{', '.join(sorted(sb.elements())) or 'none'} (numbers in words included); check it")


def _fold(s: str) -> str:
    """For matching terms: composed accents, one apostrophe, no case."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", s).translate(APOSTROPHES).casefold())


def _term_re(term: str):
    return re.compile(rf"(?<![\w{MARKS}])" + re.escape(_fold(term)) + rf"(?![\w{MARKS}])")


def _has(text: str, options: List[str]) -> bool:
    t = _fold(text)
    return any(o and _term_re(o).search(t) for o in options)


# English function words; each language drops the ones it also writes
EN_STOP = {"the", "and", "of", "to", "in", "is", "are", "was", "were", "be", "been", "being", "that", "this",
           "these", "those", "with", "for", "on", "at", "by", "from", "as", "it", "its", "you", "your", "we", "our",
           "they", "their", "them", "he", "she", "his", "her", "what", "why", "how", "which", "who", "when",
           "where", "there", "here", "about", "into", "than", "then", "not", "but", "or", "if", "can", "will",
           "would", "should", "could", "have", "has", "had", "do", "does", "did", "just", "also", "only", "very",
           "more", "most", "so", "because", "while", "after", "before", "over", "under", "each", "every", "any",
           "all", "some", "such", "no", "my", "me", "an"}
EN_SHARED = {
    "fr": {"on", "an", "but", "as", "or", "me", "son"}, "es": {"no", "me", "has", "he", "son"},
    "pt": {"no", "as", "do", "me"}, "it": {"in", "no", "me", "do", "all", "so"},
    "de": {"in", "was", "will", "so", "an", "also", "her", "most"},
    "nl": {"in", "is", "was", "of", "over", "we", "me", "had"},
    "sv": {"at", "for", "under", "over", "her", "is", "and", "by"}, "da": {"at", "for", "under", "over", "her", "is"},
    "nb": {"at", "for", "under", "over", "her", "is"}, "no": {"at", "for", "under", "over", "her", "is"},
    "pl": {"to", "we", "by", "no", "on", "do"}, "cs": {"to", "a", "no", "on", "do"}, "sk": {"to", "no", "on", "do"},
    "ro": {"are", "an", "most"}, "tr": {"at", "on", "her", "an"}, "fil": {"at"}, "tl": {"at"}, "ca": {"on"},
}
EN_FIELD_SHARE = 0.3     # a field whose words are this English is flagged
EN_TEXT_SHARE = 0.2      # the whole text this English is an error


def english_words(text: str, lang: str) -> Tuple[int, int]:
    """(words, English function words) in `text`, for a target language."""
    stop = EN_STOP - EN_SHARED.get(langsupport.base(lang), set())
    words = [w for w in LETTER_WORDS.findall(_fold(text))]
    return len(words), sum(1 for w in words if w in stop)


def text_checks(pairs: List[Tuple[str, str, str]], lang: str, gloss: Dict[str, Any], kind: str,
                src_lang: str = "en") -> Tuple[List[str], List[str], Dict[str, Any]]:
    """(errors, warnings, stats) over the translated strings."""
    errors: List[str] = []
    warnings: List[str] = []
    dnt = [unicodedata.normalize("NFC", n) for n in gloss["do_not_translate"] if n]
    terms = [(t, _term_re(t["term"])) for t in gloss["terms"]]
    used: Dict[str, str] = {}
    same: List[str] = []
    eligible = 0
    off_script: List[str] = []
    english: List[str] = []
    en_words = en_hits = 0
    cjk = langsupport.script_of(lang) in ("Han", "Japanese", "Hangul")
    lo, hi = (0.15, 1.6) if cjk else (0.5, 2.2)
    check_english = langsupport.base(lang) != "en"
    for path, en, tx in pairs:
        en, tx = unicodedata.normalize("NFC", en), unicodedata.normalize("NFC", tx)
        missing, extra = number_mismatch(en, tx, src_lang)
        if missing:
            errors.append(f"{path}: number(s) {', '.join(missing)} missing or changed")
        if extra:
            warnings.append(f"{path}: number(s) {', '.join(extra)} not in the source")
        if not missing:
            w = number_word_warning(en, tx, lang, src_lang)
            if w:
                warnings.append(f"{path}: {w}")
        if sorted(PLACE.findall(en)) != sorted(PLACE.findall(tx)):
            errors.append(f"{path}: keep the placeholders {sorted(set(PLACE.findall(en)))} exactly")
        if en.startswith("- ") and not tx.startswith("- "):
            errors.append(f"{path}: keep the leading '- ' (it marks a bullet)")
        for n in dnt:
            if n in en and n not in tx:
                errors.append(f"{path}: keep {n!r} exactly as written (do not translate)")
        fen = _fold(en)
        for t, rx in terms:
            if not rx.search(fen):
                continue
            used[t["id"]] = t["state"]
            if t["approved"]:   # enforced whatever the glossary file now says
                ok = [t["approved"]["text"], *t["approved"].get("variants", [])]
                if not _has(tx, ok):
                    errors.append(f"{path}: {t['term']!r} must be translated as the approved "
                                  f"{t['approved']['text']!r}" + (f" (or {', '.join(map(repr, ok[1:]))})"
                                                                  if len(ok) > 1 else ""))
            elif t["proposed"]:
                ok = [t["proposed"]["text"], *t["proposed"].get("variants", [])]
                if not _has(tx, ok):
                    warnings.append(f"{path}: {t['term']!r} is not translated as the glossary's proposed "
                                    f"{t['proposed']['text']!r}")
        rest = en
        body = tx
        for n in dnt:
            rest = rest.replace(n, " ")
            body = body.replace(n, " ")
        if len(WORDS.findall(rest)) >= 3:
            eligible += 1
            if en.strip() == tx.strip():
                same.append(path)
        if len(en) >= 40 and not lo <= len(tx) / max(1, len(en)) <= hi:
            warnings.append(f"{path}: the translation is {len(tx) / len(en):.1f}x the source's length; check "
                            "nothing was dropped or added")
        share = langsupport.script_share(lang, body)
        if share is not None and share < 0.6:
            off_script.append(path)
        if check_english and en.strip() != tx.strip():
            n_words, n_en = english_words(body, lang)
            en_words += n_words
            en_hits += n_en
            if n_words >= 5 and n_en / n_words >= EN_FIELD_SHARE:
                english.append(path)
        if kind == "captions":
            for line in tx.split("\n"):
                if len(line) > CAPTION_LINE:
                    warnings.append(f"{path}: a caption line of {len(line)} characters (aim for {CAPTION_LINE} "
                                    "or fewer)")
                    break
    if same:
        if eligible >= 5 and len(same) / eligible > 0.2:
            errors.append(f"{len(same)} of {eligible} text fields are still in the source language "
                          f"(e.g. {', '.join(same[:4])})")
        else:
            warnings += [f"{p}: identical to the source; is it meant to stay untranslated?" for p in same[:10]]
    if english:
        whole = en_words >= 30 and en_hits / en_words >= EN_TEXT_SHARE
        if whole or (len(english) >= 3 and len(english) / max(1, eligible) > 0.2):
            errors.append(f"{len(english)} text field(s) read as English, not {lang} (e.g. {', '.join(english[:4])}); "
                          "translate them")
        else:
            warnings += [f"{p}: reads as English; is it translated?" for p in english[:10]]
    if off_script:
        warnings.append(f"{len(off_script)} field(s) are not mostly in {langsupport.script_of(lang)} script "
                        f"(e.g. {', '.join(off_script[:4])})")
    states = Counter(used.values())
    if states.get("proposed"):
        warnings.append(f"{states['proposed']} glossary term(s) used here have no approved {lang} translation yet: "
                        + ", ".join(sorted(k for k, v in used.items() if v == "proposed")))
    edited = sorted(k for k, v in used.items() if v in ("changed-since-approval", "deleted-since-approval"))
    if edited:
        warnings.append(f"glossary term(s) {', '.join(edited)} were edited in the file since a fluent reviewer "
                        f"approved them; the approved {lang} wording is still required until the change is approved")
    if states.get("missing"):
        warnings.append(f"glossary term(s) with no {lang} translation at all: "
                        + ", ".join(sorted(k for k, v in used.items() if v == "missing")))
    return errors, warnings, {"fields": len(pairs), "glossary_terms_used": dict(sorted(used.items()))}


# ---------------------------------------------------------------- whole check

def check(ws: Workspace, cfg: Dict[str, Any], d: Dict[str, Any]) -> Tuple[List[str], List[str], Dict[str, Any]]:
    """(errors, warnings, info). Errors block saving and approval."""
    kind = detect_kind(d)
    lang = d.get("language", "")
    tf = d.get("translated_from")
    if not isinstance(tf, dict) or not isinstance(tf.get("version"), int) or not tf.get("sha256"):
        return ["translated_from {version, sha256} is required (start from `gv.py translate new`)"], [], {"kind": kind}
    try:
        require_language(cfg, lang)
    except TranslationError as e:
        return [str(e)], [], {"kind": kind}
    lid = lesson_of(d)
    try:
        en, info = source(ws, cfg, kind, lid, None if kind == "captions" else tf["version"])
    except TranslationError as e:
        return [str(e)], [], {"kind": kind}
    errors: List[str] = []
    warnings: List[str] = []
    if kind != "captions":
        if info["status"] != "approved":
            errors.append(f"the source {kind} v{tf['version']} is {info['status']}; translate the approved version")
    elif tf.get("deliverable") != info.get("deliverable") or tf["version"] != info["version"]:
        errors.append("translated_from does not name the current source video")
    if tf["sha256"] != info["sha256"]:
        errors.append(f"translated_from.sha256 does not match the source {kind} v{info['version']} (it changed); "
                      "start again from `gv.py translate new`")
    perrs, pairs = parity(_strip(en), _strip(d), TRANSLATABLE[kind])
    errors += perrs
    gloss = gl.effective(ws, cfg, lang)
    terrs, twarn, stats = text_checks(pairs, lang, gloss, kind, default_lang(cfg))
    errors += terrs
    warnings += twarn
    if kind == "lesson" and not perrs:
        lerr, _, _ = ls.check(ws, {k: v for k, v in d.items() if k not in SET_BY_TOOL}, localized=True)
        errors += [f"lesson check: {e}" for e in lerr]
    elif kind in ("assessment", "storyboard"):
        sch = schemas.problems(kind, _strip(d))
        errors += [f"schema: {e}" for e in sch]
        if not approved_record(ws.load(), "lesson", lid, lang, d.get("lesson_version")):
            warnings.append(f"the {lang} translation of {lid} v{d.get('lesson_version')} is not approved yet; "
                            f"building this {kind} in {lang} needs it")
    elif kind == "captions":
        cues = cue_problems(d.get("cues") or [])
        sch = [e for e in schemas.problems("captions", _strip(d)) if not (cues and "should not be valid" in e)]
        errors += [f"schema: {e}" for e in sch] + cues
    if kind == "storyboard" and not perrs:
        errors += _narration_checks(d, cfg)
        v = langsupport.voice(lang, cfg["video"]["voice_engine"])
        if not v["supported"]:
            warnings.append(f"HeyGen listed no {cfg['video']['voice_engine']} voice for {lang} on {v['checked']}: "
                            "this storyboard can be reviewed and composed with a stand-in, but not rendered in "
                            "your voice")
        elif v["unverified"]:
            warnings.append(f"video.voice_engine is {v['engine']}: HeyGen lists it for {lang}, but it is not verified "
                            "to sound like your voice; rendering with it is the user's choice, after a sample")
    if kind == "captions" and not perrs:
        from . import timing

        for c in d["cues"]:
            secs = max(0.01, timing._t(timing.TIME.search(c["end"])) - timing._t(timing.TIME.search(c["start"])))
            cps = len(c["text"]) / secs
            if cps > CAPTION_CPS:
                warnings.append(f"cue {c['n']}: {cps:.0f} characters per second is hard to read "
                                f"(aim for {CAPTION_CPS:.0f} or fewer); shorten it")
    script = langsupport.script_of(lang)
    if script != "Latin" or langsupport.base(lang) in langsupport.RTL:
        has = langsupport.fonts(lang)
        if has is False:
            warnings.append(f"no font on this machine covers {lang} ({script}); PDFs and slides will show boxes")
        if langsupport.base(lang) in langsupport.RTL:
            warnings.append(f"{lang} is written right to left: check page and slide layout by eye in the previews")
    return errors, warnings, {"kind": kind, "lesson": lid, "language": lang, "version": tf["version"],
                              "source_sha256": info["sha256"], **stats, "pairs": pairs}


def cue_problems(cues: List[Dict[str, Any]]) -> List[str]:
    """A cue's text may not hold a blank line or an arrow: in the SRT file
    either would end the cue early or start a false one."""
    out = []
    for c in cues:
        t = str(c.get("text", ""))
        if "-->" in t:
            out.append(f"cue {c.get('n')}: '-->' in the text would read as a cue timing; write it another way")
        if any(not line.strip() for line in t.split("\n")):
            out.append(f"cue {c.get('n')}: a blank line inside a cue would end it early; keep one or two lines of text")
    return out


def _narration_checks(d: Dict[str, Any], cfg: Dict[str, Any]) -> List[str]:
    from . import storyboard as sbm

    out = []
    written, spoken = cfg["brand"].get("name_written", ""), cfg["brand"].get("name_spoken", "")
    for sc in d["scenes"]:
        if not sbm.narrated(sc):
            continue
        t = sc["narration"].strip()
        if not sbm.STARTS.search(t):
            out.append(f"{sc['id']}: narration must start a new sentence (scene cuts fall on sentence starts)")
        if not sbm.ENDS.search(t):
            out.append(f"{sc['id']}: narration must end a sentence")
        if written and written != spoken and written in t:
            out.append(f"{sc['id']}: narration writes {written!r}; say it as it is spoken ({spoken!r})")
    long = sbm.length_problem(d, cfg["video"], "the translated narration")
    return out + ([long] if long else [])


# ---------------------------------------------------------------- versions

def save(ws: Workspace, cfg: Dict[str, Any], d: Dict[str, Any], note: str = "", drafted_by: str = "claude"
         ) -> Dict[str, Any]:
    d = copy.deepcopy(d)
    kind = detect_kind(d)
    _phase(ws, f"saving a {kind} translation", d.get("synthetic"))
    errors, warnings, info = check(ws, cfg, d)
    if errors:
        raise TranslationError("the translation has errors:\n  - " + "\n  - ".join(errors))
    lid, lang, version = info["lesson"], info["language"], info["version"]
    body = _strip(d)
    sha = content_sha(body)
    folder = tdir(ws, kind, lid, version, lang)
    cur = latest(records(ws.load(), kind, lid, lang), version=version)
    if cur and cur["sha256"] == sha:
        return {"changed": False, "version": version, "revision": cur["revision"], "warnings": warnings,
                "status": cur["status"]}
    # the revision number is chosen, and its file written, under the manifest
    # lock, so two saves cannot take the same number and a crash before the
    # record is written leaves a file the next save adopts (same text) or
    # steps over (different text)
    with ws.transaction() as mm:
        recs = records(mm, kind, lid, lang)
        cur = latest(recs, version=version)
        if cur and cur["sha256"] == sha:
            return {"changed": False, "version": version, "revision": cur["revision"], "warnings": warnings,
                    "status": cur["status"]}
        rev, adopted, skipped = _free_revision(folder, cur["revision"] if cur else 0, sha)
        path = folder / f"r{rev}.json"
        if skipped:
            warnings = warnings + [f"{', '.join(skipped)} in {ws.layout.rel(folder)} was left by a save that did "
                                   f"not finish and holds other text; it is kept, unrecorded, and this is r{rev}"]
        if not adopted:
            jsonio.write_json(path, {**body, "version": version, "revision": rev, "status": "draft"})
        sheet = path.with_name(f"r{rev}.review.md")
        jsonio.write_text(sheet, review_sheet(kind, lid, lang, version, rev, info["pairs"], warnings, info))
        node = mm.setdefault("translations", {}).setdefault(kind, {}).setdefault(lid, {}).setdefault(
            lang, {"versions": {}})
        node["versions"][f"{version}.{rev}"] = {
            "kind": kind, "lesson_id": lid, "language": lang, "version": version, "revision": rev, "sha256": sha,
            "status": "draft", "path": ws.layout.rel(path), "review_sheet": ws.layout.rel(sheet),
            "created": jsonio.now(), "note": note, "drafted_by": drafted_by or "claude",
            "translated_from": d["translated_from"], "glossary_sha256": gl.approved_sha(mm, lang),
            "glossary_terms_used": info["glossary_terms_used"], "warnings": warnings, "approval": None}
    ws.event("translation-save", kind=kind, lesson=lid, language=lang, version=version, revision=rev,
             **({"adopted": True} if adopted else {}))
    return {"changed": True, "version": version, "revision": rev, "warnings": warnings, "status": "draft",
            "path": ws.layout.rel(path), "review_sheet": ws.layout.rel(sheet)}


def _free_revision(folder: Path, last: int, sha: str) -> Tuple[int, bool, List[str]]:
    """(revision, adopted, skipped): the next revision after `last`. A file
    already there with the same text is adopted; one with other text is
    stepped over and kept."""
    rev, skipped = last + 1, []
    while True:
        p = folder / f"r{rev}.json"
        if not p.exists():
            return rev, False, skipped
        try:
            data = jsonio.read_json(p)
        except ValueError:
            data = None
        if isinstance(data, dict) and content_sha(data) == sha:
            return rev, True, skipped
        skipped.append(p.name)
        rev += 1


def load(ws: Workspace, kind: str, lid: str, lang: str, version: Optional[int] = None,
         revision: Optional[int] = None, approved_only: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    m = ws.load()
    recs = records(m, kind, lid, lang)
    if revision is not None and version is not None:
        rec = recs.get(f"{version}.{revision}")
    else:
        rec = latest(recs, "approved" if approved_only else None, version)
    if rec is None:
        what = "approved " if approved_only else ""
        raise TranslationError(f"no {what}{lang} translation of the {lid} {kind}"
                               + (f" v{version}" if version else "") + " yet (see workflows/translation.md)")
    data = jsonio.read_json(ws.layout.abs(rec["path"]))
    if data is None or content_sha(data) != rec["sha256"]:
        raise TranslationError(f"{rec['path']} is missing or was edited after it was saved; save a new revision")
    return data, rec


def decide(ws: Workspace, cfg: Dict[str, Any], kind: str, lid: str, lang: str, decision: str, note: str,
           reviewer: Optional[str], session: Optional[str], version: Optional[int] = None,
           revision: Optional[int] = None) -> Dict[str, Any]:
    if kind not in KINDS:
        raise TranslationError(f"kind must be one of {', '.join(KINDS)}")
    if not note or not note.strip():
        raise TranslationError("a decision needs --note with the user's own words")
    if decision == "approve":
        why = gl.reviewer_problem(reviewer, lang, cfg)
        if why:
            raise TranslationError(why)
    m = ws.load()
    recs = records(m, kind, lid, lang)
    if revision is None:
        rec = latest(recs, version=version)
    else:
        rec = next((r for r in recs.values() if r["revision"] == revision
                    and (version is None or r["version"] == version)), None)
    if rec is None:
        raise TranslationError(f"no {lang} translation of the {lid} {kind} to decide on")
    data, rec = load(ws, kind, lid, lang, rec["version"], rec["revision"])
    _phase(ws, f"deciding on a {kind} translation", data.get("synthetic"))
    if rec["status"] != "draft":
        raise TranslationError(f"{lang} r{rec['revision']} of the {lid} {kind} is {rec['status']}; only drafts "
                               "can be decided")
    if decision == "approve":
        errors, _, _ = check(ws, cfg, data)
        if errors:
            raise TranslationError("cannot approve, it no longer checks out:\n  - " + "\n  - ".join(errors))
        reasons = staleness(ws, kind, lid, lang, rec, cfg)
        if reasons:
            raise TranslationError("cannot approve an outdated translation:\n  - " + "\n  - ".join(reasons))
    key = f"{rec['version']}.{rec['revision']}"
    with ws.transaction() as mm:
        node = mm["translations"][kind][lid][lang]["versions"]
        v = node[key]
        stamp = {"note": note.strip(), "at": jsonio.now(), "session": session}
        if decision == "approve":
            for other in node.values():
                if other["status"] == "approved":
                    other["status"] = "superseded"
            v["status"] = "approved"
            v["approval"] = {**stamp, "reviewer": gl.clean_name(reviewer)}
            v["glossary_sha256"] = gl.approved_sha(mm, lang)
        else:
            v["status"] = "changes-requested"
            v["decision"] = {**stamp, "reviewer": gl.clean_name(reviewer) or None}
    ws.event("translation-" + decision, kind=kind, lesson=lid, language=lang, version=rec["version"],
             revision=rec["revision"])
    return v


def staleness(ws: Workspace, kind: str, lid: str, lang: str, rec: Dict[str, Any],
              cfg: Optional[Dict[str, Any]] = None, m: Optional[Dict[str, Any]] = None) -> List[str]:
    """Why a translation revision no longer matches its source."""
    m = m or ws.load()
    out: List[str] = []
    N = rec["version"]
    if kind == "lesson":
        from .deliverables import approved_version

        cur = approved_version(m, lid)
        if cur is None:
            out.append(f"{lid} has no approved source version now")
        elif cur["version"] != N:
            out.append(f"{lid} v{cur['version']} has been approved since (this translates v{N})")
        out += [f"source: {r}" for r in ls.staleness(ws, lid, N)]
    elif kind in ("assessment", "storyboard"):
        st = _store(kind)
        cur = st.approved_version(m, lid)
        if cur is None:
            out.append(f"the {lid} {kind} has no approved source version now")
        elif cur != N:
            out.append(f"{kind} v{cur} has been approved since (this translates v{N})")
        else:
            out += [f"source: {r}" for r in st.staleness(ws, lid, N)]
    else:
        did = rec["translated_from"].get("deliverable")
        d = m["deliverables"].get(did or "")
        if not d or not d.get("sidecar"):
            out.append(f"the source video {did} is gone")
        elif d["sidecar"]["sha256"] != rec["translated_from"]["sha256"]:
            out.append(f"the source video {did} was rebuilt since; its captions changed")
    if gl.approved_sha(m, lang) != rec.get("glossary_sha256"):
        cfg = _cfg(ws, cfg)
        data = jsonio.read_json(ws.layout.abs(rec["path"])) or {}
        try:
            en, _ = source(ws, cfg, kind, lid, None if kind == "captions" else N)
            _, pairs = parity(_strip(en), _strip(data), TRANSLATABLE[kind])
            gl_rows = gl.effective(ws, cfg, lang, m)
            gl_rows["do_not_translate"] = []
            errs, _, _ = text_checks(pairs, lang, gl_rows, kind)
            out += [f"glossary: {e}" for e in errs if "approved" in e]
        except TranslationError:
            pass
    return out


def deliverable_reasons(ws: Workspace, entry: Dict[str, Any], m: Dict[str, Any]) -> List[str]:
    """For deliverables.state: is the translation a file was built from
    still the latest approved and current?"""
    kind, lid, lang = entry["kind"], entry["lesson_id"], entry["language"]
    cur = approved_record(m, kind, lid, lang)
    if cur is None:
        return [f"the {lang} {kind} translation of {lid} has no approved revision now"]
    out = []
    if (cur["version"], cur["revision"]) != (entry["version"], entry["revision"]):
        out.append(f"{lang} {kind} translation v{cur['version']} r{cur['revision']} has been approved since "
                   f"(built from v{entry['version']} r{entry['revision']})")
    out += [f"{lang} {kind}: {r}" for r in staleness(ws, kind, lid, lang, cur, m=m)]
    return out


def ready(ws: Workspace, cfg: Optional[Dict[str, Any]], kind: str, lid: str, lang: str, version: int
          ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The approved translation of source version `version`, checked again
    now, for building deliverables."""
    m = ws.load()
    rec = approved_record(m, kind, lid, lang, version)
    if rec is None:
        pending = latest(records(m, kind, lid, lang), version=version)
        hint = (f"; {lang} r{pending['revision']} is {pending['status']} and needs a fluent reviewer's approval"
                if pending else f"; draft one with `gv.py translate new {kind} {lid} --lang {lang}`")
        raise TranslationError(f"{lid} has no approved {lang} {kind} translation of v{version} yet" + hint)
    reasons = staleness(ws, kind, lid, lang, rec, cfg, m)
    if reasons:
        raise TranslationError(f"the {lang} translation of the {lid} {kind} is outdated:\n  - " +
                               "\n  - ".join(reasons))
    data, rec = load(ws, kind, lid, lang, rec["version"], rec["revision"])
    return {**data, "status": rec["status"]}, rec


def title_in(ws: Workspace, lid: str, lang: Optional[str]) -> Optional[str]:
    """The title of the approved `lang` translation of a lesson, if any."""
    if not lang:
        return None
    rec = approved_record(ws.load(), "lesson", lid, lang)
    if not rec:
        return None
    data = jsonio.read_json(ws.layout.abs(rec["path"])) or {}
    return data.get("title")


def entry(rec: Dict[str, Any]) -> Dict[str, Any]:
    return {k: rec[k] for k in ("kind", "lesson_id", "language", "version", "revision")}


def rows(ws: Workspace, cfg: Dict[str, Any], lid: Optional[str] = None, lang: Optional[str] = None
         ) -> List[Dict[str, Any]]:
    m = ws.load()
    out = []
    for kind, by_lesson in sorted((m.get("translations") or {}).items()):
        if kind == "labels":
            continue
        for l, by_lang in sorted(by_lesson.items()):
            if lid and l != lid:
                continue
            for lg, node in sorted(by_lang.items()):
                if lang and lg != lang:
                    continue
                cur = latest(node["versions"])
                ok = latest(node["versions"], "approved")
                reasons = staleness(ws, kind, l, lg, ok, cfg, m) if ok else []
                out.append({"kind": kind, "lesson": l, "language": lg, "current": f"v{cur['version']} r{cur['revision']}",
                            "status": cur["status"] if cur["status"] != "draft" else "draft (needs fluent review)",
                            "approved": f"v{ok['version']} r{ok['revision']}" if ok else None,
                            "reviewer": (ok.get("approval") or {}).get("reviewer") if ok else None,
                            "outdated": reasons})
    for lg, rec in sorted(((m.get("translations") or {}).get("labels") or {}).items()):
        if lang and lg != lang:
            continue
        probs = labels_state(ws, lg, m)
        out.append({"kind": "labels", "lesson": "-", "language": lg, "current": "-", "status": "approved",
                    "approved": "yes", "reviewer": rec["approval"]["reviewer"], "outdated": probs})
    return out


# ---------------------------------------------------------------- review sheet

def _cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", "<br>")


def review_sheet(kind: str, lid: str, lang: str, version: int, rev: int, pairs, warnings: List[str],
                 info: Dict[str, Any]) -> str:
    out = [f"# Fluent review: {lid} {kind}, {lang} revision {rev}", "",
           f"Translated from the approved source v{version}. Only the wording below may differ from the source; "
           "ids, sources, quotes, answers and timings were checked to be identical.", "",
           "**Drafted by machine: needs a fluent reviewer.** Check meaning, tone, terminology and cultural fit. "
           "Approve with `gv.py translate approve "
           f"{kind} {lid} --lang {lang} --reviewer \"<your name>\" --note \"<the user's words>\"`.", ""]
    used = info.get("glossary_terms_used") or {}
    if used:
        out += ["Glossary terms used: " + ", ".join(f"{k} ({v})" for k, v in used.items()), ""]
    if warnings:
        out += ["## Automated warnings", ""] + [f"- {w}" for w in warnings] + [""]
    out += ["## Text", "", f"| Field | Source | {lang} |", "|---|---|---|"]
    out += [f"| `{p}` | {_cell(a)} | {_cell(b)} |" for p, a, b in pairs]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- labels

def labels_path(ws: Workspace, lang: str) -> Path:
    return ws.layout.glossary / f"labels.{lang}.json"


def _en_labels() -> Dict[str, str]:
    from .docbuild import labels

    return {k: v for k, v in labels("en").items() if not k.startswith("_")}


def labels_new(ws: Workspace, cfg: Dict[str, Any], lang: str) -> Path:
    require_language(cfg, lang)
    p = labels_path(ws, lang)
    if p.exists():
        raise TranslationError(f"{ws.layout.rel(p)} exists; edit it, then `gv.py translate check {ws.layout.rel(p)}`")
    jsonio.write_json(p, {"_language": lang, "_note": "Translate every value; keep {placeholders}. A fluent "
                          "reviewer approves it with `gv.py translate approve labels --lang " + lang + "`.",
                          **_en_labels()})
    return p


def labels_check(ws: Workspace, cfg: Dict[str, Any], lang: str) -> Tuple[List[str], List[str]]:
    p = labels_path(ws, lang)
    data = jsonio.read_json(p)
    if not isinstance(data, dict):
        return [f"{ws.layout.rel(p)} is missing or not a JSON object (`gv.py translate new labels --lang {lang}`)"], []
    en = _en_labels()
    errors = [f"{k}: missing (every English label needs a {lang} one)" for k in en if not str(data.get(k, "")).strip()]
    warnings = [f"{k}: not an English label; ignored" for k in data if not k.startswith("_") and k not in en]
    pairs = [(k, en[k], str(data[k])) for k in en if str(data.get(k, "")).strip()]
    gloss = gl.effective(ws, cfg, lang)
    e2, w2, _ = text_checks(pairs, lang, gloss, "labels", default_lang(cfg))
    return errors + e2, warnings + w2


def labels_approve(ws: Workspace, cfg: Dict[str, Any], lang: str, reviewer: str, note: str,
                   session: Optional[str]) -> Dict[str, Any]:
    require_language(cfg, lang)
    why = gl.reviewer_problem(reviewer, lang, cfg)
    if why:
        raise TranslationError(why)
    if not note or not note.strip():
        raise TranslationError("an approval needs --note with the user's own words")
    errors, _ = labels_check(ws, cfg, lang)
    if errors:
        raise TranslationError("the labels have errors:\n  - " + "\n  - ".join(errors))
    p = labels_path(ws, lang)
    rec = {"path": ws.layout.rel(p), "sha256": jsonio.sha256_file(p),
           "approval": {"reviewer": gl.clean_name(reviewer), "note": note.strip(), "at": jsonio.now(),
                        "session": session}}
    with ws.transaction() as m:
        m.setdefault("translations", {}).setdefault("labels", {})[lang] = rec
    ws.event("labels-approve", language=lang, reviewer=gl.clean_name(reviewer))
    return rec


def labels_state(ws: Workspace, lang: str, m: Optional[Dict[str, Any]] = None) -> List[str]:
    m = m or ws.load()
    rec = ((m.get("translations") or {}).get("labels") or {}).get(lang)
    p = labels_path(ws, lang)
    if rec is None:
        return [f"the {lang} labels ({ws.layout.rel(p)}) are not approved by a fluent reviewer yet"]
    if not p.is_file() or jsonio.sha256_file(p) != rec["sha256"]:
        return [f"{ws.layout.rel(p)} changed since it was approved; have the reviewer approve it again"]
    data = jsonio.read_json(p) or {}
    missing = [k for k in _en_labels() if not str(data.get(k, "")).strip()]
    if missing:
        return [f"{ws.layout.rel(p)} lacks label(s) added since: {', '.join(missing)}"]
    return []


def labels_for(ws: Workspace, lang: str) -> Dict[str, str]:
    """Interface labels for building in `lang`: shipped English, or the
    workspace file a fluent reviewer approved."""
    from .docbuild import labels

    if langsupport.base(lang) == "en":
        return labels(lang)
    probs = labels_state(ws, lang)
    if probs:
        raise TranslationError("; ".join(probs) + f" (`gv.py translate new labels --lang {lang}`, then approve)")
    return labels(lang, ws.layout.glossary)
