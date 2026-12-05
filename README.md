<p align="center"><img src="assets/icon-1024.png" width="96" alt=""></p>
<h1 align="center">EchoLoop</h1>
<p align="center"><strong>Master English and prepare for CET-6 (with CET-4 &amp; IELTS tracks) using videos and articles you want to study.</strong></p>
<p align="center"><a href="README.zh-CN.md" lang="zh-CN" hreflang="zh-CN">简体中文</a> | <a href="README.md" lang="en" hreflang="en" aria-current="page">English</a></p>

![EchoLoop player showing phrase-by-phrase subtitles and a synced transcript](assets/readme/listening.png)

*Practise listening with subtitles that follow the recording.*

EchoLoop is a local study app for macOS, Windows, and Linux tailored for **CET-6 (College English Test Band 6)** learners while supporting **CET-4** and **IELTS** tracks. Paste a YouTube, Bilibili, TED, or podcast link to start a listening session. Replay a sentence, look up the words you missed, and save them for review.

## What you can do

- **Video listening.** Follow bilingual captions with word-by-word highlighting and key phrases marked for your level (prioritising CET-6 syllabus words in CET-6 mode). Loop a sentence, pause at its end, change playback speed, or click a word to look it up. A compatible translation API can put each phrase’s translation underneath it.
- **Dictation and mistakes.** Listen, type, and compare your answer word by word. Sentences below 90% similarity appear in the mistakes notebook for another try with the original audio. The app can keep the relevant clips when you delete a video.
- **Close reading.** Choose original passages across CET-4, CET-6 (8 built-in passages), and IELTS 5.5 / 6.5 / 7+. You can also paste your own article, toggle sentence translations, look up words, and save sentences.
- **Words and sentences.** Use four tabs for today’s review, word books (including CET-6, CET-4, postgraduate, IELTS, TOEFL, and Core 3000), your saved words, and saved sentences. Spaced repetition brings words back as fill-in-the-blank cards using sentences you saw while studying, with the original audio when available. Mark a word as known to skip it across the app.
- **Speaking.** Record yourself shadowing a sentence or practise CET-SET6 (Part 1–3 with 1-minute prep and 1.5-minute presentation) or IELTS-style speaking tests. Compare transcripts, pace, pauses, and filler words, with optional AI grading (15-point A+–D scale for CET-SET6, or 1–9 bands for IELTS).
- **Writing & translation.** Practise CET-6 essays, **CET-6 Chinese-to-English paragraph translation**, or IELTS Task 1 charts, GT letters, and Task 2 essays. Use the timer, live word count, and autosaved drafts, with optional AI marking (15-point / 106.5-scaled rubric for CET-6), sentence corrections, and a high-scoring rewrite.
- **Goals and progress.** Take a 5-minute vocabulary check for a rough CET score (710-point scale) or IELTS band estimate, switch study tracks, set a target score and exam date, adjust daily tasks, and track study streaks and progress.

## Local tools and optional services

- **Translation, recognition and read-aloud.** Use the ECDICT offline dictionary, Argos local translation (lines it is probably wrong about are marked with a “?”), Whisper speech recognition, and Kokoro read-aloud (American English default for CET-4/6, plus British and Australian accents). Some resources download on first use. The app also supports compatible cloud translation and speech recognition.
- **Languages.** Choose from 16 languages. Set your interface language separately from the language used for translations and explanations.
- **Phone access.** Enable access on the same Wi-Fi and scan a QR code to review words, practise dictation, or read on your phone.
- **Backups.** Export your study history to ZIP, with videos optional. Restore from a ZIP (including legacy IELTS Study backups) or schedule daily backups to a folder of your choice.

Local study features work without an EchoLoop account. Cloud features send the text or audio needed for the request to the provider you configure. Playback and dictation can also start from links to individual Apple Podcasts or Xiaoyuzhou episodes and direct audio files.

## Screenshots

<table>
<tr>
<td width="50%"><a href="assets/readme/reading.png"><img src="assets/readme/reading.png" alt="A graded reading passage with Chinese translations and marked phrases."></a><br><strong>Close reading</strong><br>Read graded passages with sentence translations and key phrases.</td>
<td width="50%"><a href="assets/readme/goals.png"><img src="assets/readme/goals.png" alt="The study goals page with target score and daily task progress."></a><br><strong>Study goals</strong><br>See your target score, study stage, and daily tasks together.</td>
</tr>
</table>

*Screenshots use demo data. The video still was generated for this example.*

## Quick start

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands in Terminal or PowerShell.

```bash
git clone https://github.com/LuckyZhq/EchoLoop.git
cd EchoLoop
uv run echoloop
```

Open [http://127.0.0.1:8765](http://127.0.0.1:8765) in your browser. The first launch installs dependencies and downloads the offline dictionary, so give it a few minutes.

On Windows, install Node.js and npm, then double-click `EchoLoop-modern.bat` to start both services and open the work-in-progress React preview. Press Enter or Ctrl+C to stop processes started by the launcher; compatible services that were already running are left alone.

### Import a classic

Import an EPUB into the classics bookshelf:

```bash
uv run --no-sync python -m echoloop.book_importer path/to/book.epub
```

The command prints a `book_id`. Reimporting the same file skips it; `--overwrite` replaces its chapters while preserving saved words, sentences, and lesson caches. Import annotates with the local dictionary without calling a translation API.

```bash
uv run --no-sync python -m echoloop.book_enricher --book-id YOUR_BOOK_ID --chapters 1 --dry-run
uv run --no-sync python -m echoloop.book_enricher --book-id YOUR_BOOK_ID --chapters 1 --translator local
```

Prewarming generates translations and sentence lessons and can be resumed. Without `--chapters`, it handles at most the first three chapters; use `--chapters all` for the whole book. Without `--translator`, it uses the current configuration; `llm` uses the configured API and may incur charges. Unwarmed chapters remain readable and display translations after prewarming.

### Install with an AI assistant

Copy the entire prompt below to your AI assistant on the computer where you want to install EchoLoop. You can also use it to update an existing installation.

```text
Please install and launch EchoLoop on this computer.
Project repository: https://github.com/LuckyZhq/EchoLoop.git

1. Identify the operating system, then check that Git and uv are available. If either is missing, follow its official installation instructions for this system.
2. If an EchoLoop checkout already exists, use that directory. Check that origin points to the repository above, and check the branch and working tree. On a clean main branch, run git pull --ff-only. If there are local changes or diverging branch histories, leave them in place and tell me. For a new installation, run git clone https://github.com/LuckyZhq/EchoLoop.git, then enter the EchoLoop directory.
3. From the project directory, run uv run echoloop. The first launch installs dependencies and downloads and verifies an offline dictionary of about 66 MB. This can take several minutes. Keep waiting while the logs or download show progress. Investigate if an explicit error appears or you confirm progress has stopped.
4. Confirm that http://127.0.0.1:8765 opens in the browser, then report the project path and whether the app started. The launch command stays running while the server is active.
5. Installation and local study require no API key. Do not ask me for any API key, access token, password, or verification code during installation.
```

## License

MIT.
