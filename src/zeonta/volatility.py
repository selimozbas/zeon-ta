"""Volatility tools: True Range, ATR, Bollinger Bands, Keltner Channels, Squeeze, Ulcer Index."""

from __future__ import annotations

import warnings

import numpy as np
import pandas as pd
import pywt
from numpy.lib.stride_tricks import sliding_window_view

from ._core import (
    ArrayLike,
    Number,
    as_array,
    common_index,
    ema_values,
    indicator,
    param_suffix,
    require_aligned_index,
    require_same_length,
    rolling_linreg,
    rolling_max,
    rolling_mean,
    rolling_min,
    rolling_std,
    rolling_sum,
    validate_length,
    validate_multiplier,
    validate_wavelet,
    wilder_values,
    wrap_frame,
    wrap_series,
)
from .statistics import _positive_or_nan, _validate_ddof

__all__ = [
    "abdi_ranaldo_spread",
    "accbands",
    "adr",
    "atr",
    "bbands",
    "bipower_variation",
    "chaikin_volatility",
    "corwin_schultz_spread",
    "garman_klass_volatility",
    "historical_volatility",
    "keltner",
    "mass_index",
    "natr",
    "parkinson_volatility",
    "realized_semivariance",
    "relative_volatility_index",
    "rogers_satchell_volatility",
    "roll_spread",
    "squeeze",
    "true_range",
    "ulcer_index",
    "wavelet_variance",
    "yang_zhang_volatility",
]


def _true_range_values(high: np.ndarray, low: np.ndarray, close: np.ndarray) -> np.ndarray:
    """``max(H-L, |H-prevC|, |L-prevC|)``; bar 0 falls back to ``H-L``."""
    previous_close = np.concatenate(([np.nan], close[:-1]))
    high_low = high - low
    high_close = np.abs(high - previous_close)
    low_close = np.abs(low - previous_close)
    # A bar whose high and low are both missing has all three measures NaN,
    # which makes nanmax warn "All-NaN slice encountered" even though NaN is
    # exactly the right answer there (not just bar 0, which is why this is
    # suppressed rather than special-cased for one index).
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered")
        result = np.nanmax(np.vstack([high_low, high_close, low_close]), axis=0)
    result[0] = high_low[0]
    return result


@indicator(
    category="volatility",
    summary="Per-bar range including gaps: max(H-L, |H-prevC|, |L-prevC|).",
    lesson="atr",
    outputs=("TRUERANGE",),
)
def true_range(high: ArrayLike, low: ArrayLike, close: ArrayLike) -> pd.Series:
    """True Range — the building block of ATR.

    ``TR = max(High - Low, |High - PrevClose|, |Low - PrevClose|)``. The first bar
    has no previous close, so it falls back to ``High - Low``.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.

    Returns
    -------
    pandas.Series
        Named ``TRUERANGE``. Never ``NaN`` for finite inputs.

    Notes
    -----
    This assumes ordinary OHLC data (``low <= high`` on every bar). No such
    check is performed: real feeds occasionally carry a bad tick, and rejecting
    the whole call for one bad bar would be more disruptive than useful. A
    violated bar simply produces a locally distorted (though not necessarily
    negative) reading rather than raising — clean the input first if your data
    source is not trustworthy. Every other volatility and trend indicator built
    on true range (:func:`atr`, :func:`keltner`, :func:`squeeze`,
    :func:`~zeonta.supertrend`, :func:`~zeonta.adx`) inherits this assumption.

    Examples
    --------
    >>> import zeonta
    >>> zeonta.true_range([10, 12], [8, 11], [9, 11.5]).tolist()
    [2.0, 3.0]
    """
    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)
    values = _true_range_values(high_values, low_values, close_values)
    return wrap_series(values, common_index(high, low, close), "TRUERANGE")


