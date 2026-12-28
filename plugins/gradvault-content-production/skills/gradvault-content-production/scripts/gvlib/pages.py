"""Slides and diagrams as a video shows them.

A deck's slide is made to fill a screen on its own. Shrunk to share the
frame with the presenter its text is too small to read on a phone, and shown
whole its last lines sit under the captions. So a scene's slide or diagram
is laid out again from the deck's own slide model: on a page with the shape
of the part of the frame the presenter leaves free, at a scale where
16-point text is 24 pixels high on a 720p frame, with the bottom left empty
for captions, and without the footer and page number. The words are the
deck's; only the layout differs.

`check` needs python-pptx only, so a storyboard can be checked for text that
does not fit or is too small before anything is rendered. `draw` also makes
the pictures (LibreOffice and poppler) and keeps them by a hash of their
content, so composing again reuses them.
"""
from __future__ import annotations

import json
import math
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import compose as cp
from . import deckbuild, jsonio, preview, watermark

PAGE_IN = 6.75        # inches of page along the frame's short side: 1 pt is 1.48 px at 720p
VERSION = 1
Page = Tuple[float, float, float, Optional[Tuple[str, float]]]   # width and height in inches, share kept empty, logo


@dataclass(frozen=True)
class Need:
    scene: str
    slide: Dict[str, Any]     # a slide of the deck's model, or deckbuild.diagram_slide()
    region: cp.Box
    clear: int                # pixels to keep empty at the region's bottom
    logo: Optional[Tuple[str, int]] = None    # the side the video's logo is on, and the pixels it takes from there


def needs(sb: Dict[str, Any], lesson: Dict[str, Any], slides: Sequence[Dict[str, Any]], size: Tuple[int, int],
          captions: bool = True, cfg: Optional[Dict[str, Any]] = None) -> List[Need]:
    """What each scene with a slide or diagram has to show, and where. With
    the settings `cfg`, headings also keep out of the logo's corner."""
    diagrams = {d["id"]: d for d in lesson.get("diagrams", [])}
    out = []
    for sc in sb["scenes"]:
        vis = sc["visual"]
        if vis["kind"] == "slide" and 0 < vis["slide"] <= len(slides):
            slide = slides[vis["slide"] - 1]
        elif vis["kind"] == "diagram" and vis["diagram"] in diagrams:
            slide = deckbuild.diagram_slide(diagrams[vis["diagram"]])
        else:
            continue
        region = cp.free_region(sc, size)
        burn = captions and (sb.get("captions") or {}).get("burn", True)
        taken = watermark.room(cfg, sc, region, size) if cfg else None
        out.append(Need(sc["id"], {k: v for k, v in slide.items() if k != "notes"}, region,
                        cp.caption_space(region, size, burn), taken[:2] if taken else None))
    return out


def _groups(wanted: Sequence[Need], size: Tuple[int, int]) -> Dict[Page, List[Need]]:
    """Needs by page: one file each."""
    per_in = min(size) / PAGE_IN
    out: Dict[Page, List[Need]] = {}
    for n in wanted:
        _, _, w, h = n.region
        logo = (n.logo[0], round(n.logo[1] / per_in, 3)) if n.logo else None
        out.setdefault((round(w / per_in, 3), round(h / per_in, 3), round(n.clear / h, 4), logo), []).append(n)
    return out


def _lay_out(page: Page, group: Sequence[Need], sb: Dict[str, Any], cfg: Dict[str, Any],
             size: Tuple[int, int], out: Path) -> Dict[str, Dict[str, Any]]:
    """Write one PPTX of the group's pages. {scene: its problems and smallest text in pixels}."""
    from .pptx_render import DeckRenderer

    meta = {"title": sb["title"], "kind_label": "Video", "brand": cfg["brand"]["name_written"], "footer": "",
            "lesson_id": sb["lesson_id"], "synthetic": bool(sb.get("synthetic")), "language": sb["language"],
            "built_from": f"{sb['lesson_id']} v{sb['lesson_version']}"}
    r = DeckRenderer(meta, cfg, {}, page=page[:2], reserve=page[2], logo=page[3])
    r.render([n.slide for n in group], out)
    px = min(size) / PAGE_IN / 72
    return {n.scene: {"problems": got["problems"], "smallest": got["smallest"] * px}
            for n, got in zip(group, r.per_slide)}


def check(wanted: Sequence[Need], sb: Dict[str, Any], cfg: Dict[str, Any], size: Tuple[int, int]
          ) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    with tempfile.TemporaryDirectory(prefix="gv-pages-") as tmp:
        for page, group in _groups(wanted, size).items():
            out.update(_lay_out(page, group, sb, cfg, size, Path(tmp) / "pages.pptx"))
    return out


def _render(folder: Path, page: Page, group: Sequence[Need], sb: Dict[str, Any],
            cfg: Dict[str, Any], size: Tuple[int, int]) -> None:
    shutil.rmtree(folder, ignore_errors=True)
    got = _lay_out(page, group, sb, cfg, size, folder / "pages.pptx")
    dpi = math.ceil(2 * min(size) / PAGE_IN)          # twice the size, for smooth letters
    pngs = preview.pages_png(preview.to_pdf(folder / "pages.pptx", folder), folder, dpi=dpi)
    if len(pngs) != len(group):
        raise preview.PreviewError(f"{len(pngs)} pages came out of {len(group)} slides")
    jsonio.write_text(folder / "pages.json", json.dumps([{**got[n.scene], "file": p.name}
                                                         for n, p in zip(group, pngs)]))


def draw(wanted: Sequence[Need], sb: Dict[str, Any], cfg: Dict[str, Any], size: Tuple[int, int], cache: Path
         ) -> Tuple[Dict[str, Path], Dict[str, Dict[str, Any]]]:
    """({scene: picture the shape of its region}, {scene: problems and smallest text})."""
    jobs = []
    for page, group in _groups(wanted, size).items():
        key = jsonio.sha256_json({"v": VERSION, "builder": deckbuild.BUILDER_VERSION, "page": page, "size": size,
                                  "slides": [n.slide for n in group], "brand": cfg["brand"],
                                  "language": sb["language"]})[:12]
        jobs.append((cache / f"pages-{key}", page, group))
    todo = [j for j in jobs if not (j[0] / "pages.json").is_file()]     # written last, so its folder is complete
    with ThreadPoolExecutor(max_workers=3) as pool:                       # each LibreOffice start takes seconds
        for f in [pool.submit(_render, *j, sb, cfg, size) for j in todo]:
            f.result()
    pictures: Dict[str, Path] = {}
    notes: Dict[str, Dict[str, Any]] = {}
    for folder, _, group in jobs:
        for n, note in zip(group, json.loads((folder / "pages.json").read_text(encoding="utf-8"))):
            pictures[n.scene], notes[n.scene] = folder / note["file"], note
    return pictures, notes
