"""Internal building blocks — the shared contracts everything else assumes."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from zeonta._core import (
    as_array,
    common_index,
    ema_values,
    first_full_window,
    require_aligned_index,
    rolling_linreg,
    rolling_max,
    rolling_mean,
    rolling_mean_abs_dev,
    rolling_std,
    rolling_wma,
    super_smoother_values,
    validate_choice,
    validate_fast_slow,
    validate_length,
    validate_multiplier,
    wilder_values,
    wrap_series,
)


def _reference_first_full_window(values: np.ndarray, length: int) -> int:
    """The original per-element scan, kept as the oracle for the vectorised one."""
    run = 0
    for i in range(values.shape[0]):
        run = run + 1 if np.isfinite(values[i]) else 0
        if run >= length:
            return i
    return -1


def _reference_seeded(values: np.ndarray, length: int, alpha: float) -> np.ndarray:
    """The original NumPy-scalar recursion behind ema_values()/wilder_values()."""
    out = np.full(values.shape[0], np.nan)
    seed = _reference_first_full_window(values, length)
    if seed < 0:
        return out
    out[seed] = values[seed - length + 1 : seed + 1].mean()
    previous = out[seed]
    for i in range(seed + 1, values.shape[0]):
        if np.isfinite(values[i]):
            previous = alpha * values[i] + (1.0 - alpha) * previous
        out[i] = previous
    return out


def _reference_super_smoother(values: np.ndarray, length: float) -> np.ndarray:
    """The original NumPy-scalar Super Smoother loop."""
    a1 = np.exp(-1.414 * np.pi / length)
    c2 = 2.0 * a1 * np.cos(1.414 * np.pi / length)
    c3 = -a1 * a1
    c1 = 1.0 - c2 - c3
    out = np.full(values.shape[0], np.nan)
    prev_price = f1 = f2 = np.nan
    for i in range(values.shape[0]):
        price = values[i]
        if not np.isfinite(price):
            out[i] = f1
            continue
        if not (np.isfinite(f1) and np.isfinite(f2) and np.isfinite(prev_price)):
            filtered = price
        else:
            filtered = c1 * (price + prev_price) / 2.0 + c2 * f1 + c3 * f2
        out[i] = filtered
        f2, f1, prev_price = f1, filtered, price
    return out


def _gappy_walk(size: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    values = 100.0 + rng.normal(size=size).cumsum()
    values[rng.random(size) < 0.03] = np.nan
    values[:7] = np.nan
    values[size // 2 : size // 2 + 4] = np.inf
    return values


class TestAsArray:
    def test_accepts_series_ndarray_and_list(self) -> None:
        expected = np.array([1.0, 2.0, 3.0])
        for value in (pd.Series(expected), expected, [1, 2, 3], (1, 2, 3)):
            np.testing.assert_allclose(as_array(value, "x"), expected)

    def test_result_is_always_float64(self) -> None:
        assert as_array(np.array([1, 2, 3], dtype="int32"), "x").dtype == np.float64

    def test_does_not_alias_the_caller_series(self) -> None:
        """Mutating our copy must not reach back into the user's data."""
        original = pd.Series([1.0, 2.0, 3.0])
        array = as_array(original, "x")
        array[0] = 99.0
        assert original.iloc[0] == 1.0

    def test_rejects_empty_input(self) -> None:
        with pytest.raises(ValueError, match="must not be empty"):
            as_array([], "close")

    def test_rejects_two_dimensional_input(self) -> None:
        with pytest.raises(ValueError, match="one-dimensional"):
            as_array(np.zeros((3, 2)), "close")  # type: ignore[arg-type]

    def test_rejects_non_numeric_input(self) -> None:
        with pytest.raises((TypeError, ValueError)):
            as_array(["a", "b"], "close")  # type: ignore[list-item]


