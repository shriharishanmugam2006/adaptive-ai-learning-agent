"""Unit tests for CORS origin parsing and FastAPI CORSMiddleware configuration."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.app.config import DEFAULT_CORS_ORIGINS, Settings, _parse_cors_origins

REQUIRED_ORIGINS = (
    "https://adaptive-ai-learning-agent.pages.dev",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://localhost:8501",
)


def test_default_cors_origins_include_all_required_frontends() -> None:
    for origin in REQUIRED_ORIGINS:
        assert origin in DEFAULT_CORS_ORIGINS
    assert "*" not in DEFAULT_CORS_ORIGINS


def test_cors_origins_parsing_normalizes_and_rejects_wildcard(monkeypatch) -> None:
    parsed = _parse_cors_origins(
        ' "https://adaptive-ai-learning-agent.pages.dev/" , http://localhost:5173/ , *, http://127.0.0.1:5173, http://localhost:5173 '
    )
    assert parsed == [
        "https://adaptive-ai-learning-agent.pages.dev",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    # Wildcard-only value falls back to safe explicit defaults
    assert _parse_cors_origins("*, ") == list(DEFAULT_CORS_ORIGINS)

    monkeypatch.setenv(
        "CORS_ORIGINS",
        "https://adaptive-ai-learning-agent.pages.dev,http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://localhost:8501,*",
    )
    settings = Settings()
    for origin in REQUIRED_ORIGINS:
        assert origin in settings.cors_origins
    assert "*" not in settings.cors_origins


def test_main_configures_cors_middleware_securely_and_outside_error_handler() -> None:
    main_path = BACKEND_DIR / "app" / "main.py"
    src = main_path.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(main_path))

    # CORSMiddleware must be registered after the unhandled exception middleware
    # so Starlette executes CORSMiddleware OUTSIDE it and attaches headers on 500s.
    err_mw_pos = src.find('@app.middleware("http")')
    cors_mw_pos = src.find("CORSMiddleware,")
    assert err_mw_pos != -1
    assert cors_mw_pos != -1
    assert err_mw_pos < cors_mw_pos

    cors_call = None
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "add_middleware"
            and node.args
            and isinstance(node.args[0], ast.Name)
            and node.args[0].id == "CORSMiddleware"
        ):
            cors_call = node
            break

    assert cors_call is not None, "CORSMiddleware registration not found in main.py"
    kwargs = {kw.arg: kw.value for kw in cors_call.keywords if kw.arg}

    assert isinstance(kwargs["allow_credentials"], ast.Constant)
    assert kwargs["allow_credentials"].value is True

    methods = [elt.value for elt in kwargs["allow_methods"].elts]
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        assert method in methods
    assert "*" not in methods

    headers = [elt.value for elt in kwargs["allow_headers"].elts]
    for header in ("Authorization", "Content-Type"):
        assert header in headers
    assert "*" not in headers


def test_options_preflight_allows_production_origin_and_blocks_unknown(monkeypatch) -> None:
    import importlib
    import pytest

    pytest.importorskip("fastapi")
    testclient = pytest.importorskip("fastapi.testclient")

    monkeypatch.setenv("CORS_ORIGINS", "https://adaptive-ai-learning-agent.pages.dev")
    from backend.app.config import get_settings
    import backend.app.main as main_mod

    get_settings.cache_clear()
    main_mod = importlib.reload(main_mod)
    client = testclient.TestClient(main_mod.app)

    prod_origin = "https://adaptive-ai-learning-agent.pages.dev"
    resp = client.options(
        "/api/v1/documents",
        headers={
            "Origin": prod_origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization, Content-Type",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == prod_origin
    assert resp.headers.get("access-control-allow-credentials") == "true"
    allow_methods = resp.headers.get("access-control-allow-methods", "")
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        assert method in allow_methods

    # Unknown origin must NOT receive Access-Control-Allow-Origin
    blocked = client.options(
        "/api/v1/documents",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert blocked.headers.get("access-control-allow-origin") is None

    # Actual GET /health response should echo the allowed origin
    health = client.get("/health", headers={"Origin": prod_origin})
    assert health.status_code == 200
    assert health.headers.get("access-control-allow-origin") == prod_origin
    assert health.headers.get("access-control-allow-credentials") == "true"

