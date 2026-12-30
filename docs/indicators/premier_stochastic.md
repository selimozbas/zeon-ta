---
title: Premier Stochastic Oscillator (PSO)
---

[← All indicators](../index.md)

`zeonta.premier_stochastic()` — Fast stochastic, double-smoothed and squashed into -1..+1 for sharper extremes.

## What it measures

Lee Leibfarth centres a short fast stochastic on zero, smooths it twice, and passes it through a sigmoid. Like ift_rsi, the squashing step pushes readings toward the extremes and shortens the time spent in between.

## Formula

```text
S = EMA(EMA(0.1 x (%K(8) - 50), 5), 5); PSO = (exp(S) - 1) / (exp(S) + 1)
```

## Parameters

**Required inputs:** `high`, `low`, `close`

| Parameter | Default |
| --- | --- |
| `length` | `8` |
| `smooth` | `5` |

## Returns

| Column |
| --- |
| `PSO_8_5` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.premier_stochastic(df['high'], df['low'], df['close']).tail(3)
```

```text
date
2024-10-25   -0.673574
2024-10-26   -0.741112
2024-10-27   -0.807047
Name: PSO_8_5, dtype: float64
```

**Accessor form:** `df.zta.premier_stochastic(...)`

## How to read it

The article uses two pairs of levels: ±0.9 (outer) and ±0.2 (inner). A cross back inside the outer level is the early signal, a cross of the inner level the later confirmation.

## Pitfalls

The sigmoid makes ordinary strong momentum look like an extreme. The published code asks for a Period of 25 and smooths by its square root; smooth here is the EMA length itself, so 25 there is 5 here.

## Reference

Formula source: [https://ta-lib.org/functions/pso.html](https://ta-lib.org/functions/pso.html)
