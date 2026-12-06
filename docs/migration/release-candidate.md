# EchoLoop React Release Candidate

生成日期：2026-12-06

本文件记录本轮 Release Candidate（RC）稳定化工作。默认入口未切换，旧版前端与旧 URL 保留，未删除用户数据，未提交或推送 Git。

## 1. 发布候选版本基线

- 仓库：`F:\Code\EchoLoop`，分支 `main`，提交 `3982a37`（`Stabilize React migration and test reproducibility`）。
- 未提交改动（本轮修复，需在获得授权后提交）：
  - `.github/workflows/ci.yml`：Python Job 补全前端构建与 Chromium 安装。
  - `frontend/src/features/speaking/useAudioRecorder.ts`、`SpeakingTestPanel.tsx`：后台录音边界。
  - `tests/test_modern_speaking.py`、`test_output_loop.py`、`test_recent_ordering.py`、`test_modern_study.py`：回归测试。
  - `docs/migration/{technical-debt,speaking,writing}.md`：技术债与文档订正。
- 未跟踪文件 `docs/mdx_dict_bundle.md` 原样保留。
- `src/echoloop/static/modern/` 构建产物被 `.gitignore` 忽略，未纳入 Git。

## 2. 本轮确认缺陷

| 编号 | 级别 | 缺陷 | 处置 |
|---|---|---|---|
| RC-A1 | P1 | CI 的 Python Job 未安装 Node 依赖、未构建 `static/modern/`，浏览器测试会因缺少 `index.html` 无法运行；Ubuntu `chromium` apt 包不可靠 | 已修复 `ci.yml` |
| RC-A2 | P2 | 后台录音仅覆盖“已在录音”状态，未阻止隐藏页面开始录音、未处理权限申请期间转后台、未取消后台 Part 2 准备倒计时 | 已修复 |
| RC-B1 | P2 | 奖励幂等为每词有界 20 键，属设计限制，文档未准确记录；旧无键客户端兼容行为未验证 | 已核实并补测试/文档 |
| RC-B2 | P3 | 文档误称阅读/播放进度“跨标签页共享同一会话” | 已订正：`SESSION` 每个标签页/刷新独立生成 |
| RC-C1 | P1 | `test_goals_review_and_knowledge_routes` 的 `fake_annotate` 给同一词所有音素相同 `id`（`p{index}-d-0`），与其链接 `p0-d-2` 不一致，arc 永不渲染；主工作区被真实标注缓存掩盖，干净环境暴露 | 已修复测试伪数据 |

## 3. 实际修复文件

- `.github/workflows/ci.yml`：Python Job 在 pytest 前 `npm ci`、`npm run build`，校验 `index.html`，安装 Playwright Chromium 并按路径暴露为 `chromium`。
- `frontend/src/features/speaking/useAudioRecorder.ts`：`Operation` 增加 `stage`；隐藏页拒绝开始；权限期间转后台中止并在迟到 `getUserMedia` 返回时释放所有轨道；已提交识别不因隐藏取消。
- `frontend/src/features/speaking/SpeakingTestPanel.tsx`：`visibilitychange` 隐藏时取消 Part 2 准备并提示。
- `tests/test_modern_speaking.py`：新增真实 Chromium `background` 场景。
- `tests/test_output_loop.py`：奖励键 20 键有界与无键兼容测试。
- `tests/test_recent_ordering.py`：同序号重复请求、经典原著陈旧序号下章节完成保留测试。
- `tests/test_modern_study.py`：修正 `fake_annotate` 音素 id 生成。
- `docs/migration/{technical-debt,speaking,writing}.md`：订正跨标签会话与奖励幂等表述。

## 4. 麦克风后台录音验证

真实 Chromium（`tests/test_modern_speaking.py -k background`，`page.evaluate` 覆写 `document.visibilityState` 并派发 `visibilitychange`，非源码字符串断言）：

