---
title: Sine Weighted Moving Average
---

[← All indicators](../index.md)

`zeonta.sinwma()` — A moving average weighted by a half sine wave, heaviest in the middle of the window.

## What it measures

A symmetric weighted average whose weights follow half a sine wave, rising smoothly to the middle of the window and falling again. It is the rounded relative of trima's straight-sided triangle.

## Formula

```text
SINWMA = sum(sin(k x pi / (n + 1)) x Close[k]) / sum(sin(k x pi / (n + 1))), k = 1..n
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `14` |

## Returns

| Column |
| --- |
| `SINWMA_14` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.sinwma(df['close']).tail(3)
```

```text
date
2024-10-25    90.769070
2024-10-26    90.617081
2024-10-27    90.428665
Name: SINWMA_14, dtype: float64
```

**Accessor form:** `df.zta.sinwma(...)`

## How to read it

Used like any moving average for trend direction and as support or resistance, where a smoother line than an SMA of the same length is wanted.

## Pitfalls

The newest bar carries almost the least weight, so the line is smooth but not quick: its lag is the same (n - 1) / 2 bars as an SMA.

## Reference

Formula source: [https://github.com/xgboosted/pandas-ta-classic/blob/main/pandas_ta_classic/overlap/sinwma.py](https://github.com/xgboosted/pandas-ta-classic/blob/main/pandas_ta_classic/overlap/sinwma.py)
