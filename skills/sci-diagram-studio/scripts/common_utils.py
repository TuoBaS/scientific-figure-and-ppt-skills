#!/usr/bin/env python3
"""Shared pure-Python utilities for sci-diagram-studio (challenge-98e5a474).

Zero NumPy / matplotlib dependencies. Provides:
- Atomic file I/O, SHA-256 & canonical XML hashing
- CJK + Latin text width estimation and smart multiline wrapping
- WCAG 2.1 contrast calculation & curated colorblind-safe scientific palettes
- System font discovery (fc-list / cross-platform fallback)
- Scientific number, unit, citation, and biological polarity extraction
- Forgiving diagram spec normalization (create & edit shorthands)
- Multi-tier PDF text extraction and CSV/TSV/JSON/XLSX table loading
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

# ---------------------------------------------------------------------------
# Atomic File I/O & Hashing
# ---------------------------------------------------------------------------

def ensure_dir(path: Path | str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def atomic_write_text(path: Path | str, content: str, encoding: str = "utf-8") -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=p.suffix or ".txt", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_name, p)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return p


def atomic_write_json(path: Path | str, data: Any, indent: int = 2) -> Path:
    text = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"
    return atomic_write_text(path, text)


def read_json(path: Path | str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def strip_ns(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1]
    return tag


def _canonicalize_elem(elem: ET.Element) -> str:
    tag = strip_ns(elem.tag)
    attrs = sorted((strip_ns(k), v.strip()) for k, v in elem.attrib.items())
    attr_str = " ".join(f'{k}="{v}"' for k, v in attrs)
    text = (elem.text or "").strip()
    children = "".join(_canonicalize_elem(ch) for ch in list(elem))
    tail_parts = []
    for ch in list(elem):
        t = (ch.tail or "").strip()
        if t:
            tail_parts.append(t)
    tail = "|".join(tail_parts)
    return f"<{tag} {attr_str}>{text}{children}{tail}</{tag}>"


def canonical_xml_hash(elem: ET.Element) -> str:
    """Compute whitespace- and attribute-order-invariant canonical XML SHA-256 hash."""
    try:
        raw_xml = ET.tostring(elem, encoding="unicode")
        canon = ET.canonicalize(raw_xml, strip_text=True)
        # Collapse any internal formatting whitespace between tags for full indentation invariance
        canon = re.sub(r">\s+<", "><", canon).strip()
        return sha256_bytes(canon.encode("utf-8"))
    except Exception:
        return sha256_bytes(_canonicalize_elem(elem).encode("utf-8"))


# ---------------------------------------------------------------------------
# Color & WCAG Contrast Utilities + Scientific Palettes
# ---------------------------------------------------------------------------

def parse_hex_color(color: str, default: str = "#1B2631") -> Tuple[int, int, int]:
    c = (color or "").strip()
    if not c or c.lower() in ("none", "transparent"):
        c = default
    if c.startswith("rgb(") and c.endswith(")"):
        parts = [p.strip() for p in c[4:-1].split(",")]
        if len(parts) >= 3:
            try:
                return (
                    max(0, min(255, int(float(parts[0])))),
                    max(0, min(255, int(float(parts[1])))),
                    max(0, min(255, int(float(parts[2])))),
                )
            except ValueError:
                pass
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if len(c) != 6 or not all(ch in "0123456789abcdefABCDEF" for ch in c):
        c = default.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def mix_hex(hex1: str, hex2: str, ratio: float = 0.5) -> str:
    r1, g1, b1 = parse_hex_color(hex1)
    r2, g2, b2 = parse_hex_color(hex2)
    t = max(0.0, min(1.0, ratio))
    return rgb_to_hex(
        int(round(r1 * (1.0 - t) + r2 * t)),
        int(round(g1 * (1.0 - t) + g2 * t)),
        int(round(b1 * (1.0 - t) + b2 * t)),
    )


def relative_luminance(hex_color: str) -> float:
    r, g, b = parse_hex_color(hex_color)
    def _lin(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def pick_legible_text_color(bg_hex: str, dark: str = "#16212B", light: str = "#FFFFFF") -> str:
    c_dark = wcag_contrast_ratio(dark, bg_hex)
    c_light = wcag_contrast_ratio(light, bg_hex)
    return dark if c_dark >= c_light else light


PALETTES: Dict[str, Dict[str, Any]] = {
    "nature_clean": {
        "name": "nature_clean",
        "colorblind_safe": True,
        "canvas": "#FFFFFF",
        "ink": "#16212B",
        "muted_ink": "#4A5568",
        "border_subtle": "#CBD5E1",
        "grid_line": "#E2E8F0",
        "zones": [
            {"fill": "#F3F7FB", "stroke": "#7BA3C9", "title_bg": "#DCEAF7", "title_ink": "#1B436B"},
            {"fill": "#F2F9F6", "stroke": "#6CB29F", "title_bg": "#D9F0E8", "title_ink": "#15574B"},
            {"fill": "#FDF6F2", "stroke": "#D88B72", "title_bg": "#FBE3D8", "title_ink": "#8E311B"},
            {"fill": "#F6F4FB", "stroke": "#988AC8", "title_bg": "#E7E2F6", "title_ink": "#3B3175"},
            {"fill": "#FCF9EE", "stroke": "#C9A959", "title_bg": "#F7ECCA", "title_ink": "#73510A"},
        ],
        "roles": {
            "input": {"fill": "#E2EFFA", "stroke": "#21618C", "ink": "#10324A"},
            "stimulus": {"fill": "#E2EFFA", "stroke": "#21618C", "ink": "#10324A"},
            "process": {"fill": "#E0F3EE", "stroke": "#147A68", "ink": "#0D473D"},
            "module": {"fill": "#E0F3EE", "stroke": "#147A68", "ink": "#0D473D"},
            "enzyme": {"fill": "#E0F3EE", "stroke": "#147A68", "ink": "#0D473D"},
            "protein": {"fill": "#E5EEF8", "stroke": "#2B5B84", "ink": "#132E47"},
            "gene": {"fill": "#EDE7F6", "stroke": "#5B4B9A", "ink": "#2C2257"},
            "regulator": {"fill": "#FDECE6", "stroke": "#C0482A", "ink": "#6E220F"},
            "inhibitor": {"fill": "#FCE4E1", "stroke": "#B83227", "ink": "#6B1811"},
            "output": {"fill": "#FDF2D5", "stroke": "#A66F00", "ink": "#593A00"},
            "phenotype": {"fill": "#FDF2D5", "stroke": "#A66F00", "ink": "#593A00"},
            "metabolite": {"fill": "#FEF5E0", "stroke": "#B7791F", "ink": "#5F3D0B"},
            "highlight": {"fill": "#E5E9FA", "stroke": "#3949AB", "ink": "#1A237E"},
            "data": {"fill": "#EDF2F7", "stroke": "#4A5568", "ink": "#1A202C"},
            "neutral": {"fill": "#F4F6F8", "stroke": "#52606D", "ink": "#1F2933"},
            "callout": {"fill": "#FFFBEB", "stroke": "#B7791F", "ink": "#4A3208"},
        },
        "relations": {
            "activation": "#1565C0",
            "inhibition": "#C62828",
            "indirect_activation": "#2E7D9B",
            "indirect_inhibition": "#C62828",
            "bidirectional": "#5B4B9A",
            "binding": "#5B4B9A",
            "catalysis": "#0F766E",
            "transport": "#2B6CB0",
            "flow": "#334E68",
            "feedback": "#B45309",
            "association": "#64748B",
        },
        "chart_series": [
            "#0072B2", "#D55E00", "#009E73", "#CC79A7",
            "#E69F00", "#56B4E9", "#6A51A3", "#4D4D4D",
        ],
    },
    "okabe_ito_colorblind": {
        "name": "okabe_ito_colorblind",
        "colorblind_safe": True,
        "canvas": "#FFFFFF",
        "ink": "#111827",
        "muted_ink": "#4B5563",
        "border_subtle": "#CBD5E1",
        "grid_line": "#E5E7EB",
        "zones": [
            {"fill": "#F0F7FC", "stroke": "#0072B2", "title_bg": "#D6ECF9", "title_ink": "#004670"},
            {"fill": "#EFFAF6", "stroke": "#009E73", "title_bg": "#D1F2E8", "title_ink": "#005E44"},
            {"fill": "#FFF5EE", "stroke": "#D55E00", "title_bg": "#FDE2CF", "title_ink": "#803800"},
            {"fill": "#FBF2F7", "stroke": "#CC79A7", "title_bg": "#F4DCE9", "title_ink": "#7A3D5F"},
            {"fill": "#FFFBEB", "stroke": "#E69F00", "title_bg": "#FDECC2", "title_ink": "#7D5500"},
        ],
        "roles": {
            "input": {"fill": "#DCEFFB", "stroke": "#0072B2", "ink": "#003B5C"},
            "stimulus": {"fill": "#DCEFFB", "stroke": "#0072B2", "ink": "#003B5C"},
            "process": {"fill": "#D8F4EC", "stroke": "#009E73", "ink": "#004F39"},
            "module": {"fill": "#D8F4EC", "stroke": "#009E73", "ink": "#004F39"},
            "enzyme": {"fill": "#D8F4EC", "stroke": "#009E73", "ink": "#004F39"},
            "protein": {"fill": "#E1F2FC", "stroke": "#0072B2", "ink": "#003B5C"},
            "gene": {"fill": "#F6E4EE", "stroke": "#CC79A7", "ink": "#662C4D"},
            "regulator": {"fill": "#FDE6D6", "stroke": "#D55E00", "ink": "#6E3000"},
            "inhibitor": {"fill": "#FDE6D6", "stroke": "#D55E00", "ink": "#6E3000"},
            "output": {"fill": "#FEF2CE", "stroke": "#B87D00", "ink": "#5C3E00"},
            "phenotype": {"fill": "#FEF2CE", "stroke": "#B87D00", "ink": "#5C3E00"},
            "metabolite": {"fill": "#FEF2CE", "stroke": "#B87D00", "ink": "#5C3E00"},
            "highlight": {"fill": "#DDF1FA", "stroke": "#0072B2", "ink": "#003B5C"},
            "data": {"fill": "#F3F4F6", "stroke": "#374151", "ink": "#111827"},
            "neutral": {"fill": "#F3F4F6", "stroke": "#4B5563", "ink": "#111827"},
            "callout": {"fill": "#FFFBEB", "stroke": "#B87D00", "ink": "#5C3E00"},
        },
        "relations": {
            "activation": "#0072B2",
            "inhibition": "#D55E00",
            "indirect_activation": "#009E73",
            "indirect_inhibition": "#D55E00",
            "bidirectional": "#CC79A7",
            "binding": "#CC79A7",
            "catalysis": "#009E73",
            "transport": "#0072B2",
            "flow": "#333333",
            "feedback": "#B87D00",
            "association": "#555555",
        },
        "chart_series": [
            "#0072B2", "#E69F00", "#009E73", "#D55E00",
            "#CC79A7", "#56B4E9", "#333333", "#8C564B",
        ],
    },
    "bio_pathway": {
        "name": "bio_pathway",
        "colorblind_safe": True,
        "canvas": "#FFFFFF",
        "ink": "#1A2530",
        "muted_ink": "#4E5D6C",
        "border_subtle": "#CBD5E0",
        "grid_line": "#E2E8F0",
        "zones": [
            {"fill": "#F2F8FC", "stroke": "#5B9BD5", "title_bg": "#D9ECF9", "title_ink": "#1A4D7C"},
            {"fill": "#FFF9EC", "stroke": "#D69E2E", "title_bg": "#FBECC5", "title_ink": "#744210"},
            {"fill": "#F3F0FA", "stroke": "#805AD5", "title_bg": "#E4DAF7", "title_ink": "#44337A"},
            {"fill": "#FDF2F4", "stroke": "#C53030", "title_bg": "#FADDE2", "title_ink": "#742A2A"},
            {"fill": "#F0FBF6", "stroke": "#2F855A", "title_bg": "#D4F2E3", "title_ink": "#22543D"},
        ],
        "roles": {
            "input": {"fill": "#E0F2FE", "stroke": "#0369A1", "ink": "#0C4A6E"},
            "stimulus": {"fill": "#E0F2FE", "stroke": "#0369A1", "ink": "#0C4A6E"},
            "ligand": {"fill": "#E0F2FE", "stroke": "#0369A1", "ink": "#0C4A6E"},
            "receptor": {"fill": "#CCFBF1", "stroke": "#0F766E", "ink": "#134E4A"},
            "protein": {"fill": "#E6F0FA", "stroke": "#2B5B84", "ink": "#14304A"},
            "enzyme": {"fill": "#DCFCE7", "stroke": "#15803D", "ink": "#14532D"},
            "process": {"fill": "#DCFCE7", "stroke": "#15803D", "ink": "#14532D"},
            "module": {"fill": "#E6F0FA", "stroke": "#2B5B84", "ink": "#14304A"},
            "gene": {"fill": "#EDE9FE", "stroke": "#6D28D9", "ink": "#3B0764"},
            "regulator": {"fill": "#FEE2E2", "stroke": "#B91C1C", "ink": "#7F1D1D"},
            "inhibitor": {"fill": "#FEE2E2", "stroke": "#B91C1C", "ink": "#7F1D1D"},
            "output": {"fill": "#FEF3C7", "stroke": "#B45309", "ink": "#78350F"},
            "phenotype": {"fill": "#FEF3C7", "stroke": "#B45309", "ink": "#78350F"},
            "metabolite": {"fill": "#FEF3C7", "stroke": "#B45309", "ink": "#78350F"},
            "highlight": {"fill": "#E0E7FF", "stroke": "#4338CA", "ink": "#1E1B4B"},
            "data": {"fill": "#F1F5F9", "stroke": "#475569", "ink": "#0F172A"},
            "neutral": {"fill": "#F8FAFC", "stroke": "#64748B", "ink": "#1E293B"},
            "callout": {"fill": "#FFFBEB", "stroke": "#B45309", "ink": "#78350F"},
        },
        "relations": {
            "activation": "#1565C0",
            "inhibition": "#C62828",
            "indirect_activation": "#0F766E",
            "indirect_inhibition": "#C62828",
            "bidirectional": "#6D28D9",
            "binding": "#6D28D9",
            "catalysis": "#15803D",
            "transport": "#0369A1",
            "flow": "#334155",
            "feedback": "#B45309",
            "association": "#64748B",
        },
        "chart_series": [
            "#0072B2", "#D55E00", "#009E73", "#CC79A7",
            "#E69F00", "#56B4E9", "#6D28D9", "#475569",
        ],
    },
    "science_slate": {
        "name": "science_slate",
        "colorblind_safe": True,
        "canvas": "#FFFFFF",
        "ink": "#17202A",
        "muted_ink": "#4A5568",
        "border_subtle": "#CBD5E1",
        "grid_line": "#E2E8F0",
        "zones": [
            {"fill": "#F4F6F9", "stroke": "#5D6D7E", "title_bg": "#DCE3EC", "title_ink": "#1F2D3D"},
            {"fill": "#F1F8F7", "stroke": "#2E8B8B", "title_bg": "#D5ECEB", "title_ink": "#144C4C"},
            {"fill": "#FAF2F2", "stroke": "#A93226", "title_bg": "#F2D7D5", "title_ink": "#641E16"},
            {"fill": "#F7F5FA", "stroke": "#6C5B7B", "title_bg": "#E6DFEE", "title_ink": "#3B2F4A"},
        ],
        "roles": {
            "input": {"fill": "#E4ECF4", "stroke": "#2C4D75", "ink": "#14263C"},
            "stimulus": {"fill": "#E4ECF4", "stroke": "#2C4D75", "ink": "#14263C"},
            "process": {"fill": "#DEF0EF", "stroke": "#1B6B6B", "ink": "#0C3B3B"},
            "module": {"fill": "#DEF0EF", "stroke": "#1B6B6B", "ink": "#0C3B3B"},
            "enzyme": {"fill": "#DEF0EF", "stroke": "#1B6B6B", "ink": "#0C3B3B"},
            "protein": {"fill": "#E4ECF4", "stroke": "#2C4D75", "ink": "#14263C"},
            "gene": {"fill": "#ECE7F2", "stroke": "#5E4FA2", "ink": "#2D235A"},
            "regulator": {"fill": "#F8E3E1", "stroke": "#9E2A2B", "ink": "#541314"},
            "inhibitor": {"fill": "#F8E3E1", "stroke": "#9E2A2B", "ink": "#541314"},
            "output": {"fill": "#FBF0D9", "stroke": "#9A6700", "ink": "#523500"},
            "phenotype": {"fill": "#FBF0D9", "stroke": "#9A6700", "ink": "#523500"},
            "highlight": {"fill": "#E2E8F8", "stroke": "#334E9B", "ink": "#172554"},
            "data": {"fill": "#EDF0F5", "stroke": "#475569", "ink": "#1E293B"},
            "neutral": {"fill": "#F4F5F7", "stroke": "#5D6D7E", "ink": "#1C2833"},
            "callout": {"fill": "#FFFBEB", "stroke": "#9A6700", "ink": "#523500"},
        },
        "relations": {
            "activation": "#1F4E79",
            "inhibition": "#9E2A2B",
            "indirect_activation": "#1B6B6B",
            "indirect_inhibition": "#9E2A2B",
            "bidirectional": "#5E4FA2",
            "binding": "#5E4FA2",
            "catalysis": "#1B6B6B",
            "transport": "#2C4D75",
            "flow": "#2F3E46",
            "feedback": "#9A6700",
            "association": "#64748B",
        },
        "chart_series": [
            "#1F4E79", "#9E2A2B", "#1B6B6B", "#9A6700",
            "#5E4FA2", "#4A7C9B", "#6C757D", "#C85A32",
        ],
    },
    "monochrome_print": {
        "name": "monochrome_print",
        "colorblind_safe": True,
        "canvas": "#FFFFFF",
        "ink": "#111111",
        "muted_ink": "#444444",
        "border_subtle": "#888888",
        "grid_line": "#D8D8D8",
        "zones": [
            {"fill": "#F8F8F8", "stroke": "#555555", "title_bg": "#E6E6E6", "title_ink": "#111111"},
            {"fill": "#F2F2F2", "stroke": "#444444", "title_bg": "#DCDCDC", "title_ink": "#111111"},
            {"fill": "#FAFAFA", "stroke": "#666666", "title_bg": "#EAEAEA", "title_ink": "#111111"},
        ],
        "roles": {
            "input": {"fill": "#F2F2F2", "stroke": "#222222", "ink": "#111111"},
            "process": {"fill": "#FFFFFF", "stroke": "#222222", "ink": "#111111"},
            "module": {"fill": "#FFFFFF", "stroke": "#222222", "ink": "#111111"},
            "regulator": {"fill": "#E5E5E5", "stroke": "#111111", "ink": "#111111"},
            "inhibitor": {"fill": "#E0E0E0", "stroke": "#111111", "ink": "#111111"},
            "output": {"fill": "#EBEBEB", "stroke": "#111111", "ink": "#111111"},
            "highlight": {"fill": "#DFDFDF", "stroke": "#000000", "ink": "#000000"},
            "neutral": {"fill": "#FAFAFA", "stroke": "#444444", "ink": "#111111"},
            "callout": {"fill": "#F7F7F7", "stroke": "#333333", "ink": "#111111"},
        },
        "relations": {
            "activation": "#111111",
            "inhibition": "#111111",
            "indirect_activation": "#333333",
            "indirect_inhibition": "#333333",
            "bidirectional": "#222222",
            "binding": "#222222",
            "catalysis": "#222222",
            "transport": "#222222",
            "flow": "#222222",
            "feedback": "#444444",
            "association": "#555555",
        },
        "chart_series": [
            "#1A1A1A", "#525252", "#878787", "#BDBDBD",
            "#333333", "#6E6E6E", "#A3A3A3", "#D4D4D4",
        ],
    },
}


def get_palette(name: str | None) -> Dict[str, Any]:
    key = (name or "nature_clean").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "nature": "nature_clean",
        "default": "nature_clean",
        "academic": "nature_clean",
        "colorblind": "okabe_ito_colorblind",
        "okabe_ito": "okabe_ito_colorblind",
        "okabe": "okabe_ito_colorblind",
        "bio": "bio_pathway",
        "biology": "bio_pathway",
        "pathway": "bio_pathway",
        "science": "science_slate",
        "slate": "science_slate",
        "mono": "monochrome_print",
        "monochrome": "monochrome_print",
        "grayscale": "monochrome_print",
        "bw": "monochrome_print",
    }
    return PALETTES.get(aliases.get(key, key), PALETTES["nature_clean"])


# ---------------------------------------------------------------------------
# CJK + Latin Text Width Estimation & Smart Wrapping
# ---------------------------------------------------------------------------

def is_cjk_char(ch: str) -> bool:
    cp = ord(ch)
    return (
        0x4E00 <= cp <= 0x9FFF
        or 0x3400 <= cp <= 0x4DBF
        or 0x3000 <= cp <= 0x303F
        or 0xFF00 <= cp <= 0xFFEF
        or 0x3040 <= cp <= 0x30FF
        or 0xAC00 <= cp <= 0xD7AF
    )


def has_cjk(text: str) -> bool:
    return any(is_cjk_char(ch) for ch in (text or ""))


def char_width_em(ch: str) -> float:
    if is_cjk_char(ch):
        return 1.02
    eaw = unicodedata.east_asian_width(ch)
    if eaw in ("W", "F"):
        return 1.02
    if ch in " \t":
        return 0.28
    if ch in "ilIjtfr1.,:;!'|()[]":
        return 0.32
    if ch in "mwMW@#%&":
        return 0.84
    if ch.isupper():
        return 0.68
    if ch.isdigit():
        return 0.56
    if ch in "+-=<>~±×÷→←↔μµαβγδελσΔ":
        return 0.62
    return 0.54


def estimate_text_width(text: str, font_size: float, bold: bool = False) -> float:
    if not text:
        return 0.0
    factor = 1.06 if bold else 1.0
    return sum(char_width_em(ch) for ch in text) * font_size * factor * 1.04


def wrap_text(
    text: str,
    max_width: float,
    font_size: float,
    bold: bool = False,
    max_lines: int = 8,
) -> List[str]:
    if not text:
        return []
    raw_paragraphs = str(text).replace("\r\n", "\n").split("\n")
    lines: List[str] = []
    safe_w = max(max_width, font_size * 2.5)

    for para in raw_paragraphs:
        para = para.strip()
        if not para:
            continue
        if estimate_text_width(para, font_size, bold) <= safe_w:
            lines.append(para)
            continue

        # Tokenize preserving spaces and splitting CJK chars individually
        tokens: List[str] = []
        buf = ""
        for ch in para:
            if is_cjk_char(ch):
                if buf:
                    tokens.append(buf)
                    buf = ""
                tokens.append(ch)
            elif ch == " ":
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
            if estimate_text_width(cand.rstrip(), font_size, bold) <= safe_w:
                cur = cand
            else:
                if cur.strip():
                    lines.append(cur.strip())
                # If single token still wider than safe_w, hard-split
                tok_clean = tok.strip()
                if tok_clean and estimate_text_width(tok_clean, font_size, bold) > safe_w:
                    piece = ""
                    for c in tok_clean:
                        if piece and estimate_text_width(piece + c, font_size, bold) > safe_w:
                            lines.append(piece)
                            piece = c
                        else:
                            piece += c
                    cur = piece
                else:
                    cur = tok_clean
        if cur.strip():
            lines.append(cur.strip())

    if len(lines) > max_lines:
        kept = lines[:max_lines]
        last = kept[-1]
        while len(last) > 3 and estimate_text_width(last + "...", font_size, bold) > safe_w:
            last = last[:-1].rstrip()
        kept[-1] = last + "..."
        return kept
    return lines


# ---------------------------------------------------------------------------
# Font Discovery (fc-list + cross-platform fallback)
# ---------------------------------------------------------------------------

_FONT_CACHE: Optional[Dict[str, Any]] = None


def discover_system_fonts() -> Dict[str, Any]:
    global _FONT_CACHE
    if _FONT_CACHE is not None:
        return _FONT_CACHE

    families: List[str] = []
    method = "fallback_default"
    fc = shutil.which("fc-list")
    if fc:
        try:
            proc = subprocess.run(
                [fc, ":", "family"],
                capture_output=True,
                text=True,
                timeout=10,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode == 0 and proc.stdout:
                seen = set()
                for line in proc.stdout.splitlines():
                    for fam in line.split(","):
                        f = fam.strip()
                        if f and f not in seen:
                            seen.add(f)
                            families.append(f)
                method = "fc-list"
        except Exception:
            pass
    elif sys.platform.startswith("win"):
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        if win_fonts.exists():
            method = "windows_fonts_dir"
            font_probes = [
                ("Arial", ["arial.ttf"]),
                ("Helvetica", ["helvetica.ttf"]),
                ("Segoe UI", ["segoeui.ttf"]),
                ("Calibri", ["calibri.ttf"]),
                ("Microsoft YaHei", ["msyh.ttc", "msyh.ttf"]),
                ("SimHei", ["simhei.ttf"]),
                ("SimSun", ["simsun.ttc"]),
                ("DejaVu Sans", ["DejaVuSans.ttf"]),
            ]
            existing = {p.name.lower() for p in win_fonts.iterdir() if p.is_file()}
            for name, files in font_probes:
                if any(f.lower() in existing for f in files):
                    families.append(name)

    fam_lower = {f.lower(): f for f in families}
    latin_pref = [
        "Arial", "Helvetica", "Helvetica Neue", "Liberation Sans",
        "DejaVu Sans", "Noto Sans", "Segoe UI", "FreeSans",
    ]
    cjk_pref = [
        "Noto Sans CJK SC", "Source Han Sans SC", "Source Han Sans CN",
        "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei",
        "PingFang SC", "SimHei", "Droid Sans Fallback",
    ]
    mono_pref = [
        "DejaVu Sans Mono", "Liberation Mono", "Consolas", "Courier New", "Noto Sans Mono",
    ]

    found_latin = [fam_lower[f.lower()] for f in latin_pref if f.lower() in fam_lower]
    found_cjk = [fam_lower[f.lower()] for f in cjk_pref if f.lower() in fam_lower]
    found_mono = [fam_lower[f.lower()] for f in mono_pref if f.lower() in fam_lower]

    latin_stack = ", ".join(dict.fromkeys(found_latin + ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans", "sans-serif"]))
    cjk_stack = ", ".join(dict.fromkeys(found_latin[:2] + found_cjk + ["Noto Sans CJK SC", "Microsoft YaHei", "WenQuanYi Micro Hei", "Arial", "sans-serif"]))
    mono_stack = ", ".join(dict.fromkeys(found_mono + ["DejaVu Sans Mono", "Consolas", "monospace"]))

    _FONT_CACHE = {
        "discovery_method": method,
        "installed_count": len(families),
        "found_latin": found_latin,
        "found_cjk": found_cjk,
        "found_mono": found_mono,
        "latin_stack": latin_stack,
        "cjk_stack": cjk_stack,
        "mono_stack": mono_stack,
        "cjk_font_available": bool(found_cjk),
    }
    return _FONT_CACHE


def resolve_font_family(text: str = "", prefer_mono: bool = False) -> str:
    info = discover_system_fonts()
    if prefer_mono:
        return info["mono_stack"]
    if has_cjk(text):
        return info["cjk_stack"]
    return info["latin_stack"]


# ---------------------------------------------------------------------------
# Scientific Number, Unit, Citation & Polarity Extraction
# ---------------------------------------------------------------------------

UNIT_CANON_MAP = {
    "um": "μM", "µm": "μM", "μm": "μM", "microm": "μM",
    "nm": "nM", "mm": "mM", "pm": "pM", "m": "M",
    "mg/ml": "mg/mL", "ug/ml": "μg/mL", "μg/ml": "μg/mL", "µg/ml": "μg/mL",
    "ng/ml": "ng/mL", "mg/l": "mg/L", "g/l": "g/L",
    "ms": "ms", "s": "s", "sec": "s", "secs": "s", "min": "min", "mins": "min",
    "h": "h", "hr": "h", "hrs": "h", "hour": "h", "hours": "h",
    "d": "d", "day": "d", "days": "d", "wk": "wk",
    "°c": "°C", "℃": "°C", "degc": "°C", "c": "°C", "k": "K",
    "ev": "eV", "mev": "meV", "kev": "keV", "kj/mol": "kJ/mol", "kcal/mol": "kcal/mol",
    "v": "V", "mv": "mV", "ma": "mA", "ma/cm2": "mA/cm2", "ma cm-2": "mA/cm2",
    "hz": "Hz", "khz": "kHz", "mhz": "MHz", "ghz": "GHz",
    "bp": "bp", "kb": "kb", "kda": "kDa", "da": "Da", "aa": "aa",
    "dpi": "DPI", "px": "px", "pt": "pt", "%": "%",
    "fold": "fold", "-fold": "fold", "x": "fold", "×": "fold",
    "ul": "μL", "μl": "μL", "µl": "μL", "ml": "mL", "l": "L",
    "ug": "μg", "μg": "μg", "µg": "μg", "mg": "mg", "g": "g", "kg": "kg",
    "cm": "cm", "um_len": "μm", "nm_len": "nm",
}

UNIT_DIMENSION_FAMILY = {
    "pM": "conc", "nM": "conc", "μM": "conc", "mM": "conc", "M": "conc",
    "ng/mL": "mass_conc", "μg/mL": "mass_conc", "mg/mL": "mass_conc", "mg/L": "mass_conc", "g/L": "mass_conc",
    "ms": "time", "s": "time", "min": "time", "h": "time", "d": "time", "wk": "time",
    "nm": "length", "μm": "length", "mm": "length", "cm": "length",
    "meV": "energy", "eV": "energy", "keV": "energy", "kJ/mol": "energy", "kcal/mol": "energy",
    "μg": "mass", "mg": "mass", "g": "mass", "kg": "mass",
    "μL": "volume", "mL": "volume", "L": "volume",
    "°C": "temp", "K": "temp",
    "mV": "voltage", "V": "voltage",
    "Hz": "freq", "kHz": "freq", "MHz": "freq", "GHz": "freq",
}

NUM_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?P<val>[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
    r"(?:\s*[±]\s*(?P<err>\d+(?:\.\d+)?))?"
    r"\s*(?P<unit>%|°C|℃|degC|μM|µM|uM|mM|nM|pM|mg/mL|μg/mL|µg/mL|ug/mL|ng/mL|kJ/mol|kcal/mol|mA/cm2|mA\s*cm-2|meV|keV|eV|mV|kDa|kHz|MHz|GHz|Hz|DPI|ms|mins|min|hours|hour|hrs|hr|days|day|secs|sec|μL|µL|uL|mL|μg|µg|ug|mg|mm|cm|nm|μm|µm|bp|kb|aa|-?fold|×|x|pt|px|h|s|d|K|V|M|g|L)\b"
)

BARE_PCT_RE = re.compile(r"(?<![A-Za-z0-9_])(?P<val>[+-]?\d+(?:\.\d+)?)\s*(?P<unit>%)")

FIG_TABLE_REF_RE = re.compile(
    r"\b(?P<prefix>(?:Extended\s+Data|Supp(?:lementary)?\.?)\s+)?"
    r"(?P<kind>Fig\.|Figure|Fig|Table|Tab\.|Eq\.|Equation|Eq|Section|Sec\.|Panel|Scheme)"
    r"(?:(?<=\.)\s*|\s*\(\s*|\s+)"
    r"(?P<num>[Ss]?\d+(?:\.\d+)?[a-z]?|[A-H](?=\b))\)?\b",
    re.IGNORECASE,
)

ZH_REF_RE = re.compile(r"(?P<kind>附图|附表|补充图|补充表|图|表|公式|章节)\s*(?P<num>[Ss]?\d+(?:\.\d+)?[a-zA-Z]?)")

INHIBITION_PAT = re.compile(
    r"\b(inhibit\w*|repress\w*|suppress\w*|block\w*|downregulat\w*|antagoniz\w*|attenuat\w*|negatively\s+regulat\w*|degrad\w*|silenc\w*)\b"
    r"|(抑制|阻断|下调|拮抗|负调控|降解|沉默)",
    re.IGNORECASE,
)

ACTIVATION_PAT = re.compile(
    r"\b(activat\w*|promot\w*|induc\w*|upregulat\w*|stimulat\w*|enhanc\w*|positively\s+regulat\w*|phosphorylat\w*\s+to\s+activat\w*)\b"
    r"|(激活|促进|诱导|上调|增强|正调控)",
    re.IGNORECASE,
)


def normalize_unit(unit: str) -> str:
    u = (unit or "").strip()
    if not u:
        return ""
    if u in ("mM", "mm"):
        return u  # keep millimolar vs millimeter distinct!
    if u in ("nM", "nm"):
        return u  # keep nanomolar vs nanometer distinct!
    if u in ("μM", "µM", "uM"):
        return "μM"
    if u in ("μm", "µm", "um"):
        return "μm"
    if u in ("M", "m"):
        return u
    if u in ("s", "sec", "secs"):
        return "s"
    if u in ("min", "mins"):
        return "min"
    if u in ("h", "hr", "hrs", "hour", "hours"):
        return "h"
    if u in ("d", "day", "days"):
        return "d"
    if u in ("°C", "℃", "degC"):
        return "°C"
    if u.lower() in ("fold", "-fold", "x", "×"):
        return "fold"
    return UNIT_CANON_MAP.get(u.lower(), u)


def extract_numeric_tokens(text: str) -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    seen_spans = set()
    for pat in (NUM_UNIT_RE, BARE_PCT_RE):
        for m in pat.finditer(text or ""):
            span = (m.start(), m.end())
            if any(s0 <= span[0] and span[1] <= s1 for s0, s1 in seen_spans):
                continue
            seen_spans.add(span)
            val_str = m.group("val")
            err_str = m.groupdict().get("err")
            raw_unit = m.group("unit")
            try:
                fval = float(val_str)
            except ValueError:
                continue
            results.append({
                "raw": m.group(0),
                "value_str": val_str,
                "value": fval,
                "error_str": err_str,
                "unit_raw": raw_unit,
                "unit": normalize_unit(raw_unit),
            })
    return results


def extract_figure_table_refs(text: str) -> List[str]:
    refs: List[str] = []
    for m in FIG_TABLE_REF_RE.finditer(text or ""):
        prefix = (m.group("prefix") or "").strip().lower()
        kind = m.group("kind").lower().rstrip(".")
        num = m.group("num")
        # Require digits unless kind is Panel (e.g. Panel A)
        if kind != "panel" and not any(ch.isdigit() for ch in num):
            continue
        canon = {
            "fig": "Fig.", "figure": "Fig.",
            "table": "Table", "tab": "Table",
            "eq": "Eq.", "equation": "Eq.",
            "section": "Section", "sec": "Section",
            "panel": "Panel", "scheme": "Scheme",
        }.get(kind, kind.title())
        if prefix.startswith("supp"):
            if not num.lower().startswith("s"):
                num = f"S{num}"
            ref = f"{canon} {num}"
        elif prefix.startswith("extended"):
            ref = f"Extended Data {canon} {num}"
        else:
            ref = f"{canon} {num}"
        if ref not in refs:
            refs.append(ref)
    for m in ZH_REF_RE.finditer(text or ""):
        ref = f"{m.group('kind')}{m.group('num')}"
        if ref not in refs:
            refs.append(ref)
    return refs


def detect_polarity_from_text(text: str) -> Optional[str]:
    t = text or ""
    has_inh = bool(INHIBITION_PAT.search(t))
    has_act = bool(ACTIVATION_PAT.search(t))
    if has_inh and not has_act:
        return "inhibition"
    if has_act and not has_inh:
        return "activation"
    return None


def verify_numeric_token(token: Dict[str, Any], ground_truth_tokens: List[Dict[str, Any]]) -> str:
    """Return 'exact', 'unit_mismatch', 'rounding_drift', or 'unverified'.

    Prevents false positives:
    - Equivalent canonical units (ug/mL==μg/mL, degC==℃==°C, fold==x) match 'exact'.
    - unit_mismatch triggers ONLY within the same physical dimension family (e.g. nM vs mM, ms vs s).
    - rounding_drift ignores canonical axis/derived percentages (0%, 50%, 100%) and requires true rounding.
    """
    val = token["value"]
    unit = token["unit"]
    dim = UNIT_DIMENSION_FAMILY.get(unit)
    same_dim_diff_unit = False
    rounding_candidate = False
    for gt in ground_truth_tokens:
        gv = gt["value"]
        gu = gt["unit"]
        if math.isclose(val, gv, rel_tol=1e-6, abs_tol=1e-9):
            if unit == gu:
                return "exact"
            if dim and dim == UNIT_DIMENSION_FAMILY.get(gu):
                same_dim_diff_unit = True
        elif unit == gu and gv != 0:
            # Skip common reference/derived percentages (0%, 50%, 100%)
            if unit == "%" and val in (0.0, 50.0, 100.0):
                continue
            # Real casual rounding: e.g. 94.52% -> 95% (integer rounding of decimal ground truth within 1.5%)
            rel = abs(val - gv) / abs(gv)
            if rel <= 0.015 and "." not in token["value_str"] and "." in gt["value_str"] and int(round(gv)) == int(round(val)):
                rounding_candidate = True
    if same_dim_diff_unit:
        return "unit_mismatch"
    if rounding_candidate:
        return "rounding_drift"
    return "unverified"


# ---------------------------------------------------------------------------
# Forgiving Diagram Spec Normalizer (Reduces DeepSeek Harness Friction)
# ---------------------------------------------------------------------------

RELATION_ALIASES = {
    "activate": "activation", "activates": "activation", "activation": "activation",
    "promote": "activation", "promotes": "activation", "upregulate": "activation",
    "upregulates": "activation", "induce": "activation", "induces": "activation",
    "stimulate": "activation", "positive": "activation", "arrow": "activation", "->": "activation",
    "inhibit": "inhibition", "inhibits": "inhibition", "inhibition": "inhibition",
    "repress": "inhibition", "represses": "inhibition", "suppress": "inhibition",
    "suppresses": "inhibition", "block": "inhibition", "blocks": "inhibition",
    "downregulate": "inhibition", "downregulates": "inhibition", "negative": "inhibition",
    "tbar": "inhibition", "t_bar": "inhibition", "-|": "inhibition", "—|": "inhibition",
    "indirect_activation": "indirect_activation", "indirect_activate": "indirect_activation",
    "predicted_activation": "indirect_activation", "dashed_arrow": "indirect_activation", "-->": "indirect_activation",
    "indirect_inhibition": "indirect_inhibition", "indirect_inhibit": "indirect_inhibition",
    "feedback_inhibition": "indirect_inhibition", "dashed_tbar": "indirect_inhibition", "--|": "indirect_inhibition",
    "bidirectional": "bidirectional", "reversible": "bidirectional", "equilibrium": "bidirectional",
    "double_arrow": "bidirectional", "<->": "bidirectional",
    "binding": "binding", "bind": "binding", "binds": "binding", "complex": "binding",
    "interaction": "binding", "interacts": "binding",
    "catalysis": "catalysis", "catalyze": "catalysis", "catalyzes": "catalysis", "enzymatic": "catalysis", "-o": "catalysis",
    "transport": "transport", "translocate": "transport", "translocation": "transport", "secretion": "transport",
    "flow": "flow", "data_flow": "flow", "sequence": "flow", "step": "flow", "next": "flow", "pipeline": "flow", "causes": "flow",
    "feedback": "feedback", "feedback_loop": "feedback", "loop": "feedback",
    "association": "association", "dashed": "association", "line": "association", "correlates": "association",
}

ACTION_ALIASES = {
    "relabel": "relabel_node", "rename": "relabel_node", "rename_node": "relabel_node",
    "relabel_node": "relabel_node", "update_label": "relabel_node",
    "replace_text": "replace_text", "find_replace": "replace_text", "update_text": "replace_text",
    "update_style": "update_style", "recolor": "update_style", "recolor_element": "update_style", "style": "update_style",
    "apply_palette": "apply_palette", "retheme": "apply_palette", "colorblind_palette": "apply_palette",
    "change_relation": "change_relation_type", "change_relation_type": "change_relation_type",
    "fix_relation": "change_relation_type", "update_edge": "change_relation_type", "flip_edge": "reverse_edge",
    "reverse_edge": "reverse_edge", "reverse_arrow": "reverse_edge",
    "add_node": "add_node", "insert_node": "add_node",
    "add_edge": "add_edge", "insert_edge": "add_edge", "add_arrow": "add_edge", "add_connector": "add_edge",
    "remove_element": "remove_element", "delete_element": "remove_element", "remove_node": "remove_element", "remove_edge": "remove_element",
    "move_element": "move_element", "nudge_element": "move_element", "move_node": "move_element", "shift_element": "move_element",
    "reflow_labels": "reflow_labels", "fix_overlaps": "reflow_labels", "resolve_overlaps": "reflow_labels",
    "update_legend": "update_legend", "sync_legend": "sync_legend_with_data", "sync_legend_with_data": "sync_legend_with_data",
    "add_annotation": "add_annotation", "update_title": "update_title", "update_caption": "update_title",
    "normalize_export_compliance": "normalize_export_compliance", "fix_fonts": "normalize_export_compliance",
}


def canonical_relation_type(raw: Optional[str]) -> str:
    if not raw:
        return "flow"
    k = str(raw).strip().lower().replace(" ", "_").replace("-", "_")
    if raw.strip() in RELATION_ALIASES:
        return RELATION_ALIASES[raw.strip()]
    return RELATION_ALIASES.get(k, "flow")


def _normalize_node(n: Dict[str, Any], idx: int) -> Dict[str, Any]:
    out = dict(n)
    out["id"] = str(out.get("id") or out.get("node_id") or out.get("entity_id") or f"node_{idx + 1}")
    out["label"] = str(out.get("label") or out.get("name") or out.get("title") or out.get("text") or out["id"])
    if "subtitle" not in out:
        sub = out.get("desc") or out.get("description") or out.get("detail") or out.get("subtext") or out.get("value") or ""
        if sub:
            out["subtitle"] = str(sub)
    out["role"] = str(out.get("role") or out.get("kind") or out.get("category") or out.get("type") or "process").lower()
    out["shape"] = str(out.get("shape") or "").lower()
    if "zone_id" not in out:
        zid = out.get("zone") or out.get("compartment") or out.get("container") or out.get("group")
        if zid:
            out["zone_id"] = str(zid)
    if "source_ref" not in out:
        src = out.get("source") or out.get("evidence") or out.get("provenance") or out.get("citation") or ""
        if isinstance(src, dict):
            out["source_ref"] = src
        elif src:
            out["source_ref"] = str(src)
    if "ptm_badge" not in out:
        ptm = out.get("ptm") or out.get("modification") or out.get("ptm_badges")
        if ptm:
            out["ptm_badge"] = ptm
    if "pos" in out and isinstance(out["pos"], (list, tuple)) and len(out["pos"]) >= 2:
        out.setdefault("x", float(out["pos"][0]))
        out.setdefault("y", float(out["pos"][1]))
    if "size" in out and isinstance(out["size"], (list, tuple)) and len(out["size"]) >= 2:
        out.setdefault("w", float(out["size"][0]))
        out.setdefault("h", float(out["size"][1]))
    return out


def _normalize_edge(e: Dict[str, Any], idx: int) -> Dict[str, Any]:
    out = dict(e)
    out["id"] = str(out.get("id") or out.get("edge_id") or f"edge_{idx + 1}")
    out["source"] = str(out.get("source") or out.get("from") or out.get("src") or out.get("start") or "")
    out["target"] = str(out.get("target") or out.get("to") or out.get("dst") or out.get("end") or "")
    raw_rel = out.get("relation_type") or out.get("relation") or out.get("type") or out.get("kind") or out.get("interaction") or "flow"
    out["relation_type"] = canonical_relation_type(str(raw_rel))
    if "label" not in out:
        lbl = out.get("text") or out.get("annotation") or out.get("caption") or ""
        if lbl:
            out["label"] = str(lbl)
    if "source_ref" not in out:
        src = out.get("evidence") or out.get("provenance") or out.get("citation") or ""
        if src:
            out["source_ref"] = src
    return out


def _normalize_zone(z: Dict[str, Any], idx: int) -> Dict[str, Any]:
    out = dict(z)
    out["id"] = str(out.get("id") or out.get("zone_id") or out.get("compartment_id") or f"zone_{idx + 1}")
    out["label"] = str(out.get("label") or out.get("name") or out.get("title") or out["id"])
    if "parent_zone" not in out and out.get("parent"):
        out["parent_zone"] = str(out["parent"])
    raw_zs = str(out.get("zone_style") or out.get("compartment_style") or out.get("compartment_type") or "").strip().lower().replace(" ", "_").replace("-", "_")
    zs_aliases = {
        "membrane": "membrane_bilayer", "plasma_membrane": "membrane_bilayer", "lipid_bilayer": "membrane_bilayer", "bilayer": "membrane_bilayer",
        "nuclear": "nucleus", "nuclear_envelope": "nucleus", "nucleus": "nucleus",
        "mito": "mitochondrion", "mitochondria": "mitochondrion", "mitochondrion": "mitochondrion",
        "cytosol": "cytoplasm", "cytoplasm": "cytoplasm", "extracellular": "extracellular",
    }
    if raw_zs:
        out["zone_style"] = zs_aliases.get(raw_zs, raw_zs)
    return out


def _normalize_panel(p: Dict[str, Any], idx: int) -> Dict[str, Any]:
    out = dict(p)
    out["id"] = str(out.get("id") or out.get("panel_id") or f"panel_{chr(97 + idx)}")
    out["panel_label"] = str(out.get("panel_label") or out.get("letter") or f"({chr(97 + idx)})")
    out["title"] = str(out.get("title") or out.get("caption") or "")
    out["kind"] = str(out.get("kind") or out.get("panel_type") or out.get("type") or "schematic").lower()
    if out["kind"] in ("mechanism", "pathway", "workflow", "architecture", "flowchart", "diagram"):
        out["kind"] = "schematic"
    if out["kind"] in ("bar", "grouped_bar", "stacked_bar", "horizontal_bar", "line", "multi_line", "scatter", "dot_plot", "heatmap"):
        out.setdefault("chart_type", out["kind"])
        out["kind"] = "chart"
    raw_nodes = out.get("nodes") or out.get("entities") or out.get("blocks") or out.get("boxes") or []
    raw_edges = out.get("edges") or out.get("relations") or out.get("links") or out.get("arrows") or out.get("connections") or []
    raw_zones = out.get("zones") or out.get("compartments") or out.get("containers") or out.get("groups") or []
    out["nodes"] = [_normalize_node(n, i) for i, n in enumerate(raw_nodes)]
    out["edges"] = [_normalize_edge(e, i) for i, e in enumerate(raw_edges)]
    out["zones"] = [_normalize_zone(z, i) for i, z in enumerate(raw_zones)]
    return out


def normalize_diagram_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize LLM shorthand variants into canonical diagram_spec structure."""
    spec = dict(raw or {})
    # Mode detection
    mode = str(spec.get("mode") or spec.get("task_mode") or "").strip().lower()
    if not mode:
        if spec.get("starting_svg") or spec.get("source_svg") or spec.get("input_svg") or spec.get("operations") or spec.get("edit_operations") or spec.get("ops") or spec.get("edits"):
            mode = "edit"
        else:
            mode = "create"
    if mode in ("generate", "new", "build", "from_scratch"):
        mode = "create"
    elif mode in ("modify", "revise", "patch", "surgical_edit"):
        mode = "edit"
    spec["mode"] = mode

    spec["title"] = str(spec.get("title") or spec.get("title_text") or spec.get("figure_title") or "Scientific Schematic")
    spec["subtitle"] = str(spec.get("subtitle") or spec.get("caption") or "")
    spec["palette"] = str(spec.get("palette") or spec.get("palette_name") or spec.get("theme") or "nature_clean")
    spec["journal_preset"] = str(spec.get("journal_preset") or spec.get("journal") or spec.get("preset") or "default_publication")
    spec["diagram_kind"] = str(spec.get("diagram_kind") or spec.get("diagram_type") or spec.get("kind") or "relationship_schematic")
    spec["schematic_not_experimental_data"] = bool(spec.get("schematic_not_experimental_data", True))

    # Starting SVG for edit mode
    for alias in ("source_svg", "input_svg", "target_svg"):
        if alias in spec and "starting_svg" not in spec:
            spec["starting_svg"] = spec[alias]

    # Panels vs top-level single schematic/chart
    raw_panels = spec.get("panels") or spec.get("subfigures") or spec.get("subplots")
    if raw_panels and isinstance(raw_panels, list):
        spec["panels"] = [_normalize_panel(p, i) for i, p in enumerate(raw_panels)]
    elif mode == "create":
        # Wrap single-panel top-level nodes/edges/chart into panels[0]
        raw_nodes = spec.get("nodes") or spec.get("entities") or spec.get("blocks") or spec.get("boxes") or []
        raw_edges = spec.get("edges") or spec.get("relations") or spec.get("links") or spec.get("arrows") or spec.get("connections") or []
        raw_zones = spec.get("zones") or spec.get("compartments") or spec.get("containers") or spec.get("groups") or []
        has_chart = bool(spec.get("chart") or spec.get("chart_type") or spec.get("data_source"))
        panel_kind = "chart" if (has_chart and not raw_nodes) else "schematic"
        p0: Dict[str, Any] = {
            "id": "panel_a",
            "panel_label": spec.get("panel_label", ""),
            "title": spec.get("panel_title", ""),
            "kind": panel_kind,
            "layout": spec.get("layout", "left_to_right"),
            "nodes": raw_nodes,
            "edges": raw_edges,
            "zones": raw_zones,
        }
        if has_chart:
            for k in ("chart", "chart_type", "data_source", "x_column", "y_columns", "value_column", "series_column", "error_columns", "x_label", "y_label", "y_unit", "x_unit", "show_values"):
                if k in spec:
                    p0[k] = spec[k]
        spec["panels"] = [_normalize_panel(p0, 0)]
    else:
        spec.setdefault("panels", [])

    # Edit operations (support operations, edit_operations, ops, edits)
    raw_ops = spec.get("operations") or spec.get("edit_operations") or spec.get("ops") or spec.get("edits") or []
    norm_ops: List[Dict[str, Any]] = []
    for i, op in enumerate(raw_ops):
        if not isinstance(op, dict):
            continue
        o = dict(op)
        raw_act = str(o.get("action") or o.get("op") or o.get("type") or o.get("kind") or "").strip().lower()
        o["action"] = ACTION_ALIASES.get(raw_act, raw_act)
        o["op_id"] = str(o.get("op_id") or o.get("id") or f"op_{i + 1:02d}")
        if "target_id" not in o:
            tid = o.get("target") or o.get("node_id") or o.get("element_id") or o.get("edge_id") or ""
            if tid:
                o["target_id"] = str(tid)
        if "new_value" not in o:
            nv = o.get("new_label") or o.get("new_text") or o.get("text") or o.get("label")
            if nv is not None:
                o["new_value"] = nv
        if "old_value" not in o:
            ov = o.get("old_text") or o.get("old_label") or o.get("find")
            if ov is not None:
                o["old_value"] = ov
        if o["action"] == "change_relation_type" and "new_relation_type" in o:
            o["new_relation_type"] = canonical_relation_type(str(o["new_relation_type"]))
        elif o["action"] == "change_relation_type" and "relation_type" in o:
            o["new_relation_type"] = canonical_relation_type(str(o["relation_type"]))
        norm_ops.append(o)
    spec["operations"] = norm_ops

    # Legend & annotations
    spec.setdefault("legend", {"auto": True})
    spec.setdefault("annotations", [])
    spec.setdefault("provenance_notes", [])
    return spec


