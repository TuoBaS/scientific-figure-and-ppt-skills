#!/usr/bin/env python3
"""High-DPI Scientific Figure, Table & Equation Extractor from Source PDFs.

Supports:
  1. Caption-guided automatic crop (--auto-from-inspect inspection_report.json)
  2. Explicit normalized bounding box or embedded image extraction (--spec assets_spec.json)

Zero NumPy dependency — uses PyMuPDF + pure Pillow whitespace auto-trimming.
Outputs:
  - <out-dir>/<asset_id>.png
  - <out-dir>/assets_manifest.json
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import import_pymupdf, load_json, save_json


def _infer_asset_kind(label: str, caption: str) -> str:
    low = f"{label} {caption}".lower()
    if any(k in low for k in ("table", "tab.", "表")):
        return "table_image"
    if any(k in low for k in ("eq.", "equation", "公式")):
        return "equation_image"
    if any(k in low for k in ("overview", "architecture", "pipeline", "framework", "workflow", "schematic", "illustration", "diagram", "架构", "流程", "示意")):
        return "schematic_diagram"
    if any(k in low for k in ("microscopy", "sem ", "tem ", "afm ", "stained", "photograph", "电镜", "显微")):
        return "microscopy_or_photo"
    return "experimental_plot"


def _infer_attribution(caption: str) -> str:
    low = (caption or "").lower()
    if any(k in low for k in ("adapted from", "modified from", "reproduced from", "改编自")):
        return "adapted_from_prior_work"
    if any(k in low for k in ("prior work", "previous study", "taken from", "引自")):
        return "prior_work"
    return "this_paper"


def _trim_white_border_pil(img: Any, pad_px: int = 8, white_thresh: int = 246) -> Any:
    """Pure-Pillow whitespace crop that preserves subtle axis labels and borders."""
    try:
        rgb = img.convert("RGB")
        w, h = rgb.size
        if w < 16 or h < 16:
            return img
        # Downsampled fast scan if large, then refine at full res
        gray = rgb.convert("L")
        # Build mask: non-white -> 255, white -> 0
        mask = gray.point(lambda p: 255 if p < white_thresh else 0)
        bbox = mask.getbbox()
        if not bbox:
            return img
        x0 = max(0, bbox[0] - pad_px)
        y0 = max(0, bbox[1] - pad_px)
        x1 = min(w, bbox[2] + pad_px)
        y1 = min(h, bbox[3] + pad_px)
        if (x1 - x0) < 20 or (y1 - y0) < 20:
            return img
        return img.crop((x0, y0, x1, y1))
    except Exception:
        return img


def _guess_figure_bbox_for_caption(page: Any, cap_bbox_norm: Optional[List[float]], kind: str) -> List[float]:
    """Locate figure graphic region above (or below for tables) a detected caption bbox."""
    pw, ph = float(page.rect.width) or 1.0, float(page.rect.height) or 1.0
    if not cap_bbox_norm or len(cap_bbox_norm) != 4:
        return [0.06, 0.10, 0.94, 0.56]

    cx0, cy0, cx1, cy1 = [float(v) for v in cap_bbox_norm]

    # Collect visual bounding rects (embedded images + non-trivial vector drawings)
    visual_rects: List[Tuple[float, float, float, float]] = []
    try:
        for img_info in page.get_image_info(xrefs=True):
            b = img_info.get("bbox")
            if b and len(b) == 4:
                r = (b[0] / pw, b[1] / ph, b[2] / pw, b[3] / ph)
                if (r[2] - r[0]) >= 0.08 and (r[3] - r[1]) >= 0.05:
                    visual_rects.append(r)
    except Exception:
        pass
    try:
        for drw in page.get_drawings():
            rect = drw.get("rect")
            if rect:
                r = (rect.x0 / pw, rect.y0 / ph, rect.x1 / pw, rect.y1 / ph)
                if (r[2] - r[0]) >= 0.08 and (r[3] - r[1]) >= 0.04 and (r[3] - r[1]) <= 0.78:
                    visual_rects.append(r)
    except Exception:
        pass

    # Look above caption for figures, below caption for tables (falling back to opposite side)
    above = [r for r in visual_rects if r[3] <= cy0 + 0.03 and r[1] >= max(0.03, cy0 - 0.52)]
    below = [r for r in visual_rects if r[1] >= cy1 - 0.03 and r[3] <= min(0.97, cy1 + 0.52)]

    chosen = below if (kind == "table" and below) else (above if above else below)
    if chosen:
        x0 = max(0.03, min(r[0] for r in chosen) - 0.015)
        y0 = max(0.03, min(r[1] for r in chosen) - 0.015)
        x1 = min(0.97, max(r[2] for r in chosen) + 0.015)
        y1 = min(0.97, max(r[3] for r in chosen) + 0.015)
        if (x1 - x0) >= 0.14 and (y1 - y0) >= 0.08:
            return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]

    # Geometric heuristic fallback relative to caption
    if kind == "table":
        y0 = min(0.92, cy1 + 0.005)
        y1 = min(0.95, y0 + 0.30)
    else:
        y1 = max(0.08, cy0 - 0.005)
        y0 = max(0.05, y1 - 0.36)
    x0 = max(0.05, min(cx0, 0.10))
    x1 = min(0.95, max(cx1, 0.90))
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def _render_crop(
    doc: Any,
    page_num: int,
    bbox_norm: List[float],
    out_path: Path,
    dpi: int = 220,
    trim_white: bool = True,
) -> Dict[str, Any]:
    if page_num < 1 or page_num > len(doc):
        return {"status": "failed", "error": f"Page {page_num} out of PDF range 1..{len(doc)}."}
    page = doc[page_num - 1]
    pw, ph = float(page.rect.width), float(page.rect.height)
    x0, y0, x1, y1 = [max(0.0, min(1.0, float(v))) for v in bbox_norm]
    if x1 <= x0 + 0.01 or y1 <= y0 + 0.01:
        return {"status": "failed", "error": f"Invalid degenerate bbox_norm: {bbox_norm}"}

    fitz = import_pymupdf()
    clip = fitz.Rect(x0 * pw, y0 * ph, x1 * pw, y1 * ph)
    pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image  # type: ignore

        im = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        if trim_white:
            im = _trim_white_border_pil(im)
        im.save(str(out_path), format="PNG")
        w, h = im.size
    except Exception:
        pix.save(str(out_path))
        w, h = pix.width, pix.height

    return {
        "status": "ok",
        "path": str(out_path),
        "width_px": int(w),
        "height_px": int(h),
        "aspect_ratio": round(w / max(h, 1), 4),
    }


def _slug_id(raw: str, idx: int) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", (raw or "").strip().lower()).strip("_")
    return s or f"asset_{idx:02d}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract tagged high-DPI figures/equations/tables from source PDFs.")
    parser.add_argument("--auto-from-inspect", type=str, default=None, help="Path to inspection_report.json for auto caption-guided extraction.")
    parser.add_argument("--spec", type=str, default=None, help="Path to explicit assets_spec.json.")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for cropped PNGs and assets_manifest.json.")
    parser.add_argument("--dpi", type=int, default=220, help="Crop DPI (default: 220; use >=260 for equations).")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    fitz = import_pymupdf()
    assets: List[Dict[str, Any]] = []
    open_docs: Dict[str, Any] = {}

    def _get_doc(pdf_p: str) -> Optional[Any]:
        if pdf_p not in open_docs:
            p = Path(pdf_p)
            if not p.exists():
                return None
            open_docs[pdf_p] = fitz.open(str(p))
        return open_docs[pdf_p]

    try:
        if args.spec:
            spec = load_json(args.spec)
            default_pdf = spec.get("source_pdf")
            items = spec.get("assets", []) if isinstance(spec, dict) else spec
            for idx, item in enumerate(items, start=1):
                aid = item.get("id") or _slug_id(item.get("label", ""), idx)
                pdf_path = item.get("source_pdf") or default_pdf
                doc = _get_doc(pdf_path) if pdf_path else None
                if doc is None:
                    assets.append({"id": aid, "status": "failed", "error": f"PDF not found: {pdf_path}"})
                    continue
                page_num = int(item.get("page", 1))
                bbox = item.get("bbox_norm")
                dpi_use = int(item.get("dpi") or (max(args.dpi, 260) if item.get("asset_kind") == "equation_image" else args.dpi))
                out_png = out_dir / f"{aid}.png"
                res = _render_crop(doc, page_num, bbox, out_png, dpi=dpi_use, trim_white=bool(item.get("trim_white", True)))
                entry = {
                    "id": aid,
                    "label": item.get("label") or aid,
                    "caption": item.get("caption", ""),
                    "source_pdf": str(pdf_path),
                    "page": page_num,
                    "bbox_norm": bbox,
                    "asset_kind": item.get("asset_kind") or _infer_asset_kind(item.get("label", ""), item.get("caption", "")),
                    "attribution": item.get("attribution") or _infer_attribution(item.get("caption", "")),
                    **res,
                }
                assets.append(entry)

        elif args.auto_from_inspect:
            rep = load_json(args.auto_from_inspect)
            for paper in rep.get("papers", []):
                if paper.get("status") != "ok":
                    continue
                pdf_path = paper["path"]
                doc = _get_doc(pdf_path)
                if doc is None:
                    continue
                for idx, cat in enumerate(paper.get("figure_table_catalog", []), start=1):
                    # Skip table images by default only if clearly a pure text table? No, extract all figures + tables
                    label = cat.get("label", f"Fig. {idx}")
                    caption = cat.get("caption", "")
                    kind = cat.get("kind", "figure")
                    page_num = int(cat.get("page", 1))
                    if page_num < 1 or page_num > len(doc):
                        continue
                    bbox = _guess_figure_bbox_for_caption(doc[page_num - 1], cat.get("caption_bbox_norm"), kind)
                    aid = _slug_id(label, idx)
                    out_png = out_dir / f"{aid}.png"
                    res = _render_crop(doc, page_num, bbox, out_png, dpi=args.dpi, trim_white=True)
                    assets.append(
                        {
                            "id": aid,
                            "label": label,
                            "caption": caption,
                            "source_pdf": str(pdf_path),
                            "page": page_num,
                            "bbox_norm": bbox,
                            "asset_kind": _infer_asset_kind(label, caption),
                            "attribution": _infer_attribution(caption),
                            **res,
                        }
                    )
        else:
            print("[extract_figures] ERROR: provide either --auto-from-inspect or --spec.", file=sys.stderr)
            return 2
    finally:
        for d in open_docs.values():
            try:
                d.close()
            except Exception:
                pass

    manifest = {
        "schema_version": "1.0",
        "asset_count": len(assets),
        "ok_count": sum(1 for a in assets if a.get("status") == "ok"),
        "assets": assets,
    }
    manifest_path = out_dir / "assets_manifest.json"
    save_json(manifest_path, manifest)
    print(f"[extract_figures] extracted {manifest['ok_count']}/{manifest['asset_count']} assets -> {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
