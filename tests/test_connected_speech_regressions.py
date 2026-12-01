"""Regressions for connected-speech boundaries and pronunciation."""
import ast
from pathlib import Path

import pytest

from echoloop.connected_speech import g2p_engine, predictor
from echoloop.connected_speech.normalizer import normalize_text


def word(result, text):
    return next(token for token in result["tokens"] if token["word"].lower() == text.lower())


def phones(token):
    return [phone["ipa"] for phone in token["surface_phones"] if not phone.get("hidden")]


@pytest.mark.parametrize("text", ["What, are you doing?", "What ,are you doing?", "Want, to go.",
                                  "Want ,to go.", "Going to, eat.", "Going to ,eat."])
def test_reductions_never_cross_punctuation(text):
    result = predictor.annotate(text, style="casual")
    assert all(token["merge_group"] is None for token in result["tokens"])


def test_reductions_never_cross_chunk_boundaries(monkeypatch):
    monkeypatch.setattr(predictor, "build_chunks", lambda tokens: [[0, 1], [2, 3]])
    result = predictor.annotate("What are you doing?", style="casual")
    assert all(token["merge_group"] is None for token in result["tokens"])


def test_going_to_contraction_is_contextual():
    future = predictor.annotate("I'm going to eat.", style="casual")
    going, to = word(future, "going"), word(future, "to")
    assert going["merge_group"] and going["merge_group"] == to["merge_group"]
    assert "".join(phones(going) + phones(to)) == "ɡənə"
    destination = predictor.annotate("I'm going to the store.", style="casual")
    assert word(destination, "going")["merge_group"] is None
    assert word(destination, "to")["merge_group"] is None
    assert "ŋ" in phones(word(destination, "going"))
    for text in ("I'm going to school.", "I'm going to our house.", "I'm going to some store.",
                 "I am going to lunch.", "I am going to breakfast.", "I am going to dinner."):
        result = predictor.annotate(text, style="casual")
        assert word(result, "going")["merge_group"] is None
        assert word(result, "to")["merge_group"] is None
    working = predictor.annotate("I am going to work.", style="casual")
    assert word(working, "going")["merge_group"]
    assert word(working, "going")["merge_group"] == word(working, "to")["merge_group"]
    incomplete = predictor.annotate("I'm going to.", style="casual")
    assert word(incomplete, "going")["merge_group"] is None


def test_natural_cross_word_flapping_and_palatalization():
    flap = predictor.annotate("Put it down.", style="natural")
    assert any(p["ipa"] == "ɾ" and p.get("tag") == "flapping" for p in word(flap, "put")["surface_phones"])
    assert "flapping" in word(predictor.annotate("Get around.", style="natural"), "get")["phenomena"]
    assert "flapping" not in word(predictor.annotate("Get out.", style="natural"), "get")["phenomena"]
    assert "flapping" not in word(predictor.annotate("Get, out.", style="natural"), "get")["phenomena"]
    palatal = predictor.annotate("Did you see?", style="natural")
    assert any(p["ipa"] == "dʒ" and p.get("tag") == "palatalization" for p in word(palatal, "did")["surface_phones"])
    assert any(p["ipa"] == "j" and p.get("hidden") for p in word(palatal, "you")["surface_phones"])
    miss = predictor.annotate("Miss you.", style="natural")
    assert any(p["ipa"] == "ʃ" and p.get("tag") == "palatalization" for p in word(miss, "miss")["surface_phones"])


@pytest.mark.parametrize("style", ["natural", "casual"])
def test_cross_word_flapping_respects_primary_stress(style):
    result = predictor.annotate("great art.", style=style)
    great = word(result, "great")
    assert phones(great)[-1] == "t"
    assert "flapping" not in great["phenomena"]
    assert any(link["from_word"] == "great" and link["to_word"] == "art"
               and link["type"] == "cv_linking" for link in result["links"])
    assert "flapping" in word(predictor.annotate("put it down.", style=style), "put")["phenomena"]
    assert "flapping" in word(predictor.annotate("get around.", style=style), "get")["phenomena"]


def test_elided_stop_highlight_ignores_silent_final_e():
    target = word(predictor.annotate("paste the text.", style="natural"), "paste")
    assert any(phone["ipa"] == "t" and phone.get("tag") == "elision"
               for phone in target["surface_phones"])
    assert {"start": 3, "end": 4, "tag": "elision"} in target["text_highlights"]


