# React 口语练习迁移

基线 `44d3d97`，工作区已有播放器改动。新版入口 `/modern/#/speaking`，旧版 `/speaking` 继续可访问。主体验收后才更新 React 导航。

| 旧版功能 | 源码位置 | API / 数据契约 | React 实施 | 验收方式 | 状态 |
|---|---|---|---|---|---|
| 三标签、今日跟读、加载与回退 | speaking.html:12–98、407–537 | GET /api/speaking，含题库、recognizer、track、history | SpeakingPage、旧偏好、独立加载 | 标签、重试、路由、窄屏 | 已迁移 |
| 设备能力、录音、MIME、计时、电平 | speaking.html:112–164 | navigator.mediaDevices，受支持的 WebM/MP4/Ogg，原始 Blob | useAudioRecorder、录音控制 | Chromium 原生 MediaRecorder、晚到权限、停录、离开与释放 | 已迁移 |
| 原句片段、TTS、录音回放 | speaking.html:166–181、197–215、458–479 | /media、/api/tts、Blob、历史音频 | 口语页独立音频生命周期 | 起止、TTS 回退、Blob URL 释放 | 已迁移 |
| 两种跟读来源、隐藏原文、快捷键 | speaking.html:183–215、454–487；speaking.py:35–91 | GET /api/speaking/sentences?source=video 或 passage，阅读来源为缓存外刊 | ShadowingPanel、原文显示按钮、源请求隔离 | 两种来源、空列表、重载、Space/R/右方向键 | 已迁移 |
| 跟读逐词评分、语速、保存记录 | speaking.html:217–270；common.js:1558；server.py:1277、1526 | recognize 原始音频；shadow {text,score,source,rec} | 复用 gradeDictation、录音绑定原句 | 原生录音、隔离 ASR、真实保存 | 已迁移 |
| CET-SET6、IELTS、Part 1/2/3、随机选题及相关问答 | speaking.html:273–330、387–393；speaking_questions.json | GET /api/speaking.questions，cet6.qa/presentation、part1/part2 | SpeakingTestPanel、沿用随机抽取及顺序 | 双考试各 Part、相关追问 | 已迁移 |
| 准备与答题、笔记、自动停录 | speaking.html:323–377 | 准备 60 秒，答题 45 / 90（六级）或 120（雅思）/ 90 秒 | 截止时间、可提前开始、取消旧计时 | 缩短测试时钟，保留原生录音 | 已迁移 |
| 答案文本、流利度和 AI 反馈 | speaking.html:378–455；server.py:1536 | stats、POST /api/speaking/feedback，cet15/ielts9 | SpeakingFeedback、单次提交与旧结果隔离 | 隔离模型、真实评分解析和历史落盘 | 已迁移 |
| 挑战词句、选择、匹配与奖励 | speaking.html:490–524；output_loop.py | targets；feedback.targetWords；reward {words} | 词可选、句子供参考，录音绑定词汇，显式奖励 | 换批、过去式匹配、SRS 持久化、重复提交 | 已迁移 |
| 跟读统计、历史反馈、音频 | speaking.html:416–451、473–479；speaking.py | overview 最近 50 句均分与最近 30 条模考、GET /api/speaking/rec/:id | SpeakingHistory 兼容旧记录 | 历史样本、录音回放与空态 | 已迁移 |

## 实施顺序

1. 接入独立口语路由及音频资源管理。先让同一时刻只存在一个录音操作，并确保权限请求过期后立即停止所有返回的轨道。
2. 迁移跟读与模考，绑定开始录音时的完整会话。按原 HTTP 契约识别、保存成绩和提交反馈。
3. 迁移挑战词和历史，核对目标配对与用户触发的奖励。跟读统计来自后端历史，口语页面无需新增 activity 上报。
4. 构建后用隔离 HTTP 与 Chromium 执行录音、浏览器、数据与回归测试。主体通过后更新导航。

## 隐私和旧数据

浏览器仅提交到现有同源识别接口。后端按用户已配置的本地或云端 ASR 工作，云端配置在录音前可见。AI 反馈发送识别文本、题目和统计，原始录音继续保存在原有目录。沿用 speakingTab、speakingSource、speakingMode、speakingHide 和全局语音偏好。

旧 `graded.py` 已在 `59e16ee` 删除，`test_cet6.py` 的顶层导入阻止了现有 CET-SET6 题库与反馈用例收集。将核对旧分级阅读断言与现在的外刊跟读来源，恢复有效的覆盖。

