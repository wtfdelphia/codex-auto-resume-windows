"""Relay mode's goals: a paused goal in a conversation the running Codex app does not hold, set active again - and the
standard continuation held back while that goal carries the conversation on.

Only with relay mode on (settings `relay_mode`, off by default). Two parts, both after the advanced edition's goal
continuation (advanced engine/goal.py) and its measurement M2: a goal set through another app server is NOT seen by
the desktop app while the app holds (has loaded) the conversation, and is live once the app loads it again.

The look (`relay_goals`, once a tick where recovery is on, observe only is off and no quiet hours hold). It reads which
conversations have a goal whose status is paused - every one, one a person paused included: turning relay mode on is
the person's choice of exactly that - from Codex's goals database (the backend's paused_goals, codex/goals.py: which
goal and when it last changed, never the goal's words). It acts only where the Codex app is running and core's own
loaded look says the app does not hold the conversation - "notLoaded" under the running app, the advanced edition's
APP_FREE (engine/routes.py) - and the conversation is switched on for recovery. "loaded", "elsewhere" (another Codex
session), "unknown", no app and a look that fails are all left alone. Right before the set the look is asked again,
fresh, and the set is skipped unless the app still does not hold the conversation; then Codex's app server is asked
to set that existing goal active (thread/goal/set, codex/transport.set_goal_active) and the goal is read back (the
backend's goal). Only the same goal read back active, with the app still not holding the conversation at a third
look, is relay_goal_resumed; anything else - the app took the conversation in between included, where M2 says the
set may not be seen - is relay_goal_unconfirmed, and nothing is tried to undo it. A conversation is asked at most
once every GOAL_SPACING seconds, at most GOALS_PER_LOOK conversations a look, and at most ATTEMPTS_PER_PAUSE times for
one and the same pause (the goal and the updated_at_ms the database gives it); a new pause - another marker - is
tried afresh.

The hold (`_relay_goal_holds`, from core's dispatch at thread_available, before any claim). Once the app holds the
conversation again and a standard continuation is due, while the goal this look itself set active (resumed, as above)
still reads active - Codex's own goal runtime is carrying the conversation on - the continuation is held back: no send,
no claim, the record keeping its state and reason and looked at again after state_poll_seconds, its gate recorded as
held. For at most HOLD_SECONDS (the advanced edition's own) from the first time it was found so, so the two never
both run; after that window, or as soon as the goal no longer reads active, core goes on exactly as it would.
"""
from __future__ import annotations

from .. import ladder, machine

# How often one conversation's goal may be set active, at the most; and how many conversations one look asks.
GOAL_SPACING = 60
GOALS_PER_LOOK = 4
# How many times one and the same pause (goal and marker) is tried, at the most.
ATTEMPTS_PER_PAUSE = 2
# Conversations remembered for the spacing, the tries and the hold, each forgotten all at once past this many.
GOALS_REMEMBERED = 1024
# How long the standard continuation is held back while a goal this set active is active (advanced engine/goal.py).
HOLD_SECONDS = 600
ACTIVE = "active"
# Core's loaded look's word for a conversation the running app does not hold (engine/routes.py, APP_FREE).
APP_FREE_WORD = "notLoaded"
RESUMED, UNCONFIRMED, HELD = "relay_goal_resumed", "relay_goal_unconfirmed", "relay_goal_held"


def _bounded(found):
    return {} if found is None or len(found) > GOALS_REMEMBERED else found


