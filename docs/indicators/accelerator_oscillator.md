---
title: Accelerator/Decelerator Oscillator (AC)
---

[← All indicators](../index.md)

`zeonta.accelerator_oscillator()` — The Awesome Oscillator minus its own average — momentum's rate of change.

## What it measures

Bill Williams' argument is that momentum changes before price does, and that the speed of momentum changes before momentum does. awesome_oscillator measures the first; this subtracts the AO's own 5-bar average to measure the second.

## Formula

```text
AO = SMA(Median, 5) - SMA(Median, 34); AC = AO - SMA(AO, 5)
```

## Parameters

**Required inputs:** `high`, `low`

| Parameter | Default |
| --- | --- |
| `fast` | `5` |
| `slow` | `34` |
| `signal` | `5` |

## Returns

| Column |
| --- |
| `AC_5_34_5` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.accelerator_oscillator(df['high'], df['low']).tail(3)
```

```text
date
2024-10-25   -0.030169
2024-10-26    0.121364
2024-10-27    0.090657
Name: AC_5_34_5, dtype: float64
```

**Accessor form:** `df.zta.accelerator_oscillator(...)`

## How to read it

Above zero, momentum is running ahead of its recent average; below, behind it. Williams reads consecutive rising or falling bars rather than the zero crossing itself: two rising bars above zero, or three below it, are his buy condition.

## Pitfalls

It is a difference of a difference, so it is noisy and flips often in a quiet market. Values are in price units and cannot be compared across symbols.

## Reference

Formula source: [https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/ao](https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/ao)
