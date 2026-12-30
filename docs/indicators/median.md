---
title: Rolling Median
---

[← All indicators](../index.md)

`zeonta.median()` — The middle value of the last n bars — an average that ignores outliers.

## What it measures

An average that is decided by rank instead of size. Bad ticks and single spikes barely move it, which makes it a useful baseline for noisy series and for outlier filters together with mad.

## Formula

```text
MEDIAN = middle value of the last 30 closes (mean of the two middle ones when the length is even)
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `30` |

## Returns

| Column |
| --- |
| `MEDIAN_30` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.median(df['close']).tail(3)
```

```text
date
2024-10-25    91.10085
2024-10-26    91.01695
2024-10-27    90.91870
Name: MEDIAN_30, dtype: float64
```

**Accessor form:** `df.zta.median(...)`

## How to read it

Used like a moving average. A mean well above the median shows that a few large values are pulling the average up.

## Pitfalls

It moves in steps, and can stay at exactly the same value for several bars while price moves. It takes about half a window to notice a level shift.

## Reference

Formula source: [https://numpy.org/doc/stable/reference/generated/numpy.median.html](https://numpy.org/doc/stable/reference/generated/numpy.median.html)
