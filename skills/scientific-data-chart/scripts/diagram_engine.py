#!/usr/bin/env python3
"""Publication-grade layered scientific mechanism, pathway, schematic, and flowchart engine."""

from __future__ import annotations

import json
import math
import textwrap
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape as xml_escape

from common_io import (
    CJK_RE,
    convert_svg_to_pdf_and_png,
    discover_fonts,
    export_figure_pptx,
    has_cjk,
    load_presets,
    resolve_input_path,
    sha256_file,
    write_json,
    write_text,
)


def _visual_text_len(s: str) -> float:
    total = 0.0
    for ch in s:
        total += 1.8 if CJK_RE.match(ch) else 1.0
    return total


def _wrap_node_label(label: str, max_units: float = 20.0) -> List[str]:
    if not label:
        return [""]
    lines: List[str] = []
    for para in str(label).split("\n"):
        if _visual_text_len(para) <= max_units:
            lines.append(para)
            continue
        words = para.split(" ")
        if len(words) > 1:
            cur = ""
            for w in words:
                cand = (cur + " " + w).strip()
                if cur and _visual_text_len(cand) > max_units:
                    lines.append(cur)
                    cur = w
                else:
                    cur = cand
            if cur:
                lines.append(cur)
        else:
            cur = ""
            for ch in para:
                if cur and _visual_text_len(cur + ch) > max_units:
                    lines.append(cur)
                    cur = ch
                else:
                    cur += ch
            if cur:
                lines.append(cur)
    return lines or [""]


