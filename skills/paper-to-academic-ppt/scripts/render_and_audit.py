#!/usr/bin/env python3
"""Render editable .pptx to PDF/PNG previews and run a 10-point QA audit.

Also optionally assembles/validates Harbor /app/output/result.json with all
required output_contract fields, case_id, honest status, sources, uncertainty,
and change_records.
"""

from __future__ import annotations

import argparse
import io
import math
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    estimate_text_height_pt,
    extract_citations,
    extract_numeric_claims,
    import_pymupdf,
    load_json,
    load_presentation_safe,
    normalize_unit,
    save_json,
    save_text,
    text_overlap_metrics,
    unit_aliases,
)

EMU_PER_IN = 914400.0
EMU_PER_PT = 12700.0

# Strict non-letter boundary placeholder token regex: catches TODO/TBD/FIXME/XXX without false-triggering on
# scientific words such as 'ectodomain', 'cytodomain', 'methodological', or 'orthodox'.
PLACEHOLDER_TOKEN_RE = re.compile(r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])")

# True factual & structural hard blockers (13 codes); stylistic/notes/min-slide alerts are HIGH_ADVISORY warnings!
HARD_BLOCKER_CODES = {
    "phantom_figure_or_table_citation",
    "flattened_image_slide",
    "missing_evidence_map",
    "unmapped_content_slide",
    "page_out_of_pdf_range",
    "exceeds_max_slides",
    "leftover_placeholder_prompt",
    "pdf_slide_count_mismatch",
    "schematic_mislabeled_as_experimental",
    "missing_prior_work_attribution",
    "blank_rendered_slide",
    "slide_dimensions_changed",
    "unit_mismatch",
}

HIGH_ADVISORY_CODES = {
    "copy_pasted_speaker_notes",
    "missing_speaker_notes",
    "below_min_slides",
}

GENERIC_NON_ASSERTION_TITLES = {
    "introduction", "background", "motivation", "related work", "method", "methods",
    "methodology", "experiments", "experimental setup", "results", "discussion",
    "limitations", "conclusion", "conclusions", "summary", "outline", "agenda",
    "overview", "references", "acknowledgments", "thank you", "q&a",
    "引言", "研究背景", "背景", "相关工作", "方法", "研究方法", "实验", "实验设置",
    "结果", "实验结果", "讨论", "局限性", "结论", "总结", "目录", "提纲", "致谢",
}

PLACEHOLDER_JUNK_STRINGS = (
    "click to add title",
    "click to add subtitle",
    "click to add text",
    "单击此处添加标题",
    "单击此处添加副标题",
    "单击此处添加文本",
)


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
        if proc.returncode == 0:
            return proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else None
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
    """Export .pptx -> .pdf (LibreOffice headless) and .pdf -> per-slide PNGs."""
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
            "LibreOffice (soffice/libreoffice) not installed in current environment; PDF/PNG export skipped honestly."
        )

    # Convert PDF -> PNGs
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


def _rect_intersection_area(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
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


def _visual_sanity_check_pngs(png_paths: Sequence[str]) -> Dict[str, Any]:
    """Inspect rendered slide PNGs with pure Pillow (no NumPy required)."""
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
                # Downscale to ~480px width for fast, deterministic pixel audit
                w0, h0 = rgb.size
                scale_w = min(480, w0)
                scale_h = max(1, int(round(h0 * (scale_w / max(w0, 1)))))
                small = rgb.resize((scale_w, scale_h))
                pix = list(small.getdata())
                # Estimate dominant background color from 4 corners
                corners = [
                    small.getpixel((2, 2)),
                    small.getpixel((scale_w - 3, 2)),
                    small.getpixel((2, scale_h - 3)),
                    small.getpixel((scale_w - 3, scale_h - 3)),
                ]
                bg = max(set(corners), key=corners.count)

                def is_fg(c: Tuple[int, int, int]) -> bool:
                    return abs(c[0] - bg[0]) + abs(c[1] - bg[1]) + abs(c[2] - bg[2]) > 42

                fg_count = sum(1 for c in pix if is_fg(c))
                fg_ratio = fg_count / max(len(pix), 1)

                # Check dark ink density in central content region (10%..90% x, 15%..90% y)
                inner_total = 0
                inner_dark = 0
                for y in range(int(scale_h * 0.15), int(scale_h * 0.90)):
                    row_off = y * scale_w
                    for x in range(int(scale_w * 0.08), int(scale_w * 0.92)):
                        c = pix[row_off + x]
                        inner_total += 1
                        if is_fg(c) and (0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]) < 150:
                            inner_dark += 1
                dark_ratio = inner_dark / max(inner_total, 1)

                # Check edge-clipping (small localized non-bg clusters touching extreme right/bottom border)
                right_edge_hits = sum(
                    1 for y in range(int(scale_h * 0.10), int(scale_h * 0.90))
                    if is_fg(pix[y * scale_w + (scale_w - 2)])
                )
                right_edge_ratio = right_edge_hits / max(int(scale_h * 0.80), 1)
                bot_edge_hits = sum(
                    1 for x in range(int(scale_w * 0.08), int(scale_w * 0.92))
                    if is_fg(pix[(scale_h - 2) * scale_w + x])
                )
                bot_edge_ratio = bot_edge_hits / max(int(scale_w * 0.84), 1)

                slide_rec = {
                    "slide_number": idx,
                    "path": str(p),
                    "size_px": [w0, h0],
                    "high_res_width_ok": bool(w0 >= 1000),
                    "dpi_metadata_present": bool(im.info.get("dpi")),
                    "fg_ratio": round(fg_ratio, 4),
                    "inner_dark_ink_ratio": round(dark_ratio, 4),
                    "right_edge_fg_ratio": round(right_edge_ratio, 4),
                    "bottom_edge_fg_ratio": round(bot_edge_ratio, 4),
                }
                res["slides"].append(slide_rec)

                if fg_ratio < 0.004:
                    res["issues"].append(
                        {"slide": idx, "severity": "error", "code": "blank_rendered_slide", "detail": "Rendered slide appears nearly blank."}
                    )
                if dark_ratio > 0.42:
                    res["issues"].append(
                        {"slide": idx, "severity": "warning", "code": "high_visual_clutter", "detail": f"Inner dark ink density is high ({dark_ratio:.2%}); check readability."}
                    )
                # Edge hit between 2% and 40% suggests localized clipped text/image (whereas >80% is full-bleed banner)
                if 0.03 <= right_edge_ratio <= 0.45:
                    res["issues"].append(
                        {"slide": idx, "severity": "warning", "code": "possible_right_edge_clipping", "detail": f"Foreground pixels touch right canvas border ({right_edge_ratio:.1%} of height)."}
                    )
                if 0.03 <= bot_edge_ratio <= 0.45:
                    res["issues"].append(
                        {"slide": idx, "severity": "warning", "code": "possible_bottom_edge_clipping", "detail": f"Foreground pixels touch bottom canvas border ({bot_edge_ratio:.1%} of width)."}
                    )
        except Exception as exc:
            res["issues"].append(
                {"slide": idx, "severity": "warning", "code": "png_audit_error", "detail": str(exc)}
            )
    return res


