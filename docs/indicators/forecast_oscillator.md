---
title: Forecast Oscillator (FOSC)
---

[← All indicators](../index.md)

`zeonta.forecast_oscillator()` — How far price landed from yesterday's linear-regression forecast, in percent.

## What it measures

Fits a straight line to the previous closes, extends it to the current bar, and reports how wrong that forecast was as a percentage of price. The forecast never sees the bar it is judged against.

## Formula

```text
FOSC = 100 x (Close - TSF[1 bar ago]) / Close, where TSF extends a 5-bar regression line one bar ahead
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `5` |

## Returns

| Column |
| --- |
| `FOSC_5` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.forecast_oscillator(df['close']).tail(3)
```

```text
date
2024-10-25   -0.813619
2024-10-26   -1.776950
2024-10-27   -1.210063
Name: FOSC_5, dtype: float64
```

**Accessor form:** `df.zta.forecast_oscillator(...)`

## How to read it

Near zero, price is behaving as its own recent line predicted. Persistently positive means price keeps beating the forecast — an accelerating move; a change of sign after a long one-sided run warns of a turn.

## Pitfalls

With the default 5-bar window it reacts to every wiggle and is usually smoothed or used with a longer length. The similarly named Chande Forecast Oscillator on some platforms compares price with the same bar's regression value and gives different numbers.

## Reference

Formula source: [https://ta-lib.org/functions/fosc.html](https://ta-lib.org/functions/fosc.html)
