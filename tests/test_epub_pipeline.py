import hashlib
import io
import json
import threading
import zipfile
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.request import urlopen

import pytest

from echoloop import book_enricher, book_importer, classics, config, epub_parser, reading, sentence, server, words
from echoloop.settings import TranslationSettings


def make_epub(*, single=True, ncx=False, encrypted=False):
    output = io.BytesIO()
    nav_name = "toc.ncx" if ncx else "toc.xhtml"
    manifest_nav = (f'<item id="nav" href="../nav/{nav_name}" '
                    f'media-type="{"application/x-dtbncx+xml" if ncx else "application/xhtml+xml"}" '
                    f'{"properties=" + chr(34) + "nav" + chr(34) if not ncx else ""}/>')
    if single:
        items = '<item id="story" href="../text/Story%20One.xhtml" media-type="application/xhtml+xml"/>'
        spine = '<itemref idref="story"/>'
        targets = [("../text/Story%20One.xhtml#first", "Chapter I"),
                   ("../text/Story%20One.xhtml#second", "Chapter II")]
    else:
        items = (''.join(f'<item id="{name}" href="../text/{name}.xhtml" media-type="application/xhtml+xml"/>'
                         for name in ("cover", "toc", "copyright", "one", "two")))
        spine = ''.join(f'<itemref idref="{name}"/>' for name in ("cover", "toc", "copyright", "two", "one"))
        targets = [("../text/one.xhtml", "First"), ("../text/two.xhtml", "Second")]
    opf = f'''<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/">
    <metadata><dc:title>Example</dc:title><dc:creator>Jane</dc:creator><dc:creator>John</dc:creator>
    <dc:language>en-US</dc:language><meta name="cover" content="pic"/></metadata>
    <manifest>{manifest_nav}{items}<item id="pic" href="../images/Cover%20Art.jpg" media-type="image/jpeg"/>
    </manifest><spine>{spine}</spine></package>'''
    if ncx:
        points = ''.join(f'<navPoint><navLabel><text>{title}</text></navLabel><content src="{href}"/></navPoint>'
                         for href, title in targets)
        nav = f'<ncx><navMap>{points}</navMap></ncx>'
    else:
        links = ''.join(f'<li><a href="{href}">{title}</a></li>' for href, title in targets)
        nav = f'<html xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>{links}</ol></nav></body></html>'
    with zipfile.ZipFile(output, "w") as archive:
        archive.writestr("META-INF/container.xml",
                         '<container><rootfiles><rootfile full-path="OPS/pkg/content.opf"/></rootfiles></container>')
        archive.writestr("META-INF/encryption.xml", "<encryption>font obfuscation</encryption>")
        archive.writestr("OPS/pkg/content.opf", opf)
        archive.writestr("OPS/nav/" + nav_name, nav)
        archive.writestr("OPS/images/Cover Art.jpg", b"fake-cover")
        if single:
            story = (b"\xff\x00\x01" if encrypted else
                     b'<html><body><div><p><a id="first"/>Chapter I</p>'
                     b'<p>First <em>opening</em> sentence.<sup>[1]</sup></p><p>First ending.</p></div>'
                     b'<div><p><a id="second"/>Chapter II</p><p>Second opening.</p>'
                     b'<p>Second ending.</p></div></body></html>')
            archive.writestr("OPS/text/Story One.xhtml", story)
        else:
            for name in ("cover", "toc", "copyright"):
                archive.writestr(f"OPS/text/{name}.xhtml", "<html><body><p>Ignored text.</p></body></html>")
            for name in ("one", "two"):
                archive.writestr(f"OPS/text/{name}.xhtml",
                                 f"<html><body><h1>{name.title()}</h1><p>{name.title()} body.</p></body></html>")
    output.seek(0)
    return output


def replace_epub(source, replacements):
    output = io.BytesIO()
    with zipfile.ZipFile(source) as original, zipfile.ZipFile(output, "w") as changed:
        for name in original.namelist():
            changed.writestr(name, replacements.get(name, original.read(name)))
    output.seek(0)
    return output


@pytest.mark.parametrize("ncx", [False, True])
def test_single_file_nested_anchors_and_font_encryption(ncx):
    book = epub_parser.parse_epub(make_epub(ncx=ncx))
    assert (book["title"], book["author"], book["language"]) == ("Example", "Jane, John", "en")
    assert book["cover"] == {"data": b"fake-cover", "extension": ".jpg"}
    assert book["total_chapters"] == 2
    assert [chapter["title"] for chapter in book["chapters"]] == ["Chapter I", "Chapter II"]
    assert [chapter["paragraphs"] for chapter in book["chapters"]] == [
        ["First opening sentence.", "First ending."], ["Second opening.", "Second ending."],
    ]


