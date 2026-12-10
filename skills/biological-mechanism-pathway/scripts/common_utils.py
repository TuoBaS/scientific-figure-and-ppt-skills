#!/usr/bin/env python3
"""Shared biological semantics, nomenclature, layout, and I/O utilities.

Pure Python 3 standard library only — zero NumPy / matplotlib / third-party hard dependencies.
Provides:
  - Atomic UTF-8 JSON & text I/O (Unix LF enforced)
  - Preinstalled CLI tool, Python package, and system font discovery
  - Biological nomenclature rules (human/mouse/rat gene italic vs protein upright, synonyms)
  - Canonical SBGN-aligned interaction semantics & causal polarity tables
  - Subcellular compartment taxonomy & physical placement constraints
  - Colorblind-safe biological palettes, continuous colormaps, and WCAG AA contrast helpers
  - Forgiving shorthand pathway_spec normalizer (reduces LLM JSON schema friction)
  - Bilingual (EN + CJK) text width estimation, wrapping, and numeric/PTM grounding utilities
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple


SKILL_VERSION = "5.0.0"

# ---------------------------------------------------------------------------
# Subcellular Compartments & Ordering (Top-to-Bottom Biological Hierarchy)
# ---------------------------------------------------------------------------
COMPARTMENT_ORDER: List[str] = [
    "extracellular",
    "plasma_membrane",
    "cytoplasm",
    "mitochondrion",
    "er",
    "golgi",
    "endosome",
    "lysosome",
    "vesicle",
    "cell_synapse",
    "nucleus",
    "phenotype",
]

ORGANELLE_COMPARTMENTS: Set[str] = {
    "mitochondrion",
    "er",
    "golgi",
    "endosome",
    "lysosome",
    "vesicle",
}

COMPARTMENT_ALIASES: Dict[str, str] = {
    "extracellular": "extracellular",
    "extracellular_space": "extracellular",
    "extracellular space": "extracellular",
    "ec": "extracellular",
    "outside": "extracellular",
    "secreted": "extracellular",
    "microenvironment": "extracellular",
    "tme": "extracellular",
    "胞外": "extracellular",
    "细胞外": "extracellular",
    "微环境": "extracellular",
    "plasma_membrane": "plasma_membrane",
    "plasma membrane": "plasma_membrane",
    "membrane": "plasma_membrane",
    "cell_membrane": "plasma_membrane",
    "cell membrane": "plasma_membrane",
    "pm": "plasma_membrane",
    "lipid_bilayer": "plasma_membrane",
    "细胞膜": "plasma_membrane",
    "质膜": "plasma_membrane",
    "跨膜": "plasma_membrane",
    "cytoplasm": "cytoplasm",
    "cytosol": "cytoplasm",
    "intracellular": "cytoplasm",
    "cytoplasmic": "cytoplasm",
    "胞质": "cytoplasm",
    "细胞质": "cytoplasm",
    "胞内": "cytoplasm",
    "mitochondrion": "mitochondrion",
    "mitochondria": "mitochondrion",
    "mito": "mitochondrion",
    "线粒体": "mitochondrion",
    "er": "er",
    "endoplasmic_reticulum": "er",
    "endoplasmic reticulum": "er",
    "内质网": "er",
    "golgi": "golgi",
    "golgi_apparatus": "golgi",
    "golgi apparatus": "golgi",
    "高尔基体": "golgi",
    "endosome": "endosome",
    "early_endosome": "endosome",
    "late_endosome": "endosome",
    "内体": "endosome",
    "lysosome": "lysosome",
    "溶酶体": "lysosome",
    "vesicle": "vesicle",
    "exosome": "vesicle",
    "autophagosome": "vesicle",
    "囊泡": "vesicle",
    "自噬体": "vesicle",
    "cell_synapse": "cell_synapse",
    "synapse": "cell_synapse",
    "immune_synapse": "cell_synapse",
    "突触": "cell_synapse",
    "nucleus": "nucleus",
    "nuclear": "nucleus",
    "nucleoplasm": "nucleus",
    "chromatin": "nucleus",
    "细胞核": "nucleus",
    "核内": "nucleus",
    "phenotype": "phenotype",
    "outcome": "phenotype",
    "biological_outcome": "phenotype",
    "cellular_outcome": "phenotype",
    "downstream_effect": "phenotype",
    "pathology": "phenotype",
    "表型": "phenotype",
    "效应": "phenotype",
    "生物学效应": "phenotype",
    "结局": "phenotype",
}

COMPARTMENT_LABELS: Dict[str, Dict[str, str]] = {
    "extracellular": {"en": "Extracellular Space", "zh": "细胞外空间 (Extracellular)"},
    "plasma_membrane": {"en": "Plasma Membrane", "zh": "细胞质膜 (Plasma Membrane)"},
    "cytoplasm": {"en": "Cytoplasm", "zh": "细胞质 (Cytoplasm)"},
    "mitochondrion": {"en": "Mitochondrion", "zh": "线粒体 (Mitochondrion)"},
    "er": {"en": "Endoplasmic Reticulum", "zh": "内质网 (ER)"},
    "golgi": {"en": "Golgi Apparatus", "zh": "高尔基体 (Golgi)"},
    "endosome": {"en": "Endosome", "zh": "内体 (Endosome)"},
    "lysosome": {"en": "Lysosome", "zh": "溶酶体 (Lysosome)"},
    "vesicle": {"en": "Vesicle", "zh": "囊泡 (Vesicle)"},
    "cell_synapse": {"en": "Cell-Cell Interface", "zh": "细胞间界面 (Synapse)"},
    "nucleus": {"en": "Nucleus", "zh": "细胞核 (Nucleus)"},
    "phenotype": {"en": "Biological Outcome", "zh": "生物学表型与效应 (Outcome)"},
}


# ---------------------------------------------------------------------------
# Biological Entity Types & Physical Placement Rules
# ---------------------------------------------------------------------------
ENTITY_TYPES: Dict[str, Dict[str, Any]] = {
    "ligand": {
        "label_en": "Ligand / Cytokine",
        "label_zh": "配体 / 细胞因子",
        "shape": "ligand_orb",
        "default_fill": "#E6F6F4",
        "default_stroke": "#0F766E",
        "text_color": "#0F3D39",
        "allowed_compartments": {"extracellular", "cytoplasm", "cell_synapse", "vesicle", "endosome"},
    },
    "receptor_rtk": {
        "label_en": "Transmembrane RTK Receptor",
        "label_zh": "跨膜受体酪氨酸激酶 (RTK)",
        "shape": "rtk_dimer",
        "default_fill": "#DBEAFE",
        "default_stroke": "#1D4ED8",
        "text_color": "#1E3A8A",
        "transmembrane": True,
        "allowed_compartments": {"plasma_membrane", "endosome", "cell_synapse"},
    },
    "receptor_gpcr": {
        "label_en": "GPCR (7-TM Receptor)",
        "label_zh": "G蛋白偶联受体 (GPCR)",
        "shape": "gpcr_7tm",
        "default_fill": "#E0E7FF",
        "default_stroke": "#4338CA",
        "text_color": "#312E81",
        "transmembrane": True,
        "allowed_compartments": {"plasma_membrane", "endosome"},
    },
    "receptor_channel": {
        "label_en": "Ion Channel / Transporter",
        "label_zh": "离子通道 / 转运蛋白",
        "shape": "ion_channel",
        "default_fill": "#CFFAFE",
        "default_stroke": "#0E7490",
        "text_color": "#164E63",
        "transmembrane": True,
        "allowed_compartments": {"plasma_membrane", "mitochondrion", "er", "lysosome", "endosome"},
    },
    "receptor": {
        "label_en": "Transmembrane Receptor",
        "label_zh": "跨膜受体",
        "shape": "receptor_cup",
        "default_fill": "#DBEAFE",
        "default_stroke": "#2563EB",
        "text_color": "#1E3A8A",
        "transmembrane": True,
        "allowed_compartments": {"plasma_membrane", "endosome", "cell_synapse", "er", "mitochondrion"},
    },
    "protein": {
        "label_en": "Protein / Signaling Node",
        "label_zh": "蛋白 / 信号分子",
        "shape": "capsule",
        "default_fill": "#EFF6FF",
        "default_stroke": "#2B6CB0",
        "text_color": "#1A365D",
        "allowed_compartments": set(COMPARTMENT_ORDER) - {"phenotype"},
    },
    "kinase": {
        "label_en": "Kinase / Signaling Enzyme",
        "label_zh": "激酶",
        "shape": "capsule",
        "default_fill": "#EBF4FF",
        "default_stroke": "#2B6CB0",
        "text_color": "#1A365D",
        "allowed_compartments": set(COMPARTMENT_ORDER) - {"phenotype"},
    },
    "enzyme": {
        "label_en": "Metabolic / Catalytic Enzyme",
        "label_zh": "催化酶",
        "shape": "hexagon",
        "default_fill": "#ECFDF5",
        "default_stroke": "#047857",
        "text_color": "#064E3B",
        "allowed_compartments": set(COMPARTMENT_ORDER) - {"phenotype"},
    },
    "complex": {
        "label_en": "Protein Complex",
        "label_zh": "蛋白复合物",
        "shape": "complex_cluster",
        "default_fill": "#EDE9FE",
        "default_stroke": "#6D28D9",
        "text_color": "#4C1D95",
        "allowed_compartments": set(COMPARTMENT_ORDER) - {"phenotype"},
    },
    "transcription_factor": {
        "label_en": "Transcription Factor",
        "label_zh": "转录因子",
        "shape": "tf_capsule",
        "default_fill": "#F3E8FF",
        "default_stroke": "#7E22CE",
        "text_color": "#581C87",
        "allowed_compartments": {"cytoplasm", "nucleus", "mitochondrion"},
    },
    "gene": {
        "label_en": "Gene / DNA Locus (italic)",
        "label_zh": "基因 / DNA 位点（斜体）",
        "shape": "dna_locus",
        "default_fill": "#EEF2FF",
        "default_stroke": "#4F46E5",
        "text_color": "#312E81",
        "italic_label": True,
        "allowed_compartments": {"nucleus", "mitochondrion"},
    },
    "mrna": {
        "label_en": "mRNA Transcript",
        "label_zh": "mRNA 转录本",
        "shape": "mrna_ribbon",
        "default_fill": "#FEF3C7",
        "default_stroke": "#B45309",
        "text_color": "#78350F",
        "allowed_compartments": {"nucleus", "cytoplasm", "er"},
    },
    "metabolite": {
        "label_en": "Metabolite / Small Molecule",
        "label_zh": "代谢物 / 小分子",
        "shape": "metabolite_hex",
        "default_fill": "#FEF9C3",
        "default_stroke": "#A16207",
        "text_color": "#713F12",
        "allowed_compartments": set(COMPARTMENT_ORDER) - {"phenotype"},
    },
    "drug": {
        "label_en": "Drug / Small-Molecule Inhibitor",
        "label_zh": "药物 / 小分子抑制剂",
        "shape": "drug_pill",
        "default_fill": "#FEE2E2",
        "default_stroke": "#B91C1C",
        "text_color": "#7F1D1D",
        "allowed_compartments": set(COMPARTMENT_ORDER) - {"phenotype"},
    },
    "cell": {
        "label_en": "Cell Type",
        "label_zh": "细胞类型",
        "shape": "cell_badge",
        "default_fill": "#F0FDF4",
        "default_stroke": "#15803D",
        "text_color": "#14532D",
        "allowed_compartments": {"extracellular", "cell_synapse", "phenotype"},
    },
    "phenotype": {
        "label_en": "Biological / Pathological Outcome",
        "label_zh": "生物学表型 / 效应",
        "shape": "outcome_card",
        "default_fill": "#F1F5F9",
        "default_stroke": "#334155",
        "text_color": "#0F172A",
        "allowed_compartments": {"phenotype", "cytoplasm", "nucleus", "mitochondrion"},
    },
}

ENTITY_TYPE_ALIASES: Dict[str, str] = {
    "ligand": "ligand",
    "cytokine": "ligand",
    "growth_factor": "ligand",
    "chemokine": "ligand",
    "hormone": "ligand",
    "antigen": "ligand",
    "配体": "ligand",
    "细胞因子": "ligand",
    "生长因子": "ligand",
    "rtk": "receptor_rtk",
    "receptor_rtk": "receptor_rtk",
    "tyrosine_kinase_receptor": "receptor_rtk",
    "gpcr": "receptor_gpcr",
    "receptor_gpcr": "receptor_gpcr",
    "7tm": "receptor_gpcr",
    "channel": "receptor_channel",
    "ion_channel": "receptor_channel",
    "receptor_channel": "receptor_channel",
    "transporter": "receptor_channel",
    "receptor": "receptor",
    "cytokine_receptor": "receptor",
    "transmembrane_receptor": "receptor",
    "membrane_receptor": "receptor",
    "受体": "receptor",
    "跨膜受体": "receptor",
    "protein": "protein",
    "signaling_protein": "protein",
    "adaptor": "protein",
    "scaffold": "protein",
    "family": "protein",
    "蛋白": "protein",
    "蛋白质": "protein",
    "kinase": "kinase",
    "phosphatase": "enzyme",
    "激酶": "kinase",
    "enzyme": "enzyme",
    "酶": "enzyme",
    "complex": "complex",
    "protein_complex": "complex",
    "heterodimer": "complex",
    "homodimer": "complex",
    "复合物": "complex",
    "tf": "transcription_factor",
    "transcription_factor": "transcription_factor",
    "转录因子": "transcription_factor",
    "gene": "gene",
    "dna": "gene",
    "promoter": "gene",
    "locus": "gene",
    "target_gene": "gene",
    "基因": "gene",
    "mrna": "mrna",
    "rna": "mrna",
    "transcript": "mrna",
    "lncrna": "mrna",
    "mirna": "mrna",
    "转录本": "mrna",
    "metabolite": "metabolite",
    "small_molecule": "metabolite",
    "lipid": "metabolite",
    "ion": "metabolite",
    "second_messenger": "metabolite",
    "ros": "metabolite",
    "代谢物": "metabolite",
    "小分子": "metabolite",
    "drug": "drug",
    "inhibitor": "drug",
    "agonist": "drug",
    "antibody": "drug",
    "compound": "drug",
    "药物": "drug",
    "抑制剂": "drug",
    "cell": "cell",
    "cell_type": "cell",
    "细胞": "cell",
    "phenotype": "phenotype",
    "outcome": "phenotype",
    "process": "phenotype",
    "biological_process": "phenotype",
    "pathology": "phenotype",
    "表型": "phenotype",
    "效应": "phenotype",
}

# ---------------------------------------------------------------------------
# SBGN-Aligned Interaction Semantics & Causal Polarity Table
# ---------------------------------------------------------------------------
INTERACTION_SPECS: Dict[str, Dict[str, Any]] = {
    "activation": {
        "polarity": "positive",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#1E3A5F",
        "ptm_badge": None,
        "label_en": "Activation / Stimulation",
        "label_zh": "激活 / 促进",
    },
    "inhibition": {
        "polarity": "negative",
        "endpoint": "tbar",
        "dashed": False,
        "color": "#C53030",
        "ptm_badge": None,
        "label_en": "Inhibition / Repression (T-bar)",
        "label_zh": "抑制 / 阻断（T 形平头）",
    },
    "phosphorylation": {
        "polarity": "positive",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#1E3A5F",
        "ptm_badge": "P",
        "label_en": "Phosphorylation (+P)",
        "label_zh": "磷酸化修饰 (+P)",
    },
    "dephosphorylation": {
        "polarity": "negative",
        "endpoint": "tbar",
        "dashed": False,
        "color": "#B83280",
        "ptm_badge": "-P",
        "label_en": "Dephosphorylation (-P)",
        "label_zh": "去磷酸化 (-P)",
    },
    "ubiquitination": {
        "polarity": "negative",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#6B46C1",
        "ptm_badge": "Ub",
        "label_en": "Ubiquitination (+Ub)",
        "label_zh": "泛素化修饰 (+Ub)",
    },
    "acetylation": {
        "polarity": "positive",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#0F766E",
        "ptm_badge": "Ac",
        "label_en": "Acetylation (+Ac)",
        "label_zh": "乙酰化修饰 (+Ac)",
    },
    "methylation": {
        "polarity": "neutral",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#9D174D",
        "ptm_badge": "Me",
        "label_en": "Methylation (+Me)",
        "label_zh": "甲基化修饰 (+Me)",
    },
    "catalysis": {
        "polarity": "positive",
        "endpoint": "open_circle",
        "dashed": False,
        "color": "#047857",
        "ptm_badge": None,
        "label_en": "Catalysis / Enzymatic Conversion",
        "label_zh": "酶促催化（空心圆端）",
    },
    "binding": {
        "polarity": "neutral",
        "endpoint": "dot_pair",
        "dashed": False,
        "color": "#4338CA",
        "ptm_badge": None,
        "label_en": "Binding / Complex Formation",
        "label_zh": "结合 / 形成复合物",
    },
    "recruitment": {
        "polarity": "positive",
        "endpoint": "chevron",
        "dashed": False,
        "color": "#2563EB",
        "ptm_badge": None,
        "label_en": "Recruitment / Docking",
        "label_zh": "募集 / 定位招募",
    },
    "translocation": {
        "polarity": "neutral",
        "endpoint": "chevron",
        "dashed": True,
        "color": "#0D7377",
        "ptm_badge": None,
        "label_en": "Translocation / Transport",
        "label_zh": "转运 / 入核转位（虚线）",
    },
    "transcription": {
        "polarity": "positive",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#4F46E5",
        "ptm_badge": None,
        "bent_promoter": True,
        "label_en": "Transcriptional Activation",
        "label_zh": "转录激活（启动子折箭）",
    },
    "cleavage": {
        "polarity": "negative",
        "endpoint": "cross_arrow",
        "dashed": True,
        "color": "#9B2C2C",
        "ptm_badge": None,
        "label_en": "Cleavage / Proteolytic Degradation",
        "label_zh": "裂解 / 蛋白酶体降解",
    },
    "feedback_negative": {
        "polarity": "negative",
        "endpoint": "tbar",
        "dashed": False,
        "color": "#C53030",
        "ptm_badge": None,
        "is_feedback": True,
        "label_en": "Negative Feedback Loop",
        "label_zh": "负反馈环路（T 形平头）",
    },
    "feedback_positive": {
        "polarity": "positive",
        "endpoint": "triangle",
        "dashed": False,
        "color": "#0F766E",
        "ptm_badge": None,
        "is_feedback": True,
        "label_en": "Positive Feedback Loop",
        "label_zh": "正反馈环路",
    },
    "hypothesized": {
        "polarity": "uncertain",
        "endpoint": "triangle",
        "dashed": True,
        "color": "#64748B",
        "ptm_badge": "?",
        "label_en": "Hypothesized / Proposed Link (?)",
        "label_zh": "假说 / 待验证连接（虚线 + ?）",
    },
}

INTERACTION_ALIASES: Dict[str, str] = {
    "activation": "activation",
    "activate": "activation",
    "activates": "activation",
    "stimulation": "activation",
    "stimulate": "activation",
    "promote": "activation",
    "promotes": "activation",
    "induce": "activation",
    "induces": "activation",
    "upregulation": "activation",
    "upregulate": "activation",
    "enhance": "activation",
    "positive": "activation",
    "激活": "activation",
    "促进": "activation",
    "上调": "activation",
    "诱导": "activation",
    "inhibition": "inhibition",
    "inhibit": "inhibition",
    "inhibits": "inhibition",
    "repression": "inhibition",
    "repress": "inhibition",
    "suppress": "inhibition",
    "suppresses": "inhibition",
    "block": "inhibition",
    "blocks": "inhibition",
    "downregulation": "inhibition",
    "downregulate": "inhibition",
    "attenuate": "inhibition",
    "negative": "inhibition",
    "抑制": "inhibition",
    "阻断": "inhibition",
    "下调": "inhibition",
    "拮抗": "inhibition",
    "phosphorylation": "phosphorylation",
    "phosphorylate": "phosphorylation",
    "phosphorylates": "phosphorylation",
    "autophosphorylation": "phosphorylation",
    "磷酸化": "phosphorylation",
    "dephosphorylation": "dephosphorylation",
    "dephosphorylate": "dephosphorylation",
    "去磷酸化": "dephosphorylation",
    "ubiquitination": "ubiquitination",
    "ubiquitinate": "ubiquitination",
    "polyubiquitination": "ubiquitination",
    "泛素化": "ubiquitination",
    "acetylation": "acetylation",
    "acetylate": "acetylation",
    "乙酰化": "acetylation",
    "methylation": "methylation",
    "methylate": "methylation",
    "甲基化": "methylation",
    "catalysis": "catalysis",
    "catalyze": "catalysis",
    "catalyzes": "catalysis",
    "enzymatic": "catalysis",
    "conversion": "catalysis",
    "convert": "catalysis",
    "produce": "catalysis",
    "催化": "catalysis",
    "转化": "catalysis",
    "binding": "binding",
    "bind": "binding",
    "binds": "binding",
    "complex_formation": "binding",
    "dimerization": "binding",
    "interaction": "binding",
    "associate": "binding",
    "结合": "binding",
    "二聚化": "binding",
    "募集": "recruitment",
    "recruitment": "recruitment",
    "recruit": "recruitment",
    "recruits": "recruitment",
    "docking": "recruitment",
    "translocation": "translocation",
    "translocate": "translocation",
    "translocates": "translocation",
    "transport": "translocation",
    "nuclear_import": "translocation",
    "import": "translocation",
    "export": "translocation",
    "trafficking": "translocation",
    "转运": "translocation",
    "入核": "translocation",
    "转位": "translocation",
    "transcription": "transcription",
    "transcribe": "transcription",
    "transcribes": "transcription",
    "express": "transcription",
    "gene_expression": "transcription",
    "转录": "transcription",
    "表达": "transcription",
    "cleavage": "cleavage",
    "cleave": "cleavage",
    "degradation": "cleavage",
    "degrade": "cleavage",
    "proteolysis": "cleavage",
    "裂解": "cleavage",
    "降解": "cleavage",
    "feedback_negative": "feedback_negative",
    "negative_feedback": "feedback_negative",
    "负反馈": "feedback_negative",
    "feedback_positive": "feedback_positive",
    "positive_feedback": "feedback_positive",
    "正反馈": "feedback_positive",
    "hypothesized": "hypothesized",
    "proposed": "hypothesized",
    "putative": "hypothesized",
    "uncertain": "hypothesized",
    "unknown": "hypothesized",
    "speculative": "hypothesized",
    "假说": "hypothesized",
    "推测": "hypothesized",
    "未知": "hypothesized",
}

PTM_BADGE_STYLES: Dict[str, Dict[str, str]] = {
    "P": {"fill": "#F59E0B", "stroke": "#92400E", "text": "#FFFFFF"},
    "-P": {"fill": "#FCE7F3", "stroke": "#9D174D", "text": "#831843"},
    "Ub": {"fill": "#7C3AED", "stroke": "#4C1D95", "text": "#FFFFFF"},
    "Ac": {"fill": "#0D9488", "stroke": "#115E59", "text": "#FFFFFF"},
    "Me": {"fill": "#DB2777", "stroke": "#831843", "text": "#FFFFFF"},
    "GTP": {"fill": "#10B981", "stroke": "#065F46", "text": "#FFFFFF"},
    "GDP": {"fill": "#94A3B8", "stroke": "#334155", "text": "#FFFFFF"},
    "?": {"fill": "#F1F5F9", "stroke": "#475569", "text": "#0F172A"},
}

# Common canonical synonym groups for duplicate-entity disambiguation checks
CANONICAL_SYNONYM_GROUPS: List[Tuple[str, Set[str]]] = [
    ("AKT1", {"AKT", "AKT1", "PKB", "PKBA", "RAC-ALPHA"}),
    ("TP53", {"TP53", "P53", "TRP53", "BCC7"}),
    ("MTOR", {"MTOR", "FRAP1", "RAFT1", "RAPT1"}),
    ("MAPK1", {"MAPK1", "ERK2", "P42MAPK"}),
    ("MAPK3", {"MAPK3", "ERK1", "P44MAPK"}),
    ("EGFR", {"EGFR", "ERBB1", "HER1"}),
    ("ERBB2", {"ERBB2", "HER2", "NEU"}),
    ("PIK3CA", {"PIK3CA", "P110ALPHA", "P110A"}),
    ("PTEN", {"PTEN", "MMAC1", "TEP1"}),
    ("NFKB", {"NFKB", "NF-KB", "NFKAPPAB", "NF-KAPPAB", "NFKB1", "RELA", "P50", "P65"}),
    ("RELA", {"RELA", "P65", "NFKB3"}),
    ("NFKB1", {"NFKB1", "P50", "P105"}),
    ("STAT3", {"STAT3", "APRF"}),
    ("MYC", {"MYC", "C-MYC", "CMYC"}),
    ("BCL2", {"BCL2", "BCL-2"}),
    ("CCND1", {"CCND1", "CYCLIN D1", "CYCLIND1"}),
    ("VEGFA", {"VEGFA", "VEGF", "VEGF-A"}),
    ("HIF1A", {"HIF1A", "HIF-1A", "HIF-1ALPHA", "HIF1ALPHA"}),
    ("TNF", {"TNF", "TNFA", "TNF-A", "TNF-ALPHA"}),
    ("IL6", {"IL6", "IL-6"}),
    ("TGFB1", {"TGFB1", "TGF-B1", "TGF-BETA1", "TGFB"}),
    ("CD274", {"CD274", "PD-L1", "PDL1", "B7-H1"}),
    ("PDCD1", {"PDCD1", "PD-1", "PD1"}),
    ("GSK3B", {"GSK3B", "GSK-3B", "GSK3BETA", "GSK-3BETA"}),
    ("FOXO3", {"FOXO3", "FOXO3A", "FKHRL1"}),
    ("CASP3", {"CASP3", "CASPASE-3", "CASPASE3"}),
    ("BECN1", {"BECN1", "BECLIN-1", "BECLIN1"}),
    ("MAP1LC3B", {"MAP1LC3B", "LC3B", "LC3-II", "LC3"}),
    ("SQSTM1", {"SQSTM1", "P62"}),
    ("NFE2L2", {"NFE2L2", "NRF2"}),
    ("KEAP1", {"KEAP1", "INRF2"}),
    ("RPS6KB1", {"RPS6KB1", "S6K1", "P70S6K", "S6K"}),
]

SYNONYM_TO_CANONICAL: Dict[str, str] = {}
for _canon, _aliases in CANONICAL_SYNONYM_GROUPS:
    for _al in _aliases:
        SYNONYM_TO_CANONICAL[_al.upper()] = _canon


# ---------------------------------------------------------------------------
# Colorblind-Safe Colormaps & WCAG Contrast Utilities
# ---------------------------------------------------------------------------
COLORMAP_STOPS: Dict[str, List[Tuple[float, Tuple[int, int, int]]]] = {
    # Diverging Blue -> Off-White -> Vermilion-Red (ColorBrewer RdBu, colorblind-safe)
    "blue_white_red": [
        (0.00, (33, 102, 172)),
        (0.25, (103, 169, 207)),
        (0.50, (247, 247, 247)),
        (0.75, (239, 138, 98)),
        (1.00, (178, 24, 43)),
    ],
    # Diverging Purple -> Off-White -> Teal (PRGn-inspired colorblind-safe)
    "purple_white_teal": [
        (0.00, (118, 42, 131)),
        (0.25, (175, 141, 195)),
        (0.50, (247, 247, 247)),
        (0.75, (127, 191, 123)),
        (1.00, (27, 120, 55)),
    ],
    # Sequential Soft Teal-Yellow-Orange-Red
    "sequential_ylorrd": [
        (0.00, (254, 249, 219)),
        (0.35, (254, 204, 92)),
        (0.70, (240, 113, 64)),
        (1.00, (189, 0, 38)),
    ],
    # Sequential Soft Blue
    "sequential_blues": [
        (0.00, (239, 246, 255)),
        (0.35, (147, 197, 253)),
        (0.70, (59, 130, 246)),
        (1.00, (30, 58, 138)),
    ],
}


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    s = hex_color.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return (240, 244, 248)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (240, 244, 248)


def rgb_to_hex(rgb: Tuple[int, int, int]) -> str:
    r, g, b = (max(0, min(255, int(round(c)))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    def _lin(c: int) -> float:
        v = c / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def wcag_contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = relative_luminance(fg_hex)
    l2 = relative_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def pick_readable_text_color(bg_hex: str, dark: str = "#0F172A", light: str = "#FFFFFF") -> str:
    return dark if wcag_contrast_ratio(dark, bg_hex) >= wcag_contrast_ratio(light, bg_hex) else light


def sample_colormap(value: float, vmin: float, vmax: float, palette: str = "blue_white_red") -> str:
    stops = COLORMAP_STOPS.get(palette, COLORMAP_STOPS["blue_white_red"])
    if vmax <= vmin:
        t = 0.5
    else:
        t = max(0.0, min(1.0, (float(value) - float(vmin)) / (float(vmax) - float(vmin))))
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t <= t1 or i == len(stops) - 2:
            span = max(1e-9, t1 - t0)
            u = max(0.0, min(1.0, (t - t0) / span))
            rgb = (
                int(round(c0[0] + u * (c1[0] - c0[0]))),
                int(round(c0[1] + u * (c1[1] - c0[1]))),
                int(round(c0[2] + u * (c1[2] - c0[2]))),
            )
            return rgb_to_hex(rgb)
    return rgb_to_hex(stops[-1][1])


def darken_hex(hex_color: str, factor: float = 0.72) -> str:
    r, g, b = hex_to_rgb(hex_color)
    return rgb_to_hex((int(r * factor), int(g * factor), int(b * factor)))


# ---------------------------------------------------------------------------
# File I/O & Environment / Font Discovery
# ---------------------------------------------------------------------------
def load_json(path: str | Path) -> Any:
    p = Path(path)
    with p.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: str | Path, data: Any, indent: int = 2) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
        f.write("\n")
    tmp.replace(p)
    return p


def save_text(path: str | Path, text: str) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text.replace("\r\n", "\n"))
    tmp.replace(p)
    return p


def detect_cli_tools() -> Dict[str, Optional[str]]:
    """Detect available CLI tools for PDF parsing, OCR, font discovery, and SVG rendering."""
    tools: Dict[str, Optional[str]] = {}
    candidates = {
        "rsvg_convert": ["rsvg-convert"],
        "inkscape": ["inkscape"],
        "chromium": ["chromium", "chromium-browser", "google-chrome", "chrome", "msedge"],
        "pdftotext": ["pdftotext"],
        "pdftoppm": ["pdftoppm"],
        "pdfinfo": ["pdfinfo"],
        "tesseract": ["tesseract"],
        "fc_list": ["fc-list"],
    }
    for key, names in candidates.items():
        found = None
        for name in names:
            path = shutil.which(name)
            if path:
                found = path
                break
        tools[key] = found

    # Check common Windows browser / Inkscape install paths if not on PATH
    if not tools.get("chromium"):
        for win_path in [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]:
            if os.path.exists(win_path):
                tools["chromium"] = win_path
                break
    if not tools.get("inkscape"):
        for win_path in [
            r"C:\Program Files\Inkscape\bin\inkscape.exe",
            r"C:\Program Files\Inkscape\inkscape.exe",
        ]:
            if os.path.exists(win_path):
                tools["inkscape"] = win_path
                break
    return tools


def detect_python_packages() -> Dict[str, bool]:
    pkgs = ["pymupdf", "fitz", "pypdf", "pdfplumber", "PIL", "cairosvg", "playwright", "lxml", "defusedxml", "yaml"]
    out: Dict[str, bool] = {}
    for p in pkgs:
        out[p] = importlib.util.find_spec(p) is not None
    return out


def discover_system_fonts() -> List[str]:
    """Return sorted list of installed font family names via fc-list if available."""
    fc = shutil.which("fc-list")
    if not fc:
        return []
    try:
        res = subprocess.run([fc, ":", "family"], capture_output=True, text=True, timeout=10)
        if res.returncode != 0:
            return []
        fams: Set[str] = set()
        for line in res.stdout.splitlines():
            for part in line.split(","):
                name = part.strip()
                if name:
                    fams.add(name)
        return sorted(fams)
    except Exception:
        return []


def build_svg_font_stack(prefer_cjk: bool = False, installed_fonts: Optional[Sequence[str]] = None) -> str:
    """Build a crisp, cross-platform SVG font-family stack (Latin + CJK)."""
    latin = ["Liberation Sans", "Arial", "Helvetica Neue", "Helvetica", "DejaVu Sans", "Noto Sans"]
    cjk = ["Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", "WenQuanYi Micro Hei", "SimHei"]
    if installed_fonts:
        inst_set = {f.lower(): f for f in installed_fonts}
        latin = [inst_set[f.lower()] for f in latin if f.lower() in inst_set] + [f for f in latin if f.lower() not in inst_set]
        cjk = [inst_set[f.lower()] for f in cjk if f.lower() in inst_set] + [f for f in cjk if f.lower() not in inst_set]
    order = (cjk[:3] + latin[:3]) if prefer_cjk else (latin[:3] + cjk[:3])
    order.append("sans-serif")
    dedup: List[str] = []
    for f in order:
        if f not in dedup:
            dedup.append(f)
    return ", ".join(f"'{f}'" if " " in f else f for f in dedup)


# ---------------------------------------------------------------------------
# Text Metrics, Bilingual Detection & Wrapping
# ---------------------------------------------------------------------------
CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")


def has_cjk(text: str) -> bool:
    return bool(CJK_RE.search(text or ""))


def estimate_text_width(text: str, font_size: float = 12.0, bold: bool = False) -> float:
    """Estimate rendered pixel width of a string (handles Latin, CJK, Greek, subscripts)."""
    if not text:
        return 0.0
    width = 0.0
    for ch in text:
        if ch in " \t":
            width += 0.30
        elif CJK_RE.match(ch) or unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 1.02
        elif ch in "ilI1|!.,;:'`":
            width += 0.32
        elif ch in "mwMW@#%&":
            width += 0.84
        elif ch.isupper():
            width += 0.68
        else:
            width += 0.56
    factor = 1.06 if bold else 1.0
    return width * font_size * factor


def wrap_label_lines(text: str, max_width: float, font_size: float = 12.0, bold: bool = False, max_lines: int = 3) -> List[str]:
    """Wrap short biological labels (EN or CJK) neatly to fit within max_width pixels."""
    s = (text or "").strip()
    if not s:
        return [""]
    if estimate_text_width(s, font_size, bold) <= max_width:
        return [s]

    # Tokenize keeping CJK characters individually splittable and Latin words intact
    tokens: List[str] = []
    buf = ""
    for ch in s:
        if CJK_RE.match(ch):
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        elif ch.isspace():
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        else:
            buf += ch
    if buf:
        tokens.append(buf)

    lines: List[str] = []
    cur = ""
    for tok in tokens:
        if tok == " " and not cur:
            continue
        cand = cur + tok
        if cur and estimate_text_width(cand.strip(), font_size, bold) > max_width:
            lines.append(cur.strip())
            cur = "" if tok == " " else tok
            if len(lines) >= max_lines - 1:
                break
        else:
            cur = cand
    rem = cur.strip()
    if rem:
        lines.append(rem)
    # If truncated before finishing tokens, append remaining trimmed gracefully
    consumed_len = sum(len(l) for l in lines)
    if len(lines) == max_lines and len(s.replace(" ", "")) > len("".join(lines).replace(" ", "")):
        # Keep up to max_lines with ellipsis only if genuinely overflowing
        last = lines[-1]
        while len(last) > 3 and estimate_text_width(last + "…", font_size, bold) > max_width:
            last = last[:-1]
        lines[-1] = last.rstrip() + "…"
    return lines[:max_lines] if lines else [s]


def xml_escape(text: str) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


# ---------------------------------------------------------------------------
# Nomenclature, Canonicalization & Biological Regex Extractors
# ---------------------------------------------------------------------------
PTM_SITE_RE = re.compile(
    r"\b(?:p-?)?(?:Ser|Thr|Tyr|Lys|Arg|His|Cys|Asn|Asp|S|T|Y|K)\s*-?\s*(\d{1,4})\b",
    re.IGNORECASE,
)
FULL_PTM_RESIDUE_RE = re.compile(
    r"\b(?:p-?)?((?:Ser|Thr|Tyr|Lys|Arg|His|Cys|Asn|Asp)\s*-?\s*\d{1,4}|[STYK]\d{2,4})\b"
)
CANONICAL_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.:/-]{1,40}$")
# Strict word-boundary matching so biological words like ectodomain/cytodomain/autodomain NEVER false-trigger!
PLACEHOLDER_RE = re.compile(r"\[FILL\b|\[TODO\b|\bTODO\b|\bTBD\b|\bPLACEHOLDER_ENTITY\b", re.IGNORECASE)

_GREEK_TO_LATIN: List[Tuple[str, str]] = [
    ("α", "alpha"), ("Α", "alpha"),
    ("β", "beta"), ("Β", "beta"),
    ("γ", "gamma"), ("Γ", "gamma"),
    ("δ", "delta"), ("Δ", "delta"),
    ("ε", "epsilon"), ("Ε", "epsilon"),
    ("κ", "kappa"), ("Κ", "kappa"),
    ("λ", "lambda"), ("Λ", "lambda"),
    ("μ", "u"), ("µ", "u"),
    ("σ", "sigma"), ("Σ", "sigma"),
    ("τ", "tau"), ("Τ", "tau"),
    ("ω", "omega"), ("Ω", "omega"),
]


def canonicalize_bio_text(text: str) -> str:
    """Normalize equivalent biological/scientific symbols, Greek letters, dashes, and units."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKC", str(text))
    # Normalize unicode dashes/minus to ASCII hyphen-minus
    s = re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]", "-", s)
    # Normalize common temperature and multiplication units
    s = s.replace("℃", "degC").replace("°C", "degC").replace("°c", "degC")
    s = s.replace("×", "x")
    for gr, lat in _GREEK_TO_LATIN:
        s = s.replace(gr, lat)
    # Normalize micro-units (e.g. ug/mL, uM, uL, um)
    s = re.sub(r"\bmicro\s*(g|m|l)\b", r"u\1", s, flags=re.IGNORECASE)
    return s


