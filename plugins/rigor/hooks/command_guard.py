"""PreToolUse hook: deny a small set of destructive or guard-defeating actions.

Rules (numbers appear in every reason):
  2. git discarding work: stash clear, clean -f with -x or -X (denied);
     reset --hard / checkout . / restore . / checkout -f / switch -f or
     --discard-changes / clean -f / stash drop (the person is asked to confirm; denied
     in a permission mode where nobody is known to be asked).
  3. git push --force (or --force-with-lease onto main/master).
  4. skipping checks: --no-verify, commit -n, core.hooksPath.
  5. recursive forced deletion of home, roots, the project, .git, outside paths or
     drive-relative paths such as C:x (paths under a temp directory are allowed).
  6. a download (curl, wget, iwr, irm) piped into a shell or interpreter, or run as a
     command ($(curl ..)).
  7. reading secret files (.env, private keys, and the credential stores of common
     tools at their usual paths: a best-effort list, see SECRET_NAMES and SECRET_PATHS).
  8. a command the guard could not analyse (longer than MAX_COMMAND characters, shells
     nested deeper than MAX_NESTING, wrapper options that leave more readings than
     MAX_REREAD covers, scripts handed to shells, eval, cmd or PowerShell that leave
     more text to read than MAX_RESPLIT covers, an encoded command handed to PowerShell
     (-EncodedCommand), a PowerShell deletion given its parameters by splatting
     (Remove-Item @p), PowerShell groups nested deeper than MAX_GROUPS, the analysis
     not over ANSWER_BY seconds after the hook began, or the analysis itself failed):
     the person is asked to confirm, as for rule 2.
  9. merging or approving a pull request or a merge request, or turning on its
     auto-merge: gh pr merge, gh pr review --approve, glab mr merge / accept / approve,
     glab mr create --auto-merge, and gh api, glab api or a downloader on an endpoint that
     merges or approves, whatever the method (also when expansions or placeholders give
     parts of the endpoint), and a GraphQL call when it names such a mutation or its query
     cannot be read: the person is asked to confirm, as for rule 2. Precedence: a denial, then
     rule 8, then rule 9, then rule 2.

A seatbelt, not a barrier: it reads shell text, so some spellings will always escape it.
It catches common accidents and obvious hostile commands. It is not a sandbox.
A script handed to a program that reads it again (eval, trap, cmd, PowerShell) is read as
the guard has its words and, for eval, cmd, powershell, pwsh and Invoke-Expression, as the
text the program rebuilds by joining them with spaces, split again; for cmd, also with
every ^ dropped. These readings approximate each program's own parser and do not replace
it (KNOWN_GAPS.md lists what they miss). Last of all, Bash text is read again as bash
reads its double quotes, and PowerShell text as pwsh 7 and as Windows PowerShell 5.1 read
it (see faithful). An extra reading can only add a denial.
Malformed hook input, or an error outside the analysis of the command, lets the call
through; a command that cannot be analysed is asked (rule 8), never passed in silence.
hooks.json asks Claude Code to go on when the hook does not answer within its timeout, so a
second thread answers for an analysis that takes too long (see watch). It runs only in the hook's
own process, never where this file is imported.

It reads the text of the command and nothing else. It never starts a program (not even
git) and never looks into the repository or the directory a command names: such a place
may be hostile, and asking git about it has let its configuration run code and open
network connections. So the hook cannot know whether a work tree has uncommitted changes:
for the commands that would discard them it answers "ask", and Claude Code shows the
person a confirmation (rule 8 asks in the same way). It does so only when the "permission_mode" of the hook input is
one of ASK_MODES, where the documentation says that a prompt or a denial follows; in
"bypassPermissions", or when the mode is missing or not one the hook knows, it denies.
A denial found anywhere in the same command wins over the question.
tests/package pins the absence of process and network calls.

Every denial, and every confirmation asked for, is also appended as one JSON line (with
its "decision": "deny" or "ask") to command_guard.jsonl, so that false denials can be
reviewed. The log never affects the decision. Its folder is
$CLAUDE_PLUGIN_DATA/logs when that variable is set, else <config dir>/hooks/logs, where
the config dir is $CLAUDE_CONFIG_DIR or ~/.claude. The log keeps up to 500 characters of
each such command, with obvious secrets redacted on a best-effort basis: it is created
readable by its owner only, and it is still to be treated as sensitive.
"""
import _thread
import gc
import json
import os
import posixpath
import re
import sys
import time

SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "mksh", "ash", "fish")
DOWNLOADERS = ("curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod")
FORGES = ("gh", "glab")  # the command line tools of GitHub and GitLab (rule 9)
EVALUATORS = ("iex", "invoke-expression")
# interpreter options whose value is the next token (so that it is not read as the script)
INTERPRETERS = {"shell": ("--rcfile", "--init-file"),  # and -o/-O, also clustered: see runs()
                "python": ("-W", "-X"), "node": ("-r", "--require", "--import"),
                "perl": (), "ruby": (), "pwsh": (), "powershell": ()}
SOURCERS = ("source", ".")  # run the file they are given in the current shell
READERS = ("cat", "type", "more", "less", "head", "tail", "get-content", "gc", "bat",
           "strings", "xxd", "base64")
REMOVERS = ("rm", "remove-item", "ri", "del", "erase", "rd", "rmdir")
WRAPPERS = ("sudo", "doas", "command", "env", "time", "nohup", "exec", "timeout", "nice", "ionice",
            "stdbuf", "setsid", "xargs", "builtin", "{", "}", "!", "if", "then", "elif", "else", "do", "while", "until")
# wrapper short options whose value is the rest of the word or, when the option ends the
# word, the next token (sudo -u root bash, sudo -Eu root bash, xargs -I{} cmd)
WRAPPER_VALUES = {"sudo": "ughpCDRTUrt", "doas": "uC", "env": "uCP", "exec": "a", "time": "of",
                  "timeout": "ks", "nice": "n", "ionice": "cnpPu", "stdbuf": "ioe",
                  "xargs": "InPLdaEsJRS"}
# wrapper long options whose value is the next token when it is not glued with "="
# (timeout --signal KILL 60 cmd). An option whose value is optional takes it only with
# "=" and is not listed. Any abbreviation (--sig) counts: getopt accepts one that is not
# ambiguous and rejects the others, and the guard does not tell them apart.
# Whether such an option, short or long, really takes the next token is never certain (the
# tool may not have it, the abbreviation may be ambiguous, the command line may be
# malformed), so the command is read both ways: see readings.
WRAPPER_LONG = {
    "sudo": ("--close-from", "--chdir", "--group", "--host", "--prompt", "--chroot", "--role", "--type",
             "--command-timeout", "--other-user", "--user"),
    "env": ("--unset", "--chdir"),
    "time": ("--output", "--format"),
    "timeout": ("--kill-after", "--signal"),
    "nice": ("--adjustment",),
    "ionice": ("--class", "--classdata", "--pid", "--pgid", "--uid"),
    "stdbuf": ("--input", "--output", "--error"),
    "xargs": ("--arg-file", "--delimiter", "--max-args", "--max-procs", "--max-chars", "--process-slot-var"),
}
WRAPPER_ARGS = {"timeout": 1}  # arguments a wrapper takes before the command (timeout 60 cmd)
WRAPPER_ENDS = WRAPPERS + tuple(w + ".exe" for w in WRAPPERS)  # how a token that names a wrapper ends
# the wrappers that are the shell's own words: the cd they are given moves the shell. The
# others are programs, and a program cannot change the directory of the shell that runs it.
OWN_WORDS = ("command", "builtin", "time", "{", "}", "!", "if", "then", "elif", "else", "do", "while", "until")
CHDIR = ("cd", "chdir", "set-location", "sl", "pushd", "push-location")
MOVERS = CHDIR + ("popd", "pop-location")  # the command words that change the directory
# The directory the commands run in, when the guard is not sure of it: after a cd that
# only one reading of the command has, or that a program such as sudo was given. Until a
# cd to an absolute path, a relative deletion is denied there. No directory has this name:
# the ones the guard follows are absolute paths.
UNSURE = "<unsure>"
# What rule 5 calls a relative target there. Its advice differs: a relative path is the
# very thing that is denied, so the denial must not propose one.
UNSURE_TARGET = "a relative path after a change of directory the guard is not sure of"
UNSURE_ADVICE = ("Give the path in full, as an absolute path inside the project or a temp "
                 "directory, or run a plain cd to an absolute path first, or ask the user to run it.")
# What rule 5 calls a path such as C:x or C:.. (a drive letter and no slash after it): Git
# Bash resolves it against the root of the drive, Windows programs against the current
# directory of that drive, which the guard does not know. A bare C: is the root.
DRIVE_RELATIVE = "a drive-relative path, which programs resolve differently"
DRIVE_ADVICE = ("Write the full path (C:/...) inside the project or a temp directory, or quote a path "
                "written with backslashes, or ask the user to run it.")
# literal PowerShell groups inside one another that the guard reads as their values (see split)
MAX_GROUPS = 32
HOME_FORMS = ("~", "$home", "${home}", "%userprofile%", "$env:userprofile", "$userprofile", "$env:home")
# the directory the command runs in, as a deletion target: judged as "." is
CWD_FORMS = ("$pwd", "$pwd.path", "$env:pwd", "%cd%")
PWD_COMMANDS = (["pwd"], ["pwd", "-p"], ["pwd", "-l"], ["get-location"])  # $(pwd) is $PWD
PWD_SUBSTITUTION = re.compile(r"\$\([ \t]*pwd(?:[ \t]+-[LP])?[ \t]*\)|`[ \t]*pwd(?:[ \t]+-[LP])?[ \t]*`", re.I)
# ${HOME}, ${HOME:?}, ${PWD:-x}, ${env:USERPROFILE}: the variable and what follows its name
BRACED = re.compile(r"\$\{(env:)?(home|userprofile|pwd)\b([^}]{0,200})\}", re.I)
BRACED_SAME = re.compile(r":?[-=?]")  # ${PWD:-x}, ${PWD:?}, ${PWD=x}: the variable itself when it is set
BRACED_WORD = re.compile(r":?\+([\w./-]+)")  # ${PWD:+build}, ${PWD+a/b}: that plain word when PWD is set
BRACED_NAME = "##*/"  # ${PWD##*/}: the last part of the path
SECRET_NAMES = ("id_rsa", "id_ed25519", "id_ecdsa", ".credentials.json", "credentials.json",
                ".netrc", "_netrc", ".npmrc", ".pypirc", ".git-credentials",
                "application_default_credentials.json")
# Credential stores that only their folder tells apart from an ordinary file: the end of
# the path, lower case, with forward slashes. Best effort: the usual places, not all.
SECRET_PATHS = tuple("/" + path for path in (
    ".aws/credentials", ".kube/config", ".docker/config.json", ".config/gh/hosts.yml",
    "github cli/hosts.yml", ".azure/msal_token_cache.json", ".azure/msal_token_cache.bin",
    ".azure/accesstokens.json", ".azure/service_principal_entries.json",
    ".azure/service_principal_entries.bin"))
GCLOUD_STORES = ("credentials.db", "access_tokens.db")  # anywhere below a gcloud folder
SECRET_EXTS = (".pem", ".key", ".pfx", ".p12")
WHOLE_TREE = {".", "./", ":/", "*"}
# git options whose value is the next token, so that the value is not read as a flag
VALUE_SHORT = {"commit": "mFCct", "merge": "mFsX", "push": "o", "clean": "e"}
# git options whose optional value is glued to them (commit -uno, -S<keyid>)
GLUED_SHORT = {"commit": "uS", "merge": "S"}
VALUE_LONG = ("--message", "--file", "--author", "--date", "--reuse-message", "--reedit-message",
              "--fixup", "--squash", "--template", "--cleanup", "--trailer", "--push-option",
              "--repo", "--receive-pack", "--exec", "--strategy", "--strategy-option", "--exclude")
# removers' PowerShell parameters whose value is not a deletion target
PS_VALUES = ("-include", "-exclude", "-filter", "-erroraction", "-ea")
ASSIGN = re.compile(r"[A-Za-z_]\w*=")
# "<<WORD", when WORD is one plain word: followed by anything else (<<EOF-1, <<E\OF) the
# terminator is not that word, and the guard does not take it for a here-document
HEREDOC = re.compile(r"(?<!<)<<(?!<)(-?)[ \t]*\\?(['\"]?)(\w+)\2(?![^\s;&|<>)`])")
HERESTRING = re.compile(r"@(['\"])[ \t\r]*\n")  # PowerShell @' or @" at the end of a line
# PowerShell reads each of these as the quote it stands for: U+2018 to U+201B as ', and
# U+201C to U+201E as " (measured with its own tokenizer, pwsh 7 and Windows PowerShell 5.1):
# any quote of a kind closes a string another of that kind opened
PS_QUOTES = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
             "\u201c": '"', "\u201d": '"', "\u201e": '"'}
PS_HERESTRING = re.compile("@(['\"\u2018-\u201e])[ \t\r]*\n")  # as HERESTRING, with those quotes
PS_HERESTRING_END = re.compile("\n['\u2018-\u201b]@")  # the end of a @' here-string, with those quotes
# in the body of an expandable here-string (@"): an escaped character, the variable $$, the
# start of a braced variable or of a subexpression (either may run past a line that would
# close the here-string) and the end of the here-string
PS_HERESTRING_STOPS = re.compile('`[\\s\\S]|\\$\\$|\\$\\{|\\$\\(|\n["\u201c-\u201e]@')
# PowerShell text that its tokenizer may bound otherwise than split does (see ps_tokenized)
PS_TOKENIZED = re.compile("[\u2018-\u201e]|\\$\\{")
# text that its shell may read otherwise than split does (see faithful), for Bash and for
# PowerShell: text without one of these is read so already
FAITHFUL_BASH = re.compile(r"\\")
FAITHFUL_PS = re.compile("[`'\"\u2018-\u201e(=,\x00]")
BRACE_STOPS = re.compile("[`}]")  # in a braced variable ${...}: the escape and the end
# What a backtick makes of the character after it, in PowerShell, outside quotes and inside
# double quotes alike: these stand for a control character, any other for itself; `e is the
# escape character in pwsh 7 only (Windows PowerShell 5.1 reads e), and so is `u{hex}, a
# character by its code, of one to six hex digits up to 10FFFF (measured on pwsh 7.7.1 and
# 5.1.26100)
PS_ESCAPES = {"0": "\x00", "a": "\x07", "b": "\x08", "f": "\x0c", "n": "\n", "r": "\r", "t": "\t", "v": "\x0b"}
PS_UNICODE = re.compile(r"u\{([0-9A-Fa-f]{1,6})\}")
# The programs the guard knows by name: a name that ends in .exe, these, and the wrappers that
# are programs. PowerShell hands a program a word glued to a comma whole ('--force','x' is one
# word to git), where its own commands get an array (see split).
NATIVES = ("git", "gh", "glab", "cmd", "pwsh", "powershell", "python", "node", "perl", "ruby") + SHELLS \
    + tuple(w for w in WRAPPERS if w not in OWN_WORDS)
# PowerShell's own commands: the aliases of Windows PowerShell 5.1 and pwsh 7, the functions
# of 5.1 whose name is no Verb-Noun (and the drives, C:), its keywords, and the verbs of its
# Verb-Noun commands (measured with Get-Alias, Get-ChildItem function: and Get-Verb on
# 5.1.26100 and pwsh 7.7.1). Any other command word, and one written with a folder, is taken
# for a program, to which 5.1 hands a word with its double quotes in it, where the program
# drops them ('--for"ce' reaches git as --force, '.e"nv' reaches head as .env); one of these
# keeps them, as does a script (.ps1); pwsh 7 hands them escaped.
PS_ALIASES = frozenset("""
    % ? ac asnp cat cd cfs chdir clc clear clhy cli clp cls clv cnsn compare copy cp cpi cpp curl cvpa dbp del
    diff dir dnsn ebp echo epal epcsv epsn erase etsn exsn fc fhx fl foreach ft fw gal gbp gc gci gcm gcs gdr gerr
    ghy gi gjb gl gm gmo gp gps gpv group gsn gsnp gsv gu gv gwmi h history icm iex ihy ii ipal ipcsv ipmo ipsn irm
    ise iwmi iwr kill lp ls man md measure mi mount move mp mv nal ndr ni nmo npssc nsn nv ogv oh popd ps pushd pwd
    r rbp rcjb rcsn rd rdr ren ri rjb rm rmdir rmo rni rnp rp rsn rsnp rujb rv rvpa rwmi sajb sal saps sasv sbp sc
    select set shcm si sl sleep sls sort sp spjb spps spsv start sujb sv swmi tee trcm type wget where wjb write
    cd.. cd\\ cd~ help importsystemmodules mkdir more oss pause prompt tabexpansion2
    begin break catch class configuration continue data do dynamicparam else elseif end enum exit filter finally
    for function hidden if in inlinescript parallel param process return sequence static switch throw trap try
    until using var while workflow
    """.split())
PS_VERBS = frozenset("""
    add approve assert backup block build checkpoint clear close compare complete compress confirm connect convert
    convertfrom convertto copy debug deny deploy disable disconnect dismount edit enable enter exit expand export
    find format get grant group hide import initialize install invoke join limit lock measure merge mount move new
    open optimize out ping pop protect publish push read receive redo register remove rename repair request reset
    resize resolve restart restore resume revoke save search select send set show skip split start step stop
    submit suspend switch sync test trace unblock undo uninstall unlock unprotect unpublish unregister update use
    wait watch write
    """.split())
# The backslashes right before a double quote, and those at the end of a text. Each begins
# where no backslash stands before it: without that, a search began again at every backslash
# of a long run, one call that took 40 seconds on 99 000 of them. Such a call lets no other
# thread run, so the watchdog could not answer either (see watch).
BACKSLASHES_QUOTE = re.compile(r'(?<!\\)(\\*)"')
BACKSLASHES_END = re.compile(r"(?<!\\)(\\+)$")
PS_VERB_NOUN = re.compile(r"([a-z]+)-[a-z]")
PYTHON_NAME = re.compile(r"python[\d.]*")  # python3.12 and the like name python (see name)
# a cast before a value in a PowerShell expression: [string]'x', [System.String[]] 'x'
PS_CAST = re.compile(r"\[([A-Za-z_][\w.]*)(?:\[\])?\][ \t]*")
REDIRECTION = re.compile(r"[<>]+&?")
PROCSUB = "/dev/fd/63"  # stands for a <(...) process substitution among the arguments
MAX_COMMAND = 100_000  # longer commands are not analysed (rule 8 asks): the hook must stay fast
MAX_NESTING = 5  # scripts handed to a shell inside one another (bash -c "bash -c ..."): as above
# tokens the guard reads again, in one call, as the other readings of wrapper options (see
# readings); past it they are not read (rule 8 asks). An ordinary command uses a few dozen.
MAX_REREAD = 20_000
# characters of the scripts the guard reads below the command itself, in one call: every
# reading of every script handed to a shell, eval, trap, cmd or PowerShell, at any depth,
# the first reading included (see script_readings). A command line can hand on several
# scripts (cmd /r x /c y, powershell x -c y, the line read with and without --%), each
# read up to three ways, and each of them is counted. A reading that would go past it is
# not made (rule 8 asks), except the one reading of each script that earlier versions
# made, which is always made and counted. One script of any length the guard analyses,
# read in its three ways in one directory, stays within it; several long scripts in one
# call may not, nor one long script judged in several -WorkingDirectory values, nor the
# readings made at the end of the call (run_later: a powershell line read as Windows
# PowerShell 5.1 does, a powershell or pwsh line read with its words trimmed, and after
# them the line of cmd, powershell or pwsh as Git Bash hands it over), which come last and
# may find it spent.
MAX_RESPLIT = 3 * MAX_COMMAND
# characters of the scripts read again as PowerShell's tokenizer bounds them (see
# ps_tokenized), in one call, the command itself not counted: past it a reading is not made
# (rule 8 asks). Those readings come after every other one, so they never spend the budget
# of another reading, and have a budget of their own.
MAX_TOKENIZED = MAX_RESPLIT
# characters of the scripts read again as their shell reads them (see faithful), in one
# call, each text once (PowerShell text is read twice, as pwsh 7 and as Windows PowerShell
# 5.1), the command itself not counted: past it a reading is not made (rule 8
# asks). Those readings come after every other one, the tokenizer readings included, so
# they never spend the budget of another reading, and have a budget of their own. The
# scripts they hand on are read as any other (see script_readings), against budgets of
# their own as well, of the size of MAX_RESPLIT and MAX_TOKENIZED ("faithful_phase").
MAX_FAITHFUL = MAX_RESPLIT
# distinct -WorkingDirectory values of one powershell or pwsh command line in whose every
# directory its script is judged; past it the last ones are kept and rule 8 asks (pwsh
# 7.7.1 runs the script in the last one; the guard does not rely on which)
MAX_WORKING_DIRECTORIES = 4
# directories longer than this are not followed: a cd that reaches one leaves the guard
# unsure of the directory (UNSURE), so that a chain of cd's costs no more than it reads
MAX_DIRECTORY = 4096
# the programs that join the words of their script into one text and read that text again
REBUILT = ("eval", "cmd", "powershell", "pwsh") + EVALUATORS
# Options of powershell and pwsh (written -x, /x or --x) whose value is the next word: the
# name and the length of its shortest abbreviation the guard takes, then other short names.
PS_VALUE_OPTIONS = (("-executionpolicy", 3), ("-windowstyle", 2), ("-workingdirectory", 3), ("-outputformat", 2),
                    ("-inputformat", 4), ("-configurationname", 4), ("-configurationfile", 4),
                    ("-custompipename", 3), ("-settingsfile", 3), ("-psconsolefile", 3), ("-version", 2))
