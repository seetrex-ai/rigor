# Condition-based waiting

Flaky tests often sleep for a fixed time and hope an asynchronous action has finished by then. That is a race: it passes on a fast machine and fails under load, in CI, or when tests run in parallel.

**Principle:** wait for the condition you actually depend on, not for a guessed duration.

## When to use it

- A test contains a fixed sleep or timer (`setTimeout`, `sleep`, `time.sleep`, `Thread.sleep`, and similar).
- A test passes sometimes and fails other times.
- Tests time out when run in parallel.
- Any test that waits for an asynchronous operation to complete.

## When not to use it

When the test is about timing itself (debounce, throttle, interval behaviour), a fixed delay may be legitimate. Write down why that number.

Decision:

1. Does the test sleep for a fixed time? If not, nothing to do.
2. Is the test checking timing behaviour? If yes, keep the delay and document its reason. If no, replace it with a condition wait.

## Before and after

```ts
// Before: guesses how long the job takes
queue.submit(job);
await new Promise((r) => setTimeout(r, 50));
expect(queue.completed()).toContain(job.id);

// After: waits until the job is actually done
queue.submit(job);
await waitFor(() => queue.completed().includes(job.id), `job ${job.id} completed`);
expect(queue.completed()).toContain(job.id);
```

## Typical conditions

| Waiting for | Condition |
|---|---|
| An event of a kind | `() => bus.events().find((e) => e.type === "saved")` |
| A state machine state | `() => machine.state === "idle"` |
| At least N items | `() => inbox.messages().length >= 3` |
| A file to exist | `() => fs.existsSync(outputPath)` |
| A compound condition | `() => server.ready && server.connections() > 0` |

## Generic helper

```ts
export async function waitFor<T>(
  condition: () => T | undefined | null | false,
  description: string,
  timeoutMs = 5000,
): Promise<T> {
  const start = Date.now();
  for (;;) {
    const result = condition();
    if (result) return result;
    if (Date.now() - start > timeoutMs) {
      throw new Error(`Timed out after ${timeoutMs} ms waiting for: ${description}`);
    }
    await new Promise((r) => setTimeout(r, 10));
  }
}
```

The description is required: it is the only thing that makes a timeout message readable. The condition is evaluated immediately, then about every 10 ms, and its truthy value is returned so the test can use it.

For a complete implementation with domain-specific helpers (wait for an event of a kind, for N events of a kind, for an event matching a predicate), see `condition-based-waiting-example.ts` in this folder.

## Common mistakes

| Mistake | Fix |
|---|---|
| Polling too often (every 1 ms) wastes CPU and slows the code under test | Poll about every 10 ms |
| No timeout: the loop never ends if the condition never holds | Always time out, with a message naming what was awaited |
| Stale data: state read once before the loop | Re-read fresh state inside the condition, on every iteration |

## When a fixed delay is correct

Example: a component emits a progress tick on a known fixed period, and the test must observe two ticks. Then:

1. First wait for the triggering condition (the component has started), with a condition wait.
2. Then wait a duration derived from the known period (for example two periods plus a margin), not a guess.
3. Comment why that number.

```ts
await waitFor(() => reporter.started, "reporter started");
// Two ticks of the 100 ms reporting period, plus margin for scheduling.
await new Promise((r) => setTimeout(r, 2 * REPORT_PERIOD_MS + 20));
expect(reporter.ticks()).toBeGreaterThanOrEqual(2);
```

Waiting on conditions removes this class of flakiness, and usually makes suites faster too, because tests no longer over-sleep to be safe.
