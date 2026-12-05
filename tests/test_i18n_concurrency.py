from concurrent.futures import ThreadPoolExecutor, TimeoutError
from pathlib import Path
from threading import Event

import pytest

from echoloop import i18n


def test_language_save_waits_for_an_active_read(tmp_path, monkeypatch):
    path = tmp_path / "language.json"
    monkeypatch.setattr(i18n, "LIBRARY_DIR", tmp_path)
    monkeypatch.setattr(i18n, "SETTINGS_PATH", path)
    i18n.save({"ui": "en"})

    reading = Event()
    release = Event()
    writing = Event()
    original_read = Path.read_text

    def slow_read(self, *args, **kwargs):
        if self == path:
            with self.open("r", encoding="utf-8") as stream:
                reading.set()
                assert release.wait(5)
                return stream.read()
        return original_read(self, *args, **kwargs)

    def save_language():
        writing.set()
        return i18n.save({"ui": "zh-TW"})

    monkeypatch.setattr(Path, "read_text", slow_read)
    with ThreadPoolExecutor(max_workers=2) as pool:
        reader = pool.submit(i18n.load)
        try:
            assert reading.wait(5)
            writer = pool.submit(save_language)
            assert writing.wait(5)
            with pytest.raises(TimeoutError):
                writer.result(timeout=0.2)
        finally:
            release.set()
        assert reader.result(timeout=5)["ui"] == "en"
        assert writer.result(timeout=5)["ui"] == "zh-TW"

    assert i18n.load()["ui"] == "zh-TW"
