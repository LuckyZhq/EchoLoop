import io
import json
import threading
import time
from urllib.error import HTTPError, URLError

import pytest

from echoloop import book_catalog


class _FakeResponse:
    def __init__(self, body, status=200):
        self._body = body.encode("utf-8") if isinstance(body, str) else body
        self.status = status

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture(autouse=True)
def reset_catalog_state():
    book_catalog._reset_state_for_tests()
    yield
    book_catalog._reset_state_for_tests()


def test_search_providers_parse_fields(monkeypatch):
    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if "openlibrary.org/search.json" in url:
            return _FakeResponse(json.dumps({
                "docs": [{
                    "key": "/works/OL66554W",
                    "title": "Pride and Prejudice",
                    "author_name": ["Jane Austen"],
                    "first_publish_year": 1813,
                    "language": ["eng"],
                    "publisher": ["T. Egerton"],
                    "isbn": ["978-0-14-143951-8"],
                    "cover_i": 12345,
                }]
            }))
        if "googleapis.com/books/v1/volumes" in url:
            return _FakeResponse(json.dumps({
                "items": [{
                    "id": "vol1",
                    "volumeInfo": {
                        "title": "Pride and Prejudice",
                        "authors": ["Jane Austen"],
                        "publisher": "Penguin Classics",
                        "publishedDate": "2002-12-31",
                        "language": "en",
                        "description": "A classic novel of manners.",
                        "categories": ["Fiction"],
                        "industryIdentifiers": [{"type": "ISBN_13", "identifier": "9780141439518"}],
                    },
                }]
            }))
        if "gutendex.com/books/" in url:
            return _FakeResponse(json.dumps({
                "results": [{
                    "id": 1342,
                    "title": "Pride and Prejudice",
                    "authors": [{"name": "Austen, Jane"}],
                    "translators": [{"name": "Test Translator"}],
                    "languages": ["en"],
                    "subjects": ["England -- Fiction"],
                }]
            }))
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)

    ol = book_catalog.search_open_library(title="Pride and Prejudice", author="Jane Austen")
    assert len(ol) == 1
    assert ol[0]["firstPublishedYear"] == 1813
    assert ol[0]["isbns"] == ["9780141439518"]

    gb = book_catalog.search_google_books(title="Pride and Prejudice", author="Jane Austen")
    assert len(gb) == 1
    assert gb[0]["publisher"] == "Penguin Classics"
    assert gb[0]["editionDate"] == "2002-12-31"

    gx = book_catalog.search_gutendex(title="Pride and Prejudice", author="Jane Austen", language="en")
    assert len(gx) == 1
    assert gx[0]["translators"] == ["Test Translator"]


