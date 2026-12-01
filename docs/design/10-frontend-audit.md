# 10 · Phase 0 Frontend Visual Audit Report

- **Audit date**: 2026-11-27
- **Scope**: `src/echoloop/static/` — all 14 HTML files, `app.css` (1,669 lines), `common.js` (848 lines)
- **Status**: Complete (Deliverable for Phase 0 of `09-implementation-plan.md`)

---

## 1. Page Inventory (14 HTML Files)

All 14 HTML files load `/static/app.css` and `/static/common.js`, have **zero `<style>` blocks**, and share the `.workspace-nav` sidebar (populated at runtime by `common.js`).

| File | Lines | `<body>` class | `<main>` class | `wordTabs` | `<dialog>` | Inline `style=` | Primary Page Family |
|---|---:|---|---|---|---:|---:|---|
| `article.html` | 1213 | `article-page` | `wrap article-wrap` | No | 2 | 0 | Reading Workspace |
| `player.html` | 864 | `player-page` | `wrap player-wrap` | No | 1 | 0 | Listening / Media |
| `reading.html` | 519 | — | `wrap home-wrap` | No | 0 | 3 | Library (Periodicals / Classics / My Articles) |
| `settings.html` | 1292 | — | `wrap settings-wrap` | No | 0 | 8 | Settings & Configuration |
| `index.html` | 327 | — | `wrap home-wrap` | No | 0 | 2 | Listening Import & Library |
| `home.html` | 138 | — | `lang-home` | No | 0 | 0 | Learning Home / Entry |
| `goals.html` | 486 | — | `wrap level-wrap` | No | 0 | 2 | Learning & Practice (Goals / Level) |
| `review.html` | 355 | — | `wrap review-wrap` | Yes | 0 | 1 | Learning & Practice (SRS Review) |
| `vocab.html` | 144 | — | `wrap vocab-wrap` | Yes | 0 | 2 | Vocabulary Management |
| `wordbook.html` | 102 | — | `wrap vocab-wrap` | Yes | 0 | 1 | Vocabulary Management |
| `sentences.html` | 62 | — | `wrap vocab-wrap` | Yes | 0 | 0 | Vocabulary Management |
| `mistakes.html` | 174 | — | `wrap vocab-wrap` | No | 0 | 1 | Vocabulary / Mistakes |
| `speaking.html` | 563 | — | `wrap home-wrap` | No | 0 | 1 | Learning & Practice |
| `writing.html` | 296 | — | `wrap home-wrap` | No | 0 | 1 | Learning & Practice |

### Inline `style=` Audit
- **Dynamic runtime values (keep as inline)**: `goals.html` (progress bar `width`), `index.html` (progress `width`), `reading.html` (`--book-color`, progress `width`), `wordbook.html` (progress `width`), `review.html` (cloze `min-width`), `writing.html` (`background:${SERIES[i]}`).
- **Visual debt inline styles (migrate to CSS classes/tokens)**:
  - `settings.html` L222–225, L235–238: 8 hardcoded hex backgrounds on `.swatch-btn` (`#3b557f`, `#1d6b53`, `#8a5314`, `#5d4585`, `#f5eedc`, `#dcebdd`, `#e8dac0`, `#e6e6e3`).
  - `index.html` L152, `mistakes.html` L83, `speaking.html` L56: spacing utilities (`margin-top:10px`, `margin-top:28px`, `margin-bottom:10px`).
  - `vocab.html` L85, L90: inline muted typography (`color:var(--muted);font-size:13px`).

---

## 2. Component Inventory

### Core Shared Components
- **Navigation Shell**: `.workspace`, `.workspace-nav`, `.workspace-label`, `.goal-card`, `.workspace-groups`, `.nav-group`, `.workspace-link`, `.workspace-recent`, `.workspace-footer`.
- **Page Headers**: `.hero`, `.page-heading`, `.section-h`.
- **Buttons**: `.btn`, `.btn.primary`, `.btn.on`, `.btn.ghost`, `.btn.primary.danger`, `.iconbtn`, `.linkbtn`.
- **Forms & Selects**: `.select-wrap` (with `@supports (appearance: base-select)` enhancement), `.settings-field`, `.settings-switch`, `.reading-form`, `.paste`.
- **Tabs & Segmented Controls**:
  - `.tabs` (used in `wordTabs` across `review`, `wordbook`, `vocab`, `sentences`).
  - `.reading-tabs` (used in `reading.html`, `speaking.html`, `writing.html`).
  - `.article-mode-segment` & `.article-segment` & `.article-size` (used in `article.html`).
  - `.player-modes` & `.caption-modes` & `.side-switch` (used in `player.html`).
