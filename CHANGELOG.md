# Changelog

What changed in each release of rigor. A release is the tag `rigor--vX.Y.Z`; how one is made is in [RELEASING.md](RELEASING.md), and how to update is in the [installer reference](docs/INSTALLER.md#status-update-and-uninstall).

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
