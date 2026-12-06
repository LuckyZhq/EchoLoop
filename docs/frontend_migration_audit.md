# EchoLoop 现代前端阶段验收（2026-12-06 更新）

## 实际检查
- 2026-12-06 写作与翻译已接通原 42 道题、自选题、草稿、图表、计时、评分及历史。使用生产 React 构建、Chromium、隔离 Python HTTP 服务和受控模型响应验收。评分契约沿用原有规则，批改请求可安全重试，写作与口语共用挑战词和奖励组件。见[功能矩阵与发布待办](migration/writing.md)。
- 2026-12-06 口语练习已接入跟读、双考试模考、挑战词句和历史。Chromium 虚拟麦克风 3 类场景和相关回归 40 项通过。全量收集 691 项，收集阶段无错误。真实后端处理录音、历史、考试分档、形态匹配及 SRS，ASR、付费反馈和语音使用隔离响应。详见[口语功能矩阵](migration/speaking.md)。
- 2026-12-06 精听播放器已接入原生媒体、字幕、听写、词卡、语流、精讲、重译与续播。5 类隔离浏览器场景覆盖本地音视频、390/820/1330px 视口、千条字幕与任务清理。全量为 682 项通过、1 项跳过、1 个既有 `test_cet6.py` 收集错误。旧播放器链接可用，默认入口仍为旧版。详见[功能矩阵与验收边界](migration/listening-player.md)。
- 2026-12-05 状态：六业务路由（精听、阅读、词书、生词、句子、错句）与首页、搜索、五类设置、目标、复习、语音知识均已迁移；阅读详情已迁到 `#/reader/<id>`，旧 `/reading/<id>` 保留回退；精听播放器仍保留旧版，默认入口未切换。
- 2026-12-05 阅读器：`test_modern_reader.py` 以隔离数据、真实 Python 服务与 Chrome/CDP 覆盖加载/空态/404、失败恢复表单、SSE 外刊刷新、分页/页缘翻页与图片、双语、译文语言不匹配提示、书签恢复、`?s=` 深链、章节抽屉、词卡、句子收藏、精讲、语流音变、高亮、摘要标记已读、重新翻译确认、快捷键与 390px 窄屏。真实 TTS、阅读器内 MDX iframe、章节生成/实际重译、手动恢复提交、未缓存外刊抓取、护眼配色全组合和部分摘要链接尚未实机验证。
- 2026-12-05 收尾：句子/错句的计数、练习切换、评分分档、错词划线、跳转按钮与空态已对齐旧版；精听库补齐“粘贴链接”与 Ctrl+V 自动导入提示；设置补上 API 用量卡片，词书与学习设置的目标/复习入口改走 React 路由；`test_modern_dictionary.py`、`test_modern_study.py`、`test_modern_reader.py` 已纳入 Git 白名单。`npm run typecheck`、`npm run build` 通过；`pytest tests -q --continue-on-collection-errors --ignore=tests/test_start_modern.py` 为 666 passed、1 skipped、1 个既有收集错误（`tests/test_cet6.py`）。
- 历史记录（2026-12-04）：新版八个测试文件 20 passed，主 JS 698.29 kB；CDP `returnByValue` 序列化 DOM 节点与 fixture 签名问题已在后续修复。失败项现已通过，不再作为当前结论。
- 历史结论（2026-12-04）：App 仅有 home/settings 两种业务页面，资料库、生词本、目标、复习、阅读器和精听跳转旧版；已被 2026-12-05 的六业务路由与目标/复习/语音知识迁移取代，保留作审计轨迹。
- React 端已无 i18n.ts 或界面语言消费者，导航、搜索、设置均固定简体中文；外观与旧版共享 appearance/colorScheme，护眼配色仅作用于阅读器。
- Looseleaf 原生 UI 文件：button/card/dialog/paper/tape。表单使用原生控件与统一 `Notice`/`ConfirmDialog`；文件输入保留原生控件。
- Python `/modern/` 保留实验入口；`/api/ui-translations` 已移除，旧版 i18n 仅供旧页面暂留。未切换旧入口。
- 构建通过，主 JS 687.48 kB；业务页面按路由懒加载，Translation/Speech/DataSettings 已拆包，Vite 仅提示主包超过 500 kB。
- 失败项已关闭：`test_modern_appearance.py` 的 CDP 返回值与 fixture 签名问题已修复并通过；该测试及 `test_modern_dictionary.py`、`test_modern_study.py` 均已纳入 Git 白名单。
- 验证入口限定为 `tests/`。`tests/test_cet6.py` 的历史收集错误已修复，当前覆盖 CET-SET6 题库及反馈和缓存外刊的跟读来源。
- 未进行真实密钥/模型下载/音频/备份恢复/LAN 实机操作；不宣称全部设置完成。未人工验收完整页面视觉。工作区含未提交迁移文件，未提交/推送。