def test_http_errors_timeouts_and_invalid_json(monkeypatch):
    def raise_timeout(req, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(book_catalog, "urlopen", raise_timeout)
    payload, meta = book_catalog._http_get_json("https://example.com", provider="google_books")
    assert payload is None
    assert meta["status"] == "unavailable"

    def raise_url_err(req, timeout=None):
        raise URLError("DNS lookup failed")

    monkeypatch.setattr(book_catalog, "urlopen", raise_url_err)
    _, meta = book_catalog._http_get_json("https://example.com", provider="google_books")
    assert meta["status"] == "unavailable"

    def raise_429(req, timeout=None):
        raise HTTPError(req.full_url, 429, "Too Many Requests", {}, io.BytesIO(b""))

    monkeypatch.setattr(book_catalog, "urlopen", raise_429)
    _, meta = book_catalog._http_get_json("https://example.com", provider="google_books")
    assert meta["status"] == "rate_limited"
    assert meta["httpStatus"] == 429

    # Subsequent call during cooldown must not hit network
    called = False

    def should_not_run(req, timeout=None):
        nonlocal called
        called = True
        return _FakeResponse("{}")

    monkeypatch.setattr(book_catalog, "urlopen", should_not_run)
    _, meta = book_catalog._http_get_json("https://example.com", provider="google_books")
    assert not called
    assert meta["status"] == "rate_limited"

    def raise_503(req, timeout=None):
        raise HTTPError(req.full_url, 503, "Service Unavailable", {}, io.BytesIO(b""))

    monkeypatch.setattr(book_catalog, "urlopen", raise_503)
    _, meta = book_catalog._http_get_json("https://example.com", provider="gutendex")
    assert meta["status"] == "unavailable"
    assert meta["httpStatus"] == 503

    monkeypatch.setattr(book_catalog, "urlopen", lambda req, timeout=None: _FakeResponse("not-json"))
    _, meta = book_catalog._http_get_json("https://example.com", provider="gutendex")
    assert meta["status"] == "invalid_response"

    monkeypatch.setattr(book_catalog, "urlopen", lambda req, timeout=None: _FakeResponse("[]"))
    _, meta = book_catalog._http_get_json("https://example.com", provider="gutendex")
    assert meta["status"] == "invalid_response"


def test_matching_preserves_epub_and_separates_work_vs_edition(monkeypatch):
    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if "openlibrary.org/search.json" in url:
            return _FakeResponse(json.dumps({
                "docs": [
                    {
                        "key": "/works/OL1W",
                        "title": "Crime and Punishment",
                        "author_name": ["Someone Else"],
                        "first_publish_year": 1999,
                    },
                    {
                        "key": "/works/OL2W",
                        "title": "Crime and Punishment",
                        "author_name": ["Fyodor Dostoevsky"],
                        "first_publish_year": 1866,
                        "publisher": ["OL Publisher"],
                        "isbn": ["9780143058144"],
                    },
                ]
            }))
        if "openlibrary.org/works/OL2W.json" in url:
            return _FakeResponse(json.dumps({
                "original_languages": [{"key": "/languages/rus"}]
            }))
        if "googleapis.com/books/v1/volumes" in url:
            return _FakeResponse(json.dumps({
                "items": [{
                    "volumeInfo": {
                        "title": "Crime and Punishment",
                        "authors": ["Fyodor Dostoevsky"],
                        "publisher": "Google Publisher",
                        "publishedDate": "2003",
                        "language": "en",
                        "description": "Google description",
                    }
                }]
            }))
        if "gutendex.com/books/" in url:
            return _FakeResponse(json.dumps({
                "results": [{
                    "id": 2554,
                    "title": "Crime and Punishment",
                    "authors": [{"name": "Dostoevsky, Fyodor"}],
                    "translators": [{"name": "Constance Garnett"}],
                    "languages": ["en"],
                }]
            }))
        raise AssertionError(url)

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)

    manifest = {
        "id": "b" + "a" * 32,
        "title": "Crime and Punishment",
        "author": "Fyodor Dostoevsky",
        "language": "en",
        "description": "",
        "metadata": {
            "publisher": "EPUB Publisher",
            "editionDate": "",
            "isbn": "9780143058144",
            "firstPublishedYear": None,
            "originalLanguage": "",
            "translator": "",
            "subjects": [],
            "fieldSources": {"publisher": "epub", "isbn": "epub"},
            "status": "pending",
            "checkedAt": None,
        },
    }
    updated, changed = book_catalog.enrich_manifest_dict(manifest)
    assert changed
    meta = updated["metadata"]
    assert meta["publisher"] == "EPUB Publisher"
    assert meta["fieldSources"]["publisher"] == "epub"
    assert meta["firstPublishedYear"] == 1866
    assert meta["editionDate"] == "2003"
    assert meta["originalLanguage"] == "ru"
    assert meta["translator"] == "Constance Garnett"
    assert updated["description"] == "Google description"


def test_title_only_mismatch_not_merged(monkeypatch):
    monkeypatch.setattr(book_catalog, "urlopen", lambda req, timeout=None: _FakeResponse(json.dumps({
        "docs": [{
            "key": "/works/OL999W",
            "title": "The Metamorphosis",
            "author_name": ["Different Author"],
            "first_publish_year": 2010,
        }],
        "items": [],
        "results": [],
    })))
    manifest = {
        "id": "b" + "c" * 32,
        "title": "The Metamorphosis",
        "author": "Franz Kafka",
        "language": "en",
        "description": "",
        "metadata": {"status": "pending"},
    }
    updated, _ = book_catalog.enrich_manifest_dict(manifest)
    assert updated["metadata"]["firstPublishedYear"] is None


