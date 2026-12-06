# EchoLoop React 默认入口切换检查清单

基线：`main` / `3982a37`

原则：React 成为默认入口前，旧版入口、旧 URL、旧数据和回滚路径必须同时可用。

## A. 构建与依赖

- [x] `frontend/package-lock.json` 存在，`npm ci` 可用于干净安装
- [x] `npm run typecheck` 通过
- [x] `npm run build` 通过
- [x] 生产构建写入 `src/echoloop/static/modern/`
- [x] 确认最终安装包/wheel 包含 `static/modern/` 构建产物（`uv build --wheel` 含 index、27 js、6 css、22 字体与许可）
- [x] 在全新干净克隆中执行一次 `uv sync --frozen`、`npm ci`、`npm run build`（`git archive 3982a37` 干净快照 + 本轮改动通过）
- [ ] 检查 Node、Python、FFmpeg、Chromium 的最小版本说明

## B. 自动化测试

- [x] `pytest --collect-only -q` 可收集全部有效测试
- [x] `conftest.py`、测试 fixture 和 `tests/books/pride-and-prejudice.epub` 已纳入 Git 跟踪范围
- [x] 启动器测试使用独立 Vite 缓存，不依赖用户现有 Vite
- [x] 本轮全量测试完成，失败项已定位并修复后复跑
- [x] 唯一跳过项已解释：`tests/test_graded.py` 对应已移除的 `echoloop.graded`，不纳入发布测试白名单
- [x] 干净快照全量测试：701 collected、700 passed、1 skipped（提交后应按最终提交再复跑一次）
- [ ] 首轮 CI（Ubuntu Python/前端、Windows 启动器）通过
- [ ] 明确记录 CI 跳过项及平台限制，不以跳过代替通过

## C. 数据与安全

- [x] 奖励接口按稳定奖励键做服务端去重，SRS 算法未改
- [x] 写作重试校验题目、正文、用时、图表和 `targetWords`
- [x] 阅读/播放进度写入具备同会话顺序保护
- [x] MDX 仍使用 `sandbox=""` iframe 和 `default-src 'none'` CSP
- [x] 释义 HTML 经 `formatMeaningHtml` 转义
- [x] 本轮未删除、覆盖或恢复真实用户数据
- [x] 用隔离数据验证备份/恢复后的 `words.json`、`writing/`、`speaking/`、阅读进度（`test_backup_network.py`、`test_modern_data_settings.py` 通过）
- [x] 验证 LAN 模式无法读取 API Key、无法修改本机敏感设置（`test_backup_network.py`、`test_server.py`、`test_settings.py` 通过）
- [x] 验证 API Key 不出现在日志、错误提示和导出文件（源码核对 + 相关测试通过）

## D. 真实环境验收（需要用户授权/设备）

### 精读

- [ ] 导入真实 EPUB，打开经典原著并生成章节
- [ ] 真实外刊抓取、分页/滚动、阅读位置恢复
- [ ] 真实 MDX 查询、TTS、高亮和句子精讲
- [ ] 长文章滚动与切换页面后的资源回收

### 精听

- [ ] 真实视频导入、下载、字幕生成
- [ ] 高码率长视频、逐词高亮、语流音变、听写、重译
- [ ] 学习时长与观看位置落盘
- [ ] 千句字幕连续跨句播放

### 口语

- [ ] 物理麦克风、权限拒绝/延迟返回
- [ ] 本地 ASR、云端 ASR
- [ ] CET-SET6 与 IELTS 模考
- [ ] 原句跟读、历史录音、挑战词奖励
- [ ] 页面切后台时录音停止提示符合预期

### 写作

- [ ] 真实六级作文、六级翻译、雅思 Task 1/2、G 类书信
- [ ] 实际 API 评分、草稿恢复、历史回读
- [ ] 提交后继续编辑、计时暂停语义
- [ ] 响应丢失后的重试不重复保存、不重复奖励

### 设置与发行

- [ ] 真实词典目录、模型设置、API 用量
- [ ] 独立测试数据的备份与恢复
- [ ] LAN 手机访问
- [ ] Chrome/Edge/Firefox 中至少两个浏览器
- [ ] 浅色、深色、护眼主题
- [ ] Windows 启动、生产模式启动、离线缺失资源提示

## E. 视觉与性能

- [x] 自动化文章布局测试覆盖 1440/1100/500 宽及浅色/深色
- [ ] 390 px、820 px、桌面视口人工截图复核
- [ ] 页面标题、正文、按钮、Dialog、空态和焦点可见性检查
- [x] 记录主包 692.23 kB / gzip 344.81 kB
- [ ] 记录首屏关键请求、实际 LCP/交互延迟
- [ ] 评估是否拆分 Ink、字体或首屏非必要模块
- [ ] 不使用提高 `chunkSizeWarningLimit` 代替优化

## F. 发布与回滚

- [x] 确认 React 构建产物进入 wheel/安装包/发行目录
- [ ] React 成为默认首页，同时保留 `/classic` 或旧入口
- [ ] 旧版深链接继续映射到对应 React 页面或旧页
- [ ] 构建缺失或加载失败时回退旧入口
- [ ] 保持 `/api/*`、`/media/*`、静态资源路径不变
- [ ] 准备上一版本安装包和用户数据备份
- [ ] 回滚只切入口，不删除旧静态资源和用户数据
- [ ] 回滚后验证共享数据：收藏、生词、SRS、阅读/观看进度、听写、口语录音、作文历史、草稿、学习时长、设置

## 当前结论

**有条件通过，允许进入真实环境验收和默认入口切换准备，但暂不切换默认入口。**

阻塞项：真实设备/真实模型/真实数据验收、首轮远端 CI 结果、发行包在全新 venv 的冷安装、人工多视口视觉复核。详见 `docs/migration/release-candidate.md`。
