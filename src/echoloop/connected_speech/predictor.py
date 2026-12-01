"""Rule-based connected-speech annotation for ordinary text (no audio inference)."""
from __future__ import annotations

from copy import deepcopy
import re

from .assets import require_assets
from .chunker import AUXILIARIES, FORWARD_LEANERS, FUNCTION_WORDS, NEGATIVES, build_chunks
from .g2p_engine import pronunciation
from .normalizer import lexical_key, normalize_text
from .display_mapper import display_phone

H_WORDS = frozenset("he him his her have has had".split())
RHOTIC = frozenset({"ɹ", "ɚ", "ɝ", "ɑːɹ", "ɔːɹ", "oːɹ", "ɛɹ", "ɪɹ", "ʊɹ", "aɪɚ"})
J_VOWELS = frozenset({"i", "iː", "ɪ", "eɪ", "aɪ", "ɔɪ"})
W_VOWELS = frozenset({"u", "uː", "ʊ", "oʊ", "aʊ"})
CONSONANTS = frozenset("b d f g h j k l m n p r s t v w z ʃ ʒ θ ð ŋ ɹ ɡ ɾ ʔ tʃ dʒ".split())
VOWELS = frozenset("ɑ æ ɐ ə ʌ ɔ aʊ aɪ ɛ eɪ ɪ i oʊ ɔɪ ʊ u ɚ ɝ ɒ ɜ".split())
WEAK = {
    "a": "ə", "an": "ən", "and": "ən", "but": "bət", "or": "ɚ", "of": "əv",
    "to": "tə", "for": "fɚ", "from": "frəm", "at": "ət", "as": "əz", "than": "ðən",
    "that": "ðət", "can": "kən", "could": "kəd", "would": "wəd", "should": "ʃəd",
    "have": "həv", "has": "həz", "had": "həd", "was": "wəz", "were": "wɚ", "do": "də",
    "does": "dəz", "are": "ɚ", "some": "səm", "you": "jə", "him": "hɪm", "her": "hɚ",
    "his": "hɪz", "them": "ðəm", "there": "ðɚ", "is": "ɪz", "it": "ɪt",
}
PHRASES = {
    ("could", "you"): ("kʊ", "dʒə"), ("would", "you"): ("wʊ", "dʒə"),
    ("did", "you"): ("dɪ", "dʒə"), ("want", "to"): ("wɑn", "ə"),
    ("got", "to"): ("ɡɑɾ", "ə"), ("kind", "of"): ("kaɪnd", "ə"),
    ("sort", "of"): ("sɔɹɾ", "ə"), ("lot", "of"): ("lɑɾ", "ə"),
    ("out", "of"): ("aʊɾ", "ə"), ("don't", "know"): ("doʊn", "oʊ"),
}


def _is_vowel(phone: str) -> bool:
    return phone in VOWELS or phone.startswith(tuple(VOWELS))


def _is_consonant(phone: str) -> bool:
    return bool(phone) and not _is_vowel(phone) and phone not in {"ʔ", "ˈ", "ˌ"}


def _ipa_phones(value: str, token_idx: int, prefix: str = "s") -> list[dict]:
    phones = []
    for i, item in enumerate(value.split() if " " in value else list(value)):
        if item in {"ˈ", "ˌ"}:
            continue
        phones.append({"id": f"p{token_idx}-{prefix}-{i}", "ipa": item, "stress": None})
    return phones


