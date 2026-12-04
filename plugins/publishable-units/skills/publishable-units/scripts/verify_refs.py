#!/usr/bin/env python3
"""Check that paper titles exist, and record which service confirmed each one.

Reads titles (one per line, optionally "title | year") and prints one JSON
object per title to stdout. Lookups run one at a time with a pause. Only the
titles are sent; API keys are never printed.

The lookup route is chosen automatically:
- In a PaperOrchestra repo (--root has utils/scholar_utils.py), the repo's own
  s2_title_search: Semantic Scholar first, then OpenAlex when Semantic Scholar
  refuses. This needs a Python that can import the repo's dependencies
  (requests, thefuzz, python-dotenv); the repo's .env may hold
  SEMANTIC_SCHOLAR_API_KEY and OPENALEX_API_KEY.
- Anywhere else, or with --openalex, OpenAlex directly, using only the
  standard library. An OPENALEX_API_KEY environment variable, if set, gives a
  larger daily budget than the shared free one.

Each result has a "verdict": "match", "similar title: check it is the same
paper", "not found", or "not checked" (the service refused or failed, so
nothing is known), and, when found, "verified_by": "Semantic Scholar" or
"OpenAlex".

Examples:
  verify_refs.py --root . --in planning/titles.txt
  verify_refs.py --root . --in planning/titles.txt --out planning/verified_refs.json
  verify_refs.py --root . --in planning/titles.txt --openalex
  verify_refs.py --root . --in planning/titles.txt --dry-run
"""

import argparse
import contextlib
import difflib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# Word-level similarity (0..1) needed to count a title as the same paper, and
# the lowest similarity worth reporting as "similar title" in the OpenAlex route.
MATCH_MIN = 0.9
SIMILAR_MIN = 0.7

OPENALEX_URL = "https://api.openalex.org/works"
OPENALEX_FIELDS = (
    "display_name,publication_year,publication_date,authorships,"
    "primary_location,abstract_inverted_index,cited_by_count,doi"
)


