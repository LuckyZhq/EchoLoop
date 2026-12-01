# 01 · Foundations Overview

## Token architecture

Use three layers:

1. Primitive values: raw palette values and measurements.
2. Semantic tokens: roles such as background, surface, text, border and accent.
3. Component tokens: control radius, button height, reading measure and similar component-level decisions.

Components and pages should consume semantic or component tokens. Avoid repeating raw hex values across page styles.

## Naming convention

Use lowercase kebab-case CSS custom properties.

- Color: --color-ink-900, --color-paper-100 (primitive); --bg, --surface, --text, --muted, --border, --accent (semantic).
- Typography: --font-ui, --font-reading-en, --font-reading-zh, --font-mono; --text-body, --text-reading.
- Spacing: --space-1 through --space-12.
- Radius: --radius-control, --radius-card, --radius-panel, --radius-dialog, --radius-pill.
- Elevation: --shadow-menu, --shadow-dialog.
- Layout: --sidebar-width, --content-max, --reading-measure.

Existing variable names should be mapped deliberately during implementation. Do not rename them in bulk until every consumer and override has been audited.

## Existing architecture to preserve

The inspected app.css already has semantic-like variables including --bg, --nav, --surface, --surface-2, --surface-3, --text, --muted, --border, --accent, --accent-soft, --button, --button-text, --hl, --hl-strong, --word, --word-bg, --word-line, --now, --good, --bad and --warn.

It also defines --font, --serif and --mono, plus selectors using data-theme, data-palette and data-font.

The implementation should evolve this system rather than introduce a parallel token framework.

## Token ownership

- Foundations own primitive and semantic token definitions.
- Theme selectors own theme-specific semantic values.
- Palette selectors own accent-related semantic values.
- Component styles own component geometry and states.
- Page styles own only genuinely page-specific composition.
- Runtime JavaScript owns preference persistence and theme application, not visual values.

## Exceptions

A page may use a local value only when it represents content-specific data or a documented one-off requirement. Add a comment explaining the exception and avoid silently creating a new design token for a single incidental value.

## Change control

A token change can affect many pages. Before changing a shared token:
1. Search all CSS and HTML consumers.
2. Inspect light and dark themes.
3. Inspect all palette variants.
4. Check reading annotations and playback states.
5. Verify responsive layouts.
6. Record intentional visual changes in the implementation notes.
