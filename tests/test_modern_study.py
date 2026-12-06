"""Browser coverage for the goals, review, and connected-speech React routes."""
import re
import socket
import subprocess

import pytest

from test_knowledge_frontend import CHROME
from test_mdx_frontend import SETTINGS_DRIVER
from test_modern_frontend import NODE, live_modern


def _profile():
    return {
        "track": "cet6", "current": 425, "target": 520, "vocabSize": 4500,
        "tests": [
            {"at": 1764547200, "vocabSize": 4000, "band": 5.0, "cet": 425},
            {"at": 1764633600, "vocabSize": 4500, "band": 5.5, "cet": 450},
        ],
        "examDate": "2026-12-20", "stage": "auto", "quotas": {},
        "known": ["abandon"],
        "bandVocab": {"0": 0, "5": 3000, "5.5": 3500, "6": 4000, "6.5": 4500},
        "cetVocab": {"0": 0, "425": 4500, "450": 4900, "520": 5600, "600": 6500},
        "markRange": {"lo": 2500, "hi": 5500, "perCue": 2},
    }


def _stage(stage_id="cet-base", name="基础", start=0, speed=0.85):
    return {
        "id": stage_id, "name": name, "from": start, "focus": "先把高频词和短句听顺",
        "speed": speed, "zh": True, "gloss": True, "newWords": 12,
        "listenMin": 15, "dictation": 5, "readMin": 10,
    }


def _goal():
    stages = [_stage(), _stage("cet-mid", "进阶", 450, 0.95)]
    return {
        "track": "cet6", "stage": stages[0], "stageMode": "auto", "autoStage": "cet-base",
        "stages": stages,
        "reason": {"current": 425, "target": 520, "bandGap": 95, "daysLeft": 16, "examDate": "2026-12-20"},
        "quota": {"newWords": 12, "listenMin": 20, "dictation": 5, "readMin": 10},
        "recommended": {"newWords": 12, "listenMin": 15, "dictation": 5, "readMin": 10},
        "overrides": {"listenMin": 20},
        "newWords": {"count": 12, "gap": 1100, "daysLeft": 16, "needed": 69, "daysAtThisPace": 92},
        "markRange": {"lo": 2500, "hi": 5500, "perCue": 2},
    }


def _plan():
    goal = _goal()
    return {
        "stage": goal["stage"], "stages": goal["stages"], "goal": goal,
        "tasks": [
            {"id": "listen", "label": "精听视频", "href": "/listening", "unit": "分钟", "done": 12, "goal": 20, "complete": False},
            {"id": "review", "label": "今日复习", "href": "/review", "unit": "个", "done": 3, "goal": 3, "complete": True},
        ],
        "streak": 4, "examDate": "2026-12-20",
        "history": [
            {"date": "2026-12-03", "listenMin": 12, "readMin": 8, "dictate": 2, "review": 3, "new": 6},
            {"date": "2026-12-04", "listenMin": 16, "readMin": 5, "dictate": 4, "review": 5, "new": 8},
        ],
    }


