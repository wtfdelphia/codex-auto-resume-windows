"""The intended differences' own rails (seat audit0, intended.py): the shape of intended.json, and the four verdicts.

* IntendedShape  - every entry has its keys; no id twice; its source text is the maintainer's word (found in AUDIT-v0628.md
                   under "Intended differences the maintainer accepted", or a DECISIONS.md heading); its family is a diff
                   module of this folder (or a test_* module of tests/ that compares with the reference itself) and
                   its test a method of that module; every case states both sides' results,
                   and they differ.
* IntendedVerdicts - EQUAL, INTENDED, DIFFER (no entry, a drift, a moved reference) and STALE, on entries made here.
* Nu13Parts      - nu13's parts beyond NU13's own (seat gate1fix): a whole Korean catalog of this checkout is the tag's
                   once NU13's words, the moved words, the installer's words and the Checked sentence are taken out, each
                   counted under its own label; the popup's counts are explained only by exactly the words added.

The plans folder (AUDIT-v0628.md, DECISIONS.md) is outside the repository: CODEX_AR_PLANS, else
<worktree>/../plans/v0627-rust. On CI, where it is not checked out, the source check is skipped and says so; anywhere
else a missing folder fails. Run by run.py; never by the lanes' discovery.
"""
from __future__ import annotations

import ast
import importlib
import json
import os
from pathlib import Path
import unittest

from rustdiff import intended, nopy
from rustdiff.diffs import RECORD

ROOT = Path(__file__).resolve().parents[2]
ACCEPTED = "## Intended differences the maintainer accepted"


def plans() -> Path:
    named = os.environ.get("CODEX_AR_PLANS")
    return Path(named) if named else ROOT.parent / "plans" / "v0627-rust"


