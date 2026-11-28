# Hermes host compatibility patch

Provider-only routing needs a Hermes middleware point **after** hosted-tool scope, `pre_tool_call`, and guardrails. The ordinary `tool_execution` middleware runs before those checks and must never launch a search CLI. An unpatched host makes this plugin refuse `web_search` rather than send a Surplus search to another backend.

`hermes-authorized-tool-execution.patch` changes four Hermes source files: `agent/tool_executor.py`, `hermes_cli/middleware.py`, `hermes_cli/data/plugin_api.json`, and `tests/agent/test_run_agent.py`. It was generated against Hermes commit `ae2a81ccc00e9b7c06301523e5bb09608397149c` and also applies cleanly to `a428f5344f777ccafe389c79d5b09384abef1437` (all four files match the tested host). It adds the `authorized_tool_execution` middleware with the **effective agent provider and base URL for that tool call**; it does not disable any existing policy. Do not apply this patch to an unrelated host version without reviewing the corresponding dispatch path.

## Apply to a compatible Hermes source checkout

1. Identify the Hermes source directory used by your CLI (`HERMES_SOURCE`) and check `git -C "HERMES_SOURCE" rev-parse HEAD`. Back up your own changes. If it is neither tested commit above, have your agent adapt and test the four-file patch against that host version rather than blindly forcing it.
2. From a clone of this plugin repo (`PLUGIN_SOURCE`), dry-run and apply:

   ```bash
   git -C "HERMES_SOURCE" apply --check "PLUGIN_SOURCE/host-patches/hermes-authorized-tool-execution.patch"
   git -C "HERMES_SOURCE" apply "PLUGIN_SOURCE/host-patches/hermes-authorized-tool-execution.patch"
   ```

   Replace `HERMES_SOURCE` and `PLUGIN_SOURCE` with absolute directories (keep the quotes if a path contains spaces). If the first command fails, stop. If the patch is already applied, `git -C "HERMES_SOURCE" apply --reverse --check "PLUGIN_SOURCE/host-patches/hermes-authorized-tool-execution.patch"` succeeds; do not apply it twice.
3. Run the host regression tests with the Python environment used by Hermes:

   ```bash
   cd "HERMES_SOURCE"
   python -m pytest tests/agent/test_run_agent.py -k authorized_execution_middleware -q
   ```

4. Validate and doctor the plugin in that same Hermes environment. A running gateway may still have the old host modules loaded: arrange a controlled reload with its owner before claiming a live route works. **Do not restart a user's gateway from inside an agent turn.**

If Hermes was installed without an editable source checkout, do not patch `site-packages` or bypass the check. Ask its maintainer for a version with `authorized_tool_execution`, or install a reviewed compatible source build first. On an unsupported host, this plugin intentionally fails closed.
