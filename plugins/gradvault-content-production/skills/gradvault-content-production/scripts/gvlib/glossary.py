"""The shared terminology glossary: one file, glossary/terminology.json,
that every translation is checked against.

- `do_not_translate`: brand and programme names kept exactly as written.
- `terms`: curriculum terms; each may carry a proposed translation per
  language. A proposal is only a proposal: a translation is *approved* once
  `approve` has copied that exact wording, with a named fluent reviewer and
  the user's words, into the manifest. Editing the file afterwards makes
  the term "changed since approval" until it is approved again; the
  approved wording stays enforced meanwhile, and an approved term cannot be
  renamed or removed from the file.

Checks that use the glossary live in translation.py.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from . import jsonio, schemas
from .manifest import StateError, Workspace

# whole words that mark an assistant, a machine or a placeholder, never a person
NOT_A_PERSON = {
    "ai", "assistant", "gpt", "chatgpt", "openai", "anthropic", "gemini", "bard", "deepl", "copilot", "llm",
    "llama", "mistral", "bot", "chatbot", "mt", "machine", "auto", "automatic", "autotranslated", "model",
    "system", "translate", "translated", "translation", "tbd", "tba", "todo", "reviewer", "user", "name",
    "yourname", "firstname", "lastname", "surname", "fullname", "test", "tester", "unknown", "null",
    "nobody", "anonymous", "anon", "example", "sample", "placeholder", "dummy", "fake", "lorem", "ipsum"}
# refused as the whole name only (they are also parts of real names, e.g. the surname Na)
NOT_A_NAME = {"na", "n a", "none", "me", "self", "myself", "you", "us", "we"}
# words that, beside "claude", still name the model rather than a person
MODEL_WORDS = {"claude", "opus", "sonnet", "haiku", "fable", "instant", "code", "the", "by"}
GPT = re.compile(r"^(chat)?gpt\w*$|^(claude|gemini|llama|mistral)\d\w*$")


class GlossaryError(ValueError):
    pass


def path(ws: Workspace):
    return ws.layout.glossary / "terminology.json"


def empty(cfg: Dict[str, Any]) -> Dict[str, Any]:
    names = [n for n in (cfg["brand"].get("name_written"), cfg["brand"].get("name_spoken")) if n]
    return {"schema_version": 1, "source_language": cfg["languages"]["default"],
            "do_not_translate": sorted(set(names)), "terms": []}


def load(ws: Workspace, cfg: Dict[str, Any]) -> Dict[str, Any]:
    data = jsonio.read_json(path(ws))
    return data if data is not None else empty(cfg)


def clean_name(name: Optional[str]) -> str:
    """A name as recorded: NFKC, without invisible format characters, single spaces."""
    n = unicodedata.normalize("NFKC", name or "")
    n = "".join(ch for ch in n if unicodedata.category(ch) not in ("Cf", "Cc") or ch in " \t")
    return " ".join(n.split())


def _scripts(n: str) -> set:
    out = set()
    for ch in n:
        if not ch.isalpha() or unicodedata.category(ch) in ("Lm", "Mn", "Mc"):
            continue
        word = unicodedata.name(ch, "UNKNOWN").split()[0]
        out.add("CJK" if word in ("CJK", "HIRAGANA", "KATAKANA", "HANGUL") else word)
    return out


def _tokens(n: str) -> List[str]:
    return [t for t in re.split(r"[^\w]+|_", n.casefold()) if t]


def name_problem(name: Optional[str]) -> Optional[str]:
    """Why `name` cannot be a fluent reviewer's name (None when it can)."""
    n = clean_name(name)
    letters = [ch for ch in n if ch.isalpha()]
    if len(letters) < 2 or "${" in n or re.search(r"[<>{}\[\]]", n):
        return "a translation needs --reviewer with the name of the fluent person who reviewed it"
    refuse = (f"{n!r} is not a fluent human reviewer; only a named person who reads the language fluently can "
              "approve a translation")
    if len(_scripts(n)) > 1:
        return refuse + " (the name mixes writing systems)"
    toks = _tokens(n)
    if " ".join(toks) in NOT_A_NAME or any(t in NOT_A_PERSON or GPT.match(t) for t in toks):
        return refuse
    if "claude" in toks and all(t in MODEL_WORDS or t.isdigit() or re.fullmatch(r"v?\d+(\.\d+)*", t)
                                for t in toks):
        return refuse
    if "doe" in toks and ({"john", "jane"} & set(toks)):
        return refuse
    if all(len(t) == 1 or len(set(t)) == 1 for t in toks):
        return refuse
    return None


def register(cfg: Optional[Dict[str, Any]], lang: Optional[str]) -> Optional[List[str]]:
    """The fluent reviewers the user listed for `lang` (languages.reviewers in
    gradvault.toml), or None when the language has no register."""
    if not cfg or not lang:
        return None
    regs = (cfg.get("languages") or {}).get("reviewers") or {}
    names = regs.get(lang)
    if names is None:
        names = regs.get(lang.split("-")[0].lower())
    return list(names) if names is not None else None


