r"""History is one timeline, sorted by a heading's click and filtered by the row over it (Discussion #76, v0.6.27-beta.8).

@cervinho asked (Discussion #76, the maintainer 2026-12-14: "0.6.27 beta.8에 같이 넣자") that History show the recoveries
and the scheduled messages in one timeline ordered by time - the advanced edition's completed messages sat under every
recovery whatever their times - that a click on a column's heading sort the list (again to reverse it), and that it be
filtered by conversation, kind, outcome and date. The window (gui/DashboardData.cs HistoryTimeline) now:

* orders every History row - the core's recoveries and the rows the advanced edition joins (AdvancedSchedule.cs, each with
  its two times as a recovery's row carries them: Timed) - newest first by Detected, the page's own order before;
* sorts by the column whose heading is clicked, again the other way, a time newest first and words from A, a row with no
  time last either way, rows that compare equal in the order they came; the choice is kept while the window is open, and
  the sorted heading carries an arrow (DrawHeader, DrawSortArrow);
* filters by conversation, kind, outcome and how long ago (the last 24 hours, 7 or 30 days), each drop-down's choices
  made from every row there is; Clear filters shows every row again, and a list the filters have emptied says so;
* keeps Clear history counting every recovery History has, filtered out or not.

Two probes, never on the screen (the window is shown far off it in a frame that is never activated, as the other GUI probes
show it): the standard window's History with four recoveries, sorted, filtered and read again, and the advanced edition's
with a delivered message joined between two recoveries. Source checks hold the hooks in place.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

import guiscan
import srcscan

from codex_auto_resume import l10n, settings

ROOT = Path(__file__).resolve().parents[1]
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
POWERSHELL = (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
              / "WindowsPowerShell" / "v1.0" / "powershell.exe")
TYPE = "SettingsForm"


def overlay_sources() -> list:
    lines = (ROOT / "advanced" / "gui" / "window.sources").read_text(encoding="utf-8").splitlines()
    return [ROOT / line.strip() for line in lines if line.strip() and not line.startswith(("#", "["))]


def compile_window(exe: Path, advanced: bool) -> None:
    sources = [str(path) for path in guiscan.sources()]
    if advanced:
        sources += [str(path) for path in overlay_sources()]
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/out:" + str(exe),
                    "/reference:System.dll", "/reference:System.Drawing.dll", "/reference:System.Windows.Forms.dll",
                    *sources], check=True, capture_output=True, timeout=300)


def run_probe(script: Path, env: dict, timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(POWERSHELL), "-STA", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=dict(os.environ, **env))


def row(key: str, thread: int, name: str, code: str, category: str, detected: float, outcome) -> dict:
    return {"interruption_id": key * 64, "thread_id": "deadbeef-0000-7000-8000-%012d" % thread, "name": name,
            "state": code, "code": code, "category": category, "overlays": [], "eligible_at": None,
            "detected_at": detected, "outcome_at": outcome, "recovery_attempts": 1, "thread_enabled": True}


def history_rows(now: float) -> list:
    """Four rows as the core lists them, newest detected first: e still waiting (no Finished time), then a, c and b."""
    return [row("e", 3, "omega", "scheduled", "usage_limit", now - 60, None),
            row("a", 1, "mid", "recovered", "usage_limit", now - 3600, now - 3500),
            row("c", 2, "zeta", "recovered", "server_5xx", now - 2 * 86400, now - 2 * 86400 + 50),
            row("b", 4, "alpha", "stopped_by_user", "network_transient", now - 10 * 86400, now - 10 * 86400 + 100)]


def snapshot(now: float, history: list) -> dict:
    return {"ok": True,
            "status": {"version": "0.6.27", "edition": "standard", "enabled": True, "watcher_running": True,
                       "upgrade_pending": False, "startup_enabled": True, "pending": 0,
                       "watcher": {"running": True, "ticking": True, "engine_state": "verified", "last_tick_at": now}},
            "week": {"interruptions_detected": 4, "continuations_submitted": 3, "pending": 0,
                     "outcomes": {"recovered": 2}, "success_rate": 0.5},
            "pending": [], "history": history}


PRELUDE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
[Windows.Forms.Application]::SetUnhandledExceptionMode([Windows.Forms.UnhandledExceptionMode]::ThrowException)
[Windows.Forms.Application]::EnableVisualStyles()
[Windows.Forms.Application]::SetCompatibleTextRenderingDefault($false)
Add-Type -ReferencedAssemblies System.Windows.Forms, System.Drawing -TypeDefinition @'
using System.Windows.Forms;
public class TimelineQuietForm : Form {
    protected override bool ShowWithoutActivation { get { return true; } }
    protected override CreateParams CreateParams { get { CreateParams cp = base.CreateParams; cp.ExStyle |= 0x08000000 | 0x80; return cp; } }
}
'@
$assembly = [Reflection.Assembly]::LoadFile($env:CAR_EXE)
$any = [Reflection.BindingFlags]'Static,Instance,NonPublic,Public'
$work = [string]$env:CAR_WORK
$utf8 = New-Object Text.UTF8Encoding $false
$parse = $assembly.GetType('CodexAutoResume.Json', $true).GetMethod('Parse', $any)
$type = $assembly.GetType('CodexAutoResume.SettingsForm', $true)
$choiceType = $assembly.GetType('CodexAutoResume.Choice', $true)
function Pump($times) { for ($k = 0; $k -lt $times; $k++) { [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 10 } }
function Read-Json($name) { return ,($parse.Invoke($null, [object[]]@([IO.File]::ReadAllText((Join-Path $work $name), $utf8)))) }
function Call($name, $arguments) { $type.GetMethod($name, $any).Invoke($script:window, [object[]]$arguments) }
function Field($name) { $type.GetField($name, $any).GetValue($script:window) }
function Ids() {
    $list = Field 'historyList'
    $ids = @()
    foreach ($item in $list.Items) {
        $tag = $item.Tag
        if ($tag.ContainsKey('row_key')) { $ids += [string]$tag['row_key'] } else { $ids += ([string]$tag['interruption_id']).Substring(0, 1) }
    }
    return ,$ids
}
function Values($combo) {
    $values = @()
    foreach ($item in $combo.Items) { $values += [string]$choiceType.GetField('Value', $any).GetValue($item) }
    return ,$values
}
function Choose($comboName, $value) {
    $combo = Field $comboName
    $at = -1
    for ($i = 0; $i -lt $combo.Items.Count; $i++) {
        if ([string]$choiceType.GetField('Value', $any).GetValue($combo.Items[$i]) -eq $value) { $at = $i }
    }
    if ($at -lt 0) { throw ('no choice ' + $value + ' in ' + $comboName) }
    $combo.SelectedIndex = $at
    Pump 5
}
$catalog = Read-Json 'strings.json'
$schema = Read-Json 'schema.json'
$current = Read-Json 'settings.json'
$nowhere = [string](Join-Path $work 'nowhere')
$once = $assembly.GetType('CodexAutoResume.Bridge', $true).GetConstructors($any)[0].Invoke([object[]]@($nowhere))
$two = @($assembly.GetType('CodexAutoResume.PersistentBridge', $true).GetConstructors($any) | Where-Object { $_.GetParameters().Count -eq 2 })[0]
$bridge = $two.Invoke([object[]]@($nowhere, $once))
$three = @($type.GetConstructors($any) | Where-Object { $_.GetParameters().Count -eq 3 })[0]
$frame = New-Object TimelineQuietForm
$frame.FormBorderStyle = 'None'
$frame.ShowInTaskbar = $false
$frame.StartPosition = 'Manual'
$frame.Location = New-Object Drawing.Point -30000, -30000
$frame.ClientSize = New-Object Drawing.Size 1100, 700
$script:window = $three.Invoke([object[]]@($bridge, $catalog, [Drawing.SystemFonts]::MessageBoxFont))
$type.GetField('auditing', $any).SetValue($script:window, $true)
$script:window.TopLevel = $false
$script:window.FormBorderStyle = 'None'
$script:window.MinimumSize = [Drawing.Size]::Empty
$script:window.Location = [Drawing.Point]::Empty
$script:window.ClientSize = $frame.ClientSize
$frame.Controls.Add($script:window)
$null = Call 'BuildEditors' @($schema, $current)
$null = Call 'ApplySnapshot' @((Read-Json 'snapshot.json'))
$null = Call 'ShowPage' @('history')
$script:window.Visible = $true
$frame.Show()
Pump 40
$out = @{}
"""

