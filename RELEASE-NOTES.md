# EnvSeal 0.1.0

This is the first source release of EnvSeal. It provides a local command-line workflow for controlled tests of agent-visible observations using a trusted adapter and synthetic secrets.

Install from the repository root with `python -m pip install .` using Python 3.11 or newer. Run `envseal run examples/leaky/stdout.toml` for a known positive and `envseal run examples/clean/stdout.toml` for its clean control. Use `--format json` for machine-readable evidence and `--same-secret` for a negative-control run with the same case.

The repository ZIP includes source, tests, examples, build metadata, CI, and an MIT license. EnvSeal runs on CPU without runtime dependencies. Version 0.1.0 evaluates selected channels and reports differences for independent review. See [limitations](docs/limitations.md) for workspaces, process privileges, statistical power, and interpretation.

