# Agent coordination

Applies when a task uses several subagents.

## Parallelize or sequence

- In parallel when the tasks are independent: no shared files and no data dependencies.
- In sequence when the output of one feeds the next.
- In implementation, one subagent per component or layer; never two on the same file.

## Concurrency

- Exploration (read-only): up to 6 subagents at once.
- Implementation (file editing): up to 4. With more writers in parallel, the main agent's synthesis degrades.

## Handover by context

A subagent that goes past about 150 calls or about 250k of context hands over what it has, and a new agent picks up the handover. A long agent drags its whole history along in every call and works worse (measured by the authors on their own work, and not reproducible from this repository: 32 calls ≈ 2.3M tokens per agent; 468 calls ≈ 149.5M).

## A new agent per round

`SendMessage` is for a one-off clarification, not for chaining rounds (fix → review → fix) on the same agent. A revived reviewer drags along its previous reasoning and stops being blind. Each round is a new agent that receives the complete brief from scratch.

## Brief and synthesis

- Each subagent receives an explicit brief: which files it may touch, which question it answers and what it must not do.
- The main agent synthesizes the results before acting; it does not act on partial answers.
- If two subagents contradict each other, the main agent investigates the discrepancy before choosing.
