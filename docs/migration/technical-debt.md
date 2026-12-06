# EchoLoop React 迁移技术债台账

审计日期：2026-12-06

基线：`main` / `3982a37`（RC 复核见 `docs/migration/release-candidate.md`）

状态：`已修复`、`已验证`、`未修复`、`未验证`、`不适用`。

严重性：P0 安全/数据损坏/核心不可用；P1 核心缺失/记录丢失/严重重复写入/构建测试不可复现；P2 边界、竞态、生命周期、兼容性；P3 视觉细节、文档、无证据的性能建议。

## 已处理问题

| ID | 级别 | 问题与根因 | 状态 | 修复与证据 | 剩余风险 |
|---|---|---|---|---|---|
| EL-MIG-001 | P1 | `/api/output/reward` 只依赖浏览器端去重，跨浏览器或响应丢失后会重复调用 `words.grade`，重复推进 SRS | 已修复 | `words.grade_reward` 在单次 `words.json` 写入中按词记录 `reward_keys`，同一稳定奖励键不重复评分；`OutputReward` 发送 `key`；`test_output_loop.py` 覆盖重复请求 | 奖励键每词保留最近 20 个；极端旧键淘汰后再次重放仍可能重复，属于有界风险 |
| EL-MIG-002 | P1 | `tests/conftest.py` 和大量有效测试被 `.gitignore` 忽略，干净克隆无法复现测试，且 `conftest.py` 的用量文件隔离会丢失 | 已修复 | `.gitignore` 显式放行 `conftest.py`、有效测试与 `tests/books/pride-and-prejudice.epub`；`git archive 3982a37` 干净快照 `pytest --collect-only` 收集 701 项、全量 700 passed、1 skipped | 干净快照叠加了本轮未提交改动；改动提交后需再跑一次 |
| EL-MIG-003 | P1 | 启动器测试与用户现有 Vite 共用 `node_modules/.vite`，会争用缓存锁 | 已修复 | `vite.config.ts` 支持 `ECHOLOOP_VITE_CACHE_DIR`；启动器测试使用 `tmp_path/vite-cache`；目标测试在现有开发服务运行时通过 | 端口竞争仍是低概率；测试使用动态端口 |
| EL-MIG-004 | P2 | 写作重试只校验正文等字段，未校验 `targetWords`；同请求编号可返回不同挑战词对应的旧结果 | 已修复 | `writing.mark_and_save` 保存并比较规范化 `targetWords`；前端快照比较增加 `taskId`、`kind`；`test_speaking_writing.py` 覆盖冲突 | 旧记录没有 `targetWords` 时按兼容策略放行，无法追溯其原始挑战词 |
| EL-MIG-005 | P2 | 写作计时停止后 `seconds()` 仍随真实时间增长，恢复输入会把暂停时间计入 | 已修复 | `useWritingTimer` 分离累计时间与当前运行起点；`stop()` 冻结累计值，`start()` 从暂停点恢复 | 纯前端逻辑，尚无独立 JS 单元测试；生产 Chromium 写作套件通过 |
| EL-MIG-006 | P2 | 阅读进度和阅读时长在 `sendBeacon` 返回 `false` 时直接返回，离开页面会丢记录 | 已修复 | 两个 hook 均检查 `sendBeacon` 布尔返回值，失败时回退到 `fetch(..., keepalive: true)` | Beacon 入队不等于服务端持久化，仍无服务端确认 |
| EL-MIG-007 | P2 | 手动恢复文章 POST 晚返回时，组件已卸载仍会创建任务订阅 | 已修复 | `ArticleReaderPage` 增加 `alive`、`manualRun` 守卫；POST 后、订阅前、完成后均检查当前挂载与运行号 | 无法覆盖浏览器强制终止进程的极端情况 |
| EL-MIG-008 | P2 | `revealCue` 递归 `requestAnimationFrame` 没有取消，文章切换或卸载后仍可能滚动旧节点 | 已修复 | 保存 `revealFrame`，新调用、文章切换和卸载时取消；递归前检查 `alive` | 无 |
| EL-MIG-009 | P2 | 文章切换后，旧的外刊抓取、收藏高亮、句子和语言请求仍可能回写新文章 | 已修复 | `useReaderArticle` 使用 `activeId` 与 `AbortSignal`；高亮保存/删除检查当前文章；阅读器相关请求检查 `signal.aborted` | 旧请求在服务端仍可能完成，但不会污染新页面状态 |
| EL-MIG-010 | P2 | 章节切换或页面离开时，旧阅读进度请求可能晚于新请求到达并覆盖最新章节 | 已修复 | 阅读进度和章节完成请求携带 `client_session` / `client_seq`；`classics.update_book_progress` 忽略同一会话的旧序号；切换 scope 前主动 flush 旧进度 | 不同设备/浏览器之间不共享序号；跨设备写入仍按到达顺序处理 |
| EL-MIG-011 | P2 | 播放器保存成绩/收藏/词汇后，已卸载页面仍会设置 notice 并创建定时器 | 已修复 | `PlayerSession` 增加 `alive` 守卫；`notice()` 在卸载后直接返回；卸载清理定时器 | 业务写入本身允许继续完成 |
| EL-MIG-012 | P2 | 同一视频的进度写入在慢请求或 beacon 下可能乱序，旧时间覆盖新时间 | 已修复 | 客户端携带 `clientSession` / `clientSeq`；`touch_recent` 忽略同会话旧序号；`test_recent_ordering.py` 覆盖 | `SESSION` 在每个标签页/刷新时独立生成，不跨标签共享；跨标签与跨设备写入按到达顺序处理，无跨会话序号比较 |
| EL-MIG-013 | P2 | 全局语流知识请求依赖当前字幕键，字幕变化会反复取消同一全局请求 | 已修复 | 请求 effect 只依赖 `enabled`、`payload`；错误通过 `keyRef` 归属当前字幕 | 单句批量注释仍会随当前句变化重取，属于预期行为 |
| EL-MIG-014 | P2 | 口语录音在页面后台继续，后台定时器被节流后可能超过最大时限，且缺少隐私提示 | 已修复 | `useAudioRecorder` 监听 `visibilitychange`：隐藏页面拒绝开始新录音；权限申请期间转后台则中止操作，迟到的 `getUserMedia` 轨道立即释放；`SpeakingTestPanel` 在后台取消 Part 2 准备倒计时并提示；已提交的识别不因隐藏取消。`test_modern_speaking.py` 新增真实 Chromium `background` 场景 | 产品策略定为“仅前台录音”；如未来需要后台录音，需重新做隐私设计 |
| EL-MIG-015 | P2 | 题目切换后，旧录音的识别结果或音频 Blob 可能归到新题 | 已修复 | 口语与跟读使用 `revision` 校验识别结果；录音 Blob 仍立即提供回放，但结果不写入新会话 | 低概率的识别回调竞态仍依赖 `AbortSignal` |
| EL-MIG-016 | P2 | 写作删除未参与 `_lock`，可能与同 ID 保存并发并导致记录被复活 | 已修复 | `writing.delete` 在 `_lock` 内检查并删除；保存仍使用临时文件 + `Path.replace` | Windows 上跨进程文件锁未实现；当前服务是单进程多线程 |
| EL-MIG-017 | P1 | CI 的 Python Job 未安装 Node 依赖、未构建 `static/modern/`，依赖 `index.html` 的浏览器测试无法运行；Ubuntu `chromium` apt 包不可靠 | 已修复 | `ci.yml` Python Job 在 pytest 前 `npm ci`、`npm run build`、校验 `index.html`，安装 Playwright Chromium 并暴露为 `chromium`；YAML 可解析，三 Job 完整 | 首轮远端 CI 结果待授权推送后确认 |
| EL-MIG-018 | P1 | `test_goals_review_and_knowledge_routes` 的 `fake_annotate` 给同一词全部音素相同 id，与其 `p0-d-2` 链接不一致，干净环境（真实缓存缺失）下 arc 永不渲染 | 已修复 | 伪数据改为按音素序号生成 `p{index}-d-{phone}`；清理陈旧标注缓存后干净全量通过 | 主工作区曾因真实标注缓存掩盖该测试缺陷 |

