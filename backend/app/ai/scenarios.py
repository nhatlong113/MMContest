"""SG — scenario generation and the discrete-distribution helpers shared by D1/D2/T1/T3/T4.

SYSTEM_DESIGN.md §7.5 (SG), §7.10 (``Quantile_α`` = inverted CDF on integer samples, half-up rounding).

* Every random stream is keyed by business keys through :func:`app.domain.core.rng_for` (blake2b),
  never Python's salted ``hash()``, so the same keys give the same scenarios in every process (INV-12).
* :func:`sample_from_quantiles` draws ``u ~ U(0,1)`` and interpolates the quantile function linearly
  through (0.1→P10), (0.5→P50), (0.75→P75), (0.9→P90), with the lower tail from
  (0 → max(0, P10 − (P50 − P10))) and the upper tail to (1 → P90 + (P90 − P50)); values are rounded
  half up and clipped at 0. Items are sampled from independent streams (a stated limitation).
* Fallback forecasts (moving average, cold start) only give a mean; their quantiles come from
  ``NegBin(mean, dispersion = 5)``. D2 uses ``Poisson(ν)``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

import numpy as np
from numpy.typing import NDArray

from app.ai.types import Quantiles
from app.domain.core import rng_for

S_DEFAULT = 200  # number of scenarios (§0.3)
QUANTILE_LEVELS: tuple[float, float, float, float] = (0.1, 0.5, 0.75, 0.9)
NEGBIN_DISPERSION = 5.0  # §7.5: dispersion of the NegBin used by the fallback methods

# Names of the scenario streams (the third blake2b key, §7.5 / §10.3).
STREAM_WALK_IN = "walk_in"
STREAM_SAME_DAY = "preorder_same_day"
STREAM_GOLDEN_HOUR = "gh"

IntArray = NDArray[np.int64]
FloatArray = NDArray[np.float64]

# Float noise guard for α·n in the inverted CDF (0.9 × 200 must be 180, not 180.00000000000003).
_ALPHA_DECIMALS = 9


# ----------------------------------------------------------------------------- quantiles on samples
def quantile_inverted_cdf(samples: Sequence[int] | IntArray, alpha: float) -> int:
    """``Quantile_α`` (§7.10): the smallest sample value x with ``#{s ≤ x} / n ≥ α``.

    ``alpha`` must lie in (0, 1]; the result is always one of the (integer) samples.
    """
    if not 0.0 < alpha <= 1.0:
        raise ValueError(f"alpha must be in (0, 1], got {alpha}")
    arr = np.asarray(samples)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError("samples must be a non-empty 1-D sequence")
    if not np.issubdtype(arr.dtype, np.integer):
        raise TypeError("samples must be integers")
    n = int(arr.size)
    rank = max(1, math.ceil(round(alpha * n, _ALPHA_DECIMALS)))  # 1-based rank in the sorted sample
    return int(np.partition(arr, rank - 1)[rank - 1])


def round_half_up_array(x: FloatArray) -> IntArray:
    """Vectorised half-up rounding (0.5 → 1), §7.10."""
    return np.floor(np.asarray(x, dtype=np.float64) + 0.5).astype(np.int64)


def validate_quantiles(q: Quantiles) -> None:
    if not 0 <= q.p10 <= q.p50 <= q.p75 <= q.p90:
        raise ValueError(f"quantiles must satisfy 0 <= p10 <= p50 <= p75 <= p90, got {q}")


def monotone_quantiles(raw: Sequence[float]) -> Quantiles:
    """§7.5 post-processing: sort (P10 ≤ P50 ≤ P75 ≤ P90), clip below at 0, round half up."""
    if len(raw) != len(QUANTILE_LEVELS):
        raise ValueError(f"expected {len(QUANTILE_LEVELS)} raw quantiles, got {len(raw)}")
    values: list[int] = []
    for v in sorted(float(x) for x in raw):
        if math.isnan(v):
            raise ValueError("raw quantile is NaN")
        values.append(math.floor(max(0.0, v) + 0.5))
    return Quantiles(p10=values[0], p50=values[1], p75=values[2], p90=values[3])


# ----------------------------------------------------------------------------- random streams
def uniform_stream(keys: tuple[object, ...], s: int = S_DEFAULT) -> FloatArray:
    """``s`` draws of U(0,1) from the stream keyed by ``keys`` (e.g. (session_seed, item_id, name))."""
    if s < 1:
        raise ValueError("number of scenarios must be >= 1")
    if not keys:
        raise ValueError("a scenario stream needs at least one key")
    return rng_for(*keys).random(s)


def quantile_function(q: Quantiles, u: FloatArray) -> FloatArray:
    """Piecewise-linear quantile function of §7.5 evaluated at ``u`` (before rounding)."""
    validate_quantiles(q)
    lower = max(0, q.p10 - (q.p50 - q.p10))
    upper = q.p90 + (q.p90 - q.p50)
    xp = np.array([0.0, *QUANTILE_LEVELS, 1.0])
    fp = np.array([lower, q.p10, q.p50, q.p75, q.p90, upper], dtype=np.float64)
    return np.interp(u, xp, fp)


def sample_from_quantiles(q: Quantiles, keys: tuple[object, ...], s: int = S_DEFAULT) -> IntArray:
    """SG: ``s`` integer scenarios of a demand described by its quantiles (§7.5)."""
    u = uniform_stream(keys, s)
    return np.maximum(round_half_up_array(quantile_function(q, u)), 0)


# ----------------------------------------------------------------------------- discrete distributions
def _poisson_logpmf(mean: float) -> Callable[[int], float]:
    log_mean = math.log(mean)

    def logpmf(k: int) -> float:
        return k * log_mean - mean - math.lgamma(k + 1)

    return logpmf


def _negbin_logpmf(mean: float, dispersion: float) -> Callable[[int], float]:
    # NegBin(r, p) with r = dispersion, p = r / (r + mean): E = mean, Var = mean + mean² / r.
    r = dispersion
    log_p = math.log(r / (r + mean))
    log_q = math.log(mean / (r + mean))
    const = r * log_p - math.lgamma(r)

    def logpmf(k: int) -> float:
        return const + math.lgamma(k + r) - math.lgamma(k + 1) + k * log_q

    return logpmf


def _cdf_table(logpmf: Callable[[int], float], target: float, k_max: int) -> FloatArray:
    """Cumulative probabilities P(X ≤ k), k = 0…K, stopping at the first K with cdf ≥ target
    (or at ``k_max``, where the remaining mass is negligible)."""
    cdf: list[float] = []
    total = 0.0
    for k in range(k_max + 1):
        total += math.exp(logpmf(k))
        cdf.append(total)
        if total >= target:
            break
    return np.asarray(cdf, dtype=np.float64)


def _check_mean(mean: float) -> None:
    if not math.isfinite(mean) or mean < 0:
        raise ValueError(f"mean must be a finite number >= 0, got {mean}")


def _k_max(mean: float, variance: float) -> int:
    return int(mean + 60.0 * math.sqrt(variance) + 100)


def poisson_inverse_cdf(u: FloatArray, mean: float) -> IntArray:
    """``F⁻¹_Poisson(u; mean)`` = smallest integer k with ``P(X ≤ k) ≥ u`` (vectorised)."""
    _check_mean(mean)
    u_arr = np.asarray(u, dtype=np.float64)
    if mean == 0.0:
        return np.zeros(u_arr.shape, dtype=np.int64)
    target = float(u_arr.max()) if u_arr.size else 0.0
    cdf = _cdf_table(_poisson_logpmf(mean), target, _k_max(mean, mean))
    idx = np.searchsorted(cdf, u_arr, side="left")
    return np.minimum(idx, cdf.size - 1).astype(np.int64)


def negbin_inverse_cdf(u: FloatArray, mean: float, dispersion: float = NEGBIN_DISPERSION) -> IntArray:
    """``F⁻¹_NegBin(u; mean, dispersion)`` (vectorised, inverted CDF)."""
    _check_mean(mean)
    if not dispersion > 0:
        raise ValueError("dispersion must be > 0")
    u_arr = np.asarray(u, dtype=np.float64)
    if mean == 0.0:
        return np.zeros(u_arr.shape, dtype=np.int64)
    target = float(u_arr.max()) if u_arr.size else 0.0
    cdf = _cdf_table(_negbin_logpmf(mean, dispersion), target, _k_max(mean, mean + mean * mean / dispersion))
    idx = np.searchsorted(cdf, u_arr, side="left")
    return np.minimum(idx, cdf.size - 1).astype(np.int64)


def _quantiles_from(values: IntArray) -> Quantiles:
    p10, p50, p75, p90 = (int(v) for v in values)
    return Quantiles(p10=p10, p50=p50, p75=p75, p90=p90)


def poisson_quantiles(mean: float) -> Quantiles:
    """Quantiles 0.1/0.5/0.75/0.9 of ``Poisson(mean)`` (D2). ``mean = 0`` → all zeros."""
    return _quantiles_from(poisson_inverse_cdf(np.array(QUANTILE_LEVELS), mean))


def negbin_quantiles(mean: float, dispersion: float = NEGBIN_DISPERSION) -> Quantiles:
    """Quantiles 0.1/0.5/0.75/0.9 of ``NegBin(mean, dispersion)`` (fallback methods of D1).

    ``mean = 0`` → all quantiles are 0 (§7.5).
    """
    return _quantiles_from(negbin_inverse_cdf(np.array(QUANTILE_LEVELS), mean, dispersion))


def poisson_samples(mean: float, keys: tuple[object, ...], s: int = S_DEFAULT) -> IntArray:
    """``s`` scenarios of ``Poisson(mean)`` by inverse-CDF sampling from the keyed stream (D2 → Dᵢˢ)."""
    return poisson_inverse_cdf(uniform_stream(keys, s), mean)
