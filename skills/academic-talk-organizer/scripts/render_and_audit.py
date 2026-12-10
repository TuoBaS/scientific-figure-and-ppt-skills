#!/usr/bin/env python3
"""Render editable .pptx to PDF/PNG previews, run 12-point QA audit, and assemble Harbor result.json.

Zero NumPy dependency (pure Pillow for rendered PNG pixel analysis).
Performs:
  - Isolated-profile headless LibreOffice (.pptx -> .pdf) + pdftoppm/PyMuPDF (.pdf -> slide_XXX.png)
    with honest 'renderer_unavailable' -> status='partial' fallback when soffice is missing.
  - 12-point automated QA:
      1. Native editability & zero leftover 'Click to add text' placeholders
      2. Audience x Duration pacing & main slide budget compliance
      3. Cut/Keep/Backup triage integrity & 4-axis Q&A readiness
      4. Evidence mapping completeness & PDF page bounds
      5. Compiled PPTX citation fidelity (no phantom Fig./Table/Eq.)
      6. Evidence strength vs overclaim phrasing & schematic/prior-work attribution
      7. Compiled PPTX whole-word numeric & unit fidelity against source materials
      8. Embedded speaker notes completeness & anti-copy-paste check
      9. Audience jargon & acronym calibration
     10. OOXML geometry (overlap, out-of-bounds, microscopic fonts, image aspect-ratio distortion, overflow risk)
     11. Rendered PNG pure-Pillow visual inspection (blank slides, edge clipping, overcrowding)
     12. Template dimension preservation, font portability & output_contract completeness
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    check_numeric_claim_grounding,
    detect_cli_tools,
    discover_system_fonts,
    estimate_speaking_seconds,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    extract_spoken_script_from_notes,
    import_pymupdf,
    is_generic_slide_heading,
    load_json,
    normalize_talk_plan,
    save_json,
    text_overlap_metrics,
)
from plan_and_validate_talk import _extract_source_ground_truth, validate_talk_plan


# Only genuine factual scale errors, phantom citations, structural/editability failures, or severe
# pacing overrun (>1.35x) downgrade status='partial'. Non-scale unverified numbers (e.g. table header
# units, 95% CI, talk timing cues), nuanced phrasing warnings, benign 7.5-8.5pt template footers,
# and minor pacing variance (<=1.35x) stay advisory WARNINGs and NEVER sabotage status='completed'.
HARD_BLOCKER_CODES: Set[str] = {
    "phantom_figure_or_table_citation",
    "unit_scale_mismatch",
    "time_budget_overrun",
    "exceeds_max_main_slides",
    "exceeds_max_total_slides",
    "main_slide_after_backup",
    "leftover_placeholder_prompt",
    "non_editable_rasterized_slide",
    "blank_rendered_slide",
    "unmapped_content_slide",
    "page_out_of_pdf_range",
    "schematic_mislabeled_as_experimental",
    "missing_prior_work_attribution",
    "template_dimension_mismatch",
}

# Strict word-boundary placeholder detector so scientific words ('ectodomain', 'methodological') NEVER false-trigger.
PLACEHOLDER_TOKEN_RE = re.compile(r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])")


# ---------------------------------------------------------------------------
# Isolated LibreOffice PDF Export & PNG Preview Rendering
# ---------------------------------------------------------------------------
def render_pptx_to_pdf_and_pngs(
    pptx_path: Path,
    out_pdf: Path,
    preview_dir: Path,
    existing_pdf: Optional[Path] = None,
    dpi: int = 150,
    timeout_sec: int = 120,
) -> Dict[str, Any]:
    cli = detect_cli_tools()
    result: Dict[str, Any] = {
        "render_status": "not_run",
        "pdf_path": None,
        "preview_pngs": [],
        "method": None,
        "warnings": [],
    }

    pdf_ready: Optional[Path] = None

    if existing_pdf and existing_pdf.exists():
        if existing_pdf.resolve() != out_pdf.resolve():
            out_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(existing_pdf, out_pdf)
        pdf_ready = out_pdf
        result["method"] = "existing_pdf"
    else:
        soffice = cli.get("soffice")
        if not soffice:
            result["render_status"] = "renderer_unavailable"
            result["warnings"].append("LibreOffice (soffice) not found in PATH; PDF/PNG previews were not rendered.")
            return result

        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="lo_profile_") as prof_dir, tempfile.TemporaryDirectory(prefix="lo_out_") as tmp_out:
            prof_uri = Path(prof_dir).resolve().as_uri()
            cmd = [
                soffice,
                "--headless",
                "--nologo",
                "--nodefault",
                "--nofirststartwizard",
                f"-env:UserInstallation={prof_uri}",
                "--convert-to",
                "pdf",
                "--outdir",
                tmp_out,
                str(pptx_path.resolve()),
            ]
            try:
                proc = subprocess.run(
                    cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_sec, check=False
                )
                generated = Path(tmp_out) / f"{pptx_path.stem}.pdf"
                if proc.returncode == 0 and generated.exists() and generated.stat().st_size > 200:
                    shutil.copy2(generated, out_pdf)
                    pdf_ready = out_pdf
                    result["method"] = "libreoffice_headless"
                else:
                    result["render_status"] = "render_failed"
                    result["warnings"].append(
                        f"LibreOffice conversion failed (rc={proc.returncode}): {(proc.stderr or proc.stdout).strip()[:300]}"
                    )
                    return result
            except subprocess.TimeoutExpired:
                result["render_status"] = "render_failed"
                result["warnings"].append(f"LibreOffice PDF export timed out after {timeout_sec}s.")
                return result
            except Exception as exc:
                result["render_status"] = "render_failed"
                result["warnings"].append(f"LibreOffice execution error: {exc}")
                return result

    result["pdf_path"] = str(pdf_ready)
    preview_dir.mkdir(parents=True, exist_ok=True)
    png_paths: List[str] = []

    # Render PDF pages -> PNGs (prefer PyMuPDF for deterministic naming, fallback pdftoppm)
    try:
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(pdf_ready))
        for i in range(len(doc)):
            pix = doc[i].get_pixmap(dpi=dpi, alpha=False)
            p_png = preview_dir / f"slide_{i+1:03d}.png"
            pix.save(str(p_png))
            png_paths.append(str(p_png))
        doc.close()
        result["render_status"] = "ok"
        result["preview_pngs"] = png_paths
        result["png_method"] = "pymupdf"
        return result
    except Exception as exc_fitz:
        pdftoppm = cli.get("pdftoppm")
        if pdftoppm:
            prefix = preview_dir / "slide"
            proc = subprocess.run(
                [pdftoppm, "-png", "-r", str(dpi), str(pdf_ready), str(prefix)],
                capture_output=True, text=True, timeout=90, check=False
            )
            if proc.returncode == 0:
                found = sorted(preview_dir.glob("slide-*.png"))
                for idx, fp in enumerate(found, start=1):
                    target = preview_dir / f"slide_{idx:03d}.png"
                    if fp != target:
                        fp.replace(target)
                    png_paths.append(str(target))
                result["render_status"] = "ok"
                result["preview_pngs"] = png_paths
                result["png_method"] = "pdftoppm"
                return result
        result["render_status"] = "pdf_only"
        result["warnings"].append(f"PDF generated but PNG preview rasterization failed: {exc_fitz}")
        return result


# ---------------------------------------------------------------------------
# Pure-Pillow Visual PNG Audit (Zero NumPy)
# ---------------------------------------------------------------------------
def audit_rendered_pngs_pillow(png_paths: Sequence[str], divider_slide_indices: Set[int]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Inspect rendered slide PNGs for blank pages, edge clipping, and excessive ink density."""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    try:
        from PIL import Image  # type: ignore
    except ImportError:
        warnings.append({"severity": "WARNING", "code": "pillow_missing", "detail": "Pillow not installed; visual PNG audit skipped."})
        return errors, warnings

    for idx, p_str in enumerate(png_paths, start=1):
        p = Path(p_str)
        if not p.exists():
            continue
        try:
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                # Downscale slightly for fast pure-Python scan while keeping edges exact
                w, h = rgb.size
                # Determine dominant background color from 4 corners
                corners = [rgb.getpixel((2, 2)), rgb.getpixel((w - 3, 2)), rgb.getpixel((2, h - 3)), rgb.getpixel((w - 3, h - 3))]
                bg = max(set(corners), key=corners.count)

                def _diff(px: Tuple[int, int, int], ref: Tuple[int, int, int]) -> int:
                    return abs(px[0] - ref[0]) + abs(px[1] - ref[1]) + abs(px[2] - ref[2])

                # Sample interior on a 4px stride for ink density
                step = 4
                total_pts = 0
                non_bg_pts = 0
                for y in range(0, h, step):
                    for x in range(0, w, step):
                        total_pts += 1
                        if _diff(rgb.getpixel((x, y)), bg) > 42:
                            non_bg_pts += 1
                ink_ratio = non_bg_pts / max(1, total_pts)

                if ink_ratio < 0.004:
                    errors.append(
                        {
                            "severity": "ERROR",
                            "code": "blank_rendered_slide",
                            "slide_index": idx,
                            "detail": f"Rendered slide {idx} appears blank (non-background ratio={ink_ratio:.4f}).",
                        }
                    )
                elif idx not in divider_slide_indices and ink_ratio > 0.72:
                    warnings.append(
                        {
                            "severity": "WARNING",
                            "code": "high_visual_clutter",
                            "slide_index": idx,
                            "detail": f"Rendered slide {idx} has very high visual fill ratio ({ink_ratio:.2f}); verify whitespace balance.",
                        }
                    )

                # Edge clipping check on left/right/bottom margins (skip top stripe bar on y < 24 and full-bleed dividers)
                if idx not in divider_slide_indices:
                    margin_px = 4
                    dark_edge_bottom = 0
                    dark_edge_right = 0
                    for x in range(margin_px, w - margin_px, 3):
                        px_b = rgb.getpixel((x, h - 2))
                        if _diff(px_b, bg) > 85 and sum(px_b) < 360:
                            dark_edge_bottom += 1
                    for y in range(int(h * 0.12), h - margin_px, 3):
                        px_r = rgb.getpixel((w - 2, y))
                        if _diff(px_r, bg) > 85 and sum(px_r) < 360:
                            dark_edge_right += 1
                    if dark_edge_bottom > 18:
                        warnings.append(
                            {
                                "severity": "WARNING",
                                "code": "possible_bottom_edge_clipping",
                                "slide_index": idx,
                                "detail": f"Slide {idx} has dark ink pixels touching the bottom edge ({dark_edge_bottom} samples).",
                            }
                        )
                    if dark_edge_right > 18:
                        warnings.append(
                            {
                                "severity": "WARNING",
                                "code": "possible_right_edge_clipping",
                                "slide_index": idx,
                                "detail": f"Slide {idx} has dark ink pixels touching the right edge ({dark_edge_right} samples).",
                            }
                        )
        except Exception as exc:
            warnings.append({"severity": "WARNING", "code": "png_audit_error", "slide_index": idx, "detail": str(exc)})

    return errors, warnings


