"""Relay mode (settings `relay_mode`, off by default): an API key behind a relay, where no ChatGPT usage can be read.

On, four things change, and only these: a usage read Codex refuses because no account is signed in no longer holds a
recovery back at the usage gate or the re-check before the send; one conversation may be continued every 15 seconds and
96 times a day; the second to fifth Custom waits may be that short; and a paused goal in a conversation the app holds is
set active again. Off, every one of them is as it was - which tests/test_engine.py 15d,
tests/test_usage_probe_broken.py and the ladder's own tests hold, unchanged.

No real Codex runs: the engine runs over codexsim's stand-ins, and the usage helper is played over two pipes
(test_usage_refusal's).
"""
from __future__ import annotations

from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

_HERE = str(Path(__file__).resolve().parent)
for entry in (str(Path(_HERE).parent / "src"), _HERE):
    if entry not in sys.path:
        sys.path.insert(0, entry)

from codex_auto_resume import compat, ladder, settings  # noqa: E402
from codex_auto_resume.codex import appserver, goals as goals_db, transport  # noqa: E402
from codex_auto_resume.codex.usage import NO_ACCOUNT  # noqa: E402
from codex_auto_resume.engine import impossible, relaygoals  # noqa: E402
from codexsim import RESET  # noqa: E402
from test_engine import EngineCase, T1, dispatch_and_fail  # noqa: E402
from test_usage_refusal import BACKEND, METHOD, NOT_FOUND, SIGNED_OUT, Answering, read  # noqa: E402

NO_ACCOUNT_READ = {"available": None, "reset_at": None, "limit_type": "unknown", "reason": NO_ACCOUNT}
UNAVAILABLE_READ = {"available": None, "reset_at": None, "limit_type": "unknown", "reason": "usage_probe_unavailable"}
FAILED_READ = {"available": None, "reset_at": None, "limit_type": "unknown", "reason": "probe_failed"}
LIMITED_READ = {"available": False, "reset_at": RESET + 1800, "limit_type": "300m", "reason": "blocked"}


def relay(on=True, **values):
    return dict(settings.defaults(), relay_mode=on, **values)