## 未修复/待验证问题

| ID | 级别 | 问题 | 状态 | 证据/影响 | 建议 |
|---|---|---|---|---|---|
| EL-MIG-101 | P3 | Vite 主包 `index-*.js` 692.23 kB、gzip 344.81 kB，超过 500 kB 警告阈值 | 未修复 | 本轮生产构建输出；未做 bundle 组成分析 | 先测量首屏路由和 Ink/字体占比，再决定是否拆包；不要单纯提高 `chunkSizeWarningLimit` |
| EL-MIG-102 | P3 | 千句字幕、长文章、大生词本、大量学习记录的实际渲染性能未测量 | 未验证 | 本轮仅有功能测试 | 用真实数据做帧率、内存、切换回收测量后再决定是否虚拟列表 |
| EL-MIG-103 | P2 | Beacon 返回 `true` 只表示浏览器接受排队，不代表服务端已持久化 | 已知限制 | 阅读/播放离开页面的写入路径 | 真实发布验收中检查服务端日志与数据；必要时增加服务端收据 |
| EL-MIG-104 | P2 | 阅读进度跨设备/跨浏览器没有共享序号，极端情况下仍可能旧写覆盖新写 | 已知限制 | 会话序号方案只在同一客户端会话内严格有序 | 若 LAN 多设备同时阅读同一本书，需评估服务端时钟或版本向量 |
| EL-MIG-105 | P3 | 未进行人工生产构建截图复核；仅有自动化布局断言 | 未验证 | 全量套件中的文章布局、现代页面浏览器测试通过 | 发布前按 390/820/桌面三档做人工截图检查 |
| EL-MIG-106 | P2 | 真实付费模型、真实 ASR/TTS、真实麦克风、真实 MDX 全量查询未执行 | 未验证 | 受密钥、设备、模型和隐私限制 | 写入发布验收清单，由用户授权后执行 |
| EL-MIG-107 | P2 | React 构建产物目录 `src/echoloop/static/modern/` 仍被 Git 忽略，安装包/升级链路未验证 | 已验证 | `uv build --wheel` 的 wheel 含 60 项 `modern/*`（index、27 js、6 css、22 字体、许可）；解包副本生产启动 `/modern/`、JS 与旧版 `/` 均正常 | 尚无全新 venv `pip install` 冷安装验证 |
| EL-MIG-108 | P3 | CI 已创建但未在远端运行 | 未验证 | `.github/workflows/ci.yml` 本地 YAML 校验通过，三 Job（frontend/python/windows-launcher）完整 | 提交后观察首轮 Ubuntu/Windows 结果，修正平台依赖 |
| EL-MIG-109 | P2 | 真实外刊抓取、YouTube 下载、长视频字幕生成依赖外部网络和 FFmpeg | 未验证 | 本轮仅受控路径 | 用用户授权的小型真实资源验收，不下载大型模型 |

