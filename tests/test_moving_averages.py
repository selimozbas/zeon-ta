"""Moving averages — golden values traced by hand from the formulas."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import pytest

import zeonta


def test_sma_matches_hand_computed_windows() -> None:
    result = zeonta.sma([1, 2, 3, 4, 5], length=3)
    assert result.name == "SMA_3"
    assert np.isnan(result.iloc[0]) and np.isnan(result.iloc[1])
    np.testing.assert_allclose(result.iloc[2:], [2.0, 3.0, 4.0])


def test_sma_of_one_is_the_input() -> None:
    values = [3.0, 1.0, 4.0, 1.0, 5.0]
    np.testing.assert_allclose(zeonta.sma(values, length=1).to_numpy(), values)


def test_sma_warmup_is_exactly_length_minus_one() -> None:
    result = zeonta.sma(list(range(20)), length=7)
    assert int(result.isna().sum()) == 6


def test_wma_matches_the_hand_computed_weighted_average() -> None:
    # window [1,2,3]: weights 1,2,3 -> (1*1+2*2+3*3)/6 = 14/6
    result = zeonta.wma([1, 2, 3, 4, 5], length=3)
    assert result.name == "WMA_3"
    assert np.isnan(result.iloc[0]) and np.isnan(result.iloc[1])
    np.testing.assert_allclose(result.iloc[2:], [14 / 6, 20 / 6, 26 / 6])


def test_wma_of_one_is_the_input() -> None:
    values = [3.0, 1.0, 4.0, 1.0, 5.0]
    np.testing.assert_allclose(zeonta.wma(values, length=1).to_numpy(), values)


def test_wma_warmup_is_exactly_length_minus_one() -> None:
    result = zeonta.wma(list(range(20)), length=7)
    assert int(result.isna().sum()) == 6


def test_wma_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.wma([7.0] * 20, length=5).dropna().to_numpy(), 7.0)


def test_wma_weighs_recent_bars_more_than_sma_does() -> None:
    """A late jump should move WMA further than SMA at the same length."""
    prices = [10.0] * 9 + [20.0]
    wma_value = zeonta.wma(prices, length=10).iloc[-1]
    sma_value = zeonta.sma(prices, length=10).iloc[-1]
    assert wma_value > sma_value


def test_smma_seed_is_the_sma_then_wilder_recursion() -> None:
    # Seed at bar 2 = mean(1,2,3) = 2.0. alpha = 1/3.
    # bar 3: 2.0 + (4-2.0)/3 = 2.6666...; bar 4: 2.6666... + (5-2.6666...)/3 = 3.4444...
    result = zeonta.smma([1, 2, 3, 4, 5], length=3)
    assert result.name == "SMMA_3"
    assert np.isnan(result.iloc[0]) and np.isnan(result.iloc[1])
    np.testing.assert_allclose(result.iloc[2:], [2.0, 8 / 3, 31 / 9])


def test_smma_of_one_is_the_input() -> None:
    values = [3.0, 1.0, 4.0, 1.0, 5.0]
    np.testing.assert_allclose(zeonta.smma(values, length=1).to_numpy(), values)


def test_smma_warmup_is_exactly_length_minus_one() -> None:
    result = zeonta.smma(list(range(20)), length=7)
    assert int(result.isna().sum()) == 6


def test_smma_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.smma([7.0] * 20, length=5).dropna().to_numpy(), 7.0)


def test_smma_matches_wilder_values_directly() -> None:
    """SMMA is Wilder's smoothing exposed as its own indicator — it must
    agree exactly with the recursion already used inside rsi()/atr()/adx()."""
    from zeonta._core.smoothing import wilder_values

    values = np.array([10.0, 11.0, 10.5, 12.0, 11.5, 13.0, 12.5, 14.0])
    np.testing.assert_allclose(
        zeonta.smma(values, length=4).to_numpy(), wilder_values(values, 4), equal_nan=True
    )


def test_smma_reacts_slower_than_ema_of_the_same_length() -> None:
    """alpha=1/n (SMMA) is smaller than alpha=2/(n+1) (EMA) for any n > 1,
    so a late jump moves SMMA less than it moves EMA at the same length."""
    prices = [10.0] * 19 + [20.0]
    smma_value = zeonta.smma(prices, length=10).iloc[-1]
    ema_value = zeonta.ema(prices, length=10).iloc[-1]
    assert smma_value < ema_value


def test_ema_seed_is_the_sma_then_recursion() -> None:
    # k = 2/(3+1) = 0.5. Seed at bar 2 = mean(1,2,3) = 2.
    # bar 3 = 0.5*4 + 0.5*2 = 3.0 ; bar 4 = 0.5*5 + 0.5*3 = 4.0
    result = zeonta.ema([1, 2, 3, 4, 5], length=3)
    np.testing.assert_allclose(result.iloc[2:], [2.0, 3.0, 4.0])


def test_ema_reacts_faster_than_sma_after_a_jump() -> None:
    prices = [10.0] * 20 + [20.0] * 5
    fast = zeonta.ema(prices, length=10).iloc[-1]
    slow = zeonta.sma(prices, length=10).iloc[-1]
    assert fast > slow


def test_ema_converges_to_a_constant_series() -> None:
    np.testing.assert_allclose(zeonta.ema([7.0] * 60, length=10).iloc[-1], 7.0)


def test_ma_cross_marks_golden_and_death_crosses() -> None:
    prices = [10.0] * 10 + list(np.linspace(10, 30, 20)) + list(np.linspace(30, 5, 25))
    out = zeonta.ma_cross(prices, fast=3, slow=8)
    signals = out["cross_3_8"].dropna()
    assert set(signals.unique()) <= {-1.0, 0.0, 1.0}
    assert (signals == 1.0).sum() == 1
    assert (signals == -1.0).sum() == 1
    # The golden cross must come before the death cross on a rise-then-fall series.
    assert signals[signals == 1.0].index[0] < signals[signals == -1.0].index[0]


def test_ma_cross_rejects_fast_not_smaller_than_slow() -> None:
    with pytest.raises(ValueError, match="'fast' must be smaller than 'slow'"):
        zeonta.ma_cross([1.0] * 10, fast=10, slow=10)


def test_ma_cross_ema_mode_uses_emas() -> None:
    prices = list(np.linspace(1, 50, 60))
    out = zeonta.ma_cross(prices, fast=5, slow=10, mode="ema")
    np.testing.assert_allclose(out["MAfast_5_mode=ema"], zeonta.ema(prices, 5), equal_nan=True)


def test_ma_cross_mode_is_in_the_name_only_when_not_the_default() -> None:
    prices = list(np.linspace(1, 50, 60))
    default = zeonta.ma_cross(prices, fast=5, slow=10)
    explicit_sma = zeonta.ma_cross(prices, fast=5, slow=10, mode="sma")
    ema_mode = zeonta.ma_cross(prices, fast=5, slow=10, mode="ema")
    assert list(default.columns) == ["MAfast_5", "MAslow_10", "cross_5_10"]
    assert list(explicit_sma.columns) == list(default.columns)
    assert list(ema_mode.columns) == [
        "MAfast_5_mode=ema",
        "MAslow_10_mode=ema",
        "cross_5_10_mode=ema",
    ]
    combined = pd.concat([default, ema_mode], axis=1)
    assert combined.columns.is_unique
    assert zeonta.role(ema_mode, "cross").name == "cross_5_10_mode=ema"


def test_ma_cross_rejects_unknown_mode() -> None:
    with pytest.raises(ValueError, match="'mode' must be"):
        zeonta.ma_cross([1.0] * 10, fast=2, slow=3, mode="wma")


def test_ema_ribbon_columns_match_requested_lengths() -> None:
    out = zeonta.ema_ribbon(list(range(80)), lengths=(5, 10, 20))
    assert list(out.columns) == ["EMA_5", "EMA_10", "EMA_20"]
    np.testing.assert_allclose(out["EMA_10"], zeonta.ema(list(range(80)), 10), equal_nan=True)


def test_ema_ribbon_fans_out_in_a_trend() -> None:
    out = zeonta.ema_ribbon(list(np.linspace(1, 100, 200)), lengths=(5, 10, 20, 40))
    last = out.iloc[-1]
    # In a steady uptrend, shorter EMAs sit above longer ones.
    assert list(last) == sorted(last, reverse=True)


def test_ema_ribbon_requires_increasing_lengths() -> None:
    with pytest.raises(ValueError, match="strictly increasing"):
        zeonta.ema_ribbon(list(range(50)), lengths=(20, 10))


def test_ema_ribbon_requires_at_least_two_lengths() -> None:
    with pytest.raises(ValueError, match="at least two"):
        zeonta.ema_ribbon(list(range(50)), lengths=(20,))


@pytest.mark.parametrize("length", [0, -3])
def test_non_positive_length_is_rejected(length: int) -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.sma([1.0, 2.0, 3.0], length=length)


def test_non_integer_length_is_rejected() -> None:
    with pytest.raises(ValueError, match="must be an integer"):
        zeonta.sma([1.0, 2.0, 3.0], length=2.5)  # type: ignore[arg-type]


def test_index_is_carried_through(ohlcv: pd.DataFrame) -> None:
    result = zeonta.sma(ohlcv["close"], length=10)
    pd.testing.assert_index_equal(result.index, ohlcv.index)


def test_kama_seeds_with_close_at_the_first_computable_bar() -> None:
    values = [10.0, 12.0, 11.0, 15.0, 14.0, 20.0]
    result = zeonta.kama(values, length=3, fast=2, slow=30)
    assert np.isnan(result.iloc[:3]).all()
    np.testing.assert_allclose(result.iloc[3], values[3])


def test_kama_length_one_collapses_to_a_constant_alpha_recursion() -> None:
    """With a 1-bar window the Efficiency Ratio is always exactly 1, which
    pins the smoothing constant to (2/(fast+1))**2 for every bar — a
    hand-computable case that exercises the adaptive formula end to end."""
    values = [10.0, 12.0, 11.0, 15.0, 14.0, 20.0, 18.0, 25.0]
    result = zeonta.kama(values, length=1, fast=2, slow=30)
    alpha = (2.0 / 3.0) ** 2  # fast=2 -> fast_sc = 2/3, squared per the formula

    expected = [np.nan, values[1]]
    for value in values[2:]:
        expected.append(expected[-1] + alpha * (value - expected[-1]))

    np.testing.assert_allclose(result.to_numpy(), expected)


def test_kama_tracks_a_clean_trend_faster_than_a_choppy_one() -> None:
    """A high Efficiency Ratio should make KAMA move faster toward price."""
    trending = list(np.linspace(0, 50, 40))
    choppy = list(np.tile([25.0, 24.0], 20))

    trend_speed = abs(zeonta.kama(trending, length=10).diff().iloc[-1])
    chop_speed = abs(zeonta.kama(choppy, length=10).diff().iloc[-1])
    assert trend_speed > chop_speed


def test_kama_settles_into_a_fixed_steady_state_lag_on_a_straight_ramp() -> None:
    """ER = 1 the whole way pins SC at fast_sc**2 = (2/3)**2 = 4/9 every bar.

    A constant-alpha recursion tracking a straight ramp of slope m settles
    into a fixed lag of ``(1 - alpha) / alpha * m`` behind price — it never
    fully catches up, no matter how many bars follow. With alpha=4/9 and a
    unit slope that lag is exactly 1.25, which is what distinguishes this
    from a naive "eventually equals close" expectation.
    """
    values = list(np.arange(1.0, 200.0))
    result = zeonta.kama(values, length=10, fast=2, slow=30)
    alpha = (2.0 / 3.0) ** 2
    expected_lag = (1 - alpha) / alpha
    np.testing.assert_allclose(values[-1] - result.iloc[-1], expected_lag, atol=1e-6)


def test_kama_rejects_fast_not_smaller_than_slow() -> None:
    with pytest.raises(ValueError, match="'fast' must be smaller than 'slow'"):
        zeonta.kama(list(range(20)), length=5, fast=30, slow=30)


def test_kama_on_a_flat_series_has_zero_efficiency_and_matches_the_flat_price() -> None:
    result = zeonta.kama([7.0] * 20, length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 7.0)


def test_kama_recovers_after_an_interior_gap() -> None:
    """A single bad tick must not poison the rest of the series: KAMA should
    hold its last value through the gap and resume updating once the
    Efficiency Ratio window clears it again."""
    values = [float(v) for v in range(1, 40)]
    values[15] = float("nan")
    result = zeonta.kama(values, length=5)

    # The gap widens the local warm-up (every window touching bar 15 is
    # NaN), but nothing after the window clears should stay NaN.
    assert not result.iloc[21:].isna().any()
    # The held value during the gap must be finite, not NaN or garbage.
    assert np.isfinite(result.iloc[16])


def test_kama_holds_its_value_exactly_through_a_gap_bar() -> None:
    values = [10.0, 12.0, 11.0, 15.0, 14.0, float("nan"), 20.0, 18.0, 25.0]
    result = zeonta.kama(values, length=1, fast=2, slow=30)
    # Bar 5 is the gap itself: nothing is knowable there, so it holds bar 4's
    # value rather than becoming NaN or silently updating on garbage input.
    np.testing.assert_allclose(result.iloc[5], result.iloc[4])


def test_kalman_filter_matches_a_hand_traced_two_step_recursion() -> None:
    """Trace the predict/correct recursion by hand for two bars, with the
    default process_variance/measurement_variance, and check it against the
    function's own output bar by bar."""
    close = [100.0, 101.0, 99.0]
    result = zeonta.kalman_filter(close)

    # Bar 0: seeded directly, exp(log(100)) == 100 exactly (up to float error).
    np.testing.assert_allclose(result.iloc[0], 100.0)

    # Bar 1: P = 1.0 + 1e-6; K = P / (P + 1e-4); x = log(100) + K * (log(101) - log(100)).
    log0, log1 = np.log(100.0), np.log(101.0)
    variance = 1.0 + 1e-6
    gain = variance / (variance + 1e-4)
    estimate1 = log0 + gain * (log1 - log0)
    variance = (1.0 - gain) * variance
    np.testing.assert_allclose(result.iloc[1], np.exp(estimate1))

    # Bar 2: same predict/correct step, starting from bar 1's own state.
    log2 = np.log(99.0)
    variance += 1e-6
    gain = variance / (variance + 1e-4)
    estimate2 = estimate1 + gain * (log2 - estimate1)
    np.testing.assert_allclose(result.iloc[2], np.exp(estimate2))


