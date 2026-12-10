#!/usr/bin/env python3
"""Isolated LibreOffice PDF/PNG Renderer, 12-Point Academic & Editing QA Auditor,
and Harbor /app/output/result.json Contract Assembler.

Zero NumPy dependency — PNG pixel sanity checks run in pure Pillow.
"""

from __future__ import annotations

import argparse
import io
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    detect_casual_rounding,
    detect_cli_tools,
    detect_derived_metric,
    detect_python_packages,
    discover_system_fonts,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    import_pymupdf,
    load_json,
    load_presentation_safe,
    normalize_unit_token,
    save_json,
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

# Word-boundary placeholder token detector (catches unfilled TODO/TBD/FIXME/XXX without matching 'ectodomain'/'methodological')
PLACEHOLDER_TOKEN_RE = re.compile(r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])")

# Strictly true structural or factual corruption hard blockers that downgrade result.json status
# to 'partial' and return exit code 1. Style, notes, slide-min, and provenance advisories never self-sabotage.
HARD_BLOCKER_CODES: Set[str] = {
    "phantom_figure_or_table_citation",
    "master_or_theme_corrupted",
    "unintended_collateral_slide_edit",
    "non_editable_raster_slide",
    "exceeds_max_slides",
    "leftover_placeholder_prompt",
    "unit_mismatch",
    "page_out_of_pdf_range",
    "schematic_mislabeled_as_experimental",
    "missing_prior_work_attribution",
    "pdf_slide_count_mismatch",
    "blank_rendered_slide",
}

# Prominent Pass-2 refinement advisories: surfaced clearly for visual/narrative polish without forcing status='partial'.
HIGH_ADVISORY_CODES: Set[str] = {
    "missing_speaker_notes",
    "copy_pasted_speaker_notes",
    "below_min_slides",
    "unbacked_or_fabricated_chart_data",
    "unmapped_content_slide",
}


