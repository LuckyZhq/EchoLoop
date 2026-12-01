"""Local search across saved words, sentences, videos and reading units."""
from __future__ import annotations

import json
import math
import re
import threading
from pathlib import Path
from urllib.parse import quote

from . import book_importer, config, reading, words

_TYPES = ("vocab", "sentence", "video", "article")
_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_cache = {}
_cache_lock = threading.RLock()


def _json_file(path: Path, seen: set):
    seen.add(path)
    try:
        stat = path.stat()
        version = (stat.st_mtime_ns, stat.st_size)
        cached = _cache.get(path)
        if cached and cached[0] == version:
            return cached[1], stat.st_mtime
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected an object")
        _cache[path] = (version, data)
        return data, stat.st_mtime
    except (OSError, ValueError, UnicodeError):
        _cache.pop(path, None)
        return None, 0


def _directories(root: Path):
    try:
        return sorted(root.iterdir(), key=lambda path: path.name)
    except OSError:
        return []


def _source_href(item, fallback):
    video_id = item.get("videoId") or ""
    if isinstance(video_id, str) and _SAFE_ID.fullmatch(video_id):
        if (config.LIBRARY_DIR / video_id / "data.json").is_file():
            return f"/player/{quote(video_id, safe='')}?t={_url_time(item.get('time'))}"
    article_id = item.get("articleId") or ""
    if isinstance(article_id, str) and reading.ARTICLE_ID.fullmatch(article_id):
        if reading.article_path(article_id).is_file():
            try:
                index = max(0, int(item.get("sentenceIndex") or 0))
            except (TypeError, ValueError, OverflowError):
                index = 0
            return f"/reading/{article_id}#s{index}"
    return fallback


def _time(value):
    try:
        seconds = float(value or 0)
        return max(0, seconds) if math.isfinite(seconds) else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _timestamp(value):
    seconds = int(_time(value))
    if seconds >= 3600:
        return f"{seconds // 3600}:{seconds // 60 % 60:02d}:{seconds % 60:02d}"
    return f"{seconds // 60}:{seconds % 60:02d}"


def _url_time(value):
    seconds = _time(value)
    return str(int(seconds)) if seconds == int(seconds) else str(seconds)


def _matches(value, terms):
    text = str(value or "").casefold()
    return bool(text) and all(term in text for term in terms)


