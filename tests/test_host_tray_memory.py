"""The tray icon's frames keep nothing once they are gone (seat memdiag, the v0.6.27 final's watcher memory).

The maintainer's watcher (v0.6.27-beta.8, advanced) grew from 85.7 to 162.1 MB private over 19.5 hours while it only
ticked: Codex at its weekly limit, the status light breathing. The '.NET CLR Memory' counters of that process read
126.7 MB live after 23 gen-2 collections, 82.8 MB of it on the large object heap - something kept what it made.

While the light moves, the icon makes a new HICON for every frame whose head or level changed (TrayIcon.FrameFor:
about 13 a second in the watching state) and destroys the one before. TrayIcon.MakeIcon wrote each new handle's
probe-record name into `iconNames`, and nothing took it out again: one dictionary entry and one "frameN" string per
frame, about 70 bytes, 49,000 frames an hour - the dictionary's arrays doubling on the large object heap, the strings
in gen 2. DestroyIcon now forgets the name of the icon it destroys.

The test compiles the host's sources (gui/host.sources, as make_gui.ps1 does) with a console entry of its own, makes a
TrayIcon that is never created (no window, no notification-area icon, no shell call) and drives its own FrameFor and
DestroyIcon as the frame timer does, through simulated hours, with real icon handles (CreateIconIndirect, offscreen).
After a forced collection it prints the managed bytes (with --counters also the large object heap and gen 2, the
runtime's own counters) and what each of the icon's collections holds. Run it by hand for the numbers:

    python -c "import sys; sys.path.insert(0, 'tests'); import test_host_tray_memory as t; t.main()" --hours 24
        --size 20 --look christmas --state watching --counters
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_host_shell  # noqa: E402

HOURS = 1.0
# One simulated hour makes about 37,000 frames: kept, they hold about 4 MB; forgotten, the managed heap moves by the
# runtime's own noise. The icon's names hold the few icons alive at once.
MOST_GROWTH = 512 * 1024
MOST_NAMES = 4

HARNESS = r"""
using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.Reflection;

namespace CodexAutoResume
{
    internal static class TrayMemoryHarness
    {
        private const BindingFlags Private = BindingFlags.Instance | BindingFlags.NonPublic;

        private static float Counter(string name)
        {
            // The runtime's own '.NET CLR Memory' figures for this process, as the maintainer's PC read them; 0 when the
            // counters cannot be read (they are refreshed at each collection).
            try
            {
                string own = Process.GetCurrentProcess().ProcessName;
                var category = new PerformanceCounterCategory(".NET CLR Memory");
                foreach (string instance in category.GetInstanceNames())
                {
                    if (!instance.StartsWith(own, StringComparison.OrdinalIgnoreCase)) continue;
                    using (var pid = new PerformanceCounter(".NET CLR Memory", "Process ID", instance, true))
                        if ((int)pid.RawValue != Process.GetCurrentProcess().Id) continue;
                    using (var counter = new PerformanceCounter(".NET CLR Memory", name, instance, true))
                        return counter.NextValue();
                }
            }
            catch (Exception)
            {
            }
            return 0;
        }

        private static long Settled()
        {
            GC.Collect();
            GC.WaitForPendingFinalizers();
            GC.Collect();
            return GC.GetTotalMemory(true);
        }

        private static int Count(object owner, string field)
        {
            var found = owner.GetType().GetField(field, Private).GetValue(owner) as ICollection;
            return found == null ? -1 : found.Count;
        }

