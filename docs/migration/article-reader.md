# Article Reader React Migration

Date: 2026-12-05

## Scope

Port the legacy article reader (`/reading/<article-id>`) to the existing React
frontend without changing the Python data contract or removing the legacy page.
The React route is `#/reader/<article-id>`; the legacy route stays available.

## Source audit

Legacy implementation:

- `src/echoloop/static/article.html`
- `src/echoloop/static/js/pages/article.js`
- `src/echoloop/static/common.js`
- `src/echoloop/static/js/shared/connected_speech.js`
- `src/echoloop/static/js/shared/jobs.js`
- `src/echoloop/static/css/reading.css`
- `src/echoloop/server.py`
- `src/echoloop/reading.py`
- `src/echoloop/classics.py`
- `src/echoloop/sentence.py`

React modules reused or extended:

- `frontend/src/features/dictionary/` (`MarkedText`, `WordCard`, `WordPopover`,
  `MdxPanel`, `useDictionary`)
- `frontend/src/features/sentences/SentencesPage.tsx` (lesson payload/rendering)
- `frontend/src/features/knowledge/KnowledgePage.tsx` (connected-speech rendering)
- `frontend/src/lib/api.ts`, `legacy.ts`, `preferences.ts`, `jobs.ts`
- `frontend/src/components/ui/`

## Data contracts

`GET /api/reading/<id>` returns one normalized reading unit for all three source
types. The important common fields are `sentences`, `paragraphs`, `images`,
`content_status`, `lang`, `translator`, `readAt`, and `completedAt`.

- Manual article: `source_type = "manual"`; no book fields.
- Periodical: `source_type = "periodical"`; article may start as `meta_only`,
  then `raw_ready`, then `enriched`. `images_pending` triggers background image
  work. The reader must show progress and re-fetch when enrichment ends.
- Classic chapter: `source_type = "classic_chapter"`; `classicBook` carries book
  metadata and the current chapter's `bodyIndex`, `pageStart`, and `pageEnd`.
  Chapters come from `GET /api/classics/<bookId>/chapters`; opening an
  unprocessed chapter goes through `POST /api/classics/open`.
- Every sentence is still the shared cue shape: `{i, p, text, zh, marks, notes,
  gl, seg}`. `marks[].s/e` and highlight offsets are character offsets into
  `text`.

## Feature equivalence matrix

Status values: `已验证` = covered by the browser fixture or a focused backend
test; `部分` = implementation exists but only part of the behavior is under
automation; `未实机` = code exists but no real external/audio path was run;
`沿用旧版` = deliberately still served by the legacy page.