def test_google_books_published_date_never_sets_first_published_year(monkeypatch):
    def fake_urlopen(req, timeout=None):
        if "openlibrary.org" in req.full_url:
            return _FakeResponse(json.dumps({"docs": []}))
        if "googleapis.com" in req.full_url:
            return _FakeResponse(json.dumps({
                "items": [{
                    "volumeInfo": {
                        "title": "Emma",
                        "authors": ["Jane Austen"],
                        "publishedDate": "2015-05-01",
                        "language": "en",
                    }
                }]
            }))
        return _FakeResponse(json.dumps({"results": []}))

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    manifest = {
        "id": "b" + "d" * 32,
        "title": "Emma",
        "author": "Jane Austen",
        "language": "en",
        "description": "",
        "metadata": {"status": "pending"},
    }
    updated, _ = book_catalog.enrich_manifest_dict(manifest)
    assert updated["metadata"]["firstPublishedYear"] is None
    assert updated["metadata"]["editionDate"] == "2015-05-01"


def test_query_cache_and_concurrent_health_check(monkeypatch):
    calls = {"ol": 0, "gb": 0, "gx": 0}
    barrier = threading.Barrier(3)

    def fake_urlopen(req, timeout=None):
        url = req.full_url
        if "openlibrary.org" in url:
            calls["ol"] += 1
            barrier.wait(timeout=2)
            return _FakeResponse(json.dumps({"docs": [{"key": "/works/OL1W", "title": "the"}]}))
        if "googleapis.com" in url:
            calls["gb"] += 1
            barrier.wait(timeout=2)
            raise TimeoutError("timed out")
        if "gutendex.com" in url:
            calls["gx"] += 1
            barrier.wait(timeout=2)
            return _FakeResponse(json.dumps({"results": [{"id": 1, "title": "the"}]}))
        raise AssertionError(url)

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    # Concurrent barrier proves all 3 health checks execute concurrently and independently
    health = book_catalog.check_health()
    assert len(health["services"]) == 3
    by_id = {item["provider"]: item for item in health["services"]}
    assert by_id["open_library"]["status"] == "available"
    assert by_id["google_books"]["status"] == "unavailable"
    assert by_id["gutendex"]["status"] == "available"

    # Query caching: second identical search reuses cache
    monkeypatch.setattr(book_catalog, "urlopen", lambda req, timeout=None: _FakeResponse(json.dumps({
        "docs": [{"key": "/works/OL1W", "title": "Sense and Sensibility", "author_name": ["Jane Austen"]}]
    })))
    calls["ol"] = 0

    def counted(req, timeout=None):
        calls["ol"] += 1
        return _FakeResponse(json.dumps({
            "docs": [{"key": "/works/OL1W", "title": "Sense and Sensibility", "author_name": ["Jane Austen"]}]
        }))

    monkeypatch.setattr(book_catalog, "urlopen", counted)
    first = book_catalog.search_open_library(title="Sense and Sensibility", author="Jane Austen")
    second = book_catalog.search_open_library(title="Sense and Sensibility", author="Jane Austen")
    assert len(first) == 1 and first == second
    assert calls["ol"] == 1


def test_all_providers_transient_failure_preserves_retryability_and_sets_cooldown(tmp_path, monkeypatch):
    from echoloop import book_importer, reading

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")

    def fail_all(req, timeout=None):
        url = req.full_url
        if "googleapis.com" in url:
            raise HTTPError(url, 429, "Too Many Requests", {}, io.BytesIO(b""))
        raise TimeoutError("timed out")

    monkeypatch.setattr(book_catalog, "urlopen", fail_all)

    manifest = {
        "id": "b" + "e" * 32,
        "revision": "a" + "1" * 31,
        "title": "Persuasion",
        "author": "Jane Austen",
        "language": "en",
        "description": "",
        "chapters": [],
        "metadata": {"status": "pending", "checkedAt": None},
    }
    updated, changed = book_catalog.enrich_manifest_dict(manifest)
    assert changed
    assert updated["metadata"]["status"] == "failed"
    assert updated["metadata"].get("checkedAt") is None
    assert book_catalog.needs_enrichment(updated) is True

    book_id = manifest["id"]
    book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", manifest)
    assert book_catalog.schedule_book_enrichment(book_id) is True

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        with book_catalog._STATE_LOCK:
            if book_id not in book_catalog._inflight_books:
                break
        time.sleep(0.02)

    persisted = book_importer.load_manifest(book_id)
    assert persisted["metadata"]["status"] == "failed"
    assert persisted["metadata"].get("checkedAt") is None
    assert book_catalog.needs_enrichment(persisted) is True
    assert book_id in book_catalog._book_cooldowns
    assert book_catalog.schedule_book_enrichment(book_id) is False