@pytest.mark.parametrize(("text", "target", "expected"), [
    ("Ten boys.", "ten", "m"), ("Green cars.", "green", "ŋ"),
    ("Good boy.", "good", "b"), ("Get back.", "get", "p"),
])
def test_natural_place_assimilation_stays_inside_chunks(text, target, expected):
    result = predictor.annotate(text, style="natural")
    assert expected == phones(word(result, target))[-1]
    assert "place_assimilation" in word(result, target)["phenomena"]
    careful = predictor.annotate(text, style="careful")
    assert "place_assimilation" not in word(careful, target)["phenomena"]
    paused = predictor.annotate(text.replace(" ", ", ", 1), style="natural")
    assert "place_assimilation" not in word(paused, target)["phenomena"]


def test_careful_speech_keeps_consonants(monkeypatch):
    monkeypatch.setattr(predictor, "build_chunks", lambda tokens: [list(range(len(tokens)))])
    for text in ("Next day.", "Did you see?", "Put it down.", "Button."):
        result = predictor.annotate(text, style="careful")
        assert not any(p.get("hidden") or p.get("tag") in {"elision", "flapping", "glottalization", "palatalization"}
                       for token in result["tokens"] for p in token["surface_phones"])


def test_pause_and_final_words_keep_strong_forms():
    for text, target in (("The, apple.", "the"), ("Go to, Alice.", "to"), ("Tell him.", "him")):
        token = word(predictor.annotate(text, style="natural"), target)
        assert phones(token) == [phone["ipa"] for phone in token["dictionary_phones"]]
        assert "h_dropping" not in token["phenomena"]
    assert "iː" in phones(word(predictor.annotate("The, apple."), "the"))


def test_button_glottalization_precedes_flapping():
    token = word(predictor.annotate("Button.", style="natural"), "button")
    assert any(p["ipa"] == "ʔ" and p.get("tag") == "glottalization" for p in token["surface_phones"])
    assert "flapping" not in token["phenomena"]


def test_british_linking_r_is_inserted_before_vowels():
    result = predictor.annotate("Far away.", accent="en-GB", style="natural")
    assert any(link["from_word"] == "Far" and link["to_word"] == "away" and link["type"] == "linking_r"
               for link in result["links"])
    assert phones(word(result, "far"))[-1] == "ɹ"
    paused = predictor.annotate("Far, away.", accent="en-GB", style="natural")
    assert not any(link["type"] == "linking_r" for link in paused["links"])


def test_ipa_and_learner_displays_use_separate_conventions():
    learner = predictor.annotate("I am.", display_mode="learner")
    ipa = predictor.annotate("I am.", display_mode="ipa")
    learner_glide = next(p for p in word(learner, "am")["surface_phones"] if p.get("tag") == "glide")
    ipa_glide = next(p for p in word(ipa, "am")["surface_phones"] if p.get("tag") == "glide")
    assert learner_glide["display"] == "(y)"
    assert ipa_glide["display"] == "j"
    assert word(learner, "I")["surface"].startswith("'")
    assert word(ipa, "I")["surface"].startswith("ˈ")
    assert any(p.get("tag") == "unreleased" and p["display"].endswith("̚")
               for p in word(predictor.annotate("Stop.", display_mode="ipa"), "stop")["surface_phones"])


@pytest.mark.parametrize(("text", "expected"), [
    ("I read today.", "iː"), ("I will read.", "iː"),
    ("I read yesterday.", "ɛ"), ("I have read the book.", "ɛ"),
    ("I read the book yesterday.", "ɛ"), ("Yesterday, I read the book.", "ɛ"),
])
def test_read_present_and_past_pronunciations(text, expected):
    assert expected in [p["ipa"] for p in word(predictor.annotate(text), "read")["dictionary_phones"]]


@pytest.mark.parametrize(("text", "expected"), [
    ("I read yesterday and I read today.", ("ɛ", "iː")),
    ("I read yesterday. I read today.", ("ɛ", "iː")),
    ("I read. Yesterday, I read the book.", ("iː", "ɛ")),
])
def test_read_tense_does_not_leak_across_clauses(text, expected):
    result = predictor.annotate(text)
    readings = [token for token in result["tokens"] if token["word"].lower() == "read"]
    for token, vowel in zip(readings, expected):
        assert vowel in [p["ipa"] for p in token["dictionary_phones"]]


