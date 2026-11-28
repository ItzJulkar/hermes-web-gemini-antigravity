"""Offline tests for the gemini-antigravity web provider.

No network, no config writes, no Antigravity CLI. Run from the plugin clone with
HERMES_REPO pointing at the compatible Hermes source checkout:

    HERMES_REPO="/path/to/hermes-agent" "/path/to/hermes-agent/venv/Scripts/python.exe" -m pytest tests -q

The plugin directory name contains a hyphen, so the provider is imported by file
path rather than as a package.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parents[1]
REPO = Path(os.environ.get("HERMES_REPO", Path(__file__).resolve().parents[3] / "hermes-agent"))
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"ga_{name}", PLUGIN_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_package():
    """Import the plugin the way Hermes does — as a package, so `from . import cli` works."""
    name = "ga_plugin_pkg"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, PLUGIN_DIR / "__init__.py", submodule_search_locations=[str(PLUGIN_DIR)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def p():
    return _load("provider")


# --------------------------------------------------------------------------- parsing
@pytest.mark.parametrize("text", [
    '```json\n{"results":[{"title":"a","url":"https://a.com","description":"d"}]}\n```',
    '{"results":[{"title":"a","url":"https://a.com","description":"d"}]}',
    'Here you go: {"results":[{"title":"a","url":"https://a.com","description":"d"}]} — enjoy',
    '"{\\"results\\":[{\\"title\\":\\"a\\",\\"url\\":\\"https://a.com\\",\\"description\\":\\"d\\"}]}"',
])
def test_loads_accepts_every_reply_shape(p, text):
    rows = p._to_rows(p._loads(text), 5)
    assert len(rows) == 1
    assert rows[0]["url"] == "https://a.com"


def test_loads_salvages_a_truncated_array(p):
    broken = '[{"title":"c","url":"https://c.com","description":"d"},{"title":"e","url":"https://e.com","de'
    rows = p._to_rows(p._loads(broken), 5)
    assert [r["url"] for r in rows] == ["https://c.com"]


def test_loads_returns_none_on_garbage(p):
    assert p._loads("no json at all") is None


# --------------------------------------------------------------------------- rows
def test_rows_dedupe_reject_non_http_and_number_positions(p):
    payload = {"results": [
        {"title": "one", "url": "https://a.com/x", "description": "d1"},
        {"title": "dupe", "url": "https://a.com/x/", "description": "d2"},
        {"title": "bad", "url": "javascript:alert(1)", "description": "d3"},
        {"title": "two", "url": "http://b.com", "description": ""},
    ]}
    rows = p._to_rows(payload, 10)
    assert [r["url"] for r in rows] == ["https://a.com/x", "http://b.com"]
    assert [r["position"] for r in rows] == [1, 2]
    assert rows[1]["title"] == "two"          # missing description is tolerated


def test_rows_respect_limit(p):
    payload = {"results": [{"title": str(i), "url": f"https://e{i}.com", "description": "d"} for i in range(9)]}
    assert len(p._to_rows(payload, 3)) == 3


def test_rows_accept_flat_list_and_web_key(p):
    assert p._to_rows([{"title": "t", "url": "https://a.com", "description": "d"}], 5)
    assert p._to_rows({"web": [{"title": "t", "url": "https://a.com", "description": "d"}]}, 5)


def test_unresolvable_grounding_rows_are_dropped(p, monkeypatch):
    redirect = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc=="
    monkeypatch.setattr(p, "_resolve_one", lambda url, **kwargs: url)   # token no longer resolves
    rows = [{"title": "real", "url": "https://a.com", "description": "d", "position": 1},
            {"title": "dead", "url": redirect, "description": "d", "position": 2}]
    assert [r["url"] for r in p._resolve_rows(rows)] == ["https://a.com"]


def test_all_redirect_rows_are_kept_when_nothing_else_is_left(p, monkeypatch):
    redirect = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc=="
    monkeypatch.setattr(p, "_resolve_one", lambda url, **kwargs: url)
    rows = [{"title": "dead", "url": redirect, "description": "d", "position": 1}]
    assert len(p._resolve_rows(rows)) == 1

def test_grounding_marker_in_private_url_never_sends_head(p, monkeypatch):
    malicious = "http://127.0.0.1/private/vertexaisearch.cloud.google.com/grounding-api-redirect/token"
    attempts = []
    class NeverConnect:
        def __init__(self, *args, **kwargs):
            attempts.append(kwargs)
            raise AssertionError("a private URL must not be contacted")
    monkeypatch.setattr(p.httpx, "Client", NeverConnect)
    assert p._resolve_one(malicious) == malicious
    assert attempts == []

def test_grounding_url_rejects_credentials_and_non_https_port(p):
    assert not p._is_grounding_url(
        "https://user:secret@vertexaisearch.cloud.google.com/grounding-api-redirect/token")
    assert not p._is_grounding_url(
        "https://vertexaisearch.cloud.google.com:8765/grounding-api-redirect/token")

def test_google_grounding_redirect_does_not_follow_private_target(p, monkeypatch):
    from types import SimpleNamespace
    google = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/token"
    private = "http://127.0.0.1/private"
    contacted = []
    class Client:
        def __init__(self, *args, **kwargs):
            self.auto = kwargs.get("follow_redirects", False)
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def head(self, url):
            contacted.append(url)
            if self.auto:
                contacted.append(private)  # httpx would auto-follow before returning
                return SimpleNamespace(url=private, status_code=200, headers={})
            return SimpleNamespace(url=url, status_code=302, headers={"location": private})
    monkeypatch.setattr(p.httpx, "Client", Client)
    monkeypatch.setattr(p, "create_ssrf_safe_client", Client, raising=False)
    monkeypatch.setattr(p, "is_safe_url", lambda url: "127.0.0.1" not in url, raising=False)
    assert p._resolve_one(google) == google
    assert contacted == [google]

def test_expired_deadline_skips_grounding_head(p, monkeypatch):
    from types import SimpleNamespace
    google = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/token"
    contacted = []
    monkeypatch.setattr(p, "time", SimpleNamespace(monotonic=lambda: 181))
    monkeypatch.setattr(p, "create_ssrf_safe_client", lambda **kw: contacted.append(kw))
    assert p._resolve_one(google, deadline=180) == google
    assert contacted == []


# --------------------------------------------------------------------------- prompt
def test_prompt_forbids_tool_use(p):
    text = p._prompt("anything", 4)
    assert "Do not run any shell commands" in text
    assert "4 results" in text


# --------------------------------------------------------------------------- transport resolution
def test_unconfigured_model_defaults_use_supported_non_retiring_models(p, monkeypatch):
    monkeypatch.setattr(p, "_cfg", lambda: {})
    assert p._cli_model() == "gemini-4-hydrogen-medium"
    # Hydrogen is an Antigravity CLI ID, not a Gemini API model ID.
    assert p._api_model() == "gemini-3.5-flash-lite"

def test_cli_search_passes_hydrogen_to_agy_when_unconfigured(p, monkeypatch, tmp_path):
    from types import SimpleNamespace
    monkeypatch.setattr(p, "_cfg", lambda: {})
    monkeypatch.setattr(p, "_cli_scratch_dir", lambda: str(tmp_path))
    monkeypatch.setattr(p, "_win_hide", lambda: {})
    seen = []
    def fake_run(args, **kwargs):
        seen.extend(args)
        assert 0 < int(args[args.index("--print-timeout") + 1][:-1]) <= 180
        assert 0 < kwargs["timeout"] <= 180
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
            "status": "SUCCESS", "structured_output": {"results": [
                {"title": "Python", "url": "https://docs.python.org/", "description": "Docs"}]}}))
    monkeypatch.setattr(p.subprocess, "run", fake_run)
    assert p._search_cli_once("python", 1, "agy.exe")["success"] is True
    assert seen[seen.index("--model") + 1] == "gemini-4-hydrogen-medium"

def test_cli_route_forwards_pinned_model_and_shared_deadline(p, monkeypatch):
    from types import SimpleNamespace
    clock = [0.0]
    budgets = []
    monkeypatch.setattr(p, "time", SimpleNamespace(monotonic=lambda: clock[0]), raising=False)
    def fake_once(query, limit, exe, *, model, deadline):
        budgets.append((model, deadline - clock[0]))
        clock[0] += 170 if len(budgets) == 1 else 5
        if len(budgets) == 1:
            return {"success": False, "error": "Antigravity CLI returned no usable results"}
        return {"success": True, "data": {"web": []}}
    monkeypatch.setattr(p, "_search_cli_once", fake_once)
    result = p._search_cli("docs", 2, "agy", model="gemini-4-hydrogen-medium", timeout=180)
    assert result["success"] is True
    assert budgets == [("gemini-4-hydrogen-medium", 180), ("gemini-4-hydrogen-medium", 10)]

def test_cli_overrun_cannot_return_success_after_deadline(p, monkeypatch):
    from types import SimpleNamespace
    clock = [0.0]
    monkeypatch.setattr(p, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    def fake_once(*args, **kwargs):
        clock[0] = 181
        return {"success": True, "data": {"web": [{"url": "https://a.com"}]}}
    monkeypatch.setattr(p, "_search_cli_once", fake_once)
    out = p._search_cli("docs", 1, "agy", timeout=180)
    assert out["success"] is False
    assert "timed out" in out["error"]

def test_cli_never_grants_shell_permission_from_saved_config(p, monkeypatch, tmp_path):
    from types import SimpleNamespace
    monkeypatch.setattr(p, "_cfg", lambda: {"skip_permissions": True})
    monkeypatch.setattr(p, "_cli_scratch_dir", lambda: str(tmp_path))
    monkeypatch.setattr(p, "_win_hide", lambda: {})
    seen = []
    def fake_run(args, **kwargs):
        seen.extend(args)
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
            "status": "SUCCESS", "structured_output": {"results": [
                {"title": "Python", "url": "https://docs.python.org", "description": "Docs"}]}}))
    monkeypatch.setattr(p.subprocess, "run", fake_run)
    assert p._search_cli_once("docs", 1, "agy")["success"] is True
    assert "--dangerously-skip-permissions" not in seen

def test_cli_nonzero_exit_is_failure_even_with_success_shaped_stdout(p, monkeypatch, tmp_path):
    from types import SimpleNamespace
    monkeypatch.setattr(p, "_cli_scratch_dir", lambda: str(tmp_path))
    monkeypatch.setattr(p, "_win_hide", lambda: {})
    monkeypatch.setattr(p.subprocess, "run", lambda *a, **k: SimpleNamespace(
        returncode=7, stderr="CLI failed", stdout=json.dumps({
            "status": "SUCCESS", "structured_output": {"results": [
                {"title": "Docs", "url": "https://docs.python.org/"}]}})))
    result = p._search_cli_once("docs", 1, "agy")
    assert result["success"] is False
    assert "exit 7" in result["error"]

def test_cli_grounding_resolution_receives_same_deadline(p, monkeypatch, tmp_path):
    from types import SimpleNamespace
    clock = [0.0]
    seen = []
    monkeypatch.setattr(p, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(p, "_cli_scratch_dir", lambda: str(tmp_path))
    monkeypatch.setattr(p, "_win_hide", lambda: {})
    def fake_run(*args, **kwargs):
        clock[0] = 170
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
            "status": "SUCCESS", "structured_output": {"results": [{
                "title": "Docs", "url": "https://docs.python.org", "description": "Python"}]}}))
    monkeypatch.setattr(p.subprocess, "run", fake_run)
    monkeypatch.setattr(p, "_resolve_rows", lambda rows, *, deadline=None: (
        seen.append(deadline) or rows))
    assert p._search_cli_once("docs", 1, "agy", deadline=180)["success"] is True
    assert seen == [180]

def test_transport_auto_prefers_cli_hydrogen_when_both_are_available(p, monkeypatch):
    monkeypatch.setattr(p, "_cfg", lambda: {"transport": "auto"})
    monkeypatch.setattr(p, "_api_key", lambda: "k")
    monkeypatch.setattr(p, "_cli_path", lambda: "/usr/local/bin/agy")
    assert p._transport() == "cli"

def test_transport_auto_uses_api_only_when_cli_is_missing(p, monkeypatch):
    monkeypatch.setattr(p, "_cfg", lambda: {"transport": "auto"})
    monkeypatch.setattr(p, "_api_key", lambda: "k")
    monkeypatch.setattr(p, "_cli_path", lambda: "")
    assert p._transport() == "api"


def test_transport_auto_falls_back_to_cli(p, monkeypatch):
    monkeypatch.setattr(p, "_cfg", lambda: {"transport": "auto"})
    monkeypatch.setattr(p, "_api_key", lambda: "")
    assert p._transport() == "cli"


def test_transport_explicit_wins(p, monkeypatch):
    monkeypatch.setattr(p, "_cfg", lambda: {"transport": "cli"})
    monkeypatch.setattr(p, "_api_key", lambda: "k")
    assert p._transport() == "cli"


def test_timeout_is_clamped(p, monkeypatch):
    monkeypatch.setattr(p, "_cfg", lambda: {})
    assert p._timeout() == 180
    monkeypatch.setattr(p, "_cfg", lambda: {"timeout": "9999"})
    assert p._timeout() == 600
    monkeypatch.setattr(p, "_cfg", lambda: {"timeout": "nonsense"})
    assert p._timeout() == p.DEFAULT_TIMEOUT
    monkeypatch.setattr(p, "_cfg", lambda: {"timeout": 1})
    assert p._timeout() == 10


def test_set_transport_rejects_unknown_mode(p):
    with pytest.raises(ValueError):
        p.set_transport("carrier-pigeon")

def test_on_off_restores_distinct_web_backends_exactly(p, monkeypatch):
    cfg = {"web": {"search_backend": "ddgs", "extract_backend": "firecrawl",
                   "gemini_antigravity": {}}}
    monkeypatch.setattr(p, "_write_config", lambda mutate: mutate(cfg))
    monkeypatch.setattr(p, "_cfg", lambda: cfg["web"]["gemini_antigravity"])
    p.enable_web_search()
    assert (cfg["web"]["search_backend"], cfg["web"]["extract_backend"]) == (p.NAME, p.NAME)
    p.disable_web_search()
    assert (cfg["web"]["search_backend"], cfg["web"]["extract_backend"]) == ("ddgs", "firecrawl")


# --------------------------------------------------------------------------- availability
def test_available_with_only_a_cli(p, monkeypatch):
    monkeypatch.setattr(p, "_api_key", lambda: "")
    monkeypatch.setattr(p, "_cli_path", lambda: "/usr/local/bin/agy")
    assert p.GeminiAntigravityWebSearchProvider().is_available() is True


def test_unavailable_with_neither(p, monkeypatch):
    monkeypatch.setattr(p, "_api_key", lambda: "")
    monkeypatch.setattr(p, "_cli_path", lambda: "")
    assert p.GeminiAntigravityWebSearchProvider().is_available() is False


def test_search_explains_missing_credentials(p, monkeypatch):
    monkeypatch.setattr(p, "_api_key", lambda: "")
    monkeypatch.setattr(p, "_cli_path", lambda: "")
    monkeypatch.setattr(p, "_transport", lambda: "cli")
    out = p.GeminiAntigravityWebSearchProvider().search("x")
    assert out["success"] is False
    assert "Antigravity CLI not found" in out["error"]


def test_search_api_without_key_is_an_actionable_error(p, monkeypatch):
    monkeypatch.setattr(p, "_transport", lambda: "api")
    monkeypatch.setattr(p, "_api_key", lambda: "")
    out = p.GeminiAntigravityWebSearchProvider().search("x")
    assert out["success"] is False
    assert "webgemini mode cli" in out["error"]


# --------------------------------------------------------------------------- extract
def test_html_to_text_drops_scripts_and_keeps_title(p):
    html = "<html><head><title>Hi</title><style>x{}</style></head><body><script>bad()</script><p>Hello  world</p></body></html>"
    title, text = p.html_to_text(html)
    assert title == "Hi"
    assert "Hello world" in text
    assert "bad()" not in text


def test_extract_shape(p, monkeypatch):
    class FakeResp:
        status_code = 200
        headers = {"content-type": "text/html"}
        text = "<html><head><title>T</title></head><body><p>body text</p></body></html>"
        url = "https://a.com"
    class FakeClient:
        def __init__(self, *a, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url): return FakeResp()
    monkeypatch.setattr(p.httpx, "Client", FakeClient)
    monkeypatch.setattr(p, "create_ssrf_safe_client", FakeClient)
    monkeypatch.setattr(p, "is_safe_url", lambda url: True)

    out = p.GeminiAntigravityWebSearchProvider().extract(["https://a.com"], char_limit=5)
    assert out[0]["title"] == "T"
    assert out[0]["content"] == "body text"      # provider clamps to a 1000-char floor
    assert out[0]["raw_content"] == "body text"
    assert out[0]["metadata"]["sourceURL"] == "https://a.com"


def test_extract_truncates_at_max_chars(p, monkeypatch):
    long_body = "<html><head><title>T</title></head><body><p>" + ("x" * 5000) + "</p></body></html>"

    class FakeResp:
        status_code = 200
        headers = {"content-type": "text/html"}
        text = long_body
        url = "https://a.com"

    class FakeClient:
        def __init__(self, *a, **k): ...
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def get(self, url): return FakeResp()

    monkeypatch.setattr(p.httpx, "Client", FakeClient)
    monkeypatch.setattr(p, "create_ssrf_safe_client", FakeClient)
    monkeypatch.setattr(p, "is_safe_url", lambda url: True)
    out = p._one_extract("https://a.com", 100)
    assert len(out["content"]) == 100

def test_extract_rejects_public_to_private_redirect_before_fetch(p, monkeypatch):
    from types import SimpleNamespace
    public = "https://public.example/page"
    private = "http://127.0.0.1:8765/private"
    contacted = []
    class Client:
        def __init__(self, *args, **kwargs):
            self.auto = kwargs.get("follow_redirects", False)
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, url):
            contacted.append(url)
            if self.auto:
                contacted.append(private)
                return SimpleNamespace(status_code=200, headers={"content-type": "text/html"},
                                       text="<html>PRIVATE BODY</html>", url=private)
            return SimpleNamespace(status_code=302, headers={"location": private}, text="", url=url)
    monkeypatch.setattr(p.httpx, "Client", Client)
    monkeypatch.setattr(p, "create_ssrf_safe_client", Client)
    monkeypatch.setattr(p, "is_safe_url", lambda url: "127.0.0.1" not in url)
    out = p._one_extract(public, 1000)
    assert contacted == [public]
    assert out.get("content", "") == ""
    assert "PRIVATE BODY" not in str(out)

def test_extract_reports_final_safe_redirect_url_for_host_policy(p, monkeypatch):
    from types import SimpleNamespace
    public, final = "https://public.example/old", "https://public.example/new"
    contacted = []
    class Client:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, url):
            contacted.append(url)
            if url == public:
                return SimpleNamespace(status_code=301, headers={"location": "/new"}, url=url)
            return SimpleNamespace(status_code=200, headers={"content-type": "text/html"},
                                   text="<html><head><title>Title</title></head><body>safe</body></html>", url=url)
    monkeypatch.setattr(p, "create_ssrf_safe_client", lambda **kwargs: Client())
    monkeypatch.setattr(p, "is_safe_url", lambda url: True)
    out = p._one_extract(public, 1000)
    assert contacted == [public, final]
    assert out["content"] == "safe"
    assert out["url"] == final
    assert out["metadata"]["sourceURL"] == final

def test_extract_transport_disables_env_proxies_to_enforce_connect_guard(p, monkeypatch):
    from types import SimpleNamespace
    client_options = []
    class Client:
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def get(self, url):
            return SimpleNamespace(status_code=200, headers={"content-type": "text/plain"},
                                   text="public", url=url)
    monkeypatch.setattr(p, "is_safe_url", lambda url: True)
    monkeypatch.setattr(p, "create_ssrf_safe_client", lambda **kwargs: (
        client_options.append(kwargs) or Client()))
    assert p._one_extract("https://public.example/", 1000)["content"] == "public"
    assert client_options[0]["trust_env"] is False


# --------------------------------------------------------------------------- operator surface
def test_status_text_reports_the_essentials(p, monkeypatch):
    monkeypatch.setattr(p, "current_settings", lambda: {
        "version": p.VERSION, "configured_transport": "auto", "active_transport": "cli",
        "model": "gemini-4-hydrogen-medium", "api_model": "gemini-3.5-flash-lite", "timeout": 180,
        "cli_path": "/x/agy", "cli_version": "1.5.3", "api_key": "missing",
        "search_backend": p.NAME, "extract_backend": p.NAME,
        "search_active": True, "extract_active": True,
    })
    text = p.status_text()
    assert "auto → cli" in text
    assert "ACTIVE" in text
    assert "Surplus Intelligence" in text
    assert "gemini-4-hydrogen-medium" in text
    assert "1.5.3" in text

def test_status_warns_when_host_lacks_post_authorization_middleware(p, monkeypatch):
    from hermes_cli import middleware
    monkeypatch.delattr(middleware, "AUTHORIZED_TOOL_EXECUTION_MIDDLEWARE")
    monkeypatch.setattr(p, "current_settings", lambda: {
        "version": p.VERSION, "configured_transport": "cli", "active_transport": "cli",
        "model": p.DEFAULT_CLI_MODEL, "api_model": p.DEFAULT_API_MODEL,
        "timeout": 180, "cli_path": "/x/agy", "cli_version": "1",
        "api_key": "missing", "search_backend": "ddgs", "extract_backend": "firecrawl",
        "search_active": False, "extract_active": False,
    })
    assert "UNSUPPORTED HOST" in p.status_text()

def test_manifest_version_matches_provider(p):
    manifest = (PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8")
    assert f"version: {p.VERSION}\n" in manifest


def test_format_live_test_handles_failure_and_success(p):
    assert "FAILED" in p.format_live_test(
        {"query": "q", "ok": False, "seconds": 1.0, "transport": "cli", "rows": [], "error": "boom"})
    ok = p.format_live_test({"query": "q", "ok": True, "seconds": 2.0, "transport": "cli",
                             "rows": [{"position": 1, "title": "t", "url": "https://a.com"}], "error": ""})
    assert "OK (cli, 2.0s)" in ok and "https://a.com" in ok

def test_cli_test_returns_nonzero_on_failed_live_search(monkeypatch, capsys):
    from argparse import Namespace
    command = _load_package().cli
    monkeypatch.setattr(command.p, "live_test", lambda query: {
        "query": query, "ok": False, "seconds": 0, "transport": "cli", "rows": [], "error": "failed"})
    assert command.webgemini_command(Namespace(webgemini_command="test", query=["docs"])) == 1
    assert "FAILED" in capsys.readouterr().out


def test_slash_command_router(p, monkeypatch):
    init = _load_package()
    monkeypatch.setattr(init, "status_text", lambda: "STATUS")
    monkeypatch.setattr(init, "set_transport", lambda m: f"switched:{m}")
    monkeypatch.setattr(init, "format_live_test", lambda r: f"test:{r['query']}")
    monkeypatch.setattr(init, "live_test", lambda q: {"query": q})
    assert init._slash_command("").startswith("STATUS")
    assert init._slash_command("api") == "switched:api"
    assert init._slash_command("test dogecoin") == "test:dogecoin"
    assert "unknown argument" in init._slash_command("bogus")


def test_cli_search_uses_hermes_scratch_and_cleans_workdir(p, monkeypatch, tmp_path):
    from types import SimpleNamespace
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(p, "_cli_scratch_dir", lambda: str(scratch))
    monkeypatch.setattr(p, "_win_hide", lambda: {})
    spawned = []
    def fake_run(args, **kwargs):
        cwd = Path(kwargs["cwd"])
        spawned.append(cwd)
        assert cwd.parent == scratch and cwd.is_dir()
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
            "status": "SUCCESS", "structured_output": {"results": [
                {"title": "Real", "url": "https://example.com", "description": "D"}]}}))
    monkeypatch.setattr(p.subprocess, "run", fake_run)
    result = p._search_cli_once("q", 1, "agy.exe")
    assert result["success"] is True
    assert spawned and not spawned[0].exists()

def test_cli_cleanup_lock_does_not_discard_completed_search(p, monkeypatch, tmp_path, caplog):
    from types import SimpleNamespace
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    monkeypatch.setattr(p, "_cli_scratch_dir", lambda: str(scratch))
    monkeypatch.setattr(p, "_win_hide", lambda: {})
    spawned = []
    real_mkdtemp = p.tempfile.mkdtemp

    class LockedTemporaryDirectory:
        def __init__(self, **kwargs):
            self.path = real_mkdtemp(**kwargs)
        def __enter__(self):
            return self.path
        def __exit__(self, *_):
            raise PermissionError(32, "The process cannot access the file", self.path)

    monkeypatch.setattr(p.tempfile, "TemporaryDirectory", LockedTemporaryDirectory)
    monkeypatch.setattr(p.shutil, "rmtree", lambda path: (_ for _ in ()).throw(
        PermissionError(32, "The process cannot access the file", path)))

    def fake_run(args, **kwargs):
        spawned.append(kwargs["cwd"])
        return SimpleNamespace(returncode=0, stderr="", stdout=json.dumps({
            "status": "SUCCESS", "structured_output": {"results": [
                {"title": "Real", "url": "https://example.com", "description": "D"}]}}))

    monkeypatch.setattr(p.subprocess, "run", fake_run)
    result = p._search_cli_once("q", 1, "agy.exe")
    assert spawned and result["success"] is True
    assert result["data"]["web"][0]["url"] == "https://example.com"
    assert "cleanup" in caplog.text.lower()

def test_cli_scratch_only_reaps_aged_plugin_workdirs(p, monkeypatch, tmp_path):
    import os
    from hermes_cli import config
    monkeypatch.setattr(config, "get_hermes_home", lambda: tmp_path)
    scratch = tmp_path / "cache" / "scratch"
    scratch.mkdir(parents=True)
    old = scratch / "hermes-agy-old"
    old.mkdir()
    (old / "file").write_text("old", encoding="utf-8")
    timestamp = p.time.time() - 7200
    os.utime(old, (timestamp, timestamp))
    recent = scratch / "hermes-agy-recent"
    recent.mkdir()
    unrelated = scratch / "other-tool"
    unrelated.mkdir()
    assert p._cli_scratch_dir() == str(scratch)
    assert not old.exists()
    assert recent.exists() and unrelated.exists()


def test_windows_cli_spawn_hides_console_and_child_window(p):
    flags = p._win_hide()
    if p.os.name == "nt":
        assert flags["creationflags"] & p.subprocess.CREATE_NO_WINDOW
        assert flags["startupinfo"].dwFlags & p.subprocess.STARTF_USESHOWWINDOW
        assert flags["startupinfo"].wShowWindow == p.subprocess.SW_HIDE
    else:
        assert flags == {}


def test_manifest_declares_what_it_registers():
    try:
        import yaml
    except ImportError:  # Hermes vendors its own loader
        import hermes_yaml as yaml
    manifest = yaml.safe_load((PLUGIN_DIR / "plugin.yaml").read_text(encoding="utf-8"))
    assert manifest["provides_web_providers"] == ["gemini-antigravity"]
    assert manifest["kind"] == "backend"
    assert manifest["requires_hermes"].startswith(">=")
    assert any(k.startswith("web.gemini_antigravity.") for k in manifest["config_keys"])