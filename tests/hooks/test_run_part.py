"""tests/run_part.py shares a folder of tests between machines without losing one."""
import importlib.util, os, re, subprocess, sys, tempfile, unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
SCRIPT = os.path.join(ROOT, "tests", "run_part.py")
spec = importlib.util.spec_from_file_location("run_part", SCRIPT)
run_part = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_part)

SAMPLE = "import unittest\nclass T(unittest.TestCase):\n" + "".join(
    "    def test_%d(self): %s\n" % (n, "self.fail()" if n == 3 else "pass") for n in range(5))


# What ci.yml must say about Windows with Python 3.8, comments and blank lines aside.
GATE = """\
    name: test (windows-latest, python 3.8)
    needs: test-windows-py38-parts
    if: always()
    runs-on: ubuntu-latest
    timeout-minutes: 5
    steps:
      - name: Both parts passed
        env:
          RESULT: ${{ needs.test-windows-py38-parts.result }}
        run: test "${RESULT}" = success"""
PARTS_HEAD = """\
    name: windows python 3.8 (part ${{ matrix.part }} of 2)
    runs-on: windows-latest
    timeout-minutes: 20
    defaults:
      run:
        shell: bash
    strategy:
      fail-fast: false
      matrix:
        part: [1, 2]"""
ONCE = "matrix.part == 2"
STEPS = [
    ("Check out", None, None),
    ("Set up Python 3.8", None, None),
    ("Hook tests", None, "python tests/run_part.py ${{ matrix.part }} 2 tests/hooks"),
    ("Installer tests", ONCE, "python -m unittest discover -s tests/installer -v"),
    ("Set up Node.js", ONCE, None),
    ("Install the Claude Code CLI", ONCE, 'npm install --global "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}"'),
    ("Validate the marketplace", ONCE, "claude plugin validate . --strict"),
    ("Validate plugin rigor", ONCE, "claude plugin validate plugins/rigor --strict"),
]


class RunPart(unittest.TestCase):
    def run_sample(self, part, parts, files):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in files.items():
                with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                    f.write(text)
            done = subprocess.run([sys.executable, "-B", SCRIPT, str(part), str(parts), folder],
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        out = done.stdout.decode("utf-8", "replace")
        return done.returncode, re.findall(r"^(test_\d) ", out, re.MULTILINE)

    def test_every_test_runs_in_exactly_one_part_and_a_failure_fails_its_part(self):
        files = {"test_sample.py": SAMPLE}
        self.assertEqual(self.run_sample(1, 2, files), (0, ["test_0", "test_2", "test_4"]))
        self.assertEqual(self.run_sample(2, 2, files), (1, ["test_1", "test_3"]))

    def test_an_empty_part_and_a_file_that_does_not_load_fail(self):
        self.assertEqual(self.run_sample(1, 2, {})[0], 1)
        broken = {"test_a.py": "import no_such_module\n", "test_sample.py": SAMPLE.replace("self.fail()", "pass")}
        self.assertEqual([self.run_sample(part, 2, broken)[0] for part in (1, 2)], [1, 1])

    def test_a_part_that_does_not_exist_is_refused(self):
        for part in (0, 3):
            with self.assertRaises(ValueError):
                run_part.select(unittest.TestSuite(), part, 2)

    def test_ci_runs_every_part_and_the_required_check_waits_for_them(self):
        with open(os.path.join(ROOT, ".github", "workflows", "ci.yml"), encoding="utf-8") as f:
            text = re.sub(r"^ *#.*\n|\n(?=\n)| +#.*$", "", f.read(), flags=re.MULTILINE)
        jobs = dict(re.findall(r"^  ([\w-]+):\n(.*?)(?=^  [\w-]+:\n|\Z)", text, re.MULTILINE | re.DOTALL))
        # Whole, so that nothing can be added to it either. A skipped job counts as passed
        # for a required check: hence always() and the comparison.
        self.assertEqual(jobs["test-windows-py38"].strip("\n"), GATE)
        parts = jobs["test-windows-py38-parts"]
        head, steps = parts.split("    steps:\n")
        self.assertEqual(head.strip("\n"), PARTS_HEAD)
        found = []
        for step in re.split(r"^      - ", steps, flags=re.MULTILINE)[1:]:
            keys = dict(re.findall(r"^(?:        )?([\w-]+): *(.*)$", step, re.MULTILINE))
            self.assertLessEqual(set(keys), {"name", "if", "run", "uses", "with"}, step)
            found.append((keys["name"], keys.get("if"), keys.get("run")))
        self.assertEqual(found, STEPS)
        self.assertEqual(re.findall(r"python-version: (.*)", steps), ['"3.8"'])


if __name__ == "__main__":
    unittest.main()
