#!/usr/bin/env python3
"""Step 1 forensic input inspector and draft figure_spec.json skeleton emitter."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_io import (
    discover_fonts,
    extract_pdf_content,
    has_cjk,
    inspect_plot_script,
    inspect_svg,
    load_json,
    load_table,
    probe_libraries,
    sha256_file,
    write_json,
    write_text,
)

TABULAR_EXTS = {".csv", ".tsv", ".xlsx", ".json"}
DOC_EXTS = {".pdf", ".md", ".txt"}
SVG_EXTS = {".svg"}
SCRIPT_EXTS = {".py", ".r"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}

BIO_ENTITY_RE = re.compile(
    r"\b(?:IL-\d+[a-z]?|TNF-[αa]|IFN-[γg]|TGF-[βb]\d?|NF-[κk]B|p53|TP53|BRCA\d|"
    r"PI3K|AKT\d?|mTORC?\d?|MAPK\d?|ERK\d?/?\d?|STAT\d[a-z]?|JAK\d?|AMPK|ROS|ATP|NADPH?|"
    r"[A-Z][A-Z0-9]{2,7}(?:-[A-Z0-9]{1,4})?|"
    r"[A-Z][a-z]{2,14}\s+[a-z]{4,16})\b"
)

_TITLECASE_STOP_FIRST = {
    "the", "this", "that", "these", "those", "primary", "secondary", "source", "actual",
    "concrete", "real", "original", "final", "initial", "error", "chart", "figure", "table",
    "panel", "axis", "unit", "units", "scale", "model", "models", "method", "methods",
    "result", "results", "sample", "samples", "control", "group", "groups", "value", "values",
    "time", "plot", "plots", "edit", "edits", "export", "exports", "file", "files", "case",
    "task", "note", "notes", "legend", "label", "labels", "title", "caption", "review",
    "output", "input", "format", "formats", "style", "color", "font", "size", "width",
    "height", "report", "check", "status", "change", "record", "records", "version",
    "target", "draft", "data", "scientific", "biological", "experimental", "statistical",
    "please", "ensure", "include", "return", "create", "generate", "provide", "provided",
    "using", "based", "where", "when", "with", "from", "into", "each", "both", "only",
    "must", "should", "does", "never", "always", "all", "any", "for", "and", "but", "not",
    "section", "page", "part", "step", "mode", "path", "type", "name", "list", "summary",
}


def extract_candidate_entities(text: str, limit: int = 30) -> List[str]:
    stop = {
        "THE", "AND", "FOR", "WITH", "FROM", "THAT", "THIS", "CSV", "TSV", "SVG",
        "PDF", "PNG", "DPI", "JSON", "RGB", "CMYK", "FIG", "FIGURE", "TABLE",
        "HTTP", "HTTPS", "URL", "UTF", "API", "LLM", "SKILL", "CASE", "TASK",
        "MEAN", "SEM", "STD", "IQR", "ANOVA", "RMSE", "MAE", "NOTE", "DATA",
        "PPTX", "XLSX", "HTML", "YAML", "TODO", "PASS", "FAIL", "WARN", "TRUE",
        "FALSE", "NONE", "NULL", "AUTO", "EDIT", "MODE", "PATH", "SPEC", "FONT",
        "TEXT", "LINE", "PLOT", "BARS", "AXIS", "UNIT", "STEP", "CODE", "PAGE",
        "SHA", "MD5", "XML", "DOM", "CLI", "OCR", "CJK", "AUC", "ROC", "FPR", "TPR",
    }
    counts: Dict[str, int] = {}
    for m in BIO_ENTITY_RE.finditer(text or ""):
        tok = m.group(0).strip()
        if tok.upper() in stop or len(tok) < 2:
            continue
        if " " in tok:
            first_w, second_w = tok.split(" ", 1)
            if first_w.lower() in _TITLECASE_STOP_FIRST or second_w.lower() in _TITLECASE_STOP_FIRST:
                continue
        counts[tok] = counts.get(tok, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return [k for k, _ in ranked[:limit]]


def discover_input_files(input_dir: Path, explicit_files: Optional[List[str]] = None) -> List[Path]:
    files: List[Path] = []
    seen: set[Path] = set()
    if explicit_files:
        for f in explicit_files:
            p = Path(f).resolve()
            if p.exists() and p.is_file() and p not in seen:
                files.append(p)
                seen.add(p)
    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file() and not any(part.startswith(".") or part == "__pycache__" for part in p.parts):
                rp = p.resolve()
                if rp not in seen:
                    files.append(rp)
                    seen.add(rp)
    return files


def infer_mode(task_text: str, case_obj: Dict[str, Any], tabular_info: List[Dict[str, Any]],
               svg_info: List[Dict[str, Any]], script_info: List[Dict[str, Any]],
               pdf_info: List[Dict[str, Any]]) -> str:
    combined = (task_text + "\n" + json.dumps(case_obj, ensure_ascii=False)).lower()
    edit_hits = sum(kw in combined for kw in ("edit", "modify", "fix", "patch", "修改", "编辑", "修正", "改图", "调样式"))
    diag_hits = sum(kw in combined for kw in ("mechanism", "pathway", "schematic", "flowchart", "workflow", "机制", "示意", "流程", "通路"))
    chart_hits = sum(kw in combined for kw in ("bar", "line", "scatter", "heatmap", "box", "violin", "chart", "plot", "柱状", "折线", "散点", "热图", "箱线", "数据图"))

    if (svg_info or script_info) and edit_hits >= 1:
        return "edit"
    if tabular_info and (chart_hits >= diag_hits or not pdf_info):
        return "chart"
    if pdf_info and diag_hits >= 1 and not tabular_info:
        return "diagram"
    if svg_info:
        return "edit"
    if tabular_info:
        return "chart"
    return "diagram"


def build_skeleton(
    case_id: str,
    mode: str,
    input_dir: Path,
    tabular_info: List[Dict[str, Any]],
    svg_info: List[Dict[str, Any]],
    script_info: List[Dict[str, Any]],
    pdf_info: List[Dict[str, Any]],
    entities: List[str],
    need_cjk: bool,
) -> Dict[str, Any]:
    def rel_str(p: str) -> str:
        try:
            return str(Path(p).resolve().relative_to(input_dir.resolve())).replace("\\", "/")
        except Exception:
            return str(p)

    source_files = [
        rel_str(item["source_path"])
        for bucket in (tabular_info, pdf_info, svg_info, script_info)
        for item in bucket
    ]

    spec: Dict[str, Any] = {
        "mode": mode,
        "case_id": case_id,
        "title": "TODO: Replace with exact scientific figure title",
        "caption": "TODO: State error-bar meaning (e.g., mean +/- SD), sample size n, and source file.",
        "journal": "chinese_journal" if need_cjk else "nature",
        "palette": "okabe_ito",
        "column_layout": "double",
        "source_files": source_files,
        "required_entities": [],
        "_candidate_entities_hint": entities[:12],
        "export": {
            "basename": "figure_main",
            "formats": ["svg", "pdf", "png"],
            "dpi": 300,
            "transparent": False,
            "colorspace": "RGB",
        },
    }

    if mode == "chart":
        panels: List[Dict[str, Any]] = []
        for idx, tbl in enumerate(tabular_info[:4]):
            cols = tbl["columns"]
            num_cols = tbl["numeric_columns"]
            cat_cols = tbl["categorical_columns"]
            x_col = cat_cols[0] if cat_cols else (cols[0] if cols else "")
            y_col = num_cols[0] if num_cols else (cols[1] if len(cols) > 1 else "")
            group_col = cat_cols[1] if len(cat_cols) > 1 else None
            err_col = next((c for c in num_cols if any(k in c.lower() for k in ("sd", "sem", "err", "ci", "std"))), None)
            if err_col == y_col:
                err_col = None

            if cat_cols and num_cols:
                chart_type = "grouped_bar" if group_col else "bar"
            elif len(num_cols) >= 2:
                chart_type = "line"
                x_col = num_cols[0]
                y_col = num_cols[1]
            else:
                chart_type = "bar"

            # Check if replicate rows exist per x_col
            x_unique = tbl["column_stats"].get(x_col, {}).get("unique_count", tbl["row_count"]) if x_col in cat_cols else tbl["row_count"]
            has_replicates = tbl["row_count"] > max(x_unique, 1)

            x_hint = tbl["unit_hints"].get(x_col, {})
            y_hint = tbl["unit_hints"].get(y_col, {})
            panel: Dict[str, Any] = {
                "panel_id": f"panel_{idx}",
                "title": f"Panel {chr(97 + idx)} ({Path(tbl['filename']).stem})",
                "chart_type": chart_type,
                "data_file": rel_str(tbl["source_path"]),
                "x_col": x_col,
                "y_col": y_col,
                "x_label": x_col,
                "y_label": y_col,
                "x_unit": x_hint.get("unit") or "",
                "y_unit": y_hint.get("unit") or "",
                "aggregate": "mean_sd" if (has_replicates and not err_col) else "none",
                "error_type": "SD" if (has_replicates or err_col) else "",
                "show_points": bool(has_replicates and chart_type in {"bar", "grouped_bar", "box", "violin"}),
                "show_n": bool(has_replicates),
            }
            if group_col:
                panel["group_col"] = group_col
            if err_col:
                panel["yerr_col"] = err_col
                panel["aggregate"] = "none"
            if y_col in tbl["column_stats"] and tbl["column_stats"][y_col].get("log_scale_candidate"):
                panel["y_scale"] = "log"
            panels.append(panel)
        spec["panels"] = panels
        spec["layout"] = [1, max(len(panels), 1)]

    elif mode == "diagram":
        spec["diagram"] = {
            "orientation": "TB",
            "show_legend": True,
            "compartments": [
                {"id": "comp_1", "label": "TODO: Compartment / Stage 1", "border_style": "solid"}
            ],
            "nodes": [
                {
                    "id": "node_1",
                    "label": entities[0] if entities else "Entity A",
                    "type": "protein",
                    "compartment": "comp_1",
                    "layer": 0,
                    "source_anchor": {"source_file": source_files[0] if source_files else "", "page": 1, "quote": "TODO"},
                },
                {
                    "id": "node_2",
                    "label": entities[1] if len(entities) > 1 else "Entity B",
                    "type": "process",
                    "compartment": "comp_1",
                    "layer": 1,
                    "source_anchor": {"source_file": source_files[0] if source_files else "", "page": 1, "quote": "TODO"},
                },
            ],
            "edges": [
                {
                    "id": "edge_1",
                    "source": "node_1",
                    "target": "node_2",
                    "relation": "activates",
                    "label": "TODO",
                    "source_anchor": {"source_file": source_files[0] if source_files else "", "page": 1, "quote": "TODO"},
                }
            ],
        }

    elif mode == "edit":
        ed: Dict[str, Any] = {"operations": []}
        if svg_info:
            ed["target_type"] = "svg"
            ed["source_svg"] = rel_str(svg_info[0]["source_path"])
            if svg_info[0].get("rainbow_suspect"):
                ed["operations"].append({
                    "op": "recolor_palette",
                    "palette": "okabe_ito",
                    "reason": "Replace non-colorblind-safe rainbow colors detected during inspection",
                })
            if svg_info[0].get("contains_cjk"):
                ed["operations"].append({
                    "op": "fix_fonts",
                    "reason": "Ensure CJK-capable sans-serif font stack to prevent tofu boxes",
                })
        elif script_info:
            ed["target_type"] = "script"
            ed["source_script"] = rel_str(script_info[0]["source_path"])
            ed["operations"].append({
                "op": "enforce_publication_rcparams",
                "reason": "Guarantee editable SVG/PDF text and >=300 DPI PNG export",
            })
        spec["edit"] = ed

    return spec


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect scientific figure inputs and optionally emit draft_figure_spec.json.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json, task.md, and source materials.")
    parser.add_argument("--work-dir", default="/app/work", help="Working directory to write inspection_report.json and draft_figure_spec.json.")
    parser.add_argument("--files", nargs="*", default=None, help="Optional explicit file paths to inspect in addition to input-dir.")
    parser.add_argument("--emit-skeleton", action="store_true", help="Emit pre-populated draft_figure_spec.json into work-dir.")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    work_dir = Path(args.work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    case_obj: Dict[str, Any] = {}
    case_path = input_dir / "case.json"
    if case_path.exists():
        try:
            case_obj = load_json(case_path)
        except Exception as exc:
            case_obj = {"_parse_error": str(exc)}

    task_text = ""
    task_path = input_dir / "task.md"
    if task_path.exists():
        task_text = task_path.read_text(encoding="utf-8-sig", errors="replace")

    case_id = str(case_obj.get("case_id") or case_obj.get("id") or input_dir.name or "case_unknown")
    output_contract = case_obj.get("output_contract")

    all_files = discover_input_files(input_dir, args.files)
    tabular_info: List[Dict[str, Any]] = []
    pdf_info: List[Dict[str, Any]] = []
    svg_info: List[Dict[str, Any]] = []
    script_info: List[Dict[str, Any]] = []
    doc_snippets: List[Dict[str, Any]] = []
    image_files: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []

    corpus_texts: List[str] = [task_text, json.dumps(case_obj, ensure_ascii=False)]
    source_corpus_texts: List[str] = []

    for p in all_files:
        if p.name in {"case.json", "task.md"}:
            continue
        ext = p.suffix.lower()
        try:
            if ext in TABULAR_EXTS:
                tbl = load_table(p)
                if tbl["columns"]:
                    summary_tbl = {k: v for k, v in tbl.items() if k != "rows"}
                    summary_tbl["sample_rows"] = tbl["rows"][:5]
                    tabular_info.append(summary_tbl)
                    col_line = " ".join(tbl["columns"])
                    corpus_texts.append(col_line)
                    source_corpus_texts.append(col_line)
                    for r in tbl["rows"][:30]:
                        row_line = " ".join(str(v) for k, v in r.items() if k != "_row_index")
                        corpus_texts.append(row_line)
                        source_corpus_texts.append(row_line)
                else:
                    doc_snippets.append({"source_path": str(p), "filename": p.name, "sha256": sha256_file(p), "note": "JSON non-tabular object"})
            elif ext == ".pdf":
                pdf = extract_pdf_content(p, max_pages=100)
                idx_txt_path = work_dir / f"{p.stem}_indexed_text.txt"
                page_chunks = [f"--- PAGE {pg['page']} ---\n{pg['text'].strip()}" for pg in pdf.get("pages", [])]
                write_text(idx_txt_path, "\n\n".join(page_chunks) + ("\n" if page_chunks else ""))
                pdf_summary = {k: v for k, v in pdf.items() if k != "pages"}
                pdf_summary["indexed_text_path"] = str(idx_txt_path)
                pdf_summary["page_previews"] = [
                    {"page": pg["page"], "snippet": pg["text"][:600]}
                    for pg in pdf.get("pages", [])[:6]
                ]
                pdf_info.append(pdf_summary)
                for pg in pdf.get("pages", []):
                    corpus_texts.append(pg["text"])
                    source_corpus_texts.append(pg["text"])
            elif ext in SVG_EXTS:
                svg = inspect_svg(p)
                inv_path = work_dir / f"{p.stem}_svg_inventory.json"
                write_json(inv_path, svg)
                svg["inventory_path"] = str(inv_path)
                svg_info.append(svg)
                svg_txts = [t["text"] for t in svg.get("texts", [])]
                corpus_texts.extend(svg_txts)
                source_corpus_texts.extend(svg_txts)
            elif ext in SCRIPT_EXTS:
                sc = inspect_plot_script(p)
                script_info.append(sc)
            elif ext in DOC_EXTS:
                txt = p.read_text(encoding="utf-8-sig", errors="replace")
                tbl = load_table(p)
                if tbl["columns"] and tbl["row_count"] > 0:
                    summary_tbl = {k: v for k, v in tbl.items() if k != "rows"}
                    summary_tbl["sample_rows"] = tbl["rows"][:5]
                    tabular_info.append(summary_tbl)
                doc_snippets.append({
                    "source_path": str(p),
                    "filename": p.name,
                    "sha256": sha256_file(p),
                    "char_count": len(txt),
                    "preview": txt[:800],
                })
                corpus_texts.append(txt)
                source_corpus_texts.append(txt)
            elif ext in IMAGE_EXTS:
                image_files.append({"source_path": str(p), "filename": p.name, "sha256": sha256_file(p)})
        except Exception as exc:
            errors.append({"file": str(p), "error": f"{type(exc).__name__}: {exc}"})

    full_corpus = "\n".join(corpus_texts)
    entity_corpus = "\n".join(source_corpus_texts) if source_corpus_texts else full_corpus
    need_cjk = has_cjk(full_corpus)
    entities = extract_candidate_entities(entity_corpus)
    mode = infer_mode(task_text, case_obj, tabular_info, svg_info, script_info, pdf_info)
    fonts = discover_fonts(preset_name="chinese_journal" if need_cjk else "nature", need_cjk=need_cjk)
    libs = probe_libraries()

    report = {
        "case_id": case_id,
        "inferred_mode": mode,
        "need_cjk": need_cjk,
        "output_contract": output_contract,
        "environment": {"libraries": libs, "fonts": fonts},
        "candidate_entities": entities,
        "tabular_sources": tabular_info,
        "pdf_sources": pdf_info,
        "svg_sources": svg_info,
        "svg_inventory": [
            {
                "filename": s["filename"],
                "inventory_path": s.get("inventory_path"),
                "viewBox": s.get("viewBox"),
                "layer_ids": s.get("group_ids", [])[:40],
                "text_count": s.get("text_count", 0),
                "sample_texts": [t["text"] for t in s.get("texts", [])[:15]],
                "font_families": s.get("font_families", []),
                "unique_colors": s.get("unique_colors", [])[:12],
            }
            for s in svg_info
        ],
        "script_sources": script_info,
        "text_documents": doc_snippets,
        "image_references": image_files,
        "errors": errors,
    }
    report_path = work_dir / "inspection_report.json"
    write_json(report_path, report)

    skeleton_path = None
    if args.emit_skeleton:
        skeleton = build_skeleton(
            case_id=case_id,
            mode=mode,
            input_dir=input_dir,
            tabular_info=tabular_info,
            svg_info=svg_info,
            script_info=script_info,
            pdf_info=pdf_info,
            entities=entities,
            need_cjk=need_cjk,
        )
        skeleton_path = work_dir / "draft_figure_spec.json"
        write_json(skeleton_path, skeleton)

    # Concise stdout summary for low-token Agent reasoning
    print(f"[INSPECT_OK] case_id={case_id} inferred_mode={mode} cjk={need_cjk}")
    print(f"  libraries: mpl={libs['matplotlib']['available']} pil={libs['PIL']['available']} pymupdf={libs['pymupdf']['available']} pypdf={libs['pypdf']['available']}")
    print(f"  fonts: latin={fonts['latin_resolved']} cjk={fonts['cjk_resolved']} stack={fonts['font_stack'][:4]}")
    if output_contract:
        keys = list(output_contract.keys()) if isinstance(output_contract, dict) else output_contract
        print(f"  output_contract: {keys}")
    for tbl in tabular_info:
        print(f"  [TABLE] {tbl['filename']} rows={tbl['row_count']} cols={tbl['columns']} num={tbl['numeric_columns']} missing={ {k:v for k,v in tbl['missing_counts'].items() if v} }")
    for pdf in pdf_info:
        print(f"  [PDF] {pdf['filename']} pages={pdf['page_count']} tables={len(pdf.get('tables', []))} chars={pdf['char_count']} method={pdf['method']} indexed_text={pdf.get('indexed_text_path')}")
    for svg in svg_info:
        print(f"  [SVG] {svg['filename']} layers={svg.get('group_count', 0)} texts={svg['text_count']} paths={svg['path_count']} rainbow={svg['rainbow_suspect']} inventory={svg.get('inventory_path')}")
    for sc in script_info:
        print(f"  [SCRIPT] {sc['filename']} ({sc.get('language','py')}) lines={sc['line_count']} inputs={sc.get('input_files_referenced', [])} plots={sc.get('plot_functions', [])[:6]} defects={sc['detected_defects']}")
    if entities:
        print(f"  [ENTITIES] {entities[:12]}")
    print(f"  report -> {report_path}")
    if skeleton_path:
        print(f"  draft_spec -> {skeleton_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
