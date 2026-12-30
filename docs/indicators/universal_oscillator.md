---
title: Universal Oscillator
---

[← All indicators](../index.md)

`zeonta.universal_oscillator()` — Ehlers' whitened, super-smoothed momentum, auto-scaled to swing between -1 and +1.

## What it measures

John Ehlers' 'Whiter Is Brighter' design: whiten the price spectrum with a two-bar difference so no wavelength dominates, super-smooth away what is shorter than the band edge, and let an automatic gain control scale the result to ±1.

## Formula

```text
WN = (Close - Close[2]) / 2; Filt = SuperSmoother(WN, 20); Peak = max(0.991 x Peak[1], |Filt|); UNIOSC = Filt / Peak
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |

## Returns

| Column |
| --- |
| `UNIOSC_20` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.universal_oscillator(df['close']).tail(3)
```

```text
date
2024-10-25   -0.504744
2024-10-26   -0.501078
2024-10-27   -0.724500
Name: UNIOSC_20, dtype: float64
```

**Accessor form:** `df.zta.universal_oscillator(...)`

## How to read it

The zero crossing is the signal in Ehlers' article. The gain control makes readings comparable across symbols and over time.

## Pitfalls

The scale is relative to a slowly decaying recent peak: after a shock, ordinary swings look small for a long time (0.991 per bar halves in about 77 bars). The first readings after warm-up are exaggerated because the peak is still young.

## Reference

Formula source: [https://traders.com/Documentation/FEEDbk_docs/2015/01/TradersTips.html](https://traders.com/Documentation/FEEDbk_docs/2015/01/TradersTips.html)