class TestValidation:
    def test_length_must_be_a_plain_integer(self) -> None:
        with pytest.raises(ValueError, match="must be an integer"):
            validate_length(True)  # type: ignore[arg-type]

    def test_length_respects_the_minimum(self) -> None:
        with pytest.raises(ValueError, match="must be >= 2"):
            validate_length(1, minimum=2)

    def test_multiplier_rejects_non_finite_values(self) -> None:
        with pytest.raises(ValueError, match="must be finite"):
            validate_multiplier(float("inf"))

    def test_multiplier_with_minus_infinity_minimum_accepts_any_finite_real(self) -> None:
        assert validate_multiplier(-2.5, "q", minimum=-math.inf) == -2.5
        assert validate_multiplier(0, "q", minimum=-math.inf) == 0.0
        with pytest.raises(ValueError, match="'q' must be finite"):
            validate_multiplier(math.inf, "q", minimum=-math.inf)

    def test_fast_slow_returns_plain_ints_and_enforces_order(self) -> None:
        assert validate_fast_slow(np.int64(3), 5) == (3, 5)
        with pytest.raises(ValueError, match="'fast' must be smaller than 'slow', got fast=5"):
            validate_fast_slow(5, 5)
        with pytest.raises(ValueError, match="'short' must be smaller than 'long'"):
            validate_fast_slow(9, 4, "short", "long")
        with pytest.raises(ValueError, match="'fast' must be >= 2, got 1"):
            validate_fast_slow(1, 5, minimum=2)

    def test_choice_accepts_a_listed_value_and_names_the_options(self) -> None:
        assert validate_choice("ema", "mode", ("sma", "ema")) == "ema"
        with pytest.raises(ValueError, match="'mode' must be 'sma' or 'ema', got 'x'"):
            validate_choice("x", "mode", ("sma", "ema"))
        with pytest.raises(ValueError, match="'src' must be 'a', 'b' or 'c', got 'd'"):
            validate_choice("d", "src", ("a", "b", "c"))
        with pytest.raises(ValueError, match="'only' must be 'a', got 'b'"):
            validate_choice("b", "only", ("a",))

    def test_multiplier_rejects_zero(self) -> None:
        with pytest.raises(ValueError, match="must be > 0"):
            validate_multiplier(0.0)

    def test_common_index_finds_the_first_pandas_argument(self) -> None:
        series = pd.Series([1.0], index=["a"])
        assert common_index([1.0], series) is series.index
        assert common_index([1.0], np.array([1.0])) is None

    def test_wrap_series_rejects_a_mismatched_index(self) -> None:
        with pytest.raises(ValueError, match="does not match"):
            wrap_series(np.zeros(3), pd.RangeIndex(5), "X")


class TestRequireAlignedIndex:
    def test_passes_when_a_single_series_is_given(self) -> None:
        require_aligned_index(close=pd.Series([1.0, 2.0]))  # must not raise

    def test_passes_when_no_series_is_given(self) -> None:
        require_aligned_index(close=[1.0, 2.0], high=np.array([1.0, 2.0]))

    def test_passes_when_series_indices_match(self) -> None:
        index = pd.RangeIndex(3)
        require_aligned_index(
            close=pd.Series([1.0, 2.0, 3.0], index=index),
            high=pd.Series([1.0, 2.0, 3.0], index=index),
        )

    def test_passes_when_only_one_argument_is_a_series(self) -> None:
        """A plain array carries no index, so it cannot disagree with anything."""
        require_aligned_index(close=pd.Series([1.0, 2.0]), high=[9.0, 9.0])

    def test_rejects_series_with_same_length_but_different_index(self) -> None:
        with pytest.raises(ValueError, match="different indices"):
            require_aligned_index(
                close=pd.Series([1.0, 2.0], index=[0, 1]),
                high=pd.Series([1.0, 2.0], index=[10, 11]),
            )

    def test_rejects_indices_that_differ_only_in_order(self) -> None:
        with pytest.raises(ValueError, match="different indices"):
            require_aligned_index(
                close=pd.Series([1.0, 2.0], index=[0, 1]),
                high=pd.Series([1.0, 2.0], index=[1, 0]),
            )

    def test_error_names_both_offending_arguments(self) -> None:
        with pytest.raises(ValueError, match="'high' and 'close'"):
            require_aligned_index(
                close=pd.Series([1.0], index=[0]),
                high=pd.Series([1.0], index=[9]),
            )


