# Contributing

Reproduce the issue with synthetic values in a small case. Include the Python version, OS, adapter revision, and EnvSeal seed. For a difference you expected to suppress, describe what should remain visible after normalization.

```sh
python -m venv .venv
# Activate the environment for your shell, then run:
python -m pip install -e .
python -m unittest discover -s tests -v
```

When changing the comparison or collector, add a focused synthetic case that fails before your change. Include a clean control for detector changes. Keep platform-specific behavior narrow and document its observable effect. For changes to JSON output, include the compatibility impact and update the report description. Keep runtime dependency additions justified by the behavior they support.

Open a pull request describing the experiment, expected behavior, and checks performed. Keep private observations and production secrets out of issues and commits.