def reviewer_problem(name: Optional[str], lang: Optional[str] = None,
                     cfg: Optional[Dict[str, Any]] = None) -> Optional[str]:
    """A fluent reviewer is a named person, never the assistant itself; when
    the language has a register, one of the people on it."""
    why = name_problem(name)
    if why:
        return why
    names = register(cfg, lang)
    if names is not None and clean_name(name).casefold() not in {clean_name(x).casefold() for x in names}:
        return (f"{clean_name(name)!r} is not on the {lang} reviewer register (languages.reviewers in "
                f"gradvault.toml lists: {', '.join(names) or 'nobody'}). Only the user adds a reviewer there")
    return None


# ---------------------------------------------------------------- checks

def problems(data: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    errors = schemas.problems("glossary", data)
    if errors:
        return errors, []
    warnings: List[str] = []
    ids = [t["id"] for t in data["terms"]]
    for i in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"duplicate term id {i}")
    seen: Dict[str, str] = {}
    for t in data["terms"]:
        k = t["term"].strip().casefold()
        if k in seen:
            errors.append(f"{t['id']}: {t['term']!r} is already {seen[k]}")
        seen[k] = t["id"]
        for lang, tr in t["translations"].items():
            if lang == data["source_language"]:
                errors.append(f"{t['id']}: a translation into the source language {lang} makes no sense")
            for v in tr.get("variants", []):
                if v.casefold() == tr["text"].casefold():
                    warnings.append(f"{t['id']} {lang}: variant {v!r} repeats the translation")
    dnt = data["do_not_translate"]
    for n in (cfg["brand"].get("name_written"), cfg["brand"].get("name_spoken")):
        if n and n not in dnt:
            warnings.append(f"the brand name {n!r} is not in do_not_translate")
    for t in data["terms"]:
        if t["term"] in dnt:
            errors.append(f"{t['id']}: {t['term']!r} is also marked do-not-translate")
    return errors, warnings


def approval_problems(data: Dict[str, Any], m: Dict[str, Any]) -> List[str]:
    """Approved terms stay: a term with an approved translation in the
    manifest must still be in the file, under its id and with the same
    English term. (Its translation may be edited; that only makes it
    "changed since approval", and the approved wording is enforced until a
    fluent reviewer approves the new one.)"""
    by_id = {t.get("id"): t for t in data.get("terms", []) if isinstance(t, dict)}
    out: List[str] = []
    for lang, recs in sorted(((m.get("glossary") or {}).get("approved") or {}).items()):
        for tid, rec in sorted(recs.items()):
            t = by_id.get(tid)
            if t is None:
                out.append(f"{tid} {rec['term']!r} has an approved {lang} translation ({rec['text']!r}) but is gone "
                           "from the file; put it back (approved terms are still enforced)")
            elif str(t.get("term", "")).strip().casefold() != rec["term"].strip().casefold():
                out.append(f"{tid}: approved for {lang} as the term {rec['term']!r}, but the file now says "
                           f"{t.get('term')!r}; restore it and add the new term under a new id")
    return out


