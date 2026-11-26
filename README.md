# Gemini / Antigravity search for Hermes

**Surplus Intelligence is a provider, not a model.** When any model running through that provider calls Hermes `web_search`, this plugin uses your signed-in Antigravity CLI (`agy`) and its Google-grounded search. It does **not** launch Gemini for every message. Other providers use their normal configured web-search backend. Switching models/providers within a turn updates the decision.

```
Surplus Intelligence model → web_search → signed-in agy CLI → Google-grounded results
Any other provider        → web_search → Hermes' normal web.search_backend
```

A Surplus CLI failure returns an error; it never silently reroutes that search to another vendor. No Gemini API key is needed for this path, and it remains CLI-only even if you later add an API key. The old manual `/webgemini` and `hermes webgemini` status/test/mode/on/off commands still work; **`hermes webgemini on` explicitly makes Gemini the global backend**, so do not use it for provider-only routing.

## Install from GitHub in the target Hermes profile

Give your AI agent the repo URL and ask it to run these **Hermes-native** commands in your target profile. This is an installable plugin, not code to paste or a shell installer to run:

```bash
hermes plugins install ItzJulkar/hermes-web-gemini-antigravity --enable
hermes config set web.gemini_antigravity.transport cli
hermes config set web.gemini_antigravity.model gemini-4-hydrogen-medium
hermes webgemini status
hermes webgemini test "site:python.org Python documentation"
```

Prerequisite: a signed-in `agy` CLI with `gemini-4-hydrogen-medium` available (`agy models`). The install command cannot install or sign in to the Antigravity CLI for you; ask the user if it is missing rather than requesting their credentials. If using named profiles, select the friend's *target* Hermes profile for **every** command. A fresh install can ask for a running gateway to be reloaded/restarted before existing sessions see the plugin; arrange that with the owner. Do **not** run `hermes webgemini on` or change `web.search_backend`: other providers should keep the friend's own search backend. To select this plugin's plain HTTP extractor too, optionally run `hermes config set web.extract_backend gemini-antigravity`; it is separate from CLI search.

No extra search/fetch service from Surplus is assumed. `web_extract` continues through Hermes' core URL-secret, SSRF and website-policy checks, then this plugin's plain HTTP/HTML extractor **if selected**. That fetch path does **not** invoke Gemini CLI. PDFs, JS-heavy and login-only pages may need a separate extractor/browser. Hermes may try its configured keyless *extract* rescue on a failed page fetch; this is distinct from Surplus searches, which have no rescue.

## Operation and verification

- `hermes webgemini status` reports the standalone provider and manual global backend selection. When `web.search_backend=ddgs`, `web_search : not selected` is **expected**; Surplus routing still works via the hook + middleware.
- `hermes webgemini test "query"` tests the standalone provider, not provider-conditional routing; inspect its `OK`/`FAILED` text, not just process exit code.
- For offline checks: `python -m pytest tests -q`, `hermes plugins validate <plugin-dir>`, `hermes plugins doctor <plugin-dir>`.
- For a full check, call `web_search` from a new Surplus provider session, then switch to another provider and confirm it uses the configured ordinary backend. Check plugin load and search logs, not only a manual test command.

## Internals and limits

The `pre_api_request` observer records only a bounded boolean keyed by session and turn IDs; the `tool_execution` middleware intercepts only Surplus `web_search`. It leaves `web_extract` to Hermes' safety pipeline and delegates every other provider/tool unchanged. If Hermes supplies no session/turn ID, routing fails open to the configured backend. The CLI's subprocess has Windows no-window flags and hidden startup info, a hard timeout, and a temporary working directory inside the profile's Hermes scratch (removed after each call). It is **not** given `--dangerously-skip-permissions` by default. Because middleware replaces Surplus `web_search` execution, Hermes' ordinary web-search memo/cache and any downstream tool-execution interceptors do not apply to that one call; repeated Surplus searches invoke the CLI again. If your host enforces a separate tool-scoping policy, review middleware placement before enabling this plugin there.

The CLI default is `gemini-4-hydrogen-medium` (available from `agy models`), replacing the retiring Gemini 3.8 Flash default. An **existing** `web.gemini_antigravity.model` setting overrides this default, so run the explicit `hermes config set` line above when upgrading. The default timeout is 180 seconds (`web.gemini_antigravity.timeout`) because a real Medium provider-routed search approached the old 90-second limit. If an older profile explicitly saved a shorter timeout, set it to 180 with `hermes config set web.gemini_antigravity.timeout 180`.

Optional standalone modes remain `auto` (prefer installed CLI/Hydrogen; if absent, use a Gemini API key), `api`, and `cli` via `hermes webgemini mode <mode>`. These affect the standalone/global backend and manual test; provider-conditional Surplus search **always uses the CLI**. Hydrogen model IDs are **not** Gemini API model IDs: optional API mode defaults to Google's separate `gemini-3.5-flash-lite` and can be set with `web.gemini_antigravity.api_model`. API-mode default is based on Google's published [model support](https://ai.google.dev/gemini-api/docs/models/gemini-3.5-flash-lite), but this repository's live Hydrogen test does not validate API-mode availability on your key.

## Disclosure

The plugin launches the local `agy` executable for Surplus searches (and manual CLI tests). Its CLI may contact Google's services; API mode contacts `generativelanguage.googleapis.com`. Grounding redirect resolution contacts `vertexaisearch.cloud.google.com` and destination sites. Plain HTTP extraction contacts requested public pages. No telemetry, self-updater, or credential-file scraping. Optional Gemini API keys are read through Hermes' provider environment helper; settings are written only via Hermes config APIs when you explicitly use mode/on/off commands.

MIT license.
