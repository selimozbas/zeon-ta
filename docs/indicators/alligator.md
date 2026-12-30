---
title: Williams Alligator
---

[← All indicators](../index.md)

`zeonta.alligator()` — Three displaced smoothed averages; spread apart in a trend, tangled in a range.

## What it measures

Three smoothed averages of the median price, each displaced to the right so price has to move decisively to get clear of them. Bill Williams described the tangle and spread of the lines as a sleeping and a feeding alligator.

## Formula

```text
Jaw = SMMA(Median, 13) drawn 8 bars ahead; Teeth = SMMA(Median, 8) drawn 5 ahead; Lips = SMMA(Median, 5) drawn 3 ahead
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
| `ALLIGATORj_13_8_5` |
| `ALLIGATORt_13_8_5` |
| `ALLIGATORl_13_8_5` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.alligator(df['high'], df['low']).tail(3)
```

```text
            ALLIGATORj_13_8_5  ALLIGATORt_13_8_5  ALLIGATORl_13_8_5
date                                                               
2024-10-25          91.423460          91.120433          90.491928
2024-10-26          91.421859          90.935210          90.435103
2024-10-27          91.391085          90.747484          90.492452
```

**Accessor form:** `df.zta.alligator(...)`

## How to read it

Lines intertwined: no trend, stay out. Lips above teeth above jaw with price above all three: uptrend; the reverse order: downtrend. The lines closing up again ends the trade.

## Pitfalls

Displacement adds delay on top of the averages' own lag, so it recognises trends late by design. Values are returned where the chart draws them, which only looks back; pass zero shifts to compare with TA-Lib's undisplaced output.

## Reference

Formula source: [https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/alligator](https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/alligator)
