import contextlib, datetime, importlib.util, io, json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

PLUGIN = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       "..", "..", "plugins", "rigor"))
HOOK = os.path.join(PLUGIN, "hooks", "version_check.py")
STARTUP = json.dumps({"hook_event_name": "SessionStart", "source": "startup"}).encode("utf-8")
NOTICE = ("The rigor plugin is active, but its rule files are not installed, so the method "
          "is not in force. To install them, run `python install.py install` from a clone "
          "of https://github.com/seetrex-ai/rigor.")
STAMP = "rules-notice-date.txt"


def load_hook():
    """Import the hook as a module, without leaving bytecode next to it."""
    before, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec = importlib.util.spec_from_file_location("version_check_under_test", HOOK)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = before
    return module


class VersionCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = os.path.join(self.tmp, "home")
        self.config = os.path.join(self.tmp, "config dir")
        self.root = os.path.join(self.tmp, "plugin root")
        for folder in (self.home, self.config, os.path.join(self.root, ".claude-plugin")):
            os.makedirs(folder)
        self.data = os.path.join(self.tmp, "data")  # not created: the hook makes it when it needs it
        self.env = dict(os.environ, HOME=self.home, USERPROFILE=self.home, CLAUDE_CONFIG_DIR=self.config,
                        CLAUDE_PLUGIN_DATA=self.data, CLAUDE_PLUGIN_ROOT=self.root)
        self.plugin("0.1.0")
        self.rule_file = os.path.join(self.config, "rules", "rigor-core.md")
        os.mkdir(os.path.dirname(self.rule_file))
        self.write(self.rule_file, b"# rigor core\n")  # the rule files are installed

    def write(self, path, content):
        raw = content if isinstance(content, bytes) else json.dumps(content).encode("utf-8")
        with open(path, "wb") as f:
            f.write(raw)

    def plugin(self, version):
        self.write(os.path.join(self.root, ".claude-plugin", "plugin.json"), {"name": "rigor", "version": version})

    def rules(self, content, config=None):
        self.write(os.path.join(config or self.config, "rigor-install.json"), content)

    def run_hook(self, stdin=STARTUP):
        p = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, env=self.env, timeout=30)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        return p.stdout.decode("utf-8")

    def message(self):
        out = json.loads(self.run_hook())
        self.assertEqual(list(out), ["systemMessage"])
        return out["systemMessage"]

    def run_in_process(self, day):
        """Run the hook's main with the clock set to `day`; return what it printed."""
        hook = load_hook()
        out = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(hook, "today", lambda: day), contextlib.redirect_stdout(out):
            hook.main()
        return out.getvalue()

    def stamp(self):
        with open(os.path.join(self.data, STAMP), "rb") as f:
            return f.read().decode("ascii")

    def test_missing_manifest_prints_nothing(self):
        self.assertEqual(self.run_hook(), "")
        self.assertFalse(os.path.exists(self.data))  # nothing to remember

    # --- the plugin without its rule files ---

    def test_absent_rule_files_tell_the_user_how_to_install_them(self):
        shutil.rmtree(os.path.dirname(self.rule_file))
        text = self.message()
        self.assertEqual(text, NOTICE)
        self.assertIn("rule files are not installed", text)
        self.assertIn("the method is not in force", text)
        self.assertIn("`python install.py install`", text)
        self.assertIn("https://github.com/seetrex-ai/rigor", text)
        self.assertTrue(text.isascii() and len(text) < 300, text)
        self.assertEqual(os.listdir(self.data), [STAMP])
        self.assertEqual(self.stamp(), datetime.date.today().isoformat())
        self.assertEqual(os.listdir(self.config), [])  # the configuration is only read

    def test_every_shape_of_absent_rule_files_is_reported(self):
        os.remove(self.rule_file)  # a rules folder with other people's rules in it
        self.write(os.path.join(self.config, "rules", "my-own-rule.md"), b"x")
        self.assertEqual(self.message(), NOTICE)
        shutil.rmtree(self.data)
        os.mkdir(self.rule_file)  # a folder is not the rule file
        self.assertEqual(self.message(), NOTICE)
        shutil.rmtree(self.data)
        shutil.rmtree(os.path.dirname(self.rule_file))
        self.write(os.path.dirname(self.rule_file), b"a file called rules")
        self.assertEqual(self.message(), NOTICE)
        shutil.rmtree(self.data)
        self.rules({"version": "0.1.0"})  # a manifest that agrees with the plugin changes nothing
        self.assertEqual(self.message(), NOTICE)

    def test_second_run_on_the_same_day_is_silent(self):
        os.remove(self.rule_file)
        self.assertEqual(self.message(), NOTICE)
        for _ in range(3):
            self.assertEqual(self.run_hook(), "")
        self.assertEqual(os.listdir(self.data), [STAMP])

    def test_notice_comes_back_the_next_day(self):
        os.remove(self.rule_file)
        notice = json.dumps({"systemMessage": NOTICE})
        self.assertEqual(self.run_in_process("2026-03-01"), notice)
        self.assertEqual(self.stamp(), "2026-03-01")
        self.assertEqual(self.run_in_process("2026-03-01"), "")
        self.assertEqual(self.run_in_process("2026-03-02"), notice)
        self.assertEqual(self.stamp(), "2026-03-02")
        self.assertEqual(self.run_in_process("2026-03-02"), "")
        self.assertEqual(self.run_in_process("2026-03-01"), notice)  # a clock set back: a different day
        # The same through the real clock: a stamp of another day does not silence the hook.
        self.write(os.path.join(self.data, STAMP), b"2001-01-01")
        self.assertEqual(self.message(), NOTICE)
        self.assertEqual(self.stamp(), datetime.date.today().isoformat())
        self.assertEqual(self.run_hook(), "")

    def test_unreadable_stamp_does_not_silence_the_notice(self):
        os.remove(self.rule_file)
        os.mkdir(self.data)
        for content in (b"", b"not a date", b"\xff\xfe", b"9" * 5000):
            self.write(os.path.join(self.data, STAMP), content)
            self.assertEqual(self.message(), NOTICE, content)
            self.assertEqual(self.run_hook(), "", content)

    def test_data_dir_that_cannot_be_written_shows_the_notice_every_time(self):
        os.remove(self.rule_file)
        blocker = os.path.join(self.tmp, "a file")
        self.write(blocker, b"x")
        stamp_is_a_folder = os.path.join(self.tmp, "data with a folder")
        os.makedirs(os.path.join(stamp_is_a_folder, STAMP))
        for data in (os.path.join(blocker, "data"),  # cannot be created: its parent is a file
                     blocker,                        # is a file itself
                     stamp_is_a_folder,              # the file to write is a folder
                     ""):                            # not given
            self.env["CLAUDE_PLUGIN_DATA"] = data
            for _ in range(2):
                self.assertEqual(self.message(), NOTICE, data)  # run_hook checks exit 0, no stderr
        del self.env["CLAUDE_PLUGIN_DATA"]
        for _ in range(2):
            self.assertEqual(self.message(), NOTICE)
        self.assertEqual(sorted(os.listdir(self.tmp)),
                         sorted(["home", "config dir", "plugin root", "a file", "data with a folder"]))
        self.assertEqual(os.listdir(self.home), [])

    def test_rule_files_present_print_nothing_and_write_nothing(self):
        for manifest in (None, {"version": "0.1.0"}, b"not json"):
            if manifest is not None:
                self.rules(manifest)
            self.assertEqual(self.run_hook(), "", manifest)
        self.assertFalse(os.path.exists(self.data))

    def test_versions_out_of_step_win_over_absent_rule_files_and_are_not_throttled(self):
        shutil.rmtree(os.path.dirname(self.rule_file))
        self.rules({"version": "0.0.9"})
        for _ in range(2):
            self.assertIn("are out of step", self.message())
        self.assertFalse(os.path.exists(self.data))

    def test_missing_config_dir_prints_nothing(self):
        shutil.rmtree(self.config)
        self.assertEqual(self.run_hook(), "")
        self.write(self.config, b"a file, not a folder")
        self.assertEqual(self.run_hook(), "")
        self.assertFalse(os.path.exists(self.data))

    def test_linked_rules_directory_is_not_followed(self):
        # A symlink on POSIX; on Windows a junction, which needs no privilege to create.
        rules = os.path.dirname(self.rule_file)
        shutil.rmtree(rules)
        outside = os.path.join(self.tmp, "outside")
        os.mkdir(outside)
        if os.name == "nt":
            p = subprocess.run(["cmd", "/c", "mklink", "/J", rules, outside], capture_output=True)
            if p.returncode != 0:
                self.skipTest("cannot create a junction here")
        else:
            os.symlink(outside, rules, target_is_directory=True)
        self.assertEqual(self.run_hook(), "")  # the target has no rule file: still nothing is said
        self.write(os.path.join(outside, "rigor-core.md"), b"x")
        self.assertEqual(self.run_hook(), "")
        self.assertFalse(os.path.exists(self.data))
        self.assertEqual(os.listdir(outside), ["rigor-core.md"])

    def test_link_decision_by_reparse_tag(self):
        hook = load_hook()
        folder, link = 0o040755, 0o120777

        def found(mode, attributes=None, tag=None):
            fields = {"st_mode": mode}
            if attributes is not None:
                fields["st_file_attributes"] = attributes
            if tag is not None:
                fields["st_reparse_tag"] = tag
            return type("Found", (), fields)()

        self.assertIs(hook.is_link(found(link)), True)
        self.assertIs(hook.is_link(found(folder)), False)  # POSIX: no attributes at all
        self.assertIs(hook.is_link(found(folder, 0x10, 0)), False)
        for tag in (0xA000000C, 0xA0000003, 0xA000001D, 0xA0001234, 0x20000042, 0, None):
            self.assertIs(hook.is_link(found(folder, 0x410, tag)), True, tag)
        for tag in (0x9000001A, 0x9000601A, 0x80000013):  # cloud placeholders, deduplication
            self.assertIs(hook.is_link(found(folder, 0x410, tag)), False, hex(tag))
            self.assertIs(hook.is_link(found(folder, 0x10, tag)), False, hex(tag))

    # --- the rules and the plugin out of step ---

    def test_equal_versions_print_nothing(self):
        self.rules({"version": "0.1.0", "files": []})
        self.assertEqual(self.run_hook(), "")

    def test_whitespace_around_a_version_is_ignored(self):
        self.rules({"version": " 0.1.0\n"})
        self.assertEqual(self.run_hook(), "")
        self.plugin("\t0.2.0 ")
        text = self.message()
        self.assertIn("rigor rules (version 0.1.0)", text)
        self.assertIn("rigor plugin (version 0.2.0)", text)
        self.rules({"version": "0.2.0"})
        self.assertEqual(self.run_hook(), "")

    def test_manifest_with_a_byte_order_mark_is_read(self):
        self.rules(b'\xef\xbb\xbf{"version": "0.0.9"}\r\n')  # as some editors write it
        text = self.message()
        self.assertIn("rigor rules (version 0.0.9)", text)
        self.assertIn("rigor plugin (version 0.1.0)", text)

    def test_different_versions_warn_the_user(self):
        self.rules({"version": "0.1.0"})
        self.plugin("0.2.0")
        text = self.message()
        self.assertIn("rigor rules (version 0.1.0)", text)
        self.assertIn("rigor plugin (version 0.2.0)", text)
        self.assertIn("are out of step", text)
        self.assertTrue(text.isascii() and len(text) < 450, text)

    RULES_OLDER = ("The rigor rules (version {rules}) and the rigor plugin (version {plugin}) are out of step: "
                   "the rules are older. To update them, update your copy of "
                   "https://github.com/seetrex-ai/rigor (`git pull` in a clone), then `python install.py update` "
                   "from it.")
    PLUGIN_OLDER = ("The rigor rules (version {rules}) and the rigor plugin (version {plugin}) are out of step: "
                    "the plugin is older. To update it, run `claude plugin marketplace update rigor`, then "
                    "`claude plugin update rigor@rigor --scope user`; if it stays behind, see docs/INSTALLER.md "
                    "in https://github.com/seetrex-ai/rigor.")
    EITHER_OLDER = ("The rigor rules (version {rules}) and the rigor plugin (version {plugin}) are out of step. "
                    "If the rules are the older side, update your copy of "
                    "https://github.com/seetrex-ai/rigor (`git pull` in a clone), then `python install.py update` "
                    "from it. If the plugin is, run `claude plugin marketplace update rigor`, then "
                    "`claude plugin update rigor@rigor --scope user`; if it stays behind, see docs/INSTALLER.md "
                    "in https://github.com/seetrex-ai/rigor.")

    def out_of_step(self, rules, plugin, expected):
        self.rules({"version": rules})
        self.plugin(plugin)
        self.assertEqual(self.message(), expected.format(rules=rules, plugin=plugin))

    def test_intent_the_notice_names_the_older_side_and_its_remedy(self):
        # Decision: "run the installer's update" helps only when the rules are the older
        # side. When the plugin is, the installer already ran and running it again changes
        # nothing: the notice must give the two `claude plugin` commands that update the
        # plugin instead. Neither remedy names a folder the plugin is read from: with a
        # pinned catalog the plugin is a copy in Claude Code's cache, whether the
        # marketplace was added from GitHub or from a folder.
        for rules, plugin in (("0.1.0", "0.2.0"), ("0.2.0", "0.10.0"), ("0.9.9", "1.0"), ("0.2", "0.2.1"),
                              ("1", "1.0.1"), ("0.2.0", "0.2.0.1"), ("00.1", "0.2.0")):
            self.out_of_step(rules, plugin, self.RULES_OLDER)
            self.out_of_step(plugin, rules, self.PLUGIN_OLDER)  # the same pair, the other way round
        self.assertNotIn("install.py", self.PLUGIN_OLDER)
        self.assertNotIn("claude plugin", self.RULES_OLDER)
        self.assertIn("`python install.py update`", self.RULES_OLDER)
        self.assertIn("`claude plugin marketplace update rigor`, then "
                      "`claude plugin update rigor@rigor --scope user`", self.PLUGIN_OLDER)
        for remedy in ("`python install.py update`", "`claude plugin marketplace update rigor`",
                       "`claude plugin update rigor@rigor --scope user`"):
            self.assertIn(remedy, self.EITHER_OLDER)
        for text in (self.RULES_OLDER, self.PLUGIN_OLDER, self.EITHER_OLDER):
            self.assertNotIn("read from", text)
            self.assertNotIn("added from", text)
        for text in (self.RULES_OLDER, self.PLUGIN_OLDER, self.EITHER_OLDER):
            self.assertTrue(text.isascii() and len(text.format(rules="0.10.0", plugin="0.11.0")) < 450, text)

    def test_versions_that_cannot_be_ordered_get_both_remedies(self):
        for rules, plugin in (("0.2.0", "0.2.0-rc1"), ("0.2.0-rc1", "0.2.0"), ("v0.1.0", "0.2.0"), ("0.1.0", "next"),
                              ("0.2", "0.2.0"), ("0.2.0", "0.02.0"), ("1.0", "1"), ("0..1", "0.2"), ("0.1.", "0.2"),
                              ("0.1.0", "0.-2.0"), ("0.1.0", "0.\u0662.0"), ("0.1.0", "0.2.0 beta"),
                              ("0.1.0", "9" * 40)):
            self.out_of_step(rules, plugin, self.EITHER_OLDER)

    def test_unreadable_manifest_prints_nothing(self):
        self.plugin("0.2.0")
        for content in (b"", b"not json", b"\xff\xfe", b"[]", b'"0.1.0"', b"null", b"{}", b'{"version": 1}',
                        b'{"version": null}', b'{"version": ""}', b'{"version": " "}', b'{"version": "\\t\\n"}',
                        b'{"version": ["0.1.0"]}'):
            self.rules(content)
            self.assertEqual(self.run_hook(), "", content)
        os.remove(os.path.join(self.config, "rigor-install.json"))
        os.mkdir(os.path.join(self.config, "rigor-install.json"))
        self.assertEqual(self.run_hook(), "")

    def test_unreadable_plugin_manifest_prints_nothing(self):
        self.rules({"version": "0.0.9"})
        for content in (b"not json", b"[]", b'{"name": "rigor"}', b'{"version": ""}', b'{"version": "  "}'):
            self.write(os.path.join(self.root, ".claude-plugin", "plugin.json"), content)
            self.assertEqual(self.run_hook(), "", content)
        shutil.rmtree(self.root)
        self.assertEqual(self.run_hook(), "")

    def test_config_dir_falls_back_to_the_home(self):
        self.rules({"version": "0.0.9"})  # in a directory that is no longer the configuration
        self.env["CLAUDE_CONFIG_DIR"] = ""
        self.assertEqual(self.run_hook(), "")
        os.mkdir(os.path.join(self.home, ".claude"))
        self.rules({"version": "0.0.8"}, os.path.join(self.home, ".claude"))
        self.assertIn("version 0.0.8", self.message())
        del self.env["CLAUDE_CONFIG_DIR"]
        self.assertIn("version 0.0.8", self.message())

    def test_plugin_root_falls_back_to_the_folder_of_the_script(self):
        with open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            real = json.load(f)["version"]
        del self.env["CLAUDE_PLUGIN_ROOT"]
        self.rules({"version": real})
        self.assertEqual(self.run_hook(), "")
        self.rules({"version": real + ".1"})
        self.assertIn(f"rigor plugin (version {real})", self.message())

    def test_stdin_is_irrelevant(self):
        self.rules({"version": "0.3.0"})
        for stdin in (b"", b"not json", b"[]"):
            self.assertIn("version 0.3.0", json.loads(self.run_hook(stdin))["systemMessage"])


if __name__ == "__main__":
    unittest.main()
