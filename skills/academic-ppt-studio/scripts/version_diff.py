#!/usr/bin/env python3
"""Version History Manager, Slide-by-Slide Structural Diff & Rollback Engine.

Provides full auditability for multi-round academic PPT iteration (ppt-6ad93034):
  - snapshot : Save immutable .pptx snapshot + OOXML part SHA-256 fingerprints
  - diff     : Slide-ID-aligned structural diff (masters, themes, layouts, titles,
               body text, tables, native charts, pictures, speaker notes, numbers)
               plus unintended collateral-damage detection -> deck_diff.json & .md
  - rollback : Byte-verified restore to any prior snapshot while keeping audit trail
  - status   : Print version timeline & designated delivery version
"""

from __future__ import annotations

import argparse
import difflib
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (
    extract_numeric_claims,
    fingerprint_pptx_parts,
    load_json,
    load_presentation_safe,
    save_json,
    save_text,
    sha256_bytes,
    sha256_file,
    utc_now_iso,
)

EMU_PER_IN = 914400.0


def _extract_slide_snapshot(pptx_path: Path) -> Dict[str, Any]:
    """Extract normalized per-slide semantic snapshot keyed by persistent OOXML slide_id."""
    from pptx.enum.shapes import MSO_SHAPE_TYPE  # type: ignore

    prs = load_presentation_safe(pptx_path)
    slides: List[Dict[str, Any]] = []
    for idx, slide in enumerate(prs.slides, start=1):
        title = ""
        if slide.shapes.title and slide.shapes.title.has_text_frame:
            title = slide.shapes.title.text.strip()
        texts: List[str] = []
        tables: List[List[List[str]]] = []
        charts: List[Dict[str, Any]] = []
        pictures: List[Dict[str, Any]] = []
        shape_sigs: List[str] = []

        for shp in slide.shapes:
            b = (
                round(shp.left / EMU_PER_IN, 2),
                round(shp.top / EMU_PER_IN, 2),
                round(shp.width / EMU_PER_IN, 2),
                round(shp.height / EMU_PER_IN, 2),
            )
            if shp.has_text_frame:
                t = shp.text_frame.text.strip()
                if t:
                    texts.append(t)
                shape_sigs.append(f"TXT:{shp.shape_id}:{b}:{t}")
            if shp.has_table:
                tbl_rows = [[c.text.strip() for c in r.cells] for r in shp.table.rows]
                tables.append(tbl_rows)
                shape_sigs.append(f"TBL:{shp.shape_id}:{b}:{tbl_rows}")
            if shp.has_chart:
                try:
                    ch = shp.chart
                    sr_list = [{"name": sr.name, "values": [round(float(v), 6) if v is not None else None for v in sr.values]} for sr in ch.series]
                    charts.append({"chart_type": str(ch.chart_type).split(".")[-1].split(" ")[0], "series": sr_list})
                    shape_sigs.append(f"CHT:{shp.shape_id}:{b}:{sr_list}")
                except Exception:
                    charts.append({"chart_type": "UNKNOWN", "series": []})
            if shp.shape_type == MSO_SHAPE_TYPE.PICTURE:
                try:
                    blob_hash = sha256_bytes(shp.image.blob)[:16]
                except Exception:
                    blob_hash = "unknown"
                pictures.append({"shape_id": shp.shape_id, "bounds_in": list(b), "blob_sha16": blob_hash})
                shape_sigs.append(f"PIC:{shp.shape_id}:{b}:{blob_hash}")

        notes = ""
        try:
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
        except Exception:
            pass

        if not title and texts:
            title = texts[0].splitlines()[0][:120]

        semantic_sig = sha256_bytes(("\n".join(shape_sigs) + "\nNOTES:" + notes).encode("utf-8"))[:24]
        full_text = "\n".join(texts)
        slides.append(
            {
                "slide_number": idx,
                "slide_id": slide.slide_id,
                "layout_name": slide.slide_layout.name if slide.slide_layout else None,
                "title": title,
                "texts": texts,
                "full_text": full_text,
                "tables": tables,
                "charts": charts,
                "pictures": pictures,
                "notes": notes,
                "numeric_tokens": sorted({c["raw"] for c in extract_numeric_claims(full_text)}),
                "semantic_hash": semantic_sig,
            }
        )

    return {
        "path": str(pptx_path),
        "slide_width_in": round(prs.slide_width / EMU_PER_IN, 3),
        "slide_height_in": round(prs.slide_height / EMU_PER_IN, 3),
        "slide_count": len(slides),
        "slides": slides,
        "ooxml_fingerprints": fingerprint_pptx_parts(pptx_path),
    }


