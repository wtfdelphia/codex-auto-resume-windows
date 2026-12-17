"""The 24-hour soak's runner (tests/rustdiff/soak.py, gate check 6; rust/GROUNDWORK.md "Soak").

* the pure parts: the scripted day and its compact form, the memory rule (flat, a leak, handles, threads, too few samples),
  the verdict (a crash, an unanswered event, a duplicate send, everything right);
* the sampler reads a process of ours and refuses one that is not there (`sample_process`);
* the source: every process it starts has CREATE_NO_WINDOW, it names no registry key, no `git push`, no `gh`, never signals
  by name, and its environment keeps the guards (the real-engine switch, the scratch engine path, ProgramW6432 and
  LOCALAPPDATA inside the scratch tree);
* the Codex stand-in (SoakWorld.cs) compiled by csc answers `--version`, `queue --help` and a request over stdio;
* the advanced edition (AdvancedTests; soak_advanced.py): every capability of both registries is armed or left out with a reason,
  the arming sends what the Dashboard sends, the proof names what is missing, the reference of a pair proves itself too, and a
  standard core or a watcher that journalled nothing never passes it;
* the self-check, five minutes: `soak.py --engine rust --hours 0.08` on this tree's built core, every event answered,
  no crash and no second send, and the memory "not judged" (a Rust run alone never is, by the maintainer's parity rule) (skipped where there is no csc, no built `car_core.dll`, or CAR_SOAK_SELFCHECK=0).

Nothing here touches the real install, Codex home, registry or processes: every world is a scratch folder under the
system's temporary folder, and no window is shown.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUSTDIFF = ROOT / "tests" / "rustdiff"
sys.path[:0] = [str(RUSTDIFF), str(ROOT / "tests")]

import soak  # noqa: E402
import soak_advanced  # noqa: E402

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CORE = ROOT / "rust" / "target" / "release"


def samples(minutes: int, private=lambda m: 20 << 20, handles=lambda m: 200, threads=lambda m: 8) -> list:
    return [{"t": m * 60.0, "private": private(m), "handles": handles(m), "threads": threads(m), "cpu_seconds": m * 1.5}
            for m in range(minutes + 1)]


class ScriptTests(unittest.TestCase):
    def test_a_day_is_24_slots_and_the_script_is_the_same_every_time(self):
        first, second = soak.build_script(1.0), soak.build_script(1.0)
        self.assertEqual([(e.at, e.kind) for e in first], [(e.at, e.kind) for e in second])
        self.assertEqual(len(soak.DAY), 24)
        kinds = {e.kind for e in first}
        self.assertEqual(kinds, set(soak.DAY))
        self.assertEqual(kinds, soak.RECOVERIES | soak.SILENCES | {"wake"})
        # every event leaves its answer time before the run ends
        self.assertTrue(all(e.at + soak.ANSWER_SECONDS <= 3600 for e in first))
        self.assertEqual([e.at for e in first], sorted(e.at for e in first))

    def test_twenty_four_hours_are_twenty_four_days(self):
        script = soak.build_script(24.0)
        self.assertEqual(len(script), 24 * 24 - 2)
        self.assertEqual([e.kind for e in script[:24]], soak.DAY)
        self.assertEqual([e.kind for e in script[24:48]], soak.DAY)
        self.assertTrue(all(e.at + soak.ANSWER_SECONDS <= 24 * 3600 for e in script))

    def test_a_run_too_short_for_a_day_takes_the_compact_script(self):
        script = soak.build_script(0.08)
        self.assertEqual([(e.at, e.kind) for e in script], [(float(at), kind) for at, kind in soak.COMPACT])
        self.assertEqual({e.kind for e in script}, soak.RECOVERIES | {"new_conversation", "unauthorized", "wake"})
        self.assertTrue(all(soak.worst_answer(e.kind, e.at) <= 0.08 * 3600 for e in script if e.kind in soak.RECOVERIES))
        # shorter still: only the events that can be answered
        self.assertLess(len(soak.build_script(0.05)), len(script))

    def test_no_recovery_falls_due_while_an_app_cycle_keeps_the_app_closed(self):
        """Seat soakfix (2026-12-11): the first compact script closed the app at 100 s, while its usage limit (3 s), settings
        (30 s) and transient (44 s) fell due; each then waited for the app and the product's state poll past its opening,
        and was answered 280-310 s after its event in v0.6.26 and in Rust alike. In every script the app cycles answer for
        themselves alone."""
        for hours in (0.08, 1.0, 24.0):
            with self.subTest(hours=hours):
                self.assertEqual(soak.blocked_by_app(soak.build_script(hours)), [])
        first = [soak.Event(n, float(at), kind) for n, (at, kind) in enumerate(
            [(3, "usage_limit"), (10, "new_conversation"), (16, "unauthorized"), (24, "wake"), (30, "settings"),
             (44, "transient"), (100, "app_cycle")])]
        self.assertEqual(soak.blocked_by_app(first), [(0, "usage_limit"), (4, "settings"), (5, "transient")])

    def test_every_recovery_is_answered_by_the_product_s_cadence_within_its_deadline(self):
        """The cadence is the product's (runtime/loop.py DEFAULT_POLL 30, options reset_grace_seconds 60,
        state_poll_seconds 60, settle_seconds 10; the same in the port): the latest answer it allows, with the time a tick
        takes left out, is inside each event's deadline in every script, and the compact script's inside its run."""
        self.assertEqual((soak.POLL_SECONDS, soak.RESET_GRACE_SECONDS, soak.STATE_POLL_SECONDS, soak.SETTLE_SECONDS),
                         (30.0, 60.0, 60.0, 10.0))
        self.assertLess(soak.SETTLE_SECONDS, soak.POLL_SECONDS)
        self.assertEqual(soak.APP_CLOSED_SECONDS, 6.0 + soak.RESET_AHEAD + 60.0 + 30.0)
        for hours in (0.08, 1.0, 24.0):
            for event in soak.build_script(hours):
                if event.kind not in soak.RECOVERIES:
                    continue
                deadline = soak.ANSWER_SECONDS + (150 if event.kind == "app_cycle" else 0)
                self.assertLessEqual(soak.worst_answer(event.kind, event.at) - event.at, deadline, (hours, event.kind))
        # the compact script's latest answer, with every one of its sends made in one tick (as measured), inside the
        # run and the self-check's drain (60 s)
        compact = soak.build_script(0.08)
        recoveries = [event for event in compact if event.kind in soak.RECOVERIES]
        latest = max(soak.worst_answer(event.kind, event.at) for event in recoveries)
        self.assertLessEqual(latest + soak.SEND_SECONDS * len(recoveries), 0.08 * 3600 + 60)
        # a usage limit fired at 0: due at 72 s, sent by 102 s, its turn 7 s, two ticks: 169 s
        self.assertEqual(soak.worst_answer("usage_limit", 0.0), 169.0)
        self.assertEqual(soak.send_window("app_cycle", 0.0), (108.0, 198.0))


class MemoryRuleTests(unittest.TestCase):
    """The maintainer's rule (2026-12-01): the Rust run's rise at most v0.6.26's rise on the same script + 1 MiB."""

    MIB = 1 << 20

    def climb(self, rise, base=20 << 20, **counts):
        return samples(60, private=lambda m: base if m < 31 else base + rise, **counts)

    def judge(self, rust, reference):
        return soak.parity_verdict(soak.memory_verdict(rust, 3600.0),
                                   None if reference is None else soak.memory_verdict(reference, 3600.0))

    def test_the_windows_of_a_day_are_its_second_and_its_last_hour(self):
        self.assertEqual(soak.windows(24 * 3600.0), (3600.0, 3600.0))
        warmup, width = soak.windows(3600.0)
        self.assertEqual((warmup, width), (300.0, 1100.0))

    def test_a_run_alone_is_never_judged_flat(self):
        alone = soak.memory_verdict(samples(60), 3600.0)
        self.assertIsNone(alone["flat"])
        self.assertEqual(alone["rise"], 0)
        self.assertIn("not judged", alone["why"])

    def test_at_parity_passes_and_a_rise_past_the_reference_plus_a_mib_fails(self):
        reference = self.climb(3 * self.MIB, base=30 << 20)
        self.assertTrue(self.judge(self.climb(3 * self.MIB), reference)["flat"])
        edge = self.judge(self.climb(4 * self.MIB), reference)
        self.assertTrue(edge["flat"], edge)
        self.assertEqual(edge["allowed_rise"], 4 * self.MIB)
        over = self.judge(self.climb(4 * self.MIB + 1), reference)
        self.assertFalse(over["flat"])
        self.assertIn("more than its rise + 1 MiB", over["why"])

    def test_a_reference_that_fell_is_floored_at_zero_so_the_room_is_never_under_a_mib(self):
        fell = self.climb(-int(0.65 * self.MIB), base=30 << 20)
        edge = self.judge(self.climb(self.MIB), fell)
        self.assertEqual(edge["reference_rise"], -int(0.65 * self.MIB))
        self.assertEqual(edge["allowed_rise"], self.MIB)
        self.assertTrue(edge["flat"], edge)
        self.assertFalse(self.judge(self.climb(self.MIB + 1), fell)["flat"])

    def test_a_leak_fails_against_a_flat_reference_and_the_reference_s_rise_is_its_own(self):
        leak = samples(60, private=lambda m: (20 << 20) + m * (200 << 10))
        self.assertFalse(self.judge(leak, samples(60))["flat"])
        # the same climb in v0.6.26 makes it parity: the rule judges the difference, not the climb
        self.assertTrue(self.judge(leak, samples(60, private=lambda m: (30 << 20) + m * (200 << 10)))["flat"])

    def test_a_missing_or_short_reference_is_not_judged_and_never_a_pass(self):
        for reference in (None, samples(2)):
            with self.subTest(reference=None if reference is None else len(reference)):
                verdict = self.judge(samples(60), reference)
                self.assertIsNone(verdict["flat"])
                self.assertFalse(verdict["judged"])
                self.assertIn("not judged", verdict["why"])
                self.assertFalse(soak.memory_passes(verdict, "rust"))

    def test_handles_and_threads_that_climb_fail_on_their_own_even_at_parity(self):
        handles = self.judge(samples(60, handles=lambda m: 200 if m < 31 else 200 + soak.HANDLE_SLACK + 1), samples(60))
        threads = self.judge(samples(60, threads=lambda m: 8 if m < 31 else 8 + soak.THREAD_SLACK + 1), samples(60))
        self.assertFalse(handles["flat"])
        self.assertIn("handles rose", handles["why"])
        self.assertFalse(threads["flat"])
        self.assertIn("threads rose", threads["why"])

    def test_too_few_samples_in_the_rust_run_fail(self):
        verdict = self.judge(samples(2), samples(60))
        self.assertFalse(verdict["flat"])
        self.assertIn("too few samples", verdict["why"])

    def test_the_python_run_is_the_reference_and_is_not_judged(self):
        verdict = soak.verdict_of([], self.climb(9 * self.MIB), None, 3600.0, [], engine="python")
        self.assertTrue(verdict["passed"], verdict)
        self.assertFalse(verdict["memory"]["judged"])
        self.assertIn("reference run", verdict["memory"]["why"])

    def report(self, rise, engine="rust", hours=1.0):
        verdict = soak.verdict_of([], self.climb(rise), None, 3600.0, [], engine=engine)
        return {"engine": engine, "hours": hours, "slot_seconds": 150.0, "samples": self.climb(rise), "verdict": verdict,
                "started_utc": "x", "child_processes_seen": [], "queue": {"continuations_sent": 0, "deletes": 0}}

    def test_a_finished_report_is_judged_against_the_reference_report_of_the_same_script_only(self):
        rust = self.report(2 * self.MIB)
        self.assertFalse(rust["verdict"]["passed"])            # alone: not judged
        soak.apply_reference(rust, self.report(1 * self.MIB, engine="python"))
        self.assertTrue(rust["verdict"]["passed"], rust["verdict"]["memory"])
        self.assertIn("rise 2.00 MiB; v0.6.26's 1.00 MiB", soak.text_report(rust))
        for other in (self.report(1 * self.MIB, engine="python", hours=2.0), self.report(1 * self.MIB, engine="rust"), None):
            with self.subTest(other=None if other is None else (other["engine"], other["hours"])):
                rust = soak.apply_reference(self.report(2 * self.MIB), other)
                self.assertFalse(rust["verdict"]["passed"])
                self.assertIsNone(rust["verdict"]["memory"]["flat"])
                self.assertIn("memory at parity: not judged", soak.text_report(rust))
        over = soak.apply_reference(self.report(3 * self.MIB), self.report(1 * self.MIB, engine="python"))
        self.assertFalse(over["verdict"]["passed"])

    def test_paired_starts_the_python_reference_on_the_same_script_in_its_own_world(self):
        import argparse
        started = []

        class Fake:
            def __init__(self, command, **kwargs):
                started.append((command, kwargs))

        options = argparse.Namespace(hours=24.0, slot_seconds=150.0, sample_seconds=60.0, drain=300.0, reference=None,
                                     work=None)
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            real = soak.subprocess.Popen
            soak.subprocess.Popen = Fake
            try:
                soak.start_reference(options, Path(folder), "soak-rust-24h-x")
            finally:
                soak.subprocess.Popen = real
            for _, kwargs in started:
                kwargs["stdout"].close()
        command, kwargs = started[0]
        self.assertEqual(command[command.index("--engine") + 1], "python")
        for flag, value in (("--hours", "24.0"), ("--slot-seconds", "150.0"), ("--drain", "300.0"),
                            ("--report-name", "soak-rust-24h-x-reference")):
            self.assertEqual(command[command.index(flag) + 1], value)
        self.assertNotIn("--paired", command)
        self.assertNotIn("--probe", command)
        self.assertEqual(kwargs["creationflags"], NO_WINDOW)
        self.assertNotIn("--edition", command)
        # the reference is a tag's Python, v0.6.26 unless named: this tree's src is v0.6.27's, which pairs with this PC's
        # own Codex app where one runs (seat soakfix)
        self.assertEqual(command[command.index("--reference") + 1], "v0.6.26")