class TestRolling:
    def test_mean_matches_pandas(self) -> None:
        values = np.arange(10.0)
        np.testing.assert_allclose(
            rolling_mean(values, 3), pd.Series(values).rolling(3).mean(), equal_nan=True
        )

    def test_warmup_is_exactly_length_minus_one(self) -> None:
        assert np.isnan(rolling_mean(np.arange(10.0), 4)[:3]).all()
        assert np.isfinite(rolling_mean(np.arange(10.0), 4)[3:]).all()

    def test_shorter_input_than_window_is_all_nan(self) -> None:
        assert np.isnan(rolling_max(np.arange(3.0), 5)).all()

    def test_a_nan_poisons_only_the_windows_containing_it(self) -> None:
        values = np.array([1.0, 2.0, np.nan, 4.0, 5.0, 6.0])
        result = rolling_mean(values, 2)
        assert np.isnan(result[2]) and np.isnan(result[3])
        assert np.isfinite(result[4])

    def test_std_defaults_to_the_population_estimate(self) -> None:
        values = np.array([1.0, 2.0, 3.0, 4.0])
        np.testing.assert_allclose(rolling_std(values, 4)[-1], np.std(values))
        np.testing.assert_allclose(rolling_std(values, 4, ddof=1)[-1], np.std(values, ddof=1))

    def test_mean_abs_dev_matches_the_definition(self) -> None:
        values = np.array([1.0, 2.0, 6.0])
        expected = np.abs(values - values.mean()).mean()
        np.testing.assert_allclose(rolling_mean_abs_dev(values, 3)[-1], expected)

    def test_wma_weights_the_most_recent_bar_the_heaviest(self) -> None:
        values = np.array([1.0, 2.0, 3.0])
        expected = (1 * 1.0 + 2 * 2.0 + 3 * 3.0) / (1 + 2 + 3)
        np.testing.assert_allclose(rolling_wma(values, 3)[-1], expected)

    def test_wma_of_a_constant_series_is_that_constant(self) -> None:
        np.testing.assert_allclose(rolling_wma(np.full(10, 4.0), 5)[-1], 4.0)

    def test_wma_matches_a_direct_dot_product(self) -> None:
        rng = np.random.default_rng(5)
        values = rng.normal(0, 1, 20)
        length = 6
        weights = np.arange(1, length + 1, dtype="float64")
        expected = values[-length:] @ weights / weights.sum()
        np.testing.assert_allclose(rolling_wma(values, length)[-1], expected)

    def test_linreg_recovers_a_known_line(self) -> None:
        values = 3.0 + 2.0 * np.arange(20.0)
        fit = rolling_linreg(values, 5)
        np.testing.assert_allclose(fit.slope[-1], 2.0)
        np.testing.assert_allclose(fit.endpoint[-1], values[-1])
        np.testing.assert_allclose(fit.intercept[-1], values[-5])

    def test_linreg_residual_std_is_zero_on_a_perfect_line(self) -> None:
        """Scatter is measured about the fitted line, not about the window mean.

        A straight line has zero scatter about itself, but a large deviation
        about its mean — this is exactly the distinction a regression channel
        depends on.
        """
        values = 3.0 + 2.0 * np.arange(20.0)
        fit = rolling_linreg(values, 5)
        np.testing.assert_allclose(fit.residual_std[-1], 0.0, atol=1e-12)
        assert rolling_std(values, 5)[-1] > 2.0

    def test_linreg_residual_std_matches_a_direct_fit(self) -> None:
        rng = np.random.default_rng(11)
        values = np.cumsum(rng.normal(0, 1, 40))
        fit = rolling_linreg(values, 10)
        window = values[-10:]
        x = np.arange(10.0)
        slope, intercept = np.polyfit(x, window, 1)
        residuals = window - (intercept + slope * x)
        np.testing.assert_allclose(fit.residual_std[-1], np.sqrt((residuals**2).mean()))

    def test_linreg_needs_at_least_two_points(self) -> None:
        with pytest.raises(ValueError, match="must be >= 2"):
            rolling_linreg(np.arange(10.0), 1)


