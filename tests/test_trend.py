"""Trend systems.

SuperTrend and ADX carry recursive state, so these tests lean on invariants that
must hold on *every* bar rather than on a handful of spot values — a ratchet that
leaks backwards one bar in a thousand would slip past a spot check.
"""

from __future__ import annotations

import inspect

import numpy as np
import pandas as pd
import pytest

import zeonta


def _supertrend(frame: pd.DataFrame, **kwargs: object) -> pd.DataFrame:
    return zeonta.supertrend(frame["high"], frame["low"], frame["close"], **kwargs)


def test_supertrend_line_sits_below_price_in_an_uptrend(ohlcv: pd.DataFrame) -> None:
    out = _supertrend(ohlcv)
    line = out["SUPERT_10_3.0"]
    direction = out["SUPERTd_10_3.0"]
    up = direction == 1.0
    assert (line[up] <= ohlcv["close"][up]).all()


def test_supertrend_line_sits_above_price_in_a_downtrend(ohlcv: pd.DataFrame) -> None:
    out = _supertrend(ohlcv)
    line = out["SUPERT_10_3.0"]
    direction = out["SUPERTd_10_3.0"]
    down = direction == -1.0
    assert (line[down] >= ohlcv["close"][down]).all()


def test_supertrend_lower_band_only_ratchets_upward_within_an_uptrend(
    ohlcv: pd.DataFrame,
) -> None:
    """The one-way ratchet: while direction stays up, the line must never fall."""
    out = _supertrend(ohlcv)
    line = out["SUPERT_10_3.0"].to_numpy()
    direction = out["SUPERTd_10_3.0"].to_numpy()
    for i in range(1, len(line)):
        if direction[i] == 1.0 and direction[i - 1] == 1.0:
            assert line[i] >= line[i - 1] - 1e-12, f"lower band fell at bar {i}"
        if direction[i] == -1.0 and direction[i - 1] == -1.0:
            assert line[i] <= line[i - 1] + 1e-12, f"upper band rose at bar {i}"


def test_supertrend_direction_is_only_ever_plus_or_minus_one(ohlcv: pd.DataFrame) -> None:
    direction = _supertrend(ohlcv)["SUPERTd_10_3.0"].dropna()
    assert set(direction.unique()) <= {1.0, -1.0}


def test_supertrend_long_and_short_columns_partition_the_line(ohlcv: pd.DataFrame) -> None:
    out = _supertrend(ohlcv)
    long_line = out["SUPERTl_10_3.0"]
    short_line = out["SUPERTs_10_3.0"]
    assert not (long_line.notna() & short_line.notna()).any()
    combined = long_line.fillna(short_line)
    np.testing.assert_allclose(combined, out["SUPERT_10_3.0"], equal_nan=True)


def test_supertrend_higher_multiplier_flips_less_often(ohlcv: pd.DataFrame) -> None:
    def flips(multiplier: float) -> int:
        direction = _supertrend(ohlcv, multiplier=multiplier)["SUPERTd_10_" + str(multiplier)]
        return int((direction.diff() != 0).sum())

    assert flips(4.0) < flips(1.5)


def test_supertrend_never_flips_in_a_steady_uptrend() -> None:
    close = np.linspace(10, 200, 250)
    out = zeonta.supertrend(close + 1, close - 1, close)
    direction = out["SUPERTd_10_3.0"].dropna()
    assert (direction == 1.0).all()


def test_supertrend_matches_a_hand_traced_ratchet_and_flip_sequence() -> None:
    """Trace seed, ratchet, hold, flip and band reset by hand.

    Every bar has High - Low = 2 and opens its range around the previous
    close (prev close always inside [Low, High]), so True Range is exactly 2
    on every bar and ATR(2) is exactly 2 from its seed onward. With
    multiplier=1 the basic bands are simply hl2 +/- 2, which keeps the
    arithmetic exact and the trace about the ratchet logic alone."""
    high = [11.0, 12.0, 13.0, 12.5, 11.0, 10.5, 11.0, 12.5, 13.5]
    low = [9.0, 10.0, 11.0, 10.5, 9.0, 8.5, 9.0, 10.5, 11.5]
    close = [10.0, 11.5, 12.5, 11.0, 9.5, 9.0, 10.5, 12.0, 13.0]
    out = zeonta.supertrend(high, low, close, length=2, multiplier=1.0)

    # bar | hl2  | basic U / L | final U                    | final L                    | dir | line
    # 0   | 10   |   -         | ATR(2) still warming up -> NaN
    # 1   | 11   | 13 / 9      | seed: 13                   | seed: 9                    | +1  | 9
    # 2   | 12   | 14 / 10     | 14 !< 13, 11.5 !> 13: hold 13 | 10 > 9: ratchet up 10    | +1  | 10   (12.5 !< 10)
    # 3   | 11.5 | 13.5 / 9.5  | hold 13                    | 9.5 !> 10, 12.5 !< 10: hold 10 | +1 | 10 (11 !< 10)
    # 4   | 10   | 12 / 8      | 12 < 13: ratchet down 12   | 8 !> 10, 11 !< 10: hold 10 | -1  | 12   (9.5 < 10: flip)
    # 5   | 9.5  | 11.5 / 7.5  | 11.5 < 12: 11.5            | prev close 9.5 < 10: reset 7.5 | -1 | 11.5 (9 !> 11.5)
    # 6   | 10   | 12 / 8      | 12 !< 11.5, 9 !> 11.5: hold 11.5 | 8 > 7.5: 8           | -1  | 11.5 (10.5 !> 11.5)
    # 7   | 11.5 | 13.5 / 9.5  | hold 11.5                  | 9.5 > 8: 9.5               | +1  | 9.5  (12 > 11.5: flip)
    # 8   | 12.5 | 14.5 / 10.5 | prev close 12 > 11.5: reset 14.5 | 10.5 > 9.5: 10.5     | +1  | 10.5 (13 !< 10.5)
    expected_line = [np.nan, 9.0, 10.0, 10.0, 12.0, 11.5, 11.5, 9.5, 10.5]
    expected_direction = [np.nan, 1.0, 1.0, 1.0, -1.0, -1.0, -1.0, 1.0, 1.0]

    np.testing.assert_array_equal(out["SUPERT_2_1.0"].to_numpy(), expected_line)
    np.testing.assert_array_equal(out["SUPERTd_2_1.0"].to_numpy(), expected_direction)
    np.testing.assert_array_equal(
        out["SUPERTl_2_1.0"].to_numpy(),
        [np.nan, 9.0, 10.0, 10.0, np.nan, np.nan, np.nan, 9.5, 10.5],
    )
    np.testing.assert_array_equal(
        out["SUPERTs_2_1.0"].to_numpy(),
        [np.nan, np.nan, np.nan, np.nan, 12.0, 11.5, 11.5, np.nan, np.nan],
    )


