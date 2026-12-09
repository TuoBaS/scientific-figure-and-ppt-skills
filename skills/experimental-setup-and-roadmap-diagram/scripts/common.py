#!/usr/bin/env python3
"""Shared utilities, palettes, modalities, IR normalization, font discovery, and output contract mapping."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Colorblind-Safe Publication Palettes (Okabe-Ito, Nature, IEEE, Bio-Pastel)
# ---------------------------------------------------------------------------

PALETTES: Dict[str, Dict[str, Any]] = {
    "okabe_ito": {
        "name": "Okabe-Ito Colorblind-Safe",
        "bg": "#FFFFFF",
        "canvas_border": "#E2E8F0",
        "title": "#0F172A",
        "subtitle": "#475569",
        "text_primary": "#0F172A",
        "text_secondary": "#334155",
        "text_muted": "#64748B",
        "card_fill": "#FFFFFF",
        "card_stroke": "#334155",
        "badge_bg": "#F1F5F9",
        "badge_stroke": "#CBD5E1",
        "badge_text": "#1E293B",
        "zone_fills": ["#F0F6FC", "#EFFAF5", "#FFF7ED", "#F5F3FF", "#FEF2F2", "#F8FAFC"],
        "zone_strokes": ["#0072B2", "#009E73", "#D55E00", "#7B4B94", "#CC79A7", "#475569"],
        "phase_headers": ["#0072B2", "#009E73", "#D55E00", "#7B4B94", "#0F4C81", "#334155"],
        "accent": "#0072B2",
        "step_badge_bg": "#0F172A",
        "step_badge_text": "#FFFFFF",
    },
    "nature_clean": {
        "name": "Nature Clean Editorial",
        "bg": "#FFFFFF",
        "canvas_border": "#DCE3EB",
        "title": "#111827",
        "subtitle": "#4B5563",
        "text_primary": "#111827",
        "text_secondary": "#374151",
        "text_muted": "#6B7280",
        "card_fill": "#FFFFFF",
        "card_stroke": "#374151",
        "badge_bg": "#F3F4F6",
        "badge_stroke": "#D1D5DB",
        "badge_text": "#1F2937",
        "zone_fills": ["#EEF5FB", "#EDF7F2", "#FDF4EC", "#F3EFFA", "#FBF0F4", "#F8FAFC"],
        "zone_strokes": ["#2B6CB0", "#2F855A", "#C05621", "#6B46C1", "#B83280", "#4A5568"],
        "phase_headers": ["#1E4E8C", "#226F54", "#B8501F", "#5B3FA6", "#2B6CB0", "#374151"],
        "accent": "#1E4E8C",
        "step_badge_bg": "#1E4E8C",
        "step_badge_text": "#FFFFFF",
    },
    "ieee_technical": {
        "name": "IEEE Technical Schematic",
        "bg": "#FFFFFF",
        "canvas_border": "#CBD5E1",
        "title": "#0F172A",
        "subtitle": "#334155",
        "text_primary": "#0F172A",
        "text_secondary": "#1E293B",
        "text_muted": "#475569",
        "card_fill": "#FFFFFF",
        "card_stroke": "#1E293B",
        "badge_bg": "#F8FAFC",
        "badge_stroke": "#94A3B8",
        "badge_text": "#0F172A",
        "zone_fills": ["#F1F5F9", "#EFF6FF", "#ECFEFF", "#F0FDF4", "#FFFBEB", "#FAF5FF"],
        "zone_strokes": ["#1D4ED8", "#0E7490", "#15803D", "#B45309", "#6D28D9", "#334155"],
        "phase_headers": ["#1E3A8A", "#0F766E", "#166534", "#9A3412", "#4C1D95", "#1E293B"],
        "accent": "#1D4ED8",
        "step_badge_bg": "#1E3A8A",
        "step_badge_text": "#FFFFFF",
    },
    "bio_pastel": {
        "name": "Biomedical Clean",
        "bg": "#FFFFFF",
        "canvas_border": "#DCE4EC",
        "title": "#0F172A",
        "subtitle": "#475569",
        "text_primary": "#0F172A",
        "text_secondary": "#334155",
        "text_muted": "#64748B",
        "card_fill": "#FFFFFF",
        "card_stroke": "#334155",
        "badge_bg": "#F1F7F6",
        "badge_stroke": "#B8D8D2",
        "badge_text": "#134E4A",
        "zone_fills": ["#ECFDF5", "#EFF6FF", "#FDF2F8", "#FFF7ED", "#F5F3FF", "#F8FAFC"],
        "zone_strokes": ["#0D9488", "#2563EB", "#BE185D", "#D97706", "#7C3AED", "#475569"],
        "phase_headers": ["#0F766E", "#1D4ED8", "#9D174D", "#B45309", "#6D28D9", "#334155"],
        "accent": "#0F766E",
        "step_badge_bg": "#0F766E",
        "step_badge_text": "#FFFFFF",
    },
}


# ---------------------------------------------------------------------------
# Standardized Physical / Logical Flow Modalities (Color + Line Style Coded)
# ---------------------------------------------------------------------------

FLOW_MODALITIES: Dict[str, Dict[str, Any]] = {
    "optical_beam": {
        "label_en": "Optical Beam",
        "label_zh": "光路 / 激光束",
        "color": "#D55E00",
        "width": 2.6,
        "dasharray": "",
        "halo": "#FDE6D2",
        "routing": "optical",
    },
    "fluid_gas_flow": {
        "label_en": "Fluid / Gas Flow",
        "label_zh": "流体 / 气路",
        "color": "#0072B2",
        "width": 2.4,
        "dasharray": "",
        "halo": "",
        "routing": "orthogonal",
    },
    "material_sample": {
        "label_en": "Sample / Material Flow",
        "label_zh": "样品 / 物料流向",
        "color": "#009E73",
        "width": 2.4,
        "dasharray": "",
        "halo": "",
        "routing": "orthogonal",
    },
    "electrical_power": {
        "label_en": "Electrical / Power",
        "label_zh": "电路 / 供电",
        "color": "#B86B00",
        "width": 2.6,
        "dasharray": "10,3",
        "halo": "",
        "routing": "orthogonal",
    },
    "control_data_signal": {
        "label_en": "Control / Data Signal",
        "label_zh": "控制 / 数据信号",
        "color": "#7B4B94",
        "width": 2.1,
        "dasharray": "6,4",
        "halo": "",
        "routing": "orthogonal",
    },
    "thermal_link": {
        "label_en": "Thermal / Heat Transfer",
        "label_zh": "热传导 / 温控",
        "color": "#C0392B",
        "width": 2.2,
        "dasharray": "9,3,2,3",
        "halo": "",
        "routing": "orthogonal",
    },
    "mechanical_link": {
        "label_en": "Mechanical / Structural",
        "label_zh": "机械耦合 / 支撑",
        "color": "#475569",
        "width": 2.0,
        "dasharray": "2,3",
        "halo": "",
        "routing": "orthogonal",
    },
    "workflow_sequence": {
        "label_en": "Process / Stage Sequence",
        "label_zh": "步骤 / 阶段推进",
        "color": "#1E3A5F",
        "width": 2.3,
        "dasharray": "",
        "halo": "",
        "routing": "orthogonal",
    },
    "feedback_loop": {
        "label_en": "Feedback / Recycle Loop",
        "label_zh": "闭环反馈 / 循环回流",
        "color": "#9B2C5E",
        "width": 2.1,
        "dasharray": "7,4",
        "halo": "",
        "routing": "feedback",
    },
    "waste_exhaust": {
        "label_en": "Waste / Exhaust Outlet",
        "label_zh": "尾气 / 废液排放",
        "color": "#64748B",
        "width": 2.0,
        "dasharray": "4,3",
        "halo": "",
        "routing": "orthogonal",
    },
    "activation": {
        "label_en": "Activation / Promotion",
        "label_zh": "激活 / 促进",
        "color": "#009E73",
        "width": 2.3,
        "dasharray": "",
        "halo": "",
        "routing": "orthogonal",
        "end_cap": "arrow",
    },
    "inhibition": {
        "label_en": "Inhibition",
        "label_zh": "抑制 / 阻断 (-|)",
        "color": "#C0392B",
        "width": 2.3,
        "dasharray": "",
        "halo": "",
        "routing": "orthogonal",
        "end_cap": "t_bar",
    },
    "phosphorylation": {
        "label_en": "Phosphorylation",
        "label_zh": "磷酸化修饰 (+P)",
        "color": "#7B4B94",
        "width": 2.2,
        "dasharray": "",
        "halo": "",
        "routing": "orthogonal",
        "end_cap": "arrow",
        "edge_badge": "+P",
    },
}

MODALITY_ALIASES: Dict[str, str] = {
    "optical": "optical_beam",
    "laser": "optical_beam",
    "light": "optical_beam",
    "beam": "optical_beam",
    "photon": "optical_beam",
    "optics": "optical_beam",
    "fluorescence": "optical_beam",
    "fluid": "fluid_gas_flow",
    "gas": "fluid_gas_flow",
    "liquid": "fluid_gas_flow",
    "pipe": "fluid_gas_flow",
    "tubing": "fluid_gas_flow",
    "airflow": "fluid_gas_flow",
    "electrolyte": "fluid_gas_flow",
    "carrier_gas": "fluid_gas_flow",
    "material": "material_sample",
    "sample": "material_sample",
    "reagent": "material_sample",
    "product": "material_sample",
    "biological": "material_sample",
    "media": "material_sample",
    "electrical": "electrical_power",
    "power": "electrical_power",
    "wire": "electrical_power",
    "current": "electrical_power",
    "voltage": "electrical_power",
    "dc": "electrical_power",
    "ac": "electrical_power",
    "signal": "control_data_signal",
    "data": "control_data_signal",
    "control": "control_data_signal",
    "daq": "control_data_signal",
    "trigger": "control_data_signal",
    "telemetry": "control_data_signal",
    "digital": "control_data_signal",
    "information": "control_data_signal",
    "thermal": "thermal_link",
    "heat": "thermal_link",
    "cooling": "thermal_link",
    "temperature": "thermal_link",
    "mechanical": "mechanical_link",
    "motion": "mechanical_link",
    "stage": "mechanical_link",
    "sequence": "workflow_sequence",
    "step": "workflow_sequence",
    "workflow": "workflow_sequence",
    "process": "workflow_sequence",
    "dependency": "workflow_sequence",
    "roadmap": "workflow_sequence",
    "next": "workflow_sequence",
    "feedback": "feedback_loop",
    "recycle": "feedback_loop",
    "loop": "feedback_loop",
    "iteration": "feedback_loop",
    "return": "feedback_loop",
    "waste": "waste_exhaust",
    "exhaust": "waste_exhaust",
    "vent": "waste_exhaust",
    "drain": "waste_exhaust",
    "purge": "waste_exhaust",
    "activate": "activation",
    "promote": "activation",
    "upregulate": "activation",
    "induce": "activation",
    "stimulate": "activation",
    "inhibit": "inhibition",
    "block": "inhibition",
    "repress": "inhibition",
    "suppress": "inhibition",
    "antagonize": "inhibition",
    "t_bar": "inhibition",
    "tbar": "inhibition",
    "phospho": "phosphorylation",
    "phosphorylate": "phosphorylation",
    "ptm": "phosphorylation",
}

DIAGRAM_TYPE_ALIASES: Dict[str, str] = {
    "apparatus": "apparatus",
    "setup": "apparatus",
    "experimental_setup": "apparatus",
    "schematic": "apparatus",
    "instrument": "apparatus",
    "optical_setup": "apparatus",
    "reactor": "apparatus",
    "equipment": "apparatus",
    "bio_workflow": "bio_workflow",
    "biological": "bio_workflow",
    "biological_workflow": "bio_workflow",
    "mechanism": "bio_workflow",
    "signaling": "bio_workflow",
    "pathway": "bio_workflow",
    "assay": "bio_workflow",
    "process_flow": "process_flow",
    "process": "process_flow",
    "flowchart": "process_flow",
    "protocol": "process_flow",
    "workflow": "process_flow",
    "technical_roadmap": "technical_roadmap",
    "roadmap": "technical_roadmap",
    "technical_route": "technical_roadmap",
    "route": "technical_roadmap",
    "pipeline": "technical_roadmap",
    "research_roadmap": "technical_roadmap",
    "hybrid": "hybrid",
    "combined": "hybrid",
}

# ---------------------------------------------------------------------------
# QA Severity Classification: Hard Blockers vs Advisory Warnings
# ---------------------------------------------------------------------------

HARD_BLOCKER_CODES = {
    "SVG_MISSING_OR_INVALID_XML",
    "NON_EDITABLE_OUTPUT",
    "DISCONNECTED_OR_DANGLING_FLOW",
    "PHYSICAL_UNIT_CONTRADICTION",
    "MISSING_MODALITY_LEGEND",
    "SEVERE_TEXT_OVERLAP_OR_CLIPPING",
    "UNTOUCHED_LAYER_CORRUPTED",
    "RENDERER_UNAVAILABLE_OR_EXPORT_FAILED",
    "PLACEHOLDER_TOKEN_DETECTED",
}

ADVISORY_WARNING_CODES = {
    "UNVERIFIED_PARAMETER_ADVISORY",
    "MISSING_MODALITY_LEGEND_ADVISORY",
    "BORDER_MARGIN_ADVISORY",
    "MINOR_TEXT_TIGHTNESS",
    "LOW_CONTRAST_SECONDARY_TEXT",
    "LONG_LABEL_TEXT",
    "HIGH_ELEMENT_DENSITY",
    "MISSING_OPTIONAL_SOURCE_REF",
    "UNCERTAINTY_ITEMS_PRESENT",
    "FALLBACK_RENDERER_DASH_LIMITATION",
    "CJK_FONT_FALLBACK_USED",
    "EMPTY_SUBTITLE",
    "DENSE_WHITESPACE_IMBALANCE",
}

PLACEHOLDER_REGEX = re.compile(r"\b(?:TODO|TBD|FIXME|XXX|PLACEHOLDER)\b")


# ---------------------------------------------------------------------------
# Basic I/O, Escaping, Hashing
# ---------------------------------------------------------------------------

def read_json(path: str | Path) -> Any:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path: str | Path, data: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_text(path: str | Path, text: str) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def xml_escape(text: Any) -> str:
    s = "" if text is None else str(text)
    return (
        s.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_xml_hash(el: ET.Element) -> str:
    """Compute canonical XML SHA-256 invariant to attribute ordering and insignificant whitespace."""
    raw = ET.tostring(el, encoding="unicode")
    try:
        canon = ET.canonicalize(raw, strip_text=True)
        return sha256_text(canon)
    except Exception:
        return sha256_text(re.sub(r"\s+", " ", raw).strip())


# ---------------------------------------------------------------------------
# CJK-Aware Font Discovery & Text Metrics
# ---------------------------------------------------------------------------

def discover_font_stack() -> Dict[str, Any]:
    """Discover installed CJK + Latin fonts cleanly on Linux (fc-list) or Windows/macOS."""
    preferred_cjk = [
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "Source Han Sans CN",
        "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei",
        "Microsoft YaHei",
        "PingFang SC",
        "SimHei",
        "Droid Sans Fallback",
    ]
    preferred_latin = [
        "DejaVu Sans",
        "Liberation Sans",
        "Inter",
        "Helvetica Neue",
        "Arial",
        "Segoe UI",
    ]
    installed: List[str] = []
    method = "os_default"

    if shutil.which("fc-list"):
        method = "fc-list"
        try:
            proc = subprocess.run(
                ["fc-list", ":", "family"],
                capture_output=True,
                text=True,
                timeout=8,
            )
            if proc.returncode == 0:
                seen = set()
                for line in proc.stdout.splitlines():
                    for fam in line.split(","):
                        fam_s = fam.strip()
                        if fam_s and fam_s not in seen:
                            seen.add(fam_s)
                            installed.append(fam_s)
        except Exception:
            pass
    elif os.name == "nt":
        method = "windows_fonts_dir"
        fonts_dir = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
        win_map = {
            "msyh.ttc": "Microsoft YaHei",
            "msyhbd.ttc": "Microsoft YaHei",
            "simhei.ttf": "SimHei",
            "simsun.ttc": "SimSun",
            "segoeui.ttf": "Segoe UI",
            "arial.ttf": "Arial",
        }
        if fonts_dir.exists():
            for fname, fam in win_map.items():
                if (fonts_dir / fname).exists() and fam not in installed:
                    installed.append(fam)

    installed_lower = {f.lower(): f for f in installed}
    found_cjk: List[str] = []
    for cand in preferred_cjk:
        if cand.lower() in installed_lower:
            found_cjk.append(installed_lower[cand.lower()])
        else:
            for k, orig in installed_lower.items():
                if cand.lower() in k and orig not in found_cjk:
                    found_cjk.append(orig)
                    break

    found_latin: List[str] = []
    for cand in preferred_latin:
        if cand.lower() in installed_lower:
            found_latin.append(installed_lower[cand.lower()])

    stack_parts: List[str] = []
    for f in found_cjk[:3] + found_latin[:2]:
        if f not in stack_parts:
            stack_parts.append(f)
    for fallback in [
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "WenQuanYi Micro Hei",
        "Microsoft YaHei",
        "DejaVu Sans",
        "Arial",
        "sans-serif",
    ]:
        if fallback not in stack_parts:
            stack_parts.append(fallback)

    def _q(name: str) -> str:
        return f"'{name}'" if " " in name else name

    return {
        "method": method,
        "cjk_fonts_found": found_cjk,
        "latin_fonts_found": found_latin,
        "has_verified_cjk": bool(found_cjk),
        "font_family": ", ".join(_q(x) for x in stack_parts),
    }


def is_cjk_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x3000 <= cp <= 0x303F
        or 0xFF00 <= cp <= 0xFFEF
        or 0x20000 <= cp <= 0x2A6DF
    )


def has_cjk(text: str) -> bool:
    return any(is_cjk_char(ch) for ch in text)


def estimate_text_width(text: str, font_size: float, bold: bool = False) -> float:
    """Accurate visual width estimate for mixed CJK + Latin strings in SVG px."""
    if not text:
        return 0.0
    factor = 1.06 if bold else 1.0
    total = 0.0
    for ch in text:
        if is_cjk_char(ch):
            total += font_size * 1.02
        elif ch in "WM@#%&":
            total += font_size * 0.78
        elif ch in "ilIj1.,:;!'|()[] ":
            total += font_size * 0.34
        elif ch.isupper():
            total += font_size * 0.67
        else:
            total += font_size * 0.56
    return total * factor


def wrap_text(text: str, max_width: float, font_size: float, bold: bool = False, max_lines: int = 4) -> List[str]:
    """Wrap mixed CJK + English text cleanly to fit inside max_width without clipping."""
    s = (text or "").strip()
    if not s:
        return []
    paragraphs = [p.strip() for p in s.splitlines() if p.strip()]
    lines: List[str] = []

    for para in paragraphs:
        if estimate_text_width(para, font_size, bold) <= max_width:
            lines.append(para)
            continue

        # Tokenize into CJK individual chars or whitespace-separated Latin words
        tokens: List[str] = []
        buf = ""
        for ch in para:
            if is_cjk_char(ch):
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
            elif ch.isspace():
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(" ")
            else:
                buf += ch
        if buf:
            tokens.append(buf)

        cur = ""
        for tok in tokens:
            if tok == " " and not cur:
                continue
            cand = cur + tok
            if estimate_text_width(cand.strip(), font_size, bold) <= max_width or not cur:
                cur = cand
            else:
                lines.append(cur.strip())
                cur = "" if tok == " " else tok
                if len(lines) >= max_lines:
                    break
        if cur.strip() and len(lines) < max_lines:
            lines.append(cur.strip())
        if len(lines) >= max_lines:
            break

    if len(lines) > max_lines:
        lines = lines[:max_lines]
    return lines


# ---------------------------------------------------------------------------
# Color & WCAG Contrast Math
# ---------------------------------------------------------------------------

def hex_to_rgb(color: str) -> Optional[Tuple[int, int, int]]:
    c = (color or "").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        return None
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    def _lin(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast_ratio(hex1: str, hex2: str) -> float:
    rgb1 = hex_to_rgb(hex1)
    rgb2 = hex_to_rgb(hex2)
    if not rgb1 or not rgb2:
        return 7.0
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------------------
# Scientific Parameter & Unit Extraction / Comparison
# ---------------------------------------------------------------------------

UNIT_PATTERN = (
    r"(?:"
    r"nm|μm|um|mm|cm|m|"
    r"mW|μW|uW|kW|W|"
    r"mV|kV|V|mA|μA|uA|A|Ω|ohm|kΩ|MΩ|"
    r"GHz|MHz|kHz|Hz|"
    r"MPa|kPa|Pa|bar|mbar|atm|torr|psi|"
    r"degC|°C|℃|K|"
    r"sccm|SLM|mL/min|ml/min|μL/min|uL/min|ul/min|L/min|mL/h|μL/h|mL|ml|μL|uL|ul|L|"
    r"mg/mL|mg/ml|μg/mL|ug/mL|ug/ml|ng/mL|ng/ml|ng/μL|ng/uL|mol/L|mmol/L|mM|μM|uM|nM|pM|fM|M|"
    r"mg|μg|ug|ng|kg|g|"
    r"kDa|Da|bp|kb|Mb|OD600|"
    r"rpm|×g|xg|"
    r"ms|μs|us|ns|ps|fs|minutes|minute|mins|min|hours|hour|hrs|hr|h|seconds|second|secs|sec|s|days|day|d|weeks|week|wk|"
    r"wt%|vol%|mol%|at%|percent|pct|%|fold|×|x|eV|keV|MeV|dB|pH|molar"
    r")"
)

PARAM_REGEX = re.compile(
    rf"(?<![A-Za-z0-9_])([+-]?\d+(?:\.\d+)?(?:\s*[±~–-]\s*\d+(?:\.\d+)?)?)\s*({UNIT_PATTERN})(?![A-Za-z0-9_])"
)

UNIT_CANONICAL_MAP: Dict[str, str] = {
    "um": "μm",
    "uW": "μW",
    "uA": "μA",
    "uL": "μL",
    "ul": "μL",
    "ml": "mL",
    "ml/min": "mL/min",
    "uL/min": "μL/min",
    "ul/min": "μL/min",
    "uL/h": "μL/h",
    "ug": "μg",
    "ug/mL": "μg/mL",
    "ug/ml": "μg/mL",
    "mg/ml": "mg/mL",
    "ng/ml": "ng/mL",
    "ng/uL": "ng/μL",
    "uM": "μM",
    "molar": "M",
    "us": "μs",
    "℃": "°C",
    "degC": "°C",
    "degc": "°C",
    "ohm": "Ω",
    "hr": "h",
    "hrs": "h",
    "hour": "h",
    "hours": "h",
    "sec": "s",
    "secs": "s",
    "second": "s",
    "seconds": "s",
    "mins": "min",
    "minute": "min",
    "minutes": "min",
    "day": "d",
    "days": "d",
    "week": "wk",
    "weeks": "wk",
    "xg": "×g",
    "percent": "%",
    "pct": "%",
    "fold": "x",
    "×": "x",
}

UNIT_DIMENSION_MAP: Dict[str, str] = {
    "nm": "length", "μm": "length", "mm": "length", "cm": "length", "m": "length",
    "μW": "power", "mW": "power", "W": "power", "kW": "power",
    "mV": "voltage", "V": "voltage", "kV": "voltage",
    "μA": "current", "mA": "current", "A": "current",
    "Hz": "freq", "kHz": "freq", "MHz": "freq", "GHz": "freq",
    "Pa": "pressure", "kPa": "pressure", "MPa": "pressure", "bar": "pressure", "mbar": "pressure", "atm": "pressure", "torr": "pressure", "psi": "pressure",
    "K": "temp", "°C": "temp",
    "sccm": "flow", "SLM": "flow", "μL/min": "flow", "mL/min": "flow", "L/min": "flow", "mL/h": "flow", "μL/h": "flow",
    "μL": "volume", "mL": "volume", "L": "volume",
    "fM": "conc", "pM": "conc", "nM": "conc", "μM": "conc", "mM": "conc", "M": "conc", "mol/L": "conc", "mmol/L": "conc", "mg/mL": "conc", "μg/mL": "conc", "ng/mL": "conc", "ng/μL": "conc",
    "ng": "mass", "μg": "mass", "mg": "mass", "g": "mass", "kg": "mass",
    "fs": "time", "ps": "time", "ns": "time", "μs": "time", "ms": "time", "s": "time", "min": "time", "h": "time", "d": "time", "wk": "time",
    "rpm": "speed", "×g": "rcf",
    "%": "percent", "wt%": "percent", "vol%": "percent", "mol%": "percent", "at%": "percent",
    "x": "ratio",
}


def canonical_unit(unit: str) -> str:
    u = (unit or "").strip()
    if u in UNIT_CANONICAL_MAP:
        return UNIT_CANONICAL_MAP[u]
    ul = u.lower()
    for k, v in UNIT_CANONICAL_MAP.items():
        if k.lower() == ul:
            return v
    return u


def is_derived_from_source_numbers(val_num: float, source_nums: List[float], rel_tol: float = 0.015) -> bool:
    """Return True if val_num matches or is an exact derived delta/ratio/sum/percent of source numbers."""
    if not source_nums:
        return False
    for a in source_nums:
        if math.isclose(val_num, a, rel_tol=rel_tol, abs_tol=1e-6):
            return True
    for i, a in enumerate(source_nums):
        for j, b in enumerate(source_nums):
            if i == j:
                continue
            if math.isclose(val_num, abs(a - b), rel_tol=rel_tol, abs_tol=1e-6):
                return True
            if math.isclose(val_num, a + b, rel_tol=rel_tol, abs_tol=1e-6):
                return True
            if abs(b) > 1e-9:
                if math.isclose(val_num, a / b, rel_tol=rel_tol, abs_tol=1e-6):
                    return True
                if math.isclose(val_num, abs((a - b) / b) * 100.0, rel_tol=rel_tol, abs_tol=1e-3):
                    return True
    return False


def load_tabular_source(path: str | Path) -> List[Dict[str, Any]]:
    """Read real CSV, TSV, or JSON array source data using Python stdlib only."""
    import csv as _csv

    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Data source file not found: {p}")
    ext = p.suffix.lower()
    if ext == ".json":
        obj = read_json(p)
        if isinstance(obj, list):
            return [r for r in obj if isinstance(r, dict)]
        if isinstance(obj, dict):
            for k in ("data", "rows", "records", "series", "items"):
                if isinstance(obj.get(k), list):
                    return [r for r in obj[k] if isinstance(r, dict)]
        return []
    delim = "\t" if ext == ".tsv" else ","
    with open(p, "r", encoding="utf-8-sig", newline="") as fh:
        reader = _csv.DictReader(fh, delimiter=delim)
        return [dict(row) for row in reader]


def extract_parameters_from_text(text: str, source_file: str = "", location: str = "") -> List[Dict[str, Any]]:
    """Extract numeric physical parameters with units and surrounding context."""
    found: List[Dict[str, Any]] = []
    seen = set()
    for match in PARAM_REGEX.finditer(text or ""):
        val = match.group(1).strip()
        unit = canonical_unit(match.group(2).strip())
        raw = f"{val} {unit}"
        start = max(0, match.start() - 36)
        end = min(len(text), match.end() + 36)
        ctx = " ".join(text[start:end].split())
        key = (val, unit, location)
        if key in seen:
            continue
        seen.add(key)
        found.append(
            {
                "value": val,
                "unit": unit,
                "dimension": UNIT_DIMENSION_MAP.get(unit, "other"),
                "raw": raw,
                "context": ctx,
                "source_ref": {"file": source_file, "location": location},
            }
        )
    return found


def normalize_modality(raw: Optional[str]) -> str:
    if not raw:
        return "workflow_sequence"
    key = re.sub(r"[\s\-/]+", "_", str(raw).strip().lower())
    if key in FLOW_MODALITIES:
        return key
    if key in MODALITY_ALIASES:
        return MODALITY_ALIASES[key]
    for alias, target in MODALITY_ALIASES.items():
        if alias in key:
            return target
    return "workflow_sequence"


def normalize_diagram_type(raw: Optional[str]) -> str:
    if not raw:
        return "apparatus"
    key = re.sub(r"[\s\-/]+", "_", str(raw).strip().lower())
    return DIAGRAM_TYPE_ALIASES.get(key, "apparatus")


# ---------------------------------------------------------------------------
# Forgiving IR Normalization (LLM-Friendly Shorthand Support)
# ---------------------------------------------------------------------------

def _as_list(val: Any) -> List[Any]:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    return [val]


def _normalize_source_ref(raw: Any) -> Dict[str, str]:
    if not raw:
        return {"file": "", "location": "", "quote": ""}
    if isinstance(raw, str):
        return {"file": raw, "location": "", "quote": ""}
    if isinstance(raw, dict):
        return {
            "file": str(raw.get("file") or raw.get("source") or raw.get("path") or ""),
            "location": str(raw.get("location") or raw.get("page") or raw.get("section") or raw.get("line") or ""),
            "quote": str(raw.get("quote") or raw.get("excerpt") or raw.get("evidence") or ""),
        }
    return {"file": str(raw), "location": "", "quote": ""}


def _normalize_param_list(raw: Any) -> List[Dict[str, str]]:
    out: List[Dict[str, str]] = []
    if raw is None:
        return out
    if isinstance(raw, dict):
        for k, v in raw.items():
            out.append({"name": str(k), "value": str(v), "unit": "", "raw": f"{k}: {v}"})
        return out
    for item in _as_list(raw):
        if isinstance(item, str):
            s = item.strip()
            if s:
                m = PARAM_REGEX.search(s)
                if m:
                    out.append({
                        "name": "",
                        "value": m.group(1).strip(),
                        "unit": canonical_unit(m.group(2).strip()),
                        "raw": s,
                    })
                else:
                    out.append({"name": "", "value": s, "unit": "", "raw": s})
        elif isinstance(item, dict):
            name = str(item.get("name") or item.get("key") or item.get("param") or "").strip()
            val = str(item.get("value") or item.get("val") or "").strip()
            unit = canonical_unit(str(item.get("unit") or "").strip())
            raw_s = str(item.get("raw") or item.get("label") or "").strip()
            if not raw_s:
                core = f"{val} {unit}".strip() if unit else val
                raw_s = f"{name}: {core}" if (name and core) else (core or name)
            if raw_s:
                out.append({"name": name, "value": val, "unit": unit, "raw": raw_s})
    return out


def normalize_diagram_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize flexible/shorthand LLM diagram specs into canonical Entity-Connection-Step-Flow IR."""
    if not isinstance(raw, dict):
        raise ValueError("Diagram specification root must be a JSON object.")

    diagram_type = normalize_diagram_type(
        raw.get("diagram_type") or raw.get("type") or raw.get("mode") or raw.get("kind")
    )
    palette_key = str(raw.get("palette") or raw.get("theme") or "okabe_ito").strip().lower()
    if palette_key not in PALETTES:
        palette_key = "okabe_ito"

    language = str(raw.get("language") or raw.get("lang") or "bilingual").strip()
    title = str(raw.get("title") or raw.get("name") or "Experimental Setup / Technical Route").strip()
    subtitle = str(raw.get("subtitle") or raw.get("description") or "").strip()
    direction = str(raw.get("direction") or raw.get("orientation") or "horizontal").strip().lower()
    if direction not in ("horizontal", "vertical", "lr", "tb"):
        direction = "horizontal"
    if direction == "lr":
        direction = "horizontal"
    elif direction == "tb":
        direction = "vertical"

    canvas_raw = raw.get("canvas") if isinstance(raw.get("canvas"), dict) else {}
    canvas = {
        "width": int(canvas_raw.get("width") or raw.get("width") or 0),
        "height": int(canvas_raw.get("height") or raw.get("height") or 0),
        "dpi": int(canvas_raw.get("dpi") or raw.get("dpi") or 300),
        "margin": int(canvas_raw.get("margin") or 36),
    }

    # Normalize zones / phases / swimlanes
    raw_zones = raw.get("zones") or raw.get("phases") or raw.get("stages") or raw.get("swimlanes") or []
    zones: List[Dict[str, Any]] = []
    for idx, z in enumerate(_as_list(raw_zones)):
        if isinstance(z, str):
            zones.append({
                "id": f"zone_{idx + 1}",
                "label": z,
                "phase_number": str(idx + 1),
                "objective": "",
                "deliverables": [],
                "order": idx,
                "color": "",
                "source_ref": _normalize_source_ref(None),
            })
        elif isinstance(z, dict):
            zid = str(z.get("id") or z.get("zone_id") or z.get("phase_id") or f"zone_{idx + 1}").strip()
            zones.append({
                "id": zid,
                "label": str(z.get("label") or z.get("title") or z.get("name") or zid).strip(),
                "phase_number": str(z.get("phase_number") or z.get("stage_number") or z.get("number") or (idx + 1)).strip(),
                "objective": str(z.get("objective") or z.get("goal") or z.get("subtitle") or "").strip(),
                "deliverables": [str(d).strip() for d in _as_list(z.get("deliverables") or z.get("milestones") or z.get("outputs")) if str(d).strip()],
                "order": int(z.get("order") if z.get("order") is not None else idx),
                "color": str(z.get("color") or "").strip(),
                "source_ref": _normalize_source_ref(z.get("source_ref") or z.get("source")),
            })

    # Normalize entities / components / nodes / steps
    raw_entities = (
        raw.get("entities")
        or raw.get("components")
        or raw.get("nodes")
        or raw.get("steps")
        or raw.get("modules")
        or []
    )
    entities: List[Dict[str, Any]] = []
    seen_ids = set()
    for idx, e in enumerate(_as_list(raw_entities)):
        if isinstance(e, str):
            eid = f"ent_{idx + 1}"
            entities.append({
                "id": eid,
                "label": e.strip(),
                "sublabel": "",
                "symbol": "process_step" if diagram_type in ("technical_roadmap", "process_flow") else "generic_box",
                "zone_id": zones[0]["id"] if zones else "",
                "step_number": "",
                "count": 1,
                "parameters": [],
                "badges": [],
                "row": None,
                "col": None,
                "x": None,
                "y": None,
                "width": None,
                "height": None,
                "color": "",
                "source_ref": _normalize_source_ref(None),
            })
            seen_ids.add(eid)
            continue
        if not isinstance(e, dict):
            continue
        eid = str(e.get("id") or e.get("entity_id") or e.get("node_id") or f"ent_{idx + 1}").strip()
        if eid in seen_ids:
            eid = f"{eid}_{idx + 1}"
        seen_ids.add(eid)

        pos = e.get("position") if isinstance(e.get("position"), dict) else {}
        row = e.get("row") if e.get("row") is not None else pos.get("row")
        col = e.get("col") if e.get("col") is not None else (e.get("column") if e.get("column") is not None else pos.get("col"))
        x_val = e.get("x") if e.get("x") is not None else pos.get("x")
        y_val = e.get("y") if e.get("y") is not None else pos.get("y")

        default_sym = "milestone_card" if diagram_type == "technical_roadmap" else (
            "process_step" if diagram_type == "process_flow" else "generic_box"
        )
        sym = str(e.get("symbol") or e.get("kind") or e.get("category") or e.get("type") or default_sym).strip().lower()
        sym = re.sub(r"[\s\-/]+", "_", sym)

        sublabel = e.get("sublabel") or e.get("subtitle") or e.get("details") or e.get("method") or ""
        if isinstance(sublabel, list):
            sublabel = "\n".join(str(x).strip() for x in sublabel if str(x).strip())
        else:
            sublabel = str(sublabel).strip()

        badges_raw = e.get("badges") or e.get("outputs") or e.get("deliverables") or e.get("tags") or []
        badges = [str(b).strip() for b in _as_list(badges_raw) if str(b).strip()]

        count_raw = e.get("count") or e.get("quantity") or 1
        try:
            count_int = max(1, int(count_raw))
        except Exception:
            count_int = 1

        entities.append({
            "id": eid,
            "label": str(e.get("label") or e.get("name") or e.get("title") or eid).strip(),
            "sublabel": sublabel,
            "symbol": sym,
            "zone_id": str(e.get("zone_id") or e.get("phase_id") or e.get("zone") or e.get("phase") or "").strip(),
            "step_number": str(e.get("step_number") or e.get("step") or e.get("order_label") or "").strip(),
            "count": count_int,
            "parameters": _normalize_param_list(e.get("parameters") or e.get("params") or e.get("specs") or e.get("conditions")),
            "badges": badges,
            "row": int(row) if row is not None and str(row).strip() != "" else None,
            "col": int(col) if col is not None and str(col).strip() != "" else None,
            "x": float(x_val) if x_val is not None and str(x_val).strip() != "" else None,
            "y": float(y_val) if y_val is not None and str(y_val).strip() != "" else None,
            "width": float(e["width"]) if e.get("width") is not None else None,
            "height": float(e["height"]) if e.get("height") is not None else None,
            "color": str(e.get("color") or "").strip(),
            "source_ref": _normalize_source_ref(e.get("source_ref") or e.get("source")),
        })

    # Normalize flows / connections / edges / links
    raw_flows = raw.get("flows") or raw.get("connections") or raw.get("edges") or raw.get("links") or raw.get("arrows") or []
    flows: List[Dict[str, Any]] = []
    for idx, fl in enumerate(_as_list(raw_flows)):
        if isinstance(fl, (list, tuple)) and len(fl) >= 2:
            flows.append({
                "id": f"flow_{idx + 1}",
                "source": str(fl[0]).strip(),
                "target": str(fl[1]).strip(),
                "source_port": "",
                "target_port": "",
                "modality": normalize_modality(fl[2] if len(fl) > 2 else None),
                "label": str(fl[3]).strip() if len(fl) > 3 else "",
                "bidirectional": False,
                "step_order": None,
                "waypoints": [],
                "source_ref": _normalize_source_ref(None),
            })
            continue
        if not isinstance(fl, dict):
            continue
        fid = str(fl.get("id") or fl.get("flow_id") or fl.get("edge_id") or f"flow_{idx + 1}").strip()
        src = str(fl.get("source") or fl.get("from") or fl.get("src") or "").strip()
        tgt = str(fl.get("target") or fl.get("to") or fl.get("dst") or "").strip()
        mod_raw = fl.get("modality") or fl.get("channel") or fl.get("type") or fl.get("kind")
        if not mod_raw and diagram_type in ("technical_roadmap", "process_flow"):
            mod_raw = "workflow_sequence"
        mod = normalize_modality(mod_raw)
        step_ord = fl.get("step_order") or fl.get("order")
        flows.append({
            "id": fid,
            "source": src,
            "target": tgt,
            "source_port": str(fl.get("source_port") or fl.get("from_port") or "").strip().lower(),
            "target_port": str(fl.get("target_port") or fl.get("to_port") or "").strip().lower(),
            "modality": mod,
            "label": str(fl.get("label") or fl.get("annotation") or fl.get("condition") or "").strip(),
            "branch": str(fl.get("branch") or fl.get("branch_label") or fl.get("outcome") or "").strip(),
            "bidirectional": bool(fl.get("bidirectional") or fl.get("two_way") or False),
            "step_order": int(step_ord) if step_ord is not None and str(step_ord).strip() != "" else None,
            "waypoints": fl.get("waypoints") if isinstance(fl.get("waypoints"), list) else [],
            "source_ref": _normalize_source_ref(fl.get("source_ref") or fl.get("evidence") or fl.get("citation")),
        })

    # Normalize optional zoomed insets
    raw_insets = raw.get("insets") or raw.get("zoom_insets") or []
    insets: List[Dict[str, Any]] = []
    for idx, ins in enumerate(_as_list(raw_insets)):
        if not isinstance(ins, dict):
            continue
        insets.append({
            "id": str(ins.get("id") or f"inset_{idx + 1}").strip(),
            "target_entity": str(ins.get("target_entity") or ins.get("target") or "").strip(),
            "title": str(ins.get("title") or ins.get("label") or "Detail Inset").strip(),
            "items": [str(x).strip() for x in _as_list(ins.get("items") or ins.get("details") or ins.get("notes")) if str(x).strip()],
            "source_ref": _normalize_source_ref(ins.get("source_ref") or ins.get("source")),
        })

    # Normalize uncertainties / missing information disclosures
    raw_unc = raw.get("uncertainties") or raw.get("uncertainty") or raw.get("unknowns") or raw.get("gaps") or []
    uncertainties: List[Dict[str, str]] = []
    for u in _as_list(raw_unc):
        if isinstance(u, str) and u.strip():
            uncertainties.append({"item": u.strip(), "reason": "Unspecified in source material", "impact": "Marked explicitly without fabrication"})
        elif isinstance(u, dict):
            item_s = str(u.get("item") or u.get("field") or u.get("description") or u.get("issue") or "").strip()
            if item_s:
                uncertainties.append({
                    "item": item_s,
                    "reason": str(u.get("reason") or u.get("note") or "Unspecified in source material").strip(),
                    "impact": str(u.get("impact") or u.get("handling") or "Explicitly disclosed").strip(),
                })

    source_materials = [
        x if isinstance(x, dict) else {"file": str(x)}
        for x in _as_list(raw.get("source_materials") or raw.get("sources"))
        if x
    ]

    # Normalize optional source-data-bound chart panel (CSV/TSV/JSON paired subpanel)
    raw_dp = raw.get("data_panel") or raw.get("chart_panel")
    data_panel: Optional[Dict[str, Any]] = None
    if isinstance(raw_dp, dict):
        y_cols_raw = raw_dp.get("y_cols") or raw_dp.get("y_col") or raw_dp.get("series_cols") or []
        err_cols_raw = raw_dp.get("err_cols") or raw_dp.get("err_col") or raw_dp.get("error_cols") or []
        data_panel = {
            "id": str(raw_dp.get("id") or "panel_b").strip(),
            "panel_label": str(raw_dp.get("panel_label") or "(b)").strip(),
            "main_panel_label": str(raw_dp.get("main_panel_label") or "(a)").strip(),
            "title": str(raw_dp.get("title") or "Measured Source Data").strip(),
            "chart_type": str(raw_dp.get("chart_type") or raw_dp.get("type") or "bar").strip().lower(),
            "source_file": str(raw_dp.get("source_file") or raw_dp.get("csv_path") or raw_dp.get("data_file") or "").strip(),
            "data": raw_dp.get("data") if isinstance(raw_dp.get("data"), list) else [],
            "x_col": str(raw_dp.get("x_col") or raw_dp.get("x") or "").strip(),
            "y_cols": [str(c).strip() for c in _as_list(y_cols_raw) if str(c).strip()],
            "err_cols": [str(c).strip() for c in _as_list(err_cols_raw) if str(c).strip()],
            "series_labels": [str(s).strip() for s in _as_list(raw_dp.get("series_labels")) if str(s).strip()],
            "x_label": str(raw_dp.get("x_label") or "").strip(),
            "y_label": str(raw_dp.get("y_label") or "").strip(),
            "y_unit": str(raw_dp.get("y_unit") or "").strip(),
            "position": str(raw_dp.get("position") or "right").strip().lower(),
            "width": float(raw_dp.get("width") or 430.0),
            "height": float(raw_dp.get("height") or 0.0),
            "show_values": bool(raw_dp.get("show_values", True)),
            "source_ref": _normalize_source_ref(raw_dp.get("source_ref") or raw_dp.get("source_file")),
        }

    # Normalize optional quantitative parameter summary table inset
    raw_pt = raw.get("parameter_table") or raw.get("param_table") or raw.get("operating_conditions") or raw.get("summary_table")
    parameter_table: Optional[Dict[str, Any]] = None
    if isinstance(raw_pt, dict):
        headers = [str(h).strip() for h in _as_list(raw_pt.get("headers") or raw_pt.get("columns")) if str(h).strip()]
        rows_out: List[List[str]] = []
        raw_rows = raw_pt.get("rows") or raw_pt.get("data") or []
        for r in _as_list(raw_rows):
            if isinstance(r, list):
                rows_out.append([str(c).strip() for c in r])
            elif isinstance(r, dict):
                if not headers:
                    headers = [str(k).strip() for k in r.keys()]
                rows_out.append([str(r.get(h, "")).strip() for h in headers])
        if headers and rows_out:
            parameter_table = {
                "title": str(raw_pt.get("title") or ("关键运行参数表 / Key Operating Parameters" if language == "bilingual" else "Key Operating Parameters")).strip(),
                "headers": headers,
                "rows": rows_out,
                "position": str(raw_pt.get("position") or "bottom").strip().lower(),
                "width": float(raw_pt.get("width") or 0.0),
                "source_ref": _normalize_source_ref(raw_pt.get("source_ref") or raw_pt.get("source")),
            }

    return {
        "schema_version": "4.0.0",
        "diagram_type": diagram_type,
        "title": title,
        "subtitle": subtitle,
        "palette": palette_key,
        "language": language,
        "direction": direction,
        "canvas": canvas,
        "zones": zones,
        "entities": entities,
        "flows": flows,
        "insets": insets,
        "data_panel": data_panel,
        "parameter_table": parameter_table,
        "uncertainties": uncertainties,
        "source_materials": source_materials,
        "notes": str(raw.get("notes") or raw.get("caption") or "").strip(),
        "legend_title": str(raw.get("legend_title") or ("图例 / Legend" if language == "bilingual" else ("图例" if language.startswith("zh") else "Legend"))).strip(),
        "show_legend": bool(raw.get("show_legend", True)),
        "source_facts": _as_list(raw.get("source_facts")),
    }


