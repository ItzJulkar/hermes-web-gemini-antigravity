# Plugin catalog submission

**Plugin:** `web-gemini-antigravity` (`gemini-antigravity` web provider)

**Repository:** https://github.com/ItzJulkar/hermes-web-gemini-antigravity

**Pin:** replace with the verified full commit SHA when submitting.

## Behavior

Surplus Intelligence is a *provider*. Its model's `web_search` calls run via the user's signed-in Antigravity CLI (`agy`) and the available `gemini-4-hydrogen-medium` model. No search is launched when a model does not call the tool. Other model providers keep their configured Hermes `web.search_backend`; the plugin does not switch the global search backend. Surplus CLI failure is reported directly, not silently rerouted. `web_extract` remains Hermes' URL-checked pipeline followed by plain HTTP/HTML extraction; it is not a Gemini CLI fetch.

The CLI default replaces the retiring Gemini 3.8 Flash model; already-configured `web.gemini_antigravity.model` values must be changed explicitly. Standalone/global `auto` prefers an installed CLI; if none exists and an API key is configured, it can use the optional Gemini API transport with its separately documented `gemini-3.5-flash-lite` default. Hydrogen is a CLI ID, not a public Gemini API model ID. Provider-scoped Surplus search is always CLI-only.

## Hermes extension points

- `ctx.register_web_search_provider()` for standalone search and HTTP extract.
- `ctx.register_hook(pre_api_request)` plus `ctx.register_middleware(tool_execution)` for provider-conditional Surplus searches; `ctx.register_hook(on_session_end)` clears route state.
- `ctx.register_command()` and `ctx.register_cli_command()` for `/webgemini` and `hermes webgemini`.
- Config read/written through Hermes config APIs, optional API keys through Hermes' provider environment helper.

No core monkeypatches or bundled binaries. Validate with `python -m pytest tests -q`, `hermes plugins validate <dir>`, `hermes plugins doctor <dir>`, and `hermes webgemini test 'site:python.org Python documentation'`. A provider-routed Surplus session must be checked separately from the standalone test.

## Disclosure

- **Network:** CLI may contact Google's services; optional API mode contacts `generativelanguage.googleapis.com`; redirect resolution may contact `vertexaisearch.cloud.google.com` and destination URLs; `web_extract` contacts requested public pages.
- **Local process:** CLI mode launches the already-installed `agy` in print mode, in a removed throwaway scratch directory with a hard timeout and Windows hidden-window flags. It does **not** pass `--dangerously-skip-permissions` by default.
- **Credentials:** the plugin neither reads credential files nor stores credentials; the CLI uses its own signed-in session. No telemetry, self-updater or background processes.
