"""Provider-scoped Surplus search routing; offline and without config writes."""
from __future__ import annotations

import json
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
    monkeypatch.setattr(router.provider, "_search_cli", lambda q, n, exe: (
        calls.append((q, n, exe)) or {"success": True, "data": {"web": [
            {"title": "Example", "url": "https://example.com", "description": "found", "position": 1}
        ]}}
    ))
    router.remember_route(session_id="s-one", turn_id="t-one", provider="surplus-intelligence",
                          model="some-new-model", base_url="https://api.surplusintelligence.ai/v1")
    result = router.route_tool("web_search", {"query": "example", "limit": 4},
                               lambda a: pytest.fail("other web provider should not run"),
                               session_id="s-one", turn_id="t-one")
    assert json.loads(result)["data"]["web"][0]["url"] == "https://example.com"
    assert calls == [("example", 4, "C:/agy.exe")]


def test_other_provider_and_unknown_turn_use_unchanged_tool(router):
    router.remember_route(session_id="s-two", turn_id="t-one", provider="openai",
                          model="gpt-6", base_url="https://api.openai.com/v1")
    original = {"query": "keep original", "limit": 1}
    calls = []
    downstream = lambda args: (calls.append(args) or "normal-backend")
    assert router.route_tool("web_search", original, downstream,
                             session_id="s-two", turn_id="t-one") == "normal-backend"
    assert router.route_tool("web_search", original, downstream,
                             session_id="s-two", turn_id="other") == "normal-backend"
    assert calls == [original, original]


def test_surplus_route_requires_exact_provider_or_exact_host(router):
    assert router.is_surplus("surplus-intelligence", "") is True
    assert router.is_surplus("custom", "https://api.surplusintelligence.ai/v1") is True
    assert router.is_surplus("custom", "https://api.surplusintelligence.ai.evil.com/v1") is False
    assert router.is_surplus("openai", "https://other.example/v1/surplus-intelligence") is False


def test_surplus_failure_never_uses_non_gemini_fallback(router, monkeypatch):
    monkeypatch.setattr(router.provider, "_cli_path", lambda: "")
    router.remember_route(session_id="s-three", turn_id="t-one", provider="surplus-intelligence",
                          model="anything", base_url="")
    result = router.route_tool("web_search", {"query": "news"},
                               lambda a: pytest.fail("fallback web provider called"),
                               session_id="s-three", turn_id="t-one")
    assert json.loads(result)["success"] is False
    assert "Antigravity CLI" in json.loads(result)["error"]


def test_surplus_cli_path_error_never_falls_through(router, monkeypatch):
    def bad_path():
        raise OSError("CLI path unavailable")
    monkeypatch.setattr(router.provider, "_cli_path", bad_path)
    router.remember_route(session_id="s-error", turn_id="t", provider="surplus-intelligence",
                          model="anything", base_url="")
    result = router.route_tool("web_search", {"query": "news"},
                               lambda a: pytest.fail("fallback vendor called"),
                               session_id="s-error", turn_id="t")
    assert json.loads(result)["success"] is False


def test_web_extract_keeps_hermes_url_safety_and_http_extraction(router):
    router.remember_route(session_id="s-four", turn_id="t-one", provider="surplus-intelligence",
                          model="anything", base_url="")
    args = {"urls": ["https://example.com"]}
    assert router.route_tool("web_extract", args, lambda a: a,
                             session_id="s-four", turn_id="t-one") == args


def test_manifest_declares_routing_hooks_and_middleware():
    plugin = _load_package()
    manifest = (Path(str(plugin.__file__)).parent / "plugin.yaml").read_text(encoding="utf-8")
    assert "provides_hooks: [pre_api_request, on_session_end]" in manifest
    assert "provides_middleware: [tool_execution]" in manifest


def test_plugin_registers_provider_observer_and_execution_middleware():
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
    assert ("pre_api_request", plugin.routing.remember_route) in ctx.hooks
    assert ("on_session_end", plugin.routing.forget_turn) in ctx.hooks
    assert ("tool_execution", plugin.routing.route_tool) in ctx.middleware


def test_model_switch_within_turn_updates_provider_decision(router):
    router.remember_route(session_id="s-switch", turn_id="t", provider="surplus-intelligence",
                          model="model-A", base_url="")
    assert router.is_routed("s-switch", "t") is True
    router.remember_route(session_id="s-switch", turn_id="t", provider="openai",
                          model="model-B", base_url="https://api.openai.com/v1")
    assert router.is_routed("s-switch", "t") is False


def test_end_of_turn_clears_identity_without_crossing_other_turn(router):
    router.remember_route(session_id="s-five", turn_id="t-one", provider="surplus-intelligence",
                          model="anything", base_url="")
    router.remember_route(session_id="s-five", turn_id="t-two", provider="surplus-intelligence",
                          model="anything", base_url="")
    router.forget_turn(session_id="s-five", turn_id="t-one")
    assert router.is_routed("s-five", "t-one") is False
    assert router.is_routed("s-five", "t-two") is True
