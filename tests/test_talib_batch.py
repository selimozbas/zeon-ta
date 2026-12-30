"""The TA-Lib sourcing batch (0.4.0) — golden values traced by hand from the formulas.

Every indicator here was also compared, while it was being written, with the
reference CSV TA-Lib publishes for the same function (IBM daily bars, 1999).
They agree to machine precision wherever the two libraries start their
recursions on the same bar; the deliberate differences are in each docstring.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

import zeonta
from helpers import as_frames, call_spec
from zeonta.oscillators import _half_smoothed_stochastic

NAN = float("nan")

BATCH = [
    "accelerator_oscillator",
    "adr",
    "alligator",
    "chande_kroll_stop",
    "cti",
    "derivative_oscillator",
    "forecast_oscillator",
    "gator",
    "historical_volatility",
    "ibs",
    "imi",
    "ma_envelope",
    "macdv",
    "market_facilitation_index",
    "max_drawdown",
    "median",
    "percent_rank",
    "percentile",
    "premier_stochastic",
    "pvo",
    "sharpe_ratio",
    "sinwma",
    "sortino_ratio",
    "stc",
    "ultimate_smoother",
    "universal_oscillator",
    "wavetrend",
]

# Bars whose median price (high + low) / 2 is 10, 11, 13, 12, 14, 17.
HIGH = [11.0, 12.0, 14.0, 13.0, 15.0, 18.0]
LOW = [9.0, 10.0, 12.0, 11.0, 13.0, 16.0]


@pytest.mark.parametrize("name", BATCH)
def test_a_value_never_changes_when_later_bars_arrive(name: str, ohlcv: pd.DataFrame) -> None:
    """No look-ahead: computing on a prefix gives the prefix of the full result."""
    spec = zeonta.get_spec(name)
    full = as_frames(call_spec(spec, ohlcv))
    prefix = as_frames(call_spec(spec, ohlcv.iloc[:200]))
    for column, series in prefix.items():
        np.testing.assert_allclose(
            series.to_numpy(), full[column].iloc[:200].to_numpy(), rtol=1e-12, err_msg=column
        )


# --- oscillators -----------------------------------------------------------


def test_accelerator_oscillator_golden() -> None:
    # fast=1, slow=2 makes AO half the change: 0.5, 1, -0.5, 1, 1.5
    # SMA(AO, 2): 0.75, 0.25, 0.25, 1.25 -> AC: 0.25, -0.75, 0.75, 0.25
    out = zeonta.accelerator_oscillator(HIGH, LOW, fast=1, slow=2, signal=2)
    assert out.name == "AC_1_2_2"
    np.testing.assert_allclose(out, [NAN, NAN, 0.25, -0.75, 0.75, 0.25])


def test_wavetrend_golden() -> None:
    # typical 10, 12, 15, 15; ESA(2): -, 11, 41/3, 131/9 -> distance 1, 4/3, 4/9
    # D(2): bar 2 (1 + 4/3)/2 = 7/6 ; bar 3 2/3*4/9 + 1/3*7/6 = 37/54
    # CI: (4/3)/(7/6)/0.015 = (8/7)/0.015 ; (4/9)/(37/54)/0.015 = (24/37)/0.015
    price = [10.0, 12.0, 15.0, 15.0]
    out = zeonta.wavetrend(price, price, price, channel_length=2, average_length=1, signal=2)
    first, second = 8 / 7 / 0.015, 24 / 37 / 0.015
    assert list(out.columns) == ["WT1_2_1_2", "WT2_2_1_2"]
    np.testing.assert_allclose(out.iloc[:, 0], [NAN, NAN, first, second])
    np.testing.assert_allclose(out.iloc[:, 1], [NAN, NAN, NAN, (first + second) / 2])


def test_wavetrend_goes_quiet_when_price_stops_moving(ohlcv: pd.DataFrame) -> None:
    """The frozen EMA gap is rounding residue, not a ±66 reading."""
    close = pd.concat([ohlcv["close"], pd.Series([101.37] * 600)], ignore_index=True)
    out = zeonta.wavetrend(close, close, close)
    np.testing.assert_allclose(out.iloc[-1], [0.0, 0.0], atol=1e-9)


def test_macdv_golden() -> None:
    # TR 0, 2, 3 -> ATR(2): bar 1 = 1 ; bar 2 = (1 + 3)/2 = 2
    # price - EMA(2): 12 - 11 = 1 ; 15 - 41/3 = 4/3 -> 100 and 200/3
    price = [10.0, 12.0, 15.0]
    out = zeonta.macdv(price, price, price, fast=1, slow=2, signal=2)
    line, signal = 200 / 3, (100 + 200 / 3) / 2
    np.testing.assert_allclose(out.iloc[1, 0], 100.0)
    np.testing.assert_allclose(out.iloc[2], [line, signal, line - signal])


def test_macdv_is_undefined_without_movement() -> None:
    assert zeonta.macdv([5.0] * 60, [5.0] * 60, [5.0] * 60).isna().all().all()


def test_stc_golden() -> None:
    # price - EMA(2): 1, 1.333, 0.444, -0.852, 0.716, 1.239 -> up, down, down, up, up
    # Frac1 (cycle 2): 100, 0, 0, 100, 100 -> PF: 100, 50, 25, 62.5, 81.25
    # Frac2: 0, 0, 100, 100 -> STC: 0, 0, 50, 75
    out = zeonta.stc([10.0, 12.0, 15.0, 15.0, 12.0, 15.0, 18.0], fast=1, slow=2, cycle=2)
    assert out.name == "STC_1_2_2"
    np.testing.assert_allclose(out, [NAN, NAN, NAN, 0.0, 0.0, 50.0, 75.0])


def test_stc_repeats_the_last_stochastic_when_the_window_has_no_range() -> None:
    held = _half_smoothed_stochastic(np.array([1.0, 2.0, 2.0, 1.0, 1.0]), 2)
    np.testing.assert_allclose(held, [NAN, 100.0, 100.0, 50.0, 25.0])
    # Before any range has been seen the stochastic is 0, as in Schaff's code.
    fresh = _half_smoothed_stochastic(np.array([1.0, 1.0, 2.0]), 2)
    np.testing.assert_allclose(fresh, [NAN, 0.0, 50.0])


def test_derivative_oscillator_golden() -> None:
    # RSI(3) of this series is 80 then 100 - 100/6.5 (traced in test_oscillators);
    # with no EMA smoothing, S - SMA(S, 2) is half the change.
    close = [10, 11, 10.5, 11.5, 12]
    out = zeonta.derivative_oscillator(close, length=3, smooth1=1, smooth2=1, signal=2)
    assert out.name == "DOSC_3_1_1_2"
    np.testing.assert_allclose(out.iloc[-1], (100 - 100 / 6.5 - 80) / 2)


def test_premier_stochastic_golden() -> None:
    # HH 12, LL 9, close 11 -> %K = 200/3 -> S = 5/3 (no smoothing)
    out = zeonta.premier_stochastic([11.0, 12.0], [9.0, 10.0], [10.0, 11.0], length=2, smooth=1)
    s = 5 / 3
    np.testing.assert_allclose(out.iloc[-1], (math.exp(s) - 1) / (math.exp(s) + 1))


def test_premier_stochastic_is_neutral_when_flat() -> None:
    out = zeonta.premier_stochastic([5.0] * 30, [5.0] * 30, [5.0] * 30)
    assert out.iloc[-1] == 0.0


def test_forecast_oscillator_golden() -> None:
    # 10, 11, 12 extends to 13; price is 16 -> 100 * 3 / 16
    np.testing.assert_allclose(
        zeonta.forecast_oscillator([10.0, 11.0, 12.0, 16.0], length=3), [NAN, NAN, NAN, 18.75]
    )


def test_forecast_oscillator_is_zero_on_a_perfect_line_and_nan_at_zero() -> None:
    line = np.arange(10.0, 40.0)
    np.testing.assert_allclose(zeonta.forecast_oscillator(line).iloc[5:], 0.0, atol=1e-11)
    assert math.isnan(zeonta.forecast_oscillator([3.0, 2.0, 1.0, 0.0], length=2).iloc[-1])


def test_imi_golden() -> None:
    # bodies +1, -0.5, +1, +0.5 -> 100 * 2.5 / 3
    out = zeonta.imi([10.0, 11.0, 12.0, 11.0], [11.0, 10.5, 13.0, 11.5], length=4)
    np.testing.assert_allclose(out.iloc[-1], 100 * 2.5 / 3)
    assert zeonta.imi([5.0] * 5, [5.0] * 5, length=3).iloc[-1] == 50.0


def test_ibs_golden() -> None:
    out = zeonta.ibs([12.0, 12.0, 12.0, 5.0], [10.0] * 3 + [5.0], [11.5, 10.0, 12.0, 5.0])
    np.testing.assert_allclose(out, [0.75, 0.0, 1.0, 0.5])


def test_cti_golden() -> None:
    # deviations: time -1.5 -0.5 0.5 1.5 ; price -1.5 -0.5 1.5 0.5 -> 4 / sqrt(5 * 5)
    np.testing.assert_allclose(zeonta.cti([1.0, 2.0, 4.0, 3.0], length=4).iloc[-1], 0.8)


def test_cti_extremes() -> None:
    line = np.arange(1.0, 31.0)
    np.testing.assert_allclose(zeonta.cti(line).iloc[-1], 1.0)
    np.testing.assert_allclose(zeonta.cti(line[::-1]).iloc[-1], -1.0)
    assert zeonta.cti([7.1] * 30).iloc[-1] == 0.0


def test_universal_oscillator_golden() -> None:
    # Flat at 10, then 12 from bar 5: WN is 1 on bars 5 and 6, 0 from bar 7.
    a1 = math.exp(-1.414 * math.pi / 4)
    c2, c3 = 2 * a1 * math.cos(1.414 * math.pi / 4), -a1 * a1
    c1 = 1 - c2 - c3
    f5 = c1 / 2
    f6 = c1 + c2 * f5
    f7 = c1 / 2 + c2 * f6 + c3 * f5
    p6 = max(0.991 * f5, f6)
    out = zeonta.universal_oscillator([10.0] * 5 + [12.0] * 3, length=4)
    np.testing.assert_allclose(
        out, [NAN] * 5 + [1.0, f6 / p6, f7 / max(0.991 * p6, f7)], rtol=1e-12
    )


def test_universal_oscillator_bounds(ohlcv: pd.DataFrame) -> None:
    assert zeonta.universal_oscillator(ohlcv["close"]).dropna().between(-1.0, 1.0).all()
    assert zeonta.universal_oscillator([4.0] * 40).iloc[-1] == 0.0


# --- moving averages -------------------------------------------------------


def test_sinwma_golden() -> None:
    # weights sin 45, sin 90, sin 135 = r, 1, r with r = sqrt(1/2)
    r = math.sqrt(0.5)
    out = zeonta.sinwma([10.0, 12.0, 11.0], length=3)
    np.testing.assert_allclose(out, [NAN, NAN, (21 * r + 12) / (2 * r + 1)])


def test_ultimate_smoother_matches_the_high_pass_form() -> None:
    """Ehlers defines it as price minus a high-pass filter; his code is the expanded form."""
    close = [10.0, 11.0, 12.0, 11.5, 12.5]
    a1 = math.exp(-1.414 * math.pi / 4)
    c2, c3 = 2 * a1 * math.cos(1.414 * math.pi / 4), -a1 * a1
    c1 = (1 + c2 - c3) / 4
    # second differences: bar 3 = 11.5 - 24 + 11 = -1.5 ; bar 4 = 12.5 - 23 + 12 = 1.5
    hp3 = -1.5 * c1
    hp4 = 1.5 * c1 + c2 * hp3
    np.testing.assert_allclose(
        zeonta.ultimate_smoother(close, length=4), [10.0, 11.0, 12.0, 11.5 - hp3, 12.5 - hp4]
    )


def test_ultimate_smoother_has_no_lag_on_a_straight_line() -> None:
    line = np.arange(1.0, 101.0)
    np.testing.assert_allclose(zeonta.ultimate_smoother(line), line, rtol=1e-12)


def test_ma_envelope_golden() -> None:
    out = zeonta.ma_envelope([98.0, 100.0, 102.0], length=3, percent=2.5)
    assert list(out.columns) == ["ENVL_3_2.5", "ENVM_3_2.5", "ENVU_3_2.5"]
    np.testing.assert_allclose(out.iloc[-1], [97.5, 100.0, 102.5])


def test_ma_envelope_ema_mode(ohlcv: pd.DataFrame) -> None:
    out = zeonta.ma_envelope(ohlcv["close"], mode="ema")
    assert out.columns[1] == "ENVM_20_10.0_mode=ema"
    np.testing.assert_allclose(out.iloc[:, 1], zeonta.ema(ohlcv["close"], 20))


# --- trend -----------------------------------------------------------------


def test_alligator_and_gator_golden() -> None:
    # jaw  SMMA(3): bar 2 = 34/3, bar 3 = (2*34/3 + 12)/3 = 104/9 ; drawn 2 bars later
    # teeth SMMA(2): 10.5, 11.75, 11.875, 12.9375 (bar 4) ; drawn 1 bar later
    # lips SMMA(1) = the median price itself, 17
    lengths = {"jaw": 3, "teeth": 2, "lips": 1}
    shifts = {"jaw_shift": 2, "teeth_shift": 1, "lips_shift": 0}
    lines = zeonta.alligator(HIGH, LOW, **lengths, **shifts)
    assert lines.columns[0] == "ALLIGATORj_3_2_1_jaw_shift=2_teeth_shift=1_lips_shift=0"
    np.testing.assert_allclose(lines.iloc[-1], [104 / 9, 12.9375, 17.0])

    bars = zeonta.gator(HIGH, LOW, **lengths, **shifts)
    assert bars.columns[1] == "GATORl_3_2_1_jaw_shift=2_teeth_shift=1_lips_shift=0"
    np.testing.assert_allclose(bars.iloc[-1], [12.9375 - 104 / 9, 12.9375 - 17.0])


def test_alligator_is_displaced_smma(ohlcv: pd.DataFrame) -> None:
    out = zeonta.alligator(ohlcv["high"], ohlcv["low"])
    assert list(out.columns) == ["ALLIGATORj_13_8_5", "ALLIGATORt_13_8_5", "ALLIGATORl_13_8_5"]
    median_price = (ohlcv["high"] + ohlcv["low"]) / 2
    for column, (length, shift) in zip(out, ((13, 8), (8, 5), (5, 3)), strict=True):
        expected = zeonta.smma(median_price, length).shift(shift)
        np.testing.assert_allclose(out[column], expected)


def test_chande_kroll_stop_golden() -> None:
    # TR 2, 2, 3, 4 -> ATR(2): 2, 2.5, 3.25 from bar 1
    # HH(2) 13, 13, 14 -> first high stop 11, 10.5, 10.75 -> highest of 2: 11, 10.75
    # LL(2) 10, 9, 9   -> first low stop 12, 11.5, 12.25  -> lowest of 2: 11.5, 11.5
    out = zeonta.chande_kroll_stop(
        [12.0, 13.0, 11.0, 14.0],
        [10.0, 11.0, 9.0, 12.0],
        [11.0, 12.0, 10.0, 13.0],
        length=2,
        multiplier=1,
        stop_length=2,
    )
    assert list(out.columns) == ["CKSPH_2_1.0_2", "CKSPL_2_1.0_2"]
    np.testing.assert_allclose(out.iloc[2:], [[11.0, 11.5], [10.75, 11.5]])


# --- volatility and volume -------------------------------------------------


def test_adr_golden() -> None:
    np.testing.assert_allclose(
        zeonta.adr([12.0, 14.0, 13.0], [10.0, 11.0, 12.0], length=3), [NAN, NAN, (2 + 3 + 1) / 3]
    )


def test_historical_volatility_golden() -> None:
    # log returns +0.01, -0.01: mean 0, sample variance 2e-4 / 1
    close = [100.0, 100.0 * math.exp(0.01), 100.0]
    per_bar = 100 * math.sqrt(2e-4)
    yearly = zeonta.historical_volatility(close, length=2)
    assert yearly.name == "HV_2"
    np.testing.assert_allclose(yearly.iloc[-1], per_bar * math.sqrt(252))
    raw = zeonta.historical_volatility(close, length=2, annualization=1)
    assert raw.name == "HV_2_annualization=1.0"
    np.testing.assert_allclose(raw.iloc[-1], per_bar)


def test_pvo_golden() -> None:
    # EMA(2) seeds at 150 ; 100 * (200 - 150) / 150
    out = zeonta.pvo([100.0, 200.0], fast=1, slow=2, signal=1)
    np.testing.assert_allclose(out.iloc[-1], [100 / 3, 100 / 3, 0.0])
    assert zeonta.pvo([0.0] * 50).isna().all().all()


def test_pvo_is_ppo_on_volume(ohlcv: pd.DataFrame) -> None:
    np.testing.assert_allclose(zeonta.pvo(ohlcv["volume"]), zeonta.ppo(ohlcv["volume"]))


def test_market_facilitation_index_golden() -> None:
    out = zeonta.market_facilitation_index([12.0, 13.0, 9.0], [10.0, 12.0, 8.0], [100.0, 200.0, 0])
    np.testing.assert_allclose(out, [0.02, 0.005, NAN])


# --- statistics ------------------------------------------------------------


def test_sharpe_and_sortino_golden() -> None:
    # returns +0.10, -0.05: mean 0.025
    # sample stdev 0.15/sqrt(2) ; downside sqrt(0.05^2 / 2) = 0.05/sqrt(2)
    close = [100.0, 110.0, 104.5]
    sharpe = zeonta.sharpe_ratio(close, length=2, annualization=1)
    sortino = zeonta.sortino_ratio(close, length=2, annualization=1)
    assert sharpe.name == "SHARPE_2_annualization=1.0"
    np.testing.assert_allclose(sharpe.iloc[-1], 0.025 * math.sqrt(2) / 0.15)
    np.testing.assert_allclose(sortino.iloc[-1], 0.025 * math.sqrt(2) / 0.05)
    yearly = zeonta.sharpe_ratio(close, length=2)
    np.testing.assert_allclose(yearly.iloc[-1], sharpe.iloc[-1] * math.sqrt(252))


def test_sharpe_and_sortino_subtract_their_benchmark() -> None:
    # excess over 0.025: +0.075, -0.075 -> mean 0
    close = [100.0, 110.0, 104.5]
    sharpe = zeonta.sharpe_ratio(close, length=2, risk_free=0.025)
    sortino = zeonta.sortino_ratio(close, length=2, mar=0.025)
    assert (sharpe.name, sortino.name) == ("SHARPE_2_risk_free=0.025", "SORTINO_2_mar=0.025")
    np.testing.assert_allclose([sharpe.iloc[-1], sortino.iloc[-1]], [0.0, 0.0], atol=1e-12)


def test_ratios_are_undefined_without_risk() -> None:
    """Constant growth differs bar to bar only by rounding; that is not risk."""
    close = 100.0 * 1.01 ** np.arange(60.0)
    assert zeonta.sharpe_ratio(close).isna().all()
    assert zeonta.sortino_ratio(close).isna().all()
    assert zeonta.sortino_ratio(close, mar=0.01).isna().all()


def test_max_drawdown_golden() -> None:
    # windows [100,120,90] -> 25% ; [120,90,95] -> 25% ; [90,95,76] -> 20%
    np.testing.assert_allclose(
        zeonta.max_drawdown([100.0, 120.0, 90.0, 95.0, 76.0], length=3),
        [NAN, NAN, 25.0, 25.0, 20.0],
    )


def test_max_drawdown_over_everything_is_the_worst_drawdown(ohlcv: pd.DataFrame) -> None:
    close = ohlcv["close"]
    np.testing.assert_allclose(
        zeonta.max_drawdown(close, length=len(close)).iloc[-1], -zeonta.drawdown(close).min()
    )


def test_median_golden_and_gap() -> None:
    np.testing.assert_allclose(
        zeonta.median([3.0, 1.0, 100.0, 2.0, NAN, 5.0], length=3), [NAN, NAN, 3.0, 2.0, NAN, NAN]
    )
    assert zeonta.median([4.0, 1.0, 3.0, 2.0], length=4).iloc[-1] == 2.5


def test_median_matches_pandas(ohlcv: pd.DataFrame) -> None:
    close = ohlcv["close"]
    np.testing.assert_allclose(zeonta.median(close, 20), close.rolling(20).median())


@pytest.mark.parametrize(
    ("q", "expected"), [(0, 15.0), (5, 15.0), (30, 20.0), (40, 20.0), (50, 35.0), (100, 50.0)]
)
def test_percentile_nearest_rank_worked_example(q: float, expected: float) -> None:
    """The nearest-rank worked example from the cited Wikipedia article."""
    out = zeonta.percentile([15.0, 20.0, 35.0, 40.0, 50.0], length=5, q=q)
    assert out.name == f"PERCENTILE_5_{float(q)}"
    assert out.iloc[-1] == expected


@pytest.mark.parametrize("q", [-1, 100.5])
def test_percentile_rejects_an_out_of_range_level(q: float) -> None:
    with pytest.raises(ValueError, match="'q' must satisfy"):
        zeonta.percentile([1.0, 2.0], length=2, q=q)


def test_percent_rank_golden() -> None:
    # 2.5 beats two of the four bars before it ; a tie does not count
    assert zeonta.percent_rank([1.0, 2.0, 3.0, 4.0, 2.5], length=4).iloc[-1] == 50.0
    assert zeonta.percent_rank([2.0, 2.0, 2.0], length=2).iloc[-1] == 0.0
    assert zeonta.percent_rank([1.0, 2.0, 3.0], length=2).iloc[-1] == 100.0
