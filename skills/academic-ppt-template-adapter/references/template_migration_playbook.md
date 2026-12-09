# Template Migration & Layout Adaptation Playbook

Concrete engineering rules for adapting academic slides across aspect ratios, color themes, CJK/Latin typography, complex visuals, and constrained templates.

---

## 1. Aspect-Ratio Reflow Strategies

### A. Standard `4:3` (10.0 x 7.5 in) -> Widescreen `16:9` (13.333 x 7.5 in)
- **What changes**: Horizontal width expands by `+33.3%` while vertical height stays constant.
- **Anti-pattern to avoid**: Stretching shapes by `1.333x` horizontally (distorts figures/circles and creates overly long unreadable lines of text > 100 chars wide!).
- **Correct adaptation**:
  - **Text + Single Figure**: Switch stacked or cramped layouts into clean side-by-side (`45% text | 0.28 in gutter | 52% aspect-locked figure`), exploiting the added horizontal canvas cleanly.
  - **Two-Figure Comparison**: Place side-by-side with equal aspect-locked frames and aligned captions beneath.
  - **Wide Tables**: Redistribute column widths proportionally (`0.55 * source_weight + 0.45 * text_length_weight`) across the wider `safe_content_box`, reducing line wrapping inside cells and improving vertical breathing room.
  - **Long Bullet Lists**: Convert 6+ stacked bullets into balanced `two_column` or tighten wording while maintaining `body >= 14–16 pt`.

### B. Widescreen `16:9` (13.333 x 7.5 in) -> Compact `4:3` (10.0 x 7.5 in)
- **What changes**: Horizontal width shrinks by `-25%`.
- **Anti-pattern to avoid**: Compressing font size down to `8–10 pt` or letting right-side panels clip off the right edge.
- **Correct adaptation**:
  - **Title Length**: Keep titles concise (`<= 14` English words / `<= 22` Chinese chars) so they fit in 1–2 lines clear of top-right university logos.
  - **Wide Schematics / Spectra (`aspect > 2.2`)**: Switch from `figure_right` to `figure_top` (`58% top image | 40% bottom synthesis bullets`) so axis labels stay crisp and legible.
  - **Dense Multi-Column Tables (`>= 6` columns)**: Reduce font gracefully to `10–11 pt` (`>= 9.5 pt` floor), abbreviate redundant column headers cleanly without altering numbers/units, or split an overloaded slide via `extra_slides` if within `max_slides`.

---

## 2. Branding, Logo, Header & Footer Exclusion Zones

University and conference templates routinely embed branding shapes on `slide_master` and `slide_layouts`:
- **Full-bleed background wallpaper** (`area >= 72%` of slide): treated as `background_backdrop` (NOT an obstacle; its fill color informs light/dark canvas tone).
- **Header banner** (`top <= 14% H`, `width >= 45% W`): treated as title backdrop (`header_bg_hex`). Title text sits inside it using high-contrast ink (`choose_accessible_text_color`), while body content starts strictly below `banner_bottom + margin`.
- **Top/Bottom Corner Logos & Emblems**: classified as discrete `obstacle_rects`.
  - Top-right/top-left logos clamp `title_box_in` horizontally so long titles never collide with the university crest.
  - Bottom logos shrink `safe_content_box_in` vertically and prevent custom footer/page-number textboxes from colliding with them.
- **Left/Right Sidebars**: push `safe_content_box_in` inward by `sidebar_width + 0.18 in`.
- **Verification**: `verify_and_render.py` checks EVERY output shape against EVERY detected master/layout obstacle (`logo_or_branding_occlusion` / `header_footer_collision`).

---

## 3. Dark / Light Theme Swap & Semantic Color Preservation

- **Never hardcode black text (`#000000`) onto a dark template, or dark navy text onto a dark university header banner!**
- `adapt_deck_to_template.py` reads the target template's `a:clrScheme` + master/layout fills and guarantees:
  - Body text contrast `>= 4.5:1` on canvas fill.
  - Title text contrast `>= 4.2:1` on header banner fill (if present) or canvas fill.
  - Table header foreground contrast `>= 4.5:1` on primary accent header fill.
- **Semantic data highlights**: Intentional high-saturation callout colors in source text/tables (alert red for failure/degradation, positive green for SOTA/gain, caution amber for boundary warning) are automatically mapped to high-contrast theme-safe equivalents (`preserve_semantic_colors: true`), while arbitrary chaotic colors are normalized to the target theme palette.

---

## 4. CJK + Latin Dual-Slot Typography (`a:latin` + `a:ea`)

In PowerPoint and LibreOffice Impress, setting only `run.font.name` populates `<a:latin>` while leaving `<a:ea>` unset — causing Chinese characters to fall back unpredictably on Linux containers and shifting line wraps by 15–30%!
- Always populate BOTH `<a:latin>` (e.g., `Carlito` / `Liberation Sans` / `Calibri`) and `<a:ea>` (e.g., `Noto Sans CJK SC` / `WenQuanYi Micro Hei` / `Microsoft YaHei`) when the deck contains any CJK characters.
- Query `fc-list` during preflight (`inspect_sources_and_template.py`) so chosen fonts exist in the rendering container, then confirm zero unexpected substitution in `qa_report.json["pdf_export_audit"]`.

---

## 5. Whole-Deck Batch Consistency Checklist

A classic adaptation failure is polishing Slides 1–3 while leaving Slides 4–N misaligned or unformatted. Enforce across ALL content slides `2..N`:
1. Identical `title_box_in` top/left anchor (`spread <= 0.15 in`).
2. Identical font family pair (`title_latin`/`body_latin` + `title_ea`/`body_ea`) and bounded typographic ladder (`Title 22–26 pt` > `Heading 16–18 pt` > `Body 13.5–16 pt` > `Table 10.5–12 pt` > `Footer 10 pt`).
3. Uniform footer text and slide numbers (`N / Total`) on every content slide (suppressed cleanly on cover Slide 1).
4. Zero leftover unused placeholder prompts (`Click to add text` / `单击此处添加文本`).
