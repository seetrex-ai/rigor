import json, os, re, shutil, subprocess, sys, tempfile, time, unittest

HOOK = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                     "..", "..", "plugins", "rigor-agent-caps", "hooks", "agent_caps.py"))
sys.dont_write_bytecode = True  # importing the hook for its constants must not leave a __pycache__
sys.path.insert(0, os.path.dirname(HOOK))
import agent_caps


def run(payload, home, **variables):
    env = dict(os.environ, USERPROFILE=home, HOME=home, CLAUDE_CONFIG_DIR=os.path.join(home, "config"),
               CLAUDE_PLUGIN_DATA=os.path.join(home, "data"))
    env.update(variables)
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    p = subprocess.run([sys.executable, HOOK], input=raw.encode("utf-8"), capture_output=True, env=env)
    return p.returncode, p.stdout.decode("utf-8")


def denied(out):
    return bool(out) and json.loads(out)["hookSpecificOutput"]["permissionDecision"] == "deny"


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

    def test_main_session_never_capped(self):
        for _ in range(160):
            rc, out = self.call()
        self.assertEqual((rc, out), (0, ""))

    def test_subagent_capped_after_150(self):
        for i in range(150):
            rc, out = self.call(agent_id="a1")
            self.assertFalse(denied(out), i)
        rc, out = self.call(agent_id="a1")
        self.assertTrue(denied(out))
        self.assertEqual(rc, 0)

    def test_handback_allowed_past_cap(self):
        for _ in range(151):
            self.call(agent_id="a1")
        for tool in ("SubagentHandback", "SendMessage", "SendMessageX"):
            self.assertFalse(denied(self.call(agent_id="a1", tool_name=tool)[1]), tool)
        self.assertTrue(denied(self.call(agent_id="a1", tool_name="Read")[1]))

    def test_counters_are_per_agent_and_session(self):
        for _ in range(151):
            self.call(agent_id="a1")
        self.assertFalse(denied(self.call(agent_id="a2")[1]))
        self.assertFalse(denied(self.call(agent_id="a1", session_id="s2")[1]))

    def spawn(self, description, prompt="", subagent_type="general-purpose"):
        return self.call(tool_name="Agent", tool_input={
            "description": description, "prompt": prompt, "subagent_type": subagent_type})[1]

    def test_round_4_review_denied(self):
        self.assertTrue(denied(self.spawn("Blind review round 4")))
        self.assertTrue(denied(self.spawn("round 4 auth", subagent_type="blind-reviewer")))
        self.assertTrue(denied(self.spawn("Blind review round: 100")))
        _, out = self.call(tool_name="Task", tool_input={"description": "Blind review round 4"})
        self.assertTrue(denied(out))

    def test_requirement_ids_are_not_rounds(self):
        self.assertFalse(denied(self.spawn("Blind review round 1: auth spec R1-R5")))
        self.assertFalse(denied(self.spawn("Blind review round 2", "Check the diff against requirement R12.")))
        self.assertFalse(denied(self.spawn("Implement page preview, round 4 layout")))
        self.assertFalse(denied(self.spawn("r4 auth", subagent_type="blind-reviewer")))
        self.assertFalse(denied(self.spawn("Review data around 4 pm")))
        self.assertTrue(denied(self.spawn("Blind Review Round 4")))
        self.assertTrue(denied(self.spawn("Round 4", subagent_type="Blind-Reviewer")))

    # The next three tests use an agent type without "review" in its name, so
    # that only the stems in the description and the prompt can match.

    def test_english_stems_are_recognised(self):
        for description in ("Blind review round 4", "Reviewer, round 4", "Code reviewing: round #5",
                            "REVIEW ROUND-4", "Second opinion, round 4 of the review"):
            self.assertTrue(denied(self.spawn(description)), description)
        self.assertTrue(denied(self.spawn("Check the diff", "This is round 4 of the review.")))
        self.assertFalse(denied(self.spawn("Blind review round 3")))

    def test_spanish_stems_are_recognised(self):
        for description in ("Revisión ciega, ronda 5", "Revisor ciego: ronda 4", "REVISAR RONDA-4",
                            "Ronda 4 de la revisión"):
            self.assertTrue(denied(self.spawn(description)), description)
        # The two languages mix: an English label with a Spanish stem, and back.
        self.assertTrue(denied(self.spawn("Revisión ciega, round 4")))
        self.assertTrue(denied(self.spawn("Blind review, ronda 4")))
        self.assertFalse(denied(self.spawn("Revisión ciega, ronda 3")))

    def test_descriptions_without_a_whole_stem_do_not_match(self):
        # No review stem at all: a round label alone is not a review round.
        self.assertFalse(denied(self.spawn("Benchmark round 4")))
        self.assertFalse(denied(self.spawn("Ronda 4 de pruebas")))
        # The stems only count at the start of a word, and the label only as a
        # whole word: "preview", "around", "rounding" and "rondas" are not them.
        self.assertFalse(denied(self.spawn("Preview round 4")))
        self.assertFalse(denied(self.spawn("Blind review around 4")))
        self.assertFalse(denied(self.spawn("Blind review, rounding 4 values")))
        self.assertFalse(denied(self.spawn("Revisión ciega, rondas 4")))

    def test_first_label_wins_and_prompt_window(self):
        self.assertFalse(denied(self.spawn("Blind review round 2", "previous: round 4 of another task")))
        self.assertTrue(denied(self.spawn("Blind review round 4", "after round 1")))
        self.assertFalse(denied(self.spawn("Blind review", "x" * 300 + " round 4")))
        self.assertTrue(denied(self.spawn("Blind review", "this is round 4")))

    def test_round_3_and_unlabelled_allowed(self):
        self.assertFalse(denied(self.spawn("Blind review round 3")))
        self.assertFalse(denied(self.spawn("Blind review")))

    def test_non_review_numbers_ignored(self):
        self.assertFalse(denied(self.spawn("Upload to R2 bucket, round 7 of benchmark")))
        self.assertFalse(denied(self.spawn("Fix pack round 4")))

    def test_round_cap_text_names_the_user(self):
        reason = json.loads(self.spawn("Blind review round 4"))["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("Report to the user", reason)
        self.assertNotIn("founder", reason)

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
        # end to end: the cap of one agent is not reached through another id, in either folder level
        for _ in range(151):
            self.call(agent_id=long_a, session_id=long_a)
        self.assertTrue(denied(self.call(agent_id=long_a, session_id=long_a)[1]))
        for agent, session in ((long_b, long_a), (long_a, long_b), ("a" * 80, long_a), (long_a, "a" * 80)):
            self.assertFalse(denied(self.call(agent_id=agent, session_id=session)[1]))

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
        with open(self.state("old-0", "a1.count"), "ab"):
            if os.name == "nt":  # an open file cannot be removed there: the failure is swallowed
                self.assertTrue(denied(self.spawn("Blind review round 4")))
        self.assertTrue(denied(self.spawn("Blind review round 4")))
        self.variables = {"CLAUDE_PLUGIN_DATA": os.path.join(self.home, "file")}
        with open(os.path.join(self.home, "file"), "w") as f:
            f.write("not a folder")
        self.assertTrue(denied(self.spawn("Blind review round 4")))
        self.assertEqual(self.call(agent_id="a1"), (0, ""))  # state cannot be written: fails open


if __name__ == "__main__":
    unittest.main()
