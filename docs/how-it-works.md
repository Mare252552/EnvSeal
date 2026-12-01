# Configuration and results

## Case options

Required root keys are `name`, `command`, `secret_a`, `secret_b`, and at least one `[[channels]]` table. Names accept 1–80 ASCII letters, digits, dots, underscores, or hyphens, beginning with a letter or digit. The secret strings must differ. An empty string is a valid secret. `command` is an argument array. Shell syntax, environment expansion, and glob expansion require an adapter. Optional `[environment]` entries are constant string values.

- `mode` defaults to `"deterministic"`. Use `"statistical"` for repeated sampling with variable observations.
- `pairs` defaults to 4 in deterministic mode (2–512) and 32 in statistical mode (6–512).
- `seed` defaults to 1729 (unsigned 32-bit integer). `--seed` overrides it.
- `timeout_seconds` defaults to 10 per arm (0.01–3600).
- `max_bytes` defaults to 1,048,576 bytes per stream or content channel (1–16,777,216).
- Statistical mode accepts `alpha` (default 0.05, range 0.0001–0.2), `min_effect` (default 0.2, range 0–1), and `permutations` (default 1999, range 99–9999). Exact tests use all eligible swaps.

Up to 64 channels can be declared with distinct names. Set `source` to `"stdout"`, `"stderr"`, `"exit_code"`, `"file"`, or `"metadata"`. File and metadata channels also require `path`, a relative forward-slash path within the workspace. Metadata selects one or more of `size` (bytes), `mtime_ns` (modification time), and `mode` (mode bits). Its default is size.

Streams and files default to `format = "bytes"`, which compares exact bytes. `"text"` requires UTF-8, unifies line endings, and applies optional Python regex `masks` in list order. Each match is replaced with the literal string `[MASKED]`. `"json"` requires UTF-8 and normalizes object key order and whitespace. It rejects duplicate object keys and nonfinite numbers. Array order and string contents remain meaningful. Choose the projection and normalization before collecting data. Broad masks can erase a real signal.

## Deterministic comparison

Every pair uses the same seed and both arms run in freshly created workspaces. The seed chooses the first pair's order. The order alternates across pairs to reduce simple position effects. A channel differs if all A observations agree with one another, all B observations agree with one another, and the two values differ. Variation within either arm makes that channel inconclusive. A stable finding in one channel can coexist with an inconclusive result in another.

## Statistical comparison

Each pair gets a seed shared by its two arms. Arm order is randomized independently for each pair. The statistic is empirical categorical total variation. For each observed value, take the absolute difference between its fractions in A and B, sum those differences, and divide by two. Its range is 0 to 1.

The test compares the observed value with outcomes obtained by independently swapping A and B within pairs. With up to 12 differing pairs it enumerates all distinct swap assignments for those pairs. Otherwise it takes the configured number of seeded Monte Carlo draws with replacement and adds one to both the extreme-count numerator and the draw-count denominator for the p-value. Ties count as extreme. Channels with a zero statistic have p-value 1 without sampling.

Holm correction applies to the full set of configured channels in the completed case. A finding needs an adjusted p-value at or below `alpha` and an empirical effect at or above `min_effect`. When there is random sampling, the smallest Monte Carlo p-value is `1 / (permutations + 1)`. Many channels or very small alpha values can need more draws. Correction applies within one report and assumes valid test p-values. See [limitations](limitations.md) for the assumptions and failure modes.

## Read a result

- `difference_detected` means at least one channel met the configured rule. Check whether the channel is really visible to an agent, whether the disclosure is allowed, and whether the experiment isolated the secret intervention. Security confirmation occurs during that review.
- `no_difference_detected` means all evaluated channels fell below their decision rules. Report the conditions and tested coverage when communicating the result.
- `inconclusive` means one or more deterministic channels were unstable and none met the difference rule. Compare repeat runs, investigate noise, or use a justified statistical case.
- `incomplete` means an arm or collector failed. Fix the recorded issue and rerun the entire case.

Reports show per-arm distinct observation counts, counts of missing files, and up to six value frequencies per arm. Labels such as `v1` have meaning only within their channel and report. Differing pair indexes are one-based and capped at the first ten. Use `--same-secret` to run A in both arms while preserving the schedule. A flag under this control points to confounding or chance and should prompt investigation before attributing the primary result to a secret.

