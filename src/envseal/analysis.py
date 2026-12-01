"""Compare paired observations without putting values or fingerprints in reports."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from random import Random

from . import __version__
from .config import Case
from .runner import Observation, RunError, run_once

DIFFERENCE = "difference_detected"
NO_DIFFERENCE = "no_difference_detected"
INCONCLUSIVE = "inconclusive"
INCOMPLETE = "incomplete"


@dataclass
class Evidence:
    name: str
    source: str
    status: str
    matched_pairs: int
    mismatched_pairs: int
    first_mismatches: list[int]
    distinct_a: int
    distinct_b: int
    missing_a: int
    missing_b: int
    top_a: dict[str, int]
    top_b: dict[str, int]
    total_variation: float
    p_value: float | None = None
    adjusted_p_value: float | None = None
    permutation_method: str | None = None
    permutation_draws: int | None = None


def _permutation(
    differences: list[tuple[int, int]], categories: int, observed: int, draws: int, rng: Random
) -> tuple[float, str, int]:
    """Count label swaps giving a statistic at least as large as observed."""
    exact = len(differences) <= 12
    if observed == 0:
        return 1.0, "constant-tail", 0
    count = 2 ** len(differences) if exact else draws
    masks = range(count) if exact else (rng.getrandbits(len(differences)) for _ in range(count))
    extreme = 0
    for mask in masks:
        balance = [0] * categories
        for left, right in differences:
            direction = 1 - 2 * (mask & 1)
            balance[left] += direction
            balance[right] -= direction
            mask >>= 1
        extreme += sum(map(abs, balance)) >= observed
    if exact:
        return extreme / count, "exact", count
    return (extreme + 1) / (count + 1), "monte_carlo", count


def _top(counts: Counter[int]) -> dict[str, int]:
    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return {f"v{token + 1}": count for token, count in ordered[:6]}


def _evidence(
    samples: list[tuple[Observation, Observation]], name: str, source: str, case: Case
) -> Evidence:
    identifiers: dict[Observation, int] = {}
    encoded = []
    for left, right in samples:
        left_id = identifiers.setdefault(left, len(identifiers))
        right_id = identifiers.setdefault(right, len(identifiers))
        encoded.append((left_id, right_id))
    counts_a = Counter(left for left, _ in encoded)
    counts_b = Counter(right for _, right in encoded)
    mismatches = [index for index, (left, right) in enumerate(encoded, 1) if left != right]
    distance = sum(abs(counts_a[token] - counts_b[token]) for token in identifiers.values())
    evidence = Evidence(
        name=name, source=source, status=NO_DIFFERENCE,
        matched_pairs=len(samples) - len(mismatches), mismatched_pairs=len(mismatches),
        first_mismatches=mismatches[:10], distinct_a=len(counts_a), distinct_b=len(counts_b),
        missing_a=counts_a[identifiers[None]] if None in identifiers else 0,
        missing_b=counts_b[identifiers[None]] if None in identifiers else 0,
        top_a=_top(counts_a), top_b=_top(counts_b), total_variation=distance / (2 * len(samples)),
    )
    if case.mode == "deterministic":
        if len(counts_a) > 1 or len(counts_b) > 1:
            evidence.status = INCONCLUSIVE
        elif mismatches:
            evidence.status = DIFFERENCE
    else:
        differences = [(left, right) for left, right in encoded if left != right]
        rng = Random(f"envseal-permutation:{case.seed}:{name}")
        result = _permutation(differences, len(identifiers), distance, case.permutations, rng)
        evidence.p_value, evidence.permutation_method, evidence.permutation_draws = result
    return evidence


def _holm(evidence: list[Evidence], alpha: float, min_effect: float) -> None:
    def raw_p_value(item: Evidence) -> float:
        assert item.p_value is not None
        return item.p_value

    ranked = sorted(evidence, key=raw_p_value)
    previous = 0.0
    for rank, item in enumerate(ranked):
        assert item.p_value is not None
        adjusted = min(1.0, max(previous, (len(ranked) - rank) * item.p_value))
        item.adjusted_p_value = previous = adjusted
        if adjusted <= alpha and item.total_variation >= min_effect:
            item.status = DIFFERENCE


def analyze(case: Case, *, same_secret: bool = False) -> dict[str, object]:
    """Return a complete report or an incomplete report with the failed trial."""
    schedule = Random(f"envseal-order:{case.seed}")
    seeds = Random(f"envseal-pairs:{case.seed}")
    first = schedule.getrandbits(1)
    samples: dict[str, list[tuple[Observation, Observation]]] = {
        channel.name: [] for channel in case.channels
    }
    protocol: dict[str, object] = {
        "mode": case.mode, "seed": case.seed, "pairs_requested": case.pairs,
        "same_secret_control": same_secret, "timeout_seconds": case.timeout_seconds,
        "max_bytes": case.max_bytes,
    }
    if case.mode == "statistical":
        protocol.update(alpha=case.alpha, min_effect=case.min_effect, permutations=case.permutations)
    report: dict[str, object] = {
        "schema_version": 1, "envseal_version": __version__, "case": case.name,
        "status": INCOMPLETE, "security_assessment": "not_assessed",
        "protocol": protocol, "pairs_completed": 0, "pair_schedule": [], "channels": [],
    }

    trial_schedule: list[dict[str, object]] = []
    report["pair_schedule"] = trial_schedule
    for index in range(case.pairs):
        if case.mode == "deterministic":
            seed = case.seed
            lead = (first + index) % 2
        else:
            seed = seeds.getrandbits(32)
            lead = schedule.getrandbits(1)
        order = (lead, 1 - lead)
        trial_schedule.append({"seed": seed, "first_arm": "AB"[lead]})
        runs: dict[int, dict[str, Observation]] = {}
        for arm in order:
            try:
                runs[arm] = run_once(case, 0 if same_secret else arm, seed)
            except RunError as exc:
                report["error"] = {"pair": index + 1, "arm": "AB"[arm], "message": str(exc)}
                return report
        for channel in case.channels:
            samples[channel.name].append((runs[0][channel.name], runs[1][channel.name]))
        report["pairs_completed"] = index + 1

    evidence = [
        _evidence(samples[channel.name], channel.name, channel.source, case) for channel in case.channels
    ]
    if case.mode == "statistical":
        _holm(evidence, case.alpha, case.min_effect)
    report["channels"] = [asdict(item) for item in evidence]
    if any(item.status == DIFFERENCE for item in evidence):
        report["status"] = DIFFERENCE
        report["security_assessment"] = (
            "negative_control_flagged" if same_secret else "independent_review_required"
        )
    elif any(item.status == INCONCLUSIVE for item in evidence):
        report["status"] = INCONCLUSIVE
    else:
        report["status"] = NO_DIFFERENCE
    return report

