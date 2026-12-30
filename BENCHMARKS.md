# Performance

zeon-ta is built on NumPy, pandas and PyWavelets — no build step, every
dependency ships prebuilt wheels. This page answers the question that
raises: is it actually fast enough? Numbers below are real, reproducible
measurements, not estimates.

## Methodology

`benchmarks/run.py` times every registered indicator, called with its
default parameters, against a deterministic synthetic OHLCV series (a seeded
random walk with realistic high/low/open ordering — no zero-range bars). Each
indicator is timed once per size with `time.perf_counter`; sizes tested are
10,000, 100,000 and 1,000,000 bars.

Indicators that re-fit or re-scan a whole rolling window on every bar
(entropy, fractal, regime-switching, EMD and wavelet tools) cost far more
than one pass over the data — `O(n * window^2)` for the entropy family —
so the script marks anything slower than 0.1 s at 10,000 bars as **heavy**
and times it only up to 100,000 bars. Timing them at 1M bars would take
hours and say nothing new.

```bash
python benchmarks/run.py                  # all three sizes
python benchmarks/run.py --sizes 100000   # a single size, for a quicker pass
```

Measured on: Apple M5, Python 3.12, NumPy 2.5.3, pandas 3.0.6, macOS.
Your numbers will differ by hardware, but the relative shape — which
indicators are cheap, which are expensive, and why — will not.

## Headline numbers

All 172 registered indicators, in two tiers.

**158 standard indicators** — the moving averages, oscillators, trend,
volume, volatility and statistics tools that make a single pass over the
data:

- At **10,000 bars** every one finishes in **under 13 ms**.
- At **1,000,000 bars** (roughly 2,700 years of daily data, or ~2 years of
  minute bars): **150 of 158 finish in under half a second, 155 in under a
  second**. The slowest are `klinger_volume_oscillator` (1.23 s),
  `percentile` (1.18 s) and `cdar` (1.06 s); the stateful recursions (`adx`, `parabolic_sar`, `supertrend`,
  `kama`) stay well under a second.
- All of them scale linearly — 10× the bars costs ~10× the time, no
  quadratic blowups (spot-checked again at 2,000,000 bars).

**14 heavy indicators** — rolling-window model fits and complexity
measures, timed at 100,000 bars:

| Indicator | 10,000 bars | 100,000 bars |
|---|---|---|
| `multiscale_entropy` | 4.5 s | 43 s |
| `approximate_entropy` | 2.9 s | 30 s |
| `sample_entropy` | 2.8 s | 28 s |
| `markov_regime_switching` | 1.9 s | 19 s |
| `emd_imf1` | 1.9 s | 19 s |
| `higuchi_fractal_dimension` | 1.5 s | 15 s |
| `hurst_exponent` | 1.4 s | 13 s |
| `multifractal_dfa` | 0.9 s | 9.3 s |
| `dfa` | 0.42 s | 4.3 s |
| `permutation_entropy` | 0.33 s | 3.4 s |
| `wavelet_variance` | 0.24 s | 2.5 s |
| `kl_divergence` | 0.24 s | 2.5 s |
| `wavelet_denoise` | 0.19 s | 2.0 s |
| `shannon_entropy` | 0.18 s | 1.7 s |

These are linear in the number of bars too (each bar does a fixed amount of
window work), just with a much larger constant — each bar recomputes its
statistic over the whole window, by design, so no value ever depends on
bars after it. On years of daily data (a few thousand bars) every one of
them still finishes in seconds.

## What was found and fixed

Most recently: `markov_regime_switching` went from 238 s to 1.9 s
at 10,000 bars (~130×) by batching its EM fits across windows; the shared
EMA/Wilder recursion behind `ema`, `rsi`, `atr`, `adx` and friends got ~6×
faster, the Super Smoother ~13×, and `alma`/`center_of_gravity` were
vectorised (up to ~49×) — all bit-identical or within 6e-14 of before.

The benchmark's first run surfaced two real bottlenecks, both from a
per-bar Python loop where a vectorized alternative existed:

- **`support_resistance`**: 2.48s -> 0.06s at 1M bars (**~40x**). Its pivot
  detection (`_pivot_flags`) moved from a `for` loop with per-bar array
  slicing to a single `sliding_window_view` pass; its confirmed-pivot
  carry-forward moved from a second per-bar loop to a shift + `ffill`,
  the same pattern `obv()` already used for its own gap handling.
- **`divergence`** (which reuses `_pivot_flags` for its own swing
  detection): 3.30s -> 0.77s (**~4.3x**) from the same fix. Its remaining
  time is a genuinely sequential pass over *confirmed pivots only*
  (comparing each new swing against the last one to detect a divergence),
  not over every bar — a much smaller, harder-to-vectorize loop with
  diminishing returns for the complexity it would add.

Both changes are bit-identical to the previous output (existing golden-value
and doctest coverage caught this immediately) and added no new dependency.

## Why no numba (yet)

The standard tier is already linear and sub-second at 1M bars, so a JIT
compiler would buy little there. Where it *would* help is the heavy tier —
the entropy family's per-bar `O(window^2)` template matching, Hurst/DFA/
Higuchi and EMD are exactly the tight numeric loops numba accelerates best.
The cost is a new dependency, a JIT warm-up on first call, and a track
record of lagging behind new Python releases — a real tension with this
project's own latest-versions-first policy. It stays on the roadmap as an
optional `zeon-ta[speed]` extra, to revisit when a real workload needs the
heavy tier at hundreds of thousands of bars.
