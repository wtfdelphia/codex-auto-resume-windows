"""The soak (gate check 6, DECISIONS.md "When the port may go to dev and main"): a watcher on a scratch home for hours, a
scripted day of Codex events, its private commit sampled every minute, a verdict.

    python -X utf8 tests/rustdiff/soak.py --engine rust   --hours 24 --report-dir <folder outside the repository>
    python -X utf8 tests/rustdiff/soak.py --engine python --hours 1  --report-dir <folder>
    python -X utf8 tests/rustdiff/soak.py --engine rust   --hours 0.08 --report-dir <folder>      (the five-minute self-check)

What it starts, all on a scratch tree under %TEMP% (never the real install, Codex home, registry, Start menu or watcher):

* the watcher: `--engine rust` is the C# host `CodexAutoResume.exe` (gui/host.sources, built here by csc as
  tests/test_host_shell.py builds it) beside this tree's `car_core.dll` (rust/target/release); `--engine python` is the
  v0.6.26 product (`--engine rust-console`, seat soakmem: the same Rust watcher loop run by the console core
  `codex-auto-resume.exe --home H run` from `--core-dir`, with no C# host and no .NET runtime in the process - the control
  that tells the host's runtime from the core's memory; `--engine python`: the Python product of `--reference TAG`
  taken out of git (the paired run's: v0.6.26 unless `--reference` names another), or else this tree's `src` - no longer the v0.6.26 tag's since
  v0.6.27-beta.5's #75, which pairs with this PC's own Codex app where one runs - on the bundled Python 3.14.10
  (tests/rustdiff/refpython.py), with no reference guard - the soak is no reference run, its process lookups are the
  point, and they find only the stand-in processes below because ProgramW6432 and LOCALAPPDATA name the scratch tree;
* the Codex stand-in (tests/rustdiff/SoakWorld.cs, compiled by csc): `ChatGPT.exe`, the app's main, in the scratch
  WindowsApps folder, whose child `codex.exe serve` holds the Codex home's databases and the writer locks of the
  conversations that are loaded; and the engine `codex.exe` at the scratch official location, which answers
  `--version`, `queue --help`, `queue --thread T --message=M` and `app-server --stdio`;
* the driver, which is this process: Codex's databases (tests/codexsim.py's `CodexHome`, the real tables), the queue
  Codex keeps and the turns the app starts from it, the usage the app server reports.

The scripted day. One day is 24 slots of `--slot-seconds` (150 s: a day in an hour, and the 24-hour soak is 24 days);
the slot's event is `DAY[slot]`. Time is compressed by data and by cadence, not by a clock: the product has no test
clock a running watcher can be given (the `clock=` of `Engine`, `Waking` and the Backend are in-process, a harness's;
`CODEX_AUTO_RESUME_*` has no time variable), so a usage reset hint is a few seconds ahead (`RESET_AHEAD`), the engine's
own grace (60 s) and polls (30 s) are real, and a sleep cannot be made on a PC that is in use: its marker is the
wake event, which is what a wake from sleep sets (runtime/waking.py `_heard`) and Retry now signals.

  usage_limit     a usage-limit failure: waits for its reset, is sent ONE continuation, Codex starts the turn, recovered
  transient       a server-overloaded failure: recovered the same way, after the transient ladder's first wait
  unauthorized, bad_request, other_error, new_conversation
                  nothing may happen: no record, no send
  settings        the continuation style is flipped in settings.json, then a usage-limit failure: the one continuation's
                  length is the new style's (the setting was adopted before the send)
  wake            the wake event is set: a tick runs within seconds although the poll is 30 s
  app_cycle       the app closes, a usage-limit failure falls due while it is closed (no send), the app opens, recovered

Every event is answered by the state file (interruptions, watcher_status), the Codex queue the stand-in kept, or both;
an event with no answer by its deadline, a second send for one conversation, or a send where none is right fails.

The report (JSON and text) holds counts, kinds, times and numbers, no conversation id, no text and no path of a person.
Verdict: no crash, memory at parity (`parity_verdict`), every event answered. The processes it started are ended by pid.

The memory rule (the owner, DECISIONS.md "Two maintainer answers (2026-12-01 ~19:35)"): PARITY with v0.6.26. On the same script,
the Rust watcher's private-commit rise - the last window's median against the reference window's - is at most the v0.6.26
watcher's rise, floored at 0, plus 1 MiB (PARITY_SLACK_BYTES); handles and threads keep their limits (+25, +8 at the maxima). The
v0.6.26 run is made beside the Rust one by `--paired` (its own world, the same script, `<report>-reference.json`), or an
earlier one is named by `--reference-report`. A Rust run with neither is "not judged", never passed. A `--engine python`
run is the reference: its memory is reported, not judged. Judged against a reference, both runs' reference windows open
after the warm-up they share (seat soakgrow): the later of their first recoveries answered, when each watcher has paid the
one-time cost of its first continuation (`first_recovery_answered`); for 24 hours that is long before the second hour.

    python -X utf8 tests/rustdiff/soak.py --engine rust --paired --hours 24 --report-dir <folder outside the repository>

`--probe` (seat soakmem): the watcher is given CAR_SOAK_PROBE, naming `<report>-probe.jsonl` beside the report. A core built
with car-host's feature `soak-probe` (`cargo build --release --locked -p car-host --features soak-probe --target-dir
target/soakprobe`, then `--core-dir target/soakprobe/release`) appends one line there every 30 s: the bytes Rust holds, what
SQLite holds, every heap's summary and every long-lived collection's size (car-watcher's src/probe.rs). A shipped core
writes nothing there; the report then says no probe line was written.

`--edition advanced` (seat advsoak; soak_advanced.py holds its layout, its armed capabilities and its proof): the watcher is
the advanced edition's - the same host beside the advanced workspace's core (`--core-dir`: advanced/rust/target/release), or
v0.6.26's advanced package out of git - in a world of its own with the same script, the same rule and the same thresholds. The
run ends at its start, with no report, where the watcher did not load the advanced edition; the reference of a pair too.

    python -X utf8 tests/rustdiff/soak.py --edition advanced --engine rust --paired --hours 24 --report-dir <folder>
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import random
import shutil
import signal
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GUI = ROOT / "gui"
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
for _folder in (str(HERE), str(ROOT / "tests")):
    if _folder not in sys.path:
        sys.path.insert(0, _folder)

import soak_advanced  # noqa: E402  (beside this file)

# --------------------------------------------------------------------------------------------- the script

SLOT_SECONDS = 150.0
# A usage reset hint this far ahead of the failure: far enough that the watcher sees the failure first.
RESET_AHEAD = 12
# The app's own work: from the queued item to the started turn, and the turn's length.
START_AFTER = 3.0
TURN_SECONDS = 4.0
# How long an answer may take, from the event: a poll (30 s), the reset's grace (60 s), the send, the watch, the settle.
ANSWER_SECONDS = 300.0
# How long "nothing happens" is watched before it is believed: two polls and a margin.
SILENCE_SECONDS = 80.0
# The wake event must be answered by a tick this soon.
WAKE_SECONDS = 12.0

# One day: slot -> event. 14 recoveries, 5 silences, 2 settings, 2 wakes, 2 app cycles (a settings and an app cycle each
# also recover one conversation).
DAY = ["usage_limit", "new_conversation", "transient", "usage_limit", "unauthorized", "settings",
       "usage_limit", "bad_request", "wake", "usage_limit", "app_cycle", "transient",
       "usage_limit", "new_conversation", "settings", "usage_limit", "wake", "usage_limit",
       "transient", "app_cycle", "usage_limit", "other_error", "usage_limit", "new_conversation"]
# The product's own cadence, by which the script is timed - the same numbers in v0.6.26 and in the port:
# * a tick every POLL_SECONDS (the state's poll_seconds, 30: src/codex_auto_resume/store/schema.py and runtime/loop.py
#   DEFAULT_POLL; rust/crates/car-watcher/src/watchloop.rs DEFAULT_POLL): failures are detected, due records sent and
#   recovery turns observed only at a tick;
# * a usage-limit record falls due RESET_GRACE_SECONDS after its reset (engine/options.py reset_grace_seconds = 60;
#   car-engine options.rs reset_grace_seconds);
# * a due record that finds no app waits STATE_POLL_SECONDS before it looks again (engine/options.py state_poll_seconds =
#   60, engine/dispatch.py `waiting_for_app` ... poll; car-engine options.rs state_poll_seconds) - it is not woken when
#   the app opens;
# * a recovery turn that ended goes to turn_completed at the first tick that sees it, and to recovered at a later tick
#   SETTLE_SECONDS after it ended (engine/outcome.py `observe`, settle_seconds = 10; car-engine outcome.rs): two ticks.
POLL_SECONDS = 30.0
RESET_GRACE_SECONDS = 60.0
STATE_POLL_SECONDS = 60.0
SETTLE_SECONDS = 10.0
# What one send costs the tick it is made in, measured (2026-12-11, this PC in use): the "loaded" look, the claim and the
# queue's receipt took 8-10 s a send in both engines, and a tick sends every record that is due before its next look -
# the compact script's four sends fell in one tick (146-184 s) and were answered together at 243-247 s.
SEND_SECONDS = 10.0
# The settings event's failure comes this long after the style is written; the app cycle's this long after the app closed.
SETTINGS_FAILURE_AFTER = 8.0
APP_FAILURE_AFTER = 6.0
# How long the app cycle keeps the app closed: its failure falls due while it is closed, and a tick sees it so.
APP_CLOSED_SECONDS = APP_FAILURE_AFTER + RESET_AHEAD + RESET_GRACE_SECONDS + POLL_SECONDS
# The compact script of a run too short for a day (the self-check): offset seconds, event. The app cycle comes first and
# every other recovery falls due after the app has opened again (`blocked_by_app` is empty): a record that falls due while
# the app is closed waits STATE_POLL_SECONDS past the opening, then two ticks for its outcome, and the first compact script
# (3 usage_limit, 30 settings, 44 transient, 100 app_cycle) put all three early recoveries into the app cycle's closed
# window - answered 280-310 s after their events in both engines (the paired self-check of 2026-12-11, rust/GROUNDWORK.md
# "Soak fix (2026-12-11)").
COMPACT = [(3, "app_cycle"), (10, "new_conversation"), (16, "unauthorized"), (24, "wake"), (50, "usage_limit"),
           (56, "settings"), (120, "transient")]
# The self-check must end ANSWER time after its last event: a run shorter than this takes the compact script.
COMPACT_BELOW_SECONDS = 1200.0

RECOVERIES = {"usage_limit", "transient", "settings", "app_cycle"}
SILENCES = {"new_conversation", "unauthorized", "bad_request", "other_error"}
STYLES = ("minimal", "detailed", "standard")


class Event:
    def __init__(self, index: int, at: float, kind: str):
        self.index, self.at, self.kind = index, at, kind
        self.fired_at = None
        self.thread = None
        self.answered_at = None
        self.failed = None
        self.detail = {}

    @property
    def done(self) -> bool:
        return self.answered_at is not None or self.failed is not None

    def view(self, origin: float) -> dict:
        return {"index": self.index, "kind": self.kind, "planned_s": round(self.at, 1),
                "fired_s": None if self.fired_at is None else round(self.fired_at - origin, 1),
                "answered_s": None if self.answered_at is None else round(self.answered_at - origin, 1),
                "answer_seconds": (None if self.answered_at is None or self.fired_at is None
                                   else round(self.answered_at - self.fired_at, 1)),
                "ok": self.answered_at is not None and self.failed is None, "failed": self.failed,
                "detail": self.detail}


def build_script(hours: float, slot_seconds: float = SLOT_SECONDS, drain: float = ANSWER_SECONDS) -> list:
    """The events of a run of `hours`: whole days of 24 slots, the last event early enough to be answered; or the compact
    script where the run is shorter than COMPACT_BELOW_SECONDS. Pure: the same arguments, the same script."""
    total = hours * 3600.0
    if total < COMPACT_BELOW_SECONDS:
        return [Event(number, float(at), kind) for number, (at, kind) in enumerate(COMPACT)
                if (worst_answer(kind, at) if kind in RECOVERIES else at + SILENCE_SECONDS) <= total]
    events, number, slot = [], 0, 0
    while True:
        at = 20.0 + slot * slot_seconds
        if at + drain > total:
            break
        events.append(Event(number, at, DAY[slot % len(DAY)]))
        number, slot = number + 1, slot + 1
    return events


def send_window(kind: str, at: float) -> tuple:
    """(earliest, latest): when the product may send the one continuation of the recovery event `kind` fired at `at`, by
    the product's cadence above, the time a tick itself takes left out. A usage limit (and the settings and app cycle's)
    falls due RESET_GRACE after its reset and is sent at the first tick from then; a transient is detected at the first
    tick after it and sent at the next (its ladder's first wait is shorter than a poll). The app cycle's record is due
    while the app is closed; the look that found it so comes back STATE_POLL later, at a tick. Pure."""
    if kind == "transient":
        return at, at + 2 * POLL_SECONDS
    if kind == "app_cycle":
        opened = at + APP_CLOSED_SECONDS
        return opened, opened + STATE_POLL_SECONDS + POLL_SECONDS
    failure = at + (SETTINGS_FAILURE_AFTER if kind == "settings" else 0.0)
    due = failure + RESET_AHEAD + RESET_GRACE_SECONDS
    return due, due + POLL_SECONDS


def worst_answer(kind: str, at: float) -> float:
    """When the recovery event `kind` fired at `at` is answered at the latest by the product's cadence: its latest send,
    the app's start and the turn (START_AFTER, TURN_SECONDS), then the tick that sees the turn end and the tick
    SETTLE_SECONDS after it (two polls, SETTLE_SECONDS < POLL_SECONDS). The time the ticks themselves take is left out:
    SEND_SECONDS for each send made in one (a caller adds it). Pure."""
    return send_window(kind, at)[1] + START_AFTER + TURN_SECONDS + 2 * POLL_SECONDS


def blocked_by_app(events: list) -> list:
    """The recovery events of a script, other than the app cycles, whose send window meets a window an app cycle keeps the
    app closed: each such record waits for the app and STATE_POLL past its opening, which is the app cycle's question, not
    theirs. A script's events should leave this empty. Pure: (index, kind) of each."""
    closed = [(event.at, event.at + APP_CLOSED_SECONDS) for event in events if event.kind == "app_cycle"]
    found = []
    for event in events:
        if event.kind not in RECOVERIES or event.kind == "app_cycle":
            continue
        low, high = send_window(event.kind, event.at)
        if any(low <= opened and shut <= high for shut, opened in closed):
            found.append((event.index, event.kind))
    return found


# ------------------------------------------------------------------------------------ the verdict, pure


def median(values) -> float:
    return float(statistics.median(values)) if values else 0.0


def windows(total_seconds: float, warmed=None) -> tuple:
    """(warmup, width): the reference window is [warmup, warmup + width], the last one [total - width, total].
    For 24 hours: the second hour and the last hour. Shorter runs scale the same way (a twelfth of the run is the warmup,
    at most an hour; a window is a third of what is left, at most an hour). `warmed`: when the watcher's first-use
    warm-up ended (`first_recovery_answered`, the later of a pair's two runs); the reference window never opens before
    it (seat soakgrow)."""
    warmup = max(min(3600.0, total_seconds / 12.0), warmed or 0.0)
    width = min(3600.0, max(total_seconds - warmup, 0.0) / 3.0)
    return warmup, width


def first_recovery_answered(events: list):
    """When the run's first recovery was answered (seconds from t = 0; None if none was): the end of the watcher's
    warm-up. Both watchers pay a one-time cost on their first continuation and keep it: the Rust core reads its word
    catalogs then (car-words l10n.rs `with_catalog`, cached per language: +0.20 MiB held, a 1.3 MiB transient peak that
    leaves the process heap's committed size ~1.4 MiB higher), and v0.6.26 rose ~1.5 MiB at its first send too (rust/
    GROUNDWORK.md "Seat soakgrow"). A window that straddles that moment measures when the first send fell, not growth.
    `events`: a report's event views (`Event.view`)."""
    times = [float(event["answered_s"]) for event in events or ()
             if event.get("kind") in RECOVERIES and event.get("ok") and event.get("answered_s") is not None]
    return min(times) if times else None


# The rule (rust/GROUNDWORK.md "Seat soakmem"; the maintainer's answer of 2026-12-01): the Rust watcher's rise of median private
# commit from the reference window to the last is at most the v0.6.26 watcher's rise on the same script plus
# PARITY_SLACK_BYTES; the handle and thread counts' maxima in the last window at most the reference window's plus
# HANDLE_SLACK / THREAD_SLACK. (The first rule, +10 % and +1 MiB against the run's own second hour, was retired by the
# maintainer: the soak's world grows without end, and v0.6.26 rises the same way.)
PARITY_SLACK_BYTES = 1 << 20
# The release the rule compares with: the paired run's Python is this tag's (`start_reference`).
PARITY_REFERENCE = "v0.6.26"
HANDLE_SLACK = 25
THREAD_SLACK = 8


def memory_verdict(samples: list, total_seconds: float, warmed=None) -> dict:
    """One run's memory: the windows' medians, the rise between them, and the handle and thread limits (`counts_ok`).
    `samples`: dicts with t (seconds since the start), private, handles, threads. Whether the rise is allowed is
    `parity_verdict`'s, against the v0.6.26 run's. `warmed`: as `windows`."""
    warmup, width = windows(total_seconds, warmed)
    first = [s for s in samples if warmup <= s["t"] <= warmup + width]
    last = [s for s in samples if total_seconds - width <= s["t"] <= total_seconds + 1]
    verdict = {"rule": ("median private commit over [%.0f s, %.0f s] (the reference window) against [%.0f s, %.0f s] (the "
                        "last): the rise at most the v0.6.26 run's rise + %d bytes; handles +%d and threads +%d at the maxima"
                        % (warmup, warmup + width, total_seconds - width, total_seconds, PARITY_SLACK_BYTES,
                           HANDLE_SLACK, THREAD_SLACK)),
               "reference_samples": len(first), "last_samples": len(last), "warmup_s": warmup}
    if len(first) < 3 or len(last) < 3:
        verdict.update(enough=False, counts_ok=False, flat=False,
                       why="too few samples in a window (%d, %d)" % (len(first), len(last)))
        return verdict
    a, b = median([s["private"] for s in first]), median([s["private"] for s in last])
    handles = (max(s["handles"] for s in first), max(s["handles"] for s in last))
    threads = (max(s["threads"] for s in first), max(s["threads"] for s in last))
    verdict.update(enough=True, rise=b - a,
                   reference_median_private=a, last_median_private=b, ratio=round(b / a, 4) if a else None,
                   reference_max_handles=handles[0], last_max_handles=handles[1],
                   reference_max_threads=threads[0], last_max_threads=threads[1],
                   slope_bytes_per_day=slope(samples, warmup))
    reasons = []
    if handles[1] > handles[0] + HANDLE_SLACK:
        reasons.append("handles rose from %d to %d" % handles)
    if threads[1] > threads[0] + THREAD_SLACK:
        reasons.append("threads rose from %d to %d" % threads)
    # `flat` stays None until parity_verdict has the reference's rise: a run alone is never judged flat.
    verdict.update(counts_ok=not reasons, counts_why="; ".join(reasons), flat=None,
                   why="not judged: no v0.6.26 run to compare with")
    return verdict


def parity_verdict(memory: dict, reference) -> dict:
    """The maintainer's rule: `memory` (a Rust run's memory_verdict) against `reference` (the v0.6.26 run's on the same script,
    or None). Adds parity (judged, rises, the allowed rise) and sets flat and why: True only at parity with the counts
    in their limits; None ("not judged") where there is no usable reference; False otherwise."""
    out = dict(memory)
    if not memory.get("enough"):
        out.update(flat=False, judged=True)
        return out
    if reference is None or not reference.get("enough"):
        why = "no v0.6.26 run" if reference is None else "the v0.6.26 run has %s" % reference.get("why")
        out.update(flat=None, judged=False, why="not judged: %s to compare with" % why)
        return out
    # The main session's reading of the maintainer's rule (DECISIONS.md "Two maintainer answers"): v0.6.26's rise is floored at 0
    # first, so a reference that fell by noise never leaves the Rust run less than PARITY_SLACK_BYTES of room.
    allowed = max(reference["rise"], 0) + PARITY_SLACK_BYTES
    reasons = []
    if memory["rise"] > allowed:
        reasons.append("private commit rose %.2f MiB (%.1f -> %.1f), v0.6.26 %.2f MiB on the same script: more than its rise "
                       "+ 1 MiB" % (memory["rise"] / 1048576, memory["reference_median_private"] / 1048576,
                                    memory["last_median_private"] / 1048576, reference["rise"] / 1048576))
    if not memory["counts_ok"]:
        reasons.append(memory["counts_why"])
    out.update(judged=True, flat=not reasons, reference_rise=reference["rise"], allowed_rise=allowed,
               why="; ".join(reasons) or "at parity: rose %.2f MiB, v0.6.26 %.2f MiB" % (
                   memory["rise"] / 1048576, reference["rise"] / 1048576))
    return out


def slope(samples: list, after: float):
    """Least-squares slope of private commit over the samples after `after`, in bytes per day (reported, not a gate)."""
    points = [(s["t"], s["private"]) for s in samples if s["t"] >= after]
    if len(points) < 3:
        return None
    mean_t = sum(t for t, _ in points) / len(points)
    mean_p = sum(p for _, p in points) / len(points)
    spread = sum((t - mean_t) ** 2 for t, _ in points)
    return round(sum((t - mean_t) * (p - mean_p) for t, p in points) / spread * 86400.0) if spread else None


def verdict_of(events: list, samples: list, crash, total_seconds: float, duplicates: list, reference=None,
               engine: str = "rust") -> dict:
    """The run's verdict. `reference`: the v0.6.26 run's samples on the same script, or None. A Rust run passes only with
    its memory at parity (`parity_verdict`); a `python` run is the reference itself: its memory is reported, not judged."""
    unanswered = [event for event in events if event.answered_at is None or event.failed is not None]
    answered = {"events": len(events), "answered": len(events) - len(unanswered),
                "failed": [{"index": e.index, "kind": e.kind, "why": e.failed or "no answer"} for e in unanswered],
                "duplicate_sends": duplicates}
    memory = judge_memory(samples, total_seconds, reference, engine)
    passed = crash is None and memory_passes(memory, engine) and not unanswered and not duplicates
    return {"passed": passed, "no_crash": crash is None, "crash": crash, "memory": memory, "answers": answered}


def judge_memory(samples: list, total_seconds: float, reference, engine: str, warmed=None) -> dict:
    """`warmed`: the warm-up both runs share (`first_recovery_answered`, the later of the two), or None. Against a
    reference both runs' windows open after it; a pair too short to hold enough samples past it is not judged."""
    if engine == "python":
        memory = memory_verdict(samples, total_seconds)
        memory.update(judged=False, why="the v0.6.26 reference run: its rise is what a Rust run is judged against")
        return memory
    if reference is None:
        return parity_verdict(memory_verdict(samples, total_seconds), None)
    memory, theirs = memory_verdict(samples, total_seconds, warmed), memory_verdict(reference, total_seconds, warmed)
    if (warmed is not None and warmed > windows(total_seconds)[0]
            and not (memory.get("enough") and theirs.get("enough"))):
        out = dict(memory)
        out.update(flat=None, judged=False, why="not judged: too few samples past the warm-up both runs share (the first "
                                                "recovery answered at %.0f s)" % warmed)
        return out
    return parity_verdict(memory, theirs)


def memory_passes(memory: dict, engine: str) -> bool:
    """A Rust run's memory passes only when judged at parity (flat is True, never None); the reference run's counts only."""
    if engine == "python":
        return bool(memory.get("counts_ok"))
    return memory.get("flat") is True


def edition_of(report: dict) -> str:
    """The edition a report's watcher was: standard where an earlier report names none."""
    return report.get("edition") or "standard"


def edition_held(report: dict) -> bool:
    """Whether the run stayed the edition it names: an advanced run whose armed capabilities all stood on at its end. A
    standard run has nothing to hold."""
    return edition_of(report) == "standard" or (report.get("advanced") or {}).get("held") is True


def apply_reference(report: dict, reference_report) -> dict:
    """Judges a finished Rust report's memory against the v0.6.26 report of the same script (or None: not judged), and
    the verdict's pass again. The reference's script must be this run's: the same hours and slot."""
    verdict, engine = report["verdict"], report["engine"]
    reference = None
    if reference_report is not None:
        if (reference_report.get("engine") != "python" or reference_report.get("hours") != report["hours"]
                or reference_report.get("slot_seconds") != report["slot_seconds"]
                or edition_of(reference_report) != edition_of(report) or not edition_held(reference_report)):
            reference_report = None
        else:
            reference = reference_report.get("samples") or []
    total = report["hours"] * 3600.0
    # The warm-up both runs share (seat soakgrow): the later of the two first recoveries answered.
    mine = first_recovery_answered(report.get("events"))
    theirs = None if reference is None else first_recovery_answered(reference_report.get("events"))
    known = [at for at in (mine, theirs) if at is not None]
    warmed = max(known) if known and reference is not None else None
    memory = judge_memory(report["samples"], total, reference, engine, warmed)
    memory.update(first_recovery_answered_s=mine, reference_first_recovery_answered_s=theirs, shared_warmup_s=warmed)
    if reference_report is None and engine != "python":
        memory["why"] = "not judged: no v0.6.26 run of the same script to compare with"
    verdict["memory"] = memory
    answers = verdict["answers"]
    verdict["passed"] = (verdict["no_crash"] and memory_passes(memory, engine) and not answers["failed"]
                         and not answers["duplicate_sends"] and edition_held(report))
    report["reference_run"] = None if reference_report is None else {
        "engine": "python", "started_utc": reference_report.get("started_utc"),
        "verdict_passed": reference_report.get("verdict", {}).get("passed"),
        "events_answered": reference_report.get("verdict", {}).get("answers", {}).get("answered")}
    return report


# ---------------------------------------------------------------------------------- Win32, on a process of ours


class _Counters(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t), ("PrivateUsage", ctypes.c_size_t)]