def _surface_from_string(value: str, token_idx: int) -> list[dict]:
    """Split a compact IPA string, preserving common affricates and diphthongs."""
    symbols = ("tʃ", "dʒ", "aʊ", "aɪ", "eɪ", "oʊ", "ɔɪ", "ɚ", "ɝ", "ŋ", "θ", "ð", "ʃ", "ʒ", "ɹ", "ɡ", "ʌ", "ɑ", "æ", "ə", "ɔ", "ɛ", "ɪ", "i", "ʊ", "u", "b", "d", "f", "g", "h", "j", "k", "l", "m", "n", "p", "r", "s", "t", "v", "w", "z", "ʔ")
    result, i = [], 0
    while i < len(value):
        if value[i] in "',ˌ":
            i += 1
            continue
        symbol = next((candidate for candidate in symbols if value.startswith(candidate, i)), value[i])
        result.append({"id": f"p{token_idx}-s-{len(result)}", "ipa": symbol, "stress": None})
        i += len(symbol)
    return result


def _past_context(tokens: list[dict], index: int) -> bool:
    """Recognize nearby past-time cues without borrowing them across clauses."""
    boundaries = {"and", "or", "but", "because", "if", "although", "though"}
    past = {"yesterday", "ago", "last"}
    sentence_end = ".?!…。！？"
    if not any(mark in sentence_end for mark in tokens[index]["trailing_punct"]):
        for token in tokens[index + 1:index + 7]:
            word = lexical_key(token["word"])
            if word in boundaries or any(mark in sentence_end for mark in token["leading_punct"]):
                break
            if word in past:
                return True
            if any(mark in sentence_end for mark in token["trailing_punct"]):
                break
    if not any(mark in sentence_end for mark in tokens[index]["leading_punct"]):
        for token in reversed(tokens[max(0, index - 3):index]):
            word = lexical_key(token["word"])
            if word in boundaries or any(mark in sentence_end for mark in token["trailing_punct"]):
                break
            if word in past:
                return True
    return False


def _pos_tags(tokens: list[dict]) -> list[str]:
    result = []
    for i, token in enumerate(tokens):
        word = lexical_key(token["word"])
        prev = lexical_key(tokens[i - 1]["word"]) if i else ""
        if word in {"a", "an", "the", "this", "that", "these", "those", "my", "your", "his", "her", "our", "their", "some"}:
            tag = "DT"
        elif word in {"i", "you", "he", "she", "it", "we", "they", "me", "him", "us", "them"}:
            tag = "PRP"
        elif word in {"in", "on", "at", "by", "for", "from", "to", "with", "of", "about", "over", "under"}:
            tag = "IN"
        elif word in {"and", "or", "but", "because", "if", "although", "though"}:
            tag = "CC"
        elif word in {"can", "could", "would", "should", "will", "may", "might", "must"}:
            tag = "MD"
        elif word == "read" and prev in {"have", "has", "had"}:
            tag = "VBN"
        elif word.endswith("ing"):
            tag = "VBG"
        elif word.endswith("ed"):
            tag = "VBD"
        elif word in {"is", "am", "are", "was", "were", "be", "been", "being", "do", "does", "did", "have", "has", "had"}:
            tag = "AUX"
        elif prev in {"a", "an", "the", "my", "your", "his", "her", "our", "their"}:
            tag = "NN"
        elif prev in {"to", "can", "could", "would", "should", "will", "may", "might", "must", "do", "does", "did"}:
            tag = "VB"
        elif word in {"record", "read", "present", "permit", "address"}:
            tag = "VB" if prev in {"i", "you", "we", "they", "to", "can", "will"} else "NN"
        elif token["text"][:1].isupper() and i > 0:
            tag = "NNP"
        else:
            tag = "NN" if word not in FUNCTION_WORDS else "IN"
        if word == "read" and prev not in {"to", "can", "could", "would", "should", "will", "may", "might", "must", "do", "does", "did"} and _past_context(tokens, i):
            tag = "VBD"
        result.append(tag)
    return result


def _annotate_phenomenon(token: dict, name: str) -> None:
    if name not in token["phenomena"]:
        token["phenomena"].append(name)


def _set_custom(token: dict, ipa: str) -> None:
    token["surface_phones"] = _surface_from_string(ipa, token["idx"])
    token["phenomenon"] = "contraction_lex"
    _annotate_phenomenon(token, "contraction_lex")


