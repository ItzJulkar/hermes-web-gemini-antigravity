"""Route web searches by the chat *provider*, not by a model name.

The pre_api_request observer supplies the effective provider on every LLM attempt,
including after a model switch. Tool middleware carries matching session/turn IDs;
missing identity fails open to Hermes' ordinary search backend. Never intercept
web_extract: the Hermes wrapper enforces URL-secret, SSRF and website-policy gates
before calling the configured HTTP extractor.
"""
from __future__ import annotations

import json
import logging
from collections import OrderedDict
from threading import RLock
from typing import Any, Callable
from urllib.parse import urlsplit

from . import provider

logger = logging.getLogger(__name__)
_SURPLUS_PROVIDER = "surplus-intelligence"
_SURPLUS_HOST = "api.surplusintelligence.ai"
_MAX_TURNS = 256
_route_lock = RLock()
_routes: OrderedDict[tuple[str, str], bool] = OrderedDict()


def is_surplus(provider_name: str | None, base_url: str | None) -> bool:
    """Recognize the provider identity, or its configured endpoint when named `custom`."""
    if str(provider_name or "").strip().lower() == _SURPLUS_PROVIDER:
        return True
    try:
        return (urlsplit(str(base_url or "")).hostname or "").lower() == _SURPLUS_HOST
    except ValueError:
        return False


def remember_route(*, session_id: str = "", turn_id: str = "", provider: str = "",
                   model: str = "", base_url: str = "", **_unused: Any) -> None:
    """Only retain a bounded boolean decision; never retain prompts, tokens or URLs."""
    if not session_id or not turn_id:
        return
    key = (session_id, turn_id)
    with _route_lock:
        _routes[key] = is_surplus(provider, base_url)
        _routes.move_to_end(key)
        while len(_routes) > _MAX_TURNS:
            _routes.popitem(last=False)


def is_routed(session_id: str, turn_id: str) -> bool:
    if not session_id or not turn_id:
        return False
    with _route_lock:
        return _routes.get((session_id, turn_id), False)


def forget_turn(*, session_id: str = "", turn_id: str = "", **_unused: Any) -> None:
    if session_id and turn_id:
        with _route_lock:
            _routes.pop((session_id, turn_id), None)


def route_tool(tool_name: str, args: dict[str, Any], next_call: Callable,
               *, session_id: str = "", turn_id: str = "", **_unused: Any) -> Any:
    """Intercept only Surplus `web_search`; other tools use Hermes unchanged.

    A CLI failure is returned as an explicit failure: do not call next_call(),
    which would silently try another vendor's keyless search tier.
    """
    if tool_name != "web_search" or not is_routed(session_id, turn_id):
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
            result = provider._search_cli(query.strip(), limit, exe)
    except Exception as exc:  # do not invoke another vendor on CLI failure
        logger.warning("Surplus Gemini CLI search failed: %s", exc)
        result = {"success": False, "error": f"Antigravity CLI search failed: {exc}"}
    logger.info("Surplus web_search via Gemini CLI: success=%s", result.get("success", False))
    return json.dumps(result, ensure_ascii=False)
