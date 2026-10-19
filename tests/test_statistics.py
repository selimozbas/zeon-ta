"""Statistics — golden values traced by hand, and cross-checks against pandas'
own rolling .skew()/.kurt() for the two indicators built to match them exactly.
"""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import pytest

import zeonta


def test_stddev_matches_the_hand_computed_population_std() -> None:
    result = zeonta.stddev([1.0, 2.0, 3.0, 4.0], length=4)
    np.testing.assert_allclose(result.iloc[-1], np.std([1.0, 2.0, 3.0, 4.0], ddof=0))


def test_stddev_supports_sample_ddof() -> None:
    result = zeonta.stddev([1.0, 2.0, 3.0, 4.0], length=4, ddof=1)
    np.testing.assert_allclose(result.iloc[-1], np.std([1.0, 2.0, 3.0, 4.0], ddof=1))


def test_variance_is_stddev_squared() -> None:
    values = [1.0, 5.0, 2.0, 8.0, 3.0, 9.0]
    std = zeonta.stddev(values, length=4)
    var = zeonta.variance(values, length=4)
    np.testing.assert_allclose(var.dropna().to_numpy(), (std.dropna() ** 2).to_numpy())


def test_zscore_is_zero_when_price_equals_the_rolling_mean() -> None:
    values = [10.0, 12.0, 8.0, 10.0]
    result = zeonta.zscore(values, length=4)
    np.testing.assert_allclose(result.iloc[-1], 0.0, atol=1e-12)


def test_zscore_is_nan_on_a_flat_window() -> None:
    result = zeonta.zscore([5.0] * 20, length=10)
    assert result.dropna().empty


def test_skewness_matches_pandas_own_rolling_skew() -> None:
    rng = np.random.default_rng(0)
    values = pd.Series(rng.normal(size=60))
    ours = zeonta.skewness(values, length=15)
    theirs = values.rolling(15).skew()
    np.testing.assert_allclose(ours.dropna().to_numpy(), theirs.dropna().to_numpy())


def test_kurtosis_matches_pandas_own_rolling_kurt() -> None:
    rng = np.random.default_rng(1)
    values = pd.Series(rng.normal(size=60))
    ours = zeonta.kurtosis(values, length=15)
    theirs = values.rolling(15).kurt()
    np.testing.assert_allclose(ours.dropna().to_numpy(), theirs.dropna().to_numpy())


def test_mad_is_robust_to_a_single_outlier_unlike_stddev() -> None:
    calm = [10.0, 10.1, 9.9, 10.0, 10.05]
    with_outlier = [10.0, 10.1, 9.9, 10.0, 500.0]
    mad_calm = zeonta.mad(calm, length=5).iloc[-1]
    mad_outlier = zeonta.mad(with_outlier, length=5).iloc[-1]
    std_calm = zeonta.stddev(calm, length=5).iloc[-1]
    std_outlier = zeonta.stddev(with_outlier, length=5).iloc[-1]
    assert mad_outlier / mad_calm < std_outlier / std_calm


def test_ffd_matches_a_hand_traced_binomial_weight_recursion() -> None:
    """d=0.5, threshold=0.2 truncates to just two weights: w0=1, w1=-0.5
    (w2 = -w1*(0.5-1)/2 = -0.125, whose magnitude is below the threshold and
    so is not kept). FFD[t] is then just Close[t] - 0.5*Close[t-1]."""
    closes = [100.0, 101.0, 99.0, 102.0]
    result = zeonta.ffd(closes, d=0.5, threshold=0.2)
    expected = [np.nan, 101.0 - 0.5 * 100.0, 99.0 - 0.5 * 101.0, 102.0 - 0.5 * 99.0]
    np.testing.assert_allclose(result.to_numpy(), expected)


def test_ffd_preserves_more_correlation_than_plain_differencing() -> None:
    """The whole point of fractional (vs. integer) differencing: on a
    long-memory (random-walk) series, FFD's output should still track the
    original level far more closely than a plain first difference does."""
    rng = np.random.default_rng(2)
    raw = 100.0 + np.cumsum(rng.normal(size=2000))

    ffd_values = zeonta.ffd(raw, d=0.4, threshold=1e-4).to_numpy()
    diff_values = np.diff(raw, prepend=np.nan)

    valid = ~np.isnan(ffd_values)
    corr_ffd = np.corrcoef(raw[valid], ffd_values[valid])[0, 1]
    corr_diff = np.corrcoef(raw[valid], diff_values[valid])[0, 1]
    assert corr_ffd > corr_diff


