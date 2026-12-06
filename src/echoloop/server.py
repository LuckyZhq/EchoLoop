"""Tiny local web server: paste-link page, library, player, dictionary lookup, vocab book."""
from __future__ import annotations

import errno
import ipaddress
import json
import mimetypes
import re
import shutil
import threading
import sys
import time
import uuid
import webbrowser
import zipfile
from datetime import datetime
from pathlib import Path
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, quote, unquote, urlencode, urlparse

from .config import HOST, LIBRARY_DIR, PORT, STATIC_DIR
from .dictionary import Dictionary
from . import mdx_dictionary
from .pipeline import Pipeline, ensure_annotation, list_library
from . import asr, backup, book_importer, classics, goals, i18n, keep, languages, periodicals, placement, plan, reading, review, network, search, speaking, tts, usage, wordbook, words, writing
from .settings import load_settings, save_settings, settings_for_engine, settings_from

_vocab_lock = words._lock  # held while a deleted video's sentences are kept for its words
SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
# Settings: one page per group. Sub-pages from before the groups go to their place in a group.
SETTINGS_GROUPS = ("study", "services", "playback", "appearance", "data")
OLD_SETTINGS = {"/settings/download": "data#download", "/settings/storage": "data#storage",
                "/settings/translation": "services#translation", "/settings/speech": "services#speech",
                "/settings/devices": "data#devices", "/settings/backup": "data#backup"}
MOVED = {**{old: f"/settings/{place}" for old, place in OLD_SETTINGS.items()}, "/level": "/goals"}


def load_vocab() -> list[dict]:
    """Every record in the word ledger (words.py); review and 词书 functions pick the ones they need."""
    return words.load()


_dictation_lock = threading.Lock()


