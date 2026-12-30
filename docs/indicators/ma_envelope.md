---
title: Moving Average Envelope
---

[← All indicators](../index.md)

`zeonta.ma_envelope()` — Two bands a fixed percentage above and below a moving average.

## What it measures

The oldest kind of price band: a moving average with a copy shifted up and down by a fixed percentage. bbands and keltner replaced the fixed width with one that follows volatility.

## Formula

```text
Middle = MA(Close, 20); Upper = Middle x (1 + p/100); Lower = Middle x (1 - p/100)
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |
| `percent` | `10.0` |
| `mode` | `'sma'` |

## Returns

| Column |
| --- |
| `ENVL_20_10.0` |
| `ENVM_20_10.0` |
| `ENVU_20_10.0` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.ma_envelope(df['close']).tail(3)
```

```text
            ENVL_20_10.0  ENVM_20_10.0  ENVU_20_10.0
date                                                
2024-10-25     81.632781     90.703090     99.773399
2024-10-26     81.562405     90.624895     99.687385
2024-10-27     81.454122     90.504580     99.555038
```

**Accessor form:** `df.zta.ma_envelope(...)`

## How to read it

A close outside the envelope means price is unusually far from its average — the start of a strong move in a trending market, an overextension in a ranging one.

## Pitfalls

The width never adapts, so it has to be chosen per symbol and timeframe and revisited when volatility changes. The 10% default is far too wide for most currencies and too narrow for many small stocks.

## Reference

Formula source: [https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/moving-average-envelopes](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/moving-average-envelopes)
