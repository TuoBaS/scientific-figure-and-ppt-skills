#!/usr/bin/env python3
"""Shared pure-stdlib utilities for the academic-ppt-studio Skill pipeline.

Zero third-party hard dependencies. Provides:
  - Atomic UTF-8 JSON/text I/O & UTC timestamps
  - File & OOXML-part SHA-256 fingerprinting (slide masters, layouts, themes, slides)
  - CLI tool & Python package detection (Linux/macOS/Windows safe)
  - System font discovery (fc-list) & metric-compatible Latin/CJK font resolution
  - CJK + Latin visual width, line-wrap, and readable font-size fitting
  - Canonical Figure/Table/Equation citation parsing (EN + ZH)
  - Whole-word scientific numeric+unit extraction & casual-rounding drift detection
  - Scientific terminology/symbol extraction for rewrite invariance checks
  - WCAG color contrast & slide-vs-notes lexical overlap metrics
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import shutil
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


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

DEFAULT_LATIN_FALLBACKS: List[str] = [
    "Liberation Sans",
    "DejaVu Sans",
    "Carlito",
    "Noto Sans",
    "Arial",
    "Calibri",
]

DEFAULT_CJK_FALLBACKS: List[str] = [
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

# Publication-grade Okabe-Ito / Nature colorblind-safe chart palette (deep-navy anchored)
OKABE_ITO_PALETTE: List[str] = [
    "#1B365D",  # Deep academic navy (baseline / primary)
    "#009E73",  # Okabe-Ito bluish-green (proposed / highlight)
    "#E69F00",  # Okabe-Ito amber-orange
    "#0072B2",  # Okabe-Ito strong blue
    "#D55E00",  # Okabe-Ito vermillion
    "#CC79A7",  # Okabe-Ito reddish purple
    "#56B4E9",  # Okabe-Ito sky blue
]


_POTX_CONTENT_TYPE_PATTERNS: Tuple[Tuple[bytes, bytes], ...] = (
    (
        b"application/vnd.openxmlformats-officedocument.presentationml.template.main+xml",
        b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
    (
        b"application/vnd.openxmlformats-officedocument.presentationml.slideshow.main+xml",
        b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
    (
        b"application/vnd.ms-powerpoint.template.macroEnabled.main+xml",
        b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
    (
        b"application/vnd.ms-powerpoint.presentation.macroEnabled.main+xml",
        b"application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
)


def normalize_potx_to_bytesio(path: str | Path) -> io.BytesIO:
    """Convert a .potx/.ppsx/.pptm OOXML package into an in-memory .pptx buffer preserving all masters/themes/layouts."""
    p = Path(path)
    out_buf = io.BytesIO()
    with zipfile.ZipFile(p, "r") as zin, zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "[Content_Types].xml":
                for old_ct, new_ct in _POTX_CONTENT_TYPE_PATTERNS:
                    data = data.replace(old_ct, new_ct)
            zout.writestr(item, data)
    out_buf.seek(0)
    return out_buf


def load_presentation_safe(path: str | Path) -> Any:
    """Safely open .pptx, .potx, .ppsx, or .pptm with python-pptx (fixes python-pptx .potx ValueError)."""
    from pptx import Presentation  # type: ignore

    p = Path(path)
    if p.suffix.lower() in (".potx", ".ppsx", ".pptm", ".potm"):
        return Presentation(normalize_potx_to_bytesio(p))
    try:
        return Presentation(str(p))
    except ValueError as exc:
        msg = str(exc).lower()
        if "content type" in msg or "template.main" in msg or "slideshow.main" in msg or "not a powerpoint" in msg:
            return Presentation(normalize_potx_to_bytesio(p))
        raise


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def canonicalize_xml_bytes(xml_bytes: bytes) -> bytes:
    """Canonicalize OOXML XML so benign lxml/PowerPoint re-serialization never breaks hash parity."""
    try:
        return ET.canonicalize(xml_bytes.decode("utf-8", errors="replace"), strip_text=True).encode("utf-8")
    except Exception:
        try:
            from lxml import etree  # type: ignore

            root = etree.fromstring(xml_bytes)
            return etree.tostring(root, method="c14n")
        except Exception:
            return xml_bytes


def extract_master_theme_semantics(zf: zipfile.ZipFile) -> Dict[str, Any]:
    """Extract semantic master/layout/theme invariants resilient to benign rId/extLst re-serialization."""
    ns_a = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    ns_p = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
    masters = sorted(n for n in zf.namelist() if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", n))
    layouts = sorted(n for n in zf.namelist() if re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", n))
    themes = sorted(n for n in zf.namelist() if re.match(r"^ppt/theme/theme\d+\.xml$", n))

    layout_names: List[str] = []
    for l_part in layouts:
        try:
            root = ET.fromstring(zf.read(l_part))
            c_sld = root.find("p:cSld", ns_p)
            nm = (c_sld.attrib.get("name") or "").strip() if c_sld is not None else ""
            layout_names.append(nm or l_part)
        except Exception:
            layout_names.append(l_part)

    theme_colors: Dict[str, Dict[str, str]] = {}
    theme_fonts: Dict[str, Dict[str, str]] = {}
    for t_part in themes:
        cs: Dict[str, str] = {}
        fs: Dict[str, str] = {}
        try:
            root = ET.fromstring(zf.read(t_part))
            clr_scheme = root.find(".//a:clrScheme", ns_a)
            if clr_scheme is not None:
                for child in clr_scheme:
                    tag = child.tag.split("}")[-1]
                    srgb = child.find("a:srgbClr", ns_a)
                    sys_clr = child.find("a:sysClr", ns_a)
                    if srgb is not None and srgb.attrib.get("val"):
                        cs[tag] = "#" + srgb.attrib["val"].upper()
                    elif sys_clr is not None and sys_clr.attrib.get("lastClr"):
                        cs[tag] = "#" + sys_clr.attrib["lastClr"].upper()
            font_scheme = root.find(".//a:fontScheme", ns_a)
            if font_scheme is not None:
                for kind_tag, prefix in (("a:majorFont", "major"), ("a:minorFont", "minor")):
                    el = font_scheme.find(kind_tag, ns_a)
                    if el is not None:
                        lat = el.find("a:latin", ns_a)
                        ea = el.find("a:ea", ns_a)
                        if lat is not None and lat.attrib.get("typeface"):
                            fs[f"{prefix}_latin"] = lat.attrib["typeface"]
                        if ea is not None and ea.attrib.get("typeface"):
                            fs[f"{prefix}_ea"] = ea.attrib["typeface"]
        except Exception:
            pass
        theme_colors[t_part] = cs
        theme_fonts[t_part] = fs

    return {
        "master_count": len(masters),
        "layout_count": len(layouts),
        "layout_names": sorted(layout_names),
        "theme_count": len(themes),
        "theme_color_schemes": theme_colors,
        "theme_font_schemes": theme_fonts,
    }


def fingerprint_pptx_parts(pptx_path: str | Path) -> Dict[str, Any]:
    """Compute canonicalized XML SHA-256 hashes & semantic invariants of OOXML parts inside a .pptx archive."""
    p = Path(pptx_path)
    out: Dict[str, Any] = {
        "file_sha256": None,
        "masters": {},
        "layouts": {},
        "themes": {},
        "slides": {},
        "notes": {},
        "charts": {},
        "semantics": {},
        "valid_zip": False,
    }
    if not p.exists():
        return out
    out["file_sha256"] = sha256_file(p)
    try:
        with zipfile.ZipFile(p, "r") as zf:
            out["valid_zip"] = True
            out["semantics"] = extract_master_theme_semantics(zf)
            for name in sorted(zf.namelist()):
                if not name.endswith(".xml"):
                    continue
                raw_bytes = zf.read(name)
                if re.match(r"^ppt/(?:slideMasters/slideMaster|slideLayouts/slideLayout|theme/theme)\d+\.xml$", name):
                    digest = sha256_bytes(canonicalize_xml_bytes(raw_bytes))
                else:
                    digest = sha256_bytes(raw_bytes)
                if re.match(r"^ppt/slideMasters/slideMaster\d+\.xml$", name):
                    out["masters"][name] = digest
                elif re.match(r"^ppt/slideLayouts/slideLayout\d+\.xml$", name):
                    out["layouts"][name] = digest
                elif re.match(r"^ppt/theme/theme\d+\.xml$", name):
                    out["themes"][name] = digest
                elif re.match(r"^ppt/slides/slide\d+\.xml$", name):
                    out["slides"][name] = digest
                elif re.match(r"^ppt/notesSlides/notesSlide\d+\.xml$", name):
                    out["notes"][name] = digest
                elif re.match(r"^ppt/charts/chart\d+\.xml$", name):
                    out["charts"][name] = digest
    except Exception:
        out["valid_zip"] = False
    return out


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
    """Check optional Python packages via find_spec (avoids eager NumPy/SciPy import traps)."""
    mods = {
        "pymupdf": ("pymupdf", "fitz"),
        "pdfplumber": ("pdfplumber",),
        "pypdf": ("pypdf",),
        "python_pptx": ("pptx",),
        "pillow": ("PIL",),
        "openpyxl": ("openpyxl",),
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
    """Query installed system fonts via fc-list with safe fallback."""
    fc_list = shutil.which("fc-list")
    if not fc_list:
        return {
            "available": False,
            "method": "none",
            "total_families": 0,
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
        families_set: Set[str] = set()
        cjk_set: Set[str] = set()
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
            "total_families": 0,
            "families": [],
            "cjk_families": [],
            "latin_families": [],
            "note": f"fc-list failed: {exc}",
        }


def contains_cjk(text: str) -> bool:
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
    """Resolve a preferred font family against installed fonts with metric fallback."""
    requested = (preferred or "").strip()
    if not installed_families:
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
        for cand in candidates:
            low = cand.lower()
            for k, orig in lookup.items():
                if low in k:
                    return orig
        return None

    if requested:
        req_low = requested.lower()
        is_req_cjk = any(
            kw in req_low
            for kw in (
                "cjk", "han", "yahei", "simhei", "simsun", "song", "hei",
                "pingfang", "wenquanyi", "sc", "tc", "雅黑", "黑体", "宋体",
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

    return {
        "requested": requested or None,
        "resolved": installed_families[0],
        "substituted": True,
        "reason": "generic_first_available",
        "installed_verified": True,
    }


def visual_char_width_em(ch: str) -> float:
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
        tokens = re.findall(r"[\u3000-\u9fff\uff00-\uffef]|[^\s\u3000-\u9fff\uff00-\uffef]+|\s+", para)
        for tok in tokens:
            tok_w = sum(visual_char_width_em(c) for c in tok) * font_size_pt
            if cur_w > 0 and cur_w + tok_w > usable_width:
                lines_in_para += 1
                cur_w = 0.0 if tok.isspace() else tok_w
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
    """Choose largest readable font size in [min_pt, preferred_pt] that fits box."""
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
    k = re.sub(r"\s+", " ", kind_raw.strip().lower()).rstrip(".")
    ident = id_raw.strip()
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
    found: List[Dict[str, str]] = []
    seen: Set[str] = set()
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


_UNIT_ALT = (
    r"mA/cm²|mA/cm2|mA\s*cm⁻²|mA\s*cm-2|mV/dec|kcal/mol|kJ/mol|W/mK|mAh/g|"
    r"μg/mL|ug/mL|mg/mL|ng/mL|μg/L|ug/L|mg/L|mmol/L|μmol/L|umol/L|"
    r"TFLOPs|GFLOPs|FLOPs|percent|params|days|fold|mmol|μmol|umol|hrs|min|fps|FPS|pct|degC|"
    r"kPa|MPa|GPa|Pa|Torr|bar|atm|meV|keV|MeV|GeV|eV|GHz|MHz|kHz|Hz|bps|pp|"
    r"ms|μs|us|ns|ps|fs|nm|μm|um|mm|cm|km|mg|kg|μg|ug|ng|mol|mM|μM|uM|mL|μL|uL|"
    r"kJ|MJ|mW|kW|mV|μV|uV|mA|ohm|KB|MB|GB|TB|S/cm|F/g|°C|℃|%|Å|Ω|×|倍|"
    r"hr|d|h|s|m|g|M|K|J|W|V|A|x"
)


def normalize_unit_token(unit: str) -> str:
    """Normalize equivalent scientific unit notations so ug/mL==μg/mL, degC==°C, percent==%, etc."""
    if not unit:
        return ""
    u = re.sub(r"\s+", "", unit.strip())
    u = u.replace("μ", "u").replace("µ", "u").replace("²", "2").replace("⁻", "-")
    low = u.lower()
    equiv = {
        "percent": "%",
        "pct": "%",
        "°c": "degc",
        "℃": "degc",
        "degc": "degc",
        "ma/cm2": "ma/cm2",
        "macm-2": "ma/cm2",
        "×": "x",
        "倍": "x",
        "fold": "x",
        "hrs": "h",
        "hr": "h",
        "mins": "min",
        "å": "angstrom",
        "ohm": "omega",
        "ω": "omega",
    }
    return equiv.get(low, low)

NUMERIC_METRIC_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.-])"
    r"(?P<sign>[+\-−–])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
    r"(?:\s*[×xX]\s*10\^?\{?(?P<pow10>[+\-−]?\d+)\}?|(?P<exp>[eE][+\-]?\d+))?"
    r"(?:\s*(?:±|\+/-)\s*(?P<err>\d+(?:\.\d+)?))?"
    r"(?:\s*(?P<unit>" + _UNIT_ALT + r")(?![A-Za-z_]))?",
    re.UNICODE,
)


def normalize_number_token(raw_num: str) -> str:
    return raw_num.replace(",", "").replace("−", "-").replace("–", "-").strip()


def extract_numeric_claims(text: str) -> List[Dict[str, str]]:
    """Extract quantitative measurements with whole-word unit boundaries."""
    results: List[Dict[str, str]] = []
    if not text:
        return results
    masked = re.sub(
        r"(?:\b(?:Fig(?:ure)?s?|Tab(?:le)?s?|Eq(?:uation)?s?|Sec(?:tion)?|Page|Slide|Ref|pp?)\.?\s*[SA]?\d+(?:\.\d+)?[a-zA-Z]?|"
        r"(?:图|表|公式|第)\s*\d+(?:\.\d+)?[页节章条]?|"
        r"\[\d+(?:\s*[-–,]\s*\d+)*\])",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    for m in NUMERIC_METRIC_PATTERN.finditer(masked):
        sign = m.group("sign") or ""
        num = m.group("num") or ""
        pow10 = m.group("pow10") or ""
        exp = m.group("exp") or ""
        err = m.group("err") or ""
        unit = (m.group("unit") or "").strip()

        is_decimal = "." in num
        has_sci = bool(pow10 or exp)
        has_err = bool(err)
        has_unit = bool(unit)
        raw_clean = m.group(0).strip()

        if not (is_decimal or has_sci or has_err or has_unit):
            n_val = int(num.replace(",", ""))
            if n_val < 100 or (1900 <= n_val <= 2099):
                continue

        if not is_decimal and not has_sci and unit == "s" and len(num) == 4 and num.startswith(("19", "20")):
            continue

        norm_num = normalize_number_token(sign + num)
        # Detect explicit narrative approximation markers immediately preceding the number (e.g. ~95%, approx. 95%, 约 95%)
        prefix_ctx = masked[max(0, m.start() - 10) : m.start()].lower()
        is_approx = bool(re.search(r"(?:~|≈|approx\.?\s*|about\s*|around\s*|roughly\s*|约\s*|大约\s*)$", prefix_ctx))
        results.append(
            {
                "raw": raw_clean,
                "number": norm_num,
                "abs_number": normalize_number_token(num),
                "unit": unit,
                "norm_unit": normalize_unit_token(unit),
                "error_bar": err,
                "exponent": pow10 or exp,
                "is_approx": "true" if is_approx else "false",
            }
        )
    return results


def detect_casual_rounding(
    claim_abs_num: str,
    claim_unit: str,
    source_claims: Sequence[Dict[str, str]],
) -> Optional[str]:
    """Detect whether an unmatched slide number is a casually rounded version of a source number.

    Example: source has '94.52%' and slide writes '95%' or '94.5%'.
    Returns the matching higher-precision source raw string if detected, else None.
    """
    try:
        claim_val = float(claim_abs_num)
    except ValueError:
        return None
    claim_decimals = len(claim_abs_num.split(".")[1]) if "." in claim_abs_num else 0
    c_unit = (claim_unit or "").lower()

    for sc in source_claims:
        s_abs = sc.get("abs_number", "")
        s_unit = (sc.get("unit") or "").lower()
        if c_unit and s_unit and c_unit != s_unit:
            continue
        s_decimals = len(s_abs.split(".")[1]) if "." in s_abs else 0
        if s_decimals <= claim_decimals:
            continue
        try:
            s_val = float(s_abs)
        except ValueError:
            continue
        # Check standard rounding or truncation at claim_decimals precision
        if round(s_val, claim_decimals) == claim_val:
            return sc.get("raw") or s_abs
        factor = 10 ** claim_decimals
        if int(s_val * factor) / factor == claim_val and abs(s_val - claim_val) > 0:
            return sc.get("raw") or s_abs
    return None


def detect_derived_metric(
    claim_abs_num: str,
    claim_unit: str,
    claim_sign: str,
    source_claims: Sequence[Dict[str, str]],
) -> Optional[str]:
    """Verify whether a slide delta/ratio (e.g. +3.37 pp or 4.14x) is arithmetically derived from two source numbers."""
    try:
        target = float(claim_abs_num)
    except ValueError:
        return None
    if target <= 0:
        return None
    norm_u = normalize_unit_token(claim_unit)
    is_delta_or_ratio = bool(claim_sign in ("+", "-", "−", "–")) or norm_u in ("pp", "x", "%")
    if not is_delta_or_ratio:
        return None

    # Deduplicate source floats (limit to 80 distinct values for O(N^2) speed)
    src_vals: List[Tuple[float, str, str]] = []
    seen_f: Set[float] = set()
    for sc in source_claims:
        try:
            fv = float(sc.get("abs_number") or "")
        except ValueError:
            continue
        if fv not in seen_f:
            seen_f.add(fv)
            src_vals.append((fv, sc.get("raw") or sc.get("abs_number") or "", normalize_unit_token(sc.get("unit") or "")))
        if len(src_vals) >= 80:
            break

    n = len(src_vals)
    # 1. Exact difference |a - b| (e.g., 94.52% - 91.15% = 3.37 pp)
    if norm_u != "x":
        for i in range(n):
            a, a_raw, a_u = src_vals[i]
            for j in range(i + 1, n):
                b, b_raw, b_u = src_vals[j]
                if a_u and b_u and a_u != b_u:
                    continue
                if abs(abs(a - b) - target) <= 0.015:
                    return f"|{a_raw} - {b_raw}|"
    # 2. Exact ratio a / b (e.g., 13.40 / 3.24 = 4.14x)
    if norm_u == "x":
        for i in range(n):
            a, a_raw, a_u = src_vals[i]
            if a <= 0:
                continue
            for j in range(n):
                if i == j:
                    continue
                b, b_raw, b_u = src_vals[j]
                if b <= 0 or (a_u and b_u and a_u != b_u):
                    continue
                if abs((a / b) - target) <= 0.02:
                    return f"{a_raw} / {b_raw}"
    # 3. Relative percentage change |a - b| / b * 100 (only when explicitly signed + or -)
    if norm_u == "%" and claim_sign in ("+", "-", "−", "–"):
        for i in range(n):
            a, a_raw, a_u = src_vals[i]
            for j in range(n):
                if i == j:
                    continue
                b, b_raw, b_u = src_vals[j]
                if b <= 0 or (a_u and b_u and a_u != b_u):
                    continue
                rel_pct = abs(a - b) / b * 100.0
                if abs(rel_pct - target) <= 0.15:
                    return f"|{a_raw} - {b_raw}| / {b_raw}"
    return None


def extract_terminology_tokens(text: str) -> List[str]:
    """Extract scientific acronyms, formulas, and Greek/math symbols for consistency tracking."""
    if not text:
        return []
    found: List[str] = []
    seen: Set[str] = set()
    # Acronyms / technical tokens (e.g., DFT, HER, LoRA, mAP, R², CO2, Pt/C)
    for m in re.finditer(
        r"\b(?:[A-Z][A-Za-z0-9]{1,8}(?:[-/][A-Za-z0-9]{1,6})?|[a-z][A-Z][A-Za-z0-9]{1,6})\b",
        text,
    ):
        tok = m.group(0)
        # Keep genuine acronyms/formulas (at least 2 uppercase letters, or mixed digit/slash/camel)
        upper_cnt = sum(1 for c in tok if c.isupper())
        has_special = any(c.isdigit() or c in "-/" for c in tok)
        if upper_cnt >= 2 or (upper_cnt >= 1 and has_special):
            if tok not in ("PDF", "PNG", "PPT", "PPTX", "URL", "DOI", "USA", "FIG", "TAB"):
                if tok not in seen:
                    seen.add(tok)
                    found.append(tok)
    # Greek / math symbol tokens (e.g., ΔG, η10, λ, α, β, σ)
    for m in re.finditer(r"[ΔηλαβγδθκμνρστφψωΩ±≥≤≈∞][A-Za-z0-9₀₁₂₃₄₅₆₇₈₉*†_/-]{0,6}", text):
        sym = m.group(0).strip()
        if sym and sym not in seen:
            seen.add(sym)
            found.append(sym)
    return found


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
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


def text_overlap_metrics(slide_text: str, notes_text: str) -> Dict[str, float]:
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