def _diff_tables(before_tables: Sequence[List[List[str]]], after_tables: Sequence[List[List[str]]]) -> List[Dict[str, Any]]:
    diffs: List[Dict[str, Any]] = []
    max_t = max(len(before_tables), len(after_tables))
    for ti in range(max_t):
        bt = before_tables[ti] if ti < len(before_tables) else []
        at = after_tables[ti] if ti < len(after_tables) else []
        max_r = max(len(bt), len(at))
        for r in range(max_r):
            br = bt[r] if r < len(bt) else []
            ar = at[r] if r < len(at) else []
            max_c = max(len(br), len(ar))
            for c in range(max_c):
                bv = br[c] if c < len(br) else ""
                av = ar[c] if c < len(ar) else ""
                if bv != av:
                    diffs.append({"table_index": ti, "row": r, "col": c, "before": bv, "after": av})
    return diffs


def compute_deck_diff(
    before_path: Path,
    after_path: Path,
    intended_slide_ids: Optional[Set[int]] = None,
) -> Tuple[Dict[str, Any], str]:
    """Compute structural & semantic diff between two .pptx decks and render Markdown report."""
    b_snap = _extract_slide_snapshot(before_path)
    a_snap = _extract_slide_snapshot(after_path)

    bfp = b_snap["ooxml_fingerprints"]
    afp = a_snap["ooxml_fingerprints"]
    b_sem = bfp.get("semantics") or {}
    a_sem = afp.get("semantics") or {}

    master_c14n_exact = bool(bfp["masters"]) and (bfp["masters"] == afp["masters"])
    # Check every original baseline theme part is preserved intact (python-pptx legitimately creates an auxiliary
    # ppt/theme/theme2.xml for notesMaster1.xml when speaker notes are added to a deck that originally had none).
    theme_c14n_exact = bool(bfp["themes"]) and all(afp["themes"].get(k) == v for k, v in bfp["themes"].items())
    layouts_c14n_exact = bool(bfp["layouts"]) and (bfp["layouts"] == afp["layouts"])

    master_sem_ok = (
        bool(b_sem)
        and b_sem.get("master_count") == a_sem.get("master_count")
        and b_sem.get("layout_names") == a_sem.get("layout_names")
    )
    b_t_colors = b_sem.get("theme_color_schemes") or {}
    a_t_colors = a_sem.get("theme_color_schemes") or {}
    b_t_fonts = b_sem.get("theme_font_schemes") or {}
    a_t_fonts = a_sem.get("theme_font_schemes") or {}
    theme_sem_ok = (
        bool(b_t_colors)
        and int(a_sem.get("theme_count") or 0) >= int(b_sem.get("theme_count") or 0)
        and all(a_t_colors.get(k) == v for k, v in b_t_colors.items())
        and all(a_t_fonts.get(k) == v for k, v in b_t_fonts.items())
    )
    layouts_sem_ok = bool(b_sem) and b_sem.get("layout_names") == a_sem.get("layout_names")

    master_preserved = master_c14n_exact or master_sem_ok
    theme_preserved = theme_c14n_exact or theme_sem_ok
    layouts_preserved = layouts_c14n_exact or layouts_sem_ok
    size_preserved = (
        b_snap["slide_width_in"] == a_snap["slide_width_in"]
        and b_snap["slide_height_in"] == a_snap["slide_height_in"]
    )

    b_by_id = {s["slide_id"]: s for s in b_snap["slides"]}
    a_by_id = {s["slide_id"]: s for s in a_snap["slides"]}

    slide_diffs: List[Dict[str, Any]] = []
    counts = {"unchanged": 0, "modified": 0, "reordered_unchanged": 0, "reordered_and_modified": 0, "added": 0, "removed": 0}
    unintended_mods: List[Dict[str, Any]] = []

    # Check all slides in 'after'
    for a_sl in a_snap["slides"]:
        sid = a_sl["slide_id"]
        if sid not in b_by_id:
            counts["added"] += 1
            slide_diffs.append(
                {
                    "slide_id": sid,
                    "before_slide_number": None,
                    "after_slide_number": a_sl["slide_number"],
                    "status": "added",
                    "title_after": a_sl["title"],
                    "changes": ["New slide inserted"],
                }
            )
            continue

        b_sl = b_by_id[sid]
        pos_changed = b_sl["slide_number"] != a_sl["slide_number"]
        content_changed = b_sl["semantic_hash"] != a_sl["semantic_hash"]

        if not content_changed:
            st = "reordered_unchanged" if pos_changed else "unchanged"
            counts[st] += 1
            slide_diffs.append(
                {
                    "slide_id": sid,
                    "before_slide_number": b_sl["slide_number"],
                    "after_slide_number": a_sl["slide_number"],
                    "status": st,
                    "title_before": b_sl["title"],
                    "title_after": a_sl["title"],
                    "semantic_hash": a_sl["semantic_hash"],
                    "changes": [],
                }
            )
            continue

        st = "reordered_and_modified" if pos_changed else "modified"
        counts[st] += 1

        changes_summary: List[str] = []
        title_diff = None
        if b_sl["title"] != a_sl["title"]:
            title_diff = {"before": b_sl["title"], "after": a_sl["title"]}
            changes_summary.append("title")

        text_diff_lines = list(
            difflib.unified_diff(
                b_sl["full_text"].splitlines(),
                a_sl["full_text"].splitlines(),
                fromfile=f"before_slide_{b_sl['slide_number']}",
                tofile=f"after_slide_{a_sl['slide_number']}",
                lineterm="",
                n=1,
            )
        )
        if text_diff_lines:
            changes_summary.append("text")

        table_diffs = _diff_tables(b_sl["tables"], a_sl["tables"])
        if table_diffs:
            changes_summary.append(f"table({len(table_diffs)} cells)")

        chart_changed = b_sl["charts"] != a_sl["charts"]
        if chart_changed:
            changes_summary.append("chart")

        pic_changed = b_sl["pictures"] != a_sl["pictures"]
        if pic_changed:
            changes_summary.append("picture")

        notes_changed = b_sl["notes"] != a_sl["notes"]
        if notes_changed:
            changes_summary.append("speaker_notes")

        removed_nums = sorted(set(b_sl["numeric_tokens"]) - set(a_sl["numeric_tokens"]))
        added_nums = sorted(set(a_sl["numeric_tokens"]) - set(b_sl["numeric_tokens"]))

        entry: Dict[str, Any] = {
            "slide_id": sid,
            "before_slide_number": b_sl["slide_number"],
            "after_slide_number": a_sl["slide_number"],
            "status": st,
            "title_before": b_sl["title"],
            "title_after": a_sl["title"],
            "changes": changes_summary,
            "title_diff": title_diff,
            "text_diff_lines": text_diff_lines[:40],
            "table_cell_diffs": table_diffs[:30],
            "chart_diff": {"before": b_sl["charts"], "after": a_sl["charts"]} if chart_changed else None,
            "picture_diff": {
                "before_count": len(b_sl["pictures"]),
                "after_count": len(a_sl["pictures"]),
                "changed": pic_changed,
            } if pic_changed else None,
            "notes_diff": {
                "before_preview": b_sl["notes"][:220],
                "after_preview": a_sl["notes"][:220],
            } if notes_changed else None,
            "numeric_changes": {"removed": removed_nums, "added": added_nums},
        }
        slide_diffs.append(entry)

        if intended_slide_ids is not None and sid not in intended_slide_ids:
            unintended_mods.append(
                {
                    "slide_id": sid,
                    "after_slide_number": a_sl["slide_number"],
                    "title": a_sl["title"],
                    "changes": changes_summary,
                }
            )

    # Check removed slides
    for b_sl in b_snap["slides"]:
        if b_sl["slide_id"] not in a_by_id:
            counts["removed"] += 1
            slide_diffs.append(
                {
                    "slide_id": b_sl["slide_id"],
                    "before_slide_number": b_sl["slide_number"],
                    "after_slide_number": None,
                    "status": "removed",
                    "title_before": b_sl["title"],
                    "changes": ["Slide deleted"],
                }
            )

    collateral_damage = (not master_preserved) or (not theme_preserved) or bool(unintended_mods)

    # Quantify untouched baseline slide preservation percentage (100.0% when 0 unintended modifications)
    if intended_slide_ids is not None:
        expected_untouched = [s for s in b_snap["slides"] if s["slide_id"] not in intended_slide_ids and s["slide_id"] in a_by_id]
        preserved_untouched = sum(
            1 for s in expected_untouched if a_by_id[s["slide_id"]]["semantic_hash"] == s["semantic_hash"]
        )
        untouched_expected = len(expected_untouched)
        untouched_pct = round(100.0 * preserved_untouched / untouched_expected, 2) if untouched_expected > 0 else 100.0
    else:
        preserved_untouched = counts["unchanged"] + counts["reordered_unchanged"]
        untouched_expected = preserved_untouched + len(unintended_mods)
        untouched_pct = 100.0 if not unintended_mods else round(100.0 * preserved_untouched / max(1, untouched_expected), 2)

    diff_obj: Dict[str, Any] = {
        "generated_at": utc_now_iso(),
        "before_pptx": str(before_path),
        "after_pptx": str(after_path),
        "before_sha256": bfp["file_sha256"],
        "after_sha256": afp["file_sha256"],
        "before_slide_count": b_snap["slide_count"],
        "after_slide_count": a_snap["slide_count"],
        "integrity": {
            "slide_size_preserved": size_preserved,
            "master_preserved": master_preserved,
            "theme_preserved": theme_preserved,
            "layouts_preserved": layouts_preserved,
            "canonical_xml_exact": {
                "masters": master_c14n_exact,
                "themes": theme_c14n_exact,
                "layouts": layouts_c14n_exact,
            },
            "semantic_parity": {
                "masters": master_sem_ok,
                "themes": theme_sem_ok,
                "layouts": layouts_sem_ok,
            },
            "untouched_slides_preserved": preserved_untouched,
            "untouched_slides_expected": untouched_expected,
            "untouched_slides_preserved_pct": untouched_pct,
            "collateral_damage": collateral_damage,
            "unintended_slide_modifications": unintended_mods,
        },
        "summary_counts": counts,
        "slides": slide_diffs,
    }

    # Build Markdown diff report
    md: List[str] = [
        "# Slide-by-Slide Deck Diff Report",
        "",
        f"- **Before**: `{before_path.name}` ({b_snap['slide_count']} slides, SHA-256 `{str(bfp['file_sha256'])[:12]}`)",
        f"- **After**: `{after_path.name}` ({a_snap['slide_count']} slides, SHA-256 `{str(afp['file_sha256'])[:12]}`)",
        f"- **Template / Master Integrity**: Slide Size={'PASS' if size_preserved else 'FAIL'} | "
        f"Master XML={'PASS' if master_preserved else 'CHANGED'} | "
        f"Theme XML={'PASS' if theme_preserved else 'CHANGED'} | "
        f"Layouts XML={'PASS' if layouts_preserved else 'CHANGED'}",
        f"- **Collateral Damage**: {'NONE (clean surgical edit)' if not collateral_damage else 'DETECTED — inspect unintended changes'}",
        f"- **Summary**: unchanged={counts['unchanged']}, modified={counts['modified']}, "
        f"reordered_unchanged={counts['reordered_unchanged']}, reordered_and_modified={counts['reordered_and_modified']}, "
        f"added={counts['added']}, removed={counts['removed']}",
        "",
        "| Before # | After # | Status | Title | Changed Elements |",
        "|---:|---:|---|---|---|",
    ]
    for sd in slide_diffs:
        bn = sd["before_slide_number"] if sd["before_slide_number"] is not None else "—"
        an = sd["after_slide_number"] if sd["after_slide_number"] is not None else "—"
        title_show = (sd.get("title_after") or sd.get("title_before") or "").replace("|", "\\|")
        ch_str = ", ".join(sd.get("changes", [])) or "—"
        md.append(f"| {bn} | {an} | `{sd['status']}` | {title_show} | {ch_str} |")

    md.append("")
    md.append("## Detailed Slide Changes")
    any_det = False
    for sd in slide_diffs:
        if sd["status"] in ("unchanged", "reordered_unchanged"):
            continue
        any_det = True
        md.append(f"### Slide {sd.get('after_slide_number') or sd.get('before_slide_number')} (`{sd['status']}`)")
        if sd.get("title_diff"):
            md.append(f"- **Title**: `{sd['title_diff']['before']}` -> `{sd['title_diff']['after']}`")
        if sd.get("numeric_changes") and (sd["numeric_changes"]["removed"] or sd["numeric_changes"]["added"]):
            md.append(
                f"- **Numeric/Unit Deltas**: removed `{sd['numeric_changes']['removed']}` | "
                f"added `{sd['numeric_changes']['added']}`"
            )
        if sd.get("table_cell_diffs"):
            md.append("- **Table Cell Changes**:")
            for td in sd["table_cell_diffs"][:10]:
                md.append(f"  - Table {td['table_index']} ({td['row']},{td['col']}): `{td['before']}` -> `{td['after']}`")
        if sd.get("chart_diff"):
            md.append("- **Native Chart Data Updated**: series data updated in-place.")
        if sd.get("picture_diff"):
            md.append(
                f"- **Pictures**: count {sd['picture_diff']['before_count']} -> {sd['picture_diff']['after_count']}"
            )
        if sd.get("notes_diff"):
            md.append("- **Speaker Notes**: updated.")
        if sd.get("text_diff_lines"):
            md.append("```diff")
            md.extend(sd["text_diff_lines"][:20])
            md.append("```")
        md.append("")
    if not any_det:
        md.append("_No slide content differences detected._\n")

    return (diff_obj, "\n".join(md) + "\n")


