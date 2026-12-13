# Defense in depth

Use this once the cause of a bug driven by invalid data has been found and fixed at its source (`root-cause-tracing.md`). The layers below come second: they are not a substitute for the root-cause fix, and a guard must never be used to hide a symptom whose cause is still unknown.

After a fix, one check feels like enough. It is not: another code path, a later refactor or a test mock can go around it.

**Principle:** validate at every layer the data passes through. The aim is to move from "this instance is fixed" to "this class of bug can no longer happen".

Different layers catch different things:

- entry checks catch most bad input;
- business-logic checks catch the edge cases that reach the operation by another route;
- environment guards stop what is dangerous only in a given context;
- debug logging explains what happened when everything else was bypassed.

## The four layers

### Layer 1: entry-point validation

Reject clearly invalid input at the public boundary, with an error that names the bad value.

```ts
export function createWorkspace(root: string): Workspace {
  if (typeof root !== "string" || root.trim() === "") {
    throw new Error(`createWorkspace: root must not be empty (got ${JSON.stringify(root)})`);
  }
  if (!fs.existsSync(root)) {
    throw new Error(`createWorkspace: root does not exist: ${root}`);
  }
  if (!fs.statSync(root).isDirectory()) {
    throw new Error(`createWorkspace: root is not a directory: ${root}`);
  }
  try {
    fs.accessSync(root, fs.constants.W_OK);
  } catch {
    throw new Error(`createWorkspace: root is not writable: ${root}`);
  }
  // ...
}
```

### Layer 2: business-logic validation

The function that performs the operation checks that the value makes sense for that operation, even though the entry point already checked.

```ts
function initRepository(dir: string): void {
  if (!dir) {
    throw new Error("initRepository: a target directory is required");
  }
  // ...
}
```

### Layer 3: environment guard

Refuse a dangerous operation in a specific context. Compare normalised, resolved absolute paths, never raw strings (`realpathSync.native` also expands Windows short names such as `RUNNER~1`). The target may not exist yet (`git init` creates it), so resolve its nearest existing ancestor and append the rest.

```ts
function realTarget(dir: string): string {
  let head = path.resolve(dir);
  const rest: string[] = [];
  while (!fs.existsSync(head) && path.dirname(head) !== head) {
    rest.unshift(path.basename(head));
    head = path.dirname(head);
  }
  return path.join(fs.realpathSync.native(head), ...rest);
}

function assertSafeUnderTest(dir: string): void {
  if (process.env.NODE_ENV !== "test") return;
  const target = realTarget(dir);
  const tmp = fs.realpathSync.native(os.tmpdir());
  const rel = path.relative(tmp, target);
  if (rel === ".." || rel.startsWith(".." + path.sep) || path.isAbsolute(rel)) {
    throw new Error(`refusing to write outside the temp directory during tests: ${target}`);
  }
}
```

### Layer 4: debug instrumentation

Just before the operation, record what forensics will need: arguments, cwd, stack.

```ts
console.error("TRACE-INIT:", { dir, cwd: process.cwd(), stack: new Error().stack });
```

## How to apply it

1. **Trace the data flow:** where the bad value originates and where it is used.
2. **List every checkpoint** the value passes between those two points.
3. **Add a check at each layer:** entry, business logic, environment, debug.
4. **Test each layer on its own.** Bypass layer 1 deliberately (call the inner function directly, or through a mock) and confirm that layer 2 still stops the value; do the same for the guard.

## Worked example

Scenario from `root-cause-tracing.md`: an empty directory string reaches a repository-initialisation call, which then runs in the source tree.

Data flow:

1. A test reads `fixtures.tempRoot` before setup, getting `""`.
2. The test passes it to `createWorkspace(root)`.
3. `createWorkspace` forwards it to `initRepository(dir)`.
4. `initRepository` runs `git -C "" init`, and git takes an empty `-C` as "stay in the current directory".

Fix at the source: the fixture accessor throws when read before setup. Then the layers:

- Layer 1 in `createWorkspace`: reject empty, missing, non-directory or read-only roots.
- Layer 2 in `initRepository`: reject an empty directory argument.
- Layer 3 in `initRepository`: under tests, refuse any directory outside the system temp directory.
- Layer 4 before `git init`: log directory, cwd and stack to standard error.

## Why every layer

In practice each layer earns its place, because each catches something the others miss: an alternative code path skips the entry check; a mock skips the business check; a platform-specific path edge case (symlinked temp folders, drive letters, case differences) is only caught by the environment guard; and the logging exposes structural misuse that no check was written for.

## Rule

Do not stop at one validation point. Fix at the source, then validate at every layer the data crosses.
