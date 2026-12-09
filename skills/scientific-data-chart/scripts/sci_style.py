#!/usr/bin/env python3
"""Lightweight Path B journal styling, font resolution, and publication export helper for custom Matplotlib scripts."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_io import discover_fonts, load_presets, sha256_file, write_json


def apply_journal_style(
    journal: str = "nature",
    palette: Optional[str] = None,
    need_cjk: bool = False,
    transparent: bool = False,
) -> Dict[str, Any]:
    """Configure headless Agg Matplotlib rcParams with editable SVG/PDF text and CJK+Latin fonts."""
    import matplotlib  # type: ignore

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # type: ignore

    presets_doc = load_presets()
    preset = presets_doc["presets"].get(journal.lower(), presets_doc["presets"]["nature"])
    pal_name = palette or preset.get("palette", "okabe_ito")
    colors = list(presets_doc["palettes"].get(pal_name, presets_doc["palettes"]["okabe_ito"])["colors"])
    font_info = discover_fonts(preset_name=journal.lower(), need_cjk=need_cjk)

    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": font_info["font_stack"],
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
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
        "savefig.facecolor": "none" if transparent else preset["facecolor"],
        "axes.prop_cycle": matplotlib.cycler(color=colors),
    })
    return {
        "journal": journal.lower(),
        "preset": preset,
        "palette": pal_name,
        "colors": colors,
        "markers": presets_doc["markers"],
        "font_info": font_info,
    }


def despine(ax: Any, keep_right: bool = False, grid_axis: Optional[str] = "y") -> None:
    """Apply clean journal spine and subtle dashed grid formatting."""
    ax.spines["top"].set_visible(False)
    if not keep_right:
        ax.spines["right"].set_visible(False)
    if grid_axis:
        ax.set_axisbelow(True)
        ax.grid(axis=grid_axis, linestyle="--", alpha=0.2, linewidth=0.6, color="#94A3B8")


def add_panel_label(ax: Any, label: str, fontsize: float = 11.0, x: float = -0.13, y: float = 1.03) -> Any:
    """Place a bold aligned panel tag (e.g. 'a', 'A', '(a)') at upper-left outside axes."""
    return ax.text(x, y, label, transform=ax.transAxes, fontsize=fontsize, fontweight="bold", va="bottom", ha="left", color="#111111")


def save_publication_figure(
    fig: Any,
    output_dir: str | Path,
    basename: str = "figure_main",
    dpi: int = 300,
    transparent: bool = False,
    pad_inches: float = 0.12,
) -> Dict[str, str]:
    """Export editable SVG, TrueType PDF, and >=300 DPI PNG consistently."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    svg_p = out / f"{basename}.svg"
    pdf_p = out / f"{basename}.pdf"
    png_p = out / f"{basename}.png"
    kw = {"transparent": transparent, "bbox_inches": "tight", "pad_inches": pad_inches}
    fig.savefig(svg_p, format="svg", **kw)
    fig.savefig(pdf_p, format="pdf", **kw)
    fig.savefig(png_p, format="png", dpi=int(dpi), **kw)
    return {"svg": str(svg_p), "pdf": str(pdf_p), "png": str(png_p)}


def write_source_mapping(
    output_dir: str | Path,
    source_files: List[str | Path],
    elements: List[Dict[str, Any]],
    mode: str = "custom",
    journal: str = "nature",
) -> str:
    """Write standardized source_data_mapping.json for Path B custom Matplotlib figures."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    src_records = []
    for sf in source_files:
        p = Path(sf)
        if p.exists() and p.is_file():
            src_records.append({"filename": p.name, "source_path": str(p.resolve()), "sha256": sha256_file(p)})
    doc = {
        "mode": mode,
        "backend": "custom_matplotlib",
        "journal_preset": journal,
        "source_files": src_records,
        "element_count": len(elements),
        "elements": elements,
    }
    dest = out / "source_data_mapping.json"
    write_json(dest, doc)
    return str(dest)
