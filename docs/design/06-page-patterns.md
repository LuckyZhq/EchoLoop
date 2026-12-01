# 06 · Page Patterns

## Shared shell

Pages may share the application shell, navigation and page heading conventions. Their content composition should follow the task rather than a universal dashboard template.

## Page families

### 1. Reading Workspace
Primary page: article.html

- Main reading column is the visual center.
- English source text has primary typographic emphasis.
- Translation remains readable and clearly subordinate.
- Analysis, dictionary and notes are secondary surfaces.
- Toolbars are compact and flat.
- Preserve reading width, text scale and annotation controls.
- Avoid enclosing every sentence in a card.

### 2. Listening / Media Workspace
Primary page: player.html

- Player and transcript are the two principal regions.
- Playback state and current sentence are immediately identifiable.
- Transcript navigation and focus modes are consistent.
- Controls are grouped by task and remain reachable on narrow screens.
- Current sentence highlighting must not be confused with saved-word annotation.

### 3. Library
Primary page: reading.html

- Book cover is the visual anchor.
- Bibliographic metadata is concise and consistently ordered.
- Search, filter and sorting controls remain easy to find.
- Selection state is clear without excessive shadows or large rounded containers.
- Book detail should distinguish source metadata from user learning progress.

### 4. Vocabulary and Knowledge Management
Pages: vocab.html, wordbook.html, sentences.html, mistakes.html

- Prefer scannable rows and grouped lists.
- Use compact but readable metadata.
- Make status, review history and actions easy to compare.
- Use cards only for independent selectable units or content that needs a distinct boundary.

### 5. Learning and Practice
Pages: home.html, review.html, goals.html, speaking.html, writing.html

- Prioritize the current task and next action.
- Use progress information as supporting context.
- Keep input, prompt and feedback hierarchy stable.
- Do not let decorative charts or statistics displace the learning task.

### 6. Settings and Configuration
Primary page: settings.html

- Retain category navigation and a clear main content area.
- Each setting is a predictable row or form group.
- Use section title, short description, controls and divider.
- API/service configuration may require a distinct bordered group because it has a meaningful boundary.
- Preserve status messages, validation, testing and save behavior.

### 7. Entry / Routing
Page: index.html

- Confirm its actual route and purpose before applying a page pattern.
- Keep routing behavior unchanged during visual work.

## Static file inventory observed

The static directory currently contains these 14 HTML files:
article.html, goals.html, home.html, index.html, mistakes.html, player.html, reading.html, review.html, sentences.html, settings.html, speaking.html, vocab.html, wordbook.html and writing.html.

It also contains app.css and common.js. The inventory should be rechecked before implementation in case the project changes.

## Representative validation pages

Validate these three first:
1. article.html — reading typography, sentence structure, annotations and workspace layout.
2. settings.html — forms, controls, section grouping, feedback and theme controls.
3. reading.html — book cover, metadata, selection, filters and library density.

Only after these pass should the remaining pages be migrated by family.
