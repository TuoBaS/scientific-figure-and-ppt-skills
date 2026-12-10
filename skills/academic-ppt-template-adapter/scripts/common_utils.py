#!/usr/bin/env python3
"""Shared utilities for the academic-ppt-template-adapter Skill pipeline.

Pure Python 3 standard library only — zero third-party hard dependencies.
Provides:
  - Atomic UTF-8 JSON / text I/O
  - CLI tool, Python package, and system font discovery (fc-list)
  - Metric-compatible Latin & CJK font resolution + OOXML a:latin / a:ea / a:cs helpers
  - Color parsing, WCAG 2.1 contrast ratio, tint/shade, and theme role classification
  - CJK + Latin visual width and line-wrap height estimation
  - Aspect-ratio-locked rectangle fitting and bounding-box collision geometry
  - Canonical figure/table/equation citation extraction and numeric+unit claim parsing
  - Speaker notes overlap detection
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import subprocess
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


EMU_PER_IN = 914400.0
EMU_PER_PT = 12700.0

PLACEHOLDER_JUNK_STRINGS = (
    "click to add title",
    "click to add subtitle",
    "click to add text",
    "click to add content",
    "click icon to add picture",
    "单击此处添加标题",
    "单击此处添加副标题",
    "单击此处添加文本",
    "单击此处添加内容",
    "点击此处添加标题",
    "点击此处添加文本",
)

# Metric-compatible font fallback chains (order: closest metric match first)
FONT_SUBSTITUTION_MAP: Dict[str, List[str]] = {
    "calibri": ["Calibri", "Carlito", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "calibri light": ["Calibri Light", "Carlito", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "arial": ["Arial", "Liberation Sans", "Arimo", "DejaVu Sans", "Noto Sans"],
    "helvetica": ["Helvetica", "Liberation Sans", "Arimo", "DejaVu Sans", "Noto Sans"],
    "helvetica neue": ["Helvetica Neue", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "segoe ui": ["Segoe UI", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "aptos": ["Aptos", "Carlito", "Liberation Sans", "DejaVu Sans"],
    "tahoma": ["Tahoma", "DejaVu Sans", "Liberation Sans", "Noto Sans"],
    "verdana": ["Verdana", "DejaVu Sans", "Liberation Sans", "Noto Sans"],
    "times new roman": ["Times New Roman", "Liberation Serif", "Tinos", "DejaVu Serif", "Noto Serif"],
    "georgia": ["Georgia", "Liberation Serif", "DejaVu Serif", "Noto Serif"],
    "cambria": ["Cambria", "Caladea", "Liberation Serif", "DejaVu Serif"],
    "garamond": ["Garamond", "EB Garamond", "Liberation Serif", "DejaVu Serif"],
    "consolas": ["Consolas", "Liberation Mono", "DejaVu Sans Mono", "Courier New"],
    "courier new": ["Courier New", "Liberation Mono", "DejaVu Sans Mono"],
    "microsoft yahei": [
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei",
        "Droid Sans Fallback",
        "SimHei",
        "DejaVu Sans",
    ],
    "microsoft yahei ui": [
        "Microsoft YaHei UI",
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "WenQuanYi Micro Hei",
        "SimHei",
    ],
    "微软雅黑": [
        "Microsoft YaHei",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Source Han Sans SC",
        "WenQuanYi Micro Hei",
        "WenQuanYi Zen Hei",
        "Droid Sans Fallback",
        "SimHei",
        "DejaVu Sans",
    ],
    "simhei": [
        "SimHei",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei",
        "Microsoft YaHei",
        "DejaVu Sans",
    ],
    "黑体": [
        "SimHei",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei",
        "Microsoft YaHei",
        "DejaVu Sans",
    ],
    "simsun": [
        "SimSun",
        "Noto Serif CJK SC",
        "Noto Serif SC",
        "Noto Sans CJK SC",
        "AR PL UMing CN",
        "WenQuanYi Zen Hei",
        "DejaVu Serif",
    ],
    "宋体": [
        "SimSun",
        "Noto Serif CJK SC",
        "Noto Serif SC",
        "Noto Sans CJK SC",
        "AR PL UMing CN",
        "WenQuanYi Zen Hei",
        "DejaVu Serif",
    ],
    "kaiti": [
        "KaiTi",
        "AR PL UKai CN",
        "Noto Serif CJK SC",
        "Noto Sans CJK SC",
        "SimSun",
    ],
    "楷体": [
        "KaiTi",
        "AR PL UKai CN",
        "Noto Serif CJK SC",
        "Noto Sans CJK SC",
        "SimSun",
    ],
    "fangsong": [
        "FangSong",
        "Noto Serif CJK SC",
        "Noto Sans CJK SC",
        "SimSun",
    ],
    "pingfang sc": [
        "PingFang SC",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Microsoft YaHei",
        "WenQuanYi Micro Hei",
        "DejaVu Sans",
    ],
    "source han sans sc": [
        "Source Han Sans SC",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Microsoft YaHei",
        "WenQuanYi Micro Hei",
        "DejaVu Sans",
    ],
    "dengxian": [
        "DengXian",
        "Noto Sans CJK SC",
        "Noto Sans SC",
        "Microsoft YaHei",
        "WenQuanYi Micro Hei",
        "SimHei",
    ],
}

DEFAULT_LATIN_FALLBACKS = [
    "Liberation Sans",
    "Carlito",
    "DejaVu Sans",
    "Noto Sans",
    "Arial",
    "Calibri",
]

DEFAULT_SERIF_FALLBACKS = [
    "Liberation Serif",
    "Caladea",
    "DejaVu Serif",
    "Noto Serif",
    "Times New Roman",
]

DEFAULT_CJK_FALLBACKS = [
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "Source Han Sans SC",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "Microsoft YaHei",
    "SimHei",
    "Droid Sans Fallback",
    "Noto Serif CJK SC",
    "SimSun",
]

CJK_FONT_KEYWORDS = (
    "cjk",
    "han",
    "yahei",
    "simhei",
    "simsun",
    "song",
    "hei",
    "kai",
    "fang",
    "dengxian",
    "wenquanyi",
    "pingfang",
    "hiragino",
    "meiryo",
    "yu gothic",
    "malgun",
    "noto sans sc",
    "noto serif sc",
    "droid sans fallback",
    "微软雅黑",
    "黑体",
    "宋体",
    "楷体",
    "仿宋",
)


# ---------------------------------------------------------------------------
# Atomic JSON / Text I/O
# ---------------------------------------------------------------------------


def load_json(path: str | Path) -> Any:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str | Path, data: Any, indent: int = 2) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
        f.write("\n")
    tmp.replace(p)
    return p


def save_text(path: str | Path, text: str) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    tmp.replace(p)
    return p


# ---------------------------------------------------------------------------
# Environment & Tool Discovery
# ---------------------------------------------------------------------------


def detect_cli_tools() -> Dict[str, Optional[str]]:
    """Detect availability of external CLI tools used in the pipeline."""
    tools: Dict[str, Optional[str]] = {}
    candidates = {
        "soffice": ["soffice", "libreoffice"],
        "pdftoppm": ["pdftoppm"],
        "pdffonts": ["pdffonts"],
        "pdftotext": ["pdftotext"],
        "pdfinfo": ["pdfinfo"],
        "pdfimages": ["pdfimages"],
        "tesseract": ["tesseract"],
        "fc_list": ["fc-list"],
        "pdflatex": ["pdflatex"],
        "xelatex": ["xelatex"],
    }
    for key, names in candidates.items():
        found = None
        for name in names:
            path = shutil.which(name)
            if path:
                found = path
                break
        tools[key] = found
    return tools


def detect_python_packages() -> Dict[str, bool]:
    """Safely check availability of optional Python packages without noisy imports."""
    mods = {
        "pymupdf": ("pymupdf", "fitz"),
        "pdfplumber": ("pdfplumber",),
        "pypdf": ("pypdf",),
        "python_pptx": ("pptx",),
        "pillow": ("PIL",),
        "lxml": ("lxml",),
        "jsonschema": ("jsonschema",),
    }
    status: Dict[str, bool] = {}
    for label, candidates in mods.items():
        ok = False
        for mod_name in candidates:
            try:
                if importlib.util.find_spec(mod_name) is not None:
                    ok = True
                    break
            except Exception:
                continue
        status[label] = ok
    return status


def import_pymupdf() -> Any:
    """Import PyMuPDF cleanly (preferring modern 'pymupdf' over deprecated 'fitz')."""
    try:
        import pymupdf  # type: ignore

        return pymupdf
    except Exception:
        import fitz  # type: ignore

        return fitz


# ---------------------------------------------------------------------------
# Font Discovery & Metric-Compatible Resolution
# ---------------------------------------------------------------------------


def is_cjk_font_name(name: str) -> bool:
    low = (name or "").strip().lower()
    return any(kw in low for kw in CJK_FONT_KEYWORDS)


def discover_system_fonts(timeout: int = 10) -> Dict[str, Any]:
    """Query installed system fonts via fc-list (with safe cross-OS fallback)."""
    fc_list = shutil.which("fc-list")
    if not fc_list:
        return {
            "available": False,
            "method": "none",
            "families": [],
            "cjk_families": [],
            "latin_families": [],
            "note": "fc-list not found; font availability could not be queried.",
        }
    try:
        proc = subprocess.run(
            [fc_list, ":", "family", "lang"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            proc = subprocess.run(
                [fc_list, ":", "family"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        families_set = set()
        cjk_set = set()
        for raw_line in proc.stdout.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            parts = line.split(":lang=")
            fam_part = parts[0].strip()
            lang_part = parts[1].lower() if len(parts) > 1 else ""
            is_cjk_lang = any(tag in lang_part for tag in ("zh", "ja", "ko"))
            for fam in fam_part.split(","):
                f_clean = fam.strip()
                if not f_clean:
                    continue
                families_set.add(f_clean)
                if is_cjk_lang or is_cjk_font_name(f_clean):
                    cjk_set.add(f_clean)
        families = sorted(families_set)
        cjk_families = sorted(cjk_set)
        latin_families = [f for f in families if f not in cjk_set]
        return {
            "available": True,
            "method": "fc-list",
            "families": families,
            "cjk_families": cjk_families,
            "latin_families": latin_families,
            "total_families": len(families),
        }
    except Exception as exc:
        return {
            "available": False,
            "method": "fc-list-error",
            "families": [],
            "cjk_families": [],
            "latin_families": [],
            "note": f"fc-list failed: {exc}",
        }


def resolve_font(
    requested: Optional[str],
    installed_fonts: Dict[str, Any],
    need_cjk: bool = False,
) -> Dict[str, Any]:
    """Resolve a requested font family to the best metric-compatible installed font."""
    req_clean = (requested or "").strip()
    families: List[str] = installed_fonts.get("families", []) or []
    fam_by_lower = {f.lower(): f for f in families}
    avail = bool(installed_fonts.get("available") and families)

    if not avail:
        fallback_name = req_clean or ("Microsoft YaHei" if need_cjk else "Calibri")
        return {
            "requested": req_clean or None,
            "resolved": fallback_name,
            "installed_exact": None,
            "substituted": False,
            "reason": "system_font_list_unavailable",
        }

    # Exact match
    if req_clean and req_clean.lower() in fam_by_lower:
        exact = fam_by_lower[req_clean.lower()]
        return {
            "requested": req_clean,
            "resolved": exact,
            "installed_exact": True,
            "substituted": False,
            "reason": "exact_match",
        }

    # Build ordered fallback candidates
    candidates: List[str] = []
    if req_clean and req_clean.lower() in FONT_SUBSTITUTION_MAP:
        candidates.extend(FONT_SUBSTITUTION_MAP[req_clean.lower()])

    if need_cjk or is_cjk_font_name(req_clean):
        candidates.extend(DEFAULT_CJK_FALLBACKS)
        candidates.extend(installed_fonts.get("cjk_families", []))
    elif any(kw in req_clean.lower() for kw in ("serif", "times", "cambria", "georgia", "garamond")):
        candidates.extend(DEFAULT_SERIF_FALLBACKS)

    candidates.extend(DEFAULT_LATIN_FALLBACKS)

    seen = set()
    for cand in candidates:
        low = cand.lower()
        if low in seen:
            continue
        seen.add(low)
        if low in fam_by_lower:
            resolved = fam_by_lower[low]
            return {
                "requested": req_clean or None,
                "resolved": resolved,
                "installed_exact": False,
                "substituted": bool(req_clean and resolved.lower() != req_clean.lower()),
                "reason": "metric_compatible_fallback" if req_clean else "default_installed_font",
            }

    # Last resort: first installed font
    return {
        "requested": req_clean or None,
        "resolved": families[0],
        "installed_exact": False,
        "substituted": True,
        "reason": "arbitrary_installed_fallback",
    }


def normalize_pdf_font_name(raw_name: str) -> str:
    """Strip PDF subset prefix (e.g. 'ABCDEF+LiberationSans-Bold' -> 'LiberationSans')."""
    name = (raw_name or "").strip()
    if "+" in name and len(name.split("+", 1)[0]) == 6 and name.split("+", 1)[0].isalpha():
        name = name.split("+", 1)[1]
    # Strip style suffixes
    name = re.sub(
        r"[-,](BoldItalic|BoldOblique|Bold|Italic|Oblique|Regular|Medium|Light|SemiBold|Black|MT|PSMT|SC|TC)$",
        "",
        name,
        flags=re.IGNORECASE,
    )
    return name.strip()


def canonical_font_key(name: str) -> str:
    """Normalize font family name for fuzzy matching between PPTX and PDF embedded names."""
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", (name or "").lower())


# ---------------------------------------------------------------------------
# Color & WCAG Contrast Utilities
# ---------------------------------------------------------------------------


def parse_hex_color(value: Optional[str], default: Tuple[int, int, int] = (31, 41, 55)) -> Tuple[int, int, int]:
    """Parse '#RRGGBB' or 'RRGGBB' into (r, g, b)."""
    if not value:
        return default
    s = str(value).strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except ValueError:
            return default
    return default


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    def _chan(v: int) -> float:
        c = max(0.0, min(1.0, v / 255.0))
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * _chan(r) + 0.7152 * _chan(g) + 0.0722 * _chan(b)


def contrast_ratio(c1: Tuple[int, int, int], c2: Tuple[int, int, int]) -> float:
    """Compute WCAG 2.1 contrast ratio in [1.0, 21.0]."""
    l1 = relative_luminance(c1)
    l2 = relative_luminance(c2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def is_dark_color(rgb: Tuple[int, int, int], lum_threshold: float = 0.28) -> bool:
    return relative_luminance(rgb) < lum_threshold


def blend_rgb(
    fg: Tuple[int, int, int],
    bg: Tuple[int, int, int],
    alpha: float,
) -> Tuple[int, int, int]:
    a = max(0.0, min(1.0, float(alpha)))
    return (
        int(round(fg[0] * a + bg[0] * (1.0 - a))),
        int(round(fg[1] * a + bg[1] * (1.0 - a))),
        int(round(fg[2] * a + bg[2] * (1.0 - a))),
    )


def choose_accessible_text_color(
    bg_rgb: Tuple[int, int, int],
    preferred_dark: Tuple[int, int, int] = (24, 34, 48),
    preferred_light: Tuple[int, int, int] = (250, 252, 255),
    min_ratio: float = 4.5,
) -> Tuple[int, int, int]:
    """Select dark or light text color with highest WCAG contrast on bg_rgb."""
    cr_dark = contrast_ratio(preferred_dark, bg_rgb)
    cr_light = contrast_ratio(preferred_light, bg_rgb)
    if cr_dark >= cr_light:
        if cr_dark >= min_ratio:
            return preferred_dark
        return (12, 16, 22) if contrast_ratio((12, 16, 22), bg_rgb) >= cr_light else (255, 255, 255)
    if cr_light >= min_ratio:
        return preferred_light
    return (255, 255, 255) if contrast_ratio((255, 255, 255), bg_rgb) >= cr_dark else (12, 16, 22)


def rgb_saturation(rgb: Tuple[int, int, int]) -> float:
    r, g, b = rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0
    mx, mn = max(r, g, b), min(r, g, b)
    if mx <= 1e-6:
        return 0.0
    return (mx - mn) / mx


def color_distance(c1: Tuple[int, int, int], c2: Tuple[int, int, int]) -> float:
    return math.sqrt((c1[0] - c2[0]) ** 2 + (c1[1] - c2[1]) ** 2 + (c1[2] - c2[2]) ** 2)


def is_semantic_highlight_color(rgb: Tuple[int, int, int]) -> Optional[str]:
    """Detect intentional semantic callout colors (alert/red, positive/green, caution/amber)."""
    r, g, b = rgb
    sat = rgb_saturation(rgb)
    if sat < 0.42:
        return None
    if r >= 165 and g <= 85 and b <= 85:
        return "alert_red"
    if g >= 115 and r <= 85 and b <= 95 and g > r + 35:
        return "positive_green"
    if r >= 185 and 95 <= g <= 175 and b <= 65:
        return "caution_amber"
    return None


# ---------------------------------------------------------------------------
# CJK + Latin Text Width, Line-Wrap & Text Analysis
# ---------------------------------------------------------------------------


def contains_cjk(text: str) -> bool:
    for ch in text or "":
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x3000 <= code <= 0x303F
            or 0xFF00 <= code <= 0xFFEF
            or 0x3040 <= code <= 0x30FF
            or 0xAC00 <= code <= 0xD7AF
        ):
            return True
    return False


def char_visual_units(ch: str) -> float:
    """Return approximate visual width in Latin-em units (CJK ~1.0, Latin ~0.55)."""
    if ch in ("\n", "\r"):
        return 0.0
    if ch in (" ", "\t"):
        return 0.30
    eaw = unicodedata.east_asian_width(ch)
    if eaw in ("W", "F"):
        return 1.02
    if ch.isupper():
        return 0.64
    if ch in ("i", "l", "I", "j", "t", "f", "r", ".", ",", ":", ";", "'", "|", "!"):
        return 0.32
    if ch in ("m", "w", "M", "W", "%", "@"):
        return 0.80
    return 0.54


def estimate_wrapped_lines(text: str, width_in: float, font_pt: float) -> int:
    """Estimate number of rendered wrapped lines for mixed CJK+Latin text."""
    if not text or width_in <= 0.05 or font_pt <= 0:
        return 0
    usable_pt = max(width_in * 72.0 - 8.0, font_pt)
    capacity_units = max(usable_pt / font_pt, 1.0)
    total_lines = 0
    for para in text.splitlines() or [""]:
        if not para.strip():
            total_lines += 1
            continue
        cur = 0.0
        lines = 1
        # Tokenize by spaces while keeping CJK chars splittable
        i = 0
        n = len(para)
        while i < n:
            ch = para[i]
            if unicodedata.east_asian_width(ch) in ("W", "F"):
                w = char_visual_units(ch)
                if cur + w > capacity_units and cur > 0:
                    lines += 1
                    cur = w
                else:
                    cur += w
                i += 1
            elif ch.isspace():
                w = char_visual_units(ch)
                cur += w
                i += 1
            else:
                # Latin/numeric word
                j = i
                word_w = 0.0
                while j < n and not para[j].isspace() and unicodedata.east_asian_width(para[j]) not in ("W", "F"):
                    word_w += char_visual_units(para[j])
                    j += 1
                if cur > 0 and cur + word_w > capacity_units:
                    lines += 1
                    cur = word_w
                    while cur > capacity_units:
                        lines += 1
                        cur -= capacity_units
                else:
                    cur += word_w
                    while cur > capacity_units:
                        lines += 1
                        cur -= capacity_units
                i = j
        total_lines += lines
    return total_lines


def estimate_text_height_pt(
    paragraphs: Sequence[str],
    width_in: float,
    font_pt: float,
    line_spacing: float = 1.20,
    space_after_pt: float = 4.0,
) -> float:
    """Estimate total rendered height in points for a sequence of paragraphs."""
    total_pt = 0.0
    non_empty = [p for p in paragraphs if p is not None]
    for idx, p in enumerate(non_empty):
        n_lines = max(1, estimate_wrapped_lines(p, width_in, font_pt))
        total_pt += n_lines * font_pt * line_spacing
        if idx < len(non_empty) - 1:
            total_pt += space_after_pt
    return total_pt


def fit_font_size_to_box(
    paragraphs: Sequence[str],
    width_in: float,
    height_in: float,
    preferred_pt: float,
    min_pt: float,
    line_spacing: float = 1.18,
    space_after_pt: float = 4.0,
    step_pt: float = 0.5,
) -> Tuple[float, bool]:
    """Choose the largest readable font size in [min_pt, preferred_pt] that fits box height.

    Returns (chosen_pt, overflows_even_at_min_pt).
    """
    avail_pt = max(height_in * 72.0 - 6.0, 10.0)
    pt = float(preferred_pt)
    while pt >= min_pt - 1e-6:
        need = estimate_text_height_pt(paragraphs, width_in, pt, line_spacing=line_spacing, space_after_pt=space_after_pt)
        if need <= avail_pt:
            return (round(pt, 1), False)
        pt -= step_pt
    return (round(float(min_pt), 1), True)


def count_words_mixed(text: str) -> int:
    """Count words/characters in mixed English + CJK text for speaking-time & density estimates."""
    if not text:
        return 0
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff\u3400-\u4dbf]", text))
    non_cjk = re.sub(r"[\u4e00-\u9fff\u3400-\u4dbf]+", " ", text)
    latin_words = len(re.findall(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*", non_cjk))
    return latin_words + int(round(cjk_chars * 0.65))


PLACEHOLDER_TODO_RE = re.compile(r"(?<![A-Za-z])(?:TODO|TBD|FIXME|XXX)(?![A-Za-z])")


def is_placeholder_junk(text: str) -> bool:
    """Detect unfinished template prompt strings without false-triggering words like 'ectodomain'."""
    raw = (text or "").strip()
    if not raw:
        return False
    t = re.sub(r"\s+", " ", raw).lower()
    if any(junk in t for junk in PLACEHOLDER_JUNK_STRINGS):
        return True
    # Strict word-boundary check for explicit uppercase TODO/TBD/FIXME/XXX markers (never matches 'ectodomain')
    if PLACEHOLDER_TODO_RE.search(raw):
        return True
    return False


# ---------------------------------------------------------------------------
# Geometry Helpers (Inches)
# ---------------------------------------------------------------------------


def rect_intersection_area(
    a: Tuple[float, float, float, float],
    b: Tuple[float, float, float, float],
) -> float:
    """Intersection area for (x0, y0, x1, y1) rectangles."""
    x0 = max(a[0], b[0])
    y0 = max(a[1], b[1])
    x1 = min(a[2], b[2])
    y1 = min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    return (x1 - x0) * (y1 - y0)


def rect_area(r: Tuple[float, float, float, float]) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def rect_contains(
    outer: Tuple[float, float, float, float],
    inner: Tuple[float, float, float, float],
    tol: float = 0.06,
) -> bool:
    return (
        outer[0] - tol <= inner[0]
        and outer[1] - tol <= inner[1]
        and outer[2] + tol >= inner[2]
        and outer[3] + tol >= inner[3]
    )


def fit_rect_preserve_aspect(
    box_left: float,
    box_top: float,
    box_w: float,
    box_h: float,
    natural_w: float,
    natural_h: float,
    align: str = "center",
) -> Tuple[float, float, float, float]:
    """Fit a (natural_w, natural_h) asset inside box preserving exact aspect ratio.

    Returns (left, top, width, height) in inches.
    """
    if natural_w <= 0 or natural_h <= 0 or box_w <= 0 or box_h <= 0:
        return (box_left, box_top, max(0.1, box_w), max(0.1, box_h))
    nat_ratio = float(natural_w) / float(natural_h)
    box_ratio = float(box_w) / float(box_h)
    if nat_ratio >= box_ratio:
        w = box_w
        h = w / nat_ratio
    else:
        h = box_h
        w = h * nat_ratio

    if align == "top_left":
        left = box_left
        top = box_top
    elif align == "top_center":
        left = box_left + (box_w - w) / 2.0
        top = box_top
    else:
        left = box_left + (box_w - w) / 2.0
        top = box_top + (box_h - h) / 2.0
    return (left, top, w, h)


# ---------------------------------------------------------------------------
# Citation, Quantitative Claim & Text-Overlap Extractors
# ---------------------------------------------------------------------------

CITATION_RE = re.compile(
    r"\b(Figs?\.?|Figures?|Tables?|Tabs?\.?|Eqs?\.?|Equations?)\s*\(?\s*(S?\d+[a-zA-Z]?(?:\s*[-–,]\s*S?\d+[a-zA-Z]?)?)\s*\)?"
    r"|(图|表|公式|式)\s*\(?\s*(S?\d+[a-zA-Z]?)\s*\)?",
    flags=re.IGNORECASE,
)


def extract_citations(text: str) -> List[Dict[str, str]]:
    """Extract canonical figure/table/equation references from English or Chinese text."""
    results: List[Dict[str, str]] = []
    seen = set()
    for m in CITATION_RE.finditer(text or ""):
        if m.group(1):
            raw_kind = m.group(1).lower().rstrip(".")
            num = re.sub(r"\s+", "", m.group(2))
            if raw_kind.startswith("fig"):
                kind = "figure"
            elif raw_kind.startswith("tab"):
                kind = "table"
            else:
                kind = "equation"
        else:
            raw_zh = m.group(3)
            num = re.sub(r"\s+", "", m.group(4))
            if raw_zh == "图":
                kind = "figure"
            elif raw_zh == "表":
                kind = "table"
            else:
                kind = "equation"
        base_num = re.match(r"^(S?\d+)", num, flags=re.IGNORECASE)
        base_id = base_num.group(1).upper() if base_num else num
        canon_base = f"{kind}:{base_id}"
        if canon_base not in seen:
            seen.add(canon_base)
            results.append(
                {
                    "kind": kind,
                    "number": num,
                    "base": canon_base,
                    "raw": m.group(0).strip(),
                }
            )
    return results


NUMERIC_UNIT_RE = re.compile(
    r"(?<![A-Za-z0-9_])([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*"
    r"(%|‰|°C|℃|Å|×|"
    r"(?:(?:mA|mW|µA|μA|uA|kW|W)/cm[²2]|(?:meV|eV)/atom|"
    r"(?:µg|μg|ug|mg|ng|g)/(?:mL|ml|L|dL|uL|µL|μL)|"
    r"deg\s*C|percent|pct|fold|TFLOPs|GFLOPs|FLOPs|mmol|µmol|μmol|umol|"
    r"min|bps|THz|GHz|MHz|kHz|meV|keV|MeV|GeV|kPa|MPa|GPa|bar|atm|rpm|"
    r"ms|µs|μs|us|ns|ps|fs|hrs|hr|sec|Hz|mV|kV|mA|µA|μA|uA|nA|"
    r"mW|kW|MW|GW|mJ|kJ|MJ|eV|nm|µm|μm|um|mm|cm|km|pm|mg|kg|µg|μg|ug|"
    r"mol|mM|µM|μM|uM|nM|ppm|ppb|kDa|Mbp|kb|bp|Pa|dB|GB|MB|KB|TB|pp|"
    r"s|h|V|A|W|J|m|g|M|K|x)(?![A-Za-z0-9_/]))",
    flags=re.UNICODE,
)

UNIT_EQUIVALENCE_MAP: Dict[str, str] = {
    "%": "%",
    "percent": "%",
    "pct": "%",
    "pp": "%",
    "°c": "degC",
    "℃": "degC",
    "degc": "degC",
    "deg c": "degC",
    "x": "x",
    "×": "x",
    "fold": "x",
    "µg/ml": "ug/mL",
    "μg/ml": "ug/mL",
    "ug/ml": "ug/mL",
    "mg/ml": "mg/mL",
    "ng/ml": "ng/mL",
    "ma/cm²": "mA/cm2",
    "ma/cm2": "mA/cm2",
    "mw/cm²": "mW/cm2",
    "mw/cm2": "mW/cm2",
    "µa/cm²": "uA/cm2",
    "μa/cm²": "uA/cm2",
    "ua/cm2": "uA/cm2",
    "µs": "us",
    "μs": "us",
    "us": "us",
    "µm": "um",
    "μm": "um",
    "um": "um",
    "µg": "ug",
    "μg": "ug",
    "ug": "ug",
    "µa": "uA",
    "μa": "uA",
    "ua": "uA",
    "µm_conc": "uM",
    "µmol": "umol",
    "μmol": "umol",
    "umol": "umol",
    "hr": "h",
    "hrs": "h",
    "h": "h",
    "sec": "s",
    "s": "s",
}


UNIT_DIMENSION_MAP: Dict[str, str] = {
    # Time
    "fs": "time", "ps": "time", "ns": "time", "us": "time", "ms": "time", "s": "time", "min": "time", "h": "time",
    # Length
    "pm": "length", "nm": "length", "um": "length", "mm": "length", "cm": "length", "m": "length", "km": "length", "Å": "length",
    # Mass
    "ug": "mass", "mg": "mass", "g": "mass", "kg": "mass",
    # Mass concentration
    "ng/mL": "mass_conc", "ug/mL": "mass_conc", "mg/mL": "mass_conc",
    # Molar concentration
    "nM": "molar_conc", "uM": "molar_conc", "mM": "molar_conc", "M": "molar_conc",
    # Amount
    "umol": "amount", "mmol": "amount", "mol": "amount",
    # Voltage / Current / Power / Energy
    "mV": "voltage", "V": "voltage", "kV": "voltage",
    "nA": "current", "uA": "current", "mA": "current", "A": "current",
    "uA/cm2": "current_density", "mA/cm2": "current_density",
    "mW": "power", "W": "power", "kW": "power", "MW": "power", "GW": "power",
    "mJ": "energy_j", "J": "energy_j", "kJ": "energy_j", "MJ": "energy_j",
    "meV": "energy_ev", "eV": "energy_ev", "keV": "energy_ev", "MeV": "energy_ev", "GeV": "energy_ev",
    "meV/atom": "energy_per_atom", "eV/atom": "energy_per_atom",
    # Pressure / Frequency / Data / Temperature
    "Pa": "pressure", "kPa": "pressure", "MPa": "pressure", "GPa": "pressure", "bar": "pressure", "atm": "pressure",
    "Hz": "freq", "kHz": "freq", "MHz": "freq", "GHz": "freq", "THz": "freq",
    "KB": "data", "MB": "data", "GB": "data", "TB": "data",
    "FLOPs": "compute", "GFLOPs": "compute", "TFLOPs": "compute",
    "degC": "temp", "K": "temp",
    "bp": "seq_len", "kb": "seq_len", "Mbp": "seq_len",
}


def units_have_scale_conflict(canon_u1: str, canon_u2: str) -> bool:
    """Return True ONLY if two canonical units measure the same physical quantity at contradictory scales (e.g. s vs ms)."""
    if not canon_u1 or not canon_u2 or canon_u1 == canon_u2:
        return False
    d1 = UNIT_DIMENSION_MAP.get(canon_u1)
    d2 = UNIT_DIMENSION_MAP.get(canon_u2)
    return bool(d1 and d2 and d1 == d2)


def is_number_unit_in_proximity(abs_val: str, canon_u: str, source_text: str, window: int = 120) -> bool:
    """Check if abs_val appears near an equivalent unit string (e.g. table header 'Latency (ms)' + cell '12.4')."""
    if not source_text or not abs_val or not canon_u:
        return False
    equiv_tokens = {canon_u}
    for k, v in UNIT_EQUIVALENCE_MAP.items():
        if v == canon_u:
            equiv_tokens.add(k)
    if canon_u == "uM":
        equiv_tokens.update({"uM", "µM", "μM"})
    if canon_u == "um":
        equiv_tokens.update({"um", "µm", "μm"})

    val_re = re.compile(rf"(?<![0-9.]){re.escape(abs_val)}(?![0-9.])")
    n_len = len(source_text)
    for m in val_re.finditer(source_text):
        start = max(0, m.start() - window)
        end = min(n_len, m.end() + window)
        # Never slice a word in half at window boundaries (prevents 'folds.' -> 's.')
        while start > 0 and source_text[start - 1].isalpha():
            start -= 1
        while end < n_len and source_text[end].isalpha():
            end += 1
        snippet = source_text[start:end]
        for tok in equiv_tokens:
            if tok and tok[0].isalpha():
                # Strict word-boundary + no preceding apostrophe (blocks 'model's' or 'section')
                flags = 0 if (len(tok) == 1 or tok in ("mM", "mm", "nM", "nm", "uM", "um")) else re.IGNORECASE
                if re.search(rf"(?<![A-Za-z'\u2019]){re.escape(tok)}(?![A-Za-z])", snippet, flags=flags):
                    return True
            else:
                if tok.lower() in snippet.lower():
                    return True
    return False


def canonicalize_unit(unit: str) -> str:
    """Normalize equivalent scientific units (e.g. ug/mL == μg/mL, degC == °C, percent == %)."""
    u = re.sub(r"\s+", " ", (unit or "").strip())
    # Preserve case distinction between M (molar) vs m (meter) and mM vs mm, uM vs um
    if u in ("M", "m", "mM", "mm", "nM", "nm"):
        return u
    if u in ("µM", "μM", "uM"):
        return "uM"
    if u in ("µm", "μm", "um"):
        return "um"
    low = u.lower()
    if low in UNIT_EQUIVALENCE_MAP:
        return UNIT_EQUIVALENCE_MAP[low]
    return u


def is_arithmetically_derived_claim(
    value_str: str,
    unit: str,
    source_vals_by_canon_unit: Dict[str, List[float]],
    all_source_vals: Sequence[float],
) -> bool:
    """Return True if value_str is an exact/rounded delta, ratio, or % change derived from source numbers."""
    try:
        v = abs(float(value_str))
    except Exception:
        return False
    if v <= 1e-9:
        return True
    cu = canonicalize_unit(unit)
    same_unit = source_vals_by_canon_unit.get(cu, [])
    # Tolerance accounts for 1-decimal scientific rounding (e.g., 2.317 -> 2.3)
    tol = max(0.06, v * 0.015)

    # 1. Exact/rounded difference |a - b| within same canonical unit
    for i in range(len(same_unit)):
        a = same_unit[i]
        for j in range(i + 1, len(same_unit)):
            b = same_unit[j]
            if abs(abs(a - b) - v) <= tol:
                return True

    # 2. Ratio a/b or b/a for fold / x multipliers
    if cu == "x":
        pool = list(all_source_vals)[:120]
        for i in range(len(pool)):
            a = abs(pool[i])
            if a <= 1e-9:
                continue
            for j in range(len(pool)):
                if i == j:
                    continue
                b = abs(pool[j])
                if b <= 1e-9:
                    continue
                if abs((a / b) - v) <= max(0.06, v * 0.02):
                    return True

    # 3. Relative percentage change |(a - b) / b| * 100 for % claims
    if cu == "%":
        for vals in source_vals_by_canon_unit.values():
            sub = vals[:60]
            for i in range(len(sub)):
                a = abs(sub[i])
                if a <= 1e-9:
                    continue
                for j in range(len(sub)):
                    if i == j:
                        continue
                    b = abs(sub[j])
                    if b <= 1e-9:
                        continue
                    rel_pct = abs(a - b) / b * 100.0
                    if abs(rel_pct - v) <= max(0.15, v * 0.015):
                        return True
    return False


def extract_numeric_claims(text: str) -> List[Dict[str, str]]:
    """Extract numeric values paired with physical/metric units and canonical unit key."""
    claims: List[Dict[str, str]] = []
    seen = set()
    for m in NUMERIC_UNIT_RE.finditer(text or ""):
        num_raw = m.group(1).replace(",", "")
        unit = m.group(2)
        canon_u = canonicalize_unit(unit)
        key = (num_raw, canon_u)
        if key not in seen:
            seen.add(key)
            claims.append({"value": num_raw, "unit": unit, "canon_unit": canon_u, "raw": m.group(0).strip()})
    return claims


def _tokenize_for_overlap(text: str) -> List[str]:
    low = (text or "").lower()
    latin = re.findall(r"[a-z0-9]{2,}", low)
    cjk = re.findall(r"[\u4e00-\u9fff]{2}", low)
    return latin + cjk


def text_overlap_metrics(text_a: str, text_b: str) -> Dict[str, float]:
    """Compute Jaccard similarity and containment of A inside B."""
    ta = set(_tokenize_for_overlap(text_a))
    tb = set(_tokenize_for_overlap(text_b))
    if not ta or not tb:
        return {"jaccard": 0.0, "a_in_b": 0.0, "b_in_a": 0.0}
    inter = len(ta & tb)
    union = len(ta | tb)
    return {
        "jaccard": round(inter / max(union, 1), 4),
        "a_in_b": round(inter / max(len(ta), 1), 4),
        "b_in_a": round(inter / max(len(tb), 1), 4),
    }


# ---------------------------------------------------------------------------
# OOXML Helpers (python-pptx safe; lazy-imports lxml only when called)
# ---------------------------------------------------------------------------


# Colorblind-safe Okabe-Ito categorical palette for native editable vector charts
OKABE_ITO_PALETTE: List[Tuple[int, int, int]] = [
    (0, 114, 178),    # Deep Blue (#0072B2)
    (230, 159, 0),    # Orange (#E69F00)
    (0, 158, 115),    # Bluish Green (#009E73)
    (213, 94, 0),     # Vermilion (#D55E00)
    (204, 121, 167),  # Reddish Purple (#CC79A7)
    (86, 180, 233),   # Sky Blue (#56B4E9)
]


def load_presentation_safe(path: str | Path) -> Any:
    """Open .pptx, .potx, .ppsx, or .potm cleanly (normalizes template content-type in memory)."""
    from pptx import Presentation  # type: ignore

    p = Path(path)
    try:
        return Presentation(str(p))
    except ValueError as exc:
        if not zipfile.is_zipfile(p):
            raise exc
        buf = io.BytesIO()
        replaced = False
        with zipfile.ZipFile(p, "r") as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename == "[Content_Types].xml":
                    txt = data.decode("utf-8", errors="replace")
                    new_txt = (
                        txt.replace(
                            "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
                            "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
                        )
                        .replace(
                            "application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
                            "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
                        )
                        .replace(
                            "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
                            "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
                        )
                    )
                    if new_txt != txt:
                        replaced = True
                        data = new_txt.encode("utf-8")
                zout.writestr(item, data)
        if not replaced:
            raise exc
        buf.seek(0)
        return Presentation(buf)


def compute_pptx_master_theme_c14n(path: str | Path) -> Dict[str, Dict[str, str]]:
    """Compute canonical XML (C14N) SHA-256 hashes for slideMasters, themes, and slideLayouts."""
    hashes: Dict[str, Dict[str, str]] = {"masters": {}, "themes": {}, "layouts": {}}
    p = Path(path)
    if not p.exists() or not zipfile.is_zipfile(p):
        return hashes
    try:
        from lxml import etree  # type: ignore
    except Exception:
        etree = None  # type: ignore

    def _c14n_sha256(xml_bytes: bytes) -> str:
        if etree is not None:
            try:
                parser = etree.XMLParser(remove_blank_text=True)
                root = etree.fromstring(xml_bytes, parser=parser)
                canon = etree.tostring(root, method="c14n")
                return hashlib.sha256(canon).hexdigest()
            except Exception:
                pass
        return hashlib.sha256(xml_bytes).hexdigest()

    with zipfile.ZipFile(p, "r") as zf:
        for name in sorted(zf.namelist()):
            if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml", name):
                hashes["masters"][name] = _c14n_sha256(zf.read(name))
            elif re.fullmatch(r"ppt/theme/theme\d+\.xml", name):
                hashes["themes"][name] = _c14n_sha256(zf.read(name))
            elif re.fullmatch(r"ppt/slideLayouts/slideLayout\d+\.xml", name):
                hashes["layouts"][name] = _c14n_sha256(zf.read(name))
    return hashes


def compare_master_theme_c14n(template_path: str | Path, output_path: str | Path) -> Dict[str, Any]:
    """Compare C14N XML SHA-256 hashes of masters, themes, and layouts between template and output."""
    t_h = compute_pptx_master_theme_c14n(template_path)
    o_h = compute_pptx_master_theme_c14n(output_path)

    t_masters = set(t_h["masters"].values())
    o_masters = set(o_h["masters"].values())
    t_themes = set(t_h["themes"].values())
    o_themes = set(o_h["themes"].values())
    t_layouts = set(t_h["layouts"].values())
    o_layouts = set(o_h["layouts"].values())

    masters_ok = bool(t_masters) and t_masters.issubset(o_masters)
    themes_ok = bool(t_themes) and t_themes.issubset(o_themes)
    matched_parts = len(t_masters & o_masters) + len(t_themes & o_themes) + len(t_layouts & o_layouts)
    total_parts = len(t_masters) + len(t_themes) + len(t_layouts)
    preservation_pct = round((matched_parts / max(total_parts, 1)) * 100.0, 2) if total_parts > 0 else 0.0

    return {
        "master_theme_preserved_c14n": bool(masters_ok and themes_ok),
        "masters_preserved_c14n": masters_ok,
        "themes_preserved_c14n": themes_ok,
        "matched_template_xml_parts": matched_parts,
        "total_template_xml_parts": total_parts,
        "untouched_xml_preservation_pct": preservation_pct,
        "template_hashes": {
            "masters": t_h["masters"],
            "themes": t_h["themes"],
        },
        "output_hashes": {
            "masters": o_h["masters"],
            "themes": o_h["themes"],
        },
    }


def set_run_fonts(
    run: Any,
    latin_font: Optional[str],
    ea_font: Optional[str] = None,
    cs_font: Optional[str] = None,
    conditional_ea: bool = True,
) -> None:
    """Set Latin (a:latin) and conditional East Asian (a:ea) fonts cleanly.

    When conditional_ea=True (default), writes <a:ea> ONLY if run.text actually contains
    CJK characters so English symbols like '±', '×', and '°C' render in the crisp Latin font.
    """
    if latin_font:
        run.font.name = latin_font
    use_ea = ea_font if (ea_font and (not conditional_ea or contains_cjk(getattr(run, "text", "") or ""))) else None
    try:
        from pptx.oxml.ns import qn  # type: ignore
        from lxml import etree  # type: ignore

        rPr = run._r.get_or_add_rPr()
        if latin_font:
            el = rPr.find(qn("a:latin"))
            if el is None:
                el = etree.SubElement(rPr, qn("a:latin"))
            el.set("typeface", latin_font)
        if use_ea:
            el = rPr.find(qn("a:ea"))
            if el is None:
                el = etree.SubElement(rPr, qn("a:ea"))
            el.set("typeface", use_ea)
        if cs_font:
            el = rPr.find(qn("a:cs"))
            if el is None:
                el = etree.SubElement(rPr, qn("a:cs"))
            el.set("typeface", cs_font)
    except Exception:
        pass


def get_run_fonts(run: Any) -> Dict[str, Optional[str]]:
    """Read explicit Latin and East Asian font names from an OOXML run."""
    latin = getattr(run.font, "name", None)
    ea = None
    try:
        from pptx.oxml.ns import qn  # type: ignore

        rPr = run._r.find(qn("a:rPr"))
        if rPr is not None:
            el_l = rPr.find(qn("a:latin"))
            if el_l is not None and el_l.get("typeface"):
                latin = el_l.get("typeface")
            el_ea = rPr.find(qn("a:ea"))
            if el_ea is not None and el_ea.get("typeface"):
                ea = el_ea.get("typeface")
    except Exception:
        pass
    return {"latin": latin, "ea": ea}


def extract_theme_from_master(slide_master: Any) -> Dict[str, Any]:
    """Parse OOXML theme clrScheme and fontScheme from a slide master."""
    theme: Dict[str, Any] = {
        "name": None,
        "colors": {
            "dk1": "#1F2937",
            "lt1": "#FFFFFF",
            "dk2": "#1E3A5F",
            "lt2": "#F3F6FA",
            "accent1": "#1D4ED8",
            "accent2": "#0F766E",
            "accent3": "#B45309",
            "accent4": "#6D28D9",
            "accent5": "#BE123C",
            "accent6": "#475569",
            "hlink": "#2563EB",
            "folHlink": "#7C3AED",
        },
        "colors_found_in_xml": False,
        "fonts": {
            "major_latin": None,
            "major_ea": None,
            "minor_latin": None,
            "minor_ea": None,
        },
        "fonts_found_in_xml": False,
    }
    try:
        from lxml import etree  # type: ignore

        A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
        theme_part = None
        for rel in slide_master.part.rels.values():
            if str(rel.reltype).endswith("/theme"):
                theme_part = rel.target_part
                break
        if theme_part is None:
            return theme

        root = etree.fromstring(theme_part.blob)
        theme["name"] = root.get("name")

        clr_scheme = root.find(f".//{{{A_NS}}}clrScheme")
        if clr_scheme is not None:
            parsed_any = False
            for slot in (
                "dk1",
                "lt1",
                "dk2",
                "lt2",
                "accent1",
                "accent2",
                "accent3",
                "accent4",
                "accent5",
                "accent6",
                "hlink",
                "folHlink",
            ):
                node = clr_scheme.find(f"{{{A_NS}}}{slot}")
                if node is None:
                    continue
                srgb = node.find(f"{{{A_NS}}}srgbClr")
                sysc = node.find(f"{{{A_NS}}}sysClr")
                val = None
                if srgb is not None and srgb.get("val"):
                    val = srgb.get("val")
                elif sysc is not None and sysc.get("lastClr"):
                    val = sysc.get("lastClr")
                if val and len(val.strip()) == 6:
                    theme["colors"][slot] = "#" + val.strip().upper()
                    parsed_any = True
            theme["colors_found_in_xml"] = parsed_any

        font_scheme = root.find(f".//{{{A_NS}}}fontScheme")
        if font_scheme is not None:
            for key_prefix, tag in (("major", "majorFont"), ("minor", "minorFont")):
                fn = font_scheme.find(f"{{{A_NS}}}{tag}")
                if fn is None:
                    continue
                lat = fn.find(f"{{{A_NS}}}latin")
                ea = fn.find(f"{{{A_NS}}}ea")
                if lat is not None and lat.get("typeface"):
                    tf = lat.get("typeface").strip()
                    if tf and not tf.startswith("+"):
                        theme["fonts"][f"{key_prefix}_latin"] = tf
                        theme["fonts_found_in_xml"] = True
                if ea is not None and ea.get("typeface"):
                    tf = ea.get("typeface").strip()
                    if tf and not tf.startswith("+"):
                        theme["fonts"][f"{key_prefix}_ea"] = tf
                        theme["fonts_found_in_xml"] = True
    except Exception:
        pass
    return theme


def resolve_shape_box_in(shape: Any, slide_master: Any = None) -> Optional[Tuple[float, float, float, float]]:
    """Resolve (left, top, width, height) in inches, falling back to master placeholder geometry."""
    left = getattr(shape, "left", None)
    top = getattr(shape, "top", None)
    width = getattr(shape, "width", None)
    height = getattr(shape, "height", None)

    if any(v is None for v in (left, top, width, height)) and slide_master is not None:
        try:
            if getattr(shape, "is_placeholder", False):
                ph_type = shape.placeholder_format.type
                ph_idx = shape.placeholder_format.idx
                # Match by idx first, then by type on slide_master
                matched = None
                for mph in slide_master.placeholders:
                    if mph.placeholder_format.idx == ph_idx:
                        matched = mph
                        break
                if matched is None:
                    for mph in slide_master.placeholders:
                        if mph.placeholder_format.type == ph_type:
                            matched = mph
                            break
                if matched is not None:
                    if left is None:
                        left = getattr(matched, "left", None)
                    if top is None:
                        top = getattr(matched, "top", None)
                    if width is None:
                        width = getattr(matched, "width", None)
                    if height is None:
                        height = getattr(matched, "height", None)
        except Exception:
            pass

    if any(v is None for v in (left, top, width, height)):
        return None
    return (
        float(left) / EMU_PER_IN,
        float(top) / EMU_PER_IN,
        float(width) / EMU_PER_IN,
        float(height) / EMU_PER_IN,
    )


def extract_solid_fill_hex(obj: Any, theme_colors: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Safely extract solid fill hex color from a shape, background, or run font."""
    try:
        fill = getattr(obj, "fill", None)
        if fill is None:
            return None
        from pptx.enum.dml import MSO_FILL  # type: ignore

        if fill.type != MSO_FILL.SOLID:
            return None
        fc = fill.fore_color
        if fc is None:
            return None
        try:
            rgb = fc.rgb
            if rgb is not None:
                return f"#{str(rgb).upper()}"
        except Exception:
            pass
        # Theme color fallback
        try:
            tc = fc.theme_color
            if tc is not None and theme_colors:
                name_map = {
                    "DARK_1": "dk1",
                    "LIGHT_1": "lt1",
                    "DARK_2": "dk2",
                    "LIGHT_2": "lt2",
                    "ACCENT_1": "accent1",
                    "ACCENT_2": "accent2",
                    "ACCENT_3": "accent3",
                    "ACCENT_4": "accent4",
                    "ACCENT_5": "accent5",
                    "ACCENT_6": "accent6",
                    "BACKGROUND_1": "lt1",
                    "TEXT_1": "dk1",
                    "BACKGROUND_2": "lt2",
                    "TEXT_2": "dk2",
                }
                key = name_map.get(tc.name)
                if key and key in theme_colors:
                    return theme_colors[key]
        except Exception:
            pass
    except Exception:
        pass
    return None