def _gonna_blocked(tokens: list[dict], i: int) -> bool:
    after = i + 2
    if after >= len(tokens) or tokens[i + 1]["hard_barrier_after"]:
        return True
    next_word = lexical_key(tokens[after]["word"])
    if next_word in {"the", "a", "an", "my", "your", "his", "her", "its", "our", "their",
                     "him", "me", "it", "them", "us", "you", "this", "that", "these", "those", "one",
                     "some", "any", "every", "each", "no", "another", "school", "college", "university",
                     "hospital", "church", "town", "bed", "home", "prison", "jail", "breakfast", "brunch",
                     "lunch", "dinner", "supper"}:
        return True
    raw = tokens[after]["text"]
    return any(ch.isalpha() and ch.isupper() for ch in raw)


def _same_chunk(tokens: list[dict], start: int, end: int) -> bool:
    return all(tokens[i]["chunk"] == tokens[start]["chunk"] and not tokens[i - 1]["hard_barrier_after"]
               for i in range(start + 1, end))


def _pass1(tokens: list[dict], style: str) -> None:
    if style != "casual":
        return
    words = [lexical_key(token["word"]) for token in tokens]
    triples = {("what", "are", "you"): ("wɒd", "ər", "jə"),
               ("what", "do", "you"): ("wɒd", "ə", "ju"),
               ("how", "have", "you"): ("haʊ", "əv", "jə")}
    group = 0
    for i in range(len(tokens)):
        if tokens[i]["merge_group"]:
            continue
        values = triples.get(tuple(words[i:i + 3]))
        end = i + 3
        if not values or end > len(tokens) or not _same_chunk(tokens, i, end):
            end = i + 2
            if end > len(tokens) or not _same_chunk(tokens, i, end) or tokens[i + 1]["merge_group"]:
                continue
            pair = (words[i], words[i + 1])
            values = ("ɡən", "ə") if pair == ("going", "to") and not _gonna_blocked(tokens, i) else PHRASES.get(pair)
        if values:
            for token, phones in zip(tokens[i:end], values):
                token["merge_group"] = f"merge-{group}"
                _set_custom(token, phones)
            group += 1


def _pass2(tokens: list[dict], style: str, chunks: list[list[int]], accent: str) -> None:
    chunk_of = {member: ci for ci, chunk in enumerate(chunks) for member in chunk}
    for i, token in enumerate(tokens):
        word = lexical_key(token["word"])
        if token.get("merge_group") or word in NEGATIVES:
            continue
        protected = i == len(tokens) - 1 or token["hard_barrier_after"]
        if style != "careful" and word == "the" and not protected and chunk_of.get(i) == chunk_of.get(i + 1):
            following = tokens[i + 1]["dictionary_phones"]
            first = next((p for p in following if not p.get("hidden")), None)
            token["surface_phones"] = _surface_from_string("ði" if first and _is_vowel(first["ipa"]) else "ðə", i)
            _annotate_phenomenon(token, "vowel_reduction")
        elif style != "careful" and word == "to" and not protected and chunk_of.get(i) == chunk_of.get(i + 1):
            first = next(iter(tokens[i + 1]["dictionary_phones"]), None)
            token["surface_phones"] = _surface_from_string("tʊ" if first and _is_vowel(first["ipa"]) else "tə", i)
            _annotate_phenomenon(token, "vowel_reduction")
        elif style != "careful" and not protected and word in FUNCTION_WORDS and word in WEAK:
            weak = WEAK[word].replace("ɚ", "ə") if accent == "en-GB" else WEAK[word]
            token["surface_phones"] = _surface_from_string(weak, i)
            if token["surface_phones"] != token["dictionary_phones"]:
                _annotate_phenomenon(token, "vowel_reduction")
        if protected or style not in ("natural", "casual") or word not in H_WORDS or i == 0 or not token["dictionary_phones"]:
            continue
        if chunk_of.get(i) != chunk_of.get(i - 1):
            continue
        prev = tokens[i - 1]["surface_phones"]
        if not prev or not _is_consonant(prev[-1]["ipa"]):
            continue
        first = token["surface_phones"][0] if token["surface_phones"] else None
        if first and first["ipa"] == "h":
            first["hidden"] = True
            first["tag"] = "elision"
        elif token["dictionary_phones"] and token["dictionary_phones"][0]["ipa"] == "h":
            original = token["dictionary_phones"][0]
            token["surface_phones"].insert(0, {**original, "hidden": True, "tag": "elision"})
        else:
            continue
        token["text_highlights"].append({"start": 0, "end": 1, "tag": "elision"})
        _annotate_phenomenon(token, "h_dropping")