# ---------------------------------------------------------------------------
# Output Contract Semantic Resolver (Zero-Null Guarantee)
# ---------------------------------------------------------------------------

def extract_contract_keys(case_data: Dict[str, Any]) -> List[str]:
    """Extract required top-level output_contract field names from varied case.json formats."""
    keys: List[str] = []
    seen = set()

    def _add(k: str) -> None:
        ks = str(k).strip()
        if ks and ks not in seen:
            seen.add(ks)
            keys.append(ks)

    oc = case_data.get("output_contract")
    if isinstance(oc, list):
        for item in oc:
            if isinstance(item, str):
                _add(item)
            elif isinstance(item, dict) and item.get("name"):
                _add(item["name"])
    elif isinstance(oc, dict):
        if isinstance(oc.get("required"), list):
            for k in oc["required"]:
                _add(k)
        if isinstance(oc.get("required_fields"), list):
            for k in oc["required_fields"]:
                _add(k)
        if isinstance(oc.get("fields"), list):
            for f in oc["fields"]:
                if isinstance(f, str):
                    _add(f)
                elif isinstance(f, dict) and f.get("name"):
                    _add(f["name"])
        elif isinstance(oc.get("fields"), dict):
            for k in oc["fields"].keys():
                _add(k)
        if isinstance(oc.get("properties"), dict):
            for k in oc["properties"].keys():
                _add(k)
        meta_keys = {"required", "required_fields", "fields", "properties", "type", "description", "title", "$schema", "additionalProperties"}
        for k in oc.keys():
            if k not in meta_keys:
                _add(k)

    for alt in ("required_fields", "expected_fields", "result_fields"):
        val = case_data.get(alt)
        if isinstance(val, list):
            for k in val:
                _add(str(k))
    return keys


