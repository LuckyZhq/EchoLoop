# EchoLoop 离线词典集成：udict 源码分析与迁移指南

> 面向 Codex 等开发 Agent 的技术交接文档。目标是消除对 udict 的重复全仓分析，直接定位可复用实现、必要修正和验收条件。本文不是 EchoLoop 的已完成实现。

## 0. 阅读方式、分析范围与版本

- 参考项目本地路径：`F:\开源项目\词典\udict`。
- 公开仓库：https://github.com/codefoxs/udict ，`main` 分支，分析日期 2026-12-01。
- 已核对公开源码：`package.json`（版本 1.0.13）、`package-lock.json`（js-mdict 7.0.0）、`plugin.json`、`preload.js`、`src/dict.js`、`src/cache.js`、`src/resolver.js`、`ui/index.html`、`ui/settings.js`、`ui/app.js`（重点查询、渲染、消息处理部分）。
- **限制**：Desktop Commander 返回本地设备 Offline，无法读取 F 盘或确认本地 Git HEAD。下述函数名、行号和行为来自公开源码，不是本地副本的运行测试结果。EchoLoop 的实际技术栈、现有接口、许可证及部署方式尚未确认。Agent 应先检查 EchoLoop 项目自身，再比对 udict 关键文件；若一致，不必重新分析 udict 全仓。
- 本文中的“现状”指已经阅读的 udict 实现；“建议”指 EchoLoop 应新增或调整的行为，不表示 udict 已经支持。

## 1. 目标与范围

在 EchoLoop 现有字幕划词查询中加入本地 MDX/MDD 词典。英英或英汉取决于用户导入的词典内容，而非解析器本身。保留现有查词入口、字幕播放状态、标注、收藏、生词管理以及在线查询能力（若已有）。不复制 udict 的独立应用 UI，不引入 uTools，不为词典功能强行改变 EchoLoop 的整体技术架构。

第一阶段：导入单个 MDX、精确查询、重启恢复、无结果提示、HTML 安全展示。第二阶段：MDD/CSS、发音、图片、词条跳转、多词典和索引缓存。第三阶段（按需）：词形还原、候选词、可选词典分类、性能优化。商业词库由用户合法取得并导入，不随 EchoLoop 分发。

## 2. 真实目录及源码定位

以下为已确认的相关文件，不是完整仓库目录树。

| 文件 | 关键入口（公开版本行号） | 职责与迁移建议 |
|---|---|---|
| `package.json` / `package-lock.json` | js-mdict `^7.0.0` / 锁定 7.0.0 | 确认依赖、版本和许可；不要无条件照搬 |
| `plugin.json` | `main: ui/index.html`、`preload: preload.js` | uTools 插件入口与选词触发规则；不迁移 |
| `src/dict.js` | `Dictionary` L42；`DictManager` L186 | 核心引擎封装，最高优先级参考；须修复安全、健壮性问题 |
| `src/cache.js` | `fingerprint` L15；`loadKeys` L25；`saveKeys` L34 | 磁盘词头索引缓存；可借鉴，改为 EchoLoop 的缓存目录 |
| `src/resolver.js` | `dataUri` L53；`inlineCss` L72；`inlineEntry` L83 | 资源定位及 HTML/CSS 改写；重做安全策略，不能直接复制渲染链 |
| `preload.js` | `ensure` L28；`window.udict` L48 | 依赖注入及 UI 桥接接口；替换 uTools 专用调用 |
| `ui/settings.js` | `loadConfig` L18；`saveDicts` L68；`addDict` L78；`scanDirectory` L94 | 导入、去重、排序、删除及缓存管理；参考行为，不照搬 DOM |
| `ui/app.js` | `doSuggest` L215；`doLookup` L244；`wrapHtml` L292；message 处理 L358 附近 | 查询与渲染、音频及跳转交互；参考流程，重新隔离渲染 |
| `ui/index.html` | `#q`、`#results`、`#dict-list`、`#settings-view` | 纯 DOM 应用外壳；不迁移 |

源码快捷链接：

