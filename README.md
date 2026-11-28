# Gemini / Antigravity web search for Hermes

For Hermes users whose **Surplus Intelligence provider** has no web search: when *any model* on that provider calls `web_search`, this plugin uses the signed-in Antigravity CLI (`agy`) with `gemini-4-hydrogen-medium`. Other providers keep Hermes' configured search backend. It does not launch Gemini on ordinary chat messages.

```
Surplus Intelligence provider → web_search → signed-in agy / Hydrogen Medium
Other provider                → web_search → configured Hermes search backend
```

If the CLI fails, the Surplus search returns an explicit error; it never silently calls another vendor. Other providers retain Hermes' configured backend and its normal keyless-rescue policy (a failed DDGS request may be rescued). A separate, optional plain-HTTP `web_extract` provider does **not** use Gemini.

## Before you install

- A signed-in `agy` CLI that offers `gemini-4-hydrogen-medium` (`agy models`). Do not copy or request credentials; have the owner sign in through the CLI.
- A Hermes host with **post-authorization** `authorized_tool_execution` middleware. This is not present in the unmodified Hermes baseline for this plugin. The four-file [compatibility patch and instructions](host-patches/README.md) are bundled for the tested Hermes source revision. Apply and test the patch *before* enabling provider routing; on other host revisions, review and adapt it instead of forcing it. Without it, the plugin refuses all `web_search` calls rather than bypass tool authorization or fall back to another vendor.
- Choose the Hermes profile that will run the searches. A plugin installed for one profile does not update another.

## Install in a compatible profile

After checking host compatibility, ask your agent to use Hermes' native Git installer in **each target profile**:

```bash
hermes -p PROFILE plugins install ItzJulkar/hermes-web-gemini-antigravity --enable
hermes -p PROFILE config set web.gemini_antigravity.transport cli
hermes -p PROFILE config set web.gemini_antigravity.model gemini-4-hydrogen-medium
hermes -p PROFILE config set web.gemini_antigravity.timeout 180
hermes -p PROFILE webgemini status
hermes -p PROFILE webgemini test "site:python.org Python documentation"
```

Replace `PROFILE` with the actual profile name. **Do not run `hermes webgemini on` or change `web.search_backend` for provider-only routing.** Those commands change the global backend, including for other providers. `webgemini test` exercises the standalone provider and returns a nonzero exit status on failure; it does not prove conditional routing. If you upgraded from an older plugin, disable/enable the installed plugin to hot-reload its registration, and arrange any host-code reload with the gateway owner (do not kill a live gateway from an agent turn).

## Verify the route

1. From the plugin clone, point `HERMES_REPO` to your compatible Hermes source checkout and use its Python environment. For example, in bash: `HERMES_REPO="HERMES_SOURCE" python -m pytest tests -q` (replace `HERMES_SOURCE` with its absolute path). Then run `hermes -p PROFILE plugins validate PLUGIN_DIR` and `hermes -p PROFILE plugins doctor --ci PLUGIN_DIR` on the installed plugin directory (not its manifest name).
2. From a Surplus-provider chat, request one `web_search`. Check its session and agent log for `Surplus web_search via Gemini CLI: success=True` and the provider's actual base URL. Test another Surplus model ID as well; the model name is **not** an allowlist.
3. From a non-Surplus provider, request `web_search` and confirm its configured backend is used. Induce/inspect a CLI error separately: Surplus must fail explicitly, never rescue to that backend.

The Surplus route pins Hydrogen Medium and a 180-second CLI search budget **regardless of saved standalone model/timeout preferences**. Standalone `webgemini` commands can use `auto`, `cli`, or `api` modes; API mode requires a Gemini API key and uses a separate public-API model ID. Hydrogen IDs are Antigravity CLI identifiers, not Gemini API model IDs.

## HTTP extraction and safeguards

The optional `gemini-antigravity` extraction backend fetches public HTML directly. To select it, run `hermes -p PROFILE config set web.extract_backend gemini-antigravity`; otherwise your existing extractor remains. Hermes checks the requested URL's secrets, internal-address safety, and website policy. The plugin uses an SSRF-safe client with environment proxies disabled, manually checks every redirect before connecting, refuses cross-host/private redirects, and reports the final same-host URL for Hermes' final-URL gate. This extractor is **not** a browser, PDF renderer, or Gemini summarizer. Hermes' separately configured extract rescue can run if an entire batch fails; that does not apply to the Surplus search path.

The CLI runs with hidden Windows subprocess flags, no shell permission bypass, and a temporary workspace under the active profile's Hermes scratch. Windows file locks can delay cleanup; a completed search is preserved, the delay is logged, and only aged plugin-created workspaces are retried on a later search. Surplus middleware replaces its search dispatch after the host's tool authorization, so Hermes' ordinary search cache and downstream execution middleware do not run for that particular call. Verify host-specific tool policies when adapting the compatibility patch.

## Network and credential disclosure

Surplus search starts the local `agy` executable, which contacts Google's services through the user's existing sign-in. Optional Gemini API mode contacts Google's public API with credentials provided by Hermes. Grounding-token resolution sends a bounded `HEAD` only to the exact Google grounding host and inspects safe redirect targets without fetching destination pages. Optional HTML extraction contacts the requested public site and safe same-host redirects. The plugin has no telemetry or self-updater and does not read Antigravity credential files. `webgemini mode/on/off` saves only the requested settings through Hermes' config API.

MIT license.
