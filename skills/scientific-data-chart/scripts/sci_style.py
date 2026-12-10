#!/usr/bin/env python3
"""First-class composable publication styling, statistical annotation, provenance, and export helper (Mode B)."""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_io import (
    compute_ols,
    compute_stats,
    discover_fonts,
    load_presets,
    parse_float,
    sha256_file,
    t_critical_95,
    write_json,
)

HATCH_CYCLE = ["", "///", "...", "xxx", "\\\\\\", "+++", "---", "ooo"]


def _two_tailed_t_pvalue(t_abs: float, df: int) -> Optional[float]:
    """Compute exact two-tailed p-value from |t| and df (uses scipy if present, normal/t approximation fallback)."""
    if df <= 0 or math.isnan(t_abs) or math.isinf(t_abs):
        return None
    try:
        from scipy import stats as _sp_stats  # type: ignore

        return float(2.0 * _sp_stats.t.sf(abs(t_abs), df))
    except Exception:
        # Accurate Cornish-Fisher / Abramowitz-Stegun normal approximation for Student-t
        z = abs(t_abs) * (1.0 - 1.0 / (4.0 * max(df, 1))) / math.sqrt(1.0 + (t_abs * t_abs) / (2.0 * max(df, 1)))
        return float(math.erfc(z / math.sqrt(2.0)))


def apply_journal_style(
    preset: str = "nature",
    journal: Optional[str] = None,
    palette: Optional[str] = None,
    cjk: Any = "auto",
    need_cjk: Optional[bool] = None,
    transparent: bool = False,
) -> Dict[str, Any]:
    """Configure headless Agg Matplotlib rcParams with editable SVG/PDF text, Okabe-Ito/journal palette, and CJK+Latin fonts."""
    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    jname = str(journal or preset or "nature").strip().lower()
    presets_doc = load_presets()
    p_cfg = presets_doc["presets"].get(jname, presets_doc["presets"]["nature"])
    pal_name = palette or p_cfg.get("palette", "okabe_ito")
    colors = list(presets_doc["palettes"].get(pal_name, presets_doc["palettes"]["okabe_ito"])["colors"])

    # Resolve CJK automatically when cjk='auto' (preferring installed CJK fonts in fallback chain without altering Latin first choice)
    if need_cjk is not None:
        use_cjk_first = bool(need_cjk)
    elif isinstance(cjk, bool):
        use_cjk_first = cjk
    else:
        use_cjk_first = jname == "chinese_journal"

    font_info = discover_fonts(preset_name=jname, need_cjk=use_cjk_first)

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": font_info["font_stack"],
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "axes.linewidth": p_cfg["spine_width"],
        "axes.titlesize": p_cfg["title_size"],
        "axes.titleweight": "bold",
        "axes.labelsize": p_cfg["axis_label_size"],
        "xtick.labelsize": p_cfg["tick_size"],
        "ytick.labelsize": p_cfg["tick_size"],
        "legend.fontsize": p_cfg["legend_size"],
        "xtick.direction": p_cfg["tick_direction"],
        "ytick.direction": p_cfg["tick_direction"],
        "xtick.major.width": p_cfg["spine_width"],
        "ytick.major.width": p_cfg["spine_width"],
        "xtick.major.size": 3.5,
        "ytick.major.size": 3.5,
        "axes.spines.top": not bool(p_cfg.get("despine", True)),
        "axes.spines.right": not bool(p_cfg.get("despine", True)),
        "figure.facecolor": p_cfg["facecolor"],
        "axes.facecolor": "#FFFFFF",
        "savefig.facecolor": "none" if transparent else p_cfg["facecolor"],
        "axes.prop_cycle": matplotlib.cycler(color=colors),
    })

    return {
        "journal": jname,
        "preset": p_cfg,
        "palette": pal_name,
        "colors": colors,
        "markers": list(presets_doc["markers"]),
        "linestyles": list(presets_doc["linestyles"]),
        "hatches": list(HATCH_CYCLE),
        "font_info": font_info,
    }


