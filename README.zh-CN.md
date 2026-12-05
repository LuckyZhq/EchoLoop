<p align="center"><img src="assets/icon-1024.png" width="96" alt=""></p>
<h1 align="center">EchoLoop</h1>
<p align="center"><strong>用你想看的视频和文章，练英语、备考大学英语六级（支持四级与雅思切换）。</strong></p>
<p align="center"><a href="README.zh-CN.md" lang="zh-CN" hreflang="zh-CN" aria-current="page">简体中文</a> | <a href="README.md" lang="en" hreflang="en">English</a></p>

![EchoLoop 精听播放器，展示短语对照字幕和同步原文](assets/readme/listening.png)

*逐句精听时，字幕会跟着原声同步高亮。*

EchoLoop 是一款在本机运行的英语学习与六级备考工作台，支持 macOS、Windows 和 Linux。默认针对**大学英语六级（CET-6）**优化，并可随时切换四级或雅思轨道。贴入 YouTube、Bilibili、TED 或播客链接，就可以逐句精听、查生词，把想掌握的词留到之后复习。

## 主要功能

- **视频精听**。看双语字幕和逐词高亮，优先标出六级大纲核心词与重点短语。支持单句循环、逐句暂停、调速和点词查义。配置兼容的翻译 API 后，可在英文短语下方显示对应译文。
- **听写与错句本**。听一句、打一句，提交后逐词比对。相似度低于 90% 的句子会进错句本，可以听原声再练。删除视频时，应用可以保留错句和收藏单词的原句片段。
- **文章精读**。内置四级、六级（8 篇精选短文）及雅思 5.5、6.5、7+ 分级文章。可粘贴自己的文章，逐句看译文、点词查义，收藏有用的句子。
- **单词与句子**。通过「今日复习」「词书」「我的生词」「句子收藏」管理学习内容，内置大学英语六级、四级、高频核心词、考研、雅思、托福词书。间隔复习把词带回原句做填空，有可用原声时也能回听。在任一页面标记「认识」，其他页面也会跳过这个词。
- **口语练习**。录音跟读原句，或按**六级口语（CET-SET6）**自我介绍、1 分钟准备 + 1.5 分钟话题陈述与深入问答模考（同时保留雅思 Part 1–3 模考）。可查看识别文本、语速、停顿和口头禅，配置 API 后还能获得按六级口语 15 分制 / A+–D 等级或雅思标准给出的练习反馈。
- **写作与段落翻译**。练习**六级作文**（150–200 词、30 分钟计时）与**六级段落汉译英**，以及雅思图表、书信和议论文。支持实时字数统计和草稿自动保存；配置 API 后可获得按六级 15 分制（折合 106.5 分制）的分项反馈、逐句纠错、地道表达建议和 14 分参考范文/译文。
- **备考目标与进度**。用 5 分钟词汇测试粗估当前词汇量与六级分数（710 分制），也可手动切换备考方向与分数。填写目标分数和考试日期后，可以调整每日任务、查看连续学习天数和进度。

## 本地工具与可选服务

- **翻译、识别与朗读**。提供 ECDICT 离线词典、Argos 本地翻译（可能译错的句子旁会标一个“?”）、Whisper 本地语音识别和 Kokoro 朗读（默认美式发音适配四六级，可切换英式或澳式）。部分资源在首次使用时下载，也可配置兼容的云端翻译或语音识别接口。
- **界面与译文语言**。支持 16 种语言，界面语言可以和译文、释义语言分别设置。
- **手机访问**。开启后，同一 Wi-Fi 下扫码即可在手机上复习单词、听写或阅读。
- **备份与恢复**。学习记录可导出为 ZIP，视频可选。可以从 ZIP 恢复（向下兼容原 IELTS Study 备份），也能每天自动备份到指定文件夹。

本地学习功能无需 EchoLoop 账号。启用云端功能时，处理所需的文字或音频会发送给你配置的服务商。也可以导入 Apple 播客、小宇宙的单集链接和音频直链。

## 界面预览

<table>
<tr>
<td width="50%"><a href="assets/readme/reading.png"><img src="assets/readme/reading.png" alt="带中文对照和短语标注的分级阅读文章"></a><br><strong>文章精读</strong><br>逐句看译文，查看重点短语。</td>
<td width="50%"><a href="assets/readme/goals.png"><img src="assets/readme/goals.png" alt="目标分数、备考阶段和每日任务进度"></a><br><strong>备考计划</strong><br>集中查看目标分数、备考阶段和每日任务。</td>
</tr>
</table>

*截图使用演示数据，视频画面为生成示例。*

## 快速开始

安装 Git 和 [uv](https://docs.astral.sh/uv/getting-started/installation/) 后，在终端或 PowerShell 中运行：

```bash
git clone https://github.com/LuckyZhq/EchoLoop.git
cd EchoLoop
uv run echoloop
```

浏览器打开 [http://127.0.0.1:8765](http://127.0.0.1:8765)。第一次启动会安装依赖并下载离线词典，请预留几分钟。

Windows 用户可安装 Node.js 和 npm 后双击 `EchoLoop-modern.bat`，启动前后端并打开仍在迁移的新版预览。窗口内按 Enter 或 Ctrl+C 停止本次启动的进程；已在运行的兼容服务会保留。

### 导入经典名著

在项目目录执行以下命令，将 EPUB 导入「经典名著」书架：

```powershell
uv run --no-sync python -m echoloop.book_importer "tests/books/pride-and-prejudice.epub"
```

命令会输出 `book_id`。相同文件再次导入时自动跳过；添加 `--overwrite` 可重新解析，同时保留收藏和句子缓存。导入使用本地词典标注，不调用翻译 API。

```powershell
uv run --no-sync python -m echoloop.book_enricher --book-id YOUR_BOOK_ID --chapters 1 --dry-run
uv run --no-sync python -m echoloop.book_enricher --book-id YOUR_BOOK_ID --chapters 1 --translator local
```

预热按句生成翻译和解析缓存，可中断后重跑。省略 `--chapters` 时最多处理前 3 章；使用 `--chapters all` 处理全书。省略 `--translator` 时使用当前配置，选择 `llm` 会使用现有 API 配置并可能产生费用。未预热的章节仍可打开，翻译在预热后显示。

### 交给 AI 安装

把下面整段复制给要安装 EchoLoop 的那台电脑上的 AI 助手。这段提示词也可以用来更新已有安装。

```text
请在这台电脑上安装并启动 EchoLoop。
项目仓库：https://github.com/LuckyZhq/EchoLoop.git

1. 确认系统是 macOS、Windows 或 Linux，再检查 Git 和 uv。缺少工具时，按对应系统的官方安装说明安装。
2. 如果已有 EchoLoop 仓库，沿用原目录。确认 origin 指向上面的仓库，并检查分支和工作区。工作区干净且位于 main 时，执行 git pull --ff-only 更新。若有本地修改或分支历史分叉，请保留现状并告诉我。如果还没有仓库，执行 git clone https://github.com/LuckyZhq/EchoLoop.git，再进入 EchoLoop 目录。
3. 在项目目录运行 uv run echoloop。首次启动安装依赖、下载并校验约 66 MB 的离线词典，需要几分钟属正常。日志或下载仍在推进时请继续等待；出现明确错误或确认没有进展后再排查。
4. 确认浏览器能打开 http://127.0.0.1:8765，并告诉我项目路径和启动结果。服务正常启动后，启动命令会持续运行。
5. 安装和本地学习无需 API Key。整个安装过程中不得向我索要 API Key、访问令牌、密码或验证码。
```

## 许可证

MIT.
