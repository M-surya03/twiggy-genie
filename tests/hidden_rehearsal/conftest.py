from __future__ import annotations

import secrets
import socket
import threading
import time
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
import uvicorn
from mcp.types import LATEST_PROTOCOL_VERSION
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

import twiggy.mcp_server as mcp_module
from twiggy.db import get_db
from twiggy.main import app
from twiggy.models import (
    AccessToken,
    Cart,
    CheckoutConfirmation,
    Confirmation,
    Group,
    Order,
    OrderEvent,
    User,
)
from twiggy.seed import seed_catalog
from twiggy.settings import settings


class MCPHttpSession:
    def __init__(self, client: httpx.Client, token: str) -> None:
        self.client = client
        self.headers = {
            **client.headers,
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        }
        self.request_id = 1
        response = client.post(
            "/mcp/",
            headers=self.headers,
            json={
                "jsonrpc": "2.0",
                "id": self.request_id,
                "method": "initialize",
                "params": {
                    "protocolVersion": LATEST_PROTOCOL_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "hidden-rehearsal", "version": "1.0"},
                },
            },
        )
        assert response.status_code == 200, response.text
        self.headers["MCP-Session-Id"] = response.headers["mcp-session-id"]
        self.headers["MCP-Protocol-Version"] = response.json()["result"][
            "protocolVersion"
        ]
        self.request_id += 1
        initialized = client.post(
            "/mcp/",
            headers=self.headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert initialized.status_code in {200, 202, 204}, initialized.text

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        response = self.client.post(
            "/mcp/",
            headers=self.headers,
            json={
                "jsonrpc": "2.0",
                "id": self.request_id,
                "method": "tools/call",
                "params": {
                    "name": name,
                    "arguments": {"input": arguments},
                },
            },
        )
        assert response.status_code == 200, response.text
        self.request_id += 1
        return response.json()["result"]

    def close(self) -> None:
        self.client.delete("/mcp/", headers=self.headers)

    def __enter__(self) -> MCPHttpSession:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


@dataclass
class Rehearsal:
    client: httpx.Client
    eval_key: str = field(repr=False)
    user_ids: list[int]

    def create_user(self, profile: dict[str, Any]) -> tuple[int, str]:
        response = self.client.post(
            "/api/eval/token",
            headers={"X-Eval-Key": self.eval_key},
            json=profile,
        )
        assert response.status_code == 201, response.text
        data = response.json()
        self.user_ids.append(data["user_id"])
        return data["user_id"], data["access_token"]

    def mcp(self, token: str) -> MCPHttpSession:
        return MCPHttpSession(self.client, token)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture
def live_mcp(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[Rehearsal, None, None]:
    seed_catalog(db_session)
    db_session.close()
    factory = sessionmaker(
        bind=db_session.get_bind(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )

    def override_get_db() -> Generator[Session, None, None]:
        with factory() as session:
            yield session

    monkeypatch.setitem(app.dependency_overrides, get_db, override_get_db)
    monkeypatch.setattr(mcp_module, "SessionLocal", factory)
    monkeypatch.setattr(settings, "app_env", "test")
    eval_key = secrets.token_urlsafe(32)
    monkeypatch.setattr(app.state, "eval_api_key", eval_key, raising=False)

    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            log_level="critical",
            access_log=False,
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started and thread.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    if not server.started:
        server.should_exit = True
        thread.join(timeout=5)
        raise RuntimeError("The rehearsal MCP server did not start.")

    users: list[int] = []
    client = httpx.Client(
        base_url=f"http://127.0.0.1:{port}",
        headers={
            "Accept": "application/json, text/event-stream",
            "Host": f"localhost:{port}",
        },
        timeout=30,
    )
    rehearsal = Rehearsal(client=client, eval_key=eval_key, user_ids=users)
    try:
        yield rehearsal
    finally:
        client.close()
        server.should_exit = True
        thread.join(timeout=10)
        if thread.is_alive():
            raise RuntimeError("The rehearsal MCP server did not shut down.")
        with factory() as db:
            for user_id in users:
                db.execute(delete(OrderEvent).where(OrderEvent.user_id == user_id))
                db.execute(
                    delete(CheckoutConfirmation).where(
                        CheckoutConfirmation.user_id == user_id
                    )
                )
                db.execute(delete(Confirmation).where(Confirmation.user_id == user_id))
                db.execute(delete(Order).where(Order.user_id == user_id))
                db.execute(delete(Group).where(Group.user_id == user_id))
                db.execute(delete(Cart).where(Cart.user_id == user_id))
                db.execute(delete(AccessToken).where(AccessToken.user_id == user_id))
                db.execute(delete(User).where(User.id == user_id))
            db.commit()


def pytest_configure(config: pytest.Config) -> None:
    config._mcp_rehearsal_reports = {}
    config._mcp_rehearsal_items = []


def pytest_collection_modifyitems(
    session: pytest.Session,
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    config._mcp_rehearsal_items = [
        item for item in items if "hidden_rehearsal" in item.nodeid
    ]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[object]):
    outcome = yield
    report = outcome.get_result()
    if "hidden_rehearsal" not in item.nodeid:
        return
    if report.when == "call" or (report.when == "setup" and report.failed):
        reports = item.config._mcp_rehearsal_reports
        reports[item.nodeid] = report.outcome.upper()


def pytest_terminal_summary(
    terminalreporter: Any,
    exitstatus: int,
    config: pytest.Config,
) -> None:
    items = config._mcp_rehearsal_items
    if not items:
        return
    terminalreporter.write_sep("=", "MCP hidden rehearsal")
    for item in items:
        outcome = config._mcp_rehearsal_reports.get(item.nodeid, "NOT RUN")
        terminalreporter.write_line(f"{outcome:<8} {item.name}")
    passed = sum(
        config._mcp_rehearsal_reports.get(item.nodeid) == "PASSED"
        for item in items
    )
    terminalreporter.write_line(f"Result: {passed}/{len(items)} passed")
