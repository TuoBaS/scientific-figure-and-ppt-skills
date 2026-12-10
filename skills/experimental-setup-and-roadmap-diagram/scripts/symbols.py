#!/usr/bin/env python3
"""Reusable Pure-Python SVG scientific apparatus, wet-lab bio, and roadmap symbol library."""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from common import PALETTES, estimate_text_width, wrap_text, xml_escape


SYMBOL_ALIASES: Dict[str, str] = {
    "light_source": "laser",
    "laser_source": "laser",
    "diode_laser": "laser",
    "led": "laser",
    "lamp": "laser",
    "convex_lens": "lens",
    "objective": "lens",
    "collimator": "lens",
    "focusing_lens": "lens",
    "optical_mirror": "mirror",
    "reflector": "mirror",
    "dichroic_mirror": "dichroic",
    "beamsplitter": "beam_splitter",
    "splitter": "beam_splitter",
    "diffraction_grating": "grating",
    "photodiode": "detector",
    "pmt": "detector",
    "ccd": "detector",
    "camera": "detector",
    "sensor": "detector",
    "spectrograph": "spectrometer",
    "monochromator": "spectrometer",
    "ftir": "spectrometer",
    "raman": "spectrometer",
    "mass_spec": "spectrometer",
    "cylinder": "gas_cylinder",
    "gas_tank": "gas_cylinder",
    "tank": "gas_cylinder",
    "mass_flow_controller": "mfc",
    "flow_controller": "mfc",
    "flowmeter": "mfc",
    "vacuum_pump": "pump",
    "peristaltic_pump": "pump",
    "hplc_pump": "pump",
    "syringe": "syringe_pump",
    "solenoid_valve": "valve",
    "check_valve": "valve",
    "regulator": "valve",
    "cold_trap": "filter",
    "scrubber": "filter",
    "membrane": "filter",
    "purifier": "filter",
    "chamber": "reactor",
    "vacuum_chamber": "reactor",
    "autoclave": "reactor",
    "flow_reactor": "reactor",
    "catalyst_bed": "reactor",
    "stage": "sample_stage",
    "holder": "sample_stage",
    "substrate": "sample_stage",
    "heater": "furnace",
    "oven": "furnace",
    "tube_furnace": "furnace",
    "kiln": "furnace",
    "dewar": "cryostat",
    "chiller": "cryostat",
    "cooler": "cryostat",
    "electrochemical_cell": "electrode_cell",
    "h_cell": "electrode_cell",
    "flow_cell": "electrode_cell",
    "electrolyzer": "electrode_cell",
    "battery_cell": "electrode_cell",
    "microfluidic": "microfluidic_chip",
    "chip": "microfluidic_chip",
    "lab_on_chip": "microfluidic_chip",
    "exhaust": "waste_exhaust",
    "waste": "waste_exhaust",
    "vent": "waste_exhaust",
    "fume_hood": "waste_exhaust",
    "potentiostat": "power_supply",
    "dc_supply": "power_supply",
    "source_meter": "power_supply",
    "amplifier": "power_supply",
    "scope": "oscilloscope",
    "lock_in": "oscilloscope",
    "analyzer": "oscilloscope",
    "pc": "daq_pc",
    "computer": "daq_pc",
    "daq": "daq_pc",
    "controller": "daq_pc",
    "workstation": "daq_pc",
    "fermenter": "bioreactor",
    "culture_vessel": "bioreactor",
    "shaker": "incubator",
    "co2_incubator": "incubator",
    "ultracentrifuge": "centrifuge",
    "confocal": "microscope",
    "sem": "microscope",
    "tem": "microscope",
    "microplate": "well_plate",
    "plate": "well_plate",
    "elisa": "well_plate",
    "hplc": "chromatography",
    "gc": "chromatography",
    "column": "chromatography",
    "fplc": "chromatography",
    "pcr": "thermocycler",
    "qpcr": "thermocycler",
    "ngs": "sequencer",
    "dna_sequencer": "sequencer",
    "illumina": "sequencer",
    "nanopore": "sequencer",
    "vial": "sample_vial",
    "tube": "sample_vial",
    "pipette": "sample_vial",
    "sample": "sample_vial",
    "cell": "cell_culture",
    "cells": "cell_culture",
    "culture_dish": "cell_culture",
    "petri": "cell_culture",
    "organoid": "cell_culture",
    "membrane_bilayer": "membrane_zone",
    "bilayer": "membrane_zone",
    "plasma_membrane": "membrane_zone",
    "receptor": "protein_node",
    "kinase": "protein_node",
    "enzyme": "protein_node",
    "protein": "protein_node",
    "ligand": "protein_node",
    "antibody": "protein_node",
    "tf": "protein_node",
    "transcription_factor": "protein_node",
    "dna": "gene_locus",
    "gene": "gene_locus",
    "promoter": "gene_locus",
    "mrna": "gene_locus",
    "rna": "gene_locus",
    "locus": "gene_locus",
    "step": "process_step",
    "task": "process_step",
    "process": "process_step",
    "action": "process_step",
    "decision": "decision_gate",
    "gate": "decision_gate",
    "diamond": "decision_gate",
    "check": "decision_gate",
    "milestone": "milestone_card",
    "module": "milestone_card",
    "card": "milestone_card",
    "deliverable": "deliverable_card",
    "output": "deliverable_card",
    "goal": "deliverable_card",
    "database": "data_store",
    "dataset": "data_store",
    "storage": "data_store",
    "box": "generic_box",
    "unit": "generic_box",
}

CANONICAL_SYMBOLS = {
    "laser", "lens", "mirror", "dichroic", "beam_splitter", "prism", "grating",
    "detector", "spectrometer", "gas_cylinder", "mfc", "pump", "syringe_pump",
    "valve", "filter", "reactor", "sample_stage", "furnace", "cryostat",
    "electrode_cell", "microfluidic_chip", "waste_exhaust", "power_supply",
    "oscilloscope", "daq_pc", "bioreactor", "incubator", "centrifuge",
    "microscope", "well_plate", "chromatography", "thermocycler", "sequencer", "sample_vial",
    "cell_culture", "membrane_zone", "protein_node", "gene_locus",
    "process_step", "decision_gate", "milestone_card", "deliverable_card",
    "data_store", "generic_box",
}

CARD_SYMBOLS = {"process_step", "decision_gate", "milestone_card", "deliverable_card", "data_store"}


def resolve_symbol(raw: str) -> str:
    s = (raw or "generic_box").strip().lower().replace("-", "_").replace(" ", "_")
    if s in CANONICAL_SYMBOLS:
        return s
    if s in SYMBOL_ALIASES:
        return SYMBOL_ALIASES[s]
    for alias, target in SYMBOL_ALIASES.items():
        if alias in s:
            return target
    return "generic_box"


