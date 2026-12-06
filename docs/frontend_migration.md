# EchoLoop 现代前端迁移方案

## 目标
React 19 + TypeScript + Vite + Tailwind CSS 4 + Looseleaf（真实上游组件、Ink 引擎及主题）+ 原 Python 后端。以渐进迁移替代一次性重写，旧功能与数据契约保持可用。

## 设计
- 纸张工作区、浅色墨线、轻量手绘按钮，导航与内容分区；中文界面使用系统中文字体，长篇正文、字幕、音标与词典保留标准阅读字体。
- 外观和配色与旧版共用浏览器偏好；新版使用 Looseleaf 主题变量，并跟随系统浅色或深色设置。
- 先建立紧凑的响应式布局，避免全页卡片化；后续阅读器保持低干扰，播放器保持字幕、播放状态、快捷键与标注行为。

## 架构
- frontend/ 独立 npm 工程；package-lock.json 固定依赖。components.json 保留上游 registry 地址；已按 registry 依赖图选取 Button / Card / Paper / Ink 等源码，来源与 commit 见 frontend/THIRD_PARTY.md。
- Vite 开发时代理 /api 到现有 Python 后端（默认 127.0.0.1:8765，可设 VITE_ECHOLOOP_BACKEND）。
- `EchoLoop-modern.bat` 构建新版并启动后端与 Vite；默认打开与旧版同源的 `/modern/`，开发热更新地址单独打印。已有兼容服务只复用，不自动重启或关闭。
- 生产构建输出 src/echoloop/static/modern/，该目录仅为生成物，git 忽略。Python 新增 /modern/ 实验入口，并原样提供构建 JS/HTML，不经过旧 i18n 文本替换。旧首页与旧路由保持不变。
- 不改 Python 查词/ASR/TTS/学习数据接口；后续 MDX 必须保留既有 HTML 清洗与 sandbox="" iframe。
- 暂不引入路由库、全局状态库或新的后端框架。新版公共壳中的未迁移导航跳到现有页面。

## 迁移进度

2026-12-06 更新。标为「部分完成」的模块仍有待验收功能。