def test_spine_order_and_non_body_files():
    book = epub_parser.parse_epub(make_epub(single=False))
    sections = [chapter["section"] for chapter in book["chapters"]]
    assert sections[:3] == ["hidden", "hidden", "frontmatter"]
    body = [chapter for chapter in book["chapters"] if chapter["section"] == "body"]
    assert [chapter["title"] for chapter in body] == ["Second", "First"]
    assert [chapter["paragraphs"] for chapter in body] == [["Two", "Two body."], ["One", "One body."]]


def test_sentence_boundaries_and_cleanup():
    text = ('Mr. Bennet met Mrs. Long and Dr. Smith. "What is his name?" '
            'The U.S.A. was founded in 1776. It was 3.14 miles... and more. '
            'They agreed at 10 a.m. Today is fine!')
    assert epub_parser.split_sentences(text) == [
        "Mr. Bennet met Mrs. Long and Dr. Smith.", '"What is his name?"',
        "The U.S.A. was founded in 1776.", "It was 3.14 miles... and more.",
        "They agreed at 10 a.m. Today is fine!",
    ]
    assert epub_parser._clean("* * *") == ""
    assert epub_parser._clean("  \xa0Words\n  together  ") == "Words together"


def test_single_letter_sentence_end_is_not_an_abbreviation():
    assert epub_parser.split_sentences("Neither did I. She left. Then I.") == [
        "Neither did I.", "She left.", "Then I.",
    ]
    assert epub_parser.split_sentences("The U.S.A. is large.") == ["The U.S.A. is large."]


def test_chapter_title_dedup_requires_close_match():
    assert epub_parser._chapter(
        "Chapter I", [{"tag": "p", "text": "I"}, {"tag": "p", "text": "Body text."}]
    )["paragraphs"] == ["I", "Body text."]
    assert epub_parser._chapter(
        "Chapter I: The Beginning", [{"tag": "h1", "text": "CHAPTER I"}, {"tag": "p", "text": "It began."}]
    )["paragraphs"] == ["It began."]


def test_binary_chapter_rejected_not_font_declaration():
    with pytest.raises(epub_parser.EncryptedContentError):
        epub_parser.parse_epub(make_epub(encrypted=True))


def test_heading_fallback_gutenberg_and_empty_paragraphs():
    story = '''<html><body><p>License before the book.</p>
    <p>*** START OF THE PROJECT GUTENBERG EBOOK EXAMPLE ***</p>
    <h1>CHAPTER I</h1><p><a id="empty"/></p><p>First<br/>sentence.</p><p>* * *</p>
    <h2>CHAPTER II</h2><p>Second sentence.</p>
    <p>*** END OF THE PROJECT GUTENBERG EBOOK EXAMPLE ***</p><p>License after the book.</p>
    </body></html>'''
    epub = replace_epub(make_epub(), {
        "OPS/nav/toc.xhtml": "<html><body><nav epub:type='toc'></nav></body></html>",
        "OPS/text/Story One.xhtml": story,
    })
    book = epub_parser.parse_epub(epub)
    assert [chapter["title"] for chapter in book["chapters"]] == ["CHAPTER I", "CHAPTER II"]
    assert [chapter["paragraphs"] for chapter in book["chapters"]] == [["First sentence."], ["Second sentence."]]
    assert book["total_words"] == 4


def test_empty_spine_document_does_not_prevent_heading_fallback():
    epub = replace_epub(make_epub(single=False), {
        "OPS/text/two.xhtml": "<html><body><p>* * *</p></body></html>",
        "OPS/text/one.xhtml": "<html><body><h1>Chapter 1</h1><p>First.</p><h1>Chapter 2</h1><p>Second.</p></body></html>",
    })
    book = epub_parser.parse_epub(epub)
    assert [chapter["section"] for chapter in book["chapters"][:3]] == ["hidden", "hidden", "frontmatter"]
    body = [chapter for chapter in book["chapters"] if chapter["section"] == "body"]
    assert [chapter["title"] for chapter in body] == ["Chapter 1", "Chapter 2"]
    assert [chapter["paragraphs"] for chapter in body] == [["First."], ["Second."]]


