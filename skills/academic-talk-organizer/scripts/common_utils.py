#!/usr/bin/env python3
"""Shared utilities for the academic-talk-organizer Skill pipeline.

Pure Python 3 standard library only — zero third-party hard dependencies.
Provides:
  - Atomic UTF-8 JSON & text I/O
  - Preinstalled CLI tool, Python package, and system font discovery
  - Metric-compatible font substitution (Latin + CJK)
  - Visual text width & line-wrap estimation
  - Bilingual (EN + ZH) speaking-rate & slide pacing model
  - Canonical Audience x Narrative Beat calibration profiles
  - Citation, whole-word numeric+unit, acronym/jargon, generic-heading, and overclaim analyzers
  - Slide-vs-notes lexical overlap metrics and WCAG contrast utilities
"""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


# ---------------------------------------------------------------------------
# Audience Calibration Profiles (Single Source of Truth)
# ---------------------------------------------------------------------------
# Beat groups:
#   setup = hook_problem + context_gap
#   method = core_method
#   evidence = key_evidence
#   closing = limitations_impact
AUDIENCE_PROFILES: Dict[str, Dict[str, Any]] = {
    "specialist_peers": {
        "label": "Domain Specialist Peers",
        "target_beat_shares": {"setup": 0.15, "method": 0.30, "evidence": 0.40, "closing": 0.15},
        "allowed_ranges": {
            "setup": (0.05, 0.30),
            "method": (0.15, 0.48),
            "evidence": (0.25, 0.60),
            "closing": (0.06, 0.30),
        },
        "default_jargon_policy": "domain_standard_allowed",
        "max_unexplained_acronyms_per_slide": 6,
        "require_limitations_on_stage": True,
        "min_qa_axes": 4,
    },
    "defense_committee": {
        "label": "Thesis / Proposal Defense Committee",
        "target_beat_shares": {"setup": 0.15, "method": 0.25, "evidence": 0.35, "closing": 0.25},
        "allowed_ranges": {
            "setup": (0.06, 0.30),
            "method": (0.15, 0.42),
            "evidence": (0.22, 0.55),
            "closing": (0.10, 0.38),
        },
        "default_jargon_policy": "define_on_first_use",
        "max_unexplained_acronyms_per_slide": 3,
        "require_limitations_on_stage": True,
        "min_qa_axes": 4,
    },
    "interdisciplinary": {
        "label": "Interdisciplinary / Broad Scientific Audience",
        "target_beat_shares": {"setup": 0.30, "method": 0.20, "evidence": 0.30, "closing": 0.20},
        "allowed_ranges": {
            "setup": (0.15, 0.48),
            "method": (0.08, 0.36),
            "evidence": (0.18, 0.48),
            "closing": (0.10, 0.35),
        },
        "default_jargon_policy": "strict_plain_language",
        "max_unexplained_acronyms_per_slide": 2,
        "require_limitations_on_stage": True,
        "min_qa_axes": 3,
    },
    "grant_or_panel_reviewers": {
        "label": "Grant / Peer Review Panel",
        "target_beat_shares": {"setup": 0.22, "method": 0.20, "evidence": 0.38, "closing": 0.20},
        "allowed_ranges": {
            "setup": (0.10, 0.38),
            "method": (0.10, 0.38),
            "evidence": (0.24, 0.56),
            "closing": (0.10, 0.35),
        },
        "default_jargon_policy": "define_on_first_use",
        "max_unexplained_acronyms_per_slide": 3,
        "require_limitations_on_stage": True,
        "min_qa_axes": 4,
    },
    "lab_group_meeting": {
        "label": "Internal Lab Group Meeting",
        "target_beat_shares": {"setup": 0.10, "method": 0.40, "evidence": 0.35, "closing": 0.15},
        "allowed_ranges": {
            "setup": (0.00, 0.28),
            "method": (0.20, 0.58),
            "evidence": (0.20, 0.55),
            "closing": (0.06, 0.32),
        },
        "default_jargon_policy": "domain_standard_allowed",
        "max_unexplained_acronyms_per_slide": 8,
        "require_limitations_on_stage": True,
        "min_qa_axes": 3,
    },
    "industry_or_collaborators": {
        "label": "Industry / Engineering Collaborators",
        "target_beat_shares": {"setup": 0.25, "method": 0.18, "evidence": 0.37, "closing": 0.20},
        "allowed_ranges": {
            "setup": (0.12, 0.42),
            "method": (0.08, 0.34),
            "evidence": (0.22, 0.55),
            "closing": (0.10, 0.35),
        },
        "default_jargon_policy": "strict_plain_language",
        "max_unexplained_acronyms_per_slide": 2,
        "require_limitations_on_stage": True,
        "min_qa_axes": 3,
    },
}

BEAT_TO_GROUP: Dict[str, str] = {
    "hook_problem": "setup",
    "context_gap": "setup",
    "core_method": "method",
    "key_evidence": "evidence",
    "limitations_impact": "closing",
}

MANDATORY_QA_AXES = [
    "mechanism_or_assumptions",
    "data_or_statistics",
    "baselines_or_controls",
    "limitations_or_scope",
]