| 模块 | 原有实现 | React 实现 | API 对接 | 浏览器验证 | 回归验证 | 迁移状态 |
|---|---|---|---|---|---|---|
| 入口与公共布局 | 原首页及各业务页面 | `/modern/` 预览、固定简体中文导航、与旧版共享外观与配色 | 原 Python 服务及浏览器偏好 | 新旧页面切换、跨标签同步和窄屏 | `test_modern_frontend.py`、`test_modern_theme.py` | 部分完成 |
| 首页 | 学习概览与最近活动 | 首页概览、计划、最近活动，固定简体中文文案 | `/api/home`、`/api/plan`、`/api/profile`、`/api/home/recent` | 概览、计划、最近活动与失败重试 | `test_modern_frontend.py` | 已完成 |
| 设置：外观、语言、播放 | 浏览器偏好与语言 API | 外观与播放偏好共享；界面固定简体中文，翻译目标语言独立配置 | 现有设置 API、旧版本地偏好 | 偏好同步、跨标签和窄屏 | `test_modern_frontend.py`、`test_modern_theme.py` | 部分完成 |
| 设置：学习 | 目标摘要、语流音变偏好 | 目标摘要、语流偏好与同步重试；目标编辑跳转 React 目标页 | `/api/profile`、`/api/goals`、`/api/settings`、旧版本地偏好 | Chrome：摘要、同步、失败重试及窄屏 | `test_modern_frontend.py` | 已完成 |
| 设置：模型与服务 | 翻译、ASR、TTS、代理、API 用量及元数据 | 服务商与密钥、模型获取和测试、代理、语音识别与朗读、API 用量统计、书目服务健康检查 | 现有 `/api/settings`、`/api/asr`、`/api/tts`、`/api/usage`、`/api/metadata-services/health` | Chrome/Playwright：模拟接口、用量卡片与窄屏；未连接真实服务 | `test_modern_*_settings.py`、`test_modern_frontend.py`、后端设置与 ASR 测试 | 部分完成 |
| 设置：数据、词典 | 下载画质、存储、备份、网络；固定朗文状态 | 下载画质、词典状态、存储压缩、备份与恢复、手机访问 | 现有 `/api/settings/dictionaries`、`/api/storage`、`/api/backup`、`/api/network` | Chrome/Playwright：模拟操作、确认与失败恢复 | `test_modern_data_settings.py`、后端备份与存储测试 | 部分完成 |
| 资料库与生词本 | 精听、阅读、词书、生词、句子及错句 | 六个 React 路由，真实 API 驱动 | 现有资料库、词书、生词、句子与错句 API | 六路由浏览器流程、筛选、编辑保存、听写 | `test_modern_libraries.py` 等 | 已完成 |
| 目标、复习与语音知识 | 目标测试、阶段、配额、SRS 复习、语流规则 | 目标、复习、语音知识三个 React 路由 | `/api/goals`、`/api/placement`、`/api/review`、`/api/connected-speech/*` | 目标全流程、复习队列与评分快捷键、语音知识规则/拆解/速查 | `test_modern_study.py`、后端 142 项 | 已完成 |
| 阅读器、标注、词典 | 阅读、分页、进度、选区、标注及沙箱词典 | React 阅读详情 `#/reader/<id>` 已接入，旧 `/reading/<id>` 保留回退；词典与标注同时服务句子页和阅读器 | `/api/reading/:id`、`/api/classics/*`、`/api/lookup`、`/api/vocab`、`/api/highlights`、`/api/sentence/analyze` | 加载/SSE、分页、书签恢复、深链、词卡、高亮、精讲、语流音变、快捷键、390px 窄屏 | `test_modern_reader.py`、`test_modern_dictionary.py` | 部分完成 |
| 精听播放器 | 音视频、字幕及学习交互 | `#/player/<id>`，精听学习入口接通，旧版可回退 | 原视频、媒体、字幕、听写、精讲、重译、词典与学习记录接口 | Chromium 本地 MP4/M4A、练习与恢复、390px、千条字幕 | `test_modern_player.py`；细项见 [功能矩阵](migration/listening-player.md) | 已迁移，真实资料及外部模型待验 |
| 口语练习 | 跟读、CET-SET6/IELTS、挑战词句和历史 | `#/speaking`，新版导航和首页接通，有旧版回退 | 原口语、ASR、评分、录音和 SRS 接口 | Chromium 原生录音、资源清理、模考计时、奖励与历史 | `test_modern_speaking.py`，见[功能矩阵](migration/speaking.md) | 已迁移，真实设备及模型待验 |
| 写作与翻译 | 六级作文与汉译英、雅思 Task 2 / Task 1 图表 / G 类书信、历史 | `#/writing`，新版导航和首页接通，旧 `/writing` 回退 | 原写作题库、批改、历史和 SRS 接口；可选批改重试编号 | 原图表、草稿互读、计时、批改会话、历史和奖励 | `test_modern_writing.py`，见[功能矩阵](migration/writing.md) | 已迁移，真实模型待验 |
| 默认入口与发行 | 旧版为默认入口 | 保留预览入口 | 生产资源由 Python 提供 | wheel 含 `static/modern` 资源，解包副本生产启动通过 | 干净快照构建/测试通过 | 部分完成（默认入口未切换） |

设置、公共布局、资料库、学习工具、阅读详情、精听播放器、口语练习及写作与翻译已接入新版入口。默认入口仍为旧版。

2026-12-06 写作生产 Chromium 5 项通过，受影响回归 40 项通过；全量其余 695 项通过、1 项因本机 5173 Vite 锁跳过本轮执行。真实模型评分和真实学习数据仍待验收，详见[写作迁移记录](migration/writing.md)。

