#!/usr/bin/env python3
"""Preflight material inspector and skeleton generator for biological-mechanism-pathway.

Reads case.json, task.md, research paper PDFs, Markdown/text notes, quantitative
CSV/TSV/JSON source tables, and existing .svg pathway files. Optionally emits a
pre-populated draft_pathway_spec.json (--emit-skeleton) with extracted biological
entities, compartments, PTM sites, directional interactions, quantitative data
columns, and page/line provenance locators.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (  # noqa: E402
    CANONICAL_SYNONYM_GROUPS,
    COMPARTMENT_ALIASES,
    INTERACTION_ALIASES,
    SYNONYM_TO_CANONICAL,
    canonicalize_compartment,
    canonicalize_interaction,
    detect_cli_tools,
    detect_python_packages,
    discover_system_fonts,
    extract_ptm_residues,
    has_cjk,
    load_json,
    save_json,
    save_text,
)


# ---------------------------------------------------------------------------
# PDF Parsing (PyMuPDF -> pypdf -> pdftotext, safe encrypted/corrupt handling)
# ---------------------------------------------------------------------------
def inspect_pdf(
    pdf_path: Path,
    out_dir: Path,
    render_pages: bool = False,
    ocr_if_scanned: bool = False,
    tools: Optional[Dict[str, Optional[str]]] = None,
) -> Dict[str, Any]:
    tools = tools or detect_cli_tools()
    info: Dict[str, Any] = {
        "file": str(pdf_path),
        "name": pdf_path.name,
        "status": "ok",
        "parser": None,
        "page_count": 0,
        "char_count": 0,
        "is_scanned_low_text": False,
        "ocr_applied": False,
        "indexed_text_file": None,
        "rendered_pages": [],
        "warnings": [],
        "error": None,
    }
    pages_text: List[str] = []

    # Tier 1: PyMuPDF
    try:
        import pymupdf  # type: ignore

        doc = pymupdf.open(str(pdf_path))
        if getattr(doc, "needs_pass", False) or getattr(doc, "is_encrypted", False):
            info["status"] = "encrypted"
            info["error"] = "PDF is password-protected / encrypted and cannot be read without credentials."
            doc.close()
            return info
        info["parser"] = "pymupdf"
        info["page_count"] = len(doc)
        max_text_pages = min(len(doc), 100)
        for i in range(max_text_pages):
            pages_text.append(doc[i].get_text("text") or "")
        if len(doc) > max_text_pages:
            info["warnings"].append(f"PDF has {len(doc)} pages; indexed first {max_text_pages} pages into text.")
        if render_pages:
            pdir = out_dir / f"{pdf_path.stem}_pages"
            pdir.mkdir(parents=True, exist_ok=True)
            for i in range(min(len(doc), 16)):
                pix = doc[i].get_pixmap(dpi=150)
                out_png = pdir / f"page_{i+1:02d}.png"
                pix.save(str(out_png))
                info["rendered_pages"].append(str(out_png))
        doc.close()
    except Exception as e_mupdf:
        # Tier 2: pypdf
        try:
            import pypdf  # type: ignore

            reader = pypdf.PdfReader(str(pdf_path))
            if getattr(reader, "is_encrypted", False):
                info["status"] = "encrypted"
                info["error"] = "PDF is encrypted and cannot be decrypted automatically."
                return info
            info["parser"] = "pypdf"
            info["page_count"] = len(reader.pages)
            for page in reader.pages[:100]:
                pages_text.append(page.extract_text() or "")
        except Exception as e_pypdf:
            # Tier 3: pdftotext
            if tools.get("pdftotext"):
                try:
                    res = subprocess.run(
                        [tools["pdftotext"], str(pdf_path), "-"],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    if res.returncode == 0 and res.stdout.strip():
                        info["parser"] = "pdftotext"
                        pages_text = res.stdout.split("\x0c")
                        if pages_text and not pages_text[-1].strip():
                            pages_text.pop()
                        info["page_count"] = max(1, len(pages_text))
                    else:
                        info["status"] = "corrupt_or_unreadable"
                        info["error"] = f"pymupdf: {e_mupdf}; pypdf: {e_pypdf}; pdftotext rc={res.returncode}"
                        return info
                except Exception as e_cli:
                    info["status"] = "corrupt_or_unreadable"
                    info["error"] = f"pymupdf: {e_mupdf}; pypdf: {e_pypdf}; pdftotext: {e_cli}"
                    return info
            else:
                info["status"] = "corrupt_or_unreadable"
                info["error"] = f"pymupdf: {e_mupdf}; pypdf: {e_pypdf}"
                return info

    total_chars = sum(len(t.strip()) for t in pages_text)
    info["char_count"] = total_chars
    if info["page_count"] > 0 and total_chars < max(40, info["page_count"] * 25):
        info["is_scanned_low_text"] = True
        info["warnings"].append("Very low extractable text density; PDF may be image-scanned.")
        if ocr_if_scanned and tools.get("tesseract") and info["rendered_pages"]:
            ocr_pages: List[str] = []
            for p_png in info["rendered_pages"]:
                try:
                    r = subprocess.run(
                        [tools["tesseract"], p_png, "stdout", "--psm", "6"],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    ocr_pages.append(r.stdout if r.returncode == 0 else "")
                except Exception:
                    ocr_pages.append("")
            if any(t.strip() for t in ocr_pages):
                pages_text = ocr_pages
                info["ocr_applied"] = True
                info["char_count"] = sum(len(t.strip()) for t in pages_text)
                info["warnings"].append("OCR applied via tesseract; verify symbols and numeric values visually.")

    indexed_chunks = []
    for idx, txt in enumerate(pages_text, start=1):
        indexed_chunks.append(f"===== [PAGE {idx}] ({pdf_path.name}) =====\n{txt.strip()}\n")
    indexed_path = out_dir / f"{pdf_path.stem}_indexed_text.txt"
    save_text(indexed_path, "\n".join(indexed_chunks))
    info["indexed_text_file"] = str(indexed_path)
    return info


# ---------------------------------------------------------------------------
# Tabular Quantitative Source Data Inspection (CSV / TSV / JSON)
# ---------------------------------------------------------------------------
def _try_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if not s or s.lower() in ("na", "nan", "null", "none", "-", "n/a"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def inspect_table(table_path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {
        "file": str(table_path),
        "name": table_path.name,
        "status": "ok",
        "row_count": 0,
        "columns": [],
        "numeric_summary": {},
        "sample_rows": [],
        "entity_rows": {},
        "error": None,
    }
    try:
        rows: List[Dict[str, Any]] = []
        if table_path.suffix.lower() == ".json":
            raw = load_json(table_path)
            if isinstance(raw, list):
                rows = [r for r in raw if isinstance(r, dict)]
            elif isinstance(raw, dict):
                for k in ("rows", "data", "records", "genes", "proteins", "entities", "edges"):
                    if isinstance(raw.get(k), list):
                        rows = [r for r in raw[k] if isinstance(r, dict)]
                        break
        else:
            delim = "\t" if table_path.suffix.lower() == ".tsv" else ","
            with table_path.open("r", encoding="utf-8-sig", newline="") as f:
                reader = csv.DictReader(f, delimiter=delim)
                rows = [dict(r) for r in reader]
        if not rows:
            info["status"] = "empty"
            return info
        cols = list(rows[0].keys())
        info["columns"] = cols
        info["row_count"] = len(rows)
        info["sample_rows"] = rows[:10]

        # Compute numeric column ranges + mean, sd, n (pure stdlib, zero NumPy!)
        for col in cols:
            nums = [_try_float(r.get(col)) for r in rows]
            valid = [x for x in nums if x is not None]
            if valid and len(valid) >= max(1, len(rows) // 2):
                n = len(valid)
                mean_v = sum(valid) / n
                sd_v = math.sqrt(sum((x - mean_v) ** 2 for x in valid) / (n - 1)) if n > 1 else 0.0
                unit_m = re.search(r"\(([^)]+)\)", col)
                info["numeric_summary"][col] = {
                    "n": n,
                    "count": n,
                    "min": round(min(valid), 6),
                    "max": round(max(valid), 6),
                    "mean": round(mean_v, 6),
                    "sd": round(sd_v, 6),
                    **({"unit": unit_m.group(1).strip()} if unit_m else {}),
                }

        # Map first identifier-like column -> row dict
        id_col = None
        for col in cols:
            if any(k in col.lower() for k in ("gene", "protein", "entity", "symbol", "name", "node", "id", "target", "metabolite")):
                id_col = col
                break
        if id_col is None and cols:
            id_col = cols[0]
        if id_col:
            for r in rows[:200]:
                key = str(r.get(id_col) or "").strip()
                if key:
                    info["entity_rows"][key] = r
    except Exception as e:
        info["status"] = "error"
        info["error"] = str(e)
    return info


# ---------------------------------------------------------------------------
# Existing Editable SVG Pathway Inspection (for Edit Mode!)
# ---------------------------------------------------------------------------
def _parse_inline_style(style_str: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for item in (style_str or "").split(";"):
        if ":" in item:
            k, v = item.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _get_inkscape_label(el: ET.Element) -> str:
    for k, v in el.attrib.items():
        if k.endswith("}label") or k == "inkscape:label":
            return v
    return ""


def inspect_svg(svg_path: Path, out_dir: Optional[Path] = None) -> Dict[str, Any]:
    """Perform Turn-1 forensic DOM inventory of ANY external or generated SVG."""
    info: Dict[str, Any] = {
        "file": str(svg_path),
        "name": svg_path.name,
        "status": "ok",
        "width": None,
        "height": None,
        "viewBox": None,
        "editable_text_count": 0,
        "text_labels": [],
        "layers": [],
        "groups": [],
        "markers": [],
        "css_classes": [],
        "vector_count": 0,
        "semantic_nodes": [],
        "semantic_edges": [],
        "fonts": [],
        "svg_inventory_file": None,
        "warnings": [],
        "error": None,
    }
    try:
        tree = ET.parse(str(svg_path))
        root = tree.getroot()
        info["width"] = root.attrib.get("width")
        info["height"] = root.attrib.get("height")
        info["viewBox"] = root.attrib.get("viewBox")

        parent_map = {child: parent for parent in root.iter() for child in parent}

        def _nearest_g_id(el: ET.Element) -> str:
            cur = parent_map.get(el)
            while cur is not None:
                if cur.tag.split("}")[-1] == "g":
                    return cur.attrib.get("id") or _get_inkscape_label(cur) or ""
                cur = parent_map.get(cur)
            return ""

        fonts: Set[str] = set()
        css_blocks: List[str] = []
        css_classes: Set[str] = set()
        groups_inv: List[Dict[str, Any]] = []
        texts_inv: List[Dict[str, Any]] = []
        vectors_inv: List[Dict[str, Any]] = []
        markers_inv: List[Dict[str, Any]] = []

        for el in root.iter():
            tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
            eid = el.attrib.get("id", "")
            style_map = _parse_inline_style(el.attrib.get("style", ""))
            ff = el.attrib.get("font-family") or style_map.get("font-family", "")
            if ff:
                fonts.add(ff)
            cls_attr = el.attrib.get("class", "")
            for ctok in cls_attr.split():
                if ctok.strip():
                    css_classes.add(ctok.strip())

            if tag == "style":
                stxt = "".join(el.itertext()).strip()
                if stxt:
                    css_blocks.append(stxt)
                    for cm in re.findall(r"\.([A-Za-z0-9_-]+)\s*\{", stxt):
                        css_classes.add(cm)
                    for fm in re.findall(r"font-family\s*:\s*([^;}\n]+)", stxt, flags=re.IGNORECASE):
                        fonts.add(fm.strip())

            elif tag == "marker":
                markers_inv.append({
                    "id": eid,
                    "orient": el.attrib.get("orient", ""),
                    "refX": el.attrib.get("refX", ""),
                    "refY": el.attrib.get("refY", ""),
                    "markerWidth": el.attrib.get("markerWidth", ""),
                    "markerHeight": el.attrib.get("markerHeight", ""),
                })

            elif tag == "g":
                ink_lbl = _get_inkscape_label(el)
                if eid.startswith("layer-") or ink_lbl:
                    info["layers"].append(eid or ink_lbl)
                groups_inv.append({
                    "id": eid,
                    "inkscape_label": ink_lbl,
                    "transform": el.attrib.get("transform", ""),
                    "parent_g_id": _nearest_g_id(el),
                    "class": cls_attr,
                    "child_count": len(list(el)),
                })
                if el.attrib.get("data-entity-id") or eid.startswith("node-"):
                    texts = ["".join(t.itertext()).strip() for t in el.iter() if (t.tag.split("}")[-1] == "text")]
                    info["semantic_nodes"].append({
                        "svg_id": eid,
                        "entity_id": el.attrib.get("data-entity-id") or eid.replace("node-", "", 1),
                        "entity_type": el.attrib.get("data-entity-type", ""),
                        "compartment": el.attrib.get("data-compartment", ""),
                        "texts": [t for t in texts if t],
                    })
                if el.attrib.get("data-interaction") or eid.startswith("edge-"):
                    info["semantic_edges"].append({
                        "svg_id": eid,
                        "edge_id": el.attrib.get("data-edge-id") or eid.replace("edge-", "", 1),
                        "source": el.attrib.get("data-source", ""),
                        "target": el.attrib.get("data-target", ""),
                        "interaction": el.attrib.get("data-interaction", ""),
                        "evidence_strength": el.attrib.get("data-evidence-strength", ""),
                    })

            elif tag == "text":
                txt = "".join(el.itertext()).strip()
                if txt:
                    tspans = [
                        {
                            "text": (ts.text or "").strip(),
                            "x": ts.attrib.get("x"),
                            "y": ts.attrib.get("y"),
                            "dy": ts.attrib.get("dy"),
                        }
                        for ts in el
                        if ts.tag.split("}")[-1] == "tspan" and (ts.text or "").strip()
                    ]
                    rec = {
                        "text": txt,
                        "id": eid,
                        "x": el.attrib.get("x"),
                        "y": el.attrib.get("y"),
                        "font_size": el.attrib.get("font-size") or style_map.get("font-size", ""),
                        "font_family": ff,
                        "font_style": el.attrib.get("font-style") or style_map.get("font-style", "normal"),
                        "fill": el.attrib.get("fill") or style_map.get("fill", ""),
                        "class": cls_attr,
                        "parent_g_id": _nearest_g_id(el),
                        **({"tspans": tspans} if tspans else {}),
                    }
                    info["text_labels"].append(rec)
                    texts_inv.append(rec)

            elif tag in ("path", "line", "polyline"):
                stroke = el.attrib.get("stroke") or style_map.get("stroke", "")
                sw = el.attrib.get("stroke-width") or style_map.get("stroke-width", "")
                dash = el.attrib.get("stroke-dasharray") or style_map.get("stroke-dasharray", "")
                mend = el.attrib.get("marker-end") or style_map.get("marker-end", "")
                mstart = el.attrib.get("marker-start") or style_map.get("marker-start", "")
                if tag == "path":
                    geom = (el.attrib.get("d") or "")[:90]
                elif tag == "line":
                    geom = f"({el.attrib.get('x1')},{el.attrib.get('y1')})->({el.attrib.get('x2')},{el.attrib.get('y2')})"
                else:
                    geom = (el.attrib.get("points") or "")[:90]
                vectors_inv.append({
                    "tag": tag,
                    "id": eid,
                    "stroke": stroke,
                    "stroke_width": sw,
                    "stroke_dasharray": dash,
                    "marker_end": mend,
                    "marker_start": mstart,
                    "fill": el.attrib.get("fill") or style_map.get("fill", ""),
                    "class": cls_attr,
                    "parent_g_id": _nearest_g_id(el),
                    "geom": geom,
                })

        info["editable_text_count"] = len(info["text_labels"])
        info["fonts"] = sorted(fonts)
        info["markers"] = markers_inv
        info["css_classes"] = sorted(css_classes)
        info["groups"] = groups_inv[:80]
        info["vector_count"] = len(vectors_inv)

        if out_dir is not None:
            inv_full = {
                "file": str(svg_path),
                "name": svg_path.name,
                "width": info["width"],
                "height": info["height"],
                "viewBox": info["viewBox"],
                "fonts": info["fonts"],
                "css_classes": info["css_classes"],
                "style_blocks": css_blocks,
                "markers": markers_inv,
                "groups": groups_inv,
                "texts": texts_inv,
                "vectors": vectors_inv[:400],
                "semantic_nodes": info["semantic_nodes"],
                "semantic_edges": info["semantic_edges"],
            }
            inv_path = out_dir / f"{svg_path.stem}_svg_inventory.json"
            save_json(inv_path, inv_full)
            info["svg_inventory_file"] = str(inv_path)

        if info["editable_text_count"] == 0:
            info["warnings"].append("SVG contains zero <text> elements (may be outlined paths or non-editable).")
    except Exception as e:
        info["status"] = "corrupt_or_unreadable"
        info["error"] = str(e)
    return info


# ---------------------------------------------------------------------------
# Biological Entity, Compartment & Interaction Candidate Mining (for Skeleton)
# ---------------------------------------------------------------------------
KNOWN_BIO_TERMS: Dict[str, Tuple[str, str]] = {
    # symbol -> (entity_type, default_compartment)
    "EGF": ("ligand", "extracellular"),
    "VEGF": ("ligand", "extracellular"),
    "VEGFA": ("ligand", "extracellular"),
    "FGF": ("ligand", "extracellular"),
    "IGF1": ("ligand", "extracellular"),
    "IGF-1": ("ligand", "extracellular"),
    "IL-6": ("ligand", "extracellular"),
    "IL6": ("ligand", "extracellular"),
    "TNF": ("ligand", "extracellular"),
    "TNF-α": ("ligand", "extracellular"),
    "TGF-β": ("ligand", "extracellular"),
    "TGF-β1": ("ligand", "extracellular"),
    "PD-L1": ("ligand", "extracellular"),
    "EGFR": ("receptor_rtk", "plasma_membrane"),
    "HER2": ("receptor_rtk", "plasma_membrane"),
    "ERBB2": ("receptor_rtk", "plasma_membrane"),
    "VEGFR2": ("receptor_rtk", "plasma_membrane"),
    "FGFR": ("receptor_rtk", "plasma_membrane"),
    "IGFR": ("receptor_rtk", "plasma_membrane"),
    "IGF1R": ("receptor_rtk", "plasma_membrane"),
    "RTK": ("receptor_rtk", "plasma_membrane"),
    "GPCR": ("receptor_gpcr", "plasma_membrane"),
    "TLR4": ("receptor", "plasma_membrane"),
    "IL-6R": ("receptor", "plasma_membrane"),
    "TNFR1": ("receptor", "plasma_membrane"),
    "PD-1": ("receptor", "plasma_membrane"),
    "PI3K": ("complex", "cytoplasm"),
    "PIP2": ("metabolite", "plasma_membrane"),
    "PIP3": ("metabolite", "plasma_membrane"),
    "PTEN": ("enzyme", "cytoplasm"),
    "PDK1": ("kinase", "cytoplasm"),
    "AKT": ("kinase", "cytoplasm"),
    "AKT1": ("kinase", "cytoplasm"),
    "MTOR": ("complex", "cytoplasm"),
    "MTORC1": ("complex", "cytoplasm"),
    "MTORC2": ("complex", "cytoplasm"),
    "TSC1/2": ("complex", "cytoplasm"),
    "TSC2": ("protein", "cytoplasm"),
    "RHEB": ("protein", "cytoplasm"),
    "S6K1": ("kinase", "cytoplasm"),
    "S6K": ("kinase", "cytoplasm"),
    "4E-BP1": ("protein", "cytoplasm"),
    "GSK3B": ("kinase", "cytoplasm"),
    "GSK3β": ("kinase", "cytoplasm"),
    "RAS": ("protein", "cytoplasm"),
    "RAF": ("kinase", "cytoplasm"),
    "MEK": ("kinase", "cytoplasm"),
    "ERK": ("kinase", "cytoplasm"),
    "ERK1/2": ("kinase", "cytoplasm"),
    "JAK2": ("kinase", "cytoplasm"),
    "STAT3": ("transcription_factor", "cytoplasm"),
    "NF-κB": ("transcription_factor", "cytoplasm"),
    "NFKB": ("transcription_factor", "cytoplasm"),
    "IKK": ("complex", "cytoplasm"),
    "IκBα": ("protein", "cytoplasm"),
    "FOXO3": ("transcription_factor", "nucleus"),
    "FOXO": ("transcription_factor", "nucleus"),
    "TP53": ("transcription_factor", "nucleus"),
    "P53": ("transcription_factor", "nucleus"),
    "HIF-1α": ("transcription_factor", "nucleus"),
    "NRF2": ("transcription_factor", "nucleus"),
    "KEAP1": ("protein", "cytoplasm"),
    "MYC": ("gene", "nucleus"),
    "CCND1": ("gene", "nucleus"),
    "BCL2": ("gene", "nucleus"),
    "BCL-2": ("protein", "mitochondrion"),
    "BAX": ("protein", "mitochondrion"),
    "CYTC": ("protein", "mitochondrion"),
    "CASP3": ("enzyme", "cytoplasm"),
    "CASP9": ("enzyme", "cytoplasm"),
    "AMPK": ("kinase", "cytoplasm"),
    "ATP": ("metabolite", "mitochondrion"),
    "ROS": ("metabolite", "mitochondrion"),
    "LY294002": ("drug", "cytoplasm"),
    "RAPAMYCIN": ("drug", "cytoplasm"),
    "WORTMANNIN": ("drug", "cytoplasm"),
    "ERLOTINIB": ("drug", "extracellular"),
    "GEFITINIB": ("drug", "extracellular"),
    "ALPELISIB": ("drug", "cytoplasm"),
    "MK-2206": ("drug", "cytoplasm"),
    "CAPIVASERTIB": ("drug", "cytoplasm"),
}

EDGE_PATTERN = re.compile(
    r"\b([A-Za-z][A-Za-z0-9αβγκα-ω/\-]{1,16})\s+"
    r"(activates?|stimulates?|promotes?|induces?|phosphorylates?|inhibits?|represses?|suppresses?|blocks?|dephosphorylates?|ubiquitinates?|recruits?|binds?|catalyzes?|translocates?|transcribes?|cleaves?|degrades?)\s+"
    r"(?:the\s+)?([A-Za-z][A-Za-z0-9αβγκα-ω/\-]{1,16})\b",
    re.IGNORECASE,
)

ZH_EDGE_PATTERN = re.compile(
    r"([A-Za-z0-9αβγκα-ω/\-\u4e00-\u9fff]{2,14})(?:通过[^，。；]{0,12})?(激活|促进|磷酸化|抑制|阻断|去磷酸化|泛素化|结合|募集|催化|转运|诱导转录|降解)([A-Za-z0-9αβγκα-ω/\-\u4e00-\u9fff]{2,14})"
)

HYPOTHESIS_CUES_RE = re.compile(
    r"\b(may|might|putative|hypothesiz\w*|propos\w*|speculat\w*|potentially|possibly|remains?\s+to\s+be|unknown|unclear)\b|可能|推测|假说|尚待验证|潜在|未知",
    re.IGNORECASE,
)


def _locate_snippet_page(corpus: str, snippet: str) -> str:
    if not corpus or not snippet:
        return "source_material"
    idx = corpus.lower().find(snippet.lower())
    if idx < 0:
        return "source_material"
    preceding = corpus[:idx]
    pages = re.findall(r"\[PAGE (\d+)\]\s*\(([^)]+)\)", preceding)
    if pages:
        pno, fname = pages[-1]
        return f"{fname} p.{pno}"
    files = re.findall(r"===== \[FILE: ([^\]]+)\] =====", preceding)
    if files:
        return files[-1]
    return "source_material"


def mine_bio_candidates(corpus: str, tables: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    """Extract candidate biological entities, interactions, and data_encoding hints from text + tables."""
    entities: List[Dict[str, Any]] = []
    seen_norm: Set[str] = set()
    ptms_found = extract_ptm_residues(corpus)

    # 1. Entities from quantitative tables first (highest factual signal)
    table_data_by_key: Dict[str, Dict[str, Any]] = {}
    data_encoding_hint: Dict[str, Any] = {}
    for tbl in tables:
        if tbl.get("status") != "ok":
            continue
        num_sum = tbl.get("numeric_summary", {})
        for col, stats in num_sum.items():
            cl = col.lower()
            if any(k in cl for k in ("log2fc", "logfc", "fold", "expr", "zscore")) and "node_color" not in data_encoding_hint:
                vmin, vmax = stats["min"], stats["max"]
                if vmin < 0 < vmax:
                    bound = round(max(abs(vmin), abs(vmax)), 2)
                    data_encoding_hint["node_color"] = {
                        "field": col,
                        "label": col,
                        "palette": "blue_white_red",
                        "vmin": -bound,
                        "vmax": bound,
                        "source_file": tbl["name"],
                    }
                else:
                    data_encoding_hint["node_color"] = {
                        "field": col,
                        "label": col,
                        "palette": "sequential_ylorrd",
                        "vmin": round(vmin, 2),
                        "vmax": round(vmax, 2),
                        "source_file": tbl["name"],
                    }
            if any(k in cl for k in ("pval", "p_val", "fdr", "padj", "qval")) and "node_significance" not in data_encoding_hint:
                data_encoding_hint["node_significance"] = {
                    "field": col,
                    "source_file": tbl["name"],
                }
        for sym, row in (tbl.get("entity_rows") or {}).items():
            table_data_by_key[sym.upper()] = {"row": row, "source_file": tbl["name"]}

    # 2. Match known biological symbols in corpus
    for sym, (etype, comp) in KNOWN_BIO_TERMS.items():
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(sym)}(?![A-Za-z0-9])", corpus, flags=re.IGNORECASE):
            norm = sym.upper()
            if norm in seen_norm:
                continue
            seen_norm.add(norm)
            loc = _locate_snippet_page(corpus, sym)
            # Attach nearby PTM if mentioned within 45 chars
            ptm_list = []
            for m in re.finditer(rf"(?<![A-Za-z0-9]){re.escape(sym)}(?![A-Za-z0-9])", corpus, flags=re.IGNORECASE):
                window = corpus[max(0, m.start() - 25): min(len(corpus), m.end() + 50)]
                for rsite in extract_ptm_residues(window):
                    if not any(p["site"] == rsite for p in ptm_list):
                        ptm_list.append({"type": "P", "site": rsite})
            # Attach quantitative data from table if present
            data_vals: Dict[str, Any] = {}
            tdata = table_data_by_key.get(norm)
            if tdata:
                for k, v in tdata["row"].items():
                    fv = _try_float(v)
                    if fv is not None:
                        data_vals[k] = fv
            entities.append({
                "id": re.sub(r"[^A-Za-z0-9]+", "_", sym.lower()).strip("_"),
                "label": sym,
                "entity_type": etype,
                "compartment": comp,
                "ptms": ptm_list[:2],
                "data": data_vals,
                "evidence_strength": "verified",
                "provenance": {"source_file": loc.split(" ")[0] if " " in loc else loc, "locator": loc, "quote": f"Mentioned as {sym}"},
            })
            if len(entities) >= 18:
                break

    # 3. Also add quantitative-table symbols not yet added
    for sym_u, tdata in list(table_data_by_key.items())[:12]:
        if sym_u in seen_norm or len(entities) >= 20:
            continue
        seen_norm.add(sym_u)
        data_vals = {}
        for k, v in tdata["row"].items():
            fv = _try_float(v)
            if fv is not None:
                data_vals[k] = fv
        etype, comp = KNOWN_BIO_TERMS.get(sym_u, ("protein", "cytoplasm"))
        entities.append({
            "id": re.sub(r"[^A-Za-z0-9]+", "_", sym_u.lower()).strip("_"),
            "label": sym_u,
            "entity_type": etype,
            "compartment": comp,
            "ptms": [],
            "data": data_vals,
            "evidence_strength": "verified",
            "provenance": {"source_file": tdata["source_file"], "locator": f"{tdata['source_file']} row {sym_u}", "quote": ""},
        })

    # 4. Mine candidate directional interactions
    id_by_upper = {e["label"].upper(): e["id"] for e in entities}
    interactions: List[Dict[str, Any]] = []
    seen_edges: Set[Tuple[str, str, str]] = set()
    sentences = re.split(r"(?<=[.!?。；;\n])\s+", corpus)
    for sent in sentences:
        sent_clean = " ".join(sent.split())
        if len(sent_clean) < 8 or len(sent_clean) > 420:
            continue
        is_hyp = bool(HYPOTHESIS_CUES_RE.search(sent_clean))
        for pat in (EDGE_PATTERN, ZH_EDGE_PATTERN):
            for m in pat.finditer(sent_clean):
                s_raw, verb, t_raw = m.group(1).strip(), m.group(2).strip(), m.group(3).strip()
                sid = id_by_upper.get(s_raw.upper())
                tid = id_by_upper.get(t_raw.upper())
                if not sid or not tid or sid == tid:
                    continue
                itype = canonicalize_interaction(verb)
                key = (sid, tid, itype)
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                loc = _locate_snippet_page(corpus, sent_clean[:50])
                sites = extract_ptm_residues(sent_clean)
                interactions.append({
                    "id": f"edge_{len(interactions)+1}",
                    "source": sid,
                    "target": tid,
                    "interaction": "hypothesized" if is_hyp and itype == "activation" else itype,
                    "ptm_site": sites[0] if sites and itype == "phosphorylation" else "",
                    "evidence_strength": "hypothesized" if is_hyp else "verified",
                    "provenance": {
                        "source_file": loc.split(" ")[0] if " " in loc else loc,
                        "locator": loc,
                        "quote": sent_clean[:180],
                    },
                })
                if len(interactions) >= 24:
                    break

    return entities, interactions, data_encoding_hint


# ---------------------------------------------------------------------------
# Main Inspection Workflow
# ---------------------------------------------------------------------------
def main() -> int:
    ap = argparse.ArgumentParser(description="Inspect biological mechanism/pathway case materials and emit draft spec skeleton.")
    ap.add_argument("--case-json", help="Path to /input/case.json")
    ap.add_argument("--task-md", help="Path to /input/task.md")
    ap.add_argument("--input-dir", help="Directory to auto-discover PDFs, Markdown/TXT notes, CSV/TSV tables, and existing SVGs")
    ap.add_argument("--pdf", action="append", default=[], help="Explicit PDF file path (repeatable)")
    ap.add_argument("--text", action="append", default=[], help="Explicit Markdown/text note path (repeatable)")
    ap.add_argument("--table", action="append", default=[], help="Explicit CSV/TSV/JSON quantitative data file (repeatable)")
    ap.add_argument("--starting-svg", help="Explicit existing .svg pathway file for edit mode")
    ap.add_argument("--out-dir", required=True, help="Output directory for inspection artifacts")
    ap.add_argument("--emit-skeleton", help="Optional path to emit pre-populated draft_pathway_spec.json")
    ap.add_argument("--render-pages", action="store_true", help="Render PDF pages to PNG for visual/OCR inspection")
    ap.add_argument("--ocr-if-scanned", action="store_true", help="Run tesseract OCR if a PDF appears scanned")
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    tools = detect_cli_tools()
    pkgs = detect_python_packages()
    fonts = discover_system_fonts()

    case_data: Dict[str, Any] = {}
    if args.case_json and Path(args.case_json).exists():
        try:
            case_data = load_json(args.case_json)
        except Exception as e:
            case_data = {"_load_error": str(e)}

    task_md_text = ""
    task_md_path = Path(args.task_md) if args.task_md else (Path(args.input_dir) / "task.md" if args.input_dir else None)
    if task_md_path and task_md_path.exists():
        task_md_text = task_md_path.read_text(encoding="utf-8", errors="replace")

    # Auto-discover files in input_dir
    pdfs: List[Path] = [Path(p) for p in args.pdf if Path(p).exists()]
    texts: List[Path] = [Path(p) for p in args.text if Path(p).exists()]
    tables: List[Path] = [Path(p) for p in args.table if Path(p).exists()]
    svgs: List[Path] = [Path(args.starting_svg)] if args.starting_svg and Path(args.starting_svg).exists() else []

    if args.input_dir and Path(args.input_dir).exists():
        idir = Path(args.input_dir)
        for p in sorted(idir.rglob("*")):
            if not p.is_file():
                continue
            suf = p.suffix.lower()
            if suf == ".pdf" and p not in pdfs:
                pdfs.append(p)
            elif suf in (".md", ".txt") and p.name.lower() not in ("task.md", "readme.md") and p not in texts:
                texts.append(p)
            elif suf in (".csv", ".tsv") and p not in tables:
                tables.append(p)
            elif suf == ".json" and p.name.lower() not in ("case.json", "config.json", "challenge.json") and p not in tables:
                tables.append(p)
            elif suf == ".svg" and p not in svgs:
                svgs.append(p)

    # Inspect PDFs
    pdf_reports: List[Dict[str, Any]] = []
    corpus_parts: List[str] = []
    for pdf in pdfs:
        rep = inspect_pdf(pdf, out_dir, render_pages=args.render_pages, ocr_if_scanned=args.ocr_if_scanned, tools=tools)
        pdf_reports.append(rep)
        if rep.get("indexed_text_file") and Path(rep["indexed_text_file"]).exists():
            corpus_parts.append(Path(rep["indexed_text_file"]).read_text(encoding="utf-8", errors="replace"))

    # Inspect text / Markdown notes
    text_reports: List[Dict[str, Any]] = []
    for tp in texts:
        try:
            content = tp.read_text(encoding="utf-8", errors="replace")
            idx_path = out_dir / f"{tp.stem}_indexed_text.txt"
            save_text(idx_path, f"===== [FILE: {tp.name}] =====\n{content}\n")
            corpus_parts.append(f"===== [FILE: {tp.name}] =====\n{content}\n")
            text_reports.append({
                "file": str(tp),
                "name": tp.name,
                "status": "ok",
                "char_count": len(content),
                "has_cjk": has_cjk(content),
                "indexed_text_file": str(idx_path),
            })
        except Exception as e:
            text_reports.append({"file": str(tp), "name": tp.name, "status": "error", "error": str(e)})

    # Inspect quantitative tables
    table_reports: List[Dict[str, Any]] = []
    for tbl in tables:
        trep = inspect_table(tbl)
        table_reports.append(trep)
        if trep.get("status") == "ok":
            # Include table symbol & numeric preview in corpus for grounding
            lines = [f"===== [TABLE: {tbl.name}] ====="]
            for sym, row in list((trep.get("entity_rows") or {}).items())[:120]:
                lines.append(" | ".join(f"{k}={v}" for k, v in row.items()))
            corpus_parts.append("\n".join(lines) + "\n")

    # Inspect existing SVGs (forensic DOM inventory for Mode C edit!)
    svg_reports: List[Dict[str, Any]] = []
    for sp in svgs:
        srep = inspect_svg(sp, out_dir=out_dir)
        svg_reports.append(srep)
        if srep.get("status") == "ok" and srep.get("text_labels"):
            lines = [f"===== [EXISTING SVG: {sp.name}] ====="]
            lines.extend(lbl["text"] for lbl in srep["text_labels"])
            corpus_parts.append("\n".join(lines) + "\n")

    # Fallback: include task_md_text in corpus only if no other source files exist
    if not corpus_parts and task_md_text.strip():
        corpus_parts.append(f"===== [FILE: task.md] =====\n{task_md_text}\n")

    combined_corpus = "\n\n".join(corpus_parts)
    corpus_path = out_dir / "combined_source_corpus.txt"
    save_text(corpus_path, combined_corpus)

    # Mine biological candidates
    cand_entities, cand_interactions, data_enc_hint = mine_bio_candidates(combined_corpus, table_reports)

    # Extract case_id & output_contract keys
    case_id = str(case_data.get("case_id") or case_data.get("id") or "bio_pathway_case").strip()
    output_contract = case_data.get("output_contract") if isinstance(case_data.get("output_contract"), dict) else {}
    requested_mode = "edit" if svgs else "create"
    if re.search(r"\b(edit|modify|update|revise|patch)\b|修改|编辑|局部改动", task_md_text, re.IGNORECASE) and svgs:
        requested_mode = "edit"

    language = "zh" if (has_cjk(task_md_text) and has_cjk(combined_corpus)) else ("zh" if has_cjk(combined_corpus) else "en")
    species = "mouse" if re.search(r"\b(mouse|mice|murine|mus musculus)\b|小鼠", combined_corpus, re.IGNORECASE) else "human"

    warnings: List[str] = []
    if not pdf_reports and not text_reports and not table_reports and not svg_reports:
        warnings.append("No primary research files discovered; falling back to task.md / case.json.")
    for pr in pdf_reports:
        if pr["status"] != "ok":
            warnings.append(f"PDF '{pr['name']}' status={pr['status']}: {pr.get('error')}")
    if not any([tools.get("rsvg_convert"), tools.get("inkscape"), pkgs.get("cairosvg"), tools.get("chromium"), pkgs.get("playwright"), pkgs.get("pymupdf")]):
        warnings.append("No SVG-to-PNG/PDF renderer detected in environment; export step will fall back to honest partial status.")

    report = {
        "case_id": case_id,
        "requested_mode": requested_mode,
        "detected_language": language,
        "detected_species": species,
        "output_contract_keys": list(output_contract.keys()),
        "environment": {
            "cli_tools": tools,
            "python_packages": pkgs,
            "system_fonts_count": len(fonts),
            "sample_fonts": fonts[:25],
        },
        "pdfs": pdf_reports,
        "text_notes": text_reports,
        "tables": table_reports,
        "existing_svgs": svg_reports,
        "combined_corpus_file": str(corpus_path),
        "combined_corpus_chars": len(combined_corpus),
        "mined_summary": {
            "candidate_entities": len(cand_entities),
            "candidate_interactions": len(cand_interactions),
            "ptm_residues_detected": extract_ptm_residues(combined_corpus)[:20],
            "data_encoding_detected": bool(data_enc_hint),
        },
        "warnings": warnings,
    }
    report_path = out_dir / "inspection_report.json"
    save_json(report_path, report)

    # Optionally emit pre-populated draft_pathway_spec.json
    if args.emit_skeleton:
        skel_sources = []
        for pr in pdf_reports:
            skel_sources.append({"file": pr["name"], "type": "pdf", "status": pr["status"], "pages": pr["page_count"]})
        for tr in text_reports:
            skel_sources.append({"file": tr["name"], "type": "text", "status": tr["status"]})
        for tbl in table_reports:
            skel_sources.append({"file": tbl["name"], "type": "table", "status": tbl["status"], "rows": tbl["row_count"]})
        for sr in svg_reports:
            skel_sources.append({"file": sr["name"], "type": "svg", "status": sr["status"]})

        skeleton: Dict[str, Any] = {
            "case_id": case_id,
            "mode": requested_mode,
            "title": "[FILL: Concise scientific mechanism/pathway title]",
            "subtitle": f"Species: {species} | Source-grounded biological mechanism diagram",
            "species": species,
            "language": language,
            "orientation": "top_to_bottom",
            "theme": "biorender_clean",
            "canvas": {"width": 1440, "height": 0, "dpi": 300},
            "compartments": sorted(
                list({e["compartment"] for e in cand_entities} or {"extracellular", "plasma_membrane", "cytoplasm", "nucleus", "phenotype"})
            ),
            "entities": cand_entities if cand_entities else [
                {
                    "id": "ligand_1",
                    "label": "[FILL: Ligand]",
                    "entity_type": "ligand",
                    "compartment": "extracellular",
                    "provenance": {"source_file": "", "locator": "[FILL: page/section]", "quote": ""},
                }
            ],
            "interactions": cand_interactions,
            "data_encoding": data_enc_hint,
            "legend": {"auto": True, "title": "图例 / Legend" if language == "zh" else "Legend"},
            "sources": skel_sources,
            "uncertainty": list(warnings),
        }
        if requested_mode == "edit" and svgs:
            skeleton["starting_svg"] = str(svgs[0])
            # Keep edit_operations clean (empty list, zero literal [FILL:] dummy op!)
            skeleton["edit_operations"] = []
            if svg_reports and svg_reports[0].get("text_labels"):
                skeleton["title"] = svg_reports[0]["text_labels"][0].get("text") or skeleton["title"]
        save_json(args.emit_skeleton, skeleton)

    print(
        f"[INSPECT_OK] case_id={case_id} mode={requested_mode} pdfs={len(pdf_reports)} "
        f"texts={len(text_reports)} tables={len(table_reports)} svgs={len(svg_reports)} "
        f"mined_entities={len(cand_entities)} mined_edges={len(cand_interactions)}"
    )
    if warnings:
        for w in warnings:
            print(f"[INSPECT_WARN] {w}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
