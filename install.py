#!/usr/bin/env python3
"""Installer for the rigor Claude Code configuration package.

It delivers the one thing a plugin cannot deliver by itself: the rule files,
copied as flat files into ``<config dir>/rules/``. The plugin is installed by
the person, with Claude Code's own ``claude plugin`` commands; this installer
prints them and never executes ``claude`` nor any other program.

The installer only ever writes the rule files listed below and its manifest
``<config dir>/rigor-install.json``. It never overwrites or deletes a file
unless the manifest proves the file is its own and unchanged.

Usage: ``python install.py [plan|install|update|uninstall|status] [options]``.
With no subcommand it runs ``plan``, which writes nothing.

Standard library only; Python 3.8+.
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys

PACKAGE = "rigor"
MARKETPLACE_NAME = "rigor"
PLUGIN_ID = "rigor@rigor"
MANIFEST_NAME = "rigor-install.json"
MANIFEST_SCHEMA = 1
RULES_DIR = "rules"

# (source path relative to the repository, target path relative to config dir)
CORE_RULES = (
    ("rules/rigor-core.md", "rules/rigor-core.md"),
    ("rules/rigor-agents.md", "rules/rigor-agents.md"),
)
PERSONAL_RULE = ("rules/optional/rigor-personal.example.md", "rules/rigor-personal.md")
# Every rule target any released version of this installer has EVER written.
# These are the only paths a manifest may list, so that a manifest written by
# an older version can still be read, updated and uninstalled. A target that
# a later version stops installing is removed from CORE_RULES / PERSONAL_RULE
# above but STAYS in this list.
EVER_WRITTEN_TARGETS = frozenset(
    [
        "rules/rigor-core.md",
        "rules/rigor-agents.md",
        "rules/rigor-personal.md",
    ]
)
VERSION_FILE = "rules/VERSION"
# Names of the installer's own temp files and of the staging directory used
# to create the config directory: only these exact names are ever cleaned up.
TEMP_PREFIX = ".rigor-tmp-"
TEMP_NAME = re.compile(r"\.rigor-tmp-[0-9a-f]{16}\Z")

EXIT_OK = 0
EXIT_FAILED = 1  # the operating system refused a read or a write (I/O)
EXIT_USAGE = 2  # nothing to act on, broken repository or manifest
EXIT_CONFLICT = 3  # a target path is not provably ours; nothing was changed

VERSION_FORMAT = re.compile(r"[0-9]{1,9}(\.[0-9]{1,9})*\Z")
# What the person can do when the manifest cannot be trusted.
MANIFEST_WAY_OUT = (
    "To get out: move that file away (rename it, for example), run 'install' "
    "again, and resolve the CONFLICT it then reports for each rule file that is "
    "already there (move or remove those files)."
)


class InstallerError(Exception):
    """A failure that ends the run with a message and an exit code."""

    def __init__(self, message, code):
        super().__init__(message)
        self.code = code


def say(message=""):
    print(message)
    sys.stdout.flush()


def warn(message):
    print(message, file=sys.stderr)
    sys.stderr.flush()


def make_output_robust():
    """Never fail on a character the output encoding lacks (a config path
    with non-ASCII characters printed to a redirected cp1252 stream)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


# --------------------------------------------------------------------------
# Paths, hashing, atomic writes
# --------------------------------------------------------------------------


def repo_dir():
    """The repository is the directory that contains this script."""
    return os.path.dirname(os.path.abspath(__file__))


def config_dir():
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.expanduser("~"), ".claude")


def target_path(cfg, rel):
    return os.path.join(cfg, *rel.split("/"))


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    with open(path, "rb") as handle:
        return sha256_bytes(handle.read())


def is_link(path):
    """True for a symlink, a Windows junction or any other reparse point."""
    if os.path.islink(path):
        return True
    isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+
    if isjunction is not None and isjunction(path):
        return True
    try:
        attributes = os.lstat(path).st_file_attributes
    except (OSError, AttributeError):  # the attribute exists only on Windows
        return False
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def create_temp(directory):
    """Create a new temp file in ``directory``; return ``(fd, path)``.

    Unlike ``tempfile.mkstemp`` it asks for mode 0666, so the file gets the
    normal permissions for a new file once the umask is applied.
    """
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    while True:
        tmp = os.path.join(directory, TEMP_PREFIX + os.urandom(8).hex())
        try:
            return os.open(tmp, flags, 0o666), tmp
        except FileExistsError:
            continue