## 开发和验证
- Windows 双击 `EchoLoop-modern.bat`；按 Enter 或 Ctrl+C 结束脚本自己启动的进程。已有兼容的前后端会继续运行。
- cd frontend; npm ci; npm run dev。打开 Vite 显示的 /static/modern/ 地址。
- npm run build；重启现有 Python 服务后打开 http://127.0.0.1:8765/modern/。
- 先构建，再运行 `uv run --no-sync pytest tests/test_modern_frontend.py tests/test_modern_translation_settings.py tests/test_modern_data_settings.py tests/test_modern_speech_settings.py -q`。浏览器测试隔离配置与学习数据、模拟外部服务，数据设置测试需要本机 Playwright。
- 2026-12-03：TypeScript 和 Vite 构建通过；新版相关测试 10 项通过；设置、存储、备份、ASR、元数据、首页和国际化等后端回归 69 项通过。真实模型下载、外部服务、备份恢复与手机连接尚未实机验证。
- 全量 `pytest --collect-only -q` 收集 662 项后报 12 个错误：`ref/10-tests` 示例项目缺少依赖并存在 `conftest` 冲突；`tests/test_cet6.py` 导入已删除的 `echoloop.graded`。未通过跳过或删除测试隐藏问题。
- 数据、翻译和语音设置已按需拆包；业务页面继续按路由懒加载。主 JS 686.83 kB（gzip 342.89 kB），Vite 仍提示超过 500 kB，需继续评估 Ink 纹理和首屏加载成本。
- 2026-12-04 需求变更：个人使用，React 界面固定简体中文，不再投入界面国际化/RTL；翻译语言、英文正文、朗文、ASR/TTS 保持。旧版 i18n 暂留供旧页面使用。

## 本阶段实施记录（2026-12-04）

### 公共契约
- 页面请求统一携带 `X-EchoLoop-UI: zh-CN`；后端 `_json` 与 `_stream` 据此只固定 UI 文案语言，不覆盖翻译目标和学习内容。
- 已移除新增的 `/api/ui-translations`；`/api/language` 仅保留翻译语言语义。旧版语言 API 暂留。
- 通用基础：`lib/api.ts`、`lib/jobs.ts`（SSE + 轮询回退）、`lib/legacy.ts`（释义 HTML、听写评分、TTS、CSV）、`components/ui/page.tsx`、`components/ui/confirm.tsx`。

### 精听资料库 · `frontend/src/features/listening/ListeningLibrary.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 链接导入、剪贴板读取、粘贴自动导入、重复时覆盖确认 | 全部迁移；`overwrite` 确认与粘贴自动提交；按钮“粘贴链接”，提示“在输入框按 Ctrl+V 可自动开始” |
| 下载画质与翻译模型选择，跨页同步设置 | 画质写入 `quality` 偏好并监听 `storage/pageshow`；API 模型按供应商分组，保留本地翻译 |
| 导入任务五步状态、百分比、处理日志 | SSE/轮询订阅；读取视频信息→下载→字幕→翻译→标注步骤条与进度；日志默认随错误展开 |
| 翻译回退提示、重新翻译、删除、打开视频 | 区分 API 未成功转本地、全部失败两种提示，含设置链接与打开视频 |
| 资料库卡片、预览片段、字幕/短语/大小/来源 | 卡片保留预览提示、来源、字数、状态与重新翻译/删除 |

### 阅读资料库 · `frontend/src/features/reading/ReadingLibrary.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 外刊/名著/我的文章三标签、话题筛选、刷新同步、错误明细 | 三标签键盘切换；话题、同步前两条错误、缓存状态、来源标签保留 |
| 粘贴文章导入、词数、空文本校验、任务进度 | 保留空文本校验，任务进度与完成后打开 |
| EPUB 导入/覆盖、书籍删除、错误提示 | 保留文件类型/50MB 校验及 `skipped` 覆盖确认 |
| 书架按最近阅读排序、每书进度、继续章节文案 | 拉取 `/progress` 合并并按更新时间排序；未开始/继续前言/附录/正文第 n 章/重新开始 |
| 章节目录分页、当前章定位、前言/附录折叠 | 每书页记忆、当前章定位、按续读章节自动展开对应分区、约 P. 页码 |
| 目录与页码：分区、隐藏、自定义标题/起始页、锚点推算、恢复自动识别 | 完整迁移“设为正文第 1 章”、分区统计、页码推算预览、校验与 resetAuto |
| 元信息刷新/候选搜索/应用/删除 | 保留候选来源/语言/年份展示与应用 |
| `?tab=&topic=&book=` 深链与列表滚动恢复 | hash 路由参数同步；sessionStorage 恢复标签/话题/滚动，书号深链自动打开 |

