---
title: Chande Kroll Stop
---

[← All indicators](../index.md)

`zeonta.chande_kroll_stop()` — ATR stops off the recent high and low, held at their extreme over a second window.

## What it measures

A two-stage volatility stop. The first stage is what chandelier_exit computes; the second keeps the most protective of the last few stops, so one wide bar does not immediately loosen it.

## Formula

```text
HighStop = highest(highest(High, 10) - m x ATR(10), 9); LowStop = lowest(lowest(Low, 10) + m x ATR(10), 9)
```

## Parameters

**Required inputs:** `high`, `low`, `close`

| Parameter | Default |
| --- | --- |
| `length` | `10` |
| `multiplier` | `1.0` |
| `stop_length` | `9` |

## Returns

| Column |
| --- |
| `CKSPH_10_1.0_9` |
| `CKSPL_10_1.0_9` |

## Usage

Examples run against the 300-bar OHLCV fixture in `tests/data/ohlcv.csv`, loaded as `df`. The output shown is the real output.

```python
import pandas as pd
import zeonta

df = pd.read_csv('tests/data/ohlcv.csv', parse_dates=['date']).set_index('date')
```

```python
zeonta.chande_kroll_stop(df['high'], df['low'], df['close']).tail(3)
```

```text
            CKSPH_10_1.0_9  CKSPL_10_1.0_9
date                                      
2024-10-25       91.735292       90.187878
2024-10-26       91.735292       90.176350
2024-10-27       91.735292       89.353705
```

**Accessor form:** `df.zta.chande_kroll_stop(...)`

## How to read it

Price above both lines is read as bullish and below both as bearish; between them there is no clear side. The lines crossing marks a possible change of trend.

## Pitfalls

Platforms attach the names long stop and short stop to opposite lines, so the columns here say how each line is built instead. Check the settings when comparing charts: 10/1/9 is the common default, while the book's own are usually reported with a multiplier of 3 and a second window of 20.

## Reference

Formula source: [https://www.tradingview.com/support/solutions/43000589105-chande-kroll-stop/](https://www.tradingview.com/support/solutions/43000589105-chande-kroll-stop/)
