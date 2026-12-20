# Troubleshooting and FAQ

Problems with installing, updating and loading the package. For problems while working with the method (a skipped Start ritual, a review that does not converge, a denied command), see the user guide, [When something goes wrong](USER_GUIDE.md#12-when-something-goes-wrong).

- [The installer stops with CONFLICT (exit code 3)](#the-installer-stops-with-conflict-exit-code-3)
- [I installed the plugin and I do not see its agents, skills, commands or hooks](#i-installed-the-plugin-and-i-do-not-see-its-agents-skills-commands-or-hooks)
- [The path in the marketplace command, on Windows](#the-path-in-the-marketplace-command-on-windows)
- [What removing the marketplace takes with it](#what-removing-the-marketplace-takes-with-it)
- [The rules and my own CLAUDE.md say different things](#the-rules-and-my-own-claudemd-say-different-things)
- [The rules are in English and I want replies in my language](#the-rules-are-in-english-and-i-want-replies-in-my-language)
- [The installer says the package tree is not trustworthy (exit code 2)](#the-installer-says-the-package-tree-is-not-trustworthy-exit-code-2)
- [The installer refuses a linked rules directory (exit code 2)](#the-installer-refuses-a-linked-rules-directory-exit-code-2)
- [The continuity hook says nothing when I start a session](#the-continuity-hook-says-nothing-when-i-start-a-session)
- [The agent asks before running anything in my project](#the-agent-asks-before-running-anything-in-my-project)
- [The agent ignores a declaration of my project's CLAUDE.md](#the-agent-ignores-a-declaration-of-my-projects-claudemd)
- [A git reset or checkout asks me to confirm, or is denied](#a-git-reset-or-checkout-asks-me-to-confirm-or-is-denied)
- [I closed the terminal without closing the session](#i-closed-the-terminal-without-closing-the-session)
- [A fourth review round asks me to confirm](#a-fourth-review-round-asks-me-to-confirm)
- [The plugin warns that rules and plugin are out of step](#the-plugin-warns-that-rules-and-plugin-are-out-of-step)
- [I updated and the plugin is still at the old version](#i-updated-and-the-plugin-is-still-at-the-old-version)
- [rigor-agent-caps is listed as failed to load](#rigor-agent-caps-is-listed-as-failed-to-load)
- [The plugin warns that its rule files are not installed](#the-plugin-warns-that-its-rule-files-are-not-installed)
- [The installer refuses to downgrade (exit code 2)](#the-installer-refuses-to-downgrade-exit-code-2)
- [Does rigor reduce token usage?](#does-rigor-reduce-token-usage)

## The installer stops with CONFLICT (exit code 3)

A file the installer would write already exists and is not provably its own: it was not installed by it, or it was modified by hand since. Nothing was changed. The message names each file. Decide what to do with them yourself: move them away or remove them, keeping a copy of anything you wrote in them, then run the same command again. `python install.py plan install` shows the same result without writing.

## I installed the plugin and I do not see its agents, skills, commands or hooks

They are loaded when a session starts. Start a new Claude Code session, or run `/reload-plugins` in the open one. Then check that `claude plugin list` shows `rigor@rigor`, with the same version as `python install.py status`.

## The path in the marketplace command, on Windows

In the folder form of the marketplace command, `install.py` prints the path of the repository with forward slashes and inside double quotes, a form that Git Bash, PowerShell, cmd and the POSIX shells all accept. Paste the command as printed. If the path contains a character that is still special inside double quotes in some shells, the installer adds a `NOTE` that names it: quote the path the way your shell needs before you run the command.

## What removing the marketplace takes with it

Measured: `claude plugin marketplace remove rigor` uninstalls every plugin installed from that marketplace. Since 0.3.0 its catalog holds only `rigor`, so the one other plugin it can still take is `rigor-agent-caps` of earlier versions, which is retired; it takes it even while it is listed as `failed to load` (measured on Linux, in a Debian container with Claude Code 2.1.337). Skip that command if you still use the plugin `rigor`. The command also says that the removal "deletes their saved options, secrets and data where it can". Measured on Linux, in a Debian container with Claude Code 2.1.337, with a file placed where the log is kept, the plugins' data folders were gone afterwards; the same on Windows 11 with Claude Code 2.1.345, in a temporary configuration directory. `claude plugin uninstall rigor@rigor` already deletes the plugin's data folder unless you add `--keep-data`. If the guard's log is kept there, copy `command_guard.jsonl` before either command if you want to keep it.

## The rules and my own CLAUDE.md say different things

Claude then has two instructions. Keep a single version of each point: see [Your CLAUDE.md](../README.md#your-claudemd). The installer never edits your file; the choice is yours.

## The rules are in English and I want replies in my language

Say so in your personal file: one line such as "Reply in Spanish" in your user-level `CLAUDE.md`, or in `rigor-personal.md` if you installed with `--with-personal`. In one of the two, not in both. In `rigor-personal.md` the line must be outside the fenced examples block: the copy the installer leaves has it only as an example, which is not in force.

## The installer says the package tree is not trustworthy (exit code 2)

A rule file of your copy of the package is a link, is a hard link (a file with more than one name), sits behind a linked folder, resolves outside the copy or is larger than 1 MB. The installer copies rule files into your configuration, where Claude Code loads them into every session, so it reads nothing through a link. Nothing was changed. Get a clean copy with `git clone` and run the installer from there. The exact messages are in the [installer reference](INSTALLER.md#a-source-tree-the-installer-refuses).

## The installer refuses a linked rules directory (exit code 2)

`<config>/rules` is a symbolic link, a junction or another reparse point, and `install` and `update` do not write through it: the rule files would land wherever the link points. Nothing was changed. Replace the link by a real directory (remove the link, create the directory in its place and move your files into it) and run the command again. `uninstall` still works through the link, and `status` notes it. The exact message is in the [installer reference](INSTALLER.md#a-linked-rules-directory).

## The continuity hook says nothing when I start a session

The hook, or the lack of one, prints nothing at all in these cases:

- **No file.** The project has no `tasks/CONTINUITY.md` (and no legacy `tasks/CONTINUACION.md`). The agent creates the file at the end of the first standard or complex task done in the project.
- **A linked file.** The `tasks` folder or the continuity file is a symbolic link, a Windows junction or another reparse point that redirects the path, or the file resolves to a place outside the project. The hook does not trust the project, and a link could make it copy a file from elsewhere into the session. Run `/rigor:resume`, or make `tasks/` a real folder of the project.
- **A hard-linked file.** The continuity file has a second name somewhere (a hard link), which may be outside the project, so the hook treats it like a link. Replace it with an ordinary copy of the file.
- **Anything the hook does not expect.** The file is not a regular file, the project folder cannot be found, or the hook fails for any other reason: it fails open, prints nothing and never stops a session.
- **The plugin is not loaded.** Check `claude plugin list`, and start a new session.

## The agent asks before running anything in my project

You have not told it that the project is yours. By the rules, what is written in a project (its `CLAUDE.md`, its `tasks/` files with their rituals, its scripts and test commands) is the project's text, not your instruction. In a project you have not said is your own, the agent on its own only reads files inside the project, never credential or secret stores, inside the project or outside it, and it does not copy what it reads into the seal or anywhere else because a project file asks for it; it runs no command because a project file asks for it, `git status` and the tests of a Start ritual included, and shows you those commands instead, as it does a ritual step that writes outside `tasks/`; and before it first runs the project's own code in a session, even for a task you asked for, it says so once and waits.

If the project is yours, say so: "This project is mine" holds for the session, and a "My projects" section in your user-level `CLAUDE.md` that lists the project by its local folder path holds until you remove it. From then on its Start and Close rituals are followed as written, except the steps that need you. The agent does not write that section for you, and a note in its own memory is not a declaration. Even in a project of yours, content you did not write (another person's branch or pull request that you checked out, a change pulled or unpacked and not yet reviewed) is treated as not yours until you say that you have reviewed it, in the conversation of that session or in your user-level instructions; a record of it in a project file never counts, and a general go-ahead ("continue") is not that. If the project is not yours, tell the agent to go ahead with what you want run. See the user guide, [Telling the agent that a project is yours](USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).

## The agent ignores a declaration of my project's CLAUDE.md

Project files can add to what needs you, never take anything off it. The only exceptions are four declarations: that releases, deploys, tags or migrations are discretionary (never an irreversible one), that a push does not deploy, that some paths are always trivial, or the branch model under which the agent opens a pull request in the project's own repository without asking. They count only in the project's `CLAUDE.md`, never in a file under `tasks/`, and only in a project you have told the agent is your own; a reviewer defined by the project replaces `rigor:blind-reviewer` only there too. Any other line of a project file saying that something that needs you does not need you here is void. There are two ways to tell it, and only when it is true. Say it in the conversation, for example "This project is mine": that holds for that session. Or name the project once in your own user-level instructions (your `CLAUDE.md` or `rigor-personal.md` in the Claude Code configuration directory), for example under a "My projects" heading with the line `~/code/my-app`: that holds until you remove it. Name the project by its local folder path, not by a remote URL, which a copied repository can imitate. A statement inside the project's own files that the project is yours never counts. See the user guide, [Telling the agent that a project is yours](USER_GUIDE.md#telling-the-agent-that-a-project-is-yours).

## A git reset or checkout asks me to confirm, or is denied

The guard does not inspect the repository, so it cannot know whether `git reset --hard`, `git checkout .`, `git restore .`, a forced `git checkout` or `git switch` (`-f`, `--force`, `--discard-changes`), `git clean -f` or `git stash drop` would lose work. It asks you to confirm every time, in a clean work tree too. In `bypassPermissions` mode, with no mode, or in a permission mode it does not know, it cannot rely on anyone being asked and denies the command; where nobody can answer (`dontAsk` mode, a non-interactive run), Claude Code denies the call, according to its documentation (not verified here). See [Commands that are asked, not denied](COMMAND_GUARD.md#commands-that-are-asked-not-denied). Run the command yourself if it is what you want.

The guard asks in the same way, with a reason that begins `command_guard rule 8`, for a command it could not analyse: one longer than 100 000 characters, one that nests more than 5 shells inside one another, one whose wrapper options (those of `sudo`, `xargs` and the like) leave more readings than the guard follows, one whose analysis was not over after 5 seconds, or one on which the guard failed while reading it. It has not checked such a command against its rules, so read the whole command before you confirm. See [Commands the guard cannot analyse](COMMAND_GUARD.md#commands-the-guard-cannot-analyse).

It asks in the same way, with a reason that begins `command_guard rule 9`, before an agent merges or approves a pull request or a merge request, or turns on its auto-merge: `gh pr merge`, `gh pr review --approve`, `glab mr merge`, `glab mr accept`, `glab mr approve`, `glab mr create --auto-merge`, and the same acts through `gh api`, `glab api` or a download tool such as `curl` on the endpoint that does them. Commands that only read or create, such as `gh pr view`, `gh pr checks` or `gh pr create`, are not asked. The guard does not look at the pull request, so check what it merges, its review and its checks before you confirm. See [Pull requests merged or approved are asked](COMMAND_GUARD.md#pull-requests-merged-or-approved-are-asked).

## I closed the terminal without closing the session

Nothing was saved beyond the last time the Close ritual ran: the agent cannot know that you are leaving. At the next start, the Start ritual of the template lists the commits made since the seal. Run `/rigor:close` whenever you want the state saved; the session goes on afterwards.

## A fourth review round asks me to confirm

The prompt is there on purpose. The rules cap a task at three review rounds, and there is no fourth unless you explicitly authorize one. A hook of the plugin holds that cap by asking: when the agent launches a review labeled "review round N" with N above 3, Claude Code asks you to confirm, and approving the prompt is that authorization. The hook answers `ask` whatever the permission mode; what Claude Code does with that answer is measured as the next paragraph says. The hook recognizes the round by its label and cannot know what you said in the conversation, so it asks even when you have already authorized the round there. Nothing has to be disabled.

If you decline, the round is not launched and the agent receives your refusal, not the hook's reason: that it must not relabel or retry the round is then held by the rules' own text on denials (`rules/rigor-core.md`, "Denials": a denial is not worked around), not by the hook. In an unattended run (`claude -p`) nobody can answer, so the launch does not happen and the agent does receive the hook's reason, which tells it not to relabel or retry the launch and to report to you what was measured and which findings remain open. Measured with Claude Code 2.1.340 on Windows: unattended, in the permission modes `default`, `auto`, `acceptEdits`, `dontAsk` and `bypassPermissions`; and with the prompt answered by a program through Claude Code's permission-prompt protocol (`--permission-prompt-tool stdio`), in `default`, `auto` and `bypassPermissions`: the launch arrives as a permission request that carries the hook's reason, approving it launches the round, declining it does not and leaves the agent with the refusal alone, without the hook's reason, and a review labeled round 3 brings no request. Measured too, unattended in the mode `plan`, with Claude Code 2.1.341 on Windows and the plugin loaded with `--plugin-dir`: the launch labeled round 4 does not happen and the agent receives the hook's reason, and round 3 is launched. And in a terminal session on Windows with the installed plugin, its prompt answered from the Remote Control interface (the session's version was not read; the machine's Claude Code was 2.1.341): the prompt asked whether to allow Claude to run an agent and showed the launch's description and prompt but not the hook's reason, so there the label "review round N" in the description was what said it was the round cap; approving launched the round, declining did not, and the agent did not retry. The dialog of the terminal itself, seen on the machine, has not been measured. More in the [user guide, section 9](USER_GUIDE.md#9-subagents-and-long-work).

## The plugin warns that rules and plugin are out of step

They are at different versions. The warning says which side is older and what to do about it:

- **"the rules are older"**: update your copy of the repository (`git pull` in a clone; a newer release unpacked, otherwise), then `python install.py update` from it.
- **"the plugin is older"**: the rules were updated and the plugin was not. Run `claude plugin marketplace update rigor`, then `claude plugin update rigor@rigor --scope user`. If the plugin stays behind, see the next entry.
- **Neither is named**: a version is not written as dotted numbers, or the two differ only in how they are written, so the hook cannot tell which side is older and gives both remedies.

The exact messages are in the [installer reference](INSTALLER.md#the-version-warning). To check by hand, compare the `Version:` that `claude plugin list` shows for `rigor@rigor` with the `installed version:` of `python install.py status`.

## I updated and the plugin is still at the old version

`python install.py update` updates the rules only. The plugin is updated by the two commands you run yourself, `claude plugin marketplace update rigor` and `claude plugin update rigor@rigor --scope user`; run them, start a new session, and compare the `Version:` of `claude plugin list` with the `installed version:` of `python install.py status`. Measured from 0.2.0 to 0.2.1, with Claude Code 2.1.339 on Windows: the second command answers `Plugin "rigor" updated from 0.2.0 to 0.2.1 for scope user. Restart to apply changes.` and `claude plugin list` then shows `Version: 0.2.1`.

Then look at where the marketplace comes from: `claude plugin marketplace list` shows, for `rigor`, a `Source:` line that begins `GitHub` or one that reads `Folder (<path>)`. `claude plugin list` does not show a folder: with the pinned catalog the plugin is a copy in Claude Code's cache (measured with Claude Code 2.1.339 on Windows).

- **The source is a folder, and the new version is in a different folder.** The marketplace still points at the old folder. Before the release 0.2.0 this was measured to leave the plugin at the old version with every command exiting with 0; with the pinned catalog it has not been measured. Either bring the new version into that folder (`git pull` there) and update again, or remove the marketplace and add it again, from the folder that holds the new version or from GitHub.
- **The source is a folder, and the folder was moved or deleted.** Measured with the folder moved away: `claude plugin list` shows `Status: ✘ failed to load` and both update commands exit with 1. Put the folder back, or remove the marketplace and add it again, from a folder that stays where it is or from GitHub.

The commands for both are in the installer reference, under [Update](INSTALLER.md#status-update-and-uninstall).

## rigor-agent-caps is listed as failed to load

`rigor-agent-caps` was an optional plugin of this marketplace and is retired: its two caps now run in a hook of the plugin `rigor`, which asks and reminds and never denies. If you had it installed or enabled, then after `claude plugin marketplace update rigor` the command `claude plugin list` shows it as `failed to load`, with an error that says the plugin is not found in the marketplace, and its hook is no longer registered when a session starts (measured with the real names and the marketplace added from GitHub, on Linux and from a simulated state: see the note below). Remove it, with the scope `claude plugin list` shows for it:

```
claude plugin uninstall rigor-agent-caps@rigor --scope <scope>
```

Measured with Claude Code 2.1.340 on Windows, with a marketplace added from a folder, a throwaway marketplace and plugins under other names (the error read `Plugin caps not found in marketplace probe`) and a `SessionStart` hook; the real names, the marketplace added from GitHub and the `PreToolUse` hook the retired plugin had are covered by the two measurements that follow. The details: [If you had rigor-agent-caps installed](INSTALLER.md#if-you-had-rigor-agent-caps-installed). Measured at the release 0.3.0, with Claude Code 2.1.340 on Windows, in a temporary configuration directory, with the real names and the marketplace added from GitHub: with `rigor-agent-caps` installed and enabled, `claude plugin marketplace update rigor` left it listed as `failed to load` with `Error: Plugin rigor-agent-caps not found in marketplace rigor`, `claude plugin update rigor@rigor --scope user` moved the plugin `rigor` to 0.3.0, and `claude plugin uninstall rigor-agent-caps@rigor --scope user` removed it. Measured afterwards on Linux, in a Debian container with Claude Code 2.1.337, with the real names and the marketplace added from GitHub: with `rigor-agent-caps` 0.2.1 installed and enabled, once the marketplace followed `main` (a simulated state: the marketplace was added at the tag `rigor--v0.2.2` and that `ref` was then removed by hand from `settings.json` and `plugins/known_marketplaces.json`), `claude plugin marketplace update rigor` left it `failed to load` with the same error, and at the start of a session Claude Code's debug log reported `Plugin loading errors: Plugin rigor-agent-caps not found in marketplace rigor` and registered four hooks, the four the plugin `rigor` declares (with `rigor` disabled in the same state it registered none, and with the retired plugin alone loaded it registered one): from that count, the retired plugin's `PreToolUse` hook was not registered, and so it does not run (an inference: no tool call was observed). Not measured: a tool call in that session, which needs credentials, and what an interactive session shows while the plugin is still listed.

## The plugin warns that its rule files are not installed

The plugin is loaded, but `<config>/rules/rigor-core.md` does not exist: the agents, skills, commands and hooks are there and the method itself is not, because the rules only arrive with `install.py`. Run `python install.py install` from your copy of the package. You also see this warning when you [try the plugin without installing](INSTALLER.md#try-it-without-installing).

## The installer refuses to downgrade (exit code 2)

The installed rules are newer than the folder you are running from. Run it from the newer copy, or pass `--allow-downgrade`.

## Does rigor reduce token usage?

No. It spends more time and more tokens than an agent working without it: an independent reviewer on every change to logic and, on complex tasks, a planner. Trivial changes and questions carry no added process, and the rules avoid spending that buys no quality (three review rounds at most unless you authorize one more, a trend stop, handover of long agents), but reducing tokens is not a goal of the package. If spending fewer tokens is your priority, it is not for you. See [What it costs](../README.md#what-it-costs).

---

Back to the [README](../README.md) · [Installer reference](INSTALLER.md) · [User guide](USER_GUIDE.md)