# ---------------------------------------------------------------------------
# Font Substitution Maps
# ---------------------------------------------------------------------------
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
        "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
        "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback", "SimHei", "DejaVu Sans",
    ],
    "微软雅黑": [
        "Microsoft YaHei", "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC",
        "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback", "SimHei", "DejaVu Sans",
    ],
    "simhei": [
        "SimHei", "Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei", "Microsoft YaHei", "DejaVu Sans",
    ],
    "黑体": [
        "SimHei", "Noto Sans CJK SC", "Noto Sans SC", "WenQuanYi Zen Hei",
        "WenQuanYi Micro Hei", "Microsoft YaHei", "DejaVu Sans",
    ],
    "simsun": [
        "SimSun", "Noto Serif CJK SC", "Noto Serif SC", "Noto Sans CJK SC",
        "AR PL UMing CN", "WenQuanYi Zen Hei", "DejaVu Serif",
    ],
    "宋体": [
        "SimSun", "Noto Serif CJK SC", "Noto Serif SC", "Noto Sans CJK SC",
        "AR PL UMing CN", "WenQuanYi Zen Hei", "DejaVu Serif",
    ],
    "pingfang sc": [
        "PingFang SC", "Noto Sans CJK SC", "Noto Sans SC", "Microsoft YaHei",
        "WenQuanYi Micro Hei", "DejaVu Sans",
    ],
    "source han sans sc": [
        "Source Han Sans SC", "Noto Sans CJK SC", "Noto Sans SC", "Microsoft YaHei",
        "WenQuanYi Micro Hei", "DejaVu Sans",
    ],
}

DEFAULT_LATIN_FALLBACKS = [
    "Liberation Sans", "DejaVu Sans", "Carlito", "Noto Sans", "Arial", "Calibri",
]

DEFAULT_CJK_FALLBACKS = [
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "Droid Sans Fallback",
    "Noto Serif CJK SC", "SimSun",
]


# ---------------------------------------------------------------------------
# File I/O & Environment Detection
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
    """Safely check which optional Python packages are available without noisy imports."""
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
                        "cjk", "han", "yahei", "simhei", "simsun", "song",
                        "hei", "kai", "fang", "wenquanyi", "pingfang",
                        "noto sans sc", "noto serif sc", "droid sans fallback",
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
    for ch in text or "":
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
    """Resolve preferred font family against installed fonts with metric fallback."""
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
                "cjk", "han", "yahei", "simhei", "simsun", "song",
                "hei", "pingfang", "wenquanyi", "sc", "tc", "雅黑", "黑体", "宋体",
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


# ---------------------------------------------------------------------------
# Visual Layout & Bilingual Speaking-Rate Pacing
# ---------------------------------------------------------------------------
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
    """Choose the largest readable font size in [min_pt, preferred_pt] that fits box."""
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


def strip_note_section_tags(notes_text: str) -> str:
    """Strip structural headers like [Transition], [Timing & Cue] before timing spoken script."""
    cleaned = re.sub(
        r"\[(?:Transition|Talking Points|Jargon Translation|Timing & Cue|Conditions & Q&A|衔接过渡|讲解要点|术语解释|时间与停顿提示|条件与问答提示)\]",
        " ",
        notes_text or "",
        flags=re.IGNORECASE,
    )
    return cleaned


def count_spoken_units(text: str) -> Dict[str, int]:
    """Count CJK ideographs and Latin/numeric words separately for accurate bilingual pacing."""
    cleaned = strip_note_section_tags(text)
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff\u3400-\u4dbf]", cleaned))
    latin_words = len(re.findall(r"[A-Za-z0-9]+(?:[._%/-][A-Za-z0-9]+)*", cleaned))
    return {"cjk_chars": cjk_chars, "latin_words": latin_words}


def estimate_speaking_seconds(
    text: str,
    wpm: float = 135.0,
    cpm: float = 205.0,
    has_visual: bool = False,
    visual_pause_sec: float = 5.0,
) -> Dict[str, Any]:
    """Estimate natural academic delivery duration in seconds for EN/ZH/bilingual text."""
    units = count_spoken_units(text)
    wpm_safe = max(80.0, float(wpm))
    cpm_safe = max(120.0, float(cpm))
    sec_latin = (units["latin_words"] / wpm_safe) * 60.0
    sec_cjk = (units["cjk_chars"] / cpm_safe) * 60.0
    pause = visual_pause_sec if (has_visual and (units["latin_words"] + units["cjk_chars"] > 0)) else 0.0
    total = sec_latin + sec_cjk + pause
    return {
        "cjk_chars": units["cjk_chars"],
        "latin_words": units["latin_words"],
        "speech_seconds": round(sec_latin + sec_cjk, 1),
        "visual_pause_seconds": round(pause, 1),
        "estimated_seconds": round(total, 1),
    }


