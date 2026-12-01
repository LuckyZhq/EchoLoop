# EchoLoop：经典原著元信息与 API 健康检查实施计划

> 状态：待确认，尚未实施
> 项目：F:\Code\EchoLoop
> 原则：增量修改、复用现有架构、不覆盖工作区已有改动

## 1. 目标与范围

本次只实现两项功能：

1. 在经典原著书架及文章精读页面展示少量可信的书籍元信息。
2. 在设置页支持手动和自动检查 Open Library、Google Books、Gutendex 三个元数据 API 的连通状态。

不实现在线书店、整库批量下载、AI 生成简介、复杂元数据编辑器或常驻监控后台；不改变现有文章精读、翻译、句子解析、收藏和阅读进度行为。

## 2. 项目现状与实施约束

已检查的项目结构和代码：

- Python 3.12+、uv、标准库 ThreadingHTTPServer。
- 前端为原生 HTML/CSS/JavaScript，没有必要引入新的前端框架。
- src/echoloop/epub_parser.py：已解析 EPUB 的书名、作者、语言、简介、封面和章节；尚需补充出版社、出版日期、ISBN、译者等字段。
- src/echoloop/book_importer.py：导入 EPUB，生成书籍 ID、manifest、章节文件；使用原子 JSON 写入。导入完成后不保留临时上传 EPUB，因此后续补充信息应写回 manifest。
- src/echoloop/classics.py：汇总内置及导入的经典书籍、章节和阅读进度；书籍列表会保留大部分原始书籍字段。
- src/echoloop/server.py：HTTP 路由及 JSON API；文章读取入口为 /api/reading/{id}。
- src/echoloop/static/reading.html：经典书架页面。
- src/echoloop/static/article.html：文章精读页面，已有文章元信息展示逻辑。
- src/echoloop/static/settings.html：设置页，服务相关设置归入现有 services 分组。
- src/echoloop/static/app.css：全局样式。
- src/echoloop/network.py：局域网手机访问相关（`lan` 开关、二维码、Cookie 校验等），并非外网 HTTP 请求封装；项目对外请求（如 `translate.py`）直接使用 Python 标准库 `urllib.request`。
- 已存在 tests/test_epub_pipeline.py、tests/test_classics_web.py 等测试。

重要约束：

- 上次只读审查时，Git 工作区有 13 个文件存在未提交修改，其中包含本次可能涉及的页面、样式和 Python 模块。实施前必须重新检查 git status 和目标文件的 git diff，只做局部增量修改，绝不 reset、checkout 或覆盖用户改动。
- 当时当前分支为 main，HEAD 为 8c37f17；实施时应重新确认，不能假定仍相同。
- 当前 .gitignore 忽略 tests/。新增测试可能不会出现在普通 Git 变更列表中；是否调整忽略规则应单独确认，不应顺手改变项目约定。
- 本计划不授权立即编码；需用户确认后再实施。

## 3. 三个 API：完整地址、查询参数与字段

### 3.1 Open Library（主数据源）

Base URL：

~~~text
https://openlibrary.org
~~~

书目搜索：

~~~http
GET https://openlibrary.org/search.json
~~~

按书名和作者查询的示例：

~~~text
https://openlibrary.org/search.json?title=Pride%20and%20Prejudice&author=Jane%20Austen&fields=key,title,author_name,first_publish_year,language,publisher,isbn,edition_key,cover_i&limit=5
~~~

已知 ISBN 时优先使用 ISBN 精确查询：

~~~text
https://openlibrary.org/search.json?isbn=9780141439518&fields=key,title,author_name,first_publish_year,language,publisher,isbn,edition_key,cover_i&limit=5
~~~

可选的进一步查询：

- Work 详情：https://openlibrary.org/works/{work_id}.json
- Edition 详情：https://openlibrary.org/books/{edition_id}.json
- Author 详情：https://openlibrary.org/authors/{author_id}.json
- 封面：https://covers.openlibrary.org/b/id/{cover_i}-M.jpg?default=false

重点字段：

- key：作品记录标识。
- title：作品标题。
- author_name：作者。
- first_publish_year：作品首次出版年份。
- language：记录关联的语言，需结合 Work / Edition 语义判断，不能直接当作当前 EPUB 的文本语言。
- publisher、isbn、edition_key：版本线索。
- cover_i：封面 ID。

官方文档：

