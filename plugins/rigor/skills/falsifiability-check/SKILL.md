---
name: falsifiability-check
description: Use when designing an experiment, choosing an architecture to test a hypothesis, or deciding whether a piece of research work is worth doing. Checks that every possible outcome changes the verdict on the hypothesis.
---

# Falsifiability criterion

Before accepting an experiment, or an architecture or technical decision whose purpose is to answer a hypothesis, ask:

> With any possible outcome, positive or negative, does this work change the verdict on the hypothesis (falsified, validated, undetermined)?

If the answer is "no" or "only in part", reject it.

## The pattern to avoid

Conservatism disguised as pragmatism. Each decision on its own looks reasonable ("let's start simple", "let's isolate variables", "let's reuse the stack"), but the whole converges on the path of least resistance over what already exists, not on the experiment that answers the central question.

Justifications that must make you suspicious:

- "and we scale if it works"
- "let's isolate first"
- "let's reuse what we already have"
- "it is cheaper to start this way"

**Symptom:** each step is reasonable, but after several the central question is still unanswered.

## Antidote

In every design session:

1. Write the hypothesis H first.
2. Design the minimal architecture that answers it, without the constraint of reusing what exists.
3. Reject every variant that, with any possible outcome, does not change the verdict on H or changes it only in part.
