#!/usr/bin/env python3
"""Figure, Equation, and Verified Data Table Extractor with Redraw-vs-Quote Gate.

Produces:
  - <out_dir>/assets_manifest.json (tagged visual assets with asset_kind, attribution,
    redraw_policy, natural dimensions, and provenance)
  - <out_dir>/data_manifest.json (verified structured numeric datasets parsed from CSV/TSV/
    JSON/Markdown tables for native editable PPTX charts & tables)

Redraw-vs-Quote Gate (core ppt-6ad93034 safeguard):
  - Figures backed by verified tabular data -> redraw_policy: "redraw_native_chart" / "redraw_native_table"
  - Raster bitmaps without raw numeric data, microscopy/photos, schematics, and unparsed plots
    -> redraw_policy: "quote_original_only" (NEVER invent or interpolate curves from bitmaps!)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    detect_python_packages,
    import_pymupdf,
    load_json,
    save_json,
    utc_now_iso,
)


def _trim_white_borders(png_path: Path, pad_px: int = 8, white_thresh: int = 246) -> Tuple[int, int]:
    """Trim uniform near-white borders around an extracted figure using pure Pillow (zero NumPy)."""
    try:
        from PIL import Image  # type: ignore

        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            gray = rgb.convert("L")
            # Pixels darker than white_thresh become 255 in mask
            mask = gray.point(lambda p: 255 if p < white_thresh else 0)
            bbox = mask.getbbox()
            if bbox:
                x0 = max(0, bbox[0] - pad_px)
                y0 = max(0, bbox[1] - pad_px)
                x1 = min(w, bbox[2] + pad_px)
                y1 = min(h, bbox[3] + pad_px)
                # Avoid pathological over-trimming to tiny specks
                if (x1 - x0) >= 24 and (y1 - y0) >= 24:
                    cropped = rgb.crop((x0, y0, x1, y1))
                    cropped.save(png_path)
                    return cropped.size
            return (w, h)
    except Exception:
        return (0, 0)


def _crop_pdf_region(
    pdf_path: Path,
    page_1based: int,
    bbox_norm: Tuple[float, float, float, float],
    out_png: Path,
    dpi: int = 220,
    trim: bool = True,
) -> Dict[str, Any]:
    """Render a normalized [x0, y0, x1, y1] region from a PDF page to PNG via PyMuPDF."""
    res: Dict[str, Any] = {
        "status": "failed",
        "width_px": 0,
        "height_px": 0,
        "aspect_ratio": None,
        "has_raster_images_in_crop": False,
        "vector_drawings_in_crop": 0,
        "error": None,
    }
    try:
        fitz = import_pymupdf()
        with fitz.open(str(pdf_path)) as doc:
            if doc.needs_pass:
                res["error"] = "PDF is encrypted."
                return res
            if page_1based < 1 or page_1based > len(doc):
                res["error"] = f"Page {page_1based} out of range (1..{len(doc)})."
                return res
            page = doc[page_1based - 1]
            pr = page.rect
            x0 = max(0.0, min(1.0, float(bbox_norm[0]))) * pr.width
            y0 = max(0.0, min(1.0, float(bbox_norm[1]))) * pr.height
            x1 = max(0.0, min(1.0, float(bbox_norm[2]))) * pr.width
            y1 = max(0.0, min(1.0, float(bbox_norm[3]))) * pr.height
            if x1 - x0 < 12 or y1 - y0 < 12:
                res["error"] = f"Degenerate crop bbox: {bbox_norm}"
                return res
            clip = fitz.Rect(x0, y0, x1, y1)

            # Inspect whether crop contains embedded raster images or vector drawings
            try:
                for img_info in page.get_image_info(xrefs=True) or []:
                    ib = img_info.get("bbox")
                    if ib and fitz.Rect(ib).intersects(clip):
                        res["has_raster_images_in_crop"] = True
                        break
            except Exception:
                pass
            try:
                drawings = page.get_drawings() or []
                vec_cnt = sum(1 for d in drawings if d.get("rect") and fitz.Rect(d["rect"]).intersects(clip))
                res["vector_drawings_in_crop"] = vec_cnt
            except Exception:
                pass

            out_png.parent.mkdir(parents=True, exist_ok=True)
            pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
            pix.save(str(out_png))
            w, h = pix.width, pix.height
            if trim:
                tw, th = _trim_white_borders(out_png)
                if tw > 0 and th > 0:
                    w, h = tw, th
            res["status"] = "ok"
            res["width_px"] = w
            res["height_px"] = h
            res["aspect_ratio"] = round(w / max(1, h), 3)
            return res
    except Exception as exc:
        res["error"] = str(exc)
        return res


def _infer_figure_bbox_from_caption(
    pdf_path: Path,
    page_1based: int,
    caption_bbox: Optional[List[float]],
    is_table: bool = False,
) -> Tuple[float, float, float, float]:
    """Estimate the visual region above (for figures) or below (for tables) a caption bbox."""
    if not caption_bbox or len(caption_bbox) != 4:
        return (0.06, 0.08, 0.94, 0.56)
    cx0, cy0, cx1, cy1 = [float(v) for v in caption_bbox]
    # Expand horizontal margins cleanly while respecting two-column layouts
    col_width = cx1 - cx0
    if col_width < 0.48:
        # Single-column figure inside 2-column paper
        x0 = max(0.03, cx0 - 0.02)
        x1 = min(0.97, cx1 + 0.02)
    else:
        x0 = max(0.04, min(cx0, 0.08))
        x1 = min(0.96, max(cx1, 0.92))

    # Try PyMuPDF visual block / drawing bounds above caption
    try:
        fitz = import_pymupdf()
        with fitz.open(str(pdf_path)) as doc:
            page = doc[page_1based - 1]
            pr = page.rect
            # Find image or drawing bboxes in the relevant half
            cand_rects = []
            for img_info in page.get_image_info() or []:
                ib = img_info.get("bbox")
                if not ib:
                    continue
                ix0, iy0, ix1, iy1 = ib[0] / pr.width, ib[1] / pr.height, ib[2] / pr.width, ib[3] / pr.height
                if (ix1 > x0 and ix0 < x1):
                    if not is_table and iy1 <= cy0 + 0.03 and (cy0 - iy0) <= 0.65:
                        cand_rects.append((ix0, iy0, ix1, iy1))
                    elif is_table and iy0 >= cy1 - 0.02 and (iy1 - cy1) <= 0.55:
                        cand_rects.append((ix0, iy0, ix1, iy1))
            if cand_rects:
                rx0 = max(0.03, min(r[0] for r in cand_rects) - 0.015)
                ry0 = max(0.03, min(r[1] for r in cand_rects) - 0.015)
                rx1 = min(0.97, max(r[2] for r in cand_rects) + 0.015)
                ry1 = min(0.97, max(r[3] for r in cand_rects) + 0.015)
                if (rx1 - rx0) >= 0.12 and (ry1 - ry0) >= 0.08:
                    return (round(rx0, 4), round(ry0, 4), round(rx1, 4), round(ry1, 4))
    except Exception:
        pass

    if is_table:
        y0 = max(0.04, cy1 - 0.005)
        y1 = min(0.94, cy1 + 0.36)
        return (round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4))

    # Figure caption usually sits below the figure
    y1 = max(0.12, cy0 - 0.005)
    y0 = max(0.05, y1 - 0.36)
    if y1 - y0 < 0.12:
        # Caption might sit above figure instead
        y0 = min(0.82, cy1 + 0.005)
        y1 = min(0.95, y0 + 0.36)
    return (round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4))


def _parse_dataset_file(path: Path, dataset_id: Optional[str] = None) -> Dict[str, Any]:
    """Parse CSV/TSV/JSON data table into a canonical dataset preserving exact raw strings."""
    ext = path.suffix.lower()
    did = dataset_id or re.sub(r"[^A-Za-z0-9_]+", "_", path.stem).strip("_").lower()
    ds: Dict[str, Any] = {
        "dataset_id": did,
        "source_file": str(path),
        "format": ext.lstrip("."),
        "status": "ok",
        "headers": [],
        "rows": [],
        "numeric_columns": {},
        "units_by_column": {},
        "redraw_policy": "redraw_native_chart_or_table",
        "error": None,
    }
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
        headers: List[str] = []
        rows: List[List[str]] = []
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            parsed = [r for r in csv.reader(io.StringIO(raw), delimiter=delim) if any(c.strip() for c in r)]
            if parsed:
                headers = [c.strip() for c in parsed[0]]
                rows = [[c.strip() for c in r] for r in parsed[1:]]
        elif ext == ".json":
            obj = json.loads(raw)
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                headers = [str(k) for k in obj[0].keys()]
                rows = [[str(r.get(h, "")) for h in headers] for r in obj]
            elif isinstance(obj, dict) and isinstance(obj.get("rows"), list):
                headers = [str(h) for h in (obj.get("headers") or obj.get("columns") or [])]
                rows = [[str(c) for c in r] for r in obj["rows"]]

        ds["headers"] = headers
        ds["rows"] = rows
        for ci, h in enumerate(headers):
            # Detect unit in parentheses e.g. "Overpotential (mV)" or "Latency [ms]"
            m_u = re.search(r"[\(\[（]([^)\]]{1,24})[\)\]）]", h)
            if m_u:
                ds["units_by_column"][h] = m_u.group(1).strip()
            nums: List[Optional[float]] = []
            valid_num = 0
            for r in rows:
                if ci >= len(r):
                    nums.append(None)
                    continue
                val_s = r[ci].strip().replace(",", "").replace("−", "-")
                val_clean = re.sub(r"\s*±\s*\d+(?:\.\d+)?$", "", val_s).rstrip("%").strip()
                try:
                    nums.append(float(val_clean))
                    valid_num += 1
                except ValueError:
                    nums.append(None)
            if rows and valid_num == len(rows):
                ds["numeric_columns"][h] = nums
    except Exception as exc:
        ds["status"] = "error"
        ds["error"] = str(exc)
    return ds


def _slugify(label: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", label.strip()).strip("_").lower()
    return s or "asset"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract PDF figures/equations, register standalone images, and parse verified data tables."
    )
    parser.add_argument("--auto-from-inspect", type=str, default=None, help="Path to inspection_report.json.")
    parser.add_argument("--spec", type=str, default=None, help="Optional explicit assets_spec.json for precision crops.")
    parser.add_argument("--pdf", type=str, default=None, help="Override PDF path for --spec mode.")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for cropped assets and manifests.")
    parser.add_argument("--dpi", type=int, default=220, help="Default render DPI for PDF figure crops (default: 220).")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    py_pkgs = detect_python_packages()

    assets: List[Dict[str, Any]] = []
    datasets: Dict[str, Dict[str, Any]] = {}
    warnings: List[str] = []

    inspect_data = load_json(args.auto_from_inspect) if (args.auto_from_inspect and Path(args.auto_from_inspect).exists()) else None

    # 1. Parse verified data tables from inspection report
    if inspect_data:
        for dt in inspect_data.get("data_tables", []):
            p = Path(dt["path"])
            if p.exists():
                ds = _parse_dataset_file(p)
                datasets[ds["dataset_id"]] = ds
        for tm in inspect_data.get("text_materials", []):
            for mt in tm.get("markdown_tables", []):
                did = mt["table_id"]
                datasets[did] = {
                    "dataset_id": did,
                    "source_file": mt["source_file"],
                    "format": "markdown_table",
                    "status": "ok",
                    "headers": mt["headers"],
                    "rows": mt["sample_rows"],
                    "numeric_columns": {},
                    "units_by_column": {},
                    "redraw_policy": "redraw_native_chart_or_table",
                    "error": None,
                }

        # Register standalone images (quote_original_only!)
        for idx, im in enumerate(inspect_data.get("standalone_images", []), start=1):
            src = Path(im["path"])
            if not src.exists():
                continue
            aid = f"img_{_slugify(src.stem)}"
            dst = out_dir / src.name
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            assets.append(
                {
                    "asset_id": aid,
                    "label": src.stem,
                    "path": str(dst),
                    "source_type": "standalone_image",
                    "source_file": str(src),
                    "page": None,
                    "caption": "",
                    "asset_kind": "other",
                    "attribution": "this_paper",
                    "redraw_policy": "quote_original_only",
                    "redraw_reason": "standalone_bitmap_image_no_raw_data",
                    "width_px": im.get("width_px", 0),
                    "height_px": im.get("height_px", 0),
                    "aspect_ratio": im.get("aspect_ratio"),
                    "status": "ok",
                }
            )

        # Auto-extract PDF figures from catalog
        if py_pkgs.get("pymupdf"):
            for paper in inspect_data.get("papers", []):
                if paper.get("status") not in ("ok", "scanned_low_text"):
                    warnings.append(f"Skipping figure extraction for {paper.get('filename')}: status={paper.get('status')}")
                    continue
                pdf_p = Path(paper["path"])
                for entry in paper.get("figure_table_catalog", []):
                    is_table = "table" in entry.get("kind", "").lower()
                    if is_table:
                        # Tables are preferred as native editable PPTX tables; only crop if explicitly requested in --spec
                        continue
                    aid = _slugify(entry["label"])
                    # Ensure uniqueness
                    existing_ids = {a["asset_id"] for a in assets}
                    if aid in existing_ids:
                        aid = f"{aid}_p{entry['page']}"
                    bbox = _infer_figure_bbox_from_caption(pdf_p, int(entry["page"]), entry.get("caption_bbox_norm"), is_table=False)
                    out_png = out_dir / f"{aid}.png"
                    crop_res = _crop_pdf_region(pdf_p, int(entry["page"]), bbox, out_png, dpi=args.dpi, trim=True)
                    redraw_policy = entry.get("suggested_redraw_policy", "quote_original_only")
                    redraw_reason = entry.get("redraw_reason", "quote_original_figure")
                    if crop_res["has_raster_images_in_crop"] and redraw_policy != "redraw_native_chart":
                        redraw_policy = "quote_original_only"
                        redraw_reason = "bitmap_no_extractable_data"
                    assets.append(
                        {
                            "asset_id": aid,
                            "label": entry["label"],
                            "path": str(out_png) if crop_res["status"] == "ok" else None,
                            "source_type": "pdf_auto_crop",
                            "source_file": str(pdf_p),
                            "page": int(entry["page"]),
                            "bbox_norm": list(bbox),
                            "caption": entry.get("caption", ""),
                            "asset_kind": entry.get("suggested_asset_kind", "other"),
                            "attribution": "this_paper",
                            "redraw_policy": redraw_policy,
                            "redraw_reason": redraw_reason,
                            "has_raster_images_in_crop": crop_res["has_raster_images_in_crop"],
                            "vector_drawings_in_crop": crop_res["vector_drawings_in_crop"],
                            "width_px": crop_res["width_px"],
                            "height_px": crop_res["height_px"],
                            "aspect_ratio": crop_res["aspect_ratio"],
                            "status": crop_res["status"],
                            "error": crop_res["error"],
                        }
                    )
        else:
            warnings.append("PyMuPDF not installed; PDF figure auto-cropping unavailable.")

    # 2. Explicit precision spec (overrides or supplements auto-extracted assets)
    if args.spec and Path(args.spec).exists():
        spec = load_json(args.spec)
        default_pdf = Path(args.pdf) if args.pdf else (Path(spec["pdf"]) if spec.get("pdf") else None)

        for ds_spec in spec.get("datasets", []):
            p = Path(ds_spec["path"])
            if p.exists():
                ds = _parse_dataset_file(p, dataset_id=ds_spec.get("dataset_id"))
                datasets[ds["dataset_id"]] = ds

        assets_by_id = {a["asset_id"]: idx for idx, a in enumerate(assets)}
        for item in spec.get("assets", []):
            aid = item["asset_id"]
            src_pdf = Path(item["pdf"]) if item.get("pdf") else default_pdf
            if item.get("image_path"):
                src_img = Path(item["image_path"])
                if src_img.exists():
                    dst = out_dir / f"{aid}{src_img.suffix.lower()}"
                    if src_img.resolve() != dst.resolve():
                        shutil.copy2(src_img, dst)
                    w, h = 0, 0
                    try:
                        from PIL import Image  # type: ignore

                        with Image.open(dst) as im:
                            w, h = im.size
                    except Exception:
                        pass
                    rec = {
                        "asset_id": aid,
                        "label": item.get("label", aid),
                        "path": str(dst),
                        "source_type": "explicit_image",
                        "source_file": str(src_img),
                        "page": item.get("page"),
                        "caption": item.get("caption", ""),
                        "asset_kind": item.get("asset_kind", "other"),
                        "attribution": item.get("attribution", "this_paper"),
                        "redraw_policy": item.get("redraw_policy", "quote_original_only"),
                        "redraw_reason": item.get("redraw_reason", "explicit_image_quote_original"),
                        "data_source_id": item.get("data_source_id"),
                        "width_px": w,
                        "height_px": h,
                        "aspect_ratio": round(w / max(1, h), 3) if h else None,
                        "status": "ok",
                    }
                else:
                    rec = {
                        "asset_id": aid,
                        "label": item.get("label", aid),
                        "path": None,
                        "status": "failed",
                        "error": f"Image file not found: {src_img}",
                    }
            elif src_pdf and src_pdf.exists() and item.get("bbox_norm") and item.get("page"):
                out_png = out_dir / f"{aid}.png"
                dpi_val = int(item.get("dpi", args.dpi))
                crop_res = _crop_pdf_region(
                    src_pdf,
                    int(item["page"]),
                    tuple(item["bbox_norm"]),  # type: ignore
                    out_png,
                    dpi=dpi_val,
                    trim=bool(item.get("trim", True)),
                )
                has_data = bool(item.get("data_source_id") and item["data_source_id"] in datasets)
                policy = item.get("redraw_policy") or ("redraw_native_chart" if has_data else "quote_original_only")
                if policy == "redraw_native_chart" and not has_data:
                    policy = "quote_original_only"
                    warnings.append(
                        f"Asset '{aid}' requested redraw_native_chart without verified dataset; downgraded to quote_original_only."
                    )
                rec = {
                    "asset_id": aid,
                    "label": item.get("label", aid),
                    "path": str(out_png) if crop_res["status"] == "ok" else None,
                    "source_type": "pdf_explicit_crop",
                    "source_file": str(src_pdf),
                    "page": int(item["page"]),
                    "bbox_norm": list(item["bbox_norm"]),
                    "caption": item.get("caption", ""),
                    "asset_kind": item.get("asset_kind", "other"),
                    "attribution": item.get("attribution", "this_paper"),
                    "redraw_policy": policy,
                    "redraw_reason": item.get(
                        "redraw_reason",
                        "bitmap_no_extractable_data" if crop_res["has_raster_images_in_crop"] and not has_data else "explicit_spec",
                    ),
                    "data_source_id": item.get("data_source_id"),
                    "has_raster_images_in_crop": crop_res["has_raster_images_in_crop"],
                    "vector_drawings_in_crop": crop_res["vector_drawings_in_crop"],
                    "width_px": crop_res["width_px"],
                    "height_px": crop_res["height_px"],
                    "aspect_ratio": crop_res["aspect_ratio"],
                    "status": crop_res["status"],
                    "error": crop_res["error"],
                }
            else:
                rec = {
                    "asset_id": aid,
                    "label": item.get("label", aid),
                    "path": None,
                    "status": "failed",
                    "error": "Missing valid pdf+page+bbox_norm or image_path in spec.",
                }

            if aid in assets_by_id:
                assets[assets_by_id[aid]] = rec
            else:
                assets_by_id[aid] = len(assets)
                assets.append(rec)

    assets_manifest = {
        "generated_at": utc_now_iso(),
        "assets": assets,
        "warnings": warnings,
    }
    data_manifest = {
        "generated_at": utc_now_iso(),
        "datasets": datasets,
    }
    save_json(out_dir / "assets_manifest.json", assets_manifest)
    save_json(out_dir / "data_manifest.json", data_manifest)

    ok_assets = sum(1 for a in assets if a.get("status") == "ok")
    print(
        f"[extract_assets_and_data] assets={ok_assets}/{len(assets)} ok | "
        f"verified_datasets={len(datasets)} | warnings={len(warnings)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