def test_kalman_filter_stays_constant_on_flat_input() -> None:
    result = zeonta.kalman_filter([50.0] * 10)
    np.testing.assert_allclose(result.to_numpy(), 50.0)


def test_kalman_filter_tracks_a_trend_with_bounded_lag() -> None:
    """A cleaner, more responsive filter should sit closer to a straight
    ramp than an EMA with comparable smoothing, and never overshoot it."""
    ramp = list(range(100, 200))
    result = zeonta.kalman_filter(ramp)
    # Every estimate must sit at or behind the ramp it's tracking, never ahead.
    assert (result.to_numpy() <= np.array(ramp, dtype="float64") + 1e-9).all()
    # A steady-state lag is expected (this is still a smoothing filter), but
    # it must stay small relative to the ramp's own 100-unit range.
    assert abs(result.iloc[-1] - ramp[-1]) < 15.0


def test_kalman_filter_holds_its_value_exactly_through_a_gap_bar() -> None:
    values = [10.0, 12.0, 11.0, 15.0, 14.0, float("nan"), 20.0, 18.0, 25.0]
    result = zeonta.kalman_filter(values)
    np.testing.assert_allclose(result.iloc[5], result.iloc[4])
    assert not result.iloc[6:].isna().any()


def test_kalman_filter_short_input_does_not_raise() -> None:
    result = zeonta.kalman_filter([100.0])
    assert len(result) == 1
    assert np.isfinite(result.iloc[0])


