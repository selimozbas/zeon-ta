---
title: Rolling Sortino Ratio
---

[← All indicators](../index.md)

`zeonta.sortino_ratio()` — Sharpe's ratio with only the downside counted as risk.

## What it measures

sharpe_ratio with a narrower idea of risk: only returns below a minimum acceptable return count. It stops a strategy from being penalised for occasional large gains.

## Formula

```text
SORTINO = sqrt(252) x mean(r - mar) / sqrt(mean(min(r - mar, 0)^2)), over 20 simple returns
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |
| `mar` | `0.0` |
| `annualization` | `252.0` |

## Returns

| Column |
| --- |
| `SORTINO_20` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.sortino_ratio(df['close']).tail(3)
```

```text
date
2024-10-25   -0.733029
2024-10-26   -2.760189
2024-10-27   -4.082194
Name: SORTINO_20, dtype: float64
```

**Accessor form:** `df.zta.sortino_ratio(...)`

## How to read it

Read it like the Sharpe ratio. A Sortino much higher than the Sharpe ratio means most of the variation was on the upside.

## Pitfalls

With few losing bars in the window the denominator is tiny and the ratio explodes; with none it is undefined and returned as NaN. Some tools divide by the number of losing bars instead of all bars, which gives different figures.

## Reference

Formula source: [https://ta-lib.org/functions/sortino.html](https://ta-lib.org/functions/sortino.html)
