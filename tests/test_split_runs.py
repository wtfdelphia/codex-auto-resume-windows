"""The suite in parts is the suite: scripts/test_parts.py, and the workflows that run it.

The maintainer asked for the suite to run in parts wherever it runs (2026-09-28), on one condition: the same
result a whole run gives. What is held here:

* DiscoveredSuiteTests - for every suite and every part count a workflow uses, the parts together are
  exactly the tests `unittest discover` finds, each once, and a part loads its files in discover's order.
  Loaded in fresh interpreters: importing every test module into this one would put other files' import
  side effects into whichever part runs this test, which is the kind of sharing the split must not have.
* DealTests - the deal is a partition, the same every time, and balanced by the recorded durations.
* LaneDurationsTests - each lane is dealt by its own seconds, then by the figure for every lane, then
  round-robin; a recorded run writes its own lane; and each lane's parts come out about even.
* SecondsFileTests - --seconds writes a run's seconds to a file of their own and leaves the durations as
  they are; --merge-seconds takes such files, a folder of them as `gh run download` leaves one, into the
  durations exactly as --record-durations takes the same seconds, and refuses what is not one.
* WorkerTests - a real worker on a small suite records each test id's outcome as unittest reports it, and
  the whole run - `unittest discover` itself, the run the parts are compared with - records the same.
* PartTests - every suite of a part runs, and the part fails after the last if any of them failed.
* CompareTests - a part run alone is held to a whole run on its own files, and a difference in parts run
  at once names its part and the run that checks it alone.
* LaneTests - what each lane runs, and with what on the path.
* HeldTests - --held: every test id the old Python-core lanes ran, held with its edition on its tree by a
  kept job, or a finding (the side-by-side proof of the Rust gate, seat gate).
* WorkflowPartsTests - test.yml and release.yml run every part of every lane they run on the Python core,
  a dev run fits GitHub's jobs at once, and what a job checks once still runs once.
* MainTreeTests - test.yml's `rest` runs the release lane's files no Rust job runs on main's tree too,
  with every Korean source taken off, as main and the release will hold it (rust.yml's main view runs
  the rest of main's tree on the Rust core: tests/test_rust_lanes.py MainViewTests).
* WorkflowSecondsTests - every job of test.yml that runs a part keeps that part's seconds as an artifact,
  failed or not, under a name no other job of the run has, with the read access the workflow has, and
  its outcomes apart from them.

The comparison of a whole run with a parallel one, test id by test id, is in CONTRIBUTING.md; it takes
as long as the suite, so it is a command rather than a test. It was made on both editions' lanes.
tests/data/durations.json holds each lane's seconds on GitHub's runners; its `about` names the runs they
came from. They were read from CI's job logs, where a test with a docstring was credited to the file after
it; every part CI runs now keeps its own seconds, as the runner measured them, for --merge-seconds.
"""
from __future__ import annotations

import importlib.util
import itertools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import languages  # noqa: E402

