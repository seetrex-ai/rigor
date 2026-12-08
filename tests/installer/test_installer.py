"""Tests for install.py.

Every test builds a fake repository and a fake config directory in a temp
directory, copies the real install.py into the fake repository (the installer
locates the repository as its own directory) and runs it as a subprocess with
CLAUDE_CONFIG_DIR, HOME and USERPROFILE pointing into the temp directory and a
fake ``claude`` executable as the only thing on PATH. The fake records every
call, and no test may end with a call recorded: the installer runs no program.

Run from the repository root:
    python -m unittest discover -s tests/installer
"""

import ast
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
INSTALLER = os.path.join(os.path.dirname(os.path.dirname(HERE)), "install.py")

# A stand-in for the Claude Code CLI that only records that it was called. The
# installer must never run it: every test ends by checking that the log is
# still empty.
FAKE_CLAUDE = r'''
import json, os, sys

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "calls.log"), "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\n")
'''

# Loads install.py as a module, runs a patch against it (failure injection)
# and then its main(); used as ``python -c DRIVER install.py PATCH args...``
# so that the patched run is still a subprocess with the isolated environment.
DRIVER = r'''
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("install_under_test", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
exec(sys.argv[2], {"mod": mod, "os": os, "sys": sys})
sys.exit(mod.main(sys.argv[3:]))
'''

# The process dies right before / right after one rule file is written.
KILL_BEFORE_WRITE = '''
real = mod.atomic_write
def interrupted(path, data):
    if path.endswith(TARGET):
        os._exit(9)
    real(path, data)
mod.atomic_write = interrupted
'''
KILL_AFTER_WRITE = '''
real = mod.atomic_write
def interrupted(path, data):
    real(path, data)
    if path.endswith(TARGET):
        os._exit(9)
mod.atomic_write = interrupted
'''
# The final rename of one rule file fails; everything before it is real.
FAIL_RENAME = '''
real = os.replace
def failing(src, dst):
    if dst.endswith(TARGET):
        raise OSError("injected rename failure")
    return real(src, dst)
os.replace = failing
'''
# The process dies at the final rename of one file: its temp file stays.
KILL_AT_RENAME = '''
real = os.replace
def interrupted(src, dst):
    if dst.endswith(TARGET):
        os._exit(9)
    return real(src, dst)
os.replace = interrupted
'''
# The process dies at the first save of the manifest / at the rename that
# puts a newly created config directory in place.
KILL_AT_FIRST_MANIFEST_SAVE = '''
def interrupted(cfg, manifest):
    os._exit(9)
mod.save_manifest = interrupted
'''
KILL_AT_CONFIG_DIR_RENAME = '''
def interrupted(src, dst):
    os._exit(9)
os.rename = interrupted
'''
# The rename of one rule file fails after somebody swapped the target for a
# symlink to LINK_TO.
SWAP_FOR_LINK_THEN_FAIL = '''
def failing(src, dst):
    if dst.endswith(TARGET):
        os.unlink(dst)
        os.symlink(LINK_TO, dst)
        raise OSError("injected rename failure")
    return real(src, dst)
real = os.replace
os.replace = failing
'''


def patch_for(code, target):
    return "TARGET = %r\n%s" % (target, code)


TEMP_NAME = ".rigor-tmp-0123456789abcdef"

CORE_V1 = b"# core rules v1\n"
AGENTS_V1 = b"# agent rules v1\n"
PERSONAL_EXAMPLE = b"# personal example\n"


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_bytes(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def snapshot(root, with_mtime=False):
    """Map every entry under ``root`` to its kind and content hash."""
    if not os.path.lexists(root):
        return None
    result = {}
    for current, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(current, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if os.path.isdir(path):
                entry = ["dir"]
            else:
                entry = ["file", sha256(read_bytes(path))]
            if with_mtime:
                entry.append(os.stat(path).st_mtime_ns)
            result[rel] = tuple(entry)
    if with_mtime:
        result["."] = ("dir", os.stat(root).st_mtime_ns)
    return result


class InstallerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="rigor-installer-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = os.path.join(self.tmp, "repo")
        self.cfg = os.path.join(self.tmp, "config")
        self.home = os.path.join(self.tmp, "home")
        self.bin = os.path.join(self.tmp, "bin")
        for path in (self.repo, self.cfg, self.home, self.bin):
            os.makedirs(path)
        shutil.copyfile(INSTALLER, os.path.join(self.repo, "install.py"))
        self.set_repo("0.1.0", CORE_V1, AGENTS_V1)
        write_bytes(
            os.path.join(self.repo, "rules", "optional", "rigor-personal.example.md"),
            PERSONAL_EXAMPLE,
        )
        self.make_fake_claude()

    def tearDown(self):
        self.assertEqual(self.calls(), [], "the installer ran the 'claude' executable")

    # -- fixtures ----------------------------------------------------------

    def set_repo(self, version, core, agents):
        write_bytes(os.path.join(self.repo, "rules", "VERSION"), (version + "\n").encode())
        write_bytes(os.path.join(self.repo, "rules", "rigor-core.md"), core)
        write_bytes(os.path.join(self.repo, "rules", "rigor-agents.md"), agents)

    def make_fake_claude(self):
        script = os.path.join(self.bin, "fake_claude.py")
        with open(script, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(FAKE_CLAUDE)
        if os.name == "nt":
            with open(os.path.join(self.bin, "claude.cmd"), "w", newline="\r\n") as handle:
                handle.write('@echo off\n"%s" "%s" %%*\n' % (sys.executable, script))
        else:
            launcher = os.path.join(self.bin, "claude")
            with open(launcher, "w", newline="\n") as handle:
                handle.write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, script))
            os.chmod(launcher, os.stat(launcher).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    def calls(self):
        path = os.path.join(self.bin, "calls.log")
        if not os.path.exists(path):
            return []
        with open(path, "r", encoding="utf-8") as handle:
            return [" ".join(json.loads(line)) for line in handle if line.strip()]

    def run_installer(self, *args, config_env=True, patch=None, extra_env=None):
        env = dict(os.environ)
        env["PATH"] = self.bin
        env["HOME"] = self.home
        env["USERPROFILE"] = self.home
        env.pop("CLAUDE_CONFIG_DIR", None)
        if config_env:
            env["CLAUDE_CONFIG_DIR"] = self.cfg
        env.update(extra_env or {})
        script = os.path.join(self.repo, "install.py")
        command = [sys.executable, script]
        if patch is not None:
            command = [sys.executable, "-B", "-c", DRIVER, script, patch]
        return subprocess.run(
            command + list(args),
            cwd=self.tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )

    def ok(self, *args, **kwargs):
        result = self.run_installer(*args, **kwargs)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def cfg_path(self, *parts):
        return os.path.join(self.cfg, *parts)

    def manifest(self):
        with open(self.cfg_path("rigor-install.json"), "r", encoding="utf-8") as handle:
            return json.load(handle)

    def manifest_hashes(self):
        return {entry["path"]: entry["sha256"] for entry in self.manifest()["files"]}

    def assert_manifest_matches_disk(self):
        """Every file the manifest lists exists with the recorded hash."""
        for rel, digest in self.manifest_hashes().items():
            self.assertEqual(sha256(read_bytes(self.cfg_path(*rel.split("/")))), digest, rel)

    def edit_manifest(self, change):
        """Rewrite the manifest as a hand edit would; ``change`` gets the dict
        and may return a replacement document."""
        manifest = self.manifest()
        replacement = change(manifest)
        with open(self.cfg_path("rigor-install.json"), "w", encoding="utf-8") as handle:
            json.dump(manifest if replacement is None else replacement, handle)

    def entry(self, rel):
        return [entry for entry in self.manifest()["files"] if entry["path"] == rel][0]

    def symlink_or_skip(self, target, link, directory=False):
        try:
            os.symlink(target, link, target_is_directory=directory)
        except (OSError, NotImplementedError, AttributeError) as exc:
            self.skipTest("symlinks cannot be created here: %s" % exc)

    def junction(self, target, link):
        """A Windows directory junction: a link that needs no privilege."""
        made = subprocess.run(
            ["cmd", "/c", "mklink", "/J", link, target],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        self.assertEqual(made.returncode, 0, made.stdout)
        self.addCleanup(lambda: os.path.lexists(link) and os.rmdir(link))

    def temp_leftovers(self):
        """Installer temp names anywhere under the test's temp directory."""
        found = []
        for current, dirs, files in os.walk(self.tmp):
            found += [os.path.join(current, name) for name in dirs + files if name.startswith(".rigor-tmp-")]
        return found

    def assert_every_command_stops(self, before, label):
        """Every subcommand exits 2 and changes nothing."""
        results = []
        for args in (["install"], ["update"], ["uninstall"], ["status"], ["plan"], ["plan", "uninstall"]):
            result = self.run_installer(*args)
            self.assertEqual(result.returncode, 2, (label, args, result.stdout + result.stderr))
            self.assertNotIn("Traceback", result.stderr, (label, args))
            self.assertEqual(snapshot(self.cfg), before, (label, args))
            results.append(result)
        self.assertEqual(self.calls(), [], label)
        return results

    def seed_foreign_config(self):
        write_bytes(self.cfg_path("CLAUDE.md"), b"my own instructions\n")
        write_bytes(self.cfg_path("settings.json"), b'{"theme": "dark"}\n')
        write_bytes(self.cfg_path("rules", "someone-else.md"), b"not ours\r\n")
        write_bytes(self.cfg_path("agents", "deep", "x.md"), b"\x00\x01binary")


class IntentTests(InstallerTestCase):
    def test_intent_installer_never_overwrites_foreign_files(self):
        # Decision: a file is only ever written or deleted when the manifest
        # proves it is ours and unchanged.
        foreign = b"written by the user, same name by coincidence\n"
        self.seed_foreign_config()
        write_bytes(self.cfg_path("rules", "rigor-core.md"), foreign)
        before = snapshot(self.cfg)

        for command in ("install", "update"):
            result = self.run_installer(command)
            self.assertNotEqual(result.returncode, 0, command)
            self.assertEqual(snapshot(self.cfg), before, command)
        result = self.run_installer("install")
        self.assertIn("rigor-core.md", result.stderr)
        self.assertIn("CONFLICT", result.stderr)
        # Stopped before changing anything: the other rule file was not
        # written, no manifest exists and the CLI was never called.
        self.assertFalse(os.path.exists(self.cfg_path("rules", "rigor-agents.md")))
        self.assertFalse(os.path.exists(self.cfg_path("rigor-install.json")))
        self.assertEqual(self.calls(), [])

        # A foreign file that is byte-identical to ours is still foreign.
        write_bytes(self.cfg_path("rules", "rigor-core.md"), CORE_V1)
        self.assertNotEqual(self.run_installer("install").returncode, 0)
        self.assertFalse(os.path.exists(self.cfg_path("rigor-install.json")))

        # A foreign file appearing after installation is not deleted either.
        os.remove(self.cfg_path("rules", "rigor-core.md"))
        self.ok("install")
        write_bytes(self.cfg_path("rules", "rigor-core.md"), foreign)
        self.ok("uninstall")
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), foreign)

        # --with-personal never replaces an existing personal file.
        write_bytes(self.cfg_path("rules", "rigor-personal.md"), b"mine\n")
        os.remove(self.cfg_path("rules", "rigor-core.md"))
        self.assertNotEqual(self.run_installer("install", "--with-personal").returncode, 0)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-personal.md")), b"mine\n")
        self.assertFalse(os.path.exists(self.cfg_path("rules", "rigor-core.md")))

    def test_intent_uninstall_restores_previous_tree(self):
        # Decision: install followed by uninstall leaves no trace.
        self.seed_foreign_config()
        before = snapshot(self.cfg)
        self.assertIn("rules/someone-else.md", before)

        self.ok("install")
        self.assertNotEqual(snapshot(self.cfg), before)
        self.assertTrue(os.path.isfile(self.cfg_path("rules", "rigor-core.md")))
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), before)

        # Same with the personal file and an update in between.
        self.ok("install", "--with-personal")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        self.ok("update")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), before)

    def test_intent_uninstall_restores_tree_without_rules_dir(self):
        write_bytes(self.cfg_path("CLAUDE.md"), b"mine\n")
        before = snapshot(self.cfg)
        self.ok("install")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), before)
        self.assertFalse(os.path.exists(self.cfg_path("rules")))

        # A config directory that did not exist at all is removed again.
        shutil.rmtree(self.cfg)
        self.ok("install")
        self.assertTrue(os.path.isfile(self.cfg_path("rules", "rigor-agents.md")))
        self.ok("uninstall")
        self.assertFalse(os.path.exists(self.cfg))

    def test_intent_plan_writes_nothing(self):
        # Decision: plan is the confirmation step, so it must be free of
        # side effects, including calls to the CLI.
        self.seed_foreign_config()
        variants = (
            [],
            ["plan"],
            ["plan", "--with-personal"],
            ["plan", "update"],
            ["plan", "uninstall"],
        )

        def check(label):
            before = snapshot(self.cfg, with_mtime=True)
            repo_before = snapshot(self.repo, with_mtime=True)
            for args in variants:
                result = self.run_installer(*args)
                self.assertEqual(snapshot(self.cfg, with_mtime=True), before, (label, args, result.stderr))
            self.assertEqual(snapshot(self.repo, with_mtime=True), repo_before, label)
            self.assertEqual(self.calls(), [], label)

        check("fresh")
        # With a conflict present.
        write_bytes(self.cfg_path("rules", "rigor-core.md"), b"foreign\n")
        check("conflict")
        os.remove(self.cfg_path("rules", "rigor-core.md"))
        # With an installation present and a newer repository.
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        check("installed")
        # With no config directory at all.
        shutil.rmtree(self.cfg)
        self.ok("plan")
        self.assertFalse(os.path.exists(self.cfg))
        self.assertEqual(self.calls(), [])


    def test_intent_installer_never_runs_external_programs(self):
        # Decision: the installer manages only the rule files. The plugin is
        # installed by the person with Claude Code's own commands, so the
        # installer has no reason to start any program, 'claude' included.
        with open(INSTALLER, "r", encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        launcher = re.compile(r"(system|popen|startfile|exec[lv]p?e?|spawn[lv]p?e?|posix_spawnp?)\Z")
        offending = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                offending += [alias.name for alias in node.names if alias.name.split(".")[0] == "subprocess"]
            elif isinstance(node, ast.ImportFrom):
                if (node.module or "").split(".")[0] == "subprocess":
                    offending.append("from %s import ..." % node.module)
                offending += [
                    "from %s import %s" % (node.module, alias.name)
                    for alias in node.names
                    if node.module == "os" and launcher.match(alias.name)
                ]
            elif isinstance(node, ast.Attribute) and launcher.match(node.attr):
                offending.append("line %d: .%s" % (node.lineno, node.attr))
        self.assertEqual(offending, [], "install.py can start an external program")


class ScenarioTests(InstallerTestCase):
    def test_scenario_full_cycle_never_invokes_claude(self):
        # The fake 'claude' is first on PATH and records every call: prove
        # that it works, then that a whole cycle leaves its log empty.
        fake = shutil.which("claude", path=self.bin)
        self.assertIsNotNone(fake)
        subprocess.run([fake, "probe"], stdin=subprocess.DEVNULL, check=True)
        self.assertEqual(self.calls(), ["probe"])
        os.remove(os.path.join(self.bin, "calls.log"))

        self.seed_foreign_config()
        before = snapshot(self.cfg)
        # The path is printed with forward slashes, inside double quotes.
        repo = self.repo.replace(os.sep, os.altsep) if os.altsep else self.repo
        # The GitHub form first; the folder form as the alternative, with the line
        # that says to use only one of them.
        add = (
            "  claude plugin marketplace add seetrex-ai/rigor\n"
            "  claude plugin install rigor@rigor --scope user\n"
            "If this machine cannot reach GitHub, run this in place of the first command:\n"
            '  claude plugin marketplace add "%s"\n'
            "Use one form or the other, not both: the folder form ties the marketplace to "
            "this folder, which must then stay where it is.\n" % repo
        )

        plan = self.ok("plan")
        self.assertIn(add, plan.stdout)
        result = self.ok("install")
        self.assertIn("for YOU to run (this installer never runs 'claude')", result.stdout)
        self.assertIn(add, result.stdout)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-agents.md")), AGENTS_V1)
        self.assertFalse(os.path.exists(self.cfg_path("rules", "rigor-personal.md")))
        manifest = self.manifest()
        self.assertEqual(
            sorted(manifest),
            ["created_config_dir", "created_rules_dir", "files", "package", "schema", "version"],
        )
        self.assertEqual((manifest["package"], manifest["version"]), ("rigor", "0.1.0"))
        self.assertEqual(
            self.manifest_hashes(),
            {"rules/rigor-core.md": sha256(CORE_V1), "rules/rigor-agents.md": sha256(AGENTS_V1)},
        )

        core_v2 = b"# core rules v2\nwith a new line\n"
        self.set_repo("0.2.0", core_v2, AGENTS_V1)
        plan = self.ok("plan", "update")
        self.assertIn("would update", plan.stdout)
        self.assertIn("unchanged", plan.stdout)
        result = self.ok("update")
        for output in (plan.stdout, result.stdout):
            self.assertIn(
                "  claude plugin marketplace update rigor\n  claude plugin update rigor@rigor --scope user\n"
                "These two read the marketplace from where it was added: GitHub, or a folder. ",
                output,
            )
            # Nothing says any more that the marketplace was added from this folder.
            self.assertNotIn("These two work when this folder", output)
            self.assertIn("If you never installed the plugin, run these two instead:\n" + add, output)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), core_v2)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-agents.md")), AGENTS_V1)
        self.assertEqual(self.manifest()["version"], "0.2.0")
        self.assertEqual(self.manifest_hashes()["rules/rigor-core.md"], sha256(core_v2))
        self.assertNotIn("replaces", json.dumps(self.manifest()))

        status = self.ok("status")
        self.assertIn("0.2.0", status.stdout)
        self.assertNotIn("MODIFIED", status.stdout)

        plan = self.ok("plan", "uninstall")
        result = self.ok("uninstall")
        for output in (plan.stdout, result.stdout):
            self.assertIn(
                "  claude plugin uninstall rigor@rigor --scope user\n  claude plugin marketplace remove rigor\n",
                output,
            )
            self.assertIn("removing the marketplace also uninstalls every plugin installed from it", output)
        self.assertEqual(snapshot(self.cfg), before)
        self.assertEqual(self.calls(), [])