@indicator(
    category="volatility",
    summary="Wilder-smoothed average of True Range — how much a symbol typically moves.",
    lesson="atr",
    outputs=("ATR",),
)
def atr(high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 14) -> pd.Series:
    """Average True Range.

    ``first ATR = SMA(TR, n)``, then ``ATR = (PrevATR * (n - 1) + TR) / n`` —
    Wilder's smoothing. ATR measures volatility only; it says nothing about direction.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Wilder smoothing period.

    Returns
    -------
    pandas.Series
        Named ``ATR_{length}``; the first ``length - 1`` bars are ``NaN``.

    Notes
    -----
    Bar 0's true range (``High - Low``, there being no previous close) is
    included in the SMA seed, so the first value lands on bar
    ``length - 1`` — matching TradingView. TA-Lib and pandas-ta skip bar 0
    and seed from bars ``1..length`` instead, starting one bar later; early
    values therefore differ from theirs, converging as Wilder's smoothing
    forgets the seed.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.atr([2] * 20, [1] * 20, [1.5] * 20, length=14).iloc[-1])
    1.0
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)

    ranges = _true_range_values(high_values, low_values, close_values)
    return wrap_series(
        wilder_values(ranges, length), common_index(high, low, close), f"ATR_{length}"
    )


@indicator(
    category="volatility",
    summary="SMA envelope scaled by standard deviation; width tracks volatility.",
    lesson="bollinger-bands",
    outputs=("BBL", "BBM", "BBU", "BBB", "BBP"),
)
def bbands(
    close: ArrayLike,
    length: int = 20,
    std: Number = 2.0,
    ddof: int = 0,
) -> pd.DataFrame:
    """Bollinger Bands.

    ``Middle = SMA(Close, n)``; ``Upper = Middle + k * StdDev(Close, n)``;
    ``Lower = Middle - k * StdDev(Close, n)``.

    Two derived series are included because they are what most strategies
    actually test against: ``BBB`` (bandwidth, ``(Upper - Lower) / Middle``) and
    ``BBP`` (percent-B, where price sits inside the bands — ``0`` at the lower
    band, ``1`` at the upper).

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back for both the average and the deviation.
    std:
        Standard-deviation multiplier.
    ddof:
        Delta degrees of freedom for the deviation. ``0`` (population) matches
        charting platforms; ``1`` gives the sample estimate. An integer
        ``>= 0`` and ``< length``.

    Returns
    -------
    pandas.DataFrame
        Columns ``BBL_{length}_{std}``, ``BBM_...``, ``BBU_...``, ``BBB_...``, ``BBP_...``.
        A non-default ``ddof`` is appended to every column
        (``BBL_20_2.0_ddof=1``) so two calls never share column names.

    Notes
    -----
    ``BBB`` is a plain fraction, ``(Upper - Lower) / Middle`` (``0.08``
    reads as bands 8% of the middle apart). pandas-ta and ``ta`` use the
    same ``BBB`` name for that ratio multiplied by 100, so values differ by
    a factor of 100 between the libraries.

    Examples
    --------
    >>> import zeonta
    >>> out = zeonta.bbands([10] * 25)
    >>> float(out.iloc[-1]["BBB_20_2.0"])
    0.0
    >>> list(zeonta.bbands([10] * 25, ddof=1).columns)[0]
    'BBL_20_2.0_ddof=1'
    """
    length = validate_length(length, minimum=2)
    multiplier = validate_multiplier(std, "std")
    ddof = _validate_ddof(ddof, length)

    values = as_array(close, "close")
    middle = rolling_mean(values, length)
    deviation = rolling_std(values, length, ddof=ddof)
    upper = middle + multiplier * deviation
    lower = middle - multiplier * deviation

    span = upper - lower
    with np.errstate(divide="ignore", invalid="ignore"):
        bandwidth = np.where(middle != 0.0, span / middle, np.nan)
        percent = np.where(span != 0.0, (values - lower) / span, np.nan)
    bandwidth = np.where(np.isfinite(middle) & (span == 0.0), 0.0, bandwidth)
    percent = np.where(np.isfinite(middle) & (span == 0.0), 0.5, percent)

    suffix = f"{length}_{multiplier}" + param_suffix(("ddof", ddof, 0))
    order = [f"BBL_{suffix}", f"BBM_{suffix}", f"BBU_{suffix}", f"BBB_{suffix}", f"BBP_{suffix}"]
    return wrap_frame(
        dict(zip(order, (lower, middle, upper, bandwidth, percent), strict=True)),
        common_index(close),
        order=order,
        roles={
            "lower": order[0],
            "middle": order[1],
            "upper": order[2],
            "bandwidth": order[3],
            "percent_b": order[4],
        },
    )


@indicator(
    category="volatility",
    summary="EMA envelope scaled by ATR — smoother and less reactive than Bollinger.",
    lesson="keltner-channels",
    outputs=("KCL", "KCM", "KCU"),
)
def keltner(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 20,
    atr_length: int = 10,
    multiplier: Number = 2.0,
) -> pd.DataFrame:
    """Keltner Channels.

    ``Middle = EMA(Close, n)``; ``Upper = Middle + k * ATR(atr_length)``;
    ``Lower = Middle - k * ATR(atr_length)``.

    Because ATR reacts more slowly than standard deviation, Keltner Channels
    stay smoother than Bollinger Bands through a volatility spike — which is
    exactly the property the TTM Squeeze exploits.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        EMA length of the centre line.
    atr_length:
        ATR period used for the band width.
    multiplier:
        ATR multiplier.

    Returns
    -------
    pandas.DataFrame
        Columns ``KCL_{length}_{multiplier}``, ``KCM_...``, ``KCU_...``. A
        non-default ``atr_length`` is appended to every column
        (``KCL_20_2.0_atr_length=20``) so two calls never share column names.

    Examples
    --------
    >>> import zeonta
    >>> list(zeonta.keltner([2] * 30, [1] * 30, [1.5] * 30).columns)
    ['KCL_20_2.0', 'KCM_20_2.0', 'KCU_20_2.0']
    >>> list(zeonta.keltner([2] * 30, [1] * 30, [1.5] * 30, atr_length=20).columns)[0]
    'KCL_20_2.0_atr_length=20'
    """
    length = validate_length(length)
    atr_length = validate_length(atr_length, "atr_length")
    factor = validate_multiplier(multiplier)

    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)

    middle = ema_values(close_values, length)
    ranges = wilder_values(_true_range_values(high_values, low_values, close_values), atr_length)
    upper = middle + factor * ranges
    lower = middle - factor * ranges

    suffix = f"{length}_{factor}" + param_suffix(("atr_length", atr_length, 10))
    order = [f"KCL_{suffix}", f"KCM_{suffix}", f"KCU_{suffix}"]
    return wrap_frame(
        dict(zip(order, (lower, middle, upper), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"lower": order[0], "middle": order[1], "upper": order[2]},
    )


@indicator(
    category="volatility",
    summary="Detects Bollinger Bands compressed inside Keltner Channels, plus a momentum read.",
    lesson="squeeze",
    outputs=("SQZ_ON", "SQZ_OFF", "SQZ_MOM"),
)
def squeeze(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    bb_length: int = 20,
    bb_std: Number = 2.0,
    kc_length: int = 20,
    kc_multiplier: Number = 1.5,
) -> pd.DataFrame:
    """TTM Squeeze.

    The squeeze is **on** when the Bollinger Bands sit entirely inside the
    Keltner Channels (``BB Upper < KC Upper`` *and* ``BB Lower > KC Lower``) —
    volatility has compressed. It turns **off** on the release, which is the bar
    traders actually act on.

    Momentum is the linear-regression endpoint of price minus a midline:
    ``LinReg(Close - Avg(Avg(HighestHigh(n), LowestLow(n)), SMA(Close, n)), n)``.
    Note the *nested* average — the high-low midpoint and the SMA each carry half
    the weight. Its sign tells you which way the compressed energy is pointing.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    bb_length, bb_std:
        Bollinger Band settings.
    kc_length, kc_multiplier:
        Keltner Channel settings. A larger multiplier widens the Keltner
        Channel, making squeezes rarer.

    Returns
    -------
    pandas.DataFrame
        Columns ``SQZ_ON``, ``SQZ_OFF`` (``1.0``/``0.0`` flags) and ``SQZ_MOM``
        (the momentum histogram), suffixed with the settings.

    Notes
    -----
    The Keltner Channel here is this library's own :func:`keltner`
    construction — ``EMA(Close, kc_length) ± kc_multiplier * ATR(kc_length)``
    with Wilder-smoothed ATR. LazyBear's TradingView script and pandas-ta
    instead use ``SMA(Close, kc_length) ± kc_multiplier * SMA(TrueRange,
    kc_length)``, so the channel edges — and therefore which bars are flagged
    on or off — differ from those tools even at identical settings.

    ``SQZ_OFF`` is simply the complement of ``SQZ_ON`` (``1.0`` whenever the
    Bollinger Bands are *not* entirely inside the Keltner Channel); there is
    no separate third "no squeeze" state as in some charting scripts.

    Examples
    --------
    >>> import zeonta
    >>> sorted(c.split('_')[1] for c in zeonta.squeeze([2] * 40, [1] * 40, [1.5] * 40).columns)
    ['MOM', 'OFF', 'ON']
    """
    bb_length = validate_length(bb_length, "bb_length", minimum=2)
    kc_length = validate_length(kc_length, "kc_length", minimum=2)
    bb_factor = validate_multiplier(bb_std, "bb_std")
    kc_factor = validate_multiplier(kc_multiplier, "kc_multiplier")

    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)

    basis = rolling_mean(close_values, bb_length)
    deviation = rolling_std(close_values, bb_length, ddof=0)
    bb_upper = basis + bb_factor * deviation
    bb_lower = basis - bb_factor * deviation

    kc_basis = ema_values(close_values, kc_length)
    ranges = wilder_values(_true_range_values(high_values, low_values, close_values), kc_length)
    kc_upper = kc_basis + kc_factor * ranges
    kc_lower = kc_basis - kc_factor * ranges

    comparable = np.isfinite(bb_upper) & np.isfinite(kc_upper)
    on = np.full(close_values.shape[0], np.nan, dtype="float64")
    off = np.full(close_values.shape[0], np.nan, dtype="float64")
    inside = comparable & (bb_upper < kc_upper) & (bb_lower > kc_lower)
    on[comparable] = 0.0
    off[comparable] = 0.0
    on[inside] = 1.0
    off[comparable & ~inside] = 1.0

    # avg(avg(highest high, lowest low), sma) — a nested average, so the range
    # midpoint and the SMA each carry half the weight. Some casual descriptions
    # write this as "Avg(HighestHigh, LowestLow, SMA)", which reads as an equal
    # three-way mean; that is not the published TTM Squeeze definition.
    range_mid = (rolling_max(high_values, kc_length) + rolling_min(low_values, kc_length)) / 2.0
    midline = (range_mid + rolling_mean(close_values, kc_length)) / 2.0
    momentum = rolling_linreg(close_values - midline, kc_length).endpoint

    suffix = f"{bb_length}_{bb_factor}_{kc_length}_{kc_factor}"
    order = [f"SQZ_ON_{suffix}", f"SQZ_OFF_{suffix}", f"SQZ_MOM_{suffix}"]
    return wrap_frame(
        dict(zip(order, (on, off, momentum), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"on": order[0], "off": order[1], "momentum": order[2]},
    )


@indicator(
    category="volatility",
    summary="Drawdown-based risk measure — the expected percentage decline, not price swing size.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-indicators/ulcer-index"
    ),
    outputs=("UI",),
)
def ulcer_index(close: ArrayLike, length: int = 14) -> pd.Series:
    """Ulcer Index.

    ``PercentDrawdown = (Close - HighestClose(n)) / HighestClose(n) * 100``;
    ``UI = sqrt(mean(PercentDrawdown^2, n))``. Unlike :func:`atr` or
    :func:`bbands`, which measure movement in *either* direction, the Ulcer
    Index (Peter Martin, 1987) only measures how far price has fallen from
    its own recent high — squaring the drawdown before averaging means a
    single deep decline dominates the reading far more than several small
    ones of the same total size, mirroring how a real drawdown actually
    feels to hold through.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window for both the running high and the average.

    Returns
    -------
    pandas.Series
        Named ``UI_{length}``. Always ``>= 0``; ``0`` only when price has
        made a new high on every bar in the window.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.ulcer_index([100.0, 100.0, 90.0, 90.0], length=2).iloc[-1])
    7.0710678118654755

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/ulcer-index
    """
    length = validate_length(length)
    values = as_array(close, "close")

    highest_close = rolling_max(values, length)
    with np.errstate(divide="ignore", invalid="ignore"):
        percent_drawdown = (values - highest_close) / highest_close * 100.0
    percent_drawdown = np.where(highest_close == 0.0, 0.0, percent_drawdown)

    result = np.sqrt(rolling_mean(percent_drawdown**2, length))

    return wrap_series(result, common_index(close), f"UI_{length}")


@indicator(
    category="volatility",
    summary="Multi-scale volatility (MODWT): how much movement lives at each timescale.",
    reference="https://staff.washington.edu/dbp/wmtsa.html",
    outputs=("WVAR",),
    returns_frame=True,
)
def wavelet_variance(
    close: ArrayLike, window: int = 64, wavelet: str = "db4", level: int = 5
) -> pd.DataFrame:
    """Multi-Scale Wavelet Variance (Percival & Walden, MODWT).

    :func:`atr` and rolling standard deviation answer "how much did price
    move", lumping every timescale into one number. This splits that
    movement by scale instead: each rolling *window* of price is
    decomposed with a Maximal Overlap DWT into *level* detail bands —
    ``WVAR_1`` covers 2-4 bar swings, ``WVAR_2`` covers 4-8 bars, doubling
    up to ``WVAR_{level}`` covering ``2^level`` to ``2^(level+1)`` bars —
    and each column is that band's mean squared coefficient (the *biased*
    wavelet-variance estimator; Percival & Walden also give an *unbiased*
    one that excludes boundary-affected coefficients, which this simpler,
    always-defined form does not attempt). Because an MODWT (unlike a
    plain DWT) is energy-conserving, the columns are a genuine
    decomposition: summed together (plus what the coarsest band's
    approximation leaves out) they reconstruct the window's total
    variance, rather than being independent, possibly-overlapping
    readings.

    Splitting volatility apart like this is a *regime* read: a bar where
    ``WVAR_1`` dominates is mostly high-frequency noise (thin order books,
    HFT churn), while one where ``WVAR_4``/``WVAR_5`` dominate reflects a
    genuine slower move — the kind :func:`atr` cannot distinguish, since it
    only ever reports a single blended number.

    Parameters
    ----------
    close:
        Closing prices.
    window:
        Bars per rolling decomposition. Must be an exact multiple of
        ``2**level`` — not a property of the MODWT itself (which is defined
        for any length), but a requirement of ``pywt.swt``, the stationary
        wavelet transform this function computes it with. The defaults
        (64, level 5) satisfy this with ``2**5 = 32``.
    wavelet:
        Any discrete wavelet name PyWavelets recognises. ``"db4"`` matches
        this library's other wavelet-based indicator, :func:`wavelet_denoise`;
        published wavelet-variance software (e.g. MATLAB's ``modwtvar``)
        more often defaults to ``"sym4"``. Here the two give the same values
        up to floating-point rounding: they are different spectral factors
        of the same squared-gain filter, and the mean squared coefficient of
        a circular (periodized) decomposition depends only on that gain. A
        different filter length or family (``"haar"``, ``"db2"``, ...) does
        change the result.
    level:
        Number of scales to compute. Must be >= 1 and satisfy the
        *window* constraint above.

    Returns
    -------
    pandas.DataFrame
        Columns ``WVAR_1`` (finest) through ``WVAR_{level}`` (coarsest).
        The first ``window - 1`` rows are ``NaN``. A non-default ``window``
        and/or ``wavelet`` is appended to every column, in that order
        (``WVAR_1_window=32``, ``WVAR_1_wavelet=sym4``,
        ``WVAR_1_window=32_wavelet=sym4``), so two calls never share column
        names. ``level`` is not appended: it only sets how many columns
        there are — ``WVAR_k`` itself is identical for every ``level >= k``.

    Notes
    -----
    Like :func:`wavelet_denoise`, this recomputes its decomposition from
    scratch on every rolling *window* rather than once over the whole
    series, so that a bar's value never depends on bars that come after
    it — see that function's own docstring for why a single whole-series
    pass is unsuitable for anything meant to generate a live signal.

    Examples
    --------
    >>> import numpy as np
    >>> import zeonta
    >>> rng = np.random.default_rng(0)
    >>> noisy = np.cumsum(rng.normal(size=32)) + 100.0
    >>> result = zeonta.wavelet_variance(noisy, window=16, level=2)
    >>> list(result.columns)
    ['WVAR_1_window=16', 'WVAR_2_window=16']
    >>> result.iloc[:15].isna().all().all()
    np.True_
    >>> [round(v, 6) for v in result.iloc[-1]]
    [0.076275, 0.061968]

    References
    ----------
    https://staff.washington.edu/dbp/wmtsa.html
    """
    window = validate_length(window, "window", minimum=2)
    level = validate_length(level, "level")
    wavelet = validate_wavelet(wavelet)
    span = 2**level
    if window % span != 0:
        raise ValueError(
            f"'window' ({window}) must be an exact multiple of 2**level ({span}), "
            "as required by pywt.swt"
        )

    values = as_array(close, "close")
    size = values.shape[0]
    suffix = param_suffix(("window", window, 64), ("wavelet", wavelet, "db4"))
    names = [f"WVAR_{lvl}{suffix}" for lvl in range(1, level + 1)]
    columns = {name: np.full(size, np.nan, dtype="float64") for name in names}

    for i in range(window - 1, size):
        segment = values[i - window + 1 : i + 1]
        if not np.all(np.isfinite(segment)):
            continue
        # pywt's Cython core needs a writable buffer; a slice of the
        # caller's array may not be (e.g. a read-only view from
        # DataFrame.to_numpy()).
        coeffs = pywt.swt(
            np.array(segment, dtype="float64"), wavelet, level=level, trim_approx=True, norm=True
        )
        # trim_approx=True orders coeffs as [cA_level, cD_level, ..., cD_1];
        # reversing the detail bands puts them in level order, 1..level.
        for name, detail in zip(names, reversed(coeffs[1:]), strict=True):
            columns[name][i] = float(np.mean(detail**2))

    return wrap_frame(columns, common_index(close), order=names)


@indicator(
    category="volatility",
    summary="ATR expressed as a percentage of price, so different symbols become comparable.",
    reference="https://www.tradingview.com/support/solutions/43000501823-average-true-range-natr/",
    outputs=("NATR",),
)
def natr(high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 14) -> pd.Series:
    """Normalized Average True Range.

    ``NATR = ATR(n) / Close * 100``. :func:`atr` reports a raw price
    amount, which means a $2 ATR is huge for a $10 stock and tiny for a
    $2,000 one — NATR expresses the same measurement as a percentage of
    price instead, so different symbols (or the same symbol at very
    different price levels over time) become directly comparable.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Wilder smoothing period, passed straight through to :func:`atr`.

    Returns
    -------
    pandas.Series
        Named ``NATR_{length}``; the first ``length - 1`` bars are ``NaN``.

    Notes
    -----
    Inherits :func:`atr`'s seeding: bar 0's ``High - Low`` is part of the
    seed, so the first value lands on bar ``length - 1`` (as on TradingView),
    one bar earlier than TA-Lib's and pandas-ta's ``NATR``, whose early
    values therefore differ.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.natr([2] * 20, [1] * 20, [1.5] * 20, length=14).iloc[-1])
    66.66666666666666

    References
    ----------
    https://www.tradingview.com/support/solutions/43000501823-average-true-range-natr/
    """
    length = validate_length(length)
    close_values = as_array(close, "close")
    atr_values = atr(high, low, close, length=length).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(close_values != 0.0, atr_values / close_values * 100.0, np.nan)

    return wrap_series(result, common_index(high, low, close), f"NATR_{length}")


@indicator(
    category="volatility",
    summary="Range-expansion measure built to flag reversals, from EMA-of-EMA ratio of the range.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-indicators/mass-index"
    ),
    outputs=("MASS",),
)
def mass_index(
    high: ArrayLike, low: ArrayLike, ema_length: int = 9, sum_length: int = 25
) -> pd.Series:
    """Mass Index (Donald Dorsey).

    ``SingleEMA = EMA(High - Low, ema_length)``;
    ``DoubleEMA = EMA(SingleEMA, ema_length)``;
    ``Ratio = SingleEMA / DoubleEMA``;
    ``MASS = Sum(Ratio, sum_length)``.

    Built entirely from the bar-to-bar *range*, not price direction — the
    EMA-of-an-EMA ratio picks up on the range widening (a single EMA
    reacts faster than a double one, so the ratio grows) regardless of
    whether that widening comes from an up move or a down move. Dorsey's
    own claim was that this range expansion tends to appear before a
    trend reversal, without saying which direction the reversal goes.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    ema_length:
        Period for both EMA passes. Must be >= 1.
    sum_length:
        Window for the final sum. Must be >= 1.

    Returns
    -------
    pandas.Series
        Named ``MASS_{ema_length}_{sum_length}``.

    Notes
    -----
    Dorsey's own commonly cited "reversal bulge" threshold is 27,
    dropping back below 26.5 — a level read, not a zero-line or bounded
    oscillator the way most indicators in this library are.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.mass_index([2.0] * 50, [1.0] * 50, ema_length=9, sum_length=25).iloc[-1])
    25.0

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/mass-index
    """
    ema_length = validate_length(ema_length, "ema_length")
    sum_length = validate_length(sum_length, "sum_length")
    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    require_same_length(high=high_values, low=low_values)

    single_ema = ema_values(high_values - low_values, ema_length)
    double_ema = ema_values(single_ema, ema_length)
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(double_ema != 0.0, single_ema / double_ema, 0.0)
    result = rolling_sum(ratio, sum_length)

    return wrap_series(result, common_index(high, low), f"MASS_{ema_length}_{sum_length}")


@indicator(
    category="volatility",
    summary="Rate of change of a smoothed high-low range: is the range widening or narrowing.",
    reference="https://www.luxalgo.com/library/concept/chaikin-volatility/",
    outputs=("CVI",),
)
def chaikin_volatility(high: ArrayLike, low: ArrayLike, length: int = 10) -> pd.Series:
    """Chaikin Volatility (Marc Chaikin).

    ``CVI = ROC(EMA(High - Low, n), n)`` — an EMA of the bar-to-bar range,
    then the percentage change of *that* EMA over the same window. Unlike
    :func:`atr` (a level: how large is the typical range right now),
    this is a rate of change: is the range wider than it was ``n`` bars
    ago, or narrower.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    length:
        Period for both the EMA and the rate-of-change look-back.

    Returns
    -------
    pandas.Series
        Named ``CVI_{length}``. Positive means the range has widened
        over the window, negative means it has narrowed.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.5, 11.0, 15.0, 17.0, 14.5, 18.0]
    >>> low = [10.0, 11.0, 9.5, 11.0, 12.0, 11.0, 12.5]
    >>> zeonta.chaikin_volatility(high, low, length=3).dropna().tolist()
    [87.5, 54.166666666666664]

    References
    ----------
    https://www.luxalgo.com/library/concept/chaikin-volatility/
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    size = require_same_length(high=high_values, low=low_values)

    smoothed_range = ema_values(high_values - low_values, length)
    result = np.full(size, np.nan, dtype="float64")
    if size > length:
        reference = smoothed_range[:-length]
        with np.errstate(divide="ignore", invalid="ignore"):
            result[length:] = (smoothed_range[length:] - reference) / reference * 100.0
        # A reference range of exactly 0 makes the percentage change
        # undefined — the same convention roc()/trix()/ppo() use for a zero
        # reference — rather than leaking inf into the series.
        result[length:] = np.where(reference == 0.0, np.nan, result[length:])

    return wrap_series(result, common_index(high, low), f"CVI_{length}")


