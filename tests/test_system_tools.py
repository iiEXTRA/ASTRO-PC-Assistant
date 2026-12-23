

def test_streaming_is_seen_by_the_stop_streaming_button(monkeypatch):
    """While streaming Discord hides "Share Your Screen"; the "Stop Streaming" button tells."""
    from astro_ai.system import discord as d
    monkeypatch.setattr(d, "_ct", lambda: type("CT", (), {"ButtonControl": 1})())
    monkeypatch.setattr(d, "_share_button", lambda win: None)
    monkeypatch.setattr(d, "_first", lambda win, ctype=None, names=None, timeout=0.0: "stop-btn")
    assert d._sharing(object()) is True
    monkeypatch.setattr(d, "_first", lambda win, ctype=None, names=None, timeout=0.0: None)
    assert d._sharing(object()) is False