def load_dictation(vid: str) -> dict:
    try:
        data = json.loads((LIBRARY_DIR / vid / "dictation.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_json(path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


RECENT_PATH = LIBRARY_DIR / "recent.json"
_recent_lock = threading.RLock()
DICT_PASS = 0.9  # same threshold as the player's "练错句"


def _read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def load_recent() -> list[dict]:
    with _recent_lock:
        items = _read_json(RECENT_PATH, [])
    return items if isinstance(items, list) else []


def touch_recent(vid: str, t: float, client_session: str = "", client_seq: int | None = None) -> None:
    with _recent_lock:
        items = load_recent()
        existing = next((r for r in items if r.get("videoId") == vid), None)
        if (existing and client_session and client_seq is not None and
                existing.get("clientSession") == client_session and
                type(existing.get("clientSeq")) is int and client_seq < existing["clientSeq"]):
            return
        items = [r for r in items if r.get("videoId") != vid]
        record = {"videoId": vid, "time": round(max(0.0, t), 1), "at": int(time.time())}
        if client_session and client_seq is not None:
            record.update(clientSession=client_session, clientSeq=client_seq)
        items.insert(0, record)
        save_json(RECENT_PATH, items[:10])


def library_with_recent() -> list[dict]:
    """Return library videos ordered with most recently watched first, then newest imports."""
    recent_rank = {
        r.get("videoId"): (idx, r)
        for idx, r in enumerate(load_recent())
        if isinstance(r, dict) and r.get("videoId")
    }
    enriched = []
    for item in list_library():
        hit = recent_rank.get(item.get("id"))
        if hit is not None:
            idx, rec = hit
            watched_at = float(rec.get("at") or 0)
            watched_time = float(rec.get("time") or 0)
            sort_key = (0, -watched_at, idx, -float(item.get("created") or 0))
        else:
            watched_at = 0.0
            watched_time = 0.0
            sort_key = (1, 0.0, 0, -float(item.get("created") or 0))
        enriched.append((sort_key, {**item, "lastWatchedAt": watched_at, "lastWatchedTime": watched_time}))
    enriched.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in enriched]


def list_mistakes() -> list[dict]:
    """Every dictated sentence whose latest score is below the pass mark, across the library — including
    sentences kept from deleted videos. Each has a `clip` to hear it: {src, start, end}, or None."""
    out = []
    if not LIBRARY_DIR.exists():
        return out
    live = set()
    for d in LIBRARY_DIR.iterdir():
        records = _read_json(d / "dictation.json", {})
        wrong = {i: r for i, r in records.items() if isinstance(r, dict) and r.get("score", 1) < DICT_PASS}
        if not wrong:
            continue
        data = _read_json(d / "data.json", None)
        if not data:
            continue
        live.add(d.name)
        cues = data.get("cues", [])
        media = data.get("video") if data.get("video") and (d / data["video"]).is_file() else ""
        for i, r in wrong.items():
            if not i.isdigit() or int(i) >= len(cues):
                continue
            c = cues[int(i)]
            out.append({
                "videoId": d.name, "title": data.get("title") or d.name, "i": int(i),
                "text": c["text"], "zh": c.get("zh", ""), "start": c["start"],
                "clip": {"src": f"/media/{d.name}/{media}", "start": c["start"], "end": c["end"]} if media else None,
                "score": r.get("score", 0), "best": r.get("best", 0), "tries": r.get("tries", 1),
                "typed": r.get("typed", ""), "at": r.get("at", 0),
            })
    out += keep.mistakes(skip=live)
    out.sort(key=lambda m: -m["at"])
    return out


def vocab_with_sources() -> list[dict]:
    """The word ledger (我的生词), each word with where to hear its sentence and whether its source is still there."""
    items, cache, article_cache, book_cache = load_vocab(), {}, {}, {}
    for v in items:
        vid = v.get("videoId")
        if vid:
            video_ok = bool(SAFE_ID.match(vid) and (LIBRARY_DIR / vid / "data.json").is_file())
            v["videoGone"] = not video_ok
            v["clip"] = review._clip(v, LIBRARY_DIR, cache)
            if video_ok:
                if vid not in cache:
                    cache[vid] = _read_json(LIBRARY_DIR / vid / "data.json", None)
                vdata = cache.get(vid)
                if isinstance(vdata, dict):
                    v["sourceTitle"] = vdata.get("title") or vid
                    v["sourceKind"] = "video"
        aid = v.get("articleId")
        if aid:
            if aid not in article_cache:
                article_cache[aid] = reading.load_article(aid)
            adata = article_cache[aid]
            if adata:
                v["articleGone"] = False
                v["sourceKind"] = "article"
                chap_title = (adata.get("title") or "").strip()
                if adata.get("section") == "classic" and adata.get("bookId"):
                    bid = adata["bookId"]
                    if bid not in book_cache:
                        book_cache[bid] = classics.classic_book_info(bid)
                    binfo = book_cache[bid]
                    book_title = (binfo.get("title") or binfo.get("originalTitle") or "").strip() if binfo else ""
                    if book_title and chap_title:
                        v["sourceTitle"] = f"《{book_title}》· {chap_title}"
                    elif book_title:
                        v["sourceTitle"] = f"《{book_title}》"
                    else:
                        v["sourceTitle"] = chap_title or aid
                else:
                    v["sourceTitle"] = chap_title or aid
            else:
                v["articleGone"] = True
    return items


def sentences_with_media() -> list[dict]:
    """句子收藏, each video sentence with the media file to hear it from and source status/title."""
    out, video_cache, article_cache, book_cache = [], {}, {}, {}
    for s in words.load_sentences():
        vid = s.get("videoId") or ""
        aid = s.get("articleId") or ""
        vdata = None
        if vid:
            if SAFE_ID.match(vid):
                if vid not in video_cache:
                    f = LIBRARY_DIR / vid / "data.json"
                    video_cache[vid] = _read_json(f, None) if f.is_file() else None
                vdata = video_cache[vid]
        adata = None
        if aid:
            if aid not in article_cache:
                article_cache[aid] = reading.load_article(aid)
            adata = article_cache[aid]
        media = vdata.get("video") if vdata and vdata.get("video") and (LIBRARY_DIR / vid / vdata["video"]).is_file() else ""
        source_title = (s.get("title") or "").strip()
        if not source_title:
            if vdata:
                source_title = (vdata.get("title") or "").strip() or vid
            elif adata:
                chap_title = (adata.get("title") or "").strip()
                if adata.get("section") == "classic" and adata.get("bookId"):
                    bid = adata["bookId"]
                    if bid not in book_cache:
                        book_cache[bid] = classics.classic_book_info(bid)
                    binfo = book_cache[bid]
                    book_title = (binfo.get("title") or binfo.get("originalTitle") or "").strip() if binfo else ""
                    if book_title and chap_title:
                        source_title = f"《{book_title}》· {chap_title}"
                    elif book_title:
                        source_title = f"《{book_title}》"
                    else:
                        source_title = chap_title or aid
                else:
                    source_title = chap_title or aid
        out.append({
            **s,
            "media": f"/media/{vid}/{media}" if media else "",
            "videoGone": bool(vid and not vdata),
            "articleGone": bool(aid and not adata),
            "sourceTitle": source_title,
        })
    return out


def sidebar() -> dict:
    recent = []
    for r in load_recent():
        vid = r.get("videoId", "")
        data = _read_json(LIBRARY_DIR / vid / "data.json", None) if SAFE_ID.match(vid) else None
        if not data:
            continue  # deleted video
        records = _read_json(LIBRARY_DIR / vid / "dictation.json", {})
        recent.append({
            "id": vid, "title": data.get("title") or vid, "time": r.get("time", 0),
            "duration": data.get("duration") or 0, "cueCount": len(data.get("cues", [])), "dictated": len(records),
        })
        if len(recent) == 3:
            break
    vocab = load_vocab()
    profile = placement.load_profile()
    today = plan.daily_plan(profile, vocab, dictated_counts()[1])
    goal = {"track": profile.get("track", placement.DEFAULT_TRACK),
            "current": profile.get("current"), "target": profile.get("target"),
            "stageLabel": today["stage"]["name"],  # a UI key: shown in the interface language
            "done": sum(t["complete"] for t in today["tasks"]), "total": len(today["tasks"])}
    return {"mistakes": len(list_mistakes()), "recent": recent, "review": review_badge(vocab), "goal": goal}


def book_item(en: str, body: dict) -> dict:
    sentence = str(body.get("sentence") or "")[:500]
    item = {
        "key": "w:" + en, "type": "word", "en": en[:200], "book": body["book"],
        "zh": str(body.get("zh") or "")[:500], "note": str(body.get("note") or "")[:500],
        "phonetic": str(body.get("phonetic") or "")[:100],
        "sentence": sentence, "sentenceZh": str(body.get("sentenceZh") or "")[:500],
        "videoId": str(body.get("videoId") or "")[:80], "articleId": str(body.get("articleId") or "")[:40],
        "sentenceIndex": int(body.get("sentenceIndex") or 0), "time": float(body.get("time") or 0),
        "added": int(time.time()), "spans": _spans(body.get("spans"), len(sentence)),
    }
    if i18n.load()["zh"] == "zh-TW":
        for key in ("zh", "sentenceZh", "note"):
            item[key] = i18n.to_simplified(item[key])
    return item


def review_badge(vocab: list[dict]) -> int:
    """Reviews due plus today's new words still to learn (saved words and the chosen 词书)."""
    return review.due_count(vocab, new_per_day=new_quota(),
                            extra_new=wordbook.new_left(vocab, placement.load_profile()) or 0)


def review_queue(dic, vocab: list[dict]) -> dict:
    """单词复习: due cards and new saved words, topped up with today's words from the chosen 词书.
    `reserve` holds a few more book words to replace the ones marked 认识 during the session.
    `breakdown` says where today's cards come from, all counted from the word ledger."""
    quota = new_quota()
    q = review.queue(vocab, LIBRARY_DIR, new_per_day=quota)
    state = wordbook.load_state()
    q["book"] = None
    q["reserve"] = []
    q["breakdown"] = {"newSaved": q["new"], "newBook": 0, "due": q["due"], "bookLeft": None, "quota": quota}
    if not state["book"]:
        return q
    profile = placement.load_profile()
    rest = wordbook.remaining(dic, state["book"], vocab, profile)
    slots = max(0, quota - review.started_today(vocab) - q["new"])
    take = [w for w, _ in rest[:slots + 10]]
    cards = wordbook.cards(dic, state["book"], take, i18n.load()["native"], load_settings())
    preview, cache = review.previews(None, time.time()), {}
    for c in cards:
        c["preview"] = preview
        c["clip"] = review._clip(c, LIBRARY_DIR, cache)  # example from your own video: its original sound
    book = next(b for b in wordbook.BOOKS if b["id"] == state["book"])
    q["cards"] += cards[:slots]
    q["reserve"] = cards[slots:]
    q["new"] += min(slots, len(cards))
    q["newLeft"] += len(rest)
    q["breakdown"].update(newBook=min(slots, len(cards)), bookLeft=len(rest))
    q["book"] = {"id": book["id"], "bookTitle": book["bookTitle"], "left": len(rest)}
    return q


def wordbook_overview(dic, lang: str) -> dict:
    vocab, profile, state = load_vocab(), placement.load_profile(), wordbook.load_state()
    books = [{**{k: b[k] for k in ("id", "bookTitle", "bookDesc", "bookLevel")},
              **wordbook.progress(dic, b["id"], vocab, profile)}
             for b in wordbook.books_for(lang)]
    upcoming = []
    if state["book"]:
        rest = wordbook.remaining(dic, state["book"], vocab, profile)[:30]
        chinese = languages.is_chinese(languages.stored(lang))
        for w, _ in rest:
            info = dic.word(w) or {}
            upcoming.append({"en": w, "phonetic": info.get("phonetic", ""),
                             "zh": info.get("zh", "") if chinese else info.get("def", "")})
    return {"books": books, "state": state, "easyLimit": wordbook.easy_limit(profile), "perDay": new_quota(),
            "upcoming": upcoming}


def new_quota() -> int:
    """Today's new-word limit from the study plan (stage default, or what the exam date requires)."""
    return goals.new_per_day()


def dictated_counts() -> tuple[int, int]:
    """(all dictated sentences, dictated today) across the library."""
    today = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    total = today_count = 0
    if LIBRARY_DIR.exists():
        for d in LIBRARY_DIR.iterdir():
            records = _read_json(d / "dictation.json", {})
            if isinstance(records, dict):
                total += len(records)
                today_count += sum(1 for r in records.values() if isinstance(r, dict) and r.get("at", 0) >= today)
    return total, today_count


# Only this computer may change these (a phone in LAN mode can study, not read API keys or stop the server).
LOCAL_ONLY = ("/api/settings", "/api/usage", "/api/asr", "/api/network", "/api/backup", "/api/shutdown", "/api/restart", "/api/metadata-services/health")

# API responses whose Chinese is content (subtitles, meanings, saved words): shown in the translation
# language. Everything else is interface text and follows the interface language.
CONTENT_PATHS = ("/api/video/", "/api/reading", "/api/classics", "/api/periodicals", "/api/lookup", "/api/vocab", "/api/sentences", "/api/search", "/api/mistakes", "/api/dictation/",
                 "/api/library", "/api/home", "/api/sidebar", "/api/review", "/api/placement/check",
                 "/api/placement/result", "/api/profile", "/api/wordbook", "/api/speaking", "/api/writing",
                 "/api/output/", "/api/sentence/analyze")
UI_KEYS = {"error", "preview", "stageLabel", "log", "bookTitle", "bookDesc", "bookLevel"}  # interface text inside content responses


def localize(obj, path: str, lang: dict):
    ui = lambda text: i18n.ui_text(text, lang["ui"])  # noqa: E731
    if not path.startswith(CONTENT_PATHS):
        return i18n.walk(obj, ui)

    def content(value):
        if isinstance(value, dict):
            return {
                k: (v if k == "mdx" else i18n.walk(v, ui) if k in UI_KEYS else content(v))
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [content(v) for v in value]
        if isinstance(value, str):
            return i18n.content_text(value, lang["zh"])
        return value

    return content(obj)


def code_fingerprint() -> str:
    """Changes whenever a Python file of the app changes. Pages are read from disk on every request,
    but Python code only takes effect after a restart, so the two can drift apart."""
    import hashlib

    h = hashlib.sha1()
    package = Path(__file__).resolve().parent
    for f in sorted([*package.glob("*.py"), *package.glob("*.json"), *package.glob("i18n/*.json")]):
        st = f.stat()
        h.update(f"{f.name}:{st.st_mtime_ns}:{st.st_size};".encode())
    return h.hexdigest()[:12]


RUNNING_VERSION = code_fingerprint()


def version_info() -> dict:
    current = code_fingerprint()
    return {"running": RUNNING_VERSION, "current": current, "stale": current != RUNNING_VERSION}


def restart_in_place() -> None:
    """Replace this process with a fresh one running the current code (same port, no new browser tab)."""
    import os
    import sys

    time.sleep(0.3)  # let the HTTP response reach the page first
    os.environ["IELTS_NO_BROWSER"] = "1"
    args = [a for a in sys.argv if a != "--restart"]
    os.execv(sys.executable, [sys.executable, *args])  # the listening socket is not inherited


def _spans(value, limit: int) -> list:
    """Validated [[start, end], ...] character ranges inside the saved sentence."""
    out = []
    for pair in value if isinstance(value, list) else []:
        if (isinstance(pair, list) and len(pair) == 2 and all(isinstance(x, int) for x in pair)
                and 0 <= pair[0] < pair[1] <= limit):
            out.append(pair)
    return out[:6]


def api_ready() -> bool:
    try:
        settings = load_settings()
    except ValueError:
        return False
    return settings.engine == "api" and bool(settings.base_url and settings.model)


def home_stats() -> dict:
    """Numbers for the home page: what is in each section and what was practised today."""
    today = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
    dictated, dictated_today = dictated_counts()
    vocab = load_vocab()
    articles = reading.list_articles(include_managed=False)
    info = sidebar()
    return {
        "videos": len(list_library()), "articles": len(articles), "latestArticle": articles[0] if articles else None,
        "words": sum(1 for v in vocab if v.get("type") != "phrase" and v["status"] != "known"),
        "phrases": sum(1 for v in vocab if v.get("type") == "phrase" and v["status"] != "known"),
        "savedToday": sum(1 for v in vocab if v.get("added", 0) >= today),
        "dictated": dictated, "dictatedToday": dictated_today, "mistakes": info["mistakes"], "recent": info["recent"],
        "reviewDue": info["review"],
    }


def _resume_book_chapter(chapters: list[dict], prog: dict, last_read_id: str | None) -> dict | None:
    if not chapters:
        return None
    visible = [c for c in chapters if c.get("section") != "hidden"]
    if not visible:
        return None
    body_chs = [c for c in visible if (c.get("section") or "body") == "body"]
    completed_set = set(prog.get("completed_chapters") or [])
    if prog.get("updated_at") and isinstance(prog.get("last_chapter_index"), int) and prog["last_chapter_index"] > 0:
        idx = prog["last_chapter_index"]
        current = next((c for c in chapters if c["chapterIndex"] == idx), None)
        if current and current.get("section") != "hidden" and idx not in completed_set and not current.get("completedAt"):
            return current
        return (
            next((c for c in body_chs if c["chapterIndex"] not in completed_set and not c.get("completedAt")), None)
            or next((c for c in visible if c["chapterIndex"] not in completed_set and not c.get("completedAt")), None)
            or (current if current and current.get("section") != "hidden" else (body_chs[0] if body_chs else visible[-1]))
        )
    if last_read_id:
        for i, c in enumerate(chapters):
            if c.get("articleId") == last_read_id:
                if c.get("section") == "hidden" or c.get("completedAt"):
                    return (
                        next((x for x in chapters[i + 1:] if x.get("section") != "hidden" and not x.get("completedAt")), None)
                        or next((x for x in body_chs if not x.get("completedAt")), None)
                        or next((x for x in visible if not x.get("completedAt")), body_chs[0] if body_chs else visible[0])
                    )
                return c
    last_read = max((c for c in visible if c.get("readAt")), key=lambda c: c["readAt"], default=None)
    if last_read:
        if last_read.get("completedAt"):
            return next((x for x in visible if not x.get("completedAt")), last_read)
        return last_read
    return None


def home_recent() -> dict:
    """Most recently watched video and most recently read book/article for the home dashboard."""
    from .media import local_thumbnail

    video = None
    for r in load_recent():
        vid = r.get("videoId", "")
        if not SAFE_ID.match(vid):
            continue
        data = _read_json(LIBRARY_DIR / vid / "data.json", None)
        if not data:
            continue
        thumb = local_thumbnail(LIBRARY_DIR / vid)
        t = round(float(r.get("time") or 0), 1)
        duration = round(float(data.get("duration") or 0), 1)
        percent = min(100, round(t / duration * 100)) if duration > 0 else 0
        video = {
            "id": vid,
            "title": data.get("title") or vid,
            "thumb": f"/media/{quote(vid)}/{quote(thumb.name)}" if thumb else "",
            "time": t,
            "duration": duration,
            "percent": percent,
            "href": f"/player/{quote(vid)}?t={int(t)}",
        }
        break

    reading_item = None
    best_ts = 0.0
    for book in classics.overview(summary=False):
        chapters = book.get("chapters") or []
        prog = classics.book_progress(book["id"], chapters=chapters) or {}
        ts = classics.book_last_read_at(book, progress=prog, chapters=chapters)
        if ts <= best_ts:
            continue
        target_ch = _resume_book_chapter(chapters, prog, book.get("lastReadChapterId"))
        total = book.get("bodyChapters") or book.get("totalChapters") or len(chapters) or 0
        completed = book.get("completedBodyChapters") if "completedBodyChapters" in book else (book.get("completedChapters") or 0)
        percent = min(100, round(completed / total * 100)) if total > 0 else 0
        href = f"/reading/{quote(target_ch['articleId'])}" if target_ch and target_ch.get("articleId") else f"/reading?tab=classics&book={quote(book['id'])}"
        best_ts = ts
        reading_item = {
            "kind": "book",
            "id": book["id"],
            "title": book.get("zhTitle") or book.get("title") or "",
            "originalTitle": book.get("title") or "",
            "author": book.get("author") or "",
            "cover": book.get("cover") or "",
            "accentColor": book.get("accentColor") or "#a7b6a6",
            "chapterTitle": ((target_ch.get("displayTitle") or target_ch.get("title") or "") if target_ch else ""),
            "completedChapters": completed,
            "totalChapters": total,
            "percent": percent,
            "href": href,
        }

    for a in reading.list_articles(include_managed=False):
        ts = float(a.get("readAt") or 0)
        if ts <= best_ts:
            continue
        adata = reading.load_article(a["id"]) or {}
        best_ts = ts
        reading_item = {
            "kind": "article",
            "id": a["id"],
            "title": a.get("title") or "未命名文章",
            "author": adata.get("author") or adata.get("sourceName") or "",
            "cover": adata.get("coverImageLocal") or adata.get("coverImageUrl") or "",
            "accentColor": "#a7b6a6",
            "chapterTitle": "",
            "wordCount": a.get("wordCount") or 0,
            "completed": bool(a.get("completedAt")),
            "section": a.get("section") or "custom",
            "percent": 100 if a.get("completedAt") else 0,
            "href": f"/reading/{quote(a['id'])}",
        }

    return {"video": video, "reading": reading_item}


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


class App:
    def __init__(self):
        self.dic = Dictionary(log=say)  # first run: downloads and indexes the dictionary
        self.mdx = mdx_dictionary.MdxDictionaryManager()
        self.mdx.configure(mdx_dictionary.fixed_config())
        merged = words.migrate()  # once: fold vocab.json, the known list and wordbook.json into words.json
        if merged:
            say("单词记录已合并：", str(merged["words"]), "个词，其中", str(merged["known"]), "个已掌握")
        asr.migrate_keys()  # once: keys typed into the old recognition form join the one provider list
        wordbook.attach(self.dic)
        self.pipeline = Pipeline(self.dic)


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "echoloop"

        def log_message(self, fmt, *args):  # keep the terminal quiet
            pass

        # ------------------------------------------------------------ helpers
        def _language(self):
            lang = i18n.load(self.headers.get("Accept-Language"))
            if self.headers.get("X-EchoLoop-UI") == "zh-CN":
                lang = {**lang, "ui": "zh-CN"}
            return lang

        def _json(self, obj, status=200):
            lang = self._language()
            if lang["ui"] != "zh-CN" or lang["zh"] != "zh-CN":
                obj = localize(obj, urlparse(self.path).path, lang)
            body = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _stream(self, initial, snapshot, finished, timeout=None, fingerprint=None):
            lang = self._language()
            path = urlparse(self.path).path.removesuffix("/stream")
            started = last_sent = time.monotonic()
            previous = None
            current = initial
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                self.close_connection = True
                while True:
                    if current is None:
                        self.wfile.write(b"event: unavailable\ndata: {}\n\n")
                        self.wfile.flush()
                        break
                    encoded = json.dumps(current, ensure_ascii=False, sort_keys=True)
                    state_key = (encoded, fingerprint() if fingerprint else None)
                    if state_key != previous:
                        localized = localize(current, path, lang) if lang["ui"] != "zh-CN" or lang["zh"] != "zh-CN" else current
                        payload = json.dumps(localized, ensure_ascii=False)
                        self.wfile.write(f"event: update\ndata: {payload}\n\n".encode("utf-8"))
                        self.wfile.flush()
                        previous = state_key
                        last_sent = time.monotonic()
                    if finished(current):
                        break
                    now = time.monotonic()
                    if timeout is not None and now - started >= timeout:
                        self.wfile.write(b'event: timeout\ndata: {"error":"timeout"}\n\n')
                        self.wfile.flush()
                        break
                    if now - last_sent >= 15:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        last_sent = now
                    time.sleep(0.5)
                    current = snapshot()
            except (BrokenPipeError, ConnectionResetError, OSError):
                self.close_connection = True

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                body = json.loads(self.rfile.read(n))
                return body if isinstance(body, dict) else {}
            except ValueError:
                return {}

        def _loopback_client(self) -> bool:
            try:
                ip = ipaddress.ip_address(self.client_address[0])
            except ValueError:
                return False
            return ip.is_loopback or (ip.version == 6 and bool(ip.ipv4_mapped) and ip.ipv4_mapped.is_loopback)

        def _local_host(self) -> bool:
            """Sent from this computer to 127.0.0.1 / localhost (not a website using DNS rebinding)."""
            port = self.server.server_port
            return self._loopback_client() and self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}")

        def _local_request(self) -> bool:
            host = self.headers.get("Host", "")
            return self._local_host() and self.headers.get("Origin") in (None, f"http://{host}")

        def _lan_request(self) -> bool:
            """A phone on the local network that has the access key (LAN mode only)."""
            return (network.STARTED["lan"] and network.private_host(self.headers.get("Host", ""))
                    and network.key_ok(network.cookie_key(self.headers.get("Cookie"))))

        def _admit(self) -> bool:
            """Let the request through, or answer it here (refused, or a phone being given the access key)."""
            if self._local_host() or self._lan_request():
                return True
            if network.STARTED["lan"] and network.private_host(self.headers.get("Host", "")):
                u = urlparse(self.path)
                key = (parse_qs(u.query).get("key") or [""])[0]
                if network.key_ok(key):  # the link / QR code from Settings: remember the key, drop it from the URL
                    self.send_response(303)
                    rest = urlencode([(k, v) for k, v in parse_qsl(u.query) if k != "key"])
                    self.send_header("Location", (u.path or "/") + (f"?{rest}" if rest else ""))
                    self.send_header("Set-Cookie", network.set_cookie(key))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return False
                body = ("<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
                        "<title>EchoLoop</title><body style='font:16px/1.6 system-ui;padding:32px;max-width:520px'>"
                        "<h2>需要访问密钥</h2><p>请在电脑上打开 EchoLoop 的「设置 → 手机访问」，用手机扫描二维码，"
                        "或打开那里显示的链接。</p></body>")
                data = i18n.to_ui(body, i18n.load(self.headers.get("Accept-Language"))["ui"]).encode()
                self.send_response(403)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return False
            self._json({"error": "forbidden"}, 403)
            return False

        def _redirect(self, target: str, query: str = ""):
            path, _, anchor = target.partition("#")
            self.send_response(302)
            self.send_header("Location", path + (f"?{query}" if query else "") + (f"#{anchor}" if anchor else ""))
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _file(self, path, ctype=None, download_name=None):
            if not path.exists() or not path.is_file():
                return self._json({"error": "not found"}, 404)
            if STATIC_DIR.resolve() in path.resolve().parents:
                ctype = ctype or {
                    ".js": "application/javascript; charset=utf-8",
                    ".mjs": "application/javascript; charset=utf-8",
                    ".css": "text/css; charset=utf-8",
                }.get(path.suffix.lower())
            # Vite bundles contain compiled code and must not be rewritten by legacy i18n.
            is_modern_asset = (STATIC_DIR / "modern").resolve() in path.resolve().parents
            if path.suffix.lower() in (".html", ".js", ".mjs") and STATIC_DIR.resolve() in path.resolve().parents and not is_modern_asset:
                # pages and scripts in the interface language; never cached, so a language switch shows at once
                body = i18n.page(path, i18n.load(self.headers.get("Accept-Language"))["ui"])
                self.send_response(200)
                self.send_header("Content-Type", ctype or mimetypes.guess_type(path.name)[0] or "text/plain")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(body)
                return None
            size = path.stat().st_size
            ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            start, end = 0, size - 1
            status = HTTPStatus.OK
            if rng:
                m = re.match(r"bytes=(\d*)-(\d*)", rng)
                if m:
                    if m.group(1):
                        start = int(m.group(1))
                        end = int(m.group(2)) if m.group(2) else size - 1
                    elif m.group(2):
                        start = max(0, size - int(m.group(2)))
                    end = min(end, size - 1)
                    if start > end:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.end_headers()
                        return
                    status = HTTPStatus.PARTIAL_CONTENT
            length = end - start + 1
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(length))
            if STATIC_DIR.resolve() in path.resolve().parents:
                self.send_header("Cache-Control", "no-cache")
            if status == HTTPStatus.PARTIAL_CONTENT:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            if download_name:
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(download_name)}")
            self.end_headers()
            try:
                with path.open("rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(1 << 20, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _video_data(self, vid):
            if not SAFE_ID.match(vid):
                return None
            f = LIBRARY_DIR / vid / "data.json"
            if not f.exists():
                return None
            return json.loads(f.read_text(encoding="utf-8"))

        # ------------------------------------------------------------ routes
        def do_GET(self):
            if not self._admit():
                return None
            u = urlparse(self.path)
            p = unquote(u.path)
            q = parse_qs(u.query)
            if p.startswith(LOCAL_ONLY) and not self._local_request():
                return self._json({"error": "这个设置只能在电脑上查看和修改。"}, 403)
            if p.rstrip("/") == "/modern":
                return self._file(STATIC_DIR / "modern" / "index.html", "text/html; charset=utf-8")
            if p == "/":
                return self._file(STATIC_DIR / "home.html", "text/html; charset=utf-8")
            if p in ("/listening", "/index.html"):
                return self._file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            if p == "/reading":
                return self._file(STATIC_DIR / "reading.html", "text/html; charset=utf-8")
            if p.startswith("/reading/"):
                return self._file(STATIC_DIR / "article.html", "text/html; charset=utf-8")
            if p == "/knowledge":
                return self._file(STATIC_DIR / "knowledge.html", "text/html; charset=utf-8")
            if p == "/api/home":
                return self._json(home_stats())
            if p == "/api/home/recent":
                return self._json(home_recent())
            if p == "/api/version":  # "local": only this computer can restart the server
                return self._json({**version_info(), "local": self._local_request()})
            if p == "/api/language":
                return self._json(i18n.public(self.headers.get("Accept-Language")))
            if p == "/api/storage":
                from . import storage

                return self._json(storage.overview())
            if p == "/api/search":
                return self._json(search.search_all((q.get("q") or [""])[0],
                                                    (q.get("scope") or ["all"])[0],
                                                    (q.get("limit") or ["30"])[0]))
            if p == "/api/reading":
                return self._json(reading.list_articles(include_managed=False))
            if p == "/api/metadata-services/health":
                from . import book_catalog

                return self._json(book_catalog.check_health())
            if p == "/api/classics":
                return self._json(classics.overview(summary=q.get("summary") == ["1"]))
            if p.startswith("/api/classics/") and p.endswith("/progress"):
                book_id = p[len("/api/classics/"):-len("/progress")]
                progress = classics.book_progress(book_id)
                return self._json(progress) if progress is not None else self._json({"error": "not found"}, 404)
            if p.startswith("/api/classics/") and p.endswith("/chapters"):
                book_id = p[len("/api/classics/"):-len("/chapters")]
                chapters = classics.book_chapters(book_id)
                return self._json(chapters) if chapters is not None else self._json({"error": "not found"}, 404)
            if p == "/api/periodicals":
                return self._json(periodicals.overview())
            if p.startswith(("/api/periodicals/images/", "/media/periodicals/")):
                prefix = "/media/periodicals/" if p.startswith("/media/periodicals/") else "/api/periodicals/images/"
                parts = p.removeprefix(prefix).split("/", 1)
                path = periodicals.image_file_path(parts[0], parts[1]) if len(parts) == 2 else None
                if not path:
                    return self._json({"error": "not found"}, 404)
                data_bytes = path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/webp")
                self.send_header("Content-Length", str(len(data_bytes)))
                self.send_header("Cache-Control", "public, max-age=604800")
                self.end_headers()
                self.wfile.write(data_bytes)
                return None
            if p == "/api/tts/status":
                return self._json(tts.status())
            if p == "/speaking":
                return self._file(STATIC_DIR / "speaking.html", "text/html; charset=utf-8")
            if p == "/writing":
                return self._file(STATIC_DIR / "writing.html", "text/html; charset=utf-8")
            if p == "/api/speaking":
                return self._json({**speaking.overview(), "questions": speaking.questions(),
                                   "hasApi": api_ready(), "recognizer": asr.load_settings().engine,
                                   "track": placement.load_profile().get("track", placement.DEFAULT_TRACK)})
            if p == "/api/speaking/sentences":
                source = (q.get("source") or ["video"])[0]
                return self._json({"sentences": speaking.sentences("video" if source == "video" else "passage")})
            if p.startswith("/api/speaking/rec/"):
                path = speaking.recording_path(p.rsplit("/", 1)[1])
                return self._file(path) if path else self._json({"error": "not found"}, 404)
            if p == "/api/output/targets":
                from . import output_loop

                try:
                    limit_words = int((q.get("limitWords") or ["5"])[0])
                except ValueError:
                    limit_words = 5
                try:
                    limit_sentences = int((q.get("limitSentences") or ["2"])[0])
                except ValueError:
                    limit_sentences = 2
                return self._json(output_loop.recommend_targets(load_vocab(), words.load_sentences(), limit_words, limit_sentences))
            if p == "/api/writing":
                return self._json({"tasks": writing.tasks(), "history": writing.history(), "hasApi": api_ready(),
                                   "minWords": writing.MIN_WORDS,
                                   "track": placement.load_profile().get("track", placement.DEFAULT_TRACK)})
            if p.startswith("/api/writing/"):
                entry = writing.load(p.rsplit("/", 1)[1])
                return self._json(entry) if entry else self._json({"error": "not found"}, 404)
            if p == "/api/asr":
                return self._json(asr.load_settings().public())
            if p == "/api/network":
                return self._json(network.status(self.server.server_port))
            if p == "/api/network/qr.svg":
                url = network.phone_url(self.server.server_port)
                if not url:
                    return self._json({"error": "not available"}, 404)
                svg = network.qr_svg(url)
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(svg)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(svg)
                return None
            if p == "/api/backup":
                return self._json(backup.status())
            if p == "/api/backup/export":
                videos = (q.get("videos") or ["0"])[0] == "1"
                backup.RESTORE_DIR.mkdir(parents=True, exist_ok=True)
                tmp = backup.RESTORE_DIR / f"export-{threading.get_ident()}.zip"
                try:
                    backup.write_zip(tmp, videos)
                    return self._file(tmp, "application/zip", backup.file_name())
                finally:
                    tmp.unlink(missing_ok=True)
            if p == "/api/tts":  # a sentence read by the neural voice (WAV, cached)
                q = parse_qs(urlparse(self.path).query)
                try:
                    audio = tts.synthesize((q.get("text") or [""])[0], (q.get("accent") or ["uk"])[0],
                                           float((q.get("speed") or ["1"])[0]))
                except (RuntimeError, ValueError) as error:
                    return self._json({"error": str(error)}, 409 if not tts.ready() else 400)
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(audio)))
                self.send_header("Cache-Control", "private, max-age=86400")
                self.end_headers()
                self.wfile.write(audio)
                return None
            if p.startswith("/api/reading/") and p.endswith("/summary"):
                summary = reading.article_summary(p.split("/")[3])
                return self._json(summary) if summary is not None else self._json({"error": "not found"}, 404)
            if p.startswith("/api/reading/") and p.endswith("/stream"):
                aid = p[len("/api/reading/"):-len("/stream")]

                def reading_snapshot():
                    article = reading.load_article(aid)
                    if not article:
                        return None
                    return {
                        "id": aid,
                        "content_status": article.get("content_status") or ("enriched" if article.get("cues") else "meta_only"),
                        "images_pending": bool(article.get("images_pending")),
                        "error_reason": article.get("error_reason"),
                        "updated_at": article.get("updated_at"),
                    }

                initial = reading_snapshot()
                if initial is None:
                    return self._json({"error": "not found"}, 404)
                return self._stream(
                    initial, reading_snapshot,
                    lambda state: state["content_status"] == "failed"
                    or (state["content_status"] == "enriched" and not state["images_pending"]),
                    timeout=120,
                )
            if p.startswith("/api/reading/") and p.endswith("/highlights"):
                parts = [seg for seg in p.split("/") if seg]
                if len(parts) != 4:
                    return self._json({"error": "not found"}, 404)
                aid = parts[2]
                if not reading.load_article(aid):
                    return self._json({"error": "not found"}, 404)
                return self._json(reading.load_highlights(aid))
            if p.startswith("/api/reading/"):
                aid = p.rsplit("/", 1)[1]
                data = reading.load_article(aid)
                if not data:
                    stub = periodicals.uncached_stub(aid)
                    if stub:
                        return self._json(reading.as_reading_unit(stub))
                    return self._json({"error": "not found"}, 404)
                if data.get("section") == "periodical" and data.get("images_pending"):
                    periodicals.schedule_images(aid)
                if data.get("section") in ("classic", "periodical") and (
                    data.get("content_status") == "raw_ready" or
                    (data.get("section") == "classic" and "content_status" not in data and not data.get("translator"))
                ):
                    reading.schedule_enrichment(aid, app.dic)
                    unit = reading.as_reading_unit({**data, "content_status": "raw_ready"})
                elif data.get("section") in ("classic", "periodical") and data.get("content_status") == "failed":
                    unit = reading.as_reading_unit(data)
                else:
                    unit = reading.as_reading_unit(reading.ensure_article_annotation(data, app.dic))
                if data.get("section") == "classic" and data.get("bookId"):
                    classic_book = classics.classic_book_info(data["bookId"])
                    chapter_meta = classics.classic_chapter_meta(data["bookId"], data.get("chapterIndex"))
                    if classic_book is not None:
                        if chapter_meta:
                            classic_book = {**classic_book, **chapter_meta}
                        unit["classicBook"] = classic_book
                    if chapter_meta:
                        unit["chapterSection"] = chapter_meta["section"]
                        unit["bodyIndex"] = chapter_meta["bodyIndex"]
                        unit["displayTitle"] = chapter_meta["displayTitle"]
                        unit["pageStart"] = chapter_meta["pageStart"]
                        unit["pageEnd"] = chapter_meta["pageEnd"]
                        unit["pageSource"] = chapter_meta["pageSource"]
                return self._json(unit)
            if p.startswith("/player/"):
                return self._file(STATIC_DIR / "player.html", "text/html; charset=utf-8")
            if p.rstrip("/") in MOVED:
                return self._redirect(MOVED[p.rstrip("/")], urlparse(self.path).query)
            if p == "/goals":
                return self._file(STATIC_DIR / "goals.html", "text/html; charset=utf-8")
            if p == "/api/goals":
                return self._json(goals.today())
            if p == "/api/usage":
                return self._json(usage.summary())
            if p == "/api/profile":
                profile = placement.public_profile(load_vocab())
                mdx_manager = getattr(app, "mdx", None)
                has_enabled = getattr(mdx_manager, "has_enabled", None)
                profile["hasMdx"] = bool(callable(has_enabled) and has_enabled())
                return self._json(profile)
            if p == "/api/placement":
                return self._json({"passages": [
                    {"title": x["title"], "level": x["level"], "text": x["text"],
                     "words": [{"id": w["id"], "s": w["s"], "e": w["e"], "en": w["en"]} for w in x["words"]]}
                    for x in placement.passages(app.dic, i18n.load()["native"])]})
            if p == "/review":
                return self._file(STATIC_DIR / "review.html", "text/html; charset=utf-8")
            if p == "/api/review":
                return self._json(review_queue(app.dic, load_vocab()))
            if p == "/wordbook":
                return self._file(STATIC_DIR / "wordbook.html", "text/html; charset=utf-8")
            if p == "/api/wordbook":
                return self._json(wordbook_overview(app.dic, i18n.load()["native"]))
            if p == "/api/plan":
                try:
                    days = max(1, min(365, int((q.get("days") or ["30"])[0])))
                except ValueError:
                    days = 30
                return self._json(plan.daily_plan(placement.load_profile(), load_vocab(), dictated_counts()[1], days=days))
            if p == "/mistakes":
                return self._file(STATIC_DIR / "mistakes.html", "text/html; charset=utf-8")
            if p == "/api/mistakes":
                return self._json(list_mistakes())
            if p == "/api/sidebar":
                return self._json(sidebar())
            if p == "/sentences":
                return self._file(STATIC_DIR / "sentences.html", "text/html; charset=utf-8")
            if p == "/vocab":
                return self._file(STATIC_DIR / "vocab.html", "text/html; charset=utf-8")
            if p.rstrip("/") == "/settings" or p.rstrip("/") in {f"/settings/{g}" for g in SETTINGS_GROUPS}:
                return self._file(STATIC_DIR / "settings.html", "text/html; charset=utf-8")
            if p.startswith("/static/classic-covers/"):
                from .book_importer import covers_dir
                name = p[len("/static/classic-covers/"):]
                if not re.fullmatch(r"[0-9a-f]{64}\.(?:jpg|jpeg|png|webp)", name):
                    return self._json({"error": "forbidden"}, 403)
                return self._file(covers_dir() / name)
            if p.startswith("/static/"):
                target = (STATIC_DIR / p[len("/static/") :]).resolve()
                if STATIC_DIR.resolve() not in target.parents:
                    return self._json({"error": "forbidden"}, 403)
                return self._file(target)
            if p == "/api/library":
                return self._json(library_with_recent())
            if p == "/api/connected-speech/pedagogy":
                from .connected_speech.pedagogy_zh import pedagogy

                return self._json(pedagogy())
            if p == "/api/connected-speech/knowledge":
                from .connected_speech.knowledge_data import get_knowledge_payload

                return self._json(get_knowledge_payload())
            if p == "/api/settings":
                if not self._local_request():
                    return self._json({"error": "请从本机页面打开设置。"}, 403)
                try:
                    return self._json(load_settings().public())
                except ValueError as error:
                    return self._json({"error": str(error)}, 500)
            if p.startswith("/api/video/"):
                vid = p.rsplit("/", 1)[1]
                data = self._video_data(vid)
                if not data:
                    return self._json({"error": "not found"}, 404)
                from .media import local_thumbnail
                from .pipeline import infer_translation_meta

                data = ensure_annotation(LIBRARY_DIR / vid, data, app.dic)
                thumb = local_thumbnail(LIBRARY_DIR / vid)
                return self._json({**data, **infer_translation_meta(data), "poster": f"/media/{vid}/{thumb.name}" if thumb else ""})
            if p.startswith("/api/dictation/"):
                vid = p.rsplit("/", 1)[1]
                if not SAFE_ID.match(vid):
                    return self._json({"error": "not found"}, 404)
                return self._json(load_dictation(vid))
            if p.startswith("/media/"):
                parts = p.split("/")
                if len(parts) == 4 and SAFE_ID.match(parts[2]) and re.match(r"^(video|thumb)\.\w+$", parts[3]):
                    return self._file(LIBRARY_DIR / parts[2] / parts[3])
                return self._json({"error": "not found"}, 404)
            if p.startswith("/kept/"):  # sentence clips kept from deleted videos
                parts = p.split("/")
                path = keep.audio_path(parts[2], parts[3]) if len(parts) == 4 and SAFE_ID.match(parts[2]) else None
                return self._file(path, "audio/mp4") if path else self._json({"error": "not found"}, 404)
            if p.startswith("/api/jobs/") and p.endswith("/stream"):
                job_id = p[len("/api/jobs/"):-len("/stream")]

                def job_snapshot():
                    job = app.pipeline.jobs.get(job_id)
                    return job.to_json() if job else None

                initial = job_snapshot()
                if initial is None:
                    return self._json({"error": "not found"}, 404)
                return self._stream(
                    initial, job_snapshot, lambda state: state["stage"] in ("done", "error"),
                    fingerprint=lambda: len(app.pipeline.jobs[job_id].log) if job_id in app.pipeline.jobs else None,
                )
            if p.startswith("/api/jobs/"):
                job = app.pipeline.jobs.get(p.rsplit("/", 1)[1])
                return self._json(job.to_json()) if job else self._json({"error": "not found"}, 404)
            if p == "/api/lookup":
                raw_query = re.sub(r"\s+", " ", (q.get("w") or [""])[0]).strip()[:200]
                is_phrase = " " in raw_query
                w = re.sub(r"[^a-z'-]", "", raw_query.lower()) if not is_phrase else ""
                # A phrase ("look up", "New York") must never be squeezed into one word and
                # mis-queried against ECDICT (which would silently look up "lookup"/"newyork").
                info = app.dic.lookup(w) if w else None
                if info:
                    from . import meanings, sentence

                    info = meanings.lookup(info, i18n.load()["native"], load_settings())
                    scope = sentence.TRACK_EXAMS.get(goals.track(), ())
                    info["tags"] = [t for t in sentence.exam_info(info.get("en") or w, app.dic)["tags"]
                                    if not scope or t in scope]
                result = info or {"en": raw_query or w, "zh": "", "phonetic": ""}
                mdx_manager = getattr(app, "mdx", None)
                has_enabled = getattr(mdx_manager, "has_enabled", None)
                result["hasMdx"] = bool(callable(has_enabled) and has_enabled())
                use_mdx = (q.get("mdx") or ["1"])[0].strip() != "0"
                raw_fallback = re.sub(r"\s+", " ", (q.get("fallback") or [""])[0]).strip()[:200]
                primary = raw_query or w
                if mdx_manager and use_mdx and primary:
                    entries = (
                        mdx_manager.lookup(primary, fallback=raw_fallback)
                        if raw_fallback
                        else mdx_manager.lookup(primary)
                    )
                    result["mdx"] = [
                        {
                            "dictionaryId": e.dictionary_id,
                            "dictionaryName": e.dictionary_name,
                            "keyText": e.key_text,
                            "html": e.html,
                        }
                        for e in entries
                    ]
                else:
                    result["mdx"] = []
                return self._json(result)
            if p == "/api/settings/dictionaries":
                if not self._local_request():
                    return self._json({"error": "forbidden"}, 403)
                entries = mdx_dictionary.fixed_config()
                status = app.mdx.status_report()
                out = []
                for e in entries:
                    s = status.get(e["id"], {})
                    out.append({
                        **e,
                        "exists": s.get("exists", Path(e["path"]).is_file()),
                        "status": s.get("status", "unloaded"),
                        "error": s.get("error"),
                    })
                return self._json({"dictionaries": out})
            if p == "/api/vocab":
                return self._json(vocab_with_sources())
            if p == "/api/sentences":
                return self._json(sentences_with_media())
            if p.startswith("/api/export/"):
                vid = p.rsplit("/", 1)[1].removesuffix(".srt")
                data = self._video_data(vid)
                if not data:
                    return self._json({"error": "not found"}, 404)
                mode = (q.get("mode") or ["bilingual"])[0]
                lines = []
                for n, c in enumerate(data["cues"], 1):
                    text = c["text"] if mode == "en" else (c.get("zh", "") if mode == "zh" else f'{c["text"]}\n{c.get("zh", "")}')
                    lines.append(f"{n}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{text}\n")
                body = "\n".join(lines).encode("utf-8")
                name = re.sub(r'[\\/:*?"<>|]+', "_", data.get("title") or vid)[:80] + ".srt"
                self.send_response(200)
                self.send_header("Content-Type", "application/x-subrip; charset=utf-8")
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(name)}")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return self._json({"error": "not found"}, 404)

        def _refuse_foreign(self) -> bool:
            """Writes (POST / DELETE) are only accepted from this app's own pages on this computer.

            Blocks other websites (a form or text/plain fetch needs no CORS preflight) and DNS rebinding."""
            if self._local_request():
                return False
            p = urlparse(self.path).path
            if (self._lan_request() and not p.startswith(LOCAL_ONLY)
                    and self.headers.get("Origin") in (None, f"http://{self.headers.get('Host', '')}")):
                return False  # a phone with the key, from this app's own pages
            self._json({"error": "请求需要来自本机页面。"}, 403)
            return True

        def do_POST(self):
            p = urlparse(self.path).path
            if not self._admit() or self._refuse_foreign():
                return None
            if p == "/api/classics/import":
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = 0
                if not 0 < length <= 50 * 1024 * 1024:
                    return self._json({"error": "请选择有效的 EPUB 文件，大小需在 50 MB 以内。"}, 400)
                query = parse_qs(urlparse(self.path).query)
                name = (query.get("filename") or [""])[0].replace("\\", "/").rsplit("/", 1)[-1]
                name = re.sub(r"[\x00-\x1f<>:\"/\\|?*]", "", name)[:200]
                uploads = book_importer.books_dir() / "_uploads"
                uploads.mkdir(parents=True, exist_ok=True)
                tmp = uploads / f"upload-{uuid.uuid4().hex}.epub"
                try:
                    with tmp.open("wb") as stream:
                        left = length
                        while left:
                            chunk = self.rfile.read(min(1 << 20, left))
                            if not chunk:
                                break
                            stream.write(chunk)
                            left -= len(chunk)
                    if left or not zipfile.is_zipfile(tmp):
                        tmp.unlink(missing_ok=True)
                        return self._json({"error": "这不是有效的 EPUB 文件。"}, 400)
                    job = book_importer.submit_epub_import(app.pipeline, tmp, filename=name,
                                                          overwrite=query.get("overwrite") == ["1"])
                except Exception:
                    tmp.unlink(missing_ok=True)
                    raise
                return self._json(job.to_json())
            if p == "/api/backup/import":  # a backup zip as the raw body
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0:
                    return self._json({"error": "请选择备份文件。"}, 400)
                backup.RESTORE_DIR.mkdir(parents=True, exist_ok=True)
                tmp = backup.RESTORE_DIR / f"upload-{int(time.time())}.zip"
                try:
                    with tmp.open("wb") as f:
                        left = n
                        while left > 0:
                            chunk = self.rfile.read(min(1 << 20, left))
                            if not chunk:
                                break
                            f.write(chunk)
                            left -= len(chunk)
                    return self._json(backup.restore(tmp))
                except (ValueError, zipfile.BadZipFile) as error:
                    msg = str(error) if isinstance(error, ValueError) else "这不是有效的 zip 备份文件。"
                    return self._json({"error": msg}, 400)
                finally:
                    tmp.unlink(missing_ok=True)
            if p == "/api/speaking/recognize":  # a recording from the speaking page (raw audio body)
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 < n <= speaking.MAX_UPLOAD:
                    return self._json({"error": "录音是空的或太长了。"}, 400)
                try:
                    path = speaking.save_recording(self.rfile.read(n), self.headers.get("Content-Type", ""))
                    result = asr.recognize(path)
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                except Exception as error:  # noqa: BLE001 - recognition failed; say why
                    return self._json({"error": f"语音识别失败：{error}"}, 500)
                return self._json({**result, "rec": path.name,
                                   "stats": speaking.delivery(result["words"], result["duration"])})
            settings_routes = ("/api/settings", "/api/settings/test", "/api/settings/models", "/api/settings/proxy")
            body = self._body()
            if p in ("/api/connected-speech/annotate", "/api/connected-speech/annotate-batch"):
                from . import storage
                from .connected_speech.predictor import annotate

                current = load_settings()
                accent = body.get("accent", body.get("csAccent", current.cs_accent))
                style = body.get("style", body.get("csStyle", current.cs_style))
                display_mode = body.get("display_mode", body.get("csDisplay", current.cs_display))
                if not isinstance(accent, str) or accent not in ("en-US", "en-GB"):
                    return self._json({"error": "accent must be en-US or en-GB"}, 400)
                if not isinstance(style, str) or style not in ("careful", "natural", "casual"):
                    return self._json({"error": "style must be careful, natural, or casual"}, 400)
                if not isinstance(display_mode, str) or display_mode not in ("learner", "ipa"):
                    return self._json({"error": "display_mode must be learner or ipa"}, 400)
                texts = [body.get("text")] if p.endswith("/annotate") else body.get("sentences")
                if p.endswith("/annotate") and not isinstance(texts[0], str):
                    return self._json({"error": "请提交一句英文原文。"}, 400)
                if not isinstance(texts, list) or len(texts) > 100 or any(not isinstance(text, str) or len(text) > 4000 for text in texts):
                    return self._json({"error": "句子列表无效，最多可批量提交 100 句。"}, 400)

                revision = storage.connected_speech_cache_revision()

                def cached_annotation(text):
                    key = storage.connected_speech_cache_key(text, accent, style, display_mode)
                    cached = storage.get_connected_speech_cache(key)
                    if (isinstance(cached, dict) and cached.get("_engine_revision") == revision
                            and isinstance(cached.get("annotation"), dict)):
                        return cached["annotation"]
                    result = annotate(text, accent=accent, style=style, display_mode=display_mode)
                    storage.put_connected_speech_cache(key, {"_engine_revision": revision, "annotation": result})
                    return result

                try:
                    results = [cached_annotation(text) for text in texts]
                except FileNotFoundError as error:
                    return self._json({"error": str(error)}, 503)
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                return self._json(results[0] if p.endswith("/annotate") else {"results": results})
            if p == "/api/sentence/analyze":
                from . import sentence

                vid, aid, sid, index = body.get("videoId"), body.get("articleId"), body.get("sentenceId"), body.get("index")
                modes = [k for k in ("videoId", "articleId", "sentenceId") if k in body]
                if len(modes) != 1:
                    return self._json({"error": "请选择一个视频、文章或金句。"}, 400)
                if "sentenceId" in body:
                    if not isinstance(sid, str) or not sid.strip():
                        return self._json({"error": "无效的金句 ID。"}, 400)
                    saved_sent = next((s for s in words.load_sentences() if s.get("id") == sid), None)
                    if not saved_sent:
                        return self._json({"error": "找不到这条金句。"}, 404)
                    cue = {"text": saved_sent.get("text") or "", "zh": saved_sent.get("zh") or ""}
                    if not str(cue["text"]).strip():
                        return self._json({"error": "这条金句没有原文。"}, 400)
                    directory = LIBRARY_DIR / "_sentence_lessons"
                    directory.mkdir(parents=True, exist_ok=True)
                else:
                    if type(index) is not int or index < 0:
                        return self._json({"error": "请选择一个视频或文章，并提供有效的句子序号。"}, 400)
                    if "articleId" in body:
                        if not isinstance(aid, str) or not reading.ARTICLE_ID.fullmatch(aid):
                            return self._json({"error": "无效的文章 ID。"}, 400)
                        data = reading.load_article(aid)
                        if data is None:
                            return self._json({"error": "找不到这篇文章。"}, 404)
                        data = reading.ensure_article_annotation(data, app.dic)
                        directory = reading.article_path(aid).parent
                    else:
                        if not isinstance(vid, str) or not SAFE_ID.fullmatch(vid):
                            return self._json({"error": "无效的视频或字幕序号。"}, 400)
                        data = self._video_data(vid)
                        if index >= len((data or {}).get("cues") or []):
                            return self._json({"error": "找不到这句字幕。"}, 404)
                        directory = LIBRARY_DIR / vid
                        data = ensure_annotation(directory, data, app.dic)
                    cues = (data or {}).get("cues") or []
                    if index >= len(cues):
                        return self._json({"error": "找不到这句话。" if aid else "找不到这句字幕。"}, 404)
                    cue = cues[index]
                    if not str(cue.get("text") or "").strip():
                        return self._json({"error": "这句话没有原文。" if aid else "这句字幕没有原文。"}, 400)
                    if "text" in body and body["text"] != cue["text"]:
                        return self._json({"error": "文章已更新，请刷新页面。" if aid else "字幕已更新，请刷新播放器。"}, 409)
                engine = body.get("engine")
                if engine is not None and engine not in ("local", "api"):
                    return self._json({"error": "无效的解析引擎。"}, 400)
                try:
                    analyze_settings = settings_for_engine(engine, load_settings())
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                force = bool(body.get("force"))
                try:
                    lesson = sentence.analyze(
                        directory, cue, app.dic, analyze_settings,
                        goals.track(), force=force, explicit_engine=bool(engine),
                    )
                except RuntimeError as error:
                    return self._json({"error": str(error)}, 502)
                except (ValueError, OSError):
                    return self._json({"error": "请检查本地语言模型、翻译设置和精讲缓存目录。"}, 500)
                return self._json({**lesson, "sentence": cue["text"], "translation": cue.get("zh") or ""})
            if p == "/api/settings/dictionaries":
                if not self._local_request():
                    return self._json({"error": "forbidden"}, 403)
                return self._json({"error": "朗文词典为固定词典，设置仅供查看。"}, 405)
            if p in settings_routes:
                if not body:
                    return self._json({"error": "请提交有效的设置。"}, 400)
                try:
                    if p == "/api/settings":
                        return self._json(save_settings(body).public())
                    if p == "/api/settings/proxy":
                        from .settings import save_proxy

                        return self._json(save_proxy(body.get("proxy", "")).public())
                    from .translate import list_models, translate_batch

                    discover = p == "/api/settings/models"
                    settings = settings_from({**body, "engine": "api"}, load_settings(), require_model=not discover)
                    if discover:
                        return self._json({"models": list_models(settings)})
                    translate_batch(["The subtitles are ready."], settings)
                    return self._json({"ok": True})
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                except RuntimeError as error:
                    return self._json({"error": str(error)}, 502)
                except OSError:
                    return self._json({"error": "无法保存本机设置。"}, 500)
            if p == "/api/import":
                url = (body.get("url") or "").strip()
                if not re.match(r"^https?://", url):
                    return self._json({"error": "请粘贴以 http(s):// 开头的视频链接"}, 400)
                job = app.pipeline.submit(url, str(body.get("quality") or "720"), bool(body.get("overwrite")))
                return self._json(job.to_json())
            if p == "/api/language":
                i18n.save(body, confirmed=True)
                return self._json(i18n.public())
            if p == "/api/shutdown":  # `echoloop --stop` on every system
                self._json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return None
            if p == "/api/restart":
                self._json({"ok": True})
                threading.Thread(target=restart_in_place, daemon=True).start()
                return None
            if p == "/api/reading":
                text = str(body.get("text") or "").strip()
                if len(re.findall(r"[A-Za-z]+", text)) < 3:
                    return self._json({"error": "请粘贴一段英文文章。"}, 400)
                if len(text) > reading.MAX_CHARS:
                    return self._json({"error": f"文章太长了，请控制在 {reading.MAX_CHARS // 1000}k 字符以内，或分几次粘贴。"}, 400)
                title = re.sub(r"\s+", " ", str(body.get("title") or "")).strip()[:120]
                return self._json(reading.submit_article(app.pipeline, text, title).to_json())
            if p == "/api/classics/open":
                book_id, chapter_index = body.get("bookId"), body.get("chapterIndex")
                if not isinstance(book_id, str) or type(chapter_index) is not int:
                    return self._json({"error": "bad request"}, 400)
                result = classics.open_chapter(app.pipeline, book_id, chapter_index)
                return self._json(result, 404 if "error" in result else 200)
            if p.startswith("/api/classics/") and (p.endswith("/metadata/refresh") or p.endswith("/metadata/search") or p.endswith("/metadata/apply")):
                action = p.rsplit("/", 1)[-1]
                book_id = p[len("/api/classics/"):-len(f"/metadata/{action}")]
                from . import book_catalog
                manifest = book_importer.load_manifest(book_id)
                if manifest is None:
                    if any(item["id"] == book_id for item in classics.BOOKS):
                        return self._json({"error": "内置经典节选不支持外部元信息刷新。"}, 400)
                    return self._json({"error": "not found"}, 404)
                if action == "search":
                    query = str(body.get("query") or manifest.get("title") or "").strip()
                    return self._json(book_catalog.search_candidates_by_title(query, language=manifest.get("language") or "", bypass_cache=True))
                if action == "apply":
                    result = book_catalog.apply_candidate_metadata(book_id, body.get("candidate"))
                    return self._json(result, 400 if result is None else 200)
                result = book_catalog.refresh_book_metadata(book_id)
                return self._json(result, 404 if result is None else 200)
            if p.startswith("/api/classics/") and p.endswith("/structure"):
                book_id = p[len("/api/classics/"):-len("/structure")]
                manifest = book_importer.load_manifest(book_id)
                if manifest is None:
                    if any(item["id"] == book_id for item in classics.BOOKS):
                        return self._json({"error": "内置经典节选不支持修改目录与页码配置。"}, 400)
                    return self._json({"error": "not found"}, 404)
                try:
                    updated = book_importer.update_book_structure(book_id, body)
                except ValueError as err:
                    return self._json({"error": str(err)}, 400)
                if updated is None:
                    return self._json({"error": "not found"}, 404)
                chapters = classics.book_chapters(book_id) or []
                summary_book = classics._book_with_chapters(updated, chapters)
                return self._json({
                    "structure": summary_book["structure"],
                    "chapters": chapters,
                    "bodyChapters": summary_book["bodyChapters"],
                    "frontmatterChapters": summary_book["frontmatterChapters"],
                    "backmatterChapters": summary_book["backmatterChapters"],
                    "completedBodyChapters": summary_book["completedBodyChapters"],
                })
            if p.startswith("/api/classics/") and p.endswith("/progress"):
                book_id = p[len("/api/classics/"):-len("/progress")]
                try:
                    result = classics.update_book_progress(book_id, body)
                except ValueError:
                    return self._json({"error": "bad request"}, 400)
                if result and "last_sentence_index" in body:
                    chapter = next((item for item in classics.book_chapters(book_id) or []
                                    if item["chapterIndex"] == result["last_chapter_index"]), None)
                    article = reading.load_article(chapter["articleId"]) if chapter and chapter.get("articleId") else None
                    if article and result["last_sentence_index"] + 1 > len(article.get("cues", [])) / 2:
                        classics.prefetch_next(app.pipeline, book_id, result["last_chapter_index"])
                return self._json(result) if result is not None else self._json({"error": "not found"}, 404)
            if p.startswith("/api/reading/") and p.endswith("/highlights"):
                parts = [seg for seg in p.split("/") if seg]
                if len(parts) != 4:
                    return self._json({"error": "not found"}, 404)
                aid = parts[2]
                try:
                    item = reading.save_highlight(aid, body)
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                except LookupError:
                    return self._json({"error": "not found"}, 404)
                return self._json(item) if item is not None else self._json({"error": "not found"}, 404)
            if p.startswith("/api/reading/") and p.endswith("/progress"):
                aid = p.split("/")[3]
                if type(body.get("completed", False)) is not bool:
                    return self._json({"error": "bad request"}, 400)
                result = reading.mark_progress(aid, body.get("completed", False))
                return self._json(result or {"error": "not found"}, 200 if result else 404)
            if p == "/api/tts/download":
                return self._json(tts.start_download())
            if p == "/api/speaking/shadow":
                text = str(body.get("text") or "")[:600]
                try:
                    score = min(1.0, max(0.0, float(body.get("score"))))
                except (TypeError, ValueError):
                    return self._json({"error": "bad score"}, 400)
                speaking.add_history({"kind": "shadow", "text": text, "score": round(score, 3),
                                      "source": str(body.get("source") or "")[:20],
                                      "rec": str(body.get("rec") or "")[:40]})
                return self._json(speaking.overview())
            if p == "/api/speaking/feedback":
                settings = load_settings()
                if settings.engine != "api":
                    return self._json({"error": "口语评分需要先在设置里配置 API。"}, 400)
                try:
                    part = int(body.get("part") or 1)
                    mode = str(body.get("mode") or ("ielts" if placement.load_profile().get("track") == "ielts" else "cet6"))
                    if mode not in ("cet6", "ielts"):
                        mode = "cet6"
                    stats = body.get("stats") if isinstance(body.get("stats"), dict) else {}
                    question = str(body.get("question") or "")[:600]
                    transcript = str(body.get("transcript") or "").strip()[:6000]
                    if len(transcript.split()) < 3:
                        return self._json({"error": "录音里没有识别到足够的英文。"}, 400)
                    target_words = body.get("targetWords") if isinstance(body.get("targetWords"), list) else None
                    result = speaking.feedback(part, question, transcript, stats, settings, i18n.load()["native"],
                                               mode=mode, target_words=target_words)
                except (ValueError, TypeError):
                    return self._json({"error": "bad request"}, 400)
                except RuntimeError as error:
                    return self._json({"error": str(error)}, 502)
                entry = speaking.add_history({"kind": "test", "mode": mode, "part": part, "question": question,
                                              "transcript": transcript, "stats": stats, "result": result,
                                              "rec": str(body.get("rec") or "")[:40]})
                return self._json(entry)
            if p == "/api/output/reward":
                from . import output_loop

                raw_words = body.get("words") if isinstance(body.get("words"), list) else []
                reward_key = str(body.get("key") or "").strip()[:200]
                rewarded = output_loop.reward_target_words([str(w) for w in raw_words if w],
                                                           reward_key=reward_key)
                return self._json({"ok": True, "rewarded": rewarded})
            if p == "/api/writing/mark":
                settings = load_settings()
                if settings.engine != "api":
                    return self._json({"error": "作文批改需要先在设置里配置 API。"}, 400)
                essay = str(body.get("essay") or "").strip()
                found = writing.find_task(str(body.get("taskId") or ""))
                kind, task = found if found else (str(body.get("kind") or "task2"), {})
                if kind not in writing.MIN_WORDS:
                    return self._json({"error": "bad kind"}, 400)
                prompt = task.get("prompt") or str(body.get("prompt") or "").strip()[:2000]
                if not prompt:
                    return self._json({"error": "请先选一道题，或粘贴你自己的题目。"}, 400)
                min_submit = 25 if kind == "cet6_trans" else 40
                if writing.word_count(essay) < min_submit:
                    return self._json({"error": f"内容太短了，至少写 {min_submit} 个词再批改。"}, 400)
                if len(essay) > writing.MAX_CHARS:
                    return self._json({"error": "作文太长了。"}, 400)
                request_id = self.headers.get("X-EchoLoop-Writing-Request", "")
                if request_id and not writing.REQUEST_ID.fullmatch(request_id):
                    return self._json({"error": "无效的批改请求编号。"}, 400)
                target_words = body.get("targetWords") if isinstance(body.get("targetWords"), list) else None
                seconds = body.get("seconds")
                try:
                    entry = writing.mark_and_save(
                        {"kind": kind, "taskId": task.get("id", ""), "prompt": prompt, "chart": task.get("chart"),
                         "essay": essay, "words": writing.word_count(essay),
                         "seconds": int(seconds) if isinstance(seconds, (int, float)) else None},
                        settings, i18n.load()["native"], target_words, request_id,
                    )
                except writing.MarkConflict as error:
                    return self._json({"error": str(error)}, 409)
                except RuntimeError as error:
                    return self._json({"error": str(error)}, 502)
                return self._json(entry)
            if p.startswith(LOCAL_ONLY) and not self._local_request():
                return self._json({"error": "这个设置只能在电脑上修改。"}, 403)
            if p == "/api/network":
                network.save(bool(body.get("lan")), new_key=body.get("newKey") is True)
                return self._json(network.status(self.server.server_port))
            if p == "/api/backup/settings":
                try:
                    backup.set_folder(str(body.get("folder") or ""), body.get("keep"))
                except backup.MissingFolder as error:  # the page offers to create it
                    return self._json({"error": str(error)}, 404)
                except (ValueError, TypeError) as error:
                    return self._json({"error": str(error)}, 400)
                return self._json(backup.status())
            if p == "/api/backup/mkdir":  # create the chosen backup folder
                folder = Path(str(body.get("folder") or "")).expanduser()
                if not folder.is_absolute() or not folder.parent.is_dir():
                    return self._json({"error": "找不到这个文件夹的上一级，请填写完整路径。"}, 400)
                try:
                    folder.mkdir(exist_ok=True)
                except OSError as error:
                    return self._json({"error": f"无法新建文件夹：{error}"}, 400)
                return self._json({"ok": True})
            if p == "/api/backup/now":
                try:
                    backup.backup_now()
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                return self._json(backup.status())
            if p in ("/api/asr", "/api/asr/download"):
                try:
                    if p == "/api/asr/download":
                        size = str(body.get("size") or "")
                        if size not in asr.MODELS:
                            return self._json({"error": "bad size"}, 400)
                        asr.download(size)
                        return self._json(asr.load_settings().public())
                    return self._json(asr.save_settings(body).public())
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
            if p == "/api/periodicals/sync":
                res = periodicals.sync_feeds(force=bool(body.get("force")))
                return self._json({**periodicals.overview(), **res})
            if p.startswith("/api/periodicals/") and p.endswith("/manual_content"):
                aid = p.split("/")[3]
                content = body.get("content")
                if not isinstance(content, str):
                    return self._json({"error": "bad request"}, 400)
                try:
                    article = periodicals.save_manual_content(aid, content)
                except LookupError as error:
                    return self._json({"error": str(error)}, 404)
                except ValueError as error:
                    return self._json({"error": str(error)}, 400)
                reading.schedule_enrichment(aid, app.dic)
                return self._json(reading.as_reading_unit(article))
            if p.startswith("/api/periodicals/") and (p.endswith("/fetch") or p.endswith("/retry")):
                aid = p.split("/")[3]
                try:
                    existing = reading.load_article(aid) if p.endswith("/retry") else None
                    article = (reading.retry_enrichment(aid, app.dic)
                               if existing and existing.get("section") == "periodical" else None)
                    if article is None:
                        article = periodicals.fetch_and_cache_article(aid, app.dic, force=bool(body.get("force")))
                    if article.get("content_status") == "raw_ready":
                        reading.schedule_enrichment(aid, app.dic)
                    return self._json(reading.as_reading_unit(article))
                except LookupError as error:
                    return self._json({"error": str(error)}, 404)
                except Exception as error:  # noqa: BLE001
                    stub = periodicals.uncached_stub(aid) or {}
                    return self._json({"error": str(error), "content_status": "failed",
                                       "error_reason": stub.get("error_reason")}, 502)
            if p.startswith("/api/reading/") and p.endswith("/retranslate"):
                aid = p.split("/")[3]
                if not reading.load_article(aid):
                    return self._json({"error": "not found"}, 404)
                return self._json(reading.retranslate_article(app.pipeline, aid).to_json())
            if p.startswith("/api/video/") and p.endswith("/shrink"):
                from .storage import SHRINK_MODES

                vid = p.split("/")[3]
                if not SAFE_ID.match(vid) or not (LIBRARY_DIR / vid / "data.json").exists():
                    return self._json({"error": "not found"}, 404)
                mode = str(body.get("mode") or "")
                if mode not in SHRINK_MODES:
                    return self._json({"error": "请选择压缩方式。"}, 400)
                return self._json(app.pipeline.shrink(vid, mode).to_json())
            if p.startswith("/api/video/") and p.endswith("/retranslate"):
                vid = p.split("/")[3]
                if not SAFE_ID.match(vid) or not (LIBRARY_DIR / vid / "data.json").exists():
                    return self._json({"error": "not found"}, 404)
                mode = str(body.get("mode") or "auto")
                if mode not in ("auto", "api", "local"):
                    return self._json({"error": "无效的翻译模式。"}, 400)
                return self._json(app.pipeline.retranslate(vid, mode).to_json())
            if p == "/api/recent":
                vid = str(body.get("videoId") or "")
                if not SAFE_ID.match(vid) or not (LIBRARY_DIR / vid / "data.json").exists():
                    return self._json({"error": "not found"}, 404)
                try:
                    t = float(body.get("time") or 0)
                except (TypeError, ValueError):
                    t = 0.0
                session = str(body.get("clientSession") or "")[:80]
                try:
                    seq = int(body.get("clientSeq"))
                except (TypeError, ValueError):
                    seq = None
                touch_recent(vid, t, session, seq)
                return self._json({"ok": True})
            if p.startswith("/api/dictation/"):
                vid = p.rsplit("/", 1)[1]
                if not SAFE_ID.match(vid):
                    return self._json({"error": "not found"}, 404)
                try:
                    i = int(body.get("i"))
                    score = min(1.0, max(0.0, float(body.get("score"))))
                except (TypeError, ValueError):
                    return self._json({"error": "bad request"}, 400)

                def attempt(prev):
                    return {
                        "score": round(score, 3),
                        "best": round(max(score, prev.get("best", 0)), 3),
                        "tries": prev.get("tries", 0) + 1,
                        "typed": str(body.get("typed") or "")[:1000],
                        "at": int(time.time()),
                    }

                with _dictation_lock:
                    if (LIBRARY_DIR / vid / "data.json").exists():
                        records = load_dictation(vid)
                        record = records[str(i)] = attempt(records.get(str(i), {}))
                        save_json(LIBRARY_DIR / vid / "dictation.json", records)
                    else:  # a sentence kept from a deleted video
                        record = keep.record_dictation(vid, i, attempt)
                        if record is None:
                            return self._json({"error": "not found"}, 404)
                plan.log_activity("dictate")
                return self._json(record)
            if p == "/api/placement/check":
                unknown = {str(i) for i in body.get("unknown") or []}
                return self._json({"questions": placement.spot_check(app.dic, unknown, lang=i18n.load()["native"],
                                                                     settings=load_settings())})
            if p == "/api/placement/result":
                ids = lambda key: {str(i) for i in body.get(key) or []}  # noqa: E731
                result = placement.score_test(app.dic, ids("unknown"), ids("wrong"), ids("checked"),
                                              lang=i18n.load()["native"], settings=load_settings())
                placement.record_test(result)
                return self._json({**result, "profile": placement.public_profile(load_vocab())})
            if p == "/api/profile":
                placement.update_profile(body)
                return self._json(placement.public_profile(load_vocab()))
            if p == "/api/wordbook":
                wordbook.save_state(body)
                return self._json(wordbook_overview(app.dic, i18n.load()["native"]))
            if p == "/api/wordbook/examples":  # example sentences for book words, written by the API (cached)
                items = [str(w).lower()[:60] for w in (body.get("words") or [])[:40] if isinstance(w, str)]
                track = placement.load_profile().get("track", placement.DEFAULT_TRACK)
                return self._json(wordbook.api_examples(items, i18n.load()["native"], load_settings(), say, track=track))
            if p == "/api/known":
                words.set_known(str(body.get("en") or ""), bool(body.get("known", True)))
                return self._json(placement.public_profile(load_vocab()))
            if p == "/api/review":
                en = str(body.get("en") or "").lower()
                grade = body.get("grade")
                if grade not in review.GRADES:
                    return self._json({"error": "bad grade"}, 400)
                before = words.find(load_vocab(), en)
                was_new = not (before and before.get("srs"))
                fresh = book_item(en, body) if not before and body.get("book") in wordbook.BOOK_IDS and en else None
                item = words.grade(en, grade, fresh)  # a 词书 word met for the first time joins the ledger
                if not item:
                    return self._json({"error": "not found"}, 404)
                plan.log_activity("review")
                if was_new:
                    plan.log_activity("new")
                return self._json({"srs": item["srs"], "dueCount": review_badge(load_vocab())})
            if p == "/api/activity":
                kind = body.get("kind")
                if kind not in ("listen", "read"):
                    return self._json({"error": "bad kind"}, 400)
                try:
                    seconds = min(120.0, max(0.0, float(body.get("seconds") or 0)))
                except (TypeError, ValueError):
                    return self._json({"error": "bad seconds"}, 400)
                return self._json(plan.log_activity(kind, seconds))
            if p == "/api/vocab":
                if i18n.load()["zh"] == "zh-TW":  # the page shows Traditional; store Simplified like everything else
                    for key in ("zh", "sentenceZh", "note"):
                        if isinstance(body.get(key), str):
                            body[key] = i18n.to_simplified(body[key])
                item = {
                    "key": str(body.get("key") or "")[:200],
                    "type": body.get("type") if body.get("type") in ("word", "phrase") else "word",
                    "en": str(body.get("en") or "")[:200],
                    "zh": str(body.get("zh") or "")[:500],
                    "note": str(body.get("note") or "")[:500],
                    "phonetic": str(body.get("phonetic") or "")[:100],
                    "sentence": str(body.get("sentence") or "")[:500],
                    "sentenceZh": str(body.get("sentenceZh") or "")[:500],
                    "videoId": str(body.get("videoId") or "")[:80],
                    "articleId": str(body.get("articleId") or "")[:40],
                    "sentenceIndex": int(body.get("sentenceIndex") or 0),
                    "time": float(body.get("time") or 0),
                    "added": int(time.time()),
                    # where the word sits in the sentence, for the cloze card in 单词复习: [[start, end], ...]
                    "spans": _spans(body.get("spans"), len(str(body.get("sentence") or "")[:500])),
                }
                if not item["en"]:
                    return self._json({"error": "empty"}, 400)
                source = "video" if item["videoId"] else "article" if item["articleId"] else "saved"
                words.add(item, source)  # straight into 单词复习; saving again keeps its review progress
                return self._json({"ok": True, "count": len(load_vocab())})
            if p == "/api/sentences":  # 句子收藏: a whole sentence, kept apart from the words
                text = re.sub(r"\s+", " ", str(body.get("text") or "")).strip()[:600]
                if not text:
                    return self._json({"error": "empty"}, 400)
                zh = str(body.get("zh") or "")[:600]
                if i18n.load()["zh"] == "zh-TW":
                    zh = i18n.to_simplified(zh)
                entry = words.add_sentence({
                    "text": text, "zh": zh, "title": str(body.get("title") or "")[:200],
                    "videoId": str(body.get("videoId") or "")[:80], "time": float(body.get("time") or 0),
                    "end": float(body.get("end") or 0), "articleId": str(body.get("articleId") or "")[:40],
                    "sentenceIndex": int(body.get("sentenceIndex") or 0)})
                return self._json(entry)
            return self._json({"error": "not found"}, 404)

        def do_DELETE(self):
            p = unquote(urlparse(self.path).path)
            if not self._admit() or self._refuse_foreign():
                return None
            if p.startswith("/api/classics/"):
                book_id = p[len("/api/classics/"):]
                if "/" in book_id:
                    return self._json({"error": "not found"}, 404)
                if any(book["id"] == book_id for book in classics.BOOKS):
                    return self._json({"error": "内置经典节选不支持删除。"}, 400)
                try:
                    ok = book_importer.delete_book(book_id)
                except OSError:
                    return self._json({"error": "删除失败，请检查文件是否被占用。"}, 500)
                return self._json({"ok": True}) if ok else self._json({"error": "not found"}, 404)
            if p.startswith("/api/vocab/"):
                words.remove(p[len("/api/vocab/") :])
                return self._json({"ok": True})
            if p.startswith("/api/sentences/"):
                ok = words.remove_sentence(p.rsplit("/", 1)[1])
                return self._json({"ok": True}) if ok else self._json({"error": "not found"}, 404)
            if p.startswith("/api/writing/"):
                ok = writing.delete(p.rsplit("/", 1)[1])
                return self._json({"ok": True}) if ok else self._json({"error": "not found"}, 404)
            if p.startswith("/api/reading/"):
                parts = [seg for seg in p.split("/") if seg]
                if len(parts) == 5 and parts[3] == "highlights":
                    ok = reading.delete_highlight(parts[2], parts[4])
                    return self._json({"ok": True}) if ok else self._json({"error": "not found"}, 404)
                if len(parts) == 3:
                    ok = reading.delete_article(parts[2])
                    return self._json({"ok": True}) if ok else self._json({"error": "not found"}, 404)
                return self._json({"error": "not found"}, 404)
            if p.startswith("/api/video/"):
                vid = p.rsplit("/", 1)[1]
                if SAFE_ID.match(vid) and (LIBRARY_DIR / vid).is_dir():
                    # mistakes and saved words keep their sentence and its sound
                    with _dictation_lock, _vocab_lock:
                        try:
                            kept = keep.archive(LIBRARY_DIR / vid, load_vocab())
                        except Exception as error:  # never block the delete; the words themselves stay in vocab
                            say("保留错句时出错：", str(error))
                            kept = {"sentences": 0, "audio": 0}
                        shutil.rmtree(LIBRARY_DIR / vid)
                    return self._json({"ok": True, "kept": kept})
                return self._json({"error": "not found"}, 404)
            return self._json({"error": "not found"}, 404)

    return Handler