| Legacy feature | Legacy source | API/data dependency | React implementation | Acceptance | Status |
| --- | --- | --- | --- | --- | --- |
| Load / empty / failure / retry / manual recovery | `loadArticlePage` | `GET /api/reading/:id` | `useReaderArticle`, `ArticleReaderPage` | browser: enriched, empty, 404 and failed-recovery form fixtures | 已验证 |
| Manual article | `normalizeReadingUnit` | `sentences`, `paragraphs`, `inlineImages` | `normalizeUnit`, `ReaderContent` | browser fixture with 30 cues and 2 images | 已验证 |
| Periodical fetch, enrichment + SSE | `fetchPeriodical`, `pollEnrichment` | `contentCached`, `content_status`, `images_pending`, `/stream` | `useReaderArticle`: uncached auto-fetch, named `update` SSE + re-fetch | browser: `meta_only` upgraded to 30 cues; actual uncached fetch and recovery submit not run | 部分 |
| Classic chapter contract | `showMeta`, chapter code | `classicBook`, `/api/classics/:id/chapters` | `ReaderHeader`, `ChapterDrawer` | fixture chapter renders; chapter generation not clicked | 部分 |
| Title/meta/word count/read time/translation source | `showMeta` | cues, marks, `classicBook`, `lang` | `ReaderHeader` | browser header | 已验证 |
| Paragraph + bilingual/translation rendering | `render`, `bilingualMode` | cues, `zh`, `readingZh` | `ReaderContent`, `ReaderToolbar` | browser bilingual toggle | 已验证 |
| Translation language mismatch notice | `showLanguageNotice` | `/api/language` | `ArticleReaderPage` notice + retranslate confirm | browser notice with `native=en`, article `lang=zh-CN` | 已验证 |
| Page mode / scroll mode / next-previous page / page edges | `buildPages`, pager | measured DOM, `readingPaged` | `useReaderPagination`, `ReaderContent` | browser navigation, edge controls and 30-sentence scroll mode | 已验证 |
| Font-size re-pagination keeps position | resize handler | `textSize` | `useReaderPagination` | browser A+ keeps cue 9 | 已验证 |
| Images across pages + lightbox | `paraHtml`, `openLightbox` | `images`, `local_path` | per-page images + `Dialog` | browser images survive pagination; lightbox not separately clicked | 部分 |
| Chapter drawer, current chapter, read state | `chapterDrawer*` | `/chapters`, `/progress` | `ChapterDrawer`, `completedChapters` | browser drawer and “已读” state | 已验证 |
| Previous/next chapter; unprocessed chapter job | `openNeighbor` | `/api/classics/open`, job stream | `ChapterNav`, `useReaderChapters.open` | navigation rendered; generation job not exercised | 部分 |
| Save/restore reading position | `goToSentence`, `queueBookProgress` | article/book progress, localStorage | `useReaderProgress` | browser bookmark restore after reload; classic server progress code path not separately clicked | 部分 |
| `?s=` anchor and old `/reading/<id>#sN` mapping | `goToSentence` | hash/query | `?s=<cue>` route, `routeUrl` | browser `?s=9`; link mapping covered by Home test | 已验证 |
| Back to library / book shelf | `readingBack` | none | `ReaderHeader` | classic and article links implemented; not separately clicked | 部分 |
| Word/phrase marks | `sentenceContent` | cue `marks`/`notes`, profile | `ReaderSentence`, `visibleMarks` | browser marked-word card | 已验证 |
| Click lookup and word card | shared dictionary | `/api/lookup` | `useDictionary`, `WordCard`, `WordPopover` | browser word card | 已验证 |
| MDX sandbox dictionary | shared dictionary | `/api/lookup/mdx` | `MdxPanel` in sandbox iframe | existing dictionary tests; not reclicked in reader | 部分 |
| Save/unsave word, known state | shared word card | `/api/vocab`, `/api/profile` | `WordCard` / `useDictionary` | shared dictionary tests; reader path not separately asserted | 部分 |
| Sentence favorite | `sentenceButton` | `/api/sentences` | `ReaderSentence` star | browser save; unsave not separately asserted | 部分 |
| Sentence lesson (local) | `openLesson` | `/api/sentence/analyze` | `ReaderSidePanel`, `LessonContent` | browser stubbed local lesson | 已验证 |
| Lesson API engine + cache | `lessonEngine` | `engine` field | `lessons.ts`, engine selector | engine switch not exercised | 部分 |
| Connected speech, global/per-sentence | `connectedSpeechOn`, sent toolbar | `/api/connected-speech/*` | `useConnectedSpeech`, `ConnectedLine` | browser per-sentence `.cs-line` | 已验证 |
| Arc/phonetic/rule rendering | shared connected-speech renderer | payload/rules | `ConnectedLine` reuse | shared knowledge tests; reader CS line only checked for content | 部分 |
| Selection toolbar / highlights | `sentToolbar`, highlight code | `POST/DELETE highlights` | `SelectionToolbar`, `useReaderHighlights` | browser create/persist; edit/delete in notes tab not automated | 部分 |
| Highlight list / saved-word list | `focusPanel` | cues, `/highlights`, `/summary` | `ReaderSidePanel` “词句” tab, `ReaderSummary` | UI implemented; not in browser assertions | 部分 |
| Read-aloud / stop / TTS fallback | `speakSentence`, `speakFrom` | `/api/tts`, browser speech | `useReaderSpeech`, toolbar | no real audio path run | 未实机 |
| Text size / eye care / font / palette | `setSize`, `setEyeCare`, shared appearance | `textSize`, `readingEyeCare`, `readingFont`, `eyeCarePalette` | toolbar + CSS attributes | text size browser-verified; preference-key compatibility implemented, palette not asserted | 部分 |
| Keyboard shortcuts | key handler | none | `useReaderShortcuts` | browser arrow paging and M toggle; C/V not directly asserted | 部分 |
| Mobile layout | reader CSS | none | reader CSS | browser 390×844 without horizontal overflow | 已验证 |
| Summary / recommended words / review/vocab links | `renderSummary` | `/summary` | `ReaderSummary` | browser dialog and mark-read; recommendation/review/vocab links not clicked | 部分 |
| Mark article/chapter read | `markRead`, `chapterComplete` | `/api/reading/:id/progress`, `/api/classics/:id/progress` | `useReaderProgress`, summary + end-of-article action | browser read state in drawer and completion label | 已验证 |
| Retranslate | `retranslate` | `POST /api/reading/:id/retranslate` | toolbar + confirmation + job subscription | confirmation browser-verified; actual job not run | 部分 |
| Legacy reader fallback | `article.html`, `article.js` | none | unchanged | legacy route and tests untouched | 沿用旧版 |

