"""The command guard answers before the timeout hooks.json gives it, whatever the analysis does.

Nothing here depends on how fast the machine is: an analysis that has to be late never ends,
and one that has to be in time meets a deadline that does not come."""
import io, json, os, shutil, subprocess, sys, tempfile, threading, unittest
from unittest import mock

HOOKS = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "..", "..", "plugins", "rigor", "hooks"))
HOOK = os.path.join(HOOKS, "command_guard.py")
sys.dont_write_bytecode = True  # importing the hook must not leave a __pycache__
sys.path[:0] = [HOOKS, os.path.dirname(os.path.abspath(__file__))]
import command_guard
from test_launcher import find_bash

TIMEOUT = 60  # seconds: a hook that does not answer fails the test instead of blocking the suite
ASKED = ("command_guard rule 8 (the command could not be analysed: the analysis ran out of time). "
         "The guard has not checked it against its rules: read the whole command before you confirm.")
DENIED = ("Blocked by command_guard rule 8 (the command could not be analysed: the analysis ran out of time). "
          "In this permission mode nobody is asked to confirm it, so the guard denies it. The person can run it "
          "themselves (in Claude Code: a prompt line starting with `!`).")
MODES = dict.fromkeys(("default", "acceptEdits", "plan", "auto", "dontAsk"), ("ask", ASKED))
MODES.update(dict.fromkeys(("bypassPermissions", "futureMode", None), ("deny", DENIED)))
# Edits made to a copy of the guard, each on text that is there exactly once.
SOON = ("\nANSWER_BY = 5.0\n", "\nANSWER_BY = 0.2\n")
NEVER = ("\nANSWER_BY = 5.0\n", "\nANSWER_BY = 3600.0\n")
READ = "            commands = split(drop_heredocs(command, ps), ps)\n"  # where the analysis begins
ENDLESS = (READ, "            while True:\n                pass\n")
# The deadline comes when the code under test says so, and not before.
WHEN_TOLD = ("    time.sleep(seconds)\n", "    while 'now' not in CALL:\n        time.sleep(0.01)\n")


class Ended(BaseException):
    """What os._exit does in these tests, where the process is the one that runs them."""


