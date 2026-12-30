"""Trend systems: SuperTrend, ADX/DMI, Ichimoku, Donchian, Parabolic SAR and Aroon.

Parabolic SAR and Aroon additionally cite the external source their formula
was verified against; see each one's own ``References`` section.

SuperTrend, ADX and Parabolic SAR are the only genuinely sequential indicators
in the library: their bands ratchet in one direction and depend on the
previous bar's state, so they cannot be expressed as a pure window reduction.
All three keep a single readable pass over the data rather than an obscure
vectorised trick.
"""

from __future__ import annotations

import warnings
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from pandas.tseries.offsets import BaseOffset

from ._core import (
    ArrayLike,
    Number,
    as_array,
    common_index,
    indicator,
    param_suffix,
    require_aligned_index,
    require_same_length,
    rolling_linreg,
    rolling_max,
    rolling_mean,
    rolling_min,
    rolling_sum,
    validate_length,
    validate_multiplier,
    wilder_values,
    wrap_frame,
    wrap_series,
)
from .volatility import _true_range_values

__all__ = [
    "adx",
    "adxr",
    "alligator",
    "aroon",
    "chande_kroll_stop",
    "chandelier_exit",
    "choppiness_index",
    "donchian",
    "gator",
    "ichimoku",
    "linreg",
    "parabolic_sar",
    "qstick",
    "supertrend",
    "vertical_horizontal_filter",
    "vortex",
]


#: Price sources `supertrend()` can center its bands on, beyond the default
#: ``hl2``. Kept private/local since only `supertrend()` uses this today —
#: promote to `_core` if a second indicator needs the same choice later.
_SUPERTREND_SOURCES = ("hl2", "hlc3", "hlcc4", "ohlc4")


def _supertrend_price_source(
    source: str,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    open_: np.ndarray | None,
) -> np.ndarray:
    """The midpoint `supertrend()`'s bands are built around, per *source*."""
    if source == "hl2":
        source_price = (high + low) / 2.0
    elif source == "hlc3":
        source_price = (high + low + close) / 3.0
    elif source == "hlcc4":
        source_price = (high + low + 2.0 * close) / 4.0
    elif source == "ohlc4":
        if open_ is None:
            raise ValueError("'open' is required when source='ohlc4'")
        source_price = (open_ + high + low + close) / 4.0
    else:  # pragma: no cover - defensive; supertrend() already validates source
        raise ValueError(f"'source' must be one of {_SUPERTREND_SOURCES}, got {source!r}")
    result: np.ndarray = source_price
    return result


