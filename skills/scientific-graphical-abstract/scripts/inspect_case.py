#!/usr/bin/env python3
"""Step 1 Case Inspector: extracts source text, tables, SVG layers, constraints, and emits a draft spec skeleton."""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ga_common import (  # noqa: E402
    count_editorial_words,
    has_cjk,
    load_journal_specs,
    read_json,
    resolve_journal_spec,
    slugify,
    write_json,
    write_text_lf,
)


def detect_available_renderers() -> Dict[str, Any]:
    """Probe available SVG->PDF/PNG rendering backends across Linux and Windows."""
    bins: Dict[str, Optional[str]] = {}
    for cmd in ("rsvg-convert", "inkscape", "chromium", "chromium-browser", "google-chrome", "msedge", "pdftotext", "pdftoppm", "fc-list"):
        bins[cmd] = shutil.which(cmd)

    # Probe standard browser paths on Windows / Linux / Playwright cache
    browser_candidates = [
        bins.get("chromium"),
        bins.get("chromium-browser"),
        bins.get("google-chrome"),
        bins.get("msedge"),
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    pw_cache = Path.home() / ".cache" / "ms-playwright"
    if pw_cache.exists():
        for exe in sorted(pw_cache.glob("chromium*/chrome-linux/chrome"), reverse=True):
            browser_candidates.append(str(exe))
        for exe in sorted(pw_cache.glob("chromium*/chrome-win/chrome.exe"), reverse=True):
            browser_candidates.append(str(exe))

    browser_bin = next((p for p in browser_candidates if p and Path(p).is_file()), None)

    py_mods: Dict[str, bool] = {}
    for mod in ("cairosvg", "pymupdf", "fitz", "pypdf", "PIL", "lxml", "playwright"):
        try:
            __import__(mod)
            py_mods[mod] = True
        except Exception:
            py_mods[mod] = False

    preferred = "unavailable"
    if bins.get("rsvg-convert"):
        preferred = "rsvg-convert"
    elif bins.get("inkscape"):
        preferred = "inkscape"
    elif py_mods.get("cairosvg"):
        preferred = "cairosvg"
    elif browser_bin:
        preferred = "headless_browser"
    elif py_mods.get("pymupdf") or py_mods.get("fitz"):
        preferred = "pymupdf"

    cjk_fonts: List[str] = []
    if bins.get("fc-list"):
        try:
            res = subprocess.run(["fc-list", ":lang=zh", "family"], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                cjk_fonts = sorted({line.strip().split(",")[0] for line in res.stdout.splitlines() if line.strip()})[:12]
        except Exception:
            pass
    elif os.name == "nt":
        win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
        for fname, label in [("msyh.ttc", "Microsoft YaHei"), ("simhei.ttf", "SimHei"), ("simsun.ttc", "SimSun")]:
            if (win_fonts / fname).exists():
                cjk_fonts.append(label)

    return {
        "preferred_backend": preferred,
        "binaries": {k: v for k, v in bins.items() if v},
        "browser_bin": browser_bin,
        "python_modules": py_mods,
        "cjk_fonts_detected": cjk_fonts,
    }


def extract_pdf_text(pdf_path: Path, max_pages: int = 100) -> Dict[str, Any]:
    """Extract text from up to 100 PDF pages with graceful fallback and honest error reporting."""
    info: Dict[str, Any] = {
        "file": pdf_path.name,
        "path": str(pdf_path),
        "status": "ok",
        "method": "",
        "page_count": 0,
        "char_count": 0,
        "text_excerpt": "",
        "full_text": "",
        "warnings": [],
    }
    if not pdf_path.exists() or pdf_path.stat().st_size == 0:
        info["status"] = "error"
        info["warnings"].append("PDF file is missing or 0 bytes.")
        return info

    # Try PyMuPDF first
    for mod_name in ("pymupdf", "fitz"):
        try:
            mod = __import__(mod_name)
            doc = mod.open(str(pdf_path))
            if getattr(doc, "needs_pass", False):
                info["status"] = "encrypted"
                info["warnings"].append("PDF is password-protected/encrypted; cannot read text without decryption.")
                return info
            info["page_count"] = len(doc)
            pages = []
            for i in range(min(len(doc), max_pages)):
                pages.append(f"=== Page {i + 1} / {len(doc)} ===\n" + doc[i].get_text("text"))
            doc.close()
            text = "\n".join(pages).strip()
            info["method"] = mod_name
            info["full_text"] = text
            info["char_count"] = len(text)
            info["text_excerpt"] = text[:4000]
            if len(text) < 40:
                info["warnings"].append("Extracted <40 characters; PDF may be scanned/image-only and require OCR.")
            return info
        except ImportError:
            continue
        except Exception as exc:
            info["warnings"].append(f"{mod_name} failed: {exc}")

    # Try pypdf
    try:
        import pypdf  # type: ignore
        reader = pypdf.PdfReader(str(pdf_path))
        if reader.is_encrypted:
            info["status"] = "encrypted"
            info["warnings"].append("PDF is encrypted; cannot extract text.")
            return info
        info["page_count"] = len(reader.pages)
        pages = []
        for i, page in enumerate(reader.pages[:max_pages]):
            pages.append(f"=== Page {i + 1} / {len(reader.pages)} ===\n" + (page.extract_text() or ""))
        text = "\n".join(pages).strip()
        info["method"] = "pypdf"
        info["full_text"] = text
        info["char_count"] = len(text)
        info["text_excerpt"] = text[:4000]
        if len(text) < 40:
            info["warnings"].append("Extracted <40 characters; PDF may be scanned/image-only.")
        return info
    except ImportError:
        pass
    except Exception as exc:
        info["warnings"].append(f"pypdf failed: {exc}")

    # Try pdftotext CLI
    if shutil.which("pdftotext"):
        try:
            res = subprocess.run(["pdftotext", str(pdf_path), "-"], capture_output=True, text=True, timeout=25)
            if res.returncode == 0:
                text = res.stdout.strip()
                info["method"] = "pdftotext"
                info["full_text"] = text
                info["char_count"] = len(text)
                info["text_excerpt"] = text[:4000]
                if len(text) < 40:
                    info["warnings"].append("pdftotext returned <40 chars; PDF may be scanned.")
                return info
            info["warnings"].append(f"pdftotext exited {res.returncode}: {res.stderr.strip()[:200]}")
        except Exception as exc:
            info["warnings"].append(f"pdftotext error: {exc}")

    info["status"] = "error"
    if not info["warnings"]:
        info["warnings"].append("No working PDF text extractor available or PDF is corrupt.")
    return info


def inspect_tabular_file(table_path: Path, max_rows: int = 25) -> Dict[str, Any]:
    """Read CSV, TSV, or XLSX source data preserving headers, rows, and exact summary stats (mean, SD, SEM, median, n, unit)."""
    ext = table_path.suffix.lower()
    delim = "\t" if ext == ".tsv" else ","
    result: Dict[str, Any] = {
        "file": table_path.name,
        "path": str(table_path),
        "status": "ok",
        "headers": [],
        "row_count": 0,
        "numeric_columns": [],
        "rows_preview": [],
        "warnings": [],
    }
    try:
        headers: List[str] = []
        rows: List[Dict[str, Any]] = []
        if ext == ".xlsx":
            try:
                import openpyxl  # type: ignore
                wb = openpyxl.load_workbook(str(table_path), data_only=True, read_only=True)
                ws = wb.active
                raw_rows = [list(r) for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
                wb.close()
                if raw_rows:
                    headers = [str(h or f"col_{i}").strip() for i, h in enumerate(raw_rows[0])]
                    for rr in raw_rows[1:]:
                        rows.append({headers[i]: ("" if i >= len(rr) or rr[i] is None else str(rr[i]).strip()) for i in range(len(headers))})
            except ImportError:
                result["status"] = "warning"
                result["warnings"].append("openpyxl not installed; cannot parse .xlsx natively.")
                return result
        else:
            raw = table_path.read_text(encoding="utf-8-sig", errors="replace")
            lines = [ln for ln in raw.splitlines() if ln.strip()]
            if not lines:
                result["status"] = "empty"
                result["warnings"].append("Tabular file is empty.")
                return result
            reader = csv.DictReader(lines, delimiter=delim)
            headers = [h.strip() for h in (reader.fieldnames or []) if h is not None]
            rows = list(reader)

        result["headers"] = headers
        result["row_count"] = len(rows)
        result["rows_preview"] = rows[:max_rows]
        num_cols = []
        for h in headers:
            vals = []
            for r in rows:
                v = str(r.get(h, "")).strip()
                try:
                    vals.append(float(v))
                except ValueError:
                    pass
            if vals and len(vals) >= max(1, int(0.6 * len(rows))):
                n = len(vals)
                mean_v = sum(vals) / n
                sd_v = statistics.stdev(vals) if n > 1 else 0.0
                sem_v = sd_v / math.sqrt(n) if n > 1 else 0.0
                med_v = statistics.median(vals)
                um = re.search(r"\(([^)]+)\)", h)
                num_cols.append({
                    "column": h,
                    "n": n,
                    "count": n,
                    "mean": round(mean_v, 4),
                    "sd": round(sd_v, 4),
                    "sem": round(sem_v, 4),
                    "median": round(med_v, 4),
                    "min": min(vals),
                    "max": max(vals),
                    "unit": um.group(1).strip() if um else "",
                })
        result["numeric_columns"] = num_cols
    except Exception as exc:
        result["status"] = "error"
        result["warnings"].append(f"Failed to parse tabular file: {exc}")
    return result


def inspect_svg_file(svg_path: Path) -> Dict[str, Any]:
    """Forensic external SVG DOM inventory: viewBox, layers, style classes, fonts, markers, text coords, and paths/lines."""
    info: Dict[str, Any] = {
        "file": svg_path.name,
        "path": str(svg_path),
        "status": "ok",
        "width": None,
        "height": None,
        "viewBox": None,
        "aspect_ratio": None,
        "font_families": [],
        "style_classes": [],
        "markers": [],
        "layers": [],
        "text_elements": [],
        "vector_elements": [],
        "total_words": 0,
        "font_sizes": [],
        "colors": [],
        "warnings": [],
    }
    try:
        tree = ET.parse(str(svg_path))
        root = tree.getroot()
        vb = root.attrib.get("viewBox")
        info["viewBox"] = vb
        w_attr = root.attrib.get("width", "")
        h_attr = root.attrib.get("height", "")

        def _num(s: str) -> Optional[float]:
            m = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)", str(s or ""))
            return float(m.group(1)) if m else None

        def _css_prop(style_s: str, prop: str) -> str:
            m = re.search(rf"(?:^|;)\s*{re.escape(prop)}\s*:\s*([^;]+)", style_s)
            return m.group(1).strip() if m else ""

        w = _num(w_attr)
        h = _num(h_attr)
        if vb:
            parts = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
            if len(parts) == 4:
                w = w or parts[2]
                h = h or parts[3]
        info["width"] = w
        info["height"] = h
        if w and h and h > 0:
            info["aspect_ratio"] = round(w / h, 4)

        colors_set = set()
        fonts_set = set()
        style_classes: List[str] = []
        markers: List[str] = []
        fs_list: List[float] = []
        texts: List[Dict[str, Any]] = []
        vectors: List[Dict[str, Any]] = []
        layers: List[Dict[str, Any]] = []

        def _walk(elem: ET.Element, cur_layer: str) -> None:
            tag = elem.tag.split("}")[-1]
            eid = elem.attrib.get("id", "")
            style_str = elem.attrib.get("style", "")

            for attr_k in ("fill", "stroke", "stop-color"):
                val = elem.attrib.get(attr_k, "")
                for hx in re.findall(r"#[0-9a-fA-F]{3,6}", val):
                    colors_set.add(hx.upper())
            for hx in re.findall(r"#[0-9a-fA-F]{3,6}", style_str):
                colors_set.add(hx.upper())

            ff = elem.attrib.get("font-family") or _css_prop(style_str, "font-family")
            if ff:
                fonts_set.add(ff.strip())

            next_layer = cur_layer
            if tag == "style":
                css_txt = "".join(elem.itertext())
                for cls in re.findall(r"\.([A-Za-z0-9_-]+)\s*\{", css_txt):
                    if cls not in style_classes:
                        style_classes.append(cls)
                for ff_m in re.findall(r"font-family\s*:\s*([^;\}]+)", css_txt):
                    fonts_set.add(ff_m.strip())
            elif tag == "marker" and eid:
                markers.append(eid)
            elif tag == "g":
                ink_lbl = ""
                for ak, av in elem.attrib.items():
                    if ak.endswith("}label") or ak == "inkscape:label":
                        ink_lbl = av
                        break
                if eid or ink_lbl:
                    next_layer = eid or ink_lbl
                    layers.append({
                        "id": eid,
                        "label": ink_lbl,
                        "transform": elem.attrib.get("transform", ""),
                        "child_count": len(list(elem)),
                    })
            elif tag == "text":
                txt = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
                fs_raw = elem.attrib.get("font-size", "") or _css_prop(style_str, "font-size")
                fs = _num(fs_raw)
                if fs:
                    fs_list.append(fs)
                fill = elem.attrib.get("fill") or _css_prop(style_str, "fill") or ""
                tx = _num(elem.attrib.get("x", ""))
                ty = _num(elem.attrib.get("y", ""))
                if tx is None or ty is None:
                    for c in elem:
                        if c.tag.split("}")[-1] == "tspan":
                            tx = tx if tx is not None else _num(c.attrib.get("x", ""))
                            ty = ty if ty is not None else _num(c.attrib.get("y", ""))
                            break
                if txt:
                    texts.append({
                        "id": eid,
                        "text": txt,
                        "x": tx,
                        "y": ty,
                        "font_size": fs,
                        "fill": fill,
                        "class": elem.attrib.get("class", ""),
                        "layer": cur_layer,
                        "words": count_editorial_words(txt),
                    })
            elif tag in ("path", "line", "polyline"):
                stroke = elem.attrib.get("stroke") or _css_prop(style_str, "stroke") or ""
                fill = elem.attrib.get("fill") or _css_prop(style_str, "fill") or ""
                mend = elem.attrib.get("marker-end") or _css_prop(style_str, "marker-end") or ""
                if eid or mend or stroke:
                    vectors.append({
                        "id": eid,
                        "tag": tag,
                        "stroke": stroke,
                        "fill": fill,
                        "marker_end": mend,
                        "class": elem.attrib.get("class", ""),
                        "layer": cur_layer,
                    })

            for child in elem:
                _walk(child, next_layer)

        _walk(root, "")

        info["font_families"] = sorted(fonts_set)[:20]
        info["style_classes"] = style_classes[:40]
        info["markers"] = markers[:25]
        info["layers"] = layers[:80]
        info["text_elements"] = texts[:120]
        info["vector_elements"] = vectors[:80]
        info["total_words"] = sum(t["words"] for t in texts)
        info["font_sizes"] = sorted(set(fs_list))
        info["colors"] = sorted(colors_set)[:40]
    except Exception as exc:
        info["status"] = "error"
        info["warnings"].append(f"SVG parse error: {exc}")
    return info


def extract_quantitative_claims(text: str, limit: int = 30) -> List[str]:
    """Extract verbatim number+unit phrases from source text so the agent never invents figures."""
    pattern = re.compile(
        r"(?:[<>~±]\s*)?\b\d+(?:\.\d+)?(?:\s*[±+/-]\s*\d+(?:\.\d+)?)?\s*"
        r"(?:%|fold|x|×|times|s\b|ms\b|min\b|h\b|hr\b|nm\b|μm\b|um\b|mm\b|cm\b|mV\b|V\b|"
        r"mA(?:\s*cm-2)?\b|μM\b|uM\b|nM\b|mM\b|mg/mL\b|°C\b|C\b|K\b|kDa\b|bp\b|ppm\b|ppb\b|Hz\b|dB\b|p\s*<\s*0\.\d+)",
        re.IGNORECASE,
    )
    found: List[str] = []
    seen = set()
    for m in pattern.finditer(text or ""):
        snippet = re.sub(r"\s+", " ", m.group(0)).strip()
        start = max(0, m.start() - 28)
        end = min(len(text), m.end() + 28)
        ctx = re.sub(r"\s+", " ", text[start:end]).strip()
        if snippet not in seen:
            seen.add(snippet)
            found.append(f"{snippet}  [ctx: ...{ctx}...]")
        if len(found) >= limit:
            break
    return found


def detect_journal_constraint(combined_text: str, case_data: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    """Infer journal preset and any explicit width x height / DPI constraints from case.json & task.md."""
    low = (combined_text or "").lower()
    canvas_override: Dict[str, Any] = {}

    # Check explicit fields in case.json
    for key in ("journal_preset", "journal", "format", "canvas_preset"):
        val = case_data.get(key)
        if isinstance(val, str) and val.strip():
            preset_guess = val.strip().lower()
            break
    else:
        preset_guess = "nature_banner"
        if "elsevier" in low or "1328" in low:
            preset_guess = "elsevier_tall" if ("531x1328" in low or "531 x 1328" in low or "portrait" in low) else "elsevier_wide"
        elif "acs" in low or "8.25" in low or "3.25" in low or "jacs" in low:
            preset_guess = "acs_toc"
        elif "cell" in low and ("1200x1200" in low or "1200 x 1200" in low or "square" in low or "1:1" in low):
            preset_guess = "cell_square"
        elif "rsc" in low or "8 x 4 cm" in low or "8x4 cm" in low:
            preset_guess = "rsc_toc"
        elif "wiley" in low or "angewandte" in low or "110 x 60" in low:
            preset_guess = "wiley_toc"
        elif "2:1" in low:
            preset_guess = "nature_wide"
        elif "16:9" in low:
            preset_guess = "nature_banner"

    # Explicit W x H px / mm / cm extraction
    m_px = re.search(r"(\d{3,4})\s*[x×]\s*(\d{3,4})\s*(?:px|pixels?)", low)
    if m_px:
        canvas_override["width_px"] = int(m_px.group(1))
        canvas_override["height_px"] = int(m_px.group(2))
        canvas_override["unit"] = "px"
    else:
        m_cm = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*cm", low)
        m_mm = re.search(r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*mm", low)
        if m_cm:
            canvas_override["width_px"] = float(m_cm.group(1))
            canvas_override["height_px"] = float(m_cm.group(2))
            canvas_override["unit"] = "cm"
        elif m_mm:
            canvas_override["width_px"] = float(m_mm.group(1))
            canvas_override["height_px"] = float(m_mm.group(2))
            canvas_override["unit"] = "mm"

    m_dpi = re.search(r"(\d{3})\s*dpi", low)
    if m_dpi:
        canvas_override["target_dpi"] = int(m_dpi.group(1))

    # Direct case.json canvas/dimensions overrides
    for container_key in ("canvas", "dimensions", "export_spec", "constraints"):
        sub = case_data.get(container_key)
        if isinstance(sub, dict):
            if sub.get("width") and sub.get("height"):
                canvas_override["width_px"] = sub["width"]
                canvas_override["height_px"] = sub["height"]
            if sub.get("width_px") and sub.get("height_px"):
                canvas_override["width_px"] = sub["width_px"]
                canvas_override["height_px"] = sub["height_px"]
            if sub.get("unit"):
                canvas_override["unit"] = sub["unit"]
            if sub.get("dpi") or sub.get("target_dpi"):
                canvas_override["target_dpi"] = int(sub.get("dpi") or sub.get("target_dpi"))

    resolved = resolve_journal_spec(preset_guess, canvas_override)
    return resolved["preset_key"], canvas_override


def build_draft_skeleton(summary: Dict[str, Any]) -> Dict[str, Any]:
    """Emit a strictly source-grounded draft_ga_spec.json skeleton to minimize agent friction."""
    preset = summary["detected_journal_preset"]
    canvas_ov = summary.get("detected_canvas_override") or {}
    svgs = summary.get("svg_files") or []
    tables = summary.get("tabular_files") or []
    mode = summary.get("detected_mode", "create")

    # Build verified mini_chart from first tabular CSV/TSV if available
    mini_chart = None
    for tb in tables:
        if tb.get("status") == "ok" and tb.get("numeric_columns") and tb.get("rows_preview"):
            headers = tb["headers"]
            cat_col = next((h for h in headers if all(nc["column"] != h for nc in tb["numeric_columns"])), headers[0])
            num_cols = [nc["column"] for nc in tb["numeric_columns"]][:2]
            rows = tb["rows_preview"][:6]
            cats = [str(r.get(cat_col, "")) for r in rows]
            series = []
            for nc in num_cols:
                vals = []
                for r in rows:
                    try:
                        vals.append(float(str(r.get(nc, "0")).strip()))
                    except ValueError:
                        vals.append(0.0)
                series.append({"name": nc, "values": vals, "provenance": f"{tb['file']} (col: {nc})"})
            mini_chart = {
                "type": "grouped_bar" if len(series) > 1 else "bar",
                "title": f"{num_cols[0]} by {cat_col}",
                "unit": "",
                "categories": cats,
                "series": series,
                "provenance": tb["file"],
            }
            break

    if mode == "edit" and svgs:
        src_svg = svgs[0]["path"]
        return {
            "mode": "edit",
            "case_id": summary["case_id"],
            "journal_preset": preset,
            "canvas": canvas_ov,
            "edit_plan": {
                "source_svg": src_svg,
                "target_preset": preset,
                "operations": [],
            },
            "available_layer_ids": [ly["id"] for ly in svgs[0].get("layers", [])[:30]],
            "sources": [{"id": "S0", "file": svgs[0]["file"], "location": "source_svg", "claim": "Existing editable vector source", "verified": True}],
            "uncertainty": ["Add targeted surgical operations to edit_plan.operations based on task requirements."],
        }

    lang = "zh" if summary.get("contains_cjk") else "en"
    title_hint = summary.get("title_hint") or "[CONCISE_GRAPHICAL_ABSTRACT_TITLE_FROM_SOURCE]"
    return {
        "mode": "create",
        "case_id": summary["case_id"],
        "title": title_hint,
        "subtitle": "",
        "takeaway_conclusion": "[ONE_LINE_VERIFIED_CONCLUSION_WITH_CONDITIONS]",
        "journal_preset": preset,
        "canvas": canvas_ov,
        "layout": "auto",
        "palette": "nature_biomed",
        "language": lang,
        "show_header": True,
        "show_footer_legend": True,
        "conditions": [],
        "legend": [],
        "panels": [
            {
                "id": "panel_problem",
                "role": "problem",
                "step_badge": "1. PROBLEM",
                "title": "[CORE_RESEARCH_QUESTION]",
                "motif": {"type": "comparison_split", "labels": ["Baseline", "Challenge"], "provenance": "source"},
                "bullets": [{"text": "[KEY_LIMITATION_FROM_SOURCE]", "provenance": "source"}],
            },
            {
                "id": "panel_mechanism",
                "role": "mechanism",
                "step_badge": "2. MECHANISM",
                "title": "[METHOD_OR_PATHWAY]",
                "motif": {"type": "pathway_chain", "labels": ["Entity A", "Process", "Entity B"], "provenance": "source"},
                "bullets": [{"text": "[VERIFIED_MECHANISM_STEP]", "provenance": "source"}],
            },
            {
                "id": "panel_result",
                "role": "result",
                "step_badge": "3. KEY RESULT",
                "title": "[QUANTITATIVE_OUTCOME]",
                "mini_chart": mini_chart,
                "kpis": [
                    {"value": "[VERIFIED_VALUE]", "unit": "[UNIT]", "label": "[METRIC_NAME]", "delta": "", "tone": "positive", "provenance": "source"}
                ],
            },
        ],
        "connectors": [
            {"from_panel": "panel_problem", "to_panel": "panel_mechanism", "label": "Strategy", "relation": "flow"},
            {"from_panel": "panel_mechanism", "to_panel": "panel_result", "label": "Outcome", "relation": "convert"},
        ],
        "sources": [{"id": f"S{i + 1}", "file": f["name"], "location": "input", "claim": "Inspected primary source file", "verified": True} for i, f in enumerate(summary.get("input_files", [])[:6])],
        "uncertainty": ["Replace all bracketed placeholders strictly with verified facts from inspected input files."],
    }


def inspect_case(
    input_dir: Path,
    case_json_path: Optional[Path],
    task_md_path: Optional[Path],
    work_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    case_path = case_json_path or (input_dir / "case.json")
    task_path = task_md_path or (input_dir / "task.md")

    case_data: Dict[str, Any] = {}
    warnings: List[str] = []
    if case_path.exists():
        try:
            case_data = read_json(case_path)
        except Exception as exc:
            warnings.append(f"Failed to parse {case_path}: {exc}")
    else:
        warnings.append(f"case.json not found at {case_path}")

    task_text = ""
    if task_path.exists():
        task_text = task_path.read_text(encoding="utf-8", errors="replace")

    input_files: List[Dict[str, Any]] = []
    pdf_files: List[Dict[str, Any]] = []
    tabular_files: List[Dict[str, Any]] = []
    svg_files: List[Dict[str, Any]] = []
    text_files: List[Dict[str, Any]] = []

    all_extracted_text = [task_text, json.dumps(case_data, ensure_ascii=False)]

    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if not p.is_file():
                continue
            rel = str(p.relative_to(input_dir)).replace("\\", "/")
            ext = p.suffix.lower()
            input_files.append({"name": p.name, "rel_path": rel, "path": str(p), "ext": ext, "bytes": p.stat().st_size})
            if p.resolve() == case_path.resolve() or p.resolve() == task_path.resolve():
                continue
            if ext == ".pdf":
                pdf_info = extract_pdf_text(p, max_pages=100)
                indexed_path = None
                if work_dir and pdf_info.get("full_text"):
                    indexed_path = work_dir / f"{slugify(p.stem, 'pdf')}_indexed_text.txt"
                    write_text_lf(indexed_path, pdf_info["full_text"] + "\n")
                rec = {k: v for k, v in pdf_info.items() if k != "full_text"}
                if indexed_path:
                    rec["indexed_text_file"] = str(indexed_path)
                pdf_files.append(rec)
                if pdf_info.get("full_text"):
                    all_extracted_text.append(pdf_info["full_text"])
                warnings.extend([f"{p.name}: {w}" for w in pdf_info.get("warnings", [])])
            elif ext in (".csv", ".tsv", ".xlsx"):
                tb = inspect_tabular_file(p)
                tabular_files.append(tb)
                warnings.extend([f"{p.name}: {w}" for w in tb.get("warnings", [])])
            elif ext == ".svg":
                si = inspect_svg_file(p)
                if work_dir and si.get("status") == "ok":
                    inv_path = work_dir / f"{slugify(p.stem, 'svg')}_svg_inventory.json"
                    write_json(inv_path, si)
                    si["inventory_file"] = str(inv_path)
                svg_files.append(si)
                warnings.extend([f"{p.name}: {w}" for w in si.get("warnings", [])])
            elif ext in (".txt", ".md", ".json", ".yaml", ".yml"):
                try:
                    txt = p.read_text(encoding="utf-8", errors="replace")
                    text_files.append({"file": p.name, "path": str(p), "chars": len(txt), "excerpt": txt[:2500]})
                    all_extracted_text.append(txt)
                except Exception as exc:
                    warnings.append(f"Could not read {p.name}: {exc}")

    # Also check explicit file paths referenced inside case.json (e.g., starting_svg, source_pdf, data_files)
    seen_paths = {Path(f["path"]).resolve() for f in input_files}
    for k in ("starting_svg", "source_svg", "input_svg", "source_pdf", "paper_pdf", "data_csv"):
        val = case_data.get(k)
        if isinstance(val, str) and val.strip():
            cand = Path(val)
            if not cand.is_absolute():
                cand = input_dir / cand
            if cand.exists() and cand.is_file() and cand.resolve() not in seen_paths:
                seen_paths.add(cand.resolve())
                if cand.suffix.lower() == ".svg":
                    svg_files.append(inspect_svg_file(cand))
                elif cand.suffix.lower() == ".pdf":
                    pi = extract_pdf_text(cand, max_pages=100)
                    indexed_path = None
                    if work_dir and pi.get("full_text"):
                        indexed_path = work_dir / f"{slugify(cand.stem, 'pdf')}_indexed_text.txt"
                        write_text_lf(indexed_path, pi["full_text"] + "\n")
                    rec = {kk: vv for kk, vv in pi.items() if kk != "full_text"}
                    if indexed_path:
                        rec["indexed_text_file"] = str(indexed_path)
                    pdf_files.append(rec)
                    if pi.get("full_text"):
                        all_extracted_text.append(pi["full_text"])
                elif cand.suffix.lower() in (".csv", ".tsv"):
                    tabular_files.append(inspect_tabular_file(cand))

    combined = "\n".join(all_extracted_text)
    preset_key, canvas_override = detect_journal_constraint(combined, case_data)

    # Detect edit vs create mode
    edit_signals = bool(svg_files) or any(
        w in (task_text + " " + str(case_data.get("instruction", "")) + " " + str(case_data.get("mode", ""))).lower()
        for w in ("edit existing", "modify svg", "source-preserving edit", "surgical edit", "revise the svg", "修改现有", "编辑已有")
    )
    detected_mode = "edit" if (svg_files and edit_signals) else "create"

    # Extract output_contract fields if present
    oc = case_data.get("output_contract")
    contract_fields: List[str] = []
    if isinstance(oc, dict):
        if isinstance(oc.get("required_fields"), list):
            contract_fields = [str(x) for x in oc["required_fields"]]
        elif isinstance(oc.get("fields"), list):
            contract_fields = [str(x) for x in oc["fields"]]
        elif isinstance(oc.get("fields"), dict):
            contract_fields = list(oc["fields"].keys())
        elif isinstance(oc.get("properties"), dict):
            contract_fields = list(oc["properties"].keys())
        else:
            contract_fields = [k for k in oc.keys() if k not in ("schema_version", "description", "format")]
    elif isinstance(oc, list):
        contract_fields = [str(x) for x in oc]

    title_hint = str(case_data.get("title") or case_data.get("paper_title") or "").strip()
    if not title_hint and pdf_files:
        first_lines = [ln.strip() for ln in pdf_files[0].get("text_excerpt", "").splitlines() if ln.strip() and not ln.startswith("---")]
        if first_lines:
            title_hint = first_lines[0][:90]

    case_id = str(case_data.get("case_id") or case_data.get("id") or input_dir.name or "case_unknown")

    return {
        "case_id": case_id,
        "detected_mode": detected_mode,
        "detected_journal_preset": preset_key,
        "detected_canvas_override": canvas_override,
        "resolved_journal_spec": resolve_journal_spec(preset_key, canvas_override),
        "title_hint": title_hint,
        "contains_cjk": has_cjk(combined),
        "output_contract_fields": contract_fields,
        "renderers": detect_available_renderers(),
        "input_files": input_files,
        "pdf_files": pdf_files,
        "tabular_files": tabular_files,
        "svg_files": svg_files,
        "svg_inventory": svg_files[0] if svg_files else None,
        "text_files": text_files,
        "extracted_quantitative_claims": extract_quantitative_claims(combined),
        "warnings": warnings,
        "available_presets": sorted(load_journal_specs()["presets"].keys()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Harbor graphical abstract case inputs and optionally emit draft_ga_spec.json.")
    parser.add_argument("--input-dir", default="/input", help="Directory containing case.json, task.md, and source files.")
    parser.add_argument("--case-json", default=None, help="Explicit path to case.json.")
    parser.add_argument("--task-md", default=None, help="Explicit path to task.md.")
    parser.add_argument("--out", default="/app/work/inspection_summary.json", help="Output path for inspection summary JSON.")
    parser.add_argument("--emit-skeleton", default=None, help="Optional path to emit a source-grounded draft_ga_spec.json.")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    summary = inspect_case(
        Path(args.input_dir),
        Path(args.case_json) if args.case_json else None,
        Path(args.task_md) if args.task_md else None,
        work_dir=out_path.parent,
    )
    write_json(out_path, summary)
    if args.emit_skeleton:
        skeleton = build_draft_skeleton(summary)
        write_json(Path(args.emit_skeleton), skeleton)

    print(
        f"[INSPECT] case_id={summary['case_id']} mode={summary['detected_mode']} "
        f"preset={summary['detected_journal_preset']} "
        f"canvas={summary['resolved_journal_spec']['width_px']}x{summary['resolved_journal_spec']['height_px']} "
        f"renderer={summary['renderers']['preferred_backend']} "
        f"pdfs={len(summary['pdf_files'])} tables={len(summary['tabular_files'])} svgs={len(summary['svg_files'])}"
    )
    if summary["output_contract_fields"]:
        print(f"[INSPECT] output_contract fields ({len(summary['output_contract_fields'])}): {', '.join(summary['output_contract_fields'])}")
    if summary["warnings"]:
        for w in summary["warnings"]:
            print(f"[INSPECT_WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