def extract_spoken_script_from_notes(speaker_notes: Any) -> str:
    """Extract only the spoken portions of structured speaker_notes (excluding internal Q&A metadata)."""
    if isinstance(speaker_notes, str):
        # Exclude [Conditions & Q&A] and [Timing & Cue] lines if structured markers exist
        parts = re.split(
            r"\[(?:Timing & Cue|Conditions & Q&A|时间与停顿提示|条件与问答提示)\]",
            speaker_notes,
            maxsplit=1,
            flags=re.IGNORECASE,
        )
        return parts[0].strip()
    if isinstance(speaker_notes, dict):
        chunks: List[str] = []
        tr = str(speaker_notes.get("opening_transition", "") or "").strip()
        if tr:
            chunks.append(tr)
        for tp in speaker_notes.get("talking_points", []) or []:
            if str(tp).strip():
                chunks.append(str(tp).strip())
        for jt in speaker_notes.get("jargon_translations", []) or []:
            if str(jt).strip():
                chunks.append(str(jt).strip())
        return "\n".join(chunks)
    return ""


def flatten_speaker_notes(speaker_notes: Any) -> str:
    """Format structured speaker_notes dict into clean presenter notes string."""
    if isinstance(speaker_notes, str):
        return speaker_notes.strip()
    if not isinstance(speaker_notes, dict):
        return ""
    lines: List[str] = []
    tr = str(speaker_notes.get("opening_transition", "") or "").strip()
    if tr:
        lines.append(f"[Transition] {tr}")
    tps = [str(x).strip() for x in (speaker_notes.get("talking_points") or []) if str(x).strip()]
    if tps:
        lines.append("[Talking Points]")
        for tp in tps:
            lines.append(f"- {tp}")
    jts = [str(x).strip() for x in (speaker_notes.get("jargon_translations") or []) if str(x).strip()]
    if jts:
        lines.append("[Jargon Translation]")
        for jt in jts:
            lines.append(f"- {jt}")
    tc = str(speaker_notes.get("timing_and_emphasis_cue", "") or "").strip()
    if tc:
        lines.append(f"[Timing & Cue] {tc}")
    qa = str(speaker_notes.get("conditions_and_qa", "") or "").strip()
    if qa:
        lines.append(f"[Conditions & Q&A] {qa}")
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Citations, Whole-Word Numeric+Unit, Acronyms, Generic Headings, Overclaims
# ---------------------------------------------------------------------------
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
    r"μg/mL|ug/mL|μg/L|ug/L|mg/mL|mg/L|ng/mL|deg\s*C|degC|"
    r"TFLOPs|GFLOPs|FLOPs|params|days|-fold|fold|mmol|μmol|umol|msec|mins|hrs|min|sec|fps|FPS|"
    r"kPa|MPa|GPa|Pa|Torr|bar|atm|meV|keV|MeV|GeV|eV|GHz|MHz|kHz|Hz|bps|pp|"
    r"ms|μs|us|ns|ps|fs|nm|μm|um|mm|cm|km|mg|kg|μg|ug|ng|mol|mM|μM|uM|"
    r"kJ|MJ|mW|kW|mV|μV|uV|mA|ohm|KB|MB|GB|TB|S/cm|F/g|°C|℃|%|Å|Ω|×|倍|"
    r"hr|d|h|s|m|g|M|K|J|W|V|A|x"
)

NUMERIC_METRIC_PATTERN = re.compile(
    r"(?<![A-Za-z0-9_.-])"
    r"(?P<sign>[+\-−–])?"
    r"(?P<num>\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
    r"(?:\s*[×xX]\s*10\^?\{?(?P<pow10>[+\-−]?\d+)\}?|(?P<exp>[eE][+\-]?\d+))?"
    r"(?:\s*(?:±|\+/-)\s*(?P<err>\d+(?:\.\d+)?))?"
    r"(?:\s*(?P<unit>" + _UNIT_ALT + r")(?![A-Za-z_]))?",
    re.UNICODE,
)


UNIT_CANONICAL_MAP: Dict[str, str] = {
    "×": "x",
    "倍": "x",
    "fold": "x",
    "-fold": "x",
    "℃": "°C",
    "degC": "°C",
    "deg C": "°C",
    "um": "μm",
    "us": "μs",
    "msec": "ms",
    "sec": "s",
    "mins": "min",
    "uv": "μV",
    "uV": "μV",
    "uM": "μM",
    "ug": "μg",
    "ug/mL": "μg/mL",
    "ug/L": "μg/L",
    "umol": "μmol",
    "mA/cm2": "mA/cm²",
    "mA cm-2": "mA/cm²",
    "mA cm⁻²": "mA/cm²",
    "hr": "h",
    "hrs": "h",
    "FPS": "fps",
}

UNIT_SCALE_FAMILIES: Dict[str, str] = {
    "fs": "time", "ps": "time", "ns": "time", "μs": "time", "ms": "time", "s": "time", "min": "time", "h": "time", "d": "time",
    "nm": "length", "μm": "length", "mm": "length", "cm": "length", "m": "length", "km": "length",
    "ng": "mass", "μg": "mass", "mg": "mass", "g": "mass", "kg": "mass",
    "μV": "voltage", "mV": "voltage", "V": "voltage",
    "mA": "current", "A": "current",
    "mW": "power", "W": "power", "kW": "power",
    "meV": "energy", "eV": "energy", "keV": "energy", "MeV": "energy", "GeV": "energy",
    "Pa": "pressure", "kPa": "pressure", "MPa": "pressure", "GPa": "pressure",
    "Hz": "freq", "kHz": "freq", "MHz": "freq", "GHz": "freq",
    "KB": "bytes", "MB": "bytes", "GB": "bytes", "TB": "bytes",
    "ng/mL": "conc", "μg/mL": "conc", "mg/mL": "conc",
}


