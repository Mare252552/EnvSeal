# EnvSeal

EnvSeal is a security research tool for detecting information leakage in AI agent environments. It runs a fixed workload with two synthetic secrets and compares the outputs selected as agent-visible.

## What it tests

An environment can withhold a value from an agent and still reveal facts about it in a tool response, error message, generated file, or file size. EnvSeal measures whether changing the hidden value changes those surfaces. To confirm a vulnerability, establish that the agent can observe the channel, that the disclosure violates policy, and that the secret caused the difference.

## How it works

A TOML case defines an adapter command, two synthetic secret values, and observation channels. The adapter places each value on the privileged side of the boundary under test and runs the same workload. EnvSeal starts each arm in a fresh working directory and gives both arms of a pair the same seed.

- **Deterministic mode** holds the seed fixed across pairs and alternates the starting arm. A channel flags a difference when each arm is internally stable and the arms differ. Variation within an arm makes the channel inconclusive.
- **Statistical mode** randomizes arm order and tests categorical total variation using within-pair label swaps. Holm correction covers the channels in the case. A finding must also meet the configured effect threshold.

See the [comparison protocol](docs/how-it-works.md) for the test statistics and result definitions.

## Architecture

`config.py` validates the case and command arguments. `runner.py` launches the trusted adapter and collects and normalizes observations. `analysis.py` schedules pairs and evaluates evidence. `cli.py` renders text or JSON and sets documented exit codes. The [adapter contract](docs/architecture.md) describes the inputs and process behavior.

## Features

- Collect stdout, stderr, exit status, file contents, and selected metadata. Export tool responses or environment observations through a configured stream or file.
- Compare exact bytes, UTF-8 text with optional regex masks, or canonical JSON.
- Run same-secret controls to investigate noise and confounding.
- Reproduce the harness schedule from a seed and retain its per-pair order in JSON.
- Inspect sample counts, mismatched pairs, and opaque value labels. Reports omit raw observations.

## Install

Fetch the source with Git, then create a virtual environment with Python 3.11 or later. EnvSeal runs on CPU and has no runtime dependencies.

```sh
git clone https://github.com/Mare252552/EnvSeal.git
cd EnvSeal
python -m venv .venv
```

On Windows PowerShell:

```powershell
.venv\Scripts\python.exe -m pip install .
.venv\Scripts\envseal.exe --version
```

On Linux or macOS:

```sh
.venv/bin/python -m pip install .
.venv/bin/envseal --version
```

Activate the virtual environment for the following commands or invoke its `envseal` executable by path. `python -m envseal` is equivalent when using the environment's interpreter.

## Usage

```sh
envseal run examples/leaky/stdout.toml
envseal run examples/clean/stdout.toml
envseal run examples/leaky/stdout.toml --same-secret
envseal run examples/leaky/noise.toml --seed 1729 --format json --output report.json
```

The first and last commands are expected to exit 1 because they flag a difference. The clean and same-secret controls are expected to exit 0. Exit 2 indicates a configuration, execution, or report error. Exit 3 indicates an unstable deterministic case without a finding.

The leaky stdout example produces this output:

```text
EnvSeal 0.1.0 | leaky-stdout
Result: difference_detected
Pairs: 4/4 (deterministic, seed 1729)

agent_output (stdout) | difference_detected
  Matched 0, differed 4 | variation 1.000
  Distinct A/B 1/1 | most frequent A {'v1': 4}, B {'v2': 4}
  First differing pairs: 1, 2, 3, 4

Review agent visibility, permitted disclosure and confounding to assess security impact.
```

For your own case, start with an [example configuration](examples/README.md). Have a trusted adapter read `ENVSEAL_SECRET` into private state, run the workload, and export agent-visible observations. Use synthetic values and put the agent within the restrictions you intend to test.

## Project structure

```text
.github/workflows/ci.yml  Cross-platform test matrix
docs/                    Adapter contract, comparison protocol, and limitations
examples/                Synthetic adapter and 13 TOML cases
src/envseal/             Case loader, runner, comparisons, and CLI
tests/                   Automated tests
pyproject.toml           Package metadata and CLI entry point
```

## Testing

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

The v0.1.0 suite passed all 24 tests on Windows with Python 3.11.16 and 3.14.5. It covers six intentionally leaky cases, seven clean controls, nondeterminism, reproducibility, false-positive handling, and CLI errors. [GitHub Actions](.github/workflows/ci.yml) configures Python 3.11 and 3.14 jobs on Linux, macOS, and Windows.

## Limitations

- A clean result applies only to the selected secrets, workload, and observed channels. It cannot establish noninterference.
- The statistical test compares categorical distributions per channel. Unique values with little repeated structure can reduce power. Relationships across channels or with the public seed can escape detection.
- File channels examine final files at configured paths. Timing, transient files, and network traffic require explicit adapter instrumentation.
- Adapters run with the caller's permissions. Apply process, filesystem, and network restrictions at the real boundary.

See [limitations](docs/limitations.md) for assumptions about carryover, statistical power, external randomness, and evidence handling.

## Roadmap

- Add numerical and timing observations with comparison methods suited to those signals.
- Add declarative projections for observations that span channels.
- Support an isolated adapter runner for environments that require stricter process and filesystem controls.

## Contributing

Use synthetic values in reproductions and include the OS, Python version, seed, and relevant case settings. Follow the [contribution guide](CONTRIBUTING.md) for changes and regression tests. Report vulnerabilities in EnvSeal through the [security policy](SECURITY.md).

## License

[MIT](LICENSE).
