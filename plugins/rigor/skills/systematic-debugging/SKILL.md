---
name: systematic-debugging
description: Use when a bug has resisted a first direct fix, or when its cause is still unclear after reading the failing output. Not for bugs whose cause is evident from the error.
---

# Systematic debugging

For the bug that does not yield at the first attempt. If the cause shows in the error, just fix it; this method is for when the first fix did not work or you do not know why it fails.

The central idea: a fix without a root cause is a bet. Each failed bet adds changes that contaminate the next measurement.

## 1. Find the cause before touching anything

- **Read the whole error**: message, trace, line numbers, codes. It often already states the cause.
- **Reproduce it reliably.** If you cannot trigger it at will, you do not understand it yet: gather more data instead of proposing a fix.
- **Look at what changed**: recent commits, dependencies, configuration, environment.
- **In systems with several parts**, instrument each boundary (what goes into and what comes out of each component) and run once to see at which one it breaks, before deciding where to look.
- **Follow the data backwards** from where the bad value shows up to where it originates. The fix goes at the origin, not at the symptom. Full technique in `root-cause-tracing.md`.

## 2. Compare with something that works

Look for similar code that does work in the same repository and list the differences, however small they seem. If you are following a reference pattern, read it in full.

## 3. One hypothesis at a time

- Write the hypothesis: "I think the cause is X because Y".
- Make the smallest change that puts it to the test. A single variable per attempt.
- If it is not confirmed, undo the change and form another. Do not stack fixes.

## 4. Fix with a test

- First the test that reproduces the failure, and check that it fails for the expected reason.
- Then the fix, at the root cause, with no improvements along the way.
- Run the verification and read its output before calling it solved.

For waits and race conditions in tests, `condition-based-waiting.md`. For adding validation in several layers once the cause is found, `defense-in-depth.md`. For locating which test pollutes another, `find-polluter.sh`.

## If you have three failed fixes

Stop. Three attempts that fail, each uncovering a problem in a different place, indicate that the fault is in the design and not in one line. Plan again: write down what you have measured, which hypotheses were refuted and which design assumption is in doubt, and report it before attempting a fourth fix.

## Signs that you are skipping the method

- Proposing a fix without having reproduced the failure.
- Changing several things at once "to see if it passes".
- "It is probably X" without having followed the data.
- Adding a retry, a fixed wait or a `try/catch` that hides the symptom.
