---
title: Market Facilitation Index (BW MFI)
---

[← All indicators](../index.md)

`zeonta.market_facilitation_index()` — Price range covered per unit of volume (Bill Williams' BW MFI).

## What it measures

Bill Williams' measure of how easily the market moves: the range covered per unit of volume. It shares its initials, and nothing else, with the Money Flow Index (mfi).

## Formula

```text
BWMFI = (High - Low) / Volume
```

## Parameters

**Required inputs:** `high`, `low`, `volume`

_None._

## Returns

| Column |
| --- |
| `BWMFI` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.market_facilitation_index(df['high'], df['low'], df['volume']).tail(3)
```

```text
date
2024-10-25    0.000001
2024-10-26    0.000003
2024-10-27    0.000006
Name: BWMFI, dtype: float64
```

**Accessor form:** `df.zta.market_facilitation_index(...)`

## How to read it

Compare its change with the change in volume. Both up: a move attracting participation. Index down while volume rises (Williams' squat): heavy two-way trading without progress, often just before a break.

## Pitfalls

The absolute level is meaningless and can be extremely small, so format it accordingly. Tick volume and exchange volume give different scales. NaN on a bar with no volume.

## Reference

Formula source: [https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/market_facilitation](https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/market_facilitation)
