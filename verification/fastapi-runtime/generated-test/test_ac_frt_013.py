# hotdocs-criterion: sha256:df9019010a8b6609d5361d4919b6dd06cd24e52e86160ec850e71636bfcb99f5
import asyncio
import importlib.util
import sys
from typing import Optional

import pydantic
from fastapi import FastAPI

import fastapi_runtime


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_runtime(tmp_path):
    path = tmp_path / "runtime.py"
    path.write_text(fastapi_runtime.runtime_source())
    return load_module(str(path), "runtime")


class Item(pydantic.BaseModel):
    name: Optional[str] = None
    note: Optional[str] = None


ROUTE_STATUS = 201


def build_app(runtime, calls):
    app = FastAPI()

    @app.post("/items", status_code=ROUTE_STATUS)
    def create_item(item: Item):
        calls.append(item)
        return {"ok": True}

    runtime.install(app, max_body_bytes=1000)
    return app


def make_scope():
    return {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/items",
        "raw_path": b"/items",
        "root_path": "",
        "query_string": b"",
        "headers": [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
        ],
        "server": ("testserver", 80),
        "client": ("127.0.0.1", 12345),
    }


async def drive(app, messages, after_exhausted):
    queue = list(messages)
    sent = []

    async def receive():
        if queue:
            return queue.pop(0)
        if after_exhausted == "disconnect":
            return {"type": "http.disconnect"}
        # Block until cancelled: no more client messages.
        await asyncio.Event().wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    await asyncio.wait_for(app(make_scope(), receive, send), timeout=10)
    return sent


def test_disconnect_before_body_end_does_not_call_app(tmp_path):
    runtime = load_runtime(tmp_path)

    calls = []
    app = build_app(runtime, calls)
    sent = asyncio.run(
        drive(
            app,
            [
                {"type": "http.request", "body": b"{}", "more_body": True},
                {"type": "http.disconnect"},
            ],
            "disconnect",
        )
    )
    assert calls == []
    assert not any(field(m, "type") == "http.response.start" for m in sent)

    calls2 = []
    app2 = build_app(runtime, calls2)
    sent2 = asyncio.run(
        drive(
            app2,
            [
                {"type": "http.request", "body": b"{}", "more_body": True},
                {"type": "http.request", "body": b"", "more_body": False},
            ],
            "block",
        )
    )
    assert len(calls2) == 1
    starts = [m for m in sent2 if field(m, "type") == "http.response.start"]
    assert len(starts) == 1
    assert field(starts[0], "status") == ROUTE_STATUS