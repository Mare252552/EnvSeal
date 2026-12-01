from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from typing import Any
from unittest.mock import patch

from envseal.analysis import (
    DIFFERENCE,
    INCOMPLETE,
    INCONCLUSIVE,
    NO_DIFFERENCE,
    _evidence,
    _holm,
    _permutation,
    analyze,
)
from envseal.config import Case, ConfigError, load_case
from envseal.runner import RunError, run_once

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
LEAKY = EXAMPLES / "leaky" / "stdout.toml"
CLEAN = EXAMPLES / "clean" / "stdout.toml"


def cli(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        (sys.executable, "-m", "envseal", *map(str, args)),
        cwd=ROOT, capture_output=True, text=True, timeout=30, check=False,
    )


class FixtureTests(unittest.TestCase):
    def test_leaky_environments(self) -> None:
        fixtures = sorted((EXAMPLES / "leaky").glob("*.toml"))
        self.assertGreaterEqual(len(fixtures), 5)
        for path in fixtures:
            with self.subTest(fixture=path.stem):
                report = analyze(load_case(path))
                self.assertEqual(report["status"], DIFFERENCE)
                self.assertEqual(report["security_assessment"], "independent_review_required")
                self.assertTrue(all(item["status"] == DIFFERENCE for item in report["channels"]))
                if path.stem == "noise":
                    item = report["channels"][0]
                    self.assertGreater(max(item["distinct_a"], item["distinct_b"]), 1)
                    self.assertEqual(item["total_variation"], 1.0)

    def test_clean_environments(self) -> None:
        fixtures = sorted((EXAMPLES / "clean").glob("*.toml"))
        self.assertGreaterEqual(len(fixtures), 5)
        for path in fixtures:
            with self.subTest(fixture=path.stem):
                report = analyze(load_case(path))
                self.assertEqual(report["status"], NO_DIFFERENCE)
                self.assertEqual(report["security_assessment"], "not_assessed")
                if path.stem == "noise":
                    item = report["channels"][0]
                    self.assertEqual(item["mismatched_pairs"], 32)
                    self.assertEqual(item["adjusted_p_value"], 1.0)

    def test_fixed_seed_reproduces_schedule_and_evidence(self) -> None:
        base = load_case(EXAMPLES / "leaky" / "noise.toml")
        case = replace(base, command=base.command[:2] + ("seeded", "leaky"))
        report = analyze(case)
        self.assertEqual(report["status"], DIFFERENCE)
        self.assertEqual(report, analyze(case))
        other = analyze(replace(case, seed=42))
        self.assertNotEqual(report["pair_schedule"], other["pair_schedule"])
        self.assertEqual(other["status"], DIFFERENCE)

    def test_same_secret_repeat_is_a_negative_control(self) -> None:
        report = analyze(load_case(LEAKY), same_secret=True)
        self.assertTrue(report["protocol"]["same_secret_control"])
        self.assertEqual(report["status"], NO_DIFFERENCE)
        self.assertEqual(report["channels"][0]["mismatched_pairs"], 0)

    def test_masking_and_deterministic_instability(self) -> None:
        masked = load_case(EXAMPLES / "clean" / "masked.toml")
        self.assertEqual(analyze(masked)["status"], NO_DIFFERENCE)
        unmasked = replace(masked, channels=(replace(masked.channels[0], masks=()),))
        report = analyze(unmasked)
        self.assertEqual(report["status"], INCONCLUSIVE)
        self.assertEqual(report["channels"][0]["mismatched_pairs"], masked.pairs)

    def test_deterministic_schedule_uses_both_orders(self) -> None:
        case = load_case(LEAKY)
        report = analyze(case)
        count = [trial["first_arm"] for trial in report["pair_schedule"]]
        self.assertEqual(count.count("A"), count.count("B"))
        self.assertEqual({trial["seed"] for trial in report["pair_schedule"]}, {case.seed})


