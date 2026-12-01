"""Offline pronunciation lookup and ARPAbet-to-IPA conversion."""
from __future__ import annotations

import re

from .assets import STRONG_CITATION, citation_pronunciation, load_assets, require_assets
from .normalizer import lexical_key

ARPABET_TO_IPA = {
    "AA": "ɑ", "AE": "æ", "AH": "ə", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ",
    "B": "b", "CH": "tʃ", "D": "d", "DH": "ð", "EH": "ɛ", "EY": "eɪ",
    "F": "f", "G": "ɡ", "HH": "h", "IH": "ɪ", "IY": "i", "JH": "dʒ",
    "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ", "OW": "oʊ",
    "OY": "ɔɪ", "P": "p", "R": "ɹ", "S": "s", "SH": "ʃ", "T": "t",
    "TH": "θ", "UH": "ʊ", "UW": "u", "V": "v", "W": "w", "Y": "j",
    "Z": "z", "ZH": "ʒ",
}
VOWELS = frozenset("ɑ æ ə ʌ ɔ aʊ aɪ ɛ eɪ ɪ i oʊ ɔɪ ʊ u ɚ ɝ ɒ ɜ".split())


def arpabet_to_ipa(phones: list[str]) -> list[dict]:
    result = []
    for raw in phones:
        match = re.fullmatch(r"([A-Z]+)([012])?", raw.upper())
        if not match:
            continue
        name, stress_text = match.groups()
        stress = int(stress_text) if stress_text else None
        if name in {"IY", "UW"}:
            base = ARPABET_TO_IPA.get(name, "")
            ipa = base + "ː" if name == "UW" or stress in (1, 2) else base
        elif name == "AH" and stress in (1, 2):
            ipa = "ʌ"
        elif name == "ER":
            ipa = "ɚ" if stress == 0 else "ɝ"
        else:
            ipa = ARPABET_TO_IPA.get(name, "")
        if ipa:
            result.append({"ipa": ipa, "stress": stress, "arpabet": raw.upper()})
    return result


def _ipa_tokens(raw: list[str]) -> list[dict]:
    result, stress = [], None
    for item in raw:
        if item in ("ˈ", "ˌ"):
            stress = 1 if item == "ˈ" else 2
            continue
        if item.startswith(("ˈ", "ˌ")):
            result.append({"ipa": item[1:], "stress": 1 if item[0] == "ˈ" else 2})
        else:
            result.append({"ipa": item, "stress": stress})
        stress = None
    return result


def _pos_matches(expected: str, pos: str) -> bool:
    expected = expected.upper()
    pos = pos.upper()
    if expected in ("N", "NOUN"):
        return pos in ("N", "NN", "NNS", "NNP", "NNPS", "PROPN")
    if expected in ("V", "VERB"):
        return pos.startswith("V") or pos == "AUX"
    if expected in ("ADJ", "J"):
        return pos.startswith("JJ")
    if expected in ("ADV", "R"):
        return pos.startswith("RB")
    return pos.startswith(expected)


def _homograph(word: str, pos: str, entries: list[dict]) -> list[str] | None:
    for entry in entries:
        if _pos_matches(entry["pos"], pos):
            return entry["first"]
    return entries[0]["second"] if entries else None


def _rule_g2p(word: str) -> list[str]:
    """Small deterministic grapheme fallback used when the optional checkpoint is absent."""
    word = re.sub(r"[^a-z']", "", lexical_key(word))
    rules = (("tion", "SH AH0 N"), ("sion", "ZH AH0 N"), ("tch", "CH"), ("dge", "JH"),
             ("igh", "AY1"), ("eigh", "EY1"), ("ough", "AO1"), ("ch", "CH"), ("sh", "SH"),
             ("th", "TH"), ("ph", "F"), ("ng", "NG"), ("ck", "K"), ("qu", "K W"),
             ("ee", "IY1"), ("ea", "IY1"), ("oo", "UW1"), ("ai", "EY1"), ("ay", "EY1"),
             ("oa", "OW1"), ("ow", "AW1"), ("ou", "AW1"), ("oi", "OY1"), ("oy", "OY1"),
             ("er", "ER0"), ("ar", "AA1 R"), ("or", "AO1 R"), ("a_e", "EY1"),
             ("i_e", "AY1"), ("o_e", "OW1"), ("u_e", "UW1"))
    out, i = [], 0
    while i < len(word):
        matched = False
        for spelling, phonemes in rules:
            if word.startswith(spelling, i):
                out.extend(phonemes.split())
                i += len(spelling)
                matched = True
                break
        if matched:
            continue
        letter = word[i]
        out.extend({"a": ["AE0"], "e": ["EH0"], "i": ["IH0"], "o": ["AA0"], "u": ["AH0"],
                    "c": ["K"], "j": ["JH"], "x": ["K", "S"], "y": ["Y"]}.get(letter, [letter.upper()]))
        i += 1
    return out