def canonicalize_compartment(raw: Optional[str], default: str = "cytoplasm") -> str:
    if not raw:
        return default
    key = str(raw).strip().lower().replace("-", "_")
    if key in COMPARTMENT_ALIASES:
        return COMPARTMENT_ALIASES[key]
    for alias, canon in COMPARTMENT_ALIASES.items():
        if alias in key:
            return canon
    return default


def canonicalize_entity_type(raw: Optional[str], default: str = "protein") -> str:
    if not raw:
        return default
    key = str(raw).strip().lower().replace("-", "_").replace(" ", "_")
    if key in ENTITY_TYPE_ALIASES:
        return ENTITY_TYPE_ALIASES[key]
    for alias, canon in ENTITY_TYPE_ALIASES.items():
        if alias in key:
            return canon
    return default


def canonicalize_interaction(raw: Optional[str], default: str = "activation") -> str:
    if not raw:
        return default
    key = str(raw).strip().lower().replace("-", "_").replace(" ", "_")
    if key in INTERACTION_ALIASES:
        return INTERACTION_ALIASES[key]
    for alias, canon in INTERACTION_ALIASES.items():
        if alias in key:
            return canon
    return default


def normalize_bio_symbol(name: str) -> str:
    """Normalize a biological symbol for synonym/grounding comparison."""
    s = canonicalize_bio_text(name or "").strip()
    s = re.sub(r"^(?:p-|phospho-|ac-|ub-|me-|cleaved[\s-]+)", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*\([^)]*\)", "", s).strip()
    return s.upper()