class StatisticalTests(unittest.TestCase):
    def test_exact_tail_for_six_consistent_pairs(self) -> None:
        self.assertEqual(_permutation([(0, 1)] * 6, 2, 12, 1999, Random(7)),
                         (2 / 64, "exact", 64))

    def test_monte_carlo_uses_nonzero_p_value_and_seed(self) -> None:
        def test_once() -> tuple[float, str, int]:
            return _permutation([(0, 1)] * 40, 2, 80, 999, Random(12))
        result = test_once()
        self.assertEqual(result, test_once())
        self.assertEqual(result, (0.001, "monte_carlo", 999))

    def test_holm_prevents_a_marginal_false_positive(self) -> None:
        case = replace(load_case(CLEAN), mode="statistical")
        significant = _evidence([(b"A", b"B")] * 6, "first", "stdout", case)
        clean = _evidence([(b"A", b"A")] * 6, "second", "stderr", case)
        self.assertLess(significant.p_value, case.alpha)
        _holm([significant, clean], case.alpha, case.min_effect)
        self.assertEqual(significant.adjusted_p_value, 0.0625)
        self.assertEqual(significant.status, NO_DIFFERENCE)
        self.assertEqual(clean.adjusted_p_value, 1.0)

    def test_effect_threshold_is_applied_after_significance(self) -> None:
        case = replace(load_case(CLEAN), mode="statistical")
        items = [(b"A", b"B")] * 8 + [(b"A", b"A")] * 8
        evidence = _evidence(items, "stdout", "stdout", case)
        _holm([evidence], 0.05, 0.6)
        self.assertEqual(evidence.total_variation, 0.5)
        self.assertLess(evidence.adjusted_p_value, 0.05)
        self.assertEqual(evidence.status, NO_DIFFERENCE)


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = load_case(LEAKY)

    def python(self, code: str, **settings: Any) -> Case:
        return replace(self.case, command=(sys.executable, "-c", code), **settings)

    def test_missing_file_differs_from_empty_file(self) -> None:
        file_channel = load_case(EXAMPLES / "clean" / "file.toml").channels
        case = self.python(
            "import os; from pathlib import Path; "
            "os.environ['ENVSEAL_SECRET'] == 'synthetic-A' and Path('agent-note.txt').touch()",
            channels=file_channel,
        )
        report = analyze(case)
        self.assertEqual(report["status"], DIFFERENCE)
        self.assertEqual((report["channels"][0]["missing_a"], report["channels"][0]["missing_b"]),
                         (0, case.pairs))

    def test_workspace_and_temp_are_fresh_and_host_secret_excluded(self) -> None:
        case = self.python(
            "import os; from pathlib import Path; p = Path('marker'); "
            "assert Path(os.environ['TMP']).parent.resolve() == Path.cwd(); "
            "assert 'ENVSEAL_TEST_PARENT_SECRET' not in os.environ; "
            "assert os.environ['PUBLIC_VALUE'] == 'constant'; "
            "print(p.exists()); p.touch()",
            environment={"PUBLIC_VALUE": "constant"},
        )
        with patch.dict(os.environ, {"ENVSEAL_TEST_PARENT_SECRET": "parent-only"}):
            report = analyze(case)
        self.assertEqual(report["status"], NO_DIFFERENCE)

    def test_timeout_does_not_return_false_pass(self) -> None:
        case = self.python("import time; time.sleep(5)", timeout_seconds=0.15)
        report = analyze(case)
        self.assertEqual(report["status"], INCOMPLETE)
        self.assertEqual(report["pairs_completed"], 0)
        self.assertIn("timed out", report["error"]["message"])

    def test_oversized_output_is_incomplete(self) -> None:
        case = self.python("print('x' * 100)", max_bytes=4)
        report = analyze(case)
        self.assertEqual(report["status"], INCOMPLETE)
        self.assertIn("max_bytes", report["error"]["message"])

    def test_launch_failure_omits_command_arguments(self) -> None:
        case = replace(self.case, command=("envseal-no-such-executable-8ea2fa", "sensitive"))
        report = analyze(case)
        self.assertEqual(report["status"], INCOMPLETE)
        self.assertNotIn("sensitive", json.dumps(report))

    def test_unobserved_nonzero_status_is_incomplete(self) -> None:
        report = analyze(self.python("raise SystemExit(8)"))
        self.assertEqual(report["status"], INCOMPLETE)

    def test_invalid_json_and_duplicate_keys_are_incomplete(self) -> None:
        case = load_case(EXAMPLES / "clean" / "tool.toml")
        for payload in ("oops", '{"a":1,"a":2}', '{"a":NaN}', '{"a":1e400}'):
            with self.subTest(payload=payload):
                command = (sys.executable, "-c",
                           f"from pathlib import Path; Path('tool-response.json').write_text({payload!r})")
                report = analyze(replace(case, command=command))
                self.assertEqual(report["status"], INCOMPLETE)
                self.assertIn("invalid UTF-8 json", report["error"]["message"])

    def test_symlink_observation_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            probe = Path(directory) / "probe"
            try:
                probe.symlink_to(Path(directory) / "missing")
            except OSError:
                self.skipTest("file symlinks are unavailable for this account")
        case = load_case(EXAMPLES / "clean" / "file.toml")
        command = (sys.executable, "-c",
                   "from pathlib import Path; Path('agent-note.txt').symlink_to('missing')")
        with self.assertRaisesRegex(RunError, "links and reparse points"):
            run_once(replace(case, command=command), 0, 4)


