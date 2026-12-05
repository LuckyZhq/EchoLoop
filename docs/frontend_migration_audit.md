# EchoLoop 现代前端阶段验收（2026-12-05 更新）

## 实际检查
- 2026-12-05 状态：六业务路由（精听、阅读、词书、生词、句子、错句）与首页、搜索、五类设置、目标、复习、语音知识均已迁移；公共词典与标注已接入句子页。阅读详情与精听播放器仍保留旧版，默认入口未切换。
- 2026-12-05 收尾：句子/错句的计数、练习切换、评分分档、错词划线、跳转按钮与空态已对齐旧版；精听库补齐“粘贴链接”与 Ctrl+V 自动导入提示；设置补上 API 用量卡片，词书与学习设置的目标/复习入口改走 React 路由；`test_modern_dictionary.py`、`test_modern_study.py` 已纳入 Git 白名单。`npm run typecheck`、`npm run build` 通过；`pytest tests -q --continue-on-collection-errors --ignore=tests/test_start_modern.py` 为 664 passed、1 skipped、1 个既有收集错误（`tests/test_cet6.py`）。
- 历史记录（2026-12-04）：新版八个测试文件 20 passed，主 JS 698.29 kB；CDP `returnByValue` 序列化 DOM 节点与 fixture 签名问题已在后续修复。失败项现已通过，不再作为当前结论。
- 历史结论（2026-12-04）：App 仅有 home/settings 两种业务页面，资料库、生词本、目标、复习、阅读器和精听跳转旧版；已被 2026-12-05 的六业务路由与目标/复习/语音知识迁移取代，保留作审计轨迹。
- React 端已无 i18n.ts 或界面语言消费者，导航、搜索、设置均固定简体中文；外观与旧版共享 appearance/colorScheme，护眼配色仅作用于阅读器。
- Looseleaf 原生 UI 文件：button/card/dialog/paper/tape。表单使用原生控件与统一 `Notice`/`ConfirmDialog`；文件输入保留原生控件。
- Python `/modern/` 保留实验入口；`/api/ui-translations` 已移除，旧版 i18n 仅供旧页面暂留。未切换旧入口。
- 构建通过，主 JS 687.48 kB；业务页面按路由懒加载，Translation/Speech/DataSettings 已拆包，Vite 仅提示主包超过 500 kB。
- 失败项已关闭：`test_modern_appearance.py` 的 CDP 返回值与 fixture 签名问题已修复并通过；该测试及 `test_modern_dictionary.py`、`test_modern_study.py` 均已纳入 Git 白名单。
- 验证入口限定为 `tests/`；`tests/test_cet6.py` 仍因导入已删除的 `echoloop.graded` 收集失败，属既有问题。
- 未进行真实密钥/模型下载/音频/备份恢复/LAN 实机操作；不宣称全部设置完成。未人工验收完整页面视觉。工作区含未提交迁移文件，未提交/推送。

## 后续方案
### 0. 收口验收基线
修复 CDP 条件及真实键盘测试、fixture 签名与隔离；将 test_modern_appearance.py 纳入 Git；限定 pytest tests/，处理或明确记录已删除 graded 导入与 ref 示例收集问题。不弱化断言。重跑所有现代前端测试与相关回归。
### 1. 设置与公共契约
界面固定简体中文，不再投入 i18n/RTL；统一表单/确认弹窗，按需引入原生 Looseleaf 控件；保留共享浏览器偏好，区分全局配色与阅读护眼配色；在隔离环境实测模型、备份、LAN。路由已扩展为六业务页面加设置分组映射，继续兼容旧深链接与搜索结果。API 层补充 HTTP 错误状态、取消和非 JSON 响应处理，复用现有后端。以实测拆包，优先优化首屏而不是提高 Vite 阈值。
### 2. 资料库和词汇（已完成）
index.html/index.js -> 精听资料库（/api/library、现有导入任务/SSE/轮询）；reading.html/reading.js -> 阅读资料库（/api/classics 与已有文章接口）；wordbook/vocab/sentences/mistakes -> 生词与收藏管理，复用原数据契约。每个页面独立切换链接，详情尚未迁移时保留旧跳转。
### 3. 学习模块
goals/review/knowledge/speaking/writing 等，保持计划、测评、SRS 与语流音变后端，验证写操作与原记录兼容。
### 4. 阅读器与公共查词/标注（词典部分完成）
公共词典、词卡、按需 MDX、英英/双解、收藏与标为认识已迁移并接入句子页；下一步迁移 article.js 的分页/进度/语境分析，保持 Range/选区及历史标注兼容。MDX HTML 只能进 `sandbox=""` iframe，不注入主文档。
### 5. 精听播放器
保留媒体 DOM 生命周期、字幕同步、循环/暂停/听写/快捷键、标注与进度。对高频时间更新测性能，复用词典与标注。
### 6. 发布切换
完成全部业务覆盖、全量回归、视觉及真实场景验收、静态资源打包及许可，逐步切默认路由，保留回滚，最后清理旧实现。
