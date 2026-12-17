"""The rustdiff families on CI (seat diffci; the maintainer's T6 of 2026-12-06, option a): .github/workflows/rustdiff.yml runs
every family of tests/rustdiff against v0.6.26 weekly on dev and in the release run, and release.yml publishes nothing
unless that call passed - gate check 1 (DECISIONS.md "When the port may go to dev and main") made automatic.

What these tests hold, each as text (no PyYAML: the YAML itself is parsed by test_workflow_privilege's YamlShapeTests):
- the triggers: a weekly schedule on another day than python-lanes.yml's, a dispatch, and a call; the schedule tests dev;
- least privilege: contents: read and nothing else, no secret, no token kept, a concurrency group, a limit on every job,
  the release's own Python pin;
- the real-world guards: every guard car-platform knows, for every job, and the two that name a path set before any diff;
- CODEX_AR_LIVE_WMI on exactly one step, the live holder's, which must really run;
- the release run: its `rustdiff` job calls this workflow, and `publish` waits for it and its gate's word;
- the parts: the matrix is PARTS long, every family lands in exactly one part, and the deal is run.py's, by the seconds;
- every held-ledger holder under tests/rustdiff is run by a part or by the live job;
- the build makes every program the harness would otherwise build on demand, and hands it to the parts;
- run.py's steady environment (seat rdfix): a short TEMP spelled out and no bytecode written, before any family loads.
"""
from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest

import workflow_conditions

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
HARNESS = ROOT / "tests" / "rustdiff"
REPOSITORY_GUARD = "github.repository == 'wtfdelphia/codex-auto-resume-windows'"
CHECKOUT_REF = "${{ inputs.ref || (github.event_name == 'schedule' && 'dev' || '') }}"
# The guards that are "1" for every job (the workflow's env); the two that name a path are set per job (GITHUB_ENV).
FLAG_GUARDS = ("CAR_NO_POWER_ACTION", "CAR_NO_REAL_ENGINE", "CAR_NO_REAL_POWER", "CAR_NO_REAL_LAUNCH",
               "CAR_NO_REAL_PROCESSES", "CAR_NO_REAL_SECRETS", "CAR_NO_REAL_NETWORK", "CAR_NO_REAL_IPC")
PATH_GUARDS = ("CAR_NO_REAL_REGISTRY", "CAR_NO_REAL_TOAST")
LIVE = "CODEX_AR_LIVE_WMI"


def text(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8").replace("\r\n", "\n")


def code(source: str) -> str:
    """The workflow without its comment lines: what runs, not what is said of it."""
    return "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#")) + "\n"


def job(source: str, name: str) -> str:
    """One job's text, from its key to the next job key or the end."""
    body = source[re.search(r"(?m)^jobs:\s*$", source).end():]
    start = re.search(r"(?m)^  %s:\s*$" % re.escape(name), body)
    if not start:
        raise AssertionError("job %s not found" % name)
    rest = body[start.end():]
    end = re.search(r"(?m)^  [A-Za-z0-9_-]+:\s*$", rest)
    return rest[:end.start()] if end else rest


def jobs(source: str) -> list:
    body = source[re.search(r"(?m)^jobs:\s*$", source).end():]
    return re.findall(r"(?m)^  ([A-Za-z0-9_-]+):\s*$", body)


def steps(block: str) -> list:
    """[(name or uses, text)] of a job's steps, comment lines left out."""
    found = []
    for chunk in re.split(r"(?m)^      - ", block)[1:]:
        named = re.match(r"(?:name: (.+)|uses: ([^\s#]+))", chunk)
        lines = [line for line in chunk.splitlines() if not line.lstrip().startswith("#")]
        found.append(((named.group(1) or named.group(2)).strip(), "\n".join(lines) + "\n"))
    return found


def condition(block: str) -> str:
    found = re.search(r"(?m)^    if: (.*)$", block)
    if found is None:
        raise AssertionError("no if")
    value = found.group(1).strip()
    return value[3:-2].strip() if value.startswith("${{") and value.endswith("}}") else value


def env_keys(block: str) -> list:
    """Every `NAME: value` set in an env: map of the block (any depth), as (name, value)."""
    found = []
    for env in re.finditer(r"(?m)^( *)env:\n((?:\1  .*\n)+)", block):
        for line in env.group(2).splitlines():
            pair = re.match(r"^ *([A-Z][A-Z0-9_]*): ?(.*)$", line)
            if pair and len(line) - len(line.lstrip()) == len(env.group(1)) + 2:
                found.append((pair.group(1), pair.group(2).strip()))
    return found


