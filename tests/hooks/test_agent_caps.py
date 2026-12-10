import ast, json, os, re, shutil, subprocess, sys, tempfile, time, unittest

HOOK = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "..", "..", "plugins", "rigor", "hooks", "agent_caps.py"))
sys.dont_write_bytecode = True  # importing the hook for its constants must not leave a __pycache__
sys.path.insert(0, os.path.dirname(HOOK))
import agent_caps


def run(payload, home, **variables):
    env = dict(os.environ, USERPROFILE=home, HOME=home, CLAUDE_CONFIG_DIR=os.path.join(home, "config"),
               CLAUDE_PLUGIN_DATA=os.path.join(home, "data"))
    env.update(variables)
    raw = payload if isinstance(payload, (str, bytes)) else json.dumps(payload)  # bytes go in as they are
    p = subprocess.run([sys.executable, HOOK], input=raw if isinstance(raw, bytes) else raw.encode("utf-8"),
                       capture_output=True, env=env, timeout=TIMEOUT)
    out = p.stdout.decode("utf-8")
    # Whatever the test is about: the hook asks or reminds, and never refuses a call.
    # An exit code other than 0 refuses too: Claude Code blocks the call on exit code 2.
    if decision(out) not in (None, "ask") or p.stderr or p.returncode:
        raise AssertionError("the hook answered %r (stderr %r, exit code %r) to %r"
                             % (out, p.stderr, p.returncode, raw))
    return p.returncode, out


def answer(out):
    """The hookSpecificOutput of an output, or {} for no output. An output is one JSON object."""
    if not out:
        return {}
    spec = json.loads(out)
    assert list(spec) == ["hookSpecificOutput"] and spec["hookSpecificOutput"]["hookEventName"] == "PreToolUse", out
    return spec["hookSpecificOutput"]


def decision(out):
    return answer(out).get("permissionDecision")


def asked(out):
    return decision(out) == "ask"


def reminded(out):
    return "additionalContext" in answer(out)


TIMEOUT = 30  # seconds: every child process is bounded, so a hang fails instead of blocking the suite
MODES = ("default", "auto", "acceptEdits", "dontAsk", "bypassPermissions", "plan", None, "a-mode-of-tomorrow")
REASON = ("Round cap: this launch is labelled review round %d, beyond the maximum of 3 per task. The rule: there "
          "is no fourth round unless the user explicitly authorizes one. Approving this prompt is that "
          "authorization. If it is declined, or nobody can answer, do not relabel or retry the launch: report to "
          "the user what was measured and which findings remain open; the task stays open until they decide.")
REMINDER = ("Handover reminder: this agent has made %d tool calls, past the 150 after which the rules ask a "
            "subagent to hand over. No tool is denied. Finish the step in progress and hand back now: what is "
            "done, what is left, and the exact state of any file you were editing, so that a fresh agent takes "
            "over.")


