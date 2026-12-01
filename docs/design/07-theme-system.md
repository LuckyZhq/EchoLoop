# 07 · Theme System

## Separate the preference dimensions

Keep these concepts independent:

| Dimension | Responsibility | Existing mechanism observed |
|---|---|---|
| Theme | Light or dark neutral foundation | data-theme |
| Palette | Accent family | data-palette |
| Reading font | Reading typeface selection | data-font |

Do not couple the selected palette to the user's light/dark preference or reading font.

## Theme behavior

Light and dark themes must define all semantic foundation tokens, including background, navigation, surfaces, text, muted text, borders, shadows, status colors and reading annotation colors.

Do not implement dark mode by applying a global inversion or by changing only the page background.

## Palette behavior

Ink is the intended default palette for the Editorial Ink direction. Emerald, Amber and Plum remain supported options.

Palettes should change accent-related roles only. Neutral surfaces and text remain controlled by the theme. Validate all four palettes in both themes.

## Reading font behavior

Preserve the existing Serif, Sans, Book and Mono preference values until their usage and persistence are audited. Ensure the preference applies to reading content only unless the current product explicitly documents broader behavior.

## Preference migration (audited)

Audit of `common.js` (`L5–77`) and `article.html` confirms:
1. `data-theme`, `data-palette`, `data-font`, `data-now`, `data-eyecare-palette` and `--text-scale` are initialized synchronously on `<html>` by `applyAppearance()` in `common.js`.
2. Persisted in `localStorage` under keys `appearance` (`"system"`), `colorScheme` (`"slate"`), `readingFont` (`"serif"`), `eyeCarePalette` (`"parchment"`), `textSize` (`"1"`), `nowColor` (`"green"`), and synced across tabs via `storage` and `pageshow`.
3. `article.html` independently toggles `data-eyecare="1"` via `localStorage.readingEyeCare` (`"1"` / `"0"`).
4. Migration rule: change `preferenceDefaults.colorScheme` from `"slate"` to `"ink"` (or map missing/legacy `"slate"`), preserve explicit `"emerald"`, `"amber"`, `"plum"` choices, and never clear user `localStorage`.

## Reading-specific theme (audited)

Eye-care mode is implemented as a scoped reading-surface override on `:is(.article-page, .eyecare-preview)[data-eyecare="1"]` (`app.css` L1337–1488) with 4 palettes (`parchment`, `sage`, `sepia`, `gray`) × 2 themes (`dark`, `light`). Keep this scoped architecture rather than turning eye-care into a third global theme.

Reading surfaces must still meet text contrast requirements and must not make controls or annotations ambiguous.
