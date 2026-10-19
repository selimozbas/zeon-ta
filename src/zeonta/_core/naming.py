"""Output column naming shared by every indicator."""

from __future__ import annotations

__all__ = ["param_suffix"]


def param_suffix(*params: tuple[str, object, object]) -> str:
    """``_{name}={value}`` for each ``(name, value, default)`` whose value differs from its default.

    For parameters that change an indicator's values but aren't part of its
    original column name: a default call keeps its historical name unchanged,
    while a non-default call gets a distinct one, so concatenating the two
    never silently produces duplicate columns. The ``=`` keeps names whose
    parameter ends in a digit unambiguous (``sma1=2`` rather than ``sma12``).
    """
    return "".join(f"_{name}={value}" for name, value, default in params if value != default)