def despine(ax: Any, keep_right: bool = False, grid_axis: Optional[str] = "y") -> None:
    """Apply clean journal spine removal and subtle dashed grid behind data."""
    ax.spines["top"].set_visible(False)
    if not keep_right:
        ax.spines["right"].set_visible(False)
    if grid_axis:
        ax.set_axisbelow(True)
        ax.grid(axis=grid_axis, linestyle="--", alpha=0.2, linewidth=0.6, color="#94A3B8")


def add_panel_label(ax: Any, label: str, fontsize: float = 11.0, x: float = -0.13, y: float = 1.04) -> Any:
    """Place a single bold aligned panel tag outside top-left of axes."""
    return ax.text(x, y, label, transform=ax.transAxes, fontsize=fontsize, fontweight="bold", va="bottom", ha="left", color="#111111")


def add_panel_labels(
    axes: Any,
    style: str = "lowercase_bold",
    x: float = -0.13,
    y: float = 1.04,
    fontsize: float = 11.0,
) -> List[Any]:
    """Label a sequence, dict, or 2D array of Axes cleanly as a/b/c, A/B/C, or (a)/(b)/(c)."""
    if isinstance(axes, dict):
        ax_list = list(axes.values())
    elif hasattr(axes, "flat"):
        ax_list = list(axes.flat)
    elif isinstance(axes, (list, tuple)):
        ax_list = list(axes)
    else:
        ax_list = [axes]

    artists = []
    for idx, ax in enumerate(ax_list):
        if ax is None:
            continue
        low = chr(97 + (idx % 26))
        up = chr(65 + (idx % 26))
        if style == "uppercase_bold":
            tag = up
        elif style == "paren_lowercase":
            tag = f"({low})"
        elif style == "paren_uppercase":
            tag = f"({up})"
        else:
            tag = low
        artists.append(add_panel_label(ax, tag, fontsize=fontsize, x=x, y=y))
    return artists


def add_sig_bracket(
    ax: Any,
    x1: float,
    x2: float,
    y: Optional[float] = None,
    text: str = "***",
    h: Optional[float] = None,
    color: str = "#1A202C",
    lw: float = 0.95,
    fontsize: float = 8.0,
    headroom_frac: float = 0.14,
) -> float:
    """Draw a publication-grade statistical significance bracket and auto-expand y-headroom."""
    xa, xb = (float(x1), float(x2)) if x1 <= x2 else (float(x2), float(x1))
    ylo, yhi = ax.get_ylim()
    span = max(yhi - ylo, 1e-6)

    if y is None:
        # Inspect plotted bars / points in [xa - 0.5, xb + 0.5] to sit cleanly above data
        local_max = ylo
        for patch in getattr(ax, "patches", []):
            if hasattr(patch, "get_x") and hasattr(patch, "get_height"):
                px = patch.get_x() + patch.get_width() / 2.0
                if xa - 0.6 <= px <= xb + 0.6:
                    local_max = max(local_max, patch.get_y() + patch.get_height())
        for col in getattr(ax, "collections", []):
            offs = col.get_offsets()
            if len(offs) > 0:
                for ox, oy in offs:
                    if xa - 0.6 <= ox <= xb + 0.6 and not math.isnan(oy):
                        local_max = max(local_max, float(oy))
        for ln in getattr(ax, "lines", []):
            xd, yd = ln.get_xdata(), ln.get_ydata()
            for ox, oy in zip(xd, yd):
                try:
                    fx, fy = float(ox), float(oy)
                    if xa - 0.6 <= fx <= xb + 0.6 and not math.isnan(fy):
                        local_max = max(local_max, fy)
                except Exception:
                    pass
        y_top = (local_max if local_max > ylo else yhi * 0.85) + span * 0.06
    else:
        y_top = float(y)

    tick_h = float(h) if h is not None else span * 0.026
    ax.plot([xa, xa, xb, xb], [y_top - tick_h, y_top, y_top, y_top - tick_h], color=color, linewidth=lw, clip_on=False, zorder=6)
    ax.text((xa + xb) / 2.0, y_top + span * 0.012, str(text), ha="center", va="bottom", fontsize=fontsize, fontweight="bold", color=color, zorder=7)

    needed_hi = y_top + span * max(headroom_frac, 0.10)
    if needed_hi > yhi:
        ax.set_ylim(ylo, needed_hi)
    return y_top


