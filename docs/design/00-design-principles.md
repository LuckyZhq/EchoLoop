# 00 · Design Principles

## Product positioning

EchoLoop is an editorial learning workspace for language learners. It combines close reading, listening practice, vocabulary acquisition, review and learning management. It is neither a generic AI SaaS dashboard nor a conventional ebook reader.

The interface should make language content easier to read, hear, understand and revisit. The product chrome should support those activities without competing with them.

## Approved design direction

Editorial Ink combines:
- Editorial: publication-like typography, clear hierarchy and deliberate whitespace.
- Balanced density: comfortable reading and efficient operation coexist.
- Mixed surfaces: content is mostly flat; panels remain where they clarify ownership, grouping or interaction.
- Ink accent: warm ink and graphite neutrals, paper-like light surfaces and restrained brass-like emphasis.

## Six principles

1. Content before decoration. A visual element must clarify content, state or action.
2. Typography before containers. Use type scale, alignment, whitespace and dividers before adding another card.
3. Dividers before shadows. Reserve elevation for floating or modal layers.
4. Semantic color only. Color communicates hierarchy, selection, annotation or status; it is not decoration.
5. Density follows the task. Reading pages are spacious; management lists can be denser.
6. Shared language, not identical layouts. Pages share tokens and component behavior but retain task-appropriate composition.

## Anti-patterns

Avoid:
- Large rounded cards around every section.
- Capsule-shaped ordinary buttons and navigation items.
- Nested cards inside cards without a clear interaction boundary.
- Persistent shadows on static content.
- Multiple unrelated accent colors in one view.
- Decorative gradients, oversized icons and ornamental empty-state illustrations.
- Applying one page's layout to every other page.
- Page-local arbitrary colors and radii where semantic tokens exist.

## Decision test

Before adding a visual treatment, ask:
1. Does it communicate a state, group or action?
2. Could spacing, typography or a divider communicate the same thing more simply?
3. Does it preserve reading focus and keyboard clarity?
4. Is it consistent with the semantic token system?

If the treatment adds no functional clarity, omit it.

## Product-specific priorities

- Reading: protect line length, text rhythm, bilingual hierarchy and annotation legibility.
- Listening: make playback state, current sentence and transcript navigation immediately understandable.
- Vocabulary and review: prioritize scannable rows, status and progress.
- Settings: prioritize predictable forms, grouping, descriptions and feedback.
- Library: make book covers and bibliographic information the primary content.