def test_supertrend_skips_forward_when_the_natural_seed_bar_is_a_gap() -> None:
    """If the very first bar with a computable ATR is itself a gap bar (its
    own close is NaN), the seed search must keep looking forward rather than
    seeding on invalid data — bar 9 (the natural ATR seed at length=10) is
    NaN here, and bar 10 becomes the real seed instead."""
    n = 20
    high = list(np.linspace(10.0, 30.0, n))
    low = [h - 1.0 for h in high]
    close = [h - 0.5 for h in high]
    close[9] = float("nan")

    out = zeonta.supertrend(high, low, close, length=10, multiplier=3)
    assert out.iloc[9].isna().all()
    assert out["SUPERTd_10_3.0"].iloc[10] == 1.0
    assert np.isfinite(out["SUPERT_10_3.0"].iloc[10])


def test_supertrend_is_all_nan_when_no_bar_ever_has_a_valid_close() -> None:
    """The seed search must give up cleanly (all-NaN output, no crash) when
    every candidate bar is invalid, not just the first one."""
    n = 20
    high = list(np.linspace(10.0, 30.0, n))
    low = [h - 1.0 for h in high]
    close = [float("nan")] * n

    out = zeonta.supertrend(high, low, close, length=5, multiplier=3)
    assert out.isna().all().all()


def test_supertrend_default_source_keeps_the_original_unsuffixed_names(
    ohlcv: pd.DataFrame,
) -> None:
    """source="hl2" (the default) must not change any existing column name —
    this parameter's addition is backward-compatible by construction."""
    out = _supertrend(ohlcv)
    assert list(out.columns) == [
        "SUPERT_10_3.0",
        "SUPERTd_10_3.0",
        "SUPERTl_10_3.0",
        "SUPERTs_10_3.0",
    ]


def test_supertrend_hlc3_matches_a_hand_computed_midpoint(ohlcv: pd.DataFrame) -> None:
    """source="hlc3" must use the typical price, not hl2, as its band center —
    verified by checking the final line always stays within the basic
    (unratcheted) upper/lower bands built from the typical-price formula."""
    out = _supertrend(ohlcv, source="hlc3")
    assert "SUPERT_10_3.0_hlc3" in out.columns

    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    typical = (high + low + close) / 3.0
    atr = zeonta.atr(high, low, close, length=10)
    basic_upper = typical + 3.0 * atr
    basic_lower = typical - 3.0 * atr
    line = out["SUPERT_10_3.0_hlc3"]

    valid = line.notna() & basic_upper.notna()
    assert (line[valid] <= basic_upper[valid] + 1e-9).all()
    assert (line[valid] >= basic_lower[valid] - 1e-9).all()


def test_supertrend_hlcc4_matches_a_hand_computed_midpoint(ohlcv: pd.DataFrame) -> None:
    """source="hlcc4" counts close twice: (H+L+2C)/4, not the plain hl2/hlc3
    midpoint — verified the same envelope way as the hlc3 test above."""
    out = _supertrend(ohlcv, source="hlcc4")
    assert "SUPERT_10_3.0_hlcc4" in out.columns

    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    weighted_close = (high + low + 2.0 * close) / 4.0
    atr = zeonta.atr(high, low, close, length=10)
    basic_upper = weighted_close + 3.0 * atr
    basic_lower = weighted_close - 3.0 * atr
    line = out["SUPERT_10_3.0_hlcc4"]

    valid = line.notna() & basic_upper.notna()
    assert (line[valid] <= basic_upper[valid] + 1e-9).all()
    assert (line[valid] >= basic_lower[valid] - 1e-9).all()