def add_sample_size_labels(
    ax: Any,
    x_positions: Sequence[float],
    ns: Sequence[int],
    mode: str = "below_xticks",
    fontsize: float = 7.5,
    color: str = "#334155",
) -> None:
    """Annotate exact group sample sizes (n=...) cleanly below x-ticks or above bars."""
    if mode == "below_xticks":
        cur_labels = [t.get_text() for t in ax.get_xticklabels()]
        if len(cur_labels) == len(ns):
            new_labels = [f"{lbl}\n(n={int(n)})" if lbl else f"n={int(n)}" for lbl, n in zip(cur_labels, ns)]
            ax.set_xticks(list(x_positions))
            ax.set_xticklabels(new_labels)
        else:
            ylo, yhi = ax.get_ylim()
            for xp, n in zip(x_positions, ns):
                ax.text(xp, ylo - (yhi - ylo) * 0.08, f"n={int(n)}", ha="center", va="top", fontsize=fontsize, color=color, clip_on=False)
    else:
        ylo, yhi = ax.get_ylim()
        span = max(yhi - ylo, 1e-6)
        for xp, n in zip(x_positions, ns):
            ax.text(xp, ylo + span * 0.025, f"n={int(n)}", ha="center", va="bottom", fontsize=fontsize, color=color, zorder=6)


def add_ols_callout(
    ax: Any,
    x: Sequence[float],
    y: Sequence[float],
    show_ci: bool = True,
    loc: str = "upper left",
    color: str = "#1E293B",
    band_color: str = "#94A3B8",
    show_p: bool = True,
    fontsize: float = 7.5,
) -> Optional[Dict[str, float]]:
    """Plot OLS regression line + 95% CI ribbon and crisp statistical callout box (y, r, R^2, p, n)."""
    import numpy as np  # type: ignore

    pairs = [(parse_float(xv), parse_float(yv)) for xv, yv in zip(x, y)]
    clean = [(float(a), float(b)) for a, b in pairs if a is not None and b is not None]
    if len(clean) < 2:
        return None
    xs = [p[0] for p in clean]
    ys = [p[1] for p in clean]
    ols = compute_ols(xs, ys)
    if not ols:
        return None

    n = int(ols["n"])
    slope, intercept = ols["slope"], ols["intercept"]
    x_grid = np.linspace(min(xs), max(xs), 100)
    y_grid = slope * x_grid + intercept
    ax.plot(x_grid, y_grid, "--", color=color, linewidth=1.35, label="OLS fit", zorder=4)

    p_val: Optional[float] = None
    if n >= 3:
        r2 = min(max(ols["r2"], 0.0), 1.0 - 1e-15)
        t_stat = abs(ols["r"]) * math.sqrt((n - 2) / max(1.0 - r2, 1e-15))
        p_val = _two_tailed_t_pvalue(t_stat, n - 2)
        ols["p_value"] = p_val if p_val is not None else float("nan")
        if show_ci:
            mx = sum(xs) / n
            sxx = sum((xv - mx) ** 2 for xv in xs)
            resid_ss = sum((yv - (slope * xv + intercept)) ** 2 for xv, yv in clean)
            s_err = math.sqrt(max(resid_ss / (n - 2), 0.0))
            t_crit = t_critical_95(n - 2)
            half_band = t_crit * s_err * np.sqrt((1.0 / n) + ((x_grid - mx) ** 2) / max(sxx, 1e-15))
            ax.fill_between(x_grid, y_grid - half_band, y_grid + half_band, color=band_color, alpha=0.22, linewidth=0, zorder=2.5)

    lines = [f"y = {slope:.3g}x {intercept:+.3g}"]
    if show_p and p_val is not None:
        p_str = "p < 0.001" if p_val < 0.001 else f"p = {p_val:.3f}"
        lines.append(f"r = {ols['r']:.3f}, $R^2$ = {ols['r2']:.3f}")
        lines.append(f"{p_str}, n = {n}")
    else:
        lines.append(f"r = {ols['r']:.3f}, $R^2$ = {ols['r2']:.3f}, n = {n}")

    pos_map = {
        "upper left": (0.04, 0.96, "left", "top"),
        "upper right": (0.96, 0.96, "right", "top"),
        "lower left": (0.04, 0.04, "left", "bottom"),
        "lower right": (0.96, 0.04, "right", "bottom"),
    }
    tx, ty, ha, va = pos_map.get(loc, pos_map["upper left"])
    ax.text(
        tx, ty, "\n".join(lines), transform=ax.transAxes, ha=ha, va=va, fontsize=fontsize,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#CBD5E1", alpha=0.92),
        zorder=7,
    )
    return ols