def _expand_synonym_candidates(label: str, aliases: Sequence[str] = ()) -> List[str]:
    """Expand a biological symbol with normalized Greek/hyphen/PTM-stripped & canonical synonym forms."""
    out: List[str] = []
    seen: Set[str] = set()

    def _add(tok: str) -> None:
        t = (tok or "").strip()
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)

    for raw in [label] + list(aliases or []):
        if not raw:
            continue
        _add(raw)
        canon_txt = canonicalize_bio_text(raw)
        _add(canon_txt)
        stripped = re.sub(r"^(?:p-|phospho-|ac-|ub-|me-|cleaved[\s-]+)", "", canon_txt, flags=re.IGNORECASE).strip()
        _add(stripped)
        no_paren = re.sub(r"\s*\([^)]*\)", "", stripped).strip()
        _add(no_paren)
        # Canonical synonym family expansion (e.g. p-AKT <-> AKT1 <-> PKB; NF-kappaB <-> NFKB)
        canon_key = lookup_canonical_synonym(raw)
        if canon_key:
            for cname, grp in CANONICAL_SYNONYM_GROUPS:
                if cname == canon_key:
                    _add(cname)
                    for member in grp:
                        _add(member)
    return out


def lookup_canonical_synonym(name: str) -> Optional[str]:
    norm = normalize_bio_symbol(name)
    if norm in SYNONYM_TO_CANONICAL:
        return SYNONYM_TO_CANONICAL[norm]
    compact = re.sub(r"[\s_-]+", "", norm)
    return SYNONYM_TO_CANONICAL.get(compact)