#: 3 - 2*sqrt(2), the constant Corwin & Schultz's closed-form solution for
#: alpha divides by (it falls out of solving their two-day/one-day range
#: expectations simultaneously for the spread-free volatility term).
_CORWIN_SCHULTZ_DENOMINATOR = 3.0 - 2.0 * np.sqrt(2.0)


@indicator(
    category="volatility",
    summary="Bid-ask spread estimated from two days' high-low ranges alone.",
    reference="https://doi.org/10.1111/j.1540-6261.2012.01729.x",
    outputs=("CS",),
)
def corwin_schultz_spread(high: ArrayLike, low: ArrayLike) -> pd.Series:
    """Corwin-Schultz bid-ask spread estimator (Corwin & Schultz, 2012).

    Needs no trade or quote data at all — only two consecutive bars' highs
    and lows. The idea: a bar's high is usually a buyer-initiated trade (at
    the ask) and its low a seller-initiated one (at the bid), so a bar's own
    high-low range reflects both the day's price *volatility* and a fixed
    contribution from the bid-ask bounce. Volatility scales with the length
    of the interval measured; the bounce does not. Writing down the expected
    squared log range for one bar and for the two-bar window together and
    solving the resulting pair of equations for the volatility-free spread
    term isolates the spread::

        beta  = [ln(H[t-1]/L[t-1])]^2 + [ln(H[t]/L[t])]^2
        gamma = [ln(max(H[t-1],H[t]) / min(L[t-1],L[t]))]^2
        alpha = (sqrt(2*beta) - sqrt(beta)) / (3 - 2*sqrt(2))
                - sqrt(gamma / (3 - 2*sqrt(2)))
        S     = 2 * (exp(alpha) - 1) / (1 + exp(alpha))

    Parameters
    ----------
    high, low:
        Price series of equal length.

    Returns
    -------
    pandas.Series
        Named ``CS``, as a fraction of price (``0.01`` reads as a 1% quoted
        spread). ``NaN`` on the first bar (no previous bar to pair with). A
        non-positive price is treated as missing, so only the two bar pairs
        that include it are ``NaN`` (never ``inf``).

    Notes
    -----
    The closed-form ``alpha`` can come out negative on a bar pair whose
    two-day range happens to be tighter than either single day's own range
    — an estimate that would imply a negative spread, which has no meaning.
    Corwin & Schultz's own paper addresses this directly: negative
    estimates are set to zero before use, which this function does as well,
    rather than left negative or turned into ``NaN``.

    This implements the paper's core two-day estimator only, not its
    optional overnight-return adjustment (for cases where the previous
    close fell outside the current day's own high-low range) — that
    adjustment is a documented refinement in the same paper, not a
    correction to the formula above, and every bar pair here is still
    handled by the one formula.

    Examples
    --------
    >>> import zeonta
    >>> high = [100.0, 103.0, 106.0, 110.0]
    >>> low = [98.0, 99.0, 100.0, 101.0]
    >>> round(float(zeonta.corwin_schultz_spread(high, low).iloc[-1]), 6)
    0.019413

    References
    ----------
    https://doi.org/10.1111/j.1540-6261.2012.01729.x
    """
    require_aligned_index(high=high, low=low)
    high_values = _positive_or_nan(as_array(high, "high"))
    low_values = _positive_or_nan(as_array(low, "low"))
    size = require_same_length(high=high_values, low=low_values)

    result = np.full(size, np.nan, dtype="float64")
    if size > 1:
        previous_high = high_values[:-1]
        previous_low = low_values[:-1]
        current_high = high_values[1:]
        current_low = low_values[1:]

        with np.errstate(divide="ignore", invalid="ignore"):
            beta = (
                np.log(previous_high / previous_low) ** 2 + np.log(current_high / current_low) ** 2
            )
            two_day_high = np.maximum(previous_high, current_high)
            two_day_low = np.minimum(previous_low, current_low)
            gamma = np.log(two_day_high / two_day_low) ** 2

            alpha = (np.sqrt(2.0 * beta) - np.sqrt(beta)) / _CORWIN_SCHULTZ_DENOMINATOR - np.sqrt(
                gamma / _CORWIN_SCHULTZ_DENOMINATOR
            )
            spread = 2.0 * (np.exp(alpha) - 1.0) / (1.0 + np.exp(alpha))
        result[1:] = np.maximum(spread, 0.0)

    return wrap_series(result, common_index(high, low), "CS")