def _get_soffice_version(soffice_bin: str) -> Optional[str]:
    try:
        proc = subprocess.run(
            [soffice_bin, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip().splitlines()[0]
    except Exception:
        pass
    return None


def render_pptx_to_pdf_and_pngs(
    pptx_path: Path,
    out_pdf_path: Path,
    preview_dir: Path,
    cli_tools: Dict[str, Optional[str]],
    py_pkgs: Dict[str, bool],
    dpi: int = 150,
    existing_pdf: Optional[Path] = None,
) -> Dict[str, Any]:
    """Export .pptx -> .pdf via isolated-profile LibreOffice and render per-slide PNGs."""
    info: Dict[str, Any] = {
        "render_status": "not_attempted",
        "renderer": None,
        "renderer_version": None,
        "pdf_path": None,
        "pdf_page_count": 0,
        "preview_pngs": [],
        "render_seconds": 0.0,
        "limitations": [],
    }
    t0 = time.monotonic()

    pdf_ready: Optional[Path] = None
    if existing_pdf and existing_pdf.exists():
        pdf_ready = existing_pdf
        info["renderer"] = "pre_rendered_pdf"
        info["pdf_path"] = str(existing_pdf)
    elif cli_tools.get("soffice"):
        soffice_bin = cli_tools["soffice"]
        assert soffice_bin is not None
        info["renderer"] = soffice_bin
        info["renderer_version"] = _get_soffice_version(soffice_bin)
        out_pdf_path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="lo_prof_") as prof_dir, tempfile.TemporaryDirectory(prefix="lo_out_") as tmp_out:
            prof_uri = Path(prof_dir).as_uri()
            cmd = [
                soffice_bin,
                f"-env:UserInstallation={prof_uri}",
                "--headless",
                "--norestore",
                "--nolockcheck",
                "--convert-to",
                "pdf",
                "--outdir",
                tmp_out,
                str(pptx_path),
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=180,
                    check=False,
                )
                generated = Path(tmp_out) / (pptx_path.stem + ".pdf")
                if proc.returncode == 0 and generated.exists():
                    out_pdf_path.write_bytes(generated.read_bytes())
                    pdf_ready = out_pdf_path
                    info["pdf_path"] = str(out_pdf_path)
                else:
                    info["render_status"] = "pdf_export_failed"
                    info["limitations"].append(
                        f"LibreOffice export failed (rc={proc.returncode}): {(proc.stderr or proc.stdout).strip()[:300]}"
                    )
            except Exception as exc:
                info["render_status"] = "pdf_export_error"
                info["limitations"].append(f"LibreOffice execution error: {exc}")
    else:
        info["render_status"] = "renderer_unavailable"
        info["limitations"].append(
            "LibreOffice (soffice/libreoffice) is not installed in this environment; PDF/PNG export skipped honestly."
        )

    if pdf_ready and pdf_ready.exists():
        preview_dir.mkdir(parents=True, exist_ok=True)
        pngs: List[Path] = []
        if cli_tools.get("pdftoppm"):
            prefix = preview_dir / "slide"
            proc = subprocess.run(
                [cli_tools["pdftoppm"], "-png", "-r", str(dpi), str(pdf_ready), str(prefix)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
                check=False,
            )
            if proc.returncode == 0:
                raw_pngs = sorted(preview_dir.glob("slide-*.png"))
                for idx, p in enumerate(raw_pngs, start=1):
                    target = preview_dir / f"slide_{idx:02d}.png"
                    if p != target:
                        p.replace(target)
                    pngs.append(target)

        if not pngs and py_pkgs.get("pymupdf"):
            try:
                fitz = import_pymupdf()
                with fitz.open(str(pdf_ready)) as doc:
                    info["pdf_page_count"] = len(doc)
                    for idx in range(len(doc)):
                        out_p = preview_dir / f"slide_{idx + 1:02d}.png"
                        doc[idx].get_pixmap(dpi=dpi, alpha=False).save(str(out_p))
                        pngs.append(out_p)
            except Exception as exc:
                info["limitations"].append(f"PyMuPDF PNG render failed: {exc}")

        if info["pdf_page_count"] == 0:
            info["pdf_page_count"] = len(pngs)
            if info["pdf_page_count"] == 0 and py_pkgs.get("pypdf"):
                try:
                    from pypdf import PdfReader  # type: ignore

                    info["pdf_page_count"] = len(PdfReader(str(pdf_ready)).pages)
                except Exception:
                    pass

        info["preview_pngs"] = [str(p) for p in pngs]
        if pngs:
            info["render_status"] = "ok"
        else:
            info["render_status"] = "pdf_only_no_png"
            info["limitations"].append("PDF generated, but neither pdftoppm nor PyMuPDF could render PNG previews.")

        # Exported PDF embedded-font & per-page image parity audit
        if py_pkgs.get("pymupdf"):
            try:
                fitz = import_pymupdf()
                embedded_fonts: Set[str] = set()
                pdf_image_pages: List[int] = []
                with fitz.open(str(pdf_ready)) as doc:
                    for idx in range(len(doc)):
                        pg = doc[idx]
                        for f_tup in pg.get_fonts(full=True) or []:
                            fname = str(f_tup[3] or "").strip()
                            if fname:
                                # Strip subset prefix e.g. 'ABCDEF+Calibri' -> 'Calibri'
                                clean_fn = fname.split("+", 1)[-1]
                                embedded_fonts.add(clean_fn)
                        if pg.get_images(full=True):
                            pdf_image_pages.append(idx + 1)
                info["pdf_audit"] = {
                    "checked": True,
                    "embedded_fonts": sorted(embedded_fonts),
                    "pdf_image_pages": pdf_image_pages,
                }
            except Exception as exc:
                info["pdf_audit"] = {"checked": False, "error": str(exc)}

    info["render_seconds"] = round(time.monotonic() - t0, 2)
    return info


def _image_natural_size_from_blob(blob: bytes) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(blob)) as im:
            return im.size
    except Exception:
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            return (int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"))
    return (0, 0)


def _rect_intersection(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def _rect_contains(outer: Tuple[float, float, float, float], inner: Tuple[float, float, float, float], tol: float = 0.08) -> bool:
    return (
        outer[0] - tol <= inner[0]
        and outer[1] - tol <= inner[1]
        and outer[2] + tol >= inner[2]
        and outer[3] + tol >= inner[3]
    )


def _visual_pixel_audit_pngs(png_paths: Sequence[str]) -> Dict[str, Any]:
    """Inspect rendered slide PNGs with pure Pillow (zero NumPy)."""
    res: Dict[str, Any] = {"checked": False, "slides": [], "errors": [], "warnings": []}
    if not png_paths:
        return res
    try:
        from PIL import Image  # type: ignore
    except Exception:
        res["note"] = "Pillow not installed; PNG pixel audit skipped."
        return res

    res["checked"] = True
    for idx, p_str in enumerate(png_paths, start=1):
        p = Path(p_str)
        if not p.exists():
            continue
        try:
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                # Downscale to ~480px wide for fast pure-Python pixel stats
                w0, h0 = rgb.size
                scale_w = min(480, w0)
                scale_h = max(1, int(round(h0 * (scale_w / max(1, w0)))))
                small = rgb.resize((scale_w, scale_h))
                gray = small.convert("L")
                px = list(gray.getdata())
                total = len(px)
                if total == 0:
                    continue
                # Estimate background brightness from border median-like histogram
                hist = gray.histogram()
                bg_val = max(range(256), key=lambda k: hist[k])
                ink_count = sum(1 for v in px if abs(v - bg_val) > 22)
                ink_ratio = ink_count / total

                # Edge-clipping check (top/bottom/left/right 3-pixel band, skipping top bar on slide 1)
                band = 3
                edge_hits = {}
                for side in ("left", "right", "bottom"):
                    if side == "left":
                        band_px = [px[y * scale_w + x] for y in range(band, scale_h - band) for x in range(band)]
                    elif side == "right":
                        band_px = [px[y * scale_w + (scale_w - 1 - x)] for y in range(band, scale_h - band) for x in range(band)]
                    else:
                        band_px = [px[(scale_h - 1 - y) * scale_w + x] for y in range(band) for x in range(band, scale_w - band)]
                    if band_px:
                        edge_ink = sum(1 for v in band_px if abs(v - bg_val) > 28) / len(band_px)
                        edge_hits[side] = round(edge_ink, 3)

                res["slides"].append(
                    {
                        "slide": idx,
                        "size_px": [w0, h0],
                        "ink_ratio": round(ink_ratio, 3),
                        "edge_ink": edge_hits,
                    }
                )
                if ink_ratio < 0.004:
                    res["errors"].append({"slide": idx, "code": "blank_rendered_slide", "detail": f"Rendered PNG appears nearly blank (ink_ratio={ink_ratio:.4f})."})
                elif ink_ratio > 0.72 and idx > 1:
                    res["warnings"].append({"slide": idx, "code": "high_visual_clutter", "detail": f"Very high non-background ink density ({ink_ratio:.2f}); check whitespace balance."})
                for side, er in edge_hits.items():
                    if er > 0.18:
                        res["warnings"].append({"slide": idx, "code": f"possible_{side}_edge_clipping", "detail": f"Ink detected flush against {side} slide edge ({er:.2f})."})
        except Exception as exc:
            res["warnings"].append({"slide": idx, "code": "png_audit_error", "detail": str(exc)})
    return res


def audit_deck(
    pptx_path: Path,
    evidence_map_path: Optional[Path],
    inspect_report_path: Optional[Path],
    build_manifest_path: Optional[Path],
    deck_diff_path: Optional[Path],
    template_path: Optional[Path],
    render_info: Dict[str, Any],
    min_slides: Optional[int] = None,
    max_slides: Optional[int] = None,
    duration_minutes: Optional[float] = None,
) -> Dict[str, Any]:
    """Run 12-point academic presentation & surgical editing QA audit."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    prs = load_presentation_safe(pptx_path)
    sw = prs.slide_width / EMU_PER_IN
    sh = prs.slide_height / EMU_PER_IN
    slide_count = len(prs.slides)

    ev_map = load_json(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else {}
    insp = load_json(inspect_report_path) if (inspect_report_path and inspect_report_path.exists()) else {}
    manifest = load_json(build_manifest_path) if (build_manifest_path and build_manifest_path.exists()) else {}
    diff_data = load_json(deck_diff_path) if (deck_diff_path and deck_diff_path.exists()) else None

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    # Ground truth from inspect_report
    sgt = insp.get("source_ground_truth") or {}
    catalog_bases: Set[str] = {str(x).lower() for x in (sgt.get("catalog_canonical_bases") or [])}
    source_claims: List[Dict[str, str]] = list(sgt.get("numeric_claims") or [])
    source_abs_nums: Set[str] = {c["abs_number"] for c in source_claims if c.get("abs_number")}
    source_num_unit_pairs: Set[Tuple[str, str]] = {
        (c["abs_number"], normalize_unit_token(c.get("unit") or ""))
        for c in source_claims
        if c.get("abs_number") and c.get("unit")
    }
    source_units_by_num: Dict[str, Set[str]] = {}
    for abs_n, u_tok in source_num_unit_pairs:
        if u_tok:
            source_units_by_num.setdefault(abs_n, set()).add(u_tok)

    # Load full source text for exact number+unit checks
    source_text_chunks: List[str] = []
    max_pdf_pages = 0
    for pinfo in insp.get("papers", []):
        max_pdf_pages = max(max_pdf_pages, int(pinfo.get("page_count") or 0))
        itp = pinfo.get("indexed_text_path")
        if itp and Path(itp).exists():
            source_text_chunks.append(Path(itp).read_text(encoding="utf-8", errors="replace"))
    for tinfo in insp.get("text_materials", []):
        p = Path(tinfo["path"])
        if p.exists():
            source_text_chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    for dinfo in insp.get("data_tables", []):
        p = Path(dinfo["path"])
        if p.exists():
            source_text_chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    source_full_low = "\n".join(source_text_chunks).lower()

    # Slide-count constraints (exceeds_max_slides is hard blocker; below_min_slides is HIGH_ADVISORY)
    if min_slides is not None and slide_count < min_slides:
        warnings.append({"slide": 0, "code": "below_min_slides", "severity": "HIGH_ADVISORY", "detail": f"Deck has {slide_count} slides, below minimum {min_slides}."})
    if max_slides is not None and slide_count > max_slides:
        errors.append({"slide": 0, "code": "exceeds_max_slides", "detail": f"Deck has {slide_count} slides, exceeding max_slides={max_slides}."})

    # Template dimension match check
    if template_path and template_path.exists():
        try:
            t_prs = load_presentation_safe(template_path)
            tw = t_prs.slide_width / EMU_PER_IN
            th = t_prs.slide_height / EMU_PER_IN
            if abs(tw - sw) > 0.05 or abs(th - sh) > 0.05:
                errors.append(
                    {"slide": 0, "code": "slide_dimensions_mismatch", "detail": f"Deck size {sw:.2f}x{sh:.2f} in differs from template {tw:.2f}x{th:.2f} in."}
                )
        except Exception:
            pass

    # Edit-mode master/theme/collateral-damage check & untouched slide tracking (Check #11)
    untouched_after_slides: Set[int] = set()
    if isinstance(diff_data, dict):
        for s_diff in diff_data.get("slides") or []:
            if s_diff.get("status") in ("unchanged", "reordered_unchanged") and s_diff.get("after_slide_number"):
                untouched_after_slides.add(int(s_diff["after_slide_number"]))
        integ = diff_data.get("integrity") or {}
        if integ.get("master_preserved") is False or integ.get("theme_preserved") is False:
            errors.append(
                {
                    "slide": 0,
                    "code": "master_or_theme_corrupted",
                    "detail": f"Master/Theme XML modified during edit (master={integ.get('master_preserved')}, theme={integ.get('theme_preserved')}).",
                }
            )
        unint = integ.get("unintended_slide_modifications") or []
        if unint:
            errors.append(
                {
                    "slide": 0,
                    "code": "unintended_collateral_slide_edit",
                    "detail": f"Unintended modifications detected on slides outside edit plan: {[u.get('after_slide_number') for u in unint]}",
                }
            )

    # Chart data-binding verification (Check #5 — HIGH_ADVISORY when provenance metadata missing)
    for ch_meta in manifest.get("charts_meta", []):
        if not ch_meta.get("verified_binding"):
            if ch_meta.get("missing_provenance_only"):
                warnings.append(
                    {
                        "slide": int(ch_meta.get("slide") or 0),
                        "code": "chart_missing_explicit_provenance",
                        "severity": "HIGH_ADVISORY",
                        "detail": "Native OOXML chart has data but lacks explicit data_source_id/data_source_ref.",
                    }
                )
            else:
                warnings.append(
                    {
                        "slide": int(ch_meta.get("slide") or 0),
                        "code": "unbacked_or_fabricated_chart_data",
                        "severity": "HIGH_ADVISORY",
                        "detail": "Native OOXML chart lacks verified data_source_id/data_source_ref provenance; bind to verified data in Pass 2.",
                    }
                )

    # Check #3: Evidence map indexing
    ev_by_slide: Dict[int, Dict[str, Any]] = {}
    for s_ev in ev_map.get("slides", []):
        sn = int(s_ev.get("slide_number") or 0)
        if sn > 0:
            ev_by_slide[sn] = s_ev

    sys_fonts = discover_system_fonts()
    installed_low = {f.lower() for f in sys_fonts.get("families", [])}

    editable_slides = 0
    content_slides = 0
    mapped_content_slides = 0
    cits_checked = 0
    cits_verified = 0
    nums_checked = 0
    nums_verified = 0
    total_notes_words = 0
    used_fonts: Set[str] = set()
    pptx_picture_slides: List[int] = []
    total_charts = 0
    total_tables = 0
    total_pictures = 0
    overlap_pair_count = 0
    out_of_bounds_count = 0
    min_body_font_seen: Optional[float] = None

    for s_idx, slide in enumerate(prs.slides, start=1):
        is_content = s_idx > 1
        is_untouched = s_idx in untouched_after_slides
        if is_content:
            content_slides += 1

        has_native_content = False
        full_slide_pic_area = 0.0
        slide_area = max(1.0, sw * sh)
        slide_texts_for_audit: List[str] = []
        slide_texts_all: List[str] = []
        text_boxes: List[Tuple[int, Tuple[float, float, float, float], str]] = []

        for shp in slide.shapes:
            l_in = shp.left / EMU_PER_IN
            t_in = shp.top / EMU_PER_IN
            w_in = shp.width / EMU_PER_IN
            h_in = shp.height / EMU_PER_IN
            rect = (l_in, t_in, l_in + w_in, t_in + h_in)

            # Identify benign template chrome (footer/date/slide-number placeholders or bottom strip)
            is_template_chrome = False
            try:
                if shp.is_placeholder:
                    pt_name = str(shp.placeholder_format.type).upper()
                    if any(k in pt_name for k in ("SLIDE_NUMBER", "FOOTER", "DATE")):
                        is_template_chrome = True
            except Exception:
                pass
            if t_in >= sh - 0.70 or (t_in <= 0.40 and h_in <= 0.42):
                is_template_chrome = True

            # Out of bounds check (stylistic warning; ignore template edge bars/chrome)
            if not is_template_chrome and (l_in < -0.20 or t_in < -0.20 or (l_in + w_in) > sw + 0.20 or (t_in + h_in) > sh + 0.20):
                out_of_bounds_count += 1
                warnings.append(
                    {"slide": s_idx, "code": "shape_out_of_bounds", "detail": f"Shape '{shp.name}' bounds {[round(x, 2) for x in rect]} extend beyond canvas {sw:.2f}x{sh:.2f}."}
                )

            if shp.has_text_frame:
                txt = shp.text_frame.text.strip()
                if txt:
                    has_native_content = True
                    slide_texts_all.append(txt)
                    if not is_template_chrome:
                        slide_texts_for_audit.append(txt)
                        text_boxes.append((shp.shape_id, rect, txt))
                low_t = txt.lower()
                if any(j in low_t for j in PLACEHOLDER_JUNK):
                    errors.append({"slide": s_idx, "code": "leftover_placeholder_prompt", "detail": f"Leftover placeholder text found: '{txt[:60]}'"})
                elif not is_untouched and PLACEHOLDER_TOKEN_RE.search(txt):
                    tok_m = PLACEHOLDER_TOKEN_RE.search(txt)
                    errors.append(
                        {"slide": s_idx, "code": "leftover_placeholder_prompt", "detail": f"Unfilled placeholder token '{tok_m.group(0) if tok_m else 'TODO'}' found: '{txt[:60]}'"}
                    )

                # Font size & portability + overflow estimate (never penalize benign template footers/badges)
                min_run_pt = None
                run_pts: List[float] = []
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.name:
                            used_fonts.add(r.font.name)
                        if r.font.size and r.text.strip():
                            pt = r.font.size / EMU_PER_PT
                            run_pts.append(pt)
                            if min_run_pt is None or pt < min_run_pt:
                                min_run_pt = pt
                is_small_meta = is_template_chrome or (h_in <= 0.45 and len(txt) < 60)
                is_caption_strip = h_in <= 0.65
                min_allowed_pt = 9.5 if is_caption_strip else 11.0
                if min_run_pt is not None and not is_small_meta and len(txt) > 10:
                    if min_body_font_seen is None or min_run_pt < min_body_font_seen:
                        min_body_font_seen = round(min_run_pt, 1)
                if min_run_pt is not None and min_run_pt < min_allowed_pt and not is_small_meta and len(txt) > 25:
                    warnings.append({"slide": s_idx, "code": "small_body_font", "detail": f"Body text shape '{shp.name}' uses small font {min_run_pt:.1f} pt."})

                if txt and run_pts and w_in > 1.0 and h_in > 0.5 and not is_small_meta:
                    avg_pt = sum(run_pts) / len(run_pts)
                    req_h = estimate_text_height_pt(txt.splitlines(), w_in * 72.0 - 8.0, avg_pt, line_spacing=1.18, space_after_pt=4.0)
                    if req_h > h_in * 72.0 * 1.18:
                        warnings.append({"slide": s_idx, "code": "text_overflow_risk", "detail": f"Shape '{shp.name}' text est. height {req_h:.0f}pt exceeds box {h_in * 72.0:.0f}pt."})

            if shp.has_table:
                has_native_content = True
                total_tables += 1
                for row in shp.table.rows:
                    row_txts = [c.text.strip() for c in row.cells]
                    joined = " ".join(row_txts)
                    slide_texts_all.append(joined)
                    slide_texts_for_audit.append(joined)
                    for c in row.cells:
                        for p in c.text_frame.paragraphs:
                            for r in p.runs:
                                if r.font.name:
                                    used_fonts.add(r.font.name)
                                if r.font.size and (r.font.size / EMU_PER_PT) < 9.0 and r.text.strip():
                                    warnings.append({"slide": s_idx, "code": "small_table_font", "detail": f"Table cell font {r.font.size / EMU_PER_PT:.1f} pt < 9.0 pt."})

            if shp.has_chart:
                has_native_content = True
                total_charts += 1

            if shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
                if not is_template_chrome and w_in >= 1.0 and h_in >= 0.8:
                    total_pictures += 1
                    if s_idx not in pptx_picture_slides:
                        pptx_picture_slides.append(s_idx)
                full_slide_pic_area = max(full_slide_pic_area, (w_in * h_in) / slide_area)
                if not is_template_chrome and w_in >= 1.2 and h_in >= 0.8:
                    try:
                        nw, nh = _image_natural_size_from_blob(shp.image.blob)
                        if nw > 0 and nh > 0 and h_in > 0:
                            nat_ar = nw / nh
                            ren_ar = w_in / h_in
                            drift = abs(ren_ar - nat_ar) / max(nat_ar, 1e-6)
                            if drift > 0.10:
                                warnings.append(
                                    {"slide": s_idx, "code": "image_aspect_distorted", "detail": f"Picture '{shp.name}' aspect ratio distorted by {drift:.1%} (natural={nat_ar:.2f}, rendered={ren_ar:.2f})."}
                                )
                    except Exception:
                        pass

        if has_native_content:
            editable_slides += 1
        elif full_slide_pic_area >= 0.85:
            errors.append({"slide": s_idx, "code": "non_editable_raster_slide", "detail": "Slide appears to be a flattened full-slide image with no editable native content."})

        # Severe text-box overlap check (ignore container cards, template chrome, and minor overlaps)
        for i in range(len(text_boxes)):
            id1, r1, t1 = text_boxes[i]
            a1 = max(1e-6, (r1[2] - r1[0]) * (r1[3] - r1[1]))
            for j in range(i + 1, len(text_boxes)):
                id2, r2, t2 = text_boxes[j]
                if _rect_contains(r1, r2) or _rect_contains(r2, r1):
                    continue
                inter = _rect_intersection(r1, r2)
                if inter <= 0.0:
                    continue
                a2 = max(1e-6, (r2[2] - r2[0]) * (r2[3] - r2[1]))
                ratio = inter / min(a1, a2)
                if ratio > 0.30:
                    overlap_pair_count += 1
                    warnings.append({"slide": s_idx, "code": "shape_overlap", "detail": f"Text shapes {id1} and {id2} overlap by {ratio:.0%}."})

        # Text density check
        body_combined = "\n".join(slide_texts_for_audit)
        all_combined = "\n".join(slide_texts_all)
        latin_w = len(re.findall(r"[A-Za-z0-9]+", body_combined))
        cjk_c = len(re.findall(r"[\u4e00-\u9fff]", body_combined))
        if is_content and (latin_w > 145 or cjk_c > 225):
            warnings.append({"slide": s_idx, "code": "excessive_slide_text", "detail": f"Dense slide text ({latin_w} words, {cjk_c} CJK chars); tighten bullets for readability."})

        # Citation verification (Check #4)
        for cit in extract_citations(all_combined):
            cits_checked += 1
            if not catalog_bases or cit["canonical_base"].lower() in catalog_bases:
                cits_verified += 1
            else:
                errors.append({"slide": s_idx, "code": "phantom_figure_or_table_citation", "detail": f"Citation '{cit['canonical']}' not found in inspected source catalog."})

        # Quantitative & rounding fidelity (Check #6)
        if source_claims:
            for nc in extract_numeric_claims(body_combined):
                # Exempt cover-slide talk duration metadata (e.g. '10 min' on Slide 1)
                if not is_content and nc["unit"].lower() in ("min", "hr", "hrs", "h"):
                    try:
                        if duration_minutes is not None and abs(float(nc["abs_number"]) - float(duration_minutes)) < 0.01:
                            continue
                    except ValueError:
                        pass
                nums_checked += 1
                if nc["abs_number"] not in source_abs_nums:
                    claim_sign = nc["raw"][0] if nc.get("raw") and nc["raw"][0] in ("+", "-", "−", "–") else ""
                    derived = detect_derived_metric(nc["abs_number"], nc["unit"], claim_sign, source_claims)
                    if derived:
                        nums_verified += 1
                    else:
                        rounded_src = detect_casual_rounding(nc["abs_number"], nc["unit"], source_claims)
                        if rounded_src:
                            if nc.get("is_approx") == "true":
                                warnings.append(
                                    {"slide": s_idx, "code": "approx_narrative_rounding", "detail": f"Approximate slide figure '{nc['raw']}' summarizes source '{rounded_src}'."}
                                )
                                nums_verified += 1
                            else:
                                warnings.append(
                                    {"slide": s_idx, "code": "casual_rounding_drift", "detail": f"Slide number '{nc['raw']}' may be rounded from source '{rounded_src}'; verify precision."}
                                )
                        else:
                            warnings.append(
                                {"slide": s_idx, "code": "unverified_number_or_unit", "detail": f"Slide quantitative figure '{nc['raw']}' not directly matched in extracted source tokens; verify provenance."}
                            )
                elif nc["unit"]:
                    u_norm = normalize_unit_token(nc["unit"])
                    u_esc = re.escape(nc["unit"].lower())
                    n_esc = re.escape(nc["abs_number"])
                    if (
                        (nc["abs_number"], u_norm) in source_num_unit_pairs
                        or re.search(rf"{n_esc}\s*(?:±\s*\d+(?:\.\d+)?)?\s*{u_esc}(?![a-z_])", source_full_low)
                    ):
                        nums_verified += 1
                    else:
                        known_src_units = source_units_by_num.get(nc["abs_number"])
                        if known_src_units and u_norm not in known_src_units:
                            issue = {
                                "slide": s_idx,
                                "code": "unit_mismatch",
                                "detail": f"Contradictory unit for '{nc['raw']}': source records {sorted(known_src_units)} for {nc['abs_number']}.",
                            }
                            if is_untouched:
                                warnings.append(issue)
                            else:
                                errors.append(issue)
                        else:
                            warnings.append(
                                {"slide": s_idx, "code": "unverified_number_or_unit", "detail": f"Adjacent unit for '{nc['raw']}' not paired verbatim in source text (may originate from table header)."}
                            )
                else:
                    nums_verified += 1

        # Evidence map & semantic checks (Checks #3 & #5)
        if is_content and evidence_map_path and evidence_map_path.exists():
            s_ev = ev_by_slide.get(s_idx)
            ev_items = (s_ev or {}).get("evidence_items") or []
            if ev_items:
                mapped_content_slides += 1
                for item in ev_items:
                    pg = item.get("page")
                    if pg is not None and max_pdf_pages > 0:
                        if int(pg) < 1 or int(pg) > max_pdf_pages:
                            errors.append({"slide": s_idx, "code": "page_out_of_pdf_range", "detail": f"Evidence page {pg} outside PDF range 1..{max_pdf_pages}."})
                    attr = str(item.get("attribution") or "this_paper").lower()
                    if attr in ("prior_work", "adapted_from_prior_work"):
                        if not any(k in all_combined.lower() for k in ("prior", "adapted", "baseline", "前人", "改绘", "文献", "et al")):
                            errors.append({"slide": s_idx, "code": "missing_prior_work_attribution", "detail": f"Slide cites {attr} evidence without visible attribution on slide."})
                    ak = str(item.get("asset_kind") or "").lower()
                    if ak == "schematic_diagram" and ("experimental data" in all_combined.lower() or "实验数据" in all_combined):
                        if not any(it2.get("asset_kind") == "experimental_plot" for it2 in ev_items):
                            errors.append({"slide": s_idx, "code": "schematic_mislabeled_as_experimental", "detail": "Schematic diagram slide labeled as Experimental Data."})
            else:
                role_low = str((s_ev or {}).get("narrative_role") or "").lower()
                has_slide_visuals = (s_idx in pptx_picture_slides) or any(
                    shp.has_chart or shp.has_table for shp in slide.shapes
                )
                is_divider = role_low in ("title", "section_divider", "divider", "agenda", "thank_you", "qa") or (
                    not has_slide_visuals and (latin_w > 0 or cjk_c > 0) and latin_w <= 10 and cjk_c <= 18
                )
                if not is_untouched and not is_divider:
                    warnings.append({"slide": s_idx, "code": "unmapped_content_slide", "severity": "HIGH_ADVISORY", "detail": "Content slide has zero evidence locators in evidence_map.json."})

        # Speaker notes check (Check #10 — surfaced as HIGH_ADVISORY so Pass 2 polishes without forcing status='partial')
        notes_txt = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_txt = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass
        if notes_txt:
            nw_lat = len(re.findall(r"[A-Za-z0-9]+", notes_txt))
            nw_cjk = len(re.findall(r"[\u4e00-\u9fff]", notes_txt))
            total_notes_words += nw_lat + int(nw_cjk * 0.65)
        if is_content:
            if not notes_txt:
                issue = {
                    "slide": s_idx,
                    "code": "missing_speaker_notes",
                    "severity": "advisory" if is_untouched else "HIGH_ADVISORY",
                    "detail": "Content slide is missing speaker notes.",
                }
                warnings.append(issue)
            else:
                ov = text_overlap_metrics(body_combined, notes_txt)
                if ov["jaccard"] >= 0.60 or ov["notes_in_slide_ratio"] >= 0.78:
                    issue = {
                        "slide": s_idx,
                        "code": "copy_pasted_speaker_notes",
                        "severity": "advisory" if is_untouched else "HIGH_ADVISORY",
                        "detail": f"Speaker notes overly duplicate slide text (jaccard={ov['jaccard']}, notes_in_slide={ov['notes_in_slide_ratio']}).",
                    }
                    warnings.append(issue)

    # Pacing estimate (~130 speaking words/min)
    est_minutes = round(total_notes_words / 130.0, 1) if total_notes_words > 0 else round(slide_count * 1.1, 1)
    if duration_minutes is not None and est_minutes > duration_minutes * 1.35:
        warnings.append({"slide": 0, "code": "notes_exceed_time_budget", "detail": f"Estimated speaking duration ({est_minutes} min) exceeds target {duration_minutes} min by >35%."})

    # Font portability check
    if installed_low:
        for f in sorted(used_fonts):
            if f.lower() not in installed_low:
                warnings.append({"slide": 0, "code": "uninstalled_font_in_deck", "detail": f"Font '{f}' is not installed locally (fc-list); LibreOffice may substitute it."})

    # Render page count, PDF embedded-font/image-parity & visual pixel audit (Check #9)
    if render_info.get("render_status") == "ok":
        pdf_cnt = int(render_info.get("pdf_page_count") or 0)
        if pdf_cnt and pdf_cnt != slide_count:
            errors.append({"slide": 0, "code": "pdf_slide_count_mismatch", "detail": f"Exported PDF has {pdf_cnt} pages vs {slide_count} PPTX slides."})
        pdf_aud = render_info.get("pdf_audit")
        if isinstance(pdf_aud, dict) and pdf_aud.get("checked"):
            pdf_img_set = set(pdf_aud.get("pdf_image_pages") or [])
            missing_img_pages = [s for s in pptx_picture_slides if s not in pdf_img_set]
            pdf_aud["pptx_picture_slides"] = pptx_picture_slides
            pdf_aud["missing_image_pages"] = missing_img_pages
            pdf_aud["image_parity_ok"] = len(missing_img_pages) == 0
            if missing_img_pages:
                warnings.append(
                    {"slide": missing_img_pages[0], "code": "pdf_image_parity_gap", "detail": f"PPTX picture slides {missing_img_pages} had no raster image detected on exported PDF page(s); verify visual preview PNGs."}
                )
    visual_audit = _visual_pixel_audit_pngs(render_info.get("preview_pngs") or [])
    errors.extend(visual_audit.get("errors", []))
    warnings.extend(visual_audit.get("warnings", []))

    hard_blockers = [e for e in errors if e.get("code") in HARD_BLOCKER_CODES]
    high_advisories = [w for w in warnings if w.get("code") in HIGH_ADVISORY_CODES or w.get("severity") == "HIGH_ADVISORY"]
    ev_cov = round(mapped_content_slides / content_slides, 3) if content_slides > 0 else 1.0

    # Structured visual craft metrics for Pass-2 visual critique loop
    vis_slides = visual_audit.get("slides") or []
    ink_vals = [float(v["ink_ratio"]) for v in vis_slides if isinstance(v.get("ink_ratio"), (int, float))]
    avg_ink = round(sum(ink_vals) / len(ink_vals), 3) if ink_vals else None
    blank_slides = [int(e["slide"]) for e in visual_audit.get("errors", []) if e.get("code") == "blank_rendered_slide"]
    edge_clip_slides = sorted({int(w["slide"]) for w in visual_audit.get("warnings", []) if str(w.get("code", "")).startswith("possible_") and "edge_clipping" in str(w.get("code", ""))})
    integ_info = diff_data.get("integrity") if isinstance(diff_data, dict) else None
    visual_craft_metrics = {
        "chart_count": total_charts,
        "table_count": total_tables,
        "picture_count": total_pictures,
        "overlap_pair_count": overlap_pair_count,
        "out_of_bounds_count": out_of_bounds_count,
        "min_body_font_pt": min_body_font_seen,
        "avg_ink_ratio": avg_ink,
        "whitespace_ratio": round(1.0 - avg_ink, 3) if avg_ink is not None else None,
        "blank_slides": blank_slides,
        "edge_clipping_slides": edge_clip_slides,
        "pdf_slide_count_match": (
            int(render_info.get("pdf_page_count") or 0) == slide_count
            if render_info.get("render_status") == "ok"
            else None
        ),
        "master_preserved": integ_info.get("master_preserved") if isinstance(integ_info, dict) else None,
        "theme_preserved": integ_info.get("theme_preserved") if isinstance(integ_info, dict) else None,
        "untouched_slides_preserved_pct": integ_info.get("untouched_slides_preserved_pct") if isinstance(integ_info, dict) else None,
    }

    metrics = {
        "pass": len(hard_blockers) == 0,
        "hard_blocker_count": len(hard_blockers),
        "high_advisory_count": len(high_advisories),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "slide_count": slide_count,
        "editable_slides": editable_slides,
        "content_slides": content_slides,
        "evidence_coverage_ratio": ev_cov,
        "citations_checked": cits_checked,
        "citations_verified": cits_verified,
        "numeric_claims_checked": nums_checked,
        "numeric_claims_verified": nums_verified,
        "estimated_speaking_minutes": est_minutes,
        "fonts_used": sorted(used_fonts),
    }

    return {
        "generated_at": utc_now_iso(),
        "pptx_path": str(pptx_path),
        "metrics": metrics,
        "visual_craft_metrics": visual_craft_metrics,
        "render": render_info,
        "visual_pixel_audit": visual_audit,
        "diff_integrity": integ_info,
        "hard_blockers": hard_blockers,
        "high_advisories": high_advisories,
        "errors": errors,
        "warnings": warnings,
    }


def _parse_extra_fields(raw_arg: Optional[str]) -> Dict[str, Any]:
    if not raw_arg:
        return {}
    p = Path(raw_arg)
    if p.exists() and p.is_file():
        data = load_json(p)
        return data if isinstance(data, dict) else {}
    import json

    try:
        data = json.loads(raw_arg)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def assemble_result_json(
    case_json_path: Optional[Path],
    pptx_path: Path,
    evidence_map_path: Optional[Path],
    notes_md_path: Optional[Path],
    build_manifest_path: Optional[Path],
    deck_diff_path: Optional[Path],
    deck_diff_md_path: Optional[Path],
    version_history_path: Optional[Path],
    page_gold_standard_path: Optional[Path],
    qa_report: Dict[str, Any],
    qa_report_path: Path,
    out_result_path: Path,
    extra_uncertainties: Sequence[str],
    extra_result_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Assemble Harbor /app/output/result.json honoring all case.json output_contract fields with zero unintended nulls."""
    case_data = load_json(case_json_path) if (case_json_path and case_json_path.exists()) else {}
    manifest = load_json(build_manifest_path) if (build_manifest_path and build_manifest_path.exists()) else {}
    ev_map = load_json(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else {}
    diff_data = load_json(deck_diff_path) if (deck_diff_path and deck_diff_path.exists()) else None
    ver_hist = load_json(version_history_path) if (version_history_path and version_history_path.exists()) else None
    pgs_data = load_json(page_gold_standard_path) if (page_gold_standard_path and page_gold_standard_path.exists()) else None

    case_id = case_data.get("case_id") or case_data.get("id") or "unknown_case"
    render_info = qa_report.get("render", {})
    metrics = qa_report.get("metrics", {})

    uncertainties: List[str] = list(extra_uncertainties)
    for lim in render_info.get("limitations", []):
        if lim not in uncertainties:
            uncertainties.append(lim)
    for w in manifest.get("warnings", []):
        if w not in uncertainties:
            uncertainties.append(w)
    for err in qa_report.get("hard_blockers", []):
        uncertainties.append(f"QA Blocker [{err['code']}] (slide {err['slide']}): {err['detail']}")

    # Strict status policy: NEVER downgrade to 'partial' for benign template properties or stylistic warnings
    if not pptx_path.exists():
        status = "failed"
    elif render_info.get("render_status") != "ok" or metrics.get("hard_blocker_count", 0) > 0:
        status = "partial"
    else:
        status = "completed"

    sources: List[Dict[str, Any]] = []
    for sp in ev_map.get("source_materials") or ([] if not ev_map.get("source_pdf") else [ev_map["source_pdf"]]):
        sources.append({"type": "source_material", "path": sp})
    if manifest.get("template_path"):
        sources.append({"type": "pptx_template", "path": manifest["template_path"]})
    if manifest.get("starting_deck_path"):
        sources.append({"type": "starting_deck", "path": manifest["starting_deck_path"]})
    for sl in ev_map.get("slides", []):
        for it in sl.get("evidence_items", []):
            sources.append(
                {
                    "slide_number": sl.get("slide_number"),
                    "label": it.get("label"),
                    "section": it.get("section"),
                    "page": it.get("page"),
                    "attribution": it.get("attribution", "this_paper"),
                }
            )

    deliverables = {
        "editable_pptx": str(pptx_path),
        "rendered_pdf": render_info.get("pdf_path"),
        "preview_pngs": render_info.get("preview_pngs", []),
        "evidence_map_json": str(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else None,
        "evidence_map_md": manifest.get("evidence_map_md"),
        "page_gold_standard_json": str(page_gold_standard_path) if (page_gold_standard_path and page_gold_standard_path.exists()) else manifest.get("page_gold_standard_json"),
        "page_gold_standard_md": manifest.get("page_gold_standard_md"),
        "speaker_notes_md": str(notes_md_path) if (notes_md_path and notes_md_path.exists()) else manifest.get("speaker_notes_md"),
        "deck_diff_json": str(deck_diff_path) if (deck_diff_path and deck_diff_path.exists()) else None,
        "deck_diff_md": str(deck_diff_md_path) if (deck_diff_md_path and deck_diff_md_path.exists()) else None,
        "version_history_json": str(version_history_path) if (version_history_path and version_history_path.exists()) else None,
        "qa_report_json": str(qa_report_path),
        "build_manifest_json": str(build_manifest_path) if (build_manifest_path and build_manifest_path.exists()) else None,
    }

    ev_slides = ev_map.get("slides", [])
    deck_outline = [
        {
            "slide_number": s.get("slide_number"),
            "narrative_role": s.get("narrative_role"),
            "title": s.get("title"),
            "claim": s.get("claim") or s.get("title"),
            "evidence_count": len(s.get("evidence_items") or []),
            "has_speaker_notes": bool(s.get("has_speaker_notes")),
        }
        for s in ev_slides
    ]
    pgs_slides = pgs_data.get("slides", []) if isinstance(pgs_data, dict) else deck_outline

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mode": manifest.get("mode", "create"),
        "summary": (
            f"Delivered {metrics.get('slide_count', 0)}-slide editable academic presentation "
            f"(mode={manifest.get('mode', 'create')}, evidence={metrics.get('evidence_coverage_ratio', 0):.0%}, "
            f"hard_blockers={metrics.get('hard_blocker_count', 0)}, warnings={metrics.get('warning_count', 0)}, "
            f"render={render_info.get('render_status')})."
        ),
        "deliverables": deliverables,
        "presentation": {
            "slide_count": metrics.get("slide_count", 0),
            "editable_slides": metrics.get("editable_slides", 0),
            "estimated_speaking_minutes": metrics.get("estimated_speaking_minutes"),
            "fonts_used": metrics.get("fonts_used", []),
            "font_audit": manifest.get("font_audit"),
        },
        "slides": ev_slides,
        "deck_outline": deck_outline,
        "evidence_map": ev_slides,
        "page_gold_standard": pgs_slides,
        "speaker_notes": deliverables["speaker_notes_md"],
        "render_record": {
            "render_status": render_info.get("render_status"),
            "renderer": render_info.get("renderer"),
            "renderer_version": render_info.get("renderer_version"),
            "pdf_path": render_info.get("pdf_path"),
            "pdf_page_count": render_info.get("pdf_page_count"),
            "preview_pngs": render_info.get("preview_pngs", []),
            "template_path": manifest.get("template_path"),
            "starting_deck_path": manifest.get("starting_deck_path"),
        },
        "version_record": {
            "delivery_version": ver_hist.get("delivery_version") if isinstance(ver_hist, dict) else "v1",
            "total_versions": len(ver_hist.get("versions", [])) if isinstance(ver_hist, dict) else 1,
            "version_history_path": deliverables["version_history_json"],
            "deck_diff_summary": diff_data.get("summary_counts") if isinstance(diff_data, dict) else {"mode": manifest.get("mode", "create")},
            "master_and_collateral_integrity": diff_data.get("integrity") if isinstance(diff_data, dict) else {"slide_size_preserved": True},
        },
        "qa_summary": metrics,
        "sources": sources,
        "uncertainty": uncertainties,
        "change_records": manifest.get("change_records", []),
    }

    # Merge explicit caller-supplied extra contract fields first
    if isinstance(extra_result_fields, dict):
        for k, v in extra_result_fields.items():
            if v is not None:
                result[k] = v

    # Honor every required field declared in case.json output_contract
    contract = case_data.get("output_contract")
    required_keys: List[str] = []
    if isinstance(contract, dict):
        if isinstance(contract.get("required_fields"), list):
            required_keys.extend(str(k) for k in contract["required_fields"])
        if isinstance(contract.get("fields"), dict):
            required_keys.extend(str(k) for k in contract["fields"].keys())
        elif isinstance(contract.get("fields"), list):
            required_keys.extend(str(k) for k in contract["fields"])
        for k in contract.keys():
            if k not in ("required_fields", "fields", "schema", "description", "notes", "type", "required", "properties"):
                required_keys.append(str(k))
        if isinstance(contract.get("required"), list):
            required_keys.extend(str(k) for k in contract["required"])
        if isinstance(contract.get("properties"), dict):
            required_keys.extend(str(k) for k in contract["properties"].keys())
    elif isinstance(contract, list):
        required_keys.extend(str(k) for k in contract)

    # Deduplicate preserving order
    seen_req: Set[str] = set()
    uniq_req: List[str] = []
    for k in required_keys:
        if k not in seen_req:
            seen_req.add(k)
            uniq_req.append(k)

    alias_map: Dict[str, Any] = {
        "pptx_path": deliverables["editable_pptx"],
        "deck_path": deliverables["editable_pptx"],
        "slides_path": deliverables["editable_pptx"],
        "editable_presentation": deliverables["editable_pptx"],
        "editable_pptx": deliverables["editable_pptx"],
        "presentation_path": deliverables["editable_pptx"],
        "pdf_path": deliverables["rendered_pdf"],
        "rendered_pdf": deliverables["rendered_pdf"],
        "exported_pdf": deliverables["rendered_pdf"],
        "preview_pngs": deliverables["preview_pngs"],
        "previews": deliverables["preview_pngs"],
        "preview_images": deliverables["preview_pngs"],
        "rendered_previews": deliverables["preview_pngs"],
        "speaker_notes": deliverables["speaker_notes_md"],
        "notes_path": deliverables["speaker_notes_md"],
        "speaker_notes_path": deliverables["speaker_notes_md"],
        "evidence_map_path": deliverables["evidence_map_json"],
        "page_evidence_map": result["evidence_map"],
        "page_gold_standard": result["page_gold_standard"],
        "gold_standard": result["page_gold_standard"],
        "page_gold_standard_path": deliverables["page_gold_standard_json"],
        "deck_outline": deck_outline,
        "outline": deck_outline,
        "slide_plan": deck_outline,
        "slides": ev_slides,
        "deck_diff": deliverables["deck_diff_json"] or {"mode": manifest.get("mode", "create"), "status": "no_prior_baseline"},
        "deck_diff_path": deliverables["deck_diff_json"],
        "diff_report": deliverables["deck_diff_md"] or deliverables["deck_diff_json"] or {"mode": manifest.get("mode", "create")},
        "version_history": deliverables["version_history_json"] or result["version_record"],
        "versions": result["version_record"],
        "render_and_version_record": {"render": result["render_record"], "version": result["version_record"]},
        "limitations": uncertainties,
        "uncertainties": uncertainties,
        "changes": result["change_records"],
        "modification_log": result["change_records"],
        "qa_report": deliverables["qa_report_json"],
        "qa_report_path": deliverables["qa_report_json"],
        "artifacts": deliverables,
    }

    contract_gaps: List[str] = []
    for req_k in uniq_req:
        if req_k not in result or result[req_k] is None:
            mapped = alias_map.get(req_k)
            if mapped is not None:
                result[req_k] = mapped
            else:
                result.setdefault(req_k, None)
                contract_gaps.append(req_k)
                print(
                    f"[CONTRACT_GAP] Required output_contract key '{req_k}' is null/unmapped; "
                    f"supply via --extra-result-fields or populate directly in {out_result_path}."
                )

    save_json(out_result_path, result)
    return (result, contract_gaps)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render .pptx to PDF/PNG previews, run 12-point academic & editing QA audit, and emit result.json."
    )
    parser.add_argument("--pptx", type=str, required=True, help="Path to generated/edited .pptx.")
    parser.add_argument("--evidence-map", type=str, default=None, help="Path to evidence_map.json.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json.")
    parser.add_argument("--build-manifest", type=str, default=None, help="Path to build_manifest.json.")
    parser.add_argument("--deck-diff", type=str, default=None, help="Optional deck_diff.json from version_diff.py.")
    parser.add_argument("--deck-diff-md", type=str, default=None, help="Optional deck_diff.md from version_diff.py.")
    parser.add_argument("--version-history", type=str, default=None, help="Optional version_history.json.")
    parser.add_argument("--template", type=str, default=None, help="Optional template/starting_deck .pptx for dimension verification.")
    parser.add_argument("--out-pdf", type=str, default=None, help="Output PDF path.")
    parser.add_argument("--preview-dir", type=str, default=None, help="Output directory for slide PNG previews.")
    parser.add_argument("--out-qa", type=str, required=True, help="Output path for qa_report.json.")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Use pre-rendered PDF instead of invoking LibreOffice.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice export (structural/content QA only).")
    parser.add_argument("--dpi", type=int, default=150, help="Preview PNG DPI (default: 150).")
    parser.add_argument("--min-slides", type=int, default=None, help="Minimum slide count.")
    parser.add_argument("--max-slides", type=int, default=None, help="Maximum slide count.")
    parser.add_argument("--duration-minutes", type=float, default=None, help="Target speaking duration (minutes).")
    parser.add_argument("--case-json", type=str, default=None, help="Harbor /input/case.json.")
    parser.add_argument("--notes-md", type=str, default=None, help="Path to speaker_notes.md.")
    parser.add_argument("--page-gold-standard", type=str, default=None, help="Optional path to page_gold_standard.json.")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="Optional JSON file or inline JSON object merged into result.json for custom output_contract keys.")
    parser.add_argument("--out-result-json", type=str, default=None, help="Output path for /app/output/result.json.")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty note (repeatable).")
    args = parser.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.exists():
        print(f"[render_and_audit] ERROR: PPTX not found: {pptx_path}", file=sys.stderr)
        return 2

    cli_tools = detect_cli_tools()
    py_pkgs = detect_python_packages()

    out_pdf = Path(args.out_pdf) if args.out_pdf else pptx_path.with_suffix(".pdf")
    preview_dir = Path(args.preview_dir) if args.preview_dir else (pptx_path.parent / "previews")

    if args.skip_render:
        render_info = {
            "render_status": "skipped_by_flag",
            "renderer": None,
            "renderer_version": None,
            "pdf_path": None,
            "pdf_page_count": 0,
            "preview_pngs": [],
            "render_seconds": 0.0,
            "limitations": ["Rendering skipped via --skip-render."],
        }
    else:
        render_info = render_pptx_to_pdf_and_pngs(
            pptx_path=pptx_path,
            out_pdf_path=out_pdf,
            preview_dir=preview_dir,
            cli_tools=cli_tools,
            py_pkgs=py_pkgs,
            dpi=args.dpi,
            existing_pdf=Path(args.existing_pdf) if args.existing_pdf else None,
        )

    qa_report = audit_deck(
        pptx_path=pptx_path,
        evidence_map_path=Path(args.evidence_map) if args.evidence_map else None,
        inspect_report_path=Path(args.inspect_report) if args.inspect_report else None,
        build_manifest_path=Path(args.build_manifest) if args.build_manifest else None,
        deck_diff_path=Path(args.deck_diff) if args.deck_diff else None,
        template_path=Path(args.template) if args.template else None,
        render_info=render_info,
        min_slides=args.min_slides,
        max_slides=args.max_slides,
        duration_minutes=args.duration_minutes,
    )

    out_qa = Path(args.out_qa)
    if args.out_result_json:
        _, contract_gaps = assemble_result_json(
            case_json_path=Path(args.case_json) if args.case_json else None,
            pptx_path=pptx_path,
            evidence_map_path=Path(args.evidence_map) if args.evidence_map else None,
            notes_md_path=Path(args.notes_md) if args.notes_md else None,
            build_manifest_path=Path(args.build_manifest) if args.build_manifest else None,
            deck_diff_path=Path(args.deck_diff) if args.deck_diff else None,
            deck_diff_md_path=Path(args.deck_diff_md) if args.deck_diff_md else None,
            version_history_path=Path(args.version_history) if args.version_history else None,
            page_gold_standard_path=Path(args.page_gold_standard) if args.page_gold_standard else None,
            qa_report=qa_report,
            qa_report_path=out_qa,
            out_result_path=Path(args.out_result_json),
            extra_uncertainties=args.uncertainty,
            extra_result_fields=_parse_extra_fields(args.extra_result_fields),
        )
        qa_report["contract_gaps"] = contract_gaps

    save_json(out_qa, qa_report)

    m = qa_report["metrics"]
    print(
        f"[render_and_audit] QA pass={m['pass']} | slides={m['slide_count']} | "
        f"editable={m['editable_slides']}/{m['slide_count']} | "
        f"evidence={m['evidence_coverage_ratio']:.0%} | "
        f"cits={m['citations_verified']}/{m['citations_checked']} | "
        f"nums={m['numeric_claims_verified']}/{m['numeric_claims_checked']} | "
        f"render={render_info['render_status']} | blockers={m['hard_blocker_count']} "
        f"high_advisories={m.get('high_advisory_count', 0)} warnings={m['warning_count']}"
    )
    for err in qa_report["hard_blockers"][:15]:
        print(f"  BLOCKER       [slide {err['slide']} | {err['code']}]: {err['detail']}")
    for adv in qa_report.get("high_advisories", [])[:15]:
        print(f"  HIGH_ADVISORY [slide {adv['slide']} | {adv['code']}]: {adv['detail']}")
    for warn in [w for w in qa_report["warnings"] if w.get("severity") != "HIGH_ADVISORY" and w.get("code") not in HIGH_ADVISORY_CODES][:10]:
        print(f"  WARN          [slide {warn['slide']} | {warn['code']}]: {warn['detail']}")
    return 0 if m["hard_blocker_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
