"""Page images of a DOCX, PPTX or PDF, for looking at a deliverable.

DOCX and PPTX go through LibreOffice (headless, with a throwaway profile so
an open LibreOffice window is never touched) to PDF; poppler's `pdftoppm`
turns PDF pages into PNGs; Pillow tiles them into one contact sheet that
Claude (or the user) can read in a single image.

LibreOffice's rendering is close to Word's and PowerPoint's but not
identical: a preview is a check, not proof of how Office will show it.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from .env import soffice_path


class PreviewError(RuntimeError):
    pass


def to_pdf(src: Path, out_dir: Path, timeout: int = 240) -> Path:
    """Convert a DOCX/PPTX to PDF in out_dir with LibreOffice. A PDF is copied."""
    src = Path(src)
    out_dir.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".pdf":
        dst = out_dir / src.name
        if dst.resolve() != src.resolve():
            shutil.copyfile(src, dst)
        return dst
    soffice = soffice_path()
    if not soffice:
        raise PreviewError("LibreOffice (soffice) is not installed; `gv.py doctor` says how to add it")
    with tempfile.TemporaryDirectory(prefix="gv-lo-") as prof, tempfile.TemporaryDirectory(prefix="gv-lo-out-") as tmp:
        cmd = [soffice, f"-env:UserInstallation=file://{prof}", "--headless", "--norestore", "--nolockcheck",
               "--convert-to", "pdf", "--outdir", tmp, str(src)]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise PreviewError(f"LibreOffice took longer than {timeout}s converting {src.name}") from None
        made = Path(tmp) / (src.stem + ".pdf")
        if r.returncode != 0 or not made.exists():
            raise PreviewError(f"LibreOffice could not convert {src.name}: {(r.stderr or r.stdout).strip()[:300]}")
        dst = out_dir / made.name
        shutil.move(str(made), dst)
    return dst


def pages_png(pdf: Path, out_dir: Path, dpi: int = 60, first: Optional[int] = None,
              last: Optional[int] = None) -> List[Path]:
    if not shutil.which("pdftoppm"):
        raise PreviewError("pdftoppm (poppler) is not installed")
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("page-*.png"):
        old.unlink()
    cmd = ["pdftoppm", "-png", "-r", str(dpi)]
    if first:
        cmd += ["-f", str(first)]
    if last:
        cmd += ["-l", str(last)]
    subprocess.run(cmd + [str(pdf), str(out_dir / "page")], check=True, capture_output=True, timeout=180)
    return sorted(out_dir.glob("page-*.png"), key=lambda p: int(p.stem.split("-")[-1]))


def contact_sheet(pngs: List[Path], out: Path, cols: int = 4, thumb_w: int = 420, label: bool = True) -> Path:
    from PIL import Image, ImageDraw

    if not pngs:
        raise PreviewError("no pages to tile")
    thumbs = []
    for p in pngs:
        with Image.open(p) as im:
            im = im.convert("RGB")
            h = int(im.height * thumb_w / im.width)
            thumbs.append(im.resize((thumb_w, h)))
    cols = max(1, min(cols, len(thumbs)))
    rows = (len(thumbs) + cols - 1) // cols
    cell_h = max(t.height for t in thumbs) + (22 if label else 0)
    gap = 14
    sheet = Image.new("RGB", (cols * thumb_w + (cols + 1) * gap, rows * cell_h + (rows + 1) * gap), (225, 225, 225))
    dr = ImageDraw.Draw(sheet)
    for i, t in enumerate(thumbs):
        x = gap + (i % cols) * (thumb_w + gap)
        y = gap + (i // cols) * (cell_h + gap)
        sheet.paste(t, (x, y))
        dr.rectangle([x - 1, y - 1, x + t.width, y + t.height], outline=(150, 150, 150))
        if label:
            dr.text((x + 4, y + t.height + 5), f"page {i + 1}", fill=(60, 60, 60))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG")
    return out


def preview(src: Path, out_dir: Path, dpi: int = 60, cols: int = 4, max_pages: int = 24) -> Dict[str, Any]:
    from pypdf import PdfReader

    pdf = to_pdf(Path(src), out_dir)
    n = len(PdfReader(str(pdf)).pages)
    pngs = pages_png(pdf, out_dir, dpi=dpi, last=min(n, max_pages))
    sheet = contact_sheet(pngs, out_dir / "sheet.png", cols=cols)
    return {"pdf": pdf, "pages": n, "images": pngs, "sheet": sheet, "truncated": n > max_pages}
