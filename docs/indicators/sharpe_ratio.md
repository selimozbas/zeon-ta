---
title: Rolling Sharpe Ratio
---

[← All indicators](../index.md)

`zeonta.sharpe_ratio()` — Rolling reward-to-risk: mean excess return over its standard deviation, annualised.

## What it measures

Reward per unit of risk over a rolling window. Applied to a price it describes how smooth the recent trend was; applied to an equity curve it shows whether a strategy's edge is holding up.

## Formula

```text
SHARPE = sqrt(252) x mean(r - rf) / stdev(r - rf), over 20 simple returns, sample standard deviation
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |
| `risk_free` | `0.0` |
| `annualization` | `252.0` |

## Returns

| Column |
| --- |
| `SHARPE_20` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.sharpe_ratio(df['close']).tail(3)
```

```text
date
2024-10-25   -0.456568
2024-10-26   -1.879155
2024-10-27   -2.887577
Name: SHARPE_20, dtype: float64
```

**Accessor form:** `df.zta.sharpe_ratio(...)`

## How to read it

Positive means the window earned more than the risk-free rate. Compare a series with itself over time, or strategies over the same dates and the same length.

## Pitfalls

Twenty returns give a very noisy estimate: values of ±5 are ordinary at the default length. risk_free is per bar, not per year. A window with no variation at all is NaN.

## Reference

Formula source: [https://web.stanford.edu/~wfsharpe/art/sr/sr.htm](https://web.stanford.edu/~wfsharpe/art/sr/sr.htm)