def default_symbol_size(symbol: str, entity: Dict[str, Any]) -> Tuple[float, float]:
    """Compute crisp default bounding box (width, height) adapting to label & parameter length."""
    sym = resolve_symbol(symbol)
    label = entity.get("label", "")
    sublabel = entity.get("sublabel", "")
    params = entity.get("parameters", [])
    badges = entity.get("badges", [])

    if sym == "decision_gate":
        lbl_w = estimate_text_width(label, 11.0, bold=True)
        w = max(188.0, min(232.0, lbl_w * 0.95 + 68.0))
        return (w, 102.0)
    if sym in ("milestone_card", "deliverable_card", "process_step"):
        w = 216.0
        title_lines = wrap_text(label, w - 28, 12.0, bold=True, max_lines=2)
        sub_lines = wrap_text(sublabel, w - 28, 10.0, bold=False, max_lines=4) if sublabel else []
        param_rows = 1 if params else 0
        badge_rows = 1 if badges else 0
        h = 26.0 + len(title_lines) * 16.0 + len(sub_lines) * 14.0 + param_rows * 22.0 + badge_rows * 22.0
        return (w, max(74.0, h))
    if sym == "data_store":
        return (156.0, 76.0)
    if sym in ("lens", "mirror", "dichroic", "beam_splitter", "valve", "prism", "grating"):
        # Compact schematic optics/inline elements with clean room for label underneath
        lbl_w = estimate_text_width(label, 11.0, bold=True)
        w = max(116.0, min(168.0, lbl_w + 26.0))
        h = 98.0 + (20.0 if params else 0.0)
        return (w, h)
    # Standard apparatus / bio instrument card with crisp icon header + label + param pills
    lbl_w = estimate_text_width(label, 11.5, bold=True)
    w = max(142.0, min(192.0, lbl_w + 30.0))
    extra_sub = 15.0 if sublabel else 0.0
    extra_param = 22.0 if params else 0.0
    h = 104.0 + extra_sub + extra_param
    return (w, h)


