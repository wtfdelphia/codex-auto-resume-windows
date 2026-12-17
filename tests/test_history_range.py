r"""History's date filter takes a period the person chooses, in a pop-up (the maintainer 2026-12-15, v0.6.27 final).

The maintainer asked for a value of the person's own beside All time, Last 24 hours, Last 7 days and Last 30 days, and,
shown its inputs in the filter row, for a pop-up instead ("저렇게 하지 말고 사용자 지정을 할 수 있는 팝업이 뜨게 해"). The date
drop-down (gui/DashboardData.cs BuildHistoryFilters) ends with Custom..., which opens the Custom period dialog
(BuildHistoryPeriod): two choices, one under the other, each with its inputs on its line -

* Last - a number (the window's own number field, SoftNumber, 1 to 999) and a unit (hours or days), back from now;
* Date range - a first and a last calendar day, both inclusive, on this PC's clock, each from a drop-down of days written
  as History writes its dates (yyyy-MM-dd). A first day after the last is refused: a line in the danger colour says so, on
  room kept for it, and Apply is off.

Using an input chooses its line; Tab only passes over it. Apply filters the list, and the drop-down says the period in
words on a choice of its own, there only while it is in force; Cancel, Escape and the cross leave all as it was. The dialog
opens on the period in force, else on its defaults (Last 3 days; the last 7 days ending today). No setting is kept.
Custom... opens it only when taken from the open list: an arrow, End or a letter on the closed drop-down never stops on it.

Probes, never on the screen (the window, and then the dialog inside it, are shown far off it in a frame that is never
activated, as test_history_timeline's are, whose prelude this uses): the standard window's History in English with four
recoveries (1 minute, 1 hour, 2 days and 10 days old), and the dialog in Korean and, mirrored, in Arabic. The window is
`auditing`, so it never opens the dialog itself; the probe builds it (BuildHistoryPeriod) and, once it is closed, hands what
it was closed with back (TakeHistoryPeriod), the two calls AskHistoryPeriod makes around ShowDialog.
"""
from __future__ import annotations

import datetime
import json
from pathlib import Path
import tempfile
import time
import unittest

import guiscan
import srcscan
from test_history_timeline import PRELUDE, compile_window, history_rows, run_probe, snapshot

from codex_auto_resume import l10n, settings

ROOT = Path(__file__).resolve().parents[1]
TYPE = "SettingsForm"
KEYS = tuple("history.filter." + key for key in (
    "apply", "count", "custom", "days", "from", "last", "last_days", "last_days_one", "last_hours", "last_hours_one", "period",
    "range", "range_refused", "to"))

