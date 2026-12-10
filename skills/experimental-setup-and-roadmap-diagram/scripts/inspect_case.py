#!/usr/bin/env python3
"""Step 1 Case Inspector: parses /input/case.json, task.md, PDFs, text/CSV/JSON, and existing SVGs,
and optionally emits a pre-populated Entity-Connection-Step-Flow draft_diagram_spec.json or draft_edit_ops.json."""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common import (
    canonical_xml_hash,
    discover_font_stack,
    extract_contract_keys,
    extract_parameters_from_text,
    read_json,
    write_json,
)


# Keyword heuristics to pre-detect scientific apparatus symbols from real input text
INSTRUMENT_KEYWORDS: List[Tuple[str, str]] = [
    (r"\b(?:diode\s+laser|cw\s+laser|pulsed\s+laser|laser|激光器|光源)\b", "laser"),
    (r"\b(?:objective\s+lens|convex\s+lens|collimating\s+lens|focusing\s+lens|lens|透镜|物镜)\b", "lens"),
    (r"\b(?:dichroic\s+mirror|dichroic|二向色镜)\b", "dichroic"),
    (r"\b(?:beam\s*splitter|分光镜|分束镜)\b", "beam_splitter"),
    (r"\b(?:mirror|reflector|反射镜)\b", "mirror"),
    (r"\b(?:prism|棱镜)\b", "prism"),
    (r"\b(?:grating|光栅)\b", "grating"),
    (r"\b(?:spectrometer|spectrograph|monochromator|raman|ftir|光谱仪|质谱仪)\b", "spectrometer"),
    (r"\b(?:photodiode|detector|ccd|pmt|camera|sensor|探测器|传感器)\b", "detector"),
    (r"\b(?:mass\s+flow\s+controller|mfc|质量流量计|流量控制器)\b", "mfc"),
    (r"\b(?:gas\s+cylinder|cylinder|气瓶|储气罐)\b", "gas_cylinder"),
    (r"\b(?:syringe\s+pump|注射泵)\b", "syringe_pump"),
    (r"\b(?:vacuum\s+pump|peristaltic\s+pump|pump|真空泵|蠕动泵|泵)\b", "pump"),
    (r"\b(?:solenoid\s+valve|check\s+valve|valve|阀门|电磁阀|减压阀)\b", "valve"),
    (r"\b(?:cold\s+trap|filter|scrubber|membrane|冷阱|过滤器|滤膜)\b", "filter"),
    (r"\b(?:tube\s+furnace|furnace|heater|oven|管式炉|加热炉|马弗炉)\b", "furnace"),
    (r"\b(?:cryostat|chiller|dewar|低温恒温器|冷却器)\b", "cryostat"),
    (r"\b(?:electrochemical\s+cell|h-cell|flow\s+cell|electrolyzer|电解池|电化学池|三电极)\b", "electrode_cell"),
    (r"\b(?:microfluidic|微流控芯片|微流控)\b", "microfluidic_chip"),
    (r"\b(?:reactor|reaction\s+chamber|vacuum\s+chamber|autoclave|反应器|反应腔|反应釜)\b", "reactor"),
    (r"\b(?:sample\s+stage|stage|sample\s+holder|样品台|载物台)\b", "sample_stage"),
    (r"\b(?:potentiostat|power\s+supply|dc\s+supply|source\s+meter|电化学工作站|稳压电源|电源)\b", "power_supply"),
    (r"\b(?:oscilloscope|lock-in|示波器|锁相放大器)\b", "oscilloscope"),
    (r"\b(?:daq|data\s+acquisition|controller|workstation|computer|数据采集|控制器|计算机)\b", "daq_pc"),
    (r"\b(?:bioreactor|fermenter|生物反应器|发酵罐)\b", "bioreactor"),
    (r"\b(?:incubator|shaker|培养箱|摇床)\b", "incubator"),
    (r"\b(?:centrifuge|离心机)\b", "centrifuge"),
    (r"\b(?:microscope|confocal|sem|tem|显微镜)\b", "microscope"),
    (r"\b(?:microplate|well\s*plate|96-well|酶标板|微孔板)\b", "well_plate"),
    (r"\b(?:hplc|chromatography|gc-ms|lc-ms|色谱柱|色谱仪)\b", "chromatography"),
    (r"\b(?:thermocycler|pcr|qpcr|热循环仪)\b", "thermocycler"),
    (r"\b(?:cell\s+culture|petri|organoid|hepg2|hek293|hela|细胞培养|培养皿)\b", "cell_culture"),
    (r"\b(?:plasma\s+membrane|lipid\s+bilayer|transmembrane|细胞膜|磷脂双分子层)\b", "membrane_zone"),
    (r"\b(?:kinase|receptor|protein|antibody|enzyme|phosphorylat|激酶|受体|蛋白|抗体)\b", "protein_node"),
    (r"\b(?:promoter|gene\s+expression|transcription|mrna|dna|基因位点|启动子|转录)\b", "gene_locus"),
    (r"\b(?:exhaust|waste|vent|fume\s+hood|尾气处理|废液|排气)\b", "waste_exhaust"),
]


