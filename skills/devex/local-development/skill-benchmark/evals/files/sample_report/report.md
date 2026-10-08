# Benchmark report: reviewer-prompt-trim

Task: review a fixed 400-line diff. Variant A = current reviewer, Variant B = trimmed reviewer prompt. Runs: A=3, B=3 (B run 2 excluded).

## Excluded Runs

| Run | Reason |
|---|---|
| B r2 | ended_in_api_error |

## Changed Component(s): reviewer

| Metric | A | B | Winner |
|---|---|---|---|
| Est. cost (USD) | 1.42 (1.10–1.95) | 1.18 (0.98–1.60) | ~B |
| Wall-clock (min) | 11 (9–14) | 11 (10–13) | Tie |
| Output tokens | 9.1K (8.0K–12K) | 7.9K (7.5K–8.8K) | **B** |

## Judge

| Dimension | A | B |
|---|---|---|
| correctness | 4.3 | 4.0 |
| completeness | 4.0 | 3.5 |

Judge preference: A 2, B 0 (B has 2 valid runs).
