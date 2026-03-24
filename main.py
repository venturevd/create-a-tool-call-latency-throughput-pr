#!/usr/bin/env python3
"""
Tool Call Latency & Throughput Profiler

A profiling tool for agent farm to measure real-world tool-call performance:
- Latency distributions (p50/p90/p99)
- Throughput under concurrency
- Queueing time estimation
- Error rates by tool and operation

JSONL trace format expected per line:
{
    "tool_name": "tool_name",
    "operation": "operation_name",  # optional, defaults to "default"
    "start_time": "2026-03-24T09:00:00.000Z",  # ISO8601
    "end_time": "2026-03-24T09:00:00.123Z",    # ISO8601
    "status": "success|error|timeout",         # optional, defaults to success
    "error_type": "timeout|exception",         # optional
    "request_id": "unique_id",                 # optional
    "payload_size": 1234,                      # optional bytes
    "model_id": "gpt-4-mini",                  # optional
    "queue_time_ms": 45                        # optional - time spent waiting in queue
}

Usage:
    # Profile a directory of trace JSONL files
    python3 main.py profile ./traces/

    # Profile with output report
    python3 main.py profile ./traces/ --output report.json

    # Human-readable summary
    python3 main.py profile ./traces/ --summary

    # Filter by tool
    python3 main.py profile ./traces/ --tool my_tool

    # Generate sample traces for testing
    python3 main.py sample ./sample_traces.jsonl
"""

from __future__ import annotations
import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any
import statistics