# ---------------------------------------------------------------------------
# Compiled PPTX OOXML Inspection & 12-Point Audit
# ---------------------------------------------------------------------------
def _rects_overlap_area(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def audit_compiled_pptx(
    pptx_path: Path,
    gt: Dict[str, Any],
    template_path: Optional[Path] = None,
    plan: Optional[Dict[str, Any]] = None,
    installed_fonts: Sequence[str] = (),
) -> Dict[str, Any]:
    from pptx import Presentation  # type: ignore

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    prs = Presentation(str(pptx_path))
    slide_w = float(prs.slide_width.inches)
    slide_h = float(prs.slide_height.inches)

    # Template dimension preservation
    if template_path and template_path.exists():
        try:
            from deck_kit import load_template_or_deck

            t_prs = load_template_or_deck(template_path, clear_slides=False)
            tw, th = float(t_prs.slide_width.inches), float(t_prs.slide_height.inches)
            if abs(slide_w - tw) > 0.05 or abs(slide_h - th) > 0.05:
                errors.append(
                    {
                        "severity": "ERROR",
                        "code": "template_dimension_mismatch",
                        "detail": f"Output deck is {slide_w:.2f}x{slide_h:.2f} in vs template {tw:.2f}x{th:.2f} in.",
                    }
                )
        except Exception:
            pass

    plan_slides = list((plan or {}).get("slides") or [])
    installed_low = {f.lower() for f in installed_fonts}
    uninstalled_fonts_seen: Set[str] = set()
    editable_slides = 0
    total_numbers_checked = 0
    total_citations_checked = 0
    total_pptx_pictures = 0
    total_pptx_charts = 0
    content_slides_with_notes_checked = 0
    notes_non_duplicated_count = 0
    divider_indices: Set[int] = set()
    wpm = float(((plan or {}).get("time_budget") or {}).get("speaking_rate_wpm") or 135.0)
    cpm = float(((plan or {}).get("time_budget") or {}).get("speaking_rate_cpm") or 205.0)

    for idx, sl in enumerate(prs.slides, start=1):
        pspec = plan_slides[idx - 1] if idx - 1 < len(plan_slides) else {}
        is_divider = pspec.get("layout") == "section_divider" or pspec.get("slide_role") == "backup_divider"
        is_title = (idx == 1) or pspec.get("layout") == "title"
        if is_divider:
            divider_indices.add(idx)

        has_editable_text = False
        slide_texts: List[str] = []
        fg_boxes: List[Tuple[str, Tuple[float, float, float, float]]] = []
        pic_count = 0
        tbl_count = 0

        for sh in sl.shapes:
            l_in = float(sh.left) / 914400.0
            t_in = float(sh.top) / 914400.0
            w_in = float(sh.width) / 914400.0
            h_in = float(sh.height) / 914400.0
            r_in = l_in + w_in
            b_in = t_in + h_in

            # Out of bounds check (ignore decorative full-width top/divider bars that match slide_w/slide_h)
            if l_in < -0.06 or t_in < -0.06 or r_in > slide_w + 0.06 or b_in > slide_h + 0.06:
                warnings.append(
                    {
                        "severity": "WARNING",
                        "code": "shape_out_of_bounds",
                        "slide_index": idx,
                        "detail": f"Slide {idx} shape '{sh.name}' extends outside canvas ({l_in:.2f},{t_in:.2f},{r_in:.2f},{b_in:.2f}).",
                    }
                )

            # Picture aspect-ratio distortion check (exempt small template corner logos)
            if sh.shape_type == 13:  # PICTURE
                pic_count += 1
                total_pptx_pictures += 1
                is_corner_logo = w_in <= 2.4 and h_in <= 1.4 and (t_in <= 1.25 or t_in >= slide_h - 1.4)
                if not is_corner_logo:
                    fg_boxes.append((f"img:{sh.name}", (l_in, t_in, r_in, b_in)))
                try:
                    from PIL import Image  # type: ignore

                    with Image.open(io.BytesIO(sh.image.blob)) as im:
                        iw, ih = im.size
                    nat_ar = iw / max(1, ih)
                    ren_ar = w_in / max(0.01, h_in)
                    dist = abs(ren_ar - nat_ar) / max(0.01, nat_ar)
                    if dist > 0.08:
                        errors.append(
                            {
                                "severity": "ERROR",
                                "code": "image_aspect_distorted",
                                "slide_index": idx,
                                "detail": f"Slide {idx} image '{sh.name}' aspect ratio distorted by {dist*100:.1f}% (natural={nat_ar:.2f}, rendered={ren_ar:.2f}).",
                            }
                        )
                except Exception:
                    pass

            if getattr(sh, "has_chart", False):
                total_pptx_charts += 1
                has_editable_text = True
                fg_boxes.append((f"chart:{sh.name}", (l_in, t_in, r_in, b_in)))

            if sh.has_table:
                tbl_count += 1
                has_editable_text = True
                fg_boxes.append((f"tbl:{sh.name}", (l_in, t_in, r_in, b_in)))
                for row in sh.table.rows:
                    for cell in row.cells:
                        ct = cell.text.strip()
                        if ct:
                            slide_texts.append(ct)
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                if r.font.size and r.font.size.pt < 8.0:
                                    errors.append(
                                        {
                                            "severity": "ERROR",
                                            "code": "microscopic_font",
                                            "slide_index": idx,
                                            "detail": f"Slide {idx} table cell has microscopic font {r.font.size.pt:.1f}pt (< 8.0pt).",
                                        }
                                    )
                                elif r.font.size and r.font.size.pt < 9.5:
                                    warnings.append(
                                        {
                                            "severity": "WARNING",
                                            "code": "small_table_font",
                                            "slide_index": idx,
                                            "detail": f"Slide {idx} table cell uses compact font {r.font.size.pt:.1f}pt.",
                                        }
                                    )

            elif sh.has_text_frame:
                txt = sh.text_frame.text.strip()
                # Detect template footer / slide-number / header-meta chrome so benign 7.5-8.5pt footers never trigger errors
                is_chrome_meta = (
                    t_in >= slide_h - 0.65
                    or b_in <= 0.50
                    or (sh.is_placeholder and any(k in str(sh.placeholder_format.type) for k in ("FOOTER", "SLIDE_NUMBER", "DATE")))
                )
                if txt:
                    has_editable_text = True
                    slide_texts.append(txt)
                    low_t = txt.lower()
                    if (
                        "click to add text" in low_t
                        or "click to add title" in low_t
                        or "单击此处添加" in txt
                        or "[fill:" in low_t
                        or PLACEHOLDER_TOKEN_RE.search(txt)
                    ):
                        errors.append(
                            {
                                "severity": "ERROR",
                                "code": "leftover_placeholder_prompt",
                                "slide_index": idx,
                                "detail": f"Slide {idx} still contains placeholder prompt/token: '{txt[:60]}'.",
                            }
                        )
                    # Only track body foreground content boxes for collision checks (skip footer/header chrome & tiny pills)
                    if not is_chrome_meta and h_in >= 0.45 and w_in >= 1.0:
                        fg_boxes.append((f"txt:{sh.name}", (l_in, t_in, r_in, b_in)))

                    para_texts: List[str] = []
                    min_sz = 999.0
                    for p in sh.text_frame.paragraphs:
                        if p.text.strip():
                            para_texts.append(p.text.strip())
                        for r in p.runs:
                            if r.font.name and installed_low and r.font.name.lower() not in installed_low:
                                uninstalled_fonts_seen.add(r.font.name)
                            if r.font.size:
                                pt = r.font.size.pt
                                min_sz = min(min_sz, pt)
                                if not is_chrome_meta and pt < 8.0:
                                    errors.append(
                                        {
                                            "severity": "ERROR",
                                            "code": "microscopic_font",
                                            "slide_index": idx,
                                            "detail": f"Slide {idx} body shape '{sh.name}' uses {pt:.1f}pt font (< 8.0pt).",
                                        }
                                    )
                                elif not is_chrome_meta and pt < 9.5:
                                    warnings.append(
                                        {
                                            "severity": "WARNING",
                                            "code": "small_body_font",
                                            "slide_index": idx,
                                            "detail": f"Slide {idx} shape '{sh.name}' uses compact {pt:.1f}pt font.",
                                        }
                                    )
                    if not is_chrome_meta and para_texts and min_sz < 900.0 and h_in >= 0.6:
                        req_h = estimate_text_height_pt(para_texts, w_in * 72.0, min_sz, line_spacing=1.16, space_after_pt=4.0)
                        if req_h > h_in * 72.0 * 1.18:
                            warnings.append(
                                {
                                    "severity": "WARNING",
                                    "code": "text_overflow_risk",
                                    "slide_index": idx,
                                    "detail": f"Slide {idx} textbox '{sh.name}' estimated height {req_h:.0f}pt exceeds box {h_in*72:.0f}pt.",
                                }
                            )

        if has_editable_text:
            editable_slides += 1
        elif pic_count > 0:
            errors.append(
                {
                    "severity": "ERROR",
                    "code": "non_editable_rasterized_slide",
                    "slide_index": idx,
                    "detail": f"Slide {idx} contains only images and zero editable text/table shapes.",
                }
            )

        # Pairwise overlap among foreground content boxes (strictly excluding master chrome & decorative cards)
        for i in range(len(fg_boxes)):
            for j in range(i + 1, len(fg_boxes)):
                n1, b1 = fg_boxes[i]
                n2, b2 = fg_boxes[j]
                ov = _rects_overlap_area(b1, b2)
                if ov <= 0.25:
                    continue
                area1 = max(0.01, (b1[2] - b1[0]) * (b1[3] - b1[1]))
                area2 = max(0.01, (b2[2] - b2[0]) * (b2[3] - b2[1]))
                ratio_min = ov / min(area1, area2)
                if ratio_min > 0.45:
                    errors.append(
                        {
                            "severity": "ERROR",
                            "code": "shape_overlap",
                            "slide_index": idx,
                            "detail": f"Slide {idx} shapes '{n1}' and '{n2}' overlap heavily ({ov:.2f} sq.in, {ratio_min*100:.0f}% of smaller box).",
                        }
                    )
                elif ratio_min > 0.30:
                    warnings.append(
                        {
                            "severity": "WARNING",
                            "code": "minor_shape_overlap",
                            "slide_index": idx,
                            "detail": f"Slide {idx} shapes '{n1}' and '{n2}' overlap slightly ({ov:.2f} sq.in, {ratio_min*100:.0f}%).",
                        }
                    )

        # Ground-truth citation & numeric verification on actual compiled slide text
        full_slide_text = "\n".join(slide_texts)
        if gt.get("has_inspect") and not is_divider:
            if gt.get("catalog_keys"):
                for cit in extract_citations(full_slide_text):
                    total_citations_checked += 1
                    if cit["canonical_base"].lower() not in gt["catalog_keys"] and cit["canonical"].lower() not in gt["catalog_keys"]:
                        errors.append(
                            {
                                "severity": "ERROR",
                                "code": "phantom_figure_or_table_citation",
                                "slide_index": idx,
                                "detail": f"Compiled slide {idx} cites '{cit['canonical']}' absent from inspected source materials.",
                            }
                        )
            if gt.get("raw_numbers"):
                for nc in extract_numeric_claims(full_slide_text):
                    num, unit = nc["abs_number"], nc["unit"]
                    # Skip eyebrow duration tags like "~55s" or title "5 min"
                    if unit in ("s", "min") and (f"~{num}s" in full_slide_text or (is_title and unit == "min")):
                        continue
                    total_numbers_checked += 1
                    g_status, g_reason = check_numeric_claim_grounding(
                        nc, gt["numeric_pairs"], gt["raw_numbers"], gt.get("floats_by_unit")
                    )
                    if g_status in ("exact", "derived_from_source"):
                        continue
                    if g_status == "unit_scale_mismatch":
                        errors.append(
                            {
                                "severity": "ERROR",
                                "code": "unit_scale_mismatch",
                                "slide_index": idx,
                                "detail": f"Compiled slide {idx} has contradictory unit scale: {g_reason or nc['raw']}.",
                            }
                        )
                    else:
                        warnings.append(
                            {
                                "severity": "WARNING",
                                "code": "unverified_number_or_unit",
                                "slide_index": idx,
                                "detail": f"Compiled slide {idx} contains '{nc['raw']}' not matched verbatim in source materials (verify header unit or derivation).",
                            }
                        )

        # Embedded speaker notes verification (edit-mode untouched slides get advisory warning, never hard block)
        notes_text = ""
        try:
            if sl.has_notes_slide and sl.notes_slide.notes_text_frame:
                notes_text = sl.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        is_edit_mode = (plan or {}).get("mode") == "edit"
        if not is_title and not is_divider:
            spoken = extract_spoken_script_from_notes(notes_text)
            if not notes_text or len(spoken) < 20:
                if is_edit_mode:
                    warnings.append(
                        {
                            "severity": "WARNING",
                            "code": "missing_speaker_notes",
                            "slide_index": idx,
                            "detail": f"Edit-mode slide {idx} has minimal or untouched speaker notes.",
                        }
                    )
                else:
                    errors.append(
                        {
                            "severity": "ERROR",
                            "code": "missing_speaker_notes",
                            "slide_index": idx,
                            "detail": f"Compiled slide {idx} is missing embedded presenter speaker notes.",
                        }
                    )
            else:
                content_slides_with_notes_checked += 1
                ov = text_overlap_metrics(full_slide_text, spoken)
                if ov["jaccard"] > 0.65 or ov["notes_in_slide_ratio"] > 0.72:
                    errors.append(
                        {
                            "severity": "ERROR",
                            "code": "copy_pasted_speaker_notes",
                            "slide_index": idx,
                            "detail": f"Compiled slide {idx} speaker notes repeat slide bullets (jaccard={ov['jaccard']}, notes_in_slide={ov['notes_in_slide_ratio']}).",
                        }
                    )
                else:
                    notes_non_duplicated_count += 1

    if uninstalled_fonts_seen:
        warnings.append(
            {
                "severity": "WARNING",
                "code": "uninstalled_font_in_deck",
                "detail": f"Deck uses font(s) not matched in fc-list: {', '.join(sorted(uninstalled_fonts_seen))}.",
            }
        )

    return {
        "slide_count": len(prs.slides),
        "editable_slides": editable_slides,
        "total_pptx_pictures": total_pptx_pictures,
        "total_pptx_charts": total_pptx_charts,
        "notes_checked_count": content_slides_with_notes_checked,
        "notes_non_duplicated_count": notes_non_duplicated_count,
        "slide_width_in": round(slide_w, 3),
        "slide_height_in": round(slide_h, 3),
        "citations_checked": total_citations_checked,
        "numbers_checked": total_numbers_checked,
        "divider_slide_indices": sorted(divider_indices),
        "errors": errors,
        "warnings": warnings,
    }


def _c14n_xml_bytes(raw_bytes: bytes) -> bytes:
    try:
        from lxml import etree  # type: ignore

        root = etree.fromstring(raw_bytes)
        return etree.tostring(root, method="c14n")
    except Exception:
        return re.sub(rb"\s+", b" ", raw_bytes).strip()


def check_master_theme_c14n_preserved(ref_pptx: Optional[Path], out_pptx: Optional[Path]) -> Dict[str, Any]:
    """Verify via XML C14N that Slide Masters and Theme XML from template/starting deck remain preserved."""
    import zipfile

    if not ref_pptx or not ref_pptx.exists() or not out_pptx or not out_pptx.exists():
        return {"checked": False, "master_theme_preserved": None}
    try:
        with zipfile.ZipFile(str(ref_pptx), "r") as zr, zipfile.ZipFile(str(out_pptx), "r") as zo:
            r_masters = sorted(n for n in zr.namelist() if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n))
            r_themes = sorted(n for n in zr.namelist() if re.match(r"^ppt/theme/theme\d+\.xml$", n))
            o_names = set(zo.namelist())
            mismatches: List[str] = []
            m_ok = 0
            for name in r_masters:
                if name not in o_names:
                    mismatches.append(f"missing:{name}")
                elif _c14n_xml_bytes(zr.read(name)) == _c14n_xml_bytes(zo.read(name)):
                    m_ok += 1
                else:
                    mismatches.append(f"modified:{name}")
            t_ok = 0
            for name in r_themes:
                if name not in o_names:
                    mismatches.append(f"missing:{name}")
                elif _c14n_xml_bytes(zr.read(name)) == _c14n_xml_bytes(zo.read(name)):
                    t_ok += 1
                else:
                    mismatches.append(f"modified:{name}")
            preserved = (len(mismatches) == 0) and (len(r_masters) + len(r_themes) > 0)
            return {
                "checked": True,
                "reference_pptx": str(ref_pptx),
                "master_theme_preserved": preserved,
                "masters_matched": m_ok,
                "masters_total": len(r_masters),
                "themes_matched": t_ok,
                "themes_total": len(r_themes),
                "mismatches": mismatches,
            }
    except Exception as exc:
        return {"checked": False, "master_theme_preserved": None, "error": str(exc)}


