"""The Vercel Python Function entry (``api/index.py``) exposes a working ASGI app.

``api/index.py`` is not on the import path (it lives outside ``src/`` and is loaded by the
Vercel runtime by file path), so this test loads it by path the same way, then confirms it
exposes a module-level ASGI ``app`` that serves a request.
"""

import importlib.util
from pathlib import Path
from types import ModuleType

from fastapi import FastAPI
from fastapi.testclient import TestClient

ENTRY_PATH = Path(__file__).resolve().parent.parent / "api" / "index.py"


def _load_entry() -> ModuleType:
    spec = importlib.util.spec_from_file_location("vercel_entry_index", ENTRY_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_entry_exposes_asgi_app() -> None:
    entry = _load_entry()
    assert isinstance(entry.app, FastAPI)


def test_entry_app_serves_health() -> None:
    entry = _load_entry()
    with TestClient(entry.app) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