def test_kalman_filter_rejects_non_positive_process_variance() -> None:
    with pytest.raises(ValueError, match="'process_variance' must be > 0"):
        zeonta.kalman_filter([1.0, 2.0, 3.0], process_variance=0.0)


def test_kalman_filter_rejects_non_positive_measurement_variance() -> None:
    with pytest.raises(ValueError, match="'measurement_variance' must be > 0"):
        zeonta.kalman_filter([1.0, 2.0, 3.0], measurement_variance=-1.0)


def test_dema_matches_the_hand_computed_double_ema() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]
    result = zeonta.dema(values, length=3)
    ema1 = zeonta.ema(values, length=3)
    ema2 = zeonta.ema(ema1, length=3)
    np.testing.assert_allclose(result.to_numpy(), (2.0 * ema1 - ema2).to_numpy(), equal_nan=True)


def test_dema_warmup_is_double_emas_own() -> None:
    # EMA1 warms up after `length - 1` bars; EMA2 needs a full window of
    # already-warmed-up EMA1 values, so DEMA needs 2*(length-1) bars.
    result = zeonta.dema(list(range(20)), length=4)
    assert int(result.isna().sum()) == 2 * 3


def test_dema_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.dema([7.0] * 20, length=5).dropna().to_numpy(), 7.0)


