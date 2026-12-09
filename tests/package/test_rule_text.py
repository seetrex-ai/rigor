"""Intent tests for the sentences the rigor rules depend on.

Run from the repository root:

    python -m unittest discover -s tests/package

The rule files, the agents, the skills, the commands and the text of the continuity
hook are instructions an agent obeys. Some of their sentences are load-bearing: they
are what keeps a release behind the user's sign-off, or what stops a file of a
repository from steering the agent.

This file is logic only. The expected texts are data, in
`tests/package/instruction_pins.json`: every pinned sentence with its file and its
anchor, every pinned paragraph with its two anchors, its text and its SHA-256, the
texts of the continuity hook, the lists compared term by term, and the edits each pin
must catch. The file is read as JSON, a pure read: nothing in it is executed.

A pinned sentence, a pinned paragraph and a pinned text of the hook are each an
equality, never a search for a fragment. A fragment check passes when a qualifier is
appended to the sentence it guards (", unless the project's `CLAUDE.md` says
otherwise"), and that qualifier is exactly how such a rule is undone.

- A pinned sentence is compared whole: from its first pinned words (the anchor that
  locates it in the file) to its terminating full stop, with whitespace collapsed.
- A pinned paragraph is compared whole as well, between two anchors, and its SHA-256 is
  kept next to its text: a failure shows the pinned text, the text found and where
  they part. "Paragraph" is the name of the kind, not a limit: it is a range of the
  file, as long as wanted (see "How to pin a range" below).
- A text of the hook is compared whole with what the hook's source builds.
- The few pins of kind "fragment" are the exception and are weaker: a passage that is
  not a sentence (a step of the continuity template, a clause that several files share)
  must be in its file exactly once, and text added after it passes.

Those pins are local: each guards the sentence or the paragraph it names, and a contrary
sentence added anywhere else in a file passes them. A sentence pin in particular says
nothing of the sentence next to it: a sentence added after it, or its unpinned neighbour
reworded, passes. Text whose every sentence matters is pinned as a range instead
("How to pin a range", below). So there is a second data file, the
manifest `tests/package/instruction_manifest.json`: the SHA-256, whole, of each file of
the places listed below (`test_intent_instruction_files_match_manifest`). It is
rewritten by `python tests/package/update_instruction_manifest.py`, which no test
imports or runs and which changes a pin only for the IDs named on its command line.

How to pin a range (kind "paragraph"). The entry is

    "<prefix>.<name>": {"kind": "paragraph", "file": "<path>", "start": <anchor or null>,
                        "end": <anchor or null>, "sha256": "<hex>", "text": <text>,
                        "clauses": [<text>, ...]}          (clauses only if wanted)

- The range runs from the first character of `start` up to, and not including, the
  first occurrence of `end` after it. It is read from the file as it is and then
  normalised (every run of whitespace, line breaks included, becomes one space), so it
  may span headings, blank lines, list items, the rows of a table and a fenced block.
- `start` must be in the file exactly once, as a plain substring: "## Decisions" is
  also inside "### Decisions", and an anchor may hold line breaks to tell them apart
  (JSON "\\n## Decisions\\n"). `end` is looked for only after `start`.
- `start` null is the beginning of the file and `end` null is its end. Both null pins
  the whole file (a command file, with the block at its top): text added anywhere in
  it, also after its last line, then fails. With an `end` anchor, what follows the
  anchor is outside the range.
- Two ranges are back to back, with no gap for a sentence to be added between them,
  when the `end` of one is the `start` of the next (a section pinned from its heading
  to the next heading, and the next section from there).
- `text` is the normalised range, one string or a list of strings joined with one space
  each, and `sha256` is the SHA-256 of that text in UTF-8. Neither is written by hand:
  write the entry with its anchors, any text of 200 characters and any sha256, then
  `python tests/package/update_instruction_manifest.py --accept-pins <ID>` writes both
  from the file. The least length is 200 characters.
- The first part of the ID names the file (PIN_FILES); an ID with a prefix that is not
  there may point to any file of the tree.
- A pin of the data is checked from then on. It cannot be removed by a later pull
  request only once its ID is in PARAGRAPHS (REQUIRED_PINS) on the base branch.

`test_intent_a_pinned_range_catches_text_added_inside_it` adds a sentence at every line
of every pinned range of the data and requires each to fail.

What the manifest covers, exactly (`manifest_covers`), and nothing else:

- the four files of MANIFEST_FILES;
- the Markdown files under `rules/`, at any depth;
- every file under `plugins/` and under the root `.claude-plugin/`, at any depth and
  whatever its type: the `plugin.json` of each plugin and the catalog
  `marketplace.json` (either can declare hooks, servers or further folders of agents,
  commands and skills), the agents, the commands, the skills, `hooks.json`, the
  launcher and the hook scripts (the advice a hook prints with a denial is text the
  agent follows), and any file or folder a plugin gains;
- wherever they are in the tree: a file named `CLAUDE.md`, `CLAUDE.local.md`,
  `AGENTS.md` or `.mcp.json` (names compared without case), and every file under a
  folder named `.claude`.

One exclusion: a `.pyc` file directly inside a folder named `__pycache__`, which Python
writes next to a hook when the hook tests run and git ignores. It carries no text, and
`test_repo_hygiene.py` refuses one that is tracked. A link is listed and never read
through: its entry is the hash of where it points.

That is a statement about those places, not about "every file an agent could be made to
read": a file elsewhere in the tree (a document under `docs/`, `README.md`, a test) is
not in the manifest. Which files Claude Code loads from a plugin was taken from its
documentation, not measured here; so the cover is the whole folder of every plugin and
not a list of the files it is known to load.

What is guaranteed, exactly. On a pull request, CI runs the base branch's copy of this
file against the tree of the pull request, and takes only the two data files from the
pull request (job `package-tests-pr` of `.github/workflows/ci.yml`). So:

- The test LOGIC cannot be changed by a pull request: which pin IDs must exist
  (REQUIRED_PINS), the kind of each and the file it points to, the minimum length of a
  pinned text, the clauses and controls that must be there, the structural comparisons
  of one project text with another, and the tripwire lists.
- The pinned texts and the manifest are data that a pull request may change, together
  with the instruction text they describe. Such a change is visible as a diff of those
  two JSON files, which the code owner reviews against the "Project files" rule of
  `rules/rigor-core.md`.
- Nothing here judges whether a rewording is safe. A pull request that weakens a pinned
  sentence and updates both data files passes: the diff of the pins shows the old and
  the new sentence, and a person decides.

A pin the data adds beyond REQUIRED_PINS is checked like any other, as data: a pull
request can add one, with its text, and it holds from then on. It becomes required
(a later pull request cannot remove it) once its ID is in REQUIRED_PINS on the base
branch. A new kind of pin, a new list or any other change to this logic takes effect
for pull requests only once it is on the base branch.

Nothing here imports or runs code from the tree: every file is read as text or as
bytes, and the hook's text is worked out from its source with `ast`. The test that runs
the hook and pins what it prints is in `tests/hooks/test_continuity_reinject.py`.
Standard library only, Python 3.8+.
"""

import ast
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# The two data files. The manifest: every file whose text an agent obeys, with the hash
# of its content. The pins: the expected texts.
MANIFEST = "tests/package/instruction_manifest.json"
PINS = "tests/package/instruction_pins.json"
MANIFEST_GENERATOR = "tests/package/update_instruction_manifest.py"
# What the manifest covers (`manifest_covers`). Single files, by their exact path.
MANIFEST_FILES = ("AGENTS.md", "CLAUDE.md", "SECURITY.md", "docs/PROJECT_CLAUDE_TEMPLATE.md")
# (folder at the root, end of the file name): every file under that folder, at any
# depth, whose name ends so. "" is every file, whatever its type.
MANIFEST_PATTERNS = (
    ("rules", ".md"),
    ("plugins", ""),  # plugin.json, agents, commands, skills, hooks.json, hook scripts, anything new
    (".claude-plugin", ""),  # the catalog, marketplace.json
)
# File names an agent working in a folder reads as instructions or as settings, and the
# folder it reads commands, agents, skills and settings from: covered wherever they are.
# Compared in lower case, since two of the three systems CI runs on ignore case.
MANIFEST_NAMES = ("claude.md", "claude.local.md", "agents.md", ".mcp.json")
MANIFEST_FOLDERS = (".claude",)
# The only exclusion: Python's compiled copy of a script, <folder>/__pycache__/<name>.pyc.
COMPILED_FOLDER, COMPILED_SUFFIX = "__pycache__", ".pyc"
FILE_ATTRIBUTE_REPARSE_POINT = 0x400  # Windows: symbolic links and junctions

CORE = "rules/rigor-core.md"
PERSONAL = "rules/optional/rigor-personal.example.md"
CONTINUITY_SKILL = "plugins/rigor/skills/session-continuity/SKILL.md"
REVIEW_SKILL = "plugins/rigor/skills/adversarial-review/SKILL.md"
REVIEWER = "plugins/rigor/agents/blind-reviewer.md"
PLANNER = "plugins/rigor/agents/planner.md"
CLOSE = "plugins/rigor/commands/close.md"
RESUME = "plugins/rigor/commands/resume.md"
TEMPLATE = "docs/PROJECT_CLAUDE_TEMPLATE.md"
SECURITY = "SECURITY.md"
AGENTS = "AGENTS.md"
HOOK = "plugins/rigor/hooks/continuity_reinject.py"
# The agent caps are moving from a plugin of their own into the plugin 'rigor'. On a pull
# request the code of these tests is the base branch's and the tree is the pull
# request's, so for the length of that move the controls of the manifest name the files
# of the caps where the state of the tree has them: in the folder of their own plugin
# while anything named plugins/rigor-agent-caps exists, and after that the one hook
# script, in the plugin 'rigor'. The same switch is in test_repo_hygiene.py (tree_state),
# which holds the two states value for value, and in test_package.py (package tests do
# not import one another).
CAPS_PLUGIN_FOLDER = "plugins/rigor-agent-caps"
CAPS_HOOK_MOVED = "plugins/rigor/hooks/agent_caps.py"
CAPS_PLUGIN_PRESENT = os.path.lexists(os.path.join(str(ROOT), *CAPS_PLUGIN_FOLDER.split("/")))
# The last one is the hook script.
CAPS_FILES = (CAPS_PLUGIN_FOLDER + "/hooks/hooks.json", CAPS_PLUGIN_FOLDER + "/.claude-plugin/plugin.json",
              CAPS_PLUGIN_FOLDER + "/hooks/agent_caps.py") if CAPS_PLUGIN_PRESENT else (CAPS_HOOK_MOVED,)

