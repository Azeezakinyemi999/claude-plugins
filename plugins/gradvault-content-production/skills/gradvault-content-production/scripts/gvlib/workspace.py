"""Finding the production workspace and its fixed layout.

Standard library only, Python 3.8+ (the guard hook imports this).

A workspace is a folder holding `gradvault.toml`. It keeps the user's
private material and every output, outside any public repository.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

CONFIG_NAME = "gradvault.toml"
STATE_DIR = ".gradvault"


def config_home() -> Path:
    for var in ("GRADVAULT_CONFIG_HOME",):
        v = os.environ.get(var)
        if v:
            return Path(v).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / "gradvault-content-production"


def pointer_file() -> Path:
    """Holds the path of the active workspace, set by `gv.py init` or `use`."""
    return config_home() / "active-workspace"


def is_workspace(path: Path) -> bool:
    return (Path(path) / CONFIG_NAME).is_file()


def find_workspace(explicit: Optional[str] = None, cwd: Optional[str] = None) -> Optional[Path]:
    """Order: explicit path, GRADVAULT_WORKSPACE, the current folder or a
    parent of it, then the active-workspace pointer. None if nothing found."""
    if explicit:
        p = Path(explicit).expanduser().resolve()
        return p if is_workspace(p) else None
    env = os.environ.get("GRADVAULT_WORKSPACE")
    if env:
        p = Path(env).expanduser().resolve()
        return p if is_workspace(p) else None
    here = Path(cwd or os.getcwd()).resolve()
    for d in (here, *here.parents):
        if is_workspace(d):
            return d
    pf = pointer_file()
    if pf.is_file():
        p = Path(pf.read_text(encoding="utf-8").strip()).expanduser()
        if p and is_workspace(p):
            return p.resolve()
    return None


class Layout:
    """Every path inside a workspace, in one place."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    # state (machine-written)
    @property
    def state(self) -> Path: return self.root / STATE_DIR
    @property
    def manifest(self) -> Path: return self.state / "manifest.json"
    @property
    def manifest_prev(self) -> Path: return self.state / "manifest.prev.json"
    @property
    def approvals(self) -> Path: return self.state / "approvals.json"
    @property
    def lock(self) -> Path: return self.state / "lock"
    @property
    def events(self) -> Path: return self.state / "events.jsonl"
    @property
    def extracted(self) -> Path: return self.state / "extracted"
    @property
    def requests(self) -> Path: return self.state / "requests"

    # human-facing
    @property
    def config(self) -> Path: return self.root / CONFIG_NAME
    @property
    def sources(self) -> Path: return self.root / "sources"
    @property
    def curriculum(self) -> Path: return self.root / "curriculum"
    @property
    def lessons(self) -> Path: return self.root / "lessons"
    @property
    def deliverables(self) -> Path: return self.root / "deliverables"
    @property
    def videos(self) -> Path: return self.root / "videos"
    @property
    def glossary(self) -> Path: return self.root / "glossary"
    @property
    def reports(self) -> Path: return self.root / "reports"
    @property
    def assets(self) -> Path: return self.root / "assets"
    @property
    def recordings(self) -> Path: return self.root / "recordings"
    @property
    def visibility(self) -> Path: return self.root / "visibility"
    @property
    def visibility_due(self) -> Path: return self.state / "visibility-due.json"

    def human_dirs(self):
        return [self.sources, self.curriculum, self.lessons, self.deliverables, self.videos,
                self.glossary, self.reports, self.assets, self.recordings]

    def rel(self, path: Path) -> str:
        """Path relative to the workspace root when inside it, else absolute."""
        p = Path(path).resolve()
        try:
            return p.relative_to(self.root).as_posix()
        except ValueError:
            return str(p)

    def abs(self, rel: str) -> Path:
        p = Path(rel)
        return p if p.is_absolute() else self.root / p
