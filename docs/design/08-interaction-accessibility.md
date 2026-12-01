# 08 · Interaction, Responsive Design and Accessibility

## Interaction states

All interactive controls must define:
- Default
- Hover
- Active/pressed
- Focus-visible
- Disabled
- Loading, where an operation is asynchronous
- Success/error feedback where relevant

Hover is not a substitute for focus. Keyboard focus must remain clearly visible in both themes and all palettes.

## Motion

- Use motion only to communicate state change, spatial relationship or operation progress.
- Keep ordinary transitions restrained; 120–200ms is a starting range, not a mandatory global duration.
- Avoid decorative looping animations.
- Respect prefers-reduced-motion.
- Do not animate layout in a way that disrupts reading or transcript tracking.

## Responsive behavior

Audit existing breakpoints before adding new ones. Candidate widths for review are 1200px, 900px and 640px.

Verify:
- Sidebar collapse or mobile navigation.
- Settings column stacking.
- Reading measure and bilingual text wrapping.
- Player and transcript behavior.
- Dialog and dropdown viewport fit.
- Book grid column changes.
- No unintended horizontal scrolling.

Do not solve narrow layouts by indiscriminately shrinking all text or controls.

## Accessibility baseline

Target WCAG 2.2 AA where applicable:
- Normal text contrast at least 4.5:1.
- Large text contrast at least 3:1.
- Non-text controls and meaningful graphical boundaries should have sufficient contrast.
- Every interactive control is keyboard reachable.
- Focus indicators are visible and not clipped.
- Form fields have programmatic labels.
- Status and validation feedback are announced appropriately.
- Color is never the only way to communicate state.
- Icon-only controls have accessible names.
- Motion respects reduced-motion preference.

## Content and localization

- Test long Chinese and English labels.
- Avoid fixed heights around text that may wrap.
- Preserve semantic HTML and heading order.
- Check mixed-language punctuation and line wrapping.
- Ensure focus order follows the visual and task order.

## Regression requirements

Visual work must not alter:
- API requests or payloads.
- Audio/video playback and seek behavior.
- Reading progress and annotations.
- Keyboard shortcuts.
- Theme and font preference persistence.
- Import/export behavior.
- Settings save/test flows.
- Existing route and navigation behavior.
