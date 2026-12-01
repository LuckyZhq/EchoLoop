import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest


MODULE = Path(__file__).resolve().parents[1] / "src/echoloop/static/js/shared/connected_speech.js"
CHROME = next((path for path in (
    shutil.which("google-chrome"),
    shutil.which("chromium"),
    shutil.which("chromium-browser"),
    str(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe"),
    str(Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe"),
) if path and Path(path).is_file()), None)


HTML = '''<!doctype html><meta charset="utf-8">
<output id="result">WAITING</output>
<script type="module">
import { renderConnectedSpeechLine } from "/connected_speech.js";
const output = document.querySelector("#result");
const check = (condition, message) => { if (!condition) throw new Error(message); };
try {
  const text = '😀“get,” next!';
  const tokens = [
    {idx: 0, text: '😀“get,”', word: 'get', char_start: 0, char_end: 7,
      leading_punct: '😀“', trailing_punct: ',”', text_highlights: [{tag: 'unreleased', start: 2, end: 3}],
      phenomena: ['unreleased'], surface_phones: []},
    {idx: 1, text: 'next!', word: 'next', char_start: 8, char_end: 13,
      leading_punct: '', trailing_punct: '!', surface_phones: []},
  ];
  const markedHtml = `<span class="w is-learning" data-w="get" data-k="0"><mark class="user-hl" data-hl-id="hl">😀“<mark class="word" data-key="w:get">get</mark>,”</mark></span> <span class="w" data-w="next" data-k="1">next!</span>`;
  window.fetch = async () => new Response('{}', {headers: {'Content-Type': 'application/json'}});
  const line = renderConnectedSpeechLine({tokens, links: []}, {text}, {markedHtml, charOffset: 10, keyboardLookup: true});
  document.body.append(line);
  const [first, second] = line.querySelectorAll('.cs-word');
  check(first.textContent === '😀“get,”' && second.textContent === 'next!', 'original token text');
  check(!first.classList.contains('w') && !first.hasAttribute('data-w'), 'outer token is not a lookup target');
  check(first.dataset.s === '13' && first.dataset.k === '0', 'outer token starts at word after emoji and quote');
  const [leading, lookup, blue, trailing] = first.children;
  check(leading.textContent === '😀“' && trailing.textContent === ',”', 'leading and trailing punctuation');
  check(!leading.matches('.w') && !leading.querySelector('.w') && !trailing.matches('.w') && !trailing.querySelector('.w'), 'punctuation is not a lookup target');
  check(lookup.matches('.w[data-w="get"]') && lookup.textContent === 'ge' && lookup.dataset.s === '13', 'word lookup begins after punctuation');
  check(!lookup.querySelector('.w'), 'word lookup wrappers are not nested');
  check(blue.matches('.cs-unreleased[role="button"]') && blue.textContent === 't' && blue.dataset.s === '15', 'blue stop has its own word offset');
  check(!blue.closest('.w') && !blue.querySelector('.w'), 'blue stop is independent of lookup targets');
  check([...first.querySelectorAll('mark.user-hl')].map(mark => mark.textContent).join('') === '😀“get,”', 'user highlight survives all slices');
  check([...first.querySelectorAll('mark[data-key="w:get"]')].map(mark => mark.textContent).join('') === 'get', 'vocabulary mark survives word slices');
  const next = second.querySelector('.w[data-w="next"]');
  check(next?.textContent === 'next' && next.dataset.s === '19' && next.dataset.k === '1', 'subsequent word offset and karaoke index');
  check(second.lastElementChild.textContent === '!' && !second.lastElementChild.matches('.w'), 'trailing punctuation excluded from lookup');
  check(lookup.tabIndex === 0 && blue.tabIndex === 0, 'lookup and blue stop remain keyboard focusable');
  let lookupTarget = null;
  line.addEventListener('click', event => { lookupTarget = event.target; });
  lookup.focus();
  check(document.activeElement === lookup, 'lookup receives focus');
  lookup.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true}));
  check(lookupTarget?.matches('mark[data-key="w:get"]'), 'keyboard lookup preserves vocabulary mark');
  lookupTarget = null;
  blue.focus();
  blue.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true}));
  await new Promise(resolve => setTimeout(resolve, 30));
  const popover = document.querySelector('.cs-popover[role="dialog"]');
  check(popover && blue.getAttribute('aria-expanded') === 'true' && document.activeElement === popover, 'blue stop opens and focuses explanation');
  check(!lookupTarget, 'blue stop does not trigger lookup');
  document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true, cancelable: true}));
  check(!document.querySelector('.cs-popover') && blue.getAttribute('aria-expanded') === 'false' && document.activeElement === blue, 'Escape returns focus to blue stop');
  output.textContent = 'PASS';
} catch (error) {
  output.textContent = 'FAIL: ' + error.message;
}
</script>
'''


@pytest.mark.skipif(not CHROME, reason="Chrome or Edge is not installed")
def test_connected_speech_preserves_word_offsets_and_interactions(tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/connected_speech.js":
                body, content_type = MODULE.read_bytes(), "application/javascript"
            else:
                body, content_type = HTML.encode("utf-8"), "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        result = subprocess.run([
            CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--disable-dev-shm-usage",
            f"--user-data-dir={tmp_path / 'profile'}", "--virtual-time-budget=6000", "--dump-dom",
            f"http://127.0.0.1:{httpd.server_port}/",
        ], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, check=True)
    finally:
        httpd.shutdown()
        thread.join()
        httpd.server_close()
    match = re.search(r'<output id="result">([^<]+)</output>', result.stdout)
    assert match and match.group(1) == "PASS", match.group(1) if match else result.stderr