def build_semantic_result_pool(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Build an exhaustive alias pool for mapping output_contract keys without null gaps."""
    pool: Dict[str, Any] = {}
    aliases: List[Tuple[List[str], Any]] = [
        (["case_id", "id", "task_id", "case"], payload.get("case_id", "unknown_case")),
        (["status", "run_status", "execution_status", "state"], payload.get("status", "completed")),
        (["diagram_type", "figure_type", "chart_type", "mode", "task_mode"], payload.get("diagram_type", "apparatus")),
        (["title", "figure_title", "diagram_title"], payload.get("title", "")),
        (["summary", "result_summary", "executive_summary", "overview", "answer", "main_result"], payload.get("summary", "")),
        (["editable_source", "editable_file", "source_svg", "svg_path", "svg_file", "source_file", "diagram_svg"], payload.get("svg_path", "")),
        (["editable_sources", "source_files"], payload.get("editable_sources", [])),
        (["pdf_path", "pdf_file", "vector_pdf", "exported_pdf"], payload.get("pdf_path", "")),
        (["png_path", "png_file", "preview_png", "preview_image", "raster_png", "rendered_preview"], payload.get("png_path", "")),
        (["exports", "export_files", "exported_files", "deliverables", "artifacts", "output_files", "files"], payload.get("exports", {})),
        (["ir_path", "spec_path", "diagram_ir", "structured_ir"], payload.get("ir_path", "")),
        (["entities", "components", "scientific_entities", "nodes", "apparatus_components"], payload.get("entities", [])),
        (["flows", "connections", "relations", "spatial_relations", "edges", "material_flows"], payload.get("flows", [])),
        (["steps", "process_steps", "sequence", "phases", "roadmap_phases", "milestones"], payload.get("phases_or_steps", [])),
        (["legend", "legend_entries", "data_encoding", "modality_legend"], payload.get("legend", [])),
        (["sources", "source_materials", "evidence", "source_traceability", "traceability", "provenance", "citations"], payload.get("sources", [])),
        (["traceability_path", "traceability_map"], payload.get("traceability_path", "")),
        (["uncertainty", "uncertainties", "limits", "limitations", "gaps", "caveats", "ambiguities"], payload.get("uncertainty", [])),
        (["change_records", "changes", "edit_log", "modifications", "revision_log", "change_log"], payload.get("change_records", [])),
        (["svg_diff", "diff_report", "edit_diff"], payload.get("svg_diff", {})),
        (["gold_standard", "figure_gold_standard", "gold_standard_path", "verification_spec"], payload.get("gold_standard", {})),
        (["export_checks", "render_checks", "qa_report", "audit_report", "validation", "quality_checks", "checks"], payload.get("export_checks", {})),
        (["font_check", "fonts", "font_report"], payload.get("font_check", {})),
        (["version", "skill_version", "schema_version"], payload.get("version", "1.0.0")),
        (["methodology", "method", "workflow_notes"], payload.get("methodology", "")),
        (["insets", "annotations", "notes"], payload.get("notes", "")),
    ]
    for keys, val in aliases:
        for k in keys:
            pool[k] = val
            pool[k.lower()] = val
    return pool


def assemble_result_json(
    case_data: Dict[str, Any],
    payload: Dict[str, Any],
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Assemble /app/output/result.json fulfilling all output_contract keys with zero silent nulls."""
    result: Dict[str, Any] = {
        "case_id": payload.get("case_id") or case_data.get("case_id") or case_data.get("id") or "unknown_case",
        "status": payload.get("status", "completed"),
        "mode": payload.get("mode", "build"),
        "diagram_type": payload.get("diagram_type", "apparatus"),
        "title": payload.get("title", ""),
        "summary": payload.get("summary", ""),
        "editable_source": payload.get("svg_path", ""),
        "editable_sources": payload.get("editable_sources", []),
        "exports": payload.get("exports", {}),
        "export_checks": payload.get("export_checks", {}),
        "figure_gold_standard": payload.get("gold_standard", {}),
        "sources": payload.get("sources", []),
        "uncertainty": payload.get("uncertainty", []),
        "limits": payload.get("limits", []),
        "change_records": payload.get("change_records", []),
        "version": payload.get("version", "1.0.0"),
    }

    pool = build_semantic_result_pool(payload)
    extra = extra_fields or {}
    for k, v in extra.items():
        if v is not None:
            result[k] = v
            pool[k] = v
            pool[k.lower()] = v

    contract_keys = extract_contract_keys(case_data)
    unresolved: List[str] = []
    for key in contract_keys:
        if key in result and result[key] is not None:
            continue
        if key in extra and extra[key] is not None:
            result[key] = extra[key]
            continue
        lk = key.lower()
        if lk in pool and pool[lk] is not None:
            result[key] = pool[lk]
            continue
        # Substring heuristic fallback across semantic pool
        matched = False
        for pk, pv in pool.items():
            if pv is None:
                continue
            if len(pk) >= 4 and (pk in lk or lk in pk):
                result[key] = pv
                matched = True
                break
        if not matched:
            unresolved.append(key)
            # Never emit bare null; provide explicit diagnostic string so caller fixes via --extra-result-fields
            result[key] = f"UNSPECIFIED_CONTRACT_FIELD:{key} (supply via --extra-result-fields)"

    return result, unresolved
