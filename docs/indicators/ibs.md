---
title: Internal Bar Strength (IBS)
---

[← All indicators](../index.md)

`zeonta.ibs()` — Where the close sits inside its own bar, from 0 (the low) to 1 (the high).

## What it measures

The position of the close inside its own bar, and nothing else: no look-back, no smoothing. It is the simplest form of a stochastic, and it has been studied mainly as a next-day mean-reversion signal on equity index ETFs.

## Formula

```text
IBS = (Close - Low) / (High - Low)
```

## Parameters

**Required inputs:** `high`, `low`, `close`

_None._

## Returns

| Column |
| --- |
| `IBS` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.ibs(df['high'], df['low'], df['close']).tail(3)
```

```text
date
2024-10-25    0.311965
2024-10-26    0.020073
2024-10-27    0.261502
Name: IBS, dtype: float64
```

**Accessor form:** `df.zta.ibs(...)`

## How to read it

Below 0.2 the bar closed near its low, above 0.8 near its high. The published studies found weak closes followed by better-than-average next-day returns, and strong closes by worse.

## Pitfalls

One bar is very little evidence, and the documented effect is specific to index ETFs on daily bars. Trading it means trading often, so costs decide the result. A bar with no range reads 0.5.

## Reference

Formula source: [https://arxiv.org/abs/2306.12434](https://arxiv.org/abs/2306.12434)
