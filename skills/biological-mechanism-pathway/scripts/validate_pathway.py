#!/usr/bin/env python3
"""Pre-compile biological, topological, nomenclature, and provenance validator.

Validates a pathway_spec.json (in either 'create' or 'edit' mode) before SVG
generation, strictly separating HARD_BLOCKER_CODES from advisory warnings so
Harbor runs never self-sabotage on minor stylistic advisories while always
catching genuine biological errors (reversed polarity, misplaced compartments,
hallucinated entities/PTMs, broken legend/data-encoding bindings).
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from common_utils import (  # noqa: E402
    ENTITY_TYPES,
    INTERACTION_SPECS,
    PLACEHOLDER_RE,
    canonicalize_bio_text,
    format_species_gene_protein_advisory,
    infer_quote_polarity,
    load_json,
    lookup_canonical_synonym,
    normalize_pathway_spec,
    save_json,
    text_contains_ptm_site,
    text_contains_symbol,
)


HARD_BLOCKER_CODES: Set[str] = {
    "empty_pathway",
    "missing_starting_svg",
    "leftover_placeholder_prompt",
    "dangling_edge_reference",
    "edge_polarity_contradiction",
    "unverified_hypothesized_as_solid",
    "missing_legend_entry",
    "data_encoding_mismatch",
    "invalid_edit_operation",
}

HIGH_PRIORITY_WARNING_CODES: Set[str] = {
    "compartment_violation",
    "unverified_entity_or_ptm",
    "unverified_data_value",
}


def _number_in_corpus(corpus: str, val: Any) -> bool:
    if not corpus:
        return True
    norm_corpus = canonicalize_bio_text(corpus)
    norm_val_str = canonicalize_bio_text(str(val or "")).strip()
    if not norm_val_str:
        return True
    # Direct normalized string+unit match (e.g. "10 uM" <-> "10 μM", "5 ug/mL" <-> "5 μg/mL", "37 degC" <-> "37 °C")
    if re.search(rf"(?<![A-Za-z0-9]){re.escape(norm_val_str)}(?![A-Za-z0-9])", norm_corpus, flags=re.IGNORECASE):
        return True
    # Extract leading numeric value (also works for unit-suffixed strings like "5 nM", "10 uM")
    try:
        fv = float(norm_val_str)
    except (TypeError, ValueError):
        m_num = re.search(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", norm_val_str)
        if not m_num:
            return True
        fv = float(m_num.group(0))
    # Try exact formatting variants: 2.4, 2.40, +2.4, -1.8, 0.001, 1e-3
    s_clean = f"{fv:g}"
    candidates = {
        norm_val_str,
        s_clean,
        f"{fv:.1f}",
        f"{fv:.2f}",
        f"{fv:.3f}",
        f"{abs(fv):g}",
        f"{abs(fv):.1f}",
        f"{abs(fv):.2f}",
    }
    for cand in candidates:
        if not cand:
            continue
        if re.search(rf"(?<![0-9]){re.escape(cand)}(?![0-9])", norm_corpus):
            return True
    # Also handle scientific notation p-values like 1.2e-4 vs 0.00012
    for m in re.finditer(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?", norm_corpus):
        try:
            cval = float(m.group(0))
            if abs(cval - fv) <= max(1e-6, abs(fv) * 0.01):
                return True
        except ValueError:
            continue
    return False


def validate_spec(
    raw_spec: Dict[str, Any],
    corpus: str = "",
) -> Dict[str, Any]:
    """Validate a normalized pathway_spec against biological and provenance rules."""
    spec = normalize_pathway_spec(raw_spec)
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    def add_err(code: str, message: str, target: str = "") -> None:
        errors.append({"code": code, "severity": "error", "hard_blocker": code in HARD_BLOCKER_CODES, "target": target, "message": message})

    def add_warn(code: str, message: str, target: str = "", priority: str = "normal") -> None:
        warnings.append({
            "code": code,
            "severity": "warning",
            "priority": "high" if (priority == "high" or code in HIGH_PRIORITY_WARNING_CODES) else "normal",
            "hard_blocker": False,
            "target": target,
            "message": message,
        })

    # 1. Leftover placeholder check
    def _scan_placeholders(obj: Any, path_str: str) -> None:
        if isinstance(obj, str):
            if PLACEHOLDER_RE.search(obj):
                add_err("leftover_placeholder_prompt", f"Unfilled placeholder text detected: {obj[:80]}", path_str)
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _scan_placeholders(v, f"{path_str}.{k}" if path_str else k)
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _scan_placeholders(v, f"{path_str}[{i}]")

    _scan_placeholders(
        {
            "title": spec.get("title"),
            "subtitle": spec.get("subtitle"),
            "entities": spec.get("entities"),
            "interactions": spec.get("interactions"),
            "edit_operations": spec.get("edit_operations"),
        },
        "",
    )

    mode = spec["mode"]
    entities = spec["entities"]
    interactions = spec["interactions"]
    entity_map = {e["id"]: e for e in entities}

    # 2. Mode-specific presence checks
    if mode == "edit":
        starting_svg = spec.get("starting_svg")
        if not starting_svg or not Path(str(starting_svg)).exists():
            add_err("missing_starting_svg", f"Edit mode requires an existing starting_svg file (got: {starting_svg!r}).", "starting_svg")
        ops = spec.get("edit_operations") or []
        if not ops:
            add_err("invalid_edit_operation", "Edit mode requires at least one entry in edit_operations.", "edit_operations")
        valid_ops = {
            "rename_entity", "update_text", "recolor_entity", "update_ptm",
            "flip_edge_polarity", "update_edge_interaction", "remove_edge",
            "remove_entity", "add_entity", "add_edge", "update_legend", "update_title_or_footer",
        }
        for i, op in enumerate(ops):
            if not isinstance(op, dict) or str(op.get("op") or "").strip().lower() not in valid_ops:
                add_err("invalid_edit_operation", f"Unsupported edit operation at index {i}: {op}", f"edit_operations[{i}]")
    else:
        if not entities:
            add_err("empty_pathway", "Create mode requires at least one biological entity.", "entities")

    # 3. Entity compartment, nomenclature, synonym, PTM & source grounding checks
    synonym_buckets: Dict[Tuple[str, str], List[str]] = {}
    for e in entities:
        eid = e["id"]
        label = e["label"]
        etype = e["entity_type"]
        comp = e["compartment"]
        ev_str = e.get("evidence_strength", "verified")
        meta = ENTITY_TYPES.get(etype, ENTITY_TYPES["protein"])

        # Compartment physical sanity (high-priority advisory; never aborts legitimate translocations!)
        allowed = meta.get("allowed_compartments")
        if allowed and comp not in allowed:
            add_warn(
                "compartment_violation",
                f"Entity '{label}' (type={etype}) placed in uncommon compartment '{comp}' "
                f"(typical: {sorted(allowed)}). Verify whether translocation/internalization is intended.",
                eid,
                priority="high",
            )

        # Nomenclature advisory
        adv = format_species_gene_protein_advisory(label, etype, e.get("species", spec["species"]))
        if adv:
            add_warn("gene_protein_italic_advisory", adv, eid)

        # Synonym collision advisory (same canonical gene/protein drawn twice in same compartment with same entity_type)
        canon = lookup_canonical_synonym(label)
        if canon:
            bkey = (canon, comp)
            synonym_buckets.setdefault(bkey, []).append(f"{eid}:{label}({etype})")

        # Provenance locator advisory
        prov = e.get("provenance") or {}
        if not prov.get("locator") and not prov.get("source_file"):
            add_warn("missing_provenance_locator", f"Entity '{label}' lacks an explicit source_file/locator.", eid)

        # Source corpus grounding for verified entities (high-priority advisory; never aborts formatted display labels!)
        if corpus and ev_str == "verified" and etype != "phenotype":
            if not text_contains_symbol(corpus, label, e.get("aliases", [])):
                # Also check subunit members for complexes
                members = e.get("members") or []
                member_hit = any(text_contains_symbol(corpus, m) for m in members)
                if not member_hit:
                    add_warn(
                        "unverified_entity_or_ptm",
                        f"Verified entity '{label}' (aliases={e.get('aliases', [])}) was not literally matched in inspected source text. "
                        "Confirm spelling from primary paper/table or mark evidence_strength='hypothesized'/'external_context'.",
                        eid,
                        priority="high",
                    )

        # PTM residue grounding (high-priority advisory)
        for ptm in e.get("ptms") or []:
            site = ptm.get("site", "")
            if corpus and site and ev_str == "verified":
                if not text_contains_ptm_site(corpus, site):
                    add_warn(
                        "unverified_entity_or_ptm",
                        f"PTM site '{site}' on entity '{label}' was not literally matched in inspected source text; verify against primary paper.",
                        eid,
                        priority="high",
                    )

    for (canon, comp), items in synonym_buckets.items():
        # Distinct entity types (e.g. TP53 gene vs TP53 protein) are legitimate!
        types_in_bucket = {it.rsplit("(", 1)[-1].rstrip(")") for it in items}
        if len(items) > 1 and len(types_in_bucket) == 1:
            add_warn(
                "synonym_alias_advisory",
                f"Potential duplicate synonym entities in compartment '{comp}' mapping to canonical '{canon}': {', '.join(items)}.",
                canon,
            )

    # 4. Interaction / edge semantic polarity, dangling ref, PTM & uncertainty checks
    incident_nodes: Set[str] = set()
    used_interactions: Set[str] = set()
    for ed in interactions:
        ed_id = ed["id"]
        src, tgt = ed["source"], ed["target"]
        itype = ed["interaction"]
        ev_str = ed.get("evidence_strength", "verified")
        used_interactions.add(itype)

        if mode == "create":
            if src not in entity_map:
                add_err("dangling_edge_reference", f"Edge '{ed_id}' references unknown source entity '{src}'.", ed_id)
            if tgt not in entity_map:
                add_err("dangling_edge_reference", f"Edge '{ed_id}' references unknown target entity '{tgt}'.", ed_id)
        incident_nodes.add(src)
        incident_nodes.add(tgt)

        # Check explicit polarity vs interaction glyph spec
        spec_pol = INTERACTION_SPECS.get(itype, {}).get("polarity", "positive")
        declared_pol = ed.get("polarity", spec_pol)
        if spec_pol in ("positive", "negative") and declared_pol in ("positive", "negative") and spec_pol != declared_pol:
            add_err(
                "edge_polarity_contradiction",
                f"Edge '{ed_id}' ({src} -> {tgt}) has interaction='{itype}' (polarity={spec_pol}) contradicting declared polarity='{declared_pol}'.",
                ed_id,
            )

        # Check quote polarity contradiction (catches e.g. quote='PTEN inhibits PI3K' drawn as activation!)
        quote = (ed.get("provenance") or {}).get("quote", "")
        q_pol = infer_quote_polarity(quote)
        if q_pol in ("positive", "negative") and spec_pol in ("positive", "negative") and q_pol != spec_pol:
            add_err(
                "edge_polarity_contradiction",
                f"Edge '{ed_id}' ({src} -> {tgt}) is drawn as '{itype}' ({spec_pol}) but its evidence quote implies '{q_pol}' regulation: \"{quote[:120]}\".",
                ed_id,
            )

        # Check hypothesized edges aren't forced solid
        if ev_str == "hypothesized" and ed.get("force_solid") is True:
            add_err(
                "unverified_hypothesized_as_solid",
                f"Edge '{ed_id}' is marked hypothesized/uncertain but force_solid=True; hypothesized links must use dashed style with '?' badge.",
                ed_id,
            )

        # Edge PTM site grounding (high-priority advisory)
        ptm_site = ed.get("ptm_site", "")
        if corpus and ptm_site and ev_str == "verified":
            if not text_contains_ptm_site(corpus, ptm_site):
                add_warn(
                    "unverified_entity_or_ptm",
                    f"Edge '{ed_id}' PTM site '{ptm_site}' was not literally matched in inspected source text; verify against primary paper.",
                    ed_id,
                    priority="high",
                )

        if not (ed.get("provenance") or {}).get("locator") and not (ed.get("provenance") or {}).get("quote"):
            add_warn("missing_provenance_locator", f"Edge '{ed_id}' ({src} -> {tgt}) lacks an explicit source locator/quote.", ed_id)

    # Isolated node advisory
    if mode == "create" and len(entities) > 1:
        for e in entities:
            if e["id"] not in incident_nodes:
                add_warn("isolated_entity", f"Entity '{e['label']}' has no incident interactions.", e["id"])

    # Density advisory
    if len(entities) > 22:
        add_warn("high_node_density", f"Diagram contains {len(entities)} entities (>22); consider grouping complexes or splitting panels.", "entities")

    # 5. Data-encoding consistency & source grounding check
    de = spec.get("data_encoding") or {}
    if isinstance(de.get("node_color"), dict):
        nc = de["node_color"]
        field = str(nc.get("field") or "").strip()
        vmin = nc.get("vmin")
        vmax = nc.get("vmax")
        if vmin is not None and vmax is not None:
            try:
                if float(vmin) >= float(vmax):
                    add_err("data_encoding_mismatch", f"data_encoding.node_color vmin ({vmin}) must be strictly less than vmax ({vmax}).", "data_encoding.node_color")
            except (TypeError, ValueError):
                add_err("data_encoding_mismatch", f"Non-numeric vmin/vmax in data_encoding.node_color: {vmin}, {vmax}.", "data_encoding.node_color")
        bound_count = 0
        for e in entities:
            val = (e.get("data") or {}).get(field)
            if val is not None:
                bound_count += 1
                if corpus and e.get("evidence_strength", "verified") == "verified":
                    if not _number_in_corpus(corpus, val):
                        add_warn(
                            "unverified_data_value",
                            f"Quantitative data value {field}={val} on entity '{e['label']}' was not literally matched in source text/tables (may be rounded/derived); verify against source.",
                            e["id"],
                            priority="high",
                        )
        if field and bound_count == 0 and mode == "create":
            add_err("data_encoding_mismatch", f"data_encoding.node_color references field '{field}', but no entity carries that datum.", "data_encoding.node_color")

    if isinstance(de.get("edge_width"), dict):
        ew = de["edge_width"]
        vmin, vmax = ew.get("vmin"), ew.get("vmax")
        if vmin is not None and vmax is not None:
            try:
                if float(vmin) >= float(vmax):
                    add_err("data_encoding_mismatch", f"data_encoding.edge_width vmin ({vmin}) must be < vmax ({vmax}).", "data_encoding.edge_width")
            except (TypeError, ValueError):
                add_err("data_encoding_mismatch", "Non-numeric vmin/vmax in data_encoding.edge_width.", "data_encoding.edge_width")

    # 6. Manual legend completeness check (if legend.auto is explicitly False)
    legend_cfg = spec.get("legend") or {}
    if legend_cfg.get("auto") is False:
        declared_items = {str(it.get("key") or it.get("interaction") or "").strip().lower() for it in (legend_cfg.get("items") or []) if isinstance(it, dict)}
        for itype in used_interactions:
            if itype not in declared_items:
                add_err(
                    "missing_legend_entry",
                    f"Interaction type '{itype}' is used in the pathway but absent from manual legend.items.",
                    f"legend.{itype}",
                )

    hard_blockers = [e for e in errors if e.get("hard_blocker")]
    return {
        "valid": len(hard_blockers) == 0,
        "case_id": spec["case_id"],
        "mode": mode,
        "entity_count": len(entities),
        "interaction_count": len(interactions),
        "compartment_count": len(spec["compartments"]),
        "hard_blocker_count": len(hard_blockers),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings,
        "normalized_spec": spec,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Validate biological pathway_spec.json before SVG generation.")
    ap.add_argument("--spec", required=True, help="Path to pathway_spec.json")
    ap.add_argument("--corpus", help="Optional path to combined_source_corpus.txt for source grounding")
    ap.add_argument("--out", help="Optional path to write validation_report.json")
    ap.add_argument("--write-normalized", help="Optional path to write normalized pathway_spec.json")
    args = ap.parse_args()

    raw_spec = load_json(args.spec)
    corpus = ""
    if args.corpus and Path(args.corpus).exists():
        corpus = Path(args.corpus).read_text(encoding="utf-8", errors="replace")

    result = validate_spec(raw_spec, corpus=corpus)
    if args.write_normalized:
        save_json(args.write_normalized, result["normalized_spec"])

    report_out = {k: v for k, v in result.items() if k != "normalized_spec"}
    if args.out:
        save_json(args.out, report_out)

    print(
        f"[VALIDATE] valid={result['valid']} mode={result['mode']} entities={result['entity_count']} "
        f"edges={result['interaction_count']} hard_blockers={result['hard_blocker_count']} warnings={result['warning_count']}"
    )
    for err in result["errors"]:
        print(f"  [HARD_BLOCKER:{err['code']}] ({err['target']}) {err['message']}")
    for warn in result["warnings"]:
        tag = "HIGH_ADVISORY" if warn.get("priority") == "high" else "ADVISORY"
        print(f"  [{tag}:{warn['code']}] ({warn['target']}) {warn['message']}")

    return 0 if result["hard_blocker_count"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