STANDARD = PRELUDE + r"""
$out.first = Ids
$out.heading = @((Call 'SortedHeading' @((Field 'historyList'), 3)), (Call 'SortedHeading' @((Field 'historyList'), 0)))
$null = Call 'SortHistory' @(4); $out.finished_down = Ids
$null = Call 'SortHistory' @(4); $out.finished_up = Ids
$null = Call 'SortHistory' @(0); $out.name_up = Ids
$out.heading_name = @((Call 'SortedHeading' @((Field 'historyList'), 0)), (Call 'SortedHeading' @((Field 'historyList'), 3)))
$null = Call 'SortHistory' @(0); $out.name_down = Ids
# A new read of the same rows keeps the person's sort.
$null = Call 'ApplySnapshot' @((Read-Json 'snapshot.json')); Pump 5
$out.name_down_again = Ids
$null = Call 'SortHistory' @(3); $out.detected = Ids
$out.choices = @{ conversation = (Values (Field 'historyByConversation')); kind = (Values (Field 'historyByKind'))
                  outcome = (Values (Field 'historyByOutcome')); date = (Values (Field 'historyByDate')) }
$out.clear_enabled_before = [bool](Field 'historyFiltersClear').Enabled
Choose 'historyByOutcome' 'code recovered'; $out.recovered = Ids
$out.clear_enabled_filtered = [bool](Field 'historyFiltersClear').Enabled
Choose 'historyByKind' 'reason usage_limit'; $out.recovered_usage = Ids
Choose 'historyByKind' 'reason network_transient'; $out.none = Ids
$empty = Field 'historyEmpty'
$out.none_text = [string]$empty.Text
$out.history_clear = [bool](Field 'historyClear').Enabled
$out.recoveries = [int](Call 'HistoryRecoveries' @())
$null = Call 'ClearHistoryFilters' @(); $out.cleared = Ids
$out.cleared_text = [string]$empty.Text
$out.clear_enabled_after = [bool](Field 'historyFiltersClear').Enabled
Choose 'historyByDate' '1'; $out.day = Ids
Choose 'historyByDate' '7'; $out.week = Ids
Choose 'historyByDate' '30'; $out.month = Ids
Choose 'historyByDate' ''
Choose 'historyByConversation' ('thread deadbeef-0000-7000-8000-000000000002' + [char]0x1f); $out.conversation = Ids
$null = Call 'ClearHistoryFilters' @()
$static = $type.GetMethod('TimelineOrder', $any)
$out.order_time_down = @($static.Invoke($null, [object[]]@([string[]]@('', '', '', ''), [double[]]@(5, 0, 9, 5), $true, $true)))
$out.order_time_up = @($static.Invoke($null, [object[]]@([string[]]@('', '', '', ''), [double[]]@(5, 0, 9, 5), $true, $false)))
$out.order_words = @($static.Invoke($null, [object[]]@([string[]]@('b', 'A', 'c', 'a'), [double[]]@(0, 0, 0, 0), $false, $false)))
$merge = $type.GetMethod('MergeTimeline', $any)
$out.merged = @($merge.Invoke($null, [object[]]@([bool[]]@($false, $true, $false, $false, $true, $true), [double[]]@(50, 70, 10, 30, 20, 0))))
$within = $type.GetMethod('WithinHistoryRange', $any)
$out.within = @(
    [bool]$within.Invoke($null, [object[]]@([double]1000, [double]100000, '')),
    [bool]$within.Invoke($null, [object[]]@([double]0, [double]100000, '')),
    [bool]$within.Invoke($null, [object[]]@([double](100000 - 86399), [double]100000, '1')),
    [bool]$within.Invoke($null, [object[]]@([double](100000 - 86401), [double]100000, '1')),
    [bool]$within.Invoke($null, [object[]]@([double]0, [double]100000, '7')))
$frame.Close()
$frame.Dispose()
$out | ConvertTo-Json -Depth 5 -Compress
"""