WORKFLOWS = ROOT / ".github" / "workflows"
RUNNER = ROOT / "scripts" / "test_parts.py"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _runner():
    spec = importlib.util.spec_from_file_location("test_parts_under_test", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


parts = _runner()


def _rust_lanes():
    """tests/rustdiff/rust_lanes.py, which gives release.yml's `test` job its files (--release-rest)."""
    found = sys.modules.get("rust_lanes_for_split_runs")
    if found is None:
        spec = importlib.util.spec_from_file_location("rust_lanes_for_split_runs",
                                                      ROOT / "tests" / "rustdiff" / "rust_lanes.py")
        found = importlib.util.module_from_spec(spec)
        sys.modules["rust_lanes_for_split_runs"] = found
        spec.loader.exec_module(found)
    return found


def workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def job(source: str, name: str) -> str:
    start = re.search(r"(?m)^  %s:\s*$" % re.escape(name), source)
    if not start:
        raise AssertionError("job %s not found" % name)
    rest = source[start.end():]
    end = re.search(r"(?m)^  [A-Za-z0-9_-]+:\s*$", rest)
    return rest[:end.start()] if end else rest


def step(source: str, name: str) -> str:
    start = source.index("- name: %s\n" % name)
    end = source.find("\n      - name:", start)
    return source[start:] if end < 0 else source[start:end]


def exclude_answers(text: str) -> list[list[dict]]:
    """The matrix's `exclude`, as JSON: the answer for a quick run and the one for the others (or the one answer there
    is). A matrix with no `exclude` has one answer that drops nothing."""
    found = re.search(r"(?m)^\s*exclude: '(.+)'\s*$", text)
    if not found:
        return [[]]
    return [json.loads(answer) for answer in re.findall(r"''(\[.*?\])''", found.group(1))]


def matrix_axis(text: str, key: str) -> list[str]:
    listed = re.search(r"(?m)^        %s: \[([^\]]+)\]\s*$" % re.escape(key), text)
    if not listed:
        raise AssertionError("the matrix has no %s axis" % key)
    return [value.strip().strip('"') for value in listed.group(1).split(",")]


def matrix_jobs(text: str, quick: bool = False) -> list[dict]:
    """The jobs test.yml's test job makes from its axes less its `exclude` - an entry drops a job when every key it
    names matches - for a quick run (workflow_dispatch input `quick`) or any other, each as {key: value as text}."""
    answers = exclude_answers(text)
    dropped = answers[0] if quick or len(answers) == 1 else answers[1]
    keys = ("python-version", "edition", "part")
    jobs = [dict(zip(keys, values)) for values in itertools.product(*(matrix_axis(text, key) for key in keys))]
    return [job_ for job_ in jobs
            if not any(all(str(entry[key]) == job_[key] for key in entry) for entry in dropped)]


def evaluate(expression: str, values: dict) -> str:
    """A GitHub expression of `matrix.<key>`, string literals, ==, &&, || and parentheses, for one job's values: what
    test.yml's PARTS and WINDOW_MODULES say for it. `a && b` is b when a is true, else a; `a || b` is a when a is true,
    else b; an empty string and false are false."""
    tokens = re.findall(r"\(|\)|&&|\|\||==|'[^']*'|matrix\.[a-z-]+|\S", expression)
    position = [0]

    def take(expected=None):
        token = tokens[position[0]] if position[0] < len(tokens) else None
        if expected is not None and token != expected:
            raise AssertionError("%r is not an expression this reads (at %r)" % (expression, token))
        position[0] += 1
        return token

    def atom():
        token = take()
        if token == "(":
            found = either()
            take(")")
            return found
        if token and token.startswith("'"):
            return token[1:-1]
        if token and token.startswith("matrix."):
            return values[token[len("matrix."):]]
        raise AssertionError("%r is not an expression this reads (at %r)" % (expression, token))

    def compared():
        left = atom()
        if position[0] < len(tokens) and tokens[position[0]] == "==":
            take()
            return str(left).lower() == str(atom()).lower()
        return left

    def both():
        left = compared()
        while position[0] < len(tokens) and tokens[position[0]] == "&&":
            take()
            right = compared()
            left = right if left not in ("", False) else left
        return left

    def either():
        left = both()
        while position[0] < len(tokens) and tokens[position[0]] == "||":
            take()
            right = both()
            left = left if left not in ("", False) else right
        return left

    answer = either()
    if position[0] != len(tokens):
        raise AssertionError("%r has more than this reads" % expression)
    return answer


def env_value(text: str, name: str, values: dict) -> str:
    """An env value of the job's suite step (`NAME: ...`), for one job's matrix values."""
    found = re.search(r"(?m)^\s*%s: (.+?)\s*$" % re.escape(name), text)
    if not found:
        raise AssertionError("no %s" % name)
    plain = re.fullmatch(r'"(\w+)"|(\w+)', found.group(1))
    if plain:
        return plain.group(1) or plain.group(2)
    expression = re.fullmatch(r"\$\{\{ (.+) \}\}", found.group(1))
    if not expression:
        raise AssertionError("%s %s is neither a word nor an expression" % (name, found.group(1)))
    return evaluate(expression.group(1), values)


def first_python(text: str) -> str:
    return matrix_axis(text, "python-version")[0]


def declared_parts(text: str, edition: str | None = None, python: str | None = None) -> int:
    """PARTS in a job, and the matrix's part list, which must be 1..PARTS. A job whose PARTS is one number
    is a whole job's; test.yml's test job gives each edition on each Python its own (an expression of matrix.edition
    and matrix.python-version), so it is asked for an edition - on a Python, by default the first, which runs the whole
    lane - and the parts its jobs have, less those excluded, must be 1..that PARTS."""
    listed = re.search(r"(?m)^\s*part: \[([0-9, ]+)\]\s*$", text)
    count = re.search(r"(?m)^\s*PARTS: (.+?)\s*$", text)
    if not (listed and count):
        raise AssertionError("no part list or no PARTS")
    plain = re.fullmatch(r'"(\d+)"', count.group(1))
    if plain:
        if edition is not None or any(exclude_answers(text)):
            raise AssertionError("one PARTS for every edition, but an edition is named or a part excluded")
        wanted = int(plain.group(1))
        numbers = [int(value) for value in listed.group(1).split(",")]
    else:
        if edition is None:
            raise AssertionError("PARTS %s is not a number, and no edition is named" % count.group(1))
        python = python or first_python(text)
        wanted = int(env_value(text, "PARTS", {"edition": edition, "python-version": python}))
        numbers = [int(job_["part"]) for job_ in matrix_jobs(text)
                   if job_["edition"] == edition and job_["python-version"] == python]
    if numbers != list(range(1, wanted + 1)):
        raise AssertionError("the part list %s, less the parts excluded, is not 1..PARTS=%s%s"
                             % (numbers, wanted, " for %s on %s" % (edition, python) if edition else ""))
    return wanted


def documented_counts() -> set[int]:
    """The part counts CONTRIBUTING.md tells a contributor to run on their own machine."""
    text = (ROOT / "docs" / "CONTRIBUTING.md").read_text(encoding="utf-8")
    return {int(value) for value in re.findall(r"test_parts\.py[^\n`]*?--(?:parallel |part \d+/|parts )(\d+)", text)}


def refreshed_counts() -> dict[str, int]:
    """Each lane's part count durations.yml weighs a refresh by (`--parts standard=N,advanced=N,release=N`)."""
    found = re.search(r"python scripts/test_parts\.py --refresh-seconds [^\n]*? --parts (\S+)", workflow("durations.yml"))
    return {lane: int(count) for lane, count in (item.split("=") for item in found.group(1).split(","))}


def counts_used() -> list[int]:
    """Every part count a workflow uses, every count CONTRIBUTING.md shows, and 1: the whole suite as
    one part. From v0.6.27-beta.3 (seat gate) test.yml runs no Python lane whole, only the release lane's
    rest; the counts durations.yml keeps the standard and advanced tables dealt for still count."""
    tests = workflow("test.yml")
    return sorted({1, declared_parts(job(tests, "rest")), *refreshed_counts().values(),
                   declared_parts(job(workflow("release.yml"), "test")),
                   declared_parts(job(workflow("sync-ko.yml"), "test"))} | documented_counts())


class DiscoveredSuiteTests(unittest.TestCase):
    def test_every_count_used_splits_every_suite_into_exactly_the_discovered_tests(self):
        counts = counts_used()
        self.assertGreater(max(counts), 1)
        self.assertTrue(documented_counts() - {1}, "the counts CONTRIBUTING.md shows are no longer read")
        done = subprocess.run([sys.executable, str(RUNNER), "--check", "--counts", ",".join(map(str, counts))],
                              cwd=str(ROOT), capture_output=True, stdin=subprocess.DEVNULL, timeout=900,
                              creationflags=NO_WINDOW)
        answer = json.loads(done.stdout.decode("utf-8").strip().splitlines()[-1])
        suites = {entry["suite"]: entry for entry in answer["suites"]}
        self.assertEqual(sorted(suites), ["advanced/tests", "tests"], answer)
        for suite, entry in suites.items():
            with self.subTest(suite):
                self.assertNotIn("error", entry, entry.get("error"))
                self.assertGreater(entry["tests"], 100 if suite == "tests" else 10)
                self.assertTrue(entry["unique"], "discover finds one id twice in %s" % suite)
                self.assertTrue(entry["same_order"], "the files loaded one by one are not what discover finds")
                self.assertEqual(entry["wrong"], [])
        self.assertEqual(done.returncode, 0, answer)

    def test_the_files_dealt_are_the_files_discover_imports(self):
        for suite in ("tests", "advanced/tests"):
            with self.subTest(suite):
                listed = sorted(path.name for path in (ROOT / suite).glob("test*.py"))
                self.assertEqual(parts.suite_files(suite), listed)
                self.assertIn("test_split_runs.py", parts.suite_files("tests"))


class DealTests(unittest.TestCase):
    FILES = ["tests/test_%s.py" % letter for letter in "abcdefghij"]

    def test_every_lane_in_every_count_used_is_a_partition(self):
        for lane in parts.LANES:
            files, seconds = parts.lane_files(lane), parts.load_durations(lane)
            for count in counts_used():
                with self.subTest(lane=lane, count=count):
                    dealt = parts.deal(files, count, seconds)
                    self.assertEqual(len(dealt), count)
                    self.assertTrue(all(dealt), "a part with nothing in it")
                    together = [name for part in dealt for name in part]
                    self.assertEqual(sorted(together), sorted(files))
                    self.assertEqual(len(set(together)), len(together))
                    for part in dealt:
                        self.assertEqual(part, [name for name in files if name in part], "a part out of order")

    def test_the_same_files_and_durations_deal_the_same_way(self):
        seconds = {name: float(len(name) % 7) for name in self.FILES}
        first = parts.deal(self.FILES, 3, seconds)
        again = parts.deal(list(reversed(self.FILES)), 3, dict(reversed(list(seconds.items()))))
        self.assertEqual([sorted(part) for part in first], [sorted(part) for part in again])

    def test_the_longest_go_first_to_the_part_with_least(self):
        seconds = {"tests/test_a.py": 10, "tests/test_b.py": 9, "tests/test_c.py": 2, "tests/test_d.py": 1}
        self.assertEqual(parts.deal(sorted(seconds), 2, seconds),
                         [["tests/test_a.py", "tests/test_d.py"], ["tests/test_b.py", "tests/test_c.py"]])

    def test_files_never_measured_count_as_the_median_and_go_to_the_lightest_part(self):
        """Until v0.6.22 they went round-robin from part 1 after the measured ones, whatever each part held."""
        seconds = {"tests/test_a.py": 5}
        self.assertEqual(parts.deal(self.FILES[:5], 2, seconds),
                         [["tests/test_a.py", "tests/test_c.py", "tests/test_e.py"],
                          ["tests/test_b.py", "tests/test_d.py"]])
        # A heavy part 1 gets none of the new files; the median (10) weighs each of them.
        seconds = {"tests/test_a.py": 100, "tests/test_b.py": 10, "tests/test_c.py": 1}
        self.assertEqual(parts.deal(self.FILES[:6], 2, seconds),
                         [["tests/test_a.py"],
                          ["tests/test_b.py", "tests/test_c.py", "tests/test_d.py", "tests/test_e.py",
                           "tests/test_f.py"]])

    def test_no_part_may_be_empty_or_count_below_one(self):
        with self.assertRaises(SystemExit):
            parts.deal(self.FILES[:2], 3, {})
        with self.assertRaises(SystemExit):
            parts.deal(self.FILES, 0, {})

    def test_the_recorded_durations_name_only_files_that_are_there(self):
        document = json.loads(parts.DURATIONS.read_text(encoding="utf-8"))
        present = {name for lane in parts.LANES for name in parts.lane_files(lane)}
        self.assertLessEqual(set(document["seconds"]), present)
        self.assertGreater(len(document["seconds"]), len(present) // 2, "most files were never measured")
        self.assertEqual(sorted(document["lanes"]), sorted(parts.LANES), "a lane with no table of its own")
        for lane, table in document["lanes"].items():
            with self.subTest(lane):
                self.assertLessEqual(set(table), set(parts.lane_files(lane)), "a file the lane does not run")
                self.assertGreater(len(table), len(parts.lane_files(lane)) // 2, "most files were never measured")
                self.assertEqual(parts.seconds_table(table), table, "an entry that is not a number of seconds")

    def test_a_part_is_read_as_k_of_n(self):
        self.assertEqual(parts.parse_part("2/8"), (2, 8))
        for wrong in ("0/4", "5/4", "2", "a/b", ""):
            with self.subTest(wrong), self.assertRaises(Exception):
                parts.parse_part(wrong)


class LaneDurationsTests(unittest.TestCase):
    """Each lane is dealt by its own seconds. One table for every lane - the medians over all of them - left
    the advanced lane's four parts 21 to 41 minutes long on GitHub's runners (dev's CI run 37056482710),
    where the standard lane's took 19 to 29: a file can take one lane far longer than another, as
    tests/test_neutral_plug.py takes 1305 s with the advanced package beside core and 841 s without it."""

    # The longest part of a lane, at most parts.SPREAD times its shortest, by the lane's own table. Dealt by
    # the one table for every lane, the parts today's lane tables predict are 1.21 times apart in the
    # standard lane, 1.24 in the advanced one and 1.45 in the release one; dealt by each lane's own, under
    # 1.01 in all three. These are the tables' figures: measured, the one table's release deal came out
    # 1.30 times apart on dev's CI run 37056482710 and 1.12 in v0.6.12-alpha's release run 37061200703.
    # --refresh-seconds refuses a table by the same check (parts.uneven_lanes).

    def durations(self, document) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name, "durations.json")
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_a_lane_takes_its_own_table_then_the_figure_for_every_lane(self):
        path = self.durations({
            "seconds": {"tests/test_a.py": 1, "tests/test_b.py": 9, "tests/test_c.py": -1},
            "lanes": {"advanced": {"tests/test_a.py": 10, "tests/test_c.py": 2, "tests/test_d.py": True,
                                   "tests/test_e.py": "5", "tests/test_f.py": -3},
                      "release": [1, 2], "nowhere": {"tests/test_a.py": 99}}})
        self.assertEqual(parts.load_durations("advanced", path),
                         {"tests/test_a.py": 10.0, "tests/test_b.py": 9.0, "tests/test_c.py": 2.0})
        for lane in ("standard", "release", None):
            with self.subTest(lane):
                self.assertEqual(parts.load_durations(lane, path), {"tests/test_a.py": 1.0, "tests/test_b.py": 9.0})
        self.assertEqual(parts.read_durations(path)[1], {"advanced": {"tests/test_a.py": 10.0, "tests/test_c.py": 2.0},
                                                         "release": {}})
        # The file of v0.6.12-alpha, with one table for every lane, is read as it was.
        self.assertEqual(parts.load_durations("advanced", self.durations({"seconds": {"tests/test_a.py": 4}})),
                         {"tests/test_a.py": 4.0})
        for wrong in ([1, 2], {"seconds": "no"}, "not json"):
            with self.subTest(wrong=wrong):
                broken = self.durations(wrong)
                if wrong == "not json":
                    broken.write_text("{", encoding="utf-8")
                self.assertEqual(parts.load_durations("advanced", broken), {})
        self.assertEqual(parts.read_durations(path.with_name("absent.json")), ({}, {}))

    def test_the_runner_deals_each_lane_by_its_own_table(self):
        """One file as long as all the rest together goes alone into part 1 of 2: a different file in each
        lane's table, and the figure for every lane where a lane has no table."""
        files = parts.lane_files("advanced")
        first, last = parts.lane_files("standard")[0], files[-1]
        self.assertEqual(set(files), set(parts.lane_files("standard")) | set(parts.lane_files("release")))
        rest = 10 * len(files)      # longer than all the others together, however many files there are
        path = self.durations({"seconds": dict({name: 1 for name in files}, **{first: rest}),
                               "lanes": {"advanced": {last: rest, first: 1}}})
        worker = lambda suite, names, env, verbose: (0, b"", {"ok": True, "outcomes": {}, "counts": {"run": 1}})

        class Child:
            def __init__(self, argv, **options):
                Path(argv[argv.index("--report") + 1]).write_text(
                    json.dumps({"ok": True, "outcomes": {}, "counts": {"run": 1}}), encoding="utf-8")
                self.returncode = 0

            def poll(self):
                return 0

        said = []
        with mock.patch.object(parts, "DURATIONS", path), mock.patch.object(parts, "say", said.append):
            for lane, alone in (("advanced", last), ("standard", first), ("release", first)):
                with self.subTest(lane):
                    self.assertEqual(parts.run_part(lane, 1, 2, worker=worker)["files"], [alone])
                    with mock.patch.object(parts.subprocess, "Popen", Child):
                        self.assertEqual(parts.run_parallel(lane, 2)[0]["deal"][0], [alone])
            self.assertEqual(parts.main(["--list", "--lane", "advanced", "--parts", "2"]), 0)
        self.assertIn("part 1 of 2, lane advanced: 1 files, %d s measured, 0 not measured" % rest, said)
        self.assertIn("  %s  %.1f s" % (last, rest), said)

    def test_a_recorded_run_writes_its_own_lane_and_keeps_the_rest(self):
        a, b, c = parts.lane_files("standard")[:3]
        gone = "tests/test_no_such_file_any_more.py"
        path = self.durations({"seconds": {a: 1.0, gone: 5.0},
                               "lanes": {"standard": {a: 2.0, b: 3.0, gone: 4.0}, "release": {a: 7.0}}})

        def record(lane, seconds):
            merged = {"ok": True, "outcomes": {}, "counts": {"run": 1}, "seconds": seconds}
            with mock.patch.object(parts, "DURATIONS", path), mock.patch.object(parts, "say"), \
                    mock.patch.object(parts, "run_part", return_value=merged) as ran:
                self.assertEqual(parts.main(["--lane", lane, "--part", "1/4", "--record-durations"]), 0)
            self.assertEqual(ran.call_args[0][:3], (lane, 1, 4))
            return json.loads(path.read_text(encoding="utf-8"))

        # A lane with no table yet gets one; the figures for every lane take what they lacked, and keep
        # what they had; a file no lane runs is dropped from every table.
        document = record("advanced", {b: 30.04, c: 40.0})
        self.assertEqual(document["lanes"], {"advanced": {b: 30.0, c: 40.0}, "release": {a: 7.0},
                                             "standard": {a: 2.0, b: 3.0}})
        self.assertEqual(document["seconds"], {a: 1.0, b: 30.0, c: 40.0})
        self.assertIn("The advanced lane's table", document["about"])
        # A lane's table keeps the files the run did not include.
        document = record("standard", {a: 9.0})
        self.assertEqual(document["lanes"]["standard"], {a: 9.0, b: 3.0})
        self.assertEqual(document["lanes"]["advanced"], {b: 30.0, c: 40.0})
        self.assertEqual(document["seconds"], {a: 1.0, b: 30.0, c: 40.0})

    def test_each_lanes_parts_take_about_as_long_as_each_other(self):
        """At every count a workflow deals a lane into, by the lane's own seconds."""
        tests = workflow("test.yml")
        refreshed = refreshed_counts()
        counts = {"standard": sorted({refreshed["standard"], declared_parts(job(workflow("sync-ko.yml"), "test"))}),
                  "advanced": [refreshed["advanced"]],
                  "release": sorted({refreshed["release"], declared_parts(job(tests, "rest")),
                                     declared_parts(job(workflow("release.yml"), "test"))})}
        self.assertEqual(sorted(counts), sorted(parts.LANES), "a lane no workflow deals")
        self.assertEqual(parts.SPREAD, 1.2)
        self.assertEqual(parts.uneven_lanes(counts), [])


class SecondsFileTests(unittest.TestCase):
    """--seconds writes a run's seconds per file - what --record-durations would record - to a file of their
    own and leaves the durations alone. CI keeps one for each part, `gh run download <run> -p 'seconds-*'
    -D <folder>` leaves a folder for each, and --merge-seconds takes them into the durations by
    --record-durations' rules. Read from the job logs instead, a test with a docstring was credited to the
    file after it."""

    RUN = "37056482710"

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.a, self.b, self.c, self.d = parts.lane_files("standard")[:4]
        self.gone = "tests/test_no_such_file_any_more.py"
        self.before = {"seconds": {self.a: 1.0, self.gone: 5.0},
                       "lanes": {"standard": {self.a: 2.0, self.b: 3.0, self.gone: 4.0}, "release": {self.a: 7.0}}}

    def durations(self, name: str) -> Path:
        path = self.folder / name
        path.write_text(json.dumps(self.before), encoding="utf-8")
        return path

    def finish(self, argv, seconds, path, part="1/4", ok=True, run=RUN):
        """main() as a part's run ends, `seconds` what the part measured, `run` GitHub's run id if any."""
        merged = {"ok": ok, "outcomes": {}, "counts": {"run": 1}, "seconds": dict(seconds), "part": part}
        with mock.patch.object(parts, "DURATIONS", path), mock.patch.object(parts, "say"), \
                mock.patch.object(parts, "run_part", return_value=merged), mock.patch.dict(os.environ):
            os.environ.pop("GITHUB_RUN_ID", None)
            if run:
                os.environ["GITHUB_RUN_ID"] = run
            return parts.main(argv)

    def keep(self, lane, python, part, seconds, run=RUN) -> Path:
        """One part's seconds file where `gh run download` puts it: in a folder named for its artifact."""
        out = self.folder / "downloaded" / ("seconds-%s-%s-%s" % (lane, python, part)) / "seconds.json"
        self.finish(["--lane", lane, "--part", "%s/4" % part, "--seconds", str(out)], seconds,
                    self.folder / "untouched.json", part="%s/4" % part, run=run)
        return out

    def merge(self, path, *given):
        said = []
        with mock.patch.object(parts, "DURATIONS", path), mock.patch.object(parts, "say", said.append):
            code = parts.main(["--merge-seconds"] + [str(name) for name in given])
        return code, said

    @staticmethod
    def tables(path: Path) -> dict:
        document = json.loads(path.read_text(encoding="utf-8"))
        return {key: document[key] for key in ("seconds", "lanes")}

    def test_a_run_writes_its_seconds_and_leaves_the_durations_as_they_are(self):
        path = self.durations("durations.json")
        before = path.read_bytes()
        out = self.folder / "artifact" / "seconds.json"
        self.assertEqual(self.finish(["--lane", "advanced", "--part", "2/4", "--seconds", str(out)],
                                     {self.b: 30.04, self.c: 40.0}, path, part="2/4"), 0)
        self.assertEqual(path.read_bytes(), before)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), {
            "lane": "advanced", "parts": 4, "part": "2/4", "python": sys.version.split()[0], "run": self.RUN,
            "seconds": {self.b: 30.04, self.c: 40.0}})
        # A failed part timed its files too; off GitHub's runners there is no run to name.
        self.assertEqual(self.finish(["--lane", "standard", "--part", "1/4", "--seconds", str(out)], {self.a: 2.5},
                                     path, ok=False, run=None), 1)
        document = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual((document["lane"], document["seconds"]), ("standard", {self.a: 2.5}))
        self.assertNotIn("run", document)
        self.assertEqual(path.read_bytes(), before)

    def test_merging_a_runs_parts_writes_what_record_durations_writes(self):
        recorded, merged = self.durations("recorded.json"), self.durations("merged.json")
        self.assertEqual(self.finish(["--lane", "advanced", "--part", "1/4", "--record-durations"],
                                     {self.b: 30.04, self.c: 40.0, self.d: 0.5}, recorded), 0)
        self.keep("advanced", "3.13", 1, {self.b: 30.04})
        self.keep("advanced", "3.13", 2, {self.c: 40.0, self.d: 0.5})
        code, said = self.merge(merged, self.folder / "downloaded")
        self.assertEqual(code, 0)
        self.assertIn("lane advanced: 3 files timed, written into its table", said)
        self.assertEqual(self.tables(merged), self.tables(recorded))
        self.assertEqual(self.tables(merged)["lanes"], {"advanced": {self.b: 30.0, self.c: 40.0, self.d: 0.5},
                                                        "release": {self.a: 7.0}, "standard": {self.a: 2.0, self.b: 3.0}})
        self.assertIn("The advanced lane's table was last written by --merge-seconds from 2 seconds files of CI run "
                      "%s," % self.RUN, json.loads(merged.read_text(encoding="utf-8"))["about"])

    def test_several_jobs_and_lanes_are_each_lanes_median_by_the_same_rules(self):
        """A file timed by a job for each Python takes their median in its lane, and the lanes are taken in
        LANES' order, as --record-durations would take them one after the other: the figure for every lane
        that a file lacked is the first lane's."""
        for python, figure in (("3.13", 60.0), ("3.14", 20.0), ("3.15", 10.0)):
            self.keep("standard", python, 1, dict({self.a: figure}, **({self.b: 3.33} if python == "3.13" else {})))
        for python, figure in (("3.13", 6.0), ("3.15", 4.0)):
            self.keep("advanced", python, 3, {self.c: figure, self.b: 99.0, self.gone: 1.0})
        alone = self.folder / "release.json"
        alone.write_text(json.dumps({"lane": "release", "run": "37046753377", "seconds": {
            self.d: 8.0, self.a: -1, self.b: True, self.c: "5"}}), encoding="utf-8")
        merged = self.durations("merged.json")
        code, said = self.merge(merged, self.folder / "downloaded", alone)
        self.assertEqual(code, 0, said)
        self.assertEqual(self.tables(merged), {
            "seconds": {self.a: 1.0, self.b: 3.3, self.c: 5.0, self.d: 8.0},
            "lanes": {"advanced": {self.b: 99.0, self.c: 5.0}, "release": {self.a: 7.0, self.d: 8.0},
                      "standard": {self.a: 20.0, self.b: 3.3}}})
        self.assertIn("The standard, advanced and release lanes' tables were last written by --merge-seconds from 6 "
                      "seconds files of CI runs 37046753377, %s," % self.RUN,
                      json.loads(merged.read_text(encoding="utf-8"))["about"])
        recorded = self.durations("recorded.json")
        for lane, seconds in (("standard", {self.a: 20.0, self.b: 3.33}), ("advanced", {self.c: 5.0, self.b: 99.0}),
                              ("release", {self.d: 8.0})):
            parts.record_durations(seconds, lane, recorded)
        self.assertEqual(self.tables(merged), self.tables(recorded))

    def test_what_is_not_a_seconds_file_refuses_the_merge_and_nothing_is_written(self):
        good = self.keep("standard", "3.13", 1, {self.a: 9.0})
        merged = self.durations("merged.json")
        before = merged.read_bytes()
        for name, text in (("list.json", "[1, 2]"), ("broken.json", "{"),
                           ("nowhere.json", '{"lane": "nowhere", "seconds": {}}'),
                           ("no-seconds.json", '{"lane": "standard"}'),
                           ("untimed.json", '{"lane": "standard", "seconds": {"tests/test_x.py": -1}}'),
                           ("more.json", '{"lane": "standard", "seconds": {"tests/test_x.py": 1}, "counts": {}}')):
            with self.subTest(name):
                wrong = self.folder / name
                wrong.write_text(text, encoding="utf-8")
                with self.assertRaises(SystemExit) as refused:
                    self.merge(merged, wrong) if name == "untimed.json" else self.merge(merged, good, wrong)
                self.assertIn("seconds file", str(refused.exception))
                self.assertEqual(merged.read_bytes(), before)
                wrong.unlink()
        # An --outcomes file has a lane and seconds too, and is still not what --seconds writes.
        outcomes = self.folder / "outcomes.json"
        self.assertEqual(self.finish(["--lane", "standard", "--part", "1/4", "--outcomes", str(outcomes)],
                                     {self.a: 9.0}, self.folder / "untouched.json"), 0)
        self.assertEqual(json.loads(outcomes.read_text(encoding="utf-8"))["seconds"], {self.a: 9.0})
        for given in ((outcomes,), (good, outcomes)):
            with self.subTest("outcomes", given=len(given)), self.assertRaises(SystemExit) as refused:
                self.merge(merged, *given)
            self.assertIn("is not a seconds file: it also holds counts, outcomes", str(refused.exception))
            self.assertEqual(merged.read_bytes(), before)
        empty = self.folder / "empty"
        empty.mkdir()
        for absent in (empty, self.folder / "absent.json"):
            with self.subTest(absent.name), self.assertRaises(SystemExit):
                self.merge(merged, absent)
            self.assertEqual(merged.read_bytes(), before)

    def test_a_file_named_twice_counts_once_in_its_median(self):
        """A folder and a file in it, or one file spelled two ways, is one job's figure, not two."""
        files = {python: self.keep("standard", python, 1, {self.a: figure})
                 for python, figure in (("3.13", 60.0), ("3.14", 20.0), ("3.15", 10.0))}
        once = self.durations("once.json")
        self.assertEqual(self.merge(once, self.folder / "downloaded")[0], 0)
        self.assertEqual(self.tables(once)["lanes"]["standard"][self.a], 20.0)
        twice = self.durations("twice.json")
        again = self.folder / "downloaded" / ".." / "downloaded" / files["3.15"].parent.name / "seconds.json"
        code, said = self.merge(twice, self.folder / "downloaded", files["3.13"], again, files["3.13"])
        self.assertEqual(code, 0, said)
        self.assertEqual(self.tables(twice), self.tables(once))
        self.assertIn("from 3 seconds files", json.loads(twice.read_text(encoding="utf-8"))["about"])

    def test_the_runner_says_how_ci_keeps_them_and_how_they_come_in(self):
        for said in ("--seconds FILE", "--merge-seconds <folder>", "gh run download <run> -p 'seconds-*' -D <folder>",
                     "seconds-<lane>-<python>-<part>", "seconds-release-main-tree-<part>"):
            self.assertIn(said, parts.__doc__)


