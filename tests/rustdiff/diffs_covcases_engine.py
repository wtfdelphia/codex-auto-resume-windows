"""Seat covcases: the watcher's recovery paths the coverage report found unreached (COVERAGE.md T1, T2), compared with
v0.6.26 through the tag's own scenarios.

Each group below names v0.6.26's own test modules or classes whose scenarios reach one of those paths: P16's route for a
conversation the app does not hold (car-engine routes.rs `resume_unloaded`, `after_resume`, `silent`, `silent_proven`,
`unheld_now`), P2's records taken back out of Codex's queue (recordchannel.rs `take_back`), P8's errands and a plug
channel's send behind the launch guard (lib.rs `errand`, plugrecords.rs `guarded_send`), the claim that finds the day's
count or the spacing the gates did not see (announce.rs `cap_delay`), a person's usage request that cannot be served
(freshness.rs `not_served`). Every test of a group runs twice through `twintests.py` - on the reference's Engine (the tag's
`src`, the reference Python) and on car-engine through the scenario proxy - and after every tick and watch the two traces
must hold the same: every table of the state store and of the simulated Codex home, every log line, notification, send,
queue deletion, every question the test's plug was asked and every move it was told, whether the step raised, and the
test's own outcome. A test is the driver here, not the judge: its assertions are compared as one more fact (its outcome).

Not compared: what a test's own objects keep that no product code reads back (a route's `calls` list) - their effects on
the store and on Codex are. The run's own Python runs the Rust side's driver; the product code on that side is car-engine
alone (`engines` must be the proxy's for every harness, so a green here is never two Python engines agreeing).
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import released
from rustdiff import reference

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent
ROOT = TESTS.parent
TWIN = HERE / "twintests.py"
PROXY = "proxy"
RECORD: list[str] = []
# The Rust side's binaries, where the run names them (covmeasure's instrumented build, a CI build folder).
PASSED = ("CODEX_AR_CORE_EXE", "CODEX_AR_HARNESS_EXE", "CARGO_TARGET_DIR", "LLVM_PROFILE_FILE")

# group -> the tag's tests whose scenarios reach it (module, or module.Class)
GROUPS = {
    "routes": ["test_route_unheld", "test_plug_points.UnloadedTests"],
    "records": ["test_plug_record_pause_keeps", "test_plug_record_purposes", "test_plug_records.WaitingTests",
                "test_plug_records.InFlightTests"],
    "errands": ["test_plug_points.ErrandTests", "test_plug_points.TickTests", "test_paused_residents"],
    "sender": ["test_plug_points.SenderTests", "test_plug_points.DeliveryTests"],
    "caps": ["test_dispatch_lock.EngineCountsInTheClaimTests"],
    "usage": ["test_retry_now_usage_review", "test_usage_read_rule"],
    # T2 #1: P11's ledger asked inside core's claim, under core's authorizer (car-store ledger.rs)
    "ledger": ["test_plug_points.LedgerTests"],
}
# Tests run but not compared, each because it drives a Python internal car-engine cannot see (tests/rustdiff/LEDGER's
# rule: never a behavioural difference).
PATCHES_QUIET = "sets engine.quiet_until on the instance; car-engine's quiet hours are its own, never that attribute"
EXCLUDED = {
    "test_plug_points.UnloadedTests.test_a_pause_that_commits_after_the_pre_send_look_stops_the_route_at_the_guard":
        "patches the reference class's Engine.presend_problem; car-engine's own pre-send look is never that attribute",
    "test_plug_points.SenderTests.test_a_channel_that_never_enters_the_guard_is_held_to_it_all_the_same":
        "sets engine.presend_problem on the instance; car-engine's own pre-send look is never that attribute",
    "test_plug_points.SenderTests.test_the_hook_is_never_handed_cores_backend":
        "sets engine.presend_problem on the instance; car-engine's own pre-send look is never that attribute",
    "test_plug_records.WaitingTests.test_each_gate_holds_it_and_says_which": PATCHES_QUIET + " (subtest 'quiet hours')",
    "test_plug_records.WaitingTests.test_a_pause_or_the_conversation_switched_off_before_the_launch_sends_nothing":
        "replaces engine._record_problem with one that calls the proxy's own look from inside car-engine's callback for "
        "it: a call within a call the proxy does not carry (car-engine's claim, look and release are plugrecords.rs's, "
        "line for line plugrecords.py's)",
    "test_plug_points.ErrandTests.test_its_guard_permits_its_one_write_with_recovery_on_and_nothing_holding_it":
        "sets engine.policy_values and engine.quiet_until on the instance (subtests 'policy_observe_only', "
        "'quiet_hours'); car-engine holds neither attribute",
    "test_plug_points.TickTests.test_once_a_tick_the_plug_is_shown_the_store_it_cannot_write":
        "asserts the view handed to P2 and to P8 is one Python object; the proxy hands each hook a view of its own",
    "test_plug_points.TickTests.test_the_standard_edition_reads_no_consent_for_an_outcome_it_asks_nobody_about":
        "patches the reference class's Engine.allowed and counts the Python store connection's SQL statements",
    "test_retry_now_usage_review.ReviewTests.test_quiet_hours_do_not_promise_a_check_they_never_make": PATCHES_QUIET,
}
# CODEX_AR_COVCASES_ONLY=group,group: only those groups (a mutation check's quick run).
ONLY = tuple(each for each in os.environ.get("CODEX_AR_COVCASES_ONLY", "").split(",") if each)


# src files this checkout may have otherwise than the tag: each carries a maintainer's decision that car-store carries too,
# so the Rust side's driver (the checkout's src) holds it as the product does, and any difference it makes in a trace
# is held to intended.json like every other.
DECIDED = {
    # The fork's relay mode (settings relay_mode, off by default; DECISIONS.md "Relay mode for API-key relay
    # services (fork)"): the Python reference carries it as the Rust core does, so the driver holds it too; a trace
    # it moves is held to intended.json like every other, and the fields it adds to an answer come out at the
    # comparison entry (nu13/intended without_relay).
    "src/codex_auto_resume/codex/appserver.py": "relay mode (fork): the goal methods relay goal resume asks",
    "src/codex_auto_resume/codex/goals.py": "relay mode (fork): a paused goal set active again",
    "src/codex_auto_resume/codex/transport.py": "relay mode (fork): the goal methods on the wire",
    "src/codex_auto_resume/codex/usage.py": "relay mode (fork): no account to read usage from, told apart",
    "src/codex_auto_resume/engine/__init__.py": "relay mode (fork): its parts wired in",
    "src/codex_auto_resume/engine/dispatch.py": "relay mode (fork): the no-account exemption and its floors",
    "src/codex_auto_resume/engine/relaygoals.py": "relay mode (fork): the paused-goal resume itself",
    "src/codex_auto_resume/managed.py": "relay mode (fork): an administrator's policy holds it off",
    "src/codex_auto_resume/settings.py": "relay mode (fork): the field, its waits and their keeping",
    "src/codex_auto_resume/store/claims.py": "issue #73 (maintainer, 2026-12-05): the claim's price read with its parent",
    "src/codex_auto_resume/store/validate.py": "issue #73 (maintainer, 2026-12-05): a usage limit after progress spends no "
                                               "link of its chain (progress_link)",
    # Decision 16 (maintainer, 2026-12-10; engask, 6daf4d571, in dev since beta.5 - after these groups were last run): a
    # discovery asks the running app once which engine it runs (config.answered_once). Only discovery reads it, and a
    # named engine asks nothing more than before: every process of this family runs with CODEX_AUTO_RESUME_CODEX_EXE named
    # (refguard.environment), and the groups' engines are car-engine's through the proxy. Seat rdfix.
    "src/codex_auto_resume/compat/probes.py": "decision 16 (maintainer, 2026-12-10): discover asks the running app once",
    "src/codex_auto_resume/config.py": "decision 16 (maintainer, 2026-12-10): answered_once, the app asked once per discovery",
    "src/codex_auto_resume/runtime/app.py": "decision 16 (maintainer, 2026-12-10): App.backend asks the running app once",
    # O4 (maintainer, 2026-11-28, audit O1-O5 as recommended): one key added to every catalog, power.unavailable.no_power_action,
    # which only the Dashboard's power card reads; no engine scenario reads a catalog word. catjson (maintainer, 2026-12-09):
    # three more, the beta words car-words' beta.rs held (reason.channel_not_taken, selfcheck.unknown_label and .pointer),
    # read by the Rust core alone; the Python driver never reads them.
    "src/codex_auto_resume/locales/ar.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/cs.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/de.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/en.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/es.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/fa.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/fr.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/he.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/hu.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/id.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/it.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/ja.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/ko.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/pl.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/pt-BR.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/ru.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/th.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/tr.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/uk.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/vi.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/zh-CN.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
    "src/codex_auto_resume/locales/zh-TW.json": "O4 (maintainer, 2026-11-28): the power card's no_power_action line; catjson: the moved beta words",
}
# maintainerword (the maintainer, 2026-12-08: "owner" -> "maintainer", the frozen copy included): these src files differ
# from the tag in comments, docstrings and the panel's CSS and JS comments alone - no statement, no string the code
# reads, no trace moves. store/validate.py carries #73 as well: its entry keeps that reason and adds this one.
MAINTAINERWORD = (
    "src/codex_auto_resume/brand/days.py",
    "src/codex_auto_resume/brand/scale.py",
    "src/codex_auto_resume/brand/shape.py",
    "src/codex_auto_resume/brand/tokens.py",
    "src/codex_auto_resume/checkup.py",
    "src/codex_auto_resume/codex/layout.py",
    "src/codex_auto_resume/codex/pairing.py",
    "src/codex_auto_resume/codex/values.py",
    "src/codex_auto_resume/commands/install.py",
    "src/codex_auto_resume/commands/status.py",
    "src/codex_auto_resume/continuation.py",
    "src/codex_auto_resume/control/actions.py",
    "src/codex_auto_resume/control/policy.py",
    "src/codex_auto_resume/control/watcher.py",
    "src/codex_auto_resume/control/wire.py",
    "src/codex_auto_resume/controlcli.py",
    "src/codex_auto_resume/domain/ids.py",
    "src/codex_auto_resume/domain/plughands.py",
    "src/codex_auto_resume/domain/plugwords.py",
    "src/codex_auto_resume/domain/vocabulary.py",
    "src/codex_auto_resume/engine/freshness.py",
    "src/codex_auto_resume/engine/kinds.py",
    "src/codex_auto_resume/engine/options.py",
    "src/codex_auto_resume/engine/outcome.py",
    "src/codex_auto_resume/engine/recordchannel.py",
    "src/codex_auto_resume/homes.py",
    "src/codex_auto_resume/l10n.py",
    "src/codex_auto_resume/ladder.py",
    "src/codex_auto_resume/mcp/assets/panel.css",
    "src/codex_auto_resume/mcp/assets/panel.js",
    "src/codex_auto_resume/notice_card.py",
    "src/codex_auto_resume/notice_kinds.py",
    "src/codex_auto_resume/notifier.py",
    "src/codex_auto_resume/ownvalues.py",
    "src/codex_auto_resume/runtime/loop.py",
    "src/codex_auto_resume/settings_schema.py",
    "src/codex_auto_resume/shortcut.py",
    "src/codex_auto_resume/store/reporting.py",
    "src/codex_auto_resume/store/schedule.py",
    "src/codex_auto_resume/store/validate.py",
    "src/codex_auto_resume/tray_place.py",
    "src/codex_auto_resume/ui/popup/gdiplus.py",
    "src/codex_auto_resume/ui/popup/layers.py",
    "src/codex_auto_resume/ui/popup/menuplan.py",
    "src/codex_auto_resume/ui/popup/menuwindow.py",
    "src/codex_auto_resume/ui/popup/model.py",
    "src/codex_auto_resume/ui/tray/clicks.py",
    "src/codex_auto_resume/ui/tray/dashboard.py",
    "src/codex_auto_resume/ui/tray/menu.py",
    "src/codex_auto_resume/ui/tray/tipcard.py",
    "src/codex_auto_resume/ui/tray/tipplan.py",
    "src/codex_auto_resume/ui/tray/words.py",
    "src/codex_auto_resume/ui/words.py",
    "src/codex_auto_resume/win/kernel.py",
)
WORDING = "maintainerword (maintainer, 2026-12-08): wording owner -> maintainer, comments and docstrings only"
for _path in MAINTAINERWORD:
    DECIDED[_path] = DECIDED[_path] + "; " + WORDING if _path in DECIDED else WORDING
del _path


def same_source(tag: str) -> list:
    """The files of src/codex_auto_resume this checkout has otherwise than `tag`, but those DECIDED names (none: the
    Rust side's driver loads the checkout's tests over the checkout's src, which must be the tag's)."""
    found = subprocess.run(["git", "diff", "--name-only", tag, "--", "src/codex_auto_resume"], cwd=str(ROOT),
                           capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    return [line for line in found.stdout.splitlines() if line.strip() and line.strip() not in DECIDED]


def guarded(environment: dict) -> dict:
    """Every Rust-side guard set, whatever the runner had."""
    for name in ("CAR_NO_REAL_ENGINE", "CAR_NO_POWER_ACTION", "CAR_NO_REAL_IPC", "CAR_NO_REAL_LAUNCH",
                 "CAR_NO_REAL_PROCESSES", "CAR_NO_REAL_SECRETS", "CAR_NO_REAL_NETWORK"):
        environment.setdefault(name, "1")
    return environment


def run_side(rust: bool, names: list, scratch: Path) -> dict:
    """One side's traces of `names`, from twintests.py in a process of its own on a scratch profile."""
    profile = scratch / ("rust" if rust else "reference")
    profile.mkdir(parents=True, exist_ok=True)
    out = scratch / ("rust.json" if rust else "reference.json")
    if rust:
        environment = guarded(reference.scratch_environment(profile))
        environment.update({name: os.environ[name] for name in PASSED if os.environ.get(name)})
        environment.setdefault("CAR_NO_REAL_REGISTRY", str(profile / "hives"))
        environment.setdefault("CAR_NO_REAL_TOAST", str(profile / "toasts.txt"))
        environment.update(CODEX_AR_CORE="rust", PYTHONPATH=os.pathsep.join([str(ROOT / "src"), str(TESTS)]))
        argv = [sys.executable, "-X", "utf8", str(TWIN), str(out), *names]
    else:
        source = released.package(reference.TAG)
        environment = guarded(reference.scratch_environment(profile, PYTHONPATH=os.pathsep.join([str(source),
                                                                                                    str(TESTS)])))
        argv = reference.script_command(TWIN, out, *names, paths=[source, TESTS])
    ran = subprocess.run(argv, env=environment, cwd=str(profile), capture_output=True,
                         creationflags=reference.NO_WINDOW, timeout=3600)
    if ran.returncode != 0 or not out.exists():
        raise AssertionError("%s side of %s ended %d:\n%s" % ("the Rust" if rust else "the reference", names,
                                                             ran.returncode, ran.stderr.decode("utf-8", "replace")[-4000:]))
    return json.loads(out.read_text(encoding="utf-8"))