def _pass3(tokens: list[dict], chunks: list[list[int]], accent: str, style: str) -> None:
    if style == "careful":
        return
    chunk_of = {member: ci for ci, chunk in enumerate(chunks) for member in chunk}
    for i, token in enumerate(tokens):
        phones = token["surface_phones"]
        for j, phone in enumerate(phones):
            before_vowel = j > 0 and _is_vowel(phones[j - 1]["ipa"])
            before_nasal = j + 1 < len(phones) and (phones[j + 1]["ipa"] in {"n", "n̩"} or
                phones[j + 1]["ipa"] == "ə" and phones[j + 1].get("stress") != 1 and
                j + 2 < len(phones) and phones[j + 2]["ipa"] in {"n", "n̩"})
            if phone["ipa"] == "t" and before_vowel and before_nasal:
                phone["ipa"], phone["tag"] = "ʔ", "glottalization"
                _annotate_phenomenon(token, "glottalization")
            if accent == "en-US" and phone["ipa"] in {"t", "d"} and j > 0 and j + 1 < len(phones):
                before, after = phones[j - 1], phones[j + 1]
                if _is_vowel(before["ipa"]) and _is_vowel(after["ipa"]) and after.get("stress") != 1 and before["ipa"] != "n":
                    phone["ipa"], phone["tag"] = "ɾ", "flapping"
                    _annotate_phenomenon(token, "flapping")
        if i + 1 >= len(tokens) or chunk_of.get(i) != chunk_of.get(i + 1):
            continue
        following = tokens[i + 1]["surface_phones"]
        if not phones or not following:
            continue
        last = next((phone for phone in reversed(phones) if not phone.get("hidden")), None)
        first = next((phone for phone in following if not phone.get("hidden")), None)
        if not last or not first:
            continue
        if (accent == "en-US" and last["ipa"] in {"t", "d"} and len(phones) > 1
                and _is_vowel(phones[-2]["ipa"]) and _is_vowel(first["ipa"])
                and (tokens[i + 1]["word_class"] == "function" or first.get("stress") != 1)):
            last["ipa"], last["tag"] = "ɾ", "flapping"
            _annotate_phenomenon(token, "flapping")
        if last["ipa"] in {"t", "d", "s", "z"} and first["ipa"] == "j":
            merge = {"t": "tʃ", "d": "dʒ", "s": "ʃ", "z": "ʒ"}[last["ipa"]]
            last["ipa"], last["tag"] = merge, "palatalization"
            first["hidden"] = True
            _annotate_phenomenon(token, "palatalization")
            _annotate_phenomenon(tokens[i + 1], "palatalization")
        if last["ipa"] in {"n", "t", "d"}:
            bilabial = {"n": "m", "t": "p", "d": "b"}
            velar = {"n": "ŋ", "t": "k", "d": "ɡ"}
            place = (bilabial if first["ipa"] in {"b", "p", "m"} else
                     velar if first["ipa"] in {"k", "ɡ", "g"} else {}).get(last["ipa"])
            if place:
                last["ipa"], last["tag"] = place, "place_assimilation"
                _annotate_phenomenon(token, "place_assimilation")