class WarmupTests(unittest.TestCase):
    """Seat soakgrow: both watchers pay a one-time cost on their first continuation (the Rust core's word catalogs, read
    and cached on first use; v0.6.26 rose as much at its first send). Judged against a reference, the reference windows
    open after the warm-up both runs share - the later of their first recoveries answered - so a run whose first send
    fell later than the other's is not failed for when it fell."""

    MIB = 1 << 20

    def series(self, step_at, step=int(1.4 * (1 << 20)), base=14 << 20, total=3600, every=10, climb=0):
        return [{"t": float(t), "private": base + (step if t >= step_at else 0) + int(climb * max(t - step_at, 0) / 60),
                 "handles": 250, "threads": 8, "cpu_seconds": t / 100.0} for t in range(0, total + 1, every)]

    def report(self, series, engine="rust", answered=None, hours=1.0):
        events = [] if answered is None else [
            {"index": 0, "kind": "usage_limit", "ok": True, "answered_s": answered},
            {"index": 1, "kind": "new_conversation", "ok": True, "answered_s": 5.0},
            {"index": 2, "kind": "transient", "ok": False, "answered_s": None}]
        verdict = soak.verdict_of([], series, None, hours * 3600.0, [], engine=engine)
        return {"engine": engine, "hours": hours, "slot_seconds": 150.0, "samples": series, "verdict": verdict,
                "events": events, "started_utc": "x", "child_processes_seen": [],
                "queue": {"continuations_sent": 0, "deletes": 0}}

    def test_the_windows_never_open_before_the_warmup(self):
        self.assertEqual(soak.windows(3600.0), (300.0, 1100.0))
        self.assertEqual(soak.windows(3600.0, 950.0), (950.0, (3600.0 - 950.0) / 3.0))
        self.assertEqual(soak.windows(3600.0, 120.0), (300.0, 1100.0))
        self.assertEqual(soak.windows(24 * 3600.0, 300.0), (3600.0, 3600.0))
        self.assertEqual(soak.windows(288.0, 400.0), (400.0, 0.0))

    def test_the_first_recovery_answered_is_the_earliest_recovery_that_was_answered(self):
        views = [{"kind": "new_conversation", "ok": True, "answered_s": 80.0},
                 {"kind": "wake", "ok": True, "answered_s": 30.0},
                 {"kind": "usage_limit", "ok": False, "answered_s": 90.0},
                 {"kind": "app_cycle", "ok": True, "answered_s": 290.0},
                 {"kind": "transient", "ok": True, "answered_s": 151.5}]
        self.assertEqual(soak.first_recovery_answered(views), 151.5)
        self.assertIsNone(soak.first_recovery_answered(views[:3]))
        self.assertIsNone(soak.first_recovery_answered(None))

    def test_a_first_use_step_after_the_nominal_warmup_is_not_read_as_growth(self):
        # The Rust run's first send fell at 900 s (its step +1.4 MiB), v0.6.26's at 100 s (+1.4 MiB): the same cost.
        rust, reference = self.report(self.series(900), answered=950.0), self.report(
            self.series(100), engine="python", answered=150.0)
        judged = soak.apply_reference(rust, reference)
        memory = judged["verdict"]["memory"]
        self.assertTrue(judged["verdict"]["passed"], memory)
        self.assertEqual((memory["shared_warmup_s"], memory["warmup_s"]), (950.0, 950.0))
        self.assertEqual((memory["first_recovery_answered_s"], memory["reference_first_recovery_answered_s"]),
                         (950.0, 150.0))
        self.assertIn("warm-up both runs share", soak.text_report(judged))
        # the same two runs judged over the nominal windows read the step as a 1.4 MiB rise against v0.6.26's none
        blind = soak.apply_reference(self.report(self.series(900)), self.report(self.series(100), engine="python"))
        self.assertFalse(blind["verdict"]["passed"])
        self.assertIn("more than its rise + 1 MiB", blind["verdict"]["memory"]["why"])

    def test_growth_past_the_warmup_still_fails(self):
        leak = self.report(self.series(900, climb=60 << 10), answered=950.0)
        judged = soak.apply_reference(leak, self.report(self.series(100), engine="python", answered=150.0))
        self.assertFalse(judged["verdict"]["passed"])
        self.assertTrue(judged["verdict"]["memory"]["judged"])
        self.assertIn("more than its rise + 1 MiB", judged["verdict"]["memory"]["why"])

    def test_a_pair_too_short_past_the_warmup_is_not_judged_and_never_passed(self):
        rust = self.report(self.series(250, total=288), answered=280.0, hours=0.08)
        judged = soak.apply_reference(rust, self.report(self.series(100, total=288), engine="python", answered=150.0,
                                                        hours=0.08))
        memory = judged["verdict"]["memory"]
        self.assertIsNone(memory["flat"])
        self.assertFalse(memory["judged"])
        self.assertIn("past the warm-up", memory["why"])
        self.assertFalse(judged["verdict"]["passed"])

    def test_a_run_alone_keeps_its_windows_and_says_when_its_warmup_ended(self):
        alone = soak.apply_reference(self.report(self.series(900), answered=950.0), None)
        memory = alone["verdict"]["memory"]
        self.assertEqual(memory["warmup_s"], 300.0)
        self.assertIsNone(memory["shared_warmup_s"])
        self.assertEqual(memory["first_recovery_answered_s"], 950.0)
        self.assertIsNone(memory["flat"])
        self.assertFalse(alone["verdict"]["passed"])