class BehaviourTests(InstallerTestCase):
    def test_hand_edited_owned_file_blocks_update_and_survives_uninstall(self):
        self.ok("install")
        edited = CORE_V1 + b"my local tweak\n"
        write_bytes(self.cfg_path("rules", "rigor-core.md"), edited)
        self.set_repo("0.2.0", b"# core v2\n", b"# agents v2\n")
        before = snapshot(self.cfg)

        status = self.ok("status")
        self.assertIn("MODIFIED", status.stdout)
        plan = self.run_installer("plan", "update")
        self.assertIn("CONFLICT", plan.stdout)
        for command in ("update", "install"):
            result = self.run_installer(command)
            self.assertEqual(result.returncode, 3, command)
            self.assertIn("rigor-core.md", result.stderr)
            # Stopped before changing anything, the unmodified file included.
            self.assertIn("move those files away or remove them", result.stderr, command)
            self.assertEqual(snapshot(self.cfg), before, command)
        self.assertIn("move those files away or remove them", plan.stdout)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.manifest()["version"], "0.1.0")

        result = self.ok("uninstall")
        self.assertIn("rigor-core.md", result.stdout)
        self.assertIn("modified", result.stdout.lower())
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), edited)
        self.assertFalse(os.path.exists(self.cfg_path("rules", "rigor-agents.md")))
        self.assertFalse(os.path.exists(self.cfg_path("rigor-install.json")))

    def test_default_subcommand_is_plan(self):
        default = self.ok()
        explicit = self.ok("plan")
        self.assertEqual(default.stdout, explicit.stdout)
        self.assertIn("Plan for 'install'", default.stdout)
        self.assertIn("nothing is written", default.stdout)
        for name in ("rigor-core.md", "rigor-agents.md"):
            self.assertRegex(default.stdout, r"(?m)^  new +\S.*%s$" % name)
        self.assertIn(
            "  claude plugin marketplace add seetrex-ai/rigor\n  claude plugin install rigor@rigor --scope user\n",
            default.stdout,
        )
        self.assertRegex(default.stdout, r'(?m)^  claude plugin marketplace add ".+"$')
        self.assertEqual(snapshot(self.cfg), {})
        self.assertEqual(self.calls(), [])

    def printed_plugin_commands(self, path):
        """What the installer prints for a repository at ``path`` on Windows,
        whatever system the test runs on."""
        patch = (
            "os.sep, os.altsep = chr(92), '/'\n"
            "mod.repo_dir = lambda: %r\n"
            "mod.print_plugin_commands('install')\n"
            "sys.exit(0)\n" % path
        )
        return self.ok(patch=patch).stdout

    def test_plugin_command_path_has_forward_slashes_in_double_quotes(self):
        # Git Bash eats unquoted backslashes: the command must survive a paste.
        out = self.printed_plugin_commands("C:\\Users\\x\\rigor")
        self.assertIn('  claude plugin marketplace add "C:/Users/x/rigor"\n', out)
        self.assertNotIn("\\", out)
        self.assertNotIn("NOTE", out)
        out = self.printed_plugin_commands("C:\\work\\team space\\my rigor")
        self.assertIn('  claude plugin marketplace add "C:/work/team space/my rigor"\n', out)
        self.assertNotIn("\\", out)
        self.assertNotIn("NOTE", out)

    def test_plugin_command_path_with_special_characters_gets_a_note(self):
        for char in '$`"':
            out = self.printed_plugin_commands("C:\\Users\\x%sy\\rigor" % char)
            self.assertIn('  claude plugin marketplace add "C:/Users/x%sy/rigor"\n' % char, out)
            self.assertRegex(out, r"(?m)^NOTE: that path contains %s, special inside double quotes" % re.escape(char))
            self.assertNotIn("\\", out)

    def test_installer_honours_claude_config_dir(self):
        self.ok("install")
        self.assertTrue(os.path.isfile(self.cfg_path("rules", "rigor-core.md")))
        self.assertTrue(os.path.isfile(self.cfg_path("rigor-install.json")))
        self.assertEqual(os.listdir(self.home), [])

        # Without the variable it falls back to ~/.claude (a temp home here).
        self.ok("install", config_env=False)
        default_dir = os.path.join(self.home, ".claude")
        self.assertTrue(os.path.isfile(os.path.join(default_dir, "rules", "rigor-core.md")))
        self.ok("uninstall", config_env=False)
        self.assertFalse(os.path.exists(default_dir))
        self.assertTrue(os.path.isfile(self.cfg_path("rules", "rigor-core.md")))

    def test_with_personal_is_seeded_once_and_kept_when_edited(self):
        self.ok("install", "--with-personal")
        personal = self.cfg_path("rules", "rigor-personal.md")
        self.assertEqual(read_bytes(personal), PERSONAL_EXAMPLE)
        self.assertIn("rules/rigor-personal.md", self.manifest_hashes())
        write_bytes(personal, b"my preferences\n")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        self.ok("update", "--with-personal")
        self.ok("update")
        self.assertEqual(read_bytes(personal), b"my preferences\n")
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), b"# core v2\n")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {"rules": ("dir",), "rules/rigor-personal.md": ("file", sha256(b"my preferences\n"))})

    def test_update_requires_manifest(self):
        result = self.run_installer("update")
        self.assertEqual(result.returncode, 2)
        self.assertIn("nothing to update", result.stderr)
        self.assertIn("Run 'install' first", result.stderr)
        plan = self.run_installer("plan", "update")
        self.assertEqual(plan.returncode, 2)
        self.assertIn("Run 'install' first", plan.stdout)
        self.assertEqual(snapshot(self.cfg), {})

    def test_install_is_idempotent(self):
        self.ok("install")
        first = snapshot(self.cfg)
        result = self.ok("install")
        self.assertIn("unchanged", result.stdout)
        self.assertEqual(snapshot(self.cfg), first)

    def test_interrupted_install_can_be_finished(self):
        # State left by a run killed after the manifest was saved but before
        # the files were written: one file missing, one update in flight.
        self.ok("install")
        core_v2 = b"# core v2\n"
        self.set_repo("0.2.0", core_v2, AGENTS_V1)
        manifest = self.manifest()
        for entry in manifest["files"]:
            if entry["path"] == "rules/rigor-core.md":
                entry["replaces"] = entry["sha256"]
                entry["sha256"] = sha256(core_v2)
        with open(self.cfg_path("rigor-install.json"), "w", encoding="utf-8") as handle:
            json.dump(manifest, handle)
        os.remove(self.cfg_path("rules", "rigor-agents.md"))

        self.ok("install")
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), core_v2)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-agents.md")), AGENTS_V1)
        self.assertEqual(self.manifest()["version"], "0.2.0")
        self.assertNotIn("replaces", json.dumps(self.manifest()))
        self.assert_manifest_matches_disk()

    def test_corrupt_manifest_stops_everything(self):
        self.ok("install")
        write_bytes(self.cfg_path("rigor-install.json"), b"{not json")
        before = snapshot(self.cfg)
        for command in ("install", "update", "uninstall", "status", "plan"):
            result = self.run_installer(command)
            self.assertEqual(result.returncode, 2, command)
            self.assertIn("move that file away", result.stderr, command)
            self.assertEqual(snapshot(self.cfg), before, command)

        # The way out the message gives really is one: move the manifest
        # away, resolve the conflicts 'install' then reports, install.
        os.replace(self.cfg_path("rigor-install.json"), os.path.join(self.tmp, "manifest.bak"))
        result = self.run_installer("install")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("move those files away or remove them", result.stderr)
        for name in ("rigor-core.md", "rigor-agents.md"):
            self.assertIn(name, result.stderr)
            os.remove(self.cfg_path("rules", name))
        self.ok("install")
        self.assert_manifest_matches_disk()

    def test_no_temp_files_left_behind(self):
        self.ok("install", "--with-personal")
        names = sorted(snapshot(self.cfg))
        self.assertEqual(
            names,
            [
                "rigor-install.json",
                "rules",
                "rules/rigor-agents.md",
                "rules/rigor-core.md",
                "rules/rigor-personal.md",
            ],
        )

    def test_uninstall_without_manifest_is_a_no_op(self):
        self.seed_foreign_config()
        before = snapshot(self.cfg)
        result = self.ok("uninstall")
        self.assertIn("nothing to uninstall", result.stdout)
        self.assertEqual(snapshot(self.cfg), before)
        self.assertEqual(self.calls(), [])