class NoAccountReadTests(unittest.TestCase):
    """7: the SIGNED_OUT refusal is still REFUSED and a PASS, and its read says usage_no_account - nothing else does."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="car-relay-usage-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.backend = transport.Backend(self.home, self.home / "codex.exe")
        for stub in (patch.object(self.backend, "_compatible", return_value=None),
                     patch.object(self.backend, "_argv", return_value=["codex"]),
                     patch.dict(appserver.RESULTS, clear=True)):
            stub.start()
            self.addCleanup(stub.stop)

    def test_signed_out_is_refused_passes_and_reads_usage_no_account(self):
        limits, reason, check = read(self.backend, self.home, SIGNED_OUT)
        self.assertEqual(appserver.last_result(METHOD), appserver.REFUSED)
        self.assertEqual(check, compat.PASS)
        self.assertIsNone(limits["available"])
        self.assertEqual(limits["reason"], NO_ACCOUNT)
        self.assertEqual(reason, "usage_unknown")                     # what a record would wait under
        self.assertEqual(impossible.usage_reason(limits, None), "usage_unknown")
        self.assertNotIn("authentication", repr(limits))              # no word of Codex's answer is kept

    def test_the_match_ignores_case_and_reads_a_part(self):
        for message in ("Codex Account Authentication Required To Read Rate Limits",
                        "error: codex account authentication required to read rate limits (401)"):
            with self.subTest(message=message):
                self.assertTrue(appserver.no_account({"code": -32600, "message": message}))
        for error in (BACKEND, NOT_FOUND, {}, None, {"message": 7}, "codex account authentication required"):
            with self.subTest(error=error):
                self.assertFalse(appserver.no_account(error))

    def test_any_other_refusal_or_failure_is_the_reason_it_always_was(self):
        for error in (BACKEND, NOT_FOUND):
            with self.subTest(error=error):
                limits = read(self.backend, self.home, error)[0]
                self.assertEqual(limits["reason"], "usage_probe_unavailable")

        def refuse(*unused, **ignored):
            raise OSError("cannot start")
        with patch.object(appserver.S, "Popen", refuse):
            self.assertEqual(self.backend.usage()["reason"], "usage_probe_unavailable")

    def test_the_words_live_in_one_place(self):
        self.assertIn(SIGNED_OUT["message"], appserver.NO_ACCOUNT_MESSAGES)


class GateTests(EngineCase):
    """1-6: what the usage gate does with relay mode on and off."""

    def relay_on(self, on=True):
        self.h.engine.apply_policy(relay(on))

    def transient_due(self):
        self.h.home.fail_transient(T1)
        self.h.backend.loaded_map[T1] = "loaded"
        self.h.tick()
        self.h.now += 120

    def test_1_relay_on_no_account_transient_failure_is_sent(self):
        self.relay_on()
        self.h.backend.usage_result = dict(NO_ACCOUNT_READ)
        self.transient_due()
        self.h.tick()
        self.assertEqual(len(self.h.backend.send_calls), 1)

    def test_2_relay_on_no_account_usage_limit_after_its_reset_is_sent(self):
        self.relay_on()
        self.ready_after_reset()
        self.h.backend.usage_result = dict(NO_ACCOUNT_READ)
        self.h.engine._usage_cache = None
        self.h.tick()
        self.assertEqual(len(self.h.backend.send_calls), 1)

    def test_3_relay_on_a_failed_probe_still_waits(self):
        self.relay_on()
        for result in (UNAVAILABLE_READ, FAILED_READ):
            with self.subTest(result=result["reason"]):
                h = self.h = self.fresh()
                h.engine.apply_policy(relay())
                self.ready_after_reset(h)
                h.backend.usage_result = dict(result)
                h.engine._usage_cache = None
                h.tick()
                self.assertEqual(h.backend.send_calls, [])
                self.assertEqual((h.record()["state"], h.record()["last_error"]), ("waiting_for_usage", "usage_unknown"))

    def test_4_relay_on_usage_unavailable_still_waits(self):
        self.relay_on()
        self.ready_after_reset()
        self.h.backend.usage_result = dict(LIMITED_READ)
        self.h.engine._usage_cache = None
        self.h.tick()
        self.assertEqual(self.h.backend.send_calls, [])
        self.assertEqual(self.h.record()["state"], "waiting_for_usage")
        self.assertEqual(self.h.record()["last_error"], "usage_unavailable")

    def test_5_relay_on_no_account_before_the_reset_is_held_by_the_schedule(self):
        self.relay_on()
        self.h.backend.usage_result = dict(NO_ACCOUNT_READ)
        self.h.home.fail_usage(T1)
        self.h.backend.loaded_map[T1] = "loaded"
        self.h.tick()
        self.h.tick(advance=60)
        self.assertEqual(self.h.backend.send_calls, [])
        self.assertEqual(self.h.record()["state"], "waiting_reset")
        self.h.now = RESET + 61
        self.h.tick()
        self.assertEqual(len(self.h.backend.send_calls), 1)

    def test_6_relay_off_no_account_waits_as_before(self):
        self.relay_on(False)
        self.ready_after_reset()
        self.h.backend.usage_result = dict(NO_ACCOUNT_READ)
        self.h.engine._usage_cache = None
        self.h.tick()
        self.assertEqual(self.h.backend.send_calls, [])
        self.assertEqual((self.h.record()["state"], self.h.record()["last_error"]),
                         ("waiting_for_usage", "usage_unknown"))

    def test_6b_with_no_policy_applied_it_is_off(self):
        self.ready_after_reset()
        self.h.backend.usage_result = dict(NO_ACCOUNT_READ)
        self.h.tick()
        self.assertEqual(self.h.backend.send_calls, [])
        self.assertFalse(ladder.relay(self.h.engine.policy_values))

    def test_the_recheck_before_the_send_passes_no_account_only_with_relay_on(self):
        reads = []

        def usage():
            reads.append(1)
            # The gate's read is available; the re-check before the send finds no account.
            return {"available": True, "reset_at": None, "limit_type": "exposed_windows", "reason": "ok"} \
                if len(reads) == 1 else dict(NO_ACCOUNT_READ)
        for on, sent in ((False, 0), (True, 1)):
            with self.subTest(relay=on):
                h = self.h = self.fresh()
                h.engine.apply_policy(relay(on))
                self.ready_after_reset(h)
                reads.clear()
                h.backend.usage = usage
                h.engine._usage_cache = None
                original = h.engine.usage
                h.engine.usage = lambda: h.backend.usage()
                h.tick()
                h.engine.usage = original
                self.assertEqual(len(h.backend.send_calls), sent)
                if not sent:
                    self.assertEqual(h.record()["last_error"], "usage_recheck_failed")


class CapsTests(EngineCase):
    """8: the floor between two continuations and the day's count, with relay mode on and off."""

    def test_off_is_900_seconds_and_5_a_day(self):
        self.assertEqual(self.h.engine.caps(), (5, 900))
        self.h.engine.apply_policy(relay(False))
        self.assertEqual(self.h.engine.caps(), (5, 900))
        self.assertEqual(self.h.engine.caps("capacity"), (ladder.CAPACITY_PER_DAY, ladder.CAPACITY_SPACING))
        self.assertEqual(self.h.engine.caps("reset"), (ladder.RESET_PER_DAY, 900))

    def test_on_is_15_seconds_and_96_a_day(self):
        self.h.engine.apply_policy(relay())
        self.assertEqual(self.h.engine.caps(), (96, 15))
        self.assertEqual(self.h.engine.caps("capacity"), (96, 15))
        self.assertEqual(self.h.engine.caps("reset"), (96, 15))
        self.assertEqual(self.h.engine.caps("early"), (96, 15))

    def test_on_a_conversation_is_continued_again_seconds_later_and_off_not_for_15_minutes(self):
        for on, sent_by in ((True, 30), (False, None)):
            with self.subTest(relay=on):
                h = self.h = self.fresh()
                h.engine.apply_policy(relay(on, max_recovery_attempts=20, max_chain_continuations=10,
                                            max_no_progress=10))
                h.backend.after_accept = "queue"
                h.home.fail_transient(T1)
                h.backend.loaded_map[T1] = "loaded"
                h.tick()
                h.tick(advance=6)
                self.assertEqual(len(h.backend.send_calls), 1)
                first = h.now
                dispatch_and_fail(h.home, T1)          # the continuation's own turn fails again at once
                while h.now - first < 120 and len(h.backend.send_calls) == 1:
                    h.tick(advance=2)
                if sent_by is None:
                    self.assertEqual(len(h.backend.send_calls), 1)
                    self.assertEqual(h.records()[-1]["last_error"], "thread_submission_cooldown")
                else:
                    self.assertEqual(len(h.backend.send_calls), 2)
                    self.assertGreaterEqual(h.now - first, ladder.RELAY_SPACING)
                    self.assertLessEqual(h.now - first, sent_by)


