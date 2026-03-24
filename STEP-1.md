# Step 1: Core: Create main CLI tool

**File to create:** `main.py`
**Estimated size:** ~120 lines

## Instructions

Write a Python script that: Write a Python script that implements a CLI tool for profiling agent tool performance. The tool should:
1. Accept a directory or stream of trace JSONL files as input
2. Parse the JSONL files to extract tool call data
3. Calculate latency distributions, throughput, queueing time, and error rates by tool and operation
4. Output a summary report with performance metrics
5. Include command-line arguments for input path, output format, and filtering options

## Verification

Run: `python3 main.py --help`