class TestSmoothing:
    def test_first_full_window_skips_leading_nans(self) -> None:
        values = np.array([np.nan, np.nan, 1.0, 2.0, 3.0])
        assert first_full_window(values, 3) == 4

    def test_first_full_window_returns_minus_one_when_impossible(self) -> None:
        assert first_full_window(np.array([np.nan, 1.0]), 3) == -1

    def test_ema_alpha_is_two_over_length_plus_one(self) -> None:
        values = np.array([1.0, 2.0, 3.0, 4.0])
        result = ema_values(values, 3)
        # seed = mean(1,2,3) = 2 ; next = 0.5*4 + 0.5*2 = 3
        np.testing.assert_allclose(result[2:], [2.0, 3.0])

    def test_wilder_alpha_is_one_over_length(self) -> None:
        values = np.array([1.0, 2.0, 3.0, 6.0])
        result = wilder_values(values, 3)
        # seed = 2 ; next = (2*2 + 6)/3 = 10/3
        np.testing.assert_allclose(result[3], 10 / 3)

    def test_length_one_returns_the_input(self) -> None:
        values = np.array([1.0, 5.0, 2.0])
        np.testing.assert_allclose(ema_values(values, 1), values)
        np.testing.assert_allclose(wilder_values(values, 1), values)

    def test_both_smoothers_converge_to_a_constant(self) -> None:
        values = np.full(200, 4.0)
        np.testing.assert_allclose(ema_values(values, 20)[-1], 4.0)
        np.testing.assert_allclose(wilder_values(values, 20)[-1], 4.0)

    def test_wilder_is_slower_than_ema_at_the_same_length(self) -> None:
        values = np.concatenate([np.zeros(50), np.ones(20)])
        assert wilder_values(values, 10)[-1] < ema_values(values, 10)[-1]

    def test_first_full_window_with_no_full_window_despite_enough_bars(self) -> None:
        assert first_full_window(np.array([1.0, np.nan, 1.0, np.nan, 1.0]), 2) == -1

    def test_first_full_window_with_a_non_positive_length_is_the_first_bar(self) -> None:
        assert first_full_window(np.array([np.nan, 1.0]), 0) == 0

    def test_first_full_window_matches_the_per_element_scan(self) -> None:
        rng = np.random.default_rng(5)
        for _ in range(300):
            values = rng.normal(size=int(rng.integers(1, 30)))
            values[rng.random(values.size) < rng.random()] = np.nan
            for length in range(1, 8):
                assert first_full_window(values, length) == _reference_first_full_window(
                    values, length
                )

    @pytest.mark.parametrize("length", [2, 14, 20])
    def test_recursive_smoothers_are_bit_identical_to_the_numpy_scalar_loop(
        self, length: int
    ) -> None:
        """The plain-float fast path must not change a single bit, NaN gaps included."""
        values = _gappy_walk(20_000, seed=length)
        ema = ema_values(values, length)
        wilder = wilder_values(values, length)
        assert ema.tobytes() == _reference_seeded(values, length, 2.0 / (length + 1.0)).tobytes()
        assert wilder.tobytes() == _reference_seeded(values, length, 1.0 / length).tobytes()

    @pytest.mark.parametrize("length", [10.0, 7.5])
    def test_super_smoother_is_bit_identical_to_the_numpy_scalar_loop(self, length: float) -> None:
        values = _gappy_walk(20_000, seed=int(length))
        result = super_smoother_values(values, length)
        assert result.dtype == np.float64
        assert result.tobytes() == _reference_super_smoother(values, length).tobytes()


def test_validate_wavelet_rejects_unknown_names_and_non_strings() -> None:
    from zeonta._core import validate_wavelet

    assert validate_wavelet("db4") == "db4"
    for bad in ("not-a-wavelet", 4, None):
        with pytest.raises(ValueError, match="'wavelet' must be a discrete wavelet"):
            validate_wavelet(bad)  # type: ignore[arg-type]


def test_wavelet_indicators_reject_a_bad_wavelet_even_on_short_input() -> None:
    """PyWavelets only complains once a full window is decomposed, so this
    must be checked up front — otherwise a short input accepts any string."""
    import zeonta

    for func in (zeonta.wavelet_denoise, zeonta.wavelet_variance):
        with pytest.raises(ValueError, match="'wavelet'"):
            func([1.0, 2.0, 3.0], wavelet="nope")
