#!/usr/bin/env python3
"""Unified preflight inspector for paper-to-academic-ppt tasks.

Inspects:
  1. Runtime environment (Python packages, CLI tools, system fonts via fc-list)
  2. Source research paper PDF(s) (page-indexed text, sections, figure/table
     catalog with captions & bboxes, embedded images, numeric+unit index,
     encrypted/scanned/OCR diagnostics)
  3. Target .pptx template (dimensions, masters, layouts, placeholders, theme
     colors/fonts, font compatibility & substitution map)
  4. Optional starting .pptx deck (slide contents, notes, tables, images, and
     pre-edit discrepancy diagnostics against the paper)
  5. Optional Harbor /input/case.json contract summary

Outputs JSON + readable text summaries into --out-dir.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    contains_cjk,
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    extract_citations,
    extract_numeric_claims,
    import_pymupdf,
    load_json,
    load_presentation_safe,
    normalize_citation_label,
    resolve_font_family,
    save_json,
    save_text,
    text_overlap_metrics,
)

# Caption line patterns (start of block / paragraph)
CAPTION_START_RE = re.compile(
    r"^\s*(?:"
    r"(?P<en_kind>Extended\s+Data\s+Figs?\.?|Supplementary\s+Figs?\.?|Supplementary\s+Tables?|Figures?|Figs?\.?|Tables?|Tabs?\.?)"
    r"\s*(?P<en_id>[SA]?\d+(?:\.\d+)?)\s*[:.\-–—\uFF1A]?\s*(?P<en_rest>.*)"
    r"|"
    r"(?P<zh_kind>附图|附表|图|表)\s*(?P<zh_id>[SA]?\d+(?:\.\d+)?)\s*[:.\-–—\uFF1A]?\s*(?P<zh_rest>.*)"
    r")$",
    re.IGNORECASE,
)

SECTION_HEADING_RE = re.compile(
    r"^\s*(?:"
    r"(?:\d+(?:\.\d+){0,2}|[IVX]+)\s*\.?\s+[A-Z\u4e00-\u9fff][^\n]{1,90}"
    r"|"
    r"(?:Abstract|Introduction|Background|Related\s+Work|Methods?|Methodology|Materials?\s+and\s+Methods?|"
    r"Experimental(?:\s+Setup|\s+Section)?|Experiments?|Results?(?:\s+and\s+Discussion)?|"
    r"Discussion|Limitations?|Conclusion(?:s)?|References|Appendix|Acknowledgments?|Supporting\s+Information|"
    r"摘要|引言|绪论|相关工作|研究背景|方法|研究方法|实验|实验设置|结果|结果与讨论|讨论|局限性|结论|总结|参考文献|附录)"
    r")\s*$",
    re.IGNORECASE,
)

SCHEMATIC_KEYWORDS = (
    "schematic",
    "overview",
    "architecture",
    "pipeline",
    "workflow",
    "framework",
    "diagram",
    "illustration",
    "concept",
    "mechanism",
    "model structure",
    "block diagram",
    "示意图",
    "框架",
    "架构",
    "流程图",
    "原理图",
    "结构图",
    "概览",
)

EXPERIMENTAL_KEYWORDS = (
    "accuracy",
    "ablation",
    "benchmark",
    "curve",
    "spectra",
    "spectrum",
    "measured",
    "experiment",
    "performance",
    "comparison",
    "loss",
    "latency",
    "throughput",
    "xrd",
    "xps",
    "ftir",
    "raman",
    "cv ",
    "lsv",
    "eis",
    "plot",
    "distribution",
    "correlation",
    "error bar",
    "p <",
    "r2",
    "r²",
    "曲线",
    "实验",
    "性能",
    "对比",
    "消融",
    "分布",
    "测试",
    "表征",
    "光谱",
)

MICROSCOPY_KEYWORDS = (
    "sem",
    "tem",
    "hrtem",
    "afm",
    "stm",
    "micrograph",
    "microscopy",
    "fluorescence",
    "photograph",
    "optical image",
    "电镜",
    "显微",
    "照片",
)


def _has_keyword(text_low: str, keywords: Tuple[str, ...]) -> bool:
    for kw in keywords:
        # Short ASCII acronyms (<=5 chars, pure letters) must match whole words to avoid e.g. 'tem' in 'temperature'
        if kw.isascii() and len(kw.strip()) <= 5 and kw.strip().isalpha():
            if re.search(r"\b" + re.escape(kw.strip()) + r"\b", text_low):
                return True
        else:
            if kw in text_low:
                return True
    return False


def classify_caption_kind(canonical_kind: str, caption_text: str) -> str:
    """Heuristically classify a figure/table asset kind from its caption."""
    if "Table" in canonical_kind:
        return "table"
    low = caption_text.lower()
    if _has_keyword(low, MICROSCOPY_KEYWORDS):
        return "microscopy_or_photo"
    has_exp = _has_keyword(low, EXPERIMENTAL_KEYWORDS)
    has_sch = _has_keyword(low, SCHEMATIC_KEYWORDS)
    if has_sch and not has_exp:
        return "schematic_diagram"
    if has_exp and not has_sch:
        return "experimental_plot"
    if has_sch and has_exp:
        return "mixed_schematic_and_data"
    return "figure_unclassified"


def classify_attribution(caption_text: str) -> str:
    """Detect cues that a figure/table reproduces prior work."""
    low = caption_text.lower()
    prior_cues = (
        "adapted from",
        "reproduced from",
        "reprinted from",
        "taken from",
        "modified from",
        "courtesy of",
        "ref.",
        "改编自",
        "引自",
        "转载自",
    )
    if any(c in low for c in prior_cues):
        return "prior_work_or_adapted"
    return "this_paper"


def _run_tesseract_ocr(image_path: Path, tesseract_bin: str) -> str:
    """Run tesseract OCR on a single image, trying eng+chi_sim then eng."""
    for lang in ("eng+chi_sim", "eng"):
        try:
            proc = subprocess.run(
                [tesseract_bin, str(image_path), "stdout", "-l", lang],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=45,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout
        except Exception:
            continue
    return ""


def inspect_pdf(
    pdf_path: Path,
    out_dir: Path,
    cli_tools: Dict[str, Optional[str]],
    py_pkgs: Dict[str, bool],
    render_pages: bool = False,
    ocr_if_scanned: bool = False,
    render_dpi: int = 120,
    max_pages: int = 100,
) -> Dict[str, Any]:
    """Extract text, structure, figure/table catalog, images, and diagnostics from a PDF."""
    result: Dict[str, Any] = {
        "path": str(pdf_path),
        "exists": pdf_path.exists(),
        "status": "unknown",
        "extraction_method": None,
        "page_count": 0,
        "encrypted": False,
        "is_likely_scanned": False,
        "ocr_applied": False,
        "contains_cjk": False,
        "metadata": {},
        "sections": [],
        "figure_table_catalog": [],
        "embedded_images_summary": [],
        "pages": [],
        "page_previews": [],
        "limitations": [],
        "warnings": [],
    }

    if not pdf_path.exists():
        result["status"] = "missing_file"
        result["limitations"].append(f"PDF file not found: {pdf_path}")
        return result

    pages_data: List[Dict[str, Any]] = []
    fitz_doc = None

    # Tier 1: PyMuPDF — richest metadata, bboxes, images, vector regions
    if py_pkgs.get("pymupdf"):
        try:
            fitz = import_pymupdf()

            fitz_doc = fitz.open(str(pdf_path))
            if getattr(fitz_doc, "needs_pass", False) or getattr(fitz_doc, "is_encrypted", False):
                # Attempt empty password unlock (some PDFs have owner password only)
                unlocked = False
                try:
                    unlocked = bool(fitz_doc.authenticate(""))
                except Exception:
                    unlocked = False
                if not unlocked:
                    result["encrypted"] = True
                    result["status"] = "encrypted_pdf"
                    result["limitations"].append(
                        "PDF is password-encrypted and cannot be opened without credentials."
                    )
                    fitz_doc.close()
                    return result

            result["extraction_method"] = "pymupdf"
            result["page_count"] = len(fitz_doc)
            meta = fitz_doc.metadata or {}
            result["metadata"] = {k: v for k, v in meta.items() if v}

            pages_to_scan = min(len(fitz_doc), max_pages)
            if len(fitz_doc) > max_pages:
                result["warnings"].append(f"PDF has {len(fitz_doc)} pages; indexed first {max_pages} pages.")
            for page_idx in range(pages_to_scan):
                page = fitz_doc[page_idx]
                rect = page.rect
                text = page.get_text("text") or ""
                blocks_raw = page.get_text("blocks") or []
                text_blocks = []
                for b in blocks_raw:
                    if len(b) >= 5 and isinstance(b[4], str) and b[4].strip():
                        text_blocks.append(
                            {
                                "bbox_pt": [round(float(b[0]), 1), round(float(b[1]), 1), round(float(b[2]), 1), round(float(b[3]), 1)],
                                "bbox_norm": [
                                    round(float(b[0]) / max(rect.width, 1.0), 4),
                                    round(float(b[1]) / max(rect.height, 1.0), 4),
                                    round(float(b[2]) / max(rect.width, 1.0), 4),
                                    round(float(b[3]) / max(rect.height, 1.0), 4),
                                ],
                                "text": b[4].strip(),
                            }
                        )

                # Embedded raster images on this page
                img_infos = []
                try:
                    for img in page.get_images(full=True):
                        xref = img[0]
                        img_w, img_h = img[2], img[3]
                        rects = page.get_image_rects(xref)
                        bbox_pt = None
                        bbox_norm = None
                        if rects:
                            r0 = rects[0]
                            bbox_pt = [round(r0.x0, 1), round(r0.y0, 1), round(r0.x1, 1), round(r0.y1, 1)]
                            bbox_norm = [
                                round(r0.x0 / max(rect.width, 1.0), 4),
                                round(r0.y0 / max(rect.height, 1.0), 4),
                                round(r0.x1 / max(rect.width, 1.0), 4),
                                round(r0.y1 / max(rect.height, 1.0), 4),
                            ]
                        if img_w >= 40 and img_h >= 40:
                            img_infos.append(
                                {
                                    "page": page_idx + 1,
                                    "xref": xref,
                                    "pixel_width": img_w,
                                    "pixel_height": img_h,
                                    "bbox_pt": bbox_pt,
                                    "bbox_norm": bbox_norm,
                                }
                            )
                except Exception:
                    pass

                # Vector drawing density hint (helps detect vector plots/charts)
                drawing_count = 0
                try:
                    drawing_count = len(page.get_drawings())
                except Exception:
                    drawing_count = 0

                pages_data.append(
                    {
                        "page": page_idx + 1,
                        "width_pt": round(float(rect.width), 1),
                        "height_pt": round(float(rect.height), 1),
                        "char_count": len(text.strip()),
                        "text": text,
                        "blocks": text_blocks,
                        "embedded_images": img_infos,
                        "vector_drawing_count": drawing_count,
                    }
                )
        except Exception as exc:
            result["warnings"].append(f"PyMuPDF failed ({type(exc).__name__}: {exc}); trying fallback.")
            if fitz_doc is not None:
                try:
                    fitz_doc.close()
                except Exception:
                    pass
                fitz_doc = None

    # Tier 2: pdfplumber fallback
    if not pages_data and py_pkgs.get("pdfplumber"):
        try:
            import pdfplumber  # type: ignore

            with pdfplumber.open(str(pdf_path)) as doc:
                result["extraction_method"] = "pdfplumber"
                result["page_count"] = len(doc.pages)
                for idx, page in enumerate(doc.pages):
                    text = page.extract_text() or ""
                    pages_data.append(
                        {
                            "page": idx + 1,
                            "width_pt": round(float(page.width), 1),
                            "height_pt": round(float(page.height), 1),
                            "char_count": len(text.strip()),
                            "text": text,
                            "blocks": [],
                            "embedded_images": [],
                            "vector_drawing_count": 0,
                        }
                    )
        except Exception as exc:
            err_s = str(exc).lower()
            if "encrypt" in err_s or "password" in err_s:
                result["encrypted"] = True
                result["status"] = "encrypted_pdf"
                result["limitations"].append(f"PDF appears encrypted: {exc}")
                return result
            result["warnings"].append(f"pdfplumber failed ({type(exc).__name__}: {exc}); trying fallback.")

    # Tier 3: pypdf fallback
    if not pages_data and py_pkgs.get("pypdf"):
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(str(pdf_path))
            if reader.is_encrypted:
                dec = 0
                try:
                    dec = reader.decrypt("")
                except Exception:
                    dec = 0
                if not dec:
                    result["encrypted"] = True
                    result["status"] = "encrypted_pdf"
                    result["limitations"].append(
                        "PDF is encrypted and could not be decrypted with empty password."
                    )
                    return result
            result["extraction_method"] = "pypdf"
            result["page_count"] = len(reader.pages)
            for idx, page in enumerate(reader.pages):
                text = page.extract_text() or ""
                box = page.mediabox
                pages_data.append(
                    {
                        "page": idx + 1,
                        "width_pt": round(float(box.width), 1),
                        "height_pt": round(float(box.height), 1),
                        "char_count": len(text.strip()),
                        "text": text,
                        "blocks": [],
                        "embedded_images": [],
                        "vector_drawing_count": 0,
                    }
                )
        except Exception as exc:
            result["warnings"].append(f"pypdf failed ({type(exc).__name__}: {exc}); trying pdftotext.")

    # Tier 4: pdftotext CLI fallback
    if not pages_data and cli_tools.get("pdftotext"):
        try:
            proc = subprocess.run(
                [cli_tools["pdftotext"], "-layout", str(pdf_path), "-"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
            if proc.returncode == 0:
                raw_pages = proc.stdout.split("\f")
                if raw_pages and not raw_pages[-1].strip():
                    raw_pages = raw_pages[:-1]
                result["extraction_method"] = "pdftotext"
                result["page_count"] = len(raw_pages)
                for idx, txt in enumerate(raw_pages):
                    pages_data.append(
                        {
                            "page": idx + 1,
                            "width_pt": 612.0,
                            "height_pt": 792.0,
                            "char_count": len(txt.strip()),
                            "text": txt,
                            "blocks": [],
                            "embedded_images": [],
                            "vector_drawing_count": 0,
                        }
                    )
            else:
                if "password" in proc.stderr.lower() or "encrypted" in proc.stderr.lower():
                    result["encrypted"] = True
                    result["status"] = "encrypted_pdf"
                    result["limitations"].append("pdftotext reported encrypted PDF.")
                    return result
                result["warnings"].append(f"pdftotext failed: {proc.stderr.strip()}")
        except Exception as exc:
            result["warnings"].append(f"pdftotext error: {exc}")

    if not pages_data:
        result["status"] = "unreadable_pdf"
        result["limitations"].append(
            "Unable to extract text from PDF via PyMuPDF, pdfplumber, pypdf, or pdftotext."
        )
        return result

    # Detect scanned / low-text PDF
    avg_chars = sum(p["char_count"] for p in pages_data) / max(len(pages_data), 1)
    low_text_pages = [p["page"] for p in pages_data if p["char_count"] < 60]
    if avg_chars < 80 or (len(pages_data) >= 2 and len(low_text_pages) >= len(pages_data) * 0.7):
        result["is_likely_scanned"] = True
        result["warnings"].append(
            f"PDF has very low extractable text (avg {avg_chars:.1f} chars/page; low-text pages: {low_text_pages}). "
            "Likely scanned image PDF or outlined fonts."
        )

    # Render page previews if requested OR needed for OCR
    need_page_imgs = render_pages or (ocr_if_scanned and result["is_likely_scanned"])
    page_img_dir = out_dir / "pdf_pages"
    rendered_paths: Dict[int, Path] = {}
    if need_page_imgs:
        page_img_dir.mkdir(parents=True, exist_ok=True)
        if fitz_doc is not None:
            for p_idx in range(len(fitz_doc)):
                out_png = page_img_dir / f"page_{p_idx + 1:03d}.png"
                pix = fitz_doc[p_idx].get_pixmap(dpi=render_dpi, alpha=False)
                pix.save(str(out_png))
                rendered_paths[p_idx + 1] = out_png
                result["page_previews"].append(
                    {
                        "page": p_idx + 1,
                        "path": str(out_png),
                        "pixel_width": pix.width,
                        "pixel_height": pix.height,
                        "dpi": render_dpi,
                    }
                )
        elif cli_tools.get("pdftoppm"):
            prefix = page_img_dir / "page"
            subprocess.run(
                [cli_tools["pdftoppm"], "-png", "-r", str(render_dpi), str(pdf_path), str(prefix)],
                capture_output=True,
                check=False,
                timeout=60,
            )
            for idx, png in enumerate(sorted(page_img_dir.glob("page-*.png")), start=1):
                rendered_paths[idx] = png
                result["page_previews"].append({"page": idx, "path": str(png), "dpi": render_dpi})

    # OCR fallback if scanned
    if result["is_likely_scanned"]:
        if ocr_if_scanned and cli_tools.get("tesseract") and rendered_paths:
            tesseract_bin = cli_tools["tesseract"]
            assert tesseract_bin is not None
            ocr_hits = 0
            for p in pages_data:
                if p["char_count"] < 80 and p["page"] in rendered_paths:
                    ocr_txt = _run_tesseract_ocr(rendered_paths[p["page"]], tesseract_bin)
                    if ocr_txt.strip():
                        p["text"] = ocr_txt
                        p["char_count"] = len(ocr_txt.strip())
                        p["ocr_used"] = True
                        ocr_hits += 1
            if ocr_hits > 0:
                result["ocr_applied"] = True
                result["extraction_method"] = f"{result['extraction_method']}+tesseract_ocr"
                result["limitations"].append(
                    f"Applied Tesseract OCR on {ocr_hits} low-text pages; verify critical numbers, units, and formulas against page images."
                )
        else:
            result["limitations"].append(
                "PDF appears scanned/image-only and OCR was not applied; inspect rendered page PNGs or rerun with --ocr-if-scanned."
            )

    if fitz_doc is not None:
        try:
            fitz_doc.close()
        except Exception:
            pass

    # Analyze structure: sections, figure/table captions, numbers, CJK detection
    full_text_parts: List[str] = []
    catalog_seen = set()
    numbers_index: Dict[str, List[Dict[str, Any]]] = {}

    for p in pages_data:
        pno = p["page"]
        txt = p["text"]
        full_text_parts.append(f"=== PAGE {pno} ===\n{txt.strip()}\n")
        if not result["contains_cjk"] and contains_cjk(txt):
            result["contains_cjk"] = True

        # Record embedded images summary
        for im in p.get("embedded_images", []):
            result["embedded_images_summary"].append(im)

        # Detect section headings
        for raw_line in txt.splitlines():
            line = raw_line.strip()
            if not line or len(line) > 100:
                continue
            if SECTION_HEADING_RE.match(line):
                # Avoid lines ending with sentence punctuation (usually body text)
                if not line.endswith((".", "。", ",", ";")):
                    result["sections"].append({"page": pno, "heading": line})

        # Detect Figure / Table captions (prefer PyMuPDF blocks for accurate bbox)
        block_sources: List[Tuple[str, Optional[List[float]], Optional[List[float]]]] = []
        if p.get("blocks"):
            for blk in p["blocks"]:
                merged = re.sub(r"\s+", " ", blk["text"]).strip()
                block_sources.append((merged, blk["bbox_pt"], blk["bbox_norm"]))
        else:
            for line in txt.splitlines():
                s = line.strip()
                if s:
                    block_sources.append((s, None, None))

        for blk_text, bbox_pt, bbox_norm in block_sources:
            m = CAPTION_START_RE.match(blk_text)
            if not m:
                continue
            kind_raw = m.group("en_kind") or m.group("zh_kind") or ""
            id_raw = m.group("en_id") or m.group("zh_id") or ""
            rest = (m.group("en_rest") or m.group("zh_rest") or "").strip()
            # Filter out tiny in-paragraph references (captions usually have descriptive text or follow separator)
            if len(rest) < 6 and len(blk_text) < 20:
                continue
            norm = normalize_citation_label(kind_raw, id_raw)
            key = (norm["canonical_base"].lower(), pno)
            if key in catalog_seen:
                continue
            catalog_seen.add(key)
            result["figure_table_catalog"].append(
                {
                    "canonical_label": norm["canonical"],
                    "canonical_base": norm["canonical_base"],
                    "kind": norm["kind"],
                    "id": norm["id"],
                    "page": pno,
                    "caption": blk_text[:450],
                    "suggested_asset_kind": classify_caption_kind(norm["kind"], blk_text),
                    "suggested_attribution": classify_attribution(blk_text),
                    "caption_bbox_pt": bbox_pt,
                    "caption_bbox_norm": bbox_norm,
                }
            )

        # Also harvest inline citations (in case a figure has no parsed text caption block)
        p["inline_citations"] = extract_citations(txt)

        # Extract numbers + units on this page
        nums = extract_numeric_claims(txt)
        p["numeric_claim_count"] = len(nums)
        numbers_index[str(pno)] = nums

    # Compact per-page summary (full text saved separately to keep main JSON compact)
    for p in pages_data:
        result["pages"].append(
            {
                "page": p["page"],
                "width_pt": p["width_pt"],
                "height_pt": p["height_pt"],
                "char_count": p["char_count"],
                "embedded_image_count": len(p.get("embedded_images", [])),
                "vector_drawing_count": p.get("vector_drawing_count", 0),
                "numeric_claim_count": p.get("numeric_claim_count", 0),
                "inline_citations": [c["canonical"] for c in p.get("inline_citations", [])],
                "ocr_used": bool(p.get("ocr_used", False)),
                "excerpt": re.sub(r"\s+", " ", p["text"]).strip()[:240],
            }
        )

    # Save full text & numbers index to out_dir
    stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", pdf_path.stem)
    full_text_path = out_dir / f"{stem}_indexed_text.txt"
    pages_json_path = out_dir / f"{stem}_pages.json"
    numbers_json_path = out_dir / f"{stem}_numbers_index.json"
    save_text(full_text_path, "\n".join(full_text_parts))
    save_json(
        pages_json_path,
        [
            {
                "page": p["page"],
                "width_pt": p["width_pt"],
                "height_pt": p["height_pt"],
                "text": p["text"],
                "blocks": p.get("blocks", []),
            }
            for p in pages_data
        ],
    )
    save_json(numbers_json_path, numbers_index)

    result["artifacts"] = {
        "indexed_text_path": str(full_text_path),
        "pages_json_path": str(pages_json_path),
        "numbers_index_path": str(numbers_json_path),
    }
    result["status"] = "ok_with_limitations" if result["limitations"] else "ok"
    return result


def _parse_pptx_theme_xml(pptx_path: Path) -> Dict[str, Any]:
    """Read theme colors and major/minor fonts directly from ppt/theme/theme*.xml."""
    theme_info: Dict[str, Any] = {
        "major_font_latin": None,
        "minor_font_latin": None,
        "major_font_ea": None,
        "minor_font_ea": None,
        "color_scheme": {},
    }
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            theme_files = [n for n in zf.namelist() if re.match(r"ppt/theme/theme\d+\.xml$", n)]
            if not theme_files:
                return theme_info
            root = ET.fromstring(zf.read(theme_files[0]))
            ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            clr_scheme = root.find(".//a:clrScheme", ns)
            if clr_scheme is not None:
                for child in clr_scheme:
                    tag = child.tag.split("}")[-1]
                    srgb = child.find("a:srgbClr", ns)
                    sys_clr = child.find("a:sysClr", ns)
                    if srgb is not None and srgb.attrib.get("val"):
                        theme_info["color_scheme"][tag] = "#" + srgb.attrib["val"].upper()
                    elif sys_clr is not None and sys_clr.attrib.get("lastClr"):
                        theme_info["color_scheme"][tag] = "#" + sys_clr.attrib["lastClr"].upper()

            font_scheme = root.find(".//a:fontScheme", ns)
            if font_scheme is not None:
                major = font_scheme.find("a:majorFont", ns)
                minor = font_scheme.find("a:minorFont", ns)
                if major is not None:
                    lat = major.find("a:latin", ns)
                    ea = major.find("a:ea", ns)
                    if lat is not None and lat.attrib.get("typeface"):
                        theme_info["major_font_latin"] = lat.attrib["typeface"]
                    if ea is not None and ea.attrib.get("typeface"):
                        theme_info["major_font_ea"] = ea.attrib["typeface"]
                if minor is not None:
                    lat = minor.find("a:latin", ns)
                    ea = minor.find("a:ea", ns)
                    if lat is not None and lat.attrib.get("typeface"):
                        theme_info["minor_font_latin"] = lat.attrib["typeface"]
                    if ea is not None and ea.attrib.get("typeface"):
                        theme_info["minor_font_ea"] = ea.attrib["typeface"]
    except Exception:
        pass
    return theme_info


def inspect_pptx(
    pptx_path: Path,
    installed_fonts: List[str],
    needs_cjk: bool = False,
    inspect_slides_detail: bool = False,
) -> Dict[str, Any]:
    """Inspect a .pptx template or starting deck (dimensions, layouts, placeholders, theme, slides)."""
    info: Dict[str, Any] = {
        "path": str(pptx_path),
        "exists": pptx_path.exists(),
        "status": "unknown",
        "slide_width_in": None,
        "slide_height_in": None,
        "slide_width_pt": None,
        "slide_height_pt": None,
        "aspect_ratio": None,
        "theme": {},
        "layouts": [],
        "existing_slide_count": 0,
        "insufficient_placeholders": False,
        "fonts_found": [],
        "font_compatibility": [],
        "slides": [],
        "warnings": [],
    }
    if not pptx_path.exists():
        info["status"] = "missing_file"
        return info

    try:
        from pptx import Presentation  # type: ignore
    except Exception as exc:
        info["status"] = "python_pptx_missing"
        info["warnings"].append(f"python-pptx unavailable: {exc}")
        return info

    try:
        prs = load_presentation_safe(pptx_path)
    except Exception as exc:
        info["status"] = "unreadable_pptx"
        info["warnings"].append(f"Failed to open pptx/potx: {exc}")
        return info

    info["slide_masters"] = [
        {"index": m_idx, "name": getattr(m, "name", f"Master {m_idx}"), "layout_count": len(m.slide_layouts)}
        for m_idx, m in enumerate(prs.slide_masters)
    ]

    emu_per_in = 914400.0
    emu_per_pt = 12700.0
    w_in = round(prs.slide_width / emu_per_in, 3)
    h_in = round(prs.slide_height / emu_per_in, 3)
    w_pt = round(prs.slide_width / emu_per_pt, 1)
    h_pt = round(prs.slide_height / emu_per_pt, 1)
    info["slide_width_in"] = w_in
    info["slide_height_in"] = h_in
    info["slide_width_pt"] = w_pt
    info["slide_height_pt"] = h_pt
    ratio = w_in / max(h_in, 0.1)
    if abs(ratio - 16 / 9) < 0.08:
        info["aspect_ratio"] = "16:9"
    elif abs(ratio - 4 / 3) < 0.08:
        info["aspect_ratio"] = "4:3"
    else:
        info["aspect_ratio"] = f"{ratio:.2f}:1"

    theme = _parse_pptx_theme_xml(pptx_path)
    info["theme"] = theme

    fonts_used = set()
    for fk in ("major_font_latin", "minor_font_latin", "major_font_ea", "minor_font_ea"):
        fv = theme.get(fk)
        if fv:
            fonts_used.add(fv)

    has_title_and_body_layout = False
    for l_idx, layout in enumerate(prs.slide_layouts):
        phs = []
        ph_types = set()
        for ph in layout.placeholders:
            ph_type_str = str(ph.placeholder_format.type)
            ph_types.add(ph_type_str)
            phs.append(
                {
                    "idx": ph.placeholder_format.idx,
                    "type": ph_type_str,
                    "name": ph.name,
                    "left_in": round(ph.left / emu_per_in, 2),
                    "top_in": round(ph.top / emu_per_in, 2),
                    "width_in": round(ph.width / emu_per_in, 2),
                    "height_in": round(ph.height / emu_per_in, 2),
                    "bbox_in": [
                        round(ph.left / emu_per_in, 2),
                        round(ph.top / emu_per_in, 2),
                        round(ph.width / emu_per_in, 2),
                        round(ph.height / emu_per_in, 2),
                    ],
                }
            )
            if ph.has_text_frame:
                for para in ph.text_frame.paragraphs:
                    if para.font and para.font.name:
                        fonts_used.add(para.font.name)
        has_title = any("TITLE" in t for t in ph_types)
        has_body = any(("BODY" in t or "OBJECT" in t) for t in ph_types)
        if has_title and has_body:
            has_title_and_body_layout = True
        info["layouts"].append(
            {
                "index": l_idx,
                "name": layout.name,
                "placeholder_count": len(phs),
                "placeholders": phs,
            }
        )

    if not has_title_and_body_layout:
        info["insufficient_placeholders"] = True
        info["warnings"].append(
            "Template lacks a standard Title+Body/Object slide layout; builder will use safe bounded-frame fallback while preserving template master/theme."
        )

    info["existing_slide_count"] = len(prs.slides)

    # Inspect existing slides (always extract fonts; full detail if starting deck or requested)
    for s_idx, slide in enumerate(prs.slides, start=1):
        slide_texts: List[str] = []
        shapes_summary: List[Dict[str, Any]] = []
        tables_summary: List[Dict[str, Any]] = []
        charts_summary: List[Dict[str, Any]] = []
        images_summary: List[Dict[str, Any]] = []
        title_text = ""

        for sh_idx, shape in enumerate(slide.shapes):
            sh_rec: Dict[str, Any] = {
                "shape_index": sh_idx,
                "shape_id": getattr(shape, "shape_id", None),
                "name": shape.name,
                "shape_type": str(shape.shape_type),
                "is_placeholder": bool(shape.is_placeholder),
                "left_in": round(shape.left / emu_per_in, 2),
                "top_in": round(shape.top / emu_per_in, 2),
                "width_in": round(shape.width / emu_per_in, 2),
                "height_in": round(shape.height / emu_per_in, 2),
                "bbox_in": [
                    round(shape.left / emu_per_in, 2),
                    round(shape.top / emu_per_in, 2),
                    round(shape.width / emu_per_in, 2),
                    round(shape.height / emu_per_in, 2),
                ],
            }
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    slide_texts.append(txt)
                    if not title_text and (
                        shape == slide.shapes.title
                        or (shape.is_placeholder and "TITLE" in str(shape.placeholder_format.type))
                    ):
                        title_text = txt
                font_sizes = []
                for para in shape.text_frame.paragraphs:
                    if para.font and para.font.name:
                        fonts_used.add(para.font.name)
                    if para.font and para.font.size:
                        font_sizes.append(round(para.font.size.pt, 1))
                    for run in para.runs:
                        if run.font and run.font.name:
                            fonts_used.add(run.font.name)
                        if run.font and run.font.size:
                            font_sizes.append(round(run.font.size.pt, 1))
                sh_rec["text"] = txt[:500]
                sh_rec["text_preview"] = txt[:160]
                sh_rec["font_sizes_pt"] = sorted(set(font_sizes))
            if getattr(shape, "has_chart", False):
                try:
                    ch = shape.chart
                    c_title = ch.chart_title.text_frame.text.strip() if ch.has_title else ""
                    charts_summary.append(
                        {
                            "shape_index": sh_idx,
                            "shape_id": getattr(shape, "shape_id", None),
                            "chart_type": str(ch.chart_type),
                            "title": c_title,
                            "series_count": len(ch.series),
                        }
                    )
                except Exception:
                    pass
            if shape.has_table:
                tbl = shape.table
                rows = []
                for r in tbl.rows:
                    row_vals = [c.text.strip() for c in r.cells]
                    rows.append(row_vals)
                    slide_texts.append(" | ".join(row_vals))
                tables_summary.append(
                    {
                        "shape_index": sh_idx,
                        "rows": len(tbl.rows),
                        "cols": len(tbl.columns),
                        "preview": rows[:8],
                    }
                )
            if str(shape.shape_type).endswith("PICTURE (13)") or "PICTURE" in str(shape.shape_type):
                images_summary.append(
                    {
                        "shape_index": sh_idx,
                        "name": shape.name,
                        "width_in": sh_rec["width_in"],
                        "height_in": sh_rec["height_in"],
                    }
                )
            if inspect_slides_detail:
                shapes_summary.append(sh_rec)

        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        if inspect_slides_detail:
            combined_slide_text = "\n".join(slide_texts)
            overlap = text_overlap_metrics(combined_slide_text, notes_text) if notes_text else None
            info["slides"].append(
                {
                    "slide_number": s_idx,
                    "layout_name": slide.slide_layout.name if slide.slide_layout else None,
                    "title": title_text,
                    "text_joined": combined_slide_text,
                    "citations": [c["canonical"] for c in extract_citations(combined_slide_text)],
                    "numeric_claims": extract_numeric_claims(combined_slide_text),
                    "table_count": len(tables_summary),
                    "tables": tables_summary,
                    "chart_count": len(charts_summary),
                    "charts": charts_summary,
                    "image_count": len(images_summary),
                    "images": images_summary,
                    "notes_text": notes_text,
                    "notes_overlap_with_slide": overlap,
                    "shapes": shapes_summary,
                }
            )

    info["fonts_found"] = sorted(f for f in fonts_used if f and not f.startswith("+"))
    for fam in info["fonts_found"]:
        info["font_compatibility"].append(resolve_font_family(fam, installed_fonts, needs_cjk=needs_cjk))

    # Also compute recommended title & body fonts for this deck
    pref_title = theme.get("major_font_latin") or (info["fonts_found"][0] if info["fonts_found"] else "Calibri")
    pref_body = theme.get("minor_font_latin") or pref_title
    info["recommended_fonts"] = {
        "title": resolve_font_family(pref_title, installed_fonts, needs_cjk=needs_cjk),
        "body": resolve_font_family(pref_body, installed_fonts, needs_cjk=needs_cjk),
    }

    info["status"] = "ok"
    return info


def diagnose_starting_deck_against_paper(
    deck_info: Dict[str, Any],
    paper_infos: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Flag obvious defects in a starting deck relative to the inspected source paper(s)."""
    findings: List[Dict[str, Any]] = []
    if deck_info.get("status") != "ok":
        return findings

    known_bases = set()
    all_paper_nums = set()
    for pinfo in paper_infos:
        for item in pinfo.get("figure_table_catalog", []):
            known_bases.add(item["canonical_base"].lower())
        art = pinfo.get("artifacts", {})
        num_path = art.get("numbers_index_path")
        if num_path and Path(num_path).exists():
            idx_data = load_json(num_path)
            for plist in idx_data.values():
                for n in plist:
                    all_paper_nums.add(n["abs_number"])

    for sl in deck_info.get("slides", []):
        snum = sl["slide_number"]
        # 1. Missing or copy-pasted speaker notes
        if snum > 1:
            if not sl.get("notes_text"):
                findings.append(
                    {"slide": snum, "severity": "warning", "issue": "missing_speaker_notes", "detail": "Slide has no presenter speaker notes."}
                )
            elif sl.get("notes_overlap_with_slide") and sl["notes_overlap_with_slide"]["notes_in_slide_ratio"] > 0.78:
                findings.append(
                    {
                        "slide": snum,
                        "severity": "warning",
                        "issue": "redundant_speaker_notes",
                        "detail": f"Speaker notes heavily repeat on-slide text (notes_in_slide_ratio={sl['notes_overlap_with_slide']['notes_in_slide_ratio']}).",
                    }
                )
        # 2. Text wall check
        if len(sl.get("text_joined", "")) > 650:
            findings.append(
                {
                    "slide": snum,
                    "severity": "warning",
                    "issue": "high_text_density",
                    "detail": f"Slide contains {len(sl['text_joined'])} chars — likely paragraph dump needing condensation.",
                }
            )
        # 3. Phantom figure/table citation check
        if known_bases:
            for raw_cit in sl.get("citations", []):
                parsed = extract_citations(raw_cit)
                for c in parsed:
                    if c["kind"] in ("Fig.", "Table", "Supp. Fig.", "Supp. Table", "Ext. Fig."):
                        if c["canonical_base"].lower() not in known_bases:
                            findings.append(
                                {
                                    "slide": snum,
                                    "severity": "error",
                                    "issue": "unverified_figure_or_table_citation",
                                    "detail": f"Slide cites '{c['canonical']}' which was not found in paper caption catalog.",
                                }
                            )
        # 4. Unmatched numeric values
        if all_paper_nums:
            for nc in sl.get("numeric_claims", []):
                if nc["abs_number"] not in all_paper_nums:
                    findings.append(
                        {
                            "slide": snum,
                            "severity": "warning",
                            "issue": "unmatched_number_in_paper",
                            "detail": f"Slide mentions '{nc['raw']}' whose value '{nc['abs_number']}' was not found verbatim in source PDF text.",
                        }
                    )
    return findings


