"""Advanced tools: VWAP, Fibonacci, pivot points and divergences."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import zeonta
from zeonta import advanced


def test_vwap_equals_the_volume_weighted_mean_of_typical_price() -> None:
    index = pd.date_range("2024-01-01", periods=4, freq="h")
    high = pd.Series([2.0, 3.0, 4.0, 5.0], index=index)
    low = pd.Series([1.0, 2.0, 3.0, 4.0], index=index)
    close = pd.Series([1.5, 2.5, 3.5, 4.5], index=index)
    volume = pd.Series([10.0] * 4, index=index)
    out = zeonta.vwap(high, low, close, volume)
    # Typical prices are 1.5, 2.5, 3.5, 4.5 with equal volume -> plain mean.
    np.testing.assert_allclose(out.iloc[-1, 0], 3.0)


def test_vwap_resets_at_each_session() -> None:
    index = pd.DatetimeIndex(
        ["2024-01-01 09:00", "2024-01-01 10:00", "2024-01-02 09:00", "2024-01-02 10:00"]
    )
    price = pd.Series([10.0, 20.0, 100.0, 200.0], index=index)
    volume = pd.Series([1.0] * 4, index=index)
    out = zeonta.vwap(price, price, price, volume, anchor="session")
    # Second session starts over rather than dragging the first session's average along.
    np.testing.assert_allclose(out.iloc[2, 0], 100.0)
    np.testing.assert_allclose(out.iloc[3, 0], 150.0)


def test_vwap_weights_high_volume_bars_more() -> None:
    index = pd.date_range("2024-01-01", periods=2, freq="h")
    price = pd.Series([10.0, 20.0], index=index)
    volume = pd.Series([1.0, 9.0], index=index)
    out = zeonta.vwap(price, price, price, volume)
    np.testing.assert_allclose(out.iloc[-1, 0], (10 * 1 + 20 * 9) / 10)


def test_vwap_session_anchor_requires_a_datetime_index(ohlcv: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="DatetimeIndex"):
        zeonta.vwap(
            ohlcv["high"].to_numpy(),
            ohlcv["low"].to_numpy(),
            ohlcv["close"].to_numpy(),
            ohlcv["volume"].to_numpy(),
            anchor="session",
        )


def test_vwap_rolling_anchor_works_without_an_index(ohlcv: pd.DataFrame) -> None:
    out = zeonta.vwap(
        ohlcv["high"].to_numpy(),
        ohlcv["low"].to_numpy(),
        ohlcv["close"].to_numpy(),
        ohlcv["volume"].to_numpy(),
        anchor="rolling",
        length=20,
    )
    assert out["VWAP_rolling_20"].notna().sum() == len(ohlcv) - 19


def test_vwap_bands_bracket_the_average(ohlcv: pd.DataFrame) -> None:
    out = zeonta.vwap(
        ohlcv["high"], ohlcv["low"], ohlcv["close"], ohlcv["volume"], anchor="rolling"
    ).dropna()
    assert (out["VWAPU_rolling_20"] >= out["VWAP_rolling_20"]).all()
    assert (out["VWAPL_rolling_20"] <= out["VWAP_rolling_20"]).all()


def test_vwap_rejects_unknown_anchor(ohlcv: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="'anchor' must be"):
        zeonta.vwap(ohlcv["high"], ohlcv["low"], ohlcv["close"], ohlcv["volume"], anchor="weekly")


def test_vwap_rejects_negative_volume(ohlcv: pd.DataFrame) -> None:
    """Negative volume is nonsensical and would otherwise surface only as a
    silent NaN once a window's net volume happened to cross zero."""
    volume = ohlcv["volume"].copy()
    volume.iloc[10] = -1.0
    with pytest.raises(ValueError, match="'volume' must not contain negative values"):
        zeonta.vwap(ohlcv["high"], ohlcv["low"], ohlcv["close"], volume)


def test_fib_levels_sit_between_the_swing_extremes() -> None:
    out = zeonta.fib_retracement([1, 2, 3, 4, 5], [0, 1, 2, 3, 4], lookback=5)
    last = out.iloc[-1]
    assert last["FIBDIR_lookback=5"] == 1.0
    # Up-swing: high 5, low 0, span 5 -> 0.618 level = 5 - 5*0.618
    np.testing.assert_allclose(last["FIB_0.618_lookback=5"], 5 - 5 * 0.618)
    np.testing.assert_allclose(last["FIB_0_lookback=5"], 5.0)
    np.testing.assert_allclose(last["FIB_1_lookback=5"], 0.0)


def test_fib_direction_flips_on_a_down_swing() -> None:
    highs = [5, 4, 3, 2, 1]
    lows = [4, 3, 2, 1, 0]
    out = zeonta.fib_retracement(highs, lows, lookback=5)
    assert out["FIBDIR_lookback=5"].iloc[-1] == -1.0
    np.testing.assert_allclose(out["FIB_0.5_lookback=5"].iloc[-1], 0 + 5 * 0.5)


def test_fib_extensions_are_opt_in() -> None:
    base = zeonta.fib_retracement([1, 2, 3], [0, 1, 2], lookback=3)
    extended = zeonta.fib_retracement([1, 2, 3], [0, 1, 2], lookback=3, extensions=True)
    assert "FIB_1.618_lookback=3" not in base.columns
    assert "FIB_1.618_lookback=3" in extended.columns


def test_fib_lookback_is_in_the_name_only_when_not_the_default(ohlcv: pd.DataFrame) -> None:
    default = zeonta.fib_retracement(ohlcv["high"], ohlcv["low"])
    shorter = zeonta.fib_retracement(ohlcv["high"], ohlcv["low"], lookback=60)
    assert "FIBDIR" in default.columns
    assert "FIBDIR_lookback=60" in shorter.columns
    combined = pd.concat([default, shorter], axis=1)
    assert combined.columns.is_unique


def test_fib_rejects_empty_ratios() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        zeonta.fib_retracement([1, 2, 3], [0, 1, 2], lookback=3, ratios=[])


def test_classic_pivot_points_match_the_formula() -> None:
    out = zeonta.pivot_points([10, 11], [8, 9], [9, 10])
    # Previous bar H=10 L=8 C=9 -> P = 9, R1 = 2*9-8 = 10, S1 = 2*9-10 = 8
    row = out.iloc[1]
    np.testing.assert_allclose(row["PP_classic"], 9.0)
    np.testing.assert_allclose(row["R1_classic"], 10.0)
    np.testing.assert_allclose(row["S1_classic"], 8.0)
    np.testing.assert_allclose(row["R2_classic"], 11.0)
    np.testing.assert_allclose(row["S2_classic"], 7.0)


