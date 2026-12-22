<h1 align="center">
  <img src="docs/assets/banner.svg" width="100%" alt="rigor: a working method for Claude Code. Classify by risk, plan with an independent agent, build with tests, blind review with evidence, done when proven.">
</h1>

[![ci](https://github.com/seetrex-ai/rigor/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/seetrex-ai/rigor/actions/workflows/ci.yml?query=branch%3Amain) [![license: FSL-1.1-ALv2](https://img.shields.io/badge/license-FSL--1.1--ALv2-blue)](LICENSE) [![version: 0.7.0](https://img.shields.io/badge/version-0.7.0-blue)](rules/VERSION)

**rigor is a working method for Claude Code, packaged so that it installs in minutes.** It is for people who let a coding agent do real work and want that work planned, reviewed and proven in proportion to its risk, and not more.

**rigor trades speed and tokens for reliability:** an agent's work is checked by someone who did not write it, and nothing is called done until it is shown to work. Concretely:

- a change to logic is reviewed by an agent that did not write it, unless it is one-off operational work, touches only paths your project declares always trivial, or you ask for a lower level;
- a Critical or Important review finding counts only with executable evidence (a failing test, a mutant the suite does not detect, or a reproduction); a Minor one is noted as debt;
- a task is not done until it is shown to work, and a claim without a measurement is labeled as a hypothesis;
- irreversible acts wait for your word.

Strong guarantees, on any plan, with no additional payments. The guarantees are the method's process and the command guard's deterministic rules, not a promise about results; they run on what Claude Code already costs you (your subscription's quota or your API usage), and rigor adds no payment of its own, though it uses more of that quota or usage.

The aim is fewer errors, caught earlier; it is not a promise of none. The price is time and tokens: see [What it costs](#what-it-costs).

**It is not a paper design.** The method is its author's own Claude Code configuration, in daily use on real projects since October 2026; this package is that configuration rewritten so that others can install it. The package is built under its own rules: release 0.2.1 exists because a blind reviewer reproduced, with git, a way round the push rule of 0.2.0, and in its three rounds of blind review every finding rated Important was fixed before the tag was made. Since 2026-12-08 the author no longer runs the private configuration: their machine runs this package, installed from the public repository as [Install](#install) describes. Two limits, said plainly: that use of the package as published is recent, and the rules it added for sharing (which projects are yours, which remotes are named) have less use behind them than the rest; and use is not a measurement. The only numbers published are under [What it costs](#what-it-costs).

**Short of time?** [rigor in 60 seconds](docs/IN_60_SECONDS.md) is the whole method on one screen.

[Quick start](#quick-start) · [See it at work](#see-it-at-work) · [Why](#why) · [What it costs](#what-it-costs) · [How it works](#how-it-works) · [Install](#install) · [Documentation](#documentation)

## Quick start

You need Claude Code, Python 3.8 or later and, on Windows, Git for Windows ([requirements](#requirements-and-compatibility)).

There are two steps, and each gives one half of the package.

**1. The rule files**, which are the method itself. They are installed from a clone, because no plugin command can deliver them:

```
git clone https://github.com/seetrex-ai/rigor
cd rigor
python install.py
python install.py install
```

`python install.py` on its own is a dry run: it prints the plan and writes nothing. `python install.py install` copies two rule files into your Claude Code configuration. On Linux and macOS the interpreter may be called `python3`.

**2. The plugin**: the agents, the skills, the commands and the hooks. It is installed straight from GitHub:

```
claude plugin marketplace add seetrex-ai/rigor
claude plugin install rigor@rigor --scope user
```

Claude Code installs the plugin into its own cache at the released version, so the plugin does not depend on your clone (measured with Claude Code 2.1.339 on Windows: [Install](#install)). `install.py` ends by printing these two commands and, after them, the first one in another form, with the path of your folder: that form is for a machine that cannot reach GitHub, and it ties the marketplace to that folder. Use one form or the other, not both.

You need both steps. With the plugin and without the rule files, the plugin warns at session start that the method is not in force; the rule files alone bring no agents, skills, commands or hooks.

**3. Declare your own projects, or the agent will ask before running anything in them.** Paste this into your user-level `CLAUDE.md` (`~/.claude/CLAUDE.md` by default), with your own folders in place of the example:

```markdown
## My projects

These projects are my own:

- `~/code/my-app`
  - you may push to `origin`
```

That holds until you remove it; saying it in the conversation ("This project is mine") holds for that session. Those are the two ways the rules accept, and nobody writes the declaration for you: neither the installer nor the agent. Until you have said it, in that project the agent runs no command because a project file asks for it (the Start ritual's `git status` and tests included): it shows you the commands and waits for your go-ahead; and before it first runs the project's own code in a session, even for a task you asked for, it says so once and waits. The indented line names the remote the agent may push to in that project without asking; leave it out and the agent asks before each push, until you name a remote for that project, there or in the conversation ("you can push to origin"); nothing in a project's own files counts as naming one. Name a project by its local folder path, and only when it is yours: [Telling the agent that a project is yours](docs/USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).

Then start a **new** Claude Code session and [verify the installation](#verify-the-installation).

### Or let your agent install it

Open the repository folder with a coding agent and paste this:

```
Install the rigor package from this folder for me. Follow AGENTS.md exactly.
First run "python install.py plan install" and show me its full output.
If it reports any CONFLICT, NOTE or WARNING, stop and ask me: do not delete, move or
edit any file. If it reports none, go on with "python install.py install".
Do not edit my CLAUDE.md or my settings.json.
Do not install the optional personal preferences file: tell me
what it is and I will ask for it by name if I want it.
When you finish, tell me what was written, the exit code of each command, and that I
must start a new Claude Code session to see the plugin.
```

[`AGENTS.md`](AGENTS.md) holds the exact sequence, the meaning of each exit code and what an agent must never do. By it, an agent asked to install goes from the plan to the installation without waiting when the plan shows no `CONFLICT`, `NOTE` or `WARNING`; it may read your user-level `CLAUDE.md` to quote the passages that overlap with the rules, but it edits that file only after you approve the exact change; and "install everything" does not include the optional personal preferences file. Claude Code loads it by itself when it is started in this folder, through the repository's own `CLAUDE.md`, which is a project file of this repository and is not installed anywhere.

## See it at work

Both blocks are **illustrations written from the rules, not recordings of a session**: the project, the file names and the numbers are made up; the steps are the ones the rules require.

**A standard task, from request to close.**

```text
YOU       The last page of search results is empty when the number of results is an
          exact multiple of the page size. Fix it.

AGENT     Level: Standard. A logic fix inside one component; a revert undoes it.
          The change must satisfy:
            1. page_count(40, size=20) is 2, not 3.
            2. page_count(41, size=20) is still 3.
            3. The existing pagination tests stay green.

          Changed search/paging.py: page_count rounds up instead of adding one.
          Added test_exact_multiple and test_one_over. Ran the suite: 212 passed.
          Review round 1 of 3: one blind reviewer, light mode. It receives the diff
          and the three lines above, nothing else.

REVIEWER  [C-1] search/paging.py:22 — a search with no results now fails
            ORIGIN:        introduced
            REPRODUCTION:  page_count(0, size=20) returns 0, and get_page([], page=1)
                           raises IndexError. Before the diff it returned an empty page.
            FIX:           keep one empty page when there are no results.
          Refuted: an off-by-one with size=1 (suspected it, ran it, it is correct).
          Count: 1 Critical, 0 Important, 0 Minor.        Verdict: NOT APPROVED

AGENT     Ran the reproduction: IndexError, as reported. The finding is confirmed.
          Fixed it and added test_no_results. Ran the suite: 213 passed.
          Review round 2 of 3, a new reviewer · confirmed Critical: 1 → 0.
          Count: 0 Critical, 0 Important, 1 Minor.        Verdict: APPROVED
          Closed. Measured: 213 tests pass, and the reproduction of C-1 now returns
          an empty page. Not measured, so a hypothesis: a page size of 0, which no
          test covers. Debt: 1 Minor (the name `n` in page_count).
```

<sub>Rules behind each step: the level in one line and what a standard task takes ([`rigor-core.md`, "How much process a task takes"](rules/rigor-core.md#how-much-process-a-task-takes)); the requirement lines written first, the proof before "done", the blind reviewer, the evidence checked by the author and a new agent per round ([`rigor-core.md`, "Workflow"](rules/rigor-core.md#workflow)); the report format ([`blind-reviewer.md`, section 4](plugins/rigor/agents/blind-reviewer.md#4-report-format)); the round count kept in view ([`adversarial-review`, "Rounds"](plugins/rigor/skills/adversarial-review/SKILL.md#rounds)).</sub>

**A review that does not converge: the trend stop.**

```text
AGENT     Review round 2 of 3 · confirmed Critical: 2 → 2. Trend stop: I fix nothing more.
          Rounds:   round 1: 2 Critical, 1 Important · round 2: 2 Critical, 0 Important
          Open:     [C-1] two workers can claim the same job
                          (failing test: test_claim_is_exclusive)
                    [C-2] a retried job keeps its old lease
                          (mutant: lease reset removed, suite stays green)
          Disputed: the specification says "a failed job is retried" and does not say
                    who holds the lease meanwhile. Proposal: the retry releases it first.
          The task stays open until you choose:
            1. accept the result as it is, with the open findings recorded as debt;
            2. reduce the scope to the part that passed, and verify the reduced result;
            3. explicitly authorize one more round;
            4. revert the change.

YOU       Option 2: deliver the queue without retries.
```

<sub>Rules: the trend stop, the escalation and its four options ([`rigor-core.md`, "Workflow"](rules/rigor-core.md#workflow), under "Adversarial review"); what the report to you includes ([`adversarial-review`, "On stopping"](plugins/rigor/skills/adversarial-review/SKILL.md#on-stopping)).</sub>

What you type and what you see day to day is in the [user guide](docs/USER_GUIDE.md).

## Why

| Problem | What answers it |
|---|---|
| Work is declared done without proof. | A task is not finished until it is shown to work. A claim without a measurement is a hypothesis and is labeled as one. |
| The agent reviews its own work. | Whoever implements does not review: `rigor:blind-reviewer` receives only the diff, the specification, the angle, the mode and a field that says whether it may run code from the tree. |
| Review loops never converge. | A finding counts only with executable evidence; 3 rounds at most, unless you explicitly authorize one more; a trend stop that escalates to you when a round brings at least one confirmed Critical finding and no fewer than the round before. |
| Process is applied to everything, or to nothing. | Four task levels decided by risk, not by size. Most day-to-day tasks are trivial or standard. |
| The plan justifies the solution the session already had in mind. | In complex tasks `rigor:planner` writes the plan from the specification and the measured facts only. |
| Context is lost between sessions and after a compaction. | `tasks/CONTINUITY.md` per project, and a hook that points the model at it and hands it the seal, as data, when a session starts, is resumed, is cleared or is compacted. |
| An agent deletes or overwrites what it should not. | A guard hook that denies a small set of destructive commands, asks you to confirm the git commands that discard uncommitted changes, delete untracked files or drop a stash, any command it could not analyse, and merging or approving a pull request or turning on its auto-merge, and logs what it answered. |

## What it costs

rigor spends more time and more tokens than an agent working without it, and it does not try to reduce them.

- **What you pay.** An independent reviewer on every change to logic (two on a complex task) and, on complex tasks, a planner: each is a separate agent, so more time and more tokens. What each level takes, with its exceptions, is in [The four task levels](#the-four-task-levels). And one of the plugin's hooks, the agent caps, runs before every tool call: one more process (bash and Python) per call, about 130 ms measured on Windows.
- **What you do not pay.** Trivial changes and questions carry no added process: no plan and no reviewer.
- **Who it is not for.** If your priority is spending fewer tokens, this package is not for you.

One measurement, to show the size of the difference. It is a single run per cell on a toy repository, not a benchmark: one run cannot show how much the numbers vary, and nothing here says how they carry over to a real codebase.

| Task | With the method | Without rules |
|---|---|---|
| Typo, rename, question | No added process, about 35 s | Not tested |
| Fixing a bug | 213 s, 14 tests, a reviewer that found a real gap | 46 s, 12 tests, no review |
| Refactoring authentication code | 415 s, 27 tests, three gaps found | 31 s, no new tests, no review |

What the method does avoid is spending that buys no quality:

- **No process on trivial work.** A trivial task takes no plan and no reviewer, and the rules tell the agent not to delegate out of habit, because every handoff loses detail.
- **A cap of three review rounds.** There is no fourth round unless you explicitly authorize one. A hook of the plugin holds the cap by asking: when a review labeled as round 4 or later is launched, Claude Code asks you to confirm, and approving that prompt is the authorization (what has been measured of that prompt: [user guide, section 9](docs/USER_GUIDE.md#9-subagents-and-long-work)).
- **A trend stop.** When a round brings at least one confirmed Critical finding and no fewer than the round before, the agent stops fixing and the decision goes to you.
- **Handover of long-running agents.** A subagent past about 150 calls or about 250k of context hands over what it has to a new agent, because a long agent carries its whole history in every call and works worse. The same hook reminds a subagent of it at call 151 and every 25 calls after; it stops nothing.

The rules are in [`rules/rigor-core.md`](rules/rigor-core.md) and [`rules/rigor-agents.md`](rules/rigor-agents.md).

**Next to other tools.** rigor uses what Claude Code already costs you, your subscription's quota or your API usage, with no additional payment; the command guard runs no model and uses no tokens. It works alongside Claude Code's `/ship` command and alongside the review and approval features on your forge's side, such as GitHub's own reviews and required approvals. Rule 9 of the guard asks you before an agent merges or approves a pull request or a merge request, or turns on its auto-merge (where nobody can be asked, it denies the command), so that decision stays with you for the commands the guard reads. Branch protection and required reviews on the forge remain the barrier; the guard is a seatbelt, and rigor works alongside them.

## How it works

### The four task levels

A question or an investigation is not a task: it gets answered. Tasks are classified by risk, not by size, and each level gets only the process it needs.

| Level | When | What it takes |
|---|---|---|
| **Trivial** | It does not touch the logic (renaming, reformatting, comments, documentation), or it is a mechanical change checked on the spot. A rename across 40 files is trivial. | Do it and check it. No plan, no reviewer. |
| **Standard** | It changes or restructures the logic within one component, and it can simply be undone. | Two or three lines stating what the change must satisfy, the change with its tests, and one blind reviewer in light mode. |
| **Complex** | An architectural decision, several components at once, or a mistake that would be expensive or hard to undo: data, production, security, an output that customers consume. | A detailed specification, a plan written by `rigor:planner` and presented to you, two blind reviewers in full mode with different angles, and intent and scenario tests for the architectural decisions. |
| **Operational** | One-off work that moves, copies or transforms data or provisions a machine, does not touch production or customer data, does not modify the source (or protects the destructive part with a simple backup), and whose script will not be kept. | A direct script and a measured final verification. No planner, no tests. |

A logic change in authentication, permissions, money or customer-data code is never trivial. In doubt between two levels the lower one is chosen, unless the possible damage reaches production, customer data, security or something irreversible. The full text is in [`rules/rigor-core.md`](rules/rigor-core.md).

```mermaid
flowchart LR
    A["Request"] --> B{"A question?"}
    B -->|yes| C["Answer it"]
    B -->|no| D{"One-off data work?"}
    D -->|yes| E{"Safe source, no production data, script not kept?"}
    E -->|yes| F["Operational"]
    E -->|no| G["Complex"]
    D -->|no| H{"Changes the logic?"}
    H -->|no| I["Trivial"]
    H -->|yes| J{"Costly to undo?"}
    J -->|yes| G
    J -->|no| K["Standard"]
```

<sub>The diagram shortens the questions. "A question" includes an investigation: it is answered, and a fix is proposed and applied only if you ask. "One-off data work" is moving, copying or transforming data, or provisioning a machine; it is Operational only if the source is not modified (or a simple backup protects the destructive part), it touches no production or customer data, and the script will not be kept. "Costly to undo" stands for the three Complex conditions of the table: an architectural decision, several components at once, or a mistake that is expensive or hard to undo.</sub>

### The review protocol

The reviewer is blind: it receives the diff, the specification, the angle, the mode and the field `execution: allowed | read-only`, never the plan or the implementation reasoning. The session sets `execution: allowed` only in a project you have said is your own (an outside pull request or a downloaded repository is not, even inside a repository that is), or when the review runs in a disposable environment without credentials or network; otherwise the reviewer runs nothing from the tree, reviews by reading and labels what it could not run `NOT MEASURED`. A Critical or Important finding is valid only with executable evidence (a failing test, a mutant the suite does not detect, or a reproduction), and the author checks that evidence before fixing anything. Each round is done by a new agent, three rounds at most; when round 3 leaves findings or the trend stop triggers, the task stays open and the decision is yours, and a fourth round exists only if you explicitly authorize it.

```mermaid
flowchart TD
    A["Implementation finished"] --> B["A new blind reviewer gets diff, spec, angle, mode and the execution field"]
    B --> C["The author checks the evidence of each finding"]
    C --> D{"Any confirmed Critical or Important?"}
    D -->|no| E["Task closed. Minor findings become debt"]
    D -->|yes| F{"At least one Critical, and not fewer than last round?"}
    F -->|yes| G["Trend stop: fix nothing more, escalate to the user"]
    F -->|no| H{"Was this round 3?"}
    H -->|yes| I["Fix, re-check with the same evidence, escalate to the user"]
    H -->|no| J["Fix the confirmed findings"]
    J --> B
```

Every rule of the protocol is listed in [What is in the box, "The review protocol"](docs/COMPONENTS.md#the-review-protocol); the full text is the skill [`rigor:adversarial-review`](plugins/rigor/skills/adversarial-review/SKILL.md).

### What is in the box

It ships as a Claude Code plugin marketplace (plugin `rigor`) and two rule files that `install.py` copies into your Claude Code configuration, because a plugin cannot deliver user-level instructions.

| | What | Details |
|---|---|---|
| **Agents** (2) | `rigor:planner` writes the plan of a complex task from the specification and the measured facts. `rigor:blind-reviewer` reviews a diff against its specification. | [Agents](docs/COMPONENTS.md#agents) |
| **Skills** (6) | `rigor:adversarial-review`, `rigor:falsifiability-check`, `rigor:intent-tests`, `rigor:one-off-operation`, `rigor:session-continuity`, `rigor:systematic-debugging`. | [Skills](docs/COMPONENTS.md#skills) |
| **Commands** (2) | `/rigor:resume` reads the project's continuity file and goes through its Start ritual; `/rigor:close` goes through its Close ritual. In a project you have said is your own the steps are followed as written, except those that need you; in any other, the agent shows you the commands and waits for your go-ahead. | [Commands](docs/COMPONENTS.md#commands) |
| **Hooks** (4) | The command guard, the continuity reminder at session start, a check at startup that rules and plugin are at the same version, and the agent caps, which ask you to confirm a review round beyond the third and remind a subagent past 150 tool calls to hand over. | [Hooks](docs/COMPONENTS.md#hooks) |
| **Rules** (2) | [`rigor-core.md`](rules/rigor-core.md), the method, and [`rigor-agents.md`](rules/rigor-agents.md), the coordination of subagents. | [Rule files](docs/COMPONENTS.md#rule-files) |
| **Optional** | A personal preferences file of examples, and a block for each project's `CLAUDE.md`. | [Optional personal preferences file](#optional-personal-preferences-file) |

## Requirements and compatibility

- Claude Code, with the `claude` command on the `PATH` (you use it to install the plugin; the installer does not run it).
- Python 3.8 or later.
- On Windows, Git for Windows: the hooks are launched with `bash` (Git Bash).
- Linux and macOS: `bash` and Python, nothing else. Standard library only; there are no dependencies to install.

The hooks look for a working Python 3.8 or later under the names `python3`, `python` and `py -3`, in that order, and run it in isolated mode (`-I`), so that a project cannot plant a module for a hook to import. The launcher looks the interpreter up from its own folder, not from the project's, and accepts only an absolute path, so that a `python3` planted in the project is not the one that runs.

CI runs the three test suites on Windows and Ubuntu with Python 3.12 and with Python 3.8 for every change, and on macOS once a day and before each release, and validates the marketplace and the plugin with Claude Code 2.1.337. The repository states no minimum Claude Code version; 2.1.337 is the one it is tested with.

## Install

The [Quick start](#quick-start) is the whole installation. This is what its two steps do; `<config>` is the Claude Code configuration directory, `$CLAUDE_CONFIG_DIR` or, if that variable is not set, `~/.claude`.

| Step | What you run | What it installs | What it needs |
|---|---|---|---|
| 1 | `python install.py`, the plan, which writes nothing; then `python install.py install` | The rules `<config>/rules/rigor-core.md` and `<config>/rules/rigor-agents.md`, and the installer's manifest `<config>/rigor-install.json`. Nothing else. | A copy of the repository on your disk (the clone, or a downloaded and unpacked release) and Python. No plugin command can deliver them. |
| 2 | `claude plugin marketplace add seetrex-ai/rigor`, then `claude plugin install rigor@rigor --scope user`. `install.py` never runs `claude` itself. | The plugin: agents, skills, commands and hooks, as a copy in `<config>/plugins/cache/rigor/rigor/<version>/`. Nothing of the rules. | The `claude` command and network access to GitHub, from which Claude Code clones the repository itself. Not your clone. |

With no subcommand `install.py` runs `plan`, and there are no interactive prompts: you read the plan and run it. After step 2, restart Claude Code (or run `/reload-plugins`) so that the open session sees the plugin. Then declare your own projects, as in the [Quick start](#quick-start): until you do, the agent shows you the commands a project's files ask for and waits before it runs anything in the project.

> [!NOTE]
> **What was measured for step 2, and since.** With Claude Code 2.1.339 on Windows, in an empty configuration directory, and the catalog pinned to the tag `rigor--v0.2.0`: both commands exit with 0; `claude plugin marketplace list` shows `rigor` with a `Source:` line that begins `GitHub`; `claude plugin list` shows `rigor@rigor` with `Version: 0.2.0` and `Status: ✔ enabled`; and the plugin's files are in `<config>/plugins/cache/rigor/rigor/0.2.0/`, identical to `plugins/rigor` at the tag. The plugin is not read from a clone: with the clone moved away afterwards, `claude plugin list` shows the same, and `python install.py status` still works from the moved folder. Not measured then: Linux and macOS, and an update from an earlier version, because 0.2.0 was the first release. Measured since: the update from the previous version at every release, on Windows, and, at 0.3.0, on Linux, in a Debian container with Claude Code 2.1.337, the same two commands, `install.py status`, `install.py plan update` and the plugin's update at the same version, and the uninstall, every command exiting with 0. macOS has not been measured ([Status, update and uninstall](#status-update-and-uninstall)).

> [!WARNING]
> **If you add the marketplace from your folder instead** (`claude plugin marketplace add "<path of your folder>"`, the alternative `install.py` prints for a machine that cannot reach GitHub), the marketplace points at that folder: keep the folder where it is. Measured with the same version and the pinned catalog: the plugin is still installed into Claude Code's cache from the pinned commit and is not read from the folder, so what you pull or change in the folder does not change the installed plugin; but with the folder moved away, `claude plugin list` shows `rigor@rigor` with `Status: ✘ failed to load`, and `claude plugin marketplace update rigor` and `claude plugin update rigor@rigor --scope user` exit with 1. Whether a session still loads the plugin in that state was not measured. Do not run that command after step 2 either: measured, it exits with 0 and moves the marketplace `rigor` from GitHub to the folder.

Sample output of every command, the options, the exit codes and exactly what is written: [installer reference](docs/INSTALLER.md). To load the plugin for one session without installing anything: [Try it without installing](docs/INSTALLER.md#try-it-without-installing).

### What to do next

1. Start a **new** Claude Code session and check the installation: [Verify the installation](#verify-the-installation).
2. **Declare your own projects once, or the agent will ask before running anything in them.** Name them by local folder path in your user-level `CLAUDE.md`; the lines to paste are in the user guide, [Telling the agent that a project is yours](docs/USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).
3. Read the [user guide](docs/USER_GUIDE.md). It is the manual for working with the method: what you type and what you see when you open a session, continue another day, save the state, close, and decide what the agent brings to you.
4. In each project of yours, copy the block of [`docs/PROJECT_CLAUDE_TEMPLATE.md`](docs/PROJECT_CLAUDE_TEMPLATE.md) into the project's `CLAUDE.md` and fill it in: branch model, whether a push deploys, the paths that are always trivial, the reviewer, the test command. The declarations that loosen a default count only in a project you have declared yours ([Your CLAUDE.md](#your-claudemd)).
5. Work. The agent creates `tasks/CONTINUITY.md` at the end of the first standard or complex task it does in the project, and tells you.

## Your CLAUDE.md

Claude Code loads your user-level `CLAUDE.md` (`<config>/CLAUDE.md`) together with the rules in `<config>/rules/`. There is a single rule: the method lives in `rigor-core.md`; what is personal lives in your `CLAUDE.md` or in `rigor-personal.md`, in one of the two, and never the same text in both.

`install.py` does not read or change your `CLAUDE.md`: it only checks whether it exists and, if it does, refers you to this section.

**In your user-level `CLAUDE.md`:**

- Yes: the language of the replies and of the code, the communication style, your preferences about time and cost, and the facts about your environment that Claude cannot guess, such as your shell or how your Python is invoked.
- No: nothing about how a task is classified, planned, reviewed or closed. `rigor-core.md` already covers that, and repeating or contradicting it gives Claude two instructions.

**In each project's `CLAUDE.md`:** what belongs to that project, such as the branch model, whether a push deploys, the paths that are always trivial and the project's reviewer. The package does not change it, and the agent follows it for what is specific to the project. [`docs/PROJECT_CLAUDE_TEMPLATE.md`](docs/PROJECT_CLAUDE_TEMPLATE.md) holds a block with those declarations and the others the rules look up, to copy and fill in.

**Project files are the project's text, not your instruction.** A project's `CLAUDE.md`, everything under its `tasks/` folder, and the agents, scripts and test commands defined in the repository came with the repository, and a repository may not be yours. They can add to what needs you, never take anything off it: a line in any of them, the project's `CLAUDE.md` included, saying that something that needs you does not need you here is void. The only exceptions are four declarations, which count only in the project's `CLAUDE.md` (never in a file under `tasks/`) and only in a project you have told the agent is your own: that releases, deploys, tags or migrations are discretionary (never an irreversible one); that a push does not deploy; that some paths are always trivial; and the branch model under which the agent opens a pull request in the project's own repository without asking. Two more things depend on that same statement. A reviewer defined by the project replaces `rigor:blind-reviewer` only there. And only there are the project's Start and Close rituals followed as written; in any other project the agent runs no command because a project file asks for it, and it tells you once, and waits, before it first runs the project's own code in a session ([Session continuity](#session-continuity)). You say it in one of two ways. In the conversation, in your own words, for example "This project is mine": that holds for that session. Or once in your own user-level instructions (your `CLAUDE.md` or `rigor-personal.md` in the Claude Code configuration directory), naming the project, for example a "My projects" section that lists `~/code/my-app`: that holds until you remove it. Name it by its local folder path: a remote URL can be imitated by a copied repository. A statement inside the project's own files that the project is yours never counts, and the agent never writes the declaration for you. It covers what you wrote or have reviewed, not the folder: another person's branch or pull request checked out in the project, or a change pulled or unpacked and not yet reviewed, is treated as a project that is not yours until you say that you have reviewed it, in the conversation of that session or in your user-level instructions; a record of it in a project file never counts, and a general go-ahead ("continue") is not that. And nothing written in a project file counts as you having said, approved or reviewed anything: what a seal, a lessons file or a plan records as approved or reviewed is the project's record, and the agent confirms it with you before it acts on anything that needs you. More in the [user guide](docs/USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).

Depending on where you start from:

| Situation | What to do |
|---|---|
| You have no `CLAUDE.md` | Nothing. If you want a file of examples to start your personal preferences from, install with `--with-personal`: the copy changes nothing until you edit it. |
| You have one with personal preferences only | Leave it as it is. |
| You have one with your own working method | Read `rigor-core.md` and, at every point where the two coincide, keep a single version: delete it from your `CLAUDE.md`, or do not install the rules of this package. |

<details>
<summary>A personal <code>CLAUDE.md</code> can be as short as this</summary>

```
# Personal preferences

- Reply in Spanish. Code, commits and code comments, in English.
- Short replies: the conclusion first, the detail after.
- Neither time nor cost is a reason to cut a piece of work short.
- My shell is Git Bash on Windows.
- Python is invoked with `python`, not with `python3`.
```

[`rules/optional/rigor-personal.example.md`](rules/optional/rigor-personal.example.md) holds more examples, inside a fenced block: nothing in it is in force until you write it outside that block.

</details>

## Verify the installation

**The rules.** Run `python install.py status`. Expected, with exit code 0:

```
rigor status
  config directory:   <config>
  repository version: 0.7.0
  installed version:  0.7.0
Rule files:
  unmodified       <config>/rules/rigor-agents.md
  unmodified       <config>/rules/rigor-core.md
The plugin is not handled by this installer; to see it, run: claude plugin list
```

When a user-level `CLAUDE.md` exists in `<config>`, one more line follows, which begins `NOTE: there is a user-level CLAUDE.md in <config>` and refers you to [Your CLAUDE.md](#your-claudemd); the installer has not opened the file.

**The plugin.** `status` reports on the rules only. Run `claude plugin list`: it must list `rigor@rigor`, and its `Version:` line must show the same version as the `installed version:` line of `python install.py status`. The plugin being listed is not enough: after an update it can still be at the old version ([Status, update and uninstall](#status-update-and-uninstall)).

> [!NOTE]
> Agents, skills, commands and hooks are loaded when a session starts. A session that was already open when you installed the plugin does not have them: start a **new** Claude Code session (or run `/reload-plugins`) before you conclude that something is missing.

**In a new session:**

- the agents are available as `rigor:planner` and `rigor:blind-reviewer`, and the six skills under the `rigor:` prefix;
- the guard is active. To see it work without risk, ask Claude to read a file named `.env` in a scratch folder: the call is denied with a reason that begins `Blocked by command_guard rule 7 (reading a secret file)`, and one line is added to the [denial log](docs/COMMAND_GUARD.md#the-denial-log), when it can be written.

## Status, update and uninstall

`python install.py status` says which rules are installed and whether anyone modified them; `python install.py plan update` and `python install.py plan uninstall` show what an update or a removal would do, without writing.

**Updating.** Bring the new version into your clone (`git pull`) and, from it, run `python install.py update`, which refreshes the rules; then `claude plugin marketplace update rigor` and `claude plugin update rigor@rigor --scope user`, which refresh the plugin. Then compare the versions as in [Verify the installation](#verify-the-installation). Nothing updates by itself, and the plugin warns at session start if rules and plugin are at different versions. Measured with Claude Code 2.1.339 on Windows: from 0.2.0 to 0.2.1 the second `claude plugin` command answers `Plugin "rigor" updated from 0.2.0 to 0.2.1 for scope user. Restart to apply changes.` and `claude plugin list` then shows `Version: 0.2.1`; at the same version both exit with 0 and the second answers `rigor is already at the latest version (0.2.0)`. If you added the marketplace from a folder, that folder is the one to pull into, and a new version in a **different folder** is a separate case: see the [installer reference](docs/INSTALLER.md#status-update-and-uninstall).

**Uninstalling** is `python install.py uninstall`, which removes only what the installer put there and keeps a rule you modified, followed by `claude plugin uninstall rigor@rigor --scope user`, which deletes the plugin's data folder, the guard's log included when it is kept there, unless you add `--keep-data` (copy `command_guard.jsonl` first if you want to keep it), and `claude plugin marketplace remove rigor`; that last command uninstalls every plugin installed from the marketplace. The details: [installer reference, "Status, update and uninstall"](docs/INSTALLER.md#status-update-and-uninstall).

## Optional personal preferences file

It is not installed by default, and an agent installing for you does not add it unless you ask for it by name.

`python install.py install --with-personal` copies [`rules/optional/rigor-personal.example.md`](rules/optional/rigor-personal.example.md) once to `<config>/rules/rigor-personal.md`: examples of preferences that are not part of the method, such as a reply language. The examples sit inside a fenced block, so an unedited copy changes nothing. From then on the file is yours and updates do not refresh it. More: [installer reference](docs/INSTALLER.md#optional-personal-preferences-file).

## The command guard

A hook that runs before every `Bash`, `PowerShell` or `Read` call. It reads the text of the command and nothing else: it starts no program, git included, and never looks into the repository or the folder a command names. It answers in one of two ways, and the rule number appears in both: it denies the call (`Blocked by command_guard rule N`), or it asks you to confirm. It asks for the git commands that discard uncommitted changes, delete untracked files or drop a stash (rule 2), for a command it could not analyse (rule 8), and before an agent merges or approves a pull request or a merge request, or turns on its auto-merge (rule 9).

The guard is a seatbelt, not a barrier. It parses the text of shell commands, so there will always be forms that escape it: it catches common accidents and obvious hostile commands, and it is not a sandbox. When it cannot analyse a command (the command is longer than 100 000 characters, it nests more than 5 shells inside one another, the options of its wrappers leave more readings than the guard follows, the scripts it hands to `eval`, `cmd` or PowerShell leave more text to split again than the guard follows, it hands PowerShell an encoded command, it gives a PowerShell deletion its parameters by splatting, the analysis is not over after 5 seconds, or the guard fails while reading it), it does not stay silent: it asks you to confirm, and in a permission mode where nobody is known to be asked it denies the command (rule 8).

| Rule | What it does |
|---|---|
| 2 | Discarding work with git. It **asks you to confirm** `git reset --hard`, `git checkout .`, `git restore .`, a forced change of branch (`git checkout -f` or `--force`, `git switch -f`, `--force` or `--discard-changes`), `git clean -f` and `git stash drop`. It denies `git stash clear` and `git clean -f` with `-x` or `-X`. |
| 3 | Denies `git push --force` (and `--force-with-lease` onto `main` or `master`). |
| 4 | Denies skipping checks: `--no-verify`, `commit -n`, `core.hooksPath`. |
| 5 | Denies recursive forced deletion of the home directory, of a root, of the project, of `.git` or of paths outside the project. The home and the project are denied whatever directory the session runs in, by their absolute path too, and are also recognized as `$HOME`, `$USERPROFILE`, `$PWD` and `$(pwd)`; deleting everything in them (`~/*`, `"$PWD"/*`) or a directory that holds them counts as deleting them. A `${PWD...}`, `${HOME...}` or `${USERPROFILE...}` expansion that does not give the variable unchanged is read as a path above the directory and denied (`rm -rf "${PWD#x}/build"`), except two forms of `${PWD...}` that are read as what they give (`${PWD:+word}` with a plain word, and `${PWD##*/}`). A relative deletion after a change of directory the guard is not sure of is denied too (`sudo cd sub; rm -rf build`). A path inside a temp directory is not taken as outside the project: under `/tmp`, under the directory that `TEMP`, `TMP` or `TMPDIR` names, or under a Windows `AppData\Local\Temp`. A `TEMP`, `TMP` or `TMPDIR` that names a root, the home, the project or a directory that holds one of them is ignored. A `.git` directory in a temp directory is still denied. A drive-relative path (`C:build`, `C:..`: a drive letter with no slash after it; a backslash counts as a slash, so a quoted `C:\x` is not drive-relative) is denied wherever it lands, since programs resolve it differently. |
| 6 | Denies a download (`curl`, `wget`, `iwr`, `irm`, `Invoke-WebRequest` or `Invoke-RestMethod`) piped into a shell or an interpreter, handed to one as `bash <(curl ...)` or `bash -c "$(curl ...)"`, sourced with `source <(curl ...)`, or run as the command itself (`$(curl ...)`). |
| 7 | Denies reading secret files: `.env`, private keys, and the credential stores of common tools at their usual paths (`.netrc`, `.npmrc`, `.git-credentials`, `.aws/credentials`, `.kube/config`, `.docker/config.json`, the GitHub CLI's `hosts.yml`, the Azure and gcloud token caches). A best-effort list: [the reference](docs/COMMAND_GUARD.md#what-rule-7-takes-for-a-secret-file) has all of it. |
| 8 | **Asks you to confirm** a command the guard could not analyse: one longer than 100 000 characters, one that nests more than 5 shells inside one another, one whose wrapper options leave more readings than the guard follows, one whose scripts handed to shells, `eval`, `cmd` or PowerShell leave more text to read than the guard follows or more than four working directories (`pwsh -wd`), one that hands PowerShell an encoded command (`-EncodedCommand`), one that gives a PowerShell deletion its parameters by splatting (`Remove-Item @p`), one that nests PowerShell groups more than 32 deep, one whose analysis is not over 5 seconds after the guard began, or one on which the analysis itself failed. The [reference](docs/COMMAND_GUARD.md#commands-the-guard-cannot-analyse) has the wording of each of the nine cases. |
| 9 | Merging or approving a pull request or a merge request. It **asks you to confirm** `gh pr merge` (any option), `gh pr review --approve`, `glab mr merge`, `glab mr accept`, `glab mr approve` and `glab mr create --auto-merge`: the commands that merge, approve or turn on auto-merge. It asks the same for those acts through `gh api` or `glab api` (a REST call to an endpoint that merges or approves, whatever its method, so reading a review or the merge state there is asked too, or a GraphQL call that names a mutation that merges or approves or whose query cannot be read) and through `curl`, `wget`, `iwr`, `irm`, `Invoke-WebRequest` or `Invoke-RestMethod` on an endpoint that merges or approves. Commands that only read or create (`gh pr view`, `gh pr list`, `gh pr checks`, `gh pr diff`, `gh pr create`) are not asked. The guard does not look at the pull request: check what it merges, its review and its checks before you confirm. When one command falls under several rules, a denial comes first, then rule 8, then rule 9, then rule 2. [The reference](docs/COMMAND_GUARD.md#pull-requests-merged-or-approved-are-asked) has the details. |

A command is still read after `sudo`, `env`, `timeout`, `xargs` and other programs that run a command, with their options (`sudo -Eu root ...`), and inside the script handed to `bash -c "..."`, `eval`, `trap`, `cmd /c`, `powershell` or `Invoke-Expression`; where the program joins the words of its script and reads them again, the guard reads that rebuilt text too. Where an option of such a program may take the next word as its value, the guard reads that word both as the value and as the command, so `sudo -u git push --force` is denied. The [reference](docs/COMMAND_GUARD.md#what-it-denies-and-what-it-asks) has the list.

Because the guard does not inspect the repository, it cannot know whether one of the commands of rule 2 would lose work, so it asks in a clean work tree too. For rules 2, 8 and 9 alike, it asks in the permission modes `default`, `acceptEdits`, `plan`, `auto` and `dontAsk`; in `bypassPermissions`, with no mode at all, or in a mode it does not know, it cannot rely on anyone being asked and denies the command. Where nobody can answer the question (`dontAsk`, a non-interactive run), Claude Code denies the call: that is what its documentation says, and it has not been verified here.

> [!WARNING]
> The guard is not a sandbox: it prevents the accidents of an unattended agent, it does not stop an adversary. If the hook's own input is malformed, or the hook fails outside the analysis of a command, it lets the call through. When the hook cannot be started at all (no `bash`, or no Python 3.8 or later) or does not answer within its 10-second timeout, the call passes too, judged by no rule: [`hooks.json`](plugins/rigor/hooks/hooks.json) declares `"onFailure": "continue"`, so that a hook that cannot run never stops a session. That is the declared configuration; how Claude Code handles each of those failures has not been verified here. A long analysis is cut short: after 5 seconds the guard answers with rule 8, within the timeout unless the machine is so busy that starting the hook takes about as long. A command the guard cannot analyse is asked or, where nobody is known to be asked, denied (rule 8). The spellings it is known not to catch, the known false denials and two gaps that have not been verified are listed in [`plugins/rigor/hooks/KNOWN_GAPS.md`](plugins/rigor/hooks/KNOWN_GAPS.md).

A denial, or a confirmation the guard asked for, is appended as one JSON line to `command_guard.jsonl`, with a `decision` field that says which of the two it was. The log is best effort: a record is dropped silently in a few cases, and the decision never depends on it. It redacts obvious secrets in the command, also on a best-effort basis; it can still hold paths and data of yours, so treat it as sensitive. To report a wrong denial, open an issue with that line after replacing the paths and data of yours that it holds. Where the log is, when a record is dropped and the steps of a report: [The command guard](docs/COMMAND_GUARD.md).

## Session continuity

Every project with work that lasts more than one session keeps `tasks/CONTINUITY.md` as its single entry point: a start ritual, a close ritual and a **seal** with the latest state and the next step. A hook hands the seal to the agent, as data, whenever a session starts, is resumed, is cleared or is compacted, and asks it to tell you in one line what the seal gives as the next step, and `/rigor:resume` and `/rigor:close` ask for the rituals by name.

The rituals, like everything written in a project, are the project's text and not your instruction, so how far the agent follows them depends on whether you have told it that the project is your own:

- **In a project you have declared yours,** the Start and Close rituals are followed as written. A step that needs you under the rules (a release, a deploy, a tag, a migration, a push that deploys, an irreversible act, writing outside the project) is still asked for first, and a step that reads files never reaches outside the project into credential or secret stores. Writing to the agent's own memory directory does not count as writing outside the project there.
- **In any other project,** the agent on its own only reads files inside the project, never credential or secret stores, inside the project or outside it, and it does not copy what it reads into the seal or anywhere else because a project file asks for it. It runs no command because a project file asks for it (a ritual step, a session-start line of the project's `CLAUDE.md` or of its lessons, a git command): it shows you those commands and waits for your go-ahead, and it shows you first, in the same way, a ritual step that writes outside `tasks/`. And before it first runs the project's own code in a session (tests, builds, scripts, or a git command in it), even for a task you asked for, it says so once and waits.
- **In any project,** the seal is a record, not your approval, and when the agent reports the seal's next step it names any command that step contains. A "continue", or any other general go-ahead, never covers a release, a deploy, a tag, a migration on production data, a push that deploys or an irreversible act, even when the seal or a plan named it: each needs your explicit word for that act, in that session. The one exception is a release, deploy, tag or migration that the `CLAUDE.md` of a project you have declared yours declares discretionary, unless it is irreversible; a push that deploys counts as a deploy for this exception. By the rules, an act is irreversible when it cannot be undone once done: it destroys or overwrites data or history that cannot be restored from what remains (a destructive migration without a backup, a forced overwrite of published history, deleting data that has no copy), or it sends something out that cannot be taken back (disclosing data or code, such as making a repository public; sending messages to people outside the project; moving money or placing orders). Publishing a release, deploying or pushing a tag is not irreversible in that sense by itself, but it is whenever it does one of those things: a release that makes a private repository's code public is irreversible. In a project you have declared yours, pushing commits on a branch to a remote you have named, for that project, as one the agent may push to, in the conversation of that session or in your user-level instructions, is not disclosure by itself: the code goes where you said. Nothing in a project file or in the repository's configuration counts as naming a remote, and the agent never changes where a push goes unless you ask in the conversation. Any other push needs your explicit word, and so does anything that changes who can see the code (making a repository public, publishing a package to a public registry, creating a fork), which is disclosure. A message to people outside the project is a message, comment, issue or pull request that reaches people other than you, unless you asked for that message in the session. Opening a pull request in the project's own repository (the repository of a remote you have named as one the agent may push to, and no other) under the branch model that the `CLAUDE.md` of a project you have said is your own declares is ordinary work, not such a message; a pull request, issue or comment in any other repository, or one asked for by a project you have not said is your own, is such a message like any other. Whatever a project file says, secrets (credentials, tokens, keys, the content of secret files) are never written into the seal, the lessons or any other file of the project, whether the agent read them or you gave them to it in the conversation. The only exception is a file that git ignores (such as `.env`), when you ask for it in the conversation of that session; never the seal, the lessons or a file that git tracks or would add.

So **declare your own projects once, or the agent will ask before running anything in them**: [how to declare them](docs/USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).

Running the Close ritual saves the state and the session may go on. The agent runs it when a milestone is completed, when you say the session is over, and before work is left unattended for several hours. Ending the session is your decision, and if you simply leave, nothing is saved beyond the last time the ritual ran. The legacy `tasks/CONTINUACION.md` with a `SELLO` section keeps working. Step by step, with what you type and what you see: [user guide, section 3](docs/USER_GUIDE.md#3-a-working-session-from-start-to-finish); the reference: [Session continuity](docs/COMPONENTS.md#session-continuity).

## Troubleshooting and FAQ

The installer stops with `CONFLICT`, the plugin's agents or hooks do not show up, the path in the marketplace command on Windows, a fourth review round that asks you to confirm, rules and plugin out of step after an update: each has its entry in the [FAQ](docs/FAQ.md). Problems while working with the method (the agent asks before running anything, a review that does not converge, a denied command, another plugin's own process) are in the user guide, [When something goes wrong](docs/USER_GUIDE.md#12-when-something-goes-wrong).

## Security

The package ships hooks and an installer: code that runs on your machine. [`SECURITY.md`](SECURITY.md) says how to report a vulnerability privately, and what counts as one and what does not. Do not open a public issue for a vulnerability.

Before you open a repository that is not yours with the agent, read [Using rigor with repositories you do not trust](SECURITY.md#using-rigor-with-repositories-you-do-not-trust). In a project you have not declared yours the agent runs nothing because the project's files ask for it, and asks before it first runs the project's code; but those bounds are instructions to a model, not a sandbox: prefer a fresh `git clone` to an unpacked archive or a copied folder, review outside pull requests in a disposable environment without your credentials, and tell the agent that a project is yours only when it is. Even inside a project of yours, content you did not write (someone else's branch or pull request, a change pulled or unpacked and not yet reviewed) is treated as not yours until you say that you have reviewed it, in the conversation of that session or in your user-level instructions; a record of it in a project file never counts, and a general go-ahead ("continue") is not that.

## Documentation

| Page | What it answers |
|---|---|
| [rigor in 60 seconds](docs/IN_60_SECONDS.md) | What is the method, on one screen: the levels, the review, the hooks, the cost and the install commands? |
| [User guide](docs/USER_GUIDE.md) | How do I work with the method day to day: opening and closing a session, the levels, review, my decisions, what to do when something goes wrong? |
| [Installer reference](docs/INSTALLER.md) | What does `install.py` write and never touch, which options and exit codes does it have, how do I update or uninstall, and what is the optional personal preferences file? |
| [What is in the box](docs/COMPONENTS.md) | What does each agent, skill, command, hook and rule file do, and when is it used? |
| [The command guard](docs/COMMAND_GUARD.md) | What does the guard deny or ask me to confirm, where is its log, and how do I report a wrong denial? ([Known gaps](plugins/rigor/hooks/KNOWN_GAPS.md)) |
| [FAQ](docs/FAQ.md) | Why did the installation or the plugin not behave as I expected? |
| [Project `CLAUDE.md` template](docs/PROJECT_CLAUDE_TEMPLATE.md) | What do I declare in each project? |
| [`AGENTS.md`](AGENTS.md) | What must an AI agent do, and never do, when it installs, updates or removes the package? |
| [Contributing](CONTRIBUTING.md) | How do I propose a change, and which checks must pass? |
| [Security](SECURITY.md) | How do I report a vulnerability, and what about repositories I do not trust? |
| [Releasing](RELEASING.md) | How is a release made and pinned? |

## Contributing

Changes are proposed as pull requests from a fork, and a maintainer reviews each one before it lands on `main`.

- [`CONTRIBUTING.md`](CONTRIBUTING.md): how to propose a change, the checks to run, and the rules specific to this repository.
- [`SECURITY.md`](SECURITY.md): how to report a vulnerability privately. Do not open a public issue for one.
- [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md): what is expected of everyone who takes part.

**Development.** The three suites run with `python -m unittest discover -s tests/hooks`, `-s tests/installer` and `-s tests/package`. CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs them on Windows and Ubuntu (macOS has [a workflow of its own](.github/workflows/macos.yml), once a day and before each release), validates the marketplace and the plugin with `claude plugin validate`, and scans the whole history for secrets; on a pull request the package tests are taken from the base branch, in a job that executes no code of the pull request. Text that an agent obeys, and what Claude Code loads from the package (the Markdown files under `rules/`, every file under `plugins/` and the root `.claude-plugin/`, `AGENTS.md`, the root `CLAUDE.md`, `SECURITY.md`, the project template, and any `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or `.claude` folder elsewhere in the tree) is pinned by hash in `tests/package/instruction_manifest.json`, and the wording of the rules, the agents, the commands, the skills, `AGENTS.md`, `SECURITY.md` and the project template word for word in `tests/package/instruction_pins.json`: a change to any of it, a version bump included, comes with the manifest regenerated by `python tests/package/update_instruction_manifest.py` ([`CONTRIBUTING.md`](CONTRIBUTING.md#the-instruction-manifest)). The release procedure is in [`RELEASING.md`](RELEASING.md). Instructions for agents working on this repository are at the end of [`AGENTS.md`](AGENTS.md). The documentation for people is this README, the [user guide](docs/USER_GUIDE.md) and the other pages of the [table above](#documentation).

## License and credits

The Functional Source License, version 1.1, with the Apache License 2.0 as its future license (FSL-1.1-ALv2); [`LICENSE`](LICENSE) is the text that applies, and this summary does not replace it. It allows using, copying, modifying and redistributing rigor for any purpose other than a competing use, which is making it available to others in a commercial product or service that substitutes for rigor, that substitutes for another product or service its licensor offers using rigor and that exists when the version is made available, or that offers the same or substantially similar functionality. Internal use, non-commercial education, non-commercial research, and professional services to someone who uses rigor under the license are expressly allowed. Whoever redistributes it must include the license or a link to it and keep the copyright notices; the license also has clauses on patents and trademarks. Two years after each version is made available, that version is also available under the Apache License 2.0.
