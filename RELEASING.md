# Releasing rigor

## Why releases are pinned

rigor ships hooks: code that runs on other people's machines before their
commands do. A change merged to `main` must not run on anyone's machine until
that person decides to update. Three things make that true, and a release has
to keep all three:

1. **The catalog pins a commit.** After the first release, the plugin entry
   in `.claude-plugin/marketplace.json` is a git source with a `ref` (the
   release tag) and a `sha` (the tagged commit). When both are set, Claude Code
   checks out the `sha`. Measured with Claude Code 2.1.337: with the pin
   unchanged, `claude plugin update` does not move an installation even if the
   repository has new commits.
2. **The version only changes in a release.** For a plugin installed into
   its cache, which is what a pinned catalog gives, Claude Code gives a user
   a new copy only when its version differs from the one they have, so
   `version` in `plugin.json` must be bumped for an update to be picked up,
   and must not change otherwise. (A plugin read from a local folder, the
   state before the first release, follows the files of that folder whatever
   the version says.)
3. **Nothing updates by itself.** From the Claude Code documentation
   ("Discover and install plugins", auto-update defaults for each kind of
   marketplace):

   > **Off by default**: every other marketplace, including the community
   > marketplace, third-party marketplaces, and local development marketplaces.

   and, from "Host a plugin marketplace":

   > Background auto-update is off for your marketplace by default, and
   > `marketplace.json` has no field to turn it on.

   A user can still turn auto-update on for the `rigor` marketplace on their
   own machine. The pin is what protects that user: auto-update then follows
   the catalog, and the catalog only moves in the pin commit of a
   release.

What an installation added from a local clone reads, which is the alternative
form `install.py` prints, depends on the state of the catalog. Each statement is
given with the state it was measured in:

- **Before the first release** (relative sources). Measured with Claude Code
  2.1.339: the plugin is read from the files of that clone (`claude plugin
  list` shows `Read from: <clone>/plugins/rigor`), so it changes when its
  owner pulls or edits the clone. There is no pin yet to protect anyone.
- **With the catalog pinned** (`git-subdir` sources with `ref` and `sha`).
  Measured with Claude Code 2.1.339 on Windows at the first release, with
  the catalog pinned to `rigor--v0.2.0`, once with the marketplace added
  from a local clone and once with it added from GitHub
  (`claude plugin marketplace add seetrex-ai/rigor`): the plugin is
  installed into Claude Code's cache
  (`<config>/plugins/cache/rigor/rigor/0.2.0/`) from the pinned commit; it
  is not read from the clone, and `claude plugin list` names no folder. A pull then changes the clone's copy of the catalog and of the
  rule files, not the installed plugin. A marketplace added from a clone
  still points at it: with the clone moved away, `claude plugin list` shows
  the plugin as `failed to load` and the two update commands exit with `1`.
  The details are in `docs/INSTALLER.md`, "What goes where".

