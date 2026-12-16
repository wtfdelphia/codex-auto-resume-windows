"""What this product needs of Codex's own databases, written down.

The watcher reads Codex's state, history and queue read-only, and it refuses a database whose
schema has moved rather than guessing (`LocalSource.resolve`). Which columns it needs is
therefore a promise in two directions: to Codex, that we read only these; and to the test
suite, whose synthetic Codex home (`tests/codexsim.py`) must build exactly them, or the tests
pass against a Codex that does not exist.

v0.6.10-alpha splits `codex.py` into `source/` and renames the package to `codex/` later, when
`win/` is carved out of `windows.py` and every path moves at once. Both are pinned here first:
the required columns as a table, and the rule that every SQL statement in the package lives in
one module, so "what we ask of Codex" stays something a reader can find in one file.
"""
from __future__ import annotations

from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import unittest

_HERE = str(Path(__file__).resolve().parent)
for entry in (str(Path(_HERE).parent / "src"), _HERE):
    if entry not in sys.path:
        sys.path.insert(0, entry)

import codexsim  # noqa: E402
import srcscan  # noqa: E402
from codex_auto_resume import codex  # noqa: E402

# Every column the product reads, per database, as `LocalSource.DB_KINDS` requires them. A
# column added here is a new thing asked of Codex; a column taken away is one we stop needing.
REQUIRED = {
    "state": {
        "threads": {"archived", "history_mode", "id", "rollout_path", "source", "thread_source"},
    },
    "history": {
        "thread_turns": {"completed_at", "error_json", "first_user_item_id", "rollout_end_byte_offset",
                         "rollout_ordinal", "started_at", "status", "thread_id", "turn_id"},
        "thread_items": {"item_id", "item_json", "item_type", "thread_id", "turn_id"},
    },
    "queue": {
        "queued_items": {"id", "payload_json", "thread_id"},
    },
}

# A statement, not a word: `SELECT name FROM ...` and not the string "select" in a sentence.
SQL = re.compile(r"\b(SELECT|INSERT INTO|UPDATE|DELETE FROM|CREATE TABLE|PRAGMA)\b")


class RequiredColumnTests(unittest.TestCase):
    def test_the_product_asks_for_exactly_these_columns(self):
        found = {kind: {table: set(columns) for table, columns in tables.items()}
                 for kind, (_pattern, tables) in codex.DB_KINDS.items()}
        self.assertEqual(found, REQUIRED,
                         "what the watcher needs of Codex moved; say so here in the same commit")

    def test_the_synthetic_codex_home_builds_every_column_the_product_needs(self):
        """Otherwise the suite passes against a Codex nobody has."""
        with tempfile.TemporaryDirectory() as folder:
            home = codexsim.CodexHome(Path(folder))
            for kind, tables in REQUIRED.items():
                # `resolve` answers with the file's name, not its path: the reader joins it to
                # the Codex home itself, and so does this.
                name = codex.LocalSource(home.root).resolve(kind)
                connection = sqlite3.connect(home.root / name)
                try:
                    for table, columns in tables.items():
                        found = {row[1] for row in connection.execute("PRAGMA table_info(%s)" % table)}
                        with self.subTest(kind=kind, table=table):
                            self.assertLessEqual(columns, found,
                                                 "codexsim builds %s without %s"
                                                 % (table, sorted(columns - found)))
                finally:
                    connection.close()

    def test_a_database_missing_a_required_column_is_refused(self):
        """The reason the table above is a promise and not a preference."""
        with tempfile.TemporaryDirectory() as folder:
            home = codexsim.CodexHome(Path(folder))
            path = home.root / codex.LocalSource(home.root).resolve("queue")
            connection = sqlite3.connect(path)
            try:
                connection.execute("ALTER TABLE queued_items RENAME COLUMN payload_json TO payload")
                connection.commit()
            finally:
                connection.close()
            with self.assertRaises(codex.SourceError):
                codex.LocalSource(home.root).resolve("queue")


