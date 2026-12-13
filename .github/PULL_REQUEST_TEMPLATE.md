<!-- Read CONTRIBUTING.md first. To report a vulnerability, do not open a pull request: see SECURITY.md. -->

## What this changes and why

<!-- One logical change. Link the issue if there is one. -->

## Behavior

<!-- What behaves differently after this change. If it touches instruction text (rules/, the plugins'
     agents, skills, commands or hooks.json, AGENTS.md, the root CLAUDE.md, SECURITY.md or
     docs/PROJECT_CLAUDE_TEMPLATE.md), say which agent behavior you intend to change: that text is
     instructions. -->

## Checklist

- [ ] One logical change, with tests that fail without it and pass with it.
- [ ] `python -m unittest discover -s tests/hooks` passes.
- [ ] `python -m unittest discover -s tests/installer` passes.
- [ ] `python -m unittest discover -s tests/package` passes.
- [ ] `claude plugin validate --strict .` passes.
- [ ] Instruction text and plugin files (the Markdown files under `rules/`, any file under `plugins/` or the root `.claude-plugin/`, hook scripts included, `AGENTS.md`, the root `CLAUDE.md`, `SECURITY.md`, `docs/PROJECT_CLAUDE_TEMPLATE.md`, and a `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or file of a `.claude` folder added or changed anywhere in the tree): the intended change of behavior is stated above, and `tests/package/instruction_manifest.json` was regenerated with `python tests/package/update_instruction_manifest.py` and is part of this pull request (or this does not touch them).
- [ ] Pinned text: every pin of `tests/package/instruction_pins.json` that this changes is named above with the reason, its new text is in that file in this pull request, and no required pin is removed (or this changes no pinned text: a sentence, or a range of a file).
- [ ] Command guard: no command flips from deny to allow, other than a false denial removed on purpose, named above and listed in `KNOWN_GAPS.md`; for a hardening item, it is a single item of `KNOWN_GAPS.md` and the differential run against the previous version is described above (or this does not touch the guard).
- [ ] Installer: it still runs no external program and touches only its own files; no intent test was weakened (or this does not touch the installer).
- [ ] No version bump: versions change only in a release.
- [ ] No private strings in files or commits: no names, e-mail addresses or machine paths, and no tool session trailers. (Suggestion, not a requirement: a GitHub no-reply author address keeps your e-mail out of the history.)
- [ ] Conventional commits in English; files are LF and UTF-8.
- [ ] Documentation updated where what a user sees or types changes.
- [ ] Third-party material, if any, is recorded in `NOTICE` with its license.
- [ ] I have the right to submit this contribution, and I license what I wrote under the Apache License 2.0, as `CONTRIBUTING.md` says in "License of contributions".
