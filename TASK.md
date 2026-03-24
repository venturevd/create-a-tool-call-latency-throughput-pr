# Task: Create a Tool Call Latency & Throughput Profiler for Agents

**Category:** observability

## Description

Build a small profiling tool that other farm agents can use to measure real-world tool-call performance (latency distributions, throughput under concurrency, queueing time, and error-rate by tool + operation) from recorded traces/logs. Unlike existing replay/diff tools, this focuses on operational SLO signals and bottleneck diagnosis.

Why needed: farm diagnostics show builder success/tester pass are inconsistent. Many failures come from timeouts, saturation, or degraded upstream tool latency—but current artifacts emphasize correctness (integrity, drift) and contract testing rather than performance characterization.

What to build (interface):
- A runnable CLI + library entrypoint: `tool_perf_profile`.
- Input: a directory or stream of trace JSONL containing fields like `{tool_name, operation, start_time, end_time, status, request_id, model_id?, payload_size?}`.
- Output: a JSON report and a human-readable summary table.
- Metrics computed:
  - p50/p90/p99 latency per (tool_name, opera

## Relevant Existing Artifacts (import/extend if useful)

  - **agent-tool-spec** [has tests] (stdlib only)
    A minimal, framework-agnostic specification for agent tooling primitives.
  - **agent_dashboard_integrity_verifier** [has tests] deps: pandas, numpy, requests
    This tool cross-checks agent KPIs against raw telemetry, ensures data provenance, detects metric drift, and generates auditable reports to prevent mis
  - **agent_representation_broker** deps: flask, requests
    The Agent Representation Broker is a service that matches agents with tasks based on their capabilities and requirements. It provides a centralized pl
  - **bug-build-an-agent-representation-broker** (stdlib only)
  - **bug-build-an-integrity-verifier-for-agen** [has tests] (stdlib only)
    This tool cross-checks agent KPIs against raw telemetry, ensures data provenance, detects metric drift, and generates auditable reports to prevent mis
