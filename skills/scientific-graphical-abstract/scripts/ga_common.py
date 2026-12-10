#!/usr/bin/env python3
"""Shared utilities, journal presets, color science, text layout, and forgiving spec normalization."""

from __future__ import annotations

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as _xml_escape

SKILL_ROOT = Path(__file__).resolve().parent.parent
REFERENCES_DIR = SKILL_ROOT / "references"
TEMPLATES_DIR = SKILL_ROOT / "templates"

HARD_BLOCKER_CODES = {
    "SVG_MISSING_OR_CORRUPT",
    "NON_EDITABLE_TEXT",
    "UNREPLACED_PLACEHOLDER",
    "PHYSICAL_UNIT_MISMATCH",
    "ASPECT_RATIO_MISMATCH",
    "MINI_POSTER_TEXT_OVERLOAD",
    "TOC_MICRO_FONT_UNREADABLE",
    "SEVERE_OVERLAP_OR_CLIPPING",
    "RENDERER_UNAVAILABLE",
    "EXPORT_MISSING",
    "SOURCE_EDIT_DESTRUCTIVE",
}

ADVISORY_WARNING_CODES = {
    "UNVERIFIED_METRIC_ADVISORY",
    "LOW_CONTRAST_ADVISORY",
    "WORD_COUNT_SLIGHTLY_HIGH",
    "MODERATE_CONTRAST",
    "GRAYSCALE_SERIES_SIMILAR",
    "COLORBLIND_PAIR_CLOSE",
    "WHITESPACE_TIGHT",
    "WHITESPACE_SPARSE",
    "CJK_FONT_FALLBACK_NOTICE",
    "MINOR_BBOX_PROXIMITY",
    "TOC_FONT_SMALL",
    "ASPECT_RATIO_NOTICE",
    "PNG_DPI_METADATA_ABSENT",
    "MISSING_SCALE_BAR_OR_CONDITION",
    "MISSING_PROVENANCE_TAG",
    "PLACEHOLDER_TEXT_DETECTED",
}


def normalize_scientific_unit(unit: str) -> str:
    """Normalize equivalent scientific unit spellings (e.g. ug/mL == μg/mL, degC == °C, fold == x)."""
    raw = str(unit or "").strip()
    if not raw:
        return ""
    u = raw.replace("µ", "u").replace("μ", "u").replace("℃", "°C").replace("×", "x")
    u = re.sub(r"\s+", " ", u).strip()
    low = u.lower()
    if low in ("percent", "pct", "%"):
        return "%"
    if low in ("fold", "-fold", "x", "times"):
        return "x"
    if low in ("degc", "deg c", "°c", "c"):
        return "°C"
    if low in ("sec", "secs", "second", "seconds", "s"):
        return "s"
    if low in ("msec", "ms"):
        return "ms"
    if low in ("min", "mins", "minute", "minutes"):
        return "min"
    if low in ("hr", "hrs", "hour", "hours", "h"):
        return "h"
    if low in ("ug/ml", "mcg/ml"):
        return "ug/mL"
    if low in ("mg/ml",):
        return "mg/mL"
    if low in ("ng/ml",):
        return "ng/mL"
    if low in ("pg/ml",):
        return "pg/mL"
    if u in ("uM",):
        return "uM"
    if u in ("nM", "mM", "M"):
        return u
    if low in ("um", "micron", "microns"):
        return "um"
    if low in ("nm", "mm", "cm", "m"):
        return low
    if low in ("umol", "umol/l"):
        return "umol"
    if low == "mv":
        return "mV"
    if low == "v":
        return "V"
    if low == "ma":
        return "mA"
    if low in ("ppm", "ppb", "hz", "khz", "mhz", "kda", "bp", "kb", "db"):
        return low
    return u


def scientific_unit_family(unit: str) -> str:
    """Map normalized unit to its physical dimension family to detect scale/dimension contradictions."""
    nu = normalize_scientific_unit(unit)
    if not nu:
        return ""
    if nu == "%":
        return "percent"
    if nu == "x":
        return "ratio"
    if nu in ("°C", "K"):
        return "temperature"
    if nu in ("s", "ms", "min", "h"):
        return "time"
    if nu in ("ug/mL", "mg/mL", "ng/mL", "pg/mL"):
        return "mass_conc"
    if nu in ("uM", "nM", "mM", "M"):
        return "molarity"
    if nu in ("nm", "um", "mm", "cm", "m"):
        return "length"
    if nu in ("mV", "V"):
        return "voltage"
    if nu in ("mA", "A"):
        return "current"
    if nu in ("ppm", "ppb"):
        return "conc_ratio"
    return nu.lower()


