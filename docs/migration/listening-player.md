# React 精听播放器迁移

新版入口为 `/modern/#/player/<videoId>?t=<seconds>&dictate=wrong`。`t=0` 是有效位置。省略时间参数时，从精听资料库返回的最近观看位置恢复。页面提供旧版 `/player/<id>` 回退链接，默认入口仍为旧版。审计以工作区提交 `44d3d97` 为基线。

## 旧版功能等价矩阵

下表中的旧 JS 行号指 `src/echoloop/static/js/pages/player.js`，其页面和布局分别在 `static/player.html`、`static/css/player.css`、`static/css/reading.css`。接口由 `src/echoloop/server.py` 提供。状态「浏览器」指 `tests/test_modern_player.py` 中的 Chromium 隔离验收。

| 批次与旧行为 | 旧版位置 | API 与数据 | React 实现 | 验收方式 | 状态 |
|---|---|---|---|---|---|
| A · 加载、重进、刷新、找不到视频 | 775–820 | `GET /api/video/:id` | `PlayerPage` 按视频隔离加载、取消、重试 | 打开、换视频、刷新、404 | 浏览器 |
| A · 视频、仅音频、封面、试看片段、来源信息 | 765–800、原生 video | `/media/:id/:file`、`poster`、`preview`、`uploader`、`url` | `PlayerSession`、原生控件、`PlayerDialogs` | 本地 MP4/M4A、封面 URL、来源弹窗、媒体 404 | 浏览器 |
| A · 延迟深链与错句入口 | 212–228、805–820 | `t`、`dictate=wrong` | Hash 路由、待处理 seek | 0 秒、小数点时间、刷新、错句入口 | 浏览器 |
| B · 播放、暂停、倍速、进度条 | 原生 video、693–713、751–757 | 原生媒体时钟与 `speed` | 原生控件及显式倍速 | 实际播放、暂停、seek、跨标签倍速 | 浏览器 |
| B · 句定位、上/下一句、重听、间隙 | 186–268、723–725 | cue 的起止秒数 | `timeline.ts`、`usePlayerMedia`、时标与导航 | 切句、无声字幕间隙、快捷键、拖动后的定位 | 浏览器 |
| B · 循环、逐句暂停及暂停后播下一句 | 186–268、665–678、758–759 | `loop`、`autoPause` | 当前句边界先于时间轴定位 | 单句循环回跳、句末暂停、恢复播下一句 | 浏览器 |
| B · 逐词和短语释义同步 | 149–185 | `wt`、`words[].start`、文本位置回退、`seg` | 当前句及当前列表行的 `data-k`、局部释义节点高亮 | 三种时间来源、中途 seek、短语同步、千条字幕测试 | 浏览器 |
| C · 全局与单句双语/英文、离线低置信度提示 | 19–29、65–115、680–705，`common.js` 的 `ZH_LOW` | `zh`、`zhLow`、`seg`、`gl`、`gloss` | `PlayerCaption`、`SubtitleText`、`CueTranslation` | 全局模式、当前行覆盖、逐词释义切换；低置信度提示源码核对 | 浏览器及源码核对 |
| C · 本句笔记、本片重点、跟随和考试词筛选 | 22–62、139–146、730–745，`common.js` 的 `visibleMarks` | marks、notes、profile 中的考试目标和已知词 | 复用筛选逻辑，按目标去重聚合笔记，滚动限于列表容器 | 重点列表、已知词重筛、390px 窄屏和长列表 | 浏览器及源码核对 |
| C · 单词/短语和整句收藏、已知词 | 301–349，`common.js` 的词卡与句子收藏 | `/api/vocab`、`/api/known`、`/api/sentences` | `useDictionary`、词卡、句子星标、跨标签刷新 | 真写入隔离资料库、跨标签取消收藏、认识后重筛 | 浏览器 |
| C · 点词、发音和 MDX | 301–334，`common.js` 的词卡 | `/api/lookup`、`/api/tts`、本地 MDX | `MarkedText`、`WordPopover`、`WordCard`、`MdxPanel` | 查词、按需加载、sandbox/CSP 和可读 iframe；真实朗文文件与音频人工验收待办 | 浏览器及实机待验 |
| C · 语流音变、口音和规则跳转 | 65–123，`shared/connected_speech.js` | annotate-batch、knowledge、pedagogy、三个共享语流偏好 | `ConnectedLine`、当前及后续五句注释缓存、规则深链 | 真实本地语流引擎、音变说明和规则链接 | 浏览器 |
| D · 听写遮盖、重练/慢速、提示、答案和键盘 | 526–619、749–762 | cue、speed、0.75×、共享听写分词器 | `PlayerDictation`、听写边界优先于循环 | Enter、Esc、提示、遮盖、0.75×、循环优先级 | 浏览器 |
| D · 错句筛选、错漏多写、分数和历史 | 498–524、544–574 | `GET/POST /api/dictation/:id`，通过阈值 0.9 | 共享 `gradeDictation`，保留漏词展示状态，显示最近和最好成绩 | 美式 color/英式 colour 满分、分数和次数持久化、错句过滤 | 浏览器 |
| E · 句子解析、引擎、重播、收藏和缓存 | 350–496 | `/api/sentence/analyze`、`lessonEngine`、考试目标 | `LessonContent`、浮层词卡、强制重析、缓存与 profilechange 失效 | API/本地切换、缓存、句末暂停、词卡 Escape；外部解析使用隔离响应 | 浏览器及实机待验 |
| E · 翻译回退、语言不匹配、重译任务及恢复 | 622–664，`common.js` 的翻译和语言提示 | `/api/language`、settings、重译、`/api/jobs/:id/stream` 和轮询 | `useVideoTranslation`、按阶段反馈与过期请求隔离 | 真实命名 SSE、模拟任务成功/失败重试、提前离开及延迟 POST | 浏览器及实机待验 |
| E · SRT 三种导出 | 726 | `/api/export/:id.srt?mode=…` | 双语、仅英、仅中导出选项 | 真实下载并检查双语文件，其余模式沿用接口 | 浏览器及接口核对 |
| F · 周期、暂停、退出进度保存和播放恢复 | 270–280 | `POST /api/recent`、`GET /api/library` | `usePlayerMedia` 及按视频串行保存；等待有效恢复 | 0 秒、刷新、资料库续播、SPA 卸载和旧媒体事件 | 浏览器 |
| F · 精听时长 | 282–299 | `POST /api/activity`，`kind: listen` | 墙钟段计时，暂停、缓冲、seek、结束、隐藏和卸载停表；播放后继续 | 本地实际播放、暂停、等待事件、离开后核对持久化秒数 | 浏览器及事件核对 |
| F · 偏好、跨标签和快捷键 | 693–763，`common.js` 偏好 | speed/loop/autoPause/zh/marks/karaoke/gloss/follow/playerConnectedSpeech | 原键值、storage/pageshow 监听；输入、合成输入与弹窗屏蔽快捷键 | 播放与学习模式、按键、跨标签倍速；输入法组合事件源码核对 | 浏览器及源码核对 |
| G · 响应式与业务回链 | 旧工作区 CSS、首页/图库/学习页面 | 原 `/player/:id` 路径及查询参数 | 双栏或单栏的 Looseleaf 工作台；统一 `routeUrl` | 1330px、820px、390px；图库续播、错句训练、首页/搜索链接，其他入口审查 | 浏览器及源码核对 |

