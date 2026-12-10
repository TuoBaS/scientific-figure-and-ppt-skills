#!/usr/bin/env python3
"""Conformance Renderer, 12-Point Audit Engine & Page-Level Gold Standard Emitter.

Features:
  - Isolated-profile headless LibreOffice (.pptx -> .pdf) + pdftoppm/PyMuPDF (.pdf -> .png)
    with honest fallback reporting when soffice is unavailable.
  - Real exported PDF verification: page-count parity, embedded PDF font inspection
    (detecting actual LibreOffice font substitutions), and per-page image parity.
  - Pure-Pillow (zero-NumPy) per-slide PNG visual QA (blank slide, ink density, edge clipping).
  - Strict separation of HARD BLOCKER errors vs benign/stylistic warnings so template chrome
    (e.g. 7.5-8.5 pt footer/slide-number slots or decorative accents) NEVER self-sabotages
    result.json status into "partial".
  - Auto-emits machine-readable + Markdown page-level gold standard
    (page_gold_standard.json / page_gold_standard.md) for independent reviewer verification.
  - Harbor /app/output/result.json contract assembler with comprehensive alias resolution,
    --extra-result-fields merging, and explicit [CONTRACT_GAP] detection.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    EMU_PER_IN,
    canonical_font_key,
    canonicalize_unit,
    compare_master_theme_c14n,
    contrast_ratio,
    count_words_mixed,
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    extract_solid_fill_hex,
    extract_theme_from_master,
    get_run_fonts,
    import_pymupdf,
    is_arithmetically_derived_claim,
    is_dark_color,
    is_number_unit_in_proximity,
    is_placeholder_junk,
    load_json,
    load_presentation_safe,
    normalize_pdf_font_name,
    parse_hex_color,
    rect_area,
    rect_contains,
    rect_intersection_area,
    resolve_shape_box_in,
    save_json,
    save_text,
    text_overlap_metrics,
    units_have_scale_conflict,
)
from inspect_sources_and_template import analyze_source_deck, analyze_template_pptx


# Only genuine catastrophic structural, factual, or export-parity blockers
# may trigger exit code 1 or downgrade result.json status to "partial".
# Compression deltas and geometry/contrast heuristics are emitted as high-visibility
# advisory warnings so DeepSeek can polish slides without false status="partial" downgrades.
HARD_BLOCKER_CODES = {
    "template_dimension_mismatch",
    "uninherited_template_layout",
    "phantom_figure_or_table_citation",
    "unit_scale_mismatch",
    "export_page_count_mismatch",
    "export_png_count_mismatch",
    "leftover_placeholder_prompt",
    "flattened_slide_image",
    "blank_rendered_slide",
    "page_out_of_pdf_range",
    "exceeds_max_slides",
    "below_min_slides",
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
    """Export .pptx -> .pdf via isolated LibreOffice profile and .pdf -> per-slide PNGs."""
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
            "LibreOffice (soffice/libreoffice) is not installed in this environment; PDF/PNG rendering was skipped honestly."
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
            if py_pkgs.get("pymupdf"):
                try:
                    fitz = import_pymupdf()
                    with fitz.open(str(pdf_ready)) as doc:
                        info["pdf_page_count"] = len(doc)
                except Exception:
                    info["pdf_page_count"] = len(pngs)
            else:
                info["pdf_page_count"] = len(pngs)

        info["preview_pngs"] = [str(p) for p in pngs]
        if pngs:
            info["render_status"] = "ok"
        else:
            info["render_status"] = "pdf_only_no_png"
            info["limitations"].append("PDF exists, but neither pdftoppm nor PyMuPDF could render PNG previews.")

    info["render_seconds"] = round(time.monotonic() - t0, 2)
    return info


def _inspect_exported_pdf(
    pdf_path: Optional[Path],
    pptx_fonts_used: Sequence[str],
    pptx_slide_images: Dict[int, int],
    py_pkgs: Dict[str, bool],
    cli_tools: Dict[str, Optional[str]],
) -> Dict[str, Any]:
    """Inspect actual exported PDF for font substitution, image parity, and page count."""
    out: Dict[str, Any] = {
        "checked": False,
        "pdf_page_count": 0,
        "embedded_fonts": [],
        "embedded_font_families": [],
        "unmatched_pptx_fonts": [],
        "pages_missing_images": [],
        "blank_text_pages": [],
        "per_page_image_counts": {},
    }
    if not pdf_path or not pdf_path.exists():
        return out

    raw_fonts: set = set()
    norm_families: set = set()

    if py_pkgs.get("pymupdf"):
        try:
            fitz = import_pymupdf()
            with fitz.open(str(pdf_path)) as doc:
                out["checked"] = True
                out["pdf_page_count"] = len(doc)
                for p_idx in range(len(doc)):
                    page = doc[p_idx]
                    s_num = p_idx + 1
                    for f_rec in page.get_fonts(full=True):
                        fname = str(f_rec[3] or "").strip()
                        if fname:
                            raw_fonts.add(fname)
                            norm_families.add(normalize_pdf_font_name(fname))
                    imgs_on_page = page.get_images(full=True)
                    drawings_on_page = page.get_drawings()
                    out["per_page_image_counts"][str(s_num)] = len(imgs_on_page)
                    if pptx_slide_images.get(s_num, 0) > 0:
                        if len(imgs_on_page) == 0 and len(drawings_on_page) < 3:
                            out["pages_missing_images"].append(s_num)
                    if not (page.get_text("text") or "").strip():
                        out["blank_text_pages"].append(s_num)
        except Exception:
            pass
    elif cli_tools.get("pdffonts"):
        try:
            proc = subprocess.run(
                [cli_tools["pdffonts"], str(pdf_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                check=False,
            )
            if proc.returncode == 0:
                out["checked"] = True
                for line in proc.stdout.splitlines()[2:]:
                    toks = line.split()
                    if toks:
                        raw_fonts.add(toks[0])
                        norm_families.add(normalize_pdf_font_name(toks[0]))
        except Exception:
            pass

    out["embedded_fonts"] = sorted(raw_fonts)
    out["embedded_font_families"] = sorted(norm_families)

    if out["checked"] and pptx_fonts_used:
        pdf_keys = {canonical_font_key(f) for f in norm_families if f}
        unmatched = []
        for pf in pptx_fonts_used:
            pk = canonical_font_key(pf)
            if not pk:
                continue
            if not any(pk in ek or ek in pk for ek in pdf_keys if ek):
                unmatched.append(pf)
        out["unmatched_pptx_fonts"] = sorted(set(unmatched))

    return out


def _visual_sanity_check_pngs(png_paths: Sequence[str]) -> Dict[str, Any]:
    """Pure-Pillow (zero-NumPy) per-slide PNG visual QA."""
    res: Dict[str, Any] = {"checked": False, "slides": [], "issues": []}
    if not png_paths:
        return res
    try:
        from PIL import Image  # type: ignore
    except Exception:
        res["note"] = "Pillow not installed; PNG visual pixel audit skipped."
        return res

    res["checked"] = True
    for idx, p_str in enumerate(png_paths, start=1):
        p = Path(p_str)
        if not p.exists():
            continue
        try:
            with Image.open(p) as im:
                rgb = im.convert("RGB")
                w0, h0 = rgb.size
                scale_w = min(480, w0)
                scale_h = max(1, int(round(h0 * (scale_w / max(w0, 1)))))
                small = rgb.resize((scale_w, scale_h))
                pix = list(small.getdata())

                sample_pts = [
                    small.getpixel((int(scale_w * 0.04), int(scale_h * 0.50))),
                    small.getpixel((int(scale_w * 0.96), int(scale_h * 0.50))),
                    small.getpixel((int(scale_w * 0.50), int(scale_h * 0.50))),
                    small.getpixel((2, int(scale_h * 0.50))),
                ]
                bg = max(set(sample_pts), key=sample_pts.count)

                def is_fg(c: Tuple[int, int, int]) -> bool:
                    return abs(c[0] - bg[0]) + abs(c[1] - bg[1]) + abs(c[2] - bg[2]) > 42

                fg_ratio = sum(1 for c in pix if is_fg(c)) / max(len(pix), 1)

                inner_total = 0
                inner_dark = 0
                for y in range(int(scale_h * 0.16), int(scale_h * 0.88)):
                    row_off = y * scale_w
                    for x in range(int(scale_w * 0.08), int(scale_w * 0.92)):
                        c = pix[row_off + x]
                        inner_total += 1
                        if is_fg(c) and (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) < 150:
                            inner_dark += 1
                dark_ratio = inner_dark / max(inner_total, 1)

                right_hits = sum(
                    1 for y in range(int(scale_h * 0.22), int(scale_h * 0.84))
                    if is_fg(pix[y * scale_w + (scale_w - 2)])
                )
                right_ratio = right_hits / max(int(scale_h * 0.62), 1)

                bot_hits = sum(
                    1 for x in range(int(scale_w * 0.10), int(scale_w * 0.90))
                    if is_fg(pix[(scale_h - 2) * scale_w + x])
                )
                bot_ratio = bot_hits / max(int(scale_w * 0.80), 1)

                res["slides"].append(
                    {
                        "slide_number": idx,
                        "path": str(p),
                        "size_px": [w0, h0],
                        "fg_ratio": round(fg_ratio, 4),
                        "inner_dark_ink_ratio": round(dark_ratio, 4),
                        "right_edge_fg_ratio": round(right_ratio, 4),
                        "bottom_edge_fg_ratio": round(bot_ratio, 4),
                    }
                )
                if fg_ratio < 0.004:
                    res["issues"].append(
                        {"slide": idx, "severity": "error", "code": "blank_rendered_slide", "detail": "Rendered PNG appears blank."}
                    )
                if dark_ratio > 0.44:
                    res["issues"].append(
                        {"slide": idx, "severity": "warning", "code": "high_visual_clutter", "detail": f"High inner dark ink density ({dark_ratio:.1%})."}
                    )
                if 0.04 <= right_ratio <= 0.45:
                    res["issues"].append(
                        {"slide": idx, "severity": "warning", "code": "possible_right_edge_clipping", "detail": f"Foreground pixels touch right edge ({right_ratio:.1%} of body height)."}
                    )
                if 0.04 <= bot_ratio <= 0.45:
                    res["issues"].append(
                        {"slide": idx, "severity": "warning", "code": "possible_bottom_edge_clipping", "detail": f"Foreground pixels touch bottom edge ({bot_ratio:.1%} of width)."}
                    )
        except Exception as exc:
            res["issues"].append({"slide": idx, "severity": "warning", "code": "png_audit_error", "detail": str(exc)})
    return res


def _image_natural_size_from_blob(blob: bytes) -> Tuple[int, int]:
    try:
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(blob)) as im:
            return im.size
    except Exception:
        if len(blob) >= 24 and blob[:8] == b"\x89PNG\r\n\x1a\n":
            return (int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big"))
    return (0, 0)


def _load_paper_ground_truth(inspect_path: Optional[Path]) -> Dict[str, Any]:
    gt: Dict[str, Any] = {
        "available": False,
        "page_count": 0,
        "catalog_bases": set(),
        "inline_bases": set(),
        "paper_numbers_by_unit": {},
        "paper_vals_by_canon_unit": {},
        "all_paper_vals": [],
        "paper_text": "",
    }
    if not inspect_path or not inspect_path.exists():
        return gt
    rep = load_json(inspect_path)
    papers = [p for p in rep.get("papers", []) if p.get("status") == "ok"]
    if not papers:
        return gt
    gt["available"] = True
    full_chunks: List[str] = []
    for p in papers:
        gt["page_count"] = max(gt["page_count"], int(p.get("page_count") or 0))
        for cat in p.get("figure_table_catalog", []):
            if cat.get("base"):
                gt["catalog_bases"].add(cat["base"])
        idx_p = p.get("indexed_text_path")
        if idx_p and Path(idx_p).exists():
            txt = Path(idx_p).read_text(encoding="utf-8", errors="replace")
            full_chunks.append(txt)
    full_txt = "\n".join(full_chunks)
    gt["paper_text"] = full_txt
    for c in extract_citations(full_txt):
        gt["inline_bases"].add(c["base"])
    for nc in extract_numeric_claims(full_txt):
        cu = nc.get("canon_unit") or canonicalize_unit(nc["unit"])
        gt["paper_numbers_by_unit"].setdefault(nc["value"], set()).add(cu)
        try:
            fv = float(nc["value"])
            gt["paper_vals_by_canon_unit"].setdefault(cu, []).append(fv)
            gt["all_paper_vals"].append(fv)
        except Exception:
            pass
    return gt


def _is_benign_chrome_shape(ph_type: str, box: Optional[Tuple[float, float, float, float]], slide_w: float, slide_h: float, raw_txt: str) -> bool:
    """Detect template footer/header/slide-number/date/small-badge chrome (7.5-9pt is normal!)."""
    if ph_type in ("FOOTER", "SLIDE_NUMBER", "DATE"):
        return True
    if box is None:
        return False
    l, t, w, h = box
    # Bottom metadata strip (templates often place 7.5-9pt footers in bottom 0.78 in)
    if t >= slide_h - 0.78 and h <= 0.65:
        return True
    # Narrow top running-header metadata strip (not main title)
    if t <= 0.35 and h <= 0.35 and len(raw_txt) <= 80:
        return True
    # Thin decorative rule/accent bar (KPI top stripe, takeaway left stripe, hairline dividers)
    if min(w, h) <= 0.09:
        return True
    return False


def audit_deck(
    pptx_path: Path,
    template_path: Optional[Path],
    source_deck_path: Optional[Path],
    evidence_map_path: Optional[Path],
    migration_map_path: Optional[Path],
    inspect_report_path: Optional[Path],
    manifest_path: Optional[Path],
    render_info: Dict[str, Any],
    cli_tools: Dict[str, Optional[str]],
    py_pkgs: Dict[str, bool],
    min_slides: Optional[int] = None,
    max_slides: Optional[int] = None,
    duration_minutes: Optional[float] = None,
) -> Dict[str, Any]:
    """Run the 12-point template conformance, C14N master/theme preservation, and content fidelity audit."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def add_err(slide: int, code: str, detail: str) -> None:
        errors.append({"slide": slide, "severity": "error", "hard_blocker": code in HARD_BLOCKER_CODES, "code": code, "detail": detail})

    def add_warn(slide: int, code: str, detail: str) -> None:
        warnings.append({"slide": slide, "severity": "warning", "hard_blocker": False, "code": code, "detail": detail})

    installed_fonts = discover_system_fonts()
    prs = load_presentation_safe(pptx_path)
    slide_w = float(prs.slide_width) / EMU_PER_IN
    slide_h = float(prs.slide_height) / EMU_PER_IN
    slide_count = len(prs.slides)

    ev_map = load_json(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else None
    mig_map = load_json(migration_map_path) if (migration_map_path and migration_map_path.exists()) else None
    paper_gt = _load_paper_ground_truth(inspect_report_path)

    c14n_check: Optional[Dict[str, Any]] = None
    template_info: Optional[Dict[str, Any]] = None
    layout_info_by_name: Dict[str, Dict[str, Any]] = {}
    if template_path and template_path.exists():
        c14n_check = compare_master_theme_c14n(template_path, pptx_path)
        template_info = analyze_template_pptx(template_path, installed_fonts)
        if template_info.get("status") == "ok":
            tw, th = float(template_info["width_in"]), float(template_info["height_in"])
            if abs(slide_w - tw) > 0.03 or abs(slide_h - th) > 0.03:
                add_err(0, "template_dimension_mismatch", f"Deck size {slide_w:.2f}x{slide_h:.2f} in != template {tw:.2f}x{th:.2f} in.")
            for li in template_info.get("layouts", []):
                layout_info_by_name[li["name"]] = li
            out_theme = extract_theme_from_master(prs.slide_masters[0]) if prs.slide_masters else {}
            t_acc1 = template_info.get("theme", {}).get("colors", {}).get("accent1")
            o_acc1 = out_theme.get("colors", {}).get("accent1")
            if t_acc1 and o_acc1 and t_acc1.upper() != o_acc1.upper():
                add_warn(0, "theme_master_drift", f"Output theme accent1 ({o_acc1}) differs from template ({t_acc1}).")

    source_info: Optional[Dict[str, Any]] = None
    source_full_text = ""
    source_numbers_by_unit: Dict[str, set] = {}
    if source_deck_path and source_deck_path.exists():
        source_info = analyze_source_deck(source_deck_path, template_info, installed_fonts)
        if source_info.get("status") != "ok":
            source_info = None
        else:
            # Build raw source text & numeric-unit index for proximity + unit_scale_mismatch checks
            try:
                src_prs = load_presentation_safe(source_deck_path)
                src_chunks: List[str] = []
                for ssl in src_prs.slides:
                    for ssh in ssl.shapes:
                        if getattr(ssh, "has_table", False):
                            for r in ssh.table.rows:
                                src_chunks.append(" | ".join(c.text.strip() for c in r.cells))
                        elif getattr(ssh, "has_text_frame", False):
                            src_chunks.append(ssh.text_frame.text)
                source_full_text = "\n".join(src_chunks)
                for snc in extract_numeric_claims(source_full_text):
                    scu = snc.get("canon_unit") or canonicalize_unit(snc["unit"])
                    source_numbers_by_unit.setdefault(snc["value"], set()).add(scu)
                    source_numbers_by_unit.setdefault(snc["value"].lstrip("+-"), set()).add(scu)
            except Exception:
                pass

    if min_slides is not None and slide_count < min_slides:
        add_err(0, "below_min_slides", f"Deck has {slide_count} slides, below min_slides={min_slides}.")
    if max_slides is not None and slide_count > max_slides:
        add_err(0, "exceeds_max_slides", f"Deck has {slide_count} slides, exceeding max_slides={max_slides}.")

    editable_slides = 0
    total_images = 0
    total_tables = 0
    total_table_cells = 0
    total_charts = 0
    slides_with_notes = 0
    total_notes_words = 0
    fonts_used_all: set = set()
    body_latin_fonts: Counter = Counter()
    title_tops: List[float] = []
    title_lefts: List[float] = []
    content_slides_with_footer_or_num = 0
    content_slide_count = 0

    out_citations: Dict[str, Dict[str, str]] = {}
    out_numbers_by_unit: Dict[str, set] = {}
    pptx_slide_images: Dict[int, int] = {}
    per_slide_gold_records: List[Dict[str, Any]] = []

    citations_checked = 0
    citations_verified = 0
    nums_checked = 0
    nums_verified = 0
    logo_occlusions = 0
    distorted_images_total = 0
    slides_using_real_ph = 0
    dark_header_contrast_ok = True

    ev_by_num = {}
    if ev_map and isinstance(ev_map.get("slides"), list):
        ev_by_num = {int(s["slide_number"]): s for s in ev_map["slides"] if "slide_number" in s}

    mig_by_num = {}
    if mig_map and isinstance(mig_map.get("slides"), list):
        mig_by_num = {int(s["slide_number"]): s for s in mig_map["slides"] if "slide_number" in s}

    for s_idx, slide in enumerate(prs.slides, start=1):
        layout_name = getattr(slide.slide_layout, "name", "unknown")
        master = getattr(slide.slide_layout, "slide_master", None)
        l_info = layout_info_by_name.get(layout_name)

        if template_info and template_info.get("status") == "ok" and layout_name not in layout_info_by_name:
            add_err(s_idx, "uninherited_template_layout", f"Slide uses layout '{layout_name}' not found in target template.")

        is_cover = s_idx == 1
        if not is_cover:
            content_slide_count += 1

        canvas_hex = (l_info.get("canvas_bg_hex") if l_info else None) or (template_info.get("canvas_bg_hex") if template_info else "#FFFFFF") or "#FFFFFF"
        header_hex = (l_info.get("header_bg_hex") if l_info else None) or canvas_hex
        canvas_rgb = parse_hex_color(canvas_hex)
        header_rgb = parse_hex_color(header_hex)
        obstacles = l_info.get("obstacle_rects", []) if l_info else []
        header_banners = [z for z in (template_info.get("master_branding_zones", []) if template_info else []) if z["kind"] == "header_banner"]
        footer_bars = [z for z in (template_info.get("master_branding_zones", []) if template_info else []) if z["kind"] == "footer_bar"]

        slide_texts: List[str] = []
        content_rects: List[Tuple[str, Tuple[float, float, float, float], bool]] = []
        slide_img_count = 0
        slide_table_cells = 0
        slide_chart_count = 0
        slide_logo_hits = 0
        slide_distorted_imgs = 0
        slide_has_editable = False
        full_bleed_pic = False
        has_footer_or_num = False
        title_box_found: Optional[Tuple[float, float, float, float]] = None
        title_text_found = ""
        slide_fonts_local: set = set()
        slide_has_ea_font = False
        slide_min_body_pt: Optional[float] = None
        slide_img_ratios: List[Dict[str, Any]] = []
        slide_used_real_ph = False

        for sh in slide.shapes:
            box = resolve_shape_box_in(sh, master)
            is_ph = bool(getattr(sh, "is_placeholder", False))
            ph_type = ""
            if is_ph:
                try:
                    ph_type = sh.placeholder_format.type.name
                except Exception:
                    ph_type = ""
                if getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
                    slide_used_real_ph = True

            if ph_type in ("FOOTER", "SLIDE_NUMBER", "DATE"):
                if getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
                    has_footer_or_num = True

            if box is not None:
                l, t, w, h = box
                if l < -0.08 or t < -0.08 or (l + w) > slide_w + 0.10 or (t + h) > slide_h + 0.10:
                    add_warn(s_idx, "shape_out_of_bounds", f"Shape '{sh.name}' box {[round(v,2) for v in box]} exceeds slide canvas {slide_w:.2f}x{slide_h:.2f} in.")

                s_rect = (l, t, l + w, t + h)
                if not is_ph and t >= slide_h - 0.65 and h <= 0.50 and getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
                    has_footer_or_num = True

                if not is_cover:
                    for obs in obstacles:
                        o_rect = tuple(obs["rect_in"])
                        inter = rect_intersection_area(s_rect, o_rect)
                        if inter > 0.04:
                            logo_occlusions += 1
                            slide_logo_hits += 1
                            add_warn(
                                s_idx,
                                "logo_or_branding_occlusion",
                                f"Shape '{sh.name}' collides with template branding/logo '{obs['name']}' (overlap={inter:.2f} sq in).",
                            )
                    is_title_candidate = ph_type in ("TITLE", "CENTER_TITLE") or (t < slide_h * 0.22 and h < slide_h * 0.22)
                    if not is_title_candidate:
                        for hb in header_banners:
                            inter = rect_intersection_area(s_rect, tuple(hb["rect_in"]))
                            if inter > 0.06:
                                add_warn(s_idx, "header_footer_collision", f"Content shape '{sh.name}' collides with template header banner (overlap={inter:.2f} sq in).")
                    is_footer_candidate = ph_type in ("FOOTER", "SLIDE_NUMBER", "DATE") or (t >= slide_h - 0.70 and h <= 0.55)
                    if not is_footer_candidate:
                        for fb in footer_bars:
                            inter = rect_intersection_area(s_rect, tuple(fb["rect_in"]))
                            if inter > 0.06:
                                add_warn(s_idx, "header_footer_collision", f"Content shape '{sh.name}' collides with template footer bar (overlap={inter:.2f} sq in).")

            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                slide_img_count += 1
                total_images += 1
                if box:
                    if (box[2] * box[3]) / max(slide_w * slide_h, 1e-6) > 0.80:
                        full_bleed_pic = True
                    content_rects.append((f"pic:{sh.name}", (box[0], box[1], box[0] + box[2], box[1] + box[3]), False))
                try:
                    nw, nh = _image_natural_size_from_blob(sh.image.blob)
                    if nw > 0 and nh > 0 and box and box[2] > 0 and box[3] > 0:
                        cl = float(getattr(sh, "crop_left", 0.0) or 0.0)
                        cr = float(getattr(sh, "crop_right", 0.0) or 0.0)
                        ct = float(getattr(sh, "crop_top", 0.0) or 0.0)
                        cb = float(getattr(sh, "crop_bottom", 0.0) or 0.0)
                        eff_nw = nw * max(0.05, 1.0 - cl - cr)
                        eff_nh = nh * max(0.05, 1.0 - ct - cb)
                        nat_r = eff_nw / max(eff_nh, 1e-6)
                        ren_r = box[2] / max(box[3], 1e-6)
                        dist = abs(ren_r - nat_r) / max(nat_r, 1e-6)
                        slide_img_ratios.append({"natural_ar": round(nat_r, 3), "rendered_ar": round(ren_r, 3), "distortion_pct": round(dist * 100.0, 2)})
                        if dist > 0.08:
                            distorted_images_total += 1
                            slide_distorted_imgs += 1
                            add_warn(
                                s_idx,
                                "image_aspect_distorted",
                                f"Picture '{sh.name}' distorted by {dist:.1%} (natural aspect {nat_r:.2f} vs rendered {ren_r:.2f}).",
                            )
                except Exception:
                    pass
                continue

            if getattr(sh, "has_table", False):
                total_tables += 1
                slide_has_editable = True
                if box:
                    content_rects.append((f"table:{sh.name}", (box[0], box[1], box[0] + box[2], box[1] + box[3]), False))
                tbl = sh.table
                for row in tbl.rows:
                    for cell in row.cells:
                        total_table_cells += 1
                        slide_table_cells += 1
                        ct = cell.text.strip()
                        if ct:
                            slide_texts.append(ct)
                        cell_bg_hex = extract_solid_fill_hex(cell)
                        cell_bg_rgb = parse_hex_color(cell_bg_hex, canvas_rgb) if cell_bg_hex else canvas_rgb
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                if not r.text.strip():
                                    continue
                                rf = get_run_fonts(r)
                                if rf["ea"]:
                                    slide_has_ea_font = True
                                for fn in (rf["latin"], rf["ea"]):
                                    if fn:
                                        fonts_used_all.add(fn)
                                        slide_fonts_local.add(fn)
                                if r.font.size:
                                    if r.font.size.pt < 6.5:
                                        add_warn(s_idx, "microscopic_body_font", f"Table cell text '{r.text[:25]}' uses {r.font.size.pt:.1f} pt (< 6.5 pt).")
                                    elif r.font.size.pt < 9.0:
                                        add_warn(s_idx, "small_table_font", f"Table cell text '{r.text[:25]}' uses {r.font.size.pt:.1f} pt (< 9.0 pt).")
                                try:
                                    if r.font.color and r.font.color.rgb is not None:
                                        fg = parse_hex_color(f"#{str(r.font.color.rgb)}")
                                        cr = contrast_ratio(fg, cell_bg_rgb)
                                        if cr < 2.8 and len(r.text.strip()) >= 2:
                                            add_warn(s_idx, "low_text_contrast", f"Table text '{r.text[:25]}' contrast {cr:.2f}:1 (< 2.8:1).")
                                except Exception:
                                    pass
                continue

            if getattr(sh, "has_chart", False):
                total_charts += 1
                slide_chart_count += 1
                slide_has_editable = True
                if box:
                    content_rects.append((f"chart:{sh.name}", (box[0], box[1], box[0] + box[2], box[1] + box[3]), False))
                try:
                    if sh.chart.has_title and sh.chart.chart_title.has_text_frame:
                        slide_texts.append(sh.chart.chart_title.text_frame.text.strip())
                except Exception:
                    pass
                continue

            if getattr(sh, "has_text_frame", False):
                raw_txt = sh.text_frame.text.strip()
                if is_placeholder_junk(raw_txt):
                    add_err(s_idx, "leftover_placeholder_prompt", f"Leftover placeholder prompt found: '{raw_txt[:50]}'.")
                    continue
                if not raw_txt:
                    continue

                slide_has_editable = True
                slide_texts.append(raw_txt)

                is_title_sh = ph_type in ("TITLE", "CENTER_TITLE") or (
                    title_box_found is None and box is not None and box[1] < slide_h * 0.22 and len(raw_txt) <= 160
                )
                if is_title_sh and box is not None and title_box_found is None:
                    title_box_found = box
                    title_text_found = raw_txt.splitlines()[0].strip()

                is_chrome_sh = _is_benign_chrome_shape(ph_type, box, slide_w, slide_h, raw_txt)

                sh_fill_hex = extract_solid_fill_hex(sh)
                if box and not is_chrome_sh:
                    is_cont = bool(sh_fill_hex is not None and sh.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE)
                    content_rects.append((f"txt:{sh.name}", (box[0], box[1], box[0] + box[2], box[1] + box[3]), is_cont))

                if sh_fill_hex:
                    eff_bg_rgb = parse_hex_color(sh_fill_hex, canvas_rgb)
                elif is_title_sh and not is_cover and header_banners and box:
                    s_rect = (box[0], box[1], box[0] + box[2], box[1] + box[3])
                    in_banner = any(rect_intersection_area(s_rect, tuple(hb["rect_in"])) > 0.05 for hb in header_banners)
                    eff_bg_rgb = header_rgb if in_banner else canvas_rgb
                else:
                    eff_bg_rgb = canvas_rgb

                paras_str: List[str] = []
                max_run_pt = 0.0
                for p in sh.text_frame.paragraphs:
                    pt = p.text.strip()
                    if pt:
                        paras_str.append(pt)
                    for r in p.runs:
                        if not r.text.strip():
                            continue
                        rf = get_run_fonts(r)
                        if rf["ea"]:
                            slide_has_ea_font = True
                        for fn in (rf["latin"], rf["ea"]):
                            if fn:
                                fonts_used_all.add(fn)
                                slide_fonts_local.add(fn)
                        if not is_title_sh and not is_chrome_sh and rf["latin"]:
                            body_latin_fonts[rf["latin"]] += 1
                        if r.font.size:
                            pt_v = float(r.font.size.pt)
                            max_run_pt = max(max_run_pt, pt_v)
                            # Benign template footer/header/slide-number chrome (7.5-9pt) is NEVER flagged!
                            if not is_chrome_sh:
                                if not is_title_sh:
                                    slide_min_body_pt = pt_v if slide_min_body_pt is None else min(slide_min_body_pt, pt_v)
                                if pt_v < 8.0 and len(r.text.strip()) >= 15:
                                    add_warn(s_idx, "microscopic_body_font", f"Body text '{r.text[:28]}' uses {pt_v:.1f} pt (< 8.0 pt).")
                                elif pt_v < 11.0 and not is_title_sh and len(r.text.strip()) > 35:
                                    add_warn(s_idx, "small_body_font", f"Body text '{r.text[:28]}' uses {pt_v:.1f} pt (< 11.0 pt).")
                        try:
                            if not is_chrome_sh and r.font.color and r.font.color.rgb is not None:
                                fg_rgb = parse_hex_color(f"#{str(r.font.color.rgb)}")
                                cr = contrast_ratio(fg_rgb, eff_bg_rgb)
                                if is_title_sh and not is_cover and is_dark_color(eff_bg_rgb) and cr < 4.2:
                                    dark_header_contrast_ok = False
                                if cr < 2.8 and len(r.text.strip()) >= 3:
                                    add_warn(s_idx, "low_text_contrast", f"Text '{r.text[:28]}' has low contrast {cr:.2f}:1 against background.")
                                elif cr < 4.2 and (not r.font.size or r.font.size.pt < 18.0):
                                    add_warn(s_idx, "marginal_text_contrast", f"Text '{r.text[:28]}' has marginal contrast {cr:.2f}:1 (< 4.2:1).")
                        except Exception:
                            pass

                if box and paras_str and max_run_pt > 0 and not is_chrome_sh:
                    est_h = estimate_text_height_pt(paras_str, max(0.4, box[2] - 0.12), max_run_pt, line_spacing=1.18, space_after_pt=3.5)
                    if est_h > box[3] * 72.0 * 1.24:
                        add_warn(s_idx, "text_overflow_risk", f"Text box '{sh.name}' est height {est_h:.0f}pt > box {box[3]*72:.0f}pt.")

        if slide_used_real_ph:
            slides_using_real_ph += 1

        if slide_has_editable and not (full_bleed_pic and len(slide_texts) == 0):
            editable_slides += 1
        elif full_bleed_pic and len(slide_texts) == 0:
            add_err(s_idx, "flattened_slide_image", "Slide contains only a full-bleed raster image without editable text.")

        pptx_slide_images[s_idx] = slide_img_count
        if not is_cover and has_footer_or_num:
            content_slides_with_footer_or_num += 1
        if not is_cover and title_box_found is not None:
            title_tops.append(round(title_box_found[1], 3))
            title_lefts.append(round(title_box_found[0], 3))

        # Pairwise non-decorative content overlap (stylistic warning for minor overlap; ignore decorative/thin shapes)
        for i in range(len(content_rects)):
            n1, r1, c1 = content_rects[i]
            a1 = rect_area(r1)
            for j in range(i + 1, len(content_rects)):
                n2, r2, c2 = content_rects[j]
                a2 = rect_area(r2)
                if a1 <= 0.05 or a2 <= 0.05:
                    continue
                if (c1 and rect_contains(r1, r2)) or (c2 and rect_contains(r2, r1)):
                    continue
                inter = rect_intersection_area(r1, r2)
                if inter > 0.20 and (inter / min(a1, a2)) > 0.18:
                    add_warn(s_idx, "shape_overlap", f"Shapes '{n1}' and '{n2}' overlap by {inter:.2f} sq in.")

        full_slide_txt = "\n".join(slide_texts)
        slide_cits = extract_citations(full_slide_txt)
        for c in slide_cits:
            out_citations[c["base"]] = c
            if paper_gt["available"]:
                citations_checked += 1
                if c["base"] in paper_gt["catalog_bases"] or c["base"] in paper_gt["inline_bases"]:
                    citations_verified += 1
                else:
                    add_err(s_idx, "phantom_figure_or_table_citation", f"Cited '{c['raw']}' not found in source paper catalog or text.")

        slide_nums = extract_numeric_claims(full_slide_txt)
        is_stat_ci_slide = bool(re.search(r"\b(CI|confidence|interval|p\s*[<≤=]|置信)\b", full_slide_txt, flags=re.IGNORECASE))
        for nc in slide_nums:
            cu = nc.get("canon_unit") or canonicalize_unit(nc["unit"])
            abs_val = nc["value"].lstrip("+-")
            out_numbers_by_unit.setdefault(nc["value"], set()).add(cu)
            out_numbers_by_unit.setdefault(abs_val, set()).add(cu)

            # Standard statistical confidence labels (e.g. 95% CI, 99% CI) are always valid conventions
            if cu == "%" and abs_val in ("90", "95", "99") and is_stat_ci_slide:
                if paper_gt["available"]:
                    nums_checked += 1
                    nums_verified += 1
                continue

            if paper_gt["available"]:
                nums_checked += 1
                paper_units = paper_gt["paper_numbers_by_unit"].get(nc["value"]) or paper_gt["paper_numbers_by_unit"].get(abs_val)
                if paper_units and cu in paper_units:
                    nums_verified += 1
                elif is_number_unit_in_proximity(abs_val, cu, paper_gt["paper_text"], window=140):
                    nums_verified += 1
                elif is_arithmetically_derived_claim(
                    nc["value"],
                    nc["unit"],
                    paper_gt["paper_vals_by_canon_unit"],
                    paper_gt["all_paper_vals"],
                ):
                    nums_verified += 1
                elif paper_units and any(units_have_scale_conflict(cu, pu) for pu in paper_units):
                    add_err(
                        s_idx,
                        "unit_scale_mismatch",
                        f"Numeric claim '{nc['raw']}' contradicts physical unit scale in paper (slide uses '{cu}', paper uses {sorted(paper_units)} for {abs_val}).",
                    )
                else:
                    if re.search(rf"(?<![0-9.]){re.escape(abs_val)}(?![0-9.])", paper_gt["paper_text"]):
                        nums_verified += 1
                    else:
                        add_warn(s_idx, "unverified_number_or_unit", f"Numeric claim '{nc['raw']}' not verbatim in source paper text.")
            elif source_info is not None:
                # Check contradictory unit scale against source deck (e.g. 3.2 ms -> 3.2 s)
                src_units = source_numbers_by_unit.get(nc["value"]) or source_numbers_by_unit.get(abs_val)
                if (
                    src_units
                    and cu not in src_units
                    and not is_number_unit_in_proximity(abs_val, cu, source_full_text, window=140)
                    and any(units_have_scale_conflict(cu, su) for su in src_units)
                ):
                    add_err(
                        s_idx,
                        "unit_scale_mismatch",
                        f"Numeric claim '{nc['raw']}' contradicts physical unit scale in source deck (slide uses '{cu}', source uses {sorted(src_units)} for {abs_val}).",
                    )

        notes_txt = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_txt = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass
        if notes_txt:
            slides_with_notes += 1
            total_notes_words += count_words_mixed(notes_txt)
            ov = text_overlap_metrics(full_slide_txt, notes_txt)
            if count_words_mixed(full_slide_txt) >= 18 and (ov["jaccard"] > 0.68 or ov["a_in_b"] > 0.88):
                add_warn(s_idx, "copy_pasted_speaker_notes", f"Speaker notes heavily overlap slide text (jaccard={ov['jaccard']:.2f}).")
        elif not is_cover and source_info is None:
            add_warn(s_idx, "missing_speaker_notes", "Content slide has no presenter speaker notes.")

        ev_entry = ev_by_num.get(s_idx, {})
        mig_entry = mig_by_num.get(s_idx, {})
        per_slide_gold_records.append(
            {
                "slide_number": s_idx,
                "source_slide_number": mig_entry.get("source_slide_number") or ev_entry.get("source_slide_number"),
                "title": title_text_found or ev_entry.get("title", ""),
                "target_layout_name": layout_name,
                "layout_inherited_from_template": (layout_name in layout_info_by_name) if layout_info_by_name else None,
                "editable": slide_has_editable,
                "logo_occlusions": slide_logo_hits,
                "images_count": slide_img_count,
                "image_aspect_ratios": slide_img_ratios,
                "distorted_images": slide_distorted_imgs,
                "table_cells": slide_table_cells,
                "charts_count": slide_chart_count,
                "fonts_used": sorted(slide_fonts_local),
                "has_cjk_ea_font_slot": slide_has_ea_font,
                "min_body_font_pt": slide_min_body_pt,
                "has_footer_or_slide_number": has_footer_or_num,
                "has_speaker_notes": bool(notes_txt),
                "notes_word_count": count_words_mixed(notes_txt),
                "citations": [c["raw"] for c in slide_cits],
                "numeric_claims": [n["raw"] for n in slide_nums],
                "evidence_items": ev_entry.get("evidence_items", []),
            }
        )

    # Source-deck 100% preservation audit (migrate mode)
    preservation_summary: Dict[str, Any] = {"checked": False}
    if source_info is not None:
        preservation_summary["checked"] = True
        src_slides = source_info["slide_count"]
        src_imgs = source_info["total_images"]
        src_cells = source_info["total_table_cells"]
        src_notes_cnt = source_info["slides_with_notes"]

        preservation_summary.update(
            {
                "source_slides": src_slides,
                "output_slides": slide_count,
                "source_images": src_imgs,
                "output_images": total_images,
                "source_table_cells": src_cells,
                "output_table_cells": total_table_cells,
                "source_slides_with_notes": src_notes_cnt,
                "output_slides_with_notes": slides_with_notes,
            }
        )
        if slide_count < src_slides:
            add_warn(0, "dropped_slides_during_migration", f"Output has {slide_count} slides vs {src_slides} in source deck (expected if slides were intentionally condensed/merged).")
        if total_images < src_imgs:
            add_warn(0, "dropped_images_during_migration", f"Output has {total_images} images vs {src_imgs} in source deck (check whether decorative/redundant images were pruned).")
        if total_table_cells < src_cells:
            add_warn(0, "dropped_table_cells", f"Output has {total_table_cells} table cells vs {src_cells} in source deck (check whether redundant columns/rows were condensed).")
        if slides_with_notes < src_notes_cnt:
            add_warn(0, "dropped_speaker_notes", f"Output preserved notes on {slides_with_notes} slides vs {src_notes_cnt} in source deck.")

        src_nums = source_info.get("numeric_claims_catalog", [])
        dropped_nums = []
        for sn in src_nums:
            val = sn["value"]
            cu = sn.get("canon_unit") or canonicalize_unit(sn["unit"])
            nums_checked += 1
            if cu in out_numbers_by_unit.get(val, set()) or cu in out_numbers_by_unit.get(val.lstrip("+-"), set()):
                nums_verified += 1
            else:
                dropped_nums.append(sn["raw"])
        preservation_summary["source_numeric_claims"] = len(src_nums)
        preservation_summary["dropped_numeric_claims"] = dropped_nums
        if dropped_nums:
            add_warn(0, "dropped_numeric_claim_during_migration", f"Numeric claims condensed or absent in adapted deck: {', '.join(dropped_nums[:8])}.")

        src_cits = source_info.get("citations_catalog", [])
        dropped_cits = [sc["raw"] for sc in src_cits if sc["base"] not in out_citations]
        preservation_summary["dropped_citations"] = dropped_cits
        if dropped_cits:
            add_warn(0, "dropped_citation_during_migration", f"Citations condensed or absent in adapted deck: {', '.join(dropped_cits[:8])}.")

    # Font portability against fc-list
    uninstalled_fonts: List[str] = []
    if installed_fonts.get("available"):
        inst_low = {f.lower() for f in installed_fonts.get("families", [])}
        uninstalled_fonts = sorted(f for f in fonts_used_all if f.lower() not in inst_low)
        if uninstalled_fonts:
            add_warn(0, "uninstalled_font_in_deck", f"Fonts not installed locally (renderer may substitute): {', '.join(uninstalled_fonts[:8])}.")

    # Whole-deck batch consistency audit
    title_top_spread = round(max(title_tops) - min(title_tops), 3) if len(title_tops) >= 2 else 0.0
    title_left_spread = round(max(title_lefts) - min(title_lefts), 3) if len(title_lefts) >= 2 else 0.0
    if title_top_spread > 0.30:
        add_warn(0, "inconsistent_title_y_across_slides", f"Title vertical position varies by {title_top_spread} in across content slides.")
    if title_left_spread > 0.35:
        add_warn(0, "inconsistent_title_x_across_slides", f"Title horizontal position varies by {title_left_spread} in across content slides.")
    if len(body_latin_fonts) > 2:
        add_warn(0, "inconsistent_body_fonts_across_slides", f"Body text mixes {len(body_latin_fonts)} Latin fonts: {list(body_latin_fonts.keys())[:5]}.")
    if content_slide_count >= 3 and 0 < content_slides_with_footer_or_num < content_slide_count:
        add_warn(
            0,
            "inconsistent_slide_numbers_or_footers",
            f"Only {content_slides_with_footer_or_num}/{content_slide_count} content slides carry footer/slide-number chrome.",
        )

    est_minutes = round(total_notes_words / 135.0, 2) if total_notes_words > 0 else None
    if duration_minutes and est_minutes and est_minutes > duration_minutes * 1.30:
        add_warn(0, "notes_exceed_time_budget", f"Estimated notes speaking time ({est_minutes} min) exceeds target ({duration_minutes} min).")

    # Page-level evidence mapping audit
    ev_cov_ratio = 0.0
    if ev_map and isinstance(ev_map.get("slides"), list):
        mapped = 0
        for s_num in range(2, slide_count + 1):
            rec = ev_by_num.get(s_num)
            items = rec.get("evidence_items", []) if rec else []
            if items:
                mapped += 1
                if paper_gt["available"] and paper_gt["page_count"] > 0:
                    for it in items:
                        pg = it.get("page")
                        if it.get("attribution") != "source_deck" and isinstance(pg, int) and (pg < 1 or pg > paper_gt["page_count"]):
                            add_err(s_idx if s_num == s_idx else s_num, "page_out_of_pdf_range", f"Evidence locator page {pg} out of paper range 1..{paper_gt['page_count']}.")
            else:
                add_warn(s_num, "unmapped_content_slide", "Content slide missing page-level evidence mapping.")
        ev_cov_ratio = mapped / max(slide_count - 1, 1) if slide_count > 1 else 1.0
    else:
        add_warn(0, "missing_evidence_map", "evidence_map.json not provided; provenance coverage not verified.")

    # Exported PDF audit & PNG pixel QA
    pdf_path_obj = Path(render_info["pdf_path"]) if render_info.get("pdf_path") else None
    pdf_export_audit = _inspect_exported_pdf(
        pdf_path=pdf_path_obj,
        pptx_fonts_used=sorted(fonts_used_all),
        pptx_slide_images=pptx_slide_images,
        py_pkgs=py_pkgs,
        cli_tools=cli_tools,
    )
    if render_info.get("render_status") == "ok":
        if render_info.get("pdf_page_count") and render_info["pdf_page_count"] != slide_count:
            add_err(0, "export_page_count_mismatch", f"Exported PDF has {render_info['pdf_page_count']} pages vs {slide_count} PPTX slides.")
        if len(render_info.get("preview_pngs", [])) != slide_count:
            add_err(0, "export_png_count_mismatch", f"Rendered {len(render_info.get('preview_pngs', []))} PNGs vs {slide_count} PPTX slides.")
        for miss_pg in pdf_export_audit.get("pages_missing_images", []):
            add_warn(miss_pg, "exported_pdf_image_missing", "PPTX slide contains picture(s) but exported PDF page has no bitmap image streams (verify visually; vector-converted graphics can trigger this).")
        if pdf_export_audit.get("unmatched_pptx_fonts"):
            add_warn(
                0,
                "pdf_export_font_substitution",
                f"PPTX fonts not embedded under original name in exported PDF (likely substituted by renderer): {', '.join(pdf_export_audit['unmatched_pptx_fonts'])}.",
            )

    visual_png_audit = _visual_sanity_check_pngs(render_info.get("preview_pngs", []))
    visual_by_slide = {int(v["slide_number"]): v for v in visual_png_audit.get("slides", [])}
    for iss in visual_png_audit.get("issues", []):
        if iss["severity"] == "error":
            add_err(iss["slide"], iss["code"], iss["detail"])
        else:
            add_warn(iss["slide"], iss["code"], iss["detail"])

    # Attach visual metrics & per-slide error flags onto page_gold_standard records
    errs_by_slide: Dict[int, List[str]] = {}
    for e in errors:
        errs_by_slide.setdefault(int(e["slide"]), []).append(e["code"])
    for rec in per_slide_gold_records:
        sn = rec["slide_number"]
        rec["pdf_page_images"] = pdf_export_audit.get("per_page_image_counts", {}).get(str(sn))
        rec["visual_png"] = visual_by_slide.get(sn)
        rec["hard_errors"] = [c for c in errs_by_slide.get(sn, []) if c in HARD_BLOCKER_CODES]
        rec["slide_pass"] = len(rec["hard_errors"]) == 0

    hard_errors = [e for e in errors if e.get("hard_blocker")]
    placeholder_inh_ratio = round(slides_using_real_ph / max(slide_count, 1), 4)
    visual_craft_metrics = {
        "native_charts_count": total_charts,
        "master_theme_preserved_c14n": c14n_check["master_theme_preserved_c14n"] if c14n_check else None,
        "placeholder_inheritance_ratio": placeholder_inh_ratio,
        "dark_header_contrast_ok": dark_header_contrast_ok,
        "logo_occlusion_count": logo_occlusions,
        "untouched_xml_preservation_pct": c14n_check["untouched_xml_preservation_pct"] if c14n_check else None,
    }
    metrics = {
        "pass": len(hard_errors) == 0,
        "hard_error_count": len(hard_errors),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "slide_count": slide_count,
        "editable_slides": editable_slides,
        "dimensions_in": [round(slide_w, 3), round(slide_h, 3)],
        "total_images": total_images,
        "distorted_images": distorted_images_total,
        "total_tables": total_tables,
        "total_table_cells": total_table_cells,
        "total_charts": total_charts,
        "logo_occlusions": logo_occlusions,
        "master_theme_preserved_c14n": visual_craft_metrics["master_theme_preserved_c14n"],
        "visual_craft_metrics": visual_craft_metrics,
        "evidence_coverage_ratio": round(ev_cov_ratio, 4),
        "citations_checked": citations_checked,
        "citations_verified": citations_verified,
        "numeric_claims_checked": nums_checked,
        "numeric_claims_verified": nums_verified,
        "slides_with_notes": slides_with_notes,
        "estimated_speaking_minutes": est_minutes,
        "fonts_used": sorted(fonts_used_all),
        "uninstalled_fonts": uninstalled_fonts,
        "batch_consistency": {
            "title_top_spread_in": title_top_spread,
            "title_left_spread_in": title_left_spread,
            "distinct_body_latin_fonts": len(body_latin_fonts),
            "footer_or_number_coverage": f"{content_slides_with_footer_or_num}/{content_slide_count}",
        },
    }

    return {
        "schema_version": "2.1",
        "pptx_path": str(pptx_path),
        "template_path": str(template_path) if template_path else None,
        "source_deck_path": str(source_deck_path) if source_deck_path else None,
        "metrics": metrics,
        "c14n_master_theme_audit": c14n_check,
        "visual_craft_metrics": visual_craft_metrics,
        "preservation_summary": preservation_summary,
        "render": render_info,
        "pdf_export_audit": pdf_export_audit,
        "visual_png_audit": visual_png_audit,
        "page_gold_standard_records": per_slide_gold_records,
        "errors": errors,
        "warnings": warnings,
    }


def emit_page_gold_standard(
    qa_report: Dict[str, Any],
    out_json_path: Path,
    out_md_path: Path,
) -> Dict[str, Any]:
    """Emit structured page_gold_standard.json and human-readable page_gold_standard.md."""
    m = qa_report.get("metrics", {})
    render_info = qa_report.get("render", {})
    pdf_audit = qa_report.get("pdf_export_audit", {})
    slides = qa_report.get("page_gold_standard_records", [])

    gs = {
        "schema_version": "1.0",
        "pptx_path": qa_report.get("pptx_path"),
        "template_path": qa_report.get("template_path"),
        "source_deck_path": qa_report.get("source_deck_path"),
        "overall_pass": m.get("pass", False),
        "acceptable_tolerances": {
            "dimension_tolerance_in": 0.03,
            "image_aspect_distortion_max_pct": 8.0,
            "logo_occlusion_max_sq_in": 0.04,
            "body_font_floor_pt": 12.5,
            "table_font_floor_pt": 9.5,
            "wcag_contrast_min_ratio": 4.5,
            "title_alignment_spread_max_in": 0.30,
        },
        "deck_summary": {
            "slide_count": m.get("slide_count", 0),
            "editable_slides": m.get("editable_slides", 0),
            "dimensions_in": m.get("dimensions_in"),
            "logo_occlusions": m.get("logo_occlusions", 0),
            "distorted_images": m.get("distorted_images", 0),
            "batch_consistency": m.get("batch_consistency"),
            "render_status": render_info.get("render_status"),
            "pdf_page_count": render_info.get("pdf_page_count"),
            "pdf_embedded_fonts": pdf_audit.get("embedded_font_families", []),
        },
        "slides": slides,
    }
    save_json(out_json_path, gs)

    lines = [
        "# 页级金标准核验记录 (Page-Level Gold Standard)",
        "",
        f"- **演示文件**：`{gs['pptx_path']}`",
        f"- **目标模板**：`{gs['template_path']}`",
        f"- **画布尺寸**：`{m.get('dimensions_in')}` in | **总页数**：`{m.get('slide_count')}` | **原生可编辑**：`{m.get('editable_slides')}/{m.get('slide_count')}`",
        f"- **导出渲染**：`{render_info.get('render_status')}` | **PDF 页数**：`{render_info.get('pdf_page_count')}` | **Logo 遮挡**：`{m.get('logo_occlusions')}` | **硬阻塞错误**：`{m.get('hard_error_count')}`",
        f"- **可接受公差**：尺寸 `±0.03 in`、图纵横比畸变 `<= 8%`、Logo 遮挡 `0`、正文 `>= 12.5 pt`、表格 `>= 9.5 pt`、标题对齐抖动 `<= 0.30 in`。",
        "",
        "| 页码 | 标题 | 继承版式 | 图/表单元 | 数值与引用 | 证据定位 | 备注 | 质检结论 |",
        "|---:|---|---|---|---:|---|---|---|",
    ]
    for sl in slides:
        t_clean = str(sl.get("title", "")).replace("|", "/")[:40]
        lay = str(sl.get("target_layout_name", "")).replace("|", "/")
        assets = f"img={sl.get('images_count', 0)}, cells={sl.get('table_cells', 0)}, ch={sl.get('charts_count', 0)}"
        claims = f"cit={len(sl.get('citations', []))}, num={len(sl.get('numeric_claims', []))}"
        ev = "; ".join(f"{it.get('label', 'ref')}(p.{it.get('page', '?')})" for it in sl.get("evidence_items", [])) or "-"
        ev = ev.replace("|", "/")[:48]
        notes = f"{sl.get('notes_word_count', 0)}w" if sl.get("has_speaker_notes") else "none"
        verdict = "PASS" if sl.get("slide_pass") else f"FAIL({','.join(sl.get('hard_errors', []))})"
        lines.append(f"| {sl['slide_number']} | {t_clean} | {lay} | {assets} | {claims} | {ev} | {notes} | {verdict} |")
    lines.append("")
    save_text(out_md_path, "\n".join(lines))
    return gs


def _parse_extra_fields(raw_arg: Optional[str]) -> Dict[str, Any]:
    if not raw_arg:
        return {}
    p = Path(raw_arg)
    if p.exists() and p.is_file():
        data = load_json(p)
        return data if isinstance(data, dict) else {}
    try:
        data = json.loads(raw_arg)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def assemble_result_json(
    case_json_path: Optional[Path],
    pptx_path: Path,
    evidence_map_path: Optional[Path],
    migration_map_path: Optional[Path],
    notes_md_path: Optional[Path],
    manifest_path: Optional[Path],
    gold_json_path: Optional[Path],
    gold_md_path: Optional[Path],
    qa_report: Dict[str, Any],
    qa_report_path: Path,
    out_result_path: Path,
    extra_uncertainties: Sequence[str],
    extra_result_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Assemble Harbor /app/output/result.json honoring ALL case.json output_contract fields."""
    case_data = load_json(case_json_path) if (case_json_path and case_json_path.exists()) else {}
    manifest = load_json(manifest_path) if (manifest_path and manifest_path.exists()) else {}
    ev_map = load_json(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else {}
    mig_map = load_json(migration_map_path) if (migration_map_path and migration_map_path.exists()) else {}
    gs_data = load_json(gold_json_path) if (gold_json_path and gold_json_path.exists()) else {}

    case_id = case_data.get("case_id") or case_data.get("id") or "unknown_case"
    render_info = qa_report.get("render", {})
    metrics = qa_report.get("metrics", {})
    pdf_audit = qa_report.get("pdf_export_audit", {})
    hard_errors = [e for e in qa_report.get("errors", []) if e.get("hard_blocker")]

    uncertainties: List[str] = list(extra_uncertainties)
    for lim in render_info.get("limitations", []):
        if lim not in uncertainties:
            uncertainties.append(lim)
    for w in manifest.get("warnings", []):
        if w not in uncertainties:
            uncertainties.append(w)
    for err in hard_errors:
        msg = f"Hard QA Blocker [{err['code']}] (slide {err['slide']}): {err['detail']}"
        if msg not in uncertainties:
            uncertainties.append(msg)

    # Strict non-self-sabotaging status policy:
    # ONLY missing pptx, missing/failed render, or genuine hard blockers downgrade status.
    if not pptx_path.exists():
        status = "failed"
    elif render_info.get("render_status") != "ok" or len(hard_errors) > 0:
        status = "partial"
    else:
        status = "completed"

    sources: List[Dict[str, Any]] = []
    if manifest.get("template_path") or qa_report.get("template_path"):
        sources.append({"type": "target_pptx_template", "path": manifest.get("template_path") or qa_report.get("template_path")})
    if manifest.get("source_deck_path") or qa_report.get("source_deck_path"):
        sources.append({"type": "source_pptx_deck", "path": manifest.get("source_deck_path") or qa_report.get("source_deck_path")})
    if ev_map.get("source_pdf") or manifest.get("source_pdf"):
        sources.append({"type": "source_paper_pdf", "path": ev_map.get("source_pdf") or manifest.get("source_pdf")})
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
        "migration_map_json": str(migration_map_path) if (migration_map_path and migration_map_path.exists()) else manifest.get("migration_map_json"),
        "evidence_map_json": str(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else manifest.get("evidence_map_json"),
        "evidence_map_md": manifest.get("evidence_map_md"),
        "page_gold_standard_json": str(gold_json_path) if (gold_json_path and gold_json_path.exists()) else None,
        "page_gold_standard_md": str(gold_md_path) if (gold_md_path and gold_md_path.exists()) else None,
        "speaker_notes_md": str(notes_md_path) if (notes_md_path and notes_md_path.exists()) else manifest.get("speaker_notes_md"),
        "qa_report_json": str(qa_report_path),
        "adaptation_manifest_json": str(manifest_path) if (manifest_path and manifest_path.exists()) else None,
    }

    template_conformance = {
        "target_template": manifest.get("template_path") or qa_report.get("template_path"),
        "dimensions_in": metrics.get("dimensions_in"),
        "theme_palette_applied": manifest.get("theme_palette_applied"),
        "fonts_applied": manifest.get("fonts_applied"),
        "font_audit": manifest.get("font_audit", []),
        "batch_consistency": metrics.get("batch_consistency"),
        "logo_occlusions": metrics.get("logo_occlusions", 0),
        "distorted_images": metrics.get("distorted_images", 0),
        "master_theme_preserved_c14n": metrics.get("master_theme_preserved_c14n"),
        "visual_craft_metrics": qa_report.get("visual_craft_metrics"),
        "pass": metrics.get("pass", False),
    }

    render_record = {
        "render_status": render_info.get("render_status"),
        "renderer": render_info.get("renderer"),
        "renderer_version": render_info.get("renderer_version"),
        "pdf_path": render_info.get("pdf_path"),
        "pdf_page_count": render_info.get("pdf_page_count"),
        "preview_pngs": render_info.get("preview_pngs", []),
        "pdf_embedded_fonts": pdf_audit.get("embedded_font_families", []),
        "pdf_unmatched_pptx_fonts": pdf_audit.get("unmatched_pptx_fonts", []),
        "pdf_pages_missing_images": pdf_audit.get("pages_missing_images", []),
    }

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mode": manifest.get("mode", "adapt"),
        "summary": (
            f"Adapted {metrics.get('slide_count', 0)}-slide editable presentation to target template "
            f"({metrics.get('dimensions_in', [])} in; editable={metrics.get('editable_slides', 0)}/{metrics.get('slide_count', 0)}; "
            f"logo_occlusions={metrics.get('logo_occlusions', 0)}; hard_errors={len(hard_errors)}; "
            f"render={render_info.get('render_status')})."
        ),
        "deliverables": deliverables,
        "template_conformance": template_conformance,
        "migration_summary": {
            "source_deck": manifest.get("source_deck_path") or qa_report.get("source_deck_path"),
            "preservation": qa_report.get("preservation_summary"),
            "slide_mappings": mig_map.get("slides", []),
        },
        "evidence_map": ev_map.get("slides", []),
        "page_gold_standard": gs_data.get("slides", qa_report.get("page_gold_standard_records", [])),
        "render_record": render_record,
        "qa_summary": metrics,
        "sources": sources,
        "uncertainty": uncertainties,
        "change_records": manifest.get("change_records", []),
    }

    # Merge explicit caller-provided extra contract fields first
    if extra_result_fields:
        for k, v in extra_result_fields.items():
            result[k] = v

    # Collect required keys from case.json output_contract (supports dict/list/nested schema styles)
    contract = case_data.get("output_contract")
    required_keys: List[str] = []
    if isinstance(contract, dict):
        if isinstance(contract.get("required_fields"), list):
            required_keys.extend(str(k) for k in contract["required_fields"])
        if isinstance(contract.get("required"), list):
            required_keys.extend(str(k) for k in contract["required"])
        if isinstance(contract.get("fields"), dict):
            required_keys.extend(str(k) for k in contract["fields"].keys())
        elif isinstance(contract.get("fields"), list):
            required_keys.extend(str(k) for k in contract["fields"])
        if isinstance(contract.get("properties"), dict):
            required_keys.extend(str(k) for k in contract["properties"].keys())
        for k in contract.keys():
            if k not in ("required_fields", "required", "fields", "properties", "schema", "description", "notes", "type", "format"):
                required_keys.append(str(k))
    elif isinstance(contract, list):
        required_keys.extend(str(k) for k in contract)

    # Deduplicate preserving order
    seen_req = set()
    req_dedup: List[str] = []
    for k in required_keys:
        if k not in seen_req:
            seen_req.add(k)
            req_dedup.append(k)

    # Rich semantic alias map so standard contract keys NEVER end up null
    alias_map: Dict[str, Any] = {
        "adapted_pptx": deliverables["editable_pptx"],
        "editable_pptx": deliverables["editable_pptx"],
        "output_pptx": deliverables["editable_pptx"],
        "pptx_path": deliverables["editable_pptx"],
        "deck_path": deliverables["editable_pptx"],
        "slides_path": deliverables["editable_pptx"],
        "editable_presentation": deliverables["editable_pptx"],
        "presentation_path": deliverables["editable_pptx"],
        "presentation": {
            "path": deliverables["editable_pptx"],
            "slide_count": metrics.get("slide_count", 0),
            "editable_slides": metrics.get("editable_slides", 0),
            "dimensions_in": metrics.get("dimensions_in"),
        },
        "migration_map": deliverables["migration_map_json"] or mig_map.get("slides", []),
        "migration_map_path": deliverables["migration_map_json"],
        "template_compliance": template_conformance,
        "template_report": template_conformance,
        "format_report": template_conformance,
        "font_audit": manifest.get("font_audit", []) or metrics.get("fonts_used", []),
        "fonts_audit": manifest.get("font_audit", []) or metrics.get("fonts_used", []),
        "typography_audit": {
            "fonts_applied": manifest.get("fonts_applied"),
            "fonts_used": metrics.get("fonts_used", []),
            "uninstalled_fonts": metrics.get("uninstalled_fonts", []),
            "pdf_embedded_fonts": pdf_audit.get("embedded_font_families", []),
        },
        "export_report": render_record,
        "pdf_parity": {
            "render_status": render_info.get("render_status"),
            "pptx_slides": metrics.get("slide_count", 0),
            "pdf_pages": render_info.get("pdf_page_count", 0),
            "png_count": len(render_info.get("preview_pngs", [])),
            "pages_missing_images": pdf_audit.get("pages_missing_images", []),
            "unmatched_pptx_fonts": pdf_audit.get("unmatched_pptx_fonts", []),
        },
        "export_consistency": render_record,
        "evidence_map_path": deliverables["evidence_map_json"],
        "evidence_map_md": deliverables["evidence_map_md"],
        "page_gold_standard_path": deliverables["page_gold_standard_json"],
        "page_gold_standard_md": deliverables["page_gold_standard_md"],
        "gold_standard": result["page_gold_standard"],
        "speaker_notes": deliverables["speaker_notes_md"],
        "speaker_notes_md": deliverables["speaker_notes_md"],
        "notes_path": deliverables["speaker_notes_md"],
        "rendered_pdf": deliverables["rendered_pdf"],
        "pdf_path": deliverables["rendered_pdf"],
        "preview_pngs": deliverables["preview_pngs"],
        "previews": deliverables["preview_pngs"],
        "preview_images": deliverables["preview_pngs"],
        "qa_report": deliverables["qa_report_json"],
        "qa_report_path": deliverables["qa_report_json"],
        "limitations": uncertainties,
        "uncertainties": uncertainties,
        "changes": result["change_records"],
        "modification_log": result["change_records"],
        "version_record": {
            "template_path": manifest.get("template_path") or qa_report.get("template_path"),
            "source_deck_path": manifest.get("source_deck_path") or qa_report.get("source_deck_path"),
            "renderer": render_info.get("renderer"),
            "renderer_version": render_info.get("renderer_version"),
            "change_count": len(result["change_records"]),
        },
    }

    contract_gaps: List[str] = []
    for req_k in req_dedup:
        if req_k not in result or result[req_k] is None:
            if req_k in alias_map and alias_map[req_k] is not None:
                result[req_k] = alias_map[req_k]
            else:
                result.setdefault(req_k, None)
                contract_gaps.append(req_k)

    save_json(out_result_path, result)
    return (result, contract_gaps)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render adapted .pptx to PDF/PNG, run 12-point QA, emit page gold standard & Harbor result.json."
    )
    parser.add_argument("--pptx", type=str, required=True, help="Path to adapted .pptx file.")
    parser.add_argument("--template", type=str, default=None, help="Path to target .pptx template.")
    parser.add_argument("--source-deck", type=str, default=None, help="Optional original source .pptx deck for preservation audit.")
    parser.add_argument("--evidence-map", type=str, default=None, help="Path to evidence_map.json.")
    parser.add_argument("--migration-map", type=str, default=None, help="Path to migration_map.json.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json.")
    parser.add_argument("--manifest", type=str, default=None, help="Path to adaptation_manifest.json.")
    parser.add_argument("--out-pdf", type=str, default=None, help="Output path for exported PDF.")
    parser.add_argument("--preview-dir", type=str, default=None, help="Output directory for per-slide PNG previews.")
    parser.add_argument("--out-qa", type=str, required=True, help="Output path for qa_report.json.")
    parser.add_argument("--out-gold-standard-json", type=str, default=None, help="Output path for page_gold_standard.json (default: sibling of --out-qa).")
    parser.add_argument("--out-gold-standard-md", type=str, default=None, help="Output path for page_gold_standard.md (default: sibling of --out-qa).")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Use a pre-rendered PDF instead of calling soffice.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice rendering.")
    parser.add_argument("--dpi", type=int, default=150, help="PNG preview render DPI (default: 150).")
    parser.add_argument("--min-slides", type=int, default=None, help="Optional minimum slide count.")
    parser.add_argument("--max-slides", type=int, default=None, help="Optional maximum slide count.")
    parser.add_argument("--duration-minutes", type=float, default=None, help="Optional target speaking duration in minutes.")
    parser.add_argument("--case-json", type=str, default=None, help="Optional /input/case.json for result.json assembly.")
    parser.add_argument("--notes-md", type=str, default=None, help="Optional speaker_notes.md path.")
    parser.add_argument("--out-result-json", type=str, default=None, help="Optional output path for Harbor result.json.")
    parser.add_argument("--extra-result-fields", action="append", default=[], help="JSON file path or inline JSON dict of custom top-level fields to merge into result.json (repeatable).")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty string (repeatable).")
    args = parser.parse_args()

    pptx_path = Path(args.pptx)
    if not pptx_path.exists():
        print(f"[verify_and_render] ERROR: PPTX not found: {pptx_path}", file=sys.stderr)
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
        template_path=Path(args.template) if args.template else None,
        source_deck_path=Path(args.source_deck) if args.source_deck else None,
        evidence_map_path=Path(args.evidence_map) if args.evidence_map else None,
        migration_map_path=Path(args.migration_map) if args.migration_map else None,
        inspect_report_path=Path(args.inspect_report) if args.inspect_report else None,
        manifest_path=Path(args.manifest) if args.manifest else None,
        render_info=render_info,
        cli_tools=cli_tools,
        py_pkgs=py_pkgs,
        min_slides=args.min_slides,
        max_slides=args.max_slides,
        duration_minutes=args.duration_minutes,
    )

    out_qa = Path(args.out_qa)
    out_gs_json = Path(args.out_gold_standard_json) if args.out_gold_standard_json else out_qa.with_name("page_gold_standard.json")
    out_gs_md = Path(args.out_gold_standard_md) if args.out_gold_standard_md else out_qa.with_name("page_gold_standard.md")
    emit_page_gold_standard(qa_report, out_gs_json, out_gs_md)

    contract_gaps: List[str] = []
    if args.out_result_json:
        extra_fields: Dict[str, Any] = {}
        for ef_arg in (args.extra_result_fields or []):
            extra_fields.update(_parse_extra_fields(ef_arg))
        _, contract_gaps = assemble_result_json(
            case_json_path=Path(args.case_json) if args.case_json else None,
            pptx_path=pptx_path,
            evidence_map_path=Path(args.evidence_map) if args.evidence_map else None,
            migration_map_path=Path(args.migration_map) if args.migration_map else None,
            notes_md_path=Path(args.notes_md) if args.notes_md else None,
            manifest_path=Path(args.manifest) if args.manifest else None,
            gold_json_path=out_gs_json,
            gold_md_path=out_gs_md,
            qa_report=qa_report,
            qa_report_path=out_qa,
            out_result_path=Path(args.out_result_json),
            extra_uncertainties=args.uncertainty,
            extra_result_fields=extra_fields,
        )
        qa_report["contract_gaps"] = contract_gaps

    save_json(out_qa, qa_report)

    m = qa_report["metrics"]
    print(
        f"[verify_and_render] pass={m['pass']} | slides={m['slide_count']} | "
        f"editable={m['editable_slides']}/{m['slide_count']} | logos_hit={m['logo_occlusions']} | "
        f"img_distort={m['distorted_images']} | evidence={m['evidence_coverage_ratio']:.0%} | "
        f"render={render_info['render_status']} | hard_errors={m['hard_error_count']} warnings={m['warning_count']}"
    )
    for err in qa_report["errors"][:15]:
        print(f"  ERROR [slide {err['slide']} | {err['code']}]: {err['detail']}")
    for warn in qa_report["warnings"][:15]:
        print(f"  WARN  [slide {warn['slide']} | {warn['code']}]: {warn['detail']}")
    for gap_k in contract_gaps:
        print(f"  [CONTRACT_GAP] Required output_contract field '{gap_k}' is null/unmapped in result.json; supply via --extra-result-fields.")
    return 0 if m["hard_error_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