HELPERS = r"""
# The answer in UTF-8, so the Korean and Arabic words come back as they are.
[Console]::OutputEncoding = $utf8
function ValueOf($combo) {
    if ($combo.SelectedItem -eq $null) { return '' }
    return [string]$choiceType.GetField('Value', $any).GetValue($combo.SelectedItem)
}
function IndexOf($combo, $value) {
    $values = Values $combo
    for ($i = 0; $i -lt $values.Count; $i++) { if ($values[$i] -eq $value) { return $i } }
    throw ('no choice ' + $value)
}
# An item taken from the open list, as a click or Enter on it takes it.
function Take($combo, $value) {
    $null = $combo.GetType().GetMethod('Pick', $any).Invoke($combo, [object[]]@([int](IndexOf $combo $value)))
    Pump 5
}
function Date() { $combo = Field 'historyByDate'; return ,@((ValueOf $combo), [string]$combo.Text) }
$spinField = $assembly.GetType('CodexAutoResume.SoftNumber', $true).GetField('Spin', $any)
function Number() { return $spinField.GetValue((Field 'historyPeriodCount')) }
# The dialog built and laid out in the window that is far off the screen: never shown by itself, never modal.
function Open-Period() {
    $script:dialog = Call 'BuildHistoryPeriod' @()
    $script:dialog.TopLevel = $false
    $script:window.Controls.Add($script:dialog)
    $script:dialog.Location = [Drawing.Point]::Empty
    $script:dialog.Visible = $true
    $script:dialog.BringToFront()
    Pump 5
}
function Press($name) { (Field $name).PerformClick(); Pump 5 }
function Done() { $null = Call 'TakeHistoryPeriod' @(); Pump 5 }
function Line() { return ,@([bool](Field 'historyPeriodSpan').Checked, [bool](Field 'historyPeriodRange').Checked) }
function Filled() {
    return ,@([int](Number).Value, (ValueOf (Field 'historyPeriodUnit')), (ValueOf (Field 'historyPeriodFirst')),
              (ValueOf (Field 'historyPeriodLast')))
}
function Judged() {
    return ,@([bool](Field 'historyPeriodApply').Enabled, [string](Field 'historyPeriodRefused').Text)
}
# A control's box on the dialog: left, right, top, bottom.
function Box($control) {
    $at = $script:dialog.RectangleToClient($control.RectangleToScreen($control.ClientRectangle))
    return ,@([int]$at.Left, [int]$at.Right, [int]$at.Top, [int]$at.Bottom)
}
function Boxes() {
    $boxes = [ordered]@{ dialog = @(0, [int]$script:dialog.ClientSize.Width, 0, [int]$script:dialog.ClientSize.Height) }
    foreach ($name in @('Span', 'Count', 'Unit', 'Range', 'First', 'Last', 'Refused', 'Apply', 'Cancel')) {
        $boxes[$name.ToLower()] = Box (Field ('historyPeriod' + $name))
    }
    return $boxes
}
# The same without how far the refusal's words reach.
function Places() { $boxes = Boxes; $boxes['refused'] = @($boxes['refused'][0], $boxes['refused'][2], $boxes['refused'][3]); return $boxes }
function Words() {
    return ,@([string]$script:dialog.Text, [string](Field 'historyPeriodSpan').Text, [string](Field 'historyPeriodRange').Text,
              [string](Field 'historyPeriodApply').Text, [string](Field 'historyPeriodCancel').Text)
}
function Names() {
    return ,@([string](Number).AccessibleName, [string](Field 'historyPeriodUnit').AccessibleName,
              [string](Field 'historyPeriodFirst').AccessibleName, [string](Field 'historyPeriodLast').AccessibleName)
}
"""

END = r"""
$frame.Close()
$frame.Dispose()
# In ASCII: the console the run shares can lose UTF-8 for its own code page, where an en dash is a question mark (2026-12-15).
[regex]::Replace(($out | ConvertTo-Json -Depth 6 -Compress), '[^\x00-\x7f]', { param($m) '\u{0:x4}' -f [int][char]$m.Value })
"""

