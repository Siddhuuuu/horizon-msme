"""Pluggable Multilingual Voice STT Router.

Primary: Groq whisper-large-v3-turbo (accepts browser .webm directly, excels at
Marathi + Hindi + English financial code-mixing).
Optional Enterprise Adapter: NVIDIA NIM Riva Parakeet gRPC (lazy import).
Optional Indic Adapter: Sarvam AI Saaras STT.
Zero-Key Graceful Degradation: instructs frontend to use Chrome Web Speech API.
"""

from __future__ import annotations

import time
from typing import Any

import httpx

from app import config

DOMAIN_STT_PROMPT = (
    "Shree Ganesh Polymers, Chakan, Pune, lakh, EMI, Ashoka Auto Components, "
    "Deccan Engineering, Meridian Packaging, Sunrise Agro, Kaveri Pumps, "
    "Bharat Rail Fabrication, Sahyadri Co-op Bank, Tally, GST."
)


def normalize_lang(raw_lang: str | None, hint: str = "auto") -> str:
    if hint in ("mr", "hi", "en"):
        return hint
    if not raw_lang:
        return "en"
    v = raw_lang.strip().lower()
    if v.startswith("mr") or "marathi" in v:
        return "mr"
    if v.startswith("hi") or "hindi" in v:
        return "hi"
    return "en"


async def transcribe_with_groq(
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    language_hint: str = "auto",
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {config.GROQ_API_KEY}"}
    data: dict[str, str] = {
        "model": "whisper-large-v3-turbo",
        "response_format": "verbose_json",
        "prompt": DOMAIN_STT_PROMPT,
    }
    if language_hint in ("mr", "hi", "en"):
        data["language"] = language_hint

    files = {"file": (filename or "recording.webm", audio_bytes, content_type or "audio/webm")}
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            f"{config.GROQ_BASE_URL}/audio/transcriptions",
            headers=headers,
            data=data,
            files=files,
        )
        resp.raise_for_status()
        payload = resp.json()

    return {
        "transcript": (payload.get("text") or "").strip(),
        "detected_language": normalize_lang(payload.get("language"), language_hint),
        "provider_used": "groq",
    }


async def transcribe_with_sarvam(
    audio_bytes: bytes,
    filename: str,
    content_type: str,
    language_hint: str = "auto",
) -> dict[str, Any]:
    lang_map = {"mr": "mr-IN", "hi": "hi-IN", "en": "en-IN", "auto": "unknown"}
    headers = {"api-subscription-key": config.SARVAM_API_KEY}
    data = {
        "model": config.SARVAM_STT_MODEL,
        "language_code": lang_map.get(language_hint, "unknown"),
    }
    files = {"file": (filename or "recording.webm", audio_bytes, content_type or "audio/webm")}
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "https://api.sarvam.ai/speech-to-text",
            headers=headers,
            data=data,
            files=files,
        )
        resp.raise_for_status()
        payload = resp.json()

    return {
        "transcript": (payload.get("transcript") or "").strip(),
        "detected_language": normalize_lang(payload.get("language_code"), language_hint),
        "provider_used": "sarvam",
    }


def _transcribe_nim_parakeet_sync(
    audio_bytes: bytes, filename: str, language_hint: str
) -> dict[str, Any]:
    """Optional NVIDIA NIM Riva Parakeet gRPC adapter (lazy import)."""
    ext = (filename or "").lower().rsplit(".", 1)[-1]
    if ext not in ("wav", "ogg", "opus"):
        raise ValueError(f"NIM Parakeet requires WAV/OGG/OPUS audio, got .{ext or 'unknown'}")
    import riva.client  # type: ignore  # lazy optional import

    auth = riva.client.Auth(
        ssl_cert=None,
        use_ssl=True,
        uri="grpc.nvcf.nvidia.com:443",
        metadata_args=[
            ["function-id", config.NIM_ASR_FUNCTION_ID],
            ["authorization", f"Bearer {config.NVIDIA_API_KEY}"],
        ],
    )
    asr_service = riva.client.ASRService(auth)
    lang_code = {"hi": "hi-IN", "en": "en-US", "mr": "hi-IN"}.get(language_hint, "en-US")
    cfg = riva.client.RecognitionConfig(
        language_code=lang_code,
        max_alternatives=1,
        enable_automatic_punctuation=True,
    )
    resp = asr_service.offline_recognize(audio_bytes, cfg)
    transcript = " ".join(r.alternatives[0].transcript for r in resp.results if r.alternatives).strip()
    return {
        "transcript": transcript,
        "detected_language": normalize_lang(language_hint, language_hint),
        "provider_used": "nim_parakeet",
    }


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    content_type: str = "audio/webm",
    language_hint: str = "auto",
    provider: str = "auto",
) -> dict[str, Any]:
    """Route audio transcription cleanly across configured free-tier STT providers."""
    t0 = time.perf_counter()
    chosen = (provider or config.STT_PROVIDER or "auto").lower()
    fallback_from: str | None = None

    if chosen == "nim_parakeet" and config.NVIDIA_API_KEY:
        try:
            res = _transcribe_nim_parakeet_sync(audio_bytes, filename, language_hint)
            res["latency_ms"] = int((time.perf_counter() - t0) * 1000)
            res["fallback_to_browser_stt"] = False
            res["fallback_from"] = None
            return res
        except Exception:
            fallback_from = "nim_parakeet"

    if chosen in ("sarvam", "auto") and config.SARVAM_API_KEY:
        try:
            res = await transcribe_with_sarvam(audio_bytes, filename, content_type, language_hint)
            res["latency_ms"] = int((time.perf_counter() - t0) * 1000)
            res["fallback_to_browser_stt"] = False
            res["fallback_from"] = fallback_from
            return res
        except Exception:
            fallback_from = fallback_from or "sarvam"

    if config.GROQ_API_KEY:
        try:
            res = await transcribe_with_groq(audio_bytes, filename, content_type, language_hint)
            res["latency_ms"] = int((time.perf_counter() - t0) * 1000)
            res["fallback_to_browser_stt"] = False
            res["fallback_from"] = fallback_from
            return res
        except Exception:
            fallback_from = fallback_from or "groq"

    return {
        "transcript": "",
        "detected_language": normalize_lang(None, language_hint),
        "provider_used": "browser",
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "fallback_to_browser_stt": True,
        "fallback_from": fallback_from,
    }
