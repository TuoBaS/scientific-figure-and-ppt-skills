#!/usr/bin/env python3
"""Extract high-DPI figure, table, and equation assets from a research paper PDF.

Supports two workflows (can be combined):
  1. Spec-driven extraction (--spec assets_spec.json):
     Crops exact bbox_norm / bbox_pt regions, extracts embedded image by xref,
     or auto-crops near a specified figure/table caption.
  2. Automatic catalog-driven extraction (--auto-from-inspect inspection_report.json):
     Uses the figure_table_catalog and embedded image/vector geometry to crop
     each figure cleanly with whitespace trimming and semantic tagging.

Emits assets_manifest.json documenting source_page, canonical label, asset_kind
(experimental_plot vs schematic_diagram vs table_image vs equation_image),
attribution (this_paper vs prior_work), caption, bbox, pixel size, and warnings.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    detect_cli_tools,
    detect_python_packages,
    import_pymupdf,
    load_json,
    normalize_citation_label,
    save_json,
)

VALID_ASSET_KINDS = {
    "experimental_plot",
    "schematic_diagram",
    "table_image",
    "equation_image",
    "microscopy_or_photo",
    "mixed_schematic_and_data",
    "other",
}


def _slugify(text: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", text.strip().lower()).strip("_")
    return s or "asset"


def _trim_whitespace_pil(img_path: Path, pad_px: int = 12, bg_threshold: int = 246) -> Tuple[int, int]:
    """Trim uniform near-white border around a cropped PNG using Pillow (no NumPy needed)."""
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return (0, 0)

    try:
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            # Build binary mask of non-white pixels via fast point() LUT
            gray = rgb.convert("L")
            mask = gray.point(lambda p: 255 if p < bg_threshold else 0)
            bbox = mask.getbbox()
            if not bbox:
                return (w, h)
            x0, y0, x1, y1 = bbox
            x0 = max(0, x0 - pad_px)
            y0 = max(0, y0 - pad_px)
            x1 = min(w, x1 + pad_px)
            y1 = min(h, y1 + pad_px)
            # Only crop if it removes meaningful margin and keeps valid content
            if (x1 - x0) >= 40 and (y1 - y0) >= 30 and ((x1 - x0) < w - 4 or (y1 - y0) < h - 4):
                cropped = rgb.crop((x0, y0, x1, y1))
                cropped.save(img_path)
                return cropped.size
            return (w, h)
    except Exception:
        return (0, 0)


def _get_png_dimensions(img_path: Path) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(img_path) as im:
            return im.size
    except Exception:
        # Minimal PNG IHDR reader fallback (pure stdlib)
        try:
            with img_path.open("rb") as f:
                hdr = f.read(24)
            if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n":
                w = int.from_bytes(hdr[16:20], "big")
                h = int.from_bytes(hdr[20:24], "big")
                return (w, h)
        except Exception:
            pass
    return (0, 0)


def _estimate_auto_bbox_pymupdf(
    page: Any,
    caption_bbox_pt: Optional[List[float]],
    is_table: bool = False,
) -> Optional[List[float]]:
    """Estimate a tight visual bounding box in PDF points near a figure/table caption."""
    rect = page.rect
    pw, ph = float(rect.width), float(rect.height)

    # Collect visual primitives (embedded images + non-tiny vector drawings)
    visual_rects: List[Tuple[float, float, float, float]] = []
    try:
        for img in page.get_images(full=True):
            xref = img[0]
            for r in page.get_image_rects(xref):
                if r.width >= 30 and r.height >= 25:
                    visual_rects.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    except Exception:
        pass

    try:
        for d in page.get_drawings():
            r = d.get("rect")
            if r is None:
                continue
            w = float(r.x1 - r.x0)
            h = float(r.y1 - r.y0)
            # Skip full-page frames or hair-thin single page-wide rules
            if w > pw * 0.96 and h > ph * 0.92:
                continue
            if w >= 6 or h >= 6:
                visual_rects.append((float(r.x0), float(r.y0), float(r.x1), float(r.y1)))
    except Exception:
        pass

    if not caption_bbox_pt or len(caption_bbox_pt) != 4:
        # Fallback: union of all embedded images if any
        if visual_rects:
            x0 = max(0.0, min(r[0] for r in visual_rects) - 8.0)
            y0 = max(0.0, min(r[1] for r in visual_rects) - 8.0)
            x1 = min(pw, max(r[2] for r in visual_rects) + 8.0)
            y1 = min(ph, max(r[3] for r in visual_rects) + 8.0)
            return [x0, y0, x1, y1]
        return None

    cx0, cy0, cx1, cy1 = [float(v) for v in caption_bbox_pt]
    cap_center_x = 0.5 * (cx0 + cx1)
    is_two_col_caption = (cx1 - cx0) < pw * 0.52

    # Horizontal search band matching caption column (or full page for spanning caption)
    if is_two_col_caption:
        col_x0 = 0.0 if cap_center_x < pw * 0.5 else pw * 0.48
        col_x1 = pw * 0.52 if cap_center_x < pw * 0.5 else pw
    else:
        col_x0, col_x1 = 0.0, pw

    # Find text blocks that bound the figure region away from body paragraphs
    text_blocks = page.get_text("blocks") or []

    if not is_table:
        # Figures normally sit ABOVE their caption
        upper_bound = ph * 0.04
        # Look for substantial body-text paragraphs above caption that sit above the figure
        cand_visuals = [
            r
            for r in visual_rects
            if r[3] <= cy0 + 8.0
            and r[1] >= ph * 0.02
            and r[2] >= col_x0 + 5.0
            and r[0] <= col_x1 - 5.0
            and (cy0 - r[3]) < ph * 0.55
        ]
        if cand_visuals:
            # Keep visuals in the vertical cluster nearest to the caption
            vx0 = max(col_x0, min(r[0] for r in cand_visuals) - 18.0)
            vy0 = max(ph * 0.02, min(r[1] for r in cand_visuals) - 14.0)
            vx1 = min(col_x1, max(r[2] for r in cand_visuals) + 18.0)
            vy1 = min(cy0 - 2.0, max(r[3] for r in cand_visuals) + 14.0)
            if vy1 <= vy0 + 25.0:
                vy1 = cy0 - 2.0
            # Expand horizontally if axis labels sit slightly outside drawing rects
            for b in text_blocks:
                if len(b) >= 5 and isinstance(b[4], str) and len(b[4].strip()) <= 60:
                    bx0, by0, bx1, by1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
                    if by0 >= vy0 - 16.0 and by1 <= cy0 + 2.0 and bx0 >= vx0 - 36.0 and bx1 <= vx1 + 36.0:
                        vx0 = min(vx0, bx0 - 4.0)
                        vy0 = min(vy0, by0 - 4.0)
                        vx1 = max(vx1, bx1 + 4.0)
                        vy1 = max(vy1, min(cy0 - 1.0, by1 + 4.0))
            return [max(0.0, vx0), max(0.0, vy0), min(pw, vx1), min(ph, vy1)]

        # No vector/image hits found -> take clean band above caption down to cy0
        y_top = max(upper_bound, cy0 - ph * 0.34)
        return [max(0.0, col_x0 + 18.0), y_top, min(pw, col_x1 - 18.0), max(y_top + 40.0, cy0 - 2.0)]

    # Tables normally sit BELOW their caption
    cand_visuals = [
        r
        for r in visual_rects
        if r[1] >= cy1 - 6.0
        and r[3] <= ph * 0.96
        and r[2] >= col_x0 + 5.0
        and r[0] <= col_x1 - 5.0
        and (r[1] - cy1) < ph * 0.45
    ]
    if cand_visuals:
        vx0 = max(col_x0, min(r[0] for r in cand_visuals) - 12.0)
        vy0 = max(cy1 - 2.0, min(r[1] for r in cand_visuals) - 8.0)
        vx1 = min(col_x1, max(r[2] for r in cand_visuals) + 12.0)
        vy1 = min(ph * 0.96, max(r[3] for r in cand_visuals) + 12.0)
        if vy1 > vy0 + 25.0:
            return [max(0.0, vx0), max(0.0, vy0), min(pw, vx1), min(ph, vy1)]

    y_bot = min(ph * 0.95, cy1 + ph * 0.28)
    return [max(0.0, col_x0 + 18.0), cy1 + 1.0, min(pw, col_x1 - 18.0), max(cy1 + 40.0, y_bot)]


def _crop_via_pdftoppm_pil(
    pdf_path: Path,
    page_num: int,
    bbox_norm: List[float],
    out_png: Path,
    dpi: int,
    pdftoppm_bin: str,
) -> bool:
    """Fallback cropper when PyMuPDF is unavailable: pdftoppm single page + PIL crop."""
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return False

    with tempfile.TemporaryDirectory() as tmpdir:
        prefix = Path(tmpdir) / "pg"
        proc = subprocess.run(
            [
                pdftoppm_bin,
                "-png",
                "-r",
                str(dpi),
                "-f",
                str(page_num),
                "-l",
                str(page_num),
                str(pdf_path),
                str(prefix),
            ],
            capture_output=True,
            check=False,
            timeout=45,
        )
        if proc.returncode != 0:
            return False
        imgs = sorted(Path(tmpdir).glob("pg-*.png"))
        if not imgs:
            return False
        with Image.open(imgs[0]) as im:
            w, h = im.size
            x0 = max(0, int(round(bbox_norm[0] * w)))
            y0 = max(0, int(round(bbox_norm[1] * h)))
            x1 = min(w, int(round(bbox_norm[2] * w)))
            y1 = min(h, int(round(bbox_norm[3] * h)))
            if x1 <= x0 + 10 or y1 <= y0 + 10:
                return False
            im.crop((x0, y0, x1, y1)).save(out_png)
            return True


def extract_assets(
    pdf_path: Path,
    specs: List[Dict[str, Any]],
    out_dir: Path,
    dpi: int = 220,
    trim_whitespace: bool = True,
) -> Dict[str, Any]:
    """Execute asset extraction for a list of asset specification dicts."""
    out_dir.mkdir(parents=True, exist_ok=True)
    py_pkgs = detect_python_packages()
    cli_tools = detect_cli_tools()

    manifest: Dict[str, Any] = {
        "source_pdf": str(pdf_path),
        "dpi": dpi,
        "assets": [],
        "warnings": [],
        "errors": [],
    }

    if not pdf_path.exists():
        manifest["errors"].append(f"PDF not found: {pdf_path}")
        return manifest

    fitz_doc = None
    fitz_mod = None
    if py_pkgs.get("pymupdf"):
        try:
            fitz = import_pymupdf()

            fitz_mod = fitz
            fitz_doc = fitz.open(str(pdf_path))
            if getattr(fitz_doc, "needs_pass", False) or getattr(fitz_doc, "is_encrypted", False):
                if not fitz_doc.authenticate(""):
                    manifest["errors"].append("PDF is encrypted; figures cannot be extracted.")
                    fitz_doc.close()
                    return manifest
        except Exception as exc:
            manifest["warnings"].append(f"PyMuPDF open failed ({exc}); using fallback if available.")
            fitz_doc = None

    for idx, spec in enumerate(specs, start=1):
        raw_label = str(spec.get("label") or spec.get("figure_or_table_label") or f"Asset {idx}").strip()
        asset_id = str(spec.get("asset_id") or _slugify(f"{raw_label}_p{spec.get('page', idx)}")).strip()
        page_num = int(spec.get("page") or spec.get("source_page") or 1)
        asset_kind = str(spec.get("asset_kind") or "other").strip()
        if asset_kind not in VALID_ASSET_KINDS:
            asset_kind = "other"
        attribution = str(spec.get("attribution") or "this_paper").strip()
        caption = str(spec.get("caption") or "").strip()
        conditions = str(spec.get("conditions") or "").strip()

        # Canonicalize label if it looks like Fig./Table/Eq.
        m_lbl = re.match(
            r"^\s*(Extended\s+Data\s+Figs?\.?|Supplementary\s+Figs?\.?|Supplementary\s+Tables?|Figures?|Figs?\.?|Tables?|Tabs?\.?|Equations?|Eqs?\.?|附图|附表|图|表|公式)\s*\(?([SA]?\d+(?:[a-zA-Z]|\.\d+)?)\)?",
            raw_label,
            re.IGNORECASE,
        )
        canonical_label = (
            normalize_citation_label(m_lbl.group(1), m_lbl.group(2))["canonical"] if m_lbl else raw_label
        )

        out_png = out_dir / f"{asset_id}.png"
        entry: Dict[str, Any] = {
            "asset_id": asset_id,
            "path": str(out_png),
            "source_page": page_num,
            "figure_or_table_label": raw_label,
            "canonical_label": canonical_label,
            "asset_kind": asset_kind,
            "attribution": attribution,
            "caption": caption,
            "conditions": conditions,
            "bbox_norm": spec.get("bbox_norm"),
            "bbox_pt": spec.get("bbox_pt"),
            "pixel_width": 0,
            "pixel_height": 0,
            "aspect_ratio": None,
            "extraction_mode": None,
            "status": "failed",
            "warnings": [],
        }

        extracted = False

        if fitz_doc is not None and fitz_mod is not None:
            if page_num < 1 or page_num > len(fitz_doc):
                entry["warnings"].append(f"Requested page {page_num} out of bounds (1..{len(fitz_doc)}).")
                manifest["assets"].append(entry)
                continue

            page = fitz_doc[page_num - 1]
            pw, ph = float(page.rect.width), float(page.rect.height)

            # Mode A: Direct embedded raster extraction by xref
            if spec.get("xref") is not None:
                try:
                    raw_img = fitz_doc.extract_image(int(spec["xref"]))
                    if raw_img and raw_img.get("image"):
                        ext = raw_img.get("ext", "png")
                        if ext.lower() == "png":
                            out_png.write_bytes(raw_img["image"])
                        else:
                            from PIL import Image  # type: ignore
                            import io

                            with Image.open(io.BytesIO(raw_img["image"])) as im:
                                im.convert("RGB").save(out_png)
                        entry["extraction_mode"] = f"embedded_xref_{spec['xref']}"
                        extracted = True
                except Exception as exc:
                    entry["warnings"].append(f"Direct xref extraction failed ({exc}); falling back to page crop.")

            # Mode B: Page region crop (explicit bbox_pt, explicit bbox_norm, or auto_near_caption)
            if not extracted:
                crop_pt: Optional[List[float]] = None
                if spec.get("bbox_pt") and len(spec["bbox_pt"]) == 4:
                    crop_pt = [float(v) for v in spec["bbox_pt"]]
                    entry["extraction_mode"] = "bbox_pt_crop"
                elif spec.get("bbox_norm") and len(spec["bbox_norm"]) == 4:
                    bn = [float(v) for v in spec["bbox_norm"]]
                    crop_pt = [bn[0] * pw, bn[1] * ph, bn[2] * pw, bn[3] * ph]
                    entry["extraction_mode"] = "bbox_norm_crop"
                else:
                    is_table = "table" in asset_kind or "Table" in canonical_label
                    cap_pt = spec.get("caption_bbox_pt")
                    if not cap_pt and spec.get("caption_bbox_norm") and len(spec["caption_bbox_norm"]) == 4:
                        cbn = [float(v) for v in spec["caption_bbox_norm"]]
                        cap_pt = [cbn[0] * pw, cbn[1] * ph, cbn[2] * pw, cbn[3] * ph]
                    crop_pt = _estimate_auto_bbox_pymupdf(page, cap_pt, is_table=is_table)
                    entry["extraction_mode"] = "auto_caption_guided_crop"

                if crop_pt:
                    x0 = max(0.0, min(pw - 2.0, crop_pt[0]))
                    y0 = max(0.0, min(ph - 2.0, crop_pt[1]))
                    x1 = max(x0 + 2.0, min(pw, crop_pt[2]))
                    y1 = max(y0 + 2.0, min(ph, crop_pt[3]))
                    clip = fitz_mod.Rect(x0, y0, x1, y1)
                    try:
                        pix = page.get_pixmap(clip=clip, dpi=dpi, alpha=False)
                        pix.save(str(out_png))
                        entry["bbox_pt"] = [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)]
                        entry["bbox_norm"] = [
                            round(x0 / max(pw, 1.0), 4),
                            round(y0 / max(ph, 1.0), 4),
                            round(x1 / max(pw, 1.0), 4),
                            round(y1 / max(ph, 1.0), 4),
                        ]
                        extracted = True
                    except Exception as exc:
                        entry["warnings"].append(f"PyMuPDF crop failed: {exc}")
                else:
                    entry["warnings"].append("Could not determine valid crop bounding box.")

        # Fallback: pdftoppm + PIL if PyMuPDF was unavailable and bbox_norm provided
        if not extracted and cli_tools.get("pdftoppm") and spec.get("bbox_norm"):
            ok = _crop_via_pdftoppm_pil(
                pdf_path=pdf_path,
                page_num=page_num,
                bbox_norm=[float(v) for v in spec["bbox_norm"]],
                out_png=out_png,
                dpi=dpi,
                pdftoppm_bin=cli_tools["pdftoppm"],  # type: ignore[arg-type]
            )
            if ok:
                entry["extraction_mode"] = "pdftoppm_pil_crop"
                extracted = True

        if extracted and out_png.exists():
            if trim_whitespace and spec.get("trim_whitespace", True):
                _trim_whitespace_pil(out_png)
            w_px, h_px = _get_png_dimensions(out_png)
            entry["pixel_width"] = w_px
            entry["pixel_height"] = h_px
            if w_px > 0 and h_px > 0:
                entry["aspect_ratio"] = round(w_px / h_px, 4)
                if max(w_px, h_px) < 150:
                    entry["warnings"].append(
                        f"Low-resolution extracted image ({w_px}x{h_px}px); consider cropping at higher DPI or refining bbox."
                    )
            entry["status"] = "ok"
        else:
            entry["path"] = None
            entry["warnings"].append("Asset extraction failed; record limitation or refine bbox_norm.")

        manifest["assets"].append(entry)

    if fitz_doc is not None:
        try:
            fitz_doc.close()
        except Exception:
            pass

    save_json(out_dir / "assets_manifest.json", manifest)
    return manifest


def build_specs_from_inspection(inspect_report_path: Path, include_tables: bool = False) -> Tuple[Optional[Path], List[Dict[str, Any]]]:
    """Build automatic extraction specs from inspection_report.json's figure_table_catalog."""
    rep = load_json(inspect_report_path)
    papers = rep.get("papers", [])
    if not papers:
        return None, []
    p0 = papers[0]
    pdf_path = Path(p0["path"])
    specs: List[Dict[str, Any]] = []
    for item in p0.get("figure_table_catalog", []):
        kind = item.get("suggested_asset_kind", "other")
        if kind == "table" and not include_tables:
            # Prefer native editable PowerPoint tables over rasterized table screenshots unless explicitly requested
            continue
        asset_kind = "table_image" if kind == "table" else (kind if kind in VALID_ASSET_KINDS else "other")
        specs.append(
            {
                "asset_id": _slugify(item["canonical_label"]),
                "page": item["page"],
                "label": item["canonical_label"],
                "asset_kind": asset_kind,
                "attribution": item.get("suggested_attribution", "this_paper"),
                "caption": item.get("caption", ""),
                "caption_bbox_pt": item.get("caption_bbox_pt"),
                "caption_bbox_norm": item.get("caption_bbox_norm"),
            }
        )
    return pdf_path, specs


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract tagged high-DPI figures/tables/equations from a PDF for academic slide decks."
    )
    parser.add_argument("--pdf", type=str, default=None, help="Path to source paper PDF.")
    parser.add_argument("--spec", type=str, default=None, help="JSON file specifying asset crops/xrefs and semantic tags.")
    parser.add_argument(
        "--auto-from-inspect",
        type=str,
        default=None,
        help="Path to inspection_report.json to auto-crop cataloged figures.",
    )
    parser.add_argument(
        "--include-tables",
        action="store_true",
        help="In --auto-from-inspect mode, also crop table images (default prefers native editable PPTX tables).",
    )
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for extracted PNGs and assets_manifest.json.")
    parser.add_argument("--dpi", type=int, default=220, help="Render DPI for cropped assets (default: 220).")
    parser.add_argument("--no-trim", action="store_true", help="Disable automatic white-border trimming.")
    args = parser.parse_args()

    pdf_path = Path(args.pdf) if args.pdf else None
    specs: List[Dict[str, Any]] = []

    if args.auto_from_inspect:
        auto_pdf, auto_specs = build_specs_from_inspection(
            Path(args.auto_from_inspect), include_tables=args.include_tables
        )
        if not pdf_path:
            pdf_path = auto_pdf
        specs.extend(auto_specs)

    if args.spec:
        raw_spec = load_json(args.spec)
        spec_list = raw_spec.get("assets", []) if isinstance(raw_spec, dict) else raw_spec
        if isinstance(raw_spec, dict) and raw_spec.get("source_pdf") and not pdf_path:
            pdf_path = Path(raw_spec["source_pdf"])
        # Spec entries override auto entries with same asset_id
        by_id = {s["asset_id"]: s for s in specs if "asset_id" in s}
        for s in spec_list:
            aid = s.get("asset_id") or _slugify(str(s.get("label", f"asset_{len(by_id)+1}")))
            s["asset_id"] = aid
            by_id[aid] = s
        specs = list(by_id.values())

    if not pdf_path:
        print("[extract_figures] ERROR: Must provide --pdf or --auto-from-inspect.", file=sys.stderr)
        return 2

    manifest = extract_assets(
        pdf_path=pdf_path,
        specs=specs,
        out_dir=Path(args.out_dir),
        dpi=args.dpi,
        trim_whitespace=not args.no_trim,
    )
    ok_count = sum(1 for a in manifest["assets"] if a["status"] == "ok")
    print(
        f"[extract_figures] Extracted {ok_count}/{len(manifest['assets'])} assets -> {Path(args.out_dir) / 'assets_manifest.json'}"
    )
    for a in manifest["assets"]:
        print(
            f"  - {a['asset_id']} ({a['canonical_label']}, {a['asset_kind']}, p.{a['source_page']}): "
            f"{a['status']} {a['pixel_width']}x{a['pixel_height']}px [{a['extraction_mode']}]"
        )
    return 0 if not manifest["errors"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