def test_normalizer_splits_attached_punctuation_and_preserves_offsets():
    text = '("Wait,stop!") 3.14,yes?'
    tokens = normalize_text(text)
    assert [t["word"] for t in tokens] == ["Wait", "stop", "3.14", "yes"]
    assert [t["spoken_words"] for t in tokens][2] == ["three", "point", "one", "four"]
    assert tokens[0]["hard_barrier_after"] and tokens[1]["hard_barrier_after"] and tokens[2]["hard_barrier_after"]
    assert all(text[t["char_start"]:t["char_end"]] == t["text"] for t in tokens)
    assert all(t["text"] == t["leading_punct"] + t["word"] + t["trailing_punct"] for t in tokens)
    assert len(predictor.annotate("Stop,go.")["tokens"]) == 2
    emoji_text = '😀"Hello ,world!"'
    emoji_tokens = normalize_text(emoji_text)
    assert [token["word"] for token in emoji_tokens] == ["Hello", "world"]
    assert all(emoji_text[t["char_start"]:t["char_end"]] == t["text"] for t in emoji_tokens)
    assert emoji_tokens[1]["char_start"] + len(emoji_tokens[1]["leading_punct"]) == emoji_text.index("world")
    assert emoji_tokens[0]["hard_barrier_after"]


def test_a_chunk_boundary_alone_does_not_imply_an_unreleased_stop(monkeypatch):
    monkeypatch.setattr(predictor, "build_chunks", lambda tokens: [[0], [1]])
    result = predictor.annotate("Stop again.")
    assert not any(p.get("tag") == "unreleased" for p in word(result, "stop")["surface_phones"])
    paused = predictor.annotate("Stop, again.")
    assert any(p.get("tag") == "unreleased" for p in word(paused, "stop")["surface_phones"])


@pytest.mark.parametrize("accent", ["en-US", "en-GB"])
@pytest.mark.parametrize(("text", "target"), [
    ("The cat.", "the"), ("The apple.", "the"),
    ("Go to work.", "to"), ("Go to eat.", "to"),
])
def test_careful_the_and_to_preserve_citation_forms(text, target, accent):
    token = word(predictor.annotate(text, style="careful", accent=accent), target)
    assert phones(token) == [p["ipa"] for p in token["dictionary_phones"]]
    assert "vowel_reduction" not in token["phenomena"]
    natural = word(predictor.annotate(text, style="natural", accent=accent), target)
    assert "vowel_reduction" in natural["phenomena"]


@pytest.mark.parametrize(("original", "expected"), [
    ("20th", "twentieth"), ("30th", "thirtieth"), ("50th", "fiftieth"),
    ("21st", "twenty first"), ("101st", "one hundred first"),
    ("112th", "one hundred twelfth"), ("120th", "one hundred twentieth"),
    ("2.5%", "two point five percent"), ("0.05%", "zero point zero five percent"),
    ("$1.5", "one dollar and fifty cents"), ("$1.05", "one dollar and five cents"),
    ("$2.50", "two dollars and fifty cents"), ("$1.555", "one point five five five dollars"),
])
def test_numeric_expansion_preserves_original_text_offsets_and_has_ipa(original, expected):
    text = f'😀“{original},”'
    tokens = normalize_text(text)
    assert len(tokens) == 1
    token = tokens[0]
    assert token["word"] == original
    assert token["spoken_words"] == expected.split()
    assert token["text"] == text[token["char_start"]:token["char_end"]] == text
    assert token["leading_punct"] == '😀“' and token["trailing_punct"] == ',”'
    assert token["char_start"] + len(token["leading_punct"]) == text.index(original)
    assert token["hard_barrier_after"]
    result = predictor.annotate(text, display_mode="ipa", style="careful")
    assert result["tokens"][0]["ipa"]
    assert result["tokens"][0]["dictionary_phones"]


@pytest.mark.parametrize("text", [
    "I’m ready.", "She’s ready.", "I don’t know.", "I can’t go.",
    "😀 I’m, she’s ready!", "I don’t, know.", "I don’t ,know.",
])
@pytest.mark.parametrize("style", ["careful", "natural", "casual"])
def test_curly_apostrophes_match_ascii_without_changing_source(text, style):
    curved = predictor.annotate(text, style=style, display_mode="ipa")
    ascii_result = predictor.annotate(text.replace("’", "'"), style=style, display_mode="ipa")
    assert len(curved["tokens"]) == len(ascii_result["tokens"])
    for actual, expected in zip(curved["tokens"], ascii_result["tokens"]):
        assert actual["text"] == text[actual["char_start"]:actual["char_end"]]
        assert actual["word"] == actual["text"][len(actual["leading_punct"]):
                                               len(actual["text"]) - len(actual["trailing_punct"]) or None]
        for key in ("pos", "word_class", "dictionary_phones", "surface_phones", "dictionary", "ipa",
                    "phenomena", "merge_group", "chunk", "hard_barrier_after"):
            assert actual[key] == expected[key], (actual["word"], key)
    assert [(link["from_phone_id"], link["to_phone_id"], link["type"]) for link in curved["links"]] == [
        (link["from_phone_id"], link["to_phone_id"], link["type"]) for link in ascii_result["links"]]