class RelayGoalsMixin:
    def relay_goals(self):
        """One look, where relay mode is on (module docstring). Never raises; does nothing with relay mode off."""
        if not ladder.relay(self.policy_values):
            return
        try:
            self._relay_goals()
        except Exception:
            pass

    def _relay_app_free(self, thread_id, app) -> bool:
        """Whether, now, the app `app` still runs and does not hold `thread_id` - a fresh look; one that fails, no."""
        try:
            return self.backend.app_identity() == app and self.backend.loaded(thread_id, app) == APP_FREE_WORD
        except Exception:
            return False

    def _relay_goals(self):
        now = self.clock()
        settings = self.store.settings()
        if not settings["enabled"] or self.managed.disable_auto_resume or self.observing(settings):
            return
        if self.quiet_until(now) is not None:
            return
        # The backend's three relay calls (codex/transport.py); a backend without them sets nothing.
        reader = getattr(self.backend, "paused_goals", None)
        goal_of = getattr(self.backend, "goal", None)
        setter = getattr(self.backend, "set_goal_active", None)
        if reader is None or goal_of is None or setter is None:
            return
        asked = self._relay_goal_asked = _bounded(getattr(self, "_relay_goal_asked", None))
        tries = self._relay_goal_tries = _bounded(getattr(self, "_relay_goal_tries", None))
        ours = self._relay_goal_ours = _bounded(getattr(self, "_relay_goal_ours", None))
        try:
            paused = list(reader())                     # [(thread_id, goal_id, updated_at_ms), ...]
        except Exception:
            return                                      # GoalsUnavailable: nothing
        app = self.backend.app_identity() if paused else None
        if not app:
            return                                      # no app running: no conversation is app-free
        done = 0
        for thread_id, goal_id, marker in paused:
            if done >= GOALS_PER_LOOK:
                break
            last = asked.get(thread_id)
            if last is not None and 0 <= now - last < GOAL_SPACING:
                continue
            tried = tries.get(thread_id)
            count = tried[2] if tried is not None and tried[:2] == (goal_id, marker) else 0
            if count >= ATTEMPTS_PER_PAUSE:
                continue
            if not self.store.thread_enabled(thread_id) or self.loaded(thread_id) != APP_FREE_WORD:
                continue
            # M2: the last look before the set, fresh - the app may have just opened the conversation.
            if not self._relay_app_free(thread_id, app):
                continue
            asked[thread_id] = now
            tries[thread_id] = (goal_id, marker, count + 1)
            ours.pop(thread_id, None)
            done += 1
            answered = setter(thread_id) is True
            try:
                after = goal_of(thread_id)              # (goal_id, status), or None
            except Exception:
                after = None
            resumed = (answered and after is not None and tuple(after) == (goal_id, ACTIVE)
                       and self._relay_app_free(thread_id, app))
            if resumed:
                ours[thread_id] = goal_id
                held = getattr(self, "_relay_goal_held", None)
                if held:
                    held.pop(thread_id, None)
            self.log(thread_id, RESUMED if resumed else UNCONFIRMED, None)

    def _relay_goal_holds(self, row, vector) -> bool:
        """P3's place in core, at thread_available once passed: True - the record held, as the module docstring says -
        while a goal relay mode itself set active in `row`'s conversation still reads active, for HOLD_SECONDS at
        most from the first time it was found so. False, and core goes on as it would, everywhere else: always with
        relay mode off, and without a backend call unless this set the conversation's goal."""
        ours = getattr(self, "_relay_goal_ours", None)
        if not ours:
            return False
        held = self._relay_goal_held = _bounded(getattr(self, "_relay_goal_held", None))
        if not ladder.relay(self.policy_values):
            ours.clear()
            held.clear()
            return False
        thread_id = row["thread_id"]
        goal_id = ours.get(thread_id)
        if goal_id is None or vector["consent"][0] != machine.PASS:
            return False
        try:
            after = self.backend.goal(thread_id)
        except Exception:
            after = None
        now = self.clock()
        first = held.get(thread_id)
        over = first is not None and not 0 <= now - first < HOLD_SECONDS
        if after is None or tuple(after) != (goal_id, ACTIVE) or over:
            # The goal is no longer carrying it on, or the window is over: core's continuation, from now on.
            ours.pop(thread_id, None)
            held.pop(thread_id, None)
            return False
        if first is None:
            held[thread_id] = now
            self.log(thread_id, HELD, None)
        vector["thread_available"] = machine.gate(machine.WAIT, machine.HELD)
        self._wait(row, row["state"], row.get("last_error"), self.options["state_poll_seconds"], vector)
        return True