class WorkerTests(unittest.TestCase):
    """A real worker, on a suite made for it, records what unittest reports."""

    FILES = {
        "test_one.py": '''
import unittest

class One(unittest.TestCase):
    def test_passes(self):
        pass

    def test_fails(self):
        self.assertEqual(1, 2)

    def test_errs(self):
        raise RuntimeError("no")

    @unittest.skip("not here")
    def test_skipped(self):
        pass

    def test_a_subtest_fails(self):
        for value in (1, 2):
            with self.subTest(value=value):
                self.assertEqual(value, 1)

    @unittest.expectedFailure
    def test_expected(self):
        self.assertTrue(False)
''',
        "test_two.py": '''
import unittest

class Broken(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raise RuntimeError("the class cannot be set up")

    def test_never(self):
        pass
''',
        "test_three.py": "import a_module_that_is_not_there\n",
        "helper.py": "raise RuntimeError('not a test file, never imported')\n",
    }

    OUTCOMES = {
        "test_one.One.test_passes": "pass",
        "test_one.One.test_fails": "fail",
        "test_one.One.test_errs": "error",
        "test_one.One.test_skipped": "skip",
        "test_one.One.test_a_subtest_fails": "fail",
        "test_one.One.test_a_subtest_fails (value=2)": "fail",
        "test_one.One.test_expected": "expected-failure",
        "setUpClass (test_two.Broken)": "error",
        "unittest.loader._FailedTest.test_three": "error",
    }

    def run_in(self, names):
        """The worker on the suite above: its files by name, or all of it as discover finds it."""
        with tempfile.TemporaryDirectory() as folder:
            for name, text in self.FILES.items():
                Path(folder, name).write_text(text.lstrip(), encoding="utf-8")
            self.assertEqual(parts.suite_files(folder), ["test_one.py", "test_three.py", "test_two.py"])
            with mock.patch.object(parts, "write_out"):
                code, output, record = parts.run_worker(folder, parts.suite_files(folder) if names else [],
                                                        {}, False)
        self.assertEqual(code, 1, output)
        self.assertFalse(record["ok"])
        # A file's seconds are its tests' and their fixtures'; test_two's never started, and test_three is
        # the loader's stand-in for a module that could not be imported.
        self.assertEqual(sorted(record["seconds"]), ["%s/test_one.py" % folder])
        return record

    def test_the_whole_suite_is_discover_itself_and_comes_out_as_its_files_do(self):
        whole = self.run_in(names=False)
        self.assertEqual(whole["outcomes"], self.OUTCOMES)
        self.assertEqual(whole["counts"], self.run_in(names=True)["counts"])

    def test_the_whole_suite_is_run_by_unittest_main_as_python_m_unittest_runs_it(self):
        source = RUNNER.read_text(encoding="utf-8")
        self.assertIn("unittest.main(module=None, argv=list(sys.argv), testRunner=Runner, exit=False)", source)
        self.assertIn("part, count = options.part or (None, 1)", source)

    def test_the_outcomes_are_unittests(self):
        record = self.run_in(names=True)
        self.assertEqual(record["outcomes"], self.OUTCOMES)
        self.assertEqual(record["counts"], {"run": 7, "failures": 2, "errors": 3, "skipped": 1,
                                            "expected failures": 1, "unexpected successes": 0})


