"""Whitespace-preserving token normalization for connected-speech analysis."""
from __future__ import annotations

import re

LEADING = "\"“‘([{"
TRAILING = "\"”’)]}.,;:!?—–…，、。；：！？"
HARD_PUNCTUATION = frozenset(".,;:!?—–…，、。；：！？")
TOKEN_RE = re.compile(r"\S+")
_CORE_RE = re.compile(
    r"\$?(?:\d{1,3}(?:,\d{3})+|\d+)(?::\d{2}|\.\d+)?(?:%|st|nd|rd|th)?"
    r"|[^\W\d_]+(?:['’][^\W\d_]+)*", re.IGNORECASE,
)
_WORD_RE = re.compile(r"[A-Za-z]+(?:['’][A-Za-z]+)*")

ONES = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
        "eighteen", "nineteen")
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def lexical_key(word: str) -> str:
    """Normalize apostrophes only for internal lookup and matching."""
    return word.lower().replace("’", "'")


def _cardinal(number: int) -> str:
    if number < 20:
        return ONES[number]
    if number < 100:
        tens, unit = divmod(number, 10)
        return TENS[tens] + (f"-{ONES[unit]}" if unit else "")
    if number < 1000:
        hundreds, rest = divmod(number, 100)
        return ONES[hundreds] + " hundred" + (f" {_cardinal(rest)}" if rest else "")
    for scale, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand")):
        if number >= scale:
            high, rest = divmod(number, scale)
            return _cardinal(high) + " " + name + (f" {_cardinal(rest)}" if rest else "")
    return "zero"


def _digits(value: str) -> str:
    return " ".join(ONES[int(ch)] for ch in value if ch.isdigit())


def _spoken(value: str) -> str | None:
    clean = value.strip(LEADING + TRAILING)
    match = re.fullmatch(r"\$(\d[\d,]*)(?:\.(\d+))?", clean)
    if match:
        amount = int(match[1].replace(",", ""))
        fraction = match[2]
        if fraction and len(fraction) > 2:
            return f"{_cardinal(amount)} point {_digits(fraction)} dollars"
        words = f"{_cardinal(amount)} {'dollar' if amount == 1 else 'dollars'}"
        cents = int(fraction.ljust(2, "0")) if fraction else 0
        if cents:
            words += f" and {_cardinal(cents)} {'cent' if cents == 1 else 'cents'}"
        return words
    match = re.fullmatch(r"(\d[\d,]*)(?:\.(\d+))?%", clean)
    if match:
        words = _cardinal(int(match[1].replace(",", "")))
        if match[2]:
            words += " point " + _digits(match[2])
        return words + " percent"
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", clean)
    if match and int(match[1]) <= 23 and int(match[2]) <= 59:
        hour, minute = int(match[1]), int(match[2])
        return _cardinal(hour) + (" o'clock" if not minute else (" oh " if minute < 10 else " ") + _cardinal(minute))
    match = re.fullmatch(r"(\d+)(st|nd|rd|th)", clean, re.I)
    if match:
        number = int(match[1])
        base = _cardinal(number)
        endings = {"zero": "zeroth", "one": "first", "two": "second", "three": "third",
                   "five": "fifth", "eight": "eighth", "nine": "ninth", "twelve": "twelfth"}
        head, sep, last = base.rpartition(" ")
        tail = last.split("-")
        final = tail[-1]
        tail[-1] = endings.get(final, final[:-1] + "ieth" if final.endswith("y") else final + "th")
        return head + sep + "-".join(tail)
    match = re.fullmatch(r"(\d+)\.(\d+)", clean)
    if match:
        whole = _cardinal(int(match[1]))
        fraction = _digits(match[2])
        return f"{whole} point {fraction}"
    if re.fullmatch(r"\d[\d,]*", clean):
        plain = clean.replace(",", "")
        if len(plain) > 1 and plain.startswith("0") or len(plain) > 9:
            return _digits(plain)
        number = int(plain)
        if len(plain) == 4 and 1100 <= number <= 2099:
            high, low = divmod(number, 100)
            if 2000 <= number <= 2009:
                return _cardinal(number)
            if low == 0:
                return f"{_cardinal(high)} hundred"
            return f"{_cardinal(high)} {'oh ' if low < 10 else ''}{_cardinal(low)}"
        return _cardinal(number)
    return None


def expand_tokens(tokens: list[str]) -> list[str | None]:
    """Return spoken words per original token; ordinary tokens map to None."""
    return [_spoken(token) for token in tokens]


def normalize_text(text: str) -> list[dict]:
    """Split attached punctuation while retaining offsets into the original text."""
    tokens = []
    pending_start = None
    for match in TOKEN_RE.finditer(text):
        raw = match.group()
        cores = list(_CORE_RE.finditer(raw))
        if not cores:
            if tokens:
                previous = tokens[-1]
                trailing = text[previous["char_end"]:match.end()]
                previous["text"] += trailing
                previous["trailing_punct"] += trailing
                previous["char_end"] = match.end()
                previous["hard_barrier_after"] |= any(ch in HARD_PUNCTUATION for ch in trailing)
            elif pending_start is None:
                pending_start = match.start()
            continue
        boundaries = [0]
        for left, right in zip(cores, cores[1:]):
            gap = raw[left.end():right.start()]
            hard = [offset + 1 for offset, ch in enumerate(gap) if ch in HARD_PUNCTUATION]
            boundaries.append(left.end() + (hard[-1] if hard else len(gap)))
        boundaries.append(len(raw))
        for i, core in enumerate(cores):
            start = match.start() + boundaries[i]
            if i == 0 and pending_start is not None:
                start, pending_start = pending_start, None
            end = match.start() + boundaries[i + 1]
            word_start, word_end = match.start() + core.start(), match.start() + core.end()
            word = text[word_start:word_end]
            leading = text[start:word_start]
            trailing = text[word_end:end]
            if tokens and any(ch in HARD_PUNCTUATION for ch in leading):
                tokens[-1]["hard_barrier_after"] = True
            spoken = _spoken(word)
            spoken_words = _WORD_RE.findall(spoken or word) or [word]
            tokens.append({"text": text[start:end], "word": word, "spoken_words": spoken_words,
                           "leading_punct": leading, "trailing_punct": trailing,
                           "char_start": start, "char_end": end,
                           "hard_barrier_after": any(ch in HARD_PUNCTUATION for ch in trailing)})
    return tokens
