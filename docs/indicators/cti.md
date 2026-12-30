---
title: Correlation Trend Indicator (CTI)
---

[← All indicators](../index.md)

`zeonta.cti()` — Correlation of price with a rising line: +1 is a clean uptrend, -1 a clean downtrend.

## What it measures

John Ehlers' answer to 'is this a trend?': compare price with the ideal trend, a straight line, and report the correlation. Slope does not matter, only how closely price follows one direction.

## Formula

```text
CTI = Pearson correlation of the last 20 closes with a rising straight line
```

## Parameters

**Required inputs:** `close`

| Parameter | Default |
| --- | --- |
| `length` | `20` |

## Returns

| Column |
| --- |
| `CTI_20` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.cti(df['close']).tail(3)
```

```text
date
2024-10-25   -0.258569
2024-10-26   -0.398799
2024-10-27   -0.511036
Name: CTI_20, dtype: float64
```

**Accessor form:** `df.zta.cti(...)`

## How to read it

Near +1 is a clean uptrend, near -1 a clean downtrend, near 0 sideways or oscillating. Ehlers suggests matching the length to the intended holding period: about 20 bars for a month, 40 to 60 for a quarter.

## Pitfalls

A tiny but steady drift scores as highly as a powerful rally, so pair it with a measure of size. The lag is about half the length.

## Reference

Formula source: [https://www.mesasoftware.com/papers/CORRELATION%20AS%20A%20TREND%20INDICATOR.pdf](https://www.mesasoftware.com/papers/CORRELATION%20AS%20A%20TREND%20INDICATOR.pdf)
