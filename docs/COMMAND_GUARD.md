# The command guard

The guard is a hook of the plugin `rigor` (`command_guard.py`) that runs before every `Bash`, `PowerShell` or `Read` call. It denies a small set of destructive commands, and it asks you to confirm the git commands that discard uncommitted changes, delete untracked files or drop a stash, any command it could not analyse (rule 8), and the commands that merge or approve a pull request or a merge request, or turn on its auto-merge (rule 9). This page is the reference; the short form is in the [README](../README.md#the-command-guard), and what to do about a denial day to day is in the [user guide](USER_GUIDE.md#8-the-command-guard-in-daily-use).

**The guard is a seatbelt, not a barrier.** It parses the text of shell commands, so there will always be forms that escape it. It catches common accidents and obvious hostile commands. It is not a sandbox: what it is known to miss is listed in [`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md), and that list is not complete.

## What it denies and what it asks

The guard reads the text of the command and nothing else. It starts no program, git included, and never looks into the repository or the folder a command names: such a place may be hostile, and asking git about it lets the repository's own configuration run code. It answers in one of two ways, and the rule number appears in both:

- **A denial.** The call does not run. The reason begins `Blocked by command_guard rule N` and names a safe alternative.
- **A request to confirm** (the `ask` decision of a hook). The reason begins `command_guard rule 2`, `command_guard rule 8` or `command_guard rule 9`, and what happens next is up to Claude Code and to you ([below](#commands-that-are-asked-not-denied)).

| Rule | What it does |
|---|---|
| 2 | Discarding work with git. It **asks you to confirm** `git reset --hard`, `git checkout .`, `git restore .`, a forced change of branch (`git checkout -f` or `--force`, `git switch -f`, `--force` or `--discard-changes`), `git clean -f` and `git stash drop`. It denies `git stash clear` and `git clean -f` with `-x` or `-X`. |
| 3 | Denies `git push --force` (and `--force-with-lease` onto `main` or `master`). |
| 4 | Denies skipping checks: `--no-verify`, `commit -n`, `core.hooksPath`. |
| 5 | Denies recursive forced deletion of the home directory, of a root, of the project, of `.git` or of paths outside the project. The project is the directory of the session; the home is the one of the user the guard runs as (what `HOME` and `USERPROFILE` name in its environment). Both are denied whatever the directory of the session and however the path is written: by their absolute path, by a relative one from a directory the guard knows, as `~`, `$HOME`, `${HOME}`, `$USERPROFILE`, `%USERPROFILE%`, `$env:USERPROFILE` and `$env:HOME` (the home), and as `.`, `$PWD`, `${PWD}`, `$(pwd)`, `` `pwd` `` and `%CD%` (the project). Deleting everything in them (`~/*`, `"$PWD"/*`) or a directory that holds them counts as deleting them. A path under a temp directory is **allowed**: below `/tmp`, below the folder that `TEMP`, `TMP` or `TMPDIR` names in the guard's environment, and any path that contains `/AppData/Local/Temp/`. A `TEMP`, `TMP` or `TMPDIR` that names a root, the home, the project or a directory that holds one of them is ignored. A relative path inside the project (`./build`, `"$PWD/build"`) is allowed too, and so is a target the guard cannot resolve (another variable, another command substitution). A drive-relative path, a drive letter with no slash after it (`C:build`, `C:..`, `C:.git`), is denied wherever it lands, with the reason `a drive-relative path, which programs resolve differently` (a backslash after the drive letter counts as a slash: `C:\x`, quoted, is not drive-relative): Git Bash resolves it against the root of the drive, Windows programs against the current directory of that drive, which the guard does not know. Under Bash, `C:\.git` written without quotes is the same, since bash drops the backslash; a bare `C:` is the root of the drive. After a `cd` to a drive-relative path the guard is not sure of the directory, and denies a relative deletion. |
| 6 | Denies a download (`curl`, `wget`, `iwr`, `irm`, `Invoke-WebRequest` or `Invoke-RestMethod`) piped into a shell or an interpreter (`bash`, `sh`, `zsh`, `dash`, `ksh`, `mksh`, `ash`, `fish`, `python`, `node`, `perl`, `ruby`, `pwsh`, `powershell`, `iex`), handed to one as `bash <(curl ...)` or `bash -c "$(curl ...)"`, sourced with `source <(curl ...)` or `. <(curl ...)`, or run as a command of its own (`$(curl ...)`, also in the script of `bash -c`). Whether `powershell` and `pwsh` run their input is read by their own options (`curl ... \| powershell -ep Bypass -` runs it, and so does `-NoExit`, after the script). |
| 7 | Denies reading secret files: `.env`, private keys, and the credential stores of common tools at their usual paths ([the list](#what-rule-7-takes-for-a-secret-file)). |
| 8 | **Asks you to confirm** a command the guard could not analyse: one longer than 100 000 characters, one that nests more than 5 shells inside one another, one whose wrapper options leave more readings than the guard follows, one whose scripts handed to shells, `eval`, `cmd` or PowerShell leave more text to read than the guard follows or more than four working directories (`pwsh -wd`), one that hands PowerShell an encoded command (`-EncodedCommand`), one that gives a PowerShell deletion its parameters by splatting (`Remove-Item @p`), or one on which the analysis itself failed ([below](#commands-the-guard-cannot-analyse)). |
| 9 | **Asks you to confirm** merging or approving a pull request or a merge request, or turning on its auto-merge: `gh pr merge`, `gh pr review --approve`, `glab mr merge`, `glab mr accept`, `glab mr approve`, `glab mr create --auto-merge`, and `gh api`, `glab api` or a downloader (`curl`, `wget`, `Invoke-WebRequest`, `Invoke-RestMethod`) on an API endpoint that merges or approves ([below](#pull-requests-merged-or-approved-are-asked)). |

A command is still read when it follows `sudo`, `doas`, `env`, `command`, `builtin`, `exec`, `time`, `nohup`, `timeout`, `nice`, `ionice`, `stdbuf`, `setsid` or `xargs`, named by a path too (`/usr/bin/sudo`), with the options of each and the values those options take (`sudo -Eu root ...`, `timeout --signal KILL 60 ...`, `xargs --max-procs 4 ...`). Whether such an option really takes the next word is not certain (the tool at hand may not have the option, an abbreviation such as `sudo --p` is ambiguous, the command line may be malformed), so the guard reads that word both as the value and as the command, and applies the rules to both: `xargs -S git push --force` is denied. It is also read inside the script handed to a program that runs it: `bash -c "..."` and the other shells, `eval`, `trap` (with the Bash tool), `cmd /c` (`/k`, `/r`), `powershell` and `pwsh` (after `-Command`, or as the first word that is no option, since `-Command` is the default), and `Invoke-Expression` (after the common parameters it is given before its script, such as `-Verbose` or `-ErrorAction 0`). The script of `pwsh -WorkingDirectory DIR` (`-wd`) is judged as after a `cd DIR`. A `powershell` command line is also read as Windows PowerShell 5.1 reads it, where an option it does not know starts the command (`powershell -SettingsFile "x;Remove-Item ..."` runs `Remove-Item`) and `-WorkingDirectory` changes nothing: that script is judged in the directory of the command. A `powershell` or `pwsh` command line is also read with the blanks of each word trimmed, as PowerShell trims them (`" -c"` is `-c`). With the Bash tool, the line of `cmd`, `powershell` and `pwsh` is also read as Git Bash hands it to a Windows program, a word that begins with `//` with one slash fewer (`powershell //ep Bypass "..."` is `powershell /ep Bypass "..."`). A change of directory is also read by its parameters (`Push-Location -StackName x C:\`, `Set-Location -Path:C:\`) and, in Bash, with `pushd +1` and `popd +1`, which turn the stack: where the readings disagree, the guard is not sure of the directory. In PowerShell and cmd syntax a group (`( )`, `$( )`, `@( )`) is no subshell, and a change of directory inside it lasts: after one, and for every command of a pipeline whose arguments hold one (PowerShell evaluates them before the pipeline starts, unless its first element is a group), the guard is not sure of the directory. `eval`, `cmd`, PowerShell and `Invoke-Expression` join the words of their script with spaces and read that text again, which can split a quoted word (`eval rm -rf "x /"` runs `rm -rf x /`), and cmd reads `^x` as `x`: the guard reads such a script both as it has its words and as the text rebuilt from them, and applies the rules to every reading. PowerShell text is also read as PowerShell's tokenizer bounds it: a typographic quote (`‘ ’ ‚ ‛`, `“ ” „`) is the quote it stands for, and `${...}` is one word, whatever quotes it holds (`Write-Output ${a'}; Remove-Item -Recurse -Force C:/` runs `Remove-Item`). An extra reading can only add a denial. The script that `env -S` (`--split-string`) takes as one string is not read: see [`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md).

## Commands that are asked, not denied

These commands lose work only when there is work to lose, and the guard does not inspect the repository, so it cannot know: it asks every time, in a clean work tree too, and in a folder that is not a repository.

| Command | What it would lose |
|---|---|
| `git reset --hard`; `git checkout .` and `git restore .` (and the other spellings that name the whole work tree: `./`, `:/`, `*`) | Uncommitted changes. `git restore --staged .` only unstages, and is not asked. |
| `git checkout -f` or `--force`, with or without a branch; `git switch -f`, `--force` or `--discard-changes` | Uncommitted changes, overwritten by the forced change of branch. |
| `git clean -f` (or `--force`) without `-x` or `-X` | Untracked files. With `-x` or `-X` it also deletes ignored files and is denied. A dry run (`git clean -n`) is allowed. |
| `git stash drop` | One stash. `git stash clear`, which drops them all, is denied. |

Each gets its own wording. The reason the guard gives for `git reset --hard` (the forced `checkout` and `switch` and `git restore .` read the same, with their own name):

> command_guard rule 2 (git reset discards uncommitted changes, if there are any). The guard does not inspect the repository: check `git status`, or keep the changes with `git stash -u`, before you confirm.

For `git clean -fd`:

> command_guard rule 2 (git clean deletes untracked files, if there are any). The guard does not inspect the repository: preview with `git clean -n`, or keep the files with `git stash -u`, before you confirm.

For `git stash drop`:

> command_guard rule 2 (git stash drop deletes a stash). The guard does not inspect the repository: look at it with `git stash show -p` before you confirm.

Whether it asks or denies depends on the permission mode of the call (the `permission_mode` field of the hook input):

| Permission mode | The guard answers | What follows, according to the Claude Code documentation |
|---|---|---|
| `default`, `acceptEdits`, `plan`, `auto` | `ask` | You are shown a confirmation with one of the reasons above. |
| `dontAsk` | `ask` | Claude Code denies a call that would prompt. |
| `bypassPermissions`, no mode at all, or a mode the guard does not know | `deny` | Nothing: the call is denied by the guard itself. |

In the last row the guard cannot rely on anyone being asked, so it denies, and its reason says so (here for `git reset --hard`):

> Blocked by command_guard rule 2 (git reset discards uncommitted changes, if there are any). In this permission mode nobody is asked to confirm it, so the guard denies it. The person can run it themselves (in Claude Code: a prompt line starting with `!`).

What to know about the question:

- **Where nobody can answer, the call is denied.** In `dontAsk` mode and in a non-interactive run (`claude -p`) nobody answers a prompt, and Claude Code denies the call. That is what the Claude Code documentation says; it has **not been verified here** by running each mode. What the tests of this repository pin is the guard's own answer for each mode.
- **A denial in the same command wins.** `git reset --hard && git push --force` is denied by rule 3, not asked.
- **Another hook can still deny.** Among several hooks, Claude Code gives a denial precedence over a request to confirm.
- **Two gaps have not been verified.** Whether an allow rule in your settings that matches the command (`Bash(git reset:*)`) pre-empts the confirmation, and how a subagent that runs in the background handles it, are not documented. If either skips the question, the command runs without it. Both are listed in [`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md).

## Commands the guard cannot analyse

The guard does not stay silent about a command it has not read. Rule 8 answers in seven cases:

| Case | The reason says |
|---|---|
| The command is longer than 100 000 characters. The limit keeps the hook fast; nothing of such a command is analysed. | `it is longer than 100000 characters` |
| The command hands a script to a shell that hands a script to a shell, more than 5 deep (`bash -c "bash -c ..."`, `eval eval ...`). The script of the sixth is not read; the rest of the command is. | `it nests more than 5 shells` |
| The options of `sudo`, `xargs` and the other wrappers can be read in more ways than the guard follows: past 20 000 words read again as another reading, the remaining readings are not read. The first reading of every command always is. It takes a command built for it (`sudo -u git -u git ...` three hundred times); an ordinary one reads nothing again. The readings of `gh` and `glab` (rule 9) are counted apart, against a budget of their own of the same 20 000 words, so that they take nothing from the readings of the other rules ([below](#pull-requests-merged-or-approved-are-asked)). | `the options of its wrappers leave too many readings` |
| Every reading of every script handed to a shell, `eval`, `trap`, `cmd` or PowerShell, at any depth, is counted, the first one included: a script handed to `eval`, `cmd` or PowerShell is also read as the text the program rebuilds from it, split again, and a command line can hand on several scripts (`cmd /r x /c y`, `powershell x -c y`, with the PowerShell tool the line read without `--%`). Past 300 000 characters read in one call, the remaining readings are not made; the one reading of each script that earlier versions made always is. One script of any length the guard analyses, read in all its ways in one directory, stays within the limit; it takes several long scripts, such as `eval` inside `eval` or `pwsh` inside `pwsh`, each of whose levels is read in more than one way. The script of `powershell` or `pwsh` is judged in each distinct `-WorkingDirectory` value given to it; past four, the last four are kept and the guard asks too. | `the scripts it hands to eval, cmd or PowerShell can be read in too many ways` |
| `powershell` or `pwsh` is given an encoded command (`-EncodedCommand`, `-ec`, `-e`, and the other abbreviations of it and of `-EncodedArguments`), which the guard cannot read. The rest of the command is analysed. | `it hands PowerShell an encoded command` |
| A PowerShell deletion is given its parameters by splatting (`Remove-Item @p`): the targets are in a variable the guard does not read. The rest of the command is analysed. | `it gives a deletion its parameters by splatting` |
| The analysis of the command failed (an error of the guard itself while it parsed the command or applied the rules). | `the guard failed while reading it` |

The reason, here for the first case:

> command_guard rule 8 (the command could not be analysed: it is longer than 100000 characters). The guard has not checked it against its rules: read the whole command before you confirm.

It follows the same convention as the question of rule 2: `ask` in the permission modes `default`, `acceptEdits`, `plan`, `auto` and `dontAsk`, and a denial in `bypassPermissions`, with no mode, or in a mode the guard does not know:

> Blocked by command_guard rule 8 (the command could not be analysed: it is longer than 100000 characters). In this permission mode nobody is asked to confirm it, so the guard denies it. The person can run it themselves (in Claude Code: a prompt line starting with `!`).

A denial that the guard found before the analysis stopped still wins. When the same command also earns the question of rule 9 or of rule 2, the question of rule 8 is the one asked: it covers the whole command. The order of the answers is: a denial, then the question of rule 8, then the one of rule 9, then the one of rule 2.

Three things still pass in silence:

- hook input that is not what the guard expects (not JSON, no command in it);
- an error of the guard outside the analysis of the command;
- a guard that does not run at all. [`hooks.json`](../plugins/rigor/hooks/hooks.json) declares the hook with `"onFailure": "continue"` and a timeout of 10 seconds, so that a hook that cannot run never stops the session. When the hook cannot be started (no `bash`, or no Python 3.8 or later on `PATH`: the launcher then exits with an error) or does not answer within its timeout, that setting asks Claude Code to go on with the call, which no rule has judged. This is the declared configuration: how Claude Code handles each of those failures has **not been verified here** by running them.

In the first two cases there is no command the guard could have judged; in the third, every call passes for as long as the hook cannot run.

## Pull requests merged or approved are asked

A merge publishes work on a shared branch, and an approval stands in for the review of a person. The guard does not look at the pull request, its review or its checks, so rule 9 asks every time, with either tool (`Bash` and `PowerShell`), and in every spelling in which the guard reads the other rules: behind `sudo` and the other wrappers, named by a path (`/usr/bin/gh`, `gh.exe`), in the script of `bash -c`, `eval`, `cmd /c`, PowerShell and `Invoke-Expression`, and in a substitution. The global option `-R` or `--repo` (`gh -R owner/repo pr merge 1`, `gh pr -R owner/repo merge 1`) changes nothing. Options are read wherever they stand in the line, before the subcommand too, as `gh` and `glab` read them: both find the subcommand by dropping the options, and an empty word or `-` (`gh '' pr merge`, `gh - pr merge`), and then read every option of the line against it (`gh -X PUT api repos/o/r/pulls/1/merge`, `gh pr -a=true review 1`, `glab mr -m x merge 1`). An option written before the subcommand without `=` may be a switch or may take the next word as its value, and the guard does not know every option of every version, so it reads it both ways: an act that either reading gives is asked. The name of the subcommand is compared in lower case. The forge does not matter: any host is read, GitHub Enterprise and a self-hosted GitLab included.

| Command | When it is asked |
|---|---|
| `gh pr merge` | Always, with any options: `--squash`, `--delete-branch`, `--auto`, `--admin`, and `--disable-auto` too, which only turns auto-merge off (a false ask, [below](#what-rule-9-asks-in-vain)). |
| `gh pr review` | When it approves: `--approve` or `-a`, also in a cluster of short options (`-ab LGTM`, `-ca`) and given a value that is not false (`--approve=true`, `-a=1`). Not `--approve=false` or `-a=false` (`false`, `0` and `f` read as false, in any case), not `-ba` (a body `a`), not a `-a` after `--`, and not a comment or a request for changes (`-c`, `-r`). |
| `glab mr merge`, `glab mr accept`, `glab mr approve` | Always, with any options, `--auto-merge=false` included. |
| `glab mr create` | With `--auto-merge`, unless it is set to false (`--auto-merge=false`), before a `--` that ends the options. A `--` right after an option written without `=` may be its value (`glab mr create -t -- --auto-merge` has the title `--`), so it does not end them. |
| `gh api`, `glab api` on a REST endpoint that merges or approves | GitHub: `PUT /repos/{owner}/{repo}/pulls/{number}/merge`; `POST /repos/{owner}/{repo}/pulls/{number}/reviews` and `POST .../reviews/{id}/events`; `POST /repos/{owner}/{repo}/merges`. GitLab: `.../projects/{id}/merge_requests/{iid}/merge` and `.../approve`. In any case, after a path or a host (`https://api.github.com/repos/...`, `/api/v3/repos/...`), with a trailing `/`, a query or a fragment. Always, whatever the method, the fields, the event and the options: a call that only reads one of them (`-X GET`, or no method at all), and a review that comments or requests changes, are asked too ([in vain](#what-rule-9-asks-in-vain)). The guard does not try to prove that a call only reads: an expansion of the shell, `cmd` or PowerShell may give the tool an option, and so a method or an event, and each way to prove the contrary missed one (`"$(echo -XPUT)"`, `%X:~0%`, `!X!` under `cmd /v:on`, `?XPUT` with a file named `-XPUT`, `~-`). An endpoint whose parts come from expansions or placeholders is asked when some text in their place makes it one of these: an expansion (`$NAME`, `${...}`, `$(...)`, a backtick substitution, a special parameter, a bare `$`, PowerShell's `$env:NAME`, `cmd`'s `%...%` and `!...!`, a brace expansion `{a,b}` or `{1..3}`, a `~` at the start of the word, a PowerShell `@name` at the start) and the placeholders `{branch}` and `:branch` may stand for any text without `?` or `#`, slashes included (`$GITHUB_REPOSITORY` is `owner/repo`); `{owner}`, `{repo}`, `:owner` and `:repo`, which `gh` fills with the owner and the name of the repository, for one segment; a pattern (`*`, `?`, `[...]`) for its own text or any other. At least one character of a word of the path (`repos`, `pulls`, `merge`, `reviews`, `events`, `merges`, `projects`, `merge_requests`, `approve`) must be written as text, and a number written as text (of a pull request, a merge request, a review) must be digits or the characters of a `%` escape. So `repos/$GITHUB_REPOSITORY/pulls/1/merge`, `$PR_URL/merge`, `repos/{owner}/{repo}/pulls/1/{branch}` and `projects/$ID/merge_requests/$M/approve` are asked, and `repos/{owner}/{repo}/pulls`, `repos/$O/$R/issues/$N/comments`, `repos/{owner}/{repo}/commits/{branch}/status` and `repos/{owner}/{repo}/branches/{branch}` are not: no text in place of their expansions makes them the path of an act. An endpoint that is only an expansion (`gh api "$URL"`), or whose whole path is one (`curl "https://api.github.com/$P"`), is not read: asking there would ask for every call to a URL in a variable ([`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md)). An endpoint whose last part is an expansion after text that can begin the path of an act is asked ([in vain](#what-rule-9-asks-in-vain) when it is not one). Every word that is not an option is read as a possible endpoint, after `--` too. |
| `gh api graphql`, `glab api graphql` | When the command names a mutation that merges, approves or enqueues: `mergePullRequest`, `enablePullRequestAutoMerge`, `enqueuePullRequest`, `addPullRequestReview`, `submitPullRequestReview`, `mergeBranch`, `mergeRequestAccept` (whole words, in the case GraphQL gives them, also once `^`, `` ` ``, `\`, `'` and `"` are dropped from the command: `merge^PullRequest` is read; and in the query as the guard reads it, so a name split by a line continuation outside quotes, `"query=mutation{merge"\` and `"PullRequest..."` on the next line, is read too; the names are looked for both in the text as written and with each backslash and newline dropped, so a name split by a line continuation inside double quotes, `query="mutation{merge\` and `PullRequest..."` on the next line, is read as well, and so is a name a newline starts after a backslash in PowerShell, which has no such continuation). Also when the guard cannot read the query: no `query` field, a field read from a file or from the standard input (`-F query=@q.graphql`), a body from `--input`, a query that does not begin as a GraphQL document (`{`, `query`, `mutation`, `subscription`, `fragment` or `#`), as `query="$Q"` does not, a query given with `-F` or `--field` that holds a placeholder `gh` fills (`{owner}`, `{repo}`, `{branch}`, `:owner`, `:repo`, `:branch`: `-F query='mutation{merge{repo}...}'` is `mergePullRequest` with `GH_REPO=x/PullRequest`; with `-f` nothing is filled), or one that holds a backtick, `$(`, `${` or a special parameter of the shell (`$@`, `$*`, `$#`, `$?`, `$!`, `$$`, `$-`, `$_`, `$0` to `$9`; `$_` is also the pipeline variable of PowerShell; and `$^`, an automatic variable of PowerShell, the first word of the line before), which the shell replaces before `gh` sees the query (`query=$(cat q.graphql)`, `query="mutation{merge$@PullRequest}"`). A GraphQL variable (`$n`, a `$` followed by a letter) does not make the query unreadable. Nor is the query read when a word of the call that is neither an option nor the value of one, before any `--`, holds an expansion, a placeholder or a pattern (as read for the REST endpoints above), or when the command holds a substitution or a PowerShell expression (`$( )`, `( )`, `@( )`): the tool may read an option from it, a query from a file among them (`"$(echo -Fquery=@q.graphql)"`, `%Q:~0%`). Whatever the method. |
| `curl`, `wget`, `iwr`, `irm`, `Invoke-WebRequest`, `Invoke-RestMethod` | When a word names one of the REST endpoints above, read as above, whatever the method. The GraphQL endpoint (`/graphql`) only when the command, or one of its words as the guard reads it, names one of the mutations above. |

What stays allowed: reading pull requests and opening one (`gh pr view`, `gh pr list`, `gh pr checks`, `gh pr diff`, `gh pr status`, `gh pr checkout`, `gh pr create`, `glab mr view`, `glab mr list`), a review that does not approve made with `gh pr review`, `gh api` and `glab api` on other endpoints, a GraphQL query that names none of the mutations, and the words of a command inside quotes, which are text (`git commit -m "gh pr merge"`).

The reason names the act. Here for `gh pr merge 1`:

> command_guard rule 9 (gh pr merge merges a pull request or turns on its auto-merge). The guard does not look at the pull request or merge request: check what it merges, its review and its checks before you confirm.

The acts, as the reason names them:

| Found | The reason says |
|---|---|
| `gh pr merge` | `gh pr merge merges a pull request or turns on its auto-merge` |
| `gh pr review` that approves | `gh pr review --approve approves a pull request` |
| `glab mr merge` or `glab mr accept` | `glab mr merge merges a merge request or turns on its auto-merge` |
| `glab mr approve` | `glab mr approve approves a merge request` |
| `glab mr create --auto-merge` | `glab mr create --auto-merge turns on auto-merge` |
| A REST endpoint, through `gh api`, `glab api` or a downloader | `an API call may merge or approve a pull request or merge request` |
| The GraphQL endpoint | `a GraphQL call may merge or approve a pull request or merge request` |

When one command holds several of them, the first found is the one named.

It follows the same convention as the questions of rules 2 and 8: `ask` in the permission modes `default`, `acceptEdits`, `plan`, `auto` and `dontAsk`, and a denial in `bypassPermissions`, with no mode, or in a mode the guard does not know:

> Blocked by command_guard rule 9 (gh pr merge merges a pull request or turns on its auto-merge). In this permission mode nobody is asked to confirm it, so the guard denies it. The person can run it themselves (in Claude Code: a prompt line starting with `!`).

The order of the answers: a denial anywhere in the command wins (`gh pr merge 1 && git push -f` is denied by rule 3); the question of rule 8 comes next, since it covers the whole command; then the question of rule 9; then the one of rule 2 (`git reset --hard; gh pr merge 1` gets the question of rule 9), because a merge or an approval acts on a shared repository, beyond the work tree.

The words of `gh` and `glab` are read again behind wrapper options that may take a value (`sudo -C gh pr merge 1`), as the other commands are ([above](#what-it-denies-and-what-it-asks)). Those readings have a budget of their own, of 20 000 words read again in one call, so that they take nothing from the budget of the other rules: a denial those rules gave before rule 9 is still given. Past it, the remaining readings of `gh` and `glab` are not made, rule 8 asks (`the options of its wrappers leave too many readings`), and the readings of the other rules go on, so a denial still wins. It takes a command built for it, such as `sudo -u gh ...` three hundred times.

### What rule 9 asks in vain

- `gh pr merge --disable-auto`, which only turns auto-merge off: every `gh pr merge` is asked.
- A call that only reads one of the REST endpoints of an act, or submits a review that does not approve, through `gh api`, `glab api` or a downloader: reading the reviews of a pull request (`gh api repos/o/r/pulls/1/reviews`), checking whether it was merged (`gh api repos/o/r/pulls/1/merge`, `curl https://api.github.com/repos/o/r/pulls/1/merge`), a review that comments (`gh api repos/o/r/pulls/1/reviews -f event=COMMENT -f body=x`). The guard does not try to prove that a call only reads: an expansion of the shell, `cmd` or PowerShell may give the tool an option, and so a method or an event (`"$(echo -XPUT)"`, `%X:~0%`, `!X!`, `?XPUT` with a file named `-XPUT`, `~-`).
- An endpoint whose last part is an expansion or `{branch}`, after text that can begin the path of an act (`gh api "repos/$R"`, `gh api "repos/$R/pulls/$N"`, `gh api "repos/$R/issues/$N"`, `gh api repos/o/r/pulls/1/$X`, `curl "https://api.github.com/repos/$R"`): an expansion may hold any text, slashes included, so it may end the path of an act (`$R` may be `o/r/pulls/1/merge`). So is any word of the command that ends in a word of such a path after an expansion (`curl -o "$DIR/merge" ...`).
- A GraphQL query that only reads, kept in a file or read from the standard input (`gh api graphql -F query=@q.graphql`): the guard cannot read it. Also `-f query=@q.graphql`, although with `-f` the `@` is literal: any field that begins with `@` is asked.
- A GraphQL query that only reads and holds a `$` escaped with a backtick in PowerShell (``query="query(`$n:Int!){viewer{login}}"``): the backtick is read as one the shell may still replace.
- A GraphQL query that only reads, given with `-F` and holding `{owner}` or `{repo}` (`gh api graphql -F 'query=query { repository(owner: "{owner}", name: "{repo}") { id } }'`): gh fills them, so the guard cannot read the query. With `-f` and variables (`-F owner='{owner}' -f query='query($owner: String!) ...'`) it is allowed.
- A GraphQL query that only reads, in a call where a word that is not an option or the value of one, before any `--`, holds an expansion, a placeholder or a pattern (`gh api graphql -f query='{viewer{login}}' "$X"`), or where the command holds a substitution or a PowerShell expression (`-H $(cat h)` unquoted, `-H ('x')`): an expansion may give the tool an option, a query from a file among them, so the query is not read.
- A word before the subcommand that holds an expansion: it is read both as a switch and as an option that takes the next word, so `gh $X pr merge 1` is asked whatever `$X` holds.
- `glab mr create --fill -- --auto-merge`, and any `--` right after an option written without `=`: the guard does not know which options of `glab mr create` take a value, so that `--` may be the value (`-t -- --auto-merge` has the title `--`) and does not end the options.
- A GraphQL query that only reads and uses a variable whose name begins with an underscore (`query($_n:Int!){...}`): `$_` is read as the special parameter of the shell, or the pipeline variable of PowerShell.
- A GraphQL query that only reads and holds `$^` (``gh api graphql -f 'query={viewer{login}} # $^'``): `$^` is an automatic variable of PowerShell, so it is read as a part the shell may replace, also where the shell is bash, which leaves it as it is.
- A GraphQL call that only reads in a command that names one of the mutations anywhere else (`gh pr create --title "Handle mergePullRequest errors" && gh api graphql -f query='{viewer{login}}'`): the names are looked for in the whole text of the command.
- A long option of `glab mr create` given `--auto-merge` as its value (`glab mr create --title --auto-merge`): the guard looks for `--auto-merge` in every word.
- A subcommand or option written in capitals (`gh PR MERGE 1`, `gh pr review --APPROVE`): the guard compares them in lower case.
- A word named like an act after an option written before the subcommand without `=` (`gh pr --label merge list`, `gh --help pr merge`): the guard reads the option both as a switch and as one that takes the next word, so `merge` is also read as the subcommand.
- The help of an act (`gh pr merge --help`, `gh pr --help merge`): the guard does not read `--help` as a request for help.

### What rule 9 does not cover

A plain `git push` to `main` or `master` (a forced one is denied by rule 3), GitLab push options that merge or turn on auto-merge, the tools of an MCP server (the guard sees shell commands only), aliases and extensions of `gh` and `glab`, an endpoint that is wholly an expansion (`gh api "$URL"`, `curl "$BASE/$P"`), a URL or query held in a file, an interpreter that makes the HTTP call itself (`python`, `node`), other forge tools, and endpoints spelled otherwise all pass. Branch protection on the forge is the barrier for those. The full list is in [`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md), "Spellings the guard does not catch".

## What rule 7 takes for a secret file

Rule 7 applies to the `Read` tool and to the commands that print a file: `cat`, `type`, `more`, `less`, `head`, `tail`, `Get-Content` (`gc`), `bat`, `strings`, `xxd` and `base64`, a file given to one of them with `<` included. It knows a secret file by its name or by the end of its path, as the command writes it:

| Recognized by | What |
|---|---|
| The file name | `.env` and `.env.<anything>`, except names that end in `.example`, `.sample`, `.template` or `.d.ts`; `id_rsa`, `id_ed25519`, `id_ecdsa`; `.netrc` and `_netrc`; `.npmrc`; `.pypirc`; `.git-credentials`; `credentials.json` and `.credentials.json`; `application_default_credentials.json`. |
| The extension | `.pem`, `.key`, `.pfx`, `.p12`. |
| The end of the path | `.aws/credentials`; `.kube/config`; `.docker/config.json`; `.config/gh/hosts.yml` and, on Windows, `GitHub CLI/hosts.yml`; under `.azure/`: `msal_token_cache.json`, `msal_token_cache.bin`, `accessTokens.json`, `service_principal_entries.json` and `service_principal_entries.bin`; `credentials.db` and `access_tokens.db` anywhere below a `gcloud` folder. |

On Windows a file has other names, and the guard reads three of them as the same file: a trailing dot or space (`.env.`, `".env "`), a stream of the file (`.env::$DATA`) and a drive-relative path (`C:.env`). An 8.3 short name (`ENV~1`) is not recognized.

The list is best effort: the usual places of common tools, not every store. A store read by a relative name after a `cd`, one moved by its tool's own variable (`KUBECONFIG`, `AWS_SHARED_CREDENTIALS_FILE`), other tools' stores, a command that prints a credential (`gh auth token`) and a reader that is not in the list (`grep`, `cp`, a script) all pass: see [`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md), "Secret files the guard does not recognize". The rule only ever denies.

## The known false denial

A relative deletion after a `cd` to a directory outside the session directory is denied even when it is harmless: from a session started in your home directory, with the repository somewhere that is not under it, `cd /path/to/repo && rm -rf build` is denied by rule 5. The guard cannot know where a `cd` really lands, so a `cd` out of the session directory never unlocks a deletion. To avoid it, start the session in the repository, or in a directory that contains it.

Some smaller ones follow from the same caution, and [`KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md) lists them all. Among them: `cd /tmp/x && rm -rf "$PWD"` is denied although the directory is a temp one (`$PWD` and `.` are always read as the project, because the `cd` may fail); an absolute path below the folder of `TEMP`, `TMP` or `TMPDIR` is denied when the session itself runs below that folder, unless the path is inside the project, below `/tmp` or contains `/AppData/Local/Temp/`; a `${PWD...}`, `${HOME...}` or `${USERPROFILE...}` expansion is read as a path above the directory, and denied with whatever follows it (`rm -rf "${HOME:+build}"`, `rm -rf "${PWD#x}/build"`), unless it gives the variable unchanged (`${PWD}`, `${PWD:-x}`, `${PWD:=x}`, `${PWD:?}`: the directory itself, so `"${PWD:?}/build"` is allowed) or is one of two forms of `${PWD...}` that are read as what they give (`${PWD:+word}` with a plain word, and `${PWD##*/}`); the word after a wrapper option that may take a value is also read as the command (`sudo -u git push --force` is denied); a drive-relative path (`rm -rf C:build`) is denied wherever it lands; a quoted word in the script of `cmd`, `eval` or PowerShell is also split again (`cmd /c rd /s /q "x .git"` is denied, as is `cmd /c rd /s /q "C:\work\my proj\build"` from `C:\work\my proj`, and `cmd /c git commit -m "docs: explain --no-verify"`); `trap -p 'rm -rf /' EXIT`, which only prints traps, is denied; and after a `cd` given to a program such as `sudo` or `xargs`, which cannot move the shell, the guard is not sure of the directory and denies a relative deletion (`sudo cd sub; rm -rf build`); the advice of that denial is to give the path in full, as an absolute path inside the project or a temp directory, or to run a plain `cd` to an absolute path first.

Earlier versions also denied a git discard in a clean work tree when they could not ask git about the repository safely. Those cases are gone: the guard no longer runs git, and asks instead.

## How the hooks are launched

Every hook of the plugin starts through [`run-python.sh`](../plugins/rigor/hooks/run-python.sh), which looks for a Python 3.8 or later (`python3`, `python`, `py -3`) and runs it in isolated mode (`-I`). The launcher looks the interpreter up from its own folder, not from the current directory, which is the project, and accepts only an absolute path, which is what it then runs: with an empty or relative entry in `PATH`, a `python3` planted in the project would otherwise be the one found. In that mode Python ignores `PYTHONPATH`, `PYTHONHOME`, `PYTHONSTARTUP` and the other `PYTHON*` variables, and neither the directory of the script, the current directory nor the user's site-packages is on the import path. A project cannot plant a module (a `json.py`, a `sitecustomize.py`) that the guard would import. The hooks import only the standard library.

## What it is not

> [!WARNING]
> The guard is a seatbelt, not a barrier, and it is not a sandbox: it prevents the accidents of an unattended agent, it does not stop an adversary. It reads shell text, so some spellings will always get past it. If the hook's own input is malformed, or the hook fails outside the analysis of a command, it lets the call through, and so does the configuration when the hook cannot be started or exceeds its timeout (`"onFailure": "continue"`, [above](#commands-the-guard-cannot-analyse)). A command it cannot analyse is asked, and denied in `bypassPermissions`, with no permission mode or with a mode the guard does not know ([rule 8](#commands-the-guard-cannot-analyse)). The spellings it is known not to catch, the secret files it does not recognize, the known false denials and the two gaps that have not been verified are listed in [`plugins/rigor/hooks/KNOWN_GAPS.md`](../plugins/rigor/hooks/KNOWN_GAPS.md).

The same file states the design principle (the approximate shell analysis may only ever be a reason to deny or to ask, never to allow, and the guard never starts a program to make a decision finer) and the rules any future hardening must follow. What counts as a vulnerability of the guard, and what does not, is in [`SECURITY.md`](../SECURITY.md).

## Seeing it work

To see the guard work without risk, in a new session ask Claude to read a file named `.env` in a scratch folder: the call is denied with a reason that begins `Blocked by command_guard rule 7 (reading a secret file)`, and one line is added to the denial log.

By the rules, the agent does not work around a denial: it does not rephrase the command, split it, use another tool or ask another agent to run it. It does the rest of the task, tells you what was denied and why it wanted it, and leaves that step to you. Following the alternative that the denial itself proposes (for example `git clean -fd` where `git clean -fdx` was denied, which then asks you to confirm) is not a workaround: it is a new command, and the rules apply to it like to any other ([`rules/rigor-core.md`](../rules/rigor-core.md#workflow), "Denials").

## The denial log

A denial, and a confirmation the guard asked for, is appended as one JSON line to `command_guard.jsonl`, in `$CLAUDE_PLUGIN_DATA/logs` when Claude Code defines that variable for the plugin and, if not, in `<config>/hooks/logs`, where `<config>` is the Claude Code configuration directory (`$CLAUDE_CONFIG_DIR` or `~/.claude`). Past 5 MB the log is renamed to `command_guard.jsonl.1`.

Each line holds the time (`ts`), the session, the agent, the tool, the working directory, the `decision` (`"deny"` or `"ask"`), the rule, the reason, the command or file path (`command`), and `truncated`. The first 2 000 characters of the command are redacted (below) and the result is cut at 500 characters; `truncated` is `true` exactly when the logged text is not the whole redacted command: when the redacted text was longer than 500 characters and was cut, or when the command is longer than the 2 000 characters that redaction reads. The log records what the guard answered, not what you then chose at the confirmation: the guard is not told.

**The log is not always written.** The decision is sent before the log is touched and never depends on it, and a record is dropped without any message when:

- the Claude Code configuration directory does not exist (the guard does not create one just to log, whichever of the two folders the log would go to);
- another session or agent holds the lock that keeps writers apart (`command_guard.jsonl.lock`, next to the log) and it is not obtained within 0.2 seconds;
- `command_guard.jsonl` exists and is not a regular file;
- the folder or the file cannot be created or written, or anything else fails while logging.

So a missing line does not prove that nothing was denied.

**Redaction is best effort, and the log is still sensitive.** Before the command is written, what looks like a credential is replaced with `<redacted>`: the value of an `Authorization` header or of a bearer token, the value given to a name or option that contains `token`, `password`, `passwd`, `pwd`, `secret` or `api-key`, the password inside an address of the form `scheme://user:password@host`, the password of a `-u user:password`, `--user user:password` or `--proxy-user user:password` argument, the password given to `sshpass -p`, the password glued to `-p` in a `mysql`, `mysqldump`, `mysqladmin` or `mariadb` command (bare or in quotes: `-pX`, `-p'X'`, `-p"X"`), and tokens with a well-known prefix. A secret written in any other form is logged as it was typed, and so are your paths, file names and the rest of the command. On Linux and macOS the log file and a log folder the guard creates are made readable by their owner only; on Windows the mode the guard sets does not change access-control lists, so the file has whatever access its folder gives. The permissions of a log that already exists are left as they are. Treat the log as sensitive, and read a line before you share it.

**Uninstalling the plugin can delete the log.** A log kept in the plugin's data folder (`$CLAUDE_PLUGIN_DATA/logs`) goes with that folder: `claude plugin uninstall rigor@rigor` deletes the plugin's data folder, the guard's log included when it is kept there, unless `--keep-data` is added (Claude Code's own help: `--keep-data  Preserve the plugin's persistent data directory`; measured on Linux, in a Debian container with Claude Code 2.1.337, with a file placed where the log is kept: the folder was gone after the command; the same on Windows 11 with Claude Code 2.1.345, in a temporary configuration directory, where with `--keep-data` the file was kept). `claude plugin marketplace remove rigor` says of the plugins it uninstalls that "the removal also deletes their saved options, secrets and data where it can" (measured on the same Linux setup with the plugins still installed: their data folders were gone afterwards). Copy the log before either command if you want to keep it.

## How to report a wrong denial

1. Find the line of that denial in `command_guard.jsonl`.
2. Review it before you share it: it holds the command (up to 500 characters) and the working directory, which may include paths, names or data of yours, and the redaction of secrets is only best effort. Replace them with placeholders.
3. Open an issue in the repository with that line, the rule number, what you were trying to do and why the denial is wrong. State the operating system and the shell (Bash or PowerShell).

Until it is corrected, run the command yourself outside Claude Code if it is really needed. Do not disable the whole plugin because of one denial.

A command the guard should have denied and did not is a different matter: if a new version **allows** something the previous one denied, report it privately as [`SECURITY.md`](../SECURITY.md) says; a spelling it never caught is a known kind of gap and goes in a normal pull request.

---

Back to the [README](../README.md) · [Known gaps](../plugins/rigor/hooks/KNOWN_GAPS.md) · [User guide](USER_GUIDE.md#8-the-command-guard-in-daily-use)