STANDARD = PRELUDE + HELPERS + r"""
$date = Field 'historyByDate'
$out.choices = Values $date
$out.last_choice = [string]$date.Items.get_Item($date.Items.Count - 1).ToString()

# The closed drop-down: what a key does to it (WM_KEYDOWN to its window, never the keyboard of this PC).
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
public static class PeriodKeys {
    [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wParam, IntPtr lParam);
    public static void Down(IntPtr window, int key) { SendMessage(window, 0x0100, (IntPtr)key, (IntPtr)1); }
    public static void Letter(IntPtr window, char key) { SendMessage(window, 0x0102, (IntPtr)key, (IntPtr)1); }
}
'@
Choose 'historyByDate' '30'
[PeriodKeys]::Down($date.Handle, 0x28); Pump 5; $out.arrow_past = Date
[PeriodKeys]::Letter($date.Handle, 'C'); Pump 5; $out.letter = Date
Choose 'historyByDate' '7'
[PeriodKeys]::Down($date.Handle, 0x28); Pump 5; $out.arrow_on = Date
Choose 'historyByDate' '7'
[PeriodKeys]::Letter($date.Handle, 'C'); Pump 5; $out.letter_week = Date
[PeriodKeys]::Down($date.Handle, 0x23); Pump 5; $out.end = Date; $out.end_ids = Ids

$fillsField = $assembly.GetType('CodexAutoResume.SettingsForm', $true).GetField('ListFills', [Reflection.BindingFlags]'Static,NonPublic')

# Custom... taken from the open list: the list stays as it was while the dialog is open, and after Cancel.
Choose 'historyByDate' '1'
$list = Field 'historyList'
$kept = $list.Items.get_Item(0)
$out.before = Ids
Take $date 'custom'
$out.asking = Date; $out.asking_ids = Ids
Open-Period
$out.words = Words; $out.names = Names; $out.boxes = Boxes
$out.number_range = @([int](Number).Minimum, [int](Number).Maximum)
$out.units = Values (Field 'historyPeriodUnit')
$out.unit_words = @(foreach ($item in (Field 'historyPeriodUnit').Items) { $item.ToString() })
$out.opened = @((Line), (Filled), (Judged))
$out.days = Values (Field 'historyPeriodFirst')
$out.day_words = @(foreach ($item in (Field 'historyPeriodFirst').Items) { $item.ToString() })
$out.last_days = Values (Field 'historyPeriodLast')
$out.accept = [bool]($script:dialog.AcceptButton -eq (Field 'historyPeriodApply'))
$out.cancels = [bool]($script:dialog.CancelButton -eq (Field 'historyPeriodCancel'))
$out.starts_on = [bool]($script:dialog.ActiveControl -eq (Number))
$box = Field 'historyPeriodFirst'; $null = $box.Focus(); Pump 2
$out.tabbed = Line
# The list filled from now on would count, though its records are the ones it shows (FillList's own short cut).
$null = (Field 'filled').Remove($list)
$fills = [int]$fillsField.GetValue($null)
Press 'historyPeriodCancel'; Done
$out.cancel_fills = [int]$fillsField.GetValue($null) - $fills
$out.cancelled = Date; $out.cancelled_ids = Ids; $out.cancelled_choices = Values $date
$out.same_rows = [bool][object]::ReferenceEquals($kept, $list.Items.get_Item(0))

# Last: as it opens, then a number typed and hours.
Take $date 'custom'; Open-Period; Press 'historyPeriodApply'; Done
$out.three = Date; $out.three_ids = Ids; $out.three_choices = Values $date
$out.clear_on = [bool](Field 'historyFiltersClear').Enabled
Take $date 'custom'; Open-Period
$out.reopened = @((Line), (Filled))
$out.held_open = Ids
(Number).Text = '12'; Take (Field 'historyPeriodUnit') 'h'; Press 'historyPeriodApply'; Done
$out.twelve = Date; $out.twelve_ids = Ids; $out.twelve_choices = Values $date
Take $date 'custom'; Open-Period; (Number).Value = 1; Press 'historyPeriodApply'; Done; $out.one_hour = Date
Take $date 'custom'; Open-Period; Take (Field 'historyPeriodUnit') 'd'; Press 'historyPeriodApply'; Done; $out.one_day = Date

# Date range: an input chooses its line; a first day after the last is refused where nothing moves.
Take $date 'custom'; Open-Period
$out.range_before = Line
Take (Field 'historyPeriodFirst') $env:CAR_DAY_B
$out.range_chosen = Line
Take (Field 'historyPeriodLast') $env:CAR_DAY_C; $out.range_good = Judged
$still = Places
Take (Field 'historyPeriodFirst') $env:CAR_TODAY; Take (Field 'historyPeriodLast') $env:CAR_DAY_B
$out.refused = Judged; $out.refused_days = Filled
$out.unmoved = @(($still | ConvertTo-Json -Compress), ((Places) | ConvertTo-Json -Compress))
$palette = $assembly.GetType('CodexAutoResume.Palette', $true)
$out.danger = @((Field 'historyPeriodRefused').ForeColor.ToArgb(), $palette.GetField('Danger', $any).GetValue($null).ToArgb())
Press 'historyPeriodApply'
$out.refused_stays = [bool](-not $script:dialog.IsDisposed)
(Field 'historyPeriodSpan').Checked = $true; Pump 2; $out.other_line = Judged
(Field 'historyPeriodRange').Checked = $true; Pump 2; $out.back_refused = Judged
(Number).Value = 4; Pump 2; $out.number_chooses = Line
Take (Field 'historyPeriodFirst') $env:CAR_DAY_B; Take (Field 'historyPeriodLast') $env:CAR_DAY_C
Press 'historyPeriodApply'; Done
$out.range = Date; $out.range_ids = Ids
$out.range_fits = @([int][Windows.Forms.TextRenderer]::MeasureText($date.Text, $date.Font).Width, [int]$date.Width)
$null = Call 'ApplySnapshot' @((Read-Json 'snapshot.json')); Pump 5
$out.range_again = Date; $out.range_again_ids = Ids
Take $date 'custom'; Open-Period
$out.range_reopened = @((Line), (Filled), (Judged))
$out.range_starts_on = [bool]($script:dialog.ActiveControl -eq (Field 'historyPeriodFirst'))
Take (Field 'historyPeriodFirst') $env:CAR_TODAY; Take (Field 'historyPeriodLast') $env:CAR_TODAY
Press 'historyPeriodApply'; Done
$out.today = Date; $out.today_ids = Ids
# Another choice ends it, and the dialog is at its defaults again.
Choose 'historyByDate' '30'; $out.month = Date; $out.month_ids = Ids; $out.month_choices = Values $date
Take $date 'custom'; Open-Period; $out.defaults_again = @((Line), (Filled)); Press 'historyPeriodApply'; Done
$null = Call 'ClearHistoryFilters' @(); Pump 5
$out.cleared = Date; $out.cleared_ids = Ids; $out.cleared_choices = Values $date
$out.clear_off = [bool](Field 'historyFiltersClear').Enabled

# The row at the Dashboard's opening size: one line, and nothing in it but the four drop-downs and Clear filters.
$px = $assembly.GetType('CodexAutoResume.Soft', $true).GetMethod('Px', $any)
$frame.ClientSize = New-Object Drawing.Size ([int]$px.Invoke($null, @(1000))), 700
$script:window.ClientSize = $frame.ClientSize
Pump 20
$row = $date.Parent
$out.row = @(foreach ($control in $row.Controls) { ,@([string]$control.GetType().Name, [int]$control.Top, [int]$control.Right) })
$out.row_width = [int]$row.ClientSize.Width

$span = $type.GetMethod('WithinHistorySpan', $any)
$out.span_rule = @(
    [bool]$span.Invoke($null, [object[]]@([double]1000, [double]4600, [double]3600)),
    [bool]$span.Invoke($null, [object[]]@([double]999, [double]4600, [double]3600)),
    [bool]$span.Invoke($null, [object[]]@([double]0, [double]4600, [double]9999)))
$days = $type.GetMethod('WithinHistoryDays', $any)
$d = { param($text) [DateTime]::ParseExact($text, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture) }
$out.days_rule = @(foreach ($day in @('2026-03-01', '2026-03-05', '2026-02-28', '2026-03-06')) {
    [bool]$days.Invoke($null, [object[]]@((& $d $day), (& $d '2026-03-01'), (& $d '2026-03-05'))) })
""" + END