def test_curly_negative_phrase_and_hard_barriers():
    result = predictor.annotate("I don’t know.", style="casual")
    negative, following = result["tokens"][1:]
    assert negative["word"] == "don’t" and negative["word_class"] == "content"
    assert negative["dictionary_phones"] and negative["merge_group"] == following["merge_group"]
    assert negative["merge_group"] is not None
    for text in ("I don’t, know.", "I don’t ,know."):
        result = predictor.annotate(text, style="casual")
        negative, following = result["tokens"][1:]
        assert negative["word"] == "don’t" and negative["word_class"] == "content"
        assert negative["hard_barrier_after"]
        assert negative["merge_group"] is None and following["merge_group"] is None
        assert negative["chunk"] != following["chunk"]
        assert not any(link["from_word"] == "don’t" and link["to_word"] == "know" for link in result["links"])


@pytest.mark.parametrize(("text", "left", "right"), [
    ("What – are you doing?", "What", "are"),
    ("Get！out.", "Get", "out"),
    ("Want，to go.", "Want", "to"),
])
def test_mixed_punctuation_blocks_speech_changes_and_preserves_offsets(text, left, right):
    result = predictor.annotate(text, style="casual")
    before, after = word(result, left), word(result, right)
    assert before["hard_barrier_after"]
    assert before["chunk"] != after["chunk"]
    assert before["merge_group"] is None and after["merge_group"] is None
    assert "flapping" not in before["phenomena"]
    assert not any(link["from_word"] == left and link["to_word"] == right for link in result["links"])
    assert all(token["text"] == text[token["char_start"]:token["char_end"]] for token in result["tokens"])


@pytest.mark.parametrize(("mark", "ascii_mark"), [
    ("–", "—"), ("，", ","), ("、", ","), ("。", "."),
    ("；", ";"), ("：", ":"), ("！", "!"), ("？", "?"),
])
@pytest.mark.parametrize("pattern", ["Want{}to go.", "Want {}to go.", "Want{} to go."])
def test_unicode_pause_matches_ascii_barrier(mark, ascii_mark, pattern):
    text = pattern.format(mark)
    actual = predictor.annotate(text, style="casual")
    expected = predictor.annotate(pattern.format(ascii_mark), style="casual")
    assert word(actual, "want")["hard_barrier_after"]
    for token, other in zip(actual["tokens"], expected["tokens"]):
        assert token["text"] == text[token["char_start"]:token["char_end"]]
        for key in ("word", "pos", "ipa", "phenomena", "merge_group", "chunk", "hard_barrier_after"):
            assert token[key] == other[key]
    assert actual["links"] == expected["links"]


@pytest.mark.parametrize("mark", ["。", "！", "？"])
def test_unicode_sentence_end_does_not_leak_read_tense(mark):
    result = predictor.annotate(f"I read{mark} Yesterday, I read the book.")
    reads = [token for token in result["tokens"] if token["word"].lower() == "read"]
    assert "iː" in [phone["ipa"] for phone in reads[0]["dictionary_phones"]]
    assert "ɛ" in [phone["ipa"] for phone in reads[1]["dictionary_phones"]]


@pytest.mark.parametrize(("name", "accent"), [
    ("CMU_PATH", "en-US"), ("HOMOGRAPH_PATH", "en-US"),
    ("CMU_PATH", "en-GB"), ("HOMOGRAPH_PATH", "en-GB"), ("BRITISH_PATH", "en-GB"),
])
def test_required_pronunciation_assets_report_missing_path_and_restart(tmp_path, monkeypatch, name, accent):
    from echoloop.connected_speech import assets
    missing = tmp_path / "missing" / getattr(assets, name).name
    monkeypatch.setattr(assets, name, missing)
    assets.load_assets.cache_clear()
    try:
        with pytest.raises(FileNotFoundError) as error:
            predictor.annotate("Hello.", accent=accent)
        assert str(missing) in str(error.value)
        assert "应用数据" in str(error.value) and "重启" in str(error.value)
    finally:
        assets.load_assets.cache_clear()


