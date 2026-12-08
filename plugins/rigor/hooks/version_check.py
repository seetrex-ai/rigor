"""SessionStart hook: warn when the rigor rules and the rigor plugin are out of step, or
when the plugin is active without its rule files.

The rules are installed separately by the installer, which copies them to
<config dir>/rules/ and records what it installed in <config dir>/rigor-install.json
({"version": "..."}), where the config dir is $CLAUDE_CONFIG_DIR or ~/.claude. The
plugin's version is the one in its plugin.json.

Prints at most one systemMessage (a warning shown to the user):
- when both versions are known and differ: it says which side is older and what brings
  it up (the versions are compared as dotted numbers; when either is not one, or they
  only differ in how they are written, it gives both remedies);
- otherwise, when the config dir exists and has no rules/rigor-core.md: the plugin was
  installed without running the installer. This one is shown at most once per calendar
  day, tracked by a file under $CLAUDE_PLUGIN_DATA; when that variable is unset or the
  file cannot be written, it is shown at every startup.

A rules directory that is a link (symlink, junction or other reparse point that
redirects the path) is not followed: nothing is said about the rule files then.
Fails open: any error prints nothing, and the exit code is always 0.
"""
import datetime
import json
import os
import stat
import sys

MANIFEST = "rigor-install.json"
RULES_DIR = "rules"
CORE_RULE = "rigor-core.md"
STAMP = "rules-notice-date.txt"  # under $CLAUDE_PLUGIN_DATA: the day the notice was shown
REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT
TAG_NAME_SURROGATE = 0x20000000  # set in the tag of a symlink, a junction or a mount point
NOTICE = ("The rigor plugin is active, but its rule files are not installed, so the method "
          "is not in force. To install them, run `python install.py install` from a clone "
          "of https://github.com/seetrex-ai/rigor.")
OUT_OF_STEP = "The rigor rules (version {rules}) and the rigor plugin (version {plugin}) are out of step"
UPDATE_RULES = ("run `python install.py update` from the folder the plugin is read from (the clone of "
                "https://github.com/seetrex-ai/rigor that the marketplace was added from)")
OTHER_FOLDER = ('see docs/INSTALLER.md, "Status, update and uninstall", in '
                "https://github.com/seetrex-ai/rigor (updating from another folder)")
RULES_OLDER = OUT_OF_STEP + ": the rules are older. To update them, " + UPDATE_RULES + "."
PLUGIN_OLDER = (OUT_OF_STEP + ": the plugin is older. The rules were updated from another folder than the "
                "one the marketplace was added from, and the plugin is still read from that one: "
                + OTHER_FOLDER + ".")
EITHER_OLDER = (OUT_OF_STEP + ". If the rules are the older side, " + UPDATE_RULES + ". If the plugin is, "
                + OTHER_FOLDER + ".")


def version(path):
    """The "version" string of the JSON object stored in path, without the whitespace around
    it, or None when there is none or it is empty."""
    with open(path, "rb") as f:
        data = json.loads(f.read().decode("utf-8-sig"))
    found = data.get("version") if isinstance(data, dict) else None
    return found.strip() or None if isinstance(found, str) else None


def known_version(path):
    try:
        return version(path)
    except Exception:
        return None


def numbers(text):
    """A version written as dotted integers ("0.2.0") as a list of numbers, without the
    zeros at its end ("0.2" and "0.2.0" are the same version); None for anything else."""
    parts = text.split(".")
    if not all(part.isascii() and part.isdigit() and len(part) < 10 for part in parts):
        return None
    found = [int(part) for part in parts]
    while found and found[-1] == 0:
        found.pop()
    return found


def out_of_step(rules, plugin):
    """The warning for two versions that differ: which side is older and what to do."""
    old, new = numbers(rules), numbers(plugin)
    if old is None or new is None or old == new:
        text = EITHER_OLDER
    else:
        text = RULES_OLDER if old < new else PLUGIN_OLDER
    return text.format(rules=rules, plugin=plugin)


def is_link(found):
    """True when an os.lstat result is a symlink, a junction or any other reparse point
    that redirects the path. A reparse point whose tag is missing or zero counts as one."""
    if stat.S_ISLNK(found.st_mode):
        return True
    if not getattr(found, "st_file_attributes", 0) & REPARSE_POINT:  # Windows only
        return False
    tag = getattr(found, "st_reparse_tag", None)
    return not isinstance(tag, int) or not tag or bool(tag & TAG_NAME_SURROGATE)


def rules_missing(config):
    """True when the config dir exists and holds no core rule file. False when the file
    is there, and also when that cannot be told without following a link."""
    if not os.path.isdir(config):  # no configuration at all: nothing is known
        return False
    try:
        found = os.lstat(os.path.join(config, RULES_DIR))
    except FileNotFoundError:
        return True
    if is_link(found):
        return False
    if not stat.S_ISDIR(found.st_mode):
        return True
    try:
        found = os.lstat(os.path.join(config, RULES_DIR, CORE_RULE))
    except FileNotFoundError:
        return True
    return not (stat.S_ISREG(found.st_mode) or is_link(found))


def today():
    return datetime.date.today().isoformat()


def shown_today(day):
    """True when the notice was already shown on `day`; otherwise record `day` and return
    False. Whatever fails here means the notice is shown."""
    try:
        data = os.environ.get("CLAUDE_PLUGIN_DATA") or ""
        if not data:
            return False
        path = os.path.join(data, STAMP)
        try:
            with open(path, "rb") as f:
                if f.read(64).decode("ascii", "replace").strip() == day:
                    return True
        except OSError:
            pass
        os.makedirs(data, exist_ok=True)
        with open(path, "wb") as f:
            f.write(day.encode("ascii"))
    except Exception:
        pass
    return False


def main():
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    root = os.environ.get("CLAUDE_PLUGIN_ROOT") or \
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    rules = known_version(os.path.join(config, MANIFEST))
    plugin = known_version(os.path.join(root, ".claude-plugin", "plugin.json"))
    text = None
    if rules and plugin and rules != plugin:
        text = out_of_step(rules, plugin)
    elif rules_missing(config) and not shown_today(today()):
        text = NOTICE
    if text:
        sys.stdout.write(json.dumps({"systemMessage": text}))


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        pass
    sys.exit(0)