def _supertrend_kernel(
    basic_upper: np.ndarray, basic_lower: np.ndarray, close: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Ratchet the basic bands into SuperTrend's ``(line, direction)`` arrays.

    Pure array-in/array-out: all validation, price-source selection and ATR
    work happens in :func:`supertrend`. A bar is *valid* when its basic
    upper/lower band and its close are all finite; the first valid bar seeds
    the system (direction ``+1``, line on the lower band) and every invalid
    bar is skipped entirely — left ``NaN``, with every piece of state frozen —
    so the next valid bar continues exactly as if the gap bar had never
    appeared, rather than ratcheting against (or flipping on) a NaN
    comparison that silently reads ``False``.
    """
    line = np.full(close.shape[0], np.nan, dtype="float64")
    direction = np.full(close.shape[0], np.nan, dtype="float64")
    valid = np.flatnonzero(np.isfinite(basic_upper) & np.isfinite(basic_lower) & np.isfinite(close))
    if valid.size == 0:
        return line, direction

    # State is carried in scalars rather than read back from bar i-1, so a gap
    # bar between two valid bars can never poison it — the same pattern
    # _psar_kernel() uses for the same reason.
    start = valid[0]
    upper = basic_upper[start]
    lower = basic_lower[start]
    trend = 1.0
    prior_close = close[start]
    direction[start] = trend
    line[start] = lower

    for i in valid[1:]:
        # The upper band ratchets down; it may only widen once price closes above it.
        if basic_upper[i] < upper or prior_close > upper:
            upper = basic_upper[i]
        # The lower band ratchets up; it may only widen once price closes below it.
        if basic_lower[i] > lower or prior_close < lower:
            lower = basic_lower[i]

        if trend > 0:
            trend = -1.0 if close[i] < lower else 1.0
        else:
            trend = 1.0 if close[i] > upper else -1.0

        direction[i] = trend
        line[i] = lower if trend > 0 else upper
        prior_close = close[i]

    return line, direction


@indicator(
    category="trend",
    summary="ATR-based trailing line that flips between support and resistance.",
    lesson="supertrend",
    outputs=("SUPERT", "SUPERTd", "SUPERTl", "SUPERTs"),
)
def supertrend(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 10,
    multiplier: Number = 3.0,
    source: str = "hl2",
    open: ArrayLike | None = None,
) -> pd.DataFrame:
    """SuperTrend.

    Starting from a midpoint price (``hl2 = (High + Low) / 2`` by default):

    * ``Basic Upper = source + multiplier * ATR(length)``
    * ``Basic Lower = source - multiplier * ATR(length)``

    The final upper band may only move **down** while price stays below it, and
    the final lower band may only move **up** while price stays above it. This
    one-way ratchet is what keeps the line from reacting to every small pullback.
    A flip happens when the close crosses to the opposite band.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        ATR period. Shorter reacts faster and flips more often.
    multiplier:
        ATR multiplier. Lower hugs price and flips frequently; higher gives the
        trend more room.
    source:
        Which midpoint price the bands are centered on:
        ``"hl2"`` (``(H+L)/2``, the default), ``"hlc3"`` (typical price,
        ``(H+L+C)/3``), ``"hlcc4"`` (weighted close, ``(H+L+2C)/4`` — close
        counted twice), or ``"ohlc4"`` (``(O+H+L+C)/4``, needs *open*).
    open:
        Opening prices. Only required when ``source="ohlc4"``.

    Returns
    -------
    pandas.DataFrame
        ``SUPERT_{length}_{multiplier}`` — the plotted line;
        ``SUPERTd_...`` — direction, ``1.0`` uptrend / ``-1.0`` downtrend;
        ``SUPERTl_...`` / ``SUPERTs_...`` — the line masked to long-only and
        short-only bars, which is what you plot in two colours. A non-default
        ``source`` is appended to every column name (``SUPERT_10_3.0_hlc3``);
        the default ``hl2`` keeps the original, unsuffixed names so every
        existing call site's output is unaffected by this parameter's addition.

    Notes
    -----
    SuperTrend is not a leading indicator and carries no opinion about trend
    strength — it flips identically on a powerful move and a feeble one. In a
    range it will flip repeatedly. Pairing it with :func:`adx` is the usual fix.

    A bar with a missing ``high``, ``low`` or ``close`` (``NaN``) produces a
    ``NaN`` line/direction and leaves every band/state untouched, so the next
    valid bar continues exactly as if the gap bar had never appeared — the
    same convention :func:`parabolic_sar` uses.

    Examples
    --------
    >>> import zeonta
    >>> out = zeonta.supertrend([2] * 30, [1] * 30, [1.5] * 30)
    >>> float(out['SUPERTd_10_3.0'].iloc[-1])
    1.0
    >>> out2 = zeonta.supertrend([2] * 30, [1] * 30, [1.5] * 30, source="hlc3")
    >>> float(out2['SUPERTd_10_3.0_hlc3'].iloc[-1])
    1.0
    """
    length = validate_length(length)
    factor = validate_multiplier(multiplier)
    if source not in _SUPERTREND_SOURCES:
        raise ValueError(f"'source' must be one of {_SUPERTREND_SOURCES}, got {source!r}")

    if open is not None:
        require_aligned_index(high=high, low=low, close=close, open=open)
    else:
        require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    open_values = as_array(open, "open") if open is not None else None
    if open_values is not None:
        require_same_length(high=high_values, low=low_values, close=close_values, open=open_values)
    else:
        require_same_length(high=high_values, low=low_values, close=close_values)

    ranges = wilder_values(_true_range_values(high_values, low_values, close_values), length)
    midpoint = _supertrend_price_source(source, high_values, low_values, close_values, open_values)
    line, direction = _supertrend_kernel(
        midpoint + factor * ranges, midpoint - factor * ranges, close_values
    )
    long_line = np.where(direction > 0, line, np.nan)
    short_line = np.where(direction < 0, line, np.nan)
    columns = (line, direction, long_line, short_line)

    suffix = f"{length}_{factor}" if source == "hl2" else f"{length}_{factor}_{source}"
    order = [f"SUPERT_{suffix}", f"SUPERTd_{suffix}", f"SUPERTl_{suffix}", f"SUPERTs_{suffix}"]
    return wrap_frame(
        dict(zip(order, columns, strict=True)),
        common_index(open, high, low, close),
        order=order,
        roles={
            "trend": order[0],
            "direction": order[1],
            "long": order[2],
            "short": order[3],
        },
    )


@indicator(
    category="trend",
    summary="Wilder's directional movement system: trend strength (ADX) and direction (DI).",
    lesson="adx-dmi",
    outputs=("ADX", "DMP", "DMN"),
)
def adx(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 14,
) -> pd.DataFrame:
    """Average Directional Index with the +DI / -DI pair.

    ``+DM`` is the up-move when it exceeds the down-move and is positive, else 0;
    ``-DM`` is the mirror. Both are Wilder-smoothed and normalised by ATR::

        +DI = 100 * WilderSmooth(+DM, n) / ATR(n)
        -DI = 100 * WilderSmooth(-DM, n) / ATR(n)
        DX  = 100 * |+DI - -DI| / (+DI + -DI)
        ADX = WilderSmooth(DX, n)

    ADX measures trend **strength only** — it rises in strong downtrends just as
    it does in strong uptrends. Direction comes from which DI line is on top.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Wilder smoothing period.

    Returns
    -------
    pandas.DataFrame
        Columns ``ADX_{length}``, ``DMP_{length}`` (+DI) and ``DMN_{length}`` (-DI).
        Because ADX smooths an already-smoothed series it needs roughly
        ``2 * length`` bars before it produces a value.

    Examples
    --------
    >>> import zeonta
    >>> prices = [float(i) for i in range(1, 60)]
    >>> out = zeonta.adx(prices, [p - 1 for p in prices], prices)
    >>> bool(out['ADX_14'].iloc[-1] > 90)
    True
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    size = require_same_length(high=high_values, low=low_values, close=close_values)

    up_move = np.diff(high_values, prepend=np.nan)
    down_move = -np.diff(low_values, prepend=np.nan)

    plus_dm = np.where((up_move > down_move) & (up_move > 0.0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0.0), down_move, 0.0)
    # A NaN high/low makes up_move/down_move NaN too (np.diff propagates it to
    # both the bar it's on and the bar after), which a bare comparison quietly
    # reads as False — silently recording "definitely zero directional
    # movement" for a bar that's actually just unknown. Restoring the NaN
    # here, before Wilder-smoothing, lets wilder_values' own gap-hold
    # behaviour freeze state for that bar instead of corrupting it.
    gap = ~(np.isfinite(up_move) & np.isfinite(down_move))
    plus_dm = np.where(gap, np.nan, plus_dm)
    minus_dm = np.where(gap, np.nan, minus_dm)
    plus_dm[0] = np.nan
    minus_dm[0] = np.nan

    ranges = wilder_values(_true_range_values(high_values, low_values, close_values), length)
    smoothed_plus = wilder_values(plus_dm, length)
    smoothed_minus = wilder_values(minus_dm, length)

    with np.errstate(divide="ignore", invalid="ignore"):
        plus_di = 100.0 * smoothed_plus / ranges
        minus_di = 100.0 * smoothed_minus / ranges
    # A flat market (zero true range) has no directional movement to
    # normalise; defined as exactly 0, not an undefined 0/0 ratio. Applied
    # before computing `total`/`dx` below so a flat market's DX-zero fix
    # (which depends on `total` actually being 0.0, not NaN) can fire.
    flat = np.isfinite(ranges) & (ranges == 0.0)
    plus_di = np.where(flat, 0.0, plus_di)
    minus_di = np.where(flat, 0.0, minus_di)

    with np.errstate(divide="ignore", invalid="ignore"):
        total = plus_di + minus_di
        dx = 100.0 * np.abs(plus_di - minus_di) / total
    # Both DI lines at exactly zero gives no directional movement at all;
    # DX is zero, not NaN.
    dx = np.where(np.isfinite(total) & (total == 0.0), 0.0, dx)

    adx_values = np.full(size, np.nan, dtype="float64")
    adx_values[1:] = wilder_values(dx[1:], length)

    order = [f"ADX_{length}", f"DMP_{length}", f"DMN_{length}"]
    return wrap_frame(
        dict(zip(order, (adx_values, plus_di, minus_di), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"adx": order[0], "plus_di": order[1], "minus_di": order[2]},
    )


@indicator(
    category="trend",
    summary="Five-line Japanese system giving trend, momentum and support in one view.",
    lesson="ichimoku",
    outputs=("ITS", "IKS", "ISA", "ISB", "ICS"),
    returns_frame=True,
)
def ichimoku(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    tenkan: int = 9,
    kijun: int = 26,
    senkou: int = 52,
    displacement: int = 26,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Ichimoku Kinko Hyo.

    ``Tenkan-sen = (HighestHigh(9) + LowestLow(9)) / 2``;
    ``Kijun-sen = (HighestHigh(26) + LowestLow(26)) / 2``;
    ``Senkou Span A = (Tenkan + Kijun) / 2`` plotted 26 bars **ahead**;
    ``Senkou Span B = (HighestHigh(52) + LowestLow(52)) / 2`` plotted 26 bars ahead;
    ``Chikou Span = Close`` plotted 26 bars **behind**.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    tenkan, kijun, senkou:
        Conversion, base and leading-span-B look-backs.
    displacement:
        How far the cloud is projected forward and Chikou is pushed back.

    Returns
    -------
    (pandas.DataFrame, pandas.DataFrame)
        The first frame is aligned to the input bars and holds
        ``ITS_{tenkan}``, ``IKS_{kijun}``, ``ISA_{tenkan}_{kijun}``,
        ``ISB_{senkou}`` and ``ICS_{displacement}``.

        The second frame is the part of the cloud that lands **beyond the last
        bar** — ``displacement`` rows of ``ISA``/``ISB`` that have no price to sit
        next to yet. It is returned separately rather than silently discarded,
        because that forward cloud is precisely what traders read for future
        support and resistance. When the input carries a ``DatetimeIndex`` with
        a regular frequency, this frame's index continues as real future dates
        (so it concatenates directly onto a date-indexed chart); otherwise it
        falls back to a plain integer continuation of the input's length.

    Warning
    -------
    ``ICS`` (Chikou) is look-ahead information. Row ``t`` holds
    ``close[t + displacement]`` — a price that has not printed yet at bar
    ``t`` — so it must never be used as a signal at bar ``t`` in a backtest,
    even though it sits in the same frame as the causal ``ITS``/``IKS``/
    ``ISA``/``ISB`` columns. Its last ``displacement`` rows are ``NaN`` for
    the same reason. To compare today's close with the price ``displacement``
    bars ago (the usual Chikou reading) without peeking, compare ``close``
    with ``close.shift(displacement)`` instead.

    Examples
    --------
    >>> import zeonta
    >>> prices = [float(i) for i in range(1, 120)]
    >>> visible, forward = zeonta.ichimoku(prices, [p - 1 for p in prices], prices)
    >>> len(forward)
    26
    """
    tenkan = validate_length(tenkan, "tenkan")
    kijun = validate_length(kijun, "kijun")
    senkou = validate_length(senkou, "senkou")
    displacement = validate_length(displacement, "displacement")

    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    size = require_same_length(high=high_values, low=low_values, close=close_values)

    def midpoint(window: int) -> np.ndarray:
        combined = rolling_max(high_values, window) + rolling_min(low_values, window)
        return np.asarray(combined / 2.0, dtype="float64")

    conversion = midpoint(tenkan)
    base = midpoint(kijun)
    span_a = (conversion + base) / 2.0
    span_b = midpoint(senkou)

    def shift_forward(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Split a forward-shifted series into its on-chart and beyond-chart parts.

        Places every value at its actual target position (``j + displacement``
        for the value computed at bar ``j``) on an extended timeline first,
        then slices that into the on-chart part (positions ``0 .. size - 1``)
        and the beyond-chart part (positions ``size .. size + displacement - 1``,
        always exactly ``displacement`` rows). This keeps the beyond-chart part
        the documented, fixed length and correctly leaves it all-NaN — rather
        than mislabelling the *first* ``size`` values as if they belonged there
        — when ``displacement`` exceeds ``size`` and no computed value has
        reached position ``size`` yet at all.
        """
        extended = np.full(size + displacement, np.nan, dtype="float64")
        extended[displacement : displacement + size] = values
        return extended[:size], extended[size:]

    span_a_visible, span_a_forward = shift_forward(span_a)
    span_b_visible, span_b_forward = shift_forward(span_b)

    lagging = np.full(size, np.nan, dtype="float64")
    if size > displacement:
        lagging[:-displacement] = close_values[displacement:]

    index = common_index(high, low, close)
    names = (
        f"ITS_{tenkan}",
        f"IKS_{kijun}",
        f"ISA_{tenkan}_{kijun}",
        f"ISB_{senkou}",
        f"ICS_{displacement}",
    )
    visible_frame = wrap_frame(
        dict(zip(names, (conversion, base, span_a_visible, span_b_visible, lagging), strict=True)),
        index,
        order=list(names),
        roles={
            "conversion": names[0],
            "base": names[1],
            "span_a": names[2],
            "span_b": names[3],
            "lagging": names[4],
        },
    )

    forward_frame = pd.DataFrame(
        {names[2]: span_a_forward, names[3]: span_b_forward},
        index=_forward_index(index, size, span_a_forward.shape[0]),
    )
    return visible_frame, forward_frame


def _forward_index(index: pd.Index | None, size: int, count: int) -> pd.Index:
    """Continue *index* for ``count`` more steps.

    Used for the part of the cloud that projects beyond the last input bar.
    ``size`` is the number of input bars, independent of whether an index was
    given at all — a plain RangeIndex fallback must still start at ``size``,
    not at 0.

    A ``DatetimeIndex`` with a regular frequency continues as real future
    dates, so the forward cloud can be concatenated onto a date-indexed chart
    directly. Anything else (no index, an irregular index, or one too short
    for :func:`pandas.infer_freq` — which *raises* rather than returning
    ``None`` below three dates) falls back to a plain integer continuation.
    """
    if isinstance(index, pd.DatetimeIndex) and size >= 2:
        freq: BaseOffset | str | None = index.freq
        if freq is None:
            try:
                with warnings.catch_warnings():
                    # pandas 3.1 warns that this will return an offset instead
                    # of a string; both are accepted by everything below.
                    warnings.filterwarnings(
                        "ignore", message=".*infer_freq", category=DeprecationWarning
                    )
                    freq = pd.infer_freq(index)
            except ValueError:
                freq = None
        if freq is not None:
            start = index[-1] + pd.tseries.frequencies.to_offset(freq)
            return pd.date_range(start=start, periods=count, freq=freq)
    return pd.RangeIndex(size, size + count)


@indicator(
    category="trend",
    summary="Highest high and lowest low over n bars — the classic breakout channel.",
    lesson="donchian-channels",
    outputs=("DCL", "DCM", "DCU"),
)
def donchian(high: ArrayLike, low: ArrayLike, length: int = 20) -> pd.DataFrame:
    """Donchian Channels.

    ``Upper = HighestHigh(n)``; ``Lower = LowestLow(n)``;
    ``Middle = (Upper + Lower) / 2``.

    Note the channel *includes* the current bar, so price touching the upper
    channel is the same statement as "this bar made the highest high of the last
    n bars". Compare against the previous bar's channel if you want a breakout
    that excludes the breaking bar itself.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    length:
        Look-back window.

    Returns
    -------
    pandas.DataFrame
        Columns ``DCL_{length}``, ``DCM_{length}``, ``DCU_{length}``.

    Examples
    --------
    >>> import zeonta
    >>> zeonta.donchian([3, 4, 5], [1, 2, 3], length=2).iloc[-1].tolist()
    [2.0, 3.5, 5.0]
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    require_same_length(high=high_values, low=low_values)

    upper = rolling_max(high_values, length)
    lower = rolling_min(low_values, length)
    middle = (upper + lower) / 2.0

    order = [f"DCL_{length}", f"DCM_{length}", f"DCU_{length}"]
    return wrap_frame(
        dict(zip(order, (lower, middle, upper), strict=True)),
        common_index(high, low),
        order=order,
        roles={"lower": order[0], "middle": order[1], "upper": order[2]},
    )


@dataclass(slots=True)
class _PsarState:
    """Everything Parabolic SAR carries from one valid bar to the next.

    ``prior_high``/``prior_low`` are the last two *valid* bars' highs/lows,
    oldest first — kept as their own rolling pair rather than indexing
    ``i-1``/``i-2`` directly, so a gap bar (whose high/low is NaN) is simply
    never a candidate for the boundary clamp.
    """

    trend_up: bool
    sar: float
    extreme: float
    af: float
    prior_high: tuple[float, float]
    prior_low: tuple[float, float]
    af0: float
    step: float
    af_max: float

    def advance(self, high: float, low: float) -> None:
        """Move the state forward by one valid bar with this *high*/*low*.

        On a reversal the new SAR starts from the old extreme point but is
        clamped to the far side of both the previous valid bar's and this
        bar's own range — ``max(EP, prior high, high)`` on a flip to short,
        ``min(EP, prior low, low)`` on a flip to long. Without that clamp an
        outside bar (one that breaks the SAR *and* prints a new extreme) would
        leave the fresh stop inside the very bar that triggered it.
        """
        if self.trend_up:
            candidate = self.sar + self.af * (self.extreme - self.sar)
            candidate = min(candidate, *self.prior_low)
            if low < candidate:
                self.trend_up = False
                candidate = max(self.extreme, self.prior_high[1], high)
                self.extreme = low
                self.af = self.af0
            elif high > self.extreme:
                self.extreme = high
                self.af = min(self.af + self.step, self.af_max)
        else:
            candidate = self.sar - self.af * (self.sar - self.extreme)
            candidate = max(candidate, *self.prior_high)
            if high > candidate:
                self.trend_up = True
                candidate = min(self.extreme, self.prior_low[1], low)
                self.extreme = high
                self.af = self.af0
            elif low < self.extreme:
                self.extreme = low
                self.af = min(self.af + self.step, self.af_max)

        self.sar = candidate
        self.prior_low = (self.prior_low[1], low)
        self.prior_high = (self.prior_high[1], high)


def _psar_kernel(
    high: np.ndarray, low: np.ndarray, af0: float, step: float, af_max: float
) -> tuple[np.ndarray, np.ndarray]:
    """Run Parabolic SAR over raw arrays, returning ``(sar, direction)``.

    Pure array-in/array-out: parameter validation and index handling happen in
    :func:`parabolic_sar`. A bar is *valid* when both its high and low are
    finite. The system bootstraps from the first two *consecutive* valid bars
    (a gap before that point simply delays the first value, like any other
    warm-up); after that, an invalid bar is left ``NaN`` and skipped without
    touching any state, so the next valid bar picks up exactly where the last
    valid one left off rather than computing a silently wrong number from a
    comparison against NaN.
    """
    sar = np.full(high.shape[0], np.nan, dtype="float64")
    direction = np.full(high.shape[0], np.nan, dtype="float64")
    valid = np.isfinite(high) & np.isfinite(low)
    pairs = np.flatnonzero(valid[:-1] & valid[1:])
    if pairs.size == 0:
        return sar, direction

    seed = pairs[0] + 1
    trend_up = bool(high[seed] + low[seed] >= high[seed - 1] + low[seed - 1])
    state = _PsarState(
        trend_up=trend_up,
        sar=low[seed - 1] if trend_up else high[seed - 1],
        extreme=high[seed] if trend_up else low[seed],
        af=af0,
        prior_high=(high[seed - 1], high[seed]),
        prior_low=(low[seed - 1], low[seed]),
        af0=af0,
        step=step,
        af_max=af_max,
    )
    sar[seed] = state.sar
    direction[seed] = 1.0 if trend_up else -1.0

    for i in seed + 1 + np.flatnonzero(valid[seed + 1 :]):
        state.advance(high[i], low[i])
        sar[i] = state.sar
        direction[i] = 1.0 if state.trend_up else -1.0

    return sar, direction


@indicator(
    category="trend",
    summary="Trailing stop-and-reverse dots that accelerate the longer a trend runs.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-overlays/parabolic-sar"
    ),
    outputs=("PSAR", "PSARd", "PSARl", "PSARs"),
)
def parabolic_sar(
    high: ArrayLike,
    low: ArrayLike,
    start: Number = 0.02,
    increment: Number = 0.02,
    max_af: Number = 0.2,
) -> pd.DataFrame:
    """Parabolic SAR (Stop And Reverse).

    In an uptrend: ``SAR = PriorSAR + AF * (EP - PriorSAR)``. In a downtrend
    the sign flips: ``SAR = PriorSAR - AF * (PriorSAR - EP)``. ``EP`` (Extreme
    Point) is the highest high seen since the last reversal in an uptrend, or
    the lowest low in a downtrend. ``AF`` (Acceleration Factor) starts at
    ``start``, grows by ``increment`` every time a new EP is recorded, and is
    capped at ``max_af`` — the longer a trend runs unbroken, the faster SAR
    accelerates toward price. SAR is additionally clamped so it never sits
    above the prior two bars' lows in an uptrend, nor below the prior two
    bars' highs in a downtrend; a reversal fires the moment price crosses the
    (clamped) SAR, at which point SAR jumps to the old EP, AF resets to
    ``start``, and a fresh EP starts tracking the new direction. That
    reversal SAR is itself clamped to the far side of the reversal bar and
    the bar before it — ``max(EP, prior high, high)`` on a flip to short,
    ``min(EP, prior low, low)`` on a flip to long — so an outside bar that
    breaks the SAR *and* prints a new extreme never leaves the new stop
    sitting inside its own range.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    start:
        Initial acceleration factor.
    increment:
        How much the acceleration factor grows each time a new extreme point
        is recorded.
    max_af:
        Acceleration factor ceiling.

    Returns
    -------
    pandas.DataFrame
        ``PSAR_{start}_{increment}_{max_af}`` — the dot; ``PSARd_...`` —
        direction, ``1.0`` uptrend / ``-1.0`` downtrend; ``PSARl_...`` /
        ``PSARs_...`` — the dot masked to long-only and short-only bars,
        ready to plot in two colours (the same convention as
        :func:`supertrend`).

    Raises
    ------
    ValueError
        If ``start`` is greater than ``max_af``. The acceleration factor
        only ever grows from ``start`` toward ``max_af``; starting above the
        ceiling would mean it jumps *down* the moment the first new extreme
        point is recorded, breaking the "grows then holds" behaviour this
        indicator is documented to have.

    Notes
    -----
    There is no "prior SAR" for the very first bar, so bars 0 and 1 are
    ``NaN``; the initial trend direction for bar 1 is bootstrapped by
    comparing bar 1's midpoint (``(high + low) / 2``) against bar 0's, since
    this function takes no ``close`` to compare instead. A bar with a missing
    ``high`` or ``low`` (``NaN``) produces a ``NaN`` dot and leaves the AF,
    extreme point and trend direction untouched, so the next valid bar
    continues exactly as if the gap bar had never appeared.

    The reversal-bar clamp matches TA-Lib's ``SAR`` and pandas-ta's
    ``psar``. Two deliberate differences from TA-Lib remain: TA-Lib reverses
    when price merely *touches* the SAR (``low <= SAR`` / ``high >= SAR``),
    where this implementation requires a strict cross (``<`` / ``>``); and
    TA-Lib seeds the first direction from bar 1's directional movement
    (short when its ``-DM`` is positive, i.e. the down-move beats the
    up-move) rather than the midpoint comparison above. So the first few
    bars, and any bar whose low/high lands exactly on the SAR, can differ
    from TA-Lib; elsewhere the two agree.

    Like :func:`supertrend`, this is a trailing stop with no opinion about
    trend strength, and whipsaws in a range as the acceleration factor keeps
    resetting to ``start``. Unlike SuperTrend it actively accelerates the
    longer a trend runs, which tightens it aggressively into extended moves —
    useful when riding a trend, a liability if it means giving back less room
    than the market's ordinary noise.

    Examples
    --------
    >>> import zeonta
    >>> out = zeonta.parabolic_sar([2] * 30, [1] * 30)
    >>> float(out['PSARd_0.02_0.02_0.2'].iloc[-1])
    1.0

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/parabolic-sar
    """
    af0 = validate_multiplier(start, "start")
    step = validate_multiplier(increment, "increment")
    af_max = validate_multiplier(max_af, "max_af")
    if af0 > af_max:
        raise ValueError(f"'start' must be <= 'max_af', got start={af0}, max_af={af_max}")

    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    require_same_length(high=high_values, low=low_values)

    sar, direction = _psar_kernel(high_values, low_values, af0, step, af_max)
    long_line = np.where(direction > 0, sar, np.nan)
    short_line = np.where(direction < 0, sar, np.nan)

    suffix = f"{af0}_{step}_{af_max}"
    order = [f"PSAR_{suffix}", f"PSARd_{suffix}", f"PSARl_{suffix}", f"PSARs_{suffix}"]
    return wrap_frame(
        dict(zip(order, (sar, direction, long_line, short_line), strict=True)),
        common_index(high, low),
        order=order,
        roles={
            "value": order[0],
            "direction": order[1],
            "long": order[2],
            "short": order[3],
        },
    )


@indicator(
    category="trend",
    summary="How recently price made a new high vs. a new low, as a 0-100 pair.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-indicators/aroon"
    ),
    outputs=("AROONU", "AROOND", "AROONOSC"),
)
def aroon(high: ArrayLike, low: ArrayLike, length: int = 25) -> pd.DataFrame:
    """Aroon and the Aroon Oscillator.

    ``Aroon-Up = ((n - DaysSinceHighestHigh) / n) * 100``;
    ``Aroon-Down = ((n - DaysSinceLowestLow) / n) * 100``, where "days since"
    is measured over a window of the current bar plus the ``n`` bars before
    it, and ties go to the most recent occurrence. ``Aroon Oscillator =
    Aroon-Up - Aroon-Down``. Where :func:`donchian` marks *where* the n-bar
    high and low sit, Aroon marks *how long ago* they happened — a fresh
    high scores Aroon-Up at 100 no matter how far away it is in price terms;
    a high from ``n`` bars ago scores 0 even if price is still right next to
    it.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    length:
        Look-back window, excluding the current bar (``n`` in the formula
        above; the window actually scanned is ``n + 1`` bars wide).

    Returns
    -------
    pandas.DataFrame
        ``AROONU_{length}`` and ``AROOND_{length}``, each 0-100;
        ``AROONOSC_{length}``, their difference, -100 to 100.

    Examples
    --------
    >>> import zeonta
    >>> out = zeonta.aroon([1, 2, 5, 2, 1], [0, 1, 4, 1, 0], length=4)
    >>> out.iloc[-1].tolist()
    [50.0, 100.0, -50.0]

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/aroon
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    size = require_same_length(high=high_values, low=low_values)

    window = length + 1
    up = np.full(size, np.nan, dtype="float64")
    down = np.full(size, np.nan, dtype="float64")

    if size >= window:
        # Reverse each window so index 0 is "today": argmax/argmin then
        # directly gives "bars since the extreme", breaking ties toward the
        # most recent occurrence exactly as the source's worked examples do.
        recent_high = sliding_window_view(high_values, window)[:, ::-1]
        recent_low = sliding_window_view(low_values, window)[:, ::-1]
        days_since_high = np.argmax(recent_high, axis=1)
        days_since_low = np.argmin(recent_low, axis=1)
        window_up = (length - days_since_high) / length * 100.0
        window_down = (length - days_since_low) / length * 100.0
        # argmax/argmin have no real notion of NaN: a NaN in the window
        # compares False against everything, so it is silently treated as
        # the running max/min instead of being excluded, producing a
        # finite-looking "days since" that is not actually meaningful.
        # A window that has not fully cleared a missing high/low is NaN.
        incomplete = np.isnan(recent_high).any(axis=1) | np.isnan(recent_low).any(axis=1)
        up[window - 1 :] = np.where(incomplete, np.nan, window_up)
        down[window - 1 :] = np.where(incomplete, np.nan, window_down)

    order = [f"AROONU_{length}", f"AROOND_{length}", f"AROONOSC_{length}"]
    return wrap_frame(
        dict(zip(order, (up, down, up - down), strict=True)),
        common_index(high, low),
        order=order,
        roles={"up": order[0], "down": order[1], "oscillator": order[2]},
    )


@indicator(
    category="trend",
    summary="ATR-based trailing stop set from the recent n-bar high/low.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-overlays/chandelier-exit"
    ),
    outputs=("CELONG", "CESHORT"),
)
def chandelier_exit(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 22,
    multiplier: Number = 3.0,
) -> pd.DataFrame:
    """Chandelier Exit.

    ``Long = HighestHigh(n) - ATR(n) * multiplier``;
    ``Short = LowestLow(n) + ATR(n) * multiplier``. A stop anchored to
    volatility, the same idea :func:`supertrend` and :func:`parabolic_sar`
    use, but simpler: recomputed fresh from the last ``n`` bars on every bar
    rather than ratcheted forward — unlike those two, a Chandelier Exit line
    *can* move against an open position from one bar to the next.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Look-back window shared by the highest-high/lowest-low and by ATR.
    multiplier:
        ATR multiplier controlling how far the stop sits from the extreme.

    Returns
    -------
    pandas.DataFrame
        ``CELONG_{length}_{multiplier}`` — trailing stop for a long position,
        set below the recent high; ``CESHORT_{length}_{multiplier}`` —
        trailing stop for a short position, set above the recent low. Use
        whichever line matches the position actually held.

    Notes
    -----
    Because it is recomputed from the raw window every bar instead of
    ratcheted like SuperTrend, this stop can retreat: a fresh, lower high
    combined with a wider ATR can pull the long stop *down* even while the
    trend is intact. Some platforms layer an optional one-way ratchet on
    top of this; this implementation follows the plain published formula.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.0, 11.0]
    >>> low = [10.0, 11.0, 9.0]
    >>> close = [11.0, 12.0, 10.0]
    >>> out = zeonta.chandelier_exit(high, low, close, length=2, multiplier=1.0)
    >>> [round(value, 4) for value in out.iloc[-1].tolist()]
    [10.5, 11.5]

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/chandelier-exit
    """
    length = validate_length(length)
    factor = validate_multiplier(multiplier)

    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)

    ranges = wilder_values(_true_range_values(high_values, low_values, close_values), length)
    highest = rolling_max(high_values, length)
    lowest = rolling_min(low_values, length)
    long_exit = highest - factor * ranges
    short_exit = lowest + factor * ranges

    suffix = f"{length}_{factor}"
    order = [f"CELONG_{suffix}", f"CESHORT_{suffix}"]
    return wrap_frame(
        dict(zip(order, (long_exit, short_exit), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"long": order[0], "short": order[1]},
    )


@indicator(
    category="trend",
    summary="Compares how far price moved from the prior bar's opposite extreme, both directions.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-indicators/vortex-indicator"
    ),
    outputs=("VTXP", "VTXM"),
)
def vortex(high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 14) -> pd.DataFrame:
    """Vortex Indicator.

    ``+VM = |High - PriorLow|``; ``-VM = |Low - PriorHigh|``;
    ``+VI = Sum(+VM, n) / Sum(TR, n)``; ``-VI = Sum(-VM, n) / Sum(TR, n)``.
    Each line measures how far the current bar's range stretched away from
    the *opposite* extreme of the prior bar; +VI leads -VI in an uptrend and
    the two cross around trend changes, the same way :func:`adx`'s DI pair
    does, though Vortex uses plain rolling sums instead of Wilder smoothing.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Look-back window for both sums.

    Returns
    -------
    pandas.DataFrame
        ``VTXP_{length}`` (+VI) and ``VTXM_{length}`` (-VI). Both typically
        range roughly 0.5 to 1.5; there is no fixed upper bound.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.0, 11.0, 14.0]
    >>> low = [10.0, 11.0, 9.0, 12.0]
    >>> close = [11.0, 12.0, 10.0, 13.0]
    >>> out = zeonta.vortex(high, low, close, length=3)
    >>> [round(value, 4) for value in out.iloc[-1].tolist()]
    [0.8889, 0.6667]

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/vortex-indicator
    """
    length = validate_length(length)
    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    size = require_same_length(high=high_values, low=low_values, close=close_values)

    prior_low = np.concatenate(([np.nan], low_values[:-1]))
    prior_high = np.concatenate(([np.nan], high_values[:-1]))
    plus_vm = np.abs(high_values - prior_low)
    minus_vm = np.abs(low_values - prior_high)
    true_range = _true_range_values(high_values, low_values, close_values)

    # +VM/-VM have no value at bar 0 (no prior bar); TR's own bar-0
    # convention falls back to a plain High-Low instead of NaN. Summing all
    # three from bar 1 onward keeps every window built from the same bars.
    sum_plus = np.full(size, np.nan, dtype="float64")
    sum_minus = np.full(size, np.nan, dtype="float64")
    sum_tr = np.full(size, np.nan, dtype="float64")
    sum_plus[1:] = rolling_sum(plus_vm[1:], length)
    sum_minus[1:] = rolling_sum(minus_vm[1:], length)
    sum_tr[1:] = rolling_sum(true_range[1:], length)

    with np.errstate(divide="ignore", invalid="ignore"):
        plus_vi = sum_plus / sum_tr
        minus_vi = sum_minus / sum_tr
    plus_vi = np.where(np.isfinite(sum_tr) & (sum_tr == 0.0), 0.0, plus_vi)
    minus_vi = np.where(np.isfinite(sum_tr) & (sum_tr == 0.0), 0.0, minus_vi)

    order = [f"VTXP_{length}", f"VTXM_{length}"]
    return wrap_frame(
        dict(zip(order, (plus_vi, minus_vi), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"plus": order[0], "minus": order[1]},
    )


@indicator(
    category="trend",
    summary="Linear regression fit over the window: its slope and its endpoint (forecast) value.",
    reference=(
        "https://chartschool.stockcharts.com/table-of-contents/"
        "technical-indicators-and-overlays/technical-overlays/linear-regression-forecast"
    ),
    outputs=("LRSlope", "LRForecast"),
)
def linreg(close: ArrayLike, length: int = 14) -> pd.DataFrame:
    """Linear Regression Slope and Forecast.

    Fits an ordinary-least-squares line to the last ``n`` closes and reports
    two of its properties: the slope (rise over run — StockCharts' own
    "Slope" indicator) and the endpoint (the fitted line's value at the
    most recent bar — "Linear Regression Forecast", since that same fitted
    line, read one bar further, is the naive forecast). Both come from the
    same regression fit this library already uses inside
    :func:`~zeonta.trend_channel` and :func:`~zeonta.squeeze`.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Regression window. StockCharts documents Slope and Linear
        Regression Forecast as separate indicators with different defaults
        (20 and 14 respectively); this shares one parameter for both,
        following the convention most platforms with a combined
        ``LINEARREG`` indicator family use (one shared period for slope,
        intercept and forecast alike), defaulting to 14.

    Returns
    -------
    pandas.DataFrame
        ``LRSlope_{length}`` — price change per bar; ``LRForecast_{length}``
        — the fitted line's value at the current bar.

    Notes
    -----
    "Forecast" describes what the line represents (StockCharts' own name for
    it), not a claim about the future: ``LRForecast`` is the fitted value at
    the *current*, already-known bar, not a projection beyond it.

    Examples
    --------
    >>> import zeonta
    >>> out = zeonta.linreg([1.0, 2.0, 3.0, 4.0, 5.0], length=3)
    >>> out.iloc[-1].tolist()
    [1.0, 5.0]

    References
    ----------
    https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/linear-regression-forecast
    """
    length = validate_length(length)
    values = as_array(close, "close")

    fit = rolling_linreg(values, length)

    order = [f"LRSlope_{length}", f"LRForecast_{length}"]
    return wrap_frame(
        dict(zip(order, (fit.slope, fit.endpoint), strict=True)),
        common_index(close),
        order=order,
        roles={"slope": order[0], "forecast": order[1]},
    )


@indicator(
    category="trend",
    summary="How much a window's price range came from many small moves versus one big one.",
    reference="https://www.tradingview.com/support/solutions/43000501980-choppiness-index-chop/",
    outputs=("CHOP",),
)
def choppiness_index(
    high: ArrayLike, low: ArrayLike, close: ArrayLike, length: int = 14
) -> pd.Series:
    """Choppiness Index (E.W. Dreiss).

    ``CHOP = 100 * log10(Sum(TrueRange, n) / (HighestHigh(n) - LowestLow(n))) / log10(n)``.
    The numerator sums every single bar's own True Range; the denominator
    is the range of the *whole* window measured start to end. When price
    zigzags back and forth, the sum of individual bar ranges greatly
    exceeds the net window range (a lot of motion, little net progress) —
    when price trends cleanly in one direction, the two stay close to
    each other (each bar's range adds directly to the net move).

    The value never drops below ``0`` (consecutive True Ranges overlap at
    each prior close, so together they always span at least the window's
    high-low range), and on ordinary data it stays within ``[0, 100]`` —
    but ``100`` is **not** a hard ceiling. The window's *oldest* bar has its
    True Range measured from the close *before* the window, which can sit
    outside ``HighestHigh(n) - LowestLow(n)`` entirely; a large gap into an
    otherwise tight window then pushes ``Sum(TrueRange, n)`` past
    ``n * (HighestHigh - LowestLow)`` and the index above ``100`` (a gap
    down from ``109.5`` into fourteen ``100.0``-``100.5`` bars reads about
    ``131`` at ``length=14``; a gap into a window with *zero* high-low
    range reads ``inf``, while a window flat in every respect is ``NaN``).
    The output is not clipped — that would
    silently change the published formula — so treat readings above ``100``
    as "gap-dominated window" rather than "even choppier than 100".

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Look-back window. Must be >= 2 (``log10(1) = 0`` would divide by
        zero).

    Returns
    -------
    pandas.Series
        Named ``CHOP_{length}``.

    Notes
    -----
    Says nothing about *direction*, only about how choppy the window was
    — the same "measures magnitude, not direction" caveat :func:`atr`
    carries. Dreiss' own commonly cited reading is above ``61.8``
    (consolidation) versus below ``38.2`` (a clean trend) — Fibonacci
    numbers chosen for their familiarity, not derived from the formula
    itself.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.0, 11.0, 14.0]
    >>> low = [10.0, 11.0, 9.0, 12.0]
    >>> close = [11.0, 12.0, 10.0, 13.0]
    >>> float(zeonta.choppiness_index(high, low, close, length=4).iloc[-1])
    56.87517618749675

    References
    ----------
    https://www.tradingview.com/support/solutions/43000501980-choppiness-index-chop/
    """
    length = validate_length(length, minimum=2)
    require_aligned_index(high=high, low=low, close=close)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    close_values = as_array(close, "close")
    require_same_length(high=high_values, low=low_values, close=close_values)

    true_range = _true_range_values(high_values, low_values, close_values)
    sum_tr = rolling_sum(true_range, length)
    window_range = rolling_max(high_values, length) - rolling_min(low_values, length)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = 100.0 * np.log10(sum_tr / window_range) / np.log10(length)

    return wrap_series(result, common_index(high, low, close), f"CHOP_{length}")


@indicator(
    category="trend",
    summary="How much of a window's net move survived versus how much back-and-forth it took.",
    reference="https://www.rdocumentation.org/packages/TTR/versions/0.24.4/topics/VHF",
    outputs=("VHF",),
)
def vertical_horizontal_filter(close: ArrayLike, length: int = 28) -> pd.Series:
    """Vertical Horizontal Filter (Adam White).

    ``VHF = (HighestClose(n) - LowestClose(n)) / Sum(|Close[i] - Close[i-1]|, n)``.
    The numerator ("vertical" movement) is the net distance covered by
    the window's closing range; the denominator ("horizontal" movement)
    is the total distance covered bar by bar getting there. A window that
    trends cleanly has both close to each other (little wasted motion); a
    window that whipsaws back and forth racks up far more bar-by-bar
    distance than its net closing range shows.

    Parameters
    ----------
    close:
        Closing prices.
    length:
        Look-back window. White's own convention uses ``28``.

    Returns
    -------
    pandas.Series
        Named ``VHF_{length}``. ``NaN`` wherever the window's bar-to-bar
        movement summed to exactly ``0`` (a perfectly flat window).

    Notes
    -----
    Reads the *opposite* way from :func:`choppiness_index`: a higher VHF
    means more trend, not more chop, even though both are built from a
    similar "net move versus total movement" comparison.

    Examples
    --------
    >>> import zeonta
    >>> close = [10.0, 11.0, 9.0, 12.0, 13.0]
    >>> float(zeonta.vertical_horizontal_filter(close, length=4).iloc[-1])
    0.5714285714285714

    References
    ----------
    https://www.rdocumentation.org/packages/TTR/versions/0.24.4/topics/VHF
    """
    length = validate_length(length)
    values = as_array(close, "close")

    highest_close = rolling_max(values, length)
    lowest_close = rolling_min(values, length)
    bar_moves = np.abs(np.diff(values, prepend=np.nan))
    total_movement = rolling_sum(bar_moves, length)
    with np.errstate(divide="ignore", invalid="ignore"):
        result = np.where(
            total_movement > 0.0, (highest_close - lowest_close) / total_movement, np.nan
        )

    return wrap_series(result, common_index(close), f"VHF_{length}")


@indicator(
    category="trend",
    summary="ADX averaged with its own value from length-1 bars ago, smoothing its tops/bottoms.",
    outputs=("ADXR",),
    reference="https://www.fmlabs.com/reference/ADXR.htm",
)
def adxr(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 14,
) -> pd.Series:
    """Average Directional Movement Rating (J. Welles Wilder).

    A smoothed extension of :func:`adx`, averaging the current ADX with the
    ADX value from ``length - 1`` bars ago::

        ADXR = (ADX + ADX[length - 1 bars ago]) / 2

    Filters out ADX's own excessive tops and bottoms, at the cost of even
    more lag stacked on top of ADX's already roughly ``2 * length``-bar
    warm-up. The ``length - 1`` lag (rather than the more obvious
    ``length``) matches TA-Lib's own canonical C implementation exactly.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Wilder smoothing period, passed straight through to :func:`adx`
        and reused as the lag for ADXR's own averaging.

    Returns
    -------
    pandas.Series
        Named ``ADXR_{length}``.

    Examples
    --------
    >>> import zeonta
    >>> prices = [float(i) for i in range(1, 80)]
    >>> out = zeonta.adxr(prices, [p - 1 for p in prices], prices, length=14)
    >>> bool(out.iloc[-1] > 90)
    True

    References
    ----------
    https://www.fmlabs.com/reference/ADXR.htm
    """
    length = validate_length(length)
    adx_values = adx(high, low, close, length=length)[f"ADX_{length}"].to_numpy()
    size = adx_values.shape[0]
    lag = length - 1
    lagged = np.full(size, np.nan, dtype="float64")
    if lag == 0:
        lagged = adx_values.copy()
    elif size > lag:
        lagged[lag:] = adx_values[:-lag]
    result = (adx_values + lagged) / 2.0
    return wrap_series(result, common_index(high, low, close), f"ADXR_{length}")


@indicator(
    category="trend",
    summary="SMA of each bar's own Close-minus-Open body, a simple candle-bias gauge.",
    outputs=("QS",),
    reference=(
        "https://corporatefinanceinstitute.com/resources/knowledge/"
        "trading-investing/qstick-indicator/"
    ),
)
def qstick(open: ArrayLike, close: ArrayLike, length: int = 10) -> pd.Series:
    """Qstick (Tushar Chande).

    A moving average of each bar's own body::

        QS = SMA(Close - Open, length)

    Positive means closes have consistently landed above opens over the
    window (bullish body bias); negative the mirror. Distinct from
    :func:`bop`, which normalises the same close-minus-open difference by
    the bar's own high-low range instead of smoothing it directly.

    Parameters
    ----------
    open, close:
        Series of equal length.
    length:
        SMA period. Chande's own default is ``10``.

    Returns
    -------
    pandas.Series
        Named ``QS_{length}``.

    Examples
    --------
    >>> import zeonta
    >>> open_ = [10.0, 11.0, 10.5, 12.0]
    >>> close = [11.0, 10.5, 11.2, 13.5]
    >>> zeonta.qstick(open_, close, length=3).round(4).tolist()
    [nan, nan, 0.4, 0.5667]

    References
    ----------
    https://corporatefinanceinstitute.com/resources/knowledge/trading-investing/qstick-indicator/
    """
    length = validate_length(length)
    require_aligned_index(open=open, close=close)
    open_values = as_array(open, "open")
    close_values = as_array(close, "close")
    require_same_length(open=open_values, close=close_values)

    body = close_values - open_values
    result = rolling_mean(body, length)
    return wrap_series(result, common_index(open, close), f"QS_{length}")


def _displace(values: np.ndarray, bars: int) -> np.ndarray:
    """*values* drawn *bars* to the right: position ``t`` holds ``values[t - bars]``."""
    result = np.full(values.shape[0], np.nan, dtype="float64")
    result[bars:] = values[: max(values.shape[0] - bars, 0)]
    return result


@indicator(
    category="trend",
    summary="Three displaced smoothed averages; spread apart in a trend, tangled in a range.",
    reference=("https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/alligator"),
    outputs=("ALLIGATORj", "ALLIGATORt", "ALLIGATORl"),
)
def alligator(
    high: ArrayLike,
    low: ArrayLike,
    jaw: int = 13,
    teeth: int = 8,
    lips: int = 5,
    jaw_shift: int = 8,
    teeth_shift: int = 5,
    lips_shift: int = 3,
) -> pd.DataFrame:
    """Williams Alligator (Bill Williams, 1995).

    Three :func:`~zeonta.smma` lines of the median price ``(High + Low) / 2``,
    each drawn a few bars into the future: the Jaw (13, shifted 8), the Teeth
    (8, shifted 5) and the Lips (5, shifted 3). Lines tangled together are the
    Alligator asleep — no trend; lines fanned out in order are it feeding.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    jaw, teeth, lips:
        Smoothing length of each line.
    jaw_shift, teeth_shift, lips_shift:
        Bars each line is displaced to the right. ``0`` leaves it in place.

    Returns
    -------
    pandas.DataFrame
        ``ALLIGATORj_{jaw}_{teeth}_{lips}`` (jaw), ``ALLIGATORt_...`` (teeth)
        and ``ALLIGATORl_...`` (lips). A non-default shift is appended to
        every name.

    Notes
    -----
    Values are returned **where the chart draws them**: the jaw on bar ``t``
    is the smoothed average of bar ``t - 8``. That only looks further back,
    never ahead, so each row is safe to compare with that bar's price. The
    part of each line drawn past the last bar is not returned; pass zero
    shifts to get the undisplaced averages, as TA-Lib reports them.

    Examples
    --------
    >>> import zeonta
    >>> high = [11.0, 12.0, 14.0, 13.0, 15.0, 18.0]
    >>> low = [9.0, 10.0, 12.0, 11.0, 13.0, 16.0]
    >>> out = zeonta.alligator(
    ...     high, low, jaw=3, teeth=2, lips=1, jaw_shift=2, teeth_shift=1, lips_shift=0
    ... )
    >>> [round(value, 4) for value in out.iloc[-1].tolist()]
    [11.5556, 12.9375, 17.0]

    References
    ----------
    https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/alligator
    """
    jaw = validate_length(jaw, "jaw")
    teeth = validate_length(teeth, "teeth")
    lips = validate_length(lips, "lips")
    jaw_shift = validate_length(jaw_shift, "jaw_shift", minimum=0)
    teeth_shift = validate_length(teeth_shift, "teeth_shift", minimum=0)
    lips_shift = validate_length(lips_shift, "lips_shift", minimum=0)

    require_aligned_index(high=high, low=low)
    high_values = as_array(high, "high")
    low_values = as_array(low, "low")
    require_same_length(high=high_values, low=low_values)

    median_price = (high_values + low_values) / 2.0
    lines = (
        _displace(wilder_values(median_price, jaw), jaw_shift),
        _displace(wilder_values(median_price, teeth), teeth_shift),
        _displace(wilder_values(median_price, lips), lips_shift),
    )

    suffix = f"{jaw}_{teeth}_{lips}" + param_suffix(
        ("jaw_shift", jaw_shift, 8),
        ("teeth_shift", teeth_shift, 5),
        ("lips_shift", lips_shift, 3),
    )
    order = [f"ALLIGATORj_{suffix}", f"ALLIGATORt_{suffix}", f"ALLIGATORl_{suffix}"]
    return wrap_frame(
        dict(zip(order, lines, strict=True)),
        common_index(high, low),
        order=order,
        roles={"jaw": order[0], "teeth": order[1], "lips": order[2]},
    )


@indicator(
    category="trend",
    summary="How far apart the Alligator's lines are, as a two-sided histogram.",
    reference="https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/go",
    outputs=("GATORu", "GATORl"),
)
def gator(
    high: ArrayLike,
    low: ArrayLike,
    jaw: int = 13,
    teeth: int = 8,
    lips: int = 5,
    jaw_shift: int = 8,
    teeth_shift: int = 5,
    lips_shift: int = 3,
) -> pd.DataFrame:
    """Gator Oscillator (Bill Williams).

    ``Upper = |Jaw - Teeth|`` and ``Lower = -|Teeth - Lips|``, taken between
    the :func:`alligator` lines as they are drawn. Both bars growing means
    the lines are separating; both shrinking means they are closing up.

    Parameters
    ----------
    high, low:
        Price series of equal length.
    jaw, teeth, lips, jaw_shift, teeth_shift, lips_shift:
        Passed to :func:`alligator`.

    Returns
    -------
    pandas.DataFrame
        ``GATORu_{jaw}_{teeth}_{lips}`` (>= 0) and ``GATORl_...`` (<= 0), in
        price units. A non-default shift is appended to both names.

    Notes
    -----
    Because it compares displaced lines, each bar reflects the averages of
    several bars earlier: the default upper bar compares the jaw of 8 bars
    ago with the teeth of 5 bars ago. TA-Lib reports the same numbers before
    displacement, so its output leads this one by ``teeth_shift`` bars (upper)
    and ``lips_shift`` bars (lower).

    Examples
    --------
    >>> import zeonta
    >>> high = [11.0, 12.0, 14.0, 13.0, 15.0, 18.0]
    >>> low = [9.0, 10.0, 12.0, 11.0, 13.0, 16.0]
    >>> out = zeonta.gator(
    ...     high, low, jaw=3, teeth=2, lips=1, jaw_shift=2, teeth_shift=1, lips_shift=0
    ... )
    >>> [round(value, 4) for value in out.iloc[-1].tolist()]
    [1.3819, -4.0625]

    References
    ----------
    https://www.metatrader5.com/en/terminal/help/indicators/bw_indicators/go
    """
    lines = alligator(high, low, jaw, teeth, lips, jaw_shift, teeth_shift, lips_shift)
    jaw_line, teeth_line, lips_line = lines.to_numpy().T
    upper = np.abs(jaw_line - teeth_line)
    lower = -np.abs(teeth_line - lips_line)

    suffix = str(lines.columns[0]).removeprefix("ALLIGATORj_")
    order = [f"GATORu_{suffix}", f"GATORl_{suffix}"]
    return wrap_frame(
        dict(zip(order, (upper, lower), strict=True)),
        common_index(high, low),
        order=order,
        roles={"upper": order[0], "lower": order[1]},
    )


@indicator(
    category="trend",
    summary="ATR stops off the recent high and low, held at their extreme over a second window.",
    reference="https://www.tradingview.com/support/solutions/43000589105-chande-kroll-stop/",
    outputs=("CKSPH", "CKSPL"),
)
def chande_kroll_stop(
    high: ArrayLike,
    low: ArrayLike,
    close: ArrayLike,
    length: int = 10,
    multiplier: Number = 1.0,
    stop_length: int = 9,
) -> pd.DataFrame:
    """Chande Kroll Stop (Tushar Chande & Stanley Kroll, 1994).

    ::

        FirstHighStop = HH(High, length) - multiplier * ATR(length)
        FirstLowStop  = LL(Low, length)  + multiplier * ATR(length)
        HighStop = HH(FirstHighStop, stop_length)
        LowStop  = LL(FirstLowStop, stop_length)

    The first stage is :func:`chandelier_exit`; the second keeps each stop at
    its most protective recent level instead of letting it retreat at once.

    Parameters
    ----------
    high, low, close:
        Price series of equal length.
    length:
        Window of the extremes and of the ATR.
    multiplier:
        ATR multiplier.
    stop_length:
        Window over which each first-stage stop takes its extreme.

    Returns
    -------
    pandas.DataFrame
        ``CKSPH_{length}_{multiplier}_{stop_length}`` — the stop built down
        from the highs; ``CKSPL_...`` — the stop built up from the lows.

    Notes
    -----
    The columns are named for how each line is built, because platforms
    disagree on which position it protects: TradingView labels the high-based
    line the *short* stop and the low-based line the *long* stop, while the
    same high-based construction in :func:`chandelier_exit` is a long exit.

    The defaults (10, 1, 9) are the ones charting platforms ship; the book's
    own settings are usually reported as a multiplier of 3 and a second
    window of 20.

    Examples
    --------
    >>> import zeonta
    >>> high = [12.0, 13.0, 11.0, 14.0]
    >>> low = [10.0, 11.0, 9.0, 12.0]
    >>> close = [11.0, 12.0, 10.0, 13.0]
    >>> out = zeonta.chande_kroll_stop(high, low, close, length=2, multiplier=1.0, stop_length=2)
    >>> [round(value, 4) for value in out.iloc[-1].tolist()]
    [10.75, 11.5]

    References
    ----------
    https://www.tradingview.com/support/solutions/43000589105-chande-kroll-stop/

    https://indie-script.github.io/indicators/trend/built-in/Chande%20Kroll%20Stop/
    """
    stop_length = validate_length(stop_length, "stop_length")
    first = chandelier_exit(high, low, close, length=length, multiplier=multiplier)
    high_stop = rolling_max(first.iloc[:, 0].to_numpy(), stop_length)
    low_stop = rolling_min(first.iloc[:, 1].to_numpy(), stop_length)

    suffix = f"{length}_{float(multiplier)}_{stop_length}"
    order = [f"CKSPH_{suffix}", f"CKSPL_{suffix}"]
    return wrap_frame(
        dict(zip(order, (high_stop, low_stop), strict=True)),
        common_index(high, low, close),
        order=order,
        roles={"high_stop": order[0], "low_stop": order[1]},
    )
