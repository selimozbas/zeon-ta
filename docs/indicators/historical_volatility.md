---
title: Historical Volatility (HV)
---

[← All indicators](../index.md)

`zeonta.historical_volatility()` — Annualised close-to-close volatility: the standard deviation of log returns.

## What it measures

The textbook close-to-close estimate of realised volatility, annualised and in percent — the number that gets compared with an option's implied volatility.

## Formula

```text
HV = 100 x sqrt(252) x stdev(ln(Close / Close[1]), 20), sample standard deviation
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |
| `annualization` | `252.0` |

## Returns

| Column |
| --- |
| `HV_20` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.historical_volatility(df['close']).tail(3)
```

```text
date
2024-10-25    10.715360
2024-10-26    11.317576
2024-10-27    11.465617
Name: HV_20, dtype: float64
```

**Accessor form:** `df.zta.historical_volatility(...)`

## How to read it

A reading of 20 means that, at the recent pace, a year's returns would have a standard deviation of about 20%. Compare it with the symbol's own past or with implied volatility rather than with a fixed level.

## Pitfalls

It only sees closes; parkinson_volatility and its relatives extract more from the same bars. The annualisation factor assumes 252 daily bars a year: pass 365 for daily crypto data, or your own bar count for intraday data.

## Reference

Formula source: [https://ta-lib.org/functions/hv.html](https://ta-lib.org/functions/hv.html)