def _load_paper_ground_truth(inspect_path: Optional[Path]) -> Dict[str, Any]:
    """Load cataloged figures/tables, full paper text, page count, and numeric index."""
    gt: Dict[str, Any] = {
        "available": False,
        "page_count": 0,
        "catalog_bases": set(),
        "inline_bases": set(),
        "paper_text_norm": "",
        "paper_numbers": set(),
        "paper_number_units": {},  # abs_num -> set of canonical units seen near it
        "paper_values_by_unit": {},  # canonical_unit -> set of float values (for derived delta/ratio checks)
        "paper_source_paths": [],
    }
    if not inspect_path or not inspect_path.exists():
        return gt

    rep = load_json(inspect_path)
    papers = rep.get("papers", [])
    if not papers:
        return gt

    gt["available"] = True
    text_chunks: List[str] = []
    for p in papers:
        gt["paper_source_paths"].append(p.get("path"))
        gt["page_count"] = max(gt["page_count"], int(p.get("page_count") or 0))
        for item in p.get("figure_table_catalog", []):
            gt["catalog_bases"].add(item["canonical_base"].lower())
        for pg in p.get("pages", []):
            for cit in pg.get("inline_citations", []):
                for parsed in extract_citations(cit):
                    gt["inline_bases"].add(parsed["canonical_base"].lower())

        art = p.get("artifacts", {})
        txt_p = art.get("indexed_text_path")
        if txt_p and Path(txt_p).exists():
            text_chunks.append(Path(txt_p).read_text(encoding="utf-8", errors="replace"))
        num_p = art.get("numbers_index_path")
        if num_p and Path(num_p).exists():
            num_idx = load_json(num_p)
            for plist in num_idx.values():
                for n in plist:
                    ab = n["abs_number"]
                    gt["paper_numbers"].add(ab)
                    u_canon = normalize_unit(n.get("canonical_unit") or n.get("unit") or "")
                    gt["paper_number_units"].setdefault(ab, set())
                    if u_canon:
                        gt["paper_number_units"][ab].add(u_canon)
                    try:
                        fv = float(ab)
                        gt["paper_values_by_unit"].setdefault(u_canon, set()).add(fv)
                        gt["paper_values_by_unit"].setdefault("_all", set()).add(fv)
                    except ValueError:
                        pass

    joined = "\n".join(text_chunks)
    # Normalize commas/unicode minus in full paper text for substring fallback matching
    gt["paper_text_norm"] = re.sub(r"\s+", " ", joined.replace(",", "").replace("−", "-").replace("–", "-"))
    return gt


def _check_derived_delta_or_ratio(num_claim: Dict[str, str], gt: Dict[str, Any]) -> Optional[str]:
    """Verify arithmetically exact derived deltas (+6.3 pp, -9.1 mV/dec) or ratios (4.1x) from source values."""
    ab = num_claim["abs_number"]
    sign = num_claim.get("sign") or ""
    canon_unit = normalize_unit(num_claim.get("canonical_unit") or num_claim.get("unit") or "")
    try:
        target = float(ab)
    except ValueError:
        return None
    if target <= 0:
        return None
    dec = len(ab.split(".")[1]) if "." in ab else 0
    tol = 0.55 * (10 ** (-dec)) if dec > 0 else 0.55

    # Case A: Explicit signed delta or percentage-point delta (e.g. +6.3 pp, -4.4 pp, -9.1 mV/dec)
    if sign in ("+", "-") or canon_unit == "pp":
        unit_key = "%" if canon_unit in ("pp", "%") else canon_unit
        pool = sorted(gt.get("paper_values_by_unit", {}).get(unit_key) or [])
        if not pool and unit_key:
            pool = sorted(gt.get("paper_values_by_unit", {}).get("_all") or [])
        # Cap pair check safely for speed
        pool = pool[:250]
        for i in range(len(pool)):
            a = pool[i]
            for j in range(i + 1, len(pool)):
                b = pool[j]
                if abs((b - a) - target) <= tol:
                    return f"derived_delta ({b:g} - {a:g} = {b - a:.3g})"

    # Case B: Explicit multiplicative ratio / speedup (e.g. 4.1x, 2.3 fold)
    if canon_unit == "x" and target >= 1.05:
        for u_key, vals_set in gt.get("paper_values_by_unit", {}).items():
            if u_key == "_all":
                continue
            vals = sorted(v for v in vals_set if v > 0)[:150]
            for i in range(len(vals)):
                lo = vals[i]
                for j in range(i + 1, len(vals)):
                    hi = vals[j]
                    if abs((hi / lo) - target) <= tol:
                        return f"derived_ratio ({hi:g} / {lo:g} = {hi / lo:.3g}x)"
    return None


