"""Shared helpers for the RAG tests. No test touches the network or loads a model."""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import pytest
import requests

RAG_DIR = Path(__file__).resolve().parents[1]
if str(RAG_DIR) not in sys.path:
    sys.path.insert(0, str(RAG_DIR))


def with_cleared_lane(source):
    """TEST ONLY: a copy of a registry entry with a cleared, redistributable lane.

    Used where a test exercises the export/display mechanics, not the registry decision.
    """
    lane = {**source["licence_lane"], "status": "cleared", "redistribution_allowed": True, "decided_by": "TEST"}
    return {**source, "licence_lane": lane}


@dataclass
class FakeResponse:
    text: str = ""
    status_code: int = 200
    url: str = ""

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code} for {self.url}")

    def json(self) -> Any:
        import json

        return json.loads(self.text)


@dataclass
class FakeSession:
    """Routes ``get`` calls to a handler and records every request."""

    handler: Callable[[str, dict[str, Any]], FakeResponse]
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def get(self, url: str, params: dict[str, Any] | None = None, **_: Any) -> FakeResponse:
        params = dict(params or {})
        self.calls.append((url, params))
        response = self.handler(url, params)
        response.url = url
        return response


@pytest.fixture
def fake_session() -> Callable[[Callable[[str, dict[str, Any]], FakeResponse]], FakeSession]:
    return FakeSession
