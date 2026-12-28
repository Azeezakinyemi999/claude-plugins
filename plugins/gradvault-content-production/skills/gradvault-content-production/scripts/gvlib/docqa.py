"""Automated checks on a built deliverable's text.

These run on the file as written (text pulled back out of the DOCX, PDF or
PPTX), not on what the builder meant to write, so a renderer that drops or
mangles content is caught. Every piece of the model must be in the file
whole: headings, paragraphs and their bold leads (FAQ questions), list
items, table cells, callouts, image captions, and each source's label and
verbatim quote. Letters and digits are compared, so line breaks, spacing,
ligatures and accents do not matter, and the running header, footer and
page numbers are ignored where a paragraph runs over a page break. Slide
decks are read without their speaker notes; the notes are checked on their
own (gvlib/slides.py). These checks cannot judge teaching quality, tone,
layout or translation accuracy: those stay human checks (workflows/qa.md).
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, Iterable, List

from .lesson import placeholder

SYNTHETIC_MARK = "SYNTHETIC TEST MATERIAL"


def squash(s: str) -> str:
    """Letters and digits only, lower case, accents dropped: survives PDF line
    breaks, spacing, ligatures and composed or decomposed accents."""
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch))
    return re.sub(r"[\W_]+", "", s.lower())


def _expected(blocks: Iterable[Dict[str, Any]]) -> List[str]:
    """Every piece of text the model puts on the page, as the reader sees it."""
    from .docbuild import flatten

    out: List[str] = []
    for b in flatten(list(blocks)):
        t = b["t"]
        if t == "heading":
            out.append(b["text"])
        elif t == "para":
            out += [b.get("lead", ""), b["text"]]
        elif t in ("bullets", "checklist", "fields"):
            out += b["items"]
        elif t == "table":
            out += [c for c in b["columns"] if c.strip()] + [v for r in b["rows"] for v in r if v.strip()]
        elif t == "callout":
            out += [b["title"], *b["body"]]
        elif t == "image":
            out.append(b.get("caption", ""))
        elif t == "sources":
            for it in b["items"]:
                out.append(it["text"])
                for r in it["refs"]:
                    out += [r["label"], r["quote"]]
        elif t == "slide":
            out += [b["title"], *b.get("bullets", [])]
        elif t == "item":
            out.append(b["stem"])
    return [x for x in out if x and x.strip()]


def _chrome(meta: Dict[str, Any]) -> re.Pattern:
    """The running header, footer and page numbers, squashed. On a PDF they
    sit between the end of one page's text and the start of the next, so a
    paragraph that runs over a page break is found once they are removed."""
    left = meta.get("built_from", "") + (f" {meta['footer']}" if meta.get("footer") else "")
    fixed = [squash(x) for x in (SYNTHETIC_MARK + " - NOT REAL GUIDANCE", SYNTHETIC_MARK,
                                 f"{meta.get('brand', '')} {meta.get('kind_label', '')}", left) if squash(x)]
    tpl = meta.get("page_label") or "Page {n} of {total}"
    pre, _, rest = tpl.partition("{n}")
    mid, _, post = rest.partition("{total}")
    page = re.escape(squash(pre)) + r"\d+" + (re.escape(squash(mid)) + r"\d+" if "{total}" in tpl else "") + \
        re.escape(squash(post))
    return re.compile("|".join([re.escape(x) for x in sorted(fixed, key=len, reverse=True)] + [page]))


def check(file_text: str, meta: Dict[str, Any], blocks: List[Dict[str, Any]], lessons: List[Dict[str, Any]],
          extra_expected: Iterable[str] = ()) -> List[str]:
    problems: List[str] = []
    flat = squash(file_text)
    if squash(meta["title"]) not in flat:
        problems.append("the title is not in the file")
    marked = SYNTHETIC_MARK in " ".join(file_text.split())  # exact, upper case
    if meta.get("synthetic") and not marked:
        problems.append("synthetic material without the SYNTHETIC marker")
    if not meta.get("synthetic") and marked:
        problems.append("the SYNTHETIC marker is on material that is not synthetic")
    if meta.get("built_from") and squash(meta["built_from"]) not in flat:
        problems.append(f"the build stamp \"{meta['built_from']}\" is missing")
    for l in lessons:
        for u in l.get("unverified_claims", []):
            key = squash(u["text"])
            if len(key) > 20 and key in flat:
                problems.append(f"an unverified claim from {l['id']} is in the file: \"{u['text'][:60]}\"")
    hit = placeholder(file_text, meta.get("language"))
    if hit:
        problems.append(f"placeholder text in the file: {hit.group(0)!r}")
    body = None
    missing = []
    for x in [*_expected(blocks), *extra_expected]:
        k = squash(x)
        if not k or k in flat:
            continue
        if body is None:
            body = _chrome(meta).sub("", flat)
        if k not in body:
            missing.append(x)
    if missing:
        problems.append(f"{len(missing)} piece(s) of content did not make it into the file whole, "
                        f"e.g. \"{missing[0][:60]}\"")
    return problems