def _number_exists_in_paper(num_claim: Dict[str, str], gt: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """Verify whether a slide's numeric claim (and equivalent scientific unit) matches the paper text."""
    ab = num_claim["abs_number"]
    raw_unit = (num_claim.get("unit") or "").strip()
    canon_unit = normalize_unit(num_claim.get("canonical_unit") or raw_unit)

    # Exact value match in extracted numbers index or normalized full text
    found_val = ab in gt["paper_numbers"]
    if not found_val and gt["paper_text_norm"]:
        pat = r"(?<![0-9.])" + re.escape(ab) + r"(?![0-9.])"
        found_val = bool(re.search(pat, gt["paper_text_norm"]))

    if not found_val:
        # 1. Check arithmetically exact derived delta (+6.3 pp) or ratio (4.1x)
        derived_reason = _check_derived_delta_or_ratio(num_claim, gt)
        if derived_reason:
            return True, derived_reason

        # 2. Check harmless rounding of an existing paper number (e.g. 94.5 vs 94.52)
        if "." in ab:
            try:
                val_f = float(ab)
                dec = len(ab.split(".")[1])
                tol = 0.55 * (10 ** (-dec))
                for pnum in gt["paper_numbers"]:
                    try:
                        if abs(float(pnum) - val_f) <= tol:
                            return True, f"rounded_match_near_{pnum}"
                    except ValueError:
                        continue
            except ValueError:
                pass
        return False, "number_not_found_in_source_pdf"

    # Unit consistency check using canonical equivalent units + whole-unit boundary
    if canon_unit and canon_unit != "x":
        known_units = gt["paper_number_units"].get(ab, set())
        if known_units and canon_unit not in known_units:
            # Also check proximity in normalized paper text for any equivalent spelling of canon_unit
            matched_alias = False
            for al in unit_aliases(canon_unit):
                al_esc = re.escape(al)
                pre_b = r"(?<![A-Za-z])" if al[0].isascii() and al[0].isalpha() else ""
                post_b = r"(?![A-Za-z])" if al[-1].isascii() and al[-1].isalpha() else ""
                near_pat = (
                    r"(?<![0-9.])"
                    + re.escape(ab)
                    + r"(?:\s*(?:±|\+/-|\+-)\s*\d+(?:\.\d+)?)?\s{0,4}"
                    + pre_b
                    + al_esc
                    + post_b
                )
                # Preserve case for single-letter SI units (m vs M, s vs S); allow IGNORECASE for multi-char text synonyms
                flags = 0 if len(al) <= 2 and al.isalpha() else re.IGNORECASE
                if re.search(near_pat, gt["paper_text_norm"], flags):
                    matched_alias = True
                    break
            if not matched_alias:
                return False, f"unit_mismatch (slide='{ab} {raw_unit or canon_unit}', source_units={sorted(known_units)})"

    return True, None


def _c14n_xml_bytes(raw: bytes) -> str:
    """Return canonicalized XML string normalizing namespace prefixes, attribute order & prolog."""
    import xml.etree.ElementTree as ET

    root = ET.fromstring(raw)
    serialized = ET.tostring(root, encoding="unicode")
    return ET.canonicalize(serialized)


def _ordered_slide_parts_from_zip(zf: Any) -> List[str]:
    """Return ordered ppt/slides/slide*.xml part paths matching ppt/presentation.xml sldIdLst."""
    import xml.etree.ElementTree as ET

    try:
        rels_root = ET.fromstring(zf.read("ppt/_rels/presentation.xml.rels"))
        rid_to_target: Dict[str, str] = {}
        for rel in rels_root:
            rid = rel.attrib.get("Id")
            tgt = rel.attrib.get("Target", "")
            if rid and tgt:
                norm = tgt.lstrip("/")
                if not norm.startswith("ppt/"):
                    norm = "ppt/" + norm
                rid_to_target[rid] = norm
        pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
        ns_p = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
        ns_r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
        ordered: List[str] = []
        sld_lst = pres_root.find(f".//{ns_p}sldIdLst")
        if sld_lst is not None:
            for sld_id in sld_lst:
                rid = sld_id.attrib.get(f"{ns_r}id")
                if rid and rid in rid_to_target:
                    ordered.append(rid_to_target[rid])
        return ordered
    except Exception:
        return sorted(n for n in zf.namelist() if re.match(r"^ppt/slides/slide\d+\.xml$", n))


def _verify_c14n_preservation(
    out_pptx: Path,
    template_path: Optional[Path],
    starting_deck_path: Optional[Path],
    touched_slides: set,
) -> Dict[str, Any]:
    """C14N XML verification of Slide Master/Theme preservation and untouched starting-deck slides."""
    import zipfile

    info: Dict[str, Any] = {
        "master_theme_preserved_c14n": None,
        "untouched_slides_total": 0,
        "untouched_slides_preserved": 0,
        "untouched_slides_preserved_pct": None,
        "collateral_damage": False,
        "changed_untouched_slides": [],
    }
    ref_path = starting_deck_path if (starting_deck_path and starting_deck_path.exists()) else (
        template_path if (template_path and template_path.exists()) else None
    )
    if not ref_path or not out_pptx.exists():
        return info

    try:
        with zipfile.ZipFile(out_pptx, "r") as z_out, zipfile.ZipFile(ref_path, "r") as z_ref:
            # 1. Master + Theme C14N comparison
            ref_mt = sorted(
                n for n in z_ref.namelist()
                if re.match(r"^ppt/(slideMasters/slideMaster\d+|theme/theme\d+)\.xml$", n)
            )
            mt_ok = bool(ref_mt)
            for part in ref_mt:
                if part not in z_out.namelist():
                    mt_ok = False
                    break
                if _c14n_xml_bytes(z_ref.read(part)) != _c14n_xml_bytes(z_out.read(part)):
                    mt_ok = False
                    break
            info["master_theme_preserved_c14n"] = mt_ok
            if not mt_ok:
                info["collateral_damage"] = True

            # 2. Untouched slide C14N comparison when a starting deck was edited
            if starting_deck_path and starting_deck_path.exists() and ref_path == starting_deck_path:
                ref_slides = _ordered_slide_parts_from_zip(z_ref)
                out_slides = _ordered_slide_parts_from_zip(z_out)
                if len(ref_slides) == len(out_slides) and len(ref_slides) > 0:
                    untouched_total = 0
                    untouched_ok = 0
                    changed_list: List[int] = []
                    for idx_1, (rp, op) in enumerate(zip(ref_slides, out_slides), start=1):
                        if idx_1 in touched_slides:
                            continue
                        untouched_total += 1
                        if _c14n_xml_bytes(z_ref.read(rp)) == _c14n_xml_bytes(z_out.read(op)):
                            untouched_ok += 1
                        else:
                            changed_list.append(idx_1)
                    info["untouched_slides_total"] = untouched_total
                    info["untouched_slides_preserved"] = untouched_ok
                    info["changed_untouched_slides"] = changed_list
                    if untouched_total > 0:
                        info["untouched_slides_preserved_pct"] = round(100.0 * untouched_ok / untouched_total, 1)
                        if touched_slides and changed_list:
                            info["collateral_damage"] = True
                    else:
                        info["untouched_slides_preserved_pct"] = 100.0
    except Exception as exc:
        info["c14n_note"] = str(exc)
    return info


def audit_deck(
    pptx_path: Path,
    evidence_map_path: Optional[Path],
    inspect_report_path: Optional[Path],
    build_manifest_path: Optional[Path],
    template_path: Optional[Path],
    render_info: Dict[str, Any],
    min_slides: Optional[int] = None,
    max_slides: Optional[int] = None,
    duration_minutes: Optional[float] = None,
    starting_deck_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Run all 10 programmatic QA checks + C14N preservation + visual craft metrics."""
    prs = load_presentation_safe(pptx_path)
    slide_w_in = prs.slide_width / EMU_PER_IN
    slide_h_in = prs.slide_height / EMU_PER_IN
    n_slides = len(prs.slides)

    gt = _load_paper_ground_truth(inspect_report_path)
    ev_map = load_json(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else None
    manifest = load_json(build_manifest_path) if (build_manifest_path and build_manifest_path.exists()) else None
    fonts_info = discover_system_fonts()
    installed_fonts_low = {f.lower() for f in fonts_info.get("families", [])}

    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    infos: List[Dict[str, Any]] = []

    def add_issue(sev: str, check: str, slide: Optional[int], code: str, detail: str, advisory: Optional[str] = None) -> None:
        item: Dict[str, Any] = {"check": check, "slide": slide, "code": code, "detail": detail}
        if advisory:
            item["advisory"] = advisory
        if sev == "error":
            errors.append(item)
        elif sev == "warning":
            warnings.append(item)
        else:
            infos.append(item)

    is_edit_mode = bool(
        (manifest and str(manifest.get("mode") or "").lower() in ("edit", "audit_existing"))
        or (starting_deck_path and starting_deck_path.exists())
    )
    touched_slides = {
        int(r["slide_number"])
        for r in ((manifest or {}).get("change_records") or [])
        if isinstance(r, dict) and r.get("slide_number") is not None
    } if is_edit_mode else set()

    # Check 2: Slide count & pacing (below_min_slides demoted to HIGH_ADVISORY warning!)
    if min_slides is not None and n_slides < min_slides:
        add_issue(
            "warning",
            "slide_budget",
            None,
            "below_min_slides",
            f"Deck has {n_slides} slides (< min_slides={min_slides}); consider expanding key evidence.",
            advisory="HIGH_ADVISORY",
        )
    if max_slides is not None and n_slides > max_slides:
        add_issue("error", "slide_budget", None, "exceeds_max_slides", f"Deck has {n_slides} slides (> max_slides={max_slides}).")
    if render_info.get("pdf_page_count") and render_info["pdf_page_count"] != n_slides:
        add_issue(
            "error",
            "render_consistency",
            None,
            "pdf_slide_count_mismatch",
            f"PPTX has {n_slides} slides but exported PDF has {render_info['pdf_page_count']} pages.",
        )

    # Check 10a: Template dimension match (.potx safe!)
    ref_dim_path = template_path if (template_path and template_path.exists()) else (
        starting_deck_path if (starting_deck_path and starting_deck_path.exists()) else None
    )
    if ref_dim_path:
        try:
            t_prs = load_presentation_safe(ref_dim_path)
            tw = t_prs.slide_width / EMU_PER_IN
            th = t_prs.slide_height / EMU_PER_IN
            if abs(tw - slide_w_in) > 0.05 or abs(th - slide_h_in) > 0.05:
                add_issue(
                    "error",
                    "template_preservation",
                    None,
                    "slide_dimensions_changed",
                    f"Output dimensions ({slide_w_in:.2f}x{slide_h_in:.2f}in) differ from template ({tw:.2f}x{th:.2f}in).",
                )
        except Exception:
            pass

    # Per-slide deep inspection
    slides_audit: List[Dict[str, Any]] = []
    fonts_in_deck = set()
    total_notes_words = 0
    total_notes_cjk = 0
    editable_slides_count = 0
    slides_with_notes = 0
    non_dup_notes_content_slides = 0
    assertion_headline_content_slides = 0
    native_charts_count = 0
    content_slides_count = 0
    total_numeric_checked = 0
    total_numeric_verified = 0
    total_citations_checked = 0
    total_citations_verified = 0
    total_pptx_pictures = 0

    for s_idx, slide in enumerate(prs.slides, start=1):
        is_title_slide = (s_idx == 1)
        if not is_title_slide:
            content_slides_count += 1

        slide_texts: List[str] = []
        has_native_text_or_table = False
        pic_count = 0
        full_slide_pic = False
        non_bg_boxes: List[Tuple[str, Tuple[float, float, float, float], str]] = []

        for sh_idx, sh in enumerate(slide.shapes):
            l_in = sh.left / EMU_PER_IN
            t_in = sh.top / EMU_PER_IN
            w_in = sh.width / EMU_PER_IN
            h_in = sh.height / EMU_PER_IN
            rect = (l_in, t_in, l_in + w_in, t_in + h_in)

            ph_type_str = str(sh.placeholder_format.type) if sh.is_placeholder else ""
            is_template_meta_ph = any(k in ph_type_str for k in ("FOOTER", "DATE", "SLIDE_NUMBER"))
            is_bottom_footer_zone = t_in >= slide_h_in * 0.84 and h_in <= 0.65
            is_top_eyebrow_zone = t_in <= 0.35 and h_in <= 0.32

            # Out-of-bounds check (ignore full-bleed background panels)
            is_full_bleed = w_in >= slide_w_in * 0.95 and h_in >= slide_h_in * 0.95
            if not is_full_bleed and (
                l_in < -0.08 or t_in < -0.08 or (l_in + w_in) > slide_w_in + 0.10 or (t_in + h_in) > slide_h_in + 0.10
            ):
                add_issue(
                    "warning",
                    "geometry",
                    s_idx,
                    "shape_out_of_bounds",
                    f"Shape '{sh.name}' bounds ({l_in:.2f},{t_in:.2f},{l_in+w_in:.2f},{t_in+h_in:.2f}in) extend outside slide ({slide_w_in:.2f}x{slide_h_in:.2f}in).",
                )

            if sh.has_table:
                has_native_text_or_table = True
                non_bg_boxes.append(("table", rect, sh.name))
                for row in sh.table.rows:
                    for cell in row.cells:
                        ct = cell.text.strip()
                        if ct:
                            slide_texts.append(ct)
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                if r.font and r.font.name:
                                    fonts_in_deck.add(r.font.name)
                                if r.font and r.font.size and r.font.size.pt < 9.5:
                                    add_issue("warning", "typography", s_idx, "tiny_table_font", f"Table cell font {r.font.size.pt:.1f}pt < 9.5pt.")

            elif getattr(sh, "has_chart", False):
                has_native_text_or_table = True
                native_charts_count += 1
                non_bg_boxes.append(("chart", rect, sh.name))

            elif sh.has_text_frame:
                txt = sh.text_frame.text.strip()
                if txt:
                    has_native_text_or_table = True
                    slide_texts.append(txt)
                    is_provenance_txt = txt.lower().startswith(("source:", "来源:", "来源："))
                    if not (is_template_meta_ph or is_bottom_footer_zone or is_top_eyebrow_zone or is_provenance_txt):
                        non_bg_boxes.append(("text", rect, sh.name))
                    low_t = txt.lower()
                    for junk in PLACEHOLDER_JUNK_STRINGS:
                        if junk in low_t:
                            add_issue("error", "template_hygiene", s_idx, "leftover_placeholder_prompt", f"Leftover placeholder text found: '{junk}'.")
                    tok_m = PLACEHOLDER_TOKEN_RE.search(txt)
                    if tok_m:
                        add_issue("error", "template_hygiene", s_idx, "leftover_placeholder_prompt", f"Unfilled draft placeholder token '{tok_m.group(0)}' found on slide.")

                    # Check font sizes & text overflow estimate
                    para_texts = [p.text for p in sh.text_frame.paragraphs if p.text.strip()]
                    run_sizes: List[float] = []
                    for p in sh.text_frame.paragraphs:
                        if p.font and p.font.name:
                            fonts_in_deck.add(p.font.name)
                        if p.font and p.font.size:
                            run_sizes.append(p.font.size.pt)
                        for r in p.runs:
                            if r.font and r.font.name:
                                fonts_in_deck.add(r.font.name)
                            if r.font and r.font.size:
                                run_sizes.append(r.font.size.pt)
                    if run_sizes:
                        min_sz = min(run_sizes)
                        max_sz = max(run_sizes)
                        # Exempt template footers, slide numbers, dates, provenance strips, and eyebrow labels
                        is_small_meta_label = is_template_meta_ph or is_bottom_footer_zone or is_provenance_txt or is_top_eyebrow_zone
                        if is_small_meta_label:
                            if min_sz < 6.5:
                                add_issue("info", "typography", s_idx, "tiny_footer_font", f"Footer/meta shape '{sh.name}' uses {min_sz:.1f}pt.")
                        elif min_sz < 8.5:
                            add_issue("warning", "typography", s_idx, "microscopic_font", f"Content shape '{sh.name}' uses {min_sz:.1f}pt (< 8.5pt).")
                        # Estimate overflow per paragraph using each paragraph's own font size (accurate for multi-size KPI cards!)
                        if not is_small_meta_label and len(txt) > 35 and h_in >= 0.45:
                            est_h_pt = 0.0
                            for p in sh.text_frame.paragraphs:
                                pt_txt = p.text.strip()
                                if not pt_txt:
                                    continue
                                p_sizes = [r.font.size.pt for r in p.runs if r.font and r.font.size]
                                if not p_sizes and p.font and p.font.size:
                                    p_sizes = [p.font.size.pt]
                                p_sz = max(p_sizes) if p_sizes else max_sz
                                est_h_pt += estimate_text_height_pt([pt_txt], w_in * 72.0, p_sz, line_spacing=1.18, space_after_pt=3.0)
                            avail_h_pt = h_in * 72.0
                            if est_h_pt > avail_h_pt * 1.22:
                                add_issue(
                                    "warning",
                                    "overflow",
                                    s_idx,
                                    "text_overflow_risk",
                                    f"Shape '{sh.name}' estimated text height {est_h_pt:.0f}pt exceeds box {avail_h_pt:.0f}pt (chars={len(txt)}).",
                                )

            elif "PICTURE" in str(sh.shape_type):
                pic_count += 1
                total_pptx_pictures += 1
                is_corner_logo = w_in <= 2.2 and h_in <= 1.4 and (t_in <= 1.2 or t_in >= slide_h_in - 1.4)
                if not is_corner_logo and not is_full_bleed:
                    non_bg_boxes.append(("picture", rect, sh.name))
                if w_in >= slide_w_in * 0.88 and h_in >= slide_h_in * 0.85:
                    full_slide_pic = True
                # Check aspect ratio distortion
                try:
                    blob = sh.image.blob
                    nw, nh = _image_natural_size_from_blob(blob)
                    if nw > 0 and nh > 0 and h_in > 0.05:
                        nat_ratio = nw / nh
                        disp_ratio = w_in / h_in
                        distortion = abs(disp_ratio - nat_ratio) / max(nat_ratio, 1e-4)
                        if distortion > 0.12:
                            add_issue(
                                "error" if distortion > 0.28 else "warning",
                                "image_integrity",
                                s_idx,
                                "image_aspect_distorted",
                                f"Picture '{sh.name}' distorted by {distortion:.1%} (natural={nat_ratio:.2f}, displayed={disp_ratio:.2f}).",
                            )
                except Exception:
                    pass

        if has_native_text_or_table:
            editable_slides_count += 1
        elif full_slide_pic or pic_count > 0:
            add_issue(
                "error",
                "editability",
                s_idx,
                "flattened_image_slide",
                "Slide contains image(s) without native editable text or table.",
            )

        # Pairwise overlap check among foreground content shapes (text/table/picture/chart)
        for i in range(len(non_bg_boxes)):
            kind_a, ra, name_a = non_bg_boxes[i]
            area_a = max((ra[2] - ra[0]) * (ra[3] - ra[1]), 1e-4)
            for j in range(i + 1, len(non_bg_boxes)):
                kind_b, rb, name_b = non_bg_boxes[j]
                area_b = max((rb[2] - rb[0]) * (rb[3] - rb[1]), 1e-4)
                inter = _rect_intersection_area(ra, rb)
                if inter <= 0.0:
                    continue
                if _rect_contains(ra, rb) or _rect_contains(rb, ra):
                    if kind_a == "text" and kind_b == "text":
                        add_issue(
                            "warning",
                            "geometry",
                            s_idx,
                            "nested_text_overlap",
                            f"Text shapes '{name_a}' and '{name_b}' overlap inside one another.",
                        )
                    continue
                overlap_frac = inter / min(area_a, area_b)
                if overlap_frac > 0.15:
                    add_issue(
                        "error" if overlap_frac > 0.55 else "warning",
                        "geometry",
                        s_idx,
                        "shape_overlap",
                        f"Shapes '{name_a}' ({kind_a}) and '{name_b}' ({kind_b}) overlap by {overlap_frac:.0%} of smaller shape.",
                    )

        joined_text = "\n".join(slide_texts)
        if not is_title_slide and len(joined_text) > 850:
            add_issue(
                "warning",
                "density",
                s_idx,
                "excessive_slide_text",
                f"Slide has {len(joined_text)} characters — likely too dense for live academic talk.",
            )

        # Check 4: Figure/Table citation consistency against source paper catalog
        citations = extract_citations(joined_text)
        slide_bad_cits: List[str] = []
        if gt["available"]:
            valid_bases = gt["catalog_bases"] | gt["inline_bases"]
            for c in citations:
                if c["kind"] in ("Fig.", "Table", "Supp. Fig.", "Supp. Table", "Ext. Fig."):
                    total_citations_checked += 1
                    if valid_bases and c["canonical_base"].lower() not in valid_bases:
                        slide_bad_cits.append(c["canonical"])
                        add_issue(
                            "error",
                            "citation_consistency",
                            s_idx,
                            "phantom_figure_or_table_citation",
                            f"Slide cites '{c['canonical']}', which does not appear in source paper's figure/table catalog or inline references.",
                        )
                    else:
                        total_citations_verified += 1

        # Check 6: Quantitative numeric & unit fidelity
        num_claims = extract_numeric_claims(joined_text)
        slide_bad_nums: List[str] = []
        if gt["available"] and not is_title_slide:
            for nc in num_claims:
                total_numeric_checked += 1
                ok, reason = _number_exists_in_paper(nc, gt)
                if ok:
                    total_numeric_verified += 1
                    if reason:
                        add_issue("info", "numeric_fidelity", s_idx, "rounded_number", f"'{nc['raw']}': {reason}")
                else:
                    slide_bad_nums.append(nc["raw"])
                    if reason and "unit_mismatch" in reason:
                        add_issue(
                            "error",
                            "numeric_fidelity",
                            s_idx,
                            "unit_mismatch",
                            f"Slide claim '{nc['raw']}' failed unit check: {reason}. Verify against source PDF.",
                        )
                    else:
                        add_issue(
                            "warning",
                            "numeric_fidelity",
                            s_idx,
                            "unverified_number_or_unit",
                            f"Slide claim '{nc['raw']}' not found verbatim in source PDF ({reason}). Verify if derived/rounded.",
                        )

        # Visual craft: check whether content slide title is an assertion/claim rather than generic heading
        if not is_title_slide:
            s_title_txt = (slide.shapes.title.text.strip() if slide.shapes.title else (slide_texts[0] if slide_texts else "")).strip()
            norm_t = re.sub(r"^\d+[\.\)\s]+", "", s_title_txt).strip().lower()
            if s_title_txt and norm_t not in GENERIC_NON_ASSERTION_TITLES and (len(s_title_txt) >= 14 or len(s_title_txt.split()) >= 4):
                assertion_headline_content_slides += 1

        # Check 9: Speaker notes quality & anti-redundancy (HIGH_ADVISORY warnings — never self-sabotage status!)
        notes_text = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes_text = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            notes_text = ""

        overlap = text_overlap_metrics(joined_text, notes_text) if notes_text else None
        if notes_text:
            slides_with_notes += 1
            total_notes_words += len(re.findall(r"[A-Za-z0-9]+", notes_text))
            total_notes_cjk += len(re.findall(r"[\u4e00-\u9fff]", notes_text))
            if not is_title_slide and len(notes_text) < 40:
                add_issue("warning", "speaker_notes", s_idx, "notes_too_brief", "Speaker notes are very short (< 40 chars).")
            if not is_title_slide and overlap and (overlap["notes_in_slide_ratio"] >= 0.72 or overlap["jaccard"] >= 0.65):
                add_issue(
                    "warning",
                    "speaker_notes",
                    s_idx,
                    "copy_pasted_speaker_notes",
                    f"Speaker notes repeat on-slide text instead of adding transitions/cues (notes_in_slide={overlap['notes_in_slide_ratio']}, jaccard={overlap['jaccard']}).",
                    advisory="HIGH_ADVISORY",
                )
            elif not is_title_slide:
                non_dup_notes_content_slides += 1
        elif not is_title_slide:
            if is_edit_mode and touched_slides and s_idx not in touched_slides:
                add_issue(
                    "warning",
                    "speaker_notes",
                    s_idx,
                    "missing_speaker_notes_untouched_baseline",
                    "Untouched baseline slide has no original speaker notes (non-blocking in edit mode).",
                )
            else:
                add_issue(
                    "warning",
                    "speaker_notes",
                    s_idx,
                    "missing_speaker_notes",
                    "Content slide has no speaker notes; add [Transition]/[Talking Points]/[Conditions & Q&A] in Pass 2.",
                    advisory="HIGH_ADVISORY",
                )

        slides_audit.append(
            {
                "slide_number": s_idx,
                "char_count": len(joined_text),
                "citations": [c["canonical"] for c in citations],
                "unverified_citations": slide_bad_cits,
                "numeric_claims_count": len(num_claims),
                "unverified_numbers": slide_bad_nums,
                "has_notes": bool(notes_text),
                "notes_chars": len(notes_text),
                "notes_overlap": overlap,
            }
        )

    # Check 3: Evidence map coverage & valid PDF page bounds
    mapped_content = 0
    if ev_map:
        ev_slides = ev_map.get("slides", [])
        if len(ev_slides) != n_slides:
            add_issue(
                "warning",
                "evidence_traceability",
                None,
                "evidence_map_slide_count_mismatch",
                f"evidence_map.json lists {len(ev_slides)} slides, but PPTX has {n_slides} slides.",
            )
        for evs in ev_slides:
            sn = evs.get("slide_number")
            role = str(evs.get("narrative_role") or "").lower()
            items = evs.get("evidence_items") or []
            exempt_roles = ("title", "cover", "agenda", "outline", "section", "divider", "thank_you", "thanks")
            is_untouched_edit = bool(is_edit_mode and touched_slides and sn and int(sn) not in touched_slides)
            if sn and sn > 1 and role not in exempt_roles:
                if items:
                    mapped_content += 1
                elif is_untouched_edit:
                    mapped_content += 1  # Do not penalize untouched baseline slides in edit mode
                else:
                    add_issue(
                        "error",
                        "evidence_traceability",
                        sn,
                        "unmapped_content_slide",
                        "Content slide has zero evidence_items in evidence_map.json.",
                    )
            for it in items:
                pg = it.get("page")
                if pg is not None and gt["page_count"] > 0:
                    try:
                        pg_i = int(pg)
                        if pg_i < 1 or pg_i > gt["page_count"]:
                            add_issue(
                                "error",
                                "evidence_traceability",
                                sn,
                                "page_out_of_pdf_range",
                                f"Evidence maps to p. {pg_i}, outside source PDF range 1..{gt['page_count']}.",
                            )
                    except ValueError:
                        pass
    else:
        add_issue("error", "evidence_traceability", None, "missing_evidence_map", "evidence_map.json not provided or missing.")

    # Check 5: Asset kind & attribution guard using build_manifest
    if manifest:
        for bsl in manifest.get("built_slides", []):
            sn = bsl.get("slide_number")
            for fig in bsl.get("figures", []):
                if fig.get("asset_kind") == "schematic_diagram":
                    # Verify slide text doesn't falsely label this schematic as experimental data
                    if sn and 1 <= sn <= len(slides_audit):
                        sl_obj = prs.slides[sn - 1]
                        sl_txt = " ".join(sh.text_frame.text for sh in sl_obj.shapes if sh.has_text_frame).lower()
                        if "[experimental data" in sl_txt and "[schematic" not in sl_txt:
                            add_issue(
                                "error",
                                "asset_semantics",
                                sn,
                                "schematic_mislabeled_as_experimental",
                                f"Asset '{fig.get('label')}' is schematic_diagram but slide labels it as Experimental Data.",
                            )
                if fig.get("attribution") and fig["attribution"] != "this_paper":
                    if sn and 1 <= sn <= len(prs.slides):
                        sl_txt = " ".join(sh.text_frame.text for sh in prs.slides[sn - 1].shapes if sh.has_text_frame).lower()
                        if not any(kw in sl_txt for kw in ("prior work", "adapted", "reproduced", "他人", "改编", "引自", "ref.")):
                            add_issue(
                                "error",
                                "attribution_guard",
                                sn,
                                "missing_prior_work_attribution",
                                f"Asset '{fig.get('label')}' is tagged '{fig['attribution']}' but slide lacks visible prior-work attribution.",
                            )

    # Check 8: Rendered PNG visual sanity
    visual_audit = _visual_sanity_check_pngs(render_info.get("preview_pngs", []))
    for vi in visual_audit.get("issues", []):
        add_issue(vi["severity"], "visual_render", vi.get("slide"), vi["code"], vi["detail"])

    # Check 8b: Exported PDF embedded fonts & image parity check
    pdf_audit: Dict[str, Any] = {"checked": False}
    pdf_path_str = render_info.get("pdf_path")
    if pdf_path_str and Path(pdf_path_str).exists():
        try:
            fitz = import_pymupdf()
            with fitz.open(str(pdf_path_str)) as pdoc:
                pdf_fonts = set()
                pdf_img_count = 0
                for p in pdoc:
                    for f in p.get_fonts():
                        if len(f) >= 4 and f[3]:
                            # Strip PDF subset prefix e.g. 'ABCDEF+Calibri' -> 'Calibri'
                            fname = str(f[3]).split("+")[-1]
                            pdf_fonts.add(fname)
                    pdf_img_count += len(p.get_images(full=True))
                image_parity_ok = (total_pptx_pictures == 0) or (pdf_img_count >= total_pptx_pictures)
                pdf_audit = {
                    "checked": True,
                    "embedded_fonts": sorted(pdf_fonts),
                    "pptx_picture_count": total_pptx_pictures,
                    "pdf_image_count": pdf_img_count,
                    "image_parity_ok": image_parity_ok,
                }
                if not image_parity_ok:
                    add_issue(
                        "warning",
                        "export_parity",
                        None,
                        "pdf_image_count_lower_than_pptx",
                        f"PPTX has {total_pptx_pictures} pictures but exported PDF shows {pdf_img_count} embedded images; visually verify figures.",
                    )
        except Exception as exc:
            pdf_audit = {"checked": False, "note": str(exc)}
    render_info["pdf_audit"] = pdf_audit

    # Check 10b: Font portability against installed system fonts
    missing_fonts = []
    if installed_fonts_low:
        for f in sorted(fonts_in_deck):
            if f.lower() not in installed_fonts_low:
                missing_fonts.append(f)
                add_issue(
                    "warning",
                    "font_portability",
                    None,
                    "uninstalled_font_in_deck",
                    f"Font '{f}' used in PPTX is not installed locally; LibreOffice may substitute it.",
                )

    # Estimated speaking time (~140 Eng wpm + ~240 CJK chars/min)
    est_speak_min = round(total_notes_words / 140.0 + total_notes_cjk / 240.0, 1)
    if duration_minutes and est_speak_min > 0:
        if est_speak_min > duration_minutes * 1.35:
            add_issue(
                "warning",
                "pacing",
                None,
                "notes_exceed_time_budget",
                f"Estimated speaking time ({est_speak_min} min) exceeds target duration ({duration_minutes} min) by >35%.",
            )

    # Check 10c: C14N XML Master/Theme & Untouched-Slide Preservation
    c14n_info = _verify_c14n_preservation(
        out_pptx=pptx_path,
        template_path=template_path,
        starting_deck_path=starting_deck_path,
        touched_slides=touched_slides,
    )
    if c14n_info.get("collateral_damage"):
        add_issue(
            "warning",
            "template_preservation",
            None,
            "c14n_collateral_damage",
            f"C14N XML diff detected on master/theme or untouched slides: {c14n_info}",
            advisory="HIGH_ADVISORY",
        )

    hard_blockers = [e for e in errors if e["code"] in HARD_BLOCKER_CODES]
    high_advisories = [w for w in warnings if w.get("advisory") == "HIGH_ADVISORY"]

    visual_craft_metrics = {
        "native_charts_count": native_charts_count,
        "assertion_headline_ratio": round(assertion_headline_content_slides / max(content_slides_count, 1), 3) if content_slides_count else 1.0,
        "notes_non_duplication_ratio": round(non_dup_notes_content_slides / max(content_slides_count, 1), 3) if content_slides_count else 1.0,
        "master_theme_preserved_c14n": c14n_info.get("master_theme_preserved_c14n"),
        "untouched_slides_preserved_pct": c14n_info.get("untouched_slides_preserved_pct"),
        "collateral_damage": bool(c14n_info.get("collateral_damage", False)),
    }

    summary_metrics = {
        "slide_count": n_slides,
        "editable_slides": editable_slides_count,
        "editable_ratio": round(editable_slides_count / max(n_slides, 1), 3),
        "content_slides": content_slides_count,
        "evidence_mapped_content_slides": mapped_content,
        "evidence_coverage_ratio": round(mapped_content / max(content_slides_count, 1), 3) if content_slides_count else 1.0,
        "citations_checked": total_citations_checked,
        "citations_verified": total_citations_verified,
        "numeric_claims_checked": total_numeric_checked,
        "numeric_claims_verified": total_numeric_verified,
        "numeric_fidelity_ratio": round(total_numeric_verified / max(total_numeric_checked, 1), 3) if total_numeric_checked else 1.0,
        "slides_with_notes": slides_with_notes,
        "estimated_speaking_minutes": est_speak_min,
        "fonts_used": sorted(fonts_in_deck),
        "uninstalled_fonts": missing_fonts,
        "visual_craft_metrics": visual_craft_metrics,
        "c14n_preservation": c14n_info,
        "hard_blocker_count": len(hard_blockers),
        "high_advisory_count": len(high_advisories),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "pass": len(hard_blockers) == 0,
    }

    return {
        "pptx_path": str(pptx_path),
        "render": render_info,
        "visual_audit": visual_audit,
        "metrics": summary_metrics,
        "hard_blockers": hard_blockers,
        "errors": errors,
        "warnings": warnings,
        "infos": infos,
        "slides": slides_audit,
    }


def write_page_gold_standard(
    ev_map: Dict[str, Any],
    manifest: Dict[str, Any],
    qa_report: Dict[str, Any],
    out_gold_json: Path,
    out_gold_md: Path,
) -> Dict[str, Any]:
    """Emit auditable Page-Level Gold Standard (页级金标准) JSON + Markdown checklist."""
    ev_by_num = {s.get("slide_number"): s for s in ev_map.get("slides", [])}
    aud_by_num = {s.get("slide_number"): s for s in qa_report.get("slides", [])}
    built_by_num = {s.get("slide_number"): s for s in manifest.get("built_slides", [])}

    blockers_by_slide: Dict[int, List[str]] = {}
    for err in qa_report.get("hard_blockers", []):
        sn = err.get("slide")
        if sn is not None:
            blockers_by_slide.setdefault(int(sn), []).append(err["code"])
    warn_codes_by_slide: Dict[int, List[str]] = {}
    for wrn in qa_report.get("warnings", []):
        sn = wrn.get("slide")
        if sn is not None:
            warn_codes_by_slide.setdefault(int(sn), []).append(wrn["code"])

    n_slides = int(qa_report.get("metrics", {}).get("slide_count", 0))
    gold_slides: List[Dict[str, Any]] = []
    for sn in range(1, n_slides + 1):
        ev = ev_by_num.get(sn, {})
        aud = aud_by_num.get(sn, {})
        blt = built_by_num.get(sn, {})
        ev_items = ev.get("evidence_items") or []
        locators = []
        for it in ev_items:
            parts = [str(it[k]) for k in ("label", "section") if it.get(k)]
            if it.get("page") is not None:
                parts.append(f"p. {it['page']}")
            if parts:
                locators.append(", ".join(parts))

        figs = blt.get("figures") or []
        fig_semantics = [
            {
                "label": f.get("label"),
                "asset_kind": f.get("asset_kind"),
                "attribution": f.get("attribution", "this_paper"),
                "source_page": f.get("source_page"),
            }
            for f in figs
        ]
        s_blockers = blockers_by_slide.get(sn, [])
        s_warns = warn_codes_by_slide.get(sn, [])
        gold_slides.append(
            {
                "slide_number": sn,
                "slide_id": ev.get("slide_id") or f"S{sn:02d}",
                "narrative_role": ev.get("narrative_role") or ("title" if sn == 1 else "content"),
                "claim": ev.get("claim") or blt.get("title") or f"Slide {sn}",
                "required_source_locators": locators,
                "citations_on_slide": aud.get("citations", []),
                "unverified_citations": aud.get("unverified_citations", []),
                "numeric_claims_count": aud.get("numeric_claims_count", 0),
                "unverified_numbers": aud.get("unverified_numbers", []),
                "visual_assets": fig_semantics,
                "has_non_redundant_notes": bool(aud.get("has_notes")) and ("copy_pasted_speaker_notes" not in s_blockers) and ("copy_pasted_speaker_notes" not in s_warns),
                "blockers": s_blockers,
                "verified_pass": len(s_blockers) == 0,
            }
        )

    gold_doc = {
        "paper_title": ev_map.get("paper_title") or "",
        "source_pdf": ev_map.get("source_pdf") or "",
        "total_slides": n_slides,
        "all_slides_verified": all(s["verified_pass"] for s in gold_slides),
        "render_status": qa_report.get("render", {}).get("render_status"),
        "slides": gold_slides,
    }
    save_json(out_gold_json, gold_doc)

    md_lines = [
        f"# Page-Level Gold Standard Verification (页级金标准): {gold_doc['paper_title'] or 'Academic Presentation'}",
        "",
        f"- **Source PDF**: `{gold_doc['source_pdf']}`",
        f"- **Slides Verified**: {sum(1 for s in gold_slides if s['verified_pass'])}/{n_slides} | **Render Status**: `{gold_doc['render_status']}`",
        "",
        "| Slide | Role | Verified Claim | Source Locators | Citations | Visual Assets (Kind / Attribution) | Notes OK | Status |",
        "|---:|---|---|---|---|---|:---:|:---:|",
    ]
    for s in gold_slides:
        locs = "; ".join(s["required_source_locators"]) or "(cover)"
        cits = ", ".join(s["citations_on_slide"]) or "—"
        vis = "; ".join(f"{v['label']} ({v['asset_kind']}, {v['attribution']})" for v in s["visual_assets"]) or "—"
        cl = str(s["claim"]).replace("|", "/")[:110]
        md_lines.append(
            f"| {s['slide_number']} | {s['narrative_role']} | {cl} | {locs.replace('|', '/')} | {cits} | {vis} | "
            f"{'PASS' if s['has_non_redundant_notes'] else 'CHECK'} | {'PASS' if s['verified_pass'] else 'FAIL: ' + ','.join(s['blockers'])} |"
        )
    save_text(out_gold_md, "\n".join(md_lines) + "\n")
    return gold_doc


def _extract_contract_keys(contract: Any) -> List[str]:
    """Extract all declared required/expected top-level keys from case.json['output_contract']."""
    keys: List[str] = []
    meta_ignore = {"required_fields", "fields", "schema", "properties", "required", "description", "notes", "type", "title", "additionalProperties"}
    if isinstance(contract, list):
        keys.extend(str(k) for k in contract if isinstance(k, str))
    elif isinstance(contract, dict):
        for list_k in ("required_fields", "required"):
            if isinstance(contract.get(list_k), list):
                keys.extend(str(k) for k in contract[list_k])
        if isinstance(contract.get("fields"), dict):
            keys.extend(str(k) for k in contract["fields"].keys())
        elif isinstance(contract.get("fields"), list):
            keys.extend(str(k) for k in contract["fields"])
        if isinstance(contract.get("properties"), dict):
            keys.extend(str(k) for k in contract["properties"].keys())
        if isinstance(contract.get("schema"), dict):
            sch = contract["schema"]
            if isinstance(sch.get("required"), list):
                keys.extend(str(k) for k in sch["required"])
            if isinstance(sch.get("properties"), dict):
                keys.extend(str(k) for k in sch["properties"].keys())
        for k in contract.keys():
            if k not in meta_ignore:
                keys.append(str(k))
    # Preserve order while deduplicating
    seen = set()
    uniq: List[str] = []
    for k in keys:
        if k not in seen:
            seen.add(k)
            uniq.append(k)
    return uniq


def assemble_result_json(
    case_json_path: Optional[Path],
    pptx_path: Path,
    evidence_map_path: Optional[Path],
    notes_md_path: Optional[Path],
    build_manifest_path: Optional[Path],
    qa_report: Dict[str, Any],
    qa_report_path: Path,
    out_result_path: Path,
    extra_uncertainties: Sequence[str],
    gold_standard_json_path: Optional[Path] = None,
    gold_standard_md_path: Optional[Path] = None,
    gold_standard_doc: Optional[Dict[str, Any]] = None,
    extra_result_fields_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Assemble Harbor /app/output/result.json honoring all case.json output_contract fields."""
    case_data = load_json(case_json_path) if (case_json_path and case_json_path.exists()) else {}
    manifest = load_json(build_manifest_path) if (build_manifest_path and build_manifest_path.exists()) else {}
    ev_map = load_json(evidence_map_path) if (evidence_map_path and evidence_map_path.exists()) else {}

    case_id = case_data.get("case_id") or case_data.get("id") or "unknown_case"
    render_info = qa_report.get("render", {})
    metrics = qa_report.get("metrics", {})
    hard_blocker_cnt = int(metrics.get("hard_blocker_count", metrics.get("error_count", 0)))

    uncertainties: List[str] = list(extra_uncertainties)
    for lim in render_info.get("limitations", []):
        if lim not in uncertainties:
            uncertainties.append(lim)
    for err in qa_report.get("hard_blockers", []):
        msg = f"QA Blocker [{err['code']}] (slide {err['slide']}): {err['detail']}"
        if msg not in uncertainties:
            uncertainties.append(msg)

    # Honest status determination: ONLY downgrade to 'partial' for missing preview render OR true hard blockers!
    if not pptx_path.exists():
        status = "failed"
    elif render_info.get("render_status") != "ok" or hard_blocker_cnt > 0:
        status = "partial"
    else:
        status = "completed"

    sources: List[Dict[str, Any]] = []
    if ev_map.get("source_pdf"):
        sources.append({"type": "paper_pdf", "path": ev_map["source_pdf"]})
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
        "page_gold_standard_json": str(gold_standard_json_path) if (gold_standard_json_path and gold_standard_json_path.exists()) else None,
        "page_gold_standard_md": str(gold_standard_md_path) if (gold_standard_md_path and gold_standard_md_path.exists()) else None,
        "speaker_notes_md": str(notes_md_path) if (notes_md_path and notes_md_path.exists()) else manifest.get("speaker_notes_md"),
        "qa_report_json": str(qa_report_path),
        "build_manifest_json": str(build_manifest_path) if (build_manifest_path and build_manifest_path.exists()) else None,
    }

    ev_slides = ev_map.get("slides", [])
    deck_outline = [
        {
            "slide_number": s.get("slide_number"),
            "slide_id": s.get("slide_id"),
            "narrative_role": s.get("narrative_role"),
            "claim": s.get("claim"),
            "layout": s.get("layout"),
        }
        for s in ev_slides
    ]
    key_claims = [s.get("claim") for s in ev_slides if s.get("claim")]
    gold_slides_val = (gold_standard_doc or {}).get("slides", [])

    template_report = {
        "template_path": manifest.get("template_path"),
        "starting_deck_path": manifest.get("starting_deck_path"),
        "slide_dimensions_in": [manifest.get("slide_width_in"), manifest.get("slide_height_in")],
        "palette": manifest.get("palette"),
        "font_audit": manifest.get("font_audit"),
        "fonts_used": metrics.get("fonts_used", []),
        "uninstalled_fonts": metrics.get("uninstalled_fonts", []),
    }

    render_record = {
        "render_status": render_info.get("render_status"),
        "renderer": render_info.get("renderer"),
        "renderer_version": render_info.get("renderer_version"),
        "pdf_path": render_info.get("pdf_path"),
        "pdf_page_count": render_info.get("pdf_page_count"),
        "pdf_audit": render_info.get("pdf_audit"),
        "preview_pngs": render_info.get("preview_pngs", []),
        "template_path": manifest.get("template_path"),
        "starting_deck_path": manifest.get("starting_deck_path"),
    }

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "summary": (
            f"Generated {metrics.get('slide_count', 0)}-slide editable academic presentation "
            f"(evidence coverage {metrics.get('evidence_coverage_ratio', 0):.0%}, "
            f"blockers={hard_blocker_cnt}, render={render_info.get('render_status')})."
        ),
        "deliverables": deliverables,
        "presentation": {
            "paper_title": ev_map.get("paper_title") or "",
            "slide_count": metrics.get("slide_count", 0),
            "editable_slides": metrics.get("editable_slides", 0),
            "estimated_speaking_minutes": metrics.get("estimated_speaking_minutes"),
            "fonts_used": metrics.get("fonts_used", []),
            "font_audit": manifest.get("font_audit"),
        },
        "deck_outline": deck_outline,
        "evidence_map": ev_slides,
        "page_gold_standard": gold_slides_val,
        "render_record": render_record,
        "template_report": template_report,
        "visual_craft_metrics": metrics.get("visual_craft_metrics"),
        "qa_summary": metrics,
        "sources": sources,
        "uncertainty": uncertainties,
        "change_records": manifest.get("change_records", []),
    }

    # Merge optional explicit extra_contract_fields.json (highest priority for bespoke contract keys)
    if extra_result_fields_path and extra_result_fields_path.exists():
        try:
            extra_obj = load_json(extra_result_fields_path)
            if isinstance(extra_obj, dict):
                for ek, ev_v in extra_obj.items():
                    result[ek] = ev_v
        except Exception as exc:
            print(f"[render_and_audit] WARN: failed loading --extra-result-fields ({exc})", file=sys.stderr)

    # Comprehensive semantic alias resolution for all common Harbor output_contract keys
    alias_map: Dict[str, Any] = {
        "pptx_path": deliverables["editable_pptx"],
        "deck_path": deliverables["editable_pptx"],
        "slides_path": deliverables["editable_pptx"],
        "editable_pptx": deliverables["editable_pptx"],
        "editable_presentation": deliverables["editable_pptx"],
        "main_result": deliverables["editable_pptx"],
        "artifacts": deliverables,
        "slides": deck_outline,
        "slide_count": metrics.get("slide_count", 0),
        "outline": deck_outline,
        "narrative_spine": deck_outline,
        "key_claims": key_claims,
        "claims": key_claims,
        "evidence": ev_slides,
        "evidence_links": ev_slides,
        "evidence_map_path": deliverables["evidence_map_json"],
        "gold_standard": gold_slides_val,
        "page_gold_standard_path": deliverables["page_gold_standard_json"],
        "speaker_notes": deliverables["speaker_notes_md"],
        "notes": deliverables["speaker_notes_md"],
        "notes_path": deliverables["speaker_notes_md"],
        "template_compliance": template_report,
        "font_report": template_report.get("font_audit"),
        "font_audit": template_report.get("font_audit"),
        "export_report": render_record,
        "pdf_path": deliverables["rendered_pdf"],
        "rendered_pdf": deliverables["rendered_pdf"],
        "preview_pngs": deliverables["preview_pngs"],
        "previews": deliverables["preview_pngs"],
        "preview_images": deliverables["preview_pngs"],
        "qa_report": deliverables["qa_report_json"],
        "verification": metrics,
        "limitations": uncertainties,
        "uncertainties": uncertainties,
        "changes": result["change_records"],
        "modification_log": result["change_records"],
    }

    required_keys = _extract_contract_keys(case_data.get("output_contract"))
    unmapped_gaps: List[str] = []
    for req_k in required_keys:
        if req_k not in result or result[req_k] is None:
            if req_k in alias_map and alias_map[req_k] is not None:
                result[req_k] = alias_map[req_k]
            else:
                result.setdefault(req_k, None)
                unmapped_gaps.append(req_k)

    save_json(out_result_path, result)
    if unmapped_gaps:
        print(f"[CONTRACT_GAP] Unmapped output_contract keys (supply via --extra-result-fields): {unmapped_gaps}")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Render .pptx to PDF/PNG previews, run 10-point academic QA audit, emit page gold standard & result.json."
    )
    parser.add_argument("--pptx", type=str, required=True, help="Path to generated .pptx file.")
    parser.add_argument("--evidence-map", type=str, default=None, help="Path to evidence_map.json.")
    parser.add_argument("--inspect-report", type=str, default=None, help="Path to inspection_report.json from inspect_paper_and_template.py.")
    parser.add_argument("--build-manifest", type=str, default=None, help="Path to build_manifest.json from build_academic_deck.py.")
    parser.add_argument("--template", type=str, default=None, help="Optional original .pptx/.potx template path for dimension & C14N checks.")
    parser.add_argument("--starting-deck", type=str, default=None, help="Optional original starting .pptx deck path for C14N untouched-slide verification.")
    parser.add_argument("--out-pdf", type=str, default=None, help="Output path for exported PDF.")
    parser.add_argument("--preview-dir", type=str, default=None, help="Output directory for per-slide PNG previews.")
    parser.add_argument("--out-qa", type=str, required=True, help="Output path for qa_report.json.")
    parser.add_argument("--out-gold-json", type=str, default=None, help="Optional output path for page_gold_standard.json.")
    parser.add_argument("--out-gold-md", type=str, default=None, help="Optional output path for page_gold_standard.md.")
    parser.add_argument("--existing-pdf", type=str, default=None, help="Use an already-rendered PDF instead of invoking soffice.")
    parser.add_argument("--skip-render", action="store_true", help="Skip LibreOffice rendering (run structural/content QA only).")
    parser.add_argument("--dpi", type=int, default=150, help="PNG preview render DPI (default: 150).")
    parser.add_argument("--min-slides", type=int, default=None, help="Optional minimum slide count constraint.")
    parser.add_argument("--max-slides", type=int, default=None, help="Optional maximum slide count constraint.")
    parser.add_argument("--duration-minutes", type=float, default=None, help="Optional target speaking duration in minutes.")
    parser.add_argument("--case-json", type=str, default=None, help="Optional Harbor /input/case.json for result.json assembly.")
    parser.add_argument("--notes-md", type=str, default=None, help="Optional standalone speaker_notes.md path.")
    parser.add_argument("--out-result-json", type=str, default=None, help="Optional output path for Harbor /app/output/result.json.")
    parser.add_argument("--extra-result-fields", type=str, default=None, help="Optional JSON file with custom output_contract key overrides.")
    parser.add_argument("--uncertainty", action="append", default=[], help="Additional honest uncertainty/limitation string (repeatable).")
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
        template_path=Path(args.template) if args.template else None,
        render_info=render_info,
        min_slides=args.min_slides,
        max_slides=args.max_slides,
        duration_minutes=args.duration_minutes,
        starting_deck_path=Path(args.starting_deck) if args.starting_deck else None,
    )

    out_qa = Path(args.out_qa)
    save_json(out_qa, qa_report)

    # Emit Page-Level Gold Standard automatically when requested or when emitting result.json
    gold_doc = None
    gold_json_p = Path(args.out_gold_json) if args.out_gold_json else (pptx_path.with_name("page_gold_standard.json") if args.out_result_json else None)
    gold_md_p = Path(args.out_gold_md) if args.out_gold_md else (pptx_path.with_name("page_gold_standard.md") if args.out_result_json else None)
    if gold_json_p and gold_md_p:
        ev_data = load_json(args.evidence_map) if (args.evidence_map and Path(args.evidence_map).exists()) else {}
        bm_data = load_json(args.build_manifest) if (args.build_manifest and Path(args.build_manifest).exists()) else {}
        gold_doc = write_page_gold_standard(ev_data, bm_data, qa_report, gold_json_p, gold_md_p)

    if args.out_result_json:
        assemble_result_json(
            case_json_path=Path(args.case_json) if args.case_json else None,
            pptx_path=pptx_path,
            evidence_map_path=Path(args.evidence_map) if args.evidence_map else None,
            notes_md_path=Path(args.notes_md) if args.notes_md else None,
            build_manifest_path=Path(args.build_manifest) if args.build_manifest else None,
            qa_report=qa_report,
            qa_report_path=out_qa,
            out_result_path=Path(args.out_result_json),
            extra_uncertainties=args.uncertainty,
            gold_standard_json_path=gold_json_p,
            gold_standard_md_path=gold_md_p,
            gold_standard_doc=gold_doc,
            extra_result_fields_path=Path(args.extra_result_fields) if args.extra_result_fields else None,
        )

    m = qa_report["metrics"]
    print(
        f"[render_and_audit] QA pass={m['pass']} | slides={m['slide_count']} | "
        f"editable={m['editable_slides']}/{m['slide_count']} | "
        f"evidence={m['evidence_coverage_ratio']:.0%} | "
        f"cits={m['citations_verified']}/{m['citations_checked']} | "
        f"nums={m['numeric_claims_verified']}/{m['numeric_claims_checked']} | "
        f"render={render_info['render_status']} | blockers={m['hard_blocker_count']} errors={m['error_count']} warnings={m['warning_count']}"
    )
    for err in qa_report["errors"][:15]:
        tag = "BLOCKER" if err["code"] in HARD_BLOCKER_CODES else "ERROR"
        print(f"  {tag} [slide {err['slide']} | {err['code']}]: {err['detail']}")
    for warn in qa_report["warnings"][:15]:
        tag = "HIGH_ADVISORY" if warn.get("advisory") == "HIGH_ADVISORY" else "WARN "
        print(f"  {tag} [slide {warn['slide']} | {warn['code']}]: {warn['detail']}")
    return 0 if m["hard_blocker_count"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