        private static int Main(string[] args)
        {
            double hours = double.Parse(args[0], CultureInfo.InvariantCulture);
            int size = int.Parse(args[1], CultureInfo.InvariantCulture);
            string look = args[2] == "-" ? null : args[2];
            string state = args[3];
            int steps = int.Parse(args[4], CultureInfo.InvariantCulture);
            bool counters = args.Length > 5 && args[5] == "counters";
            var tray = new TrayIcon();
            var frames = new IconFrames(size, TrayMotion.TrayFine, look);
            tray.Frames = frames;
            tray.IconState = state;
            tray.MotionAllowed = true;
            tray.Epoch = 0.0;
            MethodInfo frameFor = typeof(TrayIcon).GetMethod("FrameFor", Private);
            MethodInfo destroy = typeof(TrayIcon).GetMethod("DestroyIcon", Private);
            var replaced = new List<IntPtr>();
            Func<double, bool> tick = moment =>
            {
                replaced.Clear();
                bool changed = (bool)frameFor.Invoke(tray, new object[] { moment, replaced });
                foreach (IntPtr handle in replaced)
                    if (handle != IntPtr.Zero) destroy.Invoke(tray, new object[] { handle });
                return changed;
            };
            double now = 0.0, step = hours * 3600.0 / steps;
            long made = 0;
            Console.WriteLine("hour,frames,managed_bytes,loh_bytes,gen2_bytes,icon_names,compose_cache");
            for (int part = 0; part <= steps; part++)
            {
                if (part > 0)
                {
                    double end = part * step;
                    while (now < end)
                    {
                        if (tick(now)) made++;
                        double? due = TrayMotion.FrameMs(state, now * 1000.0, false, frames.Fine);
                        now += (due.HasValue ? due.Value : 1000.0) / 1000.0;
                    }
                }
                long managed = Settled();
                Console.WriteLine(string.Join(",", (now / 3600.0).ToString("0.00", CultureInfo.InvariantCulture), made,
                    managed, counters ? (long)Counter("Large Object Heap size") : -1, counters ? (long)Counter("Gen 2 heap size") : -1,
                    Count(tray, "iconNames"), Count(frames, "cache")));
            }
            return 0;
        }
    }
}
"""


def build_harness(folder: Path) -> Path:
    harness = folder / "TrayMemoryHarness.cs"
    harness.write_text(HARNESS, encoding="utf-8")
    exe = folder / "TrayMemoryHarness.exe"
    done = subprocess.run([str(test_host_shell.CSC), "-nologo", "-target:exe", "-platform:x64", "-optimize+",
                           "-warnaserror", "-reference:System.dll", "-reference:System.Drawing.dll",
                           "-main:CodexAutoResume.TrayMemoryHarness", "-out:" + str(exe)]
                          + [str(ROOT / name) for name in test_host_shell.sources()] + [str(harness)],
                          capture_output=True, encoding="locale", errors="replace",
                          creationflags=test_host_shell.NO_WINDOW)
    if done.returncode != 0:
        raise AssertionError(done.stdout + done.stderr)
    return exe


def run(exe: Path, hours: float, size: int, look: str | None, state: str, steps: int = 4, counters: bool = False) -> list:
    done = subprocess.run([str(exe), repr(hours), str(size), look or "-", state, str(steps)]
                          + (["counters"] if counters else []), capture_output=True,
                          encoding="utf-8", errors="replace", timeout=900, creationflags=test_host_shell.NO_WINDOW)
    if done.returncode != 0:
        raise AssertionError(done.stdout + done.stderr)
    return [line.split(",") for line in done.stdout.split()]


@unittest.skipUnless(test_host_shell.CSC.is_file(), "the in-box C# compiler is not on this PC")
class TrayFrameMemoryTests(unittest.TestCase):
    def test_hours_of_frames_leave_the_heap_flat(self):
        with tempfile.TemporaryDirectory(prefix="car-tray-memory-") as scratch:
            exe = build_harness(Path(scratch))
            rows = run(exe, HOURS, 20, "christmas", "watching")
        header, table = rows[0], rows[1:]
        managed, names = header.index("managed_bytes"), header.index("icon_names")
        growth = int(table[-1][managed]) - int(table[1][managed])  # from the first quarter: the frames composed
        self.assertGreater(int(table[-1][1]), 30000, "the light moved: the frames were made")
        self.assertLessEqual(max(int(row[names]) for row in table), MOST_NAMES,
                             "the icon remembers icons it destroyed: " + str(table))
        self.assertLess(growth, MOST_GROWTH, "the managed heap grew with the frames: " + str(table))


def main():
    """One reading a line, for the groundwork's table."""
    parser = argparse.ArgumentParser(description="The tray icon's managed memory through simulated hours of frames.")
    parser.add_argument("--hours", type=float, default=HOURS)
    parser.add_argument("--size", type=int, default=20, help="the icon's pixels (16 at 100%%, 20 at 125%%, 24, 32)")
    parser.add_argument("--look", default=None, help="a day's look (christmas, new_year, ...); none by default")
    parser.add_argument("--state", default="watching", help="watching, attention, recovering, failed or idle")
    parser.add_argument("--steps", type=int, default=4, help="how many readings through the hours")
    parser.add_argument("--counters", action="store_true",
                        help="read the runtime's large object heap and gen 2 counters too (their reading allocates)")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="car-tray-memory-") as scratch:
        for row in run(build_harness(Path(scratch)), options.hours, options.size, options.look, options.state,
                       options.steps, options.counters):
            print(",".join(row))


if __name__ == "__main__":
    unittest.main()
