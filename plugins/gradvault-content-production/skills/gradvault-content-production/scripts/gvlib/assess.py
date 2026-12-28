"""Assessments: items written from one approved master lesson, checked,
versioned and approved like the lesson itself.

The checker enforces:
- the lesson version named is approved, and each item's claims exist in it;
- every scored item (all but reflections) rests on at least one claim and
  targets one of the lesson's objectives;
- multiple choice: unique options, answers among them, each listed once,
  an explanation (a warning when every option is correct);
  true/false: a boolean answer and an explanation; short answer and
  scenario: a model answer and a rubric; scenario: the scenario text;
- no placeholder text and nothing from the lesson's unverified claims;
- objective coverage against `assessments.items_per_objective` (warning).

Saved versions live in lessons/<id>/assessments/vN/assessment.json and are
immutable; only the user's words approve one.
"""
from __future__ import annotations

from typing import Any, Dict, List, Tuple

from . import schemas, textscan
from . import lesson as ls
from .lessonbound import Store
from .manifest import Workspace

SCORED = ("mcq", "true_false", "short_answer", "scenario")
WEAK_OPTIONS = ("all of the above", "none of the above")


class AssessError(ValueError):
    pass


def adir(ws: Workspace, lid: str):
    return ws.layout.lessons / lid / "assessments"


def skeleton(ws: Workspace, lid: str) -> Dict[str, Any]:
    lesson = STORE.approved_lesson(ws, lid)
    return {"schema_version": 1, "lesson_id": lid, "lesson_version": lesson["version"],
            "language": lesson["language"], "title": f"{lesson['title']}: check your understanding",
            **({"synthetic": True} if lesson.get("synthetic") else {}),
            "instructions": "", "items": []}


def item_text(item: Dict[str, Any]) -> List[str]:
    out = [item["stem"], item.get("scenario", ""), item.get("model_answer", ""), item.get("guidance", ""),
           item.get("explanation", ""), *item.get("rubric", []), *[o["text"] for o in item.get("options", [])]]
    return [x for x in out if x]


def check(ws: Workspace, a: Dict[str, Any], cfg: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    errors = schemas.problems("assessment", a)
    if errors:
        return errors, []
    warnings: List[str] = []
    m = ws.load()
    rec = m["lessons"].get(a["lesson_id"])
    if not rec:
        return [f"no master lesson {a['lesson_id']}"], []
    vrec = rec["versions"].get(str(a["lesson_version"]))
    if not vrec:
        return [f"{a['lesson_id']} has no version {a['lesson_version']}"], []
    if vrec["status"] not in ("approved", "superseded"):
        errors.append(f"{a['lesson_id']} v{a['lesson_version']} is {vrec['status']}; write items from an approved version")
    lesson, _ = ls.load_version(ws, a["lesson_id"], a["lesson_version"])
    if a["language"] != lesson["language"]:
        errors.append(f"language {a['language']} differs from the lesson's ({lesson['language']})")
    if bool(a.get("synthetic")) != bool(lesson.get("synthetic")):
        errors.append("`synthetic` must match the lesson")
    claims = {c["id"] for c in lesson["claims"]}
    objectives = {o["id"] for o in lesson["objectives"]}
    allowed = set(cfg["assessments"]["kinds"])
    ids = [i["id"] for i in a["items"]]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        errors.append(f"duplicate item id(s): {', '.join(dup)}")
    stems = [textscan.norm(i["stem"] + i.get("scenario", "")) for i in a["items"]]
    if len(set(stems)) < len(stems):
        errors.append("two items have the same question")
    header = a["title"] + "\n" + a.get("instructions", "")
    if ls.placeholder(header, a.get("language")):
        errors.append("placeholder text in heading or instructions")
    for u in lesson["unverified_claims"]:
        if textscan.contains_claim(header, u["text"]):
            errors.append("heading or instructions uses an unverified claim")
    for it in a["items"]:
        q, t = it["id"], it["type"]
        if t not in allowed:
            errors.append(f"{q}: type {t} is not enabled (assessments.kinds)")
        if it["objective"] not in objectives:
            errors.append(f"{q}: objective {it['objective']} is not one of {a['lesson_id']}'s")
        for c in it.get("claims", []):
            if c not in claims:
                errors.append(f"{q}: claim {c} is not in {a['lesson_id']} v{a['lesson_version']}")
        if t in SCORED and not it.get("claims"):
            errors.append(f"{q}: a scored item must rest on at least one lesson claim (claims: [...])")
        if t == "mcq":
            opts = it.get("options", [])
            oid = [o["id"] for o in opts]
            if len(opts) < 3:
                errors.append(f"{q}: multiple choice needs at least 3 options")
            if len(set(oid)) != len(oid) or len({textscan.norm(o['text']) for o in opts}) != len(opts):
                errors.append(f"{q}: options must be unique")
            ans = it.get("answer")
            if not isinstance(ans, list) or not ans or not set(ans) <= set(oid):
                errors.append(f"{q}: answer must list option ids among {oid}")
            elif len(set(ans)) != len(ans):
                errors.append(f"{q}: the answer lists an option more than once ({', '.join(ans)})")
            elif len(ans) == len(opts):
                warnings.append(f"{q}: every option is marked correct, so the question tests nothing")
            if not it.get("explanation"):
                errors.append(f"{q}: needs an explanation of the answer")
            if any(textscan.norm(o["text"]).strip(".") in WEAK_OPTIONS for o in opts):
                warnings.append(f"{q}: avoid 'all/none of the above' options")
        elif t == "true_false":
            if not isinstance(it.get("answer"), bool):
                errors.append(f"{q}: a true/false answer must be true or false")
            if not it.get("explanation"):
                errors.append(f"{q}: needs an explanation of the answer")
        elif t in ("short_answer", "scenario"):
            if not it.get("model_answer"):
                errors.append(f"{q}: needs a model answer")
            if not it.get("rubric"):
                errors.append(f"{q}: needs a rubric (what a good answer includes)")
            if t == "scenario" and not it.get("scenario"):
                errors.append(f"{q}: a scenario item needs the scenario text")
        elif t == "reflection":
            if it.get("answer") is not None or it.get("options"):
                errors.append(f"{q}: a reflection has no answer or options")
        if t != "mcq" and it.get("options"):
            errors.append(f"{q}: only multiple choice has options")
        body = "\n".join(item_text(it))
        hit = ls.placeholder(body, a.get("language"))
        if hit:
            errors.append(f"{q}: placeholder text {hit.group(0)!r}")
        for u in lesson["unverified_claims"]:
            if textscan.contains_claim(body, u["text"]):
                errors.append(f"{q}: uses an unverified claim: \"{u['text'][:50]}\"")
    want = int(cfg["assessments"]["items_per_objective"])
    for o in sorted(objectives):
        n = sum(1 for it in a["items"] if it["objective"] == o and it["type"] in SCORED)
        if n < want:
            warnings.append(f"objective {o} has {n} scored item(s); assessments.items_per_objective is {want}")
    return errors, warnings


def _summary(a: Dict[str, Any]) -> Dict[str, Any]:
    return {"items": len(a["items"])}


STORE = Store(key="assessments", folder="assessments", filename="assessment.json", noun="assessment",
              error=AssessError, check=check, summary=_summary)
save, load, staleness, decide = STORE.save, STORE.load, STORE.staleness, STORE.decide