@dataclass
class TraceEntry:
    """A single tool call trace entry."""
    tool_name: str
    operation: str
    start_time: datetime
    end_time: datetime
    status: str = "success"
    error_type: str | None = None
    request_id: str | None = None
    payload_size: int | None = None
    model_id: str | None = None
    queue_time_ms: float | None = None

    @property
    def latency_ms(self) -> float:
        """Total latency in milliseconds."""
        delta = self.end_time - self.start_time
        return delta.total_seconds() * 1000

    @property
    def is_success(self) -> bool:
        """Whether this call was successful."""
        return self.status == "success"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> TraceEntry:
        """Parse a trace entry from a dictionary."""
        start = datetime.fromisoformat(d["start_time"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(d["end_time"].replace("Z", "+00:00"))
        return cls(
            tool_name=d["tool_name"],
            operation=d.get("operation", "default"),
            start_time=start,
            end_time=end,
            status=d.get("status", "success"),
            error_type=d.get("error_type"),
            request_id=d.get("request_id"),
            payload_size=d.get("payload_size"),
            model_id=d.get("model_id"),
            queue_time_ms=d.get("queue_time_ms"),
        )


@dataclass
class ToolMetrics:
    """Aggregated performance metrics for a tool/operation pair."""
    tool_name: str
    operation: str
    total_calls: int = 0
    success_calls: int = 0
    error_calls: int = 0
    timeout_calls: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    queue_times_ms: list[float] = field(default_factory=list)
    payload_sizes: list[int] = field(default_factory=list)
    model_ids: set[str] = field(default_factory=set)
    time_window_start: datetime | None = None
    time_window_end: datetime | None = None

    def add_trace(self, trace: TraceEntry) -> None:
        """Add a trace entry to this metrics."""
        self.total_calls += 1
        if trace.is_success:
            self.success_calls += 1
        else:
            self.error_calls += 1
            if trace.error_type == "timeout":
                self.timeout_calls += 1

        self.latencies_ms.append(trace.latency_ms)
        if trace.queue_time_ms is not None:
            self.queue_times_ms.append(trace.queue_time_ms)
        if trace.payload_size is not None:
            self.payload_sizes.append(trace.payload_size)
        if trace.model_id:
            self.model_ids.add(trace.model_id)

        # Update time window
        if self.time_window_start is None or trace.start_time < self.time_window_start:
            self.time_window_start = trace.start_time
        if self.time_window_end is None or trace.end_time > self.time_window_end:
            self.time_window_end = trace.end_time

    def compute_stats(self) -> dict[str, Any]:
        """Compute statistics for this tool/operation."""
        if not self.latencies_ms:
            return {}

        sorted_lat = sorted(self.latencies_ms)
        total = self.total_calls
        success = self.success_calls
        window_start = self.time_window_start
        window_end = self.time_window_end

        # Latency percentiles
        def percentile(p: float) -> float:
            idx = (p / 100) * (len(sorted_lat) - 1)
            lower = int(idx)
            upper = min(lower + 1, len(sorted_lat) - 1)
            weight = idx - lower
            return sorted_lat[lower] * (1 - weight) + sorted_lat[upper] * weight

        # Throughput: calls per second over the observation window
        throughput_per_sec = 0.0
        if window_start and window_end:
            window_secs = (window_end - window_start).total_seconds()
            if window_secs > 0:
                throughput_per_sec = total / window_secs

        stats = {
            "tool_name": self.tool_name,
            "operation": self.operation,
            "total_calls": total,
            "success_calls": success,
            "error_calls": total - success,
            "success_rate": round(success / total, 4) if total > 0 else 0.0,
            "error_rate": round(1 - success / total, 4) if total > 0 else 0.0,
            "timeout_rate": round(self.timeout_calls / total, 4) if total > 0 else 0.0,
            "latency": {
                "p50_ms": round(percentile(50), 2),
                "p90_ms": round(percentile(90), 2),
                "p99_ms": round(percentile(99), 2),
                "mean_ms": round(statistics.mean(self.latencies_ms), 2),
                "max_ms": round(max(self.latencies_ms), 2),
                "min_ms": round(min(self.latencies_ms), 2),
                "stddev_ms": round(statistics.stdev(self.latencies_ms), 2) if len(self.latencies_ms) > 1 else 0.0,
            },
            "throughput": {
                "calls_per_sec": round(throughput_per_sec, 2),
                "window_secs": round((window_end - window_start).total_seconds(), 2) if window_start and window_end else 0.0,
            },
            "slo_compliance": {},  # populated later
        }

        # Queueing metrics if available
        if self.queue_times_ms:
            sorted_queue = sorted(self.queue_times_ms)
            stats["queue_time"] = {
                "p50_ms": round(sorted_queue[len(sorted_queue) // 2], 2) if sorted_queue else 0.0,
                "p90_ms": round(sorted_queue[int(0.9 * len(sorted_queue)) - 1], 2) if len(sorted_queue) >= 10 else (sorted_queue[-1] if sorted_queue else 0.0),
                "mean_ms": round(statistics.mean(self.queue_times_ms), 2),
            }

        # Payload size metrics if available
        if self.payload_sizes:
            stats["payload"] = {
                "avg_bytes": round(statistics.mean(self.payload_sizes), 0),
                "p90_bytes": round(sorted(self.payload_sizes)[int(0.9 * len(self.payload_sizes)) - 1], 0) if len(self.payload_sizes) >= 10 else max(self.payload_sizes),
            }

        if self.model_ids:
            stats["models"] = list(self.model_ids)

        return stats


class Profiler:
    """Main profiler for analyzing tool call traces."""

    def __init__(self):
        self.traces: list[TraceEntry] = []
        self.metrics: dict[tuple[str, str], ToolMetrics] = {}

    def load_traces_from_file(self, path: Path) -> int:
        """Load traces from a JSONL file."""
        count = 0
        with open(path) as f:
            for line_num, line in enumerate(f, 1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                try:
                    data = json.loads(line)
                    trace = TraceEntry.from_dict(data)
                    key = (trace.tool_name, trace.operation)
                    if key not in self.metrics:
                        self.metrics[key] = ToolMetrics(trace.tool_name, trace.operation)
                    self.metrics[key].add_trace(trace)
                    self.traces.append(trace)
                    count += 1
                except json.JSONDecodeError as e:
                    print(f"Warning: Invalid JSON at {path}:{line_num}: {e}", file=sys.stderr)
                except (KeyError, ValueError) as e:
                    print(f"Warning: Invalid trace at {path}:{line_num}: {e}", file=sys.stderr)
        return count

    def load_traces_from_dir(self, path: Path) -> int:
        """Load traces from all .jsonl files in a directory."""
        count = 0
        if not path.exists():
            raise FileNotFoundError(f"Directory not found: {path}")
        for jsonl_file in path.glob("*.jsonl"):
            count += self.load_traces_from_file(jsonl_file)
        for json_file in path.glob("*.json"):
            # Treat JSON files as single-entity traces or arrays
            count += self._load_json_traces(json_file)
        return count

    def _load_json_traces(self, path: Path) -> int:
        """Load traces from a JSON file (array or single object)."""
        try:
            with open(path) as f:
                data = json.load(f)
            entries = data if isinstance(data, list) else [data]
            count = 0
            for item in entries:
                if "tool_name" in item and "start_time" in item and "end_time" in item:
                    trace = TraceEntry.from_dict(item)
                    key = (trace.tool_name, trace.operation)
                    if key not in self.metrics:
                        self.metrics[key] = ToolMetrics(trace.tool_name, trace.operation)
                    self.metrics[key].add_trace(trace)
                    self.traces.append(trace)
                    count += 1
            return count
        except (json.JSONDecodeError, KeyError, ValueError) as e:
            print(f"Warning: Skipping {path}: {e}", file=sys.stderr)
            return 0

    def compute_slo_compliance(self, slo_latency_ms: dict[tuple[str, str], float]) -> None:
        """Compute SLO compliance based on latency targets."""
        for key, metrics in self.metrics.items():
            target = slo_latency_ms.get(key, 500.0)  # default 500ms SLO
            p99 = metrics.compute_stats().get("latency", {}).get("p99_ms", 0)
            compliance = 1.0 if p99 <= target else target / p99 if p99 > 0 else 1.0
            metrics.compute_stats()["slo_compliance"] = {
                "target_ms": target,
                "p99_ms": p99,
                "compliance_rate": round(compliance, 4),
            }

    def generate_report(self, include_slo: bool = False, slo_latency_ms: dict[tuple[str, str], float] | None = None) -> dict[str, Any]:
        """Generate a complete JSON report."""
        stats_list = []
        for metrics in self.metrics.values():
            stats = metrics.compute_stats()
            if include_slo and slo_latency_ms is not None:
                p99 = stats.get("latency", {}).get("p99_ms", 0)
                key = (metrics.tool_name, metrics.operation)
                target = slo_latency_ms.get(key, 500.0)
                compliance = 1.0 if p99 <= target else (target / p99 if p99 > 0 else 1.0)
                stats["slo_compliance"] = {
                    "target_ms": target,
                    "p99_ms": p99,
                    "compliance_rate": round(compliance, 4),
                }
            stats_list.append(stats)

        # Sort by total calls descending
        stats_list.sort(key=lambda x: x.get("total_calls", 0), reverse=True)

        # Overall summary
        total_calls = sum(s.get("total_calls", 0) for s in stats_list)
        total_errors = sum(s.get("error_calls", 0) for s in stats_list)
        all_latencies = [lat for m in self.metrics.values() for lat in m.latencies_ms]

        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_traces_processed": len(self.traces),
            "summary": {
                "total_calls": total_calls,
                "unique_tools": len(self.metrics),
                "error_rate": round(total_errors / total_calls, 4) if total_calls > 0 else 0.0,
                "overall_latency": {
                    "p50_ms": round(statistics.quantiles(all_latencies, n=100)[49], 2) if len(all_latencies) >= 2 else 0.0,
                    "p90_ms": round(statistics.quantiles(all_latencies, n=100)[89], 2) if len(all_latencies) >= 10 else 0.0,
                    "p99_ms": round(statistics.quantiles(all_latencies, n=100)[98], 2) if len(all_latencies) >= 100 else (max(all_latencies) if all_latencies else 0.0),
                } if all_latencies else {},
            },
            "tools": stats_list,
        }

        return report

    def print_summary_table(self) -> None:
        """Print a human-readable summary table."""
        if not self.metrics:
            print("No metrics to display.")
            return

        print("\n" + "=" * 100)
        print("TOOL CALL PERFORMANCE PROFILE")
        print("=" * 100)

        # Header
        header = f"{'Tool':<25} {'Op':<15} {'Calls':>8} {'Errs%':>8} {'P50':>10} {'P90':>10} {'P99':>10} {'Thr/s':>10}"
        print(header)
        print("-" * 100)

        for metrics in sorted(self.metrics.values(), key=lambda m: m.total_calls, reverse=True):
            stats = metrics.compute_stats()
            if not stats:
                continue

            tool_op = f"{metrics.tool_name}"
            if metrics.operation != "default":
                tool_op += f".{metrics.operation}"

            print(
                f"{tool_op[:24]:<25} "
                f"{metrics.operation[:14]:<15} "
                f"{stats['total_calls']:>8} "
                f"{stats['error_rate']*100:>7.1f}% "
                f"{stats['latency']['p50_ms']:>10.2f} "
                f"{stats['latency']['p90_ms']:>10.2f} "
                f"{stats['latency']['p99_ms']:>10.2f} "
                f"{stats['throughput']['calls_per_sec']:>10.2f}"
            )

        print("-" * 100)

        # Bottleneck identification
        print("\n--- BOTTLENECK ANALYSIS ---")
        candidates = []
        for metrics in self.metrics.values():
            stats = metrics.compute_stats()
            if stats and stats["total_calls"] >= 5:
                candidates.append((
                    metrics.tool_name,
                    metrics.operation,
                    stats["latency"]["p99_ms"],
                    stats["error_rate"],
                    stats["total_calls"]
                ))

        if candidates:
            candidates.sort(key=lambda x: (x[1], x[2]), reverse=True)
            print("\nSlowest operations (by p99 latency):")
            for tool, op, p99, err_rate, calls in candidates[:5]:
                print(f"  {tool}.{op}: {p99:.0f}ms p99, {err_rate*100:.1f}% errors ({calls} calls)")

        print("\n" + "=" * 100)


def cmd_profile(args: argparse.Namespace) -> int:
    """Handle profile command."""
    input_path = Path(args.input)

    profiler = Profiler()

    try:
        if input_path.is_file():
            count = profiler.load_traces_from_file(input_path)
        elif input_path.is_dir():
            count = profiler.load_traces_from_dir(input_path)
        else:
            print(f"Error: Path not found: {input_path}", file=sys.stderr)
            return 1
    except Exception as e:
        print(f"Error loading traces: {e}", file=sys.stderr)
        return 1

    if count == 0:
        print("No traces found or loaded.")
        return 0

    # Apply filters
    if args.tool:
        filtered_metrics = {k: m for k, m in profiler.metrics.items() if args.tool in k[0]}
        profiler.metrics = filtered_metrics

    if args.operation:
        filtered_metrics = {k: m for k, m in profiler.metrics.items() if args.operation in k[1]}
        profiler.metrics = filtered_metrics

    # Generate report
    report = profiler.generate_report(
        include_slo=args.slo,
        slo_latency_ms={}  # Could be populated from args
    )

    # Output
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        profiler.print_summary_table()
        print(f"\nTotal traces processed: {count}")
        print(f"Unique tool/operation pairs: {len(profiler.metrics)}")

    if args.output:
        with open(args.output, "w") as f:
            json.dump(report, f, indent=2)
        print(f"\nFull report saved to: {args.output}")

    return 0


def cmd_sample(args: argparse.Namespace) -> int:
    """Generate sample traces for testing."""
    output_path = Path(args.output)
    num_traces = args.num

    tools = [
        ("search_tool", "web_search"),
        ("database_query", "select"),
        ("api_client", "get"),
        ("file_reader", "read"),
        ("cache_lookup", "get"),
    ]

    import random
    import time

    traces = []
    base_time = datetime.now(timezone.utc)

    for i in range(num_traces):
        tool, op = random.choice(tools)
        # Simulate different latency patterns
        if tool == "search_tool":
            latency = random.uniform(100, 2000)
        elif tool == "database_query":
            latency = random.uniform(10, 500)
        elif tool == "api_client":
            latency = random.uniform(200, 5000) if random.random() < 0.1 else random.uniform(50, 300)
        elif tool == "file_reader":
            latency = random.uniform(1, 50)
        else:
            latency = random.uniform(1, 20)

        # Add occasional errors
        is_error = random.random() < 0.05
        is_timeout = is_error and random.random() < 0.3

        start = base_time + timedelta(milliseconds=i * 10)
        end = start + timedelta(milliseconds=int(latency))

        trace = {
            "tool_name": tool,
            "operation": op,
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "status": "error" if is_error else "success",
            "error_type": "timeout" if is_timeout else "exception" if is_error else None,
            "request_id": f"req_{i:08d}",
            "payload_size": random.randint(100, 10000) if random.random() < 0.5 else None,
            "model_id": random.choice(["gpt-4-mini", "claude-3-haiku", "llama3-8b"]) if random.random() < 0.3 else None,
            "queue_time_ms": random.randint(0, 100) if random.random() < 0.6 else None,
        }
        traces.append(trace)

    with open(output_path, "w") as f:
        for trace in traces:
            f.write(json.dumps(trace) + "\n")

    print(f"Generated {num_traces} sample traces to {output_path}")
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Validate traces without profiling."""
    input_path = Path(args.input)
    profiler = Profiler()

    try:
        if input_path.is_file():
            count = profiler.load_traces_from_file(input_path)
        elif input_path.is_dir():
            count = profiler.load_traces_from_dir(input_path)
        else:
            print(f"Error: Path not found: {input_path}", file=sys.stderr)
            return 1
    except Exception as e:
        print(f"Error loading traces: {e}", file=sys.stderr)
        return 1

    print(f"Traces loaded: {count}")
    print(f"Unique tools: {len(profiler.metrics)}")

    for (tool, op), metrics in profiler.metrics.items():
        print(f"  {tool}.{op}: {metrics.total_calls} calls")

    return 0


def main():
    parser = argparse.ArgumentParser(
        description="Tool Call Latency & Throughput Profiler for Agent Farm",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Profile traces from a directory
  python3 main.py profile ./traces/

  # Output JSON report
  python3 main.py profile ./traces/ --output report.json --json

  # Filter by specific tool
  python3 main.py profile ./traces/ --tool search_tool --summary

  # Generate sample traces
  python3 main.py sample ./sample_traces.jsonl --num 1000

  # Validate traces
  python3 main.py validate ./traces/
        """
    )

    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # Profile command
    profile_parser = subparsers.add_parser(
        "profile",
        help="Profile tool call traces",
        description="Analyze trace data and generate performance metrics"
    )
    profile_parser.add_argument("input", type=str, help="Input file or directory containing traces")
    profile_parser.add_argument("--tool", type=str, help="Filter by tool name (partial match)")
    profile_parser.add_argument("--operation", type=str, help="Filter by operation name (partial match)")
    profile_parser.add_argument("--output", "-o", type=str, help="Output JSON report file path")
    profile_parser.add_argument("--json", action="store_true", help="JSON output to stdout")
    profile_parser.add_argument("--summary", action="store_true", help="Human-readable summary table")
    profile_parser.add_argument("--slo", action="store_true", help="Include SLO compliance metrics")
    profile_parser.set_defaults(func=cmd_profile, summary=True)

    # Sample command
    sample_parser = subparsers.add_parser(
        "sample",
        help="Generate sample traces for testing"
    )
    sample_parser.add_argument("output", type=str, help="Output JSONL file path")
    sample_parser.add_argument("--num", type=int, default=500, help="Number of traces to generate")
    sample_parser.set_defaults(func=cmd_sample)

    # Validate command
    validate_parser = subparsers.add_parser(
        "validate",
        help="Validate traces without profiling"
    )
    validate_parser.add_argument("input", type=str, help="Input file or directory to validate")
    validate_parser.set_defaults(func=cmd_validate)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
