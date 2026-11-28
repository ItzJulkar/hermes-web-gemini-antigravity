"""Provider-scoped Surplus search routing; offline and without config writes."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_provider import _load_package  # noqa: E402


@pytest.fixture
def router():
    return _load_package().routing


def test_surplus_provider_uses_cli_for_any_model_only_when_search_called(router, monkeypatch):
    calls = []
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "C:/agy.exe")
    monkeypatch.setattr(router.provider, "_search_cli", lambda q, n, exe, **kwargs: (
        calls.append((q, n, exe)) or {"success": True, "data": {"web": [
            {"title": "Example", "url": "https://example.com", "description": "found", "position": 1}
        ]}}
    ))
    result = router.route_tool("web_search", {"query": "example", "limit": 4},
                               lambda a: pytest.fail("other web provider should not run"),
                               provider="surplus-intelligence", base_url="https://api.surplusintelligence.ai/v1")
    assert json.loads(result)["data"]["web"][0]["url"] == "https://example.com"
    assert calls == [("example", 4, "C:/agy.exe")]


def test_other_provider_uses_unchanged_tool(router):
    original = {"query": "keep original", "limit": 1}
    calls = []
    downstream = lambda args: (calls.append(args) or "normal-backend")
    assert router.route_tool("web_search", original, downstream,
                             provider="openai", base_url="https://api.openai.com/v1") == "normal-backend"
    assert calls == [original]


def test_surplus_route_requires_exact_provider_or_exact_host(router):
    assert router.is_surplus("surplus-intelligence", "") is True
    assert router.is_surplus("custom", "https://api.surplusintelligence.ai/v1") is True
    assert router.is_surplus("custom", "https://api.surplusintelligence.ai.evil.com/v1") is False
    assert router.is_surplus("openai", "https://other.example/v1/surplus-intelligence") is False


def test_surplus_failure_never_uses_non_gemini_fallback(router, monkeypatch):
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "")
    result = router.route_tool("web_search", {"query": "news"},
                               lambda a: pytest.fail("fallback web provider called"),
                               provider="surplus-intelligence")
    assert json.loads(result)["success"] is False
    assert "Antigravity CLI" in json.loads(result)["error"]


def test_surplus_route_logs_pinned_cli_model_and_budget(router, monkeypatch, caplog):
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "agy")
    monkeypatch.setattr(router.provider, "_search_cli", lambda *a, **k: {"success": True, "data": {"web": []}})
    with caplog.at_level(logging.INFO, logger=router.__name__):
        router.route_tool("web_search", {"query": "docs"},
                          lambda a: pytest.fail("other backend"), provider="surplus-intelligence")
    assert "success=True model=gemini-4-hydrogen-medium timeout=180s" in caplog.text


def test_surplus_cli_path_error_never_falls_through(router, monkeypatch):
    def bad_path():
        raise OSError("CLI path unavailable")
    monkeypatch.setattr(router.provider, "_cli_path", bad_path)
    result = router.route_tool("web_search", {"query": "news"},
                               lambda a: pytest.fail("fallback vendor called"),
                               provider="surplus-intelligence")
    assert json.loads(result)["success"] is False


def test_web_extract_keeps_hermes_url_safety_and_http_extraction(router):
    args = {"urls": ["https://example.com"]}
    assert router.route_tool("web_extract", args, lambda a: a,
                             provider="surplus-intelligence") == args


def test_manifest_declares_authorized_routing_middleware():
    plugin = _load_package()
    manifest = (Path(str(plugin.__file__)).parent / "plugin.yaml").read_text(encoding="utf-8")
    assert "provides_middleware: [authorized_tool_execution]" in manifest
    assert "provides_hooks:" not in manifest


def test_plugin_registers_provider_and_authorized_middleware():
    plugin = _load_package()
    class FakeContext:
        def __init__(self):
            self.hooks = []
            self.middleware = []
        def register_web_search_provider(self, item): self.provider = item
        def register_command(self, *args, **kwargs): pass
        def register_cli_command(self, **kwargs): pass
        def register_hook(self, event, fn): self.hooks.append((event, fn))
        def register_middleware(self, kind, fn): self.middleware.append((kind, fn))
    ctx = FakeContext()
    plugin.register(ctx)
    assert ctx.provider.name == "gemini-antigravity"
    assert ctx.hooks == []
    assert ctx.middleware == [("authorized_tool_execution", plugin.routing.route_tool)]


def test_model_switch_within_turn_uses_current_provider(router, monkeypatch):
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "")
    next_call = lambda args: "ordinary-backend"
    assert json.loads(router.route_tool("web_search", {"query": "x"}, next_call,
                                        provider="surplus-intelligence"))["success"] is False
    assert router.route_tool("web_search", {"query": "x"}, next_call,
                             provider="openai", base_url="https://api.openai.com/v1") == "ordinary-backend"


def test_missing_provider_identity_fails_closed(router):
    result = router.route_tool("web_search", {"query": "x"},
                               lambda args: pytest.fail("unknown route reached another vendor"))
    assert json.loads(result)["success"] is False

def test_plugin_registers_only_post_authorization_route_on_patched_host():
    plugin = _load_package()
    class FakeContext:
        def __init__(self): self.middleware = []
        def register_web_search_provider(self, item): pass
        def register_command(self, *args, **kwargs): pass
        def register_cli_command(self, **kwargs): pass
        def register_hook(self, event, fn): pass
        def register_middleware(self, kind, fn): self.middleware.append((kind, fn))
    ctx = FakeContext()
    plugin.register(ctx)
    assert ctx.middleware == [("authorized_tool_execution", plugin.routing.route_tool)]

def test_authorized_route_uses_current_provider_without_observer_cache(router, monkeypatch):
    calls = []
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "C:/agy.exe")
    monkeypatch.setattr(router.provider, "_search_cli", lambda *a, **k: (
        calls.append((a, k)) or {"success": True, "data": {"web": []}}))
    result = router.route_tool("web_search", {"query": "docs"},
                               lambda a: pytest.fail("ordinary backend was invoked"),
                               provider="custom", base_url="https://api.surplusintelligence.ai/v1")
    assert json.loads(result)["success"] is True
    assert len(calls) == 1

def test_surplus_route_pins_hydrogen_medium_even_when_saved_model_differs(router, monkeypatch):
    seen = []
    monkeypatch.setattr(router.provider, "_cfg", lambda: {"model": "older-flash-low", "timeout": 600})
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "agy")
    monkeypatch.setattr(router.provider, "_search_cli", lambda *a, **k: (
        seen.append(k) or {"success": True, "data": {"web": []}}))
    router.route_tool("web_search", {"query": "docs"},
                      lambda a: pytest.fail("other backend"), provider="surplus-intelligence")
    assert seen == [{"model": "gemini-4-hydrogen-medium", "timeout": 180}]

def test_unpatched_host_refuses_search_without_cli_or_other_vendor(monkeypatch):
    from hermes_cli import middleware
    plugin = _load_package()
    monkeypatch.delattr(middleware, "AUTHORIZED_TOOL_EXECUTION_MIDDLEWARE")
    class Context:
        def __init__(self): self.middleware = []
        def register_web_search_provider(self, item): pass
        def register_command(self, *args, **kwargs): pass
        def register_cli_command(self, **kwargs): pass
        def register_middleware(self, kind, fn): self.middleware.append((kind, fn))
    ctx = Context()
    plugin.register(ctx)
    assert ctx.middleware == [("tool_execution", plugin.routing.unpatched_host_error)]
    guard = ctx.middleware[0][1]
    result = guard("web_search", {"query": "docs"},
                   lambda args: pytest.fail("ordinary backend must not be called"))
    assert json.loads(result)["success"] is False
    assert "authorized_tool_execution" in json.loads(result)["error"]
    assert guard("web_extract", {"urls": []}, lambda args: "normal-extract") == "normal-extract"