def summarize_case_json(case_path: Path) -> Dict[str, Any]:
    """Summarize Harbor /input/case.json without making assumptions."""
    if not case_path.exists():
        return {"exists": False, "path": str(case_path)}
    try:
        data = load_json(case_path)
        return {
            "exists": True,
            "path": str(case_path),
            "case_id": data.get("case_id") or data.get("id"),
            "top_level_keys": list(data.keys()) if isinstance(data, dict) else [],
            "output_contract": data.get("output_contract"),
            "constraints": {
                k: data.get(k)
                for k in (
                    "audience",
                    "duration",
                    "duration_minutes",
                    "time_limit",
                    "slide_count",
                    "max_slides",
                    "min_slides",
                    "language",
                    "template",
                    "starting_deck",
                    "inputs",
                    "files",
                    "materials",
                    "deliverables",
                )
                if isinstance(data, dict) and k in data
            },
            "raw": data,
        }
    except Exception as exc:
        return {"exists": True, "path": str(case_path), "error": str(exc)}


def inspect_tabular_files(input_dir: Path, skip_names: Sequence[str] = ("case.json",)) -> List[Dict[str, Any]]:
    """Summarize companion CSV/TSV/JSON/XLSX data files with row/column counts and numeric stats."""
    import csv
    import statistics

    summaries: List[Dict[str, Any]] = []
    if not input_dir.exists():
        return summaries

    def _summarize_rows(path: Path, headers: List[str], rows: List[List[Any]]) -> Dict[str, Any]:
        num_stats: Dict[str, Dict[str, float]] = {}
        for c_i, col_name in enumerate(headers):
            vals: List[float] = []
            for r in rows[:2000]:
                if c_i >= len(r):
                    continue
                s = str(r[c_i]).strip().replace(",", "").rstrip("%")
                if not s:
                    continue
                try:
                    vals.append(float(s))
                except ValueError:
                    continue
            if len(vals) >= max(2, int(len(rows[:2000]) * 0.5)):
                num_stats[col_name] = {
                    "count": len(vals),
                    "min": round(min(vals), 4),
                    "max": round(max(vals), 4),
                    "mean": round(statistics.mean(vals), 4),
                    "median": round(statistics.median(vals), 4),
                }
        return {
            "path": str(path),
            "format": path.suffix.lower().lstrip("."),
            "row_count": len(rows),
            "columns": headers[:40],
            "numeric_stats": num_stats,
            "sample_rows": rows[:3],
        }

    for p in sorted(input_dir.rglob("*")):
        if not p.is_file() or p.name.lower() in skip_names:
            continue
        suf = p.suffix.lower()
        try:
            if suf in (".csv", ".tsv"):
                delim = "\t" if suf == ".tsv" else ","
                with p.open("r", encoding="utf-8", errors="replace", newline="") as f:
                    reader = list(csv.reader(f, delimiter=delim))
                if reader:
                    summaries.append(_summarize_rows(p, [str(x) for x in reader[0]], reader[1:]))
            elif suf == ".json" and p.stat().st_size <= 2 * 1024 * 1024:
                obj = load_json(p)
                if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                    hdrs = list(obj[0].keys())
                    rows = [[r.get(h, "") for h in hdrs] for r in obj if isinstance(r, dict)]
                    summaries.append(_summarize_rows(p, hdrs, rows))
            elif suf == ".xlsx":
                try:
                    import openpyxl  # type: ignore

                    wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
                    ws = wb.active
                    raw_rows = [list(r) for r in ws.iter_rows(values_only=True)] if ws else []
                    wb.close()
                    if raw_rows:
                        hdrs = [str(x or f"col_{i}") for i, x in enumerate(raw_rows[0])]
                        summaries.append(_summarize_rows(p, hdrs, raw_rows[1:]))
                except Exception:
                    pass
        except Exception:
            continue
    return summaries