LANGUAGE = PRELUDE + HELPERS + r"""
$date = Field 'historyByDate'
$out.date_words = @(foreach ($item in $date.Items) { $item.ToString() })
Take $date 'custom'; Open-Period
$out.words = Words; $out.names = Names; $out.boxes = Boxes
Take (Field 'historyPeriodFirst') $env:CAR_TODAY; Take (Field 'historyPeriodLast') $env:CAR_DAY_B
$out.refused = Judged
(Field 'historyPeriodSpan').Checked = $true; Press 'historyPeriodApply'; Done; $out.three = Date
Take $date 'custom'; Open-Period; (Number).Value = 12; Take (Field 'historyPeriodUnit') 'h'; Press 'historyPeriodApply'; Done
$out.twelve = Date
""" + END


def day(stamp: float) -> str:
    return datetime.datetime.fromtimestamp(stamp).date().isoformat()


class _Probe(unittest.TestCase):
    language = "en"
    script = STANDARD

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        work = Path(cls.folder.name)
        now = time.time()
        cls.now = now
        cls.rows = history_rows(now)
        (work / "snapshot.json").write_text(json.dumps(snapshot(now, cls.rows), ensure_ascii=False), encoding="utf-8")
        (work / "schema.json").write_text(json.dumps(settings.describe(), ensure_ascii=False), encoding="utf-8")
        (work / "settings.json").write_text(json.dumps(settings.defaults(), ensure_ascii=False), encoding="utf-8")
        cls.catalog = l10n.catalog(cls.language)
        reply = {"ok": True, "language": cls.language, "strings": cls.catalog, "endonyms": dict(l10n.ENDONYMS),
                 "preference": cls.language, "system_language": cls.language}
        (work / "strings.json").write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
        exe = work / "CodexAutoResumeSettings.exe"
        compile_window(exe, advanced=False)
        script = work / "probe.ps1"
        script.write_text(cls.script, encoding="utf-8")
        cls.today = datetime.date.today()
        cls.days = {key[0]: day(found["detected_at"]) for found in cls.rows for key in [found["interruption_id"]]}
        env = {"CAR_EXE": str(exe), "CAR_WORK": str(work), "CAR_TODAY": cls.today.isoformat(),
               "CAR_DAY_B": cls.days["b"], "CAR_DAY_C": cls.days["c"]}
        cls.result = run_probe(script, env, 600)
        out = cls.result.stdout.strip()
        cls.answer = json.loads(out.splitlines()[-1]) if cls.result.returncode == 0 and out else {}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        if not self.answer:
            self.fail("the probe did not run: " + (self.result.stderr or self.result.stdout)[-3000:])

    def between(self, first: str, last: str) -> list:
        """The rows, newest first, whose day is from `first` to `last`, both inclusive."""
        return [key for key in ("e", "a", "c", "b") if first <= self.days[key] <= last]