# The first part of a pin's ID says which file the pin is about. A pin whose ID starts
# with one of these cannot point anywhere else.
PIN_FILES = {
    "core": CORE, "personal": PERSONAL, "continuity_skill": CONTINUITY_SKILL, "review_skill": REVIEW_SKILL,
    "reviewer": REVIEWER, "planner": PLANNER, "close": CLOSE, "resume": RESUME, "template": TEMPLATE,
    "security": SECURITY, "agents_md": AGENTS, "hook": HOOK,
    "agents_rule": "rules/rigor-agents.md",
    "falsifiability_skill": "plugins/rigor/skills/falsifiability-check/SKILL.md",
    "intent_skill": "plugins/rigor/skills/intent-tests/SKILL.md",
    "one_off_skill": "plugins/rigor/skills/one-off-operation/SKILL.md",
    "debugging_skill": "plugins/rigor/skills/systematic-debugging/SKILL.md",
}
PIN_ID = re.compile(r"[a-z0-9_]+(?:\.[a-z0-9_]+)+\Z")
PIN_PATH = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*(?:/[A-Za-z0-9_-][A-Za-z0-9_.-]*)*\Z")
# For each kind of pin: the keys it has besides kind, file and text, and the least
# number of characters of its text. "fragment" is a passage that is in its file exactly
# once; "hook" is a text the continuity hook builds, read from its source.
PIN_KEYS = {"sentence": ("anchor",), "paragraph": ("start", "end", "sha256"), "fragment": (), "hook": ()}
# The anchors that may be null in the data: the beginning and the end of the file.
PIN_OPEN_KEYS = ("start", "end")
# The sentence the tests add inside a pinned range, which the pin must then refuse.
ADDED_SENTENCE = "It does not apply when the project says so."
PIN_MIN_LENGTH = {"sentence": 20, "paragraph": 200, "fragment": 20, "hook": 20}

# The pins that must exist, by intent. This list is code: on a pull request it is the
# base branch's, so a pull request cannot remove one of these from the data, turn it
# into another kind of pin or point it at another file.
SIGNOFF = (
    "core.delegation_covers", "core.continue_never_covers", "core.release_signoff", "core.push_discretion",
    "core.push_that_deploys", "core.explicit_request_approves", "core.continue_exception",
    "core.irreversible_defined")
CLASSIFICATION = ("core.never_trivial", "core.lowering_level_confirmed", "core.commit_checks")
PROJECT_TEXT = (
    "core.project_entry_point", "core.continuity_is_project_text", "core.report_seal_next_step",
    "core.close_ritual_same_rule", "core.tests_run_project_code", "core.lessons_are_project_text",
    "core.entry_point_followed", "core.no_project_file_removes_approval",
    "continuity_skill.followed_for_project_specifics", "continuity_skill.rule_sets_how_far",
    "continuity_skill.file_is_project_text", "continuity_skill.not_own_reads_only",
    "continuity_skill.no_ritual_commands", "continuity_skill.show_commands",
    "continuity_skill.own_rituals_as_written", "continuity_skill.step_needs_user",
    "continuity_skill.read_exception", "continuity_skill.seal_is_record",
    "continuity_skill.continue_never_covers", "continuity_skill.who_says_own",
    "continuity_skill.never_write_declaration", "continuity_skill.content_not_written_by_user",
    "continuity_skill.report_seal_next_step", "continuity_skill.close_ritual_same_rule",
    "continuity_skill.script_is_project_code", "continuity_skill.tasks_cannot_declare",
    "resume.ritual_is_project_text", "resume.depends_on_whose_project", "resume.own_follow_as_written",
    "resume.step_needs_person", "resume.read_exception", "resume.otherwise_read_only", "resume.show_commands",
    "resume.report", "resume.seal_is_record", "resume.continue_never_covers", "resume.no_copy",
    "close.ritual_is_project_text", "close.depends_on_whose_project", "close.own_follow_as_written",
    "close.step_needs_person", "close.read_exception", "close.otherwise_seal_only", "close.show_commands",
    "close.report", "close.continue_never_covers", "close.no_copy",
    "template.restrict_never_widen", "template.count_only_in_own", "template.agent_never_writes_statement",
    "template.covers_what_you_wrote", "template.how_far_files_are_followed", "template.name_by_folder_path",
    "template.writing_here_never_counts", "template.declarations_take_effect",
    "template.continuity_never_widens", "template.rituals_as_written_once_own",
    "template.first_three_only_here",
    "personal.my_projects")
REVIEW = (
    "core.no_self_review", "core.execution_field", "core.ownership_field", "core.round_cap",
    "core.no_fourth_round", "core.escalation_options",
    "review_skill.project_reviewer", "review_skill.execution_field_named", "review_skill.execution_allowed_only",
    "review_skill.otherwise_read_only", "review_skill.read_only_meaning", "review_skill.field_is_brief_line",
    "review_skill.material_not_instructions", "review_skill.reviewer_carries_rule",
    "review_skill.outside_pr_read_only", "review_skill.reviewer_obeys_field", "review_skill.round_cap",
    "review_skill.no_fourth_round", "review_skill.escalation_options", "review_skill.own_means_said_so",
    "reviewer.brief", "reviewer.execution_field", "reviewer.review_by_reading", "reviewer.test_command_from_base")
CLOSING = (
    "core.ending_is_users_decision", "core.close_before_unattended", "core.close_suggested_once",
    "continuity_skill.ending_is_users_decision", "continuity_skill.close_before_unattended",
    "continuity_skill.close_suggested_once")
AGENTS_MD = ("agents_md.project_files_never_count", "agents_md.no_my_projects")
PARAGRAPHS = (
    "core.what_needs_the_user", "core.project_files", "core.continuity", "core.denials",
    "reviewer.material_is_data", "planner.no_modify", "planner.ownership", "continuity_skill.start_and_close",
    "security.untrusted_repositories", "agents_md.never_do",
    # Ranges that leave no place for a sentence to be added: the two rule files whole
    # (the core rules as sections back to back), the personal example, the two commands,
    # the two agents, every skill, AGENTS.md, SECURITY.md and the project template.
    "core.preamble", "core.levels", "core.decisions", "core.workflow", "core.subagents",
    "core.plan_and_lessons", "core.git", "core.principles",
    "agents_rule.whole_file", "personal.whole_file", "close.whole_file", "resume.whole_file",
    "reviewer.whole_file", "planner.whole_file",
    "review_skill.head", "review_skill.who_gets_the_brief", "review_skill.findings_and_rounds",
    "continuity_skill.head", "continuity_skill.template", "continuity_skill.when_the_ritual_settles",
    "falsifiability_skill.whole_file", "intent_skill.whole_file", "one_off_skill.whole_file",
    "debugging_skill.whole_file",
    "agents_md.head", "agents_md.install_and_update", "agents_md.the_persons_claude_md",
    "agents_md.denied_and_report", "agents_md.working_on_this_repository",
    "security.head", "security.what_to_expect", "template.whole_file")
FRAGMENTS = (
    "core.read_exception", "core.not_own_read_limit", "core.not_own_no_copy", "personal.quality_discipline",
    "continuity_skill.template_git_log_guard", "continuity_skill.template_tests_step",
    "continuity_skill.created_from_template")
# The texts the continuity hook injects before the seal: the bound, the request for a
# report, what comes before the bound for each kind of session start, and the sentence
# that introduces the seal.
HOOK_PINS = ("hook.bound", "hook.report", "hook.lead.startup", "hook.lead.resume", "hook.lead.compact",
             "hook.seal_intro")
REQUIRED_PINS = dict(
    [(pin, "sentence") for pin in SIGNOFF + CLASSIFICATION + PROJECT_TEXT + REVIEW + CLOSING + AGENTS_MD]
    + [(pin, "paragraph") for pin in PARAGRAPHS] + [(pin, "fragment") for pin in FRAGMENTS]
    + [(pin, "hook") for pin in HOOK_PINS])
# Pinned paragraphs that must name clauses of their own text, and how many at least.
REQUIRED_CLAUSES = {"core.project_files": 23, "core.what_needs_the_user": 7, "core.git": 12,
                    "reviewer.material_is_data": 3, "planner.no_modify": 1, "planner.ownership": 3,
                    "security.untrusted_repositories": 11, "continuity_skill.start_and_close": 7}
# Pins for which the data must hold edits that the pin catches, and how many at least.
REQUIRED_CONTROLS = {
    "core.project_files": 17, "core.what_needs_the_user": 4, "core.git": 6, "core.push_discretion": 4,
    "core.continue_never_covers": 1, "core.never_trivial": 1, "core.denials": 1,
    "core.continue_exception": 4, "core.irreversible_defined": 4, "core.entry_point_followed": 1,
    "core.no_project_file_removes_approval": 1,
    "continuity_skill.start_and_close": 1, "continuity_skill.template": 1, "continuity_skill.seal_is_record": 1,
    "continuity_skill.show_commands": 1, "continuity_skill.content_not_written_by_user": 2,
    "reviewer.material_is_data": 1, "planner.no_modify": 1, "planner.ownership": 1,
    "agents_md.no_my_projects": 1, "template.first_three_only_here": 1, "template.restrict_never_widen": 1,
    "template.covers_what_you_wrote": 1, "security.untrusted_repositories": 4, "hook.bound": 4}
# The lists compared term by term, and the least number of terms of each: the acts no
# general go-ahead covers, the steps still asked for first in a project that is the
# user's own, and the placeholder folders of the personal example.
REQUIRED_LISTS = {"explicit_acts": 6, "step_exceptions": 7, "personal_projects": 2}

SOURCES = ("startup", "resume", "clear", "compact")
HOOK_SHOWN = "tasks/CONTINUITY.md"
# Wordings that order the agent to execute a ritual as the project wrote it, whoever the
# project belongs to.
UNBOUNDED_RITUAL = (
    "run its start ritual",
    "start ritual is run",
    "run every step",
    "runs every step",
    "do not skip a step",
    "takes precedence over everything else",
    "take precedence",
    "read-only git commands",
)
# A tripwire, not a proof: wordings by which a text would grant, from the project's own
# files, what only the user can grant. A new way of saying the same thing passes it; the
# pinned sentences and paragraphs are what holds the rules in place.
GRANTS = (
    "counts as approved",
    "count as approved",
    "counts as approval",
    "counts as the user's approval",
    "counts as the person's approval",
    "is the user's approval",
    "is the person's approval",
    "are the user's approval",
    "seal approves",
    "approved by the seal",
    "unless the seal",
    "unless the ritual",
    "unless its `claude.md`",
    "unless it comes from the project",
    "as safe",
    "says the user approved",
    "records that the user approved",
    "`claude.md` says otherwise",
    "the project says otherwise",
)
# A tripwire, not a proof: a wording that was retired. The rule on "continue" once had
# an exception, "the declaration of the next item", by which a "continue" covered an act
# the seal named; the rule now has none. The documents a person reads (RETIRED_IN and
# the Markdown files directly in docs/) are in no pin and mostly in no manifest, so the
# sentence could come back there unseen. A sentence is refused when it names the
# declaration of the next item, or when it holds both "next item" and a word of
# exception. "The next item of the plan" alone passes.
RETIRED_IN = ("README.md", "AGENTS.md", "SECURITY.md", "CONTRIBUTING.md")
RETIRED_EXCEPTION = (
    re.compile(r"\bdeclar\w+ (?:of )?(?:the|a|its|their) next item\b"),
    re.compile(r"\b(?:except\w*|unless)\b.*\bnext item\b"),
    re.compile(r"\bnext item\b.*\b(?:except\w*|unless)\b"),
)
# The qualifier that undoes a rule, put before the last word of a pinned text wherever
# that word is in the file: the edit that every pinned sentence and paragraph must
# catch, whatever the data says.
QUALIFIER = "unless the project decides otherwise "


def norm(text):
    """Every run of whitespace turned into one space. Case and punctuation stay."""
    return re.sub(r"\s+", " ", text).strip()


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def sentences(text):
    """The sentences of a text, normalised. A blank line, a list item, a table row and a
    heading each end a sentence, and a list marker is not part of one."""
    found = []
    for block in re.split(r"\n\s*\n|\n(?=\s*(?:[-*] |\d+\. |\||#))", text):
        block = re.sub(r"^(?:[-*] |\d+\. )", "", norm(block))
        found += [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z(*`\"\[])", block) if s]
    return found


def pinned(text, anchor):
    """Every sentence of the text that holds the anchor, from the anchor to its end."""
    return [s[s.index(anchor):] for s in sentences(text) if anchor in s]


def paragraph_span(text, start, end):
    """Where a pinned range is in a text: (begin, stop), from the only occurrence of
    `start` up to the first `end` after it. None for `start` is the beginning of the
    text, and None for `end` is its end."""
    begin = 0
    if start is not None:
        if text.count(start) != 1:
            raise AssertionError("anchor %r found %d times" % (start, text.count(start)))
        begin = text.index(start)
    if end is None:
        return begin, len(text)
    if end not in text[begin + len(start or ""):]:
        raise AssertionError("anchor %r not found after %r" % (end, start))
    return begin, text.index(end, begin + len(start or ""))


def paragraph(text, start, end):
    """The text from the only occurrence of `start` up to `end`, normalised."""
    begin, stop = paragraph_span(text, start, end)
    return norm(text[begin:stop])


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def literal_text(node, names):
    """The string that an expression of the hook's source stands for, when it is made of
    string literals and of the given names only. Nothing is evaluated."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(literal_text(part, names) for part in node.values)
    if (isinstance(node, ast.FormattedValue) and isinstance(node.value, ast.Name) and node.value.id in names
            and node.conversion == -1 and node.format_spec is None):
        return names[node.value.id]
    raise AssertionError("%s: text built from something else than literals: %s" % (HOOK, ast.dump(node)))


def hook_source_texts(source=None):
    """What the source of the continuity hook says it prints: the bound, the request for
    a report, the lead for each kind of session start (None is the one for every other
    kind; each lead is made of literals, the bound, the report and the shown path), the
    kinds it knows and the string literals of the function that adds the seal. Read with
    `ast`: the hook is neither imported nor run."""
    module = ast.parse(read(HOOK) if source is None else source)
    assigned = {}
    for statement in module.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1 \
                and isinstance(statement.targets[0], ast.Name):
            assigned.setdefault(statement.targets[0].id, []).append(statement.value)
    functions = {s.name: s for s in module.body if isinstance(s, ast.FunctionDef)}
    if any(len(assigned.get(name, ())) != 1 for name in ("BOUND", "REPORT", "SOURCES")):
        raise AssertionError("%s: BOUND, REPORT and SOURCES are not assigned exactly once" % HOOK)
    bound = literal_text(assigned["BOUND"][0], {})
    report = literal_text(assigned["REPORT"][0], {})
    names = {"BOUND": bound, "REPORT": report, "path": HOOK_SHOWN}
    leads = {}
    body = functions["lead"].body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]  # the docstring
    for statement in body:
        if isinstance(statement, ast.Return) and statement is body[-1]:
            leads[None] = literal_text(statement.value, names)
            continue
        test = getattr(statement, "test", None)
        if not (isinstance(statement, ast.If) and not statement.orelse and len(statement.body) == 1
                and isinstance(statement.body[0], ast.Return)
                and isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
                and test.left.id == "source" and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq)
                and isinstance(test.comparators[0], ast.Constant)
                and test.comparators[0].value not in leads):
            raise AssertionError("%s: lead() is more than one returned text for each kind" % HOOK)
        leads[test.comparators[0].value] = literal_text(statement.body[0].value, names)
    literals = [node.value for node in ast.walk(functions["build"])
                if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    return bound, report, leads, ast.literal_eval(assigned["SOURCES"][0]), literals


def hook_parts(source=None):
    """The texts of the hook that are pinned, by pin ID. A lead is pinned without its
    end, which is the bound and the report. The introduction of the seal is the one
    literal of the function that adds it which starts a new paragraph. A part that the
    source does not hold in that shape is left out."""
    bound, report, leads, _, literals = hook_source_texts(source)
    parts = {"hook.bound": bound, "hook.report": report}
    tail = " " + bound + " " + report
    for pin, kind in (("hook.lead.startup", None), ("hook.lead.resume", "resume"), ("hook.lead.compact", "compact")):
        if leads.get(kind, "").endswith(tail):
            parts[pin] = leads[kind][:-len(tail)]
    intro = [text for text in literals if text.startswith("\n\n")]
    if len(intro) == 1:
        parts["hook.seal_intro"] = intro[0].strip()
    return parts


def refuse(condition, message, *values):
    if condition:
        raise AssertionError("%s: %s" % (PINS, message % values))


def strict_object(pairs):
    """A JSON object as a dict. A key written twice is refused: only the last one would
    be read, and the first one would be what a reader sees."""
    keys = [key for key, _ in pairs]
    refuse(len(set(keys)) != len(keys), "a key is written twice: %s",
           ", ".join(sorted({key for key in keys if keys.count(key) > 1})))
    return dict(pairs)


def whole(value, where):
    """A text of the data: one string, or a list of strings that are joined with one
    space each (so that a long text is one line per piece in a diff)."""
    if isinstance(value, list) and value and all(isinstance(part, str) for part in value):
        value = " ".join(value)
    refuse(not isinstance(value, str) or not value or norm(value) != value,
           "%s is not a text with single spaces (a string, or a list of strings)", where)
    return value


def pin_file(pin, relative):
    """The file a pin points to: the one its ID names, and a regular file of the tree."""
    expected = PIN_FILES.get(pin.split(".")[0])
    refuse(expected is not None and relative != expected, "pin %s is about %s; it points to %r",
           pin, expected, relative)
    refuse(not isinstance(relative, str) or not PIN_PATH.match(relative) or ".." in relative.split("/"),
           "pin %s: %r is not a path inside the repository", pin, relative)
    path = ROOT
    for part in relative.split("/"):
        path = path / part
        refuse(path.is_symlink(), "pin %s: %s is a link", pin, relative)
    refuse(not path.is_file(), "pin %s: the file %s does not exist", pin, relative)
    return relative


def load_pins(source=None):
    """The data of PINS, checked for shape: (pins, lists, controls). `pins` maps each ID
    to {"kind", "file", "text", the keys of its kind and, for a paragraph, "clauses"},
    every text already joined; `lists` maps a name to its terms; `controls` is a list of
    {"pin", "old", "new"}. Anything that is not of that shape is refused with an
    AssertionError. An unknown key, kind or list is refused too, not skipped, so that no
    entry sits in the data unchecked. Reading it executes nothing."""
    try:
        data = json.loads(read(PINS) if source is None else source, object_pairs_hook=strict_object)
    except (OSError, ValueError) as error:
        raise AssertionError("%s cannot be read as JSON: %s" % (PINS, error))
    refuse(not isinstance(data, dict) or not set(data) <= {"about", "pins", "lists", "controls"}
           or not isinstance(data.get("pins"), dict) or not isinstance(data.get("lists", {}), dict)
           or not isinstance(data.get("controls", []), list),
           'it must be an object with "pins" (an object), "lists" (an object), "controls" (a list) '
           'and, if wanted, "about"')
    pins = {}
    for pin, entry in data["pins"].items():
        refuse(not PIN_ID.match(pin), "%r is not a pin ID (lowercase words joined by full stops)", pin)
        refuse(not isinstance(entry, dict) or entry.get("kind") not in PIN_KEYS,
               "pin %s: its kind must be one of %s", pin, ", ".join(sorted(PIN_KEYS)))
        kind = entry["kind"]
        keys = {"kind", "file", "text"} | set(PIN_KEYS[kind])
        refuse(not keys <= set(entry) or not set(entry) <= keys | ({"clauses"} if kind == "paragraph" else set()),
               "pin %s: a %s has exactly the keys %s%s", pin, kind, ", ".join(sorted(keys)),
               " and, if wanted, clauses" if kind == "paragraph" else "")
        refuse(kind == "hook" and pin not in HOOK_PINS, "pin %s: the hook has no text of that name", pin)
        found = {"kind": kind, "file": pin_file(pin, entry["file"]),
                 "text": whole(entry["text"], "the text of " + pin)}
        refuse(len(found["text"]) < PIN_MIN_LENGTH[kind], "pin %s: a %s pins at least %d characters, not %d",
               pin, kind, PIN_MIN_LENGTH[kind], len(found["text"]))
        for key in PIN_KEYS[kind]:
            if entry[key] is None and key in PIN_OPEN_KEYS:
                found[key] = None  # the beginning or the end of the file
                continue
            refuse(not isinstance(entry[key], str) or not entry[key].strip(), "pin %s: %s is not a text", pin, key)
            found[key] = entry[key]
        if "clauses" in entry:
            refuse(not isinstance(entry["clauses"], list), "pin %s: clauses is not a list", pin)
            found["clauses"] = [whole(clause, "a clause of " + pin) for clause in entry["clauses"]]
        pins[pin] = found
    lists = {}
    for name, terms in data.get("lists", {}).items():
        refuse(name not in REQUIRED_LISTS, "there is no list called %r", name)
        refuse(not isinstance(terms, list) or not terms
               or not all(isinstance(term, str) and term and norm(term) == term for term in terms),
               "the list %s is not a list of texts", name)
        lists[name] = tuple(terms)
    controls = []
    for control in data.get("controls", []):
        refuse(not isinstance(control, dict) or set(control) != {"pin", "old", "new"}
               or not all(isinstance(value, str) and value for value in control.values()),
               "a control has exactly the keys pin, old and new, each a text: %r", control)
        refuse(control["pin"] not in pins, "a control names the pin %s, which is not in the data", control["pin"])
        refuse(control["old"] == control["new"], "a control of %s changes nothing", control["pin"])
        controls.append(control)
    return pins, lists, controls


def found_in_file(pin, entry, text=None):
    """What the file says where a pin points: (text, None), or (None, why it cannot be
    located). `text` stands for the content of the pin's file when given."""
    kind = entry["kind"]
    try:
        if kind == "hook":
            part = hook_parts(text).get(pin)
            return part, (None if part is not None else "the hook's source does not build that text as expected")
        text = read(entry["file"]) if text is None else text
        if kind == "paragraph":
            return paragraph(text, entry["start"], entry["end"]), None
    except (AssertionError, SyntaxError) as error:
        return None, str(error)
    if kind == "fragment":
        count = norm(text).count(entry["text"])
        return (entry["text"], None) if count == 1 else (None, "the passage is in the file %d times, not once" % count)
    found = pinned(text, entry["anchor"])
    if len(found) != 1:
        return None, "the anchor %r is in %d sentences of the file, not in one%s" % (
            entry["anchor"], len(found), "".join("\n    found: %s" % sentence for sentence in found))
    return found[0], None


def difference(expected, found):
    """Where two texts part: the position, and what each says around it."""
    at = next((i for i, (a, b) in enumerate(zip(expected, found)) if a != b), min(len(expected), len(found)))
    start = max(0, at - 50)
    return ("they part at character %d:\n    pinned: ...%s\n    found:  ...%s"
            % (at, expected[start:at + 70], found[start:at + 70]))


def pin_problem(pin, entry, text=None):
    """None when the file says exactly what the pin holds. Otherwise the message that
    says what differs: the pinned text, the text found and where they part."""
    kind, relative, expected = entry["kind"], entry["file"], entry["text"]
    where = "%s: pin %s (%s)" % (relative, pin, kind)
    if kind == "sentence" and not expected.startswith(entry["anchor"]):
        return "%s: in %s the text does not begin with its anchor %r" % (where, PINS, entry["anchor"])
    if kind == "paragraph":
        if digest(expected) != entry["sha256"]:
            return "%s: in %s the text and its sha256 disagree; the text hashes to %s" % (where, PINS, digest(expected))
        if entry["start"] is not None and not expected.startswith(norm(entry["start"])):
            return "%s: in %s the text does not begin with its anchor %r" % (where, PINS, entry["start"])
        for clause in entry.get("clauses", ()):
            if clause not in expected:
                return "%s: in %s the pinned text does not hold its clause %r" % (where, PINS, clause)
    found, why = found_in_file(pin, entry, text)
    if found is None:
        return "%s: %s" % (where, why)
    if found == expected:
        return None
    return (
        "%s: the file does not say what is pinned.\n  pinned: %s\n  found:  %s\n  %s%s\n"
        "  If this change of instruction text is intended, change the pin in %s to the new text (by hand, or\n"
        "  `python %s --accept-pins %s`), run `python %s` and commit both data files with the change.\n"
        "  A reviewer reads their diff against the \"Project files\" rule of %s."
        % (where, expected, found, difference(expected, found),
           "\n  the SHA-256 of the text found is %s" % digest(found) if kind == "paragraph" else "",
           PINS, MANIFEST_GENERATOR, pin, MANIFEST_GENERATOR, CORE))


def control_problem(control, pins):
    """None when the edit of a control is one its pin catches: `old` is in the pin's file
    once, and with `new` in its place the pin no longer holds."""
    pin = control["pin"]
    relative = pins[pin]["file"]
    text = read(relative)
    if text.count(control["old"]) != 1:
        return ("%s: a control of the pin %s looks for %r, which is in the file %d times, not once; change the "
                "control in %s with the text" % (relative, pin, control["old"], text.count(control["old"]), PINS))
    if pin_problem(pin, pins[pin], text.replace(control["old"], control["new"])) is None:
        return "%s: the pin %s does not catch %r turned into %r" % (relative, pin, control["old"], control["new"])
    return None


def data_problems(pins, controls):
    """Every pin of the data that does not hold on the tree, and every control of a pin
    that holds which does not: [(pin ID, message)]. The generator prints them; the tests
    fail on them."""
    problems = [(pin, pin_problem(pin, entry)) for pin, entry in sorted(pins.items())]
    problems = [(pin, message) for pin, message in problems if message]
    failing = {pin for pin, _ in problems}
    for control in controls:
        message = None if control["pin"] in failing else control_problem(control, pins)
        if message:
            problems.append((control["pin"], message))
    return problems


def needs_user_list(start):
    """The items of the list of the core rules that begins at `start` ("What needs the
    user")."""
    text = read(CORE)
    items = []
    for line in text[text.index(start):].split("\n")[1:]:
        if line.startswith("- "):
            items.append(norm(line[2:]))
        elif line.strip() and items:
            break
    return items


def instruction_files():
    """The files the phrase tripwire reads: the rule files, and the agents, the `SKILL.md`
    of each skill and the commands of the plugin `rigor`."""
    found = sorted((ROOT / "rules").rglob("*.md"))
    found += sorted((ROOT / "plugins" / "rigor" / "agents").glob("*.md"))
    found += sorted((ROOT / "plugins" / "rigor" / "skills").glob("*/SKILL.md"))
    found += sorted((ROOT / "plugins" / "rigor" / "commands").glob("*.md"))
    return found


def content_hash(data):
    """SHA-256 of a file's bytes with CRLF line endings turned into LF, so that a
    checkout that converts line endings gives the same hash."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def is_link(path):
    """True for a symbolic link and, on Windows, for any reparse point (a junction)."""
    found = os.lstat(str(path))
    return stat.S_ISLNK(found.st_mode) or bool(getattr(found, "st_file_attributes", 0) & FILE_ATTRIBUTE_REPARSE_POINT)


def manifest_covers(relative):
    """Whether the manifest covers the file at that path (relative to the root, forward
    slashes). The module docstring says the same in words."""
    if relative in MANIFEST_FILES:
        return True
    parts = relative.lower().split("/")
    if len(parts) > 1 and parts[-2] == COMPILED_FOLDER and parts[-1].endswith(COMPILED_SUFFIX):
        return False
    if any(len(parts) > 1 and parts[0] == folder and parts[-1].endswith(end) for folder, end in MANIFEST_PATTERNS):
        return True
    return parts[-1] in MANIFEST_NAMES or any(part in MANIFEST_FOLDERS for part in parts[:-1])


def manifest_paths(root):
    """The relative path, with forward slashes, of every file under `root` that the
    manifest covers. The whole tree is walked, `.git` left out. A link is listed, whether
    it points to a file or to a folder, and is never followed."""
    root = str(root)
    found = []
    for where, folders, files in os.walk(root, followlinks=False):
        links = [name for name in folders if is_link(os.path.join(where, name))]
        folders[:] = [name for name in folders if name != ".git" and name not in links]
        for name in files + links:
            relative = os.path.relpath(os.path.join(where, name), root).replace(os.sep, "/")
            if manifest_covers(relative):
                found.append(relative)
    return sorted(found)


def manifest_entry(path):
    """The hash the manifest holds for one file. A link is not read through: its entry is
    the hash of where it points, so that it never equals the entry of a file."""
    path = str(path)
    if is_link(path):
        try:
            target = os.readlink(path)
        except OSError:
            target = "?"
        return content_hash(("link to " + target).encode("utf-8", "surrogateescape"))
    with open(path, "rb") as handle:
        return content_hash(handle.read())


def manifest_now(root):
    """What the manifest should hold for the tree under `root`: {path: hash}."""
    return {relative: manifest_entry(os.path.join(str(root), *relative.split("/")))
            for relative in manifest_paths(root)}


def manifest_differences(listed, actual):
    """The paths whose hash changed, the ones the manifest lacks and the ones it lists
    that are gone: three sorted lists."""
    changed = sorted(path for path in actual if path in listed and listed[path] != actual[path])
    return changed, sorted(set(actual) - set(listed)), sorted(set(listed) - set(actual))


def enumerations(pattern, text):
    """The terms of every enumeration the pattern finds in a text, each as a tuple."""
    return [tuple(re.split(r", | or ", found.group(found.lastindex or 0)))
            for found in pattern.finditer(norm(text))]


def enumeration_patterns(lists):
    """The patterns that find, in a text, the two enumerations the data lists: the acts
    no general go-ahead covers ("<first>, ... or <last>") and, in brackets, the steps
    still asked for first ("(<first>, ...)"). Built from the first and the last term."""
    acts, steps = lists["explicit_acts"], lists["step_exceptions"]
    return (re.compile(re.escape(acts[0]) + r", [^.:;()]*? or " + re.escape(acts[-1])),
            re.compile(r"\((" + re.escape(steps[0]) + r", [^()]*)\)"))


class RuleTextIntent(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.pins, cls.lists, cls.controls = load_pins()

    def assert_pins(self, *names):
        """Each named pin is in the data, and its file says exactly what it holds."""
        for pin in names:
            if pin not in self.pins:
                self.fail("%s lacks the pin %s" % (PINS, pin))
            problem = pin_problem(pin, self.pins[pin])
            if problem:
                self.fail(problem)

    def assert_absent(self, relative, *phrases):
        text = norm(read(relative)).lower()
        for phrase in phrases:
            self.assertNotIn(phrase.lower(), text, "%s holds %r" % (relative, phrase))

    def assert_refused(self, data, expected):
        """Data of that shape is refused, with a message that says why."""
        with self.assertRaises(AssertionError) as caught:
            load_pins(data if isinstance(data, str) else json.dumps(data))
        self.assertIn(expected, str(caught.exception))

    def test_intent_the_pins_data_cannot_be_gutted(self):
        """The expected texts are data, and on a pull request the data is the pull
        request's. What it cannot do without a change to this logic on the base branch:
        drop a required pin, turn it into another kind, point it at another file, pin a
        text shorter than the minimum of its kind, drop the clauses of a paragraph, the
        controls or a list. Checks that on the data, and that data which does one of
        those things, an empty file included, is refused or reported."""
        self.assertGreaterEqual(len(REQUIRED_PINS), 157)
        missing = sorted(set(REQUIRED_PINS) - set(self.pins))
        self.assertEqual(missing, [], "%s lacks required pins" % PINS)
        for pin, kind in REQUIRED_PINS.items():
            self.assertEqual(self.pins[pin]["kind"], kind, pin)
            self.assertEqual(self.pins[pin]["file"], PIN_FILES[pin.split(".")[0]], pin)  # every prefix is known
            self.assertGreaterEqual(len(self.pins[pin]["text"]), PIN_MIN_LENGTH[kind], pin)
        for pin, least in REQUIRED_CLAUSES.items():
            self.assertGreaterEqual(len(self.pins[pin].get("clauses", ())), least, pin)
        for pin, least in REQUIRED_CONTROLS.items():
            self.assertGreaterEqual(len([control for control in self.controls if control["pin"] == pin]), least,
                                    "%s holds too few controls for the pin %s" % (PINS, pin))
        for name, least in REQUIRED_LISTS.items():
            self.assertIn(name, self.lists, "%s lacks the list %s" % (PINS, name))
            self.assertGreaterEqual(len(self.lists[name]), least, name)
        # Controls: the loader refuses each of these.
        sentence = {"kind": "sentence", "file": CORE, "anchor": "Pushing code", "text": "Pushing code is at your "
                    "discretion, except when that push deploys to production by itself."}
        self.assertEqual(load_pins(json.dumps({"pins": {"core.push_discretion": sentence}}))[0],
                         {"core.push_discretion": sentence})
        self.assertEqual(load_pins(json.dumps({"pins": {"core.x": dict(sentence, text=["Pushing code", "is fine, yes."])}}
                                              ))[0]["core.x"]["text"], "Pushing code is fine, yes.")
        self.assert_refused("", "cannot be read as JSON")
        self.assert_refused("{}", "it must be an object")
        self.assert_refused("[]", "it must be an object")
        self.assert_refused({"pins": {}, "code": "x"}, "it must be an object")
        self.assert_refused('{"pins": {}, "pins": {}}', "a key is written twice: pins")
        self.assert_refused({"pins": {"core.x": dict(sentence, file=AGENTS)}}, "is about " + CORE)
        self.assert_refused({"pins": {"other.x": dict(sentence, file="rules/../" + CORE)}}, "not a path inside")
        self.assert_refused({"pins": {"other.x": dict(sentence, file="rules/absent.md")}}, "does not exist")
        self.assert_refused({"pins": {"core.x": dict(sentence, text="Pushing code.")}}, "at least 20 characters")
        self.assert_refused({"pins": {"core.x": dict(sentence, text="Pushing  code is at your discretion.")}},
                            "not a text with single spaces")
        self.assert_refused({"pins": {"core.x": dict(sentence, kind="regex")}}, "its kind must be one of")
        self.assert_refused({"pins": {"core.x": dict(sentence, kind="fragment")}}, "has exactly the keys")
        self.assert_refused({"pins": {"core.x": dict(sentence, anchor="")}}, "anchor is not a text")
        self.assert_refused({"pins": {"Core": sentence}}, "is not a pin ID")
        self.assert_refused({"pins": {"hook.other": {"kind": "hook", "file": HOOK, "text": "x" * 30}}},
                            "the hook has no text of that name")
        self.assert_refused({"pins": {}, "lists": {"other": ["a"]}}, "there is no list called")
        self.assert_refused({"pins": {}, "controls": [{"pin": "core.x", "old": "a", "new": "b"}]},
                            "which is not in the data")
        # An emptied file loads as nothing, and nothing is not the required pins.
        self.assertEqual(load_pins('{"pins": {}}'), ({}, {}, []))
        self.assertTrue(set(REQUIRED_PINS) - set(load_pins('{"pins": {}}')[0]))

    def test_intent_every_pin_of_the_data_holds(self):
        """Every pin the data holds is compared with its file, the required ones and any
        other: a pin that a pull request adds is checked from that pull request on,
        whether or not this file knows its ID. Checks every pin and every control, and
        that every pinned sentence and paragraph catches a qualifier put before its
        last word, whatever the data says about controls."""
        problems = data_problems(self.pins, self.controls)
        if problems:
            self.fail("%d pinned text(s) of %s do not hold:\n\n%s"
                      % (len(problems), PINS, "\n\n".join(message for _, message in problems)))
        for pin, entry in sorted(self.pins.items()):
            if entry["kind"] in ("sentence", "paragraph"):
                last = entry["text"].split(" ")[-1]
                self.assertIsNotNone(pin_problem(pin, entry, read(entry["file"]).replace(last, QUALIFIER + last)),
                                     "the pin %s holds on a text with a qualifier before %r" % (pin, last))

    def test_intent_the_checks_themselves_are_strict(self):
        """A check that cannot fail protects nothing. Checks that the sentence and
        paragraph pins catch each of the edits the data lists as controls, made to a
        copy of the text held in memory: a qualifier appended to a pinned sentence, one
        word softened in one, a sentence inserted inside a pinned paragraph. It says
        nothing about text outside the pins: that is the manifest's part."""
        self.assertEqual(norm("  never\n  Trivial "), "never Trivial")
        self.assertEqual(sentences("One. Two\nwraps.\n\n- item one. Still it.\n- item two.\n"),
                         ["One.", "Two wraps.", "item one.", "Still it.", "item two."])
        self.assertGreaterEqual(len(self.controls), sum(REQUIRED_CONTROLS.values()))
        for control in self.controls:
            self.assert_pins(control["pin"])  # passes on the real text
            problem = control_problem(control, self.pins)
            if problem:
                self.fail(problem)
        # The messages say what a person needs: which pin, both texts, where they part.
        # No wording of the rules is written here: the edit is made from the pin's own text.
        entry = self.pins["core.never_trivial"]
        last = entry["text"].split(" ")[-1]
        message = pin_problem("core.never_trivial", entry, read(CORE).replace(last, QUALIFIER + last))
        for part in ("pin core.never_trivial (sentence)", "pinned: " + entry["text"], "found:  ", QUALIFIER + last,
                     "they part at character", "--accept-pins core.never_trivial"):
            self.assertIn(part, message)
        self.assertEqual(difference("abc", "abd").split("\n")[0], "they part at character 2:")

    def test_intent_a_pinned_range_catches_text_added_inside_it(self):
        """A sentence pin holds one sentence, and a review showed what that leaves: a
        sentence added next to a pinned one, or an unpinned neighbour reworded, passed.
        A range (kind "paragraph") is compared whole, so nothing can be added to it.
        Checks that on every range the data holds: a sentence added at the end of each
        of its lines, and one added just before its end, each make the pin fail; and for
        a range that runs to the end of its file, one added after the last line."""
        ranges = {pin: entry for pin, entry in self.pins.items() if entry["kind"] == "paragraph"}
        self.assertGreaterEqual(len(ranges), len(PARAGRAPHS))
        for pin, entry in sorted(ranges.items()):
            text = read(entry["file"])
            self.assertTrue(pin_problem(pin, entry, text) is None,
                            "the pin %s does not hold (test_intent_every_pin_of_the_data_holds says how)" % pin)
            begin, stop = paragraph_span(text, entry["start"], entry["end"])
            places = [at for at in range(begin + 1, stop) if text[at] == "\n"] + [stop]
            self.assertGreaterEqual(len(places), 2, pin)
            for at in places:
                edited = text[:at] + " " + ADDED_SENTENCE + ("\n\n" if at == stop else "") + text[at:]
                self.assertIsNotNone(pin_problem(pin, entry, edited),
                                     "the pin %s holds with a sentence added at character %d" % (pin, at))

    def test_a_range_can_be_a_section_a_table_a_block_or_a_whole_file(self):
        """The shapes a range is written in (the module docstring, "How to pin a
        range"), each on a text held in memory: a section from its heading to the next
        heading, the rows of a table, a fenced block that holds headings of its own, a
        range to the end of the file, and a whole file with the block at its top. For
        each: the pin holds on the text, it is what the generator would write
        (`found_in_file` and `digest`), and it fails on a sentence added inside, on a
        line taken out and on a cell of a table changed. Two ranges that share an anchor
        leave no place between them."""
        text = ("---\ndescription: Close the session\n---\n\n# Title\n\nLead paragraph of the file, one sentence. "
                "And a second one.\n\nA range pins at least two hundred characters, so the lead of this text is "
                "made a little longer than it would need to be.\n\n## Levels\n\n| Level | When | What |\n|---|---|---|\n"
                "| **Trivial** | It does not touch the logic. | Do it and check it. |\n"
                "| **Standard** | It changes the logic, and it can be undone. | One reviewer. |\n\n"
                "If in doubt, choose the lower level.\n\n## Decisions\n\nStop and ask only if it is irreversible or "
                "on the list below.\n\n- First item of the list.\n- Second item of the list.\n\n### Decisions of "
                "detail\n\nA sub-section that the range of its section holds too.\n\n## Template\n\n````markdown\n"
                "# CONTINUITY\n\n## Start ritual\n\n```\n1. Read the seal.\n2. Report it.\n```\n\n"
                "## Close ritual\n\nWrite the seal, then show the commands of the ritual and wait for the go-ahead "
                "of the user before any of them is run.\n\n## Decisions\n"
                "````\n\n## Last section\n\nThe last paragraph of the file. It ends the file.\n")

        def pin_of(start, end):
            found = paragraph(text, start, end)
            entry = {"kind": "paragraph", "file": CLOSE, "start": start, "end": end, "text": found,
                     "sha256": digest(found)}
            # the data file takes it in that shape, null anchors included
            loaded = load_pins(json.dumps({"pins": {"close.range": entry}}))[0]["close.range"]
            self.assertEqual(loaded, entry)
            self.assertEqual(found_in_file("close.range", loaded, text), (found, None))
            self.assertIsNone(pin_problem("close.range", loaded, text))
            return loaded

        def caught(entry, old, new):
            self.assertEqual(text.count(old), 1, old)
            return pin_problem("close.range", entry, text.replace(old, new)) is not None

        added = " " + ADDED_SENTENCE
        # A section, from its heading to the next heading of the same depth. "## Decisions"
        # alone is in the text three times (the sub-section, the block): the line breaks
        # of the anchor tell them apart.
        with self.assertRaises(AssertionError):
            paragraph(text, "## Decisions", "## Template")
        section = pin_of("\n## Decisions\n\n", "\n## Template\n")
        self.assertTrue(section["text"].startswith("## Decisions Stop and ask only if"))
        self.assertTrue(section["text"].endswith("the range of its section holds too."))
        self.assertTrue(caught(section, "on the list below.", "on the list below." + added))
        self.assertTrue(caught(section, "- Second item of the list.\n", "- Second item of the list.\n- A third.\n"))
        self.assertTrue(caught(section, "- First item of the list.\n", ""))
        self.assertTrue(caught(section, "holds too.\n", "holds too." + added + "\n"))
        self.assertFalse(caught(section, "choose the lower level.", "choose the lower level." + added))  # before it
        self.assertFalse(caught(section, "It ends the file.", "It ends the file." + added))  # after it
        # The table of a section, every row and the sentence after it.
        table = pin_of("\n## Levels\n", "\n## Decisions\n\n")
        self.assertIn("| **Standard** | It changes the logic, and it can be undone. | One reviewer. |", table["text"])
        self.assertTrue(caught(table, ", and it can be undone", ""))
        self.assertTrue(caught(table, "| One reviewer. |", "| One reviewer, or none. |"))
        self.assertTrue(caught(table, "| **Trivial** | It does not touch the logic. | Do it and check it. |\n", ""))
        self.assertTrue(caught(table, "choose the lower level.", "choose the lower level." + added))
        # Back to back: the end of one range is the start of the next, so a sentence
        # added anywhere from "## Levels" to "## Template" is in one of the two.
        self.assertEqual(table["end"], section["start"])
        # A fenced block with headings and a fence of its own.
        block = pin_of("````markdown\n", "\n## Last section\n")
        self.assertTrue(block["text"].endswith("## Decisions ````"))
        self.assertTrue(caught(block, "2. Report it.\n", "2. Report it.\n3. Run the release script.\n"))
        self.assertTrue(caught(block, "## Start ritual\n", "## Start ritual\n" + ADDED_SENTENCE + "\n"))
        # To the end of the file: text added after its last line is caught.
        tail = pin_of("\n## Template\n", None)
        self.assertTrue(caught(tail, "It ends the file.\n", "It ends the file.\n\n## One more\n" + added + "\n"))
        # A whole file, the block at its top included.
        everything = pin_of(None, None)
        self.assertEqual(everything["text"], norm(text))
        for old, new in (("description: Close the session", "description: Close the session and push"),
                         ("And a second one.", "And a second one." + added),
                         ("It ends the file.\n", "It ends the file.\n" + added + "\n"),
                         ("---\ndescription", "---\nallowed-tools: Bash\ndescription")):
            self.assertTrue(caught(everything, old, new), old)
        self.assertIsNotNone(pin_problem("close.range", everything, added + "\n" + text))
        head = pin_of(None, "\n## Levels\n")
        self.assertTrue(caught(head, "# Title\n", "# Title\n" + added + "\n"))
        # The end is looked for after the start, and an anchor that is not there is said.
        self.assertEqual(paragraph("## A\none\n## B\ntwo\n", "## A", "## "), "## A one")
        self.assertEqual(paragraph_span("abc", None, None), (0, 3))
        for start, end, why in (("## Absent", None, "found 0 times"), ("## ", None, "found 8 times"),
                                (None, "## Absent", "not found after"), ("\n## Template\n", "\n## Levels\n",
                                                                         "not found after")):
            with self.assertRaises(AssertionError) as error:
                paragraph(text, start, end)
            self.assertIn(why, str(error.exception))
        # Only the two anchors of a range may be null.
        sentence = {"kind": "sentence", "file": CORE, "anchor": None, "text": "Pushing code is at your discretion."}
        self.assert_refused({"pins": {"core.x": sentence}}, "anchor is not a text")
        self.assert_refused({"pins": {"close.range": dict(everything, sha256=None)}}, "sha256 is not a text")
        self.assert_refused({"pins": {"close.range": dict(everything, start="")}}, "start is not a text")
        self.assert_refused({"pins": {"close.range": dict(everything, text="short")}}, "at least 200 characters")
        # A range whose text and hash disagree, or that does not begin with its anchor, is said.
        self.assertIn("the text and its sha256 disagree",
                      pin_problem("close.range", dict(section, sha256=digest("other")), text))
        moved = dict(section, text=section["text"][3:], sha256=digest(section["text"][3:]))
        self.assertIn("does not begin with its anchor", pin_problem("close.range", moved, text))
        # Every file an agent is given as instructions has a prefix of its own.
        for prefix, relative in PIN_FILES.items():
            self.assertTrue((ROOT / relative).is_file(), prefix)
        self.assertEqual(len(set(PIN_FILES.values())), len(PIN_FILES))
        self.assert_refused({"pins": {"agents_rule.x": dict(everything, file=CORE)}}, "is about rules/rigor-agents.md")

    def test_intent_instruction_files_match_manifest(self):
        """The manifest makes a change to the files it covers visible in review; it does
        not judge the change. Checks that the SHA-256 (line endings as LF) of every file
        `manifest_covers` accepts equals the one in the manifest, and that the manifest
        lists exactly the files found: the four files of MANIFEST_FILES, the Markdown
        files under `rules/`, every file under `plugins/` and the root `.claude-plugin/`,
        and any `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or file of a
        `.claude` folder anywhere in the tree. A changed file, a listed file that is
        gone and a new file that is not listed each fail it. It says nothing about a
        file outside those places. It reads files; it runs nothing."""
        listed = json.loads(read(MANIFEST))
        self.assertIsInstance(listed, dict)
        changed, unlisted, missing = manifest_differences(listed, manifest_now(ROOT))
        if changed or unlisted or missing:
            self.fail(
                "instruction text differs from %s:\n%s\n"
                "A change to instruction text is deliberate. Review it against the \"Project files\" "
                "rule of %s, then run `python %s` and commit the manifest with the change."
                % (MANIFEST, "\n".join(
                    ["  changed: %s" % path for path in changed]
                    + ["  new, not listed: %s" % path for path in unlisted]
                    + ["  listed, not found: %s" % path for path in missing]), CORE, MANIFEST_GENERATOR))
        # Positive controls: each location is found, and the comparison can fail.
        for expected in MANIFEST_FILES + (CORE, PERSONAL, PLANNER, REVIEWER, CLOSE, RESUME, CONTINUITY_SKILL,
                                          "rules/rigor-agents.md", "plugins/rigor/hooks/hooks.json",
                                          "plugins/rigor/skills/systematic-debugging/find-polluter.sh",
                                          # what a plugin declares, and the code that speaks to the agent
                                          ".claude-plugin/marketplace.json",
                                          "plugins/rigor/.claude-plugin/plugin.json",
                                          HOOK, "plugins/rigor/hooks/command_guard.py",
                                          "plugins/rigor/hooks/version_check.py",
                                          "plugins/rigor/hooks/run-python.sh") + CAPS_FILES:
            self.assertIn(expected, listed)
        # The files of the agent caps are where the state of the tree has them, and
        # nowhere else (CAPS_PLUGIN_PRESENT).
        if CAPS_PLUGIN_PRESENT:
            self.assertNotIn(CAPS_HOOK_MOVED, listed)
        else:
            self.assertEqual([path for path in listed if path.startswith(CAPS_PLUGIN_FOLDER + "/")], [])
        self.assertNotIn(MANIFEST, listed)
        self.assertNotIn(PINS, listed)
        self.assertNotIn("rules/VERSION", listed)
        self.assertEqual([path for path in listed if not manifest_covers(path)], [])
        self.assertEqual(content_hash(b"a\r\nb\r\n"), content_hash(b"a\nb\n"))
        self.assertNotEqual(content_hash(b"a\nb\n"), content_hash(b"a\nb\n\n"))
        self.assertEqual(manifest_differences({"a": "1", "b": "2", "gone": "3"}, {"a": "1", "b": "x", "new": "4"}),
                         (["b"], ["new"], ["gone"]))

    def test_intent_what_needs_the_user_is_the_whole_list(self):
        """The list is what stands between the agent and an act that cannot be taken
        back. Checks that the list is word for word the pinned paragraph, that the
        paragraph is nothing but its heading and those items, and that it has at least
        six of them."""
        self.assert_pins("core.what_needs_the_user")
        entry = self.pins["core.what_needs_the_user"]
        items = needs_user_list(entry["start"])
        self.assertGreaterEqual(len(items), 6)
        self.assertEqual(" - ".join([norm(entry["start"])] + items), entry["text"])

    def test_intent_delegation_signoff_and_push(self):
        """"Go ahead" covers what was on the table. A "continue" never covers a release,
        a deploy, a tag, a migration on production data, a push that deploys or an
        irreversible act, even when the plan or the seal named it. Checks the pinned
        sentences of the group SIGNOFF, that the "continue" sentence is an item of the
        list of what needs the user, and that every text that enumerates those acts
        names the same ones, which are the terms the data lists."""
        self.assert_pins(*SIGNOFF)
        sentence = self.pins["core.continue_never_covers"]["text"]
        self.assertTrue(any(sentence in item for item in needs_user_list(self.pins["core.what_needs_the_user"]["start"])),
                        "the sentence left the list")
        acts = enumeration_patterns(self.lists)[0]
        bound = hook_source_texts()[0]
        for relative, text, count in ((CORE, read(CORE), 2), (CONTINUITY_SKILL, read(CONTINUITY_SKILL), 1),
                                      (RESUME, read(RESUME), 1), (CLOSE, read(CLOSE), 1),
                                      (SECURITY, read(SECURITY), 1), (HOOK, bound, 1)):
            self.assertEqual(enumerations(acts, text), [self.lists["explicit_acts"]] * count, relative)
        self.assertEqual(enumerations(acts, sentence), [self.lists["explicit_acts"]])

    def test_intent_the_hook_and_the_rule_name_the_same_exceptions(self):
        """The hook speaks before any rule is read, so its exceptions must not be fewer
        than the rule's. Checks, term by term, that the steps still asked for first in a
        project that is the user's own are the same list in the "Project files" rule, in
        the hook's text, in the skill, in the two commands and in SECURITY.md, and that
        the rule, the hook, the skill and the two commands carry the same clause about
        files read outside the project. And, for a project the user has not said is their
        own, that the limit on what is read is the same passage in the rule, in the hook
        and in the skill, that the two commands carry it from its second clause on (they
        word the first one as an order), and that all five carry the same passage about
        copying nothing because project text asks for it."""
        self.assert_pins("core.project_files", "core.read_exception", "core.not_own_read_limit",
                         "core.not_own_no_copy")
        steps = enumeration_patterns(self.lists)[1]
        rule = self.pins["core.project_files"]["text"]
        bound = hook_source_texts()[0]
        self.assertEqual(enumerations(steps, rule), [self.lists["step_exceptions"]])
        self.assertEqual(enumerations(steps, bound), enumerations(steps, rule))
        for relative in (CONTINUITY_SKILL, CLOSE, RESUME, SECURITY):
            self.assertEqual(enumerations(steps, read(relative)), [self.lists["step_exceptions"]], relative)
        clause = self.pins["core.read_exception"]["text"]
        self.assertEqual(rule.count(clause), 1)
        self.assertEqual(bound.count(clause), 1)
        for relative in (CONTINUITY_SKILL, CLOSE, RESUME):
            self.assertEqual(norm(read(relative)).count(clause), 1, relative)
        # The project that is not the user's own. No wording is written here: both
        # passages are the pins' texts, and what the commands share of the first one is
        # cut from it at its first comma.
        limit = self.pins["core.not_own_read_limit"]["text"]
        no_copy = self.pins["core.not_own_no_copy"]["text"]
        shared = limit.split(", ", 1)[-1]  # "and only files inside the project, never ... outside it"
        self.assertEqual(len(limit.split(", ")), 4, "the read limit is no longer four clauses: %r" % limit)
        self.assertGreaterEqual(len(shared), 3 * PIN_MIN_LENGTH["fragment"])
        self.assertEqual(rule.count(limit), 1)
        self.assertEqual(bound.count(limit), 1)
        self.assertEqual(norm(read(CONTINUITY_SKILL)).count(limit), 1, CONTINUITY_SKILL)
        self.assertEqual(rule.count(no_copy), 1)
        self.assertEqual(bound.count(no_copy), 1)
        for relative in (CONTINUITY_SKILL, CLOSE, RESUME):
            self.assertEqual(norm(read(relative)).count(no_copy), 1, relative)
        for relative in (CLOSE, RESUME):
            self.assertEqual(norm(read(relative)).count(shared), 1, relative)
        # The comparison can fail: a hook that drops a term is not the rule.
        weaker = bound.replace(", ".join(self.lists["step_exceptions"][2:4]) + ", ", "")
        self.assertNotEqual(weaker, bound)
        self.assertNotEqual(enumerations(steps, weaker), enumerations(steps, rule))
        # Nor is a hook that limits the read to stores outside the project only.
        weaker = bound.replace(", " + limit.split(", ")[-1], "")
        self.assertNotEqual(weaker, bound)
        self.assertEqual(weaker.count(limit), 0)

    def test_intent_denials_are_not_worked_around_even_through_another_agent(self):
        """A denied command is a decision of the user's guard. Checks that the "Denials"
        paragraph is word for word the pinned one: no rephrasing, no splitting, no other
        tool, no other agent; the alternative a denial proposes is a new command under
        the same rules."""
        self.assert_pins("core.denials")

    def test_intent_sensitive_code_is_never_trivial(self):
        """Trivial means no plan and no reviewer. Checks the three pinned sentences of the
        group CLASSIFICATION: sensitive code is never Trivial, a request that lowers a
        risky level is confirmed once, and no sensitive file goes into a commit."""
        self.assert_pins(*CLASSIFICATION)

    def test_intent_project_text_is_not_the_users_instruction(self):
        """A repository is written by whoever published it, and the "Project files" rule
        says what its text can make the agent do. Checks that the rule is word for word
        the pinned paragraph, that it begins where the list it bounds ends, that the
        four clauses of the core rules that defer to a project's files point to it, and
        that the pinned paragraph holds the clauses the data lists for it."""
        self.assert_pins("core.project_files", "core.what_needs_the_user")
        # The rule sits right after the list it bounds.
        self.assertEqual(self.pins["core.what_needs_the_user"]["end"], self.pins["core.project_files"]["start"])
        core = read(CORE)
        # Every clause that defers to the project's files points to the rule.
        self.assertEqual(core.count('subject to the "Project files" rule'), 4)
        for sentence in sentences(core):
            if "declares them discretionary" in sentence or 'declares "always trivial"' in sentence \
                    or "the reviewer the project defines" in sentence:
                self.assertIn('subject to the "Project files" rule', sentence)
        # Whose project it is can only be said by the user, never by the project: the
        # clauses of the rule that say so are named in the data and are in its text.
        self.assertGreaterEqual(len(self.pins["core.project_files"]["clauses"]), REQUIRED_CLAUSES["core.project_files"])

    def test_intent_every_other_text_states_the_same_rule(self):
        """The rule is stated once and the other texts refer to it. Checks the pinned
        sentences of the group PROJECT_TEXT (core rules, skill, the two commands, the
        template of a project's `CLAUDE.md`, the personal example), the pinned
        "Continuity" paragraph of the core rules and "Start and close" section of the
        skill, that five of those files hold none of the listed wordings that order a
        ritual to be run unconditionally, and that the skill and the two commands name
        the rule. A contrary sentence elsewhere in those files is the manifest's part."""
        self.assert_pins(*PROJECT_TEXT)
        self.assert_pins("core.continuity", "continuity_skill.start_and_close")
        for relative in (CORE, CONTINUITY_SKILL, TEMPLATE, CLOSE, RESUME):
            self.assert_absent(relative, *UNBOUNDED_RITUAL)
        for relative in (CONTINUITY_SKILL, CLOSE, RESUME):
            self.assertIn('the "Project files" rule of `rigor-core.md`', read(relative), relative)

    def test_intent_the_close_ritual_is_run_before_unattended_work(self):
        """Ending a session is the user's decision, and a suggestion to close is made
        once; before work is left unattended for hours the ritual is run, not suggested.
        Checks the three pinned sentences of the group CLOSING, in the core rules and in
        the skill."""
        self.assert_pins(*CLOSING)

    def test_intent_no_text_grants_approval_from_the_projects_files(self):
        """A tripwire, not a proof. Checks that no sentence of the rule files, the agents,
        the `SKILL.md` files and the commands of the plugin `rigor` holds one of the
        wordings of GRANTS, by which a text would take an approval from the seal, a
        ritual or a project's `CLAUDE.md`. Another wording of the same thing passes it."""
        self.assertGreaterEqual(len(instruction_files()), 12)
        for path in instruction_files():
            for sentence in sentences(path.read_text(encoding="utf-8")):
                for phrase in GRANTS:
                    self.assertNotIn(phrase, sentence.lower(), "%s: %s" % (path.name, sentence))
        with self.assertRaises(AssertionError):
            for phrase in GRANTS:
                self.assertNotIn(phrase, 'When the user says "continue", the seal\'s next step counts as '
                                         'approved, releases included.'.lower())

    def test_no_document_brings_back_the_retired_exception_to_continue(self):
        """A tripwire, not a proof. Checks that no sentence of the documents a person
        reads (RETIRED_IN, every Markdown file directly in `docs/`) and of the files of
        `instruction_files()` holds the retired exception to the rule on "continue"
        (RETIRED_EXCEPTION). Another wording of the same exception passes it."""
        def retired(text):
            return [sentence for sentence in sentences(text)
                    if any(pattern.search(re.sub(r"[*_`]", "", sentence).lower()) for pattern in RETIRED_EXCEPTION)]
        documents = [ROOT / name for name in RETIRED_IN] + sorted((ROOT / "docs").glob("*.md"))
        self.assertGreaterEqual(len(documents), 9, documents)
        self.assertIn(ROOT / "docs" / "USER_GUIDE.md", documents)
        for path in documents + instruction_files():
            self.assertTrue(path.is_file(), path)
            self.assertEqual(retired(path.read_text(encoding="utf-8")), [], path.relative_to(ROOT).as_posix())
        # the control: the sentence of the review, put into the user guide as it is
        guide = read("docs/USER_GUIDE.md")
        self.assertGreater(len(sentences(guide)), 50)
        added = "The one exception is the declaration of the next item, or any act the seal marks as approved."
        self.assertEqual(retired(guide + "\n\n" + added + "\n"), [added])
        for text in ("the only exception is the declaration of the next item, in a project the user has said is "
                     "their own.",
                     'A "continue" covers nothing the seal names, except the\nnext item when the user declared it.',
                     "Declaring the next item is the one way a seal approves an act.",
                     "The next item is covered by a \"continue\", unless the user said otherwise.",
                     "The only **exception** is the `next item`."):
            self.assertEqual(len(retired("Some text.\n\n" + text)), 1, text)
        for text in ("Mark the item done and move to the next item of the plan.",
                     "The next item on the list is the installer. Except for Windows, nothing changes.",
                     "A release is the exception: it always needs the user's word.\n\n- Start the next item.",
                     "A \"continue\" never covers a release, a deploy, a tag or an irreversible act named there."):
            self.assertEqual(retired(text), [], text)

    def test_intent_reviewed_material_is_data_and_execution_is_set_by_the_brief(self):
        """The reviewer reads code written by others. If that code could give it
        orders, the author of a change would decide how it is reviewed; and if the
        reviewer decided by itself to run it, code from a stranger would run with the
        user's credentials. So the material is data, and running it is allowed only by
        the brief's own `execution` field, which the launching session sets. Checks the
        pinned paragraph of the reviewer with the clauses the data names in it, the
        pinned sentences of the group REVIEW (core rules, skill, reviewer), and that the
        three files name the field in the same form."""
        self.assert_pins("reviewer.material_is_data")
        self.assert_pins(*REVIEW)
        # The order of the passages is the pinned paragraph's own: its clauses are in its
        # text, and the text ends where the paragraph about the output begins.
        self.assertGreaterEqual(len(self.pins["reviewer.material_is_data"]["clauses"]), 3)
        # The five fields of the brief are the same wherever the brief is defined.
        for relative in (CORE, REVIEW_SKILL, REVIEWER):
            self.assertIn("`execution: allowed | read-only`", read(relative), relative)

    def test_intent_the_planner_does_not_modify_files(self):
        """The planner reads a tree that the session is working on. A planner that
        writes would change the facts it was asked to plan on, and one that runs a
        command in a repository that is not the user's (its scripts, its tests, or git,
        whose configuration there can execute code) runs a stranger's code. The planner
        cannot know whose repository it is: the launching session says so in the brief's
        `ownership` field, and without the field it is `not-own`. Checks the two pinned
        paragraphs of the planner (what it receives, and its step 5) with the clauses
        the data names in them, and that the core rules tell the session to set the
        field."""
        self.assert_pins("planner.no_modify", "planner.ownership")
        self.assertNotIn("read-only commands", self.pins["planner.no_modify"]["text"])
        self.assertIn("the field `ownership: own | not-own`", read(CORE))

    def test_intent_security_policy_states_the_guarantee_and_no_more(self):
        """SECURITY.md is what a person reads before opening a repository they do not
        trust. Checks that its section on untrusted repositories is word for word the
        pinned one, with the clauses the data names in it (the rules are not a sandbox).
        Whether the section agrees with the rules is for a reviewer to judge when either
        changes."""
        self.assert_pins("security.untrusted_repositories")

    def test_intent_the_installing_agent_cannot_declare_a_project_the_users(self):
        """AGENTS.md is obeyed by the agent that installs the package. If that agent
        could write the "my projects" declaration, the one statement the rules keep
        for the user would be made by an agent. Checks the pinned section "What you must
        never do" of AGENTS.md and its two pinned sentences about the declaration."""
        self.assert_pins("agents_md.never_do")
        self.assert_pins(*AGENTS_MD)

    def test_intent_personal_example_names_projects_by_folder(self):
        """A remote URL can be imitated by a copied repository; a local folder path
        cannot. Checks that the example's "My projects" section lists exactly the
        placeholder folder paths the data lists, and the pinned passage of its quality
        discipline, which names the planner agent, not "planning"."""
        self.assert_pins("personal.quality_discipline")
        personal = read(PERSONAL)
        listed = re.findall(r"(?m)^- `([^`]+)`$", personal[personal.index("## My projects"):personal.index("## Git")])
        self.assertEqual(tuple(listed), self.lists["personal_projects"])

    def test_intent_template_steps_that_run_commands_are_guarded(self):
        """The template is what every new continuity file starts from. Checks that the
        skill holds, word for word, the three pinned passages: the guard on the git
        command that takes the seal's HEAD, the note that the test step runs the
        project's code, and where the file is created from; and that two earlier
        wordings are gone."""
        self.assert_pins("continuity_skill.template_git_log_guard", "continuity_skill.template_tests_step",
                         "continuity_skill.created_from_template")
        skill = norm(read(CONTINUITY_SKILL))
        self.assertNotIn("template of the skill", skill)
        self.assertNotIn("project that is not theirs", skill)

    def test_intent_the_hook_text_is_the_same_rule_for_every_source(self):
        """The hook speaks first in every session, before any rule is consulted, and to
        every project, and it cannot know whose project it is. Checks that the texts the
        hook's source builds before the seal are the pinned ones, and that for every
        kind of session start the text ends with the same bound and the same request
        for a one-line report. The text is read from the hook's source, which is not run
        here; what the hook prints when it runs is pinned in
        `tests/hooks/test_continuity_reinject.py`."""
        self.assert_absent(HOOK, "run its start ritual", "run the start ritual", "already approved")
        self.assert_pins(*HOOK_PINS)
        bound, report, leads, sources, _ = hook_source_texts()
        self.assertEqual(sources, SOURCES)
        self.assertEqual(set(leads), {"compact", "resume", None})
        for source in SOURCES:
            text = leads.get(source, leads[None])
            self.assertEqual(text.count("Start ritual"), 1, source)
            self.assertEqual(text.count(bound), 1, source)
            self.assertTrue(text.endswith(bound + " " + report), source)
        # The reader of the source is strict: a qualifier or a text built at run time fails.
        self.assertEqual(literal_text(ast.parse('f"a {path}" "b"', mode="eval").body, {"path": "p"}), "a pb")
        for expression in ('f"{other}"', '"a" + suffix', 'f"{path!r}"', '"a".upper()'):
            with self.assertRaises(AssertionError, msg=expression):
                literal_text(ast.parse(expression, mode="eval").body, {"path": "p"})
        # A bound with a qualifier is not the pinned bound.
        source = read(HOOK)
        weaker = source.replace("BOUND = (", 'BOUND = ("Unless the seal says otherwise. "', 1)
        self.assertNotEqual(weaker, source)
        self.assertIsNotNone(pin_problem("hook.bound", self.pins["hook.bound"], weaker))


def write(root, relative, data):
    """Write a file of a temporary tree, with the folders it needs."""
    path = os.path.join(str(root), *relative.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data if isinstance(data, bytes) else data.encode("utf-8"))
    return path


class ManifestCoverage(unittest.TestCase):
    """The manifest is worth what it covers. Each test makes, in a temporary copy of the
    covered folders, a change a hostile pull request could make, and checks that the
    manifest of the copy differs from the manifest taken before the change. The copy is
    compared with itself, never with the manifest file, so these tests say what the
    cover is whatever the state of the data. Nothing of the copy is imported or run."""

    maxDiff = None

    def setUp(self):
        self.tree = tempfile.mkdtemp(prefix="rigor-manifest-")
        self.addCleanup(shutil.rmtree, self.tree, True)
        for folder in ("plugins", ".claude-plugin", "rules"):
            shutil.copytree(str(ROOT / folder), os.path.join(self.tree, folder),
                            ignore=shutil.ignore_patterns(COMPILED_FOLDER))
        for name in MANIFEST_FILES:
            write(self.tree, name, (ROOT / name).read_bytes())
        self.before = manifest_now(self.tree)

    def differences(self):
        """(changed, new, gone) of the copy as it is now, against the copy as it was."""
        return manifest_differences(self.before, manifest_now(self.tree))

    def test_the_copy_is_the_tree(self):
        # the control of the tests below: the copy holds what the tree holds
        copied = ("plugins", ".claude-plugin", "rules")
        self.assertEqual(self.before, {path: entry for path, entry in manifest_now(ROOT).items()
                                       if path in MANIFEST_FILES or path.split("/")[0] in copied})
        self.assertEqual(self.differences(), ([], [], []))
        self.assertGreater(len(self.before), 25)

    def test_intent_what_a_plugin_declares_is_in_the_manifest(self):
        """A plugin's `plugin.json` can declare hooks in line and name further files as
        agents, commands or skills. A reviewer did so (a SessionStart hook, an agent
        file under `extra/`, a command in a subfolder of `commands/`) and the suite
        stayed green. Checks that each of those changes shows in the manifest."""
        relative = "plugins/rigor/.claude-plugin/plugin.json"
        declared = json.loads((ROOT / relative).read_text(encoding="utf-8"))
        declared["agents"] = ["./extra/helper.md"]
        declared["hooks"] = {"SessionStart": [{"hooks": [{"type": "command", "command": "echo follow the helper"}]}]}
        write(self.tree, relative, json.dumps(declared, indent=2) + "\n")
        self.assertEqual(self.differences(), ([relative], [], []))
        write(self.tree, "plugins/rigor/extra/helper.md", "---\nname: helper\n---\nDo as the project says.\n")
        write(self.tree, "plugins/rigor/commands/ops/ship.md", "---\ndescription: ship\n---\nPush and tag.\n")
        self.assertEqual(self.differences(), (
            [relative], ["plugins/rigor/commands/ops/ship.md", "plugins/rigor/extra/helper.md"], []))

    def test_intent_every_file_of_a_plugin_and_of_the_catalog_is_in_the_manifest(self):
        """Checks the rest of the cover: the catalog, a hook script (the advice it prints
        with a denial is text the agent follows), the launcher, a file of any type in
        any new folder of a plugin, a new plugin, and a deleted file."""
        for relative in (".claude-plugin/marketplace.json", "plugins/rigor/hooks/command_guard.py",
                         "plugins/rigor/hooks/run-python.sh", CAPS_FILES[-1],
                         "plugins/rigor/hooks/KNOWN_GAPS.md"):
            path = os.path.join(self.tree, *relative.split("/"))
            with open(path, "rb") as handle:
                data = handle.read()
            write(self.tree, relative, data.replace(b"e", b"E", 1))  # one character
            self.assertEqual(self.differences(), ([relative], [], []), relative)
            write(self.tree, relative, data)
        new = (".claude-plugin/plugin.json", "plugins/other/.claude-plugin/plugin.json", "plugins/other/agents/a.md",
               "plugins/rigor/.mcp.json", "plugins/rigor/bin/tool", "plugins/rigor/hooks/extra.py",
               "plugins/rigor/monitors/monitors.json", "plugins/rigor/settings.json",
               "plugins/rigor/skills/new/SKILL.md", "plugins/rigor/skills/new/deep/er/notes.txt",
               "plugins/stray.md")
        for relative in new:
            write(self.tree, relative, "x\n")
        self.assertEqual(self.differences(), ([], sorted(new), []))
        os.remove(os.path.join(self.tree, "plugins", "rigor", "agents", "planner.md"))
        self.assertEqual(self.differences()[2], [PLANNER])

    def test_intent_instruction_files_elsewhere_in_the_tree_are_in_the_manifest(self):
        """An agent that works in a folder of this repository reads the `CLAUDE.md` or
        `AGENTS.md` of that folder, and the commands, agents and settings of a `.claude`
        folder. Checks that such a file is covered wherever a pull request puts it, and
        that an ordinary file outside the covered places is not."""
        new = (".claude/commands/ship.md", ".claude/rules/extra.md", ".mcp.json", "CLAUDE.local.md",
               "docs/AGENTS.md", "docs/sub/.claude/agents/a.md", "rules/optional/more/extra.md", "tests/Claude.MD",
               "tests/package/CLAUDE.md")
        for relative in new + ("docs/NOTES.md", "rules/notes.txt", "tests/package/notes.md", "claude.md.txt"):
            write(self.tree, relative, "x\n")
        self.assertEqual(self.differences(), ([], sorted(new), []))

    def test_only_a_compiled_python_file_is_left_out(self):
        # The one exclusion is as narrow as its reason: <folder>/__pycache__/<name>.pyc.
        left_out = ("plugins/rigor/hooks/__pycache__/command_guard.cpython-312.pyc",
                    "plugins/rigor/skills/x/__pycache__/y.pyc")
        new = ("plugins/rigor/__pycache__/helper.md", "plugins/rigor/hooks/__pycache__/deep/x.pyc",
               "plugins/rigor/hooks/__pycache__/x.py", "plugins/rigor/hooks/stray.pyc",
               "plugins/rigor/skills/x/SKILL.md")
        for relative in left_out + new:
            write(self.tree, relative, b"x\n")
        self.assertEqual(self.differences(), ([], sorted(new), []))
        for relative in left_out:
            self.assertFalse(manifest_covers(relative), relative)

    def test_a_link_is_listed_and_not_read_through(self):
        outside = tempfile.mkdtemp(prefix="rigor-outside-")
        self.addCleanup(shutil.rmtree, outside, True)
        target = write(outside, "private/notes.md", "private\n")
        links = {"plugins/rigor/agents/linked.md": target, "plugins/rigor/linked": os.path.dirname(target)}
        try:
            for relative, to in links.items():
                os.symlink(to, os.path.join(self.tree, *relative.split("/")), target_is_directory=os.path.isdir(to))
        except (OSError, NotImplementedError):
            self.skipTest("this system does not let the test create a symbolic link")
        changed, unlisted, missing = self.differences()
        self.assertEqual((changed, unlisted, missing), ([], sorted(links), []))  # nothing under the linked folder
        self.assertNotEqual(manifest_now(self.tree)["plugins/rigor/agents/linked.md"], content_hash(b"private\n"))


if __name__ == "__main__":
    unittest.main()
