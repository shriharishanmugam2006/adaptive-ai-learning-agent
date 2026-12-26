"""Tests for Quick Help support chatbot, context awareness, error diagnosis, and safe diagnostics."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.routes.support import diagnose_support_question, safe_diagnostics


def test_quick_help_diagnoses_common_errors_and_typos() -> None:
    cors = diagnose_support_question("blocked by CORS preflight", "/documents")
    assert cors["title"] == "CORS Policy Error"
    assert cors["suggested_action"] == "run_diagnostics"
    assert cors["current_page"] == "Upload Documents"

    db_missing = diagnose_support_question("PGRST205 could not find the table", "/dashboard")
    assert "PGRST205" in db_missing["title"]

    rls = diagnose_support_question("42501 permission denied for table documents", "/documents")
    assert "42501" in rls["title"]

    auth = diagnose_support_question("401 session expired login", "/dashboard")
    assert auth["suggested_action"] == "refresh_page"

    upload = diagnose_support_question("pdf uplaod failed scanned", "/documents")
    assert "Upload" in upload["title"]

    mic = diagnose_support_question("micropone permission denied voice", "/chat")
    assert "Voice" in mic["title"]

    flash = diagnose_support_question("how do flshcrd flip?", "/studio")
    assert "Flashcards" in flash["title"]

    outage = diagnose_support_question("503 gemini rate limit timeout", "/studio")
    assert outage["suggested_action"] == "run_diagnostics"


def test_quick_help_context_aware_feature_explanation() -> None:
    res = diagnose_support_question("Explain this feature", "/trivia")
    assert res["current_page"] == "Trivia Time"
    assert "Trivia Time" in res["answer"]

    fallback = diagnose_support_question("something totally random xyz", "/analytics")
    assert fallback["current_page"] == "Analytics"
    assert fallback["suggested_action"] == "run_diagnostics"


def test_safe_diagnostics_never_exposes_secrets() -> None:
    diag = safe_diagnostics()
    assert diag["status"] == "ok"
    assert diag["backend_reachable"] is True
    for forbidden in ("key", "secret", "password", "token", "url"):
        assert not any(forbidden in k.lower() for k in diag.keys())


def test_support_endpoints_via_testclient() -> None:
    pytest.importorskip("fastapi")
    testclient = pytest.importorskip("fastapi.testclient")
    from backend.app.main import app

    client = testclient.TestClient(app)
    r1 = client.get("/api/v1/support/diagnostics")
    assert r1.status_code == 200
    assert r1.json()["backend_reachable"] is True

    r2 = client.post(
        "/api/v1/support/ask",
        json={"question": "Why did my PDF upload fail?", "current_route": "/documents"},
    )
    assert r2.status_code == 200
    assert "Upload" in r2.json()["title"]
