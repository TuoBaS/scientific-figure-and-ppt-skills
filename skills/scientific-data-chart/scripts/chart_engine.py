#!/usr/bin/env python3
"""Publication-grade scientific data chart engine with bidirectional source-data binding."""

from __future__ import annotations

import hashlib
import json
import math
import re
import textwrap
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

from common_io import (
    compute_ols,
    compute_stats,
    convert_svg_to_pdf_and_png,
    discover_fonts,
    export_figure_pptx,
    has_cjk,
    load_presets,
    load_table,
    parse_float,
    resolve_input_path,
    t_critical_95,
    write_json,
    write_text,
)


def _format_panel_tag(idx: int, style: str) -> str:
    letter_low = chr(97 + (idx % 26))
    letter_up = chr(65 + (idx % 26))
    if style == "uppercase_bold":
        return letter_up
    if style == "paren_lowercase":
        return f"({letter_low})"
    if style == "paren_uppercase":
        return f"({letter_up})"
    return letter_low


def _deterministic_jitter(key: str, idx: int, spread: float) -> float:
    h = hashlib.md5(f"{key}_{idx}".encode("utf-8")).hexdigest()
    u = int(h[:8], 16) / 0xFFFFFFFF
    return (u - 0.5) * 2.0 * spread


def _filter_rows(rows: List[Dict[str, Any]], filters: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not filters:
        return rows
    out = []
    for r in rows:
        keep = True
        for col, expected in filters.items():
            val = str(r.get(col, "")).strip()
            if isinstance(expected, list):
                if val not in {str(x).strip() for x in expected}:
                    keep = False
                    break
            else:
                if val != str(expected).strip():
                    keep = False
                    break
        if keep:
            out.append(r)
    return out


def _format_axis_label(label: Optional[str], unit: Optional[str], fallback_col: Optional[str]) -> str:
    base = (label or fallback_col or "").strip()
    u = (unit or "").strip()
    if u and u not in base:
        return f"{base} ({u})"
    return base


def _wrap_tick_label(txt: str, max_chars: int = 16) -> str:
    s = str(txt)
    if len(s) <= max_chars or "\n" in s:
        return s
    return "\n".join(textwrap.wrap(s, width=max_chars, break_long_words=False))


def _apply_cat_xticks(ax: Any, positions: Any, raw_labels: List[str], explicit_rot: Optional[float] = None) -> None:
    """Set categorical x-ticks with automatic 30-degree right-aligned rotation for long/many labels."""
    clean_lbls = [str(x) for x in raw_labels]
    max_line = max((max((len(ln) for ln in s.splitlines()), default=0) for s in clean_lbls), default=0)
    if explicit_rot is not None:
        rot = float(explicit_rot)
    elif len(clean_lbls) >= 5 or max_line >= 12:
        rot = 30.0
    else:
        rot = 0.0

    disp = [
        _wrap_tick_label(s, 22 if rot > 0 else 16)
        for s in clean_lbls
    ]
    ax.set_xticks(positions)
    if rot > 0:
        ax.set_xticklabels(disp, rotation=rot, ha="right", rotation_mode="anchor")
    else:
        ax.set_xticklabels(disp, rotation=0)


def _resolve_palette(presets_doc: Dict[str, Any], preset: Dict[str, Any], spec: Dict[str, Any]) -> List[str]:
    pal_name = spec.get("palette") or preset.get("palette") or "okabe_ito"
    if isinstance(pal_name, list) and pal_name:
        return [str(c) for c in pal_name]
    pal = presets_doc["palettes"].get(str(pal_name), presets_doc["palettes"]["okabe_ito"])
    return list(pal["colors"])


def _aggregate_series(
    rows: List[Dict[str, Any]],
    x_col: str,
    y_col: str,
    yerr_col: Optional[str],
    aggregate: str,
    is_x_numeric: bool,
) -> List[Dict[str, Any]]:
    """Group rows by x_col (preserving first-seen order or numeric sort) with exact row_indices."""
    buckets: Dict[Any, List[Dict[str, Any]]] = {}
    order: List[Any] = []
    for r in rows:
        xv_raw = r.get(x_col, "")
        yv = parse_float(r.get(y_col))
        if yv is None:
            continue
        if is_x_numeric:
            x_key = parse_float(xv_raw)
            if x_key is None:
                continue
        else:
            x_key = str(xv_raw).strip()
            if x_key == "":
                continue
        if x_key not in buckets:
            buckets[x_key] = []
            order.append(x_key)
        buckets[x_key].append(r)

    if is_x_numeric:
        order.sort()

    entries: List[Dict[str, Any]] = []
    for x_key in order:
        grp = buckets[x_key]
        vals = [parse_float(r.get(y_col)) for r in grp]
        vals_clean = [v for v in vals if v is not None]
        row_ids = [int(r.get("_row_index", -1)) for r in grp]
        st = compute_stats(vals_clean)

        if aggregate == "mean_sd":
            y_plot = st["mean"]
            err_val = st["sd"] if st["n"] >= 2 else 0.0
            err_kind = "SD"
        elif aggregate == "mean_sem":
            y_plot = st["mean"]
            err_val = st["sem"] if st["n"] >= 2 else 0.0
            err_kind = "SEM"
        elif aggregate == "mean_ci95":
            y_plot = st["mean"]
            err_val = st["ci95"] if st["n"] >= 2 else 0.0
            err_kind = "95% CI"
        elif aggregate == "median_iqr":
            y_plot = st["median"]
            err_val = (st["iqr"] / 2.0) if st["iqr"] is not None else 0.0
            err_kind = "IQR"
        else:
            y_plot = st["mean"] if len(vals_clean) > 1 else vals_clean[0]
            if yerr_col:
                errs = [parse_float(r.get(yerr_col)) for r in grp]
                errs_clean = [e for e in errs if e is not None]
                err_val = errs_clean[0] if errs_clean else None
                err_kind = yerr_col
            else:
                err_val = None
                err_kind = ""

        entries.append({
            "x": x_key,
            "y": y_plot,
            "err": err_val,
            "err_kind": err_kind,
            "n": st["n"],
            "stats": st,
            "raw_values": vals_clean,
            "row_indices": row_ids,
        })
    return entries


def _write_reproduce_script(
    script_path: Path,
    spec_filename: str,
    input_dir: Path,
    output_dir: Path,
    source_hashes: Dict[str, str],
    export_meta: Optional[Dict[str, Any]] = None,
) -> None:
    hash_lines = "\n".join(f"#   {k}: sha256={v}" for k, v in sorted(source_hashes.items()))
    exp_str = json.dumps(export_meta or {}, ensure_ascii=False)
    hashes_json = json.dumps(source_hashes, ensure_ascii=False, indent=2)
    code = f'''#!/usr/bin/env python3
"""Standalone portable reproducible figure generation script.

Authoritative source file digests verified at generation time:
{hash_lines or "#   (none)"}
Export configuration: {exp_str}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED_SOURCE_HASHES = {hashes_json}


def _resolve_skill_scripts() -> Path:
    candidates = [
        Path(os.environ["WEEKLY_SKILL_SCRIPTS"]) if os.environ.get("WEEKLY_SKILL_SCRIPTS") else None,
        Path("/skills/weekly-skill/scripts"),
        Path(r"{Path(__file__).resolve().parent}"),
        HERE / "scripts",
        HERE,
    ]
    for cand in candidates:
        if cand is not None and (cand / "chart_engine.py").exists():
            return cand
    raise FileNotFoundError("Could not locate chart_engine.py; set WEEKLY_SKILL_SCRIPTS.")


def _verify_source_digests(input_dir: Path) -> None:
    for fname, expected in EXPECTED_SOURCE_HASHES.items():
        for cand in (input_dir / fname, input_dir / "materials" / fname, input_dir / "data" / fname):
            if cand.exists():
                actual = hashlib.sha256(cand.read_bytes()).hexdigest()
                status = "OK" if actual == expected else f"CHANGED(actual={{actual[:12]}})"
                print(f"[DIGEST] {{fname}}: {{status}}")
                break


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce publication scientific figure deterministically.")
    parser.add_argument("--input-dir", default=r"{str(input_dir.resolve())}", help="Directory containing source data files.")
    parser.add_argument("--output-dir", default=str(HERE), help="Directory to write reproduced outputs.")
    args = parser.parse_args()

    skill_scripts = _resolve_skill_scripts()
    if str(skill_scripts) not in sys.path:
        sys.path.insert(0, str(skill_scripts))

    from common_io import normalize_figure_spec
    from chart_engine import render_chart_figure

    in_dir = Path(args.input_dir)
    out_dir = Path(args.output_dir)
    _verify_source_digests(in_dir)

    spec_path = HERE / "{spec_filename}"
    raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec = normalize_figure_spec(raw_spec)
    res = render_chart_figure(spec=spec, input_dir=in_dir, output_dir=out_dir, work_dir=out_dir)
    print(json.dumps(res["exports"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text(script_path, code)


def _render_chart_stdlib_svg(
    spec: Dict[str, Any],
    panel_records: List[Dict[str, Any]],
    colors: List[str],
    font_stack: List[str],
    svg_path: Path,
) -> Dict[str, Any]:
    """Clean pure-stdlib SVG fallback when matplotlib is unavailable."""
    n_panels = max(len(panel_records), 1)
    panel_w, panel_h = 520, 360
    total_w = panel_w * n_panels
    total_h = panel_h + (36 if spec.get("title") else 0) + (28 if spec.get("caption") else 0)
    top_pad = 36 if spec.get("title") else 0
    ff = ", ".join(font_stack[:4])

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" viewBox="0 0 {total_w} {total_h}">',
        f'  <rect width="{total_w}" height="{total_h}" fill="#FFFFFF"/>',
    ]
    if spec.get("title"):
        lines.append(
            f'  <text id="fig_title" x="{total_w / 2:.1f}" y="24" text-anchor="middle" '
            f'font-family="{xml_escape(ff)}" font-size="14" font-weight="bold" fill="#111111">{xml_escape(str(spec["title"]))}</text>'
        )

    for idx, prec in enumerate(panel_records):
        ox = idx * panel_w
        oy = top_pad
        ml, mr, mt, mb = 72, 24, 38, 62
        pw = panel_w - ml - mr
        ph = panel_h - mt - mb
        lines.append(f'  <g id="panel_{idx}" transform="translate({ox},{oy})">')
        if prec.get("title"):
            lines.append(
                f'    <text x="{ml + pw/2:.1f}" y="22" text-anchor="middle" font-family="{xml_escape(ff)}" '
                f'font-size="12" font-weight="bold" fill="#111111">{xml_escape(str(prec["title"]))}</text>'
            )
        # Axes
        lines.append(f'    <line x1="{ml}" y1="{mt}" x2="{ml}" y2="{mt+ph}" stroke="#222222" stroke-width="1.2"/>')
        lines.append(f'    <line x1="{ml}" y1="{mt+ph}" x2="{ml+pw}" y2="{mt+ph}" stroke="#222222" stroke-width="1.2"/>')
        # Compute y range from elements
        elems = prec.get("elements", [])
        ys = [e["plotted_value"] for e in elems if e.get("plotted_value") is not None]
        ymax = max(ys) * 1.15 if ys else 1.0
        ymin = min(0.0, min(ys)) if ys else 0.0
        if ymax <= ymin:
            ymax = ymin + 1.0

        for k in range(5):
            yv = ymin + (ymax - ymin) * k / 4.0
            py = mt + ph - (yv - ymin) / (ymax - ymin) * ph
            lines.append(f'    <line x1="{ml}" y1="{py:.1f}" x2="{ml+pw}" y2="{py:.1f}" stroke="#E2E8F0" stroke-width="0.7" stroke-dasharray="3,3"/>')
            lines.append(f'    <text x="{ml-8}" y="{py+3:.1f}" text-anchor="end" font-family="{xml_escape(ff)}" font-size="9" fill="#333333">{yv:.3g}</text>')

        # Simple bar rendering for fallback
        n_el = max(len(elems), 1)
        bw = min(38.0, (pw / n_el) * 0.65)
        for ei, el in enumerate(elems):
            val = el.get("plotted_value")
            if val is None:
                continue
            cx = ml + (ei + 0.5) * (pw / n_el)
            y0 = mt + ph - (0.0 - ymin) / (ymax - ymin) * ph
            y1 = mt + ph - (val - ymin) / (ymax - ymin) * ph
            top_y = min(y0, y1)
            bh = max(abs(y1 - y0), 1.0)
            col = colors[el.get("series_index", 0) % len(colors)]
            eid = xml_escape(str(el["element_id"]))
            lines.append(
                f'    <rect id="{eid}" x="{cx - bw/2:.1f}" y="{top_y:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                f'fill="{col}" stroke="#222222" stroke-width="0.7"/>'
            )
            cat_lbl = str(el.get("category_or_x", ""))[:16]
            lines.append(
                f'    <text x="{cx:.1f}" y="{mt+ph+16}" text-anchor="middle" font-family="{xml_escape(ff)}" font-size="9" fill="#222222">{xml_escape(cat_lbl)}</text>'
            )

        xlbl = prec.get("x_label", "")
        ylbl = prec.get("y_label", "")
        if xlbl:
            lines.append(f'    <text x="{ml+pw/2:.1f}" y="{panel_h-10}" text-anchor="middle" font-family="{xml_escape(ff)}" font-size="10.5" fill="#111111">{xml_escape(xlbl)}</text>')
        if ylbl:
            lines.append(f'    <text x="18" y="{mt+ph/2:.1f}" text-anchor="middle" transform="rotate(-90 18 {mt+ph/2:.1f})" font-family="{xml_escape(ff)}" font-size="10.5" fill="#111111">{xml_escape(ylbl)}</text>')
        lines.append("  </g>")

    if spec.get("caption"):
        lines.append(
            f'  <text id="fig_caption" x="16" y="{total_h - 10}" font-family="{xml_escape(ff)}" font-size="9" fill="#444444">{xml_escape(str(spec["caption"]))}</text>'
        )
    lines.append("</svg>\n")
    write_text(svg_path, "\n".join(lines))
    return {"backend": "stdlib_svg_fallback", "svg": str(svg_path)}


def render_chart_figure(
    spec: Dict[str, Any],
    input_dir: Path,
    output_dir: Path,
    work_dir: Path,
) -> Dict[str, Any]:
    """Render single or multi-panel publication scientific data chart with full provenance."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    presets_doc = load_presets()
    journal_name = spec.get("journal", "nature")
    preset = presets_doc["presets"].get(journal_name, presets_doc["presets"]["nature"])
    colors = _resolve_palette(presets_doc, preset, spec)
    markers = presets_doc["markers"]
    linestyles = presets_doc["linestyles"]
    discouraged_cmaps = {c.lower() for c in presets_doc.get("discouraged_colormaps", [])}

    panels_spec = spec.get("panels", [])
    if not panels_spec:
        raise ValueError("Chart spec has no 'panels' defined.")

    # Load all referenced tables up front (strict zero-fabrication binding)
    loaded_tables: Dict[str, Dict[str, Any]] = {}
    source_hashes: Dict[str, str] = {}
    all_text_corpus: List[str] = [str(spec.get("title") or ""), str(spec.get("caption") or "")]

    for p in panels_spec:
        df_ref = p.get("data_file")
        if not df_ref:
            raise ValueError(f"Panel '{p.get('panel_id')}' missing 'data_file'.")
        sheet = p.get("sheet")
        cache_key = f"{df_ref}::{sheet or ''}"
        if cache_key not in loaded_tables:
            resolved = resolve_input_path(df_ref, input_dir=input_dir, work_dir=work_dir)
            tbl = load_table(resolved, sheet=sheet)
            if not tbl["rows"]:
                raise ValueError(f"Source data file '{resolved}' has 0 data rows.")
            loaded_tables[cache_key] = tbl
            source_hashes[tbl["filename"]] = tbl["sha256"]
        for k in ("title", "x_label", "y_label", "y2_label", "colorbar_label", "x_unit", "y_unit"):
            if p.get(k):
                all_text_corpus.append(str(p[k]))
        for r in loaded_tables[cache_key]["rows"][:100]:
            all_text_corpus.append(" ".join(str(v) for k, v in r.items() if k != "_row_index"))

    need_cjk = has_cjk(all_text_corpus) or has_cjk(spec)
    font_info = discover_fonts(preset_name=journal_name, need_cjk=need_cjk)

    # Save normalized spec copy in output_dir for reproducibility
    spec_copy_name = f"{spec['export']['basename']}_spec.json"
    write_json(output_dir / spec_copy_name, spec)

    # Try matplotlib backend
    mpl_available = False
    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        import matplotlib.gridspec as gridspec  # type: ignore
        import numpy as np  # type: ignore

        mpl_available = True
    except Exception as exc:
        mpl_err = f"{type(exc).__name__}: {exc}"
        mpl_available = False

    mapping_elements: List[Dict[str, Any]] = []
    by_source_row: Dict[str, Dict[str, List[str]]] = {}
    by_source_column: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    panel_audits: List[Dict[str, Any]] = []
    warnings_out: List[Dict[str, str]] = []

    def register_element(
        element_id: str,
        panel_id: str,
        series_name: str,
        series_index: int,
        category_or_x: Any,
        plotted_value: Optional[float],
        error_value: Optional[float],
        error_type: str,
        n: int,
        tbl: Dict[str, Any],
        columns: List[str],
        row_indices: List[int],
        raw_values: List[float],
        transform: str = "",
    ) -> None:
        rec = {
            "element_id": element_id,
            "panel_id": panel_id,
            "series_name": series_name,
            "series_index": series_index,
            "category_or_x": category_or_x,
            "plotted_value": plotted_value,
            "error_value": error_value,
            "error_type": error_type,
            "n": n,
            "source_file": tbl["filename"],
            "source_path": tbl["source_path"],
            "source_sha256": tbl["sha256"],
            "columns": columns,
            "row_indices": row_indices,
            "raw_values": raw_values,
        }
        if transform:
            rec["transform"] = transform
        mapping_elements.append(rec)
        by_source_row.setdefault(tbl["filename"], {})
        for r_idx in row_indices:
            by_source_row[tbl["filename"]].setdefault(str(r_idx), []).append(element_id)
        by_source_column.setdefault(tbl["filename"], {})
        for c_name in columns:
            if c_name:
                by_source_column[tbl["filename"]].setdefault(c_name, []).append({
                    "element_id": element_id,
                    "panel_id": panel_id,
                    "series_name": series_name,
                })

    basename = spec["export"]["basename"]
    svg_path = output_dir / f"{basename}.svg"
    pdf_path = output_dir / f"{basename}.pdf"
    png_path = output_dir / f"{basename}.png"
    repro_path = output_dir / "reproduce_figure.py"
    legacy_repro_path = output_dir / "plot_reproduce.py"

    if not mpl_available:
        # Prepare lightweight panel summaries and emit pure-stdlib SVG fallback
        panel_records = []
        for p_idx, p in enumerate(panels_spec):
            tbl = loaded_tables[f"{p['data_file']}::{p.get('sheet') or ''}"]
            rows = _filter_rows(tbl["rows"], p.get("filters"))
            x_col = p.get("x_col") or tbl["columns"][0]
            y_col = p.get("y_col") or (tbl["numeric_columns"][0] if tbl["numeric_columns"] else tbl["columns"][1])
            entries = _aggregate_series(rows, x_col, y_col, p.get("yerr_col"), p.get("aggregate", "none"), False)
            p_elems = []
            for ei, ent in enumerate(entries):
                eid = f"el_p{p_idx}_s0_i{ei}"
                register_element(eid, p["panel_id"], y_col, 0, ent["x"], ent["y"], ent["err"], ent["err_kind"], ent["n"], tbl, [x_col, y_col], ent["row_indices"], ent["raw_values"])
                p_elems.append(mapping_elements[-1])
            panel_records.append({
                "title": p.get("title", ""),
                "x_label": _format_axis_label(p.get("x_label"), p.get("x_unit"), x_col),
                "y_label": _format_axis_label(p.get("y_label"), p.get("y_unit"), y_col),
                "elements": p_elems,
            })
            panel_audits.append({
                "panel_id": p["panel_id"],
                "chart_type": p["chart_type"],
                "x_label": panel_records[-1]["x_label"],
                "y_label": panel_records[-1]["y_label"],
                "series_plotted": [y_col],
                "legend_labels": [],
                "has_error_bars": False,
                "error_type_declared": p.get("error_type", ""),
                "bar_ylim_bottom": 0.0,
                "colormap_used": None,
            })
        _render_chart_stdlib_svg(spec, panel_records, colors, font_info["font_stack"], svg_path)
        conv = convert_svg_to_pdf_and_png(svg_path, pdf_path=pdf_path, png_path=png_path, dpi=spec["export"]["dpi"])
        _write_reproduce_script(
            repro_path, spec_copy_name, input_dir, output_dir, source_hashes,
            export_meta={"journal": journal_name, "dpi": int(spec["export"]["dpi"]), "formats": spec["export"]["formats"]},
        )
        write_text(legacy_repro_path, repro_path.read_text(encoding="utf-8"))
        mapping_doc = {
            "schema_version": "2.0.0",
            "mode": "chart",
            "backend": "stdlib_svg_fallback",
            "matplotlib_error": mpl_err,
            "source_files": [{"filename": k, "sha256": v} for k, v in source_hashes.items()],
            "element_count": len(mapping_elements),
            "elements": mapping_elements,
            "by_element": {e["element_id"]: e for e in mapping_elements},
            "by_source_column": by_source_column,
            "by_source_row": by_source_row,
        }
        write_json(output_dir / "source_data_mapping.json", mapping_doc)
        write_json(output_dir / "data_provenance.json", mapping_doc)
        write_json(work_dir / "data_provenance.json", mapping_doc)
        return {
            "backend": "stdlib_svg_fallback",
            "exports": {
                "svg": str(svg_path), "pdf": conv.get("pdf"), "png": conv.get("png"),
                "reproduce_script": str(repro_path), "legacy_reproduce_script": str(legacy_repro_path),
                "source_data_mapping": str(output_dir / "source_data_mapping.json"),
                "data_provenance": str(output_dir / "data_provenance.json"),
            },
            "font_info": font_info,
            "panel_audits": panel_audits,
            "mapping": mapping_doc,
            "warnings": warnings_out,
            "figsize": [len(panels_spec) * 5.2, 3.6],
            "dpi": spec["export"]["dpi"],
        }

    # --- MATPLOTLIB PUBLICATION-GRADE RENDERING ---
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": font_info["font_stack"],
        "axes.unicode_minus": False,
        "svg.fonttype": "none",          # Preserve 100% editable <text> elements in SVG
        "pdf.fonttype": 42,              # Embed TrueType fonts in PDF (never outlined)
        "ps.fonttype": 42,
        "axes.linewidth": preset["spine_width"],
        "axes.titlesize": preset["title_size"],
        "axes.titleweight": "bold",
        "axes.labelsize": preset["axis_label_size"],
        "xtick.labelsize": preset["tick_size"],
        "ytick.labelsize": preset["tick_size"],
        "legend.fontsize": preset["legend_size"],
        "xtick.direction": preset["tick_direction"],
        "ytick.direction": preset["tick_direction"],
        "xtick.major.width": preset["spine_width"],
        "ytick.major.width": preset["spine_width"],
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "figure.facecolor": preset["facecolor"],
        "axes.facecolor": "#FFFFFF",
        "savefig.facecolor": "none" if spec["export"]["transparent"] else preset["facecolor"],
    })

    n_panels = len(panels_spec)
    layout = spec.get("layout")
    if isinstance(layout, list) and len(layout) == 2:
        nrows, ncols = int(layout[0]), int(layout[1])
    else:
        ncols = min(n_panels, 2) if n_panels > 1 else 1
        nrows = math.ceil(n_panels / ncols)

    if spec.get("figsize") and len(spec["figsize"]) == 2:
        fig_w, fig_h = float(spec["figsize"][0]), float(spec["figsize"][1])
    else:
        col_layout = spec.get("column_layout", "double" if ncols >= 2 else "one_half")
        width_map = {
            "single": preset["single_col_in"],
            "one_half": preset["one_half_col_in"],
            "double": preset["double_col_in"],
        }
        fig_w = float(width_map.get(col_layout, preset["double_col_in"]))
        if ncols >= 2 and fig_w < 6.8:
            fig_w = max(fig_w, 7.2)
        base_row_h = float(preset["default_height_in"])
        fig_h = base_row_h * nrows + (0.45 if spec.get("title") else 0.0) + (0.42 if spec.get("caption") else 0.0)

    fig = plt.figure(figsize=(fig_w, fig_h), dpi=spec["export"]["dpi"], constrained_layout=True)
    caption_wrapped = ""
    cap_reserve = 0.0
    if spec.get("caption"):
        max_cap_chars = max(65, int(fig_w * 15.5))
        caption_wrapped = "\n".join(textwrap.wrap(str(spec["caption"]), width=max_cap_chars))
        n_cap_lines = caption_wrapped.count("\n") + 1
        cap_reserve = min(0.22, 0.045 + n_cap_lines * 0.042)
    top_limit = 0.89 if spec.get("title") else 0.98
    if cap_reserve > 0.0 or spec.get("title"):
        # Note: ConstrainedLayoutEngine rect is (left, bottom, width, height)
        rect_h = max(0.45, top_limit - cap_reserve)
        fig.get_layout_engine().set(rect=(0.0, cap_reserve, 1.0, rect_h), h_pad=0.08, w_pad=0.08)
    gs_kwargs: Dict[str, Any] = {}
    if spec.get("width_ratios") and len(spec["width_ratios"]) == ncols:
        gs_kwargs["width_ratios"] = spec["width_ratios"]
    if spec.get("height_ratios") and len(spec["height_ratios"]) == nrows:
        gs_kwargs["height_ratios"] = spec["height_ratios"]
    gs = gridspec.GridSpec(nrows, ncols, figure=fig, **gs_kwargs)

    # Pre-assign panel grid slots
    slot_idx = 0
    for p_idx, p in enumerate(panels_spec):
        r_span = int(p.get("rowspan", 1))
        c_span = int(p.get("colspan", 1))
        if "grid_pos" in p and len(p["grid_pos"]) == 2:
            gr, gc = int(p["grid_pos"][0]), int(p["grid_pos"][1])
        else:
            gr = slot_idx // ncols
            gc = slot_idx % ncols
            slot_idx += c_span
        ax = fig.add_subplot(gs[gr : min(gr + r_span, nrows), gc : min(gc + c_span, ncols)])
        ax.set_gid(f"panel_{p_idx}")

        tbl = loaded_tables[f"{p['data_file']}::{p.get('sheet') or ''}"]
        rows = _filter_rows(tbl["rows"], p.get("filters"))
        if not rows:
            raise ValueError(f"Panel '{p['panel_id']}' filter produced 0 rows from '{tbl['filename']}'.")

        ctype = p["chart_type"]
        x_col = p.get("x_col") or tbl["columns"][0]
        y_col = p.get("y_col") or (tbl["numeric_columns"][0] if tbl["numeric_columns"] else (tbl["columns"][1] if len(tbl["columns"]) > 1 else tbl["columns"][0]))
        y_cols = p.get("y_cols") or []
        group_col = p.get("group_col")
        yerr_col = p.get("yerr_col")
        agg = p.get("aggregate", "none")

        # Validate referenced columns exist
        for req_col in [c for c in [
            x_col, y_col, group_col, yerr_col, p.get("y2_col"),
            p.get("ci_low_col"), p.get("ci_high_col"), p.get("censor_col"), p.get("id_col"),
        ] + list(y_cols) if c]:
            if req_col not in tbl["columns"]:
                raise ValueError(f"Column '{req_col}' not found in '{tbl['filename']}'. Available: {tbl['columns']}")

        x_hint = tbl["unit_hints"].get(x_col, {})
        y_hint = tbl["unit_hints"].get(y_col, {})
        x_label_text = _format_axis_label(p.get("x_label"), p.get("x_unit"), x_col)
        y_label_text = _format_axis_label(p.get("y_label"), p.get("y_unit"), y_col)

        series_plotted: List[str] = []
        legend_labels: List[str] = []
        auxiliary_legend_labels: List[str] = []
        has_error_bars = False
        error_kinds_seen: set[str] = set()
        n_values_seen: List[int] = []
        colormap_used: Optional[str] = None

        if preset["despine"] and ctype not in {"heatmap", "dual_axis", "pie", "donut"}:
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)

        if ctype not in {"heatmap", "pie", "donut"}:
            ax.set_axisbelow(True)
            ax.grid(axis="y", linestyle="--", alpha=preset["grid_alpha"], linewidth=0.6, color="#94A3B8")

        # Helper to render significance brackets cleanly above plotted bars/boxes (supports both 'significance' and 'significance_brackets')
        def draw_significance_brackets(cat_positions: Dict[str, float], y_top_data: float, item_tops: Optional[Dict[str, float]] = None) -> None:
            sigs = list(p.get("significance") or []) + list(p.get("significance_brackets") or [])
            if not sigs:
                return
            y_lo, y_hi = ax.get_ylim()
            span = max(y_hi - y_lo, abs(y_top_data) * 0.2, 1e-6)
            step = span * 0.10
            max_y_used = y_hi
            placed_spans: List[Tuple[float, float, float]] = []
            for sig in sigs:
                g1_raw = sig.get("x1") if sig.get("x1") is not None else sig.get("group1", "")
                g2_raw = sig.get("x2") if sig.get("x2") is not None else sig.get("group2", "")
                lbl = str(sig.get("label") or sig.get("text") or "*")
                g1, g2 = str(g1_raw), str(g2_raw)
                p1 = cat_positions.get(g1) if g1 in cat_positions else parse_float(g1_raw)
                p2 = cat_positions.get(g2) if g2 in cat_positions else parse_float(g2_raw)
                if p1 is None or p2 is None:
                    continue
                x1, x2 = sorted([float(p1), float(p2)])
                local_top = max(
                    (item_tops or {}).get(g1, y_top_data),
                    (item_tops or {}).get(g2, y_top_data),
                )
                if sig.get("y") is not None:
                    y_b = float(sig["y"])
                elif sig.get("y_fraction") is not None:
                    y_b = y_lo + float(sig["y_fraction"]) * span
                else:
                    y_b = local_top + span * 0.07
                    for px1, px2, py in placed_spans:
                        if not (x2 < px1 - 0.05 or x1 > px2 + 0.05):
                            y_b = max(y_b, py + step)
                placed_spans.append((x1, x2, y_b))
                h_tick = span * 0.024
                ax.plot([x1, x1, x2, x2], [y_b - h_tick, y_b, y_b, y_b - h_tick], color="#1A202C", lw=0.95, clip_on=False, zorder=6)
                ax.text((x1 + x2) / 2.0, y_b + span * 0.014, lbl, ha="center", va="bottom",
                        fontsize=preset["annotation_size"], fontweight="bold", color="#1A202C", zorder=7)
                max_y_used = max(max_y_used, y_b + span * 0.14)
            if max_y_used > y_hi:
                ax.set_ylim(y_lo, max_y_used)

        # ---- 1. LINE CHART ----
        if ctype == "line":
            is_x_num = x_col in tbl["numeric_columns"]
            series_groups: List[Tuple[str, List[Dict[str, Any]], str]] = []
            if group_col:
                seen_g: List[str] = []
                for r in rows:
                    gv = str(r.get(group_col, "")).strip()
                    if gv and gv not in seen_g:
                        seen_g.append(gv)
                for gv in seen_g:
                    series_groups.append((gv, [r for r in rows if str(r.get(group_col, "")).strip() == gv], y_col))
            elif y_cols:
                for yc in y_cols:
                    series_groups.append((yc, rows, yc))
            else:
                series_groups.append((y_col, rows, y_col))

            x_cat_index: Dict[str, int] = {}
            direct_label_ends: List[Tuple[float, float, str, str]] = []
            for s_idx, (s_name, s_rows, sy_col) in enumerate(series_groups):
                entries = _aggregate_series(s_rows, x_col, sy_col, yerr_col, agg, is_x_num)
                if not entries:
                    continue
                series_plotted.append(s_name)
                col = colors[s_idx % len(colors)]
                mk = markers[s_idx % len(markers)]
                ls = linestyles[s_idx % len(linestyles)] if len(series_groups) > 4 else "-"

                xs_plot: List[float] = []
                for ent in entries:
                    if is_x_num:
                        xs_plot.append(float(ent["x"]))
                    else:
                        if ent["x"] not in x_cat_index:
                            x_cat_index[ent["x"]] = len(x_cat_index)
                        xs_plot.append(float(x_cat_index[ent["x"]]))
                ys_plot = [float(ent["y"]) for ent in entries]
                if xs_plot and ys_plot:
                    direct_label_ends.append((xs_plot[-1], ys_plot[-1], s_name, col))
                errs_plot = [ent["err"] for ent in entries]
                has_err = any(e is not None and e > 0 for e in errs_plot)
                if has_err:
                    has_error_bars = True
                    for ent in entries:
                        if ent["err_kind"]:
                            error_kinds_seen.add(ent["err_kind"])

                line_artist, = ax.plot(
                    xs_plot, ys_plot, color=col, marker=mk, linestyle=ls,
                    linewidth=preset["line_width"], markersize=preset["marker_size"],
                    markeredgecolor="#FFFFFF", markeredgewidth=0.5, label=s_name, zorder=3,
                )
                line_artist.set_gid(f"el_p{p_idx}_s{s_idx}_line")

                if has_err:
                    err_clean = [float(e or 0.0) for e in errs_plot]
                    if p.get("error_style") == "band":
                        lo_b = [y - e for y, e in zip(ys_plot, err_clean)]
                        hi_b = [y + e for y, e in zip(ys_plot, err_clean)]
                        band = ax.fill_between(xs_plot, lo_b, hi_b, color=col, alpha=0.18, linewidth=0, zorder=2)
                        band.set_gid(f"el_p{p_idx}_s{s_idx}_band")
                    else:
                        ax.errorbar(
                            xs_plot, ys_plot, yerr=err_clean, fmt="none", ecolor=col,
                            elinewidth=1.0, capsize=2.8, capthick=0.9, zorder=2.5,
                        )

                for ei, ent in enumerate(entries):
                    eid = f"el_p{p_idx}_s{s_idx}_i{ei}"
                    n_values_seen.append(ent["n"])
                    register_element(eid, p["panel_id"], s_name, s_idx, ent["x"], ent["y"], ent["err"],
                                     ent["err_kind"] or p.get("error_type", ""), ent["n"], tbl,
                                     [c for c in [x_col, sy_col, group_col, yerr_col] if c],
                                     ent["row_indices"], ent["raw_values"])
                    if p.get("show_points") and len(ent["raw_values"]) > 1:
                        for ri, rv in enumerate(ent["raw_values"]):
                            ax.scatter(
                                xs_plot[ei] + _deterministic_jitter(eid, ri, 0.06), rv,
                                s=14, color=col, alpha=0.45, edgecolors="none", zorder=2.2,
                            )

            if not is_x_num and x_cat_index:
                _apply_cat_xticks(ax, list(x_cat_index.values()), list(x_cat_index.keys()), p.get("x_tick_rotation"))

            if p.get("direct_labels") and direct_label_ends:
                xlo_d, xhi_d = ax.get_xlim()
                ylo_d, yhi_d = ax.get_ylim()
                xspan_d = max(xhi_d - xlo_d, 1e-6)
                yspan_d = max(yhi_d - ylo_d, 1e-6)
                if not p.get("xlim"):
                    ax.set_xlim(xlo_d, xhi_d + xspan_d * 0.24)
                # Sort by end y and nudge vertically to avoid label collision
                direct_label_ends.sort(key=lambda t: t[1])
                placed_y: List[float] = []
                min_gap_y = yspan_d * 0.075
                for xe, ye, sn, col_d in direct_label_ends:
                    yl = ye
                    for py in placed_y:
                        if abs(yl - py) < min_gap_y:
                            yl = py + min_gap_y
                    placed_y.append(yl)
                    ax.text(
                        xe + xspan_d * 0.025, yl, sn, ha="left", va="center",
                        fontsize=preset["legend_size"], fontweight="bold", color=col_d, zorder=6,
                    )

        # ---- 2. BAR / GROUPED_BAR / STACKED_BAR ----
        elif ctype in {"bar", "grouped_bar", "stacked_bar"}:
            cat_order: List[str] = []
            for r in rows:
                cv = str(r.get(x_col, "")).strip()
                if cv and cv not in cat_order:
                    cat_order.append(cv)

            if ctype == "bar" and not group_col and not y_cols:
                entries = _aggregate_series(rows, x_col, y_col, yerr_col, agg, False)
                ent_map = {str(e["x"]): e for e in entries}
                xs = np.arange(len(cat_order), dtype=float)
                series_plotted.append(y_col)
                y_top = 0.0
                cat_pos_map: Dict[str, float] = {}
                for ci, cat in enumerate(cat_order):
                    ent = ent_map.get(cat)
                    if not ent:
                        continue
                    cat_pos_map[cat] = float(xs[ci])
                    col = colors[ci % len(colors)] if p.get("color_by_category") else colors[0]
                    bars = ax.bar(xs[ci], ent["y"], width=0.58, color=col, edgecolor="#1F2937", linewidth=0.75, zorder=3)
                    eid = f"el_p{p_idx}_s0_i{ci}"
                    bars[0].set_gid(eid)
                    n_values_seen.append(ent["n"])
                    err_v = ent["err"]
                    if err_v is not None and err_v > 0:
                        has_error_bars = True
                        if ent["err_kind"]:
                            error_kinds_seen.add(ent["err_kind"])
                        ax.errorbar(xs[ci], ent["y"], yerr=err_v, fmt="none", ecolor="#1A202C", elinewidth=1.0, capsize=3.2, capthick=0.9, zorder=4)
                        y_top = max(y_top, ent["y"] + err_v)
                    else:
                        y_top = max(y_top, ent["y"])
                    if p.get("show_points") and len(ent["raw_values"]) > 1:
                        for ri, rv in enumerate(ent["raw_values"]):
                            jx = xs[ci] + _deterministic_jitter(eid, ri, 0.14)
                            ax.scatter(jx, rv, s=18, color="#111827", facecolor="#FFFFFF", edgecolor="#111827", linewidth=0.8, alpha=0.9, zorder=5)
                            y_top = max(y_top, rv)
                    if p.get("show_values"):
                        off = (err_v or 0.0) + max(abs(ent["y"]) * 0.03, 0.02)
                        ax.text(xs[ci], ent["y"] + off, f"{ent['y']:.3g}", ha="center", va="bottom", fontsize=preset["annotation_size"], color="#111827")
                    register_element(eid, p["panel_id"], y_col, 0, cat, ent["y"], err_v,
                                     ent["err_kind"] or p.get("error_type", ""), ent["n"], tbl,
                                     [c for c in [x_col, y_col, yerr_col] if c], ent["row_indices"], ent["raw_values"])

                x_labels_disp = [
                    f"{cat}\n(n={ent_map[cat]['n']})" if (p.get("show_n") and cat in ent_map and ent_map[cat]["n"] > 1) else str(cat)
                    for cat in cat_order
                ]
                _apply_cat_xticks(ax, xs, x_labels_disp, p.get("x_tick_rotation"))
                if not p.get("ylim"):
                    y_min_d = min([e["y"] for e in entries] + [0.0])
                    ax.set_ylim(0.0 if y_min_d >= 0 else y_min_d * 1.15, max(y_top * 1.18, 1e-6))
                draw_significance_brackets(cat_pos_map, y_top)

            else:
                # Grouped or stacked bar
                series_defs: List[Tuple[str, List[Dict[str, Any]], str]] = []
                if group_col:
                    g_order: List[str] = []
                    for r in rows:
                        gv = str(r.get(group_col, "")).strip()
                        if gv and gv not in g_order:
                            g_order.append(gv)
                    for gv in g_order:
                        series_defs.append((gv, [r for r in rows if str(r.get(group_col, "")).strip() == gv], y_col))
                elif y_cols:
                    for yc in y_cols:
                        series_defs.append((yc, rows, yc))
                else:
                    series_defs.append((y_col, rows, y_col))

                xs = np.arange(len(cat_order), dtype=float)
                n_s = max(len(series_defs), 1)
                total_w = 0.76
                bar_w = total_w / n_s if ctype != "stacked_bar" else 0.56
                bottoms = np.zeros(len(cat_order), dtype=float)
                y_top = 0.0
                cat_pos_map = {cat: float(xs[ci]) for ci, cat in enumerate(cat_order)}
                item_tops: Dict[str, float] = {}

                for s_idx, (s_name, s_rows, sy_col) in enumerate(series_defs):
                    entries = _aggregate_series(s_rows, x_col, sy_col, yerr_col, agg, False)
                    ent_map = {str(e["x"]): e for e in entries}
                    series_plotted.append(s_name)
                    col = colors[s_idx % len(colors)]

                    for ci, cat in enumerate(cat_order):
                        ent = ent_map.get(cat)
                        if not ent:
                            continue
                        x_pos = xs[ci] if ctype == "stacked_bar" else (xs[ci] - total_w / 2.0 + (s_idx + 0.5) * bar_w)
                        b_base = bottoms[ci] if ctype == "stacked_bar" else 0.0
                        bars = ax.bar(
                            x_pos, ent["y"], width=bar_w * 0.92, bottom=b_base, color=col,
                            edgecolor="#1F2937", linewidth=0.65, label=s_name if ci == 0 else None, zorder=3,
                        )
                        eid = f"el_p{p_idx}_s{s_idx}_i{ci}"
                        bars[0].set_gid(eid)
                        cat_pos_map[f"{cat}:{s_name}"] = float(x_pos)
                        n_values_seen.append(ent["n"])

                        err_v = ent["err"]
                        bar_top = b_base + ent["y"]
                        if ctype != "stacked_bar" and err_v is not None and err_v > 0:
                            has_error_bars = True
                            if ent["err_kind"]:
                                error_kinds_seen.add(ent["err_kind"])
                            ax.errorbar(x_pos, ent["y"], yerr=err_v, fmt="none", ecolor="#1A202C", elinewidth=0.95, capsize=2.6, capthick=0.85, zorder=4)
                            bar_top = max(bar_top, ent["y"] + err_v)

                        if ctype != "stacked_bar" and p.get("show_points") and len(ent["raw_values"]) > 1:
                            for ri, rv in enumerate(ent["raw_values"]):
                                jx = x_pos + _deterministic_jitter(eid, ri, bar_w * 0.24)
                                ax.scatter(jx, rv, s=15, facecolor="#FFFFFF", edgecolor="#111827", linewidth=0.75, alpha=0.92, zorder=5)
                                bar_top = max(bar_top, rv)

                        y_top = max(y_top, bar_top)
                        item_tops[f"{cat}:{s_name}"] = bar_top
                        item_tops[cat] = max(item_tops.get(cat, 0.0), bar_top)

                        if ctype == "stacked_bar":
                            bottoms[ci] += ent["y"]
                        register_element(eid, p["panel_id"], s_name, s_idx, cat, ent["y"], err_v,
                                         ent["err_kind"] or p.get("error_type", ""), ent["n"], tbl,
                                         [c for c in [x_col, sy_col, group_col, yerr_col] if c],
                                         ent["row_indices"], ent["raw_values"])

                _apply_cat_xticks(ax, xs, cat_order, p.get("x_tick_rotation"))
                if not p.get("ylim"):
                    ax.set_ylim(0.0, max(y_top * 1.24, 1e-6))
                draw_significance_brackets(cat_pos_map, y_top, item_tops=item_tops)

        # ---- 3. SCATTER / PARITY ----
        elif ctype in {"scatter", "parity"}:
            groups: List[Tuple[str, List[Dict[str, Any]]]] = []
            if group_col:
                g_order = []
                for r in rows:
                    gv = str(r.get(group_col, "")).strip()
                    if gv and gv not in g_order:
                        g_order.append(gv)
                for gv in g_order:
                    groups.append((gv, [r for r in rows if str(r.get(group_col, "")).strip() == gv]))
            else:
                groups.append((y_col, rows))

            all_x: List[float] = []
            all_y: List[float] = []
            for s_idx, (s_name, s_rows) in enumerate(groups):
                xs_s, ys_s, rids_s, lbls_s = [], [], [], []
                for r in s_rows:
                    xv, yv = parse_float(r.get(x_col)), parse_float(r.get(y_col))
                    if xv is None or yv is None:
                        continue
                    xs_s.append(xv)
                    ys_s.append(yv)
                    rids_s.append(int(r.get("_row_index", -1)))
                    lbls_s.append(str(r.get(p["label_col"], "")).strip() if p.get("label_col") else "")
                if not xs_s:
                    continue
                series_plotted.append(s_name)
                col = colors[s_idx % len(colors)]
                mk = markers[s_idx % len(markers)]
                sc = ax.scatter(xs_s, ys_s, s=34, color=col, marker=mk, alpha=0.86, edgecolor="#FFFFFF", linewidth=0.5, label=s_name if group_col else None, zorder=3)
                sc.set_gid(f"el_p{p_idx}_s{s_idx}_scatter")
                all_x.extend(xs_s)
                all_y.extend(ys_s)
                for ei, (xv, yv, rid, plbl) in enumerate(zip(xs_s, ys_s, rids_s, lbls_s)):
                    eid = f"el_p{p_idx}_s{s_idx}_i{ei}"
                    register_element(eid, p["panel_id"], s_name, s_idx, xv, yv, None, "", 1, tbl,
                                     [c for c in [x_col, y_col, group_col] if c], [rid], [yv])
                    if plbl:
                        ax.annotate(plbl, (xv, yv), xytext=(4, 3), textcoords="offset points", fontsize=preset["annotation_size"] - 0.5, color="#1F2937")

            if all_x and all_y:
                if ctype == "parity" or p.get("show_parity"):
                    lo = min(min(all_x), min(all_y))
                    hi = max(max(all_x), max(all_y))
                    pad = (hi - lo) * 0.06 if hi > lo else 1.0
                    ax.plot([lo - pad, hi + pad], [lo - pad, hi + pad], "--", color="#475569", linewidth=1.1, label="y = x", zorder=2)
                    auxiliary_legend_labels.append("y = x")
                    if ctype == "parity" and not p.get("xlim") and not p.get("ylim"):
                        ax.set_xlim(lo - pad, hi + pad)
                        ax.set_ylim(lo - pad, hi + pad)
                want_reg = bool(p.get("show_regression") or p.get("regression_line"))
                if want_reg or ctype == "parity":
                    ols = compute_ols(all_x, all_y)
                    if ols:
                        x_line = np.linspace(min(all_x), max(all_x), 100)
                        y_line = ols["slope"] * x_line + ols["intercept"]
                        if want_reg:
                            ax.plot(x_line, y_line, "--", color="#1E293B", linewidth=1.35, label="OLS fit", zorder=4)
                            auxiliary_legend_labels.append("OLS fit")
                            if ols["n"] >= 3 and p.get("show_regression_ci", True):
                                n_reg = int(ols["n"])
                                mx_r = sum(all_x) / n_reg
                                sxx_r = sum((xv - mx_r) ** 2 for xv in all_x)
                                resid_r = sum((yv - (ols["slope"] * xv + ols["intercept"])) ** 2 for xv, yv in zip(all_x, all_y))
                                s_err_r = math.sqrt(max(resid_r / (n_reg - 2), 0.0))
                                half_ci = t_critical_95(n_reg - 2) * s_err_r * np.sqrt((1.0 / n_reg) + ((x_line - mx_r) ** 2) / max(sxx_r, 1e-15))
                                ax.fill_between(x_line, y_line - half_ci, y_line + half_ci, color="#94A3B8", alpha=0.20, linewidth=0, zorder=2.4)
                        if ctype == "parity":
                            stat_txt = f"$R^2$ = {ols['r2']:.3f}\nRMSE = {ols['parity_rmse']:.3g}\nMAE = {ols['parity_mae']:.3g}\nn = {ols['n']}"
                        else:
                            stat_txt = f"y = {ols['slope']:.3g}x {ols['intercept']:+.3g}\nr = {ols['r']:.3f}, $R^2$ = {ols['r2']:.3f}\nn = {ols['n']}"
                        ax.text(
                            0.04, 0.96, stat_txt, transform=ax.transAxes, ha="left", va="top",
                            fontsize=preset["annotation_size"],
                            bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1", alpha=0.92),
                            zorder=6,
                        )

        # ---- 4. BOX / VIOLIN ----
        elif ctype in {"box", "violin"}:
            cat_order = []
            grouped: Dict[str, List[Tuple[float, int]]] = {}
            for r in rows:
                cat = str(r.get(x_col, "")).strip()
                yv = parse_float(r.get(y_col))
                if not cat or yv is None:
                    continue
                if cat not in grouped:
                    cat_order.append(cat)
                    grouped[cat] = []
                grouped[cat].append((yv, int(r.get("_row_index", -1))))
            data_arrays = [[v for v, _ in grouped[c]] for c in cat_order]
            positions = np.arange(1, len(cat_order) + 1, dtype=float)
            series_plotted.append(y_col)
            y_top = max((max(arr) for arr in data_arrays if arr), default=1.0)

            if ctype == "box":
                bp = ax.boxplot(
                    data_arrays, positions=positions, widths=0.52, patch_artist=True,
                    medianprops=dict(color="#111827", linewidth=1.4),
                    whiskerprops=dict(color="#374151", linewidth=1.0),
                    capprops=dict(color="#374151", linewidth=1.0),
                    flierprops=dict(marker="o", markersize=3.5, markerfacecolor="#6B7280", markeredgecolor="none", alpha=0.7),
                )
                for ci, patch in enumerate(bp["boxes"]):
                    patch.set_facecolor(colors[ci % len(colors)])
                    patch.set_alpha(0.72)
                    patch.set_edgecolor("#1F2937")
                    patch.set_linewidth(0.85)
                    patch.set_gid(f"el_p{p_idx}_s0_i{ci}")
            else:
                vp = ax.violinplot(data_arrays, positions=positions, widths=0.62, showmeans=False, showmedians=True)
                for ci, body in enumerate(vp["bodies"]):
                    body.set_facecolor(colors[ci % len(colors)])
                    body.set_alpha(0.68)
                    body.set_edgecolor("#1F2937")
                    body.set_linewidth(0.8)
                    body.set_gid(f"el_p{p_idx}_s0_i{ci}")
                if "cmedians" in vp:
                    vp["cmedians"].set_color("#111827")
                    vp["cmedians"].set_linewidth(1.5)

            cat_pos_map = {}
            for ci, cat in enumerate(cat_order):
                vals = [v for v, _ in grouped[cat]]
                rids = [ri for _, ri in grouped[cat]]
                st = compute_stats(vals)
                eid = f"el_p{p_idx}_s0_i{ci}"
                cat_pos_map[cat] = float(positions[ci])
                n_values_seen.append(st["n"])
                if p.get("show_points", True):
                    for ri, rv in enumerate(vals):
                        jx = positions[ci] + _deterministic_jitter(eid, ri, 0.14)
                        ax.scatter(jx, rv, s=16, facecolor="#FFFFFF", edgecolor="#111827", linewidth=0.75, alpha=0.85, zorder=5)
                register_element(eid, p["panel_id"], y_col, 0, cat, st["median"], st["iqr"], "IQR", st["n"], tbl, [x_col, y_col], rids, vals)

            x_disp = [f"{c}\n(n={len(grouped[c])})" if p.get("show_n", True) else str(c) for c in cat_order]
            _apply_cat_xticks(ax, positions, x_disp, p.get("x_tick_rotation"))
            draw_significance_brackets(cat_pos_map, y_top)

        # ---- 5. HEATMAP ----
        elif ctype == "heatmap":
            cmap_name = str(p.get("colormap") or "viridis")
            colormap_used = cmap_name
            if cmap_name.lower() in discouraged_cmaps:
                warnings_out.append({
                    "code": "RAINBOW_COLORMAP_ADVISORY",
                    "message": f"Panel '{p['panel_id']}' requested discouraged colormap '{cmap_name}'; consider 'viridis' or 'cividis'.",
                })
            # Supports wide matrix (row label col + numeric value cols) OR tidy long format (x_col, group_col/y_col, value_col)
            if p.get("y_cols") or (not p.get("group_col") and len(tbl["numeric_columns"]) >= 2 and x_col in tbl["categorical_columns"]):
                val_cols = list(p.get("y_cols") or tbl["numeric_columns"])
                row_labels = [str(r.get(x_col, "")).strip() for r in rows]
                mat = np.full((len(rows), len(val_cols)), np.nan, dtype=float)
                for ri, r in enumerate(rows):
                    for ci, vc in enumerate(val_cols):
                        v = parse_float(r.get(vc))
                        if v is not None:
                            mat[ri, ci] = v
                            eid = f"el_p{p_idx}_r{ri}_c{ci}"
                            register_element(eid, p["panel_id"], vc, ci, f"{row_labels[ri]}|{vc}", v, None, "", 1, tbl, [x_col, vc], [int(r.get("_row_index", -1))], [v])
                col_labels = val_cols
            else:
                # Long tidy table: x_col (columns), group_col (rows), y_col (values)
                row_col = group_col or tbl["categorical_columns"][0]
                row_labels, col_labels = [], []
                grid_map: Dict[Tuple[str, str], Tuple[float, int]] = {}
                for r in rows:
                    rl, cl, v = str(r.get(row_col, "")).strip(), str(r.get(x_col, "")).strip(), parse_float(r.get(y_col))
                    if rl and rl not in row_labels:
                        row_labels.append(rl)
                    if cl and cl not in col_labels:
                        col_labels.append(cl)
                    if rl and cl and v is not None:
                        grid_map[(rl, cl)] = (v, int(r.get("_row_index", -1)))
                mat = np.full((len(row_labels), len(col_labels)), np.nan, dtype=float)
                for ri, rl in enumerate(row_labels):
                    for ci, cl in enumerate(col_labels):
                        if (rl, cl) in grid_map:
                            v, rid = grid_map[(rl, cl)]
                            mat[ri, ci] = v
                            eid = f"el_p{p_idx}_r{ri}_c{ci}"
                            register_element(eid, p["panel_id"], y_col, ci, f"{rl}|{cl}", v, None, "", 1, tbl, [row_col, x_col, y_col], [rid], [v])

            series_plotted.append(p.get("colorbar_label") or y_col)
            diverging_cmaps = {"rdbu_r", "rdbu", "coolwarm", "bwr", "seismic", "brbg", "piyg", "prgn", "puor"}
            im_kwargs: Dict[str, Any] = {"cmap": cmap_name, "aspect": "auto"}
            vmin_raw = float(np.nanmin(mat)) if not np.all(np.isnan(mat)) else 0.0
            vmax_raw = float(np.nanmax(mat)) if not np.all(np.isnan(mat)) else 1.0
            if cmap_name.lower() in diverging_cmaps and vmin_raw < 0 < vmax_raw:
                lim_sym = max(abs(vmin_raw), abs(vmax_raw))
                im_kwargs["vmin"] = -lim_sym
                im_kwargs["vmax"] = lim_sym
            im = ax.imshow(mat, **im_kwargs)
            im.set_gid(f"el_p{p_idx}_heatmap")
            cbar = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
            cbar_lbl = p.get("colorbar_label") or _format_axis_label(p.get("y_label"), p.get("y_unit"), y_col)
            cbar.set_label(cbar_lbl, fontsize=preset["axis_label_size"])
            cbar.ax.tick_params(labelsize=preset["tick_size"])

            ax.set_xticks(np.arange(len(col_labels)))
            ax.set_xticklabels([_wrap_tick_label(c, 12) for c in col_labels], rotation=p.get("x_tick_rotation", 30), ha="right" if p.get("x_tick_rotation", 30) else "center")
            ax.set_yticks(np.arange(len(row_labels)))
            ax.set_yticklabels([_wrap_tick_label(r, 18) for r in row_labels])

            # Subtle cell gridlines and contrast-adaptive numeric annotations
            ax.set_xticks(np.arange(-0.5, len(col_labels), 1), minor=True)
            ax.set_yticks(np.arange(-0.5, len(row_labels), 1), minor=True)
            ax.grid(which="minor", color="#FFFFFF", linestyle="-", linewidth=0.9)
            ax.tick_params(which="minor", bottom=False, left=False)
            if p.get("show_values", True) and mat.size <= 144:
                vmin_m, vmax_m = float(np.nanmin(mat)), float(np.nanmax(mat))
                norm_fn = im.norm
                cmap_obj = im.cmap
                for ri in range(mat.shape[0]):
                    for ci in range(mat.shape[1]):
                        v = mat[ri, ci]
                        if math.isnan(v):
                            continue
                        rgba = cmap_obj(norm_fn(v))
                        lum = 0.299 * rgba[0] + 0.587 * rgba[1] + 0.114 * rgba[2]
                        txt_col = "#111111" if lum > 0.54 else "#FFFFFF"
                        fmt_s = f"{v:.2f}" if abs(v) < 100 and (v != int(v)) else f"{v:.3g}"
                        ax.text(ci, ri, fmt_s, ha="center", va="center", color=txt_col, fontsize=max(preset["annotation_size"] - 0.5, 6.5))

        # ---- 6. DUAL AXIS ----
        elif ctype == "dual_axis":
            y2_col = p.get("y2_col")
            if not y2_col:
                raise ValueError("dual_axis panel requires 'y2_col'.")
            is_x_num = x_col in tbl["numeric_columns"]
            e1 = _aggregate_series(rows, x_col, y_col, yerr_col, agg, is_x_num)
            e2 = _aggregate_series(rows, x_col, y2_col, None, agg, is_x_num)
            xs1 = [float(e["x"]) if is_x_num else float(i) for i, e in enumerate(e1)]
            xs2 = [float(e["x"]) if is_x_num else float(i) for i, e in enumerate(e2)]
            c1, c2 = colors[0], colors[1]
            l1, = ax.plot(xs1, [e["y"] for e in e1], color=c1, marker="o", lw=preset["line_width"], label=y_col)
            l1.set_gid(f"el_p{p_idx}_s0_line")
            ax.set_ylabel(y_label_text, color=c1)
            ax.tick_params(axis="y", labelcolor=c1)
            ax2 = ax.twinx()
            ax2.spines["top"].set_visible(False)
            l2, = ax2.plot(xs2, [e["y"] for e in e2], color=c2, marker="s", ls="--", lw=preset["line_width"], label=y2_col)
            l2.set_gid(f"el_p{p_idx}_s1_line")
            ax2.set_ylabel(p.get("y2_label") or y2_col, color=c2)
            ax2.tick_params(axis="y", labelcolor=c2)
            series_plotted.extend([y_col, y2_col])
            for ei, ent in enumerate(e1):
                register_element(f"el_p{p_idx}_s0_i{ei}", p["panel_id"], y_col, 0, ent["x"], ent["y"], ent["err"], ent["err_kind"], ent["n"], tbl, [x_col, y_col], ent["row_indices"], ent["raw_values"])
            for ei, ent in enumerate(e2):
                register_element(f"el_p{p_idx}_s1_i{ei}", p["panel_id"], y2_col, 1, ent["x"], ent["y"], ent["err"], ent["err_kind"], ent["n"], tbl, [x_col, y2_col], ent["row_indices"], ent["raw_values"])
            lines_h = [l1, l2]
            lbls_h = [l1.get_label(), l2.get_label()]
            ax.legend(lines_h, lbls_h, loc=p.get("legend_loc", "best"), frameon=False)
            legend_labels = list(lbls_h)

        # ---- 7. DOT_ERROR / FOREST ----
        elif ctype == "dot_error":
            entries = _aggregate_series(rows, x_col, y_col, yerr_col, agg, False)
            ys_idx = np.arange(len(entries), dtype=float)
            series_plotted.append(y_col)
            for ei, ent in enumerate(entries):
                eid = f"el_p{p_idx}_s0_i{ei}"
                col = colors[ei % len(colors)] if p.get("color_by_category") else colors[0]
                err_v = ent["err"]
                if err_v is not None and err_v > 0:
                    has_error_bars = True
                    if ent["err_kind"]:
                        error_kinds_seen.add(ent["err_kind"])
                    ax.errorbar(ent["y"], ys_idx[ei], xerr=err_v, fmt="o", color=col, ecolor="#1F2937", elinewidth=1.1, capsize=3.0, markersize=preset["marker_size"] + 1.0, zorder=4)
                else:
                    pt = ax.scatter(ent["y"], ys_idx[ei], color=col, s=38, zorder=4)
                    pt.set_gid(eid)
                n_values_seen.append(ent["n"])
                register_element(eid, p["panel_id"], y_col, 0, ent["x"], ent["y"], err_v, ent["err_kind"] or p.get("error_type", ""), ent["n"], tbl, [c for c in [x_col, y_col, yerr_col] if c], ent["row_indices"], ent["raw_values"])
            ax.set_yticks(ys_idx)
            ax.set_yticklabels([_wrap_tick_label(str(e["x"]), 22) for e in entries])
            ax.invert_yaxis()
            ax.grid(axis="x", linestyle="--", alpha=preset["grid_alpha"], linewidth=0.6)
            ax.grid(axis="y", visible=False)

        # ---- 8. PIE / DONUT ----
        elif ctype in {"pie", "donut"}:
            entries = _aggregate_series(rows, x_col, y_col, None, agg, False)
            vals = [max(float(e["y"]), 0.0) for e in entries]
            lbls = [str(e["x"]) for e in entries]
            series_plotted.extend(lbls)
            wedge_props = dict(width=0.45, edgecolor="#FFFFFF", linewidth=1.2) if ctype == "donut" else dict(edgecolor="#FFFFFF", linewidth=1.0)
            wedges, texts, autotexts = ax.pie(
                vals, labels=lbls, autopct="%1.1f%%", startangle=90,
                colors=[colors[i % len(colors)] for i in range(len(vals))],
                wedgeprops=wedge_props, textprops=dict(fontsize=preset["tick_size"]),
            )
            for ei, (w, ent) in enumerate(zip(wedges, entries)):
                eid = f"el_p{p_idx}_s0_i{ei}"
                w.set_gid(eid)
                register_element(eid, p["panel_id"], lbls[ei], ei, lbls[ei], ent["y"], None, "", ent["n"], tbl, [x_col, y_col], ent["row_indices"], ent["raw_values"])
            if ctype == "donut":
                ax.text(0, 0, f"Total\n{sum(vals):.3g}", ha="center", va="center", fontsize=preset["axis_label_size"], fontweight="bold")
            legend_labels = list(lbls)

        # ---- 9. VOLCANO PLOT ----
        elif ctype == "volcano":
            fc_thr = float(p.get("fc_threshold", 1.0))
            p_thr = float(p.get("p_threshold", 0.05))
            neg_log_p_thr = -math.log10(max(p_thr, 1e-300))
            y_is_pval = bool(p.get("y_is_pvalue", False))
            if not y_is_pval and any(k in y_col.lower() for k in ("pval", "p_val", "p-val", "padj", "fdr", "qval")) and "log" not in y_col.lower():
                y_is_pval = True
            lbl_col = p.get("label_col") or (tbl["categorical_columns"][0] if tbl["categorical_columns"] else None)
            top_n = int(p.get("top_n_labels", 8))

            up_pts, down_pts, ns_pts = [], [], []
            for r_i, r in enumerate(rows):
                xv = parse_float(r.get(x_col))
                yv_raw = parse_float(r.get(y_col))
                if xv is None or yv_raw is None:
                    continue
                if y_is_pval:
                    if yv_raw <= 0:
                        continue
                    yv = -math.log10(max(yv_raw, 1e-300))
                    tf_tag = "neg_log10"
                else:
                    yv = yv_raw
                    tf_tag = ""
                gene_lbl = str(r.get(lbl_col, "")).strip() if lbl_col else ""
                rec_pt = (xv, yv, yv_raw, int(r.get("_row_index", -1)), gene_lbl, tf_tag)
                if yv >= neg_log_p_thr and xv >= fc_thr:
                    up_pts.append(rec_pt)
                elif yv >= neg_log_p_thr and xv <= -fc_thr:
                    down_pts.append(rec_pt)
                else:
                    ns_pts.append(rec_pt)

            buckets_v = [
                (f"Up (n={len(up_pts)})", up_pts, "#D55E00", 0.85, 24),
                (f"Down (n={len(down_pts)})", down_pts, "#0072B2", 0.85, 24),
                (f"NS (n={len(ns_pts)})", ns_pts, "#94A3B8", 0.55, 16),
            ]
            for s_idx, (s_lbl, pts, col_v, alp, sz) in enumerate(buckets_v):
                if not pts:
                    continue
                series_plotted.append(s_lbl)
                sc = ax.scatter([pt[0] for pt in pts], [pt[1] for pt in pts], s=sz, color=col_v, alpha=alp, edgecolors="none", label=s_lbl, zorder=3 if s_idx < 2 else 2)
                sc.set_gid(f"el_p{p_idx}_s{s_idx}_volcano")
                for ei, (xv, yv, yv_raw, rid, glbl, tf_tag) in enumerate(pts):
                    register_element(
                        f"el_p{p_idx}_s{s_idx}_i{ei}", p["panel_id"], s_lbl, s_idx, glbl or xv,
                        yv, None, "", 1, tbl, [x_col, y_col], [rid], [yv_raw], transform=tf_tag,
                    )

            ax.axvline(fc_thr, color="#475569", linestyle="--", linewidth=0.9, zorder=1.5)
            ax.axvline(-fc_thr, color="#475569", linestyle="--", linewidth=0.9, zorder=1.5)
            ax.axhline(neg_log_p_thr, color="#475569", linestyle="--", linewidth=0.9, zorder=1.5)

            ax.margins(x=0.16, y=0.14)
            x_all_v = [pt[0] for pt in up_pts + down_pts + ns_pts]
            y_all_v = [pt[1] for pt in up_pts + down_pts + ns_pts]
            x_min_v, x_max_v = (min(x_all_v), max(x_all_v)) if x_all_v else (-2.0, 2.0)
            y_min_v, y_max_v = (min(y_all_v), max(y_all_v)) if y_all_v else (0.0, 4.0)
            x_span_v = max(x_max_v - x_min_v, 1.0)
            y_span_v = max(y_max_v - y_min_v, 1.0)
            if not p.get("ylim"):
                ax.set_ylim(min(0.0, y_min_v - 0.04 * y_span_v), y_max_v + 0.18 * y_span_v)

            # Label top significant hits with inward edge orientation + lightweight 2D label repulsion
            sig_ranked = sorted(up_pts + down_pts, key=lambda pt: (pt[1] * abs(pt[0])), reverse=True)
            placed_lbls: List[Tuple[float, float]] = []
            labeled_cnt = 0
            for idx_l, (xv, yv, _, _, glbl, _) in enumerate(sig_ranked):
                if not glbl or labeled_cnt >= top_n:
                    continue
                near_left = (xv - x_min_v) < 0.18 * x_span_v
                near_right = (x_max_v - xv) < 0.18 * x_span_v
                if near_left:
                    dx_data, ha_lbl = 0.045 * x_span_v, "left"
                elif near_right:
                    dx_data, ha_lbl = -0.045 * x_span_v, "right"
                else:
                    dx_data, ha_lbl = (0.035 * x_span_v, "left") if xv >= 0 else (-0.035 * x_span_v, "right")
                tx = xv + dx_data
                ty = yv + (0.03 * y_span_v if (labeled_cnt % 2 == 0) else -0.045 * y_span_v)
                for px, py in placed_lbls:
                    if abs(tx - px) < 0.16 * x_span_v and abs(ty - py) < 0.095 * y_span_v:
                        ty = py - 0.105 * y_span_v if ty <= py else py + 0.105 * y_span_v
                placed_lbls.append((tx, ty))
                ax.annotate(
                    glbl, (xv, yv), xytext=(tx, ty), textcoords="data",
                    ha=ha_lbl, va="center",
                    fontsize=max(preset["annotation_size"] - 0.6, 6.4), fontweight="bold", color="#111827",
                    arrowprops=dict(arrowstyle="-", color="#64748B", lw=0.6, alpha=0.72), zorder=6,
                )
                labeled_cnt += 1
            if y_is_pval and not p.get("y_label"):
                y_label_text = f"-log10({y_col})"

        # ---- 10. ROC CURVE ----
        elif ctype == "roc":
            groups_roc: List[Tuple[str, List[Dict[str, Any]]]] = []
            if group_col:
                g_ord: List[str] = []
                for r in rows:
                    gv = str(r.get(group_col, "")).strip()
                    if gv and gv not in g_ord:
                        g_ord.append(gv)
                for gv in g_ord:
                    groups_roc.append((gv, [r for r in rows if str(r.get(group_col, "")).strip() == gv]))
            else:
                groups_roc.append((p.get("series_label") or y_col, rows))

            for s_idx, (s_name, s_rows) in enumerate(groups_roc):
                pts_r = []
                for r in s_rows:
                    fpr = parse_float(r.get(x_col))
                    tpr = parse_float(r.get(y_col))
                    if fpr is not None and tpr is not None:
                        pts_r.append((fpr, tpr, int(r.get("_row_index", -1))))
                pts_r.sort(key=lambda t: (t[0], t[1]))
                if not pts_r:
                    continue
                fprs = [t[0] for t in pts_r]
                tprs = [t[1] for t in pts_r]
                # Exact pure-Python trapezoidal AUC
                auc_val = 0.0
                for k in range(len(fprs) - 1):
                    auc_val += (fprs[k + 1] - fprs[k]) * (tprs[k + 1] + tprs[k]) * 0.5
                lbl_roc = f"{s_name} (AUC = {auc_val:.3f})"
                series_plotted.append(lbl_roc)
                col = colors[s_idx % len(colors)]
                ls = linestyles[s_idx % len(linestyles)] if len(groups_roc) > 4 else "-"
                ln, = ax.plot(fprs, tprs, color=col, linestyle=ls, linewidth=preset["line_width"] + 0.2, label=lbl_roc, zorder=3)
                ln.set_gid(f"el_p{p_idx}_s{s_idx}_roc")
                for ei, (fpr, tpr, rid) in enumerate(pts_r):
                    register_element(f"el_p{p_idx}_s{s_idx}_i{ei}", p["panel_id"], lbl_roc, s_idx, fpr, tpr, None, "", 1, tbl, [x_col, y_col], [rid], [tpr])

            ax.plot([0.0, 1.0], [0.0, 1.0], "--", color="#64748B", linewidth=1.0, label="Random (AUC = 0.50)", zorder=2)
            auxiliary_legend_labels.append("Random (AUC = 0.50)")
            ax.set_xlim(-0.02, 1.02)
            ax.set_ylim(-0.02, 1.04)
            if not p.get("legend_loc") or p.get("legend_loc") == "best":
                p["legend_loc"] = "lower right"
            if len(series_plotted) == 1:
                handles, lbls_leg = ax.get_legend_handles_labels()
                leg = ax.legend(handles, lbls_leg, loc=p.get("legend_loc", "lower right"), frameon=True, framealpha=0.88, edgecolor="#E2E8F0")
                leg.set_gid(f"legend_p{p_idx}")
                legend_labels = list(lbls_leg)

        # ---- 11. FOREST PLOT ----
        elif ctype == "forest":
            ci_lo_col = p.get("ci_low_col")
            ci_hi_col = p.get("ci_high_col")
            null_val = float(p.get("null_value", 1.0 if re.search(r"\b(or|hr|rr|odds|hazard|ratio)\b", y_label_text, re.I) else 0.0))
            entries_f = []
            for r in rows:
                lbl_f = str(r.get(x_col, "")).strip()
                est = parse_float(r.get(y_col))
                if not lbl_f or est is None:
                    continue
                lo_v = parse_float(r.get(ci_lo_col)) if ci_lo_col else None
                hi_v = parse_float(r.get(ci_hi_col)) if ci_hi_col else None
                if (lo_v is None or hi_v is None) and yerr_col:
                    ev = parse_float(r.get(yerr_col))
                    if ev is not None:
                        lo_v, hi_v = est - ev, est + ev
                entries_f.append((lbl_f, est, lo_v, hi_v, int(r.get("_row_index", -1))))

            ys_f = np.arange(len(entries_f), dtype=float)
            series_plotted.append(y_col)
            ax.axvline(null_val, color="#64748B", linestyle="--", linewidth=1.0, zorder=1.5)
            max_x_f = max([t[3] if t[3] is not None else t[1] for t in entries_f] + [null_val])
            min_x_f = min([t[2] if t[2] is not None else t[1] for t in entries_f] + [null_val])
            span_f = max(max_x_f - min_x_f, 0.5)

            for ei, (lbl_f, est, lo_v, hi_v, rid) in enumerate(entries_f):
                eid = f"el_p{p_idx}_s0_i{ei}"
                col = colors[ei % len(colors)] if p.get("color_by_category") else colors[0]
                if lo_v is not None and hi_v is not None:
                    has_error_bars = True
                    error_kinds_seen.add(p.get("error_type") or "95% CI")
                    ax.errorbar(
                        est, ys_f[ei], xerr=[[max(est - lo_v, 0.0)], [max(hi_v - est, 0.0)]],
                        fmt="D", color=col, ecolor="#1E293B", elinewidth=1.2, capsize=3.0,
                        markersize=preset["marker_size"], zorder=4,
                    )
                    if p.get("show_values", True):
                        ax.text(max_x_f + span_f * 0.06, ys_f[ei], f"{est:.2f} [{lo_v:.2f}, {hi_v:.2f}]",
                                va="center", ha="left", fontsize=max(preset["annotation_size"] - 0.5, 6.5), color="#1E293B")
                else:
                    pt = ax.scatter(est, ys_f[ei], marker="D", color=col, s=36, zorder=4)
                    pt.set_gid(eid)
                err_half = ((hi_v - lo_v) / 2.0) if (lo_v is not None and hi_v is not None) else None
                register_element(eid, p["panel_id"], y_col, 0, lbl_f, est, err_half, p.get("error_type") or "95% CI", 1, tbl,
                                 [c for c in [x_col, y_col, ci_lo_col, ci_hi_col, yerr_col] if c], [rid], [est])
            ax.set_yticks(ys_f)
            ax.set_yticklabels([_wrap_tick_label(t[0], 24) for t in entries_f])
            ax.invert_yaxis()
            if p.get("show_values", True) and not p.get("xlim"):
                ax.set_xlim(min_x_f - span_f * 0.08, max_x_f + span_f * 0.52)
            ax.grid(axis="x", linestyle="--", alpha=preset["grid_alpha"], linewidth=0.6)
            ax.grid(axis="y", visible=False)

        # ---- 12. PAIRED SLOPEGRAPH ----
        elif ctype == "slope":
            id_col = p.get("id_col") or group_col
            x_levels: List[str] = []
            for r in rows:
                xv = str(r.get(x_col, "")).strip()
                if xv and xv not in x_levels:
                    x_levels.append(xv)
            x_pos_map = {lv: float(i) for i, lv in enumerate(x_levels)}
            subjects: Dict[str, List[Tuple[str, float, int]]] = {}
            for r in rows:
                sid = str(r.get(id_col, f"row_{r.get('_row_index')}")).strip() if id_col else f"row_{r.get('_row_index')}"
                xv = str(r.get(x_col, "")).strip()
                yv = parse_float(r.get(y_col))
                if xv in x_pos_map and yv is not None:
                    subjects.setdefault(sid, []).append((xv, yv, int(r.get("_row_index", -1))))

            series_plotted.append(y_col)
            for s_idx, (sid, pts_s) in enumerate(subjects.items()):
                pts_s.sort(key=lambda t: x_pos_map[t[0]])
                xs_s = [x_pos_map[t[0]] for t in pts_s]
                ys_s = [t[1] for t in pts_s]
                col = colors[1] if (len(ys_s) >= 2 and ys_s[-1] < ys_s[0]) else colors[0]
                ln, = ax.plot(xs_s, ys_s, color=col, marker="o", linewidth=1.2, alpha=0.72, markersize=4.5, zorder=3)
                ln.set_gid(f"el_p{p_idx}_s{s_idx}_slope")
                for ei, (xv, yv, rid) in enumerate(pts_s):
                    register_element(f"el_p{p_idx}_s{s_idx}_i{ei}", p["panel_id"], sid, s_idx, xv, yv, None, "", 1, tbl, [x_col, y_col], [rid], [yv])
            ax.set_xticks(list(x_pos_map.values()))
            ax.set_xticklabels([_wrap_tick_label(lv) for lv in x_levels])
            ax.set_xlim(-0.35, max(len(x_levels) - 1, 1) + 0.35)

        # ---- 13. STEP / KAPLAN-MEIER / CDF ----
        elif ctype == "step":
            censor_col = p.get("censor_col")
            groups_st: List[Tuple[str, List[Dict[str, Any]]]] = []
            if group_col:
                g_ord = []
                for r in rows:
                    gv = str(r.get(group_col, "")).strip()
                    if gv and gv not in g_ord:
                        g_ord.append(gv)
                for gv in g_ord:
                    groups_st.append((gv, [r for r in rows if str(r.get(group_col, "")).strip() == gv]))
            else:
                groups_st.append((y_col, rows))

            for s_idx, (s_name, s_rows) in enumerate(groups_st):
                pts_k = []
                for r in s_rows:
                    xv = parse_float(r.get(x_col))
                    yv = parse_float(r.get(y_col))
                    if xv is None or yv is None:
                        continue
                    err_v = parse_float(r.get(yerr_col)) if yerr_col else None
                    cens = str(r.get(censor_col, "")).strip().lower() in {"1", "true", "yes", "censored"} if censor_col else False
                    pts_k.append((xv, yv, err_v, cens, int(r.get("_row_index", -1))))
                pts_k.sort(key=lambda t: t[0])
                if not pts_k:
                    continue
                series_plotted.append(s_name)
                col = colors[s_idx % len(colors)]
                xs_k = [t[0] for t in pts_k]
                ys_k = [t[1] for t in pts_k]
                st_ln, = ax.step(xs_k, ys_k, where="post", color=col, linewidth=preset["line_width"] + 0.15, label=s_name, zorder=3)
                st_ln.set_gid(f"el_p{p_idx}_s{s_idx}_step")
                if any(t[2] is not None and t[2] > 0 for t in pts_k):
                    has_error_bars = True
                    error_kinds_seen.add(p.get("error_type") or "95% CI")
                    lo_k = [y - (t[2] or 0.0) for y, t in zip(ys_k, pts_k)]
                    hi_k = [y + (t[2] or 0.0) for y, t in zip(ys_k, pts_k)]
                    ax.fill_between(xs_k, lo_k, hi_k, step="post", color=col, alpha=0.16, linewidth=0, zorder=2)
                c_pts = [(t[0], t[1]) for t in pts_k if t[3]]
                if c_pts:
                    ax.scatter([c[0] for c in c_pts], [c[1] for c in c_pts], marker="+", s=34, color=col, linewidth=1.2, zorder=4)
                for ei, (xv, yv, ev, _, rid) in enumerate(pts_k):
                    register_element(f"el_p{p_idx}_s{s_idx}_i{ei}", p["panel_id"], s_name, s_idx, xv, yv, ev, p.get("error_type", ""), 1, tbl,
                                     [c for c in [x_col, y_col, group_col, yerr_col] if c], [rid], [yv])

        # ---- 14. AREA / STACKED AREA ----
        elif ctype == "area":
            is_x_num = x_col in tbl["numeric_columns"]
            series_a: List[Tuple[str, List[Dict[str, Any]], str]] = []
            if group_col:
                g_ord = []
                for r in rows:
                    gv = str(r.get(group_col, "")).strip()
                    if gv and gv not in g_ord:
                        g_ord.append(gv)
                for gv in g_ord:
                    series_a.append((gv, [r for r in rows if str(r.get(group_col, "")).strip() == gv], y_col))
            elif y_cols:
                for yc in y_cols:
                    series_a.append((yc, rows, yc))
            else:
                series_a.append((y_col, rows, y_col))

            stacked = bool(p.get("stacked", len(series_a) > 1))
            base_y = None
            for s_idx, (s_name, s_rows, sy_col) in enumerate(series_a):
                entries_a = _aggregate_series(s_rows, x_col, sy_col, None, agg, is_x_num)
                if not entries_a:
                    continue
                series_plotted.append(s_name)
                xs_a = [float(e["x"]) if is_x_num else float(i) for i, e in enumerate(entries_a)]
                ys_a = np.array([float(e["y"]) for e in entries_a], dtype=float)
                col = colors[s_idx % len(colors)]
                if stacked:
                    if base_y is None or len(base_y) != len(ys_a):
                        base_y = np.zeros_like(ys_a)
                    top_y = base_y + ys_a
                    poly = ax.fill_between(xs_a, base_y, top_y, color=col, alpha=0.65, label=s_name, zorder=2 + s_idx * 0.1)
                    ax.plot(xs_a, top_y, color=col, linewidth=1.0, zorder=3)
                    base_y = top_y
                else:
                    poly = ax.fill_between(xs_a, 0.0, ys_a, color=col, alpha=0.35, label=s_name, zorder=2)
                    ax.plot(xs_a, ys_a, color=col, linewidth=preset["line_width"], zorder=3)
                poly.set_gid(f"el_p{p_idx}_s{s_idx}_area")
                for ei, ent in enumerate(entries_a):
                    register_element(f"el_p{p_idx}_s{s_idx}_i{ei}", p["panel_id"], s_name, s_idx, ent["x"], ent["y"], None, "", ent["n"], tbl, [x_col, sy_col], ent["row_indices"], ent["raw_values"])
            if not is_x_num and series_a:
                first_ents = _aggregate_series(series_a[0][1], x_col, series_a[0][2], None, agg, False)
                _apply_cat_xticks(ax, list(range(len(first_ents))), [str(e["x"]) for e in first_ents], p.get("x_tick_rotation"))

        else:
            raise ValueError(f"Unsupported chart_type: '{ctype}'")

        # Common axes labels, scales, limits, reference lines, annotations, legend
        if ctype in {"dot_error", "forest"}:
            ax.set_xlabel(y_label_text)
            ax.set_ylabel(x_label_text)
        elif ctype not in {"pie", "donut"}:
            if ctype == "heatmap":
                if p.get("x_label"):
                    ax.set_xlabel(x_label_text)
                if p.get("y_label"):
                    ax.set_ylabel(p["y_label"])
            elif ctype != "dual_axis":
                ax.set_xlabel(x_label_text)
                ax.set_ylabel(y_label_text)
            else:
                ax.set_xlabel(x_label_text)

        if p.get("x_scale") == "log" and ctype not in {"bar", "grouped_bar", "stacked_bar", "heatmap", "pie", "donut"}:
            ax.set_xscale("log")
        if p.get("y_scale") == "log" and ctype not in {"heatmap", "pie", "donut"}:
            ax.set_yscale("log")
        if p.get("xlim") and len(p["xlim"]) == 2:
            ax.set_xlim(float(p["xlim"][0]), float(p["xlim"][1]))
        if p.get("ylim") and len(p["ylim"]) == 2:
            ax.set_ylim(float(p["ylim"][0]), float(p["ylim"][1]))
            if ctype in {"bar", "grouped_bar", "stacked_bar"} and float(p["ylim"][0]) != 0.0 and p.get("baseline_override_justification"):
                ax.text(0.02, 0.02, f"Note: y-axis starts at {p['ylim'][0]} ({p['baseline_override_justification']})",
                        transform=ax.transAxes, fontsize=max(preset["annotation_size"] - 1.0, 6.0), color="#991B1B")

        # Optional secondary y-axis overlay on line/bar panels for mixed-unit series
        sec_y = p.get("secondary_y")
        extra_leg_handles: List[Any] = []
        extra_leg_labels: List[str] = []
        if isinstance(sec_y, dict) and sec_y.get("col") and ctype in {"line", "bar", "grouped_bar"}:
            s2_col = str(sec_y["col"])
            if s2_col in tbl["columns"]:
                is_x_num_s2 = x_col in tbl["numeric_columns"] and ctype == "line"
                e_s2 = _aggregate_series(rows, x_col, s2_col, None, agg, is_x_num_s2)
                if e_s2:
                    ax2_s = ax.twinx()
                    ax2_s.spines["top"].set_visible(False)
                    xs_s2 = [float(e["x"]) if is_x_num_s2 else float(i) for i, e in enumerate(e_s2)]
                    ys_s2 = [float(e["y"]) for e in e_s2]
                    c_s2 = str(sec_y.get("color") or colors[min(len(series_plotted), len(colors) - 1)])
                    s2_lbl = _format_axis_label(sec_y.get("label"), sec_y.get("unit"), s2_col)
                    l_s2, = ax2_s.plot(xs_s2, ys_s2, color=c_s2, marker="D", ls="--", lw=preset["line_width"], label=s2_lbl, zorder=4)
                    l_s2.set_gid(f"el_p{p_idx}_sec_y")
                    ax2_s.set_ylabel(s2_lbl, color=c_s2)
                    ax2_s.tick_params(axis="y", labelcolor=c_s2)
                    series_plotted.append(s2_lbl)
                    extra_leg_handles.append(l_s2)
                    extra_leg_labels.append(s2_lbl)
                    for ei, ent in enumerate(e_s2):
                        register_element(f"el_p{p_idx}_sec_i{ei}", p["panel_id"], s2_lbl, len(series_plotted) - 1, ent["x"], ent["y"], ent["err"], ent["err_kind"], ent["n"], tbl, [x_col, s2_col], ent["row_indices"], ent["raw_values"])

        # General significance_brackets support for line/scatter/other panels that didn't invoke draw_significance_brackets above
        if p.get("significance_brackets") and ctype not in {"bar", "grouped_bar", "stacked_bar", "box", "violin", "pie", "donut", "heatmap"}:
            draw_significance_brackets({}, ax.get_ylim()[1])

        for ref in p.get("reference_lines") or []:
            rv = float(ref["value"])
            ls_r = ref.get("style", "--")
            if ref.get("axis") == "x":
                ax.axvline(rv, linestyle=ls_r, color="#64748B", linewidth=0.95, zorder=1.5)
            else:
                ax.axhline(rv, linestyle=ls_r, color="#64748B", linewidth=0.95, zorder=1.5)
            if ref.get("label"):
                if ref.get("axis") == "x":
                    ax.text(rv, ax.get_ylim()[1], f" {ref['label']}", va="top", ha="left", fontsize=preset["annotation_size"] - 0.5, color="#475569")
                else:
                    ax.text(ax.get_xlim()[1], rv, f"{ref['label']} ", va="bottom", ha="right", fontsize=preset["annotation_size"] - 0.5, color="#475569")

        for ann in p.get("annotations") or []:
            txt = str(ann.get("text", ""))
            if not txt:
                continue
            coords = ann.get("coords", "axes")
            if ann.get("xy") and ann.get("xytext"):
                ax.annotate(
                    txt, xy=tuple(ann["xy"]), xytext=tuple(ann["xytext"]),
                    xycoords="data" if coords == "data" else "axes fraction",
                    textcoords="data" if coords == "data" else "axes fraction",
                    fontsize=preset["annotation_size"], color="#111827",
                    arrowprops=dict(arrowstyle="->", color="#374151", lw=0.85),
                )
            elif ann.get("xy"):
                tr = ax.transData if coords == "data" else ax.transAxes
                ax.text(ann["xy"][0], ann["xy"][1], txt, transform=tr, fontsize=preset["annotation_size"], color="#111827")

        show_leg_flag = p.get("show_legend", not bool(p.get("direct_labels")))
        volcano_top_legend = (
            ctype == "volcano"
            and show_leg_flag
            and str(p.get("legend_loc", "best")).lower() in {"best", "upper left", "upper right", "upper center", "top"}
        )

        if p.get("title"):
            ax.set_title(str(p["title"]), pad=20 if volcano_top_legend else 7)

        if show_leg_flag and len(series_plotted) > 1 and ctype not in {"dual_axis", "pie", "donut", "heatmap"}:
            handles, lbls_leg = ax.get_legend_handles_labels()
            if extra_leg_handles:
                handles = list(handles) + extra_leg_handles
                lbls_leg = list(lbls_leg) + extra_leg_labels
            if handles:
                if volcano_top_legend:
                    leg = ax.legend(
                        handles, lbls_leg, loc="lower center", bbox_to_anchor=(0.5, 1.01),
                        ncol=min(len(lbls_leg), 3), frameon=False, handletextpad=0.35, columnspacing=1.0,
                    )
                else:
                    leg = ax.legend(handles, lbls_leg, loc=p.get("legend_loc", "best"), frameon=True, framealpha=0.88, edgecolor="#E2E8F0")
                leg.set_gid(f"legend_p{p_idx}")
                legend_labels = list(lbls_leg)

        if n_panels > 1 or p.get("panel_label"):
            ptag = p.get("panel_label") or _format_panel_tag(p_idx, preset["panel_label_style"])
            ax.text(-0.13, 1.02, ptag, transform=ax.transAxes, fontsize=preset["panel_label_size"], fontweight="bold", va="bottom", ha="left", color="#111111")

        ylim_cur = ax.get_ylim() if ctype not in {"pie", "donut"} else (0.0, 1.0)
        panel_audits.append({
            "panel_id": p["panel_id"],
            "chart_type": ctype,
            "data_file": tbl["filename"],
            "x_col": x_col,
            "y_col": y_col,
            "x_unit_in_source": x_hint.get("unit"),
            "y_unit_in_source": y_hint.get("unit"),
            "x_label": ax.get_xlabel() if ctype not in {"pie", "donut"} else x_col,
            "y_label": ax.get_ylabel() if ctype not in {"pie", "donut"} else y_col,
            "series_plotted": series_plotted,
            "legend_labels": legend_labels,
            "auxiliary_legend_labels": auxiliary_legend_labels,
            "has_error_bars": has_error_bars,
            "error_type_declared": p.get("error_type") or (", ".join(sorted(error_kinds_seen)) if error_kinds_seen else ""),
            "error_kinds_seen": sorted(error_kinds_seen),
            "n_values_seen": sorted(set(n_values_seen)),
            "bar_ylim_bottom": float(ylim_cur[0]),
            "baseline_override_justification": p.get("baseline_override_justification", ""),
            "colormap_used": colormap_used,
        })

    if spec.get("title"):
        fig.suptitle(str(spec["title"]), y=0.985, fontsize=preset["title_size"] + 1.5, fontweight="bold", color="#111111")

    if caption_wrapped:
        fig.text(0.015, 0.012, caption_wrapped, ha="left", va="bottom", fontsize=max(preset["annotation_size"] - 0.5, 6.5), color="#334155")

    # Export deliverables
    exports_out: Dict[str, Any] = {}
    dpi = int(spec["export"]["dpi"])
    transp = bool(spec["export"]["transparent"])
    save_kw = {"transparent": transp, "bbox_inches": "tight", "pad_inches": 0.12}

    fig.savefig(svg_path, format="svg", **save_kw)
    exports_out["svg"] = str(svg_path)
    fig.savefig(pdf_path, format="pdf", **save_kw)
    exports_out["pdf"] = str(pdf_path)
    fig.savefig(png_path, format="png", dpi=dpi, **save_kw)
    exports_out["png"] = str(png_path)
    try:
        from PIL import Image  # type: ignore

        gray_path = output_dir / f"{basename}_grayscale.png"
        with Image.open(png_path) as im:
            im.convert("L").save(gray_path, dpi=(dpi, dpi))
        exports_out["grayscale_png"] = str(gray_path)
    except Exception:
        pass

    for extra_fmt in spec["export"]["formats"]:
        if extra_fmt in {"svg", "pdf", "png"}:
            continue
        if extra_fmt in {"tiff", "eps"}:
            ep = output_dir / f"{basename}.{extra_fmt}"
            fig.savefig(ep, format=extra_fmt, dpi=dpi, **save_kw)
            exports_out[extra_fmt] = str(ep)
        elif extra_fmt == "pptx":
            pp = output_dir / f"{basename}.pptx"
            ok_pptx, msg_pptx = export_figure_pptx(
                png_path=png_path,
                pptx_path=pp,
                title=str(spec.get("title") or ""),
                caption=str(spec.get("caption") or ""),
                source_hashes=source_hashes,
                reproduce_cmd=f"python -B {repro_path.name}",
            )
            if ok_pptx:
                exports_out["pptx"] = msg_pptx
            else:
                warnings_out.append({
                    "code": "OPTIONAL_EXPORT_UNAVAILABLE",
                    "message": f"Optional PPTX export skipped ({msg_pptx}).",
                })

    plt.close(fig)

    _write_reproduce_script(
        repro_path, spec_copy_name, input_dir, output_dir, source_hashes,
        export_meta={"journal": journal_name, "dpi": dpi, "formats": spec["export"]["formats"]},
    )
    write_text(legacy_repro_path, repro_path.read_text(encoding="utf-8"))
    exports_out["reproduce_script"] = str(repro_path)
    exports_out["legacy_reproduce_script"] = str(legacy_repro_path)
    exports_out["spec_json"] = str(output_dir / spec_copy_name)

    mapping_doc = {
        "schema_version": "2.0.0",
        "mode": "chart",
        "backend": "matplotlib",
        "journal_preset": journal_name,
        "source_files": [{"filename": k, "sha256": v} for k, v in sorted(source_hashes.items())],
        "element_count": len(mapping_elements),
        "elements": mapping_elements,
        "by_element": {e["element_id"]: e for e in mapping_elements},
        "by_source_column": by_source_column,
        "by_source_row": by_source_row,
    }
    write_json(output_dir / "source_data_mapping.json", mapping_doc)
    write_json(output_dir / "data_provenance.json", mapping_doc)
    write_json(work_dir / "data_provenance.json", mapping_doc)
    exports_out["source_data_mapping"] = str(output_dir / "source_data_mapping.json")
    exports_out["data_provenance"] = str(output_dir / "data_provenance.json")

    return {
        "backend": "matplotlib",
        "exports": exports_out,
        "font_info": font_info,
        "panel_audits": panel_audits,
        "mapping": mapping_doc,
        "warnings": warnings_out,
        "figsize": [fig_w, fig_h],
        "dpi": dpi,
    }
