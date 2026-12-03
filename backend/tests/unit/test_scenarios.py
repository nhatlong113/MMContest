"""SG and the shared discrete helpers (SYSTEM_DESIGN.md §7.5, §7.10)."""

from __future__ import annotations

import numpy as np
import pytest

from app.ai.scenarios import (
    QUANTILE_LEVELS,
    S_DEFAULT,
    monotone_quantiles,
    negbin_quantiles,
    poisson_inverse_cdf,
    poisson_quantiles,
    poisson_samples,
    quantile_function,
    quantile_inverted_cdf,
    sample_from_quantiles,
)
from app.ai.types import Quantiles
from app.domain.core import rng_for

Q = Quantiles(p10=10, p50=20, p75=26, p90=34)


# ----------------------------------------------------------------------------- §7.10 Quantile_α
def test_7_10_quantile_inverted_cdf_definition() -> None:
    samples = list(range(1, 11))  # 1..10
    assert quantile_inverted_cdf(samples, 0.5) == 5  # #{x ≤ 5}/10 = 0.5 ≥ 0.5
    assert quantile_inverted_cdf(samples, 0.51) == 6
    assert quantile_inverted_cdf(samples, 0.1) == 1
    assert quantile_inverted_cdf(samples, 1.0) == 10
    assert quantile_inverted_cdf([7, 7, 7, 2], 0.25) == 2
    assert isinstance(quantile_inverted_cdf(np.array([3, 1, 2]), 0.75), int)


def test_7_10_quantile_inverted_cdf_has_no_float_noise_at_s200() -> None:
    samples = np.arange(200, dtype=np.int64)
    # 0.9 × 200 is 180.00000000000003 in floating point; the rank must still be 180 → value 179
    assert quantile_inverted_cdf(samples, 0.9) == 179
    assert quantile_inverted_cdf(samples, 0.75) == 149
    assert quantile_inverted_cdf(samples, 0.5) == 99


def test_7_10_quantile_inverted_cdf_matches_numpy() -> None:
    g = np.random.default_rng(7)
    for _ in range(50):
        x = g.integers(0, 60, size=int(g.integers(1, 300)))
        for alpha in (0.1, 0.5, 0.75, 0.9, 1.0):
            assert quantile_inverted_cdf(x, alpha) == int(np.quantile(x, alpha, method="inverted_cdf"))


@pytest.mark.parametrize("alpha", [0.0, -0.1, 1.01])
def test_7_10_quantile_rejects_alpha_outside_unit_interval(alpha: float) -> None:
    with pytest.raises(ValueError):
        quantile_inverted_cdf([1, 2, 3], alpha)


def test_7_10_quantile_rejects_empty_or_float_samples() -> None:
    with pytest.raises(ValueError):
        quantile_inverted_cdf([], 0.5)
    with pytest.raises(TypeError):
        quantile_inverted_cdf(np.array([1.5, 2.0]), 0.5)  # type: ignore[arg-type]


# ----------------------------------------------------------------------------- §7.5 post-processing
def test_d1_monotone_postprocessing_sorts_clips_and_rounds_half_up() -> None:
    assert monotone_quantiles([5.5, -1.0, 3.49, 10.5]) == Quantiles(0, 3, 6, 11)
    assert monotone_quantiles([0.5, 0.5, 0.5, 0.5]) == Quantiles(1, 1, 1, 1)
    with pytest.raises(ValueError):
        monotone_quantiles([1.0, 2.0, 3.0])
    with pytest.raises(ValueError):
        monotone_quantiles([1.0, float("nan"), 3.0, 4.0])


# ----------------------------------------------------------------------------- SG
def test_sg_quantile_function_passes_through_the_points_and_tails() -> None:
    u = np.array([0.0, 0.1, 0.5, 0.75, 0.9, 1.0])
    lower = max(0, Q.p10 - (Q.p50 - Q.p10))  # 0
    upper = Q.p90 + (Q.p90 - Q.p50)  # 48
    assert quantile_function(Q, u).tolist() == [lower, 10, 20, 26, 34, upper]
    # linear between knots
    assert quantile_function(Q, np.array([0.3]))[0] == pytest.approx(15.0)
    # lower tail clipped at 0 only through max(0, ·)
    q = Quantiles(30, 32, 40, 50)
    assert quantile_function(q, np.array([0.0]))[0] == 28.0