def harness_run():
    """tests/rustdiff/run.py as a module of its own (the folder is no package)."""
    name = "rustdiff_run_for_diff_ci"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, HARNESS / "run.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return sys.modules[name]


def parts_count(source: str) -> int:
    return int(re.search(r'(?m)^          PARTS: "(\d+)"\s*$', job(source, "diff")).group(1))


def live_patterns(source: str) -> list:
    """The -k patterns of the live job's run.py step."""
    for _, block in steps(job(source, "live-wmi")):
        if "tests/rustdiff/run.py" in block:
            return re.findall(r" -k (\S+)", block)
    return []


def holders(ledger: dict) -> list:
    """Every (family, name) a held-ledger entry's `by` names under tests/rustdiff: `tests/rustdiff/<family>.py <Name>` and
    the shorter `<family> <Name>` the twins lists use."""
    found = []
    for entry in ledger.values():
        if not isinstance(entry, dict):
            continue
        by = str(entry.get("by", ""))
        for match in re.finditer(r"(?:tests/rustdiff/)?\b((?:diffs\w*|\w+_diffs))(?:\.py)?\s+([A-Z]\w*|test_\w+)", by):
            if by.startswith("tests/rustdiff/") or "tests/rustdiff/" + match.group(1) in by or match.start() > 0:
                found.append((match.group(1), match.group(2)))
    return sorted(set(found))


