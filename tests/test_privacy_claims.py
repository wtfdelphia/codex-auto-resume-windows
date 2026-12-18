"""What the documentation is allowed to promise about the network.

Until v0.5.2 this project genuinely made no outbound request, and the documentation said
so in the strongest possible terms - "no network calls of its own", "Nothing leaves your
machine", "Third parties: none", "The tool itself does not contact GitHub". Then v0.5.2
made the Codex plugin the recommended way in, and the plugin installs the product by
downloading its release. Every one of those sentences became false on the same day, in
five files, in two languages, and nothing noticed.

So the rules are checked here rather than remembered. Two kinds:

* The **code property** the promise rests on: the recovery runtime imports no networking
  module, and exactly one shipped file reaches the network. If that ever stops being true
  the documentation is wrong no matter how carefully it is worded, so it is asserted first.
* The **wording**: an absolute claim about the network has to carry its qualifier close
  enough that a reader meets both at once. These are deliberately shape-based - a phrase
  plus a nearby qualifier - rather than exact strings, because an exact-string test would
  fail on a rewrite that is still true and pass on a rewrite that is not.
"""
from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

import srcscan  # noqa: E402
import languages  # noqa: E402

# Modules that could open a socket. `urllib.parse` is pure string handling and is fine;
# anything that could actually connect is not.
NETWORKING = re.compile(
    r"^\s*(?:import|from)\s+"
    r"(socket|ssl|http|httplib|urllib\.request|urllib\.error|requests|httpx|aiohttp|"
    r"ftplib|smtplib|poplib|imaplib|telnetlib|xmlrpc|webbrowser|asyncio\.streams)\b",
    re.MULTILINE)

# The paths under advanced/src/ that may import a networking module, each a folder ending in "/" or one file - the one
# place the advanced edition's network code is allowed (v0.6.19, plans/v0619-design/D-groundwork.md section 4): the
# courier's package (plans/v0619-design/D-courier.md), the advanced edition's only network code, whose commit changed
# docs/SECURITY.md and docs/PRIVACY.md with it. The standard archive's scan - src/ and scripts/ - never gains an entry.
ADVANCED_NETWORK_MODULES = frozenset({"advanced/src/codex_auto_resume_advanced/courier/"})
# The shipped files that reach the network, beside the bootstrap: in the courier's package, those that import a
# networking module or the courier's own request function (`from . import http`) - the request itself, the channels a
# notice is pushed on, and the status page's reading.
COURIER = "advanced/src/codex_auto_resume_advanced/courier/"
COURIER_REACHING = frozenset({COURIER + "http.py", COURIER + "channels.py", COURIER + "feed.py",
                              # v0.6.22: the loopback API, the one file that listens (test_only_the_api_listens), and
                              # Telegram's long poll.
                              COURIER + "api.py", COURIER + "telegram.py",
                              # v0.6.23: python.org's list of releases and its package, after a press on python_choice's card.
                              COURIER + "pythonorg.py"})
COURIER_IMPORT = re.compile(r"^\s*from \. import (?:[a-z_]+, )*http\b", re.MULTILINE)
# The hosts the courier names, each only in its package: Telegram's bot API and OpenAI's status page. The hosts a
# person types for ntfy, a webhook or e-mail are theirs, never named in a shipped file.
COURIER_HOSTS = re.compile(r"^https://(?:api\.telegram\.org/bot|status\.openai\.com/api/v2/summary\.json$)"
                           # v0.6.22: the loopback web view's own address, formed where it is served from.
                           r"|^http://%s:%d/$")