### 阅读详情 · `frontend/src/features/reader/ArticleReaderPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 文章加载、空态、失败重试、外刊 SSE 刷新 | 可取消请求、命名 `update` SSE、终态停止重连；空态、404、抓取失败重试与手动粘贴原文入口 |
| 正文/翻译、分页/滚动、图片、灯箱、字号重排 | 测量式分页保留当前句，图片随页保留；分页与滚动模式可切换 |
| 阅读进度、书签恢复、`?s=` 与旧 `#sN` 跳转 | 服务端文章/书籍进度加 `reader:last:<id>` 本地书签；旧链接经 `routeUrl` 映射 |
| 章节抽屉、上一章/下一章、已读状态 | 目录、当前章、相邻章与生成任务入口已迁移；实际生成任务未在浏览器中执行 |
| 查词、词汇标注、单词收藏、已知词 | 复用 `MarkedText`、`WordCard`、`WordPopover`、`MdxPanel` 与 `useDictionary` |
| 句子收藏、历史标注、选区高亮 | 句子星标、标注分段渲染、创建/持久化高亮；列表与删除入口已实现，但删除和编辑未纳入浏览器断言 |
| 单句精讲、语流音变 | `LessonContent` 与 `ConnectedLine` 从句子页/知识页抽取复用；本地/API 解析与规则跳转保留 |
| 工具栏、护眼配色、快捷键、移动端 | 字号、字体、双语、分页/滚动、页缘翻页、译文语言提示、朗读、摘要与快捷键已迁移；真实 TTS 与部分配色未实机验证 |

### 词书 · `frontend/src/features/wordbook/WordbookPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 词书列表、当前书、每日新词、认识/学习/掌握统计 | 全部迁移 |
| 水平测试跳过策略、自动跳过说明、调计划、不用词书 | 全部迁移并保留文案语义 |
| 接下来要学的词、发音、标记认识 | 全部迁移；空列表按旧版隐藏 |

### 生词本 · `frontend/src/features/vocabulary/VocabularyPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 状态/来源/文章筛选、来源失效回退 | 保留；无效来源自动回退“全部来源” |
| SRS 标签、短语标记、释义、笔记、来源、例句 | 全部迁移 |
| 原声播放、TTS、视频/文章跳转、标为认识、删除、CSV | 全部迁移；CSV 带 BOM 与旧版列顺序 |

### 收藏句子 · `frontend/src/features/sentences/SentencesPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 来源筛选、搜索、练习模式、首字母提示、Enter 提交、听写评分 | 全部迁移；Enter 提交、原声/朗读回退 |
| 原声片段播放、TTS、来源跳转、复制（含剪贴板回退）、删除 | 全部迁移 |
| Markdown 导出（金句摘录.md、UTF-8 BOM、来源） | 按旧格式迁移 |
| 单句精讲：结构/词汇/搭配、本地/API、缓存、重新解析 | 全部迁移；`lessonEngine` 持久化、内存缓存、`profilechange` 清理 |
| 句子内点词查词典/标注 | 已接入 `MarkedText`、`WordCard`、`WordPopover`；查词不显示“认识”，收藏与删除复用 `/api/vocab` |
| 重点词汇与搭配 | 重点词打开词卡；搭配星标 POST/DELETE `p:<phrase>`，`aria-pressed` 与样式同步 |
| 计数、练习切换、跳转按钮与空态 | `N 句` / `shown / total 句`；按钮“练习模式/退出练习”带 `aria-pressed`；补“跳转视频”“跳转原文”；空态文案与旧版一致 |
| 听写评分呈现 | “得分 X%”加 85/60 分档判定语与着色；错词显示 `<s>你写的</s>原文`；解析引擎选项与旧版一致 |