class PartTests(unittest.TestCase):
    def test_every_suite_runs_and_the_part_fails_after_the_last(self):
        ran = []

        def worker(suite, names, env, verbose):
            ran.append((suite, dict(env)))
            if suite == "tests":
                return 1, b"FAIL: test_x (test_a.A.test_x)\nTraceback: it broke :: here\n", \
                    {"ok": False, "outcomes": {"test_a.A.test_x": "fail"}, "counts": {"run": 1, "failures": 1}}
            return 0, b"", {"ok": True, "outcomes": {"test_b.B.test_y": "pass"}, "counts": {"run": 1}}

        said = []
        with mock.patch.object(parts, "say", said.append):
            merged = parts.run_part("advanced", 1, 1, annotate=True, worker=worker)
        self.assertEqual([suite for suite, _ in ran], ["tests", "advanced/tests"])
        self.assertFalse(merged["ok"])
        self.assertEqual(merged["outcomes"], {"test_a.A.test_x": "fail", "test_b.B.test_y": "pass"})
        self.assertEqual(merged["counts"], {"run": 2, "failures": 1})
        annotations = [line for line in said if line.startswith("::error")]
        self.assertEqual(len(annotations), 1)
        self.assertTrue(annotations[0].startswith("::error title=test suite failed (tests, part 1 of 1)::FAIL:"))
        self.assertNotIn("::", annotations[0].split("::", 2)[2], "a '::' in the text would end the command")

    def test_the_whole_lane_leaves_finding_its_files_to_discover(self):
        seen = []

        def worker(suite, names, env, verbose):
            seen.append((suite, list(names)))
            return 0, b"", {"ok": True, "outcomes": {"%s.T.test" % suite: "pass"}, "counts": {"run": 1}}

        with mock.patch.object(parts, "say"):
            merged = parts.run_part("advanced", None, 1, worker=worker)
        self.assertEqual(seen, [("tests", []), ("advanced/tests", [])])
        self.assertTrue(merged["ok"])

    def test_a_worker_that_died_fails_its_part(self):
        with mock.patch.object(parts, "say"):
            merged = parts.run_part("standard", 1, 1, worker=lambda *arguments: (3, b"", {}))
        self.assertFalse(merged["ok"])


