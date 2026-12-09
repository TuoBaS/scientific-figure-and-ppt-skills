#!/usr/bin/env python3
"""Source-preserving surgical editor for existing SVG figures, Python plot scripts, and figure specs."""

from __future__ import annotations

import difflib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional

from common_io import (
    convert_svg_to_pdf_and_png,
    discover_fonts,
    has_cjk,
    inspect_svg,
    load_json,
    load_presets,
    normalize_figure_spec,
    resolve_input_path,
    sha256_file,
    write_json,
    write_text,
)


def _strip_ns(tag: str) -> str:
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _update_style_prop(style_str: str, prop: str, value: str) -> str:
    parts = [p.strip() for p in (style_str or "").split(";") if p.strip()]
    updated = False
    out: List[str] = []
    for p in parts:
        if ":" in p:
            k, v = p.split(":", 1)
            if k.strip().lower() == prop.lower():
                out.append(f"{prop}:{value}")
                updated = True
                continue
        out.append(p)
    if not updated:
        out.append(f"{prop}:{value}")
    return ";".join(out)


def _edit_svg_dom(
    source_svg: Path,
    operations: List[Dict[str, Any]],
    font_stack: List[str],
    presets_doc: Dict[str, Any],
    out_svg: Path,
) -> Dict[str, Any]:
    """Apply surgical DOM edits to an existing SVG while preserving untouched layers and <text> editability."""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")

    raw_xml = source_svg.read_text(encoding="utf-8-sig", errors="replace")
    root = ET.fromstring(raw_xml)
    ns_prefix = "{http://www.w3.org/2000/svg}" if root.tag.startswith("{http://www.w3.org/2000/svg}") else ""

    total_elements = sum(1 for _ in root.iter())
    modified_ids: set[int] = set()
    change_records: List[Dict[str, Any]] = []
    before_svg_info = inspect_svg(source_svg)

    for idx, op_spec in enumerate(operations):
        op = str(op_spec.get("op") or op_spec.get("action") or "").strip().lower()
        reason = str(op_spec.get("reason") or f"Edit operation #{idx+1}")

        if op == "replace_text":
            old_txt = str(op_spec.get("old") or op_spec.get("find") or "")
            new_txt = str(op_spec.get("new") or op_spec.get("replace") or "")
            use_regex = bool(op_spec.get("regex", False))
            target_id = op_spec.get("element_id")
            hits = 0
            for el in root.iter():
                if _strip_ns(el.tag) not in {"text", "tspan"}:
                    continue
                if target_id and el.attrib.get("id") != target_id:
                    continue
                if el.text:
                    if use_regex:
                        replaced, n_sub = re.subn(old_txt, new_txt, el.text)
                        if n_sub > 0:
                            before_val = el.text
                            el.text = replaced
                            hits += n_sub
                            modified_ids.add(id(el))
                            change_records.append({
                                "op": op, "element_id": el.attrib.get("id", ""),
                                "before": before_val, "after": replaced, "reason": reason,
                            })
                    elif old_txt and old_txt in el.text:
                        before_val = el.text
                        el.text = el.text.replace(old_txt, new_txt)
                        hits += 1
                        modified_ids.add(id(el))
                        change_records.append({
                            "op": op, "element_id": el.attrib.get("id", ""),
                            "before": before_val, "after": el.text, "reason": reason,
                        })
            if hits == 0:
                change_records.append({
                    "op": op, "status": "no_match", "before": old_txt, "after": new_txt, "reason": reason,
                })

        elif op == "recolor_palette":
            pal_name = str(op_spec.get("palette", "okabe_ito"))
            pal_colors = presets_doc["palettes"].get(pal_name, presets_doc["palettes"]["okabe_ito"])["colors"]
            explicit_map: Dict[str, str] = {k.lower(): v for k, v in (op_spec.get("color_map") or {}).items()}
            ignore = {"none", "transparent", "#fff", "#ffffff", "white", "#000", "#000000", "black", "#111111", "#222222", "#333333", "#e2e8f0", "#cccccc", "#dddddd", "#f8fafc"}

            # Discover existing non-neutral colors in deterministic order if explicit map not provided
            auto_map: Dict[str, str] = dict(explicit_map)
            next_c = 0
            if not explicit_map:
                for el in root.iter():
                    if _strip_ns(el.tag) in {"text", "tspan"}:
                        continue
                    for attr in ("fill", "stroke"):
                        val = (el.attrib.get(attr) or "").strip()
                        if val and val.lower() not in ignore and val.lower() not in auto_map:
                            auto_map[val.lower()] = pal_colors[next_c % len(pal_colors)]
                            next_c += 1

            recolored = 0
            for el in root.iter():
                if _strip_ns(el.tag) in {"text", "tspan"}:
                    continue
                for attr in ("fill", "stroke"):
                    val = (el.attrib.get(attr) or "").strip()
                    if val.lower() in auto_map:
                        new_c = auto_map[val.lower()]
                        if val.lower() != new_c.lower():
                            el.attrib[attr] = new_c
                            modified_ids.add(id(el))
                            recolored += 1
                st = el.attrib.get("style", "")
                if st:
                    new_st = st
                    for old_c, new_c in auto_map.items():
                        new_st = re.sub(re.escape(old_c), new_c, new_st, flags=re.I)
                    if new_st != st:
                        el.attrib["style"] = new_st
                        modified_ids.add(id(el))
                        recolored += 1
            change_records.append({
                "op": op, "palette": pal_name, "color_map": auto_map,
                "elements_recolored": recolored, "reason": reason,
            })

        elif op == "fix_fonts":
            ff_str = op_spec.get("font_family") or ", ".join(font_stack[:4])
            min_size = op_spec.get("min_font_size")
            updated = 0
            for el in root.iter():
                if _strip_ns(el.tag) in {"text", "tspan"}:
                    el.attrib["font-family"] = ff_str
                    if "style" in el.attrib and "font-family" in el.attrib["style"]:
                        el.attrib["style"] = _update_style_prop(el.attrib["style"], "font-family", ff_str)
                    if min_size is not None:
                        cur_fs = el.attrib.get("font-size", "")
                        m_fs = re.search(r"([0-9]+(?:\.[0-9]+)?)", cur_fs)
                        if m_fs and float(m_fs.group(1)) < float(min_size):
                            el.attrib["font-size"] = f"{min_size}"
                    modified_ids.add(id(el))
                    updated += 1
            change_records.append({
                "op": op, "font_family": ff_str, "text_nodes_updated": updated, "reason": reason,
            })

        elif op == "set_element_attr":
            target_id = op_spec.get("element_id")
            text_match = op_spec.get("text_contains")
            attrs = op_spec.get("attrs") or {}
            hits = 0
            for el in root.iter():
                matched = False
                if target_id and el.attrib.get("id") == target_id:
                    matched = True
                elif text_match and _strip_ns(el.tag) in {"text", "tspan"} and text_match in "".join(el.itertext()):
                    matched = True
                if matched:
                    before_attrs = {k: el.attrib.get(k) for k in attrs}
                    for k, v in attrs.items():
                        el.attrib[k] = str(v)
                    modified_ids.add(id(el))
                    hits += 1
                    change_records.append({
                        "op": op, "element_id": el.attrib.get("id", ""),
                        "before": before_attrs, "after": attrs, "reason": reason,
                    })

        elif op == "shift_element":
            target_id = op_spec.get("element_id")
            text_match = op_spec.get("text_contains")
            dx = float(op_spec.get("dx", 0.0))
            dy = float(op_spec.get("dy", 0.0))
            for el in root.iter():
                matched = (target_id and el.attrib.get("id") == target_id) or (
                    text_match and _strip_ns(el.tag) in {"text", "tspan"} and text_match in "".join(el.itertext())
                )
                if matched:
                    prev_tr = el.attrib.get("transform", "")
                    new_tr = (prev_tr + f" translate({dx},{dy})").strip()
                    el.attrib["transform"] = new_tr
                    modified_ids.add(id(el))
                    change_records.append({
                        "op": op, "element_id": el.attrib.get("id", ""),
                        "before": prev_tr, "after": new_tr, "reason": reason,
                    })

        elif op == "add_annotation":
            ann_g = ET.SubElement(root, f"{ns_prefix}g", {"id": op_spec.get("id") or f"edit_annotation_{idx+1}"})
            x = str(op_spec.get("x", 24))
            y = str(op_spec.get("y", 24))
            fs = str(op_spec.get("font_size", 11))
            fill = str(op_spec.get("fill", "#111827"))
            anchor = str(op_spec.get("text_anchor", "start"))
            t_el = ET.SubElement(
                ann_g, f"{ns_prefix}text",
                {"x": x, "y": y, "font-size": fs, "font-family": ", ".join(font_stack[:4]),
                 "fill": fill, "text-anchor": anchor, "font-weight": str(op_spec.get("font_weight", "normal"))},
            )
            t_el.text = str(op_spec.get("text", ""))
            change_records.append({
                "op": op, "element_id": ann_g.attrib["id"], "after": {"text": t_el.text, "x": x, "y": y}, "reason": reason,
            })

    out_svg.parent.mkdir(parents=True, exist_ok=True)
    tree = ET.ElementTree(root)
    tree.write(str(out_svg), encoding="utf-8", xml_declaration=True)
    after_svg_info = inspect_svg(out_svg)

    return {
        "before_svg": before_svg_info,
        "after_svg": after_svg_info,
        "change_records": change_records,
        "total_elements": total_elements,
        "modified_element_count": len(modified_ids),
        "preserved_element_count": max(total_elements - len(modified_ids), 0),
    }


