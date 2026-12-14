## Context

The customer controls its private facts. The agent sees the conversation and tool results. The evaluator owns the assertions.

## Decisions

Follow [ADR 0003](../../../docs/decisions/0003-simulator-evaluation.md). Use the production Agent.Step implementation in a short-lived Go executable with local registered tools. Use an independent Python environment and loopback Responses fixture. Reuse the four-trial runner and atomic ledger. Grade critical rules before requesting any optional semantic votes.

## Risks

The fixture covers a narrow vocabulary and one savings goal per conversation. Callbacks are trusted offline test doubles. Live model costs, simulator fidelity and judge error require separate measurements. Keep the benchmark isolated.
