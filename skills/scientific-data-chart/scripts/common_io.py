#!/usr/bin/env python3
"""Shared I/O, font discovery, data loading, stats, SVG/PDF forensics, and spec normalization."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

SKILL_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = SKILL_ROOT / "assets"

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

# Exact two-tailed Student-t critical values for 95% CI (alpha = 0.05)
_T_CRIT_95: Dict[int, float] = {
    1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
    6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
    11: 2.2010, 12: 2.1788, 13: 2.1604, 14: 2.1448, 15: 2.1314,
    16: 2.1199, 17: 2.1098, 18: 2.1009, 19: 2.0930, 20: 2.0860,
    25: 2.0595, 30: 2.0423, 40: 2.0211, 60: 2.0003, 120: 1.9799,
}


def t_critical_95(df: int) -> float:
    """Return two-tailed 95% Student-t critical value for degrees of freedom."""
    if df <= 0:
        return 1.959964
    if df in _T_CRIT_95:
        return _T_CRIT_95[df]
    if df > 120:
        return 1.959964
    keys = sorted(_T_CRIT_95.keys())
    for lo, hi in zip(keys[:-1], keys[1:]):
        if lo < df < hi:
            frac = (df - lo) / (hi - lo)
            return _T_CRIT_95[lo] + frac * (_T_CRIT_95[hi] - _T_CRIT_95[lo])
    return 1.959964


def probe_libraries() -> Dict[str, Dict[str, Any]]:
    """Safely probe optional Python libraries without crashing on ABI mismatches."""
    status: Dict[str, Dict[str, Any]] = {}
    targets = [
        ("matplotlib", "matplotlib"),
        ("numpy", "numpy"),
        ("scipy", "scipy"),
        ("PIL", "PIL"),
        ("pymupdf", "pymupdf"),
        ("pypdf", "pypdf"),
        ("openpyxl", "openpyxl"),
        ("pptx", "pptx"),
        ("cairosvg", "cairosvg"),
    ]
    for label, mod_name in targets:
        try:
            mod = __import__(mod_name)
            status[label] = {
                "available": True,
                "version": str(getattr(mod, "__version__", "unknown")),
            }
        except Exception as exc:
            if label == "pymupdf":
                try:
                    mod = __import__("fitz")
                    status[label] = {
                        "available": True,
                        "version": str(getattr(mod, "__version__", "unknown")),
                    }
                    continue
                except Exception:
                    pass
            status[label] = {
                "available": False,
                "error": f"{type(exc).__name__}: {exc}",
            }
    return status


def load_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8-sig") as fh:
        return json.load(fh)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=2)
        fh.write("\n")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_presets() -> Dict[str, Any]:
    return load_json(ASSETS_DIR / "journal_presets.json")


def load_qa_rules() -> Dict[str, Any]:
    return load_json(ASSETS_DIR / "qa_checklist.json")


def has_cjk(obj: Any) -> bool:
    """Recursively check if any string inside a nested structure contains CJK characters."""
    if isinstance(obj, str):
        return bool(CJK_RE.search(obj))
    if isinstance(obj, dict):
        return any(has_cjk(k) or has_cjk(v) for k, v in obj.items())
    if isinstance(obj, (list, tuple, set)):
        return any(has_cjk(item) for item in obj)
    return False


def discover_fonts(preset_name: str = "nature", need_cjk: bool = False) -> Dict[str, Any]:
    """Discover actually installed Latin and CJK fonts via fc-list and matplotlib."""
    presets = load_presets()
    preset = presets["presets"].get(preset_name, presets["presets"]["nature"])
    installed: set[str] = set()
    sources: List[str] = []

    fc_list = shutil.which("fc-list")
    if fc_list:
        try:
            res = subprocess.run(
                [fc_list, ":", "family"],
                capture_output=True,
                text=True,
                timeout=8,
                check=False,
            )
            if res.returncode == 0:
                sources.append("fc-list")
                for line in res.stdout.splitlines():
                    for fam in line.split(","):
                        fam_clean = fam.strip()
                        if fam_clean:
                            installed.add(fam_clean)
        except Exception:
            pass

    try:
        import matplotlib.font_manager as fm  # type: ignore

        sources.append("matplotlib.font_manager")
        for f in fm.fontManager.ttflist:
            if getattr(f, "name", None):
                installed.add(str(f.name).strip())
    except Exception:
        pass

    installed_lower = {name.lower(): name for name in installed}

    def match_candidates(candidates: Iterable[str]) -> List[str]:
        matched: List[str] = []
        seen: set[str] = set()
        for cand in candidates:
            exact = installed_lower.get(cand.lower())
            if exact and exact not in seen:
                matched.append(exact)
                seen.add(exact)
                continue
            for low_name, orig_name in installed_lower.items():
                if cand.lower() in low_name and orig_name not in seen:
                    matched.append(orig_name)
                    seen.add(orig_name)
                    break
        return matched

    latin_candidates = list(preset.get("font_latin", [])) + [
        "Arial", "Helvetica", "Liberation Sans", "DejaVu Sans", "Calibri",
    ]
    cjk_candidates = list(preset.get("font_cjk", [])) + [
        "Noto Sans CJK SC", "Source Han Sans SC",
        "WenQuanYi Micro Hei", "WenQuanYi Zen Hei",
        "Microsoft YaHei", "SimHei", "DengXian", "PingFang SC",
        "Noto Sans SC", "Droid Sans Fallback", "SimSun", "AR PL UMing CN", "Noto Serif CJK SC",
    ]

    latin_found = match_candidates(latin_candidates)
    cjk_found = match_candidates(cjk_candidates)

    if not cjk_found:
        cjk_keywords = (
            "cjk", "han", "yahei", "simhei", "simsun", "dengxian",
            "wqy", "wenquanyi", "pingfang", "heiti", "songti", "kaiti", "fangsong",
        )
        for low_name, orig_name in sorted(installed_lower.items()):
            if any(k in low_name for k in cjk_keywords):
                cjk_found.append(orig_name)
                if len(cjk_found) >= 3:
                    break

    if need_cjk:
        stack = cjk_found + [f for f in latin_found if f not in cjk_found]
    else:
        stack = latin_found + [f for f in cjk_found if f not in latin_found]
    if "DejaVu Sans" not in stack:
        stack.append("DejaVu Sans")

    return {
        "sources": sources,
        "installed_count": len(installed),
        "need_cjk": need_cjk,
        "latin_resolved": latin_found[0] if latin_found else "DejaVu Sans",
        "cjk_resolved": cjk_found[0] if cjk_found else None,
        "cjk_available": bool(cjk_found),
        "font_stack": stack,
    }


def extract_header_unit(header: str) -> Dict[str, Optional[str]]:
    """Extract base metric name and measurement unit from a column header."""
    h = str(header or "").strip()
    patterns = [
        r"^(?P<base>.+?)\s*\((?P<unit>[^()]+)\)\s*$",
        r"^(?P<base>.+?)\s*\[(?P<unit>[^\[\]]+)\]\s*$",
        r"^(?P<base>.+?)\s*（(?P<unit>[^（）]+)）\s*$",
        r"^(?P<base>.+?)\s*/\s*(?P<unit>[A-Za-z%°μµΩ][A-Za-z0-9\-\^/·%°μµΩ\.\*]*)\s*$",
    ]
    for pat in patterns:
        m = re.match(pat, h)
        if m:
            unit = m.group("unit").strip()
            base = m.group("base").strip()
            if unit and len(unit) <= 32:
                return {"raw": h, "base": base, "unit": unit}
    return {"raw": h, "base": h, "unit": None}


def parse_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    s = str(val).strip()
    if not s or s.lower() in {"na", "n/a", "nan", "null", "none", "-", "--", "nd", "n.d."}:
        return None
    s_clean = s.replace(",", "").replace("−", "-")
    try:
        f = float(s_clean)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except ValueError:
        return None


def compute_stats(values: List[float]) -> Dict[str, Any]:
    """Compute exact pure-Python descriptive statistics for a numeric list."""
    clean = [float(v) for v in values if v is not None and not math.isnan(v) and not math.isinf(v)]
    n = len(clean)
    if n == 0:
        return {
            "n": 0, "mean": None, "sd": None, "sem": None, "ci95": None,
            "median": None, "q1": None, "q3": None, "iqr": None, "min": None, "max": None,
        }
    mean_v = sum(clean) / n
    if n >= 2:
        var_v = sum((x - mean_v) ** 2 for x in clean) / (n - 1)
        sd_v = math.sqrt(max(var_v, 0.0))
        sem_v = sd_v / math.sqrt(n)
        ci95_v = t_critical_95(n - 1) * sem_v
    else:
        sd_v = 0.0
        sem_v = 0.0
        ci95_v = 0.0
    sorted_v = sorted(clean)
    med = statistics.median(sorted_v)

    def _percentile(arr: List[float], p: float) -> float:
        if len(arr) == 1:
            return arr[0]
        k = (len(arr) - 1) * p
        f_idx = math.floor(k)
        c_idx = math.ceil(k)
        if f_idx == c_idx:
            return arr[int(k)]
        return arr[f_idx] + (k - f_idx) * (arr[c_idx] - arr[f_idx])

    q1 = _percentile(sorted_v, 0.25)
    q3 = _percentile(sorted_v, 0.75)
    return {
        "n": n,
        "mean": mean_v,
        "sd": sd_v,
        "sem": sem_v,
        "ci95": ci95_v,
        "median": med,
        "q1": q1,
        "q3": q3,
        "iqr": q3 - q1,
        "min": sorted_v[0],
        "max": sorted_v[-1],
    }


def compute_ols(xs: List[float], ys: List[float]) -> Optional[Dict[str, float]]:
    """Compute exact pure-Python OLS linear regression and parity error metrics."""
    pairs = [(float(x), float(y)) for x, y in zip(xs, ys) if parse_float(x) is not None and parse_float(y) is not None]
    n = len(pairs)
    if n < 2:
        return None
    x_arr = [p[0] for p in pairs]
    y_arr = [p[1] for p in pairs]
    mx = sum(x_arr) / n
    my = sum(y_arr) / n
    sxx = sum((x - mx) ** 2 for x in x_arr)
    syy = sum((y - my) ** 2 for y in y_arr)
    sxy = sum((x - mx) * (y - my) for x, y in pairs)
    if sxx <= 0:
        return None
    slope = sxy / sxx
    intercept = my - slope * mx
    r = sxy / math.sqrt(sxx * syy) if syy > 0 else 0.0
    r2 = r * r
    preds = [slope * x + intercept for x in x_arr]
    fit_rmse = math.sqrt(sum((y - p) ** 2 for y, p in zip(y_arr, preds)) / n)
    fit_mae = sum(abs(y - p) for y, p in zip(y_arr, preds)) / n
    parity_rmse = math.sqrt(sum((y - x) ** 2 for x, y in pairs) / n)
    parity_mae = sum(abs(y - x) for x, y in pairs) / n
    return {
        "n": n,
        "slope": slope,
        "intercept": intercept,
        "r": r,
        "r2": r2,
        "fit_rmse": fit_rmse,
        "fit_mae": fit_mae,
        "parity_rmse": parity_rmse,
        "parity_mae": parity_mae,
    }


def _read_text_auto_encoding(path: Path) -> Tuple[str, str]:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8-replace"


def _col_letters_to_idx(ref: str) -> int:
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(idx - 1, 0)


def _read_xlsx_stdlib(path: Path, sheet: Optional[str] = None) -> Tuple[List[str], List[Dict[str, Any]], List[str]]:
    """Pure-stdlib XLSX reader supporting sharedStrings, inlineStr, and multi-sheet books."""
    ns_main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ns_rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    with zipfile.ZipFile(path, "r") as zf:
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall(f"{{{ns_main}}}si"):
                texts = [t.text or "" for t in si.iter(f"{{{ns_main}}}t")]
                shared_strings.append("".join(texts))

        sheet_names: List[str] = []
        sheet_targets: Dict[str, str] = {}
        if "xl/workbook.xml" in zf.namelist() and "xl/_rels/workbook.xml.rels" in zf.namelist():
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rel_map = {el.attrib.get("Id", ""): el.attrib.get("Target", "") for el in rels_root}
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            for sh in wb_root.findall(f".//{{{ns_main}}}sheet"):
                name = sh.attrib.get("name", "Sheet1")
                rid = sh.attrib.get(f"{{{ns_rel}}}id", "")
                tgt = rel_map.get(rid, "")
                if tgt and not tgt.startswith("xl/"):
                    tgt = "xl/" + tgt.lstrip("/")
                sheet_names.append(name)
                sheet_targets[name] = tgt

        target_path = None
        if sheet and sheet in sheet_targets:
            target_path = sheet_targets[sheet]
        elif sheet_names:
            target_path = sheet_targets[sheet_names[0]]
        else:
            candidates = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            target_path = candidates[0] if candidates else None

        if not target_path or target_path not in zf.namelist():
            return [], [], sheet_names

        sh_root = ET.fromstring(zf.read(target_path))
        matrix: List[List[str]] = []
        for row_el in sh_root.findall(f".//{{{ns_main}}}row"):
            row_vals: Dict[int, str] = {}
            max_col = -1
            for c_el in row_el.findall(f"{{{ns_main}}}c"):
                ref = c_el.attrib.get("r", "")
                c_idx = _col_letters_to_idx(ref) if ref else (max_col + 1)
                max_col = max(max_col, c_idx)
                c_type = c_el.attrib.get("t", "")
                val = ""
                if c_type == "s":
                    v_el = c_el.find(f"{{{ns_main}}}v")
                    if v_el is not None and v_el.text is not None:
                        s_i = int(v_el.text)
                        val = shared_strings[s_i] if 0 <= s_i < len(shared_strings) else ""
                elif c_type == "inlineStr":
                    val = "".join(t.text or "" for t in c_el.iter(f"{{{ns_main}}}t"))
                else:
                    v_el = c_el.find(f"{{{ns_main}}}v")
                    val = v_el.text if (v_el is not None and v_el.text is not None) else ""
                row_vals[c_idx] = val.strip()
            if max_col >= 0:
                arr = [row_vals.get(i, "") for i in range(max_col + 1)]
                if any(cell != "" for cell in arr):
                    matrix.append(arr)

        if not matrix:
            return [], [], sheet_names
        headers = [h if h else f"col_{i+1}" for i, h in enumerate(matrix[0])]
        rows: List[Dict[str, Any]] = []
        for r_idx, r_vals in enumerate(matrix[1:], start=2):
            rec: Dict[str, Any] = {"_row_index": r_idx}
            for i, col in enumerate(headers):
                rec[col] = r_vals[i] if i < len(r_vals) else ""
            rows.append(rec)
        return headers, rows, sheet_names


def _read_markdown_tables(text: str) -> Tuple[List[str], List[Dict[str, Any]]]:
    lines = text.splitlines()
    for i in range(len(lines) - 1):
        if "|" in lines[i] and re.match(r"^\s*\|?[\s:\-\|]+\|?\s*$", lines[i + 1]) and "-" in lines[i + 1]:
            headers = [c.strip() for c in lines[i].strip().strip("|").split("|")]
            if len(headers) < 2:
                continue
            rows: List[Dict[str, Any]] = []
            j = i + 2
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                rec: Dict[str, Any] = {"_row_index": j + 1}
                for idx, h in enumerate(headers):
                    rec[h] = cells[idx] if idx < len(cells) else ""
                rows.append(rec)
                j += 1
            if rows:
                return headers, rows
    return [], []


def load_table(path: Path, sheet: Optional[str] = None) -> Dict[str, Any]:
    """Load CSV, TSV, JSON, XLSX, or Markdown table with full provenance and schema stats."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Source data file not found: {path}")
    ext = path.suffix.lower()
    file_hash = sha256_file(path)
    headers: List[str] = []
    rows: List[Dict[str, Any]] = []
    extra_meta: Dict[str, Any] = {}

    if ext in {".csv", ".tsv"}:
        text, enc = _read_text_auto_encoding(path)
        extra_meta["encoding"] = enc
        sample = "\n".join(text.splitlines()[:10])
        if ext == ".tsv":
            delim = "\t"
        else:
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
                delim = dialect.delimiter
            except Exception:
                delim = "\t" if "\t" in sample and "," not in sample else ","
        extra_meta["delimiter"] = delim
        reader = csv.reader(io.StringIO(text), delimiter=delim)
        raw_rows = [r for r in reader if any(cell.strip() for cell in r)]
        if raw_rows:
            headers = [c.strip() if c.strip() else f"col_{i+1}" for i, c in enumerate(raw_rows[0])]
            for r_idx, r_vals in enumerate(raw_rows[1:], start=2):
                rec: Dict[str, Any] = {"_row_index": r_idx}
                for i, col in enumerate(headers):
                    rec[col] = r_vals[i].strip() if i < len(r_vals) else ""
                rows.append(rec)

    elif ext == ".json":
        obj = load_json(path)
        if isinstance(obj, dict):
            for key in ("data", "rows", "records", "table", "items"):
                if isinstance(obj.get(key), list):
                    obj = obj[key]
                    break
        if isinstance(obj, list) and obj and isinstance(obj[0], dict):
            seen_cols: List[str] = []
            for item in obj:
                for k in item.keys():
                    if k not in seen_cols:
                        seen_cols.append(str(k))
            headers = seen_cols
            for idx, item in enumerate(obj, start=1):
                rec = {"_row_index": idx}
                for col in headers:
                    rec[col] = item.get(col, "")
                rows.append(rec)
        elif isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
            headers = [str(k) for k in obj.keys()]
            max_len = max((len(v) for v in obj.values()), default=0)
            for idx in range(max_len):
                rec = {"_row_index": idx + 1}
                for col in headers:
                    arr = obj[col]
                    rec[col] = arr[idx] if idx < len(arr) else ""
                rows.append(rec)

    elif ext == ".xlsx":
        try:
            import openpyxl  # type: ignore

            wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
            extra_meta["sheets"] = list(wb.sheetnames)
            ws = wb[sheet] if (sheet and sheet in wb.sheetnames) else wb.active
            extra_meta["active_sheet"] = ws.title
            raw_rows = []
            for r in ws.iter_rows(values_only=True):
                if any(v is not None and str(v).strip() != "" for v in r):
                    raw_rows.append(["" if v is None else str(v).strip() for v in r])
            wb.close()
            if raw_rows:
                headers = [c if c else f"col_{i+1}" for i, c in enumerate(raw_rows[0])]
                for r_idx, r_vals in enumerate(raw_rows[1:], start=2):
                    rec = {"_row_index": r_idx}
                    for i, col in enumerate(headers):
                        rec[col] = r_vals[i] if i < len(r_vals) else ""
                    rows.append(rec)
        except Exception:
            headers, rows, sheet_names = _read_xlsx_stdlib(path, sheet=sheet)
            extra_meta["sheets"] = sheet_names
            extra_meta["parser"] = "stdlib_zip_xml"

    elif ext in {".md", ".txt"}:
        text, enc = _read_text_auto_encoding(path)
        extra_meta["encoding"] = enc
        headers, rows = _read_markdown_tables(text)

    numeric_columns: List[str] = []
    categorical_columns: List[str] = []
    unit_hints: Dict[str, Dict[str, Optional[str]]] = {}
    missing_counts: Dict[str, int] = {}
    column_stats: Dict[str, Any] = {}

    for col in headers:
        unit_hints[col] = extract_header_unit(col)
        raw_vals = [r.get(col, "") for r in rows]
        non_empty = [v for v in raw_vals if v is not None and str(v).strip() != ""]
        missing_counts[col] = len(raw_vals) - len(non_empty)
        nums = [parse_float(v) for v in non_empty]
        valid_nums = [x for x in nums if x is not None]
        if non_empty and len(valid_nums) >= 0.7 * len(non_empty):
            numeric_columns.append(col)
            st = compute_stats(valid_nums)
            # Detect log-scale suitability (>2 orders of magnitude positive range)
            if st["min"] is not None and st["max"] is not None and st["min"] > 0 and (st["max"] / st["min"]) >= 100:
                st["log_scale_candidate"] = True
            else:
                st["log_scale_candidate"] = False
            column_stats[col] = st
        else:
            categorical_columns.append(col)
            uniq = []
            for v in non_empty:
                sv = str(v).strip()
                if sv not in uniq:
                    uniq.append(sv)
            column_stats[col] = {
                "unique_count": len(uniq),
                "unique_values": uniq[:25],
            }

    # Per-group summary statistics for categorical columns (2..15 groups) x numeric columns
    grouped_stats: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for cat_c in categorical_columns[:3]:
        uvals = column_stats[cat_c].get("unique_values", [])
        if 2 <= column_stats[cat_c].get("unique_count", 0) <= 15 and numeric_columns:
            g_map: Dict[str, Dict[str, Any]] = {}
            for gv in uvals:
                sub_rows = [r for r in rows if str(r.get(cat_c, "")).strip() == gv]
                g_num: Dict[str, Any] = {}
                for nc in numeric_columns[:6]:
                    vals = [parse_float(r.get(nc)) for r in sub_rows]
                    clean_v = [v for v in vals if v is not None]
                    if clean_v:
                        st = compute_stats(clean_v)
                        g_num[nc] = {
                            k: (round(st[k], 6) if isinstance(st[k], float) else st[k])
                            for k in ("n", "mean", "sd", "sem", "median", "iqr", "min", "max")
                        }
                if g_num:
                    g_map[gv] = g_num
            if g_map:
                grouped_stats[cat_c] = g_map

    return {
        "source_path": str(path),
        "filename": path.name,
        "sha256": file_hash,
        "columns": headers,
        "numeric_columns": numeric_columns,
        "categorical_columns": categorical_columns,
        "unit_hints": unit_hints,
        "missing_counts": missing_counts,
        "column_stats": column_stats,
        "grouped_stats": grouped_stats,
        "row_count": len(rows),
        "rows": rows,
        "meta": extra_meta,
    }