def test_ffd_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.ffd([1.0, 2.0, 3.0])  # default threshold needs far more than 3 bars
    assert len(result) == 3
    assert result.isna().all()


@pytest.mark.parametrize("bad_d", [0.0, 1.0, -0.5, 1.5])
def test_ffd_rejects_d_outside_open_unit_interval(bad_d: float) -> None:
    with pytest.raises(ValueError, match="'d'"):
        zeonta.ffd([1.0, 2.0, 3.0], d=bad_d)


@pytest.mark.parametrize("bad_threshold", [0.0, 1.0, -0.1, 1.1])
def test_ffd_rejects_threshold_outside_open_unit_interval(bad_threshold: float) -> None:
    with pytest.raises(ValueError, match="'threshold'"):
        zeonta.ffd([1.0, 2.0, 3.0], threshold=bad_threshold)


def test_log_return_matches_the_hand_computed_value() -> None:
    result = zeonta.log_return([100.0, 110.0, 121.0], length=1)
    np.testing.assert_allclose(result.dropna().to_numpy(), [np.log(1.1), np.log(1.1)])


def test_log_return_is_additive_across_bars() -> None:
    """The whole reason to prefer this over roc(): summing single-bar log
    returns over a window equals the log return over the whole window."""
    values = [100.0, 105.0, 98.0, 112.0]
    single_bar = zeonta.log_return(values, length=1).dropna()
    whole_window = zeonta.log_return(values, length=3).dropna()
    np.testing.assert_allclose(single_bar.sum(), whole_window.iloc[-1])


def test_cumulative_return_is_zero_on_the_first_bar() -> None:
    result = zeonta.cumulative_return([100.0, 110.0, 90.0])
    assert result.iloc[0] == 0.0


def test_cumulative_return_matches_the_hand_computed_percentage() -> None:
    result = zeonta.cumulative_return([100.0, 110.0, 90.0])
    np.testing.assert_allclose(result.to_numpy(), [0.0, 10.0, -10.0])


def test_cumulative_return_changes_every_earlier_value_with_more_history() -> None:
    """Documented, deliberate behaviour: unlike every length-windowed
    indicator here, prepending history moves the anchor (bar 0) and so
    changes every previously computed value."""
    short = zeonta.cumulative_return([100.0, 110.0, 90.0])
    longer = zeonta.cumulative_return([50.0, 100.0, 110.0, 90.0])
    assert not np.allclose(short.to_numpy(), longer.iloc[1:].to_numpy())


def test_skewness_rejects_a_window_below_three() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.skewness([1.0, 2.0, 3.0], length=2)


def test_kurtosis_rejects_a_window_below_four() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.kurtosis([1.0, 2.0, 3.0, 4.0], length=3)


def test_drawdown_is_zero_at_every_new_high() -> None:
    result = zeonta.drawdown([10.0, 12.0, 15.0, 20.0])
    np.testing.assert_allclose(result.to_numpy(), [0.0, 0.0, 0.0, 0.0])


def test_drawdown_matches_the_hand_computed_percentage_from_the_running_peak() -> None:
    result = zeonta.drawdown([10.0, 12.0, 11.0, 15.0, 9.0])
    np.testing.assert_allclose(result.to_numpy(), [0.0, 0.0, -8.333333333333334, 0.0, -40.0])


def test_drawdown_survives_a_gap_by_holding_the_last_real_peak() -> None:
    """Regression guard for the ``np.maximum.accumulate`` bug class already
    fixed in ``adl()``: one missing bar must not poison every later running
    peak with ``NaN`` forever."""
    values = [10.0, 12.0, np.nan, 8.0, 15.0]
    result = zeonta.drawdown(values)
    assert np.isnan(result.iloc[2])
    np.testing.assert_allclose(result.iloc[3], (8.0 - 12.0) / 12.0 * 100.0)
    np.testing.assert_allclose(result.iloc[4], 0.0)


def test_realized_skewness_matches_a_hand_computed_value() -> None:
    close = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0]
    result = zeonta.realized_skewness(close, length=5)

    log_returns = np.diff(np.log(close))
    n = 5
    window = log_returns[-n:]
    rvar = float(np.sum(window**2))
    expected = np.sqrt(n) * float(np.sum(window**3)) / rvar**1.5

    np.testing.assert_allclose(result.iloc[-1], expected)
    assert result.iloc[:-1].isna().all()