def _extract_pdf_text(pdf_path: Path, max_pages: int = 100) -> Dict[str, Any]:
    """Extract text page-by-page using PyMuPDF -> pypdf -> pdftotext, handling corrupt/encrypted PDFs honestly."""
    result: Dict[str, Any] = {
        "file": str(pdf_path),
        "extractor": "none",
        "ok": False,
        "page_count": 0,
        "pages": [],
        "error": "",
    }
    if not pdf_path.exists():
        result["error"] = "File not found"
        return result

    # Tier 1: PyMuPDF
    try:
        import pymupdf  # type: ignore

        doc = pymupdf.open(str(pdf_path))
        if doc.is_encrypted:
            result["error"] = "Encrypted PDF cannot be opened without password"
            doc.close()
            return result
        result["extractor"] = "pymupdf"
        result["page_count"] = len(doc)
        for i in range(min(len(doc), max_pages)):
            txt = doc[i].get_text("text") or ""
            result["pages"].append({"page": i + 1, "text": txt})
        doc.close()
        result["ok"] = True
        return result
    except Exception as exc:
        pymupdf_err = str(exc)

    # Tier 2: pypdf
    try:
        import pypdf  # type: ignore

        reader = pypdf.PdfReader(str(pdf_path))
        if reader.is_encrypted:
            result["error"] = "Encrypted PDF cannot be opened without password"
            return result
        result["extractor"] = "pypdf"
        result["page_count"] = len(reader.pages)
        for i in range(min(len(reader.pages), max_pages)):
            txt = reader.pages[i].extract_text() or ""
            result["pages"].append({"page": i + 1, "text": txt})
        result["ok"] = True
        return result
    except Exception as exc:
        pypdf_err = str(exc)

    # Tier 3: pdftotext CLI
    if shutil.which("pdftotext"):
        try:
            proc = subprocess.run(
                ["pdftotext", str(pdf_path), "-"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                result["extractor"] = "pdftotext"
                raw_pages = proc.stdout.split("\x0c")
                result["page_count"] = len([p for p in raw_pages if p.strip()]) or 1
                for i, ptxt in enumerate(raw_pages[:max_pages]):
                    if ptxt.strip():
                        result["pages"].append({"page": i + 1, "text": ptxt})
                result["ok"] = True
                return result
        except Exception as exc:
            result["error"] = f"pdftotext failed: {exc}"
            return result

    result["error"] = f"PDF extraction failed (pymupdf: {pymupdf_err}; pypdf: {pypdf_err})"
    return result


def _parse_style_dict(style_str: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for part in (style_str or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _parse_translate_xy(transform: str) -> Tuple[float, float]:
    if not transform:
        return 0.0, 0.0
    tx, ty = 0.0, 0.0
    for m in re.finditer(r"translate\(\s*([-+]?\d+(?:\.\d+)?)\s*(?:[,\s]\s*([-+]?\d+(?:\.\d+)?))?\s*\)", transform):
        tx += float(m.group(1))
        ty += float(m.group(2) or 0.0)
    for m in re.finditer(
        r"matrix\(\s*[-+]?\d+(?:\.\d+)?[\s,]+[-+]?\d+(?:\.\d+)?[\s,]+[-+]?\d+(?:\.\d+)?[\s,]+[-+]?\d+(?:\.\d+)?[\s,]+([-+]?\d+(?:\.\d+)?)[\s,]+([-+]?\d+(?:\.\d+)?)\s*\)",
        transform,
    ):
        tx += float(m.group(1))
        ty += float(m.group(2))
    return tx, ty


def _inspect_svg(svg_path: Path) -> Dict[str, Any]:
    """Forensic external SVG DOM inventory: viewBox, <style> classes, fonts, markers, <g> layers,
    <text>/<tspan> coordinates & styles, and <path>/<line> vector primitives."""
    info: Dict[str, Any] = {
        "file": str(svg_path),
        "ok": False,
        "viewBox": "",
        "width": "",
        "height": "",
        "css_classes": [],
        "styles_excerpt": "",
        "fonts_used": [],
        "markers": [],
        "defs_ids": [],
        "layers": [],
        "all_groups": [],
        "text_elements": [],
        "tspan_elements": [],
        "vector_summary": {"path": 0, "line": 0, "polyline": 0, "polygon": 0, "rect": 0, "circle": 0, "ellipse": 0},
        "sample_vectors": [],
        "entity_ids": [],
        "flow_ids": [],
        "error": "",
    }
    try:
        tree = ET.parse(str(svg_path))
        root = tree.getroot()
        info["viewBox"] = root.attrib.get("viewBox", "")
        info["width"] = root.attrib.get("width", "")
        info["height"] = root.attrib.get("height", "")

        def _tag(el: ET.Element) -> str:
            return el.tag.split("}")[-1] if "}" in el.tag else el.tag

        def _inkscape_label(el: ET.Element) -> str:
            for k, v in el.attrib.items():
                if k.endswith("}label") or k == "inkscape:label":
                    return v
            return ""

        css_chunks: List[str] = []
        css_classes_set: set = set()
        fonts_set: set = set()

        for child_idx, child in enumerate(root):
            if _tag(child) == "g":
                lid = child.attrib.get("id") or f"__anon_g_{child_idx}"
                info["layers"].append({
                    "id": lid,
                    "inkscape_label": _inkscape_label(child),
                    "class": child.attrib.get("class", ""),
                    "transform": child.attrib.get("transform", ""),
                    "child_count": len(list(child)),
                    "canonical_sha256": canonical_xml_hash(child),
                })

        def _walk(el: ET.Element, ox: float, oy: float, parent_g: str, depth: int) -> None:
            t = _tag(el)
            tr = el.attrib.get("transform", "")
            dx, dy = _parse_translate_xy(tr)
            cx, cy = ox + dx, oy + dy
            st = _parse_style_dict(el.attrib.get("style", ""))
            cur_g = parent_g

            ff = el.attrib.get("font-family") or st.get("font-family") or ""
            if ff:
                for fam in ff.split(","):
                    fs = fam.strip().strip("'\"")
                    if fs:
                        fonts_set.add(fs)

            if t == "style":
                css_txt = "".join(el.itertext()).strip()
                if css_txt:
                    css_chunks.append(css_txt)
                    for m in re.finditer(r"\.([A-Za-z_][A-Za-z0-9_\-]*)", css_txt):
                        css_classes_set.add(m.group(1))
                    for m in re.finditer(r"font-family\s*:\s*([^;}\n]+)", css_txt, re.IGNORECASE):
                        for fam in m.group(1).split(","):
                            fs = fam.strip().strip("'\"")
                            if fs:
                                fonts_set.add(fs)
            elif t == "marker":
                info["markers"].append({
                    "id": el.attrib.get("id", ""),
                    "orient": el.attrib.get("orient", ""),
                    "viewBox": el.attrib.get("viewBox", ""),
                })
            elif t == "defs":
                for dch in el:
                    if dch.attrib.get("id"):
                        info["defs_ids"].append({"tag": _tag(dch), "id": dch.attrib["id"]})
            elif t == "g":
                gid = el.attrib.get("id", "")
                ilbl = _inkscape_label(el)
                cur_g = gid or ilbl or parent_g
                if len(info["all_groups"]) < 120:
                    info["all_groups"].append({
                        "id": gid,
                        "inkscape_label": ilbl,
                        "class": el.attrib.get("class", ""),
                        "transform": tr,
                        "parent_g_id": parent_g,
                        "depth": depth,
                        "child_count": len(list(el)),
                    })
                eid = el.attrib.get("data-entity-id")
                fid = el.attrib.get("data-flow-id")
                if eid:
                    info["entity_ids"].append(eid)
                if fid:
                    info["flow_ids"].append(fid)
            elif t == "text":
                txt = "".join(el.itertext()).strip()
                x_raw = el.attrib.get("x", "")
                y_raw = el.attrib.get("y", "")
                try:
                    abs_x = round(float(x_raw.split()[0]) + cx, 1) if x_raw else round(cx, 1)
                    abs_y = round(float(y_raw.split()[0]) + cy, 1) if y_raw else round(cy, 1)
                except Exception:
                    abs_x, abs_y = round(cx, 1), round(cy, 1)
                fsize = el.attrib.get("font-size") or st.get("font-size") or ""
                fill_c = el.attrib.get("fill") or st.get("fill") or ""
                if txt:
                    info["text_elements"].append({
                        "id": el.attrib.get("id", ""),
                        "text": txt,
                        "x": x_raw,
                        "y": y_raw,
                        "abs_x": abs_x,
                        "abs_y": abs_y,
                        "font_size": fsize,
                        "fill": fill_c,
                        "font_family": ff,
                        "parent_g_id": parent_g,
                    })
                # Also record individual <tspan> children for granular surgical editing
                for tsp in el.iter():
                    if _tag(tsp) == "tspan":
                        ttxt = (tsp.text or "").strip()
                        if ttxt:
                            tst = _parse_style_dict(tsp.attrib.get("style", ""))
                            info["tspan_elements"].append({
                                "id": tsp.attrib.get("id", ""),
                                "parent_text_id": el.attrib.get("id", ""),
                                "parent_g_id": parent_g,
                                "text": ttxt,
                                "x": tsp.attrib.get("x", x_raw),
                                "y": tsp.attrib.get("y", y_raw),
                                "font_size": tsp.attrib.get("font-size") or tst.get("font-size") or fsize,
                                "fill": tsp.attrib.get("fill") or tst.get("fill") or fill_c,
                            })
            elif t in info["vector_summary"]:
                info["vector_summary"][t] += 1
                if t in ("path", "line", "polyline", "polygon") and len(info["sample_vectors"]) < 45:
                    info["sample_vectors"].append({
                        "tag": t,
                        "id": el.attrib.get("id", ""),
                        "class": el.attrib.get("class", ""),
                        "parent_g_id": parent_g,
                        "stroke": el.attrib.get("stroke") or st.get("stroke") or "",
                        "fill": el.attrib.get("fill") or st.get("fill") or "",
                        "marker_end": el.attrib.get("marker-end") or st.get("marker-end") or "",
                        "d_preview": (el.attrib.get("d", "")[:80] if t == "path" else ""),
                        "coords": (
                            f"({el.attrib.get('x1','')},{el.attrib.get('y1','')})->({el.attrib.get('x2','')},{el.attrib.get('y2','')})"
                            if t == "line"
                            else ""
                        ),
                    })

            for ch in el:
                _walk(ch, cx, cy, cur_g, depth + 1)

        _walk(root, 0.0, 0.0, "", 0)
        info["css_classes"] = sorted(css_classes_set)
        info["styles_excerpt"] = "\n".join(css_chunks)[:2000]
        info["fonts_used"] = sorted(fonts_set)
        info["ok"] = True
    except Exception as exc:
        info["error"] = f"Invalid or unreadable SVG XML: {exc}"
    return info


def _extract_unit_from_col(col_name: str) -> str:
    m = re.search(r"[\(\[]([^\)\]]{1,18})[\)\]]", col_name or "")
    return m.group(1).strip() if m else ""


def _summarize_tabular_rows(rows: List[Dict[str, Any]], file_path: Path, rel: str) -> Dict[str, Any]:
    cols = list(rows[0].keys()) if rows else []
    num_cols: List[str] = []
    column_stats: Dict[str, Dict[str, Any]] = {}
    for c in cols:
        nums: List[float] = []
        non_empty = 0
        for r in rows:
            raw_v = str(r.get(c, "")).strip()
            if not raw_v or raw_v.lower() in ("na", "nan", "null", "none", "-"):
                continue
            non_empty += 1
            try:
                nums.append(float(raw_v))
            except Exception:
                pass
        if non_empty > 0 and len(nums) >= max(1, int(non_empty * 0.7)):
            num_cols.append(c)
            n = len(nums)
            mean_v = statistics.mean(nums)
            sd_v = statistics.stdev(nums) if n >= 2 else 0.0
            sem_v = sd_v / math.sqrt(n) if n >= 2 else 0.0
            med_v = statistics.median(nums)
            column_stats[c] = {
                "n": n,
                "mean": round(mean_v, 4),
                "sd": round(sd_v, 4),
                "sem": round(sem_v, 4),
                "median": round(med_v, 4),
                "min": round(min(nums), 4),
                "max": round(max(nums), 4),
                "unit": _extract_unit_from_col(c),
            }
    return {
        "file": str(file_path),
        "relative_path": rel,
        "row_count": len(rows),
        "columns": cols,
        "numeric_columns": num_cols,
        "column_stats": column_stats,
        "sample_rows": rows[:4],
    }


def _read_xlsx_rows(xlsx_path: Path) -> List[Dict[str, Any]]:
    """Read first sheet of an .xlsx workbook via openpyxl or stdlib zipfile+XML fallback."""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(str(xlsx_path), data_only=True, read_only=True)
        ws = wb.active
        raw_rows = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        if len(raw_rows) < 2:
            return []
        headers = [str(h or f"col_{i}").strip() for i, h in enumerate(raw_rows[0])]
        return [
            {headers[i]: ("" if i >= len(r) or r[i] is None else str(r[i])) for i in range(len(headers))}
            for r in raw_rows[1:]
            if any(v is not None and str(v).strip() != "" for v in r)
        ]
    except Exception:
        pass
    # Pure-stdlib XLSX reader fallback
    try:
        with zipfile.ZipFile(str(xlsx_path), "r") as zf:
            shared: List[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                sroot = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for si in sroot.iter():
                    if si.tag.endswith("}si") or si.tag == "si":
                        shared.append("".join(si.itertext()))
            sheet_name = next((n for n in sorted(zf.namelist()) if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")), None)
            if not sheet_name:
                return []
            sh_root = ET.fromstring(zf.read(sheet_name))
            raw_rows_list: List[List[str]] = []
            for row_el in sh_root.iter():
                if row_el.tag.endswith("}row") or row_el.tag == "row":
                    vals: List[str] = []
                    for c_el in row_el:
                        t_attr = c_el.attrib.get("t", "")
                        v_el = next((ch for ch in c_el if ch.tag.endswith("}v") or ch.tag == "v"), None)
                        txt = (v_el.text or "") if v_el is not None else "".join(c_el.itertext())
                        if t_attr == "s" and txt.isdigit() and int(txt) < len(shared):
                            txt = shared[int(txt)]
                        vals.append(txt.strip())
                    if any(vals):
                        raw_rows_list.append(vals)
            if len(raw_rows_list) < 2:
                return []
            headers = [h or f"col_{i}" for i, h in enumerate(raw_rows_list[0])]
            return [{headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))} for r in raw_rows_list[1:]]
    except Exception:
        return []


def _detect_mode_and_type(task_text: str, case_data: Dict[str, Any], svg_files: List[Path]) -> Tuple[str, str]:
    blob = (task_text + "\n" + json.dumps(case_data, ensure_ascii=False)).lower()
    is_edit = bool(svg_files) and any(
        kw in blob
        for kw in ["edit", "modify", "update", "revise", "source-preserving", "修改", "编辑", "修订", "替换", "调整现有"]
    )
    mode = "edit" if is_edit else "build"

    if any(kw in blob for kw in ["roadmap", "technical route", "milestone", "phase 1", "技术路线", "阶段目标", "里程碑"]):
        dtype = "technical_roadmap"
    elif any(kw in blob for kw in ["flowchart", "protocol", "step 1", "步骤顺序", "工艺流程", "流程图"]):
        dtype = "process_flow"
    else:
        dtype = "apparatus"
    return mode, dtype


def _extract_candidate_phases(full_text: str) -> List[Dict[str, Any]]:
    phases: List[Dict[str, Any]] = []
    seen = set()
    pat = re.compile(
        r"(?:^|\n)\s*(?:#{1,4}\s*)?((?:Phase|Stage|Step|WP|Work\s+Package)\s*\d+|第[一二三四五六七八九十\d]+[阶段步]|阶段\s*\d+)[:：.\-\s]+([^\n]{3,80})",
        re.IGNORECASE,
    )
    for m in pat.finditer(full_text):
        pnum = m.group(1).strip()
        plbl = m.group(2).strip().rstrip("。. ")
        key = (pnum.lower(), plbl.lower())
        if key in seen:
            continue
        seen.add(key)
        phases.append({
            "id": f"phase_{len(phases) + 1}",
            "phase_number": str(len(phases) + 1),
            "label": plbl,
            "objective": "",
            "deliverables": [],
            "source_ref": {"file": "extracted_text", "location": pnum, "quote": m.group(0).strip()[:120]},
        })
        if len(phases) >= 6:
            break
    return phases


def _extract_candidate_entities(full_text: str, source_file: str) -> List[Dict[str, Any]]:
    entities: List[Dict[str, Any]] = []
    seen_sym = set()
    for pattern, sym in INSTRUMENT_KEYWORDS:
        m = re.search(pattern, full_text, re.IGNORECASE)
        if m and sym not in seen_sym:
            seen_sym.add(sym)
            matched = m.group(0).strip()
            start = max(0, m.start() - 40)
            end = min(len(full_text), m.end() + 70)
            ctx = " ".join(full_text[start:end].split())
            local_params = extract_parameters_from_text(ctx, source_file=source_file, location="context")
            entities.append({
                "id": f"{sym}_{len(entities) + 1}",
                "label": matched.title() if matched.isascii() else matched,
                "symbol": sym,
                "parameters": [{"name": "", "value": p["value"], "unit": p["unit"], "raw": p["raw"]} for p in local_params[:2]],
                "source_ref": {"file": source_file, "location": "auto-detected", "quote": ctx[:120]},
            })
            if len(entities) >= 12:
                break
    return entities


def inspect_case(
    input_dir: Path,
    work_dir: Path,
    emit_skeleton: bool = False,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    case_json_path = input_dir / "case.json"
    task_md_path = input_dir / "task.md"

    case_data: Dict[str, Any] = {}
    warnings: List[str] = []
    errors: List[str] = []

    if case_json_path.exists():
        try:
            case_data = read_json(case_json_path)
        except Exception as exc:
            errors.append(f"Failed to parse case.json: {exc}")
    else:
        warnings.append("case.json not found in input directory")

    task_text = ""
    if task_md_path.exists():
        try:
            task_text = task_md_path.read_text(encoding="utf-8", errors="replace")
        except Exception as exc:
            errors.append(f"Failed to read task.md: {exc}")

    # Discover all input files cleanly
    all_files = sorted([p for p in input_dir.rglob("*") if p.is_file()]) if input_dir.exists() else []
    pdf_reports: List[Dict[str, Any]] = []
    svg_reports: List[Dict[str, Any]] = []
    text_sources: List[Dict[str, Any]] = []
    data_tables: List[Dict[str, Any]] = []
    all_extracted_params: List[Dict[str, Any]] = []
    combined_text_parts: List[str] = []
    if task_text:
        combined_text_parts.append(task_text)
        all_extracted_params.extend(extract_parameters_from_text(task_text, source_file="task.md", location="task"))

    for fpath in all_files:
        rel = str(fpath.relative_to(input_dir)).replace("\\", "/")
        ext = fpath.suffix.lower()
        if fpath.name in ("case.json", "task.md"):
            continue
        if ext == ".pdf":
            rep = _extract_pdf_text(fpath, max_pages=100)
            rep["relative_path"] = rel
            rep["indexed_text_path"] = ""
            if not rep["ok"]:
                warnings.append(f"PDF warning ({rel}): {rep['error']}")
            else:
                indexed_chunks: List[str] = []
                total_pg = rep["page_count"]
                for pg in rep["pages"]:
                    pg_hdr = f"=== Page {pg['page']} / {total_pg} ({rel}) ==="
                    indexed_chunks.append(f"{pg_hdr}\n{pg['text'].strip()}")
                    combined_text_parts.append(pg["text"])
                    all_extracted_params.extend(
                        extract_parameters_from_text(pg["text"], source_file=rel, location=f"page {pg['page']}")
                    )
                safe_stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", fpath.stem).strip("_") or "document"
                idx_file = work_dir / f"{safe_stem}_indexed_text.txt"
                idx_file.write_text("\n\n".join(indexed_chunks) + "\n", encoding="utf-8")
                rep["indexed_text_path"] = str(idx_file)
            pdf_reports.append(rep)
        elif ext == ".svg":
            srep = _inspect_svg(fpath)
            srep["relative_path"] = rel
            srep["inventory_path"] = ""
            if not srep["ok"]:
                warnings.append(f"SVG warning ({rel}): {srep['error']}")
            else:
                safe_stem = re.sub(r"[^A-Za-z0-9_\-]+", "_", fpath.stem).strip("_") or "figure"
                inv_file = work_dir / f"{safe_stem}_svg_inventory.json"
                write_json(inv_file, srep)
                srep["inventory_path"] = str(inv_file)
            svg_reports.append(srep)
        elif ext == ".xlsx":
            xrows = _read_xlsx_rows(fpath)
            if xrows:
                data_tables.append(_summarize_tabular_rows(xrows, fpath, rel))
            else:
                warnings.append(f"XLSX warning ({rel}): no tabular rows extracted")
        elif ext in (".md", ".txt", ".json", ".csv", ".tsv", ".yaml", ".yml"):
            try:
                content = fpath.read_text(encoding="utf-8", errors="replace")
                text_sources.append({
                    "file": str(fpath),
                    "relative_path": rel,
                    "chars": len(content),
                    "preview": content[:600],
                })
                combined_text_parts.append(content[:30000])
                all_extracted_params.extend(extract_parameters_from_text(content[:30000], source_file=rel, location="text"))
                if ext in (".csv", ".tsv"):
                    delim = "\t" if ext == ".tsv" else ","
                    rows = list(csv.DictReader(io.StringIO(content), delimiter=delim))
                    if rows:
                        data_tables.append(_summarize_tabular_rows(rows, fpath, rel))
                elif ext == ".json":
                    try:
                        jobj = json.loads(content)
                        jrows = jobj if isinstance(jobj, list) else (
                            next((jobj[k] for k in ("data", "rows", "records") if isinstance(jobj, dict) and isinstance(jobj.get(k), list)), [])
                        )
                        if jrows and isinstance(jrows[0], dict):
                            data_tables.append(_summarize_tabular_rows(jrows, fpath, rel))
                    except Exception:
                        pass
            except Exception as exc:
                warnings.append(f"Could not read {rel}: {exc}")

    svg_files = [Path(s["file"]) for s in svg_reports if s["ok"]]
    mode, diagram_type = _detect_mode_and_type(task_text, case_data, svg_files)
    contract_keys = extract_contract_keys(case_data)
    fonts = discover_font_stack()

    combined_text = "\n\n".join(combined_text_parts)
    candidate_entities = _extract_candidate_entities(combined_text, source_file=all_files[0].name if all_files else "input")
    candidate_phases = _extract_candidate_phases(combined_text)

    manifest = {
        "case_id": case_data.get("case_id") or case_data.get("id") or input_dir.name,
        "recommended_mode": mode,
        "recommended_diagram_type": diagram_type,
        "output_contract_keys": contract_keys,
        "font_environment": fonts,
        "input_files": [str(p.relative_to(input_dir)).replace("\\", "/") for p in all_files],
        "pdfs": [
            {
                "relative_path": r["relative_path"],
                "ok": r["ok"],
                "extractor": r["extractor"],
                "page_count": r["page_count"],
                "indexed_pages": len(r["pages"]),
                "indexed_text_path": r.get("indexed_text_path", ""),
                "error": r["error"],
                "excerpt": (r["pages"][0]["text"][:800] if r["pages"] else ""),
            }
            for r in pdf_reports
        ],
        "svgs": svg_reports,
        "svg_inventory": [
            {
                "relative_path": s.get("relative_path", ""),
                "ok": s.get("ok", False),
                "inventory_path": s.get("inventory_path", ""),
                "viewBox": s.get("viewBox", ""),
                "layer_ids": [lay["id"] for lay in s.get("layers", [])],
                "css_classes": s.get("css_classes", [])[:20],
                "fonts_used": s.get("fonts_used", [])[:12],
                "marker_ids": [m["id"] for m in s.get("markers", []) if m.get("id")],
                "text_count": len(s.get("text_elements", [])),
                "tspan_count": len(s.get("tspan_elements", [])),
                "vector_summary": s.get("vector_summary", {}),
            }
            for s in svg_reports
        ],
        "text_sources": text_sources,
        "data_tables": data_tables,
        "extracted_parameters": all_extracted_params[:60],
        "candidate_entities": candidate_entities,
        "candidate_phases": candidate_phases,
        "warnings": warnings,
        "errors": errors,
    }

    manifest_path = work_dir / "case_manifest.json"
    write_json(manifest_path, manifest)

    # Save full extracted text dump to work/extracted_sources.txt for easy LLM reading
    if combined_text.strip():
        (work_dir / "extracted_sources.txt").write_text(combined_text[:200000], encoding="utf-8")

    skeleton_path = None
    if emit_skeleton:
        if mode == "edit" and svg_files:
            primary_svg_rep = next((s for s in svg_reports if s["ok"]), svg_reports[0])
            edit_skeleton = {
                "source_svg": str(svg_files[0]),
                "notes": "Clean edit skeleton. Populate operations strictly from verified source revision instructions.",
                "preserve_untouched_layers": True,
                "operations": [],
                "_suggested_repairs_hint": {
                    "available_layers": [lay["id"] for lay in primary_svg_rep.get("layers", []) if lay.get("id")],
                    "available_entity_ids": primary_svg_rep.get("entity_ids", [])[:20],
                    "available_flow_ids": primary_svg_rep.get("flow_ids", [])[:20],
                    "sample_text_nodes": [t["text"] for t in primary_svg_rep.get("text_elements", [])[:12]],
                    "supported_ops": [
                        "replace_text", "update_parameter", "update_style", "switch_palette",
                        "add_entity", "add_flow", "reverse_flow", "translate_element", "remove_element",
                    ],
                },
                "source_facts": [
                    {"value": p["value"], "unit": p["unit"], "raw": p["raw"], "source_ref": p["source_ref"]}
                    for p in all_extracted_params[:30]
                ],
            }
            skeleton_path = work_dir / "draft_edit_ops.json"
            write_json(skeleton_path, edit_skeleton)
        else:
            # Build draft_diagram_spec.json pre-populated with extracted entities/phases & source facts
            draft_flows = []
            if len(candidate_entities) >= 2:
                for i in range(len(candidate_entities) - 1):
                    draft_flows.append({
                        "id": f"flow_{i + 1}",
                        "source": candidate_entities[i]["id"],
                        "target": candidate_entities[i + 1]["id"],
                        "modality": "workflow_sequence" if diagram_type != "apparatus" else "fluid_gas_flow",
                        "label": "",
                        "source_ref": {"file": "VERIFY_FROM_SOURCE", "location": "", "quote": ""},
                    })

            draft_spec = {
                "diagram_type": diagram_type,
                "title": case_data.get("title") or "VERIFY_TITLE_FROM_SOURCE",
                "subtitle": "Draft IR skeleton — verify every entity, flow direction, and numeric/unit parameter against source materials",
                "palette": "okabe_ito",
                "language": "bilingual",
                "direction": "horizontal",
                "zones": candidate_phases,
                "entities": candidate_entities or [
                    {
                        "id": "ent_1",
                        "label": "Replace with Verified Entity 1",
                        "symbol": "reactor" if diagram_type == "apparatus" else "milestone_card",
                        "step_number": "1",
                        "parameters": [],
                        "source_ref": {"file": "task.md", "location": "", "quote": ""},
                    }
                ],
                "flows": draft_flows,
                "uncertainties": [],
                "source_materials": [{"file": f} for f in manifest["input_files"]],
                "source_facts": [
                    {"value": p["value"], "unit": p["unit"], "raw": p["raw"], "source_ref": p["source_ref"]}
                    for p in all_extracted_params[:30]
                ],
            }
            if data_tables:
                dt = data_tables[0]
                x_c = next((c for c in dt["columns"] if c not in dt["numeric_columns"]), dt["columns"][0])
                y_cs = [c for c in dt["numeric_columns"] if c != x_c][:2] or dt["columns"][1:2]
                draft_spec["data_panel"] = {
                    "panel_label": "(b)",
                    "main_panel_label": "(a)",
                    "title": f"Measured Data ({dt['relative_path']})",
                    "chart_type": "bar",
                    "source_file": dt["file"],
                    "x_col": x_c,
                    "y_cols": y_cs,
                    "x_label": x_c,
                    "y_label": y_cs[0] if y_cs else "Value",
                    "position": "right",
                    "source_ref": {"file": dt["relative_path"], "location": "table", "quote": f"{dt['row_count']} rows"},
                }
            skeleton_path = work_dir / "draft_diagram_spec.json"
            write_json(skeleton_path, draft_spec)

    manifest["skeleton_path"] = str(skeleton_path) if skeleton_path else ""
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect Harbor input case and optionally emit IR/edit skeleton.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json, task.md, PDFs, SVGs.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory for manifest and draft skeleton.")
    parser.add_argument("--emit-skeleton", action="store_true", help="Emit pre-populated draft_diagram_spec.json or draft_edit_ops.json.")
    args = parser.parse_args()

    res = inspect_case(Path(args.input_dir), Path(args.work_dir), emit_skeleton=args.emit_skeleton)
    print(
        f"[INSPECT_OK] case_id={res['case_id']} mode={res['recommended_mode']} "
        f"diagram_type={res['recommended_diagram_type']} files={len(res['input_files'])} "
        f"params={len(res['extracted_parameters'])} contract_keys={res['output_contract_keys']}"
    )
    if res["skeleton_path"]:
        print(f"[SKELETON] {res['skeleton_path']}")
    for w in res["warnings"]:
        print(f"[WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
