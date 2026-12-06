# EchoLoop React 全项目迁移最终审计

审计日期：2026-12-06

Git 基线：`main` / `3982a37`（`Stabilize React migration and test reproducibility`；RC 复核见 `docs/migration/release-candidate.md`）

审计方式：源码、API 契约、生产构建和自动化测试。真实用户数据、付费模型、真实麦克风、真实媒体和安装包未在本轮执行。

## 状态定义

| 标记 | 含义 |
|---|---|
| ✅ 自动化通过 | 当前源码存在对应实现，且本轮或已有自动化测试覆盖主要契约 |
| 🟡 未验证 | 代码路径存在，但需要真实设备、真实数据、真实服务或人工视觉复核 |
| 🟠 潜在风险 | 有明确代码依据，但尚未形成可复现故障或未达到需要立即修复的程度 |
| ❌ 确认缺陷 | 已复现或可由现有证据确定的行为错误 |
| ⛔ 环境阻塞 | 当前环境无法执行所需验证 |
| — | 不适用 |

## 功能等价矩阵

| 功能 | 旧版源码 | React 实现 | 后端依赖 | 数据兼容 | 测试证据 | 验收状态 |
|---|---|---|---|---|---|---|
| 首页与最近学习记录 | `src/echoloop/static/home.html`、`js/` | `frontend/src/features/home/HomePage.tsx` | `GET /api/home`、最近观看/阅读 | 沿用 `recent.json`、阅读记录 | `test_home_dashboard.py`、`test_recent_ordering.py`、`test_modern_frontend.py` | ✅ 自动化通过；真实历史排序需复验 |
| 精听资料库 | `src/echoloop/static/index.html`、`js/` | `features/listening/ListeningLibrary.tsx`、`ListeningPage.tsx` | `GET /api/library`、媒体静态路径 | 沿用 `library/<id>/data.json` | `test_modern_libraries.py`、`test_module_pages.py`、`test_media_retry.py` | ✅ 自动化通过 |
| 视频导入、下载、字幕生成 | 旧 `index.html` / 播放器入口 | 导入与任务组件、`lib/jobs.ts` | `POST /api/import`、任务 SSE、`yt-dlp` / FFmpeg | 沿用视频目录与字幕文件 | `test_video_import_upgrade.py`、`test_subtitle_timing_line.py`、`test_media_retry.py` | ✅ 受控路径通过；真实网络下载与长视频未验证 |
| 精听播放器 | `src/echoloop/static/player.html` | `features/player/PlayerSession.tsx`、`PlayerPage.tsx` | `GET /api/video/<id>`、`/media`、`/api/recent` | 沿用字幕、观看位置、听写成绩 | `test_modern_player.py`、`test_player_subtitle_modes.py`、`test_modern_reader_regressions.py` | ✅ 自动化通过；真实高码率媒体未验证 |
| 精读资料库 | `src/echoloop/static/reading.html` | `features/reading/ReadingLibrary.tsx`、`ReadingPage.tsx` | `GET /api/reading`、文章元数据 | 沿用文章目录与阅读进度 | `test_reading_library.py`、`test_reading_phase34.py`、`test_modern_reader.py` | ✅ 自动化通过 |
| 外刊抓取与生成任务 | 旧 `reading.html` 任务入口 | 阅读库任务/恢复组件 | `POST /api/periodicals/*`、任务 SSE、抓取器 | 沿用 `periodicals.json` 与文章目录 | `test_periodicals.py`、`test_periodical_recovery_frontend.py` | ✅ 受控路径通过；真实外刊站点未验证 |
| EPUB 与经典原著导入 | 旧阅读库导入入口 | 导入组件、章节导航 | `book_importer.py`、`GET /api/classics/*` | 沿用 `books/<id>/`、`progress.json` | `test_epub_pipeline.py`、`test_book_catalog.py`、`test_classics_web.py` | ✅ 自动化通过；真实大型 EPUB 未验证 |
| 文章阅读器 | `src/echoloop/static/article.html` | `features/reader/ArticleReaderPage.tsx` | `GET /api/reading/<id>`、句子、精讲、TTS | 沿用 `reading:last:*`、阅读进度、收藏 | `test_article_reading.py`、`test_reading_nav_upgrades.py`、`test_modern_reader_regressions.py` | ✅ 自动化通过；真实 MDX/TTS 未验证 |
| 词书 | `src/echoloop/static/wordbook.html` | `features/wordbook/WordbookPage.tsx` | `GET /api/wordbook`、词典标签 | 沿用词书与单词状态 | `test_wordbook.py`、`test_vocab_sources_and_meanings.py` | ✅ 自动化通过 |
| 生词本 | `src/echoloop/static/vocab.html` | `features/vocabulary/VocabularyPage.tsx` | `GET /api/words`、`words.grade` | 沿用 `words.json` 及旧记录迁移 | `test_words.py`、`test_vocab_sources_and_meanings.py` | ✅ 自动化通过 |
| 收藏句子与短语 | `src/echoloop/static/sentences.html` | `features/sentences/` | `GET/POST/DELETE /api/sentences` | 沿用 `sentences.json` 与来源字段 | `test_sentence.py`、`test_sentences_upgrade.py`、`test_phrase_annotation.py` | ✅ 自动化通过 |
| 错句本 | `src/echoloop/static/mistakes.html` | `features/mistakes/` | 听写/句子错误接口 | 沿用错误记录 | `test_reading_review_loop.py`、`test_modern_study.py` | ✅ 自动化通过 |
| 学习目标与考试目标 | `src/echoloop/static/goals.html` | `features/goals/` | `GET/POST /api/plan` | 沿用目标与考试配置 | `test_plan.py`、`test_modern_study.py` | ✅ 自动化通过 |
| SRS 复习 | `src/echoloop/static/review.html` | `features/review/ReviewPage.tsx` | `GET /api/review`、`words.grade` | 沿用 `review.schedule`、`words.json` | `test_review.py`、`test_words.py`、`test_modern_study.py` | ✅ 自动化通过；奖励幂等已补强 |
| 语音知识 | `src/echoloop/static/knowledge.html` | `features/knowledge/KnowledgePage.tsx` | `GET /api/connected-speech/knowledge`、分析接口 | 沿用规则缓存与偏好 | `test_connected_speech*.py`、`test_knowledge*.py`、`test_modern_speech_settings.py` | ✅ 自动化通过 |
| 口语练习 | `src/echoloop/static/speaking.html` | `features/speaking/SpeakingPage.tsx` | 录音、`/api/speaking/*`、ASR、TTS、反馈 | 沿用口语历史、录音、偏好 | `test_modern_speaking.py`、`test_speaking_writing.py`、`test_cet6.py` | ✅ 受控模型与录音生命周期通过；真实麦克风/ASR 未验证 |
| 写作与翻译 | `src/echoloop/static/writing.html` | `features/writing/WritingPage.tsx` | `/api/writing*`、`/api/output/*`、模型 API | 沿用草稿键、历史 ID、计时语义 | `test_modern_writing.py`、`test_speaking_writing.py`、`test_output_loop.py` | ✅ 自动化通过；真实模型评分未验证 |
| 全局搜索 | 旧顶栏搜索 | `features/search/`、`lib/search` | `GET /api/search` | 词汇、收藏、字幕、缓存阅读 | `test_search.py`、`test_modern_search.py`、`test_global_search_frontend.py` | ✅ 自动化通过 |
| 设置分组 | `src/echoloop/static/settings.html` | `features/settings/*` | `/api/settings`、`/api/asr`、`/api/translate`、备份接口 | 沿用偏好键与设置文件 | `test_modern_appearance.py`、`test_modern_data_settings.py`、`test_modern_translation_settings.py`、`test_modern_speech_settings.py` | ✅ 自动化通过；LAN/真实目录未验证 |
| 本地 MDX 词典 | 旧词典 iframe | `features/dictionary/MdxPanel.tsx` | `mdx_dictionary.py`、`GET /api/dictionary/*` | 沿用本站词典资源 | `test_mdx_dictionary.py`、`test_mdx_frontend.py`、`test_mdx_real.py`、`test_modern_dictionary.py` | ✅ 沙箱与 CSP 通过；真实 MDX 全量查询未验证 |
| 数据备份与恢复 | 旧设置页 | `features/settings/DataSettings.tsx` | `/api/backup/*` | 沿用户库目录与备份清单 | `test_backup_network.py`、`test_modern_data_settings.py` | ✅ 隔离目录通过；真实用户数据未触碰 |
| 模型管理、API 配置与用量 | 旧设置页 | `TranslationSettings.tsx`、`SpeechSettings.tsx`、`UsageSettings.tsx` | `/api/translate/config`、`/api/usage` | 沿用设置文件与用量文件 | `test_api_thinking.py`、`test_usage.py`、`test_modern_translation_settings.py` | ✅ 自动化通过；付费 API 未调用 |
| LAN 访问 | 旧设置页 | 设置页 LAN 开关 | `network.py`、同源检查、访问键 | 沿用 LAN 配置 | `test_backup_network.py`、`test_server.py` | ✅ 受控网络通过；不同路由器/手机未验证 |
| 启动与升级 | `EchoLoop-modern.bat`、旧启动脚本 | `scripts/start_modern.py`、`start_modern.py` | Vite、Python 后端、构建资源 | 保留旧默认入口 | `test_start_modern.py` | ✅ 本机通过；安装包/升级链路未验证 |
| 新旧 URL 与深链接 | 旧静态页 URL | `app/App.tsx`、`lib/api.ts` 的 `legacyUrl` / `routeUrl` | Hash Router，无 React Router | 旧 URL 仍可访问 | `test_module_pages.py`、`test_modern_frontend.py`、`test_modern_reader_regressions.py` | ✅ 主要映射通过；异常编码已补保护 |
| 旧版回退入口 | 旧静态页全部保留 | `legacyUrl()`、设置页旧版入口 | 旧静态资源未删除 | 旧数据格式未改 | 源码核对 | ✅ 保留；默认入口未切换 |