### 阅读器 P1/P2 收口 · 2026-12-05
- `useReaderActivity` 恢复 `/api/activity` 学习时长：按可见性、120 秒空闲上限和 15 秒节流记账；SPA 卸载、`visibilitychange`、`pagehide` 使用 keepalive/beacon 刷出尾量。真实服务 + Chrome 验证隐藏与 SPA 卸载均落账，模拟 300 秒空闲只记 1–120 秒。
- 滚动模式深链、书签和分页/滚动切换使用统一 `revealCue` 锚点；页码同步在模式切换目标页到达前不覆盖选择。真实浏览器验证 `?s=9`、SPA 书签恢复、第 2 页→滚动→滚到后部→书页仍回到对应页。
- 服务端书籍进度按 `updated_at` 与本地书签 `at` 取较新者，并等待服务端初始化后再允许写入；1.5 秒防抖进度在 SPA 卸载时经 beacon 刷出。验证服务端 9 覆盖旧书签 2，选句 12 后立即离开仍保存 12。
- `useReaderSpeech` 每次朗读使用 generation token，神经音频 `error` 与 `play().catch` 共用一次性回退；停止时清空事件、`src` 并 `load()` 释放资源。验证双重错误只回退一次，停止后陈旧回调不再朗读。
- 重译任务保存 `subscribeJob` 停止函数与请求 token，卸载/新请求关闭旧 SSE，POST 晚返回不再订阅，陈旧完成回调不再触发文章重载。新增 `tests/test_modern_reader_regressions.py` 5 项行为测试。
## 后续方案
### 0. 收口验收基线
修复 CDP 条件及真实键盘测试、fixture 签名与隔离；将 test_modern_appearance.py 纳入 Git；限定 pytest tests/，处理或明确记录已删除 graded 导入与 ref 示例收集问题。不弱化断言。重跑所有现代前端测试与相关回归。
### 1. 设置与公共契约
界面固定简体中文，不再投入 i18n/RTL；统一表单/确认弹窗，按需引入原生 Looseleaf 控件；保留共享浏览器偏好，区分全局配色与阅读护眼配色；在隔离环境实测模型、备份、LAN。路由已扩展为六业务页面加设置分组映射，继续兼容旧深链接与搜索结果。API 层补充 HTTP 错误状态、取消和非 JSON 响应处理，复用现有后端。以实测拆包，优先优化首屏而不是提高 Vite 阈值。
### 2. 资料库和词汇（已完成）
index.html/index.js -> 精听资料库（/api/library、现有导入任务/SSE/轮询）；reading.html/reading.js -> 阅读资料库（/api/classics 与已有文章接口）；wordbook/vocab/sentences/mistakes -> 生词与收藏管理，复用原数据契约。每个页面独立切换链接，详情尚未迁移时保留旧跳转。
### 3. 学习模块
目标、复习、语音知识、口语、写作及翻译均已接入新版。集中验收真实模型、设备和实际学习数据，记录共有的 SRS 幂等风险，再评估后续发行切换。
### 4. 阅读器与公共查词/标注（阅读器已接入，部分功能待实机）
公共词典、词卡、按需 MDX、英英/双解、收藏与标为认识已迁移，并同时接入句子页与阅读器。`article.js` 的加载、外刊 SSE、分页、进度、章节、选区/标注、精讲、语流音变、摘要与快捷键已由 `features/reader` 实现；复用了 `MarkedText`/`WordCard`/`MdxPanel`、`LessonContent` 与 `ConnectedLine`。旧 `/reading/<id>` 仍可直接访问，React 内部链接统一走 `#/reader`。MDX HTML 仍只进 `sandbox=""` iframe，不注入主文档。剩余验收集中在真实音频、词典 iframe、生成任务和少数交互细节。
### 5. 精听播放器
新版走 `#/player/<id>?t=…&dictate=wrong`，旧版路径仍可访问。媒体时钟和词级高亮留在媒体层，停留在同一句时高频媒体事件无需 React 提交。下一阶段使用真实资料库和真实翻译/解析供应商验收，覆盖不同格式、设备及主题。
### 6. 发布切换
完成全部业务覆盖、全量回归、视觉及真实场景验收、静态资源打包及许可，逐步切默认路由，保留回滚，最后清理旧实现。

