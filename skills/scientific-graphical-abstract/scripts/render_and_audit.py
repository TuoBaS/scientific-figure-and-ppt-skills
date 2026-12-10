#!/usr/bin/env python3
"""Multi-backend SVG->PDF/PNG renderer, TOC thumbnail & grayscale simulator, and programmatic QA auditor."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ga_common import (  # noqa: E402
    HARD_BLOCKER_CODES,
    audit_series_accessibility,
    count_editorial_words,
    estimate_text_width,
    is_nice_tick_sequence,
    normalize_scientific_unit,
    read_json,
    resolve_journal_spec,
    scientific_unit_family,
    wcag_contrast_ratio,
    write_json,
    write_text_lf,
)


def _find_browser_binary() -> Optional[str]:
    candidates = [
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
        shutil.which("msedge"),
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
            candidates.append(str(exe))
        for exe in sorted(pw_cache.glob("chromium*/chrome-win/chrome.exe"), reverse=True):
            candidates.append(str(exe))
    return next((p for p in candidates if p and Path(p).is_file()), None)


def _parse_svg_dims(svg_path: Path) -> Tuple[Optional[float], Optional[float], Optional[ET.Element], Optional[str]]:
    try:
        tree = ET.parse(str(svg_path))
        root = tree.getroot()
    except Exception as exc:
        return None, None, None, f"XML parse error: {exc}"
    if root.tag.split("}")[-1].lower() != "svg":
        return None, None, None, f"Root tag is '{root.tag}', expected 'svg'."

    def _num(s: Optional[str]) -> Optional[float]:
        if not s:
            return None
        m = re.search(r"([0-9]+(?:\.[0-9]+)?)", str(s))
        return float(m.group(1)) if m else None

    w = _num(root.attrib.get("width"))
    h = _num(root.attrib.get("height"))
    vb = root.attrib.get("viewBox")
    if vb:
        nums = [float(x) for x in re.split(r"[\s,]+", vb.strip()) if x]
        if len(nums) == 4:
            w = w or nums[2]
            h = h or nums[3]
    if not w or not h or w <= 0 or h <= 0:
        return None, None, root, "SVG missing valid positive width/height or viewBox."
    return w, h, root, None


def _read_png_ihdr_dims(png_path: Path) -> Tuple[int, int]:
    """Read PNG pixel width/height directly from IHDR chunk (works even without Pillow or pHYs DPI metadata)."""
    try:
        with png_path.open("rb") as f:
            hdr = f.read(24)
        if len(hdr) >= 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n":
            w, h = struct.unpack(">II", hdr[16:24])
            return int(w), int(h)
    except Exception:
        pass
    return (0, 0)


def _stamp_png_dpi(png_path: Path, target_dpi: int) -> Tuple[int, int, bool]:
    """Attach explicit DPI metadata to PNG if Pillow is installed; return (pixel_w, pixel_h, has_phys_dpi)."""
    try:
        from PIL import Image  # type: ignore
        with Image.open(png_path) as im:
            rgb = im.convert("RGBA")
            size = rgb.size
            rgb.save(png_path, format="PNG", dpi=(target_dpi, target_dpi))
            return size[0], size[1], True
    except Exception:
        w, h = _read_png_ihdr_dims(png_path)
        return w, h, False


def _verify_file_magic(path: Path, magic: bytes) -> bool:
    if not path.exists() or path.stat().st_size < 120:
        return False
    try:
        with path.open("rb") as f:
            return f.read(len(magic)) == magic
    except Exception:
        return False


def render_svg_deliverables(
    svg_path: Path,
    out_pdf: Path,
    out_png: Path,
    svg_w: float,
    svg_h: float,
    target_dpi: int = 300,
    exact_pixels: bool = False,
    disable_renderers: bool = False,
) -> Dict[str, Any]:
    """Render SVG to real vector PDF and crisp high-DPI PNG via multi-tier backend chain."""
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    scale_factor = 1.0 if (exact_pixels or svg_w >= 1800) else 2.0
    png_w = int(round(svg_w * scale_factor))
    png_h = int(round(svg_h * scale_factor))

    report: Dict[str, Any] = {
        "backend": "renderer_unavailable",
        "pdf_ok": False,
        "png_ok": False,
        "png_width_px": 0,
        "png_height_px": 0,
        "target_dpi": target_dpi,
        "attempts": [],
    }

    if disable_renderers or os.environ.get("GA_DISABLE_RENDERERS") == "1":
        report["attempts"].append("Renderers explicitly disabled via flag/environment.")
        return report

    # Tier 1: rsvg-convert
    rsvg = shutil.which("rsvg-convert")
    if rsvg:
        try:
            r1 = subprocess.run([rsvg, "-f", "pdf", "-o", str(out_pdf), str(svg_path)], capture_output=True, text=True, timeout=45)
            r2 = subprocess.run([rsvg, "-f", "png", "-w", str(png_w), "-h", str(png_h), "-o", str(out_png), str(svg_path)], capture_output=True, text=True, timeout=45)
            if r1.returncode == 0 and r2.returncode == 0 and _verify_file_magic(out_pdf, b"%PDF") and _verify_file_magic(out_png, b"\x89PNG"):
                pw, ph, has_dpi = _stamp_png_dpi(out_png, target_dpi)
                report.update({"backend": "rsvg-convert", "pdf_ok": True, "png_ok": True, "png_width_px": pw or png_w, "png_height_px": ph or png_h, "png_has_phys_dpi": has_dpi})
                return report
            report["attempts"].append(f"rsvg-convert rc=({r1.returncode},{r2.returncode})")
        except Exception as exc:
            report["attempts"].append(f"rsvg-convert error: {exc}")

    # Tier 2: inkscape
    ink = shutil.which("inkscape")
    if ink:
        try:
            r1 = subprocess.run([ink, str(svg_path), "--export-type=pdf", f"--export-filename={out_pdf}"], capture_output=True, text=True, timeout=60)
            r2 = subprocess.run([ink, str(svg_path), "--export-type=png", f"--export-width={png_w}", f"--export-filename={out_png}"], capture_output=True, text=True, timeout=60)
            if r1.returncode == 0 and r2.returncode == 0 and _verify_file_magic(out_pdf, b"%PDF") and _verify_file_magic(out_png, b"\x89PNG"):
                pw, ph, has_dpi = _stamp_png_dpi(out_png, target_dpi)
                report.update({"backend": "inkscape", "pdf_ok": True, "png_ok": True, "png_width_px": pw or png_w, "png_height_px": ph or png_h, "png_has_phys_dpi": has_dpi})
                return report
            report["attempts"].append(f"inkscape rc=({r1.returncode},{r2.returncode})")
        except Exception as exc:
            report["attempts"].append(f"inkscape error: {exc}")

    # Tier 3: cairosvg
    try:
        import cairosvg  # type: ignore
        cairosvg.svg2pdf(url=str(svg_path), write_to=str(out_pdf))
        cairosvg.svg2png(url=str(svg_path), write_to=str(out_png), output_width=png_w, output_height=png_h)
        if _verify_file_magic(out_pdf, b"%PDF") and _verify_file_magic(out_png, b"\x89PNG"):
            pw, ph, has_dpi = _stamp_png_dpi(out_png, target_dpi)
            report.update({"backend": "cairosvg", "pdf_ok": True, "png_ok": True, "png_width_px": pw or png_w, "png_height_px": ph or png_h, "png_has_phys_dpi": has_dpi})
            return report
    except ImportError:
        pass
    except Exception as exc:
        report["attempts"].append(f"cairosvg error: {exc}")

    # Tier 4: Headless Chromium / Chrome / Edge (exact SVG 2.0 + CJK font fidelity)
    browser = _find_browser_binary()
    if browser:
        try:
            svg_raw = svg_path.read_text(encoding="utf-8")
            iw, ih = int(round(svg_w)), int(round(svg_h))
            html_doc = (
                "<!doctype html><html><head><meta charset='utf-8'><style>"
                f"@page{{size:{iw}px {ih}px;margin:0;}}"
                f"html,body{{margin:0;padding:0;width:{iw}px;height:{ih}px;overflow:hidden;background:#ffffff;}}"
                f"svg{{display:block;width:{iw}px;height:{ih}px;}}"
                "</style></head><body>"
                + svg_raw
                + "</body></html>"
            )
            with tempfile.TemporaryDirectory(prefix="ga_render_") as tmpd:
                html_path = Path(tmpd) / "render.html"
                html_path.write_text(html_doc, encoding="utf-8")
                url = html_path.as_uri()
                common_flags = [browser, "--headless=new", "--disable-gpu", "--no-sandbox", "--hide-scrollbars"]
                r_png = subprocess.run(
                    common_flags + [
                        f"--force-device-scale-factor={scale_factor:g}",
                        f"--window-size={iw},{ih}",
                        f"--screenshot={out_png}",
                        url,
                    ],
                    capture_output=True, text=True, timeout=45,
                )
                r_pdf = subprocess.run(
                    common_flags + [
                        "--no-pdf-header-footer",
                        f"--print-to-pdf={out_pdf}",
                        url,
                    ],
                    capture_output=True, text=True, timeout=45,
                )
                if r_png.returncode == 0 and r_pdf.returncode == 0 and _verify_file_magic(out_pdf, b"%PDF") and _verify_file_magic(out_png, b"\x89PNG"):
                    pw, ph, has_dpi = _stamp_png_dpi(out_png, target_dpi)
                    report.update({
                        "backend": f"headless_browser ({Path(browser).name})",
                        "pdf_ok": True,
                        "png_ok": True,
                        "png_width_px": pw or png_w,
                        "png_height_px": ph or png_h,
                        "png_has_phys_dpi": has_dpi,
                    })
                    return report
                report["attempts"].append(f"headless_browser rc=({r_png.returncode},{r_pdf.returncode})")
        except Exception as exc:
            report["attempts"].append(f"headless_browser error: {exc}")

    # Tier 5: PyMuPDF (zero-external-binary native SVG->PDF & raster PNG fallback)
    for mod_name in ("pymupdf", "fitz"):
        try:
            mod = __import__(mod_name)
            doc = mod.open(str(svg_path))
            pdf_bytes = doc.convert_to_pdf()
            doc.close()
            out_pdf.write_bytes(pdf_bytes)
            pdoc = mod.open("pdf", pdf_bytes)
            zoom = png_w / max(1.0, pdoc[0].rect.width)
            pix = pdoc[0].get_pixmap(matrix=mod.Matrix(zoom, zoom), alpha=False)
            pix.save(str(out_png))
            pdoc.close()
            if _verify_file_magic(out_pdf, b"%PDF") and _verify_file_magic(out_png, b"\x89PNG"):
                pw, ph, has_dpi = _stamp_png_dpi(out_png, target_dpi)
                report.update({"backend": mod_name, "pdf_ok": True, "png_ok": True, "png_width_px": pw or pix.width, "png_height_px": ph or pix.height, "png_has_phys_dpi": has_dpi})
                return report
        except ImportError:
            continue
        except Exception as exc:
            report["attempts"].append(f"{mod_name} error: {exc}")

    return report


def generate_toc_and_grayscale_previews(
    png_path: Path,
    toc_out: Path,
    gray_out: Path,
    toc_width_px: int,
) -> Dict[str, Any]:
    """Generate downscaled journal TOC thumbnail preview & grayscale print simulation + ink metrics."""
    res: Dict[str, Any] = {
        "toc_thumb_ok": False,
        "grayscale_ok": False,
        "toc_width_px": 0,
        "toc_height_px": 0,
        "non_white_ink_ratio": None,
        "grayscale_std": None,
    }
    if not png_path.exists():
        return res
    try:
        from PIL import Image, ImageOps, ImageStat  # type: ignore
        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            # TOC thumbnail
            tw = max(160, min(w, int(toc_width_px)))
            th = max(80, int(round(h * (tw / float(w)))))
            resample = getattr(Image, "Resampling", Image).LANCZOS
            thumb = rgb.resize((tw, th), resample)
            thumb.save(toc_out, format="PNG")
            res["toc_thumb_ok"] = True
            res["toc_width_px"] = tw
            res["toc_height_px"] = th

            # Grayscale print preview
            gray = ImageOps.grayscale(rgb)
            gray.save(gray_out, format="PNG")
            res["grayscale_ok"] = True

            # Visual ink coverage & grayscale contrast dynamics
            small = gray.resize((min(400, w), max(60, int(round(h * (min(400, w) / float(w)))))), resample)
            pixels = list(small.getdata())
            non_white = sum(1 for p in pixels if p < 244)
            res["non_white_ink_ratio"] = round(non_white / max(1, len(pixels)), 4)
            st = ImageStat.Stat(small)
            res["grayscale_std"] = round(float(st.stddev[0]), 2)
    except Exception:
        pass
    return res


def _apply_transform_chain(transform_str: str, tx: float, ty: float, sx: float, sy: float) -> Tuple[float, float, float, float]:
    """Compose SVG translate(), scale(), and matrix(a,b,c,d,e,f) operations in order onto (tx, ty, sx, sy)."""
    if not transform_str:
        return (tx, ty, sx, sy)
    for fn, arg_str in re.findall(r"(translate|scale|matrix)\s*\(([^)]+)\)", transform_str):
        nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", arg_str)]
        if not nums:
            continue
        if fn == "translate":
            dx = nums[0]
            dy = nums[1] if len(nums) > 1 else 0.0
            tx += dx * sx
            ty += dy * sy
        elif fn == "scale":
            nsx = nums[0]
            nsy = nums[1] if len(nums) > 1 else nsx
            sx *= nsx
            sy *= nsy
        elif fn == "matrix" and len(nums) >= 6:
            a, _b, _c, d, e, f = nums[:6]
            tx += e * sx
            ty += f * sy
            sx *= a if abs(a) > 1e-6 else 1.0
            sy *= d if abs(d) > 1e-6 else 1.0
    return (tx, ty, sx, sy)


def _point_in_polygon(px: float, py: float, pts: List[Tuple[float, float]]) -> bool:
    """Ray-casting point-in-polygon check for background fill lookup."""
    n = len(pts)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def _extract_svg_text_nodes(root: ET.Element) -> List[Dict[str, Any]]:
    """Extract SVG text nodes with transform chains, multiline tspan metrics, rotation flags, and shape contrast lookup."""
    bg_shapes: List[Dict[str, Any]] = []
    nodes: List[Dict[str, Any]] = []
    counter = [0]

    def _f(elem: ET.Element, k: str, default: float = 0.0) -> float:
        mv = re.search(r"(-?[0-9]+(?:\.[0-9]+)?)", elem.attrib.get(k, "") or "")
        return float(mv.group(1)) if mv else default

    def _fill_hex(elem: ET.Element) -> Optional[str]:
        val = elem.attrib.get("fill", "").strip()
        if re.fullmatch(r"#[0-9a-fA-F]{3,6}", val):
            return val
        style = elem.attrib.get("style", "")
        mc = re.search(r"fill:\s*(#[0-9a-fA-F]{3,6})", style)
        return mc.group(1) if mc else None

    def _lookup_bg(cx: float, cy: float) -> str:
        for shp in reversed(bg_shapes):
            kind = shp["kind"]
            if kind == "rect":
                if shp["x"] <= cx <= shp["x"] + shp["w"] and shp["y"] <= cy <= shp["y"] + shp["h"]:
                    return shp["fill"]
            elif kind == "circle":
                dx = cx - shp["cx"]
                dy = cy - shp["cy"]
                if dx * dx + dy * dy <= shp["r"] * shp["r"]:
                    return shp["fill"]
            elif kind == "ellipse":
                rx, ry = max(1e-6, shp["rx"]), max(1e-6, shp["ry"])
                if ((cx - shp["cx"]) / rx) ** 2 + ((cy - shp["cy"]) / ry) ** 2 <= 1.0:
                    return shp["fill"]
            elif kind == "polygon":
                if _point_in_polygon(cx, cy, shp["pts"]):
                    return shp["fill"]
        return "#FFFFFF"

    def _walk(elem: ET.Element, tx: float, ty: float, sx: float, sy: float, inherited_rot: bool) -> None:
        tr_str = elem.attrib.get("transform", "")
        is_rot = inherited_rot or bool(re.search(r"\brotate\s*\(", tr_str))
        tx, ty, sx, sy = _apply_transform_chain(tr_str, tx, ty, sx, sy)
        tag = elem.tag.split("}")[-1]
        if tag in ("rect", "circle", "ellipse", "polygon"):
            fhex = _fill_hex(elem)
            try:
                fop = float(elem.attrib.get("fill-opacity", "1"))
            except ValueError:
                fop = 1.0
            if fhex and fop >= 0.35:
                if tag == "rect":
                    rx = tx + _f(elem, "x") * sx
                    ry = ty + _f(elem, "y") * sy
                    rw = _f(elem, "width") * sx
                    rh = _f(elem, "height") * sy
                    if rw > 0 and rh > 0:
                        bg_shapes.append({"kind": "rect", "x": rx, "y": ry, "w": rw, "h": rh, "fill": fhex})
                elif tag == "circle":
                    cx = tx + _f(elem, "cx") * sx
                    cy = ty + _f(elem, "cy") * sy
                    r = _f(elem, "r") * ((abs(sx) + abs(sy)) / 2.0)
                    if r > 0:
                        bg_shapes.append({"kind": "circle", "cx": cx, "cy": cy, "r": r, "fill": fhex})
                elif tag == "ellipse":
                    cx = tx + _f(elem, "cx") * sx
                    cy = ty + _f(elem, "cy") * sy
                    rx = _f(elem, "rx") * abs(sx)
                    ry = _f(elem, "ry") * abs(sy)
                    if rx > 0 and ry > 0:
                        bg_shapes.append({"kind": "ellipse", "cx": cx, "cy": cy, "rx": rx, "ry": ry, "fill": fhex})
                elif tag == "polygon":
                    nums = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", elem.attrib.get("points", ""))]
                    if len(nums) >= 6:
                        pts = [(tx + nums[i] * sx, ty + nums[i + 1] * sy) for i in range(0, len(nums) - 1, 2)]
                        bg_shapes.append({"kind": "polygon", "pts": pts, "fill": fhex})
        elif tag == "text":
            tspans = [c for c in list(elem) if c.tag.split("}")[-1] == "tspan"]
            if tspans:
                line_strs = [re.sub(r"\s+", " ", "".join(ts.itertext())).strip() for ts in tspans]
                line_strs = [ln for ln in line_strs if ln]
                txt = " ".join(line_strs)
            else:
                txt = re.sub(r"\s+", " ", "".join(elem.itertext())).strip()
                line_strs = [txt] if txt else []
            if txt:
                style = elem.attrib.get("style", "")
                fs_raw = elem.attrib.get("font-size", "")
                if not fs_raw and "font-size:" in style:
                    m = re.search(r"font-size:\s*([0-9.]+)", style)
                    if m:
                        fs_raw = m.group(1)
                m_fs = re.search(r"([0-9]+(?:\.[0-9]+)?)", fs_raw or "")
                fs_local = float(m_fs.group(1)) if m_fs else 14.0
                scale_avg = (abs(sx) + abs(sy)) / 2.0
                fs = round(fs_local * scale_avg, 2)
                fill = _fill_hex(elem) or "#0F172A"
                lx = _f(elem, "x")
                ly = _f(elem, "y")
                wx = tx + lx * sx
                wy = ty + ly * sy
                anchor = elem.attrib.get("text-anchor", "start")
                tw = max((estimate_text_width(ln, fs) for ln in line_strs), default=6.0)
                bx = wx - tw / 2.0 if anchor == "middle" else (wx - tw if anchor == "end" else wx)
                by = wy - fs * 0.85
                bh = max(fs * 1.15, len(line_strs) * fs * 1.18)
                cx, cy = bx + tw / 2.0, by + bh / 2.0
                bg = _lookup_bg(cx, cy)
                nodes.append({
                    "id": elem.attrib.get("id") or f"text_{counter[0]}",
                    "text": txt,
                    "x": round(bx, 1),
                    "y": round(by, 1),
                    "w": round(max(6.0, tw), 1),
                    "h": round(bh, 1),
                    "font_size": fs,
                    "fg": fill,
                    "bg": bg,
                    "rotated": is_rot,
                    "role": elem.attrib.get("data-role", ""),
                    "words": count_editorial_words(txt),
                    "provenance": elem.attrib.get("data-provenance", ""),
                })
                counter[0] += 1
        for child in elem:
            _walk(child, tx, ty, sx, sy, is_rot)

    _walk(root, 0.0, 0.0, 1.0, 1.0, False)
    return nodes


def _box_overlap_ratio(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    ax1, ay1, ax2, ay2 = a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]
    bx1, by1, bx2, by2 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
    iw = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    ih = max(0.0, min(ay2, by2) - max(ay1, by1))
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_min = max(1.0, min(a["w"] * a["h"], b["w"] * b["h"]))
    return inter / area_min


_METRIC_UNIT_RE = re.compile(
    r"(?<![A-Za-z])([+-]?\d+(?:\.\d+)?)\s*"
    r"(%|percent\b|pct\b|-?fold\b|×|x\b|times\b|"
    r"[uμµ]g/mL|mg/mL|ng/mL|pg/mL|mcg/mL|"
    r"nm\b|[uμµ]m\b|mm\b|cm\b|[uμµ]M\b|nM\b|mM\b|"
    r"mV\b|V\b|mA\b|degC\b|℃|°C|s\b|sec\b|ms\b|min\b|hr\b|h\b|ppm\b|ppb\b)",
    re.IGNORECASE,
)


def _verify_metrics_against_corpus(
    spec_data: Optional[Dict[str, Any]],
    text_nodes: List[Dict[str, Any]],
    source_corpus: str,
) -> List[Dict[str, Any]]:
    """Verify KPI, chart, and unit-tagged numbers against actual source corpus with unit normalization & derived deltas."""
    if not source_corpus.strip():
        return []

    src_nums = set(re.findall(r"\d+(?:\.\d+)?", source_corpus))
    src_floats: List[float] = []
    for n in src_nums:
        try:
            src_floats.append(float(n))
        except ValueError:
            pass
    # Deduplicate rounded float list for fast derived ratio/delta search
    uniq_pos = sorted({round(v, 4) for v in src_floats if v > 0})[:300]

    # Build source number -> set of observed normalized unit families (to detect unit contradictions like 94.5 mV vs 94.5%)
    src_num_units: Dict[str, set] = {}
    for m in _METRIC_UNIT_RE.finditer(source_corpus):
        n_clean = m.group(1).lstrip("+-")
        fam = scientific_unit_family(m.group(2))
        if fam:
            src_num_units.setdefault(n_clean, set()).add(fam)

    def _is_grounded(num_str: str, unit_str: str = "") -> Tuple[bool, str]:
        clean = num_str.lstrip("+-")
        nu = normalize_scientific_unit(unit_str)
        fam = scientific_unit_family(nu)
        try:
            v = abs(float(clean))
        except ValueError:
            return True, "non_numeric"

        # Exempt standard p-value thresholds & trivial axis zero
        if v == 0.0 or clean in ("0.05", "0.01", "0.001", "0.0001"):
            return True, "standard_constant"

        # Direct numeric match check (plus unit contradiction check when both sides carry explicit physical units)
        direct_hit = clean in src_nums or any(abs(sf - v) <= max(0.05, v * 0.012) for sf in src_floats)
        if direct_hit:
            if fam and clean in src_num_units and fam not in src_num_units[clean]:
                # Allow compatible ratio/percent or temperature notation, block contradictory physical dimensions (e.g. mV vs %)
                return False, f"unit_mismatch (got '{unit_str}' [{fam}], source has {sorted(src_num_units[clean])})"
            return True, "direct"

        # Derived arithmetic ratios (a/b), absolute diffs (|a-b|), and relative percentage changes (|a-b|/a*100)
        is_ratio_or_pct = nu in ("x", "%") or any(k in unit_str.lower() for k in ("x", "×", "fold", "%", "pct", "percent"))
        if is_ratio_or_pct and uniq_pos:
            for a in uniq_pos:
                for b in uniq_pos:
                    if a == b:
                        continue
                    if nu == "x" and abs((a / b) - v) <= max(0.12, v * 0.02):
                        return True, "derived_ratio"
                    if nu == "%":
                        rel_a = abs(a - b) / a * 100.0
                        rel_b = abs(a - b) / b * 100.0
                        if abs(rel_a - v) <= 0.35 or abs(rel_b - v) <= 0.35 or abs(abs(a - b) - v) <= 0.2:
                            return True, "derived_percent_delta"
                    if abs(abs(a - b) - v) <= max(0.15, v * 0.015):
                        return True, "derived_delta"
        return False, "unverified_number"

    unverified: List[Dict[str, Any]] = []
    if isinstance(spec_data, dict):
        for p in spec_data.get("panels", []) or []:
            if not isinstance(p, dict):
                continue
            for kpi in p.get("kpis", []) or []:
                if not isinstance(kpi, dict):
                    continue
                val_s = str(kpi.get("value", ""))
                unit_s = str(kpi.get("unit", ""))
                comb_u = unit_s or (re.search(r"(%|fold|×|x\b|[uμµ]g/mL|mg/mL|[uμµ]M|nm|[uμµ]m|mV|degC|°C|s\b|h\b)", val_s, re.I).group(1) if re.search(r"(%|fold|×|x\b|[uμµ]g/mL|mg/mL|[uμµ]M|nm|[uμµ]m|mV|degC|°C|s\b|h\b)", val_s, re.I) else "")
                for num in re.findall(r"[+-]?\d+(?:\.\d+)?", val_s):
                    ok, reason = _is_grounded(num, comb_u)
                    if not ok:
                        unverified.append({"kind": "kpi", "value": val_s, "unit": unit_s, "label": kpi.get("label", ""), "number": num, "reason": reason})
            mc = p.get("mini_chart")
            if isinstance(mc, dict):
                mc_unit = str(mc.get("unit", ""))
                for s in mc.get("series", []) or []:
                    for v in s.get("values", []) or []:
                        num = f"{float(v):g}"
                        ok, reason = _is_grounded(num, mc_unit)
                        if not ok:
                            unverified.append({"kind": "chart_value", "series": s.get("name", ""), "number": num, "reason": reason})
    else:
        # Audit-existing / external SVG scan: skip chart axis ticks & sample counts (n=...)
        for tn in text_nodes:
            if tn.get("role") in ("chart_axis", "step_badge"):
                continue
            txt = tn["text"]
            for m in _METRIC_UNIT_RE.finditer(txt):
                # Skip sample count patterns like "n = 6 s" or step headers
                prefix = txt[max(0, m.start() - 6):m.start()].lower()
                if re.search(r"\bn\s*=\s*$", prefix):
                    continue
                num, unit = m.group(1), m.group(2)
                ok, reason = _is_grounded(num, unit)
                if not ok:
                    unverified.append({"kind": "svg_metric", "element_id": tn["id"], "text": txt, "number": num, "unit": unit, "reason": reason})
    return unverified


def audit_graphical_abstract(
    svg_path: Path,
    out_pdf: Path,
    out_png: Path,
    target_preset: Optional[str] = None,
    canvas_override: Optional[Dict[str, Any]] = None,
    manifest_path: Optional[Path] = None,
    spec_path: Optional[Path] = None,
    svg_diff_path: Optional[Path] = None,
    source_corpus_path: Optional[Path] = None,
    source_dir: Optional[Path] = None,
    disable_renderers: bool = False,
    audit_mode: str = "create",
    explicit_preset_requested: Optional[bool] = None,
) -> Dict[str, Any]:
    """Run rendering, TOC simulation, and zero-false-positive hard-blocker vs advisory QA audit."""
    hard_blockers: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    manifest = read_json(manifest_path) if (manifest_path and manifest_path.exists()) else None
    spec_data = read_json(spec_path) if (spec_path and spec_path.exists()) else None
    svg_diff = read_json(svg_diff_path) if (svg_diff_path and svg_diff_path.exists()) else None

    is_edit_or_existing = str(audit_mode).lower() in ("edit", "audit-existing") or bool(svg_diff)
    if explicit_preset_requested is None:
        explicit_preset_requested = bool(target_preset and str(target_preset).lower() != "custom")

    explicit_preset = target_preset or (manifest or {}).get("journal_preset") or (spec_data or {}).get("journal_preset")
    preset_name = explicit_preset or "custom"
    c_ov = dict(canvas_override or (spec_data or {}).get("canvas") or {})
    journal = resolve_journal_spec(preset_name, c_ov)

    # 1. Parse SVG
    if not svg_path.exists():
        hard_blockers.append({"code": "SVG_MISSING_OR_CORRUPT", "message": f"SVG file does not exist: {svg_path}"})
        return _finalize_audit(svg_path, out_pdf, out_png, journal, None, None, hard_blockers, warnings, {})

    svg_w, svg_h, root, parse_err = _parse_svg_dims(svg_path)
    if parse_err or root is None or svg_w is None or svg_h is None:
        hard_blockers.append({"code": "SVG_MISSING_OR_CORRUPT", "message": parse_err or "Corrupt SVG."})
        return _finalize_audit(svg_path, out_pdf, out_png, journal, None, None, hard_blockers, warnings, {})

    # In custom/audit-existing mode without an explicit target preset, honor the SVG's embedded preset or native dimensions
    if not explicit_preset:
        embedded_preset = root.attrib.get("data-journal-preset")
        if embedded_preset:
            preset_name = embedded_preset
            journal = resolve_journal_spec(preset_name, c_ov)
        else:
            c_ov.setdefault("width_px", int(round(svg_w)))
            c_ov.setdefault("height_px", int(round(svg_h)))
            journal = resolve_journal_spec("custom", c_ov)

    # 2. Editable <text> check & layer inventory
    svg_nodes = _extract_svg_text_nodes(root)
    text_boxes = manifest["text_boxes"] if (manifest and manifest.get("text_boxes")) else svg_nodes
    layer_ids = [el.attrib["id"] for el in root.iter() if el.tag.split("}")[-1] == "g" and el.attrib.get("id")]

    if len(svg_nodes) == 0:
        hard_blockers.append({
            "code": "NON_EDITABLE_TEXT",
            "message": "SVG contains 0 editable <text> elements (text may be missing or flattened to <path>).",
        })

    # 3. Aspect ratio check (hard-block ONLY when explicit --preset requested AND >30% deviation)
    actual_ar = round(svg_w / svg_h, 4)
    has_custom_dims = bool(
        str(preset_name).lower() == "custom"
        or (isinstance(c_ov, dict) and (c_ov.get("width_px") or c_ov.get("width")) and (c_ov.get("height_px") or c_ov.get("height")))
    )
    target_ar = actual_ar if (has_custom_dims and not explicit_preset_requested) else round(float(journal["aspect_ratio"]), 4)
    ar_dev = abs(actual_ar - target_ar) / max(0.01, target_ar)
    if explicit_preset_requested and not has_custom_dims and ar_dev > 0.30:
        hard_blockers.append({
            "code": "ASPECT_RATIO_MISMATCH",
            "message": f"Actual aspect ratio {actual_ar} ({svg_w:g}x{svg_h:g}) deviates {ar_dev * 100:.1f}% from explicit preset {journal['preset_key']} ({target_ar}, max 30%).",
        })
    elif ar_dev > 0.08:
        warnings.append({
            "code": "ASPECT_RATIO_NOTICE",
            "message": f"Actual aspect ratio {actual_ar} differs {ar_dev * 100:.1f}% from preset {journal['preset_key']} ({target_ar}).",
        })

    # 4. Mini-poster word-count check (hard-block ONLY extreme >350-word manuscript walls on newly created SVGs)
    def _is_pure_numeric_tick(txt: str) -> bool:
        return bool(re.fullmatch(r"[+-]?\d+(?:\.\d+)?(?:\s*[%xX×])?", txt.strip()))

    total_words = sum(count_editorial_words(tb["text"]) for tb in svg_nodes if not _is_pure_numeric_tick(tb["text"]))
    max_single_block = max((count_editorial_words(tb["text"]) for tb in svg_nodes), default=0)
    hard_max_words = 350
    rec_words = int(journal.get("recommended_word_budget", 95))
    if (not is_edit_or_existing) and total_words > hard_max_words:
        hard_blockers.append({
            "code": "MINI_POSTER_TEXT_OVERLOAD",
            "message": f"Extreme manuscript-wall text overload detected: total={total_words} editorial words (hard ceiling {hard_max_words}). Condense prose into concise visual grammar.",
        })
    elif total_words > rec_words or max_single_block > 35:
        warnings.append({
            "code": "WORD_COUNT_SLIGHTLY_HIGH",
            "message": f"Editorial word count ({total_words}, longest block {max_single_block}) exceeds concise target ({rec_words}) for {journal['preset_key']}.",
        })

    # Check literal unreplaced placeholders (hard blocker: UNREPLACED_PLACEHOLDER)
    placeholder_hits = [
        tn["text"] for tn in svg_nodes
        if re.search(r"\[(CONCISE_|VERIFIED_|CORE_|KEY_|METHOD_|QUANTITATIVE_|ONE_LINE_|REPLACE_WITH_|METRIC_|UNIT|PLACEHOLDER)|\b(?:TODO|TBD|FIXME)\b", tn["text"])
    ]
    if placeholder_hits:
        hard_blockers.append({
            "code": "UNREPLACED_PLACEHOLDER",
            "message": f"Unreplaced draft placeholder token detected: {placeholder_hits[:3]}",
        })

    # 5. TOC thumbnail micro-font check (hard-block ONLY literally microscopic <=3.5 px; otherwise advisory warning)
    subtle_roles = {"chart_axis", "chart_val", "conditions", "scale_bar", "legend"}
    primary_fs: List[float] = []
    subtle_fs: List[float] = []
    for n in svg_nodes:
        fs_v = float(n.get("font_size") or 0.0)
        if fs_v <= 0:
            continue
        is_subtle = (
            n.get("role") in subtle_roles
            or _is_pure_numeric_tick(n.get("text", ""))
            or float(n.get("y", 0.0)) > svg_h * 0.91
        )
        if is_subtle:
            subtle_fs.append(fs_v)
        else:
            primary_fs.append(fs_v)

    all_fs = primary_fs + subtle_fs
    min_font_px = min(all_fs) if all_fs else 0.0
    min_primary_font_px = min(primary_fs) if primary_fs else min_font_px
    toc_w = int(journal.get("toc_preview_width_px", 400))
    effective_toc_min_px = round(min_primary_font_px * (toc_w / svg_w), 2) if svg_w > 0 else 0.0
    effective_print_min_pt = round(min_primary_font_px * (float(journal["print_width_mm"]) / svg_w) * (72.0 / 25.4), 2)

    if svg_nodes and min_font_px <= 3.5:
        hard_blockers.append({
            "code": "TOC_MICRO_FONT_UNREADABLE",
            "message": f"Microscopic font detected ({min_font_px:.1f} px <= 3.5 px floor).",
        })
    elif svg_nodes and (min_font_px < 9.5 or effective_toc_min_px < 3.6):
        warnings.append({
            "code": "TOC_FONT_SMALL",
            "message": f"Compact font size (min {min_font_px:.1f} px, primary {min_primary_font_px:.1f} px -> {effective_toc_min_px:.2f} px at TOC width); consider >= 11 px for optimal TOC legibility.",
        })

    # 6. Bounding-box overlap & canvas clipping (skip rotated text; demote edit/audit-existing & <=60px margin to warnings)
    severe_overlaps: List[Dict[str, Any]] = []
    minor_overlaps: List[Dict[str, Any]] = []
    severe_clips: List[Dict[str, Any]] = []
    minor_clips: List[Dict[str, Any]] = []
    non_rot_boxes = [b for b in text_boxes if not b.get("rotated", False)]
    for i, a in enumerate(non_rot_boxes):
        if a["x"] < -60 or a["y"] < -60 or (a["x"] + a["w"]) > svg_w + 60 or (a["y"] + a["h"]) > svg_h + 60:
            severe_clips.append({"id": a["id"], "text": a["text"][:40], "box": [a["x"], a["y"], a["w"], a["h"]]})
        elif a["x"] < -8 or a["y"] < -8 or (a["x"] + a["w"]) > svg_w + 10 or (a["y"] + a["h"]) > svg_h + 10:
            minor_clips.append({"id": a["id"], "text": a["text"][:40], "box": [a["x"], a["y"], a["w"], a["h"]]})
        for j in range(i + 1, len(non_rot_boxes)):
            b = non_rot_boxes[j]
            ratio = _box_overlap_ratio(a, b)
            if ratio > 0.42:
                severe_overlaps.append({"a": a["id"], "b": b["id"], "overlap_ratio": round(ratio, 3)})
            elif ratio > 0.22:
                minor_overlaps.append({"a": a["id"], "b": b["id"], "overlap_ratio": round(ratio, 3)})
    if (severe_overlaps or severe_clips) and not is_edit_or_existing:
        hard_blockers.append({
            "code": "SEVERE_OVERLAP_OR_CLIPPING",
            "message": f"Severe layout collision/clipping detected: {len(severe_overlaps)} major overlaps, {len(severe_clips)} severe clips (>60 px outside canvas).",
            "details": {"overlaps": severe_overlaps[:6], "clips": severe_clips[:6]},
        })
    elif severe_overlaps or severe_clips or minor_overlaps or minor_clips:
        warnings.append({
            "code": "MINOR_BBOX_PROXIMITY",
            "message": f"Bounding-box proximity/margin notice: {len(severe_overlaps) + len(minor_overlaps)} overlaps, {len(severe_clips) + len(minor_clips)} edge margins.",
        })

    # 7. WCAG contrast & colorblind / grayscale audit (advisory warning — never false-partial on shape badges)
    low_contrast = []
    mod_contrast = []
    for tb in text_boxes:
        fg = tb.get("fg", "#0F172A")
        bg = tb.get("bg", "#FFFFFF")
        if str(fg).startswith("#") and str(bg).startswith("#"):
            cr = wcag_contrast_ratio(fg, bg)
            if cr < 3.0:
                low_contrast.append({"id": tb["id"], "fg": fg, "bg": bg, "ratio": cr})
            elif cr < 4.5 and float(tb.get("font_size", 14)) < 18.0:
                mod_contrast.append({"id": tb["id"], "fg": fg, "bg": bg, "ratio": cr})
    if low_contrast:
        warnings.append({
            "code": "LOW_CONTRAST_ADVISORY",
            "message": f"{len(low_contrast)} text element(s) measured below 3.0:1 contrast (inspect rendered PNG to confirm shape/gradient backing).",
            "details": low_contrast[:5],
        })
    elif mod_contrast:
        warnings.append({
            "code": "MODERATE_CONTRAST",
            "message": f"{len(mod_contrast)} small text element(s) have contrast between 3.0 and 4.5.",
        })

    acc_audit = audit_series_accessibility(
        (manifest or {}).get("series_colors", []),
        (manifest or {}).get("series_styles", []),
    )
    if not acc_audit["grayscale_distinguishable"]:
        warnings.append({"code": "GRAYSCALE_SERIES_SIMILAR", "message": "Data series have close grayscale luminance; verify hatch/dash patterns."})
    if not acc_audit["colorblind_safe"]:
        warnings.append({"code": "COLORBLIND_PAIR_CLOSE", "message": "Data series pair close under simulated Deuteranopia."})

    # 8. Source-bound metric verification: hard-block genuine physical unit contradictions; advisory warning for unmatched numbers
    corpus_parts: List[str] = []
    if source_corpus_path and source_corpus_path.exists():
        corpus_parts.append(source_corpus_path.read_text(encoding="utf-8", errors="replace"))
    if source_dir and source_dir.exists():
        for sp in sorted(source_dir.rglob("*")):
            if not sp.is_file():
                continue
            ext = sp.suffix.lower()
            if ext in (".txt", ".md", ".csv", ".tsv", ".json"):
                corpus_parts.append(sp.read_text(encoding="utf-8", errors="replace"))
            elif ext == ".pdf":
                try:
                    import pymupdf  # type: ignore
                    d = pymupdf.open(str(sp))
                    corpus_parts.append("\n".join(pg.get_text("text") for pg in d))
                    d.close()
                except Exception:
                    try:
                        import pypdf  # type: ignore
                        r = pypdf.PdfReader(str(sp))
                        corpus_parts.append("\n".join((pg.extract_text() or "") for pg in r.pages))
                    except Exception:
                        pass
    corpus_text = "\n".join(corpus_parts)
    unverified_metrics = _verify_metrics_against_corpus(spec_data, svg_nodes, corpus_text)
    unit_contradictions = [u for u in unverified_metrics if str(u.get("reason", "")).startswith("unit_mismatch")]
    other_unverified = [u for u in unverified_metrics if not str(u.get("reason", "")).startswith("unit_mismatch")]
    if unit_contradictions:
        hard_blockers.append({
            "code": "PHYSICAL_UNIT_MISMATCH",
            "message": f"{len(unit_contradictions)} physical unit contradiction(s) against source materials.",
            "details": unit_contradictions[:6],
        })
    if other_unverified:
        warnings.append({
            "code": "UNVERIFIED_METRIC_ADVISORY",
            "message": f"{len(other_unverified)} numeric claim(s) not verbatim in raw source text (e.g. derived mean/CI/count — double-check provenance).",
            "details": other_unverified[:6],
        })

    # 9. Source-preserving edit integrity check
    if svg_diff and float(svg_diff.get("preservation_ratio", 1.0)) < 0.30:
        hard_blockers.append({
            "code": "SOURCE_EDIT_DESTRUCTIVE",
            "message": f"Surgical edit preservation ratio {svg_diff['preservation_ratio']} is below 0.30; untouched layers were lost.",
        })

    # 10. Real Vector PDF & High-DPI PNG Rendering + TOC Thumbnail & Grayscale Previews
    render_info = render_svg_deliverables(
        svg_path=svg_path,
        out_pdf=out_pdf,
        out_png=out_png,
        svg_w=svg_w,
        svg_h=svg_h,
        target_dpi=int(journal.get("target_dpi", 300)),
        exact_pixels=bool(journal.get("exact_pixels", False)),
        disable_renderers=disable_renderers,
    )
    if render_info["backend"] == "renderer_unavailable":
        hard_blockers.append({
            "code": "RENDERER_UNAVAILABLE",
            "message": "No SVG->PDF/PNG rendering backend succeeded (rsvg-convert, inkscape, cairosvg, headless browser, pymupdf unavailable).",
        })
    elif not (render_info["pdf_ok"] and render_info["png_ok"]):
        hard_blockers.append({
            "code": "EXPORT_MISSING",
            "message": f"Renderer '{render_info['backend']}' failed to produce valid PDF ({render_info['pdf_ok']}) or PNG ({render_info['png_ok']}).",
        })
    elif not render_info.get("png_has_phys_dpi", True):
        # Accept high-pixel-width PNGs (>= 1000 px) without pHYs DPI metadata as advisory notice only
        if max(int(render_info.get("png_width_px") or 0), int(render_info.get("png_height_px") or 0)) < 1000:
            warnings.append({
                "code": "PNG_DPI_METADATA_ABSENT",
                "message": f"PNG lacks pHYs DPI metadata and is <1000 px wide ({render_info.get('png_width_px')}x{render_info.get('png_height_px')}).",
            })

    toc_out = out_png.with_name(out_png.stem + "_toc_thumb.png")
    gray_out = out_png.with_name(out_png.stem + "_grayscale.png")
    preview_info = generate_toc_and_grayscale_previews(out_png, toc_out, gray_out, toc_w) if render_info["png_ok"] else {}

    if preview_info.get("non_white_ink_ratio") is not None:
        ink = float(preview_info["non_white_ink_ratio"])
        if ink > 0.72:
            warnings.append({"code": "WHITESPACE_TIGHT", "message": f"Non-white ink coverage is {ink * 100:.1f}%; add breathing whitespace."})
        elif ink < 0.04:
            warnings.append({"code": "WHITESPACE_SPARSE", "message": f"Non-white ink coverage is only {ink * 100:.1f}%; verify render content."})

    # Non-blocking visual craft diagnostics for 2-pass self-critique
    n_zones = max(2, min(4, int((manifest or {}).get("panel_count") or (3 if svg_w >= svg_h * 1.4 else 2))))
    empty_diag = _compute_panel_emptiness(out_png, n_zones=n_zones) if render_info["png_ok"] else {"empty_panel_warning": False, "zone_blank_ratios": []}
    nice_ticks_ok = _check_nice_axis_ticks(svg_nodes)
    untouched_pct = None
    if svg_diff:
        if svg_diff.get("untouched_xml_preservation_pct") is not None:
            untouched_pct = float(svg_diff["untouched_xml_preservation_pct"])
        elif svg_diff.get("preservation_ratio") is not None:
            untouched_pct = round(float(svg_diff["preservation_ratio"]) * 100.0, 2)

    visual_craft_metrics = {
        "empty_panel_warning": empty_diag["empty_panel_warning"],
        "zone_blank_ratios": empty_diag["zone_blank_ratios"],
        "min_font_pt": effective_print_min_pt,
        "min_font_px": round(min_font_px, 2),
        "toc_legibility_ok": bool(preview_info.get("toc_thumb_ok") and effective_toc_min_px >= 3.2),
        "nice_axis_ticks_ok": nice_ticks_ok,
        "text_overlap_pairs": len(severe_overlaps) + len(minor_overlaps),
        "untouched_xml_preservation_pct": untouched_pct,
    }

    metrics = {
        "svg_width_px": svg_w,
        "svg_height_px": svg_h,
        "actual_aspect_ratio": actual_ar,
        "target_aspect_ratio": target_ar,
        "aspect_ratio_deviation_pct": round(ar_dev * 100.0, 2),
        "editable_text_count": len(svg_nodes),
        "named_layer_count": len(layer_ids),
        "named_layers": layer_ids[:20],
        "total_editorial_words": total_words,
        "recommended_word_budget": rec_words,
        "hard_max_words": hard_max_words,
        "max_single_text_block_words": max_single_block,
        "min_font_px": round(min_font_px, 2),
        "toc_preview_width_px": toc_w,
        "effective_toc_min_font_px": effective_toc_min_px,
        "effective_print_min_font_pt": effective_print_min_pt,
        "accessibility": acc_audit,
        "source_metric_audit_ran": bool(corpus_text.strip()),
        "unverified_metric_count": len(unverified_metrics),
        "toc_thumb_path": str(toc_out) if preview_info.get("toc_thumb_ok") else None,
        "grayscale_preview_path": str(gray_out) if preview_info.get("grayscale_ok") else None,
        "preview_metrics": preview_info,
        "visual_craft_metrics": visual_craft_metrics,
    }
    return _finalize_audit(svg_path, out_pdf, out_png, journal, render_info, preview_info, hard_blockers, warnings, metrics)


def _compute_panel_emptiness(png_path: Path, n_zones: int = 3) -> Dict[str, Any]:
    """Non-blocking visual craft diagnostic estimating blankness across horizontal panel zones."""
    out: Dict[str, Any] = {"empty_panel_warning": False, "zone_blank_ratios": []}
    if not png_path.exists():
        return out
    try:
        from PIL import Image, ImageOps  # type: ignore
        with Image.open(png_path) as im:
            gray = ImageOps.grayscale(im.convert("RGB"))
            w, h = gray.size
            # Focus on main panel interior (skip header/footer bands)
            y0, y1 = int(h * 0.16), int(h * 0.88)
            if y1 <= y0 or w < 120:
                return out
            body = gray.crop((int(w * 0.02), y0, int(w * 0.98), y1))
            bw, bh = body.size
            zw = max(1, bw // max(1, n_zones))
            ratios = []
            for zi in range(n_zones):
                crop = body.crop((zi * zw, 0, min(bw, (zi + 1) * zw), bh))
                small = crop.resize((min(120, crop.width), min(120, crop.height)))
                pxs = list(small.getdata())
                # Count near-white / near-canvas background pixels (>= 242 luminance)
                blank = sum(1 for p in pxs if p >= 242) / max(1, len(pxs))
                ratios.append(round(blank, 3))
            out["zone_blank_ratios"] = ratios
            out["empty_panel_warning"] = any(r > 0.72 for r in ratios)
    except Exception:
        pass
    return out


def _check_nice_axis_ticks(svg_nodes: List[Dict[str, Any]]) -> bool:
    """Verify y-axis tick groups use clean rounded intervals (1/2/2.5/5 x 10^k)."""
    groups: Dict[str, List[float]] = {}
    for n in svg_nodes:
        nid = str(n.get("id") or "")
        m = re.match(r"^(.+)_yt_\d+$", nid)
        if m:
            try:
                groups.setdefault(m.group(1), []).append(float(str(n.get("text", "")).strip()))
            except ValueError:
                pass
    if not groups:
        return True
    return all(is_nice_tick_sequence(vals) for vals in groups.values())


def _finalize_audit(
    svg_path: Path,
    out_pdf: Path,
    out_png: Path,
    journal: Dict[str, Any],
    render_info: Optional[Dict[str, Any]],
    preview_info: Optional[Dict[str, Any]],
    hard_blockers: List[Dict[str, Any]],
    warnings: List[Dict[str, Any]],
    metrics: Dict[str, Any],
) -> Dict[str, Any]:
    blocker_codes = [b["code"] for b in hard_blockers if b["code"] in HARD_BLOCKER_CODES]
    passed = len(hard_blockers) == 0
    return {
        "passed": passed,
        "status": "completed" if passed else "partial",
        "hard_blocker_count": len(hard_blockers),
        "warning_count": len(warnings),
        "hard_blocker_codes": blocker_codes,
        "hard_blockers": hard_blockers,
        "warnings": warnings,
        "journal_preset": journal["preset_key"],
        "deliverables": {
            "svg": str(svg_path) if svg_path.exists() else None,
            "pdf": str(out_pdf) if (render_info and render_info.get("pdf_ok")) else None,
            "png": str(out_png) if (render_info and render_info.get("png_ok")) else None,
            "toc_thumb_png": metrics.get("toc_thumb_path"),
            "grayscale_png": metrics.get("grayscale_preview_path"),
        },
        "render": render_info or {"backend": "not_run", "pdf_ok": False, "png_ok": False},
        "visual_craft_metrics": metrics.get("visual_craft_metrics", {}),
        "metrics": metrics,
    }


def write_gold_standard_files(
    audit: Dict[str, Any],
    provenance_map: Optional[Dict[str, Any]],
    svg_diff: Optional[Dict[str, Any]],
    out_json: Path,
    out_md: Path,
) -> None:
    """Emit verifiable figure_gold_standard.json and figure_gold_standard.md."""
    m = audit.get("metrics", {})
    gs = {
        "schema_version": "1.0.0",
        "status": audit["status"],
        "passed_hard_gates": audit["passed"],
        "journal_preset": audit["journal_preset"],
        "editable_source": {
            "svg_path": audit["deliverables"].get("svg"),
            "editable_text_count": m.get("editable_text_count"),
            "named_layer_count": m.get("named_layer_count"),
            "named_layers": m.get("named_layers", []),
        },
        "export_verification": {
            "backend": audit["render"].get("backend"),
            "pdf_verified": audit["render"].get("pdf_ok"),
            "png_verified": audit["render"].get("png_ok"),
            "png_dimensions_px": [audit["render"].get("png_width_px"), audit["render"].get("png_height_px")],
            "target_dpi": audit["render"].get("target_dpi"),
            "toc_thumbnail_verified": bool(audit["deliverables"].get("toc_thumb_png")),
            "grayscale_preview_verified": bool(audit["deliverables"].get("grayscale_png")),
        },
        "visual_grammar_and_legibility": {
            "aspect_ratio_actual": m.get("actual_aspect_ratio"),
            "aspect_ratio_target": m.get("target_aspect_ratio"),
            "editorial_words": m.get("total_editorial_words"),
            "recommended_word_budget": m.get("recommended_word_budget"),
            "min_font_px": m.get("min_font_px"),
            "effective_toc_min_font_px": m.get("effective_toc_min_font_px"),
            "effective_print_min_font_pt": m.get("effective_print_min_font_pt"),
            "accessibility": m.get("accessibility"),
        },
        "source_provenance": {
            "source_metric_audit_ran": m.get("source_metric_audit_ran"),
            "unverified_metric_count": m.get("unverified_metric_count"),
            "sources": (provenance_map or {}).get("sources", []),
            "uncertainty": (provenance_map or {}).get("uncertainty", []),
            "element_provenance_count": len((provenance_map or {}).get("elements", [])),
        },
        "edit_preservation": svg_diff,
        "hard_blockers": audit["hard_blockers"],
        "warnings": audit["warnings"],
    }
    write_json(out_json, gs)

    lines = [
        "# Graphical Abstract Gold Standard Verification Record",
        "",
        f"- **Status**: `{gs['status']}` (Hard Blockers: `{audit['hard_blocker_count']}`, Advisory Warnings: `{audit['warning_count']}`)",
        f"- **Journal Preset**: `{gs['journal_preset']}`",
        f"- **Renderer Backend**: `{gs['export_verification']['backend']}` (PDF: `{gs['export_verification']['pdf_verified']}`, PNG: `{gs['export_verification']['png_verified']}` @ `{gs['export_verification']['target_dpi']} DPI`)",
        f"- **Editable Source**: `{gs['editable_source']['editable_text_count']}` live `<text>` elements across `{gs['editable_source']['named_layer_count']}` named `<g>` layers",
        f"- **Visual Economy**: `{m.get('total_editorial_words')}` editorial words (recommended `<= {m.get('recommended_word_budget')}`, hard ceiling `{m.get('hard_max_words')}`)",
        f"- **TOC Legibility**: min canvas font `{m.get('min_font_px')} px` -> `{m.get('effective_toc_min_font_px')} px` at `{m.get('toc_preview_width_px')} px` TOC preview",
        "",
        "## Hard Gate Checks",
    ]
    if audit["hard_blockers"]:
        for b in audit["hard_blockers"]:
            lines.append(f"- [FAIL] `{b['code']}`: {b['message']}")
    else:
        lines.append("- [PASS] All hard quality, editability, aspect-ratio, TOC-legibility, contrast, and export gates passed.")

    lines.extend(["", "## Advisory Notes"])
    if audit["warnings"]:
        for w in audit["warnings"]:
            lines.append(f"- [WARN] `{w['code']}`: {w['message']}")
    else:
        lines.append("- None.")

    if svg_diff:
        lines.extend([
            "",
            "## Source-Preserving Edit Diff",
            f"- Preserved IDs: `{svg_diff.get('preserved_id_count')}/{svg_diff.get('original_id_count')}` (`{float(svg_diff.get('preservation_ratio', 0)) * 100:.1f}%`)",
            f"- Word Count Delta: `{svg_diff.get('word_count_before')} -> {svg_diff.get('word_count_after')}`",
            f"- ViewBox: `{svg_diff.get('viewbox_before')} -> {svg_diff.get('viewbox_after')}`",
        ])

    lines.extend(["", "## Sources & Uncertainty"])
    for s in (provenance_map or {}).get("sources", []):
        lines.append(f"- `{s.get('id', 'S')}` ({s.get('file', '')} {s.get('location', '')}): {s.get('claim', '')}")
    for u in (provenance_map or {}).get("uncertainty", []):
        lines.append(f"- Uncertainty: {u}")

    write_text_lf(out_md, "\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="Render SVG to PDF/PNG + TOC preview and run programmatic QA audit.")
    parser.add_argument("--svg", required=True, help="Input SVG file.")
    parser.add_argument("--out-pdf", required=True, help="Output PDF path.")
    parser.add_argument("--out-png", required=True, help="Output high-DPI PNG path.")
    parser.add_argument("--out-audit", required=True, help="Output audit_report.json path.")
    parser.add_argument("--out-gold-json", default=None, help="Output figure_gold_standard.json path.")
    parser.add_argument("--out-gold-md", default=None, help="Output figure_gold_standard.md path.")
    parser.add_argument("--preset", default=None, help="Target journal preset name.")
    parser.add_argument("--mode", choices=["create", "edit", "audit-existing"], default="create", help="Audit mode (edit/audit-existing relaxes non-fatal aesthetic checks to warnings).")
    parser.add_argument("--manifest", default=None, help="Optional layout_manifest.json from build_ga_svg.py.")
    parser.add_argument("--spec", default=None, help="Optional ga_spec.json.")
    parser.add_argument("--provenance", default=None, help="Optional provenance_map.json.")
    parser.add_argument("--svg-diff", default=None, help="Optional svg_diff.json from edit_ga_svg.py.")
    parser.add_argument("--source-corpus", default=None, help="Optional text file with extracted source text for metric verification.")
    parser.add_argument("--source-dir", default=None, help="Optional directory of original input files for metric verification.")
    parser.add_argument("--disable-renderers", action="store_true", help="Simulate unavailable renderers (for honest fallback tests).")
    args = parser.parse_args()

    audit = audit_graphical_abstract(
        svg_path=Path(args.svg),
        out_pdf=Path(args.out_pdf),
        out_png=Path(args.out_png),
        target_preset=args.preset,
        manifest_path=Path(args.manifest) if args.manifest else None,
        spec_path=Path(args.spec) if args.spec else None,
        svg_diff_path=Path(args.svg_diff) if args.svg_diff else None,
        source_corpus_path=Path(args.source_corpus) if args.source_corpus else None,
        source_dir=Path(args.source_dir) if args.source_dir else None,
        disable_renderers=args.disable_renderers,
        audit_mode=args.mode,
        explicit_preset_requested=bool(args.preset and str(args.preset).lower() != "custom"),
    )
    write_json(Path(args.out_audit), audit)

    prov = read_json(Path(args.provenance)) if (args.provenance and Path(args.provenance).exists()) else None
    diff = read_json(Path(args.svg_diff)) if (args.svg_diff and Path(args.svg_diff).exists()) else None
    if args.out_gold_json and args.out_gold_md:
        write_gold_standard_files(audit, prov, diff, Path(args.out_gold_json), Path(args.out_gold_md))

    print(
        f"[AUDIT] status={audit['status']} blockers={audit['hard_blocker_count']} warnings={audit['warning_count']} "
        f"backend={audit['render'].get('backend')} words={audit['metrics'].get('total_editorial_words')} "
        f"toc_min_font={audit['metrics'].get('effective_toc_min_font_px')}px"
    )
    for b in audit["hard_blockers"]:
        print(f"[BLOCKER] {b['code']}: {b['message']}")
    for w in audit["warnings"]:
        print(f"[WARN] {w['code']}: {w['message']}")
    return 0 if audit["hard_blocker_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