class LadderTests(unittest.TestCase):
    """9: the Custom waits' lists, checks and preview, with relay mode on and off."""

    def test_off_every_list_and_bound_is_as_it_was(self):
        for field in ladder.STEP_FIELDS[1:]:
            self.assertEqual(ladder.choices_for(field), ladder.LATER_WAITS)
            self.assertEqual(ladder.choices_for(field, False), ladder.LATER_WAITS)
            self.assertIs(ladder.own_for(field), ladder.OWN[field])
        self.assertEqual(ladder.choices_for(ladder.STEP_FIELDS[0], True), ladder.FIRST_WAITS)
        self.assertIs(ladder.own_for(ladder.STEP_FIELDS[0], True), ladder.OWN[ladder.STEP_FIELDS[0]])
        self.assertEqual(ladder.spacing(settings.defaults()), ladder.SPACING)
        with self.assertRaises(settings.SettingsError):
            settings.validate_update({"retry_wait_2": "s15"})
        with self.assertRaises(settings.SettingsError):
            settings.validate_update({"retry_wait_2": "s30"}, relay=False)
        with self.assertRaises(settings.SettingsError):
            settings.validate_update({"retry_wait_3": "m5", "relay_mode": False}, relay=True)
        self.assertEqual(ladder.preview(dict(settings.defaults(), retry_timing="custom")),
                         [5, 900, 900, 900, 900])
        self.assertEqual(settings.coerce({"retry_wait_2": "s15"})["retry_wait_2"], "m15")

    def test_on_the_later_waits_start_at_15_seconds(self):
        later = ladder.choices_for("retry_wait_2", True)
        for wait in ("s15", "s30", "m1", "m2", "m5", "m10", "m15", "h6"):
            self.assertIn(wait, later)
        self.assertNotIn("s5", later)
        self.assertEqual(ladder.WAIT_SECONDS[ladder.RetryWait(later[0])], 15)
        self.assertEqual(settings.validate_update({"retry_wait_2": "s15", "relay_mode": True})["retry_wait_2"], "s15")
        self.assertEqual(settings.validate_update({"retry_wait_5": "s45"}, relay=True)["retry_wait_5"], "s45")
        self.assertEqual(settings.validate_update({"retry_wait_4": "s120"}, relay=True)["retry_wait_4"], "m2")
        self.assertEqual(settings.validate_update({"retry_wait_3": "h6"}, relay=True)["retry_wait_3"], "h6")
        for bad in ("s14", "s5", "h7", "s21601"):
            with self.subTest(bad=bad), self.assertRaises(settings.SettingsError):
                settings.validate_update({"retry_wait_2": bad}, relay=True)
        # The first wait is as it always is, relay mode or not.
        self.assertEqual(settings.validate_update({"retry_wait_1": "s5"}, relay=True)["retry_wait_1"], "s5")
        with self.assertRaises(settings.SettingsError):
            settings.validate_update({"retry_wait_1": "h3"}, relay=True)
        values = relay(retry_timing="custom", retry_wait_2="s15", retry_wait_3="s30", retry_wait_4="m1",
                       retry_wait_5="s45")
        self.assertEqual(settings.coerce(values)["retry_wait_2"], "s15")
        self.assertEqual(ladder.custom_steps(values), (5, 15, 30, 60, 45))
        self.assertEqual(ladder.preview(values), [5, 15, 30, 60, 45])
        self.assertEqual(ladder.preview(relay(retry_timing="normal")), [5, 20, 20, 20, 20])
        # Turned off again, the stored short waits read as their defaults and the floor is 15 minutes again.
        self.assertEqual(ladder.preview(dict(values, relay_mode=False)), [5, 900, 900, 900, 900])

    def test_a_stored_relay_mode_is_read_for_an_edit_that_does_not_name_it(self):
        folder = Path(tempfile.mkdtemp(prefix="car-relay-settings-"))
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "settings.json"
        with self.assertRaises(settings.SettingsError):
            settings.update(path, {"retry_wait_2": "s15"})
        settings.update(path, {"relay_mode": True})
        self.assertEqual(settings.update(path, {"retry_wait_2": "s15"})["retry_wait_2"], "s15")
        self.assertEqual(settings.load(path)["retry_wait_2"], "s15")
        settings.update(path, {"relay_mode": False})
        self.assertEqual(settings.load(path)["retry_wait_2"], "m15")

    def test_the_dashboards_check_reads_the_stored_relay_mode(self):
        from codex_auto_resume.control import policy
        folder = Path(tempfile.mkdtemp(prefix="car-relay-check-"))
        self.addCleanup(shutil.rmtree, folder, True)
        path = folder / "settings.json"

        class Holder(policy.SettingsMixin):
            def settings_path(self):
                return path
        holder = Holder()
        with self.assertRaises(Exception):
            holder.check_setting("retry_wait_2", "s15")
        settings.update(path, {"relay_mode": True})
        self.assertEqual(holder.check_setting("retry_wait_2", "s15"), {"name": "retry_wait_2", "value": "s15"})

    def test_the_schema_publishes_relay_lists_beside_the_usual_ones(self):
        described = {entry["name"]: entry for entry in settings.describe()}
        self.assertEqual(described["relay_mode"]["default"], False)
        self.assertEqual(described["relay_mode"]["group"], "windows")      # never offered over MCP or in the panel
        self.assertEqual(described["retry_wait_2"]["choices"], list(ladder.LATER_WAITS))
        self.assertEqual(described["retry_wait_2"]["relay_choices"], list(ladder.RELAY_LATER_WAITS))
        self.assertEqual(described["retry_wait_2"]["relay_custom"]["min"], 15)
        self.assertNotIn("relay_choices", described["retry_wait_1"])
        self.assertEqual(described["retry_timing"]["waits"], ladder.previews())
        from codex_auto_resume.mcp import tools
        self.assertNotIn("relay_mode", tools.settings_schema()["properties"])


