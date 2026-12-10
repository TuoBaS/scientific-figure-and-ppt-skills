#!/usr/bin/env python3
"""Preflight multi-format inspector for academic-talk-organizer.

Inspects:
  1. Task contract (/input/case.json and optional /input/task.md)
  2. Research PDFs (pymupdf -> pypdf -> pdftotext fallback; detects encrypted, corrupt, scanned + optional OCR)
  3. Markdown / plain-text research notes (.md, .txt)
  4. Optional .pptx presentation template (dimensions, layouts, placeholders, theme colors, font compatibility)
  5. Optional existing starting_deck.pptx (content, pacing, jargon, citation/numeric fidelity, notes & structure diagnostics)

Outputs:
  - <out_dir>/inspection_report.json
  - <out_dir>/<stem>_indexed_text.txt  (page/line-indexed verbatim text for grounding)
  - <out_dir>/pdf_pages/page_XXX.png   (when --render-pages is specified)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    AUDIENCE_PROFILES,
    contains_cjk,
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    estimate_speaking_seconds,
    extract_acronyms,
    extract_citations,
    extract_numeric_claims,
    find_inline_defined_acronyms,
    import_pymupdf,
    is_generic_slide_heading,
    load_json,
    normalize_citation_label,
    resolve_font_family,
    save_json,
    save_text,
    text_overlap_metrics,
)


# ---------------------------------------------------------------------------
# Case / Task Constraint Extraction
# ---------------------------------------------------------------------------
def _first_present(d: Dict[str, Any], keys: Sequence[str], default: Any = None) -> Any:
    for k in keys:
        if k in d and d[k] is not None:
            return d[k]
    return default


def parse_constraints_from_case(case_data: Dict[str, Any], task_md_text: str = "") -> Dict[str, Any]:
    """Extract normalized task constraints from case.json and optional task.md."""
    nested = case_data.get("constraints") if isinstance(case_data.get("constraints"), dict) else {}
    merged = {**nested, **case_data}

    audience_raw = _first_present(
        merged,
        ["audience", "target_audience", "audience_type", "listeners", "听众"],
    )
    duration_raw = _first_present(
        merged,
        ["duration_minutes", "main_talk_minutes", "time_minutes", "talk_duration_minutes", "duration", "时长"],
    )
    qa_raw = _first_present(merged, ["qa_minutes", "qa_buffer_minutes", "qa_duration_minutes"], 0)
    max_slides_raw = _first_present(merged, ["max_slides", "max_main_slides", "slide_limit", "slide_cap"])
    min_slides_raw = _first_present(merged, ["min_slides", "min_main_slides"])
    exact_slides_raw = _first_present(merged, ["slide_count", "target_slides", "num_slides"])
    language_raw = _first_present(merged, ["language", "lang", "语言"])
    talk_type_raw = _first_present(merged, ["talk_type", "presentation_type", "scenario", "occasion", "汇报类型"])
    goal_raw = _first_present(merged, ["goal", "presentation_goal", "objective", "报告目标"])

    # Soft regex fallback from task_md_text if fields missing in case.json
    if duration_raw is None and task_md_text:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:minutes?|mins?|分钟)", task_md_text, re.IGNORECASE)
        if m:
            duration_raw = float(m.group(1))
    if max_slides_raw is None and exact_slides_raw is None and task_md_text:
        m = re.search(r"(?:max(?:imum)?|up to|at most|不超过|最多)\s*(\d+)\s*(?:slides?|页)", task_md_text, re.IGNORECASE)
        if m:
            max_slides_raw = int(m.group(1))
        else:
            m2 = re.search(r"(\d+)\s*[-–~]\s*(\d+)\s*(?:slides?|页)", task_md_text, re.IGNORECASE)
            if m2:
                min_slides_raw = int(m2.group(1))
                max_slides_raw = int(m2.group(2))

    # Parse numeric values safely
    def _to_float(val: Any) -> Optional[float]:
        if val is None:
            return None
        if isinstance(val, (int, float)):
            return float(val)
        m = re.search(r"\d+(?:\.\d+)?", str(val))
        return float(m.group(0)) if m else None

    def _to_int(val: Any) -> Optional[int]:
        f = _to_float(val)
        return int(round(f)) if f is not None else None

    duration_min = _to_float(duration_raw)
    qa_min = _to_float(qa_raw) or 0.0
    max_slides = _to_int(max_slides_raw) or _to_int(exact_slides_raw)
    min_slides = _to_int(min_slides_raw) or _to_int(exact_slides_raw)

    # Infer canonical audience_type
    inferred_audience = None
    aud_str = str(audience_raw or talk_type_raw or "").lower()
    if any(k in aud_str for k in ("interdisciplin", "cross-disciplin", "general", "broad", "non-specialist", "跨学科", "科普", "大众", "非专业")):
        inferred_audience = "interdisciplinary"
    elif any(k in aud_str for k in ("defense", "thesis", "committee", "dissertation", "答辩", "学位", "盲审")):
        inferred_audience = "defense_committee"
    elif any(k in aud_str for k in ("grant", "panel", "reviewer", "funding", "评审", "基金", "立项", "中期")):
        inferred_audience = "grant_or_panel_reviewers"
    elif any(k in aud_str for k in ("group", "lab", "weekly", "internal", "组会", "课题组", "进度")):
        inferred_audience = "lab_group_meeting"
    elif any(k in aud_str for k in ("industry", "partner", "engineer", "product", "stakeholder", "企业", "产业", "合作方")):
        inferred_audience = "industry_or_collaborators"
    elif any(k in aud_str for k in ("peer", "conference", "specialist", "workshop", "academic", "同行", "学术会议", "顶会")):
        inferred_audience = "specialist_peers"

    warnings: List[str] = []
    if duration_min is None:
        warnings.append("duration_minutes not explicitly specified in case.json/task.md; recommend conservative default (10 min) and declare assumption in uncertainty.")
    if inferred_audience is None:
        warnings.append("audience_type not explicitly mapped from case.json/task.md; confirm audience wording and declare assumption in uncertainty.")
    if duration_min is not None and max_slides is not None and max_slides > 0:
        sec_per_slide = (duration_min * 60.0) / max_slides
        if sec_per_slide < 20.0:
            warnings.append(
                f"Contradictory constraint tension: {duration_min} min across up to {max_slides} slides leaves only {sec_per_slide:.1f}s/slide if all slides are filled; use fewer main slides or ultra-crisp micro-claims."
            )
        if min_slides and (duration_min * 60.0) / max(1, min_slides) < 20.0:
            warnings.append(
                f"Hard constraint contradiction: {duration_min} min with min_slides={min_slides} averages only {(duration_min * 60.0)/min_slides:.1f}s/slide; declare constraint trade-off honestly in uncertainty."
            )

    return {
        "case_id": str(case_data.get("case_id") or case_data.get("id") or "unknown_case"),
        "audience_raw": audience_raw,
        "inferred_audience_type": inferred_audience,
        "talk_type_raw": talk_type_raw,
        "goal_raw": goal_raw,
        "duration_minutes": duration_min,
        "qa_buffer_minutes": qa_min,
        "min_slides": min_slides,
        "max_slides": max_slides,
        "language_raw": language_raw,
        "output_contract": case_data.get("output_contract"),
        "constraint_warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Content Analysis Helpers (Shared by PDF & Markdown/Text)
# ---------------------------------------------------------------------------
CAPTION_START_RE = re.compile(
    r"^\s*(?:"
    r"(?P<en_kind>Extended\s+Data\s+Fig(?:ure)?\.?|Supplementary\s+(?:Fig(?:ure)?|Table)\.?|Fig(?:ure)?\.?|Table|Tab\.)"
    r"\s*(?P<en_id>[SA]?\d+(?:\.\d+)?)\s*[:.\-—]?\s*(?P<en_rest>.*)"
    r"|"
    r"(?P<zh_kind>附图|附表|图|表)\s*(?P<zh_id>[SA]?\d+(?:\.\d+)?)\s*[:：.\-—]?\s*(?P<zh_rest>.*)"
    r")$",
    re.IGNORECASE,
)

SECTION_HEADING_RE = re.compile(
    r"^(?:"
    r"(?P<md>#{1,4})\s+(?P<md_title>.+)"
    r"|"
    r"(?P<num>\d+(?:\.\d+){0,2})\.?\s+(?P<num_title>[A-Z\u4e00-\u9fff][^\n]{2,90})"
    r"|"
    r"(?P<canon>Abstract|Introduction|Background|Related\s+Work|Methods?|Methodology|Approach|Experiments?|Experimental\s+Setup|Results?|Results\s+and\s+Discussion|Ablation(?:\s+Study)?|Discussion|Limitations?|Conclusion(?:s)?|Future\s+Work|References|Appendix|摘要|引言|研究背景|相关工作|研究方法|方法|实验设计|实验结果|结果与讨论|消融实验|局限性|讨论|结论|总结与展望)\s*$"
    r")",
    re.IGNORECASE,
)

LIMITATION_KEYWORDS = (
    "limitation", "limitations", "caveat", "failure mode", "fails when", "shortcoming",
    "drawback", "future work", "open challenge", "not yet tested", "scope", "out-of-distribution",
    "bottleneck", "overhead", "sensitive to", "assumes that", "assumption",
    "局限", "不足", "缺点", "边界", "尚未验证", "未来工作", "假设条件", "失效", "瓶颈",
)

SCHEMATIC_HINTS = (
    "overview", "architecture", "framework", "pipeline", "schematic", "workflow",
    "illustration", "diagram", "concept", "design", "mechanism", "structure of",
    "示意图", "架构", "框架", "流程", "原理图", "结构图",
)

PRIOR_WORK_HINTS = (
    "adapted from", "reproduced from", "taken from", "modified from", "from ref",
    "prior work", "baseline from", "改编自", "引自", "前人工作",
)


def infer_asset_kind_and_attribution(caption: str, canonical_kind: str) -> Tuple[str, str]:
    low = (caption or "").lower()
    if canonical_kind in ("Table", "Supp. Table"):
        kind = "table_image"
    elif canonical_kind == "Eq.":
        kind = "equation_image"
    elif any(h in low for h in SCHEMATIC_HINTS):
        kind = "schematic_diagram"
    else:
        kind = "experimental_plot"

    if any(h in low for h in ("adapted from", "modified from", "改编自")):
        attr = "adapted_from_prior_work"
    elif any(h in low for h in PRIOR_WORK_HINTS):
        attr = "prior_work"
    else:
        attr = "this_paper"
    return kind, attr


def analyze_pages_content(
    pages: List[Dict[str, Any]],
    source_name: str,
) -> Dict[str, Any]:
    """Extract sections, figure/table catalog, limitations, jargon profile, numeric index, and triage candidates."""
    sections: List[Dict[str, Any]] = []
    seen_sec: Set[str] = set()
    catalog: List[Dict[str, Any]] = []
    seen_cat: Set[str] = set()
    limitations: List[Dict[str, Any]] = []
    numeric_index: Dict[str, Dict[str, Any]] = {}
    acronym_counts: Dict[str, int] = {}
    inline_defined: Set[str] = set()

    for page_obj in pages:
        pno = page_obj["page"]
        text = page_obj.get("text", "") or ""
        lines = [ln.strip() for ln in text.splitlines()]

        # Acronyms & inline definitions
        for acr in extract_acronyms(text):
            acronym_counts[acr] = acronym_counts.get(acr, 0) + 1
        inline_defined.update(find_inline_defined_acronyms(text))

        # Numeric index
        for nc in extract_numeric_claims(text):
            key = f"{nc['number']}|{nc['unit']}"
            if key not in numeric_index:
                numeric_index[key] = {
                    "number": nc["number"],
                    "abs_number": nc["abs_number"],
                    "unit": nc["unit"],
                    "raw_examples": [nc["raw"]],
                    "pages": [pno],
                    "source": source_name,
                }
            else:
                if pno not in numeric_index[key]["pages"]:
                    numeric_index[key]["pages"].append(pno)
                if nc["raw"] not in numeric_index[key]["raw_examples"] and len(numeric_index[key]["raw_examples"]) < 4:
                    numeric_index[key]["raw_examples"].append(nc["raw"])

        # Sections & Captions
        for idx, line in enumerate(lines):
            if not line:
                continue
            # Check caption first
            cm = CAPTION_START_RE.match(line)
            if cm:
                kind_raw = cm.group("en_kind") or cm.group("zh_kind") or ""
                id_raw = cm.group("en_id") or cm.group("zh_id") or ""
                rest = (cm.group("en_rest") or cm.group("zh_rest") or "").strip()
                # Gather continuation line if short
                if idx + 1 < len(lines) and lines[idx + 1] and not CAPTION_START_RE.match(lines[idx + 1]):
                    if len(rest) < 160:
                        rest = (rest + " " + lines[idx + 1]).strip()
                norm = normalize_citation_label(kind_raw, id_raw)
                cat_key = norm["canonical"].lower()
                if cat_key not in seen_cat and len(rest) >= 4:
                    seen_cat.add(cat_key)
                    akind, attr = infer_asset_kind_and_attribution(rest, norm["kind"])
                    catalog.append(
                        {
                            "canonical": norm["canonical"],
                            "canonical_base": norm["canonical_base"],
                            "kind": norm["kind"],
                            "id": norm["id"],
                            "page": pno,
                            "caption": rest[:320],
                            "likely_asset_kind": akind,
                            "likely_attribution": attr,
                            "source_file": source_name,
                        }
                    )
                continue

            # Check section headings
            if len(line) <= 105:
                sm = SECTION_HEADING_RE.match(line)
                if sm:
                    title_clean = (
                        sm.group("md_title")
                        or (f"{sm.group('num')} {sm.group('num_title')}" if sm.group("num") else None)
                        or sm.group("canon")
                        or ""
                    ).strip()
                    sec_key = f"{title_clean.lower()}@{pno}"
                    if title_clean and sec_key not in seen_sec and not re.match(r"^\d+\s+\d+$", title_clean):
                        seen_sec.add(sec_key)
                        sections.append({"title": title_clean, "page": pno, "source_file": source_name})

        # Also catch inline mentions of Fig./Table/Eq. if no explicit caption found
        for cit in extract_citations(text):
            ckey = cit["canonical_base"].lower()
            if ckey not in seen_cat and cit["kind"] in ("Fig.", "Table", "Eq.", "Supp. Fig.", "Supp. Table"):
                seen_cat.add(ckey)
                akind, attr = infer_asset_kind_and_attribution("", cit["kind"])
                catalog.append(
                    {
                        "canonical": cit["canonical_base"],
                        "canonical_base": cit["canonical_base"],
                        "kind": cit["kind"],
                        "id": cit["base_id"],
                        "page": pno,
                        "caption": "(referenced in text; verify exact caption)",
                        "likely_asset_kind": akind,
                        "likely_attribution": attr,
                        "source_file": source_name,
                        "inferred_from_reference": True,
                    }
                )

        # Limitations extraction
        sentences = re.split(r"(?<=[.!?。！？])\s+|\n+", text)
        for sent in sentences:
            s_clean = sent.strip()
            if len(s_clean) < 18 or len(s_clean) > 360:
                continue
            low_s = s_clean.lower()
            if any(kw in low_s for kw in LIMITATION_KEYWORDS):
                if len(limitations) < 20:
                    limitations.append({"page": pno, "snippet": s_clean, "source_file": source_name})

    # Rank domain jargon
    ranked_acronyms = [
        {
            "acronym": acr,
            "occurrences": cnt,
            "defined_in_source": acr in inline_defined,
        }
        for acr, cnt in sorted(acronym_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:40]
    ]

    # Build triage candidates so the talk planner can account for every major source unit
    triage_candidates: List[Dict[str, Any]] = []
    for sec in sections:
        t_low = sec["title"].lower()
        if any(k in t_low for k in ("reference", "acknowledg", "参考文献", "致谢")):
            continue
        u_type = "other"
        if any(k in t_low for k in ("intro", "background", "motivation", "引言", "背景")):
            u_type = "problem_gap"
        elif any(k in t_low for k in ("related", "相关")):
            u_type = "related_work"
        elif any(k in t_low for k in ("method", "approach", "model", "architecture", "方法")):
            u_type = "method"
        elif any(k in t_low for k in ("ablation", "消融")):
            u_type = "ablation"
        elif any(k in t_low for k in ("limit", "discussion", "future", "局限", "讨论")):
            u_type = "limitation"
        elif any(k in t_low for k in ("result", "experiment", "eval", "实验", "结果")):
            u_type = "result_figure"
        triage_candidates.append(
            {
                "source_unit": sec["title"],
                "unit_type": u_type,
                "source_locator": f"{source_name}, p. {sec['page']}",
            }
        )
    for item in catalog:
        if item.get("inferred_from_reference"):
            continue
        u_type = "result_table" if "Table" in item["kind"] else ("derivation" if item["kind"] == "Eq." else "result_figure")
        triage_candidates.append(
            {
                "source_unit": f"{item['canonical']}: {item['caption'][:80]}",
                "unit_type": u_type,
                "source_locator": f"{source_name}, p. {item['page']}, {item['canonical']}",
            }
        )

    return {
        "sections": sections,
        "figure_table_catalog": catalog,
        "limitations": limitations,
        "jargon_profile": {
            "distinct_acronyms": len(acronym_counts),
            "top_acronyms": ranked_acronyms,
        },
        "numeric_index": list(numeric_index.values()),
        "triage_candidates": triage_candidates,
    }


# ---------------------------------------------------------------------------
# PDF Inspection (Multi-Tier Fallback + Optional OCR)
# ---------------------------------------------------------------------------
def inspect_pdf(
    pdf_path: Path,
    out_dir: Path,
    render_pages: bool = False,
    ocr_if_scanned: bool = False,
    cli_tools: Optional[Dict[str, Optional[str]]] = None,
) -> Dict[str, Any]:
    cli_tools = cli_tools or detect_cli_tools()
    report: Dict[str, Any] = {
        "path": str(pdf_path),
        "filename": pdf_path.name,
        "kind": "pdf",
        "status": "unknown",
        "encrypted": False,
        "page_count": 0,
        "extraction_method": None,
        "is_likely_scanned": False,
        "ocr_applied": False,
        "warnings": [],
    }

    if not pdf_path.exists():
        report["status"] = "error"
        report["error"] = f"File not found: {pdf_path}"
        return report

    pages: List[Dict[str, Any]] = []
    caption_bboxes: Dict[str, List[float]] = {}

    # Tier 1: PyMuPDF
    try:
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(pdf_path))
        if doc.is_encrypted:
            # Try empty password
            if not doc.authenticate(""):
                report["status"] = "encrypted"
                report["encrypted"] = True
                report["warnings"].append("PDF is password-encrypted; text and figures cannot be extracted without credentials.")
                doc.close()
                return report
        report["page_count"] = len(doc)
        report["extraction_method"] = "pymupdf"
        meta_title = (doc.metadata or {}).get("title") or ""
        report["metadata_title"] = meta_title

        pdf_pages_dir = out_dir / "pdf_pages"
        if render_pages:
            pdf_pages_dir.mkdir(parents=True, exist_ok=True)

        total_chars = 0
        max_text_pages = min(len(doc), 100)
        max_render_pages = min(len(doc), 40)
        if len(doc) > 100:
            report["warnings"].append(f"PDF has {len(doc)} pages; indexed first 100 pages into *_indexed_text.txt.")
        for i in range(max_text_pages):
            page = doc[i]
            pno = i + 1
            txt = page.get_text("text") or ""
            total_chars += len(txt.strip())
            img_list = page.get_images(full=True)
            w, h = float(page.rect.width or 1.0), float(page.rect.height or 1.0)

            # Capture normalized caption bounding boxes for extract_figures.py
            blocks = page.get_text("blocks") or []
            for blk in blocks:
                if len(blk) >= 5 and isinstance(blk[4], str):
                    first_ln = blk[4].strip().splitlines()[0] if blk[4].strip() else ""
                    cm = CAPTION_START_RE.match(first_ln)
                    if cm:
                        k_raw = cm.group("en_kind") or cm.group("zh_kind") or ""
                        i_raw = cm.group("en_id") or cm.group("zh_id") or ""
                        norm = normalize_citation_label(k_raw, i_raw)
                        caption_bboxes[norm["canonical"].lower()] = [
                            round(blk[0] / w, 4),
                            round(blk[1] / h, 4),
                            round(blk[2] / w, 4),
                            round(blk[3] / h, 4),
                        ]

            rendered_png = None
            if render_pages and i < max_render_pages:
                pix = page.get_pixmap(dpi=150)
                png_path = pdf_pages_dir / f"{pdf_path.stem}_page_{pno:03d}.png"
                pix.save(str(png_path))
                rendered_png = str(png_path)

            pages.append(
                {
                    "page": pno,
                    "char_count": len(txt.strip()),
                    "image_count": len(img_list),
                    "width_pt": round(w, 1),
                    "height_pt": round(h, 1),
                    "rendered_png": rendered_png,
                    "text": txt,
                }
            )
        doc.close()

        avg_chars = total_chars / max(1, len(pages))
        report["avg_chars_per_page"] = round(avg_chars, 1)
        report["is_likely_scanned"] = avg_chars < 120.0

        # Optional OCR fallback if scanned
        if report["is_likely_scanned"] and ocr_if_scanned:
            tess = cli_tools.get("tesseract")
            if tess:
                pdf_pages_dir.mkdir(parents=True, exist_ok=True)
                doc2 = pymupdf.open(str(pdf_path))
                ocr_any = False
                for i, p_obj in enumerate(pages):
                    if p_obj["char_count"] < 120:
                        png_path = Path(p_obj["rendered_png"]) if p_obj.get("rendered_png") else (pdf_pages_dir / f"{pdf_path.stem}_ocr_{i+1:03d}.png")
                        if not png_path.exists():
                            doc2[i].get_pixmap(dpi=220).save(str(png_path))
                            p_obj["rendered_png"] = str(png_path)
                        proc = subprocess.run(
                            [tess, str(png_path), "stdout", "-l", "eng+chi_sim"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, check=False
                        )
                        if proc.returncode != 0:
                            proc = subprocess.run(
                                [tess, str(png_path), "stdout"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45, check=False
                            )
                        if proc.returncode == 0 and proc.stdout.strip():
                            p_obj["text"] = proc.stdout
                            p_obj["char_count"] = len(proc.stdout.strip())
                            ocr_any = True
                doc2.close()
                if ocr_any:
                    report["ocr_applied"] = True
                    report["warnings"].append("PDF appeared scanned/image-only; Tesseract OCR text extracted. Verify critical numbers and equations visually.")
            else:
                report["warnings"].append("PDF appears scanned/image-only (avg < 120 chars/page) and tesseract is unavailable.")

    except Exception as exc_fitz:
        # Tier 2: pypdf
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(str(pdf_path))
            if reader.is_encrypted:
                try:
                    ok = reader.decrypt("")
                except Exception:
                    ok = 0
                if not ok:
                    report["status"] = "encrypted"
                    report["encrypted"] = True
                    report["warnings"].append("PDF is password-encrypted.")
                    return report
            report["page_count"] = len(reader.pages)
            report["extraction_method"] = "pypdf"
            total_chars = 0
            for i, p in enumerate(reader.pages):
                txt = p.extract_text() or ""
                total_chars += len(txt.strip())
                pages.append({"page": i + 1, "char_count": len(txt.strip()), "image_count": 0, "text": txt})
            avg_chars = total_chars / max(1, len(pages))
            report["avg_chars_per_page"] = round(avg_chars, 1)
            report["is_likely_scanned"] = avg_chars < 120.0
        except Exception as exc_pypdf:
            # Tier 3: pdftotext
            pdftotext = cli_tools.get("pdftotext")
            if pdftotext:
                proc = subprocess.run(
                    [pdftotext, str(pdf_path), "-"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=False
                )
                if proc.returncode == 0:
                    raw_pages = proc.stdout.split("\f")
                    if raw_pages and not raw_pages[-1].strip():
                        raw_pages = raw_pages[:-1]
                    for i, txt in enumerate(raw_pages):
                        pages.append({"page": i + 1, "char_count": len(txt.strip()), "image_count": 0, "text": txt})
                    report["page_count"] = len(pages)
                    report["extraction_method"] = "pdftotext"
                    avg_chars = sum(p["char_count"] for p in pages) / max(1, len(pages))
                    report["avg_chars_per_page"] = round(avg_chars, 1)
                    report["is_likely_scanned"] = avg_chars < 120.0
                else:
                    report["status"] = "error"
                    report["error"] = f"All PDF extractors failed: pymupdf={exc_fitz}; pypdf={exc_pypdf}; pdftotext={proc.stderr.strip()}"
                    return report
            else:
                report["status"] = "error"
                report["error"] = f"PDF extraction failed (corrupt or unsupported): pymupdf={exc_fitz}; pypdf={exc_pypdf}"
                return report

    # Save indexed text
    indexed_chunks: List[str] = []
    for p in pages:
        indexed_chunks.append(f"=== PAGE {p['page']} ===\n{p['text'].strip()}\n")
    indexed_path = out_dir / f"{pdf_path.stem}_indexed_text.txt"
    save_text(indexed_path, "\n".join(indexed_chunks))

    analysis = analyze_pages_content(pages, pdf_path.name)
    # Attach caption bboxes where discovered
    for item in analysis["figure_table_catalog"]:
        bb = caption_bboxes.get(item["canonical"].lower())
        if bb:
            item["caption_bbox_norm"] = bb

    report["status"] = "ok"
    report["indexed_text_path"] = str(indexed_path)
    report["has_cjk"] = any(contains_cjk(p["text"]) for p in pages)
    report["pages_summary"] = [
        {k: v for k, v in p.items() if k != "text"} for p in pages
    ]
    report.update(analysis)
    return report


# ---------------------------------------------------------------------------
# Markdown / Plain-Text Source Inspection
# ---------------------------------------------------------------------------
def inspect_text_document(doc_path: Path, out_dir: Path) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "path": str(doc_path),
        "filename": doc_path.name,
        "kind": "text_document",
        "status": "unknown",
        "warnings": [],
    }
    try:
        raw = doc_path.read_text(encoding="utf-8", errors="replace")
    except Exception as exc:
        report["status"] = "error"
        report["error"] = str(exc)
        return report

    # Chunk into pseudo-pages by top-level headings or every ~60 lines so page references remain clean
    lines = raw.splitlines()
    chunks: List[Dict[str, Any]] = []
    cur_lines: List[str] = []
    cur_start = 1
    page_idx = 1
    for i, ln in enumerate(lines, start=1):
        if i > cur_start and (re.match(r"^#{1,2}\s+", ln) or len(cur_lines) >= 65):
            chunks.append({"page": page_idx, "line_range": f"{cur_start}-{i-1}", "text": "\n".join(cur_lines)})
            page_idx += 1
            cur_lines = [ln]
            cur_start = i
        else:
            cur_lines.append(ln)
    if cur_lines:
        chunks.append({"page": page_idx, "line_range": f"{cur_start}-{len(lines)}", "text": "\n".join(cur_lines)})

    indexed_path = out_dir / f"{doc_path.stem}_indexed_text.txt"
    indexed_text = "\n".join(
        f"=== SECTION BLOCK {c['page']} (lines {c['line_range']}) ===\n{c['text']}\n" for c in chunks
    )
    save_text(indexed_path, indexed_text)

    analysis = analyze_pages_content(chunks, doc_path.name)
    report["status"] = "ok"
    report["page_count"] = len(chunks)
    report["total_lines"] = len(lines)
    report["indexed_text_path"] = str(indexed_path)
    report["has_cjk"] = contains_cjk(raw)
    report.update(analysis)
    return report


# ---------------------------------------------------------------------------
# PPTX Template & Starting-Deck Inspection
# ---------------------------------------------------------------------------
def _extract_theme_colors(prs: Any) -> Dict[str, str]:
    colors: Dict[str, str] = {}
    try:
        master = prs.slide_masters[0]
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                xml_bytes = rel.target_part.blob
                text = xml_bytes.decode("utf-8", errors="ignore")
                for tag in ("dk1", "lt1", "dk2", "lt2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6"):
                    m = re.search(rf"<a:{tag}>.*?(?:val|lastClr)=\"([0-9A-Fa-f]{{6}})\".*?</a:{tag}>", text, re.DOTALL)
                    if m:
                        colors[tag] = "#" + m.group(1).upper()
                break
    except Exception:
        pass
    return colors


def _extract_theme_fonts(prs: Any) -> Dict[str, str]:
    fonts: Dict[str, str] = {}
    try:
        master = prs.slide_masters[0]
        for rel in master.part.rels.values():
            if "theme" in rel.reltype:
                text = rel.target_part.blob.decode("utf-8", errors="ignore")
                for slot, tag in (("major_latin", "majorFont"), ("minor_latin", "minorFont")):
                    m = re.search(rf"<a:{tag}>.*?<a:latin\s+typeface=\"([^\"]+)\"", text, re.DOTALL)
                    if m:
                        fonts[slot] = m.group(1)
                for slot, tag in (("major_ea", "majorFont"), ("minor_ea", "minorFont")):
                    m = re.search(rf"<a:{tag}>.*?<a:ea\s+typeface=\"([^\"]+)\"", text, re.DOTALL)
                    if m and m.group(1):
                        fonts[slot] = m.group(1)
                break
    except Exception:
        pass
    return fonts


def _build_forensic_pptx_inventory(prs: Any, path: Path, role: str) -> Dict[str, Any]:
    """Build complete Master / Layout / Placeholder / Slide-Shape forensic inventory for Mode B & Mode C."""
    masters: List[Dict[str, Any]] = []
    all_layouts: List[Dict[str, Any]] = []
    flat_idx = 0
    for m_idx, master in enumerate(prs.slide_masters):
        m_name = getattr(master, "name", "") or f"Master_{m_idx}"
        m_layouts = []
        for l_idx, lay in enumerate(master.slide_layouts):
            phs = []
            for ph in lay.placeholders:
                try:
                    bbox = [
                        round(float(ph.left) / 914400.0, 3),
                        round(float(ph.top) / 914400.0, 3),
                        round(float(ph.width) / 914400.0, 3),
                        round(float(ph.height) / 914400.0, 3),
                    ]
                except Exception:
                    bbox = None
                phs.append(
                    {
                        "idx": ph.placeholder_format.idx,
                        "name": ph.name,
                        "type": str(ph.placeholder_format.type),
                        "bbox_in": bbox,
                    }
                )
            lay_rec = {
                "index": flat_idx,
                "master_index": m_idx,
                "master_name": m_name,
                "layout_index_in_master": l_idx,
                "name": lay.name,
                "placeholder_count": len(phs),
                "placeholders": phs,
            }
            all_layouts.append(lay_rec)
            m_layouts.append(lay.name)
            flat_idx += 1
        masters.append({"master_index": m_idx, "name": m_name, "layout_names": m_layouts})

    slides_inv: List[Dict[str, Any]] = []
    for s_idx, sl in enumerate(prs.slides, start=1):
        title_txt = sl.shapes.title.text_frame.text.strip() if (sl.shapes.title and sl.shapes.title.has_text_frame) else ""
        shapes_inv: List[Dict[str, Any]] = []
        for sh in sl.shapes:
            try:
                bbox = [
                    round(float(sh.left) / 914400.0, 3),
                    round(float(sh.top) / 914400.0, 3),
                    round(float(sh.width) / 914400.0, 3),
                    round(float(sh.height) / 914400.0, 3),
                ]
            except Exception:
                bbox = None
            s_rec: Dict[str, Any] = {
                "shape_id": getattr(sh, "shape_id", None),
                "name": sh.name,
                "shape_type": str(sh.shape_type),
                "is_placeholder": bool(getattr(sh, "is_placeholder", False)),
                "placeholder_idx": sh.placeholder_format.idx if getattr(sh, "is_placeholder", False) else None,
                "bbox_in": bbox,
                "has_text": bool(sh.has_text_frame and sh.text_frame.text.strip()),
                "has_table": bool(sh.has_table),
                "has_chart": bool(getattr(sh, "has_chart", False)),
            }
            if s_rec["has_text"]:
                s_rec["text_preview"] = sh.text_frame.text.strip()[:160]
            if s_rec["has_table"]:
                s_rec["table_shape"] = [len(sh.table.rows), len(sh.table.columns)]
            if s_rec["has_chart"]:
                try:
                    s_rec["chart_type"] = str(sh.chart.chart_type)
                except Exception:
                    s_rec["chart_type"] = "chart"
            shapes_inv.append(s_rec)
        notes_txt = ""
        try:
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                notes_txt = sl.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass
        slides_inv.append(
            {
                "slide_index": s_idx,
                "layout_name": sl.slide_layout.name if sl.slide_layout else "",
                "title": title_txt,
                "shape_count": len(shapes_inv),
                "shapes": shapes_inv,
                "notes_preview": notes_txt[:240],
                "has_notes": bool(notes_txt),
            }
        )

    return {
        "path": str(path),
        "filename": path.name,
        "role": role,
        "slide_width_in": round(prs.slide_width.inches, 3),
        "slide_height_in": round(prs.slide_height.inches, 3),
        "masters": masters,
        "theme_colors": _extract_theme_colors(prs),
        "theme_fonts": _extract_theme_fonts(prs),
        "layouts": all_layouts,
        "slides": slides_inv,
    }


def inspect_tabular_file(path: Path) -> Dict[str, Any]:
    """Summarize CSV/TSV/JSON tabular dataset for quantitative grounding & chart authoring."""
    import csv

    rep: Dict[str, Any] = {"path": str(path), "filename": path.name, "kind": path.suffix.lower().lstrip("."), "status": "unknown"}
    try:
        rows: List[Dict[str, Any]] = []
        if path.suffix.lower() in (".csv", ".tsv"):
            delim = "\t" if path.suffix.lower() == ".tsv" else ","
            with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
                reader = csv.DictReader(f, delimiter=delim)
                for r in reader:
                    rows.append(dict(r))
        elif path.suffix.lower() == ".json":
            obj = load_json(path)
            if isinstance(obj, list) and obj and isinstance(obj[0], dict):
                rows = [r for r in obj if isinstance(r, dict)]
            elif isinstance(obj, dict):
                rep["status"] = "ok"
                rep["top_keys"] = list(obj.keys())[:30]
                rep["numeric_index"] = extract_numeric_claims(json.dumps(obj, ensure_ascii=False)[:20000])[:120]
                return rep

        cols = list(rows[0].keys()) if rows else []
        col_stats: Dict[str, Any] = {}
        num_idx: List[Dict[str, Any]] = []
        for col in cols[:30]:
            vals: List[float] = []
            for r in rows:
                raw_v = str(r.get(col, "") or "").strip()
                if not raw_v:
                    continue
                for nc in extract_numeric_claims(raw_v):
                    num_idx.append({"number": nc["number"], "abs_number": nc["abs_number"], "unit": nc["unit"], "raw_examples": [nc["raw"]], "pages": [1], "source": path.name})
                try:
                    vals.append(float(raw_v.replace(",", "").rstrip("%")))
                except ValueError:
                    pass
            if vals:
                col_stats[col] = {"count": len(vals), "min": round(min(vals), 4), "mean": round(sum(vals) / len(vals), 4), "max": round(max(vals), 4)}
        rep.update({"status": "ok", "row_count": len(rows), "columns": cols, "numeric_stats": col_stats, "numeric_index": num_idx[:200]})
        return rep
    except Exception as exc:
        rep["status"] = "error"
        rep["error"] = str(exc)
        return rep


def inspect_template_pptx(template_path: Path, font_info: Dict[str, Any]) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "path": str(template_path),
        "filename": template_path.name,
        "status": "unknown",
    }
    try:
        from deck_kit import load_template_or_deck

        prs = load_template_or_deck(template_path, clear_slides=False)
    except Exception as exc:
        report["status"] = "error"
        report["error"] = f"Failed to open template .pptx/.potx: {exc}"
        return report

    w_in = round(prs.slide_width.inches, 3)
    h_in = round(prs.slide_height.inches, 3)
    layouts: List[Dict[str, Any]] = []
    has_content_ph = False
    fonts_used: Set[str] = set()

    for idx, lay in enumerate(prs.slide_layouts):
        phs = []
        for ph in lay.placeholders:
            ph_type = str(ph.placeholder_format.type)
            phs.append({"idx": ph.placeholder_format.idx, "type": ph_type, "name": ph.name})
            if any(tok in ph_type for tok in ("BODY", "OBJECT", "CONTENT", "TEXT")):
                has_content_ph = True
        layouts.append({"index": idx, "name": lay.name, "placeholder_count": len(phs), "placeholders": phs})

    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    if p.font and p.font.name:
                        fonts_used.add(p.font.name)
                    for r in p.runs:
                        if r.font and r.font.name:
                            fonts_used.add(r.font.name)

    installed = font_info.get("families", [])
    font_compat = [resolve_font_family(f, installed, needs_cjk=False) for f in sorted(fonts_used)]

    forensic = _build_forensic_pptx_inventory(prs, template_path, role="template")
    report.update(
        {
            "status": "ok",
            "slide_width_in": w_in,
            "slide_height_in": h_in,
            "aspect_ratio": round(w_in / max(0.01, h_in), 3),
            "existing_slide_count": len(prs.slides),
            "layout_count": len(layouts),
            "layouts": forensic["layouts"],
            "masters": forensic["masters"],
            "insufficient_placeholders": not has_content_ph,
            "theme_colors": forensic["theme_colors"],
            "theme_fonts": forensic["theme_fonts"],
            "sample_slides_inventory": forensic["slides"],
            "fonts_detected": sorted(fonts_used),
            "font_compatibility": font_compat,
        }
    )
    return report


def inspect_starting_deck(
    deck_path: Path,
    source_catalog_keys: Set[str],
    source_numeric_pairs: Set[Tuple[str, str]],
    source_raw_numbers: Set[str],
    constraints: Dict[str, Any],
    font_info: Dict[str, Any],
) -> Dict[str, Any]:
    """Inspect an existing starting_deck.pptx for content-organization, pacing, and factual defects."""
    report: Dict[str, Any] = {
        "path": str(deck_path),
        "filename": deck_path.name,
        "status": "unknown",
        "slides": [],
        "diagnostics": [],
    }
    try:
        from pptx import Presentation  # type: ignore

        prs = Presentation(str(deck_path))
    except Exception as exc:
        report["status"] = "error"
        report["error"] = f"Failed to open starting deck .pptx: {exc}"
        return report

    w_in = round(prs.slide_width.inches, 3)
    h_in = round(prs.slide_height.inches, 3)
    diagnostics: List[Dict[str, Any]] = []
    slides_summary: List[Dict[str, Any]] = []
    total_est_sec = 0.0
    has_limitations_slide = False

    for idx, sl in enumerate(prs.slides, start=1):
        title_text = ""
        if sl.shapes.title and sl.shapes.title.has_text_frame:
            title_text = sl.shapes.title.text_frame.text.strip()
        texts: List[str] = []
        table_count = 0
        image_count = 0
        for sh in sl.shapes:
            if sh.shape_type == 13:  # PICTURE
                image_count += 1
            if sh.has_table:
                table_count += 1
                for row in sh.table.rows:
                    row_txt = " | ".join(c.text.strip() for c in row.cells if c.text.strip())
                    if row_txt:
                        texts.append(row_txt)
            elif sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    texts.append(t)
                    if not title_text:
                        title_text = t.splitlines()[0][:100]

        notes_text = ""
        try:
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                notes_text = sl.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        full_slide_text = "\n".join(texts)
        if any(k in full_slide_text.lower() for k in ("limitation", "caveat", "scope", "future work", "局限", "不足", "边界")):
            has_limitations_slide = True

        # Estimate speaking duration from notes (or fallback to slide body if notes empty)
        pacing_src = notes_text if notes_text else full_slide_text
        est = estimate_speaking_seconds(pacing_src, has_visual=(image_count > 0 or table_count > 0))
        total_est_sec += est["estimated_seconds"]

        word_units = estimate_speaking_seconds(full_slide_text, has_visual=False)
        overlap = text_overlap_metrics(full_slide_text, notes_text) if notes_text else {"jaccard": 0.0, "notes_in_slide_ratio": 0.0}
        acronyms = extract_acronyms(full_slide_text)

        # Slide-level defect checks
        if idx > 1 and is_generic_slide_heading(title_text):
            diagnostics.append(
                {
                    "severity": "WARNING",
                    "code": "generic_section_heading",
                    "slide_index": idx,
                    "detail": f"Slide {idx} uses generic heading '{title_text}' instead of a concrete single claim.",
                }
            )
        if word_units["latin_words"] > 110 or word_units["cjk_chars"] > 180:
            diagnostics.append(
                {
                    "severity": "WARNING",
                    "code": "wall_of_text",
                    "slide_index": idx,
                    "detail": f"Slide {idx} is overloaded ({word_units['latin_words']} EN words, {word_units['cjk_chars']} ZH chars).",
                }
            )
        if idx > 1 and not notes_text:
            diagnostics.append(
                {
                    "severity": "ERROR",
                    "code": "missing_speaker_notes",
                    "slide_index": idx,
                    "detail": f"Slide {idx} has no speaker notes.",
                }
            )
        elif idx > 1 and (overlap["jaccard"] > 0.65 or overlap["notes_in_slide_ratio"] > 0.72):
            diagnostics.append(
                {
                    "severity": "ERROR",
                    "code": "copy_pasted_speaker_notes",
                    "slide_index": idx,
                    "detail": f"Slide {idx} speaker notes repeat slide bullets (jaccard={overlap['jaccard']}, notes_in_slide={overlap['notes_in_slide_ratio']}).",
                }
            )

        # Cross-check citations & numbers against source materials if available
        if source_catalog_keys:
            for cit in extract_citations(full_slide_text):
                if cit["canonical_base"].lower() not in source_catalog_keys and cit["canonical"].lower() not in source_catalog_keys:
                    diagnostics.append(
                        {
                            "severity": "ERROR",
                            "code": "phantom_figure_or_table_citation",
                            "slide_index": idx,
                            "detail": f"Slide {idx} cites '{cit['canonical']}' which does not exist in inspected source materials.",
                        }
                    )

        if source_raw_numbers:
            for nc in extract_numeric_claims(full_slide_text):
                num, unit = nc["abs_number"], nc["unit"]
                if unit:
                    if (num, unit) not in source_numeric_pairs and (nc["number"], unit) not in source_numeric_pairs:
                        diagnostics.append(
                            {
                                "severity": "ERROR",
                                "code": "unverified_number_or_unit",
                                "slide_index": idx,
                                "detail": f"Slide {idx} states '{nc['raw']}' which was not found verbatim with the same unit in source materials.",
                            }
                        )
                elif num not in source_raw_numbers:
                    diagnostics.append(
                        {
                            "severity": "WARNING",
                            "code": "unverified_number_or_unit",
                            "slide_index": idx,
                            "detail": f"Slide {idx} states number '{nc['raw']}' not found verbatim in source materials.",
                        }
                    )

        slides_summary.append(
            {
                "slide_index": idx,
                "title": title_text,
                "latin_words": word_units["latin_words"],
                "cjk_chars": word_units["cjk_chars"],
                "table_count": table_count,
                "image_count": image_count,
                "has_notes": bool(notes_text),
                "notes_overlap": overlap,
                "estimated_seconds": est["estimated_seconds"],
                "acronyms": acronyms,
            }
        )

    # Deck-level structural & pacing checks
    max_slides = constraints.get("max_slides")
    if max_slides and len(prs.slides) > max_slides:
        diagnostics.append(
            {
                "severity": "ERROR",
                "code": "overloaded_slide_count",
                "detail": f"Starting deck has {len(prs.slides)} slides, exceeding max_slides={max_slides}.",
            }
        )
    dur_min = constraints.get("duration_minutes")
    if dur_min:
        budget_sec = dur_min * 60.0
        if total_est_sec > budget_sec * 1.15:
            diagnostics.append(
                {
                    "severity": "WARNING",
                    "code": "pacing_overrun_risk",
                    "detail": f"Starting deck estimated delivery is {total_est_sec/60:.1f} min vs {dur_min:.1f} min budget.",
                }
            )
    if not has_limitations_slide and len(prs.slides) >= 4:
        diagnostics.append(
            {
                "severity": "WARNING",
                "code": "missing_limitations_or_scope",
                "detail": "Starting deck contains no explicit limitations or scope boundary slide.",
            }
        )

    forensic = _build_forensic_pptx_inventory(prs, deck_path, role="starting_deck")
    report.update(
        {
            "status": "ok",
            "slide_width_in": w_in,
            "slide_height_in": h_in,
            "slide_count": len(prs.slides),
            "estimated_total_seconds": round(total_est_sec, 1),
            "theme_colors": forensic["theme_colors"],
            "theme_fonts": forensic["theme_fonts"],
            "masters": forensic["masters"],
            "layouts": forensic["layouts"],
            "slides": slides_summary,
            "forensic_slides": forensic["slides"],
            "diagnostics": diagnostics,
            "error_count": sum(1 for d in diagnostics if d["severity"] == "ERROR"),
            "warning_count": sum(1 for d in diagnostics if d["severity"] == "WARNING"),
        }
    )
    return report


# ---------------------------------------------------------------------------
# Auto-Discovery & CLI Entrypoint
# ---------------------------------------------------------------------------
def discover_inputs(
    input_dir: Optional[Path],
    explicit_pdfs: Sequence[str],
    explicit_texts: Sequence[str],
    explicit_template: Optional[str],
    explicit_starting_deck: Optional[str],
    case_data: Dict[str, Any],
) -> Dict[str, Any]:
    pdfs: List[Path] = [Path(p) for p in explicit_pdfs]
    texts: List[Path] = [Path(p) for p in explicit_texts]
    tabular: List[Path] = []
    template: Optional[Path] = Path(explicit_template) if explicit_template else None
    starting_deck: Optional[Path] = Path(explicit_starting_deck) if explicit_starting_deck else None

    def _resolve_maybe(val: Any) -> Optional[Path]:
        if not val or not isinstance(val, str):
            return None
        p = Path(val)
        if p.exists():
            return p
        if input_dir and (input_dir / val).exists():
            return input_dir / val
        return None

    # Check case.json path hints
    if template is None:
        for k in ("template", "template_path", "template_pptx", "pptx_template"):
            cand = _resolve_maybe(case_data.get(k))
            if cand and cand.suffix.lower() in (".pptx", ".potx"):
                template = cand
                break
    if starting_deck is None:
        for k in ("starting_deck", "starting_deck_path", "existing_deck", "input_pptx", "draft_pptx"):
            cand = _resolve_maybe(case_data.get(k))
            if cand and cand.suffix.lower() == ".pptx":
                starting_deck = cand
                break
    if not pdfs:
        for k in ("paper", "paper_pdf", "pdf", "pdf_path", "source_pdf"):
            cand = _resolve_maybe(case_data.get(k))
            if cand and cand.suffix.lower() == ".pdf":
                pdfs.append(cand)
        for list_k in ("papers", "materials", "source_files", "inputs"):
            items = case_data.get(list_k)
            if isinstance(items, list):
                for it in items:
                    path_str = it.get("path") if isinstance(it, dict) else (it if isinstance(it, str) else None)
                    cand = _resolve_maybe(path_str)
                    if not cand:
                        continue
                    suf = cand.suffix.lower()
                    if suf == ".pdf" and cand not in pdfs:
                        pdfs.append(cand)
                    elif suf in (".md", ".txt") and cand.name.lower() != "task.md" and cand not in texts:
                        texts.append(cand)
                    elif suf in (".csv", ".tsv", ".json") and cand.name.lower() != "case.json" and cand not in tabular:
                        tabular.append(cand)
                    elif suf in (".pptx", ".potx"):
                        low = cand.name.lower()
                        if template is None and (suf == ".potx" or "template" in low or "master" in low or "模板" in low):
                            template = cand
                        elif starting_deck is None and cand != template:
                            starting_deck = cand

    # Scan input_dir if provided
    if input_dir and input_dir.exists():
        for f in sorted(input_dir.rglob("*")):
            if not f.is_file():
                continue
            suf = f.suffix.lower()
            low = f.name.lower()
            if suf == ".pdf" and f not in pdfs:
                pdfs.append(f)
            elif suf in (".md", ".txt") and low != "task.md" and f not in texts:
                texts.append(f)
            elif suf in (".csv", ".tsv", ".json") and low != "case.json" and f not in tabular:
                tabular.append(f)
            elif suf in (".pptx", ".potx"):
                if template is None and (suf == ".potx" or "template" in low or "master" in low or "母版" in low or "模板" in low):
                    template = f
                elif starting_deck is None and ("start" in low or "draft" in low or "existing" in low or "old" in low or "deck" in low or "初稿" in low):
                    if f != template:
                        starting_deck = f
                elif template is None and starting_deck is None:
                    template = f

    return {
        "pdfs": pdfs,
        "texts": texts,
        "tabular": tabular,
        "template": template,
        "starting_deck": starting_deck,
    }


def build_draft_talk_plan_skeleton(report: Dict[str, Any]) -> Dict[str, Any]:
    """Emit a ready-to-fill draft_talk_plan.json pre-populated with case_id, audience/duration pacing,
    discovered source materials, triage candidates, balanced slide spine, and 4-axis Q&A slots.
    """
    c = report.get("constraints") or {}
    aud_type = c.get("inferred_audience_type") or "specialist_peers"
    aud_cfg = AUDIENCE_PROFILES.get(aud_type, AUDIENCE_PROFILES["specialist_peers"])
    main_min = float(c.get("duration_minutes") or 10.0)
    qa_min = float(c.get("qa_buffer_minutes") or (2.0 if main_min <= 8 else 5.0))
    max_slides = int(c.get("max_slides") or (5 if main_min <= 5 else (8 if main_min <= 12 else 12)))
    min_slides = int(c.get("min_slides") or max(3, min(max_slides, 4 if main_min <= 5 else 6)))
    mode = report.get("recommended_mode") or "create"

    # Collect source materials & detect language / top acronyms
    sources: List[Dict[str, Any]] = []
    has_cjk = False
    top_acronyms: Dict[str, str] = {}
    for p in report.get("papers") or []:
        sources.append({"path": p["path"], "role": "primary_paper", "title": p.get("metadata_title") or p["filename"]})
        has_cjk = has_cjk or bool(p.get("has_cjk"))
        for a in ((p.get("jargon_profile") or {}).get("top_acronyms") or [])[:6]:
            top_acronyms.setdefault(a["acronym"], "[FILL: concise plain-language definition]")
    for td in report.get("text_documents") or []:
        sources.append({"path": td["path"], "role": "notes_or_draft", "title": td["filename"]})
        has_cjk = has_cjk or bool(td.get("has_cjk"))
        for a in ((td.get("jargon_profile") or {}).get("top_acronyms") or [])[:6]:
            top_acronyms.setdefault(a["acronym"], "[FILL: concise plain-language definition]")
    if report.get("template"):
        sources.append({"path": report["template"]["path"], "role": "template", "title": report["template"]["filename"]})
    if report.get("starting_deck"):
        sources.append({"path": report["starting_deck"]["path"], "role": "starting_deck", "title": report["starting_deck"]["filename"]})

    lang_raw = str(c.get("language_raw") or "").lower()
    lang = "zh" if ("zh" in lang_raw or "cn" in lang_raw or "中" in lang_raw or (not lang_raw and has_cjk)) else "en"

    # Choose talk_type matching audience & duration
    talk_type = "lightning_pitch" if main_min <= 5.5 else {
        "defense_committee": "thesis_defense",
        "lab_group_meeting": "lab_group_meeting",
        "grant_or_panel_reviewers": "grant_or_panel_review",
        "industry_or_collaborators": "collaborator_alignment",
    }.get(aud_type, "conference_talk")

    # Build balanced starter main-slide spine
    n_main = max(3, min(max_slides, 5 if main_min <= 5.5 else (8 if main_min <= 12 else 10)))
    budget_sec = main_min * 60.0
    title_sec = round(min(35.0, max(15.0, budget_sec * 0.08)))
    rem_sec = max(60.0, budget_sec - title_sec)
    shares = aud_cfg["target_beat_shares"]

    # Map n_main - 1 content slides across setup / method / evidence / closing
    content_n = n_main - 1
    if content_n <= 2:
        beats = [("core_method", "method_flow", "theoretical_or_derived"), ("limitations_impact", "takeaways_limitations", "direct_experimental")]
    elif content_n == 3:
        beats = [
            ("hook_problem", "two_column", "prior_work_context"),
            ("core_method", "method_flow", "theoretical_or_derived"),
            ("limitations_impact", "takeaways_limitations", "direct_experimental"),
        ]
    elif content_n == 4:
        beats = [
            ("hook_problem", "two_column", "prior_work_context"),
            ("core_method", "method_flow", "theoretical_or_derived"),
            ("key_evidence", "table", "direct_experimental"),
            ("limitations_impact", "takeaways_limitations", "preliminary_or_scoped"),
        ]
    else:
        beats = [
            ("hook_problem", "bullets", "prior_work_context"),
            ("context_gap", "two_column", "prior_work_context"),
            ("core_method", "figure_top", "theoretical_or_derived"),
            ("key_evidence", "figure_right", "direct_experimental"),
            ("key_evidence", "table", "direct_experimental"),
        ]
        while len(beats) < content_n - 1:
            beats.append(("key_evidence", "figure_left", "ablation_or_control"))
        beats.append(("limitations_impact", "takeaways_limitations", "preliminary_or_scoped"))

    # Compute target allocated_seconds per content slide proportional to audience beat share
    beat_group_map = {"hook_problem": "setup", "context_gap": "setup", "core_method": "method", "key_evidence": "evidence", "limitations_impact": "closing"}
    group_counts: Dict[str, int] = {}
    for b, _, _ in beats:
        g = beat_group_map[b]
        group_counts[g] = group_counts.get(g, 0) + 1

    slides: List[Dict[str, Any]] = [
        {
            "slide_id": "S1",
            "slide_role": "main",
            "narrative_beat": "title",
            "layout": "title",
            "title": "[FILL: Claim-Driven Presentation Title]",
            "subtitle": "[FILL: Subtitle / Presenter / Venue]",
            "single_claim": "[FILL: One-sentence core thesis of this talk]",
            "evidence_strength": "title_framing",
            "allocated_seconds": title_sec,
            "speaker_notes": {
                "opening_transition": "[FILL: 1-2 sentence opening hook tailored to this audience]",
                "talking_points": ["[FILL: Set expectations for the talk arc and key question]"],
                "jargon_translations": [],
                "timing_and_emphasis_cue": f"00:00–00:{int(title_sec):02d}",
                "conditions_and_qa": "Backup slides ready after main deck for Q&A.",
            },
            "evidence": [],
        }
    ]
    for i, (beat, layout, ev_str) in enumerate(beats, start=2):
        g = beat_group_map[beat]
        sec = round(rem_sec * (shares[g] / max(1, group_counts[g])))
        slides.append(
            {
                "slide_id": f"S{i}",
                "slide_role": "main",
                "narrative_beat": beat,
                "layout": layout,
                "title": f"[FILL: Single-Claim Title for {beat}]",
                "single_claim": f"[FILL: Concrete speakable claim grounded in source for {beat}]",
                "evidence_strength": ev_str,
                "allocated_seconds": sec,
                "bullets": ["[FILL: 3-4 concise evidence-backed points]"],
                "speaker_notes": {
                    "opening_transition": "[FILL: Smooth bridge from previous slide]",
                    "talking_points": ["[FILL: Spoken intuition and how to read evidence — do NOT copy bullets verbatim]"],
                    "jargon_translations": [],
                    "timing_and_emphasis_cue": f"Target ~{int(sec)}s",
                    "conditions_and_qa": "[FILL: Experimental conditions & Q&A backup link]",
                },
                "evidence": [
                    {
                        "source_file": sources[0]["path"] if sources else "source",
                        "label": "[FILL: Sec./Fig./Table]",
                        "section": "[FILL: Section name]",
                        "page": 1,
                        "quote_or_value": "[FILL: Exact verified value/unit or quote from source]",
                        "attribution": "this_paper",
                    }
                ],
            }
        )

    # Starter triage_log seeded directly from discovered candidates
    triage_log: List[Dict[str, Any]] = []
    for idx, cand in enumerate((report.get("combined_triage_candidates") or [])[:12], start=1):
        triage_log.append(
            {
                "item_id": f"T{idx}",
                "source_unit": cand["source_unit"],
                "unit_type": cand.get("unit_type", "other"),
                "source_locator": cand["source_locator"],
                "decision": "keep_main" if idx <= len(beats) else "move_to_backup",
                "target_slide_id": f"S{min(idx + 1, n_main)}" if idx <= len(beats) else None,
                "rationale": "[FILL: Explicit keep/backup/cut rationale tied to audience & duration]",
            }
        )
    if not triage_log:
        triage_log.append(
            {
                "item_id": "T1",
                "source_unit": "Primary problem, method, and quantitative results",
                "unit_type": "result_figure",
                "source_locator": "Sec. 1-4",
                "decision": "keep_main",
                "target_slide_id": "S2",
                "rationale": "[FILL: Explicit triage rationale]",
            }
        )

    qa_axes = ["mechanism_or_assumptions", "data_or_statistics", "baselines_or_controls", "limitations_or_scope"]
    qa_prep = [
        {
            "qa_id": f"QA{i}",
            "category": ax,
            "question": f"[FILL: Anticipated {ax} question for {aud_type}]",
            "why_asked": f"Key evaluation axis ({ax}) for {aud_cfg['label']}.",
            "linked_main_slides": ["S2"],
            "linked_backup_slide": None,
            "source_evidence": "[FILL: Exact Sec./Page/Table/Fig.]",
            "verbal_answer": "[FILL: Evidence-consistent concise verbal answer]",
            "boundary_disclaimer": "[FILL: Honest statement of what the source did NOT validate]",
        }
        for i, ax in enumerate(qa_axes, start=1)
    ]

    skeleton: Dict[str, Any] = {
        "schema_version": "2.0",
        "case_id": c.get("case_id") or "unknown_case",
        "mode": mode,
        "language": lang,
        "source_materials": sources,
        "goal_contract": {
            "talk_type": talk_type,
            "primary_objective": str(c.get("goal_raw") or f"[FILL: Observable outcome to achieve for {aud_cfg['label']} in {main_min:.0f} min]"),
            "checkable_outcomes": ["[FILL: Checkable outcome 1]", "[FILL: Checkable outcome 2]"],
            "claim_strength_ceiling": "direct_experimental",
        },
        "audience_profile": {
            "audience_type": aud_type,
            "prior_knowledge": str(c.get("audience_raw") or aud_cfg["label"]),
            "key_concerns": ["[FILL: Primary audience concern 1]", "[FILL: Primary audience concern 2]"],
            "jargon_policy": aud_cfg["default_jargon_policy"],
            "defined_acronyms": top_acronyms,
        },
        "time_budget": {
            "total_duration_minutes": round(main_min + qa_min, 1),
            "main_talk_minutes": main_min,
            "qa_buffer_minutes": qa_min,
            "min_main_slides": min_slides,
            "max_main_slides": max_slides,
            "include_backup_in_pptx": True,
            "speaking_rate_wpm": 135,
            "speaking_rate_cpm": 205,
        },
        "triage_log": triage_log,
        "slides": slides,
        "qa_preparation": qa_prep,
        "uncertainty": list(c.get("constraint_warnings") or []),
    }
    if mode == "edit" and report.get("starting_deck"):
        # Clean empty list (zero literal [FILL:] in untouched ops); append only concrete edits addressing starting_deck.diagnostics
        skeleton["edit_operations"] = []
    return skeleton


def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect academic talk sources, constraints, template, and starting deck.")
    ap.add_argument("--case-json", type=str, default=None, help="Path to case.json")
    ap.add_argument("--task-md", type=str, default=None, help="Optional path to task.md")
    ap.add_argument("--input-dir", type=str, default=None, help="Directory containing source materials")
    ap.add_argument("--pdf", action="append", default=[], help="Explicit PDF source path (repeatable)")
    ap.add_argument("--text", action="append", default=[], help="Explicit Markdown/text source path (repeatable)")
    ap.add_argument("--template", type=str, default=None, help="Explicit template .pptx path")
    ap.add_argument("--starting-deck", type=str, default=None, help="Explicit starting_deck.pptx path (edit mode)")
    ap.add_argument("--out-dir", type=str, required=True, help="Output directory for inspection artifacts")
    ap.add_argument("--render-pages", action="store_true", help="Render PDF pages to PNGs for visual bbox verification")
    ap.add_argument("--ocr-if-scanned", action="store_true", help="Run tesseract OCR on low-text/scanned PDF pages")
    ap.add_argument("--emit-skeleton", nargs="?", const="AUTO", default=None, help="Emit pre-populated draft_talk_plan.json (optional explicit path, else <out_dir>/draft_talk_plan.json)")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    input_dir = Path(args.input_dir) if args.input_dir else None

    case_data: Dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        case_data = load_json(args.case_json)
    elif input_dir and (input_dir / "case.json").exists():
        case_data = load_json(input_dir / "case.json")

    task_md_text = ""
    task_md_path = Path(args.task_md) if args.task_md else (input_dir / "task.md" if input_dir else None)
    if task_md_path and task_md_path.exists():
        task_md_text = task_md_path.read_text(encoding="utf-8", errors="replace")

    constraints = parse_constraints_from_case(case_data, task_md_text)
    cli_tools = detect_cli_tools()
    py_pkgs = detect_python_packages()
    font_info = discover_system_fonts()

    discovered = discover_inputs(
        input_dir=input_dir,
        explicit_pdfs=args.pdf,
        explicit_texts=args.text,
        explicit_template=args.template,
        explicit_starting_deck=args.starting_deck,
        case_data=case_data,
    )

    papers_reports: List[Dict[str, Any]] = []
    text_reports: List[Dict[str, Any]] = []
    source_catalog_keys: Set[str] = set()
    source_numeric_pairs: Set[Tuple[str, str]] = set()
    source_raw_numbers: Set[str] = set()
    combined_triage_candidates: List[Dict[str, Any]] = []

    for pdf_p in discovered["pdfs"]:
        rep = inspect_pdf(
            pdf_p,
            out_dir=out_dir,
            render_pages=args.render_pages,
            ocr_if_scanned=args.ocr_if_scanned,
            cli_tools=cli_tools,
        )
        papers_reports.append(rep)
        for it in rep.get("figure_table_catalog", []):
            source_catalog_keys.add(it["canonical"].lower())
            source_catalog_keys.add(it["canonical_base"].lower())
        for ni in rep.get("numeric_index", []):
            num_variants = {ni["abs_number"], ni["number"]}
            for nv in list(num_variants):
                if "." in nv:
                    num_variants.add(nv.rstrip("0").rstrip("."))
                elif nv.lstrip("+-").isdigit():
                    num_variants.add(nv + ".0")
            for nv in num_variants:
                if not nv:
                    continue
                source_raw_numbers.add(nv)
                if ni["unit"]:
                    source_numeric_pairs.add((nv, ni["unit"]))
        combined_triage_candidates.extend(rep.get("triage_candidates", []))

    for txt_p in discovered["texts"]:
        rep = inspect_text_document(txt_p, out_dir=out_dir)
        text_reports.append(rep)
        for it in rep.get("figure_table_catalog", []):
            source_catalog_keys.add(it["canonical"].lower())
            source_catalog_keys.add(it["canonical_base"].lower())
        for ni in rep.get("numeric_index", []):
            num_variants = {ni["abs_number"], ni["number"]}
            for nv in list(num_variants):
                if "." in nv:
                    num_variants.add(nv.rstrip("0").rstrip("."))
                elif nv.lstrip("+-").isdigit():
                    num_variants.add(nv + ".0")
            for nv in num_variants:
                if not nv:
                    continue
                source_raw_numbers.add(nv)
                if ni["unit"]:
                    source_numeric_pairs.add((nv, ni["unit"]))
        combined_triage_candidates.extend(rep.get("triage_candidates", []))

    tabular_reports: List[Dict[str, Any]] = []
    for tab_p in discovered.get("tabular", []):
        rep = inspect_tabular_file(tab_p)
        tabular_reports.append(rep)
        for ni in rep.get("numeric_index", []):
            num_variants = {ni["abs_number"], ni["number"]}
            for nv in list(num_variants):
                if "." in nv:
                    num_variants.add(nv.rstrip("0").rstrip("."))
                elif nv.lstrip("+-").isdigit():
                    num_variants.add(nv + ".0")
            for nv in num_variants:
                if not nv:
                    continue
                source_raw_numbers.add(nv)
                if ni["unit"]:
                    source_numeric_pairs.add((nv, ni["unit"]))

    template_report = (
        inspect_template_pptx(discovered["template"], font_info)
        if discovered["template"]
        else None
    )
    starting_deck_report = (
        inspect_starting_deck(
            discovered["starting_deck"],
            source_catalog_keys=source_catalog_keys,
            source_numeric_pairs=source_numeric_pairs,
            source_raw_numbers=source_raw_numbers,
            constraints=constraints,
            font_info=font_info,
        )
        if discovered["starting_deck"]
        else None
    )

    recommended_mode = "edit" if starting_deck_report and starting_deck_report.get("status") == "ok" else "create"
    if starting_deck_report and starting_deck_report.get("status") == "ok":
        recommended_workflow = "mode_c_surgical_edit"
    elif template_report and template_report.get("status") == "ok":
        recommended_workflow = "mode_b_composable_template"
    else:
        recommended_workflow = "mode_a_declarative"

    pptx_inventory = {
        "template": (
            {
                "path": template_report["path"],
                "slide_width_in": template_report["slide_width_in"],
                "slide_height_in": template_report["slide_height_in"],
                "masters": template_report.get("masters", []),
                "theme_colors": template_report.get("theme_colors", {}),
                "theme_fonts": template_report.get("theme_fonts", {}),
                "layouts": template_report.get("layouts", []),
                "sample_slides": template_report.get("sample_slides_inventory", []),
            }
            if template_report and template_report.get("status") == "ok"
            else None
        ),
        "starting_deck": (
            {
                "path": starting_deck_report["path"],
                "slide_width_in": starting_deck_report["slide_width_in"],
                "slide_height_in": starting_deck_report["slide_height_in"],
                "masters": starting_deck_report.get("masters", []),
                "theme_colors": starting_deck_report.get("theme_colors", {}),
                "theme_fonts": starting_deck_report.get("theme_fonts", {}),
                "layouts": starting_deck_report.get("layouts", []),
                "slides": starting_deck_report.get("forensic_slides", []),
            }
            if starting_deck_report and starting_deck_report.get("status") == "ok"
            else None
        ),
    }

    report = {
        "schema_version": "2.0",
        "constraints": constraints,
        "recommended_mode": recommended_mode,
        "recommended_workflow": recommended_workflow,
        "environment": {
            "cli_tools": cli_tools,
            "python_packages": py_pkgs,
            "system_fonts": {
                "available": font_info.get("available", False),
                "total_families": font_info.get("total_families", 0),
                "cjk_families": font_info.get("cjk_families", [])[:25],
                "latin_families_sample": font_info.get("latin_families", [])[:25],
            },
        },
        "papers": papers_reports,
        "text_documents": text_reports,
        "tabular_datasets": tabular_reports,
        "template": template_report,
        "starting_deck": starting_deck_report,
        "pptx_inventory": pptx_inventory,
        "combined_triage_candidates": combined_triage_candidates,
        "audience_profiles_available": list(AUDIENCE_PROFILES.keys()),
    }

    out_path = out_dir / "inspection_report.json"
    save_json(out_path, report)

    skeleton_path: Optional[Path] = None
    if args.emit_skeleton:
        skeleton_path = (out_dir / "draft_talk_plan.json") if args.emit_skeleton == "AUTO" else Path(args.emit_skeleton)
        save_json(skeleton_path, build_draft_talk_plan_skeleton(report))

    print(
        json.dumps(
            {
                "status": "ok",
                "inspection_report": str(out_path),
                "draft_talk_plan": str(skeleton_path) if skeleton_path else None,
                "recommended_mode": recommended_mode,
                "recommended_workflow": recommended_workflow,
                "papers_count": len(papers_reports),
                "text_docs_count": len(text_reports),
                "tabular_count": len(tabular_reports),
                "has_template": template_report is not None,
                "has_starting_deck": starting_deck_report is not None,
                "triage_candidates_count": len(combined_triage_candidates),
                "constraint_warnings": constraints["constraint_warnings"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
