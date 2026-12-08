---
name: one-off-operation
description: Use for one-off operational work that moves, copies or transforms data or provisions a machine (a migration, a bulk copy, a machine setup), when the source is not modified (or the destructive part has a simple backup) and the script will not be kept. Not for ordinary throwaway snippets.
---

# One-off operational task

Applies when both conditions are met:

- **(a)** the source is not modified, or the only destructive part is protected with a simple backup (renaming or copying the folder);
- **(b)** the script is not going to last or be reused.

The level is decided by (a) and (b), not by size: a 400-line operational script is still operational.

## What is done

- A short, direct script.
- No planner, no intent tests or scenario tests.
- No resumption, markers or `--redo`, unless there is a demonstrated need. If something fails, it is copied again.
- At most one blind reviewer, and only on the destructive part.

Before starting, state in one line the estimated cost (time and tokens) of this route and of the heavy route. It is information, not a limit.

## What protects is the final verification

1. Prior backup of everything destructive.
2. On finishing: counts and hashes on both sides, and `git status` in every repository involved.
3. Whatever does not match is listed, without summarizing it.

## When it stops being operational

It becomes Complex only if the destructive act has no simple backup, if it touches production or customer data, or if the script is going to be kept.
