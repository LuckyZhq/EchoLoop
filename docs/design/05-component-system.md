# 05 · Component System

## Component contract

Every shared component specification must define:
1. Purpose and valid use cases.
2. Structure and hierarchy.
3. Geometry and semantic tokens.
4. States: default, hover, active, focus-visible, disabled and loading where applicable.
5. Keyboard and accessibility behavior.
6. Responsive behavior.
7. Explicit anti-use cases.

A component should not be created solely to wrap content that can be expressed with existing HTML structure and spacing.

## Navigation

- Sidebar is a tool directory, not a stack of cards.
- Group headings are quiet, compact and non-interactive unless they are actual controls.
- Default links are visually flat.
- Current page uses a restrained background or a narrow leading indicator.
- Do not use full capsule backgrounds for every navigation item.
- Preserve accessible current-page semantics and keyboard focus.

## Actions

| Component | Contract |
|---|---|
| Primary Button | One dominant action per local context; solid semantic button color |
| Secondary Button | Bordered or neutral surface; lower emphasis |
| Text/Ghost Button | Low-emphasis action; hover/focus remains visible |
| Icon Button | Requires accessible name or title; compact hit area must remain usable |
| Destructive Button | Explicit destructive semantics and confirmation when needed |

Buttons use control radius, not pill radius, by default. Loading and disabled states must communicate status without relying on color alone.

## Forms

- Inputs and selects share height, border, radius and focus treatment.
- Labels remain visible; placeholders are not substitutes for labels.
- Help text and validation messages have predictable placement.
- Disabled controls remain legible.
- Password/API key fields must preserve existing security and reveal behavior.
- Form grouping should use section headings and dividers before nested cards.

## Information components

| Component | Guidance |
|---|---|
| List Row | Default pattern for settings, vocabulary and management lists |
| Section | Heading, optional description, content and divider |
| Card | Use only for an independent selectable or actionable unit |
| Panel | Use for a persistent workspace region such as transcript or analysis |
| Badge | Compact state or category marker; avoid decorative badge proliferation |
| Progress | Label, value and visual indicator; include a textual value |
| Tooltip | Supplementary help, never the only source of essential information |
| Empty State | Short explanation and one useful next action |

## Feedback components

Define consistent Toast, Dialog, Drawer, Loading, Error and Empty State patterns. Dialogs must have a clear title, close behavior, focus handling and a safe keyboard interaction model.

## EchoLoop learning components

### Sentence Block
- English sentence is the primary content.
- Translation is secondary but readable.
- Sentence number and analysis status are quiet metadata.
- Word and phrase annotations are visually distinct from current playback state.
- Avoid a large rounded card around every sentence by default.

### Translation Block
- Preserve language hierarchy and paragraph association.
- Do not reduce contrast excessively.
- Keep translation visibility and collapse state explicit.

### Word/Phrase Annotation
- Distinguish saved vocabulary, unknown words, phrase notes and current selection.
- Use semantic annotation colors, not palette accent alone.
- Preserve underline or other non-color cues where useful.

### Audio Player
- Playback, seek, speed and sentence navigation have clear grouping.
- Current playback state must be visible in both player and transcript.
- Controls must remain usable at narrow widths.

### Book Item
- Cover is the main visual anchor.
- Title, author, language/edition and reading status form a clear metadata hierarchy.
- Do not wrap every book in an oversized rounded card.

### Review Item
- Show prompt, response state, progress and feedback with a consistent hierarchy.
- Correct/incorrect state must not rely on color alone.

## Reuse rule

Before introducing a new component, search existing HTML/CSS patterns. Prefer consolidating a repeated pattern over adding a second component with nearly identical behavior.
