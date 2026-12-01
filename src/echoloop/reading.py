"""Reading: paste an English article → sentences with key-point marks, word glosses and Chinese translation.

Articles live in ROOT/articles/<id>/data.json, apart from the video library. Each sentence is shaped like a
video cue ({"i", "p", "text", "zh", "marks", "notes", "gl", "seg"}) so annotation and translation are shared.
"""
from __future__ import annotations

import copy
import json
import logging
import re
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from . import usage
from .config import ARTICLES_DIR

MAX_CHARS = 40_000
# Articles have their own queue: they are quick (no download or transcription), so they should not
# wait behind a long video import that holds the pipeline's lock.
_article_lock = threading.Lock()
_annotate_lock = threading.Lock()
_progress_lock = threading.Lock()
_highlights_lock = threading.Lock()
_enrichment_lock = threading.Lock()
_enrichment_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="reading-enrich")
_enriching = set()
ARTICLE_ID = re.compile(r"^a[0-9a-f]{12}$")
HIGHLIGHT_COLORS = ("yellow", "green", "blue", "pink", "purple")
HIGHLIGHT_ID = re.compile(r"^hl_[0-9a-zA-Z_-]{1,32}$")


def new_id() -> str:
    return "a" + uuid.uuid4().hex[:12]


def split_sentences(text: str) -> list[dict]:
    """Paragraphs are separated by line breaks; spaCy splits each paragraph into sentences."""
    from .annotate import nlp

    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n|\r?\n", text)]
    paragraphs = [p for p in paragraphs if p]
    cues = []
    for p, doc in enumerate(nlp().pipe(paragraphs, batch_size=32)):
        for sent in doc.sents:
            s = sent.text.strip()
            if s:
                cues.append({"i": len(cues), "p": p, "text": s})
    return cues


def as_reading_unit(data: dict) -> dict:
    source_type = {"periodical": "periodical", "classic": "classic_chapter"}.get(data.get("section"), "manual")
    cues = data.get("cues") or []
    paragraphs = data.get("paragraphs")
    if not isinstance(paragraphs, list):
        grouped = {}
        for cue in cues:
            grouped.setdefault(cue.get("p", 0), []).append(cue.get("text", ""))
        paragraphs = [" ".join(parts) for parts in grouped.values()]
    images = [{
        "url": image.get("url", ""),
        "local_path": image.get("localUrl", ""),
        "caption": image.get("caption", ""),
        "after_paragraph": image.get("afterParagraphIndex", 0),
    } for image in (data.get("inlineImages") or [])]
    created = data.get("created")
    updated = data.get("updated_at")
    if not updated and isinstance(created, (int, float)):
        updated = datetime.fromtimestamp(created, timezone.utc).isoformat()
    published = data.get("publishedAt")
    if published:
        try:
            published = datetime.fromisoformat(published.replace("Z", "+00:00")).isoformat()
        except ValueError:
            try:
                published = parsedate_to_datetime(published).isoformat()
            except (TypeError, ValueError, OverflowError):
                published = None
    progress = article_progress(data.get("id", ""))
    return {
        **data, "unit_id": data.get("id", ""), "source_type": source_type,
        "source_name": data.get("sourceName", ""), "published_at": published or None,
        "content_status": data.get("content_status") or ("enriched" if cues else "meta_only"),
        "error_reason": data.get("error_reason"), "paragraphs": paragraphs,
        "images": images, "sentences": cues, "updated_at": updated,
        "readAt": progress.get("readAt", 0), "completedAt": progress.get("completedAt", 0),
    }


def article_path(aid: str):
    return ARTICLES_DIR / aid / "data.json"