# ---------------------------------------------------------------------------
# Multi-Tier PDF Text Extraction & Tabular File Loading
# ---------------------------------------------------------------------------

def extract_pdf_pages(pdf_path: Path | str, max_pages: int = 100) -> Dict[str, Any]:
    """Extract PDF text (up to max_pages=100) with 3-tier fallback: pymupdf -> pypdf -> pdftotext."""
    p = Path(pdf_path)
    result: Dict[str, Any] = {
        "path": str(p),
        "filename": p.name,
        "status": "ok",
        "extractor": None,
        "page_count": 0,
        "pages": [],
        "is_encrypted": False,
        "is_corrupt": False,
        "is_likely_scanned": False,
        "total_chars": 0,
        "error": None,
    }
    if not p.exists():
        result["status"] = "missing"
        result["error"] = f"File not found: {p}"
        return result

    # Quick magic header check
    try:
        head = p.read_bytes()[:1024]
        if b"%PDF" not in head:
            result["status"] = "corrupt"
            result["is_corrupt"] = True
            result["error"] = "Missing %PDF header"
            return result
    except Exception as exc:
        result["status"] = "corrupt"
        result["is_corrupt"] = True
        result["error"] = str(exc)
        return result

    # Tier 1: pymupdf / fitz
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except ImportError:
            import fitz  # type: ignore
        doc = fitz.open(str(p))
        if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
            # Try empty password
            if not doc.authenticate(""):
                result["status"] = "encrypted"
                result["is_encrypted"] = True
                result["page_count"] = len(doc)
                result["error"] = "PDF is password-protected/encrypted"
                doc.close()
                return result
        pages = []
        for idx, page in enumerate(doc):
            if idx >= max_pages:
                break
            txt = page.get_text("text") or ""
            pages.append({"page": idx + 1, "text": txt, "char_count": len(txt.strip())})
        doc.close()
        result["extractor"] = "pymupdf"
        result["page_count"] = len(pages)
        result["pages"] = pages
        result["total_chars"] = sum(pg["char_count"] for pg in pages)
        if result["page_count"] > 0 and result["total_chars"] < max(40, result["page_count"] * 25):
            result["is_likely_scanned"] = True
        return result
    except Exception as exc_fitz:
        fitz_err = str(exc_fitz)
        if "encrypt" in fitz_err.lower() or "password" in fitz_err.lower():
            result["status"] = "encrypted"
            result["is_encrypted"] = True
            result["error"] = fitz_err
            return result

    # Tier 2: pypdf
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(p))
        if reader.is_encrypted:
            try:
                ok = reader.decrypt("")
                if not ok:
                    result["status"] = "encrypted"
                    result["is_encrypted"] = True
                    result["error"] = "PDF is encrypted"
                    return result
            except Exception:
                result["status"] = "encrypted"
                result["is_encrypted"] = True
                result["error"] = "PDF is encrypted"
                return result
        pages = []
        for idx, page in enumerate(reader.pages):
            if idx >= max_pages:
                break
            txt = page.extract_text() or ""
            pages.append({"page": idx + 1, "text": txt, "char_count": len(txt.strip())})
        result["extractor"] = "pypdf"
        result["page_count"] = len(pages)
        result["pages"] = pages
        result["total_chars"] = sum(pg["char_count"] for pg in pages)
        if result["page_count"] > 0 and result["total_chars"] < max(40, result["page_count"] * 25):
            result["is_likely_scanned"] = True
        return result
    except Exception as exc_pypdf:
        pypdf_err = str(exc_pypdf)
        if "encrypt" in pypdf_err.lower():
            result["status"] = "encrypted"
            result["is_encrypted"] = True
            result["error"] = pypdf_err
            return result

    # Tier 3: pdftotext CLI
    pdftotext = shutil.which("pdftotext")
    if pdftotext:
        try:
            proc = subprocess.run([pdftotext, str(p), "-"], capture_output=True, text=True, timeout=30, errors="replace")
            if proc.returncode == 0:
                raw_pages = proc.stdout.split("\x0c")
                pages = [{"page": i + 1, "text": t, "char_count": len(t.strip())} for i, t in enumerate(raw_pages) if t.strip() or i == 0]
                result["extractor"] = "pdftotext"
                result["page_count"] = len(pages)
                result["pages"] = pages
                result["total_chars"] = sum(pg["char_count"] for pg in pages)
                if result["page_count"] > 0 and result["total_chars"] < max(40, result["page_count"] * 25):
                    result["is_likely_scanned"] = True
                return result
        except Exception:
            pass

    result["status"] = "corrupt"
    result["is_corrupt"] = True
    result["error"] = "Unable to parse PDF via pymupdf, pypdf, or pdftotext"
    return result


