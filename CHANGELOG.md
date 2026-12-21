# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Fixed
- Tool results that are only an HTTP status line (for example `429 Too Many Requests`) or `Rate limit exceeded` are now recognised as errors even without the word "Error".
- Bare network and OS failures (`Connection refused`, `ECONNRESET`, `ETIMEDOUT`, `Permission denied`, `No such file or directory`, `command not found`, `Request failed with status code 500`) are recognised as tool errors, and connection/timeout ones are diagnosed as infrastructure errors.
- Bare auth, quota and server failures (`Unauthorized`, `Forbidden`, `Access denied`, `Invalid API key`, `Internal server error`, `Quota exceeded`, `insufficient_quota`) are recognised as tool errors; quota and server errors are diagnosed as infrastructure errors.
- Bare DNS, TLS and system failures (`Name or service not known`, `Network is unreachable`, `CERTIFICATE_VERIFY_FAILED`, `Segmentation fault`, `Operation not permitted`, `No space left on device`, `fetch failed`, `File not found`) are recognised as tool errors; DNS, network and TLS ones are diagnosed as infrastructure errors.
- Common Turkish error texts (`Hata:`, `Bağlantı reddedildi`, `Zaman aşımı`, `Erişim reddedildi`, `Dosya bulunamadı`, `Çok fazla istek`, `Hız sınırı aşıldı`) are recognised as tool errors; connection, timeout and rate-limit ones are diagnosed as infrastructure errors.
- An input with no runs (an empty file or `[]`) now reports "No runs found in the input" instead of "Every run succeeded".
- Input and tool files that start with a UTF-8 byte order mark (added by PowerShell redirects and Excel exports) now load instead of failing with `invalid JSON`.

### Added
- `agentmortem run -` reads runs from standard input, so traces can be piped in.

### Changed
- README shows the supported Python versions straight from PyPI.

### Tests
- Cover rate-limit, timeout and 503 results being diagnosed as infrastructure errors, and a retried failure not being blamed.

## [0.1.0] - 2026-12-11

### Added
- Root-cause diagnosis for failed agent runs across infrastructure, context, tool calls, control flow and answers.
- Readers for OpenAI, Anthropic and LangChain messages, OpenAI Agents SDK / Responses API items, and OpenTelemetry traces (GenAI semantic conventions and OpenInference), verified against real LangGraph and OpenAI Agents SDK output.
- Tool-call checks against JSON Schema: invented tools, missing, unknown, mistyped and malformed arguments.
- Unrecovered tool failures, loop, unchanged-retry and step-limit detection; ignored-error, hallucinated-action and ungrounded-answer checks.
- CLI with terminal, Markdown, JSON and HTML reports, `--fail-under` for CI and a built-in demo.
- Python API, `RunRecorder`, HTTP API, MCP server, Claude skill and Claude Code plugin, GitHub Action, Docker image.

[Unreleased]: https://github.com/ilkerdevai/agentmortem/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/ilkerdevai/agentmortem/releases/tag/v0.1.0
