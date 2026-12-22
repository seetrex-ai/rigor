# Contributing to rigor

Thank you for considering a contribution. This file says how to propose a change and which rules are specific to this repository, each with its reason. By taking part you agree to the [code of conduct](CODE_OF_CONDUCT.md). To report a vulnerability, do not open an issue: follow [SECURITY.md](SECURITY.md). Before you open someone else's branch or repository with a coding agent, read its section [Using rigor with repositories you do not trust](SECURITY.md#using-rigor-with-repositories-you-do-not-trust).

## How to propose a change

1. For anything larger than a small fix, open an issue first (the "Change proposal" form) so that the direction is agreed before you write it.
2. Fork the repository and create a branch from `main`.
3. Make the change, with its tests, and run the checks below.
4. Open a pull request against `main` and fill in the template.

Nothing lands on `main` without a review by a maintainer. Maintainers may ask for changes, and may decline a change that does not fit the package; they will say why.

## What a pull request must contain

- One logical change. Unrelated changes go in separate pull requests.
- What the change is for and what it changes in behavior, in the description.
- Tests that fail without the change and pass with it. A decision that must not be undone by accident gets an intent test (`test_intent_*`).
- If the change touches instruction text, the regenerated instruction manifest and, when a pinned sentence or range changed, its updated pin, in the same pull request (see [Wording is behavior](#wording-is-behavior) and [The instruction manifest](#the-instruction-manifest)).
- The three suites and the validation passing (next section).
- Updated documentation (`README.md`, `AGENTS.md`, `docs/USER_GUIDE.md` and the other pages under `docs/`) when what a user sees or types changes.
- No version bump (see [Versions](#versions)).

## Running the checks

From the repository root. Python 3.8 or later, standard library only; on Windows the hook tests need Git for Windows (`bash`).

```
python -m unittest discover -s tests/hooks
python -m unittest discover -s tests/installer
python -m unittest discover -s tests/package
claude plugin validate --strict .
```

The last command needs the Claude Code CLI, but no account: it reads the manifests and changes nothing. CI runs the same checks on Windows and Ubuntu, and also validates the plugin folder and scans the history for secrets. The scan reads every file of every commit as text and ignores git attributes and diff drivers, so that a `.gitattributes` cannot hide content from it; for the same reason `tests/package` refuses a `.gitattributes` that sets anything but line endings. macOS is not checked on a pull request, unless it changes [`macos.yml`](.github/workflows/macos.yml): that workflow runs once a day on `main` and before each release. If your change can behave differently there (the launcher, paths, `bash`), say so in the pull request.

The tests never touch your real Claude Code configuration, and neither must you: to try `install.py` or a hook by hand, point `CLAUDE_CONFIG_DIR`, `HOME` and `USERPROFILE` at a temporary directory.

On a pull request, CI does not run the pull request's own `tests/package`: in a separate job it takes that folder from the base branch and runs those tests against the tree of the pull request ([`.github/workflows/ci.yml`](.github/workflows/ci.yml), job `package-tests-pr`). That job executes no code of the pull request (the tests read its files as text and its history through git) and receives no secret. Otherwise a pull request could weaken or delete the very test that would have failed it. The consequence for you: a change to `tests/package` takes effect only once it is on `main`, and the CI log of your pull request says so. Two files of that folder are the exception by design, and both are data, not code: the instruction manifest, `tests/package/instruction_manifest.json`, and the instruction pins, `tests/package/instruction_pins.json`, are taken from the pull request, because they have to describe the pull request's own instruction text ([below](#wording-is-behavior)). So the logic of the tests cannot be changed by a pull request, and the expected texts can, in a diff that a reviewer reads. The hook tests and the installer tests of your pull request do run, in another job, which decides nothing about the repository's own rules.

The package tests read the history and the list of files through git, in whatever working copy they are started in, and git reads that copy's own settings (`.git/config`), some of which name a program that git then starts. So every git call of `tests/package` is made with the settings that start a program switched off (`GIT_SAFE`, the same tuple in each test file that calls git), and `test_intent_git_is_called_with_the_settings_that_start_a_program_switched_off` holds them to it.

## For maintainers: reviewing a pull request from outside

A pull request is code nobody has reviewed yet, and its tests are part of that code.

- **Review it in a disposable environment:** a container or a VM without your credentials and without network. Running the tests of a pull request runs its code with your permissions. Outside such an environment, review by reading only. The reasons are in [SECURITY.md, "Using rigor with repositories you do not trust"](SECURITY.md#using-rigor-with-repositories-you-do-not-trust).
- **The package tests come from the base branch, not from the pull request.** CI already does this. When you run them yourself, take `main`'s copy of `tests/package` and run it against the branch in a throwaway working copy, keeping the branch's own `instruction_manifest.json` and `instruction_pins.json`; the commands are in [RELEASING.md](RELEASING.md#one-time-repository-setup).
- **Read every change to the two instruction data files.** A pull request that changes `tests/package/instruction_manifest.json` changes text an agent obeys, and one that changes `tests/package/instruction_pins.json` changes a sentence or a paragraph the rules depend on, or what is pinned at all. For each file whose hash changed, read the change of that file, and for each pin that changed, read its old and its new text in the diff, against the "Project files" rule of [`rules/rigor-core.md`](rules/rigor-core.md#decisions). CI passes a pull request that weakens a pinned sentence and updates both files: the two files show that instruction text changed, they do not judge the change, and you do ([below](#wording-is-behavior)).
- **Never run a pull request's `tests/package` with `RIGOR_FORBIDDEN_STRINGS` in the environment.** Those tests receive the whole list, and a changed test could print it or send it elsewhere. Export the list only on `main` after merging, or with `main`'s copy of the tests.
- **Do not tell the agent that a contributor's branch is your own project.** That statement is what lets a project's rituals run as written, its code run without the agent asking first, and its `CLAUDE.md` loosen a default. A reviewer of such a branch is briefed with `execution: read-only`, unless it runs in the disposable environment of the first point.

## Rules specific to this repository

### Wording is behavior

The text under `rules/` and under `plugins/rigor/agents`, `plugins/rigor/skills` and `plugins/rigor/commands` is not documentation: it is instructions that an agent obeys. So are `AGENTS.md`, the root `CLAUDE.md` that imports it, the template in `docs/PROJECT_CLAUDE_TEMPLATE.md` (people copy it into their projects) and the section of `SECURITY.md` on repositories you do not trust (it states what the rules promise). A change of wording there is a change of behavior, even when it reads like a copy edit.

A pull request that touches those files must say which behavior it intends to change (or state that it intends none, and why the new wording cannot be read differently). Keep such changes small, so that a reviewer can judge each sentence.

Instruction text is pinned word for word. The checks are in `tests/package/test_rule_text.py`, which holds logic only; the pinned texts are data, in `tests/package/instruction_pins.json`, where each pin has an ID (such as `core.never_trivial`), the file it is about, what locates it and its text. A pin is of one of two main kinds:

- a **sentence**, found by its `anchor`, the words it begins with. It guards that sentence and says nothing of the text next to it: a sentence added after it passes;
- a **range** (kind `paragraph`), the text of the file between two anchors, `start` and `end`. Either may be `null`, the beginning or the end of the file, and both `null` pin a whole file. A range is compared whole, so a sentence added anywhere inside it fails. Two ranges leave no gap when the `end` of one is the `start` of the next: the core rules are pinned that way, section by section, and the other rule file, the commands, the agents and the `SKILL.md` of every skill, `AGENTS.md`, `SECURITY.md` and the project template are covered from their first line to their last. "How to pin a range", at the top of `test_rule_text.py`, says how to write one.

Two further kinds are narrower: a `fragment`, a passage that must be in its file exactly once, and the texts the continuity hook builds, read from its source.

Changing a pinned text fails the suite until its pin is changed with it, and the failure shows the pinned text, the text found and where they part.

A change to instruction text lands in one pull request, in these steps. Edit the text. If a pinned sentence or range changed, update its pin in `instruction_pins.json` to the new text: by hand, or with `python tests/package/update_instruction_manifest.py --accept-pins <pin ID>`, which rewrites the pins you name and no other. The script finds a pin by its anchors and never moves one: if your change touches the words of an anchor (the beginning of a pinned sentence, a heading that starts or ends a range), correct the `anchor`, `start` or `end` by hand first. A sentence usually lies in more than one pin, its own and the range around it; the script prints each one that no longer matches. Run `python tests/package/update_instruction_manifest.py`: it regenerates the manifest and prints every pin that still does not match, and every control (an edit, listed in the same file, that a pin must catch) that no longer applies to the new text; it never rewrites a pin on its own. Commit the two data files with the change. The pull request then passes CI, which takes those two files from the pull request, and the reviewer reads their diff against the "Project files" rule of [`rules/rigor-core.md`](rules/rigor-core.md#decisions): the diff of the pins shows the old and the new wording of every pinned text that moved. Nothing in the tests judges whether a rewording is safe. A pull request that weakens a pinned sentence and updates both files passes CI, and the review of that diff is what decides; so say in the pull request which pinned text moves and why.

What a pull request cannot change is the logic, because `test_rule_text.py` comes from the base branch: the list of pin IDs that must exist (`REQUIRED_PINS`), the kind of each and the file it is about, the minimum length of a pinned text, and the checks that compare one text of the project with another. A pull request that removes a required pin, empties the pins file or points a pin at another file fails. A change to that logic takes effect for pull requests only once it is on `main`; that includes the few checks that still hold a short marker of their own (the name of the rule, the name of a field of a brief, a count), so a rewording that trips one of them needs that check changed on `main` first. A new pin is the case to know, and it also lands in one pull request: add its entry to `instruction_pins.json` and its ID to `REQUIRED_PINS`. That pull request is judged by `main`'s list, which does not know the new ID; the new entry is not refused for that, it is compared with the text like every other entry, and the pull request passes if the text matches. Once it is merged, `main`'s list holds the ID and no later pull request can drop the pin. Only what needs new code to be checked (a new kind of pin, a new list) takes two pull requests: `main`'s logic refuses data it cannot check, so the code lands first and the data after.

### The instruction manifest

`tests/package/instruction_manifest.json` holds the SHA-256, whole, of every file of these places: the Markdown files under `rules/`; every file under `plugins/` and under the root `.claude-plugin/`, whatever its type (each `plugin.json`, the catalog `marketplace.json`, the agents, the commands, the skills, `hooks.json`, the launcher, the hook scripts, `KNOWN_GAPS.md`); `AGENTS.md`, the root `CLAUDE.md`, `SECURITY.md` and `docs/PROJECT_CLAUDE_TEMPLATE.md`; and, wherever it is in the tree, a file named `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md` or `.mcp.json` and every file under a folder named `.claude`. The one exclusion is a `.pyc` file directly inside a `__pycache__` folder. The exact definition is `manifest_covers` in `tests/package/test_rule_text.py`. `test_intent_instruction_files_match_manifest` fails when a listed file changed, when a new file of those places is not listed and when a listed file is gone. The pins of the previous section each guard one sentence or one range; text added outside every pin passes them (a file that no range covers, such as a hook script, `KNOWN_GAPS.md` or a `plugin.json`), and the manifest is what makes it visible.

So a change to any of those files comes with a regenerated manifest, in the same pull request. That includes a change to a hook script and a version bump, which changes the `plugin.json` and the catalog:

```
python tests/package/update_instruction_manifest.py
```

The script rewrites the manifest from the files as they are and prints what changed, and then every pin of `instruction_pins.json` that the files no longer match. It does not judge anything, and neither does the test: the manifest exists so that a change to instruction text cannot land unseen. A reviewer reads each changed file against the "Project files" rule of [`rules/rigor-core.md`](rules/rigor-core.md#decisions) (project text can add to what needs the user, never take anything off it) before approving. On a pull request CI runs `main`'s tests with the pull request's manifest and pins, so a pull request that changes instruction text without regenerating the manifest fails, one that changes a pinned sentence without updating its pin fails on that pin, and one that updates both shows the changed hashes and the changed wording in its diff.

The test reads the files of your working copy, tracked or not. A stray untracked file under `plugins/` (an editor backup, a note) or a `.claude/` folder in the clone (a tool's local settings, for example) is a file of those places that the manifest does not list, so the test fails locally until the file is removed; do not regenerate the manifest with such a file in place, or it is listed. The compiled copies Python leaves in a `__pycache__` folder next to a hook are the exclusion above and do not count.

### What a plugin is made of

The manifest shows that a file of a plugin changed; `tests/package/test_repo_hygiene.py` also holds lists of what a plugin of this repository may be made of, and refuses what is not on them:

- the keys of a `plugin.json` (`PLUGIN_KEYS`: `name`, `version`, `description`, `author` and `license`, each with the type of its value) and of the catalog (`CATALOG_KEYS`, `ENTRY_KEYS`, `SOURCE_KEYS`);
- the folders of a plugin (`PLUGIN_FOLDERS`: `.claude-plugin`, `agents`, `commands`, `hooks`, `skills`), with nothing else at its top, only `plugin.json` in `.claude-plugin`, only Markdown files directly in `agents` and `commands`, and a `SKILL.md` in every folder of `skills`. In `hooks` no folder is accepted, with one exception: a `__pycache__` that holds nothing but `.pyc` files, which Python writes there when the hook tests run (git ignores it, and a tracked one is refused by another test);
- the whole content of each `hooks.json`. It must be, value for value, what `REGISTERED_HOOKS` gives for that plugin: one line per hook with its event, its matcher and its script, in the order of the file, each started by the command of `HOOK_LAUNCH` (the launcher `run-python.sh` and a script directly in the plugin's own `hooks` folder), with the timeout of `HOOK_TIMEOUT` and the `onFailure` of `HOOK_ON_FAILURE`. A plugin with no line in `REGISTERED_HOOKS` has no `hooks.json`. So a new hook, a hook taken out, another matcher, a longer timeout or another `onFailure` is a failing test, not only a changed hash;
- the launcher. The `run-python.sh` of every plugin that has a `hooks` folder is, byte for byte, the text held in the test file (`LAUNCHER_TEXT`): it is the one program a plugin starts that is not a hook, and it runs before each of them;
- the modules a hook imports (`ALLOWED_MODULES`) and the names it takes from each of them (`MODULE_ATTRIBUTES`): a module is written only as `<module>.<name>`, or `getattr(<module>, "<name>", ...)`, with a name listed for that module, never under another name or as a value. A hook names no built-in but those of `ALLOWED_BUILTINS`, and reads no attribute of an object that is not a module but those of `OBJECT_ATTRIBUTES`. Every name that begins with `co_`, `f_`, `tb_`, `gi_`, `cr_` or `ag_` (the attributes of code objects, frames, tracebacks and generators) is refused, as an attribute, in `getattr` and as the name of a keyword argument;
- the block at the top of an agent, a command and a `SKILL.md` (`FRONTMATTER_KEYS`: `name`, `description` and `tools` for an agent, `description` for a command, `name` and `description` for a skill, all of them required), and the tools of an agent, which are exactly `AGENT_TOOLS` (`Read, Grep, Glob, Bash`);
- three forms in the text of an agent, a command or a `SKILL.md` that, by Claude Code's documentation, act when the text is loaded (`TEXT_INJECTIONS`): an exclamation mark followed by a backquote, a fenced block opened with an exclamation mark, and an at sign before a path. Whether each form is expanded in each kind of file was not measured; all three are refused.

Those lists are test code, and on a pull request the test code comes from the base branch. So changing any of them takes two pull requests: a new `plugin.json` key, a new folder of a plugin, a hook added, removed or registered differently, a change to the launcher, a new import in a hook or a new name taken from a module, a new built-in or a new object attribute in a hook, a new key in a top block, other tools for an agent. The first pull request changes the list and lands on `main`, read for what it lets a plugin do; the second makes the change itself. In a single pull request the change fails, because `main`'s lists do not know it yet.

That holds for the ways named in those lists and for no other. The check of the hooks reads their syntax: it knows a module only by the name its import gives it and an object only by what is written after its dot, and it does not follow a value. It is an aid to the person who reviews a change to a hook, not a proof and not a guarantee that a hook starts no program; what makes every change to a hook visible is its hash in the manifest, and the reviewer reads the change itself. What the text of an agent, a command or a skill tells the model to do is instruction text, which these tests do not judge: the manifest shows that it changed, and the pins hold its wording.

### The command guard may only deny or ask

`command_guard.py` reads commands with an approximate idea of shell syntax. An approximate analysis is safe as a reason to deny, or to ask the person to confirm, and unsafe as a reason to allow, so no change may make the guard allow a command that the previous version denied; the one exception is a false denial that a change removes on purpose, which `KNOWN_GAPS.md` then lists under its hardening rules. And the guard reads the text of the command and nothing else: no change may make it start a program (git included) or look into the repository or the folder a command names, which `tests/package` pins (`test_intent_hooks_start_no_process`). The design principle, why the git commands that discard uncommitted changes, delete untracked files or drop a stash are asked and not denied, the known gaps and the hardening rules are in [`plugins/rigor/hooks/KNOWN_GAPS.md`](plugins/rigor/hooks/KNOWN_GAPS.md).

For a hardening change:

- the gap is one that is closed: a regression, or a spelling with evidence that an agent writes it in ordinary work, with no intention of getting past the guard. Put the evidence in the pull request, without private data. A new spelling without it is welcome as an addition to `KNOWN_GAPS.md`, whose hardening rules give the reason;
- one item of the known-gaps list per pull request, with its own tests, so that each one can be reviewed and reverted alone;
- a differential run against the previous version of the guard, over generated and hand-written commands for both the Bash and the PowerShell tool, showing that no command flips from deny to allow, other than the false denials the change removes on purpose. Put the method and the counts in the pull request, name each command that flips, and list it in `KNOWN_GAPS.md`;
- the hook stays fast on hostile input (deeply nested or very long commands). A command it cannot analyse is asked or denied (rule 8), never allowed in silence; the hook itself still fails open on malformed hook input and on an error outside the analysis of a command. A hook that cannot be started (no `bash`, no Python 3.8 or later) or that exceeds its timeout is not the hook failing open: `hooks.json` declares `"onFailure": "continue"` for it, so the call passes, judged by no rule. So the guard has a deadline of its own (`ANSWER_BY`, at most half that timeout): a second thread answers with rule 8 for an analysis that is not over by then. A second thread cannot run while one call of Python lasts, so no regular expression of the guard may take more than linear time on a long run of characters. The deadline runs only in the process the hook starts, never where the file is imported; exactly one of the two threads answers; and no change may raise the deadline past half the timeout or let a command that ran out of time pass in silence (`tests/hooks/test_guard_deadline.py`).

### The agent caps may only ask or remind

`agent_caps.py` runs before every tool call. It holds the cap of three review rounds by asking the person to confirm, and the handover of a long subagent by a reminder in that subagent's context. No change may make it deny a call, stop a subagent or start a program, and on any error of its own it lets the call through. The intent tests in `tests/hooks` pin those decisions (`test_intent_a_round_beyond_the_cap_asks_and_never_denies`, `test_intent_the_call_cap_never_denies_a_tool`, `test_intent_agent_caps_run_in_the_main_plugin_for_every_tool`). Because it runs on every call, of any tool, it must stay cheap: what it costs per call is stated in [What is in the box](docs/COMPONENTS.md#hooks), and a change that makes it slower says by how much.

### The installer stays inside its own files

`install.py` runs on a person's configuration directory. It never runs an external program (not `claude`, not `git`, nothing), and it never writes, overwrites or deletes a file that its manifest does not prove to be its own. The intent tests in `tests/installer` pin both decisions; a change that needs to weaken one of those tests will not be accepted.

The package ships no settings file.

### Versions

`rules/VERSION`, the `plugin.json` and the plugin entry of `.claude-plugin/marketplace.json` must hold the same version (`test_intent_versions_agree`). The version is what the rules and the plugin are compared by, and for a plugin installed into Claude Code's cache (what a pinned catalog gives) a user gets a new copy only when it changes; before the release 0.2.0, when the catalog used relative paths, a plugin read from a marketplace added from a local folder followed the files of that folder whatever the version said. So the version is bumped by maintainers, at release time, and never in a contribution. See [RELEASING.md](RELEASING.md).

### No private strings

Nothing that identifies a person, a company, a machine or another project: no names, no e-mail addresses, no user-profile or home-directory paths with a real user name. The files and the whole commit history are published, and history cannot be corrected without rewriting it. `tests/package` checks both, which has two consequences for your commits:

- commit messages carry no session trailers from tools;
- commit messages carry no e-mail address other than a no-reply one, which rules out a trailer that quotes a mailbox.

The author e-mail of a commit is yours to choose: the check does not hold it to any form. It is published with the commit, though, and cannot be removed later, so to keep your address out of the history you may commit with GitHub's per-account no-reply address (`<id>+<login>@users.noreply.github.com`; enable "Keep my email addresses private" and set it with `git config user.email` in your clone).

Maintainers keep an additional list of forbidden strings in a repository secret. CI uses that secret only on a push to `main`: no job of a pull request receives it, from a fork or from a branch of this repository, so that part of the check is skipped there (the CI log says so) and a maintainer runs it before merging, with `main`'s copy of the tests ([above](#for-maintainers-reviewing-a-pull-request-from-outside)).

### Commits

[Conventional commits](https://www.conventionalcommits.org/) in English: `type(scope): description`, with the types `feat`, `fix`, `refactor`, `test`, `docs` and `chore`. One commit per logical change. Files use LF line endings and UTF-8, and all text is in English, because the package is read by agents and by people in many languages and one language keeps it reviewable.

## License of contributions

The repository is under the [Functional Source License, version 1.1, with the Apache License 2.0 as its future license](LICENSE) (FSL-1.1-ALv2). Contributions are accepted under another license: you license what you write and submit under the [Apache License, version 2.0](https://www.apache.org/licenses/LICENSE-2.0), to the licensor named in [`LICENSE`](LICENSE) and to everyone who receives the project. That license lets the licensor include your contribution in the project and distribute it under the FSL-1.1-ALv2, under the Apache License 2.0 that each version later becomes available under, and under other terms, a commercial license included, on the conditions the Apache License sets, such as keeping its notices; it also carries a patent license from you for your contribution. You keep the copyright of what you submit. By opening a pull request, and by ticking the last box of its template, you confirm that you wrote the contribution or otherwise have the right to submit it under the Apache License 2.0.

Material that comes from a third party (text, code, a skill adapted from another project) is not part of that grant: it stays under its own license. It is accepted only if its license allows redistributing it within the project on all of those terms (a permissive license such as MIT, BSD or Apache 2.0 does, on the conditions it sets, such as keeping its notices), and the pull request must record it in [`NOTICE`](NOTICE): which files, where they come from, and the license notice.