def _read_xlsx_stdlib(path: Path) -> Tuple[List[str], List[Dict[str, str]]]:
    """Minimal pure-stdlib XLSX sheet1 reader fallback if openpyxl is absent."""
    with zipfile.ZipFile(path, "r") as zf:
        shared: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root.iter():
                if strip_ns(si.tag) == "si":
                    shared.append("".join(t.text or "" for t in si.iter() if strip_ns(t.tag) == "t"))
        sheet_name = next((n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")), None)
        if not sheet_name:
            return [], []
        sroot = ET.fromstring(zf.read(sheet_name))
        rows_raw: List[List[str]] = []
        for row_el in sroot.iter():
            if strip_ns(row_el.tag) != "row":
                continue
            vals: List[str] = []
            for c_el in list(row_el):
                if strip_ns(c_el.tag) != "c":
                    continue
                ctype = c_el.attrib.get("t", "")
                v_el = next((ch for ch in list(c_el) if strip_ns(ch.tag) == "v"), None)
                is_el = next((ch for ch in list(c_el) if strip_ns(ch.tag) == "is"), None)
                if ctype == "s" and v_el is not None and v_el.text is not None:
                    idx = int(v_el.text)
                    vals.append(shared[idx] if 0 <= idx < len(shared) else "")
                elif is_el is not None:
                    vals.append("".join(t.text or "" for t in is_el.iter() if strip_ns(t.tag) == "t"))
                elif v_el is not None and v_el.text is not None:
                    vals.append(v_el.text)
                else:
                    vals.append("")
            if any(v.strip() for v in vals):
                rows_raw.append(vals)
        if not rows_raw:
            return [], []
        headers = [h.strip() or f"col_{i+1}" for i, h in enumerate(rows_raw[0])]
        records = []
        for r in rows_raw[1:]:
            rec = {headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))}
            records.append(rec)
        return headers, records