def extract_pdf_content(path: Path, max_pages: int = 20) -> Dict[str, Any]:
    """Extract text and tables per page from a PDF using pymupdf, pypdf, or pdftotext."""
    path = Path(path)
    pages: List[Dict[str, Any]] = []
    tables: List[Dict[str, Any]] = []
    method = "none"
    error = None

    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
        doc = fitz.open(str(path))
        method = "pymupdf"
        for i in range(min(len(doc), max_pages)):
            pg = doc[i]
            pages.append({"page": i + 1, "text": pg.get_text("text")})
            try:
                finder = pg.find_tables()
                for ti, tab in enumerate(getattr(finder, "tables", []) or []):
                    extracted = tab.extract() or []
                    cleaned = [[("" if c is None else str(c).strip()) for c in row] for row in extracted if any(c is not None and str(c).strip() for c in row)]
                    if len(cleaned) >= 2:
                        tables.append({
                            "page": i + 1,
                            "table_index": ti + 1,
                            "row_count": len(cleaned) - 1,
                            "headers": cleaned[0],
                            "rows_preview": cleaned[1:12],
                        })
            except Exception:
                pass
        doc.close()
    except Exception as exc1:
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(str(path))
            method = "pypdf"
            for i in range(min(len(reader.pages), max_pages)):
                pages.append({"page": i + 1, "text": reader.pages[i].extract_text() or ""})
        except Exception as exc2:
            pdftotext = shutil.which("pdftotext")
            if pdftotext:
                res = subprocess.run([pdftotext, str(path), "-"], capture_output=True, text=True, timeout=20, check=False)
                if res.returncode == 0:
                    method = "pdftotext"
                    for i, chunk in enumerate(res.stdout.split("\f")[:max_pages], start=1):
                        if chunk.strip():
                            pages.append({"page": i, "text": chunk})
                else:
                    error = res.stderr.strip()
            else:
                error = f"pymupdf={exc1}; pypdf={exc2}"

    full_text = "\n".join(p["text"] for p in pages)
    return {
        "source_path": str(path),
        "filename": path.name,
        "sha256": sha256_file(path),
        "method": method,
        "page_count": len(pages),
        "pages": pages,
        "tables": tables,
        "char_count": len(full_text),
        "error": error,
    }


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def inspect_svg(path: Path) -> Dict[str, Any]:
    """Forensic DOM inspection of an external or generated SVG (layers, text, styles, shapes, colors, overlaps)."""
    path = Path(path)
    raw_text, _ = _read_text_auto_encoding(path)
    try:
        root = ET.fromstring(raw_text)
    except ET.ParseError as exc:
        return {
            "source_path": str(path),
            "valid_xml": False,
            "error": str(exc),
            "text_count": 0,
            "path_count": 0,
        }

    width = root.attrib.get("width", "")
    height = root.attrib.get("height", "")
    viewbox = root.attrib.get("viewBox", "")

    texts: List[Dict[str, Any]] = []
    groups: List[str] = []
    layers: List[Dict[str, Any]] = []
    styles_css: List[str] = []
    colors: set[str] = set()
    path_count = 0
    rect_count = 0
    circle_count = 0
    line_count = 0
    polygon_count = 0
    font_families: set[str] = set()
    small_fonts: List[Dict[str, Any]] = []

    color_re = re.compile(r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b|rgb\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*\)")

    def parse_style(style_str: str) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for part in (style_str or "").split(";"):
            if ":" in part:
                k, v = part.split(":", 1)
                out[k.strip().lower()] = v.strip()
        return out

    parent_map: Dict[ET.Element, ET.Element] = {}
    for parent in root.iter():
        for child in parent:
            parent_map[child] = parent

    def nearest_group_id(el: ET.Element) -> str:
        cur = parent_map.get(el)
        while cur is not None:
            if _strip_ns(cur.tag) == "g" and cur.attrib.get("id"):
                return cur.attrib["id"]
            cur = parent_map.get(cur)
        return ""

    for el in root.iter():
        tag = _strip_ns(el.tag)
        style_map = parse_style(el.attrib.get("style", ""))
        for attr in ("fill", "stroke"):
            val = el.attrib.get(attr) or style_map.get(attr)
            if val and val.lower() not in {"none", "transparent", "white", "#fff", "#ffffff", "black", "#000", "#000000"}:
                colors.add(val)
        for m in color_re.findall(el.attrib.get("style", "")):
            if m.lower() not in {"#fff", "#ffffff", "#000", "#000000"}:
                colors.add(m)

        if tag == "style":
            css_txt = "".join(el.itertext()).strip()
            if css_txt:
                styles_css.append(css_txt[:1500])
        elif tag == "g":
            gid = el.attrib.get("id", "")
            if gid:
                groups.append(gid)
                c_counts = {"text": 0, "path": 0, "rect": 0, "circle": 0, "line": 0, "polygon": 0}
                g_texts: List[str] = []
                for sub in el.iter():
                    if sub is el:
                        continue
                    st_tag = _strip_ns(sub.tag)
                    if st_tag in c_counts:
                        c_counts[st_tag] += 1
                    elif st_tag == "ellipse":
                        c_counts["circle"] += 1
                    if st_tag == "text":
                        tt = "".join(sub.itertext()).strip()
                        if tt and len(g_texts) < 4:
                            g_texts.append(tt[:48])
                layers.append({
                    "id": gid,
                    "parent_id": nearest_group_id(el),
                    "transform": el.attrib.get("transform", ""),
                    "counts": c_counts,
                    "sample_texts": g_texts,
                })
        elif tag == "path":
            path_count += 1
        elif tag == "rect":
            rect_count += 1
        elif tag in {"circle", "ellipse"}:
            circle_count += 1
        elif tag == "line":
            line_count += 1
        elif tag in {"polygon", "polyline"}:
            polygon_count += 1
        elif tag == "text":
            txt = "".join(el.itertext()).strip()
            if not txt:
                continue
            ff = el.attrib.get("font-family") or style_map.get("font-family", "")
            fs_raw = el.attrib.get("font-size") or style_map.get("font-size", "")
            # Also handle CSS shorthand `font: 10px 'Arial', sans-serif` emitted by Matplotlib
            if (not ff or not fs_raw) and style_map.get("font"):
                f_short = style_map["font"]
                if not fs_raw:
                    m_s = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*(?:px|pt)\b", f_short)
                    if m_s:
                        fs_raw = m_s.group(1)
                if not ff:
                    m_ff = re.search(r"(?:px|pt)\s+(.+)$", f_short)
                    if m_ff:
                        ff = m_ff.group(1).strip()
            if ff:
                font_families.add(ff)
            fs_num = None
            m_fs = re.search(r"([0-9]+(?:\.[0-9]+)?)", fs_raw)
            if m_fs:
                fs_num = float(m_fs.group(1))
                if fs_num < 6.0:
                    small_fonts.append({"text": txt[:40], "font_size": fs_num})
            x_v = parse_float(el.attrib.get("x"))
            y_v = parse_float(el.attrib.get("y"))
            tr_str = el.attrib.get("transform", "")
            if (x_v is None or y_v is None) and tr_str:
                m_tr = re.search(r"translate\(\s*([\-0-9\.]+)[,\s]+([\-0-9\.]+)\s*\)", tr_str)
                if m_tr:
                    x_v = parse_float(m_tr.group(1))
                    y_v = parse_float(m_tr.group(2))
            texts.append({
                "id": el.attrib.get("id", ""),
                "parent_g_id": nearest_group_id(el),
                "text": txt,
                "x": x_v,
                "y": y_v,
                "transform": tr_str,
                "font_family": ff,
                "font_size": fs_num,
                "fill": el.attrib.get("fill") or style_map.get("fill", ""),
                "style": el.attrib.get("style", ""),
            })

    rainbow_markers = {"#0000ff", "#00ffff", "#00ff00", "#ffff00", "#ff0000", "#000080", "#800000", "cyan", "lime", "magenta"}
    lower_colors = {c.lower() for c in colors}
    rainbow_hits = sorted(lower_colors.intersection(rainbow_markers))
    rainbow_suspect = len(rainbow_hits) >= 3

    overlaps: List[Dict[str, Any]] = []
    positioned = [t for t in texts if t["x"] is not None and t["y"] is not None]
    for i in range(len(positioned)):
        for j in range(i + 1, len(positioned)):
            a, b = positioned[i], positioned[j]
            fs_a = a["font_size"] or 9.0
            fs_b = b["font_size"] or 9.0
            dx = abs(a["x"] - b["x"])
            dy = abs(a["y"] - b["y"])
            min_w = 0.45 * min(len(a["text"]), len(b["text"]), 24) * min(fs_a, fs_b)
            min_h = 0.72 * min(fs_a, fs_b)
            if dx < max(min_w, 6.0) and dy < max(min_h, 5.0):
                overlaps.append({"text_a": a["text"][:40], "text_b": b["text"][:40], "dx": round(dx, 2), "dy": round(dy, 2)})

    return {
        "source_path": str(path),
        "filename": path.name,
        "sha256": sha256_file(path),
        "valid_xml": True,
        "width": width,
        "height": height,
        "viewBox": viewbox,
        "root_attrs": dict(root.attrib),
        "text_count": len(texts),
        "path_count": path_count,
        "rect_count": rect_count,
        "circle_count": circle_count,
        "line_count": line_count,
        "polygon_count": polygon_count,
        "group_count": len(groups),
        "group_ids": groups[:120],
        "layers": layers[:120],
        "styles": styles_css,
        "texts": texts,
        "font_families": sorted(font_families),
        "small_fonts": small_fonts,
        "unique_colors": sorted(colors)[:40],
        "rainbow_suspect": rainbow_suspect,
        "rainbow_hits": rainbow_hits,
        "overlap_suspects": overlaps[:20],
        "contains_cjk": has_cjk([t["text"] for t in texts]),
    }