- Search API：https://openlibrary.org/dev/docs/api/search
- API 总览：https://openlibrary.org/developers/api
- Covers API：https://openlibrary.org/dev/docs/api/covers

### 3.2 Google Books API（备用数据源 1）

Base URL：

~~~text
https://www.googleapis.com/books/v1
~~~

书籍搜索：

~~~http
GET https://www.googleapis.com/books/v1/volumes
~~~

按书名和作者查询的示例：

~~~text
https://www.googleapis.com/books/v1/volumes?q=intitle:Pride%20and%20Prejudice+inauthor:Austen&maxResults=5&printType=books
~~~

已知 ISBN 时：

~~~text
https://www.googleapis.com/books/v1/volumes?q=isbn:9780141439518&maxResults=5
~~~

具体版本详情：

~~~text
https://www.googleapis.com/books/v1/volumes/{volumeId}
~~~

重点字段：

- volumeInfo.title
- volumeInfo.authors
- volumeInfo.publisher
- volumeInfo.publishedDate
- volumeInfo.industryIdentifiers
- volumeInfo.language
- volumeInfo.description
- volumeInfo.imageLinks.thumbnail / smallThumbnail
- volumeInfo.categories

注意：Google Books 的 publishedDate 是该 Volume / 版本的出版日期，不等于原著首次出版年份。不得将它写入 firstPublishedYear。

基础公开书籍搜索不要求用户配置 API Key；本次不增加 Key 配置项。

无 Key 公开接口在共享网络 / 代理环境下较易触发 `429 Too Many Requests`。遇到 HTTP 429 时直接标记为 `rate_limited` 并进入重试冷却，不立即重试（见 7.1、8.2）。

官方文档：

- Volumes API：https://developers.google.com/books/docs/v1/reference/volumes
- API 使用说明：https://developers.google.com/books/docs/v1/using

### 3.3 Gutendex（备用数据源 2）

Base URL：

~~~text
https://gutendex.com
~~~

书籍搜索：

~~~http
GET https://gutendex.com/books/
~~~

按书名搜索的示例：

~~~text
https://gutendex.com/books/?search=Pride%20and%20Prejudice
~~~

按语言过滤的示例：

~~~text
https://gutendex.com/books/?languages=en
~~~

单本书详情：

~~~text
https://gutendex.com/books/{book_id}/
~~~

重点字段：

- results[].id
- results[].title
- results[].authors
- results[].translators
- results[].languages
- results[].subjects
- results[].bookshelves
- results[].formats
- results[].download_count

formats 中可能包含 EPUB、HTML、TXT 等资源 URL；仅将它们作为来源信息，不在本次自动下载或导入。

Gutendex 主要覆盖 Project Gutenberg 馆藏，不是通用全球书目数据库。某本书未查到不代表该书不存在。

官方文档：https://gutendex.com/

## 4. 元数据字段与来源优先级

### 4.1 第一版展示字段

经典书籍详情 / 书架展示尽量保持紧凑：

| 字段 | 用途 | 主要来源 |
|---|---|---|
| 书名 | 必须 | EPUB 本地元数据 |
| 作者 | 必须 | EPUB 本地元数据 |
| 首次出版年份 | 推荐 | Open Library first_publish_year |
| 原著语言 | 有可靠来源才显示 | Open Library Work 等 |
| 当前文本语言 | 推荐 | EPUB dc:language |
| 译者 | 有记录才显示 | EPUB contributor / Gutendex |
| 简介 | 沿用现有能力 | EPUB / Google Books |
| 封面 | 沿用现有能力 | EPUB 优先，外部封面作为可选补充 |

第一版不在阅读界面展示出版社、ISBN、下载次数、主题分类；这些字段可在内部保存，以便以后扩展。

必须区分：

- 原著语言：作品最初创作时使用的语言。
- 当前文本语言：用户导入的这份电子书所使用的语言。
- 版本出版日期：某个译本 / 版本的出版日期。
- 原著首次出版年份：作品首次公开出版的年份。

缺失或无法确认的字段保持为空，不猜测、不伪造。

### 4.2 字段来源优先级