PS_VALUE_NAMES = ("-ep", "-wd", "-of", "-if")
# How Windows PowerShell 5.1 (powershell.exe) reads its own command line, measured on
# 5.1.26100: the options whose value is the next word, then the switches (the modes that run
# nothing, -ServerMode and -Help, read as switches), each with the length of its shortest
# abbreviation, then other short names. Any other option starts the command
# (powershell -SettingsFile "x;Remove-Item ..." runs Remove-Item), as does a word in --x or
# -x:y. -Version and -PSConsoleFile take a value as the first word of the line only
# (PS51_FIRST); anywhere else 5.1 does not know them.
PS51_VALUE_OPTIONS = (("-executionpolicy", 3), ("-windowstyle", 2), ("-workingdirectory", 3), ("-outputformat", 2),
                      ("-inputformat", 2), ("-configurationname", 7))
PS51_VALUE_NAMES = ("-ep", "-wd", "-of", "-if")
PS51_SWITCHES = (("-noprofile", 4), ("-nologo", 4), ("-noninteractive", 5), ("-noexit", 4), ("-sta", 3), ("-mta", 4),
                 ("-servermode", 2), ("-socketservermode", 3), ("-namedpipeservermode", 4),
                 ("-importsystemmodules", 4), ("-help", 2))
PS51_SWITCH_NAMES = ("-?",)
PS51_FIRST = ("-version", "-psconsolefile")
# what .NET trims from each word of the command line of powershell and pwsh (" -c" is -c)
PS_BLANKS = "\t\n\v\f\r \x85\xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a" \
            "\u2028\u2029\u202f\u205f\u3000"
# PowerShell's common parameters, which Invoke-Expression takes before its script: the
# switches, then those whose value is the next word (or glued to them: -ea:0), each with
# its alias (see common_parameter)
PS_COMMON_SWITCHES = ("-verbose", "-debug", "-vb", "-db")
PS_COMMON_VALUES = ("-erroraction", "-warningaction", "-informationaction", "-errorvariable", "-warningvariable",
                    "-informationvariable", "-outvariable", "-outbuffer", "-pipelinevariable",
                    "-progressaction", "-ea", "-wa", "-infa", "-ev", "-wv", "-iv", "-ov", "-ob", "-pv", "-proga")
# the parameters of Set-Location, Push-Location and Pop-Location, besides the common ones: a
# directory (True), the name of a stack, which is none (False), or a switch (None)
PS_LOCATION = (("-path", True), ("-literalpath", True), ("-pspath", True), ("-lp", True), ("-stackname", False),
               ("-passthru", None))
# what PowerShell takes as the dash of a parameter besides "-": en dash, em dash, horizontal bar
PS_DASHES = "\u2013\u2014\u2015"
CMD_DELIMITERS = " \t,;="  # what cmd skips between its words
# what cmd also skips before a command name (measured with real cmd: vertical tab, form feed
# and no-break space start pwsh after call, if, do or a line start; \xff does not)
CMD_BLANKS = CMD_DELIMITERS + "\x0b\x0c\xa0"
# The name powershell or pwsh in cmd text, as cmd finds the program: a " or ^ may stand
# between its letters (p"ws"h and p^wsh start pwsh: measured), any case, .exe or not, after
# anything that is no letter, digit or _ of any script (a folder, a quote, cmd's delimiters,
# a ( or @, a vertical tab, a no-break space: whatever cmd reads as the end of the word
# before; \xff, a letter, is not one: measured) and before anything that is no letter,
# digit, _ of any script, - or ., except a . after .exe (pwsh. is not run: measured; nor was
# pwsh.exe. with pwsh installed as an app execution alias, but Windows drops the dots that end
# the name of a file, and another install was not measured: it is read). A name that is only
# printed (echo pwsh ...) matches too: its reading is an extra one, which can only add a denial.
CMD_PS_NAME = re.compile(r"(?i)(?<!\w)(?:" + "|".join(r"[\^\"]*".join(n) for n in ("powershell", "pwsh"))
                         + r")(?:[\^\"]*\.[\^\"]*e[\^\"]*x[\^\"]*e(?![\w-])|(?![\w.-]))")
# a command of cmd that changes its directory (cd, chdir, pushd, popd: cd.. and cd\ too),
# wherever it stands, also inside double quotes ("cd" .. moves: measured); a " between its
# letters makes no such command (c"d" .. is not recognized: measured). A word that is only
# printed (echo cd) matches too, which can only add a denial (see cmd_programs)
CMD_CD = re.compile(r"(?i)(?<![A-Za-z0-9_])(?:chdir|pushd|popd|cd)(?![A-Za-z0-9_])")
# what follows PowerShell's stop-parsing token --%, to the end of its line: the program
# gets it as written, quotes included
PS_STOP_PARSED = re.compile(r"(?<![^\s])--%([^\n]*)")
# the one budget of the reading of the command lines cmd text hands to powershell and pwsh
# (see run_cmd_handed), in one call: the characters of each cmd text and of each of its
# variants, counted before it is scanned (see cmd_programs), of each command line read from
# it, and of every reading made below them (the scripts they hand on, those read again as
# their tokenizer and their shell read them, and the tokens read again: see phase_key), all
# in CALL["cmd_spent"]; past it the rest is not read (rule 8 asks). That reading comes after
# every other one, the faithful readings included, so it never spends the budget of another
# reading. One budget for the whole reading, of the size each kind of reading had in it on
# its own before, bounds its work (a sample: the slowest command measured took about half a
# second in it). cmd text is scanned once for each of its variants (see cmd_texts) and what
# it hands on is read several ways, so that a long command line cmd hands on may not be read
# whole, and rule 8 asks.
MAX_CMD_HANDED = MAX_RESPLIT
UNREADABLE = None  # stands, among the scripts of a command, for one the guard cannot read
# a word that, joined to others by single spaces and read again, is the same word ($x
# included: the guard reads a variable as the same word in both)
PLAIN = re.compile(r"[\w./:=+,%$-]+")
# where drop_heredocs looks next, by what encloses the position: commands, "..." or $'...'
HEREDOC_STOPS = {"": re.compile(r"[\\'\"`()#<]"), '"': re.compile(r"[\\\"`$]"), "$'": re.compile(r"[\\']")}
# What drop_heredocs tracks as enclosing a position: quotes ("'", '"', "$'"), commands
# ("`", "$(" for a command or process substitution, "(" for a subshell) and arithmetic
# ("$((", "((", and "a(" for a parenthesis inside either), where "<<" is a shift.
ARITHMETIC = ("$((", "((", "a(")
WORD_ENDS = " \t\r;|&()<>`"  # after one of these, unless it is escaped, a "#" starts a comment
LOG_NAME = "command_guard.jsonl"
LOCK_NAME = LOG_NAME + ".lock"  # empty file whose only use is to carry the log lock
LOCK_WAIT = 0.2  # seconds a denial waits for the log lock before its record is dropped
LOCK_POLL = 0.002  # seconds between two attempts to take the log lock
MAX_LOG_BYTES = 5 * 1024 * 1024  # a larger log is renamed to LOG_NAME + ".1" before appending
MAX_LOGGED = 500  # characters of the command (or file path) kept in a log record
REDACTED = "<redacted>"
# Secrets as they usually appear in a command, for the log only (the decision reads the
# original). Every repetition is bounded, so that a long hostile command stays linear.
# Patterns as text, matched without regard to case: only a denial pays for compiling them.
SECRETS = (
    (r"(authorization[ \t]{0,3}[:=][ \t]{0,3})(?:(?:bearer|basic|token)[ \t]{1,8})?[^\s'\"]+",
     r"\1" + REDACTED),
    (r"\b(bearer[ \t]{1,8})[^\s'\"]+", r"\1" + REDACTED),
    (r"((?:token|passw(?:or)?d|pwd|secret|api[_-]?key)[\w-]{0,40}['\"]?[ \t]{0,3}[=:][ \t]{0,3})"
     r"(?:\"[^\"\n]{0,400}\"|'[^'\n]{0,400}'|[^\s'\"&;|]+)", r"\1" + REDACTED),
    (r"(--[\w-]{0,40}(?:token|passw(?:or)?d|pwd|secret|api[_-]?key)[\w-]{0,40}[ \t]{1,3})"  # --password value
     r"(?:\"[^\"\n]{0,400}\"|'[^'\n]{0,400}'|(?!-)[^\s'\"&;|]+)", r"\1" + REDACTED),
    # scheme://user:password@host (up to the last "@" before the host: p@ss is one password)
    (r"(://[^/\s:@]{0,100}:)[^\s/]{1,400}@", r"\1" + REDACTED + "@"),
    # -u user:password (also -sSu), --user and --proxy-user user:password, as curl and
    # wget take them: quoted, then bare
    (r"((?<![\w-])(?:-[a-z]{0,10}u[ \t]{0,3}|--(?:proxy-)?user(?:=|[ \t]{1,3}))(['\"])[^'\"\n:]{1,100}:)[^'\"\n]{0,400}(?=\2)",
     r"\1" + REDACTED),
    (r"((?<![\w-])(?:-[a-z]{0,10}u[ \t]{0,3}|--(?:proxy-)?user(?:=|[ \t]{1,3}))['\"]?[^\s:'\"]{1,100}:)[^\s'\"&;|]{1,400}",
     r"\1" + REDACTED),
    (r"(\bsshpass[ \t]{1,3}-p[ \t]{0,3})(?:\"[^\"\n]{0,400}\"|'[^'\n]{0,400}'|[^\s'\"&;|]+)",  # sshpass -p X
     r"\1" + REDACTED),
    # mysql -pX, -p'X' and -p"X" (the password is glued to the option), within the same
    # simple command
    (r"(\b(?:mysql|mysqldump|mysqladmin|mariadb)\b[^\n&;|]{0,200}?[ \t]-p)"
     r"(?:\"[^\"\n]{0,400}\"|'[^'\n]{0,400}'|[^\s'\"&;|-][^\s'\"&;|]{0,400})", r"\1" + REDACTED),
    (r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{16,}|sk-[\w-]{16,}|xox[baprs]-[\w-]{8,})", REDACTED),
    (r"(?-i:\b(?:AKIA|ASIA)[0-9A-Z]{16}\b)", REDACTED),
)
# The confirmation asked for the commands of rule 2 that discard work: what each one
# loses (for the others: uncommitted changes) and what to look at before confirming.
ASK_REASON = "command_guard rule 2 (git {sub} {loses}). The guard does not inspect the repository: {check}"
LOSES = {"clean": "deletes untracked files, if there are any", "stash drop": "deletes a stash"}
LOSES_CHANGES = "discards uncommitted changes, if there are any"
CHECK = {"clean": "preview with `git clean -n`, or keep the files with `git stash -u`, before you confirm.",
         "stash drop": "look at it with `git stash show -p` before you confirm."}
CHECK_CHANGES = "check `git status`, or keep the changes with `git stash -u`, before you confirm."
# Permission modes (the "permission_mode" of the hook input) in which the documentation
# says that an "ask" is followed by a prompt or by a denial. In any other one, missing and
# unknown values included, the guard cannot rely on someone answering: it denies.
ASK_MODES = ("default", "acceptEdits", "plan", "auto", "dontAsk")
# Rule 8: the command was not analysed, so no rule has been applied to it. The person is
# asked in the modes of ASK_MODES and the command is denied in any other, as for rule 2.
UNANALYSED = "8 (the command could not be analysed: {why})"
UNANALYSED_CHECK = "The guard has not checked it against its rules: read the whole command before you confirm."
TOO_LONG = f"it is longer than {MAX_COMMAND} characters"
TOO_DEEP = f"it nests more than {MAX_NESTING} shells"
TOO_MANY = "the options of its wrappers leave too many readings"
TOO_MANY_SCRIPTS = "the scripts it hands to eval, cmd or PowerShell can be read in too many ways"
TOO_DEEP_GROUPS = f"it nests PowerShell groups more than {MAX_GROUPS} deep"
ENCODED = "it hands PowerShell an encoded command"
SPLATTED = "it gives a deletion its parameters by splatting"
FAILED = "the guard failed while reading it"
TOO_SLOW = "the analysis ran out of time"
# Seconds from the start of hook() after which an analysis that is not over is answered with
# rule 8. Half the timeout hooks.json gives the hook: the rest is for what this clock does
# not see (the launcher and Python starting) and for a busy machine, where the thread that
# answers wakes late.
ANSWER_BY = 5.0
UNASKED_ADVICE = ("In this permission mode nobody is asked to confirm it, so the guard denies it. "
                  "The person can run it themselves (in Claude Code: a prompt line starting with `!`).")
# Rule 9: a command that merges or approves a pull request or a merge request, or turns on
# its auto-merge. The person is asked in the modes of ASK_MODES and the command is denied
# in any other, as for rule 2. The act, as the reason names it:
FORGE_ASK = ("command_guard rule 9 ({act}). The guard does not look at the pull request or merge request: "
             "check what it merges, its review and its checks before you confirm.")
GH_MERGE = "gh pr merge merges a pull request or turns on its auto-merge"
GH_APPROVE = "gh pr review --approve approves a pull request"
GLAB_MERGE = "glab mr merge merges a merge request or turns on its auto-merge"  # glab mr accept too
GLAB_APPROVE = "glab mr approve approves a merge request"
GLAB_AUTO_MERGE = "glab mr create --auto-merge turns on auto-merge"
API_ACT = "an API call may merge or approve a pull request or merge request"
GRAPHQL_ACT = "a GraphQL call may merge or approve a pull request or merge request"
FALSE_VALUES = ("false", "0", "f")  # what a boolean option of gh and glab reads as false, in lower case
# The API endpoints of an act ("act"), searched for in each word as it is written: one path
# segment each ([^/\s?#]+), so that the cost of a search stays linear in the word. GitHub:
# merge a pull request, submit a review (or the events of a pending one), merge a branch,
# each under repos/OWNER/REPO/ or under repositories/ID/, the alias GitHub gives a
# repository by its number; GitLab: merge or approve a merge request. And the GraphQL
# endpoint of either ("graphql").
GITHUB_PREFIX = r"(?:^|/)(?:repos/[^/\s?#]+|repositories)/[^/\s?#]+/"
ENDPOINTS = (
    ("act", re.compile(GITHUB_PREFIX + r"pulls/[^/\s?#]+/merge/?(?:[?#]|$)", re.I)),
    ("act", re.compile(GITHUB_PREFIX + r"pulls/[^/\s?#]+/reviews(?:/[^/\s?#]+/events)?/?(?:[?#]|$)", re.I)),
    ("act", re.compile(GITHUB_PREFIX + r"merges/?(?:[?#]|$)", re.I)),
    ("act", re.compile(r"(?:^|/)projects/[^/\s?#]+/merge_requests/[^/\s?#]+/(?:merge|approve)/?(?:[?#]|$)",
                       re.I)),
    ("graphql", re.compile(r"(?:^|/)graphql/?(?:[?#]|$)", re.I)),
)
# The same endpoints of an act, segment by segment, for a word that holds an expansion (see
# act_path): "seg" is any segment (an owner, a repository, the number of a repository, a
# project), "num" a number (of a pull request, a merge request or a review), any other part
# is a word of the path
ACT_PATHS = tuple(start + rest for start in (("repos", "seg", "seg"), ("repositories", "seg"))
                  for rest in (("pulls", "num", "merge"), ("pulls", "num", "reviews"),
                               ("pulls", "num", "reviews", "num", "events"), ("merges",))) + (
             ("projects", "seg", "merge_requests", "num", "merge"),
             ("projects", "seg", "merge_requests", "num", "approve"))
NUMBER_CHARS = "0123456789%abcdef"  # what a number written as text may hold, in lower case (%31 is 1)
NAME_START = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"
NAME_CHARS = NAME_START + "0123456789"
# what may make act_path find an expansion, a placeholder or a pattern in a word
WILD_CHARS = re.compile(r"[$`%!{:*?\[~@]")


def act_positions():
    """The positions of ACT_PATHS for act_path, one bit each, laid end to end path after
    path: (what each position takes: a character of a word of the path, "/", "seg" for a
    character of a segment, "num" for one of a number; the first position of each path; the
    last; those that take one character more after their own, a segment or a number; those of
    the words of the path; those of a "/"; for k = 1, 2, 4 ... 32, those at least k positions
    after the first of their path)."""
    takes, first, last, loop, word, slash, far = [], 0, 0, 0, 0, 0, [0] * 6
    for path in ACT_PATHS:
        start = len(takes)
        for n, part in enumerate(path):
            if n:
                slash |= 1 << len(takes)
                takes.append("/")
            if part in ("seg", "num"):
                loop |= 1 << len(takes)
                takes.append(part)
            else:
                for ch in part:
                    word |= 1 << len(takes)
                    takes.append(ch)
        first |= 1 << start
        last |= 1 << (len(takes) - 1)
        for p in range(start, len(takes)):
            for j in range(6):
                if p - start >= 1 << j:
                    far[j] |= 1 << p
    return tuple(takes), first, last, loop, word, slash, tuple(far)


ACT_TAKES, ACT_FIRST, ACT_LAST, ACT_LOOP, ACT_WORD, ACT_SLASH, ACT_FAR = act_positions()
ACT_ALL = (1 << len(ACT_TAKES)) - 1
ACT_MASKS = {}  # the positions that take each character, as act_key gives it: see act_mask
# GraphQL mutations that merge, approve or enqueue a pull request or merge request, or merge
# a branch: searched for in the text of the command, with the case GraphQL gives them
MUTATIONS = re.compile(r"(?<![\w$])(?:mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest|"
                       r"addPullRequestReview|submitPullRequestReview|mergeBranch|mergeRequestAccept)(?!\w)")
GQL_DOCUMENT = re.compile(r"\s*(?:\{|query\b|mutation\b|subscription\b|fragment\b|#)")  # a GraphQL document, as written
# in a GraphQL query given as text: what a shell or PowerShell may still replace, a
# backtick, $( and ${, and a special parameter ($@, $*, $#, $?, $!, $$, $-, $_, $0 to $9;
# $_ is also the pipeline variable of PowerShell, and $^ is an automatic variable of
# PowerShell, the first word of the last line); not a GraphQL variable ($n), a $ followed
# by a letter
GQL_OPAQUE = re.compile(r"`|\$[({@*#?!$0-9_^-]")
# what gh replaces with the repository or the branch of the call in the endpoint and in the
# value of -F (--field), not of -f: {owner}, {repo}, {branch}, and :owner, :repo, :branch
# before a character that is not a letter, a digit or "_" (measured with gh 2.102.0; case
# matters: {REPO} is sent as it is)
PLACEHOLDER = re.compile(r"\{(?:owner|repo|branch)\}|:(?:owner|repo|branch)(?![0-9A-Za-z_])")
PLACEHOLDER_NAMES = ("owner", "repo", "branch")
# the options of gh api and glab api that take a value, short and long, so that the words
# that are not an option or the value of one are known (see api_fields). -R and --repo are
# read as glab's global option, which takes a repository
API_SHORT = {"gh": "XFfHqptR", "glab": "XFfHR"}
API_LONG = ("--method", "--field", "--raw-field", "--form", "--header", "--input", "--hostname", "--jq",
            "--template", "--preview", "--cache", "--repo")
FIELDS = ("-F", "-f", "--field", "--raw-field", "--form")
FILLED = ("-F", "--field")  # the fields whose value gh fills (see PLACEHOLDER)
# in a word of gh or glab that is not the value of an option: what a shell, cmd or
# PowerShell replaces before the tool sees it, and which may so become one or more options
# (an option from "$(echo -XPUT)" is an option): a backtick, a $ that ends the word or
# stands before (, {, a name or a special parameter, a cmd variable %NAME%, a brace
# expansion {a,b}, and a word that starts with @ (PowerShell's splatting, @args). A PowerShell
# expression ( ), $( ) or @( ) leaves no word or a bare $ or @ in its place: see held in run().
# For the query of a GraphQL call, the expansions that word_parts finds count as well
EXPANDED = re.compile(r"`|\$(?:$|[({A-Za-z_@*#?!$0-9^-])|%[A-Za-z_]\w*%|\{[^{}]*,|^@")
# hook input of this call, what it acts on (for the log), the confirmation to ask for
# ("ask"), why the command could not be analysed ("unanalysed"), the tokens read again
# so far ("reread"), the characters of scripts read so far ("resplit"), the readings
# made so far ("made", and "made_first" for those earlier versions made: see script_readings),
# and the PowerShell text left to read as its tokenizer bounds it ("tokenized"), the texts
# left so far ("tokenized_made") and the characters of those read ("tokenized_chars"), and
# the same for the text left to read as its shell reads it ("faithful", "faithful_made",
# "faithful_chars"), whether those readings have begun ("faithful_phase") and what the
# readings made since have spent ("faithful_resplit", "faithful_tokenized"); for
# rule 9: the act found ("forge"), the tokens of gh and glab read again ("reread_forges"),
# what each word names among ENDPOINTS ("endpoints"), whether the command names a
# mutation of MUTATIONS ("mutations") and whether each word, as the guard reads it, names
# one ("mutation_words"); the commands each text was split into ("splits": see split); and,
# only in the hook's own process, when it began ("began") and the lock whose holder may
# answer ("answer": see claim)
CALL = {}


def lock_log(path):
    """Take the log lock: the descriptor that holds it, or None when LOCK_WAIT ran out.

    It is an operating system lock on a dedicated file (a byte range on Windows, flock
    elsewhere), not the existence of that file: the system drops it when the descriptor
    is closed, which includes the death of the process, so a crash cannot leave the log
    locked. Attempts never block, so the wait is bounded by LOCK_WAIT."""
    fd = private_open(path, os.O_RDWR)
    try:
        if os.name == "nt":
            import msvcrt
            attempt = lambda: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            attempt = lambda: fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        deadline = time.monotonic() + LOCK_WAIT
        while True:
            try:
                attempt()
                return fd
            except OSError:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                time.sleep(min(LOCK_POLL, left))
    except BaseException:
        os.close(fd)
        raise
    os.close(fd)
    return None


def unlock_log(fd):
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)  # the descriptor is still at offset 0
    except OSError:
        pass
    finally:
        os.close(fd)  # closing releases the lock everywhere


