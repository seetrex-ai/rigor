"""PreToolUse hook: two caps of the written rules, held by asking and by reminding.

A. Round cap: launching a review agent labelled as a round beyond ROUND_CAP is
   answered with "ask", whatever the permission mode, for the main session and for
   a subagent alike, so that Claude Code puts it to the user as a permission
   question. Approving it is the user's authorization of that round. The hook
   itself never refuses a launch.
B. Handover reminder: a subagent that has made more than CALL_CAP tool calls is
   reminded in its own context to hand over, at call CALL_CAP + 1 and every
   REMIND_EVERY calls after that. No tool is refused on account of the count, and
   the main session is neither counted nor reminded.

Both go out as one hookSpecificOutput, and nothing is printed when there is neither.
The two are worked out apart: a failure while counting leaves the question standing.

Fails open: any error lets the call through.

Registered on PreToolUse for every tool (no matcher). The call counters live in
$CLAUDE_PLUGIN_DATA/state when that variable is set, else <config dir>/hooks/state,
where the config dir is $CLAUDE_CONFIG_DIR or ~/.claude: one folder per session, one
counter file per agent. Each run also removes a few session folders that nothing has
written to for STALE_DAYS days, so the state does not grow without bound.
"""
import json
import os
import re
import stat
import sys
import time

CALL_CAP = 150
ROUND_CAP = 3
REMIND_EVERY = 25  # calls between two reminders, once past CALL_CAP
DATA = os.environ.get("CLAUDE_PLUGIN_DATA")  # the plugin's own folder, kept across updates
CONFIG = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
STATE = os.path.join(DATA, "state") if DATA else os.path.join(CONFIG, "hooks", "state")
STALE_DAYS = 7  # a session folder untouched for this long is removed
PRUNE_BATCH = 20  # session folders examined per run, so that every run stays cheap
# The names safe() gives: an id as it is, or a cleaned prefix, a dot and a hash.
PLAIN_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
STATE_NAME = re.compile(r"[A-Za-z0-9_-]{0,80}|[A-Za-z0-9_-]{0,48}\.[0-9a-f]{16}")  # 80: older versions
COUNTER_NAME = re.compile(r"(?:%s)\.count" % STATE_NAME.pattern)
# A review round is recognised by word stems, in English and in Spanish: the
# label is the whole word "round" or "ronda" followed by a number; a review is
# any word that starts with "review" or "revis" (review, reviewer, revisión).
ROUND_RE = re.compile(r"\b(?:ronda|round)\s*[-#:]?\s*(\d{1,3})\b", re.I)
REVIEW_RE = re.compile(r"\b(?:review|revis)", re.I)


def safe(name):
    """File name for an id, different for different ids. An id made only of safe characters,
    and short, is its own name. Any other gets a cleaned prefix, a dot and a hash of the
    whole id: the dot is in no plain name, so the two kinds cannot meet either."""
    name = str(name)
    if PLAIN_NAME.fullmatch(name):
        return name
    import hashlib  # imported late: the ids Claude Code gives are plain
    digest = hashlib.sha256(name.encode("utf-8", "surrogatepass")).hexdigest()[:16]
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)[:48] + "." + digest


def real_folder(entry):
    """True for a directory that is not a link of any kind (symbolic link, junction)."""
    st = entry.stat(follow_symlinks=False)
    return stat.S_ISDIR(st.st_mode) and not getattr(st, "st_file_attributes", 0) & 0x400  # reparse point


def prune():
    """Remove session folders with no write for STALE_DAYS days. It looks at PRUNE_BATCH
    folders per run, starting at a different one each time, and only at what this hook
    creates: a folder with one of its names that holds nothing but counter files. Links
    are never followed. Never raises: pruning is housekeeping, not part of the decision."""
    try:
        with os.scandir(STATE) as found:
            entries = [e for e in found if STATE_NAME.fullmatch(e.name)]
        limit = time.time() - STALE_DAYS * 86400
        start = time.time_ns() % len(entries) if entries else 0
        for entry in (entries[start:] + entries[:start])[:PRUNE_BATCH]:
            try:
                if not real_folder(entry):
                    continue
                with os.scandir(entry.path) as found:
                    counters = list(found)
                stats = [c.stat(follow_symlinks=False) for c in counters]
                if not all(COUNTER_NAME.fullmatch(c.name) and stat.S_ISREG(st.st_mode)
                           for c, st in zip(counters, stats)):
                    continue  # something else lives there: not ours to remove
                newest = max([st.st_mtime for st in stats] + [entry.stat(follow_symlinks=False).st_mtime])
                if newest < limit:
                    for c in counters:
                        os.unlink(c.path)
                    os.rmdir(entry.path)
            except OSError:
                pass
    except Exception:
        pass


def check_calls(data):
    """Count this call of a subagent. The handover reminder when it is due, else None."""
    agent = data.get("agent_id")
    if not agent:
        return None  # main session: not counted, not reminded
    folder = os.path.join(STATE, safe(data.get("session_id", "nosession")))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, safe(agent) + ".count")
    with open(path, "ab") as f:
        f.write(b".")
    count = os.path.getsize(path)
    if count > CALL_CAP and (count - CALL_CAP - 1) % REMIND_EVERY == 0:
        return (f"Handover reminder: this agent has made {count} tool calls, past the {CALL_CAP} after "
                "which the rules ask a subagent to hand over. No tool is denied. Finish the step in "
                "progress and hand back now: what is done, what is left, and the exact state of any "
                "file you were editing, so that a fresh agent takes over.")
    return None


def check_round(data):
    """The reason to ask the user about this call, for a review launch labelled as a
    round beyond ROUND_CAP, else None."""
    if data.get("tool_name") not in ("Agent", "Task"):
        return None
    ti = data.get("tool_input") or {}
    text = f"{ti.get('description', '')} {str(ti.get('prompt', ''))[:300]}"
    if not (REVIEW_RE.search(text) or "review" in str(ti.get("subagent_type", "")).lower()):
        return None
    label = ROUND_RE.search(text)  # the first explicit label is the round
    if label and int(label.group(1)) > ROUND_CAP:
        return (f"Round cap: this launch is labelled review round {int(label.group(1))}, beyond the "
                f"maximum of {ROUND_CAP} per task. The rule: there is no fourth round unless the user "
                "explicitly authorizes one. Approving this prompt is that authorization. If it is "
                "declined, or nobody can answer, do not relabel or retry the launch: report to the "
                "user what was measured and which findings remain open; the task stays open until "
                "they decide.")
    return None


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    prune()
    output = {"hookEventName": "PreToolUse"}
    try:
        reason = check_round(data)
        if reason:
            output["permissionDecision"] = "ask"
            output["permissionDecisionReason"] = reason
    except Exception:
        pass
    try:  # on its own: a failure while counting must not lose the question above
        reminder = check_calls(data)
        if reminder:
            output["additionalContext"] = reminder
    except Exception:
        pass
    if len(output) > 1:
        json.dump({"hookSpecificOutput": output}, sys.stdout)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        sys.exit(0)