class Caps(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp()
        self.variables = {}

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def call(self, **kw):
        base = {"session_id": "s1", "tool_name": "Bash", "tool_input": {}}
        base.update(kw)
        return run(base, self.home, **self.variables)

    def seed(self, count, agent="a1", session="s1"):
        """Leave the counter of an agent at `count` calls, as that many runs of the hook would."""
        folder = os.path.join(self.home, "data", "state", session)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, agent + ".count"), "wb") as f:
            f.write(b"." * count)

    def files(self):
        found = []
        for where, _, files in os.walk(self.home):
            found += [os.path.relpath(os.path.join(where, f), self.home) for f in files]
        return sorted(found)

    def test_main_session_never_capped(self):
        for i in range(160):
            self.assertEqual(self.call(), (0, ""), i)
            # A main session started as an agent carries an agent_type and no agent_id.
            self.assertEqual(self.call(agent_type="general-purpose"), (0, ""), i)
        self.assertEqual(self.files(), [])  # and never counted

    def test_main_session_launches_leave_no_state(self):
        # The launches themselves, from the main session: within the cap they pass in silence,
        # beyond it they are asked, and with either tool name none of them creates a counter.
        for tool in ("Agent", "Task"):
            for i in range(3):
                for number, expected in ((3, None), (4, "ask")):
                    launch = {"description": "Blind review round %d" % number, "prompt": "",
                              "subagent_type": "general-purpose"}
                    for extra in ({}, {"agent_type": "general-purpose"}):
                        rc, out = self.call(tool_name=tool, tool_input=launch, **extra)
                        self.assertEqual((rc, decision(out)), (0, expected), (tool, number, extra, i))
                        self.assertNotIn("additionalContext", answer(out), (tool, number, extra, i))
                        if expected is None:  # silence is no output at all
                            self.assertEqual(out, "", (tool, number, extra, i))
        self.assertEqual(self.files(), [])

    def test_an_empty_agent_id_is_the_main_session(self):
        # An agent_id that says nothing ("", 0, [], null) names no subagent: no state, no output.
        empty = ("", 0, [], None, False, {})
        for agent in empty:
            for i in range(3):
                self.assertEqual(self.call(agent_id=agent), (0, ""), (agent, i))
        self.assertEqual(self.files(), [])
        # nor is it reminded where a counter with the name such an id would get stands at the cap
        for agent in empty:
            self.seed(150, agent=agent_caps.safe(agent))
        seeded = self.files()
        self.assertEqual(len(seeded), len(set(map(agent_caps.safe, empty))))
        for agent in empty:
            self.assertEqual(self.call(agent_id=agent), (0, ""), agent)
        self.assertEqual(self.files(), seeded)
        self.assertEqual([os.path.getsize(os.path.join(self.home, f)) for f in seeded], [150] * len(seeded))

    def test_a_call_without_session_id_is_counted_under_nosession(self):
        payload = {"agent_id": "a1", "tool_name": "Bash", "tool_input": {}}
        self.assertEqual(run(payload, self.home), (0, ""))
        nosession = os.path.join("data", "state", "nosession", "a1.count")
        self.assertEqual(self.files(), [nosession])
        # a session that is literally named "s1" has its own counter
        self.assertEqual(self.call(agent_id="a1", session_id="s1"), (0, ""))
        named = os.path.join("data", "state", "s1", "a1.count")
        self.assertEqual(self.files(), [nosession, named])
        self.seed(150, session="nosession")
        rc, out = run(payload, self.home)
        self.assertEqual(rc, 0)
        self.assertEqual(answer(out), {"hookEventName": "PreToolUse", "additionalContext": REMINDER % 151})
        self.assertEqual([os.path.getsize(os.path.join(self.home, f)) for f in (nosession, named)], [151, 1])

    def test_subagent_is_reminded_after_150(self):
        for i in range(150):
            self.assertEqual(self.call(agent_id="a1"), (0, ""), i)
        rc, out = self.call(agent_id="a1")
        self.assertEqual(rc, 0)
        self.assertEqual(answer(out), {"hookEventName": "PreToolUse", "additionalContext": REMINDER % 151})
        self.assertEqual(self.call(agent_id="a1"), (0, ""))  # call 152

    def test_seeded_counter_is_the_counter_of_the_hook(self):
        # The tests below seed the counter file instead of running the hook hundreds of times.
        self.call(agent_id="a1")
        self.call(agent_id="a1")
        made = os.path.join(self.home, self.files()[0])
        with open(made, "rb") as f:
            counted = f.read()
        self.seed(2, agent="a2")
        with open(os.path.join(os.path.dirname(made), "a2.count"), "rb") as f:
            self.assertEqual(f.read(), counted)

    def test_reminder_cadence_at_every_count(self):
        # The runs of the hook as a process, in the test below, visit a stretch of counts and
        # scattered points; a cadence wrong only between those points would pass them. Here the
        # function that counts is called in this process once per call, 20,000 calls of one
        # agent, and the reminder must come at 151 and every 25 calls after, and at no other.
        state, agent_caps.STATE = agent_caps.STATE, os.path.join(self.home, "every", "state")
        try:
            got = [agent_caps.check_calls({"session_id": "s1", "agent_id": "a1"}) for _ in range(20000)]
        finally:
            agent_caps.STATE = state
        due = set(range(151, 20001, 25))
        self.assertEqual([n for n, text in enumerate(got, 1) if text is not None], sorted(due))
        # Text by text, stopping at the first wrong one: comparing the two lists whole makes
        # unittest diff hundreds of long strings, which takes minutes when the text changes.
        wrong = next(((n, got[n - 1]) for n in sorted(due) if got[n - 1] != REMINDER % n), None)
        self.assertIsNone(wrong, "first reminder whose text differs, as (call, text)")
        self.assertEqual(os.path.getsize(os.path.join(self.home, "every", "state", "s1", "a1.count")), 20000)

    def test_reminder_cadence(self):
        # The series itself, not a few points of it: a reminder at call 151 and every 25 calls
        # after, and silence at every other count. First a stretch of consecutive calls that
        # spans several periods, each one a run of the hook on the counter the run before left.
        self.assertEqual((agent_caps.CALL_CAP, agent_caps.REMIND_EVERY), (150, 25))
        due = [151, 176, 201, 226, 251, 276, 301, 326]
        self.seed(139)
        got = []
        for count in range(140, 331):
            rc, out = self.call(agent_id="a1")
            self.assertEqual(rc, 0)
            if count not in due:
                self.assertEqual(out, "", count)
            got += [(count, answer(out).get("additionalContext"))] if out else []
        self.assertEqual(got, [(count, REMINDER % count) for count in due])
        self.assertEqual(os.path.getsize(os.path.join(self.home, "data", "state", "s1", "a1.count")), 330)
        # Then far points, each with its neighbours: the cadence neither stops, nor changes its
        # period, nor drifts, hundreds of periods later.
        far = {1001: True, 1026: True, 5001: True, 5026: True, 9976: True, 10001: True, 10026: True,
               1000: False, 1002: False, 1025: False, 1027: False, 1051: True, 1052: False,
               5000: False, 5002: False, 5025: False, 5027: False,
               9975: False, 9977: False, 9999: False, 10000: False, 10002: False, 10025: False, 10027: False}
        for thousand in range(2000, 10000, 1000):  # and no gap of more than a thousand calls in between
            far.update({thousand + 1: True, thousand + 2: False})
        self.assertEqual(len(far), 38)
        for count, is_due in sorted(far.items()):
            self.seed(count - 1)
            rc, out = self.call(agent_id="a1")
            self.assertEqual(rc, 0)
            self.assertEqual(answer(out), {"hookEventName": "PreToolUse", "additionalContext": REMINDER % count}
                             if is_due else {}, count)

    def test_reminder_text(self):
        for count in (151, 176):
            self.seed(count - 1)
            rc, out = self.call(agent_id="a1", tool_name="Read")
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out), {"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "additionalContext": REMINDER % count}})

    def test_counters_are_per_agent_and_session(self):
        self.seed(150)
        self.assertEqual(self.call(agent_id="a2"), (0, ""))
        self.assertEqual(self.call(agent_id="a1", session_id="s2"), (0, ""))
        self.assertEqual(self.files(), [os.path.join("data", "state", *parts) for parts in
                                        (("s1", "a1.count"), ("s1", "a2.count"), ("s2", "a1.count"))])
        self.assertTrue(reminded(self.call(agent_id="a1")[1]))  # its own 151st call

    def test_intent_the_call_cap_never_denies_a_tool(self):
        # Decision: past the cap a subagent is reminded, and no tool is taken from it. The count
        # alone never brings a permission decision, however high it is and whatever the tool:
        # a subagent that could not hand back, or could not finish a write, would lose work.
        tools = ("Bash", "Read", "Edit", "Write", "Agent", "Task", "SubagentHandback", "SendMessage",
                 "mcp__server__tool", "")
        for count in (1, 150, 151, 152, 175, 176, 226, 227, 1000, 5001, 5002, 9999, 10000):
            for tool in tools:
                self.seed(count - 1)
                rc, out = self.call(agent_id="a1", tool_name=tool, tool_input={"description": "Fix round 9"})
                self.assertEqual(rc, 0)
                self.assertNotIn("permissionDecision", answer(out), (count, tool))
                self.assertNotIn("permissionDecisionReason", answer(out), (count, tool))
                self.assertEqual(reminded(out), count in (151, 176, 226, 5001), (count, tool))
        # The one decision this hook has is about the launch itself, not about the count.
        self.seed(10000)
        self.assertTrue(asked(self.call(agent_id="a1", tool_name="Agent",
                                        tool_input={"description": "Blind review round 4"})[1]))

    def test_scenario_a_long_subagent_is_reminded_and_the_main_session_is_not(self):
        # A subagent works past 150 calls next to the main session and another subagent.
        self.seed(148)
        seen = []
        for count in range(149, 178):
            for tool in ("Read", "Edit"):
                self.assertEqual(self.call(tool_name=tool), (0, ""), count)  # the main session, meanwhile
            self.assertEqual(self.call(agent_id="a2"), (0, ""), count)  # a young subagent
            rc, out = self.call(agent_id="a1", tool_name="Edit")
            self.assertEqual(rc, 0)
            self.assertIsNone(decision(out), count)  # the long one keeps every tool
            seen += [(count, answer(out)["additionalContext"])] if reminded(out) else []
        self.assertEqual(seen, [(151, REMINDER % 151), (176, REMINDER % 176)])
        # it hands back, and nothing stands in the way
        self.assertEqual(self.call(agent_id="a1", tool_name="SubagentHandback"), (0, ""))
        # the main session was never counted: the two subagents have a counter, and nothing else
        self.assertEqual(self.files(), [os.path.join("data", "state", "s1", name) for name in ("a1.count", "a2.count")])
        self.assertEqual(os.path.getsize(os.path.join(self.home, self.files()[0])), 178)
        self.assertEqual(os.path.getsize(os.path.join(self.home, self.files()[1])), 29)

    def spawn(self, description, prompt="", subagent_type="general-purpose"):
        return self.call(tool_name="Agent", tool_input={
            "description": description, "prompt": prompt, "subagent_type": subagent_type})[1]

    def test_round_4_review_asked(self):
        self.assertTrue(asked(self.spawn("Blind review round 4")))
        self.assertTrue(asked(self.spawn("round 4 auth", subagent_type="blind-reviewer")))
        self.assertTrue(asked(self.spawn("Blind review round: 100")))
        _, out = self.call(tool_name="Task", tool_input={"description": "Blind review round 4"})
        self.assertTrue(asked(out))

    def test_requirement_ids_are_not_rounds(self):
        self.assertFalse(asked(self.spawn("Blind review round 1: auth spec R1-R5")))
        self.assertFalse(asked(self.spawn("Blind review round 2", "Check the diff against requirement R12.")))
        self.assertFalse(asked(self.spawn("Implement page preview, round 4 layout")))
        self.assertFalse(asked(self.spawn("r4 auth", subagent_type="blind-reviewer")))
        self.assertFalse(asked(self.spawn("Review data around 4 pm")))
        self.assertTrue(asked(self.spawn("Blind Review Round 4")))
        self.assertTrue(asked(self.spawn("Round 4", subagent_type="Blind-Reviewer")))

    # The next three tests use an agent type without "review" in its name, so
    # that only the stems in the description and the prompt can match.

    def test_english_stems_are_recognised(self):
        for description in ("Blind review round 4", "Reviewer, round 4", "Code reviewing: round #5",
                            "REVIEW ROUND-4", "Second opinion, round 4 of the review"):
            self.assertTrue(asked(self.spawn(description)), description)
        self.assertTrue(asked(self.spawn("Check the diff", "This is round 4 of the review.")))
        self.assertFalse(asked(self.spawn("Blind review round 3")))

    def test_spanish_stems_are_recognised(self):
        for description in ("Revisión ciega, ronda 5", "Revisor ciego: ronda 4", "REVISAR RONDA-4",
                            "Ronda 4 de la revisión"):
            self.assertTrue(asked(self.spawn(description)), description)
        # The two languages mix: an English label with a Spanish stem, and back.
        self.assertTrue(asked(self.spawn("Revisión ciega, round 4")))
        self.assertTrue(asked(self.spawn("Blind review, ronda 4")))
        self.assertFalse(asked(self.spawn("Revisión ciega, ronda 3")))

    def test_descriptions_without_a_whole_stem_do_not_match(self):
        # No review stem at all: a round label alone is not a review round.
        self.assertFalse(asked(self.spawn("Benchmark round 4")))
        self.assertFalse(asked(self.spawn("Ronda 4 de pruebas")))
        # The stems only count at the start of a word, and the label only as a
        # whole word: "preview", "around", "rounding" and "rondas" are not them.
        self.assertFalse(asked(self.spawn("Preview round 4")))
        self.assertFalse(asked(self.spawn("Blind review around 4")))
        self.assertFalse(asked(self.spawn("Blind review, rounding 4 values")))
        self.assertFalse(asked(self.spawn("Revisión ciega, rondas 4")))

    def test_first_label_wins_and_prompt_window(self):
        self.assertFalse(asked(self.spawn("Blind review round 2", "previous: round 4 of another task")))
        self.assertTrue(asked(self.spawn("Blind review round 4", "after round 1")))
        self.assertFalse(asked(self.spawn("Blind review", "x" * 300 + " round 4")))
        self.assertTrue(asked(self.spawn("Blind review", "this is round 4")))
        # The window is the first 300 characters of the prompt, to the character: a label that
        # ends at the 300th is seen, one whose number is the 301st is not.
        inside, across = "x" * 292 + " round 4", "x" * 293 + " round 4"
        self.assertEqual((len(inside), len(across)), (300, 301))
        self.assertTrue(asked(self.spawn("Blind review", inside)))
        self.assertTrue(asked(self.spawn("Blind review", inside + " and more text after the window")))
        self.assertFalse(asked(self.spawn("Blind review", across)))
        # and a number cut by the end of the window is read as far as the window goes
        self.assertFalse(asked(self.spawn("Blind review", "x" * 292 + " round 12")))
        self.assertTrue(asked(self.spawn("Blind review", "x" * 291 + " round 12")))
        # the stem is looked for in the same window
        self.assertTrue(asked(self.spawn("Round 4", "x" * 293 + " review")))
        self.assertFalse(asked(self.spawn("Round 4", "x" * 294 + " review")))

    def test_round_3_and_unlabelled_allowed(self):
        self.assertFalse(asked(self.spawn("Blind review round 3")))
        self.assertFalse(asked(self.spawn("Blind review")))

    def test_non_review_numbers_ignored(self):
        self.assertFalse(asked(self.spawn("Upload to R2 bucket, round 7 of benchmark")))
        self.assertFalse(asked(self.spawn("Fix pack round 4")))

    def test_round_cap_text_names_the_user(self):
        for label, number in (("4", 4), ("5", 5), ("004", 4), ("100", 100)):
            out = self.spawn("Blind review round " + label)
            self.assertEqual(json.loads(out), {"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "ask",
                "permissionDecisionReason": REASON % number}})
        reason = REASON % 4
        self.assertIn("unless the user explicitly authorizes one", reason)
        self.assertIn("report to the user", reason)
        self.assertNotIn("founder", reason)

    def test_intent_a_round_beyond_the_cap_asks_and_never_denies(self):
        # Decision: a round beyond the cap is the user's to authorize, so the hook puts the
        # launch to them. It does not refuse it (the user could then never authorize one) and
        # it does not let it through in silence, in any permission mode, whoever launches it,
        # with either name of the launching tool (Agent, and Task, its other name).
        for tool in ("Agent", "Task"):
            for number in (4, 5, 6, 10, 50, 99, 100, 101, 500, 999):
                for mode in MODES:
                    for agent in (None, "a-" + tool):  # one subagent per tool: 80 calls each, below the call cap
                        payload = {"tool_name": tool, "tool_input": {
                            "description": "Blind review round %d" % number, "prompt": "", "subagent_type": "x"}}
                        payload.update({"permission_mode": mode} if mode is not None else {})
                        payload.update({"agent_id": agent, "agent_type": "general-purpose"} if agent else {})
                        rc, out = self.call(**payload)
                        self.assertEqual((rc, answer(out)), (0, {
                            "hookEventName": "PreToolUse", "permissionDecision": "ask",
                            "permissionDecisionReason": REASON % number}), (tool, number, mode, agent))
            for mode in MODES:  # and within the cap nobody is asked, in any mode
                payload = {"permission_mode": mode} if mode is not None else {}
                self.assertEqual(self.call(tool_name=tool, tool_input={"description": "Blind review round 3"},
                                           **payload), (0, ""), (tool, mode))
        # The source has no refusal to give: no text and no name of it spells one.
        with open(HOOK, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        texts = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                 and isinstance(node.value, (str, bytes))]
        names = [getattr(node, "id", None) or getattr(node, "name", None) or getattr(node, "attr", None) or
                 getattr(node, "arg", None) for node in ast.walk(tree)]
        self.assertGreater(len(texts), 20)
        self.assertIn("ask", texts)
        for text in texts + [name for name in names if isinstance(name, str)]:
            text = text.decode("latin-1") if isinstance(text, bytes) else text
            self.assertNotIn("deny", text.lower())
        decisions = [node for node in ast.walk(tree) if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Subscript) and "permissionDecision" in ast.dump(t.slice) and
            "Reason" not in ast.dump(t.slice) for t in node.targets)]
        self.assertEqual([isinstance(node.value, ast.Constant) and node.value.value for node in decisions], ["ask"])

    def test_reminder_and_ask_share_one_output(self):
        # A subagent on a reminder call that launches a round beyond the cap gets both, in one object.
        self.seed(150)
        rc, out = self.call(agent_id="a1", tool_name="Agent", tool_input={"description": "Blind review round 4"})
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "ask",
            "permissionDecisionReason": REASON % 4, "additionalContext": REMINDER % 151}})
        # and the call after it, off the cadence, is asked alone
        out = self.call(agent_id="a1", tool_name="Agent", tool_input={"description": "Blind review round 4"})[1]
        self.assertEqual(sorted(answer(out)), ["hookEventName", "permissionDecision", "permissionDecisionReason"])

    def test_counting_error_keeps_the_ask(self):
        launch = {"agent_id": "a1", "tool_name": "Agent", "tool_input": {"description": "Blind review round 4"}}
        only_ask = {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                    "permissionDecisionReason": REASON % 4}
        # the counter cannot be written: a folder stands where its file would be
        os.makedirs(os.path.join(self.home, "data", "state", "s1", "a1.count"))
        rc, out = self.call(**launch)
        self.assertEqual((rc, answer(out)), (0, only_ask))
        self.assertEqual(self.call(agent_id="a1"), (0, ""))  # nothing to ask, nothing counted: silence
        # the state folder cannot be made at all
        with open(os.path.join(self.home, "file"), "w") as f:
            f.write("not a folder")
        self.variables = {"CLAUDE_PLUGIN_DATA": os.path.join(self.home, "file")}
        self.assertEqual(answer(self.call(**launch)[1]), only_ask)

    def test_round_check_error_keeps_the_count_and_the_reminder(self):
        # The other way round: an input the round check cannot read loses neither the count...
        unreadable = {"tool_name": "Agent", "tool_input": "not an object"}
        self.assertEqual(self.call(agent_id="a2", **unreadable), (0, ""))
        self.assertEqual(os.path.getsize(os.path.join(self.home, "data", "state", "s1", "a2.count")), 1)
        # ...nor a reminder that is due, which goes out alone, with no decision
        self.seed(150)
        rc, out = self.call(agent_id="a1", **unreadable)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), {"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "additionalContext": REMINDER % 151}})
        self.assertEqual(self.call(agent_id="a1", **unreadable), (0, ""))  # call 152
        self.assertEqual(os.path.getsize(os.path.join(self.home, "data", "state", "s1", "a1.count")), 152)

    def counters(self, *folder):
        found = []
        for where, _, files in os.walk(self.home):
            found += [os.path.relpath(os.path.join(where, f), self.home) for f in files]
        self.assertEqual(found, [os.path.join(*folder, "state", "s1", "a1.count")])

    def test_state_lives_in_the_plugin_data_dir(self):
        self.call(agent_id="a1")
        self.counters("data")

    def test_state_falls_back_to_the_config_dir(self):
        self.variables = {"CLAUDE_PLUGIN_DATA": ""}
        self.call(agent_id="a1")
        self.counters("config", "hooks")

    def test_state_falls_back_to_the_home(self):
        self.variables = {"CLAUDE_PLUGIN_DATA": "", "CLAUDE_CONFIG_DIR": ""}
        self.call(agent_id="a1")
        self.counters(".claude", "hooks")

    def test_bad_input_fails_open(self):
        self.assertEqual(run("not json", self.home), (0, ""))
        self.assertEqual(run("[]", self.home), (0, ""))

    def test_input_that_is_not_utf8_is_still_answered(self):
        # A byte that is not UTF-8 inside a string value does not silence the hook.
        def raw(**kw):
            payload = {"session_id": "s1", "tool_name": "Agent", "tool_input": {
                "description": "Blind review round 4", "prompt": "see the file BADBYTE.txt"}}
            payload.update(kw)
            data = json.dumps(payload).encode("utf-8").replace(b"BADBYTE", b"caf\xe9 \xff\xfe")
            with self.assertRaises(UnicodeDecodeError):
                data.decode("utf-8")
            return data
        rc, out = run(raw(), self.home)
        self.assertEqual((rc, answer(out)), (0, {"hookEventName": "PreToolUse", "permissionDecision": "ask",
                                                 "permissionDecisionReason": REASON % 4}))
        self.seed(150)
        rc, out = run(raw(agent_id="a1", tool_name="Read", tool_input={"file_path": "BADBYTE"}), self.home)
        self.assertEqual((rc, answer(out)), (0, {"hookEventName": "PreToolUse",
                                                 "additionalContext": REMINDER % 151}))

    # Names of the state files.

    def state(self, *parts):
        return os.path.join(self.home, "data", "state", *parts)

    def test_intent_different_ids_never_share_a_counter(self):
        long_a, long_b = "a" * 200 + "1", "a" * 200 + "2"  # same first 80 characters
        ids = ["a1", "a/1", "a\\1", "a_1", "a.1", "a 1", "A1", long_a, long_b, "a" * 64, "a" * 65, "..", ".",
               "../../../../escape", "x" * 48 + ".0123456789abcdef", "\u00e11", "a1\ud800", "a1\n", " a1"]
        names = [agent_caps.safe(i) for i in ids]
        self.assertEqual(len(set(names)), len(ids), names)
        self.assertEqual(len({n.lower() for n in names}), len(ids) - 1)  # only a1 and A1, which are plain
        for name in names:
            self.assertRegex(name, r"\A(?:[A-Za-z0-9_-]{1,64}|[A-Za-z0-9_-]{0,48}\.[0-9a-f]{16})\Z")
        self.assertEqual([agent_caps.safe(i) for i in ("a1", "s-1_x", "a" * 64, 7)], ["a1", "s-1_x", "a" * 64, "7"])
        self.assertEqual(agent_caps.safe(long_a), agent_caps.safe(long_a))
        # end to end: the count of one agent is not reached through another id, in either folder level
        for i in range(150):
            self.assertEqual(self.call(agent_id=long_a, session_id=long_a), (0, ""), i)
        self.assertEqual(self.files(), [os.path.join("data", "state", agent_caps.safe(long_a),
                                                     agent_caps.safe(long_a) + ".count")])
        for agent, session in ((long_b, long_a), (long_a, long_b), ("a" * 80, long_a), (long_a, "a" * 80)):
            self.assertEqual(self.call(agent_id=agent, session_id=session), (0, ""))
        self.assertEqual(len(self.files()), 5)
        self.assertTrue(reminded(self.call(agent_id=long_a, session_id=long_a)[1]))  # its own 151st call
        for agent, session in ((long_b, long_a), (long_a, long_b), ("a" * 80, long_a), (long_a, "a" * 80)):
            self.assertEqual(self.call(agent_id=agent, session_id=session), (0, ""))

    def test_ids_cannot_leave_the_state_folder(self):
        for session, agent in (("../../../escape", "../../../../escape2"), ("..", ".."), ("", "x"),
                               ("C:\\x", "\\\\host\\share"), ("/abs", "/abs")):
            self.assertEqual(self.call(agent_id=agent, session_id=session), (0, ""))
        found = []
        for where, _, files in os.walk(self.home):
            found += [os.path.relpath(os.path.join(where, f), self.state()) for f in files]
        self.assertEqual(len(found), 5, found)
        for path in found:  # <state>/<session>/<agent>.count and nothing else, anywhere
            self.assertRegex(path.replace("\\", "/"),
                             r"\A[A-Za-z0-9_-]*\.[0-9a-f]{16}/(?:[A-Za-z0-9_-]*\.[0-9a-f]{16}|x)\.count\Z")

    # Pruning of old state.

    def old(self, path, days=8):
        then = time.time() - days * 86400
        os.utime(path, (then, then))

    def session(self, name, days, counters=("a1.count",)):
        os.makedirs(self.state(name))
        for counter in counters:
            with open(self.state(name, counter), "wb") as f:
                f.write(b"...")
            self.old(self.state(name, counter), days)
        self.old(self.state(name), days)
        return self.state(name)

    def test_intent_state_older_than_a_week_is_pruned(self):
        stale = [self.session(n, 8) for n in ("old-1", "a" * 80, "x" * 48 + ".0123456789abcdef", "empty")]
        os.remove(os.path.join(stale[3], "a1.count"))
        self.old(stale[3])
        fresh = [self.session("six-days", 6), self.session("new", 0)]
        active = self.session("active", 8, ("a1.count", "a2.count"))  # an old folder still being counted in
        os.utime(os.path.join(active, "a2.count"))
        self.assertEqual(self.call(), (0, ""))  # any call prunes, the main session's included
        self.assertEqual([p for p in stale if os.path.exists(p)], [])
        self.assertEqual(sorted(os.listdir(self.state())), ["active", "new", "six-days"])
        self.assertEqual(sorted(os.listdir(active)), ["a1.count", "a2.count"])
        self.assertTrue(all(os.listdir(p) == ["a1.count"] for p in fresh))

    def test_pruning_touches_only_what_the_hook_creates(self):
        kept = [self.session("has.dot", 8), self.session("b" * 81, 8), self.session("notes", 8, ("readme.txt",)),
                self.session("mixed", 8, ("a1.count", "keep.me")), self.session("nested", 8)]
        os.makedirs(os.path.join(kept[4], "sub.count"))
        self.old(kept[4])
        with open(self.state("old-file"), "wb") as f:  # a file, not a session folder
            f.write(b"x")
        self.old(self.state("old-file"))
        self.assertEqual(self.call(agent_id="a1"), (0, ""))
        self.assertEqual(sorted(os.listdir(self.state())),
                         sorted(["has.dot", "b" * 81, "notes", "mixed", "nested", "old-file", "s1"]))
        self.assertEqual(sorted(os.listdir(kept[3])), ["a1.count", "keep.me"])

    def test_pruning_never_follows_a_link(self):
        outside = os.path.join(self.home, "outside")
        os.makedirs(outside)
        with open(os.path.join(outside, "a1.count"), "wb") as f:
            f.write(b"...")
        self.old(os.path.join(outside, "a1.count"))
        self.old(outside)
        os.makedirs(self.state())
        made = []
        try:
            os.symlink(outside, self.state("link"), target_is_directory=True)
            made.append("link")
        except (OSError, NotImplementedError):
            pass  # no right to create symbolic links here
        if os.name == "nt":  # a junction needs no privilege
            p = subprocess.run(["cmd", "/c", "mklink", "/J", self.state("junction"), outside], capture_output=True)
            made += ["junction"] if p.returncode == 0 else []
        if not made:
            self.skipTest("cannot create a link of any kind")
        inner = self.session("real", 8, ())
        try:
            os.symlink(os.path.join(outside, "a1.count"), os.path.join(inner, "a9.count"))
            self.old(inner)
        except (OSError, NotImplementedError):
            pass
        self.assertEqual(self.call(), (0, ""))
        self.assertEqual(os.listdir(outside), ["a1.count"])
        self.assertEqual(sorted(set(os.listdir(self.state())) - {"real"}), sorted(made))
        for name in made:  # so that tearDown removes the link, not what it points to
            path = self.state(name)
            os.rmdir(path) if os.name == "nt" else os.unlink(path)

    def test_pruning_is_bounded_per_run_and_converges(self):
        total = agent_caps.PRUNE_BATCH * 2 + 5
        for n in range(total):
            self.session(f"old-{n}", 8)
        left = [total]
        for _ in range(12):
            self.call()
            left.append(len(os.listdir(self.state())))
            self.assertLessEqual(left[-2] - left[-1], agent_caps.PRUNE_BATCH, left)
            if not left[-1]:
                break
        self.assertEqual(left[-1], 0, left)
        self.assertGreaterEqual(len(left), 4, left)  # it took at least three runs

    def test_pruning_never_changes_the_decision(self):
        for n in range(3):
            self.session(f"old-{n}", 8)
        self.seed(150)
        with open(self.state("old-0", "a1.count"), "ab"):
            if os.name == "nt":  # an open file cannot be removed there: the failure is swallowed
                self.assertTrue(asked(self.spawn("Blind review round 4")))
                self.assertEqual(self.spawn("Blind review round 3"), "")
        self.assertTrue(asked(self.spawn("Blind review round 4")))
        self.assertEqual(self.spawn("Blind review round 3"), "")
        self.assertTrue(reminded(self.call(agent_id="a1")[1]))  # the reminder is due all the same
        self.variables = {"CLAUDE_PLUGIN_DATA": os.path.join(self.home, "file")}
        with open(os.path.join(self.home, "file"), "w") as f:
            f.write("not a folder")
        self.assertTrue(asked(self.spawn("Blind review round 4")))
        self.assertEqual(self.spawn("Blind review round 3"), "")
        self.assertEqual(self.call(agent_id="a1"), (0, ""))  # state cannot be written: fails open


if __name__ == "__main__":
    unittest.main()