def logged(value):
    """Hook input field as it is logged: a string or None, so that the record is always
    standard JSON (a NaN or Infinity in the input would otherwise be written as such)."""
    return value if value is None or isinstance(value, str) else str(value)[:MAX_LOGGED]


def redact(text):
    """The text with what looks like a credential replaced. Best effort: for the log only."""
    for pattern, replacement in SECRETS:
        text = re.sub(pattern, replacement, text, flags=re.I)
    return text


def printable(text):
    """JSON text with every control, format, separator, surrogate, private or unassigned
    character written as a \\uXXXX escape, so that a logged command cannot draw on the
    terminal that shows the log, hide part of itself or break the line. Letters, marks,
    digits, punctuation and symbols of any script stay readable."""
    import unicodedata  # imported late: only a denial needs it

    def escape(m):
        c = m.group()
        return json.dumps(c)[1:-1] if unicodedata.category(c)[0] in "CZ" else c
    return re.sub(r"[^ -~]", escape, text)


def private_open(path, flags):
    """Open for binary writing a file that only its owner can read, when this call creates
    it. The permissions of a file that already exists are left as they are."""
    return os.open(path, flags | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)


def log_denial(rule, reason, decision="deny"):
    """Append one JSON line describing the denial, or the confirmation asked for. Never
    raises: the decision is already made."""
    try:
        data = CALL.get("data") or {}
        subject = str(CALL.get("subject") or "")
        # redacted before it is cut, within a bounded window: a secret that straddles the
        # cut is still recognised, and the cost stays small
        shown = redact(subject[:4 * MAX_LOGGED])
        record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "session_id": logged(data.get("session_id")),
                  "agent_id": logged(data.get("agent_id")),
                  "tool_name": logged(data.get("tool_name")),
                  "cwd": logged(data.get("cwd")),
                  "decision": decision,
                  "rule": int(rule.split()[0]),
                  "reason": reason,
                  "command": shown[:MAX_LOGGED],
                  # true exactly when the logged text is not the whole redacted command
                  "truncated": len(shown) > MAX_LOGGED or len(subject) > 4 * MAX_LOGGED}
        text = printable(json.dumps(record, ensure_ascii=False, allow_nan=False))
        line = (text + "\n").encode("utf-8", "replace")
        config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        if not os.path.isdir(config):
            return  # no Claude configuration in this home: do not create one just to log
        data = os.environ.get("CLAUDE_PLUGIN_DATA")  # the plugin's own folder, kept across updates
        folder = os.path.join(data, "logs") if data else os.path.join(config, "hooks", "logs")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        path = os.path.join(folder, LOG_NAME)
        # Appending is not atomic everywhere (the Windows C runtime seeks to the end and
        # then writes), and the size check and the rename of a rotation must not be split
        # by another process: both happen under a lock shared by every session and agent.
        fd = lock_log(os.path.join(folder, LOCK_NAME))
        if fd is None:
            return  # lock not obtained in time: the record is dropped
        try:
            if os.path.lexists(path) and not os.path.isfile(path):
                return  # not a regular file: opening a FIFO without a reader would never return
            try:
                if os.path.getsize(path) > MAX_LOG_BYTES:
                    os.replace(path, path + ".1")
            except OSError:
                pass  # no log yet, or it cannot be rotated: keep appending
            # a new log is private from its creation, and so is the rotated one: it is
            # this same file under another name
            with os.fdopen(private_open(path, os.O_WRONLY | os.O_APPEND), "ab") as f:
                f.write(line)
        finally:
            unlock_log(fd)
    except Exception:
        pass


def claim():
    """Take the right to answer, for the thread that analyses: from here on the watchdog says
    nothing. When the watchdog has it already, its answer is the one: this never returns, and
    the watchdog ends the process. Nothing to do without a watchdog, or the second time."""
    lock = CALL.get("answer")
    if lock is not None:
        while not lock.acquire(False):
            time.sleep(1)
        CALL["answer"] = None


def give(decision, rule, reason):
    """Write the decision, in one piece, and log it. Only for who has the right to answer."""
    sys.stdout.write(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": decision,
        "permissionDecisionReason": reason}}))
    sys.stdout.flush()  # the decision is out before the log is touched
    log_denial(rule, reason, decision)


def decide(decision, rule, reason):
    claim()
    give(decision, rule, reason)
    sys.exit(0)


def watch(lock, seconds, answer):
    """The watchdog, a thread of its own: when the analysis is not over in time, give the
    answer made beforehand and end the process. The analysis is not asked to stop, because
    code that is slow in a way nobody foresaw would not look whether it was asked. What it
    cannot do is run while one call of Python lasts, such as one match of a regular expression:
    those have to be fast by themselves."""
    time.sleep(seconds)
    if lock.acquire(False):
        try:
            give(*answer)
        finally:
            os._exit(0)


def start_watch():
    lock = _thread.allocate_lock()
    left = max(0.0, CALL["began"] + ANSWER_BY - time.monotonic())
    try:
        _thread.start_new_thread(watch, (lock, left, unanalysed(TOO_SLOW)))
    except Exception:
        return  # no thread to be had: the analysis goes on without a deadline
    CALL["answer"] = lock


def deny(rule, advice):
    decide("deny", rule, f"Blocked by command_guard rule {rule}. {advice}")


def unanalysed(why):
    """The answer of rule 8, as decide() takes it: "ask" in a permission mode where a prompt
    or a denial follows, "deny" in any other."""
    rule = UNANALYSED.format(why=why)
    if asked():
        return "ask", "8", f"command_guard rule {rule}. {UNANALYSED_CHECK}"
    return "deny", rule, f"Blocked by command_guard rule {rule}. {UNASKED_ADVICE}"


def asked():
    """Whether somebody is known to be asked in the permission mode of this call."""
    mode = (CALL.get("data") or {}).get("permission_mode")
    return isinstance(mode, str) and mode in ASK_MODES


def confirm():
    """Answer for a command that could not be analysed (rule 8) or, when it could, for the
    merge or approval found by check_forge or check_endpoint (rule 9) or the discarding git
    command found by check_git (rule 2): "ask" in a permission mode where a prompt or a
    denial follows, "deny" in any other. Called once the analysis is over, so that a denial
    anywhere in the command comes first. Rule 8 comes before rule 9, and rule 9 before rule
    2: the question of rule 8 covers the whole command, and a merge or an approval acts on
    a shared repository, beyond the work tree."""
    if CALL.get("unanalysed"):
        decide(*unanalysed(CALL["unanalysed"]))
    act = CALL.get("forge")
    if act:
        if asked():
            decide("ask", "9", FORGE_ASK.format(act=act))
        deny(f"9 ({act})", UNASKED_ADVICE)
    sub = CALL["ask"]
    loses = LOSES.get(sub, LOSES_CHANGES)
    if asked():
        decide("ask", "2", ASK_REASON.format(sub=sub, loses=loses, check=CHECK.get(sub, CHECK_CHANGES)))
    deny(f"2 (git {sub} {loses})", UNASKED_ADVICE)


def drop_heredocs(cmd, ps=False):
    """Remove here-document bodies, which are data. One pass: linear in the command length.
    PowerShell has no here-documents (its here-strings are handled in split).

    A "<<WORD" opens one only where the shell reads commands: not inside quotes (unless in
    a $( ... ) or backticks there), not in a comment and not in arithmetic, where it is a
    shift. Otherwise the lines that follow it are commands, and they stay.

    The body starts where the shell reads the next newline as the end of a command: not
    after a line that ends in a backslash, and not while a quote or a substitution opened
    after the "<<WORD" is still open. The lines before that are commands, and they stay."""
    if ps or "<<" not in cmd:
        return cmd
    from bisect import bisect_right
    lines = cmd.split("\n")
    where = {}  # (leading tabs removed, as <<- allows; line) -> indices of the lines equal to it
    for k, line in enumerate(lines):
        line = line.rstrip("\r")
        where.setdefault((False, line), []).append(k)
        where.setdefault((True, line.lstrip("\t")), []).append(k)
    out, last = [], 0
    # What encloses the position, innermost last: see ARITHMETIC. It carries over from a
    # line to the next, but not through a body.
    inside = []
    # For each of them: how many here-documents had been opened when the innermost thing at
    # or below it in which a newline does not end a command was opened (everything but a
    # subshell). Those here-documents wait for it to close. 0 when there is no such thing.
    since = []
    pending = []  # here-documents whose body has not started: (its number, its terminator lines)
    opened_docs = 0  # here-documents opened so far: the number of the last one

    # the line continues a word of the line before, which ends in a backslash (a\<newline>#b)
    midword = False

    while last < len(lines):
        line, kept, i, start, continued = lines[last], [], 0, 0, False
        # in this line: the last escaped character, and the last ")" or "`" that closed a
        # substitution. Neither ends a word: the "#" that follows one starts no comment.
        escaped = closed = -1
        while True:
            top = inside[-1] if inside else ""
            if top == "'":
                i = line.find("'", i)
                if i < 0:
                    break
                inside.pop()
                since.pop()
                i += 1
                continue
            m = HEREDOC_STOPS[top if top in ('"', "$'") else ""].search(line, i)
            if not m:
                break
            i, c = m.start(), m.group()
            opened = ""
            if c == "\\":
                # at the end of the line it joins the next one to this line
                continued = i + 1 == len(line) or (i + 2 == len(line) and line.endswith("\r"))
                i += 1  # escaped character
                if not continued:
                    escaped = i
            elif top == "$'":
                inside.pop()
                since.pop()
            elif top == '"':
                if c == '"':
                    inside.pop()
                    since.pop()
                elif c == "`":
                    opened = c
                elif line.startswith("$(", i):
                    opened = "$((" if line.startswith("(", i + 2) else "$("
                    i += len(opened) - 1
            elif c == "<":
                opener = None if top in ARITHMETIC else HEREDOC.match(line, i)
                found = where.get((opener.group(1) == "-", opener.group(3)), ()) if opener else ()
                if bisect_right(found, last) == len(found):
                    i += 1  # not an opener, or no terminator line: not a here-document
                    continue
                kept.append(line[start:i])
                i = start = opener.end()
                opened_docs += 1
                pending.append((opened_docs, found))
                continue
            elif c == "#":
                # a comment starts only where a word does: echo a\ #b, a\;#b and $(x)#b are words
                if not midword if i == 0 else line[i - 1] in WORD_ENDS and i - 1 not in (escaped, closed):
                    break  # comment: the rest of the line is not read
            elif c in "'\"":
                opened = "$'" if c == "'" and i and line[i - 1] == "$" else c
            elif c == "(":
                substitution = i and line[i - 1] in "$<>"  # $( ... ), <( ... ), >( ... )
                if line.startswith("(", i + 1):
                    opened = "$((" if substitution else "(("
                    i += 1
                else:
                    opened = "$(" if substitution else "a(" if top in ARITHMETIC else "("
            elif c == ")":
                if top in ("$((", "(("):
                    # The first of the two that close it: what is left is "$(" or "(", which
                    # the second one closes. When no second one follows, it was not
                    # arithmetic but a subshell inside the other, and that is what is left.
                    inside[-1] = top[:-1]
                    if top == "((":
                        since[-1] = since[-2] if len(since) > 1 else 0
                elif top in ("(", "$(", "a("):
                    inside.pop()
                    since.pop()
                    if top == "$(":
                        closed = i
            elif top == "`":
                inside.pop()
                since.pop()
                closed = i
            else:
                opened = "`"
            if opened:
                inside.append(opened)
                since.append(opened_docs if opened != "(" else since[-1] if since else 0)
            i += 1
        out.append("".join(kept) + line[start:])
        if continued:
            body = line.rstrip("\r")[:-1]  # a line that is only the backslash changes nothing
            if body:
                midword = not (body[-1] in WORD_ENDS and len(body) - 1 not in (escaped, closed))
        else:
            midword = False
        if pending and not continued:
            # the bodies that start here: of the here-documents opened after everything in
            # which this newline does not end a command (their number is above "waits")
            first, waits = len(pending), since[-1] if since else 0
            while first and pending[first - 1][0] > waits:
                first -= 1
            for _, found in pending[first:]:
                at = bisect_right(found, last)
                if at < len(found):
                    last = found[at]
            del pending[first:]
        last += 1
    return "\n".join(out)


def split(cmd, ps=False, tokenizer=False, shell=None):
    """Split a command line into simple commands: [(separator, tokens, inputs, depth)].
    ps: PowerShell syntax (the escape character is the backtick and the backslash is an
    ordinary path character; <# ... #> is a comment).

    Quotes are removed, comments and output redirections dropped; the targets of "<"
    go to inputs. The separator is what precedes the command: "|" (pipe), "$(", "<(" or
    "(" (it is a substitution inside the command listed just before it) or ";" (any
    other). depth counts the enclosing subshells. A command that contains a substitution
    keeps the tokens that follow the closing parenthesis.

    tokenizer (with ps): the quotes and braced variables are bounded as PowerShell's tokenizer
    bounds them. A typographic quote is the quote it stands for (PS_QUOTES), in a here-string
    too; one that opens or closes nothing stays in the text of its word. A braced variable
    ${...} is part of the word, outside quotes, inside double quotes and in the body of an
    expandable here-string: it ends at the first } that a backtick does not escape, and a
    quote inside it is literal. The variable $$, and @$ at the start of a word, are one part
    of a word too, so no ${ starts at their $. A subexpression $( ) in a double-quoted string
    or a @" here-string is part of the word, with the quotes of its own code. An unclosed one, which PowerShell does
    not parse, is read as without braces (an empty one, which it does not parse either, gives
    the same word read either way).

    shell: the text is read as that shell reads it (see faithful). "bash": inside double
    quotes a backslash escapes ", \\, $ and a backtick (the backslash goes, the character
    stays) and a backslash before a line end removes both. "pwsh" (pwsh 7) and "powershell"
    (Windows PowerShell 5.1), with ps and tokenizer: a backtick, outside quotes and inside
    double quotes, and in the body of a @" here-string, gives the character PS_ESCAPES says
    (`u{hex} in pwsh 7 only); a quote doubled inside quotes of its kind is one quote; a word
    that begins with a quote ends where that quote closes ('C:\\'-Recurse is C:\\ and
    -Recurse), unless a comma and a word follow it ('a','b' is one word); an = (or +=, -=,
    *=, /=, %=, ??=) after words that may all be the target of an assignment ($x, [int]$x,
    $a, $b, $a[$i + 1]) ends the command, and the right side is a command of its own; a
    literal group among the words of a command (see literal), ('--hard'), @('a','b'),
    $('--force'), ('--ha'+'rd') or (('x')), is read as its values, each a word of its own
    (a word glued before it ends there; x@ stays a word; glued after x$ its value is part of
    the word), and after & or . it names the command; a NUL ends the word; and in Windows
    PowerShell 5.1 a word handed to a program of NATIVES loses its double quotes.

    A text is split once in a call for each syntax and version (CALL["splits"]): the same
    commands are handed out again, shared by reference, so no caller may change them.
    """
    key = (cmd, ps, tokenizer, shell)
    splits = CALL.setdefault("splits", {})
    if key not in splits:
        splits[key] = split_once(cmd, ps, tokenizer, shell)
    commands, too_deep = splits[key]
    if too_deep:
        CALL["unanalysed"] = TOO_DEEP_GROUPS  # the analysis of the rest goes on: a denial still wins
    return commands


