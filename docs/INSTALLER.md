# Installer reference

Everything about `install.py` and the commands that go with it: usage, options, exit codes, what it writes, sample output, updating, uninstalling and the two optional parts. The short form is in the [README](../README.md#install); an agent installing for you follows [`AGENTS.md`](../AGENTS.md).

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
- [Optional plugin rigor-agent-caps](#optional-plugin-rigor-agent-caps)

## The two steps

The rule files are installed by `install.py`, which runs from a copy of the repository on your disk (a clone, or a downloaded and unpacked release), so a copy on your disk is always needed. Keep the folder afterwards, where it is: step 2 points Claude Code at it, and updates arrive through it ([Status, update and uninstall](#status-update-and-uninstall)).

| Step | What it installs | What it needs |
|---|---|---|
| 1 | The rule files and the installer's manifest | The clone (or an unpacked release) and Python. No plugin command can deliver them. |
| 2 | The plugin: agents, skills, commands and hooks | The same folder, added as a marketplace, and the `claude` command. |

Step 1 is `python install.py` (the plan, which writes nothing) followed by `python install.py install`. Step 2 is the two `claude plugin` commands that the installer prints when it finishes, with the path of your folder already filled in, and that you run yourself. Then restart Claude Code (or run `/reload-plugins`) so that the open session sees the plugin.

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

`<repo>` and `<config>` stand for the absolute paths that the real output shows.

`python install.py`, on a machine with no `<config>` directory yet:

```
Plan for 'install' of rigor 0.2.0 (nothing is written by 'plan')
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
  claude plugin marketplace add "<repo>"
  claude plugin install rigor@rigor --scope user
Then restart Claude Code (or run /reload-plugins) so that it loads the plugin.
Result: no conflicts. Run 'python install.py install' with the same options to apply.
```

`python install.py install`:

```
Installing rigor 0.2.0 into <config>
Rule files:
  installed <config>/rules/rigor-core.md
  installed <config>/rules/rigor-agents.md
Done. Manifest: <config>/rigor-install.json
Next step, for YOU to run (this installer never runs 'claude'):
  claude plugin marketplace add "<repo>"
  claude plugin install rigor@rigor --scope user
Then restart Claude Code (or run /reload-plugins) so that it loads the plugin.
```

`python install.py status`, with exit code 0:

```
rigor status
  config directory:   <config>
  repository version: 0.2.0
  installed version:  0.2.0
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

**The path in the marketplace command.** `install.py` prints the path of the repository with forward slashes and inside double quotes, a form that Git Bash, PowerShell, cmd and the POSIX shells all accept. Paste the command as printed. If the path contains a character that is still special inside double quotes in some shells, the installer adds a `NOTE` that names it: quote the path the way your shell needs before you run the command.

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
| Plugin `rigor`: agents `rigor:planner` and `rigor:blind-reviewer`, six skills, two commands and three hooks | With today's catalog, Claude Code reads it from `<repo>/plugins/rigor` (see below) | you, with `claude plugin install rigor@rigor --scope user` |

A plugin cannot deliver user-level instructions: that is why the two rule files are copied by `install.py` and not by the plugin.

**A marketplace added from a folder points at that folder.** Keep it where it is. What that means for the plugin depends on how the catalog (`.claude-plugin/marketplace.json`) names the plugin's source, so this is stated for the state it was measured in:

- **The catalog as it is today: plugin sources given as relative paths (`./plugins/rigor`), before the first release.** Measured with Claude Code 2.1.339 on Windows: the plugin is read from that folder and not from a cached copy. `claude plugin list` shows it as `Read from: <repo>/plugins/rigor`, and `claude plugin update` answers "rigor is read from its folder". So deleting or moving the folder breaks the plugin, and whatever you change in it applies at the next session start or `/reload-plugins`.
- **A catalog whose sources are pinned to a git reference and its sha**, which is what a release leaves ([RELEASING.md](../RELEASING.md)). Measured in review, with the marketplace added from a local clone: the plugin is installed into Claude Code's cache from the pinned commit and is not read from the clone. The statements of this page and of the README about keeping the folder and about updating are re-checked when the first release pins the catalog.

**Adding the marketplace straight from GitHub.** Claude Code can also add a marketplace from a GitHub repository (`claude plugin marketplace add seetrex-ai/rigor`), without pointing at a folder. That path has **not been tested** for this repository, so the tested instructions are the ones with the folder. It would replace only the first command of step 2: the rule files still need the clone and `install.py`.

## What the installer writes and never touches

- `install.py` writes neither `CLAUDE.md` nor `settings.json`, and it runs neither `claude` nor any other program. It writes only the rules of the [table above](#what-goes-where), its manifest and, while it works, temporary files of its own that it removes itself.
- `install.py` only overwrites or deletes a file if its manifest proves that it installed the file itself and that nobody has touched it since. Otherwise it stops with `CONFLICT` without changing anything and says what to do to go on.
- `install.py` does not read or change your `CLAUDE.md`: it only checks whether one exists and, if it does, refers you to the README section [Your CLAUDE.md](../README.md#your-claudemd).
- The `claude plugin` commands that you run yourself do add entries to `settings.json`, and removing the plugin and the marketplace leaves empty keys in it.
- The package ships no settings file.
- `install.py` does not install the optional plugin `rigor-agent-caps`.

## Status, update and uninstall

```
python install.py status
python install.py plan update
python install.py plan uninstall
```

The first says which rules are installed and whether anyone modified them; the other two show what an update would do and what would be removed, without writing. `status` reports on the rules only. To see the plugin, run `claude plugin list`: the `Version:` it shows for `rigor@rigor` must equal the `installed version:` of `status`. That comparison, not the plugin merely being listed, is the check after an installation or an update.

**Update.** The marketplace points at the folder it was added from, and with today's catalog the plugin is read from that folder ([above](#what-goes-where)). So bring the new version into that **same folder** (`git pull` there) and, from it:

```
python install.py update
claude plugin marketplace update rigor
claude plugin update rigor@rigor --scope user
```

The first command refreshes the rules to the version of the folder; the other two, which you run yourself, refresh the plugin. Then compare the versions: `claude plugin list` and `python install.py status` must show the same one (measured: after a version change in the same folder, both do). Nothing updates by itself: in Claude Code, automatic updating is off by default for marketplaces other than the official ones. If the rules and the plugin end up at different versions, the plugin warns about it when a session starts ([The version warning](#the-version-warning)).

**If the new version is in a different folder** (a second clone, a release unpacked next to the old one), the three commands above are not enough. Measured: run from the new folder, all three exit with `0`; the rules go up and the plugin stays at the old version, because the marketplace is still read from the old folder (`claude plugin update` answers "rigor is read from its folder, <old folder>: nothing to update"), and from then on the version warning comes at every session start, in its form "the plugin is older". Remove the marketplace and add it again from the new folder. From the new folder:

```
python install.py update
claude plugin marketplace remove rigor
claude plugin marketplace add "<path of the new folder>"
claude plugin install rigor@rigor --scope user
```

Measured with Claude Code 2.1.339 on Windows: after this sequence `claude plugin list` and `python install.py status` show the same version, and the version warning is gone. `python install.py update` prints the last two commands with the path filled in, under "If you never installed the plugin, run these two instead". Three things to know: `claude plugin marketplace remove rigor` uninstalls every plugin installed from the marketplace, so install and enable `rigor-agent-caps` again if you use it; the command says that the removal "also deletes their saved options, secrets and data where it can", which may include the guard's log when it is kept in the plugin's data folder (according to the command's own message; not verified), so copy the log first if you want it; and the new folder is now the one to keep.

**Uninstall.** In this order:

```
python install.py uninstall
claude plugin uninstall rigor@rigor --scope user
claude plugin marketplace remove rigor
```

1. `install.py uninstall` removes only what the installer put there: the rules, the manifest and the directories it created itself, if they are left empty. A rule you modified by hand is not deleted: it is left in place and you are told.
2. `claude plugin uninstall` removes the plugin.
3. `claude plugin marketplace remove rigor` removes the marketplace. Measured: that command uninstalls every plugin installed from that marketplace, so skip it if you still use another one (for example `rigor-agent-caps`). It also says that the removal deletes the plugins' saved data "where it can", which may include the guard's log (according to the command's own message; not verified).

The two `claude` commands leave empty keys in `settings.json` and Claude Code's own leftovers in its `plugins/` folder; they are harmless and `install.py` does not touch them.

## The version warning

When a session starts (not on a resume, a clear or a compaction), a hook of the plugin compares the version the installer recorded in `<config>/rigor-install.json` with the version in the plugin's `plugin.json`. When both are known and differ, it shows one of three warnings. A version written as numbers separated by dots is compared number by number, after dropping the zeros at its end: `0.2` and `0.2.0` compare as equal, and `0.10.0` is newer than `0.9.0`. Two strings that differ and compare as equal, such as those two, get the third warning below. `install.py` compares versions the same way when it refuses a downgrade. Here with rules at 0.1.0 and the plugin at 0.2.0:

```
The rigor rules (version 0.1.0) and the rigor plugin (version 0.2.0) are out of step: the rules are older. To update them, run `python install.py update` from the folder the plugin is read from (the clone of https://github.com/seetrex-ai/rigor that the marketplace was added from).
```

With rules at 0.3.0 and the plugin at 0.2.0:

```
The rigor rules (version 0.3.0) and the rigor plugin (version 0.2.0) are out of step: the plugin is older. The rules were updated from another folder than the one the marketplace was added from, and the plugin is still read from that one: see docs/INSTALLER.md, "Status, update and uninstall", in https://github.com/seetrex-ai/rigor (updating from another folder).
```

And when one of the two is not written as dotted numbers, or they differ only in how they are written, the hook cannot tell which side is older and gives both remedies (here with a manifest whose version reads `abc`):

```
The rigor rules (version abc) and the rigor plugin (version 0.2.0) are out of step. If the rules are the older side, run `python install.py update` from the folder the plugin is read from (the clone of https://github.com/seetrex-ai/rigor that the marketplace was added from). If the plugin is, see docs/INSTALLER.md, "Status, update and uninstall", in https://github.com/seetrex-ai/rigor (updating from another folder).
```

The procedure the second message points to is "If the new version is in a different folder", [above](#status-update-and-uninstall).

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

## Optional plugin rigor-agent-caps

It is a second plugin of the same marketplace, with a single hook that enforces two caps: it denies further tools to a subagent that has gone past 150 calls (so that it hands over and a new one takes its place), and it denies launching a fourth review round.

It is off by default: `install.py` does not install it and the marketplace declares it disabled. To use it, with the marketplace already added:

```
claude plugin install rigor-agent-caps@rigor --scope user
claude plugin enable rigor-agent-caps@rigor
```

When you install it, Claude Code warns with "This plugin is disabled by default" and leaves it off until you run the second command (or enable it from `/plugin`).

The hook recognizes a review round by the label the agent puts in the task description ("review round N"). It denies every review labeled round 4 or later and has no way to know what you authorized.

> [!IMPORTANT]
> The rules let you authorize one more review round after the cap. With this plugin enabled, that fourth round is denied **even if you authorize it**, and the agent does not work around a denial. To allow the round, disable the plugin first and enable it again afterwards:
>
> ```
> claude plugin disable rigor-agent-caps@rigor
> ```

---

Back to the [README](../README.md) · [FAQ and troubleshooting](FAQ.md) · [User guide](USER_GUIDE.md)