def _c14n_sha256(el: ET.Element) -> str:
    raw = ET.tostring(el, encoding="unicode")
    try:
        canon = ET.canonicalize(raw, strip_text=False)
    except Exception:
        canon = raw
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def compare_svg_c14n_preservation(
    before_svg: Path,
    after_svg: Path,
    targeted_ids: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Compare C14N SHA-256 digests of every named <g> layer between before_svg and after_svg."""
    b_raw, _ = _read_text_auto_encoding(Path(before_svg))
    a_raw, _ = _read_text_auto_encoding(Path(after_svg))
    b_root = ET.fromstring(b_raw)
    a_root = ET.fromstring(a_raw)

    # Collect leaf-most or named <g> elements with id (excluding container groups that wrap modified children)
    def collect_groups(root_el: ET.Element) -> Tuple[Dict[str, str], Dict[str, List[str]]]:
        hashes: Dict[str, str] = {}
        children_ids: Dict[str, List[str]] = {}
        for el in root_el.iter():
            if _strip_ns(el.tag) == "g" and el.attrib.get("id"):
                gid = el.attrib["id"]
                hashes[gid] = _c14n_sha256(el)
                sub_gids = [sub.attrib["id"] for sub in el.iter() if sub is not el and _strip_ns(sub.tag) == "g" and sub.attrib.get("id")]
                children_ids[gid] = sub_gids
        return hashes, children_ids

    b_hashes, b_children = collect_groups(b_root)
    a_hashes, _ = collect_groups(a_root)

    # Only evaluate atomic/leaf <g> layers (or top-level <g> layers without sub-<g> IDs) so parent container hashes don't double-count child edits
    leaf_b_ids = [gid for gid, subs in b_children.items() if not subs]
    eval_ids = leaf_b_ids if leaf_b_ids else list(b_hashes.keys())
    target_set = {str(t) for t in (targeted_ids or []) if str(t)}

    unchanged: List[str] = []
    modified_targeted: List[str] = []
    modified_untargeted: List[str] = []
    removed_untargeted: List[str] = []
    removed_targeted: List[str] = []

    for gid in eval_ids:
        if gid not in a_hashes:
            if gid in target_set:
                removed_targeted.append(gid)
            else:
                removed_untargeted.append(gid)
        elif a_hashes[gid] == b_hashes[gid]:
            unchanged.append(gid)
        else:
            if not target_set or gid in target_set:
                modified_targeted.append(gid)
            else:
                modified_untargeted.append(gid)

    added_ids = [gid for gid in a_hashes.keys() if gid not in b_hashes]

    if target_set:
        untouched_expected = [gid for gid in eval_ids if gid not in target_set]
        untouched_intact = [gid for gid in untouched_expected if gid in unchanged]
        preservation_pct = round(100.0 * len(untouched_intact) / max(len(untouched_expected), 1), 2) if untouched_expected else 100.0
        collateral = bool(modified_untargeted or removed_untargeted)
    else:
        preservation_pct = round(100.0 * len(unchanged) / max(len(eval_ids), 1), 2) if eval_ids else 100.0
        collateral = bool(removed_untargeted)

    return {
        "before_svg": str(before_svg),
        "after_svg": str(after_svg),
        "evaluated_leaf_layers": len(eval_ids),
        "unchanged_layer_count": len(unchanged),
        "unchanged_layers": unchanged[:80],
        "modified_targeted_layers": modified_targeted[:80],
        "modified_untargeted_layers": modified_untargeted[:80],
        "removed_targeted_layers": removed_targeted[:40],
        "removed_untargeted_layers": removed_untargeted[:40],
        "added_layers": added_ids[:40],
        "untouched_xml_preservation_pct": preservation_pct,
        "collateral_damage": collateral,
    }


def inspect_plot_script(path: Path) -> Dict[str, Any]:
    """Static forensic scan of an existing Python or R plotting script."""
    path = Path(path)
    code, _ = _read_text_auto_encoding(path)
    ext = path.suffix.lower()
    lang = "r" if ext == ".r" else "python"
    defects: List[str] = []

    if re.search(r"(?:cmap|palette)\s*=\s*['\"](jet|rainbow|hsv|gist_rainbow)['\"]", code, re.I):
        defects.append("Uses rainbow/jet colormap (non-colorblind-safe)")
    if lang == "python":
        if "svg.fonttype" not in code:
            defects.append("Missing svg.fonttype='none' (SVG text may be converted to paths)")
        if "pdf.fonttype" not in code:
            defects.append("Missing pdf.fonttype=42 (PDF text may be outlined)")
        if not re.search(r"dpi\s*=\s*(3\d\d|[4-9]\d\d|1\d\d\d)", code):
            defects.append("No >=300 DPI savefig call detected")
        if "xlabel" not in code and "set_xlabel" not in code:
            defects.append("No x-axis label call detected")
        if "ylabel" not in code and "set_ylabel" not in code:
            defects.append("No y-axis label call detected")
    if has_cjk(code) and "sans-serif" not in code and "font" not in code.lower():
        defects.append("Contains CJK text without explicit CJK font configuration")

    input_files = sorted(set(re.findall(r"['\"]([^'\"\n]+\.(?:csv|tsv|xlsx|json|txt|dat))['\"]", code, re.I)))
    plot_funcs = sorted(set(re.findall(
        r"\b(?:plot|bar|barh|scatter|boxplot|violinplot|imshow|contourf?|errorbar|fill_between|pie|step|hist|"
        r"ggplot|geom_bar|geom_line|geom_point|geom_boxplot|geom_violin|geom_tile|heatmap)\b",
        code,
    )))
    export_calls = sorted(set(re.findall(r"(?:savefig|ggsave|pdf|svg|png)\s*\([^)\n]{0,120}\)", code)))[:10]
    cmaps = sorted(set(re.findall(r"cmap\s*=\s*['\"]([^'\"]+)['\"]", code)))

    return {
        "source_path": str(path),
        "filename": path.name,
        "language": lang,
        "sha256": sha256_file(path),
        "line_count": len(code.splitlines()),
        "input_files_referenced": input_files[:20],
        "plot_functions": plot_funcs[:20],
        "colormaps_used": cmaps[:10],
        "export_calls": export_calls,
        "detected_defects": defects,
        "contains_cjk": has_cjk(code),
    }


def convert_svg_to_pdf_and_png(
    svg_path: Path,
    pdf_path: Optional[Path] = None,
    png_path: Optional[Path] = None,
    dpi: int = 300,
) -> Dict[str, Any]:
    """Convert an SVG file into real vector PDF and >=300 DPI PNG using best available backend."""
    svg_path = Path(svg_path)
    result: Dict[str, Any] = {"svg": str(svg_path), "pdf": None, "png": None, "backend": None, "errors": []}

    # 1. Try PyMuPDF (native, fast, zero external binary required)
    try:
        try:
            import pymupdf as fitz  # type: ignore
        except Exception:
            import fitz  # type: ignore
        doc = fitz.open(str(svg_path))
        if pdf_path:
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            pdf_bytes = doc.convert_to_pdf()
            pdf_path.write_bytes(pdf_bytes)
            result["pdf"] = str(pdf_path)
        if png_path:
            png_path.parent.mkdir(parents=True, exist_ok=True)
            pix = doc[0].get_pixmap(dpi=dpi, alpha=False)
            pix.save(str(png_path))
            # Stamp DPI metadata via Pillow if installed
            try:
                from PIL import Image  # type: ignore

                with Image.open(png_path) as im:
                    im.save(png_path, dpi=(dpi, dpi))
            except Exception:
                pass
            result["png"] = str(png_path)
        doc.close()
        result["backend"] = "pymupdf"
        return result
    except Exception as exc:
        result["errors"].append(f"pymupdf: {exc}")

    # 2. Try cairosvg
    try:
        import cairosvg  # type: ignore

        if pdf_path:
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            cairosvg.svg2pdf(url=str(svg_path), write_to=str(pdf_path))
            result["pdf"] = str(pdf_path)
        if png_path:
            png_path.parent.mkdir(parents=True, exist_ok=True)
            cairosvg.svg2png(url=str(svg_path), write_to=str(png_path), dpi=dpi)
            result["png"] = str(png_path)
        result["backend"] = "cairosvg"
        return result
    except Exception as exc:
        result["errors"].append(f"cairosvg: {exc}")

    # 3. Try rsvg-convert CLI
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            if pdf_path:
                pdf_path.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run([rsvg, "-f", "pdf", "-o", str(pdf_path), str(svg_path)], check=True, timeout=30)
                result["pdf"] = str(pdf_path)
            if png_path:
                png_path.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run([rsvg, "-d", str(dpi), "-p", str(dpi), "-o", str(png_path), str(svg_path)], check=True, timeout=30)
                result["png"] = str(png_path)
            result["backend"] = "rsvg-convert"
            return result
        except Exception as exc:
            result["errors"].append(f"rsvg-convert: {exc}")

    # 4. Try Inkscape CLI
    inkscape = shutil.which("inkscape")
    if inkscape:
        try:
            if pdf_path:
                pdf_path.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run([inkscape, str(svg_path), f"--export-filename={pdf_path}"], check=True, timeout=45)
                result["pdf"] = str(pdf_path)
            if png_path:
                png_path.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run([inkscape, str(svg_path), f"--export-dpi={dpi}", f"--export-filename={png_path}"], check=True, timeout=45)
                result["png"] = str(png_path)
            result["backend"] = "inkscape"
            return result
        except Exception as exc:
            result["errors"].append(f"inkscape: {exc}")

    return result


def export_figure_pptx(
    png_path: Path,
    pptx_path: Path,
    title: str = "",
    caption: str = "",
    source_hashes: Optional[Dict[str, str]] = None,
    reproduce_cmd: str = "",
) -> Tuple[bool, str]:
    """Export a clean 16:9 editable PowerPoint slide with native title, aspect-preserved figure, caption, and provenance notes."""
    try:
        from pptx import Presentation  # type: ignore
        from pptx.util import Inches, Pt  # type: ignore
        from pptx.dml.color import RGBColor  # type: ignore

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        slide = prs.slides.add_slide(prs.slide_layouts[6])

        top_y = 0.35
        if title:
            tb = slide.shapes.add_textbox(Inches(0.5), Inches(0.22), Inches(12.333), Inches(0.65))
            tf = tb.text_frame
            tf.word_wrap = True
            p0 = tf.paragraphs[0]
            p0.text = str(title)
            p0.font.size = Pt(20)
            p0.font.bold = True
            p0.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)
            top_y = 0.95

        max_w = 12.1
        max_h = 5.45 if caption else 6.15
        img_w_in, img_h_in = max_w, max_h
        try:
            from PIL import Image  # type: ignore

            with Image.open(png_path) as im:
                pw, ph = im.size
                if pw > 0 and ph > 0:
                    ar = pw / ph
                    if max_w / max_h > ar:
                        img_h_in = max_h
                        img_w_in = max_h * ar
                    else:
                        img_w_in = max_w
                        img_h_in = max_w / ar
        except Exception:
            pass

        left_x = (13.333 - img_w_in) / 2.0
        slide.shapes.add_picture(str(png_path), Inches(left_x), Inches(top_y), width=Inches(img_w_in), height=Inches(img_h_in))

        if caption:
            cb = slide.shapes.add_textbox(Inches(0.55), Inches(6.55), Inches(12.23), Inches(0.75))
            ctf = cb.text_frame
            ctf.word_wrap = True
            cp = ctf.paragraphs[0]
            cp.text = str(caption)
            cp.font.size = Pt(10.5)
            cp.font.color.rgb = RGBColor(0x33, 0x41, 0x55)

        notes_lines = ["Scientific Figure Provenance Notes"]
        if source_hashes:
            for k, v in sorted(source_hashes.items()):
                notes_lines.append(f"- Source: {k} (sha256={v})")
        if reproduce_cmd:
            notes_lines.append(f"- Reproduce: {reproduce_cmd}")
        slide.notes_slide.notes_text_frame.text = "\n".join(notes_lines)

        pptx_path.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(pptx_path))
        return True, str(pptx_path)
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"


def resolve_input_path(file_ref: str, input_dir: Optional[Path] = None, work_dir: Optional[Path] = None) -> Path:
    """Resolve a file reference against absolute path, input_dir, work_dir, or CWD."""
    p = Path(file_ref)
    if p.exists():
        return p.resolve()
    for base in (input_dir, work_dir, Path.cwd()):
        if base is not None:
            cand = Path(base) / file_ref
            if cand.exists():
                return cand.resolve()
            # Also search one level down inside input_dir/materials or data
            for sub in ("materials", "data", "files", "assets", "figures"):
                cand2 = Path(base) / sub / file_ref
                if cand2.exists():
                    return cand2.resolve()
    return p


def normalize_figure_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize forgiving LLM JSON shorthands into the canonical figure_spec structure."""
    spec = json.loads(json.dumps(raw))  # clean deep copy

    mode_raw = str(spec.get("mode", "")).strip().lower()
    if not mode_raw:
        if spec.get("edit") or spec.get("source_svg") or spec.get("source_script") or spec.get("operations"):
            mode_raw = "edit"
        elif spec.get("diagram") or spec.get("nodes") or spec.get("entities"):
            mode_raw = "diagram"
        else:
            mode_raw = "chart"

    mode_map = {
        "chart": "chart", "data_chart": "chart", "plot": "chart", "figure": "chart",
        "diagram": "diagram", "mechanism": "diagram", "schematic": "diagram",
        "flowchart": "diagram", "pathway": "diagram", "workflow": "diagram",
        "edit": "edit", "svg_edit": "edit", "script_edit": "edit", "patch": "edit",
    }
    spec["mode"] = mode_map.get(mode_raw, "chart")

    # Normalize top-level aliases
    if "style" in spec and "journal" not in spec:
        spec["journal"] = spec.pop("style")
    if "preset" in spec and "journal" not in spec:
        spec["journal"] = spec.pop("preset")
    spec["journal"] = str(spec.get("journal") or "nature").strip().lower()

    if "source_file" in spec and "source_files" not in spec:
        sf = spec.pop("source_file")
        spec["source_files"] = [sf] if isinstance(sf, str) else list(sf)
    if isinstance(spec.get("source_files"), str):
        spec["source_files"] = [spec["source_files"]]
    spec.setdefault("source_files", [])
    spec.setdefault("required_entities", [])

    # Normalize export block
    exp = spec.get("export")
    if not isinstance(exp, dict):
        exp = {}
    if "export_formats" in spec and "formats" not in exp:
        exp["formats"] = spec.pop("export_formats")
    if "formats" in spec and "formats" not in exp:
        exp["formats"] = spec.pop("formats")
    if "dpi" in spec and "dpi" not in exp:
        exp["dpi"] = spec.pop("dpi")
    if "basename" in spec and "basename" not in exp:
        exp["basename"] = spec.pop("basename")
    exp.setdefault("basename", "figure_main")
    fmts = exp.get("formats") or ["svg", "pdf", "png"]
    if isinstance(fmts, str):
        fmts = [fmts]
    exp["formats"] = [str(f).lower().lstrip(".") for f in fmts]
    for req_fmt in ("svg", "pdf", "png"):
        if req_fmt not in exp["formats"]:
            exp["formats"].append(req_fmt)
    exp["dpi"] = max(int(exp.get("dpi") or 300), 72)
    exp["transparent"] = bool(exp.get("transparent", False))
    exp.setdefault("colorspace", "RGB")
    spec["export"] = exp

    # Normalize chart mode panels
    if spec["mode"] == "chart":
        if "panels" not in spec:
            if "panel" in spec and isinstance(spec["panel"], dict):
                spec["panels"] = [spec.pop("panel")]
            elif any(k in spec for k in ("chart_type", "plot_type", "type", "x_col", "x", "y_col", "y")):
                panel_keys = (
                    "chart_type", "plot_type", "type", "data_file", "csv", "data", "sheet", "filters",
                    "x_col", "x", "category", "y_col", "y", "y_cols", "y2_col", "yerr_col", "err_col", "yerr",
                    "group_col", "hue", "hue_col", "series_col", "label_col", "aggregate", "error_type",
                    "error_style", "show_points", "show_values", "show_regression", "regression_line", "show_parity", "show_n",
                    "x_label", "xlabel", "y_label", "ylabel", "y2_label", "colorbar_label", "x_unit", "y_unit",
                    "x_scale", "y_scale", "xlim", "ylim", "baseline_override_justification", "colormap", "cmap",
                    "legend_loc", "x_tick_rotation", "significance", "annotations", "reference_lines", "title",
                )
                p_obj = {k: spec.pop(k) for k in list(spec.keys()) if k in panel_keys}
                spec["panels"] = [p_obj]
            else:
                spec["panels"] = []

        norm_panels: List[Dict[str, Any]] = []
        for idx, p in enumerate(spec.get("panels", [])):
            p = dict(p)
            p.setdefault("panel_id", f"panel_{idx}")
            ct = p.get("chart_type") or p.get("plot_type") or p.get("type") or "bar"
            p["chart_type"] = str(ct).strip().lower()
            for alias, canonical in (
                ("csv", "data_file"), ("data", "data_file"), ("source_file", "data_file"),
                ("x", "x_col"), ("category", "x_col"),
                ("y", "y_col"), ("value", "y_col"),
                ("yerr", "yerr_col"), ("err_col", "yerr_col"), ("error_col", "yerr_col"),
                ("hue", "group_col"), ("hue_col", "group_col"), ("series_col", "group_col"),
                ("xlabel", "x_label"), ("ylabel", "y_label"),
                ("cmap", "colormap"),
            ):
                if alias in p and canonical not in p:
                    p[canonical] = p.pop(alias)
            if not p.get("data_file") and spec["source_files"]:
                # Default to first tabular source file if omitted on panel
                for sf in spec["source_files"]:
                    if Path(sf).suffix.lower() in {".csv", ".tsv", ".xlsx", ".json", ".md"}:
                        p["data_file"] = sf
                        break
            p.setdefault("aggregate", "none")
            p.setdefault("error_style", "bars")
            p.setdefault("x_scale", "linear")
            p.setdefault("y_scale", "linear")
            p.setdefault("legend_loc", "best")
            norm_panels.append(p)
        spec["panels"] = norm_panels

    # Normalize diagram mode
    elif spec["mode"] == "diagram":
        diag = spec.get("diagram")
        if not isinstance(diag, dict):
            diag = {}
        for alias, canonical in (
            ("entities", "nodes"), ("nodes", "nodes"),
            ("relations", "edges"), ("links", "edges"), ("edges", "edges"),
            ("zones", "compartments"), ("layers", "compartments"), ("compartments", "compartments"),
            ("orientation", "orientation"), ("direction", "orientation"),
        ):
            if alias in spec and canonical not in diag:
                diag[canonical] = spec.pop(alias)
        diag.setdefault("orientation", "TB")
        diag.setdefault("compartments", [])
        diag.setdefault("nodes", [])
        diag.setdefault("edges", [])
        diag.setdefault("show_legend", True)
        # Normalize edge source/target shorthands
        norm_edges = []
        for idx, e in enumerate(diag.get("edges", [])):
            e = dict(e)
            e.setdefault("id", f"edge_{idx+1}")
            if "from" in e and "source" not in e:
                e["source"] = e.pop("from")
            if "to" in e and "target" not in e:
                e["target"] = e.pop("to")
            if "type" in e and "relation" not in e:
                e["relation"] = e.pop("type")
            e.setdefault("relation", "activates")
            norm_edges.append(e)
        diag["edges"] = norm_edges
        spec["diagram"] = diag

    # Normalize edit mode
    elif spec["mode"] == "edit":
        ed = spec.get("edit")
        if not isinstance(ed, dict):
            ed = {}
        for k in ("target_type", "source_svg", "source_script", "base_spec", "operations", "edits"):
            if k in spec and k not in ed:
                ed[k] = spec.pop(k)
        if "edits" in ed and "operations" not in ed:
            ed["operations"] = ed.pop("edits")
        ed.setdefault("operations", [])
        if not ed.get("target_type"):
            if ed.get("source_svg"):
                ed["target_type"] = "svg"
            elif ed.get("source_script"):
                ed["target_type"] = "script"
            elif ed.get("base_spec"):
                ed["target_type"] = "spec"
            else:
                ed["target_type"] = "svg"
        spec["edit"] = ed

    return spec