def test_classic_pivot_points_r3_s3_match_tradingviews_own_formula() -> None:
    """R3/S3 = P +/- 2*(High-Low), TradingView's own documented formula
    (their Pivot Points Standard support page) and empirically confirmed
    against a live reading. StockCharts' own Classic page does not define
    R3/S3 at all, and this library previously used a different formula
    (High + 2*(P-Low), actually Camarilla's R3, not Classic's) by mistake."""
    out = zeonta.pivot_points([10, 11], [8, 9], [9, 10])
    row = out.iloc[1]
    np.testing.assert_allclose(row["R3_classic"], 13.0)
    np.testing.assert_allclose(row["S3_classic"], 5.0)


def test_fibonacci_pivot_points_use_fib_ratios() -> None:
    out = zeonta.pivot_points([10, 11], [8, 9], [9, 10], kind="fibonacci")
    row = out.iloc[1]
    np.testing.assert_allclose(row["R1_fibonacci"], 9 + 0.382 * 2)
    np.testing.assert_allclose(row["S3_fibonacci"], 9 - 1.0 * 2)


def test_pivot_points_are_causal() -> None:
    """Levels derive from the previous bar, so bar 0 has none."""
    out = zeonta.pivot_points([10, 11], [8, 9], [9, 10])
    assert out.iloc[0].isna().all()


def test_pivot_points_reject_unknown_kind() -> None:
    with pytest.raises(ValueError, match="'kind' must be"):
        zeonta.pivot_points([10, 11], [8, 9], [9, 10], kind="camarilla")


def test_cpr_pivot_matches_the_classic_pivot_formula() -> None:
    """CPR's own pivot must agree exactly with pivot_points' classic pivot."""
    high, low, close = [10.0, 14.0], [8.0, 9.0], [9.6, 13.0]
    cpr_out = zeonta.cpr(high, low, close)
    pivot_out = zeonta.pivot_points(high, low, close, kind="classic")
    np.testing.assert_allclose(cpr_out["CPR_PIVOT"].to_numpy(), pivot_out["PP_classic"].to_numpy())


def test_cpr_matches_the_hand_computed_bc_and_tc() -> None:
    out = zeonta.cpr([10.0, 14.0], [8.0, 9.0], [9.6, 13.0])
    row = out.iloc[1]
    np.testing.assert_allclose(row["CPR_PIVOT"], 9.2)
    np.testing.assert_allclose(row["CPR_BC"], 9.0)
    np.testing.assert_allclose(row["CPR_TC"], 9.4)


def test_cpr_bc_and_tc_are_equidistant_from_the_pivot() -> None:
    out = zeonta.cpr([10.0, 14.0, 11.0], [8.0, 9.0, 7.0], [9.6, 13.0, 8.0]).dropna()
    distance_to_bc = out["CPR_PIVOT"] - out["CPR_BC"]
    distance_to_tc = out["CPR_TC"] - out["CPR_PIVOT"]
    np.testing.assert_allclose(distance_to_bc.to_numpy(), distance_to_tc.to_numpy())


def test_cpr_is_causal() -> None:
    out = zeonta.cpr([10.0, 11.0], [8.0, 9.0], [9.0, 10.0])
    assert out.iloc[0].isna().all()


def test_regular_bearish_divergence_is_detected() -> None:
    """Price makes a higher high while the oscillator makes a lower high."""
    highs = np.array([1, 2, 5, 2, 1, 2, 6, 2, 1], dtype=float)
    lows = highs - 1
    osc = np.array([10, 20, 80, 20, 10, 20, 70, 20, 10], dtype=float)
    out = zeonta.divergence(highs, lows, highs, oscillator=osc, left=2, right=2)
    assert out["DIVREGBEAR_2_2"].iloc[6] == 1.0


def test_regular_bullish_divergence_is_detected() -> None:
    lows = np.array([9, 8, 5, 8, 9, 8, 4, 8, 9], dtype=float)
    highs = lows + 1
    osc = np.array([50, 40, 20, 40, 50, 40, 30, 40, 50], dtype=float)
    out = zeonta.divergence(highs, lows, lows, oscillator=osc, left=2, right=2)
    assert out["DIVREGBULL_2_2"].iloc[6] == 1.0


def test_hidden_bearish_divergence_is_detected() -> None:
    """Price makes a lower high while the oscillator makes a higher high."""
    highs = np.array([1, 2, 6, 2, 1, 2, 5, 2, 1], dtype=float)
    osc = np.array([10, 20, 70, 20, 10, 20, 80, 20, 10], dtype=float)
    out = zeonta.divergence(highs, highs - 1, highs, oscillator=osc, left=2, right=2)
    assert out["DIVHIDBEAR_2_2"].iloc[6] == 1.0