- **Cards, Panels & Lists**: `.card`, `.graded-card`, `.classic-card`, `.review-card`, `.plan-card`, `.speak-card`, `.level-panel`, `.settings-section`, `.settings-row`, `.vitem`, `.chapter-row`.
- **Dialogs, Popovers & Feedback**: `.app-dialog` (dynamically created by `common.js#showDialog` + static in `article.html`/`player.html`), `.article-drawer`, `.pop` (`#pop`), `.toast` (`.toast`), `.update-bar`, `.empty`, `.lang-notice`, `.job-notice`.

### Duplicated / Divergent Patterns
1. **Sentence Analysis & Focus Panel**: `article.html` defines `.article-companion`, `.article-tabs`, `.article-lesson-sentence`, `.article-lesson-word`, `.article-lesson-foot`, `.article-focus-entry` (L1581–1613), while `player.html` defines `.app-dialog.lesson`, `.lesson-head`, `.lesson-section`, `.word-link`, `.lesson-foot`, `.focus-entry` (L463–468, L1101–1130). Same domain model, two parallel CSS implementations.
2. **Segmented Controls**: Four separate implementations (`.tabs`, `.reading-tabs`, `.article-segment`/`.article-mode-segment`, `.player-modes`/`.caption-modes`).
3. **Saved Star Indicator**: `.cue .tm .save-sent.saved` hardcodes `#af7b00` (L1281), whereas `.iconbtn.saved` and `.article-saved-star` use `var(--accent)`.

---

## 3. Token Usage Map

### Global Foundation Tokens (`app.css` L1–113)
- **Theme tokens**: `--bg`, `--nav`, `--surface`, `--surface-2`, `--surface-3`, `--text`, `--muted`, `--border`, `--word`, `--word-bg`, `--word-line`, `--now`, `--good`, `--bad`, `--warn`, `--panel-shadow`, `--floating-shadow`.
- **Palette tokens**: `--accent`, `--accent-soft`, `--button`, `--button-text`, `--hl`, `--hl-strong`.
  - Default `:root` uses a **blue-gray** baseline (`#171a20` dark / `#edf0f5` light) corresponding to `colorScheme: "slate"`.
  - Explicit palette overrides exist for `emerald`, `amber`, `plum` in both dark and light themes.
- **Typography & Geometry tokens**: `--font`, `--serif`, `--mono`, `--radius: 24px`, `--capsule: 999px`.
- **Runtime-injected token**: `--text-scale` (set on `document.documentElement.style` by `common.js`, range `0.8`–`1.8`, default `1`).

### Scoped / Duplicate / Undefined Tokens
- **Undefined variable**: `--ok` is referenced at L1663 (`var(--ok, #1f8b4c)` in `.metadata-status-badge.status-available`); global success token is `--good`.
- **Duplicate `:root` blocks**:
  - `--series-1`, `--series-2` defined at L961–962 and redefined with `--series-3` at L1152–1153.
  - `--now` defined in `:root` (L19) / `:root[data-theme="light"]` (L81) and overridden at L812–817 (`:root[data-now="green|yellow|blue"]`).
  - `--font` defined in `:root` (L27) and overridden on `.player-page` (L391, adding `"Segoe UI"`).
- **Scoped Eye-Care Tokens**: `:is(.article-page, .eyecare-preview)[data-eyecare="1"]` (L1337–1488) defines 4 palettes (`parchment` default, `sage`, `sepia`, `gray`) × 2 themes (`dark`, `light`) = 8 blocks overriding `--bg`, `--nav`, `--surface*`, `--article-paper`, `--article-panel`, `--border`, `--text`, `--muted`, `--accent*`, `--hl*`, `--word*`.

### Theme, Palette & Font Initialization (`common.js` L5–77)
- `preferenceDefaults`: `appearance: "system"`, `colorScheme: "slate"`, `readingFont: "serif"`, `eyeCarePalette: "parchment"`, `textSize: "1"`, `nowColor: "green"`.
- `applyAppearance()` writes `dataset.theme`, `--text-scale`, `dataset.now`, `dataset.palette`, `dataset.font`, `dataset.eyecarePalette` on `<html>`, listening to `matchMedia("(prefers-color-scheme: dark)")`, `pageshow`, and `storage`.
- `article.html` independently manages `data-eyecare="1"` via `storedFlag("readingEyeCare")` / `storeFlag("readingEyeCare", on)` and syncs on `storage`.