def format_species_gene_protein_advisory(label: str, entity_type: str, species: str = "human") -> Optional[str]:
    """Return an advisory string if gene/protein casing conflicts with standard species conventions."""
    if not label or has_cjk(label):
        return None
    clean = re.sub(r"^(?:p-|phospho-)", "", label.strip(), flags=re.IGNORECASE)
    clean = re.sub(r"\s*\([^)]*\)", "", clean).strip()
    if not re.match(r"^[A-Za-z][A-Za-z0-9-]{1,14}$", clean):
        return None
    sp = (species or "human").lower()
    if entity_type == "gene":
        if sp == "human" and not clean.isupper() and any(c.islower() for c in clean):
            return f"Human gene '{label}' is conventionally ALL-CAPS italic (e.g., {clean.upper()})."
        if sp in ("mouse", "rat") and clean.isupper() and len(clean) >= 3:
            return f"Mouse/rat gene '{label}' is conventionally Title-case italic (e.g., {clean[0].upper() + clean[1:].lower()})."
    return None


def extract_ptm_residues(text: str) -> List[str]:
    """Extract residue tags like Ser473, Thr308, Tyr705, S473, Y705 from text."""
    out: List[str] = []
    for m in FULL_PTM_RESIDUE_RE.finditer(text or ""):
        tok = re.sub(r"\s*-\s*|\s+", "", m.group(1))
        if tok not in out:
            out.append(tok)
    return out