def _load_history(store_dir: Path) -> Dict[str, Any]:
    hist_path = store_dir / "version_history.json"
    if hist_path.exists():
        return load_json(hist_path)
    return {
        "created_at": utc_now_iso(),
        "updated_at": utc_now_iso(),
        "delivery_version": None,
        "versions": [],
        "events": [],
    }


def _save_history(store_dir: Path, hist: Dict[str, Any], export_path: Optional[Path] = None) -> None:
    hist["updated_at"] = utc_now_iso()
    save_json(store_dir / "version_history.json", hist)
    if export_path:
        save_json(export_path, hist)


def cmd_snapshot(args: argparse.Namespace) -> int:
    store_dir = Path(args.store)
    snap_dir = store_dir / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    src = Path(args.pptx)
    if not src.exists():
        print(f"[version_diff] ERROR: PPTX not found: {src}", file=sys.stderr)
        return 2

    hist = _load_history(store_dir)
    vid = args.version_id or f"v{len(hist['versions'])}"
    dst = snap_dir / f"{vid}.pptx"
    shutil.copy2(src, dst)

    fp = fingerprint_pptx_parts(dst)
    slide_count = len(load_presentation_safe(dst).slides)

    changes_summary: List[Dict[str, Any]] = []
    if args.manifest and Path(args.manifest).exists():
        man = load_json(args.manifest)
        changes_summary = man.get("change_records", [])

    rec = {
        "version_id": vid,
        "timestamp": utc_now_iso(),
        "label": args.label or vid,
        "rationale": args.rationale or "",
        "source_path": str(src),
        "snapshot_path": str(dst),
        "sha256": fp["file_sha256"],
        "slide_count": slide_count,
        "master_hashes": fp["masters"],
        "theme_hashes": fp["themes"],
        "change_records_count": len(changes_summary),
        "change_records": changes_summary,
    }
    # Replace if same version_id re-recorded, otherwise append
    hist["versions"] = [v for v in hist["versions"] if v.get("version_id") != vid]
    hist["versions"].append(rec)
    hist["events"].append({"type": "snapshot", "version_id": vid, "timestamp": rec["timestamp"], "rationale": rec["rationale"]})
    if args.mark_delivery or hist.get("delivery_version") is None:
        hist["delivery_version"] = vid

    _save_history(store_dir, hist, Path(args.export_history) if args.export_history else None)
    print(f"[version_diff] snapshot saved: {vid} | slides={slide_count} | sha256={str(fp['file_sha256'])[:12]} | delivery={hist['delivery_version']}")
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    before_p: Optional[Path] = Path(args.before) if args.before else None
    after_p: Optional[Path] = Path(args.after) if args.after else None

    if args.store and (args.from_version or args.to_version):
        hist = _load_history(Path(args.store))
        vmap = {v["version_id"]: Path(v["snapshot_path"]) for v in hist.get("versions", [])}
        if args.from_version:
            before_p = vmap.get(args.from_version)
        if args.to_version:
            after_p = vmap.get(args.to_version)

    if not before_p or not before_p.exists() or not after_p or not after_p.exists():
        print(f"[version_diff] ERROR: Valid before ({before_p}) and after ({after_p}) PPTX paths required.", file=sys.stderr)
        return 2

    intended_ids: Optional[Set[int]] = None
    if args.build_manifest and Path(args.build_manifest).exists():
        man = load_json(args.build_manifest)
        if isinstance(man.get("intended_modified_slide_ids"), list):
            intended_ids = {int(x) for x in man["intended_modified_slide_ids"]}

    diff_obj, md_str = compute_deck_diff(before_p, after_p, intended_slide_ids=intended_ids)
    if args.out_json:
        save_json(args.out_json, diff_obj)
    if args.out_md:
        save_text(args.out_md, md_str)

    integ = diff_obj["integrity"]
    c = diff_obj["summary_counts"]
    print(
        f"[version_diff] diff {before_p.name} -> {after_p.name} | "
        f"unchanged={c['unchanged']} modified={c['modified']} added={c['added']} removed={c['removed']} | "
        f"master_ok={integ['master_preserved']} theme_ok={integ['theme_preserved']} collateral_damage={integ['collateral_damage']}"
    )
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    store_dir = Path(args.store)
    hist = _load_history(store_dir)
    target = next((v for v in hist.get("versions", []) if v.get("version_id") == args.to_version), None)
    if not target:
        print(f"[version_diff] ERROR: Version '{args.to_version}' not found in {store_dir}", file=sys.stderr)
        return 2
    snap_p = Path(target["snapshot_path"])
    if not snap_p.exists():
        print(f"[version_diff] ERROR: Snapshot file missing: {snap_p}", file=sys.stderr)
        return 2

    out_p = Path(args.out_pptx)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(snap_p, out_p)
    restored_sha = sha256_file(out_p)
    verified = restored_sha == target.get("sha256")

    hist["delivery_version"] = args.to_version
    hist["events"].append(
        {
            "type": "rollback",
            "to_version": args.to_version,
            "restored_to": str(out_p),
            "sha256_verified": verified,
            "timestamp": utc_now_iso(),
            "reason": args.reason or "Manual rollback to verified snapshot",
        }
    )
    _save_history(store_dir, hist, Path(args.export_history) if args.export_history else None)
    print(f"[version_diff] rolled back to {args.to_version} -> {out_p} | sha256_verified={verified}")
    return 0 if verified else 1


