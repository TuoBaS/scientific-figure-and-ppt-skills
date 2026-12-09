# Scientific Symbol Library, Flow Modalities & Colorblind-Safe Palettes

## 1. Reusable Pure-Python Vector Symbols (`scripts/symbols.py`)

| Domain | Canonical Symbol IDs | Common Aliases Accepted |
|---|---|---|
| **Optics & Photonics** | `laser`, `lens`, `mirror`, `dichroic`, `beam_splitter`, `prism`, `grating`, `detector`, `spectrometer` | `light_source`, `objective`, `collimator`, `dichroic_mirror`, `beamsplitter`, `photodiode`, `ccd`, `raman`, `ftir` |
| **Fluidics, Gas & Reaction** | `gas_cylinder`, `mfc`, `pump`, `syringe_pump`, `valve`, `filter`, `reactor`, `sample_stage`, `furnace`, `cryostat`, `electrode_cell`, `microfluidic_chip`, `waste_exhaust` | `gas_tank`, `mass_flow_controller`, `vacuum_pump`, `solenoid_valve`, `cold_trap`, `chamber`, `tube_furnace`, `h_cell`, `flow_cell`, `electrolyzer`, `exhaust` |
| **Electronics & DAQ** | `power_supply`, `oscilloscope`, `daq_pc` | `potentiostat`, `dc_supply`, `scope`, `lock_in`, `pc`, `controller`, `daq` |
| **Biology & Wet-Lab** | `bioreactor`, `incubator`, `centrifuge`, `microscope`, `well_plate`, `chromatography`, `thermocycler`, `sample_vial` | `fermenter`, `shaker`, `confocal`, `sem`, `microplate`, `hplc`, `gc`, `pcr`, `tube`, `vial` |
| **Roadmap & Process** | `process_step`, `decision_gate`, `milestone_card`, `deliverable_card`, `data_store`, `generic_box` | `step`, `task`, `decision`, `gate`, `milestone`, `module`, `deliverable`, `database` |

Every apparatus symbol exposes standardized port anchors (`left`, `right`, `top`, `bottom`, `inlet`, `outlet`, `signal`, `power`, `exhaust`) aligned to the schematic glyph silhouette.

## 2. Standardized Flow Modalities (Redundant Color + Dash Encoding)

| Modality ID | Bilingual Legend Label | Stroke Color | Line Pattern | Routing Style |
|---|---|---|---|---|
| `optical_beam` | 光路 / 激光束 (Optical Beam) | `#D55E00` | Solid + warm halo | Straight optical / 90° mirror |
| `fluid_gas_flow` | 流体 / 气路 (Fluid / Gas Flow) | `#0072B2` | Solid | Obstacle-aware orthogonal |
| `material_sample` | 样品 / 物料流向 (Sample / Material Flow) | `#009E73` | Solid | Obstacle-aware orthogonal |
| `electrical_power` | 电路 / 供电 (Electrical / Power) | `#B86B00` | Long dash (`10,3`) | Obstacle-aware orthogonal |
| `control_data_signal` | 控制 / 数据信号 (Control / Data Signal) | `#7B4B94` | Medium dash (`6,4`) | Obstacle-aware orthogonal |
| `thermal_link` | 热传导 / 温控 (Thermal / Heat Transfer) | `#C0392B` | Dash-dot (`9,3,2,3`) | Obstacle-aware orthogonal |
| `mechanical_link` | 机械耦合 / 支撑 (Mechanical / Structural) | `#475569` | Dotted (`2,3`) | Obstacle-aware orthogonal |
| `workflow_sequence` | 步骤 / 阶段推进 (Process / Stage Sequence) | `#1E3A5F` | Solid | Swimlane / DAG orthogonal |
| `feedback_loop` | 闭环反馈 / 循环回流 (Feedback / Recycle Loop) | `#9B2C5E` | Dashed (`7,4`) | Outer bottom bus corridor |
| `waste_exhaust` | 尾气 / 废液排放 (Waste / Exhaust Outlet) | `#64748B` | Short dash (`4,3`) | Obstacle-aware orthogonal |

Arrowheads are drawn as explicit `<polygon>` triangles matching the modality stroke color with trimmed path ends — guaranteeing identical rendering across `rsvg-convert`, `inkscape`, `cairosvg`, Chromium, PyMuPDF, Adobe Illustrator, and PowerPoint.

## 3. Publication Palettes

- `okabe_ito` *(default)*: Colorblind-safe Okabe-Ito accents on pure white canvas with high WCAG contrast (`>= 7:1` primary text).
- `nature_clean`: Muted editorial navy/emerald/terracotta/violet tones suited to Nature-family schematics.
- `ieee_technical`: Crisp slate/cobalt engineering aesthetic suited to instrumentation and control loops.
- `bio_pastel`: Teal/cobalt/berry biomedical schematic tones suited to wet-lab protocols and assays.
