"""Statistics: rolling standard deviation, variance, z-score, skewness, kurtosis, MAD, returns."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view

from ._core import (
    ArrayLike,
    Number,
    as_array,
    common_index,
    indicator,
    param_suffix,
    rolling_mean,
    rolling_std,
    rolling_sum,
    validate_length,
    validate_multiplier,
    wrap_series,
)

__all__ = [
    "cdar",
    "cumulative_return",
    "drawdown",
    "ffd",
    "kurtosis",
    "log_return",
    "mad",
    "max_drawdown",
    "median",
    "percent_rank",
    "percentile",
    "realized_kurtosis",
    "realized_skewness",
    "sharpe_ratio",
    "skewness",
    "sortino_ratio",
    "stddev",
    "variance",
    "zscore",
]


def _positive_or_nan(values: np.ndarray) -> np.ndarray:
    """*values* with every non-positive or non-finite price replaced by ``NaN``.

    A log or a ratio of prices is undefined at a price of exactly ``0`` (or
    below). Masking those bars up front, before any ``np.log``/division,
    keeps them from leaking ``inf`` — and ``inf - inf`` RuntimeWarnings in
    later window arithmetic — into the result: the bad bar becomes an
    ordinary missing value, which only blanks the windows that still
    contain it. ``+inf`` is masked too, as an equally invalid price. Shared
    with the log/return-based indicators in :mod:`zeonta.volatility` and
    :mod:`zeonta.volume`.
    """
    result: np.ndarray = np.where(np.isfinite(values) & (values > 0.0), values, np.nan)
    return result


def _validate_ddof(ddof: int, length: int) -> int:
    """Validate a delta-degrees-of-freedom parameter against its window *length*.

    Must be an integer ``>= 0`` (``bool`` rejected) and strictly smaller than
    *length* — at ``ddof >= length`` the deviation's divisor ``length - ddof``
    is zero or negative. ``rolling_std`` already rejects that case, but only
    once the input is long enough to fill a window; checking here makes the
    rejection independent of input length. Shared with :func:`~zeonta.bbands`.
    """
    ddof = validate_length(ddof, "ddof", minimum=0)
    if ddof >= length:
        raise ValueError(f"'length' must be greater than ddof={ddof}, got {length}")
    return ddof


@indicator(
    category="statistics",
    summary="Rolling standard deviation of price.",
    reference="https://en.wikipedia.org/wiki/Standard_deviation",
    outputs=("STDDEV",),
)
def stddev(close: ArrayLike, length: int = 20, ddof: int = 0) -> pd.Series:
    """Rolling Standard Deviation.

    ``STDDEV = std(Close, n)``. ``ddof=0`` (population, the default) matches
    what :func:`bbands` uses; pass ``ddof=1`` for the sample estimate.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window.
    ddof:
        Delta degrees of freedom. An integer ``>= 0`` and ``< length``.

    Returns
    -------
    pandas.Series
        Named ``STDDEV_{length}``; a non-default ``ddof`` is appended as
        ``STDDEV_{length}_ddof{ddof}`` so two calls never share a name.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.stddev([1.0, 2.0, 3.0, 4.0], length=4).iloc[-1])
    1.118033988749895
    >>> zeonta.stddev([1.0, 2.0, 3.0, 4.0], length=4, ddof=1).name
    'STDDEV_4_ddof=1'
    """
    length = validate_length(length)
    ddof = _validate_ddof(ddof, length)
    values = as_array(close, "close")
    result = rolling_std(values, length, ddof=ddof)
    name = f"STDDEV_{length}" + param_suffix(("ddof", ddof, 0))
    return wrap_series(result, common_index(close), name)


@indicator(
    category="statistics",
    summary="Rolling variance of price.",
    reference="https://en.wikipedia.org/wiki/Variance",
    outputs=("VAR",),
)
def variance(close: ArrayLike, length: int = 20, ddof: int = 0) -> pd.Series:
    """Rolling Variance.

    ``VAR = variance(Close, n)`` — the square of :func:`stddev`, computed
    directly rather than by squaring it.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window.
    ddof:
        Delta degrees of freedom. An integer ``>= 0`` and ``< length``.

    Returns
    -------
    pandas.Series
        Named ``VAR_{length}``; a non-default ``ddof`` is appended as
        ``VAR_{length}_ddof{ddof}`` so two calls never share a name.

    Examples
    --------
    >>> import zeonta
    >>> round(float(zeonta.variance([1.0, 2.0, 3.0, 4.0], length=4).iloc[-1]), 6)
    1.25
    """
    length = validate_length(length)
    ddof = _validate_ddof(ddof, length)
    values = as_array(close, "close")
    std = rolling_std(values, length, ddof=ddof)
    name = f"VAR_{length}" + param_suffix(("ddof", ddof, 0))
    return wrap_series(std * std, common_index(close), name)


@indicator(
    category="statistics",
    summary="How many standard deviations price sits from its own rolling mean.",
    reference="https://en.wikipedia.org/wiki/Standard_score",
    outputs=("ZSCORE",),
)
def zscore(close: ArrayLike, length: int = 20) -> pd.Series:
    """Rolling Z-Score.

    ``ZSCORE = (Close - SMA(Close, n)) / STDDEV(Close, n)`` (population
    standard deviation). A statistical cousin of :func:`bbands`: the same
    mean and spread, expressed as a single number of standard deviations
    rather than a pair of bands to plot price against.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window for both the mean and the standard deviation.

    Returns
    -------
    pandas.Series
        Named ``ZSCORE_{length}``. ``NaN`` wherever the window's standard
        deviation is exactly ``0`` (a perfectly flat window).

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.zscore([1.0, 2.0, 3.0, 4.0, 10.0], length=4).iloc[-1])
    1.6867605906952476
    """
    length = validate_length(length)
    values = as_array(close, "close")
    mean = rolling_mean(values, length)
    std = rolling_std(values, length, ddof=0)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(std > 0.0, (values - mean) / std, np.nan)
    return wrap_series(result, common_index(close), f"ZSCORE_{length}")


def _rolling_moment_windows(values: np.ndarray, length: int) -> tuple[np.ndarray, np.ndarray]:
    """``(windows, means)`` for every rolling window of *length*, NaN-padded to length."""
    size = values.shape[0]
    if size < length:
        return np.empty((0, length)), np.empty(0)
    windows = sliding_window_view(values, length)
    return windows, windows.mean(axis=1)


@indicator(
    category="statistics",
    summary="Adjusted Fisher-Pearson skewness: which tail of the recent distribution is longer.",
    reference="https://en.wikipedia.org/wiki/Skewness",
    outputs=("SKEW",),
)
def skewness(close: ArrayLike, length: int = 20) -> pd.Series:
    """Rolling Skewness (adjusted Fisher-Pearson coefficient).

    ``G1 = (sqrt(n*(n-1)) / (n-2)) * (m3 / m2^1.5)``, where ``m2``/``m3``
    are the window's 2nd/3rd central moments — the same bias-adjusted
    formula :meth:`pandas.Series.rolling.skew` uses (checked against it
    directly while this was written). Positive means a longer right tail
    (occasional sharp rallies within an otherwise typical window),
    negative a longer left tail (occasional sharp drops).

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window. Must be >= 3.

    Returns
    -------
    pandas.Series
        Named ``SKEW_{length}``. ``NaN`` wherever the window is perfectly
        flat (zero variance, so the ratio is undefined).

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.skewness([1.0, 2.0, 3.0, 4.0, 20.0], length=5).iloc[-1])
    2.125050587633151
    """
    length = validate_length(length, minimum=3)
    values = as_array(close, "close")
    windows, mean = _rolling_moment_windows(values, length)
    result = np.full(values.shape[0], np.nan, dtype="float64")
    if windows.shape[0] > 0:
        deviation = windows - mean[:, None]
        m2 = np.mean(deviation**2, axis=1)
        m3 = np.mean(deviation**3, axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            g1 = np.where(m2 > 0.0, m3 / m2**1.5, np.nan)
        adjustment = np.sqrt(length * (length - 1)) / (length - 2)
        result[length - 1 :] = adjustment * g1
    return wrap_series(result, common_index(close), f"SKEW_{length}")


@indicator(
    category="statistics",
    summary="Adjusted Fisher-Pearson excess kurtosis: how fat-tailed the recent distribution is.",
    reference="https://en.wikipedia.org/wiki/Kurtosis",
    outputs=("KURT",),
)
def kurtosis(close: ArrayLike, length: int = 20) -> pd.Series:
    """Rolling Kurtosis (adjusted Fisher-Pearson excess coefficient).

    ``G2 = ((n-1) / ((n-2)*(n-3))) * ((n+1)*g2 + 6)``, where
    ``g2 = m4/m2^2 - 3`` and ``m2``/``m4`` are the window's 2nd/4th central
    moments — the same bias-adjusted formula
    :meth:`pandas.Series.rolling.kurt` uses (checked against it directly
    while this was written). ``0`` is normal-distribution-like tails;
    positive means fatter tails / more outliers than normal (a window
    with a few large moves and otherwise little else); negative means
    thinner tails than normal.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window. Must be >= 4.

    Returns
    -------
    pandas.Series
        Named ``KURT_{length}``. ``NaN`` wherever the window is perfectly
        flat (zero variance, so the ratio is undefined).

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.kurtosis([1.0, 2.0, 3.0, 4.0, 5.0, 30.0], length=6).iloc[-1])
    5.663774197249584
    """
    length = validate_length(length, minimum=4)
    values = as_array(close, "close")
    windows, mean = _rolling_moment_windows(values, length)
    result = np.full(values.shape[0], np.nan, dtype="float64")
    if windows.shape[0] > 0:
        deviation = windows - mean[:, None]
        m2 = np.mean(deviation**2, axis=1)
        m4 = np.mean(deviation**4, axis=1)
        with np.errstate(divide="ignore", invalid="ignore"):
            g2 = np.where(m2 > 0.0, m4 / m2**2 - 3.0, np.nan)
        adjustment = (length - 1) / ((length - 2) * (length - 3))
        result[length - 1 :] = adjustment * ((length + 1) * g2 + 6.0)
    return wrap_series(result, common_index(close), f"KURT_{length}")


@indicator(
    category="statistics",
    summary="Rolling median absolute deviation: a spread measure robust to outliers.",
    reference="https://en.wikipedia.org/wiki/Median_absolute_deviation",
    outputs=("MAD",),
)
def mad(close: ArrayLike, length: int = 20) -> pd.Series:
    """Rolling Median Absolute Deviation.

    ``MAD = median(|Close - median(Close, n)|, n)``. Unlike
    :func:`stddev` (which squares every deviation, so one large outlier
    dominates the reading) or the mean absolute deviation :func:`cci`
    uses internally, taking the *median* of the absolute deviations makes
    this robust to a single wild bar within the window.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window. Must be >= 2.

    Returns
    -------
    pandas.Series
        Named ``MAD_{length}``.

    Notes
    -----
    ``MAD`` here is the *median* absolute deviation (about the window
    median). pandas-ta's indicator of the same name is the *mean* absolute
    deviation (about the window mean) — the quantity :func:`cci` uses — so
    the two give different values under the same name.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.mad([1.0, 2.0, 3.0, 4.0, 100.0], length=5).iloc[-1])
    1.0
    """
    length = validate_length(length, minimum=2)
    values = as_array(close, "close")
    size = values.shape[0]
    result = np.full(size, np.nan, dtype="float64")
    if size >= length:
        windows = sliding_window_view(values, length)
        median = np.median(windows, axis=1, keepdims=True)
        result[length - 1 :] = np.median(np.abs(windows - median), axis=1)
    return wrap_series(result, common_index(close), f"MAD_{length}")


@indicator(
    category="statistics",
    summary="Logarithmic return over a fixed bar lag.",
    reference="https://en.wikipedia.org/wiki/Rate_of_return",
    outputs=("LOGRET",),
)
def log_return(close: ArrayLike, length: int = 1) -> pd.Series:
    """Logarithmic Return.

    ``LOGRET = ln(Close[t] / Close[t-n])``. Unlike :func:`roc`'s simple
    percentage change, log returns are additive across time (the sum of
    single-bar log returns over a window equals the log return over the
    whole window), which is why they are the usual choice for statistical
    work on a return series rather than for charting.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Bars to look back. Must be >= 1.

    Returns
    -------
    pandas.Series
        Named ``LOGRET_{length}``. ``NaN`` for the first ``length`` bars, and
        for any bar whose own or ``length``-bars-earlier close is
        non-positive (the log is undefined there) rather than ``±inf``.

    Examples
    --------
    >>> import zeonta
    >>> import numpy as np
    >>> float(zeonta.log_return([100.0, 110.0]).iloc[-1]) == float(np.log(1.1))
    True
    """
    length = validate_length(length)
    values = _positive_or_nan(as_array(close, "close"))
    size = values.shape[0]
    result = np.full(size, np.nan, dtype="float64")
    if size > length:
        with np.errstate(divide="ignore", invalid="ignore"):
            result[length:] = np.log(values[length:] / values[:-length])
    return wrap_series(result, common_index(close), f"LOGRET_{length}")


def _ffd_weights(d: float, threshold: float) -> np.ndarray:
    """Binomial-series weights for fixed-width fractional differentiation.

    ``w_0 = 1``, ``w_k = -w_{k-1} * (d - k + 1) / k`` (the coefficients of
    ``(1-B)^d`` expanded as a binomial series in the backshift operator
    ``B``), generated until the newest weight's magnitude drops below
    *threshold* — the fixed truncation window this indicator is named for.
    """
    weights = [1.0]
    k = 1
    while True:
        next_weight = -weights[-1] * (d - k + 1) / k
        if abs(next_weight) < threshold:
            break
        weights.append(next_weight)
        k += 1
    return np.array(weights, dtype="float64")


@indicator(
    category="statistics",
    summary="Fractionally differenced price with a fixed-width weight window (Lopez de Prado).",
    reference="https://doi.org/10.1002/9781119482086",
    outputs=("FFD",),
)
def ffd(close: ArrayLike, d: Number = 0.5, threshold: Number = 1e-3) -> pd.Series:
    """Fixed-width window Fractional Differentiation (Lopez de Prado, 2018).

    Plain differencing (:func:`log_return`'s ``length=1`` case, or a plain
    ``Close.diff()``) removes *all* memory of a series' own level to force
    stationarity — order ``d=1``. This generalizes differencing to any
    fractional order ``0 < d < 1`` via the binomial series expansion of
    ``(1-B)^d`` (``B`` the backshift/lag operator)::

        w_0 = 1
        w_k = -w_{k-1} * (d - k + 1) / k,  k = 1, 2, ...

    generating weights until ``|w_k| < threshold`` — the *fixed-width*
    truncation this indicator is named for, chapter 5 of *Advances in
    Financial Machine Learning*'s alternative to expanding-window fractional
    differentiation, which instead reweights its *entire* history at every
    bar and is not causal in the same simple convolution sense. With the
    weights truncated to a fixed count ``l*`` (one shy of the first index
    whose weight falls below *threshold*), the output at each bar is::

        FFD[t] = sum(w_k * Close[t-k], k = 0 .. l*)

    the same fixed set of weights applied at every bar. A ``d`` close to
    ``0`` barely differences the series at all (it stays close to
    ``Close`` itself, non-stationary); ``d`` close to ``1`` approaches
    plain first differencing (stationary, but memory-free). The idea is
    to find the *smallest* ``d`` that achieves stationarity, keeping as
    much of the original series' memory as the transform allows — this
    function computes the transform for a chosen ``d``, not that search.

    Parameters
    ----------
    close:
        Closing prices.
    d:
        Fractional differencing order. Must satisfy ``0 < d < 1``; this
        function does not estimate an optimal ``d`` for you (typically
        found externally via an ADF stationarity test on a grid of ``d``
        values, per the book's own worked example).
    threshold:
        Weight-loss threshold controlling how many weights are kept: a
        smaller value keeps a longer (and slower) weight window with less
        approximation error relative to the full, untruncated expansion.
        Must satisfy ``0 < threshold < 1``. The book's own default (also
        used by this method's independent open-source replications, e.g.
        ``mlfinlab``'s ``frac_diff_ffd``) is ``1e-5``, but that keeps
        several *hundred* weights even at ``d=0.5`` — a window this
        library's other rolling indicators never ask for. ``1e-3`` (this
        function's own default, not the book's) keeps the same weight
        *formula* and truncation *rule* while needing a far shorter, more
        usable window; pass ``1e-5`` yourself to match the book's own
        examples exactly.

    Returns
    -------
    pandas.Series
        Named ``FFD_{d}_{threshold}``. ``NaN`` for the first ``l*`` bars,
        where ``l*`` (one less than the weight count) is the width of the
        fixed window every later bar's estimate is convolved over.

    Notes
    -----
    Every output bar is a fixed linear combination of a *fixed* number of
    trailing closes, so a single non-finite bar only poisons the bars whose
    own window still contains it — the same self-recovering behaviour every
    other rolling-window indicator in this library has, with no special
    casing needed.

    Examples
    --------
    >>> import zeonta
    >>> closes = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0, 97.0, 104.0]
    >>> round(float(zeonta.ffd(closes, d=0.5, threshold=0.2).iloc[-1]), 6)
    55.5

    References
    ----------
    https://doi.org/10.1002/9781119482086
    """
    d = validate_multiplier(d, "d", minimum=0.0)
    if d >= 1.0:
        raise ValueError(f"'d' must satisfy 0 < d < 1, got {d}")
    threshold = validate_multiplier(threshold, "threshold", minimum=0.0)
    if threshold >= 1.0:
        raise ValueError(f"'threshold' must satisfy 0 < threshold < 1, got {threshold}")

    values = as_array(close, "close")
    size = values.shape[0]
    weights = _ffd_weights(float(d), float(threshold))
    width = weights.shape[0] - 1  # l*: bars looked back beyond the current one

    result = np.full(size, np.nan, dtype="float64")
    if size > width:
        windows = sliding_window_view(values, width + 1)
        result[width:] = windows @ weights[::-1]
    return wrap_series(result, common_index(close), f"FFD_{d}_{threshold}")


@indicator(
    category="statistics",
    summary="Cumulative percentage return since the start of the series.",
    reference="https://en.wikipedia.org/wiki/Rate_of_return",
    outputs=("CUMRET",),
)
def cumulative_return(close: ArrayLike) -> pd.Series:
    """Cumulative Return.

    ``CUMRET = (Close[t] / Close[0] - 1) * 100`` — the running percentage
    gain or loss since the very first bar of the input, unlike every
    other indicator in this library, which only ever looks back a fixed
    *length* of bars. Re-running this on a longer history changes every
    earlier value, since the anchor point (bar 0) changes with it —
    intentional, since the whole point is "return since the start of
    *this* series," but worth knowing before comparing two calls made
    with different amounts of history.

    Parameters
    ----------
    close:
        Closing prices.

    Returns
    -------
    pandas.Series
        Named ``CUMRET``, in percent. Always ``0`` on the first bar. A bar
        with a non-positive close is ``NaN`` (a return to or from a price of
        ``0`` is undefined) — and if the *first* close is non-positive, the
        anchor itself is undefined, so every bar is ``NaN`` rather than
        ``±inf``.

    Notes
    -----
    The result is a *percentage* (``10.0`` reads as +10%). pandas-ta's
    cumulative-return helpers report the same quantity as a *fraction*
    (``0.10``), so values differ by a factor of 100 between the two.

    Examples
    --------
    >>> import zeonta
    >>> [round(v, 6) for v in zeonta.cumulative_return([100.0, 110.0, 90.0])]
    [0.0, 10.0, -10.0]
    """
    values = _positive_or_nan(as_array(close, "close"))
    with np.errstate(divide="ignore", invalid="ignore"):
        result = (values / values[0] - 1.0) * 100.0
    return wrap_series(result, common_index(close), "CUMRET")


@indicator(
    category="statistics",
    summary="Percentage decline from the running peak, since the start of the series.",
    reference="https://en.wikipedia.org/wiki/Drawdown_(economics)",
    outputs=("DD",),
)
def drawdown(close: ArrayLike) -> pd.Series:
    """Drawdown.

    ``DD = (Close - CumMax(Close)) / CumMax(Close) * 100``, where
    ``CumMax`` is the running (expanding) all-time-high of ``Close`` up
    to and including the current bar. Always ``<= 0``; ``0`` exactly at
    every new high.

    Parameters
    ----------
    close:
        Closing prices.

    Returns
    -------
    pandas.Series
        Named ``DD``. Like :func:`cumulative_return`, this looks back to
        the start of whatever series you pass in rather than a fixed
        *length* — prepending more history can only ever move the running
        peak higher (or leave it unchanged), so it can change every later
        value the same way :func:`cumulative_return` does. A bar with a
        non-positive close is ``NaN`` (treated as missing, so it neither
        sets nor is measured against the running peak); bars after it
        recover normally.

    Notes
    -----
    The result is a *percentage* (``-40.0`` reads as a 40% decline).
    pandas-ta's drawdown reports the same quantity as a *fraction*
    (``-0.40``), so values differ by a factor of 100 between the two.

    Examples
    --------
    >>> import zeonta
    >>> [round(v, 6) for v in zeonta.drawdown([10.0, 12.0, 11.0, 15.0, 9.0])]
    [0.0, 0.0, -8.333333, 0.0, -40.0]

    References
    ----------
    https://en.wikipedia.org/wiki/Drawdown_(economics)
    """
    # Non-positive prices are masked to NaN first, so the running peak below
    # is always strictly positive (or NaN) and the division can never hit 0.
    values = _positive_or_nan(as_array(close, "close"))
    # A plain np.maximum.accumulate would let one missing bar poison every
    # later running-peak value with NaN forever; pandas' own cummax skips
    # a NaN instead, holding the last real peak — the same
    # gap-does-not-poison-the-rest convention this library's running
    # totals (obv, adl) already follow, applied to a running maximum.
    running_peak = pd.Series(values).cummax().to_numpy()
    result = (values - running_peak) / running_peak * 100.0
    return wrap_series(result, common_index(close), "DD")


@indicator(
    category="statistics",
    summary="Realized skewness of returns, normalized by realized volatility (Amaya et al., 2015).",
    reference="https://doi.org/10.1016/j.jfineco.2015.02.009",
    outputs=("RSKEW",),
)
def realized_skewness(close: ArrayLike, length: int = 20) -> pd.Series:
    r"""Realized Skewness (Amaya, Christoffersen, Jacobs & Vasquez, 2015).

    A different construction from :func:`skewness`: that function computes
    the adjusted Fisher-Pearson moment ratio directly on rolling *price*
    levels; this one follows Amaya et al.'s own normalization, built from
    the window's *log returns* rescaled by its own realized volatility
    rather than by a bias-adjustment factor::

        RVar   = sum(r_i^2, i = 1..n)
        RSkew  = sqrt(n) * sum(r_i^3, i = 1..n) / RVar^1.5

    over a window of ``n`` log returns ``r_i``. The paper's own setting
    computes this from 5-minute intraday returns aggregated into a daily,
    then weekly, statistic; this function applies the identical formula to
    whatever bar frequency ``close`` is sampled at, generalizing the
    *estimator* rather than the paper's own specific data frequency — the
    same "same formula, this library's own bar-based generalization"
    relationship :func:`~zeonta.bipower_variation` and
    :func:`~zeonta.realized_semivariance` already have with their own
    sources.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Number of log returns per estimate (one more bar than this is
        needed). Must be >= 2.

    Returns
    -------
    pandas.Series
        Named ``RSKEW_{length}``. Negative means the window's return
        distribution has a fatter left (down-move) tail than right,
        positive the opposite — the same sign convention as
        :func:`skewness`, on a differently normalized quantity. ``NaN`` for
        warm-up bars and wherever the window's realized variance is exactly
        ``0`` (a perfectly flat window, undefined ratio), and for any
        window containing a return to or from a non-positive close.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0]
    >>> round(float(zeonta.realized_skewness(close, length=5).iloc[-1]), 6)
    0.435825

    References
    ----------
    Amaya, D., Christoffersen, P., Jacobs, K., Vasquez, A. (2015). "Does
    Realized Skewness Predict the Cross-Section of Equity Returns?".
    Journal of Financial Economics 118(1), 135-167.
    https://doi.org/10.1016/j.jfineco.2015.02.009
    """
    length = validate_length(length, minimum=2)
    values = _positive_or_nan(as_array(close, "close"))

    with np.errstate(divide="ignore", invalid="ignore"):
        log_returns = np.diff(np.log(values))
    padded_sq = np.concatenate(([np.nan], log_returns**2))
    padded_cubed = np.concatenate(([np.nan], log_returns**3))

    realized_variance = rolling_sum(padded_sq, length)
    sum_cubed = rolling_sum(padded_cubed, length)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(
            realized_variance > 0.0,
            np.sqrt(length) * sum_cubed / realized_variance**1.5,
            np.nan,
        )
    result = np.where(np.isnan(realized_variance), np.nan, result)

    return wrap_series(result, common_index(close), f"RSKEW_{length}")


@indicator(
    category="statistics",
    summary="Realized kurtosis of returns, normalized by realized volatility (Amaya et al., 2015).",
    reference="https://doi.org/10.1016/j.jfineco.2015.02.009",
    outputs=("RKURT",),
)
def realized_kurtosis(close: ArrayLike, length: int = 20) -> pd.Series:
    r"""Realized Kurtosis (Amaya, Christoffersen, Jacobs & Vasquez, 2015).

    :func:`realized_skewness`'s companion statistic, from the same paper:
    the window's 4th-power log returns rescaled by its own squared realized
    volatility rather than :func:`kurtosis`'s bias-adjustment factor applied
    to price levels::

        RVar   = sum(r_i^2, i = 1..n)
        RKurt  = n * sum(r_i^4, i = 1..n) / RVar^2

    over a window of ``n`` log returns ``r_i``. See :func:`realized_skewness`
    for how this differs from :func:`kurtosis` and how it generalizes the
    paper's own intraday construction to an arbitrary bar frequency.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Number of log returns per estimate (one more bar than this is
        needed). Must be >= 2.

    Returns
    -------
    pandas.Series
        Named ``RKURT_{length}``. Always ``>= 0``; larger means fatter
        tails relative to the window's own realized volatility (unlike
        :func:`kurtosis`, this is not *excess* kurtosis — there is no ``-3``
        term, so a normal-like return process reads near the fourth
        standardized moment of ``3``, not near ``0``). ``NaN`` for warm-up
        bars and wherever the window's realized variance is exactly ``0``,
        and for any window containing a return to or from a non-positive
        close.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 101.0, 99.0, 102.0, 98.0, 103.0]
    >>> round(float(zeonta.realized_kurtosis(close, length=5).iloc[-1]), 6)
    1.615609

    References
    ----------
    Amaya, D., Christoffersen, P., Jacobs, K., Vasquez, A. (2015). "Does
    Realized Skewness Predict the Cross-Section of Equity Returns?".
    Journal of Financial Economics 118(1), 135-167.
    https://doi.org/10.1016/j.jfineco.2015.02.009
    """
    length = validate_length(length, minimum=2)
    values = _positive_or_nan(as_array(close, "close"))

    with np.errstate(divide="ignore", invalid="ignore"):
        log_returns = np.diff(np.log(values))
    padded_sq = np.concatenate(([np.nan], log_returns**2))
    padded_quartic = np.concatenate(([np.nan], log_returns**4))

    realized_variance = rolling_sum(padded_sq, length)
    sum_quartic = rolling_sum(padded_quartic, length)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(
            realized_variance > 0.0,
            length * sum_quartic / realized_variance**2,
            np.nan,
        )
    result = np.where(np.isnan(realized_variance), np.nan, result)

    return wrap_series(result, common_index(close), f"RKURT_{length}")


@indicator(
    category="statistics",
    summary="Conditional Drawdown at Risk: average of the worst drawdowns in a rolling window.",
    reference="https://doi.org/10.21314/JCF.2005.121",
    outputs=("CDAR",),
)
def cdar(close: ArrayLike, length: int = 100, alpha: Number = 0.95) -> pd.Series:
    """Conditional Drawdown at Risk (Chekhlov, Uryasev & Zabarankin, 2005).

    The CVaR/Expected-Shortfall construction applied to a drawdown series
    instead of a return series, reusing :func:`drawdown` rather than
    recomputing the running peak. Over a rolling window of ``length``
    drawdown *magnitudes* (``-drawdown``, so every value is ``>= 0``), CDaR
    at confidence ``alpha`` is the mean of the worst ``(1 - alpha)``
    fraction of that window's drawdowns::

        k     = ceil((1 - alpha) * length)
        CDaR  = mean of the k largest drawdown magnitudes in the window

    The paper's own definition is a Rockafellar-Uryasev-style optimization
    (``min_zeta { zeta + mean[(D - zeta)_+] / (1 - alpha) }``), but its own
    Theorem 1 proves the optimal ``zeta`` equals the window's own
    ``alpha``-quantile drawdown (the "Drawdown at Risk", DaR) and that at
    that optimum the objective reduces exactly to the worst-fraction average
    above — this function implements that closed-form equivalent directly,
    not an independent approximation.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Rolling window, in bars, over the drawdown series. Must be >= 2.
    alpha:
        Confidence level. Must satisfy ``0 < alpha < 1``. ``0.95`` (the
        default) means "the average of the worst 5% of drawdowns in the
        window".

    Returns
    -------
    pandas.Series
        Named ``CDAR_{length}_{alpha}``, reported as a positive percentage
        (like :func:`~zeonta.ulcer_index`, not signed like
        :func:`drawdown` itself) — ``8.0`` reads as "the expected worst-case
        drawdown magnitude over this window is about 8%". ``NaN`` for
        warm-up bars and for any window containing a non-finite drawdown.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 90.0, 80.0, 70.0, 60.0]
    >>> round(float(zeonta.cdar(close, length=5, alpha=0.6).iloc[-1]), 6)
    35.0

    References
    ----------
    Chekhlov, A., Uryasev, S., Zabarankin, M. (2005). "Drawdown Measure in
    Portfolio Optimization". International Journal of Theoretical and
    Applied Finance 8(1), 13-58. https://doi.org/10.21314/JCF.2005.121
    """
    length = validate_length(length, minimum=2)
    alpha = validate_multiplier(alpha, "alpha")
    if alpha >= 1.0:
        raise ValueError(f"'alpha' must satisfy 0 < alpha < 1, got {alpha}")

    magnitude = -drawdown(close).to_numpy()
    size = magnitude.shape[0]
    k = max(1, int(np.ceil((1.0 - alpha) * length)))

    result = np.full(size, np.nan, dtype="float64")
    if size >= length:
        windows = sliding_window_view(magnitude, length)
        finite = np.all(np.isfinite(windows), axis=1)
        sorted_desc = -np.sort(-windows, axis=1)
        top_k_mean = sorted_desc[:, :k].mean(axis=1)
        result[length - 1 :] = np.where(finite, top_k_mean, np.nan)

    return wrap_series(result, common_index(close), f"CDAR_{length}_{alpha}")


#: Spread below which a window of simple returns is rounding noise: returns of
#: exactly constant growth differ from one another by a few ulps of 1.0, and
#: dividing by that would report a Sharpe ratio in the quadrillions.
_RETURN_NOISE = 1e-14


def _excess_returns(close: ArrayLike, benchmark: float) -> np.ndarray:
    """Per-bar simple returns of *close* minus *benchmark*; ``NaN`` on bar 0."""
    values = _positive_or_nan(as_array(close, "close"))
    returns = np.full(values.shape[0], np.nan, dtype="float64")
    returns[1:] = values[1:] / values[:-1] - 1.0
    excess: np.ndarray = returns - benchmark
    return excess


def _annualized_ratio(mean: np.ndarray, risk: np.ndarray, annualization: float) -> np.ndarray:
    """``sqrt(annualization) * mean / risk``, ``NaN`` where *risk* is only rounding noise."""
    with np.errstate(divide="ignore", invalid="ignore"):
        ratio = np.sqrt(annualization) * mean / risk
    result: np.ndarray = np.where(risk > _RETURN_NOISE, ratio, np.nan)
    return result


@indicator(
    category="statistics",
    summary="Rolling reward-to-risk: mean excess return over its standard deviation, annualised.",
    outputs=("SHARPE",),
    reference="https://web.stanford.edu/~wfsharpe/art/sr/sr.htm",
)
def sharpe_ratio(
    close: ArrayLike,
    length: int = 20,
    risk_free: Number = 0.0,
    annualization: Number = 252.0,
) -> pd.Series:
    """Rolling Sharpe Ratio (William Sharpe, 1994 ex post form).

    ``SHARPE = sqrt(annualization) * mean(d) / stdev(d)`` over the last
    ``length`` values of ``d = Close / Close[1] - 1 - risk_free``, with the
    sample standard deviation (``n - 1``).

    Parameters
    ----------
    close:
        Prices or an equity curve.
    length:
        Number of returns in the window. Must be >= 2.
    risk_free:
        Risk-free return **per bar**, as a fraction. For an annual rate
        ``R`` pass ``(1 + R) ** (1 / annualization) - 1``.
    annualization:
        Bars per year. ``1`` gives the raw per-bar ratio.

    Returns
    -------
    pandas.Series
        Named ``SHARPE_{length}``; the first ``length`` bars are ``NaN``.
        Non-default ``risk_free`` and ``annualization`` are appended.

    Notes
    -----
    ``NaN`` when every return in the window is the same: with no spread the
    ratio is undefined. (TA-Lib reports ±inf there.) A 20-bar Sharpe ratio is
    a very noisy estimate; longer windows are needed to compare strategies.

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 102.0, 101.0, 104.0]
    >>> round(float(zeonta.sharpe_ratio(close, length=3).iloc[-1]), 6)
    10.254762

    References
    ----------
    Sharpe, W. F. (1994). "The Sharpe Ratio". The Journal of Portfolio
    Management 21(1), 49-58. https://web.stanford.edu/~wfsharpe/art/sr/sr.htm
    """
    length = validate_length(length, minimum=2)
    benchmark = validate_multiplier(risk_free, "risk_free", minimum=-math.inf)
    factor = validate_multiplier(annualization, "annualization")

    excess = _excess_returns(close, benchmark)
    result = _annualized_ratio(
        rolling_mean(excess, length), rolling_std(excess, length, ddof=1), factor
    )
    suffix = param_suffix(("risk_free", benchmark, 0.0), ("annualization", factor, 252.0))
    return wrap_series(result, common_index(close), f"SHARPE_{length}{suffix}")


@indicator(
    category="statistics",
    summary="Sharpe's ratio with only the downside counted as risk.",
    outputs=("SORTINO",),
    reference="https://ta-lib.org/functions/sortino.html",
)
def sortino_ratio(
    close: ArrayLike,
    length: int = 20,
    mar: Number = 0.0,
    annualization: Number = 252.0,
) -> pd.Series:
    """Rolling Sortino Ratio (Sortino & Price, 1994).

    ``SORTINO = sqrt(annualization) * mean(d) / sqrt(mean(min(d, 0)^2))`` over
    the last ``length`` values of ``d = Close / Close[1] - 1 - mar``.
    :func:`sharpe_ratio` penalises a sharp gain as much as a sharp loss; this
    counts only returns below the minimum acceptable return as risk.

    Parameters
    ----------
    close:
        Prices or an equity curve.
    length:
        Number of returns in the window. Must be >= 2.
    mar:
        Minimum acceptable return **per bar**, as a fraction.
    annualization:
        Bars per year. ``1`` gives the raw per-bar ratio.

    Returns
    -------
    pandas.Series
        Named ``SORTINO_{length}``; the first ``length`` bars are ``NaN``.
        Non-default ``mar`` and ``annualization`` are appended.

    Notes
    -----
    The downside deviation divides by the full window ``n``, as Sortino and
    Price define it. Dividing by the number of losing bars instead — a common
    shortcut — gives a smaller, incomparable ratio.

    ``NaN`` when no return in the window falls below ``mar``, which is common
    on short windows in a rising market: there is no downside to divide by.
    (TA-Lib reports ``+inf`` there.)

    Examples
    --------
    >>> import zeonta
    >>> close = [100.0, 102.0, 101.0, 104.0]
    >>> round(float(zeonta.sortino_ratio(close, length=3).iloc[-1]), 6)
    37.299444

    References
    ----------
    Sortino, F. A., Price, L. N. (1994). "Performance Measurement in a
    Downside Risk Framework". The Journal of Investing 3(3), 59-64.

    https://ta-lib.org/functions/sortino.html
    """
    length = validate_length(length, minimum=2)
    benchmark = validate_multiplier(mar, "mar", minimum=-math.inf)
    factor = validate_multiplier(annualization, "annualization")

    excess = _excess_returns(close, benchmark)
    downside = np.sqrt(rolling_mean(np.minimum(excess, 0.0) ** 2, length))
    result = _annualized_ratio(rolling_mean(excess, length), downside, factor)
    suffix = param_suffix(("mar", benchmark, 0.0), ("annualization", factor, 252.0))
    return wrap_series(result, common_index(close), f"SORTINO_{length}{suffix}")


@indicator(
    category="statistics",
    summary="The deepest peak-to-trough fall inside each rolling window, in percent.",
    outputs=("MAXDD",),
    reference="https://arxiv.org/abs/1404.7493",
)
def max_drawdown(close: ArrayLike, length: int = 14) -> pd.Series:
    """Rolling Maximum Drawdown.

    ``MAXDD = 100 * max((peak[k] - Close[k]) / peak[k])`` over the window's
    bars ``k``, where ``peak[k]`` is the highest close from the window's first
    bar up to ``k``.

    Parameters
    ----------
    close:
        Prices or an equity curve.
    length:
        Rolling window, in bars. Must be >= 2. Set it to the length of the
        series to get, on the last bar, the whole-history maximum drawdown.

    Returns
    -------
    pandas.Series
        Named ``MAXDD_{length}``, a **positive** percentage from 0 to 100,
        like :func:`cdar` and :func:`~zeonta.ulcer_index`. A non-positive
        price is treated as missing.

    Notes
    -----
    The peak restarts with every window, so a fall from a high that has
    already left the window does not count. :func:`drawdown` answers the
    other question — how far below the all-time high price is now — and is
    signed negative.

    Examples
    --------
    >>> import zeonta
    >>> zeonta.max_drawdown([100.0, 120.0, 90.0, 95.0], length=3).tolist()
    [nan, nan, 25.0, 25.0]

    References
    ----------
    Goldberg, L. R., Mahmoud, O. (2016). "Drawdown: From Practice to Theory
    and Back Again". https://arxiv.org/abs/1404.7493
    """
    length = validate_length(length, minimum=2)
    values = _positive_or_nan(as_array(close, "close"))

    result = np.full(values.shape[0], np.nan, dtype="float64")
    if values.shape[0] >= length:
        windows = sliding_window_view(values, length)
        peaks = np.maximum.accumulate(windows, axis=1)
        result[length - 1 :] = 100.0 * ((peaks - windows) / peaks).max(axis=1)
    return wrap_series(result, common_index(close), f"MAXDD_{length}")


def _rolling_order_statistics(values: np.ndarray, length: int, *ranks: int) -> np.ndarray:
    """Mean of the given 0-based *ranks* of each sorted window, ``NaN`` on a gap."""
    result = np.full(values.shape[0], np.nan, dtype="float64")
    if values.shape[0] >= length:
        windows = sliding_window_view(values, length)
        chosen = np.partition(windows, sorted(set(ranks)), axis=1)[:, list(ranks)].mean(axis=1)
        result[length - 1 :] = np.where(np.isfinite(windows).all(axis=1), chosen, np.nan)
    return result


@indicator(
    category="statistics",
    summary="The middle value of the last n bars — an average that ignores outliers.",
    outputs=("MEDIAN",),
    reference="https://numpy.org/doc/stable/reference/generated/numpy.median.html",
)
def median(close: ArrayLike, length: int = 30) -> pd.Series:
    """Rolling median.

    The middle of the window's sorted values, or the mean of the two middle
    ones when ``length`` is even. One bad tick, however large, moves it by at
    most one rank, where it would drag an :func:`~zeonta.sma` along.

    Parameters
    ----------
    close:
        Any series.
    length:
        Rolling window, in bars.

    Returns
    -------
    pandas.Series
        Named ``MEDIAN_{length}``; the first ``length - 1`` bars are ``NaN``.

    Examples
    --------
    >>> import zeonta
    >>> zeonta.median([3.0, 1.0, 100.0, 2.0], length=3).tolist()
    [nan, nan, 3.0, 2.0]

    References
    ----------
    https://numpy.org/doc/stable/reference/generated/numpy.median.html
    """
    length = validate_length(length)
    values = as_array(close, "close")
    result = _rolling_order_statistics(values, length, (length - 1) // 2, length // 2)
    return wrap_series(result, common_index(close), f"MEDIAN_{length}")


@indicator(
    category="statistics",
    summary="The value below which a chosen share of the last n bars falls (nearest rank).",
    outputs=("PERCENTILE",),
    reference="https://en.wikipedia.org/wiki/Percentile",
)
def percentile(close: ArrayLike, length: int = 100, q: Number = 50.0) -> pd.Series:
    """Rolling percentile, nearest-rank method.

    Sorts the window and returns the value at rank ``ceil(q / 100 * length)``
    (at least 1). Useful as an adaptive threshold: "the level this indicator
    exceeded only 10% of the time lately" is ``percentile(series, 100, 90)``.

    Parameters
    ----------
    close:
        Any series.
    length:
        Rolling window, in bars.
    q:
        The percentile, ``0 <= q <= 100``. ``0`` is the window's minimum and
        ``100`` its maximum.

    Returns
    -------
    pandas.Series
        Named ``PERCENTILE_{length}_{q}``; the first ``length - 1`` bars are
        ``NaN``.

    Notes
    -----
    Nearest rank always returns a value that really occurred. NumPy, pandas
    and Excel interpolate between two neighbours by default, so their figures
    differ slightly — and at ``q=50`` with an even ``length`` this returns the
    lower of the two middle values, where :func:`median` averages them.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.percentile([15.0, 20.0, 35.0, 40.0, 50.0], length=5, q=30).iloc[-1])
    20.0

    References
    ----------
    https://en.wikipedia.org/wiki/Percentile
    """
    length = validate_length(length)
    level = validate_multiplier(q, "q", minimum=-math.inf)
    if not 0.0 <= level <= 100.0:
        raise ValueError(f"'q' must satisfy 0 <= q <= 100, got {level}")
    values = as_array(close, "close")
    rank = max(1, math.ceil(level * length / 100.0))
    result = _rolling_order_statistics(values, length, rank - 1)
    return wrap_series(result, common_index(close), f"PERCENTILE_{length}_{level}")


def _rolling_percent_rank(values: np.ndarray, length: int) -> np.ndarray:
    """``100 * (count of the previous length values < the current one) / length``.

    The current value is compared against the *length* values before it, not
    including itself, and only a strictly smaller value counts — TA-Lib's
    ``CRSI`` and Connors' own definition. ``NaN`` wherever the current value
    or any of the previous *length* values is missing, so the first result
    lands on bar ``length`` at the earliest. Shared with
    :func:`zeonta.connors_rsi`.
    """
    size = values.shape[0]
    result = np.full(size, np.nan, dtype="float64")
    if size <= length:
        return result
    current = values[length:]
    valid = np.isfinite(current)
    count = np.zeros(current.shape[0], dtype="float64")
    # One vectorised pass per lag keeps memory at O(n) rather than the
    # O(n * length) a materialised sliding window would need.
    for lag in range(1, length + 1):
        previous = values[length - lag : size - lag]
        valid &= np.isfinite(previous)
        count += previous < current
    result[length:] = np.where(valid, 100.0 * count / length, np.nan)
    return result


@indicator(
    category="statistics",
    summary="The share of the previous n bars that sat below the current one, 0-100.",
    outputs=("PERCENTRANK",),
    reference="https://ta-lib.org/functions/percentrank.html",
)
def percent_rank(close: ArrayLike, length: int = 100) -> pd.Series:
    """Rolling percent rank.

    ``PERCENTRANK = 100 * (number of the previous length values strictly
    below the current one) / length``. Turns any series — price, ATR, volume,
    another indicator — into "how unusual is this reading lately" on one
    common scale. The inverse question to :func:`percentile`.

    Parameters
    ----------
    close:
        Any series.
    length:
        How many previous bars to rank against.

    Returns
    -------
    pandas.Series
        Named ``PERCENTRANK_{length}``, 0 (a new low or a tie with it) to 100
        (above everything in the window). The first ``length`` bars are
        ``NaN``.

    Notes
    -----
    The current bar is not part of its own comparison set and ties do not
    count, the definition :func:`~zeonta.connors_rsi` uses. Versions that
    include the current bar, or count ties, read slightly higher.

    Examples
    --------
    >>> import zeonta
    >>> float(zeonta.percent_rank([1.0, 2.0, 3.0, 4.0, 2.5], length=4).iloc[-1])
    50.0

    References
    ----------
    https://ta-lib.org/functions/percentrank.html

    https://www.qmatix.com/ConnorsRSI-Pullbacks-Guidebook.pdf
    """
    length = validate_length(length)
    values = as_array(close, "close")
    return wrap_series(
        _rolling_percent_rank(values, length), common_index(close), f"PERCENTRANK_{length}"
    )
