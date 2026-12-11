# Installer reference

Everything about `install.py` and the commands that go with it: usage, options, exit codes, what it writes, sample output, updating, uninstalling, the optional personal preferences file and what to do if you had the retired plugin `rigor-agent-caps`. The short form is in the [README](../README.md#install); an agent installing for you follows [`AGENTS.md`](../AGENTS.md).

`<config>` is the Claude Code configuration directory: `$CLAUDE_CONFIG_DIR` or, if that variable is not set, `~/.claude`. `<repo>` is the folder of your copy of the repository.

## Contents

- [The two steps](#the-two-steps)
- [Usage and options](#usage-and-options)
- [Exit codes](#exit-codes)
- [Sample output](#sample-output)
- [A source tree the installer refuses](#a-source-tree-the-installer-refuses)
- [A linked rules directory](#a-linked-rules-directory)
- [What goes where](#what-goes-where)
- [What the installer writes and never touches](#what-the-installer-writes-and-never-touches)
- [Status, update and uninstall](#status-update-and-uninstall)
- [The version warning](#the-version-warning)
- [Try it without installing](#try-it-without-installing)
- [Optional personal preferences file](#optional-personal-preferences-file)
- [If you had rigor-agent-caps installed](#if-you-had-rigor-agent-caps-installed)

## The two steps

The rule files are installed by `install.py`, which runs from a copy of the repository on your disk (a clone, or a downloaded and unpacked release), so a copy on your disk is always needed. Keep a copy afterwards: `status`, `update` and `uninstall` are run from one, and updates of the rules arrive through it ([Status, update and uninstall](#status-update-and-uninstall)). The plugin does not depend on it when the marketplace is added from GitHub, which is the main path ([What goes where](#what-goes-where)).

| Step | What it installs | What it needs |
|---|---|---|
| 1 | The rule files and the installer's manifest | The clone (or an unpacked release) and Python. No plugin command can deliver them. |
| 2 | The plugin: agents, skills, commands and hooks | The `claude` command and network access to GitHub. Not the clone. |

Step 1 is `python install.py` (the plan, which writes nothing) followed by `python install.py install`. Step 2 is two commands that you run yourself:

```
claude plugin marketplace add seetrex-ai/rigor
claude plugin install rigor@rigor --scope user
```

Then restart Claude Code (or run `/reload-plugins`) so that the open session sees the plugin. When it finishes, the installer prints these two commands and then the first one in another form, with the path of your folder: that is the alternative for a machine that cannot reach GitHub, which adds the marketplace from the folder, described under [What goes where](#what-goes-where). Use one form or the other, not both.

After the two steps, declare your own projects: until you do, the agent shows you the commands a project's files ask for and waits before it runs anything in the project ([user guide](USER_GUIDE.md#telling-the-agent-that-a-project-is-yours)).

On Linux and macOS the interpreter may be called `python3`. There are no interactive prompts: you read the plan and run it. The `<config>` directory is created if it does not exist, but its parent directories are not: if the parent is missing, `install.py` stops and says so.

## Usage and options

Usage: `python install.py [plan|install|update|uninstall|status] [options]`.

| Subcommand | What it does |
|---|---|
| `plan` | Shows what would be done and writes nothing. It takes the action to preview: `install` (the default), `update` or `uninstall`. With no subcommand at all, `install.py` runs `plan`; `python install.py plan install` is the same thing spelled out. |
| `install` | Installs the rule files. |
| `update` | Refreshes an existing installation to the version of the folder. |
| `uninstall` | Removes what this installer installed. |
| `status` | Shows which rules are installed and whether anyone modified them. |

Options, valid in every subcommand:

| Option | Effect |
|---|---|
| `--with-personal` | Also copies the optional personal preferences file (see [below](#optional-personal-preferences-file)). The copy changes nothing until you edit it. |
| `--allow-downgrade` | Lets `install` and `update` replace an installed version that is newer than the one in the folder. Without it, they stop without touching anything. |

`python install.py --help` lists the subcommands and these two options; `python install.py <subcommand> --help` lists the options of that subcommand.

## Exit codes

| Code | Meaning |
|---|---|
| `0` | Everything went well. |
| `1` | The operating system refused a read or a write. |
| `2` | There is nothing to act on, or the manifest or the folder cannot be trusted. Examples: `update` with nothing installed; an installed version newer than the folder's without `--allow-downgrade`; a missing parent of `<config>`; an unreadable manifest; a package tree with a linked, hard-linked or oversized rule file ([below](#a-source-tree-the-installer-refuses)); a `<config>/rules` directory that is a link ([below](#a-linked-rules-directory)). |
| `3` | There is a `CONFLICT`: a path the installer would write is not provably its own. Examples: a rule file that exists and was not installed by it, or that was modified by hand since. |

In cases `2` and `3` nothing is changed and the message says how to get out. `plan` returns the code that the action it previews would return.

## Sample output

`<repo>` and `<config>` stand for the absolute paths that the real output shows. Under "Next step" the installer prints step 2 in its main form, from GitHub, and then the folder form of its first command, the alternative for a machine that cannot reach GitHub ([The two steps](#the-two-steps)).

`python install.py`, on a machine with no `<config>` directory yet:

```
Plan for 'install' of rigor 0.3.0 (nothing is written by 'plan')
  repository:       <repo>
  config directory: <config>  (would be created)
  installed now:    nothing
Rule files:
  new directory <config>/rules
  new           <config>/rules/rigor-core.md
  new           <config>/rules/rigor-agents.md
Manifest:
  new    <config>/rigor-install.json
Next step, for YOU to run (this installer never runs 'claude'):
  claude plugin marketplace add seetrex-ai/rigor
  claude plugin install rigor@rigor --scope user
If this machine cannot reach GitHub, run this in place of the first command:
  claude plugin marketplace add "<repo>"
Use one form or the other, not both: the folder form ties the marketplace to this folder, which must then stay where it is.
Then restart Claude Code (or run /reload-plugins) so that it loads the plugin.
Result: no conflicts. Run 'python install.py install' with the same options to apply.
```

`python install.py install`:

```
Installing rigor 0.3.0 into <config>
Rule files:
  installed <config>/rules/rigor-core.md
  installed <config>/rules/rigor-agents.md
Done. Manifest: <config>/rigor-install.json
Next step, for YOU to run (this installer never runs 'claude'):
  claude plugin marketplace add seetrex-ai/rigor
  claude plugin install rigor@rigor --scope user
If this machine cannot reach GitHub, run this in place of the first command:
  claude plugin marketplace add "<repo>"
Use one form or the other, not both: the folder form ties the marketplace to this folder, which must then stay where it is.
Then restart Claude Code (or run /reload-plugins) so that it loads the plugin.
```

`python install.py status`, with exit code 0:

```
rigor status
  config directory:   <config>
  repository version: 0.3.0
  installed version:  0.3.0
Rule files:
  unmodified       <config>/rules/rigor-agents.md
  unmodified       <config>/rules/rigor-core.md
The plugin is not handled by this installer; to see it, run: claude plugin list
```

**When you have a user-level `CLAUDE.md`.** If `<config>/CLAUDE.md` exists, the plan of an installation or of an update, `install`, `update` and `status` each end with one more line (in `status`, after the line about the plugin):

```
NOTE: there is a user-level CLAUDE.md in <config>. Claude Code loads it together with the rigor rules. This installer has not read or changed it. See the README section "Your CLAUDE.md".
```

The installer only checks that the file exists; what to do about it is in the README, [Your CLAUDE.md](../README.md#your-claudemd).

**The path in the marketplace command.** In the folder form of that command, `install.py` prints the path of the repository with forward slashes and inside double quotes, a form that Git Bash, PowerShell, cmd and the POSIX shells all accept. Paste the command as printed. If the path contains a character that is still special inside double quotes in some shells, the installer adds a `NOTE` that names it: quote the path the way your shell needs before you run the command.

## A source tree the installer refuses

The rule files that `install.py` reads from the package are copied into `<config>`, where Claude Code loads them into every session. A copy of the package in which a rule file is a link to some private file would have that file copied there. So the installer reads nothing from the package through a link, a hard link included: a file with a second name shares its content with a file that may sit outside the package, and nothing in its own path shows it. `install`, `update` and the plans that preview them stop with exit code `2`, changing nothing, when a file they would read:

- is a symbolic link, a Windows junction or any other reparse point, or is not a regular file;
- is a hard link, that is, a file with more than one name;
- sits behind a folder that is a link (for example `rules/` or `rules/optional/`);
- resolves to a place outside the repository;
- is larger than 1 MB (1,048,576 bytes), which no file of the package is.

The message names the file and the reason. With `rules/optional` replaced by a junction, `python install.py plan install --with-personal` prints (measured on Windows; `<repo>` stands for the absolute path the real output shows):

```
ERROR: rules/optional/rigor-personal.example.md in the repository is behind a link (<repo>\rules\optional is not a real directory). The package tree is not trustworthy as it is. Get a clean copy ('git clone' from the original repository) and run it from there. Nothing was changed.
```

And with a `rules/rigor-core.md` of more than 1 MB:

```
ERROR: rules/rigor-core.md in the repository is larger than 1048576 bytes, which no file of this package is. The package tree is not trustworthy as it is. Get a clean copy ('git clone' from the original repository) and run it from there. Nothing was changed.
```

The other reasons read `is a link, not a regular file`, `is not a regular file`, `is a hard link (the file has 2 names), not a file of its own` (with the number of names the file has) and `resolves to a place outside the repository`, with the same ending. The way out is the one the message gives: a clean `git clone`, and the installer run from there.

## A linked rules directory

`install` and `update` do not write through a `<config>/rules` directory that is a symbolic link, a Windows junction or another reparse point: the rule files would land wherever the link points, outside the configuration directory, and the plugin's version check does not follow such a link either. They stop with exit code `2`, changing nothing, and no option lifts this. With `<config>/rules` replaced by a junction, `python install.py install` prints (measured on Windows; `<config>` stands for the absolute path the real output shows):

```
ERROR: the rules directory <config>\rules is a link (a symlink, a junction or another reparse point), and this installer does not write through a linked rules directory: the rule files would land wherever the link points, outside the config directory. Replace the link by a real directory (remove the link, create the directory in its place and move your files into it), then run again. 'uninstall' still removes rigor's own files through the link. Nothing was changed.
```

`plan install` and `plan update` give the same reason after the words `'install' would stop before changing anything:` and return `2` as well.

`uninstall` is not bound by this, so that what was installed can always be taken away: it removes rigor's own rule files through the link and leaves the link itself in place. `status` still works, exits with `0` and adds this line:

```
NOTE: <config>\rules is a link: 'install' and 'update' do not write through a linked rules directory (replace the link by a real directory); 'uninstall' does.
```

## What goes where

| What | Where it goes | Who puts it there |
|---|---|---|
| Rules `rigor-core.md` and `rigor-agents.md` | `<config>/rules/` | `install.py` (a copy) |
| Installer manifest `rigor-install.json` | `<config>/` | `install.py` |
| Plugin `rigor`: agents `rigor:planner` and `rigor:blind-reviewer`, six skills, two commands and four hooks | `<config>/plugins/cache/rigor/rigor/<version>/`, a copy that Claude Code makes from the commit the catalog pins (see below) | you, with `claude plugin install rigor@rigor --scope user` |

A plugin cannot deliver user-level instructions: that is why the two rule files are copied by `install.py` and not by the plugin.

**Where the plugin comes from.** Since the release 0.2.0 the catalog (`.claude-plugin/marketplace.json`) names the plugin's source as a git source pinned to the release tag and its commit (`ref` and `sha`; see [RELEASING.md](../RELEASING.md)). Everything below was measured with Claude Code 2.1.339 on Windows, in an empty configuration directory, with the catalog pinned to `rigor--v0.2.0`. Linux was measured at 0.3.0, in a Debian container with Claude Code 2.1.337: from GitHub, the install, `install.py status`, `install.py plan update` and the plugin's update at the same version, and the uninstall, every command exiting with 0. macOS was not measured.

**Adding the marketplace straight from GitHub** (`claude plugin marketplace add seetrex-ai/rigor`), the main path. Measured:

- both commands of step 2 exit with `0`, and `claude plugin marketplace list` shows `rigor` with `Source: GitHub (<owner>/rigor)`, where `<owner>` stands for the owner part of the repository address, which the real output shows;
- Claude Code keeps its own clone of the repository in `<config>/plugins/marketplaces/rigor` and installs the plugin into `<config>/plugins/cache/rigor/rigor/0.2.0/`, with the same files as `plugins/rigor` at the tag;
- `claude plugin list` shows this, with no line that names a folder:

  ```
    ❯ rigor@rigor
      Version: 0.2.0
      Scope: user
      Status: ✔ enabled
  ```

- the plugin does not depend on your clone: with the clone moved away, `claude plugin list` shows the same, and `python install.py status` works from the moved folder;
- it delivers nothing of the rules: with the plugin installed this way and no rule files, the plugin's version check answers with the notice that the rule files are not installed ([The version warning](#the-version-warning)), and it is silent once `python install.py install` has run.

**Adding the marketplace from a folder** (`claude plugin marketplace add "<repo>"`, the alternative the installer prints for a machine that cannot reach GitHub). The marketplace then points at that folder: keep it where it is. Measured:

- the plugin is installed into the same cache directory, from the pinned commit, and is not read from the folder; `claude plugin list` prints the same four lines, and `claude plugin marketplace list` shows `Source: Folder (<repo>)`. So what you pull or edit in the folder does not change the installed plugin;
- with the folder moved away, `claude plugin list` shows `rigor@rigor` with `Status: ✘ failed to load` (`claude plugin list --json` gives the reason as `Marketplace rigor failed to load: cache-miss`), `claude plugin marketplace update rigor` exits with `1` (`ENOENT`, naming the old path) and `claude plugin update rigor@rigor --scope user` exits with `1` (`Plugin "rigor" not found`). With the folder back in its place the status is `✔ enabled` again. Whether a session still loads the plugin while the folder is missing was not measured.

**Changing from one to the other.** Measured:

- with the marketplace added from GitHub, `claude plugin marketplace add "<repo>"` exits with `0` and moves the marketplace to the folder; its message says `Marketplace 'rigor' was already added from github:<owner>/rigor and now points at dir:<repo>`. That is why the two forms of step 2 are not to be combined;
- with the marketplace added from a folder, `claude plugin marketplace add seetrex-ai/rigor` exits with `1` and changes nothing (`Cannot add marketplace "rigor": its source doesn't match its extraKnownMarketplaces entry in user or managed settings`). To change to GitHub, remove the marketplace first and install again:

  ```
  claude plugin marketplace remove rigor
  claude plugin marketplace add seetrex-ai/rigor
  claude plugin install rigor@rigor --scope user
  ```

  After that sequence the plugin is `✔ enabled` at the same version and no longer depends on the folder. The first command uninstalls every plugin installed from the marketplace and says that it deletes their saved data where it can ([Uninstall](#status-update-and-uninstall), below).

**Before the release 0.2.0** the catalog gave the sources as relative paths (`./plugins/rigor`). Measured then, with the same Claude Code version: the plugin was read from the folder and not from a cached copy, `claude plugin list` showed `Read from: <repo>/plugins/rigor`, and `claude plugin update` answered "rigor is read from its folder". None of that holds for the pinned catalog.

## What the installer writes and never touches

- `install.py` writes neither `CLAUDE.md` nor `settings.json`, and it runs neither `claude` nor any other program. It writes only the rules of the [table above](#what-goes-where), its manifest and, while it works, temporary files of its own that it removes itself.
- `install.py` only overwrites or deletes a file if its manifest proves that it installed the file itself and that nobody has touched it since. Otherwise it stops with `CONFLICT` without changing anything and says what to do to go on.
- `install.py` does not read or change your `CLAUDE.md`: it only checks whether one exists and, if it does, refers you to the README section [Your CLAUDE.md](../README.md#your-claudemd).
- The `claude plugin` commands that you run yourself do add entries to `settings.json`, and removing the plugin and the marketplace leaves empty keys in it.
- The package ships no settings file.

## Status, update and uninstall

```
python install.py status
python install.py plan update
python install.py plan uninstall
```

The first says which rules are installed and whether anyone modified them; the other two show what an update would do and what would be removed, without writing. `status` reports on the rules only. To see the plugin, run `claude plugin list`: the `Version:` it shows for `rigor@rigor` must equal the `installed version:` of `status`. That comparison, not the plugin merely being listed, is the check after an installation or an update.

**Update.** Bring the new version into your clone (`git pull` there) and, from it:

```
python install.py update
claude plugin marketplace update rigor
claude plugin update rigor@rigor --scope user
```

The first command refreshes the rules to the version of the folder; the other two, which you run yourself, refresh the plugin. Then compare the versions: `claude plugin list` and `python install.py status` must show the same one. Nothing updates by itself: in Claude Code, automatic updating is off by default for marketplaces other than the official ones. If the rules and the plugin end up at different versions, the plugin warns about it when a session starts ([The version warning](#the-version-warning)).

If you had the plugin `rigor-agent-caps` installed, the update of the marketplace leaves it listed as `failed to load`, and it is removed with one more command (measured with the real names and the marketplace added from GitHub on Windows, and on Linux from a simulated state; its removal with that command was measured on Windows): [If you had rigor-agent-caps installed](#if-you-had-rigor-agent-caps-installed).

What is measured and what is not, for the pinned catalog and Claude Code 2.1.339 on Windows:

- **Measured: an update from an earlier version, 0.2.0 to 0.2.1** ([RELEASING.md](../RELEASING.md), step 7). With the marketplace added from GitHub, `claude plugin marketplace update rigor` exits with `0` and answers `Successfully updated marketplace: rigor`, and `claude plugin update rigor@rigor --scope user` answers `Plugin "rigor" updated from 0.2.0 to 0.2.1 for scope user. Restart to apply changes.`; `claude plugin list` then shows `Version: 0.2.1` and `✔ enabled`, and the cache holds both folders, `0.2.0` and `0.2.1`. From a clone at the new version, `python install.py status` showed `installed version:  0.2.0  (differs from the repository: run 'update')`, `python install.py update` exited with `0`, and `status` then showed `installed version:  0.2.1`; the version hook of the updated plugin printed nothing. With the marketplace added from a folder and the new version pulled into that same folder, the two `claude plugin` commands gave the same answers and `Version: 0.2.1`. Outside this list's Windows measurements: on Linux, with Claude Code 2.1.337, the plugin's update from 0.2.1 to 0.3.0 was measured at 0.3.0, from a simulated state ([If you had rigor-agent-caps installed](#if-you-had-rigor-agent-caps-installed)); macOS has not been measured.
- **Measured, at the same version:** with the marketplace added from GitHub and with it added from a folder, `claude plugin marketplace update rigor` exits with `0` and `claude plugin update rigor@rigor --scope user` exits with `0` and answers `rigor is already at the latest version (0.2.0)`. `python install.py plan update` exits with `0` and shows both rule files as `unchanged`.
- **Measured:** with the marketplace added from GitHub, `python install.py status` and `python install.py plan update` work from a clone in any folder, so the clone you update the rules from need not be the one you installed from.

**If the marketplace was added from a folder and the new version is in a different folder** (a second clone, a release unpacked next to the old one). The marketplace still points at the old folder. Measured before the release 0.2.0, with relative sources: run from the new folder, the three commands above all exit with `0`; the rules go up and the plugin stays at the old version, and from then on the version warning comes at every session start, in its form "the plugin is older". With the pinned catalog this case has **not been measured**; what is measured is that the two `claude plugin` update commands exit with `1` when the old folder no longer exists ([What goes where](#what-goes-where)). The way out, in either state, is to remove the marketplace and add it again in the form it had, from the new folder. From the new folder:

```
python install.py update
claude plugin marketplace remove rigor
claude plugin marketplace add "<path of the new folder>"
claude plugin install rigor@rigor --scope user
```

If you want the marketplace to come from GitHub from now on, the third command is `claude plugin marketplace add seetrex-ai/rigor` instead. After adding it from the new folder, that folder is the one that must stay where it is: the marketplace points at it. After adding it from GitHub, the folder is needed only for `install.py status`, `update` and `uninstall`. This is the case that the line `python install.py update` prints after the two update commands sends you here for (`If it was added from a folder other than this one, see docs/INSTALLER.md, 'Status, update and uninstall', before you run them.`).

Measured at the same version, with the GitHub form: after the last three commands `claude plugin list` shows `rigor@rigor` at `Version: 0.2.0`, `✔ enabled`, the same version as `python install.py status`. Two things to know. `claude plugin marketplace remove rigor` uninstalls every plugin installed from the marketplace, which is why the last command installs `rigor` again. The command says that the removal "also deletes their saved options, secrets and data where it can", which includes the guard's log when it is kept in the plugin's data folder (measured on Linux, in a Debian container with Claude Code 2.1.337: the plugins' data folders, with a file placed where the log is kept, were gone afterwards; the same on Windows 11 with Claude Code 2.1.345, in a temporary configuration directory), so copy the log first if you want it.

**Uninstall.** In this order:

```
python install.py uninstall
claude plugin uninstall rigor@rigor --scope user
claude plugin marketplace remove rigor
```

1. `install.py uninstall` removes only what the installer put there: the rules, the manifest and the directories it created itself, if they are left empty. A rule you modified by hand is not deleted: it is left in place and you are told.
2. `claude plugin uninstall` removes the plugin. It also deletes the plugin's data folder, the guard's log included when it is kept there, unless `--keep-data` is added (Claude Code's own help: `--keep-data  Preserve the plugin's persistent data directory`; measured on Linux, in a Debian container with Claude Code 2.1.337, with a file placed where the log is kept: the folder was gone after the command; the same on Windows 11 with Claude Code 2.1.345, in a temporary configuration directory, where with `--keep-data` the file was kept): copy `command_guard.jsonl` first if you want to keep it.
3. `claude plugin marketplace remove rigor` removes the marketplace. Measured: that command uninstalls every plugin installed from that marketplace. It also says that the removal deletes the plugins' saved data "where it can" (measured on Linux, in a Debian container with Claude Code 2.1.337, with a file placed where the log is kept: the plugins' data folders were gone afterwards; the same on Windows 11 with Claude Code 2.1.345, in a temporary configuration directory).

The two `claude` commands leave empty keys in `settings.json` and Claude Code's own leftovers in its `plugins/` folder; they are harmless and `install.py` does not touch them.

## The version warning

When a session starts (not on a resume, a clear or a compaction), a hook of the plugin compares the version the installer recorded in `<config>/rigor-install.json` with the version in the plugin's `plugin.json`. When both are known and differ, it shows one of three warnings. A version written as numbers separated by dots is compared number by number, after dropping the zeros at its end: `0.2` and `0.2.0` compare as equal, and `0.10.0` is newer than `0.9.0`. Two strings that differ and compare as equal, such as those two, get the third warning below. `install.py` compares versions the same way when it refuses a downgrade. Here with rules at 0.1.0 and the plugin at 0.2.0:

```
The rigor rules (version 0.1.0) and the rigor plugin (version 0.2.0) are out of step: the rules are older. To update them, update your copy of https://github.com/seetrex-ai/rigor (`git pull` in a clone), then `python install.py update` from it.
```

With rules at 0.3.0 and the plugin at 0.2.0:

```
The rigor rules (version 0.3.0) and the rigor plugin (version 0.2.0) are out of step: the plugin is older. To update it, run `claude plugin marketplace update rigor`, then `claude plugin update rigor@rigor --scope user`; if it stays behind, see docs/INSTALLER.md in https://github.com/seetrex-ai/rigor.
```

And when one of the two is not written as dotted numbers, or they differ only in how they are written, the hook cannot tell which side is older and gives both remedies (here with a manifest whose version reads `abc`):

```
The rigor rules (version abc) and the rigor plugin (version 0.2.0) are out of step. If the rules are the older side, update your copy of https://github.com/seetrex-ai/rigor (`git pull` in a clone), then `python install.py update` from it. If the plugin is, run `claude plugin marketplace update rigor`, then `claude plugin update rigor@rigor --scope user`; if it stays behind, see docs/INSTALLER.md in https://github.com/seetrex-ai/rigor.
```

The two commands of the second message are the ones of [Update](#status-update-and-uninstall); their effect from 0.2.0 to 0.2.1 is measured there. If the plugin stays behind after them, look at where the marketplace comes from: "If the marketplace was added from a folder and the new version is in a different folder", [above](#status-update-and-uninstall).

Otherwise, when `<config>` exists and holds no `rules/rigor-core.md`, the hook shows a fourth message, at most once a day when Claude Code gives the plugin a data folder:

```
The rigor plugin is active, but its rule files are not installed, so the method is not in force. To install them, run `python install.py install` from a clone of https://github.com/seetrex-ai/rigor.
```

A `<config>/rules` that is a link is not followed, and nothing is said about the rule files then. The hook fails open: on any error it shows nothing.

## Try it without installing

From the repository folder, load the plugin for one session only:

```
claude --plugin-dir plugins/rigor
```

This gives you the agents, the skills, the commands and the hooks, but not the rules: the rules only arrive with `install.py`, and at startup the plugin warns that its rule files are not installed. When the session is closed nothing is left installed.

## Optional personal preferences file

[`rules/optional/rigor-personal.example.md`](../rules/optional/rigor-personal.example.md) holds examples of preferences that are not part of the method: a reply language with the code in English (Spanish is the example value), not cutting work short for time or cost, and omitting certain trailers in commits. It is not installed by default.

**An unedited copy changes nothing.** The examples sit inside a fenced block, and the file says so itself: nothing in it is in force until you write it outside that block. Copy out the examples you want and adapt them, and delete the rest.

With `--with-personal`, the installer copies the file once to `<config>/rules/rigor-personal.md`. From then on it is yours; updates do not refresh it. `uninstall` treats it like the rules: it deletes it if it is still identical to what was copied, and keeps it, with a warning, if you edited it. The installer prints the same `installed` line for it as for the rule files and adds no notice of its own.

## If you had rigor-agent-caps installed

`rigor-agent-caps` was an optional second plugin of this marketplace, off by default. Its single hook denied further tools to a subagent that had gone past 150 calls and denied launching a review labeled round 4 or later, even one you had authorized. It is retired: the catalog no longer lists it, and nothing has to be installed or enabled in its place. Its two caps run in a hook of the plugin `rigor` (`agent_caps.py`), for everyone who has the plugin, and that hook asks and reminds and never denies: a review labeled round 4 or later makes Claude Code ask you to confirm, and a subagent past 150 tool calls gets a handover reminder and keeps its tools. What the hook does is in [What is in the box](COMPONENTS.md#hooks) and in the [user guide](USER_GUIDE.md#9-subagents-and-long-work).

If you never installed it, there is nothing to do. If you installed or enabled it:

- After `claude plugin marketplace update rigor`, `claude plugin list` shows it as `failed to load`, with an error that says the plugin is not found in the marketplace, and its hook no longer runs. That is what was measured with a marketplace added from a folder, a throwaway marketplace and plugins under other names, and a `SessionStart` hook, where the error read `Plugin caps not found in marketplace probe`; with the real names, the marketplace added from GitHub and the `PreToolUse` hook the retired plugin had, see the measurements at the end of this section.
- Remove it with the scope that `claude plugin list` shows for it (`user`, if you installed it as this page said):

  ```
  claude plugin uninstall rigor-agent-caps@rigor --scope <scope>
  ```

- The call counters it kept in its own data folder, when Claude Code gave it one, are not read or migrated: the hook of the plugin `rigor` keeps its own, under `<config>/plugins/data/rigor-rigor/state`, and does not touch the old folder. When Claude Code gave it no data folder, the old hook kept them in `<config>/hooks/state`, which is also where the new hook keeps its own in that case: there the old counters are the same files, and they keep being counted and pruned as before (reproduced: three calls of the old script and one of the new, same session and agent, leave one counter of 4 bytes).

What is measured and what is not, with Claude Code 2.1.340 on Windows unless said otherwise. **Measured**, with a marketplace added from a folder, under other names than the real ones, and a plugin whose hook runs at session start: once its entry is out of the catalog the plugin is listed as `failed to load`, its hook stops running, and `claude plugin uninstall` removes it. The real names, the marketplace added from GitHub and the hook that runs before a tool call are covered by the two measurements that follow. macOS was not measured. Measured at the release 0.3.0, with Claude Code 2.1.340 on Windows, in a temporary configuration directory, with the real names and the marketplace added from GitHub: with `rigor-agent-caps` installed and enabled, `claude plugin marketplace update rigor` left it listed as `failed to load` with `Error: Plugin rigor-agent-caps not found in marketplace rigor`, `claude plugin update rigor@rigor --scope user` moved the plugin `rigor` to 0.3.0, and `claude plugin uninstall rigor-agent-caps@rigor --scope user` removed it. Measured afterwards on Linux, in a Debian container with Claude Code 2.1.337, with the real names and the marketplace added from GitHub: with `rigor-agent-caps` 0.2.1 installed and enabled, once the marketplace followed `main` (a simulated state: the marketplace was added at the tag `rigor--v0.2.2` and that `ref` was then removed by hand from `settings.json` and `plugins/known_marketplaces.json`), `claude plugin marketplace update rigor` left it `failed to load` with the same error, and at the start of a session Claude Code's debug log reported `Plugin loading errors: Plugin rigor-agent-caps not found in marketplace rigor` and registered four hooks, the four the plugin `rigor` declares (with `rigor` disabled in the same state it registered none, and with the retired plugin alone loaded it registered one): from that count, the retired plugin's `PreToolUse` hook was not registered, and so it does not run (an inference: no tool call was observed). Not measured: a tool call in that session, which needs credentials, and what an interactive session shows while the plugin is still listed.

---

Back to the [README](../README.md) · [FAQ and troubleshooting](FAQ.md) · [User guide](USER_GUIDE.md)