ADVANCED = PRELUDE + r"""
$out.first = Ids
# A delivered message, due two days ago between the two recoveries, joined as the edition joins it (FillScheduled).
$source = New-Object 'System.Collections.Generic.Dictionary[string,object]'
$source['prompt_id'] = [double]5
$source['thread_id'] = 'deadbeef-0000-7000-8000-000000000009'
$source['due_at'] = [double]$env:CAR_DUE
$source['finished_at'] = [double]$env:CAR_DUE + 30
$source['completed'] = $true
$done = $type.GetMethod('DoneRow', $any).Invoke($script:window, [object[]]@($source.PSObject.BaseObject))
$out.done_times = @([double]$done['detected_at'], [double]$done['outcome_at'])
$joined = $type.GetField('joinedDone', $any).GetValue($script:window)
$joined.Add($done.PSObject.BaseObject)
$null = Call 'RefillLists' @(); Pump 5
$out.joined = Ids
$out.kinds = (Values (Field 'historyByKind'))
Choose 'historyByKind' 'row message_done'; $out.messages = Ids
$null = Call 'ClearHistoryFilters' @()
$null = Call 'SortHistory' @(3); $out.oldest_first = Ids
$frame.Close()
$frame.Dispose()
$out | ConvertTo-Json -Depth 5 -Compress
"""


