---
title: Rolling Percent Rank
---

[← All indicators](../index.md)

`zeonta.percent_rank()` — The share of the previous n bars that sat below the current one, 0-100.

## What it measures

Puts any series on a 0-100 scale of how high the current reading is compared with its own recent past. It is the third component of connors_rsi, available here on its own.

## Formula

```text
PERCENTRANK = 100 x (number of the previous n values below the current one) / n
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `100` |

## Returns

| Column |
| --- |
| `PERCENTRANK_100` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.percent_rank(df['close']).tail(3)
```

```text
date
2024-10-25    4.0
2024-10-26    0.0
2024-10-27    0.0
Name: PERCENTRANK_100, dtype: float64
```

**Accessor form:** `df.zta.percent_rank(...)`

## How to read it

100 means higher than everything in the window, 0 that nothing was lower. Applied to ATR or bandwidth it gives the familiar volatility-rank filter.

## Pitfalls

Only order counts: a record by a hair and a record by a mile both read 100. Ties do not count and the bar is not compared with itself; definitions that differ on either point read slightly higher.

## Reference

Formula source: [https://ta-lib.org/functions/percentrank.html](https://ta-lib.org/functions/percentrank.html)
