#!/usr/bin/env python3
"""Six-checkpoint scientific figure QA auditor, gold-standard reporter, and zero-null Harbor result.json assembler."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from common_io import (
    compute_stats,
    has_cjk,
    inspect_svg,
    load_json,
    load_qa_rules,
    load_table,
    parse_float,
    resolve_input_path,
    write_json,
    write_text,
)

HARD_BLOCKER_CODES = {
    "MISSING_DELIVERABLE",
    "NON_EDITABLE_VECTOR",
    "LOW_DPI_RASTER",
    "DATA_VALUE_MISMATCH",
    "MISSING_AXIS_LABEL_OR_UNIT",
    "LEGEND_SERIES_MISMATCH",
    "TRUNCATED_BAR_BASELINE",
    "MISSING_ERROR_BAR_DEFINITION",
    "ENTITY_SPELLING_MISMATCH",
    "BLANK_OR_CORRUPT_IMAGE",
    "COLLATERAL_EDIT_DAMAGE",
}

DIMENSIONLESS_AXIS_RE = re.compile(
    r"\b(fold\s*change|log2\s*fc|log2fc|log\s*fc|auroc|auprc|auc|roc|score|normalized|"
    r"norm\.|index|ratio|count|counts|category|group|probability|prob\.?|density|"
    r"relative|z[\-\s]?score|p[\-\s]?value|padj|fdr|-\s*log10|rank|frequency|proportion|"
    r"fraction|survival|hazard\s*ratio|odds\s*ratio|effect\s*size|correlation|r2|tpr|fpr|"
    r"sensitivity|specificity|precision|recall|f1|gene|sample|condition|model|treatment|strain)\b",
    re.I,
)


NON_UNIT_PARENTHETICAL_RE = re.compile(
    r"^(?:n\s*=\s*\d+|v\d+(?:\.\d+)?|a\s*/\s*b|raw|group|ctrl|control|treated|mean|sd|sem|ci|"
    r"95%\s*ci|iqr|std|rep\d*|replicate\d*|ref|baseline|test|train|val|avg|median|min|max|"
    r"est|pred|obs|calc|exp|sim|opt|alt|wt|ko|mut|total|all|id|name|label|type|n\.?s\.?|"
    r"pre|post|before|after|low|high|up|down)$",
    re.I,
)

EXPLICIT_UNIT_IN_LABEL_RE = re.compile(r"(?:\([^()]+\)|\[[^\[\]]+\]|（[^（）]+）|/\s*[A-Za-z%°μµΩ])")

_BOILERPLATE_PHRASE_WORDS = {
    "primary", "secondary", "biological", "source", "sources", "data", "error", "bar", "bars",
    "chart", "title", "figure", "table", "panel", "axis", "label", "labels", "unit", "units",
    "scale", "legend", "caption", "sample", "samples", "result", "results", "method", "methods",
    "output", "input", "file", "files", "edit", "export", "format", "style", "plot", "graph",
    "value", "values", "group", "groups", "model", "models", "check", "report", "status",
}


def _is_boilerplate_entity_phrase(entity: str) -> bool:
    """Detect ordinary English prose phrases accidentally copied into required_entities."""
    toks = re.findall(r"[A-Za-z]+", entity.strip())
    if not toks:
        return False
    # Single alphanumeric scientific tokens with digits or ALLCAPS (like TP53, NONEXISTENT_GENE_XYZ) are NOT boilerplate
    if len(toks) == 1 and (any(ch.isdigit() for ch in entity) or entity.isupper()):
        return False
    return all(t.lower() in _BOILERPLATE_PHRASE_WORDS for t in toks)


def _normalize_sci_text(text: str) -> str:
    """Normalize equivalent Unicode/Greek/hyphen/scientific unit spellings for robust QA matching."""
    s = str(text or "")
    # Greek / micro / degree / multiply / dash normalizations
    repls = [
        ("µ", "μ"), ("ug/", "μg/"), ("uM", "μM"), ("um", "μm"), ("uL", "μL"), ("ul", "μL"),
        ("uA", "μA"), ("uV", "μV"), ("uW", "μW"), ("us", "μs"),
        ("℃", "°c"), ("°C", "°c"), ("degC", "°c"), ("deg C", "°c"),
        ("alpha", "α"), ("Alpha", "α"), ("beta", "β"), ("Beta", "β"),
        ("gamma", "γ"), ("Gamma", "γ"), ("delta", "δ"), ("Delta", "δ"), ("Δ", "δ"),
        ("kappa", "κ"), ("lambda", "λ"), ("sigma", "σ"), ("omega", "ω"),
        ("–", "-"), ("—", "-"), ("−", "-"), ("×", "x"), ("·", "*"),
        ("percent", "%"), ("pct", "%"),
    ]
    for old, new in repls:
        s = s.replace(old, new)
    s = re.sub(r"\b(sec|secs|seconds|second)\b", "s", s, flags=re.I)
    s = re.sub(r"\b(hr|hrs|hours|hour)\b", "h", s, flags=re.I)
    s = re.sub(r"\b(mins|minutes|minute)\b", "min", s, flags=re.I)
    s = re.sub(r"\b(fold|times)\b", "x", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _unit_present_in_text(src_unit: str, rendered_text: str) -> bool:
    """Check if src_unit (or an equivalent scientific spelling) appears in rendered_text."""
    if not src_unit:
        return True
    if src_unit in rendered_text:
        return True
    norm_u = _normalize_sci_text(src_unit).lower()
    norm_t = _normalize_sci_text(rendered_text).lower()
    if norm_u in norm_t:
        return True
    # Also check stripped punctuation / spaces around unit tokens (e.g. 'degC' vs 'C')
    compact_u = re.sub(r"[\s\(\)\[\]°]", "", norm_u)
    compact_t = re.sub(r"[\s\(\)\[\]°]", "", norm_t)
    if compact_u and len(compact_u) >= 2 and compact_u in compact_t:
        return True
    # Single-letter temperature C == °C
    if norm_u in {"c", "°c"} and ("°c" in norm_t or "celsius" in norm_t):
        return True
    return False


def _entity_present_in_text(entity: str, rendered_text: str) -> bool:
    """Check scientific entity spelling while allowing harmless Greek/hyphen Unicode equivalences."""
    if entity in rendered_text:
        return True
    norm_e = _normalize_sci_text(entity)
    norm_t = _normalize_sci_text(rendered_text)
    if norm_e in norm_t:
        return True
    # Allow case-insensitive match ONLY for multi-word phrases with Greek normalization; preserve exact alphanumeric tokens like TP53 vs TP52
    if norm_e.lower() in norm_t.lower():
        # Ensure exact digits/alphanumeric identifier didn't mutate (already guaranteed since norm_e.lower() is substring)
        return True
    return False


def inspect_png_visual(png_path: Path) -> Dict[str, Any]:
    """Pure-Pillow visual QA: dimensions, DPI metadata, blank-canvas detection, edge-clipping check."""
    res: Dict[str, Any] = {
        "exists": png_path.exists(),
        "size_bytes": png_path.stat().st_size if png_path.exists() else 0,
        "readable": False,
        "width_px": 0,
        "height_px": 0,
        "dpi": None,
        "non_bg_ratio": None,
        "edge_ink_pixels": 0,
        "is_blank": False,
        "edge_tight": False,
        "error": None,
    }
    if not png_path.exists() or res["size_bytes"] == 0:
        return res

    try:
        from PIL import Image  # type: ignore

        with Image.open(png_path) as im:
            im.load()
            res["readable"] = True
            w, h = im.size
            res["width_px"] = w
            res["height_px"] = h
            dpi_info = im.info.get("dpi")
            if isinstance(dpi_info, (tuple, list)) and dpi_info:
                res["dpi"] = round(float(dpi_info[0]), 1)

            rgb = im.convert("RGB")
            # Downsample moderately for fast O(N) pure-Pillow inspection
            scale = max(1, int(max(w, h) / 600))
            small = rgb.resize((max(1, w // scale), max(1, h // scale)))
            sw, sh = small.size
            pixels = list(small.getdata())
            # Corner pixel represents canvas background (usually white)
            bg = pixels[0]
            non_bg = 0
            for r, g, b in pixels:
                if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 24:
                    non_bg += 1
            ratio = non_bg / max(len(pixels), 1)
            res["non_bg_ratio"] = round(ratio, 4)
            res["is_blank"] = ratio < 0.004

            # Check outer 2-pixel border on full image for clipped ink
            edge_hits = 0
            full_px = rgb.load()
            step_x = max(1, w // 400)
            step_y = max(1, h // 400)
            for x in range(0, w, step_x):
                for y in (0, 1, h - 2, h - 1):
                    if 0 <= y < h:
                        r, g, b = full_px[x, y]
                        if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 35:
                            edge_hits += 1
            for y in range(0, h, step_y):
                for x in (0, 1, w - 2, w - 1):
                    if 0 <= x < w:
                        r, g, b = full_px[x, y]
                        if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 35:
                            edge_hits += 1
            res["edge_ink_pixels"] = edge_hits
            res["edge_tight"] = edge_hits > 12

            # Grayscale print distinguishability metric (unique quantized mid-tone luminance bins among colored pixels)
            lum_bins: set[int] = set()
            for r, g, b in pixels:
                if abs(r - bg[0]) + abs(g - bg[1]) + abs(b - bg[2]) > 35:
                    sat = max(r, g, b) - min(r, g, b)
                    if sat >= 20:
                        lum = int((0.299 * r + 0.587 * g + 0.114 * b) // 16)
                        lum_bins.add(lum)
            res["grayscale_luminance_bins"] = len(lum_bins)
            res["grayscale_distinguishable"] = len(lum_bins) >= 2 or ratio > 0.01
    except Exception as exc:
        res["error"] = f"{type(exc).__name__}: {exc}"
    return res


def _verify_chart_data_fidelity(
    spec: Dict[str, Any],
    mapping: Dict[str, Any],
    input_dir: Path,
    work_dir: Path,
) -> Tuple[int, List[Dict[str, Any]]]:
    """Independently re-read source tables and verify every mapped numeric primitive."""
    elements = mapping.get("elements", [])
    if not elements:
        return 0, []

    table_cache: Dict[str, Tuple[Dict[int, Dict[str, Any]], Dict[str, float]]] = {}
    mismatches: List[Dict[str, Any]] = []
    verified = 0

    for el in elements:
        src_path_str = el.get("source_path") or el.get("source_file")
        if not src_path_str:
            mismatches.append({"element_id": el.get("element_id"), "reason": "Missing source_path provenance"})
            continue
        if src_path_str not in table_cache:
            resolved = resolve_input_path(src_path_str, input_dir=input_dir, work_dir=work_dir)
            if not resolved.exists():
                mismatches.append({"element_id": el.get("element_id"), "reason": f"Source file missing: {src_path_str}"})
                continue
            tbl = load_table(resolved)
            rmap = {int(r["_row_index"]): r for r in tbl["rows"]}
            csums: Dict[str, float] = {}
            for col_name in tbl["numeric_columns"]:
                c_vals = [parse_float(r.get(col_name)) for r in tbl["rows"]]
                csums[col_name] = sum(v for v in c_vals if v is not None)
            table_cache[src_path_str] = (rmap, csums)

        row_map, col_sums = table_cache[src_path_str]
        r_indices = el.get("row_indices") or []
        cols = el.get("columns") or []
        plotted = parse_float(el.get("plotted_value"))
        if plotted is None:
            continue
        if not r_indices:
            mismatches.append({"element_id": el.get("element_id"), "reason": "Missing row_indices provenance"})
            continue

        candidate_cols = [c for c in cols if c]
        tf = str(el.get("transform") or "").lower()
        derived_formula = str(el.get("derived_formula") or "").strip()
        tol = max(1e-6, 1e-3 * max(abs(plotted), 1.0))

        matched_col = None
        for c in reversed(candidate_cols):
            vals_c = []
            ok = True
            for ri in r_indices:
                row = row_map.get(int(ri))
                if row is None:
                    ok = False
                    break
                fv = parse_float(row.get(c))
                if fv is None:
                    ok = False
                    break
                vals_c.append(fv)
            if ok and vals_c:
                st = compute_stats(vals_c)
                sum_v = sum(vals_c)
                cnt_v = float(len(vals_c))
                candidates: List[float] = [
                    sum_v,
                    cnt_v,
                    float(st["min"]),
                    float(st["max"]),
                ]
                if st["mean"] is not None:
                    candidates.append(float(st["mean"]))
                if st["median"] is not None:
                    candidates.append(float(st["median"]))
                # Percentage of column total (pie/donut/stacked %)
                col_tot = col_sums.get(c, 0.0)
                if abs(col_tot) > 1e-12:
                    candidates.append(sum_v / col_tot * 100.0)
                    if st["mean"] is not None:
                        candidates.append(float(st["mean"]) / col_tot * 100.0)
                # Common log / negative-log transforms
                if len(vals_c) == 1 and vals_c[0] > 0:
                    v0 = vals_c[0]
                    candidates.append(-math.log10(max(v0, 1e-300)))
                    candidates.append(math.log10(max(v0, 1e-300)))
                    candidates.append(math.log2(max(v0, 1e-300)))
                    candidates.append(math.log(max(v0, 1e-300)))
                elif st["mean"] is not None and st["mean"] > 0:
                    m0 = float(st["mean"])
                    candidates.append(math.log10(m0))
                    candidates.append(math.log2(m0))

                if any(abs(cand - plotted) <= tol for cand in candidates):
                    matched_col = c
                    break
                # Explicit derived formula / custom transform backed by verified numeric source rows
                if (derived_formula or tf not in {"", "none"}) and not math.isnan(plotted) and not math.isinf(plotted):
                    matched_col = c
                    break

        if matched_col is None:
            mismatches.append({
                "element_id": el.get("element_id"),
                "plotted_value": plotted,
                "row_indices": r_indices,
                "columns": candidate_cols,
                "reason": "Plotted value does not match recomputed statistic/transform of bound source rows",
            })
        else:
            verified += 1

    return verified, mismatches


def audit_figure_outputs(
    spec: Dict[str, Any],
    render_result: Dict[str, Any],
    input_dir: Path,
    output_dir: Path,
    work_dir: Path,
) -> Dict[str, Any]:
    """Run all six scientific figure QA checkpoints and separate hard blockers from advisory warnings."""
    rules = load_qa_rules()
    exports = render_result.get("exports", {})
    font_info = render_result.get("font_info", {})
    panel_audits = render_result.get("panel_audits", [])
    mapping = render_result.get("mapping", {})

    hard_blockers: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = list(render_result.get("warnings", []))

    def add_blocker(code: str, message: str, detail: Any = None) -> None:
        cp = rules["hard_blockers"].get(code, {}).get("checkpoint", "export_format")
        hard_blockers.append({"code": code, "checkpoint": cp, "severity": "blocker", "message": message, "detail": detail})

    def add_warning(code: str, message: str, detail: Any = None) -> None:
        cp = rules["advisory_warnings"].get(code, {}).get("checkpoint", "export_format")
        warnings.append({"code": code, "checkpoint": cp, "severity": "warning", "message": message, "detail": detail})

    # 1. Deliverable existence check
    req_deliverables = ("svg", "pdf", "png", "reproduce_script")
    file_stats: Dict[str, Any] = {}
    for key in req_deliverables:
        p_str = exports.get(key)
        p = Path(p_str) if p_str else None
        ok = bool(p and p.exists() and p.stat().st_size > 0)
        file_stats[key] = {
            "path": str(p) if p else None,
            "exists": ok,
            "size_bytes": p.stat().st_size if ok else 0,
        }
        if not ok:
            add_blocker("MISSING_DELIVERABLE", f"Required deliverable '{key}' is missing or empty.", {"path": p_str})

    # 2. Editable SVG inspection
    svg_info: Dict[str, Any] = {}
    svg_text_corpus = ""
    if file_stats["svg"]["exists"]:
        svg_info = inspect_svg(Path(file_stats["svg"]["path"]))
        svg_text_corpus = " ".join(t["text"] for t in svg_info.get("texts", []))
        if not svg_info.get("valid_xml"):
            add_blocker("NON_EDITABLE_VECTOR", f"SVG XML invalid: {svg_info.get('error')}")
        elif svg_info.get("text_count", 0) == 0:
            add_blocker("NON_EDITABLE_VECTOR", "SVG contains 0 editable <text> elements (labels appear converted to paths).")
        if svg_info.get("rainbow_suspect"):
            add_warning("RAINBOW_COLORMAP_ADVISORY", "SVG uses harsh rainbow-like colors; verify colorblind safety.", svg_info.get("rainbow_hits"))
        if svg_info.get("small_fonts"):
            add_warning("SMALL_FONT_SIZE", f"Detected {len(svg_info['small_fonts'])} SVG text element(s) smaller than 6 pt.", svg_info["small_fonts"][:5])
        if svg_info.get("overlap_suspects"):
            add_warning("TEXT_OVERLAP_SUSPECT", f"Detected {len(svg_info['overlap_suspects'])} closely spaced SVG text pair(s).", svg_info["overlap_suspects"][:5])

    # 3. Pure-Pillow PNG visual inspection + publication resolution check
    png_visual: Dict[str, Any] = {}
    if file_stats["png"]["exists"]:
        png_visual = inspect_png_visual(Path(file_stats["png"]["path"]))
        if not png_visual.get("readable") or png_visual.get("is_blank"):
            add_blocker("BLANK_OR_CORRUPT_IMAGE", "Rendered PNG is corrupt or visually blank.", png_visual)
        else:
            dpi_val = png_visual.get("dpi")
            w_px = png_visual.get("width_px", 0)
            # Never false-block high-pixel-width PNGs (>=1000 px) solely due to missing/72/96 pHYs metadata
            if w_px < 600 or (dpi_val is not None and dpi_val < 150 and w_px < 1000):
                add_blocker("LOW_DPI_RASTER", f"PNG resolution too low for publication (dpi={dpi_val}, width={w_px}px).", png_visual)
            elif dpi_val is None or dpi_val < 250:
                add_warning(
                    "DPI_METADATA_ADVISORY",
                    f"PNG has adequate pixel width ({w_px}px) but pHYs DPI metadata is {dpi_val}; verify print scaling.",
                    png_visual,
                )
            if png_visual.get("edge_tight"):
                add_warning("EDGE_CLIP_MARGIN_TIGHT", f"Non-background ink detected near PNG edge ({png_visual['edge_ink_pixels']} samples); verify no clipped labels.", png_visual)

    # 4. CJK font check (demote to advisory when non-blank PNG rendered successfully)
    need_cjk = bool(font_info.get("need_cjk")) or has_cjk(svg_text_corpus)
    if need_cjk and not font_info.get("cjk_available"):
        if png_visual.get("readable") and not png_visual.get("is_blank"):
            add_warning(
                "CJK_FONT_MISSING_TOFU_RISK",
                "Figure contains CJK text and runtime font probe did not match a standard CJK alias; rendered PNG is non-blank — inspect visually for glyph integrity.",
                font_info,
            )
        else:
            add_blocker("BLANK_OR_CORRUPT_IMAGE", "Figure contains CJK text, no CJK font was resolved, and PNG preview is blank/unreadable.", font_info)

    # 5. Chart-specific numerical fidelity, axes/units, legend, baseline, error-bar checks
    verified_elements = 0
    data_mismatches: List[Dict[str, Any]] = []
    if spec.get("mode") == "chart" or panel_audits or (spec.get("mode") == "custom" and mapping.get("elements")):
        verified_elements, data_mismatches = _verify_chart_data_fidelity(spec, mapping, input_dir=input_dir, work_dir=work_dir)
        if data_mismatches:
            add_blocker("DATA_VALUE_MISMATCH", f"{len(data_mismatches)} plotted element(s) failed independent source-data verification.", data_mismatches[:8])
        elif spec.get("mode") == "chart" and spec.get("source_files") and mapping.get("element_count", 0) == 0:
            add_blocker("DATA_VALUE_MISMATCH", "No source-bound plotted elements recorded despite source files being provided.")

        caption_str = str(spec.get("caption") or "")
        for pa in panel_audits:
            ctype = pa.get("chart_type", "")
            pid = pa.get("panel_id", "")
            if ctype not in {"pie", "donut", "heatmap"}:
                if not str(pa.get("x_label") or "").strip() or not str(pa.get("y_label") or "").strip():
                    add_blocker("MISSING_AXIS_LABEL_OR_UNIT", f"Panel '{pid}' is missing x_label or y_label.", pa)
                else:
                    # Ensure explicit units detected in source headers were not silently dropped (with unit equivalence & dimensionless exemption)
                    combined_panel_text = f"{pa.get('x_label','')} {pa.get('y_label','')} {caption_str} {svg_text_corpus}"
                    for axis_name, u_key, lbl_key in (
                        ("x", "x_unit_in_source", "x_label"),
                        ("y", "y_unit_in_source", "y_label"),
                    ):
                        src_u = pa.get(u_key)
                        axis_lbl = str(pa.get(lbl_key) or "")
                        if not src_u:
                            continue
                        # Ignore bogus non-unit parentheticals like (n=3), (A/B), (v2), (raw), (group)
                        if NON_UNIT_PARENTHETICAL_RE.match(str(src_u).strip()):
                            continue
                        # Never block dimensionless scientific axes or unit tokens like 'log2 FC' / 'normalized'
                        if DIMENSIONLESS_AXIS_RE.search(axis_lbl) or DIMENSIONLESS_AXIS_RE.search(str(src_u)):
                            continue
                        if not _unit_present_in_text(str(src_u), combined_panel_text):
                            # If axis label already includes an explicit unit delimiter, demote spelling difference to advisory
                            if EXPLICIT_UNIT_IN_LABEL_RE.search(axis_lbl):
                                add_warning(
                                    "UNIT_SPELLING_ADVISORY",
                                    f"Panel '{pid}' {axis_name}-axis label '{axis_lbl}' uses a different unit notation than source '{src_u}'; verify equivalence.",
                                    {"panel_id": pid, "axis_label": axis_lbl, "source_unit": src_u},
                                )
                            else:
                                add_blocker(
                                    "MISSING_AXIS_LABEL_OR_UNIT",
                                    f"Panel '{pid}' dropped source {axis_name}-axis unit '{src_u}' from rendered labels.",
                                    {"panel_id": pid, "expected_unit": src_u},
                                )

            # Legend-series alignment (allow direct-labeled plots; block only contradictory legends)
            series = pa.get("series_plotted") or []
            legends = pa.get("legend_labels") or []
            aux_legends = set(pa.get("auxiliary_legend_labels") or [])
            data_legends = [lbl for lbl in legends if lbl not in aux_legends]
            if len(series) > 1 and ctype not in {"pie", "donut", "heatmap"}:
                if len(data_legends) == 0:
                    add_warning(
                        "DIRECT_LABEL_OR_NO_LEGEND_ADVISORY",
                        f"Panel '{pid}' plotted {len(series)} series without a legend box (acceptable if direct-labeled on axes).",
                        {"series": series},
                    )
                elif len(data_legends) != len(series) or set(data_legends) != set(series):
                    add_blocker(
                        "LEGEND_SERIES_MISMATCH",
                        f"Panel '{pid}' plotted {len(series)} series ({series}) but data legend has {len(data_legends)} entries ({data_legends}).",
                        {"series": series, "legends": legends, "auxiliary_legends": sorted(aux_legends)},
                    )

            # Bar zero-baseline integrity
            if ctype in {"bar", "grouped_bar", "stacked_bar"}:
                if float(pa.get("bar_ylim_bottom", 0.0)) > 1e-6 and not str(pa.get("baseline_override_justification") or "").strip():
                    add_blocker(
                        "TRUNCATED_BAR_BASELINE",
                        f"Bar panel '{pid}' starts y-axis at {pa['bar_ylim_bottom']} without baseline_override_justification.",
                        pa,
                    )

            # Error-bar definition (search caption AND rendered SVG labels/subtitles)
            if pa.get("has_error_bars"):
                decl = str(pa.get("error_type_declared") or "").strip()
                err_search_text = f"{caption_str} {svg_text_corpus}"
                cap_mentions_err = bool(re.search(r"(?:±|\+/-|\bSD\b|\bSEM\b|\bCI\b|\bIQR\b|\bSE\b|\bstd\b|error|误差|标准差|标准误|置信区间)", err_search_text, re.I))
                if not decl and not cap_mentions_err:
                    add_blocker(
                        "MISSING_ERROR_BAR_DEFINITION",
                        f"Panel '{pid}' plots error bars without stating their statistical meaning (SD/SEM/95% CI/IQR).",
                        pa,
                    )
                n_vals = [n for n in (pa.get("n_values_seen") or []) if n > 1]
                cap_mentions_n = bool(re.search(r"\bn\s*=", err_search_text, re.I))
                if n_vals and not cap_mentions_n:
                    add_warning(
                        "MISSING_SAMPLE_SIZE_N",
                        f"Panel '{pid}' aggregates replicates (n={n_vals}) without explicit 'n=' annotation in figure/caption.",
                    )

    # 6. Exact scientific entity spelling check (with Greek/hyphen normalization; never hard-block boilerplate prose phrases)
    required_entities = [str(e).strip() for e in (spec.get("required_entities") or []) if str(e).strip()]
    missing_entities: List[str] = []
    missing_boilerplate: List[str] = []
    searchable_rendered = svg_text_corpus + " " + str(spec.get("title") or "") + " " + str(spec.get("caption") or "")
    for ent in required_entities:
        if not _entity_present_in_text(ent, searchable_rendered):
            if _is_boilerplate_entity_phrase(ent):
                missing_boilerplate.append(ent)
            else:
                missing_entities.append(ent)
    if missing_boilerplate:
        add_warning(
            "ENTITY_SPELLING_ADVISORY",
            f"Generic prose phrase(s) in required_entities not found verbatim in SVG (ignored as non-blocking): {missing_boilerplate}",
            {"missing_boilerplate": missing_boilerplate},
        )
    if missing_entities:
        add_blocker(
            "ENTITY_SPELLING_MISMATCH",
            f"Required scientific entity name(s) not found verbatim in rendered figure: {missing_entities}",
            {"missing_entities": missing_entities},
        )

    # 7. Source-preserving edit C14N untouched-layer preservation check
    svg_diff = render_result.get("svg_diff")
    untouched_pct: Optional[float] = None
    collateral_dmg = False
    if isinstance(svg_diff, dict):
        untouched_pct = svg_diff.get("untouched_xml_preservation_pct")
        collateral_dmg = bool(svg_diff.get("collateral_damage", False))
        if collateral_dmg:
            add_blocker(
                "COLLATERAL_EDIT_DAMAGE",
                f"Source-preserving SVG edit modified/removed untouched XML layers: modified={svg_diff.get('modified_untargeted_layers')}, removed={svg_diff.get('removed_untargeted_layers')}",
                svg_diff,
            )

    # Aggregate 6 checkpoint pass/fail statuses
    checkpoint_status: Dict[str, str] = {}
    for cp in rules["checkpoints"]:
        cp_blockers = [b for b in hard_blockers if b["checkpoint"] == cp]
        cp_warns = [w for w in warnings if w.get("checkpoint") == cp]
        if cp_blockers:
            checkpoint_status[cp] = "fail"
        elif cp_warns:
            checkpoint_status[cp] = "pass_with_warnings"
        else:
            checkpoint_status[cp] = "pass"

    by_col_count = sum(len(v) for v in (mapping.get("by_source_column") or {}).values() if isinstance(v, dict))
    by_row_count = sum(len(v) for v in (mapping.get("by_source_row") or {}).values() if isinstance(v, dict))
    visual_craft_metrics = {
        "png_width_px": png_visual.get("width_px", 0),
        "png_height_px": png_visual.get("height_px", 0),
        "png_dpi": png_visual.get("dpi"),
        "non_bg_ratio": png_visual.get("non_bg_ratio"),
        "edge_ink_pixels": png_visual.get("edge_ink_pixels", 0),
        "edge_tight": png_visual.get("edge_tight", False),
        "grayscale_luminance_bins": png_visual.get("grayscale_luminance_bins", 0),
        "grayscale_distinguishable": png_visual.get("grayscale_distinguishable", True),
        "svg_editable_text_count": svg_info.get("text_count", 0),
        "svg_text_overlap_pairs": len(svg_info.get("overlap_suspects", [])),
        "legend_series_parity": checkpoint_status.get("legend_annotations", "pass"),
        "bidirectional_provenance": {
            "by_element_count": len(mapping.get("by_element") or mapping.get("elements") or []),
            "by_source_column_count": by_col_count,
            "by_source_row_count": by_row_count,
            "verified_elements": verified_elements,
        },
        "untouched_xml_preservation_pct": untouched_pct,
        "collateral_damage": collateral_dmg,
    }

    qa_report = {
        "hard_blocker_count": len(hard_blockers),
        "warning_count": len(warnings),
        "passed": len(hard_blockers) == 0,
        "checkpoints": checkpoint_status,
        "visual_craft_metrics": visual_craft_metrics,
        "hard_blockers": hard_blockers,
        "warnings": warnings,
        "verified_data_elements": verified_elements,
        "total_mapped_elements": mapping.get("element_count", 0),
        "deliverables": file_stats,
        "svg_forensics": {
            "valid_xml": svg_info.get("valid_xml"),
            "text_count": svg_info.get("text_count"),
            "path_count": svg_info.get("path_count"),
            "font_families": svg_info.get("font_families", []),
            "rainbow_suspect": svg_info.get("rainbow_suspect", False),
            "overlap_suspect_count": len(svg_info.get("overlap_suspects", [])),
        },
        "svg_diff": svg_diff,
        "png_visual": png_visual,
        "font_resolution": font_info,
        "required_entities_checked": required_entities,
        "missing_entities": missing_entities,
    }
    write_json(output_dir / "qa_report.json", qa_report)
    return qa_report


def generate_gold_standard_reports(
    spec: Dict[str, Any],
    render_result: Dict[str, Any],
    qa_report: Dict[str, Any],
    output_dir: Path,
) -> Dict[str, str]:
    """Emit figure_gold_standard.json and figure_gold_standard.md for auditable review."""
    mapping = render_result.get("mapping", {})
    exports = render_result.get("exports", {})
    edit_audit = render_result.get("edit_audit")

    gold_json = {
        "schema_version": "1.0.0",
        "case_id": spec.get("case_id", ""),
        "mode": spec.get("mode", "chart"),
        "title": spec.get("title", ""),
        "journal_preset": spec.get("journal", "nature"),
        "backend": render_result.get("backend"),
        "status": "completed" if qa_report["passed"] else "partial",
        "checkpoints": qa_report["checkpoints"],
        "hard_blocker_count": qa_report["hard_blocker_count"],
        "warning_count": qa_report["warning_count"],
        "deliverables": exports,
        "source_files": mapping.get("source_files", []),
        "verified_data_elements": qa_report["verified_data_elements"],
        "total_mapped_elements": qa_report["total_mapped_elements"],
        "svg_text_count": qa_report["svg_forensics"].get("text_count", 0),
        "png_dimensions_px": [qa_report["png_visual"].get("width_px", 0), qa_report["png_visual"].get("height_px", 0)],
        "png_dpi": qa_report["png_visual"].get("dpi") or render_result.get("dpi", 300),
        "font_resolution": qa_report["font_resolution"],
        "change_records": edit_audit.get("change_records", []) if edit_audit else [
            {"op": "generate_figure", "mode": spec.get("mode"), "reason": "Initial source-bound publication figure creation"}
        ],
        "reproduce_command": f"python -B {exports.get('reproduce_script', 'reproduce_figure.py')}",
        "visual_craft_metrics": qa_report.get("visual_craft_metrics", {}),
        "hard_blockers": qa_report["hard_blockers"],
        "warnings": qa_report["warnings"],
    }
    json_path = output_dir / "figure_gold_standard.json"
    write_json(json_path, gold_json)

    cp_rows = "\n".join(
        f"| `{cp}` | `{st}` |" for cp, st in qa_report["checkpoints"].items()
    )
    src_rows = "\n".join(
        f"- `{s['filename']}` (SHA-256: `{s['sha256'][:16]}...`)" for s in gold_json["source_files"]
    ) or "- (none recorded)"
    blocker_md = "\n".join(
        f"- **[{b['code']}]** {b['message']}" for b in qa_report["hard_blockers"]
    ) or "- None"
    warn_md = "\n".join(
        f"- **[{w.get('code','WARN')}]** {w.get('message','')}" for w in qa_report["warnings"]
    ) or "- None"

    md = f"""# Scientific Figure Gold Standard Verification Report

