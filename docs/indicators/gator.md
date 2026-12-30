---
title: Gator Oscillator
---

[← All indicators](../index.md)

`zeonta.gator()` — How far apart the Alligator's lines are, as a two-sided histogram.

## What it measures

Turns the spacing of the alligator's three lines into a two-sided histogram, so convergence and divergence can be read at a glance instead of being judged from three curves.

## Formula

```text
Upper = |Jaw - Teeth|; Lower = -|Teeth - Lips|, between the displaced Alligator lines
```

## Parameters

**Required inputs:** `high`, `low`

| Parameter | Default |
| --- | --- |
| `jaw` | `13` |
| `teeth` | `8` |
| `lips` | `5` |
| `jaw_shift` | `8` |
| `teeth_shift` | `5` |
| `lips_shift` | `3` |

## Returns

| Column |
| --- |
| `GATORu_13_8_5` |
| `GATORl_13_8_5` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.gator(df['high'], df['low']).tail(3)
```

```text
            GATORu_13_8_5  GATORl_13_8_5
date                                    
2024-10-25       0.303027      -0.628504
2024-10-26       0.486649      -0.500107
2024-10-27       0.643602      -0.255031
```

**Accessor form:** `df.zta.gator(...)`

## How to read it

Both bars growing: the trend is developing (the Alligator eats). Growing in opposite ways: it is waking or getting full. Both shrinking: it is falling asleep.

## Pitfalls

It has no direction — the absolute values look the same in an uptrend and a downtrend. It inherits all of the Alligator's delay, and its bars are in price units.

## Reference

Formula source: [https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/go](https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/go)
