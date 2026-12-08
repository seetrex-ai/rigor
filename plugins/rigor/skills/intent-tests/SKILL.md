---
name: intent-tests
description: Use in complex tasks that introduce or change an architectural decision, to write intent tests (test_intent_) that fail if the decision is violated and scenario tests (test_scenario_) for critical end-to-end flows.
---

# Intent tests and scenario tests

Only in complex tasks.

## Intent tests

Every verifiable architectural decision has a test that fails if it is violated. What is tested is the behavior the decision protects, not the implementation.

- Prefix `test_intent_`.
- Mandatory docstring with three fields:
  - **INTENT:** why the decision exists.
  - **CONTEXT:** the condition that motivated it.
  - **EXPIRES IF:** the condition that would invalidate it.
- When the context that motivated a decision changes, review whether its test still holds.

## Scenario tests

Critical end-to-end flows have tests with the prefix `test_scenario_` that validate the interaction between several decisions. They capture the complexity that intent tests, one per decision, do not see.

## Relation to the lessons

A `test_intent_` is the firmest way to incorporate a lesson from `tasks/lessons.md`: when the test enforces it, the lesson is deleted from the list.
