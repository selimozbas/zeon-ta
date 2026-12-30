---
title: Ultimate Smoother
---

[← All indicators](../index.md)

`zeonta.ultimate_smoother()` — Ehlers' near-zero-lag smoother: price minus its own high-pass filter.

## What it measures

John Ehlers turns the usual approach around: instead of low-passing price, he isolates the fast wiggles with a high-pass filter and subtracts them. The slow part that remains passes through with almost no delay.

## Formula

```text
US = Close - HighPass(Close, n), with a two-pole high-pass filter
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |

## Returns

| Column |
| --- |
| `USF_20` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.ultimate_smoother(df['close']).tail(3)
```

```text
date
2024-10-25    90.000407
2024-10-26    89.764001
2024-10-27    89.278697
Name: USF_20, dtype: float64
```

**Accessor form:** `df.zta.ultimate_smoother(...)`

## How to read it

Read it as a moving average that stays on top of price in a trend. On a perfectly straight line it has exactly zero lag.

## Pitfalls

Less lag means less smoothing: it is rougher than super_smoother at the same period and overshoots after a sudden jump. The first three bars simply repeat price.

## Reference

Formula source: [https://www.mesasoftware.com/papers/UltimateSmoother.pdf](https://www.mesasoftware.com/papers/UltimateSmoother.pdf)
