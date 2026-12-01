import json
import re
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import urlopen

import pytest

from echoloop import i18n, reading, server
from echoloop.pipeline import Job


@pytest.fixture
def stream_server(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    monkeypatch.setattr(i18n, "load", lambda *_: {"ui": "zh-CN", "zh": "zh-CN"})
    jobs = {}
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(
        SimpleNamespace(dic=None, pipeline=SimpleNamespace(jobs=jobs))
    ))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_port}", jobs
    httpd.shutdown()
    thread.join()
    httpd.server_close()


def read_event(response):
    event = response.readline().decode().strip()
    data = response.readline().decode().strip()
    assert response.readline() == b"\n"
    return event, json.loads(data.removeprefix("data: "))


@pytest.mark.parametrize("stage", ["done", "error"])
def test_job_stream_terminal_and_missing(stream_server, stage):
    base, jobs = stream_server
    job = Job(url="sample", stage=stage, error="failed" if stage == "error" else None)
    jobs[job.id] = job
    with urlopen(f"{base}/api/jobs/{job.id}/stream", timeout=5) as response:
        assert response.headers["Content-Type"] == "text/event-stream; charset=utf-8"
        assert response.headers["Cache-Control"] == "no-cache"
        assert response.headers["Connection"] == "keep-alive"
        assert response.headers["X-Accel-Buffering"] == "no"
        assert read_event(response) == ("event: update", job.to_json())
        assert response.read() == b""
    with pytest.raises(HTTPError) as missing:
        urlopen(f"{base}/api/jobs/missing/stream", timeout=5)
    assert missing.value.code == 404
    assert json.load(missing.value)["error"] == "not found"


def test_job_stream_changes_and_concurrent_requests(stream_server):
    base, jobs = stream_server
    job = Job(url="sample", log=["same"] * 30)
    jobs[job.id] = job
    with urlopen(f"{base}/api/jobs/{job.id}/stream", timeout=5) as response:
        initial = read_event(response)
        with urlopen(f"{base}/api/jobs/{job.id}", timeout=2) as other:
            assert json.load(other) == initial[1]
        job.log.append("same")
        assert read_event(response) == initial
        job.stage, job.percent = "translate", 0.5
        event, updated = read_event(response)
        assert event == "event: update"
        assert updated["stage"] == "translate" and updated["percent"] == 50
        job.stage, job.video_id = "done", "video"
        assert read_event(response)[1]["videoId"] == "video"
        assert response.read() == b""


def test_reading_stream_waits_for_images_and_closes(stream_server):
    base, _ = stream_server
    article = {"id": "a0123456789ab", "content_status": "raw_ready", "images_pending": False}
    reading.save_article(article)
    with urlopen(f"{base}/api/reading/{article['id']}/stream", timeout=5) as response:
        event, initial = read_event(response)
        assert event == "event: update" and initial["content_status"] == "raw_ready"
        assert initial["updated_at"]
        article.update(content_status="enriched", images_pending=True)
        reading.save_article(article)
        assert read_event(response)[1]["images_pending"] is True
        article["images_pending"] = False
        reading.save_article(article)
        assert read_event(response)[1]["images_pending"] is False
        assert response.read() == b""
    article.update(content_status="failed", images_pending=True, error_reason="failed")
    reading.save_article(article)
    with urlopen(f"{base}/api/reading/{article['id']}/stream", timeout=5) as response:
        assert read_event(response)[1]["error_reason"] == "failed"
        assert response.read() == b""
    with pytest.raises(HTTPError) as missing:
        urlopen(f"{base}/api/reading/missing/stream", timeout=5)
    assert missing.value.code == 404


def test_reading_stream_heartbeat_and_timeout(stream_server, monkeypatch):
    base, _ = stream_server
    reading.save_article({"id": "a0123456789ab", "content_status": "raw_ready"})
    clock = [0.0]
    monkeypatch.setattr(server, "time", SimpleNamespace(
        monotonic=lambda: clock[0], sleep=lambda delay: clock.__setitem__(0, clock[0] + delay)
    ))
    with urlopen(f"{base}/api/reading/a0123456789ab/stream", timeout=5) as response:
        body = response.read().decode()
    assert body.startswith("event: update\n")
    assert body.count(": ping\n\n") == 7
    assert body.endswith('event: timeout\ndata: {"error":"timeout"}\n\n')


@pytest.mark.parametrize("path,content_type", [
    ("/static/js/pages/article.js", "application/javascript; charset=utf-8"),
    ("/static/js/shared/jobs.js", "application/javascript; charset=utf-8"),
    ("/static/css/tokens.css", "text/css; charset=utf-8"),
])
def test_nested_static_mime(stream_server, path, content_type):
    base, _ = stream_server
    with urlopen(base + path, timeout=5) as response:
        assert response.status == 200
        assert response.headers["Content-Type"] == content_type


def test_mjs_mime_and_path_traversal(stream_server, monkeypatch, tmp_path):
    base, _ = stream_server
    root = tmp_path / "static"
    root.mkdir()
    (root / "module.mjs").write_text("export {};", encoding="utf-8")
    monkeypatch.setattr(server, "STATIC_DIR", root)
    with urlopen(base + "/static/module.mjs", timeout=5) as response:
        assert response.headers["Content-Type"] == "application/javascript; charset=utf-8"
    with pytest.raises(HTTPError) as forbidden:
        urlopen(base + "/static/%2e%2e/module.mjs", timeout=5)
    assert forbidden.value.code == 403


def test_extracted_javascript_is_localized(stream_server, monkeypatch):
    base, _ = stream_server
    monkeypatch.setattr(i18n, "load", lambda *_: {"ui": "en", "zh": "zh-CN"})
    with urlopen(base + "/static/js/pages/article.js", timeout=5) as response:
        page = response.read().decode()
    assert "Translate again" in page
    with urlopen(base + "/static/js/shared/jobs.js", timeout=5) as response:
        shared = response.read().decode()
    assert "Failed" in shared


def test_page_modules_and_css_imports_resolve(stream_server):
    base, _ = stream_server
    for page in ("index", "player", "reading", "article", "settings", "knowledge"):
        html = (server.STATIC_DIR / f"{page}.html").read_text(encoding="utf-8")
        module = f"/static/js/pages/{page}.js"
        assert html.index('<script src="/static/common.js"></script>') < html.index(
            f'<script type="module" src="{module}"></script>'
        )
        assert not re.search(r"<script\s*>", html)
        with urlopen(base + module, timeout=5) as response:
            script = response.read().decode()
        for dependency in re.findall(r'from\s+["\'](/static/[^"\']+)["\']', script):
            with urlopen(base + dependency, timeout=5) as response:
                assert response.status == 200
    knowledge_html = (server.STATIC_DIR / "knowledge.html").read_text(encoding="utf-8")
    assert '<link rel="stylesheet" href="/static/css/knowledge.css">' in knowledge_html
    with urlopen(base + "/static/css/knowledge.css", timeout=5) as response:
        assert response.status == 200
    css = (server.STATIC_DIR / "app.css").read_text(encoding="utf-8")
    imports = re.findall(r'@import\s+url\(["\']([^"\']+)["\']\)', css)
    assert imports == [
        f"/static/css/{name}.css"
        for name in ("tokens", "base", "player", "reading", "study", "settings", "connected_speech")
    ]
    for path in imports:
        with urlopen(base + path, timeout=5) as response:
            assert response.status == 200
