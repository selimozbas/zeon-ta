---
title: MACD-V (Volatility Normalised Momentum)
---

[← All indicators](../index.md)

`zeonta.macdv()` — MACD divided by ATR, so one reading means the same on every market.

## What it measures

macd is measured in price units, so its values mean something different on every symbol and in every volatility regime. ppo fixes the first problem by dividing by price; Alex Spiroglou's MACD-V fixes both by dividing by ATR.

## Formula

```text
MACDV = (EMA(Close, 12) - EMA(Close, 26)) / ATR(26) x 100; Signal = EMA(MACDV, 9); Histogram = MACDV - Signal
```

## Parameters

**Required inputs:** `high`, `low`, `close`

| Parameter | Default |
| --- | --- |
| `fast` | `12` |
| `slow` | `26` |
| `signal` | `9` |

## Returns

| Column |
| --- |
| `MACDV_12_26_9` |
| `MACDVs_12_26_9` |
| `MACDVh_12_26_9` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.macdv(df['high'], df['low'], df['close']).tail(3)
```

```text
            MACDV_12_26_9  MACDVs_12_26_9  MACDVh_12_26_9
date                                                     
2024-10-25     -34.964899      -32.669123       -2.295776
2024-10-26     -42.345746      -34.604447       -7.741299
2024-10-27     -51.488860      -37.981330      -13.507530
```

**Accessor form:** `df.zta.macdv(...)`

## How to read it

Crossovers work as in macd. Because the scale is now comparable, fixed levels become usable: Spiroglou treats ±50 as the edge of a neutral range and ±150 as an extreme.

## Pitfalls

The slow length sets both the slow EMA and the ATR. Dividing by ATR means a burst of volatility alone pulls the line toward zero even if the trend continues. NaN when ATR is exactly 0.

## Reference

Formula source: [https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/macd-v](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/macd-v)