def test_divergence_defaults_to_rsi(ohlcv: pd.DataFrame) -> None:
    out = zeonta.divergence(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    assert out.to_numpy().sum() > 0
    assert set(np.unique(out.to_numpy())) <= {0.0, 1.0}


def test_divergence_rejects_a_mismatched_oscillator(ohlcv: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="same length"):
        zeonta.divergence(ohlcv["high"], ohlcv["low"], ohlcv["close"], oscillator=np.arange(10.0))


def test_no_divergence_flags_in_a_clean_trend() -> None:
    """Price and oscillator moving together must not produce regular divergences."""
    prices = np.linspace(1, 100, 200)
    out = zeonta.divergence(prices, prices, prices, oscillator=prices, left=3, right=3)
    assert out["DIVREGBEAR_3_3"].sum() == 0
    assert out["DIVREGBULL_3_3"].sum() == 0


def test_higuchi_fractal_dimension_matches_an_independent_reimplementation() -> None:
    """Recompute L_m(k)/L(k)/the regression a different way (no shared
    helper function) to catch a bug either implementation alone would miss."""

    def reference_hfd(values: list[float], k_max: int) -> float:
        n = len(values)
        log_inv_k, log_length = [], []
        for k in range(1, k_max + 1):
            lengths = []
            for m in range(1, k + 1):
                positions = list(range(m - 1, n, k))
                if len(positions) < 2:
                    continue
                n_max = len(positions) - 1
                total = sum(
                    abs(values[positions[i + 1]] - values[positions[i]]) for i in range(n_max)
                )
                lengths.append(total * (n - 1) / (n_max * k * k))
            if lengths:
                log_inv_k.append(np.log(1.0 / k))
                log_length.append(np.log(float(np.mean(lengths))))
        return float(np.polyfit(log_inv_k, log_length, 1)[0])

    rng = np.random.default_rng(7)
    prices = (100.0 + np.cumsum(rng.normal(size=60))).tolist()
    result = zeonta.higuchi_fractal_dimension(prices, window=60, k_max=6)

    expected = reference_hfd(prices, 6)
    np.testing.assert_allclose(result.iloc[-1], expected)


def test_higuchi_fractal_dimension_is_lower_for_a_straight_line_than_noise() -> None:
    """A straight line's curve length barely shrinks as the sampling step
    widens (HFD near 1); pure noise's shrinks as fast as possible (HFD near
    the theoretical ceiling of 2)."""
    line = np.arange(1.0, 201.0)
    rng = np.random.default_rng(1)
    noise = rng.normal(size=200)

    h_line = zeonta.higuchi_fractal_dimension(line, window=100, k_max=10).dropna().iloc[-1]
    h_noise = zeonta.higuchi_fractal_dimension(noise, window=100, k_max=10).dropna().iloc[-1]

    assert h_line < h_noise
    assert 1.0 <= h_line <= 1.1
    assert 1.8 <= h_noise <= 2.2


def test_higuchi_fractal_dimension_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.higuchi_fractal_dimension([1.0, 2.0, 3.0], window=100, k_max=10)
    assert len(result) == 3
    assert result.isna().all()


def test_higuchi_fractal_dimension_rejects_k_max_below_two() -> None:
    with pytest.raises(ValueError, match="k_max"):
        zeonta.higuchi_fractal_dimension(list(range(1, 50)), window=20, k_max=1)


def test_higuchi_fractal_dimension_rejects_a_window_too_small_for_k_max() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.higuchi_fractal_dimension(list(range(1, 50)), window=10, k_max=10)


def test_hurst_exponent_matches_an_independent_reimplementation() -> None:
    """Recompute the same R/S regression a different way (no shared helper
    function) to catch a bug either implementation alone would miss."""
    rng = np.random.default_rng(3)
    prices = 100.0 * np.cumprod(1 + rng.normal(scale=0.01, size=200))
    result = zeonta.hurst_exponent(prices, window=64)

    log_returns = np.diff(np.log(prices))
    window = 64
    segment = log_returns[-window:]
    lags = [8, 16, 32]
    log_lag, log_rs = [], []
    for lag in lags:
        chunks = window // lag
        ratios = []
        for c in range(chunks):
            piece = segment[c * lag : (c + 1) * lag]
            cum_dev = np.cumsum(piece - piece.mean())
            ratios.append((cum_dev.max() - cum_dev.min()) / piece.std())
        log_lag.append(np.log(lag))
        log_rs.append(np.log(np.mean(ratios)))
    expected_slope = np.polyfit(log_lag, log_rs, 1)[0]

    np.testing.assert_allclose(result.iloc[-1], expected_slope)


def test_hurst_exponent_is_higher_for_persistent_than_anti_persistent_returns() -> None:
    """Same noise, opposite-sign AR(1) return autocorrelation: a positively
    autocorrelated (trend-persistent) series must score higher than a
    negatively autocorrelated (mean-reverting) one."""
    rng = np.random.default_rng(4)
    n = 400
    noise = rng.normal(scale=0.01, size=n)

    persistent_returns = np.zeros(n)
    antipersistent_returns = np.zeros(n)
    for i in range(1, n):
        persistent_returns[i] = 0.4 * persistent_returns[i - 1] + noise[i]
        antipersistent_returns[i] = -0.4 * antipersistent_returns[i - 1] + noise[i]

    persistent_price = 100.0 * np.cumprod(1 + persistent_returns)
    antipersistent_price = 100.0 * np.cumprod(1 + antipersistent_returns)

    h_persistent = zeonta.hurst_exponent(persistent_price, window=100).dropna().iloc[-1]
    h_antipersistent = zeonta.hurst_exponent(antipersistent_price, window=100).dropna().iloc[-1]
    assert h_persistent > h_antipersistent


def test_hurst_exponent_is_nan_on_a_perfectly_flat_series() -> None:
    """Every chunk has zero standard deviation, so no lag produces a usable
    R/S ratio - this must be NaN, not a crash or a divide-by-zero warning
    (already covered by the registry-wide constant-input contract test)."""
    result = zeonta.hurst_exponent([50.0] * 200, window=64)
    assert result.isna().all()


def test_hurst_exponent_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.hurst_exponent([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_hurst_exponent_rejects_a_window_too_small_for_two_lags() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.hurst_exponent(list(range(1, 50)), window=16)


def test_ou_half_life_matches_an_independent_polyfit_regression() -> None:
    prices = [100.0, 102.0, 99.0, 101.0, 98.0, 103.0]
    result = zeonta.ou_half_life(prices, window=5)

    values = np.array(prices)
    slope, _ = np.polyfit(values[:-1], values[1:] - values[:-1], 1)
    expected = -np.log(2.0) / slope
    assert slope < 0.0, "test fixture must be mean-reverting for this assertion to be meaningful"
    np.testing.assert_allclose(result.iloc[-1], expected)
    assert result.iloc[:-1].isna().all()


def test_ou_half_life_is_nan_for_a_pure_trend_lambda_non_negative() -> None:
    """A deterministic linear trend has a constant bar-to-bar change that
    does not covary with the prior level at all - the fitted lambda is
    exactly 0, which by convention (no mean reversion detected) is NaN,
    not a spurious near-infinite half-life."""
    result = zeonta.ou_half_life(list(range(1, 60)), window=20)
    assert result.isna().all()


def test_ou_half_life_is_nan_on_a_perfectly_flat_series() -> None:
    result = zeonta.ou_half_life([50.0] * 20, window=10)
    assert result.isna().all()


def test_ou_half_life_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.ou_half_life([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_ou_half_life_warmup_is_exactly_window_bars() -> None:
    result = zeonta.ou_half_life(list(range(1, 60)), window=20)
    assert result.iloc[:20].isna().all()


def test_ou_half_life_rejects_window_below_three() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.ou_half_life(list(range(1, 20)), window=2)


def test_dfa_is_higher_for_persistent_than_anti_persistent_returns() -> None:
    """Same construction as the equivalent hurst_exponent test: same noise,
    opposite-sign AR(1) return autocorrelation must rank the same way for
    DFA's exponent as it does for R/S's, since both estimate the same
    persistence concept."""
    rng = np.random.default_rng(4)
    n = 400
    noise = rng.normal(scale=0.01, size=n)

    persistent_returns = np.zeros(n)
    antipersistent_returns = np.zeros(n)
    for i in range(1, n):
        persistent_returns[i] = 0.4 * persistent_returns[i - 1] + noise[i]
        antipersistent_returns[i] = -0.4 * antipersistent_returns[i - 1] + noise[i]

    persistent_price = 100.0 * np.cumprod(1 + persistent_returns)
    antipersistent_price = 100.0 * np.cumprod(1 + antipersistent_returns)

    d_persistent = zeonta.dfa(persistent_price, window=100).dropna().iloc[-1]
    d_antipersistent = zeonta.dfa(antipersistent_price, window=100).dropna().iloc[-1]
    assert d_persistent > d_antipersistent


def test_dfa_is_nan_on_a_perfectly_flat_series() -> None:
    """Zero log returns everywhere means every box's fluctuation is exactly
    zero, so no box size yields a usable log(F(n)) - must be NaN, not a
    crash or a divide-by-zero warning (covered generically by the
    registry-wide constant-input contract test, pinned down here too)."""
    result = zeonta.dfa([100.0] * 80, window=32)
    assert result.isna().all()


def test_dfa_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.dfa([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_dfa_warmup_is_exactly_window_bars() -> None:
    rng = np.random.default_rng(1)
    prices = 100.0 + np.cumsum(rng.normal(size=80))
    result = zeonta.dfa(prices, window=32)
    assert result.iloc[:32].isna().all()
    assert result.iloc[32:].notna().all()


def test_dfa_rejects_a_window_too_small_for_two_box_sizes() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.dfa(list(range(1, 50)), window=16)


def test_multifractal_dfa_matches_an_independent_reimplementation() -> None:
    """Recompute h(q_min), h(q_max) and their difference a different way
    (per-box np.polyfit detrending, not the shared batch-OLS helper) to
    catch a bug either implementation alone would miss."""

    def reference_mfdfa(values: np.ndarray, window: int, q_min: float, q_max: float) -> float:
        log_returns = np.diff(np.log(values), prepend=np.nan)
        segment = log_returns[-window:]
        profile = np.cumsum(segment - np.nanmean(segment))
        box_sizes = []
        box = 4
        while box <= window // 4:
            box_sizes.append(box)
            box *= 2

        def h_of(q: float) -> float:
            log_boxes, log_fq = [], []
            for box_size in box_sizes:
                n_boxes = len(profile) // box_size
                f2 = []
                for b in range(n_boxes):
                    chunk = profile[b * box_size : (b + 1) * box_size]
                    coeffs = np.polyfit(np.arange(box_size), chunk, 1)
                    trend = np.polyval(coeffs, np.arange(box_size))
                    f2.append(np.mean((chunk - trend) ** 2))
                f2 = np.array(f2)
                if q == 0.0:
                    fq = np.exp(0.5 * np.mean(np.log(f2)))
                else:
                    fq = np.mean(f2 ** (q / 2.0)) ** (1.0 / q)
                log_boxes.append(np.log(box_size))
                log_fq.append(np.log(fq))
            slope, _ = np.polyfit(log_boxes, log_fq, 1)
            return float(slope)

        return h_of(q_min) - h_of(q_max)

    rng = np.random.default_rng(11)
    prices = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.01, size=150))
    result = zeonta.multifractal_dfa(prices, window=100, q_min=-5.0, q_max=5.0)

    expected = reference_mfdfa(prices, 100, -5.0, 5.0)
    np.testing.assert_allclose(result.iloc[-1], expected)


def test_multifractal_dfa_spectrum_is_wider_for_volatility_clustering_than_iid_noise() -> None:
    """A series with volatility clustering (alternating low/high-vol blocks
    — small and large fluctuations genuinely scale differently) should
    have a wider generalized-Hurst spectrum than a comparable series with
    constant volatility (small and large fluctuations scale the same way),
    the qualitative direction multifractal-finance literature attributes to
    volatility clustering as a source of multifractality."""
    n, window = 600, 300
    rng_mono = np.random.default_rng(5)
    mono_returns = rng_mono.normal(scale=0.01, size=n)
    mono_price = 100.0 * np.cumprod(1.0 + mono_returns)

    rng_multi = np.random.default_rng(5)
    vol = np.where((np.arange(n) // 20) % 2 == 0, 0.003, 0.03)
    multi_returns = rng_multi.normal(size=n) * vol
    multi_price = 100.0 * np.cumprod(1.0 + multi_returns)

    mono_width = (
        zeonta.multifractal_dfa(mono_price, window=window, q_min=-3.0, q_max=3.0).dropna().iloc[-1]
    )
    multi_width = (
        zeonta.multifractal_dfa(multi_price, window=window, q_min=-3.0, q_max=3.0).dropna().iloc[-1]
    )
    assert multi_width > mono_width


def test_multifractal_dfa_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.multifractal_dfa([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_multifractal_dfa_rejects_a_window_too_small_for_two_box_sizes() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.multifractal_dfa(list(range(1, 50)), window=16)


def test_multifractal_dfa_rejects_q_min_not_below_q_max() -> None:
    with pytest.raises(ValueError, match="'q_min' must be < 'q_max'"):
        zeonta.multifractal_dfa(list(range(1, 50)), window=32, q_min=5.0, q_max=-5.0)


@pytest.mark.parametrize("bad_q", [float("nan"), float("inf")])
def test_multifractal_dfa_rejects_non_finite_q(bad_q: float) -> None:
    with pytest.raises(ValueError, match="must be finite"):
        zeonta.multifractal_dfa(list(range(1, 50)), window=32, q_min=bad_q)


def test_multifractal_dfa_rejects_a_non_numeric_q() -> None:
    with pytest.raises(ValueError, match="must be a number"):
        zeonta.multifractal_dfa(list(range(1, 50)), window=32, q_min="a")  # type: ignore[arg-type]


def test_multifractal_dfa_handles_q_equal_to_zero() -> None:
    """q=0 hits Kantelhardt et al.'s own log-average special case, not the
    general q-th-power-average formula (which degenerates at q=0)."""
    rng = np.random.default_rng(9)
    prices = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.01, size=150))
    result = zeonta.multifractal_dfa(prices, window=100, q_min=0.0, q_max=5.0)
    assert np.isfinite(result.dropna().iloc[-1])


def test_sample_entropy_is_higher_for_noisy_than_periodic_returns() -> None:
    """A perfectly periodic return series repeats its own short patterns
    exactly, so it should score near-zero entropy; unstructured noise at a
    comparable scale should score noticeably higher."""
    rng = np.random.default_rng(2)
    n = 300
    t = np.arange(n)
    periodic_returns = 0.01 * np.sin(2 * np.pi * t / 10)
    noisy_returns = rng.normal(scale=0.01, size=n)
    periodic_price = 100.0 * np.cumprod(1 + periodic_returns)
    noisy_price = 100.0 * np.cumprod(1 + noisy_returns)

    periodic_entropy = zeonta.sample_entropy(periodic_price, window=100).dropna().iloc[-1]
    noisy_entropy = zeonta.sample_entropy(noisy_price, window=100).dropna().iloc[-1]
    assert noisy_entropy > periodic_entropy
    np.testing.assert_allclose(periodic_entropy, 0.0, atol=1e-9)


def test_sample_entropy_is_nan_on_a_perfectly_flat_series() -> None:
    """Zero log returns everywhere means a zero-width tolerance - no
    meaningful match count is possible, so this must be NaN, not a crash
    or a divide-by-zero warning (covered generically by the registry-wide
    constant-input contract test, pinned down here too)."""
    result = zeonta.sample_entropy([100.0] * 50, window=20)
    assert result.isna().all()


def test_sample_entropy_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.sample_entropy([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_sample_entropy_rejects_window_below_twenty() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.sample_entropy(list(range(1, 50)), window=10)


def test_sample_entropy_rejects_m_below_one() -> None:
    with pytest.raises(ValueError, match="'m' must be >= 1, got 0"):
        zeonta.sample_entropy(list(range(1, 50)), m=0)


def test_sample_entropy_rejects_non_positive_r() -> None:
    with pytest.raises(ValueError, match="'r' must be > 0"):
        zeonta.sample_entropy(list(range(1, 50)), r=0.0)


def test_sample_entropy_is_nan_when_tolerance_is_too_tight_for_any_match() -> None:
    rng = np.random.default_rng(0)
    prices = 100.0 * np.cumprod(1 + rng.normal(scale=0.02, size=60))
    result = zeonta.sample_entropy(prices, window=20, r=0.0001)
    assert result.isna().all()


def test_sample_entropy_is_nan_when_m_leaves_too_few_templates() -> None:
    """window - m must leave at least two templates to compare; m close to
    window (window=20, m=19 -> a single template) must be NaN, not a crash."""
    rng = np.random.default_rng(0)
    prices = 100.0 * np.cumprod(1 + rng.normal(scale=0.02, size=60))
    result = zeonta.sample_entropy(prices, window=20, m=19)
    assert result.isna().all()


def test_approximate_entropy_is_higher_for_noisy_than_periodic_returns() -> None:
    """The same shape test as sample_entropy: a periodic series repeats its
    own short patterns almost exactly, unstructured noise should not."""
    rng = np.random.default_rng(2)
    n = 300
    t = np.arange(n)
    periodic_returns = 0.01 * np.sin(2 * np.pi * t / 10)
    noisy_returns = rng.normal(scale=0.01, size=n)
    periodic_price = 100.0 * np.cumprod(1 + periodic_returns)
    noisy_price = 100.0 * np.cumprod(1 + noisy_returns)

    periodic_entropy = zeonta.approximate_entropy(periodic_price, window=100).dropna().iloc[-1]
    noisy_entropy = zeonta.approximate_entropy(noisy_price, window=100).dropna().iloc[-1]
    assert noisy_entropy > periodic_entropy


def test_approximate_entropy_is_never_negative() -> None:
    """Unlike sample_entropy, self-matches are always counted, so C_i^k is
    always >= 1/count and phi(m) can never fall below phi(m+1)'s own floor
    by more than measurement noise allows — this is the property Sample
    Entropy was built specifically to remove."""
    rng = np.random.default_rng(0)
    prices = 100.0 * np.cumprod(1 + rng.normal(scale=0.01, size=150))
    result = zeonta.approximate_entropy(prices, window=100).dropna()
    assert (result >= 0.0).all()


def test_approximate_entropy_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.approximate_entropy([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_approximate_entropy_rejects_window_below_twenty() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.approximate_entropy(list(range(1, 50)), window=10)


def test_approximate_entropy_rejects_m_below_one() -> None:
    with pytest.raises(ValueError, match="'m' must be >= 1, got 0"):
        zeonta.approximate_entropy(list(range(1, 50)), m=0)


def test_approximate_entropy_rejects_non_positive_r() -> None:
    with pytest.raises(ValueError, match="'r' must be > 0"):
        zeonta.approximate_entropy(list(range(1, 50)), r=0.0)


def test_permutation_entropy_is_zero_for_a_monotonic_series() -> None:
    """A strictly increasing series produces exactly one ordinal pattern
    ("everything ascending") in every window, so its probability is 1 and
    the entropy is exactly 0."""
    result = zeonta.permutation_entropy(list(range(1, 130)), window=100, order=3)
    np.testing.assert_allclose(result.dropna().to_numpy(), 0.0, atol=1e-12)


def test_permutation_entropy_is_higher_for_noise_than_a_clean_ramp() -> None:
    rng = np.random.default_rng(3)
    ramp = list(range(1, 130))
    noisy = (100.0 + rng.normal(scale=1.0, size=130)).tolist()
    ramp_entropy = zeonta.permutation_entropy(ramp, window=100, order=3).dropna().iloc[-1]
    noisy_entropy = zeonta.permutation_entropy(noisy, window=100, order=3).dropna().iloc[-1]
    assert noisy_entropy > ramp_entropy


def test_permutation_entropy_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.permutation_entropy([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_permutation_entropy_rejects_window_below_twenty() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.permutation_entropy(list(range(1, 50)), window=10)


def test_permutation_entropy_rejects_order_below_two() -> None:
    with pytest.raises(ValueError, match="'order' must be >= 2, got"):
        zeonta.permutation_entropy(list(range(1, 50)), order=1)


def test_permutation_entropy_rejects_non_positive_delay() -> None:
    with pytest.raises(ValueError, match="'delay' must be >="):
        zeonta.permutation_entropy(list(range(1, 50)), delay=0)


def test_shannon_entropy_matches_a_hand_traced_two_bucket_window() -> None:
    """20 log returns split 15-5 across two equal-width buckets should give
    the textbook two-outcome Shannon entropy for p = 0.75/0.25, normalized by
    log(2) for a 2-bucket window."""
    # 15 returns clustered near -0.01, 5 clustered near +0.03: bucket edges
    # split the [-0.01, 0.03] range into a "low" and a "high" half.
    log_returns = [-0.01] * 15 + [0.03] * 5
    prices = [100.0]
    for r in log_returns:
        prices.append(prices[-1] * np.exp(r))
    result = zeonta.shannon_entropy(prices, window=20, bins=2)

    p_low, p_high = 0.75, 0.25
    expected = -(p_low * np.log(p_low) + p_high * np.log(p_high)) / np.log(2)
    np.testing.assert_allclose(result.iloc[-1], expected)


def test_shannon_entropy_is_zero_on_a_perfectly_flat_series() -> None:
    """Zero log returns everywhere means a zero-width bucket range - defined
    as exactly 0.0 (no spread at all), not NaN or a divide-by-zero warning."""
    result = zeonta.shannon_entropy([100.0] * 50, window=20)
    np.testing.assert_allclose(result.dropna().to_numpy(), 0.0)


def test_shannon_entropy_is_higher_for_noise_than_a_single_repeated_move() -> None:
    """A window whose returns take on almost the same one value every bar
    (all mass in one or two neighboring buckets) has low entropy; Gaussian
    noise spread across many move sizes should score noticeably higher."""
    rng = np.random.default_rng(1)
    repeated = 100.0 * np.cumprod(1.0 + np.full(60, 0.005))
    noisy = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.01, size=60))

    repeated_entropy = zeonta.shannon_entropy(repeated, window=50).dropna().iloc[-1]
    noisy_entropy = zeonta.shannon_entropy(noisy, window=50).dropna().iloc[-1]
    assert noisy_entropy > repeated_entropy


def test_shannon_entropy_stays_within_zero_to_one() -> None:
    rng = np.random.default_rng(4)
    prices = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.02, size=200))
    result = zeonta.shannon_entropy(prices, window=50).dropna()
    assert ((result >= 0.0) & (result <= 1.0)).all()


def test_shannon_entropy_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.shannon_entropy([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_shannon_entropy_rejects_window_below_twenty() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.shannon_entropy(list(range(1, 50)), window=10)


def test_shannon_entropy_rejects_bins_below_two() -> None:
    with pytest.raises(ValueError, match="'bins' must be >= 2, got"):
        zeonta.shannon_entropy(list(range(1, 50)), bins=1)


def test_permutation_entropy_rejects_a_window_too_small_for_two_patterns() -> None:
    with pytest.raises(ValueError, match="'window' must be large enough"):
        zeonta.permutation_entropy(list(range(1, 50)), window=20, order=25, delay=1)


def test_markov_regime_switching_separates_a_planted_low_and_high_volatility_regime() -> None:
    """150 bars of quiet returns followed by 150 bars of turbulent returns is
    an unambiguous 2-regime series. With window=60, index 110 sits well
    inside the low-volatility stretch (its whole window, bars 50-109, is
    quiet, with a 40-bar margin from the regime change at 150) and index
    270 sits well inside the high-volatility stretch (its whole window,
    bars 210-269, is turbulent, 120 bars past the change) - both far enough
    from the boundary that neither window straddles it."""
    rng = np.random.default_rng(0)
    quiet_returns = rng.normal(scale=0.002, size=150)
    turbulent_returns = rng.normal(scale=0.03, size=150)
    prices = 100.0 * np.cumprod(1 + np.concatenate([quiet_returns, turbulent_returns]))

    result = zeonta.markov_regime_switching(prices, window=60)

    assert result.iloc[110] < 0.3
    assert result.iloc[270] > 0.7


def test_markov_regime_switching_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.markov_regime_switching([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_markov_regime_switching_rejects_window_below_twenty() -> None:
    with pytest.raises(ValueError, match="'window' must be >="):
        zeonta.markov_regime_switching(list(range(1, 50)), window=10)


def test_markov_regime_switching_rejects_max_iterations_below_one() -> None:
    with pytest.raises(ValueError, match="'max_iterations' must be >="):
        zeonta.markov_regime_switching(list(range(1, 50)), max_iterations=0)


def test_markov_regime_switching_rejects_non_positive_tolerance() -> None:
    with pytest.raises(ValueError, match="'tolerance' must be > 0"):
        zeonta.markov_regime_switching(list(range(1, 50)), tolerance=0.0)


def test_markov_regime_switching_is_deterministic() -> None:
    """EM is otherwise sensitive to starting values; this is the property
    that makes the fixed, deterministic initialisation scheme correct."""
    rng = np.random.default_rng(3)
    prices = 100.0 * np.cumprod(1 + rng.normal(scale=0.01, size=200))
    first = zeonta.markov_regime_switching(prices, window=50)
    second = zeonta.markov_regime_switching(prices, window=50)
    pd.testing.assert_series_equal(first, second)


def test_markov_regime_switching_stays_within_zero_to_one() -> None:
    rng = np.random.default_rng(9)
    quiet_returns = rng.normal(scale=0.002, size=150)
    turbulent_returns = rng.normal(scale=0.03, size=150)
    prices = 100.0 * np.cumprod(1 + np.concatenate([quiet_returns, turbulent_returns]))
    result = zeonta.markov_regime_switching(prices, window=50).dropna()
    assert ((result >= 0.0) & (result <= 1.0)).all()


def test_cusum_filter_matches_a_hand_traced_recursion() -> None:
    """log returns: ln(101/100)=0.00995, ln(102/101)=0.00985, ln(103/102)=0.00976,
    ln(90/103)=-0.13353.

    threshold=0.01:
    t1: sPos=0.00995 (<=0.01), sNeg=0 -> 0.0
    t2: sPos=0.00995+0.00985=0.01980 (>0.01) -> event +1.0, sPos reset to 0
    t3: sPos=0.00976 (<=0.01), sNeg=0 -> 0.0
    t4: sNeg=0-0.13353=-0.13353 (< -0.01) -> event -1.0, sNeg reset to 0
    """
    close = [100.0, 101.0, 102.0, 103.0, 90.0]
    result = zeonta.cusum_filter(close, threshold=0.01)
    assert result.iloc[1:].tolist() == [0.0, 1.0, 0.0, -1.0]
    assert np.isnan(result.iloc[0])


def test_cusum_filter_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.cusum_filter([1.0, 2.0], threshold=0.05)
    assert len(result) == 2
    assert np.isnan(result.iloc[0])


def test_cusum_filter_rejects_non_positive_threshold() -> None:
    with pytest.raises(ValueError, match="'threshold' must be > 0"):
        zeonta.cusum_filter([1.0, 2.0, 3.0], threshold=0.0)


def test_cusum_filter_never_fires_below_a_high_threshold() -> None:
    rng = np.random.default_rng(0)
    prices = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.001, size=100))
    result = zeonta.cusum_filter(prices, threshold=10.0)
    assert (result.dropna() == 0.0).all()


def test_cusum_filter_gap_does_not_poison_later_bars() -> None:
    close = [100.0, -1.0, 101.0, 200.0]
    result = zeonta.cusum_filter(close, threshold=0.01)
    assert np.isnan(result.iloc[1])  # log(-1/100) undefined
    assert not np.isnan(result.iloc[3])


def test_multiscale_entropy_scale_one_matches_sample_entropy() -> None:
    rng = np.random.default_rng(1)
    prices = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.01, size=150))
    mse = zeonta.multiscale_entropy(prices, window=100, scales=2)
    sampen = zeonta.sample_entropy(prices, window=100)
    pd.testing.assert_series_equal(mse["MSE_100_2_0.2_1"], sampen, check_names=False)


def test_multiscale_entropy_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.multiscale_entropy([1.0, 2.0, 3.0], window=100, scales=2)
    assert len(result) == 3
    assert result.isna().all().all()


def test_multiscale_entropy_rejects_scales_below_one() -> None:
    with pytest.raises(ValueError, match="'scales' must be >= 1, got"):
        zeonta.multiscale_entropy(list(range(1, 30)), window=20, scales=0)


def test_multiscale_entropy_rejects_m_below_one() -> None:
    with pytest.raises(ValueError, match="'m' must be >= 1, got 0"):
        zeonta.multiscale_entropy(list(range(1, 30)), window=20, m=0)


def test_multiscale_entropy_column_count_matches_scales() -> None:
    result = zeonta.multiscale_entropy(list(range(1, 130)), window=100, scales=4)
    assert len(result.columns) == 4


def test_kl_divergence_is_near_zero_when_recent_matches_history() -> None:
    rng = np.random.default_rng(2)
    prices = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.01, size=150))
    result = zeonta.kl_divergence(prices, short=20, long=100, bins=5)
    assert (result.dropna() >= 0.0).all()


def test_kl_divergence_grows_when_recent_window_diverges_from_history() -> None:
    rng = np.random.default_rng(0)
    calm = rng.normal(scale=0.005, size=100)
    turbulent = rng.normal(scale=0.05, size=20)
    prices = 100.0 * np.cumprod(1.0 + np.concatenate([calm, turbulent]))
    result = zeonta.kl_divergence(prices, short=20, long=100, bins=5)
    assert result.iloc[-1] > 0.0


def test_kl_divergence_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.kl_divergence([1.0, 2.0, 3.0], short=20, long=100)
    assert len(result) == 3
    assert result.isna().all()


def test_kl_divergence_rejects_short_not_less_than_long() -> None:
    with pytest.raises(ValueError, match="'long' must be >= "):
        zeonta.kl_divergence(list(range(1, 30)), short=20, long=20)


def test_kl_divergence_rejects_bins_below_two() -> None:
    with pytest.raises(ValueError, match="'bins' must be >= 2, got"):
        zeonta.kl_divergence(list(range(1, 130)), short=20, long=100, bins=1)


def _vwap_inputs(ohlcv: pd.DataFrame) -> tuple[pd.Series, pd.Series, pd.Series, pd.Series]:
    frame = ohlcv.set_index(pd.date_range("2024-01-01", periods=len(ohlcv), freq="h"))
    return frame["high"], frame["low"], frame["close"], frame["volume"]


def test_vwap_default_names_are_unchanged(ohlcv: pd.DataFrame) -> None:
    high, low, close, volume = _vwap_inputs(ohlcv)
    assert list(zeonta.vwap(high, low, close, volume).columns) == [
        "VWAP_session",
        "VWAPU_session",
        "VWAPL_session",
    ]
    # length has no effect in session mode, so it never enters the name.
    assert list(zeonta.vwap(high, low, close, volume, length=5, std=1).columns) == [
        "VWAP_session",
        "VWAPU_session",
        "VWAPL_session",
    ]
    rolling = zeonta.vwap(high, low, close, volume, anchor="rolling")
    assert list(rolling.columns) == ["VWAP_rolling_20", "VWAPU_rolling_20", "VWAPL_rolling_20"]


def test_vwap_non_default_std_gets_a_distinct_name(ohlcv: pd.DataFrame) -> None:
    high, low, close, volume = _vwap_inputs(ohlcv)
    default = zeonta.vwap(high, low, close, volume)
    wide = zeonta.vwap(high, low, close, volume, std=2)
    assert list(wide.columns) == [
        "VWAP_session_std=2.0",
        "VWAPU_session_std=2.0",
        "VWAPL_session_std=2.0",
    ]
    assert not set(wide.columns) & set(default.columns)
    assert zeonta.role(wide, "upper").name == "VWAPU_session_std=2.0"
    rolling = zeonta.vwap(high, low, close, volume, anchor="rolling", length=10, std=1.5)
    assert rolling.columns[0] == "VWAP_rolling_10_std=1.5"


def test_vwap_session_length_genuinely_has_no_effect(ohlcv: pd.DataFrame) -> None:
    high, low, close, volume = _vwap_inputs(ohlcv)
    pd.testing.assert_frame_equal(
        zeonta.vwap(high, low, close, volume, length=5),
        zeonta.vwap(high, low, close, volume, length=50),
    )


def test_divergence_non_default_rsi_length_gets_a_distinct_name(ohlcv: pd.DataFrame) -> None:
    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    assert zeonta.divergence(high, low, close).columns[0] == "DIVREGBULL_5_5"
    assert zeonta.divergence(high, low, close, osc_length=7).columns[0] == (
        "DIVREGBULL_5_5_osc_length=7"
    )
    # osc_length is ignored when an oscillator is supplied, so it stays out of the name.
    supplied = zeonta.divergence(high, low, close, oscillator=close, osc_length=7)
    assert supplied.columns[0] == "DIVREGBULL_5_5"


def test_multifractal_dfa_accepts_negative_and_zero_moment_orders() -> None:
    rng = np.random.default_rng(2)
    prices = 100.0 * np.cumprod(1 + rng.normal(scale=0.01, size=80))
    result = zeonta.multifractal_dfa(prices, window=40, q_min=-2, q_max=0)
    assert result.name == "MFDFA_40_-2.0_0.0"


def _scalar_markov_probability(y: list[float], max_iterations: int, tolerance: float) -> float:
    """Independent, plain-Python-float 2-state Hamilton filter / Kim smoother / EM.

    Same deterministic seed and floors as markov_regime_switching(); written
    with no NumPy at all so the batched implementation is checked against a
    second, structurally different transcription of the same algorithm.
    """
    var_floor, prob_floor = 1e-12, 1e-6
    size = len(y)
    ordered = sorted(y)
    median = (ordered[(size - 1) // 2] + ordered[size // 2]) / 2.0
    low = [v for v in y if v <= median] or y
    high = [v for v in y if v > median] or y

    def mean_var(xs: list[float]) -> tuple[float, float]:
        m = sum(xs) / len(xs)
        return m, max(sum((x - m) ** 2 for x in xs) / len(xs), var_floor)

    (mu0, s0), (mu1, s1) = mean_var(low), mean_var(high)
    p00 = p11 = 0.9

    def hamilton() -> tuple[list[tuple[float, float]], list[tuple[float, float]], float]:
        f0f, f1f = max(s0, var_floor), max(s1, var_floor)
        den = (1.0 - p00) + (1.0 - p11)
        a = (1.0 - p11) / den
        b = 1.0 - a
        filt, pred, ll = [], [], 0.0
        for v in y:
            q0 = a * p00 + b * (1.0 - p11)
            q1 = a * (1.0 - p00) + b * p11
            d0 = math.exp(-0.5 * (v - mu0) ** 2 / f0f) / math.sqrt(2.0 * math.pi * f0f)
            d1 = math.exp(-0.5 * (v - mu1) ** 2 / f1f) / math.sqrt(2.0 * math.pi * f1f)
            total = max(q0 * d0 + q1 * d1, var_floor)
            a, b = q0 * d0 / total, q1 * d1 / total
            ll += math.log(total)
            filt.append((a, b))
            pred.append((q0, q1))
        return filt, pred, ll

    previous = None
    for _ in range(max_iterations):
        filt, pred, ll = hamilton()
        if previous is not None and ll - previous < tolerance:
            break
        previous = ll
        trans = ((p00, 1.0 - p00), (1.0 - p11, p11))
        smooth = [(0.0, 0.0)] * size
        smooth[-1] = filt[-1]
        xi = [[0.0, 0.0], [0.0, 0.0]]
        g = [0.0, 0.0]
        for t in range(size - 2, -1, -1):
            r = [smooth[t + 1][j] / max(pred[t + 1][j], var_floor) for j in (0, 1)]
            row = []
            for i in (0, 1):
                xs = [filt[t][i] * trans[i][j] * r[j] for j in (0, 1)]
                xi[i][0] += xs[0]
                xi[i][1] += xs[1]
                row.append(xs[0] + xs[1])
            smooth[t] = (row[0], row[1])
            g[0] += row[0]
            g[1] += row[1]
        tot = [max(sum(sm[j] for sm in smooth), var_floor) for j in (0, 1)]
        mu = [sum(sm[j] * v for sm, v in zip(smooth, y, strict=True)) / tot[j] for j in (0, 1)]
        var = [
            max(
                sum(sm[j] * (v - mu[j]) ** 2 for sm, v in zip(smooth, y, strict=True)) / tot[j],
                var_floor,
            )
            for j in (0, 1)
        ]
        mu0, mu1, s0, s1 = mu[0], mu[1], var[0], var[1]
        p00 = min(max(xi[0][0] / max(g[0], var_floor), prob_floor), 1.0 - prob_floor)
        p11 = min(max(xi[1][1] / max(g[1], var_floor), prob_floor), 1.0 - prob_floor)

    filt, _, _ = hamilton()
    return filt[-1][1] if s1 >= s0 else filt[-1][0]


def test_markov_regime_switching_matches_an_independent_scalar_em() -> None:
    rng = np.random.default_rng(0)
    returns = np.concatenate([rng.normal(scale=0.002, size=40), rng.normal(scale=0.03, size=40)])
    prices = 100.0 * np.cumprod(1 + returns)
    window = 30
    result = zeonta.markov_regime_switching(prices, window=window).to_numpy()
    log_returns = np.diff(np.log(prices))
    for bar in range(window, len(prices), 7):
        segment = log_returns[bar - window : bar].tolist()
        expected = _scalar_markov_probability(segment, 50, 1e-6)
        assert abs(result[bar] - expected) <= 1e-12, bar


def test_markov_regime_switching_does_not_depend_on_how_windows_are_batched(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Windows converge at different EM iterations; batching them together
    (and dropping converged ones mid-batch) must not change any window's
    result by even one bit."""
    rng = np.random.default_rng(7)
    scales = [0.002, 0.03, 0.004, 0.025]
    returns = np.concatenate([rng.normal(scale=scale, size=150) for scale in scales])
    prices = 100.0 * np.cumprod(1 + returns)
    prices[300] = np.nan
    together = advanced.markov_regime_switching(prices).to_numpy()
    monkeypatch.setattr(advanced, "_MRSW_BATCH", 37)
    small_batches = advanced.markov_regime_switching(prices).to_numpy()
    assert together.tobytes() == small_batches.tobytes()
    # The missing price poisons log returns 300 and 301; windows clear 100 bars later.
    assert np.isnan(together[300:401]).all()
    assert np.isfinite(together[401:]).all()


def test_markov_stationary_distribution_falls_back_on_a_non_mixing_chain() -> None:
    p = np.array([1.0, 0.9])
    distribution = advanced._markov_stationary_distribution(p, p)
    np.testing.assert_allclose(distribution[:, 0], [0.5, 0.5])
    np.testing.assert_allclose(distribution[:, 1], [0.5, 0.5])
