"""Tests for the /knowledge teaching page's structured data and route wiring."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from echoloop.connected_speech.knowledge_data import get_knowledge_payload
from echoloop.connected_speech.pedagogy_zh import pedagogy
from echoloop.connected_speech.predictor import WEAK, annotate


def test_payload_structure():
    payload = get_knowledge_payload()
    assert len(payload["categories"]) == 5
    assert len(payload["rules"]) >= 18
    assert isinstance(payload["aliases"], dict) and payload["aliases"]
    sheets = payload["cheatsheets"]
    assert sheets["weak_forms"] and sheets["contractions"] and sheets["ipa_symbols"]
    assert payload["sandbox_presets"]


def test_teaching_content_has_real_examples_and_correct_symbols():
    payload = get_knowledge_payload()
    forms = payload["cheatsheets"]["weak_forms"]
    assert forms[0]["word"] == "the"
    assert forms[0]["strong_ipa"] == "ðiː"
    assert "ðə" in forms[0]["weak_ipa"] and "ði" in forms[0]["weak_ipa"]
    by_word = {item["word"]: item for item in forms}
    assert len(by_word) == len(forms)
    assert set(by_word) == set(WEAK) | {"the"}
    for word, expected in {"can": "kæn", "should": "ʃʊd", "you": "juː", "have": "hæv", "there": "ðɛr"}.items():
        assert by_word[word]["strong_ipa"] == expected
    assert by_word["for"]["strong_ipa"] in {"fɔr", "fɔːr"}
    for item in forms:
        assert item["strong_ipa"] != item["word"]
        for key in ("weak_example", "strong_example"):
            assert re.search(rf"\b{re.escape(item['word'])}\b", item[key], re.IGNORECASE)
        assert all("示例" not in item[key] and "Use '" not in item[key]
                   for key in ("weak_example", "weak_example_zh", "strong_example", "strong_example_zh"))
    rules = {rule["id"]: rule for rule in payload["rules"]}
    assert "实词的非重读音节也可能弱化" in rules["vowel_reduction"]["strategy_zh"]
    assert rules["t_deletion"]["examples"][0]["text"] == "Don't worry about it."
    assert all(rules[key]["practice"] == "produce" for key in
               ("prosody_rhythm", "prosody_chunking", "prosody_intonation"))
    symbol = next(x for x in payload["cheatsheets"]["ipa_symbols"] if x["symbol"] == "t̚")
    assert symbol["example_word"] == "get some" and symbol["example_ipa"] == "ɡɛt̚ səm"
    affricate = next(x for x in payload["cheatsheets"]["ipa_symbols"] if x["symbol"] == "tʃ")
    assert "tʃ" in affricate["example_ipa"]
    for rule in payload["rules"]:
        text = " ".join([rule["summary_zh"], rule["strategy_zh"], *rule["exceptions"]])
        assert "不闍音化" not in text
        assert "所有单词,会大幅" not in text
        assert "," not in rule["listening_zh"]


def test_demonstration_examples_mark_the_described_sounds():
    rules = {rule["id"]: rule for rule in get_knowledge_payload()["rules"]}
    cases = [
        ("t_deletion", 0, "Don't worry about it.", "don't", "t", "w", "elision"),
        ("t_unreleased", 0, "Can I get some coffee?", "get", "t", "s", "unreleased"),
        ("t_unreleased", 1, "Check the list.", "check", "k", "ð", "unreleased"),
    ]
    for rule_id, index, text, word, phone, next_phone, tag in cases:
        rule = rules[rule_id]
        assert rule["examples"][index]["text"] == text
        tokens = annotate(text, accent=rule["demo_accent"], style=rule["demo_style"])["tokens"]
        token_index = next(i for i, token in enumerate(tokens) if token["word"].lower() == word)
        token = tokens[token_index]
        assert rule_id in token["phenomena"]
        assert any(p["ipa"] == phone and p.get("tag") == tag for p in token["surface_phones"])
        assert tokens[token_index + 1]["surface_phones"][0]["ipa"] == next_phone
        assert any(mark["tag"] == tag and token["word"][mark["start"]:mark["end"]].lower() == phone
                   for mark in token["text_highlights"])


def test_no_dead_links_for_pedagogy_keys():
    payload = get_knowledge_payload()
    rule_ids = {r["id"] for r in payload["rules"]}
    aliases = payload["aliases"]
    for key in pedagogy().keys():
        assert key in rule_ids or aliases.get(key) in rule_ids, f"dead link for pedagogy key: {key}"


def test_examples_annotate_without_error_and_trigger_phenomena():
    payload = get_knowledge_payload()
    rules_by_id = {r["id"]: r for r in payload["rules"]}
    core_checks = {
        "flapping": "flapping",
        "cv_linking": "cv_linking",
        "t_unreleased": "t_unreleased",
        "t_deletion": "t_deletion",
        "vowel_reduction": "vowel_reduction",
        "palatalization": "palatalization",
        "glide_j": "glide_j",
        "contraction_lex": "contraction_lex",
    }
    for rule in payload["rules"]:
        for example in rule["examples"]:
            result = annotate(example["text"], accent=rule["demo_accent"], style=rule["demo_style"])
            assert result["tokens"]

    for rule_id, expected_tag in core_checks.items():
        rule = rules_by_id[rule_id]
        found = False
        for example in rule["examples"]:
            result = annotate(example["text"], accent=rule["demo_accent"], style=rule["demo_style"])
            tags = set()
            for token in result["tokens"]:
                tags.update(token.get("phenomena", []))
            for link in result["links"]:
                tags.add(link.get("type"))
            if expected_tag in tags:
                found = True
                break
        assert found, f"rule {rule_id} examples never triggered tag {expected_tag}"


def test_server_routes_registered():
    import json
    from http.server import ThreadingHTTPServer
    from threading import Thread
    from types import SimpleNamespace
    from urllib.request import urlopen
    from echoloop import server

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with urlopen(base + "/knowledge", timeout=5) as response:
            assert response.status == 200
            assert response.headers.get_content_type() == "text/html"
            assert b"<html" in response.read().lower()
        with urlopen(base + "/api/connected-speech/knowledge", timeout=5) as response:
            assert response.status == 200
            assert response.headers.get_content_type() == "application/json"
            assert json.load(response)["cheatsheets"]["weak_forms"]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


if __name__ == "__main__":
    test_payload_structure()
    test_teaching_content_has_real_examples_and_correct_symbols()
    test_no_dead_links_for_pedagogy_keys()
    test_examples_annotate_without_error_and_trigger_phenomena()
    test_server_routes_registered()
    print("ALL KNOWLEDGE TESTS PASSED")