class _Entry(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", ctypes.c_long),
                ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD]
    k.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
    k.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_Entry)]
    return k


def _seconds(filetime) -> float:
    return ((filetime.dwHighDateTime << 32) | filetime.dwLowDateTime) / 1e7


def sample_process(pid: int) -> dict | None:
    """The numbers of process `pid`, which the caller started: private commit and working set (bytes), open handles,
    threads, CPU seconds, and the file names of its child processes (no path, no command line). None where the process
    cannot be opened or is gone. Nothing of any other process is read: the snapshot's other rows are skipped."""
    k = _kernel()
    handle = k.OpenProcess(0x1000 | 0x0010, False, pid)      # QUERY_LIMITED_INFORMATION | VM_READ
    if not handle:
        return None
    try:
        counters = _Counters()
        counters.cb = ctypes.sizeof(counters)
        if not k.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return None
        count = wintypes.DWORD()
        k.GetProcessHandleCount(handle, ctypes.byref(count))
        created, ended, kernel, user = (wintypes.FILETIME() for _ in range(4))
        k.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(ended), ctypes.byref(kernel), ctypes.byref(user))
        if ended.dwLowDateTime or ended.dwHighDateTime:
            return None
        threads, children = None, []
        snapshot = k.CreateToolhelp32Snapshot(0x2, 0)
        if snapshot not in (None, -1, ctypes.c_void_p(-1).value):
            try:
                entry = _Entry()
                entry.dwSize = ctypes.sizeof(entry)
                more = k.Process32FirstW(snapshot, ctypes.byref(entry))
                while more:
                    if entry.th32ProcessID == pid:
                        threads = entry.cntThreads
                    elif entry.th32ParentProcessID == pid:
                        children.append(entry.szExeFile)
                    more = k.Process32NextW(snapshot, ctypes.byref(entry))
            finally:
                k.CloseHandle(snapshot)
        return {"private": int(counters.PrivateUsage), "working_set": int(counters.WorkingSetSize),
                "handles": int(count.value), "threads": threads, "cpu_seconds": round(_seconds(kernel) + _seconds(user), 2),
                "children": sorted(children)}
    finally:
        k.CloseHandle(handle)