class _Probe(unittest.TestCase):
    advanced = False
    script = STANDARD

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        work = Path(cls.folder.name)
        now = time.time()
        cls.now = now
        rows = history_rows(now)
        if cls.advanced:
            rows = [rows[1], rows[3]]
        (work / "snapshot.json").write_text(json.dumps(snapshot(now, rows), ensure_ascii=False), encoding="utf-8")
        (work / "schema.json").write_text(json.dumps(settings.describe(), ensure_ascii=False), encoding="utf-8")
        (work / "settings.json").write_text(json.dumps(settings.defaults(), ensure_ascii=False), encoding="utf-8")
        cls.catalog = l10n.catalog("en")
        reply = {"ok": True, "language": "en", "strings": cls.catalog, "endonyms": dict(l10n.ENDONYMS),
                 "preference": "en", "system_language": "en"}
        (work / "strings.json").write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
        exe = work / "CodexAutoResumeSettings.exe"
        compile_window(exe, advanced=cls.advanced)
        script = work / "probe.ps1"
        script.write_text(cls.script, encoding="utf-8")
        cls.result = run_probe(script, {"CAR_EXE": str(exe), "CAR_WORK": str(work), "CAR_DUE": repr(now - 2 * 86400 + 600)},
                               600)
        out = cls.result.stdout.strip()
        cls.answer = json.loads(out.splitlines()[-1]) if cls.result.returncode == 0 and out else {}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        if not self.answer:
            self.fail("the probe did not run: " + (self.result.stderr or self.result.stdout)[-3000:])