class CustomPeriodTests(_Probe):
    """The English window: Custom..., its dialog and what it does to the list, walked through."""

    def test_the_date_filter_ends_with_custom(self):
        self.assertEqual(self.answer["choices"], ["", "1", "7", "30", "custom"])
        self.assertEqual(self.answer["last_choice"], "Custom...")

    def test_a_key_on_the_closed_drop_down_never_stops_on_custom(self):
        month, week = ["30", self.catalog["stats.days30"]], ["7", self.catalog["stats.days7"]]
        self.assertEqual(self.answer["arrow_on"], month, "an arrow goes on through the choices that filter")
        self.assertEqual(self.answer["arrow_past"], month, "and stays at the last of them")
        self.assertEqual(self.answer["letter"], month)
        self.assertEqual(self.answer["letter_week"], week, "a letter that finds Custom... changes no filter")
        self.assertEqual(self.answer["end"], month, "End goes to the last choice that filters")
        self.assertEqual(self.answer["end_ids"], ["e", "a", "c", "b"])

    def test_the_dialog_says_its_words_and_every_input_has_a_name(self):
        self.assertEqual(self.answer["words"], ["Custom period", "Last", "Date range", "Apply", "Cancel"])
        self.assertEqual(self.answer["names"], ["How many", "Unit", "First day", "Last day"])
        self.assertEqual(self.answer["units"], ["h", "d"])
        self.assertEqual(self.answer["unit_words"], ["hours", "days"])
        self.assertEqual(self.answer["number_range"], [1, 999])

    def test_it_opens_on_last_three_days_and_the_last_seven_days_ending_today(self):
        today = self.today
        filled = [3, "d", (today - datetime.timedelta(days=6)).isoformat(), today.isoformat()]
        self.assertEqual(self.answer["opened"], [[True, False], filled, [True, ""]])
        self.assertTrue(self.answer["starts_on"], "in the number, ready to be typed over")
        self.assertTrue(self.answer["accept"], "Enter applies")
        self.assertTrue(self.answer["cancels"], "Escape cancels")

    def test_the_days_offered_reach_back_a_month_to_today_written_as_history_writes_dates(self):
        days = self.answer["days"]
        self.assertEqual(days[-1], self.today.isoformat())
        self.assertEqual(days[0], (self.today - datetime.timedelta(days=30)).isoformat(), "the oldest row is 10 days old")
        self.assertEqual(len(days), 31)
        self.assertEqual(days, sorted(days), "oldest first")
        self.assertEqual(self.answer["day_words"], days)
        self.assertEqual(self.answer["last_days"], days)

    def test_the_list_stays_while_it_is_open_and_cancel_leaves_everything_as_it_was(self):
        self.assertEqual(self.answer["before"], ["e", "a"])
        self.assertEqual(self.answer["asking"], ["custom", "Custom..."])
        self.assertEqual(self.answer["asking_ids"], ["e", "a"])
        self.assertEqual(self.answer["cancelled"], ["1", self.catalog["history.filter.day"]])
        self.assertEqual(self.answer["cancelled_ids"], ["e", "a"])
        self.assertEqual(self.answer["cancelled_choices"], ["", "1", "7", "30", "custom"])
        self.assertTrue(self.answer["same_rows"], "the very rows that were there")
        self.assertEqual(self.answer["cancel_fills"], 0, "Cancel fills the list no more")

    def test_tab_passes_over_the_other_lines_inputs_without_choosing_it(self):
        self.assertEqual(self.answer["tabbed"], [True, False])

    def test_last_filters_and_is_said_in_words(self):
        self.assertEqual(self.answer["three"], ["period", "Last 3 days"])
        self.assertEqual(self.answer["three_ids"], ["e", "a", "c"])
        self.assertEqual(self.answer["three_choices"], ["", "1", "7", "30", "period", "custom"])
        self.assertTrue(self.answer["clear_on"])
        self.assertEqual(self.answer["held_open"], ["e", "a", "c"], "the period stays in force under the open dialog")
        self.assertEqual(self.answer["twelve"], ["period", "Last 12 hours"])
        self.assertEqual(self.answer["twelve_ids"], ["e", "a"])
        self.assertEqual(self.answer["twelve_choices"], ["", "1", "7", "30", "period", "custom"], "one period, never two")
        self.assertEqual(self.answer["one_hour"], ["period", "Last 1 hour"])
        self.assertEqual(self.answer["one_day"], ["period", "Last 1 day"])

    def test_using_an_input_chooses_its_line(self):
        self.assertEqual(self.answer["range_before"], [True, False])
        self.assertEqual(self.answer["range_chosen"], [False, True])
        self.assertEqual(self.answer["number_chooses"], [True, False])

    def test_a_first_day_after_the_last_is_refused_and_nothing_moves(self):
        self.assertEqual(self.answer["range_good"], [True, ""])
        self.assertEqual(self.answer["refused"], [False, "The first day is after the last day."])
        self.assertEqual(self.answer["refused_days"][2:], [self.today.isoformat(), self.days["b"]], "never swapped")
        colour, danger = self.answer["danger"]
        self.assertEqual(colour, danger)
        before, after = self.answer["unmoved"]
        self.assertEqual(before, after, "its line was kept from the start")
        self.assertTrue(self.answer["refused_stays"], "Apply is off: the dialog stays")
        self.assertEqual(self.answer["other_line"], [True, ""], "Last is not refused for the other line's days")
        self.assertEqual(self.answer["back_refused"], [False, "The first day is after the last day."])

    def test_a_range_filters_by_both_its_days_and_is_said_as_they_are(self):
        self.assertEqual(self.answer["range"], ["period", "%s – %s" % (self.days["b"], self.days["c"])])
        self.assertEqual(self.answer["range_ids"], self.between(self.days["b"], self.days["c"]))
        self.assertIn("b", self.answer["range_ids"])
        self.assertIn("c", self.answer["range_ids"])
        self.assertEqual(self.answer["today"], ["period", self.today.isoformat()], "one day alone")
        self.assertEqual(self.answer["today_ids"], self.between(self.today.isoformat(), self.today.isoformat()))
        self.assertEqual(self.answer["range_again"], self.answer["range"], "a new read changes neither")
        self.assertEqual(self.answer["range_again_ids"], self.answer["range_ids"])

    def test_the_drop_down_holds_two_days_without_an_ellipsis(self):
        words, width = self.answer["range_fits"]
        self.assertLess(words, width - 30, "with the chevron's room beside them")

    def test_custom_again_opens_on_what_is_applied_and_on_the_defaults_once_it_is_gone(self):
        today = self.today
        first = [3, "d", (today - datetime.timedelta(days=6)).isoformat(), today.isoformat()]
        self.assertEqual(self.answer["reopened"], [[True, False], first])
        self.assertEqual(self.answer["range_reopened"],
                         [[False, True], [3, "d", self.days["b"], self.days["c"]], [True, ""]])
        self.assertTrue(self.answer["range_starts_on"])
        self.assertEqual(self.answer["month"], ["30", self.catalog["stats.days30"]])
        self.assertEqual(self.answer["month_ids"], ["e", "a", "c", "b"])
        self.assertEqual(self.answer["month_choices"], ["", "1", "7", "30", "custom"], "the period goes with another choice")
        self.assertEqual(self.answer["defaults_again"], [[True, False], first])

    def test_clear_filters_drops_the_period(self):
        self.assertEqual(self.answer["cleared"], ["", self.catalog["stats.all"]])
        self.assertEqual(self.answer["cleared_ids"], ["e", "a", "c", "b"])
        self.assertEqual(self.answer["cleared_choices"], ["", "1", "7", "30", "custom"])
        self.assertFalse(self.answer["clear_off"])

    def test_the_row_holds_no_input_and_stands_on_one_line_at_the_opening_size(self):
        row = self.answer["row"]
        self.assertEqual([kind for kind, _top, _right in row], ["SoftCombo"] * 4 + ["SoftButton"])
        self.assertEqual(len({top for _kind, top, _right in row}), 1, row)
        self.assertLessEqual(max(right for _kind, _top, right in row), self.answer["row_width"])

    def test_each_choice_has_its_inputs_on_its_line_inside_the_dialog(self):
        check_lines(self, self.answer["boxes"], mirrored=False)

    def test_the_span_and_day_rules(self):
        self.assertEqual(self.answer["span_rule"], [True, False, False])
        self.assertEqual(self.answer["days_rule"], [True, True, False, False])


