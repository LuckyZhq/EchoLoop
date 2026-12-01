"""Contract tests for connected-speech annotation."""
import json
from http.server import ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.request import Request, urlopen

from echoloop import server, storage
from echoloop.connected_speech import predictor
from echoloop.settings import TranslationSettings, settings_from

from echoloop.connected_speech.predictor import annotate


def token(result, word):
    return next(item for item in result["tokens"] if item["word"].lower() == word.lower())


def surface(result, word):
    return token(result, word)["surface"]


def phone(result, word, symbol=None, tag=None):
    return next(
        item for item in token(result, word)["surface_phones"]
        if (symbol is None or item["ipa"] == symbol) and (tag is None or item.get("tag") == tag)
    )


def test_casual_multiword_reduction_merges_what_are_you():
    result = annotate("What are you doing?", accent="en-US", style="casual")
    merged = [token(result, word) for word in ("What", "are", "you")]
    assert len({item["merge_group"] for item in merged}) == 1
    assert merged[0]["surface"] + merged[1]["surface"] + " " + merged[2]["surface"] == "wɒdər jə"
    assert surface(result, "doing") == "'du:ɪŋ"


def test_weak_forms_linking_and_unreleased_stop():
    result = annotate("Can I get some coffee?", accent="en-US", style="natural")
    assert surface(result, "Can") == "kən"
    assert surface(result, "some") == "səm"
    assert any(link["type"] == "cv_linking" and link["from_word"] == "Can" and link["to_word"] == "I"
               for link in result["links"])
    assert phone(result, "get", "t", "unreleased")
    assert {"start": 2, "end": 3, "tag": "unreleased"} in token(result, "get")["text_highlights"]


def test_casual_elision_glide_flap_and_sentence_final_release():
    result = annotate("Don't worry about it.", accent="en-US", style="casual")
    assert surface(result, "Don't").lstrip("'").startswith("doʊn")
    assert phone(result, "Don't", "t", "elision")
    assert {"start": 4, "end": 5, "tag": "elision"} in token(result, "Don't")["text_highlights"]
    assert any(link["type"] == "glide_j" and link["from_word"] == "worry"
               and link["to_word"] == "about" for link in result["links"])
    assert any(item["display"] == "(y)" and item.get("tag") == "glide"
               for item in token(result, "about")["surface_phones"])
    assert phone(result, "about", "ɾ", "flapping")
    assert any(link["from_word"] == "about" and link["to_word"] == "it" for link in result["links"])
    assert phone(result, "it", "t", "unreleased")
    ipa = annotate("Don't worry about it.", accent="en-US", style="casual", display_mode="ipa")
    assert phone(ipa, "about", "ɾ", "flapping")["display"] == "ɾ"


def test_article_context_adapts_the():
    assert surface(annotate("Where's the bathroom?"), "the") == "ðə"
    assert surface(annotate("Where's the exit?"), "the") == "ði"


def test_going_to_blockers_punctuation_barriers_and_strong_sentence_final_can():
    blocked = annotate("I'm going to the store.", accent="en-US", style="casual")
    assert token(blocked, "going")["merge_group"] is None
    assert token(blocked, "to")["merge_group"] is None
    allowed = annotate("I'm going to swim.", accent="en-US", style="casual")
    assert token(allowed, "going")["merge_group"] is not None
    assert token(allowed, "going")["merge_group"] == token(allowed, "to")["merge_group"]
    punct = annotate("Wait, is it true?", accent="en-US", style="casual")
    assert not any(link["from_word"].lower() == "wait" and link["to_word"].lower() == "is"
                   for link in punct["links"])
    final = annotate("Yes, I can.", accent="en-US", style="natural")
    assert surface(final, "can").lstrip("'") == "kæn"


def test_cache_key_and_sqlite_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "CONNECTED_SPEECH_CACHE_PATH", tmp_path / "connected.sqlite3")
    key = storage.connected_speech_cache_key("hello", "en-US", "natural", "learner")
    payload = {"text": "hello", "tokens": []}
    storage.put_connected_speech_cache(key, payload)
    assert storage.get_connected_speech_cache(key) == payload
    import sqlite3
    with sqlite3.connect(storage.CONNECTED_SPEECH_CACHE_PATH) as db:
        columns = [row[1] for row in db.execute("PRAGMA table_info(connected_speech_cache)")]
    assert columns == ["cache_key", "payload_json", "created_at"]


def test_connected_speech_preferences_round_trip_and_validation():
    configured = settings_from({"csAccent": "en-GB", "csStyle": "casual", "csDisplay": "ipa"}, TranslationSettings())
    assert (configured.cs_accent, configured.cs_style, configured.cs_display) == ("en-GB", "casual", "ipa")
    assert settings_from({"engine": "local"}, configured).cs_accent == "en-GB"
    import pytest
    with pytest.raises(ValueError):
        settings_from({"csAccent": "invalid"}, configured)


def test_http_annotation_api_and_sqlite_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "CONNECTED_SPEECH_CACHE_PATH", tmp_path / "api-cache.sqlite3")
    revision = ["test-initial"]
    monkeypatch.setattr(storage, "connected_speech_cache_revision", lambda: revision[0])
    calls = []
    original = predictor.annotate

    def counted(*args, **kwargs):
        calls.append(args[0])
        return original(*args, **kwargs)

    monkeypatch.setattr(predictor, "annotate", counted)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        body = {"text": "Can I get some coffee?", "accent": "en-US", "style": "natural", "display_mode": "learner"}

        def post(path, payload):
            request = Request(base + path, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
            with urlopen(request, timeout=5) as response:
                return json.load(response)

        key = storage.connected_speech_cache_key(body["text"], body["accent"], body["style"], body["display_mode"])
        storage.put_connected_speech_cache(key, {"text": "stale", "tokens": []})
        first = post("/api/connected-speech/annotate", body)
        second = post("/api/connected-speech/annotate", body)
        assert first == second and first["text"] == body["text"] and len(calls) == 1
        revision[0] = "test-new-assets"
        refreshed = post("/api/connected-speech/annotate", body)
        assert refreshed == first and len(calls) == 2
        batch = post("/api/connected-speech/annotate-batch", {
            "sentences": ["The train stops.", "I can read."], "accent": "en-US",
        })
        assert len(batch["results"]) == 2 and len(calls) == 4
        with urlopen(base + "/api/connected-speech/pedagogy", timeout=5) as response:
            teaching = json.load(response)
        assert teaching["flapping"]["label_zh"] == "美式闪音"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
