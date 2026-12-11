# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-12-11

### Added
- Root-cause diagnosis for failed agent runs across infrastructure, context, tool calls, control flow and answers.
- Readers for OpenAI and Anthropic chat transcripts and OpenTelemetry traces (GenAI semantic conventions and OpenInference).
- Tool-call checks against JSON Schema: invented tools, missing, unknown, mistyped and malformed arguments.
- Loop, unchanged-retry and step-limit detection; ignored-error, hallucinated-action and ungrounded-answer checks.
- CLI with terminal, Markdown, JSON and HTML reports, `--fail-under` for CI and a built-in demo.
- Python API, `RunRecorder`, HTTP API, MCP server, Claude skill and Claude Code plugin, GitHub Action, Docker image.

[0.1.0]: https://github.com/ilkerdevai/agentmortem/releases/tag/v0.1.0