class VerdictTests(unittest.TestCase):
    def events(self, answered=True):
        out = [soak.Event(0, 1.0, "usage_limit"), soak.Event(1, 2.0, "wake")]
        for event in out:
            event.fired_at = 1.0
            event.answered_at = 2.0 if answered else None
        return out

    def test_everything_right_passes(self):
        verdict = soak.verdict_of(self.events(), samples(60), None, 3600.0, [], reference=samples(60))
        self.assertTrue(verdict["passed"], verdict)
        self.assertEqual(verdict["answers"]["answered"], 2)

    def test_a_crash_fails_whatever_else_is_right(self):
        verdict = soak.verdict_of(self.events(), samples(60), {"at_seconds": 9.0, "exit_code": -1073741819}, 3600.0, [],
                                 reference=samples(60))
        self.assertFalse(verdict["passed"])
        self.assertFalse(verdict["no_crash"])

    def test_an_event_without_its_answer_fails_and_is_named(self):
        verdict = soak.verdict_of(self.events(answered=False), samples(60), None, 3600.0, [], reference=samples(60))
        self.assertFalse(verdict["passed"])
        self.assertEqual([entry["kind"] for entry in verdict["answers"]["failed"]], ["usage_limit", "wake"])

    def test_an_event_that_failed_its_check_fails_even_with_a_time(self):
        events = self.events()
        events[0].failed = "2 continuations were sent for one failure"
        verdict = soak.verdict_of(events, samples(60), None, 3600.0, [], reference=samples(60))
        self.assertFalse(verdict["passed"])
        self.assertEqual(verdict["answers"]["answered"], 1)

    def test_a_duplicate_send_fails(self):
        self.assertFalse(soak.verdict_of(self.events(), samples(60), None, 3600.0, [0], reference=samples(60))["passed"])

    def test_a_leak_fails(self):
        leak = samples(60, private=lambda m: (20 << 20) + m * (300 << 10))
        self.assertFalse(soak.verdict_of(self.events(), leak, None, 3600.0, [], reference=samples(60))["passed"])

    def test_the_text_report_says_the_verdict_and_names_the_rule(self):
        verdict = soak.verdict_of(self.events(), samples(60), None, 3600.0, [], reference=samples(60))
        report = {"engine": "rust", "hours": 1.0, "verdict": verdict, "samples": samples(60), "child_processes_seen": [],
                  "queue": {"continuations_sent": 3, "deletes": 0}}
        text = soak.text_report(report)
        self.assertIn("PASSED", text)
        self.assertIn("rule:", text)
        self.assertIn("events answered: 2 of 2", text)