def check_lines(case, boxes: dict, mirrored: bool) -> None:
    """The dialog's two lines: each choice, then its inputs in reading order on the same line; all of it inside the dialog."""
    _left, width, _top, height = boxes["dialog"]
    for name, (left, right, top, bottom) in boxes.items():
        with case.subTest(name):
            case.assertGreaterEqual(left, 0)
            case.assertGreaterEqual(top, 0)
            case.assertLessEqual(right, width)
            case.assertLessEqual(bottom, height)
    for line in (("span", "count", "unit"), ("range", "first", "last")):
        for before, after in zip(line, line[1:]):
            with case.subTest(before=before, after=after):
                if mirrored:
                    case.assertLess(boxes[after][1], boxes[before][0])
                else:
                    case.assertLess(boxes[before][1], boxes[after][0])
        middles = [(boxes[name][2] + boxes[name][3]) / 2 for name in line]
        case.assertLessEqual(max(middles) - min(middles), 2, "on one centre line: %s" % (line,))
    case.assertLess(boxes["span"][3], boxes["range"][2])
    case.assertLess(boxes["range"][3], boxes["refused"][2])
    case.assertGreater(boxes["refused"][3] - boxes["refused"][2], 10, "the refusal's line is kept")
    case.assertLessEqual(boxes["refused"][3], boxes["apply"][2])
    case.assertEqual(boxes["span"][:2], boxes["range"][:2], "the two choices are one width")