- [dict.js](https://github.com/codefoxs/udict/blob/main/src/dict.js)
- [resolver.js](https://github.com/codefoxs/udict/blob/main/src/resolver.js)
- [cache.js](https://github.com/codefoxs/udict/blob/main/src/cache.js)
- [preload.js](https://github.com/codefoxs/udict/blob/main/preload.js)
- [settings.js](https://github.com/codefoxs/udict/blob/main/ui/settings.js)
- [app.js](https://github.com/codefoxs/udict/blob/main/ui/app.js)
- [package.json](https://github.com/codefoxs/udict/blob/main/package.json) / [package-lock.json](https://github.com/codefoxs/udict/blob/main/package-lock.json)

### 2.1 源码指纹（用于比对本地版本）

以下是 Git blob SHA，而非仓库 commit SHA。可使用 `git -C 'F:\开源项目\词典\udict' hash-object src/dict.js` 等命令核对；若 Windows 换行转换导致不同，可用 `git rev-parse HEAD:src/dict.js` 对比提交内 blob。未提交改动应单独检查。

| 文件 | Git blob SHA |
|---|---|
| `src/dict.js` | `9ebfeb8a5269214dc26859f799c9b19f74d57ae2` |
| `src/cache.js` | `9ec4b4ae83e0d1adc3b2b228c94e37253cd908bb` |
| `src/resolver.js` | `6c72af0a38bfe7c83ef6680976c05a9b66c79aa3` |
| `preload.js` | `074c11fda945faf9b49e08d8d40c92ddf55a0fee` |
| `ui/settings.js` | `43db935236a4af8e8587c9743a21922c0bbab9b7` |
| `ui/app.js` | `d1c7bf4edcd02362c4519115dfb8df26bf95ddf3` |
| `package.json` | `b5678a81429b44762930f352b1acfaf001e576dd` |
| `package-lock.json` | `352b467166cc1d85d7fec5f30c67556045065d1f` |

## 3. udict 的真实架构与调用链

```mermaid
flowchart TD
    U[查词界面 ui/app.js] --> P[window.udict / preload.js]
    S[设置 ui/settings.js] --> P
    P --> M[DictManager / src/dict.js]
    P --> ST[uTools dbStorage]
    P --> C[src/cache.js]
    M --> D[Dictionary 实例 / 每部词典一个]
    D --> MDX[js-mdict MDX]
    D --> MDD[js-mdict MDD 多卷]
    D --> C
    M --> R[src/resolver.js]
    R --> D
    R --> H[处理后的词条 HTML]
    H --> U
```

运行环境是 uTools 提供的页面和 Node.js preload。核心引擎以 CommonJS 编写，使用 Node 的 `fs`、`path`、`os`、`crypto`；没有单独 HTTP 服务，也没有把 MDX 转成 SQLite。`DictManager` 接收一个具有 `load()`、`save(cfg)` 的 storage 对象，这就是替换持久化实现的天然边界。

### 3.1 导入 / 注册

`ui/settings.js: scanDirectory(dir)` → `window.udict.scan(dir)` → Node `fs.readdirSync(dir, {withFileTypes:true})` → 返回 `{dir, files, mdxs}`。每个 file 记录 name/path/size/ext。只扫描当前目录普通文件，不递归；扩展名转小写；扫描页面展示前 200 个文件，但自动注册遍历所有找到的 MDX。`addDict()` 单项添加及自动注册均按路径字符串去重，名称来自 MDX 文件名去掉扩展名。

`saveDicts()` → `window.udict.saveConfig(dictionaries)` → `DictManager.saveConfig()` → storage.save → reload。原始配置结构为 `{"dictionaries":[{"name":"LDOCE","mdx":"D:/dicts/LDOCE.mdx"}]}`。拖拽改变数组顺序；Remove 仅删除配置项，不删除源文件。`reload()` 过滤路径不存在的项，并创建每部词典的 `Dictionary` 实例，清空 entry cache。

**没有现成的 enabled、language、defaultDictionaryId 字段，也没有目录递归、文件复制、内容级去重或完整导入校验。** 这些若需要应由 EchoLoop 按实际场景实现。不要把“文件已注册”等同于“文件已解析成功”。

### 3.2 加载 MDX 与 MDD

`Dictionary` 构造时保留 MDX 路径及其父目录，尝试读取词头缓存，尚不创建 MDX/MDD 对象。`ensureLoaded()` 通过 `_loading` Promise 共享一次初始化，调用 `new MDX(mdxPath)`，扫描同目录 MDD，分别调用 `new MDD(path)`。匹配规则是 MDD stem 等于 MDX stem，或以 `stem + '.'` 开头，例如 `LDOCE.mdd`、`LDOCE.1.mdd`；实际上并未限制后缀必须为数字，也未显式排序。关联资源文件可选。

`preload.js` 在 DOMContentLoaded 后调用 `prewarm()`，`DictManager.warmup()` 尝试加载所有已配置词典，每部词典失败会记录错误。因此虽然单个 Dictionary 支持延迟初始化，原应用实际上也有全量预热。`Promise.all` 不等于工作线程；同步构造、文件 I/O 及解压仍可能阻塞宿主。

### 3.3 精确查询 / 重定向

`ui/app.js: doLookup(word)` → `window.udict.lookup(word)` → `DictManager.lookup(word)` → 各 `Dictionary.lookup(word)` → `mdx.lookupAll(word)`。保留有 `definition` 的所有结果，而非仅取第一项。

若第一层查询未命中且已有词头索引，则遍历索引寻找忽略大小写的同名词头再调用 `lookupAll()`。处理以 `@@@LINK=` 开头的定义，递归查询目标词头；原实现以 depth > 5 返回空数组来限制循环。按词头和定义长度组合去重（可能误合并不同但等长的释义）。**没有通用英语词形还原算法**；词典自带变形词条或重定向可能覆盖一部分词形，但 `running → run` 等不保证有效。

`DictManager.lookup()` 并行调用各词典的 lookup，对每个结果调用 `inlineEntry(entry.definition,d)`，然后按配置顺序展平为 `Array<{dict: string, keyText: string, html: string}>`。原始定义主要是 HTML，不能假定可以直接拆成统一的音标、词性、例句等结构。任一字典 lookup 或 resolver 拒绝 Promise 时可能使整体查询失败。

### 3.4 前缀查询与词头缓存

`extractAllKeys(mdx)` 依次调用 `lookupPartialKeyBlockListByKeyInfoId(b)`，收集每个 `keyText`，直至空块或异常（硬上限 100000 块）。缓存内容是词头列表，不是整个 MDX 的解压数据或解析器索引。`cache.js` 默认目录为 `~/.udict-cache`，可由 `UDICT_CACHE_DIR` 环境变量覆盖。缓存文件名由绝对路径、文件大小、mtimeMs（取整）的 SHA-1 前 16 位生成，后缀 `.keys.txt`。每行一个词头。旧指纹文件不会自动清理。

`prefixFast()` 在内存的排序词头列表上调用 `prefixScan()`；当前实现是线性扫描，非二分搜索。无缓存时先加载 MDX，再调用 `mdx.prefix()`。`DictManager.prefix()` 按配置顺序聚合并去重，默认 20 条；`prefixSync()` 只利用现有缓存。`clearAll()` 清磁盘目录的文件，不会自动释放现有实例内存。第一版划词精确查询可以先不提取所有词头，避免不必要的启动负担。

### 3.5 资源提取与 HTML 处理

`Dictionary.getResource(resKey)` 依次尝试各卷 `mdd.locate(resKey)`；命中时把其 `definition` 视作 Base64 并转 Buffer。未命中再尝试从 MDX 同目录的外部资源文件读取。`getResourceB64()` 是返回 Base64 的对应快速路径。`DictManager.getResourceDataUri(dictName,resKey)` 查找对应词典，返回根据后缀生成的 MIME data URI。原实现找不到名称会退回第一部词典；EchoLoop 应禁止这种跨词典误回退。

`src/resolver.js` 的 `inlineEntry()` 依次处理：

1. 将 `sound://`、`entry://` 链接改写成带 data 属性的点击入口。
2. 将本地 stylesheet 链接读成内联 CSS；CSS 中 `url(...)` 引用的资源转换为 data URI；`stripDarkMedia()` 删除 dark media 规则（这是 udict 的主题策略，EchoLoop 无须复制）。
3. 处理内联 style 标签，将外部本地 JS 读为内联 script（**禁止照搬**）。
4. 将 `file://` 以及部分 `src/href/data-src/poster` 引用映射为 data URI，处理部分 style 属性 URL。

该模块采用正则替换，并保留若干外部/特殊协议的引用；它是兼容性资源改写器，**不是 HTML 清洗器或安全沙箱**。MIME 表包含常见图片、字体、音频；`.spx` 被标为 `audio/ogg` 不代表已做 Speex 转码，实际能否播放取决于运行环境。

### 3.6 渲染 / 音频 / 词条链接

`ui/app.js: doLookup()` 将各结果按词典分组包装进一个 iframe `srcdoc`。`wrapHtml()` 注入主题、字号、样式和应用自身的消息脚本；iframe 内捕获 `data-udict-sound`、`data-udict-entry` 点击，用 postMessage 通知外层。外层接到 sound 后调用 `window.udict.getSound(dict,key)` 并通过 `new Audio(uri).play()` 播放；entry 消息重新触发 doLookup；侧栏点击通过消息滚动到对应段落。

**重大迁移限制：** 原 iframe 的 sandbox 包含 `allow-scripts allow-same-origin allow-popups`，且词典本身的脚本可能被内联；消息以 `*` 发送，接收侧未检查来源。不能认为 iframe 已实现安全隔离，也不能直接复用 `wrapHtml()`。此外把多部词典放在一个 iframe 中，词典样式仍可能互相影响。

## 4. 可复用 API 清单（udict 现状）

| 原接口 / 方法 | 作用 | EchoLoop 迁移方式 |
|---|---|---|
| `new DictManager(storage)` | 统一词典实例管理 | 参考依赖注入，复用现有设置存储 |
| `saveConfig(dictionaries)` / `getConfig()` / `status()` | 配置持久化及状态 | 使用稳定 ID；状态区分已注册、加载中、成功、失败 |
| `warmup()` | 预加载所有词典 | 可选，不在播放主线程无条件全量预热 |
| `Dictionary.ensureLoaded()` | 初始化解析器及资源 | 保留单次加载合并；失败后允许重试 |
| `Dictionary.lookup(word, depth=0)` | 多条精确结果及重定向 | 保留核心；加循环检测与可靠去重 |
| `DictManager.lookup(word)` | 多词典查询及 HTML 处理 | 复用聚合思路；单词典失败隔离、支持指定词典 |
| `prefix()` / `prefixSync()` | 前缀建议 | 按需迁移，非首版必需 |
| `getResource()` / `getResourceB64()` | MDD 与外置资源读取 | 强制路径边界、大小限制、确定的资源所属词典 |
| `getResourceDataUri()` | 数据 URI | 按目标架构决定 data URI 或受控 blob/本地资源协议 |
| `inlineEntry()` / `mimeOf()` | 资源引用改写、MIME | MIME 可借鉴；重做安全 HTML/CSS 处理 |
| `cache.loadKeys()` / `saveKeys()` | 词头持久化 | 使用现有缓存路径，按需实现 |
| `window.udict.scan(dir)` | 目录扫描 | 由本地可信文件选择/访问层替代 |
| `window.udict.getSound(dictName,key)` | 获取音频 | 以字典 ID 及受控资源键为参数 |
| `window.udict.pickDirectory()`、`onEnter()`、`exit()`、`getPref()`、`setPref()` | uTools 宿主桥接 | 不直接使用，替换成 EchoLoop 既有机制 |
| `saveFile()` / `readFile()` | CSV 生词本导入导出 | 不属于本任务，保留 EchoLoop 现有功能 |

## 5. EchoLoop 集成建议（接口示意，非现有代码）

先定位现有选词入口、词典查询服务、弹窗、设置存储、收藏接口；只新增本地 MDX provider 和必要的管理及渲染逻辑。若项目已有 provider 抽象、IPC 或文件访问机制，优先沿用。不要仅为了下述示意而创建一套新框架。

```ts
// 建议模型：按现有项目惯例调整名称及类型。
interface LocalDictionaryConfig {
  id: string;
  name: string;
  mdxPath: string; // 浏览器架构可换为受控文件引用/句柄
  enabled: boolean;
  language?: 'en-en' | 'en-zh' | 'other';
}
interface LocalDictionaryEntry {
  dictionaryId: string;
  dictionaryName: string;
  keyText: string;
  html: string; // 不可信的词条内容；必须经安全渲染层处理
}
interface LocalDictionaryProvider {
  lookup(word: string, dictionaryId?: string): Promise<LocalDictionaryEntry[]>;
  // 具体资源返回形式按环境决定，不将任意本机路径暴露给页面。
  getResource(dictionaryId: string, key: string): Promise<Blob | null>;
}
```

查询顺序：先保留原选中文本（包含大小写与短语空格），去掉首尾空白后精确查询；未命中再尝试受控大小写、标点规范化及可选词形候选。短语作为整体查，不把短语拆词作为默认策略。若存在多个候选原形，不无声选取不相关的第一个。以独立状态处理正在加载、无词典、无结果、词库损坏、权限丢失等。默认仅查当前选择的词典；需要时再切换或联合查询，避免反复渲染大型词库。快速连续划词使用 request token / cancellation 防止旧查询覆盖新结果。

架构适配（必须先确认 EchoLoop 实际环境）：

- Node/Electron：可以使用兼容版本的 js-mdict，解析放在可信主进程或现有本地服务/worker 中；renderer 仅访问受限桥接 API，不能直接暴露 fs。
- 已有 Python/Rust 等本地后端：不为复用 JS 文件而引入整套 Node 服务；先评估现有运行时可用的解析方式，保留同样的业务契约。
- 纯浏览器：udict 的 Node `fs` 和路径模型不能直接移植。需要确认浏览器兼容的 MDict 解析能力、File/Blob 分段读取、持久化文件访问（如受支持的文件句柄或 OPFS），或明确采用应用已有的本地端方案。不要无理由迁移成 Electron。必要时先做解析器 PoC 再确定方案。

## 6. 源码审查发现：不能直接复用的实现

| 问题（源码依据） | 集成时的处理原则 |
|---|---|
| `getResource*()` 将资源键拼接到 baseDir，未校验解析后路径是否越界 | 只读用户批准的词典目录，拒绝绝对路径、盘符、UNC、路径遍历及越界 symlink/junction；对 canonical/real path 校验；仅允许预期资源类型 |
| `inlineEntry()` 注入词典 JS，且保留某些远程链接 | 移除第三方 script、事件属性、危险 URL、远程引用、外部 CSS 导入；通过经验证的 HTML/CSS 安全策略实施，不用简单正则充当 sanitizer |
| iframe 同源+脚本+弹窗，消息来源无验证 | 独立隔离文档/受限 iframe，禁用第三方脚本及弹窗；若桥接确需脚本，只允许应用自己控制的脚本，使用严格 CSP；校验消息来源窗口、类型、字段、当前词典和请求上下文 |
| `DictManager` 按名称查资源，找不到就用第一部词典 | 使用稳定唯一 ID；未找到就返回失败，不能跨词典尝试本机资源 |
| `this.mdx` 在 MDD 初始化之前赋值，`_loading` 失败后不重置 | 初始化在局部变量完成后再提交状态，正确回收失败状态并允许重试；单个 MDD 故障按策略降级 |
| `Promise.all` 查询中一个失败可能使全部失败 | 每词典隔离错误，保留其他词典结果；清楚标识失败项 |
| `keyText + definition.length` 作为去重签名，entry cache 也用名称与长度 | 用词典 ID、实际记录标识/内容哈希；避免等长定义冲突、同名词典冲突 |
| 资源缓存最大 200、CSS 最大 64、词条最大 200，主要按条数限制 | 按字节量限制资源、HTML、解压输出及并发；释放 blob URL；源文件更新或删除时失效 |
| `lruSet()` 写入更新顺序，但部分资源读取不更新访问顺序；缓存 Promise 可能长期保留失败 | 如需真正 LRU，命中时刷新；失败项应可重试。不要过度缓存 |
| `prefixScan()` 全表线性扫描；初始化提取全部词头 | 划词精确查询先不建全量索引；前缀高频需求再做排序二分、规范化索引或 worker |
| `doLookup()` / `doSuggest()` 无明显请求序号检查 | 加最新请求保护，避免异步结果错位；播放界面不因查询异常中断 |
| `clearAll()` 删除缓存目录中的所有直接文件 | 使用 EchoLoop 专属缓存目录、仅删除已知缓存文件，清理后同步失效内存缓存 |
| 未验证格式版本、加密词典、特殊音频、多种 HTML 变体 | 明确兼容范围，使用合法测试词库验证，不承诺全格式兼容 |

以上是静态阅读得到的风险，不是已经复现的漏洞或性能测试结果。若采用其他解析库，可按同一原则适配而非逐条复制修复。

## 7. 许可证及依赖选择

公开 README 声明 MIT；`package.json` 声明 ISC，两处不一致。锁文件明确 js-mdict 7.0.0 为 AGPL-3.0。直接复用 udict 代码前需要核对本地 LICENSE、上游许可声明与 EchoLoop 自身许可；引用 README 不能消除依赖的许可义务。不能直接把 js-mdict 7.0.0 当成 MIT。若需要宽松许可证，可评估具有明确兼容许可的历史版本或其他解析器，但必须重新核实 API、兼容性及漏洞情况（不能假定历史版本与 7.0.0 一致）。本文不建议未经核查直接固定依赖版本，也不提供法律意见。任何正式分发都不应打包未经授权的商业词典。

## 8. 分阶段开发与验收

### P0：最小可行闭环

- 确认 EchoLoop 运行时、文件访问、现有查询接口和许可证，选解析器并完成合法小型词库的 PoC。
- 在设置中提供导入 MDX、显示名称、状态和移除配置；重启后恢复。
- 现有字幕划词触发离线查询，保留已有在线模式（如果有）；返回多条释义并安全展示。
- 不联网，不新增独立服务，不做全量词头索引，不迁移 uTools 生词本。

### P1：完整常用资源

- 支持同名 MDD 与多卷 MDD 自动发现，确定资源查找顺序；支持安全的本地 CSS、图片、字体及常见发音。
- 词条重定向与内部跳转；移除或替换不支持的 JS 交互（例如由应用自身提供展开/折叠）。
- 多词典启用、排序、默认词典、单词典查询失败隔离；每部词典样式隔离。

### P2：学习体验（按需要）

- 前缀候选、可选词头缓存、词形候选、双语/英英分类、二次查词；与现有收藏和字幕上下文联动。
- 观察真实加载时间、查询延迟、内存占用，再优化；不要在未测试前给出固定性能保证。

### 验收清单

| 场景 | 通过标准 |
|---|---|
| 断网查词 | 导入后禁用网络仍可正常查询；不产生词典相关外部请求 |
| 精确词 / 短语 / 多释义 | 结果与测试词库一致，不丢弃重复词头的不同释义；查无结果有明确提示 |
| 词条重定向 / 循环 | 正常跳转可用，循环或过深链接受控终止 |
| 多卷 MDD / CSS | 资源来自正确词典，缺少资源时正常降级；图片、发音、字体按支持范围展示 |
| 重启 / 移除 / 文件移动 | 恢复有效配置；移除只移除注册信息；丢失文件提示重新定位 |
| 多词典同名 / 同长度定义 | 不误用资源、不错误去重；某部损坏不影响其他结果 |
| 安全测试 | 含脚本、事件属性、远程资源、恶意 URL、越界路径及伪造消息的测试词条不能执行或访问未授权资源 |
| 异步 / 性能 | 连续选词显示最新结果；大型词典加载不明显冻结精听交互；缓存有上限 |
| 现有功能回归 | 英汉/在线查词、播放、标注、收藏和学习记录的既有行为不被破坏 |

## 9. 给开发 Agent 的执行指令

> 阅读本文后先检查 EchoLoop 本身的源码和运行环境，再核对本地 udict 关键文件的版本及许可。除非指纹不一致或有明确疑问，无须重新逐个分析 udict 全仓文件。优先查看 `src/dict.js`、`src/resolver.js`、`src/cache.js` 和 `preload.js` 的上述入口；仅在实现对应交互时查看 `ui/settings.js` 与 `ui/app.js`。区分可以直接使用的解析器 API、可借鉴的业务逻辑以及必须重写的安全边界。按照 P0 → P1 → P2 的顺序实施，不复制 udict 界面、生词本及 uTools 依赖。不强行改变 EchoLoop 现有架构，不引入无关功能。先输出简短的技术选型、修改文件清单、风险及测试方案，随后完成最小闭环并运行测试。

