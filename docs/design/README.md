# EchoLoop Editorial Ink Design System

- Version: 1.0 (audited and finalized)
- Status: Approved Design System v1.0; Phase 0 frontend audit complete (see `10-frontend-audit.md`) and foundations WCAG 2.2 AA verified.
- Product: EchoLoop
- Design direction: Editorial Ink
- Language: Chinese documentation; English token and component names.

## Purpose

This directory defines the shared visual language and interaction conventions for EchoLoop. It is the reference for future UI work, not a mandate to redesign every page identically.

## Approved direction

| Dimension | Decision |
|---|---|
| Overall style | Editorial |
| Information density | Balanced |
| Surface strategy | Mixed: content-first, panels only where useful |
| Accent direction | Ink: warm ink, graphite, paper, restrained brass |

## Read in this order

1. 00-design-principles.md — product positioning and design principles
2. 01-foundations-overview.md — token architecture and naming
3. 02-color-system.md — semantic colors and palette behavior
4. 03-typography.md — UI and reading typography
5. 04-spacing-layout-radius.md — spacing, layout, radius and elevation
6. 05-component-system.md — component contracts and states
7. 06-page-patterns.md — page families and layout guidance
8. 07-theme-system.md — theme, palette and font preferences
9. 08-interaction-accessibility.md — interaction, responsive and accessibility rules
10. 09-implementation-plan.md — implementation sequence and acceptance criteria
11. 10-frontend-audit.md — Phase 0 page/component/token inventory, visual debt and regression risks

## Project constraints observed

The current frontend is built from static HTML, CSS and JavaScript under src/echoloop/static. It uses a shared app.css and common.js. The inspected app.css is 1,669 lines and already defines CSS custom properties and data attributes for theme, palette and reading font selection.

The static directory contains 14 HTML files, app.css and common.js. Page-specific styles and theme overrides still require a complete audit before implementation.

## Important status note

Phase 0 complete frontend audit is finished (`10-frontend-audit.md`), and the Editorial Ink v1.0 color, typography, radius, elevation and theme specifications are contrast-verified and finalized. Code implementation in `src/echoloop/static/` follows Phases 2–5 of `09-implementation-plan.md`.

## Scope of this specification

This is a documentation-only deliverable. No source code, runtime behavior, user settings or existing page styles are changed by finalizing these documents.