def first_difference(want, got, where="") -> tuple | None:
    if type(want) is not type(got):
        return where or "/", want, got
    if isinstance(want, dict):
        for key in sorted(set(want) | set(got)):
            if key not in want or key not in got:
                return "%s/%s" % (where, key), want.get(key, "<absent>"), got.get(key, "<absent>")
            found = first_difference(want[key], got[key], "%s/%s" % (where, key))
            if found:
                return found
        return None
    if isinstance(want, list):
        for index, (a, b) in enumerate(zip(want, got)):
            found = first_difference(a, b, "%s[%d]" % (where, index))
            if found:
                return found
        if len(want) != len(got):
            return "%s (length)" % where, len(want), len(got)
        return None
    return None if want == got else (where or "/", want, got)


def short(value, limit=700) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return text if len(text) <= limit else text[:limit] + "..."


def compare(group: str) -> tuple:
    """(problems, counts) for one group: every test's trace on both sides."""
    names = GROUPS[group]
    with tempfile.TemporaryDirectory(prefix="rustdiff-covcases-") as own:
        scratch = Path(own)
        expected = run_side(False, names, scratch)
        actual = run_side(True, names, scratch)
    problems = []
    if any(engine != PROXY for engine in actual["engines"]) or not actual["engines"]:
        problems.append("the Rust side's harnesses ran %s, not car-engine through the proxy alone" % actual["engines"])
    if PROXY in expected["engines"]:
        problems.append("the reference's harnesses ran the proxy: %s" % expected["engines"])
    if Path(expected["product"]).resolve() == (ROOT / "src" / "codex_auto_resume").resolve():
        problems.append("the reference ran this checkout's src, not the tag's")
    steps = harnesses = excluded = 0
    for test in sorted(set(expected["tests"]) | set(actual["tests"])):
        if test in EXCLUDED:
            excluded += 1
            continue
        want, got = expected["tests"].get(test), actual["tests"].get(test)
        if want is None or got is None:
            problems.append("%s ran on one side only" % test)
            continue
        if want["outcome"] not in ("ok", "skip"):
            problems.append("%s: the tag's own test is %s on the tag: %s" % (test, want["outcome"], want["detail"]))
            continue
        if want["outcome"] != got["outcome"]:
            problems.append("%s: %s on the reference, %s on Rust: %s" % (test, want["outcome"], got["outcome"],
                                                                          got["detail"]))
            continue
        difference = first_difference(want["harnesses"], got["harnesses"])
        if difference:
            where, a, b = difference
            problems.append("%s at %s:\n  reference %s\n  rust      %s" % (test, where, short(a), short(b)))
            continue
        harnesses += len(want["harnesses"])
        steps += sum(len(each) for each in want["harnesses"])
    if expected.get("subtests") != actual.get("subtests") and not set(expected.get("subtests") or {}) | set(
            actual.get("subtests") or {}) <= {name + "#subtests" for name in EXCLUDED}:
        problems.append("subtests differ: reference %s, rust %s" % (short(expected.get("subtests")),
                                                                    short(actual.get("subtests"))))
    return problems, {"tests": len(expected["tests"]), "harnesses": harnesses, "steps": steps, "excluded": excluded,
                      "skipped": sorted(name for name, found in expected["tests"].items() if found["outcome"] == "skip"),
                      "python": expected["python"]}