def _snippet(value, terms, width=180):
    text = str(value or "")
    if len(text) <= width:
        return text
    folded = text.casefold()
    positions = [folded.find(term) for term in terms]
    positions = [position for position in positions if position >= 0]
    start = max(0, (min(positions) if positions else 0) - width // 3)
    end = min(len(text), start + width)
    return ("…" if start else "") + text[start:end] + ("…" if end < len(text) else "")


def _article_data(path, article_id, seen):
    data, modified = _json_file(path, seen)
    if not data:
        return None, 0
    if not data.get("classicManaged"):
        return data, modified
    book_id = data.get("bookId")
    index = data.get("chapterIndex")
    if not isinstance(book_id, str) or not book_importer.BOOK_ID.fullmatch(book_id):
        return None, 0
    manifest, _ = _json_file(book_importer.books_dir() / book_id / "manifest.json", seen)
    if not manifest or manifest.get("id") != book_id or not isinstance(manifest.get("chapters"), list):
        return None, 0
    if not any(isinstance(chapter, dict) and chapter.get("chapterIndex") == index
               for chapter in manifest.get("chapters", [])):
        return None, 0
    try:
        chapter_path = book_importer.chapter_path(book_id, manifest.get("revision"), index)
    except ValueError:
        return None, 0
    chapter, modified = _json_file(chapter_path, seen)
    if not chapter or chapter.get("id") != article_id:
        return None, 0
    return {**chapter, "_book_title": manifest.get("title", "")}, modified


def search_all(query: str, scope: str = "all", limit: int = 30) -> dict:
    query = str(query or "").strip()
    counts = dict.fromkeys(_TYPES, 0)
    empty = {"query": query, "total": 0, "counts": counts, "results": []}
    terms = query.casefold().split()
    if not terms or not any(character.isalnum() for character in query):
        return empty
    if scope not in (*_TYPES, "all"):
        scope = "all"
    try:
        limit = max(0, int(limit))
    except (TypeError, ValueError, OverflowError):
        limit = 30

    matches = []
    seen = set()

    def add(kind, rank, updated, order, result):
        counts[kind] += 1
        if scope == "all" or scope == kind:
            matches.append((rank, -updated, order, result))

    for order, item in enumerate(words.load()):
        if not isinstance(item, dict):
            continue
        en, zh = str(item.get("en") or ""), str(item.get("zh") or "")
        if " ".join(en.casefold().split()) == " ".join(terms):
            rank = 0
        elif _matches(en, terms) or _matches(item.get("sentence"), terms):
            rank = 2
        elif _matches(zh, terms) or _matches(item.get("note"), terms):
            rank = 3
        else:
            continue
        status = item.get("status") or "learning"
        context = item.get("sentence") if _matches(item.get("sentence"), terms) else item.get("note", "")
        add("vocab", rank, _time(item.get("added")), order, {
            "type": "vocab", "title": en, "subtitle": status, "status": status,
            "text": en, "zh": zh, "context": _snippet(context, terms),
            "href": _source_href(item, "/vocab"),
        })

    for order, item in enumerate(words.load_sentences()):
        if not isinstance(item, dict):
            continue
        title, text, zh = (str(item.get(key) or "") for key in ("title", "text", "zh"))
        rank = (1 if _matches(title, terms) else 2 if _matches(text, terms)
                else 3 if _matches(zh, terms) else None)
        if rank is not None:
            add("sentence", rank, _time(item.get("added")), order, {
                "type": "sentence", "title": title or "收藏句子", "subtitle": "收藏句子",
                "text": _snippet(text, terms), "zh": _snippet(zh, terms),
                "href": _source_href(item, "/sentences"),
            })

    with _cache_lock:
        for directory in _directories(config.LIBRARY_DIR):
            if not _SAFE_ID.fullmatch(directory.name):
                continue
            data, modified = _json_file(directory / "data.json", seen)
            if not data:
                continue
            title = str(data.get("title") or directory.name)
            cues = data.get("cues") if isinstance(data.get("cues"), list) else []
            if _matches(title, terms):
                add("video", 1, modified, -1, {
                    "type": "video", "title": title, "subtitle": "视频 · 0:00",
                    "text": title, "zh": "", "href": f"/player/{quote(directory.name, safe='')}?t=0",
                })
            for index, cue in enumerate(cues):
                if not isinstance(cue, dict):
                    continue
                text, zh = str(cue.get("text") or ""), str(cue.get("zh") or "")
                rank = 2 if _matches(text, terms) else 3 if _matches(zh, terms) else None
                if rank is None:
                    continue
                start = _time(cue.get("start"))
                add("video", rank, modified, index, {
                    "type": "video", "title": title, "subtitle": f"视频 · {_timestamp(start)}",
                    "text": _snippet(text, terms), "zh": _snippet(zh, terms),
                    "href": f"/player/{quote(directory.name, safe='')}?t={_url_time(start)}",
                })

        for directory in _directories(reading.ARTICLES_DIR):
            article_id = directory.name
            if not reading.ARTICLE_ID.fullmatch(article_id):
                continue
            data, modified = _article_data(directory / "data.json", article_id, seen)
            if not data:
                continue
            title = str(data.get("title") or "文章")
            section = data.get("section") or ("periodical" if data.get("graded") else "custom")
            category = {"periodical": "外刊", "classic": "名著"}.get(section, "自定义文章")
            source = data.get("_book_title") or data.get("sourceName") or ""
            subtitle = f"{category} · {source}" if source else category
            cues = data.get("cues") if isinstance(data.get("cues"), list) else []
            if _matches(title, terms):
                first = cues[0] if cues and isinstance(cues[0], dict) else {}
                first_index = first.get("i", 0)
                if not isinstance(first_index, int) or first_index < 0:
                    first_index = 0
                add("article", 1, modified, -1, {
                    "type": "article", "title": title, "subtitle": subtitle,
                    "text": title, "zh": "", "href": f"/reading/{article_id}#s{first_index}",
                })
            for index, cue in enumerate(cues):
                if not isinstance(cue, dict):
                    continue
                text, zh = str(cue.get("text") or ""), str(cue.get("zh") or "")
                rank = 2 if _matches(text, terms) else 3 if _matches(zh, terms) else None
                if rank is None:
                    continue
                sentence_index = cue.get("i", index)
                if not isinstance(sentence_index, int) or sentence_index < 0:
                    sentence_index = index
                add("article", rank, modified, index, {
                    "type": "article", "title": title, "subtitle": subtitle,
                    "text": _snippet(text, terms), "zh": _snippet(zh, terms),
                    "href": f"/reading/{article_id}#s{sentence_index}",
                })
        for path in set(_cache) - seen:
            del _cache[path]

    matches.sort(key=lambda match: match[:3])
    return {"query": query, "total": len(matches), "counts": counts,
            "results": [match[3] for match in matches[:limit]]}
