"""Import EPUB chapters into the existing article reader."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

from . import epub_parser, reading

BOOK_ID = re.compile(r"^b[0-9a-f]{32}$")
REVISION = re.compile(r"^[0-9a-f]{32}$")
VALID_SECTIONS = {"frontmatter", "body", "backmatter", "hidden"}
_import_lock = threading.Lock()


def _recompute_body_indices(chapters: list[dict]) -> None:
    counter = 0
    for ch in chapters:
        if ch.get("section") == "body":
            counter += 1
            ch["bodyIndex"] = counter
        else:
            ch["bodyIndex"] = None


def normalize_book_structure(manifest: dict) -> dict:
    """Ensure manifest has top-level structure and per-chapter section/page metadata without disk writes."""
    raw_chapters = manifest.get("chapters") or []
    raw_struct = manifest.get("structure")
    has_struct = (
        isinstance(raw_struct, dict)
        and bool(raw_chapters)
        and all(isinstance(ch, dict) and ch.get("section") in VALID_SECTIONS for ch in raw_chapters)
    )
    if has_struct:
        body_start_page = max(1, int(raw_struct.get("bodyStartPage") or 1))
        words_per_page = max(50, min(2000, int(raw_struct.get("wordsPerPage") or 250)))
        chapters = []
        needs_pages = False
        for ch in raw_chapters:
            item = dict(ch)
            item.setdefault("customTitle", "")
            item.setdefault("epubPageStart", "")
            item.setdefault("epubPageEnd", "")
            item.setdefault("customPageStart", "")
            item.setdefault("pageStart", "")
            item.setdefault("pageEnd", "")
            item.setdefault("pageSource", "")
            if item.get("section") == "body" and not item.get("pageStart"):
                needs_pages = True
            chapters.append(item)
        _recompute_body_indices(chapters)
        if needs_pages:
            chapters = epub_parser.compute_chapter_pages(
                chapters, body_start_page=body_start_page, words_per_page=words_per_page
            )
        first_body = next((ch["chapterIndex"] for ch in chapters if ch.get("section") == "body"), 1)
        structure = {
            "mode": raw_struct.get("mode") if raw_struct.get("mode") in ("auto", "manual") else "auto",
            "bodyStartChapter": int(raw_struct.get("bodyStartChapter") or first_body),
            "bodyStartPage": body_start_page,
            "wordsPerPage": words_per_page,
            "updatedAt": int(raw_struct.get("updatedAt") or manifest.get("created") or 0),
        }
        return {**manifest, "structure": structure, "chapters": chapters}

    seed = []
    for ch in raw_chapters:
        item = dict(ch)
        item.setdefault("customTitle", "")
        item.setdefault("epubPageStart", "")
        item.setdefault("epubPageEnd", "")
        item.setdefault("customPageStart", "")
        seed.append(item)
    classified, first_body_pos = epub_parser.classify_and_paginate_chapters(
        seed, book_title=manifest.get("title") or "", body_start_page=1, words_per_page=250
    )
    chapters = []
    for orig, calc in zip(raw_chapters, classified):
        item = dict(orig)
        item["title"] = orig.get("title") or calc.get("title") or ""
        item["customTitle"] = orig.get("customTitle") or ""
        item["section"] = calc["section"]
        item["bodyIndex"] = calc.get("bodyIndex")
        item["epubPageStart"] = orig.get("epubPageStart") or ""
        item["epubPageEnd"] = orig.get("epubPageEnd") or ""
        item["customPageStart"] = orig.get("customPageStart") or ""
        item["pageStart"] = calc.get("pageStart", "")
        item["pageEnd"] = calc.get("pageEnd", "")
        item["pageSource"] = calc.get("pageSource", "")
        chapters.append(item)
    first_body_ch = next((ch["chapterIndex"] for ch in chapters if ch.get("section") == "body"), None)
    if first_body_ch is None and chapters:
        idx = min(max(0, first_body_pos - 1), len(chapters) - 1)
        first_body_ch = chapters[idx]["chapterIndex"]
    structure = {
        "mode": "auto",
        "bodyStartChapter": first_body_ch or 1,
        "bodyStartPage": 1,
        "wordsPerPage": 250,
        "updatedAt": int(manifest.get("created") or 0),
    }
    return {**manifest, "structure": structure, "chapters": chapters}


def update_book_structure(book_id: str, payload: dict) -> dict | None:
    """Update chapter sectioning, custom titles, and page mapping atomically."""
    if not isinstance(payload, dict):
        raise ValueError("请求格式无效。")
    with _import_lock:
        manifest = load_manifest(book_id)
        if not manifest:
            return None
        normalized = normalize_book_structure(manifest)
        cur_struct = normalized["structure"]

        is_reset = payload.get("resetAuto") is True
        if "bodyStartPage" in payload and payload["bodyStartPage"] is not None:
            bsp = payload["bodyStartPage"]
            if type(bsp) is not int or bsp < 1:
                raise ValueError("正文第 1 章起始页码必须是大于 0 的整数。")
            body_start_page = bsp
        else:
            body_start_page = 1 if is_reset else int(cur_struct.get("bodyStartPage") or 1)

        if "wordsPerPage" in payload and payload["wordsPerPage"] is not None:
            wpp = payload["wordsPerPage"]
            if type(wpp) is not int or wpp < 50 or wpp > 2000:
                raise ValueError("估算密度（词/页）需在 50 到 2000 之间。")
            words_per_page = wpp
        else:
            words_per_page = 250 if is_reset else int(cur_struct.get("wordsPerPage") or 250)

        now_ts = int(time.time())
        if is_reset:
            seed = []
            for ch in normalized["chapters"]:
                item = dict(ch)
                item["customTitle"] = ""
                item["customPageStart"] = ""
                if item.get("titleSource") == "fallback":
                    item["raw_title"] = ""
                else:
                    item["raw_title"] = item.get("title") or ""
                seed.append(item)
            classified, _ = epub_parser.classify_and_paginate_chapters(
                seed,
                book_title=manifest.get("title") or "",
                body_start_page=body_start_page,
                words_per_page=words_per_page,
            )
            updated_chapters = []
            for orig, calc in zip(normalized["chapters"], classified):
                item = dict(orig)
                item["title"] = calc.get("title") or orig.get("title") or ""
                item["customTitle"] = ""
                item["section"] = calc["section"]
                item["bodyIndex"] = calc.get("bodyIndex")
                item["customPageStart"] = ""
                item["pageStart"] = calc.get("pageStart", "")
                item["pageEnd"] = calc.get("pageEnd", "")
                item["pageSource"] = calc.get("pageSource", "")
                updated_chapters.append(item)
            first_body = next((ch["chapterIndex"] for ch in updated_chapters if ch["section"] == "body"), 1)
            manifest["chapters"] = updated_chapters
            manifest["structure"] = {
                "mode": "auto",
                "bodyStartChapter": first_body,
                "bodyStartPage": body_start_page,
                "wordsPerPage": words_per_page,
                "updatedAt": now_ts,
            }
        else:
            chapters = [dict(ch) for ch in normalized["chapters"]]
            by_idx = {ch["chapterIndex"]: ch for ch in chapters}
            if "bodyStartChapter" in payload and payload["bodyStartChapter"] is not None:
                bsc = payload["bodyStartChapter"]
                if type(bsc) is not int or bsc not in by_idx:
                    raise ValueError("无效的正文起始章节。")
                if "chapters" not in payload or payload["chapters"] is None:
                    for ch in chapters:
                        idx = ch["chapterIndex"]
                        sec = ch.get("section") or "body"
                        if idx < bsc:
                            if sec != "hidden":
                                ch["section"] = "frontmatter"
                        elif idx == bsc:
                            ch["section"] = "body"
                        else:
                            if sec == "frontmatter":
                                ch["section"] = "body"

            if "chapters" in payload and payload["chapters"] is not None:
                entries = payload["chapters"]
                if not isinstance(entries, list):
                    raise ValueError("章节配置列表格式无效。")
                for entry in entries:
                    if not isinstance(entry, dict):
                        raise ValueError("章节配置项格式无效。")
                    cidx = entry.get("chapterIndex")
                    if type(cidx) is not int or cidx not in by_idx:
                        raise ValueError("包含无效的章节序号。")
                    target = by_idx[cidx]
                    if "section" in entry and entry["section"] is not None:
                        sec = entry["section"]
                        if sec not in VALID_SECTIONS:
                            raise ValueError("章节分区只能为前言、正文、附录或隐藏。")
                        target["section"] = sec
                    if "customTitle" in entry and entry["customTitle"] is not None:
                        target["customTitle"] = re.sub(r"\s+", " ", str(entry["customTitle"])).strip()[:200]
                    if "customPageStart" in entry and entry["customPageStart"] is not None:
                        target["customPageStart"] = re.sub(r"\s+", " ", str(entry["customPageStart"])).strip()[:32]

            if not any(ch.get("section") == "body" for ch in chapters):
                raise ValueError("至少需要保留 1 个正文章节。")

            _recompute_body_indices(chapters)
            chapters = epub_parser.compute_chapter_pages(
                chapters, body_start_page=body_start_page, words_per_page=words_per_page
            )
            first_body = next(ch["chapterIndex"] for ch in chapters if ch["section"] == "body")
            manifest["chapters"] = chapters
            manifest["structure"] = {
                "mode": "manual",
                "bodyStartChapter": first_body,
                "bodyStartPage": body_start_page,
                "wordsPerPage": words_per_page,
                "updatedAt": now_ts,
            }

        _json_write(books_dir() / book_id / "manifest.json", manifest)
        return manifest


def books_dir():
    return reading.ARTICLES_DIR / "_books"


def covers_dir():
    return reading.ARTICLES_DIR / "_classic_covers"


def _atomic_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        for attempt in range(4):
            try:
                os.replace(temporary, path)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.01 * (attempt + 1))
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def _json_write(path, value):
    _atomic_write(path, json.dumps(value, ensure_ascii=False).encode("utf-8"))


def load_manifest(book_id):
    if not isinstance(book_id, str) or not BOOK_ID.fullmatch(book_id):
        return None
    try:
        data = json.loads((books_dir() / book_id / "manifest.json").read_text(encoding="utf-8"))
        if data.get("id") != book_id or not REVISION.fullmatch(data.get("revision", "")):
            return None
        return data
    except (OSError, ValueError, TypeError):
        return None


def chapter_path(book_id, revision, chapter_index):
    if (not isinstance(book_id, str) or not BOOK_ID.fullmatch(book_id) or
            not isinstance(revision, str) or not REVISION.fullmatch(revision) or
            not isinstance(chapter_index, int) or isinstance(chapter_index, bool) or chapter_index < 1):
        raise ValueError("Invalid imported chapter reference")
    return books_dir() / book_id / "revisions" / revision / f"{chapter_index}.json"


def load_chapter(book_id, chapter_index):
    manifest = load_manifest(book_id)
    if not manifest or not any(chapter["chapterIndex"] == chapter_index for chapter in manifest["chapters"]):
        return None
    path = chapter_path(book_id, manifest["revision"], chapter_index)
    for attempt in range(4):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["classicRevision"] = manifest["revision"]
            return data
        except PermissionError:
            if attempt == 3:
                return None
            time.sleep(0.01 * (attempt + 1))
        except (OSError, ValueError, TypeError):
            return None


def save_chapter(data: dict) -> dict:
    path = chapter_path(data["bookId"], data["classicRevision"], data["chapterIndex"])
    _json_write(path, data)
    return data


def imported_books():
    root = books_dir()
    if root.exists():
        for directory in sorted(root.iterdir()):
            if directory.is_dir():
                manifest = load_manifest(directory.name)
                if manifest:
                    yield manifest


def _remove_stub(article_id, book_id):
    if not isinstance(article_id, str) or not reading.ARTICLE_ID.fullmatch(article_id):
        return
    path = reading.article_path(article_id)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not data.get("classicManaged") or data.get("bookId") != book_id:
        return
    try:
        shutil.rmtree(path.parent)
    except OSError as error:
        logging.warning("Could not remove stale classic chapter %s: %s", article_id, error)


def _cleanup_overwrite(book_id, old, chapters, revision):
    if not old:
        return
    kept = {chapter["articleId"] for chapter in chapters}
    for chapter in old["chapters"]:
        if chapter["articleId"] not in kept:
            _remove_stub(chapter["articleId"], book_id)
    revisions = books_dir() / book_id / "revisions"
    try:
        stale = [entry for entry in revisions.iterdir()
                 if entry.is_dir() and entry.name != revision and REVISION.fullmatch(entry.name)]
    except OSError:
        return
    for entry in stale:
        try:
            shutil.rmtree(entry)
        except OSError as error:
            logging.warning("Could not remove stale revision %s: %s", entry.name, error)


def import_book(source, overwrite=False, *, dic=None, annotator=None, language=None, log=print,
                progress=None, filename=""):
    with _import_lock:
        return _import_book(source, overwrite, dic=dic, annotator=annotator, language=language,
                            log=log, progress=progress, filename=filename)


def _initial_metadata(parsed, previous=None):
    prev = dict(previous.get("metadata") or {}) if isinstance(previous, dict) else {}
    sources = dict(prev.get("fieldSources") or {})
    publisher = parsed.get("publisher") or prev.get("publisher") or ""
    if parsed.get("publisher"):
        sources["publisher"] = "epub"
    edition_date = parsed.get("edition_date") or prev.get("editionDate") or ""
    if parsed.get("edition_date"):
        sources["editionDate"] = "epub"
    isbn = parsed.get("isbn") or prev.get("isbn") or ""
    if parsed.get("isbn"):
        sources["isbn"] = "epub"
    translator = parsed.get("translator") or prev.get("translator") or ""
    if parsed.get("translator"):
        sources["translator"] = "epub"
    subjects = list(parsed.get("subjects") or prev.get("subjects") or [])
    if parsed.get("subjects"):
        sources["subjects"] = "epub"
    return {
        "publisher": publisher,
        "editionDate": edition_date,
        "isbn": isbn,
        "firstPublishedYear": prev.get("firstPublishedYear"),
        "originalLanguage": prev.get("originalLanguage") or "",
        "translator": translator,
        "subjects": subjects,
        "fieldSources": sources,
        "status": prev.get("status") or "pending",
        "checkedAt": prev.get("checkedAt"),
    }


def _import_book(source, overwrite=False, *, dic=None, annotator=None, language=None, log=print,
                 progress=None, filename=""):
    source = Path(source)
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    source_hash = digest.hexdigest()
    book_id = "b" + source_hash[:32]
    old = load_manifest(book_id)
    if old and old["sourceHash"] != source_hash:
        raise ValueError("Book identifier collision")
    if old and not overwrite:
        return {"book": old, "skipped": True}

    parsed = epub_parser.parse_epub(source)
    if filename and parsed["title"] == source.stem:
        parsed["title"] = Path(filename).stem or parsed["title"]
    if not parsed["chapters"]:
        raise ValueError("The EPUB contains no readable chapters")
    if language is None:
        from .pipeline import learner_language
        language = learner_language()

    revision = uuid.uuid4().hex
    created = old.get("created", int(time.time())) if old else int(time.time())
    old_chapters = {chapter["chapterIndex"]: chapter for chapter in old["chapters"]} if old else {}
    allocated = {chapter["articleId"] for chapter in old_chapters.values()}
    chapters = []
    for chapter_index, chapter in enumerate(parsed["chapters"], 1):
        previous = old_chapters.get(chapter_index, {})
        aid = previous.get("articleId") or reading.new_id()
        while not previous and (aid in allocated or reading.article_path(aid).exists()):
            aid = reading.new_id()
        allocated.add(aid)
        cues = [{"i": index, "p": item["p"], "text": item["text"], "zh": ""}
                for index, item in enumerate(chapter["sentences"])]
        earlier = load_chapter(book_id, chapter_index) if previous else None
        if earlier and earlier.get("lang") == language:
            for cue, prior in zip(cues, earlier.get("cues", [])):
                if cue["text"] == prior.get("text"):
                    for key in ("zh", "seg", "zhLow", "translationEngine", "marks", "notes", "gl"):
                        if key in prior:
                            cue[key] = prior[key]
        if annotator is not None:
            from .annotate import ANNOTATION_VERSION
            annotator(cues, dic, lang=language)
        data = {"id": aid, "title": chapter["title"], "created": created, "translator": None,
                "translatorModel": "", "lang": language, "paragraphs": chapter["paragraphs"],
                "content_status": "raw_ready",
                "cues": cues, "section": "classic", "bookId": book_id, "chapterIndex": chapter_index,
                "classicRevision": revision}
        if annotator is not None:
            data["annotation"] = ANNOTATION_VERSION
        if earlier:
            data["translator"] = earlier.get("translator")
            data["translatorModel"] = earlier.get("translatorModel", "")
            if (earlier.get("content_status") == "enriched" and earlier.get("lang") == language and
                    len(cues) == len(earlier.get("cues", [])) and
                    all(cue["text"] == old_cue.get("text") for cue, old_cue in zip(cues, earlier["cues"]))):
                data["content_status"] = "enriched"
                if earlier.get("annotation") is not None:
                    data["annotation"] = earlier["annotation"]
        save_chapter(data)
        chapters.append({
            "chapterIndex": chapter_index,
            "title": chapter["title"],
            "customTitle": "",
            "section": chapter.get("section", "body"),
            "bodyIndex": chapter.get("body_index"),
            "wordCount": chapter["word_count"],
            "sentenceCount": len(cues),
            "articleId": aid,
            "preview": " ".join(cue["text"] for cue in cues[:2])[:160],
            "epubPageStart": chapter.get("epub_page_start", ""),
            "epubPageEnd": chapter.get("epub_page_end", ""),
            "customPageStart": "",
            "pageStart": chapter.get("page_start", ""),
            "pageEnd": chapter.get("page_end", ""),
            "pageSource": chapter.get("page_source", ""),
            "titleSource": chapter.get("title_source", ""),
            "isTocLike": bool(chapter.get("is_toc_like")),
            "hrefPath": chapter.get("href_path", ""),
            "epubTypes": chapter.get("epub_types", []),
        })
        log(f"已准备章节 {chapter_index}/{parsed['total_chapters']}: {chapter['title']}")
        if progress:
            progress(chapter_index / parsed["total_chapters"])

    old_struct = old.get("structure") if isinstance(old, dict) else None
    if (
        isinstance(old_struct, dict)
        and old_struct.get("mode") == "manual"
        and len(old.get("chapters") or []) == len(chapters)
    ):
        body_start_page = max(1, int(old_struct.get("bodyStartPage") or 1))
        words_per_page = max(50, min(2000, int(old_struct.get("wordsPerPage") or 250)))
        for cur, prev_ch in zip(chapters, old["chapters"]):
            if prev_ch.get("section") in VALID_SECTIONS:
                cur["section"] = prev_ch["section"]
            cur["customTitle"] = prev_ch.get("customTitle") or ""
            cur["customPageStart"] = prev_ch.get("customPageStart") or ""
        if any(ch["section"] == "body" for ch in chapters):
            _recompute_body_indices(chapters)
            chapters = epub_parser.compute_chapter_pages(
                chapters, body_start_page=body_start_page, words_per_page=words_per_page
            )
            first_body = next(ch["chapterIndex"] for ch in chapters if ch["section"] == "body")
            structure = {
                "mode": "manual",
                "bodyStartChapter": first_body,
                "bodyStartPage": body_start_page,
                "wordsPerPage": words_per_page,
                "updatedAt": int(old_struct.get("updatedAt") or time.time()),
            }
        else:
            structure = {
                "mode": "auto",
                "bodyStartChapter": parsed.get("body_start_chapter", 1),
                "bodyStartPage": 1,
                "wordsPerPage": 250,
                "updatedAt": int(time.time()),
            }
    else:
        structure = {
            "mode": "auto",
            "bodyStartChapter": parsed.get("body_start_chapter", 1),
            "bodyStartPage": 1,
            "wordsPerPage": 250,
            "updatedAt": int(time.time()),
        }

    cover_url = ""
    if parsed["cover"]:
        cover = parsed["cover"]
        filename = hashlib.sha256(cover["data"]).hexdigest() + cover["extension"]
        path = covers_dir() / filename
        if not path.exists():
            _atomic_write(path, cover["data"])
        cover_url = "/static/classic-covers/" + filename
    manifest = {"id": book_id, "title": parsed["title"], "zhTitle": "", "author": parsed["author"],
                "language": parsed["language"], "description": parsed["description"], "cover": cover_url,
                "accentColor": "#a7b6a6", "sourceHash": source_hash, "created": created,
                "revision": revision, "totalChapters": parsed["total_chapters"], "wordCount": parsed["total_words"],
                "structure": structure,
                "metadata": _initial_metadata(parsed, old),
                "chapters": chapters}
    for chapter in chapters:
        path = reading.article_path(chapter["articleId"])
        if not path.exists():
            _json_write(path, {"id": chapter["articleId"], "section": "classic", "bookId": book_id,
                               "chapterIndex": chapter["chapterIndex"], "classicManaged": True})
    _json_write(books_dir() / book_id / "manifest.json", manifest)
    _cleanup_overwrite(book_id, old, chapters, revision)
    return {"book": manifest, "skipped": False}


def delete_book(book_id: str) -> bool:
    with _import_lock:
        manifest = load_manifest(book_id)
        if not manifest:
            return False
        for chapter in manifest["chapters"]:
            article_id = chapter["articleId"]
            _remove_stub(article_id, book_id)
            if isinstance(article_id, str) and reading.ARTICLE_ID.fullmatch(article_id):
                path = reading.article_path(article_id)
                if path.exists():
                    try:
                        stub = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        stub = {}
                    if stub.get("classicManaged") and stub.get("bookId") == book_id:
                        raise OSError("无法删除名著章节")
        shutil.rmtree(books_dir() / book_id)
        cover = manifest.get("cover", "")
        prefix = "/static/classic-covers/"
        if cover.startswith(prefix) and not any(book.get("cover") == cover for book in imported_books()):
            name = cover[len(prefix):]
            if re.fullmatch(r"[0-9a-f]{64}\.(?:jpg|jpeg|png|webp)", name, re.I):
                (covers_dir() / name).unlink(missing_ok=True)
        return True


def submit_epub_import(pipeline, epub_path: Path, filename: str = "", overwrite: bool = False):
    from .pipeline import Job

    job = Job(url="epub:" + filename, overwrite=overwrite)

    def run():
        try:
            job.stage = "parse"

            def progress(fraction):
                job.stage, job.percent = "annotate", fraction

            result = import_book(epub_path, overwrite=overwrite, dic=pipeline.dic, log=job.log.append,
                                 progress=progress, filename=filename)
            job.video_id = result["book"]["id"]
            job.title = result["book"]["title"]
            job.skipped = result["skipped"]
            job.percent = 1.0
            from . import book_catalog
            if book_catalog.needs_enrichment(result["book"]):
                book_catalog.schedule_book_enrichment(result["book"]["id"])
        except epub_parser.EncryptedContentError:
            job.error = "无法读取 EPUB 正文，文件可能受到加密保护。"
        except (zipfile.BadZipFile, ValueError, KeyError):
            job.error = "无法解析 EPUB，请检查文件内容是否完整。"
        except Exception as error:
            logging.exception("EPUB import failed")
            job.error = f"导入 EPUB 失败：{error}"
        finally:
            try:
                epub_path.unlink(missing_ok=True)
            except OSError:
                logging.exception("Could not remove EPUB upload")
                job.error = job.error or "无法清理临时上传文件。"
            job.stage = "error" if job.error else "done"

    with pipeline._jobs_lock:
        pipeline.jobs[job.id] = job
        threading.Thread(target=run, daemon=True).start()
    return job


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import an EPUB into the EchoLoop classics bookshelf.")
    parser.add_argument("epub", type=Path)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    result = import_book(args.epub, args.overwrite)
    book = result["book"]
    print(f"{'已存在，跳过' if result['skipped'] else '导入完成'}: {book['title']}")
    print(f"book_id={book['id']} chapters={book['totalChapters']} words={book['wordCount']}")


if __name__ == "__main__":
    main()
