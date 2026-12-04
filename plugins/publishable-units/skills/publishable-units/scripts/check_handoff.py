#!/usr/bin/env python3
"""Check a paper's inputs folder against the writer's expected format. Read-only.

ERROR lines must be fixed before the folder goes to the writer; WARN lines need
a look. Exit code 1 if there is any ERROR.

Example:
  check_handoff.py projects/my-project/papers/my-paper/inputs
"""

import argparse
import json
import os
import re
import sys

SECTIONS = {
    "idea_sparse.md": ["Problem Statement", "Core Hypothesis",
                       "Proposed Methodology", "Expected Contribution"],
    "experimental_log.md": ["Experimental Setup", "Raw Numeric Data",
                            "Qualitative Observations"],
}
FIGURE_EXT = (".png", ".jpg", ".jpeg", ".pdf")
PLACEHOLDER_RE = re.compile(r"\b(TODO|TBD|FIXME|XXX)\b")
ID_RE = re.compile(r"\b[ALU]\d{1,3}\b")
PATH_RE = re.compile(
    r"(/Users/|/home/|~/|[A-Za-z]:\\|"
    r"\b[\w.-]+/[\w./-]+\.(py|ipynb|csv|tsv|npy|npz|mat|h5|hdf5|xlsx|xls|json|txt|dat|m)\b)"
)


def has_heading(text, name):
    pat = re.compile(r"^#{1,6}\s*(\d+\.\s*)?" + re.escape(name), re.I | re.M)
    return bool(pat.search(text))


def check_markdown(path, name, errors, warnings, info):
    if not os.path.isfile(path):
        errors.append(f"{name}: missing")
        return
    text = open(path, encoding="utf-8").read()
    words = len(text.split())
    info.append(f"{name}: {words} words")
    if not text.strip():
        errors.append(f"{name}: empty")
        return
    for sec in SECTIONS[name]:
        if not has_heading(text, sec):
            errors.append(f"{name}: no '{sec}' heading")
    for i, line in enumerate(text.splitlines(), 1):
        if PLACEHOLDER_RE.search(line):
            errors.append(f"{name}:{i}: placeholder marker: {line.strip()[:80]}")
        if PATH_RE.search(line):
            warnings.append(f"{name}:{i}: looks like a file path (the writer would print it): "
                            f"{line.strip()[:80]}")
        for m in ID_RE.findall(line):
            warnings.append(f"{name}:{i}: '{m}' looks like a planning ID; "
                            "remove it unless it is a real name")
    if words < 150:
        warnings.append(f"{name}: only {words} words; the writer has little to work with")


def check_figures(inputs, errors, warnings, info):
    fdir = os.path.join(inputs, "figures")
    if not os.path.isdir(fdir):
        warnings.append("figures/: missing; run the writer with --use_plotting true, "
                        "or add figures")
        return
    files = sorted(f for f in os.listdir(fdir)
                   if os.path.isfile(os.path.join(fdir, f)) and f != "info.json"
                   and not f.startswith("."))
    images = [f for f in files if f.lower().endswith(FIGURE_EXT)]
    for f in files:
        if f not in images:
            warnings.append(f"figures/{f}: not a .png/.jpg/.pdf file; the writer ignores it")
    info_path = os.path.join(fdir, "info.json")
    if not os.path.isfile(info_path):
        (errors if images else warnings).append("figures/info.json: missing")
        return
    try:
        data = json.load(open(info_path, encoding="utf-8"))
    except ValueError as e:
        errors.append(f"figures/info.json: not valid JSON ({e})")
        return
    if not isinstance(data, list):
        errors.append("figures/info.json: must be a JSON list")
        return
    listed = []
    for n, entry in enumerate(data, 1):
        if not isinstance(entry, dict):
            errors.append(f"figures/info.json entry {n}: must be an object with name and caption")
            continue
        name, cap = entry.get("name"), entry.get("caption")
        if not isinstance(name, str) or not name:
            errors.append(f"figures/info.json entry {n}: no 'name'")
            continue
        listed.append(name)
        if name not in images:
            errors.append(f"figures/info.json: '{name}' is listed but not in figures/")
        if not isinstance(cap, str) or not cap.strip():
            errors.append(f"figures/info.json: '{name}' has no caption")
        elif PLACEHOLDER_RE.search(cap):
            errors.append(f"figures/info.json: '{name}' caption has a placeholder marker")
    for f in images:
        if f not in listed:
            warnings.append(f"figures/{f}: not listed in info.json, so the writer won't know about it")
    info.append(f"figures: {len(images)} file(s), {len(listed)} listed")
    if not images:
        warnings.append("figures/: no figures; run the writer with --use_plotting true")


def main(argv=None):
    p = argparse.ArgumentParser(description="Check a paper's inputs folder for the writer. Read-only.")
    p.add_argument("inputs", help="path to papers/<paper>/inputs (or any writer inputs folder)")
    args = p.parse_args(argv)
    if not os.path.isdir(args.inputs):
        print(f"ERROR {args.inputs}: not a folder")
        return 1
    errors, warnings, info = [], [], []
    for name in SECTIONS:
        check_markdown(os.path.join(args.inputs, name), name, errors, warnings, info)
    check_figures(args.inputs, errors, warnings, info)
    for x in info:
        print(f"INFO  {x}")
    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s).")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
