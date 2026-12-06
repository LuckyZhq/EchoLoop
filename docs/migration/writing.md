# 写作与翻译 React 迁移

2026-12-06 审计基线为 `fcb7079`。工作树已有未跟踪的 `docs/mdx_dict_bundle.md`，口语与播放器源码在当前基线已提交。生产资源继续由 Vite 写入 `static/modern/`。默认入口、旧 `/writing` 及用户数据目录沿用现状。

## 功能等价矩阵

| 旧版功能 | 源码位置 | API / 数据依赖 | React 实现 | 验收方式 | 状态 |
|---|---|---|---|---|---|
| 五类题库、六个标签、自选题、API 提示 | `static/writing.html:71–151,353–364` | `GET /api/writing`、`writing_tasks.json`、`minWords`、`track`。题库分别为 8 / 8 / 16 / 6 / 4 道，书信列表字段为 `letters` | WritingPage | 真题库、空态、重试、路由 | 已迁移，Chromium 通过 |
| Task 1 柱状图、折线图和表格 | `static/writing.html:83–117` | `chart.kind/title/unit/categories/series`，历史保存原图，单位涉及 %、$、k、L 和空字符串 | WritingChart | 核对所有原题数值、零/相等值、窄屏和历史 | 已迁移，Chromium 通过 |
| 输入、草稿、字数和计时 | `static/writing.html:74–80,144–181,300–308` | `writingTab`、`essayDraft:{id}`、`essayDraft:own-{kind}`、`essayPrompt:{kind}`。建议时长为 30 / 30 / 40 / 20 / 20 分钟 | WritingEditor | 五类恢复、新旧互读、输入法、计时和会话清理 | 已迁移，Chromium 通过 |
| 批改、评分和反馈 | `static/writing.html:184–261`、`server.py` 的 `POST /api/writing/mark`、`writing.py` | 25/40 词提交门槛、12,000 字符上限、题库原题取自后端、CET 15 分制及 106.5 折合、IELTS 9 分制 | WritingEditor、WritingFeedback、MarkedEssay | 跨会话乱序、拒绝/重试、后端历史落盘、异常模型输出 | 已迁移，受控模型通过；真实模型待验 |
| 挑战词句和显式奖励 | `static/writing.html:310–350`、口语 OutputTargets 和 Reward | `/api/output/targets?limitWords=5&limitSentences=2`、`POST /api/output/reward`、`output_loop.py`。奖励按稳定键在服务端有界幂等（每词最近 20 键），未带键的旧客户端保留原逐词写入 | 共享 OutputTargets、OutputReward 和 TargetOutcome | 词形、未命中、跨标签去重和口语回归 | 已迁移，Chromium 与口语回归通过 |
| 我的练习、详情和删除 | `static/writing.html:264–290`、`writing.py` 的历史方法 | `GET /api/writing` 返回摘要，`GET/DELETE /api/writing/{id}` 操作单条。记录位于 `library/writing/` | WritingHistory 复用图表和反馈 | 查看、删除确认、失败重试、草稿保留 | 已迁移，Chromium 通过 |

## 实施顺序

1. 建立路由、列表和原生图表。题库仍由 Python 提供，图表提供可展开的精确数值。
2. 用按题挂载的编辑会话管理草稿和计时。输入时直接落浏览器存储，以单调时钟计算剩余时间。
3. 提交时捕获题目、正文、用时和词汇。原请求可独立写入后端，编辑会话隔离反馈与滚动。提交重试需要识别响应丢失后的已存结果。
4. 共享口语的挑战词与奖励组件。继续复用 Python 词形匹配、评分及 SRS 算法。
5. 用生产构建资源在 Chromium 验收等价矩阵，补齐 Git 测试白名单。执行口语、CET-SET6、目标词、阅读及播放器回归和全量收集。

## 实现与兼容

