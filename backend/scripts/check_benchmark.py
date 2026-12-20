"""
Benchmark regression gate.

Usage:
    python wipit.py evaluate --json-out /tmp/current.json
    python backend/scripts/check_benchmark.py docs/benchmarks/baseline.json /tmp/current.json

Fails (exit 1) if any quality metric is worse than the committed baseline.
Latency and memory are reported but not gated (they depend on the machine).
"""
import json
import sys

# metric -> True if higher is better
QUALITY_METRICS = {
    "match_precision_percent": True,
    "match_recall_percent": True,
    "overall_accuracy_percent": True,
    "false_positive_done_rate_percent": False,
}
TOLERANCE = 0.01  # percentage points, absorbs float rounding


def main(baseline_path: str, current_path: str) -> int:
    with open(baseline_path, encoding="utf-8") as f:
        baseline = json.load(f)
    with open(current_path, encoding="utf-8") as f:
        current = json.load(f)

    regressions = []
    for metric, higher_is_better in QUALITY_METRICS.items():
        base, cur = float(baseline[metric]), float(current[metric])
        worse = cur < base - TOLERANCE if higher_is_better else cur > base + TOLERANCE
        marker = "REGRESSION" if worse else "ok"
        print(f"{metric:36s} baseline={base:7.2f}  current={cur:7.2f}  {marker}")
        if worse:
            regressions.append(metric)

    for metric in ("avg_latency_seconds", "p95_latency_seconds", "peak_memory_mb"):
        print(f"{metric:36s} baseline={baseline.get(metric)}  current={current.get(metric)}  (not gated)")

    if regressions:
        print(f"\nBenchmark regressed on: {', '.join(regressions)}")
        return 1
    print("\nNo quality regression against the baseline.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1], sys.argv[2]))
