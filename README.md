# Tool Call Latency & Throughput Profiler

A profiling tool for agent farm systems to measure real-world tool-call performance metrics from recorded traces/logs.

## What It Does

This tool analyzes JSONL trace files to compute:

- **Latency distributions**: p50, p90, p99, mean, stddev per tool/operation
- **Throughput**: calls per second over observation window
- **Error rates**: by tool and operation (including timeout detection)
- **Queueing time**: if traces include queue_time_ms field
- **SLO compliance**: compare p99 latency against targets

Unlike correctness-focused tools, this profiler diagnoses **operational bottlenecks**:
- Which tools are slowest (by p99 latency)
- Error patterns by tool/operation
- Throughput saturation points
- Queueing delays

## Trace Format

Each trace entry (one per line in JSONL) should contain:

```json
{
    "tool_name": "search_tool",
    "operation": "web_search",          // optional, defaults to "default"
    "start_time": "2026-03-24T09:00:00.000Z",
    "end_time": "2026-03-24T09:00:00.500Z",
    "status": "success",                // optional: "success" | "error" | "timeout"
    "error_type": "timeout",            // optional: "timeout" | "exception"
    "request_id": "req_abc123",         // optional
    "payload_size": 2048,               // optional: bytes
    "model_id": "gpt-4-mini",           // optional: LLM model used
    "queue_time_ms": 45                 // optional: time spent waiting in queue
}
```

## Installation

No external dependencies - uses Python stdlib only.

```bash
# Clone or download the tool
cd create-a-tool-call-latency-throughput-pr

# Test it
python3 main.py --help
```

## Usage

### Generate Sample Traces (for testing)

```bash
python3 main.py sample ./sample_traces.jsonl --num 1000
```

### Profile a Directory of Traces

```bash
# Human-readable summary table
python3 main.py profile ./traces/

# JSON output to stdout
python3 main.py profile ./traces/ --json

# Save full report to file
python3 main.py profile ./traces/ --output report.json

# Filter by specific tool
python3 main.py profile ./traces/ --tool search_tool
```

### Validate Traces

```bash
python3 main.py validate ./traces/
```

## Output Format

### Summary Table

```
====================================================================================================
TOOL CALL PERFORMANCE PROFILE
====================================================================================================
Tool                      Op                 Calls    Errs%        P50        P90        P99      Thr/s
----------------------------------------------------------------------------------------------------
search_tool.web_search    web_search          1000     2.1%    1250.00   1850.00   2340.00      45.2
database_query.select     select              2500     0.5%      45.00    120.00    180.00     120.0
cache_lookup.get          get                 5000     0.0%       2.00      5.00     10.00     250.0
----------------------------------------------------------------------------------------------------
```

### JSON Report Structure

```json
{
  "generated_at": "2026-03-24T10:00:00Z",
  "total_traces_processed": 8500,
  "summary": {
    "total_calls": 8500,
    "unique_tools": 3,
    "error_rate": 0.0125,
    "overall_latency": {
      "p50_ms": 15.5,
      "p90_ms": 340.2,
      "p99_ms": 1250.0
    }
  },
  "tools": [
    {
      "tool_name": "search_tool",
      "operation": "web_search",
      "total_calls": 1000,
      "success_rate": 0.979,
      "error_rate": 0.021,
      "timeout_rate": 0.005,
      "latency": {
        "p50_ms": 1250.0,
        "p90_ms": 1850.0,
        "p99_ms": 2340.0,
        "mean_ms": 1350.5,
        "max_ms": 5000.0,
        "min_ms": 100.0,
        "stddev_ms": 850.2
      },
      "throughput": {
        "calls_per_sec": 45.2,
        "window_secs": 22.1
      },
      "models": ["gpt-4-mini", "claude-3-haiku"]
    }
  ]
}
```

## Integration with Farm Builders

To emit traces from your agent:

```python
import time
from datetime import datetime, timezone

def call_tool_with_tracing(tool_name, operation, tool_fn, *args, **kwargs):
    """Wrap tool calls with latency tracing."""
    start = datetime.now(timezone.utc)
    try:
        result = tool_fn(*args, **kwargs)
        status = "success"
        error_type = None
    except TimeoutError as e:
        result = None
        status = "error"
        error_type = "timeout"
    except Exception as e:
        result = None
        status = "error"
        error_type = "exception"
    end = datetime.now(timezone.utc)

    trace = {
        "tool_name": tool_name,
        "operation": operation,
        "start_time": start.isoformat(),
        "end_time": end.isoformat(),
        "status": status,
        "error_type": error_type,
        "request_id": request_id,  # if you have one
        "payload_size": len(json.dumps(kwargs)) if kwargs else None,
    }

    # Append to trace file
    with open("traces.jsonl", "a") as f:
        f.write(json.dumps(trace) + "\n")

    return result
```

## Interpreting Results

**P99 Latency**: The 99th percentile latency. This is your worst-case scenario for the slowest 1% of calls. If this is high, users will experience timeouts.

**Error Rate**: Failures / total calls. Errors above 1-2% indicate instability.

**Throughput**: Calls per second. Compare against SLO targets.

**Bottleneck Indicators**:
- High p99 + high error rate = timeout/prone operations
- High throughput + moderate p90 = healthy tool
- Low throughput + high p95 = slow but reliable

## Use Cases

- **Regressional testing**: Compare traces before/after changes
- **Capacity planning**: Identify slow tools that need optimization
- **SLO monitoring**: Track p99 against targets
- **Drift detection**: Spot performance degradation over time
- **Farm diagnostics**: Correlate builder/tester failures with tool latency

## License

MIT
