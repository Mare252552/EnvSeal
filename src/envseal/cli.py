"""The EnvSeal command line and human-readable report."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

from . import __version__
from .analysis import DIFFERENCE, INCOMPLETE, INCONCLUSIVE, analyze
from .config import SEED_MAX, ConfigError, load_case


def render_text(report: dict[str, Any]) -> str:
    protocol = report["protocol"]
    lines = [
        f"EnvSeal {report['envseal_version']} | {report['case']}",
        f"Result: {report['status']}",
        (
            f"Pairs: {report['pairs_completed']}/{protocol['pairs_requested']} "
            f"({protocol['mode']}, seed {protocol['seed']})"
        ),
    ]
    if protocol["same_secret_control"]:
        lines.append("Negative control: both arms used secret A.")
    if protocol["mode"] == "statistical":
        lines.append(f"Thresholds: Holm-adjusted p <= {protocol['alpha']:g}, "
                     f"total variation >= {protocol['min_effect']:g}.")
    if report["status"] == INCOMPLETE:
        error = report["error"]
        lines.append(f"Pair {error['pair']}, arm {error['arm']}: {error['message']}")
    for channel in report["channels"]:
        lines.extend([
            "",
            f"{channel['name']} ({channel['source']}) | {channel['status']}",
            (
                f"  Matched {channel['matched_pairs']}, differed {channel['mismatched_pairs']}"
                f" | variation {channel['total_variation']:.3f}"
            ),
            (
                f"  Distinct A/B {channel['distinct_a']}/{channel['distinct_b']}"
                f" | most frequent A {channel['top_a']}, B {channel['top_b']}"
            ),
        ])
        if channel["first_mismatches"]:
            pair_numbers = ", ".join(map(str, channel["first_mismatches"]))
            lines.append(f"  First differing pairs: {pair_numbers}")
        if channel["missing_a"] or channel["missing_b"]:
            lines.append(f"  Missing file observations A/B: {channel['missing_a']}/{channel['missing_b']}")
        if channel["p_value"] is not None:
            lines.append(
                f"  p={channel['p_value']:.4g}, Holm p={channel['adjusted_p_value']:.4g}"
                f" ({channel['permutation_method']})"
            )
    lines.append("")
    assessment = report["security_assessment"]
    if assessment == "negative_control_flagged":
        lines.append("The negative control flagged a difference. Investigate confounding or chance.")
    elif assessment == "independent_review_required":
        lines.append("Review agent visibility, permitted disclosure and confounding to assess security impact.")
    elif report["status"] == INCONCLUSIVE:
        lines.append("At least one arm varied at a fixed seed. Review noise or use statistical mode.")
    else:
        lines.append("Security was not assessed. Results cover only this case and its observed channels.")
    return "\n".join(lines)


def _output_file(destination: Path, payload: str) -> None:
    """Replace the report atomically after the complete document has been written."""
    pending: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", prefix=".envseal-", suffix=".tmp",
            dir=destination.parent, delete=False,
        ) as stream:
            pending = Path(stream.name)
            stream.write(payload)
        pending.replace(destination)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _seed(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"seed must be an integer in [0, {SEED_MAX}]") from None
    if not 0 <= number <= SEED_MAX:
        raise argparse.ArgumentTypeError(f"seed must be an integer in [0, {SEED_MAX}]")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="envseal", description=__doc__)
    parser.add_argument("--version", action="version", version=f"EnvSeal {__version__}")
    commands = parser.add_subparsers(required=True)
    run = commands.add_parser("run", help="execute and compare both arms of a TOML case")
    run.add_argument("config", type=Path, help="case definition")
    run.add_argument("--format", choices=("text", "json"), default="text", help="report format")
    run.add_argument("-o", "--output", type=Path, help="write the report to this file")
    run.add_argument("--seed", type=_seed, help="override the case seed")
    run.add_argument("--same-secret", action="store_true", help="run both arms with secret A")
    args = parser.parse_args(argv)
    try:
        case = load_case(args.config)
        if args.seed is not None:
            case = replace(case, seed=args.seed)
        if args.output is not None and args.output.resolve() == args.config.resolve():
            raise ConfigError("report output would replace the input case")
    except (ConfigError, OSError, RuntimeError) as exc:
        print(f"envseal: {exc}", file=sys.stderr)
        return 2
    try:
        report = analyze(case, same_secret=args.same_secret)
        payload = (
            json.dumps(report, indent=2, allow_nan=False, ensure_ascii=True)
            if args.format == "json" else render_text(report)
        ) + "\n"
        if args.output is None:
            sys.stdout.write(payload)
        else:
            _output_file(args.output, payload)
    except KeyboardInterrupt:
        print("envseal: interrupted", file=sys.stderr)
        return 130
    except OSError:
        print("envseal: could not write report", file=sys.stderr)
        return 2
    return {DIFFERENCE: 1, INCOMPLETE: 2, INCONCLUSIVE: 3}.get(report["status"], 0)