def _highlight_stop(token: dict, tag: str) -> None:
    word = token["word"]
    end = len(word)
    if end > 1 and word[-1:].lower() == "e" and token["surface_phones"][-1]["ipa"] in {"p", "b", "t", "d", "k", "ɡ", "g"}:
        end -= 1
    token["text_highlights"].append({"start": max(0, end - 1), "end": end, "tag": tag})


def _pass4(tokens: list[dict], chunks: list[list[int]], style: str) -> None:
    chunk_of = {member: ci for ci, chunk in enumerate(chunks) for member in chunk}
    for i, token in enumerate(tokens):
        phones = token["surface_phones"]
        if not phones:
            continue
        next_phones = tokens[i + 1]["surface_phones"] if i + 1 < len(tokens) and chunk_of.get(i) == chunk_of.get(i + 1) else []
        next_first = next((p for p in next_phones if not p.get("hidden")), None)
        final = phones[-1]
        if style != "careful" and next_first and _is_consonant(next_first["ipa"]) and final["ipa"] in {"t", "d"} and len(phones) > 1 and _is_consonant(phones[-2]["ipa"]):
            final["tag"] = "elision"
            _highlight_stop(token, "elision")
            _annotate_phenomenon(token, "t_deletion")
        elif final["ipa"] in {"p", "b", "t", "d", "k", "ɡ", "g"} and (next_first and _is_consonant(next_first["ipa"]) or not next_phones and (i == len(tokens) - 1 or token["hard_barrier_after"])):
            final["tag"] = "unreleased"
            _highlight_stop(token, "unreleased")
            _annotate_phenomenon(token, "t_unreleased")


def _effective(phones: list[dict], reverse: bool = False) -> dict | None:
    values = reversed(phones) if reverse else iter(phones)
    return next((p for p in values if not p.get("hidden") and p.get("tag") not in {"unreleased", "elision"}), None)


def _pass5(tokens: list[dict], chunks: list[list[int]], accent: str, style: str) -> list[dict]:
    links = []
    chunk_of = {member: ci for ci, chunk in enumerate(chunks) for member in chunk}
    for i in range(len(tokens) - 1):
        left, right = tokens[i], tokens[i + 1]
        if left["hard_barrier_after"] or chunk_of.get(i) != chunk_of.get(i + 1):
            continue
        last = _effective(left["surface_phones"], True)
        first = _effective(right["surface_phones"])
        if not last or not first:
            continue
        link_type = None
        if (accent == "en-GB" and re.search(r"r(e)?$", lexical_key(left["word"])) and
                _is_vowel(last["ipa"]) and _is_vowel(first["ipa"])):
            last = {"id": f"p{left['idx']}-linking-r-{i}", "ipa": "ɹ", "stress": None, "tag": "linking_r"}
            left["surface_phones"].append(last)
            link_type = "linking_r"
        if link_type is None and _is_vowel(last["ipa"]) and _is_vowel(first["ipa"]) and style in {"natural", "casual"}:
            glide = "j" if last["ipa"] in J_VOWELS else "w" if last["ipa"] in W_VOWELS else ""
            if glide:
                phone = {"id": f"p{right['idx']}-glide-{i}", "ipa": glide, "stress": None, "tag": "glide"}
                right["surface_phones"].insert(0, phone)
                first, link_type = phone, "glide_j" if glide == "j" else "glide_w"
                _annotate_phenomenon(right, link_type)
        if link_type is None and last["ipa"] in RHOTIC and _is_vowel(first["ipa"]):
            link_type = "linking_r"
        if link_type is None and _is_consonant(last["ipa"]) and _is_vowel(first["ipa"]) and last["ipa"] != "ʔ":
            link_type = "cv_linking"
        if link_type is None and last["ipa"] == first["ipa"] and _is_consonant(last["ipa"]):
            link_type = "shared_consonant"
        if link_type:
            links.append({"from_phone_id": last["id"], "to_phone_id": first["id"], "from_word": left["word"], "to_word": right["word"], "type": link_type})
            _annotate_phenomenon(left, "linking")
            _annotate_phenomenon(right, "linking")
    return links


