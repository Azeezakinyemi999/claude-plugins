#!/usr/bin/env python3
"""What people type into YouTube's search box: the suggestions it shows under
a phrase, in YouTube's own order.

  python3 search_words.py "statement of purpose" "how to write a cv for graduate school"
  python3 search_words.py --language fr --country FR "lettre de motivation master"

Each phrase goes to a public address of YouTube's owner, without an account
or a key. Only general phrases may leave this computer: a phrase with an
email address, a web address, an @name, or the brand, organisation or
creator named in the workspace's gradvault.toml is refused.

Writes nothing. Standard library only, Python 3.8+. Exit codes: 0 at least
one answer, 1 a phrase was refused, 2 no answer (no network, or the address
changed).
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.dont_write_bytecode = True  # no __pycache__ in the skill folder

ADDRESS = "https://suggestqueries.google.com/complete/search"
NAMES = ("name_written", "name_spoken", "organisation", "creator")


def private_names(workspace=None):
    """The names in gradvault.toml's [brand], or [] without a workspace."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "gradvault-content-production" / "scripts"))
    try:
        from gvlib.workspace import find_workspace

        root = find_workspace(explicit=workspace)
        text = (root / "gradvault.toml").read_text(encoding="utf-8") if root else ""
    except (ImportError, OSError):
        return []
    found = re.findall(r"^\s*(\w+)\s*=\s*[\"'](.+?)[\"']", text, flags=re.M)
    return [value for key, value in found if key in NAMES]


def squash(text):
    return re.sub(r"[\W_]+", "", text.lower())


def why_not(phrase, names):
    """Why this phrase stays here, or None."""
    if re.search(r"\S@\S|(?<!\w)@\w|https?:|www\.|\w\.(?:com|org|net|edu|io)\b", phrase, re.I):
        return "it holds an address or an account"
    for name in names:
        if len(squash(name)) > 3 and squash(name) in squash(phrase):
            return f"it names {name}"
    if not 2 <= len(phrase.split()) <= 10:
        return "give two to ten words, as people type them"
    return None


def ask(phrase, language, country):
    query = {"client": "firefox", "ds": "yt", "hl": language, "gl": country, "q": phrase}
    request = urllib.request.Request(ADDRESS + "?" + urllib.parse.urlencode(query), headers={"User-Agent": "Mozilla/5.0"})
    for wait in (1, 2, 0):
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return [str(x) for x in json.loads(answer.read().decode("utf-8", "replace"))[1]]
        except (OSError, ValueError, IndexError):
            time.sleep(wait)
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("phrase", nargs="+", help="a general phrase in quotes; repeat for more")
    p.add_argument("-w", "--workspace", help="the workspace whose names must not leave (default: the one in use)")
    p.add_argument("--language", default="en", help="two letters (default en)")
    p.add_argument("--country", default="US", help="two letters (default US); try the countries your viewers live in")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    names = private_names(a.workspace)
    refused = {q: why for q in a.phrase for why in [why_not(q, names)] if why}
    if refused:
        for q, why in refused.items():
            print(f"refused, nothing was sent: \"{q}\": {why}", file=sys.stderr)
        return 1
    with ThreadPoolExecutor(4) as pool:
        answers = dict(zip(a.phrase, pool.map(lambda q: ask(q, a.language, a.country), a.phrase)))
    if a.json:
        print(json.dumps({"source": "YouTube search suggestions", "at": time.strftime("%Y-%m-%d"), "language": a.language,
                          "country": a.country, "answers": answers}, indent=2, ensure_ascii=False))
    else:
        for q, found in answers.items():
            print(f"[{q}]\n  " + ("\n  ".join(found) if found else "YouTube suggests nothing for this; try fewer or other words" if found == [] else "no answer"))
        print(f"YouTube suggestions, {a.language}-{a.country}, {time.strftime('%Y-%m-%d')}")
    return 0 if any(v is not None for v in answers.values()) else 2


if __name__ == "__main__":
    sys.exit(main())