### 公共词典与标注 · `frontend/src/features/dictionary/`
| 旧版行为 | React 实现 |
| --- | --- |
| `lookupNote`：`mdx=0` 先取词条，按需再取 MDX；`hasMdx` 回写全局状态 | `useDictionary.lookup` / `lookupMdx`；查询缓存，MDX 以 `primary\0lemma` 缓存，错误不缓存 |
| `noteHtml`：词头、音标、查词徽标、发音、认识、收藏、释义、在学信息、考试标签 | `WordCard` 全部迁移；`lookup` 词不显示“认识”，仅 `status==="learning"` 视为已收藏 |
| 收藏/删除：POST 含 `key/sentence/sentenceZh/spans/source`；删除按词条 | 迁移；`savingRef` 防重入，新增项保留原 `srs` 或 `null` |
| `mountMdxFrames`：多词典 tabs、单词典徽标、英英/双解、`details`、高度估算 | `MdxPanel` 迁移；`mdxLangMode` 持久化，切换语言不重新请求 |
| MDX 只能进 `sandbox=""` iframe，CSP 禁止脚本与外链 | 保持 `sandbox=""`、`referrerPolicy=no-referrer`、`default-src 'none'`；不向主文档注入 HTML |
| `renderMarked`：正文逐词、标注内逐词、点击/键盘查词 | `MarkedText` 迁移；跳过重叠标注，支持 Enter/Space |
| 词卡定位：视口夹取、翻转、Dialog 内相对定位 | `WordPopover`：页面用 portal + fixed；Dialog 内 inline，渲染在 `.lesson-content` 外避免裁剪 |
| 空结果与失败 | 未收录显示“本地词典未收录该词条”；失败显示“查询本地词典失败，请稍后重试”并可重试 |

### 错句本 · `frontend/src/features/mistakes/MistakesPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 按视频分组、遮盖答案、进度/最好成绩、视频回链 | 全部迁移 |
| 听写练习：原声/慢速、↑重听、Esc 收起、Enter 检查/重试 | 全部迁移；重试清空输入并再播放 |
| 评分、词级对错、多写词、图例、保存成绩 | 全部迁移；分数分档着色与判定语、错词划线、通过后“已移出错句本”提示；空态文案与旧版一致 |

### 我的目标 · `frontend/src/features/goals/GoalsPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 水平测试三步：起始词量、逐步答题、测试结果 | 全部迁移；含进度、取消与失败重试 |
| 发音抽查：单词与选项、作答反馈 | 全部迁移 |
| 结果页：分频掌握柱、当前水平、备考方向、目标分数、考试日期 | 全部迁移；写回 `/api/goals` |
| 阶段自动/手动切换、阶段播放预设、每日配额手动/恢复 | 全部迁移；保留旧版文案与约束 |
| 今日计划、30 天学习图、测试历史、已知词恢复 | 全部迁移；测试生词可批量加入生词本 |

### 复习 · `frontend/src/features/review/ReviewPage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| SRS 队列：词书新词、生词、到期复习；词书信息与例句预取 | 按 `/api/review` 状态渲染；新词例句预取与来源回链保留 |
| 卡片：cloze 空白、纯释义提问、首见新词识别 | 全部迁移；cloze 空白宽度与答案揭示按旧版处理 |
| 看中文提示、原声/慢速播放、TTS、句内点词朗读 | 全部迁移；TTS 失败保留提示 |
| 拼写输入、回车查看答案、拼写判断 | 全部迁移；输入法状态不触发全局快捷键 |
| 四档评分（忘了/模糊/记得/很简单）与间隔预览 | 全部迁移；评分提交 `/api/review`，不在前端改写 SRS |
| `Space` 揭示、`R` 重听、`1-4` 评分、`K` 标记认识 | 全部迁移；完成后刷新队列与统计 |

### 语音知识 · `frontend/src/features/knowledge/KnowledgePage.tsx`
| 旧版行为 | React 实现 |
| --- | --- |
| 规则图谱：分类/练习方式筛选、规则计数、上一条/下一条 | 全部迁移；筛选后的规则序列与旧版一致 |
| 规则详情：学习策略、触发条件/避坑、发音动作、听辨提示 | 全部迁移 |
| 互动例句：教学音标/严格 IPA、语流风格、原速/慢速/拆解这句 | 全部迁移；复用 annotate-batch |
| 语流标注：双行 token、连读弧线、失爆/吞音标记、点击音标/标记打开教学说明 | 全部迁移；SVG 弧线与点击/键盘触发 popover |
| 实时拆解：预设句、自选句、口音/风格/音标模式、命中规则筛选并高亮 token | 全部迁移；命中规则可展开说明并跳规则详情 |
| 速查手册：弱读词/缩读/音标符号、搜索、目标词强弱读高亮、朗读、音标规则链接 | 全部迁移 |
| 偏好持久化与 `#/knowledge?tab=&rule=&text=` 深链、前进/后退恢复 | 全部迁移；用户切换写入浏览器历史，`rule` 支持别名 |