class StandardHistoryTests(_Probe):
    """The standard window's History: four recoveries, sorted by a heading's click and filtered."""

    def test_the_timeline_starts_newest_first_by_detected_with_its_arrow_there(self):
        self.assertEqual(self.answer["first"], ["e", "a", "c", "b"])
        self.assertEqual(self.answer["heading"], [2, 0], "Detected is the sorted heading, downwards; Conversation is not")

    def test_a_heading_sorts_by_its_column_and_again_the_other_way(self):
        # Finished: newest first, the waiting row with no Finished time last either way.
        self.assertEqual(self.answer["finished_down"], ["a", "c", "b", "e"])
        self.assertEqual(self.answer["finished_up"], ["b", "c", "a", "e"])
        # Words start from A: alpha, mid, omega, zeta - and the other way on the second click.
        self.assertEqual(self.answer["name_up"], ["b", "a", "e", "c"])
        self.assertEqual(self.answer["heading_name"], [1, 0], "the arrow moved to Conversation, upwards")
        self.assertEqual(self.answer["name_down"], ["c", "e", "a", "b"])
        self.assertEqual(self.answer["detected"], ["e", "a", "c", "b"], "Detected again: newest first")

    def test_the_sort_is_kept_when_the_rows_are_read_again(self):
        self.assertEqual(self.answer["name_down_again"], ["c", "e", "a", "b"])

    def test_each_filter_offers_every_value_its_rows_have_once_after_all(self):
        choices = self.answer["choices"]
        self.assertEqual(choices["conversation"][0], "")
        self.assertEqual(len(choices["conversation"]), 5)
        self.assertEqual(sorted(choices["kind"]), ["", "reason network_transient", "reason server_5xx", "reason usage_limit"])
        self.assertEqual(sorted(choices["outcome"]), ["", "code recovered", "code scheduled", "code stopped_by_user"])
        # The maintainer 2026-12-15 (seat histrange): and two spans of the person's own, Last... and Date range...
        # (test_history_range).
        self.assertEqual(choices["date"], ["", "1", "7", "30", "custom"])

    def test_filters_narrow_the_list_and_clear_filters_shows_every_row_again(self):
        self.assertFalse(self.answer["clear_enabled_before"], "nothing to clear before a filter is chosen")
        self.assertEqual(self.answer["recovered"], ["a", "c"])
        self.assertTrue(self.answer["clear_enabled_filtered"])
        self.assertEqual(self.answer["recovered_usage"], ["a"])
        self.assertEqual(self.answer["cleared"], ["e", "a", "c", "b"])
        self.assertFalse(self.answer["clear_enabled_after"])
        self.assertEqual(self.answer["conversation"], ["c"])

    def test_the_date_filter_keeps_what_happened_inside_its_range(self):
        self.assertEqual(self.answer["day"], ["e", "a"])
        self.assertEqual(self.answer["week"], ["e", "a", "c"])
        self.assertEqual(self.answer["month"], ["e", "a", "c", "b"])

    def test_a_list_the_filters_emptied_says_so_and_clear_history_still_counts_every_recovery(self):
        self.assertEqual(self.answer["none"], [])
        self.assertEqual(self.answer["none_text"], self.catalog["history.filter.none"])
        self.assertEqual(self.answer["cleared_text"], self.catalog["history.empty"])
        self.assertEqual(self.answer["recoveries"], 4, "every recovery History has, the filtered-out ones too")
        self.assertTrue(self.answer["history_clear"], "Clear history stays offered while the filters hide every row")

    def test_the_order_rule(self):
        self.assertEqual(self.answer["order_time_down"], [2, 0, 3, 1], "newest first, equal times as they came, none last")
        self.assertEqual(self.answer["order_time_up"], [0, 3, 2, 1], "oldest first, equal times as they came, none last")
        self.assertEqual(self.answer["order_words"], [1, 3, 0, 2], "from A, case ignored, equal words as they came")

    def test_before_a_click_the_recoveries_keep_the_cores_order_and_the_editions_rows_stand_among_them(self):
        # Recoveries at 50, 10 and 30 as the core gave them; the edition's at 70, 20 and none.
        self.assertEqual(self.answer["merged"], [1, 0, 4, 2, 3, 5])

    def test_the_range_rule(self):
        self.assertEqual(self.answer["within"], [True, True, True, False, False])