## 媒体与异步状态

- `usePlayerMedia.ts` 以 `HTMLVideoElement.currentTime` 定位字幕。元数据到达时应用最后一个待处理的 seek，忽略正在 seek 的播放帧。听写与精讲重播在句末暂停，逐句暂停优先于同时存在的循环偏好。原生控件仍可拖动播放进度。
- 字幕开始时间预先索引。React 只接收句子索引、播放状态与错误变化；词级时间及高亮节点由媒体事件和播放帧更新。千条字幕中，同行播放 1.85 秒期间高亮跨过多个词，React 提交数增量为 0，远处字幕节点保持同一实例。
- 进度写入在有效恢复及实际交互后开始，保留零秒；定期、暂停、退出和 SPA 卸载都保存。一个页面内的同视频请求串行。Windows 上 GET 与 POST 共用最近记录锁，避免读取中的文件阻塞原子替换。硬退出时仍取决于浏览器能否送出请求。
- 精听时长沿用旧版 5 秒周期起报量和离开时 1 秒尾量阈值。计时起点改为 `playing`，排除等待数据、seek 和隐藏页面的区段；倍速不放大墙钟时长。使用 `performance.now()` 和实际区段累计，beacon 拒收时使用 keepalive。
- 媒体会话卸载取消 RAF 和定时器，移除事件监听后暂停并释放来源。重译订阅监听 Python 的命名 `update` 事件，关闭时取消订阅并使延迟响应失效。共享 `subscribeJob` 继续提供轮询回退。

