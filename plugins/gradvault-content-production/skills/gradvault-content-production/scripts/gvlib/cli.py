"""Argument parsing for gv.py. Each command group lives in
gvlib/commands/<group>.py and adds itself with register(subparsers)."""
from __future__ import annotations

import argparse
import importlib
import sys
from typing import List

GROUPS = ["core", "sources", "curriculum", "lessons", "documents", "slides", "assessments",
          "video", "logo", "visibility", "social", "language", "quality", "operations"]

EPILOG = """\
Modes and the commands they use (see the skill's workflows/ for the full steps):
  onboarding   ingest, curriculum outline|validate|import|show|render|approve
  ingestion    ingest, sources list|show|text|attach-text|supersede, issues add|list|resolve
  inventory    inventory --write
  coverage     sources map|unmap, coverage --write
  gaps         gaps --write
  planning     plan --write
  lessons      lesson new|validate|save|approve|request-changes|show|list|diff|render|stale
  documents    docs build, preview, deliverables list|show|review
  slides       slides build, preview
  assessments  assess new|validate|save|approve|request-changes|show|list|build
  video        storyboard new|validate|save|approve, video request|status|compose
  multi-scene  storyboard ..., video request (one render), video compose --final
  logo         logo check, logo video FILE --out FILE (a video that is already finished)
  visibility   visibility due|list|new|stills|check|build|show|skip (what is finished gets its title, picture and posts)
  social       social list|new|scenes|check|build|start (a folder for each social page, with everything to post by hand)
  languages    glossary show|sync|validate|approve, translate languages|new|check|save|approve|status|show,
               video subtitles|dub
  module       module M-01
  batch        batch --ready|--lessons
  updating     sources check, ingest, stale, update
  qa           qa run|record, preview, deliverables review
  status       status, recover, phase show, deliverables published|withdrawn
No gv.py command spends money. `video request` and `video dub` only write a
request and its quote; the paid HeyGen call comes after the user's yes, with
the workspace in production, and the guard hook checks it.
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="gv.py", description="TheGradVault content production.",
                                 epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workspace", "-w", metavar="DIR",
                    help="workspace folder (default: GRADVAULT_WORKSPACE, the current folder or a parent, "
                         "then the active workspace set by init/use)")
    sub = ap.add_subparsers(dest="cmd", required=True, metavar="COMMAND")
    for g in GROUPS:
        try:
            mod = importlib.import_module(f"gvlib.commands.{g}")
        except ModuleNotFoundError as e:
            if e.name == f"gvlib.commands.{g}":
                continue  # group not built yet
            raise
        mod.register(sub)
    return ap


def run(argv: List[str]) -> int:
    from .commands import UserError

    ap = build_parser()
    a = ap.parse_args(argv)
    try:
        rc = a.fn(a)
        return int(rc or 0)
    except UserError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except TimeoutError as e:   # the workspace lock is held by another gv.py command
        print(f"ERROR: {e}: another gv.py command is still working in this workspace. Wait for it to finish, "
              "then run this again; nothing was changed", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