def test_dema_has_less_steady_state_lag_than_ema() -> None:
    ramp = list(np.linspace(0, 100, 200))
    target = ramp[-1]
    ema_lag = target - zeonta.ema(ramp, length=10).iloc[-1]
    dema_lag = target - zeonta.dema(ramp, length=10).iloc[-1]
    assert abs(dema_lag) < abs(ema_lag)


def test_tema_matches_the_hand_computed_triple_ema() -> None:
    values = [float(v) for v in range(1, 15)]
    result = zeonta.tema(values, length=3)
    ema1 = zeonta.ema(values, length=3)
    ema2 = zeonta.ema(ema1, length=3)
    ema3 = zeonta.ema(ema2, length=3)
    expected = 3.0 * ema1 - 3.0 * ema2 + ema3
    np.testing.assert_allclose(result.to_numpy(), expected.to_numpy(), equal_nan=True)


def test_tema_warmup_is_triple_emas_own() -> None:
    result = zeonta.tema(list(range(30)), length=4)
    assert int(result.isna().sum()) == 3 * 3


def test_tema_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.tema([7.0] * 30, length=5).dropna().to_numpy(), 7.0)


def test_tema_has_less_lag_than_dema_on_a_curve() -> None:
    """A pure straight ramp cancels lag exactly for both DEMA and TEMA (see
    the flat/ramp tests above), which can't distinguish them — a curved
    series can."""
    curve = list(np.linspace(0, 10, 100) ** 2)
    target = curve[-1]
    dema_lag = target - zeonta.dema(curve, length=10).iloc[-1]
    tema_lag = target - zeonta.tema(curve, length=10).iloc[-1]
    assert abs(tema_lag) < abs(dema_lag)


def test_hma_matches_alan_hulls_own_truncation_rule() -> None:
    """Alan Hull's own formula (alanhull.com) and an independent write-up
    both specify ``Integer()`` (truncate toward zero), not round-to-nearest,
    for both intermediate lengths: n=11 -> half-length truncates to 5
    (11/2=5.5), sqrt-length truncates to 3 (sqrt(11)=3.317)."""
    values = list(np.linspace(1, 50, 40))
    result = zeonta.hma(values, length=11)

    values_array = np.array(values)
    raw = (
        2.0 * zeonta.wma(values_array, length=5).to_numpy()
        - zeonta.wma(values_array, length=11).to_numpy()
    )
    expected = zeonta.wma(raw, length=3)

    np.testing.assert_allclose(result.to_numpy(), expected.to_numpy(), equal_nan=True)


def test_hma_converges_exactly_on_a_pure_ramp() -> None:
    """Like DEMA/TEMA, a WMA-cascade indicator cancels lag exactly on a
    perfectly linear series — this only holds with the correct (truncating)
    rounding rule; the previous round-to-nearest implementation missed the
    ramp's true value by a visible margin."""
    ramp = list(range(1, 31))
    np.testing.assert_allclose(zeonta.hma(ramp, length=9).iloc[-1], 30.0)


def test_hma_of_one_is_the_input() -> None:
    values = [3.0, 1.0, 4.0, 1.0, 5.0]
    np.testing.assert_allclose(zeonta.hma(values, length=1).to_numpy(), values)


def test_hma_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.hma([7.0] * 30, length=9).dropna().to_numpy(), 7.0)


