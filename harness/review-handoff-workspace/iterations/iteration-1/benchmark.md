# Benchmark — x442-review-handoff

- executor model: `claude-opus-5-6`
- timestamp: 2026-12-24T19:14:28Z
- evals: clean, defect, unneeded
- runs per configuration: 1

## Pass rate (across all runs)

| configuration | mean | stddev | min | max |
| --- | --- | --- | --- | --- |
| with_skill | 1.00 | 0.00 | 1.00 | 1.00 |
| without_skill | 0.50 | 0.14 | 0.33 | 0.67 |
| **delta** | **+0.50** | | | |

## Per-eval pass rate (mean)

| eval | with_skill | without_skill | delta |
| --- | --- | --- | --- |
| clean | 1.00 | 0.67 | +0.33 |
| defect | 1.00 | 0.33 | +0.67 |
| unneeded | 1.00 | 0.50 | +0.50 |