def test_realized_kurtosis_matches_a_hand_computed_value() -> None:
    close = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0]
    result = zeonta.realized_kurtosis(close, length=5)

    log_returns = np.diff(np.log(close))
    n = 5
    window = log_returns[-n:]
    rvar = float(np.sum(window**2))
    expected = n * float(np.sum(window**4)) / rvar**2

    np.testing.assert_allclose(result.iloc[-1], expected)
    assert result.iloc[:-1].isna().all()


def test_realized_kurtosis_is_always_non_negative(ohlcv: pd.DataFrame) -> None:
    result = zeonta.realized_kurtosis(ohlcv["close"], length=20)
    assert (result.dropna() >= 0.0).all()


def test_realized_skewness_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.realized_skewness([1.0, 2.0], length=20)
    assert len(result) == 2
    assert result.isna().all()


def test_realized_skewness_rejects_length_below_two() -> None:
    with pytest.raises(ValueError, match="'length' must be >= 2"):
        zeonta.realized_skewness([1.0, 2.0, 3.0], length=1)


def test_realized_kurtosis_rejects_length_below_two() -> None:
    with pytest.raises(ValueError, match="'length' must be >= 2"):
        zeonta.realized_kurtosis([1.0, 2.0, 3.0], length=1)


def test_realized_skewness_and_kurtosis_negative_on_an_injected_crash() -> None:
    """Amaya et al.'s own cross-sectional result is about *future* returns
    following *lagged* realized skewness/kurtosis, not a same-window
    identity — the direction actually guaranteed by the formula itself is
    that a window's own realized skewness has the same *sign* as its own
    sum of cubed returns (since RVar^1.5 > 0), and its realized kurtosis is
    always non-negative. A single large negative return within an
    otherwise calm window makes the cubed-return sum negative, so realized
    skewness on that window must come out negative."""
    rng = np.random.default_rng(4)
    returns = rng.normal(scale=0.005, size=30)
    returns[15] = -0.1  # a single large crash return
    close = 100.0 * np.cumprod(1.0 + returns)
    close = np.concatenate(([100.0], close))

    result = zeonta.realized_skewness(close, length=30).iloc[-1]
    assert result < 0.0


def test_cdar_matches_a_hand_computed_worst_fraction_average() -> None:
    close = [100.0, 90.0, 80.0, 70.0, 60.0]
    result = zeonta.cdar(close, length=5, alpha=0.6)
    # drawdown magnitudes are [0, 10, 20, 30, 40]; k=ceil(0.4*5)=2;
    # mean of the two worst (40, 30) = 35.0
    np.testing.assert_allclose(result.iloc[-1], 35.0)
    assert result.iloc[:-1].isna().all()


def test_cdar_is_between_average_and_maximum_drawdown() -> None:
    """CDaR contains the average drawdown (alpha -> 0) and the maximal
    drawdown (alpha -> 1) as its own limiting cases (Chekhlov et al.,
    2005)."""
    rng = np.random.default_rng(5)
    close = 100.0 * np.cumprod(1.0 + rng.normal(scale=0.01, size=100))
    magnitude = -zeonta.drawdown(close).to_numpy()
    window = magnitude[-50:]

    mid_cdar = zeonta.cdar(close, length=50, alpha=0.9).iloc[-1]
    average = window.mean()
    maximum = window.max()

    assert average <= mid_cdar <= maximum


def test_cdar_short_input_is_all_nan_not_an_error() -> None:
    result = zeonta.cdar([1.0, 2.0], length=100)
    assert len(result) == 2
    assert result.isna().all()


def test_cdar_rejects_length_below_two() -> None:
    with pytest.raises(ValueError, match="'length' must be >= 2"):
        zeonta.cdar([1.0, 2.0, 3.0], length=1)


def test_cdar_rejects_alpha_outside_zero_one() -> None:
    with pytest.raises(ValueError, match="'alpha' must satisfy 0 < alpha < 1"):
        zeonta.cdar([1.0, 2.0, 3.0], length=2, alpha=1.0)


# --- output-name collisions: a value-affecting ddof must reach the name ------