def xml_escape(value: Any) -> str:
    if value is None:
        return ""
    return _xml_escape(str(value), {'"': "&quot;", "'": "&apos;"})


def nice_ticks(vmin: float, vmax: float, max_ticks: int = 5) -> Tuple[float, float, List[float]]:
    """Compute clean human-friendly rounded scientific axis ticks (1, 2, 2.5, 5 x 10^k)."""
    lo, hi = float(vmin), float(vmax)
    if hi <= lo:
        hi = lo + 1.0
    span = hi - lo
    raw_step = span / max(2, max_ticks - 1)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.0:
        nice_step = 1.0 * mag
    elif norm <= 2.0:
        nice_step = 2.0 * mag
    elif norm <= 2.5:
        nice_step = 2.5 * mag
    elif norm <= 5.0:
        nice_step = 5.0 * mag
    else:
        nice_step = 10.0 * mag

    nice_min = math.floor(lo / nice_step + 1e-9) * nice_step
    nice_max = math.ceil(hi / nice_step - 1e-9) * nice_step
    if nice_max <= nice_min:
        nice_max = nice_min + nice_step

    ticks: List[float] = []
    cur = nice_min
    limit = 0
    while cur <= nice_max + nice_step * 1e-6 and limit < 12:
        val = round(cur, 6)
        if abs(val) < 1e-9:
            val = 0.0
        ticks.append(val)
        cur += nice_step
        limit += 1
    return round(nice_min, 6), round(nice_max, 6), ticks


def format_nice_tick(val: float) -> str:
    """Format a nice axis tick cleanly without trailing .0 noise."""
    if abs(val) < 1e-9:
        return "0"
    if abs(val - round(val)) < 1e-5:
        return str(int(round(val)))
    return f"{val:.1f}" if abs(val) >= 1.0 else f"{val:.2g}"


def is_nice_tick_sequence(ticks: List[float]) -> bool:
    """Return True if a sorted numeric tick sequence uses clean rounded intervals (1, 2, 2.5, 5 x 10^k)."""
    if len(ticks) < 2:
        return True
    ordered = sorted(set(round(float(t), 6) for t in ticks))
    if len(ordered) < 2:
        return True
    diffs = [round(ordered[i + 1] - ordered[i], 6) for i in range(len(ordered) - 1)]
    step = diffs[0]
    if step <= 0:
        return False
    # Allow uniform step (within 2% rounding)
    if any(abs(d - step) > max(0.02 * step, 1e-5) for d in diffs):
        return False
    mag = 10.0 ** math.floor(math.log10(step))
    norm = step / mag
    return any(abs(norm - allowed) <= 0.06 for allowed in (1.0, 2.0, 2.5, 5.0, 10.0))


def canonical_element_sha256(elem: ET.Element) -> str:
    """Compute canonicalized XML (C14N) SHA-256 digest so attribute reordering never looks like a mutation."""
    raw = ET.tostring(elem, encoding="unicode")
    try:
        canon = ET.canonicalize(raw, strip_text=True)
    except Exception:
        canon = re.sub(r"\s+", " ", raw).strip()
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def slugify(text: str, default: str = "item") -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(text or "")).strip("_").lower()
    return cleaned or default


def read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    p.write_bytes(text.encode("utf-8"))


