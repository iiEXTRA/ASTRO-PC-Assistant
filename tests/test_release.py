"""Downloads, updates, speech files, saved settings: what a fresh install depends on."""
import hashlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from astro_ai.core import download, updater
from astro_ai.core.storage import Storage

REPO = "someone/astro"
SHA = "a" * 64


def _release(tag="v1.2.0", name="ASTRO-AI-Setup-1.2.0.exe", digest="sha256:" + SHA, repo=REPO, **kw):
    return {"tag_name": tag, "assets": [{"name": name, "digest": digest, "size": 5,
            "browser_download_url": f"https://github.com/{repo}/releases/download/{tag}/{name}"}], **kw}


def test_only_a_newer_checked_installer_from_the_project_is_offered():
    up = updater.pick_update(_release(), REPO, "1.1.9")
    assert up.version == "1.2.0" and up.sha256 == SHA
    assert updater.pick_update(_release(), REPO, "1.2.0") is None
    assert updater.pick_update(_release(tag="v1.10.0", name="ASTRO-AI-Setup-1.10.0.exe"), REPO, "1.9.0")   # not text order
    assert updater.pick_update(_release(digest=None), REPO, "1.0.0") is None
    assert updater.pick_update(_release(name="other.exe"), REPO, "1.0.0") is None
    assert updater.pick_update(_release(repo="evil/x"), REPO, "1.0.0") is None
    assert updater.pick_update(_release(prerelease=True), REPO, "1.0.0") is None


def test_changed_installer_is_not_started(tmp_path, monkeypatch):
    exe = tmp_path / "a.exe"
    exe.write_bytes(b"changed")
    started = []
    monkeypatch.setattr(updater.subprocess, "Popen", lambda *a, **k: started.append(a))
    updater.run_installer(exe, SHA)
    assert not started
    updater.run_installer(exe, hashlib.sha256(b"changed").hexdigest())
    assert len(started) == 1


DATA = bytes(range(256)) * 400


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        start = int(self.headers.get("Range", "bytes=0-")[6:-1])
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(DATA) - start))
        self.end_headers()
        self.wfile.write(DATA[start:])

    def log_message(self, *a):
        pass


@pytest.fixture
def url(monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import httpx
    real = httpx.stream
    monkeypatch.setattr(httpx, "stream", lambda m, u, **k: real(m, u.replace("https://test", f"http://127.0.0.1:{srv.server_port}"), **k))
    yield "https://test/file"
    srv.shutdown()


def test_download_resumes_and_checks(url, tmp_path):
    dest = tmp_path / "f.bin"
    (tmp_path / "f.bin.part").write_bytes(DATA[:1000])      # an earlier try stopped here
    seen = []
    download.fetch(url, dest, hashlib.sha256(DATA).hexdigest(), seen.append)
    assert dest.read_bytes() == DATA and seen[-1] == len(DATA)


def test_wrong_file_is_never_kept(url, tmp_path):
    dest = tmp_path / "f.bin"
    with pytest.raises(download.DownloadError):
        download.fetch(url, dest, SHA, tries=2)
    assert not dest.exists() and not (tmp_path / "f.bin.part").exists()
    with pytest.raises(download.DownloadError):
        download.fetch("http://insecure/x", dest, SHA)


def test_speech_model_choice():
    from astro_ai.voice.stt import best_spoken, pick_model
    assert pick_model("auto", True) == "large-v3-turbo" and pick_model("auto", False) == "small"
    assert pick_model("medium", True) == "medium"
    assert best_spoken([("tr", 0.6), ("ar", 0.3), ("en", 0.1)]) == "ar"
    assert best_spoken([("en", 0.9), ("ar", 0.05)]) == "en" and best_spoken([("en", 0.5), ("ar", 0.4)]) == "ar"


def test_phantom_sentences_are_dropped():
    from astro_ai.voice.stt import is_noise
    assert is_noise(" اشتركوا في القناة.") and is_noise("شكراً للمشاهدة.") and is_noise("Thanks for watching!")
    assert not is_noise("شغل موسيقى هادية") and not is_noise("افتح القناة")


def test_plain_letter_f_is_not_a_shortcut():
    from astro_ai.voice.hotkey import HotkeyError, parse_combo
    with pytest.raises(HotkeyError):
        parse_combo("f")
    parse_combo("F9")


def test_youtube_first_result():
    from astro_ai.system.web import parse_youtube_results
    html = '{"videoRenderer":{"videoId":"abcdefghijk","x":1,"title":{"runs":[{"text":"A \\"song\\" \\u0026 more"}]}}}'
    assert parse_youtube_results(html) == ('A "song" & more', "https://www.youtube.com/watch?v=abcdefghijk")
    assert parse_youtube_results("<html>consent</html>") is None


def test_settings_survive_a_restart(tmp_path):
    s = Storage(tmp_path / "a.db")
    s.set("rgb.themes", {"x": {"ar": "س"}})
    s.get("rgb.themes")["x"]["ar"] = "changed"      # a caller's copy, not the stored value
    assert s.get("rgb.themes") == {"x": {"ar": "س"}} and s.has("rgb.themes") and not s.has("rgb.state")
    s.close()
    s = Storage(tmp_path / "a.db")
    assert s.get("rgb.themes") == {"x": {"ar": "س"}}
    s.close()
