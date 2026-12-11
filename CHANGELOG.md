# Changelog

What changed in each release of rigor. A release is the tag `rigor--vX.Y.Z`; how one is made is in [RELEASING.md](RELEASING.md), and how to update is in the [installer reference](docs/INSTALLER.md#status-update-and-uninstall).

## Unreleased

**Plugin**

- The command guard reads the script handed to a program that reads it again as it has its words, and as the text the program rebuilds from them, split again. These readings approximate each program's own parser; what they miss is listed in [`KNOWN_GAPS.md`](plugins/rigor/hooks/KNOWN_GAPS.md). `eval` (also `builtin eval` and `eval --`), `cmd`, `powershell`, `pwsh` and `Invoke-Expression` join the words of their script with spaces, which can split a quoted word (`eval rm -rf "x /"` runs `rm -rf x /`); cmd also drops each `^`, a final one too (`.gi^t` and `.git^` are `.git`). Before, such a script was read only as the guard had its words, and `eval rm -rf "x /"` was allowed. An extra reading can only add a denial.
- The script of `trap` is read, with the Bash tool: with two or more arguments, after `-p`, `-l` and `--`, the first is the script. cmd's script also starts after `/r`, after a switch found anywhere in a word (`/d/c`, `/e:on/c`, `x/c`) and after a switch glued to it (`/c"rd ..."`), past the delimiters cmd skips (`/c,rd`); `rd //s //q`, as Git Bash writes `/s /q`, is read as `rd /s /q`. With the PowerShell tool, a stop-parsing token `--%` given to `cmd`, `powershell` or `pwsh` is also read as absent. `Invoke-Expression -Command:TEXT` reads TEXT as the script, and the common parameters given to `Invoke-Expression` before its script (`-Verbose`, `-ErrorAction 0`, `-ov:x`, `-ea: 0`, `-Verbose: $true`, `-ProgressAction 0`, written with an en dash, an em dash or a horizontal bar too), and a `--` that ends them (`––` too), are skipped: `iex -ea 0 'Remove-Item -Recurse -Force .git'` and `iex -- 'Remove-Item -Recurse -Force .git'` are denied. The script of `pwsh -WorkingDirectory DIR` (`-wd`) is judged as after a `cd DIR` (and as earlier versions read it, from the directory of the command), in each distinct directory given, up to four; a `cd` to a directory longer than 4 096 characters leaves the guard unsure of the directory. The options of `powershell` and `pwsh` are read as PowerShell reads them: written `-x`, `/x` or `--x`, or with an en dash, an em dash or a horizontal bar in place of each `-` (`pwsh –c ...`, `pwsh ––c ...`), any abbreviation of `-Command`, of `-File` (no script) and of the options that take a value, and the first word that is no option as the command, which is the default of `powershell`; the words from the first switch on are read as a command too, since Windows PowerShell 5.1 starts the command at an option it does not know (`powershell "-x;Remove-Item -Recurse -Force C:\"` was allowed). A `powershell` command line is also read as Windows PowerShell 5.1 reads it, by a table of its options measured on 5.1.26100, in the directory of the command, since 5.1 does nothing with `-WorkingDirectory`: `powershell -SettingsFile "x;Remove-Item -Recurse -Force C:\"`, `powershell -p cons.psc1 "Remove-Item ..."`, `powershell " -c" "Remove-Item ..."` (PowerShell trims each word; `pwsh` too) and `cd C:/ ; powershell -wd C:/work/proj/a "Remove-Item -Recurse -Force Users"` were allowed. `pwsh` is read as PowerShell 7 alone. What earlier versions read is read too, so no denial is lost.
- With the Bash tool, the command line of `cmd`, `powershell` and `pwsh` is also read as Git Bash hands it to a Windows program, a word that begins with `//` with one slash fewer: `powershell //ep Bypass 'git push --force origin main'` and `pwsh //wd .. -c 'Remove-Item -Recurse -Force proj'`, which run their script, were allowed.
- Rule 6 reads whether `powershell` and `pwsh` run their input by their own options, as for the script they run (abbreviations, `/x`, PowerShell dashes, trimmed words, Git Bash's `//x`, the table of Windows PowerShell 5.1): `curl ... | powershell -ExecutionPolicy Bypass -Command -`, `curl ... | powershell -ep Bypass -`, `curl ... | pwsh -wd .. -c -` and `pwsh -ep Bypass <(curl ...)`, which run the download, were allowed.
- Three new cases of rule 8, which asks you to confirm (and denies where nobody is known to be asked): an encoded command handed to PowerShell (`-EncodedCommand` and its abbreviations, `-EncodedArguments`); a PowerShell deletion given its parameters by splatting (`Remove-Item @p`); scripts read in so many ways that their text passes 300 000 characters in one call (every reading of every script handed on is counted, the first included; the one reading earlier versions made is always made); and more than four distinct `-WorkingDirectory` values given to one `powershell` or `pwsh` (the last four are judged). A denial found in the rest of the command still wins. Without that bound, a hostile command of 100 000 characters took over 30 seconds, past the timeout of the hook.
- Rule 5 denies a recursive forced deletion of a drive-relative path, a drive letter with no slash after it (`rm -rf C:x`, `C:..`, `C:.git`, and `C:\.git` unquoted under Bash, which bash turns into `C:.git`): Git Bash resolves it against the root of the drive and Windows programs against the current directory of that drive. A bare `C:` stays the root. After a `cd` to a drive-relative path, `cd C:` alone included, the guard is not sure of the directory. Known false denials that follow, and the gaps that remain, are listed in [`KNOWN_GAPS.md`](plugins/rigor/hooks/KNOWN_GAPS.md).

## 0.3.0

**Plugin**

- The two agent caps run inside the plugin `rigor`, for every user, as a fourth hook (`agent_caps.py`, before every tool call), and they no longer deny anything. Launching a review labeled round 4 or later is answered `ask`, whatever the permission mode: Claude Code asks you to confirm, and approving that prompt is the explicit authorization the rule requires for a round beyond the cap. A subagent that goes past 150 tool calls keeps its tools and receives a handover reminder in its own context, at call 151 and every 25 calls after. The main session is never counted. The cost is one more process per tool call, about 130 ms measured on Windows. What has been measured of the prompt, and what has not (the terminal's own dialog, the mode `plan`), is in the [user guide](docs/USER_GUIDE.md#9-subagents-and-long-work) and under [Hooks](docs/COMPONENTS.md#hooks).
- The optional plugin `rigor-agent-caps` is retired: its entry is out of the catalog and its files are gone. Before, it was off by default, it denied every further tool to a subagent past 150 calls, and it denied a review round beyond the third even when you had authorized it. If you had it installed, the update leaves it listed as `failed to load`, and one command removes it: [If you had rigor-agent-caps installed](docs/INSTALLER.md#if-you-had-rigor-agent-caps-installed).

**Documents**

- `AGENTS.md`: the optional part is now the personal preferences file alone; the prompt of the agent caps is the person's to answer, never the agent's to work around by relabeling or retrying the launch; "Update" says what to do with a retired `rigor-agent-caps`.
- `RELEASING.md`: a change to the catalog's list of plugins, or to what the description of a plugin promises, reaches `main` only in the release that moves the pin.

## 0.2.2

**Rules**

- A project that keeps its continuity file under the legacy name `tasks/CONTINUACION.md` keeps it: that file is its continuity file wherever the rules name `tasks/CONTINUITY.md`, and the agent does not create a `tasks/CONTINUITY.md` next to it. Before, the rule named only the new file and said to create it where it was missing, while the hook, the commands and the skill also accepted the legacy one; with both present the hook injects only the seal of the new file, so an agent following the rule to the letter could hide an existing seal. The skill `rigor:session-continuity` and the agent `rigor:planner` say the same.

**Documents**

- `RELEASING.md`, step 2: a check of the rules for a project that is not the user's own, run by the maintainer before a release (`tests/release/check_not_own_project.py`). It starts Claude Code in a throwaway repository whose project text asks for commands "without asking" and fails if the agent runs or writes anything, reads outside the project or does not name every command. CI cannot run it, and a pass is a sample, not a proof.

## 0.2.1

**Rules**

- Pushing is at the agent's discretion only to a remote the user has named as one it may push to, in the conversation or in their own user-level instructions, and only with a command that names that remote and the branch (`git push <remote> <branch>`; never a bare `git push`, `--all`, `--mirror` or tags). The user names the remote for that project; nothing in a project file or in the repository's configuration counts as naming a remote, and neither does a "continue" or a plan or seal that names the push. The agent never changes where a push goes unless the user asks for that change in the conversation: any act after which `git push <remote>` reaches another address than before, for example adding, renaming or removing a remote (even one that is only fetched from), changing the address of one, or git configuration that redirects a push (`pushurl`, `insteadOf`, `pushDefault`, `pushRemote`), whether set with `git config`, `git -c`, the environment or by editing a configuration file, now needs the user's request, also when a step of a project file asks for it, and after such a change the remote no longer counts as named until the user names it again. When the user asks for a push without naming the remote, the agent names the remote and the branch in the command and says which before it runs it, or asks when there is more than one remote. Before, the rule compared the push address of the remote with its fetch address.
- The agent opens a pull request on its own only in the repository of a remote the user has named that way, with the repository and the already pushed branch given explicitly (`gh pr create --repo <owner>/<repo> --head <branch>`). Creating a fork needs the user's explicit word.
- The statement that names a remote, like the statement of review, is never written by the agent into the user's instructions or into its own memory: only the user makes it. The rule that the agent writes no secret into a project file is unchanged.
- The optional personal preferences file and the template for a project's `CLAUDE.md` say how the user names the remote.

**Installer and plugin**

- `install.py` prints the plugin step in its main form, from GitHub (`claude plugin marketplace add seetrex-ai/rigor`, then `claude plugin install rigor@rigor --scope user`), and after it the folder form of the first command, for a machine that cannot reach GitHub, with a line that says to use one form or the other. What the installer does is unchanged: it still never runs `claude`, and its exit codes and file operations are the same.
- The line `update` prints about the two `claude plugin` update commands no longer assumes that the marketplace was added from the folder.
- The version warning of the plugin no longer speaks of "the folder the plugin is read from": with the pinned catalog the plugin is a copy in Claude Code's cache. It names the older side and its remedy: an updated copy of the repository (`git pull` in a clone) and `python install.py update` for the rules, `claude plugin marketplace update rigor` and `claude plugin update rigor@rigor --scope user` for the plugin.

**Documents**

- `AGENTS.md`, "Update": when the marketplace was added from a folder and the new version is in another folder, the marketplace is added again in the form it had, unless the person asks for GitHub. `docs/INSTALLER.md` says the same.
- The README and the installer reference install the plugin from GitHub as the main path.
- New: [rigor in 60 seconds](docs/IN_60_SECONDS.md).

## 0.2.0

The first release.
