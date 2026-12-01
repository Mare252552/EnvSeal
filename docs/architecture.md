# Architecture

EnvSeal separates case loading, adapter execution, observation comparison, and presentation. The implementation uses Python's standard library at runtime. Argument-vector processes keep adapters language-independent, TOML keeps cases reviewable, and a small categorical test is straightforward to exercise with exact examples.

## Code boundaries

- `config.py` validates one TOML case, resolves adapter arguments, and constructs typed settings.
- `runner.py` creates one fresh trial workspace, runs the adapter, collects observations, and normalizes enabled channels.
- `analysis.py` assigns pair seeds and order, compares samples, and builds report data.
- `cli.py` validates command-line arguments and renders text or JSON. Report files are replaced atomically after writing.

Each arm has its own workspace. The runner executes one foreground process with closed stdin, using an argument vector without a shell. For observed stdout and stderr, output goes to scratch files outside the child working directory. This prevents an open pipe from blocking the collector. The cap limits how many bytes are read per channel. The process can write more data before collection.

File channels observe a single relative regular file after the process exits. A missing file is its own observation, including when its parent directory is absent. Links and Windows reparse points in configured paths are rejected. There is no directory scan. These checks assume a quiescent workspace and trusted foreground adapter.

## Adapter contract

- Use `{python}` as an entire argument to select the invoking interpreter. Prefix a path argument with `{config_dir}/` to anchor it to the case directory. Absolute executable paths are portable across launch semantics on a given machine.
- Read `ENVSEAL_SECRET` and introduce it into the privileged side of your environment. Treat environment variables as accessible to processes that inherit them. Sanitize the environment of the agent-facing worker at the actual boundary.
- Use the decimal `ENVSEAL_SEED` where seeds are supported. EnvSeal also sets `PYTHONHASHSEED` to that value and `PYTHONIOENCODING` to UTF-8. The harness cannot seed remote or OS randomness.
- The parent environment is filtered to `PATH`, `PATHEXT`, `SYSTEMROOT`, `WINDIR`, and `COMSPEC` when present. `TEMP`, `TMP`, and `TMPDIR` point at a per-trial directory by default. Add constant configuration under `[environment]`.
- Use the working directory for exported files. Keep workload, policy, and public inputs fixed across arms. Reset state outside the workspace yourself.
- Wait for all workers and flush observations before exiting. The direct child is killed on timeout. Manage descendants, external services, and their cleanup within the adapter or its supervisor. Nonzero exits are usable observations when stderr or exit status is in scope. Otherwise a nonzero exit makes the case incomplete.

The adapter executes with the invoking account's permissions and has access to the host. Restrict filesystem, network, process, and credential access using the environment's actual security boundary. A fresh working directory provides repeatability for files written there.

## Evidence data

Normalized bytes are compared internally through SHA-256 digests. Digests stay within the process. A report maps equal observations to equal ordinal labels within each channel and report. The JSON includes the schema version, case name, result, protocol settings, pair schedule, and per-channel results. For an incomplete execution it includes the first failed pair, arm, and a concise error. Keep the case, adapter revision, dependencies, and relevant runtime settings with any result you intend to reproduce.

