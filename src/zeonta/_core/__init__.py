"""Internal building blocks. Not part of the public API — contents may change."""

from .naming import param_suffix
from .registry import OHLCV_FIELDS, IndicatorSpec, get_spec, indicator, iter_specs
from .rolling import (
    LinregResult,
    rolling_linreg,
    rolling_max,
    rolling_mean,
    rolling_mean_abs_dev,
    rolling_min,
    rolling_std,
    rolling_sum,
    rolling_wma,
)
from .smoothing import ema_values, first_full_window, super_smoother_values, wilder_values
from .types import ArrayLike, Number
from .validation import (
    as_array,
    common_index,
    require_aligned_index,
    require_non_negative,
    require_same_length,
    resolve_role,
    validate_choice,
    validate_fast_slow,
    validate_length,
    validate_multiplier,
    validate_wavelet,
    wrap_frame,
    wrap_series,
)

__all__ = [
    "OHLCV_FIELDS",
    "ArrayLike",
    "IndicatorSpec",
    "LinregResult",
    "Number",
    "as_array",
    "common_index",
    "ema_values",
    "first_full_window",
    "get_spec",
    "indicator",
    "iter_specs",
    "param_suffix",
    "require_aligned_index",
    "require_non_negative",
    "require_same_length",
    "resolve_role",
    "rolling_linreg",
    "rolling_max",
    "rolling_mean",
    "rolling_mean_abs_dev",
    "rolling_min",
    "rolling_std",
    "rolling_sum",
    "rolling_wma",
    "super_smoother_values",
    "validate_choice",
    "validate_fast_slow",
    "validate_length",
    "validate_multiplier",
    "validate_wavelet",
    "wilder_values",
    "wrap_frame",
    "wrap_series",
]