def atomic_write(path, data):
    """Write bytes to ``path`` through a temp file in the same directory.

    A new file gets the normal permissions for new files (the umask applies);
    a replaced file keeps the permission bits it had.
    """
    directory = os.path.dirname(path)
    fd, tmp = create_temp(directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if os.name == "posix" and os.path.isfile(path):
            os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def stale_temp_files(directory):
    """Regular files in ``directory`` that carry the installer's temp name:
    what a run killed in the middle of ``atomic_write`` left behind."""
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []
    found = []
    for name in names:
        path = os.path.join(directory, name)
        if TEMP_NAME.match(name) and not is_link(path) and os.path.isfile(path):
            found.append(path)
    return found


def stale_staging_dirs(cfg):
    """Staging directories left next to the config directory by a run killed
    while creating it. Only a real directory with the temp name that holds
    nothing but a manifest and temp files qualifies."""
    parent = os.path.dirname(cfg)
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        return []
    found = []
    for name in names:
        path = os.path.join(parent, name)
        if not TEMP_NAME.match(name) or is_link(path) or not os.path.isdir(path):
            continue
        inside = set(os.listdir(path))
        temps = set(os.path.basename(tmp) for tmp in stale_temp_files(path))
        manifest = os.path.join(path, MANIFEST_NAME)
        if MANIFEST_NAME in inside and (is_link(manifest) or not os.path.isfile(manifest)):
            continue
        if inside <= temps | {MANIFEST_NAME}:
            found.append(path)
    return found


def stale_leftovers(cfg):
    """Everything ``remove_stale_leftovers`` would delete. Reads only."""
    files = stale_temp_files(cfg) + stale_temp_files(target_path(cfg, RULES_DIR))
    return files, stale_staging_dirs(cfg)


def remove_stale_leftovers(cfg):
    files, staging = stale_leftovers(cfg)
    for path in files:
        os.unlink(path)
        say("  removed stale temporary file %s" % path)
    for path in staging:
        for inner in stale_temp_files(path) + [os.path.join(path, MANIFEST_NAME)]:
            if os.path.lexists(inner):
                os.unlink(inner)
        os.rmdir(path)
        say("  removed stale staging directory %s" % path)


def print_stale_leftovers(cfg):
    files, staging = stale_leftovers(cfg)
    if files or staging:
        say("Leftovers of an interrupted run:")
        for path in files + staging:
            say("  remove        %s" % path)
    return files


def version_key(version):
    """``"1.2.10"`` -> ``(1, 2, 10)``; trailing zeros do not count. Both the
    repository's version and the manifest's are checked against
    VERSION_FORMAT when they are read, so every component is a number."""
    parts = [int(part) for part in version.split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(installed, available):
    return version_key(installed) > version_key(available)


# --------------------------------------------------------------------------
# Repository payload
# --------------------------------------------------------------------------


# Rule files are a few kilobytes: nothing larger is ever read from the package.
MAX_SOURCE_BYTES = 1024 * 1024
UNTRUSTED_TREE = (
    "The package tree is not trustworthy as it is. Get a clean copy ('git clone' "
    "from the original repository) and run it from there. Nothing was changed."
)


def untrusted_source(rel, why):
    return InstallerError("%s in the repository %s. %s" % (rel, why, UNTRUSTED_TREE), EXIT_USAGE)


def is_inside(root, path):
    root, path = os.path.normcase(root), os.path.normcase(path)
    try:
        return os.path.commonpath([root, path]) == root
    except ValueError:  # different drives
        return False


def read_source(repo, rel):
    """Return the bytes of the package file ``rel`` (relative to the repository).

    What is read here is copied into the config directory, where Claude Code
    loads it into every session. A tree in which a rule file is a link to a
    private file would have that file copied there, so nothing is read through
    a link: the file must be a regular file, every directory between the
    repository and the file must be a real directory, and the file's real path
    must be inside the repository's real root. A hard link is a link too: a
    file with a second name has its content shared with a file that may sit
    outside the repository, and nothing in its own path shows it, so a file
    with more than one name is refused. The size is capped as well.
    """
    parts = rel.split("/")
    path = repo
    for part in parts[:-1]:
        path = os.path.join(path, part)
        if is_link(path):
            raise untrusted_source(rel, "is behind a link (%s is not a real directory)" % path)
    path = os.path.join(path, parts[-1])
    if is_link(path):
        raise untrusted_source(rel, "is a link, not a regular file")
    try:
        found = os.lstat(path)
        if not stat.S_ISREG(found.st_mode):
            raise untrusted_source(rel, "is not a regular file")
        if found.st_nlink > 1:
            raise untrusted_source(
                rel, "is a hard link (the file has %d names), not a file of its own" % found.st_nlink
            )
        if not is_inside(os.path.realpath(repo), os.path.realpath(path)):
            raise untrusted_source(rel, "resolves to a place outside the repository")
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(path, flags), "rb") as handle:
            data = handle.read(MAX_SOURCE_BYTES + 1)
    except OSError as exc:
        raise InstallerError(
            "cannot read %s in the repository (%s). Get a complete copy of the "
            "package again and run it from there. Nothing was changed." % (rel, exc),
            EXIT_USAGE,
        )
    if len(data) > MAX_SOURCE_BYTES:
        raise untrusted_source(
            rel, "is larger than %d bytes, which no file of this package is" % MAX_SOURCE_BYTES
        )
    return data


def read_repo_version(repo):
    try:
        version = read_source(repo, VERSION_FILE).decode("utf-8").strip()
    except ValueError as exc:  # bytes that are not UTF-8
        raise InstallerError(
            "cannot read %s in the repository (%s). Get a complete copy of the "
            "package again and run it from there. Nothing was changed." % (VERSION_FILE, exc),
            EXIT_USAGE,
        )
    if not VERSION_FORMAT.match(version):
        raise InstallerError(
            "%s in the repository holds %r, which is not a version made of numbers "
            "and dots (such as 1.2.3). Get a complete copy of the package again and "
            "run it from there. Nothing was changed." % (VERSION_FILE, version[:40]),
            EXIT_USAGE,
        )
    return version


def read_payload(repo, with_personal):
    """Return ``[(target rel, source rel, bytes, seed_only)]`` for this run."""
    wanted = [(src, dst, False) for src, dst in CORE_RULES]
    if with_personal:
        wanted.append((PERSONAL_RULE[0], PERSONAL_RULE[1], True))
    return [(dst, src, read_source(repo, src), seed_only) for src, dst, seed_only in wanted]


# --------------------------------------------------------------------------
# Manifest
# --------------------------------------------------------------------------


def manifest_path(cfg):
    return os.path.join(cfg, MANIFEST_NAME)


BOOLEAN_KEYS = ("created_config_dir", "created_rules_dir")


def new_manifest(version):
    return {
        "schema": MANIFEST_SCHEMA,
        "package": PACKAGE,
        "version": version,
        "files": [],
        "created_config_dir": False,
        "created_rules_dir": False,
    }


MANIFEST_KEYS = frozenset(new_manifest(""))


def is_sha256(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def manifest_problem(data):
    """Return why a parsed manifest cannot be trusted, or None if it can.

    Types are checked strictly because the manifest decides what may be
    deleted: a path outside the known rule files, or a truthy string where a
    boolean belongs, must stop the run before anything is touched.
    """
    unknown = sorted(str(key) for key in data if key not in MANIFEST_KEYS)
    if unknown:
        return "it has keys this installer never writes: %s" % ", ".join(unknown)
    if data.get("package") != PACKAGE:
        return "its 'package' is %r instead of %r" % (data.get("package"), PACKAGE)
    seen = set()
    for entry in data["files"]:
        if not isinstance(entry, dict):
            return "a file entry is not an object"
        rel = entry.get("path")
        if not isinstance(rel, str) or rel not in EVER_WRITTEN_TARGETS:
            return "it lists %r, which is not a file this installer writes" % (rel,)
        if rel in seen:
            return "it lists %s twice" % rel
        seen.add(rel)
        if not is_sha256(entry.get("sha256")):
            return "the sha256 of %s is not a SHA-256 hex digest" % rel
        if "replaces" in entry and not is_sha256(entry["replaces"]):
            return "the 'replaces' marker of %s is not a SHA-256 hex digest" % rel
        if "pending" in entry and entry["pending"] is not True:
            return "the 'pending' marker of %s is not true" % rel
    for key in BOOLEAN_KEYS:
        if key in data and not isinstance(data[key], bool):
            return "'%s' is %r instead of true or false" % (key, data[key])
    version = data.get("version")
    if not isinstance(version, str) or not VERSION_FORMAT.match(version):
        return "'version' is %r instead of a version made of numbers and dots" % (version,)
    return None


def load_manifest(cfg):
    """Return the manifest dict, or None when nothing is installed."""
    path = manifest_path(cfg)
    if not os.path.lexists(path):
        return None
    if is_link(path):
        # Saving would replace the link with a regular file and leave the
        # file it points to stale.
        raise InstallerError(
            "the manifest %s is a link, not the regular file this installer writes. "
            "Put the real file back in its place and run again. Nothing was changed." % path,
            EXIT_USAGE,
        )
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict) or not isinstance(data.get("files"), list):
            raise ValueError("unexpected structure")
    except (OSError, ValueError) as exc:
        raise InstallerError(
            "the manifest %s is unreadable (%s); refusing to guess what is ours. "
            "Nothing was changed. %s" % (path, exc, MANIFEST_WAY_OUT),
            EXIT_USAGE,
        )
    schema = data.get("schema")
    if isinstance(schema, bool) or schema != MANIFEST_SCHEMA:
        raise InstallerError(
            "the manifest %s was written by a different version of this installer "
            "(schema %r; this version reads schema %d). Nothing was changed. Use that "
            "version to update or uninstall. If you do not have it: %s"
            % (path, schema, MANIFEST_SCHEMA, MANIFEST_WAY_OUT[len("To get out: "):]),
            EXIT_USAGE,
        )
    problem = manifest_problem(data)
    if problem:
        raise InstallerError(
            "the manifest %s is not what this installer writes (%s); refusing to "
            "guess what is ours. Nothing was changed. %s" % (path, problem, MANIFEST_WAY_OUT),
            EXIT_USAGE,
        )
    base = new_manifest(data["version"])
    base.update(data)
    return base


def save_manifest(cfg, manifest):
    manifest["files"].sort(key=lambda entry: entry["path"])
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    atomic_write(manifest_path(cfg), text.encode("utf-8"))


def file_entry(manifest, rel):
    if manifest is None:
        return None
    for entry in manifest["files"]:
        if entry["path"] == rel:
            return entry
    return None


def accepted_hashes(entry):
    """Hashes that prove a file on disk is ours and unchanged.

    ``replaces`` exists only while an update of that file is in flight: the
    manifest is written before the file, so an interrupted run can be resumed.
    ``pending`` exists only while the first write of that file is in flight.
    """
    hashes = {entry["sha256"]}
    if entry.get("replaces"):
        hashes.add(entry["replaces"])
    return hashes


# --------------------------------------------------------------------------
# Classification of rule files
# --------------------------------------------------------------------------

NEW = "new"
UNCHANGED = "unchanged"
UPDATE = "would update"
KEPT = "kept"
FORGOTTEN = "forgotten"
CONFLICT = "CONFLICT"
FORGOTTEN_DETAIL = "personal file deleted by you; not restored, only dropped from the manifest"


def classify(cfg, manifest, rel, data, seed_only):
    """Return ``(state, detail)`` for one target file. Reads only."""
    path = target_path(cfg, rel)
    entry = file_entry(manifest, rel)
    if not os.path.lexists(path):
        if entry is None:
            return NEW, ""
        if entry.get("pending"):
            return NEW, "an interrupted install recorded it but never wrote it; will be written"
        if seed_only:
            return FORGOTTEN, FORGOTTEN_DETAIL
        return NEW, "recorded in the manifest but missing; will be restored"
    if os.path.islink(path) or not os.path.isfile(path):
        return CONFLICT, "exists and is not a regular file"
    if entry is None:
        return CONFLICT, "exists and was not installed by this installer"
    if seed_only:
        return KEPT, "personal file, copied once and never refreshed"
    current = sha256_file(path)
    if current not in accepted_hashes(entry):
        return CONFLICT, "installed by this installer but modified by hand since"
    if current == sha256_bytes(data):
        return UNCHANGED, ""
    return UPDATE, ""


def classify_all(cfg, manifest, payload):
    return [
        (rel, data, classify(cfg, manifest, rel, data, seed_only))
        for rel, _src, data, seed_only in payload
    ]


def print_file_states(cfg, states):
    for rel, _data, (state, detail) in states:
        line = "  %-13s %s" % (state, target_path(cfg, rel))
        if detail:
            line += "  (%s)" % detail
        say(line)


CONFLICT_WAY_OUT = (
    "To get out: move those files away or remove them (keep a copy of anything "
    "you wrote in them), then run the same command again."
)


def conflicts_of(states):
    return [(rel, detail) for rel, _data, (state, detail) in states if state == CONFLICT]


def report_conflicts(cfg, conflicts):
    warn("CONFLICT: refusing to touch files that are not provably ours:")
    for rel, detail in conflicts:
        warn("  %s: %s" % (target_path(cfg, rel), detail))
    warn("Nothing was changed. %s" % CONFLICT_WAY_OUT)


# --------------------------------------------------------------------------
# install / update
# --------------------------------------------------------------------------


def write_rule_files(cfg, manifest, states):
    """Write new and changed files. The manifest is saved before each file so
    that an interruption never leaves a file on disk that it does not record."""
    for rel, data, (state, _detail) in states:
        if state not in (NEW, UPDATE):
            continue
        path = target_path(cfg, rel)
        new_hash = sha256_bytes(data)
        entry = file_entry(manifest, rel)
        fresh = entry is None
        if fresh:
            entry = {"path": rel, "sha256": new_hash, "pending": True}
            manifest["files"].append(entry)
        elif state == UPDATE:
            entry["replaces"] = sha256_file(path)
            entry["sha256"] = new_hash
        else:
            entry["sha256"] = new_hash
        save_manifest(cfg, manifest)
        try:
            atomic_write(path, data)
        except OSError:
            # The write failed: make the manifest describe the disk again
            # (a pending entry whose file never appeared is dropped).
            settle_markers(cfg, manifest)
            try:
                save_manifest(cfg, manifest)
            except OSError:
                pass  # the next run settles the marker instead
            raise
        entry.pop("pending", None)
        entry.pop("replaces", None)
        save_manifest(cfg, manifest)
        say("  %s %s" % ("installed" if state == NEW else "updated  ", path))


def settle_markers(cfg, manifest):
    """Resolve the markers of writes that did not finish.

    An interrupted update records the new hash and, in ``replaces``, the old
    one. If the disk still holds the old content the recorded hash goes back
    to it, so that the manifest always states what is really on disk.

    An interrupted first write is marked ``pending``. If the file never
    reached the disk the entry is dropped: nothing there is ours, and it was
    not deleted by its owner either, so the run that asks for it writes it.
    """
    for entry in list(manifest["files"]):
        if entry.pop("pending", None) and not os.path.lexists(target_path(cfg, entry["path"])):
            manifest["files"].remove(entry)
            continue
        old = entry.pop("replaces", None)
        if old is None:
            continue
        path = target_path(cfg, entry["path"])
        if not os.path.islink(path) and os.path.isfile(path) and sha256_file(path) == old:
            entry["sha256"] = old


def forget_deleted_personal(cfg, manifest):
    """The personal file is copied once: if its owner deleted it, stop
    recording it instead of bringing it back."""
    entry = file_entry(manifest, PERSONAL_RULE[1])
    if entry is not None and not os.path.lexists(target_path(cfg, entry["path"])):
        manifest["files"].remove(entry)
        say("  forgotten %s (deleted by you; not restored)" % target_path(cfg, entry["path"]))


# 'uninstall' is not bound by this: it removes rigor's own files through such
# a link, so that what was installed can always be taken away.
RULES_LINK_REFUSAL = (
    "the rules directory %s is a link (a symlink, a junction or another reparse "
    "point), and this installer does not write through a linked rules directory: "
    "the rule files would land wherever the link points, outside the config "
    "directory. Replace the link by a real directory (remove the link, create the "
    "directory in its place and move your files into it), then run again. "
    "'uninstall' still removes rigor's own files through the link."
)


def stop_reasons(args, cfg, manifest, version, updating):
    """Why this install/update request must stop before changing anything, as
    ``[(exit code, reason)]``. Every reason says how to get out. Reads only:
    'plan' prints the list and 'install'/'update' stop at its first entry."""
    reasons = []
    if updating and manifest is None:
        reasons.append(
            (
                EXIT_USAGE,
                "there is no manifest at %s: nothing is installed, so there is nothing to "
                "update. Run 'install' first." % manifest_path(cfg),
            )
        )
    if manifest is not None and is_newer(manifest["version"], version) and not args.allow_downgrade:
        reasons.append(
            (
                EXIT_USAGE,
                "the installed version %s is newer than the repository's %s; refusing to "
                "downgrade. Run it from the newer copy, or pass --allow-downgrade."
                % (manifest["version"], version),
            )
        )
    parent = os.path.dirname(cfg)
    rules = target_path(cfg, RULES_DIR)
    if os.path.lexists(cfg) and not os.path.isdir(cfg):
        reasons.append(
            (
                EXIT_CONFLICT,
                "the config directory %s exists and is not a directory. Move or rename it, "
                "or point CLAUDE_CONFIG_DIR at the right directory, then run again." % cfg,
            )
        )
    elif not os.path.isdir(cfg) and not os.path.isdir(parent):
        # Creating the parents too would leave directories behind that no
        # manifest records and 'uninstall' could not remove.
        reasons.append(
            (
                EXIT_USAGE,
                "the config directory %s does not exist and neither does its parent %s; "
                "only the config directory itself is created. Create the parent directory, "
                "or point CLAUDE_CONFIG_DIR at the right place, then run again." % (cfg, parent),
            )
        )
    elif is_link(rules):
        # Writing through the link would put the rule files wherever it
        # points, outside the config directory, and the plugin's version
        # check does not follow such a link either. Exit 2: there is no
        # option that lifts this.
        reasons.append((EXIT_USAGE, RULES_LINK_REFUSAL % rules))
    elif os.path.lexists(rules) and not os.path.isdir(rules):
        reasons.append(
            (
                EXIT_CONFLICT,
                "%s exists and is not a directory. Move or rename it, then run again." % rules,
            )
        )
    return reasons


def create_config_dir(cfg, manifest):
    """Create the config directory together with a manifest that says so.

    The directory is built under a temp name next to its final place and
    renamed in, so a config directory created by this installer never exists
    without the manifest that records it; a run killed half-way leaves only
    the staging directory, which the next run removes.
    """
    staging = os.path.join(os.path.dirname(cfg), TEMP_PREFIX + os.urandom(8).hex())
    os.mkdir(staging)
    try:
        manifest["created_config_dir"] = True
        save_manifest(staging, manifest)
        os.rename(staging, cfg)
    except BaseException:
        manifest["created_config_dir"] = False
        try:
            os.unlink(manifest_path(staging))
        except OSError:
            pass
        remove_dir_if_empty(staging)
        raise


def do_install(args, updating):
    repo = repo_dir()
    cfg = config_dir()
    version = read_repo_version(repo)
    manifest = load_manifest(cfg)
    for code, reason in stop_reasons(args, cfg, manifest, version, updating):
        raise InstallerError("%s Nothing was changed." % reason, code)
    payload = read_payload(repo, args.with_personal)
    rules = target_path(cfg, RULES_DIR)
    states = classify_all(cfg, manifest, payload)
    conflicts = conflicts_of(states)
    if conflicts:
        report_conflicts(cfg, conflicts)
        return EXIT_CONFLICT

    say("%s %s %s into %s" % ("Updating" if updating else "Installing", PACKAGE, version, cfg))
    remove_stale_leftovers(cfg)
    created_rules = not os.path.isdir(rules)
    if manifest is None:
        manifest = new_manifest(version)
    manifest["created_rules_dir"] = manifest["created_rules_dir"] or created_rules
    settle_markers(cfg, manifest)  # left by an interrupted earlier run
    if os.path.isdir(cfg):
        save_manifest(cfg, manifest)
    else:
        create_config_dir(cfg, manifest)
    os.makedirs(rules, exist_ok=True)

    say("Rule files:")
    write_rule_files(cfg, manifest, states)
    forget_deleted_personal(cfg, manifest)
    for rel, _data, (state, _detail) in states:
        if state in (UNCHANGED, KEPT):
            say("  %-9s %s" % (state, target_path(cfg, rel)))
    manifest["version"] = version
    save_manifest(cfg, manifest)
    say("Done. Manifest: %s" % manifest_path(cfg))
    print_plugin_commands("update" if updating else "install")
    print_user_claude_md_notice(cfg)
    return EXIT_OK


# --------------------------------------------------------------------------
# The plugin: commands for the person, never run by this installer
# --------------------------------------------------------------------------


def shell_path(path):
    """``path`` as one word to paste into a shell: forward slashes (Git Bash
    eats an unquoted backslash) inside double quotes, which Git Bash,
    PowerShell, cmd and the POSIX shells all accept. Returns the word and the
    characters in it that are still special inside double quotes."""
    if os.altsep:
        path = path.replace(os.sep, os.altsep)
    special = sorted(set(path) & set('"$`!\\'))
    return '"%s"' % path, special


def print_plugin_commands(action):
    """Print the Claude Code commands that go with ``action``. They are text
    for the person to run: this installer executes no program."""
    word, special = shell_path(repo_dir())
    say("Next step, for YOU to run (this installer never runs 'claude'):")
    if action == "uninstall":
        say("  claude plugin uninstall %s --scope user" % PLUGIN_ID)
        say("  claude plugin marketplace remove %s" % MARKETPLACE_NAME)
        say(
            "WARNING: the first command deletes the plugin's data folder, the guard's "
            "log included when it is kept there, unless you add --keep-data: copy "
            "command_guard.jsonl first if you want to keep it."
        )
        say(
            "WARNING: removing the marketplace also uninstalls every plugin installed "
            "from it: since 0.3.0 its catalog holds only rigor, so the only other plugin "
            "it can still take is one of earlier versions, now retired. By the command's "
            "own message it also deletes their saved data where it can."
        )
        return
    if action == "update":
        say("  claude plugin marketplace update %s" % MARKETPLACE_NAME)
        say("  claude plugin update %s --scope user" % PLUGIN_ID)
        say("These two read the marketplace from where it was added: GitHub, or a folder. "
            "If it was added from a folder other than this one, see docs/INSTALLER.md, "
            "'Status, update and uninstall', before you run them.")
        say("If you never installed the plugin, run these two instead:")
    say("  claude plugin marketplace add seetrex-ai/rigor")
    say("  claude plugin install %s --scope user" % PLUGIN_ID)
    say("If this machine cannot reach GitHub, run this in place of the first command:")
    say("  claude plugin marketplace add %s" % word)
    if special:
        say(
            "NOTE: that path contains %s, special inside double quotes in some shells: "
            "quote the path the way your shell needs before you run that command."
            % " ".join(special)
        )
    say("Use one form or the other, not both: the folder form ties the marketplace to "
        "this folder, which must then stay where it is.")
    say("Then restart Claude Code (or run /reload-plugins) so that it loads the plugin.")


# --------------------------------------------------------------------------
# The person's own CLAUDE.md: never opened, read or changed
# --------------------------------------------------------------------------


def print_user_claude_md_notice(cfg):
    """Say that a user-level CLAUDE.md exists, when one does. Its existence
    is the only thing ever asked about it: this installer never opens, reads,
    follows or changes that file."""
    if os.path.lexists(os.path.join(cfg, "CLAUDE.md")):
        say(
            "NOTE: there is a user-level CLAUDE.md in %s. Claude Code loads it together "
            "with the rigor rules. This installer has not read or changed it. See the "
            'README section "Your CLAUDE.md".' % cfg
        )


# --------------------------------------------------------------------------
# uninstall
# --------------------------------------------------------------------------


def remove_dir_if_empty(path):
    """Remove an empty directory. A link or junction is never removed: it is
    not the directory this installer created, even if its target is empty."""
    if is_link(path):
        return False
    try:
        os.rmdir(path)
        return True
    except OSError:
        return False


def do_uninstall(args):
    cfg = config_dir()
    manifest = load_manifest(cfg)
    if manifest is None:
        say("No manifest at %s: nothing to uninstall." % manifest_path(cfg))
        remove_stale_leftovers(cfg)
        print_plugin_commands("uninstall")
        return EXIT_OK
    say("Uninstalling %s %s from %s" % (PACKAGE, manifest["version"], cfg))
    remove_stale_leftovers(cfg)

    say("Rule files:")
    kept = []
    replaced = []
    for entry in list(manifest["files"]):
        path = target_path(cfg, entry["path"])
        if not os.path.lexists(path):
            say("  already gone %s" % path)
        elif os.path.islink(path) or not os.path.isfile(path):
            replaced.append(path)
            say("  KEPT (not a regular file any more) %s" % path)
        elif sha256_file(path) in accepted_hashes(entry):
            os.unlink(path)
            say("  removed %s" % path)
        else:
            kept.append(path)
            say("  KEPT (modified by hand, not deleted) %s" % path)
        manifest["files"].remove(entry)
        save_manifest(cfg, manifest)

    rules = target_path(cfg, RULES_DIR)
    if manifest["created_rules_dir"] and os.path.isdir(rules):
        if is_link(rules):
            say("  left %s in place (it is a link now, not the directory this installer created)" % rules)
        elif remove_dir_if_empty(rules):
            say("  removed %s (created by this installer, now empty)" % rules)
        else:
            say("  left %s in place (not empty)" % rules)

    os.unlink(manifest_path(cfg))
    say("  removed %s" % manifest_path(cfg))
    if manifest["created_config_dir"] and remove_dir_if_empty(cfg):
        say("  removed %s (created by this installer, now empty)" % cfg)

    if kept:
        say("These files were modified after installation and are now yours to keep or delete:")
        for path in kept:
            say("  %s" % path)
    if replaced:
        say("These paths no longer hold the regular file that was installed and were left alone:")
        for path in replaced:
            say("  %s" % path)
    say("Done.")
    print_plugin_commands("uninstall")
    return EXIT_OK


# --------------------------------------------------------------------------
# plan / status
# --------------------------------------------------------------------------


def plan_install(args, updating):
    repo = repo_dir()
    cfg = config_dir()
    version = read_repo_version(repo)
    manifest = load_manifest(cfg)
    payload = read_payload(repo, args.with_personal)
    action = "update" if updating else "install"
    say("Plan for '%s' of %s %s (nothing is written by 'plan')" % (action, PACKAGE, version))
    say("  repository:       %s" % repo)
    say("  config directory: %s%s" % (cfg, "" if os.path.isdir(cfg) else "  (would be created)"))
    if manifest is None:
        say("  installed now:    nothing")
    else:
        say("  installed now:    version %s" % manifest["version"])
    reasons = stop_reasons(args, cfg, manifest, version, updating)
    for _code, reason in reasons:
        say("'%s' would stop before changing anything: %s" % (action, reason))
    print_stale_leftovers(cfg)
    rules = target_path(cfg, RULES_DIR)
    say("Rule files:")
    if not os.path.lexists(rules):
        say("  new directory %s" % rules)
    states = classify_all(cfg, manifest, payload)
    print_file_states(cfg, states)
    personal = file_entry(manifest, PERSONAL_RULE[1])
    if not args.with_personal and personal is not None and not personal.get("pending"):
        path = target_path(cfg, personal["path"])
        if not os.path.lexists(path):
            # 'install' and 'update' forget it whether or not it was asked for.
            say("  %-13s %s  (%s)" % (FORGOTTEN, path, FORGOTTEN_DETAIL))
    say("Manifest:")
    say("  %s %s" % ("update" if manifest is not None else "new   ", manifest_path(cfg)))
    print_plugin_commands(action)
    if reasons:
        return reasons[0][0]
    if conflicts_of(states):
        say(
            "Result: '%s' would stop before changing anything because of the CONFLICT "
            "above. %s" % (action, CONFLICT_WAY_OUT)
        )
        return EXIT_CONFLICT
    say("Result: no conflicts. Run 'python install.py %s' with the same options to apply." % action)
    return EXIT_OK


def plan_uninstall(args):
    cfg = config_dir()
    manifest = load_manifest(cfg)
    say("Plan for 'uninstall' of %s (nothing is written by 'plan')" % PACKAGE)
    say("  config directory: %s" % cfg)
    if manifest is None:
        files, staging = stale_leftovers(cfg)
        if files or staging:
            # 'uninstall' removes them even when nothing is installed.
            say("No manifest: nothing is installed.")
            print_stale_leftovers(cfg)
        else:
            say("No manifest: nothing is installed, nothing to do.")
        print_plugin_commands("uninstall")
        return EXIT_OK
    stale = set(os.path.basename(path) for path in print_stale_leftovers(cfg))
    say("Rule files:")
    removed = set(stale)
    for entry in manifest["files"]:
        path = target_path(cfg, entry["path"])
        state = owned_state(path, entry)
        if state == "unmodified":
            removed.add(os.path.basename(path))
        say("  %-24s %s" % (UNINSTALL_VERBS[state], path))
    rules = target_path(cfg, RULES_DIR)
    rules_removed = False
    if manifest["created_rules_dir"] and os.path.isdir(rules):
        if is_link(rules):
            say("  %-24s %s  (it is a link now)" % ("leave", rules))
        elif set(os.listdir(rules)) <= removed:
            rules_removed = True
            say("  %-24s %s  (created by this installer, would be empty)" % ("remove", rules))
        else:
            say("  %-24s %s  (not empty)" % ("leave", rules))
    say("Manifest:")
    say("  remove %s" % manifest_path(cfg))
    if manifest["created_config_dir"]:
        left = set(os.listdir(cfg)) - {MANIFEST_NAME} - stale - ({RULES_DIR} if rules_removed else set())
        if is_link(cfg):
            say("  leave  %s  (it is a link now)" % cfg)
        elif left:
            say("  leave  %s  (not empty)" % cfg)
        else:
            say("  remove %s  (created by this installer, would be empty)" % cfg)
    print_plugin_commands("uninstall")
    return EXIT_OK


UNINSTALL_VERBS = {
    "unmodified": "remove",
    "missing": "already gone",
    "modified": "KEEP (modified by hand)",
    "replaced": "KEEP (not a regular file)",
}


def owned_state(path, entry):
    if not os.path.lexists(path):
        return "missing"
    if os.path.islink(path) or not os.path.isfile(path):
        return "replaced"
    return "unmodified" if sha256_file(path) in accepted_hashes(entry) else "modified"


def do_plan(args):
    if args.action == "uninstall":
        return plan_uninstall(args)
    code = plan_install(args, updating=(args.action == "update"))
    print_user_claude_md_notice(config_dir())
    return code


def do_status(args):
    cfg = config_dir()
    say("%s status" % PACKAGE)
    say("  config directory:   %s" % cfg)
    available = read_repo_version(repo_dir())
    say("  repository version: %s" % available)
    manifest = load_manifest(cfg)
    if manifest is None:
        say("  installed:          no (no manifest at %s)" % manifest_path(cfg))
    else:
        installed = manifest["version"]
        note = ""
        if is_newer(installed, available):
            note = "  (newer than the repository: 'update' from this copy would be a downgrade)"
        elif installed != available:
            note = "  (differs from the repository: run 'update')"
        say("  installed version:  %s%s" % (installed, note))
        say("Rule files:")
        if not manifest["files"]:
            say("  none")
        for entry in manifest["files"]:
            path = target_path(cfg, entry["path"])
            state = owned_state(path, entry)
            label = {"modified": "MODIFIED by hand", "missing": "MISSING", "replaced": "NOT A REGULAR FILE"}.get(state, state)
            if state == "missing" and entry.get("pending"):
                label = "PENDING"
            say("  %-16s %s" % (label, path))
    rules = target_path(cfg, RULES_DIR)
    if is_link(rules):
        say(
            "NOTE: %s is a link: 'install' and 'update' do not write through a linked "
            "rules directory (replace the link by a real directory); 'uninstall' does." % rules
        )
    say("The plugin is not handled by this installer; to see it, run: claude plugin list")
    print_user_claude_md_notice(cfg)
    return EXIT_OK


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------


def common_options(suppress_defaults):
    """Options accepted both before and after the subcommand.

    The subcommand copies use SUPPRESS defaults so that they do not overwrite
    a value given before the subcommand.
    """

    def default(value):
        return argparse.SUPPRESS if suppress_defaults else value

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--with-personal",
        action="store_true",
        default=default(False),
        help="also seed rules/rigor-personal.md from the example (copied once, never refreshed)",
    )
    common.add_argument(
        "--allow-downgrade",
        action="store_true",
        default=default(False),
        help="let install/update replace an installed version that is newer than this repository's",
    )
    return common