def validate_file(ws: Workspace, cfg: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    m = ws.load()
    if not path(ws).exists():
        gone = approval_problems({"terms": []}, m)
        if gone:
            return [f"{ws.layout.rel(path(ws))} is missing, but the manifest holds approved terms:"] + gone, []
        return [], ["no glossary yet: `gv.py glossary sync` starts one from the lessons"]
    data = jsonio.read_json(path(ws))
    errors, warnings = problems(data, cfg)
    if not errors:
        errors = approval_problems(data, m)
    return errors, warnings


def _require_valid(ws: Workspace, cfg: Dict[str, Any], data: Dict[str, Any]) -> None:
    errors, _ = problems(data, cfg)
    if not errors:
        errors = approval_problems(data, ws.load())
    if errors:
        raise GlossaryError("fix glossary/terminology.json first:\n  - " + "\n  - ".join(errors))


# ---------------------------------------------------------------- sync

def sync(ws: Workspace, cfg: Dict[str, Any], dry_run: bool = False) -> Dict[str, Any]:
    """Add every lesson's glossary terms and key-concept terms that the file
    lacks, and the brand names to do_not_translate. Never removes or edits
    an existing entry."""
    from . import lesson as ls

    data = load(ws, cfg)
    _require_valid(ws, cfg, data)
    m = ws.load()
    by_term = {t["term"].strip().casefold(): t for t in data["terms"]}
    added, linked = [], []
    n = max([int(t["id"][1:]) for t in data["terms"]] or [0])
    for lid, rec in sorted(m["lessons"].items()):
        try:
            lesson, _ = ls.load_version(ws, lid)
        except ls.LessonError:
            continue
        terms = list(lesson.get("glossary_terms", [])) + [k["term"] for k in lesson.get("key_concepts", [])]
        for term in terms:
            key = term.strip().casefold()
            if not key or term in data["do_not_translate"]:
                continue
            t = by_term.get(key)
            if t is None:
                n += 1
                t = {"id": f"T{n:03d}", "term": term.strip(), "lessons": [], "translations": {}}
                data["terms"].append(t)
                by_term[key] = t
                added.append(t["id"])
            if lid not in t.setdefault("lessons", []):
                t["lessons"].append(lid)
                t["lessons"].sort()
                linked.append(f"{t['id']}:{lid}")
    for nm in (cfg["brand"].get("name_written"), cfg["brand"].get("name_spoken")):
        if nm and nm not in data["do_not_translate"]:
            data["do_not_translate"].append(nm)
    if not dry_run:
        jsonio.write_json(path(ws), data)
        ws.event("glossary-sync", added=added)
    return {"added": added, "linked": linked, "terms": len(data["terms"]), "path": ws.layout.rel(path(ws))}


# ---------------------------------------------------------------- approval

def approved(m: Dict[str, Any], lang: str) -> Dict[str, Dict[str, Any]]:
    return ((m.get("glossary") or {}).get("approved") or {}).get(lang, {})


def approved_sha(m: Dict[str, Any], lang: str) -> str:
    return jsonio.sha256_json({k: [v["text"], v.get("variants", [])] for k, v in approved(m, lang).items()})


def approve(ws: Workspace, cfg: Dict[str, Any], lang: str, term_ids: Optional[List[str]], reviewer: str,
            note: str, session: Optional[str]) -> List[str]:
    """Record a named fluent reviewer's approval of the file's current
    translations into `lang` (all of them, or the listed term ids)."""
    why = reviewer_problem(reviewer, lang, cfg)
    if why:
        raise GlossaryError(why)
    if not note or not note.strip():
        raise GlossaryError("an approval needs --note with the user's own words")
    if lang == cfg["languages"]["default"]:
        raise GlossaryError(f"{lang} is the source language; only translations are approved")
    data = load(ws, cfg)
    _require_valid(ws, cfg, data)
    pick = [t for t in data["terms"] if lang in t["translations"] and (term_ids is None or t["id"] in term_ids)]
    if term_ids:
        missing = sorted(set(term_ids) - {t["id"] for t in pick})
        if missing:
            raise GlossaryError(f"no {lang} translation in the glossary for: {', '.join(missing)}")
    if not pick:
        raise GlossaryError(f"the glossary has no {lang} translations to approve")
    at = jsonio.now()
    with ws.transaction() as m:
        store = m.setdefault("glossary", {}).setdefault("approved", {}).setdefault(lang, {})
        for t in pick:
            tr = t["translations"][lang]
            store[t["id"]] = {"term": t["term"], "text": tr["text"], "variants": list(tr.get("variants", [])),
                              "reviewer": clean_name(reviewer), "note": note.strip(), "at": at, "session": session}
    ws.event("glossary-approve", language=lang, terms=[t["id"] for t in pick], reviewer=clean_name(reviewer))
    return [t["id"] for t in pick]


def effective(ws: Workspace, cfg: Dict[str, Any], lang: str, m: Optional[Dict[str, Any]] = None
              ) -> Dict[str, Any]:
    """What the checks use: do-not-translate names, and per term its approved
    and proposed translation into `lang` (state: approved, proposed,
    changed-since-approval, deleted-since-approval or missing). Every
    approved record in the manifest is here, whatever the file now says, and
    its approved wording is what the checks enforce."""
    m = m or ws.load()
    data = load(ws, cfg)
    ok = approved(m, lang)
    rows = []
    seen = set()
    for t in data.get("terms", []):
        prop = t.get("translations", {}).get(lang)
        appr = ok.get(t["id"])
        seen.add(t["id"])
        if appr and (not prop or prop["text"] != appr["text"] or prop.get("variants", []) != appr.get("variants", [])
                     or t["term"].strip().casefold() != appr["term"].strip().casefold()):
            state = "changed-since-approval"
        elif appr:
            state = "approved"
        elif prop:
            state = "proposed"
        else:
            state = "missing"
        rows.append({"id": t["id"], "term": appr["term"] if appr else t["term"], "state": state, "approved": appr,
                     "proposed": prop, "lessons": t.get("lessons", [])})
    for tid, appr in sorted(ok.items()):
        if tid not in seen:
            rows.append({"id": tid, "term": appr["term"], "state": "deleted-since-approval", "approved": appr,
                         "proposed": None, "lessons": []})
    dnt = list(data.get("do_not_translate", []))
    for n in (cfg["brand"].get("name_written"), cfg["brand"].get("name_spoken")):
        if n and n not in dnt:
            dnt.append(n)
    return {"do_not_translate": dnt, "terms": rows}


def require_file_ok(ws: Workspace, cfg: Dict[str, Any]) -> None:
    errors, _ = validate_file(ws, cfg)
    if errors:
        raise StateError("glossary/terminology.json has errors:\n  - " + "\n  - ".join(errors))