def _edit_script_and_run(
    source_script: Path,
    operations: List[Dict[str, Any]],
    font_stack: List[str],
    output_dir: Path,
    basename: str,
    dpi: int,
) -> Dict[str, Any]:
    """Patch an existing Python plotting script cleanly, run it headless, and record unified diff."""
    original_code = source_script.read_text(encoding="utf-8-sig", errors="replace")
    patched = original_code
    change_records: List[Dict[str, Any]] = []

    # Always ensure headless Agg + publication fonttype rcParams header
    header_inject = (
        "import matplotlib\n"
        "matplotlib.use('Agg')\n"
        "import matplotlib.pyplot as _plt_rc\n"
        f"_plt_rc.rcParams['font.sans-serif'] = {font_stack!r}\n"
        "_plt_rc.rcParams['axes.unicode_minus'] = False\n"
        "_plt_rc.rcParams['svg.fonttype'] = 'none'\n"
        "_plt_rc.rcParams['pdf.fonttype'] = 42\n"
        "_plt_rc.rcParams['ps.fonttype'] = 42\n"
    )
    patched = header_inject + "\n" + patched
    change_records.append({
        "op": "inject_publication_rcparams",
        "reason": "Guarantee headless Agg rendering, editable SVG/PDF text, and resolved CJK/Latin font stack.",
    })

    for idx, op_spec in enumerate(operations):
        op = str(op_spec.get("op") or "").lower()
        reason = str(op_spec.get("reason") or f"Script patch #{idx+1}")
        if op == "replace_code":
            old_s, new_s = str(op_spec.get("old", "")), str(op_spec.get("new", ""))
            if old_s and old_s in patched:
                patched = patched.replace(old_s, new_s)
                change_records.append({"op": op, "before": old_s, "after": new_s, "reason": reason})
        elif op == "replace_colormap":
            old_cm = str(op_spec.get("old", "jet"))
            new_cm = str(op_spec.get("new", "viridis"))
            patched = re.sub(rf"(['\"]){re.escape(old_cm)}\1", f"'{new_cm}'", patched)
            change_records.append({"op": op, "before": old_cm, "after": new_cm, "reason": reason})

    # Disable blocking plt.show() and ensure SVG/PDF/PNG exports at end
    patched = re.sub(r"\bplt\.show\s*\([^)]*\)", "pass  # disabled for headless export", patched)
    svg_path = output_dir / f"{basename}.svg"
    pdf_path = output_dir / f"{basename}.pdf"
    png_path = output_dir / f"{basename}.png"
    footer_inject = (
        f"\n# --- Source-preserving publication exports ---\n"
        f"_plt_rc.savefig(r'{svg_path}', format='svg', bbox_inches='tight', pad_inches=0.12)\n"
        f"_plt_rc.savefig(r'{pdf_path}', format='pdf', bbox_inches='tight', pad_inches=0.12)\n"
        f"_plt_rc.savefig(r'{png_path}', format='png', dpi={dpi}, bbox_inches='tight', pad_inches=0.12)\n"
        f"_plt_rc.close('all')\n"
    )
    patched = patched + footer_inject

    repro_path = output_dir / "plot_reproduce.py"
    write_text(repro_path, patched)

    diff_lines = list(difflib.unified_diff(
        original_code.splitlines(), patched.splitlines(),
        fromfile=source_script.name, tofile="plot_reproduce.py", lineterm="",
    ))

    env = dict(os.environ)
    env["MPLBACKEND"] = "Agg"
    proc = subprocess.run(
        [sys.executable, "-B", str(repro_path)],
        cwd=str(source_script.parent),
        capture_output=True,
        text=True,
        env=env,
        timeout=90,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Patched plot script failed (rc={proc.returncode}): {proc.stderr[-800:]}")

    return {
        "svg": str(svg_path),
        "pdf": str(pdf_path),
        "png": str(png_path),
        "reproduce_script": str(repro_path),
        "change_records": change_records,
        "unified_diff": "\n".join(diff_lines[:200]),
        "stdout": proc.stdout[:500],
    }


def _apply_spec_edits(base_spec: Dict[str, Any], operations: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Apply structured before/after diffs to a base figure_spec while preserving untouched fields."""
    updated = json.loads(json.dumps(base_spec))
    records: List[Dict[str, Any]] = []
    for idx, op_spec in enumerate(operations):
        op = str(op_spec.get("op") or "set_field").lower()
        reason = str(op_spec.get("reason") or f"Spec edit #{idx+1}")
        if op == "set_field":
            path_str = str(op_spec.get("path", ""))
            new_val = op_spec.get("value")
            if not path_str:
                continue
            tokens = path_str.split(".")
            cur: Any = updated
            for tok in tokens[:-1]:
                if isinstance(cur, list):
                    cur = cur[int(tok)]
                else:
                    cur = cur.setdefault(tok, {})
            last = tokens[-1]
            before = cur[int(last)] if isinstance(cur, list) else cur.get(last)
            if isinstance(cur, list):
                cur[int(last)] = new_val
            else:
                cur[last] = new_val
            records.append({"op": op, "path": path_str, "before": before, "after": new_val, "reason": reason})
    return updated, records


def render_edit_figure(
    spec: Dict[str, Any],
    input_dir: Path,
    output_dir: Path,
    work_dir: Path,
) -> Dict[str, Any]:
    """Execute source-preserving surgical edit (SVG DOM, Python script patch, or spec diff)."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    ed = spec.get("edit", {})
    target_type = str(ed.get("target_type", "svg")).lower()
    operations = list(ed.get("operations", []))
    presets_doc = load_presets()
    journal_name = spec.get("journal", "nature")
    basename = spec["export"]["basename"]
    dpi = int(spec["export"]["dpi"])

    spec_copy_name = f"{basename}_edit_spec.json"
    write_json(output_dir / spec_copy_name, spec)

    if target_type == "svg":
        src_ref = ed.get("source_svg") or (spec["source_files"][0] if spec.get("source_files") else "")
        if not src_ref:
            raise ValueError("Edit mode target_type='svg' requires 'source_svg'.")
        src_svg = resolve_input_path(src_ref, input_dir=input_dir, work_dir=work_dir)
        if not src_svg.exists():
            raise FileNotFoundError(f"Source SVG not found: {src_svg}")

        raw_svg_text = src_svg.read_text(encoding="utf-8-sig", errors="replace")
        need_cjk = has_cjk(raw_svg_text) or has_cjk(operations) or has_cjk(spec)
        font_info = discover_fonts(preset_name=journal_name, need_cjk=need_cjk)

        out_svg = output_dir / f"{basename}.svg"
        out_pdf = output_dir / f"{basename}.pdf"
        out_png = output_dir / f"{basename}.png"
        repro_path = output_dir / "plot_reproduce.py"

        dom_res = _edit_svg_dom(src_svg, operations, font_info["font_stack"], presets_doc, out_svg)
        conv = convert_svg_to_pdf_and_png(out_svg, pdf_path=out_pdf, png_path=out_png, dpi=dpi)

        # Write deterministic replay script
        repro_code = f'''#!/usr/bin/env python3
"""Reproducible source-preserving SVG surgical edit replay script.
Original SVG: {src_svg.name} (sha256={sha256_file(src_svg)})
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_SCRIPTS = Path(r"{Path(__file__).resolve().parent}")
if str(SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS))

from common_io import normalize_figure_spec
from edit_engine import render_edit_figure

spec = normalize_figure_spec(json.loads((HERE / "{spec_copy_name}").read_text(encoding="utf-8")))
res = render_edit_figure(spec=spec, input_dir=Path(r"{str(input_dir.resolve())}"), output_dir=HERE, work_dir=HERE)
print(json.dumps(res["exports"], ensure_ascii=False, indent=2))
'''
        write_text(repro_path, repro_code)

        change_doc = {
            "mode": "edit",
            "target_type": "svg",
            "source_svg": str(src_svg),
            "source_sha256": sha256_file(src_svg),
            "preserved_element_count": dom_res["preserved_element_count"],
            "modified_element_count": dom_res["modified_element_count"],
            "change_records": dom_res["change_records"],
        }
        write_json(output_dir / "change_records.json", change_doc)

        mapping_doc = {
            "mode": "edit",
            "target_type": "svg",
            "source_files": [{"filename": src_svg.name, "sha256": sha256_file(src_svg)}],
            "element_count": dom_res["after_svg"]["text_count"],
            "elements": [
                {"element_id": t.get("id") or f"text_{i}", "text": t["text"], "source_file": src_svg.name}
                for i, t in enumerate(dom_res["after_svg"].get("texts", []))
            ],
        }
        write_json(output_dir / "source_data_mapping.json", mapping_doc)

        return {
            "backend": f"svg_dom+{conv.get('backend')}",
            "exports": {
                "svg": str(out_svg),
                "pdf": conv.get("pdf"),
                "png": conv.get("png"),
                "reproduce_script": str(repro_path),
                "change_records": str(output_dir / "change_records.json"),
                "source_data_mapping": str(output_dir / "source_data_mapping.json"),
            },
            "font_info": font_info,
            "panel_audits": [],
            "edit_audit": change_doc,
            "mapping": mapping_doc,
            "warnings": [],
            "dpi": dpi,
        }

    elif target_type == "script":
        src_ref = ed.get("source_script") or ""
        src_script = resolve_input_path(src_ref, input_dir=input_dir, work_dir=work_dir)
        if not src_script.exists():
            raise FileNotFoundError(f"Source plot script not found: {src_script}")
        raw_code = src_script.read_text(encoding="utf-8-sig", errors="replace")
        need_cjk = has_cjk(raw_code) or has_cjk(operations) or has_cjk(spec)
        font_info = discover_fonts(preset_name=journal_name, need_cjk=need_cjk)

        sc_res = _edit_script_and_run(src_script, operations, font_info["font_stack"], output_dir, basename, dpi)
        change_doc = {
            "mode": "edit",
            "target_type": "script",
            "source_script": str(src_script),
            "source_sha256": sha256_file(src_script),
            "change_records": sc_res["change_records"],
            "unified_diff": sc_res["unified_diff"],
        }
        write_json(output_dir / "change_records.json", change_doc)
        mapping_doc = {
            "mode": "edit",
            "target_type": "script",
            "source_files": [{"filename": src_script.name, "sha256": sha256_file(src_script)}],
            "element_count": 0,
            "elements": [],
        }
        write_json(output_dir / "source_data_mapping.json", mapping_doc)
        return {
            "backend": "script_patch",
            "exports": {
                "svg": sc_res["svg"],
                "pdf": sc_res["pdf"],
                "png": sc_res["png"],
                "reproduce_script": sc_res["reproduce_script"],
                "change_records": str(output_dir / "change_records.json"),
                "source_data_mapping": str(output_dir / "source_data_mapping.json"),
            },
            "font_info": font_info,
            "panel_audits": [],
            "edit_audit": change_doc,
            "mapping": mapping_doc,
            "warnings": [],
            "dpi": dpi,
        }

    elif target_type == "spec":
        base_ref = ed.get("base_spec") or ""
        base_path = resolve_input_path(base_ref, input_dir=input_dir, work_dir=work_dir)
        base_spec = load_json(base_path)
        updated_spec, change_recs = _apply_spec_edits(base_spec, operations)
        if spec.get("journal"):
            updated_spec["journal"] = spec["journal"]
        if spec.get("export"):
            updated_spec["export"] = spec["export"]
        norm_updated = normalize_figure_spec(updated_spec)

        if norm_updated["mode"] == "diagram":
            from diagram_engine import render_diagram_figure

            res = render_diagram_figure(norm_updated, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)
        else:
            from chart_engine import render_chart_figure

            res = render_chart_figure(norm_updated, input_dir=input_dir, output_dir=output_dir, work_dir=work_dir)

        change_doc = {
            "mode": "edit",
            "target_type": "spec",
            "base_spec": str(base_path),
            "base_spec_sha256": sha256_file(base_path),
            "change_records": change_recs,
        }
        write_json(output_dir / "change_records.json", change_doc)
        res["exports"]["change_records"] = str(output_dir / "change_records.json")
        res["edit_audit"] = change_doc
        return res

    else:
        raise ValueError(f"Unsupported edit target_type: '{target_type}'")