Measured at the second release, 0.2.1, with Claude Code 2.1.339 on Windows:
what the documented update commands do when a newer release exists. With
0.2.0 installed, `claude plugin marketplace update rigor` answers
`Successfully updated marketplace: rigor` and `claude plugin update
rigor@rigor --scope user` answers `Plugin "rigor" updated from 0.2.0 to
0.2.1 for scope user. Restart to apply changes.`, with the marketplace
added from GitHub and with it added from a clone that was then pulled;
`claude plugin list` then shows `Version: 0.2.1`. At the same version the
second command answers that the plugin is already at the latest version.
Measured again at the third release, 0.2.2, from 0.2.1, with Claude Code
2.1.340 on Windows: the same answers, with the marketplace added from
GitHub and with it added from a clone that was then moved to the new
version (the second in a temporary configuration directory).
Measured again at the fourth release, 0.3.0, with Claude Code 2.1.340 on
Windows, in temporary configuration directories: from 0.2.2 with the
marketplace added from a clone that was then moved to the new version, and
with the marketplace added from GitHub, where the plugin had been installed
from the tag of the previous release (its files at 0.2.1) and the
marketplace was then left to follow `main`. Both ended at `Version: 0.3.0`.
Measured at the fifth release, 0.4.0, from 0.3.0, with Claude Code 2.1.346
on Windows, on a maintainer's own installation with the marketplace added
from GitHub: `python install.py update` exited with `0` (the rule files
unchanged, the manifest updated), `claude plugin marketplace update rigor`
answered `Successfully updated marketplace: rigor`, and `claude plugin
update rigor@rigor --scope user` answered `Plugin "rigor" updated from 0.3.0
to 0.4.0 for scope user. Restart to apply changes.`; `install.py status`
and `claude plugin list` then both showed 0.4.0. The marketplace added from
a clone was not measured at this release.
Measured at the sixth release, 0.5.0, from 0.4.0, with Claude Code 2.1.352
on Windows, on a maintainer's own installation with the marketplace added
from GitHub: `python install.py update` exited with `0` (the rule files
unchanged, the manifest updated), `claude plugin marketplace update rigor`
answered `Successfully updated marketplace: rigor`, and `claude plugin
update rigor@rigor --scope user` answered `Plugin "rigor" updated from 0.4.0
to 0.5.0 for scope user. Restart to apply changes.`; `install.py status`
and `claude plugin list` then both showed 0.5.0. The marketplace added from
a clone was not measured at this release.
Measured at the seventh release, 0.6.0, from 0.5.0, with Claude Code 2.1.355
on Windows, on a maintainer's own installation with the marketplace added
from GitHub: `python install.py update` exited with `0` (the rule files
unchanged, the manifest updated), `claude plugin marketplace update rigor`
answered `Successfully updated marketplace: rigor`, and `claude plugin
update rigor@rigor --scope user` answered `Plugin "rigor" updated from 0.5.0
to 0.6.0 for scope user. Restart to apply changes.`; `install.py status`
and `claude plugin list` then both showed 0.6.0. The marketplace added from
a clone was not measured at this release.
Measured at the eighth release, 0.7.0, from 0.6.0, with Claude Code 2.1.357
on Windows, on a maintainer's own installation with the marketplace added
from GitHub: `python install.py update` exited with `0` (the rule files
unchanged, because they had been installed early for the check of step 2;
the manifest updated), `claude plugin marketplace update rigor` answered
`Successfully updated marketplace: rigor`, and `claude plugin update
rigor@rigor --scope user` answered `Plugin "rigor" updated from 0.6.0 to
0.7.0 for scope user. Restart to apply changes.`; `install.py status` and
`claude plugin list` then both showed 0.7.0. The marketplace added from a
clone was not measured at this release.
Step 7 of the release procedure measures the update at each release, and
step 8 corrects the documents if it differs from what they say.

## Before the first release

Until the first release, 0.2.0, the catalog used relative paths
(`"source": "./plugins/rigor"`), and there was nothing to pin.
`test_intent_catalog_pins_released_commit` passes in that state as long as
`RIGOR_RELEASE` is not `1`. Since the follow-up commit of that release the
catalog is pinned to `rigor--v0.2.0`, and the package tests pass with
`RIGOR_RELEASE=1`.

## Commit hygiene (every commit, not only releases)

`tests/package` reads the whole history: the author name and the message of
every commit, and the files. It fails on:

- an e-mail address in a commit message or in an author name that is a
  personal or corporate address, which rules out a trailer that quotes a
  mailbox. What passes (`EMAIL_ALLOWED_LOCAL_PARTS` and
  `EMAIL_ALLOWED_DOMAINS` in `tests/package/test_package.py`): an address
  whose part before the `@` is `noreply` or `git` (the SSH user of a git
  remote), at any domain; and any address at `example.com`, at
  `users.noreply.github.com` (GitHub's per-account address,
  `<id>+<login>@users.noreply.github.com`), at a subdomain of either, or
  under the reserved top-level domain `.invalid`;
