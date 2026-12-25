"""Configuration and path settings for the Horizon backend."""

from __future__ import annotations

import os
from pathlib import Path
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(REPO_ROOT / ".env")

DATA_DIR = BACKEND_DIR / "data"
DB_PATH = Path(os.getenv("HORIZON_DB_PATH", str(DATA_DIR / "horizon.db")))
_DEFAULT_XML = (
    REPO_ROOT / "shree_ganesh_polymers_tally.xml"
    if (REPO_ROOT / "shree_ganesh_polymers_tally.xml").exists()
    else DATA_DIR / "shree_ganesh_polymers_tally.xml"
)
XML_PATH = Path(os.getenv("HORIZON_XML_PATH", str(_DEFAULT_XML)))
UPLOADED_XML_PATH = DATA_DIR / "uploaded_tally.xml"
AUDIT_SUMMARY_PATH = DATA_DIR / "audit_summary.json"

_DEPRECATED_MODEL_ALIASES = {
    "nvidia/nemotron-3-super-120b-a12b": "nvidia/nemotron-3.5-lightning-30b-a3b",
    "meta/llama-3.3-70b-instruct": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "openai/gpt-oss-120b": "qwen/qwen3.8-27b",
}


def _resolve_model(env_val: str, default_val: str) -> str:
    chosen = (env_val or default_val).strip()
    return _DEPRECATED_MODEL_ALIASES.get(chosen, chosen)


NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "").strip()
NIM_BASE_URL = os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1").strip()
NIM_MODEL = _resolve_model(os.getenv("NIM_MODEL", ""), "nvidia/nemotron-3.5-lightning-30b-a3b")
NIM_FALLBACK_MODEL = _resolve_model(
    os.getenv("NIM_FALLBACK_MODEL", ""), "nvidia/nemotron-3.5-super-vl-120b-a12b"
)

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip()
GROQ_LLM_MODEL = _resolve_model(os.getenv("GROQ_LLM_MODEL", ""), "qwen/qwen3.8-27b")
STT_PROVIDER = os.getenv("STT_PROVIDER", "auto").strip().lower()
NIM_ASR_FUNCTION_ID = os.getenv("NIM_ASR_FUNCTION_ID", "d8dd4e9b-fbf5-4fb0-9dba-8cf436c8d965").strip()

SARVAM_API_KEY = os.getenv("SARVAM_API_KEY", "").strip()
SARVAM_STT_MODEL = os.getenv("SARVAM_STT_MODEL", "saaras:v3").strip()

_raw_origins = os.getenv("ALLOWED_ORIGINS", os.getenv("CORS_ORIGINS", "*")).strip()
ALLOWED_ORIGINS = [o.strip() for o in _raw_origins.split(",") if o.strip()] or ["*"]
