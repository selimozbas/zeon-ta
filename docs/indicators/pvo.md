---
title: Percentage Volume Oscillator (PVO)
---

[← All indicators](../index.md)

`zeonta.pvo()` — PPO applied to volume: is participation expanding or drying up?

## What it measures

ppo computed on volume. It says whether recent participation is above or below its longer-term norm, in percent, so it is comparable between a small stock and a large one.

## Formula

```text
PVO = 100 x (EMA(Volume, 12) - EMA(Volume, 26)) / EMA(Volume, 26); Signal = EMA(PVO, 9); Histogram = PVO - Signal
```

## Parameters

**Required inputs:** `volume`

| Parameter | Default |
| --- | --- |
| `fast` | `12` |
| `slow` | `26` |
| `signal` | `9` |

## Returns

| Column |
| --- |
| `PVO_12_26_9` |
| `PVOs_12_26_9` |
| `PVOh_12_26_9` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.pvo(df['volume']).tail(3)
```

```text
            PVO_12_26_9  PVOs_12_26_9  PVOh_12_26_9
date                                               
2024-10-25     0.249284     -4.371199      4.620483
2024-10-26    -2.345859     -3.966131      1.620272
2024-10-27    -6.210236     -4.414952     -1.795284
```

**Accessor form:** `df.zta.pvo(...)`

## How to read it

Use it to confirm price: a breakout with PVO rising above zero has participation behind it, one with PVO falling does not.

## Pitfalls

Volume does not trend the way price does, so crossovers come often and divergences mean little. Holidays, index rebalances and expiry days leave marks that have nothing to do with the symbol. NaN if there has been no volume at all.

## Reference

Formula source: [https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/percentage-volume-oscillator-pvo](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/percentage-volume-oscillator-pvo)
