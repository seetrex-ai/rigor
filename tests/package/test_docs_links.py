"""Checks on the documentation as a reader meets it on GitHub.

Run from the repository root:

    python -m unittest discover -s tests/package

Every relative link and image of every Markdown file must lead to a file of
the repository, every anchor must match a heading of its target, the SVG
images must be safe to embed, and the README must offer its quick start on
the first screen. Standard library only, Python 3.8+.
"""

import os
import re
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]

SKIP_DIRS = {".git", "__pycache__", "node_modules"}

SVG_MAX_BYTES = 30 * 1024
QUICK_START_MAX_LINE = 60

FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
CODE_SPAN_RE = re.compile(r"(`+)(?:(?!\1).)+?\1")
# The target of an inline link or image: what follows "](" up to the closing
# parenthesis, with one level of nested parentheses and an optional title.
MD_TARGET_RE = re.compile(r"\]\(\s*<?([^()\s<>]*(?:\([^()\s]*\)[^()\s<>]*)*)>?(?:\s+\"[^\"]*\")?\s*\)")
HTML_TARGET_RE = re.compile(r"\b(?:src|href|srcset)\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
CSS_URL_RE = re.compile(r"url\(\s*[\"']?([^\"')\s]*)")


# What every git call here is given before its command, so that no setting of the
# repository (.git/config) starts a program: a file system monitor, a hook, a pager, the
# program that checks signatures. The reasons, the measurement and the test that holds
# this tuple to the same text in every file are in test_repo_hygiene.py (GIT_SAFE).
GIT_SAFE = ("--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull,
            "-c", "core.pager=cat", "-c", "log.showSignature=false", "-c", "protocol.file.allow=never")


def find_git():
    """Absolute path of the git program, or None. Only the absolute folders of PATH are
    looked into, and never the current directory: started by its bare name, Windows looks
    for git.exe in the current directory first, and a git.exe committed at the root of
    the repository would then run when the tests are started from there. The same helper
    is in every test file that calls git: package tests do not import one another."""
    here = os.path.normcase(os.path.realpath(os.getcwd()))
    names = ["git" + ext for ext in (".exe", ".cmd", ".bat")] if os.name == "nt" else ["git"]
    for folder in os.environ.get("PATH", "").split(os.pathsep):
        folder = folder.strip('"')
        if not os.path.isabs(folder) or os.path.normcase(os.path.realpath(folder)) == here:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return path
    return None


def _git_files():
    """Tracked files plus untracked ones that are not ignored, or None (no git checkout,
    or no git program: the files on disk are walked instead)."""
    if not (ROOT / ".git").exists():
        return None
    git = find_git()
    if git is None:
        return None
    try:
        proc = subprocess.run(
            [git] + list(GIT_SAFE) + ["-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others",
                                      "--exclude-standard"],
            cwd=str(ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            # Windows: the programs git starts in turn are not taken from the current directory
            env=dict(os.environ, NoDefaultCurrentDirectoryInExePath="1"),
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    paths = [ROOT / p for p in proc.stdout.decode("utf-8", errors="replace").split("\0") if p]
    return sorted(p for p in paths if p.is_file())


def repo_files():
    """Files that belong to the package (see tests/package/test_package.py)."""
    files = _git_files()
    if files is not None:
        return files
    found = []
    for dirpath, dirnames, filenames in os.walk(str(ROOT)):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            found.append(Path(dirpath) / name)
    return found


def rel(path):
    return path.relative_to(ROOT).as_posix()


def prose_lines(text):
    """Yield (line_number, line) for the lines outside fenced code blocks."""
    fence = None
    for number, line in enumerate(text.split("\n"), start=1):
        match = FENCE_RE.match(line)
        if fence is None:
            if match:
                fence = match.group(1)
                continue
            yield number, line
        elif match and match.group(1)[0] == fence[0] and len(match.group(1)) >= len(fence):
            fence = None


def github_slug(heading):
    """The anchor GitHub gives a heading, before duplicates are numbered.

    Lower case; inline links keep their text; backticks and every character
    that is not a letter, a digit, a space, a hyphen or an underscore are
    dropped; each space becomes a hyphen.
    """
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    text = re.sub(r"<[^>]+>", "", text)
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text, flags=re.UNICODE)
    return text.replace(" ", "-")


def heading_anchors(text):
    """Every anchor of a Markdown document, duplicates numbered as GitHub does."""
    anchors = set()
    seen = {}
    for _, line in prose_lines(text):
        match = HEADING_RE.match(line)
        if not match:
            continue
        slug = github_slug(match.group(2))
        count = seen.get(slug, 0)
        seen[slug] = count + 1
        anchors.add(slug if count == 0 else "%s-%d" % (slug, count))
    return anchors


def link_targets(text):
    """Yield (line_number, target) for the links and images of a document.

    Fenced blocks and inline code spans are not links: they are skipped.
    """
    for number, line in prose_lines(text):
        line = CODE_SPAN_RE.sub(lambda m: "`" * 2, line)
        for match in MD_TARGET_RE.finditer(line):
            yield number, match.group(1)
        for match in HTML_TARGET_RE.finditer(line):
            yield number, match.group(1)


def link_problems(source, text, read_anchors, exists):
    """Problems of the relative links of ``text``, a document at ``source``.

    ``source`` is a path relative to the repository root, in POSIX form.
    ``read_anchors(path)`` returns the anchors of a Markdown file or None;
    ``exists(path)`` says whether a path of the repository exists.
    """
    problems = []
    base = Path(source).parent
    for number, target in link_targets(text):
        where = "%s:%d" % (source, number)
        if not target:
            problems.append("%s: empty link target" % where)
            continue
        if SCHEME_RE.match(target) or target.startswith("//"):
            continue  # an external address: not checked here
        path_part, _, anchor = target.partition("#")
        path_part = unquote(path_part.split("?", 1)[0])
        if path_part:
            joined = Path(path_part.lstrip("/")) if path_part.startswith("/") else base / path_part
            resolved = Path(os.path.normpath(joined.as_posix())).as_posix()
            if resolved.startswith(".."):
                problems.append("%s: link leaves the repository: %s" % (where, target))
                continue
            if not exists(resolved):
                problems.append("%s: link to a missing file: %s" % (where, target))
                continue
        else:
            resolved = source
        if anchor and resolved.lower().endswith(".md"):
            anchors = read_anchors(resolved)
            if anchors is not None and unquote(anchor).lower() not in anchors:
                problems.append("%s: no heading for the anchor: %s" % (where, target))
    return problems


def svg_problems(name, data):
    """Problems of an SVG image given as bytes."""
    problems = []
    if len(data) >= SVG_MAX_BYTES:
        problems.append("%s: %d bytes, the limit is %d" % (name, len(data), SVG_MAX_BYTES))
    lowered = data.decode("utf-8", errors="replace").lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        # No image here needs a document type, and refusing one before parsing
        # keeps entity-expansion input away from the standard-library parser.
        return problems + ["%s: contains a DOCTYPE or ENTITY declaration" % name]
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        return problems + ["%s: not well-formed XML: %s" % (name, error)]
    if "<script" in lowered:
        problems.append("%s: contains a <script element" % name)
    if "foreignobject" in lowered:
        problems.append("%s: contains foreignObject" % name)
    if not root.tag.endswith("}svg") and root.tag != "svg":
        problems.append("%s: the root element is not <svg>" % name)
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].lower() if isinstance(element.tag, str) else ""
        if tag in ("script", "foreignobject"):
            problems.append("%s: contains a <%s> element" % (name, tag))
        for key, value in element.attrib.items():
            local = key.rsplit("}", 1)[-1].lower()
            if local in ("href", "src") and not value.strip().startswith("#"):
                problems.append("%s: external reference %s=%r" % (name, local, value))
            if local.startswith("on"):
                problems.append("%s: event handler attribute %s" % (name, local))
            for url in CSS_URL_RE.findall(value):
                if not url.startswith("#"):
                    problems.append("%s: external url() in %s: %r" % (name, local, url))
        for url in CSS_URL_RE.findall(element.text or ""):
            if not url.startswith("#"):
                problems.append("%s: external url() in <%s>: %r" % (name, tag, url))
        if tag == "style" and "@import" in (element.text or "").lower():
            problems.append("%s: @import in a <style> element" % name)
    return problems


class DocsLinkTests(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        cls.files = repo_files()
        cls.known = {rel(p) for p in cls.files}
        cls.markdown = [p for p in cls.files if p.suffix.lower() == ".md"]
        cls.svgs = [p for p in cls.files if p.suffix.lower() == ".svg"]
        cls._anchors = {}

    def anchors_of(self, relative):
        if relative not in self._anchors:
            path = ROOT / relative
            self._anchors[relative] = (
                heading_anchors(path.read_text(encoding="utf-8")) if path.is_file() else None
            )
        return self._anchors[relative]

    def exists(self, relative):
        # A file must be one the package holds, not merely one on this disk:
        # a link to an ignored or untracked-and-ignored file breaks on GitHub.
        if relative in self.known:
            return True
        return relative in ("", ".") or any(k.startswith(relative.rstrip("/") + "/") for k in self.known)

    def test_slug_rules_match_github(self):
        cases = {
            "Quick start": "quick-start",
            "Your CLAUDE.md": "your-claudemd",
            "`tasks/CONTINUITY.md`": "taskscontinuitymd",
            "3. A working session from start to finish": "3-a-working-session-from-start-to-finish",
            "The installer stops with CONFLICT (exit code 3)": "the-installer-stops-with-conflict-exit-code-3",
            "Status, update and uninstall": "status-update-and-uninstall",
            "Optional personal preferences file": "optional-personal-preferences-file",
            "The person's CLAUDE.md": "the-persons-claudemd",
            "A [link](other.md) in a heading": "a-link-in-a-heading",
            "snake_case stays": "snake_case-stays",
        }
        for heading, slug in cases.items():
            self.assertEqual(github_slug(heading), slug, heading)
        text = "# One\n\n## Same\n\n```\n# not a heading\n```\n\n## Same\n"
        self.assertEqual(heading_anchors(text), {"one", "same", "same-1"})

    def test_checker_detects_broken_links_and_anchors(self):
        # Positive control: the checks below prove nothing if the checker
        # would accept anything.
        text = "\n".join(
            [
                "# Title",
                "[ok](other.md#there) [ok](#title) ![ok](img/a.svg) [web](https://example.com/x#y)",
                "[missing](gone.md) [bad anchor](other.md#nowhere) [bad local](#nope)",
                '<img src="img/none.svg" alt=""> [out](../outside.md)',
                "`[in code](gone-too.md)`",
                "```",
                "[in a fence](gone-three.md)",
                "```",
            ]
        )
        anchors = {"docs/a.md": heading_anchors(text), "docs/other.md": {"there"}}
        present = {"docs/a.md", "docs/other.md", "docs/img/a.svg"}
        problems = link_problems("docs/a.md", text, anchors.get, present.__contains__)
        self.assertEqual(len(problems), 5, problems)
        joined = "\n".join(problems)
        for expected in ("gone.md", "other.md#nowhere", "#nope", "img/none.svg", "../outside.md"):
            self.assertIn(expected, joined)
        for unexpected in ("gone-too.md", "gone-three.md", "example.com"):
            self.assertNotIn(unexpected, joined)

    def test_relative_links_and_images_resolve(self):
        self.assertIn(ROOT / "README.md", self.markdown, "README.md is not among the scanned files")
        self.assertTrue(
            any(rel(p).startswith("docs/") for p in self.markdown), "no docs/*.md file is among the scanned files"
        )
        problems = []
        checked = 0
        for path in self.markdown:
            text = path.read_text(encoding="utf-8")
            checked += sum(1 for _ in link_targets(text))
            # Anchors are the business of the next test: here only the files.
            problems += link_problems(rel(path), text, lambda relative: None, self.exists)
        self.assertGreater(checked, 50, "suspiciously few links were found: the extraction may be broken")
        self.assertEqual(problems, [])

    def test_anchors_match_headings(self):
        problems = []
        anchored = 0
        for path in self.markdown:
            text = path.read_text(encoding="utf-8")
            anchored += sum(1 for _, target in link_targets(text) if "#" in target and not SCHEME_RE.match(target))
            found = link_problems(rel(path), text, self.anchors_of, lambda relative: True)
            problems += [p for p in found if "no heading for the anchor" in p]
        self.assertGreater(anchored, 20, "suspiciously few anchors were found: the extraction may be broken")
        self.assertEqual(problems, [])

    def test_svg_images_are_safe_and_small(self):
        self.assertIn(ROOT / "docs/assets/banner.svg", self.svgs, "the banner is not among the scanned files")
        good = b'<svg xmlns="http://www.w3.org/2000/svg"><path marker-end="url(#m)"/><use href="#m"/></svg>'
        self.assertEqual(svg_problems("good", good), [])
        bad_cases = (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><image href="https://example.com/a.png"/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink"><use x:href="a.svg#b"/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><rect fill="url(https://example.com/p)"/></svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg"><rect></svg>',
            b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg">&a;</svg>',
            b'<svg xmlns="http://www.w3.org/2000/svg">' + b" " * SVG_MAX_BYTES + b"</svg>",
        )
        for data in bad_cases:
            self.assertTrue(svg_problems("bad", data), "accepted: %r" % data[:90])
        problems = []
        for path in self.svgs:
            problems += svg_problems(rel(path), path.read_bytes())
        self.assertEqual(problems, [])

    def test_readme_offers_quick_start_on_first_screen(self):
        lines = (ROOT / "README.md").read_text(encoding="utf-8").split("\n")
        found = [
            number
            for number, line in prose_lines("\n".join(lines))
            if HEADING_RE.match(line) and github_slug(HEADING_RE.match(line).group(2)) == "quick-start"
        ]
        self.assertTrue(found, 'README.md has no "Quick start" heading')
        self.assertLessEqual(
            found[0], QUICK_START_MAX_LINE, "the Quick start of README.md starts at line %d" % found[0]
        )


if __name__ == "__main__":
    unittest.main()
