---
title: Schaff Trend Cycle (STC)
---

[← All indicators](../index.md)

`zeonta.stc()` — A double-smoothed stochastic of the MACD line: trend read on a 0-100 cycle scale.

## What it measures

Doug Schaff ran the MACD line through a double-smoothed stochastic to get a trend indicator with fixed 0-100 bounds that turns earlier than a MACD crossover. This follows the EasyLanguage source he published in 2008, where many ports differ in smoothing or in how they treat a window with no range.

## Formula

```text
MACD line -> 10-bar stochastic -> smooth by half -> 10-bar stochastic -> smooth by half
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `fast` | `23` |
| `slow` | `50` |
| `cycle` | `10` |

## Returns

| Column |
| --- |
| `STC_23_50_10` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.stc(df['close']).tail(3)
```

```text
date
2024-10-25    5.159620
2024-10-26    2.579810
2024-10-27    1.289905
Name: STC_23_50_10, dtype: float64
```

**Accessor form:** `df.zta.stc(...)`

## How to read it

Turning up through 25 is read as the start of an up-leg, turning down through 75 as the start of a down-leg. In a persistent trend it sits at 0 or 100, which means the trend is still running rather than overbought.

## Pitfalls

Each stochastic rescales to its own 10-bar window, so a tiny wobble in the MACD line can swing the output across the full range. It tells direction, not strength. The default needs 67 bars of warm-up.

## Reference

Formula source: [https://web.archive.org/web/20090418215759/http://mediaserver.fxstreet.com/Reports/99afdb5f-d41d-4a2c-802c-f5d787df886c/ebfbf387-4b27-4a0f-848c-039f4ab77c00.pdf](https://web.archive.org/web/20090418215759/http://mediaserver.fxstreet.com/Reports/99afdb5f-d41d-4a2c-802c-f5d787df886c/ebfbf387-4b27-4a0f-848c-039f4ab77c00.pdf)
