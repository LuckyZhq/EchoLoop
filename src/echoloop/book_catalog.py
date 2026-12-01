"""Book metadata enrichment and health checks for Open Library, Google Books, and Gutendex."""
from __future__ import annotations

import json
import logging
import os
import re
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait as _wait_futures
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, getproxies, urlopen

_ORIG_URLOPEN = urlopen

log = logging.getLogger(__name__)

USER_AGENT = "EchoLoop/1.0 (+https://github.com/echoloop)"
DEFAULT_TIMEOUT = 15.0
INTERACTIVE_TIMEOUT = 5.0
HEALTH_TIMEOUT = 15.0
SLOW_THRESHOLD_MS = 4000
OPEN_LIBRARY_MIN_INTERVAL = 0.35
RATE_LIMIT_COOLDOWN_SEC = 300.0
BOOK_RETRY_COOLDOWN_SEC = 600.0
QUERY_CACHE_TTL_SEC = 1800.0

OPEN_LIBRARY_BASE = "https://openlibrary.org"
GOOGLE_BOOKS_BASE = "https://www.googleapis.com/books/v1"
GUTENDEX_BASE = "https://gutendex.com"

HEALTH_URLS = {
    "open_library": f"{OPEN_LIBRARY_BASE}/search.json?title=the&fields=key,title&limit=1",
    "google_books": f"{GOOGLE_BOOKS_BASE}/volumes?q=intitle:the&maxResults=1",
    "gutendex": f"{GUTENDEX_BASE}/books/?search=the",
}

PROVIDER_META = {
    "open_library": {"name": "Open Library", "role": "primary"},
    "google_books": {"name": "Google Books", "role": "fallback"},
    "gutendex": {"name": "Gutendex", "role": "fallback"},
}

_STATE_LOCK = threading.Lock()
_OL_THROTTLE_LOCK = threading.Lock()
_ol_last_request_at = 0.0
_provider_cooldowns: dict[str, float] = {}
_query_cache: dict[tuple[str, str], tuple[float, object]] = {}
_inflight_queries: dict[tuple[str, str], threading.Event] = {}
_inflight_books: set[str] = set()
_book_cooldowns: dict[str, float] = {}
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="book-catalog")
_SEARCH_EXECUTOR = ThreadPoolExecutor(max_workers=3, thread_name_prefix="book-search")