| 字段 | 优先来源 | 备用来源 / 规则 |
|---|---|---|
| 当前书名、作者 | EPUB | Open Library |
| 当前文本语言 | EPUB dc:language | Google Books，仅作交叉参考 |
| 首次出版年份 | Open Library first_publish_year | 无可靠结果则留空 |
| 原著语言 | 明确的 Work 级记录 | 无法确认则留空 |
| 译者 | EPUB contributor 角色 | Gutendex translators |
| 出版社、版本出版日期、ISBN | EPUB / Google Books Edition | Open Library Edition |
| 简介、封面 | EPUB | Google Books / Open Library |

采用字段级补充，不采用“第一个 API 返回结果覆盖整本书”的做法。每个外部字段都应记录来源和匹配依据。

## 5. 书籍匹配规则

匹配顺序：

1. ISBN 精确匹配（若本地 EPUB 提供 ISBN）。
2. 规范化书名 + 作者匹配。
3. 使用当前文本语言、出版年份、出版社等辅助判断。
4. 结果存在多个候选或译本不明确时，不自动合并，保留本地元数据并标记待确认。

不得仅凭相同书名合并数据。

作品层（Work）和版本层（Edition / Volume）分开处理：

- Work：原著标题、原作者、首次出版年份、原著语言。
- Edition：译者、出版社、ISBN、版本出版日期、当前文本语言。

Google Books 的版本日期不能覆盖 Work 首次出版年份；Gutendex 的译者信息也必须确认对应的文本语言和版本。

## 6. EPUB 元数据解析与持久化

### 6.1 EPUB 解析扩展

修改 src/echoloop/epub_parser.py，在现有解析基础上补充：

- dc:publisher
- dc:date
- dc:identifier（优先识别 ISBN）
- dc:contributor 及其 EPUB 角色信息（识别 translator / trl）
- 必要时保留原始 metadata 中的扩展属性，避免丢失版本信息。

保留现有解析返回字段及语义，不能改变现有 title、author、language、description、cover、chapters 的行为。

### 6.2 manifest 扩展

在 book_importer.py 现有 manifest 中增加独立 metadata 对象，例如：

~~~json
{
  "metadata": {
    "publisher": "",
    "editionDate": "",
    "isbn": "",
    "firstPublishedYear": null,
    "originalLanguage": "",
    "translator": "",
    "subjects": [],
    "fieldSources": {},
    "status": "pending",
    "checkedAt": null
  }
}
~~~

现有顶层 title、author、language、description、cover 等字段继续保留，不做破坏性迁移。

旧 manifest 缺少 metadata 时按空对象处理。写入仍复用 book_importer._json_write() 的原子写入机制。

## 7. 元数据 Provider 与补充流程

新增模块：

src/echoloop/book_catalog.py

职责：

- 封装三个 API 的请求地址和参数。
- 解析、规范化三种 API 的返回结构。
- 对候选书目进行匹配和置信度判断。
- 按字段优先级补充缺失元数据。
- 记录字段来源、检查时间和失败状态。
- 执行三个 API 的健康检查。

在 `src/echoloop/book_catalog.py` 中直接基于 Python 标准库 `urllib.request` 实现轻量 HTTP 请求辅助函数（统一处理连接/读取超时、自定义 `User-Agent`、HTTP/TLS/JSON 异常），不引入新的第三方依赖，也不耦合 `network.py`。

建议内部拆分为三个清晰的 Provider 方法：

- search_open_library(...)
- search_google_books(...)
- search_gutendex(...)

统一入口根据已有本地字段决定需要查询哪些来源；不得为了补齐一个字段而无条件请求所有 API。

### 7.1 请求与缓存

- 设置明确的连接 / 读取超时。
- 处理超时、DNS、TLS、HTTP 错误和 JSON 解析错误。
- Open Library 请求遵守官方速率限制；使用缓存、去重和串行节流，设置明确的产品 User-Agent。
- 对 Google Books 和 Gutendex 也实施缓存及请求去重。
- 成功结果写入 manifest，打开文章时不重复请求。
- 失败结果记录时间和错误类型，设置重试冷却，避免 API 故障时反复请求。
- HTTP 429（`rate_limited`）：无论来自健康检查还是后台元数据补充，均直接标记为 `rate_limited` 并进入重试冷却，不立即重试。
- 同一本书同一时刻只允许一个元数据补充任务，避免并发覆盖 manifest。

### 7.2 触发时机