### 验证与边界
- 已通过：`npm run typecheck`、`npm run build`；`test_modern_dictionary.py` 2 项覆盖词卡、收藏/删除、按需 MDX、多词典、语言切换、失败重试、精讲内词卡、短语星标与 390px 窄屏；词典与句子相关回归 85 项通过。
- `test_start_modern.py` 本轮未并行复跑：本机 `scripts/start_modern.py` 的 Vite 进程占用 5173，会造成 command-lock；此前独立运行 6 项通过。
- `pytest tests -q --continue-on-collection-errors --ignore=tests/test_start_modern.py`：666 passed、1 skipped、1 个既有收集错误 `tests/test_cet6.py`（导入已删除的 `echoloop.graded`）；未通过跳过隐藏。
- 已覆盖浏览器：六业务路由真实 mock API、筛选、词书、章节、结构编辑保存/恢复、句子听写、错句遮盖/听写；目标测试/阶段/配额、复习 cloze/评分/快捷键、语音知识弧线/popover/速查高亮/历史恢复；句子页查词、词卡收藏、MDX 沙箱与精讲内词卡。
- 未实机验证：真实视频导入、真实 EPUB、外部元数据/翻译模型、备份/LAN、阅读器真实 TTS/词典 iframe/生成任务/手动恢复提交/未缓存外刊抓取，以及精听播放器的个人资料、真实朗文词库和外部服务。
### 阅读器收口回归 · 2026-12-05
- 已通过：`npm run typecheck`、`npm run build`；`test_modern_reader.py` + `test_modern_reader_regressions.py` 7 passed；全部 modern 前端测试 26 passed；阅读后端 7 个相关文件 62 passed。
- 新增测试覆盖学习时长（SPA 卸载/隐藏/空闲上限）、滚动深链与书签、分页/滚动位置保持、服务端进度优先与卸载尾量、语音单次回退与停止释放、重译 SSE/POST 清理。
- 未在单次命令内跑完全量 `pytest tests`：本轮 harness 300 秒超时；已分别运行阅读器、modern 前端和阅读后端回归，既有 `test_cet6.py` 收集问题未扩大处理。

### Migration Stabilization 收口 · 2026-12-06

- 基线 `c86a336`。完成全项目功能矩阵、技术债和发布清单：`docs/migration/final-audit.md`、`docs/migration/technical-debt.md`、`docs/migration/release-checklist.md`。
- 修复 P1：奖励接口跨浏览器重复推进 SRS；测试白名单遗漏 `conftest.py` 与大量有效测试；启动器测试与现有 Vite 共用缓存锁。
- 修复 P2：写作重试未校验 `targetWords`、写作计时暂停仍累计、阅读/播放进度乱序、阅读 beacon 失败无回退、手动恢复晚返回后订阅、`revealCue` RAF 泄漏、文章切换旧请求回写、播放器卸载后 notice 定时器、全局语流请求反复取消、口语后台录音、题目切换结果归属、写作删除并发。
- 新增 `tests/conftest.py`、测试 fixture 和有效测试的 Git 白名单；新增 `.github/workflows/ci.yml`。默认入口、旧版页面、旧 URL 与用户数据均未切换或清理。
- 全量结果见本轮最终报告；生产构建主包 `692.23 kB` / gzip `344.81 kB`，体积警告仍在。真实设备、真实模型、安装包和人工视觉验收仍未完成。

### Release Candidate 稳定化 · 2026-12-06

- 基线 `3982a37`。详见 `docs/migration/release-candidate.md`。
- 修复 CI Python Job 缺少前端构建与 Chromium 安装；修复后台录音边界（隐藏页拒录、权限期间转后台释放轨道、后台 Part 2 准备取消）。
- 干净快照（`git archive 3982a37` + 本轮改动）：`npm ci`/typecheck/build/`uv sync --frozen` 通过，收集 701 项，`700 passed, 1 skipped`。
- 修复 `test_modern_study` 伪数据音素 id 缺陷（主工作区真实标注缓存曾掩盖）。
- `uv build --wheel` 已确认包含 `static/modern` 全部资源；解包副本生产启动 `/modern/`、`/api/version` 正常，旧版 `/` 保留。默认入口未切换，未提交推送。