def split_once(cmd, ps, tokenizer, shell):
    """split() of one text: its commands, and whether it nests PowerShell groups deeper than
    MAX_GROUPS (rule 8 asks)."""
    versioned = shell in ("pwsh", "powershell")  # PowerShell read as that version reads it
    seven = shell == "pwsh"
    if versioned:
        ps = tokenizer = True
    quoting = PS_QUOTES if tokenizer else {}  # each character read as a quote: the quote it is
    out, stack, toks, ins, cur, quote, sep, redir, i = [], [], [], [], None, "", ";", "", 0
    too_deep = False  # a group nests deeper than MAX_GROUPS (see literal)
    # every ${ from this index on is unclosed: no } that a backtick does not escape follows it
    # (the scan from any later ${ meets the same pairs of escapes, as it starts after a "{")
    no_brace = len(cmd) + 1

    def brace_end(start):
        """The index of the } that ends the braced variable at start, or -1."""
        nonlocal no_brace
        j = start + 2
        if j >= no_brace:
            return -1
        while True:
            m = BRACE_STOPS.search(cmd, j)
            if not m:
                no_brace = start + 2
                return -1
            if m.group() == "`":
                j = m.start() + 2
                continue
            return m.start()

    def herestring_end(start, kind):
        """The index of the newline before the line that closes the here-string of kind
        whose body starts after start, as PowerShell's tokenizer reads it, or -1."""
        if kind == "'":
            found = PS_HERESTRING_END.search(cmd, start)
            return found.start() if found else -1
        j = start
        while True:
            m = PS_HERESTRING_STOPS.search(cmd, j)
            if not m:
                return -1
            if m.group().startswith("\n"):
                return m.start()
            if m.group() == "$(":
                k = subexpression_end(m.end())
                if k < 0:
                    return -1  # PowerShell does not parse it
            else:
                k = brace_end(m.start()) if m.group() == "${" else -1
            j = k + 1 if k > 0 else m.end()

    def subexpression_end(start):
        """The index of the ) that ends the subexpression $( whose code starts at start, in a
        double-quoted string or a @" here-string, as PowerShell's tokenizer reads it, or -1
        when none does (PowerShell does not parse it). The code inside is not read as
        commands (see KNOWN_GAPS): only its own quotes, braced variables, comments and
        parentheses are followed, so that a quote or a ${ inside it bounds nothing outside."""
        stack, j = ["("], start  # "(": code, up to its ); '"': a double-quoted string in it
        while j < len(cmd):
            c, two = cmd[j], cmd[j:j + 2]
            if c == "`":
                j += 2
            elif two == "$$":
                j += 2
            elif two == "${" and (k := brace_end(j)) > 0:
                j = k + 1
            elif stack[-1] == '"':
                if two == "$(":
                    stack.append("(")
                    j += 2
                elif PS_QUOTES.get(c, c) == '"':
                    if PS_QUOTES.get(two[1:], two[1:]) == '"':
                        j += 2  # "" is one quote
                    else:
                        stack.pop()
                        j += 1
                else:
                    j += 1
            elif PS_QUOTES.get(c, c) == "'":  # a single-quoted string: '' is one quote
                j += 1
                while True:
                    if j >= len(cmd):
                        return -1
                    if PS_QUOTES.get(cmd[j], cmd[j]) == "'":
                        if PS_QUOTES.get(cmd[j + 1:j + 2], cmd[j + 1:j + 2]) != "'":
                            break
                        j += 1  # '' is one quote
                    j += 1
                j += 1
            elif PS_QUOTES.get(c, c) == '"':
                stack.append('"')
                j += 1
            elif c == "#" and (j == start or cmd[j - 1] in " \t\r\n;(|{}"):
                j = cmd.find("\n", j)  # a comment, to the end of the line
                if j < 0:
                    return -1
            elif two == "<#" and (j == start or cmd[j - 1] in " \t\r\n;(|{}"):
                j = cmd.find("#>", j + 2)
                if j < 0:
                    return -1
                j += 2
            elif c == "(":
                stack.append("(")
                j += 1
            elif c == ")":
                stack.pop()
                if not stack:
                    return j
                j += 1
            else:
                j += 1
        return -1

    unclosed = set()  # here-string quotes known to have no closing marker
    begun = False  # the word was begun by the quote that is open (see shell)
    bracket = 0  # the [ left open in the word, when it may be the target of an assignment ($a[$i + 1])
    called = -1  # the index after & and its blanks (see blank): a literal group there names the command
    # every word of the command so far may be the target of an assignment (see shell)
    targets = True
    groups = {}  # the index of the ( of a group: its end and values, or None (see literal)

    # the first line end, and the first #>, at or after any index of a range: (start, found),
    # found being len(cmd) when there is none (see blank)
    ahead = {"\n": (-1, -1), "#>": (-1, -1)}

    def find_ahead(j, mark):
        """The index of the first mark at or after j, or len(cmd): a range already searched is
        not searched again, so that comments in many groups cost linear time."""
        start, found = ahead[mark]
        if start <= j <= found:
            return found
        k = cmd.find(mark, j)
        ahead[mark] = (j, len(cmd) if k < 0 else k)
        return ahead[mark][1]

    def blank(j, lines):
        """The index after the blanks, comments and line continuations (a backtick before a
        line end) at index j, and its line ends when lines."""
        while j < len(cmd):
            c = cmd[j]
            if c in " \t\r" or (lines and c == "\n"):
                j += 1
            elif c == "`" and cmd.startswith(("\n", "\r\n"), j + 1):
                j = cmd.index("\n", j) + 1
            elif c == "#":
                j = find_ahead(j, "\n")
            elif cmd.startswith("<#", j) and find_ahead(j + 2, "#>") < len(cmd):
                j = find_ahead(j + 2, "#>") + 2
            else:
                break
        return j

    def as_text(value):
        """A value as a program is handed it: the items of an array joined by spaces."""
        return value if isinstance(value, str) else " ".join(as_text(v) for v in value)

    def literal(at, kind, depth=1):
        """The index of the ) that ends the group whose ( is at index at, and its value (a
        string, or a list for an array), when it is literal; None when it is not. kind is the
        character before the ( that makes it a subexpression, "@" or "$", or "(": a ( group
        holds one expression, over several lines only after its (, after an operator and
        before its ); @( ) and $( ) hold statements, ended by ; or a line end. An expression
        is strings (a double-quoted one without $) and literal groups, each maybe behind a
        cast ([string] joins an array) or a unary comma, joined by commas (an array; a comma
        binds tighter than +) and by + (a string, an array when the first one is). Comments
        and line continuations are blanks. Each group is read once (linear time); past MAX_GROUPS levels rule 8 asks."""
        nonlocal too_deep
        if at in groups:
            return groups[at]
        groups[at] = None
        if depth > MAX_GROUPS:
            too_deep = True  # the analysis of the rest goes on: a denial still wins
            return None
        j = blank(at + 1, True)
        if kind == "(":
            if cmd[j:j + 1] == ")":
                groups[at] = (j, [])
                return groups[at]
            part = expression(j, depth)
            if part is None:
                return None
            j = blank(part[0], True)
            value = part[1]
        else:
            value = []
            while cmd[j:j + 1] != ")":
                if cmd[j:j + 1] == ";":
                    j = blank(j + 1, True)
                    continue
                part = expression(j, depth)
                if part is None:
                    return None
                value += part[1] if isinstance(part[1], list) else [part[1]]
                j = blank(part[0], False)
                if cmd[j:j + 1] not in (")", ";", "\n"):
                    return None
                j = blank(j, True)
            if kind == "$" and len(value) == 1:
                value = value[0]  # a subexpression of one value is that value
        if cmd[j:j + 1] != ")":
            return None
        groups[at] = (j, value)
        return groups[at]

    def expression(j, depth):
        """The index after the expression at index j, and its value, or None: comma lists
        joined by +."""
        part = commas(j, depth)
        if part is None:
            return None
        j, value = part
        joined = list(value) if isinstance(value, list) else None  # an array: its items
        pieces = None if joined is not None else [value]  # a string: its pieces
        while True:
            k = blank(j, False)
            if cmd[k:k + 1] != "+":
                break
            part = commas(blank(k + 1, True), depth)
            if part is None:
                return None
            j, right = part
            if joined is not None:
                joined += right if isinstance(right, list) else [right]
            else:
                pieces.append(as_text(right))
        return j, joined if joined is not None else "".join(pieces)

    def commas(j, depth):
        """The index after the comma list at index j, and its value (one operand alone is
        its own value), or None."""
        items = []
        while True:
            unary = False
            while cmd[j:j + 1] == ",":
                unary, j = True, blank(j + 1, True)
            part = operand(j, depth)
            if part is None:
                return None
            j, value = part
            items.append([as_text(value)] if unary else value)  # ,x: an array of one item
            k = blank(j, False)
            if cmd[k:k + 1] != ",":
                break
            j = blank(k + 1, True)
        return j, items if len(items) > 1 else items[0]

    def herestring_body(start, close, kind, literal_only=False):
        """The text of the body of a here-string of kind, from index start to the line end at
        close, as the version read reads it: without the \r of that line end, with the escapes
        of a @" here-string read. literal_only: None for a @" one that holds a variable."""
        stop = close - 1 if cmd[close - 1:close] == "\r" and close > start else close
        if kind != '"':
            return cmd[start:stop]
        k = start
        while literal_only and (k := cmd.find("$", k, stop)) >= 0:
            if not escapes_at(start, k):
                return None
            k += 1
        return unescaped(start, stop)

    def escapes_at(start, k):
        """Whether the character at index k is escaped by a backtick, counting from start."""
        n = 0
        while k - n - 1 >= start and cmd[k - n - 1] == "`":
            n += 1
        return n % 2 == 1

    def operand(j, depth):
        """The index after the string, here-string or literal group at index j, behind its
        casts, and its value, or None."""
        joins = False
        while (m := PS_CAST.match(cmd, j)):
            joins = joins or m.group(1).lower() in ("string", "system.string")
            j = m.end()
        c = quoting.get(cmd[j:j + 1], cmd[j:j + 1])
        if c in ("@", "$") and cmd[j + 1:j + 2] == "(" or c == "(":
            k = j + 1 if c != "(" else j
            group = literal(k, c, depth + 1)
            if group is None:
                return None
            return group[0] + 1, as_text(group[1]) if joins else group[1]
        if c == "@" and (m := PS_HERESTRING.match(cmd, j)) and quoting.get(m.group(1), m.group(1)) not in unclosed:
            kind = quoting.get(m.group(1), m.group(1))
            close = herestring_end(m.end() - 1, kind)
            if close < 0:
                unclosed.add(kind)
                return None
            body = herestring_body(m.end(), close, kind, True)
            return None if body is None else (close + 3, body)
        if c not in ("'", '"'):
            return None
        pieces, k = [], j + 1
        while k < len(cmd):
            d = quoting.get(cmd[k], cmd[k])
            if d == c and quoting.get(cmd[k + 1:k + 2], cmd[k + 1:k + 2]) == c:
                pieces.append(c)  # a doubled quote is one quote
                k += 2
            elif d == c:
                return k + 1, "".join(pieces)
            elif c == '"' and d == "$":
                return None  # an expandable string: not literal
            elif c == '"' and d == "`" and k + 1 < len(cmd):
                char, k = escaped(k)
                pieces.append(char)
                k += 1
            else:
                pieces.append(cmd[k])
                k += 1
        return None
    # The token continues the one that held a command substitution, $(pwd)/x: the list
    # that token went to (empty when it was the target of an output redirection, which is
    # dropped), or None.
    glue = None

    # for each command word, whether it is a program (see ps_program) and one of NATIVES (see
    # end): each command word once, so that a long one costs linear time
    programs, natives = {}, {}

    def command_word():
        """The word that names the command being read: the first one not a {, or None."""
        for word in toks:
            if word != "{":
                return word
        return None

    def native():
        """Whether the command being read is a program of NATIVES (see NATIVES)."""
        word = command_word()
        if word not in natives:
            natives[word] = word is not None and (word.lower().endswith(".exe") or name(word) in NATIVES)
        return natives[word]

    def escaped(at):
        """The text the backtick at index at and what it escapes stand for, as the version
        read reads them, and the index of the last character of the escape."""
        c = cmd[at + 1]
        if seven and c == "u" and (m := PS_UNICODE.match(cmd, at + 1)) and int(m.group(1), 16) <= 0x10FFFF \
                and not 0xD800 <= int(m.group(1), 16) <= 0xDFFF:
            return ("\\U%08x" % int(m.group(1), 16)).encode("ascii").decode("unicode_escape"), m.end() - 1
        return ("\x1b" if seven and c == "e" else PS_ESCAPES.get(c, c)), at + 1

    def unescaped(start, stop):
        """The text from index start to stop with its backtick escapes read (see escaped)."""
        pieces, j = [], start
        while True:
            k = cmd.find("`", j, stop)
            if k < 0 or k + 1 >= stop:
                pieces.append(cmd[j:stop])
                return "".join(pieces)
            pieces.append(cmd[j:k])
            char, k = escaped(k)
            pieces.append(char)
            j = k + 1

    def assigned():
        """Whether the = at i is the operator of an assignment: every word of the command so
        far, and the word being read without the operator that ends it, may be its target.
        That word is then read without the operator."""
        nonlocal cur
        word = cur or ""
        for operator in ("??", "+", "-", "*", "/", "%"):
            if word.endswith(operator):
                word = word[:-len(operator)]
                break
        if not (targets and (toks or word) and (word in ("", ",") or word.startswith(("$", "[")))):
            return False
        cur = word or None
        return True

    def end():
        nonlocal cur, redir, glue, toks, ins, sep, targets, bracket
        bracket = 0
        if versioned and cur:
            cur = cur.partition("\x00")[0]  # a NUL ends the word a program is handed
            if not seven and '"' in cur:
                first = command_word() or cur
                if first not in programs:
                    programs[first] = ps_program(first)
                if programs[first]:
                    cur = cur.replace('"', "")
        if cur is not None and glue is not None:
            if glue:
                glue[-1] += cur
        elif cur is not None and redir != ">":
            if cur == "{" and toks and not redir:  # a block starts a new command: f() { ...; }
                toks, ins, sep, targets = [], [], ";", True
            if not (toks or ins):
                out.append((sep, toks, ins, len(stack)))
            (ins if redir else toks).append(cur)
            if not redir and cur != "{":
                targets = targets and (cur == "," or cur.startswith(("$", "[")))
        if cur is not None:
            cur, redir, glue = None, "", None

    def flush(following):
        nonlocal toks, ins, sep, redir, targets
        end()
        redir = ""
        if toks or ins:
            toks, ins, sep, targets = [], [], following, True
        elif following == "|":
            sep = following

    def enter(kind, mark):
        nonlocal toks, ins, sep, targets
        target = None  # where the token that holds this substitution goes: see glue
        if kind == "$(":
            target = glue if glue is not None else [] if redir == ">" else ins if redir else toks
        end()
        if toks or ins:  # substitution in the middle of a command, which resumes afterwards
            stack.append((mark, sep, toks, ins, target, len(out), targets))
            toks, ins, sep, targets = [], [], kind, True
        else:
            stack.append((mark, None, None, None, target, len(out), True))

    def leave():
        nonlocal toks, ins, sep, cur, glue, targets
        flush(";")
        if stack:
            _, outer_sep, outer_toks, outer_ins, target, first, outer_targets = stack.pop()
            if outer_toks is not None:
                sep, toks, ins, targets = outer_sep, outer_toks, outer_ins, outer_targets
            else:
                sep = ";"
            if target is not None:
                cur, glue = "", target
                if target and target[-1].endswith("$") and len(out) == first + 1 and not out[first][2] \
                        and [t.lower() for t in out[first][1]] in PWD_COMMANDS:
                    target[-1] += "PWD"  # $(pwd) and `pwd`: the working directory

    while i < len(cmd):
        c, two = cmd[i], cmd[i:i + 2]
        if quote:
            if quoting.get(c, c) == quote and versioned and quoting.get(cmd[i + 1:i + 2], cmd[i + 1:i + 2]) == quote:
                cur += quote  # a doubled quote is one quote
                i += 1
            elif quoting.get(c, c) == quote:
                quote = ""
                # the word ends with the string that began it, unless a comma and a word follow
                # it: 'a','b' and 'a',b are one word (to a program; measured)
                if begun and not (cmd[i + 1:i + 2] == "," and cmd[i + 2:i + 3] not in ("", " ", "\t", "\r", "\n")):
                    end()
                begun = False
            elif versioned and quote == '"' and c == "`" and i + 1 < len(cmd):
                text, i = escaped(i)
                cur += text
            elif shell == "bash" and quote == '"' and c == "\\" and cmd.startswith(("\n", "\r\n"), i + 1):
                i = cmd.index("\n", i)  # the line continues: the backslash and the line end go (measured: \r\n too)
            elif shell == "bash" and quote == '"' and c == "\\" and two[1:] in ('"', "\\", "$", "`"):
                cur += two[1]  # an escaped character: the backslash goes
                i += 1
            elif quote == '"' and len(two) == 2 and (c == "`" if ps else two in ('\\"', "\\\\")):
                cur += two  # escaped character inside double quotes: it does not close them
                i += 1
            elif tokenizer and quote == '"' and two == "$$":  # the variable $$: no ${ starts at its second $
                cur += two
                i += 1
            elif tokenizer and quote == '"' and two == "$(":  # a subexpression: its quotes are its own
                j = subexpression_end(i + 2)
                j = len(cmd) - 1 if j < 0 else j  # unclosed: PowerShell does not parse it
                cur += cmd[i:j + 1]
                i = j
            elif tokenizer and quote == '"' and two == "${" and (j := brace_end(i)) > 0:
                cur += cmd[i:j + 1]
                i = j
            else:
                cur += c
        elif quoting.get(c, c) in ("'", '"'):
            begun = versioned and cur is None
            quote, cur = quoting.get(c, c), cur or ""
        elif tokenizer and (two == "$$" or (two == "@$" and cur is None)):
            # the variable $$, and the splatted variable @$ at the start of a word: no ${ starts
            # at their $
            cur = (cur or "") + two
            i += 1
        elif tokenizer and two == "${" and (j := brace_end(i)) > 0:
            cur = (cur or "") + cmd[i:j + 1]
            i = j
        elif c == "@" and (m := (PS_HERESTRING if tokenizer else HERESTRING).match(cmd, i)) \
                and quoting.get(m.group(1), m.group(1)) not in unclosed:
            kind = quoting.get(m.group(1), m.group(1))
            if tokenizer:
                close = herestring_end(m.end() - 1, kind)
            else:
                close = cmd.find("\n" + kind + "@", m.end() - 1)
            if close < 0:
                unclosed.add(kind)
                cur = (cur or "") + c
            else:  # the body is one literal argument, with its escapes read in a @" here-string
                if versioned:
                    cur = (cur or "") + herestring_body(m.end(), close, kind)
                else:
                    cur = (cur or "") + cmd[m.end():close]
                i = close + 2
        elif c in ("`" if ps else "\\`") and cmd.startswith(("\n", "\r\n"), i + 1) \
                and not (c == "`" and stack and stack[-1][0] == "`"):
            # Line continuation: backtick, and backslash outside PowerShell. The backslash
            # joins the two lines, in the middle of a word too (git pu\<newline>sh).
            if c == "`":
                end()
            i = cmd.index("\n", i)
        elif versioned and c == "`" and i + 1 < len(cmd):
            text, i = escaped(i)
            cur = (cur or "") + text
        elif c == ("`" if ps else "\\") and i + 1 < len(cmd):  # escaped character: literal
            cur = (cur or "") + cmd[i + 1]
            i += 1
        elif ps and two == "<#":  # block comment
            i = cmd.find("#>", i + 2) + 2
            if i < 2:
                break
            continue
        elif c == "`":  # command substitution: same as $( ... )
            if stack and stack[-1][0] == "`":
                leave()
            else:
                cur = (cur or "") + "$"
                enter("$(", "`")
        elif versioned and c == "=" and not redir and glue is None and assigned():
            flush(";")  # the right side of an assignment: a command of its own
        elif versioned and bracket and c in " \t":
            cur += c  # inside the [ ] of a target: $a[$i + 1] is one word
        elif c in " \t\r":
            end()
        elif c == "#" and cur is None:
            i = cmd.find("\n", i)
            if i < 0:
                break
            continue
        elif two in ("&&", "||", "|&"):
            flush("|" if two == "|&" else ";")
            i += 1
        elif two == "&>":
            cur = (cur or "") + c
        elif c == "|":
            flush("|")
        elif versioned and c == "(" and not redir and glue is None \
                and (toks or cur not in (None, "$", "@") or called == i - len(cur or "")) \
                and (group := literal(i, "$" if (cur or "").endswith("$") else "@" if cur == "@" else "(")) is not None:
            # a literal group among the words of a command, or named by & or .: its values are
            # words of their own; glued to a word by $, x$('a'), its value is part of the word
            if cur and cur.endswith("$") and cur != "$":
                cur = cur[:-1] + as_text(group[1])
            else:
                words = [group[1]] if isinstance(group[1], str) else [as_text(v) for v in group[1]]
                cur = None if cur in ("$", "@") else cur
                end()
                if toks == ["."] and words:  # . ('git') runs git, as & ('git') does
                    toks[0] = words.pop(0)
                for word in words:
                    cur = word
                    end()
            i = group[0]
        elif c == "(":
            kind = "$(" if cur and cur.endswith("$") else "<(" if redir == "<" and cur is None else "("
            if kind == "<(":
                cur, redir = PROCSUB, ""
            enter(kind, "(")
        elif c == ")":
            leave()
        elif c in ";\n&":
            flush(";")
            if versioned and c == "&":
                called = blank(i + 1, False)
        elif c in "<>":
            if cur is not None and not (cur.isdigit() or cur == "&"):
                end()
            m = REDIRECTION.match(cmd, i)
            cur, redir = None, "<" if m.group() == "<" else ">"  # the next token is the target
            i = m.end()
            continue
        elif versioned and c == "," and toks and not targets and not redir and glue is None \
                and command_word() is not None and (not native() or not seven and (
                    cur is None or cmd[i + 1:i + 2] in ("", " ", "\t", "\r", "\n"))):
            # a comma list: PowerShell's own commands, and any command the guard does not know
            # for a program, get each element as a word (Remove-Item a,'.git'); 5.1 hands a
            # program the elements apart when a blank touches the comma (a, b), and pwsh 7 their
            # source text (measured)
            end()
        else:
            if versioned and c == "[" and targets and cur and cur.startswith(("$", "[")):
                bracket += 1
            elif versioned and c == "]" and bracket:
                bracket -= 1
            cur = (cur or "") + c
        i += 1
    flush(";")
    return out, too_deep


def ps_tokenized(text):
    """The commands of PowerShell text as PowerShell's tokenizer bounds its quotes and braced
    variables, or None when it holds neither a typographic quote nor a ${, where split reads
    it so already. Each typographic quote stands for the quote PowerShell reads it as, which
    opens, closes, doubles and is escaped as that quote does, in a here-string too, and a
    ${...} is one part of a word (see split). No quote is replaced: a typographic quote that
    opens or closes nothing stays in the text of its word. It is a reading of its own, made after every other
    (see run_later), for the text that split reads as before: on that one, cmd text and
    the denials earlier versions found depend."""
    if not PS_TOKENIZED.search(text):
        return None
    return split(text, True, tokenizer=True)


def faithful(text, ps, known):
    """The command lists of text as its shell reads it, each one that is not among known
    (which they join): Bash text (ps false) as bash reads it, PowerShell text as pwsh 7 and
    as Windows PowerShell 5.1 read it (see split, shell). Each is a reading of its own,
    made after every other (see run_later), never in place of one: the text that split
    reads as before stays read so, and cmd text, which split also reads in PowerShell
    syntax, is never read so. The powershell and pwsh command lines cmd hands on are read
    after these readings (see run_cmd_handed)."""
    out = []
    if not (FAITHFUL_PS if ps else FAITHFUL_BASH).search(text):
        return out  # read so already
    for shell in ("pwsh", "powershell") if ps else ("bash",):
        commands = split(drop_heredocs(text, ps), ps, shell=shell)
        if commands not in known:
            known.append(commands)
            out.append(commands)
    return out


def wrapper_named(token):
    """The token in lower case, without its folder and its .exe when that makes it a
    wrapper (/usr/bin/sudo, sudo.exe)."""
    word = token.lower()
    if word not in WRAPPERS and word.endswith(WRAPPER_ENDS) and (
            "/" in word or "\\" in word or word.endswith(".exe")):
        return name(word)
    return word


def readings(toks):
    """Where the command may start among the tokens: one index for each way of reading
    the leading VAR=value assignments and the wrappers such as sudo, with their options and
    the values of those options: [(index, outside, own)]. An index past the end stands for
    no command; outside is true when one of the wrappers is a program (not in OWN_WORDS);
    own is true when one of them is builtin.

    The first one takes as a value the next token of every option that WRAPPER_VALUES or
    WRAPPER_LONG lists, and what follows "--" as the command. The others are what is left
    when one of those options does not take the next token (the tool does not have it, an
    abbreviation is ambiguous and is refused, the command line is malformed), and when a
    word that starts with "-" after "--" is still an option. The guard cannot tell which
    one the tool at hand follows, and rules are applied to all: a reading may only ever
    add a denial. Each state is visited once: linear in the number of tokens."""
    if not (toks and (wrapper_named(toks[0]) in WRAPPERS or ASSIGN.match(toks[0]))):
        return [(0, False, False)]  # the usual case: the command is the first token, or there is none
    starts, seen, todo, n = [], set(), [("", 0, False, False)], len(toks)
    while todo:
        state = todo.pop()  # the last one added: the first reading is followed to its end first
        if state in seen:
            continue
        seen.add(state)
        wrapper, i, outside, own = state
        if not wrapper:  # a command is expected at i
            word = wrapper_named(toks[i]) if i < n else ""
            if i < n and ASSIGN.match(toks[i]):
                todo.append(("", i + 1, outside, own))
            elif word in WRAPPERS:
                todo.append((word, i + 1, outside or word not in OWN_WORDS, own or word == "builtin"))
            else:
                starts.append((min(i, n), outside, own))
        elif i < n and toks[i].startswith("-"):  # an option of the wrapper
            option = toks[i]
            if option == "--":  # end of the options: the command follows
                if toks[i + 1:i + 2] and toks[i + 1].startswith("-"):
                    todo.append((wrapper, i + 1, outside, own))
                todo.append(("", i + 1 + WRAPPER_ARGS.get(wrapper, 0), outside, own))
                continue
            if option.startswith("--"):  # --signal=KILL is no prefix of --signal
                value = any(o.startswith(option) for o in WRAPPER_LONG.get(wrapper, ()))
            else:  # the first letter that takes a value: -k5 and -vk5 hold it, -k 5 and -vk 5 do not
                takes = WRAPPER_VALUES.get(wrapper, "")
                value = next((k for k in range(1, len(option)) if option[k] in takes), -1) == len(option) - 1
            if value:
                todo.append((wrapper, i + 1, outside, own))
            todo.append((wrapper, i + 1 + value, outside, own))
        else:
            todo.append(("", i + WRAPPER_ARGS.get(wrapper, 0), outside, own))
    return starts


def name(token):
    """Command word: base name, lower case, no .exe, python3.12 -> python."""
    word = token.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].lower()
    word = word[:-4] if word.endswith(".exe") else word
    return "python" if PYTHON_NAME.fullmatch(word) else word


def ps_program(word):
    """Whether Windows PowerShell 5.1 runs the command word as a program: it is none of
    PowerShell's own commands that PS_ALIASES and PS_VERBS name, nor a script."""
    word = word.lower()
    if word in PS_ALIASES or re.fullmatch(r"[a-z]:", word) or word.endswith(".ps1"):
        return False
    if "/" in word or "\\" in word:
        return True
    verb = PS_VERB_NOUN.match(word)
    return not (verb and verb.group(1) in PS_VERBS)


def norm(path):
    """Comparable path: forward slashes, lower case, /c/x as c:/x, no dot segments."""
    p = re.sub(r"^/+", "/", path.replace("\\", "/").lower())
    p = re.sub(r"^/([a-z])(?=/|$)", r"\1:", p)
    return posixpath.normpath(p) if p else p