class ManifestTrustTests(InstallerTestCase):
    def test_manifest_listing_a_path_that_is_not_ours_stops_everything(self):
        # The manifest decides what uninstall deletes, so it may only list the
        # rule files this installer writes.
        mine = b"the person's own file\n"
        victim = os.path.join(self.tmp, "victim.md")
        write_bytes(victim, mine)
        write_bytes(self.cfg_path("CLAUDE.md"), mine)
        write_bytes(self.cfg_path("rules", "mine.md"), mine)
        self.ok("install")
        original = read_bytes(self.cfg_path("rigor-install.json"))
        for rel, content in (
            ("../victim.md", mine),
            (victim, mine),
            ("CLAUDE.md", mine),
            ("rules/mine.md", mine),
            ("rules/../rules/rigor-core.md", CORE_V1),
        ):
            write_bytes(self.cfg_path("rigor-install.json"), original)
            self.edit_manifest(lambda m: m["files"].append({"path": rel, "sha256": sha256(content)}))
            results = self.assert_every_command_stops(snapshot(self.cfg), rel)
            self.assertIn("rigor-install.json", results[2].stderr)
            self.assertEqual(read_bytes(victim), mine)

    def test_manifest_with_wrong_types_stops_everything(self):
        self.ok("install")
        original = read_bytes(self.cfg_path("rigor-install.json"))

        def set_key(key, value):
            return lambda m: m.__setitem__(key, value)

        def set_entry(key, value):
            return lambda m: m["files"][0].__setitem__(key, value)

        def drop(key):
            return lambda m: m.__delitem__(key)

        variants = {
            "document is a list": lambda m: [],
            "document is a string": lambda m: "rigor",
            "files is a string": set_key("files", "rules/rigor-core.md"),
            "files is missing": drop("files"),
            "entry is a list": set_key("files", [["rules/rigor-core.md", "0" * 64]]),
            "entry path is a number": set_entry("path", 7),
            "entry without sha256": lambda m: m["files"][0].__delitem__("sha256"),
            "entry sha256 is a number": set_entry("sha256", 7),
            "entry sha256 is not a digest": set_entry("sha256", "yes"),
            "entry sha256 is too short": set_entry("sha256", "a" * 63),
            "entry sha256 is too long": set_entry("sha256", "a" * 65),
            "entry sha256 has non-hex characters": set_entry("sha256", "g" * 64),
            "entry sha256 is upper case": set_entry("sha256", "A" * 64),
            "entry pending is not true": set_entry("pending", "yes"),
            "entry pending is false": set_entry("pending", False),
            "unknown top-level key": set_key("zzz", [1, 2]),
            "package is another one": set_key("package", "something-else"),
            "package is missing": drop("package"),
            "entry replaces is a number": set_entry("replaces", 7),
            "entry listed twice": lambda m: m["files"].append(dict(m["files"][0])),
            "key of the plugin-driving schema": set_key("plugin_installed", False),
            "created_rules_dir is a number": set_key("created_rules_dir", 0),
            "created_config_dir is null": set_key("created_config_dir", None),
            "version is a number": set_key("version", 2),
            "version is not numeric": set_key("version", "latest"),
            "version is empty": set_key("version", ""),
            "version is missing": drop("version"),
        }
        for label, change in variants.items():
            write_bytes(self.cfg_path("rigor-install.json"), original)
            self.edit_manifest(change)
            for result in self.assert_every_command_stops(snapshot(self.cfg), label):
                self.assertIn("move that file away", result.stderr, label)

    def test_manifest_of_another_schema_stops_everything(self):
        self.ok("install")
        original = read_bytes(self.cfg_path("rigor-install.json"))
        for label, change in (
            ("newer", lambda m: m.__setitem__("schema", 99)),
            ("string", lambda m: m.__setitem__("schema", "1")),
            ("boolean", lambda m: m.__setitem__("schema", True)),
            ("missing", lambda m: m.__delitem__("schema")),
        ):
            write_bytes(self.cfg_path("rigor-install.json"), original)
            self.edit_manifest(change)
            for result in self.assert_every_command_stops(snapshot(self.cfg), label):
                self.assertIn("different version", result.stderr, label)
                self.assertIn("move that file away", result.stderr, label)


