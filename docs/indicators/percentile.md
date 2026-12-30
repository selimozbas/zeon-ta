---
title: Rolling Percentile
---

[← All indicators](../index.md)

`zeonta.percentile()` — The value below which a chosen share of the last n bars falls (nearest rank).

## What it measures

Returns the level that a chosen share of the recent values did not exceed. It is mostly used on other indicators, to replace a fixed threshold with one that adapts to the symbol.

## Formula

```text
PERCENTILE = value at rank ceil(q / 100 x n) of the sorted last n values (nearest rank)
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `100` |
| `q` | `50.0` |

## Returns

| Column |
| --- |
| `PERCENTILE_100_50.0` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.percentile(df['close']).tail(3)
```

```text
date
2024-10-25    92.4139
2024-10-26    92.4094
2024-10-27    92.3448
Name: PERCENTILE_100_50.0, dtype: float64
```

**Accessor form:** `df.zta.percentile(...)`

## How to read it

For example, percentile(atr, 100, 90) is the level ATR stayed at or below 90% of the time lately; ATR above it marks unusually high volatility.

## Pitfalls

There are several percentile definitions. This one always returns an actual value from the window, while NumPy and pandas interpolate by default. Extreme percentiles of a short window rest on just one or two bars.

## Reference

Formula source: [https://en.wikipedia.org/wiki/Percentile](https://en.wikipedia.org/wiki/Percentile)