_ISO_LANG_MAP = {
    "eng": "en", "en": "en",
    "fra": "fr", "fre": "fr", "fr": "fr",
    "deu": "de", "ger": "de", "de": "de",
    "spa": "es", "es": "es",
    "ita": "it", "it": "it",
    "rus": "ru", "ru": "ru",
    "jpn": "ja", "ja": "ja",
    "zho": "zh", "chi": "zh", "zh": "zh",
    "lat": "la", "la": "la",
    "grc": "grc", "ell": "el", "gre": "el", "el": "el",
    "por": "pt", "pt": "pt",
    "ara": "ar", "ar": "ar",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_text(value: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", (value or "").casefold(), flags=re.UNICODE)
    return re.sub(r"\s+", " ", cleaned).strip()


def _normalize_isbn(value: str) -> str:
    compact = re.sub(r"[\s-]+", "", (value or "").strip()).upper()
    if re.fullmatch(r"97[89]\d{10}", compact) or re.fullmatch(r"\d{9}[\dX]", compact):
        return compact
    return ""


def _normalize_lang(value: str) -> str:
    raw = (value or "").strip().lower()
    if raw.startswith("/languages/"):
        raw = raw[len("/languages/"):]
    raw = raw.replace("_", "-").split("-")[0]
    return _ISO_LANG_MAP.get(raw, raw)


def _titles_match(local_title: str, candidate_title: str) -> bool:
    a = _normalize_text(local_title)
    b = _normalize_text(candidate_title)
    if not a or not b:
        return False
    if a == b:
        return True
    # Allow subtitle omission only if the shorter is a clear prefix followed by space
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 4 and long_.startswith(short + " ")


def _authors_match(local_author: str, candidates: list[str]) -> bool:
    norm_local = _normalize_text(local_author)
    if not norm_local or norm_local == "unknown":
        return False
    local_parts = {p for p in norm_local.split() if len(p) > 1}
    for cand in candidates:
        norm_cand = _normalize_text(cand)
        if not norm_cand:
            continue
        if norm_local == norm_cand or norm_local in norm_cand or norm_cand in norm_local:
            return True
        cand_parts = {p for p in norm_cand.split() if len(p) > 1}
        # Match last name + at least one other token, or exact single-token surname when local is single token
        if local_parts and cand_parts:
            overlap = local_parts & cand_parts
            if len(overlap) >= 2 or (len(local_parts) == 1 and overlap):
                return True
    return False


def _in_provider_cooldown(provider: str) -> bool:
    with _STATE_LOCK:
        until = _provider_cooldowns.get(provider, 0.0)
        if until > time.monotonic():
            return True
        _provider_cooldowns.pop(provider, None)
        return False


def _mark_rate_limited(provider: str) -> None:
    with _STATE_LOCK:
        _provider_cooldowns[provider] = time.monotonic() + RATE_LIMIT_COOLDOWN_SEC


def _reset_state_for_tests() -> None:
    """Clear in-memory caches, cooldowns, and inflight tracking (for tests)."""
    with _STATE_LOCK:
        _provider_cooldowns.clear()
        _query_cache.clear()
        _inflight_queries.clear()
        _inflight_books.clear()
        _book_cooldowns.clear()


def _configured_proxy() -> str:
    try:
        from .settings import load_settings
        return (load_settings().proxy or "").strip()
    except Exception:
        return ""


def _proxies() -> dict[str, str] | None:
    """Resolve proxy settings: explicit settings.json > env vars > OS proxy."""
    configured = _configured_proxy()
    if configured == "direct":
        return {"http": "", "https": ""}
    if configured:
        return {"http": configured, "https": configured}
    http_p = os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy")
    https_p = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    all_p = os.environ.get("ALL_PROXY") or os.environ.get("all_proxy")
    proxies: dict[str, str] = {}
    if http_p or all_p:
        proxies["http"] = http_p or all_p
    if https_p or all_p:
        proxies["https"] = https_p or all_p
    if proxies:
        return proxies
    sys_proxies = getproxies()
    for scheme in ("http", "https"):
        if sys_proxies.get(scheme):
            proxies[scheme] = sys_proxies[scheme]
        elif sys_proxies.get("all"):
            proxies[scheme] = sys_proxies["all"]
    return proxies or None


def _http_error_meta(provider: str, code: int, elapsed_ms: int, checked_at: str) -> dict:
    if code == 429:
        _mark_rate_limited(provider)
        status = "rate_limited"
        msg = "HTTP 429 Too Many Requests"
    elif 500 <= code < 600:
        status = "unavailable"
        msg = f"HTTP {code}"
    else:
        status = "http_error"
        msg = f"HTTP {code}"
    return {
        "provider": provider,
        "status": status,
        "httpStatus": code,
        "elapsedMs": elapsed_ms,
        "checkedAt": checked_at,
        "message": msg,
    }


_THREAD_LOCAL = threading.local()


def _cffi_session(cffi_requests, proxies: dict[str, str] | None, *, reset: bool = False):
    key = tuple(sorted((proxies or {}).items()))
    entry = getattr(_THREAD_LOCAL, "cffi_session", None)
    if reset and entry is not None:
        try:
            entry[1].close()
        except Exception:
            pass
        entry = None
        _THREAD_LOCAL.cffi_session = None
    if entry is not None and entry[0] == key:
        return entry[1]
    if entry is not None:
        try:
            entry[1].close()
        except Exception:
            pass
    session = cffi_requests.Session(impersonate="chrome", proxies=proxies)
    _THREAD_LOCAL.cffi_session = (key, session)
    return session


def _http_get_json(url: str, *, provider: str, timeout: float = DEFAULT_TIMEOUT) -> tuple[dict | None, dict]:
    """Fetch JSON over HTTPS using curl_cffi (or urllib.request fallback) with structured status metadata."""
    checked_at = _now_iso()
    if _in_provider_cooldown(provider):
        return None, {
            "provider": provider,
            "status": "rate_limited",
            "httpStatus": 429,
            "elapsedMs": 0,
            "checkedAt": checked_at,
            "message": "Rate limited (cooldown active)",
        }

    if provider == "open_library":
        global _ol_last_request_at
        with _OL_THROTTLE_LOCK:
            wait = OPEN_LIBRARY_MIN_INTERVAL - (time.monotonic() - _ol_last_request_at)
            if wait > 0:
                time.sleep(wait)
            _ol_last_request_at = time.monotonic()

    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    started = time.monotonic()
    status_code: int | None = None
    raw: bytes = b""

    use_cffi = urlopen is _ORIG_URLOPEN
    if use_cffi:
        try:
            from curl_cffi import requests as cffi_requests
        except ImportError:
            use_cffi = False

    if use_cffi:
        proxies = _proxies()
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                session = _cffi_session(cffi_requests, proxies, reset=(attempt > 0))
                resp = session.get(url, headers=headers, timeout=timeout, http_version=2)
                status_code = int(resp.status_code)
                raw = resp.content
                last_err = None
                break
            except Exception as err:
                last_err = err
                _cffi_session(cffi_requests, proxies, reset=True)
                if attempt == 0 and (time.monotonic() - started) < timeout * 0.7:
                    continue
        if last_err is not None:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            msg = "Request timed out" if "timed out" in str(last_err).lower() or "timeout" in str(last_err).lower() else "Network unavailable"
            return None, {
                "provider": provider,
                "status": "unavailable",
                "httpStatus": None,
                "elapsedMs": elapsed_ms,
                "checkedAt": checked_at,
                "message": msg,
            }
        if status_code >= 400:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return None, _http_error_meta(provider, status_code, elapsed_ms, checked_at)
    else:
        req = Request(url, headers=headers)
        try:
            with urlopen(req, timeout=timeout) as resp:
                status_code = getattr(resp, "status", None) or resp.getcode()
                raw = resp.read()
        except HTTPError as err:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return None, _http_error_meta(provider, int(err.code), elapsed_ms, checked_at)
        except (URLError, TimeoutError, ssl.SSLError, OSError) as err:
            elapsed_ms = int((time.monotonic() - started) * 1000)
            reason = getattr(err, "reason", err)
            msg = "Request timed out" if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower() else "Network unavailable"
            return None, {
                "provider": provider,
                "status": "unavailable",
                "httpStatus": None,
                "elapsedMs": elapsed_ms,
                "checkedAt": checked_at,
                "message": msg,
            }

    elapsed_ms = int((time.monotonic() - started) * 1000)
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None, {
            "provider": provider,
            "status": "invalid_response",
            "httpStatus": status_code,
            "elapsedMs": elapsed_ms,
            "checkedAt": checked_at,
            "message": "Invalid JSON response",
        }
    if not isinstance(payload, dict):
        return None, {
            "provider": provider,
            "status": "invalid_response",
            "httpStatus": status_code,
            "elapsedMs": elapsed_ms,
            "checkedAt": checked_at,
            "message": "Unexpected JSON structure",
        }

    status = "slow" if elapsed_ms > SLOW_THRESHOLD_MS else "available"
    return payload, {
        "provider": provider,
        "status": status,
        "httpStatus": status_code,
        "elapsedMs": elapsed_ms,
        "checkedAt": checked_at,
        "message": "",
    }


def _validate_health_payload(provider: str, payload: dict) -> bool:
    if provider == "open_library":
        return isinstance(payload.get("docs"), list)
    if provider == "google_books":
        return isinstance(payload.get("items"), list) or isinstance(payload.get("totalItems"), int)
    if provider == "gutendex":
        return isinstance(payload.get("results"), list)
    return False


def check_provider_health(provider: str, *, timeout: float = HEALTH_TIMEOUT) -> dict:
    """Check a single metadata API provider using its real JSON query endpoint."""
    url = HEALTH_URLS[provider]
    payload, meta = _http_get_json(url, provider=provider, timeout=timeout)
    if payload is not None and not _validate_health_payload(provider, payload):
        meta["status"] = "invalid_response"
        meta["message"] = "Missing expected JSON fields"
    info = PROVIDER_META[provider]
    return {"name": info["name"], "role": info["role"], **meta}


def check_health(*, timeout: float = HEALTH_TIMEOUT) -> dict:
    """Concurrently check Open Library, Google Books, and Gutendex."""
    providers = ("open_library", "google_books", "gutendex")
    futures = {p: _SEARCH_EXECUTOR.submit(check_provider_health, p, timeout=timeout) for p in providers}
    services = [futures[p].result() for p in providers]
    return {"checkedAt": _now_iso(), "services": services}


def _cached_fetch(provider: str, cache_key: str, fetcher, *, bypass_cache: bool = False):
    """Deduplicate concurrent identical queries and cache results in memory."""
    key = (provider, cache_key)
    event = None
    with _STATE_LOCK:
        if not bypass_cache:
            cached = _query_cache.get(key)
            if cached and cached[0] > time.monotonic():
                return cached[1]
        existing = _inflight_queries.get(key)
        if existing is None:
            event = threading.Event()
            _inflight_queries[key] = event
    if existing is not None:
        existing.wait(timeout=DEFAULT_TIMEOUT + 2.0)
        with _STATE_LOCK:
            cached = _query_cache.get(key)
            return cached[1] if cached else None
    try:
        result = fetcher()
        if result is not None:
            with _STATE_LOCK:
                _query_cache[key] = (time.monotonic() + QUERY_CACHE_TTL_SEC, result)
        return result
    finally:
        with _STATE_LOCK:
            _inflight_queries.pop(key, None)
        if event is not None:
            event.set()


def _search_open_library_with_status(*, title: str = "", author: str = "", isbn: str = "", timeout: float = DEFAULT_TIMEOUT, bypass_cache: bool = False) -> tuple[list[dict], bool]:
    """Query Open Library Search API and return (items, transient_failure)."""
    fields = "key,title,author_name,first_publish_year,language,publisher,isbn,edition_key,cover_i"
    norm_isbn = _normalize_isbn(isbn)
    if norm_isbn:
        params = urlencode({"isbn": norm_isbn, "fields": fields, "limit": 5})
    else:
        if not title.strip():
            return [], False
        query = {"title": title.strip(), "fields": fields, "limit": 5}
        if author.strip() and author.strip().lower() != "unknown":
            query["author"] = author.strip()
        params = urlencode(query)
    url = f"{OPEN_LIBRARY_BASE}/search.json?{params}"

    def _fetch():
        payload, meta = _http_get_json(url, provider="open_library", timeout=timeout)
        if not payload or not isinstance(payload.get("docs"), list):
            return None if meta.get("status") in ("rate_limited", "unavailable") else []
        items = []
        for doc in payload["docs"]:
            if not isinstance(doc, dict):
                continue
            langs = [_normalize_lang(x) for x in (doc.get("language") or []) if isinstance(x, str)]
            isbns = [_normalize_isbn(x) for x in (doc.get("isbn") or []) if isinstance(x, str)]
            isbns = [x for x in isbns if x]
            pubs = [x.strip() for x in (doc.get("publisher") or []) if isinstance(x, str) and x.strip()]
            year = doc.get("first_publish_year")
            items.append({
                "provider": "open_library",
                "key": doc.get("key") or "",
                "title": (doc.get("title") or "").strip(),
                "authors": [a.strip() for a in (doc.get("author_name") or []) if isinstance(a, str) and a.strip()],
                "firstPublishedYear": year if isinstance(year, int) and not isinstance(year, bool) else None,
                "languages": list(dict.fromkeys(x for x in langs if x)),
                "publishers": pubs,
                "isbns": isbns,
                "coverId": doc.get("cover_i"),
            })
        return items

    res = _cached_fetch("open_library", params, _fetch, bypass_cache=bypass_cache)
    if res is None:
        return [], True
    return (res if isinstance(res, list) else []), False


def search_open_library(*, title: str = "", author: str = "", isbn: str = "", timeout: float = DEFAULT_TIMEOUT) -> list[dict]:
    """Query Open Library Search API and return normalized candidate records."""
    items, _ = _search_open_library_with_status(title=title, author=author, isbn=isbn, timeout=timeout)
    return items


def fetch_open_library_work(work_key: str, *, timeout: float = DEFAULT_TIMEOUT, bypass_cache: bool = False) -> dict | None:
    """Fetch Open Library Work JSON to inspect work-level original language."""
    if not work_key or not work_key.startswith("/works/"):
        return None
    url = f"{OPEN_LIBRARY_BASE}{work_key}.json"

    def _fetch():
        payload, _ = _http_get_json(url, provider="open_library", timeout=timeout)
        return payload if isinstance(payload, dict) else None

    return _cached_fetch("open_library_work", work_key, _fetch, bypass_cache=bypass_cache)


def _search_google_books_with_status(*, title: str = "", author: str = "", isbn: str = "", timeout: float = DEFAULT_TIMEOUT, bypass_cache: bool = False) -> tuple[list[dict], bool]:
    """Query Google Books Volumes API and return (items, transient_failure)."""
    norm_isbn = _normalize_isbn(isbn)
    if norm_isbn:
        q_val = f"isbn:{norm_isbn}"
        params = urlencode({"q": q_val, "maxResults": 5})
    else:
        if not title.strip():
            return [], False
        parts = [f"intitle:{quote(title.strip())}"]
        if author.strip() and author.strip().lower() != "unknown":
            parts.append(f"inauthor:{quote(author.strip())}")
        params = f"q={'+'.join(parts)}&maxResults=5&printType=books"
    url = f"{GOOGLE_BOOKS_BASE}/volumes?{params}"

    def _fetch():
        payload, meta = _http_get_json(url, provider="google_books", timeout=timeout)
        if not payload:
            return None if meta.get("status") in ("rate_limited", "unavailable") else []
        raw_items = payload.get("items")
        if not isinstance(raw_items, list):
            return []
        items = []
        for entry in raw_items:
            info = entry.get("volumeInfo") if isinstance(entry, dict) else None
            if not isinstance(info, dict):
                continue
            isbns = []
            for ident in info.get("industryIdentifiers") or []:
                if isinstance(ident, dict) and ident.get("identifier"):
                    norm = _normalize_isbn(str(ident["identifier"]))
                    if norm:
                        isbns.append(norm)
            desc = info.get("description") or ""
            if isinstance(desc, str):
                desc = re.sub(r"\s+", " ", desc).strip()
            else:
                desc = ""
            items.append({
                "provider": "google_books",
                "id": entry.get("id") or "",
                "title": (info.get("title") or "").strip(),
                "authors": [a.strip() for a in (info.get("authors") or []) if isinstance(a, str) and a.strip()],
                "publisher": (info.get("publisher") or "").strip(),
                "editionDate": (info.get("publishedDate") or "").strip(),
                "language": _normalize_lang(info.get("language") or ""),
                "isbns": isbns,
                "description": desc,
                "subjects": [c.strip() for c in (info.get("categories") or []) if isinstance(c, str) and c.strip()],
            })
        return items

    res = _cached_fetch("google_books", params, _fetch, bypass_cache=bypass_cache)
    if res is None:
        return [], True
    return (res if isinstance(res, list) else []), False


def search_google_books(*, title: str = "", author: str = "", isbn: str = "", timeout: float = DEFAULT_TIMEOUT) -> list[dict]:
    """Query Google Books Volumes API and return normalized edition candidates."""
    items, _ = _search_google_books_with_status(title=title, author=author, isbn=isbn, timeout=timeout)
    return items


def _search_gutendex_with_status(*, title: str = "", author: str = "", language: str = "", timeout: float = DEFAULT_TIMEOUT, bypass_cache: bool = False) -> tuple[list[dict], bool]:
    """Query Gutendex API and return (items, transient_failure)."""
    if not title.strip():
        return [], False
    query_text = title.strip()
    if author.strip() and author.strip().lower() != "unknown":
        query_text = f"{query_text} {author.strip()}"
    query = {"search": query_text}
    norm_lang = _normalize_lang(language)
    if norm_lang:
        query["languages"] = norm_lang
    params = urlencode(query)
    url = f"{GUTENDEX_BASE}/books/?{params}"

    def _fetch():
        payload, meta = _http_get_json(url, provider="gutendex", timeout=timeout)
        if not payload or not isinstance(payload.get("results"), list):
            return None if meta.get("status") in ("rate_limited", "unavailable") else []
        items = []
        for entry in payload["results"]:
            if not isinstance(entry, dict):
                continue
            authors = [a.get("name", "").strip() for a in (entry.get("authors") or []) if isinstance(a, dict) and a.get("name")]
            translators = [t.get("name", "").strip() for t in (entry.get("translators") or []) if isinstance(t, dict) and t.get("name")]
            langs = [_normalize_lang(x) for x in (entry.get("languages") or []) if isinstance(x, str)]
            items.append({
                "provider": "gutendex",
                "id": entry.get("id"),
                "title": (entry.get("title") or "").strip(),
                "authors": authors,
                "translators": translators,
                "languages": [x for x in langs if x],
                "subjects": [s.strip() for s in (entry.get("subjects") or []) if isinstance(s, str) and s.strip()],
            })
        return items

    res = _cached_fetch("gutendex", params, _fetch, bypass_cache=bypass_cache)
    if res is None:
        return [], True
    return (res if isinstance(res, list) else []), False


def search_gutendex(*, title: str = "", author: str = "", language: str = "", timeout: float = DEFAULT_TIMEOUT) -> list[dict]:
    """Query Gutendex API and return normalized public-domain candidates."""
    items, _ = _search_gutendex_with_status(title=title, author=author, language=language, timeout=timeout)
    return items


def _select_candidate(candidates: list[dict], *, title: str, author: str, isbn: str = "", language: str = "") -> tuple[dict | None, str]:
    """Select a single reliable candidate. Returns (candidate, match_reason_or_status)."""
    norm_isbn = _normalize_isbn(isbn)
    if norm_isbn:
        isbn_hits = [c for c in candidates if norm_isbn in (c.get("isbns") or [])]
        if len(isbn_hits) == 1:
            return isbn_hits[0], "isbn"
        if len(isbn_hits) > 1:
            # Verify consistent title if multiple records share ISBN
            titles = {_normalize_text(c.get("title", "")) for c in isbn_hits}
            if len(titles) == 1:
                return isbn_hits[0], "isbn"
            return None, "ambiguous"

    matched = [
        c for c in candidates
        if _titles_match(title, c.get("title", "")) and _authors_match(author, c.get("authors") or [])
    ]
    if not matched:
        return None, "no_match"
    if language:
        norm_lang = _normalize_lang(language)
        lang_filtered = [
            c for c in matched
            if not (c.get("languages") or ([c["language"]] if c.get("language") else []))
            or norm_lang in (c.get("languages") or [c.get("language")])
        ]
        if lang_filtered:
            matched = lang_filtered
    if len(matched) == 1:
        return matched[0], "title_author"
    # Multiple matches: safe only if they agree on firstPublishedYear (for OL) or are clearly the same work
    years = {c.get("firstPublishedYear") for c in matched if c.get("firstPublishedYear")}
    if len(years) <= 1:
        return matched[0], "title_author"
    return None, "ambiguous"


def _extract_work_original_language(work: dict | None) -> str:
    if not isinstance(work, dict):
        return ""
    # Open Library work records may store original_languages or languages
    for key in ("original_languages", "languages"):
        entries = work.get(key)
        if isinstance(entries, list) and len(entries) == 1 and isinstance(entries[0], dict):
            lang_key = entries[0].get("key", "")
            norm = _normalize_lang(lang_key)
            if norm:
                return norm
    return ""


def enrich_manifest_dict(manifest: dict, *, timeout: float = DEFAULT_TIMEOUT, bypass_cache: bool = False) -> tuple[dict, bool]:
    """Enrich a book manifest's metadata dict in-memory without overwriting EPUB fields.

    Returns (updated_manifest, changed).
    """
    title = (manifest.get("title") or "").strip()
    author = (manifest.get("author") or "").strip()
    text_lang = _normalize_lang(manifest.get("language") or "")
    meta = dict(manifest.get("metadata") or {})
    sources = dict(meta.get("fieldSources") or {})
    isbn = _normalize_isbn(meta.get("isbn") or "")

    meta.setdefault("publisher", "")
    meta.setdefault("editionDate", "")
    meta.setdefault("isbn", isbn)
    meta.setdefault("firstPublishedYear", None)
    meta.setdefault("originalLanguage", "")
    meta.setdefault("translator", "")
    meta.setdefault("subjects", [])
    meta["fieldSources"] = sources

    ambiguous = False
    queried_providers = 0
    transient_failures = 0
    enriched_any = False

    # 1. Open Library (Work-level firstPublishedYear, originalLanguage, plus fallback edition hints)
    need_ol = (meta["firstPublishedYear"] is None) or (not meta["originalLanguage"]) or (not meta["publisher"]) or (not meta["isbn"])
    if need_ol and (isbn or (title and author and author.lower() != "unknown")):
        queried_providers += 1
        ol_candidates, ol_failed = _search_open_library_with_status(title=title, author=author, isbn=isbn, timeout=timeout, bypass_cache=bypass_cache)
        if ol_failed:
            transient_failures += 1
        else:
            ol_hit, ol_reason = _select_candidate(ol_candidates, title=title, author=author, isbn=isbn)
            if ol_reason == "ambiguous":
                ambiguous = True
            elif ol_hit:
                if meta["firstPublishedYear"] is None and ol_hit.get("firstPublishedYear"):
                    meta["firstPublishedYear"] = ol_hit["firstPublishedYear"]
                    sources["firstPublishedYear"] = f"open_library:{ol_reason}"
                    enriched_any = True
                if not meta["originalLanguage"] and ol_hit.get("key"):
                    work = fetch_open_library_work(ol_hit["key"], timeout=timeout, bypass_cache=bypass_cache)
                    orig_lang = _extract_work_original_language(work)
                    if orig_lang:
                        meta["originalLanguage"] = orig_lang
                        sources["originalLanguage"] = f"open_library:{ol_reason}"
                        enriched_any = True
                if not meta["publisher"] and ol_hit.get("publishers"):
                    meta["publisher"] = ol_hit["publishers"][0]
                    sources["publisher"] = f"open_library:{ol_reason}"
                    enriched_any = True
                if not meta["isbn"] and ol_hit.get("isbns"):
                    meta["isbn"] = ol_hit["isbns"][0]
                    sources["isbn"] = f"open_library:{ol_reason}"
                    enriched_any = True

    # 2. Google Books (Edition-level publisher, editionDate, isbn, description - NEVER firstPublishedYear)
    need_gb = (not meta["publisher"]) or (not meta["editionDate"]) or (not meta["isbn"]) or (not (manifest.get("description") or "").strip())
    if need_gb and (isbn or (title and author and author.lower() != "unknown")):
        queried_providers += 1
        gb_candidates, gb_failed = _search_google_books_with_status(title=title, author=author, isbn=isbn, timeout=timeout, bypass_cache=bypass_cache)
        if gb_failed:
            transient_failures += 1
        else:
            gb_hit, gb_reason = _select_candidate(gb_candidates, title=title, author=author, isbn=isbn, language=text_lang)
            if gb_reason == "ambiguous":
                ambiguous = True
            elif gb_hit:
                if not meta["publisher"] and gb_hit.get("publisher"):
                    meta["publisher"] = gb_hit["publisher"]
                    sources["publisher"] = f"google_books:{gb_reason}"
                    enriched_any = True
                if not meta["editionDate"] and gb_hit.get("editionDate"):
                    meta["editionDate"] = gb_hit["editionDate"]
                    sources["editionDate"] = f"google_books:{gb_reason}"
                    enriched_any = True
                if not meta["isbn"] and gb_hit.get("isbns"):
                    meta["isbn"] = gb_hit["isbns"][0]
                    sources["isbn"] = f"google_books:{gb_reason}"
                    enriched_any = True
                if not (manifest.get("description") or "").strip() and gb_hit.get("description"):
                    manifest = {**manifest, "description": gb_hit["description"]}
                    sources["description"] = f"google_books:{gb_reason}"
                    enriched_any = True
                if not meta["subjects"] and gb_hit.get("subjects"):
                    meta["subjects"] = gb_hit["subjects"][:6]
                    sources["subjects"] = f"google_books:{gb_reason}"
                    enriched_any = True

    # 3. Gutendex (translator when language & title+author match)
    need_gx = not meta["translator"]
    if need_gx and title and author and author.lower() != "unknown":
        queried_providers += 1
        gx_candidates, gx_failed = _search_gutendex_with_status(title=title, author=author, language=text_lang, timeout=timeout, bypass_cache=bypass_cache)
        if gx_failed:
            transient_failures += 1
        else:
            gx_hit, gx_reason = _select_candidate(gx_candidates, title=title, author=author, language=text_lang)
            if gx_reason == "ambiguous":
                ambiguous = True
            elif gx_hit and gx_hit.get("translators"):
                # Only adopt translator if language matches the edition
                gx_langs = gx_hit.get("languages") or []
                if not text_lang or not gx_langs or text_lang in gx_langs:
                    meta["translator"] = ", ".join(gx_hit["translators"])
                    sources["translator"] = f"gutendex:{gx_reason}"
                    enriched_any = True

    all_transient_failed = (queried_providers > 0) and (transient_failures == queried_providers) and (not enriched_any)
    if all_transient_failed:
        meta["status"] = "failed"
    else:
        meta["checkedAt"] = _now_iso()
        if ambiguous and meta["firstPublishedYear"] is None and not meta["originalLanguage"]:
            meta["status"] = "ambiguous"
        elif meta["firstPublishedYear"] is not None or meta["originalLanguage"] or meta["translator"] or meta["publisher"]:
            meta["status"] = "enriched"
        else:
            meta["status"] = "checked"

    updated = {**manifest, "metadata": meta}
    return updated, True


def _merge_enriched_manifest(latest: dict, updated: dict, *, allow_external_override: bool = False) -> dict:
    """Non-destructively merge newly enriched fields into the latest manifest.

    Fields sourced from EPUB (fieldSources[field] == 'epub') are never overwritten.
    When allow_external_override=True (manual user selection), previously fetched external
    fields may be replaced by the newly chosen candidate.
    """
    latest_meta = dict(latest.get("metadata") or {})
    new_meta = updated.get("metadata") or {}
    latest_sources = dict(latest_meta.get("fieldSources") or {})
    new_sources = new_meta.get("fieldSources") or {}

    def _can_write(field: str, current_val) -> bool:
        if latest_sources.get(field) == "epub":
            return False
        if allow_external_override:
            return True
        return current_val is None or current_val == "" or current_val == []

    for field in ("publisher", "editionDate", "isbn", "originalLanguage", "translator"):
        if new_meta.get(field) and _can_write(field, latest_meta.get(field)):
            latest_meta[field] = new_meta[field]
            if field in new_sources:
                latest_sources[field] = new_sources[field]

    if new_meta.get("firstPublishedYear") is not None and _can_write("firstPublishedYear", latest_meta.get("firstPublishedYear")):
        latest_meta["firstPublishedYear"] = new_meta["firstPublishedYear"]
        if "firstPublishedYear" in new_sources:
            latest_sources["firstPublishedYear"] = new_sources["firstPublishedYear"]

    if new_meta.get("subjects") and _can_write("subjects", latest_meta.get("subjects")):
        latest_meta["subjects"] = list(new_meta["subjects"])
        if "subjects" in new_sources:
            latest_sources["subjects"] = new_sources["subjects"]

    merged = dict(latest)
    before_author = (latest.get("author") or "").strip()
    new_author = (updated.get("author") or "").strip()
    if new_author and latest_sources.get("author") != "epub":
        if not before_author or before_author.lower() == "unknown" or allow_external_override:
            merged["author"] = new_author
            if "author" in new_sources:
                latest_sources["author"] = new_sources["author"]

    if (updated.get("description") or "").strip() and _can_write("description", (latest.get("description") or "").strip()):
        merged["description"] = updated["description"]
        if "description" in new_sources:
            latest_sources["description"] = new_sources["description"]

    latest_meta["fieldSources"] = latest_sources
    latest_meta["status"] = new_meta.get("status", latest_meta.get("status", "pending"))
    if new_meta.get("checkedAt"):
        latest_meta["checkedAt"] = new_meta["checkedAt"]
    merged["metadata"] = latest_meta
    return merged


def enrich_book_manifest(book_id: str, *, timeout: float = DEFAULT_TIMEOUT, force: bool = False) -> bool:
    """Load, enrich, and atomically update a book's manifest.json if still present and unchanged."""
    return refresh_book_metadata(book_id, timeout=timeout, force=force) is not None


def _diff_updated_fields(before_meta: dict, before_desc: str, merged: dict, before_author: str = "") -> list[str]:
    after_meta = merged.get("metadata") or {}
    updated_fields = []
    if merged.get("author") and before_author != merged.get("author"):
        updated_fields.append("author")
    for field in ("publisher", "editionDate", "isbn", "originalLanguage", "translator", "subjects"):
        if after_meta.get(field) and before_meta.get(field) != after_meta.get(field):
            updated_fields.append(field)
    if after_meta.get("firstPublishedYear") is not None and before_meta.get("firstPublishedYear") != after_meta.get("firstPublishedYear"):
        updated_fields.append("firstPublishedYear")
    after_desc = (merged.get("description") or "").strip()
    if after_desc and before_desc != after_desc:
        updated_fields.append("description")
    return updated_fields


def _normalize_ui_candidate(item: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    title = (item.get("title") or "").strip()
    provider = (item.get("provider") or "").strip()
    if not title or provider not in ("open_library", "google_books", "gutendex"):
        return None
    authors = [a.strip() for a in (item.get("authors") or []) if isinstance(a, str) and a.strip()]
    langs = [x for x in (item.get("languages") or []) if isinstance(x, str) and x]
    if not langs and isinstance(item.get("language"), str) and item.get("language"):
        langs = [item["language"]]
    pubs = [p.strip() for p in (item.get("publishers") or []) if isinstance(p, str) and p.strip()]
    publisher = (item.get("publisher") or (pubs[0] if pubs else "")).strip()
    isbns = [x for x in (item.get("isbns") or []) if isinstance(x, str) and x]
    translators = [t.strip() for t in (item.get("translators") or []) if isinstance(t, str) and t.strip()]
    year = item.get("firstPublishedYear")
    return {
        "provider": provider,
        "key": str(item.get("key") or item.get("id") or ""),
        "title": title,
        "authors": authors[:4],
        "firstPublishedYear": year if isinstance(year, int) and not isinstance(year, bool) else None,
        "editionDate": (item.get("editionDate") or "").strip(),
        "languages": langs[:4],
        "publisher": publisher,
        "isbn": isbns[0] if isbns else (item.get("isbn") or "").strip(),
        "translator": ", ".join(translators) if translators else (item.get("translator") or "").strip(),
        "description": (item.get("description") or "").strip(),
        "subjects": [s.strip() for s in (item.get("subjects") or []) if isinstance(s, str) and s.strip()][:6],
    }


def search_candidates_by_title(title: str, *, language: str = "", timeout: float = INTERACTIVE_TIMEOUT, bypass_cache: bool = False) -> dict:
    """Search Open Library, Google Books, and Gutendex by title only for user disambiguation."""
    query = (title or "").strip()
    if not query:
        return {"candidates": [], "allFailed": False}

    def _run_ol():
        return _search_open_library_with_status(title=query, timeout=timeout, bypass_cache=bypass_cache)

    def _run_gb():
        return _search_google_books_with_status(title=query, timeout=timeout, bypass_cache=bypass_cache)

    def _run_gx():
        return _search_gutendex_with_status(title=query, language=language, timeout=timeout, bypass_cache=bypass_cache)

    futures = [
        _SEARCH_EXECUTOR.submit(_run_ol),
        _SEARCH_EXECUTOR.submit(_run_gb),
        _SEARCH_EXECUTOR.submit(_run_gx),
    ]
    done, not_done = _wait_futures(futures, timeout=timeout + 0.5)
    results = []
    for fut in futures:
        if fut in done:
            try:
                results.append(fut.result())
            except Exception:
                results.append(([], True))
        else:
            results.append(([], True))

    failures = sum(1 for _, failed in results if failed)
    candidates: list[dict] = []
    for items, _ in results:
        for item in items:
            norm = _normalize_ui_candidate(item)
            if norm:
                candidates.append(norm)
            if len(candidates) >= 15:
                break
        if len(candidates) >= 15:
            break
    return {"candidates": candidates, "allFailed": failures == 3 and not candidates}


def apply_candidate_metadata(book_id: str, candidate: dict, *, timeout: float = INTERACTIVE_TIMEOUT) -> dict | None:
    """Apply a user-selected metadata candidate non-destructively to a book manifest."""
    from . import book_importer

    if not isinstance(candidate, dict):
        return None
    provider = (candidate.get("provider") or "").strip()
    if provider not in ("open_library", "google_books", "gutendex"):
        return None
    manifest = book_importer.load_manifest(book_id)
    if not manifest:
        return None

    orig_lang = ""
    if provider == "open_library" and isinstance(candidate.get("key"), str) and candidate["key"].startswith("/works/"):
        work = fetch_open_library_work(candidate["key"], timeout=timeout)
        orig_lang = _extract_work_original_language(work)

    new_meta: dict = {"fieldSources": {}, "status": "enriched"}
    sources = new_meta["fieldSources"]
    if provider == "open_library":
        year = candidate.get("firstPublishedYear")
        if isinstance(year, int) and not isinstance(year, bool):
            new_meta["firstPublishedYear"] = year
            sources["firstPublishedYear"] = "open_library:manual"
        if orig_lang:
            new_meta["originalLanguage"] = orig_lang
            sources["originalLanguage"] = "open_library:manual"
        if candidate.get("publisher"):
            new_meta["publisher"] = str(candidate["publisher"]).strip()
            sources["publisher"] = "open_library:manual"
        if _normalize_isbn(str(candidate.get("isbn") or "")):
            new_meta["isbn"] = _normalize_isbn(str(candidate["isbn"]))
            sources["isbn"] = "open_library:manual"
    elif provider == "google_books":
        if candidate.get("publisher"):
            new_meta["publisher"] = str(candidate["publisher"]).strip()
            sources["publisher"] = "google_books:manual"
        if candidate.get("editionDate"):
            new_meta["editionDate"] = str(candidate["editionDate"]).strip()
            sources["editionDate"] = "google_books:manual"
        if _normalize_isbn(str(candidate.get("isbn") or "")):
            new_meta["isbn"] = _normalize_isbn(str(candidate["isbn"]))
            sources["isbn"] = "google_books:manual"
        if candidate.get("subjects"):
            new_meta["subjects"] = [str(s).strip() for s in candidate["subjects"] if str(s).strip()][:6]
            sources["subjects"] = "google_books:manual"
    elif provider == "gutendex":
        if candidate.get("translator"):
            new_meta["translator"] = str(candidate["translator"]).strip()
            sources["translator"] = "gutendex:manual"
        if candidate.get("subjects"):
            new_meta["subjects"] = [str(s).strip() for s in candidate["subjects"] if str(s).strip()][:6]
            sources["subjects"] = "gutendex:manual"

    new_meta["checkedAt"] = _now_iso()
    updated: dict = {"metadata": new_meta}
    authors = [str(a).strip() for a in (candidate.get("authors") or []) if str(a).strip()]
    if authors:
        updated["author"] = ", ".join(authors)
        sources["author"] = f"{provider}:manual"
    if provider == "google_books" and candidate.get("description"):
        updated["description"] = str(candidate["description"]).strip()
        sources["description"] = "google_books:manual"

    with book_importer._import_lock:
        latest = book_importer.load_manifest(book_id)
        if not latest:
            return None
        before_meta = dict(latest.get("metadata") or {})
        before_desc = (latest.get("description") or "").strip()
        before_author = (latest.get("author") or "").strip()
        merged = _merge_enriched_manifest(latest, updated, allow_external_override=True)
        book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", merged)

    after_meta = merged.get("metadata") or {}
    return {
        "author": merged.get("author", ""),
        "metadata": after_meta,
        "description": merged.get("description", ""),
        "updatedFields": _diff_updated_fields(before_meta, before_desc, merged, before_author),
        "status": after_meta.get("status", "enriched"),
    }


def refresh_book_metadata(book_id: str, *, timeout: float | None = None, force: bool = True) -> dict | None:
    """Refresh external metadata for a book without overwriting EPUB fields.

    When force=True, clears the book's cooldown and bypasses in-memory query caches.
    Returns structured metadata diff summary, or None if the book was deleted/replaced.
    """
    from . import book_importer

    effective_timeout = timeout if timeout is not None else (INTERACTIVE_TIMEOUT if force else DEFAULT_TIMEOUT)
    if force:
        with _STATE_LOCK:
            _book_cooldowns.pop(book_id, None)

    manifest = book_importer.load_manifest(book_id)
    if not manifest:
        return None
    initial_revision = manifest.get("revision")
    updated, changed = enrich_manifest_dict(manifest, timeout=effective_timeout, bypass_cache=force)
    if not changed:
        result = {
            "author": manifest.get("author", ""),
            "metadata": manifest.get("metadata") or {},
            "description": manifest.get("description", ""),
            "updatedFields": [],
            "status": (manifest.get("metadata") or {}).get("status", "checked"),
            "candidates": [],
        }
    else:
        with book_importer._import_lock:
            latest = book_importer.load_manifest(book_id)
            if not latest or latest.get("revision") != initial_revision:
                return None
            before_meta = dict(latest.get("metadata") or {})
            before_desc = (latest.get("description") or "").strip()
            before_author = (latest.get("author") or "").strip()
            merged = _merge_enriched_manifest(latest, updated)
            book_importer._json_write(book_importer.books_dir() / book_id / "manifest.json", merged)
        after_meta = merged.get("metadata") or {}
        result = {
            "author": merged.get("author", ""),
            "metadata": after_meta,
            "description": merged.get("description", ""),
            "updatedFields": _diff_updated_fields(before_meta, before_desc, merged, before_author),
            "status": after_meta.get("status", "checked"),
            "candidates": [],
        }

    if force and not result["updatedFields"] and result["status"] != "failed":
        title_res = search_candidates_by_title(
            manifest.get("title") or "",
            language=manifest.get("language") or "",
            timeout=effective_timeout,
            bypass_cache=True,
        )
        if title_res["candidates"]:
            result["candidates"] = title_res["candidates"]
        elif title_res["allFailed"]:
            result["status"] = "failed"
    return result


def needs_enrichment(manifest: dict) -> bool:
    """Return True if a book manifest has not been checked yet and is missing key metadata."""
    meta = manifest.get("metadata") or {}
    if meta.get("checkedAt") or meta.get("status") in ("enriched", "checked", "ambiguous"):
        return False
    return meta.get("firstPublishedYear") is None or not meta.get("originalLanguage")


def schedule_book_enrichment(book_id: str) -> bool:
    """Schedule background metadata enrichment for book_id with in-memory dedup & cooldown."""
    if not isinstance(book_id, str) or not book_id:
        return False
    now = time.monotonic()
    with _STATE_LOCK:
        if book_id in _inflight_books:
            return False
        if _book_cooldowns.get(book_id, 0.0) > now:
            return False
        _inflight_books.add(book_id)

    def _run():
        try:
            enrich_book_manifest(book_id)
            from . import book_importer
            latest = book_importer.load_manifest(book_id)
            if latest and (latest.get("metadata") or {}).get("status") == "failed":
                with _STATE_LOCK:
                    _book_cooldowns[book_id] = time.monotonic() + BOOK_RETRY_COOLDOWN_SEC
        except Exception:
            log.exception("Background metadata enrichment failed for %s", book_id)
            with _STATE_LOCK:
                _book_cooldowns[book_id] = time.monotonic() + BOOK_RETRY_COOLDOWN_SEC
        finally:
            with _STATE_LOCK:
                _inflight_books.discard(book_id)

    _executor.submit(_run)
    return True
