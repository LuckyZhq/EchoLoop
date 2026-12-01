"""Reject invalid connected-speech options with a JSON client error."""
import json
from http.server import ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from echoloop import server, storage
from echoloop.connected_speech import predictor


@pytest.mark.parametrize("option, value", [
    ("accent", []), ("accent", "en-AU"), ("style", {}),
    ("style", "formal"), ("display_mode", None),
])
def test_invalid_options_return_bad_request(option, value):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        payload = json.dumps({"text": "hello", option: value}).encode()
        request = Request(f"http://127.0.0.1:{httpd.server_port}/api/connected-speech/annotate", data=payload,
                          headers={"Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=5)
        assert error.value.code == 400
        assert option in json.load(error.value)["error"]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def test_missing_required_dictionary_returns_service_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "CONNECTED_SPEECH_CACHE_PATH", tmp_path / "missing-assets.sqlite3")
    monkeypatch.setattr(storage, "connected_speech_cache_revision", lambda: "missing-assets")

    def missing(*args, **kwargs):
        raise FileNotFoundError("缺少发音词典：ref/cmudict.dict")

    monkeypatch.setattr(predictor, "annotate", missing)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    thread = Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        request = Request(f"http://127.0.0.1:{httpd.server_port}/api/connected-speech/annotate",
                          data=json.dumps({"text": "hello"}).encode(), headers={"Content-Type": "application/json"})
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=5)
        assert error.value.code == 503
        assert "ref/cmudict.dict" in json.load(error.value)["error"]
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()