def check_numeric_claim_grounding(
    nc: Dict[str, str],
    source_numeric_pairs: Set[Tuple[str, str]],
    source_raw_numbers: Set[str],
    source_floats_by_unit: Optional[Dict[str, List[float]]] = None,
) -> Tuple[str, Optional[str]]:
    """Classify a numeric claim as 'exact', 'derived_from_source', 'unit_scale_mismatch', or 'unverified'."""
    num = nc["abs_number"]
    signed = nc["number"]
    unit = nc["unit"]

    # 1. Exact match (same number + same canonical unit, or unitless exact number)
    if unit:
        if (num, unit) in source_numeric_pairs or (signed, unit) in source_numeric_pairs:
            return "exact", None
    else:
        if num in source_raw_numbers or signed in source_raw_numbers:
            return "exact", None

    # 2. Check for explicit unit-scale mismatch (e.g. 3.2 s when source has 3.2 ms)
    if unit and unit in UNIT_SCALE_FAMILIES:
        fam = UNIT_SCALE_FAMILIES[unit]
        for (s_num, s_unit) in source_numeric_pairs:
            if s_num in (num, signed) and s_unit != unit and UNIT_SCALE_FAMILIES.get(s_unit) == fam:
                return "unit_scale_mismatch", f"'{nc['raw']}' uses unit '{unit}', while source reports '{s_num} {s_unit}'"

    # 3. Check if legitimately derived arithmetic delta or ratio (e.g. +4.1 pp = 94.5% - 90.4%, or 1.5x = 4.2x / 2.8x)
    if source_floats_by_unit and unit in ("pp", "%", "x"):
        try:
            val = abs(float(num))
            # For pp / %, check pairwise differences among source '%' values
            if unit in ("pp", "%"):
                pct_vals = source_floats_by_unit.get("%", [])
                for i in range(len(pct_vals)):
                    for j in range(i + 1, len(pct_vals)):
                        if abs(abs(pct_vals[i] - pct_vals[j]) - val) <= 0.12:
                            return "derived_from_source", None
                # Also allow exact complement (100 - a) if a is in source (e.g. 100 - 86.2 = 13.8%)
                for a in pct_vals:
                    if abs((100.0 - a) - val) <= 0.12:
                        return "derived_from_source", None
            # For x / fold ratios, check pairwise ratios among source 'x' or '%' or unitless values
            if unit == "x":
                for pool_u in ("x", "%", "ms", "s"):
                    pool = source_floats_by_unit.get(pool_u, [])
                    for i in range(len(pool)):
                        for j in range(len(pool)):
                            if i != j and pool[j] > 1e-6:
                                if abs((pool[i] / pool[j]) - val) <= 0.08:
                                    return "derived_from_source", None
        except ValueError:
            pass

    return "unverified", f"'{nc['raw']}' not matched verbatim in source materials"


def normalize_unit(unit: str) -> str:
    """Normalize exact equivalent unit spellings (e.g. 倍/×/fold -> x, ℃ -> °C) without collapsing unit scales."""
    u = re.sub(r"\s+", " ", (unit or "").strip())
    return UNIT_CANONICAL_MAP.get(u, u)


def normalize_number_token(raw_num: str) -> str:
    return raw_num.replace(",", "").replace("−", "-").replace("–", "-").strip()