class InterruptionTests(InstallerTestCase):
    CORE = "rigor-core.md"

    def assert_owned_and_clean(self):
        """The manifest states what is on disk and nothing reads as modified."""
        self.assertNotIn("replaces", json.dumps(self.manifest()))
        self.assert_manifest_matches_disk()
        self.assertNotIn("MODIFIED", self.ok("status").stdout)

    def test_manifest_records_a_file_before_the_file_is_written(self):
        # Killed right after a new file reached the disk: the next install
        # must recognise that file as its own.
        result = self.run_installer("install", patch=patch_for(KILL_AFTER_WRITE, self.CORE))
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)
        self.assertEqual(self.manifest_hashes().get("rules/rigor-core.md"), sha256(CORE_V1))
        self.ok("install")
        self.assert_owned_and_clean()

        # Killed right after an update reached the disk.
        core_v2 = b"# core v2\n"
        self.set_repo("0.2.0", core_v2, AGENTS_V1)
        result = self.run_installer("update", patch=patch_for(KILL_AFTER_WRITE, self.CORE))
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), core_v2)
        self.ok("install")
        self.assert_owned_and_clean()
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_interrupted_update_then_repository_back_at_the_content_on_disk(self):
        # Killed after the manifest recorded the update but before the file
        # was written; then the repository returns to what is on disk.
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        result = self.run_installer("update", patch=patch_for(KILL_BEFORE_WRITE, self.CORE))
        self.assertEqual(result.returncode, 9, result.stderr)
        entry = self.entry("rules/rigor-core.md")
        self.assertEqual((entry["sha256"], entry["replaces"]), (sha256(b"# core v2\n"), sha256(CORE_V1)))
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)

        self.set_repo("0.1.0", CORE_V1, AGENTS_V1)
        self.ok("install")
        self.assertEqual(self.entry("rules/rigor-core.md"), {"path": "rules/rigor-core.md", "sha256": sha256(CORE_V1)})
        self.assert_owned_and_clean()
        # It is still ours: later runs work and uninstall removes it.
        self.assertIn("unchanged", self.ok("install").stdout)
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_interrupted_update_is_finished_by_the_next_update(self):
        # Same interruption, but the next run still wants the new content.
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        self.run_installer("update", patch=patch_for(KILL_BEFORE_WRITE, self.CORE))
        self.ok("update")
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), b"# core v2\n")
        self.assert_owned_and_clean()

    def test_real_write_failure_during_update_leaves_manifest_matching_disk(self):
        # A write that the operating system refuses: a read-only target on
        # Windows, a file size limit on POSIX (it also stops root).
        self.ok("install")
        core = self.cfg_path("rules", "rigor-core.md")
        core_v2 = b"# core v2\n" + b"x" * 65536
        self.set_repo("0.2.0", core_v2, AGENTS_V1)
        if os.name == "nt":
            os.chmod(core, stat.S_IREAD)
            try:
                result = self.run_installer("update")
            finally:
                os.chmod(core, stat.S_IREAD | stat.S_IWRITE)
        else:
            limit = "import resource\nresource.setrlimit(resource.RLIMIT_FSIZE, (16384, 16384))\n"
            result = self.run_installer("update", patch=limit)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("ERROR", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(read_bytes(core), CORE_V1)
        self.assertEqual(sorted(os.listdir(self.cfg_path("rules"))), ["rigor-agents.md", "rigor-core.md"])
        self.assertEqual(self.manifest()["version"], "0.1.0")
        self.assert_owned_and_clean()

        # The repository goes back to the installed content.
        self.set_repo("0.1.0", CORE_V1, AGENTS_V1)
        self.ok("install")
        self.assert_owned_and_clean()
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_failed_first_install_does_not_record_the_unwritten_file(self):
        result = self.run_installer("install", patch=patch_for(FAIL_RENAME, self.CORE))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(self.manifest()["files"], [])
        self.assertEqual(os.listdir(self.cfg_path("rules")), [])
        self.ok("install")
        self.assert_owned_and_clean()

    def test_write_is_atomic(self):
        self.ok("install")
        core = self.cfg_path("rules", "rigor-core.md")
        core_v2 = b"# core v2\n"
        self.set_repo("0.2.0", core_v2, AGENTS_V1)

        # The new content is complete on disk before the target is touched:
        # if the last step (the rename) fails, the old content is intact and
        # no temp file stays behind.
        result = self.run_installer("update", patch=patch_for(FAIL_RENAME, self.CORE))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("injected rename failure", result.stderr)
        self.assertEqual(read_bytes(core), CORE_V1)
        self.assertEqual(sorted(os.listdir(self.cfg_path("rules"))), ["rigor-agents.md", "rigor-core.md"])
        self.assertEqual(sorted(os.listdir(self.cfg)), ["rigor-install.json", "rules"])
        self.assert_owned_and_clean()

        # The target is replaced by a rename, never rewritten in place: it
        # is a different file afterwards.
        before = os.stat(core).st_ino
        self.ok("update")
        self.assertEqual(read_bytes(core), core_v2)
        if before and os.stat(core).st_ino:
            self.assertNotEqual(os.stat(core).st_ino, before)


class LinkTests(InstallerTestCase):
    def move_rules_behind_a_link(self, make_link):
        """The person moves rules/ elsewhere and links it back."""
        self.ok("install")
        rules = self.cfg_path("rules")
        real = os.path.join(self.tmp, "dotfiles", "rules")
        os.makedirs(os.path.dirname(real))
        shutil.move(rules, real)
        make_link(real, rules)
        self.assertEqual(sorted(os.listdir(rules)), ["rigor-agents.md", "rigor-core.md"])

        plan = self.ok("plan", "uninstall")
        self.assertRegex(plan.stdout, r"(?m)^  leave +%s  " % re.escape(rules))
        result = self.ok("uninstall")
        # Our files are gone, which leaves the linked directory empty, and
        # the link itself is still there.
        self.assertEqual(os.listdir(real), [])
        self.assertTrue(os.path.lexists(rules), result.stdout)
        self.assertEqual(os.listdir(rules), [])
        self.assertNotIn("removed %s (" % rules, result.stdout)
        self.assertFalse(os.path.exists(self.cfg_path("rigor-install.json")))

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_uninstall_never_removes_a_rules_junction(self):
        self.move_rules_behind_a_link(self.junction)

    def test_uninstall_never_removes_a_rules_symlink(self):
        self.move_rules_behind_a_link(lambda target, link: self.symlink_or_skip(target, link, directory=True))

    REFUSAL = "does not write through a linked rules directory"

    def assert_linked_rules_refused(self, real, command, *more):
        """'install', 'update' and their plans stop with exit 2, name the path
        and change nothing, neither in the config directory nor behind the link."""
        rules = self.cfg_path("rules")
        config, behind = snapshot(self.cfg, with_mtime=True), snapshot(real, with_mtime=True)
        result = self.run_installer(command, *more)
        label = (command, more, result.stdout + result.stderr)
        self.assertEqual(result.returncode, 2, label)
        said = result.stdout if command == "plan" else result.stderr
        self.assertIn("the rules directory %s is a link" % rules, said, label)
        self.assertIn(self.REFUSAL, said, label)
        self.assertIn("Replace the link by a real directory", said, label)
        self.assertNotIn("Traceback", result.stderr, label)
        if command != "plan":
            self.assertIn("Nothing was changed.", result.stderr, label)
            self.assertEqual(result.stdout, "", label)  # stopped before the first line of work
        self.assertEqual(snapshot(self.cfg, with_mtime=True), config, label)
        self.assertEqual(snapshot(real, with_mtime=True), behind, label)
        self.assertEqual(self.temp_leftovers(), [], label)

    def linked_rules_directory_is_never_written_through(self, make_link):
        rules = self.cfg_path("rules")
        # A first install into a config directory whose rules/ is already a link.
        real = os.path.join(self.tmp, "dotfiles", "rules")
        write_bytes(os.path.join(real, "mine.md"), b"my own rule\n")
        make_link(real, rules)
        self.assert_linked_rules_refused(real, "install")
        self.assert_linked_rules_refused(real, "install", "--with-personal")
        self.assert_linked_rules_refused(real, "install", "--allow-downgrade")  # no option lifts it
        self.assert_linked_rules_refused(real, "plan")
        self.assert_linked_rules_refused(real, "plan", "install")
        self.assertEqual(os.listdir(real), ["mine.md"])
        self.assertFalse(os.path.lexists(self.cfg_path("rigor-install.json")))
        status = self.ok("status")
        self.assertEqual([line for line in status.stdout.splitlines() if "is a link" in line],
                         ["NOTE: %s is a link: 'install' and 'update' do not write through a linked "
                          "rules directory (replace the link by a real directory); 'uninstall' does." % rules])

        # An installation whose rules/ was moved elsewhere and linked back.
        os.rmdir(rules) if os.name == "nt" else os.unlink(rules)
        self.assertNotIn("is a link", self.ok("status").stdout)
        self.ok("install")
        shutil.move(os.path.join(real, "mine.md"), os.path.join(rules, "mine.md"))
        os.rmdir(real)
        shutil.move(rules, real)
        make_link(real, rules)
        self.set_repo("0.2.0", b"# core rules v2\n", AGENTS_V1)
        manifest = self.manifest()
        self.assert_linked_rules_refused(real, "update")
        self.assert_linked_rules_refused(real, "update", "--with-personal")
        self.assert_linked_rules_refused(real, "install")
        self.assert_linked_rules_refused(real, "plan", "update")
        self.assertEqual(read_bytes(os.path.join(real, "rigor-core.md")), CORE_V1)
        self.assertEqual(self.manifest(), manifest)
        status = self.ok("status")
        self.assertEqual(len([line for line in status.stdout.splitlines() if "is a link" in line]), 1)
        self.assertRegex(status.stdout, r"(?m)^  unmodified +%s$" % re.escape(self.cfg_path("rules", "rigor-core.md")))

        # Removal of rigor's own files is still possible through the link.
        self.ok("uninstall")
        self.assertEqual(os.listdir(real), ["mine.md"])
        self.assertTrue(os.path.lexists(rules))
        self.assertFalse(os.path.lexists(self.cfg_path("rigor-install.json")))

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_install_and_update_never_write_through_a_rules_junction(self):
        self.linked_rules_directory_is_never_written_through(self.junction)

    def test_install_and_update_never_write_through_a_rules_symlink(self):
        self.linked_rules_directory_is_never_written_through(
            lambda target, link: self.symlink_or_skip(target, link, directory=True)
        )

    def test_dangling_rules_symlink_is_refused_as_a_link(self):
        rules = self.cfg_path("rules")
        self.symlink_or_skip(os.path.join(self.tmp, "nowhere"), rules, directory=True)
        for command in ("install", "plan"):
            result = self.run_installer(command)
            self.assertEqual(result.returncode, 2, (command, result.stdout + result.stderr))
            self.assertIn(self.REFUSAL, result.stdout + result.stderr, command)
            self.assertFalse(os.path.lexists(os.path.join(self.tmp, "nowhere")), command)
            self.assertEqual(os.listdir(self.cfg), ["rules"], command)

    def test_symlink_at_a_rule_path_is_a_conflict(self):
        # A foreign symlink where a rule file would go.
        mine = os.path.join(self.tmp, "dotfiles", "core.md")
        write_bytes(mine, CORE_V1)
        os.makedirs(self.cfg_path("rules"))
        core = self.cfg_path("rules", "rigor-core.md")
        self.symlink_or_skip(mine, core)
        before = snapshot(self.cfg)
        result = self.run_installer("install")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertEqual(snapshot(self.cfg), before)
        self.assertTrue(os.path.islink(core))

        # A symlink that replaced a file we own, pointing at identical
        # content: the hash matches, but it is not our regular file any more.
        os.remove(core)
        self.ok("install")
        os.remove(core)
        os.symlink(mine, core)
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        before = snapshot(self.cfg)
        self.assertIn("CONFLICT", self.run_installer("plan", "update").stdout)
        for command in ("update", "install"):
            result = self.run_installer(command)
            self.assertEqual(result.returncode, 3, (command, result.stdout + result.stderr))
            self.assertIn("not a regular file", result.stderr)
            self.assertEqual(snapshot(self.cfg), before, command)
            self.assertTrue(os.path.islink(core), command)
            self.assertEqual(read_bytes(mine), CORE_V1, command)

    def test_dangling_manifest_symlink_is_not_read_as_no_manifest(self):
        manifest = self.cfg_path("rigor-install.json")
        self.symlink_or_skip(os.path.join(self.tmp, "nowhere.json"), manifest)
        for command in ("install", "update", "uninstall", "status", "plan"):
            result = self.run_installer(command)
            self.assertEqual(result.returncode, 2, (command, result.stdout + result.stderr))
            self.assertTrue(os.path.islink(manifest), command)
            self.assertEqual(os.listdir(self.cfg), ["rigor-install.json"], command)

    def test_symlink_that_replaced_an_owned_file_is_kept_on_uninstall(self):
        mine = os.path.join(self.tmp, "dotfiles", "core.md")
        write_bytes(mine, CORE_V1)
        self.ok("install")
        core = self.cfg_path("rules", "rigor-core.md")
        os.remove(core)
        self.symlink_or_skip(mine, core)
        result = self.ok("uninstall")
        self.assertIn("KEPT", result.stdout)
        self.assertTrue(os.path.islink(core))
        self.assertEqual(read_bytes(mine), CORE_V1)
        self.assertFalse(os.path.exists(self.cfg_path("rules", "rigor-agents.md")))
        self.assertFalse(os.path.exists(self.cfg_path("rigor-install.json")))


class OwnershipTests(InstallerTestCase):
    def test_preexisting_empty_rules_dir_survives(self):
        os.makedirs(self.cfg_path("rules"))
        before = snapshot(self.cfg)
        self.ok("install")
        self.assertFalse(self.manifest()["created_rules_dir"])
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), before)

    def test_rules_path_that_is_not_a_directory_is_a_conflict(self):
        write_bytes(self.cfg_path("rules"), b"a file named rules\n")
        before = snapshot(self.cfg)
        self.assertEqual(self.run_installer("plan").returncode, 3)
        for command in ("install", "update"):
            self.run_installer(command)
            self.assertEqual(snapshot(self.cfg), before, command)
        result = self.run_installer("install")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("not a directory", result.stderr)
        self.assertIn("Move or rename it, then run again", result.stderr)
        self.assertIn("Move or rename it, then run again", self.run_installer("plan").stdout)
        self.assertEqual(self.calls(), [])

    def test_missing_parent_of_the_config_dir_is_refused(self):
        # Creating the parents too would leave directories behind that no
        # manifest records, so uninstall could not restore the tree.
        root = os.path.join(self.tmp, "absent")
        self.cfg = os.path.join(root, "deeper", "config")
        for args in (["install"], ["install", "--with-personal"], ["plan"]):
            result = self.run_installer(*args)
            self.assertEqual(result.returncode, 2, (args, result.stdout + result.stderr))
            self.assertIn("Create the parent directory", result.stdout + result.stderr, args)
            self.assertFalse(os.path.lexists(root), args)
        self.assertEqual(self.temp_leftovers(), [])
        self.assertIn("Nothing was changed", self.run_installer("install").stderr)

        # With the parent in place the config directory alone is created,
        # and removed again.
        os.makedirs(os.path.dirname(self.cfg))
        self.ok("install")
        self.assertTrue(self.manifest()["created_config_dir"])
        self.ok("uninstall")
        self.assertEqual(snapshot(root), {"deeper": ("dir",)})

    def test_config_path_that_is_not_a_directory_is_a_conflict(self):
        shutil.rmtree(self.cfg)
        write_bytes(self.cfg, b"a file where the config directory goes\n")
        for args in (["install"], ["plan"]):
            result = self.run_installer(*args)
            self.assertEqual(result.returncode, 3, (args, result.stdout + result.stderr))
            self.assertIn("is not a directory. Move or rename it", result.stdout + result.stderr, args)
            self.assertEqual(read_bytes(self.cfg), b"a file where the config directory goes\n")
        self.assertEqual(self.temp_leftovers(), [])

    def test_deleted_personal_file_is_forgotten_not_restored(self):
        personal = self.cfg_path("rules", "rigor-personal.md")
        self.ok("install", "--with-personal")
        os.remove(personal)
        plan = self.ok("plan", "update", "--with-personal")
        self.assertRegex(plan.stdout, r"(?m)^  forgotten +\S.*rigor-personal\.md")
        self.ok("update", "--with-personal")
        self.assertFalse(os.path.exists(personal))
        self.assertNotIn("rules/rigor-personal.md", self.manifest_hashes())
        # It is no longer recorded, so asking for it again seeds it again.
        self.ok("install", "--with-personal")
        self.assertEqual(read_bytes(personal), PERSONAL_EXAMPLE)
        self.assertIn("rules/rigor-personal.md", self.manifest_hashes())

        # Also forgotten by a run that does not ask for the personal file,
        # and the plan of that run says so.
        os.remove(personal)
        plan = self.ok("plan", "update")
        self.assertRegex(plan.stdout, r"(?m)^  forgotten +\S.*rigor-personal\.md")
        self.assertIn("forgotten %s" % personal, self.ok("update").stdout)
        self.assertNotIn("rigor-personal.md", self.ok("plan", "update").stdout)
        self.assertFalse(os.path.exists(personal))
        self.assertNotIn("rules/rigor-personal.md", self.manifest_hashes())
        self.assertNotIn("MISSING", self.ok("status").stdout)


