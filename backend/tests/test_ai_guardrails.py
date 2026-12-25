"""Tests for AI Copilot scope-gating guardrails, tool authorization, and bilingual grounding."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import ai_copilot, config
from app.consent import ConsentStore
from app.db import get_connection
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_ai.db"
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(config, "NVIDIA_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    import app.db as db_mod
    monkeypatch.setattr(db_mod, "DB_PATH", db_file)
    with TestClient(app) as c:
        c.post("/api/demo/reset")
        yield c


def test_tool_layer_blocks_locked_scope_for_lender(tmp_path: Path):
    db_file = tmp_path / "tool_gate.db"
    conn = get_connection(db_file)
    try:
        from app import parser

        parser.ingest_tally_xml(conn, force=True)
        consent = ConsentStore(conn)
        consent.reset_demo()

        res_conc = ai_copilot.execute_scope_gated_tool(
            "get_customer_concentration", {}, "lender", conn, consent
        )
        res_ar = ai_copilot.execute_scope_gated_tool(
            "get_receivables_aging", {}, "lender", conn, consent
        )

        assert res_conc == {
            "status": "ACCESS_DENIED",
            "scope_id": "customer_concentration",
            "message": "Owner has not shared this data yet.",
        }
        assert res_ar == {
            "status": "ACCESS_DENIED",
            "scope_id": "receivables_aging",
            "message": "Owner has not shared this data yet.",
        }

        # Unlocking immediately lets the exact same tool succeed
        consent.set_scope("receivables_aging", True)
        res_ar_unlocked = ai_copilot.execute_scope_gated_tool(
            "get_receivables_aging", {}, "lender", conn, consent
        )
        assert "total_open_receivables" in res_ar_unlocked
        assert res_ar_unlocked["total_open_receivables"] > 10000000
    finally:
        conn.close()


def test_lender_chat_blocks_and_suggests_request_then_unlocks(client: TestClient):
    q = "How dependent is it on its top 3 customers? Are any of them paying late?"
    r1 = client.post("/api/ai/chat", json={"role": "lender", "message": q}).json()
    assert set(r1["locked_scopes_triggered"]) == {"customer_concentration", "receivables_aging"}
    assert r1["recommended_action"]["type"] == "request_scope"
    blob1 = json.dumps(r1)
    assert "Sunrise Agro" not in blob1
    assert "Ashoka Auto" not in blob1

    # Owner unlocks both
    client.patch("/api/consent/scopes/customer_concentration", json={"shared": True})
    client.patch("/api/consent/scopes/receivables_aging", json={"shared": True})

    r2 = client.post("/api/ai/chat", json={"role": "lender", "message": q}).json()
    assert r2["locked_scopes_triggered"] == []
    assert "47.9" in r2["answer_markdown"]
    assert "Sunrise Agro" in r2["answer_markdown"]
    assert len(r2["citations"]) > 0


def test_owner_trilingual_and_lender_brief_questions(client: TestClient):
    owner_questions = [
        ("en", "Who owes me money, and who should I call first?"),
        ("hi", "क्या मैं ₹45 लाख का मशीन लोन ले सकता हूँ? मासिक किस्त क्या होगी?"),
        ("mr", "जून आणि जुलैमध्ये विक्री का कमी झाली? बँकेला काय सांगू?"),
        ("en", "What should I share with the lender, and what does it say about me?"),
    ]
    for lang, msg in owner_questions:
        res = client.post(
            "/api/ai/chat", json={"role": "owner", "language": lang, "message": msg}
        )
        assert res.status_code == 200
        data = res.json()
        assert len(data["answer_markdown"]) > 20
        assert len(data["tools_used"]) >= 1

    lender_questions = [
        "Is revenue stable?",
        "How much does it already owe, and can it carry ₹45 lakh more?",
        "What should I ask the owner for before I make an offer?",
    ]
    for msg in lender_questions:
        res = client.post("/api/ai/chat", json={"role": "lender", "message": msg})
        assert res.status_code == 200
        assert len(res.json()["answer_markdown"]) > 20