class ProbeTests(unittest.TestCase):
    """--probe (seat soakmem): the watcher's CAR_SOAK_PROBE file read back, and the guards every world's watcher gets."""

    def line(self, t, rust, sizes, heaps=((10 << 20, 12 << 20, 16 << 20), (1 << 20, 2 << 20, 4 << 20))):
        return json.dumps({"t": t, "private": 20 << 20, "rust_live": rust, "rust_blocks": 100, "rust_allocations": 1000,
                           "sqlite_used": 3 << 20, "sqlite_high": 4 << 20, "store_cache": 1 << 20,
                           "heaps": [list(each) for each in heaps], "sizes": sizes})

    def test_the_summary_reads_the_first_and_last_line_and_names_what_changed(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            path = Path(folder) / "soak-rust-1h-probe.jsonl"
            path.write_text("\n".join([self.line(0.0, 5 << 20, {"told": 1, "announced": 4}), "{damaged",
                                       self.line(60.0, 7 << 20, {"told": 9, "announced": 4})]) + "\n", encoding="utf-8")
            summary = soak.probe_summary(path)
        self.assertEqual(summary["file"], "soak-rust-1h-probe.jsonl")
        self.assertEqual(summary["lines"], 2)
        self.assertEqual(summary["first"]["rust_live"], 5 << 20)
        self.assertEqual(summary["last"]["rust_live"], 7 << 20)
        self.assertEqual(summary["last"]["process_heap_committed"], 12 << 20)
        self.assertEqual(summary["last"]["heaps_committed"], 14 << 20)
        self.assertEqual(summary["sizes_changed"], {"told": [1, 9]})

    def test_the_host_lines_are_read_apart_and_summarised(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            path = Path(folder) / "p.jsonl"
            host = lambda t, before, after, gen2: json.dumps({"host": {"t": t, "managed_before": before,
                                                                       "managed_after": after, "gen0": 9, "gen1": 3,
                                                                       "gen2": gen2}})
            path.write_text("\n".join([self.line(0.0, 5 << 20, {}), host(30.0, 3 << 20, 1 << 20, 0),
                                       self.line(60.0, 6 << 20, {}), host(60.0, 4 << 20, 1 << 20, 2)]) + "\n",
                            encoding="utf-8")
            summary = soak.probe_summary(path)
        self.assertEqual(summary["lines"], 2)
        self.assertEqual(summary["last"]["rust_live"], 6 << 20)
        self.assertEqual(summary["host"]["lines"], 2)
        self.assertEqual(summary["host"]["managed_after_max"], 1 << 20)
        self.assertEqual(summary["host"]["freed_by_collection_median"], (2.5 * (1 << 20)))
        verdict = soak.verdict_of([], samples(60), None, 3600.0, [])
        report = {"engine": "rust", "hours": 1.0, "verdict": verdict, "samples": samples(60), "child_processes_seen": [],
                  "queue": {"continuations_sent": 0, "deletes": 0}, "probe": summary}
        self.assertIn("host probe: 2 lines", soak.text_report(report))

    @unittest.skipUnless(soak.CSC.is_file(), "needs the in-box C# compiler")
    def test_the_shipped_host_carries_no_host_probe_and_the_probe_host_does(self):
        """HostMain.cs HostSoakProbe is compiled only with /define:SOAK_PROBE: make_gui.ps1 never passes it, and a host
        built as it builds carries neither the probe's variable nor its field names (C# literals are UTF-16)."""
        self.assertNotIn("SOAK_PROBE", (ROOT / "build" / "make_gui.ps1").read_text(encoding="utf-8"))
        wires = [word.encode("utf-16-le") for word in ("CAR_SOAK_PROBE", "managed_after")]
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            for probe in (False, True):
                built = Path(folder) / ("probe" if probe else "shipped")
                built.mkdir()
                data = soak.compile_host(built, probe=probe).read_bytes()
                for wire in wires:
                    with self.subTest(probe=probe, wire=wire):
                        self.assertEqual(wire in data, probe)

    def test_a_core_without_the_probe_is_said_so(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            summary = soak.probe_summary(Path(folder) / "none.jsonl")
        self.assertEqual(summary, {"file": "none.jsonl", "lines": 0})
        verdict = soak.verdict_of([], samples(60), None, 3600.0, [])
        report = {"engine": "rust", "hours": 1.0, "verdict": verdict, "samples": samples(60), "child_processes_seen": [],
                  "queue": {"continuations_sent": 0, "deletes": 0}, "probe": summary}
        self.assertIn("probe: no line was written", soak.text_report(report))

    def test_the_console_engine_runs_the_console_core_from_the_core_folder(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            base = soak.long_path(folder)
            core = base / "core"
            core.mkdir()
            (core / "codex-auto-resume.exe").write_bytes(b"MZ")
            world = soak.World(base, "rust-console", core, None)
            world.install_console()
            command = world.watcher_command()
            self.assertEqual(Path(command[0]), world.home / "app" / "bin" / "codex-auto-resume.exe")
            self.assertTrue(Path(command[0]).is_file())
            self.assertEqual(command[1:], ["--home", str(world.home), "run"])
            self.assertEqual(world.started, [])

    def test_the_watcher_gets_the_probe_only_when_asked_and_always_the_guards(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            base = soak.long_path(folder)
            world = soak.World(base, "rust", CORE, None)
            saved = os.environ.get("CAR_SOAK_PROBE")
            os.environ["CAR_SOAK_PROBE"] = str(base / "inherited.jsonl")
            try:
                env = world.environment()
                self.assertNotIn("CAR_SOAK_PROBE", env)
                world.probe = base / "asked.jsonl"
                self.assertEqual(world.environment()["CAR_SOAK_PROBE"], str(base / "asked.jsonl"))
            finally:
                if saved is None:
                    os.environ.pop("CAR_SOAK_PROBE", None)
                else:
                    os.environ["CAR_SOAK_PROBE"] = saved
            for name in ("CAR_NO_REAL_ENGINE", "CAR_NO_REAL_POWER", "CAR_NO_REAL_LAUNCH"):
                with self.subTest(name):
                    self.assertEqual(env[name], "1")


class CheckTests(unittest.TestCase):
    """Soak.check: what answers an event, what fails it and what leaves it waiting (a stand-in Codex and state, no process)."""

    class Codex:
        def __init__(self, sends=()):
            self.sends = list(sends)

        def sends_for(self, thread):
            return [entry for entry in self.sends if entry[1] == thread]

    class State:
        def __init__(self, beat=None):
            self._beat = beat

        def beat(self):
            return {"at": self._beat}

    def soak(self, sends=(), beat=None):
        run = soak.Soak.__new__(soak.Soak)
        run.codex, run.state, run.style_lengths = self.Codex(sends), self.State(beat), {}
        return run

    def event(self, kind, fired=0.0, thread="t1", **detail):
        event = soak.Event(0, 0.0, kind)
        event.fired_at, event.thread, event.detail = fired, thread, dict(detail)
        return event

    def test_a_silence_is_answered_only_after_it_has_been_watched_and_fails_on_any_act(self):
        quiet = self.event("unauthorized")
        self.soak().check(quiet, soak.SILENCE_SECONDS - 1, {})
        self.assertFalse(quiet.done)
        self.soak().check(quiet, soak.SILENCE_SECONDS + 1, {})
        self.assertIsNotNone(quiet.answered_at)
        recorded = self.event("new_conversation")
        self.soak().check(recorded, soak.SILENCE_SECONDS + 1, {"t1": {"state": "waiting_reset"}})
        self.assertIn("acted", recorded.failed)
        sent = self.event("bad_request")
        self.soak(sends=[(1.0, "t1", 40)]).check(sent, soak.SILENCE_SECONDS + 1, {})
        self.assertIn("acted", sent.failed)

    def test_a_recovery_is_answered_by_its_one_send_and_the_record(self):
        done = self.event("usage_limit")
        self.soak(sends=[(1.0, "t1", 40)]).check(done, 100.0, {"t1": {"state": "recovered"}})
        self.assertIsNotNone(done.answered_at)
        waiting = self.event("usage_limit")
        self.soak().check(waiting, 100.0, {"t1": {"state": "waiting_reset"}})
        self.assertFalse(waiting.done)
        late = self.event("transient")
        self.soak().check(late, soak.ANSWER_SECONDS + 1, {})
        self.assertIn("no answer", late.failed)

    def test_two_sends_for_one_failure_fail_and_so_does_an_ended_record(self):
        twice = self.event("usage_limit")
        self.soak(sends=[(1.0, "t1", 40), (2.0, "t1", 40)]).check(twice, 100.0, {"t1": {"state": "recovered"}})
        self.assertIn("2 continuations", twice.failed)
        ended = self.event("transient")
        self.soak(sends=[(1.0, "t1", 40)]).check(ended, 100.0, {"t1": {"state": "completed_no_progress"}})
        self.assertIn("completed_no_progress", ended.failed)

    def test_an_app_cycle_send_must_come_after_the_app_opened_and_not_before(self):
        good = self.event("app_cycle", sends_while_closed=0)
        good.opened_at = 10.0
        self.soak(sends=[(11.0, "t1", 40)]).check(good, 100.0, {"t1": {"state": "recovered"}})
        self.assertIsNotNone(good.answered_at)
        early = self.event("app_cycle", sends_while_closed=0)
        early.opened_at = 10.0
        self.soak(sends=[(5.0, "t1", 40)]).check(early, 100.0, {"t1": {"state": "recovered"}})
        self.assertIn("did not wait", early.failed)
        closed = self.event("app_cycle", sends_while_closed=1)
        closed.opened_at = 10.0
        self.soak(sends=[(5.0, "t1", 40)]).check(closed, 100.0, {"t1": {"state": "recovered"}})
        self.assertIn("while the app was closed", closed.failed)

    def test_a_style_change_must_reach_the_continuation(self):
        run = self.soak(sends=[(1.0, "t1", 51), (1.0, "t2", 266)])
        first = self.event("settings", style="minimal")
        run.check(first, 100.0, {"t1": {"state": "recovered"}})
        self.assertIsNotNone(first.answered_at)
        second = self.event("settings", thread="t2", style="detailed")
        run.check(second, 100.0, {"t2": {"state": "recovered"}})
        self.assertIsNotNone(second.answered_at)
        same = self.soak(sends=[(1.0, "t1", 51), (1.0, "t2", 51)])
        same.check(self.event("settings", style="minimal"), 100.0, {"t1": {"state": "recovered"}})
        unchanged = self.event("settings", thread="t2", style="detailed")
        same.check(unchanged, 100.0, {"t2": {"state": "recovered"}})
        self.assertIn("did not reach", unchanged.failed)

    def test_a_wake_needs_a_later_tick_and_fails_after_its_seconds(self):
        woke = self.event("wake", signalled=True, beat_before=100.0)
        self.soak(beat=105.0).check(woke, 3.0, {})
        self.assertIsNotNone(woke.answered_at)
        waiting = self.event("wake", signalled=True, beat_before=100.0)
        self.soak(beat=100.0).check(waiting, soak.WAKE_SECONDS - 1, {})
        self.assertFalse(waiting.done)
        self.soak(beat=100.0).check(waiting, soak.WAKE_SECONDS + 1, {})
        self.assertIn("no tick", waiting.failed)
        unheard = self.event("wake", signalled=False, beat_before=100.0)
        self.soak(beat=105.0).check(unheard, 1.0, {})
        self.assertIn("not there", unheard.failed)


class SamplerTests(unittest.TestCase):
    def test_it_reads_a_process_of_ours_and_nothing_else(self):
        taken = soak.sample_process(os.getpid())
        self.assertIsNotNone(taken)
        self.assertGreater(taken["private"], 1 << 20)
        self.assertGreaterEqual(taken["working_set"], 1 << 20)
        self.assertGreater(taken["handles"], 5)
        self.assertGreaterEqual(taken["threads"], 1)
        self.assertGreaterEqual(taken["cpu_seconds"], 0.0)
        self.assertEqual(set(taken), {"private", "working_set", "handles", "threads", "cpu_seconds", "children"})

    def test_it_names_a_child_by_its_file_name_only(self):
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], creationflags=NO_WINDOW)
        try:
            deadline = __import__("time").monotonic() + 10
            names = []
            while __import__("time").monotonic() < deadline and not names:
                names = soak.sample_process(os.getpid())["children"]
                __import__("time").sleep(0.1)
            self.assertIn(Path(sys.executable).name.lower(), [name.lower() for name in names])
            self.assertTrue(all(os.sep not in name and "/" not in name for name in names))
        finally:
            sleeper.kill()
            sleeper.wait()

    def test_a_pid_that_is_not_there_is_none(self):
        self.assertIsNone(soak.sample_process(0x7FFFFFF0))


class SharedWriteTests(unittest.TestCase):
    """The files the stand-in and the watcher poll are rewritten while one of them may be reading.

    File.ReadAllLines / ReadAllText open with FileShare.Read only, so a write that lands inside the read is refused:
    the early soak of 2026-11-30 ended on loaded.txt after 6900 s with the watcher healthy. A handle opened the same way
    (GENERIC_READ, FILE_SHARE_READ) stands in for that read here.
    """

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="car-soak-shared-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.path = self.folder / "loaded.txt"
        self.path.write_text("old\n", encoding="ascii")

    def hold(self):
        """Open the file as File.ReadAllLines does; returns the function that closes it (once)."""
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateFileW.restype = wintypes.HANDLE
        kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        handle = kernel.CreateFileW(str(self.path), 0x80000000, 0x1, None, 3, 0x80, None)
        self.assertNotIn(handle, (None, 0, ctypes.c_void_p(-1).value), "could not open the file as a reader")
        closed = []

        def release():
            if not closed:
                closed.append(True)
                kernel.CloseHandle(handle)
        self.addCleanup(release)
        return release

    def test_a_plain_write_or_replace_inside_the_read_is_refused(self):
        self.hold()
        with self.assertRaises(PermissionError):
            self.path.write_text("new\n", encoding="ascii")
        temporary = self.folder / "other.tmp"
        temporary.write_text("new\n", encoding="ascii")
        with self.assertRaises(PermissionError):
            os.replace(temporary, self.path)

    def test_the_shared_write_waits_the_read_out_and_leaves_no_temporary(self):
        import threading
        release = self.hold()
        threading.Timer(0.4, release).start()
        soak.write_shared(self.path, "new\n", "ascii")
        self.assertEqual(self.path.read_text(encoding="ascii"), "new\n")
        self.assertEqual(sorted(entry.name for entry in self.folder.iterdir()), ["loaded.txt"])

    def test_a_read_that_never_ends_still_raises(self):
        self.hold()
        patience = soak.SHARED_WRITE_PATIENCE
        soak.SHARED_WRITE_PATIENCE = 0.3
        self.addCleanup(setattr, soak, "SHARED_WRITE_PATIENCE", patience)
        with self.assertRaises(PermissionError):
            soak.write_shared(self.path, "new\n", "ascii")
        self.assertEqual(self.path.read_text(encoding="ascii"), "old\n")

    def test_a_database_held_against_writers_is_waited_out_not_opened_read_only(self):
        """The accelerated soak's end (seat soakmem): SQLite fell back to a read-only open and the driver's write failed."""
        sqlite3 = soak.sqlite3
        self.path = self.folder / "state_5.sqlite"
        with sqlite3.connect(self.path) as made:
            made.execute("CREATE TABLE threads (id TEXT)")
        made.close()
        release = self.hold()
        # a plain open, as the Codex simulator's own scope makes one: opened read-only, the write is refused
        plain = sqlite3.connect(self.path)
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            plain.execute("INSERT INTO threads VALUES ('a')")
        plain.close()
        # the soak's: still refused while the holder never lets go ...
        with self.assertRaisesRegex(sqlite3.OperationalError, "readonly"):
            with soak.writable_db(self.folder, "state_5.sqlite", patience=0.3) as db:
                db.execute("INSERT INTO threads VALUES ('b')")
        # ... and written once it does
        import threading
        timer = threading.Timer(0.5, release)
        timer.start()
        with soak.writable_db(self.folder, "state_5.sqlite", patience=10) as db:
            db.execute("INSERT INTO threads VALUES ('c')")
        timer.join()
        with sqlite3.connect(self.path) as read:
            self.assertEqual(read.execute("SELECT id FROM threads").fetchall(), [("c",)])
        read.close()

    def test_a_failed_body_writes_nothing(self):
        sqlite3 = soak.sqlite3
        with sqlite3.connect(self.folder / "queue_1.sqlite") as made:
            made.execute("CREATE TABLE q (id TEXT)")
        made.close()
        with self.assertRaises(ValueError):
            with soak.writable_db(self.folder, "queue_1.sqlite") as db:
                db.execute("INSERT INTO q VALUES ('a')")
                raise ValueError
        with sqlite3.connect(self.folder / "queue_1.sqlite") as read:
            self.assertEqual(read.execute("SELECT count(*) FROM q").fetchone()[0], 0)
        read.close()

    def test_the_driver_writes_codex_through_it(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            world = soak.World(soak.long_path(folder), "rust", CORE, None)
            codex = soak.Codex(world)
            codex.new_conversation("11111111-2222-3333-4444-555555555555")
            self.assertIn("writable_db", codex.home._db.__code__.co_names)

    def test_every_file_another_process_polls_goes_through_it(self):
        text = (RUSTDIFF / "soak.py").read_text(encoding="utf-8")
        for call in ('write_shared(self.world.driver / "loaded.txt"', 'write_shared(self.world.driver / "usage.json"',
                     "write_shared(self.settings_file"):
            self.assertIn(call, text)
        for name in ('"loaded.txt").write_text', '"usage.json").write_text', "settings_file.with_suffix"):
            self.assertNotIn(name, text)


class SourceTests(unittest.TestCase):
    text = (RUSTDIFF / "soak.py").read_text(encoding="utf-8") + (RUSTDIFF / "soak_advanced.py").read_text(encoding="utf-8")
    world = (RUSTDIFF / "SoakWorld.cs").read_text(encoding="utf-8")

    def code(self) -> str:
        """The file with its docstrings blanked line for line."""
        return re.sub(r'(?s)("""|\'\'\').*?\1', lambda found: "\n" * found.group(0).count("\n"), self.text)

    def test_every_process_it_starts_has_no_console_window(self):
        code = self.code()
        starts = [(match.start(), match.group(0)) for match in re.finditer(r"subprocess\.(?:run|Popen)\(", code)]
        self.assertGreaterEqual(len(starts), 6)
        for start, call in starts:
            # the call's own arguments: up to the matching close parenthesis
            depth, end = 0, start
            for end in range(start + len(call) - 1, len(code)):
                depth += {"(": 1, ")": -1}.get(code[end], 0)
                if depth == 0:
                    break
            arguments = code[start:end + 1]
            self.assertIn("creationflags=NO_WINDOW", arguments, arguments[:200])

    def test_it_writes_no_registry_key_pushes_nothing_and_signals_no_name(self):
        code = self.code()
        for forbidden in ("winreg", "HKCU", "HKLM", "git push", '"gh"', "'gh'", "gh workflow", "Stop-Process", "pkill", "killall",
                          "/IM", "taskkill /F /IM"):
            self.assertNotIn(forbidden, code)
        # a process is ended by pid alone
        for line in code.splitlines():
            if "taskkill" in line:
                self.assertIn('"/PID"', line)

    def test_the_stand_in_starts_one_process_and_opens_no_port(self):
        self.assertEqual(self.world.count("Process.Start("), 1)
        self.assertIn("CreateNoWindow = true", self.world)
        for forbidden in ("Socket", "TcpListener", "WebClient", "HttpClient", "System.Net", "Registry"):
            self.assertNotIn(forbidden, self.world)

    def test_the_environment_keeps_the_guards_and_names_the_scratch_tree(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            base = soak.long_path(folder)
            world = soak.World(base, "rust", CORE, None)
            env = world.environment()
            self.assertEqual(env["CAR_NO_REAL_ENGINE"], "1")
            for name in ("USERPROFILE", "HOME", "LOCALAPPDATA", "APPDATA", "CODEX_HOME", "ProgramW6432",
                         "CODEX_AUTO_RESUME_HOME", "CODEX_AUTO_RESUME_CODEX_EXE"):
                with self.subTest(name):
                    self.assertTrue(Path(env[name]).is_relative_to(base), (name, env[name]))
            # the official place the product's own check wants: LOCALAPPDATA\OpenAI\Codex\bin\<hex>\codex.exe
            self.assertTrue(re.fullmatch(re.escape(env["LOCALAPPDATA"]) + r"\\OpenAI\\Codex\\bin\\[0-9a-f]+\\codex\.exe",
                                         env["CODEX_AUTO_RESUME_CODEX_EXE"], re.I))
            # and the app's main where the pairing wants it, under the scratch ProgramW6432
            self.assertTrue(re.fullmatch(re.escape(env["ProgramW6432"]) + r"\\WindowsApps\\OpenAI\.Codex_[0-9.]+_x64__"
                                         + soak.PUBLISHER + r"\\app\\ChatGPT\.exe", str(world.app_exe), re.I))
            self.assertEqual(json.loads(world.settings_file.read_text(encoding="utf-8")),
                             {"show_tray": False, "notifications": False, "notification_card": False,
                              "continuation_style": "standard"})
            self.assertEqual(world.started, [])

    def test_the_report_goes_outside_the_repository_and_holds_no_text_of_a_person(self):
        self.assertIn("the report folder is inside the repository", self.text)
        self.assertNotRegex(self.text + self.world, r"(?i)C:\\Users\\[a-z]")
        self.assertNotIn("USERNAME", self.text)


class FakeBridge:
    """The bridge as arming asks it: a listing whose generation moves with each change, and what was asked of it."""

    def __init__(self, refuse=None, ids=None):
        self.refuse, self.asked, self.generation = refuse, [], 3
        self.states = {each: "off" for each in (ids or soak_advanced.armed_ids())}

    def ask(self, name, argument=None):
        self.asked.append((name, argument))
        if name == "advanced-list":
            return {"ok": True, "result": {"generation": self.generation, "engine_version": "codex-cli 0.153.4", "capabilities": [
                {"id": each, "state": state, "revision": len(each), "warnings": ["unmeasured"]}
                for each, state in self.states.items()]}}
        if argument["generation"] != self.generation:
            return {"ok": True, "result": {"done": False, "refusal": "changed_since"}}
        if name == "advanced-arm":
            if argument["capability"] == self.refuse:
                return {"ok": True, "result": {"done": False, "refusal": "not_allowed"}}
            self.states[argument["capability"]] = "armed"
        self.generation += 1
        return {"ok": True, "result": {"done": True}}


class AdvancedTests(unittest.TestCase):
    """--edition advanced: soak_advanced.py's tables, layout, arming and proof."""

    def report(self, held=True, edition="advanced", engine="python"):
        verdict = soak.verdict_of([], samples(60), None, 3600.0, [], engine=engine)
        report = {"engine": engine, "edition": edition, "hours": 1.0, "slot_seconds": 150.0, "samples": samples(60),
                  "verdict": verdict}
        if edition == "advanced":
            report["advanced"] = {"held": held}
        return report

    def test_every_capability_of_both_registries_is_armed_or_left_out_with_a_reason(self):
        rust = (ROOT / "advanced" / "rust" / "crates" / "car-adv" / "src" / "registry_gen.rs").read_text(encoding="utf-8")
        ids = set(re.findall(r'\bid: "([a-z_]+)"', rust))
        self.assertGreater(len(ids), 50)
        armed, left = soak_advanced.armed_ids(), soak_advanced.LEFT_OUT
        self.assertEqual(len(set(armed)), len(armed))
        self.assertEqual(set(armed) & set(left), set())
        self.assertEqual(set(armed) | set(left), ids)
        for capability, why in [*soak_advanced.ARMED, *left.items()]:
            self.assertGreater(len(why), 10, capability)

    def test_nothing_that_needs_something_real_is_armed(self):
        for capability in ("compat_report", "idle_update_check", "push_notices", "telegram_remote", "telegram_continue", "status_feed",
                           "account_switch", "account_auto_switch", "window_anchor", "reset_credit", "power_after_tasks",
                           "wake_for_reset", "start_with_codex", "crash_restart", "local_api", "local_api_actions",
                           "local_api_lan", "codex_chat", "steer_send", "usage_pause", "open_to_send", "headless_run",
                           "model_fallback"):
            with self.subTest(capability):
                self.assertNotIn(capability, soak_advanced.armed_ids())

    def test_arming_sends_what_the_dashboard_sends(self):
        bridge = FakeBridge()
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            shown = soak_advanced.arm(bridge, Path(folder) / "fleet")
            self.assertTrue((Path(folder) / "fleet").is_dir())
        self.assertEqual(set(soak_advanced.standing(shown).values()), {"armed"})
        arms = [argument for name, argument in bridge.asked if name == "advanced-arm"]
        self.assertEqual([each["capability"] for each in arms], list(soak_advanced.armed_ids()))
        self.assertEqual(arms[0], {"capability": arms[0]["capability"], "state": "armed", "revision": len(arms[0]["capability"]),
                                   "generation": 3, "engine_version": "codex-cli 0.153.4", "warnings": ["unmeasured"],
                                   "keep_on": False})
        self.assertIn(("usage_meter", "poll_minutes", 5),
                      [(a["capability"], a["key"], a["value"]) for name, a in bridge.asked if name == "advanced-option"])

    def test_a_style_s_length_is_the_same_with_the_marker_and_without_it(self):
        import types
        words = "\ub2e4\uc2dc \uc2dc\ub3c4"
        marked = words + "\n\n[codex-auto-resume:0123456789abcdef]"
        self.assertEqual((soak_advanced.words_of(marked), soak_advanced.words_of(words)), (words, words))
        for edition, expected in (("advanced", (5, 5)), ("standard", (len(marked), 5))):
            codex = types.SimpleNamespace(world=types.SimpleNamespace(edition=edition))
            self.assertEqual((soak.Codex.length(codex, marked), soak.Codex.length(codex, words)), expected)

    def test_a_capability_that_is_refused_or_not_offered_ends_the_run(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            with self.assertRaisesRegex(soak_advanced.NotAdvanced, "early_reset was not turned on: not_allowed"):
                soak_advanced.arm(FakeBridge(refuse="early_reset"), Path(folder))
            with self.assertRaisesRegex(soak_advanced.NotAdvanced, "this edition offers no"):
                soak_advanced.arm(FakeBridge(ids=["usage_meter"]), Path(folder))

        class Standard:
            def ask(self, *_):
                return {"ok": False, "error_code": "unknown_command"}
        with self.assertRaisesRegex(soak_advanced.NotAdvanced, "advanced-list was refused: unknown_command"):
            soak_advanced.arm(Standard(), Path("unused"))

    def test_the_proof_names_what_is_missing(self):
        on = {capability: "armed" for capability in soak_advanced.armed_ids()}
        proof = soak_advanced.proof_missing
        self.assertIsNone(proof("advanced", on, ["usage_meter"]))
        for edition in ("standard", None, "advanced_not_loaded"):
            self.assertIn("its edition is", proof(edition, on, ["usage_meter"]))
        self.assertIn("not on: usage_meter", proof("advanced", dict(on, usage_meter="off"), ["fleet_view"]))
        # everything armed through the bridge, and a watcher that never asked the plug anything: the hollow soak
        self.assertIn("no armed capability's tick", proof("advanced", on, []))
        self.assertIn("no armed capability's tick", proof("advanced", on, ["push_notices"]))

    def test_the_watcher_s_own_tick_is_read_from_the_journal_and_the_bridge_s_lines_are_not_it(self):
        import sqlite3
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            home = Path(folder)
            self.assertEqual(soak_advanced.acted_at_tick(home), [])
            self.assertEqual(soak_advanced.turned_off(home), {})
            path = soak_advanced.database(home)
            path.parent.mkdir(parents=True)
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE journal (at REAL, capability TEXT, code TEXT, point TEXT)")
            db.execute("CREATE TABLE arming (capability TEXT, state TEXT, reason TEXT)")
            db.executemany("INSERT INTO arming VALUES (?, 'armed', NULL)", [(each,) for each in soak_advanced.armed_ids()])
            db.execute("INSERT INTO journal VALUES (1, 'usage_meter', 'armed', NULL)")
            db.commit()
            self.assertEqual(soak_advanced.acted_at_tick(home), [])
            self.assertEqual(soak_advanced.activity(home), {})
            self.assertEqual(soak_advanced.turned_off(home), {})
            db.execute("INSERT INTO journal VALUES (2, 'usage_meter', 'acted', 'tick')")
            db.execute("UPDATE arming SET state = 'off', reason = 'code_error' WHERE capability = 'fleet_view'")
            db.commit()
            self.assertEqual(soak_advanced.acted_at_tick(home), ["usage_meter"])
            self.assertEqual(soak_advanced.activity(home), {"usage_meter": [1, 2.0]})
            self.assertEqual(soak_advanced.turned_off(home), {"fleet_view": "code_error"})
            db.close()

    def test_a_pair_s_reference_is_the_same_edition(self):
        import argparse
        started = []
        options = argparse.Namespace(hours=24.0, slot_seconds=150.0, sample_seconds=60.0, drain=300.0, reference=None, work=None,
                                     edition="advanced")
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            real = soak.subprocess.Popen
            soak.subprocess.Popen = lambda command, **kwargs: started.append((command, kwargs))
            try:
                soak.start_reference(options, Path(folder), "x")
            finally:
                soak.subprocess.Popen = real
            command, kwargs = started[0]
            kwargs["stdout"].close()
            self.assertEqual(command[command.index("--edition") + 1], "advanced")
            self.assertEqual(Path(command[command.index("--stop-file") + 1]), Path(folder) / "x-reference.stop")
            self.assertEqual(command[command.index("--reference") + 1], "v0.6.26")

    def test_a_pair_ends_at_its_start_where_the_reference_did_not_prove_itself(self):
        class Pair:
            def __init__(self, code):
                self.code = code

            def poll(self):
                return self.code
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            log = Path(folder) / "reference.log"
            with self.assertRaises(soak_advanced.NotAdvanced):
                soak_advanced.wait_for_reference(Pair(2), log, pause=lambda _: None)
            log.write_text("FAILED AT THE START: nothing\n", encoding="utf-8")
            with self.assertRaisesRegex(soak_advanced.NotAdvanced, "FAILED AT THE START: nothing"):
                soak_advanced.wait_for_reference(Pair(2), log, pause=lambda _: None)
            ticks = iter(range(0, 10000, 100))
            with self.assertRaises(soak_advanced.NotAdvanced):
                soak_advanced.wait_for_reference(Pair(None), log, pause=lambda _: None, clock=lambda: next(ticks))
            log.write_text("[ 1 s] %s: 3 capabilities on\n" % soak_advanced.PROVEN, encoding="utf-8")
            soak_advanced.wait_for_reference(Pair(None), log, pause=lambda _: None)

    def test_a_run_whose_capability_turned_itself_off_never_passes_and_no_pair_is_judged_by_it(self):
        self.assertTrue(soak.edition_held({"engine": "rust"}), "a standard report names no edition")
        self.assertEqual(soak.edition_of({}), "standard")
        self.assertFalse(soak.edition_held({"edition": "advanced"}))
        for reference, judged in ((self.report(), True), (self.report(held=False), False),
                                  (self.report(edition="standard"), False)):
            rust = self.report(engine="rust")
            verdict = soak.apply_reference(rust, reference)["verdict"]
            self.assertEqual(verdict["passed"], judged, verdict["memory"])
        off = soak.apply_reference(self.report(held=False, engine="rust"), self.report())["verdict"]
        self.assertFalse(off["passed"])

    def test_the_guards_are_the_advanced_run_s_alone_and_name_the_scratch_tree(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            base = soak.long_path(folder)
            standard = soak.World(base / "s", "rust", CORE, None).environment()
            env = soak.World(base / "a", "rust", CORE, None, "advanced").environment()
            for name in ("CAR_NO_REAL_SECRETS", "CAR_NO_REAL_NETWORK", "CAR_NO_REAL_TOAST"):
                self.assertTrue(Path(env[name]).is_relative_to(base / "a"), name)
            for name in ("CAR_NO_REAL_ENGINE", "CAR_NO_REAL_POWER", "CAR_NO_REAL_LAUNCH", "CAR_NO_REAL_IPC"):
                self.assertEqual(env[name], "1", name)
            added = set(env) - set(standard)
            self.assertLessEqual(added, {"CAR_NO_REAL_SECRETS", "CAR_NO_REAL_NETWORK", "CAR_NO_REAL_TOAST", "CAR_NO_REAL_IPC"})
            driver = base / "a" / "driver"
            driver.mkdir(parents=True, exist_ok=True)
            (driver / "refused-network.txt").write_text("a\nb\n", encoding="utf-8")
            self.assertEqual(soak_advanced.refused(driver), {"secrets": 0, "network": 2, "toast": 0})

    def test_the_reference_is_the_tag_s_core_and_advanced_package_side_by_side(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            try:
                src = soak_advanced.reference_tree(soak.PARITY_REFERENCE, Path(folder))
            except SystemExit as why:
                self.skipTest(str(why))
            self.assertEqual(sorted(each.name for each in src.iterdir()), ["codex_auto_resume", soak_advanced.PACKAGE])
            self.assertTrue((src.parent / ".codex-plugin" / "plugin.json").is_file())
            self.assertTrue((src / soak_advanced.PACKAGE / "registry.py").is_file())

    def test_the_rust_layout_is_the_release_script_s_own(self):
        with tempfile.TemporaryDirectory(prefix="car-soak-test-") as folder:
            base = Path(folder)
            for name in soak_advanced.core_files():
                (base / name).write_bytes(name.encode("ascii"))
            soak_advanced.install_package(base / "home", base, base / "work")
            app = base / "home" / "app"
            self.assertTrue((app / "src" / soak_advanced.PACKAGE / "__init__.py").is_file())
            self.assertTrue((app / ".codex-plugin" / "plugin.json").is_file())
            for name in soak_advanced.core_files():
                self.assertEqual((app / "bin" / name).read_bytes(), name.encode("ascii"))
            self.assertFalse((base / "work" / "stage").exists())


@unittest.skipUnless(soak.CSC.is_file(), "needs the in-box C# compiler")
class StandInTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = Path(tempfile.mkdtemp(prefix="car-soak-standin-"))
        cls.exe = soak.compile_world(cls.work)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.work, ignore_errors=True)

    def engine(self):
        folder = self.work / "engine"
        folder.mkdir(exist_ok=True)
        (folder / "soakworld.txt").write_text("version=0.153.4\nworld=%s\noutbox=%s\n" % (self.work, self.work / "out"),
                                              encoding="utf-8")
        target = folder / "codex.exe"
        if not target.is_file():          # once: a copy over a program that has just ended can still be refused
            shutil.copyfile(self.exe, target)
        return target

    def run_engine(self, *arguments, stdin=None):
        return subprocess.run([str(self.engine()), *arguments], input=stdin, capture_output=True, timeout=60,
                              creationflags=NO_WINDOW, cwd=str(self.work))

    def test_it_says_its_version_and_offers_the_queue_flags(self):
        done = self.run_engine("-c", "analytics.enabled=false", "--version")
        self.assertEqual((done.returncode, done.stdout), (0, b"codex-cli 0.153.4\n"))
        helped = self.run_engine("queue", "--help")
        self.assertEqual(helped.returncode, 0)
        for flag in (b"--thread", b"--message"):
            self.assertIn(flag, helped.stdout)

    def test_the_app_server_answers_the_three_methods_the_helper_speaks(self):
        (self.work / "usage.json").write_text('{"rateLimitsByLimitId": {}}', encoding="utf-8")
        script = b'\n'.join([b'{"id": 1, "method": "initialize", "params": {}}', b'{"method": "initialized"}',
                             b'{"id": 2, "method": "account/rateLimits/read"}', b'{"id": 3, "method": "no/such"}', b''])
        env_home = str(self.work)
        done = subprocess.run([str(self.engine()), "app-server", "--stdio"], input=script, capture_output=True, timeout=60,
                              creationflags=NO_WINDOW, cwd=str(self.work), env=dict(os.environ, CODEX_HOME=env_home))
        lines = [json.loads(line) for line in done.stdout.decode("utf-8").splitlines()]
        self.assertEqual([line["id"] for line in lines], [1, 2, 3])
        self.assertEqual(lines[0]["result"]["codexHome"], env_home)
        self.assertEqual(lines[0]["result"]["platformOs"], "windows")
        self.assertEqual(lines[1]["result"], {"rateLimitsByLimitId": {}})
        self.assertIn("error", lines[2])

    def test_a_queue_request_waits_for_the_driver_and_prints_the_receipt(self):
        engine = self.engine()
        box = self.work / "out"
        thread = "11111111-1111-7111-8111-111111111111"
        process = subprocess.Popen([str(engine), "queue", "--thread", thread, "--message=continue where you left off"],
                                   stdout=subprocess.PIPE, creationflags=NO_WINDOW, cwd=str(self.work))
        try:
            import time
            deadline = time.monotonic() + 20
            requests = []
            while time.monotonic() < deadline and not requests:
                requests = list(box.glob("*.req")) if box.is_dir() else []
                time.sleep(0.05)
            self.assertEqual(len(requests), 1)
            request = json.loads(requests[0].read_text(encoding="utf-8"))
            self.assertEqual((request["op"], request["thread"]), ("queue", thread))
            self.assertEqual(requests[0].with_suffix(".msg").read_bytes(), b"continue where you left off")
            requests[0].with_suffix(".ack").write_text("ok", encoding="ascii")
            out, _ = process.communicate(timeout=30)
        finally:
            if process.poll() is None:
                process.kill()
        self.assertEqual(process.returncode, 0)
        self.assertRegex(out.decode("utf-8"), r"^Queued message [0-9a-f-]{36} for thread %s\.\n$" % thread)

    def test_only_the_advanced_stand_in_takes_thread_queue_add(self):
        """Compiled for the advanced edition it hands the request to the driver and answers its submission; the standard one
        answers as before, an unknown method."""
        import time
        ask = json.dumps({"id": 2, "method": "thread/queue/add", "params": {
            "threadId": "t1", "clientUserMessageId": "c1", "input": [{"type": "text", "text": "\ub2e4\uc2dc"}]}},
            ensure_ascii=False).encode("utf-8") + b"\n"
        done = subprocess.run([str(self.engine()), "app-server", "--stdio"], input=ask, capture_output=True, timeout=60,
                              creationflags=NO_WINDOW, cwd=str(self.work))
        self.assertIn("error", json.loads(done.stdout))
        folder = self.work / "advanced"
        folder.mkdir()
        exe = soak.compile_world(folder, "advanced")
        for ack, key in (("ok", "result"), ("exit:1", "error")):
            box = folder / ("box-" + key)
            (folder / "soakworld.txt").write_text("version=0.153.4\nworld=%s\noutbox=%s\n" % (folder, box), encoding="utf-8")
            process = subprocess.Popen([str(exe), "app-server", "--stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       creationflags=NO_WINDOW, cwd=str(folder))
            try:
                process.stdin.write(ask)
                process.stdin.flush()
                deadline, requests = time.monotonic() + 20, []
                while time.monotonic() < deadline and not requests:
                    requests = list(box.glob("*.req")) if box.is_dir() else []
                    time.sleep(0.05)
                request = json.loads(requests[0].read_text(encoding="utf-8"))
                self.assertEqual(request, {"op": "add", "id": requests[0].stem})
                params = json.loads(requests[0].with_suffix(".msg").read_text(encoding="utf-8"))["params"]
                # the words as they were sent, whatever the console's code page is
                self.assertEqual((params["threadId"], params["input"][0]["text"]), ("t1", "\ub2e4\uc2dc"))
                requests[0].with_suffix(".ack").write_text(ack, encoding="ascii")
                out, _ = process.communicate(timeout=30)
            finally:
                if process.poll() is None:
                    process.kill()
            answer = json.loads(out)
            self.assertIn(key, answer)
            if key == "result":
                self.assertEqual(answer["result"], {"queuedSubmissionId": request["id"]})

    def test_an_exit_answer_is_the_exit_code(self):
        engine = self.engine()
        box = self.work / "out2"
        (engine.parent / "soakworld.txt").write_text("outbox=%s\n" % box, encoding="utf-8")
        process = subprocess.Popen([str(engine), "queue", "--thread", "t", "--message=x"], stdout=subprocess.PIPE,
                                   creationflags=NO_WINDOW, cwd=str(self.work))
        try:
            import time
            deadline = time.monotonic() + 20
            requests = []
            while time.monotonic() < deadline and not requests:
                requests = list(box.glob("*.req")) if box.is_dir() else []
                time.sleep(0.05)
            requests[0].with_suffix(".ack").write_text("exit:7", encoding="ascii")
            process.communicate(timeout=30)
        finally:
            if process.poll() is None:
                process.kill()
        self.assertEqual(process.returncode, 7)


@unittest.skipUnless(soak.CSC.is_file(), "needs the in-box C# compiler")
@unittest.skipUnless((CORE / "car_core.dll").is_file(), "needs a built car_core.dll (cargo build --release -p car-host in rust/)")
@unittest.skipIf(os.environ.get("CAR_SOAK_SELFCHECK") == "0", "CAR_SOAK_SELFCHECK=0")
class SelfCheckTests(unittest.TestCase):
    def test_the_five_minute_self_check_passes_on_the_rust_watcher(self):
        """soak.py --engine rust --hours 0.08: the Rust watcher beside the scratch Codex for five minutes, the compact day,
        every event answered, the verdict passed. About 5.5 minutes: run it detached. Sampled every 10 s: the memory rule
        needs three samples in each window, and the 88-second windows of a 288-second run hold one each at the default 60.

        Since the maintainer's parity rule (seat soakmem, 6525b3267) a Rust run with no v0.6.26 run of the same script is
        "not judged" and its verdict never passes (exit 1), so the self-check holds every other part of the verdict and
        that the memory is not judged for exactly that reason (seat b3fix). It does not pair: five minutes is the watcher's
        warm-up (it rose 1.2-1.3 MiB here and on CI, v0.6.26 0.01 MiB, past the rule's 1 MiB), and two worlds at once on
        one PC left two of seven events unanswered here - the parity verdict is the 24-hour soak's (gate check 6).

        Seat soakgrow measured that rise: it is the first continuation's one-time cost (the word catalogs read and cached,
        and the heap's committed size after their 1.3 MiB transient), which v0.6.26 pays too; the compact script's first
        recovery is answered at ~150-300 s, so no window of a 288-second run lies past the warm-up a pair would share
        (`first_recovery_answered`), and a paired self-check would only ever be "not judged" for that reason. The report
        names when the warm-up ended."""
        with tempfile.TemporaryDirectory(prefix="car-soak-selfcheck-") as folder:
            done = subprocess.run([sys.executable, "-X", "utf8", str(RUSTDIFF / "soak.py"), "--engine", "rust", "--hours",
                                   "0.08", "--sample-seconds", "10", "--drain", "60", "--report-dir", folder,
                                   "--work", folder],
                                  capture_output=True, timeout=900, creationflags=NO_WINDOW, cwd=str(ROOT))
            output = done.stdout.decode("utf-8", "replace") + done.stderr.decode("utf-8", "replace")
            reports = sorted(Path(folder).glob("soak-rust-*.json"))
            self.assertEqual(len(reports), 1, output[-3000:])
            report = json.loads(reports[0].read_text(encoding="utf-8"))
            verdict = report["verdict"]
            self.assertEqual(done.returncode, 0 if verdict["passed"] else 1, output[-3000:])
            self.assertTrue(verdict["no_crash"], json.dumps(verdict)[:3000])
            self.assertEqual(verdict["answers"]["failed"], [], json.dumps(verdict)[:3000])
            self.assertEqual(verdict["answers"]["duplicate_sends"], [], json.dumps(verdict)[:3000])
            memory = verdict["memory"]
            self.assertIsNone(memory["flat"], memory)
            self.assertEqual(memory["why"], "not judged: no v0.6.26 run of the same script to compare with")
            self.assertFalse(verdict["passed"], "a Rust run alone is never passed")
            self.assertIsNotNone(memory["first_recovery_answered_s"], memory)
            self.assertIsNone(memory["shared_warmup_s"], memory)
            self.assertIsNone(report["reference_run"])
            self.assertEqual(verdict["answers"]["answered"], len(report["events"]))
            self.assertEqual(verdict["left_running"], [])
            self.assertTrue(verdict["stopped_by_event"])
            self.assertEqual(sorted(event["kind"] for event in report["events"]),
                             sorted(kind for _, kind in soak.COMPACT))
            # the report is content-free: no conversation id, no path of a person
            text = reports[0].read_text(encoding="utf-8")
            self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
            self.assertNotRegex(text, r"(?i)C:\\Users")


if __name__ == "__main__":
    unittest.main()