class PlanUninstallTests(InstallerTestCase):
    VERBS = r"remove|already gone|keep|KEEP \([^)]*\)|leave"

    def assert_plan_matches_uninstall(self, expected, *options):
        """``expected`` maps each path to 'remove', 'stay' or None (the plan
        does not mention it). The plan must say exactly that, and the real
        uninstall must then do exactly what the plan said."""
        plan = self.ok("plan", "uninstall", *options)
        claims = {}
        for line in plan.stdout.splitlines():
            match = re.match(r"^  (%s) +(\S+)(?:  \(.*\))?$" % self.VERBS, line)
            if match:
                claims[match.group(2)] = "remove" if match.group(1) in ("remove", "already gone") else "stay"
        self.assertEqual({path: claims.get(path) for path in expected}, expected, plan.stdout)
        self.assertEqual(set(claims), {path for path, claim in expected.items() if claim}, plan.stdout)
        existed = {path: os.path.lexists(path) for path in expected}
        self.ok("uninstall", *options)
        for path, claim in expected.items():
            should_exist = existed[path] if claim is None else claim == "stay"
            self.assertEqual(os.path.lexists(path), should_exist, (path, claim, plan.stdout))

    def paths(self):
        return (
            self.cfg_path("rules", "rigor-core.md"),
            self.cfg_path("rules", "rigor-agents.md"),
            self.cfg_path("rules"),
            self.cfg_path("rigor-install.json"),
            self.cfg,
        )

    def test_plan_for_a_config_dir_the_installer_created(self):
        core, agents, rules, manifest, cfg = self.paths()
        shutil.rmtree(self.cfg)
        self.ok("install")
        self.assert_plan_matches_uninstall(
            {core: "remove", agents: "remove", rules: "remove", manifest: "remove", cfg: "remove"},
        )

    def test_plan_with_kept_files_leaves_the_directories(self):
        core, agents, rules, manifest, cfg = self.paths()
        shutil.rmtree(self.cfg)
        self.ok("install")
        write_bytes(core, CORE_V1 + b"my tweak\n")
        os.remove(agents)
        self.assert_plan_matches_uninstall(
            {core: "stay", agents: "remove", rules: "stay", manifest: "remove", cfg: "stay"},
        )

    def test_plan_counts_a_stale_temp_file_in_rules_as_removed(self):
        # 'uninstall' removes the leftover first, so the rules directory it
        # created ends up empty and goes too; the plan must say the same.
        core, agents, rules, manifest, cfg = self.paths()
        self.ok("install")
        leftover = self.cfg_path("rules", TEMP_NAME)
        write_bytes(leftover, b"half a rule file")
        self.assert_plan_matches_uninstall(
            {leftover: "remove", core: "remove", agents: "remove", rules: "remove", manifest: "remove", cfg: None},
        )
        self.assertEqual(snapshot(self.cfg), {})

    def test_plan_for_preexisting_directories_does_not_mention_them(self):
        core, agents, rules, manifest, cfg = self.paths()
        os.makedirs(rules)
        self.ok("install")
        self.assert_plan_matches_uninstall(
            {core: "remove", agents: "remove", rules: None, manifest: "remove", cfg: None},
        )
        self.assertEqual(snapshot(self.cfg), {"rules": ("dir",)})


class PlanUninstallWithoutManifestTests(InstallerTestCase):
    def test_plan_uninstall_without_manifest_reports_the_leftovers_uninstall_removes(self):
        write_bytes(self.cfg_path("CLAUDE.md"), b"my own instructions\n")
        stale_file = self.cfg_path(TEMP_NAME)
        staging = os.path.join(self.tmp, ".rigor-tmp-fedcba9876543210")
        write_bytes(stale_file, b"half written")
        write_bytes(os.path.join(staging, "rigor-install.json"), b"{}")
        before = snapshot(self.tmp)

        plan = self.ok("plan", "uninstall")
        self.assertEqual(snapshot(self.tmp), before)
        self.assertIn("No manifest", plan.stdout)
        self.assertNotIn("nothing to do", plan.stdout)
        removals = re.findall(r"(?m)^  remove +(\S+)$", plan.stdout)
        self.assertEqual(sorted(removals), sorted([stale_file, staging]), plan.stdout)

        # The real uninstall removes exactly what the plan named.
        self.ok("uninstall")
        for path in (stale_file, staging):
            self.assertFalse(os.path.lexists(path), path)
        write_bytes(stale_file, b"half written")
        write_bytes(os.path.join(staging, "rigor-install.json"), b"{}")
        self.assertEqual(snapshot(self.tmp), before)
        shutil.rmtree(staging)
        os.remove(stale_file)

        # With no leftovers there is truly nothing to do, and the plan says so.
        after = snapshot(self.tmp)
        plan = self.ok("plan", "uninstall")
        self.assertIn("nothing to do", plan.stdout)
        self.assertNotIn("Leftovers", plan.stdout)
        self.assertEqual(re.findall(r"(?m)^  remove +(\S+)$", plan.stdout), [])
        self.assertEqual(snapshot(self.tmp), after)


class RequestTests(InstallerTestCase):
    def assert_request_refused(self, wording, *options):
        before = snapshot(self.cfg)
        calls = self.calls()
        for command in ("install", "update"):
            result = self.run_installer(command, *options)
            self.assertEqual(result.returncode, 2, (command, result.stdout + result.stderr))
            self.assertIn(wording, result.stderr, command)
            self.assertIn("Nothing was changed", result.stderr, command)
            plan = self.run_installer("plan", command, *options)
            self.assertEqual(plan.returncode, 2, (command, plan.stdout + plan.stderr))
            self.assertIn("'%s' would stop before changing anything" % command, plan.stdout)
            self.assertIn(wording, plan.stdout, command)
        self.assertEqual(snapshot(self.cfg), before)
        self.assertEqual(self.calls(), calls)

    def test_downgrade_is_refused_unless_allowed(self):
        # 0.10.0 is newer than 0.9.0: versions compare as numbers, not text.
        self.set_repo("0.9.0", CORE_V1, AGENTS_V1)
        self.ok("install")
        self.set_repo("0.10.0", b"# core v10\n", AGENTS_V1)
        self.assertIn("run 'update'", self.ok("status").stdout)
        self.ok("update")
        self.assertEqual(self.manifest()["version"], "0.10.0")

        self.set_repo("0.9.0", CORE_V1, AGENTS_V1)
        status = self.ok("status").stdout
        self.assertIn("newer than the repository", status)
        self.assertNotIn("run 'update'", status)
        self.assert_request_refused("refusing to downgrade")
        self.assert_request_refused("or pass --allow-downgrade")
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), b"# core v10\n")

        self.ok("plan", "update", "--allow-downgrade")
        self.ok("update", "--allow-downgrade")
        self.assertEqual(self.manifest()["version"], "0.9.0")
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)
        # A version with fewer components is the same version, not an older one.
        self.set_repo("0.9", CORE_V1, AGENTS_V1)
        self.ok("update")


    def test_corrupt_repository_version_stops_instead_of_counting_as_zero(self):
        # Read as "no version" or as 0, a broken VERSION would make every
        # installed version look newer or older than it is.
        self.set_repo("0.5.0", CORE_V1, AGENTS_V1)
        self.ok("install")
        self.set_repo("0.6.0", b"# core v6\n", AGENTS_V1)
        before = snapshot(self.cfg)
        version_file = os.path.join(self.repo, "rules", "VERSION")
        broken = (
            b"",
            b"\n",
            b"latest\n",
            b"v0.6.0\n",
            b"0.6.x\n",
            b"0..6\n",
            b"0.6.\n",
            b"-1\n",
            b"0.6.0-beta\n",
            b"0.6.0\n0.7.0\n",
            b"0.6 .0\n",
            b"\xff\xfe0.6.0\n",
            "\u0660.\u0666\n".encode("utf-8"),  # digits, but not ASCII ones
            b"9" * 5000 + b"\n",
        )
        for content in broken:
            write_bytes(version_file, content)
            for args in (["install"], ["update"], ["update", "--allow-downgrade"], ["status"], ["plan"], ["plan", "update"]):
                result = self.run_installer(*args)
                label = (content[:20], args, result.stdout + result.stderr)
                self.assertEqual(result.returncode, 2, label)
                self.assertIn("rules/VERSION", result.stderr, label)
                self.assertIn("Get a complete copy of the package again", result.stderr, label)
                self.assertNotIn("Traceback", result.stderr, label)
                self.assertEqual(snapshot(self.cfg), before, label)
        os.remove(version_file)
        result = self.run_installer("update")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("Get a complete copy of the package again", result.stderr)
        # Uninstalling does not depend on the repository's version.
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})


