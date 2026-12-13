"""Package-level tests for the rigor repository.

Run from the repository root:

    python -m unittest discover -s tests/package

Intent tests (``test_intent_*``) protect decisions about what the package
ships and how it is released. Structural tests (``test_structure_*``) check
that the files are well formed. Standard library only, Python 3.8+.
"""

import json
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SKIP_DIRS = {".git", "__pycache__", "node_modules"}

COMPONENTS = (
    "planner",
    "blind-reviewer",
    "adversarial-review",
    "falsifiability-check",
    "intent-tests",
    "one-off-operation",
    "session-continuity",
    "systematic-debugging",
)
NAMESPACE = "rigor"
# The folders under plugins/. The agent caps were a plugin of their own, 'rigor-agent-caps';
# they are a hook of the plugin 'rigor', and the plugin they were is retired
# (test_intent_the_retired_plugin_does_not_come_back).
PLUGIN_NAMES = ("rigor",)
RETIRED_PLUGIN = "rigor-agent-caps"

SETTINGS_FILE_NAMES = {"settings.json", "settings.local.json", ".claude.json"}

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
SHA_RE = re.compile(r"^[0-9a-f]{40}$")

# Stand-ins for a user name that tests and examples may use in a path.
PATH_PLACEHOLDERS = {"u", "user", "x"}
# A Windows user-profile path with a concrete user name, in the forms it takes
# in source files: backslashes, doubled backslashes (JSON and string
# literals), forward slashes, and the Git Bash form with the drive letter as
# the first path segment. The name must hold a letter or a digit, so that
# <name>, %USERNAME% or an ellipsis are not taken for one.
WINDOWS_PROFILE_RE = re.compile(
    r"(?:\b[A-Za-z]:|(?<![\w.])/[A-Za-z])(?:\\{1,2}|/)Users(?:\\{1,2}|/)"
    r"((?=[._-]*[A-Za-z0-9])[A-Za-z0-9._-]+)",
    re.IGNORECASE,
)
HOME_RE = re.compile(r"/home/((?=[._-]*[A-Za-z0-9])[A-Za-z0-9._-]+)/")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# "git" is the SSH user of a git remote, not a mailbox.
EMAIL_ALLOWED_LOCAL_PARTS = {"noreply", "git"}
# example.com, and the top-level domain reserved for addresses that cannot
# exist (RFC 2606), which the hook tests use for their throwaway git identity.
# users.noreply.github.com is GitHub's per-account address
# (<id>+<login>@users.noreply.github.com): it identifies the account that
# signs the commit and is not a mailbox, so it gives away no private address.
EMAIL_ALLOWED_DOMAINS = ("example.com", "invalid", "users.noreply.github.com")
SESSION_TRAILER = "Claude-Session:"

# The public address of the repository. Its owner/name part may appear in the
# files only where a reader needs it to reach the repository: inside a URL of
# the repository, in the command that adds the marketplace from GitHub, and
# as the owner handle in .github/CODEOWNERS. Anywhere else the owner's name is
# a private string like any other.
REPO_URL = "https://github.com/seetrex-ai/rigor"
REPO_OWNER, REPO_NAME = REPO_URL.split("/")[-2:]
REPO_SLUG_ALLOWED_RES = (
    # A URL of the repository: the address itself, a page under it, its .git.
    re.compile(r"https://github\.com/%s/%s(?![A-Za-z0-9_-])" % (re.escape(REPO_OWNER), re.escape(REPO_NAME))),
    re.compile(
        r"claude plugin marketplace add %s/%s(?![A-Za-z0-9_./-])" % (re.escape(REPO_OWNER), re.escape(REPO_NAME))
    ),
)
CODEOWNERS = ".github/CODEOWNERS"
# The pins hold instruction text wrapped into JSON strings of one line each: a
# command of that text can be cut in two by the wrapping. The allowed mentions
# are looked for in the text as it reads, with the lines joined again.
INSTRUCTION_PINS = "tests/package/instruction_pins.json"
WRAPPED_LINE_RE = re.compile(r'",\n[ \t]*"')
# In the commit history the owner's login appears in one more allowed place:
# GitHub's no-reply author address of that account, the form RELEASING.md
# asks maintainers to commit with. It is masked before the list of forbidden
# strings is applied to the history.
REPO_OWNER_NOREPLY_RE = re.compile(
    r"(?<![\w.+-])(?:\d+\+)?%s@users\.noreply\.github\.com(?![\w.-])" % re.escape(REPO_OWNER), re.IGNORECASE
)

COMMUNITY_FILES = (
    "CONTRIBUTING.md",
    "SECURITY.md",
    "CODE_OF_CONDUCT.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "LICENSE",
    "NOTICE",
)