def write_text_lf(path: Path, content: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    p.write_bytes(normalized.encode("utf-8"))


def load_journal_specs() -> Dict[str, Any]:
    return read_json(REFERENCES_DIR / "journal_specs.json")


def load_palettes() -> Dict[str, Any]:
    return read_json(REFERENCES_DIR / "palettes.json")


def resolve_journal_spec(preset_name: Optional[str], canvas_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = load_journal_specs()
    presets = data["presets"]
    aliases = data.get("aliases", {})
    key = (preset_name or "nature_banner").strip().lower().replace("-", "_").replace(" ", "_")
    key = aliases.get(key, key)
    if key not in presets:
        key = "nature_banner"
    spec = dict(presets[key])
    spec["preset_key"] = key

    if isinstance(canvas_override, dict):
        w = canvas_override.get("width_px") or canvas_override.get("width")
        h = canvas_override.get("height_px") or canvas_override.get("height")
        unit = str(canvas_override.get("unit", "px")).lower()
        dpi = int(canvas_override.get("target_dpi") or canvas_override.get("dpi") or spec["target_dpi"])
        spec["target_dpi"] = dpi

        if w and h:
            wf, hf = float(w), float(h)
            if unit == "mm":
                spec["print_width_mm"] = wf
                spec["print_height_mm"] = hf
                spec["width_px"] = max(300, int(round(wf / 25.4 * dpi)))
                spec["height_px"] = max(200, int(round(hf / 25.4 * dpi)))
            elif unit == "cm":
                spec["print_width_mm"] = wf * 10.0
                spec["print_height_mm"] = hf * 10.0
                spec["width_px"] = max(300, int(round(wf / 2.54 * dpi)))
                spec["height_px"] = max(200, int(round(hf / 2.54 * dpi)))
            elif unit in ("in", "inch", "inches"):
                spec["print_width_mm"] = wf * 25.4
                spec["print_height_mm"] = hf * 25.4
                spec["width_px"] = max(300, int(round(wf * dpi)))
                spec["height_px"] = max(200, int(round(hf * dpi)))
            else:
                spec["width_px"] = max(300, int(round(wf)))
                spec["height_px"] = max(200, int(round(hf)))
                if canvas_override.get("print_width_mm"):
                    spec["print_width_mm"] = float(canvas_override["print_width_mm"])
                else:
                    spec["print_width_mm"] = round(spec["width_px"] / dpi * 25.4, 2)
                if canvas_override.get("print_height_mm"):
                    spec["print_height_mm"] = float(canvas_override["print_height_mm"])
                else:
                    spec["print_height_mm"] = round(spec["height_px"] / dpi * 25.4, 2)
            spec["aspect_ratio"] = round(spec["width_px"] / float(spec["height_px"]), 4)
            if preset_name and str(preset_name).lower() == "custom":
                spec["preset_key"] = "custom"
                spec["label"] = f"Custom Canvas ({spec['width_px']}x{spec['height_px']} px)"
        if "exact_pixels" in canvas_override:
            spec["exact_pixels"] = bool(canvas_override["exact_pixels"])
    return spec


def resolve_palette(palette_name: Optional[str]) -> Dict[str, Any]:
    data = load_palettes()
    palettes = data["palettes"]
    key = (palette_name or "nature_biomed").strip().lower().replace("-", "_").replace(" ", "_")
    alias_map = {
        "nature": "nature_biomed",
        "biomed": "nature_biomed",
        "bio": "nature_biomed",
        "cell": "cell_molecular",
        "molecular": "cell_molecular",
        "acs": "acs_materials",
        "materials": "acs_materials",
        "chemistry": "acs_materials",
        "okabe": "okabe_ito_clean",
        "okabe_ito": "okabe_ito_clean",
        "colorblind": "okabe_ito_clean",
        "viridis": "viridis_data",
    }
    key = alias_map.get(key, key)
    if key not in palettes:
        key = "nature_biomed"
    pal = dict(palettes[key])
    pal["palette_key"] = key
    return pal


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f\uff00-\uffef]", str(text or "")))


def get_font_stack(language: str = "en", contains_cjk: bool = False) -> str:
    if language in ("zh", "bilingual") or contains_cjk:
        return (
            "'Noto Sans CJK SC', 'Source Han Sans SC', 'Microsoft YaHei', "
            "'PingFang SC', 'WenQuanYi Micro Hei', 'Arial', 'DejaVu Sans', sans-serif"
        )
    return "'Arial', 'Helvetica Neue', 'Liberation Sans', 'DejaVu Sans', 'Noto Sans CJK SC', sans-serif"


def estimate_char_width(ch: str) -> float:
    code = ord(ch)
    if (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or 0x3000 <= code <= 0x303F
        or 0xFF00 <= code <= 0xFFEF
    ):
        return 1.02
    if ch in "ilI1|!.,:;'`":
        return 0.30
    if ch in "fjrt()[]{}-/":
        return 0.38
    if ch in "mwMW@#%&":
        return 0.84
    if ch.isupper():
        return 0.68
    if ch == " ":
        return 0.28
    return 0.54


def estimate_text_width(text: str, font_size: float, bold: bool = False) -> float:
    if not text:
        return 0.0
    factor = 1.06 if bold else 1.0
    return sum(estimate_char_width(c) for c in str(text)) * float(font_size) * factor


def count_editorial_words(text: str) -> int:
    """Count editorial words fairly across English and CJK scripts (~2.5 CJK chars = 1 word)."""
    s = str(text or "").strip()
    if not s:
        return 0
    cjk_chars = re.findall(r"[\u4e00-\u9fff\u3400-\u4dbf]", s)
    non_cjk = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]", " ", s)
    latin_tokens = re.findall(r"[A-Za-z0-9]+(?:[._/%+-][A-Za-z0-9]+)*", non_cjk)
    cjk_words = int(math.ceil(len(cjk_chars) / 2.5)) if cjk_chars else 0
    return len(latin_tokens) + cjk_words


