# 04 · Spacing, Layout, Radius and Elevation

## Spacing scale

Use a 4px base unit.

| Token | Value | Typical use |
|---|---:|---|
| space-1 | 4px | Icon/text micro gap |
| space-2 | 8px | Compact control gap |
| space-3 | 12px | Dense row and control padding |
| space-4 | 16px | Standard component padding |
| space-5 | 20px | Related content groups |
| space-6 | 24px | Section spacing |
| space-8 | 32px | Major content separation |
| space-10 | 40px | Page-level separation |
| space-12 | 48px | Large editorial whitespace |

Use the nearest scale value where practical. A one-off value is acceptable when required by an existing layout or precise alignment; do not normalize every legacy value mechanically.

## Layout candidates

| Element | Initial target |
|---|---|
| Desktop sidebar | Preserve current approximately 212px as baseline |
| General content max width | 1120–1200px |
| Reading column | 680–760px, validated by character measure |
| Standard control height | 34–36px |
| Compact control height | 30–32px |
| Main page horizontal padding | Responsive, generally 18–50px |
| Settings layout | Category navigation plus main form content |

Audited width classes in `app.css`: `.wrap` (`1200px`), `.home-wrap` (`1120px`), `.vocab-wrap` (`1020px`), `.settings-wrap` (`1200px`), `.review-wrap` / `.level-wrap` (`860px`), `.player-wrap` (`1540px`), and `.article-wrap` (duplicated: `860px` at L672, overridden to `1500px` at L1489). Remove the duplicate L672 `.article-wrap` rule during Phase 2.

## Radius scale

| Token | Candidate | Usage |
|---|---:|---|
| radius-none | 0px | Flat content sections |
| radius-badge | 3px | Small status labels |
| radius-nav | 4px | Navigation items |
| radius-control | 5px | Buttons, inputs and selects |
| radius-card | 6px | Content cards where needed |
| radius-panel | 8px | Persistent independent panels |
| radius-dialog | 8px | Dialogs and modal surfaces |
| radius-pill | 999px | Switches and explicitly pill-shaped semantic controls |

Ordinary buttons and navigation items must not default to pill geometry. A capsule is allowed only where its semantics justify it.

## Elevation

- Level 0: static page and content; no shadow.
- Level 1: grouped surfaces; use background and border before shadow.
- Level 2: dropdowns, popovers and floating toolbars; subtle shadow.
- Level 3: modal dialogs; clear but restrained shadow.

Do not apply shadows to every card. Keep focus rings independent of elevation.

## Surface strategy: Mixed

Use flat typography and dividers for ordinary sections. Use a bordered or subtly contrasted panel only when it establishes a meaningful interaction boundary, persistent workspace region or independent content group.

Do not nest panels merely to create visual depth. A card is not a mandatory wrapper for every section.

## Responsive behavior (audited)

Audited breakpoints in `app.css`:
- `max-width: 1280px` (article companion panel switches to drawer)
- `max-width: 1100px` (bookshelf 4 → 3 columns)
- `max-width: 980px` (sidebar 212px → 160px; player 2-col → 1-col)
- `max-width: 700px` (sidebar collapses to top horizontal bar; settings/vocab/bookshelf stack)
- `max-width: 560px` (usage-row, review-grades, plan-task compact grid)
- `max-width: 420px` (composer actions compact spacing)
- `max-width: 350px` (hide nav icons on ultra-narrow screens)
- Feature queries: `(pointer: coarse)`, `(hover: none)`, `(prefers-reduced-motion: reduce)`

Preserve these functional breakpoints in Phase 2–4 and avoid introducing overlapping `1200px`/`900px`/`640px` duplicates.

On narrow screens:
- Collapse or transform the desktop sidebar without losing navigation access.
- Stack multi-column forms and settings sections.
- Keep reading text within the viewport and preserve comfortable line length.
- Keep player controls reachable and avoid horizontal overflow.
- Avoid reducing text size as the primary response to limited width.
