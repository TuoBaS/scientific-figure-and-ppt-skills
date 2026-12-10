# Scientific Symbol Library (39+), Flow Modalities (13) & Palettes

## 1. Reusable Pure-Python Vector Symbols (`scripts/symbols.py`)

| Domain | Canonical Symbol IDs | Common Aliases Accepted |
|---|---|---|
| **Optics & Photonics** | `laser`, `lens`, `mirror`, `dichroic`, `beam_splitter`, `prism`, `grating`, `detector`, `spectrometer` | `light_source`, `objective`, `collimator`, `dichroic_mirror`, `beamsplitter`, `photodiode`, `ccd`, `raman`, `ftir` |
| **Fluidics, Gas & Reaction** | `gas_cylinder`, `mfc`, `pump`, `syringe_pump`, `valve`, `filter`, `reactor`, `sample_stage`, `furnace`, `cryostat`, `electrode_cell`, `microfluidic_chip`, `waste_exhaust` | `gas_tank`, `mass_flow_controller`, `vacuum_pump`, `solenoid_valve`, `cold_trap`, `chamber`, `tube_furnace`, `h_cell`, `flow_cell`, `electrolyzer`, `exhaust` |
| **Electronics & DAQ** | `power_supply`, `oscilloscope`, `daq_pc` | `potentiostat`, `dc_supply`, `scope`, `lock_in`, `pc`, `controller`, `daq` |
| **Biology & Wet-Lab** | `bioreactor`, `incubator`, `centrifuge`, `microscope`, `well_plate`, `chromatography`, `thermocycler`, `sequencer`, `sample_vial`, `cell_culture`, `membrane_zone`, `protein_node`, `gene_locus` | `fermenter`, `shaker`, `confocal`, `microplate`, `hplc`, `pcr`, `ngs`, `illumina`, `vial`, `cell`, `petri`, `bilayer`, `receptor`, `kinase`, `enzyme`, `protein`, `dna`, `gene`, `promoter`, `mrna` |
| **Roadmap & Process** | `process_step`, `decision_gate`, `milestone_card`, `deliverable_card`, `data_store`, `generic_box` | `step`, `task`, `decision`, `gate`, `milestone`, `module`, `deliverable`, `database` |

## 2. Standardized Flow Modalities (13 Channels — Redundant Color + Line/Cap Encoding)

| Modality ID | Bilingual Legend Label | Stroke Color | Pattern / End-Cap | Routing Style |
|---|---|---|---|---|
| `optical_beam` | 光路 / 激光束 (Optical Beam) | `#D55E00` | Solid + warm halo / arrow | Straight optical / 90° |
| `fluid_gas_flow` | 流体 / 气路 (Fluid / Gas Flow) | `#0072B2` | Solid / arrow | Obstacle-aware orthogonal |
| `material_sample` | 样品 / 物料流向 (Sample / Material Flow) | `#009E73` | Solid / arrow | Obstacle-aware orthogonal |
| `electrical_power` | 电路 / 供电 (Electrical / Power) | `#B86B00` | Long dash (`10,3`) / arrow | Obstacle-aware orthogonal |
| `control_data_signal` | 控制 / 数据信号 (Control / Data Signal) | `#7B4B94` | Medium dash (`6,4`) / arrow | Obstacle-aware orthogonal |
| `thermal_link` | 热传导 / 温控 (Thermal / Heat Transfer) | `#C0392B` | Dash-dot (`9,3,2,3`) / arrow | Obstacle-aware orthogonal |
| `mechanical_link` | 机械耦合 / 支撑 (Mechanical / Structural) | `#475569` | Dotted (`2,3`) / arrow | Obstacle-aware orthogonal |
| `workflow_sequence` | 步骤 / 阶段推进 (Process / Stage Sequence) | `#1E3A5F` | Solid / arrow | Swimlane / DAG orthogonal |
| `feedback_loop` | 闭环反馈 / 循环回流 (Feedback / Recycle Loop) | `#9B2C5E` | Dashed (`7,4`) / arrow | Outer gutter bus corridor |
| `waste_exhaust` | 尾气 / 废液排放 (Waste / Exhaust Outlet) | `#64748B` | Short dash (`4,3`) / arrow | Obstacle-aware orthogonal |
| `activation` | 激活 / 促进 (Activation / Promotion) | `#009E73` | Solid / arrow (`->`) | Obstacle-aware orthogonal |
| `inhibition` | 抑制 / 阻断 (-|) (Inhibition / Blockade) | `#C0392B` | Solid / perpendicular T-bar (`-|`) | Obstacle-aware orthogonal |
| `phosphorylation` | 磷酸化修饰 (+P) (Phosphorylation +P) | `#7B4B94` | Solid / arrow + `+P` circular badge | Obstacle-aware orthogonal |

## 3. Publication Palettes

- `okabe_ito` *(default)*: Colorblind-safe Okabe-Ito accents on pure white canvas (`>= 7:1` primary text).
- `nature_clean`: Editorial navy/emerald/terracotta/violet tones suited to Nature-family schematics & roadmaps.
- `ieee_technical`: Slate/cobalt engineering aesthetic suited to instrumentation and control loops.
- `bio_pastel`: Teal/cobalt/berry biomedical tones suited to wet-lab protocols and cellular signaling pathways.
