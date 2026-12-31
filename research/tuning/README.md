# Own tuning tasks

30 tasks for the simulated bank of the [pinned benchmark](../experiments/upstream.md): 20 for
tuning and 10 for control. Customers are invented. Rules and outcomes come from the published
knowledge base and tool code, never from benchmark scenarios, as [AGENTS.md](../../AGENTS.md)
requires. A task passes when the final database equals the one after its expected actions.

- [`own_tasks.py`](own_tasks.py) holds the tasks. `compare.py` refuses control tasks. Use them
  only to confirm a finished change.
- [`check_tasks.py`](check_tasks.py) replays every task with the upstream evaluator. The expected
  actions must pass, and leaving out any write must fail.
- [`compare.py`](compare.py) runs candidate models with one harness and reports solved tasks and
  cost per solved task. Broken dialogs count as failures.
- [`probe.json`](probe.json) is the first plan: 3 tasks for each of 2 models.
- [`comparison.json`](comparison.json) is the full comparison: all 20 tuning tasks, 3 trials each.
- [`probe_strict.py`](probe_strict.py) asks each model to break a strict schema and shows whether
  its provider enforces strict mode. It makes a few small paid requests.
- [`probe.sh`](probe.sh) installs an isolated workspace, runs the free checks and, only with
  `--execute`, the paid plan. It needs `git`, `go` and `uv`.

`budget_usd` stops new dialogs once recorded spend reaches it. Dialogs in progress finish, so
the total can exceed it by up to `max_concurrency` dialogs. The simulator's last message in each
dialog is not counted. Set a hard limit on the provider key as well.

These tasks are not benchmark results. They are easier to audit than the official ones and may
be easier to solve.