def parse_line(line):
    """'Title | 2021' -> ('Title', 2021); 'Title' -> ('Title', None); blank/# -> None."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    title, year = line, None
    if "|" in line:
        head, tail = line.rsplit("|", 1)
        tail = tail.strip()
        if tail.isdigit() and len(tail) == 4:
            title, year = head.strip(), int(tail)
    return (title, year) if title else None


def _norm(s):
    return re.sub(r"[^a-z0-9 ]+", " ", (s or "").lower()).split()


def title_score(query, title):
    """0..1 similarity between the queried and the matched title (word level)."""
    return round(difflib.SequenceMatcher(None, _norm(query), _norm(title)).ratio(), 2)


def summarize(query, year_hint, hit):
    rec = {"query": query, "year_hint": year_hint, "found": bool(hit)}
    if not hit:
        rec["verdict"] = "not found"
    else:
        names = [a.get("name") for a in (hit.get("authors") or []) if a.get("name")]
        score = title_score(query, hit.get("title"))
        rec.update(
            verdict="match" if score >= MATCH_MIN else "similar title: check it is the same paper",
            verified_by="OpenAlex" if hit.get("verified_by") == "openalex" else "Semantic Scholar",
            title_score=score,
            title=hit.get("title"),
            year=hit.get("year"),
            venue=hit.get("venue") or (hit.get("journal") or {}).get("name"),
            authors=names[:3] + (["et al."] if len(names) > 3 else []),
            publication_date=hit.get("publicationDate"),
            doi=hit.get("doi"),
            citation_count=hit.get("citationCount"),
            abstract=hit.get("abstract"),
        )
    return rec


def not_checked(query, year_hint, reason):
    return {"query": query, "year_hint": year_hint, "found": False,
            "verdict": "not checked", "reason": reason}


# --- OpenAlex route (standard library only) ---


class OpenAlexBudgetUsedUp(Exception):
    pass


def _openalex_abstract(inverted_index):
    """OpenAlex stores abstracts as {word: [positions]}; rebuild the text."""
    if not inverted_index:
        return None
    words = {}
    for word, positions in inverted_index.items():
        for pos in positions:
            words[pos] = word
    return " ".join(words[i] for i in sorted(words))


def _before_cutoff(date, year, cutoff):
    """True when the paper appeared before the YYYY-MM cutoff (or there is none)."""
    if not cutoff:
        return True
    try:
        c_year, c_month = map(int, cutoff.split("-"))
    except ValueError:
        return True
    if date:
        return date < "%04d-%02d-01" % (c_year, c_month)
    if year:
        return year < c_year or (year == c_year and c_month > 1)
    return True


def openalex_lookup(title, year_hint, cutoff, api_key=None, timeout=20):
    """Best OpenAlex match for a title, shaped like the repo's results, or None.
    Raises OpenAlexBudgetUsedUp on HTTP 429; other errors propagate."""
    params = {"search": title, "per-page": 5, "select": OPENALEX_FIELDS}
    if api_key:
        params["api_key"] = api_key
    req = urllib.request.Request(
        OPENALEX_URL + "?" + urllib.parse.urlencode(params),
        headers={"User-Agent": "publishable-units-verify-refs"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as rsp:
            data = json.load(rsp)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise OpenAlexBudgetUsedUp() from None
        raise

    best, best_key = None, None
    for work in data.get("results", []):
        found_title = work.get("display_name")
        if not found_title:
            continue
        if not _before_cutoff(work.get("publication_date"), work.get("publication_year"), cutoff):
            continue
        score = title_score(title, found_title)
        if score < SIMILAR_MIN:
            continue
        key = (score, bool(year_hint and work.get("publication_year") == year_hint))
        if best_key is None or key > best_key:
            best, best_key = work, key
    if best is None:
        return None

    source = (best.get("primary_location") or {}).get("source") or {}
    return {
        "title": best.get("display_name"),
        "year": best.get("publication_year"),
        "venue": source.get("display_name"),
        "authors": [
            {"name": a["author"]["display_name"]}
            for a in best.get("authorships") or []
            if (a.get("author") or {}).get("display_name")
        ],
        "publicationDate": best.get("publication_date"),
        "citationCount": best.get("cited_by_count"),
        "abstract": _openalex_abstract(best.get("abstract_inverted_index")),
        "doi": best.get("doi"),
        "verified_by": "openalex",
    }


def check_with_openalex(items, cutoff, pause, out):
    api_key = os.environ.get("OPENALEX_API_KEY")
    print("Lookup: OpenAlex directly (API key " + ("set" if api_key else "not set") + ").",
          file=sys.stderr)
    results, budget_gone = [], False
    for i, (title, year) in enumerate(items, 1):
        if i > 1 and not budget_gone:
            time.sleep(pause)
        if budget_gone:
            rec = not_checked(title, year, "OpenAlex daily budget used up")
        else:
            try:
                rec = summarize(title, year, openalex_lookup(title, year, cutoff, api_key))
            except OpenAlexBudgetUsedUp:
                budget_gone = True
                print("OpenAlex daily budget used up: the remaining titles are marked"
                      " 'not checked'." + ("" if api_key else
                      " A free OPENALEX_API_KEY gives a larger budget."), file=sys.stderr)
                rec = not_checked(title, year, "OpenAlex daily budget used up")
            except urllib.error.HTTPError as e:
                rec = not_checked(title, year, "OpenAlex HTTP %d" % e.code)
            except (urllib.error.URLError, OSError, ValueError) as e:
                rec = not_checked(title, year, "OpenAlex " + type(e).__name__)
        results.append(rec)
        print(json.dumps(rec, ensure_ascii=False), file=out, flush=True)
    return results


# --- PaperOrchestra route (the repo's own lookup code) ---


def check_with_repo(root, items, cutoff, pause, out):
    print("Lookup: the repo's s2_title_search (Semantic Scholar, then OpenAlex).",
          file=sys.stderr)
    sys.path.insert(0, root)
    results = []
    # The repo's lookup code prints status lines; keep them off stdout so it stays pure JSON.
    with contextlib.redirect_stdout(sys.stderr):
        from utils.scholar_utils import s2_title_search  # noqa: E402

        for i, (title, year) in enumerate(items, 1):
            if i > 1:
                time.sleep(pause)
            rec = summarize(title, year, s2_title_search(title, year, cutoff))
            results.append(rec)
            print(json.dumps(rec, ensure_ascii=False), file=out, flush=True)
    return results


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Verify paper titles in Semantic Scholar or OpenAlex (read-only unless --out).",
        epilog="Output: one JSON object per title on stdout; progress and warnings on stderr.",
    )
    p.add_argument("--root", default=".",
                   help="the project's git root; in a PaperOrchestra repo its own lookup code"
                        " is used (default: .)")
    p.add_argument("--in", dest="infile", required=True,
                   help="file with one title per line, optionally 'title | year' ('-' reads stdin)")
    p.add_argument("--out", help="also write all results as a JSON list to this file")
    p.add_argument("--cutoff", help="YYYY-MM: ignore matches published on or after this month")
    p.add_argument("--pause", type=float, default=1.0, help="seconds between lookups (default 1.0)")
    p.add_argument("--openalex", action="store_true",
                   help="ask OpenAlex directly, even in a PaperOrchestra repo")
    p.add_argument("--dry-run", action="store_true",
                   help="list the titles and the lookup route; no network calls, no writes")
    args = p.parse_args(argv)

    text = sys.stdin.read() if args.infile == "-" else open(args.infile, encoding="utf-8").read()
    items = [x for x in (parse_line(l) for l in text.splitlines()) if x]
    if not items:
        print("No titles found in the input.", file=sys.stderr)
        return 1

    root = os.path.abspath(args.root)
    use_repo = not args.openalex and os.path.isfile(os.path.join(root, "utils", "scholar_utils.py"))

    if args.dry_run:
        for title, year in items:
            print(json.dumps({"query": title, "year_hint": year}, ensure_ascii=False))
        print("Dry run: %d title(s) would be checked with %s" % (
                  len(items), "the repo's s2_title_search" if use_repo else "OpenAlex directly")
              + (" and written to %s" % args.out if args.out else "") + ".", file=sys.stderr)
        return 0

    if use_repo:
        results = check_with_repo(root, items, args.cutoff, args.pause, sys.stdout)
    else:
        results = check_with_openalex(items, args.cutoff, args.pause, sys.stdout)

    exact = sum(r["verdict"] == "match" for r in results)
    similar = sum(r["found"] and r["verdict"] != "match" for r in results)
    unchecked = sum(r["verdict"] == "not checked" for r in results)
    print("Matched %d/%d; similar title only: %d; not found: %d; not checked: %d." % (
        exact, len(results), similar, len(results) - exact - similar - unchecked, unchecked),
        file=sys.stderr)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print("Wrote %s" % args.out, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
