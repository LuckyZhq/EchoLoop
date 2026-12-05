"""Browser and API coverage for the six Phase D/E React routes."""
import socket
import subprocess

import pytest

from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER
from test_modern_frontend import NODE, live_modern


@pytest.fixture
def library_modern(live_modern, monkeypatch):
    from echoloop import server

    monkeypatch.setattr(server, "library_with_recent", lambda: [{
        "id": "demo", "title": "A Better City", "uploader": "TED", "duration": 725,
        "cueCount": 86, "phraseCount": 12, "translationStatus": "none", "subtitleSource": "whisper",
        "translator": "local", "bytes": 18_000_000, "lastWatchedAt": 1_700_000_000, "lastWatchedTime": 42,
        "preview": {"full": 300},
    }])
    monkeypatch.setattr(server.periodicals, "overview", lambda: {
        "categories": ["Science", "Culture"], "total": 2,
        "periodicals": [
            {"id": "p1", "title": "The Future of Cities", "category": "Science", "sourceName": "The Guardian",
             "articleId": "article-1", "contentCached": True, "wordCount": 620, "readAt": 0, "summary": "How cities are adapting."},
            {"id": "p2", "title": "A New Canon", "category": "Culture", "sourceName": "The Atlantic",
             "articleId": None, "contentCached": False, "wordCount": 0, "summary": "Books worth revisiting."},
        ],
    })
    books = [{
        "id": "book-1", "title": "Pride and Prejudice", "zhTitle": "傲慢与偏见", "author": "Jane Austen",
        "description": "A classic novel.", "totalChapters": 4, "bodyChapters": 4, "completedBodyChapters": 2,
        "wordCount": 120000, "sourceHash": "hash", "removable": True,
        "structure": {"bodyStartPage": 1, "wordsPerPage": 250},
        "metadata": {"firstPublishedYear": 1813, "originalLanguage": "en"},
        "chapters": [
            {"chapterIndex": 0, "title": "Chapter One", "displayTitle": "第一章", "section": "body", "bodyIndex": 1, "wordCount": 3000, "completedAt": 1},
            {"chapterIndex": 1, "title": "Chapter Two", "displayTitle": "第二章", "section": "body", "bodyIndex": 2, "wordCount": 3200, "readAt": 1},
            {"chapterIndex": 2, "title": "Chapter Three", "displayTitle": "第三章", "section": "body", "bodyIndex": 3, "wordCount": 3100},
            {"chapterIndex": 3, "title": "Chapter Four", "displayTitle": "第四章", "section": "body", "bodyIndex": 4, "wordCount": 3300},
        ],
        "resumeChapter": {"chapterIndex": 2, "title": "Chapter Three", "displayTitle": "第三章", "section": "body", "bodyIndex": 3, "wordCount": 3100},
    }]
    monkeypatch.setattr(server.classics, "overview", lambda summary=False: books)
    monkeypatch.setattr(server.classics, "book_chapters", lambda book_id: books[0]["chapters"] if book_id == "book-1" else None)
    monkeypatch.setattr(server.classics, "book_progress", lambda book_id, chapters=None: {
        "last_chapter_index": 2, "completed_chapters": [0], "updated_at": "2026-12-01T00:00:00+00:00",
    } if book_id == "book-1" else None)
    def fake_update_structure(book_id, payload):
        chapters = [dict(chapter) for chapter in books[0]["chapters"]]
        if not payload.get("resetAuto"):
            for row in payload.get("chapters", []):
                chapters[row["chapterIndex"]]["section"] = row["section"]
                chapters[row["chapterIndex"]]["customTitle"] = row["customTitle"]
                chapters[row["chapterIndex"]]["customPageStart"] = row["customPageStart"]
        return {"id": book_id, "chapters": chapters, "bodyChapters": 4, "structure": {
            "bodyStartPage": payload.get("bodyStartPage", 1), "wordsPerPage": payload.get("wordsPerPage", 250),
        }}
    monkeypatch.setattr(server.book_importer, "load_manifest", lambda book_id: {"id": book_id} if book_id == "book-1" else None)
    monkeypatch.setattr(server.book_importer, "update_book_structure", fake_update_structure)
    monkeypatch.setattr(server.classics, "_book_with_chapters", lambda updated, chapters: {
        **books[0], **updated, "chapters": chapters,
        "structure": updated["structure"], "bodyChapters": 4, "frontmatterChapters": 0, "backmatterChapters": 0, "completedBodyChapters": 1,
    })
    monkeypatch.setattr(server.reading, "list_articles", lambda include_managed=False: [{
        "id": "mine-1", "title": "My Essay", "preview": "A short saved article.", "wordCount": 240,
        "sentenceCount": 9, "translator": "local", "created": 1_700_000_000, "section": "custom",
    }])
    monkeypatch.setattr(server, "wordbook_overview", lambda dic, lang: {
        "books": [
            {"id": "cet4", "bookTitle": "四级核心词", "bookDesc": "大学英语四级高频词", "bookLevel": "CET-4",
             "total": 100, "learning": 8, "mature": 2, "known": 10, "easy": 5, "left": 82},
            {"id": "cet6", "bookTitle": "六级核心词", "bookDesc": "大学英语六级高频词", "bookLevel": "CET-6",
             "total": 120, "learning": 0, "mature": 0, "known": 0, "easy": 0, "left": 120},
        ],
        "state": {"book": "cet4"}, "easyLimit": 3000, "perDay": 12,
        "upcoming": [{"en": "abandon", "phonetic": "əˈbændən", "zh": "v. 放弃；抛弃"}, {"en": "capacity", "phonetic": "kəˈpæsəti", "zh": "n. 能力；容量"}],
    })
    monkeypatch.setattr(server, "vocab_with_sources", lambda: [{
        "key": "w:abandon", "type": "word", "en": "abandon", "phonetic": "əˈbændən", "zh": "v. 放弃；抛弃",
        "status": "learning", "srs": {"due": 1, "ivl": 3, "reps": 2}, "sources": ["video"],
        "sentence": "They abandon the plan.", "sentenceZh": "他们放弃了这个计划。", "videoId": "demo", "time": 42,
        "sourceTitle": "A Better City", "sentenceIndex": 3,
    }, {
        "key": "w:capacity", "type": "word", "en": "capacity", "phonetic": "kəˈpæsəti", "zh": "n. 能力；容量",
        "status": "known", "sources": ["article"], "articleId": "article-1", "articleGone": True,
        "sentenceIndex": 1, "sourceTitle": "The Future of Cities",
    }])
    monkeypatch.setattr(server, "sentences_with_media", lambda: [{
        "id": "s1", "text": "The city is a living organism.", "zh": "城市是一个活的有机体。",
        "videoId": "demo", "time": 12, "sourceTitle": "A Better City", "media": "/media/demo/video.mp4", "sentenceIndex": 1,
    }, {
        "id": "s2", "text": "Reading changes how we see the world.", "zh": "阅读改变我们看世界的方式。",
        "articleId": "article-1", "articleGone": True, "sourceTitle": "The Future of Cities", "sentenceIndex": 2,
    }])
    monkeypatch.setattr(server, "list_mistakes", lambda: [{
        "videoId": "demo", "title": "A Better City", "i": 1, "text": "The city is a living organism.",
        "zh": "城市是一个活的有机体。", "start": 12, "clip": None, "score": 0.55, "best": 0.7, "tries": 2,
        "typed": "The city is a living organ", "at": 1_700_000_000,
    }])
    yield live_modern