class LeftoverTests(InstallerTestCase):
    def test_interrupted_first_write_of_the_personal_file_is_finished(self):
        personal = self.cfg_path("rules", "rigor-personal.md")
        options = ("--with-personal",)
        result = self.run_installer("install", *options, patch=patch_for(KILL_BEFORE_WRITE, "rigor-personal.md"))
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertFalse(os.path.exists(personal))
        self.assertIn("PENDING", self.ok("status").stdout)
        plan = self.ok("plan", *options)
        self.assertRegex(plan.stdout, r"(?m)^  new +\S.*rigor-personal\.md  \(an interrupted install")
        result = self.ok("install", *options)
        self.assertNotIn("forgotten", result.stdout)
        self.assertEqual(read_bytes(personal), PERSONAL_EXAMPLE)
        self.assertEqual(self.entry("rules/rigor-personal.md"), {"path": "rules/rigor-personal.md", "sha256": sha256(PERSONAL_EXAMPLE)})

        # Now that it was written, deleting it is the person's decision.
        os.remove(personal)
        self.assertIn("forgotten", self.ok("install", *options).stdout)
        self.assertFalse(os.path.exists(personal))

    def test_interrupted_first_write_is_dropped_by_a_run_that_does_not_ask_for_it(self):
        result = self.run_installer(
            "install", "--with-personal", patch=patch_for(KILL_BEFORE_WRITE, "rigor-personal.md")
        )
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertIn("rules/rigor-personal.md", self.manifest_hashes())
        # Neither the plan nor the run mentions it: it was never there.
        self.assertNotIn("rigor-personal.md", self.ok("plan").stdout)
        result = self.ok("install")
        self.assertNotIn("rigor-personal.md", result.stdout)
        self.assertNotIn("rules/rigor-personal.md", self.manifest_hashes())
        self.assertNotIn("pending", json.dumps(self.manifest()))
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_no_pending_marker_survives_a_finished_or_resumed_install(self):
        self.ok("install", "--with-personal")
        self.assertNotIn("pending", json.dumps(self.manifest()))
        self.ok("uninstall")
        result = self.run_installer("install", patch=patch_for(KILL_AFTER_WRITE, "rigor-core.md"))
        self.assertEqual(result.returncode, 9, result.stderr)
        self.assertTrue(self.entry("rules/rigor-core.md")["pending"])
        self.ok("install")
        self.assertNotIn("pending", json.dumps(self.manifest()))

    def test_uninstall_right_after_an_interrupted_update_removes_our_file(self):
        # The disk still holds the old content, which only 'replaces' records.
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        result = self.run_installer("update", patch=patch_for(KILL_BEFORE_WRITE, "rigor-core.md"))
        self.assertEqual(result.returncode, 9, result.stderr)
        plan = self.ok("plan", "uninstall")
        self.assertRegex(plan.stdout, r"(?m)^  remove +\S.*rigor-core\.md$")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_config_dir_created_by_an_interrupted_install_is_removed_at_the_end(self):
        for patch in (KILL_AT_FIRST_MANIFEST_SAVE, KILL_AT_CONFIG_DIR_RENAME):
            shutil.rmtree(self.cfg, True)
            result = self.run_installer("install", patch=patch)
            self.assertEqual(result.returncode, 9, result.stderr)
            # Either no config directory yet, or one whose manifest says so.
            self.assertFalse(os.path.exists(self.cfg))
            self.assertEqual(len(self.temp_leftovers()), 1)
            self.assertIn(self.temp_leftovers()[0], self.ok("plan").stdout)
            self.ok("install")
            self.assertTrue(self.manifest()["created_config_dir"])
            self.assertEqual(self.temp_leftovers(), [])
            self.ok("uninstall")
            self.assertFalse(os.path.exists(self.cfg), snapshot(self.cfg))

    def test_temp_file_of_a_killed_write_is_cleaned_by_the_next_run(self):
        for finish in ("install", "update", "uninstall"):
            self.ok("install")
            self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
            result = self.run_installer("update", patch=patch_for(KILL_AT_RENAME, "rigor-core.md"))
            self.assertEqual(result.returncode, 9, result.stderr)
            (leftover,) = self.temp_leftovers()
            self.assertEqual(os.path.dirname(leftover), self.cfg_path("rules"))
            for action in ("install", "uninstall"):
                self.assertRegex(self.ok("plan", action).stdout, r"(?m)^  remove +%s$" % re.escape(leftover))
            self.assertEqual(self.temp_leftovers(), [leftover])
            self.assertIn("stale temporary file %s" % leftover, self.ok(finish).stdout)
            self.assertEqual(self.temp_leftovers(), [])
            self.ok("uninstall")
            self.assertEqual(snapshot(self.cfg), {})
            self.set_repo("0.1.0", CORE_V1, AGENTS_V1)

    def test_temp_file_next_to_the_manifest_is_cleaned_even_without_a_manifest(self):
        write_bytes(self.cfg_path(TEMP_NAME), b"half a manifest")
        self.assertIn(self.cfg_path(TEMP_NAME), self.ok("plan").stdout)
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_only_the_installers_own_temp_files_are_cleaned(self):
        # Same prefix, but not the exact name of a temp file; or the exact
        # name, but a directory.
        mine = (
            self.cfg_path(TEMP_NAME + ".md"),
            self.cfg_path(".rigor-tmp-notes"),
            self.cfg_path("rules", TEMP_NAME.upper()),
            self.cfg_path("rules", "x" + TEMP_NAME),
            self.cfg_path("agents", TEMP_NAME),  # not a directory the installer writes to
        )
        for path in mine:
            write_bytes(path, b"mine\n")
        os.makedirs(self.cfg_path(TEMP_NAME))
        # Next to the config directory: a staging name that holds other things.
        write_bytes(os.path.join(self.tmp, TEMP_NAME, "notes.md"), b"mine\n")
        write_bytes(os.path.join(self.tmp, TEMP_NAME[:-1] + "0", "rigor-install.json", "x"), b"mine\n")
        before = snapshot(self.cfg)
        outside = snapshot(self.tmp)
        self.assertNotIn("Leftovers", self.ok("plan").stdout)
        self.ok("install")
        self.ok("update")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), before)
        self.assertEqual(snapshot(self.tmp), outside)


    def link_named_like_a_staging_dir_is_left_alone(self, make_link):
        """A link next to the config directory that carries the staging name
        and points at a directory holding somebody's rigor-install.json: it
        is not the directory an interrupted run left, so nothing is deleted
        through it."""
        elsewhere = os.path.join(self.tmp, "elsewhere")
        theirs = os.path.join(elsewhere, "rigor-install.json")
        write_bytes(theirs, b'{"theirs": true}\n')
        link = os.path.join(self.tmp, TEMP_NAME)
        make_link(elsewhere, link)
        self.assertEqual(os.listdir(link), ["rigor-install.json"])
        self.assertNotIn(link, self.ok("plan").stdout)
        for command in ("install", "update", "uninstall", "uninstall"):
            result = self.run_installer(command)
            self.assertEqual(result.returncode, 0, (command, result.stdout + result.stderr))
            self.assertNotIn("staging", result.stdout, command)
            self.assertEqual(read_bytes(theirs), b'{"theirs": true}\n', command)
            self.assertTrue(os.path.lexists(link), command)

    def test_symlink_named_like_a_staging_dir_is_left_alone(self):
        self.link_named_like_a_staging_dir_is_left_alone(
            lambda target, link: self.symlink_or_skip(target, link, directory=True)
        )

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_junction_named_like_a_staging_dir_is_left_alone(self):
        self.link_named_like_a_staging_dir_is_left_alone(self.junction)


class ReplacedPathTests(InstallerTestCase):
    def assert_manifest_link_stops_everything(self, link, wording="is a link"):
        before = snapshot(self.cfg)
        for result in self.assert_every_command_stops(before, "linked manifest"):
            self.assertIn(wording, result.stderr)
        self.assertTrue(os.path.lexists(link))

    def test_symlinked_manifest_stops_everything(self):
        # Saving through the link would replace it with a regular file and
        # leave the file it points to stale.
        self.ok("install")
        link = self.cfg_path("rigor-install.json")
        real = os.path.join(self.tmp, "dotfiles", "rigor-install.json")
        os.makedirs(os.path.dirname(real))
        os.replace(link, real)
        self.symlink_or_skip(real, link)
        content = read_bytes(real)
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        self.assert_manifest_link_stops_everything(link)
        self.assertTrue(os.path.islink(link))
        self.assertEqual(read_bytes(real), content)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_junction_at_the_manifest_path_stops_everything(self):
        elsewhere = os.path.join(self.tmp, "dotfiles")
        os.makedirs(elsewhere)
        link = self.cfg_path("rigor-install.json")
        self.junction(elsewhere, link)
        self.assert_manifest_link_stops_everything(link)

    def test_plan_keeps_an_owned_path_that_became_a_directory(self):
        self.ok("install")
        core = self.cfg_path("rules", "rigor-core.md")
        os.remove(core)
        os.makedirs(core)
        self.assertIn("NOT A REGULAR FILE", self.ok("status").stdout)
        plan = self.ok("plan", "uninstall")
        self.assertRegex(plan.stdout, r"(?m)^  KEEP \(not a regular file\) +%s$" % re.escape(core))
        self.assertRegex(plan.stdout, r"(?m)^  leave +%s  \(not empty\)$" % re.escape(self.cfg_path("rules")))
        result = self.ok("uninstall")
        self.assertIn("KEPT (not a regular file any more) %s" % core, result.stdout)
        self.assertNotIn("modified", result.stdout)
        self.assertEqual(snapshot(self.cfg), {"rules": ("dir",), "rules/rigor-core.md": ("dir",)})

    def test_plan_keeps_an_owned_file_that_became_a_symlink(self):
        # The link points at identical content: the hash matches, and both
        # the plan and the uninstall still keep it.
        mine = os.path.join(self.tmp, "dotfiles", "core.md")
        write_bytes(mine, CORE_V1)
        self.ok("install")
        core = self.cfg_path("rules", "rigor-core.md")
        os.remove(core)
        self.symlink_or_skip(mine, core)
        self.assertIn("NOT A REGULAR FILE", self.ok("status").stdout)
        plan = self.ok("plan", "uninstall")
        self.assertRegex(plan.stdout, r"(?m)^  KEEP \(not a regular file\) +%s$" % re.escape(core))
        self.assertRegex(plan.stdout, r"(?m)^  leave +%s  \(not empty\)$" % re.escape(self.cfg_path("rules")))
        self.ok("uninstall")
        self.assertTrue(os.path.islink(core))
        self.assertEqual(read_bytes(mine), CORE_V1)

    def test_failed_update_does_not_record_the_content_behind_a_link(self):
        # The update of a file fails and, by then, a symlink to content with
        # the old hash sits at its path: the manifest must not go back to
        # claiming that hash, because what is there is not our file.
        mine = os.path.join(self.tmp, "dotfiles", "core.md")
        write_bytes(mine, CORE_V1)
        self.symlink_or_skip(mine, os.path.join(self.tmp, "probe-link"))
        self.ok("install")
        core_v2 = b"# core v2\n"
        self.set_repo("0.2.0", core_v2, AGENTS_V1)
        patch = "LINK_TO = %r\n%s" % (mine, patch_for(SWAP_FOR_LINK_THEN_FAIL, "rigor-core.md"))
        result = self.run_installer("update", patch=patch)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertTrue(os.path.islink(self.cfg_path("rules", "rigor-core.md")))
        self.assertEqual(self.entry("rules/rigor-core.md"), {"path": "rules/rigor-core.md", "sha256": sha256(core_v2)})
        self.assertEqual(read_bytes(mine), CORE_V1)

    def move_config_behind_a_link(self, make_link):
        """The installer created the config directory; the person then moved
        it elsewhere and linked it back."""
        shutil.rmtree(self.cfg)
        self.ok("install")
        real = os.path.join(self.tmp, "dotfiles-config")
        os.replace(self.cfg, real)
        make_link(real, self.cfg)
        plan = self.ok("plan", "uninstall")
        self.assertRegex(plan.stdout, r"(?m)^  leave +%s  \(it is a link now\)$" % re.escape(self.cfg))
        self.assertNotRegex(plan.stdout, r"(?m)^  remove +%s  " % re.escape(self.cfg))
        result = self.ok("uninstall")
        self.assertTrue(os.path.lexists(self.cfg), result.stdout)
        self.assertEqual(os.listdir(real), [])
        self.assertNotIn("removed %s (" % self.cfg, result.stdout)

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_plan_and_uninstall_leave_a_config_dir_junction(self):
        self.move_config_behind_a_link(self.junction)

    def test_plan_and_uninstall_leave_a_config_dir_symlink(self):
        self.move_config_behind_a_link(lambda target, link: self.symlink_or_skip(target, link, directory=True))