class CompareTests(unittest.TestCase):
    """--compare holds two --outcomes files to each other test id by test id. Parts run at once on one
    machine contend with each other, so a test that differs there is checked by running its part alone and
    holding that part to the whole run - on the part's own files, the only ones it ran."""

    WHOLE = {"lane": "standard", "parts": 1, "files": ["tests/test_a.py", "tests/test_b.py"],
             "outcomes": {"test_a.A.test_x": "pass", "test_b.B.test_y": "pass", "test_b.B.test_z": "skip"}}

    def compare(self, first, second):
        said = []
        with tempfile.TemporaryDirectory() as folder:
            names = []
            for index, document in enumerate((first, second)):
                Path(folder, "%d.json" % index).write_text(json.dumps(document), encoding="utf-8")
                names.append(str(Path(folder, "%d.json" % index)))
            with mock.patch.object(parts, "say", said.append):
                code = parts.compare(*names)
        return code, said

    def test_a_part_alone_is_held_to_the_whole_run_on_its_own_files(self):
        alone = {"lane": "standard", "parts": 2, "part": "2/2", "files": ["tests/test_b.py"],
                 "outcomes": {"test_b.B.test_y": "pass", "test_b.B.test_z": "skip"}}
        code, said = self.compare(self.WHOLE, alone)
        self.assertEqual(code, 0, said)
        self.assertFalse([line for line in said if line.startswith("test_a.")], said)
        # A class whose fixture failed in the part leaves its tests absent there, and that still differs;
        # so does a file the part could not import.
        alone["outcomes"] = {"setUpClass (test_b.B)": "error", "unittest.loader._FailedTest.test_b": "error"}
        code, said = self.compare(self.WHOLE, alone)
        self.assertEqual(code, 1)
        for line in ("setUpClass (test_b.B): absent / error", "test_b.B.test_y: pass / absent",
                     "unittest.loader._FailedTest.test_b: absent / error"):
            self.assertIn(line, said)
        self.assertFalse([line for line in said if line.startswith("test_a.")], said)

    def test_runs_of_the_same_files_and_files_that_do_not_say_are_held_whole(self):
        at_once = dict(self.WHOLE, parts=2, outcomes={"test_b.B.test_y": "pass", "test_b.B.test_z": "skip"})
        self.assertIn("test_a.A.test_x: pass / absent", self.compare(self.WHOLE, at_once)[1])
        unsaid = {"outcomes": {"test_b.B.test_y": "pass"}}
        self.assertIn("test_a.A.test_x: pass / absent", self.compare(self.WHOLE, unsaid)[1])

    def test_a_difference_in_parts_run_at_once_names_its_part_and_the_run_that_checks_it(self):
        at_once = dict(self.WHOLE, parts=2, deal=[["tests/test_a.py"], ["tests/test_b.py"]],
                       outcomes={"test_a.A.test_x": "pass", "test_b.B.test_y": "fail", "test_b.B.test_z": "skip"})
        code, said = self.compare(self.WHOLE, at_once)
        self.assertEqual(code, 1)
        self.assertIn("test_b.B.test_y: pass / fail (part 2 of 2)", said)
        self.assertTrue([line for line in said if "--lane standard --part 2/2 --outcomes" in line], said)
        self.assertFalse([line for line in said if "--part 1/2" in line], said)

    def test_the_outcomes_say_which_files_the_run_ran(self):
        worker = lambda suite, names, env, verbose: (0, b"", {"ok": True, "outcomes": {}, "counts": {"run": 1}})
        with mock.patch.object(parts, "say"):
            merged = parts.run_part("release", 2, 3, worker=worker)
        dealt = parts.deal(parts.lane_files("release"), 3, parts.load_durations("release"))
        self.assertEqual(merged["files"], dealt[1])
        self.assertEqual(merged["part"], "2/3")
        with tempfile.TemporaryDirectory() as folder:
            parts.write_outcomes(str(Path(folder, "o.json")), "release", 3, merged)
            document = json.loads(Path(folder, "o.json").read_text(encoding="utf-8"))
        self.assertEqual((document["files"], document["part"]), (dealt[1], "2/3"))

    def test_parts_run_at_once_record_the_deal(self):
        class Child:
            def __init__(self, argv, **options):
                report = argv[argv.index("--report") + 1]
                Path(report).write_text(json.dumps({"ok": True, "outcomes": {}, "counts": {"run": 1}}),
                                        encoding="utf-8")
                self.returncode = 0

            def poll(self):
                return 0

        with mock.patch.object(parts.subprocess, "Popen", Child), mock.patch.object(parts, "say"):
            merged, _ = parts.run_parallel("standard", 3)
        self.assertEqual(merged["deal"], parts.deal(parts.lane_files("standard"), 3, parts.load_durations("standard")))
        self.assertEqual(merged["files"], parts.lane_files("standard"))