## 实际修改位置

| 内容 | 文件 |
|---|---|
| 播放器与媒体 | `frontend/src/features/player/` 中的 `PlayerPage.tsx`、`PlayerSession.tsx`、`PlayerStage.tsx`、`PlayerSubtitles.tsx`、`PlayerDictation.tsx`、`PlayerLesson.tsx`、`usePlayerMedia.ts`、`usePlayerPreferences.ts`、`usePlayerSpeech.ts`、`useVideoTranslation.ts`、`timeline.ts`、`types.ts`、`player.css` |
| 公共组件与契约 | `features/dictionary/{MarkedText.tsx,types.ts,useDictionary.ts}`、`features/reader/text.ts`、`features/knowledge/ConnectedLine.tsx`、`lib/{api,jobs,legacy}.ts`。复用 `WordCard`、`WordPopover`、`MdxPanel` 和 `LessonContent`，MDX 安全配置沿用现有组件。 |
| 路由、来源入口 | `frontend/src/app/App.tsx`、`ListeningLibrary.tsx`、`VocabularyPage.tsx`、`SentencesPage.tsx`、`MistakesPage.tsx`、`ReviewPage.tsx`；首页与搜索使用公共路由映射。 |
| 后端并发与验证 | `src/echoloop/server.py`、`.gitignore`、`tests/test_modern_player.py`、`tests/test_modern_frontend.py`、`tests/test_modern_search.py` |
| 迁移交接 | 本文、`docs/frontend_migration.md`、`docs/frontend_migration_audit.md`、`.ai-memory/` |

## 真实环境验收边界

隔离测试使用本地 FFmpeg 生成的 MP4/M4A、真实 Chromium、真实 Python 媒体与学习记录接口、本地语流引擎，并为朗文内容、句法解析和翻译任务提供隔离响应。下一阶段用实际资料库的一条视频跑完「查词 → 听写 → 重译」，再评估高码率视频、真实朗文文件、API/本地模型和完整主题视觉。

阅读器已有手动恢复任务的延迟响应与卸载隔离、revealCue RAF 取消、beacon 返回 false 回退、极端进度请求乱序及真实 TTS/MDX/章节生成的验收事项。本轮保留这些阅读器待办。

## 本轮验证 · 2026-12-06

- `npm run typecheck`、`npm run build` 与 `git diff --check` 通过。播放器按路由懒加载，JS 40.59 kB（gzip 14.54 kB）。主 JS 691.58 kB，Vite 保留体积提示。
- 播放器 5 类 Chromium 场景通过。播放器、最近学习排序及首页后端专项合计 14 项通过。
- 阅读器、词典、资料库、设置及搜索共 21 项通过。组合运行中阅读器空态用例曾超时，原断言单独重跑及全量回归均通过。
- 播放器、字幕、任务流、词汇、语流、媒体及阅读相关回归另有 78 项通过。
- 全量 `pytest tests -q --continue-on-collection-errors --tb=short` 为 682 项通过、1 项跳过、1 个既有收集错误。错误发生于 `tests/test_cet6.py`，测试仍引用已删除的 `echoloop.graded`。
