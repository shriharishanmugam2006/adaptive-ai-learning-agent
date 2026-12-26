"""Unit tests for Learning Studio Flashcards endpoint validation and error handling."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _load_studio_module(monkeypatch):
    """Import backend.app.routes.studio cleanly even when fastapi isn't installed in root .venv."""
    if "fastapi" not in sys.modules:
        fake_fastapi = types.ModuleType("fastapi")

        class HTTPException(Exception):
            def __init__(self, status_code: int, detail: str = "") -> None:
                super().__init__(detail)
                self.status_code = status_code
                self.detail = detail

        class APIRouter:
            def __init__(self, prefix: str = "", tags=None) -> None:
                self.prefix = prefix
                self.tags = tags or []
                self.routes = {}

            def get(self, path: str):
                def deco(fn):
                    self.routes[("GET", path)] = fn
                    return fn
                return deco

            def post(self, path: str):
                def deco(fn):
                    self.routes[("POST", path)] = fn
                    return fn
                return deco

        fake_fastapi.APIRouter = APIRouter
        fake_fastapi.Depends = lambda x=None: x
        fake_fastapi.HTTPException = HTTPException
        fake_fastapi.status = SimpleNamespace(
            HTTP_400_BAD_REQUEST=400,
            HTTP_404_NOT_FOUND=404,
            HTTP_500_INTERNAL_SERVER_ERROR=500,
            HTTP_502_BAD_GATEWAY=502,
            HTTP_503_SERVICE_UNAVAILABLE=503,
            HTTP_504_GATEWAY_TIMEOUT=504,
        )
        monkeypatch.setitem(sys.modules, "fastapi", fake_fastapi)

    sys.modules.pop("backend.app.routes.studio", None)
    import backend.app.routes.studio as studio_mod

    return studio_mod


class _FakeQuery:
    def __init__(self, rows):
        self._rows = rows

    def select(self, *_args):
        return self

    def eq(self, *_args):
        return self

    def in_(self, *_args):
        return self

    def order(self, *_args, **_kwargs):
        return self

    def limit(self, *_args, **_kwargs):
        return self

    def execute(self):
        return SimpleNamespace(data=self._rows)


class _FakeSupabase:
    def __init__(self, docs):
        self._docs = docs

    def table(self, name: str):
        if name == "documents":
            return _FakeQuery(self._docs)
        return _FakeQuery([])


def _get_post_generate_endpoint(router):
    """Support both stubbed dict routes (root .venv) and real FastAPI APIRoute lists (backend .venv)."""
    routes = router.routes
    if isinstance(routes, dict):
        return routes[("POST", "/generate")]
    for route in routes:
        methods = getattr(route, "methods", set()) or set()
        path = str(getattr(route, "path", "") or "")
        if (path == "/generate" or path.endswith("/generate")) and "POST" in methods:
            return route.endpoint
    raise AssertionError("POST /generate endpoint not found on router")


def test_flashcards_valid_response_passes_validation(monkeypatch) -> None:
    studio_mod = _load_studio_module(monkeypatch)
    user = SimpleNamespace(user_id="user-1", access_token="tok")
    docs = [
        {
            "id": "doc-1",
            "filename": "FIREBASE-database.txt",
            "extracted_text": "Firebase Realtime Database synchronizes JSON data in real time across clients.",
            "sha256_hash": "abc",
            "char_count": 76,
        }
    ]
    monkeypatch.setattr(studio_mod, "get_user_supabase_client", lambda _tok: _FakeSupabase(docs))
    monkeypatch.setattr(
        studio_mod,
        "generate_artifact",
        lambda **_kw: {
            "artifact_type": "flashcards",
            "title": "Flashcards",
            "content": [
                {"front": "What is Firebase Realtime Database?", "back": "A cloud NoSQL JSON database.", "status": "unreviewed"}
            ],
            "source_provider": "gemini_ai",
            "model_name": "gemini-test",
        },
    )
    fn = _get_post_generate_endpoint(studio_mod.flashcards_router)
    payload = studio_mod.StudioGenerateRequest(document_ids=["doc-1"])
    out = fn(payload=payload, user=user)
    assert out["artifact_type"] == "flashcards"
    assert len(out["content"]) == 1
    assert out["content"][0]["front"].startswith("What is Firebase")


def test_flashcards_empty_extracted_text_returns_400(monkeypatch) -> None:
    studio_mod = _load_studio_module(monkeypatch)
    user = SimpleNamespace(user_id="user-1", access_token="tok")
    docs = [{"id": "doc-1", "filename": "empty.txt", "extracted_text": "   ", "sha256_hash": "x", "char_count": 0}]
    monkeypatch.setattr(studio_mod, "get_user_supabase_client", lambda _tok: _FakeSupabase(docs))
    fn = _get_post_generate_endpoint(studio_mod.flashcards_router)
    with pytest.raises(studio_mod.HTTPException) as exc:
        fn(payload=studio_mod.StudioGenerateRequest(document_ids=["doc-1"]), user=user)
    assert exc.value.status_code == 400


def test_flashcards_missing_dependency_returns_503(monkeypatch) -> None:
    studio_mod = _load_studio_module(monkeypatch)
    user = SimpleNamespace(user_id="user-1", access_token="tok")
    docs = [{"id": "doc-1", "filename": "notes.txt", "extracted_text": "Sufficient study content for testing flashcards.", "sha256_hash": "x", "char_count": 48}]
    monkeypatch.setattr(studio_mod, "get_user_supabase_client", lambda _tok: _FakeSupabase(docs))

    def raise_missing(**_kw):
        raise ModuleNotFoundError("No module named 'langchain_core'", name="langchain_core")

    monkeypatch.setattr(studio_mod, "generate_artifact", raise_missing)
    fn = _get_post_generate_endpoint(studio_mod.flashcards_router)
    with pytest.raises(studio_mod.HTTPException) as exc:
        fn(payload=studio_mod.StudioGenerateRequest(document_ids=["doc-1"]), user=user)
    assert exc.value.status_code == 503
    assert "langchain_core" not in exc.value.detail


def test_flashcards_malformed_ai_payload_returns_502(monkeypatch) -> None:
    studio_mod = _load_studio_module(monkeypatch)
    user = SimpleNamespace(user_id="user-1", access_token="tok")
    docs = [{"id": "doc-1", "filename": "notes.txt", "extracted_text": "Sufficient study content for testing flashcards.", "sha256_hash": "x", "char_count": 48}]
    monkeypatch.setattr(studio_mod, "get_user_supabase_client", lambda _tok: _FakeSupabase(docs))
    monkeypatch.setattr(
        studio_mod,
        "generate_artifact",
        lambda **_kw: {"artifact_type": "flashcards", "content": [{"bad": "shape"}]},
    )
    fn = _get_post_generate_endpoint(studio_mod.flashcards_router)
    with pytest.raises(studio_mod.HTTPException) as exc:
        fn(payload=studio_mod.StudioGenerateRequest(document_ids=["doc-1"]), user=user)
    assert exc.value.status_code == 502
