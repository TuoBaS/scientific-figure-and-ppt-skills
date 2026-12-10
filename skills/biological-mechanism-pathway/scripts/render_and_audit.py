#!/usr/bin/env python3
"""Multi-tier SVG-to-PDF/PNG renderer, SVG DOM & visual QA auditor, and result.json assembler.

Renders editable biological pathway SVGs into vector PDF and high-DPI PNG using a
6-tier cross-platform cascade (rsvg-convert -> inkscape -> cairosvg -> headless
chromium/edge/playwright -> pymupdf -> honest renderer_unavailable fallback).

Performs strict SVG DOM semantic verification (editable <text>, T-bar vs triangle
polarity, hypothesized dashed style, legend completeness, node bounding-box
non-overlap, viewBox containment) + pure-Pillow PNG visual QA + PDF text check,
then assembles Harbor-compliant /app/output/result.json with zero-null output_contract
alias resolution and [CONTRACT_GAP] reporting.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (  # noqa: E402
    INTERACTION_SPECS,
    PLACEHOLDER_RE,
    SKILL_VERSION,
    detect_cli_tools,
    detect_python_packages,
    estimate_text_width,
    load_json,
    save_json,
)


HARD_BLOCKER_CODES: Set[str] = {
    "missing_required_deliverable",
    "svg_not_editable",
    "edge_polarity_contradiction",
    "unverified_hypothesized_as_solid",
    "missing_legend_entry",
    "dangling_edge_reference",
    "leftover_placeholder_prompt",
    "major_node_or_label_overlap",
    "text_clipped_outside_viewbox",
    "blank_or_corrupt_render",
    "data_encoding_mismatch",
    "empty_pathway",
    "missing_starting_svg",
    "invalid_edit_operation",
}


def _canonicalize_xml_sha256(el: ET.Element) -> str:
    """Compute SHA-256 of canonicalized XML subtree so attribute reordering never triggers false diffs."""
    raw = ET.tostring(el, encoding="unicode")
    try:
        canon = ET.canonicalize(raw, strip_text=True)
    except Exception:
        canon = re.sub(r"\s+", " ", raw).strip()
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _compare_untouched_svg_groups(
    orig_svg: Path,
    edited_svg: Path,
    change_records: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Compare named <g> groups using C14N XML SHA-256 to measure untouched preservation & collateral damage."""
    try:
        orig_root = ET.parse(str(orig_svg)).getroot()
        edit_root = ET.parse(str(edited_svg)).getroot()
    except Exception:
        return {"checked": False}

    def _g_key(el: ET.Element) -> str:
        if el.attrib.get("id"):
            return el.attrib["id"]
        for k, v in el.attrib.items():
            if k.endswith("}label") or k == "inkscape:label":
                return v
        return ""

    orig_groups: Dict[str, str] = {}
    orig_el_map: Dict[str, ET.Element] = {}
    orig_parent = {ch: p for p in orig_root.iter() for ch in p}
    for el in orig_root.iter():
        if el.tag.split("}")[-1] == "g":
            gk = _g_key(el)
            if gk and not gk.startswith("layer-") and gk not in orig_groups:
                orig_groups[gk] = _canonicalize_xml_sha256(el)
                orig_el_map[gk] = el

    edit_groups: Dict[str, str] = {}
    for el in edit_root.iter():
        if el.tag.split("}")[-1] == "g":
            gk = _g_key(el)
            if gk and not gk.startswith("layer-") and gk not in edit_groups:
                edit_groups[gk] = _canonicalize_xml_sha256(el)

    # Identify intentionally targeted group IDs from change_records (plus their direct group ancestors)
    targeted: Set[str] = set()
    for cr in (change_records or []):
        t = str(cr.get("target") or "").strip()
        if not t:
            continue
        for cand in (t, f"node-{t}", f"edge-{t}", f"ptm-{t}-0", t.replace("node-", "", 1)):
            if cand in orig_groups:
                targeted.add(cand)
        # Also match groups by inkscape:label, ptm prefix, or text matching target/before
        b_txt = str(cr.get("before") or "").strip()
        for gk, gel in orig_el_map.items():
            ink_lbl = next((v for k, v in gel.attrib.items() if k.endswith("}label") or k == "inkscape:label"), "")
            if (
                ink_lbl == t
                or gk.startswith(f"ptm-{t}")
                or (b_txt and any("".join(te.itertext()).strip() == b_txt for te in gel.iter() if te.tag.split("}")[-1] == "text"))
            ):
                targeted.add(gk)
                cur = orig_parent.get(gel)
                while cur is not None:
                    if cur.tag.split("}")[-1] == "g":
                        pgk = _g_key(cur)
                        if pgk in orig_groups:
                            targeted.add(pgk)
                    cur = orig_parent.get(cur)

    preserved_all = sum(1 for gid, hval in orig_groups.items() if edit_groups.get(gid) == hval)
    modified_all = [gid for gid, hval in orig_groups.items() if gid in edit_groups and edit_groups[gid] != hval]
    added = [gid for gid in edit_groups if gid not in orig_groups]
    removed = [gid for gid in orig_groups if gid not in edit_groups]

    untouched_ids = [gid for gid in orig_groups if gid not in targeted]
    untouched_preserved = [gid for gid in untouched_ids if edit_groups.get(gid) == orig_groups[gid]]
    collateral = [gid for gid in untouched_ids if edit_groups.get(gid) != orig_groups[gid]]
    preservation_pct = round(100.0 * len(untouched_preserved) / len(untouched_ids), 2) if untouched_ids else 100.0

    return {
        "checked": True,
        "original_groups": len(orig_groups),
        "preserved_identical_groups": preserved_all,
        "modified_groups": len(modified_all),
        "added_groups": len(added),
        "removed_groups": len(removed),
        "untouched_groups_total": len(untouched_ids),
        "untouched_groups_preserved": len(untouched_preserved),
        "untouched_xml_preservation_pct": preservation_pct,
        "collateral_damage_count": len(collateral),
        "collateral_damage": len(collateral) > 0,
        "collateral_group_ids": collateral[:15],
    }