def build_parser():
    common = common_options(suppress_defaults=True)
    parser = argparse.ArgumentParser(
        prog="install.py",
        parents=[common_options(suppress_defaults=False)],
        description="Install, update or remove the rigor rule files. The plugin is "
        "installed by you with Claude Code's own commands, which this installer prints "
        "and never runs. With no subcommand it runs 'plan', which writes nothing. "
        "There are no prompts: read the plan, then run 'install'.",
    )
    sub = parser.add_subparsers(dest="command", metavar="{plan,install,update,uninstall,status}")
    plan = sub.add_parser("plan", parents=[common], help="show what would be done; write nothing (default)")
    plan.add_argument(
        "action",
        nargs="?",
        choices=("install", "update", "uninstall"),
        default="install",
        help="which action to preview (default: install)",
    )
    sub.add_parser("install", parents=[common], help="install the rule files")
    sub.add_parser("update", parents=[common], help="refresh an existing installation")
    sub.add_parser("uninstall", parents=[common], help="remove what this installer installed")
    sub.add_parser("status", parents=[common], help="show what is installed and whether it was modified")
    return parser


def main(argv=None):
    make_output_robust()
    args = build_parser().parse_args(argv)
    if args.command is None:
        args.command = "plan"
        args.action = "install"
    try:
        if args.command == "plan":
            return do_plan(args)
        if args.command == "install":
            return do_install(args, updating=False)
        if args.command == "update":
            return do_install(args, updating=True)
        if args.command == "uninstall":
            return do_uninstall(args)
        return do_status(args)
    except InstallerError as exc:
        warn("ERROR: %s" % exc)
        return exc.code
    except OSError as exc:
        warn("ERROR: %s" % exc)
        return EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