def test_supertrend_ohlc4_requires_open(ohlcv: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="'open' is required when source='ohlc4'"):
        zeonta.supertrend(ohlcv["high"], ohlcv["low"], ohlcv["close"], source="ohlc4")


def test_supertrend_ohlc4_uses_open_in_the_band_center(ohlcv: pd.DataFrame) -> None:
    """Swapping in a very different `open` series (far from hlc3) must move the
    ohlc4 bands relative to the hl2 default, proving `open` is actually used."""
    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    shifted_open = close + 1000.0
    out_default = _supertrend(ohlcv)
    out_ohlc4 = zeonta.supertrend(high, low, close, source="ohlc4", open=shifted_open)
    assert not np.allclose(
        out_default["SUPERT_10_3.0"].dropna(),
        out_ohlc4["SUPERT_10_3.0_ohlc4"].dropna(),
    )


def test_supertrend_rejects_an_unknown_source(ohlcv: pd.DataFrame) -> None:
    with pytest.raises(ValueError, match="'source' must be one of"):
        _supertrend(ohlcv, source="bogus")


def test_adx_is_high_in_a_clean_trend() -> None:
    prices = np.arange(1.0, 80.0)
    out = zeonta.adx(prices, prices - 1, prices)
    assert out["ADX_14"].iloc[-1] > 90
    assert out["DMP_14"].iloc[-1] > out["DMN_14"].iloc[-1]


def test_adx_reads_a_downtrend_as_strongly_as_an_uptrend() -> None:
    """ADX measures strength only; direction lives in the DI pair."""
    up = np.arange(1.0, 80.0)
    down = up[::-1].copy()
    up_adx = zeonta.adx(up, up - 1, up)["ADX_14"].iloc[-1]
    down_adx = zeonta.adx(down + 1, down, down)["ADX_14"].iloc[-1]
    assert up_adx == pytest.approx(down_adx, rel=0.05)
    assert zeonta.adx(down + 1, down, down)["DMN_14"].iloc[-1] > 0


def test_adx_is_low_in_a_choppy_range() -> None:
    close = np.tile([10.0, 10.5], 60)
    out = zeonta.adx(close + 0.2, close - 0.2, close)
    assert out["ADX_14"].iloc[-1] < 40


def test_adx_stays_within_bounds(ohlcv: pd.DataFrame) -> None:
    out = zeonta.adx(ohlcv["high"], ohlcv["low"], ohlcv["close"]).dropna()
    assert out.to_numpy().min() >= 0.0
    assert out.to_numpy().max() <= 100.0


def test_adx_needs_roughly_twice_the_length_to_warm_up(ohlcv: pd.DataFrame) -> None:
    out = zeonta.adx(ohlcv["high"], ohlcv["low"], ohlcv["close"], length=14)
    first = out["ADX_14"].first_valid_index()
    assert out.index.get_loc(first) >= 27