SECRET = b"-----BEGIN PRIVATE KEY----- not for any model\n"
# A link that the installer's own link test does not recognise.
BLIND_TO_LINKS = "mod.is_link = lambda path: False\n"


class SourceTrustTests(InstallerTestCase):
    """What the installer reads from the package ends up in every Claude Code
    session, so it reads nothing through a link: a package whose rule file is
    a link to a private file would have that file copied."""

    CORE = "rules/rigor-core.md"
    PERSONAL = "rules/optional/rigor-personal.example.md"

    def source(self, rel):
        return os.path.join(self.repo, *rel.split("/"))

    def secret(self, content=SECRET):
        path = os.path.join(self.tmp, "private", "id_rsa")
        write_bytes(path, content)
        return path

    def link_source(self, rel, target):
        """Replace a package file by a symlink, as a file of git mode 120000."""
        os.remove(self.source(rel))
        self.symlink_or_skip(target, self.source(rel))

    def link_directory(self, rel, inside=False):
        """Move a package directory elsewhere (outside the package, or to
        another place inside it) and link it back: a junction on Windows (no
        privilege needed), a symlink on the other systems."""
        link = self.source(rel)
        real = os.path.join(self.repo if inside else self.tmp, "elsewhere", os.path.basename(link))
        os.makedirs(os.path.dirname(real), exist_ok=True)
        shutil.move(link, real)
        if os.name == "nt":
            self.junction(real, link)
        else:
            self.symlink_or_skip(real, link, directory=True)
        return real

    def assert_untrusted(self, result, rel, label=None):
        label = (label, result.stdout + result.stderr)
        self.assertEqual(result.returncode, 2, label)
        self.assertIn(rel, result.stderr, label)
        self.assertIn("not trustworthy as it is", result.stderr, label)
        self.assertIn("'git clone' from the original repository", result.stderr, label)
        self.assertIn("Nothing was changed", result.stderr, label)
        self.assertNotIn("Traceback", result.stderr, label)
        self.assertNotIn(SECRET.decode().strip(), result.stdout + result.stderr, label)

    def assert_nothing_holds_the_secret(self):
        for current, _dirs, files in os.walk(self.cfg):
            for name in files:
                self.assertNotIn(SECRET.strip(), read_bytes(os.path.join(current, name)), name)

    def test_symlinked_rule_source_is_refused(self):
        self.link_source(self.CORE, self.secret())
        for args in (["plan"], ["install"], ["install", "--with-personal"], []):
            result = self.run_installer(*args)
            self.assert_untrusted(result, self.CORE, args)
            self.assertIn("is a link, not a regular file", result.stderr, args)
            self.assertEqual(snapshot(self.cfg), {}, args)
        self.assertFalse(os.path.lexists(self.cfg_path("rules", "rigor-core.md")))

    def test_symlinked_rule_source_inside_the_repository_is_refused(self):
        # The link stays inside the package (it could point at .git/config):
        # where it leads does not make it a regular file.
        self.link_source(self.CORE, self.source("rules/rigor-agents.md"))
        for args in (["plan"], ["install"]):
            self.assert_untrusted(self.run_installer(*args), self.CORE, args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def hard_link_source(self, rel, target):
        """Replace a package file by a second name of the file `target`."""
        os.remove(self.source(rel))
        try:
            os.link(target, self.source(rel))
        except (OSError, NotImplementedError, AttributeError) as exc:
            self.skipTest("hard links cannot be created here: %s" % exc)
        if os.lstat(self.source(rel)).st_nlink < 2:
            self.skipTest("this file system does not count the names of a file")

    def test_hard_linked_rule_source_is_refused(self):
        # A hard link is not a symbolic link: the path is a regular file, it
        # resolves to itself inside the package, and its content is a private
        # file's. The number of names is the only thing that shows it.
        self.hard_link_source(self.CORE, self.secret())
        self.assertEqual(read_bytes(self.source(self.CORE)), SECRET)
        for args in (["plan"], ["install"], ["install", "--with-personal"], []):
            result = self.run_installer(*args)
            self.assert_untrusted(result, self.CORE, args)
            self.assertIn("is a hard link (the file has 2 names), not a file of its own", result.stderr, args)
            self.assertEqual(snapshot(self.cfg), {}, args)
        self.assertFalse(os.path.lexists(self.cfg_path("rules", "rigor-core.md")))

    def test_hard_linked_source_inside_the_repository_is_refused(self):
        # Both names are inside the package: where the other name is does not
        # make the file one of its own.
        self.hard_link_source(self.CORE, self.source("rules/rigor-agents.md"))
        for args in (["plan"], ["install"]):
            self.assert_untrusted(self.run_installer(*args), self.CORE, args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def test_hard_linked_version_and_optional_file_are_refused(self):
        self.hard_link_source(self.PERSONAL, self.secret())
        for args in (["plan"], ["install"]):
            self.assert_untrusted(self.run_installer(*args, "--with-personal"), self.PERSONAL, args)
            self.assertEqual(snapshot(self.cfg), {}, args)
        self.ok("plan")  # not asked for, not read
        self.hard_link_source("rules/VERSION", self.secret(b"0.1.0\n"))
        for args in (["plan"], ["install"], ["status"]):
            self.assert_untrusted(self.run_installer(*args), "rules/VERSION", args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def test_source_swapped_for_a_hard_link_after_install_blocks_update(self):
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", b"# agents v2\n")
        self.hard_link_source(self.CORE, self.secret())
        before = snapshot(self.cfg)
        for args in (["update"], ["plan", "update"], ["install"]):
            self.assert_untrusted(self.run_installer(*args), self.CORE, args)
            self.assertEqual(snapshot(self.cfg), before, args)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)
        self.assert_nothing_holds_the_secret()
        # Uninstalling never reads the package, so it is always possible.
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_junction_at_a_rule_source_path_is_refused(self):
        elsewhere = os.path.join(self.tmp, "elsewhere")
        os.makedirs(elsewhere)
        os.remove(self.source(self.CORE))
        self.junction(elsewhere, self.source(self.CORE))
        for args in (["plan"], ["install"]):
            result = self.run_installer(*args)
            self.assert_untrusted(result, self.CORE, args)
            self.assertIn("is a link, not a regular file", result.stderr, args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def test_dangling_symlink_source_is_refused(self):
        self.link_source(self.CORE, os.path.join(self.tmp, "nowhere.md"))
        self.assert_untrusted(self.run_installer("install"), self.CORE)
        self.assertEqual(snapshot(self.cfg), {})

    def test_symlinked_version_is_refused(self):
        # The link leads to a well-formed version: only the link stops it.
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
        self.link_source("rules/VERSION", self.secret(b"0.2.0\n"))
        before = snapshot(self.cfg)
        for args in (["plan"], ["plan", "update"], ["install"], ["update"], ["status"]):
            self.assert_untrusted(self.run_installer(*args), "rules/VERSION", args)
            self.assertEqual(snapshot(self.cfg), before, args)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)

    def optional_directory_linked_elsewhere(self):
        self.link_directory("rules/optional")
        self.assertEqual(read_bytes(self.source(self.PERSONAL)), PERSONAL_EXAMPLE)
        for args in (["plan"], ["install"]):
            self.assert_untrusted(self.run_installer(*args, "--with-personal"), self.PERSONAL, args)
            self.assertEqual(snapshot(self.cfg), {}, args)
        # Not asked for, not read: the rest of the package is still fine.
        self.ok("plan")

    @unittest.skipUnless(os.name == "posix", "symlinked directories; Windows has the junction test")
    def test_symlinked_optional_directory_is_refused(self):
        self.optional_directory_linked_elsewhere()

    @unittest.skipUnless(os.name == "nt", "junctions exist only on Windows")
    def test_junction_at_the_optional_directory_is_refused(self):
        self.optional_directory_linked_elsewhere()

    def test_linked_optional_directory_inside_the_repository_is_refused(self):
        # Every directory between the package root and the file is a real
        # one, wherever a link in its place leads.
        self.link_directory("rules/optional", inside=True)
        for args in (["plan"], ["install"]):
            result = self.run_installer(*args, "--with-personal")
            self.assert_untrusted(result, self.PERSONAL, args)
            self.assertIn("is behind a link", result.stderr, args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def test_source_whose_real_path_is_outside_the_repository_is_refused(self):
        # Second line of defence: even a link that the link test does not
        # recognise is not read when it leads out of the package.
        self.link_directory("rules/optional")
        for args in (["plan"], ["install"]):
            result = self.run_installer(*args, "--with-personal", patch=BLIND_TO_LINKS)
            self.assert_untrusted(result, self.PERSONAL, args)
            self.assertIn("outside the repository", result.stderr, args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def test_source_swapped_for_a_symlink_after_install_blocks_update(self):
        self.ok("install")
        self.set_repo("0.2.0", b"# core v2\n", b"# agents v2\n")
        self.link_source(self.CORE, self.secret())
        before = snapshot(self.cfg)
        for args in (["update"], ["plan", "update"], ["install"]):
            self.assert_untrusted(self.run_installer(*args), self.CORE, args)
            self.assertEqual(snapshot(self.cfg), before, args)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-agents.md")), AGENTS_V1)
        self.assertEqual(self.manifest()["version"], "0.1.0")
        self.assert_nothing_holds_the_secret()

    def test_oversized_source_is_refused(self):
        limit = 1024 * 1024
        self.set_repo("0.1.0", b"x" * limit, AGENTS_V1)
        self.ok("plan")  # exactly the limit is still read
        self.set_repo("0.1.0", b"x" * (limit + 1), AGENTS_V1)
        for args in (["plan"], ["install"]):
            self.assert_untrusted(self.run_installer(*args), self.CORE, args)
            self.assertEqual(snapshot(self.cfg), {}, args)
        self.set_repo("0.1.0", CORE_V1, AGENTS_V1)
        write_bytes(self.source("rules/VERSION"), b"0.1.0\n" + b"\n" * limit)
        for args in (["plan"], ["install"], ["status"]):
            self.assert_untrusted(self.run_installer(*args), "rules/VERSION", args)
            self.assertEqual(snapshot(self.cfg), {}, args)

    def test_source_that_is_not_a_file_is_refused(self):
        os.remove(self.source(self.CORE))
        os.makedirs(self.source(self.CORE))
        self.assert_untrusted(self.run_installer("install"), self.CORE)
        self.assertEqual(snapshot(self.cfg), {})

    def test_uninstall_works_on_a_tree_with_a_symlinked_source(self):
        # Uninstalling never reads the package, so it is always possible.
        self.ok("install", "--with-personal")
        self.link_source(self.CORE, self.secret())
        self.link_source("rules/VERSION", self.secret())
        self.assert_untrusted(self.run_installer("update"), "rules/VERSION")
        self.ok("plan", "uninstall")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})

    def test_linked_rules_directory_stops_everything_but_uninstall(self):
        # The whole rules directory of the package is a link (a junction on
        # Windows): nothing is read through it, and uninstall does not care.
        self.ok("install")
        real = self.link_directory("rules")
        write_bytes(os.path.join(real, "rigor-core.md"), SECRET)
        before = snapshot(self.cfg)
        for args in (["plan"], ["plan", "update"], ["install"], ["update"], ["status"]):
            self.assert_untrusted(self.run_installer(*args), "rules/VERSION", args)
            self.assertEqual(snapshot(self.cfg), before, args)
        self.assert_nothing_holds_the_secret()
        self.ok("plan", "uninstall")
        self.ok("uninstall")
        self.assertEqual(snapshot(self.cfg), {})


NOTICE_MARK = "user-level CLAUDE.md"
NOTICE_HELPER = "print_user_claude_md_notice"


class UserClaudeMdNoticeTests(InstallerTestCase):
    """The installer tells the person that their own CLAUDE.md exists, and
    does nothing else with it."""

    # In an order that works from an empty config directory.
    NOTICED = (["plan"], ["plan", "install"], ["install"], ["plan", "update"], ["update"], ["status"])
    SILENT = (["plan", "uninstall"], ["uninstall"])

    def user_claude_md(self):
        return self.cfg_path("CLAUDE.md")

    def notice_lines(self, result):
        return [line for line in result.stdout.splitlines() if NOTICE_MARK in line]

    def assert_noticed(self, result, label):
        lines = result.stdout.splitlines()
        self.assertEqual(len(self.notice_lines(result)), 1, (label, result.stdout))
        self.assertIn(NOTICE_MARK, lines[-1], (label, "the note comes after the normal output"))
        for phrase in (
            "Claude Code loads it together with the rigor rules",
            "has not read or changed it",
            'README section "Your CLAUDE.md"',
        ):
            self.assertIn(phrase, lines[-1], label)

    def assert_silent(self, result, label):
        self.assertNotIn("CLAUDE.md", result.stdout + result.stderr, label)

    def test_notice_is_the_only_difference_the_file_makes(self):
        # Same command, same state, with and without the file: same exit
        # code, same output, plus one closing line when the file exists.
        self.ok("install")
        for args in self.NOTICED + (["plan", "uninstall"],):
            write_bytes(self.user_claude_md(), b"my own instructions\n")
            with_file = self.run_installer(*args)
            os.unlink(self.user_claude_md())
            without = self.run_installer(*args)
            self.assertEqual(with_file.returncode, without.returncode, args)
            self.assertEqual(with_file.returncode, 0, (args, with_file.stderr))
            self.assertEqual(with_file.stderr, without.stderr, args)
            self.assert_silent(without, args)
            if args == ["plan", "uninstall"]:
                self.assertEqual(with_file.stdout, without.stdout, args)
                continue
            self.assert_noticed(with_file, args)
            self.assertEqual(with_file.stdout.splitlines()[:-1], without.stdout.splitlines(), args)

    def test_notice_on_a_first_install_and_none_without_the_file(self):
        for present in (False, True):
            if present:
                write_bytes(self.user_claude_md(), b"my own instructions\n")
            for args in (["plan"], ["plan", "install"], ["status"], ["install"], ["plan", "update"], ["update"], ["status"]):
                result = self.ok(*args)
                if present:
                    self.assert_noticed(result, args)
                else:
                    self.assert_silent(result, args)
            self.ok("uninstall")

    def test_notice_does_not_change_the_exit_code_of_a_plan_that_would_stop(self):
        # 'plan update' with nothing installed exits 2 and a conflict exits 3,
        # with the file as without it; a plan is complete output, so it ends
        # with the note.
        write_bytes(self.cfg_path("rules", "rigor-core.md"), b"not ours\n")
        for args, code in ((["plan", "update"], 2), (["plan", "install"], 3)):
            self.assertEqual(self.run_installer(*args).returncode, code, args)
            write_bytes(self.user_claude_md(), b"my own instructions\n")
            result = self.run_installer(*args)
            self.assertEqual(result.returncode, code, args)
            self.assert_noticed(result, args)
            os.unlink(self.user_claude_md())

    def test_uninstall_and_plan_uninstall_say_nothing_about_it(self):
        write_bytes(self.user_claude_md(), b"my own instructions\n")
        for installed in (False, True):
            if installed:
                self.ok("install")
            for args in self.SILENT:
                self.assert_silent(self.ok(*args), (installed, args))

    def test_any_kind_of_entry_counts_and_is_only_tested_for_existence(self):
        # A directory cannot be opened as a file: a run that tried would fail.
        os.mkdir(self.user_claude_md())
        for args in self.NOTICED:
            self.assert_noticed(self.ok(*args), args)
        for args in self.SILENT:
            self.assert_silent(self.ok(*args), args)
        self.assertEqual(os.listdir(self.user_claude_md()), [])

    def test_dangling_symlink_counts_and_is_not_followed(self):
        target = os.path.join(self.tmp, "nowhere.md")
        self.symlink_or_skip(target, self.user_claude_md())
        for args in self.NOTICED:
            self.assert_noticed(self.ok(*args), args)
        self.ok("uninstall")
        self.assertTrue(os.path.islink(self.user_claude_md()))
        self.assertFalse(os.path.lexists(target))

    def test_file_is_untouched_by_a_full_cycle(self):
        content = b"# mine\r\n\xff\x00 not even UTF-8\n"
        path = self.user_claude_md()
        write_bytes(path, content)
        os.utime(path, (1000000000, 1000000000))
        before = os.stat(path)

        def check(label):
            after = os.stat(path)
            self.assertEqual(read_bytes(path), content, label)
            self.assertEqual(after.st_mtime_ns, before.st_mtime_ns, label)
            self.assertEqual(after.st_size, before.st_size, label)
            self.assertEqual(stat.S_IMODE(after.st_mode), stat.S_IMODE(before.st_mode), label)

        for args in (["plan"], ["install", "--with-personal"], ["status"], ["plan", "update"]):
            self.ok(*args)
            check(args)
        self.set_repo("0.2.0", b"# core rules v2\n", AGENTS_V1)
        for args in (["update"], ["plan", "uninstall"], ["uninstall"]):
            self.ok(*args)
            check(args)
        self.assertEqual(sorted(os.listdir(self.cfg)), ["CLAUDE.md"])

    def test_intent_installer_never_opens_user_claude_md(self):
        """Decision: the person's CLAUDE.md is theirs. The installer may ask
        whether it exists, to print a note, and nothing else: it never opens,
        reads, follows or changes it.

        Pinned on the source of install.py, with ``ast``:

        * a string constant that names the file (it contains ``CLAUDE.md``,
          in any case, and no white space, so it is a path piece and not
          message text) appears exactly once in the whole module, as the
          literal ``"CLAUDE.md"``;
        * that literal is an argument of ``os.path.join(...)``, and that call
          is the only argument of ``os.path.lexists(...)``, so the path is
          never bound to a name that something else could receive;
        * this happens inside the notice helper, and the helper calls nothing
          but ``os.path.lexists``, ``os.path.join`` and ``say``.

        Message text (constants with white space) may mention the file
        anywhere. A path assembled from pieces such as ``"CLAUDE" + ".md"``
        would escape this check; test_file_is_untouched_by_a_full_cycle and
        test_any_kind_of_entry_counts_and_is_only_tested_for_existence cover
        the behaviour.
        """
        with open(INSTALLER, "r", encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        parents = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node

        def dotted(node):
            parts = []
            while isinstance(node, ast.Attribute):
                parts.append(node.attr)
                node = node.value
            if not isinstance(node, ast.Name):
                return None
            return ".".join(reversed(parts + [node.id]))

        def called(node):
            return dotted(node.func) if isinstance(node, ast.Call) else None

        helpers = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == NOTICE_HELPER]
        self.assertEqual(len(helpers), 1, "install.py must define %s exactly once" % NOTICE_HELPER)
        inside_helper = set(ast.walk(helpers[0]))

        names = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(node.value, (str, bytes)):
                continue
            text = node.value if isinstance(node.value, str) else node.value.decode("latin-1")
            if "claude.md" in text.lower() and not re.search(r"\s", text):
                names.append(node)
        self.assertEqual(
            [node.value for node in names],
            ["CLAUDE.md"],
            "the file name may appear once, in the existence test; lines %s" % [node.lineno for node in names],
        )
        name = names[0]
        self.assertIn(name, inside_helper, "line %d: outside %s" % (name.lineno, NOTICE_HELPER))
        join = parents[name]
        self.assertEqual(called(join), "os.path.join", "line %d" % name.lineno)
        self.assertIn(name, join.args)
        test = parents[join]
        self.assertEqual(called(test), "os.path.lexists", "line %d: only existence may be tested" % name.lineno)
        self.assertEqual((test.args, test.keywords), ([join], []))

        calls = sorted(set(str(called(node)) for node in inside_helper if isinstance(node, ast.Call)))
        self.assertEqual(calls, ["os.path.join", "os.path.lexists", "say"])


class PlatformTests(InstallerTestCase):
    def test_output_survives_a_config_path_the_encoding_cannot_print(self):
        self.cfg = os.path.join(self.tmp, "config-日本")
        env = {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0", "CLAUDE_CONFIG_DIR": self.cfg}
        for args in (["plan"], ["install"], ["status"], ["plan", "uninstall"]):
            result = self.run_installer(*args, extra_env=env)
            self.assertEqual(result.returncode, 0, (args, result.stdout + result.stderr))
            self.assertIn("config-\\u65e5\\u672c", result.stdout, args)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), CORE_V1)
        # Errors go through the same encoding.
        write_bytes(self.cfg_path("rigor-install.json"), b"{not json")
        result = self.run_installer("uninstall", extra_env=env)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("config-\\u65e5\\u672c", result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    @unittest.skipUnless(os.name == "posix", "permission bits are a POSIX concept")
    def test_new_files_get_normal_permissions(self):
        probe = os.path.join(self.tmp, "probe")
        os.close(os.open(probe, os.O_WRONLY | os.O_CREAT, 0o600))
        if stat.S_IMODE(os.stat(probe).st_mode) != 0o600:
            self.skipTest("this file system does not keep permission bits")

        def modes():
            names = ("rigor-install.json", "rules/rigor-core.md", "rules/rigor-agents.md")
            return {name: oct(stat.S_IMODE(os.stat(self.cfg_path(*name.split("/"))).st_mode)) for name in names}

        for umask, expected in ((0o022, "0o644"), (0o027, "0o640")):
            previous = os.umask(umask)
            try:
                self.ok("install")
            finally:
                os.umask(previous)
            self.assertEqual(set(modes().values()), {expected}, modes())
            self.ok("uninstall")

        # A replaced file keeps the permissions its owner gave it.
        previous = os.umask(0o022)
        try:
            self.ok("install")
            os.chmod(self.cfg_path("rules", "rigor-core.md"), 0o600)
            self.set_repo("0.2.0", b"# core v2\n", AGENTS_V1)
            self.ok("update")
        finally:
            os.umask(previous)
        self.assertEqual(read_bytes(self.cfg_path("rules", "rigor-core.md")), b"# core v2\n")
        self.assertEqual(modes()["rules/rigor-core.md"], "0o600")
        self.assertEqual(modes()["rigor-install.json"], "0o644")


if __name__ == "__main__":
    unittest.main()
