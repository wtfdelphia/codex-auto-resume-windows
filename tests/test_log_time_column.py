r"""The Log dialog's time column is always shown whole (the v0.6.27 final's live check, 2026-12-15).

On the installed v0.6.27-beta.8 the Log dialog that a card's View logs... opens squeezed its time column (시각) to "20..."
beside the window anchor's long lines, and cut the minutes beside the weekly update check's: the columns' fit (FitColumns,
ColumnFloors) treats a list's first column as a conversation's name, the first to give way, and held every column to about a
dozen characters before its heading. The Log's time is no name: it is registered as a column always drawn whole
(wholeColumns, WholeColumn), its heading and widest cell kept at the window's font and scaling, taken from the line's column,
never below that column's least.

The dialog is built and never shown (Materialise, as test_gui_v0611_tools builds it), in four languages, and filled with
lines of three lengths; the time column must be at least as wide as its widest cell as the list draws it (CellWidth) and its
heading. WholeColumn's own rule is checked on numbers.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import guiscan
from codex_auto_resume import l10n

ROOT = Path(__file__).resolve().parents[1]
CSC = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
POWERSHELL = (Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
              / "WindowsPowerShell" / "v1.0" / "powershell.exe")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LANGUAGES = ("en", "ko", "de", "ar")

PROBE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type -AssemblyName System.Windows.Forms
[Windows.Forms.Application]::SetUnhandledExceptionMode([Windows.Forms.UnhandledExceptionMode]::ThrowException)
[Windows.Forms.Application]::EnableVisualStyles()
[Windows.Forms.Application]::SetCompatibleTextRenderingDefault($false)
$assembly = [Reflection.Assembly]::LoadFile($env:CAR_EXE)
$F = $assembly.GetType('CodexAutoResume.SettingsForm', $true)
$PB = $assembly.GetType('CodexAutoResume.PersistentBridge', $true)
$BT = $assembly.GetType('CodexAutoResume.Bridge', $true)
$J = $assembly.GetType('CodexAutoResume.Json', $true)
$flags = [Reflection.BindingFlags]'Instance,Static,NonPublic,Public'
$utf8 = New-Object Text.UTF8Encoding $false
function Parse($name) { return ,$J.GetMethod('Parse', $flags).Invoke($null, [object[]]@([IO.File]::ReadAllText((Join-Path $env:CAR_WORK $name), $utf8))) }
function Call($name, $target, $arguments) {
  $m = $F.GetMethod($name, $flags)
  if (-not $m) { throw ('no ' + $name) }
  $given = New-Object 'object[]' $arguments.Count
  for ($i = 0; $i -lt $arguments.Count; $i++) {
    $value = $arguments[$i]
    if ($null -ne $value -and $value -is [psobject]) { $value = $value.PSObject.BaseObject }
    $given[$i] = $value
  }
  return $m.Invoke($target, $given)
}
[string]$nowhere = Join-Path $env:CAR_WORK 'nowhere'
$bridge = $BT.GetConstructor($flags, $null, [type[]]@([string]), $null).Invoke([object[]]@($nowhere))
$persistent = $PB.GetConstructor($flags, $null, [type[]]@([string], $BT), $null).Invoke([object[]]@($nowhere, $bridge))
$out = @{}
function Lines($text) {
  $lines = New-Object 'System.Collections.Generic.List[object]'
  for ($i = 0; $i -lt 30; $i++) {
    $line = New-Object 'System.Collections.Generic.Dictionary[string,object]'
    $line['at'] = '2026-12-15 06:' + ('{0:00}' -f (20 + $i)) + ':5' + ($i % 10)
    $line['text'] = $text + ' (' + $i + ')'
    $lines.Add($line.PSObject.BaseObject)
  }
  $result = New-Object 'System.Collections.Generic.Dictionary[string,object]'
  $result['lines'] = $lines.PSObject.BaseObject
  $result['matched'] = [double]30
  return ,$result.PSObject.BaseObject
}
$long = 'window anchor: ' + ('the anchor turn was started again for thread 00000000-0000-4000-8000-00000000de30 with reason context_cost ' * 6)
$middle = 'weekly update check: the newest release is v0.6.27, this is v0.6.27-beta.8; offered once, the next check in 7 days'
$short = 'power action: done'
foreach ($language in $env:CAR_LANGUAGES.Split(',')) {
  $catalog = (Parse ('strings-' + $language + '.json'))['strings']
  $make = $F.GetConstructor($flags, $null, [type[]]@($PB, [Collections.Generic.Dictionary[string,object]], [Drawing.Font]), $null)
  $form = $make.Invoke([object[]]@($persistent, $catalog, [Drawing.SystemFonts]::MessageBoxFont))
  $F.GetField('auditing', $flags).SetValue($form, $true)
  $form.TopLevel = $false
  $dialog = Call 'BuildLogs' $form @()
  $dialog.TopLevel = $false
  Call 'Materialise' $null @($dialog) | Out-Null
  $dialog.PerformLayout()
  $view = $F.GetField('logsList', $flags).GetValue($form)
  $count = New-Object Windows.Forms.Label
  $out[$language] = @{}
  foreach ($case in @(@('long', $long), @('middle', $middle), @('short', $short))) {
    Call 'ShowLogLines' $form @($view, $count, (Lines $case[1]), $false) | Out-Null
    $widest = 0
    foreach ($item in $view.Items) { $widest = [Math]::Max($widest, [int](Call 'CellWidth' $form @($view, $item, 0))) }
    $out[$language][$case[0]] = @{ time = [int]$view.Columns[0].Width; entry = [int]$view.Columns[1].Width; cell = $widest;
                                   heading = [int](Call 'HeadingWidth' $form @($view, 0)); room = [int]$view.ClientSize.Width }
  }
  # Narrower, as a person may make the dialog: the time still whole, the lines take what is left.
  $dialog.ClientSize = New-Object Drawing.Size ([int]($dialog.ClientSize.Width * 0.6)), $dialog.ClientSize.Height
  $dialog.PerformLayout()
  Call 'ShowLogLines' $form @($view, $count, (Lines $long), $false) | Out-Null
  $out[$language]['narrow'] = @{ time = [int]$view.Columns[0].Width; entry = [int]$view.Columns[1].Width; room = [int]$view.ClientSize.Width }
  $dialog.Dispose()
  $form.Dispose()
}
$whole = $F.GetMethod('WholeColumn', $flags)
$floor = [int[]]@(50, 400, 100)
$null = $whole.Invoke($null, [object[]]@($floor, [int[]]@(48, 48, 48), 130, 0))
$out.rule = @($floor)
$floor = [int[]]@(50, 60)
$null = $whole.Invoke($null, [object[]]@($floor, [int[]]@(48, 48), 130, 0))
$out.rule_least = @($floor)
$floor = [int[]]@(200, 60)
$null = $whole.Invoke($null, [object[]]@($floor, [int[]]@(48, 48), 130, 0))
$out.rule_wide = @($floor)
$out | ConvertTo-Json -Depth 6 -Compress
"""


