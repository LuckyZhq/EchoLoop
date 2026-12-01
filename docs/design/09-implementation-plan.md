# 09 · Implementation Plan

## Current status

Design direction is approved:
- Editorial
- Balanced information density
- Mixed surfaces
- Ink accent direction

This document records the intended design system. It does not mean the source code has been audited completely or that the proposed token values are production-final.

## Phase 0 — Complete frontend audit (Completed)

Completed on 2026-11-27 across all 14 HTML pages, `app.css` (1,669 lines) and `common.js` (848 lines).
Deliverable: [`10-frontend-audit.md`](./10-frontend-audit.md) (page inventory, component inventory, token usage map, visual debt list and regression-risk list).

## Phase 1 — Foundations v1.0 (Contrast-verified & Finalized)

Editorial Ink Light & Dark tokens, semantic status colors and reading annotations have been mathematically verified against WCAG 2.2 AA (≥ 4.5:1 across all normal text/surface pairs; Light `--muted` refined to `#626159` and `--accent` refined to `#6E5B42`).

Next execution step: apply prototype tokens in `article.html`, `settings.html` and `reading.html` in Phase 2–4 and verify in light/dark and all palettes with screenshots.

## Phase 2–5 — Implementation & Verification Status

- **Phase 2 (Token consolidation)**: Completed in `src/echoloop/static/app.css` & `common.js`. Added Editorial Ink Light/Dark tokens (`--bg`, `--nav`, `--surface*`, `--text`, `--muted`, `--border`, `--accent*`, `--button*`, `--info`), semantic radii (`--radius-badge` through `--radius-pill`), consolidated duplicate `--font`/`--series-*` definitions, fixed undefined `--ok` → `--good`, and migrated default `colorScheme` to `"ink"` while preserving `"slate"`, `"emerald"`, `"amber"`, `"plum"`.
- **Phase 3–4 (Shared components & page families)**: Normalized `.btn`, `.tabs`, `.reading-tabs`, `.workspace-link`, `.workspace-label`, `.settings-field`, `.review-type input`, `.topic-chip`, `.lesson-engine`, `.lesson-refresh`, `.goal-card`, `.article-paper` to non-capsule editorial radii; removed static `var(--panel-shadow)` from static content containers; moved `settings.html` swatch dot colors from inline `style=` to CSS.
- **Phase 5 (Regression & browser check)**: `tests/test_article_reading.py`, `tests/test_classics_web.py`, `tests/test_player_subtitle_modes.py`, `tests/test_reading_library.py`, `tests/test_periodical_recovery_frontend.py` (29 passed); headless Chrome verification across all 14 pages at 1280px & 390px confirmed zero horizontal overflow, zero static shadows, and active Editorial Ink light/dark/eye-care tokens.

Map existing variables to semantic tokens. Avoid mass replacement. Preserve compatibility while migrating consumers. Keep component geometry separate from global page values.

Deliverable: one authoritative token layer with documented legacy mappings.

## Phase 3 — Establish shared components

Normalize navigation, buttons, inputs, selects, badges, rows, sections, cards, panels, dialogs and feedback. Then define EchoLoop-specific sentence, translation, annotation, book, review and audio components.

Deliverable: component patterns and state rules used consistently by pages.

## Phase 4 — Migrate by page family

Recommended order:
1. article.html
2. settings.html
3. reading.html
4. player.html
5. home.html
6. vocab.html and wordbook.html
7. review.html, mistakes.html and sentences.html
8. goals.html, speaking.html and writing.html
9. index.html and remaining shared states

Group related pages where this reduces duplicated work, but verify each page independently.

## Phase 5 — Regression and accessibility

Check desktop and narrow widths, light/dark, all palettes, keyboard navigation, focus, reduced motion, long text, empty/loading/error states and core user workflows.

## Acceptance criteria

- No unexplained page-local colors or geometry where a semantic token exists.
- Ordinary buttons and navigation are not capsule-shaped by default.
- Static content does not receive unnecessary shadows.
- Reading typography is independent from UI typography.
- All themes and palettes remain legible.
- The three representative pages establish a coherent visual language.
- Existing behavior and user preferences are preserved.
- No new frontend framework or dependency is introduced without a separate technical justification.

## Scope control

Do not rewrite app.css wholesale at the start. Do not split CSS files solely for aesthetic reasons. Do not refactor JavaScript or backend behavior as part of a visual-only phase. Make small, reversible changes and validate each page family before proceeding.