def resolve(base, path):
    """Directory reached from base through path, None when it cannot be known, or UNSURE
    when base is and the path is not absolute, when the path is drive-relative (C:x, or
    C: alone, which Git Bash takes to the root of the drive and Windows to its current
    directory), or when the two are longer than MAX_DIRECTORY."""
    path = os.path.expanduser(path)
    if os.name == "nt":
        path = re.sub(r"^/([A-Za-z])(?=/|$)", r"\1:/", path)  # Git Bash drive form
    if re.search(r"[$%`*]", path):
        return None
    if re.match(r"[A-Za-z]:(?![/\\])", path):
        return UNSURE  # cd C:x, cd C:: see DRIVE_RELATIVE
    if base is None and not os.path.isabs(path):
        return None
    if (norm(path) + "/").startswith("/tmp/"):
        return path  # Git Bash temp directory: no Windows path to map it to
    if base == UNSURE:
        if not os.path.isabs(path):
            return UNSURE
        base = None
    if len(base or "") + len(path) > MAX_DIRECTORY:
        return UNSURE  # see MAX_DIRECTORY
    return os.path.normpath(os.path.join(base or "", path))


def secret(path):
    path = path.strip("\"'").replace("\\", "/").lower()
    named = path.rsplit("/", 1)[-1]
    if secret_name(path, named):
        return True
    # Other names Windows opens the same file by: a drive-relative path (c:.env), a stream
    # of the file (.env::$DATA) and trailing dots and spaces (".env ", "credentials.").
    alias = re.sub(r"^[a-z]:", "", named).split(":", 1)[0].rstrip(" .")
    return alias != named and secret_name(path[:len(path) - len(named)] + alias, alias)


def secret_name(path, base):
    """True for a secret file: its path (lower case, forward slashes) and its last part."""
    if base == ".env" or base.startswith(".env."):
        return not base.endswith((".example", ".sample", ".template", ".d.ts"))
    if base in SECRET_NAMES or base.endswith(SECRET_EXTS):
        return True
    whole = "/" + posixpath.normpath(path or ".")
    return whole.endswith(SECRET_PATHS) or (base in GCLOUD_STORES and "/gcloud/" in whole)


def git_options(sub, rest):
    """Split git arguments into (short flag letters, long option names, positionals, raw longs)."""
    short, longs, pos, values, i = set(), [], [], VALUE_SHORT.get(sub, ""), 0
    glued = GLUED_SHORT.get(sub, "")
    while i < len(rest):
        a = rest[i]
        i += 1
        if a == "--":
            pos += rest[i:]
            break
        if a.startswith("--"):
            longs.append(a)
            i += 1 if a in VALUE_LONG and (sub, a) != ("merge", "--squash") else 0
        elif a.startswith("-") and len(a) > 1:
            for k, ch in enumerate(a[1:]):
                if ch in values:  # the rest of the cluster, or the next token, is its value
                    i += 1 if k == len(a) - 2 else 0
                    break
                short.add(ch)
                if ch in glued:  # the rest of the cluster is its value
                    break
        else:
            pos.append(a)
    return short, {o.split("=")[0] for o in longs}, pos, longs


def flagged(rest, letter, values):
    """True when a short option cluster of rest, before any "--", holds the letter as an
    option and not inside the value of one of the letters in values (checkout -bf: the
    new branch is called f)."""
    for a in rest:
        if a == "--":
            break
        if a.startswith("-") and not a.startswith("--"):
            for ch in a[1:]:
                if ch == letter:
                    return True
                if ch in values:
                    break
    return False


def check_git(args):
    i, hooks_override = 0, False
    while i < len(args) and args[i].startswith("-"):  # global options before the subcommand
        hooks_override |= args[i] == "-c" and args[i + 1:i + 2] != [] and \
            args[i + 1].lower().startswith("core.hookspath")
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    sub, rest = (args[i], args[i + 1:]) if i < len(args) else ("", [])
    short, longs, pos, raw = git_options(sub, rest)
    low = [p.lower() for p in pos]

    if sub == "stash" and low[:1] == ["clear"]:
        deny("2 (git stash clear drops every stash)", "Drop one stash by name with "
             "`git stash drop stash@{n}` (it needs the person's confirmation), or ask the user to run it.")
    if sub == "clean" and ("f" in short or "--force" in longs) and short & {"x", "X"} \
            and not ("n" in short or "--dry-run" in longs):
        deny("2 (git clean -f with -x/-X deletes ignored files)", "Preview with `git clean -n`, or use "
             "`git clean -fd` without -x (it needs the person's confirmation), or ask the user to run it.")
    unstage_only = (longs | short) & {"--staged", "S"} and not (longs | short) & {"--worktree", "W"}
    discards = (sub == "reset" and "--hard" in longs) \
        or (sub == "checkout" and WHOLE_TREE & set(pos)) \
        or (sub == "restore" and WHOLE_TREE & set(pos) and not unstage_only) \
        or (sub == "checkout" and ("--force" in longs or flagged(rest, "f", "bB"))) \
        or (sub == "switch" and (longs & {"--force", "--discard-changes"} or flagged(rest, "f", "cC"))) \
        or (sub == "clean" and ("f" in short or "--force" in longs)
            and not ("n" in short or "--dry-run" in longs))  # with -x or -X: denied above
    if discards or (sub == "stash" and low[:1] == ["drop"]):
        # Whether there is anything to lose is not known (the repository is never
        # inspected), so the person decides: see confirm. The analysis goes on.
        CALL.setdefault("ask", "stash drop" if sub == "stash" else sub)
    if sub == "push":
        refs = [r.split(":")[-1] for r in pos[1:]] + \
               [o.split("=", 1)[1].split(":")[0] for o in raw if o.startswith("--force-with-lease=")]
        if "--force" in longs or "f" in short or any(r.startswith("+") for r in pos[1:]):
            deny("3 (git push --force rewrites the remote)", "Push new commits on top of the remote "
                 "branch instead, or ask the user: a forced push overwrites history that is already "
                 "published.")
        if longs & {"--force-with-lease", "--force-if-includes"} and \
                any(r.replace("refs/heads/", "") in ("main", "master") for r in refs):
            deny("3 (forced push to main/master)", "Push a feature branch and open a pull "
                 "request, or ask the user to run it.")
    if (sub in ("commit", "push", "merge") and "--no-verify" in longs) or \
            (sub == "commit" and "n" in short):
        deny(f"4 (git {sub} must not skip hooks)", "Run it without --no-verify/-n and fix "
             "what the hook reports, or ask the user.")
    if "core.hookspath" in low:
        k = low.index("core.hookspath")
        hooks_override |= sub == "config" and (
            k + 1 < len(low) or "unset" in low[:k] or bool(longs & {"--unset", "--unset-all"}))
    if hooks_override:
        deny("4 (core.hooksPath must not be changed)", "Leave the git hooks in place and fix "
             "what they report, or ask the user.")


def ask_forge(act):
    """Record the merge or approval found (rule 9): the person is asked once the analysis
    is over (see confirm). The first one found is the one named. The analysis goes on."""
    CALL.setdefault("forge", act)


def forge_paths(args):
    """The subcommands a gh or glab command line may run, as a set of (first, second)
    positional words in lower case: ("api", "") for an api command, ("pr", word) or
    ("mr", word) for a command of those groups. Both tools find the subcommand as cobra
    does: options are dropped wherever they stand, and an option written without "=" as
    one word (--name) or as one letter (-x) takes the next word as its value unless the
    tool knows it as a switch; an empty word and "-" are neither an option nor a
    subcommand, and are passed over (gh '' pr merge, gh pr - merge). The guard does not
    know every option of every version, so it reads each such option both ways, and a
    path any reading gives is returned. A word that holds an expansion of EXPANDED may be
    options ("$(echo -XPUT)"): it is read both ways as well. The
    value of -R and --repo is always skipped (gh -R o/r pr merge, gh pr -R o/r merge),
    and every word after "--" is positional. Linear: at each word at most three states
    (no word yet, after "pr", after "mr") are carried."""
    paths, pending = set(), [set() for _ in range(len(args) + 2)]
    pending[0].add("")
    for i in range(len(args)):
        for first in pending[i]:
            a = args[i]
            if a == "--":
                rest = [w.lower() for w in args[i + 1:i + 3]]
                if first:
                    paths.add((first, rest[0] if rest else ""))
                elif rest[:1] == ["api"]:
                    paths.add(("api", ""))
                elif rest[:1] in (["pr"], ["mr"]):
                    paths.add((rest[0], rest[1] if len(rest) > 1 else ""))
            elif a in ("", "-"):
                pending[i + 1].add(first)
            elif a in ("-R", "--repo"):
                pending[i + 2].add(first)
            elif a.startswith("-"):
                pending[i + 1].add(first)
                if "=" not in a and (a.startswith("--") or len(a) == 2):
                    pending[i + 2].add(first)  # the reading in which it takes the next word
            elif EXPANDED.search(a):  # options the shell may give, as a switch or taking the next word
                pending[i + 1].add(first)
                pending[i + 2].add(first)
            elif first:
                paths.add((first, a.lower()))
            elif a.lower() == "api":
                paths.add(("api", ""))
            elif a.lower() in ("pr", "mr"):
                pending[i + 1].add(a.lower())
    return paths


def flag_on(value):
    """Whether a boolean option given a value (--approve=false, -a=0) is on."""
    return value.lower() not in FALSE_VALUES


def review_approves(args):
    """Whether gh pr review is given --approve (or -a), before any "--": --approve=v and
    -a=v approve unless v is false; in a cluster of short options -b, -F and -R take the
    rest of the cluster or the next word as their value (-ba is a body "a"), and --body,
    --body-file and --repo the next word when it is not glued with "="."""
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            break
        if a.startswith("--"):
            option, eq, value = a.partition("=")
            option = option.lower()
            if option == "--approve" and (not eq or flag_on(value)):
                return True
            if option in ("--body", "--body-file", "--repo") and not eq:
                i += 1
        elif a.startswith("-"):
            for k in range(1, len(a)):
                ch = a[k]
                if ch == "a":
                    if a[k + 1:k + 2] != "=" or flag_on(a[k + 2:]):
                        return True
                    break  # -a=false: the rest of the cluster is its value
                if ch in "bFR":
                    i += 1 if k == len(a) - 1 else 0
                    break
    return False


def auto_merge(args):
    """Whether glab mr create is given --auto-merge, not set to false, before any "--". A
    "--" right after an option written without "=" may be its value (glab mr create -t --
    --auto-merge has the title "--"): the guard does not know which options of glab take a
    value, so such a "--" does not end the options."""
    for k, a in enumerate(args):
        before = args[k - 1] if k else ""
        if a == "--" and not (before.startswith("-") and before != "--" and "=" not in before):
            break
        option, eq, value = a.partition("=")
        if option.lower() == "--auto-merge" and (not eq or flag_on(value)):
            return True
    return False


def check_forge(word, args, held=False):
    """Rule 9 for gh and glab: merging or approving a pull request or a merge request, or
    turning on its auto-merge, through the tool's own command or through its api command.
    The subcommands are the ones the readings of forge_paths give; the options of the act are
    read from the whole line, as cobra parses every option against the subcommand found,
    wherever it is written (gh -X PUT api ..., gh pr -a=true review 1). held: the command
    holds a substitution or an expression, which makes the query of a GraphQL call
    unreadable (see api_fields)."""
    for first, second in sorted(forge_paths(args)):  # sorted: the act named does not depend on hashing
        if first == "api":
            check_api(word, args, held)
        elif word == "gh" and first == "pr":
            if second == "merge":  # any option, --disable-auto included
                ask_forge(GH_MERGE)
            elif second == "review" and review_approves(args):
                ask_forge(GH_APPROVE)
        elif word == "glab" and first == "mr":
            if second in ("merge", "accept"):
                ask_forge(GLAB_MERGE)
            elif second == "approve":
                ask_forge(GLAB_APPROVE)
            elif second == "create" and auto_merge(args):
                ask_forge(GLAB_AUTO_MERGE)


def api_fields(word, rest, held=False):
    """What the options of gh api or glab api say about the query of a GraphQL call: (the
    fields given, the fields given with -F or --field, whether a body is read from --input,
    hidden). hidden is true when a word before any "--" that is not an option or the value
    of one holds an expansion (of EXPANDED, or one word_parts finds), or when held: the
    command holds a substitution or a PowerShell expression whose words the guard does not
    see (gh api graphql ('-Fquery=@q.graphql')); either may give the tool any option, a
    query from a file among them. An option the guard does not know is read as a switch, so
    that the word it may take stays among the others."""
    fields, filled, has_input, hidden = [], [], False, held
    takes, i = API_SHORT.get(word, ""), 0
    while i < len(rest):
        a = rest[i]
        i += 1
        if a == "--":
            break
        if a.startswith("--"):
            option, eq, value = a.partition("=")
            if option not in API_LONG:
                continue
            if not eq:
                value = rest[i] if i < len(rest) else ""
                i += 1
        elif a.startswith("-") and len(a) > 1:
            option = ""
            for k in range(1, len(a)):
                if a[k] in takes:  # the rest of the cluster (after an "=") or the next word is its value
                    option, value = "-" + a[k], a[k + 1:]
                    if value:
                        value = value[1:] if value.startswith("=") else value
                    else:
                        value = rest[i] if i < len(rest) else ""
                        i += 1
                    break
            if not option:
                continue
        else:
            hidden = hidden or bool(EXPANDED.search(a)) or expands(a)
            continue
        if option in FIELDS:
            fields.append(value)
            if option in FILLED:
                filled.append(value)
        elif option == "--input":
            has_input = True
    return fields, filled, has_input, hidden


def check_api(word, rest, held=False):
    """Rule 9 for gh api and glab api. Every word that is not an option, values included,
    may be the endpoint. A REST endpoint of an act (see endpoint_kind) is asked whatever the
    method, the fields and the event: a call that only reads it is asked in vain. The
    GraphQL endpoint is asked when the command, or a query as the guard reads it, names a
    mutation that merges or approves, or when its query cannot be read (from a file, from
    --input, not written as a GraphQL document, filled by gh, or when an option may come from
    an expansion: see api_fields)."""
    kinds = {endpoint_kind(a) for a in rest if not a.startswith("-")}
    if "act" in kinds:
        ask_forge(API_ACT)
    if "graphql" in kinds:
        fields, filled, has_input, hidden = api_fields(word, rest, held)
        queries = [f.partition("=")[2] for f in fields if f.partition("=")[0].lower() == "query"]
        opaque = hidden or has_input or not queries or any(f.partition("=")[2].startswith("@") for f in fields) or any(
            not GQL_DOCUMENT.match(q) or GQL_OPAQUE.search(q) for q in queries) or any(
            f.partition("=")[0].lower() == "query" and PLACEHOLDER.search(f.partition("=")[2]) for f in filled)
        if opaque or mutations() or any(names_mutation(q) for q in queries):
            ask_forge(GRAPHQL_ACT)


def endpoint_kind(token):
    """What the word names: "act" for an endpoint of an act, as written (ENDPOINTS) or once
    its expansions are replaced (act_path); "graphql" for the GraphQL endpoint; "" for none.
    Worked out once for each word in a call."""
    memo = CALL.setdefault("endpoints", {})
    kind = memo.get(token)
    if kind is None:
        kind = next((k for k, pattern in ENDPOINTS if pattern.search(token)), "")
        if kind != "act" and WILD_CHARS.search(token) and act_path(token):
            kind = "act"
        memo[token] = kind
    return kind


def word_parts(word):
    """The parts of a word as a shell, cmd, PowerShell, gh or a glob may still change it, in
    order: ("w", i, j) for word[i:j] that stands for any text, ("s", i, j) for one that stands
    for one segment of a path, ("g", i, j) for a pattern that stands for its own text or any
    other, ("c", i, i + 1) for a character that stays as it is. One segment: the owner and
    the name of the repository gh fills ({owner}, {repo}, :owner, :repo), which hold no "/";
    {branch} and :branch may hold one. Any text: an expansion, $name (and $scope:name),
    ${...}, $(...), a special parameter ($@, $1...), a bare $ (what a substitution leaves in
    the word, see split), `...`, a cmd variable %...% or !...!, {branch} and :branch, a brace
    expansion ({a,b}, {1..3}), a tilde at the start of the word (~, ~-, ~user) and @name at the start
    (PowerShell's splatting). A pattern: *, ?, [...]. Linear in the word: each search for the
    next character of a kind starts where the last one of that kind ended."""
    i, n, ahead = 0, len(word), {}

    def following(text, at):
        k = ahead.get(text, -2)
        if k == -2 or (k != -1 and k < at):
            k = word.find(text, at)
            ahead[text] = k
        return k

    while i < n:
        c, j, kind = word[i], i + 1, "w"
        if c == "$":
            after = word[i + 1:i + 2]
            if after in ("(", "{"):
                close, depth, j = ")" if after == "(" else "}", 0, i + 1
                while j < n:
                    depth += 1 if word[j] == after else -1 if word[j] == close else 0
                    j += 1
                    if not depth:
                        break
            elif after and after in NAME_START:
                j = i + 2
                while j < n and word[j] in NAME_CHARS:
                    j += 1
                if word[j:j + 1] == ":" and word[j + 1:j + 2] and word[j + 1] in NAME_START:  # $env:NAME
                    j += 2
                    while j < n and word[j] in NAME_CHARS:
                        j += 1
            elif after and after in "@*#?!$-^0123456789":
                j = i + 2
        elif c == "`":
            k = following("`", i + 1)
            j = n if k < 0 else k + 1
        elif c in "%!":
            k = following(c, i + 1)
            if k > i + 1:
                j = k + 1
            else:
                kind = "c"
        elif c == "{":
            k = following("}", i + 1)
            # the text inside, when it is short enough to be a placeholder: a longer one is
            # not copied, so that many { before one } stay linear
            inside = word[i + 1:k] if 0 < k <= i + 7 else ""
            if k > 0 and (inside in PLACEHOLDER_NAMES or 0 <= following(",", i + 1) < k
                          or 0 <= following("..", i + 1) < k):
                j, kind = k + 1, "s" if inside in ("owner", "repo") else "w"
            else:
                kind = "c"
        elif c == ":" and any(word.startswith(p, i + 1) and placeholder_ends(word, i + 1 + len(p))
                              for p in PLACEHOLDER_NAMES):
            j = i + 1 + next(len(p) for p in PLACEHOLDER_NAMES if word.startswith(p, i + 1))
            kind = "w" if word.startswith("branch", i + 1) else "s"
        elif c in "*?":
            kind = "g"
        elif c == "[":
            k = following("]", i + 1)
            if k > 0:
                j, kind = k + 1, "g"
            else:
                kind = "c"
        elif c == "~" and not i:
            k = following("/", 1)
            j = n if k < 0 else k
        elif c == "@" and not i and word[1:2] and word[1] in NAME_START:
            j = 2
            while j < n and word[j] in NAME_CHARS:
                j += 1
        else:
            kind = "c"
        yield kind, i, j
        i = j


def placeholder_ends(word, k):
    """Whether a placeholder :owner, :repo or :branch that ends before word[k] is one gh
    fills: at the end of the word or before a character that is not a letter, a digit or "_"."""
    return k >= len(word) or word[k] not in NAME_CHARS


def expands(word):
    """Whether word_parts finds an expansion, a placeholder or a pattern in the word."""
    return bool(WILD_CHARS.search(word)) and any(kind != "c" for kind, _, _ in word_parts(word))


def act_key(ch):
    """What act_mask looks at in a character: " " for a blank, the character in lower case
    when it is ASCII, and "\\x01" for any other character."""
    if not ch.strip():
        return " "
    return ch.lower() if ch.isascii() else "\x01"


def act_mask(key):
    """The positions of ACT_TAKES that take a character, as act_key gives it: a word of the
    path takes its own letter, "/" a slash, a segment any character but a blank, "/", "?"
    and "#", a number one of NUMBER_CHARS. Worked out once for each key."""
    mask = ACT_MASKS.get(key)
    if mask is None:
        mask = 0
        for p, takes in enumerate(ACT_TAKES):
            if takes == key or (takes == "seg" and key not in "/?# ") or (takes == "num" and key in NUMBER_CHARS):
                mask |= 1 << p
        ACT_MASKS[key] = mask
    return mask


def act_char(state, ch):
    """The state of act_path after one character that stays as it is, or None when the word
    names an act: a "?" or a "#" after a whole path of ACT_PATHS starts its query. The state
    is (positions reached with no character of a word of the path written as text, positions
    reached with one, a path just ended, a path ended and a "/" after it, whether a path may
    start here: at the start of the word, after a "/" or after an expansion)."""
    some, named, ended, slash, start = state
    key = act_key(ch)
    if (ended or slash) and key in "?#":
        return None
    mask = act_mask(key)
    some = (((some << 1) & ~ACT_FIRST) | (some & ACT_LOOP)) & mask
    named = (((named << 1) & ~ACT_FIRST) | (named & ACT_LOOP)) & mask
    if start:
        named |= ACT_FIRST & mask  # the first character of a path is a letter of its first word
    named |= some & ACT_WORD
    return some & ~ACT_WORD, named, bool(named & ACT_LAST), ended and key == "/", key == "/"


def act_any(state):
    """The state of act_path after an expansion, which may stand for any text without "?" or
    "#": every position of every path (what came before is then a prefix that ends in "/"),
    and each position reached with a character of a word of the path, and all those after it
    in its path; a path ended so. (A "/" after an ended path only matters before a "?" or a
    "#", which an ended path takes as well: see act_char.)"""
    some, named, ended, slash, start = state
    for j in range(6):
        named |= (named << (1 << j)) & ACT_FAR[j]
    return ACT_ALL, named, ended or bool(named & ACT_LAST), slash, True


def act_segment(state):
    """The state of act_path after a placeholder that stands for one segment of a path, any
    text without "/", "?" or "#": each position reached, and those after it in its path up to
    the next "/"; a path may start in it when one may start before it."""
    some, named, ended, slash, start = state
    if start:
        some |= ACT_FIRST
    step = ACT_ALL & ~ACT_FIRST & ~ACT_SLASH  # where one more character of the segment may lead
    while (some << 1) & step & ~some or (named << 1) & step & ~named:  # at most the longest word of a path
        some |= (some << 1) & step
        named |= (named << 1) & step
    return some & ~named, named, ended or bool(named & ACT_LAST), slash, start