@pytest.mark.parametrize(("func_name", "base"), [("stddev", "STDDEV"), ("variance", "VAR")])
def test_ddof_is_appended_to_the_name_only_when_non_default(func_name: str, base: str) -> None:
    func = getattr(zeonta, func_name)
    close = [1.0, 2.0, 4.0, 3.0, 5.0]
    default = func(close, length=4)
    explicit_default = func(close, length=4, ddof=0)
    sample = func(close, length=4, ddof=1)
    assert default.name == explicit_default.name == f"{base}_4"
    assert sample.name == f"{base}_4_ddof=1"
    # The values really differ, so a shared name would have been a silent collision.
    assert sample.iloc[-1] > default.iloc[-1]
    combined = pd.concat([default, sample], axis=1)
    assert not combined.columns.duplicated().any()


@pytest.mark.parametrize("func_name", ["stddev", "variance", "bbands"])
@pytest.mark.parametrize("bad_ddof", [-1, 2.5, float("nan"), True])
def test_ddof_must_be_a_non_negative_integer(func_name: str, bad_ddof: object) -> None:
    with pytest.raises(ValueError, match="'ddof' must be"):
        getattr(zeonta, func_name)([1.0, 2.0, 3.0, 4.0, 5.0], length=4, ddof=bad_ddof)


@pytest.mark.parametrize("func_name", ["stddev", "variance", "bbands"])
def test_ddof_not_below_length_is_rejected_even_on_a_short_input(func_name: str) -> None:
    """ddof >= length leaves no degrees of freedom. rolling_std already raised
    for it, but only once the input filled a window — a short input used to
    return all-NaN silently instead."""
    with pytest.raises(ValueError, match="greater than ddof=4"):
        getattr(zeonta, func_name)([1.0, 2.0], length=4, ddof=4)
    with pytest.raises(ValueError, match="greater than ddof=4"):
        getattr(zeonta, func_name)([1.0] * 10, length=4, ddof=4)


def test_ddof_accepts_a_numpy_integer() -> None:
    result = zeonta.stddev([1.0, 2.0, 3.0, 4.0], length=4, ddof=np.int64(1))
    assert result.name == "STDDEV_4_ddof=1"


# --- a price of exactly 0 must be NaN, not inf, and must not linger -----------

_N, _ZERO = 40, 15
_CLOSE = 100.0 + 3.0 * np.sin(np.arange(_N) * 0.9) + 0.1 * np.arange(_N)
_OPEN = _CLOSE + 0.5 * np.cos(np.arange(_N) * 1.3)
_HIGH = np.maximum(_OPEN, _CLOSE) + 1.0
_LOW = np.minimum(_OPEN, _CLOSE) - 1.0
_VOLUME = 1000.0 + 200.0 * (np.arange(_N) % 3)


def _zeroed(values: np.ndarray) -> np.ndarray:
    out = values.copy()
    out[_ZERO] = 0.0
    return out


def _first_column(result: pd.Series | pd.DataFrame) -> np.ndarray:
    frame = result.to_frame() if isinstance(result, pd.Series) else result
    column: np.ndarray = frame.iloc[:, 0].to_numpy()
    return column


# name -> (call(open, high, low, close), input that gets the zero,
#          bars after the zero bar until values are back to the clean ones)
_ZERO_PRICE_CASES = {
    "log_return": (lambda o, h, lo, c: zeonta.log_return(c), "close", 2),
    "cumulative_return": (lambda o, h, lo, c: zeonta.cumulative_return(c), "close", 1),
    "drawdown": (lambda o, h, lo, c: zeonta.drawdown(c), "close", 1),
    "realized_skewness": (lambda o, h, lo, c: zeonta.realized_skewness(c, length=5), "close", 6),
    "realized_kurtosis": (lambda o, h, lo, c: zeonta.realized_kurtosis(c, length=5), "close", 6),
    "bipower_variation": (lambda o, h, lo, c: zeonta.bipower_variation(c, window=5), "close", 6),
    "realized_semivariance": (
        lambda o, h, lo, c: zeonta.realized_semivariance(c, length=5),
        "close",
        6,
    ),
    "roll_spread": (lambda o, h, lo, c: zeonta.roll_spread(c, length=6), "close", 6),
    "amihud_illiquidity": (
        lambda o, h, lo, c: zeonta.amihud_illiquidity(c, _VOLUME, length=5),
        "close",
        6,
    ),
    "parkinson_volatility": (
        lambda o, h, lo, c: zeonta.parkinson_volatility(h, lo, length=5),
        "low",
        5,
    ),
    "garman_klass_volatility": (
        lambda o, h, lo, c: zeonta.garman_klass_volatility(o, h, lo, c, length=5),
        "low",
        5,
    ),
    "rogers_satchell_volatility": (
        lambda o, h, lo, c: zeonta.rogers_satchell_volatility(o, h, lo, c, length=5),
        "low",
        5,
    ),
    "yang_zhang_volatility": (
        lambda o, h, lo, c: zeonta.yang_zhang_volatility(o, h, lo, c, length=5),
        "close",
        6,
    ),
    "abdi_ranaldo_spread": (lambda o, h, lo, c: zeonta.abdi_ranaldo_spread(h, lo, c), "low", 2),
    "corwin_schultz_spread": (lambda o, h, lo, c: zeonta.corwin_schultz_spread(h, lo), "low", 2),
}