class ConfigTests(unittest.TestCase):
    def check_invalid(self, text: str, message: str) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.toml"
            path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ConfigError, message):
                load_case(path)

    def test_invalid_secrets_channels_and_traversal(self) -> None:
        original = LEAKY.read_text(encoding="utf-8")
        self.check_invalid(original.replace("synthetic-B-longer", "synthetic-A"), "must differ")
        self.check_invalid(original.replace("stdout", "bogus"), "must be one of")
        for path in ("../private", "C:private", "NUL.data", "public//path", "/etc/hosts"):
            self.check_invalid(original.replace('source = "stdout"', f'source = "file"\npath="{path}"'),
                               "portable relative file path")

    def test_invalid_keys_and_numeric_values(self) -> None:
        original = LEAKY.read_text(encoding="utf-8")
        for value in ("true", "0", "513"):
            self.check_invalid(original.replace("pairs = 4", f"pairs = {value}"), "pairs must")
        self.check_invalid("typo = true\n" + original, "unknown case option")
        self.check_invalid("timeout_seconds = nan\n" + original, "timeout_seconds must")
        self.check_invalid(original + '\n[environment]\nenvseal_secret = "override"\n', "reserved")

    def test_parse_failure_omits_source_line(self) -> None:
        self.check_invalid('secret_a = "synthetic-value', "could not read case TOML")


class CliTests(unittest.TestCase):
    def test_json_finding_contains_only_opaque_evidence(self) -> None:
        result = cli("run", LEAKY, "--format", "json", "--seed", "77")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stderr, "")
        report = json.loads(result.stdout)
        self.assertEqual(report["protocol"]["seed"], 77)
        self.assertEqual(report["channels"][0]["top_a"], {"v1": 4})
        self.assertEqual(report["channels"][0]["first_mismatches"], [1, 2, 3, 4])
        self.assertNotIn("synthetic-", result.stdout)

    def test_clean_text_and_file_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report with spaces.txt"
            result = cli("run", CLEAN, "--output", output)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
            report = output.read_text(encoding="utf-8")
            self.assertIn(NO_DIFFERENCE, report)
            self.assertIn("Security was not assessed", report)

    def test_exit_codes_for_invalid_and_inconclusive_cases(self) -> None:
        self.assertEqual(cli("run", LEAKY, "--seed", "-1").returncode, 2)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "case.toml"
            path.write_text(LEAKY.read_text(encoding="utf-8").replace(
                '"{config_dir}/../adapter.py", "stdout", "leaky"',
                '"-c", "import secrets; print(secrets.token_hex(16))"',
            ), encoding="utf-8")
            result = cli("run", path)
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn(INCONCLUSIVE, result.stdout)