def _draw_apparatus_icon(sym: str, cx: float, cy: float, stroke: str, accent: str) -> str:
    """Render a crisp 64x44 scientific apparatus vector glyph centered at (cx, cy)."""
    # Local coordinate frame centered at (cx, cy)
    x0, y0 = cx - 28.0, cy - 20.0
    parts: List[str] = []

    if sym == "laser":
        # Laser cavity housing + aperture nozzle + beam cone hint
        parts.append(f'<rect x="{cx - 28:.1f}" y="{cy - 13:.1f}" width="42" height="26" rx="3" fill="#F1F5F9" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 22:.1f}" y="{cy - 8:.1f}" width="24" height="16" rx="1.5" fill="#E2E8F0" stroke="{stroke}" stroke-width="1.0"/>')
        parts.append(f'<rect x="{cx + 14:.1f}" y="{cy - 6:.1f}" width="10" height="12" rx="1.5" fill="#CBD5E1" stroke="{stroke}" stroke-width="1.4"/>')
        parts.append(f'<line x1="{cx + 24:.1f}" y1="{cy:.1f}" x2="{cx + 32:.1f}" y2="{cy:.1f}" stroke="#D55E00" stroke-width="2.4"/>')
        parts.append(f'<circle cx="{cx - 16:.1f}" cy="{cy:.1f}" r="3.2" fill="#D55E00"/>')
        parts.append(f'<line x1="{cx - 10:.1f}" y1="{cy:.1f}" x2="{cx + 10:.1f}" y2="{cy:.1f}" stroke="#D55E00" stroke-width="1.5" stroke-dasharray="3,2"/>')

    elif sym == "lens":
        # Biconvex optical lens with subtle glass tint + optical axis ticks
        parts.append(f'<path d="M {cx:.1f} {cy - 21:.1f} Q {cx + 13:.1f} {cy:.1f} {cx:.1f} {cy + 21:.1f} Q {cx - 13:.1f} {cy:.1f} {cx:.1f} {cy - 21:.1f} Z" fill="#E0F2FE" stroke="#0072B2" stroke-width="1.8"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy - 23:.1f}" x2="{cx:.1f}" y2="{cy + 23:.1f}" stroke="#0284C7" stroke-width="0.9" stroke-dasharray="2,2"/>')
        parts.append(f'<line x1="{cx - 22:.1f}" y1="{cy:.1f}" x2="{cx + 22:.1f}" y2="{cy:.1f}" stroke="#94A3B8" stroke-width="0.9" stroke-dasharray="3,3"/>')

    elif sym == "mirror":
        # 45-degree reflective mirror with hatched backing
        parts.append(f'<line x1="{cx - 16:.1f}" y1="{cy + 16:.1f}" x2="{cx + 16:.1f}" y2="{cy - 16:.1f}" stroke="#0F172A" stroke-width="3.0"/>')
        parts.append(f'<line x1="{cx - 14:.1f}" y1="{cy + 14:.1f}" x2="{cx + 14:.1f}" y2="{cy - 14:.1f}" stroke="#38BDF8" stroke-width="1.4"/>')
        for k in range(-12, 14, 6):
            parts.append(f'<line x1="{cx + k:.1f}" y1="{cy - k:.1f}" x2="{cx + k + 5:.1f}" y2="{cy - k + 5:.1f}" stroke="#64748B" stroke-width="1.2"/>')

    elif sym in ("dichroic", "beam_splitter"):
        # Optical cube beam splitter / dichroic plate
        parts.append(f'<rect x="{cx - 16:.1f}" y="{cy - 16:.1f}" width="32" height="32" rx="2" fill="#E0F2FE" fill-opacity="0.7" stroke="#0072B2" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx - 15:.1f}" y1="{cy + 15:.1f}" x2="{cx + 15:.1f}" y2="{cy - 15:.1f}" stroke="#D55E00" stroke-width="2.0" stroke-dasharray="4,2"/>')
        if sym == "dichroic":
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.6" fill="#D55E00"/>')

    elif sym == "prism":
        parts.append(f'<polygon points="{cx:.1f},{cy - 19:.1f} {cx + 20:.1f},{cy + 16:.1f} {cx - 20:.1f},{cy + 16:.1f}" fill="#E0F2FE" fill-opacity="0.8" stroke="#0072B2" stroke-width="1.8"/>')
        parts.append(f'<line x1="{cx - 24:.1f}" y1="{cy + 3:.1f}" x2="{cx - 7:.1f}" y2="{cy + 3:.1f}" stroke="#D55E00" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx + 7:.1f}" y1="{cy + 1:.1f}" x2="{cx + 25:.1f}" y2="{cy - 5:.1f}" stroke="#009E73" stroke-width="1.4"/>')
        parts.append(f'<line x1="{cx + 8:.1f}" y1="{cy + 5:.1f}" x2="{cx + 25:.1f}" y2="{cy + 9:.1f}" stroke="#7B4B94" stroke-width="1.4"/>')

    elif sym == "grating":
        parts.append(f'<rect x="{cx - 8:.1f}" y="{cy - 18:.1f}" width="16" height="36" rx="2" fill="#E2E8F0" stroke="{stroke}" stroke-width="1.6"/>')
        for dy in range(-13, 15, 5):
            parts.append(f'<line x1="{cx - 8:.1f}" y1="{cy + dy:.1f}" x2="{cx - 2:.1f}" y2="{cy + dy - 2:.1f}" stroke="#0072B2" stroke-width="1.3"/>')

    elif sym == "detector":
        # Photodiode / optical sensor housing
        parts.append(f'<rect x="{cx - 18:.1f}" y="{cy - 14:.1f}" width="32" height="28" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 8:.1f}" width="6" height="16" rx="1" fill="#BAE6FD" stroke="#0072B2" stroke-width="1.3"/>')
        parts.append(f'<path d="M {cx - 10:.1f} {cy + 7:.1f} L {cx - 4:.1f} {cy + 7:.1f} L {cx:.1f} {cy - 7:.1f} L {cx + 5:.1f} {cy + 4:.1f} L {cx + 10:.1f} {cy + 4:.1f}" fill="none" stroke="{accent}" stroke-width="1.7"/>')

    elif sym == "spectrometer":
        # Spectrograph box with slit + internal optics + spectrum bar
        parts.append(f'<rect x="{cx - 28:.1f}" y="{cy - 17:.1f}" width="56" height="34" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx - 28:.1f}" y1="{cy - 4:.1f}" x2="{cx - 22:.1f}" y2="{cy - 4:.1f}" stroke="#D55E00" stroke-width="2.0"/>')
        parts.append(f'<path d="M {cx - 22:.1f} {cy - 4:.1f} L {cx - 4:.1f} {cy + 9:.1f} L {cx + 12:.1f} {cy - 8:.1f} L {cx + 22:.1f} {cy + 6:.1f}" fill="none" stroke="#D55E00" stroke-width="1.3" stroke-dasharray="3,2"/>')
        parts.append(f'<rect x="{cx + 20:.1f}" y="{cy - 11:.1f}" width="4" height="22" rx="1" fill="#0072B2"/>')
        parts.append(f'<line x1="{cx - 18:.1f}" y1="{cy - 10:.1f}" x2="{cx + 14:.1f}" y2="{cy - 10:.1f}" stroke="#009E73" stroke-width="1.4"/>')

    elif sym == "gas_cylinder":
        # High-pressure gas cylinder with valve neck
        parts.append(f'<rect x="{cx - 12:.1f}" y="{cy - 10:.1f}" width="24" height="31" rx="8" fill="#E0F2FE" stroke="#0072B2" stroke-width="1.7"/>')
        parts.append(f'<rect x="{cx - 4:.1f}" y="{cy - 18:.1f}" width="8" height="9" rx="1" fill="#CBD5E1" stroke="{stroke}" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx - 8:.1f}" y1="{cy - 18:.1f}" x2="{cx + 8:.1f}" y2="{cy - 18:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        parts.append(f'<circle cx="{cx + 14:.1f}" cy="{cy - 12:.1f}" r="5" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx + 14:.1f}" y1="{cy - 12:.1f}" x2="{cx + 17:.1f}" y2="{cy - 15:.1f}" stroke="#D55E00" stroke-width="1.3"/>')

    elif sym == "mfc":
        # Mass Flow Controller with digital display + flow arrow
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 15:.1f}" width="48" height="30" rx="4" fill="#F0F9FF" stroke="#0072B2" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 18:.1f}" y="{cy - 10:.1f}" width="36" height="11" rx="2" fill="#0F172A"/>')
        parts.append(f'<line x1="{cx - 12:.1f}" y1="{cy - 4.5:.1f}" x2="{cx + 10:.1f}" y2="{cy - 4.5:.1f}" stroke="#38BDF8" stroke-width="1.6" stroke-dasharray="4,2"/>')
        parts.append(f'<line x1="{cx - 16:.1f}" y1="{cy + 8:.1f}" x2="{cx + 12:.1f}" y2="{cy + 8:.1f}" stroke="#0072B2" stroke-width="1.8"/>')
        parts.append(f'<polygon points="{cx + 17:.1f},{cy + 8:.1f} {cx + 10:.1f},{cy + 4.5:.1f} {cx + 10:.1f},{cy + 11.5:.1f}" fill="#0072B2"/>')

    elif sym == "pump":
        # Circular pump icon with directional triangle + base stand
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy - 2:.1f}" r="16" fill="#F0F9FF" stroke="#0072B2" stroke-width="1.8"/>')
        parts.append(f'<polygon points="{cx + 12:.1f},{cy - 2:.1f} {cx - 7:.1f},{cy - 11:.1f} {cx - 7:.1f},{cy + 7:.1f}" fill="#0072B2" fill-opacity="0.25" stroke="#0072B2" stroke-width="1.5"/>')
        parts.append(f'<line x1="{cx - 12:.1f}" y1="{cy + 17:.1f}" x2="{cx + 12:.1f}" y2="{cy + 17:.1f}" stroke="{stroke}" stroke-width="2.0"/>')
        parts.append(f'<line x1="{cx - 7:.1f}" y1="{cy + 13:.1f}" x2="{cx - 10:.1f}" y2="{cy + 17:.1f}" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx + 7:.1f}" y1="{cy + 13:.1f}" x2="{cx + 10:.1f}" y2="{cy + 17:.1f}" stroke="{stroke}" stroke-width="1.6"/>')

    elif sym == "syringe_pump":
        parts.append(f'<rect x="{cx - 14:.1f}" y="{cy - 8:.1f}" width="30" height="16" rx="2" fill="#ECFDF5" stroke="#009E73" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx - 26:.1f}" y1="{cy:.1f}" x2="{cx - 14:.1f}" y2="{cy:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        parts.append(f'<line x1="{cx - 26:.1f}" y1="{cy - 7:.1f}" x2="{cx - 26:.1f}" y2="{cy + 7:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        parts.append(f'<line x1="{cx + 16:.1f}" y1="{cy:.1f}" x2="{cx + 28:.1f}" y2="{cy:.1f}" stroke="#009E73" stroke-width="1.8"/>')
        for dx in (-6, 0, 6):
            parts.append(f'<line x1="{cx + dx:.1f}" y1="{cy - 8:.1f}" x2="{cx + dx:.1f}" y2="{cy - 3:.1f}" stroke="#009E73" stroke-width="1.0"/>')

    elif sym == "valve":
        # P&ID bowtie valve + actuator top
        parts.append(f'<polygon points="{cx - 18:.1f},{cy - 9:.1f} {cx:.1f},{cy + 2:.1f} {cx - 18:.1f},{cy + 13:.1f}" fill="#E0F2FE" stroke="#0072B2" stroke-width="1.6"/>')
        parts.append(f'<polygon points="{cx + 18:.1f},{cy - 9:.1f} {cx:.1f},{cy + 2:.1f} {cx + 18:.1f},{cy + 13:.1f}" fill="#E0F2FE" stroke="#0072B2" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy + 2:.1f}" x2="{cx:.1f}" y2="{cy - 13:.1f}" stroke="{stroke}" stroke-width="1.7"/>')
        parts.append(f'<rect x="{cx - 9:.1f}" y="{cy - 20:.1f}" width="18" height="8" rx="2" fill="#CBD5E1" stroke="{stroke}" stroke-width="1.3"/>')

    elif sym == "filter":
        parts.append(f'<rect x="{cx - 16:.1f}" y="{cy - 16:.1f}" width="32" height="32" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy - 15:.1f}" x2="{cx:.1f}" y2="{cy + 15:.1f}" stroke="#0072B2" stroke-width="2.0" stroke-dasharray="3,2"/>')
        for dy in (-9, -3, 3, 9):
            parts.append(f'<line x1="{cx - 10:.1f}" y1="{cy + dy:.1f}" x2="{cx - 4:.1f}" y2="{cy + dy:.1f}" stroke="#94A3B8" stroke-width="1.2"/>')
            parts.append(f'<line x1="{cx + 4:.1f}" y1="{cy + dy:.1f}" x2="{cx + 10:.1f}" y2="{cy + dy:.1f}" stroke="#94A3B8" stroke-width="1.2"/>')

    elif sym == "reactor":
        # Flanged reaction chamber / vacuum cell with viewport & catalyst bed
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 18:.1f}" width="48" height="36" rx="6" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.8"/>')
        parts.append(f'<line x1="{cx - 28:.1f}" y1="{cy - 12:.1f}" x2="{cx - 24:.1f}" y2="{cy - 12:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        parts.append(f'<line x1="{cx + 24:.1f}" y1="{cy - 12:.1f}" x2="{cx + 28:.1f}" y2="{cy - 12:.1f}" stroke="{stroke}" stroke-width="2.2"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy - 2:.1f}" r="9" fill="#E0F2FE" stroke="#0072B2" stroke-width="1.5"/>')
        parts.append(f'<rect x="{cx - 16:.1f}" y="{cy + 9:.1f}" width="32" height="5" rx="1.5" fill="#FDBA74" stroke="#D55E00" stroke-width="1.1"/>')

    elif sym == "sample_stage":
        parts.append(f'<rect x="{cx - 22:.1f}" y="{cy + 5:.1f}" width="44" height="11" rx="2" fill="#CBD5E1" stroke="{stroke}" stroke-width="1.5"/>')
        parts.append(f'<rect x="{cx - 14:.1f}" y="{cy - 3:.1f}" width="28" height="8" rx="1.5" fill="#E2E8F0" stroke="{stroke}" stroke-width="1.3"/>')
        parts.append(f'<rect x="{cx - 10:.1f}" y="{cy - 10:.1f}" width="20" height="6" rx="1" fill="#A7F3D0" stroke="#009E73" stroke-width="1.4"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy - 12:.1f}" r="2.2" fill="#D55E00"/>')

    elif sym == "furnace":
        parts.append(f'<rect x="{cx - 26:.1f}" y="{cy - 15:.1f}" width="52" height="30" rx="5" fill="#FEF2F2" stroke="#C0392B" stroke-width="1.7"/>')
        parts.append(f'<rect x="{cx - 30:.1f}" y="{cy - 5:.1f}" width="60" height="10" rx="2" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.4"/>')
        parts.append(f'<path d="M {cx - 18:.1f} {cy - 10:.1f} q 3 -4 6 0 t 6 0 t 6 0 t 6 0 t 6 0 t 6 0" fill="none" stroke="#C0392B" stroke-width="1.5"/>')
        parts.append(f'<path d="M {cx - 18:.1f} {cy + 10:.1f} q 3 4 6 0 t 6 0 t 6 0 t 6 0 t 6 0 t 6 0" fill="none" stroke="#C0392B" stroke-width="1.5"/>')

    elif sym == "cryostat":
        parts.append(f'<rect x="{cx - 20:.1f}" y="{cy - 18:.1f}" width="40" height="36" rx="5" fill="#EFF6FF" stroke="#1D4ED8" stroke-width="1.7"/>')
        parts.append(f'<rect x="{cx - 12:.1f}" y="{cy - 10:.1f}" width="24" height="22" rx="3" fill="#DBEAFE" stroke="#2563EB" stroke-width="1.2"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy - 7:.1f}" x2="{cx:.1f}" y2="{cy + 9:.1f}" stroke="#1D4ED8" stroke-width="1.5"/>')
        parts.append(f'<line x1="{cx - 7:.1f}" y1="{cy + 1:.1f}" x2="{cx + 7:.1f}" y2="{cy + 1:.1f}" stroke="#1D4ED8" stroke-width="1.5"/>')

    elif sym == "electrode_cell":
        # 3-electrode electrochemical cell with membrane divider & electrolyte level
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 14:.1f}" width="48" height="32" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.7"/>')
        parts.append(f'<rect x="{cx - 23:.1f}" y="{cy - 1:.1f}" width="46" height="18" rx="2" fill="#BAE6FD" fill-opacity="0.55"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy - 13:.1f}" x2="{cx:.1f}" y2="{cy + 17:.1f}" stroke="#009E73" stroke-width="1.6" stroke-dasharray="3,2"/>')
        # WE, RE, CE rods
        parts.append(f'<rect x="{cx - 15:.1f}" y="{cy - 20:.1f}" width="4.5" height="28" rx="1" fill="#0F172A"/>')
        parts.append(f'<rect x="{cx - 7:.1f}" y="{cy - 18:.1f}" width="3.5" height="22" rx="1" fill="#D55E00"/>')
        parts.append(f'<rect x="{cx + 10:.1f}" y="{cy - 20:.1f}" width="4.5" height="28" rx="1" fill="#0072B2"/>')

    elif sym == "microfluidic_chip":
        parts.append(f'<rect x="{cx - 26:.1f}" y="{cy - 16:.1f}" width="52" height="32" rx="4" fill="#F0FDF4" stroke="#009E73" stroke-width="1.6"/>')
        parts.append(f'<path d="M {cx - 20:.1f} {cy - 9:.1f} L {cx - 8:.1f} {cy:.1f} L {cx - 20:.1f} {cy + 9:.1f}" fill="none" stroke="#0072B2" stroke-width="1.8"/>')
        parts.append(f'<path d="M {cx - 8:.1f} {cy:.1f} L {cx + 2:.1f} {cy:.1f} L {cx + 2:.1f} {cy - 8:.1f} L {cx + 10:.1f} {cy - 8:.1f} L {cx + 10:.1f} {cy + 8:.1f} L {cx + 20:.1f} {cy + 8:.1f}" fill="none" stroke="#009E73" stroke-width="1.8"/>')
        for px, py in [(-20, -9), (-20, 9), (20, 8)]:
            parts.append(f'<circle cx="{cx + px:.1f}" cy="{cy + py:.1f}" r="2.6" fill="#FFFFFF" stroke="#0072B2" stroke-width="1.3"/>')

    elif sym == "waste_exhaust":
        parts.append(f'<polygon points="{cx - 18:.1f},{cy - 10:.1f} {cx + 18:.1f},{cy - 10:.1f} {cx + 13:.1f},{cy + 16:.1f} {cx - 13:.1f},{cy + 16:.1f}" fill="#F1F5F9" stroke="#64748B" stroke-width="1.6"/>')
        parts.append(f'<path d="M {cx - 8:.1f} {cy - 14:.1f} q 2 -5 4 0 t 4 0 t 4 0 t 4 0" fill="none" stroke="#64748B" stroke-width="1.5"/>')
        parts.append(f'<line x1="{cx - 12:.1f}" y1="{cy + 4:.1f}" x2="{cx + 12:.1f}" y2="{cy + 4:.1f}" stroke="#94A3B8" stroke-width="1.5"/>')

    elif sym == "power_supply":
        parts.append(f'<rect x="{cx - 26:.1f}" y="{cy - 15:.1f}" width="52" height="30" rx="4" fill="#FFFBEB" stroke="#B86B00" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 20:.1f}" y="{cy - 10:.1f}" width="26" height="12" rx="2" fill="#1E293B"/>')
        parts.append(f'<path d="M {cx - 14:.1f} {cy - 4:.1f} l 5 -4 l -2 4 l 5 0 l -5 4 l 2 -4 z" fill="#FBBF24"/>')
        parts.append(f'<circle cx="{cx + 14:.1f}" cy="{cy - 5:.1f}" r="3.5" fill="#DC2626"/>')
        parts.append(f'<circle cx="{cx + 14:.1f}" cy="{cy + 6:.1f}" r="3.5" fill="#0F172A"/>')

    elif sym == "oscilloscope":
        parts.append(f'<rect x="{cx - 26:.1f}" y="{cy - 16:.1f}" width="52" height="32" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 21:.1f}" y="{cy - 11:.1f}" width="31" height="22" rx="2" fill="#0F172A"/>')
        parts.append(f'<path d="M {cx - 19:.1f} {cy:.1f} q 4 -10 8 0 t 8 0 t 8 0" fill="none" stroke="#34D399" stroke-width="1.8"/>')
        parts.append(f'<circle cx="{cx + 18:.1f}" cy="{cy - 6:.1f}" r="3.2" fill="#CBD5E1" stroke="{stroke}" stroke-width="1.1"/>')
        parts.append(f'<circle cx="{cx + 18:.1f}" cy="{cy + 5:.1f}" r="3.2" fill="#CBD5E1" stroke="{stroke}" stroke-width="1.1"/>')

    elif sym == "daq_pc":
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 17:.1f}" width="48" height="28" rx="3" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 20:.1f}" y="{cy - 13:.1f}" width="40" height="20" rx="1.5" fill="#1E293B"/>')
        parts.append(f'<polyline points="{cx - 17:.1f},{cy + 3:.1f} {cx - 10:.1f},{cy - 2:.1f} {cx - 4:.1f},{cy - 9:.1f} {cx + 2:.1f},{cy + 1:.1f} {cx + 9:.1f},{cy - 6:.1f} {cx + 16:.1f},{cy + 3:.1f}" fill="none" stroke="#38BDF8" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy + 11:.1f}" x2="{cx:.1f}" y2="{cy + 17:.1f}" stroke="{stroke}" stroke-width="2.4"/>')
        parts.append(f'<line x1="{cx - 12:.1f}" y1="{cy + 17:.1f}" x2="{cx + 12:.1f}" y2="{cy + 17:.1f}" stroke="{stroke}" stroke-width="2.2"/>')

    elif sym == "bioreactor":
        parts.append(f'<path d="M {cx - 18:.1f} {cy - 14:.1f} L {cx + 18:.1f} {cy - 14:.1f} L {cx + 18:.1f} {cy + 8:.1f} Q {cx + 18:.1f} {cy + 18:.1f} {cx:.1f} {cy + 18:.1f} Q {cx - 18:.1f} {cy + 18:.1f} {cx - 18:.1f} {cy + 8:.1f} Z" fill="#ECFDF5" stroke="#009E73" stroke-width="1.7"/>')
        parts.append(f'<rect x="{cx - 17:.1f}" y="{cy:.1f}" width="34" height="12" rx="2" fill="#A7F3D0" fill-opacity="0.6"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy - 20:.1f}" x2="{cx:.1f}" y2="{cy + 10:.1f}" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx - 9:.1f}" y1="{cy + 9:.1f}" x2="{cx + 9:.1f}" y2="{cy + 9:.1f}" stroke="{stroke}" stroke-width="2.0"/>')
        parts.append(f'<circle cx="{cx - 6:.1f}" cy="{cy + 4:.1f}" r="1.8" fill="#0072B2"/>')
        parts.append(f'<circle cx="{cx + 5:.1f}" cy="{cy + 2:.1f}" r="1.8" fill="#0072B2"/>')

    elif sym == "incubator":
        parts.append(f'<rect x="{cx - 22:.1f}" y="{cy - 17:.1f}" width="44" height="34" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 16:.1f}" y="{cy - 11:.1f}" width="32" height="22" rx="2" fill="#FEF3C7" fill-opacity="0.65" stroke="#D97706" stroke-width="1.2"/>')
        parts.append(f'<line x1="{cx - 14:.1f}" y1="{cy - 3:.1f}" x2="{cx + 14:.1f}" y2="{cy - 3:.1f}" stroke="#B45309" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx - 14:.1f}" y1="{cy + 4:.1f}" x2="{cx + 14:.1f}" y2="{cy + 4:.1f}" stroke="#B45309" stroke-width="1.3"/>')

    elif sym == "centrifuge":
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="17" fill="#F1F5F9" stroke="{stroke}" stroke-width="1.7"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4" fill="#0072B2"/>')
        for ang_dx, ang_dy in [(-9, -9), (9, -9), (-9, 9), (9, 9)]:
            parts.append(f'<circle cx="{cx + ang_dx:.1f}" cy="{cy + ang_dy:.1f}" r="3.4" fill="#FFFFFF" stroke="#0072B2" stroke-width="1.3"/>')

    elif sym == "microscope":
        parts.append(f'<line x1="{cx - 16:.1f}" y1="{cy + 16:.1f}" x2="{cx + 16:.1f}" y2="{cy + 16:.1f}" stroke="{stroke}" stroke-width="2.4"/>')
        parts.append(f'<path d="M {cx + 10:.1f} {cy + 16:.1f} Q {cx + 16:.1f} {cy:.1f} {cx + 4:.1f} {cy - 12:.1f}" fill="none" stroke="{stroke}" stroke-width="2.2"/>')
        parts.append(f'<line x1="{cx - 6:.1f}" y1="{cy - 18:.1f}" x2="{cx - 2:.1f}" y2="{cy - 2:.1f}" stroke="#0072B2" stroke-width="4.0" stroke-linecap="round"/>')
        parts.append(f'<line x1="{cx - 14:.1f}" y1="{cy + 6:.1f}" x2="{cx + 6:.1f}" y2="{cy + 6:.1f}" stroke="#009E73" stroke-width="2.2"/>')

    elif sym == "well_plate":
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 15:.1f}" width="48" height="30" rx="3" fill="#FFFFFF" stroke="{stroke}" stroke-width="1.6"/>')
        colors = ["#0072B2", "#009E73", "#D55E00", "#7B4B94"]
        for r in range(3):
            for c in range(4):
                wx = cx - 16.5 + c * 11.0
                wy = cy - 8.5 + r * 8.5
                fill_c = colors[(r + c) % len(colors)] if (r + c) % 2 == 0 else "#E2E8F0"
                parts.append(f'<circle cx="{wx:.1f}" cy="{wy:.1f}" r="3.2" fill="{fill_c}" fill-opacity="0.75" stroke="{stroke}" stroke-width="0.9"/>')

    elif sym == "chromatography":
        parts.append(f'<rect x="{cx - 8:.1f}" y="{cy - 19:.1f}" width="16" height="38" rx="4" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 6.5:.1f}" y="{cy - 11:.1f}" width="13" height="5" fill="#0072B2" fill-opacity="0.75"/>')
        parts.append(f'<rect x="{cx - 6.5:.1f}" y="{cy - 2:.1f}" width="13" height="5" fill="#009E73" fill-opacity="0.75"/>')
        parts.append(f'<rect x="{cx - 6.5:.1f}" y="{cy + 7:.1f}" width="13" height="5" fill="#D55E00" fill-opacity="0.75"/>')

    elif sym == "thermocycler":
        parts.append(f'<rect x="{cx - 24:.1f}" y="{cy - 15:.1f}" width="48" height="30" rx="4" fill="#FDF2F8" stroke="#9B2C5E" stroke-width="1.6"/>')
        parts.append(f'<polyline points="{cx - 17:.1f},{cy + 7:.1f} {cx - 11:.1f},{cy - 8:.1f} {cx - 4:.1f},{cy - 8:.1f} {cx + 1:.1f},{cy + 4:.1f} {cx + 8:.1f},{cy + 4:.1f} {cx + 12:.1f},{cy - 3:.1f} {cx + 18:.1f},{cy - 3:.1f}" fill="none" stroke="#9B2C5E" stroke-width="1.8"/>')

    elif sym == "sequencer":
        # NGS / DNA Sequencer benchtop module with flow-cell window & 4-base trace
        parts.append(f'<rect x="{cx - 26:.1f}" y="{cy - 16:.1f}" width="52" height="32" rx="4" fill="#F0F9FF" stroke="#0072B2" stroke-width="1.6"/>')
        parts.append(f'<rect x="{cx - 21:.1f}" y="{cy - 11:.1f}" width="42" height="14" rx="2" fill="#0F172A"/>')
        parts.append(f'<polyline points="{cx - 18:.1f},{cy - 2:.1f} {cx - 13:.1f},{cy - 9:.1f} {cx - 8:.1f},{cy - 2:.1f} {cx - 3:.1f},{cy - 8:.1f} {cx + 2:.1f},{cy - 2:.1f}" fill="none" stroke="#34D399" stroke-width="1.5"/>')
        parts.append(f'<polyline points="{cx - 4:.1f},{cy - 2:.1f} {cx + 2:.1f},{cy - 9:.1f} {cx + 8:.1f},{cy - 2:.1f} {cx + 13:.1f},{cy - 8:.1f} {cx + 18:.1f},{cy - 2:.1f}" fill="none" stroke="#38BDF8" stroke-width="1.5"/>')
        parts.append(f'<rect x="{cx - 16:.1f}" y="{cy + 6:.1f}" width="22" height="6" rx="1.5" fill="#BAE6FD" stroke="#0072B2" stroke-width="1.0"/>')
        parts.append(f'<circle cx="{cx + 15:.1f}" cy="{cy + 9:.1f}" r="3.0" fill="#009E73"/>')

    elif sym == "sample_vial":
        parts.append(f'<path d="M {cx - 10:.1f} {cy - 16:.1f} L {cx + 10:.1f} {cy - 16:.1f} L {cx + 10:.1f} {cy + 4:.1f} L {cx:.1f} {cy + 18:.1f} L {cx - 10:.1f} {cy + 4:.1f} Z" fill="#F8FAFC" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<polygon points="{cx - 8.5:.1f},{cy + 2:.1f} {cx + 8.5:.1f},{cy + 2:.1f} {cx:.1f},{cy + 16:.1f}" fill="#34D399" fill-opacity="0.7"/>')
        parts.append(f'<rect x="{cx - 12:.1f}" y="{cy - 19:.1f}" width="24" height="4" rx="1.5" fill="#0072B2"/>')

    elif sym == "cell_culture":
        # Petri/culture dish with living cells & nuclei inside
        parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy + 4:.1f}" rx="25" ry="13" fill="#ECFDF5" stroke="#009E73" stroke-width="1.7"/>')
        parts.append(f'<ellipse cx="{cx:.1f}" cy="{cy - 1:.1f}" rx="25" ry="11" fill="#F0FDF4" fill-opacity="0.85" stroke="#009E73" stroke-width="1.4"/>')
        for dx, dy in [(-10, -1), (2, 2), (11, -2)]:
            parts.append(f'<ellipse cx="{cx + dx:.1f}" cy="{cy + dy:.1f}" rx="5.5" ry="3.2" fill="#A7F3D0" stroke="#0F766E" stroke-width="1.0"/>')
            parts.append(f'<circle cx="{cx + dx:.1f}" cy="{cy + dy:.1f}" r="1.4" fill="#0F766E"/>')

    elif sym == "membrane_zone":
        # Phospholipid bilayer schematic with transmembrane channel protein
        for hx in range(-22, 24, 7):
            parts.append(f'<circle cx="{cx + hx:.1f}" cy="{cy - 9:.1f}" r="2.6" fill="#FDE68A" stroke="#B45309" stroke-width="0.9"/>')
            parts.append(f'<circle cx="{cx + hx:.1f}" cy="{cy + 9:.1f}" r="2.6" fill="#FDE68A" stroke="#B45309" stroke-width="0.9"/>')
            parts.append(f'<line x1="{cx + hx:.1f}" y1="{cy - 6.4:.1f}" x2="{cx + hx:.1f}" y2="{cy + 6.4:.1f}" stroke="#D97706" stroke-width="0.9" stroke-dasharray="2,1"/>')
        parts.append(f'<rect x="{cx - 7:.1f}" y="{cy - 14:.1f}" width="14" height="28" rx="6" fill="#BAE6FD" stroke="#0072B2" stroke-width="1.6"/>')
        parts.append(f'<line x1="{cx:.1f}" y1="{cy - 16:.1f}" x2="{cx:.1f}" y2="{cy + 16:.1f}" stroke="#0072B2" stroke-width="1.3" stroke-dasharray="3,2"/>')

    elif sym == "protein_node":
        # Globular protein / kinase domain with active-site pocket & optional phosphorylation site
        parts.append(f'<path d="M {cx - 20:.1f} {cy:.1f} C {cx - 20:.1f} {cy - 15:.1f}, {cx - 2:.1f} {cy - 18:.1f}, {cx + 8:.1f} {cy - 11:.1f} C {cx + 22:.1f} {cy - 12:.1f}, {cx + 24:.1f} {cy + 8:.1f}, {cx + 10:.1f} {cy + 13:.1f} C {cx - 4:.1f} {cy + 18:.1f}, {cx - 20:.1f} {cy + 13:.1f}, {cx - 20:.1f} {cy:.1f} Z" fill="#EDE9FE" stroke="#7B4B94" stroke-width="1.8"/>')
        parts.append(f'<circle cx="{cx + 14:.1f}" cy="{cy - 10:.1f}" r="5.5" fill="#FEF3C7" stroke="#D97706" stroke-width="1.2"/>')
        parts.append(f'<text x="{cx + 14:.1f}" y="{cy - 7.0:.1f}" text-anchor="middle" font-size="7.5" font-weight="700" fill="#92400E">P</text>')

    elif sym == "gene_locus":
        # DNA double helix + transcription start bent arrow
        parts.append(f'<line x1="{cx - 26:.1f}" y1="{cy + 6:.1f}" x2="{cx + 26:.1f}" y2="{cy + 6:.1f}" stroke="#0072B2" stroke-width="2.0"/>')
        parts.append(f'<line x1="{cx - 26:.1f}" y1="{cy + 11:.1f}" x2="{cx + 26:.1f}" y2="{cy + 11:.1f}" stroke="#009E73" stroke-width="2.0"/>')
        for bx in range(-20, 22, 8):
            parts.append(f'<line x1="{cx + bx:.1f}" y1="{cy + 6:.1f}" x2="{cx + bx:.1f}" y2="{cy + 11:.1f}" stroke="#64748B" stroke-width="1.1"/>')
        parts.append(f'<rect x="{cx - 4:.1f}" y="{cy + 3:.1f}" width="22" height="11" rx="2" fill="#DBEAFE" stroke="#1D4ED8" stroke-width="1.3"/>')
        parts.append(f'<path d="M {cx - 8:.1f} {cy + 6:.1f} L {cx - 8:.1f} {cy - 9:.1f} L {cx + 10:.1f} {cy - 9:.1f}" fill="none" stroke="#1E293B" stroke-width="1.7"/>')
        parts.append(f'<polygon points="{cx + 15:.1f},{cy - 9:.1f} {cx + 8:.1f},{cy - 12.5:.1f} {cx + 8:.1f},{cy - 5.5:.1f}" fill="#1E293B"/>')

    else:
        # Generic technical apparatus icon
        parts.append(f'<rect x="{cx - 22:.1f}" y="{cy - 14:.1f}" width="44" height="28" rx="4" fill="#F1F5F9" stroke="{stroke}" stroke-width="1.6"/>')
        parts.append(f'<circle cx="{cx - 10:.1f}" cy="{cy:.1f}" r="5" fill="#E0F2FE" stroke="#0072B2" stroke-width="1.3"/>')
        parts.append(f'<line x1="{cx + 2:.1f}" y1="{cy - 5:.1f}" x2="{cx + 15:.1f}" y2="{cy - 5:.1f}" stroke="{stroke}" stroke-width="1.4"/>')
        parts.append(f'<line x1="{cx + 2:.1f}" y1="{cy + 1:.1f}" x2="{cx + 15:.1f}" y2="{cy + 1:.1f}" stroke="{stroke}" stroke-width="1.4"/>')
        parts.append(f'<line x1="{cx + 2:.1f}" y1="{cy + 7:.1f}" x2="{cx + 11:.1f}" y2="{cy + 7:.1f}" stroke="{stroke}" stroke-width="1.4"/>')

    return "\n".join(parts)


