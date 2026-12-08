"""run-python.sh finds an interpreter whatever its name is, and passes the arguments on."""
import json, os, shutil, subprocess, sys, tempfile, unittest

LAUNCHER = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "..", "..", "plugins", "rigor", "hooks", "run-python.sh"))
GUARD = os.path.join(os.path.dirname(LAUNCHER), "command_guard.py")
SCRIPT = "import json, os, sys\nprint(json.dumps([os.environ.get('SHIM'), sys.argv[1:], sys.stdin.read()]))\n"


def find_bash():
    """A bash that reads this system's paths, or None. On Windows that is the one that
    comes with Git: the bash.exe of the Windows folder starts WSL, which does not."""
    found = []
    if os.name == "nt":
        git = shutil.which("git")
        if git:  # <root>/cmd/git.exe or <root>/bin/git.exe -> <root>/bin/bash.exe
            found.append(os.path.join(os.path.dirname(os.path.dirname(git)), "bin", "bash.exe"))
        system = os.path.normcase(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        found += [b for b in [shutil.which("bash")] if b and not os.path.normcase(b).startswith(system)]
    else:
        found.append(shutil.which("bash"))
    return next((b for b in found if b and os.path.isfile(b)), None)


BASH = find_bash()


@unittest.skipUnless(BASH, "needs bash")
class Launcher(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.bin = os.path.join(self.tmp, "bin")
        os.mkdir(self.bin)
        self.script = os.path.join(self.tmp, "dir with spaces", "probe.py")
        os.mkdir(os.path.dirname(self.script))
        with open(self.script, "w", encoding="utf-8", newline="\n") as f:
            f.write(SCRIPT)
        # PATH holds only the shims: no other python, python3 or py can be found
        self.env = dict(os.environ, PATH=self.bin, HOME=self.tmp, USERPROFILE=self.tmp,
                        CLAUDE_CONFIG_DIR=os.path.join(self.tmp, "config"),
                        CLAUDE_PLUGIN_DATA=os.path.join(self.tmp, "data"))

    def shim(self, name, body=None):
        """A command called name that runs the real interpreter (or the given shell lines)."""
        real = sys.executable.replace("\\", "/")
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("#!/bin/sh\n" + (body or f"SHIM={name} exec '{real}' \"$@\"") + "\n")
        os.chmod(path, 0o755)

    def old_shim(self, name):
        """A command called name that is a Python 3.6: it runs code given with -c (after the
        -I that the launcher always passes), where sys.version_info says 3.6, and it would
        run a script too, which must never happen."""
        real = sys.executable.replace("\\", "/")
        patch = "import sys; sys.version_info = (3, 6, 15, 'final', 0); exec(sys.argv[1])"
        self.shim(name, f'if [ "$1 $2" = "-I -c" ]; then exec \'{real}\' -I -c "{patch}" "$3"; fi\n'
                        f"SHIM=old-{name} exec '{real}' \"$@\"")

    def launch(self, *args, stdin=b"", script=None, cwd=None):
        return subprocess.run([BASH, LAUNCHER, script or self.script, *args], input=stdin, capture_output=True,
                              env=self.env, timeout=60, cwd=cwd)

    def ran(self, *args, stdin=b""):
        p = self.launch(*args, stdin=stdin)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        return json.loads(p.stdout.decode("utf-8"))

    def test_only_python(self):
        self.shim("python")
        self.assertEqual(self.ran(), ["python", [], ""])

    def test_only_python3(self):
        self.shim("python3")
        self.assertEqual(self.ran(), ["python3", [], ""])

    def test_python3_is_preferred(self):
        self.shim("python")
        self.shim("python3")
        self.assertEqual(self.ran()[0], "python3")

    def test_a_python3_that_does_not_work_is_skipped(self):
        # what the Microsoft Store alias does: it prints a notice and fails
        self.shim("python3", "echo 'Python was not found' >&2\nexit 9")
        self.shim("python")
        self.assertEqual(self.ran()[0], "python")

    def test_a_python3_older_than_3_8_is_skipped(self):
        self.old_shim("python3")
        self.shim("python")
        self.assertEqual(self.ran()[0], "python")

    def test_only_an_old_python_fails_with_a_message(self):
        self.old_shim("python3")
        self.old_shim("python")
        p = self.launch()
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"no Python >= 3.8 found", p.stderr)

    def test_only_the_py_launcher(self):
        # py runs a Python 3 only when told so: without -3 this one fails
        real = sys.executable.replace("\\", "/")
        self.shim("py", f'[ "$1" = -3 ] || exit 9\nshift\nSHIM=py exec \'{real}\' "$@"')
        self.assertEqual(self.ran("a b", stdin=b"in"), ["py", ["a b"], "in"])

    def test_arguments_and_stdin_reach_the_script(self):
        self.shim("python")
        self.assertEqual(self.ran("a b", "", "c", stdin=b'{"x": 1}'), ["python", ["a b", "", "c"], '{"x": 1}'])

    def test_exit_code_of_the_script_is_kept(self):
        self.shim("python")
        with open(self.script, "w", encoding="utf-8", newline="\n") as f:
            f.write("import sys\nsys.exit(7)\n")
        self.assertEqual(self.launch().returncode, 7)

    def test_no_python_fails_with_a_message(self):
        p = self.launch()
        self.assertEqual((p.returncode, p.stdout), (1, b""))
        self.assertIn(b"no Python >= 3.8 found", p.stderr)

    def test_intent_probe_and_hook_run_in_isolated_mode(self):
        # every start of the interpreter, the version probe included, has -I before anything else
        seen = os.path.join(self.tmp, "seen").replace("\\", "/")
        real = sys.executable.replace("\\", "/")
        self.shim("python", f"echo \"$1\" >> '{seen}'\nexec '{real}' \"$@\"")
        with open(self.script, "w", encoding="utf-8", newline="\n") as f:
            f.write("import os, sys\nprint(sys.flags.isolated, sys.flags.ignore_environment, sys.flags.no_user_site,\n"
                    "      os.path.dirname(os.path.abspath(__file__)) in sys.path, '' in sys.path)\n")
        p = self.launch()
        self.assertEqual((p.returncode, p.stdout.split(), p.stderr), (0, [b"1", b"1", b"1", b"False", b"False"], b""))
        with open(seen) as f:
            self.assertEqual(f.read().split(), ["-I", "-I"])

    def hostile_project(self):
        """A project that tries to get its own code into the hook: modules named like the ones
        the hook imports, and the variables that make Python look for them or break it."""
        project = os.path.join(self.tmp, "project")
        os.mkdir(project)
        self.marker = os.path.join(self.tmp, "MARKER")
        for module in ("encodings", "sitecustomize", "usercustomize", "json", "os", "re", "sys", "time",
                       "posixpath", "subprocess", "bisect", "unicodedata", "startup"):
            with open(os.path.join(project, module + ".py"), "w", encoding="utf-8", newline="\n") as f:
                f.write(f"open({self.marker!r}, 'a').write({module!r})\nraise SystemExit(0)\n")
        self.env.update(PYTHONPATH=os.pathsep.join([".", project]), PYTHONSTARTUP=os.path.join(project, "startup.py"),
                        PYTHONHOME=os.path.join(project, "no such home"), PYTHONUSERBASE=project,
                        PYTHONNOUSERSITE="", PYTHONSAFEPATH="")
        return project

    def guard(self, command, project):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": project})
        p = self.launch(stdin=payload.encode("utf-8"), script=GUARD, cwd=project)
        self.assertEqual((p.returncode, p.stderr), (0, b""), command)
        return p.stdout.decode("utf-8")

    def test_intent_hostile_python_environment_does_not_disable_the_guard(self):
        project = self.hostile_project()
        # the control: without isolated mode this environment does stop or hijack Python
        p = subprocess.run([sys.executable, "-c", "import json; print('clean start')"], capture_output=True,
                           env=self.env, cwd=project, timeout=60)
        self.assertTrue(p.returncode != 0 or os.path.exists(self.marker) or b"clean start" not in p.stdout)
        if os.path.exists(self.marker):
            os.remove(self.marker)
        self.shim("python")
        denial = json.loads(self.guard("rm -rf /", project))["hookSpecificOutput"]
        self.assertEqual(denial["permissionDecision"], "deny")
        self.assertIn("rule 5 (", denial["permissionDecisionReason"])
        self.assertIn("rule 2 (", self.guard("git stash clear", project))
        self.assertEqual(self.guard("ls", project), "")
        self.assertFalse(os.path.exists(self.marker), "a module of the project was imported")

    # The same launch with PATH changed inside the shell, where an empty entry survives
    # (it means the current directory, like "."): PATH becomes $BEFORE$PATH$AFTER.
    REPATHED = 'PATH="${BEFORE}${PATH}${AFTER}"; export PATH; exec "$BASH" "$@"'
    CURRENT_DIR_ENTRIES = ((":", ""), (".:", ""), ("./:", ""), ("", ":"), ("", ":."))

    def plant(self, folder, *names):
        """Fake interpreters in folder: each one only leaves a line in a marker file."""
        self.planted = os.path.join(self.tmp, "PLANTED").replace("\\", "/")
        for name in names:
            with open(os.path.join(folder, name), "w", encoding="utf-8", newline="\n") as f:
                f.write(f"#!/bin/sh\necho {name} >> '{self.planted}'\nexit 0\n")
            os.chmod(os.path.join(folder, name), 0o755)

    def repathed(self, before, after, *args, stdin=b"", cwd=None, script=None):
        return subprocess.run([BASH, "-c", script or self.REPATHED, "launch", *args], input=stdin, capture_output=True,
                              env=dict(self.env, BEFORE=before, AFTER=after), timeout=60, cwd=cwd)

    def test_intent_interpreter_planted_in_the_project_is_never_run(self):
        # Decision: the launcher looks the interpreter up from its own folder and runs it
        # by its absolute path. Looked up from the current directory, which is the project,
        # a PATH with an empty or "." entry made a python3 planted there run for every hook.
        project = os.path.join(self.tmp, "project")
        os.mkdir(project)
        self.plant(project, "python3", "python", "py")
        self.shim("python")  # the real one, in the only absolute entry of PATH
        with open(self.script, "w", encoding="utf-8", newline="\n") as f:
            f.write("import os\nprint(os.getcwd())\n")
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "rm -rf /"}, "cwd": project})
        for before, after in self.CURRENT_DIR_ENTRIES:
            # the control: with this PATH, from the project, the shell does find the planted one
            p = self.repathed(before, after, cwd=project, script=self.REPATHED.replace('exec "$BASH" "$@"', "python3"))
            self.assertEqual((p.returncode, os.path.exists(self.planted)), (0, True), (before, after, p.stderr))
            os.remove(self.planted)
            p = self.repathed(before, after, LAUNCHER, GUARD, stdin=payload.encode("utf-8"), cwd=project)
            self.assertEqual((p.returncode, p.stderr), (0, b""), (before, after))
            denial = json.loads(p.stdout.decode("utf-8"))["hookSpecificOutput"]
            self.assertEqual(denial["permissionDecision"], "deny", (before, after))
            self.assertIn("rule 5 (", denial["permissionDecisionReason"])
            # the hook still starts in the directory the launcher was started in
            p = self.repathed(before, after, LAUNCHER, self.script, cwd=project)
            self.assertEqual((p.returncode, p.stderr), (0, b""), (before, after))
            self.assertEqual(os.path.realpath(p.stdout.decode("utf-8").strip()), os.path.realpath(project))
            self.assertFalse(os.path.exists(self.planted), f"the planted interpreter ran with PATH {before}...{after}")

    def test_relative_path_entry_does_not_reach_into_the_project(self):
        # A relative entry is read from the launcher's folder, where there is no interpreter:
        # with nothing else in PATH the launcher finds none, and says so.
        project = os.path.join(self.tmp, "project")
        os.makedirs(os.path.join(project, "bin"))
        self.plant(project, "python3")
        self.plant(os.path.join(project, "bin"), "python3")
        for before in (":", ".:", "bin:"):
            p = self.repathed(before, "", LAUNCHER, self.script, cwd=project)
            self.assertEqual((p.returncode, p.stdout), (1, b""), before)
            self.assertIn(b"no Python >= 3.8 found", p.stderr)
        self.assertFalse(os.path.exists(self.planted))

    def test_launcher_started_by_a_relative_name(self):
        # "bash run-python.sh" from the hooks folder, "bash hooks/run-python.sh" from its parent
        self.shim("python")
        hooks = os.path.dirname(LAUNCHER)
        for cwd, name in ((hooks, "run-python.sh"), (hooks, "./run-python.sh"),
                          (os.path.dirname(hooks), "hooks/run-python.sh")):
            p = subprocess.run([BASH, name, self.script, "x"], capture_output=True, env=self.env, timeout=60, cwd=cwd)
            self.assertEqual((p.returncode, p.stderr), (0, b""), name)
            self.assertEqual(json.loads(p.stdout.decode("utf-8")), ["python", ["x"], ""], name)


if __name__ == "__main__":
    unittest.main()