此前播放器待办为过期保存提示、beacon 完成确认、语流知识请求取消、连续跨句性能及真实媒体/词典/模型验收。本轮聚焦口语。

## 录音及结果归属

- `useAudioRecorder` 将权限申请、录制、停止和识别归到同一次操作。操作拥有 MediaStream、MediaRecorder、AudioContext、RAF、录音限时和收尾定时器。正常停止等最终 dataavailable 后收集 Blob；取消时先失效再立即释放设备。权限申请取消后若迟到返回，停止返回的全部轨道。
- Follow-up、题目切换、来源切换、练习标签切换、pagehide 和 SPA 离开均可取消旧操作。先停止原句／示例／回放音频再请求麦克风。独立音频控制器撤销 Blob URL、结束原声片段并使迟到的 TTS 响应失效。
- 每次开始录音时保存原句或原题、模式、Part 和挑战词。取消的识别结果退出界面链路。已经发送的成绩或反馈请求可继续在服务端保存，更新结果前检查对应会话。准备与答题各用单调时钟，题目切换清除旧准备计时。
- 挑战词的选取和形态匹配仍由原端点执行。奖励由用户点击发起，`OutputReward` 发送稳定奖励键，服务端 `words.grade_reward` 在同一 `words.json` 写入中按词记录 `reward_keys`，同一键不再重复推进 SRS；这覆盖跨浏览器与响应丢失重放。浏览器端仍用进行中锁、同源存储和 Web Locks 抑制重复点击与跨标签并发。由于每词只保留最近 20 个奖励键，极端旧键被淘汰后再次重放仍可能重复，属于有界幂等限制。
- 历史序列和录音 ID 沿用 Python 数据。Windows 上同一历史文件的读取与原子写入共用可重入锁。ASR 原始上传和模型配置、评分量表、评分记录字段及奖励请求均沿用原契约。

## 实施文件

| 工作 | 位置 |
|---|---|
| 口语页面 | `frontend/src/features/speaking/` 的 SpeakingPage、ShadowingPanel、SpeakingTestPanel、SpeakingHistory、SpeakingFeedback、RecordingControls、OutputTargets、speaking.css |
| 音频与契约 | 同目录的 useAudioRecorder、useSpeakingAudio、types、utils；`frontend/src/lib/legacy.ts` 复用原听写评分与系统朗读 |
| 接入与历史 | `frontend/src/app/App.tsx`、`frontend/src/lib/api.ts`、`src/echoloop/speaking.py` |
| 测试与文档 | `tests/test_modern_speaking.py`、`tests/test_cet6.py`、`.gitignore`、本文及两份迁移总览 |

## 浏览器与外部服务验证

- Chromium 使用 FFmpeg 生成的输入音频、虚拟麦克风和原生 MediaRecorder。录制 blob 由真实 Python HTTP 接口保存，测试核对 WebM 标识、真实音频回放、轨道关闭、AudioContext 释放和 Blob URL 撤销。
- 隔离 ASR 返回固定识别文本。付费模型替身提供受控的失败和 JSON 反馈，由真实 Python 解析、评分量表清洗、挑战词形匹配、历史写入及 SRS 奖励逻辑处理。TTS 由隔离 WAV 验证加载和回放路径。测试可推进准备时钟及缩短录音定时器，仍检查实际 30/45/90/120 秒阶段常量。
- 真实物理麦克风、其他浏览器的 MP4/Ogg 回退、安装的 ASR/TTS 模型及付费 AI 反馈待实机验证。新旧页面使用已有录音和历史文件布局。

## 本轮验证结果 · 2026-12-06

- `npm run typecheck`、`npm run build` 和 `git diff --check` 通过。口语 JS 按路由懒加载，31.25 kB（gzip 11.01 kB）。主包 691.85 kB，Vite 给出既有体积提示。
- `uv run --no-sync pytest tests/test_modern_speaking.py -q` 的 3 个浏览器场景通过，分别覆盖跟读、模考与生命周期。
- 口语和挑战词后端、CET-6、ASR 设置、播放器、阅读器、词典和现代外壳回归共 40 项通过。其中口语、CET-6 与挑战词后端覆盖 18 项。
- `pytest tests --collect-only -q` 收集 691 项，收集阶段无错误。本轮执行上述专项和回归。

## 下一阶段

以现有 writing.html 和 /api/writing 的任务、题型、字数限制、评分、历史及挑战词行为为写作与翻译的基线。先验证每种题型的输入与评分契约，再接入新版导航。