---

## 4. Visual Debt List

1. **Capsule Overuse (35 declarations)**: `var(--capsule)` (28×), `999px` (4×), `99px` (2×), `100px` (1×). Applied to all `.btn` (L238), `.workspace-link` (L155), `.workspace-label` (L140), `.settings-field :is(input, select)` (L596), `.review-type input` (L849), `.lesson-engine` / `.lesson-refresh` (L1126, L1128). Meanwhile `article.html` toolbar already uses `8px`–`9px`, creating a visible geometry mismatch.
2. **Radius Sprawl (24 distinct values)**: `var(--capsule)`, `12px` (28×), `var(--radius)`/`24px` (17×), `10px` (12×), `8px` (12×), `14px` (11×), `50%` (10×), `3px` (10×), `9px` (9×), `5px` (9×), `16px` (6×), `6px` (6×), `4px` (5×), `18px` (5×), plus one-off `20px`, `23px`, `30px`, `7px`, `2px`.
3. **Static Content Shadows**: L319 applies `var(--panel-shadow)` to `.import-panel`, `.job`, `.card`, `.study-stage`, `.transcript`, `.settings-section`; also applied to `.review-card` (L837), `.level-panel` (L889), `.plan-card` (L935), `.settings-index a[aria-current]` (L511), `.goal-card` (L1314).
4. **Hardcoded Colors Outside Token Blocks**:
   - `.nav-group-listen/words/read` (`#3b82f6`, `#f59e0b`, `#10b981`; `speak` and `write` lack `--group` and fall back to `var(--accent)`).
   - `.exam-tag[data-tag=...]` (8 hardcoded hexes L441–448).
   - `.cue .tm .save-sent.saved` (`#af7b00` L1281).
   - `.metadata-status-badge` (L1663–1668: undefined `--ok` fallback `#1f8b4c`, hardcoded `#c27803`, fallback `#c9372c`).
   - `settings.html` swatch buttons (8 inline hexes L222–225, L235–238).
   - `.app-dialog::backdrop` (`#0a0f1a59` L1094) vs `.article-drawer::backdrop` (`rgb(0 0 0 / .35)` L1502).
5. **Duplicate Selectors & Split Breakpoints**:
   - `.article-wrap` defined twice (L672 `860px` vs L1489 `1500px`).
   - 7 `max-width` breakpoints (`1280px`, `1100px`, `980px`, `700px`, `560px`, `420px`, `350px`) plus `pointer: coarse`, `hover: none`, `prefers-reduced-motion: reduce`.
6. **WCAG Contrast Gaps in v0.1 Candidates**: Initial `02-color-system.md` Light candidates `#77766E` (`--muted`) and `#806D52` (`--accent`) failed 4.5:1 on `#F3F1EA` / `#EBE9E1` / `#EAE3D6`. Corrected in Design System v1.0 (`#626159` and `#6E5B42`).

---

## 5. Regression-Risk List

1. **Preference Migration (`colorScheme`)**: Existing users without `localStorage.colorScheme` get `"slate"` from `preferenceDefaults`. Changing default to `"ink"` must preserve explicit `"emerald"`, `"amber"`, `"plum"`, and `"slate"` (if kept as legacy option or mapped cleanly) without clearing user `localStorage`.
2. **Eye-Care Mode Specificity**: `.article-page[data-eyecare="1"]` and `:root[data-theme="light"] .article-page[data-eyecare="1"]` rely on CSS cascade order and attribute specificity. Changing `:root` token structure must not break `.eyecare-preview` in `settings.html` or `tests/test_article_reading.py` assertions.
3. **Reading Font Isolation**: `data-font` modifies `--serif`. Any future refactor must not accidentally apply `--serif` to UI controls or break `.player-page` / `.article-page` / `.review-sentence` / `.mistake-text`.
4. **Native Select & Ellipsis (`index.html`)**: `.import-translator select.btn` relies on native `<select>` ellipsis + `title` (per `.ai-memory/decisions.md`). Do not break `appearance` or width constraints during button/select normalization.
5. **RTL Support**: `:root[dir="rtl"]` rules (L994–1001) isolate English LTR blocks (`.caption .en`, `.cue .en`, `.article-body`, `#list`, inputs). Preserve `direction: ltr; unicode-bidi: isolate`.
6. **Existing Test Coverage**: Automated pytest/browser suites (`test_article_reading.py`, `test_reading_phase34.py`, `test_classics_web.py`, `test_player_subtitle_modes.py`) assert layout, toolbar alignment, eye-care background colors, and theme switching.
