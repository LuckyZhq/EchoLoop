# EchoLoop 下一阶段迁移实施计划（2026-12-04）

## 目标和范围
个人使用，React 界面固定简体中文，取消界面国际化需求。保留英语学习正文、英汉翻译、英英/双解朗文、ASR/TTS、音标和口音。翻译目标语言与界面语言区分，默认中文，沿用现有翻译数据契约，不擅自覆盖既有设置。旧版 i18n 及语言 API 在旧页面仍依赖时保留，待最终切换再清理；仅在确认无消费者后移除新增的 /api/ui-translations。停止 RTL 与多语言测试投入，按新契约调整测试但不掩盖其他失败。
本阶段从 home/settings/search 扩展到精听资料库、阅读资料库、词书/生词、收藏句子、错句本；阅读详情已随后迁到 `#/reader/<id>`，旧 `/reading/<id>` 保留回退。播放器仍保留旧路由；不切换默认入口，不删除旧前端。

## A. 基线收尾（先做）
- 2026-12-04 实际验收 90 passed、1 failed；主 JS 698.29 kB（gzip 346.37 kB）。
- test_modern_appearance.py: CDP wait 返回 DOM 节点导致 returnByValue 序列化失败；布尔化后键盘焦点断言仍失败。使用真实 Tab 验证，不弱化断言。修复 test_modern_frontend.py live_modern fixture 的 goals.today 签名与返回 quota、隔离数据。将遗漏的 appearance 测试纳入 .gitignore 白名单。
- 以 tests/ 为项目测试范围，不收集 ref/；独立处理旧 test_cet6.py 的 graded 导入失效，不顺手删测试。
- 清理 React i18n.ts 及 App/HomePage/GlobalSearch 的 locale、t、rtl 消费者；Preferences 中移除界面语言选择与相关监听，保留翻译配置。先确认后端字段语义再改。中文界面、数据加载失败、搜索、主题和设置交互继续测试。
- 保持 appearance、colorScheme、readingFont、eyeCarePalette 共享语义，不将阅读护眼配色改成全局主题。

## B. 最小公共契约
- App.tsx 的 route() 目前只识别 home/settings。扩展集中式 hash 路由和链接映射：#/listening、#/reading、#/wordbook、#/vocab、#/sentences、#/mistakes；保留 #/settings/*。按模块完成情况切换，不将旧详情 URL 错误映射到未实现路由。支持回退/前进、刷新、query、旧 #sN 与 ?t= 深链。
- api.ts 保留现有 api/post/legacyUrl，按需求扩展 DELETE、raw upload、AbortSignal、HTTP 状态与非 JSON 错误。SSE 复用旧协议，抽取最小 useJobProgress，先检查实际 common.js 及 job 相关模块；断线回退轮询，卸载释放资源，终态只刷新一次，不重复提交任务。
- 从现有 Looseleaf Button/Card/Dialog/Paper/Tape 按需引入 Input/Select/Checkbox 等，统一反馈、危险操作确认；不强制所有原生控件改写，不引入 Redux。分析构建产物，新增业务页 lazy 加载，保留 Ink 上游来源与授权。

## C. 精听资料库
旧 index.html + js/pages/index.js。GET /api/library，POST /api/import {url,quality,overwrite}，POST /api/video/{id}/retranslate，DELETE /api/video/{id}，以及现有 job SSE/轮询协议。保留导入画质、翻译引擎/模型选择、重复导入确认、进度、失败重试、删除、继续学习与旧 /player/{id}?t= 深链。测试真实 handler + 隔离模拟任务，不下载真实用户材料。
建议 ListeningLibraryPage、ImportPanel、MediaList、JobProgress（按实际规模拆分）。

## D. 阅读资料库（复杂，拆三次交付）
旧 reading.html + js/pages/reading.js。
D1：外刊 /api/periodicals、POST /api/periodicals/sync；自定义文章 GET/POST /api/reading、DELETE /api/reading/{id}；保留 tab、状态、解析进度、导入、删除与旧详情跳转。
D2：GET /api/classics?summary=1，/api/classics/{id}/progress 与 /chapters，POST /api/classics/open；懒加载目录、阅读进度、继续读、章节分页、书架排序；原始 EPUB POST /api/classics/import?filename=...&overwrite=1，保留重复导入与可删除 removable 语义。
D3：结构编辑 /api/classics/{id}/structure、元数据 refresh/search/apply、删除及已有异常恢复逻辑。保持旧版 EPUB revision 和 manifest 机制，不在前端重做书籍解析；全部子功能完成前不宣布阅读资料库迁移完毕。

## E. 词汇与收藏
E1 词书：GET/POST /api/wordbook、POST /api/known；当前词书、取消词书、配额、自动跳过、即将学习词、发音、开始复习；目标与复习仍跳旧版。
E2 生词：GET /api/vocab、POST /api/known、DELETE /api/vocab/{word}；状态/来源/文章过滤、SRS 标签、词形及词义、发音、原声片段、原文/原视频时间跳转、来源已删除提示、删除确认。不要在前端重写 SRS。复用现有释义格式化及播放机制；共享一个音频实例，清理事件和过期回调。
E3 收藏句子：GET /api/sentences、DELETE /api/sentences/{id}、POST /api/sentence/analyze；保留筛选、原声、原文、复制、Markdown 导出、回译练习、语境分析和分析缓存。
E4 错句本：GET /api/mistakes、POST /api/dictation/{videoId}；按来源分组、原声、速度、听写、评分、历史和回跳。复用旧评分逻辑与数据契约，不提前迁移完整播放器。

## 验收
每个模块先列旧功能清单，再实现、测试、接通新版路由，已迁移模块不回退旧列表，未迁移详情保留旧入口。正常、空、加载、异常、重复提交、刷新/返回、深链、危险操作、窄屏/主题/键盘均覆盖。测试数据隔离，不操作真实学习资料/密钥/备份/模型。
已有测试：test_video_import_upgrade.py、test_job_stream_frontend.py、test_streams.py、test_reading_library.py、test_reading_nav_upgrades.py、test_classics_web.py、test_epub_pipeline.py、test_wordbook.py、test_vocab_sources_and_meanings.py、test_sentences_upgrade.py、test_review.py、test_search.py、test_module_pages.py。新增各 React 业务浏览器测试，并确保 Git 不忽略。
每批 npm run typecheck、npm run build、pytest 相关测试及 git diff --check；最终 pytest tests -q --continue-on-collection-errors，已知错误单独报告。真实外部服务、模型、备份恢复/LAN 仍列待实机验证，不因迁移列表而宣称设置完全验收。
完成定义：6 个新业务路由均真实 API 驱动，完整保留旧页面已有行为；无虚假数据或仅跳转旧列表；旧播放器/阅读详情/目标/复习跳转有效；构建、浏览器测试及回归通过或明确有阻塞；更新迁移表和共享记忆。目标/复习/语音知识、公共词典与阅读器已完成本轮接入，下一阶段集中迁移播放器并补齐阅读器实机验收。