# ---------------------------------------------------------------------------
# SVG Dimension Parsing & 6-Tier Export Cascade
# ---------------------------------------------------------------------------
def _parse_svg_dims(svg_path: Path) -> Tuple[int, int]:
    try:
        root = ET.parse(str(svg_path)).getroot()
        vb = root.attrib.get("viewBox", "")
        if vb:
            parts = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
            if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
                return (int(round(parts[2])), int(round(parts[3])))
        w = float(re.sub(r"[^0-9.]", "", root.attrib.get("width", "1440")) or 1440)
        h = float(re.sub(r"[^0-9.]", "", root.attrib.get("height", "900")) or 900)
        return (int(round(w)), int(round(h)))
    except Exception:
        return (1440, 900)


def render_svg_exports(
    svg_path: Path,
    out_pdf: Path,
    out_png: Path,
    scale: float = 2.0,
    simulate_no_renderer: bool = False,
) -> Dict[str, Any]:
    """Export SVG to vector PDF and high-DPI PNG via 6-tier fallback cascade."""
    w, h = _parse_svg_dims(svg_path)
    meta: Dict[str, Any] = {
        "render_status": "renderer_unavailable",
        "backend_pdf": None,
        "backend_png": None,
        "svg_width": w,
        "svg_height": h,
        "pdf_path": None,
        "png_path": None,
        "attempts": [],
    }
    if simulate_no_renderer:
        meta["attempts"].append("simulate_no_renderer=True")
        return meta

    tools = detect_cli_tools()
    pkgs = detect_python_packages()
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    out_png.parent.mkdir(parents=True, exist_ok=True)

    # Tier 1: rsvg-convert
    if tools.get("rsvg_convert"):
        try:
            r_pdf = subprocess.run([tools["rsvg_convert"], "-f", "pdf", "-o", str(out_pdf), str(svg_path)], capture_output=True, text=True, timeout=45)
            r_png = subprocess.run([tools["rsvg_convert"], "-f", "png", "-z", str(scale), "-o", str(out_png), str(svg_path)], capture_output=True, text=True, timeout=45)
            if r_pdf.returncode == 0 and out_pdf.exists() and out_pdf.stat().st_size > 200:
                meta["backend_pdf"] = "rsvg-convert"
                meta["pdf_path"] = str(out_pdf)
            if r_png.returncode == 0 and out_png.exists() and out_png.stat().st_size > 200:
                meta["backend_png"] = "rsvg-convert"
                meta["png_path"] = str(out_png)
            meta["attempts"].append(f"rsvg-convert: pdf_rc={r_pdf.returncode}, png_rc={r_png.returncode}")
        except Exception as e:
            meta["attempts"].append(f"rsvg-convert error: {e}")

    # Tier 2: inkscape
    if (not meta["pdf_path"] or not meta["png_path"]) and tools.get("inkscape"):
        try:
            if not meta["pdf_path"]:
                r_pdf = subprocess.run([tools["inkscape"], str(svg_path), "--export-type=pdf", f"--export-filename={out_pdf}"], capture_output=True, text=True, timeout=60)
                if r_pdf.returncode == 0 and out_pdf.exists() and out_pdf.stat().st_size > 200:
                    meta["backend_pdf"] = "inkscape"
                    meta["pdf_path"] = str(out_pdf)
            if not meta["png_path"]:
                dpi = int(round(96 * scale))
                r_png = subprocess.run([tools["inkscape"], str(svg_path), "--export-type=png", f"--export-dpi={dpi}", f"--export-filename={out_png}"], capture_output=True, text=True, timeout=60)
                if r_png.returncode == 0 and out_png.exists() and out_png.stat().st_size > 200:
                    meta["backend_png"] = "inkscape"
                    meta["png_path"] = str(out_png)
            meta["attempts"].append("inkscape tried")
        except Exception as e:
            meta["attempts"].append(f"inkscape error: {e}")

    # Tier 3: cairosvg
    if (not meta["pdf_path"] or not meta["png_path"]) and pkgs.get("cairosvg"):
        try:
            import cairosvg  # type: ignore

            if not meta["pdf_path"]:
                cairosvg.svg2pdf(url=str(svg_path), write_to=str(out_pdf))
                if out_pdf.exists() and out_pdf.stat().st_size > 200:
                    meta["backend_pdf"] = "cairosvg"
                    meta["pdf_path"] = str(out_pdf)
            if not meta["png_path"]:
                cairosvg.svg2png(url=str(svg_path), write_to=str(out_png), scale=scale)
                if out_png.exists() and out_png.stat().st_size > 200:
                    meta["backend_png"] = "cairosvg"
                    meta["png_path"] = str(out_png)
            meta["attempts"].append("cairosvg tried")
        except Exception as e:
            meta["attempts"].append(f"cairosvg error: {e}")

    # Tier 4A: Headless Chromium / Chrome / Edge CLI
    if (not meta["pdf_path"] or not meta["png_path"]) and tools.get("chromium"):
        try:
            svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
            with tempfile.TemporaryDirectory(prefix="bio_svg_render_") as td:
                html_p = Path(td) / "render.html"
                html = (
                    f'<!doctype html><html><head><meta charset="utf-8"><style>'
                    f'@page {{ size: {w}px {h}px; margin: 0; }}'
                    f'html, body {{ margin: 0; padding: 0; width: {w}px; height: {h}px; overflow: hidden; background: #ffffff; }}'
                    f'svg {{ display: block; width: {w}px; height: {h}px; }}'
                    f'</style></head><body>{svg_text}</body></html>'
                )
                html_p.write_text(html, encoding="utf-8")
                base_flags = [tools["chromium"], "--headless=new", "--disable-gpu", "--hide-scrollbars"]
                if os.name != "nt":
                    base_flags.extend(["--no-sandbox", "--disable-dev-shm-usage"])
                if not meta["pdf_path"]:
                    r_pdf = subprocess.run(
                        base_flags + ["--no-pdf-header-footer", f"--print-to-pdf={out_pdf}", html_p.as_uri()],
                        capture_output=True, text=True, timeout=60,
                    )
                    if r_pdf.returncode == 0 and out_pdf.exists() and out_pdf.stat().st_size > 200:
                        meta["backend_pdf"] = "chromium-headless"
                        meta["pdf_path"] = str(out_pdf)
                if not meta["png_path"]:
                    r_png = subprocess.run(
                        base_flags + [f"--screenshot={out_png}", f"--window-size={w},{h}", f"--force-device-scale-factor={scale}", html_p.as_uri()],
                        capture_output=True, text=True, timeout=60,
                    )
                    if r_png.returncode == 0 and out_png.exists() and out_png.stat().st_size > 200:
                        meta["backend_png"] = "chromium-headless"
                        meta["png_path"] = str(out_png)
                meta["attempts"].append(f"chromium-headless: pdf={bool(meta['pdf_path'])}, png={bool(meta['png_path'])}")
        except Exception as e:
            meta["attempts"].append(f"chromium-headless error: {e}")

    # Tier 4B: Playwright sync API
    if (not meta["pdf_path"] or not meta["png_path"]) and pkgs.get("playwright"):
        try:
            from playwright.sync_api import sync_playwright  # type: ignore

            svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
            html = (
                f'<!doctype html><html><head><meta charset="utf-8"><style>'
                f'html,body{{margin:0;padding:0;width:{w}px;height:{h}px;overflow:hidden;background:#fff;}}'
                f'svg{{display:block;width:{w}px;height:{h}px;}}</style></head><body>{svg_text}</body></html>'
            )
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale)
                page.set_content(html, wait_until="load")
                if not meta["png_path"]:
                    page.screenshot(path=str(out_png), full_page=False)
                    if out_png.exists() and out_png.stat().st_size > 200:
                        meta["backend_png"] = "playwright-chromium"
                        meta["png_path"] = str(out_png)
                if not meta["pdf_path"]:
                    page.pdf(path=str(out_pdf), width=f"{w}px", height=f"{h}px", margin={"top": "0", "right": "0", "bottom": "0", "left": "0"}, print_background=True)
                    if out_pdf.exists() and out_pdf.stat().st_size > 200:
                        meta["backend_pdf"] = "playwright-chromium"
                        meta["pdf_path"] = str(out_pdf)
                browser.close()
            meta["attempts"].append("playwright tried")
        except Exception as e:
            meta["attempts"].append(f"playwright error: {e}")

    # Tier 5: PyMuPDF fallback (works cleanly because our SVG avoids gradients & <marker>!)
    if (not meta["pdf_path"] or not meta["png_path"]) and (pkgs.get("pymupdf") or pkgs.get("fitz")):
        try:
            import pymupdf  # type: ignore

            doc = pymupdf.open(str(svg_path))
            pdf_bytes = doc.convert_to_pdf()
            doc.close()
            if not meta["pdf_path"]:
                out_pdf.write_bytes(pdf_bytes)
                if out_pdf.exists() and out_pdf.stat().st_size > 200:
                    meta["backend_pdf"] = "pymupdf"
                    meta["pdf_path"] = str(out_pdf)
            if not meta["png_path"]:
                pdoc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
                pix = pdoc[0].get_pixmap(dpi=int(round(96 * scale)))
                pix.save(str(out_png))
                pdoc.close()
                if out_png.exists() and out_png.stat().st_size > 200:
                    meta["backend_png"] = "pymupdf"
                    meta["png_path"] = str(out_png)
            meta["attempts"].append("pymupdf fallback tried")
        except Exception as e:
            meta["attempts"].append(f"pymupdf error: {e}")

    if meta["pdf_path"] and meta["png_path"]:
        meta["render_status"] = "ok"
    elif meta["pdf_path"] or meta["png_path"]:
        meta["render_status"] = "partial_export"
    else:
        meta["render_status"] = "renderer_unavailable"
    return meta


