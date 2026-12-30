---
title: Rolling Maximum Drawdown
---

[← All indicators](../index.md)

`zeonta.max_drawdown()` — The deepest peak-to-trough fall inside each rolling window, in percent.

## What it measures

The worst fall a holder could have suffered inside the window, buying at its highest point and selling at the lowest point after it. drawdown measures the current distance from the all-time high instead.

## Formula

```text
MAXDD = 100 x max((peak - Close) / peak) over 14 bars, with the peak restarting in each window
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `14` |

## Returns

| Column |
| --- |
| `MAXDD_14` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.max_drawdown(df['close']).tail(3)
```

```text
date
2024-10-25    2.995786
2024-10-26    3.442500
2024-10-27    4.132452
Name: MAXDD_14, dtype: float64
```

**Accessor form:** `df.zta.max_drawdown(...)`

## How to read it

Reported as a positive percentage: 12 means a 12% fall. Set the length to the whole series to get the single maximum drawdown figure of a performance report.

## Pitfalls

Longer windows can only show equal or larger values, so compare only equal lengths. A high that has just left the window no longer counts, which can make the reading drop suddenly without any recovery.

## Reference

Formula source: [https://arxiv.org/abs/1404.7493](https://arxiv.org/abs/1404.7493)
