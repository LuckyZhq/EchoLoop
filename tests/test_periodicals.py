"""Tests for two-stage periodical RSS sync, on-demand article extraction, cleaning, and .webp image caching."""
from __future__ import annotations

import json
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image

from echoloop import periodicals, reading


def _make_png_bytes(width: int = 1600, height: int = 900) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color=(40, 120, 200)).save(buf, format="PNG")
    # Pad slightly if needed so size >= 2048 bytes
    data = buf.getvalue()
    if len(data) < 2500:
        img = Image.new("RGB", (width, height))
        px = img.load()
        for x in range(0, width, 4):
            for y in range(0, height, 4):
                px[x, y] = ((x * 7) % 255, (y * 11) % 255, ((x + y) * 3) % 255)
        buf = BytesIO()
        img.save(buf, format="PNG")
        data = buf.getvalue()
    return data


def test_sync_preserves_legacy_classic_and_custom_articles(tmp_path, monkeypatch):
    art_dir = tmp_path / "articles"
    monkeypatch.setattr(reading, "ARTICLES_DIR", art_dir)
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(periodicals, "SOURCES", [])

    for aid, payload in (
        ("a111111111111", {"id": "a111111111111", "graded": "cet4-test", "section": "periodical", "cues": []}),
        ("a222222222222", {"id": "a222222222222", "section": "custom", "title": "My Note", "cues": []}),
        ("a333333333333", {"id": "a333333333333", "classicManaged": True, "section": "classic", "cues": []}),
    ):
        d = art_dir / aid
        d.mkdir(parents=True)
        (d / "data.json").write_text(json.dumps(payload), encoding="utf-8")

    periodicals.sync_feeds(force=True)
    assert (art_dir / "a111111111111").exists()
    assert (art_dir / "a222222222222").exists()
    assert (art_dir / "a333333333333").exists()