class OneHomeForTheSqlTests(unittest.TestCase):
    """Every statement this product sends to Codex sits in one module.

    It is the only way a reader can answer "what does this thing read of mine?" by opening one
    file, and the split had to keep it: the statements moved together, into `source/history.py`.
    """

    def modules_with_sql(self) -> dict:
        found = {}
        for path in srcscan.package_files():
            name = srcscan.relative(path)
            count = len([line for line in srcscan.read(path).splitlines()
                         if SQL.search(line) and "PRAGMA" not in line])
            if count:
                found[name] = count
        return found

    # The modules that may hold a statement, and why. The store owns the state's own SQL; the
    # reader below owns everything asked of Codex; and the registry's probe asks Codex's schema
    # one question of its own - it belongs with the reader, and goes there when `compat/` is
    # built (step 11 of the plan), not before.
    ALLOWED = {"codex_auto_resume/codex/history.py": "everything asked of Codex",
               # compatio.py's probes are compat/probes.py since v0.6.10-alpha.
               "codex_auto_resume/compat/probes.py": "the registry's probe of Codex's own schema",
               # v0.6.19: this PC's own compatibility report reads the product's own state read-only, as
               # codex-compat-reporter reads it - never through the Store, which makes its folder and opens it writable.
               "codex_auto_resume/ownreport/reading.py": "the compatibility report's read-only look at the state",
               # fork relay mode: which conversations have a paused goal, read-only (codex/goals.py).
               "codex_auto_resume/codex/goals.py": "relay mode's read-only look at Codex's goals database"}

    def test_only_the_modules_that_own_a_database_hold_sql(self):
        found = self.modules_with_sql()
        stray = {name: count for name, count in found.items()
                 if name not in self.ALLOWED and not name.startswith("codex_auto_resume/store/")}
        self.assertEqual(stray, {}, "a statement moved out of the module that owns it")

    def test_every_module_allowed_a_statement_still_makes_one(self):
        """An exception nobody needs is an exception that should go."""
        found = self.modules_with_sql()
        idle = [name for name in self.ALLOWED
                if name not in found and Path("src", name).exists()]
        self.assertEqual(idle, [], "these are allowed SQL and have none; take them off the list")

    def test_what_codex_is_asked_lives_in_one_module(self):
        found = self.modules_with_sql()
        reading_codex = {name: count for name, count in found.items()
                         if "source" in name or name.endswith("codex/history.py")}
        self.assertEqual(len(reading_codex), 1,
                         "the statements sent to Codex are split across %s" % sorted(reading_codex))


class AdmissionReadTests(unittest.TestCase):
    """v0.6.14: what is read of Codex only while the edition's plug wants P17 - and, wanting
    nothing, the read it always was (engine/detect.py asks with both off)."""

    THREAD = "0a1b2c3d-0001-7000-8000-000000000001"
    OTHER = "0a1b2c3d-0001-7000-8000-000000000002"
    TURN = "0a1b2c3d-0002-7000-8000-000000000002"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = codexsim.CodexHome(Path(temporary.name) / "codex-home")
        self.source = codex.LocalSource(self.home.root)
        error = '{"codexErrorInfo": "brandNewVariant", "message": "secret words"}'
        self.home.add_turn(self.THREAD, self.TURN, "failed", completed=codexsim.BASE, error_json=error,
                           progress=False)
        self.home.fail_transient(self.OTHER, completed=codexsim.BASE)

    def test_with_neither_it_is_the_read_it_was(self):
        found = self.source.latest_failures(codexsim.BASE - 3600)
        self.assertEqual([entry["thread_id"] for entry in found], [self.OTHER])
        self.assertFalse({"admissible", "shape"} & set(found[0]))

    def test_a_failure_the_plug_may_take_up_is_marked_and_its_shape_says_no_word(self):
        found = {entry["thread_id"]: entry for entry in
                 self.source.latest_failures(codexsim.BASE - 3600, admissible=True, shapes=True)}
        self.assertEqual(set(found), {self.THREAD, self.OTHER})
        taken = found[self.THREAD]
        self.assertEqual((taken["category"], taken["admissible"]), ("unknown", True))
        self.assertEqual(taken["shape"], {"code": "brandNewVariant", "status": None, "form": "tagged",
                                          "has_message": True})
        self.assertNotIn("secret", repr(taken))
        self.assertNotIn("admissible", found[self.OTHER])
        self.assertEqual(found[self.OTHER]["shape"]["code"], "serverOverloaded")

    def test_a_conversation_that_is_not_a_persons_own_is_never_brought(self):
        with self.home._db("state_5.sqlite") as db:
            db.execute("UPDATE threads SET archived=1 WHERE id=?", (self.THREAD,))
        found = self.source.latest_failures(codexsim.BASE - 3600, admissible=True, shapes=True)
        self.assertEqual([entry["thread_id"] for entry in found], [self.OTHER])

    def test_a_turns_items_are_counted_and_never_read(self):
        self.home.add_item(self.THREAD, self.TURN, "commandExecution", "secret command")
        self.home.add_item(self.THREAD, self.TURN, "reasoning", "secret thought")
        counts = self.source.turn_item_counts(self.THREAD, self.TURN)
        self.assertEqual(counts, {"agentMessage": 0, "commandExecution": 1, "fileChange": 0,
                                  "mcpToolCall": 0, "userMessage": 1, "other": 1})
        self.assertIsNone(self.source.turn_item_counts("not-a-thread", self.TURN))


if __name__ == "__main__":
    unittest.main()