def test_british_asset_is_optional_for_american_speech(tmp_path, monkeypatch):
    from echoloop.connected_speech import assets
    monkeypatch.setattr(assets, "BRITISH_PATH", tmp_path / "missing-british.csv")
    assets.load_assets.cache_clear()
    try:
        assert predictor.annotate("Hello.", accent="en-US")["tokens"][0]["dictionary_phones"]
        with pytest.raises(FileNotFoundError):
            predictor.annotate("Hello.", accent="en-GB")
    finally:
        assets.load_assets.cache_clear()


def test_absent_optional_g2p_weights_still_fall_back_to_rules(tmp_path, monkeypatch):
    from echoloop.connected_speech import assets
    monkeypatch.setattr(assets, "WEIGHTS_PATH", tmp_path / "missing-checkpoint.npz")
    assets.load_g2p_weights.cache_clear()
    assets.load_assets.cache_clear()
    try:
        result = predictor.annotate("quizzelblorp.")
        assert assets.load_assets()["g2p_weights"] is None
        assert result["tokens"][0]["dictionary_phones"]
    finally:
        assets.load_assets.cache_clear()
        assets.load_g2p_weights.cache_clear()


def test_bundled_pronunciation_assets_work_without_ref_directory(tmp_path):
    import shutil
    import subprocess
    import sys

    from echoloop.connected_speech import assets

    package = tmp_path / "echoloop"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    shutil.copytree(Path(assets.__file__).parent, package / "connected_speech",
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    script = '''
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from echoloop.connected_speech import assets, predictor
expected = Path(assets.__file__).resolve().parent / "data"
assert not (Path(sys.argv[1]) / "ref").exists()
assert all(path.parent == expected and path.is_file() for path in (
    assets.CMU_PATH, assets.BRITISH_PATH, assets.HOMOGRAPH_PATH))
for accent in ("en-US", "en-GB"):
    result = predictor.annotate("The great art is great.", accent=accent)
    assert result["tokens"] and all(token["dictionary_phones"] for token in result["tokens"])
'''
    result = subprocess.run([sys.executable, "-I", "-c", script, str(tmp_path)], cwd=tmp_path,
                            capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_gru_vocabulary_and_predictions_match_reference_with_synthetic_weights():
    np = pytest.importorskip("numpy")
    ref_path = Path(__file__).resolve().parents[1] / "ref/04-g2p/g2p/g2p_en/g2p.py"
    if not ref_path.is_file():
        pytest.skip("Optional reference implementation is not available")
    tree = ast.parse(ref_path.read_text(encoding="utf-8"))
    reference = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "G2p")
    init = next(node for node in reference.body if isinstance(node, ast.FunctionDef) and node.name == "__init__")
    init.body = [node for node in init.body if isinstance(node, ast.Assign) and any(
        isinstance(target, ast.Attribute) and target.attr in {"graphemes", "phonemes", "g2idx", "idx2p"}
        for target in node.targets)]
    reference.body = [node for node in reference.body if isinstance(node, ast.FunctionDef)
                      and node.name in {"__init__", "sigmoid", "grucell", "gru", "encode", "predict"}]
    module = ast.fix_missing_locations(ast.Module(body=[reference], type_ignores=[]))
    scope = {"np": np}
    exec(compile(module, str(ref_path), "exec"), scope)
    oracle = scope["G2p"]()
    assert g2p_engine._GRAPHEMES == oracle.graphemes
    assert g2p_engine._PHONEMES == oracle.phonemes
    random = np.random.default_rng(123)
    emb, hidden = 5, 7
    shapes = {"enc_emb": (len(oracle.graphemes), emb), "dec_emb": (len(oracle.phonemes), emb),
              "enc_w_ih": (3 * hidden, emb), "dec_w_ih": (3 * hidden, emb),
              "enc_w_hh": (3 * hidden, hidden), "dec_w_hh": (3 * hidden, hidden),
              "enc_b_ih": (3 * hidden,), "enc_b_hh": (3 * hidden,),
              "dec_b_ih": (3 * hidden,), "dec_b_hh": (3 * hidden,),
              "fc_w": (len(oracle.phonemes), hidden), "fc_b": (len(oracle.phonemes),)}
    weights = {name: random.normal(size=shape).astype(np.float32) for name, shape in shapes.items()}
    for name, value in weights.items():
        setattr(oracle, name, value)
    for sample in ("example", "wug", "xyzzy"):
        assert g2p_engine._numpy_g2p(sample, weights) == (oracle.predict(sample) or None)