## 结论

- 主要业务页面均有 React 实现，未发现“React 页面只能跳回旧版才能完成核心业务”的 P0/P1 遗漏。
- 旧版静态页面、旧 URL、旧数据目录和默认入口均保留。
- 真实媒体、真实麦克风、真实模型、真实词典全量、真实用户数据和安装包仍属于未验证项。
- 已修复奖励重复写入、写作请求一致性、阅读/播放进度乱序、卸载后回调、测试白名单与启动器测试隔离；RC 轮次进一步修复 CI Python Job 前端构建、后台录音边界与 `test_modern_study` 伪数据缺陷。
- 干净快照结果：`701 collected`，`700 passed, 1 skipped`。唯一跳过项是 `tests/test_graded.py`：被测模块 `echoloop.graded` 已移除，不在发布测试白名单。
- 生产 wheel（`uv build --wheel`）已确认包含 `static/modern` 全部资源；解包副本生产启动 `/modern/`、`/api/version` 正常，旧版 `/` 保留。
- CI 已补全 Python Job 的前端构建与 Chromium 安装，但首轮远端结果仍待授权推送后验证。
- 目前可进入“真实环境验收 + 默认入口切换准备”阶段，但真实设备/数据/模型验收、多视口视觉复核、首轮 CI 与发行包冷安装完成前，不应把 React 设为默认入口。
