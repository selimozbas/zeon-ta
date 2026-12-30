---
title: Average Daily Range (ADR)
---

[← All indicators](../index.md)

`zeonta.adr()` — Average high-low range, ignoring overnight gaps.

## What it measures

How far a symbol usually travels within one bar. It leaves out the gap from the previous close, which is precisely what atr adds.

## Formula

```text
ADR = SMA(High - Low, 14)
```

## Parameters

**Required inputs:** `high`, `low`

| Parameter | Default |
| --- | --- |
| `length` | `14` |

## Returns

| Column |
| --- |
| `ADR_14` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.adr(df['high'], df['low']).tail(3)
```

```text
date
2024-10-25    1.394214
2024-10-26    1.422871
2024-10-27    1.473493
Name: ADR_14, dtype: float64
```

**Accessor form:** `df.zta.adr(...)`

## How to read it

Commonly used for intraday planning: if most of the average range is already used up, a further move of the same size is less likely. Comparing ADR with ATR shows how much of a symbol's volatility happens overnight.

## Pitfalls

It understates the risk of holding a position overnight, because gaps are excluded; use atr for stops held between sessions. It is in price units, so divide by price to compare symbols.

## Reference

Formula source: [https://help.tc2000.com/m/69445/l/1993818-average-daily-range-adr](https://help.tc2000.com/m/69445/l/1993818-average-daily-range-adr)
