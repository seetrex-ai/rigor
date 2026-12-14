# rigor in 60 seconds

rigor is a working method for Claude Code: a plugin (two agents, six skills, two commands, four hooks) and two rule files that keep an agent's work planned, reviewed and proven in proportion to its risk. A change to logic is reviewed by an agent that did not write it, and nothing is called done until it is shown to work.

## Four levels, by risk and not by size

| Level | When | What it takes |
|---|---|---|
| **Trivial** | It does not touch the logic (renaming, reformatting, comments, documentation), or it is a mechanical change checked on the spot. | Do it and check it. No plan, no reviewer. |
| **Standard** | It changes or restructures the logic within one component, and it can simply be undone. | Two or three lines stating what the change must satisfy, the change with its tests, and one blind reviewer in light mode. |
| **Complex** | An architectural decision, several components at once, or a mistake that would be expensive or hard to undo: data, production, security, an output that customers consume. | A detailed specification, a plan written by `rigor:planner` and presented to you, two blind reviewers in full mode with different angles, and intent and scenario tests. |
| **Operational** | One-off work that moves, copies or transforms data or provisions a machine, does not touch production or customer data, does not modify the source (or protects the destructive part with a simple backup), and whose script will not be kept. | A direct script and a measured final verification. No planner, no tests. |

A question is not a task: it gets answered. A logic change in authentication, permissions, money or customer-data code is never Trivial. Full text: [The four task levels](../README.md#the-four-task-levels).

## The review

```mermaid
flowchart TD
    A["Implementation finished"] --> B["A new blind reviewer gets only the diff, the spec, the angle, the mode and the execution field"]
    B --> C["The author checks the evidence of each finding"]
    C --> D{"Any confirmed Critical or Important?"}
    D -->|no| E["Task closed. Minor findings become debt"]
    D -->|yes| F{"At least one Critical, and not fewer than last round?"}
    F -->|yes| G["Trend stop: fix nothing more, escalate to you"]
    F -->|no| H{"Was this round 3?"}
    H -->|yes| I["Fix, re-check with the same evidence, escalate to you"]
    H -->|no| J["Fix the confirmed findings"]
    J --> B
```

A Critical or Important finding counts only with executable evidence: a failing test, a mutant the suite does not detect, or a reproduction. Three rounds at most; a fourth exists only if you explicitly authorize it. Full text: [The review protocol](../README.md#the-review-protocol).

## Say which projects are yours

- Until you do, the agent runs no command because a project's files ask for it: it shows you the commands and waits, and before it first runs the project's own code in a session, even for a task you asked for, it says so once and waits.
- Say it in the conversation ("This project is mine"), which holds for that session, or list the project by its local folder path under "My projects" in your user-level `CLAUDE.md`, which holds until you remove it.
- To let the agent push without asking, name the remote too: "You can push to origin" in the conversation, or a line under the project in "My projects". Until then it asks before each push.
- Nobody writes that for you, and a line inside the project's own files never counts: [Telling the agent that a project is yours](USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).

## The four hooks

- **Command guard.** Denies a small set of destructive commands and the reading of secret files, and asks you to confirm the git commands that discard uncommitted changes, delete untracked files or drop a stash, any command it could not analyse, and merging or approving a pull request or turning on its auto-merge. A seatbelt, not a sandbox: [The command guard](COMMAND_GUARD.md).
- **Continuity reminder.** When a session starts, is resumed, is cleared or is compacted, it points the agent at the project's `tasks/CONTINUITY.md` and hands it the seal, as data: [Session continuity](../README.md#session-continuity).
- **Version check.** At startup, it warns when the rules and the plugin are at different versions, or when the rule files are not installed: [The version warning](INSTALLER.md#the-version-warning).
- **Agent caps.** Before every tool call. It asks you to confirm when a review labeled as round 4 or later is launched, and reminds a subagent past 150 tool calls to hand over. It never denies a call (what has been measured of that prompt: [Hooks](COMPONENTS.md#hooks)).

## What it costs

rigor trades speed and tokens for reliability: it spends more time and more tokens than an agent working without it, and trivial changes and questions carry no added process. [What it costs](../README.md#what-it-costs).

## Install

```
git clone https://github.com/seetrex-ai/rigor
cd rigor
python install.py install
claude plugin marketplace add seetrex-ai/rigor
claude plugin install rigor@rigor --scope user
```

`install.py` copies the two rule files, from the clone; the two `claude plugin` commands install the plugin, from GitHub. You need both. Then declare your projects and start a new session. `python install.py` alone prints the plan and writes nothing; the rest is in the [Quick start](../README.md#quick-start).
