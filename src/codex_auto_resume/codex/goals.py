"""Relay mode's look at Codex's goals database, read-only: which conversations have a paused goal - never what it says.

Codex keeps each conversation's goal in goals_<N>.sqlite in the Codex home (codex-rs state/goals_migrations:
`thread_goals`, one row a conversation). The advanced edition's goal continuation reads the same table
(advanced codex/goals.py); this is core's own, smaller copy for relay mode (engine/relaygoals.py), which reads four
columns - the conversation, which goal, its status and when it last changed - and never `objective`, the person's own
words. The newest generation by its name, a symbolic link never followed, the columns required, opened read-only with
query_only on and trusted_schema off. Anything that goes wrong is GoalsUnavailable: relay mode then sets nothing.
"""
from __future__ import annotations

from pathlib import Path
import re
import sqlite3
from typing import NamedTuple

from ..domain import ids
from .paths import _safe_path

PATTERN = re.compile(r"goals_(\d+)\.sqlite\Z")
TABLE = "thread_goals"
COLUMNS = frozenset({"thread_id", "goal_id", "status", "updated_at_ms"})
# The statuses Codex stores (a CHECK of exactly these); relay mode acts on PAUSED alone.
STATUSES = frozenset({"active", "paused", "blocked", "usage_limited", "budget_limited", "complete"})
ACTIVE, PAUSED = "active", "paused"
SELECT_ONE = "SELECT goal_id, status, updated_at_ms FROM thread_goals WHERE thread_id=?"
SELECT_PAUSED = "SELECT thread_id, goal_id, updated_at_ms FROM thread_goals WHERE status=? LIMIT ?"
MAX_GOAL_ID = 128
# The most paused goals one look reads.
MAX_PAUSED = 256


class GoalsUnavailable(RuntimeError):
    """The goals database could not be read as this reads it. A static reason only."""


class Goal(NamedTuple):
    thread_id: str
    goal_id: str
    status: str
    updated_at_ms: int


def _shaped(thread_id, goal_id, status, updated) -> bool:
    return (ids.is_uuid(thread_id) and isinstance(goal_id, str) and 0 < len(goal_id) <= MAX_GOAL_ID
            and isinstance(status, str) and status in STATUSES
            and isinstance(updated, int) and not isinstance(updated, bool))


class Goals:
    """The goals database of the Codex home `home`."""

    def __init__(self, home):
        self.home = _safe_path(Path(home))

    def _path(self) -> Path:
        candidates = []
        try:
            for entry in self.home.iterdir():
                match = PATTERN.fullmatch(entry.name)
                if match and entry.is_file() and not entry.is_symlink():
                    candidates.append((int(match.group(1)), entry))
        except OSError:
            raise GoalsUnavailable("the Codex home cannot be listed") from None
        if not candidates:
            raise GoalsUnavailable("no goals database")
        path = _safe_path(max(candidates, key=lambda item: item[0])[1])
        if path.parent != self.home:
            raise GoalsUnavailable("the goals database is outside the Codex home")
        return path

    def _rows(self, query, arguments):
        connection = None
        try:
            connection = sqlite3.connect(self._path().as_uri() + "?mode=ro", uri=True, timeout=3)
            connection.execute("PRAGMA query_only=ON")
            connection.execute("PRAGMA trusted_schema=OFF")
            found = {row[1] for row in connection.execute("PRAGMA table_info(%s)" % TABLE)}
            if not COLUMNS <= found:
                raise GoalsUnavailable("the goals table has moved on")
            return connection.execute(query, arguments).fetchall()
        except (sqlite3.Error, OSError, ValueError):
            raise GoalsUnavailable("the goals database cannot be read") from None
        finally:
            if connection is not None:
                connection.close()

    def read(self, thread_id):
        """The goal of conversation `thread_id`, or None where it has none. GoalsUnavailable for a goal of no shape."""
        rows = self._rows(SELECT_ONE, (thread_id,))
        if not rows:
            return None
        goal_id, status, updated = rows[0]
        if not _shaped(thread_id, goal_id, status, updated):
            raise GoalsUnavailable("a goal of no shape this knows")
        return Goal(thread_id, goal_id, status, updated)

    def paused(self) -> list:
        """Every conversation's goal whose status is paused - at most MAX_PAUSED - skipping a row of no shape."""
        return [Goal(thread, goal, PAUSED, updated)
                for thread, goal, updated in self._rows(SELECT_PAUSED, (PAUSED, MAX_PAUSED))
                if _shaped(thread, goal, PAUSED, updated)]


def paused_marked(home) -> list:
    """The paused goals of the Codex home `home` as (thread_id, goal_id, updated_at_ms) (codex/transport.paused_goals):
    when the goal last changed marks one pause apart from the next, for relay mode's tries (engine/relaygoals.py)."""
    return [(goal.thread_id, goal.goal_id, goal.updated_at_ms) for goal in Goals(home).paused()]


def goal_pair(home, thread_id):
    """Conversation `thread_id`'s goal in the Codex home `home` as (goal_id, status), or None (transport.goal)."""
    goal = Goals(home).read(thread_id)
    return None if goal is None else (goal.goal_id, goal.status)