WORKFLOWS_DIR = ".github/workflows"
PINNED_ACTION_RE = re.compile(r"^[^@\s]+@[0-9a-f]{40}$")
READ_ONLY_PERMISSIONS = {"read", "none"}

# Words that are common in Spanish prose and are not English words, plus the
# punctuation and the letter that only Spanish uses. Short words that English
# text also holds ("no", "con", "de", "la", "del" as a key or a keyword) are
# left out on purpose: the test must not fail on English.
SPANISH_RE = re.compile(
    r"\b(?:que|para|los|las|una|cuando|también|tambien|está|según|sólo|más|pero|esto|hacer|"
    r"desde|hasta|porque|donde|cada|sobre|entre|nada|tarea|ronda|revisión|revisiones|"
    r"continuaci[oó]n|sello)\b|[ñ¿¡]",
    re.IGNORECASE,
)
# Spanish that the documentation holds on purpose. These are the legacy names
# of the continuity file and of its seal section, which the continuity hook
# still accepts so that projects created before the translation keep working;
# the documentation has to name them exactly, in capitals, to say so. (The
# example preference "Reply in Spanish" needs no entry: it is English.)
SPANISH_ALLOWED_RE = re.compile(r"\b(?:CONTINUACION|SELLO)\b")


# What every git call here is given before its command, so that no setting of the
# repository (.git/config) starts a program: a file system monitor, a hook, a pager, the
# program that checks signatures. The reasons, the measurement and the test that holds
# this tuple to the same text in every file are in test_repo_hygiene.py (GIT_SAFE).
GIT_SAFE = ("--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
            "-c", "core.pager=cat", "-c", "log.showSignature=false", "-c", "protocol.file.allow=never")