### Migration Stabilization 复核 · 2026-12-06

- 基线 `c86a336`。新增 `docs/migration/final-audit.md`、`technical-debt.md`、`release-checklist.md`，按功能、数据兼容、测试证据和真实验收状态重新核对全部主要模块。
- 已关闭的确认问题：奖励重复推进 SRS、写作 `targetWords` 重试不一致、写作计时暂停累计、阅读/播放进度同会话乱序、阅读 beacon 失败丢尾量、手动恢复晚返回订阅、阅读 RAF 泄漏、文章切换旧请求回写、播放器卸载后 notice 定时器、语流知识请求反复取消、口语后台持续录音、题目切换结果归属、写作删除并发。
- 测试可复现性：放行 `tests/conftest.py`、有效测试与 EPUB fixture；启动器测试使用独立 Vite 缓存目录。默认入口与旧版静态页保持原状。
- 仍未验证：真实 EPUB/外刊/视频/高码率媒体、真实麦克风与 ASR/TTS、真实付费模型、真实用户数据备份恢复、LAN 手机、安装包/升级链路、人工多视口截图和首屏性能指标。
- 结论：不存在未处理的确认 P0/P1；允许进入真实环境验收和默认入口切换准备，暂不切换默认入口。

### Release Candidate 稳定化 · 2026-12-06（基线 `3982a37`）

- CI：`.github/workflows/ci.yml` 的 Python Job 补全 `npm ci` + `npm run build` + `index.html` 校验，并用 Playwright Chromium 替代不可靠的 Ubuntu `chromium` apt 包；本地 YAML 校验通过，首轮远端结果待推送验证。
- 录音：`useAudioRecorder` 拒绝隐藏页开始录音；权限申请期间转后台时中止并释放迟到轨道；`SpeakingTestPanel` 在后台取消 Part 2 准备；已提交 ASR 不因隐藏取消。真实 Chromium `background` 场景通过。
- 数据：奖励键有界幂等（每词 20 键）与无键兼容已核实并补测试；订正“跨标签共享会话”的错误表述；经典原著陈旧序号下章节完成仍保留（补测试）。
- 可复现性：修正 `test_modern_study` 伪数据音素 id 缺陷（干净环境暴露，真实缓存曾掩盖）；干净快照 `700 passed, 1 skipped`（701 collected）。
- 发行：`uv build --wheel` 的 wheel 含 `static/modern` 全部资源与许可；解包副本生产启动 `/modern/`、`/api/version` 正常，旧版 `/` 保留。
- 结论：有条件通过；默认入口未切换。剩余阻塞：真实设备/模型/数据验收、首轮远端 CI、发行包全新 venv 冷安装、人工多视口视觉复核。
