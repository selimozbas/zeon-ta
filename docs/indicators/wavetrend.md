---
title: WaveTrend Oscillator
---

[← All indicators](../index.md)

`zeonta.wavetrend()` — Smoothed distance of typical price from its EMA, scaled by its own mean deviation.

## What it measures

The structure of cci — distance from an average, divided by the average distance — rebuilt with exponential averages and then smoothed. The version most charts use is LazyBear's 2014 TradingView port, and this follows its formula and defaults.

## Formula

```text
AP = (High + Low + Close) / 3; ESA = EMA(AP, 10); D = EMA(|AP - ESA|, 10); CI = (AP - ESA) / (0.015 x D); WT1 = EMA(CI, 21); WT2 = SMA(WT1, 4)
```

## Parameters

**Required inputs:** `high`, `low`, `close`

| Parameter | Default |
| --- | --- |
| `channel_length` | `10` |
| `average_length` | `21` |
| `signal` | `4` |

## Returns

| Column |
| --- |
| `WT1_10_21_4` |
| `WT2_10_21_4` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.wavetrend(df['high'], df['low'], df['close']).tail(3)
```

```text
            WT1_10_21_4  WT2_10_21_4
date                                
2024-10-25   -30.423651   -32.982551
2024-10-26   -37.064401   -33.041030
2024-10-27   -45.485268   -35.737521
```

**Accessor form:** `df.zta.wavetrend(...)`

## How to read it

WT1 crossing WT2 is the usual trigger, taken more seriously beyond ±60 (or the stricter ±53 many scripts draw). Divergence between WT1 and price is read as with any oscillator.

## Pitfalls

It is unbounded, so a strong trend can hold it beyond ±60 for a long time. The levels are convention rather than derived from the formula. When price stops moving entirely the reading settles at 0 instead of amplifying floating-point residue.

## Reference

Formula source: [https://www.tradingview.com/script/cYG1lqRI-WaveTrend-LazyBear-vX-by-DGT](https://www.tradingview.com/script/cYG1lqRI-WaveTrend-LazyBear-vX-by-DGT)