def act_path(word):
    """Whether some text in place of the expansions and patterns of a word (see word_parts)
    makes it name an endpoint of ACT_PATHS: at its start or after a "/", followed by nothing,
    a "/", or a query or a fragment ("?", "#"). An expansion may stand for any text without
    "?" or "#", slashes included. At least one character of a word of the path (repos,
    pulls, merge...) must be written as text, so that a word that is only an expansion
    ($URL), or whose path is only one (https://api.github.com/$P), names no act; and a number
    written as text is one of NUMBER_CHARS. Linear in the word: one step of a few operations
    on the bits of ACT_TAKES for each part."""
    state = (0, 0, False, False, True)
    for kind, i, j in word_parts(word):
        if kind in ("w", "s"):
            state = act_any(state) if kind == "w" else act_segment(state)
            continue
        before = state
        for ch in word[i:j]:
            state = act_char(state, ch)
            if state is None:
                return True
        if kind == "g":  # its own text, or any text
            other = act_any(before)
            state = (state[0] | other[0], state[1] | other[1], state[2] or other[2], state[3] or other[3], True)
    return state[2] or state[3]


def unbroken(text):
    """text as written and text without its line continuations, a backslash and a newline,
    which bash drops inside double quotes as outside them (merge\\ + newline + PullRequest).
    A mutation is searched for in both: dropping them can glue a word character onto a name
    that a newline starts (#x\\ + newline + mergePullRequest in PowerShell, which has no
    line continuation of that form), so that the name is no longer a whole word."""
    return text, text.replace("\\\n", "")


def mutations():
    """Whether the text of the command names a GraphQL mutation of MUTATIONS, also once the
    characters that quote or escape in a shell, cmd or PowerShell are dropped from it
    (merge"Pull"Request); each as written and without its line continuations (see
    unbroken). Worked out once in a call."""
    found = CALL.get("mutations")
    if found is None:
        found = any(MUTATIONS.search(t) or MUTATIONS.search(re.sub(r"[\^`\\'\"]", "", t))
                    for t in unbroken(str(CALL.get("subject") or "")))
        CALL["mutations"] = found
    return found


def names_mutation(word):
    """Whether a word, as the guard reads it, names a mutation of MUTATIONS, as it is and
    without its line continuations (see unbroken): a name the text of the command splits,
    as a line continuation outside quotes does, is whole in the word (merge"\\ + newline +
    "PullRequest), and so is one that typographic quotes PowerShell drops split
    (merge\u2018\u2019PullRequest). Worked out once for each word in a call."""
    memo = CALL.setdefault("mutation_words", {})
    found = memo.get(word)
    if found is None:
        found = any(MUTATIONS.search(t) for t in unbroken(word))
        memo[word] = found
    return found


def check_endpoint(args):
    """Rule 9 for a downloader (curl, wget, Invoke-WebRequest...): a word that names an
    endpoint that merges or approves is asked, whatever the method (the guard does not
    work out the method of each tool); the GraphQL endpoint only when the command, or one
    of its words as the guard reads them, names a mutation that merges or approves. Whether
    a mutation is named is worked out once, the first time a word names the GraphQL
    endpoint, so that the call stays linear in its words (curl graphql graphql ...)."""
    named = None
    for a in args:
        kind = endpoint_kind(a)
        if kind == "graphql" and named is None:
            named = mutations() or any(names_mutation(w) for w in args)
        if kind == "act" or (kind == "graphql" and named):
            ask_forge(API_ACT if kind != "graphql" else GRAPHQL_ACT)


def braced(m, cwd):
    """What bad_target reads for a ${...} expansion of HOME, USERPROFILE or PWD: the
    directory itself or a path above it, unless the expansion is one of the two forms of
    ${PWD...} that give neither when PWD is set."""
    variable, rest = "$" + (m.group(1) or "") + m.group(2), m.group(3)
    if not rest or BRACED_SAME.match(rest):
        return variable  # ${PWD}, ${PWD:?}, ${HOME:-x}: the directory itself
    if m.group(1) is None and m.group(2) == "PWD":  # as bash spells it: ${pwd} is another variable there
        word = BRACED_WORD.fullmatch(rest)
        if word:
            return word.group(1)  # ${PWD:+build} is "build", and is judged as that path
        project = norm(cwd)
        base = project.rsplit("/", 1)[1] if "/" in project else ""
        if rest == BRACED_NAME and base and not re.search(r"[$%`]", base):
            return base  # ${PWD##*/}: the name of the project directory, a relative path
    # Anything else (${PWD%/*}, ${PWD:0:1}, ${PWD#x}, ${PWD/a/b}, ${PWD,,}, ${PWD@Q},
    # ${PWD+}, ${HOME:+x}) may be the directory, a part of its path or a directory above
    # it. It is read as a path above it, and so is what is written after it.
    return variable + ("/.." if m.end() == len(m.string) or m.string.startswith("/", m.end()) else "/../")


def removes(path, place):
    """True when deleting path takes place with it: path is place, everything in place
    (place/*) or a directory that holds place. Both are normalised and absolute."""
    path = path[:-2] if path.endswith("/*") else path
    return path == place or place.startswith(path.rstrip("/") + "/")


def places(cwd):
    """What rule 5 compares a target with, normalised: the home directory under each name
    the environment gives it, the project, and the temp directories."""
    homes = {norm(h) for h in (os.path.expanduser("~"), os.environ.get("HOME"), os.environ.get("USERPROFILE")) if h}
    project = norm(cwd)
    # A temp variable that names a root, the home, the project or a directory that holds
    # one of them would make any path there a temp path: it is not believed.
    temp = [d for d in (norm(os.environ[k]) for k in ("TEMP", "TMP", "TMPDIR") if os.environ.get(k))
            if re.match(r"([a-z]:)?/.", d) and not any(removes(d, place) for place in homes | {project})]
    return homes, project, temp + ["/tmp"]


def bad_target(raw, base, cwd, known=None):
    """Why a recursive forced deletion of this target is refused, or "" when it is fine.
    known: places(cwd), when the caller already has it. A drive-relative target (C:x) that
    no other reason refuses is refused as such: see DRIVE_RELATIVE."""
    why = judged_target(raw, base, cwd, known)
    t = raw.strip("\"'")
    return why or (DRIVE_RELATIVE if re.match(r"[A-Za-z]:(?![/\\])", t) and len(t) > 2 else "")


def judged_target(raw, base, cwd, known):
    """bad_target, except for the drive-relative paths."""
    t = raw.strip("\"'").replace("\\", "/")
    if not t:
        return ""
    if "$" in t or "`" in t:  # "$(pwd)" and ${HOME:?} as $PWD and $HOME
        t = BRACED.sub(lambda m: braced(m, cwd), PWD_SUBSTITUTION.sub("$PWD", t))
    stem = (t.rstrip("/") or "/").lower()
    if stem in HOME_FORMS:
        return "the home directory"
    for form in CWD_FORMS:  # the directory the command runs in: $PWD/x is ./x
        if stem == form or stem.startswith(form + "/"):
            t = "." + t[len(form):]
    below_home = next((form for form in HOME_FORMS if stem.startswith(form + "/")), "")
    n = norm(os.path.expanduser("~") + t[len(below_home):] if below_home else t)
    if n == "/" or re.fullmatch(r"[a-z]:", n):
        return "a filesystem or drive root"
    if n in (".", "..", "*") or n.startswith("../"):
        return "the working directory itself or a path above it"
    if n == ".git" or n.endswith("/.git"):
        return "a .git directory"
    if re.search(r"[$%`]", n):
        return ""  # any other variable or substitution cannot be resolved: allowed
    homes, project, temp = known or places(cwd)
    relative = not re.match(r"([a-z]:)?/", n)
    if relative and base == UNSURE:
        return UNSURE_TARGET
    if relative:
        # After a cd the guard could not follow (base is None) the directory is unknown:
        # the target is compared with the home and the project as if the cd had failed.
        n = norm((cwd if base is None else base) + "/" + n)
    # The home and the project are refused in every directory and under any spelling:
    # themselves, everything in them, and the directories that hold them.
    for home in homes:
        if removes(n, home):
            return "the home directory" if n in (home, home + "/*") else "a path above the home directory"
    if removes(n, project):
        return "the working directory itself or a path above it"
    if relative and (base is None or norm(base) == project):
        return ""  # relative path inside the project, or in a directory the guard does not know
    if "/appdata/local/temp/" in n or any(n.startswith(d + "/") for d in temp + [project]):
        return ""
    return "an absolute path outside the working directory and the temp directories"


def check_remove(word, args, base, cwd, ps=False):
    if ps and any(re.fullmatch(r"@[\w:?]+", a) for a in args):
        # Remove-Item @p: the parameters, the targets among them, are in a variable the
        # guard does not read. The analysis of the rest goes on: a denial still wins.
        CALL["unanalysed"] = SPLATTED
    # cmd.exe: /s /q /s/q, and //s //q as Git Bash writes them (it hands cmd /s /q)
    switches = [a.lower().replace("//", "/") for a in args if re.fullmatch(r"(//?[sSqQ])+", a)]
    if word in ("rmdir", "rd") and any("/s" in s for s in switches):
        targets = [a for a in args if not re.fullmatch(r"(//?[sSqQ])+", a)]
    else:
        recursive, force, targets, skip = False, False, [], False
        for j, a in enumerate(args):
            if a == "--":
                targets += args[j + 1:]
                break
            if skip or not a.startswith("-"):
                targets += [] if skip else [a]
                skip = False
                continue
            opt, _, value = a.lower().partition(":")  # PowerShell -Recurse:$true
            if value == "$false":
                continue
            unix = re.fullmatch(r"-[rRfivdI]+", a)  # rm short flags; else PowerShell prefixes
            recursive |= bool(unix and "r" in opt) or opt == "--recursive" \
                or (len(opt) > 1 and "-recurse".startswith(opt))
            force |= bool(unix and "f" in a) or opt == "--force" \
                or (len(opt) > 2 and "-force".startswith(opt))
            skip = not unix and not value and len(opt) > 2 and any(p.startswith(opt) for p in PS_VALUES)
        if not (recursive and force):
            return
    known = places(cwd)
    # The readings of a script repeat most of its targets: each is judged once in the call,
    # so that the cost stays that of one reading (cwd is the same for the whole call).
    judged = CALL.setdefault("judged", {})
    for t in targets:
        if (t, base) not in judged:
            judged[(t, base)] = bad_target(t, base, cwd, known)
        why = judged[(t, base)]
        if why:
            deny(f"5 (recursive forced deletion of {why}: {t[:80]})", UNSURE_ADVICE
                 if why == UNSURE_TARGET else DRIVE_ADVICE if why == DRIVE_RELATIVE else "Delete a specific "
                 "relative path inside the project or a temp directory, or ask the user to run it.")


def runs(word, args):
    """What an interpreter executes: ("code", text), ("stdin", "") or ("file", path)."""
    kind = "shell" if word in SHELLS else word
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "-":
            return "stdin", ""
        if not a.startswith(("-", "+")):
            return "file", a
        if kind == "shell" and not a.startswith("--") and "c" in a:  # -c, -lc
            return "code", args[i] if i < len(args) else ""
        if kind == "shell" and not a.startswith("--") and "s" in a:
            return "stdin", ""
        if kind == "python" and re.match(r"-[bBdEiIOPqsSuvx]*[cm]", a):  # -c, -m, -mjson.tool
            return "code", ""
        if kind == "node" and re.match(r"-[ep]|--(eval|print)\b", a):
            return "code", ""
        i += 1 if a in INTERPRETERS[kind] or (kind == "shell" and re.fullmatch(r"[-+]\w*[oO]", a)) else 0
    return "stdin", ""


def interpreter_runs(word, args, ps=False):
    """What an interpreter executes under each reading of its command line, each as runs()
    gives it. For powershell and pwsh: the line as it is written, as Git Bash hands it over
    (unless ps) and with its words trimmed, each read by the option table of pwsh and, for
    powershell, of Windows PowerShell 5.1 too. A script that is "-" (-Command -, or the
    first word that is no option), a -File that is "-" or has no value, and a line with no
    script read the input; a script that is a process substitution is that file (its path,
    which begins with /, is read as no option: Git Bash hands pwsh a Windows path). With
    -NoExit (-noe and longer, in both tables) the input is read too, after the script or the
    file: measured with pwsh 7 and 5.1, curl ... | pwsh -NoExit -c 'Write-Output a' runs the
    download. The switch is looked for in every word of the line, its script included, which
    can only add a denial."""
    out = [runs(word, args)] if interpreter(word) else []
    if word in ("powershell", "pwsh"):
        args = ["<(" if a == PROCSUB else a for a in args]
        passed = args if ps else git_bash_line(args)
        for line in (args, passed, [a.strip(PS_BLANKS) for a in args], [a.strip(PS_BLANKS) for a in passed]):
            for windows in ((False, True) if word == "powershell" else (False,)):
                if any(len(o) >= 4 and "-noexit".startswith(o) for o in (ps_option(a).partition(":")[0] for a in line)):
                    out.append(("stdin", ""))
                files = []
                script = windows_powershell_script(line, files) if windows else powershell_script(line, files)[0]
                if script is UNREADABLE:
                    out.append(("code", ""))
                elif script:
                    out.append(("stdin", "") if script[0].strip(PS_BLANKS) == "-" else
                               ("file", PROCSUB) if script[0] == "<(" else ("code", ""))
                else:
                    out.append(("stdin", "") if not files or files[0].strip(PS_BLANKS) == "-" else
                               ("file", PROCSUB if files[0] == "<(" else files[0]))
    return out


def interpreter(word):
    return word in SHELLS or word in INTERPRETERS


# the command words the analysis looks at ("$" is what is left of $(...) as the command word)
RULED = frozenset(("git", "eval", "trap", "cmd", "$", "popd", "pop-location") + SHELLS + tuple(INTERPRETERS) + EVALUATORS
                  + DOWNLOADERS + SOURCERS + READERS + REMOVERS + CHDIR + FORGES)


def ps_option(word):
    """A word given to powershell or pwsh as an option, as -name in lower case (/name, --name
    and a dash of PS_DASHES alike), or "" when it is no option."""
    option = ps_dashed(word).lower()
    option = option[1:] if option.startswith("--") else "-" + option[1:] if option.startswith("/") else option
    return option if option.startswith("-") and len(option) > 1 else ""


def powershell_script(args, files=None):
    """The script of a powershell or pwsh command line, as its words ([] for none: a -File,
    or only options; UNREADABLE for an encoded command), the values of its
    -WorkingDirectory options, the directory the script runs in, and the words from its
    first switch on ([] for none). A switch is an option that takes no value and is not
    -Command, -File or an encoded command: Windows PowerShell 5.1 starts the command at an
    unknown one (powershell "-x;Remove-Item ..." runs Remove-Item), so the words from the
    first switch on are also read as a command, which can only add a denial. files: a list
    the value of -File is put in ("-" when it has none)."""
    value, directories, switched = "", [], None
    for j, a in enumerate(args):
        if value:  # the value of the option before
            directories += [a] if value == "-workingdirectory" else []
            value = ""
            continue
        option = ps_option(a)
        if not option:
            # the first word that is no option starts the command: -Command is the default
            # of powershell (pwsh takes it as a -File, and reading it as a command can only
            # add a denial). "-" alone, the input, is read as a command named "-": nothing.
            return args[j:], directories, switched or []
        if ps_encoded(option):
            return UNREADABLE, directories, switched or []
        if "-command".startswith(option):
            return args[j + 1:], directories, switched or []  # the rest of the command line is the script
        if "-file".startswith(option):
            if files is not None:
                files.append(args[j + 1] if j + 1 < len(args) else "-")
            return [], directories, switched or []
        if option == "-wd" or (len(option) > 2 and "-workingdirectory".startswith(option)):
            value = "-workingdirectory"
        elif option in PS_VALUE_NAMES or any(len(option) >= shortest and long.startswith(option)
                                             for long, shortest in PS_VALUE_OPTIONS):
            value = option
        elif switched is None:
            switched = args[j:]
    return [], directories, switched or []


def ps_encoded(option):
    """Whether option, as ps_option gives it, hands powershell or pwsh an encoded command."""
    return option in ("-e", "-ec", "-ea") or (len(option) > 2 and "-encodedcommand".startswith(option)) \
        or (len(option) > 8 and "-encodedarguments".startswith(option))


def ascii_lower(word):
    """word with its letters A-Z in lower case and nothing else changed: Windows PowerShell
    5.1 compares the names of its options so, where str.lower() also folds other letters
    to ASCII (the Kelvin sign to k: 5.1 does not know -wor\u212a, and starts the command
    there)."""
    return "".join(c.lower() if c.isascii() else c for c in word)


def ps51_option(word):
    """A word given to Windows PowerShell 5.1 as an option, as -name in lower case (/name and
    one dash of PS_DASHES alike), or "" when it is no option. --x, which 5.1 takes as text,
    is read as an option it does not know: the command starts there all the same."""
    option = ascii_lower(ps_dashed(word))
    option = "-" + option[1:] if option.startswith("/") else option
    return option if option.startswith("-") and len(option) > 1 else ""


def windows_powershell_script(args, files=None):
    """The script of a powershell command line as Windows PowerShell 5.1 reads it (see
    PS51_VALUE_OPTIONS), as its words ([] for none: a -File, or only options; UNREADABLE for
    an encoded command). 5.1 runs it in the directory of the command: it takes the value of
    -WorkingDirectory and does nothing with it. Each word is read trimmed of PS_BLANKS, and
    an empty one is skipped, as 5.1 does; -Version and -PSConsoleFile, written with one
    dash as the first word as it is given, take the next word. files: as for
    powershell_script."""
    first = ascii_lower(ps_dashed(args[0])) if args else ""
    value = False
    for j, a in enumerate(args):
        if value:  # the value of the option before
            value = False
            continue
        if j == 0 and len(first) > 1 and any(long.startswith(first) for long in PS51_FIRST):
            value = True
            continue
        if not a.strip(PS_BLANKS):
            continue
        option = ps51_option(a.strip(PS_BLANKS))
        if not option:
            return args[j:]
        if ps_encoded(option):
            return UNREADABLE
        if "-command".startswith(option):
            return args[j + 1:]
        if "-file".startswith(option):
            if files is not None:
                files.append(args[j + 1] if j + 1 < len(args) else "-")
            return []
        if option in PS51_VALUE_NAMES or any(len(option) >= shortest and long.startswith(option)
                                             for long, shortest in PS51_VALUE_OPTIONS):
            value = True
        elif not (option in PS51_SWITCH_NAMES or any(len(option) >= shortest and long.startswith(option)
                                                      for long, shortest in PS51_SWITCHES)):
            return args[j:]  # an option 5.1 does not know: the command starts there
    return []


def git_bash_line(args):
    """The words of a command line as Git Bash hands them to a Windows program: a word that
    begins with // loses one slash (//ep is /ep, the option). Git Bash keeps //a/b, which is
    converted here too: an extra reading can only add a denial."""
    return [a[1:] if a.startswith("//") else a for a in args]


def ps_dashed(word):
    """word with the dashes PowerShell accepts for a parameter ("-" and PS_DASHES) read as
    ASCII: two leading ones as "--" (pwsh takes --x and also, two alike, as ––x; read for
    any pair, which can only add a denial), one as "-"."""
    if word[1:2] and word[0] in "-" + PS_DASHES and word[1] in "-" + PS_DASHES:
        return "--" + word[2:]
    return "-" + word[1:] if word[:1] in PS_DASHES else word


def common_parameter(word):
    """How many words a PowerShell common parameter written as word takes, itself included
    (1 for a switch or a value glued to it, -ea:0; 2 when its value is the next word, -ea 0
    or -ea: 0, and for a switch given its value after a colon and a space, -Verbose: $true),
    or 0 when word is none. Any beginning of a name counts, as PowerShell takes it, and so
    does a dash of PS_DASHES."""
    option, colon, value = ps_dashed(word).lower().partition(":")
    if len(option) < 2 or not option.startswith("-"):
        return 0
    if any(name.startswith(option) for name in PS_COMMON_SWITCHES):
        return 2 if colon and not value else 1
    if any(name.startswith(option) for name in PS_COMMON_VALUES):
        return 1 if colon and value else 2
    return 0


def ps_location(args, base):
    """Where Set-Location or Push-Location (and cd and pushd in PowerShell or cmd syntax) moves
    from base, read by its parameters (PS_LOCATION, glued with : or not, with a dash of
    PS_DASHES, and the common ones, skipped; cmd's /d skipped): the directory, UNSURE when a
    parameter is none of them or could be more than one, None when none is given or it is
    unknown."""
    i = 0
    while i < len(args):
        a, i = args[i], i + 1
        word = ps_dashed(a)
        if a.lower() == "/d":
            continue
        if word == "--":  # the end of the parameters
            return resolve(base, args[i]) if i < len(args) else None
        if len(word) < 2 or not word.startswith("-"):
            return resolve(base, a)
        option, colon, value = word.partition(":")
        option = option.lower()
        names = [(n, takes) for n, takes in PS_LOCATION if n == option] or \
            [(n, takes) for n, takes in PS_LOCATION if n.startswith(option)]
        if not names and common_parameter(a):
            i += common_parameter(a) - 1
            continue
        # a parameter the guard does not know, or that could be another; the second test (an
        # abbreviation that is also a common parameter) finds nothing with today's tables,
        # where the one such word, -p, is ambiguous already: it keeps the reading unsure if a
        # parameter is added to PS_LOCATION
        if len(names) != 1 or (common_parameter(a) and names[0][0] != option):
            return UNSURE
        takes = names[0][1]
        if takes is None:
            i += 1 if colon and not value else 0  # -PassThru: $true
            continue
        given = value if colon and value else args[i] if i < len(args) else None
        i += 0 if colon and value else 1
        if takes:
            return resolve(base, given) if given is not None else None
    return None


