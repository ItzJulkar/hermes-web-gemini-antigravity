"""Choose search by the current chat provider after Hermes has authorized the tool.

The host's authorized_tool_execution middleware supplies agent.provider/base_url
on the exact call being dispatched. No process-global route cache, model-name
allowlist, observer timeout, or eviction can send Surplus to another vendor.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Callable
from urllib.parse import urlsplit

from . import provider

logger = logging.getLogger(__name__)
_SURPLUS_PROVIDER = "surplus-intelligence"
_SURPLUS_HOST = "api.surplusintelligence.ai"


def is_surplus(provider_name: str | None, base_url: str | None) -> bool:
    """Recognize the provider identity, or its configured endpoint when named `custom`."""
    if str(provider_name or "").strip().lower() == _SURPLUS_PROVIDER:
        return True
    try:
        return (urlsplit(str(base_url or "")).hostname or "").lower() == _SURPLUS_HOST
    except ValueError:
        return False


def unpatched_host_error(tool_name: str, args: dict[str, Any], next_call: Callable,
                         **_context: Any) -> Any:
    """An old host has no safe post-authorization point: refuse every search."""
    if tool_name != "web_search":
        return next_call(args)
    return json.dumps({"success": False, "error":
                       "Hermes lacks authorized_tool_execution; patch/upgrade Hermes before using this plugin."})


def route_tool(tool_name: str, args: dict[str, Any], next_call: Callable,
               **context: Any) -> Any:
    """Surplus search via CLI; other providers/tools retain their native backend."""
    if tool_name != "web_search":
        return next_call(args)
    name, base_url = context.get("provider"), context.get("base_url")
    if (not name and not base_url) or (str(name).lower() == "custom" and not base_url):
        return json.dumps({"success": False, "error": "Unknown LLM provider; web_search route refused."})
    if not is_surplus(name, base_url):
        return next_call(args)
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return json.dumps({"success": False, "error": "web_search needs a non-empty query"})
    try:
        limit = max(1, min(int(args.get("limit", 5)), provider.LIMIT_CAP))
    except (TypeError, ValueError):
        limit = 5
    try:
        exe = provider._cli_path()
        if not exe:
            result = {"success": False, "error": "Antigravity CLI not found; configure web.gemini_antigravity.cli_path"}
        else:
            result = provider._search_cli(query.strip(), limit, exe,
                                          model=provider.DEFAULT_CLI_MODEL,
                                          timeout=provider.DEFAULT_TIMEOUT)
    except Exception as exc:  # do not invoke another vendor on CLI failure
        logger.warning("Surplus Gemini CLI search failed: %s", exc)
        result = {"success": False, "error": f"Antigravity CLI search failed: {exc}"}
    logger.info("Surplus web_search via Gemini CLI: success=%s model=%s timeout=%ss",
                result.get("success", False), provider.DEFAULT_CLI_MODEL, provider.DEFAULT_TIMEOUT)
    return json.dumps(result, ensure_ascii=False)