def goals_database(home, rows):
    path = Path(home) / "goals_1.sqlite"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE IF NOT EXISTS thread_goals (thread_id TEXT PRIMARY KEY, goal_id TEXT, "
                   "objective TEXT, status TEXT, updated_at_ms INTEGER)")
        for thread, goal, status in rows:
            db.execute("INSERT OR REPLACE INTO thread_goals VALUES (?, ?, 'the words', ?, 1)", (thread, goal, status))
    return path


T2 = "22222222-2222-7222-8222-222222222222"
T3 = "33333333-3333-7333-8333-333333333333"


class GoalTests(EngineCase):
    """10: a paused goal in a conversation the app holds, set active again - with relay mode on alone."""

    def setUp(self):
        super().setUp()
        self.goals_home = Path(tempfile.mkdtemp(prefix="car-relay-goals-")).resolve()
        self.addCleanup(shutil.rmtree, self.goals_home, True)
        self.set_calls = []
        backend = self.h.backend
        backend.codex_home = self.goals_home
        # The real transport's two reads (codex/goals.py), on the stand-in backend.
        backend.paused_goals = lambda: goals_db.paused_pairs(self.goals_home)
        backend.goal = lambda thread_id: goals_db.goal_pair(self.goals_home, thread_id)
        backend.set_goal_active = self.set_goal_active
        self.answer = True

    def set_goal_active(self, thread_id):
        self.set_calls.append(thread_id)
        if self.answer:
            with sqlite3.connect(self.goals_home / "goals_1.sqlite") as db:
                db.execute("UPDATE thread_goals SET status='active' WHERE thread_id=?", (thread_id,))
        return self.answer

    def status(self, thread_id):
        return goals_db.Goals(self.goals_home).read(thread_id).status

    def test_off_nothing_is_read_or_asked(self):
        goals_database(self.goals_home, [(T1, "g1", "paused")])
        self.h.backend.loaded_map[T1] = "loaded"
        self.h.tick()
        self.assertEqual(self.set_calls, [])
        self.assertEqual(self.status(T1), "paused")

    def test_on_a_paused_goal_the_app_holds_is_set_active_once_a_minute_at_most(self):
        goals_database(self.goals_home, [(T1, "g1", "paused"), (T2, "g2", "paused"), (T3, "g3", "usage_limited")])
        self.h.backend.loaded_map.update({T1: "loaded", T2: "notLoaded", T3: "loaded"})
        self.h.engine.apply_policy(relay())
        self.h.tick()
        self.assertEqual(self.set_calls, [T1])
        self.assertEqual(self.status(T1), "active")
        self.assertEqual(self.status(T2), "paused")                  # not held by the app: left alone
        self.assertEqual(self.status(T3), "usage_limited")           # paused only
        self.assertIn((T1, "relay_goal_resumed", None), self.h.logs)
        # Paused again (by a person): not asked again within the spacing, then asked.
        goals_database(self.goals_home, [(T1, "g1", "paused")])
        self.h.tick(advance=30)
        self.assertEqual(self.set_calls, [T1])
        self.h.tick(advance=relaygoals.GOAL_SPACING)
        self.assertEqual(self.set_calls, [T1, T1])

    def test_a_set_codex_did_not_bear_out_is_said_unconfirmed(self):
        goals_database(self.goals_home, [(T1, "g1", "paused")])
        self.h.backend.loaded_map[T1] = "loaded"
        self.h.engine.apply_policy(relay())
        self.answer = False
        self.h.tick()
        self.assertEqual(self.set_calls, [T1])
        self.assertIn((T1, "relay_goal_unconfirmed", None), self.h.logs)

    def test_paused_recovery_observe_only_or_a_conversation_switched_off_asks_nothing(self):
        goals_database(self.goals_home, [(T1, "g1", "paused")])
        self.h.backend.loaded_map[T1] = "loaded"
        self.h.engine.apply_policy(relay(observe_only=True))
        self.h.tick()
        self.h.engine.apply_policy(relay())
        self.h.store.set_thread_enabled(T1, False)
        self.h.tick(advance=120)
        self.h.store.set_thread_enabled(T1, True)
        self.h.store.set_enabled(False, self.h.now)
        self.h.tick(advance=120)
        self.assertEqual(self.set_calls, [])

    def test_no_goals_database_is_nothing_to_do(self):
        self.h.backend.loaded_map[T1] = "loaded"
        self.h.engine.apply_policy(relay())
        self.h.tick()
        self.assertEqual(self.set_calls, [])

    def test_thread_goal_set_is_relay_modes_alone_and_never_the_generic_calls(self):
        self.assertEqual(appserver.RELAY_METHODS, ("thread/goal/set",))
        self.assertNotIn("thread/goal/set", appserver.PROTOCOL_METHODS)


