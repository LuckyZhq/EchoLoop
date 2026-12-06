"""Tests for subtitle smart merging, 3-tier translation fallback, and retranslation."""
import json
import time
from pathlib import Path

from echoloop import media, pipeline, sentence, translate
from echoloop.settings import TranslationSettings


# ------------------------------------------------------------------ 1. Subtitle merging & word timestamps

def test_merge_fragments_and_preserve_abbreviations_and_decimals():
    cues = [
        {"start": 0.0, "end": 1.2, "text": "Dr. Smith visited the U.S."},
        {"start": 1.3, "end": 2.4, "text": "yesterday, e.g. to check"},
        {"start": 2.5, "end": 3.6, "text": "the 3.14 ratio."},
        {"start": 3.8, "end": 5.0, "text": "It worked well!"},
    ]
    merged = sentence.merge_subtitle_cues(cues)
    assert len(merged) == 2
    assert merged[0]["text"] == "Dr. Smith visited the U.S. yesterday, e.g. to check the 3.14 ratio."
    assert merged[1]["text"] == "It worked well!"


def test_merge_splits_on_long_pause_gap():
    cues = [
        {"start": 0.0, "end": 1.0, "text": "First part without period"},
        {"start": 2.5, "end": 3.5, "text": "second part after pause"},
    ]
    merged = sentence.merge_subtitle_cues(cues, pause_gap=1.2)
    assert len(merged) == 2
    assert merged[0]["text"] == "First part without period"
    assert merged[1]["text"] == "second part after pause"


def test_merge_splits_long_unpunctuated_line_at_soft_break():
    cues = [
        {
            "start": 0.0,
            "end": 10.0,
            "text": (
                "We started early in the morning to prepare everything for the journey, "
                "and everyone brought their own equipment because the weather forecast "
                "predicted heavy rain later that afternoon"
            ),
        }
    ]
    merged = sentence.merge_subtitle_cues(cues, max_words=20, max_chars=130, max_duration=12.0)
    assert len(merged) >= 2
    assert merged[0]["text"].endswith(",") or merged[1]["text"].startswith("because") or merged[1]["text"].startswith("and")
    for c in merged:
        assert len(c["text"].split()) <= 20
        assert len(c["text"]) <= 130


def test_merge_cleans_noise_and_dedups_rolling_overlap():
    cues = [
        {"start": 0.0, "end": 1.5, "text": "[Music] >> Hello &amp; welcome&nbsp;to"},
        {"start": 1.4, "end": 2.8, "text": "welcome to the show (Applause)"},
        {"start": 2.9, "end": 3.5, "text": "[Laughter]"},
    ]
    merged = sentence.merge_subtitle_cues(cues)
    assert len(merged) == 1
    assert merged[0]["text"] == "Hello & welcome to the show"


def test_merge_interpolates_word_timestamps_monotonically():
    cues = [{"start": 1.0, "end": 4.0, "text": "Hello world from EchoLoop."}]
    merged = sentence.merge_subtitle_cues(cues)
    assert len(merged) == 1
    cue = merged[0]
    words = cue["words"]
    assert len(words) == 4
    prev_start = 0.0
    for w in words:
        assert cue["start"] <= w["start"] <= w["end"] <= cue["end"]
        assert w["start"] >= prev_start
        prev_start = w["start"]
    assert len(cue["wt"]) == 4


# ------------------------------------------------------------------ 2. 3-tier translation fallback

def _api_settings():
    return TranslationSettings(engine="api", provider="deepseek", api_key="k", base_url="https://x.test/v1", model="m1")


def test_fallback_l1_llm_success(monkeypatch):
    cues = [{"start": 0.0, "end": 1.0, "text": "Hello world."}]

    def fake_batch(lines, settings, lang="zh-CN"):
        return [("你好世界。", [["Hello", "你好"], ["world", "世界"]])]

    monkeypatch.setattr(translate, "translate_batch_aligned", fake_batch)
    res = translate.translate_cues_with_fallback(cues, settings=_api_settings(), lang="zh-CN")
    assert res["translation_status"] == "llm"
    assert res["translation_fallback_reason"] == ""
    assert res["translation_mode_used"] == "api"
    assert cues[0]["zh"] == "你好世界。"


def test_fallback_l1_fail_to_l2_local_success(monkeypatch):
    cues = [{"start": 0.0, "end": 1.0, "text": "Hello world."}]
    logs = []

    def fail_batch(lines, settings, lang="zh-CN"):
        raise translate.TranslationError("API timeout", retryable=False)

    def fake_local(texts, lang="zh-CN", progress=None, log=lambda m: None):
        return [("你好，世界。", False) for _ in texts]

    monkeypatch.setattr(translate, "translate_batch_aligned", fail_batch)
    monkeypatch.setattr(translate, "translate_local", fake_local)
    res = translate.translate_cues_with_fallback(cues, settings=_api_settings(), log=logs.append, lang="zh-CN")
    assert res["translation_status"] == "local"
    assert res["translation_mode_used"] == "local"
    assert "API timeout" in res["translation_fallback_reason"]
    assert cues[0]["zh"] == "你好，世界。"
    assert any("已自动改用本地翻译完成导入" in m for m in logs)


