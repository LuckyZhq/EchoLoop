"""Phase 3: Input -> Output learning loop helpers (target recommendations, inflection matching, and SRS reward)."""
from __future__ import annotations

import random
import re
import time

from . import words

TOKEN_RE = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*")
DUE_SOON_WINDOW = 3 * 86400  # 3 days


def _is_single_word(item: dict) -> bool:
    en = str(item.get("en") or "").strip()
    if not en or " " in en:
        return False
    return item.get("type", "word") != "phrase"


def recommend_targets(
    vocab_items: list[dict],
    sentences: list[dict],
    limit_words: int = 5,
    limit_sentences: int = 2,
    now: float | None = None,
) -> dict:
    """Pick learning words (prioritizing due/new words, excluding known) and random saved sentences."""
    limit_words = max(0, min(20, int(limit_words)))
    limit_sentences = max(0, min(10, int(limit_sentences)))
    current_time = time.time() if now is None else now

    learning_words = [r for r in words.learning(vocab_items) if _is_single_word(r)]
    priority: list[dict] = []
    later: list[dict] = []
    for item in learning_words:
        srs = item.get("srs")
        if not srs or float(srs.get("due") or 0) <= current_time + DUE_SOON_WINDOW:
            priority.append(item)
        else:
            later.append(item)

    random.shuffle(priority)
    later.sort(key=lambda r: float((r.get("srs") or {}).get("due") or 0))
    if len(later) > limit_words:
        head = later[: max(limit_words * 2, 10)]
        random.shuffle(head)
        later = head + later[max(limit_words * 2, 10) :]

    chosen_words = (priority + later)[:limit_words]
    word_list = [
        {
            "en": str(w.get("en") or ""),
            "zh": str(w.get("zh") or ""),
            "phonetic": str(w.get("phonetic") or ""),
        }
        for w in chosen_words
    ]

    valid_sentences = [s for s in sentences if str(s.get("text") or "").strip()]
    sampled_sentences = (
        random.sample(valid_sentences, min(limit_sentences, len(valid_sentences)))
        if limit_sentences > 0 and valid_sentences
        else []
    )
    sentence_list = [
        {
            "text": str(s.get("text") or ""),
            "zh": str(s.get("zh") or ""),
        }
        for s in sampled_sentences
    ]
    return {"words": word_list, "sentences": sentence_list}


def _candidate_lemmas(token_lower: str) -> set[str]:
    """Generate candidate base forms for a lowercased English token."""
    w = token_lower.replace("’", "'")
    forms = {w}
    if w.endswith("'s") and len(w) > 2:
        w = w[:-2]
        forms.add(w)

    # Plurals & 3rd-person singular (-s, -es, -ies, -ves)
    if w.endswith("s") and len(w) > 2:
        forms.add(w[:-1])
    if w.endswith("es") and len(w) > 3:
        forms.add(w[:-2])
    if w.endswith("ies") and len(w) > 3:
        forms.add(w[:-3] + "y")
    if w.endswith("ves") and len(w) > 3:
        forms.add(w[:-3] + "f")
        forms.add(w[:-3] + "fe")

    # Past / past participle (-ed, -ied, doubled consonant)
    if w.endswith("ed") and len(w) > 3:
        stem = w[:-2]
        forms.add(stem)
        forms.add(w[:-1])  # silent -e (e.g., analyzed -> analyze)
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            forms.add(stem[:-1])  # doubled consonant (e.g., stopped -> stop)
    if w.endswith("ied") and len(w) > 3:
        forms.add(w[:-3] + "y")

    # Progressive / gerund (-ing, -ying, doubled consonant)
    if w.endswith("ing") and len(w) > 4:
        stem = w[:-3]
        forms.add(stem)
        forms.add(stem + "e")  # silent -e (e.g., analyzing -> analyze)
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            forms.add(stem[:-1])  # doubled consonant (e.g., running -> run)
    if w.endswith("ying") and len(w) > 4:
        forms.add(w[:-4] + "ie")

    # Comparatives & superlatives (-er, -ier, -est, -iest)
    if w.endswith("er") and len(w) > 3:
        stem = w[:-2]
        forms.add(stem)
        forms.add(w[:-1])
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            forms.add(stem[:-1])
    if w.endswith("ier") and len(w) > 3:
        forms.add(w[:-3] + "y")
    if w.endswith("est") and len(w) > 4:
        stem = w[:-3]
        forms.add(stem)
        forms.add(w[:-2])
        if len(stem) >= 2 and stem[-1] == stem[-2]:
            forms.add(stem[:-1])
    if w.endswith("iest") and len(w) > 4:
        forms.add(w[:-4] + "y")

    # Adverbs (-ly, -ily)
    if w.endswith("ly") and len(w) > 3:
        forms.add(w[:-2])
        forms.add(w[:-2] + "e")
        forms.add(w[:-1] + "e")  # e.g., simply -> simple
    if w.endswith("ily") and len(w) > 3:
        forms.add(w[:-3] + "y")

    return forms


def match_target_words(text: str, target_words: list[str] | None) -> dict:
    """Match target words against English text using tokenization and basic inflection rules."""
    cleaned_targets: list[str] = []
    seen_targets: set[str] = set()
    for raw in target_words or []:
        t = str(raw or "").strip()
        if not t:
            continue
        k = t.lower()
        if k not in seen_targets:
            seen_targets.add(k)
            cleaned_targets.append(t)

    if not cleaned_targets:
        return {"usedTargetWords": [], "missedTargetWords": []}

    lemma_to_forms: dict[str, list[str]] = {}
    for m in TOKEN_RE.finditer(text or ""):
        surface = m.group(0)
        for lemma in _candidate_lemmas(surface.lower()):
            bucket = lemma_to_forms.setdefault(lemma, [])
            if not any(existing.lower() == surface.lower() for existing in bucket):
                bucket.append(surface)

    used: list[dict] = []
    missed: list[str] = []
    for target in cleaned_targets:
        forms = lemma_to_forms.get(target.lower())
        if forms:
            used.append({"word": target, "matched": forms[0], "forms": forms})
        else:
            missed.append(target)
    return {"usedTargetWords": used, "missedTargetWords": missed}


def reward_target_words(target_words: list[str] | None, now: float | None = None) -> list[str]:
    """Record a contextual output review ('good') for each learning word successfully produced."""
    rewarded: list[str] = []
    seen: set[str] = set()
    vocab = words.load()
    for raw in (target_words or [])[:20]:
        en = str(raw or "").strip()
        k = en.lower()
        if not en or k in seen:
            continue
        seen.add(k)
        rec = words.find(vocab, en)
        if rec and rec.get("status") == "learning":
            if words.grade(en, "good", now=now):
                rewarded.append(rec.get("en") or en)
    return rewarded