class ProvenanceRecorder:
    """Bidirectional chart-to-source provenance recorder (element <-> source file, columns, row_indices, stats)."""

    def __init__(self, journal: str = "nature", mode: str = "custom") -> None:
        self.journal = journal
        self.mode = mode
        self._source_hashes: Dict[str, Dict[str, str]] = {}
        self._elements: List[Dict[str, Any]] = []
        self._by_source_column: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
        self._by_source_row: Dict[str, Dict[str, List[str]]] = {}

    def register_source(self, source_file: str | Path) -> Dict[str, str]:
        p = Path(source_file)
        fname = p.name
        if fname not in self._source_hashes:
            h = sha256_file(p) if p.exists() and p.is_file() else ""
            self._source_hashes[fname] = {
                "filename": fname,
                "source_path": str(p.resolve()) if p.exists() else str(p),
                "sha256": h,
            }
        return self._source_hashes[fname]

    def record(
        self,
        element_group: str,
        source_file: str | Path,
        columns: Sequence[str],
        row_indices: Sequence[int],
        rendered_values: Optional[Any] = None,
        summary_stats: Optional[Dict[str, Any]] = None,
        panel_id: str = "",
        plotted_value: Optional[float] = None,
        transform: str = "",
        derived_formula: str = "",
        note: str = "",
    ) -> Dict[str, Any]:
        src = self.register_source(source_file)
        cols = [str(c) for c in columns if str(c)]
        rids = [int(r) for r in row_indices]
        if plotted_value is None and isinstance(rendered_values, (int, float)):
            plotted_value = float(rendered_values)
        elif plotted_value is None and isinstance(summary_stats, dict) and summary_stats.get("mean") is not None:
            plotted_value = float(summary_stats["mean"])

        entry: Dict[str, Any] = {
            "element_id": str(element_group),
            "panel_id": str(panel_id),
            "source_file": src["filename"],
            "source_path": src["source_path"],
            "source_sha256": src["sha256"],
            "columns": cols,
            "row_indices": rids,
            "plotted_value": plotted_value,
            "rendered_values": rendered_values,
            "summary_stats": summary_stats or {},
        }
        if transform:
            entry["transform"] = transform
        if derived_formula:
            entry["derived_formula"] = derived_formula
        if note:
            entry["note"] = note
        self._elements.append(entry)

        self._by_source_column.setdefault(src["filename"], {})
        for c in cols:
            self._by_source_column[src["filename"]].setdefault(c, []).append({
                "element_id": str(element_group),
                "panel_id": str(panel_id),
                "row_count": len(rids),
            })
        self._by_source_row.setdefault(src["filename"], {})
        for ri in rids:
            self._by_source_row[src["filename"]].setdefault(str(ri), []).append(str(element_group))
        return entry

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": "2.0.0",
            "mode": self.mode,
            "backend": "custom_matplotlib",
            "journal_preset": self.journal,
            "source_files": list(self._source_hashes.values()),
            "element_count": len(self._elements),
            "elements": self._elements,
            "by_element": {e["element_id"]: e for e in self._elements},
            "by_source_column": self._by_source_column,
            "by_source_row": self._by_source_row,
        }

    def export(self, output_dir: str | Path, work_dir: Optional[str | Path] = None) -> Dict[str, str]:
        doc = self.to_dict()
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        prov_out = out / "data_provenance.json"
        map_out = out / "source_data_mapping.json"
        write_json(prov_out, doc)
        write_json(map_out, doc)
        paths = {"data_provenance": str(prov_out), "source_data_mapping": str(map_out)}
        if work_dir is not None:
            wp = Path(work_dir) / "data_provenance.json"
            write_json(wp, doc)
            paths["work_provenance"] = str(wp)
        return paths


