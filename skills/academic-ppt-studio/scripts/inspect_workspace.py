#!/usr/bin/env python3
"""Unified Preflight Inspector for Academic PPT Generation & Editing (academic-ppt-studio).

Inspects ALL workspace inputs in one pass:
  1. Harbor /input/case.json, /input/task.md, and optional environment/resources.yaml
  2. Source research materials: PDF papers (with encrypted/corrupt/scanned detection + OCR),
     Markdown/Text/LaTeX outlines/manuscripts, CSV/TSV/JSON data tables, standalone images
  3. Target .pptx template (slide dimensions, masters/layouts/theme SHA-256 fingerprints,
     color palette, placeholder slots, fc-list font portability)
  4. Existing starting_deck.pptx (full shape-level inventory, table/chart/picture metadata,
     master/slide XML fingerprints, and automated defect diagnostics)

Outputs:
  - <out_dir>/inspection_report.json
  - <out_dir>/*_indexed_text.txt
  - <out_dir>/pdf_pages/page_XXX.png (if --render-pages)
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    contains_cjk,
    detect_casual_rounding,
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    extract_terminology_tokens,
    fingerprint_pptx_parts,
    import_pymupdf,
    load_json,
    load_presentation_safe,
    normalize_citation_label,
    relative_luminance,
    resolve_font_family,
    rgb_to_hex,
    save_json,
    save_text,
    text_overlap_metrics,
    utc_now_iso,
)

EMU_PER_IN = 914400.0
EMU_PER_PT = 12700.0

PLACEHOLDER_JUNK = (
    "click to add title",
    "click to add subtitle",
    "click to add text",
    "单击此处添加标题",
    "单击此处添加副标题",
    "单击此处添加文本",
)

CAPTION_START_RE = re.compile(
    r"^\s*(?:"
    r"(?P<en_kind>Figures?|Figs?\.?|Tables?|Tabs?\.?|Extended\s+Data\s+Figs?\.?|Supplementary\s+Figs?\.?|Supplementary\s+Tables?)"
    r"\s*(?P<en_id>[SA]?\d+(?:\.\d+)?[a-zA-Z]?)"
    r"|"
    r"(?P<zh_kind>附图|附表|图|表)\s*(?P<zh_id>[SA]?\d+(?:\.\d+)?[a-zA-Z]?)"
    r")\s*[:：.\-—–\s]",
    re.IGNORECASE,
)

SECTION_HEADING_RE = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+)*|[IVX]+)\.?\s+)?([A-Z][A-Za-z0-9\s,&:/\-]{2,80}|"
    r"(?:摘要|引言|绪论|相关工作|研究背景|方法|实验|结果|结果与讨论|消融实验|讨论|局限性|结论|总结|参考文献|致谢))\s*$"
)


def _guess_asset_kind_and_policy(kind: str, caption: str, has_table_data: bool = False) -> Tuple[str, str, str]:
    cap_low = caption.lower()
    if "table" in kind.lower() or kind in ("Table", "Supp. Table"):
        return (
            "table_image",
            "redraw_native_table" if has_table_data else "redraw_native_table_if_parsed",
            "Structured tables should be rendered as native editable PPTX tables when cell text is verified.",
        )
    if any(k in cap_low for k in ("schematic", "overview", "architecture", "pipeline", "framework", "workflow", "illustration", "diagram", "原理", "架构", "流程", "示意", "框架")):
        return (
            "schematic_diagram",
            "quote_original_only",
            "Schematic/architecture visual; quote original figure or build native editable flow diagram — never label as experimental data.",
        )
    if any(k in cap_low for k in ("sem ", "tem ", "afm ", "microscop", "micrograph", "photograph", "optical image", "x-ray", "cryo", "电镜", "显微", "实拍")):
        return (
            "microscopy_or_photo",
            "quote_original_only",
            "Bitmap microscopy/photo evidence; must quote original raster figure without redrawing.",
        )
    if any(k in cap_low for k in ("plot", "curve", "spectrum", "spectra", "ablation", "accuracy", "latency", "performance", "overpotential", "tafel", "roc", "auc", "bar chart", "distribution", "曲线", "性能", "消融", "对比", "分布")):
        if has_table_data:
            return (
                "experimental_plot",
                "redraw_native_chart",
                "Verified raw numeric table available; may redraw as native editable PPTX chart or quote original.",
            )
        return (
            "experimental_plot",
            "quote_original_only",
            "Experimental plot in PDF without verified raw numeric data table; quote original figure (do NOT fabricate curves).",
        )
    return (
        "other",
        "quote_original_only",
        "Default safe policy: quote original figure unless verified numeric data table is provided.",
    )


def _extract_pdf_text_and_catalog(
    pdf_path: Path,
    out_dir: Path,
    py_pkgs: Dict[str, bool],
    cli_tools: Dict[str, Optional[str]],
    render_pages: bool = False,
    ocr_if_scanned: bool = False,
    page_dpi: int = 130,
) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "path": str(pdf_path),
        "filename": pdf_path.name,
        "status": "unknown",
        "encrypted": False,
        "page_count": 0,
        "total_chars": 0,
        "avg_chars_per_page": 0.0,
        "is_likely_scanned": False,
        "ocr_applied": False,
        "extractor": None,
        "indexed_text_path": None,
        "rendered_pages_dir": None,
        "sections": [],
        "figure_table_catalog": [],
        "citations_in_text": [],
        "numeric_claims": [],
        "terminology_tokens": [],
        "limitations_excerpts": [],
        "page_stats": [],
        "warnings": [],
    }
    if not pdf_path.exists():
        info["status"] = "missing"
        info["warnings"].append(f"PDF file not found: {pdf_path}")
        return info

    pages_text: List[str] = []
    page_blocks: List[List[Tuple[float, float, float, float, str]]] = []
    page_dims: List[Tuple[float, float]] = []
    page_media_stats: List[Dict[str, Any]] = []

    # Tier 1: PyMuPDF
    if py_pkgs.get("pymupdf"):
        try:
            fitz = import_pymupdf()
            doc = fitz.open(str(pdf_path))
            if doc.needs_pass:
                info["encrypted"] = True
                info["status"] = "encrypted"
                info["warnings"].append("PDF is password-protected / encrypted; content cannot be read without password.")
                doc.close()
                return info
            info["extractor"] = "pymupdf"
            info["page_count"] = len(doc)
            pages_dir = out_dir / "pdf_pages"
            if render_pages:
                pages_dir.mkdir(parents=True, exist_ok=True)
                info["rendered_pages_dir"] = str(pages_dir)

            for idx in range(len(doc)):
                page = doc[idx]
                rect = page.rect
                w, h = float(rect.width or 1.0), float(rect.height or 1.0)
                page_dims.append((w, h))
                txt = page.get_text("text") or ""
                pages_text.append(txt)

                blocks_norm: List[Tuple[float, float, float, float, str]] = []
                for blk in page.get_text("blocks") or []:
                    if len(blk) >= 5 and isinstance(blk[4], str) and blk[4].strip():
                        blocks_norm.append(
                            (
                                round(blk[0] / w, 4),
                                round(blk[1] / h, 4),
                                round(blk[2] / w, 4),
                                round(blk[3] / h, 4),
                                blk[4].strip(),
                            )
                        )
                page_blocks.append(blocks_norm)

                img_list = page.get_images(full=True) or []
                try:
                    drawings = page.get_drawings() or []
                except Exception:
                    drawings = []
                page_media_stats.append(
                    {
                        "page": idx + 1,
                        "chars": len(txt.strip()),
                        "embedded_images": len(img_list),
                        "vector_drawings": len(drawings),
                    }
                )

                if render_pages:
                    out_png = pages_dir / f"page_{idx + 1:03d}.png"
                    page.get_pixmap(dpi=page_dpi, alpha=False).save(str(out_png))
            doc.close()
        except Exception as exc:
            info["warnings"].append(f"PyMuPDF failed ({exc}); attempting fallback extractor.")

    # Tier 2: pypdf
    if not pages_text and py_pkgs.get("pypdf"):
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                info["encrypted"] = True
                info["status"] = "encrypted"
                info["warnings"].append("PDF is encrypted (detected via pypdf).")
                return info
            info["extractor"] = "pypdf"
            info["page_count"] = len(reader.pages)
            for idx, pg in enumerate(reader.pages):
                txt = pg.extract_text() or ""
                pages_text.append(txt)
                page_blocks.append([])
                page_dims.append((612.0, 792.0))
                page_media_stats.append({"page": idx + 1, "chars": len(txt.strip()), "embedded_images": 0, "vector_drawings": 0})
        except Exception as exc:
            info["warnings"].append(f"pypdf failed ({exc}); attempting pdftotext.")

    # Tier 3: pdftotext CLI
    if not pages_text and cli_tools.get("pdftotext"):
        try:
            proc = subprocess.run(
                [cli_tools["pdftotext"], str(pdf_path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            if proc.returncode == 0:
                info["extractor"] = "pdftotext"
                raw_pages = proc.stdout.split("\x0c")
                if raw_pages and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
                pages_text = raw_pages
                info["page_count"] = len(pages_text)
                page_blocks = [[] for _ in pages_text]
                page_dims = [(612.0, 792.0) for _ in pages_text]
                page_media_stats = [
                    {"page": i + 1, "chars": len(t.strip()), "embedded_images": 0, "vector_drawings": 0}
                    for i, t in enumerate(pages_text)
                ]
            else:
                info["warnings"].append(f"pdftotext failed: {proc.stderr.strip()[:200]}")
        except Exception as exc:
            info["warnings"].append(f"pdftotext execution error: {exc}")

    if not pages_text and info["page_count"] == 0:
        info["status"] = "corrupt_or_unreadable"
        info["warnings"].append("Unable to open or extract pages from PDF with any available backend.")
        return info

    total_chars = sum(len(t.strip()) for t in pages_text)
    avg_chars = total_chars / max(1, len(pages_text))
    info["total_chars"] = total_chars
    info["avg_chars_per_page"] = round(avg_chars, 1)
    info["page_stats"] = page_media_stats
    info["is_likely_scanned"] = avg_chars < 60.0

    # Optional OCR fallback if scanned
    if info["is_likely_scanned"] and ocr_if_scanned and cli_tools.get("tesseract"):
        pages_dir = out_dir / "pdf_pages"
        if not info["rendered_pages_dir"] and py_pkgs.get("pymupdf"):
            try:
                fitz = import_pymupdf()
                pages_dir.mkdir(parents=True, exist_ok=True)
                with fitz.open(str(pdf_path)) as doc:
                    for idx in range(len(doc)):
                        doc[idx].get_pixmap(dpi=200, alpha=False).save(str(pages_dir / f"page_{idx + 1:03d}.png"))
                info["rendered_pages_dir"] = str(pages_dir)
            except Exception as exc:
                info["warnings"].append(f"Could not render pages for OCR: {exc}")
        if info["rendered_pages_dir"]:
            ocr_pages: List[str] = []
            for idx in range(info["page_count"]):
                png_p = Path(info["rendered_pages_dir"]) / f"page_{idx + 1:03d}.png"
                if not png_p.exists():
                    ocr_pages.append(pages_text[idx])
                    continue
                try:
                    proc = subprocess.run(
                        [cli_tools["tesseract"], str(png_p), "stdout", "--psm", "6"],
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=45,
                        check=False,
                    )
                    if proc.returncode == 0 and len(proc.stdout.strip()) > len(pages_text[idx].strip()):
                        ocr_pages.append(proc.stdout)
                        info["ocr_applied"] = True
                    else:
                        ocr_pages.append(pages_text[idx])
                except Exception:
                    ocr_pages.append(pages_text[idx])
            if info["ocr_applied"]:
                pages_text = ocr_pages
                total_chars = sum(len(t.strip()) for t in pages_text)
                info["total_chars"] = total_chars
                info["avg_chars_per_page"] = round(total_chars / max(1, len(pages_text)), 1)
                info["warnings"].append("OCR was applied to scanned PDF pages; verify critical numbers/equations against page PNGs.")
    elif info["is_likely_scanned"]:
        info["warnings"].append(
            "PDF appears scanned or image-only (avg < 60 chars/page) and OCR was not available/applied; inspect rendered page PNGs."
        )

    # Save indexed text
    indexed_chunks: List[str] = []
    for idx, txt in enumerate(pages_text, start=1):
        indexed_chunks.append(f"===== [PAGE {idx}] =====\n{txt.strip()}\n")
    indexed_path = out_dir / f"{pdf_path.stem}_indexed_text.txt"
    save_text(indexed_path, "\n".join(indexed_chunks))
    info["indexed_text_path"] = str(indexed_path)

    # Parse sections, captions, limitations, citations, numeric claims, terminology
    sections: List[Dict[str, Any]] = []
    catalog: List[Dict[str, Any]] = []
    seen_catalog: Set[str] = set()
    limitations_excerpts: List[Dict[str, Any]] = []
    full_text = "\n".join(pages_text)

    for page_idx, txt in enumerate(pages_text, start=1):
        blocks = page_blocks[page_idx - 1] if page_idx - 1 < len(page_blocks) else []
        # Check caption blocks with coordinates first
        for bx0, by0, bx1, by1, btxt in blocks:
            one_line = re.sub(r"\s+", " ", btxt).strip()
            m = CAPTION_START_RE.match(one_line)
            if m:
                kind_raw = m.group("en_kind") or m.group("zh_kind") or ""
                id_raw = m.group("en_id") or m.group("zh_id") or ""
                norm = normalize_citation_label(kind_raw, id_raw)
                key = norm["canonical"].lower()
                if key not in seen_catalog:
                    seen_catalog.add(key)
                    akind, policy, reason = _guess_asset_kind_and_policy(norm["kind"], one_line)
                    pstat = page_media_stats[page_idx - 1] if page_idx - 1 < len(page_media_stats) else {}
                    catalog.append(
                        {
                            "label": norm["canonical"],
                            "canonical_base": norm["canonical_base"],
                            "kind": norm["kind"],
                            "id": norm["id"],
                            "page": page_idx,
                            "caption": one_line[:450],
                            "caption_bbox_norm": [bx0, by0, bx1, by1],
                            "page_embedded_images": pstat.get("embedded_images", 0),
                            "page_vector_drawings": pstat.get("vector_drawings", 0),
                            "suggested_asset_kind": akind,
                            "suggested_redraw_policy": policy,
                            "redraw_reason": reason,
                        }
                    )

        # Fallback line-based caption & section scan
        lines = txt.splitlines()
        for li, line in enumerate(lines):
            s = line.strip()
            if not s:
                continue
            m = CAPTION_START_RE.match(s)
            if m:
                kind_raw = m.group("en_kind") or m.group("zh_kind") or ""
                id_raw = m.group("en_id") or m.group("zh_id") or ""
                norm = normalize_citation_label(kind_raw, id_raw)
                key = norm["canonical"].lower()
                if key not in seen_catalog:
                    seen_catalog.add(key)
                    cap_text = s
                    if li + 1 < len(lines) and len(lines[li + 1].strip()) > 3:
                        cap_text = f"{s} {lines[li + 1].strip()}"
                    akind, policy, reason = _guess_asset_kind_and_policy(norm["kind"], cap_text)
                    catalog.append(
                        {
                            "label": norm["canonical"],
                            "canonical_base": norm["canonical_base"],
                            "kind": norm["kind"],
                            "id": norm["id"],
                            "page": page_idx,
                            "caption": cap_text[:450],
                            "caption_bbox_norm": None,
                            "suggested_asset_kind": akind,
                            "suggested_redraw_policy": policy,
                            "redraw_reason": reason,
                        }
                    )
            if len(s) <= 80 and SECTION_HEADING_RE.match(s):
                low_s = s.lower()
                if not any(low_s.startswith(p) for p in ("fig", "table", "eq.", "http", "doi")):
                    sections.append({"page": page_idx, "heading": s})

            if any(kw in s.lower() for kw in ("limitation", "future work", "caveat", "failure mode", "threats to validity", "局限", "不足", "未来工作", "适用边界")):
                snippet = " ".join(l.strip() for l in lines[li : min(len(lines), li + 4)] if l.strip())
                limitations_excerpts.append({"page": page_idx, "excerpt": snippet[:360]})

    info["sections"] = sections[:60]
    info["figure_table_catalog"] = catalog
    info["citations_in_text"] = extract_citations(full_text)
    info["numeric_claims"] = extract_numeric_claims(full_text)
    info["terminology_tokens"] = extract_terminology_tokens(full_text)[:120]
    info["limitations_excerpts"] = limitations_excerpts[:12]
    info["status"] = "scanned_low_text" if (info["is_likely_scanned"] and not info["ocr_applied"]) else "ok"
    return info


def _inspect_text_material(path: Path) -> Dict[str, Any]:
    """Inspect Markdown, TXT, or LaTeX manuscript/outline files."""
    text = path.read_text(encoding="utf-8", errors="replace")
    sections: List[Dict[str, Any]] = []
    tables_detected: List[Dict[str, Any]] = []
    catalog: List[Dict[str, Any]] = []
    seen_cat: Set[str] = set()

    lines = text.splitlines()
    for idx, line in enumerate(lines, start=1):
        s = line.strip()
        # Markdown heading or LaTeX section
        if s.startswith("#"):
            sections.append({"line": idx, "heading": s.lstrip("#").strip()})
        else:
            m_tex = re.match(r"\\(?:sub)*section\*?\{([^}]+)\}", s)
            if m_tex:
                sections.append({"line": idx, "heading": m_tex.group(1).strip()})
        m_cap = CAPTION_START_RE.match(s)
        if m_cap:
            kind_raw = m_cap.group("en_kind") or m_cap.group("zh_kind") or ""
            id_raw = m_cap.group("en_id") or m_cap.group("zh_id") or ""
            norm = normalize_citation_label(kind_raw, id_raw)
            key = norm["canonical"].lower()
            if key not in seen_cat:
                seen_cat.add(key)
                akind, policy, reason = _guess_asset_kind_and_policy(norm["kind"], s)
                catalog.append(
                    {
                        "label": norm["canonical"],
                        "canonical_base": norm["canonical_base"],
                        "kind": norm["kind"],
                        "id": norm["id"],
                        "line": idx,
                        "caption": s[:400],
                        "suggested_asset_kind": akind,
                        "suggested_redraw_policy": policy,
                        "redraw_reason": reason,
                    }
                )

    # Detect Markdown pipe tables
    i = 0
    tbl_idx = 0
    while i < len(lines) - 1:
        if "|" in lines[i] and re.match(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*$", lines[i + 1]):
            headers = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            rows: List[List[str]] = []
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                row = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                rows.append(row)
                j += 1
            if headers and rows:
                tbl_idx += 1
                # Synthesize header-unit + cell-value claims for Markdown tables
                md_unit_claims: List[Dict[str, str]] = []
                for ci, h in enumerate(headers):
                    m_u = re.search(r"[\(\[（]([^)\]]{1,24})[\)\]）]", h)
                    col_unit = m_u.group(1).strip() if m_u else ""
                    if not col_unit:
                        continue
                    for r in rows:
                        if ci < len(r):
                            for nc in extract_numeric_claims(f"{r[ci]} {col_unit}"):
                                md_unit_claims.append(nc)
                tables_detected.append(
                    {
                        "table_id": f"{path.stem}_md_table_{tbl_idx}",
                        "source_file": str(path),
                        "start_line": i + 1,
                        "headers": headers,
                        "row_count": len(rows),
                        "sample_rows": rows[:8],
                        "header_unit_claims": md_unit_claims,
                        "redraw_policy": "redraw_native_chart_or_table",
                    }
                )
            i = j
        else:
            i += 1

    return {
        "path": str(path),
        "filename": path.name,
        "status": "ok",
        "char_count": len(text),
        "contains_cjk": contains_cjk(text),
        "sections": sections[:50],
        "figure_table_catalog": catalog,
        "markdown_tables": tables_detected,
        "citations_in_text": extract_citations(text),
        "numeric_claims": extract_numeric_claims(text),
        "terminology_tokens": extract_terminology_tokens(text)[:100],
    }


def _summarize_numeric_columns(headers: Sequence[str], body: Sequence[Sequence[str]]) -> Tuple[List[str], Dict[str, Dict[str, Any]], List[Dict[str, str]]]:
    num_cols: List[str] = []
    col_stats: Dict[str, Dict[str, Any]] = {}
    extra_claims: List[Dict[str, str]] = []
    for ci, h in enumerate(headers):
        vals = [str(r[ci]).strip() for r in body if ci < len(r) and str(r[ci]).strip() != ""]
        parsed: List[float] = []
        all_num = bool(vals)
        for v in vals:
            if not re.match(r"^[+\-−]?\d+(?:,\d{3})*(?:\.\d+)?(?:%|[eE][+\-]?\d+)?$", v):
                all_num = False
                break
            try:
                parsed.append(float(v.replace(",", "").replace("−", "-").rstrip("%")))
            except ValueError:
                all_num = False
                break
        if all_num and parsed:
            num_cols.append(h)
            col_stats[h] = {
                "count": len(parsed),
                "min": round(min(parsed), 6),
                "max": round(max(parsed), 6),
                "mean": round(sum(parsed) / len(parsed), 6),
                "samples": vals[:6],
            }
        m_u = re.search(r"[\(\[（]([^)\]]{1,24})[\)\]）]", h)
        col_unit = m_u.group(1).strip() if m_u else ""
        if col_unit:
            for v in vals:
                extra_claims.extend(extract_numeric_claims(f"{v} {col_unit}"))
    return (num_cols, col_stats, extra_claims)


def _inspect_data_table(path: Path) -> Dict[str, Any]:
    """Inspect CSV, TSV, JSON, or XLSX tabular data files for verified native chart/table binding."""
    ext = path.suffix.lower()
    out: Dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "format": ext.lstrip("."),
        "status": "ok",
        "headers": [],
        "row_count": 0,
        "numeric_columns": [],
        "column_stats": {},
        "sample_rows": [],
        "numeric_claims": [],
        "redraw_policy": "redraw_native_chart_or_table",
        "warnings": [],
    }
    try:
        if ext == ".xlsx":
            try:
                import openpyxl  # type: ignore

                wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
                ws = wb.active
                rows_raw = [[("" if c is None else str(c).strip()) for c in row] for row in ws.iter_rows(values_only=True)]
                wb.close()
                rows = [r for r in rows_raw if any(c for c in r)]
                if rows:
                    out["headers"] = rows[0]
                    body = rows[1:]
                    out["row_count"] = len(body)
                    out["sample_rows"] = body[:10]
                    text_dump = "\n".join("\t".join(r) for r in rows[:200])
                    out["numeric_claims"] = extract_numeric_claims(text_dump)
                    nc, stats, h_claims = _summarize_numeric_columns(out["headers"], body)
                    out["numeric_columns"] = nc
                    out["column_stats"] = stats
                    out["numeric_claims"].extend(h_claims)
            except ImportError:
                out["status"] = "openpyxl_unavailable"
                out["warnings"].append("openpyxl not installed; cannot parse .xlsx natively.")
            return out

        raw = path.read_text(encoding="utf-8", errors="replace")
        out["numeric_claims"] = extract_numeric_claims(raw)
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            rows = list(csv.reader(io.StringIO(raw), delimiter=delim))
            rows = [r for r in rows if any(c.strip() for c in r)]
            if rows:
                out["headers"] = [c.strip() for c in rows[0]]
                body = [[c.strip() for c in r] for r in rows[1:]]
                out["row_count"] = len(body)
                out["sample_rows"] = body[:10]
                nc, stats, h_claims = _summarize_numeric_columns(out["headers"], body)
                out["numeric_columns"] = nc
                out["column_stats"] = stats
                out["numeric_claims"].extend(h_claims)
        elif ext == ".json":
            obj = json.loads(raw)
            body: List[List[str]] = []
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                headers = [str(k) for k in obj[0].keys()]
                out["headers"] = headers
                body = [[str(r.get(h, "")) for h in headers] for r in obj]
            elif isinstance(obj, dict) and isinstance(obj.get("rows"), list):
                out["headers"] = [str(h) for h in (obj.get("headers") or obj.get("columns") or [])]
                body = [[str(c) for c in r] for r in obj["rows"] if isinstance(r, list)]
            if body:
                out["row_count"] = len(body)
                out["sample_rows"] = body[:10]
                nc, stats, h_claims = _summarize_numeric_columns(out["headers"], body)
                out["numeric_columns"] = nc
                out["column_stats"] = stats
                out["numeric_claims"].extend(h_claims)
    except Exception as exc:
        out["status"] = "parse_error"
        out["warnings"].append(str(exc))
    return out


def _inspect_standalone_image(path: Path) -> Dict[str, Any]:
    """Inspect a standalone image file (PNG/JPG) supplied as input asset."""
    out: Dict[str, Any] = {
        "path": str(path),
        "filename": path.name,
        "width_px": 0,
        "height_px": 0,
        "aspect_ratio": None,
        "redraw_policy": "quote_original_only",
        "redraw_reason": "standalone_bitmap_image_no_raw_data",
    }
    try:
        from PIL import Image  # type: ignore

        with Image.open(path) as im:
            w, h = im.size
            out["width_px"] = w
            out["height_px"] = h
            out["aspect_ratio"] = round(w / max(1, h), 3)
    except Exception:
        pass
    return out


def _parse_pptx_theme_xml(pptx_path: Path) -> Dict[str, Any]:
    res: Dict[str, Any] = {"colors": {}, "fonts": {}}
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            tfiles = sorted(n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n))
            if not tfiles:
                return res
            root = ET.fromstring(zf.read(tfiles[0]))
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            clr_scheme = root.find(".//a:clrScheme", ns)
            if clr_scheme is not None:
                for child in clr_scheme:
                    tag = child.tag.split("}")[-1]
                    srgb = child.find("a:srgbClr", ns)
                    sys_clr = child.find("a:sysClr", ns)
                    if srgb is not None and srgb.attrib.get("val"):
                        res["colors"][tag] = "#" + srgb.attrib["val"].upper()
                    elif sys_clr is not None and sys_clr.attrib.get("lastClr"):
                        res["colors"][tag] = "#" + sys_clr.attrib["lastClr"].upper()
            font_scheme = root.find(".//a:fontScheme", ns)
            if font_scheme is not None:
                for kind_tag, prefix in (("a:majorFont", "major"), ("a:minorFont", "minor")):
                    el = font_scheme.find(kind_tag, ns)
                    if el is not None:
                        lat = el.find("a:latin", ns)
                        ea = el.find("a:ea", ns)
                        if lat is not None and lat.attrib.get("typeface"):
                            res["fonts"][f"{prefix}_latin"] = lat.attrib["typeface"]
                        if ea is not None and ea.attrib.get("typeface"):
                            res["fonts"][f"{prefix}_ea"] = ea.attrib["typeface"]
    except Exception:
        pass
    return res


def _extract_masters_and_layouts(prs: Any, sw: float, sh: float) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], bool]:
    """Extract every Slide Master (dark header & logo detection) and Slide Layout (placeholder geometry)."""
    masters_info: List[Dict[str, Any]] = []
    for m_idx, master in enumerate(prs.slide_masters):
        bg_hex = None
        try:
            if master.background and master.background.fill and master.background.fill.type is not None:
                rgb_obj = getattr(master.background.fill.fore_color, "rgb", None)
                if rgb_obj is not None:
                    bg_hex = rgb_to_hex((rgb_obj[0], rgb_obj[1], rgb_obj[2]))
        except Exception:
            pass
        has_dark_hdr = False
        hdr_bottom = 0.0
        logo_boxes: List[List[float]] = []
        try:
            for shp in master.shapes:
                if getattr(shp, "is_placeholder", False):
                    continue
                l_in = round(shp.left / EMU_PER_IN, 2)
                t_in = round(shp.top / EMU_PER_IN, 2)
                w_in = round(shp.width / EMU_PER_IN, 2)
                h_in = round(shp.height / EMU_PER_IN, 2)
                if t_in <= 0.35 and 0.40 <= h_in <= 1.65 and w_in >= sw * 0.65:
                    try:
                        if shp.fill and shp.fill.type is not None:
                            rgb_obj = getattr(shp.fill.fore_color, "rgb", None)
                            if rgb_obj is not None and relative_luminance((rgb_obj[0], rgb_obj[1], rgb_obj[2])) < 0.36:
                                has_dark_hdr = True
                                hdr_bottom = max(hdr_bottom, round(t_in + h_in, 2))
                    except Exception:
                        pass
                elif t_in <= 1.35 and h_in <= 1.45 and w_in <= sw * 0.30 and ("PICTURE" in str(shp.shape_type) or (w_in >= 0.35 and h_in >= 0.35)):
                    logo_boxes.append([l_in, t_in, w_in, h_in])
        except Exception:
            pass
        masters_info.append(
            {
                "master_idx": m_idx,
                "name": getattr(master, "name", "") or f"SlideMaster_{m_idx}",
                "layout_count": len(master.slide_layouts),
                "bg_hex": bg_hex,
                "has_dark_header_banner": has_dark_hdr,
                "header_banner_bottom_in": hdr_bottom,
                "logo_boxes_in": logo_boxes,
            }
        )

    layouts_info: List[Dict[str, Any]] = []
    has_title_and_body = False
    for l_idx, layout in enumerate(prs.slide_layouts):
        phs: List[Dict[str, Any]] = []
        ph_types: List[str] = []
        for ph in layout.placeholders:
            try:
                pt_name = str(ph.placeholder_format.type).split(".")[-1].split(" ")[0]
            except Exception:
                pt_name = "UNKNOWN"
            ph_types.append(pt_name)
            bbox = [
                round(ph.left / EMU_PER_IN, 2),
                round(ph.top / EMU_PER_IN, 2),
                round(ph.width / EMU_PER_IN, 2),
                round(ph.height / EMU_PER_IN, 2),
            ]
            phs.append(
                {
                    "idx": ph.placeholder_format.idx,
                    "type": pt_name,
                    "name": ph.name,
                    "bbox_in": bbox,
                    "bounds_in": bbox,
                }
            )
        if any("TITLE" in t for t in ph_types) and any(t in ("BODY", "OBJECT", "PICTURE") for t in ph_types):
            has_title_and_body = True
        layouts_info.append(
            {
                "idx": l_idx,
                "layout_index": l_idx,
                "name": layout.name,
                "placeholder_count": len(phs),
                "placeholders": phs,
            }
        )
    return (masters_info, layouts_info, has_title_and_body)


def _inspect_pptx_template(template_path: Path, installed_fonts: Sequence[str], needs_cjk: bool) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "path": str(template_path),
        "format": template_path.suffix.lower().lstrip("."),
        "status": "unknown",
        "slide_width_in": None,
        "slide_height_in": None,
        "aspect_ratio": None,
        "existing_slides_count": 0,
        "masters": [],
        "theme": {},
        "font_compatibility": [],
        "layouts": [],
        "insufficient_placeholders": False,
        "ooxml_fingerprints": fingerprint_pptx_parts(template_path),
        "warnings": [],
    }
    if not template_path.exists():
        out["status"] = "missing"
        return out
    try:
        prs = load_presentation_safe(template_path)
        w_in = round(prs.slide_width / EMU_PER_IN, 3)
        h_in = round(prs.slide_height / EMU_PER_IN, 3)
        out["slide_width_in"] = w_in
        out["slide_height_in"] = h_in
        out["aspect_ratio"] = f"{w_in:.2f}x{h_in:.2f}"
        out["existing_slides_count"] = len(prs.slides)

        theme = _parse_pptx_theme_xml(template_path)
        out["theme"] = theme
        font_reqs: List[str] = []
        for k in ("major_latin", "minor_latin", "major_ea", "minor_ea"):
            fval = theme.get("fonts", {}).get(k)
            if fval and fval not in font_reqs:
                font_reqs.append(fval)
        for req in font_reqs:
            out["font_compatibility"].append(resolve_font_family(req, installed_fonts, needs_cjk=needs_cjk))

        masters_info, layouts_info, has_title_and_body = _extract_masters_and_layouts(prs, w_in, h_in)
        out["masters"] = masters_info
        out["layouts"] = layouts_info
        out["insufficient_placeholders"] = not has_title_and_body
        if out["insufficient_placeholders"]:
            out["warnings"].append(
                "Template lacks standard Title+Body placeholders; deck_engine will preserve master/theme and place margin-safe editable frames."
            )
        out["status"] = "ok"
    except Exception as exc:
        out["status"] = "error"
        out["warnings"].append(f"Failed to inspect template .pptx/.potx: {exc}")
    return out


def _image_natural_size(blob: bytes) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(blob)) as im:
            return im.size
    except Exception:
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            return (int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"))
    return (0, 0)


def _inspect_starting_deck(
    deck_path: Path,
    source_catalog_bases: Set[str],
    source_claims: Sequence[Dict[str, str]],
    source_full_text_low: str,
    installed_fonts: Sequence[str],
    max_slides: Optional[int] = None,
) -> Dict[str, Any]:
    """Build complete shape-level inventory & defect diagnostics for an existing .pptx deck."""
    out: Dict[str, Any] = {
        "path": str(deck_path),
        "status": "unknown",
        "slide_width_in": None,
        "slide_height_in": None,
        "slide_count": 0,
        "theme": {},
        "ooxml_fingerprints": fingerprint_pptx_parts(deck_path),
        "slides": [],
        "diagnostics": {
            "phantom_citations": [],
            "numeric_or_unit_drift": [],
            "casual_rounding_drift": [],
            "leftover_placeholders": [],
            "tiny_fonts": [],
            "image_aspect_distorted": [],
            "out_of_bounds_shapes": [],
            "missing_notes_slides": [],
            "copy_pasted_notes_slides": [],
            "text_wall_slides": [],
            "uninstalled_fonts": [],
            "exceeds_max_slides": False,
        },
        "warnings": [],
    }
    if not deck_path.exists():
        out["status"] = "missing"
        return out

    try:
        from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

        prs = load_presentation_safe(deck_path)
        sw = prs.slide_width / EMU_PER_IN
        sh = prs.slide_height / EMU_PER_IN
        out["slide_width_in"] = round(sw, 3)
        out["slide_height_in"] = round(sh, 3)
        out["slide_count"] = len(prs.slides)
        out["theme"] = _parse_pptx_theme_xml(deck_path)
        masters_info, layouts_info, _ = _extract_masters_and_layouts(prs, sw, sh)
        out["masters"] = masters_info
        out["layouts"] = layouts_info
        if max_slides is not None and len(prs.slides) > max_slides:
            out["diagnostics"]["exceeds_max_slides"] = True

        installed_low = {f.lower() for f in installed_fonts}
        used_fonts: Set[str] = set()
        source_abs_nums = {c["abs_number"] for c in source_claims}
        source_num_unit_pairs = {
            (c["abs_number"], (c.get("unit") or "").lower())
            for c in source_claims
            if c.get("abs_number") and c.get("unit")
        }

        for s_idx, slide in enumerate(prs.slides, start=1):
            slide_texts: List[str] = []
            shapes_inv: List[Dict[str, Any]] = []
            slide_tables_inv: List[Dict[str, Any]] = []
            slide_charts_inv: List[Dict[str, Any]] = []
            title_text = ""
            if slide.shapes.title is not None and slide.shapes.title.has_text_frame:
                title_text = slide.shapes.title.text.strip()

            for shp in slide.shapes:
                l_in = round(shp.left / EMU_PER_IN, 3)
                t_in = round(shp.top / EMU_PER_IN, 3)
                w_in = round(shp.width / EMU_PER_IN, 3)
                h_in = round(shp.height / EMU_PER_IN, 3)
                bounds = [l_in, t_in, w_in, h_in]

                is_ph = False
                ph_idx = None
                try:
                    if shp.is_placeholder:
                        is_ph = True
                        ph_idx = shp.placeholder_format.idx
                except Exception:
                    pass

                sh_rec: Dict[str, Any] = {
                    "shape_id": shp.shape_id,
                    "name": shp.name,
                    "shape_type": str(shp.shape_type).split(".")[-1].split(" ")[0],
                    "is_placeholder": is_ph,
                    "placeholder_idx": ph_idx,
                    "bbox_in": bounds,
                    "bounds_in": bounds,
                }

                # Out-of-bounds check
                if l_in < -0.15 or t_in < -0.15 or (l_in + w_in) > sw + 0.15 or (t_in + h_in) > sh + 0.15:
                    out["diagnostics"]["out_of_bounds_shapes"].append(
                        {"slide": s_idx, "shape_id": shp.shape_id, "name": shp.name, "bounds_in": bounds}
                    )

                if shp.has_text_frame:
                    txt = shp.text_frame.text.strip()
                    sh_rec["text"] = txt[:600]
                    sh_rec["text_preview"] = txt[:200]
                    if txt:
                        slide_texts.append(txt)
                    low_txt = txt.lower()
                    if any(junk in low_txt for junk in PLACEHOLDER_JUNK):
                        out["diagnostics"]["leftover_placeholders"].append(
                            {"slide": s_idx, "shape_id": shp.shape_id, "text": txt[:80]}
                        )
                    sizes: List[float] = []
                    fams: List[str] = []
                    first_color_hex = None
                    for para in shp.text_frame.paragraphs:
                        for run in para.runs:
                            if run.font.size:
                                pt = round(run.font.size / EMU_PER_PT, 1)
                                sizes.append(pt)
                                if pt < 11.0 and len(run.text.strip()) > 3 and t_in < sh - 0.8:
                                    out["diagnostics"]["tiny_fonts"].append(
                                        {"slide": s_idx, "shape_id": shp.shape_id, "font_pt": pt, "snippet": run.text.strip()[:50]}
                                    )
                            if run.font.name:
                                fams.append(run.font.name)
                                used_fonts.add(run.font.name)
                            if first_color_hex is None:
                                try:
                                    rgb_obj = getattr(run.font.color, "rgb", None)
                                    if rgb_obj is not None:
                                        first_color_hex = rgb_to_hex((rgb_obj[0], rgb_obj[1], rgb_obj[2]))
                                except Exception:
                                    pass
                    sh_rec["font_sizes_pt"] = sorted(set(sizes))
                    sh_rec["font_families"] = sorted(set(fams))
                    if first_color_hex:
                        sh_rec["color_hex"] = first_color_hex

                if shp.has_table:
                    tbl = shp.table
                    rows_data = [[cell.text.strip() for cell in row.cells] for row in tbl.rows]
                    sh_rec["table_dims"] = [len(tbl.rows), len(tbl.columns)]
                    sh_rec["table_preview"] = rows_data[:6]
                    slide_tables_inv.append(
                        {"shape_id": shp.shape_id, "dims": [len(tbl.rows), len(tbl.columns)], "headers": rows_data[0] if rows_data else [], "preview": rows_data[:5]}
                    )
                    for r in rows_data:
                        slide_texts.append(" ".join(r))

                if shp.has_chart:
                    try:
                        ch = shp.chart
                        ct_name = str(ch.chart_type).split(".")[-1].split(" ")[0]
                        ch_title = ch.chart_title.text_frame.text.strip() if ch.has_title else ""
                        sr_info = [{"name": sr.name, "values_count": len(sr.values)} for sr in ch.series]
                        sh_rec["chart_type"] = ct_name
                        sh_rec["chart_title"] = ch_title
                        sh_rec["chart_series"] = sr_info
                        slide_charts_inv.append({"shape_id": shp.shape_id, "chart_type": ct_name, "title": ch_title, "series": sr_info})
                    except Exception:
                        sh_rec["chart_type"] = "UNKNOWN"

                if shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    try:
                        nw, nh = _image_natural_size(shp.image.blob)
                        sh_rec["picture_natural_px"] = [nw, nh]
                        if nw > 0 and nh > 0 and h_in > 0:
                            nat_ar = nw / nh
                            ren_ar = w_in / h_in
                            drift = abs(ren_ar - nat_ar) / max(nat_ar, 1e-6)
                            sh_rec["aspect_drift"] = round(drift, 3)
                            if drift > 0.08:
                                out["diagnostics"]["image_aspect_distorted"].append(
                                    {"slide": s_idx, "shape_id": shp.shape_id, "natural_ar": round(nat_ar, 3), "rendered_ar": round(ren_ar, 3), "drift": round(drift, 3)}
                                )
                    except Exception:
                        pass

                shapes_inv.append(sh_rec)

            # Speaker notes
            notes_txt = ""
            try:
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                    notes_txt = slide.notes_slide.notes_text_frame.text.strip()
            except Exception:
                pass

            combined_slide_text = "\n".join(slide_texts)
            if s_idx > 1:
                if not notes_txt:
                    out["diagnostics"]["missing_notes_slides"].append(s_idx)
                else:
                    ov = text_overlap_metrics(combined_slide_text, notes_txt)
                    if ov["jaccard"] >= 0.60 or ov["notes_in_slide_ratio"] >= 0.78:
                        out["diagnostics"]["copy_pasted_notes_slides"].append({"slide": s_idx, "overlap": ov})

            # Density check
            word_cnt = len(re.findall(r"[A-Za-z0-9]+", combined_slide_text))
            cjk_cnt = len(re.findall(r"[\u4e00-\u9fff]", combined_slide_text))
            if word_cnt > 140 or cjk_cnt > 220:
                out["diagnostics"]["text_wall_slides"].append({"slide": s_idx, "latin_words": word_cnt, "cjk_chars": cjk_cnt})

            # Citation check vs source catalog
            cits = extract_citations(combined_slide_text)
            if source_catalog_bases:
                for cit in cits:
                    if cit["canonical_base"].lower() not in source_catalog_bases:
                        out["diagnostics"]["phantom_citations"].append({"slide": s_idx, "citation": cit["canonical"]})

            # Numeric & rounding drift check vs source
            if source_claims:
                for nc in extract_numeric_claims(combined_slide_text):
                    if nc["abs_number"] not in source_abs_nums:
                        rounded_src = detect_casual_rounding(nc["abs_number"], nc["unit"], source_claims)
                        if rounded_src:
                            out["diagnostics"]["casual_rounding_drift"].append(
                                {"slide": s_idx, "slide_value": nc["raw"], "source_value": rounded_src}
                            )
                        else:
                            out["diagnostics"]["numeric_or_unit_drift"].append(
                                {"slide": s_idx, "slide_value": nc["raw"], "reason": "number_not_in_source"}
                            )
                    elif nc["unit"]:
                        # Verify number+unit pair appears in source text or header-unit table claims
                        u_low = nc["unit"].lower()
                        u_esc = re.escape(u_low)
                        n_esc = re.escape(nc["abs_number"])
                        if (
                            (nc["abs_number"], u_low) not in source_num_unit_pairs
                            and not re.search(rf"{n_esc}\s*(?:±\s*\d+(?:\.\d+)?)?\s*{u_esc}(?![a-z_])", source_full_text_low)
                        ):
                            out["diagnostics"]["numeric_or_unit_drift"].append(
                                {"slide": s_idx, "slide_value": nc["raw"], "reason": "unit_mismatch_with_source"}
                            )

            out["slides"].append(
                {
                    "slide_number": s_idx,
                    "slide_id": slide.slide_id,
                    "layout_name": slide.slide_layout.name if slide.slide_layout else None,
                    "title": title_text,
                    "shape_count": len(shapes_inv),
                    "shapes": shapes_inv,
                    "tables": slide_tables_inv,
                    "charts": slide_charts_inv,
                    "citations": [c["canonical"] for c in cits],
                    "speaker_notes": notes_txt[:800],
                    "has_notes": bool(notes_txt),
                }
            )

        if installed_low:
            for f in sorted(used_fonts):
                if f.lower() not in installed_low:
                    out["diagnostics"]["uninstalled_fonts"].append(f)

        out["status"] = "ok"
    except Exception as exc:
        out["status"] = "error"
        out["warnings"].append(f"Failed to inspect starting deck: {exc}")
    return out


def _auto_discover_inputs(input_dir: Path, case_data: Dict[str, Any]) -> Dict[str, Any]:
    """Auto-discover PDFs, text materials, CSV/JSON tables, images, template, and starting_deck."""
    discovered: Dict[str, Any] = {
        "pdfs": [],
        "text_materials": [],
        "data_tables": [],
        "images": [],
        "template": None,
        "starting_deck": None,
    }
    if not input_dir.exists():
        return discovered

    def _resolve_maybe(val: Any) -> Optional[Path]:
        if isinstance(val, str) and val.strip():
            p = Path(val.strip())
            if p.exists():
                return p
            p2 = input_dir / val.strip()
            if p2.exists():
                return p2
        return None

    # Check explicit keys in case.json first
    for k in ("template", "template_path", "pptx_template", "slide_template"):
        p = _resolve_maybe(case_data.get(k))
        if p and p.suffix.lower() in (".pptx", ".potx"):
            discovered["template"] = p
            break
    for k in ("starting_deck", "starting_deck_path", "existing_deck", "input_deck", "source_pptx", "pptx_path"):
        p = _resolve_maybe(case_data.get(k))
        if p and p.suffix.lower() == ".pptx":
            discovered["starting_deck"] = p
            break

    pptx_candidates: List[Path] = []
    skip_names = {"case.json", "task.md", "resources.yaml", "resources.yml"}

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.name.lower() in skip_names:
            continue
        ext = p.suffix.lower()
        if ext == ".pdf":
            discovered["pdfs"].append(p)
        elif ext in (".md", ".txt", ".tex"):
            discovered["text_materials"].append(p)
        elif ext in (".csv", ".tsv", ".json", ".xlsx"):
            discovered["data_tables"].append(p)
        elif ext in (".png", ".jpg", ".jpeg"):
            discovered["images"].append(p)
        elif ext in (".pptx", ".potx"):
            pptx_candidates.append(p)

    # Smartly classify remaining .pptx/.potx files
    for p in pptx_candidates:
        if discovered["template"] == p or discovered["starting_deck"] == p:
            continue
        if p.suffix.lower() == ".potx":
            if not discovered["template"]:
                discovered["template"] = p
                continue
        low = p.name.lower()
        if any(kw in low for kw in ("template", "master", "theme", "模板")):
            if not discovered["template"]:
                discovered["template"] = p
                continue
        if any(kw in low for kw in ("start", "draft", "deck", "existing", "slides", "v0", "初稿", "原稿")):
            if not discovered["starting_deck"]:
                discovered["starting_deck"] = p
                continue
        # Heuristic by slide count (supports both .pptx and .potx)
        try:
            n_slides = len(load_presentation_safe(p).slides)
            if n_slides <= 1 and not discovered["template"]:
                discovered["template"] = p
            elif not discovered["starting_deck"]:
                discovered["starting_deck"] = p
            elif not discovered["template"]:
                discovered["template"] = p
        except Exception:
            if not discovered["template"]:
                discovered["template"] = p

    return discovered


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Unified preflight inspector for academic PPT generation & surgical editing."
    )
    parser.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json.")
    parser.add_argument("--input-dir", type=str, default=None, help="Directory to auto-discover source files.")
    parser.add_argument("--pdf", action="append", default=[], help="Explicit paper PDF path (repeatable).")
    parser.add_argument("--text-material", action="append", default=[], help="Explicit .md/.txt/.tex path (repeatable).")
    parser.add_argument("--data-table", action="append", default=[], help="Explicit .csv/.tsv/.json data table path (repeatable).")
    parser.add_argument("--image", action="append", default=[], help="Explicit standalone image asset path (repeatable).")
    parser.add_argument("--template", type=str, default=None, help="Explicit .pptx template path.")
    parser.add_argument("--starting-deck", type=str, default=None, help="Explicit existing starting_deck.pptx path.")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for inspection artifacts.")
    parser.add_argument("--render-pages", action="store_true", help="Render PDF pages to PNG for visual layout verification.")
    parser.add_argument("--ocr-if-scanned", action="store_true", help="Run tesseract OCR if PDF appears scanned.")
    parser.add_argument("--page-dpi", type=int, default=130, help="DPI for rendered PDF page PNGs (default: 130).")
    parser.add_argument("--emit-skeleton", action="store_true", help="Emit a pre-populated draft_deck_plan.json skeleton to slash planning turns.")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    case_data: Dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        try:
            case_data = load_json(args.case_json)
        except Exception:
            case_data = {}

    cli_tools = detect_cli_tools()
    py_pkgs = detect_python_packages()
    sys_fonts = discover_system_fonts()

    input_dir = Path(args.input_dir) if args.input_dir else None
    auto = _auto_discover_inputs(input_dir, case_data) if input_dir else {
        "pdfs": [], "text_materials": [], "data_tables": [], "images": [], "template": None, "starting_deck": None
    }

    pdfs = [Path(p) for p in args.pdf] if args.pdf else auto["pdfs"]
    text_mats = [Path(p) for p in args.text_material] if args.text_material else auto["text_materials"]
    data_tbls = [Path(p) for p in args.data_table] if args.data_table else auto["data_tables"]
    images = [Path(p) for p in args.image] if args.image else auto["images"]
    template_path = Path(args.template) if args.template else auto["template"]
    starting_deck_path = Path(args.starting_deck) if args.starting_deck else auto["starting_deck"]

    # Extract constraints from case.json
    constraints = case_data.get("constraints") if isinstance(case_data.get("constraints"), dict) else {}
    max_slides = constraints.get("max_slides") or case_data.get("max_slides")
    min_slides = constraints.get("min_slides") or case_data.get("min_slides")
    duration_minutes = constraints.get("duration_minutes") or case_data.get("duration_minutes")
    audience = constraints.get("audience") or case_data.get("audience")
    language = constraints.get("language") or case_data.get("language")

    # Inspect all source materials
    papers_out = [
        _extract_pdf_text_and_catalog(
            p, out_dir, py_pkgs, cli_tools,
            render_pages=args.render_pages,
            ocr_if_scanned=args.ocr_if_scanned,
            page_dpi=args.page_dpi,
        )
        for p in pdfs
    ]
    texts_out = [_inspect_text_material(p) for p in text_mats if p.exists()]
    tables_out = [_inspect_data_table(p) for p in data_tbls if p.exists()]
    images_out = [_inspect_standalone_image(p) for p in images if p.exists()]

    # Build unified source ground truth
    all_catalog: List[Dict[str, Any]] = []
    all_claims: List[Dict[str, str]] = []
    all_terms: List[str] = []
    source_full_text_parts: List[str] = []
    needs_cjk = False

    for pinfo in papers_out:
        all_catalog.extend(pinfo.get("figure_table_catalog", []))
        all_claims.extend(pinfo.get("numeric_claims", []))
        all_terms.extend(pinfo.get("terminology_tokens", []))
        if pinfo.get("indexed_text_path") and Path(pinfo["indexed_text_path"]).exists():
            t = Path(pinfo["indexed_text_path"]).read_text(encoding="utf-8", errors="replace")
            source_full_text_parts.append(t)
            if contains_cjk(t[:5000]):
                needs_cjk = True
    for tinfo in texts_out:
        all_catalog.extend(tinfo.get("figure_table_catalog", []))
        all_claims.extend(tinfo.get("numeric_claims", []))
        for mt in tinfo.get("markdown_tables", []):
            all_claims.extend(mt.get("header_unit_claims", []))
        all_terms.extend(tinfo.get("terminology_tokens", []))
        if tinfo.get("contains_cjk"):
            needs_cjk = True
        p = Path(tinfo["path"])
        if p.exists():
            source_full_text_parts.append(p.read_text(encoding="utf-8", errors="replace"))
    for dinfo in tables_out:
        all_claims.extend(dinfo.get("numeric_claims", []))
        p = Path(dinfo["path"])
        if p.exists() and p.suffix.lower() != ".xlsx":
            source_full_text_parts.append(p.read_text(encoding="utf-8", errors="replace"))
        elif dinfo.get("sample_rows"):
            source_full_text_parts.append("\n".join(" ".join(str(c) for c in r) for r in dinfo["sample_rows"]))

    if isinstance(language, str) and any(k in language.lower() for k in ("zh", "cn", "chinese", "中文")):
        needs_cjk = True

    catalog_bases = {c["canonical_base"].lower() for c in all_catalog if c.get("canonical_base")}
    # Also include cited labels from source texts (for papers whose captions weren't block-matched)
    for pinfo in papers_out:
        for cit in pinfo.get("citations_in_text", []):
            catalog_bases.add(cit["canonical_base"].lower())
    for tinfo in texts_out:
        for cit in tinfo.get("citations_in_text", []):
            catalog_bases.add(cit["canonical_base"].lower())

    source_full_text_low = "\n".join(source_full_text_parts).lower()

    template_out = (
        _inspect_pptx_template(template_path, sys_fonts.get("families", []), needs_cjk=needs_cjk)
        if template_path
        else None
    )
    starting_deck_out = (
        _inspect_starting_deck(
            starting_deck_path,
            source_catalog_bases=catalog_bases,
            source_claims=all_claims,
            source_full_text_low=source_full_text_low,
            installed_fonts=sys_fonts.get("families", []),
            max_slides=int(max_slides) if max_slides is not None else None,
        )
        if starting_deck_path
        else None
    )

    recommended_mode = "edit" if (starting_deck_out and starting_deck_out.get("status") == "ok") else "create"
    term_counts = Counter(all_terms)

    report: Dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "case_id": case_data.get("case_id") or case_data.get("id"),
        "recommended_mode": recommended_mode,
        "constraints": {
            "min_slides": min_slides,
            "max_slides": max_slides,
            "duration_minutes": duration_minutes,
            "audience": audience,
            "language": language,
            "needs_cjk": needs_cjk,
        },
        "environment": {
            "cli_tools": cli_tools,
            "python_packages": py_pkgs,
            "system_fonts": {
                "available": sys_fonts["available"],
                "total_families": sys_fonts["total_families"],
                "cjk_families": sys_fonts["cjk_families"][:25],
                "latin_families": sys_fonts["latin_families"][:25],
            },
        },
        "papers": papers_out,
        "text_materials": texts_out,
        "data_tables": tables_out,
        "standalone_images": images_out,
        "template": template_out,
        "starting_deck": starting_deck_out,
        "pptx_inventory": {
            "template": (
                {
                    "path": template_out["path"],
                    "format": template_out.get("format"),
                    "aspect_ratio": template_out.get("aspect_ratio"),
                    "masters": template_out.get("masters", []),
                    "theme": template_out.get("theme", {}),
                    "layouts": template_out.get("layouts", []),
                }
                if template_out
                else None
            ),
            "starting_deck": (
                {
                    "path": starting_deck_out["path"],
                    "slide_count": starting_deck_out.get("slide_count", 0),
                    "masters": starting_deck_out.get("masters", []),
                    "theme": starting_deck_out.get("theme", {}),
                    "layouts": starting_deck_out.get("layouts", []),
                    "slides": starting_deck_out.get("slides", []),
                }
                if starting_deck_out
                else None
            ),
            "tabular_summaries": [
                {
                    "filename": t["filename"],
                    "format": t["format"],
                    "headers": t.get("headers", []),
                    "row_count": t.get("row_count", 0),
                    "numeric_columns": t.get("numeric_columns", []),
                    "column_stats": t.get("column_stats", {}),
                }
                for t in tables_out
            ],
        },
        "source_ground_truth": {
            "figure_table_catalog": all_catalog,
            "catalog_canonical_bases": sorted(catalog_bases),
            "numeric_claims_count": len(all_claims),
            "numeric_claims": all_claims[:500],
            "top_terminology": [tok for tok, _ in term_counts.most_common(60)],
        },
    }

    report_path = out_dir / "inspection_report.json"
    save_json(report_path, report)

    if args.emit_skeleton:
        source_mats = [p["path"] for p in papers_out] + [t["path"] for t in texts_out] + [d["path"] for d in tables_out]
        first_pdf = papers_out[0]["path"] if papers_out else None
        lang_val = language or ("zh" if needs_cjk else "en")
        draft: Dict[str, Any] = {
            "case_id": report["case_id"],
            "mode": recommended_mode,
            "deck_title": (
                starting_deck_out["slides"][0]["title"]
                if (starting_deck_out and starting_deck_out.get("slides"))
                else (case_data.get("title") or "Academic Presentation — Replace With Claim Title")
            ),
            "source_pdf": first_pdf,
            "source_materials": source_mats,
            "audience": audience or "academic_peer",
            "language": lang_val,
            "duration_minutes": duration_minutes or 10,
        }
        if recommended_mode == "edit" and starting_deck_out:
            diag = starting_deck_out.get("diagnostics") or {}
            suggested_hints: List[Dict[str, Any]] = []
            for item in diag.get("phantom_citations", []):
                suggested_hints.append({"slide": item["slide"], "issue": "phantom_citation", "detail": item["citation"]})
            for item in diag.get("casual_rounding_drift", []):
                suggested_hints.append({"slide": item["slide"], "issue": "casual_rounding_drift", "detail": f"{item['slide_value']} vs source {item['source_value']}"})
            for item in diag.get("numeric_or_unit_drift", []):
                suggested_hints.append({"slide": item["slide"], "issue": item["reason"], "detail": item["slide_value"]})
            for item in diag.get("leftover_placeholders", []):
                suggested_hints.append({"slide": item["slide"], "issue": "leftover_placeholder", "suggested_op": "fix_layout_defects"})
            for item in diag.get("image_aspect_distorted", []):
                suggested_hints.append({"slide": item["slide"], "issue": "image_aspect_distorted", "suggested_op": "fix_layout_defects"})
            for sn in diag.get("missing_notes_slides", []):
                suggested_hints.append({"slide": sn, "issue": "missing_notes", "suggested_op": "update_notes"})
            for item in diag.get("copy_pasted_notes_slides", []):
                suggested_hints.append({"slide": item["slide"], "issue": "copy_pasted_notes", "suggested_op": "update_notes"})
            # Keep edit_operations empty & clean (no literal 'TODO' stubs that could leak into slides/notes!)
            draft["edit_operations"] = []
            draft["_suggested_repairs_hint"] = suggested_hints
            draft["slides"] = [
                {
                    "slide_number": s["slide_number"],
                    "narrative_role": "title" if s["slide_number"] == 1 else "content",
                    "title": s["title"] or f"Slide {s['slide_number']}",
                    "evidence": (
                        []
                        if s["slide_number"] == 1
                        else (
                            [{"label": c, "section": "Starting deck baseline", "attribution": "preserved_from_starting_deck"} for c in (s.get("citations") or [])[:3]]
                            or [{"label": "Starting Deck Baseline", "section": "Preserved from starting deck", "attribution": "preserved_from_starting_deck"}]
                        )
                    ),
                }
                for s in starting_deck_out.get("slides", [])
            ]
        else:
            target_n = int(max_slides) if max_slides else 6
            target_n = max(4, min(target_n, 10))
            first_ds_id = re.sub(r"[^A-Za-z0-9_]+", "_", Path(tables_out[0]["path"]).stem).strip("_").lower() if tables_out else None
            skeleton_slides: List[Dict[str, Any]] = [
                {
                    "slide_number": 1,
                    "narrative_role": "title",
                    "layout": "title",
                    "title": "TODO: Core Claim Title (<=16 EN words / <=26 ZH chars)",
                    "subtitle": "TODO: Concise Subtitle",
                    "authors": "TODO: Authors",
                    "evidence": [],
                    "speaker_notes": {"opening_transition": "TODO: Opening framing."},
                },
                {
                    "slide_number": 2,
                    "narrative_role": "motivation_gap",
                    "layout": "two_column",
                    "title": "TODO: Motivation & Prior Gap",
                    "left_column": {"heading": "Prior Limitations", "bullets": ["TODO: Verified prior gap"]},
                    "right_column": {"heading": "Our Insight", "bullets": ["TODO: Core contribution"]},
                    "evidence": [{"label": "Sec. 1", "section": "Introduction", "page": 1, "attribution": "this_paper"}],
                    "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": ["TODO"]},
                },
                {
                    "slide_number": 3,
                    "narrative_role": "method_overview",
                    "layout": "method_flow",
                    "title": "TODO: Method Architecture & Pipeline",
                    "steps": [{"title": "Step 1", "detail": "TODO"}, {"title": "Step 2", "detail": "TODO"}, {"title": "Step 3", "detail": "TODO"}],
                    "evidence": [{"label": "Sec. 2", "section": "Methodology", "page": 2, "asset_kind": "schematic_diagram", "attribution": "this_paper"}],
                    "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": ["TODO"]},
                },
            ]
            if first_ds_id:
                skeleton_slides.append(
                    {
                        "slide_number": 4,
                        "narrative_role": "main_results",
                        "layout": "chart_with_takeaways",
                        "title": "TODO: Verified Quantitative Result",
                        "chart": {"chart_type": "column_clustered", "data_source_id": first_ds_id, "data_source_ref": "Table 1", "title": "TODO Chart Title"},
                        "bullets": ["TODO: Exact verified metric & unit"],
                        "evidence": [{"label": "Table 1", "section": "Results", "asset_kind": "native_chart", "attribution": "this_paper"}],
                        "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": ["TODO"]},
                    }
                )
            else:
                skeleton_slides.append(
                    {
                        "slide_number": 4,
                        "narrative_role": "main_results",
                        "layout": "table",
                        "title": "TODO: Primary Quantitative Comparison",
                        "table": {"headers": ["Method", "Metric"], "rows": [["Baseline", "TODO"], ["Ours", "TODO"]], "highlight_rows": [1]},
                        "evidence": [{"label": "Table 1", "section": "Results", "attribution": "this_paper"}],
                        "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": ["TODO"]},
                    }
                )
            skeleton_slides.append(
                {
                    "slide_number": len(skeleton_slides) + 1,
                    "narrative_role": "limitations_future",
                    "layout": "takeaways_limitations",
                    "title": "TODO: Verified Contributions & Scope Boundaries",
                    "takeaways": ["TODO: Key verified result"],
                    "limitations": ["TODO: Explicit condition/limitation"],
                    "evidence": [{"label": "Limitations", "section": "Limitations", "attribution": "this_paper"}],
                    "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": ["TODO"]},
                }
            )
            draft["slides"] = skeleton_slides[:target_n]
            draft["_available_assets_hint"] = [c["label"] for c in all_catalog[:15]]
            draft["_available_datasets_hint"] = [
                re.sub(r"[^A-Za-z0-9_]+", "_", Path(d["path"]).stem).strip("_").lower() for d in tables_out
            ]

        skel_path = out_dir / "draft_deck_plan.json"
        save_json(skel_path, draft)
        print(f"[inspect_workspace] skeleton emitted -> {skel_path}")

    print(
        f"[inspect_workspace] mode={recommended_mode} | papers={len(papers_out)} | "
        f"texts={len(texts_out)} | tables={len(tables_out)} | images={len(images_out)} | "
        f"catalog={len(all_catalog)} | template={'yes' if template_out else 'no'} | "
        f"starting_deck={'yes(' + str(starting_deck_out['slide_count']) + ' slides)' if starting_deck_out else 'no'}"
    )
    if starting_deck_out and starting_deck_out.get("status") == "ok":
        d = starting_deck_out["diagnostics"]
        print(
            f"  [starting_deck diagnostics] phantom_cits={len(d['phantom_citations'])} | "
            f"num_drift={len(d['numeric_or_unit_drift'])} | rounding={len(d['casual_rounding_drift'])} | "
            f"missing_notes={len(d['missing_notes_slides'])} | copy_notes={len(d['copy_pasted_notes_slides'])} | "
            f"junk_ph={len(d['leftover_placeholders'])} | distorted_img={len(d['image_aspect_distorted'])}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