def test_hma_has_less_steady_state_lag_than_wma() -> None:
    ramp = list(np.linspace(0, 100, 200))
    target = ramp[-1]
    wma_lag = target - zeonta.wma(ramp, length=10).iloc[-1]
    hma_lag = target - zeonta.hma(ramp, length=10).iloc[-1]
    assert abs(hma_lag) < abs(wma_lag)


def test_hma_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.hma([1.0, 2.0, 3.0], length=0)


def test_t3_matches_the_hand_computed_gd_cascade() -> None:
    values = list(np.linspace(1, 50, 40))
    result = zeonta.t3(values, length=4, volume_factor=0.7)

    def gd(series: pd.Series, length: int, v: float) -> pd.Series:
        e1 = zeonta.ema(series, length)
        e2 = zeonta.ema(e1, length)
        return (1.0 + v) * e1 - v * e2

    expected = gd(gd(gd(pd.Series(values), 4, 0.7), 4, 0.7), 4, 0.7)
    np.testing.assert_allclose(result.to_numpy(), expected.to_numpy(), equal_nan=True)


def test_t3_at_volume_factor_1_is_dema_applied_three_times() -> None:
    """GD(x, v=1) = 2*EMA(x) - EMA(EMA(x)), exactly dema()'s own formula, so
    T3 at volume_factor=1 must equal dema() cascaded through itself twice
    more."""
    values = list(np.linspace(1, 50, 40))
    result = zeonta.t3(values, length=4, volume_factor=1.0)
    stage1 = zeonta.dema(values, length=4)
    stage2 = zeonta.dema(stage1, length=4)
    expected = zeonta.dema(stage2, length=4)
    np.testing.assert_allclose(result.to_numpy(), expected.to_numpy(), equal_nan=True)


def test_t3_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.t3([7.0] * 30, length=4).dropna().to_numpy(), 7.0)


def test_t3_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.t3([1.0, 2.0, 3.0], length=0)


def test_t3_rejects_non_positive_volume_factor() -> None:
    with pytest.raises(ValueError, match="must be >"):
        zeonta.t3([1.0, 2.0, 3.0], volume_factor=0.0)


def test_super_smoother_seeds_the_first_two_bars_from_price() -> None:
    values = [10.0, 11.0, 12.0, 11.5, 12.5]
    result = zeonta.super_smoother(values, length=5)
    np.testing.assert_allclose(result.iloc[:2].to_numpy(), values[:2])


def test_super_smoother_is_exact_on_a_flat_series() -> None:
    np.testing.assert_allclose(zeonta.super_smoother([7.0] * 20, length=5).to_numpy(), 7.0)


def test_super_smoother_matches_the_hand_computed_coefficients() -> None:
    values = np.array(list(np.linspace(10, 30, 20)))
    length = 8
    a1 = np.exp(-1.414 * np.pi / length)
    b1 = 2.0 * a1 * np.cos(1.414 * np.pi / length)
    c2, c3 = b1, -a1 * a1
    c1 = 1.0 - c2 - c3
    expected = np.empty_like(values)
    expected[0], expected[1] = values[0], values[1]
    for i in range(2, len(values)):
        expected[i] = (
            c1 * (values[i] + values[i - 1]) / 2.0 + c2 * expected[i - 1] + c3 * expected[i - 2]
        )
    result = zeonta.super_smoother(values, length=length)
    np.testing.assert_allclose(result.to_numpy(), expected)


def test_super_smoother_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.super_smoother([1.0, 2.0, 3.0], length=0)


def test_instantaneous_trendline_seeds_the_first_seven_bars_from_the_weighted_average() -> None:
    values = list(np.linspace(10, 30, 20))
    result = zeonta.instantaneous_trendline(values, alpha=0.07)
    for i in range(2, 7):
        expected = (values[i] + 2.0 * values[i - 1] + values[i - 2]) / 4.0
        np.testing.assert_allclose(result.iloc[i], expected)


def test_instantaneous_trendline_warmup_is_exactly_two_bars() -> None:
    result = zeonta.instantaneous_trendline(list(range(10)), alpha=0.5)
    assert int(result.isna().sum()) == 2


def test_instantaneous_trendline_is_exact_on_a_flat_series() -> None:
    result = zeonta.instantaneous_trendline([7.0] * 20, alpha=0.5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 7.0)


def test_instantaneous_trendline_rejects_alpha_out_of_range() -> None:
    with pytest.raises(ValueError, match="must be > 0"):
        zeonta.instantaneous_trendline([1.0, 2.0, 3.0], alpha=0.0)
    with pytest.raises(ValueError, match="must be < 1"):
        zeonta.instantaneous_trendline([1.0, 2.0, 3.0], alpha=1.0)


def test_wavelet_denoise_warmup_is_exactly_window_minus_one_bars() -> None:
    rng = np.random.default_rng(7)
    values = np.cumsum(rng.normal(size=50)) + 100.0
    result = zeonta.wavelet_denoise(values, window=32, level=2)
    assert result.iloc[:31].isna().all()
    assert result.iloc[31:].notna().all()