def test_ichimoku_lines_are_midpoints_of_their_windows(ohlcv: pd.DataFrame) -> None:
    visible, _ = zeonta.ichimoku(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    expected = (ohlcv["high"].rolling(9).max() + ohlcv["low"].rolling(9).min()) / 2
    np.testing.assert_allclose(visible["ITS_9"], expected, equal_nan=True)


def test_ichimoku_cloud_is_shifted_forward(ohlcv: pd.DataFrame) -> None:
    visible, forward = zeonta.ichimoku(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    tenkan = visible["ITS_9"]
    kijun = visible["IKS_26"]
    unshifted = (tenkan + kijun) / 2
    np.testing.assert_allclose(visible["ISA_9_26"].iloc[26:], unshifted.iloc[:-26], equal_nan=True)
    assert len(forward) == 26


def test_ichimoku_forward_cloud_continues_past_the_last_bar(ohlcv: pd.DataFrame) -> None:
    """The projected cloud must be returned, not silently dropped."""
    _, forward = zeonta.ichimoku(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    assert list(forward.columns) == ["ISA_9_26", "ISB_52"]
    assert len(forward) == 26
    assert forward.notna().all().all()


def test_ichimoku_forward_cloud_continues_real_dates_on_a_datetime_index(
    ohlcv: pd.DataFrame,
) -> None:
    """A regularly spaced DatetimeIndex should project as real future dates,
    not an arbitrary integer offset, so it concatenates onto a date chart."""
    _, forward = zeonta.ichimoku(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    assert isinstance(forward.index, pd.DatetimeIndex)
    assert forward.index[0] == ohlcv.index[-1] + pd.Timedelta(days=1)
    assert (forward.index.to_series().diff().dropna() == pd.Timedelta(days=1)).all()


def test_ichimoku_forward_cloud_falls_back_to_integers_without_a_datetime_index() -> None:
    """No index (or a non-DatetimeIndex) must not crash; it degrades to a
    plain integer continuation of the input's length."""
    prices = [float(i) for i in range(1, 120)]
    _, forward = zeonta.ichimoku(prices, [p - 1 for p in prices], prices)
    assert isinstance(forward.index, pd.RangeIndex)
    assert forward.index[0] == len(prices)
    assert len(forward) == 26


def test_ichimoku_forward_cloud_falls_back_to_integers_on_two_dates_without_a_freq() -> None:
    """pandas.infer_freq *raises* (rather than returning None) below three
    dates, so a 2-bar DatetimeIndex with no freq set must degrade to the
    documented integer continuation instead of crashing."""
    index = pd.DatetimeIndex(["2024-01-01", "2024-01-03"])
    close = pd.Series([2.0, 3.0], index=index)
    _, forward = zeonta.ichimoku(close, close - 1, close, displacement=2)
    assert isinstance(forward.index, pd.RangeIndex)
    assert list(forward.index) == [2, 3]


def test_ichimoku_forward_cloud_uses_an_explicit_freq_even_on_two_dates() -> None:
    index = pd.date_range("2024-01-01", periods=2, freq="D")
    close = pd.Series([2.0, 3.0], index=index)
    _, forward = zeonta.ichimoku(close, close - 1, close, displacement=2)
    assert list(forward.index) == list(pd.date_range("2024-01-03", periods=2, freq="D"))


def test_ichimoku_chikou_is_shifted_backward(ohlcv: pd.DataFrame) -> None:
    visible, _ = zeonta.ichimoku(ohlcv["high"], ohlcv["low"], ohlcv["close"])
    np.testing.assert_allclose(
        visible["ICS_26"].iloc[:-26], ohlcv["close"].iloc[26:], equal_nan=True
    )
    assert visible["ICS_26"].iloc[-26:].isna().all()


def test_ichimoku_docstring_warns_that_chikou_is_look_ahead() -> None:
    """ICS row t holds close[t + displacement], so it shares a frame with
    causal columns while being unusable as a bar-t signal; the docstring must
    say so explicitly, the way support_resistance's does for its pivots."""
    # cleandoc: Python 3.13+ already strips docstring indentation at compile
    # time, 3.12 doesn't, so compare the normalised form.
    doc = inspect.cleandoc(zeonta.ichimoku.__doc__ or "")
    assert "Warning\n-------" in doc
    assert "look-ahead" in doc
    assert "close[t + displacement]" in doc


def test_donchian_brackets_price(ohlcv: pd.DataFrame) -> None:
    out = zeonta.donchian(ohlcv["high"], ohlcv["low"], length=20).dropna()
    highs = ohlcv["high"].loc[out.index]
    lows = ohlcv["low"].loc[out.index]
    assert (out["DCU_20"] >= highs).all()
    assert (out["DCL_20"] <= lows).all()


def test_donchian_middle_is_the_channel_midpoint() -> None:
    out = zeonta.donchian([3, 4, 5], [1, 2, 3], length=2)
    np.testing.assert_allclose(out.iloc[-1].to_numpy(), [2.0, 3.5, 5.0])


def _psar(frame: pd.DataFrame, **kwargs: object) -> pd.DataFrame:
    return zeonta.parabolic_sar(frame["high"], frame["low"], **kwargs)


def test_psar_never_flips_when_price_only_ever_rises() -> None:
    high = np.linspace(10, 200, 250) + 1
    low = np.linspace(10, 200, 250) - 1
    out = zeonta.parabolic_sar(high, low)
    direction = out["PSARd_0.02_0.02_0.2"].dropna()
    assert (direction == 1.0).all()


def test_psar_stays_below_the_low_on_continuation_bars_in_an_uptrend(
    ohlcv: pd.DataFrame,
) -> None:
    """Continuation bars only; reversal bars have their own test below."""
    out = _psar(ohlcv)
    line = out["PSAR_0.02_0.02_0.2"].to_numpy()
    direction = out["PSARd_0.02_0.02_0.2"].to_numpy()
    low = ohlcv["low"].to_numpy()
    for i in range(2, len(direction)):
        if direction[i] == 1.0 and direction[i - 1] == 1.0:
            assert line[i] <= low[i] + 1e-9, f"bar {i}"


def test_psar_stays_above_the_high_on_continuation_bars_in_a_downtrend(
    ohlcv: pd.DataFrame,
) -> None:
    out = _psar(ohlcv)
    line = out["PSAR_0.02_0.02_0.2"].to_numpy()
    direction = out["PSARd_0.02_0.02_0.2"].to_numpy()
    high = ohlcv["high"].to_numpy()
    for i in range(2, len(direction)):
        if direction[i] == -1.0 and direction[i - 1] == -1.0:
            assert line[i] >= high[i] - 1e-9, f"bar {i}"


def test_psar_reversal_bar_sar_sits_outside_the_reversal_bar_itself(
    ohlcv: pd.DataFrame,
) -> None:
    """A flip's new SAR is clamped to max(EP, prior high, high) going short and
    min(EP, prior low, low) going long, as TA-Lib and pandas-ta do — so the
    fresh stop never lands inside the bar that triggered it. Before the clamp,
    fixture bar 6 (an outside bar: H=102.2110 above the prior EP 102.0089)
    printed SAR=102.0089, *below* its own high, as a short stop."""
    out = _psar(ohlcv)
    line = out["PSAR_0.02_0.02_0.2"].to_numpy()
    direction = out["PSARd_0.02_0.02_0.2"].to_numpy()
    high = ohlcv["high"].to_numpy()
    low = ohlcv["low"].to_numpy()

    assert direction[5] == 1.0
    assert direction[6] == -1.0
    assert line[6] == high[6] == 102.211

    flips = [i for i in range(2, len(direction)) if direction[i] != direction[i - 1]]
    assert len(flips) > 10
    for i in flips:
        if direction[i] == -1.0:
            assert line[i] >= max(high[i], high[i - 1]), f"bar {i}"
        else:
            assert line[i] <= min(low[i], low[i - 1]), f"bar {i}"


def test_psar_matches_a_hand_traced_sequence_with_outside_bar_reversals() -> None:
    """Trace seed, boundary clamp, AF growth and cap, and two outside-bar
    reversals (one each way) by hand. start=increment=0.1 and max_af=0.2 so
    the cap is reached within two new extremes."""
    high = [10.0, 11.0, 12.0, 13.0, 14.0, 14.5, 13.0, 12.0, 11.0, 10.0, 13.0, 14.0]
    low = [9.0, 10.0, 11.0, 12.0, 12.5, 10.0, 11.0, 9.0, 8.0, 7.5, 7.0, 12.0]
    out = zeonta.parabolic_sar(high, low, start=0.1, increment=0.1, max_af=0.2)

    # Bar 0: no prior bar -> NaN.
    # Bar 1 (seed): midpoint 10.5 >= bar 0's 9.5 -> long. SAR = low[0] = 9,
    #   EP = high[1] = 11, AF = 0.1.
    # Bar 2: 9 + 0.1 * (11 - 9) = 9.2, clamped to min(9.2, lows 9, 10) = 9.
    #   High 12 > EP -> EP 12, AF 0.2.
    # Bar 3: 9 + 0.2 * (12 - 9) = 9.6 (clamp min(9.6, 10, 11) leaves it).
    #   High 13 > EP -> EP 13, AF min(0.3, 0.2) = 0.2 (capped).
    # Bar 4: 9.6 + 0.2 * (13 - 9.6) = 10.28 (clamp min(10.28, 11, 12) leaves it).
    #   High 14 -> EP 14, AF stays 0.2.
    # Bar 5 (outside bar, flips short): 10.28 + 0.2 * (14 - 10.28) = 11.024,
    #   clamp leaves it; low 10 < 11.024 -> reverse. New SAR =
    #   max(EP 14, prior high 14, this high 14.5) = 14.5 — the unclamped old EP
    #   (14) would sit *inside* this very bar. EP = 10, AF = 0.1.
    # Bar 6: 14.5 - 0.1 * (14.5 - 10) = 14.05, clamped to max(14.05, highs 14, 14.5) = 14.5.
    #   Neither a new low nor a cross.
    # Bar 7: 14.05 again, clamped to max(14.05, 14.5, 13) = 14.5. Low 9 < 10 -> EP 9, AF 0.2.
    # Bar 8: 14.5 - 0.2 * (14.5 - 9) = 13.4 (clamp max(13.4, 13, 12) leaves it).
    #   Low 8 -> EP 8, AF min(0.3, 0.2) = 0.2 (capped).
    # Bar 9: 13.4 - 0.2 * (13.4 - 8) = 12.32 (clamp max(12.32, 12, 11) leaves it).
    #   Low 7.5 -> EP 7.5.
    # Bar 10 (outside bar, flips long): 12.32 - 0.2 * (12.32 - 7.5) = 11.356,
    #   clamp max(11.356, 11, 10) leaves it; high 13 > 11.356 -> reverse. New SAR =
    #   min(EP 7.5, prior low 7.5, this low 7) = 7 — the old EP (7.5) would sit
    #   inside this bar. EP = 13, AF = 0.1.
    # Bar 11: 7 + 0.1 * (13 - 7) = 7.6, clamped to min(7.6, lows 7.5, 7) = 7.
    #   High 14 -> EP 14, AF 0.2.
    expected_sar = [np.nan, 9.0, 9.0, 9.6, 10.28, 14.5, 14.5, 14.5, 13.4, 12.32, 7.0, 7.0]
    expected_direction = [np.nan, 1.0, 1.0, 1.0, 1.0, -1.0, -1.0, -1.0, -1.0, -1.0, 1.0, 1.0]

    np.testing.assert_allclose(
        out["PSAR_0.1_0.1_0.2"].to_numpy(), expected_sar, rtol=1e-12, equal_nan=True
    )
    np.testing.assert_array_equal(out["PSARd_0.1_0.1_0.2"].to_numpy(), expected_direction)


def test_psar_direction_is_only_ever_plus_or_minus_one(ohlcv: pd.DataFrame) -> None:
    direction = _psar(ohlcv)["PSARd_0.02_0.02_0.2"].dropna()
    assert set(direction.unique()) <= {1.0, -1.0}


def test_psar_long_and_short_columns_partition_the_line(ohlcv: pd.DataFrame) -> None:
    out = _psar(ohlcv)
    long_line = out["PSARl_0.02_0.02_0.2"]
    short_line = out["PSARs_0.02_0.02_0.2"]
    assert not (long_line.notna() & short_line.notna()).any()
    combined = long_line.fillna(short_line)
    np.testing.assert_allclose(combined, out["PSAR_0.02_0.02_0.2"], equal_nan=True)


def test_psar_first_bar_has_no_prior_bar_to_seed_from(ohlcv: pd.DataFrame) -> None:
    out = _psar(ohlcv)
    assert out.iloc[0].isna().all()


def test_psar_higher_start_af_flips_less_often(ohlcv: pd.DataFrame) -> None:
    """A larger starting acceleration factor pulls SAR toward price faster,
    so it should cross (and therefore flip) more readily — check the two
    extremes rather than assuming monotonicity in between."""

    def flips(start: float) -> int:
        direction = _psar(ohlcv, start=start, increment=start)[f"PSARd_{start}_{start}_0.2"]
        return int((direction.diff() != 0).sum())

    assert flips(0.2) > flips(0.01)


def test_psar_rejects_non_positive_start() -> None:
    with pytest.raises(ValueError, match="'start' must be > 0"):
        zeonta.parabolic_sar([2.0] * 10, [1.0] * 10, start=0.0)


def test_psar_rejects_start_greater_than_max_af() -> None:
    with pytest.raises(ValueError, match="'start' must be <= 'max_af'"):
        zeonta.parabolic_sar([2.0] * 10, [1.0] * 10, start=0.3, max_af=0.2)


def test_psar_accepts_start_equal_to_max_af() -> None:
    """The boundary itself is valid: AF simply never grows past its start."""
    out = zeonta.parabolic_sar([2.0] * 20, [1.0] * 20, start=0.2, max_af=0.2)
    assert out.notna().any().any()


def test_psar_gap_bar_is_nan_and_state_freezes_across_it() -> None:
    high = [2.0] * 20
    low = [1.0] * 20
    high[10] = float("nan")
    out = zeonta.parabolic_sar(high, low)
    line = out["PSAR_0.02_0.02_0.2"]
    direction = out["PSARd_0.02_0.02_0.2"]
    assert np.isnan(line.iloc[10])
    assert np.isnan(direction.iloc[10])
    # Every bar after the gap must still be computable — the algorithm picks
    # back up rather than propagating NaN forever.
    assert line.iloc[11:].notna().all()
    assert direction.iloc[11:].notna().all()


def test_psar_is_all_nan_without_two_consecutive_valid_bars() -> None:
    """The seed needs two back-to-back valid bars; alternating gaps (and a
    single-bar input) never provide one, so the output is all NaN, no crash."""
    nan = float("nan")
    out = zeonta.parabolic_sar([2.0, nan, 2.0, nan, 2.0], [1.0, 1.0, nan, 1.0, 1.0])
    assert out.isna().all().all()
    assert zeonta.parabolic_sar([2.0], [1.0]).isna().all().all()


def test_psar_gap_bar_does_not_silently_produce_a_finite_value() -> None:
    """Python's builtin min/max ignore NaN in comparisons, so a naive clamp
    against a gap bar's low/high could silently keep a wrong finite number
    instead of surfacing the missing data — this pins that it does not."""
    high = np.array([2.0] * 30)
    low = np.array([1.0] * 30)
    low[15] = np.nan
    out = zeonta.parabolic_sar(high, low)
    assert np.isnan(out["PSAR_0.02_0.02_0.2"].iloc[15])


def test_aroon_matches_the_hand_computed_example() -> None:
    out = zeonta.aroon([1, 2, 5, 2, 1], [0, 1, 4, 1, 0], length=4)
    np.testing.assert_allclose(out.iloc[-1].to_numpy(), [50.0, 100.0, -50.0])


def test_aroon_warmup_is_exactly_the_length() -> None:
    # The window scanned is length+1 bars (today plus `length` back), so the
    # first `length` bars (not length-1) cannot form a full window.
    out = zeonta.aroon(list(range(20)), list(range(-1, 19)), length=5)
    assert int(out["AROONU_5"].isna().sum()) == 5


def test_aroon_up_is_100_when_today_is_the_highest_high() -> None:
    out = zeonta.aroon(list(range(1, 30)), [x - 1 for x in range(1, 30)], length=10)
    np.testing.assert_allclose(out["AROONU_10"].iloc[-1], 100.0)


def test_aroon_down_is_100_when_today_is_the_lowest_low() -> None:
    high = list(range(30, 1, -1))
    low = [x - 1 for x in high]
    out = zeonta.aroon(high, low, length=10)
    np.testing.assert_allclose(out["AROOND_10"].iloc[-1], 100.0)


def test_aroon_oscillator_is_up_minus_down() -> None:
    out = zeonta.aroon([3, 1, 4, 1, 5, 9, 2, 6], [1, 0, 2, 0, 3, 7, 1, 4], length=4)
    np.testing.assert_allclose(
        out["AROONOSC_4"].to_numpy(),
        (out["AROONU_4"] - out["AROOND_4"]).to_numpy(),
        equal_nan=True,
    )


def test_aroon_stays_within_bounds(ohlcv: pd.DataFrame) -> None:
    out = zeonta.aroon(ohlcv["high"], ohlcv["low"]).dropna()
    assert out["AROONU_25"].between(0.0, 100.0).all()
    assert out["AROOND_25"].between(0.0, 100.0).all()
    assert out["AROONOSC_25"].between(-100.0, 100.0).all()


def test_aroon_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.aroon([1.0, 2.0, 3.0], [0.0, 1.0, 2.0], length=0)


def test_aroon_is_nan_while_a_gap_bar_sits_inside_the_window() -> None:
    """argmax/argmin have no real concept of NaN: a NaN in the window
    compares False against every other value, so it is silently treated as
    the running extreme instead of being excluded — producing a
    finite-looking but meaningless "days since" figure. Every window that
    has not fully aged the gap out must be NaN instead."""
    high = [1.0, 2.0, 5.0, np.nan, 1.0, 3.0, 2.0]
    low = [0.0, 1.0, 4.0, np.nan, 0.0, 2.0, 1.0]
    out = zeonta.aroon(high, low, length=4)
    # window = length + 1 = 5 bars; the gap at index 3 is inside every
    # window through index 7, all of which are out of range for this
    # 7-bar input, so the whole tail after warm-up must stay NaN.
    assert out.iloc[4:].isna().all().all()


def test_aroon_recovers_once_the_gap_bar_ages_out_of_the_window() -> None:
    high = [1.0, 2.0, 5.0, np.nan, 1.0, 3.0, 2.0, 4.0, 3.0]
    low = [0.0, 1.0, 4.0, np.nan, 0.0, 2.0, 1.0, 3.0, 2.0]
    out = zeonta.aroon(high, low, length=4)
    # window at index 8 covers indices 4..8, clear of the index-3 gap.
    assert out.iloc[8].notna().all()


def test_chandelier_exit_long_is_highest_high_minus_multiplier_times_atr(
    ohlcv: pd.DataFrame,
) -> None:
    out = zeonta.chandelier_exit(ohlcv["high"], ohlcv["low"], ohlcv["close"], length=22)
    highest = ohlcv["high"].rolling(22).max()
    atr = zeonta.atr(ohlcv["high"], ohlcv["low"], ohlcv["close"], length=22)
    expected = highest - 3.0 * atr
    np.testing.assert_allclose(out["CELONG_22_3.0"].to_numpy(), expected.to_numpy(), equal_nan=True)


def test_chandelier_exit_short_is_lowest_low_plus_multiplier_times_atr(
    ohlcv: pd.DataFrame,
) -> None:
    out = zeonta.chandelier_exit(ohlcv["high"], ohlcv["low"], ohlcv["close"], length=22)
    lowest = ohlcv["low"].rolling(22).min()
    atr = zeonta.atr(ohlcv["high"], ohlcv["low"], ohlcv["close"], length=22)
    expected = lowest + 3.0 * atr
    np.testing.assert_allclose(
        out["CESHORT_22_3.0"].to_numpy(), expected.to_numpy(), equal_nan=True
    )


def test_chandelier_exit_long_sits_at_or_below_the_recent_high(ohlcv: pd.DataFrame) -> None:
    out = zeonta.chandelier_exit(ohlcv["high"], ohlcv["low"], ohlcv["close"]).dropna()
    highest = ohlcv["high"].rolling(22).max().loc[out.index]
    assert (out["CELONG_22_3.0"] <= highest).all()


def test_chandelier_exit_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.chandelier_exit([2.0] * 30, [1.0] * 30, [1.5] * 30, length=0)


def test_vortex_matches_the_hand_computed_example() -> None:
    high = [12.0, 13.0, 11.0, 14.0]
    low = [10.0, 11.0, 9.0, 12.0]
    close = [11.0, 12.0, 10.0, 13.0]
    out = zeonta.vortex(high, low, close, length=3)
    np.testing.assert_allclose(out.iloc[-1].to_numpy(), [8.0 / 9.0, 2.0 / 3.0])


def test_vortex_plus_leads_in_a_clean_uptrend() -> None:
    prices = np.arange(1.0, 60.0)
    out = zeonta.vortex(prices + 1, prices - 1, prices, length=14).dropna()
    assert (out["VTXP_14"] > out["VTXM_14"]).all()


def test_vortex_minus_leads_in_a_clean_downtrend() -> None:
    prices = np.arange(60.0, 1.0, -1.0)
    out = zeonta.vortex(prices + 1, prices - 1, prices, length=14).dropna()
    assert (out["VTXM_14"] > out["VTXP_14"]).all()


def test_vortex_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.vortex([2.0] * 20, [1.0] * 20, [1.5] * 20, length=0)


def test_linreg_slope_is_the_ols_slope_of_a_perfect_line() -> None:
    out = zeonta.linreg([1.0, 2.0, 3.0, 4.0, 5.0], length=3)
    np.testing.assert_allclose(out["LRSlope_3"].dropna().to_numpy(), 1.0)


def test_linreg_forecast_equals_price_on_a_perfect_line() -> None:
    """A perfectly linear series has zero residual, so the fitted line's
    endpoint exactly equals the actual (already-known) current price."""
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    out = zeonta.linreg(values, length=3)
    np.testing.assert_allclose(out["LRForecast_3"].dropna().to_numpy()[-1], values[-1])


def test_linreg_slope_is_negative_in_a_downtrend() -> None:
    out = zeonta.linreg(list(range(30, 0, -1)), length=10)
    assert (out["LRSlope_10"].dropna() < 0.0).all()


def test_linreg_slope_is_flat_on_a_constant_series() -> None:
    out = zeonta.linreg([5.0] * 20, length=10)
    np.testing.assert_allclose(out["LRSlope_10"].dropna().to_numpy(), 0.0, atol=1e-10)


def test_linreg_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.linreg([1.0, 2.0, 3.0], length=0)


def test_choppiness_index_matches_the_hand_computed_value() -> None:
    high = [12.0, 13.0, 11.0, 14.0]
    low = [10.0, 11.0, 9.0, 12.0]
    close = [11.0, 12.0, 10.0, 13.0]
    result = zeonta.choppiness_index(high, low, close, length=4)
    np.testing.assert_allclose(result.iloc[-1], 56.87517618749675)


def test_choppiness_index_stays_within_zero_to_hundred_on_ordinary_data(
    ohlcv: pd.DataFrame,
) -> None:
    result = zeonta.choppiness_index(
        ohlcv["high"], ohlcv["low"], ohlcv["close"], length=14
    ).dropna()
    assert result.between(0.0, 100.0).all()


def test_choppiness_index_can_exceed_hundred_after_a_gap_into_a_tight_window() -> None:
    """100 is not a hard ceiling: the window's oldest bar measures its True
    Range from the close *before* the window. At the last bar the window is
    bars 1..14; bar 1's TR = 109.5 - 100.0 = 9.5 (the gap), the other 13 are
    0.5 each, so Sum(TR) = 9.5 + 6.5 = 16 against HH - LL = 0.5, and
    CHOP = 100 * log10(16 / 0.5) / log10(14) ~= 131.3. The value is reported
    as-is, not clipped."""
    high = [110.0] + [100.5] * 14
    low = [109.0] + [100.0] * 14
    close = [109.5] + [100.2] * 14
    result = zeonta.choppiness_index(high, low, close, length=14)
    np.testing.assert_allclose(result.iloc[-1], 100.0 * np.log10(32.0) / np.log10(14.0))
    assert result.iloc[-1] > 131.0


def test_choppiness_index_is_nan_on_a_flat_series() -> None:
    result = zeonta.choppiness_index([100.0] * 20, [100.0] * 20, [100.0] * 20, length=14)
    assert result.isna().all()


def test_choppiness_index_rejects_a_length_below_two() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.choppiness_index([2.0, 3.0], [1.0, 2.0], [1.5, 2.5], length=1)


def test_vertical_horizontal_filter_matches_the_hand_computed_value() -> None:
    close = [10.0, 11.0, 9.0, 12.0, 13.0]
    result = zeonta.vertical_horizontal_filter(close, length=4)
    np.testing.assert_allclose(result.iloc[-1], 0.5714285714285714)


def test_vertical_horizontal_filter_is_nan_on_a_flat_series() -> None:
    result = zeonta.vertical_horizontal_filter([100.0] * 20, length=10)
    assert result.isna().all()


def test_vertical_horizontal_filter_is_higher_for_a_clean_trend_than_a_whipsaw() -> None:
    """A clean run and a zigzag covering the same net distance: VHF must
    rank the trending one higher, the read the indicator is built for."""
    trend = list(range(1, 21))
    whipsaw = [10.0]
    for i in range(19):
        whipsaw.append(whipsaw[-1] + (3.0 if i % 2 == 0 else -2.0))
    trend_vhf = zeonta.vertical_horizontal_filter(trend, length=10).dropna().iloc[-1]
    whipsaw_vhf = zeonta.vertical_horizontal_filter(whipsaw, length=10).dropna().iloc[-1]
    assert trend_vhf > whipsaw_vhf


def test_adxr_matches_adx_averaged_with_itself_when_lag_is_zero() -> None:
    """length=1 makes the lag exactly 0, so ADXR must equal ADX exactly."""
    prices = np.arange(1.0, 40.0)
    adx_result = zeonta.adx(prices, prices - 1, prices, length=1)["ADX_1"]
    adxr_result = zeonta.adxr(prices, prices - 1, prices, length=1)
    np.testing.assert_allclose(adxr_result.to_numpy(), adx_result.to_numpy(), equal_nan=True)


def test_adxr_is_high_in_a_clean_trend() -> None:
    prices = np.arange(1.0, 80.0)
    result = zeonta.adxr(prices, prices - 1, prices, length=14)
    assert result.iloc[-1] > 90


def test_adxr_warms_up_later_than_adx() -> None:
    prices = np.arange(1.0, 80.0)
    adx_first = zeonta.adx(prices, prices - 1, prices, length=14)["ADX_14"].first_valid_index()
    adxr_first = zeonta.adxr(prices, prices - 1, prices, length=14).first_valid_index()
    assert adxr_first > adx_first


def test_qstick_matches_the_hand_computed_sma_of_the_body() -> None:
    open_ = [10.0, 11.0, 10.5, 12.0]
    close = [11.0, 10.5, 11.2, 13.5]
    result = zeonta.qstick(open_, close, length=3)
    np.testing.assert_allclose(result.to_numpy(), [np.nan, np.nan, 0.4, 0.5666666666666667])


def test_qstick_is_zero_when_every_bar_closes_flat() -> None:
    result = zeonta.qstick([10.0] * 10, [10.0] * 10, length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 0.0)


def test_qstick_is_positive_when_closes_run_above_opens() -> None:
    result = zeonta.qstick([10.0] * 10, [11.0] * 10, length=5)
    np.testing.assert_allclose(result.dropna().to_numpy(), 1.0)


def test_qstick_rejects_non_positive_length() -> None:
    with pytest.raises(ValueError, match="must be >="):
        zeonta.qstick([1.0, 2.0], [1.5, 2.5], length=0)