## 验证边界

- 本轮全量测试使用本机 Windows、现有 `.venv` 和已安装 Chromium；不代表 Linux/CI 已通过。
- 所有数据一致性测试使用 `tmp_path` 或隔离目录，没有删除、恢复或覆盖真实学习记录。
- 奖励幂等只调整 SRS 写入的收据与批量保存，没有修改 `review.schedule` 的间隔、熟练度或评分算法。
- 写作请求一致性保持旧记录 ID 和 `library/writing/<id>.json` 布局。

## 本轮验证结果

- `npm run typecheck`：通过。
- `npm run build`：通过；主包 692.23 kB，gzip 344.81 kB。
- 本地 `pytest tests -q --tb=short`：698 passed、1 skipped（基线，未含本轮新增用例）；本轮新增/修改用例在本地与干净环境单独通过。
- 干净快照（`git archive 3982a37` + 本轮改动）：`npm ci`/typecheck/build/`uv sync --frozen` 通过，收集 701 项，`700 passed, 1 skipped`。
- 发行包：`uv build --wheel` 成功，wheel 含全部 `static/modern` 资源与许可；解包副本生产启动 `/modern/` 与 `/api/version` 正常，旧版 `/` 保留。
- 启动器隔离测试：在现有开发服务运行时通过。
- `git diff --check`：通过。
- CI：`ci.yml` 已补全 Python Job 前端构建与 Chromium 安装，本地可解析；尚未提交或触发远端运行。
