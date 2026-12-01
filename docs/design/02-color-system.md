# 02 · Color System

## Color concept

Editorial Ink uses warm, low-chroma neutrals. The visual identity is based on ink, graphite, paper and a restrained brass-like accent. The accent should remain quiet; it must not become a large decorative color field.

The hex values below are **WCAG 2.2 AA verified** (all normal text/surface pairs ≥ 4.5:1) for Editorial Ink v1.0.

## Light theme tokens (v1.0)

| Semantic role | Token | Value | Intended use |
|---|---|---|---|
| Background | `--bg` | `#F3F1EA` | Main application canvas |
| Navigation | `--nav` | `#EAE7DE` | Sidebar navigation canvas |
| Surface | `--surface` | `#FFFFFF` | Primary content surface |
| Surface 2 | `--surface-2` | `#EBE9E1` | Secondary surface, hover |
| Surface 3 | `--surface-3` | `#E2DFD5` | Selected or recessed surface |
| Text | `--text` | `#292923` | Primary text (12.94:1 on bg, 14.63:1 on surface) |
| Muted | `--muted` | `#626159` | Secondary text (5.51:1 on bg, 5.12:1 on surface-2) |
| Border | `--border` | `#D4D0C4` | Dividers and control borders |
| Accent | `--accent` | `#6E5B42` | Links and primary emphasis (5.74:1 on bg, 5.08:1 on accent-soft) |
| Accent soft | `--accent-soft` | `#EAE3D6` | Selected and emphasized backgrounds |
| Button | `--button` | `#514632` | Primary action background |
| Button text | `--button-text` | `#FFFFFF` | Text on primary action (9.24:1 on button) |

## Dark theme tokens (v1.0)

| Semantic role | Token | Value | Intended use |
|---|---|---|---|
| Background | `--bg` | `#252520` | Main application canvas |
| Navigation | `--nav` | `#1D1D19` | Sidebar navigation canvas |
| Surface | `--surface` | `#302F29` | Primary content surface |
| Surface 2 | `--surface-2` | `#393830` | Secondary surface and hover |
| Surface 3 | `--surface-3` | `#48463D` | Selected or recessed surface |
| Text | `--text` | `#EAE7DD` | Primary text (12.44:1 on bg, 10.85:1 on surface) |
| Muted | `--muted` | `#AAA69A` | Secondary text (6.33:1 on bg, 4.84:1 on surface-2) |
| Border | `--border` | `#48463D` | Dividers and control borders |
| Accent | `--accent` | `#C1AD8B` | Links and primary emphasis (7.05:1 on bg, 4.61:1 on accent-soft) |
| Accent soft | `--accent-soft` | `#494133` | Selected and emphasized backgrounds |
| Button | `--button` | `#C1AD8B` | Primary action background |
| Button text | `--button-text` | `#292923` | Text on primary action (6.70:1 on button) |

## Semantic status colors (v1.0)

Keep status colors distinct from the Ink accent:
- Success (`--good`): `#1F7A46` (light, 5.34:1) / `#8FD3A4` (dark, 7.69:1). Replace the undefined `--ok` reference in `.metadata-status-badge.status-available` (`app.css` L1663) with `--good`.
- Warning (`--warn`): `#8A5A00` (light, 5.93:1) / `#E7C47C` (dark, 8.05:1).
- Error (`--bad`): `#B3261E` (light, 6.54:1) / `#F2A7A0` (dark, 6.91:1).
- Informational (`--info`): `#3B557F` (light, 7.52:1) / `#9BB4D8` (dark, 6.34:1).

Status colors must be tested in both themes. Do not use accent color as a substitute for success, warning or error.

## Reading-specific colors

Keep separate semantic roles for:
- Word annotation and saved vocabulary.
- Phrase annotation.
- Current playback sentence.
- Translation or language availability notices.
- Correct and incorrect review feedback.

These roles must remain distinguishable from ordinary selected navigation and primary buttons. Test adjacent text and annotation contrast in both themes.

## Palette model

The palette dimension should affect accent-related tokens, not rewrite the entire neutral foundation.

- Ink: default Editorial Ink accent.
- Emerald: existing green accent option.
- Amber: existing warm accent option.
- Plum: existing purple accent option.

For each palette, define --accent, --accent-soft, --button, --button-text, --hl and --hl-strong. Keep --bg, --surface, --text and --border controlled by the theme unless a separately approved theme design requires otherwise.

## Migration rule (audited)

Audit of `app.css`, `common.js` and `settings.html` confirms:
- `common.js` sets `preferenceDefaults.colorScheme = "slate"` and `preferenceOptions.colorScheme` includes `slate`, `emerald`, `amber`, `plum`.
- `app.css` `:root` currently defines the `slate` blue-gray baseline, while `emerald`, `amber` and `plum` have explicit `[data-palette=...]` selectors.
- `settings.html` L222–225 hardcodes `#3b557f` inline on the first `.swatch-btn`.

During Phase 2 migration:
- Introduce `ink` as the default Editorial Ink palette (replacing the implicit `slate` default in `:root` / `preferenceDefaults`), and update `settings.html` swatch buttons to consume CSS tokens rather than inline hexes.
- Preserve explicit user choices of `emerald`, `amber` or `plum` (and optionally retain `slate` as a legacy alias if needed).
- Do not overwrite a user's stored theme or palette preference.

## Contrast and validation

Do not approve the candidate hex values by appearance alone. Verify text contrast against WCAG 2.2 AA targets: 4.5:1 for normal text and 3:1 for large text, with appropriate checks for non-text controls and focus indicators. Recheck all palette/theme combinations and reading annotations.
