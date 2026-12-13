# Root-cause tracing

A failure often shows up deep inside execution, far from where the bad input entered: a version-control repository initialised in the wrong folder, a file written somewhere unexpected, a database opened at the wrong path. The reflex is to patch the line that fails. That treats the symptom; the bad value is still produced upstream and will hurt again elsewhere.

**Principle:** walk backwards through the callers until you reach the first place the bad value was introduced, and fix it there.

## When to use it

- The error occurs deep in the code, not at an entry point.
- The stack trace is long.
- It is not clear where the invalid value came from.
- You need to know which test or which caller triggers the problem.

## Decision flow

1. Can you go one level further up the call chain? Do it.
2. At this level, ask: is this where the bad value originated? If not, go back to step 1.
3. Found the origin: fix it there. Then consider checks at the intermediate layers (`defense-in-depth.md`).
4. Only when the trail truly dead-ends (the value comes from outside anything you can see or change) is a fix at the symptom acceptable, and it is a fallback, not the goal. Say so when you report.

## Process

1. **Observe the symptom exactly.** The error text and where it shows: file, line, test name.
2. **Find the immediate cause.** The line that directly produces the failure.
3. **Ask who called it.** Write the call chain upward, one level per line.
4. **Look at the actual values at each level**, not just the parameter names. Note how a degenerate value is interpreted downstream: an empty string passed as a working directory is treated by some tools as "no directory given" (git's `-C ""`, for example), and the operation silently runs in the process's current directory, which during tests is usually the source tree. Other APIs reject it instead, so check what the one in the call chain does.
5. **Keep going until the original trigger.** Typical finding: a test read a fixture value at module load time, before the per-test setup had filled it in, so it captured an empty default.

## When manual tracing stalls: instrument

Add a temporary debug line just before the suspicious operation that prints:

- the key arguments, with their real values (quote them so an empty string is visible);
- the current working directory;
- the relevant environment variables;
- a timestamp, to order the events of several processes or runs;
- a stack trace captured without throwing. In JavaScript or TypeScript: `new Error().stack`. Other languages have an equivalent (Python `traceback.format_stack()`, for example).

Rules for the debug line:

- In tests, write straight to standard error (`console.error`, `sys.stderr`), not through the application's logger: the logger is often silenced during test runs.
- Log **before** the risky operation, not after it fails; by then the context may be gone.
- Start the line with a unique marker (for example `TRACE-WORKDIR:`) so you can run the suite capturing both output streams and filter for it (`... 2>&1 | grep TRACE-WORKDIR`).
- Read the captured stacks for test file names and line numbers, and look for a pattern: always the same test, always the same argument value?

Remove the debug line once the cause is fixed.

## Unknown test creates an unwanted file

If an artefact appears during a test run and you do not know which test creates it, use `find-polluter.sh` in this folder. It runs the test files one at a time, in sorted order, and stops at the first one after which the artefact exists. Delete the artefact first:

```bash
bash ./find-polluter.sh '.git' 'src/**/*.test.ts'
```

## Worked example

**Symptom:** after the test suite runs, a stray `.git` directory appears inside `packages/core/`, the source tree.

**Trace:**

1. `initRepository(dir)` runs `git -C <dir> init`. `dir` is `""`, and git takes an empty `-C` as "stay in the current directory", so the repository is created in `packages/core/`.
2. `initRepository` is called by `Workspace.create(options)`, which passes `options.root` unchanged.
3. `Workspace.create` is called by `createTestWorkspace(root)` in a test helper.
4. `createTestWorkspace` is called from `sync.test.ts` with `fixtures.tempRoot`.
5. `sync.test.ts` reads `fixtures.tempRoot` in a top-level `const`, at module load. The `beforeEach` that creates the temporary directory and sets `tempRoot` has not run yet, so the value is the initial `""`.

**Root cause:** the test captured a fixture value before setup assigned it, and every layer below accepted the empty string.

**Fix at the source:** move the read inside the test body, and make the fixture fail loudly if read too early: replace the plain field holding `""` with an accessor that throws `"tempRoot read before setup"` when the directory has not been created.

**Layers added afterwards** (see `defense-in-depth.md`): an entry check in `Workspace.create` that rejects an empty or missing root; a check in `initRepository` that rejects an empty directory argument; an environment guard that, under tests, refuses to initialise a repository outside the system temp directory; and a debug line before `git init` printing the directory, cwd and stack.

Outcome: the trace led to the test file, the stray directory no longer appears, and the same mistake in another test now fails immediately with a clear message instead of writing into the source tree.

## Rule

Do not fix only where the error appears. Trace back to the trigger and fix it there.