def test_wavelet_denoise_is_causal_new_bars_never_change_past_values() -> None:
    """The whole point of the rolling design: a bar's value must never
    repaint once written, unlike naive whole-series wavelet denoising —
    see the indicator's own docstring for why that distinction matters
    for anything meant to generate a live trading signal."""
    rng = np.random.default_rng(42)
    prices = np.cumsum(rng.normal(size=80)) + 100.0
    full = zeonta.wavelet_denoise(prices, window=32, level=2)
    prefix = zeonta.wavelet_denoise(prices[:50], window=32, level=2)
    np.testing.assert_allclose(full.iloc[:50].to_numpy(), prefix.to_numpy(), equal_nan=True)


def test_wavelet_denoise_is_exact_on_a_flat_series() -> None:
    result = zeonta.wavelet_denoise([100.0] * 40, window=32, level=2)
    np.testing.assert_allclose(result.dropna().to_numpy(), 100.0)


def test_wavelet_denoise_output_name_and_type() -> None:
    result = zeonta.wavelet_denoise([1.0] * 40, window=32, wavelet="db4")
    assert result.name == "WDENOISE_32_db4"
    assert isinstance(result, pd.Series)


def test_wavelet_denoise_rejects_a_window_too_small_for_the_level() -> None:
    with pytest.raises(ValueError, match="too short"):
        zeonta.wavelet_denoise(list(range(20)), window=20, level=2)


def test_wavelet_denoise_rejects_non_positive_level() -> None:
    with pytest.raises(ValueError, match="'level' must be >= 1"):
        zeonta.wavelet_denoise(list(range(40)), level=0)


@pytest.mark.parametrize("bad", [True, 2.0, "14"])
def test_wavelet_denoise_rejects_a_non_integer_level(bad: object) -> None:
    """level=True used to be accepted as 1, and level="14" died with a raw
    TypeError from the comparison — both now fail validate_length's check."""
    with pytest.raises(ValueError, match="'level' must be an integer"):
        zeonta.wavelet_denoise(list(range(40)), window=32, level=bad)  # type: ignore[arg-type]


def test_wavelet_denoise_level_is_in_the_name_only_when_not_the_default() -> None:
    values = [100.0 + (i % 5) for i in range(40)]
    default = zeonta.wavelet_denoise(values, window=32)
    assert default.name == "WDENOISE_32_db4"
    assert zeonta.wavelet_denoise(values, window=32, level=2).name == "WDENOISE_32_db4"
    other = zeonta.wavelet_denoise(values, window=32, level=1)
    assert other.name == "WDENOISE_32_db4_level=1"
    assert pd.concat([default, other], axis=1).columns.is_unique


def test_emd_imf1_extracts_the_fast_component_of_a_two_scale_signal() -> None:
    """A signal built from a fast oscillation plus a much slower trend:
    IMF1 should track the fast component and have far less spread than
    the slow one it left behind — the whole point of the decomposition."""
    t = np.arange(150, dtype="float64")
    fast = 0.5 * np.sin(2 * np.pi * t / 8)
    slow_trend = 0.02 * t + 3 * np.sin(2 * np.pi * t / 150)
    result = zeonta.emd_imf1(fast + slow_trend, window=100)
    imf1 = result.dropna()
    correlation = np.corrcoef(imf1, fast[-len(imf1) :])[0, 1]
    assert correlation > 0.95
    assert imf1.std() < slow_trend.std()


def test_emd_imf1_is_causal_new_bars_never_change_past_values() -> None:
    """Same non-repaint requirement as the wavelet-based tools: a bar's
    value must never depend on bars that arrive after it."""
    t = np.arange(200, dtype="float64")
    signal = 0.5 * np.sin(2 * np.pi * t / 8) + 0.02 * t
    full = zeonta.emd_imf1(signal, window=50)
    prefix = zeonta.emd_imf1(signal[:120], window=50)
    np.testing.assert_allclose(full.iloc[:120].to_numpy(), prefix.to_numpy(), equal_nan=True)


def test_emd_imf1_is_nan_on_a_perfectly_flat_series() -> None:
    """A flat window has no extrema at all, so sifting never runs even
    once - must be NaN, not a crash or a divide-by-zero warning (covered
    generically by the registry-wide constant-input contract test, pinned
    down here too)."""
    result = zeonta.emd_imf1([100.0] * 40, window=16)
    assert result.isna().all()


def test_emd_imf1_is_nan_on_a_monotonic_series() -> None:
    """A strictly increasing series has no local maxima or minima at all
    (every point is either the running high or running low), so there is
    nothing to sift - must be NaN, not a crash."""
    result = zeonta.emd_imf1(list(range(1, 60)), window=20)
    assert result.isna().all()


def test_emd_imf1_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.emd_imf1([1.0, 2.0, 3.0], window=100)
    assert len(result) == 3
    assert result.isna().all()


def test_emd_imf1_rejects_window_below_sixteen() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.emd_imf1(list(range(1, 30)), window=10)


def test_emd_imf1_rejects_max_iterations_below_one() -> None:
    with pytest.raises(ValueError, match="'max_iterations' must be >= 1"):
        zeonta.emd_imf1(list(range(1, 30)), max_iterations=0)


@pytest.mark.parametrize("bad", [True, False, 2.0, "50"])
def test_emd_imf1_rejects_non_integer_max_iterations(bad: object) -> None:
    """Same rule as every length parameter (validate_length): a bool is not
    an integer here, even though it subclasses int."""
    with pytest.raises(ValueError, match="'max_iterations' must be an integer"):
        zeonta.emd_imf1(list(range(1, 30)), max_iterations=bad)  # type: ignore[arg-type]


