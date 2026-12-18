"""Seat auditleft: what seat audit0 left of the maintainer's audit answers O4, O1 and O2 (DECISIONS.md "Audit draft answers and
the private release run"), each shown on both sides as an INTENDED case of intended.json.

* O4WordsDiff - the bridge's `strings` in every shipped language: Rust's catalog is v0.6.26's with one key more,
  `power.unavailable.no_power_action` (the Dashboard's line while CAR_NO_POWER_ACTION is set), laid in right after
  `power.unavailable.privilege`; each language's sentence is a case `word <locale> <key>` (reference null) and is the
  sentence the Python's catalog of this tree has; everything else of the answer - every other key, its order, the bytes
  - is the reference's but for NU13's catalog words (nu13.ADDED, the Compatible sentence) and the three other words
  seat catjson moved from car-words' beta.rs into every catalog (nu13.MOVED), the installer's words (nu13.SETUP) and the
  Korean Checked sentence (nu13.MAKER, seat makerword), judged by nu13.settle under `strings <locale> [nu13]`,
  `[catjson]`, `[setup]` and `[makerword]`. Every other bridge stream takes exactly the O4 bytes out
  (intended.without_added_words).

Run by run.py; never by the lanes' discovery.
"""
from __future__ import annotations

import json

from rustdiff import bridgeworld as bw
from rustdiff import core, intended, nu13
from rustdiff.diffs import RECORD
from rustdiff.diffs_bridge import BridgeBase, lines, request

ROOT = core.ROOT
LOCALES = ("en", "ko", "ja", "zh-CN", "zh-TW", "es", "de", "fr", "pt-BR", "ru", "it", "tr", "pl", "uk", "vi", "id", "ar",
           "he", "fa", "cs", "hu", "th")
O4_KEY = "power.unavailable.no_power_action"


def this_trees_catalog(locale: str) -> dict:
    """The Python's catalog of this tree (src/codex_auto_resume/locales), which the Rust words must say the same as."""
    return json.loads((ROOT / "src" / "codex_auto_resume" / "locales" / (locale + ".json")).read_text(encoding="utf-8"))


class O4WordsDiff(BridgeBase):
    def ask(self, locale: str):
        """`strings` asked of both sides in `locale`: (reference bytes, Rust bytes)."""
        out = []
        world = {"environ": {"CODEX_AUTO_RESUME_LANG": locale}}
        for side in ("reference", "rust"):
            target = self.workspace("golden")
            asked_world = bw.world_for(target, **world)
            stream = lines(request("strings", ident=1))
            if side == "reference":
                code, said, stderr = bw.ask_reference(target / "home", asked_world, stdin=stream)
            else:
                code, said = bw.ask_rust(self.harness, target / "home", asked_world, stdin=stream)
                stderr = b""
            self.assertEqual(code, 0, "%s %s: %r" % (side, locale, stderr[-600:]))
            out.append(said)
        return out

    def test_the_strings_answer_in_every_language(self):
        for locale in LOCALES:
            with self.subTest(locale=locale):
                expected, actual = self.ask(locale)
                theirs = json.loads(expected.decode("utf-8"))["reply"]
                mine = json.loads(actual.decode("utf-8"))["reply"]
                self.assertEqual(theirs.get("language"), locale)
                self.assertEqual(mine.get("language"), locale)
                said = mine["strings"].get(O4_KEY)
                found = intended.held(self, "word %s %s" % (locale, O4_KEY), theirs["strings"].get(O4_KEY), said)
                self.assertEqual(found, "INTENDED")
                self.assertEqual(said, this_trees_catalog(locale)[O4_KEY], "the Python's catalog says the same")
                keys = list(mine["strings"])
                self.assertEqual(keys[keys.index(O4_KEY) - 1], "power.unavailable.privilege", "right after it")
                # Every other key, in order, and the bytes, are the reference's - but for NU13's eight keys and its
                # Compatible sentence (b3w) and the words seat catjson moved into the catalogs, which the strings carry
                # as every catalog key: nu13.settle judges those bytes (intended.json NU13-meaning-compatible-auditleft,
                # catjson-moved-words-auditleft-*), and anything else left over fails here.
                beside = (O4_KEY,) + nu13.ADDED + nu13.MOVED + nu13.SETUP + nu13.HISTORY + nu13.LOGS76 + nu13.RELAY_WORDS
                rest = {key: value for key, value in mine["strings"].items() if key not in beside}
                self.assertEqual(list(rest), list(theirs["strings"]))
                # The Compatible sentence (NU13) and, in Korean, the Checked one (makerword) are judged by nu13.settle.
                changed = (nu13.CHANGED, nu13.MAKER)
                self.assertEqual({key: value for key, value in rest.items() if key not in changed},
                                 {key: value for key, value in theirs["strings"].items() if key not in changed})
                self.assertTrue(nu13.settle(self, "strings %s" % locale, expected, intended.without_added_words(actual)),
                                "%s: beside the O4 line only NU13's words and the moved words differ" % locale)
        RECORD.append("auditleft O4: the strings answer in %d languages is v0.6.26's with the turned-off line laid in"
                      % len(LOCALES))