class AdvancedHistoryTests(_Probe):
    """The advanced edition's History: a delivered message joined between two recoveries."""

    advanced = True
    script = ADVANCED

    def test_a_joined_row_carries_its_two_times(self):
        due = self.now - 2 * 86400 + 600
        self.assertAlmostEqual(self.answer["done_times"][0], due, delta=1)
        self.assertAlmostEqual(self.answer["done_times"][1], due + 30, delta=1)

    def test_the_message_stands_among_the_recoveries_by_its_time(self):
        self.assertEqual(self.answer["first"], ["a", "b"])
        self.assertEqual(self.answer["joined"], ["a", "done 5", "b"], "not under every recovery, as up to beta.7")
        self.assertEqual(self.answer["oldest_first"], ["b", "done 5", "a"])

    def test_the_kind_filter_tells_a_message_from_a_recovery(self):
        self.assertIn("row message_done", self.answer["kinds"])
        self.assertEqual(self.answer["messages"], ["done 5"])


class SourceTests(unittest.TestCase):
    def test_history_is_filled_through_the_timeline(self):
        body = guiscan.member_body(TYPE, "FillList")
        joined = body.index("ListRowsJoined(list, fresh);")
        self.assertLess(joined, body.index("if (list == historyList) fresh = HistoryTimeline(fresh);"),
                        "the edition's rows are joined before the one order is made")

    def test_the_page_has_the_filter_row_and_its_headings_sort(self):
        body = guiscan.member_body(TYPE, "BuildHistory")
        self.assertIn("historyList.ColumnClick += delegate(object sender, ColumnClickEventArgs e) { SortHistory(e.Column); };",
                      body)
        self.assertLess(body.index("page.Controls.Add(historyEmpty);"), body.index("page.Controls.Add(BuildHistoryFilters());"),
                        "docked over the line over the list")
        self.assertIn("if (way > 0) DrawSortArrow(e.Graphics, e.Bounds, mirrored, way);", guiscan.member_body(TYPE, "DrawHeader"))

    def test_building_the_filter_row_fills_nothing(self):
        # A fill while the page is built measured History's cells before its font was set, and the fill where the page
        # is found the same rows and kept those widths (test_gui_v065_rows' columns).
        body = guiscan.member_body(TYPE, "BuildHistoryFilters")
        self.assertIn("try { historyByDate.SelectedIndex = 0; }", body)
        self.assertLess(body.index("historyChoosing = true;"), body.index("historyByDate.SelectedIndex = 0;"))
        self.assertIn("if (!historyChoosing) HistoryFiltersChanged();", guiscan.member_body(TYPE, "HistoryFilter"))

    def test_clear_history_counts_every_row(self):
        self.assertIn("historyClear.Enabled = idle && HistoryRecoveries() > 0;", guiscan.member_body(TYPE, "UpdateHistoryButtons"))
        schedule = (ROOT / "advanced" / "gui" / "AdvancedSchedule.cs").read_text(encoding="utf-8")
        self.assertIn("foreach (Dictionary<string, object> row in HistoryRows())", schedule)
        self.assertEqual(schedule.count("return Timed(Joined("), 2, "a delivered message's row and a steer's carry their times")

    def test_every_new_word_is_in_every_catalog(self):
        keys = ("history.filter.all_conversations", "history.filter.all_kinds", "history.filter.all_outcomes",
                "history.filter.clear", "history.filter.day", "history.filter.none")
        # Every catalog git tracks (srcscan.tracked), not a glob of the package's own folder.
        locales = sorted(ROOT / name for name in srcscan.tracked()
                         if name.startswith("src/%s/locales/" % srcscan.PACKAGE) and name.endswith(".json"))
        self.assertEqual(len(locales), 22)
        for path in locales:
            catalog = json.loads(path.read_text(encoding="utf-8"))
            for key in keys:
                with self.subTest(catalog=path.name, key=key):
                    self.assertTrue(catalog.get(key, "").strip())
        whole = guiscan.whole()
        for key in keys:
            self.assertIn('S("%s"' % key, whole)


if __name__ == "__main__":
    unittest.main()