def cmd_status(args: argparse.Namespace) -> int:
    hist = _load_history(Path(args.store))
    print(f"[version_diff] delivery_version={hist.get('delivery_version')} | total_versions={len(hist.get('versions', []))}")
    for v in hist.get("versions", []):
        mark = "*" if v.get("version_id") == hist.get("delivery_version") else " "
        print(
            f"  {mark} {v['version_id']} | slides={v.get('slide_count')} | "
            f"sha256={str(v.get('sha256'))[:12]} | changes={v.get('change_records_count', 0)} | {v.get('label', '')}"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Version snapshot, slide-by-slide diff, and rollback for .pptx decks.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_snap = sub.add_parser("snapshot", help="Record an immutable .pptx version snapshot.")
    p_snap.add_argument("--store", required=True, help="Version store directory (e.g. /app/work/versions).")
    p_snap.add_argument("--pptx", required=True, help="Path to .pptx to snapshot.")
    p_snap.add_argument("--version-id", default=None, help="Version ID (e.g. v0_baseline, v1_draft, v2_final).")
    p_snap.add_argument("--label", default="", help="Short human label.")
    p_snap.add_argument("--rationale", default="", help="Why this version was created.")
    p_snap.add_argument("--manifest", default=None, help="Optional build_manifest.json to embed change_records.")
    p_snap.add_argument("--mark-delivery", action="store_true", help="Mark this snapshot as the current delivery version.")
    p_snap.add_argument("--export-history", default=None, help="Optional path to also export version_history.json (e.g. /app/output/version_history.json).")

    p_diff = sub.add_parser("diff", help="Compute slide-by-slide & master/theme diff between two .pptx files.")
    p_diff.add_argument("--before", default=None, help="Before .pptx path.")
    p_diff.add_argument("--after", default=None, help="After .pptx path.")
    p_diff.add_argument("--store", default=None, help="Optional version store directory (for --from-version / --to-version).")
    p_diff.add_argument("--from-version", default=None, help="Before version_id in --store.")
    p_diff.add_argument("--to-version", default=None, help="After version_id in --store.")
    p_diff.add_argument("--build-manifest", default=None, help="Optional build_manifest.json to check unintended collateral edits.")
    p_diff.add_argument("--out-json", default=None, help="Output path for deck_diff.json.")
    p_diff.add_argument("--out-md", default=None, help="Output path for deck_diff.md.")

    p_rb = sub.add_parser("rollback", help="Restore a prior verified snapshot cleanly.")
    p_rb.add_argument("--store", required=True, help="Version store directory.")
    p_rb.add_argument("--to-version", required=True, help="Target version_id to restore.")
    p_rb.add_argument("--out-pptx", required=True, help="Destination .pptx path.")
    p_rb.add_argument("--reason", default="", help="Why rollback was performed.")
    p_rb.add_argument("--export-history", default=None, help="Optional path to export updated version_history.json.")

    p_st = sub.add_parser("status", help="List version snapshots and delivery version.")
    p_st.add_argument("--store", required=True, help="Version store directory.")

    args = parser.parse_args()
    if args.cmd == "snapshot":
        return cmd_snapshot(args)
    if args.cmd == "diff":
        return cmd_diff(args)
    if args.cmd == "rollback":
        return cmd_rollback(args)
    if args.cmd == "status":
        return cmd_status(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