def chdir_moves(word, args, base, dirs, lost, ps):
    """Where a command of CHDIR or popd and Pop-Location leaves the shell, as ("cd", "push" or
    "pop", directory) under each reading: the reading of earlier versions (the first word
    that is no option, cmd's /d skipped), and the parameters as PowerShell and cmd read them
    (ps_location; Pop-Location -StackName pops another stack), or pushd and popd +N and -N in
    Bash, which turn the stack. Readings that do not agree leave the guard unsure (see run)."""
    if word in CHDIR:
        how = "push" if word.startswith("push") else "cd"
        dest = [a for a in args if not a.startswith("-") and a.lower() != "/d"]
        moves = [(how, resolve(base, dest[0]) if dest else None)]
        if ps:
            moves.append((how, ps_location(args, base)))
        elif how == "push" and any(re.fullmatch(r"[-+]\d+", a) for a in args):
            moves.append((how, UNSURE))
        return moves
    moves = [("pop", UNSURE if lost else dirs[-1] if dirs else None)]
    if ps and any(len(ps_dashed(a).partition(":")[0]) > 1 and "-stackname".startswith(ps_dashed(a).partition(":")[0].lower())
                  for a in args):
        moves.append(("pop", UNSURE))
    elif not ps and any(re.fullmatch(r"[-+]\d+", a) for a in args):
        moves.append(("pop", UNSURE))
    return moves


def handed(word, args, ps=False):
    """The scripts handed to a program that runs them, as (tokens, directory) pairs, or []:
    directory is where the script runs, a value of pwsh -WorkingDirectory, or None for the
    directory of the command. UNREADABLE stands for a script the guard cannot read. ps: the
    command is read in PowerShell syntax."""
    if word in SHELLS:
        kind, text = runs(word, args)
        return [([text], None)] if kind == "code" and text else []
    script, directories = [], []
    if word == "eval":
        script = args[1:] if args[:1] == ["--"] else args
    elif word == "trap" and not ps:  # in PowerShell, trap { ... } is a keyword
        rest = args
        while rest[:1] and re.fullmatch(r"-[lp]+", rest[0]):  # trap -p, trap -l: no script
            rest = rest[1:]
        rest = rest[1:] if rest[:1] == ["--"] else rest
        # trap SCRIPT SIGNAL...: with one argument, or "-" or "" as the first, it resets
        script = rest[:1] if len(rest) > 1 and rest[0] not in ("-", "") else []
    elif word in EVALUATORS:
        # Invoke-Expression [common parameters] [-Command] [--] TEXT, or -Command:TEXT: the
        # common parameters (-Verbose, -ErrorAction 0, -ov:x), -Command and the end of the
        # parameters -- are no part of the script
        i, glued = 0, []
        while i < len(args):
            option, colon, rest = ps_dashed(args[i]).partition(":")
            if len(option) > 1 and "-command".startswith(option.lower()):
                if colon and rest:
                    glued = [rest]
                    i += 1
                    break
                i += 1
            elif common_parameter(args[i]):
                i += common_parameter(args[i])
            elif ps_dashed(args[i]) == "--":  # the end of the parameters: what follows is the script
                i += 1
                break
            else:
                break
        script = glued + args[i:]
    elif word in ("powershell", "pwsh"):
        script, directories, switched = powershell_script(args)
        # each directory once, in the order of their last mention (the script is judged in
        # each); past MAX_WORKING_DIRECTORIES the last ones are kept and rule 8 asks. The
        # search stops there: what comes before is never compared.
        kept = []
        for directory in directories[::-1]:
            if directory not in kept:
                kept.append(directory)
                if len(kept) > MAX_WORKING_DIRECTORIES:
                    CALL["unanalysed"] = TOO_MANY_SCRIPTS  # the analysis of the rest goes on: a denial still wins
                    kept.pop()
                    break
        directories = kept[::-1]
    elif word == "cmd":
        for j, a in enumerate(args):
            # /c, /k or /r (//c from Git Bash) starts the script, wherever it is in its word
            # (after other switches: /d/c, /e:on/c, x/c) and also glued to it: /c"rd ..."
            switch = re.search(r"//?[ckr]", a, re.I)
            if switch:
                script = [a[switch.end():]] + args[j + 1:]
                break
        # cmd skips the delimiters (blanks , ; =) that follow its switch: /c,rd is /c rd
        while script and not script[0].lstrip(CMD_DELIMITERS):
            script = script[1:]
        script = [script[0].lstrip(CMD_DELIMITERS)] + script[1:] if script else []
    pairs = [(UNREADABLE, None)] if script is UNREADABLE else \
        [(script, directory) for directory in directories or [None]] if script else []
    if word in ("powershell", "pwsh") and switched:
        # the words from the first switch on, read as a command too (see powershell_script)
        pairs += [(switched, directory) for directory in directories or [None] if (switched, directory) not in pairs]
    if ps and word in ("cmd", "powershell", "pwsh") and "--%" in args:
        # PowerShell hands what follows its stop-parsing token --% to the program as it is:
        # the command line is read without the first such token too (an extra reading; ps is
        # false there, which stops at one token: cmd, powershell and pwsh read ps for it only)
        j = args.index("--%")
        pairs += [pair for pair in handed(word, args[:j] + args[j + 1:]) if pair not in pairs]
    if word in ("cmd", "powershell", "pwsh"):
        # What earlier versions read: the words that follow the first /c or /k alone, or the
        # first abbreviation of -Command, wherever it is, in the directory of the command. It
        # may only add a denial.
        earlier = first_switch(word, args)
        if earlier and (earlier, None) not in pairs:
            pairs.append((earlier, None))
    return pairs


def nested(word, args, ps=False):
    """The scripts handed to a program that runs them, each as its tokens, or []; UNREADABLE
    among them for one the guard cannot read. ps: the command is read in PowerShell syntax."""
    return [script for script, _ in handed(word, args, ps)]


def first_switch(word, args):
    """The words after the first /c or /k given to cmd, or the first abbreviation of
    -Command given to powershell or pwsh, wherever it is: [] when there is none."""
    for j, a in enumerate(args):
        if (word == "cmd" and a.lower() in ("/c", "//c", "/k", "//k")) or \
                (word in ("powershell", "pwsh") and len(a) > 1 and "-command".startswith(ps_dashed(a).lower())):
            return args[j + 1:]
    return []


def first_read(word, args):
    """The one script earlier versions read in a command, as its tokens, or []: the code
    given to a shell, the words after the first /c or /k of cmd or the first abbreviation
    of -Command of powershell or pwsh (first_switch), every word given to eval or
    Invoke-Expression."""
    if word in SHELLS:
        kind, text = runs(word, args)
        return [text] if kind == "code" and text else []
    return first_switch(word, args) or (args if word in ("eval",) + EVALUATORS else [])


def phase_key(key):
    """The key of CALL under which a budget is counted: its own, or, in the reading of the
    command lines cmd hands to powershell and pwsh (see run_cmd_handed), the one budget of
    that reading, "cmd_spent", so that it spends nothing any reading before it counts."""
    return "cmd_spent" if CALL.get("cmd_phase") else key


def phase_max(limit):
    """The limit a budget counted under phase_key is held to: its own, or MAX_CMD_HANDED in
    the reading of the command lines cmd hands to powershell and pwsh."""
    return MAX_CMD_HANDED if CALL.get("cmd_phase") else limit


def cmd_spend(size):
    """Count size characters of the reading of the command lines cmd hands to powershell and
    pwsh in its budget (see MAX_CMD_HANDED), before they are read: False, and rule 8 asks,
    when they would pass it, and then nothing is counted."""
    if CALL.get("cmd_spent", 0) + size > MAX_CMD_HANDED:
        CALL["unanalysed"] = TOO_MANY_SCRIPTS  # the analysis of the rest goes on: a denial still wins
        return False
    CALL["cmd_spent"] = CALL.get("cmd_spent", 0) + size
    return True


