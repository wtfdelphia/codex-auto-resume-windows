"""Seat watchfix, car-watcher: a settings reload (runtime/app.py `refresh_settings`) with an engine, on both sides.

`RELOAD` runs under the reference tag's Python: the tag's own `App` (enable_logging=False, its lines caught by a
handler of the script's own) on a scratch home whose state the tag's Store made, the administrator's keys the
scenario's (`_read_managed`), the default home's engine a recorder holding the tag's Store at the state folder
(`engine.store`), and `_homes` the tag's own `Homes` with a `HomeRun` per other home, each one's engine a recorder
that raises while the scenario says it refuses. The same scenario goes to car-watcher's App through car-harness
(`app.new {homes, store}`, `app.refresh {engine, store, homes, refuse}`, rust/crates/car-harness/src/watcherapp.rs), on a
second scratch home made the same way, the settings file written with the same bytes and the same stamp.

Equal at every step: whether the reload ended in a refusal, whether it adopted (the reference's answer; car-watcher's
`settings` event), what the default engine and each other home's engine were handed (the stored values and the keys
in force), the settings in force and whether a good read was had, the state's settings row (enabled, armed_at, poll_seconds, observe_only)
and every log line the step wrote, in order.

The scenarios: two homes, Observe only turned on and off by the file, the administrator's pause set (written as a
Pause, and made good again on an unchanged reload after a person re-armed) and cleared (nothing switched back on),
ForceObserveOnly set and cleared, a reload adopted with no engine (nothing written, and nothing on the next unchanged
reload either), MaxRecoveryAttempts handed to every engine; a home whose engine refuses (the reload ends there: the
later homes are not handed it, nothing is written, nothing is said, and the next unchanged reload does not do it again
- but a Pause the keys hold is made good then); a state row the writes cannot read (both writes recorded as failures);
no other homes at all; and a settings file never read well (no JSON) that then goes away: the reference's stamp
"seen" is False until a good read, so a missing file (stamp None) is read - the defaults, a good read.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3

from rustdiff import core, diffs, intended, reference

T0 = 1_700_000_000
STAMP0 = 1_750_000_000 * 10**9

RELOAD = r'''
import json, logging, os, sqlite3, sys
from pathlib import Path
from codex_auto_resume import config, managed, settings as policy
from codex_auto_resume.runtime import app as app_mod
from codex_auto_resume.runtime.homes import HomeRun, Homes
from codex_auto_resume.store import Store

scenarios = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
base = Path(sys.argv[2])
T0, STAMP0 = 1_700_000_000, 1_750_000_000 * 10**9
defaults = policy.defaults()
out = {"defaults": defaults, "results": []}


def write_settings(paths, overrides, index):
    values = dict(defaults)
    values.update(overrides if isinstance(overrides, dict) else {})
    paths.settings_file.parent.mkdir(parents=True, exist_ok=True)
    text = overrides if isinstance(overrides, str) else json.dumps(values, indent=2, sort_keys=True)
    paths.settings_file.write_text(text, encoding="utf-8")
    os.utime(paths.settings_file, ns=(STAMP0 + index * 10**9, STAMP0 + index * 10**9))


def edit_state(paths, step):
    database = Path(paths.state_dir) / "state.sqlite"
    with sqlite3.connect(database) as connection:
        if step.get("arm"):
            connection.execute("UPDATE settings SET enabled=1, armed_at=? WHERE singleton=1", (T0,))
        if step.get("damage"):
            connection.execute("UPDATE settings SET poll_seconds=1 WHERE singleton=1")
        if step.get("repair"):
            connection.execute("UPDATE settings SET poll_seconds=30 WHERE singleton=1")
    connection.close()


def row(paths):
    connection = sqlite3.connect(Path(paths.state_dir) / "state.sqlite")
    try:
        found = connection.execute(
            "SELECT enabled, armed_at, poll_seconds, observe_only FROM settings WHERE singleton=1").fetchone()
    finally:
        connection.close()
    return list(found)


class Recorder:
    def __init__(self, store=None):
        self.store, self.calls, self.refuse = store, [], False

    def apply_policy(self, values, keys=None):
        if self.refuse:
            raise RuntimeError("this home's engine refuses the policy")
        self.calls.append([json.loads(json.dumps(values, sort_keys=True)), list(keys.codes())])


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


for number, sc in enumerate(scenarios):
    paths = config.Paths(base / ("py-%d" % number) / "home")
    paths.ensure()
    with Store(paths.state_dir) as made:
        made.set_enabled(True, float(T0))
    # The second side's home: its state made by the same Store, the same way.
    twin = config.Paths(base / ("rs-%d" % number) / "home")
    twin.ensure()
    with Store(twin.state_dir) as made:
        made.set_enabled(True, float(T0))
    current = {"keys": managed.Managed(**sc.get("managed", {}))}
    app_mod.App._read_managed = staticmethod(lambda: current["keys"])
    write_settings(paths, sc.get("settings", {}), 0)
    app = app_mod.App(paths, codex_home=str(base / ("codex-%d" % number)), enable_logging=False)
    caught = Lines()
    app.logger.addHandler(caught)
    app.logger.setLevel(logging.INFO)  # as setup_logging leaves the watcher's logger
    store = Store(paths.state_dir)
    engine = Recorder(store)
    homes = [Recorder() for _ in range(sc.get("homes", 0))]
    if homes:
        app._homes = Homes(app)
        for index, each in enumerate(homes):
            app._homes.runs["home-%d" % index] = HomeRun("home-%d" % index, Path("home-%d" % index), None, None,
                                                         None, None, each)
    steps = []
    for index, step in enumerate(sc["steps"], start=1):
        if "settings" in step:
            write_settings(paths, step["settings"], index)
        if step.get("remove"):
            paths.settings_file.unlink()
        edit_state(paths, step)
        if "managed" in step:
            current["keys"] = managed.Managed(**step["managed"])
        for place, each in enumerate(homes):
            each.refuse = place in step.get("refuse", [])
        seen = len(caught.lines)
        refused, adopted = False, None
        try:
            adopted = app.refresh_settings(engine if step.get("engine", True) else None)
        except RuntimeError:
            refused = True
        steps.append({"refused": refused, "adopted": None if refused else adopted,
                      "applied": engine.calls, "homes_applied": [each.calls for each in homes],
                      "settings": json.loads(json.dumps(app.settings, sort_keys=True)), "row": row(paths),
                      "good": app._settings_good,
                      "lines": caught.lines[seen:]})
        engine.calls = []
        for each in homes:
            each.calls = []
    store.close()
    out["results"].append(steps)
sys.stdout.write(json.dumps(out, ensure_ascii=False))
'''

# The keys the scenarios set, as managed.Managed's fields.
PAUSE = {"disable_auto_resume": True}
OBSERVE = {"force_observe_only": True}

SCENARIOS = [
    {"homes": 2, "steps": [
        {},                                                     # unchanged: nothing handed, nothing written
        {"settings": {"observe_only": True}},                   # the file turns Observe only on
        {"settings": {"observe_only": False}},                  # and off
        {"managed": PAUSE},                                     # the administrator's pause: written as a Pause
        {"arm": True},                                          # a person re-armed; the unchanged reload pauses again
        {"managed": {}},                                        # the key goes: nothing switches recovery back on
        {"arm": True, "managed": OBSERVE},                      # ForceObserveOnly: Observe only in force and written
        {"managed": {}},                                        # and cleared
        {"settings": {"observe_only": True}, "engine": False},  # adopted with no engine: nothing written
        {},                                                     # unchanged with an engine: still nothing written
        {"settings": {"observe_only": False}},                  # the file again: written back
        {"managed": {"max_recovery_attempts": 3}},              # a ceiling handed to every engine
        {"settings": {"observe_only": True}, "managed": PAUSE},  # both at once
    ]},
    {"homes": 3, "steps": [
        {"settings": {"observe_only": True}, "refuse": [1]},    # the second home refuses: the reload ends there
        {},                                                     # unchanged: nothing handed, Observe only still unwritten
        {"settings": {"observe_only": False}},                  # the next change goes through every home
        {"managed": PAUSE, "refuse": [0]},                      # the first home refuses: no Pause written
        {},                                                     # unchanged: the Pause the keys hold is made good now
        {"arm": True, "refuse": [2]},                           # unchanged and refusing: no engine is asked
        {"managed": {}, "refuse": [2]},                         # the last home refuses
        {"settings": {"observe_only": True}},
    ]},
    {"homes": 1, "managed": PAUSE, "steps": [
        {"damage": True, "settings": {"observe_only": True}},   # the state's row cannot be read: both writes fail
        {"repair": True},                                       # unchanged: the Pause is made good once it can be
        {"settings": {"observe_only": False}},
    ]},
    {"homes": 0, "settings": {"observe_only": True}, "steps": [
        {"settings": {"observe_only": False}},
        {"managed": PAUSE},
        {"arm": True},
    ]},
    {"homes": 1, "settings": "{ not json", "steps": [         # never read well: no stamp seen (the reference's False)
        {"engine": False},                                      # still unreadable: nothing adopted
        {"remove": True, "engine": False},                      # the file goes: the defaults are read, a good read
        {"settings": {"observe_only": True}},                   # and a reload after it, as any other
    ]},
]

PREFIX = re.compile(r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] ")


def write_settings(path: Path, defaults: dict, overrides, index: int) -> None:
    """The defaults with `overrides` as JSON, or `overrides` itself when it is text (a file that holds no JSON)."""
    values = dict(defaults)
    values.update(overrides if isinstance(overrides, dict) else {})
    path.parent.mkdir(parents=True, exist_ok=True)
    text = overrides if isinstance(overrides, str) else json.dumps(values, indent=2, sort_keys=True)
    path.write_text(text, encoding="utf-8")
    os.utime(path, ns=(STAMP0 + index * 10**9, STAMP0 + index * 10**9))


def edit_state(state: Path, step: dict) -> None:
    connection = sqlite3.connect(state / "state.sqlite")
    try:
        with connection:
            if step.get("arm"):
                connection.execute("UPDATE settings SET enabled=1, armed_at=? WHERE singleton=1", (T0,))
            if step.get("damage"):
                connection.execute("UPDATE settings SET poll_seconds=1 WHERE singleton=1")
            if step.get("repair"):
                connection.execute("UPDATE settings SET poll_seconds=30 WHERE singleton=1")
    finally:
        connection.close()


def row(state: Path) -> list:
    connection = sqlite3.connect(state / "state.sqlite")
    try:
        return list(connection.execute(
            "SELECT enabled, armed_at, poll_seconds, observe_only FROM settings WHERE singleton=1").fetchone())
    finally:
        connection.close()


def sorted_json(value):
    return json.loads(json.dumps(value, sort_keys=True))


class ReloadDiff(diffs.Base):
    def test_reload(self):
        base = self.profile("homes")
        listing = self.profile("cases") / "cases.json"
        listing.write_text(json.dumps(SCENARIOS), encoding="utf-8")
        made = reference.run(RELOAD, str(listing), str(base), profile=self.profile("reference"))
        self.assertEqual(made.returncode, 0, made.stderr[-4000:].decode("utf-8", "replace"))
        expected = json.loads(made.stdout.decode("utf-8"))
        defaults = expected["defaults"]
        logs = self.profile("logs")
        with core.Harness(reference.scratch_environment(self.profile("rust"))) as harness:
            for number, scenario in enumerate(SCENARIOS):
                home = base / ("rs-%d" % number) / "home"
                state = home / "config"
                settings_file = state / "settings.json"
                log_file = logs / ("app-%d.log" % number)
                write_settings(settings_file, defaults, scenario.get("settings", {}), 0)
                keys = scenario.get("managed", {})
                session = number + 1

                def call(name, **fields):
                    _id, line = harness.call(name, session=session, **fields)
                    reply = json.loads(line.decode("utf-8"))
                    self.assertTrue(reply["reply"].get("ok"), line[:600])
                    return reply["reply"]["value"]

                made_app = call("app.new", home=str(home), project_root=str(core.ROOT),
                                codex_home=str(base / ("codex-rs-%d" % number)), managed=keys,
                                log_file=str(log_file), homes=scenario.get("homes", 0), store=True)
                self.assertNotIn("raised", made_app, made_app)
                # What App said as it was made is not a reload's (the reference's handler is attached after it).
                seen = len(log_file.read_text(encoding="utf-8").splitlines()) if log_file.exists() else 0
                actual = []
                for index, step in enumerate(scenario["steps"], start=1):
                    if "settings" in step:
                        write_settings(settings_file, defaults, step["settings"], index)
                    if step.get("remove"):
                        settings_file.unlink()
                    edit_state(state, step)
                    if "managed" in step:
                        keys = step["managed"]
                    engine = step.get("engine", True)
                    answer = call("app.refresh", managed=keys, engine=engine, store=engine,
                                  homes=scenario.get("homes", 0) > 0, refuse=step.get("refuse", []))
                    self.assertNotIn("raised", answer, answer)
                    lines = log_file.read_text(encoding="utf-8").splitlines() if log_file.exists() else []
                    refused = bool(answer.get("refused", False))
                    adopted = any(event.get("kind") == "settings" for event in answer.get("events", []))
                    actual.append({
                        "refused": refused, "adopted": None if refused else adopted,
                        "applied": [sorted_json(each) for each in answer.get("applied", [])],
                        "homes_applied": [[sorted_json(each) for each in calls]
                                          for calls in answer.get("homes_applied", [])],
                        "settings": sorted_json(answer["settings"]), "row": row(state), "good": answer["good"],
                        "lines": [PREFIX.sub("", line) for line in lines[seen:]]})
                    seen = len(lines)
                call("app.close")
                want = expected["results"][number]
                for index, (step, mine, theirs) in enumerate(zip(scenario["steps"], actual, want), start=1):
                    if diffs.encode(intended.without_relay(mine, theirs)) != diffs.encode(theirs):
                        apart = {field: [theirs.get(field), mine.get(field)] for field in sorted(set(mine) | set(theirs))
                                 if diffs.encode(mine.get(field)) != diffs.encode(theirs.get(field))}
                        self.fail("scenario %d step %d differs\n  step  %s\n  [reference, rust] by field  %s" % (
                            number, index, json.dumps(step), json.dumps(apart, ensure_ascii=False)[:3000]))
                self.assertEqual(len(actual), len(want), "scenario %d" % number)
        diffs.RECORD.append("ReloadDiff: %d scenarios, %d reloads, equal" % (
            len(SCENARIOS), sum(len(each["steps"]) for each in SCENARIOS)))