@pytest.fixture
def study_modern(live_modern, monkeypatch):
    from echoloop import server, placement, words
    from echoloop.connected_speech import predictor

    profile = _profile()
    monkeypatch.setattr(server.placement, "public_profile", lambda _: profile)
    monkeypatch.setattr(server.placement, "load_profile", lambda: profile)
    monkeypatch.setattr(server.plan, "daily_plan", lambda *args, **kwargs: _plan())
    monkeypatch.setattr(server, "review_queue", lambda dic, vocab: {
        "cards": [
            {"en": "abandon", "zh": "v. 放弃；抛弃", "phonetic": "əˈbændən", "type": "word",
             "sentence": "They abandon the plan.", "sentenceZh": "他们放弃了计划。", "spans": [[5, 12]],
             "isNew": False, "preview": {"again": "1 分钟", "hard": "1 天", "good": "3 天", "easy": "7 天"}},
            {"en": "capacity", "zh": "n. 能力；容量", "phonetic": "kəˈpæsəti", "type": "word",
             "sentence": "Small capacity means less room.", "sentenceZh": "容量小意味着空间更少。",
             "spans": [[6, 14]], "book": True, "isNew": True,
             "preview": {"again": "1 分钟", "hard": "1 天", "good": "3 天", "easy": "7 天"}},
        ],
        "due": 2, "new": 1, "newLeft": 2, "total": 2, "learning": 2, "mature": 7,
        "nextDue": None, "reviewedToday": 1, "reserve": [], "book": {"id": "cet6", "bookTitle": "六级核心词", "left": 8},
        "breakdown": {"due": 2, "newSaved": 1, "newBook": 1, "bookLeft": 8},
    })
    monkeypatch.setattr(server.words, "find", lambda vocab, en: {"en": en, "srs": {"due": 0}})
    monkeypatch.setattr(server.words, "grade", lambda en, grade, fresh=None: {"srs": {"due": 1764633600, "ivl": 3}})
    monkeypatch.setattr(server.words, "set_known", lambda en, known=True: None)
    monkeypatch.setattr(server.plan, "log_activity", lambda *args, **kwargs: {})
    monkeypatch.setattr(server.wordbook, "api_examples", lambda *args, **kwargs: {})

    monkeypatch.setattr(server.placement, "update_profile", lambda changes: profile)
    monkeypatch.setattr(server.placement, "passages", lambda *args, **kwargs: [{
        "title": "A Small Test", "level": "A2",
        "text": "Turn it off.",
        "words": [{"id": "0:0", "s": 0, "e": 4, "en": "Turn"}],
    }])
    monkeypatch.setattr(server.placement, "spot_check", lambda *args, **kwargs: [{
        "id": "0:1", "en": "it", "options": ["它", "我们", "他们"], "answer": 0,
    }])
    monkeypatch.setattr(server.placement, "score_test", lambda *args, **kwargs: {
        "vocabSize": 4500, "band": 5.5, "cet": 450,
        "bands": [{"from": 0, "to": 3000, "known": 0.9}, {"from": 3000, "to": 4500, "known": 0.6}],
        "unknownWords": [["Turn", "转动", "tɝn"]],
    })
    monkeypatch.setattr(server.placement, "record_test", lambda result: result)

    def fake_annotate(text, **kwargs):
        tokens = []
        for index, match in enumerate(re.finditer(r"\S+", text)):
            word = re.sub(r"^[^A-Za-z]+|[^A-Za-z]+$", "", match.group(0)) or match.group(0)
            surface_phones = [
                {"id": f"p{index}-d-{phone}", "display": letter, "ipa": letter}
                for phone, letter in enumerate("tɝn" if index == 0 else "ɪt")
            ]
            tokens.append({
                "text": match.group(0), "word": word, "char_start": match.start(), "char_end": match.end(),
                "ipa": "tɝn" if index == 0 else "ɪt", "surface": "tɝn" if index == 0 else "ɪt",
                "surface_phones": surface_phones, "phenomena": ["cv_linking"] if index == 0 else [],
            })
        links = [{"type": "cv_linking", "from_word": "Turn", "to_word": "it",
                  "from_phone_id": "p0-d-2", "to_phone_id": "p1-d-0"}] if len(tokens) > 1 else []
        return {"text": text, "tokens": tokens, "links": links}

    monkeypatch.setattr(predictor, "annotate", fake_annotate)
    yield live_modern