def load_article(aid: str) -> dict | None:
    if not ARTICLE_ID.match(aid):
        return None
    try:
        data = json.loads(article_path(aid).read_text(encoding="utf-8"))
        if data.get("classicManaged"):
            from .book_importer import load_chapter
            data = load_chapter(data.get("bookId"), data.get("chapterIndex"))
            if not data or data.get("id") != aid:
                return None
        data.setdefault("section", "periodical" if data.get("graded") else "custom")
        return data
    except (OSError, ValueError):
        return None


def save_article(data: dict) -> dict:
    saved = {**data, "updated_at": datetime.now(timezone.utc).isoformat()}
    if saved.get("classicRevision"):
        from .book_importer import save_chapter
        chapter = save_chapter(saved)
        return chapter if isinstance(chapter, dict) else saved
    f = article_path(saved["id"])
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return saved


def delete_article(aid: str) -> bool:
    if not ARTICLE_ID.match(aid) or not (ARTICLES_DIR / aid).is_dir():
        return False
    try:
        data = json.loads(article_path(aid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if data.get("classicManaged"):
        return False
    shutil.rmtree(ARTICLES_DIR / aid)
    return True


def article_progress(aid: str) -> dict:
    if not isinstance(aid, str) or not ARTICLE_ID.fullmatch(aid):
        return {}
    try:
        return json.loads((article_path(aid).parent / "progress.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def mark_progress(aid: str, completed: bool = False) -> dict | None:
    with _progress_lock:
        data = load_article(aid)
        if not data:
            return None
        progress = article_progress(aid)
        progress["readAt"] = time.time()
        if completed:
            progress.setdefault("completedAt", progress["readAt"])
        path = article_path(aid).parent / "progress.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(progress), encoding="utf-8")
        tmp.replace(path)
        return progress


def highlights_path(aid: str):
    return article_path(aid).parent / "highlights.json"


def _read_highlights_unlocked(aid: str) -> list[dict]:
    if not isinstance(aid, str) or not ARTICLE_ID.fullmatch(aid):
        return []
    try:
        items = json.loads(highlights_path(aid).read_text(encoding="utf-8"))
        return [item for item in items if isinstance(item, dict) and item.get("id")] if isinstance(items, list) else []
    except (OSError, ValueError):
        return []


def _write_highlights_unlocked(aid: str, items: list[dict]) -> None:
    path = highlights_path(aid)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def load_highlights(aid: str) -> list[dict]:
    with _highlights_lock:
        return _read_highlights_unlocked(aid)


def save_highlight(aid: str, payload: dict) -> dict | None:
    if not isinstance(payload, dict):
        raise ValueError("invalid payload")
    with _highlights_lock:
        if not load_article(aid):
            return None
        items = _read_highlights_unlocked(aid)
        hl_id = payload.get("id")
        if hl_id is not None and hl_id != "":
            if not isinstance(hl_id, str) or not HIGHLIGHT_ID.fullmatch(hl_id):
                raise ValueError("invalid highlight id")
            target = next((item for item in items if item.get("id") == hl_id), None)
            if not target:
                raise LookupError("highlight not found")
            if "color" in payload:
                color = str(payload.get("color") or "")
                if color not in HIGHLIGHT_COLORS:
                    raise ValueError("invalid color")
                target["color"] = color
            if "note" in payload:
                target["note"] = str(payload.get("note") or "").strip()[:2000]
            _write_highlights_unlocked(aid, items)
            return dict(target)

        cue_index = payload.get("cueIndex")
        start = payload.get("start")
        end = payload.get("end")
        if (isinstance(cue_index, bool) or not isinstance(cue_index, int) or cue_index < 0 or
                isinstance(start, bool) or not isinstance(start, int) or start < 0 or
                isinstance(end, bool) or not isinstance(end, int) or end <= start):
            raise ValueError("invalid highlight range")
        text = str(payload.get("text") or "")
        if not text.strip():
            raise ValueError("empty highlight text")
        color = str(payload.get("color") or "yellow")
        if color not in HIGHLIGHT_COLORS:
            raise ValueError("invalid color")
        note = str(payload.get("note") or "").strip()[:2000]
        item = {
            "id": f"hl_{uuid.uuid4().hex[:12]}",
            "cueIndex": cue_index,
            "start": start,
            "end": end,
            "text": text,
            "color": color,
            "note": note,
            "createdAt": int(time.time()),
        }
        items.append(item)
        _write_highlights_unlocked(aid, items)
        return dict(item)


def delete_highlight(aid: str, hl_id: str) -> bool | None:
    with _highlights_lock:
        if not load_article(aid):
            return None
        if not isinstance(hl_id, str) or not HIGHLIGHT_ID.fullmatch(hl_id):
            return False
        items = _read_highlights_unlocked(aid)
        kept = [item for item in items if item.get("id") != hl_id]
        if len(kept) == len(items):
            return False
        _write_highlights_unlocked(aid, kept)
        return True


def list_articles(include_managed=True) -> list[dict]:
    items = []
    manifests = {}
    if not ARTICLES_DIR.exists():
        return items
    for d in ARTICLES_DIR.iterdir():
        if not ARTICLE_ID.match(d.name):
            continue
        try:
            record = json.loads(article_path(d.name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        summary = {}
        if record.get("classicManaged"):
            if not include_managed:
                continue
            from .book_importer import load_manifest
            book_id = record.get("bookId")
            if book_id not in manifests:
                manifests[book_id] = load_manifest(book_id)
            manifest = manifests[book_id] or {}
            summary = next((chapter for chapter in manifest.get("chapters", [])
                            if chapter["articleId"] == d.name), None)
            if not summary:
                continue
            data = {**record, "title": summary["title"], "created": manifest.get("created", 0)}
        else:
            data = record
            data.setdefault("section", "periodical" if data.get("graded") else "custom")
        if not data:
            continue
        cues = data.get("cues", [])
        progress = article_progress(data["id"])
        items.append({
            "id": data["id"], "title": data.get("title") or "未命名文章", "created": data.get("created", 0),
            "sentenceCount": summary.get("sentenceCount", len(cues)),
            "wordCount": summary.get("wordCount", sum(len(c["text"].split()) for c in cues)),
            "preview": summary.get("preview", " ".join(c["text"] for c in cues[:2])[:160]),
            "translator": data.get("translator"), "translatorModel": data.get("translatorModel") or "", "lang": data.get("lang", "zh-CN"),
            "readAt": progress.get("readAt", data.get("readAt", 0)),
            "completedAt": progress.get("completedAt", data.get("completedAt", 0)),
            "section": data["section"], "bookId": data.get("bookId"), "chapterIndex": data.get("chapterIndex"),
            # 分级阅读: a built-in passage ("graded": its id) or one the API wrote ("ai"), and its level
            "level": data.get("level"), "graded": data.get("graded"), "ai": bool(data.get("ai")),
            "topic": data.get("topic", ""),
        })
    items.sort(key=lambda x: (
        0 if x.get("readAt") else 1,
        -float(x.get("readAt") or 0),
        -float(x.get("created") or 0),
    ))
    return items


def run_article_job(pipeline, job, text: str, title: str, extra: dict | None = None) -> None:
    """Runs on the pipeline's worker thread: split → translate → annotate → save."""
    from .pipeline import friendly_error, learner_language
    from .settings import load_settings

    def log(msg: str):
        msg = str(msg).strip()
        if msg:
            job.log.append(msg)

    with _article_lock:
        try:
            pipeline._set(job, "split")
            cues = split_sentences(text)
            if not cues:
                raise RuntimeError("没有找到英文句子。")
            job.title = title or (cues[0]["text"][:60] + ("…" if len(cues[0]["text"]) > 60 else ""))
            settings = load_settings()
            pipeline._set(job, "translate")
            log(f"使用{'API' if settings.engine == 'api' else '本地'}翻译 {len(cues)} 句…")
            lang = learner_language()
            spent = usage.snapshot()
            enriched = enrich_reading_unit(text, pipeline.dic, settings=settings, lang=lang, cues=cues,
                                           progress=lambda p: setattr(job, "percent", p), log=log,
                                           on_annotate=lambda: pipeline._set(job, "annotate"))
            log(usage.describe(usage.since(spent)))
            save_article({
                "id": job.video_id, "title": job.title, "created": int(time.time()),
                **enriched, "section": "custom", **(extra or {}),
            })
            pipeline._set(job, "done", 1.0)
            log("完成 ✓")
        except Exception as e:
            job.error = friendly_error(str(e))
            job.stage = "error"
            log(traceback.format_exc(limit=3))


def enrich_reading_unit(text, dic, *, settings, lang, progress=None, log=None, cues=None, on_annotate=None):
    from . import meanings
    from .annotate import ANNOTATION_VERSION, annotate_cues
    from .translate import translate_cues

    cues = split_sentences(text) if cues is None else cues
    if not cues:
        raise RuntimeError("没有找到英文句子。")
    progress = progress or (lambda value: None)
    log = log or (lambda message: None)
    translator = translate_cues(cues, progress, settings=settings, log=log, lang=lang)
    if on_annotate:
        on_annotate()
    annotate_cues(cues, dic, progress=progress, lang=lang)
    meanings.fill_notes(cues, lang, settings, log)
    return {"cues": cues, "translator": translator,
            "translatorModel": settings.model if translator != "local" else "",
            "annotation": ANNOTATION_VERSION, "lang": lang}


def schedule_enrichment(article_id: str, dic) -> None:
    if dic is None:
        return
    article = load_article(article_id)
    if not article or article.get("section") not in ("classic", "periodical"):
        return
    if article.get("content_status") != "raw_ready" and not (
        article.get("section") == "classic" and "content_status" not in article and not article.get("translator")
    ):
        return
    with _enrichment_lock:
        if article_id in _enriching:
            return
        _enriching.add(article_id)
    _enrichment_pool.submit(_enrich_unit, article, dic)


def _enrich_unit(article: dict, dic) -> None:
    from . import book_importer
    from .settings import load_settings, settings_for_engine

    aid = article["id"]
    try:
        cues = copy.deepcopy(article["cues"])
        lang = article.get("lang", "zh-CN")
        settings = load_settings()
        if article.get("section") == "classic":
            settings = settings_for_engine("local", settings)
        enriched = enrich_reading_unit("\n\n".join(article.get("paragraphs", [])), dic,
                                       cues=cues, settings=settings, lang=lang)
        if lang != "en" and any(not cue.get("zh") for cue in enriched["cues"]):
            raise RuntimeError("翻译未完成")
        updates = {**enriched, "content_status": "enriched"}
    except Exception as error:
        logging.warning("Could not enrich reading unit %s: %s", aid, error)
        updates = {"content_status": "failed", "error_reason": "enrichment_failed"}
    with _enrichment_lock:
        try:
            with book_importer._import_lock, _article_lock, _annotate_lock:
                current = load_article(aid)
                keys = ("id", "section", "classicRevision", "paragraphs", "cues", "lang", "content_status")
                if current and all(current.get(key) == article.get(key) for key in keys):
                    save_article({**current, **updates})
        finally:
            _enriching.discard(aid)


def retry_enrichment(article_id: str, dic) -> dict | None:
    with _article_lock, _annotate_lock:
        article = load_article(article_id)
        if not article or article.get("content_status") != "failed" or not article.get("cues"):
            return None
        article.update({"content_status": "raw_ready", "error_reason": None})
        article = save_article(article)
    schedule_enrichment(article_id, dic)
    return article


def ensure_article_annotation(data: dict, dic) -> dict:
    """Re-mark key phrases and hard words for articles saved with an older annotation format."""
    from .annotate import ANNOTATION_VERSION, annotate_cues

    if data.get("annotation") == ANNOTATION_VERSION:
        return data
    with _annotate_lock:
        fresh = load_article(data["id"]) or data  # another request may have upgraded it already
        if fresh.get("annotation") != ANNOTATION_VERSION:
            annotate_cues(fresh["cues"], dic, lang=fresh.get("lang", "zh-CN"))
            fresh["annotation"] = ANNOTATION_VERSION
            fresh = save_article(fresh)
    return fresh


def article_summary(aid: str) -> dict | None:
    from . import words

    data = load_article(aid)
    if data is None:
        return None
    ledger = words.load()
    saved = [item for item in ledger if item.get("articleId") == aid and item.get("status") == "learning"]
    taken = {words.key(item.get("en")) for item in ledger}
    recommendations = {}
    for cue in data.get("cues", []):
        notes = cue.get("notes") or {}
        for note in notes.values() if isinstance(notes, dict) else ():
            word = note.get("en", "")
            key = words.key(word)
            if note.get("type") == "word" and key and key not in taken and key not in recommendations:
                recommendations[key] = {**note, "sentenceIndex": cue.get("i")}
    ranked = sorted(recommendations.values(), key=lambda item: item.get("rank") or float("inf"))[:5]
    return {
        "saved_words": saved,
        "saved_word_count": len(saved),
        "saved_sentence_count": sum(item.get("articleId") == aid for item in words.load_sentences()),
        "recommended_words": ranked,
    }


def run_retranslate_job(pipeline, job) -> None:
    from . import meanings
    from .annotate import ANNOTATION_VERSION, annotate_cues
    from .pipeline import friendly_error, learner_language
    from .settings import load_settings
    from .translate import translate_cues

    with _article_lock:
        try:
            data = load_article(job.video_id)
            if not data:
                raise RuntimeError("找不到这篇文章。")
            settings = load_settings()
            lang = learner_language()
            if data.get("lang", "zh-CN") != lang:
                pipeline._set(job, "annotate")
                annotate_cues(data["cues"], pipeline.dic, lang=lang)
                data["annotation"] = ANNOTATION_VERSION
            pipeline._set(job, "translate")
            job.log.append(f"使用{'API' if settings.engine == 'api' else '本地'}翻译 {len(data['cues'])} 句…")
            spent = usage.snapshot()
            data["translator"] = translate_cues(data["cues"], lambda p: setattr(job, "percent", p),
                                                settings=settings, log=job.log.append, lang=lang)
            data["translatorModel"] = settings.model if data["translator"] in ("api", "api+local") else ""
            meanings.fill_notes(data["cues"], lang, settings, job.log.append)
            if spent_line := usage.describe(usage.since(spent)):
                job.log.append(spent_line)
            data["lang"] = lang
            save_article(data)
            pipeline._set(job, "done", 1.0)
        except Exception as e:
            job.error = friendly_error(str(e))
            job.stage = "error"
            job.log.append(traceback.format_exc(limit=3))


def retranslate_article(pipeline, aid: str):
    from .pipeline import Job

    key = f"retranslate-article:{aid}"
    with pipeline._jobs_lock:
        for job in pipeline.jobs.values():
            if job.url == key and job.stage not in ("done", "error"):
                return job
        job = Job(url=key)
        job.video_id = aid
        pipeline.jobs[job.id] = job
    threading.Thread(target=run_retranslate_job, args=(pipeline, job), daemon=True).start()
    return job


def submit_article(pipeline, text: str, title: str, key: str = "article", extra: dict | None = None):
    from .pipeline import Job

    job = Job(url=key)
    job.video_id = new_id()
    job.title = title or "新文章"
    with pipeline._jobs_lock:
        pipeline.jobs[job.id] = job
    threading.Thread(target=run_article_job, args=(pipeline, job, text, title, extra), daemon=True).start()
    return job