def defines(path: Path, owner: str, method: str) -> bool:
    """Whether the module at `path` has a class `owner` with a method `method` (read with ast, not imported)."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.ClassDef) and node.name == owner:
            return any(isinstance(each, ast.FunctionDef) and each.name == method for each in node.body)
    return False


def problems(entries, folder: Path | None) -> list[str]:
    """What is wrong with `entries` (intended.json's list); `folder` None skips the source texts' check."""
    found = []
    if not isinstance(entries, list):
        return ["intended.json is not a list"]
    texts = {}
    if folder is not None:
        for name in intended.SOURCES:
            texts[name] = (folder / name).read_text(encoding="utf-8")
    seen = set()
    for index, entry in enumerate(entries):
        where = "entry %d" % index
        if not isinstance(entry, dict) or set(entry) != intended.KEYS:
            found.append("%s: keys are not %s" % (where, sorted(intended.KEYS)))
            continue
        where = "entry %r" % entry["id"]
        if not isinstance(entry["id"], str) or not entry["id"]:
            found.append("%s: no id" % where)
        elif entry["id"] in seen:
            found.append("%s: the id is there twice" % where)
        seen.add(entry["id"])
        source = entry["source"]
        if (not isinstance(source, dict) or set(source) != {"file", "text"} or source.get("file") not in intended.SOURCES
                or not isinstance(source.get("text"), str) or not source["text"].strip()):
            found.append("%s: no source (file one of %s and the maintainer's words)" % (where, ", ".join(intended.SOURCES)))
        elif folder is not None:
            text = texts[source["file"]]
            if source["file"] == "AUDIT-v0628.md":
                accepted = text.split(ACCEPTED, 1)
                if len(accepted) != 2 or source["text"] not in accepted[1]:
                    found.append("%s: its text is not under AUDIT-v0628.md's %r" % (where, ACCEPTED[3:]))
            elif source["text"] not in {line.lstrip("#").strip() for line in text.splitlines() if line.startswith("#")}:
                found.append("%s: its text is not a DECISIONS.md heading" % where)
        if not isinstance(entry["summary"], str) or not entry["summary"].strip():
            found.append("%s: no summary" % where)
        family, test = entry["family"], entry["test"]
        parts = test.split(".") if isinstance(test, str) else []
        if isinstance(family, str) and family.startswith("test_") and (ROOT / "tests" / (family + ".py")).is_file():
            # A test module of tests/ that compares with the reference itself (test_rust_updown): read, not imported -
            # importing it builds nothing, but its module brings in the proofs' whole scratch machinery.
            if len(parts) != 2 or not defines((ROOT / "tests" / (family + ".py")), *parts):
                found.append("%s: %s has no test %r" % (where, family, test))
        elif not isinstance(family, str) or not (intended.HERE / (family + ".py")).is_file():
            found.append("%s: no diff family %r" % (where, family))
        else:
            module = importlib.import_module("rustdiff." + family)
            owner = getattr(module, parts[0], None) if len(parts) == 2 else None
            if owner is None or not callable(getattr(owner, parts[1], None)):
                found.append("%s: %s has no test %r" % (where, family, test))
        cases = entry["cases"]
        if not isinstance(cases, dict) or not cases:
            found.append("%s: no case" % where)
            continue
        for case, sides in cases.items():
            if not isinstance(sides, dict) or set(sides) != {"reference", "rust"}:
                found.append("%s: case %r does not state the reference's and Rust's result" % (where, case))
            elif intended._json(sides["reference"]) == intended._json(sides["rust"]):
                found.append("%s: case %r allows no difference" % (where, case))
    return found


class IntendedShape(unittest.TestCase):
    def test_the_file(self):
        folder = plans()
        if not folder.is_dir():
            if os.environ.get("GITHUB_ACTIONS"):
                self.skipTest("the plans folder is not checked out on CI: the source texts are checked on the PC")
            self.fail("no plans folder at %s (CODEX_AR_PLANS names another)" % folder)
        entries = intended.load()
        self.assertEqual(problems(entries, folder), [])
        RECORD.append("intended differences: %d entries, each resting on the maintainer's word" % len(entries))


ENTRY = {"id": "X1", "source": {"file": "DECISIONS.md", "text": "x"}, "family": "diffs_intended",
         "test": "IntendedVerdicts.test_verdicts", "cases": {"one": {"reference": 2, "rust": 1}}, "summary": "s"}


class NopyEntry(unittest.TestCase):
    """The entry nopy-not-installed-hint (maintainer, 2026-12-06): 22 sentences, the tag's and the same without its Python
    clause, and the one rewrite of the reference's answers that reads one as the other (tests/rustdiff/nopy.py)."""

    def test_the_entry_is_the_22_hints_and_nothing_wider(self):
        found = nopy.sentences()
        self.assertEqual(len(found), 22)
        for locale, (old, new) in found.items():
            with self.subTest(locale):
                self.assertIn("python", old.lower())
                self.assertNotIn("python", new.lower())
                self.assertTrue(old.strip() and new.strip() and old != new)
        entry = next(each for each in intended.load() if each["id"] == nopy.ENTRY)
        self.assertEqual(sorted(entry["cases"]), sorted(nopy.case_name(locale) for locale in found))
        self.assertEqual((entry["family"], entry["test"]), ("diffs_leaves_words", "CatalogsDiff.test_not_installed_hint"))

    def test_approve_reads_only_the_old_sentences_as_the_new_ones(self):
        found = nopy.sentences()
        counted = nopy.REWRITTEN.copy()                       # this test's own reads are not a run's
        self.addCleanup(lambda: (nopy.REWRITTEN.clear(), nopy.REWRITTEN.update(counted)))
        for locale, (old, new) in found.items():
            with self.subTest(locale):
                self.assertEqual(nopy.approve(("a: %s :b" % old).encode("utf-8"), "test"), ("a: %s :b" % new).encode("utf-8"))
                self.assertEqual(nopy.approve('"x": "%s",' % json.dumps(old)[1:-1], "test"), '"x": "%s",' % json.dumps(new)[1:-1])
                self.assertEqual(nopy.approve(new, "test"), new)            # the new sentence is left as it is
        # Nothing else of an answer is touched: another sentence, the same words with one changed, another key.
        for text in ("Nothing else is needed first: no Python, no administrator rights and no manual download",  # no full stop
                     "Nothing else is needed first: no Python, no administrators and no manual download.",
                     "Python 3.13 or newer is required to run the auto-resume watcher.", ""):
            self.assertEqual(nopy.approve(text, "test"), text)


class IntendedVerdicts(unittest.TestCase):
    def test_verdicts(self):
        verdict = intended.verdict
        self.assertEqual(verdict(None, "one", 1, 1)[0], "EQUAL")
        self.assertEqual(verdict(None, "one", 2, 1)[0], "DIFFER")              # an entry removed
        self.assertEqual(verdict(ENTRY, "one", 2, 1), ("INTENDED", "X1"))
        self.assertEqual(verdict(ENTRY, "one", 2, 3)[0], "DIFFER")             # Rust drifted from the allowed result
        self.assertEqual(verdict(ENTRY, "one", 4, 1)[0], "DIFFER")             # the reference moved
        self.assertEqual(verdict(ENTRY, "one", 1, 1)[0], "STALE")              # no longer differs
        self.assertEqual(verdict(ENTRY, "one", (2,), [2])[0], "STALE")         # compared as JSON
        changed = dict(ENTRY, cases={"one": {"reference": 2, "rust": 0}})
        self.assertEqual(verdict(changed, "one", 2, 1)[0], "DIFFER")           # an entry's allowed result changed

    def test_shape_problems(self):
        self.assertEqual(problems([ENTRY], None), [])
        self.assertTrue(problems([dict(ENTRY, source={"file": "DECISIONS.md", "text": ""})], None))  # no source
        self.assertTrue(problems([{k: v for k, v in ENTRY.items() if k != "source"}], None))
        self.assertTrue(problems([ENTRY, ENTRY], None))                                               # id twice
        self.assertTrue(problems([dict(ENTRY, family="diffs_nothing")], None))
        self.assertTrue(problems([dict(ENTRY, test="IntendedVerdicts.test_gone")], None))
        # A test module of tests/ (seat pyword: test_rust_updown's listing), read for its class and method.
        updown = dict(ENTRY, family="test_rust_updown",
                      test="UpAndDown.test_the_advanced_edition_goes_up_repairs_and_comes_back_keeping_everything")
        self.assertEqual(problems([updown], None), [])
        self.assertTrue(problems([dict(updown, test="UpAndDown.test_gone")], None))
        self.assertTrue(problems([dict(updown, family="test_nothing_here")], None))
        self.assertTrue(problems([dict(ENTRY, cases={"one": {"reference": 1, "rust": 1}})], None))

    def test_stale_when_the_case_is_gone(self):
        reached = dict(intended.REACHED)
        try:
            intended.REACHED.pop("X1", None)
            self.assertEqual(len(intended.stale({"diffs_intended.IntendedVerdicts.test_verdicts"}, [ENTRY])), 1)
            self.assertEqual(intended.stale(set(), [ENTRY]), [])
            intended.REACHED["X1"] = {"one"}
            self.assertEqual(intended.stale({"diffs_intended.IntendedVerdicts.test_verdicts"}, [ENTRY]), [])
        finally:
            intended.REACHED.clear()
            intended.REACHED.update(reached)


class Nu13Parts(unittest.TestCase):
    def test_a_korean_catalog_is_the_tags_once_every_part_is_taken_out(self):
        from rustdiff import nu13
        korean = [(ours, old) for ours, old in nu13.pairs() if ours.get(nu13.MAKER) != old.get(nu13.MAKER)]
        self.assertEqual(len(korean), 1, "makerword changed the Checked sentence in Korean only")
        ours, old = korean[0]
        made = nu13.explain(json.dumps(old, ensure_ascii=False), json.dumps(ours, ensure_ascii=False))
        self.assertEqual(made, {"local": [], "catalog_entries": len(nu13.ADDED), "compatible_sentence": 1,
                                "moved_words": len(nu13.MOVED), "setup_words": len(nu13.SETUP), "maker_sentence": 1,
                                "history_words": len(nu13.HISTORY), "logs76_words": len(nu13.LOGS76),
                                "relay_words": len(nu13.RELAY_WORDS), "relay_fields": 0})

    def test_counts_are_explained_only_by_exactly_the_words_added(self):
        from rustdiff import nu13
        kinds = nu13.added_per_catalog()
        self.assertEqual(kinds, {"catalog_entries": len(nu13.ADDED), "moved_words": len(nu13.MOVED),
                                 "setup_words": len(nu13.SETUP), "history_words": len(nu13.HISTORY),
                                 "logs76_words": len(nu13.LOGS76), "relay_words": len(nu13.RELAY_WORDS)})
        per = sum(kinds.values())
        judged = []

        class Judge:
            def id(self):
                return "rustdiff.diffs_intended.Nu13Parts.test_counts_are_explained_only_by_exactly_the_words_added"

            def fail(self, message):
                judged.append(message)

        self.assertFalse(nu13.settle_counts(Judge(), "x", [(1350, 1350 + per + 1)]))
        self.assertFalse(nu13.settle_counts(Judge(), "x", []))
        self.assertEqual(judged, [], "nothing judged where the counts are not explained")