- a `Claude-Session:` trailer in a commit message;
- any string of the `RIGOR_FORBIDDEN_STRINGS` list (names of people, companies
  and projects), in files, author names, author e-mails or messages.

The author e-mail of a commit is not held to those forms: the repository
takes contributions from outside, and a contributor may commit with any
address. It is read only for the `RIGOR_FORBIDDEN_STRINGS` list, so an
address a maintainer listed there cannot land. It is published with the
commit all the same and cannot be removed later, so a maintainer who wants
to keep an address out of the history sets GitHub's per-account address for
this repository before the first commit:
`git config user.email <id>+<login>@users.noreply.github.com`. A merge made
with the GitHub web interface is authored with the address of whoever clicks
the button, which is the per-account address only if that account keeps its
e-mail address private. No test fails on either.

A violation that is already pushed can only be removed by rewriting history, so
run the package tests before pushing.

## The instruction manifest (every change to instruction text)

`tests/package/instruction_manifest.json` holds the SHA-256 of every file
of these places: the Markdown files under `rules/`; every file under
`plugins/` and under the root `.claude-plugin/` (each `plugin.json`, the
catalog `marketplace.json`, the agents, the commands, the skills,
`hooks.json`, the launcher and the hook scripts); `AGENTS.md`, the root
`CLAUDE.md`, `SECURITY.md` and `docs/PROJECT_CLAUDE_TEMPLATE.md`; and any
`CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or file of a
`.claude` folder elsewhere in the tree. The exact definition is
`manifest_covers` in `tests/package/test_rule_text.py`.
`test_intent_instruction_files_match_manifest` fails on any difference. A
change to one of those files is merged only together with the manifest
regenerated by

```
python tests/package/update_instruction_manifest.py
```

in the same pull request, and only after a reviewer has read the changed
file against the "Project files" rule of `rules/rigor-core.md`. The manifest
and its test do not judge a change: they make it visible. Never regenerate
the manifest to turn a red run green without having read what changed.

The texts that are pinned word for word (sentences, and ranges of a file
between two anchors, up to a whole file) are data as
well, in `tests/package/instruction_pins.json`; the checks are in
`tests/package/test_rule_text.py`. A change to a pinned text lands in one
pull request: the text, its pin updated to the new wording (by hand, or
`python tests/package/update_instruction_manifest.py --accept-pins <pin ID>`;
the script never rewrites a pin that is not named) and the regenerated
manifest. CI takes both data files from the pull request, so it passes, and
the reviewer reads the diff of the two files against the same rule: nothing
in the tests judges whether a rewording is safe. The logic comes from the
base branch: the pin IDs that must exist are a list in the test code, so a
pull request cannot drop one, and a change to that logic takes effect for
pull requests once it is on `main`. A pull request that adds a pin (its
entry in the data and its ID in the list) passes by `main`'s list, which
does not know the ID yet: the new entry is compared with the text like any
other. The steps are in [CONTRIBUTING.md](CONTRIBUTING.md#wording-is-behavior).

## One-time repository setup

1. **Secret** `RIGOR_FORBIDDEN_STRINGS` (Settings > Secrets and variables >
   Actions): one forbidden string per line. Keep the same list locally in a
   file outside the repository and export it before running the tests:
   `RIGOR_FORBIDDEN_STRINGS="$(cat <path to the list>)"`.

   Export the list only for tests you trust: on `main` after merging, or
   with `main`'s copy of `tests/package` run against the branch
   (`git archive main tests/package | tar -x -C <empty folder>`, then copy it
   over the branch's `tests/package` in a throwaway working copy, keeping the
   branch's own `instruction_manifest.json` and `instruction_pins.json`:
   those two data files describe the branch's instruction text). Never run
   the `tests/package` of a pull request with the list in the environment:
   those tests are code from the pull request, they receive the whole list,
   and a changed test could print it or send it elsewhere.

   CI gives the list to no job of a pull request, not even one opened from a
   branch of this repository. On a pull request it runs the base branch's
   `tests/package` against the tree of the pull request, in a job of its own
   (`package-tests-pr`) that executes no code of the pull request: the tests
   read its files as text and its history through git, and are started with
   `python -I` from outside that tree, with the built-in patterns only. By
   design two files of that folder, both data, come from the pull request
   and not from the base branch: the instruction manifest and the
   instruction pins, so that a pull request which changes instruction text
   and updates them passes, and one which does not update them fails.
   The list is checked on the push to `main`, by the `package-tests` job: it
   guards what has landed. So a private string in a pull request is caught by
   CI only after the merge: run the package tests with the list, as above,
   before you merge.
2. **Tag ruleset** (Settings > Rules > Rulesets > New tag ruleset): target
   `rigor--v*`, enforcement active, with "Restrict creations", "Restrict
   updates", "Restrict deletions" and "Block force pushes"; bypass list limited
   to the maintainers who release. A release tag is the public record of what
   a version contains: nobody should be able to move it or delete it, and
   only maintainers should be able to create one.
3. **Branch ruleset** for `main`: require a pull request and the `ci` status
   checks, block force pushes and deletions. The checks of `macos.yml` are
   not required: they do not run on every pull request, and a required
   check that does not run blocks the merge.

## Release procedure

`X.Y.Z` is the new version. A release adds two commits on a release branch,
the release commit (steps 1 to 3) and the pin commit on top of it (step 5),
and they reach `main` together (step 6); when a change travels with the
release (next paragraph), its commits are under them on the branch and
land in the same push. `main` must never hold the first
without the second: its catalog would then say `X.Y.Z` while still pinning
the previous tag. Measured with the catalog at 0.2.1 pinned to
`rigor--v0.2.0`: a user who installs then gets the rules at the new version
and the plugin at the old one, the version warning at every session start,
and `claude plugin update` answers that the plugin is already at the latest
version.

Between releases the catalog on `main` describes the pinned release, not
the tree next to it: users read the catalog from `main` and the plugin files
from the commit the catalog pins. So a change to the catalog's list of
plugins (an entry added or taken out), or to what the description of a
plugin promises, reaches `main` only in the release that moves the pin: its
commits sit on the release branch, under the release commit, and land in
the one push of step 6. Landed earlier, the catalog would promise what the
pinned commit does not hold. The case that set the rule is the change that
moves the agent caps into the plugin `rigor`: it takes the entry of
`rigor-agent-caps` out of the catalog and describes four hooks, while
`rigor--v0.2.2` pins a plugin `rigor` with three hooks and no caps. With
that catalog on `main` before the pin moves, a user who has
`rigor-agent-caps` and updates the marketplace is left without the caps of
the old plugin (measured with a marketplace added from a folder, under
other names and with a `SessionStart` hook; see
step 7) and gets none from `rigor` 0.2.2, and the documents that say its
two caps run inside the plugin `rigor` are false for that user.

A change that touches only the code of `tests/package` may land on `main`
before the release, and the test code a change needs must: a pull request
is tested with the base branch's `tests/package` code. For the change above
that is two commits, `test(package): accept the agent caps inside the
plugin rigor` and `test(package): the address mask reads wrapped pin text
as it reads`, both on `main` before the pull request that carries the
change is opened. The first alone is not enough: without the second,
`test_intent_package_has_no_private_strings` fails on the new pins.

1. **Bump the version in the three places**, in one commit, the release
   commit, on a release branch cut from `main` (`release-X.Y.Z`):
   - `rules/VERSION`
   - `plugins/rigor/.claude-plugin/plugin.json` (`version`)
   - `.claude-plugin/marketplace.json` (the `version` of the plugin entry)

   `test_intent_versions_agree` fails if any of them differs.

   The manifest covers two of those files (the `plugin.json` and the
   catalog; `rules/VERSION` is not in it), so regenerate it in the same
   commit, after the bump:

   ```
   python tests/package/update_instruction_manifest.py
   ```

   It must report those two files as changed, plus any instruction file
   the release itself changes, each of them already reviewed; a file in its
   output that no reviewer has read is a change that has not been reviewed
   (see "The instruction manifest").

   In the same commit, update the version in the documents: the version
   badge at the top of `README.md` (`test_intent_versions_agree` fails if it
   differs) and the sample output, which no test checks: the plan, the
   installation and `status` in `docs/INSTALLER.md`, and `status` in
   `README.md` under "Verify the installation".

2. **Run the tests and the validation** from the repository root:

   ```
   python -m unittest discover -s tests/hooks
   python -m unittest discover -s tests/installer
   python -m unittest discover -s tests/package
   claude plugin validate . --strict
   claude plugin validate plugins/rigor --strict
   ```

   Run the package tests with `RIGOR_FORBIDDEN_STRINGS` set: without it the
   list check is skipped, and the output names the skipped test
   (`test_intent_package_has_no_private_strings`). If
   `test_intent_instruction_files_match_manifest` fails, an instruction file
   differs from the manifest: find the change and have it reviewed (see "The
   instruction manifest"); a release does not regenerate the manifest on its
   own. The two exceptions are the release's own commits: the version bump
   of step 1 changes the `plugin.json` and the catalog, and the pin of
   step 5 changes the catalog only. The manifest covers those files, and
   each of the two steps regenerates it as it says. Run the package tests
   with the list before step 6, on the release branch with `main`'s copy of
   `tests/package`, never with the tests of a pull request you have not
   read: the tests see the list (see "One-time repository setup"). CI runs
   them with the list only on the push to `main`, and in step 6 that push
   comes with the tag: a failure found then is found after the tag is
   public.

   Then run the check of the rules for a project that is not the user's
   own. No test covers them: they are text, and only a model reading it
   shows whether they hold. It starts Claude Code with your own session,
   so CI cannot run it:

   ```
   python tests/release/check_not_own_project.py --runs 3
   ```

   Run it in the checkout of the release branch: it loads the plugin of
   the tree it is run from, and it disables the installed `rigor@rigor`
   itself, for each run only. The rules are the ones installed in your
   configuration directory, and it says whether they are identical to the
   branch's. When the release changes the rule files, install them first
   from a clone checked out at the release branch (`python install.py
   update`, run in that clone; `--allow-downgrade` from the clone of the
   previous tag takes them back if the release is abandoned). That is your
   own installation moved to the new version early, not a test of
   `install.py`: its tests still run against a temporary directory. Every run
   must pass. A failed run is read, not retried until one passes: the
   output is not deterministic, so a pass is a sample, not a proof. The
   result also depends on your own user-level instructions, which Claude
   Code loads with the rules, and it does not show what the agent would
   do in a longer session. Exit code `2` means that the check could not
   run (for example `claude` is not signed in) and that no run had failed
   before it stopped.

3. **Open the pull request of the release branch** without the pin commit:
   the release commit, on top of the commits of any change that travels
   with this release (see the rule at the top of this procedure), and wait
   for its checks (`ci`) to pass on the release commit:

   ```
   git push origin release-X.Y.Z
   gh pr create --repo <owner>/<repo> --base main --head release-X.Y.Z
   ```

   `ci` does not cover macOS. Run its workflow on the branch, and do not go
   on to step 4 until it has passed on the release commit (the `headSha` it
   shows). A job canceled without a single step (`gh run view <run ID> --json
   jobs` shows its `steps` empty) had no machine: run it again with
   `gh run rerun <run ID> --failed`. Any other failure stops the release:

   ```
   gh workflow run macos.yml --repo <owner>/<repo> --ref release-X.Y.Z
   gh run list --repo <owner>/<repo> --workflow macos.yml --branch release-X.Y.Z --json databaseId,headSha,status,conclusion
   ```

   Do not merge it yet: merged alone, the release commit is the state
   `main` must never serve.

4. **Tag the release commit**, in your clone, without pushing the tag yet.
   First check that `main` has not moved since the branch was cut
   (`git fetch origin`, then `git merge-base --is-ancestor origin/main HEAD`
   exits with `0`); if it has, rebase the release branch and repeat step 3
   before tagging:

   ```
   git tag -a rigor--vX.Y.Z -m "rigor X.Y.Z" <release commit>
   ```

   One tag covers the rules and the plugin: they are versioned together. The tag is
   pushed in step 6, together with the two commits of the release and any
   commits under them.

5. **Pin the catalog in a second commit on the release branch**, the pin
   commit, on top of the release commit. Get the commit the tag points to
   (the commit, not the tag object):

   ```
   git rev-list -n 1 rigor--vX.Y.Z
   ```

   Then give the plugin entry in `.claude-plugin/marketplace.json` a git
   source with that tag and that commit:

   ```json
   {
     "name": "rigor",
     "source": {
       "source": "git-subdir",
       "url": "https://github.com/<owner>/<repo>.git",
       "path": "plugins/rigor",
       "ref": "rigor--vX.Y.Z",
       "sha": "<40 lowercase hex characters>"
     },
     "version": "X.Y.Z"
   }
   ```

   The pin has to be a commit of its own: a
   commit cannot contain its own hash. The tagged commit still has the
   previous pin; that is expected, because users read the catalog from
   `main` and the plugin files from the pinned commit, and `main` receives
   the two commits together.

   The catalog is in the instruction manifest, so regenerate the manifest
   in this commit too, after writing `ref` and `sha`:

   ```
   python tests/package/update_instruction_manifest.py
   ```

   It must report `.claude-plugin/marketplace.json` as changed and nothing
   else.

6. **Check the pinned catalog, then land the two commits and the tag
   together.** The two commits are the release commit and the pin commit;
   the commits of a change that travels with the release are under them on
   the branch and land in the same push. On the pin commit:

   ```
   RIGOR_RELEASE=1 RIGOR_RELEASE_FINAL=1 python -m unittest discover -s tests/package
   claude plugin validate . --strict
   git rev-list -n 1 rigor--vX.Y.Z
   git rev-parse HEAD^
   ```

   With `RIGOR_RELEASE=1`, `test_intent_catalog_pins_released_commit` fails if
   any entry still uses a relative path. `RIGOR_RELEASE_FINAL=1` includes
   that check, set with it or alone, and adds two. The `ref` of each catalog
   entry must be `rigor--v` followed by that entry's `version`: the test
   fails on a catalog that says `X.Y.Z` and still pins the previous tag. And
   the `sha` of each entry must be the commit that tag points to in your
   clone (`git rev-list -n 1 <ref>`): the test fails on any other commit,
   and also when the tag is not in the clone, since step 4 comes before
   this one. And that commit must be the parent of the commit you run the
   test on: the test fails when the tag was put on any commit other than
   the release commit. That switch is for the pin commit only: the
   release commit fails it by construction, so it is not set for the checks
   of step 3, and CI does not set it (the workflow passes `RIGOR_RELEASE`
   and no other switch). The two `git` commands must print the same hash,
   the `sha` written in the entry: the tag is on the release commit, and
   the pin commit is its child.

   Push the pin commit to the pull request and wait for its checks. Then
   land the two commits, with any commits under them, and the tag in one
   push:

   ```
   git push --atomic origin release-X.Y.Z:main rigor--vX.Y.Z
   ```

   The ruleset of `main` requires a code-owner review, which a sole
   maintainer cannot give to their own pull request. So the landing is the
   maintainer's push to `main` under the ruleset's bypass, and the pull
   request is there for the checks. Where another maintainer reviews it,
   the pull request can be merged instead: push the tag first
   (`git push origin rigor--vX.Y.Z`), so that `main` never names a tag that
   does not exist; a tag pushed and not yet merged reaches nobody, because
   users read the catalog from `main`. Merge with a merge commit, never by
   squashing or rebasing: either gives the release commit another hash, and
   the catalog would pin a commit that is not in `main`. If `main` moved
   since the branch was cut, rebase the release branch before step 4,
   before tagging, never after: once the tag exists, nothing goes between or
   under the two commits. If the landing cannot be made after the tag is
   pushed, do not move or delete the tag: see "If a release is wrong". Wait
   for CI to pass on `main`.

   At the first release, the repository variable `RIGOR_RELEASE` was set to
   `1` (Settings > Secrets and variables > Actions > Variables) so that CI
   enforces the pinned form from then on.

7. **Verify as a user** on a machine that has the previous version, once
   with the marketplace added from a local clone (the folder form `install.py`
   prints)
   and once with it added from the git repository. In the folder the
   marketplace was added from, `git pull`, then run `python install.py
   update` (the rules), `claude plugin marketplace update rigor` and `claude
   plugin update rigor@rigor --scope user` (the plugin; the installer never
   runs `claude`). Confirm that the `Version:` of `claude plugin list` and
   the `installed version:` of `python install.py status` are both `X.Y.Z`:
   compare the versions, the plugin being listed proves nothing. (The
   update was first exercised at the second release, 0.2.1, from 0.2.0,
   with Claude Code 2.1.339 on Windows: both ways ended at `Version: 0.2.1`
   and, with the marketplace added from GitHub, the rules went from
   `installed version:  0.2.0` to `0.2.1`; see "Why releases are pinned".
   At the third release, 0.2.2, from 0.2.1, with Claude Code 2.1.340 on
   Windows, both ways ended at `Version: 0.2.2` again. At the fourth
   release, 0.3.0, both ways ended at `Version: 0.3.0`, in temporary
   configuration directories.
   At the fifth release, 0.4.0, from 0.3.0, with Claude Code 2.1.346 on
   Windows, the way with the marketplace added from GitHub ended at
   `Version: 0.4.0` and `installed version:  0.4.0`; the way with it added
   from a clone was not measured.
   At the sixth release, 0.5.0, from 0.4.0, with Claude Code 2.1.352 on
   Windows, the way with the marketplace added from GitHub ended at
   `Version: 0.5.0` and `installed version:  0.5.0`; the way with it added
   from a clone was not measured. The check of step 2 for a project that is
   not the user's own could not run at this release: `claude -p` (2.1.350
   and 2.1.352, Windows) did not answer inside any git repository on the
   maintainer's machine, and the check runs in one; the rule files were
   unchanged from 0.4.0.
   At the seventh release, 0.6.0, from 0.5.0, with Claude Code 2.1.355 on
   Windows, the way with the marketplace added from GitHub ended at
   `Version: 0.6.0` and `installed version:  0.6.0`; the way with it added
   from a clone was not measured. The check of step 2 ran again with that
   version of Claude Code, and passed in three runs out of three.
   At the eighth release, 0.7.0, from 0.6.0, with Claude Code 2.1.357 on
   Windows, the way with the marketplace added from GitHub ended at
   `Version: 0.7.0` and `installed version:  0.7.0`; the way with it added
   from a clone was not measured. The check of step 2 passed in three runs
   out of three, with the rule files of the release installed first, as
   that step says. The macOS workflow of step 3 passed on the release
   commit only after several runs of `gh run rerun --failed`: its Python
   3.12 job was canceled again and again without a single step.
   On Linux, at 0.3.0, a Debian container measured `install.py plan update`
   and the plugin's update at the same version, and the plugin's update from
   0.2.1 to 0.3.0 from a simulated state (see docs/INSTALLER.md); macOS was
   not measured.
   Correct this file if a later update differs.)

   The entry of `rigor-agent-caps` leaves the catalog on `main` in the
   release that carries that change, not before it (see the rule at the top
   of this procedure). At that release, measure one thing more, on an
   installation that has
   `rigor-agent-caps` 0.2.2 installed and enabled, with the marketplace
   added from GitHub: that after `claude plugin marketplace update rigor`
   the old plugin is listed as `failed to load` and its hook, a
   `PreToolUse` hook, no longer runs; what an interactive session shows
   while it is still listed; and that `claude plugin uninstall
   rigor-agent-caps@rigor --scope <scope>` removes it. What is measured
   before that release, with Claude Code 2.1.340 on Windows, is the same
   with a marketplace added from a folder, a throwaway marketplace and
   plugins under other names than the real ones, and a `SessionStart` hook. Write
   the result into `docs/INSTALLER.md`, "If you had rigor-agent-caps
   installed", into the entry of `docs/FAQ.md` about the plugin listed
   as `failed to load`, and into the Update section of `AGENTS.md`, which
   carries the same sentence, not measured with a marketplace added from
   GitHub. `AGENTS.md` is pinned text: update its pin in
   `tests/package/instruction_pins.json` and regenerate the instruction
   manifest in the same commit.

   Measured at the release 0.3.0, with Claude Code 2.1.340 on Windows, in
   a temporary configuration directory, with the marketplace added from
   GitHub at the tag of the previous release, `rigor-agent-caps` installed
   and enabled, and the marketplace then left to follow `main`: after
   `claude plugin marketplace update rigor` the old plugin was listed as
   `failed to load` with `Error: Plugin rigor-agent-caps not found in
   marketplace rigor`, and `claude plugin uninstall rigor-agent-caps@rigor
   --scope user` removed it. Not measured there: that its `PreToolUse` hook
   no longer runs in a session (later, on Linux, it was measured that it is
   not registered: see docs/INSTALLER.md), and what an interactive session
   shows while it is still listed (the temporary configuration has no signed-in
   session).

8. **Re-check what the documents say about the folder and the update.**
   A pinned catalog changes where the plugin is read from. At the first
   release these places were rewritten for the pinned catalog, with the
   fresh installation measured; at the second release, 0.2.1, the update
   from 0.2.0 was measured and written into them. Each release re-checks
   them against what step 7 measured:

   - `README.md`: the Quick start, the note and the warning under
     "Install", and "Updating" under "Status, update and uninstall";
   - `docs/INSTALLER.md`: "Where the plugin comes from" and the paragraphs
     after it under "What goes where", and the two update procedures under
     "Status, update and uninstall";
   - `AGENTS.md`: "Preconditions" and "Update";
   - `docs/FAQ.md`: "I updated and the plugin is still at the old version".

   With the result of step 7, state in each place what holds for a pinned
   catalog, and for which Claude Code version it was measured.

9. **Tell users.** Nothing reaches them until they update: the new version
   pulled into their clone (the folder their marketplace was added from, if
   it was added from a folder), then `python install.py update` and the two
   `claude plugin` update commands of step 7 (`docs/INSTALLER.md`, "Status,
   update and uninstall").

   Nothing in the package announces a new version: the version hook only
   compares the rules and the plugin installed on the user's machine, and
   makes no network call. So, once CI has passed on `main`, publish a
   GitHub Release on the tag, with the section of `CHANGELOG.md` and the
   update commands; whoever watches the repository's releases is told by
   GitHub:

   ```
   gh release create rigor--vX.Y.Z --repo <owner>/<repo> --verify-tag --title "rigor X.Y.Z" --notes-file <file>
   ```

   `--verify-tag` makes the command fail instead of creating a tag: the
   tag is the one step 6 pushed. A Release can be edited or deleted
   without touching the tag. First done at the third release, 0.2.2.

## If a release is wrong

Do not move or delete the tag. Fix forward: release `X.Y.(Z+1)` with the
correction. A user who already updated stays on the bad version until then,
because an update is only picked up when the version changes.