def _pronunciation_string(phones: list[dict], display_mode: str) -> str:
    visible = [phone for phone in phones if not phone.get("hidden")]
    markers = {}
    for index, phone in enumerate(visible):
        if phone.get("stress") in (1, 2):
            onset = index
            while onset > 0 and not _is_vowel(visible[onset - 1]["ipa"]):
                onset -= 1
            markers[onset] = ("ˈ" if phone["stress"] == 1 else "ˌ") if display_mode == "ipa" else ("'" if phone["stress"] == 1 else ",")
    return "".join(markers.get(index, "") + display_phone(phone, display_mode)
                   for index, phone in enumerate(visible))


def annotate(text: str, accent: str = "en-US", style: str = "natural", display_mode: str = "learner") -> dict:
    """Annotate one sentence with canonical and predicted surface pronunciations."""
    if not isinstance(text, str) or len(text) > 4000:
        raise ValueError("text must be a string of at most 4000 characters")
    options = {"accent": (accent, {"en-US", "en-GB"}, "en-US"),
               "style": (style, {"careful", "natural", "casual"}, "natural"),
               "display_mode": (display_mode, {"learner", "ipa"}, "learner")}
    for name, (value, allowed, default) in options.items():
        if value is None:
            options[name] = (default, allowed, default)
        elif not isinstance(value, str) or value not in allowed:
            raise ValueError(f"invalid {name}")
    accent, style, display_mode = (options[name][0] for name in ("accent", "style", "display_mode"))
    accent = accent if accent in {"en-US", "en-GB"} else "en-US"
    style = style if style in {"careful", "natural", "casual"} else "natural"
    display_mode = display_mode if display_mode in {"learner", "ipa"} else "learner"
    require_assets(accent)
    normalized = normalize_text(text)
    tags = _pos_tags(normalized)
    tokens = []
    for idx, (item, pos) in enumerate(zip(normalized, tags)):
        dictionary = []
        for spoken in item["spoken_words"]:
            dictionary.extend(pronunciation(spoken, pos, accent))
        dictionary = [dict(phone, id=f"p{idx}-d-{j}") for j, phone in enumerate(dictionary)]
        word = lexical_key(item["word"])
        negative = word in NEGATIVES
        tokens.append({**item, "idx": idx, "pos": pos, "word_class": "content" if negative or word not in FUNCTION_WORDS else "function",
                       "dictionary_phones": dictionary, "surface_phones": deepcopy(dictionary),
                       "dictionary": "".join(display_phone(phone, "ipa") for phone in dictionary),
                       "text_highlights": [], "phenomena": [], "merge_group": None, "chunk": None})
    chunks = build_chunks(tokens)
    for chunk_idx, members in enumerate(chunks):
        for member in members:
            tokens[member]["chunk"] = chunk_idx
    _pass1(tokens, style)
    _pass2(tokens, style, chunks, accent)
    _pass3(tokens, chunks, accent, style)
    _pass4(tokens, chunks, style)
    links = _pass5(tokens, chunks, accent, style)
    for token in tokens:
        for phone in token["surface_phones"]:
            phone["display"] = display_phone(phone, display_mode)
        token["surface"] = _pronunciation_string(token["surface_phones"], display_mode)
        token["ipa"] = _pronunciation_string(token["surface_phones"], "ipa")
        token["dictionary"] = _pronunciation_string(token["dictionary_phones"], "ipa")
        token["phenomenon"] = token["phenomena"][0] if token["phenomena"] else None
    return {"text": text, "accent": accent, "style": style, "display_mode": display_mode,
            "tokens": tokens, "chunks": [{"idx": i, "members": members} for i, members in enumerate(chunks)], "links": links}