# Read by the URL test since it reads every shipped tree (audit4 D4, E7), and found there on 2026-11-23:
# - the window's and the setup program's manifests (gui/app.manifest, build/setup/setup.manifest) name the XML namespaces
#   of Windows' settings by their http:// names. A namespace is a name Windows compares; nothing fetches it.
#   The watcher host's manifest (gui/host.manifest, seat memfix2 for v0.6.27-beta.8) names the 2020 one for its heapType,
#   the segment heap that hands back the memory a tick's reads used; it too is a name, compared and never fetched.
MANIFEST_NAMESPACE = re.compile(r"^http://schemas\.microsoft\.com/SMI/20(?:05|16|20)/WindowsSettings$")
# - the advanced page's example of the loopback web view (advanced/gui/AdvancedExamples.cs) shows the address the view is
#   served at, as text in a drawn example: this PC's loopback and a private LAN address. Nothing connects to them.
EXAMPLE_ADDRESSES_IN = "advanced/gui/AdvancedExamples.cs"
EXAMPLE_ADDRESSES = re.compile(r"^http://(?:127\.0\.0\.1|192\.168\.0\.2):47615/$")
# What listens, in any shipped language: a socket's own calls, the standard library's servers, .NET's listeners. Python's
# `bind` and `listen` are looked for as calls on something, so a word in a sentence is not one.
LISTENING = re.compile(r"\.listen\(|\.bind\(\(|\bsocket\.socket\(|\b(?:Threading)?HTTPServer\b|\bTCPServer\b|\bUDPServer\b"
                       r"|\bTcpListener\b|\bHttpListener\b|\bSocket\.Bind\b|\bcreate_server\b|\bstart_server\b")
# The one file that may: the loopback API (courier/api.py), while local_api stands on.
LISTENS = frozenset({COURIER + "api.py"})


def network_allowed(relative: str) -> bool:
    """Whether `relative` (a repository path with forward slashes) is one ADVANCED_NETWORK_MODULES allows."""
    return relative.startswith("advanced/src/") and any(
        relative == allowed or (allowed.endswith("/") and relative.startswith(allowed))
        for allowed in ADVANCED_NETWORK_MODULES)


# The PowerShell verbs that would reach the network - and the .NET request the bootstrap's streamed download makes.
PS_NETWORK = re.compile(
    r"Invoke-WebRequest|Invoke-RestMethod|System\.Net\.WebClient|DownloadFile|"
    r"DownloadString|Start-BitsTransfer|\bcurl\b|\bwget\b|HttpWebRequest|WebRequest\]::Create", re.IGNORECASE)

# Claims that are only true of the recovery runtime, never of the whole product.
ABSOLUTES = (
    re.compile(r"no network calls? of its own", re.I),
    re.compile(r"nothing leaves your (?:machine|computer|PC)", re.I),
    re.compile(r"no network access from this code", re.I),
    re.compile(r"does not contact GitHub", re.I),
    re.compile(r"no (?:outbound|external) (?:network )?requests?\b", re.I),
    re.compile(r"third[- ]part(?:y|ies)\s*:?\s*none", re.I),
)

# A qualifier that makes such a sentence honest: it either scopes the claim to the part
# that really has the property, or admits the download.
QUALIFIERS = re.compile(
    r"watcher|recovery runtime|the installed tool|src/|scripts/\*?\.py|"
    r"python (?:source|code)|github|download|install|setup|bootstrap|"
    r"워처|복구 런타임|설치|내려받",   # ko: watcher, recovery runtime, install, download
    re.I)

def generated_ko_branch() -> bool:
    """Whether this checkout is the generated `ko` branch.

    There, every document below holds Korean under an English filename, so a test that
    greps them for English prose is asking the wrong tree a question the right one
    already answers - `tests/test_korean.py` makes the equivalent claims about the Korean
    text. Keyed on the marker being *tracked*, because a stray local run of the generator
    leaves an untracked copy behind and that must not excuse anything.
    """
    return languages.generated_ko_branch()


def documents_here(names):
    """The subset of `names` this checkout is meant to have.

    On the generated `ko` branch each Korean source has been written over its English
    sibling and then removed - the English name resolves, and it is the Korean text - and
    main is English only. So a `.ko.md` name is dropped on those two, and nowhere else. Any
    other name that is not here is an error: this used to drop whatever it could not find,
    which would have let a deleted document leave every check below without a word.
    """
    korean_absent = languages.generated_ko_branch() or languages.english_only()
    kept = []
    for name in names:
        if name.endswith(".ko.md") and korean_absent:
            continue
        if not (ROOT / name).is_file():
            raise AssertionError("%s is named for the privacy checks and is not here" % name)
        kept.append(name)
    return tuple(kept)


