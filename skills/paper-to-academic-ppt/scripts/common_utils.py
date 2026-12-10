#!/usr/bin/env python3
"""Shared utilities for the paper-to-academic-ppt Skill pipeline.

Pure Python 3 standard library only — zero third-party hard dependencies.
Provides:
  - UTF-8 JSON I/O
  - Preinstalled CLI tool & font discovery (Linux/macOS/Windows safe)
  - Metric-compatible font substitution for LibreOffice/cross-machine portability
  - CJK + Latin visual width and line-wrap estimation
  - Canonical figure/table/equation label parsing and numeric+unit extraction
  - Color contrast utilities
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


# Metric-compatible font fallback chains (order: most metric-similar first)
FONT_SUBSTITUTION_MAP: Dict[str, List[str]] = {
    "calibri": ["Calibri", "Carlito", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "arial": ["Arial", "Liberation Sans", "Arimo", "DejaVu Sans", "Noto Sans"],
    "helvetica": ["Helvetica", "Liberation Sans", "Arimo", "DejaVu Sans", "Noto Sans"],
    "helvetica neue": ["Helvetica Neue", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "segoe ui": ["Segoe UI", "Liberation Sans", "DejaVu Sans", "Noto Sans"],
    "aptos": ["Aptos", "Carlito", "Liberation Sans", "DejaVu Sans"],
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
}

DEFAULT_LATIN_FALLBACKS = [
    "Liberation Sans",
    "DejaVu Sans",
    "Carlito",
    "Noto Sans",
    "Arial",
    "Calibri",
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


def load_json(path: str | Path) -> Any:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str | Path, data: Any, indent: int = 2) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
        f.write("\n")
    tmp.replace(p)
    return p


def save_text(path: str | Path, text: str) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        f.write(text)
    tmp.replace(p)
    return p


def detect_cli_tools() -> Dict[str, Optional[str]]:
    """Detect availability of external CLI tools used in the pipeline."""
    tools: Dict[str, Optional[str]] = {}
    candidates = {
        "soffice": ["soffice", "libreoffice"],
        "pdftoppm": ["pdftoppm"],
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
    """Safely check which optional Python packages are available without noisy transitive imports."""
    import importlib.util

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


def discover_system_fonts(timeout: int = 10) -> Dict[str, Any]:
    """Query installed system fonts via fc-list (with safe fallback)."""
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
            # Retry simpler invocation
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
                if is_cjk_lang or any(
                    kw in f_clean.lower()
                    for kw in (
                        "cjk",
                        "han",
                        "yahei",
                        "simhei",
                        "simsun",
                        "song",
                        "hei",
                        "kai",
                        "fang",
                        "wenquanyi",
                        "pingfang",
                        "noto sans sc",
                        "noto serif sc",
                        "droid sans fallback",
                    )
                ):
                    cjk_set.add(f_clean)
        families = sorted(families_set)
        cjk_families = sorted(cjk_set)
        latin_families = [f for f in families if f not in cjk_set]
        return {
            "available": True,
            "method": "fc-list",
            "total_families": len(families),
            "families": families,
            "cjk_families": cjk_families,
            "latin_families": latin_families[:80],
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


def contains_cjk(text: str) -> bool:
    """Return True if text contains CJK Unified Ideographs or CJK punctuation."""
    for ch in text:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x3000 <= code <= 0x303F
            or 0xFF00 <= code <= 0xFFEF
        ):
            return True
    return False


def resolve_font_family(
    preferred: Optional[str],
    installed_families: Sequence[str],
    needs_cjk: bool = False,
) -> Dict[str, Any]:
    """Resolve a preferred font family against installed fonts with metric fallback.

    Returns dict: {requested, resolved, substituted, reason, installed_verified}.
    """
    requested = (preferred or "").strip()
    if not installed_families:
        # Cannot verify locally; keep requested or sensible cross-platform default
        fallback = requested or ("Noto Sans CJK SC" if needs_cjk else "Liberation Sans")
        return {
            "requested": requested or None,
            "resolved": fallback,
            "substituted": bool(requested and requested != fallback),
            "reason": "system_fonts_unverified",
            "installed_verified": False,
        }

    lookup = {f.lower(): f for f in installed_families}

    def find_match(candidates: Iterable[str]) -> Optional[str]:
        for cand in candidates:
            low = cand.lower()
            if low in lookup:
                return lookup[low]
        # Substring fallback for families like "Noto Sans CJK SC Regular"
        for cand in candidates:
            low = cand.lower()
            for k, orig in lookup.items():
                if low in k:
                    return orig
        return None

    # If CJK text is present and requested font is pure Latin, prefer CJK-capable font
    if requested:
        req_low = requested.lower()
        is_req_cjk = any(
            kw in req_low
            for kw in (
                "cjk",
                "han",
                "yahei",
                "simhei",
                "simsun",
                "song",
                "hei",
                "pingfang",
                "wenquanyi",
                "sc",
                "tc",
                "雅黑",
                "黑体",
                "宋体",
            )
        )
        if needs_cjk and not is_req_cjk:
            cjk_match = find_match(DEFAULT_CJK_FALLBACKS)
            if cjk_match:
                return {
                    "requested": requested,
                    "resolved": cjk_match,
                    "substituted": True,
                    "reason": "cjk_glyph_coverage_required",
                    "installed_verified": True,
                }
        if req_low in lookup:
            return {
                "requested": requested,
                "resolved": lookup[req_low],
                "substituted": False,
                "reason": "exact_match",
                "installed_verified": True,
            }
        chain = FONT_SUBSTITUTION_MAP.get(req_low, [])
        if chain:
            matched = find_match(chain)
            if matched:
                return {
                    "requested": requested,
                    "resolved": matched,
                    "substituted": matched.lower() != req_low,
                    "reason": "metric_compatible_substitution",
                    "installed_verified": True,
                }

    default_chain = DEFAULT_CJK_FALLBACKS if needs_cjk else DEFAULT_LATIN_FALLBACKS
    matched = find_match(default_chain)
    if matched:
        return {
            "requested": requested or None,
            "resolved": matched,
            "substituted": bool(requested and matched.lower() != requested.lower()),
            "reason": "default_installed_fallback",
            "installed_verified": True,
        }

    # Last resort: first available font
    return {
        "requested": requested or None,
        "resolved": installed_families[0],
        "substituted": True,
        "reason": "generic_first_available",
        "installed_verified": True,
    }


def visual_char_width_em(ch: str) -> float:
    """Estimate character horizontal advance in em units for proportional sans fonts."""
    if ch in ("\n", "\r"):
        return 0.0
    if ch == "\t":
        return 2.0
    ea = unicodedata.east_asian_width(ch)
    if ea in ("W", "F"):
        return 1.02
    if ch.isupper():
        return 0.66
    if ch in "ilI1|!.,;:'`":
        return 0.30
    if ch in "mwMW@#%&":
        return 0.80
    if ch.isspace():
        return 0.28
    return 0.54


def estimate_wrapped_lines(text: str, box_width_pt: float, font_size_pt: float) -> int:
    """Estimate rendered line count for mixed Latin/CJK text inside a box width (pt)."""
    if not text or not text.strip():
        return 0
    usable_width = max(box_width_pt - 8.0, font_size_pt * 2.0)
    total_lines = 0
    for para in text.splitlines():
        if not para.strip():
            total_lines += 1
            continue
        cur_w = 0.0
        lines_in_para = 1
        # Tokenize into CJK chars or Latin words + spaces for realistic wrap
        tokens = re.findall(r"[\u3000-\u9fff\uff00-\uffef]|[^\s\u3000-\u9fff\uff00-\uffef]+|\s+", para)
        for tok in tokens:
            tok_w = sum(visual_char_width_em(c) for c in tok) * font_size_pt
            if cur_w > 0 and cur_w + tok_w > usable_width:
                lines_in_para += 1
                cur_w = 0.0 if tok.isspace() else tok_w
                # Handle ultra-long unbroken tokens (URLs/identifiers)
                while cur_w > usable_width:
                    lines_in_para += 1
                    cur_w -= usable_width
            else:
                cur_w += tok_w
        total_lines += lines_in_para
    return total_lines


def estimate_text_height_pt(
    paragraphs: Sequence[str],
    box_width_pt: float,
    font_size_pt: float,
    line_spacing: float = 1.22,
    space_after_pt: float = 5.0,
) -> float:
    """Estimate vertical height (in points) required by a list of paragraphs."""
    total_h = 0.0
    for idx, p in enumerate(paragraphs):
        lines = max(1, estimate_wrapped_lines(p, box_width_pt, font_size_pt))
        total_h += lines * font_size_pt * line_spacing
        if idx < len(paragraphs) - 1:
            total_h += space_after_pt
    return total_h


def choose_fitted_font_size(
    paragraphs: Sequence[str],
    box_width_pt: float,
    box_height_pt: float,
    preferred_pt: float,
    min_pt: float,
    line_spacing: float = 1.20,
    space_after_pt: float = 5.0,
) -> Tuple[float, bool]:
    """Choose the largest readable font size in [min_pt, preferred_pt] that fits box.

    Returns (chosen_font_size_pt, overflow_risk).
    Never drops below min_pt; if still tight at min_pt, reports overflow_risk=True.
    """
    usable_h = max(box_height_pt - 8.0, min_pt * 1.4)
    size = float(preferred_pt)
    while size >= min_pt - 1e-6:
        req_h = estimate_text_height_pt(
            paragraphs,
            box_width_pt,
            size,
            line_spacing=line_spacing,
            space_after_pt=space_after_pt,
        )
        if req_h <= usable_h:
            return round(size, 1), False
        size -= 0.5
    return round(float(min_pt), 1), True


# Canonical figure / table / equation citation regexes
CITATION_PATTERN = re.compile(
    r"(?:"
    r"\b(?P<en_kind>Figures?|Figs?\.?|Tables?|Tabs?\.?|Equations?|Eqs?\.?|Extended\s+Data\s+Figs?\.?|Supplementary\s+Figs?\.?|Supplementary\s+Tables?)"
    r"\s*\(?\s*(?P<en_id>[SA]?\d+(?:[a-zA-Z]|\.\d+)?)\s*\)?"
    r"|"
    r"(?P<zh_kind>附图|附表|图|表|公式)\s*\(?\s*(?P<zh_id>[SA]?\d+(?:[a-zA-Z]|\.\d+)?)\s*\)?"
    r")",
    re.IGNORECASE,
)


def normalize_citation_label(kind_raw: str, id_raw: str) -> Dict[str, str]:
    """Normalize diverse Figure/Table/Eq labels into canonical form e.g. 'Fig. 2'."""
    k = re.sub(r"\s+", " ", kind_raw.strip().lower()).rstrip(".")
    ident = id_raw.strip()
    # Keep uppercase prefix like S1 / A1, strip subpanel letter for base matching
    base_match = re.match(r"^([SA]?\d+(?:\.\d+)?)", ident, re.IGNORECASE)
    base_num = base_match.group(1).upper() if base_match else ident.upper()

    if "supp" in k and ("fig" in k or "图" in k):
        canonical_kind = "Supp. Fig."
    elif "supp" in k and ("tab" in k or "表" in k):
        canonical_kind = "Supp. Table"
    elif "extended" in k and "fig" in k:
        canonical_kind = "Ext. Fig."
    elif k in ("fig", "figs", "figure", "figures", "图", "附图"):
        canonical_kind = "Fig."
    elif k in ("tab", "tabs", "table", "tables", "表", "附表"):
        canonical_kind = "Table"
    elif k in ("eq", "eqs", "equation", "equations", "公式"):
        canonical_kind = "Eq."
    else:
        canonical_kind = kind_raw.strip()

    return {
        "kind": canonical_kind,
        "id": ident,
        "base_id": base_num,
        "canonical": f"{canonical_kind} {ident}",
        "canonical_base": f"{canonical_kind} {base_num}",
    }


def extract_citations(text: str) -> List[Dict[str, str]]:
    """Extract all Figure/Table/Equation citations from a text string."""
    found: List[Dict[str, str]] = []
    seen = set()
    for m in CITATION_PATTERN.finditer(text or ""):
        kind = m.group("en_kind") or m.group("zh_kind") or ""
        ident = m.group("en_id") or m.group("zh_id") or ""
        if not kind or not ident:
            continue
        norm = normalize_citation_label(kind, ident)
        key = norm["canonical"].lower()
        if key not in seen:
            seen.add(key)
            norm["raw"] = m.group(0).strip()
            found.append(norm)
    return found


# Numeric + optional scientific unit regex (longest units first, symbol-safe boundary)
_UNIT_ALT = (
    r"mA/cm²|mA/cm2|mA\s*cm⁻²|mA\s*cm-2|mV/dec|kcal/mol|kJ/mol|W/mK|mAh/g|"
    r"μg/mL|µg/mL|ug/mL|mg/mL|ng/mL|μg/L|µg/L|ug/L|percent|deg\s*C|degC|hours|hour|secs|mins|"
    r"TFLOPs|GFLOPs|FLOPs|params|days|fold|mmol|μmol|µmol|umol|hrs|min|sec|pct|fps|FPS|"
    r"kPa|MPa|GPa|Pa|Torr|bar|atm|meV|keV|MeV|GeV|eV|GHz|MHz|kHz|Hz|bps|pp|"
    r"ms|μs|µs|us|ns|ps|fs|nm|μm|µm|um|mm|cm|km|mg|kg|μg|µg|ug|ng|mol|mM|μM|µM|uM|"
    r"kJ|MJ|mW|kW|mV|μV|µV|uV|mA|ohm|KB|MB|GB|TB|S/cm|F/g|°C|℃|%|Å|Ω|×|倍|"
    r"hr|d|h|s|m|g|M|K|J|W|V|A|x"
)

NUMERIC_METRIC_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.-])"
    r"(?P<sign>[+\-−–])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
    r"(?:\s*[×xX]\s*10\^?\{?(?P<pow10>[+\-−]?\d+)\}?|(?P<exp>[eE][+\-]?\d+))?"
    r"(?:\s*(?:±|\+/-|\+-)\s*(?P<err>\d+(?:\.\d+)?))?"
    r"(?:\s*(?P<unit>" + _UNIT_ALT + r")(?![A-Za-z_]))?",
    re.UNICODE,
)

# Canonical equivalent unit groups (case-preserving for SI prefixes like mM vs mm, ms vs s)
_UNIT_SYNONYM_GROUPS: List[Tuple[str, Tuple[str, ...]]] = [
    ("ug/mL", ("ug/mL", "μg/mL", "µg/mL", "ug/ml", "μg/ml", "µg/ml")),
    ("mg/mL", ("mg/mL", "mg/ml")),
    ("ng/mL", ("ng/mL", "ng/ml")),
    ("ug/L", ("ug/L", "μg/L", "µg/L", "ug/l", "μg/l", "µg/l")),
    ("uM", ("uM", "μM", "µM")),
    ("um", ("um", "μm", "µm")),
    ("ug", ("ug", "μg", "µg")),
    ("us", ("us", "μs", "µs")),
    ("uV", ("uV", "μV", "µV")),
    ("umol", ("umol", "μmol", "µmol")),
    ("°C", ("°C", "℃", "degC", "deg C", "degc")),
    ("x", ("x", "×", "fold", "倍")),
    ("%", ("%", "percent", "pct")),
    ("mA/cm2", ("mA/cm2", "mA/cm²", "mA cm-2", "mA cm⁻²", "mAcm-2", "mAcm⁻²")),
    ("s", ("s", "sec", "secs")),
    ("h", ("h", "hr", "hrs", "hour", "hours")),
    ("min", ("min", "mins")),
]

_UNIT_CANON_LOOKUP: Dict[str, str] = {}
_UNIT_ALIASES_LOOKUP: Dict[str, List[str]] = {}
for _canon, _variants in _UNIT_SYNONYM_GROUPS:
    _UNIT_ALIASES_LOOKUP[_canon] = list(_variants)
    for _v in _variants:
        _UNIT_CANON_LOOKUP[_v] = _canon
        _UNIT_CANON_LOOKUP[_v.replace(" ", "")] = _canon


def normalize_unit(unit: str) -> str:
    """Map equivalent scientific unit spellings to a canonical unit while preserving SI prefix scale."""
    u = re.sub(r"\s+", " ", (unit or "").strip())
    if not u:
        return ""
    # Replace micro sign variants consistently
    if u in _UNIT_CANON_LOOKUP:
        return _UNIT_CANON_LOOKUP[u]
    compact = u.replace(" ", "")
    if compact in _UNIT_CANON_LOOKUP:
        return _UNIT_CANON_LOOKUP[compact]
    # Case-insensitive fallback only for multi-char textual synonyms like 'Percent', 'DEGC', 'Hours'
    low = compact.lower()
    if low in ("percent", "pct"):
        return "%"
    if low in ("degc",):
        return "°C"
    if low in ("sec", "secs"):
        return "s"
    if low in ("hr", "hrs", "hour", "hours"):
        return "h"
    if low in ("min", "mins"):
        return "min"
    if low in ("fold",):
        return "x"
    if low in ("ug/ml", "μg/ml", "µg/ml"):
        return "ug/mL"
    if low in ("mg/ml",):
        return "mg/mL"
    if low in ("ng/ml",):
        return "ng/mL"
    if low in ("ug/l", "μg/l", "µg/l"):
        return "ug/L"
    if low in ("ma/cm2", "ma/cm²", "macm-2", "macm⁻²"):
        return "mA/cm2"
    return u.replace("μ", "u").replace("µ", "u")


def unit_aliases(unit: str) -> List[str]:
    """Return all known equivalent surface spellings for a unit."""
    canon = normalize_unit(unit)
    if not canon:
        return []
    aliases = list(_UNIT_ALIASES_LOOKUP.get(canon, [canon]))
    if unit and unit not in aliases:
        aliases.append(unit)
    return aliases


def normalize_number_token(raw_num: str) -> str:
    """Normalize numeric token by removing thousands commas and normalizing minus sign."""
    s = raw_num.replace(",", "").replace("−", "-").replace("–", "-").strip()
    return s


def extract_numeric_claims(text: str) -> List[Dict[str, str]]:
    """Extract candidate quantitative measurements (numbers with decimals, %, or units)."""
    results: List[Dict[str, str]] = []
    if not text:
        return results
    # Mask out figure/table/section/page/citation references so Fig. 2 or p. 4 aren't treated as data
    masked = re.sub(
        r"(?:\b(?:Fig(?:ure)?s?|Tab(?:le)?s?|Eq(?:uation)?s?|Sec(?:tion)?|Page|Slide|Ref|pp?)\.?\s*[SA]?\d+(?:\.\d+)?[a-zA-Z]?|"
        r"(?:图|表|公式|第)\s*\d+(?:\.\d+)?[页节章条]?|"
        r"\[\d+(?:\s*[-–,]\s*\d+)*\])",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    for m in NUMERIC_METRIC_PATTERN.finditer(masked):
        sign = (m.group("sign") or "").replace("−", "-").replace("–", "-")
        num = m.group("num") or ""
        pow10 = m.group("pow10") or ""
        exp = m.group("exp") or ""
        err = m.group("err") or ""
        unit = (m.group("unit") or "").strip()
        canon_unit = normalize_unit(unit)

        # Filter out pure small integers without unit, decimal, exponent, or error bar
        is_decimal = "." in num
        has_sci = bool(pow10 or exp)
        has_err = bool(err)
        has_unit = bool(unit)

        raw_clean = m.group(0).strip()
        if not (is_decimal or has_sci or has_err or has_unit):
            # Keep only large notable counts (>= 100) that are not 4-digit years (1900-2099)
            n_val = int(num.replace(",", ""))
            if n_val < 100 or (1900 <= n_val <= 2099):
                continue

        # Exclude likely years with accidental trailing 's' (e.g. 1990s)
        if not is_decimal and not has_sci and canon_unit == "s" and len(num) == 4 and num.startswith(("19", "20")):
            continue

        norm_num = normalize_number_token(sign + num)
        results.append(
            {
                "raw": raw_clean,
                "sign": sign,
                "number": norm_num,
                "abs_number": normalize_number_token(num),
                "unit": unit,
                "canonical_unit": canon_unit,
                "error_bar": err,
                "exponent": pow10 or exp,
            }
        )
    return results


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    """Convert '#RRGGBB' or 'RRGGBB' to (R, G, B) tuple."""
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (30, 41, 59)
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    return "#{:02X}{:02X}{:02X}".format(
        max(0, min(255, int(rgb[0]))),
        max(0, min(255, int(rgb[1]))),
        max(0, min(255, int(rgb[2]))),
    )


def relative_luminance(rgb: Tuple[int, int, int]) -> float:
    def chan(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * chan(r) + 0.7152 * chan(g) + 0.0722 * chan(b)


def contrast_ratio(rgb1: Tuple[int, int, int], rgb2: Tuple[int, int, int]) -> float:
    l1 = relative_luminance(rgb1)
    l2 = relative_luminance(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def tokenize_for_similarity(text: str) -> List[str]:
    """Tokenize English words and Chinese bigrams/chars for overlap checks."""
    if not text:
        return []
    low = text.lower()
    latin_tokens = re.findall(r"[a-z0-9]+(?:[.%/-][a-z0-9]+)?", low)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", low)
    cjk_tokens: List[str] = []
    for run in cjk_runs:
        if len(run) == 1:
            cjk_tokens.append(run)
        else:
            for i in range(len(run) - 1):
                cjk_tokens.append(run[i : i + 2])
    stopwords = {
        "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "by",
        "at", "from", "as", "is", "are", "was", "were", "be", "this", "that", "it",
        "we", "our", "their", "these", "those", "can", "also", "more", "than",
    }
    return [t for t in latin_tokens if t not in stopwords and len(t) > 1] + cjk_tokens


def load_presentation_safe(path: str | Path) -> Any:
    """Open .pptx, .potx, .pptm, or .potm cleanly via python-pptx using in-memory content-type normalization."""
    import io
    import zipfile
    from pptx import Presentation  # type: ignore

    p = Path(path)
    raw = p.read_bytes()
    # Fast path for standard .pptx unless content types actually declare template/macro main part
    needs_rewrite = p.suffix.lower() in (".potx", ".potm", ".pptm")
    if not needs_rewrite:
        try:
            with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
                ct = zf.read("[Content_Types].xml").decode("utf-8", errors="ignore")
                if "template.main+xml" in ct or "macroEnabled.main+xml" in ct:
                    needs_rewrite = True
        except Exception:
            pass
    if not needs_rewrite:
        return Presentation(str(p))

    target_ct = "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"
    replacements = (
        "application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
        "application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
        "application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw), "r") as zin, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                ct_txt = data.decode("utf-8", errors="replace")
                for old_ct in replacements:
                    ct_txt = ct_txt.replace(old_ct, target_ct)
                data = ct_txt.encode("utf-8")
            zout.writestr(item, data)
    buf.seek(0)
    return Presentation(buf)


def text_overlap_metrics(slide_text: str, notes_text: str) -> Dict[str, float]:
    """Compute Jaccard similarity and containment between slide text and speaker notes."""
    s_toks = set(tokenize_for_similarity(slide_text))
    n_toks = set(tokenize_for_similarity(notes_text))
    if not s_toks or not n_toks:
        return {"jaccard": 0.0, "notes_in_slide_ratio": 0.0, "slide_in_notes_ratio": 0.0}
    inter = s_toks & n_toks
    union = s_toks | n_toks
    return {
        "jaccard": round(len(inter) / len(union), 3),
        "notes_in_slide_ratio": round(len(inter) / len(n_toks), 3),
        "slide_in_notes_ratio": round(len(inter) / len(s_toks), 3),
    }