def test_sg_samples_follow_the_blake2b_keyed_stream() -> None:
    keys = (20261210, "I0101", "walk_in")
    got = sample_from_quantiles(Q, keys)
    u = rng_for(*keys).random(S_DEFAULT)
    expected = np.floor(quantile_function(Q, u) + 0.5).astype(np.int64)
    assert got.dtype == np.int64
    assert got.shape == (S_DEFAULT,)
    assert np.array_equal(got, expected)


def test_inv12_sg_is_deterministic_and_streams_are_independent_per_item_and_quantity() -> None:
    a1 = sample_from_quantiles(Q, (1, "I0101", "walk_in"))
    a2 = sample_from_quantiles(Q, (1, "I0101", "walk_in"))
    b = sample_from_quantiles(Q, (1, "I0102", "walk_in"))
    c = sample_from_quantiles(Q, (1, "I0101", "preorder_same_day"))
    d = sample_from_quantiles(Q, (2, "I0101", "walk_in"))
    assert np.array_equal(a1, a2)
    assert not np.array_equal(a1, b)
    assert not np.array_equal(a1, c)
    assert not np.array_equal(a1, d)
    # drawing another item first does not shift this item's stream
    _ = sample_from_quantiles(Q, (1, "I0999", "walk_in"), 1000)
    assert np.array_equal(sample_from_quantiles(Q, (1, "I0101", "walk_in")), a1)


def test_sg_samples_are_nonnegative_integers_inside_the_tails() -> None:
    x = sample_from_quantiles(Q, (5, "X", "walk_in"), 5000)
    assert x.min() >= 0
    assert x.max() <= Q.p90 + (Q.p90 - Q.p50)
    for alpha, target in zip(QUANTILE_LEVELS, (Q.p10, Q.p50, Q.p75, Q.p90), strict=True):
        assert abs(quantile_inverted_cdf(x, alpha) - target) <= 1


def test_sg_degenerate_and_invalid_quantiles() -> None:
    assert sample_from_quantiles(Quantiles(0, 0, 0, 0), (1, "I", "walk_in")).tolist() == [0] * S_DEFAULT
    assert set(sample_from_quantiles(Quantiles(4, 4, 4, 4), (1, "I", "walk_in")).tolist()) == {4}
    with pytest.raises(ValueError):
        sample_from_quantiles(Quantiles(5, 4, 6, 7), (1, "I", "walk_in"))
    with pytest.raises(ValueError):
        sample_from_quantiles(Q, (1, "I", "walk_in"), 0)


# ----------------------------------------------------------------------------- NegBin / Poisson
def test_d1_fallback_negbin_quantiles_match_scipy() -> None:
    stats = pytest.importorskip("scipy.stats")
    for mean in (0.3, 1.0, 4.2, 17.0, 39.71, 120.0):
        r = 5.0
        expected = [int(stats.nbinom.ppf(a, r, r / (r + mean))) for a in QUANTILE_LEVELS]
        q = negbin_quantiles(mean)
        assert [q.p10, q.p50, q.p75, q.p90] == expected, mean


def test_d1_fallback_zero_mean_gives_zero_quantiles() -> None:
    assert negbin_quantiles(0.0) == Quantiles(0, 0, 0, 0)
    assert poisson_quantiles(0.0) == Quantiles(0, 0, 0, 0)
    with pytest.raises(ValueError):
        negbin_quantiles(-1.0)


def test_d2_poisson_quantiles_match_scipy() -> None:
    stats = pytest.importorskip("scipy.stats")
    for nu in (0.2, 1.0, 1.4285714285714286, 2.75, 9.0, 800.0):
        expected = [int(stats.poisson.ppf(a, nu)) for a in QUANTILE_LEVELS]
        q = poisson_quantiles(nu)
        assert [q.p10, q.p50, q.p75, q.p90] == expected, nu


def test_d2_poisson_samples_are_inverse_cdf_of_the_keyed_stream() -> None:
    keys = (20261210, "I0101", "preorder_same_day")
    x = poisson_samples(1.7, keys)
    assert x.shape == (S_DEFAULT,)
    assert np.array_equal(x, poisson_inverse_cdf(rng_for(*keys).random(S_DEFAULT), 1.7))
    assert np.array_equal(x, poisson_samples(1.7, keys))
    big = poisson_samples(3.0, (1, "I", "sd"), 20000)
    assert abs(float(big.mean()) - 3.0) < 0.1
    assert poisson_samples(0.0, keys).tolist() == [0] * S_DEFAULT