- 新 EPUB 导入完成后：后台补充缺失字段。
- 已有经典书籍：`GET /api/classics` 在触发后台补充时必须完全异步投递，立即返回当前本地数据，不得阻塞书架响应。对每本书维护内存级去重（进行中不重复投递）和失败冷却时间，仅对尚未尝试且缺少关键字段的书籍投递，防止连续刷新书架页面反复发起外网请求。
- 阅读页面：只读取本地 manifest / 已缓存数据，不等待外部 API。

外部服务全部不可用时，导入、书架和阅读仍必须正常工作。

## 8. API 健康检查

### 8.1 实际检查地址

健康检查调用真实 JSON 查询接口，不使用 ping 或首页状态代替。

Open Library：

~~~text
https://openlibrary.org/search.json?title=the&fields=key,title&limit=1
~~~

Google Books：

~~~text
https://www.googleapis.com/books/v1/volumes?q=intitle:the&maxResults=1
~~~

Gutendex：

~~~text
https://gutendex.com/books/?search=the
~~~

三个检查独立并发执行；单个服务失败不能阻止其他服务返回结果。

### 8.2 状态定义

- available：HTTP 成功且 JSON 结构符合预期。
- slow：请求成功但超过设定的慢响应阈值。
- rate_limited：HTTP 429。直接标记并进入冷却，不立即重试（健康检查与后台补充一致）。
- unavailable：超时、网络连接失败或 HTTP 5xx。
- invalid_response：响应不是有效 JSON，或缺少预期结构。
- http_error：其他非成功 HTTP 状态，保留状态码。

每个服务至少返回：

~~~json
{
  "provider": "open_library",
  "status": "available",
  "httpStatus": 200,
  "elapsedMs": 180,
  "checkedAt": "ISO-8601 timestamp",
  "message": ""
}
~~~

不在响应中暴露代理凭据、环境变量、内部文件路径或敏感配置。

### 8.3 后端接口

在 src/echoloop/server.py 增加只读接口：

~~~http
GET /api/metadata-services/health
~~~

该接口在后端并发检查三个外部服务并统一返回结果。它只执行状态检测，不修改书籍 manifest。

将 `GET /api/metadata-services/health` 加入 `server.py` 的 `LOCAL_ONLY` 列表，仅允许本机访问、禁止局域网手机端调用，与设置页其他接口保持一致的安全边界。

设置页手动检查和自动检查都调用此接口。检查接口本身不得阻塞应用启动。

## 9. 设置页面：手动与自动检查

修改：

- src/echoloop/static/settings.html
- src/echoloop/static/app.css

在现有设置的 services 分组中新增「图书元数据服务」区块，不创建新的设置分组。

每个 API 显示：

- 服务名称及主 / 备用标识。
- 状态。
- 响应时间。
- 最近检查时间。
- 失败原因或 HTTP 状态码。

增加：

- 「立即检查全部」按钮。
- 「自动检查」开关。

自动检查策略：

- 默认开启。
- 进入设置页时，如果上次检查距今超过 5 分钟，执行一次检查。
- 设置页保持打开时，每 30 分钟检查一次。
- 页面隐藏时暂停定时检查；页面恢复可见后按过期规则补查。
- 离开设置页后不保留定时器。
- 关闭自动检查后停止自动请求，但保留手动检查能力。
- 手动检查不受缓存时间限制。

设置偏好存放在浏览器 localStorage，使用独立、带命名空间的键；默认值为开启。检查结果及时间可本地缓存用于展示，但重新检查后必须更新。

不修改现有翻译 API 的 provider、API Key 或 settings.json。

## 10. 经典书架与文章页面展示

### 10.1 经典书架

修改 src/echoloop/static/reading.html。

在现有书籍标题 / 作者 / 简介附近增加紧凑元信息：

作者 · 首次出版年份 · 原著语言 · 当前文本语言 · 译者（有值才显示）

不在每张书籍卡片上堆叠出版社、ISBN、下载次数等字段。

classics.overview() 已通过 _book_with_chapters() 保留书籍大部分字段；导入书籍的 metadata 应随 manifest 进入书架 API 返回对象。需要确认内置经典书籍也能兼容相同的可选字段。

### 10.2 文章精读页

修改：

- src/echoloop/classics.py
- src/echoloop/server.py
- src/echoloop/static/article.html

为经典章节建立统一的 classicBook 可选对象，至少包含：

- title
- author
- firstPublishedYear
- originalLanguage
- textLanguage
- translator

