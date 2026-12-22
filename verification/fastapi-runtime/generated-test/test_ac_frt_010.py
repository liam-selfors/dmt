# hotdocs-criterion: sha256:ea115fb8c822b4ef32590225149598e372e734c544178a97964d71edfb0cf51c
import asyncio
import importlib.util
import json
import sys

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict

import fastapi_runtime


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


class Item(BaseModel):
    model_config = ConfigDict(extra="forbid")
    n: int


@pytest.fixture
def runtime(tmp_path):
    path = tmp_path / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source(), encoding="utf-8")
    return load_module(path, "runtime")


def build_app(runtime, calls):
    app = FastAPI()

    @app.post("/echo")
    def echo(item: Item) -> Item:
        calls.append(item.n)
        return item

    @app.get("/tea")
    def tea():
        raise HTTPException(418, "tea")

    runtime.install(app, max_body_bytes=20)
    return app


def send_chunked(app, path, chunks):
    """Send a POST with the given body chunks and no Content-Length header."""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
            (b"transfer-encoding", b"chunked"),
        ],
        "client": ("testclient", 50000),
        "server": ("testserver", 80),
    }
    pending = list(chunks)
    sent = []

    async def receive():
        if pending:
            chunk = pending.pop(0)
            return {"type": "http.request", "body": chunk, "more_body": bool(pending)}
        await asyncio.sleep(0)
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def main():
        await app(scope, receive, send)

    asyncio.run(main())
    start = next(m for m in sent if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return start["status"], body


def check_validation_detail(payload):
    assert payload["error"] == "invalid_field"
    detail = payload["detail"]
    assert isinstance(detail, list)
    assert len(detail) >= 1
    for item in detail:
        assert set(item.keys()) == {"loc", "msg", "type"}
    return detail


def test_ac_frt_010_body_limit_and_error_shapes(runtime):
    calls = []
    app = build_app(runtime, calls)
    client = TestClient(app, raise_server_exceptions=False)
    headers = {"content-type": "application/json"}

    body_20 = b'{"n": ' + b"1234567890123" + b"}"
    assert len(body_20) == 20
    body_21 = b'{"n": ' + b"12345678901234" + b"}"
    assert len(body_21) == 21

    # Exactly 20 bytes reaches the route unchanged.
    r = client.post("/echo", content=body_20, headers=headers)
    assert r.status_code == 200
    assert r.json() == {"n": 1234567890123}
    assert calls == [1234567890123]

    # 21 bytes with Content-Length.
    r = client.post("/echo", content=body_21, headers=headers)
    assert r.status_code == 413
    assert r.json() == {"error": "body_too_large"}

    # 21 bytes in chunks without a Content-Length.
    status, raw = send_chunked(app, "/echo", [body_21[:10], body_21[10:]])
    assert status == 413
    assert json.loads(raw) == {"error": "body_too_large"}

    # Wrong type: names n, never echoes "zebra".
    r = client.post("/echo", content=b'{"n": "zebra"}', headers=headers)
    assert r.status_code == 422
    detail = check_validation_detail(r.json())
    assert any("n" in item["loc"] for item in detail)
    assert "zebra" not in json.dumps(detail)

    # Extra key: names m.
    r = client.post("/echo", content=b'{"n": 1, "m": 2}', headers=headers)
    assert r.status_code == 422
    detail = check_validation_detail(r.json())
    assert any("m" in item["loc"] for item in detail)

    # Text that is not JSON.
    r = client.post("/echo", content=b"not json at all", headers=headers)
    assert r.status_code == 422
    check_validation_detail(r.json())

    # HTTPException stays as FastAPI makes it.
    r = client.get("/tea")
    assert r.status_code == 418
    assert r.json() == {"detail": "tea"}

    # Only the 20-byte request ran the route.
    assert calls == [1234567890123]