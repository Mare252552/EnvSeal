# Limitations

## Scope of the claim

A finding is evidence under the configured experiment. Confirmation requires checking that the observed surface is available to an agent, that the information should be hidden, and that the intervention caused the difference. EnvSeal performs neither exploit validation nor security certification. A clean report cannot establish noninterference, including for a deterministic workload.

The harness samples two secret values and one adapter workload per case. A leak can depend on untested values, credentials, prompts, action sequences, agent choices, or states. File channels see final files at exact configured paths. Transient files, directory listings, timing, output order across streams, network traffic, and resource usage fall outside built-in collection. An adapter may export an explicitly scoped observation for any of those surfaces.

## Experimental validity

A paired permutation test assumes the joint sample is exchangeable under within-pair label swaps under the null, as expected with independent random assignment of arm order, no carryover, and a stable experimental setup. Persistent services, shared caches, background work, drift coupled to the assignment, or remote dependencies can invalidate an interpretation. The fresh workspace only resets local trial files. Fix confounding at the adapter and service layers. Treat a failed same-secret control as a reason to revisit the design.

The statistical test compares distributions of categorical values. Channels with a new opaque value on every run can have empirical variation 1.0 even when both arms come from the same population. Every permutation can show the same variation, leaving the channel without power. Channels whose marginal distributions are identical can still reveal the secret jointly with a public seed, with another channel, or with public context. Consider a justified projection and capture joint observations as an adapter-generated channel when the policy requires it. Fix the representation, hypotheses, stopping rule, and run size in advance. Holm correction covers the channels in one case and does not account for exploratory reruns, chosen seeds, or comparisons across separate cases.

A reproducible seed fixes the harness schedule and statistical draws within the same implementation and runtime. It cannot reproduce clocks, OS entropy, or nondeterminism in remote services. Keep adapter versions and platform information alongside a case. Compare exact evidence only when the underlying observations are reproducible.

## Operational boundaries

EnvSeal trusts case definitions, regex masks, and adapter code. It runs adapters directly, temporarily stores captured streams on disk, and passes the test secret in the child environment. The read cap limits observation processing after the adapter exits. Apply storage, memory, network, and process restrictions externally when needed. Temporary cleanup is best-effort, especially after forced termination or when adapter descendants retain handles. Use synthetic values and treat reports as potentially sensitive because channel labels, counts, and the presence of differences can disclose facts about a system. Cross-platform differences in permissions and filesystem timestamps can affect metadata channels.