def extract_numeric_claims(text: str) -> List[Dict[str, str]]:
    """Extract candidate quantitative measurements (numbers with decimals, %, error bars, or units)."""
    results: List[Dict[str, str]] = []
    if not text:
        return results
    masked = re.sub(
        r"(?:\b(?:Fig(?:ure)?s?|Tab(?:le)?s?|Eq(?:uation)?s?|Sec(?:tion)?|Page|Slide|Ref|Backup|QA|pp?)\.?\s*[SBA]?\d+(?:\.\d+)?[a-zA-Z]?|"
        r"(?:图|表|公式|第|备用页|页)\s*\d+(?:\.\d+)?[页节章条]?|"
        r"\[\d+(?:\s*[-–,]\s*\d+)*\]|"
        r"\b[SB]\d+\b)",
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

        # Exclude likely years with trailing 's' (e.g. 1990s)
        if not is_decimal and not has_sci and unit == "s" and len(num) == 4 and num.startswith(("19", "20")):
            continue

        # Exclude speaker-timing cues like 45s / 60s / 5 min when clearly standalone metadata?
        # Keep them when in slide text so real timing units like 3.2 s vs 3.2 ms ARE checked!
        norm_num = normalize_number_token(sign + num)
        norm_unit = normalize_unit(unit)
        results.append(
            {
                "raw": raw_clean,
                "number": norm_num,
                "abs_number": normalize_number_token(num),
                "unit": norm_unit,
                "raw_unit": unit,
                "error_bar": err,
                "exponent": pow10 or exp,
            }
        )
    return results


COMMON_UNIVERSAL_ACRONYMS: Set[str] = {
    "AI", "ML", "DNA", "RNA", "CPU", "GPU", "PDF", "PPT", "PPTX", "PNG", "URL",
    "API", "JSON", "CSV", "HTML", "HTTP", "HTTPS", "RGB", "RGBD", "PHD", "QA",
    "US", "USA", "UK", "EU", "UN", "WHO", "FDA", "NASA", "MIT", "IEEE", "ACM",
    "SI", "UI", "UX", "ID", "OK", "VS", "NO", "OR", "IN", "ON", "TO", "BY",
    "AT", "AS", "IS", "IT", "OF", "IF", "WE", "AN", "AM", "PM", "AD", "BC",
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII", "DOI", "ISSN",
    "ISBN", "ARXIV", "CVPR", "ICML", "NEURIPS", "ICLR", "AAAI", "ACL", "EMNLP",
    "NATURE", "SCIENCE", "CELL", "PNAS", "ET", "AL", "EQ", "FIG", "TAB", "SEC",
    "MAX", "MIN", "AVG", "STD", "SD", "SE", "CI", "IQR", "MSE", "MAE",
    "KB", "MB", "GB", "TB", "HZ", "KHZ", "MHZ", "GHZ", "KV", "MV", "MA", "KW", "MW",
}

ACRONYM_PATTERN = re.compile(r"\b([A-Z]{2,}[0-9]*(?:-[A-Z0-9]+)?)\b")


def extract_acronyms(text: str) -> List[str]:
    """Extract likely domain-specific uppercase acronyms (excluding universal/unit abbreviations)."""
    found: List[str] = []
    seen: Set[str] = set()
    for m in ACRONYM_PATTERN.finditer(text or ""):
        tok = m.group(1)
        if tok in COMMON_UNIVERSAL_ACRONYMS:
            continue
        if len(tok) < 2 or len(tok) > 12:
            continue
        # Skip pure slide IDs like S1, B2
        if re.match(r"^[SB]\d+$", tok):
            continue
        if tok not in seen:
            seen.add(tok)
            found.append(tok)
    return found


def find_inline_defined_acronyms(text: str) -> Set[str]:
    """Detect acronyms explicitly expanded inline, e.g. 'oxygen evolution reaction (OER)' or 'OER (oxygen...)'."""
    defined: Set[str] = set()
    if not text:
        return defined
    # Pattern 1: "... (ACR)" or "...（ACR）"
    for m in re.finditer(r"[A-Za-z\u4e00-\u9fff][A-Za-z0-9\s\-\u4e00-\u9fff]{3,80}[\(\（]\s*([A-Z]{2,10}[0-9]*)\s*[\)\）]", text):
        defined.add(m.group(1))
    # Pattern 2: "ACR (full explanation)" or "ACR: full explanation" or "ACR = full explanation"
    for m in re.finditer(r"\b([A-Z]{2,10}[0-9]*)\s*(?:[\(\（][A-Za-z\u4e00-\u9fff][^)\）]{4,80}[\)\）]|[:：=]\s*[A-Za-z\u4e00-\u9fff]{3,})", text):
        defined.add(m.group(1))
    return defined


GENERIC_HEADINGS: Set[str] = {
    "introduction", "background", "motivation", "related work", "method", "methods",
    "methodology", "approach", "experiments", "experimental setup", "results",
    "main results", "evaluation", "ablation", "ablation study", "discussion",
    "limitations", "conclusion", "conclusions", "summary", "future work", "overview",
    "references", "acknowledgements", "thank you", "q&a", "questions",
    "引言", "背景", "研究背景", "相关工作", "方法", "研究方法", "实验", "实验设置",
    "结果", "实验结果", "主要结果", "消融实验", "讨论", "局限性", "结论", "总结",
    "展望", "致谢", "谢谢", "参考文献", "目录", "大纲",
}


def is_generic_slide_heading(title: str) -> bool:
    """Return True if a content slide title is a bare generic paper section heading."""
    cleaned = re.sub(r"^\s*(?:\d+(?:\.\d+)*[.:、]?\s*)", "", (title or "").strip()).strip().lower()
    cleaned = re.sub(r"[\s:：\-—]+$", "", cleaned)
    return cleaned in GENERIC_HEADINGS


OVERCLAIM_PATTERNS = [
    re.compile(r"\b(?:proves?|definitively\s+proves?|guarantees?|universally\s+outperforms?|completely\s+solves?|always\s+outperforms?|best\s+possible|eliminates?\s+all|100%\s+accurate|zero\s+error)\b", re.IGNORECASE),
    re.compile(r"(?:彻底解决|完全证明|绝对最优|全面超越|普遍适用|零误差|百分之百准确|完美解决|无可匹敌)"),
]


def detect_overclaim_phrases(text: str) -> List[str]:
    """Return any strong absolute/universal claim phrases found in text."""
    hits: List[str] = []
    for pat in OVERCLAIM_PATTERNS:
        for m in pat.finditer(text or ""):
            val = m.group(0).strip()
            if val not in hits:
                hits.append(val)
    return hits


# ---------------------------------------------------------------------------
# Color & Lexical Overlap Utilities
# ---------------------------------------------------------------------------
def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = (hex_color or "").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return (30, 41, 59)
    try:
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    except ValueError:
        return (30, 41, 59)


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


# ---------------------------------------------------------------------------
# Tolerant Talk-Plan Shorthand Normalization (Reduces Harness Friction)
# ---------------------------------------------------------------------------
def _infer_audience_key(raw_aud: str) -> str:
    s = (raw_aud or "").strip().lower()
    if s in AUDIENCE_PROFILES:
        return s
    if any(k in s for k in ("interdisciplin", "cross-disciplin", "general", "broad", "non-specialist", "跨学科", "科普", "大众")):
        return "interdisciplinary"
    if any(k in s for k in ("defense", "thesis", "committee", "dissertation", "答辩", "学位")):
        return "defense_committee"
    if any(k in s for k in ("grant", "panel", "reviewer", "funding", "评审", "基金")):
        return "grant_or_panel_reviewers"
    if any(k in s for k in ("group", "lab", "weekly", "internal", "组会", "课题组")):
        return "lab_group_meeting"
    if any(k in s for k in ("industry", "partner", "engineer", "product", "stakeholder", "企业", "产业", "合作")):
        return "industry_or_collaborators"
    return "specialist_peers"


def _normalize_speaker_notes_obj(raw_notes: Any) -> Dict[str, Any]:
    if isinstance(raw_notes, dict):
        tr = str(raw_notes.get("opening_transition") or raw_notes.get("transition") or "").strip()
        tps_raw = raw_notes.get("talking_points") or raw_notes.get("points") or raw_notes.get("script") or []
        if isinstance(tps_raw, str):
            tps = [ln.strip("- •\t ") for ln in tps_raw.splitlines() if ln.strip()]
        else:
            tps = [str(x).strip() for x in tps_raw if str(x).strip()]
        jts_raw = raw_notes.get("jargon_translations") or raw_notes.get("jargon") or []
        if isinstance(jts_raw, str):
            jts = [jts_raw.strip()] if jts_raw.strip() else []
        else:
            jts = [str(x).strip() for x in jts_raw if str(x).strip()]
        tc = str(raw_notes.get("timing_and_emphasis_cue") or raw_notes.get("timing_cue") or "").strip()
        qa = str(raw_notes.get("conditions_and_qa") or raw_notes.get("qa_cue") or raw_notes.get("caveats") or "").strip()
        if not tr and tps:
            tr = tps[0]
            tps = tps[1:] if len(tps) > 1 else tps
        if not qa:
            qa = "Grounded in listed source locators; verify scope conditions if questioned."
        return {
            "opening_transition": tr,
            "talking_points": tps,
            "jargon_translations": jts,
            "timing_and_emphasis_cue": tc,
            "conditions_and_qa": qa,
        }
    if isinstance(raw_notes, str) and raw_notes.strip():
        txt = raw_notes.strip()
        # Split sentences or lines into opening_transition + talking_points
        parts = [p.strip("- •\t ") for p in re.split(r"\n+", txt) if p.strip()]
        if len(parts) == 1:
            sents = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", parts[0]) if s.strip()]
            tr = sents[0] if sents else parts[0]
            tps = sents[1:] if len(sents) > 1 else [parts[0]]
        else:
            tr = parts[0]
            tps = parts[1:]
        return {
            "opening_transition": tr,
            "talking_points": tps,
            "jargon_translations": [],
            "timing_and_emphasis_cue": "",
            "conditions_and_qa": "Grounded in slide source locators; stay within paper scope if questioned.",
        }
    return {
        "opening_transition": "",
        "talking_points": [],
        "jargon_translations": [],
        "timing_and_emphasis_cue": "",
        "conditions_and_qa": "",
    }


def normalize_talk_plan(raw_plan: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize shorthand / alias keys into canonical talk_plan v2.0 structure without mutating caller."""
    import copy

    p = copy.deepcopy(raw_plan or {})
    p.setdefault("schema_version", "2.0")
    p["case_id"] = str(p.get("case_id") or p.get("id") or "academic_talk_case")

    if "mode" not in p:
        p["mode"] = "edit" if p.get("edit_operations") else "create"

    # Goal contract shorthand
    if "goal_contract" not in p or not isinstance(p.get("goal_contract"), dict):
        goal_str = str(p.get("goal") or p.get("presentation_goal") or p.get("objective") or "Deliver an evidence-grounded academic presentation tailored to the target audience and duration.")
        talk_type = str(p.get("talk_type") or p.get("scenario") or "conference_talk")
        valid_types = {"lightning_pitch", "conference_talk", "lab_group_meeting", "thesis_defense", "grant_or_panel_review", "collaborator_alignment"}
        if talk_type not in valid_types:
            talk_type = "conference_talk"
        p["goal_contract"] = {
            "talk_type": talk_type,
            "primary_objective": goal_str,
            "checkable_outcomes": [goal_str],
            "claim_strength_ceiling": "direct_experimental",
        }
    else:
        gc = p["goal_contract"]
        gc.setdefault("talk_type", "conference_talk")
        gc.setdefault("primary_objective", str(p.get("goal") or "Deliver an evidence-grounded academic presentation."))
        if not gc.get("checkable_outcomes"):
            gc["checkable_outcomes"] = [gc["primary_objective"]]

    # Audience profile shorthand
    if "audience_profile" not in p or not isinstance(p.get("audience_profile"), dict):
        aud_raw = str(p.get("audience") or p.get("target_audience") or p.get("audience_type") or "specialist_peers")
        aud_key = _infer_audience_key(aud_raw)
        cfg = AUDIENCE_PROFILES[aud_key]
        p["audience_profile"] = {
            "audience_type": aud_key,
            "prior_knowledge": aud_raw,
            "key_concerns": ["Scientific rigor", "Evidence grounding", "Clear scope boundaries"],
            "jargon_policy": cfg["default_jargon_policy"],
            "defined_acronyms": dict(p.get("defined_acronyms") or {}),
        }
    else:
        ap = p["audience_profile"]
        ap["audience_type"] = _infer_audience_key(str(ap.get("audience_type") or ap.get("audience") or "specialist_peers"))
        ap.setdefault("prior_knowledge", AUDIENCE_PROFILES[ap["audience_type"]]["label"])
        if not ap.get("key_concerns"):
            ap["key_concerns"] = ["Scientific rigor and evidence strength"]
        ap.setdefault("jargon_policy", AUDIENCE_PROFILES[ap["audience_type"]]["default_jargon_policy"])
        ap.setdefault("defined_acronyms", {})

    # Time budget shorthand
    constraints = p.get("constraints") if isinstance(p.get("constraints"), dict) else {}
    tb = p.get("time_budget") if isinstance(p.get("time_budget"), dict) else {}
    main_min = tb.get("main_talk_minutes") or tb.get("duration_minutes") or p.get("duration_minutes") or constraints.get("duration_minutes") or 10.0
    qa_min = tb.get("qa_buffer_minutes") if tb.get("qa_buffer_minutes") is not None else (p.get("qa_minutes") or constraints.get("qa_minutes") or 0.0)
    tot_min = tb.get("total_duration_minutes") or (float(main_min) + float(qa_min))
    tb["main_talk_minutes"] = float(main_min)
    tb["qa_buffer_minutes"] = float(qa_min)
    tb["total_duration_minutes"] = float(tot_min)
    if "max_main_slides" not in tb and (p.get("max_slides") or constraints.get("max_slides")):
        tb["max_main_slides"] = int(p.get("max_slides") or constraints.get("max_slides"))
    if "min_main_slides" not in tb and (p.get("min_slides") or constraints.get("min_slides")):
        tb["min_main_slides"] = int(p.get("min_slides") or constraints.get("min_slides"))
    tb.setdefault("include_backup_in_pptx", True)
    tb.setdefault("speaking_rate_wpm", 135)
    tb.setdefault("speaking_rate_cpm", 205)
    p["time_budget"] = tb

    # Triage log aliases
    if "triage_log" not in p:
        p["triage_log"] = list(p.get("triage") or p.get("content_triage") or p.get("triage_decisions") or [])
    norm_triage: List[Dict[str, Any]] = []
    for idx, t in enumerate(p.get("triage_log") or [], start=1):
        if not isinstance(t, dict):
            continue
        item = dict(t)
        item.setdefault("item_id", f"T{idx}")
        item.setdefault("source_unit", str(item.get("unit") or item.get("item") or f"Source item {idx}"))
        item.setdefault("unit_type", "other")
        item.setdefault("source_locator", str(item.get("locator") or item.get("source") or "source"))
        dec = str(item.get("decision") or item.get("action") or "keep_main").lower()
        dec_map = {"keep": "keep_main", "main": "keep_main", "backup": "move_to_backup", "appendix": "move_to_backup", "merge": "merge_into_slide", "drop": "cut", "remove": "cut"}
        item["decision"] = dec_map.get(dec, dec)
        if "target_slide_id" not in item:
            item["target_slide_id"] = item.get("target") or item.get("slide_id")
        item.setdefault("rationale", str(item.get("reason") or "Aligned with audience and duration constraints."))
        norm_triage.append(item)
    p["triage_log"] = norm_triage

    # Slides shorthand normalization
    raw_slides = list(p.get("slides") or [])
    norm_slides: List[Dict[str, Any]] = []
    default_sec = round((float(tb["main_talk_minutes"]) * 60.0) / max(1, len(raw_slides)), 1)
    for idx, sl in enumerate(raw_slides, start=1):
        if not isinstance(sl, dict):
            continue
        s = dict(sl)
        s["slide_id"] = str(s.get("slide_id") or s.get("id") or f"S{idx}")
        role = str(s.get("slide_role") or s.get("role") or "main").lower()
        if role not in ("main", "backup_divider", "backup"):
            role = "backup" if "backup" in role else "main"
        s["slide_role"] = role
        layout = str(s.get("layout") or ("title" if idx == 1 else "bullets"))
        s["layout"] = layout
        beat = str(s.get("narrative_beat") or s.get("beat") or "")
        if not beat:
            if layout == "title" or idx == 1:
                beat = "title"
            elif role == "backup_divider":
                beat = "qa_divider"
            elif role == "backup":
                beat = "qa_backup"
            elif layout == "takeaways_limitations":
                beat = "limitations_impact"
            else:
                beat = "key_evidence"
        s["narrative_beat"] = beat
        s["title"] = str(s.get("title") or f"Slide {idx}")
        s["single_claim"] = str(s.get("single_claim") or s.get("claim") or s.get("takeaway") or s["title"])
        ev_str = str(s.get("evidence_strength") or "")
        if not ev_str:
            ev_str = "title_framing" if layout in ("title", "section_divider") else "direct_experimental"
        s["evidence_strength"] = ev_str
        alloc = s.get("allocated_seconds")
        if alloc is None:
            alloc = s.get("duration_seconds") if s.get("duration_seconds") is not None else s.get("seconds")
        s["allocated_seconds"] = float(alloc) if alloc is not None else (0.0 if role == "backup_divider" else default_sec)

        # Normalize KPIs shorthand (kpis / metrics / stats)
        raw_kpis = s.get("kpis") if s.get("kpis") is not None else (s.get("metrics") or s.get("stats"))
        if isinstance(raw_kpis, list):
            nk = []
            for k in raw_kpis[:4]:
                if isinstance(k, dict) and (k.get("value") or k.get("label")):
                    nk.append(
                        {
                            "value": str(k.get("value") or "").strip(),
                            "label": str(k.get("label") or "").strip(),
                            "delta": str(k.get("delta") or k.get("sub") or "").strip(),
                        }
                    )
            if nk:
                s["kpis"] = nk

        # Normalize bullets shorthand (accepts strings or {lead/title, text/content})
        if "bullets" in s and isinstance(s["bullets"], list):
            nb = []
            for b in s["bullets"]:
                if isinstance(b, dict):
                    lead = str(b.get("lead") or b.get("title") or b.get("heading") or "").strip()
                    txt = str(b.get("text") or b.get("content") or b.get("detail") or "").strip()
                    nb.append({"lead": lead, "text": txt} if lead else txt)
                else:
                    nb.append(str(b))
            s["bullets"] = nb

        # Normalize speaker notes shorthand (accepts dict or plain string under speaker_notes/notes)
        raw_notes = s.get("speaker_notes") if s.get("speaker_notes") is not None else s.get("notes")
        s["speaker_notes"] = _normalize_speaker_notes_obj(raw_notes)

        # Normalize evidence list shorthand
        raw_ev = s.get("evidence") if s.get("evidence") is not None else (s.get("sources") or [])
        norm_ev = []
        for ev in raw_ev:
            if isinstance(ev, str):
                norm_ev.append({"label": ev[:40], "section": ev, "page": 1, "quote_or_value": ev})
            elif isinstance(ev, dict):
                e = dict(ev)
                e.setdefault("label", str(e.get("ref") or e.get("figure_or_table") or e.get("section") or "Source"))
                e.setdefault("section", str(e.get("locator") or e.get("label") or "Main Text"))
                e.setdefault("page", 1)
                e.setdefault("quote_or_value", str(e.get("value") or e.get("quote") or e.get("claim") or e["label"]))
                e.setdefault("attribution", "this_paper")
                norm_ev.append(e)
        s["evidence"] = norm_ev
        norm_slides.append(s)
    p["slides"] = norm_slides

    # Q&A preparation aliases
    if "qa_preparation" not in p:
        p["qa_preparation"] = list(p.get("qa_bank") or p.get("qa") or p.get("qa_prep") or [])
    norm_qa: List[Dict[str, Any]] = []
    valid_cats = {"mechanism_or_assumptions", "data_or_statistics", "baselines_or_controls", "limitations_or_scope", "impact_or_deployment"}
    for idx, q in enumerate(p.get("qa_preparation") or [], start=1):
        if not isinstance(q, dict):
            continue
        qi = dict(q)
        qi.setdefault("qa_id", f"QA{idx}")
        cat = str(qi.get("category") or qi.get("axis") or "mechanism_or_assumptions")
        if cat not in valid_cats:
            cat = "limitations_or_scope" if "limit" in cat.lower() else "mechanism_or_assumptions"
        qi["category"] = cat
        qi.setdefault("question", str(qi.get("q") or f"Anticipated question {idx}"))
        ms = qi.get("linked_main_slides") or qi.get("main_slides") or qi.get("slides") or []
        if isinstance(ms, str):
            ms = [ms]
        qi["linked_main_slides"] = [str(x) for x in ms]
        if "linked_backup_slide" not in qi:
            qi["linked_backup_slide"] = qi.get("backup_slide")
        qi.setdefault("source_evidence", str(qi.get("evidence") or qi.get("source") or "Source paper"))
        qi.setdefault("verbal_answer", str(qi.get("answer") or qi.get("response") or ""))
        qi.setdefault("boundary_disclaimer", str(qi.get("boundary") or qi.get("disclaimer") or "Limited to experimental conditions evaluated in the source material."))
        norm_qa.append(qi)
    p["qa_preparation"] = norm_qa

    # Infer language if omitted
    if not p.get("language"):
        sample = json.dumps({"goal": p["goal_contract"], "slides": p["slides"]}, ensure_ascii=False)
        p["language"] = "zh" if contains_cjk(sample) else "en"

    p.setdefault("source_materials", [])
    p.setdefault("uncertainty", [])
    return p