def test_enrich_book_manifest_skips_write_if_deleted_during_fetch(tmp_path, monkeypatch):
    from echoloop import book_importer, reading

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    book_id = "b" + "f" * 32
    manifest = {
        "id": book_id,
        "revision": "a" * 32,
        "title": "Northanger Abbey",
        "author": "Jane Austen",
        "language": "en",
        "description": "",
        "chapters": [],
        "metadata": {"status": "pending", "checkedAt": None},
    }
    manifest_path = book_importer.books_dir() / book_id / "manifest.json"
    book_importer._json_write(manifest_path, manifest)

    def delete_during_fetch(req, timeout=None):
        if manifest_path.exists():
            book_importer.delete_book(book_id)
        if "openlibrary.org" in req.full_url:
            return _FakeResponse(json.dumps({
                "docs": [{"key": "/works/OL1W", "title": "Northanger Abbey", "author_name": ["Jane Austen"], "first_publish_year": 1817}]
            }))
        return _FakeResponse(json.dumps({"items": [], "results": []}))

    monkeypatch.setattr(book_catalog, "urlopen", delete_during_fetch)
    assert book_catalog.enrich_book_manifest(book_id) is False
    assert not manifest_path.exists()
    assert book_importer.load_manifest(book_id) is None


def test_proxy_setting_and_catalog_resolution(tmp_path, monkeypatch):
    from echoloop import settings

    monkeypatch.setattr(settings, "SETTINGS_PATH", tmp_path / "settings.json")

    saved = settings.save_proxy("127.0.0.1:7897")
    assert saved.proxy == "http://127.0.0.1:7897"
    assert settings.load_settings().public()["proxy"] == "http://127.0.0.1:7897"
    assert book_catalog._proxies() == {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}

    saved = settings.save_proxy("socks5://127.0.0.1:7898/")
    assert saved.proxy == "socks5://127.0.0.1:7898"
    assert book_catalog._proxies() == {"http": "socks5://127.0.0.1:7898", "https": "socks5://127.0.0.1:7898"}

    saved = settings.save_proxy("direct")
    assert saved.proxy == "direct"
    assert book_catalog._proxies() == {"http": "", "https": ""}

    saved = settings.save_proxy("")
    assert saved.proxy == ""

    with pytest.raises(ValueError):
        settings.save_proxy("ftp://127.0.0.1:21")


