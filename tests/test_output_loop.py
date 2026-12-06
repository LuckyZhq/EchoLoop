"""Phase 3 tests: output target recommendations, inflection matching, SRS reward, and frontend checks."""
import json
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from echoloop import output_loop, server, speaking, translate, words, writing


def test_recommend_targets_empty_and_all_known():
    assert output_loop.recommend_targets([], []) == {"words": [], "sentences": []}
    known_only = [{"en": "abandon", "zh": "放弃", "status": "known", "type": "word"}]
    sents = [{"text": "Time flies.", "zh": "光阴似箭。"}]
    res = output_loop.recommend_targets(known_only, sents, limit_words=5, limit_sentences=2)
    assert res["words"] == []
    assert res["sentences"] == [{"text": "Time flies.", "zh": "光阴似箭。"}]


def test_recommend_targets_prioritizes_due_and_excludes_known_and_phrases():
    now = 1_700_000_000.0
    vocab = [
        {"en": "knownword", "zh": "已知", "status": "known", "type": "word"},
        {"en": "pick up", "zh": "捡起", "status": "learning", "type": "phrase"},
        {"en": "dueword", "zh": "到期词", "phonetic": "djuː", "status": "learning", "type": "word", "srs": {"due": now - 100}},
        {"en": "newword", "zh": "新词", "phonetic": "njuː", "status": "learning", "type": "word"},
        {"en": "laterword", "zh": "远期词", "status": "learning", "type": "word", "srs": {"due": now + 30 * 86400}},
    ]
    res = output_loop.recommend_targets(vocab, [], limit_words=2, limit_sentences=1, now=now)
    picked = {w["en"] for w in res["words"]}
    assert picked == {"dueword", "newword"}
    assert all("zh" in w and "phonetic" in w for w in res["words"])


def test_match_target_words_inflections():
    text = (
        "We analyzed the data carefully while analyzing trends. "
        "She studies hard and studied abroad. They stopped talking and ran faster, "
        "making a bigger impact than the happiest team."
    )
    res = output_loop.match_target_words(
        text,
        ["analyze", "study", "stop", "big", "happy", "missingword"],
    )
    used = {u["word"]: u["forms"] for u in res["usedTargetWords"]}
    assert used["analyze"] == ["analyzed", "analyzing"]
    assert used["study"] == ["studies", "studied"]
    assert used["stop"] == ["stopped"]
    assert used["big"] == ["bigger"]
    assert used["happy"] == ["happiest"]
    assert res["missedTargetWords"] == ["missingword"]


def test_writing_and_speaking_include_target_word_matches(monkeypatch):
    fake_writing_reply = json.dumps({
        "overall": 7.0,
        "criteria": [{"name": "Task Response", "band": 7.0, "comment": "Good"}],
        "summary": "Clear",
        "strengths": ["Clear"],
        "improve": [],
        "corrections": [],
        "vocabulary": [],
        "structure": "Good",
        "rewrite": "Rewrite",
    })
    monkeypatch.setattr(translate, "chat", lambda *a, **kw: fake_writing_reply)

    w_out = writing.mark(
        "task2",
        "Discuss technology.",
        "Technology has analyzed our habits effectively.",
        settings=None,
        lang="zh-CN",
        target_words=["analyze", "resilient"],
    )
    assert [u["word"] for u in w_out["usedTargetWords"]] == ["analyze"]
    assert w_out["usedTargetWords"][0]["matched"] == "analyzed"
    assert w_out["missedTargetWords"] == ["resilient"]

    fake_speaking_reply = json.dumps({
        "overall": 6.5,
        "criteria": [{"name": "Fluency and Coherence", "band": 6.5, "comment": "ok"}],
        "strengths": [],
        "improve": [],
        "corrections": [],
        "vocabulary": [],
        "sample": "Sample.",
    })
    monkeypatch.setattr(translate, "chat", lambda *a, **kw: fake_speaking_reply)
    s_out = speaking.feedback(
        1,
        "Do you like reading?",
        "Yes, I am analyzing new books every week.",
        {},
        settings=None,
        lang="zh-CN",
        target_words=["analyze", "ephemeral"],
    )
    assert [u["word"] for u in s_out["usedTargetWords"]] == ["analyze"]
    assert s_out["missedTargetWords"] == ["ephemeral"]


def test_output_http_endpoints_targets_and_reward(tmp_path, monkeypatch):
    vocab_file = tmp_path / "words.json"
    sents_file = tmp_path / "sentences.json"
    monkeypatch.setattr(words, "path", lambda: vocab_file)
    monkeypatch.setattr(words, "sentences_path", lambda: sents_file)

    words.add({"en": "analyze", "zh": "分析", "phonetic": "ˈænəlaɪz", "type": "word"}, "article")
    words.set_known("knownone", True)
    words.add_sentence({"text": "Practice makes perfect.", "zh": "熟能生巧。"})

    class AppStub:
        dic = {}

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(AppStub()))
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"
    try:
        with urllib.request.urlopen(f"{base}/api/output/targets?limitWords=5&limitSentences=2") as r:
            data = json.loads(r.read().decode("utf-8"))
        assert [w["en"] for w in data["words"]] == ["analyze"]
        assert len(data["sentences"]) == 1

        req = urllib.request.Request(
            f"{base}/api/output/reward",
            data=json.dumps({"words": ["analyze", "knownone", "unknown"], "key": "writingReward:test"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req) as r:
            reward_res = json.loads(r.read().decode("utf-8"))
        assert reward_res["ok"] is True
        assert reward_res["rewarded"] == ["analyze"]

        rec = words.find(words.load(), "analyze")
        assert rec["srs"]["reps"] == 1
        assert rec["srs"]["ivl"] == 1
        assert rec["srs"]["due"] > time.time()

        duplicate = urllib.request.Request(
            f"{base}/api/output/reward",
            data=json.dumps({"words": ["analyze"], "key": "writingReward:test"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(duplicate) as r:
            duplicate_res = json.loads(r.read().decode("utf-8"))
        assert duplicate_res["rewarded"] == []
        assert words.find(words.load(), "analyze")["srs"]["reps"] == 1
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_reward_key_bounded_window_and_legacy_compat(tmp_path, monkeypatch):
    vocab_file = tmp_path / "words.json"
    monkeypatch.setattr(words, "path", lambda: vocab_file)
    words.add({"en": "bounded", "zh": "有界", "type": "word"}, "article")

    assert words.grade_reward([("bounded", "good")], "k1") == ["bounded"]
    assert words.grade_reward([("bounded", "good")], "k1") == []
    assert words.find(words.load(), "bounded")["srs"]["reps"] == 1

    for i in range(2, 22):
        assert words.grade_reward([("bounded", "good")], f"k{i}") == ["bounded"]
    keys = words.find(words.load(), "bounded")["reward_keys"]
    assert len(keys) == 20 and keys[0] == "k21" and "k1" not in keys
    assert words.grade_reward([("bounded", "good")], "k1") == ["bounded"]

    before = words.find(words.load(), "bounded")["srs"]["reps"]
    assert words.grade_reward([("bounded", "good")], "") == ["bounded"]
    assert words.grade_reward([("bounded", "good")], "") == ["bounded"]
    assert words.find(words.load(), "bounded")["srs"]["reps"] == before + 2