class CovCasesEngineDiff(unittest.TestCase):
    """One test per group: the tag's scenarios, traced on both engines."""

    maxDiff = None

    def check(self, group):
        if ONLY and group not in ONLY:
            self.skipTest("CODEX_AR_COVCASES_ONLY")
        changed = same_source(reference.TAG)
        self.assertEqual(changed, [], "this checkout's src differs from %s: the Rust side's driver would not be the "
                                      "tag's" % reference.TAG)
        started = time.monotonic()
        problems, counts = compare(group)
        RECORD.append("covcases engine %s: %d tests (%d not compared: EXCLUDED), %d harnesses, %d steps equal "
                      "(reference %s on python %s)%s, %.0f s"
                      % (group, counts["tests"], counts["excluded"], counts["harnesses"], counts["steps"], reference.TAG,
                         counts["python"],
                         ", skipped on both: %s" % counts["skipped"] if counts["skipped"] else "",
                         time.monotonic() - started))
        self.assertEqual(problems, [], "\n".join(problems[:8]))

    def test_routes(self):
        self.check("routes")

    def test_records(self):
        self.check("records")

    def test_errands(self):
        self.check("errands")

    def test_sender(self):
        self.check("sender")

    def test_caps(self):
        self.check("caps")

    def test_usage(self):
        self.check("usage")

    def test_ledger(self):
        self.check("ledger")


if __name__ == "__main__":
    unittest.main()
