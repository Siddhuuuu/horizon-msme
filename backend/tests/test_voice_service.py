"""Tests for pluggable Voice STT router (Groq Whisper, NIM Parakeet fallback, browser zero-key fallback)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app import config, voice_service
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_voice.db"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(config, "NVIDIA_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(config, "SARVAM_API_KEY", "")
    import app.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        yield c


def test_zero_key_returns_browser_stt_fallback(client: TestClient):
    resp = client.post(
        "/api/voice/transcribe",
        files={"file": ("voice.webm", b"fake-audio-bytes", "audio/webm")},
        data={"language_hint": "mr"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["fallback_to_browser_stt"] is True
    assert data["provider_used"] == "browser"
    assert data["detected_language"] == "mr"


def test_groq_stt_and_ask_owner_pipeline(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_test_dummy")

    mock_groq = AsyncMock(
        return_value={
            "transcript": "माझा 45 lakh machine loan चा EMI किती येईल?",
            "detected_language": "mr",
            "provider_used": "groq",
        }
    )
    monkeypatch.setattr(voice_service, "transcribe_with_groq", mock_groq)

    resp = client.post(
        "/api/voice/ask-owner",
        files={"file": ("question.webm", b"fake-webm", "audio/webm")},
        data={"language_hint": "auto"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["stt_provider"] == "groq"
    assert data["detected_language"] == "mr"
    assert "45" in data["transcript"]
    assert data["ai_response"] is not None
    assert "हप्ता" in data["ai_response"]["answer_markdown"] or "EMI" in data["ai_response"]["answer_markdown"]


def test_nim_parakeet_webm_automatically_falls_back_to_groq(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(config, "NVIDIA_API_KEY", "nvapi-test-dummy")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_test_dummy")

    mock_groq = AsyncMock(
        return_value={
            "transcript": "Who owes me money first?",
            "detected_language": "en",
            "provider_used": "groq",
        }
    )
    monkeypatch.setattr(voice_service, "transcribe_with_groq", mock_groq)

    resp = client.post(
        "/api/voice/transcribe",
        files={"file": ("clip.webm", b"webm-bytes", "audio/webm")},
        data={"language_hint": "en", "provider": "nim_parakeet"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider_used"] == "groq"
    assert data["fallback_from"] == "nim_parakeet"
    assert data["transcript"] == "Who owes me money first?"