def _already_running(url: str) -> bool:
    from urllib.error import HTTPError
    from urllib.request import Request, urlopen

    # Identify the listener even if a previous version cannot serve the library.
    try:
        response = urlopen(Request(url, method="HEAD"), timeout=2)
    except HTTPError as error:
        response = error  # older servers respond to HEAD with 501 and still identify themselves
    except OSError:
        return False
    with response:
        return response.headers.get("Server", "").startswith(("echoloop", "ielts-study", "whatsub-lite"))  # also pre-rename builds


def _stop_running_instance() -> bool:
    """Stop the EchoLoop server listening on PORT (including older ielts-study / whatsub-lite builds)."""
    import os
    import signal
    import subprocess

    try:
        pids = subprocess.run(["lsof", "-nP", f"-iTCP:{PORT}", "-sTCP:LISTEN", "-t"],
                              capture_output=True, text=True, timeout=5).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False
    stopped = False
    for pid in map(int, pids):
        command = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True).stdout
        if ("echoloop" in command or "ielts-study" in command or "whatsub-lite" in command) and pid != os.getpid():
            os.kill(pid, signal.SIGTERM)
            stopped = True
    if stopped:
        for _ in range(50):  # wait up to 5 s for the port to be released
            if not _already_running(f"http://{HOST}:{PORT}/"):
                break
            time.sleep(0.1)
    return stopped