STUDY_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await wait("!!document.querySelector('[data-testid=goals-page]')");
  await wait("document.querySelector('[data-testid=goals-page]').textContent.includes('今天的计划')");
  await check("document.querySelector('[data-testid=goals-page]').textContent.includes('距目标还差 95 分')", 'goal reason missing');
  await check("document.querySelector('[data-testid=goals-page]').textContent.includes('每天新词')", 'quota editor missing');
  await check("!!document.querySelector('[data-testid=goals-page] input[type=number]')", 'quota input missing');
  await check("document.querySelector('[data-testid=goals-page]').textContent.includes('进步曲线')", 'charts missing');

  await evaluate("Array.from(document.querySelectorAll('[data-testid=goals-page] button')).find(b=>b.textContent.includes('重新测试')).click()");
  await wait("!!document.querySelector('[data-testid=goals-page] .level-text')");
  await evaluate("document.querySelector('[data-testid=goals-page] .level-text .lw').click()");
  await wait("document.querySelector('[data-testid=goals-page]').textContent.includes('已标 1 个不认识')");
  await evaluate("Array.from(document.querySelectorAll('[data-testid=goals-page] button')).find(b=>b.textContent.includes('抽查一下')).click()");
  await wait("!!document.querySelector('[data-testid=goals-page] .level-q')");
  await evaluate("document.querySelector('[data-testid=goals-page] .level-q input').click()");
  await evaluate("Array.from(document.querySelectorAll('[data-testid=goals-page] button')).find(b=>b.textContent.includes('看结果')).click()");
  await wait("document.querySelector('[data-testid=goals-page]').textContent.includes('测试结果已保存')");
  await check("document.querySelector('[data-testid=goals-page]').textContent.includes('这次标出的生词')", 'placement unknown words missing');

  await evaluate("location.hash='#/review'");
  await wait("!!document.querySelector('[data-testid=review-page]')");
  await wait("document.querySelector('[data-testid=review-page]').textContent.includes('空白处是哪个词？')");
  await check("document.querySelector('[data-testid=review-page]').textContent.includes('空白处是哪个词？')", 'cloze prompt missing');
  await evaluate("Array.from(document.querySelectorAll('[data-testid=review-page] button')).find(b=>b.textContent.includes('显示答案')).click()");
  await wait("!!document.querySelector('[data-testid=review-page] .review-answer')");
  await check("document.querySelector('[data-testid=review-page]').textContent.includes('abandon') && document.querySelector('[data-testid=review-page]').textContent.includes('放弃')", 'answer or meaning missing');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'3',bubbles:true}))");
  await wait("document.querySelector('[data-testid=review-page]').textContent.includes('capacity')");
  await check("document.querySelector('[data-testid=review-page]').textContent.includes('词书新词')", 'first-meet card missing');
  await evaluate("Array.from(document.querySelectorAll('[data-testid=review-page] button')).find(b=>b.textContent.includes('学这个词')).click()");
  await wait("document.querySelector('[data-testid=review-page]').textContent.includes('能力')");

  await evaluate("location.hash='#/knowledge'");
  await wait("!!document.querySelector('[data-testid=knowledge-page] .rule-card')");
  await check("document.querySelector('[data-testid=knowledge-page]').textContent.includes('规则图谱')", 'knowledge tabs missing');
  await evaluate("document.querySelector('[data-testid=knowledge-page] .rule-card').click()");
  await wait("!!document.querySelector('[data-testid=knowledge-page] .rule-detail')");
  await wait("!!document.querySelector('[data-testid=knowledge-page] .cs-line')");
  await check("document.querySelector('[data-testid=knowledge-page] .rule-detail').textContent.includes('学习策略')", 'rule strategy missing');
  await check("document.querySelector('[data-testid=knowledge-page] .rule-detail').textContent.includes('触发条件')", 'rule boundaries missing');
  await evaluate("Array.from(document.querySelectorAll('[data-testid=knowledge-page] button')).find(b=>b.textContent.includes('实时拆解')).click()");
  await wait("!!document.querySelector('[data-testid=knowledge-page] textarea')");
  await evaluate("const t=document.querySelector('[data-testid=knowledge-page] textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,'Turn it off.');t.dispatchEvent(new Event('input',{bubbles:true}))");
  await evaluate("Array.from(document.querySelectorAll('[data-testid=knowledge-page] button')).find(b=>b.textContent.trim()==='拆解').click()");
  await wait("!!document.querySelector('[data-testid=knowledge-page] .sandbox-result')");
  await check("document.querySelector('[data-testid=knowledge-page] .sandbox-result').textContent.includes('本句涉及')", 'sandbox hits missing');
  await wait("!!document.querySelector('[data-testid=knowledge-page] .cs-arc-path')");
  await evaluate("document.querySelector('[data-testid=knowledge-page] .cs-ipa.cs-interactive').click()");
  await wait("!!document.querySelector('.cs-popover.pop')");
  await check("document.querySelector('.cs-popover.pop').textContent.includes('建议模仿') || document.querySelector('.cs-popover.pop').textContent.includes('只需听懂')", 'phenomenon popover missing');
  await evaluate("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))");
  await pause(100);
  await evaluate("Array.from(document.querySelectorAll('[data-testid=knowledge-page] button')).find(b=>b.textContent.includes('速查手册')).click()");
  await wait("document.querySelector('[data-testid=knowledge-page]').textContent.includes('弱读词')");
  await check("!!document.querySelector('[data-testid=knowledge-page] .cheat-table')", 'cheatsheet table missing');
  await check("!!document.querySelector('[data-testid=knowledge-page] .cheat-hl-weak')", 'cheatsheet target highlight missing');
  await evaluate("history.back()");
  await wait("!!document.querySelector('[data-testid=knowledge-page] textarea')");
  await check("Array.from(document.querySelectorAll('[data-testid=knowledge-page] [role=tab]')).find(b=>b.textContent.includes('实时拆解')).getAttribute('aria-selected')==='true'", 'history back did not restore sandbox tab');
  await evaluate("history.back()");
  await wait("!!document.querySelector('[data-testid=knowledge-page] .rule-detail')");
  await evaluate("location.hash='#/knowledge?rule=flapping'");
  await wait("document.querySelector('[data-testid=knowledge-page] .rule-detail h2')?.textContent.includes('美式闪音')");

  await check("document.documentElement.scrollWidth <= innerWidth + 1", 'study page overflow');
  await call('Emulation.setDeviceMetricsOverride', {width:390,height:844,deviceScaleFactor:1,mobile:true});
  for (const route of ['goals','review','knowledge']) {
    await evaluate(`location.hash='#/${route}'`);
    await wait(`!!document.querySelector('[data-testid=${route}-page]')`);
    await pause(200);
    await check("document.documentElement.scrollWidth <= innerWidth + 2", `${route} narrow-screen overflow`);
  }
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node.js with WebSocket are required")
def test_goals_review_and_knowledge_routes(study_modern, tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        debug_port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", STUDY_DRIVER, CHROME, str(debug_port), str(tmp_path / "study-cdp"), study_modern + "/modern/#/goals"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout


EMPTY_DRIVER = SETTINGS_DRIVER.split("  for (const state", 1)[0] + r"""
  await wait("!!document.querySelector('[data-testid=goals-page]')");
  await wait("document.querySelector('[data-testid=goals-page]').textContent.includes('5 分钟词汇测试')");
  await check("document.querySelector('[data-testid=goals-page]').textContent.includes('开始测试')", 'empty goal intro missing');

  await evaluate("location.hash='#/review'");
  await wait("!!document.querySelector('[data-testid=review-page] .page-notice.error')");
  await check("document.querySelector('[data-testid=review-page]').textContent.includes('重试')", 'review retry missing');
  await evaluate("Array.from(document.querySelectorAll('[data-testid=review-page] button')).find(b=>b.textContent.trim()==='重试').click()");
  await wait("document.querySelector('[data-testid=review-page]').textContent.includes('现在没有要复习的词')");
  ws.close(); console.log('PASS');
})().catch(e => { console.error(e.stack); process.exitCode=1; }).finally(() => browser.kill());
"""


@pytest.mark.skipif(not CHROME or not NODE, reason="Chrome/Edge and Node.js with WebSocket are required")
def test_goals_empty_and_review_error_retry(study_modern, monkeypatch, tmp_path):
    from echoloop import server

    empty_profile = _profile()
    empty_profile["current"] = None
    empty_profile["target"] = None
    empty_profile["vocabSize"] = None
    empty_profile["tests"] = []
    monkeypatch.setattr(server.placement, "public_profile", lambda _: empty_profile)
    monkeypatch.setattr(server.placement, "load_profile", lambda: empty_profile)
    attempts = {"value": 0}

    def flaky_review(dic, vocab):
        attempts["value"] += 1
        if attempts["value"] == 1:
            raise RuntimeError("test-only review failure")
        return {
            "cards": [], "due": 0, "new": 0, "newLeft": 0, "total": 0, "learning": 0, "mature": 0,
            "nextDue": None, "reviewedToday": 0, "reserve": [],
        }

    monkeypatch.setattr(server, "review_queue", flaky_review)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        debug_port = sock.getsockname()[1]
    result = subprocess.run(
        [NODE, "-e", EMPTY_DRIVER, CHROME, str(debug_port), str(tmp_path / "empty-cdp"), study_modern + "/modern/#/goals"],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90,
    )
    assert result.returncode == 0, result.stderr + result.stdout
    assert "PASS" in result.stdout