@indicator(
    category="volatility",
    summary="RSI's up/down split applied to standard deviation instead of price change.",
    reference="https://user42.tuxfamily.org/chart/manual/Relative-Volatility-Index.html",
    outputs=("RVI",),
)
def relative_volatility_index(
    close: ArrayLike, stdev_length: int = 10, smooth_length: int = 14
) -> pd.Series:
    """Relative Volatility Index (Donald Dorsey).

    The same up/down-split-then-smooth structure :func:`rsi` uses,
    substituting a rolling standard deviation for the plain price change
    Wilder used::

        SD = STDDEV(Close, stdev_length)
        U = SD where Close > Close[-1], else 0
        D = SD where Close < Close[-1], else 0
        RVI = 100 * EMA(U, smooth_length) / (EMA(U, smooth_length) + EMA(D, smooth_length))

    Where :func:`rsi` asks "how much of recent price movement was
    gains versus losses", RVI asks "how much of recent *volatility*
    showed up on up bars versus down bars" — a volatility measure with
    direction, unlike :func:`atr`.

    Parameters
    ----------
    close:
        Closing prices.
    stdev_length:
        Window for the rolling standard deviation.
    smooth_length:
        EMA period applied to the up/down volatility split.

    Returns
    -------
    pandas.Series
        Named ``RVI_{stdev_length}_{smooth_length}``, ranging 0 to 100.

    Examples
    --------
    >>> import zeonta
    >>> close = [10.0, 11.0, 10.5, 12.0, 13.0, 12.5, 14.0, 13.5, 15.0, 14.5]
    >>> result = zeonta.relative_volatility_index(close, stdev_length=3, smooth_length=4)
    >>> round(float(result.iloc[-1]), 6)
    41.27568

    References
    ----------
    https://user42.tuxfamily.org/chart/manual/Relative-Volatility-Index.html
    """
    stdev_length = validate_length(stdev_length, "stdev_length")
    smooth_length = validate_length(smooth_length, "smooth_length")
    values = as_array(close, "close")

    deviation = rolling_std(values, stdev_length)
    change = np.diff(values, prepend=np.nan)
    up = np.where(change > 0.0, deviation, 0.0)
    down = np.where(change < 0.0, deviation, 0.0)
    up = np.where(np.isfinite(change) & np.isfinite(deviation), up, np.nan)
    down = np.where(np.isfinite(change) & np.isfinite(deviation), down, np.nan)

    smoothed_up = ema_values(up, smooth_length)
    smoothed_down = ema_values(down, smooth_length)
    total = smoothed_up + smoothed_down
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(total > 0.0, 100.0 * smoothed_up / total, 0.0)
    result = np.where(np.isfinite(total), result, np.nan)

    return wrap_series(result, common_index(close), f"RVI_{stdev_length}_{smooth_length}")