def _running_is_stale(url: str) -> bool:
    """True when the server on the port runs older code than this checkout (or predates /api/version)."""
    from urllib.error import HTTPError
    from urllib.request import urlopen

    try:
        with urlopen(url + "api/version", timeout=2) as response:
            return json.loads(response.read()).get("running") != RUNNING_VERSION
    except HTTPError as error:
        return error.code == 404
    except (OSError, ValueError):
        return False


def cli_language() -> str:
    """Language for terminal messages: the saved interface language, else the system locale, else English."""
    import os

    saved = i18n._read()
    if saved:
        return i18n._normalize(saved)["ui"]
    env = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return i18n.from_browser(env.split(".")[0].replace("_", "-")) or "en"


def say(*parts: str) -> None:
    """Print a terminal message in the user's language. Pass addresses and numbers as separate parts, so the
    translatable text around them stays recognizable."""
    lang = cli_language()
    print(" ".join(i18n.to_ui(str(part), lang) for part in parts), flush=True)


def _request_shutdown(url: str) -> bool:
    """Ask the running server to quit (works on every system); False for builds without /api/shutdown."""
    from urllib.error import URLError
    from urllib.request import Request, urlopen

    origin = url.rstrip("/")
    try:
        with urlopen(Request(url + "api/shutdown", data=b"{}", method="POST",
                             headers={"Origin": origin, "Content-Type": "application/json"}), timeout=3):
            pass
    except (URLError, OSError):
        return False
    for _ in range(50):  # wait up to 5 s for the port to be released
        if not _already_running(url):
            return True
        time.sleep(0.1)
    return False


