# Frozen acceptance candidate — τ-bench text

## Proposed pin

Use [v1.0.1](https://github.com/sierra-research/tau2-bench/releases/tag/v1.0.1)
at commit `fc0055dc4e0a316c3f83133267fbd6faaa770992` for the original
`banking_knowledge` text protocol. The annotated tag object is
`b711c1ead46f55111bf765cf44d5da8bacc2d28c`. Pin the peeled commit.

The [submission guide](https://github.com/sierra-research/tau2-bench/blob/d92229001ad574251e4696545abcae1e74c3edaf/docs/leaderboard-submission.md#1x-submissions)
directs 1.x comparisons to that release. The newer 2.0 `--benchmark banking`
selects a [voice benchmark](https://github.com/sierra-research/tau2-bench/blob/d92229001ad574251e4696545abcae1e74c3edaf/docs/leaderboard-submission.md#L178-L185).
The [v2.0.0 release](https://github.com/sierra-research/tau2-bench/tree/989d3285ae669e49503324bdb9981bf14fccedeb)
and moving main branch are separate reproducibility targets.

Verify only the refs without downloading benchmark content.

```sh
git ls-remote https://github.com/sierra-research/tau2-bench.git \
  refs/heads/main 'refs/tags/v1.0.1*' 'refs/tags/v2.0.0*'
```

## Registration without a fork

A Python entry point can register an adapter in the same interpreter as the
official runner. The [upstream example](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/examples/agents/react_agent.py#L194-L214)
demonstrates this registration pattern.

1. Implement [HalfDuplexAgent](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/agent/README.md#L155-L188)
   with a factory accepting `tools`, `domain_policy` and extra keyword arguments.
   Initialize isolated state per trial, respecting supplied message history.
2. Map user messages and [single or grouped tool replies](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/agent/base_agent.py#L29)
   to harness steps. Preserve call IDs. Return an assistant message or tool
   request to the simulator. Keep tool execution and grading upstream.
3. Import `registry` from `tau2.registry` and call
   [registry.register_agent_factory](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/registry.py#L106-L141)
   with the factory and a unique name. Use that name in
   [TextRunConfig.agent](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/data_model/simulation.py#L514-L535).
   Invoke [run_domain(config)](https://github.com/sierra-research/tau2-bench/blob/fc0055dc4e0a316c3f83133267fbd6faaa770992/src/tau2/runner/batch.py#L852-L890)
   in that process. A separate CLI process cannot inherit this registration.

## Limits and acceptance

This is a source inspection only. No dependency was installed and no benchmark
was run. Verify message translation, including grouped results and prefilled
history, with independently authored fixtures before freezing. Unsupported
inputs must fail explicitly. An incomplete run cannot establish acceptance.

Freeze the adapter, harness, dependencies, model and simulator revisions,
instructions, retrieval configuration, seeds and limits before any official
run. Require four isolated trials for every task in the full domain. The target
is at least 95% of tasks succeeding on all four trials. Never use held-out
content or outcomes for tuning or candidate selection. This single-domain
acceptance check makes no claim about leaderboard eligibility.