def defined(family: str) -> set:
    """The classes and test methods a family's file defines."""
    tree = ast.parse((HARNESS / (family + ".py")).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            names.add(node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            names.add(node.name)
    return names


class TriggersTests(unittest.TestCase):
    def setUp(self):
        self.source = text("rustdiff.yml")
        self.on = self.source[self.source.index("\non:"):self.source.index("\npermissions:")]

    def test_a_weekly_schedule_a_dispatch_and_a_call_and_nothing_else(self):
        self.assertEqual(re.findall(r"(?m)^  ([a-z_]+):", self.on), ["schedule", "workflow_dispatch", "workflow_call"])
        for other in ("push:", "pull_request", "workflow_run", "pull_request_target"):
            self.assertNotIn(other, self.on)

    def test_once_a_week_and_never_beside_the_python_lanes(self):
        crons = re.findall(r'(?m)^    - cron: "([^"]+)"', self.on)
        self.assertEqual(len(crons), 1)
        minute, hour, day, month, weekday = crons[0].split()
        self.assertEqual((day, month), ("*", "*"))
        self.assertRegex(weekday, r"^[0-6]$", "one day of the week")
        python_lanes = re.findall(r'(?m)^    - cron: "([^"]+)"', text("python-lanes.yml"))
        self.assertEqual(len(python_lanes), 1)
        self.assertNotEqual(weekday, python_lanes[0].split()[4], "another day than python-lanes.yml's Sunday run")

    def test_the_weekly_run_tests_dev_and_a_release_its_own_ref(self):
        refs = re.findall(r"(?m)^          ref: (.+)$", self.source)
        self.assertEqual(len(refs), len(re.findall(r"uses: actions/checkout@", self.source)))
        self.assertEqual(set(refs), {CHECKOUT_REF})
        for event, given, wanted in (("schedule", "", "dev"), ("workflow_dispatch", "", ""),
                                     ("push", "refs/tags/v1.2.3", "refs/tags/v1.2.3")):
            with self.subTest(event=event):
                values = {"inputs.ref": given, "github.event_name": event}
                self.assertEqual(workflow_conditions.evaluate(CHECKOUT_REF, values) or "", wanted)

    def test_the_call_takes_the_release_and_its_ref_and_answers_the_gates_word(self):
        call = self.on[self.on.index("  workflow_call:"):]
        self.assertRegex(call, r"(?m)^      release:\n(?:        .*\n)*?        type: boolean\n")
        self.assertRegex(call, r"(?m)^      ref:\n(?:        .*\n)*?        type: string\n")
        self.assertIn("value: ${{ jobs.release-gate.outputs.tested }}", call)


class PrivilegeTests(unittest.TestCase):
    def setUp(self):
        self.source = text("rustdiff.yml")

    def test_it_can_only_read(self):
        self.assertRegex(self.source, r"(?m)^permissions:\n  contents: read\n")
        self.assertEqual(re.findall(r"(?m)^ *permissions:", self.source), ["permissions:"])
        self.assertNotRegex(self.source, r"(?m)^\s+[a-z-]+: write\s*$")
        for forbidden in ("secrets", "github.token", "GITHUB_TOKEN", "GH_TOKEN", "id-token", "attestations"):
            self.assertNotIn(forbidden, self.source)
        checkouts = len(re.findall(r"uses: actions/checkout@", self.source))
        self.assertGreater(checkouts, 0)
        self.assertEqual(self.source.count("persist-credentials: false"), checkouts)

    def test_a_concurrency_group_that_never_holds_or_cancels_a_release(self):
        self.assertIn("concurrency:\n  group: rustdiff-${{ inputs.release && 'release-' || '' }}${{ github.ref }}\n"
                      "  cancel-in-progress: false\n", self.source)
        self.assertNotIn("github.workflow", code(self.source))

    def test_every_job_is_bounded_and_runs_only_here(self):
        names = jobs(self.source)
        self.assertEqual(names, ["build", "diff", "live-wmi", "release-gate"])
        for name in names:
            block = job(self.source, name)
            with self.subTest(job=name):
                self.assertRegex(block, r"(?m)^    timeout-minutes: \d+$")
                self.assertLessEqual(int(re.search(r"timeout-minutes: (\d+)", block).group(1)), 90)
                self.assertTrue(condition(block).startswith(REPOSITORY_GUARD), condition(block))

    def test_the_releases_python_to_the_patch_wherever_python_is_set_up(self):
        pins = re.findall(r'(?m)^          python-version: "([^"]+)"$', self.source)
        self.assertEqual(len(pins), len(re.findall(r"uses: actions/setup-python@", self.source)))
        self.assertEqual(set(pins), {"3.14.10"})
        self.assertNotIn("check-latest", self.source)
        self.assertIn('python-version: "3.14.10"', job(text("rust.yml"), "rust-core"), "the pin rust.yml's suites use")


class GuardsTests(unittest.TestCase):
    def setUp(self):
        self.source = text("rustdiff.yml")
        self.top = self.source[:re.search(r"(?m)^jobs:\s*$", self.source).start()]

    def test_every_guard_car_platform_knows_is_named_here(self):
        known = set()
        for path in (ROOT / "rust" / "crates" / "car-platform" / "src").glob("*.rs"):
            known.update(re.findall(r'"(CAR_NO_REAL_[A-Z]+)"', path.read_text(encoding="utf-8")))
        self.assertTrue(known)
        self.assertEqual(known, set(FLAG_GUARDS + PATH_GUARDS) - {"CAR_NO_POWER_ACTION"})

    def test_the_flag_guards_are_set_for_every_job(self):
        workflow_env = dict(env_keys(self.top))
        for guard in FLAG_GUARDS:
            with self.subTest(guard):
                self.assertEqual(workflow_env.get(guard), '"1"')

    def test_the_path_guards_are_set_before_any_diff_runs(self):
        for name in ("diff", "live-wmi"):
            listed = steps(job(self.source, name))
            runs = [index for index, (_, block) in enumerate(listed) if "tests/rustdiff/run.py" in block]
            sets = [index for index, (_, block) in enumerate(listed)
                    if all("%s=" % guard in block for guard in PATH_GUARDS) and "$env:GITHUB_ENV" in block]
            with self.subTest(job=name):
                self.assertEqual(len(runs), 1)
                self.assertEqual(len(sets), 1)
                self.assertLess(sets[0], runs[0])
                block = listed[sets[0]][1]
                self.assertIn('Join-Path $env:RUNNER_TEMP "guards"', block)
                self.assertIn("New-Item -ItemType Directory -Force", block)

    def test_no_job_or_step_lifts_a_guard(self):
        named = [(key, value) for key, value in env_keys(self.source) if key in FLAG_GUARDS + PATH_GUARDS]
        self.assertEqual(sorted(named), sorted((guard, '"1"') for guard in FLAG_GUARDS))
        body = code(self.source)[re.search(r"(?m)^jobs:\s*$", code(self.source)).end():]
        for guard in FLAG_GUARDS:
            with self.subTest(guard):
                self.assertNotIn(guard, body, "set once, for every job, and never again")

    def test_only_the_named_cases_run_without_their_guard_and_only_on_ci(self):
        run = harness_run()
        for name, guards in run.UNGUARDED.items():
            family, cls = name.split(".")
            with self.subTest(name):
                self.assertIn(family, run.families())
                self.assertIn(cls, defined(family))
                self.assertTrue(guards)
                self.assertLessEqual(set(guards), set(FLAG_GUARDS + PATH_GUARDS) - {"CAR_NO_REAL_ENGINE",
                                                                                     "CAR_NO_POWER_ACTION"})
        self.assertEqual(set(run.UNGUARDED["diffs_advmw.MwLiveTests"]), {"CAR_NO_REAL_LAUNCH"})

        class SpawnDiff(unittest.TestCase):
            def test_a(self):
                pass

        class Other(unittest.TestCase):
            def test_b(self):
                pass

        SpawnDiff.__module__ = "rustdiff.diffs_spawnfix2"
        Other.__module__ = "rustdiff.diffs_spawnfix2"
        suite = unittest.TestSuite([unittest.TestSuite([Other("test_b"), SpawnDiff("test_a")])])
        here = run.unguarded_plan(suite, {})
        self.assertEqual([(guards, [test.id() for test in share]) for guards, share in here],
                         [((), [Other("test_b").id(), SpawnDiff("test_a").id()])], "a person's PC lifts nothing")
        on_ci = run.unguarded_plan(suite, {"GITHUB_ACTIONS": "true"})
        self.assertEqual([(guards, [test.id() for test in share]) for guards, share in on_ci],
                         [((), [Other("test_b").id()]), (("CAR_NO_REAL_LAUNCH",), [SpawnDiff("test_a").id()])])
        environ = {"CAR_NO_REAL_LAUNCH": "1", "CAR_NO_REAL_ENGINE": "1"}
        with contextlib.redirect_stdout(io.StringIO()):
            with run.Lifted(("CAR_NO_REAL_LAUNCH",), environ):
                self.assertEqual(environ, {"CAR_NO_REAL_ENGINE": "1"})
        self.assertEqual(environ, {"CAR_NO_REAL_LAUNCH": "1", "CAR_NO_REAL_ENGINE": "1"})

    def test_the_engine_path_is_the_harnesss_as_in_rust_yml(self):
        # rust.yml sets no CODEX_AUTO_RESUME_CODEX_EXE; refguard.environment() puts it where no codex.exe is, over
        # whatever the runner has, in every environment either side of a diff is started with.
        self.assertNotIn("CODEX_AUTO_RESUME_CODEX_EXE", code(self.source))
        self.assertNotIn("CODEX_AUTO_RESUME_CODEX_EXE", code(text("rust.yml")))
        refguard = (HARNESS / "refguard.py").read_text(encoding="utf-8")
        self.assertIn("    out[ENGINE_VARIABLE] = NO_CODEX\n", refguard)
        self.assertIn("refguard.environment(environment, **extra)", (HARNESS / "reference.py").read_text(encoding="utf-8"))


class LiveWmiTests(unittest.TestCase):
    def setUp(self):
        self.source = text("rustdiff.yml")

    def test_the_variable_is_set_on_exactly_one_step_the_live_holders(self):
        self.assertEqual([key for key, _ in env_keys(self.source) if key == LIVE], [LIVE])
        self.assertEqual(len(re.findall(r"(?m)^\s+%s:" % LIVE, self.source)), 1)
        holding = [(name, block) for name, block in steps(job(self.source, "live-wmi")) if LIVE in block]
        self.assertEqual(len(holding), 1)
        block = holding[0][1]
        self.assertIn('%s: "1"' % LIVE, block)
        self.assertIn("python -X utf8 tests/rustdiff/run.py --reference v0.6.26 -k MwLiveTests --no-skips", block)
        for name in ("build", "diff", "release-gate"):
            with self.subTest(job=name):
                self.assertNotIn(LIVE + ":", job(self.source, name))
        self.assertNotRegex(text("rust.yml"), r"(?m)^\s+%s:" % LIVE)

    def test_the_live_pattern_takes_every_class_that_waits_for_the_variable(self):
        waiting = set()
        for path in HARNESS.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            for found in re.finditer(r"@unittest\.skipUnless\([^)]*%s[^@]*?\nclass (\w+)" % LIVE, source, re.S):
                waiting.add((path.stem, found.group(1)))
        self.assertEqual(waiting, {("diffs_advmw", "MwLiveTests")})
        patterns = live_patterns(self.source)
        self.assertEqual(patterns, ["MwLiveTests"])
        for family, name in waiting:
            self.assertTrue(any(pattern in "rustdiff.%s.%s" % (family, name) for pattern in patterns))

    def test_no_skips_fails_a_holder_that_did_not_run(self):
        run = harness_run()
        self.assertIsNone(run.no_skips_refusal({"rustdiff.diffs_advmw.MwLiveTests.test_live": "pass"}))
        self.assertIn("skipped", run.no_skips_refusal({"rustdiff.diffs_advmw.MwLiveTests.test_live": "skip"}))
        self.assertIn("no test was selected", run.no_skips_refusal({}))


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.release = text("release.yml")
        self.call, self.publish = job(self.release, "rustdiff"), job(self.release, "publish")

    def test_the_release_calls_it_read_only_on_its_own_ref(self):
        self.assertIn("    uses: ./.github/workflows/rustdiff.yml\n", self.call)
        self.assertIn("      release: true\n", self.call)
        self.assertIn("      ref: ${{ github.event.inputs.ref || github.ref }}\n", self.call)
        self.assertRegex(self.call, r"(?m)^    permissions:\n      contents: read\n")
        self.assertNotIn("secrets", self.call)
        self.assertEqual(condition(self.call), "github.event.repository.private != true")

    def publishes(self, rustdiff="success", tested="true", private=False, build="success", cancelled=False,
                  event="push", tagged=True) -> bool:
        values = {"github.event_name": event, "github.ref": "refs/tags/v1.2.3" if tagged else "refs/heads/dev",
                  "cancelled()": cancelled, "needs.build.result": build, "needs.rustdiff.result": rustdiff,
                  "needs.rustdiff.outputs.tested": tested, "github.event.repository.private": private}
        return bool(workflow_conditions.evaluate(condition(self.publish), values))

    def test_nothing_is_published_unless_every_diff_passed(self):
        self.assertRegex(self.publish, r"(?m)^    needs: \[build, rustdiff\]$")
        self.assertTrue(self.publishes())
        for rustdiff, tested in (("failure", ""), ("cancelled", ""), ("skipped", ""), ("success", ""),
                                 ("success", None), ("failure", "true")):
            with self.subTest(rustdiff=rustdiff, tested=tested):
                self.assertFalse(self.publishes(rustdiff=rustdiff, tested=tested))
        # A private copy, where the call does not run: as before, the build alone.
        self.assertTrue(self.publishes(rustdiff="skipped", tested="", private=True))
        self.assertFalse(self.publishes(rustdiff="failure", tested="", private=True))
        # And everything publish asked before still holds.
        self.assertFalse(self.publishes(build="failure"))
        self.assertFalse(self.publishes(event="workflow_dispatch"))
        self.assertFalse(self.publishes(tagged=False))
        self.assertFalse(self.publishes(cancelled=True))

    def test_the_gate_speaks_only_when_every_job_of_the_call_passed(self):
        source = text("rustdiff.yml")
        gate = job(source, "release-gate")
        self.assertEqual(condition(gate), REPOSITORY_GUARD + " && inputs.release")
        needed = re.search(r"(?m)^    needs: \[([^\]]*)\]$", gate).group(1).split(", ")
        self.assertEqual(sorted(needed), sorted(name for name in jobs(source) if name != "release-gate"))
        for function in ("always()", "failure()", "cancelled()", "success()"):
            self.assertNotIn(function, gate)
        self.assertIn('run: echo "tested=true" >> "$GITHUB_OUTPUT"', gate)


class PartsTests(unittest.TestCase):
    def setUp(self):
        self.source = text("rustdiff.yml")
        self.run = harness_run()
        self.count = parts_count(self.source)

    def test_the_matrix_is_every_part(self):
        diff = job(self.source, "diff")
        parts = re.search(r"(?m)^        part: \[([0-9, ]+)\]\s*$", diff)
        self.assertEqual([int(each) for each in parts.group(1).split(",")], list(range(1, self.count + 1)))
        self.assertIn("fail-fast: false", diff)
        self.assertIn("run: python -X utf8 tests/rustdiff/run.py --reference v0.6.26 --part \"$PART/$PARTS\" -v "
                      "--annotate --report \"$RUNNER_TEMP/rustdiff-report.json\" --seconds "
                      "\"$RUNNER_TEMP/rustdiff-seconds.json\"\n", diff)

    def test_the_families_are_every_module_the_run_loads(self):
        files = {path.stem for path in HARNESS.glob("diffs*.py")} | {path.stem for path in HARNESS.glob("*_diffs.py")}
        files = {name for name in files if name == "diffs" or name.startswith("diffs_") or name.endswith("_diffs")}
        self.assertEqual(sorted(self.run.families()), sorted(files))
        self.assertEqual(self.run.families()[0], "diffs")

    def test_every_family_lands_in_exactly_one_part(self):
        families = self.run.families()
        for count in sorted({1, 2, self.count, 7}):
            with self.subTest(parts=count):
                dealt = self.run.deal(count)
                self.assertEqual(len(dealt), count)
                together = [name for part in dealt for name in part]
                self.assertEqual(sorted(together), sorted(families))
                self.assertEqual(len(together), len(set(together)))
                self.assertTrue(all(dealt))
                self.assertEqual(dealt, self.run.deal(count), "the same families and table, the same parts")

    def test_the_deal_is_test_parts_by_the_seconds(self):
        with tempfile.TemporaryDirectory(prefix="car-diffci-") as scratch:
            table = Path(scratch) / "durations.json"
            names = self.run.families()
            heavy = names[-1]
            planted = {name: 1.0 for name in names}
            planted[heavy] = 100000.0
            table.write_text(json.dumps({"seconds": planted}), encoding="utf-8")
            dealt = self.run.deal(self.count, table)
            self.assertEqual([part for part in dealt if heavy in part], [[heavy]], "a family that takes longer than "
                                                                                    "the rest is a part alone")
            figures = self.run.weights(names, self.run.read_seconds(table))
            self.assertEqual(dealt, self.run.parts_module().deal(names, self.count, figures))
            lines = self.run.list_parts(self.count, table)
            self.assertEqual(len(lines), self.count)
            self.assertTrue(any(line.endswith(": " + heavy) for line in lines))

    def test_a_family_not_measured_weighs_its_tests_at_the_measured_rate(self):
        names = self.run.families()[:3]
        counts = [self.run.test_count(name) for name in names]
        figures = self.run.weights(names, {names[0]: 10.0 * counts[0]})
        self.assertEqual(figures, {names[0]: 10.0 * counts[0], names[1]: 10.0 * counts[1], names[2]: 10.0 * counts[2]})
        nothing = self.run.weights(names, {})
        self.assertEqual(nothing, {name: count * self.run.UNMEASURED_RATE for name, count in zip(names, counts)})

    def test_a_refresh_takes_the_parts_figures_and_drops_what_is_gone(self):
        names = self.run.families()
        with tempfile.TemporaryDirectory(prefix="car-diffci-") as scratch:
            table = Path(scratch) / "durations.json"
            table.write_text(json.dumps({"seconds": {names[0]: 5.0, names[1]: 6.0, "diffs_gone_long_ago": 7.0}}),
                             encoding="utf-8")
            part = Path(scratch) / "seconds.json"
            part.write_text(json.dumps({"part": "1/4", "seconds": {names[1]: 60.04, names[2]: 70.0}}), encoding="utf-8")
            written = self.run.refresh_seconds([part], table)
            self.assertEqual(written, {names[0]: 5.0, names[1]: 60.0, names[2]: 70.0})
            self.assertEqual(json.loads(table.read_text(encoding="utf-8"))["seconds"], written)

    def test_list_parts_runs_nothing_and_a_part_outside_the_count_is_refused(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.run.main(["--list-parts", str(self.count)]), 0)
        self.assertEqual(len(out.getvalue().splitlines()), self.count)
        for wrong in ("5/4", "0/4", "4"):
            with self.subTest(wrong), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    self.run.main(["--part", wrong])

    def test_a_differing_case_is_named_by_its_family_and_case(self):
        line = self.run.annotation("rustdiff.diffs_store.DowngradedUnderTheLockDiff.test_it (case='a')",
                                   "Traceback...\nAssertionError: 1 != 2\n")
        self.assertEqual(line, "::error title=rustdiff diffs_store::diffs_store: DowngradedUnderTheLockDiff.test_it "
                               "(case='a') differs: AssertionError: 1 != 2")
        self.assertEqual(self.run.family_of("setUpClass (rustdiff.platform_diffs.ProbeTests)"), "platform_diffs")
        self.assertNotIn("\n", self.run.annotation("rustdiff.diffs.X.test", "a\nb%\r\n"))


class HeldLedgerTests(unittest.TestCase):
    """A holder no CI job runs holds nothing (seat heldfix's diffs among them): every `by` of tests/held_ledger.json that
    names a case under tests/rustdiff names one a part runs, or the live job."""

    def setUp(self):
        self.source = text("rustdiff.yml")
        self.run = harness_run()
        self.ledger = json.loads((ROOT / "tests" / "held_ledger.json").read_text(encoding="utf-8"))

    def unrun(self, ledger: dict) -> list:
        dealt = {name for part in self.run.deal(parts_count(self.source)) for name in part}
        live = live_patterns(self.source)
        problems = []
        for family, name in holders(ledger):
            if family not in dealt:
                problems.append("%s: no part runs family %s" % (name, family))
            elif name not in defined(family):
                problems.append("%s: %s defines no %s" % (family, family, name))
            elif any(LIVE in block for block in [(HARNESS / (family + ".py")).read_text(encoding="utf-8")]) \
                    and name in {found for found in re.findall(r"\nclass (\w+)", (HARNESS / (family + ".py")).read_text(
                        encoding="utf-8")) if found.startswith("MwLive")} \
                    and not any(pattern in name for pattern in live):
                problems.append("%s.%s waits for %s and the live job does not take it" % (family, name, LIVE))
        return problems

    def test_every_holder_under_tests_rustdiff_is_run(self):
        found = holders(self.ledger)
        self.assertIn(("diffs_advmw", "MwLiveTests"), found)
        self.assertIn(("diffs_coreport2", "PairingDiff"), found)
        by_rustdiff = [entry for entry in self.ledger.values()
                       if isinstance(entry, dict) and str(entry.get("by", "")).startswith("tests/rustdiff/")]
        self.assertTrue(by_rustdiff)
        self.assertEqual(self.unrun(self.ledger), [])

    def test_a_holder_no_part_runs_is_found(self):
        planted = {"about": "", "x.Y.test_z": {"kind": "HELD-ELSEWHERE", "by": "tests/rustdiff/diffs_never_written.py "
                                                                             "NeverDiff: it holds nothing"},
                   "x.Y.test_w": {"kind": "HELD-ELSEWHERE", "by": "tests/rustdiff/diffs_advmw.py NoSuchDiff: a twin"}}
        problems = self.unrun(planted)
        self.assertEqual(len(problems), 2, problems)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.source = text("rustdiff.yml")
        self.build = job(self.source, "build")
        self.step = dict(steps(self.build))["Build both workspaces and every program the diffs start"]

    def harness_examples(self) -> set:
        """Every car-adv or car-adv-bin example a harness module builds on demand when it is not there."""
        found = set()
        for path in HARNESS.glob("*.py"):
            if path.stem.startswith("rediff_"):
                continue  # the seats' proofs, which run.py never loads
            source = path.read_text(encoding="utf-8")
            found.update(re.findall(r'"--example", "(adv\w+|car-core-stub)"', source))
            for constant in re.findall(r'(?m)^EXAMPLES? = (.+)$', source):
                found.update(re.findall(r'"(adv\w+)"', constant))
        return found

    def test_every_program_the_harness_would_build_is_built_and_handed_on(self):
        built = set(re.findall(r"--example ([\w-]+)", self.step)) - {"probe"}
        wanted = self.harness_examples()
        self.assertTrue(wanted)
        self.assertEqual(wanted - built, set(), "built on demand on the part, with no toolchain there")
        upload = dict(steps(self.build))["Keep the binaries for the parts"]
        for name in sorted(wanted):
            with self.subTest(name):
                self.assertIn("advanced/rust/target/release/examples/%s.exe\n" % name, upload)
        # platform_diffs' probe: a debug build where probe_path looks for it.
        self.assertIn("(cd rust && . tools/rustflags.sh && cargo build --locked -p car-platform --example probe)",
                      self.step)
        self.assertIn('core.target_dir() / "debug" / "examples" / "probe.exe"',
                      (HARNESS / "platform_diffs.py").read_text(encoding="utf-8"))
        self.assertIn("rust/target/debug/examples/probe.exe\n", upload)
        for folder in ("rust", "advanced/rust"):
            with self.subTest(folder):
                self.assertIn("(cd %s && . tools/rustflags.sh release && cargo build --release --locked)" % folder,
                              self.step)
                self.assertIn("%s/target/release/*.exe\n" % folder, upload)
        self.assertIn("name: rustdiff-build\n", upload)
        self.assertIn("if-no-files-found: error", upload)

    def test_every_job_that_runs_a_diff_takes_that_build_and_keeps_its_report(self):
        for name, report in (("diff", "rustdiff-part-${{ matrix.part }}"), ("live-wmi", "rustdiff-live-wmi")):
            block = job(self.source, name)
            listed = dict(steps(block))
            with self.subTest(job=name):
                self.assertRegex(block, r"(?m)^    needs: build$")
                take = listed["Take the build"]
                self.assertIn("name: rustdiff-build\n", take)
                self.assertIn("path: .\n", take)
                self.assertIn("fetch-depth: 0", block, "the reference is the tag's own source")
                kept = [text_ for _, text_ in listed.items() if "upload-artifact@" in text_]
                self.assertEqual(len(kept), 1)
                self.assertIn("if: always()", kept[0])
                self.assertIn("name: %s\n" % report, kept[0])


class SteadyEnvironmentTests(unittest.TestCase):
    """Seat rdfix: the first rustdiff run (48893220292) failed parts on a runner's 8.3 short TEMP and on __pycache__
    written into the tag's extracted trees; run.py gives every run this PC's environment before a family is imported."""

    def setUp(self):
        self.run = harness_run()

    def test_a_short_temp_is_spelled_out_and_no_bytecode_is_written(self):
        short = "C:\\Users\\RUNNER~1\\AppData\\Local\\Temp"
        spell = {short: "C:\\Users\\runneradmin\\AppData\\Local\\Temp"}.get
        environ = {"TEMP": short, "TMP": short, "PATH": "x"}
        changed = self.run.steady_environment(environ, spell=lambda path: spell(path, path))
        self.assertEqual(environ, {"TEMP": "C:\\Users\\runneradmin\\AppData\\Local\\Temp",
                                   "TMP": "C:\\Users\\runneradmin\\AppData\\Local\\Temp", "PATH": "x",
                                   "PYTHONDONTWRITEBYTECODE": "1"})
        self.assertEqual(set(changed), {"TEMP", "TMP", "PYTHONDONTWRITEBYTECODE"})
        self.assertEqual(self.run.steady_environment(environ, spell=lambda path: path), {}, "a long TEMP is kept as it is")

    @unittest.skipUnless(sys.platform == "win32", "Windows' own short names")
    def test_windows_spells_out_its_own_short_name(self):
        import ctypes
        from ctypes import wintypes

        with tempfile.TemporaryDirectory(prefix="rdfix-a-folder-name-longer-than-eight-") as folder:
            shorten = ctypes.WinDLL("kernel32").GetShortPathNameW
            shorten.argtypes, shorten.restype = (wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD), wintypes.DWORD
            buffer = ctypes.create_unicode_buffer(1024)
            if not shorten(folder, buffer, 1024) or buffer.value.lower() == folder.lower():
                self.skipTest("this volume makes no 8.3 names")
            self.assertEqual(self.run.long_path(buffer.value).lower(), self.run.long_path(folder).lower())
            self.assertNotIn("~", Path(self.run.long_path(buffer.value)).name)
        self.assertEqual(self.run.long_path("C:\\no\\such\\FOLDER~1"), "C:\\no\\such\\FOLDER~1", "unanswered: as given")

    def test_the_run_settles_it_before_any_family_is_imported(self):
        source = (HARNESS / "run.py").read_text(encoding="utf-8")
        main = source[source.index("def main("):]
        self.assertLess(main.index("steady_environment()"), main.index("import_module(\"rustdiff.\" + name)"))
        self.assertLess(main.index("steady_environment()"), main.index("from rustdiff import core"))


if __name__ == "__main__":
    unittest.main()
