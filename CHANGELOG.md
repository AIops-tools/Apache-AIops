# Changelog

## v0.2.4 — 2026-12-29

- Keep a positive HTTP response from masking missing version or module output and truncated command probes. Expand status, timeout, log and reload verification tests.

- Add layered PR/push CI, weekly full/compatibility runs, and full release checks with verified wheel artifacts.

## v0.2.3 — 2026-12-27

- Fixed execution failures and unknown outcomes being returned with a successful MCP envelope. Governance completes on the original result before one SDK conversion; the operation executes once.
- Explicit legacy list/text failure carriers preserve JSON shapes while recording truthful error/unknown audit summaries and avoiding false undo records. Ordinary business lists, nested item errors and literal text remain successful.
- Added direct and actual stdio regressions for outcome flags, audit results, a single durable intent, one execution, success boundaries and raw value compatibility. Authorization, durable-intent enforcement, budgets and undo policy are unchanged.

## v0.2.2 — 2026-11-14

- Clarify Apache configuration, module, probe and diagnosis tool inputs and results in MCP tool definitions.

## v0.2.1 — 2026-11-08

- Report a completed but unhealthy HTTP probe separately from probe execution failures in `apache_diagnose`; return an explicit tri-state `healthy` verdict.

## v0.2.0 — 2026-11-05

- Expand to 17 governed MCP/CLI tools with build/runtime config, bounded mod_status/error-log reads and privacy-preserving access-status summaries.
- Add configtest-preflighted graceful reload with dry-run and unknown-outcome reporting.
- Preserve stderr output from Apache commands and report partial probe failures explicitly.
- Prevent error-log reads from resolving into this tool's own audit/config directory.
- Add GitHub CI for tests, lint, security scan and build.

## 0.1.0

- Initial local development version; not published.