def test_fallback_l1_partial_fail_to_partial_local(monkeypatch):
    cues = [{"start": float(i), "end": float(i + 1), "text": f"Sentence {i}."} for i in range(12)]

    def partial_batch(lines, settings, lang="zh-CN"):
        if "Sentence 0." in lines:
            return [(f"句子 {i}。", []) for i in range(len(lines))]
        raise translate.TranslationError("Rate limit", retryable=False)

    def fake_local(texts, lang="zh-CN", progress=None, log=lambda m: None):
        return [(f"本地 {t}", False) for t in texts]

    monkeypatch.setattr(translate, "translate_batch_aligned", partial_batch)
    monkeypatch.setattr(translate, "translate_local", fake_local)
    res = translate.translate_cues_with_fallback(cues, settings=_api_settings(), lang="zh-CN")
    assert res["translation_status"] == "partial_local"
    assert res["translator"] == "api+local"
    assert cues[0]["zh"] == "句子 0。"
    assert cues[10]["zh"].startswith("本地 ")


def test_pipeline_import_l3_both_fail_keeps_english_and_annotations(tmp_path, monkeypatch):
    lib_dir = tmp_path / "library"
    monkeypatch.setattr(pipeline, "LIBRARY_DIR", lib_dir)
    monkeypatch.setattr(pipeline, "load_settings", _api_settings)
    monkeypatch.setattr(pipeline, "learner_language", lambda: "zh-CN")
    monkeypatch.setattr(media, "probe", lambda url, log: {"id": "vid1", "title": "Test Vid", "duration": 5.0})
    monkeypatch.setattr(media, "video_key", lambda info: "vid1")

    def fake_download(url, out_dir, quality, log, progress, info=None):
        out_dir.mkdir(parents=True, exist_ok=True)
        vid_file = out_dir / "video.mp4"
        vid_file.write_bytes(b"mp4")
        return vid_file, None

    monkeypatch.setattr(media, "download", fake_download)
    monkeypatch.setattr(
        media,
        "get_cues",
        lambda v, s, log, p: ([{"start": 0.0, "end": 2.0, "text": "This is a test sentence."}], "whisper"),
    )
    monkeypatch.setattr(
        translate,
        "translate_batch_aligned",
        lambda *a, **k: (_ for _ in ()).throw(translate.TranslationError("Key invalid", retryable=False)),
    )
    monkeypatch.setattr(
        translate,
        "translate_local",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("Argos model missing")),
    )

    from echoloop import annotate
    monkeypatch.setattr(annotate, "annotate_cues", lambda cues, dic, progress=None, lang="zh-CN": [c.setdefault("marks", []) for c in cues])

    pipe = pipeline.Pipeline(dictionary=None)
    job = pipe.submit("https://example.com/v")
    deadline = time.time() + 5.0
    while job.stage not in ("done", "error") and time.time() < deadline:
        time.sleep(0.02)

    assert job.stage == "done"
    assert job.translation_status == "none"
    assert job.translation_fallback_reason
    saved = json.loads((lib_dir / "vid1" / "data.json").read_text(encoding="utf-8"))
    assert saved["translation_status"] == "none"
    assert saved["translation_fallback_reason"]
    assert saved["cues"][0]["text"] == "This is a test sentence."
    assert saved["cues"][0]["zh"] == ""
    assert "marks" in saved["cues"][0]


# ------------------------------------------------------------------ 3. Retranslate pipeline

def test_retranslate_none_video_without_redownload_or_asr(tmp_path, monkeypatch):
    lib_dir = tmp_path / "library"
    vdir = lib_dir / "v_none"
    vdir.mkdir(parents=True)
    data = {
        "id": "v_none",
        "title": "English Only",
        "video": "video.mp4",
        "subtitleSource": "subtitles",
        "translator": "none",
        "translation_status": "none",
        "translation_fallback_reason": "Argos missing",
        "translation_mode_used": "none",
        "lang": "zh-CN",
        "cues": [{"i": 0, "start": 0.0, "end": 2.0, "text": "Hello world.", "zh": "", "marks": [], "notes": {}}],
    }
    (vdir / "data.json").write_text(json.dumps(data), encoding="utf-8")

    monkeypatch.setattr(pipeline, "LIBRARY_DIR", lib_dir)
    monkeypatch.setattr(pipeline, "load_settings", lambda: TranslationSettings(engine="local"))
    monkeypatch.setattr(pipeline, "learner_language", lambda: "zh-CN")
    monkeypatch.setattr(media, "download", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not download")))
    monkeypatch.setattr(media, "get_cues", lambda *a, **k: (_ for _ in ()).throw(AssertionError("should not run ASR")))
    monkeypatch.setattr(translate, "translate_local", lambda texts, lang="zh-CN", progress=None, log=None: [("你好世界。", False)])

    pipe = pipeline.Pipeline(dictionary=None)
    job = pipe.retranslate("v_none")
    deadline = time.time() + 5.0
    while job.stage not in ("done", "error") and time.time() < deadline:
        time.sleep(0.02)

    assert job.stage == "done"
    updated = json.loads((vdir / "data.json").read_text(encoding="utf-8"))
    assert updated["translation_status"] == "local"
    assert updated["translation_fallback_reason"] == ""
    assert updated["translation_mode_used"] == "local"
    assert updated["cues"][0]["zh"] == "你好世界。"