- **草稿**：同源新版与旧版直接读取相同的浏览器键。输入或输入法提交时同步保存，切题后从对应键恢复。存储不可用时当前编辑器仍可输入和提交。六级翻译只显示当前词数及 25 词提交门槛，其余类型显示后端建议字数及 40 词提交门槛。
- **计时与提交**：每个编辑器挂载为独立会话，以 `performance.now()` 计算时间。恢复草稿时从限时重新开始，首次输入启动。提交捕获题号、类型、原题、作文、用时和挑战词；已卸载会话的回调只触发历史列表刷新。提交后继续编辑时，结果明确对应提交版，保留草稿和计时。
- **断网恢复**：React 提交保留原请求体，并通过可选的 `X-EchoLoop-Writing-Request` 提供请求编号。同一编辑会话重试相同快照时使用原编号，已保存则返回同一条记录，处理中返回 409 并提示稍后重试。历史兼容已有 12 位编号及 React 32 位编号。离开会话后从「我的练习」查看已落盘结果，旧页提交仍用原请求。
- **安全渲染**：按题库原值绘制 SVG 和表格。作文与模型字段由 React 文本节点渲染，改错根据原文区间标记，重复原句按次序分配，大小写、空白和标点差异通过词序列定位。重叠或无法定位的建议保留在独立列表。
- **挑战词与 SRS**：写作与口语复用推荐、选择、命中和奖励组件。继续使用 Python 词形匹配及 SRS 算法。奖励键按 `writingReward:<id>` 和 `speakingReward:<id>` 隔离，已有口语奖励状态可读。现代页以进行中请求、浏览器存储和可用的 Web Locks 防重。

## 发布前待办

- 用实际六级译文及 Task 1 图表运行已配置模型，核查历史回读、评分理由和参考版本。浏览器测试通过受控模型响应验证流程，不能评价真实模型的评分表现。
- 明确跨浏览器、旧页及已写入 SRS 但响应丢失的去重策略。当前奖励接口逐词调用 `words.grade`，没有可与词表更新原子提交的奖励收据；仅加接口请求编号无法覆盖部分写入。现有浏览器去重已保留。
- 汇总口语后台时限、Part 2 挑战词快照和此前阅读器、播放器的设备与数据验收。Vite 主包仍有体积警告，另行评估首屏加载。

## 本轮验证

- `npm run typecheck` 通过，`npm run build` 通过，Vite 转换 254 个模块并继续报告主包体积警告。
- `pytest tests/test_modern_writing.py -q` 为 5 passed，覆盖四组生产 Chromium 场景和并发请求编号重试。
- CET-SET6、写作历史、目标词及口语后端专项为 18 passed；口语、阅读器、精听播放器、新版入口等受影响回归为 40 passed。
- 首次 `pytest tests -q` 为 695 passed、1 skipped、1 failed。失败项是启动器测试遇到本机 5173 上既有 Vite 锁，未终止用户进程；排除该项后完整执行为 695 passed、1 skipped、1 deselected。其余 695 项本轮通过。
- `git diff --check` 通过。390 px 生产 Chromium 截图确认 Task 1 图表、题目和编辑器无页面横向溢出。
- 真实模型评分、真实用户草稿迁移和真实学习数据未在本轮调用；受控响应只验证客户端与后端契约。

## 文件清单

| 范围 | 文件 |
|---|---|
| 写作前端 | `frontend/src/features/writing/` 下的 WritingPage、WritingEditor、WritingHistory、WritingChart、WritingFeedback、MarkedEssay、useWritingTimer、types、utils 和 writing.css |
| 共用输出 | `frontend/src/features/output/` 下的 OutputTargets、OutputReward、TargetOutcome、types 和 output.css。口语的 OutputTargets 移至此目录 |
| 接入与后端 | `frontend/src/app/App.tsx`、`frontend/src/lib/api.ts`、口语 SpeakingTestPanel、SpeakingFeedback、types、speaking.css，以及 `src/echoloop/{server,writing}.py` |
| 测试 | 新增 `tests/test_modern_writing.py`，`.gitignore` 放行该文件及本地已有的 `test_speaking_writing.py`、`test_output_loop.py`。`test_cet6.py` 在基线已被 Git 跟踪 |
| 文档 | 本文、`docs/frontend_migration.md`、`docs/frontend_migration_audit.md` 及项目交接记录 |
