---
title: Derivative Oscillator
---

[← All indicators](../index.md)

`zeonta.derivative_oscillator()` — Double-smoothed RSI minus its own average, drawn as a histogram around zero.

## What it measures

Constance Brown applied the MACD histogram idea to RSI: smooth rsi twice, then subtract the result's own average. What is left is how fast smoothed momentum is changing.

## Formula

```text
S = EMA(EMA(RSI(14), 5), 3); DOSC = S - SMA(S, 9)
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `14` |
| `smooth1` | `5` |
| `smooth2` | `3` |
| `signal` | `9` |

## Returns

| Column |
| --- |
| `DOSC_14_5_3_9` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.derivative_oscillator(df['close']).tail(3)
```

```text
date
2024-10-25   -2.054991
2024-10-26   -2.250753
2024-10-27   -3.005820
Name: DOSC_14_5_3_9, dtype: float64
```

**Accessor form:** `df.zta.derivative_oscillator(...)`

## How to read it

Above zero, smoothed RSI is rising relative to its recent average; below, falling. Zero crossings and divergences against price are the two usual readings.

## Pitfalls

Four stages of smoothing cost responsiveness: 28 bars of warm-up at the defaults and a visible lag behind RSI itself. The output is in RSI points and has no fixed bounds.

## Reference

Formula source: [https://help.tc2000.com/m/69445/l/755852-derivative-oscillator](https://help.tc2000.com/m/69445/l/755852-derivative-oscillator)
