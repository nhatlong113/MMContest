"""Shared helpers of the optimisation modules (T2a/T2, T3, T4, T5, T6).

* CP-SAT is always run with ``num_workers = 1``, ``random_seed = seed`` and a **deterministic** time
  limit so that the same input gives the same answer (SYSTEM_DESIGN §7.6, INV-12).
* A 30 s **wall-clock** watchdog only exists to trigger the documented fallbacks
  (``solver_status = TIMEOUT_WALL``, §16.1); a run stopped by it never returns solver output.
* Money and expectations are rounded half up (§7.10); real scores are compared on 6 decimals.
"""

from __future__ import annotations

import math
import time
from collections.abc import Sequence
from dataclasses import dataclass
from importlib.metadata import version

from ortools.sat.python import cp_model

from app.ai.types import RunMeta

WALL_TIME_S = 30.0  # §16.1 wall-clock watchdog
TIMEOUT_WALL = "TIMEOUT_WALL"

# max_deterministic_time per solve (§7.6 / §16.1)
DET_T2A = 2.0
DET_T2_PASS1 = 10.0
DET_T2_PASS2 = 5.0
DET_T3_PASS1 = 5.0
DET_T3_PASS2 = 5.0
DET_T5 = 3.0

CPSAT_VERSION = f"cp-sat-{version('ortools')}"
EXHAUSTIVE_VERSION = "exhaustive-1"

_INT32_MAX = 2**31 - 1
SCORE_SCALE = 1_000_000  # 6 decimals


class Deadline:
    """Wall-clock budget shared by all solves of one module run."""

    def __init__(self, seconds: float) -> None:
        self._end = time.monotonic() + seconds

    def remaining(self) -> float:
        return self._end - time.monotonic()


@dataclass(frozen=True)
class SolveOutcome:
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | MODEL_INVALID | TIMEOUT_WALL
    solver: cp_model.CpSolver | None

    @property
    def has_solution(self) -> bool:
        return self.solver is not None and self.status in ("OPTIMAL", "FEASIBLE")

    def value(self, expr: cp_model.LinearExprT) -> int:
        assert self.solver is not None
        return int(self.solver.value(expr))


def solve_model(
    model: cp_model.CpModel,
    *,
    seed: int,
    det_time: float,
    deadline: Deadline,
    linearization_level: int | None = None,
) -> SolveOutcome:
    """Solve deterministically; report ``TIMEOUT_WALL`` (and no solver) when the watchdog fired.
    ``linearization_level = 2`` adds LP cuts: needed by the all-units tier / delivery-fee big-M
    model of T2, whose plain LP relaxation is too weak to close the gap single-threaded."""
    remaining = deadline.remaining()
    if remaining <= 0:
        return SolveOutcome(TIMEOUT_WALL, None)
    solver = cp_model.CpSolver()
    params = solver.parameters
    params.num_workers = 1
    params.random_seed = seed % _INT32_MAX  # proto field is int32
    params.max_deterministic_time = det_time
    params.max_time_in_seconds = remaining
    if linearization_level is not None:
        params.linearization_level = linearization_level
    status = solver.solve(model)
    name = solver.status_name(status)
    if name != "OPTIMAL" and deadline.remaining() <= 0:
        # stopped by the wall clock: the result depends on machine load -> never used (INV-12)
        return SolveOutcome(TIMEOUT_WALL, None)
    return SolveOutcome(name, solver)


def quantile_inverted_cdf(values: Sequence[int], alpha: float) -> int:
    """§7.10: smallest x such that the share of samples <= x is >= alpha."""
    if not values:
        raise ValueError("empty sample")
    ordered = sorted(values)
    idx = max(0, math.ceil(alpha * len(ordered) - 1e-9) - 1)
    return int(ordered[min(idx, len(ordered) - 1)])


def round_half_up_frac(num: int, den: int) -> int:
    """Exact half-up rounding of num/den for integers (den > 0), negatives included."""
    if den <= 0:
        raise ValueError("den must be > 0")
    return (2 * num + den) // (2 * den)


def micro(score: float) -> int:
    """Score as an integer number of millionths (comparison on 6 decimals, §7.10)."""
    return round(score * SCORE_SCALE)


def fmt_vnd(amount: int) -> str:
    """Vietnamese money format used in template explanations (BR-21): 235000 -> '235.000đ'."""
    sign = "-" if amount < 0 else ""
    return f"{sign}{abs(amount):,}".replace(",", ".") + "đ"


def elapsed_ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def make_meta(
    module: str,
    start: float,
    *,
    status: str = "ok",
    model_version: str = CPSAT_VERSION,
    fallback_used: bool = False,
    solver_status: str | None = None,
    notes: Sequence[str] = (),
) -> RunMeta:
    return RunMeta(
        module=module,
        model_version=model_version,
        status=status,
        latency_ms=elapsed_ms(start),
        fallback_used=fallback_used,
        solver_status=solver_status,
        notes=tuple(notes),
    )
