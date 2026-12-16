"""Relay mode's goals: a paused goal in a conversation the Codex app holds, set active again.

Only with relay mode on (settings `relay_mode`, off by default), and only from a tick where recovery is on, observe only
is off and no quiet hours hold. Each look reads which conversations have a goal whose status is paused - every one,
one a person paused included: turning relay mode on is the person's choice of exactly that - from Codex's goals
database (the backend's paused_goals, codex/goals.py: never the goal's words), and for each whose conversation the app holds - core's own loaded
look, the Restart Manager on its writer lock (B12), "loaded" and nothing else - and which is switched on for recovery,
asks Codex's app server to set that existing goal active (thread/goal/set, codex/transport.set_goal_active), then reads
the goal back (the backend's goal). A conversation is asked at most once every GOAL_SPACING seconds whatever came of it, and at most
GOALS_PER_LOOK conversations a look, so nothing is asked over and over.

What this does not know (the advanced edition's measurement M2): a goal set from another app server may not be seen by
the app while it holds the conversation, until it loads it again. Nothing here sends a continuation; core's own
recovery of the conversation goes on exactly as it would.
"""
from __future__ import annotations

from .. import ladder

# How often one conversation's goal may be set active, at the most; and how many conversations one look asks.
GOAL_SPACING = 60
GOALS_PER_LOOK = 4
# Conversations remembered for the spacing, forgotten all at once past this many.
GOALS_REMEMBERED = 1024
ACTIVE = "active"


class RelayGoalsMixin:
    def relay_goals(self):
        """One look, where relay mode is on (module docstring). Never raises; does nothing with relay mode off."""
        if not ladder.relay(self.policy_values):
            return
        try:
            self._relay_goals()
        except Exception:
            pass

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
        asked = getattr(self, "_relay_goal_asked", None)
        if asked is None or len(asked) > GOALS_REMEMBERED:
            asked = self._relay_goal_asked = {}
        try:
            paused = list(reader())                     # [(thread_id, goal_id), ...]; GoalsUnavailable: nothing
        except Exception:
            return
        if not paused or not self.backend.app_identity():
            return
        done = 0
        for thread_id, goal_id in paused:
            if done >= GOALS_PER_LOOK:
                break
            last = asked.get(thread_id)
            if last is not None and 0 <= now - last < GOAL_SPACING:
                continue
            if not self.store.thread_enabled(thread_id) or self.loaded(thread_id) != "loaded":
                continue
            asked[thread_id] = now
            done += 1
            answered = setter(thread_id) is True
            try:
                after = goal_of(thread_id)              # (goal_id, status), or None
            except Exception:
                after = None
            resumed = answered and after is not None and tuple(after) == (goal_id, ACTIVE)
            self.log(thread_id, "relay_goal_resumed" if resumed else "relay_goal_unconfirmed", None)