def windows_words(line):
    """The words a Windows program reads from its command line line: blanks outside double
    quotes separate them; a double quote opens or closes a quoted part and goes, two inside
    one are one quote, and a backslash escapes one (2n backslashes before a quote are n, and
    2n + 1 are n and the quote itself); a single quote, a parenthesis and a comma are plain
    characters. Linear in the length of line."""
    words, cur, quoted, j = [], None, False, 0  # cur: the pieces of the word being read, or None
    while j < len(line):
        c = line[j]
        if c == "\\":
            k = j
            while line[k:k + 1] == "\\":
                k += 1
            cur = [] if cur is None else cur
            if line[k:k + 1] == '"':
                cur.append("\\" * ((k - j) // 2))
                if (k - j) % 2:
                    cur.append('"')
                j = k + 1 if (k - j) % 2 else k
                continue
            cur.append(line[j:k])
            j = k
        elif c == '"':
            cur = [] if cur is None else cur
            if quoted and line[j + 1:j + 2] == '"':
                cur.append('"')
                j += 2
                continue
            quoted = not quoted
            j += 1
        elif c in " \t" and not quoted:
            if cur is not None:
                words.append("".join(cur))
            cur = None
            j += 1
        else:
            cur = [] if cur is None else cur
            cur.append(c)
            j += 1
    if cur is not None:
        words.append("".join(cur))
    return words


def cmd_lines(text):
    """cmd text as cmd cuts it into commands: [(line, closes)], each line with every ^ outside
    double quotes dropped and the character after it kept as it is (a ^ that ends the text
    goes; a ^ before a line end drops it as well and keeps the character after it), and closes
    the positions in line of each ) outside double quotes and not escaped. cmd ends a command
    at &, | and a line end outside double quotes and not escaped, except the & right after a
    > or < of a redirection that duplicates a handle (2>&1, >&2, 1>>&2, <&3): cmd takes it
    out of the command line, and a name glued after it (2>&1pwsh) starts a program
    (measured: real cmd runs pwsh). A line end inside double quotes ends nothing here, and
    the double quote goes on past it: cmd /c runs nothing after its first line end, quoted or
    not (measured), so what is read past it is read in addition, as more of the line before.
    One pass over text."""
    out, line, closes, size, quoted, redirect, j = [], [], [], 0, False, False, 0
    while True:
        c = text[j:j + 1]
        if c == "^" and not quoted:
            # ^ before a line end continues the line: both go, and the next character is
            # kept as it is (a CR before the line end goes too)
            after = j + 2 + (text[j + 1:j + 3] == "\r\n")
            j = after if text[after - 1:after] == "\n" else j + 1
            kept = text[j:j + 1]
            line.append(kept)
            size += len(kept)
            redirect = False
            j += 1
            continue
        if c == "" or (c in "&|\n" and not quoted and not (c == "&" and redirect)):
            out.append(("".join(line), closes))
            if c == "":
                return out
            line, closes, size, quoted, redirect = [], [], 0, False, False
        else:
            if c == '"':
                quoted = not quoted
            elif c == ")" and not quoted:
                closes.append(size)
            redirect = c in "<>" and not quoted
            line.append(c)
            size += 1
        j += 1


def cmd_unredirected(text):
    """text with each redirection cmd takes out of the command line taken out, as cmd takes
    it, and a space in its place: outside double quotes and not escaped by ^, a > >> or <,
    with the digit of a handle right before it, and either a & and the digit of the handle it
    duplicates (2>&1, >&2: see cmd_lines) or the file it names: cmd's delimiters are
    skipped, and the name runs to the next of them, a line end, & | < or >, double quotes
    keeping what they hold and a ^ the character after it (measured: real cmd creates #x for
    echo A 2>#x,(y) B and prints A ,(y) B; vertical tab, form feed and no-break space end the
    name, \\xff does not). One pass over text."""
    out, quoted, j, n = [], False, 0, len(text)
    while j < n:
        c = text[j]
        if c == '"':
            quoted = not quoted
        elif c == "^" and not quoted:
            out.append(text[j:j + 2])
            j += 2
            continue
        elif c in "<>" and not quoted:
            if out and out[-1] in "0123456789":
                out.pop()  # the handle it redirects
            j += 1 + (c == ">" and text[j + 1:j + 2] == ">")
            if text[j:j + 1] == "&":
                j += 1 + (text[j + 1:j + 2].isdigit())
            else:
                while j < n and text[j] in CMD_BLANKS:
                    j += 1
                while j < n and text[j] not in CMD_BLANKS + "\r\n&|<>":
                    if text[j] == '"':
                        close = text.find('"', j + 1)
                        j = n if close < 0 else close + 1
                    else:
                        j += 1 + (text[j] == "^")
            out.append(" ")
            continue
        out.append(c)
        j += 1
    return "".join(out)


def git_bash_quoted(text):
    """text as Git Bash writes it on the command line of a Windows program, between the
    double quotes it adds around a word that holds a blank: each double quote as \\", the
    backslashes right before it doubled. cmd /c drops those outer quotes (see cmd_texts) and
    hands the rest on as it is, where pwsh reads \\" as a double quote that is a character
    of the word, not a quote: Git Bash runs cmd //c 'pwsh -c "#" ; git push ...' so that pwsh
    gets "#" ; git push ... (measured: the push ran) where the text read as written makes
    # a comment."""
    return BACKSLASHES_QUOTE.sub(lambda m: m.group(1) * 2 + '\\"', text)


def cmd_texts(text):
    """cmd text as cmd may read it: as it is; with its first and last double quote dropped
    when it begins with one (cmd /c drops them when the text after the switch begins with a
    double quote and is not a quoted program name alone: measured, real cmd then leaves a &
    between two inner quotes inside them); when it holds a double quote, as Git Bash hands
    it to cmd (see git_bash_quoted); and each of them with the redirections cmd takes out of
    the command line taken out (see cmd_unredirected). Each once, the text as it is first:
    every reading of earlier versions of this phase is made before the readings these add.
    Each is made only when the one before it has been taken: a reader that stops takes no
    time making the rest."""
    made = [text]
    yield text
    if text.lstrip(CMD_BLANKS)[:1] == '"':
        head, _, rest = text.partition('"')
        made.append(head + "".join(rest.rsplit('"', 1)))
        yield made[-1]
    if '"' in text:
        quoted = git_bash_quoted(text)
        if quoted not in made:
            made.append(quoted)
            yield quoted
    if "<" in text or ">" in text:
        for t in list(made):
            unredirected = cmd_unredirected(t)
            if unredirected not in made:
                made.append(unredirected)
                yield unredirected


def cmd_programs(text, moved=None):
    """The powershell and pwsh commands of cmd text, as [(";", words, [], 0)]: the words of
    each are the program's name and the words it reads from the command line cmd hands it
    (see windows_words). cmd has no groups and no single quotes: what the guard reads in
    PowerShell syntax as a group, git push ('--force'), reaches pwsh as written, and pwsh
    reads it as a group (measured: git gets --force). Each text of cmd_texts is cut into
    lines (see cmd_lines), and each line is read from every place its program name stands
    (see CMD_PS_NAME), whatever comes before it: cmd's call, start, if, for ... do or cmd /c,
    a delimiter, a ( or @, a redirection, or an echo that only prints it. The command line
    runs from after the name (and a " that closes it, and cmd's delimiters) to the end of
    the line; when a ) that may close a group of cmd follows the name, the line up to it is
    read too. The text, each of its other variants (twice: made and scanned) and each
    command line read from it are counted in the budget of this reading before they are
    scanned or read (see cmd_spend): past it the rest is not read, and rule 8 asks. moved:
    when a list, the commands that a command of the text which may change cmd's directory comes before
    (see CMD_CD: in an earlier line, or before the name in the same line) go to it instead,
    to be read in a directory the guard is unsure of; pwsh starts in the directory cmd is in
    (measured)."""
    out, seen = [], set()
    for i, variant in enumerate(cmd_texts(text)):
        # what cmd_lines and the searches below read, and for a variant other than the text
        # itself what cmd_texts read to make it
        if not cmd_spend((2 if i else 1) * len(variant) + 1):
            return out
        after_cd = False  # a command that may change the directory came in an earlier line
        for line, closes in cmd_lines(variant):
            cd = CMD_CD.search(line)
            found, k = CMD_PS_NAME.search(line), 0  # k: the first ) not before the name
            while found:
                while k < len(closes) and closes[k] < found.end():
                    k += 1
                program = name(found.group().replace("^", "").replace('"', ""))
                start = found.end() + (line[found.end():found.end() + 1] == '"')
                ends = [len(line)] + ([closes[k]] if k < len(closes) else [])
                here = moved is not None and (after_cd or (cd is not None and cd.start() < found.start()))
                for end in ends:
                    rest = line[start:end]
                    if not cmd_spend(len(rest) + 1):
                        return out
                    words = [program] + windows_words(rest.lstrip(CMD_BLANKS))
                    if (tuple(words), here) not in seen:
                        seen.add((tuple(words), here))
                        (moved if here else out).append((";", words, [], 0))
                found = CMD_PS_NAME.search(line, found.end())
            after_cd = after_cd or cd is not None
    return out


def run_cmd_handed(cwd):
    """Read the powershell and pwsh command lines of the cmd text script_readings left for
    the end of the call (see cmd_programs), each in the directory it was left with, or in a
    directory the guard is unsure of (UNSURE) when cmd text before it may change the
    directory, one level deeper, in PowerShell syntax, with what they leave for later (see
    run_later). It comes after every other reading of the call, the faithful readings
    included, and all it spends is counted in its one budget (CALL["cmd_spent"], see
    MAX_CMD_HANDED and phase_key): every reading and every budget of earlier versions comes
    first, so it can only add a denial or ask. cmd text found while it runs is read too. The
    command lines a calling program builds for cmd (see cmd_built_lines) are read once no
    other cmd text is waiting, so that they take nothing from the budget of the texts read
    before them."""
    CALL["cmd_phase"] = True
    waiting, last = CALL.setdefault("cmd_handed", []), CALL.setdefault("cmd_handed_last", [])
    while waiting or last:
        text, base, level = (waiting or last).pop(0)
        if level >= MAX_NESTING:
            CALL["unanalysed"] = TOO_DEEP  # the analysis of the rest goes on: a denial still wins
            continue
        moved = []
        run(cmd_programs(text, moved), cwd, base, level + 1, True)
        if moved:
            run(moved, cwd, UNSURE, level + 1, True)
        run_later(cwd, True)


def leave_cmd_text(text, base, level, last=False):
    """Leave cmd text, found at level in the directory base, for the reading of the
    powershell and pwsh command lines it hands on (see run_cmd_handed), whatever the
    budgets: each text once in a directory, at the least level it was found. last: it is
    read once no other cmd text is waiting."""
    queued = CALL.setdefault("cmd_made", {})
    if queued.get((text, base), MAX_NESTING + 1) > level:
        queued[(text, base)] = level
        CALL.setdefault("cmd_handed_last" if last else "cmd_handed", []).append((text, base, level))


def cmd_built_lines(script):
    """The command lines a calling program builds for cmd from the words script after its
    switch, other than the words joined by single spaces: cmd reads a & or | inside the
    double quotes the program puts around a word as part of the word, so that the words
    joined without them may be cut where cmd does not cut them (cmd //c call pwsh -c
    "'a & b'; git push ..." hands pwsh the push). Measured with a program that prints its
    command line, named cmd.exe: Git Bash quotes a word that is empty or holds a space, a
    tab, a line end or a double quote, writes each double quote in it as \\" and doubles
    the backslashes right before one and at its end (the rules of the C runtime);
    PowerShell 7 and Windows PowerShell 5.1 hand cmd.exe its words the legacy way: they drop
    an empty word, quote a word that holds a blank outside an odd number of double quotes
    before it, and write its double quotes as they are, PowerShell 7 doubling the
    backslashes at the end of a quoted word and 5.1 not. Only for more than one word (a
    single word quoted whole is one that cmd /c takes its outer quotes off: see cmd_texts),
    and only when the words hold a character whose meaning to cmd a double quote changes
    (& | < > ^ or a line end): without one, the line cmd hands on is cut, unescaped and
    unredirected as the words joined by blanks are, and the quotes would only be read into
    the words of a reading the guard made in error (bash -c "cmd /c \\"pwsh -c ...\\"" read
    with "pwsh as a word)."""
    if len(script) < 2 or not re.search(r"[&|<>^\r\n]", "".join(script)):
        return []

    def runtime(word):
        if word and not re.search(r'[ \t\r\n"]', word):
            return word
        quoted = BACKSLASHES_QUOTE.sub(lambda m: m.group(1) * 2 + '\\"', word)
        return '"' + BACKSLASHES_END.sub(lambda m: m.group(1) * 2, quoted) + '"'

    def legacy(word, doubled):
        count = 0
        for c in word:
            if c == '"':
                count += 1
            elif c in PS_BLANKS and count % 2 == 0:
                return '"' + (BACKSLASHES_END.sub(lambda m: m.group(1) * 2, word) if doubled else word) + '"'
        return word

    joined, out = " ".join(script), []
    for line in (" ".join(runtime(w) for w in script),
                 " ".join(legacy(w, True) for w in script if w),
                 " ".join(legacy(w, False) for w in script if w)):
        if line != joined and line not in out:
            out.append(line)
    return out


def stop_parsed_programs(text):
    """For each stop-parsing token --% of PowerShell text (see PS_STOP_PARSED), in order,
    whether the program it is given to is cmd: the first word of the command it stands in,
    from the last ; | & ( { = or line end before it outside quotes, past PowerShell's call
    operators & and ., read without its quotes and backticks (see name), or a variable,
    which may hold cmd (& $c /c --% ...): the guard does not read its value. Single quotes
    ('' inside them is one) and double quotes (` escapes in them) hold a separator; what
    follows a token, to the end of its line, is passed as written. One pass over text."""
    out, start, quote, j = [], 0, "", 0
    found = PS_STOP_PARSED.search(text)
    while found:
        while j < found.start():
            c = text[j]
            if quote == "'":
                quote = "" if c == "'" and text[j + 1:j + 2] != "'" else quote
                j += 1 + (c == "'" and text[j + 1:j + 2] == "'")
                continue
            if c == "`":
                j += 2
                continue
            if quote:
                quote = "" if c == '"' else quote
            elif c in "'\"":
                quote = c
            elif c in ";|&({=\r\n":
                start = j + 1
            j += 1
        words = text[start:found.start()].split()
        while words[:1] in (["&"], ["."]):
            words = words[1:]
        first = words[0].replace("`", "").strip("'\"") if words else ""
        out.append(name(first) == "cmd" or first.startswith("$"))
        j, start, quote = found.end(), found.end(), ""
        found = PS_STOP_PARSED.search(text, found.end())
    return out


def leave_stop_parsed(text, base, level):
    """Leave, as cmd text (see leave_cmd_text), what follows each stop-parsing token --% of
    PowerShell text given to cmd (see stop_parsed_programs), to the end of its line, and what
    follows a /c, /k or /r in it: PowerShell hands it to the program as written, quotes
    included, where the guard's reading of the words has dropped them (cmd /c --% "pwsh -c
    "'&'" ; ..." keeps the & between quotes: measured). An extra reading, which can only add
    a denial; given to another program (git commit --% -m "...") it is not read as cmd text."""
    found = PS_STOP_PARSED.search(text)
    for given in stop_parsed_programs(text):
        if given:
            rest = found.group(1)
            leave_cmd_text(rest.lstrip(CMD_BLANKS), base, level)
            switch = re.search(r"//?[ckr]", rest, re.I)
            if switch:
                leave_cmd_text(rest[switch.end():].lstrip(CMD_BLANKS), base, level)
        found = PS_STOP_PARSED.search(text, found.end())


def script_readings(word, script, sub, base, level, first=False):
    """The command lists a script handed to word, at nesting level, is read as in the
    directory base, each with whether it is the reading earlier versions made (see first).
    The first is the script as the guard has it: its one text split, or its tokens as one
    command. eval, cmd and PowerShell join their words with spaces and read that text
    again, which can split a word that held a space ("x /" becomes x and /): when there is
    more than one word, that text is read too. cmd also reads ^x as x, also inside the
    quotes the guard has removed (.gi^t is .git), and drops a ^ that ends the text: the text
    with every ^ dropped is read as well. An extra reading can only add a denial.
    A reading made already in the call, in the same directory and syntax, at this level or
    above, is not made again; nor is one that gives the same commands as another reading of
    the script. The text of every reading made is counted in CALL["resplit"]: past
    MAX_RESPLIT a reading is not made and rule 8 asks. first: the script is the one earlier
    versions read (first_read), in the directory they read it in; its first reading, the
    one they made, is counted and made past MAX_RESPLIT too. cmd text is also left, whatever
    the budgets, for the reading of the powershell and pwsh command lines it hands on (see
    run_cmd_handed), made after every other; in that reading the count is its own (see
    phase_key)."""
    joined = " ".join(script)
    # each reading as (kind, what it reads, its text)
    candidates = [("words", tuple(script), joined)] if len(script) > 1 else [("text", script[0], script[0])]
    if word in REBUILT:
        # the same words again, when every word is plain: the first reading (PLAIN is one
        # class of characters, so the words are plain when none is empty and they all joined are)
        if len(script) > 1 and not (all(script) and PLAIN.fullmatch("".join(script))):
            candidates.append(("text", joined, joined))
        unescaped = re.sub(r"\^([\s\S]|$)", r"\1", joined) if word == "cmd" else joined
        if unescaped != joined:
            candidates.append(("text", unescaped, unescaped))
    made, made_first = CALL.setdefault("made", {}), CALL.setdefault("made_first", {})
    # once the readings of text as its shell reads it have begun, what they hand on is
    # counted apart, so that they take nothing from the budget of the readings before them
    spent = phase_key("faithful_resplit" if CALL.get("faithful_phase") else "resplit")
    if word == "cmd":
        # the powershell and pwsh command lines of cmd text, as cmd hands them on, are read
        # after every other reading of the call (see run_cmd_handed): queued here, whatever
        # the budgets, each text once in a directory, at the least level it was found
        leave_cmd_text(joined, base, level)
        # and as the calling program builds cmd's command line, with its quotes, after
        # every other cmd text (see cmd_built_lines)
        for line in cmd_built_lines(script):
            leave_cmd_text(line, base, level, True)
    elif sub and "--%" in joined:
        # what PowerShell text hands on after its stop-parsing token, as written (see
        # leave_stop_parsed), read as cmd text in that phase too
        leave_stop_parsed(joined, base, level)
    out, read_here = [], []  # read_here: the commands of every reading split here
    if sub and word != "cmd":  # PowerShell text: read again at the end, as its tokenizer bounds it
        queued = CALL.setdefault("tokenized_made", {})
        for _, _, text in candidates:
            if queued.get((text, base), MAX_NESTING + 1) > level and PS_TOKENIZED.search(text):
                queued[(text, base)] = level
                CALL.setdefault("tokenized", []).append((text, base, level))
    if word != "cmd":  # read again at the end as its shell reads it (see faithful); never cmd text
        queued = CALL.setdefault("faithful_made", {})
        for _, _, text in candidates:
            if (FAITHFUL_PS if sub else FAITHFUL_BASH).search(text) \
                    and queued.get((text, base, sub), MAX_NESTING + 1) > level:
                queued[(text, base, sub)] = level
                CALL.setdefault("faithful", []).append((text, base, level, sub))
    for i, (kind, read, text) in enumerate(candidates):
        key, kept = (kind, read, base, sub), first and i == 0  # kept: the reading earlier versions made
        if (made_first if kept else made).get(key, MAX_NESTING + 1) <= level:
            continue  # made already, and reaching at least as deep
        if not kept and CALL.get(spent, 0) + len(text) > phase_max(MAX_RESPLIT):
            CALL["unanalysed"] = TOO_MANY_SCRIPTS  # the analysis of the rest goes on: a denial still wins
            continue
        commands = [(";", script, [], 0)] if kind == "words" else split(drop_heredocs(text, sub), sub)
        made[key] = min(level, made.get(key, level))
        if kept:
            made_first[key] = level
        if kept or commands not in read_here:
            CALL[spent] = CALL.get(spent, 0) + len(text)
            out.append((commands, kept))
        read_here.append(commands)
    return out


def arguments_move(commands):
    """For each command of commands, read in PowerShell or cmd syntax, whether the directory
    may change before it runs: a group that follows it one level deeper or more, opened by
    ( or $( (Remove-Item -Recurse -Force proj -ea $(Set-Location ..; 'Stop')), holds at any
    depth inside a command with a word that names a cd, pushd or popd, wherever the word
    stands (behind if, {, $null = or a dot as well: a word it cannot place counts); or such
    a group is in the arguments of a later command of its pipeline, which PowerShell
    evaluates before the pipeline starts (Remove-Item -Recurse -Force proj | Write-Output
    $(Set-Location ..)). split() starts a new command at a block, {, and at a ; or a line
    inside braces (@{a=1; b=$(cd ..)}): a command that begins with { and the command after
    one that leaves braces open are read as more arguments of the one before. One pass from
    the end: changed[d] says whether the commands read since the last one above depth d
    hold such a word, piped[d] whether the later commands of the pipeline at depth d have
    such arguments, after[d] whether the next command at depth d has them."""
    out, changed, piped, after = [False for _ in commands], [], [], []
    named = {}  # each token: whether it names a command that moves (see MOVERS), named once
    for i in range(len(commands) - 1, -1, -1):
        sep, toks, ins, depth = commands[i]
        inside = any(changed[depth + 1:])
        del changed[depth + 1:]
        del piped[depth + 1:]
        del after[depth + 1:]
        while len(changed) <= depth:
            changed.append(False)
        while len(piped) <= depth:
            piped.append(False)
        while len(after) <= depth:
            after.append(False)
        follows = commands[i + 1] if i + 1 < len(commands) else None
        text = "".join(toks)
        opened = len(text.replace("}", "")) > len(text.replace("{", ""))  # more { than }
        out[i] = (inside and follows is not None and follows[3] > depth and follows[0] in ("(", "$(")) \
            or piped[depth] or (opened and after[depth])
        piped[depth] = out[i] and (sep == "|" or toks[:1] == ["{"])
        after[depth] = out[i]
        moving = False
        for t in toks:
            if t not in named:
                named[t] = name(t) in MOVERS
            if named[t]:
                moving = True
                break
        changed[depth] = changed[depth] or inside or moving
    return out


def run(commands, cwd, base, level, ps, first=False):
    """Apply the rules to commands, run in directory base at nesting level, in PowerShell
    syntax when ps. first: these are commands earlier versions read (see script_readings)."""
    # saved: base on entering each subshell; prev: the command before, under each reading;
    # lost: the directories pushd saved are no longer known (see UNSURE)
    pipes, saved, dirs, prev, lost = {}, [], [], [], False
    moved = arguments_move(commands) if ps else []
    for index, (sep, toks, ins, depth) in enumerate(commands):
        while len(saved) > depth:  # a subshell ended: its cd is undone
            # In PowerShell and cmd syntax a group, ( ), $( ) or @( ), is no subshell: a change
            # of directory inside it lasts. The guard keeps the directory when the group did
            # not change it, and is unsure of it when it did (reading the directory from
            # inside would let a deletion that is denied from outside pass).
            outer = saved.pop()
            base = outer if not ps or base == outer else UNSURE
        if moved and moved[index]:
            base = UNSURE  # its arguments change the directory before it runs (see arguments_move)
        for d in range(len(saved), depth):  # subshells opened by this command
            saved.append(base)
            pipes[d + 1] = pipes.get(d, False) if sep == "|" else False  # fed by the outer pipe
            if sep == ";":
                pipes[d] = False  # the subshell starts a new pipeline of the enclosing level
        fed = pipes.get(depth, False) if sep == "|" else False  # a downloader feeds this pipeline
        found, downloads = [], False  # the command under each reading of its wrappers
        # where each reading leaves the shell: ("cd", "push", "pop" or "" for where it was, directory)
        moves = set()
        # whether the command before runs this process substitution as a file, under one of its
        # readings: worked out once for the command, not once for each of its readings
        fed_file = None
        for start, outside, own in readings(toks):
            word = name(toks[start]) if start < len(toks) else ""
            if found and word not in RULED:
                moves.add(("", base))
                continue  # another reading, of a command no rule looks at
            if found:  # another reading: these tokens are read again
                # The readings of gh and glab have a budget of their own, so that they take
                # nothing from the budget the readings of the other commands had before rule 9.
                budget = phase_key("reread_forges" if word in FORGES else "reread")
                CALL[budget] = CALL.get(budget, 0) + len(toks) - start
                if CALL[budget] > phase_max(MAX_REREAD):
                    CALL["unanalysed"] = TOO_MANY  # the analysis of the rest goes on: a denial still wins
                    if word in FORGES:
                        moves.add(("", base))  # as a reading of a command no rule looks at
                        continue
                    break
            args = toks[start + 1:]
            piped = fed and (word in EVALUATORS or ("stdin", "") in interpreter_runs(word, args, ps))
            if word in DOWNLOADERS and sep == "<(" and fed_file is None:
                fed_file = any(("file", PROCSUB) in interpreter_runs(before, given, ps) for before, given in prev)
            wrapped = word in DOWNLOADERS and (bool(fed_file) or any(  # bash <(curl ..), iex (irm ..), eval $(curl ..)
                (sep == "<(" and before in SOURCERS and given[:1] == [PROCSUB])
                or (sep in ("(", "$(") and before in ("eval",) + EVALUATORS)
                or (sep == "$(" and before == "$")  # $(curl ..) as the command itself: its output is run
                for before, given in prev))
            inner = handed(word, args, ps)
            if any(script is UNREADABLE for script, _ in inner):  # the analysis of the rest goes on
                CALL["unanalysed"] = ENCODED
                inner = [(script, where) for script, where in inner if script is not UNREADABLE]
            if piped or wrapped or (inner and word in SHELLS + ("eval",)
                                    and re.match(r"\s*\$\(\s*(curl|wget)\b", inner[0][0][0])):
                deny("6 (downloaded code piped straight into an interpreter)", "Download to a "
                     "file, read it, then run the file; or ask the user to run it.")
            if own and (word in CHDIR or word in ("popd", "pop-location")):
                # Behind builtin a cd is not followed: the guard reads the directory as earlier
                # versions did, which took builtin for a command no rule looks at, so that no
                # answer they gave changes (builtin cd /tmp; rm -rf Users/u from C:/ stays denied).
                moves.add(("", base))
            elif word in CHDIR or word in ("popd", "pop-location"):  # None: unknown directory, nothing is denied
                for move in chdir_moves(word, args, base, dirs, lost, ps):
                    moves.add(move)
            else:
                outside = True
            if outside:
                moves.add(("", base))  # also behind sudo: the shell stays where it was
            found.append((word, args))
            downloads = downloads or word in DOWNLOADERS
            # the script earlier versions read, in the directory of the command: read first,
            # and its first reading whatever the budget (see script_readings)
            earlier = first_read(word, args) if first else []
            if earlier:
                inner = [(earlier, None)] + [pair for pair in inner if pair != (earlier, None)]
            # Git Bash hands a Windows program each word that begins with // with one slash fewer
            # (//ep is /ep): under Bash syntax the line of cmd, powershell or pwsh is also read so
            passed = git_bash_line(args) if not ps and word in ("cmd", "powershell", "pwsh") else args
            for line in [args] + ([passed] if passed != args else []):
                trimmed = [a.strip(PS_BLANKS) for a in line] if word in ("powershell", "pwsh") else line
                # .NET trims each word of the command line (" -c" is -c): the line is also read so.
                # These readings are made once every other reading of the call is made (run_later),
                # so that they take no part of the budgets from them (5.1 also skips an empty word,
                # which its own reading below does); the readings of the line as Git Bash hands it
                # over are made last of all, so that they take nothing from the readings of the
                # line as given, of this command or of a later one
                queue = CALL.setdefault("later" if line is args else "last", [])
                for given in ([line] if line is not args else []) + ([trimmed] if trimmed != line else []):
                    for script, where in handed(word, given, ps):
                        if script is UNREADABLE:
                            CALL["unanalysed"] = ENCODED  # the analysis of the rest goes on: a denial still wins
                        elif (script, where) not in inner:
                            here = base if where is None else resolve(base, where)
                            queue.append((word, script, UNSURE if here is None else here, level))
                if word == "powershell":
                    # Windows PowerShell 5.1 reads its command line by its own table: its script is
                    # read too, in the directory of the command, at the end of the call as above.
                    # Under PowerShell syntax the line is also read without its first stop-parsing
                    # token --%.
                    stopped = [line[:line.index("--%")] + line[line.index("--%") + 1:]] if ps and "--%" in line else []
                    for script in [windows_powershell_script(given) for given in [line] + stopped]:
                        if script is UNREADABLE:
                            CALL["unanalysed"] = ENCODED  # the analysis of the rest goes on: a denial still wins
                        elif script and (script, None) not in inner:
                            queue.append((word, script, UNSURE if base is None else base, level))
            if inner and level >= MAX_NESTING:
                CALL["unanalysed"] = TOO_DEEP  # the analysis of the rest goes on: a denial still wins
            elif inner:
                # the nested script follows the syntax of the shell that runs it
                sub = word in ("cmd", "powershell", "pwsh") or (ps and word not in SHELLS)
                for i, (script, where) in enumerate(inner):
                    # pwsh -WorkingDirectory: the script runs there, as after a cd (UNSURE when
                    # the guard cannot follow it)
                    here = base if where is None else resolve(base, where)
                    here = UNSURE if here is None else here
                    for nested_commands, nested_first in script_readings(word, script, sub, here, level,
                                                                         bool(earlier) and i == 0):
                        run(nested_commands, cwd, here, level + 1, sub, nested_first)
            if word == "git":
                check_git(args)
            if word in FORGES:
                # the command holds a substitution or a PowerShell expression, ( ), $( ) or @( ), when
                # the next command is one opened inside it (see split): the words it gives are not
                # among the arguments, and in PowerShell a ( ) leaves no word in their place
                held = index + 1 < len(commands) and commands[index + 1][3] > depth \
                    and commands[index + 1][0] in ("(", "$(")
                check_forge(word, args, held)
            if word in DOWNLOADERS:
                check_endpoint(args)
            if word in REMOVERS:
                check_remove(word, args, base, cwd, ps)
            if word in READERS and any(secret(a) for a in ins + [a for a in args if not a.startswith("-")]):
                deny("7 (reading a secret file)", "Do not print secrets: check that the file "
                     "exists or read its .example template, or ask the user for the value.")
        pipes[depth] = fed or downloads
        prev = found
        if len(moves) > 1:  # the readings do not agree
            base, lost = UNSURE, True
        else:
            how, where = moves.pop()
            if how == "push":
                dirs.append(base)
            elif how == "pop" and dirs:
                dirs.pop()
            base = where if how else base


def run_later(cwd, faithful_too=False):
    """Read the scripts run() left for the end of the call: each as the program that runs it
    reads it (cmd, powershell or pwsh: in PowerShell syntax), in the directory it was left with,
    one level deeper. A script read here may leave another: it is read too. Those of
    CALL["later"] are read first, then those of CALL["last"] (the line as Git Bash hands it
    over), each taken only while CALL["later"] is empty, then those of CALL["tokenized"]
    (PowerShell text read as its tokenizer bounds it, see ps_tokenized), each taken only while
    the other two are empty, and last those of CALL["faithful"] (text read as its shell reads
    it, see faithful), each taken only while the other three are empty and only when
    faithful_too (main asks for them once the tokenizer reading of the command is made):
    every reading earlier versions made, and its budget, comes first. In the reading of the
    command lines cmd hands to powershell and pwsh, which comes after all of them (see
    run_cmd_handed), what is read here is counted apart (see phase_key)."""
    later, last = CALL.setdefault("later", []), CALL.setdefault("last", [])
    tokenized, waiting = CALL.setdefault("tokenized", []), CALL.setdefault("faithful", [])
    while later or last or tokenized or (waiting and faithful_too):
        if not (later or last or tokenized):
            text, base, level, ps = waiting.pop(0)
            CALL["faithful_phase"] = True
            spent = CALL.get(phase_key("faithful_chars"), 0) + len(text)
            if spent > phase_max(MAX_FAITHFUL):
                CALL["unanalysed"] = TOO_MANY_SCRIPTS  # the analysis of the rest goes on: a denial still wins
                continue
            CALL[phase_key("faithful_chars")] = spent
            # the readings made already: the reading of every version, and the tokenizer reading
            known = [split(drop_heredocs(text, ps), ps)] + \
                ([split(text, True, tokenizer=True)] if ps and PS_TOKENIZED.search(text) else [])
            for commands in faithful(text, ps, known):
                run(commands, cwd, base, level + 1, ps)
            continue
        if not (later or last):
            text, base, level = tokenized.pop(0)
            # see script_readings
            spent = phase_key("faithful_tokenized" if CALL.get("faithful_phase") else "tokenized_chars")
            if CALL.get(spent, 0) + len(text) > phase_max(MAX_TOKENIZED):
                CALL["unanalysed"] = TOO_MANY_SCRIPTS  # the analysis of the rest goes on: a denial still wins
                continue
            CALL[spent] = CALL.get(spent, 0) + len(text)
            commands = ps_tokenized(text)
            if commands != split(text, True):  # the same commands: read already
                run(commands, cwd, base, level + 1, True)
            continue
        word, script, base, level = (later or last).pop(0)
        if level >= MAX_NESTING:
            CALL["unanalysed"] = TOO_DEEP  # the analysis of the rest goes on: a denial still wins
            continue
        for commands, _ in script_readings(word, script, True, base, level):
            run(commands, cwd, base, level + 1, True)


def main():
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    tool_input = data.get("tool_input") or {}
    cwd = str(data.get("cwd") or os.getcwd())
    CALL.update(data=data, subject=tool_input.get("file_path"))
    if data.get("tool_name") == "Read" and secret(str(tool_input.get("file_path", ""))):
        deny("7 (reading a secret file)", "Do not read secrets: read the .example template "
             "instead, or ask the user for the value.")
    command = tool_input.get("command")
    if isinstance(command, str):
        CALL["subject"] = command
        if len(command) > MAX_COMMAND:
            CALL["unanalysed"] = TOO_LONG
            return
        ps = "powershell" in str(data.get("tool_name")).lower()
        if "began" in CALL:
            start_watch()
        try:
            commands = split(drop_heredocs(command, ps), ps)
            run(commands, cwd, cwd, 0, ps, first=True)
            run_later(cwd)
            # the command again as PowerShell's tokenizer bounds it, after every other reading:
            # it can only add a denial (see ps_tokenized). It is not counted: MAX_COMMAND bounds it.
            again = ps_tokenized(command) if ps else None
            if again is not None and again != commands:
                run(again, cwd, cwd, 0, True)
                run_later(cwd)
            # the scripts left to read as their shell reads them, and then the command itself,
            # after every other reading: they can only add a denial (see faithful). The command
            # is not counted either.
            CALL["faithful_phase"] = True
            run_later(cwd, True)
            for read in faithful(command, ps, [commands] + ([again] if again is not None else [])):
                run(read, cwd, cwd, 0, ps)
                run_later(cwd, True)
            # the powershell and pwsh command lines of cmd text, as cmd hands them on, after
            # every other reading and with budgets of their own: they can only add a denial.
            # What the command hands on after PowerShell's stop-parsing token is read so too.
            if ps and "--%" in command:
                leave_stop_parsed(command, cwd, 0)
            run_cmd_handed(cwd)
        except Exception:  # a denial leaves through sys.exit, which is not one
            CALL["unanalysed"] = FAILED


def entry():
    try:
        try:
            main()  # a denial leaves from inside, through sys.exit
        except Exception:
            pass  # fails open, except that a confirmation already found is still asked for
        if CALL.get("unanalysed") or CALL.get("ask") or CALL.get("forge"):
            confirm()
    except Exception:
        pass
    sys.exit(0)


def hook():
    """entry() as the process Claude Code starts: with a deadline, and without what Python
    does with the memory of a long analysis, the collector of cycles while it lasts and the
    teardown when it ends, which take seconds of the time there is to answer."""
    CALL["began"] = time.monotonic()
    gc.disable()
    try:
        entry()
    finally:
        try:
            claim()  # a command found to be fine is not answered by the watchdog while this ends
        finally:
            os._exit(0)


if __name__ == "__main__":
    hook()