class KoreanTests(_Probe):
    """The Korean window says the same in Korean."""

    language = "ko"
    script = LANGUAGE

    def test_its_words_are_korean(self):
        self.assertEqual(self.answer["date_words"][-1], "사용자 지정...")
        self.assertEqual(self.answer["words"], ["기간 사용자 지정", "최근", "날짜 범위", "적용", "취소"])
        self.assertEqual(self.answer["names"], ["숫자", "단위", "시작일", "종료일"])
        self.assertEqual(self.answer["refused"], [False, "시작일이 종료일보다 늦습니다."])
        self.assertEqual(self.answer["three"], ["period", "최근 3일"])
        self.assertEqual(self.answer["twelve"], ["period", "최근 12시간"])

    def test_its_lines_stand_as_the_english_ones(self):
        check_lines(self, self.answer["boxes"], mirrored=False)


class MirroredTests(_Probe):
    """The Arabic window: each line stands right to left."""

    language = "ar"
    script = LANGUAGE

    def test_its_words_are_arabic(self):
        words = self.catalog
        self.assertEqual(self.answer["date_words"][-1], words["history.filter.custom"])
        self.assertEqual(self.answer["words"], [words["history.filter.period"], words["history.filter.last"],
                                                words["history.filter.range"], words["history.filter.apply"],
                                                words["action.cancel"]])
        self.assertEqual(self.answer["refused"], [False, words["history.filter.range_refused"]])
        said = [self.answer["three"][1], self.answer["twelve"][1]]
        # The number is one run of its own in a sentence written right to left (Mirror.Embed).
        self.assertEqual([text.replace("\u202a", "").replace("\u202c", "") for text in said],
                         [words["history.filter.last_days"].replace("{n}", "3"),
                          words["history.filter.last_hours"].replace("{n}", "12")])

    def test_its_lines_stand_right_to_left(self):
        check_lines(self, self.answer["boxes"], mirrored=True)


