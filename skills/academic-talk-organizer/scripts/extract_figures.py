#!/usr/bin/env python3
"""High-DPI figure, diagram, table-image, and equation extractor for academic-talk-organizer.

Zero NumPy dependency (uses PyMuPDF + Pillow).
Supports:
  1. --auto-from-inspect <inspection_report.json>:
     Caption-guided region crop above/below each discovered figure caption, with automatic
     whitespace margin trimming and semantic asset_kind / attribution metadata.
  2. --spec <assets_spec.json>:
     Explicit crop specification (bbox_norm: [x0, y0, x1, y1] or embedded image xref).

Outputs:
  - <out_dir>/<asset_id>.png
  - <out_dir>/assets_manifest.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import import_pymupdf, load_json, save_json


def _trim_white_border_pillow(img: Any, threshold: int = 248, pad_px: int = 8) -> Any:
    """Trim uniform near-white border around a cropped figure using pure Pillow (zero NumPy)."""
    from PIL import Image, ImageChops  # type: ignore

    rgb = img.convert("RGB")
    bg = Image.new("RGB", rgb.size, (255, 255, 255))
    diff = ImageChops.difference(rgb, bg)
    # Threshold near-white pixels to 0
    gray = diff.convert("L").point(lambda v: 255 if v > (255 - threshold) else 0)
    bbox = gray.getbbox()
    if not bbox:
        return img
    x0, y0, x1, y1 = bbox
    x0 = max(0, x0 - pad_px)
    y0 = max(0, y0 - pad_px)
    x1 = min(rgb.width, x1 + pad_px)
    y1 = min(rgb.height, y1 + pad_px)
    if (x1 - x0) < 24 or (y1 - y0) < 24:
        return img
    return img.crop((x0, y0, x1, y1))


def _sanitize_asset_id(raw: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", raw.strip()).strip("_").lower()
    return s or "asset"


def _infer_figure_bbox_from_page(
    page: Any,
    caption_bbox_norm: Optional[List[float]],
) -> List[float]:
    """Estimate normalized [x0, y0, x1, y1] visual bounding box near a figure caption."""
    pw = float(page.rect.width or 1.0)
    ph = float(page.rect.height or 1.0)

    # Collect visual rects (embedded images + vector drawings)
    vis_rects: List[Tuple[float, float, float, float]] = []
    try:
        for info in page.get_image_info(xrefs=False):
            bb = info.get("bbox")
            if bb and len(bb) == 4:
                rw, rh = bb[2] - bb[0], bb[3] - bb[1]
                if rw >= pw * 0.12 and rh >= ph * 0.06:
                    vis_rects.append((bb[0] / pw, bb[1] / ph, bb[2] / pw, bb[3] / ph))
    except Exception:
        pass

    try:
        drawings = page.get_drawings() or []
        if len(drawings) >= 6:
            # Cluster non-tiny drawing rects above caption if caption exists
            d_rects = []
            for d in drawings:
                r = d.get("rect")
                if not r:
                    continue
                if r.width < pw * 0.92 and r.height < ph * 0.85 and (r.width > 6 or r.height > 6):
                    d_rects.append((r.x0 / pw, r.y0 / ph, r.x1 / pw, r.y1 / ph))
            if d_rects:
                if caption_bbox_norm:
                    cy0 = caption_bbox_norm[1]
                    above = [r for r in d_rects if r[3] <= cy0 + 0.02 and r[1] >= max(0.03, cy0 - 0.55)]
                    if len(above) >= 4:
                        vis_rects.append(
                            (
                                min(r[0] for r in above),
                                min(r[1] for r in above),
                                max(r[2] for r in above),
                                max(r[3] for r in above),
                            )
                        )
    except Exception:
        pass

    if caption_bbox_norm and len(caption_bbox_norm) == 4:
        cx0, cy0, cx1, cy1 = caption_bbox_norm
        # Find best visual rect above caption (most standard academic layout)
        best = None
        best_dist = 999.0
        for r in vis_rects:
            # Overlap horizontally or center close
            if r[3] <= cy0 + 0.03:
                dist = abs(cy0 - r[3])
                if dist < best_dist and dist < 0.25:
                    best_dist = dist
                    best = r
        if best is not None:
            return [
                max(0.02, best[0] - 0.015),
                max(0.02, best[1] - 0.015),
                min(0.98, best[2] + 0.015),
                min(0.98, min(cy0 - 0.004, best[3] + 0.015)),
            ]
        # Fallback: clean box above caption
        top_y = max(0.05, cy0 - 0.36)
        if cy0 - top_y >= 0.10:
            left_x = max(0.04, min(cx0, 0.12))
            right_x = min(0.96, max(cx1, 0.88))
            return [round(left_x, 4), round(top_y, 4), round(right_x, 4), round(max(top_y + 0.08, cy0 - 0.008), 4)]

    if vis_rects:
        # Largest visual rect on page
        vis_rects.sort(key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), reverse=True)
        r = vis_rects[0]
        return [max(0.02, r[0] - 0.01), max(0.02, r[1] - 0.01), min(0.98, r[2] + 0.01), min(0.98, r[3] + 0.01)]

    # Safe mid-page fallback
    return [0.06, 0.10, 0.94, 0.52]


def crop_pdf_region(
    pdf_path: Path,
    page_num: int,
    bbox_norm: List[float],
    out_png: Path,
    dpi: int = 220,
    trim_whitespace: bool = True,
) -> Dict[str, Any]:
    """Crop a normalized [x0, y0, x1, y1] region from a PDF page and save as PNG."""
    pymupdf = import_pymupdf()
    from PIL import Image  # type: ignore

    doc = pymupdf.open(str(pdf_path))
    try:
        if page_num < 1 or page_num > len(doc):
            return {"status": "failed", "error": f"Page {page_num} out of range (1..{len(doc)})."}
        page = doc[page_num - 1]
        pw, ph = float(page.rect.width), float(page.rect.height)
        x0 = max(0.0, min(1.0, float(bbox_norm[0]))) * pw
        y0 = max(0.0, min(1.0, float(bbox_norm[1]))) * ph
        x1 = max(0.0, min(1.0, float(bbox_norm[2]))) * pw
        y1 = max(0.0, min(1.0, float(bbox_norm[3]))) * ph
        if x1 <= x0 + 4 or y1 <= y0 + 4:
            return {"status": "failed", "error": f"Degenerate crop bbox: {bbox_norm}"}
        clip = pymupdf.Rect(x0, y0, x1, y1)
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        if trim_whitespace:
            img = _trim_white_border_pillow(img)
        out_png.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_png), format="PNG")
        w, h = img.size
        warnings: List[str] = []
        if w < 240 or h < 120:
            warnings.append(f"Low extracted resolution ({w}x{h}px); consider higher DPI or native editable layout.")
        return {
            "status": "ok",
            "path": str(out_png),
            "width_px": w,
            "height_px": h,
            "aspect_ratio": round(w / max(1, h), 4),
            "bbox_norm": [round(float(v), 4) for v in bbox_norm],
            "dpi": dpi,
            "warnings": warnings,
        }
    finally:
        doc.close()


def extract_from_inspect(inspect_path: Path, out_dir: Path, dpi: int = 220) -> Dict[str, Any]:
    insp = load_json(inspect_path)
    assets: List[Dict[str, Any]] = []
    seen_ids: set = set()

    for paper in insp.get("papers", []):
        if paper.get("status") != "ok":
            continue
        pdf_path = Path(paper["path"])
        if not pdf_path.exists():
            continue
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(pdf_path))
        try:
            for item in paper.get("figure_table_catalog", []):
                # Skip tables by default (prefer native editable PPTX tables!) unless explicitly requested in spec
                if item.get("kind") in ("Table", "Supp. Table") or item.get("inferred_from_reference"):
                    continue
                pno = int(item.get("page", 1))
                if pno < 1 or pno > len(doc):
                    continue
                base_id = _sanitize_asset_id(f"{pdf_path.stem}_{item['canonical']}")
                asset_id = base_id
                n = 2
                while asset_id in seen_ids:
                    asset_id = f"{base_id}_{n}"
                    n += 1
                seen_ids.add(asset_id)

                bbox_norm = _infer_figure_bbox_from_page(doc[pno - 1], item.get("caption_bbox_norm"))
                out_png = out_dir / f"{asset_id}.png"
                res = crop_pdf_region(pdf_path, pno, bbox_norm, out_png, dpi=dpi)
                assets.append(
                    {
                        "asset_id": asset_id,
                        "label": item["canonical"],
                        "source_pdf": str(pdf_path),
                        "page": pno,
                        "caption": item.get("caption", ""),
                        "asset_kind": item.get("likely_asset_kind", "experimental_plot"),
                        "attribution": item.get("likely_attribution", "this_paper"),
                        **res,
                    }
                )
        finally:
            doc.close()

    manifest = {
        "schema_version": "2.0",
        "mode": "auto_from_inspect",
        "out_dir": str(out_dir),
        "asset_count": len(assets),
        "assets": assets,
    }
    save_json(out_dir / "assets_manifest.json", manifest)
    return manifest


def extract_from_spec(spec_path: Path, out_dir: Path, default_dpi: int = 220) -> Dict[str, Any]:
    spec = load_json(spec_path)
    default_pdf = spec.get("pdf")
    assets: List[Dict[str, Any]] = []

    for item in spec.get("assets", []):
        asset_id = _sanitize_asset_id(item.get("asset_id") or item.get("label") or f"asset_{len(assets)+1}")
        pdf_path = Path(item.get("source_pdf") or default_pdf or "")
        page_num = int(item.get("page", 1))
        dpi = int(item.get("dpi", default_dpi))
        bbox_norm = item.get("bbox_norm")
        out_png = out_dir / f"{asset_id}.png"

        if not pdf_path.exists():
            res = {"status": "failed", "error": f"Source PDF not found: {pdf_path}"}
        elif bbox_norm and len(bbox_norm) == 4:
            res = crop_pdf_region(
                pdf_path,
                page_num,
                bbox_norm,
                out_png,
                dpi=dpi,
                trim_whitespace=bool(item.get("trim_whitespace", True)),
            )
        else:
            res = {"status": "failed", "error": "Missing bbox_norm [x0, y0, x1, y1] in spec item."}

        assets.append(
            {
                "asset_id": asset_id,
                "label": item.get("label", asset_id),
                "source_pdf": str(pdf_path),
                "page": page_num,
                "caption": item.get("caption", ""),
                "asset_kind": item.get("asset_kind", "experimental_plot"),
                "attribution": item.get("attribution", "this_paper"),
                **res,
            }
        )

    manifest = {
        "schema_version": "2.0",
        "mode": "explicit_spec",
        "out_dir": str(out_dir),
        "asset_count": len(assets),
        "assets": assets,
    }
    save_json(out_dir / "assets_manifest.json", manifest)
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract tagged high-DPI figures/equations from PDFs.")
    ap.add_argument("--auto-from-inspect", type=str, default=None, help="Path to inspection_report.json")
    ap.add_argument("--spec", type=str, default=None, help="Path to explicit assets_spec.json")
    ap.add_argument("--out-dir", type=str, required=True, help="Output directory for PNG assets & manifest")
    ap.add_argument("--dpi", type=int, default=220, help="Render DPI (use >= 260 for equations)")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.spec:
        manifest = extract_from_spec(Path(args.spec), out_dir, default_dpi=args.dpi)
    elif args.auto_from_inspect:
        manifest = extract_from_inspect(Path(args.auto_from_inspect), out_dir, dpi=args.dpi)
    else:
        print(json.dumps({"status": "error", "error": "Provide either --auto-from-inspect or --spec."}))
        return 2

    print(
        json.dumps(
            {
                "status": "ok",
                "manifest_path": str(out_dir / "assets_manifest.json"),
                "asset_count": manifest["asset_count"],
                "ok_count": sum(1 for a in manifest["assets"] if a.get("status") == "ok"),
                "failed_count": sum(1 for a in manifest["assets"] if a.get("status") != "ok"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
