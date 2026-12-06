import pytest

from echoloop import media, translate


def test_json_reply_extracts_json_from_commentary():
    assert translate._json_reply('Here you go:\n["a", "b"]\nHope it helps') == ["a", "b"]
    assert translate._json_reply('Result: {"t": 1} done') == {"t": 1}


def test_json_reply_rejects_garbage():
    with pytest.raises(translate.TranslationError):
        translate._json_reply("no json here")


def test_clean_text_handles_repeated_timestamps():
    ts = "00:00:01.000 --> 00:00:02.000"
    assert media._clean_text(f"hello world {ts} hello world {ts} hello world") == "hello world"


def test_clip_breaks_on_boundary_for_non_cjk():
    text = "word " * 40
    assert not translate._clip(text, "es").endswith(" ")
    assert len(translate._clip(text, "es")) <= 120
    assert len(translate._clip("字" * 100, "zh-CN")) == 80


def test_local_vocabulary_prefers_words_with_exam_tags():
    from types import SimpleNamespace
    from echoloop import sentence

    dic = SimpleNamespace(
        word=lambda w, pos=None: {"en": w, "phonetic": "", "zh": "x", "rank": 100,
                                  "tag": "cet6" if w == "rarely" else ""},
        base_form=lambda w: w)
    cue = {"text": "Dogs chase cats quickly and rarely.", "zh": ""}
    words = [v["word"] for v in sentence._local_lesson(cue, dic)["vocabulary"]]
    assert "rarely" in words


def test_all_caps_subtitle_words_are_still_candidates():
    from echoloop import annotate
    from echoloop.dictionary import Dictionary

    dic = Dictionary()
    doc = annotate.nlp()("THE GOVERNMENT ANNOUNCED NEW MEASURES.")
    found = [annotate.word_info(t, dic) for t in doc if t.i > 0]
    assert any(found)


def test_participle_adjective_inherits_base_form_tags():
    from types import SimpleNamespace
    from echoloop import annotate

    verb = {"en": "interest", "zh": "v. 使感兴趣", "def": "", "phonetic": "", "rank": 500,
            "tag": "cet4 ky", "exchange": "d:interested"}
    adjective = {"en": "interested", "zh": "a. 感兴趣的", "def": "", "phonetic": "", "rank": 1000, "tag": ""}
    dic = SimpleNamespace(
        word=lambda w, pos=None: adjective if (w, pos) == ("interested", "ADJ") else verb if w == "interest" else None,
        base_form=lambda w: w)
    token = SimpleNamespace(text="interested", lower_="interested", lemma_="interest", pos_="VERB", tag_="VBN",
                            i=3, is_alpha=True, is_stop=False)
    info = annotate.word_info(token, dic)
    assert info is not None
    assert info[0]["en"] == "interested"
    assert set(info[0]["tag"].split()) == {"cet4", "ky"}