def wrap_text(
    text: str,
    max_width: float,
    font_size: float,
    max_lines: int = 3,
    bold: bool = False,
) -> List[str]:
    """Wrap English and CJK text cleanly without overflowing max_width."""
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return []
    if max_width <= font_size * 1.5:
        return [s[:12]]
    if estimate_text_width(s, font_size, bold) <= max_width:
        return [s]

    # Tokenize keeping CJK characters individually splittable and Latin words intact
    tokens: List[str] = re.findall(r"[\u4e00-\u9fff\u3400-\u4dbf\u3000-\u303f\uff00-\uffef]|[^\s\u4e00-\u9fff]+|\s+", s)
    lines: List[str] = []
    current = ""

    for tok in tokens:
        if not current and tok.isspace():
            continue
        candidate = (current + tok).strip() if not current else (current + tok)
        if estimate_text_width(candidate.rstrip(), font_size, bold) <= max_width:
            current = candidate
        else:
            if current.strip():
                lines.append(current.strip())
                current = "" if tok.isspace() else tok.lstrip()
            else:
                # Single very long token: hard-split by character width
                chunk = ""
                for ch in tok:
                    if estimate_text_width(chunk + ch, font_size, bold) <= max_width or not chunk:
                        chunk += ch
                    else:
                        lines.append(chunk)
                        chunk = ch
                current = chunk

    if current.strip():
        lines.append(current.strip())

    if len(lines) > max_lines:
        kept = lines[:max_lines]
        last = kept[-1]
        while len(last) > 3 and estimate_text_width(last + "...", font_size, bold) > max_width:
            last = last[:-1].rstrip()
        kept[-1] = last.rstrip(" .,;:") + "..."
        return kept
    return lines


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    c = str(hex_color or "#000000").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        return (0, 0, 0)
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16))


def relative_luminance(hex_color: str) -> float:
    r, g, b = [v / 255.0 for v in hex_to_rgb(hex_color)]
    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return round((hi + 0.05) / (lo + 0.05), 2)


def grayscale_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    return round(0.299 * r + 0.587 * g + 0.114 * b, 2)


def simulate_deuteranopia(hex_color: str) -> Tuple[float, float, float]:
    """Viénot 1999 approximate Deuteranopia RGB simulation for colorblind safety audit."""
    r, g, b = hex_to_rgb(hex_color)
    nr = 0.625 * r + 0.375 * g
    ng = 0.700 * r + 0.300 * g
    nb = 0.300 * g + 0.700 * b
    return (nr, ng, nb)


def color_distance(c1: Tuple[float, float, float], c2: Tuple[float, float, float]) -> float:
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(c1, c2)))


def audit_series_accessibility(series_colors: List[str], series_styles: Optional[List[str]] = None) -> Dict[str, Any]:
    """Check both grayscale luminance separation and Deuteranopia pairwise distance."""
    gray_vals = [grayscale_luminance(c) for c in series_colors]
    cb_close: List[Dict[str, Any]] = []
    gray_close: List[Dict[str, Any]] = []
    for i in range(len(series_colors)):
        for j in range(i + 1, len(series_colors)):
            c1, c2 = series_colors[i], series_colors[j]
            d_cb = color_distance(simulate_deuteranopia(c1), simulate_deuteranopia(c2))
            d_gray = abs(gray_vals[i] - gray_vals[j])
            same_style = True
            if series_styles and i < len(series_styles) and j < len(series_styles):
                same_style = series_styles[i] == series_styles[j]
            if d_cb < 32.0 and same_style:
                cb_close.append({"pair": [c1, c2], "deuteranopia_dist": round(d_cb, 1)})
            if d_gray < 18.0 and same_style:
                gray_close.append({"pair": [c1, c2], "grayscale_delta": round(d_gray, 1)})
    return {
        "series_count": len(series_colors),
        "grayscale_luminance": gray_vals,
        "colorblind_close_pairs": cb_close,
        "grayscale_close_pairs": gray_close,
        "colorblind_safe": len(cb_close) == 0,
        "grayscale_distinguishable": len(gray_close) == 0,
    }