def render_entity_svg(
    entity: Dict[str, Any],
    x: float,
    y: float,
    w: float,
    h: float,
    palette: Dict[str, Any],
    accent_color: str = "",
) -> Tuple[str, Dict[str, Tuple[float, float]]]:
    """Render an entity group (<g>) at (x, y, w, h) and return (svg_markup, port_coords)."""
    eid = entity["id"]
    sym = resolve_symbol(entity.get("symbol", "generic_box"))
    label = entity.get("label", eid)
    sublabel = entity.get("sublabel", "")
    step_num = entity.get("step_number", "")
    count = int(entity.get("count", 1) or 1)
    params = entity.get("parameters", [])
    badges = entity.get("badges", [])
    accent = accent_color or entity.get("color") or palette["accent"]
    stroke = palette["card_stroke"]
    cx = x + w / 2.0
    cy = y + h / 2.0

    ports: Dict[str, Tuple[float, float]] = {
        "left": (x, cy),
        "right": (x + w, cy),
        "top": (cx, y),
        "bottom": (cx, y + h),
        "inlet": (x, cy),
        "outlet": (x + w, cy),
        "signal": (cx, y + h),
        "power": (cx, y),
        "exhaust": (cx, y + h),
        "center": (cx, cy),
    }

    lines: List[str] = [
        f'  <g id="entity-{xml_escape(eid)}" class="diagram-entity" data-entity-id="{xml_escape(eid)}" data-symbol="{xml_escape(sym)}" data-bbox="{x:.1f},{y:.1f},{w:.1f},{h:.1f}">'
    ]

    if sym == "decision_gate":
        pts = f"{cx:.1f},{y:.1f} {x + w:.1f},{cy:.1f} {cx:.1f},{y + h:.1f} {x:.1f},{cy:.1f}"
        inner_pts = f"{cx:.1f},{y + 4.5:.1f} {x + w - 7.5:.1f},{cy:.1f} {cx:.1f},{y + h - 4.5:.1f} {x + 7.5:.1f},{cy:.1f}"
        lines.append(f'    <polygon points="{pts}" fill="#FFFBEB" stroke="{accent}" stroke-width="2.1"/>')
        lines.append(f'    <polygon points="{inner_pts}" fill="none" stroke="{accent}" stroke-width="0.8" stroke-opacity="0.35"/>')
        if step_num:
            tw_s = max(24.0, estimate_text_width(step_num, 8.8, bold=True) + 10.0)
            lines.append(f'    <rect x="{cx - tw_s / 2:.1f}" y="{y + 7.5:.1f}" width="{tw_s:.1f}" height="15" rx="7.5" fill="{accent}"/>')
            lines.append(
                f'    <text x="{cx:.1f}" y="{y + 18.0:.1f}" text-anchor="middle" '
                f'font-size="8.8" font-weight="700" fill="#FFFFFF">{xml_escape(step_num)}</text>'
            )
        lbl_lines = wrap_text(label, w * 0.62, 10.8, bold=True, max_lines=3)
        y_shift = 7.0 if step_num else 2.0
        start_y = cy - (len(lbl_lines) - 1) * 6.8 + y_shift
        for idx, tline in enumerate(lbl_lines):
            lines.append(
                f'    <text x="{cx:.1f}" y="{start_y + idx * 13.8:.1f}" text-anchor="middle" '
                f'font-size="10.8" font-weight="700" fill="{palette["text_primary"]}">{xml_escape(tline)}</text>'
            )

    elif sym == "data_store":
        ry = 11.0
        lines.append(
            f'    <path d="M {x:.1f} {y + ry:.1f} L {x:.1f} {y + h - ry:.1f} '
            f'A {w / 2:.1f} {ry:.1f} 0 0 0 {x + w:.1f} {y + h - ry:.1f} '
            f'L {x + w:.1f} {y + ry:.1f} Z" fill="#F0F9FF" stroke="{accent}" stroke-width="1.8"/>'
        )
        lines.append(f'    <ellipse cx="{cx:.1f}" cy="{y + ry:.1f}" rx="{w / 2:.1f}" ry="{ry:.1f}" fill="#DBEAFE" stroke="{accent}" stroke-width="1.8"/>')
        lbl_lines = wrap_text(label, w - 18, 11.5, bold=True, max_lines=2)
        ty = y + ry + 20.0
        for idx, tline in enumerate(lbl_lines):
            lines.append(
                f'    <text x="{cx:.1f}" y="{ty + idx * 15.0:.1f}" text-anchor="middle" '
                f'font-size="11.5" font-weight="700" fill="{palette["text_primary"]}">{xml_escape(tline)}</text>'
            )

    elif sym in ("milestone_card", "deliverable_card", "process_step"):
        fill_bg = "#FFFDF5" if sym == "deliverable_card" else palette["card_fill"]
        border_c = accent if sym == "deliverable_card" else "#CBD5E1"
        lines.append(f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{fill_bg}" stroke="{border_c}" stroke-width="1.5"/>')
        # Crisp left accent bar
        lines.append(f'    <rect x="{x:.1f}" y="{y:.1f}" width="6" height="{h:.1f}" rx="3" fill="{accent}"/>')

        cur_y = y + 20.0
        left_x = x + 15.0
        title_max_w = w - 28.0
        if step_num:
            # Inline step tag inside top-left
            tag_w = max(24.0, estimate_text_width(step_num, 9.5, bold=True) + 12.0)
            lines.append(f'    <rect x="{left_x:.1f}" y="{y + 7:.1f}" width="{tag_w:.1f}" height="17" rx="8.5" fill="{accent}"/>')
            lines.append(
                f'    <text x="{left_x + tag_w / 2:.1f}" y="{y + 18.8:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="700" fill="#FFFFFF">{xml_escape(step_num)}</text>'
            )
            title_x = left_x + tag_w + 6.0
            title_max_w = w - (title_x - x) - 10.0
        else:
            title_x = left_x

        title_lines = wrap_text(label, title_max_w, 12.0, bold=True, max_lines=2)
        for idx, tline in enumerate(title_lines):
            tx = title_x if idx == 0 else left_x
            lines.append(
                f'    <text x="{tx:.1f}" y="{cur_y + idx * 15.5:.1f}" text-anchor="start" '
                f'font-size="12" font-weight="700" fill="{palette["text_primary"]}">{xml_escape(tline)}</text>'
            )
        cur_y += max(1, len(title_lines)) * 15.5 + 3.0

        if sublabel:
            sub_lines = wrap_text(sublabel, w - 26.0, 10.0, bold=False, max_lines=4)
            for sline in sub_lines:
                lines.append(
                    f'    <text x="{left_x:.1f}" y="{cur_y:.1f}" text-anchor="start" '
                    f'font-size="10" fill="{palette["text_secondary"]}">{xml_escape(sline)}</text>'
                )
                cur_y += 13.5

        pill_items = [p["raw"] for p in params] + badges
        if pill_items:
            pill_text = " · ".join(pill_items[:3])
            max_pill_w = w - 24.0
            if estimate_text_width(pill_text, 9.2, bold=True) > max_pill_w - 20.0:
                pill_text = wrap_text(pill_text, max_pill_w - 20.0, 9.2, bold=True, max_lines=1)[0]
            pw = min(max_pill_w, estimate_text_width(pill_text, 9.2, bold=True) + 22.0)
            py = min(y + h - 23.0, cur_y + 1.0)
            lines.append(f'    <rect x="{left_x:.1f}" y="{py:.1f}" width="{pw:.1f}" height="18.5" rx="4.5" fill="{palette["badge_bg"]}" stroke="{palette["badge_stroke"]}" stroke-width="0.9"/>')
            lines.append(
                f'    <text x="{left_x + pw / 2:.1f}" y="{py + 12.6:.1f}" text-anchor="middle" '
                f'font-size="9.2" font-weight="600" fill="{palette["badge_text"]}">{xml_escape(pill_text)}</text>'
            )

    else:
        # Scientific Apparatus / Wet-Lab Instrument Module with crisp vector glyph + label + param badge
        lines.append(f'    <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{palette["card_fill"]}" stroke="{stroke}" stroke-width="1.4"/>')
        # Subtle top accent rule
        lines.append(f'    <line x1="{x + 8:.1f}" y1="{y + 0.8:.1f}" x2="{x + w - 8:.1f}" y2="{y + 0.8:.1f}" stroke="{accent}" stroke-width="2.6" stroke-linecap="round"/>')

        icon_cy = y + 30.0
        lines.append('    <g class="symbol-glyph">')
        lines.append("      " + _draw_apparatus_icon(sym, cx, icon_cy, stroke, accent).replace("\n", "\n      "))
        lines.append("    </g>")

        # Entity title
        lbl_lines = wrap_text(label, w - 16.0, 11.5, bold=True, max_lines=2)
        text_y = y + 65.0
        for idx, tline in enumerate(lbl_lines):
            lines.append(
                f'    <text x="{cx:.1f}" y="{text_y + idx * 14.0:.1f}" text-anchor="middle" '
                f'font-size="11.5" font-weight="700" fill="{palette["text_primary"]}">{xml_escape(tline)}</text>'
            )
        next_y = text_y + len(lbl_lines) * 14.0

        if sublabel:
            sub_lines = wrap_text(sublabel, w - 16.0, 9.5, bold=False, max_lines=1)
            if sub_lines:
                lines.append(
                    f'    <text x="{cx:.1f}" y="{next_y:.1f}" text-anchor="middle" '
                    f'font-size="9.5" fill="{palette["text_muted"]}">{xml_escape(sub_lines[0])}</text>'
                )
                next_y += 13.0

        if params:
            p_str = " | ".join(p["raw"] for p in params[:2])
            p_max_w = w - 12.0
            if estimate_text_width(p_str, 9.3, bold=True) > p_max_w - 20.0:
                p_str = wrap_text(p_str, p_max_w - 20.0, 9.3, bold=True, max_lines=1)[0]
            pw = min(p_max_w, estimate_text_width(p_str, 9.3, bold=True) + 22.0)
            px = cx - pw / 2.0
            py = min(y + h - 23.0, max(next_y - 9.0, y + h - 24.0))
            lines.append(f'    <rect x="{px:.1f}" y="{py:.1f}" width="{pw:.1f}" height="18.5" rx="4.5" fill="{palette["badge_bg"]}" stroke="{palette["badge_stroke"]}" stroke-width="0.9"/>')
            lines.append(
                f'    <text x="{cx:.1f}" y="{py + 12.6:.1f}" text-anchor="middle" '
                f'font-size="9.3" font-weight="600" fill="{palette["badge_text"]}">{xml_escape(p_str)}</text>'
            )

        # Optional Step Badge at top-left corner
        if step_num:
            lines.append(f'    <circle cx="{x + 12:.1f}" cy="{y + 12:.1f}" r="10.5" fill="{palette["step_badge_bg"]}" stroke="#FFFFFF" stroke-width="1.5"/>')
            lines.append(
                f'    <text x="{x + 12:.1f}" y="{y + 15.5:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="700" fill="{palette["step_badge_text"]}">{xml_escape(step_num)}</text>'
            )

        # Optional Component Count Badge (×2, ×3) at top-right corner
        if count > 1:
            cnt_txt = f"×{count}"
            lines.append(f'    <rect x="{x + w - 28:.1f}" y="{y + 4:.1f}" width="24" height="16" rx="8" fill="#FEF3C7" stroke="#D97706" stroke-width="1.0"/>')
            lines.append(
                f'    <text x="{x + w - 16:.1f}" y="{y + 15.2:.1f}" text-anchor="middle" '
                f'font-size="9.5" font-weight="700" fill="#92400E">{xml_escape(cnt_txt)}</text>'
            )

        # Adjust optical/fluidic ports cleanly around icon center height when possible
        icon_port_y = min(y + h - 26.0, icon_cy + 4.0)
        ports["left"] = (x, icon_port_y)
        ports["right"] = (x + w, icon_port_y)
        ports["inlet"] = (x, icon_port_y)
        ports["outlet"] = (x + w, icon_port_y)

    lines.append("  </g>")
    return "\n".join(lines), ports