class Server(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second server bind the same port, so a second start would not notice
    # the first one; elsewhere it only allows a quick restart.
    allow_reuse_address = sys.platform != "win32"


def stop() -> int:
    """`echoloop --stop`: quit the server that is running in the background (e.g. started by the desktop app)."""
    url = f"http://{HOST}:{PORT}/"
    if not _already_running(url):
        say("EchoLoop 没有在运行。")
        return 0
    if _request_shutdown(url) or _stop_running_instance():
        say("已停止 EchoLoop。")
        return 0
    say("没能停止 EchoLoop。")
    return 1


def main(open_browser: bool = True, restart: bool = False, restart_stale: bool = True):
    LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
    say("EchoLoop 启动中…")
    url = f"http://{HOST}:{PORT}/"
    if _already_running(url) and (restart or (restart_stale and _running_is_stale(url))):
        if not restart:
            say("后台运行的是旧版本，正在换成最新代码…")
        if _request_shutdown(url) or _stop_running_instance():
            say("已停止旧的 EchoLoop，正在用最新代码重新启动…")
    try:
        httpd = Server((network.bind_host(), PORT), make_handler(App()))
    except OSError as error:
        if error.errno not in (errno.EADDRINUSE, 10048):  # 10048: WSAEADDRINUSE on Windows
            raise
        if _already_running(url):
            say("EchoLoop 已经在运行：", url)
            if open_browser:
                webbrowser.open(url)
            raise SystemExit(0) from None  # not an error: the page is open
        say("端口", str(PORT), "被其他程序占用。可以设置环境变量 ECHOLOOP_PORT 换一个端口，例如 8766。")
        raise SystemExit(1) from None
    say("已启动：", url, "（按 Ctrl+C 退出）")
    threading.Thread(target=asr._start_upgrade, daemon=True).start()  # finish a large speech model left half-way
    backup.start_auto()
    periodicals.ensure_seeded_async()
    if network.STARTED["lan"]:
        phone = network.phone_url(PORT)
        say("手机访问已开启：", phone or "（没有找到局域网地址）")
    if open_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        say("已退出")