class BackendGoalTests(unittest.TestCase):
    """The real transport's set_goal_active, over the stand-in helper."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp(prefix="car-relay-set-")).resolve()
        self.addCleanup(shutil.rmtree, self.home, True)
        self.backend = transport.Backend(self.home, self.home / "codex.exe")
        for stub in (patch.object(self.backend, "_compatible", return_value=None),
                     patch.object(self.backend, "_argv", return_value=["codex"]),
                     patch.dict(appserver.RESULTS, clear=True)):
            stub.start()
            self.addCleanup(stub.stop)

    def test_the_generic_call_still_refuses_it(self):
        with self.assertRaises(transport.AdapterError):
            appserver.Protocol(self.backend).call("thread/goal/set", {"threadId": T1, "status": "active"})

    def test_an_answer_is_true_and_an_error_false(self):
        from test_usage_probe_broken import Helper
        with patch.object(appserver.S, "Popen", lambda *a, **k: Helper(self.home, None, {})):
            self.assertTrue(self.backend.set_goal_active(T1))
        with patch.object(appserver.S, "Popen", lambda *a, **k: Answering(self.home, BACKEND)):
            self.assertFalse(self.backend.set_goal_active(T1))
        self.assertFalse(self.backend.set_goal_active("not a thread"))


if __name__ == "__main__":
    unittest.main()
