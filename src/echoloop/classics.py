"""Public-domain book excerpts prepared through the normal article pipeline."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone

from . import reading

BOOKS = []
_open_lock = threading.Lock()
_book_progress_lock = threading.Lock()
def prefetch_next(pipeline, book_id: str, chapter_index: int) -> None:
    if pipeline is None:
        return
    chapters = book_chapters(book_id) or []
    following = next(
        (chapter for chapter in chapters
         if chapter["chapterIndex"] > chapter_index and chapter.get("section") != "hidden"),
        None,
    )
    if following and following.get("articleId"):
        reading.schedule_enrichment(following["articleId"], pipeline.dic)


def _parse_iso_ts(value: str | None) -> float:
    if not isinstance(value, str) or not value.strip():
        return 0.0
    try:
        return datetime.fromisoformat(value).timestamp()
    except ValueError:
        return 0.0


def book_last_read_at(book_id_or_book, progress: dict | None = None, chapters: list[dict] | None = None) -> float:
    """Return latest reading timestamp (seconds) across book progress and chapter readAt."""
    book_id = book_id_or_book["id"] if isinstance(book_id_or_book, dict) else book_id_or_book
    if chapters is None:
        chapters = (book_id_or_book.get("chapters") if isinstance(book_id_or_book, dict) else None) or book_chapters(book_id) or []
    if progress is None:
        progress = book_progress(book_id, chapters=chapters) or {}
    updated_ts = _parse_iso_ts(progress.get("updated_at"))
    max_ch_ts = max((float(ch.get("readAt") or 0) for ch in chapters), default=0.0)
    return max(updated_ts, max_ch_ts)


def book_progress(book_id: str, chapters: list[dict] | None = None) -> dict | None:
    if chapters is None:
        chapters = book_chapters(book_id)
    if chapters is None:
        return None
    from .book_importer import books_dir
    path = books_dir() / book_id / "progress.json"
    try:
        progress = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        progress = {}
    return {
        "book_id": book_id,
        "last_chapter_index": progress.get("last_chapter_index", 0),
        "last_sentence_index": progress.get("last_sentence_index", 0),
        "completed_chapters": sorted(set(progress.get("completed_chapters", [])) |
                                     {chapter["chapterIndex"] for chapter in chapters if chapter["completedAt"]}),
        "updated_at": progress.get("updated_at"),
        "client_session": progress.get("client_session", ""),
        "client_seq": progress.get("client_seq", 0),
    }


def update_book_progress(book_id: str, updates: dict) -> dict | None:
    chapters = book_chapters(book_id)
    if chapters is None:
        return None
    indices = {chapter["chapterIndex"] for chapter in chapters}
    for key in ("last_chapter_index", "last_sentence_index", "completed_chapter"):
        if key in updates and (type(updates[key]) is not int or updates[key] < 0):
            raise ValueError("invalid progress")
    if any(updates[key] not in indices for key in ("last_chapter_index", "completed_chapter") if key in updates):
        raise ValueError("invalid chapter")
    from .book_importer import _json_write, books_dir
    with _book_progress_lock:
        progress = book_progress(book_id)
        session = updates.get("client_session") if isinstance(updates.get("client_session"), str) else ""
        seq = updates.get("client_seq") if type(updates.get("client_seq")) is int else None
        stale = bool(session and seq is not None and progress.get("client_session") == session and
                     type(progress.get("client_seq")) is int and seq < progress["client_seq"])
        if stale and "completed_chapter" not in updates:
            return progress
        if not stale:
            if "last_chapter_index" in updates:
                if updates["last_chapter_index"] != progress["last_chapter_index"]:
                    progress["last_sentence_index"] = 0
                progress["last_chapter_index"] = updates["last_chapter_index"]
            if "last_sentence_index" in updates:
                progress["last_sentence_index"] = updates["last_sentence_index"]
            if session and seq is not None:
                progress["client_session"] = session
                progress["client_seq"] = seq
        if "completed_chapter" in updates:
            index = updates["completed_chapter"]
            progress["completed_chapters"] = sorted(set(progress["completed_chapters"]) | {index})
            chapter = next(chapter for chapter in chapters if chapter["chapterIndex"] == index)
            if chapter.get("articleId"):
                reading.mark_progress(chapter["articleId"], completed=True)
        progress["updated_at"] = datetime.now(timezone.utc).isoformat()
        _json_write(books_dir() / book_id / "progress.json", progress)
        return progress


def _builtin_chapters(book, saved):
    chapters = []
    for pos, chapter in enumerate(sorted(book["chapters"], key=lambda item: item["chapterIndex"]), 1):
        article = saved.get((book["id"], chapter["chapterIndex"]), {})
        chapters.append({
            "chapterIndex": chapter["chapterIndex"],
            "title": chapter["title"],
            "displayTitle": chapter["title"],
            "customTitle": "",
            "section": "body",
            "bodyIndex": pos,
            "wordCount": len(chapter["text"].split()),
            "pageStart": "",
            "pageEnd": "",
            "pageSource": "",
            "customPageStart": "",
            "articleId": article.get("id"),
            "readAt": article.get("readAt", 0),
            "completedAt": article.get("completedAt", 0),
        })
    return chapters


_INTERNAL_CHAPTER_KEYS = {"titleSource", "isTocLike", "hrefPath", "epubTypes"}


def _imported_chapters(book):
    from .book_importer import normalize_book_structure

    normalized = normalize_book_structure(book)
    chapters = []
    for item in normalized["chapters"]:
        progress = reading.article_progress(item["articleId"])
        custom_title = item.get("customTitle") or ""
        title = item.get("title") or ""
        chapter = {key: value for key, value in item.items() if key not in _INTERNAL_CHAPTER_KEYS}
        chapter["displayTitle"] = custom_title or title
        chapter["customTitle"] = custom_title
        chapter["readAt"] = progress.get("readAt", 0)
        chapter["completedAt"] = progress.get("completedAt", 0)
        chapters.append(chapter)
    return chapters


def _book_with_chapters(book, chapters):
    from .book_importer import normalize_book_structure

    last = max(chapters, key=lambda chapter: chapter["readAt"], default={})
    body_list = [ch for ch in chapters if (ch.get("section") or "body") == "body"]
    front_list = [ch for ch in chapters if ch.get("section") == "frontmatter"]
    back_list = [ch for ch in chapters if ch.get("section") == "backmatter"]
    if "sourceHash" in book or "revision" in book:
        structure = normalize_book_structure(book)["structure"]
    else:
        structure = {
            "mode": "auto",
            "bodyStartChapter": body_list[0]["chapterIndex"] if body_list else 1,
            "bodyStartPage": 1,
            "wordsPerPage": 250,
            "updatedAt": int(book.get("created") or 0),
        }
    return {
        **{key: value for key, value in book.items() if key not in ("chapters", "revision")},
        "totalChapters": len(chapters),
        "bodyChapters": len(body_list),
        "frontmatterChapters": len(front_list),
        "backmatterChapters": len(back_list),
        "completedBodyChapters": sum(bool(ch.get("completedAt")) for ch in body_list),
        "structure": structure,
        "wordCount": book.get("wordCount", sum(chapter["wordCount"] for chapter in chapters)),
        "completedChapters": sum(bool(chapter["completedAt"]) for chapter in chapters),
        "lastReadChapterId": last.get("articleId") if last.get("readAt") else None,
        "chapters": chapters,
    }


def book_chapters(book_id: str) -> list[dict] | None:
    from .book_importer import load_manifest
    manifest = load_manifest(book_id)
    if manifest:
        return _imported_chapters(manifest)
    book = next((item for item in BOOKS if item["id"] == book_id), None)
    if not book:
        return None
    saved = {(a["bookId"], a["chapterIndex"]): a for a in reading.list_articles(include_managed=False)
             if a["section"] == "classic" and a.get("bookId") and a.get("chapterIndex") is not None}
    return _builtin_chapters(book, saved)


def classic_chapter_meta(book_id: str, chapter_index: int | None) -> dict | None:
    """Return section, displayTitle, bodyIndex, and page metadata for a chapter."""
    if not book_id or chapter_index is None:
        return None
    chapters = book_chapters(book_id)
    if not chapters:
        return None
    ch = next((item for item in chapters if item["chapterIndex"] == chapter_index), None)
    if not ch:
        return None
    return {
        "section": ch.get("section") or "body",
        "bodyIndex": ch.get("bodyIndex"),
        "displayTitle": ch.get("displayTitle") or ch.get("title") or "",
        "pageStart": ch.get("pageStart") or "",
        "pageEnd": ch.get("pageEnd") or "",
        "pageSource": ch.get("pageSource") or "",
    }


def classic_book_info(book_id: str) -> dict | None:
    """Return compact classic book metadata for article reading view."""
    if not book_id:
        return None
    from .book_importer import load_manifest
    book = load_manifest(book_id) or next((item for item in BOOKS if item["id"] == book_id), None)
    if not book:
        return None
    meta = book.get("metadata") or {}
    return {
        "title": book.get("zhTitle") or book.get("title") or "",
        "originalTitle": book.get("title") or "",
        "author": book.get("author") or "",
        "firstPublishedYear": meta.get("firstPublishedYear"),
        "originalLanguage": meta.get("originalLanguage") or "",
        "textLanguage": book.get("language") or "",
        "translator": meta.get("translator") or "",
    }


def _resolve_resume_chapter(chapters: list[dict], prog: dict | None, last_read_id: str | None) -> dict | None:
    if not chapters:
        return None
    visible = [ch for ch in chapters if ch.get("section") != "hidden"]
    if not visible:
        return None
    body_chs = [ch for ch in visible if (ch.get("section") or "body") == "body"]
    completed_set = set((prog or {}).get("completed_chapters") or [])

    def _is_done(ch: dict) -> bool:
        return bool(ch.get("completedAt")) or ch["chapterIndex"] in completed_set

    last_pos = None
    last_idx = (prog or {}).get("last_chapter_index") if isinstance(prog, dict) else None
    if (prog or {}).get("updated_at") and isinstance(last_idx, int) and last_idx > 0:
        last_pos = next((i for i, ch in enumerate(chapters) if ch["chapterIndex"] == last_idx), None)
    elif last_read_id:
        last_pos = next((i for i, ch in enumerate(chapters) if ch.get("articleId") == last_read_id), None)

    if last_pos is not None:
        last_ch = chapters[last_pos]
        if last_ch.get("section") != "hidden" and not _is_done(last_ch):
            return last_ch
        if body_chs and all(_is_done(ch) for ch in body_chs):
            return None
        after = next((ch for ch in chapters[last_pos + 1:] if ch.get("section") != "hidden" and not _is_done(ch)), None)
        if after:
            return after
        return (
            next((ch for ch in body_chs if not _is_done(ch)), None)
            or next((ch for ch in visible if not _is_done(ch)), None)
        )

    return body_chs[0] if body_chs else visible[0]


def overview(summary=False) -> list[dict]:
    saved = {(a["bookId"], a["chapterIndex"]): a for a in reading.list_articles(include_managed=False)
             if a["section"] == "classic" and a.get("bookId") and a.get("chapterIndex") is not None}
    books = [_book_with_chapters(book, _builtin_chapters(book, saved)) for book in BOOKS]
    from . import book_catalog
    from .book_importer import imported_books
    for book in imported_books():
        if book_catalog.needs_enrichment(book):
            book_catalog.schedule_book_enrichment(book["id"])
        books.append({**_book_with_chapters(book, _imported_chapters(book)), "removable": True})
    progress_by_id = {}
    for book in books:
        chapters = book["chapters"]
        prog = book_progress(book["id"], chapters=chapters)
        progress_by_id[book["id"]] = prog
        completed_set = set(prog.get("completed_chapters", []))
        book["completedChapters"] = len(completed_set)
        book["completedBodyChapters"] = sum(
            1 for ch in chapters
            if (ch.get("section") or "body") == "body" and ch["chapterIndex"] in completed_set
        )
        book["lastReadAt"] = book_last_read_at(book, progress=prog, chapters=chapters)
    books.sort(key=lambda item: (
        0 if item["lastReadAt"] > 0 else 1,
        -item["lastReadAt"],
        -float(item.get("created") or 0),
    ))
    if summary:
        for book in books:
            chapters = book.pop("chapters")
            book["resumeChapter"] = _resolve_resume_chapter(
                chapters, progress_by_id.get(book["id"]), book.get("lastReadChapterId")
            )
    return books


def open_chapter(pipeline, book_id: str, chapter_index: int) -> dict:
    from .book_importer import load_manifest
    imported = load_manifest(book_id)
    if imported:
        chapter = next((item for item in imported["chapters"] if item["chapterIndex"] == chapter_index), None)
        if chapter and pipeline is not None:
            reading.schedule_enrichment(chapter["articleId"], pipeline.dic)
            prefetch_next(pipeline, book_id, chapter_index)
        return {"articleId": chapter["articleId"]} if chapter else {"error": "not found"}
    book = next((item for item in BOOKS if item["id"] == book_id), None)
    chapter = next((item for item in book["chapters"] if item["chapterIndex"] == chapter_index), None) if book else None
    if not chapter:
        return {"error": "not found"}
    with _open_lock:
        for article in reading.list_articles(include_managed=False):
            if (article["section"] == "classic" and article.get("bookId") == book_id
                    and article.get("chapterIndex") == chapter_index):
                return {"articleId": article["id"]}
        key = f"classic:{book_id}:{chapter_index}"
        with pipeline._jobs_lock:
            for job in pipeline.jobs.values():
                if job.url == key and job.stage not in ("done", "error"):
                    return {"job": job.to_json()}
        job = reading.submit_article(
            pipeline, chapter["text"], chapter["title"], key=key,
            extra={"section": "classic", "bookId": book_id, "chapterIndex": chapter_index},
        )
        return {"job": job.to_json()}