def compile_window(exe: Path) -> None:
    subprocess.run([str(CSC), "/nologo", "/target:winexe", "/platform:x64", "/out:" + str(exe),
                    "/reference:System.dll", "/reference:System.Drawing.dll", "/reference:System.Windows.Forms.dll",
                    *[str(path) for path in guiscan.sources()]],
                   check=True, capture_output=True, timeout=300, creationflags=NO_WINDOW)


@unittest.skipUnless(CSC.is_file() and POWERSHELL.is_file(), "needs the in-box compiler and PowerShell")
class LogTimeColumnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        work = Path(cls.folder.name)
        exe = work / "CodexAutoResumeSettings.exe"
        compile_window(exe)
        for language in LANGUAGES:
            (work / ("strings-%s.json" % language)).write_text(json.dumps({"strings": l10n.catalog(language)},
                                                                         ensure_ascii=False), encoding="utf-8")
        probe = work / "probe.ps1"
        probe.write_text(PROBE, encoding="utf-8")
        said, errors = work / "probe.out", work / "probe.err"
        with open(said, "wb") as out, open(errors, "wb") as err:
            cls.code = subprocess.run(
                [str(POWERSHELL), "-STA", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(probe)],
                stdout=out, stderr=err, timeout=600, creationflags=NO_WINDOW,
                env=dict(os.environ, CAR_EXE=str(exe), CAR_WORK=str(work), CAR_LANGUAGES=",".join(LANGUAGES))).returncode
        cls.said = said.read_text(encoding="utf-8", errors="replace").strip()
        cls.errors = errors.read_text(encoding="utf-8", errors="replace")
        cls.answer = json.loads(cls.said.splitlines()[-1]) if cls.code == 0 and cls.said else {}

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        if not self.answer:
            self.fail("the probe did not run: " + (self.errors or self.said)[-3000:])

    def test_the_time_is_whole_beside_lines_of_every_length_in_every_language(self):
        for language in LANGUAGES:
            for case in ("long", "middle", "short"):
                with self.subTest(language=language, case=case):
                    seen = self.answer[language][case]
                    self.assertGreater(seen["room"], 160, "the list was laid out")
                    self.assertGreaterEqual(seen["time"], seen["cell"], seen)
                    self.assertGreaterEqual(seen["time"], seen["heading"], seen)
                    self.assertGreaterEqual(seen["time"] + seen["entry"], seen["room"], "the lines take what is left")

    def test_a_narrower_dialog_narrows_the_lines_not_the_time(self):
        for language in LANGUAGES:
            with self.subTest(language=language):
                wide, narrow = self.answer[language]["long"], self.answer[language]["narrow"]
                self.assertLess(narrow["room"], wide["room"])
                self.assertGreaterEqual(narrow["time"], wide["cell"])
                self.assertLess(narrow["entry"], wide["entry"])

    def test_the_whole_column_rule(self):
        self.assertEqual(self.answer["rule"], [130, 320, 100], "taken from the widest past its least")
        self.assertEqual(self.answer["rule_least"], [130, 48], "never below the others' least")
        self.assertEqual(self.answer["rule_wide"], [200, 60], "a column already whole is left as it is")


class SourceTests(unittest.TestCase):
    def test_the_log_registers_its_time_as_a_whole_column(self):
        self.assertIn("wholeColumns[view] = 0;", guiscan.member_body("SettingsForm", "BuildLogs"))
        fit = guiscan.member_body("SettingsForm", "FitColumns")
        self.assertLess(fit.index("ColumnFloors("), fit.index("WholeColumn("), "made whole after the floors are found")


if __name__ == "__main__":
    unittest.main()