## Implementation summary

1. Reader types and pure utilities live in `types.ts` and `text.ts`; they own
   cue normalization, mark selection, highlight segmentation and route helpers.
2. Data hooks: `useReaderArticle` (abortable fetch, named SSE updates, retry),
   `useReaderProgress` (bookmark + article/book progress), `useReaderPagination`
   (measurement and page images), `useReaderSpeech` and `useConnectedSpeech`.
3. Shared rendering: `LessonContent` is shared with `SentencesPage`;
   `ConnectedLine` is shared with `KnowledgePage`.
4. Reader UI: `ArticleReaderPage`, `ReaderHeader`, `ReaderToolbar`,
   `ReaderContent`, `ReaderSentence`, `ReaderSidePanel`, `ChapterDrawer`,
   `ChapterNav`, `SelectionToolbar`, `ReaderSummary`.
5. `#/reader/<id>?s=<cue>` is routed through the existing hash router. Home,
   reading library, vocabulary, sentence library, review and global search now
   emit the React reader URL; `/reading/<id>` itself is not redirected.
6. `tests/test_modern_reader.py` uses isolated article/chapter/settings paths,
   Chrome/CDP and a live Python server. It covers loading, failure/empty,
   pagination, images, marks, dictionary card, sentence favorite, local lesson,
   connected speech, highlights, bilingual mode, bookmark restore, `?s=` deep
   links, chapter drawer, summary mark-read, retranslate confirmation, scroll
   mode, keyboard paging/marks and mobile width. A second test drives the
   `meta_only → enriched` SSE refresh.

## Known constraints

- The legacy `/reading/<id>` page remains the fallback. No backend route is
  removed or redirected.
- The React route accepts `#/reader/<id>?s=12`. Chapter links carry
  `?chapter=` as a hint, but the loaded chapter is keyed by the chapter's
  `articleId`. Legacy `/reading/<id>#s12` still opens the legacy page; React
  pages map that shape through `routeUrl` when linking internally.
- Pagination is measurement-based. It is intentionally re-measured after font,
  size, width, translation, or page-mode changes; the last visible sentence is
  preserved across re-pagination.
- Not yet exercised end-to-end: real TTS audio, MDX iframe inside the reader,
  actual retranslate and chapter-generation jobs, manual-recovery submission,
  uncached periodical fetching, highlight edit/delete from the notes tab, and
  a real periodical image-download cycle.

## Verification

Run on 2026-12-05:

- `npm run typecheck` and `npm run build` passed. The reader chunk is 57.16
  kB; the 690.70 kB main chunk still triggers Vite's size warning only.
- `test_modern_reader.py`, `test_modern_dictionary.py`,
  `test_knowledge_frontend.py` and `test_modern_frontend.py`: 12 passed.
- Reading backend regression (`test_reading.py`, `test_article_reading.py`,
  `test_reading_library.py`, `test_reading_nav_upgrades.py`,
  `test_reading_phase34.py`, `test_reading_review_loop.py`,
  `test_classics_web.py`): 62 passed.
- Full `pytest tests --continue-on-collection-errors
  --ignore=tests/test_start_modern.py`: 666 passed, 1 skipped, 1 existing
  collection error (`test_cet6.py` imports the removed `echoloop.graded`).
- `git diff --check` is clean.
- `test_start_modern.py` was not run because port 5173 is already occupied by
  the local Vite process; this is an environment limitation, not a pass.

The browser test clicks the summary dialog's mark-read action but does not
click the recommended-word, review, or vocabulary links. Highlight creation
and persistence are covered; list/delete/edit behavior is implemented but not
fully asserted. It also covers the language-mismatch notice and the failed
article recovery form, but not the recovery submit.
