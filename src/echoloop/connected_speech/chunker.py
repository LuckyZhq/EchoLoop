"""Text-only dynamic-programming prosodic grouping; no audio or timing assumptions."""
from __future__ import annotations

from .normalizer import lexical_key

FUNCTION_WORDS = frozenset("a an the and but or of to for from at as than that can could would should must have has had was were do does am are he him his her them us you your some there this these those my our their its any each every no all both i me we she they it in on with by into onto upon over under through until since after before against between without within toward across among if so nor because while i'm you're he's she's it's we're they're i've you've we've they've i'll you'll he'd she'd we'd they'd".split())
FORWARD_LEANERS = frozenset("a an the to for from at as than of in on with by into onto over under through until since after before against between without within toward across among and but or because if so nor that who whom which whose although though whereas however therefore nevertheless i you he she it we they my your his her its our their i'm you're he's she's it's we're they're".split())
OBJECTS = frozenset("me you him her it us them some any all both each every".split())
AUXILIARIES = frozenset("am is are was were be been being can could will would shall should may might must do does did have has had".split())
NEGATIVES = frozenset("can't couldn't won't wouldn't shouldn't don't doesn't didn't isn't aren't wasn't weren't haven't hasn't hadn't".split())
PAIRS = frozenset({("kind", "of"), ("sort", "of"), ("lot", "of"), ("out", "of"), ("going", "to"), ("want", "to"), ("got", "to"), ("have", "to"), ("could", "you"), ("would", "you"), ("did", "you"), ("don't", "know"), ("what", "are"), ("what", "do"), ("worry", "about")})
SOFT_PAUSE_BEFORE = frozenset("which who whom whose although though whereas however therefore nevertheless".split())
VOWELS = frozenset("ɑ æ ɐ ə ʌ ɔ aʊ aɪ ɛ eɪ ɪ i oʊ ɔɪ ʊ u ɚ ɝ ɒ ɜ".split())


def _vowel(phone: str) -> bool:
    return phone in VOWELS or phone.startswith(tuple(VOWELS))


def _edge(token: dict, first: bool) -> str:
    phones = token.get("dictionary_phones", [])
    for phone in (phones if first else reversed(phones)):
        value = phone.get("ipa", "")
        if value and not phone.get("hidden"):
            return value
    return ""


def _join_score(left: dict, right: dict) -> float:
    if left.get("hard_barrier_after"):
        return float("-inf")
    a, b = lexical_key(left["word"]), lexical_key(right["word"])
    score = 0.0
    if a in FORWARD_LEANERS:
        score += 1.5
    if b in OBJECTS or b in ("a", "an", "the"):
        score += 1.5
    if a in AUXILIARIES or a in NEGATIVES:
        score += 1.0
    if (a, b) in PAIRS:
        score += 2.0
    last, first = _edge(left, False), _edge(right, True)
    if last and first:
        if _vowel(last) and not _vowel(first):
            score += 1.0
        elif not _vowel(last) and _vowel(first):
            score += 1.0
        elif not _vowel(last) and not _vowel(first) and last == first:
            score += 1.0
        elif _vowel(last) and _vowel(first):
            score += 1.5 if a.endswith(("r", "re")) else 0.5
        if last in {"t", "d", "s", "z"} and first == "j":
            score += 1.5
        if last in {"n", "t", "d"} and first in {"b", "p", "m", "k", "ɡ", "g"}:
            score += 1.5
    if b in SOFT_PAUSE_BEFORE:
        score -= 1.0
    return score


def build_chunks(tokens: list[dict], max_words: int = 4) -> list[list[int]]:
    """Partition word tokens; punctuation is a mandatory boundary."""
    n = len(tokens)
    if not n:
        return []
    best = [float("-inf")] * (n + 1)
    previous = [0] * (n + 1)
    best[0] = 0.0
    for end in range(1, n + 1):
        for start in range(max(0, end - max_words), end):
            scores = [_join_score(tokens[i], tokens[i + 1]) for i in range(start, end - 1)]
            if any(score == float("-inf") for score in scores):
                continue
            group_score = sum(max(-1.0, score - 0.75) for score in scores)
            value = best[start] + group_score
            if value > best[end]:
                best[end], previous[end] = value, start
    chunks, end = [], n
    while end:
        start = previous[end]
        chunks.append(list(range(start, end)))
        end = start
    return list(reversed(chunks))
