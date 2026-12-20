"""The command guard answers before the timeout hooks.json gives it, whatever the analysis does.

An analysis that has to be late never ends, and one that has to be in time meets a deadline that
does not come, so that a slow machine changes no result. The exceptions run the hook as it is, or
bound the time of one match, and are far from their limits."""
import ast, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, unittest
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
# An analysis that never ends, as far as a test can tell: it does end after TIMEOUT, so that a
# hook that a failed test leaves behind does not keep a processor busy for ever.
ENDLESS = (READ, "            end = time.monotonic() + 90\n            while time.monotonic() < end:\n"
                 "                pass\n")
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

    def process(self, guard, command="git status", mode="default", launcher=(), tool="Bash"):
        """(decision, reason) the process gave, ("", "") when it said nothing."""
        payload = {"tool_name": tool, "tool_input": {"command": command}, "cwd": "C:\\work\\proj"}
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
        # Decision: hooks.json lets the command go on when the hook is late, so the guard has a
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
        self.assertEqual(self.process(guard, tool="PowerShell"), ("ask", ASKED))
        self.assertEqual([(r["decision"], r["rule"], r["reason"], r["command"]) for r in self.records()],
                         [(*answer[:1], 8, answer[1], "git status") for answer in [*MODES.values(), ("ask", ASKED)]])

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
        until = (READ, "            end = time.monotonic() + 90\n"
                       "            while 'won' not in CALL and time.monotonic() < end:\n                pass\n" + READ)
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

    def test_a_long_run_of_backslashes_does_not_hold_the_watchdog(self):
        # One call of the interpreter that takes long lets no other thread run. Two regular
        # expressions took 35 seconds in one call on these, and the hook said nothing in its
        # 10 seconds, so nobody would have been asked about the merge (rule 9).
        run = "\\" * 99_000
        for command in ("gh pr merge 1; cmd /c 'echo \"" + run + "x'", "gh pr merge 1; cmd /c 'a &' '" + run + " x'"):
            for tool in ("Bash", "PowerShell"):
                decision, reason = self.process(HOOK, command, tool=tool)
                self.assertEqual(decision, "ask", (command[:40], tool))
                self.assertNotIn("ran out of time", reason, (command[:40], tool))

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

    def test_the_clock_starts_when_the_guard_does(self):
        # what was spent before the analysis (reading the input) counts, and the wait is never negative
        for spent, left in ((0, 5.0), (2, 3.0), (5, 0.0), (7, 0.0)):
            command_guard.CALL.clear()
            command_guard.CALL["began"] = 100.0
            with mock.patch.object(command_guard.time, "monotonic", return_value=100.0 + spent), \
                    mock.patch.object(command_guard, "ANSWER_BY", 5.0), \
                    mock.patch.object(command_guard._thread, "start_new_thread") as started:
                command_guard.start_watch()
            (function, (lock, seconds, answer)), _ = started.call_args
            self.assertEqual((function, seconds, answer[0]), (command_guard.watch, left, "deny"), spent)
            self.assertIs(command_guard.CALL["answer"], lock)

    def applied(self):
        """Every regular expression the guard applies to text, with the method it uses, as
        (pattern, method): the ones written in the call, those of a constant, and those the
        module holds in any other way, however deep in its collections, as a search."""
        with open(HOOK, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        methods, found = ("search", "match", "fullmatch", "sub", "split", "finditer", "findall"), set()
        unread, compiled = [], 0
        for call in ast.walk(tree):
            compiled += isinstance(call, ast.Call) and ast.dump(call.func).startswith(
                "Attribute(value=Name(id='re', ctx=Load()), attr='compile'")
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in methods):
                continue
            method, held = call.func.attr, call.func.value
            if isinstance(held, ast.Name) and held.id == "re":
                if isinstance(call.args[0], ast.Constant):
                    flags = re.I if "re.I" in ast.dump(call) or "attr='I'" in ast.dump(call) else 0
                    found.add((re.compile(call.args[0].value, flags), method))
                else:
                    unread.append(ast.dump(call.args[0]))
                continue
            for name in ast.walk(held):
                value = getattr(command_guard, name.id, None) if isinstance(name, ast.Name) else None
                if isinstance(value, re.Pattern):
                    found.add((value, method))

        def held_in(value):
            if isinstance(value, re.Pattern):
                return {value}
            parts = [*value, *value.values()] if isinstance(value, dict) else value
            collection = isinstance(value, (dict, tuple, list, set, frozenset))
            return set().union(*map(held_in, parts)) if collection else set()

        held = held_in({name: value for name, value in vars(command_guard).items() if name != "__builtins__"})
        # none is left out: the module holds as many as it compiles, and the only call whose
        # expression is not written in it is the one of redact, whose text is cut first
        self.assertEqual(len(held), compiled)
        self.assertEqual(unread, ["Name(id='pattern', ctx=Load())"])
        found.update((pattern, "search") for pattern in held - {pattern for pattern, _ in found})
        return found

    def test_intent_no_regular_expression_is_slow_on_a_long_run(self):
        # Decision: a match is one call of the interpreter, which lets no other thread run, so
        # the deadline cannot save a command from an expression that takes the square of the
        # length. What is measured is how the time grows, not the time: a text four times as
        # long takes about four times as long, and sixteen when the cost is the square. A match
        # too short to be measured passes: the square of 24 000 steps is never that short.
        units = [*"\\a1 \t\n\r'\"`${}()[]<>&|;%^!*?./:-=,@#~_", "$(", "${", "--", "a ", "a=", "a:", "a/", "-a ", "a,",
                 "{a,", "%a%", "//", "../", " \\", "\\ ", "\\a", "\\\"", "\u201c", "\u2019", "\u2013", "\x0b", "\xa0",
                 "A1", "<<", "2>", "\r\n", "${home", "pulls/", "pwsh ", "pwsh,", "--% ", "cd ", "graphql ", "@'\n"]

        def seconds(pattern, method, unit, head, tail, length):
            text, best = head + unit * (length // len(unit)) + tail, None
            for _ in range(3):
                started = time.perf_counter()
                result = getattr(pattern, method)(*(("", text) if method == "sub" else (text,)))
                for _match in result if method == "finditer" else ():
                    pass
                took = time.perf_counter() - started
                best = took if best is None else min(best, took)
                if best < 0.005:
                    break
            return best

        def grows_too_fast(*case, length=24_000, tries=5):
            # measured again before it is believed: another program may have run meanwhile
            for _ in range(tries):
                longer = seconds(*case, length)
                if longer < 0.005 or longer < 8 * seconds(*case, length // 4):
                    return False
            return True

        # the measure tells the two apart: the expressions of the defect, with and without a group.
        # One try in five is enough, since another program may disturb any of them.
        for text, unit in ((r'(\\*)"', "\\"), (r'\\*"', "\\"), (r"(\\+)$", "\\"), (" +;", " ")):
            case = (re.compile(text), "search", unit, "", "x")
            self.assertTrue(any(grows_too_fast(*case, length=12_000, tries=1) for _ in range(5)), text)
        applied = self.applied()
        self.assertGreater(len(applied), 50)
        self.assertIn((command_guard.BACKSLASHES_QUOTE, "sub"), applied)
        self.assertIn((command_guard.ENDPOINTS[-1][1], "search"), applied)  # one held two levels deep
        for pattern, method in sorted(applied, key=lambda item: (item[0].pattern, item[1])):
            for unit in units:
                for head, tail in (("", "x"), ("a", ""), ('"', "\n"), ("$(", "!")):
                    self.assertFalse(grows_too_fast(pattern, method, unit, head, tail),
                                     (pattern.pattern, method, unit, head, tail))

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
        done.entry.side_effect = lambda: self.assertEqual(command_guard.CALL["began"], 100.0)
        with mock.patch.object(command_guard.time, "monotonic", return_value=100.0), \
                mock.patch.object(command_guard.gc, "disable", done.disable), \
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