def test_refresh_book_metadata_bypasses_cooldown_and_query_cache(tmp_path, monkeypatch):
    from echoloop import book_importer, config

    monkeypatch.setattr(config, "ARTICLES_DIR", tmp_path / "articles")
    book_id = "b" + "9" * 32
    manifest = {
        "id": book_id,
        "revision": "c" * 32,
        "title": "Jane Eyre",
        "author": "Charlotte Bronte",
        "language": "en",
        "description": "",
        "chapters": [],
        "metadata": {
            "publisher": "EPUB Press",
            "editionDate": "",
            "isbn": "",
            "firstPublishedYear": None,
            "originalLanguage": "",
            "translator": "",
            "subjects": [],
            "fieldSources": {"publisher": "epub"},
            "status": "checked",
            "checkedAt": "2026-11-27T00:00:00+00:00",
        },
    }
    book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", manifest)

    # Seed query cache with empty result and put book in cooldown
    book_catalog._query_cache[("open_library", "title=Jane+Eyre&fields=key%2Ctitle%2Cauthor_name%2Cfirst_publish_year%2Clanguage%2Cpublisher%2Cisbn%2Cedition_key%2Ccover_i&limit=5&author=Charlotte+Bronte")] = (
        time.monotonic() + 600.0,
        [],
    )
    book_catalog._book_cooldowns[book_id] = time.monotonic() + 600.0

    def fake_urlopen(req, timeout=None):
        if "openlibrary.org/search.json" in req.full_url:
            return _FakeResponse(json.dumps({
                "docs": [{
                    "key": "/works/OL10W",
                    "title": "Jane Eyre",
                    "author_name": ["Charlotte Bronte"],
                    "first_publish_year": 1847,
                    "publisher": ["Other Publisher"],
                }]
            }))
        if "openlibrary.org/works/OL10W.json" in req.full_url:
            return _FakeResponse(json.dumps({"original_languages": [{"key": "/languages/eng"}]}))
        return _FakeResponse(json.dumps({"items": [], "results": []}))

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    result = book_catalog.refresh_book_metadata(book_id)
    assert result is not None
    assert result["status"] == "enriched"
    assert set(result["updatedFields"]) >= {"firstPublishedYear", "originalLanguage"}
    assert result["metadata"]["firstPublishedYear"] == 1847
    assert result["metadata"]["originalLanguage"] == "en"
    assert result["metadata"]["publisher"] == "EPUB Press"
    assert book_id not in book_catalog._book_cooldowns


def test_title_search_candidates_when_author_unknown_and_apply_candidate(tmp_path, monkeypatch):
    from echoloop import book_importer, config

    monkeypatch.setattr(config, "ARTICLES_DIR", tmp_path / "articles")
    book_id = "b" + "2" * 32
    manifest = {
        "id": book_id,
        "revision": "c" + "2" * 31,
        "title": "Emma",
        "author": "Unknown",
        "language": "en",
        "description": "",
        "chapters": [],
        "metadata": {
            "publisher": "EPUB Keep",
            "editionDate": "",
            "isbn": "",
            "firstPublishedYear": None,
            "originalLanguage": "",
            "translator": "",
            "subjects": [],
            "fieldSources": {"publisher": "epub"},
            "status": "pending",
            "checkedAt": None,
        },
    }
    book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", manifest)

    def fake_urlopen(req, timeout=None):
        if "openlibrary.org/search.json" in req.full_url:
            return _FakeResponse(json.dumps({
                "docs": [
                    {"key": "/works/OL20W", "title": "Emma", "author_name": ["Jane Austen"], "first_publish_year": 1815, "publisher": ["John Murray"]},
                    {"key": "/works/OL21W", "title": "Emma Bovary", "author_name": ["Gustave Flaubert"], "first_publish_year": 1856},
                ]
            }))
        if "openlibrary.org/works/OL20W.json" in req.full_url:
            return _FakeResponse(json.dumps({"original_languages": [{"key": "/languages/eng"}]}))
        return _FakeResponse(json.dumps({"items": [], "results": []}))

    monkeypatch.setattr(book_catalog, "urlopen", fake_urlopen)
    res = book_catalog.refresh_book_metadata(book_id)
    assert res is not None
    assert res["updatedFields"] == []
    assert len(res["candidates"]) == 2
    assert res["candidates"][0]["title"] == "Emma"

    applied = book_catalog.apply_candidate_metadata(book_id, res["candidates"][0])
    assert applied is not None
    assert applied["status"] == "enriched"
    assert applied["author"] == "Jane Austen"
    assert set(applied["updatedFields"]) >= {"author", "firstPublishedYear", "originalLanguage"}
    assert applied["metadata"]["firstPublishedYear"] == 1815
    assert applied["metadata"]["originalLanguage"] == "en"
    assert applied["metadata"]["publisher"] == "EPUB Keep"

    # Re-selecting a different candidate updates external fields while still protecting EPUB fields
    applied2 = book_catalog.apply_candidate_metadata(book_id, {
        "provider": "open_library",
        "key": "/works/OL20W",
        "title": "Emma",
        "firstPublishedYear": 1816,
        "publisher": "Another Press",
    })
    assert applied2 is not None
    assert "firstPublishedYear" in applied2["updatedFields"]
    assert applied2["metadata"]["firstPublishedYear"] == 1816
    assert applied2["metadata"]["publisher"] == "EPUB Keep"