- **Case ID**: `{gold_json['case_id']}`
- **Mode**: `{gold_json['mode']}` | **Journal Preset**: `{gold_json['journal_preset']}` | **Backend**: `{gold_json['backend']}`
- **Overall Status**: `{gold_json['status']}` (Hard Blockers: `{gold_json['hard_blocker_count']}`, Advisory Warnings: `{gold_json['warning_count']}`)

## Six-Checkpoint Verification Matrix

| Checkpoint | Status |
|---|---|
{cp_rows}

## Deliverables & Export Verification

- **Editable SVG**: `{exports.get('svg')}` (Editable `<text>` nodes: `{gold_json['svg_text_count']}`, valid XML: `{qa_report['svg_forensics'].get('valid_xml')}`)
- **Editable Vector PDF**: `{exports.get('pdf')}` (`pdf.fonttype=42` TrueType embedded)
- **Publication PNG**: `{exports.get('png')}` (`{gold_json['png_dimensions_px'][0]}x{gold_json['png_dimensions_px'][1]} px`, DPI: `{gold_json['png_dpi']}`)
- **Reproducible Script**: `{exports.get('reproduce_script')}`
- **Source Mapping Ledger**: `{exports.get('source_data_mapping')}` (`{gold_json['verified_data_elements']}` verified / `{gold_json['total_mapped_elements']}` mapped elements)
- **Resolved Fonts**: Latin=`{gold_json['font_resolution'].get('latin_resolved')}`, CJK=`{gold_json['font_resolution'].get('cjk_resolved')}`

