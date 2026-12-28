"""Shared helpers for gv.py command groups."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional


class UserError(Exception):
    """A refusal or a problem the user can fix; printed without a traceback."""


@dataclass
class Ctx:
    ws: Any            # manifest.Workspace
    cfg: Dict[str, Any]

    @property
    def layout(self):
        return self.ws.layout


def context(a, need_config: bool = True) -> Ctx:
    from ..config import ConfigError, load
    from ..manifest import StateError, Workspace
    from ..workspace import find_workspace

    root = find_workspace(explicit=getattr(a, "workspace", None))
    if root is None:
        where = f" at {a.workspace}" if getattr(a, "workspace", None) else ""
        raise UserError(f"no workspace found{where}. Create one with `gv.py init DIR`, or pass --workspace DIR")
    ws = Workspace(root)
    if not ws.exists():
        raise UserError(f"{root} has gradvault.toml but no .gradvault/manifest.json; run `gv.py init {root}`")
    try:
        cfg = load(ws.layout.config) if need_config else {}
    except ConfigError as e:
        raise UserError(str(e)) from None
    except StateError as e:  # pragma: no cover
        raise UserError(str(e)) from None
    return Ctx(ws, cfg)


def guard(fn):
    """Turn library refusals into UserError."""
    from ..config import ConfigError
    from ..manifest import StateError

    def wrapper(a):
        try:
            return fn(a)
        except TimeoutError as e:   # another gv.py command holds the workspace lock (a long ingest, say)
            raise UserError(f"{e}: another gv.py command is still working in this workspace. Wait for it to "
                            "finish, then run this again; nothing was changed") from None
        except (StateError, ConfigError, ValueError, KeyError, FileNotFoundError) as e:
            msg = e.args[0] if isinstance(e, KeyError) and e.args else e
            if isinstance(e, KeyError):
                msg = f"not found: {msg}"
            raise UserError(str(msg)) from None

    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def emit(obj: Any, as_json: bool, text: Optional[str] = None) -> None:
    if as_json:
        print(json.dumps(obj, indent=2, ensure_ascii=False))
    else:
        print(text if text is not None else obj)


def read_request(path: str) -> Dict[str, Any]:
    p = Path(path)
    try:
        req = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise UserError(f"request file {path} not found") from None
    except ValueError as e:
        raise UserError(f"request file {path} is not JSON: {e}") from None
    if not isinstance(req, dict) or not isinstance(req.get("tool"), str) or not isinstance(req.get("input"), dict):
        raise UserError(f'{path} must hold {{"tool": "<tool name>", "input": {{...exact arguments...}}}}')
    return req


def say(a: Any, msg: str) -> None:
    """A progress line: to stdout, or to stderr when stdout carries --json."""
    print(msg, file=sys.stderr if getattr(a, "json", False) else sys.stdout)


# A spreadsheet runs a cell that starts with one of these as a formula.
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(row: Dict[str, Any]) -> Dict[str, Any]:
    """A CSV row whose text cells cannot run as spreadsheet formulas
    (source titles and paths come from the user's files)."""
    return {k: ("'" + v if isinstance(v, str) and v.startswith(_FORMULA_START) else v) for k, v in row.items()}


def warn(msg: str) -> None:
    print(f"WARN: {msg}", file=sys.stderr)