在 /api/reading/{id} 返回文章时，如果该文章属于经典书籍，则根据 bookId 关联其所属书籍元数据并附加 classicBook。

在 article.html 现有 showMeta() 中展示紧凑原著信息。普通文章没有 classicBook 时保持原有 UI 和行为。

不让文章页发起外部元数据请求。

## 11. 测试计划

新增 tests/test_book_catalog.py：

- 三个 API 正常响应及字段解析。
- 请求超时、连接错误、HTTP 429、5xx。
- 非 JSON 和异常 JSON 结构。
- ISBN 精确匹配。
- 书名 + 作者匹配。
- 同名异译本不错误合并。
- 字段级补充不覆盖 EPUB 原有值。
- Work 首次出版年份与 Edition 出版日期严格区分。
- 缓存、请求去重和重试冷却。
- 三个健康检查并发执行且结果互相独立。

扩展 tests/test_epub_pipeline.py：

- OPF publisher、date、identifier 解析。
- translator contributor 角色识别。
- 缺失字段和旧 EPUB 兼容。
- 原有 EPUB 解析测试保持通过。

扩展 tests/test_classics_web.py：

- manifest metadata 持久化。
- 旧 manifest 兼容。
- 经典章节 API 返回所属书籍信息。
- 普通文章不附加经典书籍信息。
- 健康检查接口的状态、错误和响应结构。

前端验收：

- 设置页三个 API 分别显示状态。
- 手动检查、自动检查开关、过期检查逻辑正常。
- 书架及文章页缺少字段时自动隐藏。
- 普通文章页面不发生变化。
- 浅色、深色、窄屏布局无溢出。
- API 全部不可用时阅读不受影响。

测试不得依赖真实公网 API；使用 monkeypatch 或本地 HTTP mock，确保可重复执行。

项目当前 tests/ 被 .gitignore 忽略，新增测试后需明确检查是否被 Git 跟踪；是否修改忽略规则另行决定。

## 12. 实施顺序

Phase 0：实施前检查

- 重新检查 Git 状态和目标文件 diff。
- 识别用户未提交修改，制定逐文件保护方案。
- 确认现有后台任务和前端设置样式约定；外部请求按 `urllib.request` 辅助函数实现，不依赖 network.py。

Phase 1：EPUB 元数据提取与 manifest 兼容扩展。

Phase 2：新增 book_catalog.py，实现三个 Provider、统一规范化、匹配和字段来源。

Phase 3：实现后台补充、缓存、请求去重和 manifest 原子更新。

Phase 4：实现 /api/metadata-services/health 及并发健康检查。

Phase 5：设置页手动检查、自动检查、状态展示。

Phase 6：经典书架及文章精读页展示元信息。


Phase 7：自动化测试、手动浏览器验收和全量回归。

## 13. 最终验收标准

1. 导入 EPUB 后，本地已有元数据始终可用。
2. 外部 API 只补充缺失且匹配可靠的字段。
3. 三个 API 的真实完整请求地址均集中维护，不在前端散落硬编码。
4. 设置页可独立检查三个 API，显示各自状态、耗时、时间和错误。
5. 自动检查默认开启，可关闭；关闭后不再自动发请求。
6. 任意 API 故障不影响其他 API 检查，也不影响阅读。
7. 经典书籍显示必要元信息，普通文章保持原样。
8. 老 manifest 无需人工迁移。
9. 所有新增测试通过，原有测试无回归。
10. 用户已有未提交修改不被覆盖、不被重置。

## 14. 明确不做的事情

- 不做在线图书商城或全量图书搜索界面。
- 不自动下载 Gutendex 返回的书籍文件。
- 不把 Google Books 版本日期当成原著首次出版年份。
- 不凭同名结果合并不同译本。
- 不增加 API Key 管理。
- 不增加常驻后台监控进程。
- 不引入新的大型依赖。
- 不在外部 API 失败时阻塞阅读。

## 参考文档

- Open Library Search API：https://openlibrary.org/dev/docs/api/search
- Open Library Developer API：https://openlibrary.org/developers/api
- Open Library Covers API：https://openlibrary.org/dev/docs/api/covers
- Google Books Volumes API：https://developers.google.com/books/docs/v1/reference/volumes
- Google Books API 使用说明：https://developers.google.com/books/docs/v1/using
- Gutendex：https://gutendex.com/