# ------------------------------------------------------------------------------------ files another reads

# How long a whole-file write waits out a reader that holds the file. The stand-in's reads take milliseconds.
SHARED_WRITE_PATIENCE = 10.0


def write_shared(path: Path, text: str, encoding: str) -> None:
    """Replace `path` whole with `text` while another process may be reading it.

    The stand-in Codex (SoakWorld.cs) polls loaded.txt and usage.json with File.ReadAllLines / ReadAllText, which open
    with FileShare.Read only, and a watcher may read its settings file the same way. A write or a replace that lands
    inside one of those reads is refused with a sharing violation (PermissionError): the early soak of 2026-11-30 ended
    on one after 6900 s, the watcher healthy. The reader already tolerates the writer (it catches IOException and
    reads again on its next turn); this writer waits the read out, and still raises after SHARED_WRITE_PATIENCE.
    """
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding=encoding)
    deadline = time.monotonic() + SHARED_WRITE_PATIENCE
    while True:
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.05)


def writable_db(root: Path, name: str, patience: float = None):
    """codexsim's `CodexHome._db(name)` (one connection, committed on a clean exit), opened write-ready.

    SQLite opens a database read-only, silently, where its read-write open is refused (a sharing violation from another
    handle on the file), and the first write then fails with "attempt to write a readonly database": the accelerated soak
    of 2026-12-01 (seat soakmem) ended on one after 3480 s, the watcher healthy, on a PC busy with builds. Here the
    connection takes its write lock and writes its own user_version back unchanged first (a read-only open refuses that
    write); refused, it is closed and
    opened again every 50 ms, and after SHARED_WRITE_PATIENCE the error is raised as before. The body then runs inside
    that one transaction, as codexsim's own scope runs it."""
    deadline = time.monotonic() + (SHARED_WRITE_PATIENCE if patience is None else patience)
    while True:
        connection = sqlite3.connect(root / name, timeout=10)
        try:
            connection.execute("BEGIN IMMEDIATE")
            # A read-only open takes the lock all the same; the first write is what it refuses. The version written back
            # unchanged is that first write, inside the transaction the body runs in.
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            connection.execute("PRAGMA user_version = %d" % int(version))
            break
        except sqlite3.OperationalError as error:
            connection.close()
            if "readonly" not in str(error) or time.monotonic() >= deadline:
                raise
            time.sleep(0.05)

    class _Scope:
        def __enter__(self):
            return connection

        def __exit__(self, kind, *_):
            try:
                if kind is None:
                    connection.commit()
                else:
                    connection.rollback()
            finally:
                connection.close()
    return _Scope()