- 页面隐藏时点击“开始跟读”：不新增 `getUserMedia` 调用，显示“页面在后台，无法开始录音”。
- 权限申请期间转后台：迟到的 `getUserMedia` 轨道全部 `ended`，`/api/speaking/recognize` 调用数为 0，显示“录音已取消”。
- 前台恢复后正常录音、停止、识别通过。
- Part 2 准备倒计时在后台：准备被取消，`timeJump` 后不打开麦克风，显示“准备已取消”。
- 已提交 ASR 在页面隐藏时继续进行，结果正常返回（未被无意义取消）。
- 断言 `window.spy.tracks` 全部 `readyState==="ended"`、音频上下文全部关闭。

4 个 speaking 场景（shadow/exam/lifecycle/background）均通过。

## 5. CI 配置验证

- `.github/workflows/ci.yml` YAML 可解析，含 `frontend`、`python`、`windows-launcher` 三个 Job。
- Python Job 顺序：`npm ci` → `npm run build` → `test -f src/echoloop/static/modern/index.html` → `astral-sh/setup-uv` → 全局 Playwright + `playwright install --with-deps chromium` → `uv sync --frozen` → 全量 `pytest`。
- 通过 `NODE_PATH=$(npm root -g) node -e "require('playwright').chromium.executablePath()"` 解析 Chromium 路径并软链到 `/usr/local/bin/chromium`，避免 Snap 版 `chromium` 包问题；测试沿用现有 `CHROME` 发现机制。
- Windows Job 仍只跑启动器测试 `tests/test_start_modern.py`。
- 本轮未推送触发远端 CI；首轮远端结果为剩余验收项。

## 6. 干净克隆构建与测试结果

方式：以 `git archive 3982a37` 导出干净快照，仅叠加本轮经审查的源码/测试/文档改动（未复制 `.venv`、`node_modules`、`library`、真实数据、模型或构建产物）。

- `npm ci`：成功（122 packages）。
- `npm run typecheck`：通过。
- `npm run build`：通过，生成 `src/echoloop/static/modern/index.html`。
- `uv sync --frozen`：成功。
- `pytest tests --collect-only -q`：701 tests collected，无收集错误。
- `pytest tests -q --tb=short`：**700 passed, 1 skipped**（492s）。
- 跳过项：`tests/test_graded.py`，对应已移除 `echoloop.graded`，不在发布白名单。

首轮干净全量曾出现 1 失败（`test_goals_review_and_knowledge_routes`）。根因是本文件第 2 节 RC-C1：测试伪数据音素 id 与其链接不一致，主工作区的真实标注缓存掩盖了该缺陷；干净环境命中伪数据后 arc 无法渲染。修正伪数据并清理陈旧缓存后，干净全量复跑为 700 passed。

## 7. 发行包内容及安装结果

`uv build --wheel` 生成的 `echoloop-0.1.0-py3-none-any.whl`：

- 共 186 条目；`echoloop/static/modern/` 60 项，含 `index.html`、27 个 `.js`、6 个 `.css`、22 个字体（woff/woff2/ttf）。
- 含 `LICENSE.ibm-plex-mono.txt`、`LICENSE.looseleaf.txt` 及 `dist-info/licenses/LICENSE`。
- 说明 `uv_build` 会把被 Git 忽略的 `static/modern` 一并打入 wheel，打包链路无需额外规则。

用 wheel 包内 `echoloop` 副本在隔离数据目录以生产模式启动（不使用 `npm run dev`、不依赖 Vite）：

- `GET /api/version` → 200，`{"running":...}`。
- `GET /modern/` → 200，`text/html`，含 `id="root"` 与 `/static/modern/assets/` 引用。
- `GET /static/modern/assets/index-8VDgaD36.js` → 200，`application/javascript`，692235 字节。
- `GET /` → 200，旧版 `home.html`（无 React 根节点），默认入口仍为旧版。
- 缺失资源 → 404（非 500）。