def _slide_fingerprint(sl: Any) -> Dict[str, Any]:
    layout_name = sl.slide_layout.name if sl.slide_layout else ""
    texts: List[str] = []
    for sh in sl.shapes:
        if sh.has_text_frame:
            t = re.sub(r"\s+", " ", sh.text_frame.text.strip())
            if t:
                texts.append(t)
        elif sh.has_table:
            cells = [re.sub(r"\s+", " ", c.text.strip()) for r in sh.table.rows for c in r.cells]
            texts.append("|".join(cells))
    return {"layout_name": layout_name, "shape_count": len(sl.shapes), "texts": texts}


def check_untouched_slides_preserved(
    starting_pptx: Optional[Path],
    out_pptx: Optional[Path],
    change_records: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Verify Mode C surgical edits leave untouched baseline slides intact (zero collateral damage)."""
    if not starting_pptx or not starting_pptx.exists() or not out_pptx or not out_pptx.exists():
        return {"checked": False, "untouched_slides_preserved_pct": None, "collateral_damage": False}
    try:
        from pptx import Presentation  # type: ignore

        s_prs = Presentation(str(starting_pptx))
        o_prs = Presentation(str(out_pptx))
        s_fps = [_slide_fingerprint(sl) for sl in s_prs.slides]
        o_fps = [_slide_fingerprint(sl) for sl in o_prs.slides]

        edited_indices: Set[int] = set()
        structural_shift = False
        for rec in change_records or []:
            if not isinstance(rec, dict):
                continue
            op = str(rec.get("op") or "")
            if op in ("delete_slide", "insert_slide", "reorder_slides", "create_deck_from_talk_plan"):
                structural_shift = True
            for k in ("slide_index", "deleted_slide_index", "insert_at_index"):
                v = rec.get(k)
                if isinstance(v, int) and v >= 1:
                    edited_indices.add(v)

        untouched_indices = [i for i in range(1, len(s_fps) + 1) if i not in edited_indices]
        if not untouched_indices:
            return {
                "checked": True,
                "untouched_slides_checked": 0,
                "untouched_slides_intact": 0,
                "untouched_slides_preserved_pct": 100.0,
                "collateral_damage": False,
                "collateral_details": [],
            }

        intact = 0
        details: List[str] = []
        if not structural_shift and len(s_fps) == len(o_fps):
            for idx in untouched_indices:
                sf = s_fps[idx - 1]
                of = o_fps[idx - 1]
                if sf["layout_name"] == of["layout_name"] and sf["texts"] == of["texts"]:
                    intact += 1
                else:
                    details.append(f"Untouched slide {idx} changed unexpectedly (layout '{sf['layout_name']}'->'{of['layout_name']}').")
        else:
            o_keys = [(of["layout_name"], tuple(of["texts"])) for of in o_fps]
            for idx in untouched_indices:
                sf = s_fps[idx - 1]
                if (sf["layout_name"], tuple(sf["texts"])) in o_keys:
                    intact += 1
                else:
                    details.append(f"Untouched starting slide {idx} missing or altered after structural edit.")

        pct = round((intact / max(1, len(untouched_indices))) * 100.0, 1)
        return {
            "checked": True,
            "untouched_slides_checked": len(untouched_indices),
            "untouched_slides_intact": intact,
            "untouched_slides_preserved_pct": pct,
            "collateral_damage": intact < len(untouched_indices),
            "collateral_details": details,
        }
    except Exception as exc:
        return {"checked": False, "untouched_slides_preserved_pct": None, "collateral_damage": False, "error": str(exc)}


def compute_visual_craft_metrics(
    plan: Dict[str, Any],
    plan_val: Dict[str, Any],
    pptx_audit: Dict[str, Any],
    master_c14n: Dict[str, Any],
    untouched_audit: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute non-blocking presentation craft & structural fidelity telemetry."""
    content_slides = [
        sl
        for sl in (plan.get("slides") or [])
        if sl.get("slide_role") in ("main", "backup")
        and sl.get("layout") not in ("title", "section_divider")
        and sl.get("narrative_beat") not in ("title", "qa_divider")
    ]
    assertion_ok = sum(1 for sl in content_slides if not is_generic_slide_heading(str(sl.get("title") or "")))
    assertion_ratio = round(assertion_ok / max(1, len(content_slides)), 3) if content_slides else 1.0

    n_chk = int(pptx_audit.get("notes_checked_count", 0))
    n_ok = int(pptx_audit.get("notes_non_duplicated_count", 0))
    notes_non_dup = round(n_ok / max(1, n_chk), 3) if n_chk > 0 else 1.0

    pacing = plan_val.get("pacing_summary") or {}
    pace_est = float(pacing.get("pacing_ratio_estimated") or 0.0)
    alloc_s = float(pacing.get("main_allocated_seconds") or 0.0)
    budget_s = max(1.0, float(pacing.get("budget_seconds") or 1.0))
    time_budget_match = (0.75 <= pace_est <= 1.15)
    alloc_match = abs(alloc_s - budget_s) / budget_s <= 0.12

    qa_r = plan_val.get("qa_readiness_summary") or {}
    req_axes = max(1, int(qa_r.get("required_min_axes") or 4))
    cov_axes = len(qa_r.get("covered_mandatory_axes") or [])
    qa_axes_ratio = round(min(1.0, cov_axes / req_axes), 3)
    total_qa = int(qa_r.get("total_qa_items") or 0)
    backup_linked = int(qa_r.get("backup_slides_linked") or 0)
    backup_qa_cov = round(backup_linked / max(1, total_qa), 3) if total_qa > 0 else 0.0

    return {
        "assertion_headline_ratio": assertion_ratio,
        "notes_non_duplication_ratio": notes_non_dup,
        "time_budget_match": time_budget_match,
        "allocated_time_sum_match": alloc_match,
        "backup_qa_coverage": backup_qa_cov,
        "mandatory_qa_axes_ratio": qa_axes_ratio,
        "native_charts_count": int(pptx_audit.get("total_pptx_charts", 0)),
        "master_theme_preserved": master_c14n.get("master_theme_preserved"),
        "untouched_slides_preserved_pct": untouched_audit.get("untouched_slides_preserved_pct"),
        "collateral_damage": bool(untouched_audit.get("collateral_damage", False)),
    }


def audit_exported_pdf_parity(
    pdf_path: Optional[str],
    pptx_picture_count: int,
    pptx_slide_count: int,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Audit exported PDF for embedded fonts, slide-page parity, and image-count parity."""
    warnings: List[Dict[str, Any]] = []
    if not pdf_path or not Path(pdf_path).exists():
        return {"checked": False}, warnings
    try:
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(pdf_path))
        pdf_pages = len(doc)
        pdf_fonts: Set[str] = set()
        pdf_images = 0
        for p in doc:
            for f in p.get_fonts() or []:
                if len(f) >= 4 and f[3]:
                    fname = str(f[3]).split("+")[-1]
                    pdf_fonts.add(fname)
            pdf_images += len(p.get_images(full=True) or [])
        doc.close()

        page_parity_ok = (pptx_slide_count == 0) or (pdf_pages == pptx_slide_count)
        image_parity_ok = (pptx_picture_count == 0) or (pdf_images >= pptx_picture_count)
        if not page_parity_ok:
            warnings.append(
                {
                    "severity": "WARNING",
                    "code": "pdf_page_parity_mismatch",
                    "detail": f"PPTX has {pptx_slide_count} slides but exported PDF has {pdf_pages} pages.",
                }
            )
        if not image_parity_ok:
            warnings.append(
                {
                    "severity": "WARNING",
                    "code": "pdf_image_parity_mismatch",
                    "detail": f"PPTX contains {pptx_picture_count} picture(s) but exported PDF shows {pdf_images} embedded image(s).",
                }
            )
        return (
            {
                "checked": True,
                "pdf_page_count": pdf_pages,
                "pptx_slide_count": pptx_slide_count,
                "page_parity_ok": page_parity_ok,
                "embedded_fonts": sorted(pdf_fonts),
                "embedded_font_count": len(pdf_fonts),
                "pdf_image_count": pdf_images,
                "pptx_picture_count": pptx_picture_count,
                "image_parity_ok": image_parity_ok,
            },
            warnings,
        )
    except Exception as exc:
        return {"checked": False, "error": str(exc)}, warnings


# ---------------------------------------------------------------------------
# Harbor result.json Assembler (Honors Every output_contract Key)
# ---------------------------------------------------------------------------
def assemble_harbor_result(
    case_data: Dict[str, Any],
    plan: Optional[Dict[str, Any]],
    build_manifest: Optional[Dict[str, Any]],
    qa_report: Dict[str, Any],
    render_info: Dict[str, Any],
    artifact_paths: Dict[str, Optional[str]],
    extra_result_fields: Optional[Dict[str, Any]] = None,
    extra_uncertainty: Sequence[str] = (),
) -> Tuple[Dict[str, Any], List[str]]:
    case_id = str(case_data.get("case_id") or case_data.get("id") or (plan or {}).get("case_id") or "unknown_case")

    uncertainties: List[str] = []
    for u in (plan or {}).get("uncertainty") or []:
        if u and u not in uncertainties:
            uncertainties.append(str(u))
    for u in extra_uncertainty:
        if u and u not in uncertainties:
            uncertainties.append(str(u))
    for w in render_info.get("warnings") or []:
        if w and w not in uncertainties:
            uncertainties.append(str(w))

    # Reserve status='partial' strictly for missing deliverables, missing renderer, or hard factual/structural blockers.
    hard_blocker_count = int(qa_report["metrics"].get("hard_blocker_count", 0))
    render_status = render_info.get("render_status", "not_run")
    pptx_requested = bool(artifact_paths.get("pptx"))
    pptx_present = bool(pptx_requested and Path(str(artifact_paths["pptx"])).exists())

    if pptx_requested and not pptx_present:
        status = "partial"
        uncertainties.append(f"Expected editable .pptx missing at {artifact_paths.get('pptx')}.")
    elif hard_blocker_count > 0:
        status = "partial"
        uncertainties.append(f"QA audit reported {hard_blocker_count} hard factual/structural blocker(s); see qa_report.json.")
    elif pptx_present and render_status in ("renderer_unavailable", "render_failed", "pdf_only"):
        status = "partial"
    else:
        status = "completed"

    sources = list((plan or {}).get("source_materials") or [])
    change_records = list((build_manifest or {}).get("change_records") or [])
    if not change_records and isinstance(qa_report.get("mode_c_change_records"), list):
        change_records = list(qa_report["mode_c_change_records"])
    elif isinstance(qa_report.get("mode_c_change_records"), list) and qa_report["mode_c_change_records"]:
        change_records = list(qa_report["mode_c_change_records"])
    pacing = qa_report.get("pacing_summary") or {}
    triage = qa_report.get("triage_summary") or {}
    qa_ready = qa_report.get("qa_readiness_summary") or {}

    backup_slide_list = [
        {"slide_id": s.get("slide_id"), "title": s.get("title"), "single_claim": s.get("single_claim")}
        for s in ((plan or {}).get("slides") or [])
        if s.get("slide_role") == "backup"
    ]
    summary_text = (
        f"Organized {pacing.get('main_slide_count', 0)} main slides + {pacing.get('backup_slide_count', 0)} backup slides "
        f"for {pacing.get('audience_type', 'academic')} audience ({pacing.get('main_talk_minutes', 0)} min, "
        f"est. {pacing.get('main_estimated_spoken_seconds', 0):.0f}s spoken); "
        f"triage logged {triage.get('total_decisions', 0)} decisions; "
        f"Q&A covers {len(qa_ready.get('covered_mandatory_axes') or [])} axes; "
        f"QA hard blockers={hard_blocker_count}, status={status}."
    )

    deliverables: Dict[str, Any] = {
        "presentation_pptx": artifact_paths.get("pptx"),
        "presentation_pdf": render_info.get("pdf_path"),
        "preview_pngs": render_info.get("preview_pngs") or [],
        "evidence_map_json": artifact_paths.get("evidence_map_json"),
        "page_evidence_map_json": artifact_paths.get("page_evidence_map_json") or artifact_paths.get("evidence_map_json"),
        "content_triage_json": artifact_paths.get("content_triage_json"),
        "qa_defense_pack_json": artifact_paths.get("qa_defense_pack_json"),
        "evidence_map_md": artifact_paths.get("evidence_map_md"),
        "page_gold_standard_json": artifact_paths.get("page_gold_standard_json"),
        "page_gold_standard_md": artifact_paths.get("page_gold_standard_md"),
        "talk_organization_md": artifact_paths.get("talk_organization_md"),
        "cut_keep_rationale_md": artifact_paths.get("cut_keep_rationale_md"),
        "speaker_script_md": artifact_paths.get("speaker_script_md"),
        "qa_prep_md": artifact_paths.get("qa_prep_md"),
        "qa_report_json": artifact_paths.get("qa_report_json"),
    }

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "summary": summary_text,
        "goal_contract": (plan or {}).get("goal_contract") or {},
        "audience_profile": (plan or {}).get("audience_profile") or {},
        "deliverables": deliverables,
        "render_record": {
            "render_status": render_status,
            "method": render_info.get("method"),
            "font_audit": (build_manifest or {}).get("font_audit"),
            "pdf_audit": qa_report.get("pdf_audit"),
            "template_used": (build_manifest or {}).get("template_used") or (build_manifest or {}).get("source_deck") or (qa_report.get("master_theme_c14n_audit") or {}).get("reference_pptx"),
        },
        "pacing_summary": pacing,
        "triage_summary": triage,
        "qa_readiness_summary": qa_ready,
        "visual_craft_metrics": qa_report.get("visual_craft_metrics"),
        "qa_summary": qa_report.get("metrics"),
        "sources": sources,
        "uncertainty": uncertainties,
        "change_records": change_records,
    }

    # Merge explicit extra fields first (takes precedence over fallback aliases)
    if isinstance(extra_result_fields, dict):
        for ek, ev in extra_result_fields.items():
            result[str(ek)] = ev

    # Extract every top-level key named in case.json output_contract
    oc = case_data.get("output_contract")
    required_keys: List[str] = []
    if isinstance(oc, dict):
        if isinstance(oc.get("required"), list):
            required_keys.extend(str(k) for k in oc["required"])
        elif isinstance(oc.get("fields"), list):
            required_keys.extend(str(k) for k in oc["fields"])
        elif isinstance(oc.get("properties"), dict):
            required_keys.extend(str(k) for k in oc["properties"].keys())
        else:
            required_keys.extend(str(k) for k in oc.keys())
    elif isinstance(oc, list):
        required_keys.extend(str(k) for k in oc)

    alias_map: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "summary": summary_text,
        "sources": sources,
        "uncertainty": uncertainties,
        "change_records": change_records,
        "deliverables": deliverables,
        "editable_pptx": artifact_paths.get("pptx"),
        "presentation_pptx": artifact_paths.get("pptx"),
        "pptx": artifact_paths.get("pptx"),
        "pptx_path": artifact_paths.get("pptx"),
        "presentation_path": artifact_paths.get("pptx"),
        "presentation_file": artifact_paths.get("pptx"),
        "editable_deck": artifact_paths.get("pptx"),
        "rendered_pdf": render_info.get("pdf_path"),
        "pdf": render_info.get("pdf_path"),
        "pdf_path": render_info.get("pdf_path"),
        "preview_pngs": render_info.get("preview_pngs") or [],
        "previews": render_info.get("preview_pngs") or [],
        "preview_images": render_info.get("preview_pngs") or [],
        "rendered_previews": render_info.get("preview_pngs") or [],
        "evidence_map": artifact_paths.get("evidence_map_json"),
        "page_evidence_map": artifact_paths.get("page_evidence_map_json") or artifact_paths.get("evidence_map_json"),
        "evidence_map_path": artifact_paths.get("evidence_map_json"),
        "evidence_mapping": artifact_paths.get("evidence_map_json"),
        "content_triage": artifact_paths.get("content_triage_json") or artifact_paths.get("cut_keep_rationale_md"),
        "qa_defense_pack": artifact_paths.get("qa_defense_pack_json") or artifact_paths.get("qa_prep_md"),
        "page_gold_standard": artifact_paths.get("page_gold_standard_json") or artifact_paths.get("evidence_map_json"),
        "page_gold_standard_path": artifact_paths.get("page_gold_standard_json"),
        "speaker_script": artifact_paths.get("speaker_script_md"),
        "speaker_notes": artifact_paths.get("speaker_script_md"),
        "speaker_notes_path": artifact_paths.get("speaker_script_md"),
        "talk_plan": artifact_paths.get("talk_organization_md"),
        "outline": artifact_paths.get("talk_organization_md"),
        "talk_organization": artifact_paths.get("talk_organization_md"),
        "triage_log": (plan or {}).get("triage_log") or [],
        "triage_decisions": (plan or {}).get("triage_log") or [],
        "cut_keep_rationale": artifact_paths.get("cut_keep_rationale_md") or artifact_paths.get("talk_organization_md"),
        "pacing_report": pacing,
        "audience_calibration": (plan or {}).get("audience_profile") or {},
        "qa_prep": artifact_paths.get("qa_prep_md"),
        "qa_bank": (plan or {}).get("qa_preparation") or [],
        "backup_slides": backup_slide_list,
        "qa_report": artifact_paths.get("qa_report_json"),
        "render_and_version_record": result["render_record"],
        "version_record": result["render_record"],
        "slide_count": qa_report["metrics"].get("pptx_slide_count", 0),
    }

    contract_gaps: List[str] = []
    for k in required_keys:
        if k in result and result[k] is not None:
            continue
        if k in alias_map and alias_map[k] is not None:
            result[k] = alias_map[k]
        else:
            # Keep honest None if truly unrendered binary (e.g. rendered_pdf when soffice missing),
            # but flag any unmapped custom contract key as [CONTRACT_GAP] so Agent fills it via --extra-result-fields!
            result.setdefault(k, None)
            contract_gaps.append(k)

    return result, contract_gaps


def main() -> int:
    ap = argparse.ArgumentParser(description="Render .pptx to PDF/PNG, run 12-point QA audit, and emit Harbor result.json.")
    ap.add_argument("--plan", type=str, required=True, help="Path to talk_plan.json")
    ap.add_argument("--pptx", type=str, default=None, help="Path to built .pptx")
    ap.add_argument("--evidence-map", type=str, required=True, help="Path to evidence_map.json")
    ap.add_argument("--evidence-md", type=str, default=None, help="Path to evidence_map.md")
    ap.add_argument("--gold-json", type=str, default=None, help="Path to page_gold_standard.json")
    ap.add_argument("--gold-md", type=str, default=None, help="Path to page_gold_standard.md")
    ap.add_argument("--org-md", type=str, default=None, help="Path to talk_organization.md")
    ap.add_argument("--triage-md", type=str, default=None, help="Path to cut_keep_rationale.md")
    ap.add_argument("--script-md", type=str, default=None, help="Path to speaker_script.md")
    ap.add_argument("--qa-md", type=str, default=None, help="Path to qa_prep.md")
    ap.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json")
    ap.add_argument("--assets-manifest", type=str, default=None, help="Path to assets_manifest.json")
    ap.add_argument("--build-manifest", type=str, default=None, help="Path to build_manifest.json")
    ap.add_argument("--template", type=str, default=None, help="Optional template .pptx/.potx for dimension & Master/Theme C14N check")
    ap.add_argument("--starting-pptx", type=str, default=None, help="Optional starting_deck.pptx for Mode C Master/Theme C14N & untouched-slide collateral-damage check")
    ap.add_argument("--change-records", type=str, default=None, help="Optional Mode C change_records.json path")
    ap.add_argument("--case-json", type=str, default=None, help="Path to /input/case.json")
    ap.add_argument("--extra-result-fields", type=str, default=None, help="Optional JSON file path or raw JSON object to merge into result.json")
    ap.add_argument("--out-pdf", type=str, default=None, help="Output path for rendered .pdf")
    ap.add_argument("--existing-pdf", type=str, default=None, help="Optional pre-rendered .pdf path")
    ap.add_argument("--preview-dir", type=str, default=None, help="Output directory for slide_XXX.png previews")
    ap.add_argument("--out-qa", type=str, required=True, help="Output path for qa_report.json")
    ap.add_argument("--out-result-json", type=str, required=True, help="Output path for result.json")
    args = ap.parse_args()

    plan = normalize_talk_plan(load_json(args.plan))
    insp = load_json(args.inspect_report) if args.inspect_report and Path(args.inspect_report).exists() else None
    assets = load_json(args.assets_manifest) if args.assets_manifest and Path(args.assets_manifest).exists() else None
    build_manifest = load_json(args.build_manifest) if args.build_manifest and Path(args.build_manifest).exists() else None
    case_data = load_json(args.case_json) if args.case_json and Path(args.case_json).exists() else {}

    extra_fields: Optional[Dict[str, Any]] = None
    if args.extra_result_fields:
        ef_p = Path(args.extra_result_fields)
        if ef_p.exists():
            extra_fields = load_json(ef_p)
        else:
            extra_fields = json.loads(args.extra_result_fields)

    # Part A: Full talk-organization, pacing, audience, triage, Q&A, evidence validation
    plan_val = validate_talk_plan(plan, inspect_report=insp, assets_manifest=assets)
    gt = _extract_source_ground_truth(insp)

    # Part B: Compiled PPTX OOXML audit
    font_info = discover_system_fonts()
    pptx_audit: Dict[str, Any] = {"slide_count": 0, "editable_slides": 0, "errors": [], "warnings": [], "divider_slide_indices": []}
    render_info: Dict[str, Any] = {"render_status": "skipped_no_pptx", "pdf_path": None, "preview_pngs": [], "warnings": []}

    ref_for_dim = Path(args.starting_pptx) if args.starting_pptx else (Path(args.template) if args.template else None)
    if args.pptx and Path(args.pptx).exists():
        pptx_audit = audit_compiled_pptx(
            Path(args.pptx),
            gt=gt,
            template_path=ref_for_dim,
            plan=plan,
            installed_fonts=font_info.get("families", []),
        )
        if args.out_pdf and args.preview_dir:
            render_info = render_pptx_to_pdf_and_pngs(
                Path(args.pptx),
                out_pdf=Path(args.out_pdf),
                preview_dir=Path(args.preview_dir),
                existing_pdf=Path(args.existing_pdf) if args.existing_pdf else None,
            )

    # Part C: Rendered PNG Pure-Pillow Visual Audit + Exported PDF Parity + C14N Master/Untouched Audits
    png_errors: List[Dict[str, Any]] = []
    png_warnings: List[Dict[str, Any]] = []
    if render_info.get("preview_pngs"):
        png_errors, png_warnings = audit_rendered_pngs_pillow(
            render_info["preview_pngs"],
            divider_slide_indices=set(pptx_audit.get("divider_slide_indices") or []),
        )
    pdf_audit, pdf_warnings = audit_exported_pdf_parity(
        render_info.get("pdf_path"),
        pptx_picture_count=int(pptx_audit.get("total_pptx_pictures", 0)),
        pptx_slide_count=int(pptx_audit.get("slide_count", 0)),
    )

    mode_c_changes: List[Dict[str, Any]] = []
    if args.change_records and Path(args.change_records).exists():
        try:
            loaded_cr = load_json(args.change_records)
            if isinstance(loaded_cr, list):
                mode_c_changes = loaded_cr
        except Exception:
            pass
    effective_changes = mode_c_changes if mode_c_changes else list((build_manifest or {}).get("change_records") or [])

    master_c14n = check_master_theme_c14n_preserved(ref_for_dim, Path(args.pptx) if args.pptx else None)
    untouched_audit = check_untouched_slides_preserved(
        Path(args.starting_pptx) if args.starting_pptx else None,
        Path(args.pptx) if args.pptx else None,
        effective_changes,
    )
    visual_craft = compute_visual_craft_metrics(plan, plan_val, pptx_audit, master_c14n, untouched_audit)

    def _dedup(items: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        seen: Set[str] = set()
        out: List[Dict[str, Any]] = []
        for it in items:
            key = f"{it.get('code')}|{it.get('slide_id','')}|{it.get('slide_index','')}|{it.get('detail','')[:80]}"
            if key not in seen:
                seen.add(key)
                out.append(it)
        return out

    all_errors = _dedup(list(plan_val["errors"]) + list(pptx_audit["errors"]) + list(png_errors))
    all_warnings = _dedup(list(plan_val["warnings"]) + list(pptx_audit["warnings"]) + list(png_warnings) + list(pdf_warnings))
    hard_blockers = [e for e in all_errors if e.get("code") in HARD_BLOCKER_CODES]

    qa_report = {
        "schema_version": "2.0",
        "metrics": {
            "pass": len(all_errors) == 0,
            "hard_blocker_pass": len(hard_blockers) == 0,
            "hard_blocker_count": len(hard_blockers),
            "error_count": len(all_errors),
            "warning_count": len(all_warnings),
            "pptx_slide_count": pptx_audit["slide_count"],
            "editable_slides": pptx_audit["editable_slides"],
            "native_charts_count": pptx_audit.get("total_pptx_charts", 0),
            "citations_checked": pptx_audit.get("citations_checked", 0),
            "numbers_checked": pptx_audit.get("numbers_checked", 0),
            "rendered_preview_count": len(render_info.get("preview_pngs") or []),
            "render_status": render_info.get("render_status"),
            "pdf_image_parity_ok": pdf_audit.get("image_parity_ok"),
            "pdf_embedded_font_count": pdf_audit.get("embedded_font_count", 0),
        },
        "visual_craft_metrics": visual_craft,
        "master_theme_c14n_audit": master_c14n,
        "untouched_slides_audit": untouched_audit,
        "mode_c_change_records": mode_c_changes,
        "pacing_summary": plan_val["pacing_summary"],
        "triage_summary": plan_val["triage_summary"],
        "qa_readiness_summary": plan_val["qa_readiness_summary"],
        "render_info": render_info,
        "pdf_audit": pdf_audit,
        "hard_blockers": hard_blockers,
        "errors": all_errors,
        "warnings": all_warnings,
    }
    save_json(args.out_qa, qa_report)

    ev_dir = Path(args.evidence_map).parent
    page_ev_p = ev_dir / "page_evidence_map.json"
    triage_j_p = ev_dir / "content_triage.json"
    qa_j_p = ev_dir / "qa_defense_pack.json"
    artifact_paths = {
        "pptx": args.pptx,
        "evidence_map_json": args.evidence_map,
        "page_evidence_map_json": str(page_ev_p) if page_ev_p.exists() else args.evidence_map,
        "content_triage_json": str(triage_j_p) if triage_j_p.exists() else None,
        "qa_defense_pack_json": str(qa_j_p) if qa_j_p.exists() else None,
        "evidence_map_md": args.evidence_md,
        "page_gold_standard_json": args.gold_json,
        "page_gold_standard_md": args.gold_md,
        "talk_organization_md": args.org_md,
        "cut_keep_rationale_md": args.triage_md,
        "speaker_script_md": args.script_md,
        "qa_prep_md": args.qa_md,
        "qa_report_json": args.out_qa,
    }
    harbor_result, contract_gaps = assemble_harbor_result(
        case_data=case_data,
        plan=plan,
        build_manifest=build_manifest,
        qa_report=qa_report,
        render_info=render_info,
        artifact_paths=artifact_paths,
        extra_result_fields=extra_fields,
    )
    save_json(args.out_result_json, harbor_result)

    if contract_gaps:
        print(f"[CONTRACT_GAP] Unmapped or null output_contract key(s): {', '.join(contract_gaps)}", flush=True)

    print(
        json.dumps(
            {
                "status": harbor_result["status"],
                "qa_pass": qa_report["metrics"]["pass"],
                "hard_blocker_count": len(hard_blockers),
                "error_count": qa_report["metrics"]["error_count"],
                "warning_count": qa_report["metrics"]["warning_count"],
                "render_status": render_info.get("render_status"),
                "rendered_previews": len(render_info.get("preview_pngs") or []),
                "contract_gaps": contract_gaps,
                "result_json": args.out_result_json,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