@indicator(
    category="volatility",
    summary="SMA envelope of High/Low scaled by their own range, widening with volatility.",
    outputs=("ACCBL", "ACCBM", "ACCBU"),
    reference="https://help.tc2000.com/m/69445/l/755840-acceleration-bands",
)
def accbands(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 20,
    c: Number = 4.0,
) -> pd.DataFrame:
    """Acceleration Bands (Price Headley).

    Widens High and Low outward by a fraction of the bar's own high-low
    range before averaging::

        Ratio = c * (High - Low) / (High + Low)
        Upper = SMA(High * (1 + Ratio), length)
        Lower = SMA(Low * (1 - Ratio), length)
        Middle = SMA(Close, length)

    Unlike :func:`bbands` (which scales a fixed multiplier by *rolling*
    standard deviation), the widening here comes from each individual
    bar's *own* high-low range — a big single bar pushes the bands apart
    immediately, with no lag from a rolling deviation window.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        SMA period applied to all three bands.
    c:
        Range-scaling constant. Headley's own default is ``4``.

    Returns
    -------
    pandas.DataFrame
        Columns ``ACCBL_{length}`` (lower), ``ACCBM_{length}`` (middle),
        ``ACCBU_{length}`` (upper). A non-default ``c`` is appended to every
        column (``ACCBL_20_c=3.0``) so two calls never share column names.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.0, 11.0, 14.0, 15.0]
    >>> low = [10.0, 11.0, 9.0, 12.0, 13.0]
    >>> close = [11.0, 12.5, 10.0, 13.5, 14.5]
    >>> out = zeonta.accbands(high, low, close, length=3)
    >>> round(float(out['ACCBU_3'].iloc[-1]), 6)
    17.664469

    References
    ----------
    https://help.tc2000.com/m/69445/l/755840-acceleration-bands
    """
    length = validate_length(length)
    factor = validate_multiplier(c, "c")

    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)

    denom = high_values + low_values
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.where(denom != 0.0, factor * (high_values - low_values) / denom, np.nan)

    upper = rolling_mean(high_values * (1.0 + ratio), length)
    lower = rolling_mean(low_values * (1.0 - ratio), length)
    middle = rolling_mean(close_values, length)

    suffix = f"{length}" + param_suffix(("c", factor, 4.0))
    order = [f"ACCBL_{suffix}", f"ACCBM_{suffix}", f"ACCBU_{suffix}"]
    return wrap_frame(
        dict(zip(order, (lower, middle, upper), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"lower": order[0], "middle": order[1], "upper": order[2]},
    )


def _sqrt_of_nonnegative_mean(per_bar: np.ndarray, length: int) -> np.ndarray:
    """``100 * sqrt(rolling_mean(per_bar, length))``.

    NaN instead of a complex result wherever rounding noise pushes an
    estimator's windowed mean (which is a variance, and so should be
    non-negative) just below zero.
    """
    mean = rolling_mean(per_bar, length)
    with np.errstate(invalid="ignore"):
        result = np.where(mean >= 0.0, 100.0 * np.sqrt(mean), np.nan)
    masked: np.ndarray = np.where(np.isnan(mean), np.nan, result)
    return masked


@indicator(
    category="volatility",
    summary="Extreme-value volatility from the high-low range alone, ~5x more efficient than C2C.",
    outputs=("PARKV",),
    reference="https://www.ivolatility.com/education/parkinsons-historical-volatility/",
)
def parkinson_volatility(high: ArrayLike, low: ArrayLike, length: int = 20) -> pd.Series:
    """Parkinson's extreme-value volatility estimator (Parkinson, 1980).

    Uses only the high-low range, on the theory that the full path a price
    took during the bar — not just where it closed — carries information
    about its variance::

        PARKV = 100 * sqrt(mean(ln(High/Low)^2, length) / (4 * ln(2)))

    Assuming log-normal, zero-drift prices, this is roughly 5x more
    statistically efficient than the equivalent close-to-close standard
    deviation (:func:`stddev` of :func:`log_return`) at the same window
    length — the same "use the whole bar, not just one point" idea
    :func:`true_range`/:func:`atr` apply to range instead of variance.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    length:
        Rolling window, in bars.

    Returns
    -------
    pandas.Series
        Named ``PARKV_{length}``, in percent, not annualized — multiply
        by ``sqrt(periods_per_year)`` to annualize. A non-positive price is
        treated as missing, so only the windows containing it are ``NaN``
        (never ``inf``).

    Notes
    -----
    Assumes zero drift and no opening jumps; a strongly trending or
    gapping series inflates this estimator. :func:`rogers_satchell_volatility`
    and :func:`yang_zhang_volatility` correct for exactly that.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.0, 11.0, 14.0, 15.0]
    >>> low = [10.0, 11.0, 9.0, 12.0, 13.0]
    >>> round(float(zeonta.parkinson_volatility(high, low, length=3).iloc[-1]), 6)
    10.079713

    References
    ----------
    https://www.ivolatility.com/education/parkinsons-historical-volatility/
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low)
    high_values = _positive_or_nan(as_array(high, "high"))
    low_values = _positive_or_nan(as_array(low, "low"))
    require_same_length(high=high_values, low=low_values)

    with np.errstate(divide="ignore", invalid="ignore"):
        per_bar = np.log(high_values / low_values) ** 2
    result = _sqrt_of_nonnegative_mean(per_bar / (4.0 * np.log(2.0)), length)
    return wrap_series(result, common_index(high, low), f"PARKV_{length}")


@indicator(
    category="volatility",
    summary="OHLC volatility adding the open-close jump to Parkinson's range term.",
    outputs=("GKV",),
    reference="https://www.cmegroup.com/trading/fx/files/a_estimation_of_security_price.pdf",
)
def garman_klass_volatility(
    open: ArrayLike, high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 20
) -> pd.Series:
    """Garman-Klass volatility estimator (Garman & Klass, 1980).

    Extends :func:`parkinson_volatility` with the open-close jump::

        GKV = 100 * sqrt(mean(0.5*ln(High/Low)^2 - (2*ln(2)-1)*ln(Close/Open)^2, length))

    Using all four OHLC prices rather than the range alone, this is
    roughly 7.4x more statistically efficient than close-to-close
    volatility at the same window length, assuming (like
    :func:`parkinson_volatility`) zero drift and no opening jump.

    Parameters
    ----------
    open, high, low, close:
        Price series of equal length.
    length:
        Rolling window, in bars.

    Returns
    -------
    pandas.Series
        Named ``GKV_{length}``, in percent, not annualized — multiply by
        ``sqrt(periods_per_year)`` to annualize. A non-positive price is
        treated as missing, so only the windows containing it are ``NaN``.

    Examples
    --------
    >>> import zeonta
    >>> open_ = [10.0, 11.0, 10.5, 12.0, 13.0]
    >>> high = [12.0, 13.0, 11.0, 14.0, 15.0]
    >>> low = [10.0, 11.0, 9.0, 12.0, 13.0]
    >>> close = [11.0, 12.5, 10.0, 13.5, 14.5]
    >>> result = zeonta.garman_klass_volatility(open_, high, low, close, length=3)
    >>> round(float(result.iloc[-1]), 6)
    10.225715

    References
    ----------
    https://www.cmegroup.com/trading/fx/files/a_estimation_of_security_price.pdf
    """
    length = validate_length(length)
    require_aligned_index(open=open, high=high, low=low, close=close)
    open_values = _positive_or_nan(as_array(open, "open"))
    high_values = _positive_or_nan(as_array(high, "high"))
    low_values = _positive_or_nan(as_array(low, "low"))
    close_values = _positive_or_nan(as_array(close, "close"))
    require_same_length(open=open_values, high=high_values, low=low_values, close=close_values)

    with np.errstate(divide="ignore", invalid="ignore"):
        per_bar = (
            0.5 * np.log(high_values / low_values) ** 2
            - (2.0 * np.log(2.0) - 1.0) * np.log(close_values / open_values) ** 2
        )
    result = _sqrt_of_nonnegative_mean(per_bar, length)
    return wrap_series(result, common_index(open, high, low, close), f"GKV_{length}")


def _rogers_satchell_per_bar(
    open_values: np.ndarray,
    high_values: np.ndarray,
    low_values: np.ndarray,
    close_values: np.ndarray,
) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        high_term = np.log(high_values / close_values) * np.log(high_values / open_values)
        low_term = np.log(low_values / close_values) * np.log(low_values / open_values)
        result: np.ndarray = high_term + low_term
    return result


@indicator(
    category="volatility",
    summary="Drift-independent OHLC volatility that stays unbiased in a trending market.",
    outputs=("RSV",),
    reference="https://www.luxalgo.com/library/concept/rogers-satchell-estimator/",
)
def rogers_satchell_volatility(
    open: ArrayLike, high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 20
) -> pd.Series:
    """Rogers-Satchell volatility estimator (Rogers & Satchell, 1991).

    ::

        RSV = 100 * sqrt(mean(ln(High/Close)*ln(High/Open) + ln(Low/Close)*ln(Low/Open), length))

    Unlike :func:`parkinson_volatility` and :func:`garman_klass_volatility`,
    this does not assume zero drift — it stays unbiased whether the
    market trended hard or went nowhere over the window, which is the
    entire reason it exists.

    Parameters
    ----------
    open, high, low, close:
        Price series of equal length.
    length:
        Rolling window, in bars.

    Returns
    -------
    pandas.Series
        Named ``RSV_{length}``, in percent, not annualized — multiply by
        ``sqrt(periods_per_year)`` to annualize. A non-positive price is
        treated as missing, so only the windows containing it are ``NaN``.

    Examples
    --------
    >>> import zeonta
    >>> open_ = [10.0, 11.0, 10.5, 12.0, 13.0]
    >>> high = [12.0, 13.0, 11.0, 14.0, 15.0]
    >>> low = [10.0, 11.0, 9.0, 12.0, 13.0]
    >>> close = [11.0, 12.5, 10.0, 13.5, 14.5]
    >>> result = zeonta.rogers_satchell_volatility(open_, high, low, close, length=3)
    >>> round(float(result.iloc[-1]), 6)
    10.187028

    References
    ----------
    https://www.luxalgo.com/library/concept/rogers-satchell-estimator/
    """
    length = validate_length(length)
    require_aligned_index(open=open, high=high, low=low, close=close)
    open_values = _positive_or_nan(as_array(open, "open"))
    high_values = _positive_or_nan(as_array(high, "high"))
    low_values = _positive_or_nan(as_array(low, "low"))
    close_values = _positive_or_nan(as_array(close, "close"))
    require_same_length(open=open_values, high=high_values, low=low_values, close=close_values)

    per_bar = _rogers_satchell_per_bar(open_values, high_values, low_values, close_values)
    result = _sqrt_of_nonnegative_mean(per_bar, length)
    return wrap_series(result, common_index(open, high, low, close), f"RSV_{length}")


@indicator(
    category="volatility",
    summary="Drift-independent volatility blending overnight, open-close and Rogers-Satchell.",
    outputs=("YZV",),
    reference="https://iwpfinance.com/concepts/technical-analysis/yang-zhang-volatility",
)
def yang_zhang_volatility(
    open: ArrayLike, high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 20
) -> pd.Series:
    """Yang-Zhang volatility estimator (Yang & Zhang, 2000).

    Splits total variance into three parts and recombines them::

        overnight   = ln(Open / Close[-1])
        open_close  = ln(Close / Open)
        k = 0.34 / (1.34 + (length+1)/(length-1))
        YZV = 100 * sqrt(Var(overnight, length) + k*Var(open_close, length)
                          + (1-k)*mean(RogersSatchell_per_bar, length))

    where ``Var`` is the sample variance (mean-subtracted, ``ddof=1``).
    Combining the overnight jump, the intraday drift and
    :func:`rogers_satchell_volatility`'s own drift-independent range term,
    this is the most statistically efficient of the four OHLC volatility
    estimators in this module — roughly 8x more efficient than
    close-to-close at the same window length — while staying unbiased
    under both drift and opening jumps, unlike :func:`parkinson_volatility`
    and :func:`garman_klass_volatility`.

    Parameters
    ----------
    open, high, low, close:
        Price series of equal length.
    length:
        Rolling window, in bars. Must be >= 2 (the sample-variance terms
        need at least two points).

    Returns
    -------
    pandas.Series
        Named ``YZV_{length}``, in percent, not annualized — multiply by
        ``sqrt(periods_per_year)`` to annualize. A non-positive price is
        treated as missing, so only the windows containing it (or, via the
        overnight term, the next bar's open) are ``NaN``.

    Examples
    --------
    >>> import zeonta
    >>> open_ = [10.0, 11.0, 10.5, 12.0, 13.0]
    >>> high = [12.0, 13.0, 11.0, 14.0, 15.0]
    >>> low = [10.0, 11.0, 9.0, 12.0, 13.0]
    >>> close = [11.0, 12.5, 10.0, 13.5, 14.5]
    >>> result = zeonta.yang_zhang_volatility(open_, high, low, close, length=3)
    >>> round(float(result.iloc[-1]), 6)
    20.640059

    References
    ----------
    https://iwpfinance.com/concepts/technical-analysis/yang-zhang-volatility
    """
    length = validate_length(length, minimum=2)
    require_aligned_index(open=open, high=high, low=low, close=close)
    open_values = _positive_or_nan(as_array(open, "open"))
    high_values = _positive_or_nan(as_array(high, "high"))
    low_values = _positive_or_nan(as_array(low, "low"))
    close_values = _positive_or_nan(as_array(close, "close"))
    require_same_length(open=open_values, high=high_values, low=low_values, close=close_values)

    previous_close = np.concatenate(([np.nan], close_values[:-1]))
    with np.errstate(divide="ignore", invalid="ignore"):
        overnight = np.log(open_values / previous_close)
        open_close = np.log(close_values / open_values)
    rs_per_bar = _rogers_satchell_per_bar(open_values, high_values, low_values, close_values)

    variance_overnight = rolling_std(overnight, length, ddof=1) ** 2
    variance_open_close = rolling_std(open_close, length, ddof=1) ** 2
    mean_rs = rolling_mean(rs_per_bar, length)

    k = 0.34 / (1.34 + (length + 1.0) / (length - 1.0))
    total_variance = variance_overnight + k * variance_open_close + (1.0 - k) * mean_rs
    with np.errstate(invalid="ignore"):
        result = np.where(total_variance >= 0.0, 100.0 * np.sqrt(total_variance), np.nan)
    result = np.where(np.isnan(total_variance), np.nan, result)

    return wrap_series(result, common_index(open, high, low, close), f"YZV_{length}")


@indicator(
    category="volatility",
    summary="Bid-ask spread from close vs. the high-low midrange (Abdi & Ranaldo, 2017).",
    reference="https://doi.org/10.1093/rfs/hhx084",
    outputs=("AR",),
)
def abdi_ranaldo_spread(high: ArrayLike, low: ArrayLike, close: ArrayLike) -> pd.Series:
    r"""Abdi-Ranaldo bid-ask spread estimator (Abdi & Ranaldo, 2017).

    Combines :func:`corwin_schultz_spread`'s insight (a bar's high-low
    *midrange* is a better estimate of the efficient price than the close,
    because the bid-ask half-spreads on either side of the range cancel)
    with :func:`roll_spread`'s autocovariance construction — but computed
    from midrange-to-close-to-midrange, not close-to-close::

        eta[t] = (ln(High[t]) + ln(Low[t])) / 2
        S[t]   = sqrt(max((ln(Close[t-1]) - eta[t-1]) * (ln(Close[t-1]) - eta[t]), 0))

    Each bar pairs the *previous* bar's own close against its own midrange
    and the *current* bar's midrange, following the paper's own two-day
    estimator exactly (its indices ``t`` and ``t+1``, aligned here to the
    later bar).

    Parameters
    ----------
    high, low, close:
        Price series of equal length.

    Returns
    -------
    pandas.Series
        Named ``AR``, as a fraction of price (``0.01`` reads as a 1% quoted
        spread). ``NaN`` on the first bar (no previous bar to pair with). A
        non-positive price is treated as missing, so only the two bar pairs
        that include it are ``NaN`` (never ``inf``).

    Notes
    -----
    Like :func:`corwin_schultz_spread` and :func:`roll_spread`, the raw
    product inside the square root can come out negative — the paper's own
    remedy is to floor each single two-day estimate at zero before the
    square root, which this function does, rather than leave it negative or
    turn the whole bar into ``NaN``.

    Examples
    --------
    >>> import zeonta
    >>> high = [100.0, 105.0, 108.0, 112.0]
    >>> low = [95.0, 97.0, 99.0, 103.0]
    >>> close = [96.0, 104.0, 100.0, 110.0]
    >>> round(float(zeonta.abdi_ranaldo_spread(high, low, close).iloc[-1]), 6)
    0.048889

    References
    ----------
    https://doi.org/10.1093/rfs/hhx084
    """
    require_aligned_index(high=high, low=low, close=close)
    high_values = _positive_or_nan(as_array(high, "high"))
    low_values = _positive_or_nan(as_array(low, "low"))
    close_values = _positive_or_nan(as_array(close, "close"))
    size = require_same_length(high=high_values, low=low_values, close=close_values)

    result = np.full(size, np.nan, dtype="float64")
    if size > 1:
        with np.errstate(divide="ignore", invalid="ignore"):
            midrange = (np.log(high_values) + np.log(low_values)) / 2.0
            log_close = np.log(close_values)
            raw = (log_close[:-1] - midrange[:-1]) * (log_close[:-1] - midrange[1:])
        result[1:] = np.sqrt(np.maximum(raw, 0.0))

    return wrap_series(result, common_index(high, low, close), "AR")


@indicator(
    category="volatility",
    summary="Roll's (1984) implicit bid-ask spread from the serial covariance of returns.",
    reference="https://doi.org/10.1111/j.1540-6261.1984.tb03897.x",
    outputs=("ROLL",),
)
def roll_spread(close: ArrayLike, length: int = 21) -> pd.Series:
    """Roll implicit bid-ask spread estimator (Roll, 1984).

    In an efficient market with no new information, trades bouncing between
    the bid and ask induce *negative* first-order serial covariance in
    successive returns, even though the underlying "true" price never
    moved — a bar traded at the ask is more likely to be followed by one
    back at the bid than by another at the ask. The size of that induced
    negative covariance identifies the spread::

        Scov[t]   = Cov(r, r_lag1)   over the trailing `length`-bar window
        Spread[t] = 2 * sqrt(-Scov[t])   if Scov[t] < 0
                    NaN                   otherwise

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Rolling window, in bars. Must be >= 4, so the window contains at
        least 3 returns (2 lag-1 pairs) — the minimum needed for a sample
        covariance at all.

    Returns
    -------
    pandas.Series
        Named ``ROLL_{length}``, as a fraction of price. ``NaN`` for
        warm-up bars, and for any window whose returns have non-negative
        serial covariance — the estimator is simply undefined there (Roll,
        1984; see also Harris, 1990, on this well-known limitation), not
        zero or a negative "spread". A non-positive close is treated as
        missing, so only the windows containing a return to or from it are
        ``NaN``.

    Notes
    -----
    Positive serial covariance is common in practice at daily frequency,
    especially for heavily traded instruments — this estimator was
    designed for, and works best on, higher-frequency (tick-level) data
    where the bid-ask bounce dominates the return process; see
    :func:`corwin_schultz_spread` and :func:`abdi_ranaldo_spread` for
    range-based alternatives that stay defined far more often on daily bars.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 102.0, 101.0, 103.0, 100.0, 104.0]
    >>> round(float(zeonta.roll_spread(close, length=6).iloc[-1]), 6)
    0.053374

    References
    ----------
    https://doi.org/10.1111/j.1540-6261.1984.tb03897.x
    """
    length = validate_length(length, minimum=4)
    values = _positive_or_nan(as_array(close, "close"))
    size = values.shape[0]

    result = np.full(size, np.nan, dtype="float64")
    returns_size = size - 1
    window = length - 1  # number of returns per rolling covariance estimate
    if returns_size >= window:
        with np.errstate(divide="ignore", invalid="ignore"):
            returns = np.diff(values) / values[:-1]
        windows = sliding_window_view(returns, window)
        x = windows[:, :-1]
        y = windows[:, 1:]
        pairs = window - 1
        x_mean = x.mean(axis=1, keepdims=True)
        y_mean = y.mean(axis=1, keepdims=True)
        covariance = ((x - x_mean) * (y - y_mean)).sum(axis=1) / (pairs - 1)
        with np.errstate(invalid="ignore"):
            spread = np.where(covariance < 0.0, 2.0 * np.sqrt(-covariance), np.nan)
        result[length - 1 :] = spread

    return wrap_series(result, common_index(close), f"ROLL_{length}")


#: mu_1^-2 = pi/2 in Barndorff-Nielsen & Shephard's bipower variation, where
#: mu_1 = E|u| = sqrt(2/pi) for a standard normal u.
_BIPOWER_SCALE = np.pi / 2.0


@indicator(
    category="volatility",
    summary="Realized bipower variation: a jump-robust alternative to realized variance.",
    reference="https://doi.org/10.1093/jjfinec/nbi022",
    outputs=("BV",),
)
def bipower_variation(close: ArrayLike, window: int = 20) -> pd.Series:
    """Realized Bipower Variation (Barndorff-Nielsen & Shephard, 2004, 2006).

    Realized variance, ``RV = sum(r_i^2)`` over a window of log returns, is
    a consistent estimator of total quadratic variation — the continuous
    (diffusive) part *and* any jumps. Bipower variation instead sums
    products of *adjacent* absolute returns::

        BV = (pi/2) * sum(|r[i-1]| * |r[i]|, i = 2 .. n)

    over the same window of ``n`` log returns. A single large jump return
    inflates ``RV`` through its own squared value, but only enters ``BV``
    through two bounded cross-products with its (ordinary-sized) neighbours
    — so ``BV`` estimates the *continuous* part of quadratic variation alone,
    largely unaffected by jumps, while ``RV`` picks up both. The gap between
    the two, ``RV - BV``, is this pair's own basis for testing whether a
    jump occurred at all (not implemented here — the paper's full
    Z-statistic jump test additionally needs a realized quarticity
    estimator this function does not compute).

    Parameters
    ----------
    close:
        Closing prices.
    window:
        Number of log returns per estimate (one more bar than this is
        needed). Must be >= 2, so at least one adjacent pair exists.

    Returns
    -------
    pandas.Series
        Named ``BV_{window}``. Always ``>= 0``. ``NaN`` for warm-up bars,
        and for any window containing a return to or from a non-positive
        close (treated as missing, never ``inf``).

    Notes
    -----
    This is the plain realized-BPV estimator from the paper's own equation
    (``sum_{j=2}^{n} |y_{j-1}||y_j|``, scaled by ``mu_1^-2 = pi/2``) with no
    finite-sample bias correction applied — the paper states this
    estimator's consistency with no additional ``n/(n-1)`` adjustment.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0]
    >>> round(float(zeonta.bipower_variation(close, window=5).iloc[-1]), 6)
    0.006253

    References
    ----------
    https://doi.org/10.1093/jjfinec/nbi022
    """
    window = validate_length(window, "window", minimum=2)
    values = _positive_or_nan(as_array(close, "close"))
    size = values.shape[0]

    result = np.full(size, np.nan, dtype="float64")
    with np.errstate(divide="ignore", invalid="ignore"):
        log_returns = np.diff(np.log(values))
    abs_returns = np.abs(log_returns)
    if abs_returns.shape[0] >= window:
        windows = sliding_window_view(abs_returns, window)
        products = windows[:, 1:] * windows[:, :-1]
        bv = _BIPOWER_SCALE * products.sum(axis=1)
        result[window:] = bv

    return wrap_series(result, common_index(close), f"BV_{window}")


@indicator(
    category="volatility",
    summary="Realized variance split into its positive- and negative-return halves.",
    reference="https://doi.org/10.1093/acprof:oso/9780199549498.003.0007",
    outputs=("RSPOS", "RSNEG"),
)
def realized_semivariance(close: ArrayLike, length: int = 20) -> pd.DataFrame:
    """Realized Semivariance (Barndorff-Nielsen, Kinnebrock & Shephard, 2010).

    Splits realized variance, ``RV = sum(r_i^2)`` over a window of log
    returns, into the part driven by up-moves and the part driven by
    down-moves::

        RS+ = sum(r_i^2 : r_i > 0)
        RS- = sum(r_i^2 : r_i <= 0)

    so that ``RS+ + RS- = RV`` exactly. The paper's own motivation: ordinary
    realized variance cannot distinguish a volatile rally from a volatile
    selloff, but ``RS-`` (downside realized variance) on its own is shown to
    carry real predictive power for future volatility that the symmetric
    ``RV`` measure dilutes.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Number of log returns per estimate (one more bar than this is
        needed). Must be >= 1.

    Returns
    -------
    pandas.DataFrame
        Columns ``RSPOS_{length}`` and ``RSNEG_{length}``, both ``>= 0``.
        ``NaN`` for warm-up bars, and for any window containing a return to
        or from a non-positive close (treated as missing, never ``inf``).
        Roles ``"positive"`` and ``"negative"``.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0]
    >>> out = zeonta.realized_semivariance(close, length=5)
    >>> round(float(out["RSPOS_5"].iloc[-1]), 6), round(float(out["RSNEG_5"].iloc[-1]), 6)
    (0.003466, 0.002)

    References
    ----------
    https://doi.org/10.1093/acprof:oso/9780199549498.003.0007
    """
    length = validate_length(length, minimum=1)
    values = _positive_or_nan(as_array(close, "close"))

    with np.errstate(divide="ignore", invalid="ignore"):
        log_returns = np.diff(np.log(values))
    positive_sq = np.where(log_returns > 0.0, log_returns**2, 0.0)
    negative_sq = np.where(log_returns <= 0.0, log_returns**2, 0.0)
    # A NaN log-return (a missing or non-positive close, masked to NaN above)
    # must poison the window sum, not silently drop out via the comparisons
    # above.
    positive_sq = np.where(np.isnan(log_returns), np.nan, positive_sq)
    negative_sq = np.where(np.isnan(log_returns), np.nan, negative_sq)

    positive_padded = np.concatenate(([np.nan], positive_sq))
    negative_padded = np.concatenate(([np.nan], negative_sq))
    rs_pos = rolling_sum(positive_padded, length)
    rs_neg = rolling_sum(negative_padded, length)

    order = [f"RSPOS_{length}", f"RSNEG_{length}"]
    return wrap_frame(
        dict(zip(order, (rs_pos, rs_neg), strict=True)),
        common_index(close),
        order=order,
        roles={"positive": order[0], "negative": order[1]},
    )


@indicator(
    category="volatility",
    summary="Average high-low range, ignoring overnight gaps.",
    outputs=("ADR",),
    reference="https://help.tc2000.com/m/69445/l/1993818-average-daily-range-adr",
)
def adr(high: ArrayLike, low: ArrayLike, length: int = 14) -> pd.Series:
    """Average Daily Range.

    ``ADR = SMA(High - Low, length)``. The same question :func:`atr` asks —
    how much does this usually move in a bar — but from each bar's own range
    only: a gap from the previous close is deliberately not counted, and the
    average is a plain one, not Wilder's.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    length:
        Averaging window, in bars.

    Returns
    -------
    pandas.Series
        Named ``ADR_{length}``, in price units; the first ``length - 1`` bars
        are ``NaN``.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.adr([12.0, 14.0, 13.0], [10.0, 11.0, 12.0], length=3).iloc[-1])
    2.0

    References
    ----------
    https://help.tc2000.com/m/69445/l/1993818-average-daily-range-adr
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    require_same_length(high=high_values, low=low_values)
    result = rolling_mean(high_values - low_values, length)
    return wrap_series(result, common_index(high, low), f"ADR_{length}")