def auto_discover_inputs(input_dir: Path) -> Dict[str, List[Path]]:
    """Discover PDFs and PPTX files inside a directory if paths were not passed explicitly."""
    found: Dict[str, List[Path]] = {"pdfs": [], "pptxs": []}
    if not input_dir.exists():
        return found
    for p in sorted(input_dir.rglob("*")):
        if not p.is_file():
            continue
        suf = p.suffix.lower()
        if suf == ".pdf":
            found["pdfs"].append(p)
        elif suf in (".pptx", ".potx"):
            found["pptxs"].append(p)
    return found


def _build_draft_skeleton(
    paper_reports: List[Dict[str, Any]],
    case_summary: Optional[Dict[str, Any]],
    template_report: Optional[Dict[str, Any]],
    starting_deck_report: Optional[Dict[str, Any]],
    starting_deck_diagnostics: List[Dict[str, Any]],
    needs_cjk: bool,
) -> Dict[str, Any]:
    """Generate a ready-to-edit draft_deck_plan.json skeleton to slash Agent JSON boilerplate."""
    p0 = paper_reports[0] if paper_reports else {}
    meta = p0.get("metadata") or {}
    raw_title = str(meta.get("title") or "").strip()
    if not raw_title and p0.get("pages"):
        # Take first clean non-empty line from page 1 excerpt
        ex = str(p0["pages"][0].get("excerpt") or "").strip()
        raw_title = ex.split(".")[0][:120].strip() if ex else "Research Paper Presentation"

    c_raw = (case_summary or {}).get("raw") or {}
    c_cons = (case_summary or {}).get("constraints") or {}
    case_id = (case_summary or {}).get("case_id")

    # Parse numeric slide/duration hints from case.json if present
    def _to_int(v: Any) -> Optional[int]:
        try:
            return int(v)
        except Exception:
            return None

    def _to_float(v: Any) -> Optional[float]:
        try:
            return float(v)
        except Exception:
            return None

    min_sl = _to_int(c_cons.get("min_slides") or c_raw.get("min_slides"))
    max_sl = _to_int(c_cons.get("max_slides") or c_raw.get("max_slides"))
    target_sl = _to_int(c_cons.get("slide_count") or c_raw.get("slide_count"))
    dur_min = _to_float(c_cons.get("duration_minutes") or c_raw.get("duration_minutes"))
    audience = str(c_cons.get("audience") or c_raw.get("audience") or "Academic conference audience")
    lang = str(c_cons.get("language") or c_raw.get("language") or ("zh" if needs_cjk else "en"))

    # Cataloged assets hint matching extract_figures.py slugification
    assets_hint = []
    for item in p0.get("figure_table_catalog", []):
        slug = re.sub(r"[^A-Za-z0-9]+", "_", item["canonical_label"].strip().lower()).strip("_")
        assets_hint.append(
            {
                "asset_id": slug,
                "label": item["canonical_label"],
                "page": item["page"],
                "suggested_asset_kind": item.get("suggested_asset_kind", "other"),
                "suggested_attribution": item.get("suggested_attribution", "this_paper"),
                "caption_preview": item.get("caption", "")[:160],
            }
        )

    is_edit = bool(starting_deck_report and starting_deck_report.get("status") == "ok")
    constraints: Dict[str, Any] = {}
    if min_sl:
        constraints["min_slides"] = min_sl
    if max_sl:
        constraints["max_slides"] = max_sl
    if target_sl:
        constraints["target_slides"] = target_sl

    skeleton: Dict[str, Any] = {
        "mode": "edit" if is_edit else "create",
        "case_id": case_id,
        "paper_title": raw_title,
        "source_pdf": p0.get("path") or "",
        "language": lang,
        "audience": audience,
        "duration_minutes": dur_min or 10,
        "template_path": template_report.get("path") if template_report else None,
        "starting_deck_path": starting_deck_report.get("path") if starting_deck_report else None,
        "constraints": constraints,
        "available_assets_hint": assets_hint,
        "slides": [],
    }

    if is_edit and starting_deck_report:
        # Keep edit_operations cleanly empty (zero pre-injected 'TODO' placeholders!) and provide diagnostics as guidance
        skeleton["edit_operations"] = []
        skeleton["diagnostics_hint"] = starting_deck_diagnostics
        for sl in starting_deck_report.get("slides", []):
            sl_title = sl.get("title") or f"Slide {sl['slide_number']}"
            skeleton["slides"].append(
                {
                    "slide_id": f"S{sl['slide_number']:02d}",
                    "narrative_role": "title" if sl["slide_number"] == 1 else "main_result",
                    "layout": "title" if sl["slide_number"] == 1 else "bullets",
                    "title": sl_title,
                    "claim": sl_title,
                    "evidence": [{"source_type": "section", "page": 1, "section": "Abstract" if sl["slide_number"] == 1 else "Main Text"}],
                }
            )
        return skeleton

    # Create mode: scaffold clean academic spine matching target count
    desired = target_sl or (min(max_sl, 8) if max_sl else 8)
    if min_sl:
        desired = max(desired, min_sl)
    if max_sl:
        desired = min(desired, max_sl)
    desired = max(5, min(14, desired))

    fig_assets = [a for a in assets_hint if a["suggested_asset_kind"] != "table"]
    sch_fig = next((a for a in fig_assets if "schematic" in a["suggested_asset_kind"]), fig_assets[0] if fig_assets else None)
    exp_figs = [a for a in fig_assets if a is not sch_fig]

    base_slots: List[Dict[str, Any]] = [
        {
            "slide_id": "S01",
            "narrative_role": "title",
            "layout": "title",
            "title": raw_title,
            "subtitle": "TODO: concise takeaway framing",
            "authors": "TODO: authors from PDF p. 1",
            "venue": "TODO: venue/year from PDF",
            "evidence": [{"source_type": "section", "section": "Title & Abstract", "page": 1}],
            "speaker_notes": {
                "opening_transition": "TODO: welcome audience and frame core research question.",
                "talking_points": ["TODO: preview headline verified finding"],
                "conditions_and_qa": "TODO: scope/dataset summary",
            },
        },
        {
            "slide_id": "S02",
            "narrative_role": "motivation",
            "layout": "two_column",
            "title": "TODO: Claim stating prior-work bottleneck vs our core insight",
            "claim": "TODO: 1-sentence claim",
            "columns": [
                {"heading": "Prior Work Limitations", "bullets": [{"lead": "Gap 1", "text": "TODO (Ref., p. ?)"}]},
                {"heading": "Our Core Insight", "bullets": [{"lead": "Insight 1", "text": "TODO (Sec. 1, p. ?)"}]},
            ],
            "takeaway": "TODO: crisp bottom synthesis",
            "evidence": [{"source_type": "section", "section": "Sec. 1", "page": 1, "attribution": "prior_work"}],
            "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": "TODO"},
        },
        {
            "slide_id": "S03",
            "narrative_role": "method_overview",
            "layout": "figure_right" if sch_fig else "method_flow",
            "title": "TODO: Claim explaining how the proposed method solves the bottleneck",
            "claim": "TODO: 1-sentence method claim",
            "bullets": [{"lead": "Stage 1", "text": "TODO"}, {"lead": "Stage 2", "text": "TODO"}],
            **({"figure": {"asset_id": sch_fig["asset_id"], "label": sch_fig["label"], "asset_kind": "schematic_diagram", "source_page": sch_fig["page"], "attribution": sch_fig["suggested_attribution"]}} if sch_fig else {"steps": [{"title": "Step 1", "detail": "TODO"}, {"title": "Step 2", "detail": "TODO"}, {"title": "Step 3", "detail": "TODO"}]}),
            "evidence": [{"source_type": "figure" if sch_fig else "section", "label": sch_fig["label"] if sch_fig else None, "section": "Sec. 2", "page": sch_fig["page"] if sch_fig else 2}],
            "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": "TODO"},
        },
        {
            "slide_id": "S04",
            "narrative_role": "main_result",
            "layout": "table",
            "title": "TODO: Headline quantitative gain with exact metric and unit",
            "claim": "TODO: 1-sentence result claim",
            "kpis": [
                {"value": "TODO%", "label": "Primary Metric", "delta": "TODO vs baseline"},
                {"value": "TODO", "label": "Efficiency / Cost", "delta": "TODO conditions"},
            ],
            "table": {"headers": ["Method", "Metric 1", "Metric 2"], "rows": [["Baseline", "TODO", "TODO"], ["Ours", "TODO", "TODO"]], "highlight_rows": [1]},
            "bullets": [{"lead": "Protocol", "text": "TODO: dataset, n, units, hardware (Table 1, p. ?)"}],
            "evidence": [{"source_type": "table", "label": "Table 1", "section": "Sec. 3", "page": min(3, p0.get("page_count") or 3)}],
            "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": "TODO"},
        },
    ]

    # Add experimental figure slides if budget allows
    for ef in exp_figs:
        if len(base_slots) >= desired - 1:
            break
        base_slots.append(
            {
                "slide_id": f"S{len(base_slots) + 1:02d}",
                "narrative_role": "ablation_or_analysis" if len(base_slots) >= 5 else "main_result",
                "layout": "figure_left" if len(base_slots) % 2 == 0 else "figure_right",
                "title": f"TODO: Verified experimental finding from {ef['label']}",
                "claim": "TODO: 1-sentence claim",
                "bullets": [{"lead": "Finding", "text": f"TODO: exact numbers & conditions ({ef['label']}, p. {ef['page']})"}],
                "figure": {
                    "asset_id": ef["asset_id"],
                    "label": ef["label"],
                    "asset_kind": "experimental_plot" if "experimental" in ef["suggested_asset_kind"] else ef["suggested_asset_kind"],
                    "source_page": ef["page"],
                    "attribution": ef["suggested_attribution"],
                },
                "evidence": [{"source_type": "figure", "label": ef["label"], "page": ef["page"]}],
                "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": "TODO"},
            }
        )

    # Always finish with Takeaways & Limitations
    base_slots.append(
        {
            "slide_id": f"S{len(base_slots) + 1:02d}",
            "narrative_role": "limitations",
            "layout": "takeaways_limitations",
            "title": "TODO: Verified Contributions and Explicit Operational Boundaries",
            "claim": "TODO: summary of verified gains paired with paper-reported limitations",
            "takeaways": [{"lead": "Key Gain", "text": "TODO: exact verified headline result"}],
            "limitations": [{"lead": "Boundary", "text": "TODO: limitation/scope reported in paper"}],
            "evidence": [{"source_type": "limitation", "section": "Discussion/Conclusion", "page": p0.get("page_count") or 1}],
            "speaker_notes": {"opening_transition": "TODO", "talking_points": ["TODO"], "conditions_and_qa": "TODO"},
        }
    )

    skeleton["slides"] = base_slots[:desired]
    return skeleton


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Inspect source paper PDF(s), PPTX template, optional starting deck, and runtime tools/fonts."
    )
    parser.add_argument("--pdf", action="append", default=[], help="Path to source paper PDF (repeatable).")
    parser.add_argument("--template", type=str, default=None, help="Path to target .pptx/.potx template.")
    parser.add_argument("--starting-deck", type=str, default=None, help="Path to existing .pptx deck for edit/adapt tasks.")
    parser.add_argument("--case-json", type=str, default=None, help="Path to Harbor /input/case.json.")
    parser.add_argument("--input-dir", type=str, default=None, help="Optional directory to auto-discover PDF/PPTX files.")
    parser.add_argument("--out-dir", type=str, required=True, help="Output directory for inspection artifacts.")
    parser.add_argument("--emit-skeleton", type=str, default=None, help="Optional explicit path for pre-populated draft_deck_plan.json (default: <out-dir>/draft_deck_plan.json).")
    parser.add_argument("--no-skeleton", action="store_true", help="Disable writing draft_deck_plan.json.")
    parser.add_argument("--render-pages", action="store_true", help="Render every PDF page as PNG for visual figure inspection.")
    parser.add_argument("--render-dpi", type=int, default=120, help="DPI for rendered PDF page previews (default: 120).")
    parser.add_argument("--ocr-if-scanned", action="store_true", help="Run Tesseract OCR automatically on low-text/scanned pages.")
    args = parser.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cli_tools = detect_cli_tools()
    py_pkgs = detect_python_packages()
    fonts_info = discover_system_fonts()
    installed_fonts = fonts_info.get("families", [])

    pdf_paths = [Path(p) for p in args.pdf]
    template_path = Path(args.template) if args.template else None
    starting_deck_path = Path(args.starting_deck) if args.starting_deck else None

    if args.input_dir:
        discovered = auto_discover_inputs(Path(args.input_dir))
        if not pdf_paths:
            pdf_paths = discovered["pdfs"]
        if not template_path and not starting_deck_path and discovered["pptxs"]:
            for p in discovered["pptxs"]:
                low = p.name.lower()
                if any(k in low for k in ("template", "master", "theme", "模板")):
                    template_path = template_path or p
                elif any(k in low for k in ("draft", "start", "deck", "slide", "原稿", "初稿")):
                    starting_deck_path = starting_deck_path or p
            if not template_path and discovered["pptxs"]:
                template_path = discovered["pptxs"][0]

    paper_reports = [
        inspect_pdf(
            p,
            out_dir=out_dir,
            cli_tools=cli_tools,
            py_pkgs=py_pkgs,
            render_pages=args.render_pages,
            ocr_if_scanned=args.ocr_if_scanned,
            render_dpi=args.render_dpi,
        )
        for p in pdf_paths
    ]

    needs_cjk = any(pr.get("contains_cjk") for pr in paper_reports)
    case_summary = summarize_case_json(Path(args.case_json)) if args.case_json else None
    if case_summary and case_summary.get("exists") and not needs_cjk:
        raw_str = str(case_summary.get("raw", ""))
        if contains_cjk(raw_str):
            needs_cjk = True

    template_report = (
        inspect_pptx(template_path, installed_fonts=installed_fonts, needs_cjk=needs_cjk, inspect_slides_detail=False)
        if template_path
        else None
    )
    starting_deck_report = (
        inspect_pptx(starting_deck_path, installed_fonts=installed_fonts, needs_cjk=needs_cjk, inspect_slides_detail=True)
        if starting_deck_path
        else None
    )
    starting_deck_diagnostics = (
        diagnose_starting_deck_against_paper(starting_deck_report, paper_reports)
        if starting_deck_report
        else []
    )

    default_fonts = {
        "latin": resolve_font_family("Calibri", installed_fonts, needs_cjk=False),
        "cjk": resolve_font_family("Microsoft YaHei", installed_fonts, needs_cjk=True),
    }

    tabular_summary = inspect_tabular_files(Path(args.input_dir)) if args.input_dir else []
    pptx_inventory = {
        "template": (
            {
                "path": template_report.get("path"),
                "aspect_ratio": template_report.get("aspect_ratio"),
                "slide_masters": template_report.get("slide_masters", []),
                "theme": template_report.get("theme", {}),
                "layouts": template_report.get("layouts", []),
            }
            if template_report and template_report.get("status") == "ok"
            else None
        ),
        "starting_deck": (
            {
                "path": starting_deck_report.get("path"),
                "slide_count": starting_deck_report.get("existing_slide_count", 0),
                "slide_masters": starting_deck_report.get("slide_masters", []),
                "theme": starting_deck_report.get("theme", {}),
                "layouts": starting_deck_report.get("layouts", []),
                "slides": [
                    {
                        "slide_number": s["slide_number"],
                        "layout_name": s.get("layout_name"),
                        "title": s.get("title"),
                        "shapes": [
                            {
                                "shape_id": sh.get("shape_id"),
                                "shape_index": sh.get("shape_index"),
                                "name": sh.get("name"),
                                "shape_type": sh.get("shape_type"),
                                "bbox_in": sh.get("bbox_in"),
                                "text_preview": sh.get("text_preview", ""),
                            }
                            for sh in s.get("shapes", [])
                        ],
                        "tables": s.get("tables", []),
                        "charts": s.get("charts", []),
                        "has_notes": bool(s.get("notes_text")),
                    }
                    for s in starting_deck_report.get("slides", [])
                ],
            }
            if starting_deck_report and starting_deck_report.get("status") == "ok"
            else None
        ),
    }

    report = {
        "environment": {
            "python_packages": py_pkgs,
            "cli_tools": cli_tools,
            "fonts": {
                "available": fonts_info.get("available", False),
                "total_families": fonts_info.get("total_families", len(installed_fonts)),
                "cjk_families": fonts_info.get("cjk_families", [])[:20],
                "recommended_defaults": default_fonts,
            },
        },
        "case_summary": case_summary,
        "papers": paper_reports,
        "tabular_data_summary": tabular_summary,
        "template": template_report,
        "starting_deck": starting_deck_report,
        "pptx_inventory": pptx_inventory,
        "starting_deck_diagnostics": starting_deck_diagnostics,
    }

    report_path = save_json(out_dir / "inspection_report.json", report)

    skeleton_path: Optional[Path] = None
    if not args.no_skeleton and (paper_reports or starting_deck_report):
        skel_target = Path(args.emit_skeleton) if args.emit_skeleton else (out_dir / "draft_deck_plan.json")
        skel = _build_draft_skeleton(
            paper_reports=paper_reports,
            case_summary=case_summary,
            template_report=template_report,
            starting_deck_report=starting_deck_report,
            starting_deck_diagnostics=starting_deck_diagnostics,
            needs_cjk=needs_cjk,
        )
        skeleton_path = save_json(skel_target, skel)

    # Concise stdout summary for fast Agent reading
    summary_lines = [f"[inspect_paper_and_template] Saved: {report_path}"]
    if skeleton_path:
        summary_lines.append(f"  Draft Deck Plan Skeleton: {skeleton_path}")
    summary_lines.append(
        f"  Tools: soffice={bool(cli_tools.get('soffice'))}, pdftoppm={bool(cli_tools.get('pdftoppm'))}, "
        f"tesseract={bool(cli_tools.get('tesseract'))}, fc-list={fonts_info.get('available', False)} "
        f"({fonts_info.get('total_families', 0)} families, {len(fonts_info.get('cjk_families', []))} CJK)"
    )
    for pr in paper_reports:
        summary_lines.append(
            f"  PDF: {Path(pr['path']).name} | status={pr['status']} | pages={pr['page_count']} | "
            f"method={pr['extraction_method']} | catalog={len(pr['figure_table_catalog'])} figs/tables | "
            f"images={len(pr['embedded_images_summary'])} | scanned={pr['is_likely_scanned']} | encrypted={pr['encrypted']}"
        )
        if pr.get("figure_table_catalog"):
            labels = ", ".join(
                f"{c['canonical_label']}(p.{c['page']},{c['suggested_asset_kind']})"
                for c in pr["figure_table_catalog"][:12]
            )
            summary_lines.append(f"    Catalog: {labels}")
    if template_report:
        summary_lines.append(
            f"  Template: {Path(template_report['path']).name} | status={template_report['status']} | "
            f"size={template_report['slide_width_in']}x{template_report['slide_height_in']}in ({template_report['aspect_ratio']}) | "
            f"layouts={len(template_report['layouts'])} | insufficient_ph={template_report['insufficient_placeholders']}"
        )
    if starting_deck_report:
        summary_lines.append(
            f"  Starting Deck: {Path(starting_deck_report['path']).name} | slides={starting_deck_report['existing_slide_count']} | "
            f"pre_edit_findings={len(starting_deck_diagnostics)}"
        )
    print("\n".join(summary_lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