def normalize_ptm_residue(res: str) -> str:
    """Normalize Ser473 / S473 / Ser-473 -> SER473 for matching."""
    t = re.sub(r"[\s-]+", "", (res or "").strip()).upper()
    m = re.match(r"^(SER|THR|TYR|LYS|ARG|HIS|CYS|ASN|ASP|S|T|Y|K)(\d+)$", t)
    if not m:
        return t
    aa, pos = m.group(1), m.group(2)
    aa_map = {"S": "SER", "T": "THR", "Y": "TYR", "K": "LYS"}
    return f"{aa_map.get(aa, aa)}{pos}"


def significance_stars(p_value: Optional[float]) -> str:
    if p_value is None:
        return ""
    try:
        p = float(p_value)
    except (TypeError, ValueError):
        return ""
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


# ---------------------------------------------------------------------------
# Tolerant Shorthand Normalizer for pathway_spec.json
# ---------------------------------------------------------------------------
def _safe_slug(text: str, prefix: str = "id") -> str:
    s = re.sub(r"[^A-Za-z0-9_]+", "_", (text or "").strip().lower()).strip("_")
    return s[:36] if s else prefix


def normalize_pathway_spec(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize forgiving LLM shorthand variants into canonical pathway_spec structure.

    Accepts aliases like:
      - nodes / entities
      - edges / interactions / links / relations
      - from/to or source/target
      - type / entity_type / interaction / relation
      - ptm as string ('P:Ser473') or list of dicts
      - evidence / source_locator / provenance
    """
    spec: Dict[str, Any] = dict(raw or {})

    spec["case_id"] = str(spec.get("case_id") or spec.get("id") or "pathway_case").strip()
    spec["mode"] = str(spec.get("mode") or "create").strip().lower()
    if spec["mode"] not in ("create", "edit"):
        spec["mode"] = "edit" if spec.get("starting_svg") or spec.get("edit_operations") else "create"

    spec["title"] = str(spec.get("title") or spec.get("pathway_name") or "Biological Mechanism and Signaling Pathway").strip()
    spec["subtitle"] = str(spec.get("subtitle") or spec.get("description") or "").strip()
    spec["species"] = str(spec.get("species") or "human").strip().lower()
    spec["language"] = str(spec.get("language") or ("zh" if has_cjk(spec["title"]) else "en")).strip().lower()
    spec["orientation"] = str(spec.get("orientation") or "top_to_bottom").strip().lower()
    spec["theme"] = str(spec.get("theme") or "biorender_clean").strip().lower()

    # Canvas size defaults
    canvas = spec.get("canvas") if isinstance(spec.get("canvas"), dict) else {}
    spec["canvas"] = {
        "width": int(canvas.get("width") or 1440),
        "height": int(canvas.get("height") or 0),  # 0 => auto-computed based on compartments/tiers
        "dpi": int(canvas.get("dpi") or 300),
    }

    # Normalize entities
    raw_entities = spec.get("entities") or spec.get("nodes") or []
    entities: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    for idx, item in enumerate(raw_entities):
        if isinstance(item, str):
            item = {"label": item}
        if not isinstance(item, dict):
            continue
        label = str(item.get("label") or item.get("name") or item.get("symbol") or item.get("id") or f"Entity_{idx+1}").strip()
        eid = str(item.get("id") or _safe_slug(label, f"e{idx+1}")).strip()
        base_id = eid
        k = 2
        while eid in seen_ids:
            eid = f"{base_id}_{k}"
            k += 1
        seen_ids.add(eid)

        etype = canonicalize_entity_type(item.get("entity_type") or item.get("type") or item.get("kind") or "protein")
        comp_raw = item.get("compartment") or item.get("location") or item.get("subcellular_location")
        if not comp_raw:
            if etype in ("receptor", "receptor_rtk", "receptor_gpcr", "receptor_channel"):
                comp_raw = "plasma_membrane"
            elif etype == "gene":
                comp_raw = "nucleus"
            elif etype == "ligand":
                comp_raw = "extracellular"
            elif etype == "phenotype":
                comp_raw = "phenotype"
            else:
                comp_raw = "cytoplasm"
        comp = canonicalize_compartment(comp_raw)

        # Normalize PTMs
        raw_ptms = item.get("ptms") or item.get("ptm") or []
        if isinstance(raw_ptms, str):
            raw_ptms = [raw_ptms]
        elif isinstance(raw_ptms, dict):
            raw_ptms = [raw_ptms]
        ptms: List[Dict[str, str]] = []
        for p in raw_ptms:
            if isinstance(p, str):
                parts = p.split(":", 1)
                if len(parts) == 2:
                    ptms.append({"type": parts[0].strip(), "site": parts[1].strip()})
                else:
                    tok = p.strip()
                    if tok in PTM_BADGE_STYLES:
                        ptms.append({"type": tok, "site": ""})
                    else:
                        ptms.append({"type": "P", "site": tok})
            elif isinstance(p, dict):
                ptms.append({
                    "type": str(p.get("type") or p.get("badge") or "P").strip(),
                    "site": str(p.get("site") or p.get("residue") or "").strip(),
                })

        # Normalize aliases & subunits
        aliases = item.get("aliases") or item.get("synonyms") or []
        if isinstance(aliases, str):
            aliases = [a.strip() for a in aliases.split(",") if a.strip()]
        members = item.get("members") or item.get("subunits") or []
        if isinstance(members, str):
            members = [m.strip() for m in members.split(",") if m.strip()]

        # Normalize data values
        data_vals = dict(item.get("data") or {})
        for dk in ("log2fc", "expression", "fold_change", "p_value", "fdr", "timepoint", "value", "ic50", "unit"):
            if dk in item and item[dk] is not None and dk not in data_vals:
                data_vals[dk] = item[dk]

        prov = item.get("provenance") or item.get("evidence") or item.get("source") or {}
        if isinstance(prov, str):
            prov = {"source_file": prov, "locator": prov, "quote": ""}
        elif not isinstance(prov, dict):
            prov = {}

        entities.append({
            "id": eid,
            "label": label,
            "subtitle": str(item.get("subtitle") or item.get("note") or "").strip(),
            "entity_type": etype,
            "compartment": comp,
            "species": str(item.get("species") or spec["species"]).strip().lower(),
            "canonical_id": str(item.get("canonical_id") or item.get("uniprot_id") or item.get("hgnc_id") or "").strip(),
            "aliases": [str(a).strip() for a in aliases if str(a).strip()],
            "members": [str(m).strip() for m in members if str(m).strip()],
            "ptms": ptms,
            "data": data_vals,
            "evidence_strength": str(item.get("evidence_strength") or "verified").strip().lower(),
            "provenance": {
                "source_file": str(prov.get("source_file") or prov.get("file") or "").strip(),
                "locator": str(prov.get("locator") or prov.get("page") or prov.get("section") or "").strip(),
                "quote": str(prov.get("quote") or prov.get("snippet") or "").strip(),
            },
            "tier": item.get("tier"),
            "lane": item.get("lane"),
            "x": item.get("x"),
            "y": item.get("y"),
            "fill": item.get("fill") or item.get("color"),
            "stroke": item.get("stroke"),
        })
    spec["entities"] = entities
    id_by_label = {e["label"].lower(): e["id"] for e in entities}

    # Normalize interactions / edges
    raw_edges = spec.get("interactions") or spec.get("edges") or spec.get("links") or spec.get("relations") or []
    interactions: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_edges):
        if not isinstance(item, dict):
            continue
        src = str(item.get("source") or item.get("from") or item.get("src") or "").strip()
        tgt = str(item.get("target") or item.get("to") or item.get("dst") or "").strip()
        if src not in seen_ids and src.lower() in id_by_label:
            src = id_by_label[src.lower()]
        if tgt not in seen_ids and tgt.lower() in id_by_label:
            tgt = id_by_label[tgt.lower()]

        raw_kind = item.get("interaction") or item.get("type") or item.get("relation") or item.get("kind") or "activation"
        itype = canonicalize_interaction(raw_kind)

        ev_str = str(item.get("evidence_strength") or item.get("confidence_level") or ("hypothesized" if itype == "hypothesized" else "verified")).strip().lower()
        if ev_str in ("proposed", "putative", "speculative", "uncertain", "unknown", "hypothesis"):
            ev_str = "hypothesized"
        elif ev_str in ("confirmed", "experimental", "direct", "established", "strong", "high"):
            ev_str = "verified"

        # Preserve explicit polarity if user marks a hypothesized inhibition vs activation
        polarity = str(item.get("polarity") or INTERACTION_SPECS.get(itype, {}).get("polarity", "positive")).strip().lower()

        prov = item.get("provenance") or item.get("evidence") or {}
        if isinstance(prov, str):
            prov = {"source_file": prov, "locator": prov, "quote": ""}
        elif not isinstance(prov, dict):
            prov = {}

        ptm_site = str(item.get("ptm_site") or item.get("site") or item.get("residue") or "").strip()
        weight = item.get("weight") if item.get("weight") is not None else item.get("confidence")

        interactions.append({
            "id": str(item.get("id") or f"edge_{idx+1}").strip(),
            "source": src,
            "target": tgt,
            "interaction": itype,
            "polarity": polarity,
            "label": str(item.get("label") or "").strip(),
            "ptm_site": ptm_site,
            "evidence_strength": ev_str,
            "weight": weight,
            "is_feedback": bool(item.get("is_feedback") or itype in ("feedback_negative", "feedback_positive")),
            "provenance": {
                "source_file": str(prov.get("source_file") or prov.get("file") or "").strip(),
                "locator": str(prov.get("locator") or prov.get("page") or prov.get("section") or "").strip(),
                "quote": str(prov.get("quote") or prov.get("snippet") or "").strip(),
            },
        })
    spec["interactions"] = interactions

    # Compartments list: explicit or auto-derived from entities in canonical biological order
    raw_comps = spec.get("compartments") or []
    comps: List[str] = []
    if isinstance(raw_comps, list):
        for c in raw_comps:
            cname = canonicalize_compartment(c.get("id") if isinstance(c, dict) else str(c))
            if cname not in comps:
                comps.append(cname)
    for e in entities:
        if e["compartment"] not in comps:
            comps.append(e["compartment"])
    # Ensure cytoplasm exists if organelles or plasma_membrane+nucleus exist
    if any(c in ORGANELLE_COMPARTMENTS for c in comps) and "cytoplasm" not in comps:
        comps.append("cytoplasm")
    if "plasma_membrane" in comps and "nucleus" in comps and "cytoplasm" not in comps:
        comps.append("cytoplasm")
    comps = sorted(set(comps), key=lambda c: COMPARTMENT_ORDER.index(c) if c in COMPARTMENT_ORDER else 99)
    spec["compartments"] = comps

    # Normalize data_encoding
    de = spec.get("data_encoding") if isinstance(spec.get("data_encoding"), dict) else {}
    spec["data_encoding"] = de

    # Normalize edit_operations (for edit mode)
    raw_ops = spec.get("edit_operations") or []
    spec["edit_operations"] = raw_ops if isinstance(raw_ops, list) else []

    # Normalize legend & sources & uncertainty
    spec["legend"] = spec.get("legend") if isinstance(spec.get("legend"), dict) else {"auto": True}
    spec["sources"] = spec.get("sources") if isinstance(spec.get("sources"), list) else []
    spec["uncertainty"] = spec.get("uncertainty") if isinstance(spec.get("uncertainty"), list) else []

    return spec


# ---------------------------------------------------------------------------
# Source Grounding & Polarity Consistency Helpers
# ---------------------------------------------------------------------------
POSITIVE_VERBS_RE = re.compile(
    r"\b(activat\w*|stimulat\w*|promot\w*|induc\w*|upregulat\w*|enhanc\w*|phosphorylat\w*|increas\w*|driv\w*)\b|激活|促进|上调|诱导|增强|磷酸化",
    re.IGNORECASE,
)
NEGATIVE_VERBS_RE = re.compile(
    r"\b(inhibit\w*|repress\w*|suppress\w*|block\w*|downregulat\w*|attenuat\w*|abrogat\w*|prevent\w*|antagoniz\w*|dephosphorylat\w*|degrad\w*)\b|抑制|阻断|下调|拮抗|去磷酸化|降解",
    re.IGNORECASE,
)


def infer_quote_polarity(quote: str) -> Optional[str]:
    """Infer causal polarity ('positive', 'negative', or None if ambiguous/both) from an evidence quote."""
    if not quote:
        return None
    has_pos = bool(POSITIVE_VERBS_RE.search(quote))
    has_neg = bool(NEGATIVE_VERBS_RE.search(quote))
    if has_pos and not has_neg:
        return "positive"
    if has_neg and not has_pos:
        return "negative"
    return None


def text_contains_symbol(corpus: str, label: str, aliases: Sequence[str] = ()) -> bool:
    """Check whether an entity symbol or equivalent synonym/Greek/unit form appears in corpus."""
    if not corpus:
        return True  # No corpus provided -> defer rather than false-fail
    norm_corpus = canonicalize_bio_text(corpus)
    corpus_lower = norm_corpus.lower()
    corpus_compact = re.sub(r"[\s\-_]+", "", corpus_lower)
    candidates = _expand_synonym_candidates(label, aliases)
    for cand in candidates:
        c = canonicalize_bio_text(cand).strip()
        if not c:
            continue
        # Direct substring for CJK or multi-word labels
        if has_cjk(c) or " " in c or "/" in c:
            if c.lower() in corpus_lower:
                return True
            parts = [p.strip() for p in re.split(r"[\s/()&,+\-]+", c) if len(p.strip()) >= 3]
            if parts and any(
                re.search(rf"(?<![A-Za-z0-9]){re.escape(p)}(?![A-Za-z0-9])", norm_corpus, flags=re.IGNORECASE)
                if not has_cjk(p) else (p.lower() in corpus_lower)
                for p in parts
            ):
                return True
        else:
            core = re.sub(r"^(?:p-|phospho-)", "", c, flags=re.IGNORECASE)
            if re.search(rf"(?<![A-Za-z0-9]){re.escape(c)}(?![A-Za-z0-9])", norm_corpus, flags=re.IGNORECASE):
                return True
            if core and re.search(rf"(?<![A-Za-z0-9]){re.escape(core)}(?![A-Za-z0-9])", norm_corpus, flags=re.IGNORECASE):
                return True
            # Hyphen-insensitive match for hyphenated bio symbols (e.g. NF-kappaB <-> NFkappaB, IL-6 <-> IL6)
            if "-" in core:
                dehyph = core.replace("-", "")
                if len(dehyph) >= 3 and re.search(rf"(?<![A-Za-z0-9]){re.escape(dehyph)}(?![A-Za-z0-9])", norm_corpus, flags=re.IGNORECASE):
                    return True
            # Also match hyphenated corpus form when label omits hyphen (e.g. BCL2 <-> BCL-2, IL6 <-> IL-6)
            if len(core) >= 4 and not "-" in core and re.match(r"^[A-Za-z]+[0-9A-Za-z]*$", core):
                # Check if compact alphanumeric token exists bounded by non-alphanumerics (e.g. "IL-6" -> "il6")
                if re.search(rf"(?<![a-z0-9]){re.escape(core.lower())}(?![a-z0-9])", re.sub(r"(?<=[a-z])-(?=[a-z0-9])", "", corpus_lower)):
                    return True
    return False


def text_contains_ptm_site(corpus: str, site: str) -> bool:
    """Check whether PTM site(s) like Ser473 / S473 / Thr308/Ser473 appear in the source corpus."""
    if not corpus or not site:
        return True
    norm_corpus = canonicalize_bio_text(corpus)
    corpus_residues = {normalize_ptm_residue(r) for r in extract_ptm_residues(norm_corpus)}
    parts = [p.strip() for p in re.split(r"[/,;+&]+", site) if p.strip()]
    if not parts:
        return True
    for part in parts:
        if part.lower() in norm_corpus.lower():
            continue
        if normalize_ptm_residue(part) in corpus_residues:
            continue
        return False
    return True