def find_git():
    """Absolute path of the git program, or None. Only the absolute folders of PATH are
    looked into, and never the current directory: started by its bare name, Windows looks
    for git.exe in the current directory first, and a git.exe committed at the root of
    the repository would then run when the tests are started from there. The same helper
    is in every test file that calls git: package tests do not import one another."""
    here = os.path.normcase(os.path.realpath(os.getcwd()))
    names = ["git" + ext for ext in (".exe", ".cmd", ".bat")] if os.name == "nt" else ["git"]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if not os.path.isabs(folder) or os.path.normcase(os.path.realpath(folder)) == here:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def _git(*args):
    """Run git in the repository; return stdout, or None if git is absent or unusable.
    The settings of the repository start no program (GIT_SAFE)."""
    git = find_git()
    if git is None:
        return None
    try:
        proc = subprocess.run(
            [git] + list(GIT_SAFE) + ["-c", "core.quotepath=off"] + list(args),
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            # Windows: the programs git starts in turn are not taken from the current directory
            env=dict(os.environ, NoDefaultCurrentDirectoryInExePath="1"),
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.decode("utf-8", errors="replace")


def _has_git_dir():
    return (ROOT / ".git").exists()


def walk_files():
    """Every file under the repository root, whatever git thinks of it."""
    found = []
    for dirpath, dirnames, filenames in os.walk(str(ROOT)):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            found.append(Path(dirpath) / name)
    return found


def repo_files():
    """Files that belong to the package.

    Inside a git checkout: tracked files plus untracked files that are not
    ignored (what the next ``git add -A`` would publish). Elsewhere, for
    example in a release archive: every file in the tree.
    """
    if _has_git_dir():
        out = _git("ls-files", "-z", "--cached", "--others", "--exclude-standard")
        if out is not None:
            paths = [ROOT / p for p in out.split("\0") if p]
            return sorted(p for p in paths if p.is_file())
    return walk_files()


def read_text(path):
    """Decoded content of a text file, or None for a binary file."""
    data = path.read_bytes()
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def rel(path):
    return path.relative_to(ROOT).as_posix()


def load_json(relative):
    path = ROOT / relative
    if not path.is_file():
        raise AssertionError("missing file: %s" % relative)
    return json.loads(path.read_text(encoding="utf-8"))


def frontmatter_lines(text):
    """Lines of the leading YAML frontmatter block, or None if there is none."""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return lines[1:index]
    return None


def code_fragments(text):
    """Yield (line_number, code) for inline code spans and fenced code lines.

    ``name:`` lines of the leading frontmatter block are skipped: that is
    where a component declares its own bare name.
    """
    lines = text.split("\n")
    front = frontmatter_lines(text)
    front_end = len(front) + 1 if front is not None else 0
    in_fence = False
    for number, line in enumerate(lines, start=1):
        if 1 < number <= front_end and re.match(r"\s*name\s*:", line):
            continue
        if line.lstrip().startswith("```") or line.lstrip().startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            yield number, line
            continue
        for match in re.finditer(r"`+([^`\n]+)`+", line):
            yield number, match.group(1)


def bare_component_tokens(code):
    """Component names used in ``code`` without the ``rigor:`` namespace.

    A token is a run of characters between whitespace, quotes, brackets,
    commas, equals signs and semicolons. ``planner`` and ``/planner`` are bare
    references; ``rigor:planner`` is the namespaced form; a path such as
    ``agents/planner.md`` is a file name, not a reference.
    """
    bare = []
    for token in re.split(r"[\s\"'()\[\]{}<>,;=]+", code):
        token = token.strip().rstrip(".:!?")
        if token.startswith("/") and token.count("/") == 1:
            token = token[1:]
        if token.startswith("@"):
            token = token[1:]
        if token in COMPONENTS:
            bare.append(token)
        elif ":" in token:
            prefix, _, name = token.rpartition(":")
            if name in COMPONENTS and prefix != NAMESPACE:
                bare.append(token)
    return bare


def private_pattern_hits(text):
    """Always-forbidden private strings found in ``text``, as descriptions."""
    hits = []
    for match in WINDOWS_PROFILE_RE.finditer(text):
        if match.group(1).lower() not in PATH_PLACEHOLDERS:
            hits.append("Windows user-profile path: %s" % match.group(0))
    for match in HOME_RE.finditer(text):
        if match.group(1).lower() not in PATH_PLACEHOLDERS:
            hits.append("home directory path: %s" % match.group(0))
    for match in EMAIL_RE.finditer(text):
        local, _, domain = match.group(0).rpartition("@")
        domain = domain.lower()
        if local.lower() in EMAIL_ALLOWED_LOCAL_PARTS:
            continue
        if any(domain == d or domain.endswith("." + d) for d in EMAIL_ALLOWED_DOMAINS):
            continue
        hits.append("e-mail address: %s" % match.group(0))
    return hits


def mask_repository_address(where, text):
    """``text`` with the allowed mentions of the repository address replaced."""
    if where == INSTRUCTION_PINS:
        text = WRAPPED_LINE_RE.sub(" ", text)
    for pattern in REPO_SLUG_ALLOWED_RES:
        text = pattern.sub("<repository>", text)
    if where == CODEOWNERS:
        text = re.sub(r"(?<![\w@])@%s(?![\w-])" % re.escape(REPO_OWNER), "<owner>", text)
    return text


def strip_yaml_comments(text):
    """``text`` without YAML comments (a # at the start of a line or after a space)."""
    return "\n".join(re.sub(r"(^|\s)#.*$", "", line) for line in text.split("\n"))


def permissions_blocks(text):
    """Yield (line_number, indent, {scope: access} or scalar) for each ``permissions:`` key."""
    lines = text.split("\n")
    for index, line in enumerate(lines):
        match = re.match(r"^(\s*)permissions\s*:\s*(.*?)\s*$", line)
        if not match:
            continue
        indent = len(match.group(1))
        if match.group(2):
            yield index + 1, indent, match.group(2)
            continue
        scopes = {}
        for following in lines[index + 1:]:
            if not following.strip():
                continue
            if len(following) - len(following.lstrip()) <= indent:
                break
            key, _, value = following.strip().partition(":")
            scopes[key.strip()] = value.strip().strip("'\"")
        yield index + 1, indent, scopes


def spanish_hits(text):
    """Spanish words found in ``text`` outside the allow-list."""
    return [m.group(0) for m in SPANISH_RE.finditer(SPANISH_ALLOWED_RE.sub("", text))]


def stale_refs(entries):
    """The plugin entries of a catalog whose git source is not pinned to the tag of the
    entry's own version (`ref` other than "rigor--v" + `version`), as messages. An entry
    with a relative path has no ref and is not judged here."""
    problems = []
    for entry in entries:
        source = entry.get("source")
        if not isinstance(source, dict):
            continue
        expected = "rigor--v%s" % entry.get("version")
        if source.get("ref") != expected:
            problems.append("%s: version %s is pinned to the ref %r, not to %r"
                            % (entry.get("name"), entry.get("version"), source.get("ref"), expected))
    return problems


def tag_commit(ref):
    """The commit the tag ``ref`` points to in the local repository (the commit, not the
    tag object), or None: no such tag, no repository, no git."""
    out = _git("rev-list", "-n", "1", "refs/tags/%s" % ref)
    return out.strip() if out and out.strip() else None


def off_release_commit(entries, parent):
    """The plugin entries of a catalog whose `sha` is not ``parent``, the parent of the
    commit that holds the catalog (the release commit), as messages. An entry with a
    relative path is not judged here."""
    return ["%s: the sha %r is not the parent of this commit, %r: the tag must be on the "
            "release commit and the pin commit must be its child (RELEASING.md, steps 4 and 5)"
            % (entry.get("name"), entry["source"].get("sha"), parent)
            for entry in entries
            if isinstance(entry.get("source"), dict) and entry["source"].get("sha") != parent]


def mispinned_shas(entries, commit_of):
    """The plugin entries of a catalog whose `sha` is not the commit their `ref` points
    to, as messages. ``commit_of`` gives the commit of a tag, or None when the tag is not
    there, which is a problem too: the tag is created before the catalog is pinned to it.
    An entry with a relative path, or with a `ref` that is not text, is not judged here."""
    problems = []
    for entry in entries:
        source = entry.get("source")
        if not isinstance(source, dict) or not isinstance(source.get("ref"), str):
            continue
        ref, commit = source["ref"], commit_of(source["ref"])
        if commit is None:
            problems.append("%s: the tag %r is not in the local repository: create the tag first "
                            "(RELEASING.md, step 4), then pin it" % (entry.get("name"), ref))
        elif source.get("sha") != commit:
            problems.append("%s: the sha %r is not the commit the tag %r points to, %s"
                            % (entry.get("name"), source.get("sha"), ref, commit))
    return problems


def git_history_text(author_emails=False):
    """Author names and messages of every commit, or ''.

    With ``author_emails``, the author e-mail of every commit as well. Returns
    '' when there is no ``.git`` directory (a release archive) or the
    repository has no commits yet.
    """
    if not _has_git_dir():
        return ""
    if _git("rev-list", "--all", "--max-count=1") in (None, ""):
        return ""
    out = _git("log", "--all", "--format=%s%%B" % ("%an%n%ae%n" if author_emails else "%an%n"))
    if out is None:
        raise AssertionError("git log failed in a repository that has commits")
    return out


class IntentTests(unittest.TestCase):
    maxDiff = None

    def test_intent_no_settings_shipped(self):
        # Decision: the package never ships Claude Code settings. Settings
        # belong to the user; a shipped settings file could change
        # permissions or enable hooks on install without being read.
        found = [rel(p) for p in walk_files() if p.name in SETTINGS_FILE_NAMES]
        self.assertEqual(found, [], "settings files must not be shipped")

    def test_intent_the_retired_plugin_does_not_come_back(self):
        # Decision: the agent caps are a hook of the main plugin, active for every user.
        # The opt-in plugin they used to be, 'rigor-agent-caps', is retired whole and
        # nothing of it is left: no folder under plugins/, no catalog entry, and no
        # 'defaultEnabled' key in what Claude Code reads of a plugin. The main plugin
        # wires the hook exactly once, and the installer never mentions the retired
        # plugin. (The same on mutated copies of the tree: the test of this name in
        # test_repo_hygiene.py.)
        hooks = (ROOT / "plugins/rigor/hooks/hooks.json").read_text(encoding="utf-8")
        catalog = (ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8")
        declared = (ROOT / "plugins/rigor/.claude-plugin/plugin.json").read_text(encoding="utf-8")
        self.assertFalse(os.path.lexists(os.path.join(str(ROOT), "plugins", RETIRED_PLUGIN)),
                         "plugins/%s is back" % RETIRED_PLUGIN)
        self.assertEqual(sorted(p.name for p in (ROOT / "plugins").iterdir()), ["rigor"])
        self.assertEqual(PLUGIN_NAMES, ("rigor",))
        self.assertEqual([entry.get("name") for entry in json.loads(catalog)["plugins"]], ["rigor"])
        self.assertEqual(hooks.lower().count("agent_caps"), 1, "plugins/rigor/hooks/hooks.json wires the caps once")
        self.assertEqual(hooks.count('/hooks/agent_caps.py\\""'), 1)
        self.assertTrue((ROOT / "plugins/rigor/hooks/agent_caps.py").is_file())
        for where, text in (("marketplace.json", catalog), ("plugin.json", declared), ("hooks.json", hooks)):
            self.assertNotIn("defaultenabled", text.lower(), "%s holds a defaultEnabled key" % where)
            self.assertNotIn(RETIRED_PLUGIN, text.lower(), "%s names the retired plugin" % where)
            self.assertNotIn("agent-caps", text.lower(), "%s names the retired plugin" % where)
        installer = (ROOT / "install.py").read_text(encoding="utf-8")
        self.assertNotIn(RETIRED_PLUGIN, installer.lower(), "install.py mentions the retired plugin")
        self.assertNotIn("agent_caps", installer.lower(), "install.py mentions the agent caps")

    def test_intent_rules_reference_namespaced_components(self):
        # Decision: components are installed as a plugin, so rules, agents
        # and skills must call them by their namespaced name (rigor:planner).
        # A bare name would resolve to nothing, or to somebody else's agent.
        files = sorted((ROOT / "rules").rglob("*.md"))
        files += sorted((ROOT / "plugins/rigor/agents").glob("*.md"))
        files += sorted((ROOT / "plugins/rigor/skills").rglob("*.md"))
        self.assertTrue(
            any(p.parent == ROOT / "rules" for p in files), "no rules/*.md files found"
        )
        self.assertTrue(
            any(p.parent == ROOT / "plugins/rigor/agents" for p in files),
            "no plugins/rigor/agents/*.md files found",
        )
        self.assertTrue(
            any(ROOT / "plugins/rigor/skills" in p.parents for p in files),
            "no plugins/rigor/skills/**/*.md files found",
        )
        problems = []
        for path in files:
            text = path.read_text(encoding="utf-8")
            for number, code in code_fragments(text):
                for token in bare_component_tokens(code):
                    problems.append("%s:%d: `%s` is not in its %s: form" % (rel(path), number, token, NAMESPACE))
        self.assertEqual(problems, [])

    def test_intent_versions_agree(self):
        # Decision: one version number for the whole package. Rules are
        # copied by the installer and plugins are cached by version; if the
        # numbers drift, an update can leave rules and plugin out of step.
        versions = {}
        version_file = ROOT / "rules/VERSION"
        self.assertTrue(version_file.is_file(), "missing file: rules/VERSION")
        versions["rules/VERSION"] = version_file.read_text(encoding="utf-8").strip()
        for name in PLUGIN_NAMES:
            relative = "plugins/%s/.claude-plugin/plugin.json" % name
            versions[relative] = load_json(relative).get("version")
        catalog = load_json(".claude-plugin/marketplace.json")
        metadata = catalog.get("metadata")
        if isinstance(metadata, dict) and "version" in metadata:
            versions["marketplace.json metadata.version"] = metadata["version"]
        if "version" in catalog:
            versions["marketplace.json version"] = catalog["version"]
        for entry in catalog.get("plugins", []):
            if "version" in entry:
                versions["marketplace.json plugins[%s].version" % entry.get("name")] = entry["version"]
        for where, version in versions.items():
            self.assertIsInstance(version, str, "%s has no version string" % where)
            self.assertRegex(version, SEMVER_RE, "%s is not X.Y.Z" % where)
        self.assertEqual(len(set(versions.values())), 1, "versions disagree: %r" % versions)
        # The README shows the version in a static badge. A static badge
        # cannot follow the files, so it is held to them here.
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for shown in re.findall(r"img\.shields\.io/badge/version-([^-)\s]+)-", readme):
            self.assertEqual(shown, versions["rules/VERSION"], "the version badge of README.md is stale")

    def test_intent_license_declarations_agree(self):
        # Decision: one license for the repository. LICENSE names it under
        # "Abbreviation"; the plugin metadata and the README badge must name
        # the same one, so that none of them is left behind by a change.
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        found = re.search(r"^## Abbreviation\n\n(\S+)$", text, re.M)
        self.assertIsNotNone(found, "LICENSE names no abbreviation")
        license_id = found.group(1)
        for name in PLUGIN_NAMES:
            relative = "plugins/%s/.claude-plugin/plugin.json" % name
            self.assertEqual(load_json(relative).get("license"), license_id, "%s names another license" % relative)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        badges = re.findall(r"img\.shields\.io/badge/license-(.+?)-blue", readme)
        self.assertEqual([b.replace("--", "-") for b in badges], [license_id], "the license badge of README.md")

    def test_intent_catalog_pins_released_commit(self):
        # Decision: a released catalogue points every plugin at a git source
        # pinned to a tag (ref) and its commit (sha), so that changes merged
        # later do not reach anyone until a new release moves the pin.
        #
        # Before the first release the catalogue uses relative paths and this
        # test passes without RIGOR_RELEASE. Once the catalogue is pinned,
        # set RIGOR_RELEASE=1 (see RELEASING.md): from then on a relative
        # path fails the test.
        #
        # RIGOR_RELEASE_FINAL=1 is the check of the pin commit of a release
        # (RELEASING.md, step 6): each entry's ref must be the tag of the
        # entry's own version, and its sha the commit that tag points to in
        # the local repository; a tag that is not there fails, because the
        # tag is created (step 4) before the catalogue is pinned to it. It
        # includes the checks of RIGOR_RELEASE=1. It is a switch of its own
        # because the release commit, which the tag points to, still pins
        # the previous tag: a commit cannot contain its own hash.
        catalog = load_json(".claude-plugin/marketplace.json")
        entries = catalog.get("plugins")
        self.assertIsInstance(entries, list, "marketplace.json has no plugins list")
        names = [entry.get("name") for entry in entries]
        for name in PLUGIN_NAMES:
            self.assertIn(name, names, "marketplace.json does not list %s" % name)
        final = os.environ.get("RIGOR_RELEASE_FINAL", "") == "1"
        release = final or os.environ.get("RIGOR_RELEASE", "") == "1"
        problems = []
        for entry in entries:
            name = entry.get("name")
            source = entry.get("source")
            if isinstance(source, str):
                if release:
                    problems.append("%s: relative path source %r in a release" % (name, source))
                continue
            if not isinstance(source, dict):
                problems.append("%s: source is neither a path nor an object" % name)
                continue
            sha = source.get("sha")
            ref = source.get("ref")
            if not (isinstance(sha, str) and SHA_RE.match(sha)):
                problems.append("%s: git source without a 40-hex lowercase sha" % name)
            if not (isinstance(ref, str) and ref.strip()):
                problems.append("%s: git source without a ref" % name)
        if final:
            # The sha is compared once every ref is the tag of the release.
            problems += stale_refs(entries) or mispinned_shas(entries, tag_commit)
            if not problems:
                # The tag is on the release commit, the parent of the pin commit: a tag put
                # on another commit would pin the catalog to files of another version.
                parent = (_git("rev-parse", "--verify", "HEAD^") or "").strip()
                problems += off_release_commit(entries, parent)
        self.assertEqual(problems, [])
        # Positive controls: the comparison accepts the tag of the version and no other.
        pinned = {"name": "rigor", "version": "1.2.3", "source": {"ref": "rigor--v1.2.3", "sha": "0" * 40}}
        stale = {"name": "rigor", "version": "1.2.3", "source": {"ref": "rigor--v1.2.2", "sha": "0" * 40}}
        self.assertEqual(stale_refs([pinned, {"name": "local", "version": "1.2.3", "source": "./plugins/x"}]), [])
        self.assertEqual(stale_refs([pinned, stale]),
                         ["rigor: version 1.2.3 is pinned to the ref 'rigor--v1.2.2', not to 'rigor--v1.2.3'"])
        self.assertEqual(len(stale_refs([{"name": "rigor", "version": "1.2.3", "source": {"sha": "0" * 40}}])), 1)
        # And that commit is the parent of the commit that holds the catalog.
        self.assertEqual(off_release_commit([pinned, {"name": "local", "source": "./plugins/x"}], "0" * 40), [])
        self.assertEqual(len(off_release_commit([pinned], "1" * 40)), 1)
        self.assertEqual(len(off_release_commit([pinned], "")), 1)
        # And the sha is the commit of the tag named by the ref, which must be there.
        tags = {"rigor--v1.2.3": "0" * 40}
        moved = {"name": "rigor", "version": "1.2.3", "source": {"ref": "rigor--v1.2.3", "sha": "1" * 40}}
        self.assertEqual(mispinned_shas([pinned, {"name": "local", "source": "./plugins/x"}], tags.get), [])
        self.assertEqual(mispinned_shas([pinned, moved], tags.get),
                         ["rigor: the sha %r is not the commit the tag 'rigor--v1.2.3' points to, %s"
                          % ("1" * 40, "0" * 40)])
        self.assertEqual(mispinned_shas([pinned, stale], tags.get),
                         ["rigor: the tag 'rigor--v1.2.2' is not in the local repository: create the tag "
                          "first (RELEASING.md, step 4), then pin it"])
        self.assertIsNone(tag_commit("rigor--v0.0.0-no-such-tag"))

    def test_the_address_mask_keeps_a_bare_owner_mention_in_the_pins(self):
        # The pins are read with their wrapped lines joined, so that a command cut in two by
        # the wrapping is masked; a mention of the owner that is no address still shows.
        slug = "%s/%s" % (REPO_OWNER, REPO_NAME)
        cut = 'run `claude plugin marketplace",\n      "add %s` first' % slug
        self.assertNotIn(REPO_OWNER, mask_repository_address(INSTRUCTION_PINS, cut))
        self.assertIn(REPO_OWNER, mask_repository_address("README.md", cut))
        for bare in ('written by %s",\n      "and others' % REPO_OWNER, "see %s on the web" % slug):
            self.assertIn(REPO_OWNER, mask_repository_address(INSTRUCTION_PINS, bare), bare)

    def test_intent_package_has_no_private_strings(self):
        # Decision: nothing that identifies a person, a company or a machine
        # is published, neither in the files nor in the commit history.
        #
        # Two layers. The patterns below always run. The exact strings to
        # reject (names, companies, projects) come from the environment
        # variable RIGOR_FORBIDDEN_STRINGS, one per line; in CI it is filled
        # from a repository secret so that the list itself is never in the
        # repository.
        #
        # The author e-mail of a commit is not held to the patterns: the
        # repository takes contributions from outside, and a contributor may
        # commit with any address. It is still read for the list of forbidden
        # strings, so that an address a maintainer listed there cannot land.
        texts = []
        for path in repo_files():
            text = read_text(path)
            if text is not None:
                texts.append((rel(path), text))
        self.assertTrue(texts, "no text files found under %s" % ROOT)
        history = git_history_text()
        history_with_emails = REPO_OWNER_NOREPLY_RE.sub(
            "<owner no-reply address>", git_history_text(author_emails=True)
        )

        # The repository's own address is public, but only as an address: the
        # allowed mentions are masked, and what is left of each file is what
        # the checks below read.
        texts = [(where, mask_repository_address(where, text)) for where, text in texts]

        problems = []
        for where, text in texts:
            for hit in private_pattern_hits(text):
                problems.append("%s: %s" % (where, hit))
            if REPO_OWNER.lower() in text.lower():
                problems.append("%s: the repository owner's name outside a repository URL or command" % where)
        for hit in private_pattern_hits(history):
            problems.append("git history: %s" % hit)
        if SESSION_TRAILER.lower() in history.lower():
            problems.append("git history: a commit message contains %s" % SESSION_TRAILER)
        self.assertEqual(problems, [], "private strings found")

        forbidden = [
            line.strip()
            for line in os.environ.get("RIGOR_FORBIDDEN_STRINGS", "").splitlines()
            if line.strip()
        ]
        if not forbidden:
            self.skipTest(
                "RIGOR_FORBIDDEN_STRINGS is empty: the built-in patterns passed, "
                "but the list of forbidden strings was NOT checked"
            )
        # Report the index of the entry, never the entry: CI logs are readable
        # by more people than the secret is.
        for index, needle in enumerate(forbidden, start=1):
            lowered = needle.lower()
            for where, text in texts:
                if lowered in text.lower():
                    problems.append("%s: contains forbidden string #%d" % (where, index))
            if lowered in history_with_emails.lower():
                problems.append("git history: contains forbidden string #%d" % index)
        self.assertEqual(problems, [], "forbidden strings found")

    def test_intent_community_files_present(self):
        # Decision: the repository is open to outside contributions, so the
        # files that tell a stranger how to contribute, how to report a
        # vulnerability, what conduct is expected and under which licence the
        # work is shared are part of the package, not an extra.
        problems = []
        for relative in COMMUNITY_FILES:
            path = ROOT / relative
            if not path.is_file():
                problems.append("%s: missing" % relative)
            elif not path.read_text(encoding="utf-8").strip():
                problems.append("%s: empty" % relative)
        self.assertEqual(problems, [])

    def test_intent_ci_is_safe_for_fork_pull_requests(self):
        # Decision: CI runs the code of pull requests from forks, which nobody
        # has reviewed yet. So no workflow may use the pull_request_target
        # event (it runs with the secrets and the write token of this
        # repository), the token is read-only for every job, and every action
        # is pinned to a commit, because a tag can be moved to other code.
        workflows = sorted((ROOT / WORKFLOWS_DIR).glob("*.y*ml"))
        self.assertTrue(workflows, "no workflow files found under %s" % WORKFLOWS_DIR)
        problems = []
        for path in workflows:
            where = rel(path)
            text = strip_yaml_comments(path.read_text(encoding="utf-8"))
            if "pull_request_target" in text:
                problems.append("%s: uses the pull_request_target event" % where)
            if not re.search(r"^\s*pull_request\s*:", text, re.MULTILINE):
                problems.append("%s: does not run on pull_request" % where)
            blocks = list(permissions_blocks(text))
            if not any(indent == 0 for _, indent, _ in blocks):
                problems.append("%s: no top-level permissions" % where)
            for number, _, scopes in blocks:
                if isinstance(scopes, str):
                    if scopes not in ("read-all", "{}"):
                        problems.append("%s:%d: permissions: %s" % (where, number, scopes))
                    continue
                if not scopes:
                    problems.append("%s:%d: empty permissions block" % (where, number))
                for scope, access in sorted(scopes.items()):
                    if access not in READ_ONLY_PERMISSIONS:
                        problems.append("%s:%d: permission %s: %s is not read-only" % (where, number, scope, access))
            uses = re.findall(r"^\s*(?:-\s*)?uses\s*:\s*(\S+)", text, re.MULTILINE)
            if not uses:
                problems.append("%s: no 'uses:' found; the pin check did not run" % where)
            for action in uses:
                action = action.strip("'\"")
                if action.startswith("./"):
                    continue  # an action of this repository, at the checked-out commit
                if not PINNED_ACTION_RE.match(action):
                    problems.append("%s: action not pinned to a 40-hex commit: %s" % (where, action))
        self.assertEqual(problems, [])

    def test_intent_docs_are_english(self):
        # Decision: everything a person or an agent reads is in English: the
        # documentation, the rules, the agents and skills (which are prompts)
        # and the issue and pull-request forms. One language keeps every
        # instruction reviewable by every maintainer and contributor.
        self.assertEqual(spanish_hits("Tasks are classified by risk. See tasks/CONTINUACION.md, SELLO."), [])
        self.assertTrue(spanish_hits("Las tareas se clasifican por riesgo, no por tamaño."))
        self.assertTrue(spanish_hits("see tasks/continuacion.md"), "the allow-list is exact, capitals included")
        docs = [
            p for p in repo_files()
            if p.suffix == ".md" or (p.suffix in (".yml", ".yaml") and rel(p).startswith(".github/"))
        ]
        for needed in ("README.md", "rules/rigor-core.md", "plugins/rigor/agents/planner.md"):
            self.assertIn(ROOT / needed, docs, "%s is not among the scanned files" % needed)
        self.assertTrue(
            any(ROOT / "plugins/rigor/skills" in p.parents for p in docs), "no skill is among the scanned files"
        )
        problems = []
        for path in docs:
            text = path.read_text(encoding="utf-8")
            for number, line in enumerate(text.split("\n"), start=1):
                for word in spanish_hits(line):
                    problems.append("%s:%d: Spanish text: %r" % (rel(path), number, word))
        self.assertEqual(problems, [], "Spanish text in files that must be in English")

    def test_intent_plugin_has_session_commands(self):
        # Decision: the person opens and closes a working session with a
        # command (/rigor:resume, /rigor:close) instead of having to remember
        # how to ask for the rituals. Each command only hands over to the
        # continuity skill, called by its namespaced name, so that the
        # rituals are defined in one place.
        for name in ("close", "resume"):
            relative = "plugins/rigor/commands/%s.md" % name
            path = ROOT / relative
            self.assertTrue(path.is_file(), "missing command file: %s" % relative)
            text = path.read_text(encoding="utf-8")
            front = frontmatter_lines(text)
            self.assertIsNotNone(front, "%s: does not start with a YAML frontmatter block" % relative)
            self.assertTrue(
                any(re.match(r"^description\s*:\s*\S", line) for line in front),
                "%s: frontmatter has no description" % relative,
            )
            body = "\n".join(text.split("\n")[len(front) + 2:])
            self.assertIn("%s:session-continuity" % NAMESPACE, body, "%s does not name the skill" % relative)
            bare = [token for _, code in code_fragments(text) for token in bare_component_tokens(code)]
            self.assertEqual(bare, [], "%s: component not in its %s: form" % (relative, NAMESPACE))


class StructureTests(unittest.TestCase):
    maxDiff = None

    def test_structure_skills_and_agents_have_frontmatter(self):
        skills = sorted((ROOT / "plugins").rglob("SKILL.md"))
        agents = sorted(p for p in (ROOT / "plugins").glob("*/agents/*.md"))
        self.assertTrue(skills, "no SKILL.md files found under plugins/")
        self.assertTrue(agents, "no agent files found under plugins/*/agents/")
        problems = []
        for path in skills + agents:
            text = path.read_text(encoding="utf-8")
            front = frontmatter_lines(text)
            if front is None:
                problems.append("%s: does not start with a YAML frontmatter block" % rel(path))
                continue
            for key in ("name", "description"):
                pattern = re.compile(r"^%s\s*:\s*\S" % key)
                if not any(pattern.match(line) for line in front):
                    problems.append("%s: frontmatter has no %s" % (rel(path), key))
        self.assertEqual(problems, [])

    def test_structure_json_files_parse(self):
        problems = []
        json_files = [p for p in repo_files() if p.suffix == ".json"]
        for path in json_files:
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except (ValueError, UnicodeDecodeError) as error:
                problems.append("%s: %s" % (rel(path), error))
        self.assertEqual(problems, [])
        self.assertTrue(json_files, "no JSON files found")

    def test_structure_no_crlf_line_endings(self):
        problems = []
        for path in repo_files():
            data = path.read_bytes()
            if b"\0" in data:
                continue
            if b"\r" in data:
                problems.append(rel(path))
        self.assertEqual(problems, [], "files with CR or CRLF line endings")

    def test_structure_run_python_has_shebang(self):
        scripts = sorted((ROOT / "plugins").rglob("run-python.sh"))
        self.assertTrue(scripts, "no run-python.sh files found under plugins/")
        problems = [rel(p) for p in scripts if not p.read_bytes().startswith(b"#!")]
        self.assertEqual(problems, [], "run-python.sh without a #! first line")


if __name__ == "__main__":
    unittest.main()