class HeldTests(unittest.TestCase):
    """--held (seat gate, the maintainer's T1 of 2026-12-06): a side-by-side run's artifacts, one folder each as `gh run
    download` leaves them, and for every test id an old Python-core lane ran - with its edition and its tree - the kept
    job that ran it the same way. Proven only with no finding; a ledger entry needs a holder or the maintainer's word."""

    OLD = {"lane": "standard", "parts": 4, "part": "1/4", "files": ["tests/test_a.py"],
           "outcomes": {"test_a.A.test_x": "pass", "test_a.A.test_y": "skip"}}
    OLD_ADVANCED = {"lane": "advanced", "parts": 6, "part": "1/6", "files": ["advanced/tests/test_q.py"],
                    "outcomes": {"test_q.Q.test_z": "pass"}}
    MAIN = {"lane": "release", "parts": 6, "part": "1/6", "files": ["tests/test_a.py"],
            "outcomes": {"test_a.A.test_x": "pass"}}
    NEW = {"lane": "standard", "parts": 7, "part": "1/7", "files": ["tests/test_a.py"],
           "outcomes": {"test_a.A.test_x": "pass", "test_a.A.test_y": "skip"}}
    PROXY = {"lane": "proxy", "parts": 4, "part": "1/4", "files": ["advanced/tests/test_q.py"],
             "outcomes": {"test_q.Q.test_z": "pass"}}
    MAIN_NEW = {"lane": "standard", "parts": 7, "part": "1/7", "files": ["tests/test_a.py"],
                "outcomes": {"test_a.A.test_x": "pass"}}

    def held(self, artifacts, ledger=None):
        said = []
        with tempfile.TemporaryDirectory() as folder:
            for name, document in artifacts.items():
                Path(folder, name).mkdir()
                Path(folder, name, "outcomes.json").write_text(json.dumps(document), encoding="utf-8")
            ledger_path = None
            if ledger is not None:
                ledger_path = str(Path(folder, "ledger.json"))
                Path(ledger_path).write_text(json.dumps(ledger), encoding="utf-8")
            report = str(Path(folder, "report.json"))
            with mock.patch.object(parts, "say", said.append):
                code = parts.held([folder], ledger_path, report)
            document = json.loads(Path(report).read_text(encoding="utf-8"))
        return code, said, document

    def run_of(self, **changes):
        artifacts = {"outcomes-standard-3.13-1": self.OLD, "outcomes-standard-3.15-1": self.OLD,
                     "outcomes-advanced-3.14-1": self.OLD_ADVANCED, "outcomes-release-main-tree-1": self.MAIN,
                     "rust-outcomes-standard-1": self.NEW, "rust-proxy-1": self.PROXY,
                     "rust-main-view-1": self.MAIN_NEW, "seconds-standard-3.13-1": {"seconds": {}}}
        artifacts.update(changes)
        return {name: document for name, document in artifacts.items() if document is not None}

    def test_every_old_id_held_with_its_edition_on_its_tree_is_proven(self):
        code, said, report = self.held(self.run_of())
        self.assertEqual(code, 0, said)
        self.assertIn("PROVEN: every test id of the old lanes is held", said)
        verdicts = {(row["id"], row["edition"], row["tree"]): row["verdict"] for row in report["ids"]}
        self.assertEqual(verdicts, {("test_a.A.test_x", "standard", "dev"): "HELD",
                                    ("test_a.A.test_y", "standard", "dev"): "HELD",
                                    ("test_q.Q.test_z", "advanced", "dev"): "HELD",
                                    ("test_a.A.test_x", "standard", "main"): "HELD"})
        self.assertEqual(report["trees"], ["dev", "main"])

    def test_python_lanes_outcomes_are_the_old_lanes_on_devs_tree_and_prove_that_tree_only(self):
        """python-lanes.yml (weekly on dev since beta.3) keeps the old standard and advanced lanes as
        outcomes-<edition>-<part>, no Python version in the name and no main-tree lane: beside a tests run they are the old
        ids of dev's tree, held as any old lane's, and the proof says main's tree was not in it."""
        artifacts = self.run_of(**{"outcomes-standard-3.13-1": None, "outcomes-standard-3.15-1": None,
                                   "outcomes-advanced-3.14-1": None, "outcomes-release-main-tree-1": None,
                                   "outcomes-standard-1": self.OLD, "outcomes-advanced-1": self.OLD_ADVANCED})
        code, said, report = self.held(artifacts)
        self.assertEqual(code, 0, said)
        self.assertEqual(report["trees"], ["dev"])
        self.assertEqual({(row["id"], row["edition"], row["tree"]) for row in report["ids"]},
                         {("test_a.A.test_x", "standard", "dev"), ("test_a.A.test_y", "standard", "dev"),
                          ("test_q.Q.test_z", "advanced", "dev")})
        self.assertTrue(any("proves dev's tree only" in line for line in said), said)
        # and a weekly lane's id no kept job holds is a finding, as an old lane's is
        code, said, report = self.held(dict(artifacts, **{"rust-proxy-1": dict(self.PROXY, outcomes={})}))
        self.assertEqual(code, 1, said)
        self.assertEqual([row["verdict"] for row in report["ids"] if row["edition"] == "advanced"], ["MISSING"])

    def test_an_id_no_kept_job_ran_is_missing_and_one_run_another_way_is_other_place(self):
        code, said, report = self.held(self.run_of(**{"rust-main-view-1": None}))
        self.assertEqual(code, 1)
        self.assertIn("NOT PROVEN: 1 finding(s)", said)
        row = [row for row in report["ids"] if row["tree"] == "main"][0]
        # dev's tree ran it: the same id, another place - never counted as main's
        self.assertEqual(row["verdict"], "OTHER-PLACE")
        code, said, report = self.held(self.run_of(**{"rust-main-view-1": None, "rust-outcomes-standard-1": None}))
        self.assertEqual({row["verdict"] for row in report["ids"] if row["id"].startswith("test_a.")}, {"MISSING"})

    def test_a_pass_that_is_a_skip_or_a_failure_now_is_a_finding(self):
        for outcome, verdict in (("skip", "SKIPPED-NOW"), ("fail", "FAILS-NOW"), ("error", "FAILS-NOW")):
            with self.subTest(outcome=outcome):
                now = dict(self.NEW, outcomes={"test_a.A.test_x": outcome, "test_a.A.test_y": "skip"})
                code, said, report = self.held(self.run_of(**{"rust-outcomes-standard-1": now}))
                self.assertEqual(code, 1, said)
                self.assertIn(verdict, [row["verdict"] for row in report["ids"]])

    def test_an_intended_difference_holds_only_where_the_proxy_says_so(self):
        failing = dict(self.PROXY, outcomes={"test_q.Q.test_z": "fail"})
        self.assertEqual(self.held(self.run_of(**{"rust-proxy-1": failing}))[0], 1)
        intended = dict(failing, intended={"test_q.Q.test_z": "INTENDED.md row 7"})
        self.assertEqual(self.held(self.run_of(**{"rust-proxy-1": intended}))[0], 0)

    TWIN = "rust/crates/car-bin/tests/twin_cli.rs"

    def test_the_ledger_holds_an_id_only_with_a_kind_and_a_holder(self):
        artifacts = self.run_of(**{"rust-main-view-1": None})
        ledger = {"about": "what holds what", "test_a.A.test_x": {
            "kind": "HELD-ELSEWHERE", "by": self.TWIN + " main_view_x", "reviewed": "seat r 2026-12-07: ran, same case"}}
        code, said, report = self.held(artifacts, ledger)
        self.assertEqual(code, 0, said)
        self.assertIn("HELD-ELSEWHERE", [row["verdict"] for row in report["ids"]])
        retired = {"test_a.A.test_x": {"kind": "RETIRED", "by": "maintainer 2026-12-06: given up (L1)"}}
        self.assertEqual(self.held(artifacts, retired)[0], 0)
        for wrong in ({"kind": "SKIP", "by": "x"}, {"kind": "RETIRED", "by": " "}, "yes",
                      # a holder is a file of this tree, first; a retirement is the maintainer's dated word
                      {"kind": "HELD-ELSEWHERE", "by": "car-bin tests::main_view_x"},
                      {"kind": "RETIRED", "by": "the maintainer said so"},
                      {"kind": "HELD-ELSEWHERE", "by": self.TWIN, "reviewed": " "}):
            with self.subTest(entry=wrong), self.assertRaises(parts.Refused):
                self.held(artifacts, {"test_a.A.test_x": wrong})

    def test_a_holder_no_reviewer_has_reproduced_holds_nothing_yet(self):
        # TESTS-RUST-DESIGN section 6: HELD-ELSEWHERE is "reproduced by the reviewer"; until then the id is a finding.
        now = dict(self.NEW, outcomes={"test_a.A.test_x": "skip", "test_a.A.test_y": "skip"})
        artifacts = self.run_of(**{"rust-outcomes-standard-1": now})
        code, said, report = self.held(artifacts, {"test_a.A.test_x": {"kind": "HELD-ELSEWHERE", "by": self.TWIN}})
        self.assertEqual(code, 1, said)
        row = [row for row in report["ids"] if row["id"] == "test_a.A.test_x" and row["tree"] == "dev"][0]
        self.assertEqual(row["verdict"], "UNREVIEWED")
        self.assertIn(self.TWIN, row["where"])
        reviewed = {"test_a.A.test_x": {"kind": "HELD-ELSEWHERE", "by": self.TWIN, "reviewed": "seat r: ran it"}}
        self.assertEqual(self.held(artifacts, reviewed)[0], 0)
        # a ledger entry holds a skip or an absence, never a failure
        failing = dict(self.NEW, outcomes={"test_a.A.test_x": "fail", "test_a.A.test_y": "skip"})
        code, said, report = self.held(self.run_of(**{"rust-outcomes-standard-1": failing}), reviewed)
        self.assertEqual(code, 1)
        self.assertIn("FAILS-NOW", [row["verdict"] for row in report["ids"]])

    def test_a_skipped_subtest_or_class_held_only_by_its_whole_test_or_class_passing(self):
        old = dict(self.OLD, outcomes={"test_a.A.test_x": "pass", "test_a.A.test_y": "skip",
                                       "test_a.A.test_s [one]": "skip", "setUpClass (test_a.B)": "skip"})
        new = dict(self.NEW, outcomes={"test_a.A.test_x": "pass", "test_a.A.test_y": "skip",
                                       "test_a.A.test_s": "pass", "test_a.B.test_b": "pass"})
        artifacts = self.run_of(**{"outcomes-standard-3.13-1": old, "outcomes-standard-3.15-1": old,
                                   "rust-outcomes-standard-1": new})
        code, said, report = self.held(artifacts)
        self.assertEqual(code, 0, said)
        for name in ("test_a.A.test_s [one]", "setUpClass (test_a.B)"):
            row = [row for row in report["ids"] if row["id"] == name][0]
            self.assertEqual(row["verdict"], "HELD", row)
        # its test failing, or no test of its class passing, holds nothing
        for changed in ({"test_a.A.test_s": "fail"}, {"test_a.B.test_b": "skip"}, {"test_a.A.test_s": "skip"}):
            with self.subTest(now=changed):
                outcomes = dict(new["outcomes"], **changed)
                code, said, report = self.held(dict(artifacts, **{"rust-outcomes-standard-1": dict(new, outcomes=outcomes)}))
                self.assertEqual(code, 1, said)
        # a skip held only because it was one: an old pass is never held by a subtest shape
        passed = dict(old, outcomes=dict(old["outcomes"], **{"test_a.A.test_s [one]": "pass"}))
        code, said, report = self.held(dict(artifacts, **{"outcomes-standard-3.13-1": passed,
                                                          "outcomes-standard-3.15-1": passed}))
        self.assertEqual(code, 1, said)

    def test_a_test_kept_only_as_its_subtests_is_what_they_came_out_as(self):
        # The recorder keeps a subtest only where it skipped or failed, and then no pass for its test: a pass of the
        # old lanes is skipped now, in part at least, and only the ledger holds it.
        new = dict(self.NEW, outcomes={"test_a.A.test_x [advanced]": "skip", "test_a.A.test_y": "skip"})
        artifacts = self.run_of(**{"rust-outcomes-standard-1": new})
        code, said, report = self.held(artifacts)
        row = [row for row in report["ids"] if row["id"] == "test_a.A.test_x" and row["tree"] == "dev"][0]
        self.assertEqual((code, row["verdict"]), (1, "SKIPPED-NOW"))
        self.assertIn("(its subtests)", row["where"])
        reviewed = {"test_a.A.test_x": {"kind": "HELD-ELSEWHERE", "by": self.TWIN, "reviewed": "seat r: ran it"}}
        self.assertEqual(self.held(artifacts, reviewed)[0], 0)
        failed = dict(new, outcomes={"test_a.A.test_x [advanced]": "fail", "test_a.A.test_y": "skip"})
        code, said, report = self.held(self.run_of(**{"rust-outcomes-standard-1": failed}), reviewed)
        self.assertIn("FAILS-NOW", [row["verdict"] for row in report["ids"]])

    def test_the_committed_ledger_names_what_each_skip_names(self):
        """tests/held_ledger.json, which --held-ledger reads for the beta.3 switch: every entry loads (its holder a file
        of this tree, a retirement dated), every id is a test of this tree, and a HELD-ELSEWHERE id whose Rust-core skip
        names a twin names that twin first - the ledger says nothing the test does not."""
        path = ROOT / "tests" / "held_ledger.json"
        ledger = parts.held_ledger(str(path))
        self.assertTrue(ledger)
        for test_id, entry in ledger.items():
            with self.subTest(test_id):
                module, cls, method = test_id.split(".")
                found = [ROOT / suite / (module + ".py") for suite in ("tests", "advanced/tests")
                         if (ROOT / suite / (module + ".py")).is_file()]
                self.assertEqual(len(found), 1)
                source = found[0].read_text(encoding="utf-8")
                block = re.search(r"(?ms)^class %s\b.*?(?=^class |\Z)" % re.escape(cls), source)
                self.assertIsNotNone(block)
                self.assertIn("def %s(" % method, block.group(0))
                if entry["kind"] == "HELD-ELSEWHERE" and 'CODEX_AR_CORE") == "rust"' in block.group(0):
                    holder = Path(entry["by"].split()[0]).stem
                    self.assertIn(holder, re.sub(r'"\s*\n\s*"', "", block.group(0)))
    def test_outcomes_in_a_folder_no_rule_names_refuse_the_proof(self):
        with self.assertRaises(parts.Refused):
            self.held(self.run_of(**{"outcomes-somewhere-1": self.NEW}))
        with self.assertRaises(parts.Refused):
            self.held({"rust-outcomes-standard-1": self.NEW})

    def test_every_artifact_the_workflows_keep_outcomes_in_has_a_rule(self):
        for name, expected in (("outcomes-standard-3.13-4", ("old", "dev", "python", "outcomes-standard-3.13")),
                               ("outcomes-release-main-tree-6", ("old", "main", "python", "outcomes-release-main-tree")),
                               ("outcomes-advanced-6", ("old", "dev", "python", "outcomes-advanced")),
                               ("outcomes-standard-4", ("old", "dev", "python", "outcomes-standard")),
                               ("rust-main-view-proxy-2", ("new", "main", "rust", "rust-main-view-proxy")),
                               ("outcomes-rest-main-2", ("new", "main", "python", "outcomes-rest-main")),
                               ("outcomes-tooling", ("new", "dev", "python", "outcomes-tooling"))):
            with self.subTest(name):
                self.assertEqual(parts.held_artifact(name), expected)
        self.assertIsNone(parts.held_artifact("seconds-release-rest-dev-1"))
        # python-lanes.yml's outcomes, by the name it keeps them under: the old lanes, on dev's tree
        lanes = workflow("python-lanes.yml")
        self.assertIn("\n          name: outcomes-${{ matrix.edition }}-${{ matrix.part }}\n", lanes)
        for edition in ("standard", "advanced"):
            with self.subTest(edition):
                self.assertEqual(parts.held_artifact("outcomes-%s-2" % edition)[:3], ("old", "dev", "python"))

    def test_the_tooling_files_are_the_ci_and_harness_tests_of_tests(self):
        files = parts.tooling_files()
        for name in ("tests/test_split_runs.py", "tests/test_python_support.py", "tests/test_workflow_privilege.py",
                     "tests/test_tag_amendments.py", "tests/test_rust_lanes.py"):
            self.assertIn(name, files)
        self.assertTrue(set(files) <= set("tests/" + name for name in parts.suite_files("tests")))
        self.assertNotIn("tests/test_store.py", files)


