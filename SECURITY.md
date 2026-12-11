# Security Policy

## Supported versions

Security fixes are released for the latest `0.x` version on PyPI.

## Reporting a vulnerability

Please **do not open a public issue** for security problems.

Report it privately through
[GitHub's private vulnerability reporting](https://github.com/ilkerdevai/agentmortem/security/advisories/new).
Include the affected version, a description of the issue and, if possible, steps to reproduce.

You can expect an acknowledgement within a few days and a fix or mitigation plan as soon as
the issue is confirmed. You will be credited in the release notes unless you prefer otherwise.

## Scope notes

- agentmortem reads the trace and tool-definition files you provide. It never executes tools or
  code from them and makes no network calls.
- Agent transcripts often contain personal data. Reports quote parts of them, so treat reports
  with the same care as the traces.
- `agentmortem serve` has no authentication. Run it on a private network or behind your own
  gateway; `AGENTMORTEM_MAX_RUNS` limits request size.