def _auto_layout_diagram(diag: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Compute clean, non-overlapping compartment bounds and node positions if not explicitly supplied."""
    orient = str(diag.get("orientation", "TB")).upper()
    comps = [dict(c) for c in diag.get("compartments", [])]
    nodes = [dict(n) for n in diag.get("nodes", [])]
    edges = diag.get("edges", [])

    # Reserve vertical space for title (top) and legend/caption (bottom)
    x_min, x_max = 4.0, 96.0
    y_min, y_max = 12.0, 90.0

    # Assign compartment bounds if missing
    if comps:
        missing_bounds = any(not c.get("bounds") for c in comps)
        if missing_bounds:
            n_c = len(comps)
            gap = 2.4
            if orient == "LR":
                w_each = (x_max - x_min - gap * (n_c - 1)) / n_c
                for i, c in enumerate(comps):
                    if not c.get("bounds"):
                        bx = x_min + i * (w_each + gap)
                        c["bounds"] = [bx, y_min, w_each, y_max - y_min]
            else:
                h_each = (y_max - y_min - gap * (n_c - 1)) / n_c
                for i, c in enumerate(comps):
                    if not c.get("bounds"):
                        by = y_max - (i + 1) * h_each - i * gap
                        c["bounds"] = [x_min, by, x_max - x_min, h_each]

    comp_map = {c["id"]: c for c in comps}

    # Compute node sizes from wrapped text dimensions
    for n in nodes:
        if n.get("size") and len(n["size"]) == 2:
            n["_w"], n["_h"] = float(n["size"][0]), float(n["size"][1])
        else:
            lbl_lines = _wrap_node_label(str(n.get("label", n["id"])), max_units=19.0)
            sub_lines = _wrap_node_label(str(n.get("sublabel", "")), max_units=23.0) if n.get("sublabel") else []
            max_line_w = max([_visual_text_len(ln) for ln in lbl_lines + sub_lines] + [6.0])
            w = max(11.5, min(26.0, max_line_w * 0.92 + 4.0))
            h = max(6.8, len(lbl_lines) * 3.1 + len(sub_lines) * 2.4 + 2.6)
            if str(n.get("type", "")).lower() == "decision":
                w *= 1.18
                h *= 1.25
            n["_w"], n["_h"] = w, h

    # Determine topological layer for nodes lacking explicit pos
    unpositioned = [n for n in nodes if not (n.get("pos") and len(n["pos"]) == 2)]
    if unpositioned:
        adj: Dict[str, List[str]] = {n["id"]: [] for n in nodes}
        indeg: Dict[str, int] = {n["id"]: 0 for n in nodes}
        for e in edges:
            s, t = e.get("source"), e.get("target")
            if s in adj and t in indeg:
                adj[s].append(t)
                indeg[t] += 1

        auto_layer: Dict[str, int] = {}
        queue = [nid for nid, d in indeg.items() if d == 0] or [nodes[0]["id"]]
        for q in queue:
            auto_layer[q] = 0
        head = 0
        while head < len(queue):
            u = queue[head]
            head += 1
            for v in adj.get(u, []):
                cand = auto_layer[u] + 1
                if v not in auto_layer or (cand > auto_layer[v] and cand <= len(nodes)):
                    auto_layer[v] = cand
                    queue.append(v)

        # Group nodes by compartment (or global) and layer
        buckets: Dict[str, List[Dict[str, Any]]] = {}
        for n in unpositioned:
            cid = n.get("compartment") or "__global__"
            buckets.setdefault(cid, []).append(n)

        for cid, c_nodes in buckets.items():
            if cid in comp_map:
                bx, by, bw, bh = comp_map[cid]["bounds"]
                # Leave inner padding & compartment header room
                ix0, ix1 = bx + 3.0, bx + bw - 3.0
                iy0, iy1 = by + 3.0, by + bh - 6.5
            else:
                ix0, ix1, iy0, iy1 = x_min + 2.0, x_max - 2.0, y_min + 2.0, y_max - 2.0

            by_layer: Dict[int, List[Dict[str, Any]]] = {}
            for n in c_nodes:
                lv = int(n["layer"]) if n.get("layer") is not None else auto_layer.get(n["id"], 0)
                by_layer.setdefault(lv, []).append(n)

            sorted_layers = sorted(by_layer.keys())
            n_layers = max(len(sorted_layers), 1)
            for li, lv in enumerate(sorted_layers):
                row_nodes = by_layer[lv]
                n_row = len(row_nodes)
                for ri, n in enumerate(row_nodes):
                    if orient == "LR":
                        cx = ix0 + (ix1 - ix0) * ((li + 0.5) / n_layers)
                        cy = iy1 - (iy1 - iy0) * ((ri + 0.5) / n_row)
                    else:
                        cx = ix0 + (ix1 - ix0) * ((ri + 0.5) / n_row)
                        cy = iy1 - (iy1 - iy0) * ((li + 0.5) / n_layers)
                    n["pos"] = [round(cx, 2), round(cy, 2)]

    def _clamp_nodes() -> None:
        for n in nodes:
            hw, hh = n["_w"] / 2.0, n["_h"] / 2.0
            cid = n.get("compartment")
            if cid and cid in comp_map and comp_map[cid].get("bounds"):
                bx, by, bw, bh = [float(v) for v in comp_map[cid]["bounds"]]
                x_lo = bx + hw + 1.8
                x_hi = bx + bw - hw - 1.8
                y_lo = by + hh + 1.8
                y_hi = by + bh - hh - 4.8
                if x_lo <= x_hi:
                    n["pos"][0] = max(x_lo, min(x_hi, float(n["pos"][0])))
                if y_lo <= y_hi:
                    n["pos"][1] = max(y_lo, min(y_hi, float(n["pos"][1])))
            n["pos"][0] = max(hw + 2.0, min(98.0 - hw, float(n["pos"][0])))
            n["pos"][1] = max(hh + 10.5, min(91.0 - hh, float(n["pos"][1])))

    # Iterative anti-overlap repulsion + compartment clamping
    _clamp_nodes()
    for _ in range(30):
        moved = False
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                a, b = nodes[i], nodes[j]
                dx = b["pos"][0] - a["pos"][0]
                dy = b["pos"][1] - a["pos"][1]
                min_dx = (a["_w"] + b["_w"]) / 2.0 + 4.0
                min_dy = (a["_h"] + b["_h"]) / 2.0 + 2.6
                if abs(dx) < min_dx and abs(dy) < min_dy:
                    push_x = (min_dx - abs(dx)) * 0.55
                    push_y = (min_dy - abs(dy)) * 0.55
                    if push_x <= push_y:
                        sgn = 1.0 if dx >= 0 else -1.0
                        a["pos"][0] -= sgn * push_x
                        b["pos"][0] += sgn * push_x
                    else:
                        sgn = 1.0 if dy >= 0 else -1.0
                        a["pos"][1] -= sgn * push_y
                        b["pos"][1] += sgn * push_y
                    moved = True
        _clamp_nodes()
        if not moved:
            break

    return comps, nodes


def _clip_segment_to_box(
    cx: float, cy: float, hw: float, hh: float, tx: float, ty: float, pad: float = 0.6
) -> Tuple[float, float]:
    """Find intersection point on box boundary along ray from (cx, cy) toward (tx, ty)."""
    dx, dy = tx - cx, ty - cy
    if abs(dx) < 1e-9 and abs(dy) < 1e-9:
        return cx, cy
    sx = (hw + pad) / abs(dx) if abs(dx) > 1e-9 else float("inf")
    sy = (hh + pad) / abs(dy) if abs(dy) > 1e-9 else float("inf")
    t = min(sx, sy)
    return cx + dx * t, cy + dy * t


def _write_diagram_reproduce_script(
    script_path: Path,
    spec_filename: str,
    input_dir: Path,
    source_hashes: Dict[str, str],
    export_meta: Optional[Dict[str, Any]] = None,
) -> None:
    hash_lines = "\n".join(f"#   {k}: sha256={v}" for k, v in sorted(source_hashes.items()))
    exp_str = json.dumps(export_meta or {}, ensure_ascii=False)
    hashes_json = json.dumps(source_hashes, ensure_ascii=False, indent=2)
    code = f'''#!/usr/bin/env python3
"""Standalone portable reproducible scientific mechanism / schematic diagram script.

Primary source file digests verified at generation time:
{hash_lines or "#   (none)"}
Export configuration: {exp_str}
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXPECTED_SOURCE_HASHES = {hashes_json}


def _resolve_skill_scripts() -> Path:
    candidates = [
        Path(os.environ["WEEKLY_SKILL_SCRIPTS"]) if os.environ.get("WEEKLY_SKILL_SCRIPTS") else None,
        Path("/skills/weekly-skill/scripts"),
        Path(r"{Path(__file__).resolve().parent}"),
        HERE / "scripts",
        HERE,
    ]
    for cand in candidates:
        if cand is not None and (cand / "diagram_engine.py").exists():
            return cand
    raise FileNotFoundError("Could not locate diagram_engine.py; set WEEKLY_SKILL_SCRIPTS.")


def _verify_source_digests(input_dir: Path) -> None:
    for fname, expected in EXPECTED_SOURCE_HASHES.items():
        for cand in (input_dir / fname, input_dir / "materials" / fname, input_dir / "data" / fname):
            if cand.exists():
                actual = hashlib.sha256(cand.read_bytes()).hexdigest()
                status = "OK" if actual == expected else f"CHANGED(actual={{actual[:12]}})"
                print(f"[DIGEST] {{fname}}: {{status}}")
                break


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce scientific mechanism/schematic diagram deterministically.")
    parser.add_argument("--input-dir", default=r"{str(input_dir.resolve())}", help="Directory containing primary source files.")
    parser.add_argument("--output-dir", default=str(HERE), help="Directory to write reproduced outputs.")
    args = parser.parse_args()

    skill_scripts = _resolve_skill_scripts()
    if str(skill_scripts) not in sys.path:
        sys.path.insert(0, str(skill_scripts))

    from common_io import normalize_figure_spec
    from diagram_engine import render_diagram_figure

    in_dir = Path(args.input_dir)
    out_dir = Path(args.output_dir)
    _verify_source_digests(in_dir)

    spec_path = HERE / "{spec_filename}"
    raw_spec = json.loads(spec_path.read_text(encoding="utf-8"))
    spec = normalize_figure_spec(raw_spec)
    res = render_diagram_figure(spec=spec, input_dir=in_dir, output_dir=out_dir, work_dir=out_dir)
    print(json.dumps(res["exports"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    write_text(script_path, code)


def _render_diagram_stdlib_svg(
    spec: Dict[str, Any],
    comps: List[Dict[str, Any]],
    nodes: List[Dict[str, Any]],
    edges: List[Dict[str, Any]],
    node_styles: Dict[str, Any],
    font_stack: List[str],
    svg_path: Path,
) -> None:
    """Clean layered pure-stdlib SVG renderer for mechanism/schematic diagrams."""
    W, H = 960.0, 620.0
    ff = ", ".join(font_stack[:4])

    def sx(x: float) -> float:
        return x * W / 100.0

    def sy(y: float) -> float:
        return (100.0 - y) * H / 100.0

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{int(W)}" height="{int(H)}" viewBox="0 0 {int(W)} {int(H)}">',
        '  <defs>',
        '    <marker id="arrow_act" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        '      <path d="M 0 1 L 10 5 L 0 9 z" fill="#1E293B"/>',
        '    </marker>',
        '    <marker id="tbar_inh" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="8" markerHeight="8" orient="auto">',
        '      <line x1="6" y1="1" x2="6" y2="9" stroke="#B91C1C" stroke-width="2.4"/>',
        '    </marker>',
        '  </defs>',
        f'  <rect width="{int(W)}" height="{int(H)}" fill="#FFFFFF"/>',
    ]

    if spec.get("title"):
        lines.append(
            f'  <text id="fig_title" x="{W/2:.1f}" y="26" text-anchor="middle" font-family="{xml_escape(ff)}" '
            f'font-size="15" font-weight="bold" fill="#0F172A">{xml_escape(str(spec["title"]))}</text>'
        )

    lines.append('  <g id="layer-compartments">')
    comp_fills = ["#F8FAFC", "#F0F9FF", "#FDF4FF", "#F0FDF4", "#FFFBEB"]
    for ci, c in enumerate(comps):
        bx, by, bw, bh = c["bounds"]
        fill = c.get("fill") or comp_fills[ci % len(comp_fills)]
        edge = c.get("edge") or "#94A3B8"
        dash = ' stroke-dasharray="6,4"' if c.get("border_style") == "dashed" else ""
        rx, ry = sx(bx), sy(by + bh)
        rw, rh = bw * W / 100.0, bh * H / 100.0
        lines.append(f'    <g id="comp_{xml_escape(c["id"])}">')
        lines.append(f'      <rect x="{rx:.1f}" y="{ry:.1f}" width="{rw:.1f}" height="{rh:.1f}" rx="8" fill="{fill}" stroke="{edge}" stroke-width="1.3"{dash}/>')
        lines.append(f'      <text x="{rx+10:.1f}" y="{ry+18:.1f}" font-family="{xml_escape(ff)}" font-size="11" font-weight="bold" fill="#334155">{xml_escape(str(c["label"]))}</text>')
        lines.append('    </g>')
    lines.append('  </g>')

    node_map = {n["id"]: n for n in nodes}
    lines.append('  <g id="layer-edges">')
    for e in edges:
        src = node_map.get(e.get("source"))
        tgt = node_map.get(e.get("target"))
        if not src or not tgt:
            continue
        x1, y1 = _clip_segment_to_box(src["pos"][0], src["pos"][1], src["_w"]/2, src["_h"]/2, tgt["pos"][0], tgt["pos"][1])
        x2, y2 = _clip_segment_to_box(tgt["pos"][0], tgt["pos"][1], tgt["_w"]/2, tgt["_h"]/2, src["pos"][0], src["pos"][1])
        rel = str(e.get("relation", "activates")).lower()
        col = e.get("color") or ("#B91C1C" if rel == "inhibits" else "#1E293B")
        dash = ' stroke-dasharray="5,4"' if rel in {"translocates", "indirect", "feedback"} else ""
        marker = ' marker-end="url(#tbar_inh)"' if rel == "inhibits" else ("" if rel == "binds" else ' marker-end="url(#arrow_act)"')
        lines.append(
            f'    <line id="{xml_escape(e["id"])}" x1="{sx(x1):.1f}" y1="{sy(y1):.1f}" x2="{sx(x2):.1f}" y2="{sy(y2):.1f}" '
            f'stroke="{col}" stroke-width="1.8"{dash}{marker}/>'
        )
        if e.get("label"):
            mx, my = (sx(x1) + sx(x2)) / 2.0, (sy(y1) + sy(y2)) / 2.0
            lines.append(f'    <text x="{mx:.1f}" y="{my-5:.1f}" text-anchor="middle" font-family="{xml_escape(ff)}" font-size="9.5" fill="#334155">{xml_escape(str(e["label"]))}</text>')
    lines.append('  </g>')

    lines.append('  <g id="layer-nodes">')
    for n in nodes:
        st = node_styles.get(str(n.get("type", "protein")).lower(), node_styles["default"])
        fill = n.get("fill") or st["fill"]
        edge = n.get("edge") or st["edge"]
        tcol = st.get("text", "#111827")
        cx, cy = sx(n["pos"][0]), sy(n["pos"][1])
        nw, nh = n["_w"] * W / 100.0, n["_h"] * H / 100.0
        fstyle = ' font-style="italic"' if (n.get("italic") or st.get("italic")) else ""
        lines.append(f'    <g id="node_{xml_escape(n["id"])}">')
        lines.append(f'      <rect x="{cx-nw/2:.1f}" y="{cy-nh/2:.1f}" width="{nw:.1f}" height="{nh:.1f}" rx="8" fill="{fill}" stroke="{edge}" stroke-width="1.6"/>')
        lines.append(f'      <text x="{cx:.1f}" y="{cy+4:.1f}" text-anchor="middle" font-family="{xml_escape(ff)}" font-size="11" font-weight="bold"{fstyle} fill="{tcol}">{xml_escape(str(n["label"]))}</text>')
        lines.append('    </g>')
    lines.append('  </g>')

    if spec.get("caption"):
        lines.append(f'  <text id="fig_caption" x="18" y="{H-12:.1f}" font-family="{xml_escape(ff)}" font-size="9.5" fill="#475569">{xml_escape(str(spec["caption"]))}</text>')
    lines.append("</svg>\n")
    write_text(svg_path, "\n".join(lines))


def render_diagram_figure(
    spec: Dict[str, Any],
    input_dir: Path,
    output_dir: Path,
    work_dir: Path,
) -> Dict[str, Any]:
    """Render a layered, source-grounded scientific mechanism/pathway/schematic/flowchart figure."""
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    presets_doc = load_presets()
    journal_name = spec.get("journal", "cell")
    preset = presets_doc["presets"].get(journal_name, presets_doc["presets"]["nature"])
    node_styles = presets_doc["diagram_node_styles"]

    diag = spec.get("diagram", {})
    raw_nodes = diag.get("nodes", [])
    raw_edges = diag.get("edges", [])
    if not raw_nodes:
        raise ValueError("Diagram spec has no 'nodes' defined.")

    comps, nodes = _auto_layout_diagram(diag)
    node_map = {n["id"]: n for n in nodes}

    # Resolve source file hashes
    source_hashes: Dict[str, str] = {}
    for sf in spec.get("source_files", []):
        p = resolve_input_path(sf, input_dir=input_dir, work_dir=work_dir)
        if p.exists() and p.is_file():
            source_hashes[p.name] = sha256_file(p)

    need_cjk = has_cjk(spec)
    font_info = discover_fonts(preset_name=journal_name, need_cjk=need_cjk)

    spec_copy_name = f"{spec['export']['basename']}_spec.json"
    write_json(output_dir / spec_copy_name, spec)

    basename = spec["export"]["basename"]
    svg_path = output_dir / f"{basename}.svg"
    pdf_path = output_dir / f"{basename}.pdf"
    png_path = output_dir / f"{basename}.png"
    repro_path = output_dir / "reproduce_figure.py"
    legacy_repro_path = output_dir / "plot_reproduce.py"

    # Build provenance mapping for all compartments, nodes, and edges
    mapping_elements: List[Dict[str, Any]] = []
    warnings_out: List[Dict[str, str]] = []
    for c in comps:
        anc = c.get("source_anchor") or {}
        mapping_elements.append({
            "element_id": f"comp_{c['id']}",
            "kind": "compartment",
            "label": c.get("label", c["id"]),
            "source_anchor": anc,
            "source_file": anc.get("source_file", ""),
        })
    for n in nodes:
        anc = n.get("source_anchor") or {}
        if spec.get("source_files") and not anc:
            warnings_out.append({
                "code": "UNANCHORED_DIAGRAM_ELEMENT",
                "message": f"Diagram node '{n['id']}' ({n.get('label')}) has no explicit source_anchor citation.",
            })
        mapping_elements.append({
            "element_id": f"node_{n['id']}",
            "kind": "node",
            "entity_type": n.get("type", "protein"),
            "label": n.get("label", n["id"]),
            "sublabel": n.get("sublabel", ""),
            "compartment": n.get("compartment", ""),
            "pos": n["pos"],
            "source_anchor": anc,
            "source_file": anc.get("source_file", ""),
        })
    for e in raw_edges:
        anc = e.get("source_anchor") or {}
        if spec.get("source_files") and not anc:
            warnings_out.append({
                "code": "UNANCHORED_DIAGRAM_ELEMENT",
                "message": f"Diagram edge '{e['id']}' ({e.get('source')} -> {e.get('target')}) has no explicit source_anchor citation.",
            })
        mapping_elements.append({
            "element_id": e["id"],
            "kind": "edge",
            "source_node": e.get("source"),
            "target_node": e.get("target"),
            "relation": e.get("relation", "activates"),
            "label": e.get("label", ""),
            "source_anchor": anc,
            "source_file": anc.get("source_file", ""),
        })

    mpl_available = False
    try:
        import matplotlib  # type: ignore

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt  # type: ignore
        import matplotlib.patches as mpatches  # type: ignore

        mpl_available = True
    except Exception:
        mpl_available = False

    if not mpl_available:
        _render_diagram_stdlib_svg(spec, comps, nodes, raw_edges, node_styles, font_info["font_stack"], svg_path)
        conv = convert_svg_to_pdf_and_png(svg_path, pdf_path=pdf_path, png_path=png_path, dpi=spec["export"]["dpi"])
        _write_diagram_reproduce_script(
            repro_path, spec_copy_name, input_dir, source_hashes,
            export_meta={"journal": journal_name, "dpi": int(spec["export"]["dpi"]), "formats": spec["export"]["formats"]},
        )
        write_text(legacy_repro_path, repro_path.read_text(encoding="utf-8"))
        mapping_doc = {
            "schema_version": "2.0.0",
            "mode": "diagram",
            "backend": "stdlib_svg_fallback",
            "source_files": [{"filename": k, "sha256": v} for k, v in sorted(source_hashes.items())],
            "element_count": len(mapping_elements),
            "elements": mapping_elements,
            "by_element": {e["element_id"]: e for e in mapping_elements},
        }
        write_json(output_dir / "source_data_mapping.json", mapping_doc)
        write_json(output_dir / "data_provenance.json", mapping_doc)
        write_json(work_dir / "data_provenance.json", mapping_doc)
        return {
            "backend": "stdlib_svg_fallback",
            "exports": {"svg": str(svg_path), "pdf": conv.get("pdf"), "png": conv.get("png"), "reproduce_script": str(repro_path), "legacy_reproduce_script": str(legacy_repro_path), "source_data_mapping": str(output_dir / "source_data_mapping.json"), "data_provenance": str(output_dir / "data_provenance.json")},
            "font_info": font_info,
            "panel_audits": [],
            "diagram_audit": {"node_count": len(nodes), "edge_count": len(raw_edges), "compartment_count": len(comps), "labels": [n.get("label", "") for n in nodes]},
            "mapping": mapping_doc,
            "warnings": warnings_out,
            "figsize": [9.6, 6.2],
            "dpi": spec["export"]["dpi"],
        }

    # --- MATPLOTLIB LAYERED PUBLICATION DIAGRAM RENDERER ---
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": font_info["font_stack"],
        "axes.unicode_minus": False,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "figure.facecolor": "#FFFFFF",
        "savefig.facecolor": "none" if spec["export"]["transparent"] else "#FFFFFF",
    })

    if spec.get("figsize") and len(spec["figsize"]) == 2:
        fig_w, fig_h = float(spec["figsize"][0]), float(spec["figsize"][1])
    else:
        fig_w, fig_h = 8.4, 5.6

    dpi = int(spec["export"]["dpi"])
    fig, ax = plt.subplots(figsize=(fig_w, fig_h), dpi=dpi)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    # Title
    if spec.get("title"):
        t_el = ax.text(50.0, 96.2, str(spec["title"]), ha="center", va="center",
                       fontsize=preset["title_size"] + 2.0, fontweight="bold", color="#0F172A")
        t_el.set_gid("fig_title")

    # Layer 1: Compartments
    comp_fills = ["#F8FAFC", "#F0F9FF", "#FDF4FF", "#F0FDF4", "#FFFBEB"]
    comp_edges = ["#94A3B8", "#38BDF8", "#C084FC", "#4ADE80", "#FBBF24"]
    for ci, c in enumerate(comps):
        bx, by, bw, bh = [float(v) for v in c["bounds"]]
        fill = c.get("fill") or comp_fills[ci % len(comp_fills)]
        ec = c.get("edge") or comp_edges[ci % len(comp_edges)]
        bstyle = str(c.get("border_style", "solid")).lower()
        ls = "--" if bstyle == "dashed" else "-"
        lw = 1.6 if bstyle == "membrane" else 1.2
        box = mpatches.FancyBboxPatch(
            (bx, by), bw, bh, boxstyle="round,pad=0.35,rounding_size=1.8",
            facecolor=fill, edgecolor=ec, linestyle=ls, linewidth=lw, zorder=1,
        )
        box.set_gid(f"comp_{c['id']}")
        ax.add_patch(box)
        if bstyle == "membrane":
            inner = mpatches.FancyBboxPatch(
                (bx + 0.7, by + 0.7), bw - 1.4, bh - 1.4, boxstyle="round,pad=0.2,rounding_size=1.5",
                facecolor="none", edgecolor=ec, linestyle="-", linewidth=0.85, alpha=0.7, zorder=1.1,
            )
            ax.add_patch(inner)
            # Subtle phospholipid bilayer motif along top plasma-membrane boundary
            y_top_m = by + bh + 0.22
            y_bot_m = by + bh - 0.88
            step_lip = 1.65
            x_cur = bx + 2.4
            xs_lip: List[float] = []
            while x_cur <= bx + bw - 2.4:
                xs_lip.append(x_cur)
                x_cur += step_lip
            if xs_lip:
                for lx in xs_lip:
                    ax.plot([lx, lx], [y_bot_m + 0.22, y_top_m - 0.22], color="#CBD5E1", linewidth=0.55, zorder=1.15)
                ax.scatter(xs_lip, [y_top_m] * len(xs_lip), s=11, facecolor="#E2E8F0", edgecolor=ec, linewidth=0.55, zorder=1.2)
                ax.scatter(xs_lip, [y_bot_m] * len(xs_lip), s=11, facecolor="#E2E8F0", edgecolor=ec, linewidth=0.55, zorder=1.2)
        # Header badge pill inside top-left (auto-flip to top-right if any vertical edge crosses top-left)
        hdr_x = bx + 1.6
        hdr_ha = "left"
        explicit_align = str(c.get("header_align", "")).lower()
        if explicit_align == "right":
            hdr_x, hdr_ha = bx + bw - 1.6, "right"
        elif explicit_align != "left":
            top_y = by + bh
            left_span_x = bx + min(bw * 0.42, 34.0)
            for e_chk in raw_edges:
                s_n, t_n = node_map.get(e_chk.get("source")), node_map.get(e_chk.get("target"))
                if not s_n or not t_n:
                    continue
                y_lo_e, y_hi_e = sorted([s_n["pos"][1], t_n["pos"][1]])
                if y_lo_e < top_y < y_hi_e:
                    frac = (top_y - s_n["pos"][1]) / (t_n["pos"][1] - s_n["pos"][1])
                    x_cross = s_n["pos"][0] + frac * (t_n["pos"][0] - s_n["pos"][0])
                    if bx <= x_cross <= left_span_x:
                        hdr_x, hdr_ha = bx + bw - 1.6, "right"
                        break
        hdr_y = (by + bh - 2.2) if bstyle == "membrane" else (by + bh - 1.5)
        hdr = ax.text(
            hdr_x, hdr_y, str(c["label"]), ha=hdr_ha, va="top",
            fontsize=max(preset["axis_label_size"] - 0.5, 7.5), fontweight="bold", color="#1E293B",
            bbox=dict(boxstyle="round,pad=0.22", facecolor="#FFFFFF", edgecolor=ec, linewidth=0.8, alpha=0.94),
            zorder=4.0,
        )
        hdr.set_gid(f"comp_label_{c['id']}")

    # Layer 2: Edges (drawn under nodes with clean boundary clipping)
    relations_used: set[str] = set()
    for e in raw_edges:
        src = node_map.get(e.get("source"))
        tgt = node_map.get(e.get("target"))
        if not src or not tgt:
            continue
        rel = str(e.get("relation", "activates")).lower()
        relations_used.add(rel)

        x1, y1 = _clip_segment_to_box(src["pos"][0], src["pos"][1], src["_w"]/2, src["_h"]/2, tgt["pos"][0], tgt["pos"][1], pad=0.5)
        x2, y2 = _clip_segment_to_box(tgt["pos"][0], tgt["pos"][1], tgt["_w"]/2, tgt["_h"]/2, src["pos"][0], src["pos"][1], pad=0.7)

        default_col = "#B91C1C" if rel == "inhibits" else ("#0F766E" if rel in {"translocates", "phosphorylates", "modifies"} else "#1E293B")
        col = e.get("color") or default_col
        ls = "--" if rel in {"translocates", "indirect", "feedback"} else "-"
        rad = float(e.get("curve", 0.0))

        if rel == "inhibits":
            # Draw shaft + perpendicular blunt T-bar at target perimeter
            arr = mpatches.FancyArrowPatch(
                (x1, y1), (x2, y2), arrowstyle="-", linestyle=ls,
                connectionstyle=f"arc3,rad={rad}", color=col, linewidth=1.6, zorder=2.5,
            )
            arr.set_gid(e["id"])
            ax.add_patch(arr)
            dx, dy = x2 - x1, y2 - y1
            norm = math.hypot(dx, dy) or 1.0
            px, py = -dy / norm * 1.45, dx / norm * 1.45
            tbar, = ax.plot([x2 - px, x2 + px], [y2 - py, y2 + py], color=col, linewidth=2.1, solid_capstyle="butt", zorder=2.8)
            tbar.set_gid(f"{e['id']}_tbar")
        elif rel == "binds":
            arr = mpatches.FancyArrowPatch(
                (x1, y1), (x2, y2), arrowstyle="<->", mutation_scale=10, linestyle="-",
                connectionstyle=f"arc3,rad={rad}", color=col, linewidth=1.5, zorder=2.5,
            )
            arr.set_gid(e["id"])
            ax.add_patch(arr)
        else:
            arr = mpatches.FancyArrowPatch(
                (x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=13, linestyle=ls,
                connectionstyle=f"arc3,rad={rad}", color=col, linewidth=1.6, zorder=2.5,
            )
            arr.set_gid(e["id"])
            ax.add_patch(arr)

        # Midpoint label or modification badge (P / Ub / Ac)
        mx = (x1 + x2) / 2.0 - rad * (y2 - y1) * 0.5
        my = (y1 + y2) / 2.0 + rad * (x2 - x1) * 0.5
        badge = e.get("badge") or ("P" if rel == "phosphorylates" else "")
        if badge:
            b_el = ax.text(
                mx, my, str(badge), ha="center", va="center",
                fontsize=7.0, fontweight="bold", color="#78350F",
                bbox=dict(boxstyle="circle,pad=0.22", facecolor="#FEF08A", edgecolor="#B45309", linewidth=0.9),
                zorder=4.5,
            )
            b_el.set_gid(f"{e['id']}_badge")
        if e.get("label"):
            lbl_str = str(e["label"])
            is_horiz = abs(y2 - y1) < 3.5
            gap_x = abs(x2 - x1)
            est_lbl_w = _visual_text_len(lbl_str) * 0.78 + 2.4
            if is_horiz and not badge and gap_x < est_lbl_w + 2.5:
                # Short intra-layer horizontal edge: lift label cleanly above both node boxes with subtle leader
                box_top = max(src["pos"][1] + src["_h"] / 2.0, tgt["pos"][1] + tgt["_h"] / 2.0)
                lbl_x = mx
                lbl_y = box_top + 2.1
                lbl_ha = "center"
                ax.plot([mx, mx], [my + 0.6, lbl_y - 1.0], color="#94A3B8", linestyle=":", linewidth=0.75, zorder=3.8)
            else:
                ly_off = 2.8 if badge else (2.4 if (is_horiz and gap_x < 14.0) else 0.0)
                lx_off = 3.2 if (not is_horiz and abs(x2 - x1) < 3.5 and not badge) else 0.0
                lbl_x = mx + lx_off
                lbl_y = my + ly_off
                lbl_ha = "left" if lx_off > 0 else "center"
            elbl = ax.text(
                lbl_x, lbl_y, lbl_str,
                ha=lbl_ha, va="center",
                fontsize=max(preset["annotation_size"] - 0.3, 6.8), color="#1E293B",
                bbox=dict(boxstyle="round,pad=0.16", facecolor="#FFFFFF", edgecolor="none", alpha=0.92),
                zorder=4.2,
            )
            elbl.set_gid(f"{e['id']}_label")

    # Layer 3: Nodes
    types_used: List[str] = []
    for n in nodes:
        ntype = str(n.get("type", "protein")).lower()
        if ntype not in types_used:
            types_used.append(ntype)
        st = node_styles.get(ntype, node_styles["default"])
        fill = n.get("fill") or st["fill"]
        ec = n.get("edge") or st["edge"]
        tcol = st.get("text", "#111827")
        shape = st.get("shape", "round")

        cx, cy = float(n["pos"][0]), float(n["pos"][1])
        nw, nh = float(n["_w"]), float(n["_h"])

        if shape == "ellipse":
            patch = mpatches.Ellipse((cx, cy), width=nw, height=nh, facecolor=fill, edgecolor=ec, linewidth=1.6, zorder=3)
        elif shape == "diamond":
            verts = [(cx, cy + nh/2), (cx + nw/2, cy), (cx, cy - nh/2), (cx - nw/2, cy)]
            patch = mpatches.Polygon(verts, closed=True, facecolor=fill, edgecolor=ec, linewidth=1.6, zorder=3)
        elif shape == "rect":
            patch = mpatches.FancyBboxPatch((cx - nw/2, cy - nh/2), nw, nh, boxstyle="round,pad=0.15,rounding_size=0.4",
                                            facecolor=fill, edgecolor=ec, linewidth=1.6, zorder=3)
        elif shape == "stadium":
            patch = mpatches.FancyBboxPatch((cx - nw/2, cy - nh/2), nw, nh, boxstyle="round,pad=0.15,rounding_size=2.6",
                                            facecolor=fill, edgecolor=ec, linewidth=1.8, zorder=3)
        else:
            lw_n = 2.0 if shape == "round_thick" else 1.55
            patch = mpatches.FancyBboxPatch((cx - nw/2, cy - nh/2), nw, nh, boxstyle="round,pad=0.18,rounding_size=1.4",
                                            facecolor=fill, edgecolor=ec, linewidth=lw_n, zorder=3)
        patch.set_gid(f"node_{n['id']}")
        ax.add_patch(patch)

        lbl_text = "\n".join(_wrap_node_label(str(n.get("label", n["id"])), max_units=19.0))
        sub_text = "\n".join(_wrap_node_label(str(n.get("sublabel", "")), max_units=23.0)) if n.get("sublabel") else ""
        is_italic = bool(n.get("italic")) if "italic" in n else bool(st.get("italic", False))
        fstyle = "italic" if is_italic else "normal"

        if sub_text:
            t1 = ax.text(cx, cy + nh * 0.14, lbl_text, ha="center", va="center",
                         fontsize=preset["axis_label_size"], fontweight="bold", fontstyle=fstyle, color=tcol, zorder=3.5)
            t2 = ax.text(cx, cy - nh * 0.22, sub_text, ha="center", va="center",
                         fontsize=max(preset["tick_size"] - 0.6, 6.5), color="#334155", zorder=3.5)
            t1.set_gid(f"node_{n['id']}_label")
            t2.set_gid(f"node_{n['id']}_sublabel")
        else:
            t1 = ax.text(cx, cy, lbl_text, ha="center", va="center",
                         fontsize=preset["axis_label_size"], fontweight="bold", fontstyle=fstyle, color=tcol, zorder=3.5)
            t1.set_gid(f"node_{n['id']}_label")

    # Layer 4: Compact Interaction & Entity Legend Strip (bottom, non-overlapping)
    if diag.get("show_legend", True):
        leg_items: List[Tuple[str, str, str]] = []
        if any(r in relations_used for r in ("activates", "flow", "phosphorylates", "modifies")):
            leg_items.append(("arrow", "#1E293B", "Activation / Flow"))
        if "inhibits" in relations_used:
            leg_items.append(("tbar", "#B91C1C", "Inhibition"))
        if any(r in relations_used for r in ("translocates", "indirect", "feedback")):
            leg_items.append(("dashed", "#0F766E", "Translocation / Indirect"))
        if "phosphorylates" in relations_used:
            leg_items.append(("badge", "#B45309", "Phosphorylation (P)"))

        if leg_items:
            ly = 6.2
            lx_start = 5.0
            step_x = min(22.0, 90.0 / max(len(leg_items), 1))
            for li, (kind, col, text_lbl) in enumerate(leg_items):
                x0 = lx_start + li * step_x
                if kind == "arrow":
                    ax.annotate("", xy=(x0 + 4.2, ly), xytext=(x0, ly), arrowprops=dict(arrowstyle="-|>", color=col, lw=1.4))
                elif kind == "dashed":
                    ax.annotate("", xy=(x0 + 4.2, ly), xytext=(x0, ly), arrowprops=dict(arrowstyle="-|>", color=col, lw=1.4, ls="--"))
                elif kind == "tbar":
                    ax.plot([x0, x0 + 3.8], [ly, ly], color=col, lw=1.5)
                    ax.plot([x0 + 3.8, x0 + 3.8], [ly - 1.1, ly + 1.1], color=col, lw=1.9)
                elif kind == "badge":
                    ax.text(x0 + 2.0, ly, "P", ha="center", va="center", fontsize=6.5, fontweight="bold", color="#78350F",
                            bbox=dict(boxstyle="circle,pad=0.18", facecolor="#FEF08A", edgecolor=col, lw=0.8))
                ax.text(x0 + 5.0, ly, text_lbl, ha="left", va="center", fontsize=preset["legend_size"], color="#1E293B")

    # Caption / Provenance footer
    if spec.get("caption"):
        cap_el = ax.text(4.0, 1.5, str(spec["caption"]), ha="left", va="bottom",
                         fontsize=max(preset["annotation_size"] - 0.5, 6.5), color="#475569")
        cap_el.set_gid("fig_caption")

    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    save_kw = {"transparent": bool(spec["export"]["transparent"]), "bbox_inches": "tight", "pad_inches": 0.08}
    fig.savefig(svg_path, format="svg", **save_kw)
    fig.savefig(pdf_path, format="pdf", **save_kw)
    fig.savefig(png_path, format="png", dpi=dpi, **save_kw)
    plt.close(fig)

    extra_exports: Dict[str, str] = {}
    try:
        from PIL import Image  # type: ignore

        gray_p = output_dir / f"{basename}_grayscale.png"
        with Image.open(png_path) as im:
            im.convert("L").save(gray_p, dpi=(dpi, dpi))
        extra_exports["grayscale_png"] = str(gray_p)
    except Exception:
        pass
    if "pptx" in spec.get("export", {}).get("formats", []):
        pp = output_dir / f"{basename}.pptx"
        ok_pptx, msg_pptx = export_figure_pptx(
            png_path=png_path,
            pptx_path=pp,
            title=str(spec.get("title") or ""),
            caption=str(spec.get("caption") or ""),
            source_hashes=source_hashes,
            reproduce_cmd=f"python -B {repro_path.name}",
        )
        if ok_pptx:
            extra_exports["pptx"] = msg_pptx
        else:
            warnings_out.append({
                "code": "OPTIONAL_EXPORT_UNAVAILABLE",
                "message": f"Optional PPTX export skipped ({msg_pptx}).",
            })

    _write_diagram_reproduce_script(
        repro_path, spec_copy_name, input_dir, source_hashes,
        export_meta={"journal": journal_name, "dpi": int(spec["export"]["dpi"]), "formats": spec["export"]["formats"]},
    )
    write_text(legacy_repro_path, repro_path.read_text(encoding="utf-8"))
    mapping_doc = {
        "schema_version": "2.0.0",
        "mode": "diagram",
        "backend": "matplotlib",
        "journal_preset": journal_name,
        "source_files": [{"filename": k, "sha256": v} for k, v in sorted(source_hashes.items())],
        "element_count": len(mapping_elements),
        "elements": mapping_elements,
        "by_element": {e["element_id"]: e for e in mapping_elements},
    }
    write_json(output_dir / "source_data_mapping.json", mapping_doc)
    write_json(output_dir / "data_provenance.json", mapping_doc)
    write_json(work_dir / "data_provenance.json", mapping_doc)

    exports_dict = {
        "svg": str(svg_path),
        "pdf": str(pdf_path),
        "png": str(png_path),
        "reproduce_script": str(repro_path),
        "legacy_reproduce_script": str(legacy_repro_path),
        "spec_json": str(output_dir / spec_copy_name),
        "source_data_mapping": str(output_dir / "source_data_mapping.json"),
        "data_provenance": str(output_dir / "data_provenance.json"),
    }
    exports_dict.update(extra_exports)

    return {
        "backend": "matplotlib",
        "exports": exports_dict,
        "font_info": font_info,
        "panel_audits": [],
        "diagram_audit": {
            "node_count": len(nodes),
            "edge_count": len(raw_edges),
            "compartment_count": len(comps),
            "labels": [str(n.get("label", "")) for n in nodes],
        },
        "mapping": mapping_doc,
        "warnings": warnings_out,
        "figsize": [fig_w, fig_h],
        "dpi": dpi,
    }
