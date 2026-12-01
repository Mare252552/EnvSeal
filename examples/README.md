# Synthetic environments

All cases use [adapter.py](adapter.py), an ordinary process that places a synthetic secret in private adapter state. Each surface has a leaky and a clean case in the corresponding directory. The clean adapter uses only a public value when emitting observable content.

- `stdout.toml` observes the agent-facing readiness message.
- `stderr.toml` observes a rejection message and exit status.
- `file.toml` observes the content of a workspace note.
- `metadata.toml` observes a file's byte length.
- `tool.toml` observes a JSON tool response with varying object key order.
- `noise.toml` exercises statistical mode. The leaky version's random categories depend on the secret. The clean version emits unrelated high-cardinality values.
- `clean/masked.toml` uses a text mask to remove a random request ID while preserving the status field.

Run the matching examples with the installed CLI:

```sh
envseal run examples/leaky/metadata.toml
envseal run examples/clean/metadata.toml
envseal run examples/leaky/tool.toml --same-secret --format json
```

The first case exits 1. The second and third exit 0. For a baseline with your own environment, keep the same workload and visible channels and first use a secret-independent adapter or `--same-secret`.

