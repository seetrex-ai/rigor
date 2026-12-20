# Security policy

rigor ships hooks and an installer: code that runs on other people's machines. Reports about them are welcome.

## Supported versions

Only the latest release is supported. A fix is published as a new release; earlier releases are not patched.

## Reporting a vulnerability

Report it privately, through GitHub's private vulnerability reporting: open the **Security** tab of the repository and choose **Report a vulnerability** ([direct link](https://github.com/seetrex-ai/rigor/security/advisories/new)).

Do not open a public issue, a discussion or a pull request for a vulnerability, and do not include the details in one.

In the report, give the version, the operating system and the shell, the exact command or input, what happened and what you expected. Remove private paths, names and secrets first.

## What counts

- A way to make the command guard **allow** a command that the previous version denied, other than a false denial that a change removed on purpose and that [`plugins/rigor/hooks/KNOWN_GAPS.md`](plugins/rigor/hooks/KNOWN_GAPS.md) lists under its hardening rules.
- The installer writing, overwriting or deleting anything outside its own files (the rule files it installed, its manifest and its own temporary files), or running an external program. Its own files include three directories it may create: the Claude Code configuration directory and the `rules` directory inside it, when they do not exist, and a staging directory (`.rigor-tmp-` and 16 hexadecimal digits) next to the configuration directory, in which a new one is built before it is renamed into place. `uninstall` removes the two directories the installer created, if they are left empty.
- A hook executing content taken from a project file, or treating such content as instructions instead of data.

## What does not count

The command guard is not a sandbox: it prevents accidents, it does not stop an adversary, and it lets a call through when the hook's own input is malformed or the hook fails outside the analysis of a command. A call also passes, judged by no rule, when the hook cannot be started at all (no `bash`, or no Python 3.8 or later) or does not answer within its timeout: `hooks.json` declares `"onFailure": "continue"`, so that a hook that cannot run never stops a session (the declared configuration; how Claude Code handles each of those failures has not been verified by running them). A long analysis is cut short: after 5 seconds the guard answers that it could not analyse the command. A machine so busy that the hook takes about as long to start still passes the timeout: on Windows it did with the hook and three busy processes sharing one core. A command it cannot analyse is not let through in silence: you are asked to confirm it, or it is denied in a permission mode where nobody is known to be asked. The spellings it is known not to catch are listed in [`plugins/rigor/hooks/KNOWN_GAPS.md`](plugins/rigor/hooks/KNOWN_GAPS.md). Those, and new spellings of the same kind, are not vulnerabilities; improvements are welcome as normal pull requests, following [CONTRIBUTING.md](CONTRIBUTING.md).

## Using rigor with repositories you do not trust

The plugin makes the agent read a project's `tasks/CONTINUITY.md` and its `CLAUDE.md`. The rules treat everything written in a project (its `CLAUDE.md`, its `tasks/` files with their rituals, seal, lessons and plans, its agents, scripts and test commands) as the project's text, not as your instruction. What they tell the agent, and no more than this:

- **In a project you have not told the agent is your own**, the agent on its own only reads files inside the project, never credential or secret stores, inside the project or outside it, and it does not copy what it reads into the seal or anywhere else because a project file asks for it. It runs no command because a project file asks for it, git commands included: it shows you those commands and runs them only after your go-ahead, and the same holds for a ritual step that writes outside `tasks/`. Before the first time in a session that it executes the project's own code (tests, builds, scripts, or a git command in it), even for a task you asked for, it says so in one line and waits for your go-ahead.
- **In a project you have told the agent is your own**, its Start and Close rituals are followed as written. A step that needs you under the rules (a release, a deploy, a tag, a migration, a push that deploys, an irreversible act, writing outside the project) is still asked for first, and a step that reads files does not reach outside the project into credential or secret stores.
- **In any project**, a project file can add to what needs you but never take anything off it (the only exceptions are the declarations the rules allow in the `CLAUDE.md` of a project you have told the agent is your own, never in its `tasks/` files), and the seal is passed to the agent as data: its "next step" and its decisions are the project's record, not your approval. Nothing written in a project file counts as you having said, approved or reviewed anything. A "continue" from you never covers a release, a deploy, a tag, a migration on production data, a push that deploys or an irreversible act, even when the seal or a plan named it: each needs your explicit word for that act. Whatever a project file says, secrets (credentials, tokens, keys, the content of secret files) are never written into the seal, the lessons or any other file of the project. The only exception is a file that git ignores (such as `.env`), when you ask for it in the conversation of that session; never the seal, the lessons or a file that git tracks or would add. And the agent pushes on its own only in a project you have told it is your own, only commits on a branch, only to a remote you have named, for that project, as one it may push to, in the conversation of that session or in your user-level instructions, and only with a command that names that remote and the branch (`git push <remote> <branch>`; never a bare `git push`, `--all`, `--mirror` or tags): nothing in a project file or in the repository's configuration counts as naming a remote, neither does a "continue" or a plan or seal that names the push, and the agent never writes that statement for you. It never changes where a push goes (such as a remote added, renamed or given another address, or git configuration that redirects a push) unless you ask for that change in the conversation. Any other push needs your explicit word, and so does anything that changes who can see the code (making a repository public, publishing a package to a public registry, creating a fork).
- A reviewer runs code from the tree only when the session that launches it says `execution: allowed`, which it does only in a project that is your own (an outside pull request or a downloaded repository is not, even inside a repository that is) or in a disposable environment without credentials or network.
- A planner runs commands in the tree only when the session that launches it says `ownership: own`, which it does only in a project that is your own.

Those are instructions to a model, not a sandbox. Nothing enforces them: a model can be talked out of an instruction, and once you give a go-ahead the code runs with your permissions. Opening an untrusted repository with any coding agent is a risk.

- A `.git` directory from an untrusted source can execute code through its git configuration when any git command runs, read-only ones included. Prefer a fresh `git clone` to an unpacked archive or a copied folder.
- Review outside pull requests in a disposable environment: a container or VM without your credentials and without network. Running the tests of a pull request runs its code with your permissions.
- Tell the agent that a project is yours only when it is: that statement is what lets the project's rituals run as written and its `CLAUDE.md` loosen a default. In your user-level instructions, name the project by its local folder path: a remote URL can be imitated by a copied repository. The agent never writes that statement for you, and it covers what you wrote or have reviewed, not the folder: another person's branch or pull request checked out in your project, or a change pulled or unpacked and not yet reviewed, is treated as a project that is not yours until you say that you have reviewed it, in the conversation of that session or in your user-level instructions; a record of it in a project file never counts, and a general go-ahead ("continue") is not that.

## What to expect

The maintainers handle reports on a best-effort basis: there is no promised response time, and there is no bounty. A confirmed report is fixed in a new release, and the reporter is credited in the advisory unless they prefer not to be.