class Deadline(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="deadline-")
        self.addCleanup(shutil.rmtree, self.home, ignore_errors=True)
        self.env = dict(os.environ, CLAUDE_CONFIG_DIR=self.home, CLAUDE_PLUGIN_DATA=os.path.join(self.home, "data"))
        command_guard.CALL.clear()
        self.addCleanup(command_guard.CALL.clear)

    # -- the hook as a process ------------------------------------------------------------

    def guard(self, *edits):
        """The path of a copy of the guard with these edits made."""
        with open(HOOK, encoding="utf-8", newline="") as f:
            source = f.read()
        for old, new in edits:
            self.assertEqual(source.count(old), 1, old)
            source = source.replace(old, new)
        path = os.path.join(tempfile.mkdtemp(dir=self.home), "command_guard.py")
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(source)
        return path

    def process(self, guard, command="git status", mode="default", launcher=()):
        """(decision, reason) the process gave, ("", "") when it said nothing."""
        payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "C:\\work\\proj"}
        if mode is not None:
            payload["permission_mode"] = mode
        p = subprocess.run([*(launcher or [sys.executable, "-I"]), guard], input=json.dumps(payload).encode("utf-8"),
                           capture_output=True, env=self.env, timeout=TIMEOUT)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        if not p.stdout:
            return "", ""
        spec = json.loads(p.stdout.decode("utf-8"))["hookSpecificOutput"]  # one whole answer and nothing after it
        self.assertEqual((set(spec), spec["hookEventName"]),
                         ({"hookEventName", "permissionDecision", "permissionDecisionReason"}, "PreToolUse"))
        return spec["permissionDecision"], spec["permissionDecisionReason"]

    def records(self):
        path = os.path.join(self.home, "data", "logs", command_guard.LOG_NAME)
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_intent_the_guard_answers_before_its_timeout(self):
        # Decision: Claude Code runs the command when the hook is late, so the guard has a
        # deadline of its own, with at least half of the hook's timeout left for what its
        # clock does not see (the launcher, Python starting) and for a busy machine.
        with open(os.path.join(HOOKS, "hooks.json"), encoding="utf-8") as f:
            declared = [hook["timeout"] for group in json.load(f)["hooks"]["PreToolUse"] for hook in group["hooks"]
                        if "command_guard.py" in hook["command"]]
        self.assertEqual(len(declared), 1)
        self.assertGreater(command_guard.ANSWER_BY, 0)
        self.assertLessEqual(command_guard.ANSWER_BY, declared[0] / 2)

    def test_intent_a_command_not_analysed_in_time_is_never_silent(self):
        # Decision: an analysis that does not end, for whatever reason, is answered with rule
        # 8 from outside of it: it is not asked to stop, nor has to look at a clock.
        guard = self.guard(SOON, ENDLESS)
        for mode, answer in MODES.items():
            self.assertEqual(self.process(guard, mode=mode), answer, mode)
        self.assertEqual([(r["decision"], r["rule"], r["reason"], r["command"]) for r in self.records()],
                         [(*answer[:1], 8, answer[1], "git status") for answer in MODES.values()])

    def test_scenario_the_launcher_and_an_analysis_that_never_ends(self):
        bash = find_bash()
        if not bash:
            self.skipTest("no bash")
        guard = self.guard(SOON, ENDLESS)
        launcher = [bash, os.path.join(HOOKS, "run-python.sh")]
        self.assertEqual(self.process(guard, "git push --force", launcher=launcher), ("ask", ASKED))
        self.assertEqual([r["decision"] for r in self.records()], ["ask"])
        # the same hook, when the analysis does end
        self.assertEqual(self.process(HOOK, launcher=launcher), ("", ""))
        self.assertEqual(self.process(HOOK, "git push --force", launcher=launcher)[0], "deny")

    def test_an_analysis_in_time_is_answered_as_without_a_deadline(self):
        guard = self.guard(NEVER)
        self.assertEqual(self.process(guard), ("", ""))
        for command, decision, rule in (("git push --force", "deny", "Blocked by command_guard rule 3 ("),
                                        ("git reset --hard", "ask", "command_guard rule 2 ("),
                                        ("gh pr merge 1", "ask", "command_guard rule 9 ("),
                                        ("a" * 100_001, "ask", "command_guard rule 8 (")):
            found, reason = self.process(guard, command)
            self.assertEqual((found, reason[:len(rule)]), (decision, rule))
        self.assertEqual([r["rule"] for r in self.records()], [3, 2, 9, 8])

    def test_a_denial_found_before_the_deadline_wins(self):
        # the deadline comes when the right to answer is taken and nothing is written yet
        late = ("    claim()\n    give(decision, rule, reason)\n",
                "    claim()\n    CALL['now'] = True\n    time.sleep(1)\n    give(decision, rule, reason)\n")
        decision, reason = self.process(self.guard(WHEN_TOLD, late), "git push --force")
        self.assertEqual((decision, reason[:33]), ("deny", "Blocked by command_guard rule 3 ("))
        self.assertEqual([r["rule"] for r in self.records()], [3])

    def test_a_command_found_to_be_fine_before_the_deadline_is_not_asked(self):
        # the deadline comes while the process ends
        end = "            os._exit(0)\n\n\nif __name__"
        late = (end, "            CALL['now'] = True\n            time.sleep(1)\n" + end)
        self.assertEqual(self.process(self.guard(WHEN_TOLD, late)), ("", ""))
        self.assertEqual(self.records(), [])

    def test_an_answer_being_written_at_the_deadline_is_waited_for(self):
        # the watchdog has the right to answer and is slow; the analysis ends meanwhile, with
        # nothing to say, with a denial, and with an error outside the analysis
        slow = ("    if lock.acquire(False):\n        try:\n",
                "    if lock.acquire(False):\n        CALL['won'] = True\n        time.sleep(1)\n        try:\n")
        until = (READ, "            while 'won' not in CALL:\n                pass\n" + READ)
        confirming = "        if CALL.get(\"unanalysed\") or CALL.get(\"ask\")"
        fails = (confirming, "        1 / 0\n" + confirming)
        for edits, command in (((), "git status"), ((), "git push --force"), ((fails,), "git status")):
            self.assertEqual(self.process(self.guard(SOON, slow, until, *edits), command), ("ask", ASKED), command)
        self.assertEqual(len(self.records()), 3)

    def test_an_answer_that_cannot_be_written_still_ends_the_process(self):
        broken = ("    sys.stdout.flush()  # the decision is out", "    1 / 0  # the decision is out")
        self.assertEqual(self.process(self.guard(SOON, ENDLESS, broken)), ("", ""))

    def test_without_a_thread_the_analysis_goes_on(self):
        start = "        _thread.start_new_thread("
        none = (start, "        raise RuntimeError(\"can't start new thread\")\n" + start)
        guard = self.guard(SOON, none)
        self.assertEqual(self.process(guard), ("", ""))
        self.assertEqual(self.process(guard, "git push --force")[0], "deny")

    # -- the parts, in this process ---------------------------------------------------------

    def test_intent_importing_the_guard_starts_no_watchdog(self):
        # Decision: only hook(), which the file runs as a program, has a deadline and ends the
        # process. Anything else that calls entry() would be ended by it, with exit code 0: a
        # test run cut short would look like one that passed.
        raw = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push --force"}}).encode("utf-8")
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(raw))), \
                mock.patch.object(sys, "stdout", out), \
                mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": os.path.join(self.home, "none")}), \
                mock.patch.object(command_guard._thread, "start_new_thread") as started, \
                mock.patch.object(command_guard.os, "_exit") as ended, \
                mock.patch.object(command_guard.gc, "disable") as disabled, self.assertRaises(SystemExit):
            command_guard.entry()
        self.assertIn("rule 3 (", out.getvalue())
        self.assertEqual([m.called for m in (started, ended, disabled)], [False] * 3)

    def test_the_watchdog_says_nothing_once_the_right_to_answer_is_taken(self):
        lock = threading.Lock()
        command_guard.CALL["answer"] = lock
        with mock.patch.object(command_guard.time, "sleep", side_effect=Ended):  # it must not wait
            command_guard.claim()
            command_guard.claim()  # a second time changes nothing
        self.assertTrue(lock.locked())
        with mock.patch.object(command_guard, "give") as given, mock.patch.object(command_guard.os, "_exit") as ended:
            command_guard.watch(lock, 0, ("ask", "8", "x"))
        self.assertFalse(given.called or ended.called)

    def test_the_hook_begins_its_clock_and_stops_the_collector_before_the_analysis(self):
        done = mock.Mock()
        done.entry.side_effect = lambda: self.assertIn("began", command_guard.CALL)
        with mock.patch.object(command_guard.gc, "disable", done.disable), \
                mock.patch.object(command_guard, "entry", done.entry), \
                mock.patch.object(command_guard.os, "_exit", done.ended):
            command_guard.hook()
        self.assertEqual(done.mock_calls, [mock.call.disable(), mock.call.entry(), mock.call.ended(0)])

    def test_the_watchdog_answers_and_then_ends_the_process(self):
        done = mock.Mock(**{"ended.side_effect": Ended})
        with mock.patch.object(command_guard, "give", done.given), \
                mock.patch.object(command_guard.os, "_exit", done.ended), self.assertRaises(Ended):
            command_guard.watch(threading.Lock(), 0, ("ask", "8", "x"))
        self.assertEqual(done.mock_calls, [mock.call.given("ask", "8", "x"), mock.call.ended(0)])


if __name__ == "__main__":
    unittest.main()