def test_stage1_sync_filters_npr_and_deduplicates(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "data")

    npr_rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>NPR</title>
      <item><title>Up First briefing: daily news</title><link>https://www.npr.org/2026/11/27/up-first-briefing</link><description>Briefing</description></item>
      <item><title>Podcast: morning show</title><link>https://www.npr.org/2026/11/27/podcast-1</link><description>Podcast</description></item>
      <item><title>Global climate talks reach milestone</title><link>https://www.npr.org/2026/11/27/climate-talks</link><description>&lt;p&gt;Delegates agreed on a new target .&lt;/p&gt;</description></item>
    </channel></rss>"""

    monkeypatch.setattr(
        periodicals,
        "SOURCES",
        [
            {
                "id": "npr",
                "source_name": "NPR",
                "category": "国际与时政",
                "feed_url": "https://feeds.npr.org/1001/rss.xml",
                "strategy": "trafilatura",
                "skip_keywords": ["newsletter", "up-first", "podcast", "video"],
                "clean_npr": True,
            }
        ],
    )
    calls = []

    def fake_get(url, timeout=15, headers=None):
        calls.append(url)
        return SimpleNamespace(status_code=200, text=npr_rss, content=npr_rss.encode(), headers={"content-type": "application/xml"})

    monkeypatch.setattr(periodicals, "_cffi_get", fake_get)

    res1 = periodicals.sync_feeds(force=True)
    assert res1["added"] == 1
    assert res1["total"] == 1
    assert calls == ["https://feeds.npr.org/1001/rss.xml"]

    ov = periodicals.overview()
    assert len(ov["periodicals"]) == 1
    item = ov["periodicals"][0]
    assert item["contentCached"] is False
    assert item["fetchStatus"] == "meta_only"
    assert item["wordCount"] == 0
    assert item["summary"] == "Delegates agreed on a new target."

    # Second sync deduplicates existing URL
    res2 = periodicals.sync_feeds(force=True)
    assert res2["added"] == 0
    assert res2["total"] == 1


def test_clean_paragraphs_rules():
    src_npr = {"clean_npr": True}
    paras = [
        "Anxiety",
        "Sample Title Here",
        "First real paragraph with space before comma , and period .",
        "Second real paragraph with enough content.",
        "This newsletter was edited by Jane Doe.",
        "Copyright 2026 NPR. All rights reserved.",
    ]
    cleaned, removed_head = periodicals._clean_paragraphs(paras, "Sample Title Here", src_npr)
    assert removed_head == 2
    assert cleaned == [
        "First real paragraph with space before comma, and period.",
        "Second real paragraph with enough content.",
    ]

    src_pt = {"clean_psychology_today": True}
    pt_paras = ["Body one.", "Body two.", "Body three.", "References", "Smith, J. (2025). Study."]
    pt_cleaned, pt_removed = periodicals._clean_paragraphs(pt_paras, "Other Title", src_pt)
    assert pt_removed == 0 and pt_cleaned == ["Body one.", "Body two.", "Body three."]

    src_conv = {"clean_conversation": True}
    conv_paras = ["Analysis one.", "Analysis two.", "Jane Doe receives funding from Example Foundation."]
    conv_cleaned, conv_removed = periodicals._clean_paragraphs(conv_paras, "Other Title", src_conv)
    assert conv_removed == 0 and conv_cleaned == ["Analysis one.", "Analysis two."]


def test_parse_published_uses_utc_timegm():
    import time
    st = time.strptime("2026-11-27 00:00:00", "%Y-%m-%d %H:%M:%S")
    date_str, ts = periodicals._parse_published(SimpleNamespace(published_parsed=st))
    assert date_str == "2026-11-27"
    assert ts == 1795737600


def test_trim_uncached_per_source_keeps_cached_and_latest_uncached():
    items = {}
    for i in range(35):
        items[f"a{i:012d}"] = {
            "id": f"a{i:012d}",
            "source_id": "npr",
            "published_ts": i,
            "content_cached": i == 0,
            "rss_content_html": "<p>old</p>",
            "content_paragraphs": ["p"],
        }
    trimmed = periodicals._trim_uncached_per_source(items, limit=30)
    assert "a000000000000" in trimmed
    assert trimmed["a000000000000"]["rss_content_html"] == ""
    assert "content_paragraphs" not in trimmed["a000000000000"]
    uncached = [v for v in trimmed.values() if not v["content_cached"]]
    assert len(uncached) == 30
    assert min(v["published_ts"] for v in uncached) == 5


def test_failed_fetch_reports_timeout_without_article_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(periodicals, "SOURCES", [{"id": "test", "strategy": "trafilatura"}])
    aid = periodicals.article_id_for_url("https://example.com/article")
    periodicals._save_index({aid: {
        "id": aid, "source_id": "test", "title": "Test", "source_name": "Example",
        "category": "news", "source_url": "https://example.com/article", "content_cached": False,
    }})

    def timeout(*args, **kwargs):
        raise TimeoutError("timed out")

    monkeypatch.setattr(periodicals, "_cffi_get", timeout)
    with pytest.raises(TimeoutError):
        periodicals.fetch_and_cache_article(aid, dic=None)
    assert reading.load_article(aid) is None
    assert periodicals.uncached_stub(aid)["error_reason"] == "timeout"
    assert periodicals.uncached_stub(aid)["content_status"] == "failed"


def test_concurrent_fetches_share_failure(monkeypatch):
    entered = threading.Event()
    release = threading.Event()
    waiting = threading.Event()
    calls = []

    class TrackedFuture(Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout)

    def fail(aid, dic, force):
        calls.append(aid)
        entered.set()
        assert release.wait(5)
        raise TimeoutError("timed out")

    monkeypatch.setattr(periodicals, "_fetch_and_cache_article", fail)
    monkeypatch.setattr(periodicals, "Future", TrackedFuture)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(periodicals.fetch_and_cache_article, "test", None)
        assert entered.wait(5)
        second = pool.submit(periodicals.fetch_and_cache_article, "test", None)
        assert waiting.wait(5)
        release.set()
        for result in (first, second):
            with pytest.raises(TimeoutError):
                result.result()
    assert calls == ["test"]


def test_manual_content_preserves_raw_article_and_rejects_overwrite(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(reading, "split_sentences", lambda text: [{"i": 0, "p": 0, "text": text}])
    monkeypatch.setattr("echoloop.pipeline.learner_language", lambda: "zh-CN")
    aid = periodicals.article_id_for_url("https://example.com/manual")
    periodicals._save_index({aid: {
        "id": aid, "title": "Test", "source_name": "Example", "source_url": "https://example.com/manual",
        "category": "news", "content_cached": False,
    }})
    article = periodicals.save_manual_content(aid, "An English paragraph.")
    assert article["content_status"] == "raw_ready"
    assert reading.load_article(aid)["cues"][0]["text"] == "An English paragraph."
    with pytest.raises(ValueError, match="已有正文"):
        periodicals.save_manual_content(aid, "Other content.")
    assert reading.load_article(aid)["cues"][0]["text"] == "An English paragraph."


def test_images_are_localized_without_blocking_raw_content(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "data")
    aid = "a123456789abc"
    reading.save_article({
        "id": aid, "section": "periodical", "content_status": "raw_ready",
        "cues": [{"i": 0, "p": 0, "text": "The original."}],
        "images_pending": True, "imageRevision": "test",
        "imageSources": {"cover": "https://example.com/image.jpg", "inline": []},
    })
    entered, release = threading.Event(), threading.Event()

    def download(url, target):
        entered.set()
        assert release.wait(5)
        return False

    monkeypatch.setattr(periodicals, "_download_and_compress_webp", download)
    try:
        periodicals.schedule_images(aid)
        assert entered.wait(5)
        assert reading.load_article(aid)["cues"][0]["text"] == "The original."
        assert reading.load_article(aid)["images_pending"]
    finally:
        release.set()
    periodicals._image_pool.submit(lambda: None).result(timeout=10)
    assert not reading.load_article(aid)["images_pending"]


def test_stage2_fetch_compresses_webp_and_hits_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(periodicals, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr(
        periodicals,
        "SOURCES",
        [
            {
                "id": "guardian_tech",
                "source_name": "The Guardian",
                "category": "科技与生活",
                "feed_url": "https://www.theguardian.com/uk/technology/rss",
                "strategy": "trafilatura",
            }
        ],
    )

    url = "https://www.theguardian.com/technology/2026/nov/27/sample-ai-story"
    aid = periodicals.article_id_for_url(url)
    periodicals._save_index({
        aid: {
            "id": aid,
            "source_id": "guardian_tech",
            "title": "Sample AI Story",
            "source_name": "The Guardian",
            "category": "科技与生活",
            "source_url": url,
            "published_at": "2026-11-27",
            "published_ts": 1795700000,
            "summary": "Short summary",
            "cover_image_url": "https://i.guim.co.uk/thumb.jpg?width=140",
            "cover_image_local": None,
            "content_cached": False,
            "word_count": 0,
            "content_paragraphs": [],
            "inline_images": [],
            "fetch_status": "meta_only",
            "last_error": "",
            "rss_content_html": "",
        }
    })

    png_bytes = _make_png_bytes(1600, 900)
    html = """<html><head>
      <meta property="og:image" content="https://cdn.example.com/hero.png">
    </head><body><article>
      <p>Sample AI Story</p>
      <p>Researchers have unveiled a new generation of compact language models designed to run locally on laptops and phones without relying on cloud servers. The shift promises lower latency, predictable offline availability, and stronger privacy protections for everyday users across both consumer and enterprise software.</p>
      <figure><img src="https://cdn.example.com/inline1.png" alt="Chip diagram"><figcaption>Local chip architecture .</figcaption></figure>
      <p>In benchmark tests across dozens of consumer devices, the quantized models maintained high accuracy while cutting memory consumption in half. Engineers noted that careful pruning and distillation preserved reasoning quality even on modest hardware without specialized accelerators.</p>
      <p>Industry analysts expect on-device inference to become standard across productivity software over the next two years, reshaping how personal assistants operate offline while reducing recurring server costs for independent developers and large technology companies alike.</p>
    </article></body></html>"""

    fetch_calls = []

    def fake_get(req_url, timeout=15, headers=None):
        fetch_calls.append(req_url)
        if req_url.endswith(".png"):
            return SimpleNamespace(status_code=200, text="", content=png_bytes, headers={"content-type": "image/png"})
        return SimpleNamespace(status_code=200, text=html, content=html.encode(), headers={"content-type": "text/html"})

    monkeypatch.setattr(periodicals, "_cffi_get", fake_get)
    monkeypatch.setattr("echoloop.translate.translate_cues", lambda cues, *a, **kw: (
        [c.setdefault("zh", "译文") for c in cues], "local")[1])
    monkeypatch.setattr("echoloop.annotate.annotate_cues", lambda cues, *a, **kw: None)
    monkeypatch.setattr("echoloop.meanings.fill_notes", lambda *a, **kw: None)
    monkeypatch.setattr(reading, "ensure_article_annotation", lambda data, dic: data)

    article = periodicals.fetch_and_cache_article(aid, dic=None)
    assert article["content_status"] == "raw_ready"
    assert article["cues"]
    periodicals._image_pool.submit(lambda: None).result(timeout=30)
    article = reading.load_article(aid)
    assert not article["images_pending"]
    assert article["section"] == "periodical"
    assert article["wordCount"] > 50
    assert article["coverImageLocal"].startswith(f"/media/periodicals/{aid}/")
    assert len(article["inlineImages"]) == 1
    assert article["inlineImages"][0]["caption"] == "Local chip architecture."

    cover_path = periodicals.image_file_path(aid, article["coverImageLocal"].rsplit("/", 1)[1])
    assert cover_path is not None and cover_path.is_file()
    with Image.open(cover_path) as im:
        assert im.format == "WEBP"
        assert im.width <= 1200

    # Second call hits local cache with zero network requests
    fetch_calls.clear()
    cached = periodicals.fetch_and_cache_article(aid, dic=None)
    assert fetch_calls == []
    assert cached["id"] == aid
    stored = periodicals.get_meta(aid)
    assert "content_paragraphs" not in stored
    assert stored["rss_content_html"] == ""