LIBRARY_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await evaluate("window.__apiCalls=[];const f=window.fetch;window.fetch=(u,...a)=>{window.__apiCalls.push(String(u));return f(u,...a)}");

  await wait("!!document.querySelector('[data-testid=listening-library]')");
  await wait("document.querySelector('[data-testid=listening-library]').textContent.includes('A Better City')");
  await check("document.querySelector('[data-testid=listening-library]').textContent.includes('未翻译')", 'translation badge missing');
  await check("document.querySelector('[data-testid=listening-library]').textContent.includes('重新翻译')", 'retranslate action missing');
  await check("!!document.querySelector('input[aria-label=\"视频链接\"]')", 'import URL field missing');
  await check("document.querySelector('[data-testid=listening-library]').textContent.includes('仅试看片段')", 'preview note missing');

  await evaluate("location.hash='#/reading'");
  await wait("!!document.querySelector('[data-testid=reading-library]')");
  await wait("document.querySelector('[data-testid=reading-library]').textContent.includes('The Future of Cities')");
  await check("document.querySelector('[data-testid=reading-library]').textContent.includes('刷新外刊')", 'periodical sync missing');
  await evaluate("Array.from(document.querySelectorAll('[role=tab]')).find(b=>b.textContent.includes('经典名著')).click()");
  await wait("document.querySelector('[data-testid=reading-library]').textContent.includes('傲慢与偏见')");
  await check("document.querySelector('[data-testid=reading-library]').textContent.includes('导入 EPUB')", 'EPUB import missing');
  await check("document.querySelector('[data-testid=reading-library]').textContent.includes('继续阅读第 3 章')", 'resume action missing');
  await check("document.querySelector('[data-testid=reading-library]').textContent.includes('已读 1 / 4 章')", 'book progress missing');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('傲慢与偏见')).click()");
  await wait("document.querySelector('[data-testid=reading-library]').textContent.includes('正文目录')");
  await check("document.querySelector('[data-testid=reading-library]').textContent.includes('第三章')", 'chapter list missing');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='目录与页码').click()");
  await wait("document.querySelectorAll('.structure-row').length === 4");
  await evaluate("Array.from(document.querySelectorAll('.structure-row button')).filter(b=>b.textContent.includes('设为正文第 1 章'))[1].click()");
  const sections = await evaluate("Array.from(document.querySelectorAll('.structure-row select')).map(s=>s.value).join(',')");
  if (sections !== "frontmatter,body,body,body") throw Error('structure section switch failed: '+sections);
  await evaluate("Array.from(document.querySelectorAll('[role=dialog] button')).find(b=>b.textContent==='保存配置').click()");
  await wait("!document.querySelector('.structure-row') && document.querySelector('[data-testid=reading-library]').textContent.includes('已保存目录与页码配置')");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent==='目录与页码').click()");
  await wait("document.querySelectorAll('.structure-row').length === 4");
  await evaluate("Array.from(document.querySelectorAll('[role=dialog] button')).find(b=>b.textContent==='恢复自动识别').click()");
  await wait("document.querySelector('[data-testid=reading-library]').textContent.includes('已恢复自动识别')");
  await evaluate("Array.from(document.querySelectorAll('[role=dialog] button')).find(b=>b.textContent==='取消').click()");
  await evaluate("Array.from(document.querySelectorAll('[role=tab]')).find(b=>b.textContent.includes('我的文章')).click()");
  await wait("document.querySelector('[data-testid=reading-library]').textContent.includes('My Essay')");

  await evaluate("location.hash='#/wordbook'");
  await wait("!!document.querySelector('[data-testid=wordbook-page]')");
  await wait("document.querySelector('[data-testid=wordbook-page]').textContent.includes('四级核心词')");
  await check("document.querySelector('[data-testid=wordbook-page]').textContent.includes('abandon')", 'upcoming words missing');
  await check("document.querySelector('[data-testid=wordbook-page]').textContent.includes('开始今天的新词')", 'review link missing');

  await evaluate("location.hash='#/vocab'");
  await wait("!!document.querySelector('[data-testid=vocabulary-page]')");
  await wait("document.querySelector('[data-testid=vocabulary-page]').textContent.includes('abandon')");
  await check("document.querySelector('[data-testid=vocabulary-page]').textContent.includes('待复习')", 'SRS state missing');
  await check("document.querySelector('[data-testid=vocabulary-page]').textContent.includes('文章（已删除）')", 'deleted source state missing');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()==='已掌握').click()");
  await wait("!document.querySelector('[data-testid=vocabulary-page]').textContent.includes('abandon')");
  await check("document.querySelector('[data-testid=vocabulary-page]').textContent.includes('capacity')", 'status filter failed');

  await evaluate("location.hash='#/sentences'");
  await wait("!!document.querySelector('[data-testid=sentences-page]')");
  await wait("document.querySelector('[data-testid=sentences-page]').textContent.includes('The city is a living organism.')");
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.trim()==='练习模式').click()");
  await wait("!!document.querySelector('[data-testid=sentences-page] textarea')");
  await evaluate("const t=document.querySelector('[data-testid=sentences-page] textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,'The city is a living organ');t.dispatchEvent(new Event('input',{bubbles:true}))");
  await evaluate("document.querySelector('[data-testid=sentences-page] .practice-box textarea').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))");
  await wait("!!document.querySelector('[data-testid=sentences-page] .dictation-score')");
  await check("document.querySelector('[data-testid=sentences-page] .dictation-score').textContent.startsWith('得分 ') && !document.querySelector('[data-testid=sentences-page] .dictation-score').textContent.includes('100%')", 'practice should expose mismatch');

  await evaluate("location.hash='#/mistakes'");
  await wait("!!document.querySelector('[data-testid=mistakes-page]')");
  await wait("document.querySelector('[data-testid=mistakes-page]').textContent.includes('A Better City')");
  await check("document.querySelector('[data-testid=mistakes-page]').textContent.includes('55%')", 'mistake score missing');
  await evaluate("Array.from(document.querySelectorAll('button')).find(b=>b.textContent.includes('重练这句')).click()");
  await wait("!!document.querySelector('[data-testid=mistakes-page] .mistake-drill input')");
  await evaluate("const c=document.querySelector('.mistakes-page input[type=checkbox]');c.click()");
  await check("document.querySelector('[data-testid=mistakes-page]').classList.contains('cover-answers')", 'cover toggle failed');

  const calls = await evaluate("window.__apiCalls.join('\\n')");
  for (const path of ['/api/library','/api/periodicals','/api/classics','/api/wordbook','/api/vocab','/api/sentences','/api/mistakes']) {
    if (!calls.includes(path)) throw Error('route should use real API: '+path);
  }
  await check("document.documentElement.scrollWidth <= innerWidth + 1", 'business page overflow');
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node required")
def test_six_migrated_business_routes_render_real_data(library_modern, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", LIBRARY_DRIVER, CHROME, str(port), str(tmp_path / "libraries-cdp"),
         library_modern + "/modern/#/listening"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout
