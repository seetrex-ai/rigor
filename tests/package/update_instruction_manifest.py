"""Rewrite tests/package/instruction_manifest.json from the files as they are now, and
say which pinned texts of tests/package/instruction_pins.json no longer match.

Run from anywhere, after a deliberate change to instruction text:

    python tests/package/update_instruction_manifest.py
    python tests/package/update_instruction_manifest.py --accept-pins <pin ID> [<pin ID> ...]

The manifest maps every file it covers to the SHA-256 of its content with line endings
as LF: the Markdown files under `rules/`, every file under `plugins/` (each plugin's
`plugin.json`, agents, commands, skills, `hooks.json`, launcher and hook scripts, and
anything else a plugin holds) and under the root `.claude-plugin/` (the catalog),
`AGENTS.md`, the root `CLAUDE.md`, `SECURITY.md`, the template of a project's
`CLAUDE.md`, and any `CLAUDE.md`, `CLAUDE.local.md`, `AGENTS.md`, `.mcp.json` or file
of a `.claude` folder elsewhere in the tree. The exact definition is `manifest_covers`
in `test_rule_text.py`. `test_intent_instruction_files_match_manifest` fails on any
difference, so that a change to one of those files is seen in review. The manifest is
rewritten on every run. Since the `plugin.json` files and the catalog are covered, a
version bump changes the manifest too.

The pins are never rewritten on their own. A pin is a sentence or a paragraph that the
tests compare word for word, and changing one is a decision, not a side effect of
regenerating a file. Without `--accept-pins` this script only prints each pin that the
files no longer match, with the pinned text and the text found, and exits with 1; the
author then changes those pins by hand in `instruction_pins.json`. With `--accept-pins`
it rewrites the text (and, for a paragraph, the SHA-256) of exactly the pins named on
the command line, each from the place its own anchors point to, and of no other. It
does not move an anchor, add or remove a pin, or touch a clause, a control or a list:
those are edited by hand. A named pin that cannot be located by its anchors is an error
and no pin is written. A new range (kind "paragraph") is added by hand with its two
anchors, any text of 200 characters and any `sha256`, and then named here, which writes
its text and its hash from the file ("How to pin a range" in `test_rule_text.py`).

This script does not judge a change, and neither do the tests. Read the change against
the "Project files" rule of `rules/rigor-core.md` first; then run it and commit both
data files with the change. The diff of the two files is what the reviewer reads.

It is not a test and no test imports or runs it: its name does not match `test*.py`.
Which files the manifest covers, how a file is hashed and how a pin is compared is
defined once, in `test_rule_text.py`, and read from there. Standard library only,
Python 3.8+.
"""

import json
import os
import sys
import textwrap

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)  # also when started with -I, which leaves this folder out
sys.dont_write_bytecode = True  # leave no compiled copy of the tests behind

import test_rule_text as rules  # noqa: E402  (defines the checks; importing it runs none)

ACCEPTED_KINDS = ("sentence", "paragraph", "hook")  # a fragment has no anchor to find it again by


def path_of(relative):
    return os.path.join(str(rules.ROOT), *relative.split("/"))


def pieces(text):
    """A text as it is written in the pins file: whole when short, otherwise cut at
    spaces into a list of lines, which the tests join again with one space each."""
    lines = textwrap.wrap(text, width=96, break_long_words=False, break_on_hyphens=False)
    return lines if len(lines) > 1 and " ".join(lines) == text else text


def write_manifest():
    path = path_of(rules.MANIFEST)
    try:
        with open(path, encoding="utf-8") as f:
            before = json.load(f)
    except (OSError, ValueError):
        before = {}
    now = rules.manifest_now(rules.ROOT)
    changed, unlisted, missing = rules.manifest_differences(before, now)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(now, indent=2, sort_keys=True) + "\n")
    for label, paths in (("changed", changed), ("added", unlisted), ("removed", missing)):
        for relative in paths:
            print("%s: %s" % (label, relative))
    print("%s: %d files, %d changed, %d added, %d removed"
          % (rules.MANIFEST, len(now), len(changed), len(unlisted), len(missing)))


def accept(names):
    """Rewrite the text of the named pins from the files: all of them, or none."""
    pins = rules.load_pins()[0]
    with open(path_of(rules.PINS), encoding="utf-8") as f:
        data = json.load(f)
    for name in names:
        if name not in pins:
            sys.exit("%s: there is no pin %s; a new pin is added by hand" % (rules.PINS, name))
        if pins[name]["kind"] not in ACCEPTED_KINDS:
            sys.exit("%s: the pin %s is a %s, which is changed by hand" % (rules.PINS, name, pins[name]["kind"]))
        found, why = rules.found_in_file(name, pins[name])
        if found is None:
            sys.exit("%s: pin %s: %s. Correct its anchor by hand first." % (pins[name]["file"], name, why))
        if found != pins[name]["text"]:
            print("pin rewritten: %s\n  was: %s\n  now: %s" % (name, pins[name]["text"], found))
        data["pins"][name]["text"] = pieces(found)
        if pins[name]["kind"] == "paragraph":
            data["pins"][name]["sha256"] = rules.digest(found)
    with open(path_of(rules.PINS), "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def main(arguments):
    if arguments and arguments[0] != "--accept-pins" or len(arguments) == 1:
        sys.exit("usage: update_instruction_manifest.py [--accept-pins <pin ID> [<pin ID> ...]]")
    for stream in (sys.stdout, sys.stderr):
        # A pinned text may hold a character the console cannot show (an arrow, on a
        # Windows console): it is printed escaped, and the run does not stop there.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    write_manifest()
    try:
        if arguments:
            accept(arguments[1:])
        pins, _, controls = rules.load_pins()
        problems = rules.data_problems(pins, controls)
    except AssertionError as error:
        sys.exit(str(error))
    for _, message in problems:
        print("\n" + message)
    names = sorted({name for name, _ in problems})
    print("%s: %d pins, %d no longer match%s" % (rules.PINS, len(pins), len(names),
                                                 ": " + ", ".join(names) if names else ""))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
