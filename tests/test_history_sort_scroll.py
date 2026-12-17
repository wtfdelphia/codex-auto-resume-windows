r"""After a sort History shows its selected row, or with none selected its top (the v0.6.27 final's live check, 2026-12-15).

On the installed v0.6.27-beta.8 a second click on a History heading (the order reversed) left the list scrolled about eight
rows down with the selected row out of view: the fill keeps the row that was at the top (FillList's TopItem), and a reversed
order moves that row to the far end. Every sort - the first click on a heading and each one after it alike - now shows the
selected row wherever the sort put it, and with none selected starts the list at its top (SortHistory, ShowSortedHistory).

One probe, never on the screen (test_history_timeline's prelude: the window shown far off it in a frame that is never
activated), with sixty recoveries in History, more than its card shows at once.
"""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import time
import unittest

import guiscan
from test_history_timeline import PRELUDE, compile_window, row, run_probe, snapshot

from codex_auto_resume import l10n, settings

ROOT = Path(__file__).resolve().parents[1]
ROWS = 60

PROBE = PRELUDE + r"""
$list = Field 'historyList'
function Index($id) {
    foreach ($item in $list.Items) { if ([string]$item.Tag['interruption_id'] -eq $id) { return [int]$item.Index } }
    return -1
}
function InView($index) {
    $r = $list.GetItemRect($index)
    return ($r.Top -ge 0 -and $r.Bottom -le $list.ClientSize.Height)
}
function Pick($index) {
    Unpick
    if ($list.Items.Count -le $index) { throw ('History holds ' + $list.Items.Count + ' rows') }
    $list.Items.get_Item([int]$index).Selected = $true
    Pump 3
}
function Unpick() {
    foreach ($item in $list.Items) { if ($item.Selected) { $item.Selected = $false } }
    Pump 3
}
function Seen($id) {
    $at = Index $id
    return @{ at = $at; inview = [bool](InView $at); top = [int]$list.TopItem.Index; selected = [int]$list.SelectedIndices.Count }
}
$out.count = [int]$list.Items.Count
$out.rows_in_view = [int]([Math]::Floor($list.ClientSize.Height / $list.GetItemRect(0).Height))
# A row twenty down selected, the list at its top: Detected reversed (the second click on the sorted heading).
$list.EnsureVisible(0); Pump 3
Pick 20
$chosen = [string]$list.Items.get_Item(20).Tag['interruption_id']
$null = Call 'SortHistory' @(3); Pump 5
$out.reversed = Seen $chosen
$null = Call 'SortHistory' @(3); Pump 5
$out.back = Seen $chosen
# The first click on another heading.
$list.EnsureVisible(0); Pump 3
$null = Call 'SortHistory' @(0); Pump 5
$out.first_click = Seen $chosen
# None selected, scrolled down: each sort starts at the top.
Unpick
$list.EnsureVisible($list.Items.Count - 1); Pump 3
$null = Call 'SortHistory' @(0); Pump 5
$out.none_reversed = @{ top = [int]$list.TopItem.Index; selected = [int]$list.SelectedIndices.Count }
$list.EnsureVisible($list.Items.Count - 1); Pump 3
$null = Call 'SortHistory' @(3); Pump 5
$out.none_first_click = @{ top = [int]$list.TopItem.Index; selected = [int]$list.SelectedIndices.Count }
$frame.Close()
$frame.Dispose()
$out | ConvertTo-Json -Depth 6 -Compress
"""


def rows(now: float) -> list:
    found = []
    for i in range(ROWS):
        one = row("0", 100 + i, "conversation %02d" % i, "recovered", "usage_limit", now - 600 * (i + 1), now - 600 * i - 300)
        one["interruption_id"] = "%064x" % (i + 1)
        found.append(one)
    return found


class SortScrollTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        work = Path(cls.folder.name)
        now = time.time()
        (work / "snapshot.json").write_text(json.dumps(snapshot(now, rows(now)), ensure_ascii=False), encoding="utf-8")
        (work / "schema.json").write_text(json.dumps(settings.describe(), ensure_ascii=False), encoding="utf-8")
        (work / "settings.json").write_text(json.dumps(settings.defaults(), ensure_ascii=False), encoding="utf-8")
        reply = {"ok": True, "language": "en", "strings": l10n.catalog("en"), "endonyms": dict(l10n.ENDONYMS),
                 "preference": "en", "system_language": "en"}
        (work / "strings.json").write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
        exe = work / "CodexAutoResumeSettings.exe"
        compile_window(exe, advanced=False)
        script = work / "probe.ps1"
        script.write_text(PROBE, encoding="utf-8")
        cls.result = run_probe(script, {"CAR_EXE": str(exe), "CAR_WORK": str(work)}, 600)
        out = cls.result.stdout.strip()
        cls.answer = json.loads(out.splitlines()[-1]) if cls.result.returncode == 0 and out else {}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        if not self.answer:
            self.fail("the probe did not run: " + (self.result.stderr or self.result.stdout)[-3000:])

    def test_the_list_holds_more_rows_than_it_shows(self):
        self.assertEqual(self.answer["count"], ROWS)
        self.assertLess(self.answer["rows_in_view"], 30, "the case needs a list that scrolls")

    def test_a_reversed_order_shows_the_selected_row(self):
        reversed_ = self.answer["reversed"]
        self.assertEqual(reversed_["at"], ROWS - 1 - 20, "the order really reversed")
        self.assertTrue(reversed_["inview"], reversed_)
        self.assertEqual(reversed_["selected"], 1, "the selection kept")
        self.assertTrue(self.answer["back"]["inview"], self.answer["back"])
        self.assertEqual(self.answer["back"]["at"], 20)

    def test_the_first_click_on_a_heading_shows_the_selected_row_too(self):
        self.assertTrue(self.answer["first_click"]["inview"], self.answer["first_click"])

    def test_with_none_selected_a_sort_starts_at_the_top(self):
        self.assertEqual(self.answer["none_reversed"], {"top": 0, "selected": 0})
        self.assertEqual(self.answer["none_first_click"], {"top": 0, "selected": 0})


class SourceTests(unittest.TestCase):
    def test_every_sort_ends_by_showing_the_list_as_it_now_is(self):
        body = guiscan.member_body("SettingsForm", "SortHistory")
        self.assertLess(body.index("HistoryFiltersChanged();"), body.index("ShowSortedHistory();"))
        shown = guiscan.member_body("SettingsForm", "ShowSortedHistory")
        self.assertIn("historyList.EnsureVisible(historyList.SelectedIndices.Count > 0 ? historyList.SelectedIndices[0] : 0);",
                      shown)


if __name__ == "__main__":
    unittest.main()