DOCS = documents_here((
    "README.md", "README.ko.md", "docs/PRIVACY.md", "docs/SECURITY.md", "docs/SECURITY.ko.md",
    "docs/SUPPORT.md", "docs/CONTRIBUTING.md", "docs/CONTRIBUTORS.ko.md",
    "docs/PLUGIN.md", "docs/BRAND.md", "docs/COMPARISON.md",
    "docs/COMPARISON.ko.md", "docs/DEVELOPMENT.ko.md", "docs/GUIDE.md", "docs/GUIDE.ko.md",
    "docs/EDITIONS.md", "docs/EDITIONS.ko.md", "docs/STANDARDS.md", "docs/STANDARDS.ko.md",
    "skills/codex-auto-resume/SKILL.md"))

# The changelog is a record of what past releases did and must not be rewritten to match
# today; docs/DEVELOPMENT.md is the same, a history rather than a description.
HISTORICAL = ("docs/CHANGELOG.md", "docs/DEVELOPMENT.md")


def tracked(pattern: str):
    listing = subprocess.run(["git", "-C", str(ROOT), "ls-files", pattern],
                             capture_output=True, text=True, encoding="utf-8").stdout
    return [ROOT / name for name in listing.split() if (ROOT / name).is_file()]


class CodePropertyTests(unittest.TestCase):
    """The facts the wording depends on. If these change, the wording has to."""

    def test_the_recovery_runtime_imports_no_networking_module(self):
        """The advanced edition's package as well (advanced/src/, shipped beside core in its archive), but for its
        courier (ADVANCED_NETWORK_MODULES): SECURITY.md and PRIVACY.md say the courier is its only network code, and
        this is what makes that so. Its compatibility report reaches GitHub only by delegation - it asks gh, the GitHub
        CLI the person installed, which is not this product's code (test_only_the_report_starts_gh_and_only_for_github_com)."""
        offenders = []
        for path in tracked("src/*") + tracked("scripts/*.py") + tracked("advanced/src/*"):
            if path.suffix != ".py" or network_allowed(str(path.relative_to(ROOT)).replace("\\", "/")):
                continue
            for match in NETWORKING.finditer(path.read_text(encoding="utf-8")):
                offenders.append("%s: %s" % (path.relative_to(ROOT), match.group().strip()))
        self.assertEqual(offenders, [], "the watcher would now be able to open a connection")

    def test_exactly_one_shipped_file_reaches_the_network(self):
        """Exactly one in the standard edition, the bootstrap; and, in the advanced edition from v0.6.20, the
        courier's files that send beside it (COURIER_REACHING). The name stays as FEATURE_MATRIX cites it."""
        # build/ is developer-only and excluded from the release payload, so it may
        # download the pinned interpreter. Everything that ships may not, except the
        # bootstrap - which is the whole point of the bootstrap - and, in the advanced
        # edition, the courier's files that send (COURIER_REACHING, v0.6.20).
        reaching = set()
        for path in (tracked("scripts/*") + tracked("build/install/*") + tracked("src/*") + tracked("gui/*")
                     + tracked("advanced/src/*") + tracked("advanced/gui/*")):
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            relative = str(path.relative_to(ROOT)).replace("\\", "/")
            if network_allowed(relative):
                if path.suffix == ".py" and (NETWORKING.search(text) or COURIER_IMPORT.search(text)):
                    reaching.add(relative)
            elif PS_NETWORK.search(text):
                reaching.add(relative)
        self.assertEqual(reaching, {"scripts/bootstrap.ps1"} | set(COURIER_REACHING),
                         "the set of files that reach the network has changed")

    def test_only_the_api_listens(self):
        """B14 for the standard edition - nothing listens - and, in the advanced edition, one file (v0.6.22): the
        loopback API. SECURITY.md says so, and fails here the day a second file opens a listening socket."""
        listening = set()
        for path in (tracked("scripts/*") + tracked("build/install/*") + tracked("src/*") + tracked("gui/*")
                     + tracked("advanced/src/*") + tracked("advanced/gui/*")):
            if path.suffix.lower() not in (".py", ".ps1", ".psm1", ".cs", ".cmd", ".bat"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if LISTENING.search(text):
                listening.add(str(path.relative_to(ROOT)).replace("\\", "/"))
        self.assertEqual(listening, set(LISTENS), "the set of shipped files that can listen has changed")

    def test_only_the_report_starts_gh_and_only_for_github_com(self):
        """The advanced edition's compatibility report is the one thing that asks the network for anything
        beyond the install script, and it does so through gh, the GitHub CLI the person installed: the
        shipped code that names gh.exe is exactly report/github.py, and every host it names to gh -
        each --hostname, written out or as its HOST - is github.com. (A statement a person reads may
        name gh.exe; only code can start it.)"""
        naming, hosts = set(), set()
        for path in (tracked("scripts/*") + tracked("build/install/*") + tracked("src/*") + tracked("gui/*")
                     + tracked("advanced/src/*") + tracked("advanced/gui/*")):
            if path.suffix.lower() not in (".py", ".ps1", ".psm1", ".cs", ".cmd", ".bat"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if re.search(r"\bgh\.exe\b", text):
                naming.add(str(path.relative_to(ROOT)).replace("\\", "/"))
            constants = dict(re.findall(r'(?m)^([A-Z_]+) = "([^"]*)"', text))
            for named in re.findall(r"""--hostname["']?(?:,\s*|\s+)["']?([A-Za-z0-9_.-]+)""", text):
                hosts.add(constants.get(named, named))
        self.assertEqual(naming, {"advanced/src/codex_auto_resume_advanced/report/github.py"},
                         "the set of shipped files that start gh has changed")
        self.assertEqual(hosts, {"github.com"}, "gh is asked about a host other than github.com")

    def test_there_is_no_analytics_or_telemetry_endpoint(self):
        # Any host that is not GitHub's release infrastructure, in anything that ships.
        # chatgpt.com is here because the runtime *pins* it: every `codex` invocation
        # passes `chatgpt_base_url="https://chatgpt.com/backend-api/"` so a hostile local
        # config cannot redirect the queue call elsewhere. It is a constant handed to the
        # official binary, not a host this code connects to.
        # api.github.com is here for two addresses alone, both this repository's list of releases:
        # `releases?per_page=10`, which the update check reads for a newer pre-release (v0.6.11), and
        # `releases?per_page=30&page={page}`, which Install another version... reads page by page for
        # the versions a person may pick (v0.6.12). Any other use of that host is still a host nobody
        # expected.
        allowed = re.compile(r"^https://(?:github\.com|[a-z-]+\.githubusercontent\.com|"
                             r"api\.github\.com/repos/songyb111-gachon/codex-auto-resume-windows/releases\?per_page=10$|"
                             r"api\.github\.com/repos/songyb111-gachon/codex-auto-resume-windows/releases"
                             r"\?per_page=30&page=\{page\}$|"
                             r"chatgpt\.com/backend-api/|"
                             r"www\.python\.org|agent-plugins\.org|schemas\.microsoft\.com|"
                             r"docs\.microsoft\.com|learn\.microsoft\.com)/?", re.I)
        # Every tree that ships or is compiled into what ships (audit4 D4, E7): the bare-host test's own set, so the two
        # read the same files - the window's and the setup program's sources, the skills, .codex-plugin/, .agents/ and
        # the plugin's .mcp.json among them - and the api.github.com pin below holds over all of them.
        from test_privacy_bare_hosts import shipped_files
        offenders, api = [], set()
        for path in shipped_files():
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            name = str(path.relative_to(ROOT)).replace("\\", "/")
            courier = name.startswith(COURIER)
            for url in re.findall(r"https?://[^\s\"'`)\]]+", text):
                if (not allowed.match(url) and not (courier and COURIER_HOSTS.match(url))
                        and not MANIFEST_NAMESPACE.match(url)
                        and not (name == EXAMPLE_ADDRESSES_IN and EXAMPLE_ADDRESSES.match(url))):
                    offenders.append("%s: %s" % (path.relative_to(ROOT), url))
                if url.startswith("https://api.github.com"):
                    api.add(url)
        self.assertEqual(offenders, [], "a shipped file names a host we do not expect")
        self.assertEqual(api, {"https://api.github.com/repos/songyb111-gachon/codex-auto-resume-windows/releases"
                               "?per_page=10",
                               "https://api.github.com/repos/songyb111-gachon/codex-auto-resume-windows/releases"
                               "?per_page=30&page={page}"},
                         "api.github.com is named for exactly the two addresses of the list of releases")


    def test_the_runtime_disables_codex_own_telemetry_when_it_drives_it(self):
        """Not our telemetry - Codex's, on the invocations we make.

        Every `codex` subprocess is started with analytics and every OpenTelemetry
        exporter switched off, user-prompt logging off, and the ChatGPT base URL pinned
        to the official one so a local config cannot point our queue call somewhere
        else. It is a small thing that would be easy to drop in a refactor and hard to
        notice missing.
        """
        # The environment every `codex` subprocess is started with, wherever the adapter was
        # written: `windows.py` is a front since v0.6.10-alpha and holds no code, so reading it
        # by name would have held this to eleven lines of imports while passing.
        text = "\n".join(srcscan.read(path) for path in srcscan.package_files())
        for required in ('OTEL_SDK_DISABLED', 'analytics.enabled=false',
                         'otel.exporter="none"', 'otel.log_user_prompt=false',
                         'chatgpt_base_url="https://chatgpt.com/backend-api/"'):
            self.assertIn(required, text, required)


class WordingTests(unittest.TestCase):
    def setUp(self):
        if generated_ko_branch():
            raise unittest.SkipTest("the generated ko branch; the Korean claims are "
                                    "asserted in tests/test_korean.py")

    def documents(self):
        for name in DOCS:
            path = ROOT / name
            if path.is_file():
                yield name, path.read_text(encoding="utf-8")

    def test_no_absolute_network_claim_stands_unqualified(self):
        offenders = []
        for name, text in self.documents():
            lines = text.splitlines()
            for index, line in enumerate(lines):
                for pattern in ABSOLUTES:
                    if not pattern.search(line):
                        continue
                    # The qualifier may be on the line itself or immediately around it:
                    # a reader meets a sentence, not a line.
                    window = " ".join(lines[max(0, index - 2):index + 3])
                    if not QUALIFIERS.search(window):
                        offenders.append("%s:%d: %s" % (name, index + 1, line.strip()[:90]))
        self.assertEqual(offenders, [],
                         "an absolute network claim with no nearby qualifier")

    def test_privacy_separates_the_runtime_from_the_install(self):
        text = (ROOT / "docs" / "PRIVACY.md").read_text(encoding="utf-8")
        self.assertRegex(text, r"(?i)github", "PRIVACY.md must name GitHub")
        self.assertRegex(text, r"(?i)(?:download|fetch)", "PRIVACY.md must say a download happens")
        # The claim that survives, and must: nothing is uploaded.
        self.assertRegex(text, r"(?i)no telemetry")

    def test_privacy_does_not_claim_there_are_no_third_parties(self):
        text = (ROOT / "docs" / "PRIVACY.md").read_text(encoding="utf-8")
        section = re.search(r"##\s*Third parties(.*?)(?:\n##|\Z)", text, re.S)
        self.assertIsNotNone(section, "PRIVACY.md lost its Third parties section")
        body = section.group(1)
        self.assertRegex(body, r"(?i)github",
                         "the Third parties section must name GitHub, because the "
                         "installer contacts it")
        self.assertNotRegex(body.strip(), r"(?i)^\**none\**\.",
                            "the Third parties section must not open with None")

    def test_the_readme_summary_row_admits_the_download(self):
        for name in documents_here(("README.md", "README.ko.md")):
            text = (ROOT / name).read_text(encoding="utf-8")
            row = [line for line in text.splitlines()
                   if line.startswith("|") and re.search(r"(?i)telemetry|텔레메트리", line)]
            self.assertTrue(row, "%s has no privacy row in its summary table" % name)
            self.assertRegex(row[0], r"(?i)github",
                             "%s's privacy row must admit the download" % name)
            # Naming GitHub for the update check alone passed this while the row had
            # lost the download itself, when the README was shortened.
            self.assertRegex(row[0], r"(?i)download|내려받",
                             "%s's privacy row must say setup downloads from GitHub" % name)

    def test_every_privacy_summary_names_the_list_the_update_check_reads(self):
        """From v0.6.11 the same press of Check for updates makes a second request: to api.github.com, for this
        repository's list of releases, where a newer pre-release is found. The README's summary row and what
        Codex tells people (the skill) said only that it asks GitHub which release is newest."""
        for name in documents_here(("README.md", "README.ko.md", "docs/GUIDE.md", "docs/GUIDE.ko.md")):
            with self.subTest(name):
                text = (ROOT / name).read_text(encoding="utf-8")
                row = [line for line in text.splitlines()
                       if line.startswith("|") and re.search(r"(?i)telemetry|텔레메트리", line)]
                self.assertTrue(row, "%s has no privacy row in its summary table" % name)
                self.assertIn("api.github.com", row[0], "%s's privacy row names one request of two" % name)
        skill = (ROOT / "skills" / "codex-auto-resume" / "SKILL.md").read_text(encoding="utf-8")
        start = skill.index("- Its own runtime has no network code")
        passage = re.split(r"\n(?:- |\n)", skill[start + 2:], maxsplit=1)[0]
        self.assertIn("which release is newest", passage)
        self.assertIn("api.github.com", passage, "the skill tells Codex of one request of two")

    def test_every_privacy_summary_names_the_version_picker(self):
        """From v0.6.12 Install another version... reads the whole list of releases on api.github.com,
        paged, when it is opened and again on a confirmed pick, and downloads the version picked. A summary
        row that named only Check for updates would leave that read unsaid, so each row names the picker
        by its button's words in the document's language, and so does what Codex tells people (the skill)."""
        for name in documents_here(("README.md", "README.ko.md", "docs/GUIDE.md", "docs/GUIDE.ko.md")):
            with self.subTest(name):
                text = (ROOT / name).read_text(encoding="utf-8")
                row = [line for line in text.splitlines()
                       if line.startswith("|") and re.search(r"(?i)telemetry|텔레메트리", line)]
                self.assertTrue(row, "%s has no privacy row in its summary table" % name)
                words = "다른 버전 설치" if name.endswith(".ko.md") else "Install another version"
                self.assertIn(words, row[0], "%s's privacy row leaves the version picker's list unsaid" % name)
        skill = (ROOT / "skills" / "codex-auto-resume" / "SKILL.md").read_text(encoding="utf-8")
        start = skill.index("- Its own runtime has no network code")
        passage = re.split(r"\n(?:- |\n)", skill[start + 2:], maxsplit=1)[0]
        self.assertIn("Install another version", passage, "the skill tells Codex of the update check alone")

    def test_no_released_version_has_lost_its_changelog_section(self):
        """A guard against over-correcting.

        The rule above is about current-facing prose. The changelog is the opposite: a
        record of what each release actually did, which stays true by *not* being
        updated. The failure mode worth catching is someone sweeping the tree for a
        retired phrase and deleting history along with it, so this asserts the history
        is still there rather than asserting anything about its wording.

        The floor below is spelled out rather than read from `git tag`, because CI checks
        out without tags and a test that quietly passes on an empty list guards nothing.
        Append to it when a version ships; the current version is checked separately, by
        tests/test_plugin.py.
        """
        shipped = ("v0.1.0", "v0.2.0", "v0.3.0", "v0.3.1", "v0.3.2",
                   "v0.4.0", "v0.4.1", "v0.5.0", "v0.5.1", "v0.5.2", "v0.5.3", "v0.5.4", "v0.5.5",
                   "v0.5.6", "v0.5.7", "v0.6.0", "v0.6.1", "v0.6.2", "v0.6.3", "v0.6.4", "v0.6.5",
                   "v0.6.6", "v0.6.7", "v0.6.8", "v0.6.9", "v0.6.10", "v0.6.11", "v0.6.12",
                   "v0.6.13", "v0.6.14", "v0.6.15", "v0.6.16", "v0.6.17", "v0.6.18", "v0.6.19-beta", "v0.6.19-beta.2", "v0.6.19-beta.3", "v0.6.19-beta.4", "v0.6.19", "v0.6.20-beta", "v0.6.20-beta.2", "v0.6.20-beta.3", "v0.6.20-beta.4", "v0.6.20", "v0.6.21", "v0.6.22-beta", "v0.6.22-beta.2", "v0.6.22", "v0.6.23-beta", "v0.6.23-beta.2", "v0.6.23", "v0.6.24-beta", "v0.6.24-beta.2", "v0.6.24", "v0.6.25", "v0.6.26-beta", "v0.6.26-beta.2", "v0.6.26", "v0.6.27-alpha", "v0.6.27-beta", "v0.6.27-beta.2", "v0.6.27-beta.3", "v0.6.27-beta.4", "v0.6.27-beta.5", "v0.6.27-beta.6",
                   "v0.6.27-beta.7", "v0.6.27-beta.8")
        text = (ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
        missing = [tag for tag in shipped
                   if not re.search(r"^##\s+%s\b" % re.escape(tag), text, re.M)]
        self.assertEqual(missing, [], "the changelog has lost a released version's section")

    def test_the_shipped_list_above_is_not_behind_the_tags(self):
        """Only meaningful where the checkout has tags; skipped where it does not.

        It exists so the hardcoded list cannot silently fall behind: a maintainer who
        tags a release and forgets this file finds out on their own machine rather than
        in a review.

        The version being released is deliberately excluded. Publishing checks out the
        tag, so at that moment the tag exists while the version is still the *current*
        one rather than a past one - and requiring it in a list of history would fail
        the release of every version, which is how this test first earned its keep.

        So is a tag that is not a release: `v0.6.6-alpha` and `v0.6.6-beta` carry two
        builds of v0.6.6 published before it was finished, each kept under a name of its
        own so `v0.6.6` was free for the next. The changelog is a list of releases, and a
        release is tagged vMAJOR.MINOR.PATCH - the same shape `scripts/bootstrap.ps1`
        will accept from the redirect it reads, and nothing else.
        """
        from codex_auto_resume import config
        current = "v" + config.version()
        tags = [tag for tag in
                subprocess.run(["git", "-C", str(ROOT), "tag", "--list", "v*"],
                               capture_output=True, text=True, encoding="utf-8").stdout.split()
                if tag != current and re.fullmatch(r"v\d+\.\d+\.\d+", tag)]
        if not tags:
            self.skipTest("no earlier tags visible in this checkout")
        text = (ROOT / "docs" / "CHANGELOG.md").read_text(encoding="utf-8")
        missing = [tag for tag in tags
                   if not re.search(r"^##\s+%s\b" % re.escape(tag), text, re.M)]
        self.assertEqual(missing, [], "a tagged release has no changelog section")
        source = Path(__file__).read_text(encoding="utf-8")
        unlisted = [tag for tag in tags if '"%s"' % tag not in source]
        self.assertEqual(unlisted, [], "add these to `shipped` in the test above")


if __name__ == "__main__":
    unittest.main()