class SourceTests(unittest.TestCase):
    def test_every_word_is_in_every_catalog_and_both_copies_translated_and_read_by_the_window(self):
        english = l10n.catalog("en")
        whole = guiscan.whole()
        locales = sorted(name for name in srcscan.tracked()
                         if name.startswith("src/%s/locales/" % srcscan.PACKAGE) and name.endswith(".json"))
        self.assertEqual(len(locales), 22)
        for name in locales:
            locale = Path(name).stem
            catalog = json.loads((ROOT / name).read_text(encoding="utf-8"))
            copy = json.loads((ROOT / "rust" / "crates" / "car-words" / "locales" / (locale + ".json")).read_text(encoding="utf-8"))
            for key in KEYS:
                with self.subTest(locale=locale, key=key):
                    self.assertTrue(catalog.get(key, "").strip())
                    self.assertEqual(copy.get(key), catalog[key])
                    self.assertEqual("{n}" in catalog[key], key in ("history.filter.last_days", "history.filter.last_hours"))
                    if locale != "en":
                        self.assertNotEqual(catalog[key], english[key], "a translation, not the English")
                    self.assertIn('S("%s", "%s"' % (key, english[key]), whole)

    def test_the_window_opens_it_after_custom_is_taken_and_gives_the_keyboard_back(self):
        asks = guiscan.member_body(TYPE, "HistoryDateAsks")
        self.assertIn("if (historyByDate.Taking)", asks)
        self.assertIn("BeginInvoke((MethodInvoker)AskHistoryPeriod);", asks)
        ask = guiscan.member_body(TYPE, "AskHistoryPeriod")
        self.assertIn("using (Form dialog = BuildHistoryPeriod()) dialog.ShowDialog(this);", ask)
        self.assertLess(ask.index("ShowDialog(this)"), ask.index("TakeHistoryPeriod();"))
        self.assertIn("if (historyByDate.CanFocus) historyByDate.Focus();", guiscan.member_body(TYPE, "TakeHistoryPeriod"))
        self.assertIn("FormStartPosition.CenterParent", guiscan.member_body(TYPE, "BuildHistoryPeriod"))

    def test_the_dialog_is_made_of_the_windows_own_controls_and_keeps_no_setting(self):
        body = guiscan.member_body(TYPE, "BuildHistoryPeriod")
        for made in ("new SoftDialog()", "new ChoiceCard(", "new SoftNumber()", "DialogBodyCard(body)", "Soft.DialogBar(dialog);"):
            self.assertIn(made, body)
        self.assertNotIn("new SoftCombo()", body)
        self.assertNotIn("DateTimePicker", guiscan.whole())
        for member in ("BuildHistoryPeriod", "TakeHistoryPeriod", "AskHistoryPeriod", "HistoryDateAsks", "HistoryDayChoices"):
            with self.subTest(member):
                text = guiscan.member_body(TYPE, member)
                self.assertNotIn("CallAsync(", text, "a view of the list: nothing is sent or kept")
                self.assertNotIn("bridge.", text)


if __name__ == "__main__":
    unittest.main()