def test_emd_imf1_names_non_default_sifting_parameters() -> None:
    t = np.arange(40, dtype="float64")
    signal = np.sin(2 * np.pi * t / 8) + 0.02 * t
    default = zeonta.emd_imf1(signal, window=20)
    assert default.name == "EMDIMF1_20"
    assert zeonta.emd_imf1(signal, window=20, max_iterations=50, sd_threshold=0.25).name == (
        "EMDIMF1_20"
    )
    assert zeonta.emd_imf1(signal, window=20, max_iterations=3).name == (
        "EMDIMF1_20_max_iterations=3"
    )
    assert zeonta.emd_imf1(signal, window=20, sd_threshold=0.1).name == (
        "EMDIMF1_20_sd_threshold=0.1"
    )
    both = zeonta.emd_imf1(signal, window=20, max_iterations=3, sd_threshold=0.1)
    assert both.name == "EMDIMF1_20_max_iterations=3_sd_threshold=0.1"


def test_emd_imf1_rejects_non_positive_sd_threshold() -> None:
    with pytest.raises(ValueError, match="'sd_threshold' must be > 0"):
        zeonta.emd_imf1(list(range(1, 30)), sd_threshold=0.0)


def test_emd_imf1_handles_a_window_with_exactly_two_extrema_of_each_kind() -> None:
    """Two-cycle window: exactly two maxima and two minima, exercising the
    two-knot (linear) fallback in the hand-rolled cubic spline rather than
    the general tridiagonal solve."""
    t = np.arange(16, dtype="float64")
    signal = np.sin(2 * np.pi * t / 8)
    result = zeonta.emd_imf1(signal, window=16)
    assert np.isfinite(result.iloc[-1])


def test_vwma_matches_the_hand_computed_ratio() -> None:
    result = zeonta.vwma([10.0, 11.0, 12.0], [100.0, 200.0, 300.0], length=3)
    np.testing.assert_allclose(result.iloc[-1], 11.333333333333334)


def test_vwma_is_nan_when_the_windows_total_volume_is_zero() -> None:
    result = zeonta.vwma([10.0, 11.0], [0.0, 0.0], length=2)
    assert result.isna().all()


def test_vwma_equals_sma_when_volume_is_constant() -> None:
    close = [10.0, 12.0, 9.0, 14.0]
    vwma_result = zeonta.vwma(close, [50.0] * 4, length=4)
    sma_result = zeonta.sma(close, length=4)
    np.testing.assert_allclose(vwma_result.iloc[-1], sma_result.iloc[-1])


def test_zlema_matches_the_hand_computed_de_lagged_ema() -> None:
    result = zeonta.zlema([10.0, 11.0, 9.0, 12.0, 13.0], length=3)
    np.testing.assert_allclose(
        result.dropna().to_numpy(), [9.666666666666666, 12.333333333333332, 13.166666666666666]
    )


def test_zlema_is_exact_on_a_flat_series() -> None:
    result = zeonta.zlema([7.0] * 20, length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 7.0)


def test_alma_matches_the_hand_computed_gaussian_weights() -> None:
    result = zeonta.alma([10.0, 11.0, 9.0, 12.0, 13.0], length=5)
    np.testing.assert_allclose(result.iloc[-1], 11.491571199166234)


def test_alma_is_exact_on_a_flat_series() -> None:
    result = zeonta.alma([7.0] * 20, length=9)
    np.testing.assert_allclose(result.dropna().to_numpy(), 7.0)


def test_alma_matches_a_per_window_loop_including_gaps() -> None:
    """The vectorised form must reproduce the per-window Gaussian average,
    NaN for every window touching a gap, to rounding error."""
    rng = np.random.default_rng(21)
    close = 100.0 + np.cumsum(rng.normal(size=500))
    close[[50, 51, 260]] = np.nan
    length, offset, sigma = 9, 0.85, 6.0
    m = np.floor(offset * (length - 1))
    s = length / sigma
    weights = np.exp(-((np.arange(length) - m) ** 2) / (2.0 * s * s))
    expected = np.full(close.shape[0], np.nan)
    for i in range(length - 1, close.shape[0]):
        window = close[i - length + 1 : i + 1]
        if np.all(np.isfinite(window)):
            expected[i] = np.dot(window, weights) / weights.sum()
    result = zeonta.alma(close, length=length).to_numpy()
    np.testing.assert_allclose(result, expected, rtol=0.0, atol=1e-12, equal_nan=True)
    assert np.isnan(result[50:60]).all() and np.isfinite(result[60])


def test_alma_rejects_a_length_below_two() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.alma([1.0, 2.0, 3.0], length=1)


def test_alma_rejects_offset_outside_zero_one() -> None:
    with pytest.raises(ValueError, match="'offset' must be <= 1"):
        zeonta.alma([1.0, 2.0, 3.0], offset=1.5)


def test_alma_rejects_non_positive_sigma() -> None:
    with pytest.raises(ValueError, match="'sigma' must be > 0"):
        zeonta.alma([1.0, 2.0, 3.0], sigma=0.0)