class LaneTests(unittest.TestCase):
    def test_each_lane_runs_its_suites_with_its_path(self):
        advanced_path = os.pathsep.join(("src", "advanced/src"))
        self.assertEqual({lane: [(suite, env["PYTHONPATH"], env["CODEX_AR_EDITION"]) for suite, env in suites]
                          for lane, suites in parts.LANES.items()}, {
            "standard": [("tests", "src", "standard")],
            "advanced": [("tests", advanced_path, "advanced"), ("advanced/tests", advanced_path, "advanced")],
            "release": [("tests", "src", "standard"), ("advanced/tests", advanced_path, "advanced")],
        })

    def test_the_runner_starts_every_child_with_no_window_and_never_pythonw(self):
        source = RUNNER.read_text(encoding="utf-8")
        self.assertEqual(source.count("subprocess.Popen(") + source.count("subprocess.run("),
                         source.count("creationflags=NO_WINDOW"))
        with mock.patch.object(parts.sys, "executable", r"C:\Python\pythonw.exe"), \
                mock.patch.object(parts.Path, "is_file", return_value=True):
            self.assertEqual(Path(parts.interpreter()).name, "python.exe")

    def test_each_part_of_a_parallel_run_has_its_own_temporary_directory(self):
        source = RUNNER.read_text(encoding="utf-8")
        self.assertIn("env = dict(os.environ, TEMP=str(folder), TMP=str(folder))", source)


class WorkflowPartsTests(unittest.TestCase):
    """From v0.6.27-beta.3 (seat gate; the maintainer's T1/T2 of 2026-12-06, DECISIONS.md "Tests Rust-centred") test.yml
    runs the suite on the Rust core through rust.yml (tests/test_rust_lanes.py holds its parts), and on the Python core
    only the release lane's files no Rust job runs (`rest`), in release.yml's parts, on dev's tree and main's."""

    def setUp(self):
        self.source = workflow("test.yml")
        self.rest = job(self.source, "rest")
        self.matrix = self.rest[self.rest.index("\n    strategy:"):self.rest.index("\n    steps:")]

    def test_every_lane_runs_in_parts_and_each_part_names_its_lane(self):
        # test.yml's Python-core lanes are gone; what is left of the Python core is the release lane's rest.
        self.assertNotRegex(self.source, r"(?m)^  (test|main-tree):\s*$")
        self.assertNotIn("python scripts/test_parts.py --lane", self.source)
        rest = declared_parts(self.rest)
        # From the v0.6.27 first beta the release's tests are rust.yml's (tests/test_rust_lanes.py ReleaseCallTests); its
        # `test` job keeps, in two parts, the release lane's files no Rust job runs (rust_lanes.py --release-rest).
        self.assertEqual(declared_parts(job(workflow("release.yml"), "test")), 2, "the release's rest of the lane")
        self.assertEqual(rest, declared_parts(job(workflow("release.yml"), "test")), "test.yml runs the release's parts")
        self.assertGreater(rest, 1)
        run = step(self.rest, "Run the release lane's files no Rust job runs, this part")
        self.assertIn('run: python tests/rustdiff/rust_lanes.py --release-rest --part "$env:PART/$env:PARTS" -v --annotate',
                      run)
        self.assertIn("PART: ${{ matrix.part }}", run)
        self.assertRegex(self.matrix, r"(?m)^        tree: \[dev, main\]\s*$")
        self.assertIn("fail-fast: false", self.matrix)
        self.assertNotIn("continue-on-error", self.rest)
        self.assertIn("    uses: ./.github/workflows/rust.yml\n", self.source)

    def test_a_dev_run_fits_the_jobs_github_runs_at_once(self):
        """GitHub runs at most 40 jobs at once for this account. Until beta.3 a dev push started test.yml's 36 and
        rust.yml's 23 at once; from then one run, every job of it at once if need be: rust.yml's (but its release gate)
        with main's view, the rest on both trees and the tooling job - 39."""
        rust = workflow("rust.yml")

        def parts_of(name):
            block = job(rust, name)
            listed = re.search(r"(?m)^\s*part: \[([0-9, ]+)\]\s*$", block)
            editions = re.search(r"(?m)^\s*edition: \[([^\]]+)\]\s*$", block)
            workspaces = re.search(r"(?m)^\s*workspace: \[([^\]]+)\]\s*$", block)
            count = len(listed.group(1).split(",")) if listed else 1
            count *= len(editions.group(1).split(",")) if editions else 1
            return count * (len(workspaces.group(1).split(",")) if workspaces else 1)

        jobs = re.findall(r"(?m)^  ([a-z-]+):\s*$", rust[rust.index("\njobs:\n"):])
        called = {name: parts_of(name) for name in jobs if name != "release-gate"}
        self.assertEqual(called, {"rust": 2, "rebuild": 1, "package": 1, "rust-build": 1, "rust-core": 14,
                                  "rust-proxy": 4, "rust-main-view": 7, "rust-main-view-proxy": 4})
        tooling = job(self.source, "tooling")
        versions = re.search(r'(?m)^        python-version: \[([^\]]+)\]\s*$', tooling).group(1).split(",")
        own = 2 * declared_parts(self.rest) + len(versions)
        self.assertEqual((sum(called.values()), own), (34, 5))
        self.assertLessEqual(sum(called.values()) + own, 40)

    def test_the_future_python_runs_the_tooling_job_too(self):
        """When python_support.json names a next Python, its lane is one `include` entry of the tooling job; while it is
        null (2026-10-31) the matrix has no `include` at all."""
        tooling = job(self.source, "tooling")
        matrix = tooling[tooling.index("\n    strategy:"):tooling.index("\n    steps:")]
        future = json.loads((ROOT / "scripts" / "python_support.json").read_text(encoding="utf-8"))["future_prerelease"]
        if future is None:
            self.assertNotIn("include:", matrix)
            return
        entries = re.findall(r'(?m)^          - \{python-version: "([\d.]+)", experimental: true\}\s*$', matrix)
        self.assertEqual(entries, [future])

    def test_what_a_job_checks_once_runs_once(self):
        # The rest's main tree takes the Korean off only there, and keeps its seconds and outcomes whatever the suite did.
        self.assertEqual(sorted(re.findall(r"(?m)^\s+if: (.+?)\s*$", self.rest)),
                         ["always()", "always()", "matrix.tree == 'main'"], "no other step is left out of a part")
        tooling = job(self.source, "tooling")
        self.assertEqual(re.findall(r"(?m)^\s+if: (.+?)\s*$", tooling), ["always()"])
        self.assertIn("python -m compileall -q src tests scripts advanced", step(tooling, "Compile all sources"))
        # The CLI smoke runs once per edition, in rust-core's first part (tests/test_rust_lanes.py RustSmokeTests).
        self.assertNotIn("CLI smoke test", self.source)

    def test_the_release_builds_only_after_every_part_passed(self):
        release = workflow("release.yml")
        rust, test, build = job(release, "rust"), job(release, "test"), job(release, "build")
        self.assertGreater(declared_parts(test), 1)
        self.assertIn('run: python tests/rustdiff/rust_lanes.py --release-rest --part "$env:PART/$env:PARTS" -v --annotate',
                      test)
        self.assertIn("fail-fast: false", test)
        # From the v0.6.27 first beta the release's tests are rust.yml's jobs, called (tests/test_rust_lanes.py
        # ReleaseCallTests holds the call), and the build waits for them and for every part of the rest.
        self.assertIn("uses: ./.github/workflows/rust.yml", rust)
        self.assertRegex(build, r"(?m)^    needs: \[rust, test\]\s*$")
        self.assertNotIn("unittest", build, "the suite runs in the test jobs, once")
        self.assertNotIn("test_parts.py", build)
        self.assertNotIn("rust_lanes.py", build)
        self.assertLess(release.index("\n  rust:"), release.index("\n  build:"))
        self.assertLess(release.index("\n  test:"), release.index("\n  build:"))

    def test_the_ko_sync_splits_with_the_runner_when_the_commit_has_it(self):
        test = job(workflow("sync-ko.yml"), "test")
        self.assertGreater(declared_parts(test), 1)
        # On the Rust core where the tested run's build was taken (the maintainer's T7 of 2026-12-06), as rust.yml's rust-core
        # runs the standard lane; on the Python core where it was not.
        self.assertIn('if [ "$BUILT" = yes ] && [ -f tests/rustdiff/rust_lanes.py ]; then\n'
                      '            exec python tests/rustdiff/rust_lanes.py --lane standard --part "$PART/$PARTS" -v '
                      '--annotate --must-run tests/test_hook_launcher.py\n'
                      '          fi\n'
                      '          if [ -f scripts/test_parts.py ]; then\n'
                      '            exec python scripts/test_parts.py --lane standard --part "$PART/$PARTS"\n'
                      '          fi', test)