# --------------------------------------------------------------------------------------------- the world


def long_path(path) -> Path:
    return Path(os.path.realpath(str(path)))


def compile_world(folder: Path, edition: str = "standard") -> Path:
    """SoakWorld.cs as a console program, compiled by the in-box csc; the advanced edition's knows thread/queue/add too."""
    exe = folder / "SoakWorld.exe"
    done = subprocess.run([str(CSC), "-nologo", "-target:exe", "-platform:x64", "-optimize+", "-warnaserror"]
                          + (["-define:ADVANCED"] if edition == "advanced" else [])
                          + ["-out:" + str(exe), str(HERE / "SoakWorld.cs")],
                          capture_output=True, encoding="locale", errors="replace", creationflags=NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError("SoakWorld.cs did not compile:\n" + done.stdout + done.stderr)
    return exe


def host_sources() -> list:
    names, found = [], False
    for line in (GUI / "host.sources").read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("["):
            names.append(line)
    return names


def compile_host(folder: Path, probe: bool = False) -> Path:
    """CodexAutoResume.exe from gui/host.sources, as make_gui.ps1 and tests/test_host_shell.py compile it; with `probe`
    (--probe, seat soakmem) also /define:SOAK_PROBE, the host's managed-memory probe (HostMain.cs HostSoakProbe)."""
    exe = folder / "CodexAutoResume.exe"
    done = subprocess.run([str(CSC), "-nologo", "-target:winexe", "-platform:x64", "-optimize+", "-warnaserror"]
                          + (["-define:SOAK_PROBE"] if probe else []) + [
                           "-reference:System.dll", "-reference:System.Drawing.dll", "-out:" + str(exe),
                           "-win32manifest:" + str(GUI / "host.manifest")] + [str(ROOT / name) for name in host_sources()],
                          capture_output=True, encoding="locale", errors="replace", creationflags=NO_WINDOW)
    if done.returncode != 0:
        raise RuntimeError("the host did not compile:\n" + done.stdout + done.stderr)
    return exe


PUBLISHER = "2p2nqsd0c76g0"


class World:
    """The scratch PC: profile, local app data, a Codex home with the real tables, the Codex stand-in, an installation."""

    def __init__(self, base: Path, engine: str, core_dir: Path, src: Path | None, edition: str = "standard"):
        self.base, self.engine, self.core_dir, self.edition = base, engine, core_dir, edition
        self.home = base / "install home"
        self.codex_home = base / "codex"
        self.local = base / "local"
        self.program = base / "program"
        self.driver = base / "driver"
        self.outbox = self.driver / "outbox"
        # The product's own Python: this tree's src (the v0.6.26 tag's), or a tag's, taken out of git (--reference).
        self.src = Path(src) if src else ROOT / "src"
        self.started = []                 # (name, Popen) of every process this world started: ended by pid at the end
        self.probe = None                 # --probe: the file CAR_SOAK_PROBE names for the watcher
        self.watcher = None
        self.app_main = None
        self.server_pid = None
        for folder in (self.home / "config", self.home / "logs", self.codex_home, self.local, self.program,
                       self.driver, self.outbox, base / "profile"):
            folder.mkdir(parents=True, exist_ok=True)
        self.engine_exe = self.local / "OpenAI" / "Codex" / "bin" / "5ca1ab1e" / "codex.exe"
        self.app_exe = (self.program / "WindowsApps" / ("OpenAI.Codex_26.1.0.0_x64__" + PUBLISHER) / "app" / "ChatGPT.exe")
        self.settings_file = self.home / "config" / "settings.json"
        self.style = "standard"
        self.write_settings()

    # -- the stand-in programs
    def install_stand_ins(self, world_exe: Path) -> None:
        for exe, lines in ((self.engine_exe, ["version=0.153.4", "world=%s" % self.driver, "outbox=%s" % self.outbox]),
                           (self.app_exe, ["engine=%s" % self.engine_exe, "world=%s" % self.driver])):
            exe.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(world_exe, exe)
            (exe.parent / "soakworld.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    def environment(self) -> dict:
        env = {key: value for key, value in os.environ.items()
               if not key.upper().startswith(("CODEX_AUTO_RESUME", "CAR_CORE", "CODEX_HOME", "CAR_SOAK_PROBE"))}
        base = self.base
        env.update(USERPROFILE=str(base / "profile"), HOME=str(base / "profile"), LOCALAPPDATA=str(self.local),
                   APPDATA=str(self.local), CODEX_HOME=str(self.codex_home), ProgramW6432=str(self.program),
                   CODEX_AUTO_RESUME_HOME=str(self.home), CODEX_AUTO_RESUME_CODEX_EXE=str(self.engine_exe),
                   # The core's real-engine guard: nothing of this PC's installed Codex is found, listed or started.
                   CAR_NO_REAL_ENGINE="1", PYTHONPATH=str(self.src),
                   # The Rust lane's other guards (seat coreport2): no power action, no program or window started for a person.
                   CAR_NO_REAL_POWER="1", CAR_NO_REAL_LAUNCH="1")
        if self.probe is not None:
            env["CAR_SOAK_PROBE"] = str(self.probe)
        if self.edition == "advanced":
            env.update(soak_advanced.guards(self.driver))
        return env

    def write_settings(self, style: str | None = None) -> None:
        if style is not None:
            self.style = style
        values = {"show_tray": False, "notifications": False, "notification_card": False,
                  "continuation_style": self.style}
        write_shared(self.settings_file, json.dumps(values), "utf-8")

    # -- the app
    def app_open(self) -> bool:
        stop = self.driver / "app.stop"
        stop.unlink(missing_ok=True)
        (self.driver / "server.pid").unlink(missing_ok=True)
        self.app_main = subprocess.Popen([str(self.app_exe)], cwd=str(self.app_exe.parent), env=self.environment(),
                                         creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
        self.started.append(("app main", self.app_main))
        until = time.monotonic() + 20
        while time.monotonic() < until:
            pid = self.read_server_pid()
            if pid:
                self.server_pid = pid
                return True
            time.sleep(0.1)
        return False

    def read_server_pid(self):
        try:
            return int((self.driver / "server.pid").read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return None

    def app_close(self) -> None:
        """The app closes: the stop file, and the two processes it started by pid if they do not end."""
        (self.driver / "app.stop").write_text("stop", encoding="ascii")
        main = self.app_main
        if main is not None:
            try:
                main.wait(timeout=15)
            except subprocess.TimeoutExpired:
                main.kill()
                main.wait()
        self.end_server()
        self.app_main = None

    def end_server(self) -> None:
        pid, self.server_pid = self.server_pid, None
        if not pid:
            return
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and sample_process(pid) is not None:
            time.sleep(0.2)
        if sample_process(pid) is not None:
            # a process this world's own app main started (its pid was written by it), still ours to end
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=NO_WINDOW)

    # -- the watcher
    def watcher_command(self) -> list:
        if self.engine == "rust":
            return [str(self.home / "app" / "bin" / "CodexAutoResume.exe"), "--home", str(self.home), "run"]
        if self.engine == "rust-console":
            return [str(self.home / "app" / "bin" / "codex-auto-resume.exe"), "--home", str(self.home), "run"]
        # The bundled runtime ignores PYTHONPATH (its ._pth file isolates it), so the product's folder goes on sys.path in
        # the program text. No reference guard (refguard.py): this is a product run on a scratch tree, not a reference, and
        # what it looks up is the scratch tree's own stand-in processes (ProgramW6432 and LOCALAPPDATA name it).
        from refpython import interpreter
        runner = self.python_module("codex_auto_resume.cli")
        return [str(interpreter("bundled")), "-X", "utf8", "-c", runner, "--home", str(self.home), "--quiet", "run"]

    def python_module(self, module: str) -> str:
        return ("import runpy, sys\nsys.path[:0] = [%r]\nsys.argv[:] = ['codex_auto_resume'] + sys.argv[1:]\n"
                "runpy.run_module(%r, run_name='__main__', alter_sys=True)" % (str(self.src), module))

    def bridge_command(self) -> list:
        """The long-lived bridge of this engine's own edition, as its Dashboard starts it (--edition advanced arms by it)."""
        if self.engine == "python":
            from refpython import interpreter
            return [str(interpreter("bundled")), "-X", "utf8", "-c", self.python_module("codex_auto_resume.controlcli"),
                    "--home", str(self.home), "serve"]
        return [str(self.home / "app" / "bin" / "codex-auto-resume.exe"), "bridge", "--home", str(self.home), "serve"]

    def install_rust(self, host: Path) -> None:
        bin_folder = self.home / "app" / "bin"
        bin_folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(host, bin_folder / "CodexAutoResume.exe")
        shutil.copyfile(self.core_dir / "car_core.dll", bin_folder / "car_core.dll")
        (self.home / "runtime.json").write_text(json.dumps({"home": str(self.home)}), encoding="utf-8")

    def install_console(self) -> None:
        """--engine rust-console: the console core alone (it links the watcher; no DLL, no host)."""
        bin_folder = self.home / "app" / "bin"
        bin_folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.core_dir / "codex-auto-resume.exe", bin_folder / "codex-auto-resume.exe")
        (self.home / "runtime.json").write_text(json.dumps({"home": str(self.home)}), encoding="utf-8")

    def start_watcher(self) -> subprocess.Popen:
        self.watcher = subprocess.Popen(self.watcher_command(), cwd=str(self.base), env=self.environment(),
                                        creationflags=NO_WINDOW, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
        self.started.append(("watcher", self.watcher))
        return self.watcher

    def helper(self, code: str, *arguments) -> subprocess.CompletedProcess:
        """A short run of the product's own named-event code on this scratch profile, on the bundled runtime (the events'
        names are made from the profile's folder, and the product is the one that made them)."""
        from refpython import interpreter
        return subprocess.run([str(interpreter("bundled")), "-X", "utf8", "-c",
                               "import sys; sys.path.insert(0, sys.argv[1])\n" + code, str(self.src), *map(str, arguments)],
                              env=self.environment(), capture_output=True, timeout=60, creationflags=NO_WINDOW)

    def signal_stop(self) -> None:
        self.helper("from codex_auto_resume.win.sync import StopEvent; StopEvent(sys.argv[2]).signal()",
                    self.home / "config")

    def signal_wake(self) -> bool:
        done = self.helper("from codex_auto_resume.win.sync import WakeEvent; "
                           "sys.exit(0 if WakeEvent(sys.argv[2]).signal() else 1)", self.home / "config")
        return done.returncode == 0

    def end_all(self) -> list:
        """Every process this world started, by pid; what could not be ended is named."""
        left = []
        self.end_server()
        for name, process in reversed(self.started):
            if process.poll() is None:
                process.kill()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    left.append((name, process.pid))
        return left


# ----------------------------------------------------------------------------------------- the Codex driver


class Codex:
    """Codex's side of the scratch home: the real tables (tests/codexsim.py), the queue, the turns the app starts."""

    def __init__(self, world: World, fault: str | None = None):
        from codexsim import CodexHome
        self.world, self.fault = world, fault
        self.home = CodexHome(world.codex_home)
        self.home.clock = time.time
        # Every write of the driver to Codex's databases, write-ready (writable_db).
        self.home._db = lambda name, root=world.codex_home: writable_db(root, name)
        self.requests = []               # (monotonic, thread, length) of every continuation the engine queued
        self.deletes = 0
        self.added = 0                   # of `requests`, those through thread/queue/add (--edition advanced)
        self.pending = []                # (due, thread, turn) the app is to start / finish
        self.usage_flips = []            # (when, "ok") the usage the app server reports
        self.loaded = []
        self.write_usage(None)
        (world.codex_home / "thread-writer-locks").mkdir(exist_ok=True)

    # -- the app server's own answers
    def write_usage(self, reset) -> None:
        """account/rateLimits/read: a window used up until `reset`, or room to spare."""
        used, resets = (100, int(reset)) if reset else (12, int(time.time()) + 3600)
        windows_ = {slot: {"usedPercent": used if slot == "primary" else 8, "windowDurationMins": 300 if slot == "primary" else 10080,
                           "resetsAt": resets} for slot in ("primary", "secondary")}
        text = json.dumps({"rateLimitsByLimitId": {"codex": dict(windows_)}})
        write_shared(self.world.driver / "usage.json", text, "utf-8")

    def load(self, thread: str) -> None:
        self.loaded.append(thread)
        write_shared(self.world.driver / "loaded.txt", "\n".join(self.loaded) + "\n", "ascii")

    # -- turns
    def usage_failure(self, thread: str, reset_ahead: int) -> None:
        now = int(time.time())
        self.home.fail_usage(thread, completed=now, reset=now + reset_ahead)
        self.home.set_turn(thread, self.home.turns(thread)[-1]["turn_id"], started_at=now - 20)
        self.write_usage(now + reset_ahead)
        self.usage_flips.append((time.time() + reset_ahead + 1, None))
        self.load(thread)

    def error_failure(self, thread: str, code: str) -> None:
        now = int(time.time())
        turn = self.home.fail_transient(thread, completed=now, code=code)
        self.home.set_turn(thread, turn, started_at=now - 20)
        self.load(thread)

    def new_conversation(self, thread: str) -> None:
        now = int(time.time())
        turn = self.home.add_turn(thread, status="completed", completed=now)
        self.home.set_turn(thread, turn, started_at=now - 20)
        self.load(thread)

    # -- the queue
    def serve_requests(self) -> int:
        """Codex's queue: each request file the stand-in `codex.exe queue` wrote is a message to queue; the app starts a turn
        from it a few seconds later. Returns how many were taken."""
        taken = 0
        for path in sorted(self.world.outbox.glob("*.req")):
            try:
                request = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            ack = path.with_suffix(".ack")
            if request.get("op") == "queue" and self.fault == "queue-fails":
                # --fault queue-fails: Codex's queue refuses every message; nothing is queued, the engine's send fails.
                self.requests.append((time.monotonic(), request["thread"], 0))
                ack.write_text("exit:1", encoding="ascii")
            elif request.get("op") == "queue":
                text = path.with_suffix(".msg").read_text(encoding="utf-8")
                payload = {"UserInput": {"content": [{"type": "text", "text": text}], "client_id": str(uuid.uuid4())}}
                self.queue_item(request["id"], request["thread"], payload, self.length(text))
                ack.write_text("ok", encoding="ascii")
            elif request.get("op") == "add":
                # --edition advanced: thread/queue/add, its own client id kept on the message as Codex keeps it.
                asked = json.loads(path.with_suffix(".msg").read_text(encoding="utf-8"))["params"]
                if self.fault == "queue-fails":
                    self.requests.append((time.monotonic(), asked["threadId"], 0))
                    ack.write_text("exit:1", encoding="ascii")
                else:
                    payload = {"UserInput": {"content": asked["input"], "client_id": asked["clientUserMessageId"]}}
                    self.added += 1
                    self.queue_item(request["id"], asked["threadId"], payload,
                                    self.length(asked["input"][0]["text"]))
                    ack.write_text("ok", encoding="ascii")
            elif request.get("op") == "delete":
                self.deletes += 1
                done = self.home.remove_queued(request["queued"])
                ack.write_text("deleted" if done else "gone", encoding="ascii")
            path.unlink(missing_ok=True)
            path.with_suffix(".msg").unlink(missing_ok=True)
            taken += 1
        return taken

    def length(self, text: str) -> int:
        """A continuation's length, which the settings event compares by style. In the advanced edition a style's words go
        with the marker or without it (marker_free_continuation's ceilings), so there it is the words' alone."""
        return len(soak_advanced.words_of(text)) if self.world.edition == "advanced" else len(text)

    def queue_item(self, queued: str, thread: str, payload: dict, length: int) -> None:
        """One message in Codex's queue, the app to start a turn from it START_AFTER later."""
        with self.home._db("queue_1.sqlite") as db:
            order = db.execute("SELECT coalesce(max(queue_order), 0) + 1 FROM queued_items").fetchone()[0]
            db.execute("INSERT INTO queued_items (id, thread_id, payload_json, queue_order) VALUES (?,?,?,?)",
                       (queued, thread, json.dumps(payload), order))
        self.requests.append((time.monotonic(), thread, length))
        self.pending.append((time.time() + START_AFTER, thread, None))

    def advance(self) -> None:
        """The app's own work that is due: start a turn from the head of a queue, finish a running one; the usage reset."""
        now = time.time()
        for item in list(self.pending):
            due, thread, turn = item
            if due > now:
                continue
            self.pending.remove(item)
            if turn is None:
                started = self.home.dispatch(thread, status="inProgress", progress=True)
                if started is not None:
                    self.home.set_turn(thread, started, started_at=int(now))
                    self.pending.append((now + TURN_SECONDS, thread, started))
            else:
                with self.home._db("thread_history_1.sqlite") as db:
                    row = db.execute("SELECT item_id FROM thread_items WHERE thread_id=? AND turn_id=? AND "
                                     "item_type='agentMessage'", (thread, turn)).fetchone()
                self.home.set_turn(thread, turn, status="completed", completed_at=int(now),
                                   final_agent_item_id=row[0] if row else None)
                self.home.catch_up(thread)
        for flip in list(self.usage_flips):
            if flip[0] <= now:
                self.usage_flips.remove(flip)
                if not self.usage_flips:
                    self.write_usage(None)

    def sends_for(self, thread: str) -> list:
        return [entry for entry in self.requests if entry[1] == thread]


# ---------------------------------------------------------------------------------------------- what is read


class State:
    """What the watcher left in its own state file (read-only, one short connection each time)."""

    def __init__(self, world: World):
        self.path = world.home / "config" / "state.sqlite"

    def _query(self, sql: str, arguments=()):
        try:
            connection = sqlite3.connect("file:%s?mode=ro" % self.path.as_posix(), uri=True, timeout=20)
        except sqlite3.Error:
            return []
        try:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(sql, arguments)]
        except sqlite3.Error:
            return []
        finally:
            connection.close()

    def records(self) -> dict:
        return {row["thread_id"]: row for row in self._query(
            "SELECT thread_id, state, retry_count, attempt_count, queue_id, recovery_attempts FROM interruptions")}

    def beat(self):
        """The watcher's last heartbeat: when, and its own number for its private memory."""
        rows = self._query("SELECT * FROM watcher_status")
        if not rows:
            return None
        row = rows[0]
        return {"at": row.get("last_tick_at"), "pid": row.get("pid"), "memory_peak": row.get("memory_peak"),
                "ok": row.get("last_tick_ok"), "engine_state": row.get("engine_state")}


# --------------------------------------------------------------------------------------------- the run


class Soak:
    def __init__(self, options):
        self.options = options
        self.total = options.hours * 3600.0
        self.events = build_script(options.hours, options.slot_seconds, options.drain)
        self.samples = []
        self.crash = None
        self.log_lines = []
        self.style_lengths = {}
        self.later = []                  # (monotonic due, callable)
        self.edition = getattr(options, "edition", "standard")
        self.reference_proof = None      # --edition advanced --paired: waits for the reference's own proof
        self.advanced = None             # --edition advanced: what was armed, and the proof (soak_advanced.py)

    def say(self, text: str) -> None:
        line = "[%7.1f s] %s" % (time.monotonic() - self.origin, text)
        print(line, flush=True)
        self.log_lines.append(line)

    # -- setup
    def setup(self) -> None:
        options = self.options
        base = long_path(tempfile.mkdtemp(prefix="car-soak-", dir=options.work))
        self.base = base
        core_dir = Path(options.core_dir)
        if options.engine in ("rust", "rust-console"):
            needs = (("car_core.dll",) if options.engine == "rust" else ("codex-auto-resume.exe",))
            for need in soak_advanced.core_files() if self.edition == "advanced" else needs:
                if not (core_dir / need).is_file():
                    raise SystemExit("no %s in %s: build it with `cargo build --release --locked` in %s" % (
                        need, core_dir, "advanced/rust/" if self.edition == "advanced" else "rust/"))
        tools = base / "tools"
        tools.mkdir()
        src = None
        if self.edition == "advanced":
            if options.engine == "python":
                src = soak_advanced.reference_tree(options.reference, base / "reference")
        elif options.reference:
            import released
            src = released.package(options.reference)
        self.world = World(base, options.engine, core_dir, src, self.edition)
        self.world.probe = getattr(options, "probe_file", None)
        self.world.install_stand_ins(compile_world(tools, self.edition))
        if options.engine == "rust":
            self.world.install_rust(compile_host(tools, probe=self.world.probe is not None))
        elif options.engine == "rust-console":
            self.world.install_console()
        if self.edition == "advanced" and options.engine != "python":
            soak_advanced.install_package(self.world.home, core_dir, base)
        # The state is made with the product's own store (this tree's src, the tag's): the Rust watcher opens the same file.
        sys.path.insert(0, str(self.world.src))
        # The state, as the product makes it, enabled now: failures before this are never taken up.
        from codex_auto_resume.store import Store
        store = Store(self.world.home / "config", migrate=True)
        store.set_enabled(True, time.time())
        store.close()
        self.codex = Codex(self.world, options.fault)
        self.state = State(self.world)

    # -- the events
    def new_thread(self) -> str:
        return str(uuid.uuid4())

    def fire(self, event: Event) -> None:
        now = time.monotonic()
        event.fired_at = now
        kind, codex = event.kind, self.codex
        event.thread = self.new_thread()
        if kind == "usage_limit":
            codex.usage_failure(event.thread, RESET_AHEAD)
        elif kind == "transient":
            codex.error_failure(event.thread, "serverOverloaded")
        elif kind == "unauthorized":
            codex.error_failure(event.thread, "unauthorized")
        elif kind == "bad_request":
            codex.error_failure(event.thread, "badRequest")
        elif kind == "other_error":
            codex.error_failure(event.thread, "other")
        elif kind == "new_conversation":
            codex.new_conversation(event.thread)
        elif kind == "settings":
            current = self.world.style
            style = STYLES[(STYLES.index(current) + 1) % len(STYLES)]
            self.world.write_settings(style)
            event.detail["style"] = style
            self.later.append((now + SETTINGS_FAILURE_AFTER, lambda e=event: self.settings_failure(e)))
            event.thread = None
        elif kind == "wake":
            event.detail["beat_before"] = (self.state.beat() or {}).get("at")
            event.detail["signalled"] = self.world.signal_wake()
            event.thread = None
        elif kind == "app_cycle":
            self.world.app_close()
            event.detail["closed"] = True
            self.later.append((now + APP_FAILURE_AFTER, lambda e=event: self.app_cycle_failure(e)))
            self.later.append((now + APP_CLOSED_SECONDS, lambda e=event: self.app_cycle_open(e)))
            event.thread = None
        self.say("event %d %s fired" % (event.index, kind))

    def settings_failure(self, event: Event) -> None:
        event.thread = self.new_thread()
        self.codex.usage_failure(event.thread, RESET_AHEAD)

    def app_cycle_failure(self, event: Event) -> None:
        event.thread = self.new_thread()
        self.codex.usage_failure(event.thread, RESET_AHEAD)

    def app_cycle_open(self, event: Event) -> None:
        event.detail["sends_while_closed"] = len(self.codex.sends_for(event.thread)) if event.thread else 0
        event.detail["opened"] = self.world.app_open()
        event.opened_at = time.monotonic()
        self.say("event %d: the app opened" % event.index)

    def check(self, event: Event, now: float, records: dict) -> None:
        """Answers one fired event, or fails it, or leaves it waiting."""
        kind, age = event.kind, now - event.fired_at
        if kind in SILENCES:
            if age < SILENCE_SECONDS:
                return
            sends = self.codex.sends_for(event.thread)
            if event.thread in records or sends:
                event.failed = "acted on a conversation nothing was due on (record %s, %d sends)" % (
                    records.get(event.thread, {}).get("state"), len(sends))
            else:
                event.answered_at = now
            return
        if kind == "wake":
            beat = (self.state.beat() or {}).get("at")
            before = event.detail.get("beat_before")
            if not event.detail.get("signalled"):
                event.failed = "the wake event was not there to signal"
            elif beat is not None and before is not None and beat > before:
                event.answered_at = now
                event.detail["tick_after_seconds"] = round(age, 1)
            elif age > WAKE_SECONDS:
                event.failed = "no tick within %d s of the wake event" % WAKE_SECONDS
            return
        # the recoveries
        thread = event.thread
        if thread is None:
            if age > ANSWER_SECONDS:
                event.failed = "its failure was never made"
            return
        sends = self.codex.sends_for(thread)
        if len(sends) > 1:
            event.failed = "%d continuations were sent for one failure" % len(sends)
            return
        record = records.get(thread)
        if record is not None and record["state"] == "recovered" and len(sends) == 1:
            if kind == "app_cycle":
                opened = getattr(event, "opened_at", None)
                if event.detail.get("sends_while_closed"):
                    event.failed = "a continuation was sent while the app was closed"
                    return
                if opened is None or sends[0][0] < opened:
                    event.failed = "the continuation did not wait for the app"
                    return
            if kind == "settings":
                style, length = event.detail["style"], sends[0][2]
                known = self.style_lengths.setdefault(style, length)
                event.detail["length"] = length
                if known != length:
                    event.failed = "the %s style's continuation was %d long, then %d" % (style, known, length)
                    return
                if (len(self.style_lengths) > 1 and len(set(self.style_lengths.values())) == 1):
                    event.failed = "the style change did not reach the continuation (all styles %d long)" % length
                    return
            event.answered_at = now
            event.detail["sends"] = 1
            return
        if record is not None and record["state"] in ("failed", "terminal_failure", "cancelled", "stopped_by_user",
                                                      "completed_no_progress", "retry_budget_exhausted",
                                                      "recovery_turn_failed", "no_progress_exhausted"):
            event.failed = "ended %s" % record["state"]
            return
        if age > ANSWER_SECONDS + (150 if kind == "app_cycle" else 0):
            event.failed = "no answer (record %s, %d sends)" % (record["state"] if record else None, len(sends))

    # -- the run
    def sample(self, t: float) -> None:
        watcher = self.world.watcher
        taken = sample_process(watcher.pid)
        if taken is None:
            return
        taken["t"] = round(t, 1)
        taken["children"] = taken["children"]
        self.samples.append(taken)
        self.say("sample: private %.1f MiB, working set %.1f MiB, %d handles, %s threads, cpu %.1f s, children %s" % (
            taken["private"] / 1048576, taken["working_set"] / 1048576, taken["handles"], taken["threads"],
            taken["cpu_seconds"], ",".join(taken["children"]) or "-"))

    def run(self) -> dict:
        options = self.options
        self.origin = time.monotonic()
        self.setup()
        self.origin = time.monotonic()
        self.say("scratch world ready; %d events planned over %.0f s; engine %s" % (len(self.events), self.total, options.engine))
        left = []
        try:
            if not self.world.app_open():
                raise RuntimeError("the stand-in app did not start")
            watcher = self.world.start_watcher()
            self.say("watcher started (pid %d)" % watcher.pid)
            self.wait_for_start()
            if self.edition == "advanced":
                self.prove_advanced()
                if self.reference_proof is not None:
                    self.reference_proof()
            self.origin = time.monotonic()      # t = 0: the watcher says it started
            next_sample = time.monotonic() + options.sample_seconds
            pending = list(self.events)
            end = self.origin + self.total
            hard_end = end + options.drain
            while True:
                now = time.monotonic()
                t = now - self.origin
                if options.fault == "crash" and t >= 40 and watcher.poll() is None:
                    # --fault crash: the watcher is killed by its pid, as a crash is seen from outside.
                    watcher.kill()
                    watcher.wait()
                if watcher.poll() is not None:
                    self.crash = {"at_seconds": round(t, 1), "exit_code": watcher.returncode}
                    self.say("the watcher ended by itself, exit %s" % watcher.returncode)
                    break
                self.codex.serve_requests()
                self.codex.advance()
                while pending and pending[0].at <= t:
                    self.fire(pending.pop(0))
                for due, call in list(self.later):
                    if due <= now:
                        self.later.remove((due, call))
                        call()
                if now >= next_sample:
                    self.sample(t)
                    if self.advanced is not None:
                        self.asked_to_stop()
                        self.watch_advanced()
                    next_sample += options.sample_seconds
                records = self.state.records()
                for event in self.events:
                    if event.fired_at is not None and not event.done:
                        self.check(event, now, records)
                if now >= end and all(e.done for e in self.events if e.fired_at is not None) and not pending and not self.later:
                    break
                if now >= hard_end:
                    break
                time.sleep(0.4)
            self.sample(time.monotonic() - self.origin)
            if self.edition == "advanced" and self.crash is None:
                self.read_advanced()
            if self.crash is None:
                self.stop_watcher()
        finally:
            left = self.world.end_all()
        return self.report(left)

    def asked_to_stop(self) -> None:
        """A pair's Rust run found no advanced edition: its reference ends too, by its own way out."""
        asked = getattr(self.options, "stop_file", None)
        if asked and os.path.exists(asked):
            raise soak_advanced.NotAdvanced("the run it is the reference of ended at its start")

    def watch_advanced(self) -> None:
        """At each sample: an armed capability that turned itself off is said when it is seen, not at the end."""
        for name, why in soak_advanced.turned_off(self.world.home).items():
            if name not in self.advanced["turned_off"]:
                self.advanced["turned_off"][name] = why
                self.say("%s turned itself off: %s" % (name, why))

    def bridge(self):
        world = self.world
        return soak_advanced.Bridge(world.bridge_command(), world.environment(), world.base)

    def prove_advanced(self) -> None:
        """--edition advanced, before t = 0: the capabilities turned on through the product's own bridge, then the proof
        that this watcher is the advanced edition at work; soak_advanced.NotAdvanced where it is not, which ends the run."""
        home, began = self.world.home, time.time()
        until = time.monotonic() + soak_advanced.PROOF_SECONDS
        with self.bridge() as bridge:
            edition = (bridge.ask("status").get("status") or {}).get("edition")
            missing = soak_advanced.proof_missing(edition, {name: "armed" for name in soak_advanced.armed_ids()},
                                                  soak_advanced.armed_ids())
            if missing is not None:
                raise soak_advanced.NotAdvanced("not the advanced edition: " + missing)
            soak_advanced.arm(bridge, self.base / "fleet")
            self.world.signal_wake()
            while True:
                states = soak_advanced.standing(soak_advanced.listing(bridge))
                acted = soak_advanced.acted_at_tick(home)
                missing = soak_advanced.proof_missing(edition, states, acted)
                if missing is None:
                    break
                if self.world.watcher.poll() is not None:
                    missing = "the watcher ended, exit %s" % self.world.watcher.returncode
                    until = 0
                self.asked_to_stop()
                if time.monotonic() >= until:
                    raise soak_advanced.NotAdvanced("not the advanced edition: " + missing)
                time.sleep(1.0)
        self.advanced = {"armed": list(soak_advanced.armed_ids()), "left_out": dict(soak_advanced.LEFT_OUT),
                         "proof": {"edition": edition, "acted_at_tick": acted, "seconds": round(time.time() - began, 1)},
                         "held": None, "turned_off": {}}
        self.say("%s: %d capabilities on; the watcher's own tick wrote %s" % (
            soak_advanced.PROVEN, len(states), ", ".join(acted)))

    def read_advanced(self) -> None:
        """--edition advanced, at the end: every armed capability still on (`held`), what each did, what a guard refused."""
        with self.bridge() as bridge:
            states = soak_advanced.standing(soak_advanced.listing(bridge))
        self.watch_advanced()
        for name, state in states.items():
            if state != "armed":
                self.advanced["turned_off"].setdefault(name, state)
        self.advanced.update(held=not self.advanced["turned_off"], activity=soak_advanced.activity(self.world.home),
                             refused=soak_advanced.refused(self.world.driver), queue_adds=self.codex.added)

    def wait_for_start(self) -> None:
        log = self.world.home / "logs" / "auto-resume.log"
        until = time.monotonic() + 90
        while time.monotonic() < until:
            if log.is_file() and "watcher started" in log.read_text(encoding="utf-8", errors="replace"):
                return
            if self.world.watcher.poll() is not None:
                return
            time.sleep(0.3)

    def stop_watcher(self) -> None:
        watcher = self.world.watcher
        self.world.signal_stop()
        try:
            code = watcher.wait(timeout=90)
            self.say("the watcher stopped by the stop event, exit %s" % code)
            self.stop_code = code
        except subprocess.TimeoutExpired:
            self.say("the watcher did not stop by the stop event in 90 s: ended by pid")
            self.stop_code = None

    def report(self, left: list) -> dict:
        duplicates = []
        for event in self.events:
            if event.thread and event.kind in RECOVERIES and len(self.codex.sends_for(event.thread)) > 1:
                duplicates.append(event.index)
        for event in self.events:
            if event.fired_at is None:
                event.failed = "never fired (the run ended first)"
        # the memory rule is judged over the run's own length
        total = max(self.total, self.samples[-1]["t"] if self.samples else self.total)
        verdict = verdict_of(self.events, self.samples, self.crash, self.total, duplicates, engine=self.options.engine)
        verdict["stopped_by_event"] = getattr(self, "stop_code", None) == 0
        verdict["left_running"] = [{"name": name, "pid": pid} for name, pid in left]
        children = sorted({name for s in self.samples for name in s["children"]})
        report = {"engine": self.options.engine, "edition": self.edition, "reference": self.options.reference or "this tree's src",
                  "fault": self.options.fault,
                  "hours": self.options.hours, "slot_seconds": self.options.slot_seconds,
                  "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - (time.monotonic() - self.origin))),
                  "verdict": verdict, "child_processes_seen": children,
                  "queue": {"continuations_sent": len(self.codex.requests), "deletes": self.codex.deletes},
                  "events": [event.view(self.origin) for event in self.events],
                  "samples": self.samples, "log": self.log_lines[-400:]}
        if self.advanced is not None:
            report["advanced"] = self.advanced
            verdict["passed"] = verdict["passed"] and edition_held(report)
        verdict["memory"]["first_recovery_answered_s"] = first_recovery_answered(report["events"])
        probe = getattr(self.options, "probe_file", None)
        if probe is not None:
            report["probe"] = probe_summary(probe)
        return report


def read_probe(path, host: bool = False) -> list:
    """The probe's lines (car-watcher's src/probe.rs), each a dict; a damaged line is skipped. With `host`, the C# host's
    own lines instead ({"host": {...}}, HostMain.cs HostSoakProbe), each the inner dict."""
    lines = []
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return lines
    for line in text.splitlines():
        try:
            found = json.loads(line)
        except ValueError:
            continue
        if isinstance(found, dict) and ("host" in found) == host:
            lines.append(found["host"] if host else found)
    return lines


def probe_summary(path) -> dict:
    """The first and the last probe line's numbers, and every size that changed between them (file name only)."""
    lines = read_probe(path)
    summary = {"file": Path(path).name, "lines": len(lines)}
    if not lines:
        return summary
    first, last = lines[0], lines[-1]

    def numbers(line):
        heaps = line.get("heaps") or [[0, 0, 0]]
        return {"t": line.get("t"), "private": line.get("private"), "rust_live": line.get("rust_live"),
                "rust_blocks": line.get("rust_blocks"), "sqlite_used": line.get("sqlite_used"),
                "store_cache": line.get("store_cache"), "process_heap_allocated": heaps[0][0],
                "process_heap_committed": heaps[0][1], "heaps": len(heaps),
                "heaps_committed": sum(each[1] for each in heaps)}
    summary.update(first=numbers(first), last=numbers(last))
    sizes_first, sizes_last = first.get("sizes") or {}, last.get("sizes") or {}
    summary["sizes_changed"] = {name: [sizes_first.get(name), sizes_last.get(name)]
                                for name in sorted(set(sizes_first) | set(sizes_last))
                                if sizes_first.get(name) != sizes_last.get(name)}
    host = read_probe(path, host=True)
    if host:
        summary["host"] = {"lines": len(host), "first": host[0], "last": host[-1],
                           "managed_after_max": max(each.get("managed_after", 0) for each in host),
                           "freed_by_collection_median": statistics.median(
                               each.get("managed_before", 0) - each.get("managed_after", 0) for each in host)}
    return summary


def text_report(report: dict) -> str:
    verdict, memory, answers = report["verdict"], report["verdict"]["memory"], report["verdict"]["answers"]
    samples = report["samples"]
    lines = ["soak: %s watcher, %s edition, %.2f h, %s" % (report["engine"], edition_of(report), report["hours"],
                                                           "PASSED" if verdict["passed"] else "FAILED"),
             "no crash: %s%s" % (verdict["no_crash"], "" if verdict["crash"] is None else " (%s)" % verdict["crash"]),
             "memory at parity: %s (%s)" % ("not judged" if memory["flat"] is None else memory["flat"], memory["why"]),
             "  rule: %s" % memory["rule"]]
    if memory.get("shared_warmup_s") is not None:
        lines.append("  warm-up both runs share: their first recoveries answered at %s s and %s s; the reference window "
                     "opens at %.0f s" % (memory.get("first_recovery_answered_s"),
                                          memory.get("reference_first_recovery_answered_s"), memory.get("warmup_s", 0.0)))
    if memory.get("reference_rise") is not None:
        lines.append("  rise %.2f MiB; v0.6.26's %.2f MiB on the same script; allowed %.2f MiB" % (
            memory["rise"] / 1048576, memory["reference_rise"] / 1048576, memory["allowed_rise"] / 1048576))
    if "reference_median_private" in memory:
        lines.append("  private commit medians: %.1f MiB then %.1f MiB (ratio %s); handles max %s then %s; threads max %s then %s; "
                     "slope %s bytes/day (reported)" % (
                         memory["reference_median_private"] / 1048576, memory["last_median_private"] / 1048576, memory["ratio"],
                         memory["reference_max_handles"], memory["last_max_handles"], memory["reference_max_threads"],
                         memory["last_max_threads"], memory["slope_bytes_per_day"]))
    lines.append("events answered: %d of %d%s" % (answers["answered"], answers["events"],
                                                  "" if not answers["failed"] else "; failed: %s" % json.dumps(answers["failed"])))
    if answers["duplicate_sends"]:
        lines.append("duplicate sends for events %s" % answers["duplicate_sends"])
    if samples:
        first, last = samples[0], samples[-1]
        lines.append("samples: %d; first private %.1f MiB, %d handles, %s threads; last %.1f MiB, %d handles, %s threads; "
                     "cpu %.1f s" % (len(samples), first["private"] / 1048576, first["handles"], first["threads"],
                                     last["private"] / 1048576, last["handles"], last["threads"], last["cpu_seconds"]))
    lines.append("continuations sent: %d; queue deletes: %d; child processes seen: %s" % (
        report["queue"]["continuations_sent"], report["queue"]["deletes"], ", ".join(report["child_processes_seen"]) or "none"))
    if verdict.get("left_running"):
        lines.append("STILL RUNNING: %s" % verdict["left_running"])
    if report.get("advanced") is not None:
        lines += soak_advanced.text_lines(report["advanced"])
    probe = report.get("probe")
    if probe is not None and not probe["lines"]:
        lines.append("probe: no line was written (a core built without car-host's feature soak-probe?)")
    elif probe is not None:
        mib = lambda value: "-" if value is None else "%.2f" % (value / 1048576)
        first, last = probe["first"], probe["last"]
        lines.append("probe: %d lines; MiB first -> last: rust %s -> %s, sqlite %s -> %s, process heap allocated %s -> %s, "
                     "committed %s -> %s, all heaps committed %s -> %s (%s -> %s heaps)" % (
                         probe["lines"], mib(first["rust_live"]), mib(last["rust_live"]), mib(first["sqlite_used"]),
                         mib(last["sqlite_used"]), mib(first["process_heap_allocated"]), mib(last["process_heap_allocated"]),
                         mib(first["process_heap_committed"]), mib(last["process_heap_committed"]),
                         mib(first["heaps_committed"]), mib(last["heaps_committed"]), first["heaps"], last["heaps"]))
        lines.append("probe sizes that changed: %s" % (json.dumps(probe["sizes_changed"]) or "none"))
        host = probe.get("host")
        if host:
            lines.append("host probe: %d lines; managed MiB after a full collection %s -> %s (most %s); before it %s -> %s; "
                         "a collection freed %s MiB (median); gen2 collections %s -> %s" % (
                             host["lines"], mib(host["first"].get("managed_after")), mib(host["last"].get("managed_after")),
                             mib(host["managed_after_max"]), mib(host["first"].get("managed_before")),
                             mib(host["last"].get("managed_before")), mib(host["freed_by_collection_median"]),
                             host["first"].get("gen2"), host["last"].get("gen2")))
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="the watcher's soak on a scratch home (tests/rustdiff/soak.py)")
    parser.add_argument("--engine", choices=("rust", "rust-console", "python"), default="rust")
    parser.add_argument("--edition", choices=("standard", "advanced"), default="standard",
                        help="which edition's watcher: the advanced one runs with the capabilities soak_advanced.py arms, beside "
                             "v0.6.26's advanced edition, and ends at its start where it was not loaded")
    parser.add_argument("--hours", type=float, default=1.0)
    parser.add_argument("--slot-seconds", type=float, default=SLOT_SECONDS)
    parser.add_argument("--sample-seconds", type=float, default=60.0)
    parser.add_argument("--drain", type=float, default=ANSWER_SECONDS, help="seconds after the run for the last answers")
    parser.add_argument("--reference", metavar="TAG", default=None,
                        help="the Python product of this tag, taken out of git (default: this tree's src, the v0.6.26 tag's)")
    parser.add_argument("--core-dir", default=None,
                        help="where the Rust core is (default: the edition's own workspace's release folder)")
    parser.add_argument("--work", default=None, help="where the scratch tree is made (default: the system's temporary folder)")
    parser.add_argument("--report-dir", required=True, help="a folder outside the repository")
    parser.add_argument("--keep", action="store_true", help="keep the scratch tree")
    parser.add_argument("--probe", action="store_true",
                        help="give the watcher CAR_SOAK_PROBE (<report>-probe.jsonl): a core built with the feature soak-probe "
                             "writes its memory numbers there every 30 s")
    parser.add_argument("--paired", action="store_true",
                        help="run the v0.6.26 Python watcher beside this Rust one on the same script (its own world, "
                             "<report>-reference.json) and judge the memory against its rise")
    parser.add_argument("--reference-report", default=None,
                        help="judge the memory against this earlier --engine python report (the same hours and slot)")
    parser.add_argument("--report-name", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--stop-file", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--fault", choices=("crash", "queue-fails"), default=None,
                        help="prove the verdict catches a fault: crash (the watcher is killed at 40 s) or queue-fails (every "
                             "continuation is refused by Codex's queue)")
    options = parser.parse_args(argv)
    advanced = options.edition == "advanced"
    if options.core_dir is None:
        options.core_dir = str(soak_advanced.CORE_DIR if advanced else ROOT / "rust" / "target" / "release")
    if advanced and options.engine == "python" and options.reference is None:
        options.reference = PARITY_REFERENCE
    report_dir = Path(options.report_dir).resolve()
    try:
        report_dir.relative_to(ROOT)
        raise SystemExit("the report folder is inside the repository")
    except ValueError:
        pass
    report_dir.mkdir(parents=True, exist_ok=True)
    if (options.paired or options.reference_report) and options.engine == "python":
        raise SystemExit("--paired and --reference-report judge a Rust run; the python run is the reference")
    name = options.report_name or "soak-%s%s-%sh-%s" % (options.engine, "-advanced" if advanced else "", ("%g" % options.hours).replace(".", "_"),
                                                      time.strftime("%Y%m%d-%H%M%S"))
    pair = start_reference(options, report_dir, name) if options.paired else None
    options.probe_file = report_dir / (name + "-probe.jsonl") if options.probe else None
    soak = Soak(options)
    if advanced and pair is not None:
        soak.reference_proof = lambda: soak_advanced.wait_for_reference(pair, report_dir / (name + "-reference.log"))
    ended = []

    def interrupted(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, interrupted)
    signal.signal(signal.SIGBREAK, interrupted) if hasattr(signal, "SIGBREAK") else None
    try:
        report = soak.run()
    except KeyboardInterrupt:
        print("interrupted: the processes it started were ended by pid", flush=True)
        if pair is not None and pair.poll() is None:
            if advanced:
                soak_advanced.stop_reference(pair, report_dir / (name + "-reference.stop"))
            else:
                pair.terminate()
        return 130
    except soak_advanced.NotAdvanced as reason:
        print("FAILED AT THE START, nothing was measured: %s" % reason, flush=True)
        if pair is not None:
            soak_advanced.stop_reference(pair, report_dir / (name + "-reference.stop"))
        return 2
    except BaseException:
        # Whatever else ended an advanced run early (no core where it was looked for, say) ends its reference too.
        if advanced and pair is not None:
            soak_advanced.stop_reference(pair, report_dir / (name + "-reference.stop"))
        raise
    finally:
        base = getattr(soak, "base", None)
        if base is not None and not options.keep:
            shutil.rmtree(base, ignore_errors=True)
    if options.engine != "python":
        reference_file = (Path(options.reference_report) if options.reference_report
                          else report_dir / (name + "-reference.json") if pair is not None else None)
        if pair is not None:
            try:
                pair.wait(timeout=options.drain + 900)
            except subprocess.TimeoutExpired:
                pair.terminate()
        apply_reference(report, load_report(reference_file))
    (report_dir / (name + ".json")).write_text(json.dumps(report, indent=1), encoding="utf-8")
    text = text_report(report)
    (report_dir / (name + ".txt")).write_text(text, encoding="utf-8")
    print(text, flush=True)
    return 0 if report["verdict"]["passed"] else 1


def start_reference(options, report_dir: Path, name: str) -> subprocess.Popen:
    """--paired: the v0.6.26 Python watcher's soak on the same script, beside this one, in a world of its own (its own
    scratch tree, driver, stand-in Codex and profile: nothing is shared); its report is `<name>-reference.json`."""
    command = [sys.executable, "-X", "utf8", str(Path(__file__).resolve()), "--engine", "python",
               "--hours", repr(options.hours), "--slot-seconds", repr(options.slot_seconds),
               "--sample-seconds", repr(options.sample_seconds), "--drain", repr(options.drain),
               "--report-dir", str(report_dir), "--report-name", name + "-reference"]
    # Always a tag's Python, v0.6.26 unless --reference names another: this tree's src is the v0.6.27 Python since the
    # beta's #75 (git diff v0.6.26 HEAD -- src is no longer empty), which asks Windows' package manager for the Codex
    # app's folders and so pairs with this PC's own Codex app whenever one runs - two app mains, every recovery waiting
    # (rust/GROUNDWORK.md "Soak fix (2026-12-11)"). The Rust watcher lists none of this PC's Codex (CAR_NO_REAL_ENGINE).
    command += ["--reference", options.reference or PARITY_REFERENCE]
    if options.work:
        command += ["--work", options.work]
    if getattr(options, "edition", "standard") == "advanced":
        command += ["--edition", "advanced", "--stop-file", str(report_dir / (name + "-reference.stop"))]
    log = open(report_dir / (name + "-reference.log"), "w", encoding="utf-8")
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                            creationflags=NO_WINDOW)


def load_report(path):
    if path is None:
        return None
    try:
        found = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) else None


if __name__ == "__main__":
    sys.exit(main())