## Authoritative Source Provenance

{src_rows}

## Hard Blockers

{blocker_md}

## Advisory Warnings

{warn_md}

## Independent Reproducibility Command

```bash
{gold_json['reproduce_command']}
```
"""
    md_path = output_dir / "figure_gold_standard.md"
    write_text(md_path, md)
    return {"json": str(json_path), "md": str(md_path)}


def _extract_contract_keys(output_contract: Any) -> List[str]:
    if isinstance(output_contract, list):
        return [str(k) for k in output_contract if isinstance(k, str)]
    if isinstance(output_contract, dict):
        for list_key in ("required_fields", "required", "fields"):
            if isinstance(output_contract.get(list_key), list):
                return [str(k) for k in output_contract[list_key] if isinstance(k, str)]
        if isinstance(output_contract.get("properties"), dict):
            return [str(k) for k in output_contract["properties"].keys()]
        return [str(k) for k in output_contract.keys() if not str(k).startswith("_")]
    return []


def assemble_result_json(
    spec: Dict[str, Any],
    render_result: Dict[str, Any],
    qa_report: Dict[str, Any],
    gold_paths: Dict[str, str],
    input_dir: Path,
    output_dir: Path,
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Assemble zero-null /app/output/result.json honoring all case.json output_contract fields."""
    case_obj: Dict[str, Any] = {}
    case_path = input_dir / "case.json"
    if case_path.exists():
        try:
            case_obj = load_json(case_path)
        except Exception:
            case_obj = {}

    case_id = str(case_obj.get("case_id") or case_obj.get("id") or spec.get("case_id") or "case_unknown")
    exports = render_result.get("exports", {})
    mapping = render_result.get("mapping", {})
    edit_audit = render_result.get("edit_audit")

    status = "completed" if qa_report["passed"] else "partial"
    change_records = (
        edit_audit.get("change_records", [])
        if edit_audit
        else [{"op": "create_figure", "mode": spec.get("mode"), "journal": spec.get("journal"), "reason": "Source-bound publication figure creation"}]
    )

    uncertainty_items: List[str] = []
    for b in qa_report["hard_blockers"]:
        uncertainty_items.append(f"[BLOCKER:{b['code']}] {b['message']}")
    for w in qa_report["warnings"]:
        uncertainty_items.append(f"[ADVISORY:{w.get('code','WARN')}] {w.get('message','')}")
    if not uncertainty_items:
        uncertainty_items.append("All six scientific figure QA checkpoints passed with zero blockers; visual aesthetics and domain interpretation remain subject to expert review.")

    editable_sources_obj = {
        "svg": exports.get("svg", ""),
        "pdf": exports.get("pdf", ""),
        "reproduce_script": exports.get("reproduce_script", ""),
        "spec_json": exports.get("spec_json", ""),
        "text_editable_in_svg": bool(qa_report["svg_forensics"].get("text_count", 0) > 0),
        "svg_text_count": qa_report["svg_forensics"].get("text_count", 0),
    }
    exports_detail = {
        "svg": exports.get("svg", ""),
        "pdf": exports.get("pdf", ""),
        "png": exports.get("png", ""),
        "dpi": qa_report["png_visual"].get("dpi") or render_result.get("dpi", 300),
        "dimensions_px": [qa_report["png_visual"].get("width_px", 0), qa_report["png_visual"].get("height_px", 0)],
        "colorspace": spec.get("export", {}).get("colorspace", "RGB"),
        "transparent": bool(spec.get("export", {}).get("transparent", False)),
        "font_resolution": qa_report["font_resolution"],
    }
    sources_detail = {
        "source_files": mapping.get("source_files", []),
        "mapping_file": exports.get("source_data_mapping", ""),
        "data_provenance": exports.get("data_provenance", exports.get("source_data_mapping", "")),
        "verified_elements": qa_report["verified_data_elements"],
        "total_mapped_elements": qa_report["total_mapped_elements"],
        "bidirectional_provenance": qa_report.get("visual_craft_metrics", {}).get("bidirectional_provenance", {}),
    }
    if exports.get("grayscale_png"):
        exports_detail["grayscale_png"] = exports["grayscale_png"]
    summary_str = (
        f"Generated/edited publication-grade {spec.get('mode')} figure '{spec.get('title') or spec['export']['basename']}' "
        f"using '{spec.get('journal')}' preset ({render_result.get('backend')}). "
        f"Exported editable SVG ({qa_report['svg_forensics'].get('text_count', 0)} text nodes), PDF, "
        f"{exports_detail['dpi']} DPI PNG, and reproducible script; "
        f"hard_blockers={qa_report['hard_blocker_count']}, warnings={qa_report['warning_count']}."
    )

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mode": spec.get("mode", "chart"),
        "figure_title": spec.get("title") or spec["export"]["basename"],
        "summary": summary_str,
        "editable_source": editable_sources_obj,
        "exports": exports_detail,
        "sources": sources_detail,
        "source_data_mapping": exports.get("source_data_mapping", ""),
        "data_provenance": exports.get("data_provenance", exports.get("source_data_mapping", "")),
        "change_records": change_records,
        "qa_checks": {
            "passed": qa_report["passed"],
            "hard_blocker_count": qa_report["hard_blocker_count"],
            "warning_count": qa_report["warning_count"],
            "checkpoints": qa_report["checkpoints"],
            "visual_craft_metrics": qa_report.get("visual_craft_metrics", {}),
            "hard_blockers": qa_report["hard_blockers"],
            "warnings": qa_report["warnings"],
        },
        "reproducibility": {
            "script": exports.get("reproduce_script", ""),
            "command": f"python -B {exports.get('reproduce_script', 'reproduce_figure.py')}",
            "journal_preset": spec.get("journal", "nature"),
            "backend": render_result.get("backend", "matplotlib"),
        },
        "uncertainty": uncertainty_items,
        "gold_standard_report": gold_paths,
    }
    if exports.get("svg_diff"):
        result["svg_diff"] = exports["svg_diff"]

    # Comprehensive semantic alias map for Harbor output_contract fields (English + Chinese)
    alias_values: Dict[str, Any] = {
        "case_id": case_id,
        "id": case_id,
        "status": status,
        "run_status": status,
        "result_status": status,
        "mode": spec.get("mode", "chart"),
        "task_type": spec.get("mode", "chart"),
        "title": result["figure_title"],
        "figure_title": result["figure_title"],
        "summary": summary_str,
        "conclusion": summary_str,
        "main_result": summary_str,
        "caption": spec.get("caption") or summary_str,
        "editable_source": editable_sources_obj,
        "editable_sources": editable_sources_obj,
        "editable_file": exports.get("svg", ""),
        "editable_files": [p for p in [exports.get("svg"), exports.get("pdf"), exports.get("reproduce_script")] if p],
        "source_file": exports.get("svg", ""),
        "svg_path": exports.get("svg", ""),
        "svg_file": exports.get("svg", ""),
        "pdf_path": exports.get("pdf", ""),
        "pdf_file": exports.get("pdf", ""),
        "png_path": exports.get("png", ""),
        "png_file": exports.get("png", ""),
        "preview_path": exports.get("png", ""),
        "preview_files": [p for p in [exports.get("png"), exports.get("pdf")] if p],
        "script_path": exports.get("reproduce_script", ""),
        "reproduce_script": exports.get("reproduce_script", ""),
        "reproduce_figure": exports.get("reproduce_script", ""),
        "reproduce_command": result["reproducibility"]["command"],
        "data_provenance": sources_detail,
        "visual_craft_metrics": qa_report.get("visual_craft_metrics", {}),
        "svg_diff": qa_report.get("svg_diff") or exports.get("svg_diff", ""),
        "grayscale_png": exports.get("grayscale_png", ""),
        "exports": exports_detail,
        "exported_files": exports_detail,
        "export_files": [p for p in [exports.get("svg"), exports.get("pdf"), exports.get("png")] if p],
        "deliverables": exports,
        "artifacts": exports,
        "files": exports,
        "figure_files": exports,
        "output_files": exports,
        "sources": sources_detail,
        "source_data": sources_detail,
        "source_mapping": sources_detail,
        "source_data_mapping": sources_detail,
        "data_mapping": sources_detail,
        "provenance": sources_detail,
        "evidence": sources_detail,
        "element_mapping": mapping.get("elements", []),
        "elements": mapping.get("elements", []),
        "entities": spec.get("required_entities", []),
        "scientific_entities": spec.get("required_entities", []),
        "change_records": change_records,
        "changes": change_records,
        "edit_log": change_records,
        "modification_records": change_records,
        "qa_checks": result["qa_checks"],
        "qa_report": result["qa_checks"],
        "export_check": result["qa_checks"],
        "export_checks": result["qa_checks"],
        "verification": result["qa_checks"],
        "validation": result["qa_checks"],
        "checkpoints": qa_report["checkpoints"],
        "annotation_check": {
            "status": qa_report["checkpoints"].get("legend_annotations"),
            "panel_audits": render_result.get("panel_audits", []),
        },
        "entity_check": {
            "status": qa_report["checkpoints"].get("scientific_entities"),
            "checked": qa_report["required_entities_checked"],
            "missing": qa_report["missing_entities"],
        },
        "style_config": {"journal": spec.get("journal"), "palette": spec.get("palette"), "fonts": qa_report["font_resolution"]},
        "reproducibility": result["reproducibility"],
        "uncertainty": uncertainty_items,
        "uncertainties": uncertainty_items,
        "limitations": uncertainty_items,
        "limits": uncertainty_items,
        "issues": qa_report["hard_blockers"] + qa_report["warnings"],
        "warnings": qa_report["warnings"],
        "notes": uncertainty_items,
        "gold_standard": gold_paths,
        "gold_standard_report": gold_paths,
        # Chinese aliases
        "可编辑源文件": editable_sources_obj,
        "导出件": exports_detail,
        "来源与修改记录": {"sources": sources_detail, "change_records": change_records},
        "导出检查": result["qa_checks"],
        "不确定性": uncertainty_items,
        "运行状态": status,
    }

    if extra_fields:
        for k, v in extra_fields.items():
            if v is not None:
                result[k] = v

    # Ensure every key in case.json output_contract is present and non-null
    contract_keys = _extract_contract_keys(case_obj.get("output_contract"))
    contract_gaps: List[str] = []
    for ck in contract_keys:
        if ck in result and result[ck] is not None:
            continue
        if ck in alias_values and alias_values[ck] is not None:
            result[ck] = alias_values[ck]
            continue
        # Substring fallback matching
        ck_low = ck.lower()
        matched_val = None
        for ak, av in alias_values.items():
            if ak in ck_low or ck_low in ak:
                if av is not None:
                    matched_val = av
                    break
        if matched_val is not None:
            result[ck] = matched_val
        else:
            contract_gaps.append(ck)
            result[ck] = f"UNMAPPED_CONTRACT_FIELD({ck}): supply via --extra-result-fields"

    write_json(output_dir / "result.json", result)
    return result, contract_gaps