class MainTreeTests(unittest.TestCase):
    """dev holds every document in English and Korean, and a promotion deletes every *.ko.md before main
    and the release see the tree (scripts/promote.py). A test that read a Korean source without asking
    tests/languages.py whether this checkout holds one passed dev's CI and failed main's and the release
    on 2026-10-02. test.yml's main-tree job ran the release's lane on dev's tree with the Korean taken
    off until v0.6.27-beta.3; from then (seat gate) rust.yml's main view runs the standard lane and the
    advanced proxy so on the Rust core (tests/test_rust_lanes.py MainViewTests), and test.yml's `rest` the
    release lane's files no Rust job runs, on main's tree as on dev's, telling the branch check which tree
    it is."""

    STRIP = "Take every Korean source off, as a promotion to main does"
    SUITE = "Run the release lane's files no Rust job runs, this part"

    def setUp(self):
        self.source = workflow("test.yml")
        self.main = job(self.source, "rest")
        self.release = job(workflow("release.yml"), "test")

    def test_it_is_the_releases_lane_in_the_releases_parts_on_the_releases_python(self):
        # What the release runs on Python - the release lane's files no Rust job runs, each of them a file of the lane -
        # in its parts, so main's tree sees on the release's Python every file the release runs on Python.
        self.assertEqual(declared_parts(self.main), declared_parts(self.release))
        lanes = _rust_lanes()
        rest = lanes.release_rest()
        self.assertTrue(rest)
        self.assertLessEqual(set(rest), set(parts.lane_files("release")))
        self.assertEqual(lanes.release_files(), parts.lane_files("release"))
        # The release's own Python, to the patch (the maintainer, 2026-10-31: main the same as the release).
        patch = r'python-version: "(3\.\d+\.\d+)"'
        self.assertEqual(set(re.findall(patch, self.main)), set(re.findall(patch, self.release)))
        self.assertTrue(re.findall(patch, self.main))
        suite = step(self.main, self.SUITE)
        self.assertIn('run: python tests/rustdiff/rust_lanes.py --release-rest --part "$env:PART/$env:PARTS" -v --annotate',
                      suite)
        self.assertIn("PART: ${{ matrix.part }}", suite)
        self.assertIn("fail-fast: false", self.main)
        self.assertNotIn("continue-on-error", self.main, "a Korean read on main must fail the run")

    def test_it_takes_every_korean_source_off_the_index_before_the_suite_runs(self):
        strip = step(self.main, self.STRIP)
        self.assertIn("if: matrix.tree == 'main'", strip)
        self.assertIn("git rm -q --ignore-unmatch -- '*.ko.md'", strip)
        self.assertIn("test -z \"$(git ls-files -- '*.ko.md')\"", strip)
        self.assertLess(self.main.index("- name: " + self.STRIP), self.main.index("- name: " + self.SUITE))

    def test_the_pathspec_takes_off_what_a_promotion_takes_off(self):
        """scripts/promote.py deletes every tracked path ending in .ko.md, at any depth; the job's pathspec
        must name the same files, README.ko.md at the root among them."""
        def listed(*pathspec):
            done = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "--", *pathspec],
                                  capture_output=True, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
            return sorted(name for name in done.stdout.decode("utf-8").split("\0") if name)
        korean = listed("*.ko.md")
        self.assertEqual(korean, [name for name in listed() if name.endswith(".ko.md")])
        if languages.both_languages():
            for name in ("README.ko.md", "docs/GUIDE.ko.md"):
                self.assertIn(name, korean)

    def test_the_suite_is_told_the_tree_is_mains_and_only_there(self):
        tree = re.search(r"(?m)^          %s: \$\{\{ (.+) \}\}\s*$" % languages.TREE, step(self.main, self.SUITE)).group(1)
        self.assertEqual(tree, "matrix.tree == 'main' && 'main' || ''")
        self.assertEqual(languages.RULES["main"], "english")
        self.assertNotIn(languages.TREE, job(self.source, "tooling"))

    def test_it_runs_wherever_the_tree_is_not_already_mains(self):
        """Main's tree is the rest's second tree but on a push to main and a pull request into it, where dev's tree is
        main's already - as the main-tree job's `if` had it."""
        self.assertIn("""exclude: ${{ fromJSON((github.ref == 'refs/heads/main' || github.base_ref == 'main') && """
                      """'[{"tree":"main"}]' || '[]') }}""", self.main)
        guards = re.findall(r"(?m)^    if: (.+?)\s*$", self.main)
        self.assertEqual(guards, [], "the job itself runs everywhere; only its main-tree half is left out on main")


class WorkflowSecondsTests(unittest.TestCase):
    """Every job of test.yml that runs a part of a lane writes that part's seconds (--seconds) and keeps them
    as an artifact, failed or not, under a name no other job of the run has, so tests/data/durations.json is
    refreshed from a run without reading its logs; pinned as the other workflows pin it, and with nothing
    more than the read access the workflow has."""

    KEEP = "Keep this part's seconds per file"
    PIN = "actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9 # v7.0.2"
    # The release lane's rest on the Python core, on dev's tree and main's (seat gate, v0.6.27-beta.3): the one job of
    # test.yml that runs a lane's part on Python since its standard, advanced and main-tree jobs went.
    JOBS = {"rest": ("Run the release lane's files no Rust job runs, this part",
                     "seconds-release-rest-${{ matrix.tree }}-${{ matrix.part }}")}
    # Every test id's outcome, kept by each job that runs tests, for `scripts/test_parts.py --held` (seat gate): an
    # artifact of its own, never inside `seconds-*`, which durations.yml merges whole. With a sample of each name as
    # the run makes it.
    OUTCOMES = {"rest": ("outcomes-rest-${{ matrix.tree }}-${{ matrix.part }}", "outcomes-rest-main-2"),
                "tooling": ("outcomes-tooling", "outcomes-tooling")}

    def setUp(self):
        self.source = workflow("test.yml")

    def test_every_part_writes_its_seconds_and_keeps_them_whatever_the_suite_did(self):
        for name, (suite, artifact) in self.JOBS.items():
            with self.subTest(name):
                body = job(self.source, name)
                self.assertRegex(step(body, suite), r'(?m)^        run: python (?:scripts/test_parts\.py --lane|'
                                                    r'tests/rustdiff/rust_lanes\.py --release-rest) .+ '
                                                    r'--seconds "\$env:RUNNER_TEMP\\seconds\.json"\s*$')
                keep = step(body, self.KEEP)
                self.assertLess(body.index("- name: " + suite), body.index("- name: " + self.KEEP))
                self.assertEqual(body.count("- name: " + self.KEEP), 1)
                for line in ("if: always()", "uses: " + self.PIN):
                    self.assertIn("\n        %s\n" % line, keep)
                for line in ("name: " + artifact, "path: ${{ runner.temp }}/seconds.json", "retention-days: 30",
                             "overwrite: true"):
                    self.assertIn("\n          %s\n" % line, keep + "\n")
        self.assertIn(self.PIN, workflow("release.yml"), "pinned as the release pins it")

    def test_no_two_jobs_of_a_run_keep_their_seconds_under_one_name(self):
        def render(template, values):
            return re.sub(r"\$\{\{ matrix\.([a-z-]+) \}\}", lambda found: values[found.group(1)], template)

        rest = job(self.source, "rest")
        trees = re.search(r"(?m)^        tree: \[([^\]]+)\]\s*$", rest).group(1).split(",")
        names = [render(self.JOBS["rest"][1], {"tree": tree.strip(), "part": str(part)}) for tree in trees
                 for part in range(1, declared_parts(rest) + 1)]
        self.assertEqual(len(names), 4)
        self.assertEqual(len(set(names)), len(names), sorted(names))
        # rust.yml's parts keep theirs as rust-* (rust-durations.yml), never as seconds-* (durations.yml merges those).
        self.assertNotRegex(workflow("rust.yml"), r"(?m)^          name: seconds-")

    def test_keeping_them_asks_for_nothing_more_than_reading(self):
        self.assertRegex(self.source, r"(?m)^permissions:\n  contents: read\n")
        self.assertEqual(re.findall(r"(?m)^ *permissions:", self.source), ["permissions:"], "a job asking for more")
        for wanted in (": write", "write-all", "secrets", "GITHUB_TOKEN", "download-artifact"):
            self.assertNotIn(wanted, self.source)
        self.assertEqual(self.source.count("actions/upload-artifact@"), len(self.JOBS) + len(self.OUTCOMES))

    def test_every_job_that_runs_tests_keeps_its_outcomes_apart_from_its_seconds(self):
        for name, (artifact, sample) in self.OUTCOMES.items():
            with self.subTest(name):
                body = job(self.source, name)
                keeps = [step(body, found) for found in re.findall(r"(?m)^      - name: (Keep [^\n]*)$", body)
                         if "\n          name: %s\n" % artifact in step(body, found) + "\n"]
                self.assertEqual(len(keeps), 1, "one step keeps %s" % artifact)
                for line in ("if: always()", "uses: " + self.PIN):
                    self.assertIn("\n        %s\n" % line, keeps[0])
                self.assertIn("\n          path: ${{ runner.temp }}/outcomes.json\n", keeps[0])
                self.assertIn('--outcomes "$env:RUNNER_TEMP\\outcomes.json"', body)
                self.assertFalse(artifact.startswith("seconds-"), "durations.yml would merge it as seconds")
                # --held has a rule for the name, so no job's outcomes are left out of the proof.
                self.assertRegex(sample, "^" + re.sub(r"\\\$\\\{\\\{\\ matrix\\\.[a-z\\-]+\\ \\\}\\\}", "[a-z0-9.]+",
                                                      re.escape(artifact)) + "$")
                self.assertIsNotNone(parts.held_artifact(sample), sample)


if __name__ == "__main__":
    unittest.main()