@pytest.mark.parametrize("case", sorted(_ZERO_PRICE_CASES))
def test_a_zero_price_is_nan_not_inf_and_recovers_once_it_leaves_the_window(case: str) -> None:
    """[..., 0, ...] used to produce ±inf (log_return gave [nan, -inf, inf]) or
    an inf-minus-inf RuntimeWarning, depending on the function. A non-positive
    price must instead behave like a missing bar: NaN where it is used, no
    warning, and the exact clean values back once it has left the window."""
    call, field, recover_after = _ZERO_PRICE_CASES[case]
    inputs = {"open": _OPEN, "high": _HIGH, "low": _LOW, "close": _CLOSE}
    clean = _first_column(call(inputs["open"], inputs["high"], inputs["low"], inputs["close"]))
    inputs[field] = _zeroed(inputs[field])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = call(inputs["open"], inputs["high"], inputs["low"], inputs["close"])
    values = _first_column(result)

    assert not np.isinf(values).any()
    assert np.isnan(values[_ZERO])
    recovered = _ZERO + recover_after
    np.testing.assert_allclose(values[recovered:], clean[recovered:], equal_nan=True)
    assert np.isfinite(values[recovered:]).any()


def test_log_return_across_a_zero_price_is_nan_not_inf() -> None:
    result = zeonta.log_return([100.0, 0.0, 100.0, 110.0])
    np.testing.assert_allclose(
        result.to_numpy(), [np.nan, np.nan, np.nan, np.log(1.1)], equal_nan=True
    )


def _pvt_step(values: np.ndarray) -> np.ndarray:
    return np.diff(values)


def _index_step(values: np.ndarray) -> np.ndarray:
    return values[1:] / values[:-1]


@pytest.mark.parametrize(
    ("func_name", "step"), [("pvt", _pvt_step), ("nvi", _index_step), ("pvi", _index_step)]
)
def test_running_volume_totals_treat_a_zero_close_as_a_gap(func_name: str, step: object) -> None:
    """A zero close used to make PVT book a -100% move into it (and drop the move
    out of it), and pinned NVI/PVI at 0 forever after. It is now a gap: neither
    the move into nor out of it contributes, and later moves resume normally."""
    func = getattr(zeonta, func_name)
    # Alternating volume so both indices keep moving, phased so that the zero
    # bar itself is one where this index moves (volume falls there for NVI,
    # rises for PVI) — the case that used to drive the index to 0 for good.
    quiet, busy = (1500.0, 1000.0) if func_name == "nvi" else (1000.0, 1500.0)
    volume = np.where(np.arange(_N) % 2 == _ZERO % 2, busy, quiet)
    clean = func(_CLOSE, volume).to_numpy()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        result = func(_zeroed(_CLOSE), volume).to_numpy()
    assert np.isfinite(result).all()
    assert result[_ZERO] == result[_ZERO - 1]
    assert result[_ZERO + 1] == result[_ZERO]
    assert callable(step)
    np.testing.assert_allclose(step(result)[_ZERO + 1 :], step(clean)[_ZERO + 1 :])
    assert result[-1] != 0.0


def test_cumulative_return_with_a_non_positive_anchor_is_all_nan_not_inf() -> None:
    result = zeonta.cumulative_return([0.0, 100.0, 110.0])
    assert result.isna().all()


def test_drawdown_treats_non_positive_prices_as_missing() -> None:
    """A zero or negative price is not a real price; it must not set the peak or
    produce a positive "drawdown", and later bars recover."""
    result = zeonta.drawdown([10.0, 0.0, -5.0, 8.0, 12.0, 9.0])
    np.testing.assert_allclose(
        result.to_numpy(), [0.0, np.nan, np.nan, -20.0, 0.0, -25.0], equal_nan=True
    )
