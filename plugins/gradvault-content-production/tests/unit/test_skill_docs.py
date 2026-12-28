"""The skill's Markdown: every relative link and #anchor resolves, and every
command the docs name exists in gv.py."""
from __future__ import annotations

import re

import pytest
from conftest import PLUGIN, SKILL, VIDEO_SKILL

NEW = PLUGIN / "skills" / "gradvault-social-media-visibility"
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
DOCS = sorted([*SKILL.rglob("*.md"), *VIDEO_SKILL.rglob("*.md"), *NEW.rglob("*.md"), *(PLUGIN / "docs").rglob("*.md"), PLUGIN / "README.md"])


def _slug(heading: str) -> str:
    h = heading.strip().lower()
    h = re.sub(r"[`*_]", "", h)
    h = re.sub(r"[^\w\- ]", "", h)
    return h.replace(" ", "-")


def _anchors(path):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    return {_slug(m.group(1)) for m in re.finditer(r"^#{1,6}\s+(.+)$", text, flags=re.M)}


@pytest.mark.parametrize("doc", DOCS, ids=lambda p: str(p.relative_to(PLUGIN)))
def test_links_and_anchors_resolve(doc):
    text = re.sub(r"```.*?```", "", doc.read_text(encoding="utf-8"), flags=re.S)
    bad = []
    for target in LINK.findall(text):
        if re.match(r"^[a-z]+:", target):        # http:, mailto:
            continue
        path, _, anchor = target.partition("#")
        dest = (doc.parent / path).resolve() if path else doc
        if not dest.exists():
            bad.append(f"{target}: no such file")
        elif anchor and dest.suffix == ".md" and anchor not in _anchors(dest):
            bad.append(f"{target}: no heading #{anchor}")
    assert not bad, bad


def test_every_command_the_docs_name_exists():
    import argparse

    from gvlib.cli import build_parser

    sub = next(a for a in build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    top = set(sub.choices)
    named = set()
    for doc in DOCS:
        named |= set(re.findall(r"gv\.py (?:-w \S+ )?([a-z][a-z-]*)", doc.read_text(encoding="utf-8")))
    missing = sorted(named - top - {"py"})
    assert not missing, missing


def test_every_usage_example_parses():
    import contextlib
    import io
    import shlex

    from gvlib.cli import build_parser

    ap = build_parser()
    usage = (PLUGIN / "docs" / "usage.md").read_text(encoding="utf-8")
    lines = re.findall(r"^\$GV (.+)$", usage, flags=re.M)
    assert len(lines) > 40
    bad = []
    for line in lines:
        for part in line.split("&&"):
            part = part.split("  #")[0].strip().replace("$GV ", "").replace("$CLAUDE_SESSION_ID", "S")
            args = shlex.split(part)
            if "-h" in args:
                continue
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    ap.parse_args(args)
            except SystemExit:
                bad.append(part)
    assert not bad, bad


def _workflow_commands():
    """Every inline `gv.py ...` command in SKILL.md and the workflows, with
    placeholders filled in: <x> -> X, [optional] kept, a|b -> a."""
    import shlex

    docs = [SKILL / "SKILL.md", *sorted((SKILL / "workflows").glob("*.md")), VIDEO_SKILL / "SKILL.md", NEW / "SKILL.md",
            *sorted((NEW / "references").glob("*.md"))]
    out = []
    for doc in docs:
        text = re.sub(r"```.*?```", "", doc.read_text(encoding="utf-8"), flags=re.S)
        for span in re.findall(r"`(gv\.py [^`]+)`", text):
            cmd = " ".join(span.split())
            cmd = re.sub(r"<[^>]+>", "X", cmd).replace("${CLAUDE_SESSION_ID}", "S").replace("$CLAUDE_SESSION_ID", "S")
            cmd = cmd.replace("[", "").replace("]", "")
            try:
                args = shlex.split(cmd)[1:]
            except ValueError:
                out.append((doc.name, span, None))
                continue
            if any(a in ("…", "...") or a.endswith("…") for a in args) or not args or args[0].startswith("<"):
                continue   # an abbreviation such as `gv.py sources …`, not a full command
            args = [a.split("|")[0] if "|" in a and not a.startswith("-") else a for a in args]
            args = ["1" if re.fullmatch(r"[A-Z]", a) else a for a in args]   # --version N, --against B
            if len(args) == 1:
                continue   # a command named in passing, such as `gv.py approve`; checked by the test above
            out.append((doc.name, span, args))
    return out


def test_every_workflow_command_parses():
    import contextlib
    import io

    from gvlib.cli import build_parser

    ap = build_parser()
    cmds = _workflow_commands()
    assert len(cmds) > 60
    bad = []
    for doc, span, args in cmds:
        if args is None:
            bad.append(f"{doc}: unbalanced quotes in `{span}`")
            continue
        if "-h" in args:
            continue
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                ap.parse_args(args)
        except SystemExit:
            bad.append(f"{doc}: `{span}`")
    assert not bad, "\n".join(bad)