@indicator(
    category="volatility",
    summary="Annualised close-to-close volatility: the standard deviation of log returns.",
    outputs=("HV",),
    reference="https://ta-lib.org/functions/hv.html",
)
def historical_volatility(
    close: ArrayLike, length: int = 20, annualization: Number = 252.0
) -> pd.Series:
    """Historical (realised) volatility.

    ``HV = 100 * sqrt(annualization) * stdev(ln(Close / Close[1]), length)``,
    with the sample standard deviation (``n - 1``) — the close-to-close
    estimator that option pricing texts quote and that the range-based
    :func:`parkinson_volatility` family is measured against.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Number of returns in the window. Must be >= 2.
    annualization:
        Bars per year: 252 for daily stock bars, 365 for daily crypto bars.
        ``1`` leaves the per-bar figure.

    Returns
    -------
    pandas.Series
        Named ``HV_{length}``, in percent; the first ``length`` bars are
        ``NaN``. A non-default ``annualization`` is appended to the name. A
        non-positive price is treated as missing.

    Notes
    -----
    Reported in percent like the rest of this library's volatility
    estimators; TA-Lib's ``HV`` is the same number as a fraction. Unlike
    those estimators, this one is annualised by default, because that is
    the form "historical volatility" is quoted in.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 101.0, 99.0, 102.0]
    >>> round(float(zeonta.historical_volatility(close, length=3).iloc[-1]), 6)
    39.837116

    References
    ----------
    https://ta-lib.org/functions/hv.html

    Hull, J. C. "Options, Futures, and Other Derivatives", section
    "Estimating Volatility from Historical Data".
    """
    length = validate_length(length, minimum=2)
    factor = validate_multiplier(annualization, "annualization")
    values = _positive_or_nan(as_array(close, "close"))

    returns = np.full(values.shape[0], np.nan, dtype="float64")
    returns[1:] = np.diff(np.log(values))
    result = 100.0 * np.sqrt(factor) * rolling_std(returns, length, ddof=1)
    suffix = param_suffix(("annualization", factor, 252.0))
    return wrap_series(result, common_index(close), f"HV_{length}{suffix}")
