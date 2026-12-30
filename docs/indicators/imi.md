---
title: Intraday Momentum Index (IMI)
---

[← All indicators](../index.md)

`zeonta.imi()` — RSI built from open-to-close bodies instead of close-to-close changes.

## What it measures

Tushar Chande's cross between rsi and candlestick analysis: the RSI ratio, computed from bar bodies instead of close-to-close changes. It answers whether buyers or sellers have been winning after the open.

## Formula

```text
IMI = 100 x sum(Close - Open on up bars) / sum(|Close - Open|), over 14 bars
```

## Parameters

**Required inputs:** `open`, `close`

| Parameter | Default |
| --- | --- |
| `length` | `14` |

## Returns

| Column |
| --- |
| `IMI_14` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.imi(df['open'], df['close']).tail(3)
```

```text
date
2024-10-25    39.041379
2024-10-26    34.800000
2024-10-27    31.999729
Name: IMI_14, dtype: float64
```

**Accessor form:** `df.zta.imi(...)`

## How to read it

Above 70 and below 30 are read as overbought and oversold, as with RSI. It is most informative where it disagrees with RSI — for example a rise made entirely of opening gaps leaves IMI low.

## Pitfalls

It uses plain sums rather than Wilder's smoothing, so one large body jumps in and, 14 bars later, jumps out. In 24-hour markets with no gaps it carries much the same information as RSI.

## Reference

Formula source: [https://ta-lib.org/functions/imi.html](https://ta-lib.org/functions/imi.html)