限制：未在全新 venv 内执行完整 `pip install`（依赖含 spaCy 模型、faster-whisper 等大型包）；本轮改为“从 wheel 解包 `echoloop` 副本 + 复用已安装依赖”验证资源打包与服务，完整 `pip install` 冷环境安装列为实机/发行验收项。

## 8. 安全与数据验证

干净全量（700 passed）包含并覆盖以下自动化项，均在隔离目录/构造数据上执行，未触碰真实学习资料：

- 备份恢复：`test_backup_network.py`、`test_modern_data_settings.py`。
- LAN/同源/敏感设置：`test_backup_network.py`、`test_settings.py`、`test_server.py`。
- MDX `sandbox=""` 与 `default-src 'none'` CSP、释义 HTML 转义：`test_mdx_frontend.py`、`test_modern_dictionary.py`。
- 共享数据兼容（收藏、生词、SRS、阅读/观看进度、听写、口语、写作历史、设置）：各模块测试通过。
- API Key 未打印或写入日志（源码核对 + 测试）。

## 9. 性能测量结果

生产构建（与干净构建一致，主包 hash `index-8VDgaD36.js`）：

- 主 JS：692.23 kB（gzip 344.81 kB）。
- 主 CSS：126.16 kB（gzip 23.40 kB）。
- 阅读器块 `ArticleReaderPage`：60.32 kB（gzip 18.97 kB）。
- 播放器块：40.88 kB（gzip 14.69 kB）。

本轮**未做拆包/优化**：尚无 LCP、首屏关键请求数、千句字幕与长文渲染的实测证据；未提高 `chunkSizeWarningLimit` 掩盖告警。优化需在测量后按证据进行。

## 10. 视觉截图检查结果

本轮**未执行** 390/820/1440 px、浅色/深色/护眼主题的真实浏览器多视口截图。已有自动化布局测试覆盖 1440/1100/500 宽与浅色/深色，但不等于人工视觉复核。多视口截图与焦点/溢出/Dialog/空态检查列为剩余验收项，不以 CSS 推断冒充截图结果。

## 11. 用户需要参与的实机验收

以下需要真实设备、真实数据、付费服务或大型模型，未在本轮代跑，须用户参与并留存证据：

- 真实 EPUB / 经典原著、真实外刊抓取、真实 MDX、TTS。
- 真实视频导入/下载/字幕生成、高码率长视频、逐词高亮、听写、重译。
- 物理麦克风、权限拒绝/延迟、本地 ASR、云端 ASR、CET-SET6/IELTS 口语、AI 反馈、真实 TTS。
- 真实六级/雅思作文与翻译、实际 AI 评分、历史回读。
- 真实词典目录、模型设置、API 用量、独立数据备份恢复、LAN 手机访问、不同浏览器、主题、Windows 生产启动与全新克隆安装。
- 全新 venv `pip install` 发行包并生产启动。

## 12. 剩余发布阻塞项

1. 首轮远端 CI（Ubuntu Python/前端、Windows 启动器）需在授权 push 后验证通过。
2. 真实多视口生产截图与人工视觉复核（390/820/1440、浅色/深色/护眼）。
3. 真实设备/真实数据/真实模型验收（第 11 节）。
4. 发行包在全新隔离 venv 中 `pip install` + 生产启动验证。
5. 性能实测（LCP、首屏请求、千句字幕/长文/大生词表）后再决定是否拆包。

## 13. 是否允许进行 React 默认入口切换

**有条件通过：不允许本轮切换默认入口。**

本轮已关闭 CI 构建阻塞、后台录音边界、奖励幂等文档、干净可复现性与发行资源打包等关键项；干净环境全量 700 passed、1 skipped，typecheck 与生产构建通过。但真实环境验收、多视口视觉复核、首轮远端 CI 与发行包冷安装仍待完成。待这些验收项关闭后，方可进入默认入口切换阶段。