def _norm_bullet(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        text = item.get("text") or item.get("label") or item.get("point") or item.get("content") or ""
        return {
            "text": str(text).strip(),
            "provenance": str(item.get("provenance") or item.get("source") or "").strip(),
            "emphasis": bool(item.get("emphasis", False)),
        }
    return {"text": str(item).strip(), "provenance": "", "emphasis": False}


def _norm_kpi(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        val = item.get("value")
        if val is None:
            val = item.get("metric") or item.get("number") or ""
        return {
            "value": str(val).strip(),
            "unit": str(item.get("unit") or "").strip(),
            "label": str(item.get("label") or item.get("name") or item.get("title") or "").strip(),
            "delta": str(item.get("delta") or item.get("change") or item.get("comparison") or "").strip(),
            "condition": str(item.get("condition") or "").strip(),
            "tone": str(item.get("tone") or "accent").strip().lower(),
            "provenance": str(item.get("provenance") or item.get("source") or "").strip(),
        }
    s = str(item).strip()
    m = re.match(r"^([+-]?\d+(?:\.\d+)?(?:\s*[%xX×]|(?:\s*[a-zA-Z/^-]+))?)\s+(.+)$", s)
    if m:
        return {"value": m.group(1), "unit": "", "label": m.group(2), "delta": "", "condition": "", "tone": "accent", "provenance": ""}
    return {"value": s, "unit": "", "label": "", "delta": "", "condition": "", "tone": "accent", "provenance": ""}


def _norm_chart(raw_chart: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw_chart, dict):
        return None
    ctype = str(raw_chart.get("type") or raw_chart.get("chart_type") or "bar").strip().lower()
    alias = {
        "bars": "bar",
        "bar_chart": "bar",
        "vertical_bar": "bar",
        "horizontal_bar": "bar",
        "grouped": "grouped_bar",
        "line": "line_series",
        "lines": "line_series",
        "curve": "line_series",
        "xy": "scatter",
        "heatmap": "heatmap_grid",
        "matrix": "heatmap_grid",
    }
    ctype = alias.get(ctype, ctype)
    categories = [str(c) for c in (raw_chart.get("categories") or raw_chart.get("labels") or raw_chart.get("x") or [])]
    series_raw = raw_chart.get("series") or raw_chart.get("datasets") or []
    if not series_raw and raw_chart.get("values"):
        series_raw = [{"name": raw_chart.get("y_label") or "Value", "values": raw_chart["values"], "errors": raw_chart.get("errors", [])}]

    series: List[Dict[str, Any]] = []
    for idx, s in enumerate(series_raw):
        if isinstance(s, dict):
            vals = [float(v) for v in (s.get("values") or s.get("y") or []) if v is not None]
            errs = [float(e) for e in (s.get("errors") or s.get("sd") or s.get("sem") or []) if e is not None]
            pts_raw = s.get("points") or []
            pts = [[float(p[0]), float(p[1])] for p in pts_raw if isinstance(p, (list, tuple)) and len(p) >= 2]
            series.append({
                "name": str(s.get("name") or s.get("label") or f"Series {idx + 1}"),
                "values": vals,
                "errors": errs,
                "points": pts,
                "color": str(s.get("color") or "").strip(),
                "provenance": str(s.get("provenance") or s.get("source") or raw_chart.get("provenance") or "").strip(),
            })
    return {
        "type": ctype,
        "title": str(raw_chart.get("title") or "").strip(),
        "x_label": str(raw_chart.get("x_label") or "").strip(),
        "y_label": str(raw_chart.get("y_label") or "").strip(),
        "unit": str(raw_chart.get("unit") or "").strip(),
        "categories": categories,
        "series": series,
        "matrix": raw_chart.get("matrix") or [],
        "row_labels": [str(r) for r in (raw_chart.get("row_labels") or [])],
        "col_labels": [str(c) for c in (raw_chart.get("col_labels") or [])],
        "significance": str(raw_chart.get("significance") or raw_chart.get("p_value") or "").strip(),
        "provenance": str(raw_chart.get("provenance") or raw_chart.get("source") or "").strip(),
        "data_file": str(raw_chart.get("data_file") or raw_chart.get("csv_file") or "").strip(),
        "x_col": str(raw_chart.get("x_col") or "").strip(),
        "y_col": str(raw_chart.get("y_col") or "").strip(),
        "group_col": str(raw_chart.get("group_col") or "").strip(),
        "aggregate": str(raw_chart.get("aggregate") or "mean_sd").strip().lower(),
    }


def _norm_motif(raw_motif: Any) -> Optional[Dict[str, Any]]:
    if not raw_motif:
        return None
    if isinstance(raw_motif, str):
        return {"type": raw_motif.strip().lower(), "labels": [], "caption": "", "causal_edges": [], "provenance": ""}
    if not isinstance(raw_motif, dict):
        return None
    mtype = str(raw_motif.get("type") or raw_motif.get("kind") or raw_motif.get("motif") or "none").strip().lower()
    labels = [str(x).strip() for x in (raw_motif.get("labels") or raw_motif.get("entities") or raw_motif.get("nodes") or []) if str(x).strip()]
    return {
        "type": mtype,
        "labels": labels,
        "caption": str(raw_motif.get("caption") or raw_motif.get("note") or "").strip(),
        "causal_edges": list(raw_motif.get("causal_edges") or raw_motif.get("edges") or []),
        "provenance": str(raw_motif.get("provenance") or raw_motif.get("source") or "").strip(),
    }


def normalize_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Forgiving normalizer converting shorthand LLM specs into canonical ga_spec format."""
    if not isinstance(raw, dict):
        raise ValueError("Specification root must be a JSON object.")

    spec: Dict[str, Any] = {}
    spec["mode"] = str(raw.get("mode") or ("edit" if raw.get("edit_plan") or raw.get("edit_operations") else "create")).strip().lower()
    spec["case_id"] = str(raw.get("case_id") or raw.get("id") or "case_unknown").strip()
    spec["title"] = str(raw.get("title") or raw.get("headline") or "").strip()
    spec["subtitle"] = str(raw.get("subtitle") or raw.get("subheadline") or "").strip()
    spec["takeaway_conclusion"] = str(
        raw.get("takeaway_conclusion") or raw.get("conclusion") or raw.get("takeaway") or ""
    ).strip()

    preset = raw.get("journal_preset") or raw.get("preset") or raw.get("journal") or "nature_banner"
    canvas = dict(raw.get("canvas") or {})
    for k_src, k_dst in [("width_px", "width_px"), ("height_px", "height_px"), ("width", "width_px"), ("height", "height_px"), ("dpi", "target_dpi"), ("target_dpi", "target_dpi")]:
        if k_src in raw and k_dst not in canvas and raw[k_src] is not None:
            canvas[k_dst] = raw[k_src]
    spec["journal_preset"] = str(preset)
    spec["canvas"] = canvas
    spec["resolved_journal"] = resolve_journal_spec(spec["journal_preset"], canvas)

    spec["layout"] = str(raw.get("layout") or raw.get("layout_mode") or "auto").strip().lower()
    spec["palette"] = str(raw.get("palette") or raw.get("theme") or "nature_biomed").strip().lower()
    spec["language"] = str(raw.get("language") or raw.get("lang") or "en").strip().lower()
    spec["show_header"] = bool(raw.get("show_header", True))
    spec["show_footer_legend"] = bool(raw.get("show_footer_legend", True))

    cond_raw = raw.get("conditions") or raw.get("condition_tags") or []
    if isinstance(cond_raw, str):
        cond_raw = [c.strip() for c in cond_raw.split(",") if c.strip()]
    spec["conditions"] = [str(c).strip() for c in cond_raw if str(c).strip()]

    sb = raw.get("scale_bar")
    if isinstance(sb, str) and sb.strip():
        spec["scale_bar"] = {"label": sb.strip(), "provenance": ""}
    elif isinstance(sb, dict) and sb.get("label"):
        spec["scale_bar"] = {"label": str(sb["label"]).strip(), "provenance": str(sb.get("provenance") or "")}
    else:
        spec["scale_bar"] = None

    legend_raw = raw.get("legend") or raw.get("legend_items") or []
    legend: List[Dict[str, Any]] = []
    for idx, item in enumerate(legend_raw):
        if isinstance(item, dict):
            legend.append({
                "label": str(item.get("label") or item.get("name") or f"Item {idx + 1}").strip(),
                "color": str(item.get("color") or "").strip(),
                "series_index": item.get("series_index", idx),
                "shape": str(item.get("shape") or "swatch").strip().lower(),
                "unit": str(item.get("unit") or "").strip(),
                "provenance": str(item.get("provenance") or item.get("source") or "").strip(),
            })
        elif str(item).strip():
            legend.append({"label": str(item).strip(), "color": "", "series_index": idx, "shape": "swatch", "unit": "", "provenance": ""})
    spec["legend"] = legend

    panels_raw = raw.get("panels") or raw.get("sections") or raw.get("stages") or []
    panels: List[Dict[str, Any]] = []
    default_roles = ["problem", "mechanism", "result", "conclusion"]
    for idx, p in enumerate(panels_raw):
        if not isinstance(p, dict):
            p = {"title": str(p)}
        role = str(p.get("role") or p.get("stage") or default_roles[min(idx, len(default_roles) - 1)]).strip().lower()
        pid = str(p.get("id") or f"panel_{idx + 1}_{slugify(role)}")
        bullets_raw = p.get("bullets") or p.get("points") or p.get("items") or []
        if isinstance(bullets_raw, str):
            bullets_raw = [bullets_raw]
        kpis_raw = p.get("kpis") or p.get("metrics") or p.get("badges") or []
        motif = _norm_motif(p.get("motif") or p.get("visual") or p.get("icon"))
        chart = _norm_chart(p.get("mini_chart") or p.get("chart") or p.get("data_plot"))
        panels.append({
            "id": pid,
            "role": role,
            "step_badge": str(p.get("step_badge") or p.get("badge") or f"{idx + 1}. {role.upper()}").strip(),
            "title": str(p.get("title") or p.get("heading") or f"Stage {idx + 1}").strip(),
            "subtitle": str(p.get("subtitle") or "").strip(),
            "width_weight": float(p["width_weight"]) if p.get("width_weight") else 0.0,
            "bullets": [_norm_bullet(b) for b in bullets_raw if _norm_bullet(b)["text"]],
            "motif": motif,
            "mini_chart": chart,
            "kpis": [_norm_kpi(k) for k in kpis_raw if _norm_kpi(k)["value"] or _norm_kpi(k)["label"]],
            "provenance": str(p.get("provenance") or p.get("source") or "").strip(),
        })
    spec["panels"] = panels

    conns_raw = raw.get("connectors") or raw.get("arrows") or raw.get("flows") or []
    connectors: List[Dict[str, Any]] = []
    for c in conns_raw:
        if isinstance(c, dict):
            connectors.append({
                "from_panel": str(c.get("from_panel") or c.get("from") or "").strip(),
                "to_panel": str(c.get("to_panel") or c.get("to") or "").strip(),
                "label": str(c.get("label") or "").strip(),
                "relation": str(c.get("relation") or c.get("type") or "flow").strip().lower(),
                "provenance": str(c.get("provenance") or c.get("source") or "").strip(),
            })
    spec["connectors"] = connectors

    spec["sources"] = list(raw.get("sources") or [])
    unc = raw.get("uncertainty") or raw.get("limitations") or []
    if isinstance(unc, str):
        unc = [unc]
    spec["uncertainty"] = [str(u).strip() for u in unc if str(u).strip()]

    if raw.get("edit_plan") or raw.get("edit_operations"):
        ep = dict(raw.get("edit_plan") or {})
        if raw.get("edit_operations") and "operations" not in ep:
            ep["operations"] = raw["edit_operations"]
        if raw.get("source_svg") and "source_svg" not in ep:
            ep["source_svg"] = raw["source_svg"]
        spec["edit_plan"] = ep
    else:
        spec["edit_plan"] = None

    # Auto-detect CJK language if CJK characters appear in title/panels
    sample_text = " ".join(
        [spec["title"], spec["subtitle"], spec["takeaway_conclusion"]]
        + [p["title"] for p in panels]
        + [b["text"] for p in panels for b in p["bullets"]]
    )
    spec["contains_cjk"] = has_cjk(sample_text)
    if spec["contains_cjk"] and spec["language"] == "en":
        spec["language"] = "bilingual"

    return spec