def test_cover_page_svg_fallback_without_manifest_image():
    source = io.BytesIO()
    with zipfile.ZipFile(source, "w") as archive:
        archive.writestr("OPS/cover.xhtml", '<html><body><svg><image xlink:href="images/art%20one.png"/></svg></body></html>')
        archive.writestr("OPS/images/art one.png", b"image")
    source.seek(0)
    with zipfile.ZipFile(source) as archive:
        cover = epub_parser._cover(archive, [{"path": "OPS/cover.xhtml", "id": "page", "properties": ""}], "")
    assert cover == {"data": b"image", "extension": ".png"}


def test_builtin_chapter_lookup_excludes_managed_articles(monkeypatch):
    monkeypatch.setattr(classics, "BOOKS", [{
        "id": "builtin-test", "chapters": [{"chapterIndex": 1, "title": "Chapter 1", "text": "Text."}],
    }])
    monkeypatch.setattr(reading, "list_articles", lambda *, include_managed: [
        {"id": "saved", "section": "classic", "bookId": "builtin-test", "chapterIndex": 1}
    ] if not include_managed else pytest.fail("managed chapters were included"))
    assert classics.open_chapter(None, "builtin-test", 1) == {"articleId": "saved"}


def test_builtin_pride_excerpt_is_removed_from_shelf(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    assert not any(book["id"] == "pride-and-prejudice" for book in classics.overview())


def test_enricher_translates_missing_text_with_existing_lesson(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    book = book_importer.import_book(source, dic=object(), annotator=lambda *args, **kw: None,
                                     language="zh-CN", log=lambda _: None)["book"]
    article_id = book["chapters"][0]["articleId"]
    article = reading.load_article(article_id)
    directory = reading.article_path(article_id).parent
    settings = TranslationSettings()
    monkeypatch.setattr(sentence, "_local_lesson",
                        lambda cue, dic, labels: {"source": "local", "structure": [], "vocabulary": [],
                                                  "expressions": []})
    for cue in article["cues"]:
        sentence.analyze(directory, cue, object(), settings, "")
    cache_path = directory / f"lesson-{sentence.cache_key(article['cues'][0], '')}-local.json"
    initial_cache = cache_path.read_bytes()
    calls = []

    def translator(cues, settings, lang):
        calls.append(cues[0]["text"])
        cues[0]["zh"] = "译文"
        return "local"

    options = {"book_id": book["id"], "chapters": "1", "settings": settings, "track": "",
               "dic": object(), "translate_fn": translator}
    dry = book_enricher.enrich_book(**options, dry_run=True)
    assert (dry["cached"], dry["pending"], len(calls)) == (0, 2, 0)
    result = book_enricher.enrich_book(**options)
    assert (result["processed"], result["failed"], len(calls)) == (2, 0, 2)
    assert all(cue["zh"] == "译文" for cue in reading.load_article(article_id)["cues"])
    assert cache_path.read_bytes() == initial_cache
    again = book_enricher.enrich_book(**options)
    assert (again["cached"], again["pending"], len(calls)) == (2, 0, 2)


def test_import_enrich_and_overwrite_are_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    annotate = lambda cues, dic, lang: None
    first = book_importer.import_book(source, dic=object(), annotator=annotate, language="zh-CN", log=lambda _: None)
    book = first["book"]
    assert first["skipped"] is False
    assert book["sourceHash"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert book_importer.import_book(source)["skipped"] is True
    assert len(list(book_importer.imported_books())) == 1
    item = book["chapters"][0]
    article_id = item["articleId"]
    reading.mark_progress(article_id, completed=True)
    monkeypatch.setattr(config, "LIBRARY_DIR", tmp_path / "library")
    words.add({"en": "opening", "articleId": article_id, "sentenceIndex": 0}, "article")
    words.add_sentence({"text": "First opening sentence.", "articleId": article_id, "sentenceIndex": 0})
    saved_words, saved_sentences = words.load(), words.load_sentences()
    calls = []

    def translator(cues, settings, lang):
        calls.append(cues[0]["text"])
        cues[0]["zh"] = "译文"
        return "local"

    monkeypatch.setattr(sentence, "_local_lesson",
                        lambda cue, dic, labels: {"source": "local", "structure": [], "vocabulary": [],
                                                  "expressions": []})
    options = {"book_id": book["id"], "chapters": "1", "settings": TranslationSettings(), "track": "",
               "dic": object(), "translate_fn": translator}
    dry = book_enricher.enrich_book(**options, dry_run=True)
    assert (dry["total"], dry["cached"], dry["pending"]) == (2, 0, 2)
    assert not calls
    result = book_enricher.enrich_book(**options)
    assert (result["processed"], result["failed"], len(calls)) == (2, 0, 2)
    again = book_enricher.enrich_book(**options)
    assert (again["cached"], again["pending"], len(calls)) == (2, 0, 2)
    cue = reading.load_article(article_id)["cues"][0]
    cache_path = reading.article_path(article_id).parent / f"lesson-{sentence.cache_key(cue, '')}-local.json"
    original_cache = cache_path.read_bytes()
    overwritten = book_importer.import_book(source, overwrite=True, dic=object(), annotator=annotate,
                                            language="zh-CN", log=lambda _: None)["book"]
    assert overwritten["revision"] != book["revision"]
    assert overwritten["chapters"][0]["articleId"] == article_id
    assert reading.article_progress(article_id)["completedAt"]
    assert reading.load_article(article_id)["cues"][0]["zh"] == "译文"
    assert cache_path.read_bytes() == original_cache
    assert words.load() == saved_words
    assert words.load_sentences() == saved_sentences
    assert book_enricher.enrich_book(**options)["cached"] == 2
    shelf = next(item for item in classics.overview(summary=True) if item["id"] == book["id"])
    assert "chapters" not in shelf and shelf["totalChapters"] == 2
    assert classics.open_chapter(None, book["id"], 1) == {"articleId": article_id}


def test_overwrite_removes_stale_revision_and_chapter_stub(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub(ncx=True).getvalue())
    first = book_importer.import_book(source, dic=object(), annotator=lambda *args, **kw: None,
                                     language="en", log=lambda _: None)["book"]
    parsed = epub_parser.parse_epub(make_epub(ncx=True))
    parsed["chapters"] = parsed["chapters"][:1]
    parsed["total_chapters"] = 1
    parsed["total_words"] = parsed["chapters"][0]["word_count"]
    monkeypatch.setattr(epub_parser, "parse_epub", lambda _: parsed)
    stale_article = first["chapters"][1]["articleId"]
    second = book_importer.import_book(source, overwrite=True, dic=object(),
                                      annotator=lambda *args, **kw: None, language="en",
                                      log=lambda _: None)["book"]
    assert second["totalChapters"] == 1
    assert not (book_importer.books_dir() / first["id"] / "revisions" / first["revision"]).exists()
    assert not reading.article_path(stale_article).exists()
    assert reading.article_path(second["chapters"][0]["articleId"]).exists()


def test_imported_book_http_loads_chapter_on_demand(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    book = book_importer.import_book(source, dic=object(), annotator=lambda *args, **kw: None,
                                     language="en", log=lambda _: None)["book"]
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.make_handler(SimpleNamespace(dic=None, pipeline=None)))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    try:
        with urlopen(base + "/api/classics?summary=1") as response:
            shelf = json.load(response)
        summary = next(item for item in shelf if item["id"] == book["id"])
        assert "chapters" not in summary
        with urlopen(base + f"/api/classics/{book['id']}/chapters") as response:
            chapters = json.load(response)
        assert len(chapters) == 2
        assert all("cues" not in chapter and "wordCount" in chapter for chapter in chapters)
        monkeypatch.setattr(book_importer, "imported_books",
                            lambda: (_ for _ in ()).throw(AssertionError("full shelf scan")))
        assert [item["chapterIndex"] for item in classics.book_chapters(book["id"])] == [1, 2]
        with urlopen(base + f"/api/reading/{chapters[0]['articleId']}") as response:
            article = json.load(response)
        assert article["cues"][0]["text"] == "First opening sentence."
        assert reading.delete_article(chapters[0]["articleId"]) is False
        with urlopen(base + "/api/reading") as response:
            library = json.load(response)
        assert chapters[0]["articleId"] not in {item["id"] for item in library}
        with urlopen(base + book["cover"]) as response:
            assert response.read() == b"fake-cover"
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join()


def test_raw_chapter_enrichment_preserves_original_and_rejects_stale_write(tmp_path, monkeypatch):
    from echoloop import settings

    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    book = book_importer.import_book(source, language="zh-CN", log=lambda _: None)["book"]
    aid = book["chapters"][0]["articleId"]
    raw = reading.load_article(aid)
    assert raw["content_status"] == "raw_ready"
    monkeypatch.setattr(settings, "load_settings", lambda: object())
    monkeypatch.setattr(settings, "settings_for_engine", lambda engine, current: engine)

    def enrich(text, dic, *, cues, settings, lang):
        assert settings == "local"
        current = reading.load_article(aid)
        if current["content_status"] == "raw_ready":
            current["inlineImages"] = [{"localUrl": "/media/periodicals/example.webp"}]
            reading.save_article(current)
        for cue in cues:
            cue["zh"] = "译文"
        return {"cues": cues, "translator": "local"}

    monkeypatch.setattr(reading, "enrich_reading_unit", enrich)
    reading._enrich_unit(raw, object())
    completed = reading.load_article(aid)
    assert completed["content_status"] == "enriched"
    assert completed["inlineImages"][0]["localUrl"] == "/media/periodicals/example.webp"
    assert all(cue["zh"] == "译文" for cue in completed["cues"])
    reading._enrich_unit(raw, object())
    assert reading.load_article(aid) == completed


def test_enricher_continues_and_resumes_after_failure(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    book = book_importer.import_book(source, dic=object(), annotator=lambda *args, **kw: None,
                                     language="zh-CN", log=lambda _: None)["book"]
    monkeypatch.setattr(sentence, "_local_lesson", lambda cue, dic, labels: {"source": "local"})
    errors = [True]

    def translator(cues, settings, lang):
        if errors and "opening" in cues[0]["text"]:
            raise RuntimeError("temporary failure")
        cues[0]["zh"] = "译文"
        return "local"

    options = {"book_id": book["id"], "chapters": "1", "settings": TranslationSettings(), "track": "",
               "dic": object(), "translate_fn": translator}
    result = book_enricher.enrich_book(**options)
    assert (result["processed"], result["failed"]) == (1, 1)
    assert "chapter_index=1 sentence_index=1" in caplog.text
    errors.clear()
    resumed = book_enricher.enrich_book(**options)
    assert (resumed["cached"], resumed["processed"], resumed["failed"]) == (1, 1, 0)
    assert book_enricher.enrich_book(**options)["cached"] == 2


def test_enricher_translates_with_selected_engine_and_retries_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    book = book_importer.import_book(source, dic=object(), annotator=lambda *args, **kw: None,
                                     language="zh-CN", log=lambda _: None)["book"]
    monkeypatch.setattr(sentence, "_local_lesson", lambda cue, dic, labels: {"source": "local"})
    monkeypatch.setattr(sentence, "_model_lesson", lambda cue, dic, settings, labels: {"source": "api"})
    calls = []

    def translator(cues, settings, lang):
        calls.append(settings.engine)
        cues[0]["zh"] = settings.engine
        return settings.engine

    common = {"book_id": book["id"], "chapters": "1", "track": "", "dic": object()}
    book_enricher.enrich_book(**common, settings=TranslationSettings(), translate_fn=translator)
    api = TranslationSettings(engine="api", base_url="https://localhost", model="test-model")
    fallback = book_enricher.enrich_book(**common, settings=api, translator="llm",
                                         translate_fn=lambda *args, **kw: "local")
    assert fallback["failed"] == 2
    assert book_enricher.enrich_book(**common, settings=api, translator="llm", dry_run=True)["cached"] == 0
    result = book_enricher.enrich_book(**common, settings=api, translator="llm", translate_fn=translator)
    assert (result["processed"], result["failed"]) == (2, 0)
    assert calls == ["local", "local", "api", "api"]
    article = reading.load_article(book["chapters"][0]["articleId"])
    assert all(cue["zh"] == "api" and cue["translationEngine"] == "api" for cue in article["cues"])
    assert article["translator"] == "api"
    assert book_enricher.enrich_book(**common, settings=api, translator="llm", dry_run=True)["cached"] == 2


def test_overwrite_failure_keeps_active_revision(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    source = tmp_path / "example.epub"
    source.write_bytes(make_epub().getvalue())
    initial = book_importer.import_book(source, dic=object(), annotator=lambda *args, **kw: None,
                                        language="en", log=lambda _: None)["book"]
    old_article = reading.load_article(initial["chapters"][0]["articleId"])
    counter = []

    def fail_second(cues, dic, lang):
        counter.append(1)
        if len(counter) == 2:
            raise RuntimeError("interrupted")

    with pytest.raises(RuntimeError, match="interrupted"):
        book_importer.import_book(source, overwrite=True, dic=object(), annotator=fail_second,
                                  language="en", log=lambda _: None)
    assert book_importer.load_manifest(initial["id"])["revision"] == initial["revision"]
    assert reading.load_article(old_article["id"]) == old_article


def test_chapter_range():
    assert book_enricher.chapter_indices(None, 20) == [1, 2, 3]
    assert book_enricher.chapter_indices("1-3,5", 5) == [1, 2, 3, 5]
    assert book_enricher.chapter_indices("all", 2) == [1, 2]
    for value in ("0", "3-1", "4", "1,", "1-999999999999"):
        with pytest.raises(ValueError):
            book_enricher.chapter_indices(value, 3)


def test_parse_epub_extended_metadata():
    import io
    import zipfile
    from xml.sax.saxutils import escape

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
    <dc:title>Les Miserables</dc:title>
    <dc:creator>Victor Hugo</dc:creator>
    <dc:language>en-US</dc:language>
    <dc:publisher>Penguin Classics</dc:publisher>
    <dc:date>1982-01-01</dc:date>
    <dc:identifier id="uid" opf:scheme="ISBN">978-0-14-044430-8</dc:identifier>
    <dc:contributor opf:role="trl">Norman Denny</dc:contributor>
    <dc:subject>Fiction</dc:subject>
  </metadata>
  <manifest><item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>
  <spine><itemref idref="c1"/></spine>
</package>""")
        zf.writestr("OEBPS/c1.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body><h1>Chapter 1</h1><p>First sentence here.</p></body></html>')

    parsed = epub_parser.parse_epub(buf)
    assert parsed["publisher"] == "Penguin Classics"
    assert parsed["edition_date"] == "1982-01-01"
    assert parsed["isbn"] == "9780140444308"
    assert parsed["translator"] == "Norman Denny"
    assert parsed["subjects"] == ["Fiction"]

    minimal = epub_parser.parse_epub(make_epub())
    assert minimal["publisher"] == ""
    assert minimal["isbn"] == ""
    assert minimal["translator"] == ""


def test_holes_like_frontmatter_toc_and_backmatter_classification():
    buf = io.BytesIO()
    files = [
        ("praise", "<html><body><p>Praise for Holes. An unforgettable story.</p><p>Critics loved it.</p></body></html>"),
        ("title", "<html><body><h1>Holes</h1><p>Louis Sachar</p></body></html>"),
        ("copyright", "<html><body><p>Copyright © 1998 by Louis Sachar. All rights reserved. ISBN 978-0-374-33265-5.</p></body></html>"),
        ("dedication", "<html><body><p>Dedicated to Carla and Sherre.</p></body></html>"),
        ("contents", '<html><body><p>Contents</p><p>'
                     '<a href="c1.xhtml">Chapter 1</a> '
                     '<a href="c2.xhtml">Chapter 2</a> '
                     '<a href="c3.xhtml">Chapter 3</a> '
                     '<a href="c4.xhtml">Chapter 4</a> '
                     '<a href="about.xhtml">About the Author</a></p></body></html>'),
        ("c1", "<html><body><p>Chapter 1</p><p>There is no lake at Camp Green Lake.</p></body></html>"),
        ("c2", "<html><body><p>Chapter 2</p><p>The reader is probably asking why.</p></body></html>"),
        ("c3", "<html><body><p>Chapter 3</p><p>Stanley Yelnats was given a choice.</p></body></html>"),
        ("c4", "<html><body><p>Chapter 4</p><p>Stanley felt somewhat dazed after the bus.</p></body></html>"),
        ("about", "<html><body><h1>About the Author</h1><p>Louis Sachar lives in Austin, Texas.</p></body></html>"),
    ]
    manifest = "".join(f'<item id="{n}" href="{n}.xhtml" media-type="application/xhtml+xml"/>' for n, _ in files)
    spine = "".join(f'<itemref idref="{n}"/>' for n, _ in files)
    opf = (f'<package xmlns="http://www.idpf.org/opf" version="2.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Holes</dc:title><dc:language>en</dc:language></metadata>'
           f'<manifest>{manifest}</manifest><spine>{spine}</spine></package>')
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", opf)
        for n, html in files:
            zf.writestr(f"OEBPS/{n}.xhtml", html)
    buf.seek(0)

    parsed = epub_parser.parse_epub(buf)
    chapters = parsed["chapters"]
    by_href = {ch["href_path"]: ch for ch in chapters}

    assert by_href["OEBPS/contents.xhtml"]["section"] == "hidden"
    for name in ("praise", "title", "copyright", "dedication"):
        ch = by_href[f"OEBPS/{name}.xhtml"]
        assert ch["section"] == "frontmatter"
        assert not ch["title"].startswith("Chapter ")
        assert ch["body_index"] is None

    body = [ch for ch in chapters if ch["section"] == "body"]
    assert [ch["title"] for ch in body] == ["Chapter 1", "Chapter 2", "Chapter 3", "Chapter 4"]
    assert [ch["body_index"] for ch in body] == [1, 2, 3, 4]
    assert parsed["body_start_chapter"] == chapters.index(body[0]) + 1
    assert by_href["OEBPS/about.xhtml"]["section"] == "backmatter"
    assert by_href["OEBPS/about.xhtml"]["body_index"] is None


def test_epub3_landmarks_and_page_list():
    buf = io.BytesIO()
    nav = '''<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><body>
    <nav epub:type="toc"><ol>
      <li><a href="intro.xhtml">Opening Note</a></li>
      <li><a href="part1.xhtml">The Beginning</a></li>
      <li><a href="part2.xhtml">The Middle</a></li>
    </ol></nav>
    <nav epub:type="landmarks"><ol>
      <li><a epub:type="frontmatter" href="intro.xhtml">Intro</a></li>
      <li><a epub:type="bodymatter" href="part1.xhtml">Start Reading</a></li>
    </ol></nav>
    <nav epub:type="page-list"><ol>
      <li><a href="part1.xhtml#p5">5</a></li>
      <li><a href="part1.xhtml#p11">11</a></li>
      <li><a href="part2.xhtml#p12">12</a></li>
    </ol></nav>
    </body></html>'''
    opf = '''<package xmlns="http://www.idpf.org/opf" version="3.0">
    <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Landmarks Book</dc:title><dc:language>en</dc:language></metadata>
    <manifest>
      <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
      <item id="intro" href="intro.xhtml" media-type="application/xhtml+xml"/>
      <item id="part1" href="part1.xhtml" media-type="application/xhtml+xml"/>
      <item id="part2" href="part2.xhtml" media-type="application/xhtml+xml"/>
    </manifest>
    <spine><itemref idref="intro"/><itemref idref="part1"/><itemref idref="part2"/></spine>
    </package>'''
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", opf)
        zf.writestr("OEBPS/nav.xhtml", nav)
        zf.writestr("OEBPS/intro.xhtml", "<html><body><p>Welcome to the edition.</p></body></html>")
        zf.writestr("OEBPS/part1.xhtml", '<html><body><p id="p5">First body paragraph.</p><p id="p11">Later paragraph.</p></body></html>')
        zf.writestr("OEBPS/part2.xhtml", '<html><body><p id="p12">Second part opens.</p></body></html>')
    buf.seek(0)

    parsed = epub_parser.parse_epub(buf)
    intro, part1, part2 = parsed["chapters"]
    assert intro["section"] == "frontmatter"
    assert part1["section"] == "body"
    assert part1["body_index"] == 1
    assert (part1["epub_page_start"], part1["epub_page_end"]) == ("5", "11")
    assert (part1["page_start"], part1["page_end"], part1["page_source"]) == ("5", "11", "epub")
    assert part2["section"] == "body"
    assert (part2["page_start"], part2["page_source"]) == ("12", "epub")


def test_unnumbered_essay_collection_fallback():
    buf = io.BytesIO()
    essays = [
        ("copy", "<p>Copyright © 2020. All rights reserved. ISBN 123456.</p>"),
        ("e1", "<h1>On Walking</h1><p>Walking clears the mind over long quiet mornings.</p>"),
        ("e2", "<h1>On Rain</h1><p>Rain drums steadily across tin roofs in autumn.</p>"),
        ("e3", "<h1>On Tea</h1><p>Steeping green leaves requires patience and warm water.</p>"),
    ]
    manifest = "".join(f'<item id="{n}" href="{n}.xhtml" media-type="application/xhtml+xml"/>' for n, _ in essays)
    spine = "".join(f'<itemref idref="{n}"/>' for n, _ in essays)
    opf = (f'<package xmlns="http://www.idpf.org/opf" version="2.0">'
           f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Essays</dc:title><dc:language>en</dc:language></metadata>'
           f'<manifest>{manifest}</manifest><spine>{spine}</spine></package>')
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", opf)
        for n, html in essays:
            zf.writestr(f"OEBPS/{n}.xhtml", f"<html><body>{html}</body></html>")
    buf.seek(0)

    parsed = epub_parser.parse_epub(buf)
    assert parsed["chapters"][0]["section"] == "frontmatter"
    body = [ch for ch in parsed["chapters"] if ch["section"] == "body"]
    assert [ch["title"] for ch in body] == ["On Walking", "On Rain", "On Tea"]
    assert [ch["body_index"] for ch in body] == [1, 2, 3]


def test_html_contents_page_with_chapter_headings_stays_single_hidden():
    buf = io.BytesIO()
    contents_links = "".join(f'<li><a href="c{i}.xhtml">Chapter {i}</a></li>' for i in range(1, 7))
    contents_html = (
        "<html><body><h1>Contents</h1>"
        "<h2>Chapter 1: Dawn</h2><h2>Chapter 2: Noon</h2>"
        f"<ol>{contents_links}</ol></body></html>"
    )
    items = ['<item id="tocpage" href="contents.xhtml" media-type="application/xhtml+xml"/>']
    spine = ['<itemref idref="tocpage"/>']
    for i in range(1, 3):
        items.append(f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="c{i}"/>')
    opf = (
        '<package xmlns="http://www.idpf.org/opf" version="2.0">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Book</dc:title><dc:language>en</dc:language></metadata>'
        f'<manifest>{"".join(items)}</manifest><spine>{"".join(spine)}</spine></package>'
    )
    with zipfile.ZipFile(output := buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", opf)
        zf.writestr("OEBPS/contents.xhtml", contents_html)
        zf.writestr("OEBPS/c1.xhtml", "<html><body><h1>Chapter 1: Dawn</h1><p>Morning light arrives early.</p></body></html>")
        zf.writestr("OEBPS/c2.xhtml", "<html><body><h1>Chapter 2: Noon</h1><p>The sun climbs high overhead.</p></body></html>")
    output.seek(0)

    parsed = epub_parser.parse_epub(output)
    assert len(parsed["chapters"]) == 3
    toc_ch, ch1, ch2 = parsed["chapters"]
    assert toc_ch["is_toc_like"] is True
    assert toc_ch["section"] == "hidden"
    assert ch1["section"] == "body" and ch1["body_index"] == 1
    assert ch2["section"] == "body" and ch2["body_index"] == 2


def test_body_numeral_regex_ignores_i_remember_and_decimals():
    assert not epub_parser.BODY_ONE_PAIR_RE.match("I Remember")
    assert not epub_parser.BODY_ONE_PAIR_RE.match("1.5 Percent")
    assert not epub_parser.BODY_TWO_PAIR_RE.match("2.0 Edition")
    assert epub_parser.BODY_ONE_PAIR_RE.match("I")
    assert epub_parser.BODY_ONE_PAIR_RE.match("I. Prologue End")
    assert epub_parser.BODY_ONE_PAIR_RE.match("1. Beginning")
    assert epub_parser.BODY_TWO_PAIR_RE.match("II. Continuation")


def test_frontmatter_roman_page_list_persisted_on_import(tmp_path, monkeypatch):
    monkeypatch.setattr(reading, "ARTICLES_DIR", tmp_path / "articles")
    buf = io.BytesIO()
    nav = '''<html xmlns:epub="http://www.idpf.org/ops"><body>
    <nav epub:type="toc"><ol>
      <li><a href="preface.xhtml">Preface</a></li>
      <li><a href="ch1.xhtml">Chapter 1</a></li>
    </ol></nav>
    <nav epub:type="page-list"><ol>
      <li><a href="preface.xhtml#piv">iv</a></li>
      <li><a href="preface.xhtml#pv">v</a></li>
      <li><a href="ch1.xhtml#p1">1</a></li>
    </ol></nav>
    </body></html>'''
    opf = '''<package xmlns="http://www.idpf.org/opf" version="3.0">
    <metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Roman Pages</dc:title><dc:language>en</dc:language></metadata>
    <manifest>
      <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
      <item id="preface" href="preface.xhtml" media-type="application/xhtml+xml"/>
      <item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
    </manifest>
    <spine><itemref idref="preface"/><itemref idref="ch1"/></spine>
    </package>'''
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("META-INF/container.xml", '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/></rootfiles></container>')
        zf.writestr("OEBPS/content.opf", opf)
        zf.writestr("OEBPS/nav.xhtml", nav)
        zf.writestr("OEBPS/preface.xhtml", '<html><body><p id="piv">Intro paragraph.</p><p id="pv">Closing preface.</p></body></html>')
        zf.writestr("OEBPS/ch1.xhtml", '<html><body><p id="p1">First real chapter begins here.</p></body></html>')
    buf.seek(0)
    epub_path = tmp_path / "roman.epub"
    epub_path.write_bytes(buf.getvalue())

    result = book_importer.import_book(epub_path, filename="roman.epub")
    manifest = book_importer.load_manifest(result["book"]["id"])
    preface, ch1 = manifest["chapters"]
    assert preface["section"] == "frontmatter"
    assert (preface["pageStart"], preface["pageEnd"], preface["pageSource"]) == ("iv", "v", "epub")
    assert ch1["section"] == "body"
    assert (ch1["pageStart"], ch1["pageSource"]) == ("1", "epub")