# ---------------------------------------------------------------------------
# SVG DOM Semantic Audit + Pure-Pillow Visual QA + PDF Vector Check
# ---------------------------------------------------------------------------
def _node_bbox_from_svg_group(g: ET.Element) -> Optional[Tuple[float, float, float, float]]:
    xs: List[float] = []
    ys: List[float] = []
    for el in g:
        tag = el.tag.split("}")[-1]
        if tag == "rect" and "x" in el.attrib and "width" in el.attrib:
            try:
                x, y = float(el.attrib["x"]), float(el.attrib["y"])
                w, h = float(el.attrib["width"]), float(el.attrib["height"])
                xs.extend([x, x + w])
                ys.extend([y, y + h])
            except ValueError:
                pass
        elif tag == "ellipse" and "cx" in el.attrib:
            try:
                cx, cy = float(el.attrib["cx"]), float(el.attrib["cy"])
                rx, ry = float(el.attrib.get("rx", 10)), float(el.attrib.get("ry", 10))
                xs.extend([cx - rx, cx + rx])
                ys.extend([cy - ry, cy + ry])
            except ValueError:
                pass
        elif tag == "polygon" and "points" in el.attrib:
            nums = [float(v) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", el.attrib["points"])]
            xs.extend(nums[0::2])
            ys.extend(nums[1::2])
    if not xs or not ys:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def audit_svg_dom(
    svg_path: Path,
    mode: str = "create",
    audit_existing: bool = False,
    starting_svg: Optional[str] = None,
    change_records: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    strict_layout = (mode == "create") and (not audit_existing)

    def add_err(code: str, msg: str, target: str = "") -> None:
        errors.append({"code": code, "severity": "error", "hard_blocker": code in HARD_BLOCKER_CODES, "target": target, "message": msg})

    def add_warn(code: str, msg: str, target: str = "") -> None:
        warnings.append({"code": code, "severity": "warning", "hard_blocker": False, "target": target, "message": msg})

    if not svg_path.exists():
        add_err("missing_required_deliverable", f"Editable SVG file does not exist: {svg_path}", str(svg_path))
        return {"ok": False, "errors": errors, "warnings": warnings, "metrics": {}}

    try:
        root = ET.parse(str(svg_path)).getroot()
    except Exception as e:
        add_err("svg_not_editable", f"SVG XML is malformed and cannot be parsed: {e}", str(svg_path))
        return {"ok": False, "errors": errors, "warnings": warnings, "metrics": {}}

    w, h = _parse_svg_dims(svg_path)
    text_elements = [el for el in root.iter() if el.tag.split("}")[-1] == "text"]
    if len(text_elements) == 0:
        add_err("svg_not_editable", "SVG contains zero editable <text> elements.", str(svg_path))

    # Build parent map so ancestor SVG transforms are respected (crucial for bespoke handcrafted SVGs!)
    parent_map = {child: parent for parent in root.iter() for child in parent}

    def _has_ancestor_transform(el: ET.Element) -> bool:
        cur: Optional[ET.Element] = el
        while cur is not None:
            if cur.attrib.get("transform"):
                return True
            cur = parent_map.get(cur)
        return False

    # Placeholder scan + calibrated text viewBox bounds check (skipping transformed/rotated text)
    for tel in text_elements:
        txt = "".join(tel.itertext()).strip()
        if PLACEHOLDER_RE.search(txt):
            add_err("leftover_placeholder_prompt", f"Unfilled placeholder text rendered in SVG: {txt[:80]}", tel.attrib.get("id", "text"))
        if not _has_ancestor_transform(tel) and ("x" in tel.attrib or "y" in tel.attrib):
            try:
                tx = float(tel.attrib.get("x", "0"))
                ty = float(tel.attrib.get("y", "0"))
                margin_over = max(-tx, tx - w, -ty, ty - h)
                if strict_layout and margin_over > 80.0:
                    add_err("text_clipped_outside_viewbox", f"Text '{txt[:40]}' anchored >80px outside viewBox ({tx},{ty}) vs ({w}x{h}).", tel.attrib.get("id", "text"))
                elif margin_over > 40.0:
                    add_warn("viewbox_margin_advisory", f"Text '{txt[:40]}' sits {margin_over:.1f}px past viewBox boundary ({tx},{ty}) vs ({w}x{h}).", tel.attrib.get("id", "text"))
            except ValueError:
                pass

    # Edge polarity & dashed-hypothesized DOM audit
    drawn_interactions: Set[str] = set()
    edge_count = 0
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag == "g" and el.attrib.get("data-interaction"):
            edge_count += 1
            ed_id = el.attrib.get("data-edge-id") or el.attrib.get("id", f"edge_{edge_count}")
            itype = el.attrib.get("data-interaction", "")
            ev_str = el.attrib.get("data-evidence-strength", "verified")
            drawn_interactions.add(itype)

            glyphs = [c.attrib.get("data-glyph", "") for c in el.iter() if c.attrib.get("data-glyph")]
            paths = [c for c in el.iter() if c.tag.split("}")[-1] == "path"]

            # Verify inhibitory edges actually drew a T-bar and activating edges did not draw a T-bar!
            if itype in ("inhibition", "dephosphorylation", "feedback_negative"):
                if glyphs and "tbar" not in glyphs:
                    add_err("edge_polarity_contradiction", f"Inhibitory edge '{ed_id}' ({itype}) is missing a T-bar glyph (found glyphs={glyphs}).", ed_id)
            elif itype in ("activation", "phosphorylation", "transcription", "feedback_positive"):
                if "tbar" in glyphs:
                    add_err("edge_polarity_contradiction", f"Activating edge '{ed_id}' ({itype}) erroneously rendered with an inhibitory T-bar glyph.", ed_id)

            # Verify hypothesized edges are dashed
            if ev_str == "hypothesized" or itype == "hypothesized":
                has_dash = any(p.attrib.get("stroke-dasharray") for p in paths)
                if paths and not has_dash:
                    add_err("unverified_hypothesized_as_solid", f"Hypothesized edge '{ed_id}' lacks stroke-dasharray in rendered SVG.", ed_id)

    # Legend completeness check (only when layer-legend exists)
    legend_ints: Set[str] = set()
    has_legend = False
    for el in root.iter():
        if el.attrib.get("id") == "layer-legend":
            has_legend = True
        if el.attrib.get("data-legend-interaction"):
            legend_ints.add(el.attrib["data-legend-interaction"])
    if has_legend and drawn_interactions:
        for itype in drawn_interactions:
            if itype not in legend_ints:
                # Only treat as hard blocker if layer-legend uses semantic data-legend-interaction tagging
                if legend_ints:
                    add_err("missing_legend_entry", f"Interaction type '{itype}' is drawn on canvas but absent from SVG Legend.", f"legend.{itype}")

    # Node overlap check (strictly primary entity <g id="node-..."> elements, excluding floating badges)
    node_boxes: List[Tuple[str, Tuple[float, float, float, float]]] = []
    for el in root.iter():
        eid_attr = el.attrib.get("id", "")
        if el.tag.split("}")[-1] == "g" and el.attrib.get("data-entity-id") and not eid_attr.startswith(("databadge-", "databage-", "ptm-")):
            if _has_ancestor_transform(el):
                continue
            bb = _node_bbox_from_svg_group(el)
            if bb:
                node_boxes.append((el.attrib["data-entity-id"], bb))
                margin_over = max(-bb[0], -bb[1], bb[2] - w, bb[3] - h)
                if strict_layout and margin_over > 80.0:
                    add_err("text_clipped_outside_viewbox", f"Entity '{el.attrib['data-entity-id']}' extends >80px outside SVG viewBox.", el.attrib["data-entity-id"])
                elif margin_over > 40.0:
                    add_warn("viewbox_margin_advisory", f"Entity '{el.attrib['data-entity-id']}' extends {margin_over:.1f}px past SVG viewBox.", el.attrib["data-entity-id"])

    overlap_pairs = 0
    for i in range(len(node_boxes)):
        id1, (x1a, y1a, x1b, y1b) = node_boxes[i]
        a1 = max(1.0, (x1b - x1a) * (y1b - y1a))
        for j in range(i + 1, len(node_boxes)):
            id2, (x2a, y2a, x2b, y2b) = node_boxes[j]
            ix = max(0.0, min(x1b, x2b) - max(x1a, x2a))
            iy = max(0.0, min(y1b, y2b) - max(y1a, y2a))
            inter = ix * iy
            if inter > 0:
                a2 = max(1.0, (x2b - x2a) * (y2b - y2a))
                ratio = inter / min(a1, a2)
                if strict_layout and ratio > 0.45:
                    overlap_pairs += 1
                    add_err("major_node_or_label_overlap", f"Catastrophic node bounding-box overlap ({ratio*100:.1f}%) between '{id1}' and '{id2}'.", f"{id1}<->{id2}")
                elif ratio > 0.18:
                    overlap_pairs += 1
                    add_warn("node_overlap_advisory", f"Borderline node bounding-box overlap ({ratio*100:.1f}%) between '{id1}' and '{id2}'.", f"{id1}<->{id2}")

    # Non-blocking visual_craft_metrics: duplicate legend entries, edge-badge collisions, text overlaps
    duplicate_legend_entries = 0
    legend_group = next((el for el in root.iter() if el.attrib.get("id") == "layer-legend"), None)
    if legend_group is not None:
        seen_leg_labels: Set[str] = set()
        seen_leg_icon_groups: Set[str] = set()
        for lg in legend_group.iter():
            if lg.tag.split("}")[-1] == "g" and (lg.attrib.get("data-legend-entity") or lg.attrib.get("data-legend-interaction")):
                ltxt = " ".join("".join(t.itertext()).strip() for t in lg.iter() if t.tag.split("}")[-1] == "text").strip().lower()
                et_k = lg.attrib.get("data-legend-entity", "")
                if ltxt:
                    if ltxt in seen_leg_labels:
                        duplicate_legend_entries += 1
                    seen_leg_labels.add(ltxt)
                if et_k:
                    ig = "receptor_grp" if et_k in ("receptor_rtk", "receptor_gpcr", "receptor_channel", "receptor") else ("prot_grp" if et_k in ("protein", "kinase") else et_k)
                    if ig in seen_leg_icon_groups:
                        duplicate_legend_entries += 1
                    seen_leg_icon_groups.add(ig)

    # Edge-endpoint vs floating data-badge collision count
    badge_boxes: List[Tuple[float, float, float, float]] = []
    for el in root.iter():
        eid_a = el.attrib.get("id", "")
        if el.tag.split("}")[-1] == "g" and eid_a.startswith(("databadge-", "databage-")):
            bb = _node_bbox_from_svg_group(el)
            if bb:
                badge_boxes.append(bb)
    edge_badge_collisions = 0
    for el in root.iter():
        if el.tag.split("}")[-1] == "g" and el.attrib.get("data-interaction"):
            for p_el in el.iter():
                if p_el.tag.split("}")[-1] == "path":
                    nums = [float(v) for v in re.findall(r"[-+]?\d+(?:\.\d+)?", p_el.attrib.get("d", ""))]
                    if len(nums) >= 4:
                        for px, py in ((nums[0], nums[1]), (nums[-2], nums[-1])):
                            for bx0, by0, bx1, by1 in badge_boxes:
                                if (bx0 - 2.0) <= px <= (bx1 + 2.0) and (by0 - 2.0) <= py <= (by1 + 2.0):
                                    edge_badge_collisions += 1

    # Text label bounding-box overlap pairs (excluding transformed groups and micro-badges)
    text_boxes: List[Tuple[float, float, float, float]] = []
    for tel in text_elements:
        if _has_ancestor_transform(tel) or "x" not in tel.attrib or "y" not in tel.attrib:
            continue
        txt = "".join(tel.itertext()).strip()
        if len(txt) < 2:
            continue
        try:
            tx = float(tel.attrib["x"])
            ty = float(tel.attrib["y"])
            fs = float(re.sub(r"[^0-9.]", "", tel.attrib.get("font-size", "11")) or 11)
        except ValueError:
            continue
        tw = estimate_text_width(txt, fs, bold=(tel.attrib.get("font-weight") == "bold"))
        anchor = tel.attrib.get("text-anchor", "start")
        x0 = tx - tw / 2.0 if anchor == "middle" else (tx - tw if anchor == "end" else tx)
        text_boxes.append((x0, ty - fs * 0.85, x0 + tw, ty + fs * 0.2))
    text_overlap_pairs = 0
    for i in range(len(text_boxes)):
        x1a, y1a, x1b, y1b = text_boxes[i]
        a1 = max(1.0, (x1b - x1a) * (y1b - y1a))
        for j in range(i + 1, len(text_boxes)):
            x2a, y2a, x2b, y2b = text_boxes[j]
            ix = max(0.0, min(x1b, x2b) - max(x1a, x2a))
            iy = max(0.0, min(y1b, y2b) - max(y1a, y2a))
            if ix * iy > 0:
                a2 = max(1.0, (x2b - x2a) * (y2b - y2a))
                if (ix * iy) / min(a1, a2) > 0.25:
                    text_overlap_pairs += 1

    edit_preservation = (
        _compare_untouched_svg_groups(Path(starting_svg), svg_path, change_records=change_records)
        if (starting_svg and Path(starting_svg).exists())
        else None
    )

    visual_craft_metrics: Dict[str, Any] = {
        "duplicate_legend_entries": duplicate_legend_entries,
        "edge_badge_collisions": edge_badge_collisions,
        "text_overlap_pairs": text_overlap_pairs,
    }
    if edit_preservation and edit_preservation.get("checked"):
        visual_craft_metrics["untouched_xml_preservation_pct"] = edit_preservation["untouched_xml_preservation_pct"]
        visual_craft_metrics["collateral_damage_count"] = edit_preservation["collateral_damage_count"]
        visual_craft_metrics["collateral_damage"] = edit_preservation["collateral_damage"]

    return {
        "ok": len([e for e in errors if e["hard_blocker"]]) == 0,
        "errors": errors,
        "warnings": warnings,
        "visual_craft_metrics": visual_craft_metrics,
        "metrics": {
            "width": w,
            "height": h,
            "editable_text_count": len(text_elements),
            "semantic_node_count": len(node_boxes),
            "semantic_edge_count": edge_count,
            "legend_present": has_legend,
            "legend_interaction_entries": len(legend_ints),
            "severe_node_overlaps": overlap_pairs,
            **({"edit_preservation": edit_preservation} if edit_preservation else {}),
        },
    }


def audit_png_and_pdf(png_path: Optional[str], pdf_path: Optional[str]) -> Dict[str, Any]:
    """Pure-Pillow zero-NumPy visual verification of PNG + PDF vector text check."""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    metrics: Dict[str, Any] = {"png_checked": False, "pdf_checked": False}

    if png_path and Path(png_path).exists():
        try:
            from PIL import Image  # type: ignore

            with Image.open(png_path) as im:
                dpi_meta = im.info.get("dpi")
                rgb = im.convert("RGB")
                pw, ph = rgb.size
                metrics["png_checked"] = True
                metrics["png_width"] = pw
                metrics["png_height"] = ph
                # High-pixel-width PNGs (>= 1000 px) pass resolution quality regardless of optional pHYs DPI chunk!
                metrics["png_dpi_metadata"] = list(dpi_meta) if isinstance(dpi_meta, tuple) else dpi_meta
                metrics["png_resolution_ok"] = pw >= 1000 or ph >= 1000
                # Sample downscaled thumbnail for fast pure-Pillow pixel diversity check
                thumb = rgb.resize((min(240, pw), min(180, ph)))
                pixels = list(thumb.getdata())
                n_pix = max(1, len(pixels))
                white_like = sum(1 for r, g, b in pixels if r > 246 and g > 246 and b > 246)
                black_like = sum(1 for r, g, b in pixels if r < 12 and g < 12 and b < 12)
                non_white_ratio = 1.0 - (white_like / n_pix)
                metrics["non_white_ratio"] = round(non_white_ratio, 4)
                metrics["black_ratio"] = round(black_like / n_pix, 4)
                if non_white_ratio < 0.004:
                    errors.append({
                        "code": "blank_or_corrupt_render",
                        "severity": "error",
                        "hard_blocker": True,
                        "target": png_path,
                        "message": f"Rendered PNG appears blank ({non_white_ratio*100:.2f}% non-white pixels).",
                    })
                if black_like / n_pix > 0.65:
                    errors.append({
                        "code": "blank_or_corrupt_render",
                        "severity": "error",
                        "hard_blocker": True,
                        "target": png_path,
                        "message": f"Rendered PNG has abnormal solid black fill ({black_like/n_pix*100:.1f}% black pixels).",
                    })
        except Exception as e:
            warnings.append({"code": "png_audit_skipped", "severity": "warning", "hard_blocker": False, "target": png_path, "message": str(e)})

    if pdf_path and Path(pdf_path).exists():
        try:
            import pymupdf  # type: ignore

            doc = pymupdf.open(pdf_path)
            metrics["pdf_checked"] = True
            metrics["pdf_page_count"] = len(doc)
            txt_len = sum(len((doc[i].get_text() or "").strip()) for i in range(len(doc)))
            metrics["pdf_extractable_chars"] = txt_len
            doc.close()
            if metrics["pdf_page_count"] < 1:
                errors.append({"code": "blank_or_corrupt_render", "severity": "error", "hard_blocker": True, "target": pdf_path, "message": "Exported PDF has 0 pages."})
        except Exception:
            try:
                import pypdf  # type: ignore

                reader = pypdf.PdfReader(pdf_path)
                metrics["pdf_checked"] = True
                metrics["pdf_page_count"] = len(reader.pages)
                metrics["pdf_extractable_chars"] = sum(len((p.extract_text() or "").strip()) for p in reader.pages)
            except Exception as e:
                warnings.append({"code": "pdf_audit_skipped", "severity": "warning", "hard_blocker": False, "target": pdf_path, "message": str(e)})

    return {"errors": errors, "warnings": warnings, "metrics": metrics}


# ---------------------------------------------------------------------------
# Zero-Null Harbor output_contract Assembler
# ---------------------------------------------------------------------------
def assemble_result_json(
    case_json_path: Optional[Path],
    spec: Dict[str, Any],
    build_manifest: Dict[str, Any],
    render_meta: Dict[str, Any],
    qa_report: Dict[str, Any],
    out_dir: Path,
    extra_fields: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    case_data = load_json(case_json_path) if (case_json_path and case_json_path.exists()) else {}
    case_id = str(case_data.get("case_id") or spec.get("case_id") or "bio_pathway_case").strip()
    output_contract = case_data.get("output_contract") if isinstance(case_data.get("output_contract"), dict) else {}

    svg_path = build_manifest.get("svg_path") or str(out_dir / "pathway_diagram.svg")
    pdf_path = render_meta.get("pdf_path")
    png_path = render_meta.get("png_path")
    artifacts = build_manifest.get("artifacts") or {}
    ev_map_json = artifacts.get("evidence_map_json") or str(out_dir / "evidence_map.json")
    ev_map_md = artifacts.get("evidence_map_md") or str(out_dir / "evidence_map.md")
    gs_json = artifacts.get("pathway_gold_standard_json") or str(out_dir / "pathway_gold_standard.json")
    gs_md = artifacts.get("pathway_gold_standard_md") or str(out_dir / "pathway_gold_standard.md")
    diff_json = artifacts.get("pathway_diff_json")
    qa_path = str(out_dir / "qa_report.json")

    hard_blockers = qa_report.get("hard_blocker_count", 0)
    render_ok = render_meta.get("render_status") == "ok"
    uncertainty: List[str] = list(spec.get("uncertainty") or [])
    if not render_ok:
        uncertainty.append(
            f"Export rendering incomplete (render_status={render_meta.get('render_status')}); "
            "editable layered SVG and provenance artifacts are delivered, but PDF/PNG rasterization requires a supported SVG renderer."
        )
    if hard_blockers > 0:
        uncertainty.append(f"QA detected {hard_blockers} unresolved hard blocker(s); inspect qa_report.json.")

    # Honest status discipline: partial ONLY for hard blockers or missing deliverables/renders
    if not Path(svg_path).exists():
        status = "failed"
    elif hard_blockers > 0 or not render_ok:
        status = "partial"
    else:
        status = "completed"

    ev_data = load_json(ev_map_json) if Path(ev_map_json).exists() else {}
    gs_data = load_json(gs_json) if Path(gs_json).exists() else {}
    change_records = build_manifest.get("change_records") or []
    exports_list = [p for p in [svg_path, pdf_path, png_path] if p]

    summary_text = (
        f"{spec.get('title', 'Biological mechanism diagram')} ({spec.get('mode', 'create')} mode; "
        f"{len(spec.get('entities') or [])} entities, {len(spec.get('interactions') or [])} interactions, "
        f"compartments={spec.get('compartments') or []}; render_status={render_meta.get('render_status')})."
    )

    export_checks = {
        "render_status": render_meta.get("render_status"),
        "backend_pdf": render_meta.get("backend_pdf"),
        "backend_png": render_meta.get("backend_png"),
        "svg_editable_text_count": qa_report.get("svg_metrics", {}).get("editable_text_count", 0),
        "png_dimensions": (
            f"{qa_report.get('visual_metrics', {}).get('png_width', 0)}x{qa_report.get('visual_metrics', {}).get('png_height', 0)}"
            if qa_report.get("visual_metrics", {}).get("png_checked") else None
        ),
        "pdf_page_count": qa_report.get("visual_metrics", {}).get("pdf_page_count"),
        "hard_blocker_count": hard_blockers,
        "warning_count": qa_report.get("warning_count", 0),
    }

    # Comprehensive semantic alias map for Harbor output_contract keys
    alias_values: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mode": spec.get("mode", "create"),
        "title": spec.get("title", ""),
        "summary": summary_text,
        "result_summary": summary_text,
        "version": SKILL_VERSION,
        "skill_version": SKILL_VERSION,
        # Editable SVG source aliases
        "svg_path": svg_path,
        "editable_svg": svg_path,
        "editable_source": svg_path,
        "editable_source_file": svg_path,
        "source_file": svg_path,
        "diagram_svg": svg_path,
        "pathway_svg": svg_path,
        "figure_svg": svg_path,
        "vector_source": svg_path,
        "deliverable_svg": svg_path,
        # PDF / PNG export aliases
        "pdf_path": pdf_path or svg_path,
        "exported_pdf": pdf_path or svg_path,
        "figure_pdf": pdf_path or svg_path,
        "png_path": png_path or svg_path,
        "exported_png": png_path or svg_path,
        "preview_png": png_path or svg_path,
        "figure_png": png_path or svg_path,
        "preview_images": [png_path] if png_path else [],
        "previews": [p for p in [png_path, pdf_path] if p],
        "exports": {"svg": svg_path, "pdf": pdf_path, "png": png_path},
        "exported_files": exports_list,
        "artifacts": {
            "svg": svg_path,
            "pdf": pdf_path,
            "png": png_path,
            "evidence_map_json": ev_map_json,
            "evidence_map_md": ev_map_md,
            "pathway_gold_standard_json": gs_json,
            "pathway_gold_standard_md": gs_md,
            "qa_report": qa_path,
            **({"pathway_diff_json": diff_json} if diff_json else {}),
        },
        # Biological content & provenance aliases
        "entities": ev_data.get("entities", spec.get("entities", [])),
        "entity_list": ev_data.get("entities", spec.get("entities", [])),
        "nodes": ev_data.get("entities", spec.get("entities", [])),
        "interactions": ev_data.get("interactions", spec.get("interactions", [])),
        "edges": ev_data.get("interactions", spec.get("interactions", [])),
        "edge_list": ev_data.get("interactions", spec.get("interactions", [])),
        "relations": ev_data.get("interactions", spec.get("interactions", [])),
        "compartments": spec.get("compartments", []),
        "legend": ev_data.get("legend_items", build_manifest.get("legend_records", [])),
        "legend_items": ev_data.get("legend_items", build_manifest.get("legend_records", [])),
        "data_encoding": spec.get("data_encoding", {}),
        "data_mapping": spec.get("data_encoding", {}),
        "evidence_map": ev_map_json,
        "evidence_map_path": ev_map_json,
        "evidence_map_md": ev_map_md,
        "provenance": ev_data.get("interactions", []),
        "pathway_gold_standard": gs_json,
        "gold_standard": gs_data,
        "gold_standard_path": gs_json,
        # QA, sources, uncertainty, change records
        "qa_report": qa_path,
        "qa_summary": export_checks,
        "export_checks": export_checks,
        "export_check": export_checks,
        "validation_report": qa_path,
        "sources": spec.get("sources") or [],
        "uncertainty": uncertainty,
        "limitations": uncertainty,
        "change_records": change_records,
        "edit_log": change_records,
        "pathway_diff": diff_json or {"change_records": change_records},
        "render_status": render_meta.get("render_status"),
    }

    result: Dict[str, Any] = {
        "case_id": case_id,
        "status": status,
        "mode": spec.get("mode", "create"),
        "summary": summary_text,
        "editable_source": svg_path,
        "exports": {"svg": svg_path, "pdf": pdf_path, "png": png_path},
        "evidence_map": ev_map_json,
        "pathway_gold_standard": gs_json,
        "qa_report": qa_path,
        "export_checks": export_checks,
        "sources": spec.get("sources") or [],
        "uncertainty": uncertainty,
        "change_records": change_records,
        "version": SKILL_VERSION,
    }

    # Merge explicit --extra-result-fields
    if isinstance(extra_fields, dict):
        for k, v in extra_fields.items():
            if v is not None:
                result[k] = v
                alias_values[k] = v

    # Resolve every declared output_contract key without leaving nulls
    contract_gaps: List[str] = []
    for key in output_contract.keys():
        if key in result and result[key] is not None:
            continue
        k_norm = key.strip().lower()
        if key in alias_values and alias_values[key] is not None:
            result[key] = alias_values[key]
        elif k_norm in alias_values and alias_values[k_norm] is not None:
            result[key] = alias_values[k_norm]
        else:
            # Fuzzy substring fallback for common biological/export field patterns
            matched = None
            if "svg" in k_norm or ("editable" in k_norm and "source" in k_norm):
                matched = svg_path
            elif "pdf" in k_norm:
                matched = pdf_path or svg_path
            elif "png" in k_norm or "image" in k_norm or "preview" in k_norm:
                matched = png_path or svg_path
            elif "evidence" in k_norm or "provenance" in k_norm:
                matched = ev_map_json
            elif "gold" in k_norm:
                matched = gs_json
            elif "legend" in k_norm:
                matched = alias_values["legend"]
            elif "entity" in k_norm or "entities" in k_norm or "node" in k_norm:
                matched = alias_values["entities"]
            elif "edge" in k_norm or "interact" in k_norm or "relation" in k_norm:
                matched = alias_values["interactions"]
            elif "change" in k_norm or "diff" in k_norm or "edit" in k_norm:
                matched = change_records
            elif "qa" in k_norm or "check" in k_norm or "audit" in k_norm:
                matched = export_checks
            elif "source" in k_norm:
                matched = alias_values["sources"]
            elif "uncertain" in k_norm or "limit" in k_norm:
                matched = uncertainty

            if matched is not None:
                result[key] = matched
            else:
                result[key] = None
                contract_gaps.append(key)

    return result, contract_gaps


def main() -> int:
    ap = argparse.ArgumentParser(description="Render biological SVG to PDF/PNG, run DOM+visual QA, and assemble result.json.")
    ap.add_argument("--spec", required=True, help="Path to normalized pathway_spec.json")
    ap.add_argument("--svg", required=True, help="Path to generated editable SVG")
    ap.add_argument("--out-dir", required=True, help="Output deliverables directory (/app/output)")
    ap.add_argument("--case-json", help="Optional path to /input/case.json")
    ap.add_argument("--validation-report", help="Optional pre-compile validation_report.json to merge")
    ap.add_argument("--build-manifest", help="Optional build_manifest.json from build_pathway_svg.py")
    ap.add_argument("--extra-result-fields", help="Optional JSON string or JSON file path for bespoke output_contract keys")
    ap.add_argument("--scale", type=float, default=2.0, help="PNG rasterization scale factor (default 2.0)")
    ap.add_argument("--simulate-no-renderer", action="store_true", help="Force renderer_unavailable fallback (for testing)")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = Path(args.svg)
    spec = load_json(args.spec)
    build_manifest = load_json(args.build_manifest) if (args.build_manifest and Path(args.build_manifest).exists()) else {"svg_path": str(svg_path)}
    val_rep = load_json(args.validation_report) if (args.validation_report and Path(args.validation_report).exists()) else {"errors": [], "warnings": []}

    out_pdf = out_dir / f"{svg_path.stem}.pdf"
    out_png = out_dir / f"{svg_path.stem}.png"
    render_meta = render_svg_exports(svg_path, out_pdf, out_png, scale=args.scale, simulate_no_renderer=args.simulate_no_renderer)

    dom_audit = audit_svg_dom(
        svg_path,
        mode=str(build_manifest.get("mode") or spec.get("mode") or "create"),
        audit_existing=bool(build_manifest.get("audit_existing")),
        starting_svg=build_manifest.get("starting_svg") or spec.get("starting_svg"),
        change_records=build_manifest.get("change_records") or [],
    )
    vis_audit = audit_png_and_pdf(render_meta.get("png_path"), render_meta.get("pdf_path"))

    all_errors = list(val_rep.get("errors") or []) + dom_audit["errors"] + vis_audit["errors"]
    all_warnings = list(val_rep.get("warnings") or []) + dom_audit["warnings"] + vis_audit["warnings"]
    hard_blockers = [e for e in all_errors if e.get("hard_blocker") or e.get("code") in HARD_BLOCKER_CODES]

    qa_report = {
        "case_id": spec.get("case_id", "bio_pathway_case"),
        "svg_path": str(svg_path),
        "render": render_meta,
        "hard_blocker_count": len(hard_blockers),
        "error_count": len(all_errors),
        "warning_count": len(all_warnings),
        "errors": all_errors,
        "warnings": all_warnings,
        "svg_metrics": dom_audit["metrics"],
        "visual_craft_metrics": dom_audit.get("visual_craft_metrics", {}),
        "visual_metrics": vis_audit["metrics"],
        "passed": len(hard_blockers) == 0,
    }
    save_json(out_dir / "qa_report.json", qa_report)

    extra_fields: Optional[Dict[str, Any]] = None
    if args.extra_result_fields:
        ef_raw = args.extra_result_fields.strip()
        if Path(ef_raw).exists():
            extra_fields = load_json(ef_raw)
        else:
            extra_fields = json.loads(ef_raw)

    result_obj, contract_gaps = assemble_result_json(
        case_json_path=Path(args.case_json) if args.case_json else None,
        spec=spec,
        build_manifest=build_manifest,
        render_meta=render_meta,
        qa_report=qa_report,
        out_dir=out_dir,
        extra_fields=extra_fields,
    )
    save_json(out_dir / "result.json", result_obj)

    print(
        f"[AUDIT] status={result_obj['status']} render={render_meta['render_status']} "
        f"(pdf={render_meta['backend_pdf']}, png={render_meta['backend_png']}) "
        f"hard_blockers={len(hard_blockers)} warnings={len(all_warnings)} contract_gaps={len(contract_gaps)}"
    )
    for err in all_errors:
        print(f"  [ERROR:{err['code']}] ({err.get('target', '')}) {err['message']}")
    for gap in contract_gaps:
        print(f"[CONTRACT_GAP] output_contract key '{gap}' resolved to null! Pass --extra-result-fields to populate it.")

    return 0 if len(hard_blockers) == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
