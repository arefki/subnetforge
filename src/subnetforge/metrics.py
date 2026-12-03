"""Metrics: distribution and concentration measures over epoch results."""

from __future__ import annotations


def gini(values: list[float]) -> float:
    """Gini coefficient (0 = perfectly equal, 1 = maximally unequal)."""
    vals = sorted(v for v in values if v > 0)
    n = len(vals)
    if n == 0:
        return 0.0
    total = sum(vals)
    if total <= 0:
        return 0.0
    weighted = sum((i + 1) * v for i, v in enumerate(vals))
    return (2.0 * weighted) / (n * total) - (n + 1.0) / n


def top_share(values: list[float], k: int = 1) -> float:
    """Share of the total held by the top-k entries."""
    total = sum(values)
    if total <= 0:
        return 0.0
    return sum(sorted(values, reverse=True)[:k]) / total


def herfindahl(values: list[float]) -> float:
    """Herfindahl-Hirschman index of concentration (0..1)."""
    total = sum(values)
    if total <= 0:
        return 0.0
    return sum((v / total) ** 2 for v in values)


def pearson(xs: list[float], ys: list[float]) -> float:
    """Pearson correlation (-1..1); 0.0 when undefined."""
    n = len(xs)
    if n < 2 or len(ys) != n:
        return 0.0
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    den = (sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)) ** 0.5
    return num / den if den > 0 else 0.0