def save_editable_bundle(
    fig: Any,
    out_dir: str | Path,
    stem: str = "figure_main",
    dpi: int = 300,
    transparent: bool = False,
    pad_inches: float = 0.12,
) -> Dict[str, str]:
    """Export editable SVG, vector PDF, 300-DPI PNG, and grayscale print-check PNG in one call."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    svg_p = out / f"{stem}.svg"
    pdf_p = out / f"{stem}.pdf"
    png_p = out / f"{stem}.png"
    gray_p = out / f"{stem}_grayscale.png"

    kw = {"transparent": transparent, "bbox_inches": "tight", "pad_inches": pad_inches}
    fig.savefig(svg_p, format="svg", **kw)
    fig.savefig(pdf_p, format="pdf", **kw)
    fig.savefig(png_p, format="png", dpi=int(dpi), **kw)

    bundle = {"svg": str(svg_p), "pdf": str(pdf_p), "png": str(png_p)}
    try:
        from PIL import Image  # type: ignore

        with Image.open(png_p) as im:
            im.convert("L").save(gray_p, dpi=(int(dpi), int(dpi)))
        bundle["grayscale_png"] = str(gray_p)
    except Exception:
        pass
    return bundle


def save_publication_figure(
    fig: Any,
    output_dir: str | Path,
    basename: str = "figure_main",
    dpi: int = 300,
    transparent: bool = False,
    pad_inches: float = 0.12,
) -> Dict[str, str]:
    """Backward-compatible alias for save_editable_bundle."""
    return save_editable_bundle(fig, out_dir=output_dir, stem=basename, dpi=dpi, transparent=transparent, pad_inches=pad_inches)


def write_source_mapping(
    output_dir: str | Path,
    source_files: List[str | Path],
    elements: List[Dict[str, Any]],
    mode: str = "custom",
    journal: str = "nature",
) -> str:
    """Write standardized bidirectional source_data_mapping.json and data_provenance.json."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    src_records = []
    for sf in source_files:
        p = Path(sf)
        if p.exists() and p.is_file():
            src_records.append({"filename": p.name, "source_path": str(p.resolve()), "sha256": sha256_file(p)})
    by_source_col: Dict[str, Dict[str, List[Dict[str, Any]]]] = {}
    by_source_row: Dict[str, Dict[str, List[str]]] = {}
    for el in elements:
        sf_name = str(el.get("source_file", ""))
        eid = str(el.get("element_id", ""))
        if sf_name:
            for c in el.get("columns") or []:
                by_source_col.setdefault(sf_name, {}).setdefault(str(c), []).append({"element_id": eid, "panel_id": el.get("panel_id", "")})
            for ri in el.get("row_indices") or []:
                by_source_row.setdefault(sf_name, {}).setdefault(str(ri), []).append(eid)
    doc = {
        "schema_version": "2.0.0",
        "mode": mode,
        "backend": "custom_matplotlib",
        "journal_preset": journal,
        "source_files": src_records,
        "element_count": len(elements),
        "elements": elements,
        "by_element": {str(e.get("element_id", i)): e for i, e in enumerate(elements)},
        "by_source_column": by_source_col,
        "by_source_row": by_source_row,
    }
    dest = out / "source_data_mapping.json"
    write_json(dest, doc)
    write_json(out / "data_provenance.json", doc)
    return str(dest)
