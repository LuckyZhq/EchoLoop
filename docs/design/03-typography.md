# 03 · Typography

## Principle

UI typography and reading typography are separate systems. A user's reading-font preference must not unexpectedly change navigation, settings, buttons or form controls.

## Font roles

| Role | Candidate stack | Usage |
|---|---|---|
| UI Sans | system sans-serif, PingFang SC, Microsoft YaHei | Navigation, controls, labels and settings |
| English Reading Serif | Newsreader, Source Serif 4, Georgia, Times New Roman | English passages and literary text |
| Chinese Reading Serif | Source Han Serif / Noto Serif CJK SC / platform serif fallback | Chinese translation and literary text |
| Book Serif | Charter, Bookerly, Cambria, Georgia | Optional book-like reading mode |
| Mono | SFMono-Regular, Consolas, monospace | Timestamps, IDs and technical values |

Font availability differs by operating system. Use robust fallback stacks and do not require a network font download for core usability.

## Candidate type scale

| Token | Size | Line height | Typical use |
|---|---:|---:|---|
| Display | 30px | 1.20 | Editorial page title where appropriate |
| H1 | 25px | 1.35 | Main page heading |
| H2 | 19px | 1.45 | Section heading |
| H3 | 16px | 1.50 | Subsection heading |
| Body | 15px | 1.70 | Standard interface content |
| Reading EN | 19px | 1.85 | English reading text |
| Reading ZH | 15px | 1.80 | Chinese translation |
| Small | 13px | 1.50 | Secondary metadata |
| Caption | 12px | 1.40 | Compact labels and hints |

These are defaults, not rigid values. Dense tables, controls and mobile reading may need context-specific adjustments.

## Hierarchy rules

- Use weight and spacing before adding color.
- Avoid using bold weight for every heading and metadata label.
- Keep metadata visibly secondary but comfortably readable.
- Use tabular numerals for durations, counts and progress values.
- Keep English and Chinese line-height settings independently configurable.
- Preserve user-configurable reading scale where it already exists.

## Reading measure

Target an English reading column of approximately 65–80 characters per line, then validate with real passages. Avoid setting a fixed width that causes clipping on smaller screens.

Bilingual text should have a stable relationship: English is the primary reading line; Chinese translation is secondary but not faint or too small. Sentence boundaries, paragraph rhythm and annotation positions must remain clear.

## Existing implementation notes (audited)

Audit of `app.css` and all 14 HTML files confirms:
- `--font`, `--serif` and `--mono` are defined on `:root`, and `data-font` (`serif`, `sans`, `book`, `mono`) updates `--serif` cleanly without affecting UI controls.
- **Confirmed consumers of `--serif`**: `.mistake-text`, `.player-page` (headings, captions, cues, lesson dialog, notes), `.review-sentence`, `.article-head h1`, `.article-toc-head h2`, `.article-body`, `.article-lesson-sentence p[lang="en"]`, and `settings.html` preview.
- **Debt to resolve**: `.player-page` (`app.css` L391) redefines `--font` locally to prepend `"Segoe UI"`. Consolidate `"Segoe UI"` into the root `--font` stack if desired and remove the `.player-page` override.