def load_tabular_file(path: Path | str) -> Dict[str, Any]:
    """Load CSV, TSV, JSON, or XLSX into normalized tabular structure."""
    p = Path(path)
    out: Dict[str, Any] = {
        "path": str(p),
        "filename": p.name,
        "format": p.suffix.lower().lstrip("."),
        "status": "ok",
        "columns": [],
        "column_units": {},
        "rows": [],
        "row_count": 0,
        "sha256": None,
        "error": None,
    }
    if not p.exists():
        out["status"] = "missing"
        out["error"] = f"File not found: {p}"
        return out

    out["sha256"] = sha256_file(p)
    ext = p.suffix.lower()
    try:
        if ext in (".csv", ".tsv"):
            delim = "\t" if ext == ".tsv" else ","
            text = p.read_text(encoding="utf-8-sig", errors="replace")
            reader = csv.DictReader(text.splitlines(), delimiter=delim)
            cols = [c.strip() for c in (reader.fieldnames or []) if c is not None]
            rows = []
            for row in reader:
                clean = {(k.strip() if k else ""): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
                if any(str(v).strip() for v in clean.values()):
                    rows.append(clean)
            out["columns"] = cols
            out["rows"] = rows
        elif ext == ".json":
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, list) and data and isinstance(data[0], dict):
                cols = list(dict.fromkeys(k for r in data if isinstance(r, dict) for k in r.keys()))
                out["columns"] = cols
                out["rows"] = [{k: r.get(k, "") for k in cols} for r in data if isinstance(r, dict)]
            elif isinstance(data, dict) and "rows" in data and isinstance(data["rows"], list):
                rows = [r for r in data["rows"] if isinstance(r, dict)]
                cols = data.get("columns") or list(dict.fromkeys(k for r in rows for k in r.keys()))
                out["columns"] = list(cols)
                out["rows"] = rows
            elif isinstance(data, dict) and all(isinstance(v, list) for v in data.values()) and data:
                cols = list(data.keys())
                n = max(len(v) for v in data.values())
                out["columns"] = cols
                out["rows"] = [{c: (data[c][i] if i < len(data[c]) else "") for c in cols} for i in range(n)]
            else:
                out["status"] = "not_tabular"
                out["error"] = "JSON root is not a tabular list/dict-of-lists"
                return out
        elif ext == ".xlsx":
            try:
                import openpyxl  # type: ignore
                wb = openpyxl.load_workbook(str(p), data_only=True, read_only=True)
                ws = wb.active
                raw_rows = list(ws.iter_rows(values_only=True))
                wb.close()
                if raw_rows:
                    cols = [str(c).strip() if c is not None else f"col_{i+1}" for i, c in enumerate(raw_rows[0])]
                    rows = []
                    for rr in raw_rows[1:]:
                        if any(v is not None and str(v).strip() for v in rr):
                            rows.append({cols[i]: ("" if i >= len(rr) or rr[i] is None else str(rr[i]).strip()) for i in range(len(cols))})
                    out["columns"] = cols
                    out["rows"] = rows
            except ImportError:
                cols, rows = _read_xlsx_stdlib(p)
                out["columns"] = cols
                out["rows"] = rows
        else:
            out["status"] = "unsupported"
            out["error"] = f"Unsupported tabular extension: {ext}"
            return out

        out["row_count"] = len(out["rows"])
        # Extract units from column headers like "Concentration (μM)" or "Recall (%)"
        unit_hdr_re = re.compile(r"[\(（\[]([^()（）\[\]]+)[\)）\]]")
        for col in out["columns"]:
            m = unit_hdr_re.search(col)
            if m:
                out["column_units"][col] = normalize_unit(m.group(1).strip())
        return out
    except Exception as exc:
        out["status"] = "corrupt"
        out["error"] = str(exc)
        return out


def parse_float_safe(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s:
        return None
    # Handle "12.4 ± 0.8" -> 12.4
    if "±" in s:
        s = s.split("±", 1)[0].strip()
    s = s.rstrip("%")
    try:
        return float(s)
    except ValueError:
        return None