def test_mcgd_matches_the_hand_computed_recursion() -> None:
    result = zeonta.mcgd([10.0, 11.0, 9.0, 12.0], length=10)
    np.testing.assert_allclose(
        result.to_numpy(), [10.0, 10.068301345536508, 9.900981074320383, 9.998256757959089]
    )


def test_mcgd_starts_at_the_first_close() -> None:
    result = zeonta.mcgd([42.0, 43.0, 41.0], length=10)
    assert result.iloc[0] == 42.0


def test_mcgd_holds_flat_rather_than_dividing_by_zero_when_price_hits_zero() -> None:
    """(Close/MD)^4 is exactly 0 when Close is 0, which would divide by
    zero in the update step — must hold the prior value instead, silently,
    and keep computing normally once price moves away from zero again."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", category=RuntimeWarning)
        result = zeonta.mcgd([10.0, 0.0, 5.0], length=10)
    np.testing.assert_allclose(result.to_numpy(), [10.0, 10.0, 2.0])


def test_trima_matches_the_hand_computed_double_sma_even_length() -> None:
    result = zeonta.trima([1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0], length=4)
    np.testing.assert_allclose(result.to_numpy(), [np.nan, np.nan, np.nan, 2.5, 3.5, 4.5, 5.5, 6.5])


def test_trima_is_exact_on_a_flat_series() -> None:
    result = zeonta.trima([7.0] * 10, length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 7.0)


def test_efficiency_ratio_is_one_on_a_perfectly_straight_ramp() -> None:
    result = zeonta.efficiency_ratio(list(range(1, 10)), length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 1.0)


def test_efficiency_ratio_is_zero_on_a_flat_series() -> None:
    result = zeonta.efficiency_ratio([5.0] * 10, length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 0.0)


def test_vidya_is_exact_on_a_flat_series() -> None:
    result = zeonta.vidya([5.0] * 20, length=5, cmo_length=4)
    np.testing.assert_allclose(result.dropna().to_numpy(), 5.0)


def test_vidya_recovers_after_an_interior_gap() -> None:
    values = [10.0, 11.0, 12.0, np.nan, 14.0, 15.0, 16.0, 17.0, 18.0, 19.0, 20.0, 21.0, 22.0]
    result = zeonta.vidya(values, length=5, cmo_length=4)
    assert result.iloc[8:].notna().all()


def test_frama_matches_an_independent_reimplementation() -> None:
    high = [12.0, 13.0, 11.0, 14.0, 15.0, 13.5, 16.0, 17.0, 15.5, 18.0]
    low = [10.0, 11.0, 9.0, 12.0, 13.0, 11.5, 14.0, 15.0, 13.5, 16.0]
    result = zeonta.frama(high, low, length=4)
    np.testing.assert_allclose(result.iloc[-1], 14.329829179803022)


def test_frama_outputs_midpoint_price_for_the_first_length_bars() -> None:
    high = [12.0, 13.0, 11.0, 14.0, 15.0, 13.5, 16.0, 17.0]
    low = [10.0, 11.0, 9.0, 12.0, 13.0, 11.5, 14.0, 15.0]
    result = zeonta.frama(high, low, length=4)
    expected_midpoint = (np.array(high[:4]) + np.array(low[:4])) / 2.0
    np.testing.assert_allclose(result.iloc[:4].to_numpy(), expected_midpoint)


def test_frama_is_exact_on_a_flat_series() -> None:
    result = zeonta.frama([10.0] * 20, [10.0] * 20, length=8)
    np.testing.assert_allclose(result.to_numpy(), 10.0)


def test_frama_rejects_an_odd_length() -> None:
    with pytest.raises(ValueError, match="'length' must be an even number"):
        zeonta.frama([1.0, 2.0], [0.5, 1.5], length=7)


def test_frama_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.frama([1.0, 2.0], [0.5, 1.5], length=0)


def test_gmma_columns_are_the_fixed_fast_and_slow_period_sets() -> None:
    columns = list(zeonta.gmma(list(range(70))).columns)
    assert columns == [
        "GMMAf_3",
        "GMMAf_5",
        "GMMAf_8",
        "GMMAf_10",
        "GMMAf_12",
        "GMMAf_15",
        "GMMAs_30",
        "GMMAs_35",
        "GMMAs_40",
        "GMMAs_45",
        "GMMAs_50",
        "GMMAs_60",
    ]


def test_gmma_each_column_matches_a_plain_ema_of_the_same_length() -> None:
    close = list(np.linspace(10, 60, 90))
    out = zeonta.gmma(close)
    for length in (*zeonta.GMMA_FAST_LENGTHS, *zeonta.GMMA_SLOW_LENGTHS):
        prefix = "GMMAf" if length in zeonta.GMMA_FAST_LENGTHS else "GMMAs"
        np.testing.assert_allclose(
            out[f"{prefix}_{length}"].to_numpy(),
            zeonta.ema(close, length=length).to_numpy(),
            equal_nan=True,
        )


def test_gmma_fast_group_sits_above_slow_group_in_a_clean_uptrend() -> None:
    close = list(np.linspace(10, 100, 200))
    out = zeonta.gmma(close).dropna()
    assert (out["GMMAf_15"] > out["GMMAs_30"]).all()