_GRAPHEMES = ["<pad>", "<unk>", "</s>"] + list("abcdefghijklmnopqrstuvwxyz")
_PHONEMES = ["<pad>", "<unk>", "<s>", "</s>"] + "AA0 AA1 AA2 AE0 AE1 AE2 AH0 AH1 AH2 AO0 AO1 AO2 AW0 AW1 AW2 AY0 AY1 AY2 B CH D DH EH0 EH1 EH2 ER0 ER1 ER2 EY0 EY1 EY2 F G HH IH0 IH1 IH2 IY0 IY1 IY2 JH K L M N NG OW0 OW1 OW2 OY0 OY1 OY2 P R S SH T TH UH0 UH1 UH2 UW UW0 UW1 UW2 V W Y Z ZH".split()


def _numpy_g2p(word: str, weights: dict) -> list[str] | None:
    """Run the local GRU checkpoint in NumPy if it is present and shape-compatible."""
    try:
        import numpy as np

        grapheme_ids = {value: i for i, value in enumerate(_GRAPHEMES)}
        indices = [grapheme_ids.get(char, 1) for char in word.lower()] + [2]
        enc = np.take(weights["enc_emb"], np.asarray(indices)[None, :], axis=0)

        def cell(x, h, prefix):
            w_ih, w_hh = weights[prefix + "w_ih"], weights[prefix + "w_hh"]
            input_gates = x @ w_ih.T + weights[prefix + "b_ih"]
            hidden_gates = h @ w_hh.T + weights[prefix + "b_hh"]
            split = input_gates.shape[-1] * 2 // 3
            rz_ih, n_ih = input_gates[:, :split], input_gates[:, split:]
            rz_hh, n_hh = hidden_gates[:, :split], hidden_gates[:, split:]
            r, z = np.split(1.0 / (1.0 + np.exp(-(rz_ih + rz_hh))), 2, axis=-1)
            n = np.tanh(n_ih + r * n_hh)
            return (1 - z) * n + z * h

        h = np.zeros((1, weights["enc_w_hh"].shape[-1]), dtype=np.float32)
        for x in enc.transpose(1, 0, 2):
            h = cell(x, h, "enc_")
        decoder = weights["dec_emb"]
        output, idx = [], 2
        for _ in range(20):
            h = cell(np.take(decoder, [idx], axis=0), h, "dec_")
            idx = int((h @ weights["fc_w"].T + weights["fc_b"]).argmax())
            if idx == 3:
                break
            output.append(_PHONEMES[idx] if idx < len(_PHONEMES) else "<unk>")
        return output or None
    except (ImportError, KeyError, ValueError, IndexError):
        return None


def pronunciation(word: str, pos: str = "", accent: str = "en-US") -> list[dict]:
    assets = load_assets()
    require_assets(accent, assets)
    key = re.sub(r"[^a-z']", "", lexical_key(word))
    # The local homograph table reverses the present/past entries for "read".
    if key == "read":
        raw = ["R", "EH1", "D"] if pos.upper() in {"VBD", "VBN"} else ["R", "IY1", "D"]
    elif key == "the" and accent.lower() != "en-gb":
        raw = ["DH", "IY1"]
    else:
        raw = _homograph(key, pos, assets["homographs"].get(key, []))
    if raw is None and accent.lower() == "en-gb":
        variants = assets["british"].get(key, [])
        raw = next((variant for variant in variants if any(p.startswith("ˈ") for p in variant)), variants[0]) if variants and key in STRONG_CITATION else (variants[0] if variants else None)
        phones = _ipa_tokens(raw) if raw else []
        if phones:
            return phones
    if raw is None:
        raw = citation_pronunciation(key, assets["cmu"].get(key, []))
    if raw is None:
        raw = _numpy_g2p(key, assets["g2p_weights"] or {})
    if raw is None:
        raw = _rule_g2p(key)
    return arpabet_to_ipa(raw)
